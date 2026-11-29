# Partitioning and Sharding

Read replicas reproduce every write, so they cannot divide a primary’s write processing across machines. When a measured bottleneck remains after tuning and vertical scaling, you can split the dataset so each machine handles only part of it.

For the worked examples, your payments service holds 20 TB and receives 60,000 writes/s at peak. Treat those as workload assumptions, not evidence that every database needs sharding at that size. You still need measurements of your transactions, indexes, storage and latency target before deciding how many machines are necessary.

## 1. Partitioning and sharding

Products use these terms differently. Separate the logical data split from its placement on hardware so you can explain which resource limit changes.

**Partitioning** means breaking one large table into smaller pieces. The pieces can live on the same machine. Nothing about partitioning says anything about a second server.

**Sharding** means spreading those pieces across separate machines, each with its own CPU, memory, disk and connection pool. The logical dataset is the union of the shards; physical replicas can place several shard copies on one machine.

A shard is a horizontally partitioned subset placed on a separate server or server group. Local partitioning can reduce the work done for a query or maintenance job. Sharding adds independent processing and storage capacity, at the cost of routing and coordination.

Cassandra, Kafka and DynamoDB use “partition” for distributed units; MongoDB and Vitess also use “shard”. Ask how a product places and replicates the unit instead of inferring those properties from the name.

Try the local option first when the problem is scanning or maintaining an unnecessarily large table. Its mechanism explains when an extra machine would be premature.

## 2. Local table partitioning

Take an `orders` table with 500 million rows and 2 TB of data. A query for last month may use an index or scan a substantial part of the table, depending on selectivity. Maintenance and retention also operate on a large relation. Splitting by month gives the planner and operators smaller units to work with.

Partitioning creates child tables whose bounds describe which rows they hold. A query for one month can skip children whose bounds cannot match. That is **partition pruning**. If that month holds 15 million rows, the query can limit its work to that child; whether it then scans or uses an index is a separate planner decision.

The smaller units also change maintenance:

- Each partition has its own indexes. A workload concentrated on recent partitions can have a smaller active index working set; the total index footprint does not automatically fit in memory.
- `VACUUM` and `ANALYZE` run per partition, so maintenance stops being one enormous job.
- Dropping or detaching an old partition removes data without deleting each row and generating corresponding row-level cleanup work. Lock acquisition and concurrent transactions can still make the operation wait. [PostgreSQL partitioning](https://www.postgresql.org/docs/18/ddl-partitioning.html).

In PostgreSQL, declare a partition key and create children with non-overlapping bounds:

```sql
CREATE TABLE orders (
    id          bigint,
    customer_id bigint,
    created_at  timestamptz NOT NULL,
    total_cents int
) PARTITION BY RANGE (created_at);

CREATE TABLE orders_2026_01 PARTITION OF orders
    FOR VALUES FROM ('2026-01-01') TO ('2026-02-01');
```

Those partitions still share the instance’s compute and write path. They can improve throughput by reducing work per operation, but they do not add independent machine capacity. If the remaining bottleneck is total write processing or storage on that instance, distributing partitions becomes the next option.

## 3. Two directions to cut a table

You can split rows or split columns. The resulting access and storage costs are different.

![One orders table cut by row into horizontal partitions, and cut by column into vertical partitions](assets/partitioning-and-sharding/01-horizontal-vs-vertical.svg)

**Horizontal partitioning** splits by row. Each piece has the same schema and a disjoint subset of rows. Across machines, this distributes both data volume and operations that can be routed to one piece.

**Vertical partitioning** splits by column. Same rows, fewer columns per piece. You keep the columns you read constantly in the main table and move the bulky, rarely-read ones somewhere else.

Suppose `payments` contains a rarely requested `gateway_response` JSON value. Moving it to `payment_responses`, keyed by `payment_id`, can separate its access, retention and update behaviour from the common path. The benefit depends on the engine’s existing storage layout. PostgreSQL already compresses or stores large values out of line using TOAST, so reading small columns does not automatically fetch an unused 40 KB JSON value. Measure the actual row and query costs before splitting. [PostgreSQL TOAST](https://www.postgresql.org/docs/18/storage-toast.html).

The rare path now needs a join or second lookup, and writes that need both tables must preserve their relationship. Splitting columns can reduce a working set; it does not by itself distribute the row workload across machines.

The remaining sections distribute rows across machines.

## 4. Shard key and placement

“Shard by user ID” identifies the grouping field. You must also choose how those groups map to machines, because that mapping controls routing and resizing.

There are two separate decisions:

1. **What you shard by.** A field in your data, called the **shard key**. It decides how rows get grouped: all of user 42's rows belong together because they share a shard key value.
2. **How you distribute those groups.** The rule that assigns a shard key value to an actual machine. This is a function you choose, and it decides how evenly data lands and how painful it is to add machines later.

Choosing `user_id` keeps that user’s rows together. You can then place users using ranges, a hash or a directory. First choose which operations must remain local; then choose a placement mechanism.

## 5. Choosing the shard key

Changing the shard key can require rewriting the dataset and changing every router. Choose it from the operations the product actually needs, including transactions and less frequent lookups.

Evaluate a candidate key against cardinality, load distribution and query locality.

**It has high cardinality.** Cardinality is the number of distinct values. If every equal key must remain together, distinct values bound the independently placeable groups. A boolean gives only two such groups; it cannot divide that workload across many active shards unless you add another key component. A compound key changes this bound and also changes query locality.

**Its values spread evenly.** Count both stored bytes and operations per value. A field can have many distinct values while one value accounts for most of the traffic. Hashing cannot split the work for a single indivisible key.

**It matches how you query.** A request containing the shard key can route to a known shard. A request without it may need a secondary directory or a query to all shards, followed by a merge. Parallel fan-out adds network work and makes the result depend on the slowest required response.

Some concrete calls:

- `user_id` works for user-owned records and user-scoped queries. A social feed or celebrity account needs separate analysis: a feed spans authors unless you materialise it, and one popular user can dominate traffic.
- `order_id` works for direct order lookup when its values distribute across the chosen placement function. Sequential IDs under range placement can still create a hot tail.
- `tenant_id` keeps a customer’s queries and local transactions together. Size differences between tenants may require dedicated placement or a compound key for very large tenants.
- A boolean such as `is_premium` leaves only two independently placeable groups. More machines cannot subdivide either group while equal keys remain together.
- `created_at` under range placement concentrates new writes in the current range. Hash placement can spread distinct timestamps, but changes the cost of time-range scans. Evaluate the key together with placement.

In the payments example, “show this account’s payments” favours `account_id`. Support also looks up a `payment_id`, which may not reveal the account. Optimise the dominant access pattern and provide a routing index for the other, as section 11 explains.

With the key chosen, the question becomes how to turn a key value into a machine.

## 6. Range-based sharding

The simplest rule is to hand each shard a contiguous interval of key values.

```text
shard 1 → user_id 1 to 10,000,000
shard 2 → user_id 10,000,001 to 20,000,000
shard 3 → user_id 20,000,001 to 30,000,000
```

To route a query you compare the key against the boundaries and you're done. The boundaries live in a small table that every router holds.

![The same accounts placed by range and by hash, and the query each layout makes cheap](assets/partitioning-and-sharding/02-range-vs-hash.svg)

Range placement preserves key order. A query for a small interval can therefore visit only the ranges it overlaps. In the displayed boundaries, IDs 500,000 through 600,000 lie on shard 1. A day’s timestamp interval may similarly overlap one or several time ranges, depending on their boundaries. Splitting an oversized range moves only the selected subset, while still requiring the migration protocol in section 14.

The problem is that real access patterns are almost never uniform across a range. Shard by `created_at` and you get the trap from the last section in its purest form: the shard holding the current month absorbs every write while the other shards sit nearly idle, holding data nobody reads. Even by `user_id`, if IDs are assigned sequentially then your newest users are your most active users and they're all crowded onto the last shard.

Ranges fit workloads where ordered scans are important. A compound order such as `(tenant_id, record_id)` can also keep a tenant’s data contiguous while permitting splits inside a very large tenant. Tenant skew still needs placement or subdivision; contiguous keys do not imply evenly distributed traffic.

When ordered scans matter less than spreading many distinct keys, hashing is another option.

## 7. Hash-based sharding, and the problem with modulo

Run the shard key through a well-distributed hash function and use the result to select a shard. Sequential distinct keys then spread across the hash space. Repeated requests for one key still share its hash and destination.

The obvious implementation is modulo:

```text
shard = hash(user_id) % 4

user 42  → hash → 2938471  % 4 = 3  → shard 3
user 43  → hash → 8172633  % 4 = 1  → shard 1
user 44  → hash → 1029384  % 4 = 0  → shard 0
```

With many similarly sized, similarly busy keys and a suitable hash, this tends to spread load evenly. Routing is a computation. A production design may add an indirection map; plain modulo is only the simplest starting point.

Then you add a fifth shard. Every key is now `% 5` instead of `% 4`, and a key only keeps its home if `h % 5` happens to equal `h % 4`. Going from `N` shards to `N+1`, a key stays put only when `h % (N+1) == h % N`, which holds for about one key in `N+1`. So roughly `N/(N+1)` of your data moves: 80% going from 4 shards to 5, and 89% from 8 to 9.

![Keys under hash modulo when a fifth shard is added, with the keys that change home highlighted](assets/partitioning-and-sharding/03-modulo-remap.svg)

Changing the formula before moving the data creates a routing mismatch: a read goes to the new destination while the row remains on the old one. A cache sees misses that can overload its backing store. A database needs a migration protocol that keeps the authoritative owner and routing map consistent while data moves.

You could pause writes, move the data and restart. Whether that fits a maintenance window depends on dataset size and measured copy speed. An online protocol avoids a long pause but needs more coordination.

What you actually want is a distribution rule where adding a machine moves only the data that machine will own, and leaves every other key exactly where it is. That rule exists, it's called consistent hashing, and it's the next section.

## 8. Consistent hashing

**Consistent hashing** maps keys onto a stable hash space so a membership change affects only part of the placement. For equally weighted nodes with uniform placement, adding node N+1 moves an expected fraction `1/(N+1)` of keys to the new node. The expectation concerns key placement, not equal traffic or bytes. [Dynamo partitioning, section 4.2](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf).

> Adding a node changes ownership only for the arcs assigned to it. Existing keys outside those arcs keep their owners.

The hash space stays fixed while node positions change.

### The ring

Start with the output space of your hash function, say the integers from 0 to 2³²−1. Bend it into a circle, so the number after the maximum wraps around to 0. That circle is the **ring**, and it's fixed forever. It doesn't change when machines come and go, which is the whole trick.

Now place things on it:

1. **Hash each node's identity** (its hostname, say) to get a position on the ring.
2. **Hash each key** the same way to get its position.
3. **A key belongs to the first node you meet going clockwise** from the key's position, wrapping past 0 if you run off the end.

That's the entire algorithm. There's no shard count in it anywhere, which is why adding a node doesn't recompute everybody.

The ring below runs 0 to 999 instead of 0 to 2³²−1 so the arithmetic stays readable. Positions are `md5(name) mod 1000`, so you can reproduce every value here.

![Three nodes and six keys placed on a 0 to 999 ring, with each node's arc of ownership](assets/partitioning-and-sharding/04-consistent-hash-ring.svg)

```text
nodes                        keys
  node-a   164                 account:63    338
  node-b   623                 account:42    350
  node-c   650                 account:9     282
                               account:104   656
                               account:88    860
                               account:17    922
```

Walk clockwise from each key to find its owner. `account:63` sits at 338, and the next node clockwise is `node-b` at 623. Same for `account:42` at 350 and `account:9` at 282. `account:104` at 656 finds nothing above it before the ring ends, so it wraps around to `node-a` at 164. So do `account:88` and `account:17`.

Keep node positions in a sorted array and binary search for the first position greater than or equal to the key’s position, wrapping to the first node if necessary. Lookup is `O(log N)` with one position per node; with V virtual positions per physical node, it is `O(log(NV))`. Each router needs a sufficiently current copy of the membership and positions.

### What happens when you add a node

Now bring up `node-d`, which hashes to 831.

![The same ring after node-d joins at position 831, with the single arc that changes hands](assets/partitioning-and-sharding/05-consistent-hash-add-node.svg)

`node-d` claims the arc from 650 to 831, the span between it and the node before it. That arc used to belong to `node-a`, because `node-a` owned everything from 650 all the way round past 0 up to 164.

Count what moved. `account:104` at 656 is now inside `node-d`'s arc, so it transfers from `node-a` to `node-d`. That's it. `account:88` and `account:17` stay on `node-a`. All three keys on `node-b` never move, and `node-b` isn't even involved in the operation. One key of six moved, and exactly one pair of machines exchanged data.

Removing a node is the mirror image. Take `node-c` away and its arc merges into the next node clockwise, which inherits those keys. Nobody else is affected.

For comparison, the modulo example changes about 80% of uniformly hashed key assignments when moving from four shards to five. The physical bytes moved depend on value sizes and the migration implementation.

### Why the plain ring is unbalanced

Look at that first ring again and you'll notice something uncomfortable. `node-c` at 650 owns the arc from 623 to 650. That's 27 units out of 1000, so it owns 2.7% of the key space while `node-b` owns 46%. In the worked example, `node-c` holds **none** of the six keys.

Random node placement creates unequal gaps. The worked ring makes that visible: `node-a` owns 514 units, `node-b` owns 459, and `node-c` owns 27. Uniformly distributed keys therefore do not imply uniform load across these three machines. The actual gap sizes depend on the selected positions.

### Virtual nodes

The fix is to stop giving each machine one position and give it many. Instead of hashing `node-a` once, hash `node-a#0`, `node-a#1`, `node-a#2` and so on, placing each result on the ring as a separate point that all route back to the same physical machine. These points are **virtual nodes**, or **vnodes**.

![node-a, node-b and node-c each placed at three points on the ring instead of one](assets/partitioning-and-sharding/06-virtual-nodes.svg)

Each machine owns several small arcs rather than one large arc. This usually reduces placement variance because one unusually large gap becomes only part of a machine’s allocation. The example deliberately uses three positions per machine so you can inspect them; it is still visibly uneven.

More virtual positions also spread the ownership inherited after a failure across several surviving machines. The trade-off is more routing metadata and more repair relationships. Choose token count and allocation strategy from the engine’s versioned guidance and measured balance; there is no universal count or bound on the busiest node’s load.

### What consistent hashing does not fix

It aims to distribute many keys across owners. One celebrity key still has one primary owner, and large values can create byte imbalance. Section 13 handles these workload problems. A routing-map change also does not transfer data by itself; section 14 supplies the migration protocol.

Consistent hashing reduces placement changes during resizing. A fixed set of logical partitions provides another way to keep most key assignments stable.

## 9. The fixed partition count, and when to prefer it

Separate a stable key-to-partition rule from the changeable partition-to-machine map. Kafka topics and Citus distributed tables expose versions of this indirection, although their partitioning and resizing constraints differ.

Go back to plain modulo and notice precisely what went wrong: we computed `hash(key) % number_of_machines`, which tied the key's identity to a number that changes. So don't do that. Use a number that never changes.

Pick a logical partition count `P` with enough granularity for the planned capacity. Keep the key-to-partition rule stable during ordinary machine additions:

```text
key → partition       hash(key) % 16        fixed while machine ownership changes
partition → machine   a lookup table         changed whenever you like
```

In the figure, 16 logical partitions start on four machines, four per machine. Add a fifth machine and move three partitions onto it. Every key keeps its partition number; only the partition-to-machine map changes.

![The two maps: keys to a fixed set of 16 partitions, and partitions to the machines that currently hold them](assets/partitioning-and-sharding/07-fixed-partitions.svg)

With uniform partitions, the new machine takes roughly its fair share of the data. The control plane chooses complete partitions to move:

- The unit of placement is a logical partition. The engine can copy its data and stream intervening changes as one migration, although the physical transfer is not necessarily a sequential file copy.
- A controller can assign partitions by measured bytes and load. A fixed number of indivisible partitions still limits granularity: an oversized partition may need to split or change its key rule.
- The map is explicit metadata you can inspect. Update it through the supported ownership protocol rather than hand-editing around an in-progress transfer.

The cost is granularity and metadata. Too few partitions limit distribution and make each move large; too many increase per-partition memory, handles, recovery work and fan-out. Estimate future bytes per partition and rebuild time before choosing P. Some engines can split partitions later; others require a more involved reorganisation. For Kafka, increasing a topic’s count changes keyed routing under the default partitioner and can split one key’s history across partitions. [Kafka operations](https://kafka.apache.org/38/operations/).

Consistent hashing is useful when clients or peers compute placement from shared membership, as in some cache clients and token-ring databases. They still need a membership-distribution mechanism and a policy for stale views.

An explicit partition map is useful when a control plane already assigns ownership and should act on measured load. A control plane can also manage ranges or tokens, so its existence alone does not dictate one algorithm. Choose based on migration granularity, routing metadata, workload skew and the database’s supported operation.

A directory can also assign individual tenants or key groups explicitly.

## 10. Directory-based sharding

Keep a lookup table that says where each key lives, and consult it on every request.

```text
user_to_shard
  user 15    → shard 1
  user 87    → shard 4
  user 204   → shard 2
```

An explicit directory can assign an enormous tenant dedicated capacity or pin a tenant to a permitted region. Hash placement can also be combined with overrides, but the overrides become another ownership map that routers must understand.

A directory adds a routing dependency. Cache entries in routers to avoid a remote lookup on every query, but associate them with an ownership version. During migration, stale routers must refresh or follow a safe redirect; they must not continue writing to a former owner merely because their cache entry has not expired.

The usual compromise is to use the directory at a coarse grain: map *partitions* to machines through a directory rather than individual keys. That's exactly what section 9 described, and it's why the fixed partition count is really directory sharding with the key-to-partition step done by a hash.

Use a tenant-level directory when selective placement materially helps, such as data residency or exceptionally large customers. Replicate its authoritative state and test stale-cache behaviour. For uniform keys without placement exceptions, a simpler partition mapping may be sufficient.

You now have a shard key and a way to place it. The remaining sections are about what sharding broke.

## 11. The queries that no longer work

Operations that no longer fit one shard need a routing or coordination plan.

**Queries that don't name the shard key.** You sharded by `account_id`, and support asks for payment `p-7fa3`. The router has no idea which machine holds it, so it asks all 64 and waits. This is a **scatter-gather**, and the cost isn't the extra network calls, it's the tail. Assume independent responses: a shard answers in 2 ms except for a 1% chance of taking 20 ms. Then the probability that at least one of 64 shards is slow is `1 − 0.99⁶⁴`, which is about 47%. About 47% of these fan-outs encounter a slow response. Shared dependencies can correlate delays, so this calculation is an illustrative model rather than a measured tail-latency prediction.

![A query that names the shard key against one that must ask all 64 shards](assets/partitioning-and-sharding/08-scatter-gather.svg)

Keep a **global secondary index** mapping `payment_id → account_id`, itself partitioned by `payment_id`. Lookup becomes two routed reads instead of 64. A new payment now also updates a derived record. If the update is asynchronous, a missing index entry may mean “not indexed yet” rather than “no such payment”. Choose its freshness and repair policy from the support workflow, and size the extra writes and lookups rather than declaring a fixed request-rate threshold.

![A local index inside each shard against a global index sharded by its own key](assets/partitioning-and-sharding/09-local-vs-global-index.svg)

The alternative, a **local index** inside each shard, makes writes cheap and keeps the index consistent with its rows, but a lookup still has to ask every shard because any of them might hold a match. Local indexes are for narrowing a query you've already routed to one shard, not for finding the shard.

**Aggregations across everything.** Computing total payment volume directly from source rows requires all relevant shards. A precomputed summary or CDC-fed analytics store can avoid fan-out on each dashboard request. Choose its update delay and reconciliation policy from the freshness requirement; a financial report may also require a consistent reporting cutoff.

**Joins.** Rows on different shards need network exchange to join. Co-locate tables that commonly join on the same key when the resulting load distribution is acceptable. Distributed SQL engines can execute cross-shard joins; their cost depends on selectivity and data movement, so measure them before deciding whether to remodel.

Queries can remain local, use a routing index, or use a separately maintained representation. Choose the representation from its required freshness and repair behaviour, not merely its fastest read path.

Writes introduce a different question: which changes must become visible atomically?

## 12. Transactions that cross shards

On one machine, moving money between two accounts is a transaction and you don't think about it. Either both rows change or neither does, and the database guarantees it.

Shard by `account_id` and a transfer between accounts can cross machines. An ordinary local transaction no longer spans both participants; a database may supply a distributed transaction protocol to preserve atomicity.

**Two-phase commit** first asks each participant to prepare durably, then records and distributes a commit or abort decision. Prepared participants may hold locks while waiting. If the decision cannot be recovered, they can block, which makes coordinator durability and recovery important. Replicating the decision service reduces the single-process failure risk but does not remove network coordination. Distributed SQL engines use coordinated transactions in production; choose them when their guarantees and measured costs fit.

Choose according to the invariant you must preserve.

**Co-locate what can be local.** Keep one account’s entries and balance on its shard so posting to that account is a local transaction. This does not make a transfer between two arbitrary accounts local. A key that helps one operation may still require cross-shard coordination for another.

**Use a saga when intermediate states are acceptable.** A saga records a sequence of local transactions and compensating actions. A transfer can debit A, credit B and compensate A if the credit permanently fails. A timeout is ambiguous, so each action needs an idempotent identifier and a durable state machine to determine whether to retry or compensate. Show the transfer as pending until its outcome is known. Compensation is a new transaction and cannot undo an external effect already observed. [Distributed Transactions](../06-consistency/03-distributed-transactions.md) explains the choices in depth.

**Accept delayed derived values where permitted.** A displayed follower count may tolerate a delay, while a spending constraint may not. State the required invariant and freshness rather than applying one transaction policy to every field.

<details><summary>Payments are sharded by account_id. Support needs payment_id lookup, and a transfer touches two accounts. Which problem does a global index solve?</summary><p>The index identifies the account and therefore the shard for a payment lookup. It does not make the transfer atomic across account shards. Use the database’s distributed transaction support if atomic visibility is required, or an explicit pending-transfer workflow with idempotent actions if intermediate states are acceptable.</p></details>

Even a well-routed operation can overload a shard when a single account dominates traffic.

## 13. Hot shards

Even a key that distributes stored bytes well can have uneven traffic. Count the operations reaching each group as well as the records it holds.

If profile reads and appendable activity are grouped by account, one celebrity account can dominate its owner’s work. A service-wide average can conceal that overloaded shard. The figure uses account 42 with 18,000 writes/s to show the difference between one indivisible key and several event buckets.

![Write rate per shard with one celebrity account, and the same load after that key is split into sixteen buckets](assets/partitioning-and-sharding/10-hot-shard.svg)

Hashing does not help here, and neither does adding shards, which is the first thing most people try. One key hashes to one shard at any shard count, so 18,000 writes a second against a single key stay on one machine whether you run 8 shards or 800.

What does work:

**Split the key itself.** For independently appendable records, add a suffix such as `account:42#0` through `account:42#15` and choose a bucket for each event. The figure assumes you explicitly place those buckets on sixteen distinct shards, giving an expected 18,000 / 16 = 1,125 writes/s per bucket under uniform assignment. Ordinary hashing can put multiple buckets on the same shard, so it does not guarantee that distribution. Reads must query the buckets and merge. Persist an event’s bucket or derive it from its stable ID so retries find the same record.

**Isolate the key.** Dedicated placement protects neighbours from the hot account. It does not raise the capacity of the account beyond that dedicated shard’s limit.

**Put a cache in front of it.** A hot read key can benefit from caching, request coalescing and sufficient cache-serving capacity. Durable writes still need processing, and a hot mutable balance cannot be split like independent payment events without a coordination rule. Time buckets help only if concurrent work spans buckets; appending today’s date leaves today’s writes together.

Managed systems automate parts of this. DynamoDB can split an item collection across sort-key ranges in supported layouts; a hot individual item and an ever-increasing hot tail remain different limits. MongoDB’s balancer migrates ranges to balance data, with details depending on version. Neither fact guarantees that an arbitrary hot operation will spread. [DynamoDB split-for-heat behaviour](https://aws.amazon.com/blogs/database/part-2-scaling-dynamodb-how-partitions-hot-keys-and-split-for-heat-impact-performance/), [MongoDB balancer](https://www.mongodb.com/docs/manual/core/sharding-balancer-administration/).

Monitor per-shard latency, utilisation and queue depth as well as fleet totals. The busiest-to-median load ratio can expose skew that the average conceals. Also alert directly on latency or saturation so a changing median cannot hide a failing shard.

## 14. Resharding without downtime

Eventually you need more shards. You picked 8 and you need 16, or you picked the wrong key and have to redo it.

Changing placement can move only selected partitions; changing the key may rewrite the entire dataset. In both cases, keep one authoritative owner while preparing the replacement. A safe outline is:

```text
1  record a source snapshot position and start retaining/capturing later changes
2  copy that snapshot to the target; apply ordered changes without stale overwrites
3  catch up, including deletes; compare contents at a consistent checkpoint
4  fence or briefly pause old writes; drain changes through the cutover position
5  change the ownership version and route reads/writes to the new owner
6  retain a recovery path; remove the old copy after the rollback window
```

For example, the snapshot holds `payment p-7fa3` at version 5 while a concurrent update produces version 6. A blind backfill that arrives after the update would restore version 5. Snapshot/log coordination or version-checked application must prevent that overwrite. A delete needs a corresponding event or marker too, or the copy can resurrect the removed row.

Application dual-writing creates another failure: the old write succeeds while the new write times out. A durable change stream or transactional outbox can retain the obligation to update the target; two independent best-effort calls cannot. Both delivery and target application need idempotent operation IDs. [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) covers this replication obligation.

Compare row contents as well as counts, using a shared checkpoint so legitimate ongoing writes do not look like corruption. Rate-limit copying against source latency, replication lag and spare network capacity. Cutover must reject stale routers at the old owner. After new writes begin, routing back to an old, stale copy is not a safe rollback: reverse replication or another reconciled recovery path is required.

Use an engine-supported workflow where possible. Vitess coordinates copying, replication, validation and traffic switching through VReplication and `Reshard`; check the workflow for your installed version. [Vitess stable resharding documentation](https://vitess.io/docs/24.0/reference/vreplication/reshard/).

Failure recovery and capacity rebalancing need different controls. Automated movement can be safe with stable failure detection, rate limits, capacity budgets and pause conditions. Starting an unbounded rebuild whenever a node briefly stops responding can instead overload healthy neighbours. Test that feedback loop before enabling automation.

<details><summary>The target has the same row count as the source. Can you switch writes and delete the source?</summary><p>No. Equal counts do not establish equal values or complete delete propagation. Validate contents at a consistent checkpoint, drain changes through cutover, fence stale writers and establish a recovery path for writes accepted after the switch. Retain the source for the agreed rollback window.</p></details>

## 15. Every shard still needs replicas

A shard is a slice of your data. Replicas are copies of that slice. Without another durable copy or a recoverable backup, losing a shard loses its records. With an account-based key, the loss affects accounts assigned there; it is not necessarily a fraction of every customer’s history.

Each shard therefore needs a durability and availability policy. A single-leader shard can use a leader and followers; other replication models are possible. [Replication](01-replication.md) explains the acknowledgement and promotion rules.

![Four shards, each with one leader and two followers, spread so no machine holds two copies of one shard](assets/partitioning-and-sharding/11-shards-and-replicas.svg)

Place copies across the failure domains you intend to tolerate, and spread leader work across machines. Sixty-four shards with three copies produce 192 replica placements, which can share server processes. Placing all leaders on two machines concentrates writes there even if follower storage is well distributed.

A shard-local failure can affect fewer accounts than a database-wide failure. A physical host may lead many shards, however, so recovery can interrupt all of those groups at once. Reserve enough capacity for the surviving hosts to carry that workload.

## 16. What your database already does for you

A managed or distributed database can implement routing and movement, but it still needs an access pattern, placement constraints and a capacity budget from you.

Modern distributed databases shard for you, and the main thing to know is that they don't do it the same way:

- **Cassandra** with its Murmur3 partitioner hashes keys into token ranges; configured token placement determines ownership. Section 8 explains the token-ring model.
- **DynamoDB** hashes the partition key to place items, and splits partitions as they grow. It's hash-based, but it's managed internally and isn't a ring you interact with.
- **MongoDB** places shard-key ranges or hashed-key ranges across shards. Its balancer moves data according to its versioned rules; the default policy is not a promise of equal traffic.
- **Vitess** and **Citus** put a sharding layer in front of MySQL and Postgres, handling routing, cross-shard queries and online resharding, so you keep SQL and your existing engine.

Your job is to choose a key, identify the operations it makes expensive and test the engine’s growth and failure procedures. Buying routing and migration tooling reduces implementation work without removing those decisions.

## 17. In an interview

Establish the bottleneck from a measured or explicitly assumed workload. Row count alone does not determine whether to shard: indexes, transaction size, contention and hardware affect capacity.

For a worked estimate, assume your benchmark meets the latency target at 8,000 writes/s per primary shard. Reserve 30% capacity, so the planned limit is 5,600 writes/s. At the example’s 60,000 writes/s peak, `ceil(60,000 / 5,600) = 11` primary shards is only a uniform-load lower bound. With 32 shards, average load is 1,875 writes/s; a shard at twice that average reaches 3,750 writes/s. A single hot account can still exceed the bound and requires separate analysis.

Twenty TB across 32 evenly sized shards is about 625 GB per shard. Three full copies require about 60 TB before indexes, WAL, backups and free-space reserves. A 625 GB copy at a sustained 100 MB/s takes about 6,250 seconds, or 104 minutes, before competing live traffic. The capacity decision must allow both normal operation and rebuilds.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why account_id? | It keeps account reads and posting local. | Name payment-ID lookup and inter-account transfers as separate costs. |
| How do you add capacity? | Move selected partitions through an ownership map. | Explain snapshot/log coordination, stale-router fencing and rollback after new writes. |
| What about a celebrity account? | Bucket appendable events or isolate the tenant. | Check collisions, retry routing and whether the operation is actually splittable. |
| Why not shard yet? | Tune or partition locally if that meets the target. | Compare operational cost and measured headroom before adding distributed coordination. |

The application team owns access patterns and transaction invariants. The database platform owns the routing contract and supported migration mechanism; both must agree on cutover and rollback. Global uniqueness, cross-shard atomicity and regional durability need explicit designs rather than following automatically from a shard key.

## 18. Quick Reference

```text
local partition  smaller query/maintenance units on shared instance capacity
sharding         independently placed row groups; extra capacity and coordination
key              enough groups · bounded skew · locality for required operations
range            ordered scans; sequential hot tail needs a distribution strategy
hash % N         N→N+1 remaps about N/(N+1) of uniformly hashed keys
consistent hash  fixed ring; expected 1/(N+1) moves to an equally weighted new node
vnodes           more arcs reduce placement variance; traffic skew remains
fixed P          key→partition stable; ownership map changes during safe migration
directory        explicit placement; version caches and fence former owners
scatter-gather   independent 1% slow chance × 64 shards → ~47% hit a slow shard
global index     routed lookup; freshness, write delivery and repair need contracts
transactions     local where possible; distributed atomicity or explicit saga states
hot key          bucketing for splittable work; hashing does not ensure distinct shards
resharding       snapshot + changes → validate → fence/drain → switch → retain recovery
replicas         copies per shard across the intended failure domains
```

## 19. Related Notes

- [Replication](01-replication.md): the copies inside each shard, and the failover you inherit.
- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md): regional replication and recovery objectives for each shard.
- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): choosing keys before any of this comes up.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): two-phase commit and sagas in full.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the layer that absorbs hot reads before you split anything.
- [Kafka Topics, Partitions, and the Log](../14-kafka/01-topics-partitions-and-the-log.md): Kafka partitions, key hashing, and ordering within one.
