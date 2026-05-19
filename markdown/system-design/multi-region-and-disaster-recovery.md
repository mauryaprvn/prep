# Multi-Region Design and Disaster Recovery

A reusable system design building block for senior and staff interviews. The goal is not to memorize "run two copies in two regions and use DNS failover" but to design a global system that stays correct, available, and operable when a region, a link, or a leader fails.

Treat multi-region as a **correctness, product-semantics, and operations problem**, not a deployment topology. The infrastructure picture is the cheap part; the hard part is deciding which facts can diverge, which writes must coordinate, what users see during the gap, and how you put the system back together without losing or duplicating data.

---

## 1. Mental Model

A single-region system has one source of truth, one network neighborhood, one failure domain, and one administrative reality. Going multi-region breaks every one of those assumptions at once:

- The **source of truth** for any fact may now live somewhere else than the user reading or writing it.
- The **network** between sites has measurable latency (tens to hundreds of milliseconds) and non-trivial failure probability.
- The **failure domain** is no longer "AZ down" but "an entire region is unreachable while clients still reach the other one."
- The **administrative reality** changes: different regulators, different keys, different operators on call.

So multi-region is not "run the same service in two places." It is a redesign of where each fact lives, who is allowed to mutate it, what users see when the wrong region is unreachable, and how the system reconverges after a partition heals.

### The Core Tension

Four forces pull in different directions; no answer satisfies all four:

| Force | What it wants | What it pays |
| --- | --- | --- |
| **Latency** | Read and write in the nearest region. | Local autonomy — but then writes can conflict. |
| **Availability** | Every region must be able to keep serving when others fail. | Regional independence — but then state diverges. |
| **Correctness** | One coordinator orders mutations so invariants hold. | Cross-region coordination — slow, fragile under partition. |
| **Compliance** | Data physically stays in a chosen jurisdiction. | You cannot freely replicate everywhere. |
| **Operations** | Failover should be one-click and rare. | Simpler topologies — usually active-passive — pay in RTO. |

Staff-level answers state which force each design decision is optimizing for, and what is paying. "I'm trading X for Y at this layer for these reasons" is the signal.

### Region Topology

![Region, availability zone, cell, control plane, and data plane hierarchy](assets/multi-region-and-disaster-recovery/region-topology.svg)

### Vocabulary

| Term | Definition | Example | When to use it | Common mistake | Interview signal |
| --- | --- | --- | --- | --- | --- |
| **Region** | A geographically isolated deployment with independent power, network, and staff. The largest fault boundary inside a cloud. | `us-east-1`, `eu-west-1`. | Always — your top-level placement decision. | Treating "region" and "AZ" as synonyms. | Naming what fails together vs independently. |
| **Availability zone (AZ)** | An isolated data center inside a region with independent power/cooling. Same region = same network neighborhood. | 3 AZs in `us-east-1`. | Inside-region HA; quorum members live in different AZs. | Claiming multi-AZ counts as DR — it does not. | Distinguishing AZ failure from region failure. |
| **Cell** | A self-contained shard of a service (compute + storage + queue) that owns a subset of tenants/keys. | A cell holds tenants A–F in `us-east-1`. | Blast-radius isolation inside a region or globally. | Treating cells as just sharding. | Bounding the blast radius of any single bug. |
| **Control plane** | The system that changes configuration, routing, placement, capacity. Low QPS, high consequence. | Region routing table, tenant-to-region map. | Always called out as separate from data plane. | Coupling control-plane uptime to data-plane uptime. | Reasoning about static stability. |
| **Data plane** | The system that serves user requests using the current configuration. High QPS, low blast radius per call. | API serving reads/writes, message delivery. | Always. | Letting control-plane outages stop data-plane traffic. | Naming what keeps serving when control plane is down. |
| **Primary region** | The region currently authoritative for a fact (or for the whole service). | Primary for `tenant=acme` is `eu-west-1`. | Anywhere ownership matters. | Confusing "primary" with "active." A region can be active and not primary. | Pinning ownership per fact, not per service. |
| **Standby region** | A region that holds a replica and is ready to be promoted. | Warm standby in `us-west-2`. | Active-passive topologies. | Assuming a standby is exercised. Untested standbys fail open. | Asking when failover was last drilled. |
| **Active-active** | Two or more regions both accept user traffic and (usually) writes. | Multi-master writes for user profiles. | Independence + low write latency for tolerant data. | Calling a read-replica topology "active-active." | Naming which writes are safe vs conflict-prone. |
| **Active-passive** | One region serves; the other(s) wait. | Database with async replica for DR. | Strong consistency, simple failover, tolerant RTO. | Choosing it by default when it is wrong for the SLA. | Picking it because the data model demands it, not by habit. |
| **RPO (Recovery Point Objective)** | The amount of acknowledged data you are willing to lose during a regional failure. | "RPO = 30 seconds." | Always — it sets replication mode. | Quoting RPO without saying "of acknowledged writes." | Stating RPO before drawing topology. |
| **RTO (Recovery Time Objective)** | The time after a failure within which the service must be back to its target SLO. | "RTO = 5 minutes for reads, 15 for writes." | Always. | Treating RTO as detection time only. | Separating detect, decide, promote, route, validate. |
| **Failover** | Promoting a standby to active, or shifting traffic to a healthy region. | Promote replica, flip routing weights. | Whenever a region degrades. | Treating it as one button when it is a sequence. | Walking through the actual steps and failure modes. |
| **Failback** | Returning to the original primary after recovery. | Re-seed `us-east-1` from `us-west-2`, then flip back. | Always — failback is half the problem. | Skipping the divergence-reconciliation step. | Acknowledging failback is usually harder than failover. |
| **Split brain** | Two regions believe they are primary at the same time. | Both regions accept writes to the same key. | Discussion of partitions. | Believing "we use Raft, so split brain is impossible." Quorum prevents committed split brain, not all human-driven ones. | Naming fencing tokens, leases, generations. |

---

## 2. The Core Multi-Region Loop

Use this loop in every multi-region answer. It is the reusable spine — apply it to URL shorteners, payments, chat, feature flags, the lot.

![Fourteen-step multi-region design loop](assets/multi-region-and-disaster-recovery/mr-loop.svg)

1. **List user-facing operations.** Concrete shapes: `createOrder`, `getFeed`, `sendMessage`, `evaluateFlag`. Not "the order service."
2. **Classify each operation** as read/write, control/data plane, idempotent or not, consistency-sensitive or tolerant.
3. **Identify the source of truth** per fact, not per service. A single service often owns several facts with different ownership rules.
4. **Decide regional vs global ownership** of each fact. Default to regional. Promote to global only with a reason.
5. **Define latency and availability targets** per operation (not per service). p99 write latency from EU is the kind of number that pins the topology.
6. **Define RPO and RTO** per data class. Payments and feed metadata do not share an RPO.
7. **Decide the replication mode** per fact (sync, async, semi-sync, quorum, multi-leader, log/CDC, object replication). Drives RPO directly.
8. **Decide the routing strategy** per operation (latency, geo, home-region, tenant-region, failover-only). Routing must match data ownership.
9. **Decide the consistency model** per operation (strong, RYW, monotonic reads, bounded staleness, eventual). Smaller invariants where possible.
10. **Decide conflict handling** (prevent vs resolve, LWW, CRDT, version vectors, idempotency keys, manual reconciliation).
11. **Design failover** explicitly — detect, fence, promote, route, drain, validate, communicate.
12. **Design failback** explicitly — reconcile, re-seed, gradually shift back.
13. **Define degraded modes.** What is read-only, what is queued, what fails closed, what fails open.
14. **Define observability and drills.** What you measure, what you alert on, how often you exercise it.

If you walk these 14 steps in order, you cannot accidentally hand-wave the hard part.

---

## 3. Operation Classification

The fastest staff-level move in a multi-region answer is **refusing to talk about "the system" and instead classifying each operation**. Different operations get different topologies in the same service.

| Class | Example | Safe in active-active? | What it needs |
| --- | --- | --- | --- |
| **Local read** | "Show my recent messages." | Yes. | A replica near the reader. Bounded staleness is fine. |
| **Local write** | "Append a chat message to a room I own." | Yes, if the room is owned by one region. | A clear owner; idempotency keys. |
| **Global read** | "Show me the public catalog." | Yes (it is read-only reference data). | Replicated reference data + cache. |
| **Global write** | "Reserve seat 12A on flight X across all sales channels." | **No, without coordination.** | A single owner or a consensus protocol. |
| **Strongly consistent mutation** | "Debit account, credit account." | No. | Single-leader or distributed transaction; scope as narrowly as possible. |
| **Eventually consistent mutation** | "Increment view counter." | Yes. | Commutative ops or CRDT counter. |
| **Control-plane config change** | "Move tenant X from EU to US." | Rare, serialized. | A global control plane with strong consistency on a small dataset. |
| **Data-plane serving request** | "Serve `/feed`." | Yes, regionally. | Static stability: keeps working when control plane is down. |
| **Background pipeline work** | "Compute daily report." | Yes. | Idempotent jobs, dedupe, region-local checkpoints. |
| **Analytics / reporting** | "Hourly DAU rollup." | Yes. | Async replication into a central warehouse; small RPO is fine. |

**Common mistake.** Picking a topology for the service ("Slack is active-active"). Slack's message append is regionally owned, its workspace metadata may be globally read-only with single-writer, and its analytics is async. One service can have all three at once.

**Interview signal.** You name the operation, classify it, and then choose the topology for that class.

---

## 4. Regional vs Global Data

Data is not one bucket; sort it explicitly. The placement of each class determines what is possible.

| Class | Definition | Example | Placement |
| --- | --- | --- | --- |
| **Region-local data** | Owned and served from one region; readers must come to it. | Chat messages for a regionally-homed workspace; ride request in the city's region. | Single-leader per region. |
| **Globally replicated reference data** | Read everywhere, written rarely from one place. | Product catalog, supported currencies, feature flag definitions, AML deny-list. | One writer, async fanout to all regions; eventual consistency. |
| **Globally unique identity data** | Must be unique across the world; readable everywhere. | Username, email, phone number; payment idempotency keys. | Either a global consensus store, or a single-writer with strict allocator (region-prefixed IDs help). |
| **User-home-region data** | The user is pinned to a region; their personal data lives there. | User profile, settings, message inbox. | Single-leader in user's home region; other regions read via routing or replicas. |
| **Compliance-bound data** | Cannot leave a jurisdiction. | EU PII for GDPR; Indian payment data for RBI; Russian/Chinese sovereignty. | Region-local with no cross-border replication; metadata may travel, payload does not. |
| **Derived projections** | Read-optimized views computed from facts. | Search index, feed timeline, leaderboard. | Built per region from regional events; rebuildable. |
| **Caches** | Lossy, evictable copies. | Hot user profile, JWT validation result. | Region-local; never the source of truth. |
| **Event logs** | Append-only stream of facts; the spine of replication. | Kafka topic, change-data-capture stream. | Per-region with cross-region mirroring; topics are typed by ownership. |
| **Audit records** | Append-only, regulator-readable, must not be lost. | Money movement, admin actions. | Two-region durable write before ack (or sync to a vault region). |

**Common mistake.** Trying to put everything in a "global database." You end up paying global write latency on every operation and losing the ability to operate when partitioned.

**Interview signal.** You declare "this fact is regional, this one is globally read-only, this one is compliance-bound" before you draw a single arrow.

### Worked Placements

| Fact | Class | Why |
| --- | --- | --- |
| User profile | User-home-region | Owner is the user; rarely moves; reads benefit from locality. |
| Session token | Region-local cache | Validatable from any region with a signed token; revocation list replicates globally. |
| Payment authorization | Globally unique + strongly consistent | Must not double-charge; idempotency key is globally unique. |
| Inventory reservation | Region-local (per warehouse) | Stock is physically in one place; reserving it is owned by that region. |
| Feed timeline | Derived projection | Rebuildable from posts and follows; lives near the reader. |
| Chat message | Region-local (per room) | Room is owned by one region; appends are ordered by that owner. |
| Search index | Derived projection | Rebuildable; lives per region. |
| Feature flag | Globally replicated reference | Read everywhere; written rarely from a small admin tool. |
| Rate-limit counter | Region-local (best effort) or global (sharded) | If approximate is OK, region-local. If a hard cap, you need a global counter with the slow path it implies. |
| Media blob | Globally replicated (object replication) | Large, immutable; CDN-friendly; per-object replication policy. |
| Permission record | User-home-region with replicated cache | Mutated in the user's region; cached globally with short TTL or event-driven invalidation. |

---

## 5. Active-Passive

One region is **active** and serves all traffic. One or more regions are **passive** and hold a copy of the state, ready to be promoted.

![Active-passive vs active-active comparison](assets/multi-region-and-disaster-recovery/active-vs-passive.svg)

### Standby Spectrum

| Standby | What is running | Time to take traffic | RTO | Cost |
| --- | --- | --- | --- | --- |
| **Cold** | Backups only, no compute. | Hours to a day. | Hours to a day. | Lowest. |
| **Warm** | Replicated data, scaled-down compute, not serving. | Minutes. | Minutes. | Medium. |
| **Hot** | Replicated data, full capacity, possibly serving reads. | Seconds to minutes. | Seconds to minutes. | Highest (close to 2x). |

### Request Flow (Steady State)

```
client → DNS / global LB → active region
                              ↓
                       app → primary DB
                              ↓ async replicate
                       standby region (read-only or idle)
```

### Failover Sequence

1. **Detect.** Health checks fail from multiple vantage points; on-call confirms regional failure (not a flaky probe).
2. **Fence the old primary.** Either it is truly down, or you must stop it from accepting writes (revoke its lease, block its network, demote it via control plane).
3. **Promote standby** to primary. Its replication position is captured (this is the data-loss boundary).
4. **Update routing.** DNS, global load balancer, or service mesh shifts traffic. Mind TTLs.
5. **Drain and retry in-flight requests.** Clients with cached endpoints need backoff and retry.
6. **Validate.** Probes confirm reads and writes succeed; replication lag at promotion is logged as the RPO realized.
7. **Communicate.** Status page, incident channel, customer notification.

### Failback Sequence

1. **Re-establish replication** in the reverse direction (old primary becomes a standby of the new active).
2. **Catch up.** Wait until replication lag is small and stable.
3. **Schedule a quiet window** to flip routing back. Or skip the flip and stay on the new primary (often the correct call).
4. **Re-validate.**

### Common Mistakes

| Mistake | Why it hurts |
| --- | --- |
| Untested standby. | First failover is the rehearsal — and the audience is the customer. |
| DNS TTL of 1 hour. | Your RTO floor is now 1 hour, regardless of how fast you promoted. |
| Promoting before fencing. | Two primaries; writes diverge; data corruption. |
| Standby behind a different security group/IAM/secret bundle. | Promotion succeeds, but app can't talk to its dependencies. |
| Assuming async replication is "close enough" for payments. | RPO is whatever lag was at the instant of failure — could be 5 minutes. |

**Interview signal.** You can quote the data-loss window in seconds (it is the replication lag at the failover instant), and you mention fencing before promotion.

---

## 6. Active-Active

Multiple regions accept user traffic, and (in the strong form) multiple regions accept writes. This is the design people reach for too quickly.

### Why It Is Hard

The hard part is not running app servers in two regions — that is easy. The hard parts are:

1. **Two regions can mutate the same fact concurrently.** Either you prevent that (by owning each fact in one region) or you must merge conflicting writes.
2. **Causality crosses regions.** A user's write in region A must be visible to that same user when they hit region B a second later.
3. **Routing must match data ownership.** Sending a write to a region that does not own the fact creates either a coordination round-trip or a conflict.
4. **Bugs blast wider.** A poisoned message can propagate to every region in seconds.

### Patterns That Make It Workable

| Pattern | Idea | Example |
| --- | --- | --- |
| **Per-user home region** | Each user is pinned to one region for writes. All other regions either route to it or read replicas. | Slack workspace homed in one region. |
| **Regional ownership** | A shard or tenant lives in one region. | E-commerce inventory by warehouse. |
| **Commutative/CRDT data** | Operations merge without conflict. | Like counters, OR-sets, presence. |
| **Append-only logs** | Writes never overwrite; readers reconcile. | Audit logs, event streams. |
| **Cell-per-region** | Each cell is single-region; the global system is a directory of cells. | AWS-style cellularization. |

### What is Safe Active-Active (no coordination)

- Region-local writes on region-owned data.
- Append-only logs of distinct events with idempotency keys.
- Commutative operations (counters with CRDTs, presence sets).
- Read-only access to globally replicated reference data.

### What is **Not** Safe Active-Active (needs coordination or single owner)

- Allocating a unique slot (seat, username, inventory unit) when two regions can both try.
- Money movement between accounts that may be in different regions.
- Anything with a hard global cap (rate limit, license seats, oversold inventory).
- Updates to the same row from both regions ("last edit wins" silently destroys writes).

**Common mistake.** Saying "active-active" and forgetting that two regions writing to the same fact is the problem, not the solution. Active-active without partitioned ownership is a conflict generator.

**Interview signal.** You state which subset of operations is active-active and which is single-owner, and you justify each.

---

## 7. Regional Routing

Routing is the most underappreciated part of multi-region. If routing does not match data ownership, your latency, consistency, and failover all break.

![User-home-region routing with cross-region fallback](assets/multi-region-and-disaster-recovery/home-region-routing.svg)

### Routing Strategies

| Strategy | How it picks a region | Good for | Trap |
| --- | --- | --- | --- |
| **Latency-based** | Lowest measured RTT from client to region. | Static reference data, CDNs. | Sends writes to a region that does not own the data. |
| **Geo-based** | Client IP → country → region. | Compliance, content licensing. | IP-to-country is wrong for VPNs and mobile carriers. |
| **User-home-region** | Token or directory pins user to a region. | User-home data, chat, social. | Requires bootstrapping (login must work everywhere). |
| **Tenant-home-region** | Multi-tenant SaaS: the tenant pins the region. | B2B apps, enterprise. | Tenant migration is now a project. |
| **Sticky session** | Client gets a region cookie; stays for the session. | Read-your-writes during replication lag. | Sticky to a failed region is worse than non-sticky. |
| **Failover-only** | Stick to active region until it fails. | Active-passive. | DNS TTL bounds RTO. |
| **Brownout / shed** | Send a fraction elsewhere during overload. | Capacity, not DR. | If "elsewhere" cannot write the data, you brownout into errors. |

### DNS, Global Load Balancer, and Anycast

| Mechanism | What it does | What it does poorly |
| --- | --- | --- |
| **DNS-based routing** | Returns different IPs by client geo or health. | TTLs and client caching delay failover (RTO floor). |
| **Anycast IP** | Same IP advertised from multiple regions; routing chooses by BGP path. | Sessions can hop regions mid-flow; bad for stateful flows. |
| **Global load balancer (L7)** | Terminates at edge, forwards to chosen backend region. | A single GLB is itself a global control point that must be regionally resilient. |

### Health Checks

- Health must be **end-to-end**, not just "the process is up." A region whose database is unreachable is unhealthy for writes even if the API process responds 200.
- Health must be checked from **multiple vantage points** outside the region. A region cannot reliably declare itself healthy.
- Health must distinguish **read health** from **write health**. Demoting a region to read-only is a degraded mode, not an outage.

**Common mistake.** Long DNS TTLs (300s+) make RTO unachievable. Or worse, treating DNS as the only routing layer; clients with cached A records will hammer the dead region for hours.

**Interview signal.** You name the routing layer, its failure mode, and how it propagates a region change in O(seconds), not O(minutes).

---

## 8. Data Residency and Compliance

In a staff-level interview, residency is usually the silent constraint that breaks an otherwise clean topology.

| Term | Meaning |
| --- | --- |
| **Residency** | Data physically stored within a jurisdiction. |
| **Sovereignty** | Data subject to the laws of a jurisdiction and inaccessible from outside. Stronger than residency. |
| **Locality** | Data placed near users for latency, without legal claim. |
| **Regional encryption keys** | KMS keys scoped to a region; data is unreadable elsewhere even if bytes leak. |

### Constraints That Show Up in Real Designs

- **EU (GDPR).** PII of EU users may stay in the EU. Cross-border transfers require legal basis. Right-to-erasure must propagate across replicas.
- **India (RBI).** Payment data must be stored only in India.
- **Russia, China, KSA, others.** Citizen data within the country.
- **HIPAA / PCI / SOC2.** Not residency per se but auditability and key isolation that affect topology.

### Patterns

| Pattern | What it does | Tradeoff |
| --- | --- | --- |
| **Per-jurisdiction cells** | A cell entirely inside the jurisdiction with its own keys, ops, and audit. | No cross-cell joins; analytics is harder. |
| **Tokenization at the boundary** | Sensitive payload stays regional; a token is replicated. | The lookup is a round trip back to the home region. |
| **Metadata vs payload split** | "User X exists in EU" replicates globally; "User X's home address" does not. | Two stores, two consistency stories. |
| **Tenant placement choice** | Tenants pick their region at signup; service routes accordingly. | Moving a tenant later is a coordinated, throttled job. |

### Moving a Tenant Between Regions

This is the operation that breaks toy designs:

1. Mark the tenant **read-only** in the source region.
2. Snapshot and ship state.
3. Replay tail of events since the snapshot.
4. Update the tenant→region directory atomically.
5. Open writes in the destination.
6. Validate; keep the source as a fallback for a grace period.
7. Delete in source (residency now changed).

**Common mistake.** Treating residency as a checkbox. The data plane is easy; the analytics pipeline, support tooling, and ML feature store all also need to respect the boundary.

**Interview signal.** You say "I'll split metadata from payload, and I'll keep the analytics warehouse regional or pseudonymized."

---

## 9. Replication Modes

Replication mode is one of the two or three highest-leverage decisions in a multi-region answer. It directly sets RPO and write latency.

![Sync, async, semi-sync, and quorum replication compared](assets/multi-region-and-disaster-recovery/replication-modes.svg)

| Mode | Definition | Latency cost | Availability under partition | Data-loss window (RPO) | Consistency | Ops complexity | Use when |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Synchronous** | Primary waits for remote replica to ack before acking client. | + inter-region RTT (50–200 ms). | If remote is down, writes block (or you flip to async — which is then no longer sync). | 0 for acknowledged writes. | Strong on writes. | High. | Money, identity uniqueness, where a few ms of RPO is intolerable. |
| **Asynchronous** | Primary acks client immediately; replicates in the background. | None. | Survives partition; replica drifts. | = current replication lag at failure. | Eventually consistent across regions. | Low. | Most data; default for active-passive DR. |
| **Semi-synchronous** | Wait for at least one local replica (same region, different AZ) to ack; remote is async. | Local AZ RTT (~1 ms). | Survives remote outage; in-region resilience preserved. | RPO across regions is async lag; RPO within region is ~0. | Strong locally, eventual across regions. | Medium. | The realistic default for most DBs. |
| **Log shipping** | Periodically ship WAL/redo segments. | None. | Lossy under failure. | Tens of seconds to minutes. | Lagging. | Low. | Cheap DR for large warm archives. |
| **CDC (Change Data Capture)** | Stream row-level changes through a log. | None. | Survives partition; downstream lags. | Stream lag. | Eventually consistent; ordering per key. | Medium. | Feeding caches, search, downstream regions. |
| **Event replication** | Replicate the event log itself; downstream rebuilds state. | None. | Strong story: events are the source of truth. | Lag = log replication lag. | Per-key ordered if partitioned correctly. | Medium. | Event-sourced systems, projections per region. |
| **Object replication** | Storage service copies objects on write; usually async. | None. | Survives partition. | Object replication lag (seconds to minutes). | Per-object eventual. | Low. | Media, backups, large blobs. |
| **Backup / restore** | Periodic snapshots; recovery means restoring. | None. | The replica is "always up" because it is offline. | Time since last successful backup. | N/A. | Low but RTO is hours. | Cold DR, compliance archive. |
| **Quorum replication** | Write to W of N replicas across regions; read from R. | Cross-region RTT to the slowest in W (or majority). | Survives loss of (N-W) nodes; partitions can leave a minority unable to write. | 0 if W ≥ majority and acks are durable. | Tunable. | High. | When you want strong consistency across regions without a single leader. |
| **Multi-leader (multi-master)** | Multiple regions write locally; replicate to each other; merge conflicts. | Local; conflicts can pay later. | High availability. | None at write, but a conflict can effectively lose intent. | Causal at best; conflict-resolved. | Highest. | Active-active on conflict-tolerant data. |

**Common mistake.** "We use synchronous replication for DR." Synchronous across regions adds 50–200 ms to every write; teams quietly degrade to async during partitions, which they then forget is happening.

**Interview signal.** You pick a mode per fact, not per database. Audit log is sync to a vault; user profile is async; analytics is CDC.

---

## 10. Replication Lag

Replication lag is the gap between "the primary thinks this write is committed" and "the replica reflects it." It is the source of most surprises in multi-region systems.

### What Lag Does to Reads

- **Read-your-writes (RYW) violations.** User writes in region A, then reads in region B; the write is not there yet.
- **Monotonic read violations.** User reads value `v=2` then `v=1` because they hit different replicas at different lags.
- **Stale cache fills.** Cache populated from a lagging replica is poisoned with stale data until TTL.

### What Lag Does to Failover

- Lag at the moment of failure **is your RPO**. Async with 30s of typical lag is a 30s RPO at best, and worse under load.
- After failover, the new primary's clock for "what was written" excludes anything that was in flight.
- If you fail back later without reconciling, you can resurrect or duplicate writes.

### Defenses

| Defense | Idea | Use when |
| --- | --- | --- |
| **Stick to the writing region** | Same user keeps hitting the region they wrote in until lag clears. | Session-scoped RYW. |
| **Read from primary for the next N ms** | After a write, route reads to the primary briefly. | Per-user RYW. |
| **Token-based RYW** | Client carries the LSN/timestamp of its last write; reads block until replica has it. | High-fidelity RYW under heavy reads. |
| **Bounded staleness reads** | "Serve a value at most X seconds old." | Feeds, dashboards. |
| **Lag-aware routing** | Skip replicas whose lag exceeds threshold. | When some replicas drift badly. |
| **Catch-up throttle** | After an outage, throttle writes so replicas can catch up. | Post-incident. |

**Common mistake.** Assuming "lag is usually <100 ms so we are fine." The interesting cases are the tail: a slow disk, a network event, or a long-running write balloons lag to minutes.

**Interview signal.** You name a specific lag threshold, an alert on it, and an RYW strategy that does not depend on luck.

---

## 11. Quorum Writes and Consensus

If a fact must remain consistent across regions, you have two families of tools.

### Family 1: Leader-based Consensus

One region (one node, really) is the leader. Mutations go through it. Followers replicate the log. Examples: Raft, Multi-Paxos. Inside a region this is cheap (sub-millisecond quorum across AZs). Across regions, a single committed write costs at least the round-trip to a majority.

### Family 2: Quorum on Each Op

Reads and writes touch enough replicas that any read sees the latest write. Dynamo-style `R + W > N`. No leader, but per-key versioning is needed (and often vector clocks for conflict detection).

### Spanner-Style Global Consistency

True external consistency across regions requires either bounded clock uncertainty (TrueTime) or a global ordering protocol on every commit. It can be done, but every committed transaction across regions pays a wait on the order of clock uncertainty + cross-region RTT. Treat this as "available, expensive, scope it narrowly."

### Latency Math (Memorize)

| Path | Typical RTT |
| --- | --- |
| Same AZ | <1 ms |
| Cross-AZ same region | 1–2 ms |
| US-East ↔ US-West | 60–80 ms |
| US ↔ EU | 80–100 ms |
| US ↔ Asia | 150–200 ms |
| Global majority (3 regions across continents) | Bounded by the slowest two |

A cross-region quorum write costs the median of the round-trips to majority members. If two of three are local and one is across an ocean, you usually win.

### When to Use Cross-Region Consensus

| Use it for | Do not use it for |
| --- | --- |
| Globally unique identity (username, email). | Every user write. |
| Money movement invariants. | View counters. |
| Configuration changes (control plane). | Data plane reads. |
| Leader election. | Per-message ordering inside a region. |

**Common mistake.** Putting the whole database under global consensus and paying 100 ms on every write. Almost always, you want a narrow consensus surface and partitioned ownership for everything else.

**Interview signal.** You scope strong consistency to a few invariants, not to "the database."

---

## 12. Conflict Resolution

Conflicts happen when two regions mutate the same fact concurrently. Your three high-level moves are: **prevent**, **merge**, or **escalate**.

![Last-write-wins, version vectors, CRDT compared](assets/multi-region-and-disaster-recovery/conflict-resolution.svg)

### Mechanisms

| Mechanism | Definition | Good for | Bad for |
| --- | --- | --- | --- |
| **Prevent (single owner)** | Each fact has one writer region. | Identity, money, inventory. | Cross-region writers — but then the user pays a hop. |
| **Last-write-wins (LWW)** | Highest timestamp wins. | Profile fields that overwrite. | Anything where lost writes matter. Clock skew makes it wrong. |
| **Version vectors / vector clocks** | Track causality per replica; surface concurrent versions to the app. | Shopping carts, document edits. | Operationally heavy; the app must merge. |
| **CRDTs** | Data types that converge by construction (G-Counter, OR-Set, LWW-Element-Set, RGA). | Counters, sets, presence, collab docs. | Anything with a hard cap (cannot enforce "≤ N" with a counter CRDT alone). |
| **Merge functions** | App-defined merge per type. | Domain-specific (cart = union of items, last quantity wins). | Hard to get right; needs tests. |
| **Commutative operations** | Reorderable ops (add, append). | Many event-sourced systems. | Non-commutative business logic. |
| **Idempotency keys** | Client-supplied key dedupes retries. | Every external mutation. | Not a conflict resolver — only a dedupe. |
| **Compensating actions** | Roll forward with an opposite op. | Money, bookings ("we double-charged; here is a refund"). | Customer-visible; needs careful UX. |
| **Manual reconciliation** | Queue conflicts; human resolves. | Rare, high-value disagreements. | Cannot scale; needs strict SLA. |

### Worked Examples

| Operation | Best move | Why |
| --- | --- | --- |
| Profile update | Single owner (user's home region). LWW per field as backup. | Profile is one user's data; conflicts are rare; LWW with field-level resolution is acceptable. |
| Shopping cart | CRDT (OR-Set of line items) with LWW on quantity. | Adds from two devices should not lose items; quantities can take the latest. |
| Collaborative document | CRDT (RGA) or OT. | Concurrent text edits must merge without losing characters. |
| Like counter | G-Counter CRDT. | Pure increment; commutative. |
| Money transfer | Prevent. Single-leader for the account; 2PC or saga for cross-account. | Lost or duplicated money is unacceptable. |
| Seat booking | Prevent. Single owner per inventory unit; reservation with TTL. | A seat is one slot; conflicts must not happen. |
| Inventory decrement | Prevent at warehouse owner; reservation pattern with timeout. | Stock is physical; you cannot CRDT your way to a real-world unit. |

**Common mistake.** Picking LWW because "it's simple." LWW silently destroys writes; for anything the customer can detect, it is the wrong default.

**Interview signal.** You distinguish "auto-mergeable" from "must-prevent" facts in the first 2 minutes and never confuse them later.

---

## 13. RPO and RTO

State these targets out loud, per data class, **before** you draw a topology. RPO and RTO are product decisions, not engineering ones.

![RPO and RTO timeline with detect, decide, promote, route, validate](assets/multi-region-and-disaster-recovery/rpo-rto-timeline.svg)

| Term | Definition | Set by |
| --- | --- | --- |
| **RPO** | The maximum amount of acknowledged data the business will tolerate losing. Measured in time. | Product, finance, regulators. |
| **RTO** | The maximum time after a failure within which the service must be back to its target SLO. | Product, SLA. |

### What Sets Them

- **RPO is set by replication mode.** Sync = 0. Semi-sync = 0 in-region, async across. Async = current lag. Backup = since last backup.
- **RTO is set by detection + decision + promotion + routing + validation.** Each is a real number; total it.

### Realistic Targets (for interviews)

| Product | RPO | RTO | Notes |
| --- | --- | --- | --- |
| Social feed (read-heavy) | 1–5 min | 1–5 min | Stale feed is fine; missing posts is mildly annoying. |
| Chat (Slack-like) | 0–10 s (per room) | 1–2 min | Messages must not vanish; ordering matters. |
| Payment system | 0 | 1–5 min for reads; 5–15 min for writes | Money cannot be lost; brief unavailability is acceptable. |
| Ticket booking | 0 for confirmed reservations | 5–15 min | Held seats may release on failure; confirmed do not. |
| Analytics dashboard | 15–60 min | 1+ hour | Async pipelines; users tolerate gaps. |
| Media platform | 0 for upload metadata, async for blob | 5–10 min for serve | CDN keeps serving even if origin fails. |
| Feature flag service | 0 (the flag config) | seconds | Stale flag values are usually fine; serve from cache. |

### How to State Them in an Interview

> "For acknowledged orders, RPO is zero and RTO is 5 minutes. We get RPO=0 by sync replication of the order log to a second region in the same continent, paying ~10 ms on the write path. We get RTO=5 minutes by precomputed promotion and a 30-second DNS TTL plus client-side retry. For derived state like search index and feed, RPO is 5 minutes and RTO is 1 minute — we rebuild from the order log."

That sentence is the staff-level signal.

---

## 14. Failover Design

Failover is a **sequence of steps**, each of which can fail. Walking the sequence aloud is more valuable than naming a product.

![Failover sequence with detect, fence, promote, route, drain, validate, communicate](assets/multi-region-and-disaster-recovery/failover-sequence.svg)

### The Sequence

1. **Detect.** Multiple external probes flag the region as unhealthy across read and write health. Single-source health is unsafe.
2. **Decide.** Either auto (if confidence is high and blast radius is small) or human (if money / data correctness is at stake). Many staff teams keep failover one-click but human-triggered.
3. **Fence the old primary.** Revoke its lease, demote it via the control plane, block its egress, increment its generation/epoch so its writes will be rejected by replicas. If you cannot fence it, you must wait until you are sure it is dead — partial liveness is the dangerous case.
4. **Choose the new primary.** Usually pre-decided (the warm standby with the lowest replication lag). Record the replication position at promotion as the **RPO realized**.
5. **Promote.** The standby becomes writable. Any read-only state in the rest of the system gets the new primary's identity (DNS, service mesh, app config).
6. **Update routing.** Shift traffic. Mind DNS TTLs, sticky sessions, client-side caches.
7. **Drain and retry in-flight requests.** Clients should retry idempotently; non-idempotent requests need a clear reconcile story.
8. **Recover background jobs.** Workers must rebind to the new primary. Jobs running against the old primary must be marked as in-doubt.
9. **Validate.** Synthetic probes from outside the region confirm both reads and writes; replication to other standbys starts in the new direction.
10. **Operate in degraded mode if needed.** Some features may be read-only or off (e.g., new signups disabled).
11. **Communicate.** Internal: incident channel, post-mortem queue. External: status page, customer email if SLA-bearing.

### Auto vs Manual

| Auto failover | Manual failover |
| --- | --- |
| Good when blast radius is small and detection is reliable (cache, stateless API, regionally-cellularized service). | Good when data correctness is at stake (databases, payments) and a false positive is worse than waiting. |
| Risk: a network partition between probes and region triggers unnecessary failover. | Risk: human latency adds to RTO. |
| Needs strong fencing. | Still needs strong fencing. |

**Common mistake.** Promoting before fencing. The most expensive multi-region incident is two primaries.

**Interview signal.** You say "fence first, promote second" and you can list the actual fencing mechanism (lease revoke, epoch bump, network policy).

---

## 15. Failback Design

Failback is usually harder than failover. During failover, you had two regions and you stopped using one. During failback, you have two regions that **disagree about reality** and you have to reconcile them.

### What Happened During Failover

- New primary accepted writes for hours.
- Old primary may have accepted a small number of writes immediately before being fenced (the lost RPO).
- Replication is now reversed (or paused).

### The Failback Steps

1. **Decide whether to fail back at all.** Often the right answer is "stay on the new primary; let the old one become the standby." Failback for failback's sake is risk for nothing.
2. **Quiesce the old primary** completely (it must not be writable when re-seeding starts).
3. **Re-seed** the old primary from the new primary. Snapshot + tail-replay, or full reverse replication.
4. **Reconcile divergence.** Writes that the old primary briefly accepted but were never replicated must be:
   - **Replayed** if the schema allows idempotent re-application; or
   - **Quarantined** in a reconciliation queue for human review; or
   - **Dropped** with customer notification, if the product accepts it (rare).
5. **Gradual traffic shift.** Send 1%, 10%, 50% to the old primary as a read-only validator first, then writes.
6. **Watch for surprises.** Old caches, sticky sessions, background workers may still point at the wrong primary.
7. **Plan a rollback.** If failback misbehaves, you must be able to flip back to the new primary instantly.

### Why It Is Hard

- The divergence window contains real customer data with no automated answer.
- Cross-region replication lag during the catch-up phase blocks the cutover, sometimes for hours.
- Tooling for "failback" is usually less rehearsed than for "failover."

**Common mistake.** Treating failback as the reverse of failover. It is not — failover was an emergency; failback is an audit.

**Interview signal.** You explicitly mention reconciling the writes that briefly happened on the old primary, and you consider not failing back.

---

## 16. Network Partitions

A partition is the case the textbooks talk about and the real world avoids talking about. Be specific about which partition and what your system does in each case.

| Partition | What is broken | What clients see | What the system should do |
| --- | --- | --- | --- |
| **Region A ↔ Region B unreachable** | Inter-region link down. | Both regions seem healthy to local clients. | Continue serving region-local operations; cross-region writes block or queue. Reads of replicated data serve stale. No promotion (both think they are healthy). |
| **Clients reach both, regions cannot reach each other** | Same as above, but each region may try to "take over." | Some clients write A, some write B. | Critical: a deterministic primary must be defined or both regions must refuse to act as primary. Fencing must prevent dual-leader. |
| **Replication broken, app traffic works** | Data layer disconnected, but app servers can talk. | Looks fine; data diverges silently. | Alert on replication lag exceeding RPO; demote one region to read-only; do not auto-fail over (data plane is healthy). |
| **Control plane down, data plane alive** | Cannot deploy, cannot reconfigure, cannot fail over. | No customer impact for serving. | Stay static; do not panic-restart anything; respect existing config. **Static stability**. |
| **Global LB has stale health** | Routing thinks dead region is alive (or vice versa). | Some traffic black-holes; some retries succeed. | Clients must retry across regions; LB must use multi-vantage health, not local. |
| **Asymmetric: A can reach B, B cannot reach A** | Replication direction broken in one direction. | One side drifts. | Detect via lag in both directions; treat as a full partition until proven otherwise. |

### Partition Behavior is a Design Choice

CAP forces a choice during a partition: do you sacrifice **C** (correctness) or **A** (availability) for the partitioned operation? You do not pick this once; you pick it **per operation**.

- Money movement: pick C. Refuse the write.
- Feed scroll: pick A. Serve stale.
- Username allocation: pick C. Refuse the signup.
- Inventory decrement: depends on whether you can afford to oversell.

**Common mistake.** Not stating which side of CAP each operation falls on, then quietly choosing differently when pressed.

**Interview signal.** "These operations fail closed during a partition; these fail open with stale data; here is the alert path."

---

## 17. Split Brain and Fencing

Split brain is the state where two regions both believe they are primary and both accept writes to the same data. The result is unrecoverable divergence — or at least, unrecoverable without compensating actions a customer can see.

![Split brain prevented with leases, epochs, and fencing tokens](assets/multi-region-and-disaster-recovery/split-brain.svg)

### Why Two Primaries Are Dangerous

Two primaries means two independent serializers for the same fact. They cannot order each other's writes, so concurrent updates produce two valid-but-different histories. There is no merge function that recovers the customer's intent in general.

### Defenses

| Mechanism | Definition | Example |
| --- | --- | --- |
| **Lease** | Time-bounded permission to be primary; expires automatically. | "You are primary for the next 30s; renew or you lose it." |
| **Fencing token** | Monotonically increasing ID issued at promotion; storage rejects writes with stale tokens. | Token 42 promoted; old primary's writes carry token 41 → rejected. |
| **Generation number / epoch** | Each leadership term has an integer; replicas track the highest. | Old leader epoch 7, new leader epoch 8 — replicas reject epoch 7 writes. |
| **Quorum-based leadership** | A leader exists only if a majority of replicas agree. | Raft/Paxos. A minority cannot create a second leader. |
| **STONITH (Shoot The Other Node In The Head)** | Physically/logically disable the old primary before promotion. | Revoke its IAM credentials, cut its network. |
| **Control-plane ownership** | A separate small consensus store decides who is primary. | etcd/Zookeeper holds the truth; data nodes ask it. |

### Why "We Use Raft" Is Not Enough

Raft prevents two committed leaders **inside the Raft cluster**. It does not stop:

- A misconfigured client connecting to the wrong cluster.
- A human running a manual promote on a region while the leader still thinks it leads.
- An asymmetric partition that lets the old leader serve a few writes before its lease expires.

Fencing tokens propagated to storage are what actually stop those.

**Common mistake.** Relying on time-based assumptions (sleep 30s before promoting). Clocks lie under load.

**Interview signal.** You name a specific token or epoch that storage checks on every write, and you can describe the order: fence → wait for fence to take effect → promote.

---

## 18. Global IDs, Clocks, and Ordering

Multi-region forces you to think about identity and time as first-class problems.

### Global Unique IDs

| Scheme | How it works | Pros | Cons |
| --- | --- | --- | --- |
| **UUID v4 (random)** | 122 random bits. | Trivially unique without coordination. | No locality, not sortable, large index entries. |
| **Snowflake-style** | `[timestamp][region/datacenter][machine][seq]`. | Sortable, locality-encoded, small. | Time skew bugs; sequence overflow under bursts. |
| **ULID / KSUID** | Timestamp + random. | Sortable, allocator-free. | Same skew issues if you rely on order. |
| **Region-prefixed allocator** | Each region owns a range. | No collisions; cheap. | Range exhaustion; tenant migration is annoying. |
| **Global allocator (e.g., ZooKeeper)** | Central monotonic counter. | True monotonic, dense. | Single point of write coordination. |

A common, defensible default: **Snowflake-style with region bits**, so an ID alone tells you its origin region and its timestamp.

### Clock Skew

- Wall-clock skew across regions is typically tens of milliseconds with NTP, can blow up to seconds under failure.
- Skew breaks LWW silently — a slower-clock region's writes will lose to a faster-clock region.
- Skew breaks audit ordering — your "happened-before" relation is wrong.

### Defenses

| Defense | Idea |
| --- | --- |
| **Hybrid Logical Clocks (HLC)** | Combine wall-clock with a logical counter that advances on receive. |
| **Per-key sequence numbers** | Each key's history is ordered by its owner, not by wall clock. |
| **TrueTime / bounded uncertainty** | If you can bound clock skew with hardware, you can serialize commits by waiting out the bound. |
| **Logical event order from a log** | The log's offset is the canonical order. Wall clock is metadata. |

### Idempotency Across Regions

- Every external mutation should carry a client-supplied idempotency key.
- Dedupe table must be **regionally writable but globally consulted**. Pattern: write a dedupe entry in the owner region with the key; remote regions check it before processing a duplicate.
- Idempotency keys must outlive replication lag. A 1-minute window is too short; an hour is usually safe.

**Common mistake.** Trusting wall clocks for ordering. They are wrong under load, during failover, and after VM migration.

**Interview signal.** You distinguish "physical time" from "logical order from the log" and pick the right one.

---

## 19. Multi-Region Caches, Queues, and Search

These are usually the systems that quietly break first.

### Caches

| Concern | Behavior |
| --- | --- |
| **Regional cache** | One Redis/Memcached per region; misses go to the local replica. |
| **Global invalidation** | A change in region A must invalidate caches in region B. Pattern: publish invalidations on a global topic. |
| **Cache warming after failover** | The standby's cache is cold; expect a thundering herd of misses on first promotion. Pre-warm hot keys before flipping traffic. |
| **Cross-region cache reads** | Almost always a bad idea — the latency negates the cache. |

### Queues / Event Logs

| Concern | Behavior |
| --- | --- |
| **Regional queue** | Producers and consumers in the same region; ordering and throughput stay local. |
| **Cross-region mirroring** | Tools like MirrorMaker (Kafka) replicate topics; lag is the cross-region replication lag. |
| **Consumer failover** | Consumers in region B should not consume the same partition concurrently with region A's consumers. Use exclusive consumer groups per topic copy. |
| **Duplicate event processing** | Mirrored events can be re-delivered; consumers must be idempotent on event ID. |
| **Ordering** | Cross-region replication preserves per-partition order, not global order. Design accordingly. |

### Search Index

| Concern | Behavior |
| --- | --- |
| **Per-region index** | Build the search index in each region from regional events. |
| **Rebuild from source of truth** | Indices must be reproducible; never the SoT. |
| **Projection lag** | Lag between SoT write and index visibility is a product fact (e.g., "your new post may take 30s to be searchable"). |
| **Failover** | If you fail over to a region with a colder index, expect lower recall until catch-up. |

**Common mistake.** Treating the queue as the source of truth for cross-region replication and forgetting that the queue itself can lag or split.

**Interview signal.** You name "events drive projections per region; the projection is rebuildable; queues are mirrored not shared."

---

## 20. Degraded Modes

The most expensive failure modes are the ones where the system silently shifts from "correct and available" to "incorrect but available." Design explicit degraded modes.

![Degraded mode ladder from full service down to read-only](assets/multi-region-and-disaster-recovery/degraded-modes.svg)

### The Ladder

| Mode | What it means | Use when |
| --- | --- | --- |
| **Full service** | All operations available, fresh data, no warnings. | Normal. |
| **Stale reads allowed** | Reads from a replica that may be lagging. Inform UI. | Local replica caught up, primary far. |
| **Read-your-writes off** | Reads may miss the user's own write briefly. | Heavy read fanout, lag spike. |
| **Read-only** | No writes; reads continue. | Primary lost; standby read-only until promotion confirmed. |
| **Write-queue mode** | Writes accepted into a durable queue; processed when primary recovers. | Best for "low-stakes" writes (likes, comments). Not for money. |
| **Local-only mode** | Region operates without cross-region calls; cross-region features disabled. | Inter-region link down. |
| **Disable risky operations** | Sign-up, large-value transfer, password reset suspended. | Identity/idempotency store unreachable. |
| **Fail closed** | Refuse the operation. | Money, auth, anything where wrong is worse than unavailable. |
| **Fail open** | Allow with a known-bad default. | Rate limiter, feature flag (default safe) — only when fail-open does not violate a security or money invariant. |
| **Regional brownout** | Reduce traffic to a region to recover. | Partial overload; not a regional outage. |

### Worked Examples

- **Stripe-style payments** during a degraded mode: fail closed on new charges, still allow refunds (idempotent, rare).
- **Feed** during a degraded mode: serve stale feed; show "Updated 5 min ago" badge.
- **Rate limiter** during a degraded mode: fail open with a regional cap; never serve unlimited.
- **Auth** during a degraded mode: rely on signed tokens (validatable locally); fail closed on revocation if the deny-list is unreachable.

**Common mistake.** Having no degraded mode at all, so the only choice during partial failure is "full service" or "down." Reality is everything in between.

**Interview signal.** You can name three degraded modes per worked example and pick which to enter at which threshold.

---

## 21. Observability and Operations

Multi-region without strong observability is operating blind. The minimum set:

### Metrics

| Metric | Why |
| --- | --- |
| Regional availability (per operation, per region) | Detects regional degradation. |
| Global request latency (p50/p95/p99) | Detects routing or replication issues. |
| Regional error rate | Distinguishes one-region issue from global issue. |
| Replication lag (per replica, per stream) | Measures realized RPO. |
| Replication backlog (bytes/events) | Forecasts catch-up time. |
| RPO estimate (current lag) | Live RPO, not aspirational. |
| Failover time (drill metric) | RTO in practice. |
| Recovery progress (catch-up rate) | When failback is safe. |
| Conflict count (multi-leader / CRDT) | Hidden data drift. |
| Stale read age | Distribution of "how old was the data the user saw?" |
| Queue lag (per partition, per region) | Pipeline health. |
| Cross-region traffic volume | Detects routing leaks. |
| DNS / global LB health | Routing layer integrity. |
| Synthetic probes per region | External vantage truth. |

### Alerts

- Replication lag > RPO/2 (warning) or > RPO (page).
- Probe failure from multiple vantage points (page).
- Replication direction wrong after failover (page).
- DNS TTL < expected (warning — should be small).
- Sustained cross-region traffic spike to a non-owning region (warning — routing leak).

### Operations

| Practice | Why |
| --- | --- |
| **Game days** | Practice cross-region failure scenarios on a real-but-isolated environment. |
| **Failover drills** | Quarterly minimum. The first real failover is a drill; if it has never been drilled, it will fail. |
| **Restore drills** | Periodically restore from backup to a clean region; verify checksums and replay logs. |
| **Runbooks** | Step-by-step actions per scenario. Tested by someone other than the author. |
| **Tabletop exercises** | Walk through "region X is down" on paper. Reveals decision-making gaps faster than tech drills. |
| **Chaos engineering** | Inject partition / latency / replication lag in lower environments. |

**Interview signal.** You mention drills by name and acknowledge that an undrilled failover is theoretical.

---

## 22. Worked Examples

For each: regional vs global, source of truth, routing, replication, consistency, conflict behavior, RPO/RTO, failover/failback, staff tradeoff.

### 22.1 URL Shortener (global redirects)

- **Operations.** `create(longUrl) → short`, `resolve(short) → longUrl`, optional `delete(short)`.
- **Regional vs global.** `resolve` is global read; `create` is global write of an immutable mapping.
- **Source of truth.** A globally consistent allocator for `short` (or a region-prefixed allocator that never collides).
- **Routing.** Latency-based for resolve. For create, hit the user's nearest region; the allocator either lives there with a regional prefix, or is a global single-leader for the counter.
- **Replication.** Mappings replicate async to all regions; reads from local cache + local replica.
- **Consistency.** Create is strongly consistent (uniqueness invariant). Resolve is eventually consistent (a brand-new short may take seconds to appear in another region).
- **Conflict.** None for resolve (immutable). None for create if region-prefixed.
- **RPO / RTO.** RPO=0 on the allocator (must not duplicate codes). RPO=seconds on the replication of mappings. RTO=minutes for create, seconds for resolve (cache + CDN).
- **Failover.** If create allocator region dies, fail over to a standby with the next range pre-allocated. Resolve continues from regional replicas.
- **Failback.** Reconcile any rare in-flight allocations; usually trivial because the allocator is small.
- **Staff tradeoff.** Most teams pick **region-prefixed allocators** to avoid a global write hop for create — pay a small URL length cost; gain regional autonomy. You should name that as the explicit choice.

### 22.2 Slack-style Chat

- **Operations.** `sendMessage(room, text)`, `listMessages(room, cursor)`, `editMessage`, `presence`.
- **Regional vs global.** Workspaces are pinned to a home region. Messages are region-local.
- **Source of truth.** Per-workspace log, owned by that workspace's home region.
- **Routing.** Tenant-home-region: the client connects to its workspace's region.
- **Replication.** Workspace data is replicated within region (across AZs) sync; cross-region async for DR only. Other regions hold a cold or warm DR copy.
- **Consistency.** Strong per room (ordering); eventual for presence and unread counts.
- **Conflict.** Edits are LWW per message with version vectors as backup; presence is CRDT (last-seen).
- **RPO / RTO.** RPO=seconds, RTO=2 minutes for the workspace's region; presence can lose minutes safely.
- **Failover.** Promote the workspace's DR copy in another region; clients reconnect to the new region. Some recent messages may be lost (the RPO).
- **Failback.** Reverse replication; quiesce; cutover during quiet period; reconcile any divergent messages from the brief window when the failed region briefly accepted writes.
- **Staff tradeoff.** Pin workspaces, do not try to be active-active per workspace — message ordering is not worth the complexity of multi-leader.

### 22.3 Payment System

- **Operations.** `authorize`, `capture`, `refund`, `transfer`.
- **Regional vs global.** Money invariants are global. Account balances may be region-local for low-velocity accounts; high-value accounts may need stronger guarantees.
- **Source of truth.** A globally consistent ledger (often per-currency or per-region with a global reconciliation layer).
- **Routing.** Idempotency key drives routing: the region that first sees an idempotency key owns its outcome; other regions short-circuit via a dedupe lookup.
- **Replication.** Sync (or quorum) replication of the ledger across two regions on the same continent for RPO=0. Async to a third for DR.
- **Consistency.** Strong on debit/credit pairs (transactional). Eventual on reporting.
- **Conflict.** Prevented by single-owner accounts; transfers between regions use sagas or 2PC with compensating actions for failures.
- **RPO / RTO.** RPO=0 on acknowledged transactions, RTO=5 min for reads / 15 min for writes.
- **Failover.** Promote the synchronously replicated peer. No data loss for acknowledged writes. In-flight authorizations get a clear status: ACK'd ones are captured; non-ACK'd ones are rolled back via idempotency.
- **Failback.** Audit reconciliation runs comparing both regions' logs; anything that briefly committed on the old primary but not the new is escalated to a human.
- **Staff tradeoff.** Sync replication on the same continent (10 ms) is worth the latency for RPO=0; async to a third region for catastrophic DR. Active-active across regions for money is rarely worth the conflict surface.

### 22.4 Ticketmaster-style Seat Booking

- **Operations.** `holdSeat`, `confirmSeat`, `releaseSeat`.
- **Regional vs global.** Each event is owned by one region (its primary venue's region).
- **Source of truth.** The seat ownership for one event lives in one region; oversell prevention is local to that region.
- **Routing.** Event-pinned: all reservation traffic for an event routes to its home region.
- **Replication.** Sync within region; async to DR for visibility; reads from local replicas elsewhere are advisory ("looks available, confirm in home region").
- **Consistency.** Strong on `holdSeat` (one user wins). Eventual on the global "tickets available" counter.
- **Conflict.** Prevented by single owner. Holds expire after N minutes if not confirmed.
- **RPO / RTO.** RPO=0 on confirmed bookings, RTO ≤ 5 minutes for the event.
- **Failover.** Promote the synced replica; expired holds may be re-extended; never re-sell a confirmed seat.
- **Failback.** Reconcile any briefly-accepted holds on the old primary; if conflicting, contact customer.
- **Staff tradeoff.** Active-active here would silently oversell. Single-owner per event is the only honest design.

### 22.5 YouTube Media Platform

- **Operations.** `upload`, `transcode`, `serve`, `comment`, `like`.
- **Regional vs global.** Upload and metadata: globally writable with home-region ownership per channel. Blobs: globally replicated objects. Comments/likes: regional with cross-region fanout.
- **Source of truth.** Video metadata in channel's home region; blob in object storage replicated globally.
- **Routing.** Latency-based for `serve`; home-region for `upload`; nearest CDN edge for blobs.
- **Replication.** Object replication (async) for blobs; CDC for metadata; CRDT counters for views/likes.
- **Consistency.** Strong on "video exists / is allowed"; eventual on counts.
- **Conflict.** Counts use G-Counter CRDT (or sharded counters). Comments are append-only with idempotency keys.
- **RPO / RTO.** RPO=0 on upload metadata, RPO=minutes on blob, RTO=5 min for serve (CDN already absorbs most).
- **Failover.** Origin region failover does not stop edge serving; metadata flips to its peer.
- **Failback.** Object replication catches up automatically; metadata reconciles by event-log replay.
- **Staff tradeoff.** Counts cannot be strongly consistent globally without paying global write latency on every view. CRDT counters with periodic materialization is the right tradeoff.

### 22.6 Twitter Feed

- **Operations.** `post`, `follow`, `getFeed`, `like`, `retweet`.
- **Regional vs global.** Authoring is user-home-region; feed read is regional; follow graph is globally replicated.
- **Source of truth.** Posts in author's home region; follow graph globally async-replicated.
- **Routing.** User-home-region for write; latency-based for read.
- **Replication.** CDC from posts to per-region projections; follow graph globally fanned out.
- **Consistency.** Eventual for feed visibility; "your own post visible to you immediately" via session stickiness.
- **Conflict.** None (posts are append-only); likes are CRDT counters.
- **RPO / RTO.** RPO=minutes acceptable on feed visibility; RTO=1 min on read.
- **Failover.** Per-region feed projection is rebuildable; failover is just promoting the projector in another region.
- **Failback.** Backfill the projection from the event log.
- **Staff tradeoff.** Feed is a projection; never the source of truth. That single decision unlocks the whole multi-region story.

### 22.7 Feature Flag Service

- **Operations.** `getFlag(user, flag)`, `setFlag(flag, rule)`.
- **Regional vs global.** Flag definitions are globally replicated reference data; user evaluations are local.
- **Source of truth.** A small admin store (one region writes), replicated to all regions.
- **Routing.** Evaluations are 100% local; admin writes go to one region.
- **Replication.** Async to all regions; SDKs poll or subscribe to changes.
- **Consistency.** Eventual on rule changes; local cache serves during partition.
- **Conflict.** None (single writer).
- **RPO / RTO.** RPO=seconds (rare admin writes); RTO=seconds (SDK falls back to cached value).
- **Failover.** Admin region failover is rare and tolerable; data plane keeps serving from cache.
- **Failback.** Reverse replication; usually trivial.
- **Staff tradeoff.** Aggressively local. SDKs serve from in-process cache; the network is the failure surface, not the source of truth.

### 22.8 Global Rate Limiter

- **Operations.** `checkAndIncrement(user, action, limit)`.
- **Regional vs global.** Depends on the cap. Approximate global cap → regional counters with budget allocation. Hard global cap → cross-region coordination.
- **Source of truth.** Token bucket per (user, action) in the user's home region (best). Global tokens periodically rebalanced.
- **Routing.** User-home-region preferred; otherwise lossy regional allocation with reconciliation.
- **Replication.** None for the counter (regional). Periodic rollup for accounting.
- **Consistency.** Eventual.
- **Conflict.** Sharded; reconcile at rollup.
- **RPO / RTO.** RPO=N (one window's worth of counts), RTO=seconds (fail open with regional cap).
- **Failover.** Counters in standby region; freshly initialized buckets — may overshoot for one window.
- **Failback.** Drop counters or reconcile; usually drop.
- **Staff tradeoff.** Hard global cap is expensive; offer "approximate global cap" by default and a more expensive "hard cap" tier.

### 22.9 Product Catalog and Search

- **Operations.** `addProduct`, `updateProduct`, `searchProducts`, `getProduct`.
- **Regional vs global.** Catalog is globally replicated reference data; pricing may be region-local; inventory is warehouse-regional; search index is regional.
- **Source of truth.** Master catalog in one region; CDC streams to all.
- **Routing.** Reads are local; admin writes home-region.
- **Replication.** CDC + per-region search index build.
- **Consistency.** Eventual on catalog (seconds OK).
- **Conflict.** Single-writer; CRDT for product reviews if writable globally.
- **RPO / RTO.** RPO=minutes, RTO=minutes.
- **Failover.** Catalog source region failover; search keeps serving from local index.
- **Failback.** Re-replicate CDC from the new master.
- **Staff tradeoff.** Pricing is the trap — taxes and localization make pricing region-local; do not treat it as part of the catalog.

### 22.10 Workflow Engine

- **Operations.** `startWorkflow`, `signal`, `complete`, `queryWorkflowState`.
- **Regional vs global.** A workflow instance is owned by one region. Workflow types are global reference.
- **Source of truth.** Workflow event log in instance's home region.
- **Routing.** Workflow ID has a region prefix; routing reads it.
- **Replication.** Sync within region (durability); async to DR; cross-region signals get forwarded.
- **Consistency.** Strong per workflow (the log is the source of truth); eventual on signals from other regions.
- **Conflict.** None — single owner. Late signals from another region are queued at the owner.
- **RPO / RTO.** RPO=0 in region (sync within), seconds across; RTO=5 min for the region.
- **Failover.** Promote the DR copy; in-flight workflows resume from the log; some signals may be re-delivered (consumers must be idempotent).
- **Failback.** Reverse replication; reconcile any divergent steps.
- **Staff tradeoff.** Cross-region signals are the cost. Either accept seconds-of-latency on cross-region signals or design the workflow to stay region-local.

---

## 23. Decision Trees

When the interviewer pushes, walk the tree out loud.

### 23.1 Active-Passive vs Active-Active

```
Does the data have hard global invariants (uniqueness, money, oversell)?
├─ Yes → Active-passive (or single-leader with regional reads).
└─ No  → Can each fact be owned by exactly one region (user, tenant, shard)?
         ├─ Yes → Active-active with regional ownership.
         └─ No  → Is the data commutative (counters, sets, append-only)?
                  ├─ Yes → Active-active with CRDTs.
                  └─ No  → Active-passive; revisit the data model.
```

### 23.2 Sync vs Async Replication

```
Is RPO = 0 a requirement?
├─ Yes → Sync (or quorum). Prefer same-continent peer to bound latency cost.
└─ No  → Async. Set replication lag alerts at RPO/2.
         If write latency is also tight → semi-sync (local AZs sync, cross-region async).
```

### 23.3 Global Write vs Home-Region Write

```
Does the user/tenant have a stable home region (account-bound)?
├─ Yes → Home-region write; replicate async elsewhere.
└─ No  → Is there a uniqueness invariant?
         ├─ Yes → Global write through allocator or consensus.
         └─ No  → Local write with conflict resolution.
```

### 23.4 Quorum vs Single-Leader

```
Are writes bursty and concentrated on hot keys?
├─ Yes → Single-leader (quorum on hot keys collapses to the slowest replica).
└─ No  → Quorum is fine; tune R/W per durability target.
```

### 23.5 Conflict Prevention vs Resolution

```
Is the value lossy under merge (money, seats, usernames)?
├─ Yes → Prevent via single owner.
└─ No  → Mergeable type exists (CRDT, append-only)?
         ├─ Yes → Resolve via CRDT.
         └─ No  → Define explicit merge function or escalate to human.
```

### 23.6 Regional Cache vs Global Cache

```
Is the cached fact mostly read from one region?
├─ Yes → Regional cache.
└─ No  → Is it small and read-everywhere reference data?
         ├─ Yes → Per-region cache with global invalidation topic.
         └─ No  → Cache locally; accept duplicated computation.
```

### 23.7 Fail Open vs Fail Closed

```
Does failure increase risk to the user, the business, or a regulator?
├─ Yes → Fail closed (auth, money, rate caps that protect from abuse).
└─ No  → Fail open with a defined safe default (feed, search, ranking).
```

### 23.8 Automated vs Manual Failover

```
Is detection reliable across multiple vantage points?
├─ No → Manual.
└─ Yes → Is the blast radius of a wrong failover small (a single cell, stateless API)?
         ├─ Yes → Automated.
         └─ No  → One-click human-triggered.
```

### 23.9 Read-Only Degraded Mode vs Write Queueing

```
Are writes idempotent and tolerant of seconds-to-minutes of processing lag?
├─ Yes → Queue writes; ack after enqueue; process when primary returns.
└─ No  → Read-only mode; surface the state to UI.
```

---

## 24. Interview Rubric

Score yourself (1–5) on each. A staff-level answer scores 4+ across most rows.

| Dimension | 1 — Junior | 3 — Senior | 5 — Staff |
| --- | --- | --- | --- |
| **Operation classification** | "The service is active-active." | Reads vs writes named. | Each operation classified, ownership stated. |
| **Regional/global boundary** | Single store everywhere. | Some facts called global. | Every fact placed in a class with a reason. |
| **Data ownership** | Implicit. | Database is the primary. | Per-fact owner; ownership is a routing input. |
| **Routing strategy** | "DNS does it." | Latency or geo. | Routing matches ownership; failure mode of routing layer named. |
| **Replication choice** | "We replicate." | Sync vs async. | Per-fact mode tied to RPO. |
| **RPO/RTO clarity** | Not stated. | Single global number. | Per data class, tied to product. |
| **Partition behavior** | Not discussed. | "We use Raft." | Per-operation C-vs-A choice, fencing named. |
| **Failover design** | "Promote standby." | Sequence named. | Detect → fence → promote → route → validate; auto vs manual justified. |
| **Failback design** | Not discussed. | Reverse replication. | Reconciliation strategy for divergent writes; "stay on new primary" considered. |
| **Conflict handling** | LWW. | LWW vs CRDT distinction. | Per-fact prevent/merge/escalate choice with worked example. |
| **Data residency** | Not discussed. | Mentioned. | Boundary respected in analytics, ML, support tools. |
| **Degraded mode** | Up or down. | Read-only mentioned. | Ladder defined with per-feature fail-open vs fail-closed. |
| **Observability** | "We monitor." | Lag and error rate. | RPO metric live; drills named; runbooks tested. |

---

## 25. Drills

Each drill: design only the **multi-region/DR strategy**, not the entire system. Compact model answer follows.

### Drill 1 — Multi-region URL shortener

**Prompt.** Design DR for a service that does 100k QPS of redirects globally and 100 QPS of creates. RPO/RTO?

**Model answer.** Creates use region-prefixed Snowflake allocator (no global hop). Mappings replicate async to all regions; CDN caches redirects (5-min TTL, immutable mappings — could be infinite). RPO=0 on the allocator (region-local), seconds on mapping propagation. RTO=seconds for redirects (CDN absorbs), minutes for creates. Failover: standby in nearest region; promote allocator with new prefix range.

### Drill 2 — EU-resident user profile

**Prompt.** User profiles for EU users must stay in EU. The service is global. How?

**Model answer.** Each user pinned to a home region (EU users → EU cell). Profile data stays there. A globally replicated metadata table (`user_id → home_region`) routes non-home regions to fetch via the home region. PII payload never crosses; only opaque identifiers do. Right-to-erasure deletes the home record and the metadata pointer; analytics is pseudonymized regional.

### Drill 3 — Cross-region payment idempotency

**Prompt.** A merchant retries a charge in a different region than the original. How do you prevent a double charge?

**Model answer.** Idempotency key is hashed to a region (or to a global dedupe table). On retry, the new region's gateway checks the dedupe store before processing. If the key exists, return the original result; if not, forward to the owning region (the region that first saw the key). Owner region is the only place the charge can be authorized. Dedupe entries live well beyond replication lag (24h).

### Drill 4 — Slack message ordering during failover

**Prompt.** A workspace's home region fails. Messages were being sent. How do you avoid lost or reordered messages?

**Model answer.** Workspace writes go to its home region's leader (sync within region). DR region holds an async copy. On failover: fence old leader (epoch bump), promote DR (record the position as the RPO realized), clients reconnect and retry unacknowledged sends with idempotency keys. Ordering: the new leader continues the log from the promoted position; later replays from the old region are quarantined for reconciliation, not auto-applied. Customer-visible: messages between failure and promotion may be missing (RPO window); deduped retries make up most of them.

### Drill 5 — Inventory across two warehouses

**Prompt.** Two warehouses serve two regions. Stock is fungible; orders can come to either region.

**Model answer.** Each SKU is owned by one warehouse (region) at a time. Cross-region orders are routed to the owning region. Cross-region rebalance is a serialized operation: reserve N units in source, transfer to destination, decrement source. Never two regions decrementing the same SKU concurrently. Reservations have TTL so failed orders release. RPO=0 on confirmed orders.

### Drill 6 — Feature flag rollback during a partition

**Prompt.** A flag is flipped on globally. Rollback during a US-EU partition?

**Model answer.** Flag definitions are async-replicated reference data with a single writer region (say, US). EU SDKs run from their local cache, refreshed on a poll. To roll back during a partition: writer in US flips the flag; replication queue holds the change for EU. SDKs in EU continue with the pre-change value until the partition heals. To force rollback in EU before heal: a manual operator action against EU's cache server (an explicit override). Default behavior: serve last good value; no fail-open to "all on" or "all off."

### Drill 7 — Choosing replication mode for a feed

**Prompt.** Feed posts have RPO=1 min, p99 write latency target 100 ms.

**Model answer.** Sync replication to a same-region AZ peer (RPO=0 within region). Async cross-region with lag alerts at 30s. p99 write latency stays at low double digits ms (no cross-region wait). Cross-region projection of feed is rebuildable; RPO=1 min on the projection is well within budget.

### Drill 8 — When NOT to be active-active

**Prompt.** A B2B SaaS team proposes active-active for everything. Push back.

**Model answer.** Three classes break: (1) global uniqueness (account email, tenant slug) — needs single owner or consensus; (2) audit invariants — money or admin actions; (3) any operation with a hard cap (quotas, license seats). Recommend cell-per-region with tenants pinned to a home region; per-operation ownership; reserve "true" active-active for stateless reads and CRDT-friendly data.

### Drill 9 — Failback after a 6-hour outage

**Prompt.** Region A was out for 6 hours; B served. How do you fail back?

**Model answer.** First decision: do you need to fail back? Often, no — promote B permanently and demote A to standby. If yes: (1) quiesce A; (2) full re-seed from B; (3) reverse async replication; (4) catch up until lag is stable and small; (5) gradually shift reads to A for a soak period; (6) shift writes during a quiet window with rollback ready; (7) reconcile any writes A briefly accepted during the failure window (likely manual quarantine queue).

### Drill 10 — Split brain in a multi-leader DB

**Prompt.** A multi-leader DB had a partition; both sides accepted writes to the same row.

**Model answer.** Two flavors: (a) the writes are commutative (CRDT-friendly) → merge automatically and surface conflict count; (b) they are not → quarantine both versions, escalate. Long term: identify the row class; if it must be unique-owner, move it out of multi-leader. The lesson is that multi-leader is safe only on facts that can merge; using it for "everything" is a bug, not a topology.

### Drill 11 — Stale reads after promotion

**Prompt.** After failover, users complain that their settings were rolled back.

**Model answer.** RPO window: the promoted replica did not have the user's latest write. Mitigations: (1) on reconnect after failover, surface "your last 30 seconds of changes may need re-saving"; (2) replay any client-side pending writes (PWA store / idempotency key store); (3) for write-heavy users, route to a region with sync replication; (4) document the RPO clearly in product. The fix is not "make replication faster" — it is "make the customer's intent durable on the client side."

### Drill 12 — Hot tenant in a multi-tenant SaaS

**Prompt.** One tenant generates 40% of write traffic. They are in `us-east-1`. They want EU residency.

**Model answer.** Move them. Migration plan: mark tenant read-only in US; snapshot and ship; replay tail; flip directory atomically; open writes in EU; validate; keep US as DR for a grace period. Cap tenant size with cells: very large tenants get their own cell with explicit residency.

### Drill 13 — DNS failover RTO

**Prompt.** DNS TTL is 5 minutes. Engineering claims RTO is 30 seconds.

**Model answer.** Wrong. RTO is bounded by client cache + DNS TTL + browser/OS DNS quirks. Either drop TTL to 30s (cheap, increases DNS QPS) or move to anycast / a global L7 LB that does not depend on client DNS for failover. Mention that some resolvers ignore TTL anyway, and that clients with long-lived sockets (gRPC, websocket) need explicit reconnect logic.

### Drill 14 — Cross-region rate limit

**Prompt.** Implement a hard cap of 1000 req/s/account globally.

**Model answer.** Three options. (a) Single global counter (Redis) — simple but a single failure point and a write hop per check. (b) Pre-allocated buckets per region — accurate to within bucket size, no hop. Allocator periodically rebalances based on usage. (c) Approximate via local counter + periodic reconciliation, fail-closed when uncertain. Staff answer: pick (b), document the inaccuracy bound (one bucket window), and offer (a) only for premium tier. (c) is the fail-open path during partition.

### Drill 15 — Event log replication

**Prompt.** Kafka topics power downstream services. How do you replicate to a DR region?

**Model answer.** MirrorMaker-style mirroring per topic; consumer groups per region (not shared). Per-partition ordering is preserved; global order is not. Downstream consumers are idempotent on event ID. RPO equals mirror lag. On failover: switch consumers to the DR cluster; expect some duplicate processing of in-flight events that mirrored just before / after the cut. Failback: re-mirror in reverse, deduplicate against a watermark.

### Drill 16 — Authentication during regional outage

**Prompt.** Auth service is in `us-east-1`. The region is down; users in EU cannot log in.

**Model answer.** Tokens (JWT-style) signed by a regional key that EU can validate locally. Refresh and login require the home region — degrade gracefully: existing tokens keep working; new logins for EU users go to the EU auth replica if it has a synced copy of the user. Revocation list must replicate eagerly (small, append-only). Never extend token TTL just to cover the outage — that creates security holes.

### Drill 17 — Cache warming after failover

**Prompt.** Standby cache is cold. Failover causes cache misses and origin overload.

**Model answer.** Pre-warm by replaying a stream of hot keys to the standby cache periodically (top-N by access). On failover: traffic shifts incrementally (1% → 10% → 50% → 100%) to allow gradual cache fill. Origin protected by per-key singleflight (one fetch per key while others wait). Optionally: stale-while-revalidate on the standby — serve a slightly older value while filling.

### Drill 18 — RTO budget breakdown

**Prompt.** Target RTO=2 minutes. Where does it go?

**Model answer.** Detect (multi-vantage health flagging): 15s. Decide (auto or human one-click): 30s. Fence + promote: 15s. Update routing (DNS TTL or LB): 30s. Drain and retry: 15s. Validate: 15s. Total: ~2 minutes if everything works. Each block has a failure path that doubles its budget; the realistic RTO is 1.5–2x the sum on a good day.

### Drill 19 — Sync replication and a slow peer

**Prompt.** Sync replication to a same-continent peer; the peer slows down (disk pressure). Writes hang.

**Model answer.** Sync waits for the peer; latency degrades. Two designs: (a) automatically demote sync to async after threshold (RPO drops temporarily; alert immediately); (b) keep sync, fail writes (RPO preserved; availability drops). Choice depends on the data: payments → (b); profile → (a). Either way, alert and surface a degraded-mode banner.

### Drill 20 — Designing a global API gateway

**Prompt.** Build a global API gateway routing to regional backends.

**Model answer.** Anycast or geo-DNS to nearest edge; edge terminates TLS, authenticates with locally-validatable token, then routes to the appropriate **owning** region based on the request shape (path + user/tenant home). Caches small, deterministic responses at the edge. Health-checks each backend from multiple POPs. On regional backend failure: shift to peer region for stateless ops; refuse with 503 for owner-only ops (state where they should retry). Never silently route a write to a non-owner — that creates dual-leader risk.

---

## 26. Staff-Level Follow-Up Questions

Be ready for each in a 1–2 minute answer.

| Question | Expected answer shape |
| --- | --- |
| Which operations are regional and which are global? | Classify each op; name the source of truth per fact; declare the home region rule. |
| What happens during a region-to-region network partition? | Per operation: continue, queue, refuse, serve stale. Mention what does **not** fail over. |
| What is your RPO and RTO? | Per data class, tied to product. State how the replication mode produces the RPO. |
| Can two regions accept the same write? | Only if the data is commutative (CRDT) or partitioned by owner; otherwise no, and the single owner is named. |
| How do you prevent split brain? | Lease + fencing token + epoch propagated to storage; fence before promote. |
| What data can be lost after failover? | Anything not yet replicated to the promoted node — typically last 0–N seconds of async writes. State the bound. |
| How do users get read-your-writes after routing changes? | Sticky session, primary-only reads for N ms, or token-based RYW with replica catch-up wait. |
| What happens to in-flight jobs during failover? | Idempotent retry on the new primary; non-idempotent jobs go to in-doubt and are resolved by audit. |
| How do you fail back safely? | Quiesce → re-seed → reverse replication → soak → cutover; consider not failing back. |
| What if replication lag is 15 minutes? | RPO is 15 minutes. Alert at half. Investigate and throttle writes if it does not catch up. Failover risk is now 15 minutes of data loss. |
| What must fail closed? | Money, identity uniqueness, oversell-prone allocations, authorization decisions on revoked tokens. |
| What can serve stale? | Feeds, search, dashboards, recommendations, presence, public catalog — anything where wrong-but-old is acceptable to the user. |
| How do you migrate a tenant between regions? | Quiesce → snapshot → ship → tail-replay → atomic directory flip → open writes → validate → drop source. |
| How do you test all of this? | Failover drills, restore drills, game days, partition injection, RTO measurement on every drill. |

---

## 27. Final Cheat Sheet

**Frame**

- Multi-region is a correctness, ops, and product problem. Pick what to optimize **per operation**, not per service.
- Classify every operation: read/write, regional/global, prevent/merge.

**Forces**

- Latency ↔ availability ↔ correctness ↔ compliance ↔ ops simplicity. No design wins all five.

**Loop (14 steps)**

1. List ops → 2. Classify → 3. Source of truth → 4. Regional vs global → 5. Latency/availability targets → 6. RPO/RTO → 7. Replication mode → 8. Routing → 9. Consistency model → 10. Conflict handling → 11. Failover → 12. Failback → 13. Degraded modes → 14. Observability + drills.

**Defaults that travel**

- Default to **regional ownership** of facts; promote to global with a reason.
- Default to **async replication** with semi-sync within a region.
- Default to **single owner** for any value with a hard invariant (money, uniqueness, hard caps).
- Default to **fail closed** for money and auth; **fail open** with safe defaults for reads.
- Default to **manual one-click failover** for stateful systems; **auto** for cellularized stateless.

**RPO/RTO menu**

- Sync replication → RPO=0, +RTT on write.
- Async → RPO = current lag.
- Semi-sync → RPO=0 in region, async across.
- Backup-only → RPO=hours.
- Quorum across regions → RPO=0, write latency = median RTT to majority.

**Failover sequence**

Detect (multi-vantage) → Fence (token/epoch) → Promote (record RPO realized) → Route (mind TTLs) → Drain & retry → Validate → Communicate.

**Failback sequence**

Quiesce → Re-seed → Reverse replication → Catch up → Soak → Cutover → Reconcile divergent writes. Often: don't fail back.

**Active-active checklist (before claiming it)**

- Each fact has one owning region OR is commutative.
- Conflicts have a defined resolver (CRDT / version vector / merge fn / escalate).
- Routing matches ownership.
- Single-owner facts have fencing in place.
- Degraded modes defined per operation.

**Words to never say without elaboration**

- "Deploy in multiple regions" — say *which* regions own *which* facts.
- "Use a global database" — name the cost on every write and the failure mode under partition.
- "DNS failover" — name the TTL and the routing layer's own failure mode.
- "Active-active" — name which operations are active-active and which are single-owner.

**One-liner closer**

> "Per fact, I decide ownership and replication mode; per operation, I decide consistency and partition behavior; per region, I decide degraded mode; per outage, I follow detect-fence-promote-route-validate and accept that failback is its own project."
