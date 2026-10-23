# Partitioning and Sharding

This is the F6 companion note. [Data Modeling and Key Design](../03-data-modeling/01-data-modeling-and-key-design.md)
answers *what is the key*. [Index Design](../03-data-modeling/03-index-design.md) answers *what access path serves
this query on one node*. This note answers the question both of those notes quietly assume
away: **when one node stops being enough, how does the table itself get split across many,
and what changes at the storage-engine level when it does?** Read it linearly the first
time.

---

## 1. Why One Node Stops Being Enough

You did everything the previous notes asked. You modeled access patterns, picked a
sequential narrow primary key, added the one composite secondary index ESR demanded, made
it covering, kept the planner happy. The table is fast on one machine.

Then the table outgrows the machine. The `orders` heap from the index-design note is no
longer 15 GB and 50 M rows. It is **5 billion rows and 1.5 TB**, and growth is not slowing.
Your single primary is on the largest instance the cloud sells, and you are running into
**three walls at once**:

1. **Capacity** — the working set is bigger than RAM, the dataset is bigger than the
   biggest reasonable single SSD, and `VACUUM` / compaction can no longer keep up between
   peak windows.
2. **Write throughput** — one CPU's worth of WAL and B+ tree maintenance caps your write
   rate. You can squeeze a single primary to ~50–80k single-row writes/s on serious
   hardware. Past that, no amount of indexing genius helps.
3. **Blast radius** — a single primary failure takes 100% of users down for the duration
   of failover. Replicas help reads, but every replica also still has to hold the entire
   dataset and replay every write.

![One node hits capacity, throughput, and blast-radius walls; replicas don't move any of them](assets/partitioning-and-sharding/one-node-three-walls.svg)

It is tempting to call this a "scaling" problem and reach for read replicas. Read replicas
absolutely do scale reads — that is exactly what they do — but they do not move any of
these three walls:

| Wall | Why replicas don't fix it |
|---|---|
| Capacity | every replica is a *full copy* of the dataset; the per-node footprint is unchanged |
| Write throughput | every replica must replay every write — moving the bottleneck, not removing it |
| Blast radius | replicas protect against *node loss* of one shard's data; they don't reduce the user share affected by a primary outage |

There is one move that opens all three walls at once: **stop trying to put all the rows on
one node.** Split the table into N pieces, place each piece on a different node, route each
key to its piece. Now each node holds 1/N of the data, absorbs 1/N of the writes, and a
single node failure takes down 1/N of users.

That move is **partitioning**. When the partitions live on separate machines, it is
**sharding**. This note is the long-form lesson on what that costs, where it goes wrong,
and what it looks like at the storage-engine level — because the picture from
[`database-storage-engines.md` §3–§4](../04-storage/02-database-storage-engines.md) (one heap, one slot
array, one B+ tree pointing at TIDs) does not survive sharding unchanged. It replicates,
fragments, and is sometimes replaced by something stranger.

---

## 1.5. Progressive Walkthrough — From 1 Node to 100M Customers

The rest of this note is a tour through partitioning concepts in the abstract. Before
we get there, it helps to walk the same system through four scale steps so the abstract
ideas land on something concrete. We'll use **Acme Orders**, a fictional e-commerce
backend that owns one table: `orders(order_id, customer_id, status, created_at, ...)`.
Every later section refers back to one of these phases by name.

### The map of the next four phases

| Phase | Customers | Rows | Shape | Walls being hit | What changes |
|---|---|---|---|---|---|
| **Phase 1 — Small Scale** | 1 K | 10 K | 1 Postgres node | none | nothing to shard |
| **Phase 2 — Medium Scale** | 100 K | 50 M (1.5 TB) | hash-shard ×16 by `customer_id` | capacity, write throughput, blast radius (§1) | introduce partition key + router |
| **Phase 3 — High Scale** | 10 M | 5 B (50 TB) + celebrities | composite `(customer_id, created_at)` + GSI on `status` + salted megatenants + replication ×3 | scatter-gather, hot partitions, missing cross-cutting query path | composite key, global index, salting, per-shard replicas |
| **Phase 4 — Production / Global** | 100 M | 50 B, multi-region | slot-based routing (16,384 slots) + online resharding + per-(shard,replica) ops | growth → reshard, geographic latency, ops blind spots | slot map, dual-write playbook, regional partitioning |

Read the phases linearly the first time. Each one (a) names what we want, (b) writes
down the simplest design that works, (c) names the wall the next phase will hit, and
(d) gives a diagram of the shape.

---

### Phase 1 — Small Scale (1 K customers, 10 K orders)

**(a) What we want.** Store orders, look one up by `order_id`, list a customer's orders
by `customer_id`. Maybe a daily "open orders" admin view.

**(b) Simplest correct solution.** One Postgres node. Primary-key B+ tree on `order_id`.
Secondary index on `(customer_id, created_at DESC)` for "this customer's recent orders."
Total dataset: ~10 MB. Working set fits in shared buffers. Writes are well under 100/s.

```mermaid
flowchart LR
    A[Acme API] --> B[(Postgres single node<br/>orders table)]
    B -.->|nightly backup| S3[(S3 / object store)]
```

**(c) What will break next.** Capacity scales linearly with customers. At 100 K
customers the working set still fits — but writes start crowding the single primary's
WAL, replicas only help reads, and one node failure = 100% outage. Three walls are
about to appear.

---

### Phase 2 — Medium Scale (100 K customers, 50 M orders, 1.5 TB)

**(a) What we want.** Sustain ~30 K writes/s, keep p99 latency on "this customer's
recent orders" under 50 ms, survive a single-node failure without a 100% outage. The
table no longer fits on the biggest reasonable single SSD.

**(b) Simplest correct solution.** Shard on `hash(customer_id)` across **16 shards**.
Single-shard queries (carrying `customer_id`) stay fast — one network hop, one shard's
B+ tree descent. Routing is a thin proxy (Vitess `vtgate` or equivalent) that holds
the cluster map.

| Decision | Value | Why |
|---|---|---|
| Partition key | `customer_id` | high cardinality, low skew (in Phase 2), carried by every hot-path query |
| Strategy | hash | uniform distribution; we don't need cross-customer range scans on the hot path |
| Shard count | 16 | absorbs ~16× the per-node write ceiling; fits in one rack |
| Routing | proxy (`vtgate`-style) | clients stay dumb; cluster map lives in one place |

```mermaid
flowchart TB
    C[Client] --> R[Router / vtgate]
    R -->|"hash(customer_id) % 16"| S0[("Shard 0<br/>~3.1M orders")]
    R --> S1[("Shard 1")]
    R --> S2[("Shard 2")]
    R --> SDots[...]
    R --> S15[("Shard 15")]
```

Each shard is **its own complete storage engine**: its own heap, its own B+ trees, its
own WAL, its own buffer pool, its own autovacuum (§7). There is no cluster-wide B+ tree.

**(c) What will break next.** Two problems start emerging as we approach 10 M customers:

1. **Scatter-gather.** The admin view "list all open orders" doesn't carry
   `customer_id`. The router has to ask all 16 shards and merge — 16× the cluster work
   per query, p99 = the slowest shard's latency (§5).
2. **Hot partitions.** A wholesale customer accounts for 40 % of order volume. Its
   `hash(customer_id)` is one shard. That shard pegs at 100 % while the other 15 sit
   at 20 % (§6).
3. **Blast radius isn't gone yet.** A shard with no replica is still a single point of
   failure for 1/16 of users — better than 100 %, but not durable.

---

### Phase 3 — High Scale (10 M customers, 5 B orders, 50 TB; celebrities + admin views)

**(a) What we want.** Per-customer queries still sub-50 ms p99. Admin "open orders"
view answerable in < 200 ms without burning the cluster. Megatenant doesn't take down
its shard. Survive any single node loss with < 1 s of unavailability.

**(b) Simplest correct solution.** Four moves stack on top of Phase 2:

1. **Composite key** `PRIMARY KEY ((customer_id), created_at DESC)`. `customer_id` is
   hashed across shards; rows within one customer are stored sorted by `created_at`.
   "Last 50 orders for customer 42" is a single-shard contiguous range scan (§3 hybrid
   pattern).
2. **Global Secondary Index (GSI) on `status`**, sharded *by status* on its own shard
   set. Cross-cutting "open orders" query becomes a single-shard read on the GSI
   shards. Trade: every base write is now a base write **plus** a cross-shard index
   write (§10).
3. **Salting for celebrities/megatenants.** The wholesale customer gets a virtual
   bucket prefix: `PK = ((customer_id, bucket), created_at)` with
   `bucket = hash(order_id) % 16`. The hot-write shard is replaced by 16 cool ones; the
   per-customer read becomes a 16-way scatter-gather *within the tenant* (§6).
4. **Per-shard replication ×3.** Each shard has 1 primary + 2 replicas. WAL streams
   per shard, failover is per shard, "shard 3, replica A is lagging" is now the
   operational unit (§9). 16 shards × 3 replicas = **48 storage engines** in the
   cluster.

```mermaid
flowchart TB
    C[Client] --> R[Router]
    R -->|"customer_id query"| BSH["Base shards 0..15<br/>each primary + 2 replicas"]
    R -->|"status query"| GSI["GSI on status<br/>own shard set"]
    BSH -.->|"dual-write"| GSI
    subgraph Shard3["Shard 3 zoom"]
      P[("Primary")] -- WAL --> RA[("Replica A")]
      P -- WAL --> RB[("Replica B")]
    end
    BSH -.- Shard3
```

**(c) What will break next.** Even with 16 shards, growth keeps coming. Naive
`hash % 16 → hash % 17` would move 16/17 of the data. We need a routing function whose
*topology* can be changed without re-routing the whole keyspace. We also need an actual
*playbook* for moving data live, and we need to start thinking about geographic
latency for global customers.

---

### Phase 4 — Production / Global Scale (100 M customers, 50 B orders, multi-region)

**(a) What we want.** Add capacity in increments (one shard at a time) without
re-routing the world. Cap the bandwidth cost of a reshard. Run in three regions so a
US-East outage doesn't cost the EU and APAC fleets. Monitor every (shard, replica) pair
independently because a single bad replica is now an "incident with a queue forming."

**(b) Production-grade refinements.** This is the shape Redis Cluster, Cassandra, and
Vitess all converge to:

1. **Slot-based routing.** Fix the slot count at 16,384 (Redis Cluster style). Routing
   becomes `slot = hash(key) % 16384` plus a separate `slot → node` map. Adding a
   shard moves *slots*, not arbitrary key ranges. Easy to throttle, resumable, the
   client just learns a new map (§8).
2. **Online resharding playbook.** PLAN → DUAL-WRITE → BACKFILL → VALIDATE → CUT OVER
   → CLEAN UP (§8). The fragile phase is dual-write; idempotent writes are
   non-negotiable.
3. **Regional partitioning.** A second axis: `customer_id` decides the *shard within a
   region*; an external "home region" attribute decides the *region*. Hot-path reads
   stay in-region. (Cross-region transactions are F7's problem.)
4. **Per-(shard, replica) ops.** Dashboards key on `(shard_id, replica_id)`. "Shard 12,
   replica B is 800 ms behind on WAL apply" is a tractable alert; "the database is
   slow" is not. Autovacuum, compaction, bloom-filter false-positive rate — all
   per-shard.

```mermaid
flowchart TB
    GC["Global Client"] --> GR["Geo Router"]
    GR -->|"home=us-east"| USE
    GR -->|"home=eu-west"| EUW["eu-west cluster"]
    GR -->|"home=ap-south"| APS["ap-south cluster"]
    subgraph USE["us-east cluster"]
      SM["Slot Map<br/>16,384 slots"] --> N1["Shard 0..N<br/>each replicated x3"]
    end
```

**(d) Mental check at end of Phase 4.** Acme now runs ~100+ shards per region, ~300+
replicas per region, three regions, two index families (LSIs co-located with base data,
GSIs on cross-cutting attributes), salted megatenants, a slot-aware client, and an
on-call rotation that thinks in `(region, shard, replica)`. Every concept named in §2
through §10 is somewhere in this picture.

> **Why these four phases, in this order.** Phase 1 sets the un-sharded baseline so
> the §1 walls are visceral. Phase 2 introduces the partition key, the router, and the
> per-shard storage engine — the §2–§4 / §7 ideas. Phase 3 stresses the design with
> scatter-gather and hot partitions — §5, §6, §9, §10. Phase 4 forces the topology to
> *change*, which is what §8 is about. Each abstract section the rest of this note
> covers maps to a wall you just felt.

---

## 2. Partition vs Shard — Name the Vocabulary First

The words *partition* and *shard* are used interchangeably in casual conversation and
distinguished crisply by some engine vendors. The cleanest split is:

> A **partition** is a horizontal subdivision of a table. A **shard** is a partition
> placed on a separate physical node. Every shard is a partition; not every partition is
> a shard.

PostgreSQL `PARTITION BY RANGE (created_at)` produces partitions that, by default, all live
inside one database instance. They are subdivisions of a table; they are not shards.
Cassandra "partitions" are physically placed across the cluster — those are shards in
everything but name.

The full hierarchy a staff candidate should be able to draw:

```
       logical table
            │
            ▼
       N partitions          (logical horizontal split)
            │
            ▼
      placed across M shards  (physical placement on nodes)
            │
            ▼
      each shard has R replicas  (durability + read scale, F6)
```

You can have many partitions per shard (Citus on Postgres, Vitess on MySQL) or one
partition per shard (most NoSQL stores). The partition count and shard count are
independent dials.

Vocabulary in the wild — this whole table is the same idea wearing different t-shirts:

| Engine | Calls a shard | Calls the routing primitive |
|---|---|---|
| Redis Cluster | primary node | **hash slot** (16,384 of them) |
| Cassandra | node | **token range** on a hash ring (consistent hashing) |
| DynamoDB | partition (internal) | **partition key** hash |
| Spanner | **tablet** | range of the keyspace |
| HBase / Bigtable | **region** / tablet | key range |
| Vitess / MySQL | **vindex** + keyspace shard | hash or range |
| Postgres + Citus | **shard** | hash of the distribution column |
| Elasticsearch | **primary shard** | `hash(_id) % primary_shard_count` |

The vocabulary differs; the design problem is the same: **pick a partition key, pick a
routing strategy, and decide what happens to queries that don't carry the key.**

The rest of this note uses **shard** for "a partition placed on its own node," because in
distributed-systems interviews that is the meaning that matters.

---

## 3. Hash Partitioning vs Range Partitioning

There are two top-level strategies for choosing which partition holds a key. Every routing
scheme you will meet in practice is one of these, a variation of one of these, or a hybrid
of both. *In the Phase 2 → Phase 3 jump above, we used hash for `customer_id` and range
(via the in-partition sort key) for `created_at` — the hybrid pattern this section ends
on.*

### Hash partitioning — destroy locality on purpose

```
partition = hash(key) mod N
```

A good hash function spreads keys uniformly across partitions regardless of input
distribution. Sequential `customer_id` values, clustered values, biased values — all
flattened.

```
customer_id   hash(customer_id)   shard
    42        0x9a3f...           hash % 4 = 3
    43        0x1c20...           hash % 4 = 0
    44        0xb5d2...           hash % 4 = 2
    45        0x4e08...           hash % 4 = 0
   100        0x7711...           hash % 4 = 1
   101        0xe944...           hash % 4 = 0
```

Two things are gone after that hash:

1. **Locality.** Customers 42 and 43 land on different shards. There is no such thing
   anymore as "scan customers 42 through 100" — those rows are scattered.
2. **Hot keys' positional advantage.** A monotonically increasing key (auto-increment,
   today's date) used to all land in the same range; now it lands all over.

What you get in return is **uniform write distribution**. Hash partitioning is the safe
default when you do not need cross-key range scans and you want strong protection against
sequential or skewed inputs.

### Range partitioning — keep locality, accept the hot range

```
shard 0: customer_id     1 ..  1,000,000
shard 1: customer_id 1,000,001 .. 2,000,000
shard 2: customer_id 2,000,001 .. 3,000,000
shard 3: customer_id 3,000,001 .. ∞
```

Range partitioning keeps neighbors together. `WHERE customer_id BETWEEN 1,200,000 AND
1,205,000` is one shard. `ORDER BY customer_id LIMIT 1000` is one shard. Migrations and
backups can be done one range at a time.

The trade is sharp: if the key is monotonic — auto-increment IDs, snowflake IDs, or worst
of all `created_at` — **every new insert goes to the highest-range shard**. That shard is
the hot shard. The other N-1 shards are running below capacity by definition. You bought a
cluster to scale writes and accidentally serialized them.

```
range-partitioned by created_at:

  shard 0 (Jan)        cold, read-only
  shard 1 (Feb)        cold, read-only
  shard 2 (Mar)        cold, read-only
  shard 3 (today)      HOT — every write lands here
```

![Hash partitioning spreads keys uniformly; range partitioning keeps them contiguous but can create a hot tail shard](assets/partitioning-and-sharding/hash-vs-range-partitioning.svg)

### Side by side

| | Hash | Range |
|---|---|---|
| Distribution | uniform regardless of input | follows input distribution |
| Range scans across keys | scatter-gather | single shard if the range fits |
| Monotonic input (timestamps, sequence IDs) | safe | **hot tail shard** |
| Skewed input (one giant tenant) | unsafe — see hot-partition discussion in §6 | unsafe — same hot range |
| Adding capacity (more shards) | consistent hashing / slot remap | range split |
| Mental model | a hash ring | a sorted dictionary |

### Hybrid — hash a high-cardinality prefix, range the rest

The most useful trick in practice is to combine them. DynamoDB and Cassandra both make this
the first-class shape:

```
PRIMARY KEY ( (customer_id),  created_at )
              └─ partition ─┘  └─ sort ─┘
              hashed            range-scannable
              within a partition
```

`customer_id` is hashed — distributes customers across shards. Within a single customer's
partition, rows are stored sorted by `created_at`, so "the last 100 orders for customer 42"
is a single-shard range scan on a contiguous run.

This shape gives you the distribution of hash partitioning *plus* the range-scan power of
range partitioning — **just not across customers**. That qualifier is the whole concession:
you cannot range-scan across customers because customers are hashed apart.

> **Staff move.** State the partitioning strategy as two pieces: "I'd hash on `customer_id`
> as the partition key, and use `created_at` as the in-partition sort key. Cross-customer
> ranges become scatter-gather; per-customer history stays a single-shard range scan."

This will be the dominant pattern for the rest of the note.

---

## 4. The Partition Key and the Router

Once you've picked a strategy, the **partition key** does the work. The key chooses the
shard, the shard owns the data, and the choice cascades everywhere — into hot-key risk,
into which queries are fast, into how a future resharding will go.

### The routing function

Every distributed store has the same shape, even if the implementation varies:

```
client request with key K
        │
        ▼
   routing( K )  =  partition  →  shard  →  node
        │
        ▼
  send the request to that node
```

The routing function is `hash(K) % N` (naive), or `hash(K) → slot → node` (Redis Cluster),
or `consistent_hash(K)` (Cassandra, DynamoDB), or `range_lookup(K)` (Spanner, HBase), or a
combination. The principle is the same: a deterministic function from the key to the
location.

![Routing maps a key through a partition function and a cluster map to a shard](assets/partitioning-and-sharding/partition-key-routing.svg)

### Where the router lives

There are three places the routing function can run, and they have different operational
shapes:

- **Client-side routing.** The client library knows the cluster map and routes directly
  to the owning shard. *Example:* Cassandra driver, Redis cluster-aware clients, ScyllaDB
  drivers. **Win:** one network hop, no proxy bottleneck. **Cost:** every client must keep
  the cluster map up to date; a stale map means MOVED redirects or misrouted writes.

- **Proxy routing.** A middleware service receives all requests and forwards them to the
  correct shard. *Example:* Vitess `vtgate`, ProxySQL, Twemproxy, the original Memcached
  routing layer. **Win:** clients are dumb; the cluster map lives in one place. **Cost:**
  the proxy is itself a service that must be scaled and made HA.

- **Coordinator routing.** Any node can accept any request and forward to the owning
  shard. *Example:* Cassandra coordinator, DynamoDB API endpoints, MongoDB `mongos` (which
  is also kind of a proxy). **Win:** clients can connect to any node. **Cost:** an extra
  hop on every misrouted request; the coordinator is itself doing work for each query.

### The cluster map is load-bearing

Whoever does the routing must know **which shard owns which keys right now**. That table —
the cluster map — has to:

- Reflect membership: which nodes are in the cluster, which are primaries, which are
  replicas.
- Reflect ownership: which slots / ranges / hash buckets belong to which primary.
- Stay current during reconfiguration: when slots move during rebalancing (§8) or a
  failover (F6), the map changes, and everyone routing has to learn the new map.

A stale cluster map is the source of half of all "the write went somewhere weird" incidents
in real systems. Redis Cluster's MOVED redirect, Cassandra's token-ring gossip,
DynamoDB's hidden re-route — all are mechanisms to detect and recover from stale routing.

### The cost of a bad partition key

The partition key is a one-way decision in production. You can resharding to a different
*topology* (more shards, fewer shards) without changing the key, but **changing the
partition key itself is a full data migration** — every row is re-routed, every secondary
index is rebuilt, and the migration is online-dual-write-backfill-cutover all over again
(§8). Once you've shipped, the partition key is mostly fixed.

Properties of a good partition key, in priority order:

| Property | Why it matters |
|---|---|
| **High cardinality** | enough distinct values that the hash space is well-populated; `country` has ~200 values and is a terrible partition key |
| **Low skew** | no single value dominates write or read volume; a `tenant_id` where one tenant is 50% of traffic will produce a hot partition (§6) |
| **Carried by the hot path** | every query on the latency-critical path should be able to provide the partition key, or it becomes a scatter-gather (§5) |
| **Time-stable** | the same logical entity should keep mapping to the same partition over time; using a value that changes (status, last-login-region) re-routes the entity and breaks caches |

Bridge: the partition key is what makes a query "one shard" instead of "all shards." That
distinction is sharp enough to deserve its own beat.

---

## 5. Single-Shard Query vs Scatter-Gather

Once data is sharded, every query falls into one of two topologies, and the difference is
the difference between "fast" and "p99 disaster". *This is the Phase 2 wall — "list all
open orders" had no `customer_id`, so the router had to ask every shard. The Phase 3 fix
(a Global Secondary Index on `status`) is named at the end of this section and unpacked in
§10.*

### Single-shard — the query carries the partition key

```sql
SELECT * FROM orders WHERE customer_id = 42 ORDER BY created_at DESC LIMIT 50;
```

The router computes `hash(42) → shard 3`, asks shard 3, returns the answer.

```
client ──► router ──► shard 3 ──► result
                       (single B+ tree descent in that shard)
```

- One network hop to the right shard.
- One shard's resources used.
- Latency = latency of one shard's query.
- p99 of the overall query = p99 of that one shard.

This is what sharding is *for*. If most hot-path queries are single-shard, the cluster
scales linearly with shard count.

### Scatter-gather — the query doesn't carry the partition key

```sql
SELECT * FROM orders WHERE status = 'open' ORDER BY created_at DESC LIMIT 50;
```

`status` isn't the partition key, so no shard's location is implied. The router must
**ask every shard** and combine the results.

```
client ──► router ──┬──► shard 0  (its 50 open orders)
                    ├──► shard 1  (its 50 open orders)
                    ├──► shard 2  (its 50 open orders)
                    └──► shard 3  (its 50 open orders)
                            ▼
                       merge sort, top 50
```

- N parallel shard requests.
- N shards' worth of CPU and I/O burned for one query.
- Latency = **max** of all N shards, not the average.

![Single-shard query takes one hop; scatter-gather queries every shard and merges, with tail latency dominated by the slowest shard](assets/partitioning-and-sharding/single-shard-vs-scatter-gather.svg)

### The tail-at-scale catastrophe

A single shard with p99 = 10 ms is not a 10 ms answer once you scatter to many of them.
With N shards, the **slowest** shard determines the response. If shard latencies are
roughly independent, the probability that the slowest shard's latency exceeds 10 ms is no
longer 1%; it is roughly `1 - (1 - 0.01)^N`.

| Shards in the fanout | Effective p99 of the scatter-gather |
|---|---|
| 1 | p99 of one shard (10 ms) |
| 10 | ≈ p99.9 of one shard |
| 100 | ≈ p99.99 of one shard |
| 1000 | nearly the worst latency the shard ever has |

This is the famous "tail at scale" effect: scatter-gather samples the tail of each shard's
latency distribution, and the more shards you sample, the closer you get to the absolute
worst case. A few seconds of GC on one shard, one slow disk, one network blip — and the
whole query waits.

### And it costs every shard

Scatter-gather is not just slow; it is **N times more work per query**. A 1,000 QPS
scatter-gather across 16 shards is 16,000 shard-side requests per second. Every shard is
doing work for every cross-cutting query, which means the cluster's effective query
capacity is roughly `(per-shard QPS) / (fanout)`. Misuse this and one chatty endpoint
saturates the whole cluster while the partition-aware traffic is fine.

### Mitigations, in order of preference

1. **Carry the partition key in the query.** Most "missing key" queries actually have a
   key the API could enforce — make the endpoint require `customer_id`, return 400
   otherwise. This is the single highest-leverage move.
2. **Build a global secondary index.** A GSI sharded by the cross-cutting attribute makes
   "by status" a single-shard query on the GSI's shards (§10).
3. **Cap the fanout cost with timeouts and partial results.** A search system can return
   "top 50 from 14 of 16 shards" rather than waiting for the slowest two. Acceptable for
   some products (search), unacceptable for others (billing).
4. **Run cross-cutting queries on a derived store.** A read-replica analytics warehouse,
   an Elasticsearch projection, a denormalized "by-status" table — anything that doesn't
   force every base-table shard to participate.
5. **Accept it for cold paths.** Admin tools, batch jobs, forensics — fine. The hot path
   is the one that must not scatter.

### A staff line worth memorizing

> "The partition key decides which queries are fast forever. A query that doesn't carry
> the key is a scatter-gather, and the cluster's effective capacity for those queries is
> divided by the fanout. We design indexes to keep hot-path queries single-shard."

Bridge: scatter-gather is the cost of a *missing* partition key. Hot partitions are the
opposite failure — a partition key that worked on paper, but one value of it dominates.
That is the next beat.

---

## 6. Hot Partitions and Salting

A hot partition is a single shard receiving disproportionate traffic. The cluster has 16
shards. Fifteen are at 20% CPU. One is pegged at 100% with a queue growing. p99 on the
whole service goes vertical, and the only fix during the incident is to throttle the
offending key. *Phase 3's wholesale customer was exactly this — one `customer_id` whose
hash collapsed 40 % of write traffic onto one shard. The salting move below is the fix we
applied there.*

The reason hot partitions are uniquely painful is that **they defeat the entire point of
sharding**. You went from one machine to sixteen specifically so no single key would bottle
the cluster. A hot partition collapses you back to "you have a one-machine bottleneck on
this key, and the other 15 machines can't help."

### Where hot partitions come from

Every distributed-systems incident review will, sooner or later, name one of these:

| Pattern | Example |
|---|---|
| **Celebrity** | Justin Bieber on a tweets table partitioned by `author_id` |
| **Megatenant** | a multi-tenant SaaS where one tenant is 50% of traffic |
| **The null tenant** | rows where `tenant_id IS NULL` ("system" rows) all hashed to one bucket |
| **Time-keyed partition** | `created_at` (or any monotonic key under range partitioning) — today's partition takes 100% of writes |
| **Auto-increment under range** | `id` is sequential, range partitioning sends every insert to the tail |
| **Status hot value** | a low-cardinality partition like `(status, x)` where one status is 90% of rows |

The common shape: **a key whose distribution is heavily skewed toward one or a few
values.** The hash function does not save you — `hash('justin_bieber') % 16` is still one
shard, and a billion writes per day to that one value land on that one shard.

### Salting — turn one logical key into many physical keys

The standard mitigation is to deliberately fan a hot logical key across many physical
partitions:

```
Before:  PK = celebrity_id                           → 1 partition
After:   PK = (celebrity_id, bucket)                 → 16 partitions
         where bucket = hash(post_id) % 16
```

Now writes for celebrity 42's posts spread across 16 buckets, each on a different shard.
The hot single-shard write becomes 16 cool writes to different shards.

![A hot partition concentrates writes on one shard; salting fans them across many at the cost of read scatter-gather](assets/partitioning-and-sharding/hot-partition-salting.svg)

The cost is paid on reads: to assemble the celebrity's feed, you now scatter-gather across
all 16 buckets and merge.

> **Salting trades a single-shard write hotspot for a read fanout. Use it when writes are
> hot and reads can tolerate scatter-gather; do NOT use it when reads are the bottleneck.**

The bucket count is a tuning knob:

- Too few buckets → still hot on each.
- Too many → read scatter-gather is wasteful (16 buckets × 0.1 result each).
- A reasonable starting point is `min(write_QPS / per_shard_QPS_cap, shard_count)`.

### Other mitigations

Salting is the headline move; these are the rest of the toolkit:

| Mitigation | When it fits |
|---|---|
| **Time bucketing** — `PK = (sensor_id, hour_bucket)` | bounds partition size by time; cold partitions become read-only, good for archival |
| **Composite partition key** — `(tenant_id, user_id)` | spreads a megatenant's load across many partitions while keeping cross-user queries cheap *within* the tenant |
| **Write fan-out** — Twitter-style: push posts into each follower's inbox | reverses the read shape; the celebrity write becomes many small inbox writes (read-heavy hot key) |
| **Dedicated capacity** — pull the megatenant onto its own cluster | when one tenant outgrows the design entirely; legitimate at very high scale (multi-tenant SaaS final stage) |
| **Caching the hot read** | read-heavy hot key with cheap-to-cache results (top trending video, celebrity profile blob) |

### The interview signal

The staff signal in any sharding question is to **name your hot key before the interviewer
does**. Walk through each partition key candidate and ask: *what is the worst-case value
distribution under realistic load, and what does that one value look like at peak?* If you
can't answer, you haven't picked a partition key yet — you've picked a guess.

Bridge: everything in this note so far has stayed at the cluster level — keys, routers,
shards, hotspots. None of it has touched the picture from
[`database-storage-engines.md` §3–§4](../04-storage/02-database-storage-engines.md) — the heap page, the
slot array, the B+ tree. That picture *does* change when a table is sharded, and the
change is what makes secondary indexes hard. That is the next beat.

---

## 7. The Storage-Engine View — What Sharding Does to the Heap, the B+ Tree, and the Clustered Table

Everything in [Database Storage Engines](../04-storage/02-database-storage-engines.md) and
[Index Design](../03-data-modeling/03-index-design.md) was drawn for one node. One heap file. One slot array. One
buffer pool. One B+ tree. One WAL. Sharding doesn't rewrite that picture; it **replicates
it N times** and refuses to connect the copies.

This beat is the storage-engine-internals view of a sharded table — what actually exists
on disk per shard, and why some kinds of queries simply cannot use the structures you
already know.

### Before sharding — one storage engine

A single-node table looks like the picture from §3 of the storage-engines note:

```
node 1
  ├─ orders heap file:  page 0, page 1, page 2, …, page 1,950,000  (all 50M rows)
  ├─ orders_pkey:       one B+ tree, ~4 levels deep, ~50M leaf entries
  ├─ orders_customer:   one secondary B+ tree, leaves carry customer_id → TID(page, slot)
  ├─ one WAL stream
  ├─ one buffer pool
  └─ one vacuum / compaction process
```

Every TID `(page_no, slot_no)` is meaningful at the node level: pick a slot on a heap page,
that page is on this node's local disk. Indexes point at TIDs; TIDs point at heap rows;
heap rows have stable identity within this storage engine. One physical address space.

### After sharding — N independent storage engines

Now shard `orders` by `hash(customer_id)` across 16 nodes. The picture replicates 16 times,
and the per-node picture **shrinks**:

```
node 1  (shard 0)
  ├─ orders heap file:  ~3.1M rows  (the 1/16 of customers that hashed here)
  ├─ orders_pkey:       one B+ tree, ~3.1M leaves (one level shorter than the unsharded tree)
  ├─ orders_customer:   one secondary B+ tree over THIS shard's rows only
  ├─ WAL stream local to shard 0
  └─ buffer pool sized for shard 0's working set

node 2  (shard 1)   …same shape, different rows…
…
node 16 (shard 15)  …same shape, different rows…
```

The cluster has **no integrated heap file** spanning all 50 M rows. There is no B+ tree
indexing the global table; there are 16 small B+ trees, each indexing one shard.

![Before sharding the table is one heap and one B+ tree; after sharding it is N independent heap files and N independent B+ trees, with no cross-shard structure](assets/partitioning-and-sharding/storage-engine-per-shard.svg)

### TIDs are local — and that fact has teeth

A TID like `(page 1842, slot 17)` only addresses a row inside **one shard's** storage
engine. There is no cluster-wide TID. If you want to identify a row in the whole logical
table, you need a tuple like `(shard, page, slot)` — and in practice, no operation actually
uses that. Cross-shard lookups use the **partition key**, not a TID, because partition keys
are the only address shape the cluster's routing layer understands.

This is the storage-engine reason for two earlier rules:

- **A query without the partition key cannot use a single B+ tree** to find rows. The B+
  tree only spans one shard, so any cross-shard query must visit multiple B+ trees and
  merge — exactly the §5 scatter-gather.
- **A secondary index spans only its shard.** An index on `status` built on shard 0 only
  knows about the rows that hashed to shard 0. There is no "the index on status" — there
  are 16 small indexes on status, one per shard.

### Heap engine, sharded

In a heap engine like Postgres, each shard runs the picture from
[`database-storage-engines.md` §4](../04-storage/02-database-storage-engines.md):

```
shard 3:
  orders heap file
    page 0  [slot 0: row, slot 1: row, …]
    page 1  [slot 0: row, …]
    …

  orders_pkey  (separate B+ tree → TIDs into shard 3's heap)
  orders_customer  (separate B+ tree → TIDs into shard 3's heap)
```

Free-space maps, visibility maps, autovacuum — all per shard. A hot shard's autovacuum
falling behind is a problem on *that* shard's index-only scan path
([§7 of index-design.md](../03-data-modeling/03-index-design.md)); the other shards may be fine.

A bulk-load that targets one tenant lands on one shard; its heap grows, its FSM and VM lag,
its B+ trees absorb the writes, its WAL stretches. None of the other shards notice. Either
of these can be your story for "hot shard" in an incident.

### Clustered engine, sharded — the table itself replicates per shard

In a clustered engine like InnoDB or SQL Server, the primary-key B+ tree *is* the table
([§6 of index-design.md](../03-data-modeling/03-index-design.md)). When you shard, **every shard has its own
clustered B+ tree** that *is* its slice of the table:

```
shard 0 — InnoDB
  clustered B+ tree on order_id, leaf pages contain full rows
    └ holds the ~3.1M order_ids that hashed to shard 0
    └ rows physically stored in PK order WITHIN shard 0
  secondary B+ tree on customer_id, leaves carry order_id  ← back-pointer to local PK

shard 1 — InnoDB
  same shape, different orders
```

There is no cluster-wide PK ordering. Order #1, order #2, order #3 may be on three
different shards, each clustered with its shard's own neighbors. Range scans on the PK
*inside* a shard are still sequential B+ tree leaf walks. Range scans on the PK *across*
shards do not benefit from the clustered layout at all — they are scatter-gather over each
shard's PK B+ tree.

This is also where the §6 advice about narrow, sequential primary keys takes on a second
life: **the PK is copied into every secondary index entry**, and you have 16 of those
indexes now, one per shard. A `BIGINT` PK is 8 bytes × N secondary entries × 16 shards;
a `CHAR(36)` UUID is 36 bytes × N × 16. The per-shard overhead from the PK width adds up
faster than the un-sharded case suggests.

### LSM trees, sharded

LSM-tree engines (RocksDB, Cassandra, ScyllaDB) shard the same way: each shard has its
own memtable, its own SSTables, its own compaction process, its own bloom filters. The
sequential-write win of LSM is per shard. The size-tiered or leveled compaction overhead is
per shard. A node hosting two shards is running two LSM trees that don't share memtables —
they share only the underlying hardware.

The compaction story stays per-shard. A shard with a hot tenant compacting heavily can
spike disk I/O without the other shards seeing anything. This is why "noisy neighbor"
incidents in sharded systems are so often single-shard incidents in disguise.

### What this means for design

| Question | Answer at the storage-engine level |
|---|---|
| Can my query use the existing B+ tree without the partition key? | No. The B+ tree spans one shard. Cross-shard queries need scatter-gather or a global index. |
| Are secondary indexes "free" after sharding? | No. Each shard maintains its own. Total index storage = sum over shards. Per-shard B+ trees are smaller (lower height, faster lookup), but the *write tax* per shard is unchanged. |
| Does clustering still help PK range scans? | Yes — *within* a shard. Not across shards. |
| Is my vacuum/compaction story still global? | No. Each shard runs its own. Per-shard monitoring is essential. |
| Why are global secondary indexes their own sharded table? | Because there is no cross-shard B+ tree primitive. To answer "find rows where status='open' fast at cluster scale," you literally need a separate sharded structure keyed on `status`. |

The last row is the staff insight: **a global secondary index is the storage-engine layer
admitting it cannot connect the per-shard B+ trees. There is no in-engine link between
shards, so the index must be a second table that is itself sharded — by the indexed
attribute, on its own.**

Bridge: now that we know each shard is a self-contained storage engine, the next question
is what happens when the cluster needs *more* shards. Adding shards means moving rows
between storage engines — and rows between storage engines is exactly the operation each
of them was designed *not* to support. That is the next beat.

---

## 8. Rebalancing and Resharding

Capacity grows. The 16-shard cluster you sized last year now wants 32 shards. Or one shard
is hotter than the others and needs to be split. Or a node failed permanently and its data
has to be re-spread. All of these are versions of **resharding** — moving data across the
sharding boundary — and the choice of partitioning strategy back in §3 decides how
expensive it is. *This is the Phase 3 → Phase 4 transition: Acme outgrew 16 shards, and
naive `hash % N → hash % (N+1)` would have moved almost every row. Slot-based routing
below is exactly why Phase 4 starts with 16,384 slots.*

### The naive plan that almost everyone tries once

```
Old:  shard = hash(key) % 16
New:  shard = hash(key) % 17     # adding one shard
```

Result: almost every key changes shard. With 16→17, roughly 16/17 of all rows must move to
a different node. On 5 billion rows that is 4.7 billion row migrations to add one shard.
Catastrophe.

This is why `hash(key) % N` is never the actual production routing function for systems
that expect to grow. It is the textbook example; it is not the design.

### Consistent hashing — only `K / N` keys move

A hash ring places shards at positions on a circle and assigns each key to the next shard
clockwise. Adding a shard inserts a new position; only keys between the previous shard's
position and the new shard's position migrate. The fraction of keys that move is roughly
`1 / (new_N)`.

```
ring positions (toy example):
   shard A at  0°
   shard B at 120°
   shard C at 240°

add shard D at 60°:
   keys in (0°, 60°] that used to go to B now go to D
   that is ~1/4 of keys — not ~3/4
```

Cassandra and DynamoDB both use variations of this. In practice each physical node owns
many *virtual* positions on the ring (vnodes) to smooth out the distribution and reduce
the size of any single move.

### Hash slots — rebalance in fixed-size pieces

Redis Cluster's solution is to fix the slot count at **16,384** and let each shard own a
range of slot numbers. The hash function `CRC16(key) % 16384` gives a slot; a separate
lookup `slot → node` gives the current owner.

```
before:
  shard A owns slots     0 ..  5,000
  shard B owns slots 5,001 .. 10,000
  shard C owns slots 10,001 .. 16,383

add shard D, move some slots from each:
  shard A owns slots     0 ..  4,096
  shard B owns slots 4,097 ..  8,192
  shard C owns slots 8,193 .. 12,287
  shard D owns slots 12,288 .. 16,383
```

The slots are units of migration. The cluster moves *slots*, the keys come along. Easy to
reason about, easy to throttle, easy to make resumable. Clients learn the updated `slot →
node` map and route to the new owner.

### Range splitting — split a hot or oversized range

Range-partitioned systems (HBase, Spanner, Bigtable) reshard differently: a shard whose
range gets too large or too hot is **split**. The shard divides its key range in two and
hands half to a new shard.

```
shard owns customer_id [1,000,000 .. 2,000,000]
  it gets too hot

split:
  shard owns customer_id [1,000,000 .. 1,500,000]
  new shard owns customer_id [1,500,001 .. 2,000,000]
```

Only the rows in the split range move. The router learns the new range table.

![Resharding moves slot ranges; only the keys inside moved slots migrate](assets/partitioning-and-sharding/resharding-data-movement.svg)

### The actual cost — moving rows across storage engines

Whichever strategy you use, the bottleneck is the same: **rows must physically move from
one shard's storage engine to another's**. That means:

1. **Read** every row in the moving range from the source shard's heap (or LSM).
2. **Stream** the row across the network to the destination shard.
3. **Insert** the row into the destination shard's heap/LSM and update every secondary
   index that exists on that destination.
4. **Delete** the row from the source shard (or mark for cleanup).
5. Keep the source serving reads and writes during the entire window.

Per-row cost is dominated by the destination-side index maintenance. Moving 100 GB of data
with 5 secondary indexes is moving 600 GB of total write work. At a sustained 100 MB/s
network you are looking at 6,000 seconds = 100 minutes of dedicated bandwidth per shard
move — assuming you have the spare bandwidth at all.

### The online resharding playbook

The structure mirrors the online index build / global secondary index backfill from
[index-design.md §10](../03-data-modeling/03-index-design.md), because at the storage-engine level it is the same
operation: build a new structure from an old one without taking the system down.

```
1. PLAN
   - Decide the new shard topology.
   - Compute which slots/ranges/key ranges move.
   - Provision the destination shards.

2. DUAL WRITE
   - Every write to the source partition is also written to the destination shard.
   - The destination is correct for everything from time T onward.
   - Reads still go to the source.

3. BACKFILL
   - Copy historical rows (from before T) from source → destination.
   - Throttled (so foreground writes are not starved).
   - Idempotent (so a failed batch can be retried).
   - Resumable (so a long backfill can survive a restart).

4. VALIDATE
   - Row counts match.
   - Sample rows compare equal.
   - Reconcile any drift before cutover.

5. CUT OVER
   - Update the cluster map / routing function to point reads at the destination.
   - Old source becomes a candidate for retirement.

6. CLEAN UP
   - Stop dual-writes when source is no longer authoritative.
   - Reclaim space.
   - Drop the old partition assignment.
```

The fragile phase is dual-write. Writes are landing on two stores; failures of either side
create reconciliation work. Idempotent writes are non-negotiable. So is monitoring of the
backfill — a backfill that cannot resume from a mid-run failure restarts from zero, and on
a 10 TB shard that can mean days of lost progress.

### The staff move

```
"Adding a shard isn't a setting; it's a migration. I'd use a slot-based routing layer
so I can move data at slot granularity, dual-write during the backfill, validate row
counts, and cut over the cluster map atomically. The bottleneck is not the routing
math — it's the network and disk bandwidth for the actual data move, so I'd throttle
the backfill and watch shard-level metrics for foreground impact."
```

Bridge: rebalancing moves data between shards. But each shard, in isolation, also has to
survive node failures. That is replication, and the per-shard view is the next beat.

---

## 9. Replication Per Shard

Sharding scales capacity, throughput, and blast radius. It does *not* by itself give you
durability or availability — a single shard with no replica is still a single point of
failure for the rows it owns. Replication runs **inside** each shard, independently.

### The standard topology

```
shard 0:  primary  +  replica A  +  replica B    (3 nodes)
shard 1:  primary  +  replica A  +  replica B    (3 nodes)
shard 2:  primary  +  replica A  +  replica B    (3 nodes)
shard 3:  primary  +  replica A  +  replica B    (3 nodes)

total: 4 shards × 3 nodes = 12 nodes
```

A replica replicates **one shard's data**, not a slice of multiple shards. The shard is the
unit of replication, and a replica is paired with a specific primary. Failover decisions
happen *within* the shard's replica set — a dead primary triggers election among that
shard's replicas, and the rest of the cluster keeps serving.

This is the blast-radius win quantified: when shard 1's primary fails, shards 0, 2, and 3
keep serving their users. Only the ~25% of users hashed to shard 1 see a brief failover
blip (and even they, if the replication is fast enough, may only see a few hundred
milliseconds of unavailability).

### What replication does NOT solve

It's tempting to think replication composes nicely with sharding. It does for *durability*
(each shard's data survives a node loss) and for *read scale within a shard* (reads can
hit any replica of the shard owning the key). It does **not** solve:

- **Cross-shard atomicity.** A transaction that updates rows on two different shards is
  not protected by per-shard replication. You need a distributed transaction protocol
  (2PC, calvin, percolator). That belongs to F7 (Consistency and transactions).
- **Cross-shard consistency.** A scatter-gather across shards may hit a fresh replica on
  one shard and a lagging replica on another, returning a mix of "old" and "new" rows.
  Read-your-writes guarantees are per shard, not cluster-wide, unless the system
  explicitly coordinates.
- **The hot-partition problem.** Replicating a hot shard makes its reads faster but does
  nothing for its writes — all writes still serialize through the shard's primary. (A
  little oversimplified for multi-leader and leaderless systems — see
  [replication-from-first-principles.md](01-replication.md) — but the
  shape of the limitation is the same.)

### How the storage-engine view scales

Combined with §7's per-shard storage engine, the full picture for a 16-shard cluster with
3-way replication is:

```
48 storage engines:
  16 primary heap + B+ tree sets (one per shard, on a primary node)
  32 replica heap + B+ tree sets (two per shard, on replica nodes)

Each primary streams WAL to its 2 replicas.
Replicas apply WAL to their own heap and indexes.
Each shard has its own WAL stream, its own MVCC, its own vacuum.
```

This is also why `(shard, replica)` is the operational unit you actually monitor: an
"unhealthy node" in a 48-node cluster is typically "shard 3, replica A is behind on its
WAL apply" — and that is a shard-3 problem, not a cluster problem.

For the full replication contract — what the ACK actually means, how RYW and monotonic
read interact with replication lag, how failover decides what survives — see
[Replication From First Principles](01-replication.md). This note's job
is just to name where replication lives in the partitioning picture: **inside each shard,
independently**.

Bridge: replication and partitioning compose. The remaining question is what happens when
you need to *index* across shards — when the query you must serve cuts across the partition
key and no scatter-gather is acceptable. That is the secondary-index-on-sharded-data
question, which deserves its own beat and connects directly to index-design.md.

---

## 10. Secondary Indexes on Sharded Data — Local vs Global

Sharding by `hash(customer_id)` makes `WHERE customer_id = 42` a single-shard query (§5).
It also leaves "show me everything with `status = 'open'`" — a query on an attribute that
isn't the partition key — without a single-shard answer. There are exactly two physical
options, and they are mirror images of each other. *Phase 3 introduced both: a per-shard
sort key on `created_at` (a local index pattern) and a GSI on `status` (a global index).
This section is the principled treatment of the choice.*

### Local secondary index — index per shard, scatter-gather on queries

Each shard maintains its own secondary index over **only the rows it owns**. The index's
partition key is the **base table's** partition key.

```
shard 0  contains  customers hashed to shard 0
                   + local idx_status indexing only shard 0's rows
shard 1  contains  customers hashed to shard 1
                   + local idx_status indexing only shard 1's rows
…
```

- **Query carrying the partition key** (`customer_id = 42 AND status = 'open'`) — one
  shard, its local index, single-partition. **Fast.**
- **Query without the partition key** (`WHERE status = 'open'`) — scatter-gather across
  all shards, each shard scans its local index, coordinator merges. **Tail-latency
  problem from §5.**
- **Write cost** — cheap. The index entry lives on the same node as the row, in the same
  shard, atomically with the row.
- **Consistency** — strong with the row.

DynamoDB's **LSI** is exactly this shape. Cassandra's built-in secondary index is local
too — and its scatter-gather reputation is precisely why "use a Cassandra secondary index"
gets pushback in design reviews.

### Global secondary index — separately sharded by the indexed attribute

The index becomes its own **sharded table**, partitioned by the indexed attribute itself.

```
GSI on status:
  partition key = status
  shard 0 of GSI owns: status values that hashed to shard 0
  shard 1 of GSI owns: status values that hashed to shard 1
  …

A row with status='open' in the base table writes:
  1. to its base-table shard (by customer_id)
  2. to the GSI shard for status='open' (by hash(status))
  → two shards touched per write, almost certainly different nodes,
    almost certainly not in one transaction
```

- **Query on the indexed attribute** — one GSI shard, single-partition. **Fast.**
- **Write cost** — fan-out. Every base write becomes a base write *plus* a cross-shard
  index write. Two partitions touched, not in one transaction.
- **Consistency** — typically eventual. DynamoDB GSIs are explicitly eventually consistent;
  you cannot do a strongly-consistent read on one.

A GSI is, structurally, the §1 framing taken to its logical conclusion: an index is a
second table, and at cluster scale a global index *is genuinely a second sharded table*,
with its own partition key, its own throughput, its own hot-partition risks.

![Local indexes co-locate with shards and force scatter-gather; global indexes shard independently and force write fanout](assets/partitioning-and-sharding/local-vs-global-secondary-index.svg)

### Side by side

| | Local secondary index (LSI) | Global secondary index (GSI) |
|---|---|---|
| Partitioned by | base table's partition key | indexed attribute |
| Query carrying base partition key | single shard ✓ | — |
| Query on non-key attribute | scatter-gather across all shards | single shard ✓ |
| Write cost | cheap — same shard, atomic | fan-out — 2 shards, cross-node |
| Consistency | strong with base | typically eventual |
| Storage view | per-shard B+ tree slice | separate sharded structure |
| Hot-partition risk applies to | base table partition key | indexed attribute |

### The two cost signatures, named out loud

**Scatter-gather tail amplification.** A scatter-gather over a local index is a §5
fanout: latency is the slowest shard's latency, cluster load is multiplied by shard
count, partial-result behavior must be designed. Acceptable at low QPS and few shards;
dangerous at high QPS and many shards.

**Global-index write fan-out and hot partitions.** Every base write becomes a base write
plus a cross-shard index write. The GSI's throughput capacity is independent of the base
table, and a saturated GSI back-pressures the base table. Worse, the GSI's *partition key*
is the indexed attribute — so the §6 partition-key discipline applies to it. A GSI on
`status` (4 values, `'open'` ~40%) is a hot partition on the index even though the base
table is perfectly balanced. **The indexed attribute of a global index must be
high-cardinality and low-skew, or you've built a hot partition on purpose.**

### Design guidance

| Situation | Choice |
|---|---|
| Query always carries the base partition key | Local index / a per-shard sort key is enough |
| Cross-cutting query on a non-key attribute, high QPS | Global index — and design *its* partition key as carefully as the base table's |
| Cross-cutting query that is rare (admin, batch) | No global index — accept scatter-gather, or run it off an analytics replica / projection |
| Indexed attribute is low-cardinality or skewed | Neither directly — bucket/salt it first, or build a write-fan-out (§6) |

The full lifecycle of a global index — the dual-write / backfill / validate / cutover
playbook for creating one on a populated table — is the §10 of
[Index Design](../03-data-modeling/03-index-design.md). Read it as the resharding playbook (§8) applied to one
index instead of one table; the mechanics are the same.

### Vocabulary across engines

The same dichotomy appears under different names. The vocabulary changes; the tradeoff —
cheap writes with scatter-gather reads, *or* cheap reads with a write fan-out — does not.

| Engine | Local | Global |
|---|---|---|
| DynamoDB | LSI (shares base partition key) | GSI (separate partition key) |
| Cassandra | built-in secondary index | hand-maintained "query table" |
| Spanner | interleaved index | global index |
| Citus | shard-local index | reference table / co-located distribution |
| Elasticsearch | per-shard inverted index | (no general global index — search fanout is the design) |

Bridge: every system above expects the same staff move — name the partition key, name the
cross-cutting query, name whether you're paying for scatter-gather or for fan-out. The
final beat compresses the whole note into the interview line.

---

## 10.5. Mental Models to Carry Away

Three compressed pictures cover almost every interview moment you'll have on this topic.
If you walk away from this note with these three, you'll reconstruct the rest.

### Mental Model 1 — "The cluster is N storage engines that refuse to talk"

```
   Before sharding                  After sharding (N=16)

   ┌─────────────────────┐         ┌──────┐ ┌──────┐      ┌──────┐
   │ one heap            │         │heap 0│ │heap 1│ ...  │heap15│
   │ one B+ tree         │         │ BT 0 │ │ BT 1 │      │ BT15 │
   │ one WAL             │   →     │ WAL0 │ │ WAL1 │      │ WAL15│
   │ one buffer pool     │         │ BP 0 │ │ BP 1 │      │ BP15 │
   └─────────────────────┘         └──────┘ └──────┘      └──────┘
                                   no cross-shard B+ tree, no global TID,
                                   no joining without scatter-gather
```

Every property you knew about one storage engine is now true *per shard* and false
across shards. This is why a global secondary index has to be a *second sharded table*
(§7, §10).

### Mental Model 2 — "Every query is single-shard or scatter-gather; the partition key picks which"

```
   query carries customer_id?
        │
        ├─ YES  →  router → 1 shard → answer        (single-shard, fast)
        │
        └─ NO   →  router → ALL shards → merge       (scatter-gather, p99 = slowest shard,
                                                       cluster work × fanout)
```

"Which queries will be single-shard?" is the only question that matters when picking a
partition key. Everything else — cardinality, skew, stability — is in service of keeping
the hot path on the YES branch.

### Mental Model 3 — "Adding a shard is a migration, not a setting"

```
   PLAN  →  DUAL-WRITE  →  BACKFILL  →  VALIDATE  →  CUT-OVER  →  CLEAN-UP
   ┌──┐    ┌──────────┐   ┌────────┐   ┌────────┐   ┌────────┐   ┌──────┐
   │  │    │ writes go│   │ copy   │   │ row    │   │ flip   │   │ stop │
   │  │    │ to BOTH  │   │ history│   │ counts │   │ cluster│   │ dual │
   │  │    │ old + new│   │  src→  │   │ match? │   │ map    │   │ write│
   │  │    │          │   │  dest  │   │        │   │        │   │      │
   └──┘    └──────────┘   └────────┘   └────────┘   └────────┘   └──────┘
            fragile        slow, throt-  reconcile   atomic,     reclaim
            phase          tled, idem-   drift        client     space
                           potent, re-                map flip
                           sumable
```

This shape — dual-write, backfill, validate, cut over — repeats for resharding (§8),
building an online index ([index-design.md §10](../03-data-modeling/03-index-design.md)), and standing up a GSI
on a populated table (§10). When an interviewer says "add a shard" or "add a global
index" or "change the partition key," they are asking for some version of this loop.

> If you can sketch these three pictures on a whiteboard and label the operations on
> them, you are at the Staff bar for partitioning.

---

## 11. Closing — The One Line, And What Comes Next

The lesson, compressed:

> **Sharding is the answer to capacity, write throughput, and blast-radius walls — and
> nothing more. Once a table is sharded, the partition key decides which queries are
> single-shard forever, hot partitions defeat the whole point of sharding, and every
> structure from the storage-engine note (heap pages, B+ trees, clustered tables) lives
> per-shard with no cluster-wide equivalent. Cross-shard queries are scatter-gather or a
> global secondary index, and a global secondary index is just a second sharded table.**

The staff signals an interviewer is listening for:

1. You name the three walls explicitly: capacity, write throughput, blast radius.
2. You name the partition key candidate and its worst-case skew before the interviewer
   asks about hot keys.
3. You distinguish single-shard queries from scatter-gathers in the query list, and you
   say what the tail-latency cost of each scatter-gather is.
4. You describe the storage engine per shard, not "the database." When asked about a B+
   tree, you say "one per shard, smaller than the unsharded version, no cross-shard
   structure."
5. You describe resharding as a migration (dual-write, backfill, validate, cut over), not
   as a setting change.
6. You can argue local-vs-global secondary index from two cost signatures (scatter-gather
   tail amplification vs write fan-out + hot partition risk on the GSI).

### Where this sits in the foundations DAG

Partitioning and sharding is foundation **F6** in the staff system design curriculum. It
depends on:

- **F2 — Key and index design** ([data-modeling-and-key-design.md](../03-data-modeling/01-data-modeling-and-key-design.md),
  [index-design.md](../03-data-modeling/03-index-design.md)). Partition keys are key design at cluster scale.
  Secondary indexes on sharded data are index design at cluster scale.
- **F3 — Storage families** ([database-storage-engines.md](../04-storage/02-database-storage-engines.md),
  [storage-families.md](../04-storage/01-storage-families.md)). The per-shard storage engine view of §7 is
  literally those notes replicated per shard.

It feeds:

- **F7 — Consistency and transactions.** Cross-shard transactions and consistency
  guarantees both build on a sharded substrate.
- **Replication** ([replication-from-first-principles.md](01-replication.md)).
  Each shard becomes its own replicated state machine — the partitioning picture is the
  outer layer of the replication picture.
- **Multi-region.** Regions are a coarser kind of partitioning, with the same vocabulary
  and the same tail-latency / hot-key problems written larger
  ([multi-region-and-disaster-recovery.md](03-multi-region-and-disaster-recovery.md)).

The clean way to introduce sharding in a staff interview:

> "I'd start un-sharded — one node, the storage engine and index design from the previous
> beats. I'd shard when capacity, write throughput, or blast radius starts being the
> binding constraint, and not before — sharding is a real migration with a permanent
> partition-key decision. The partition key would be `<X>` because it's high-cardinality,
> low-skew, and carried by the hot-path queries. Cross-cutting queries either go through
> a global secondary index sharded by their attribute, or accept scatter-gather, or run
> off a derived store. The rest of the design is per-shard storage engines plus per-shard
> replication."

That sentence is this whole note, said in 30 seconds.
