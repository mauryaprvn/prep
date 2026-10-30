# Partitioning and Sharding

Your payments service has run on a single Postgres instance for two years and it has been fine. Every time it got slow you bought your way out: more cores, more memory, faster disks. That worked, and it kept working for longer than you expected.

It isn't working now. The table is 20 TB, you're taking 60,000 writes a second, and the instance size you'd want next doesn't exist. Even Amazon Aurora, which stretches further than almost anything you can rent, [caps a cluster volume at 256 TiB](https://aws.amazon.com/about-aws/whats-new/2025/07/amazon-aurora-postgresql-database-clusters-256-tib-storage-volume/). Read replicas don't help, because every replica holds the whole dataset and replays every write, so they add read capacity and nothing else.

When one machine can't hold your data or keep up with your writes, there is one honest answer left: split the data across many machines. That's sharding, and this note is about how to do it and what it takes away from you.

## 1. Partitioning and sharding are not the same word

People use these two words as if they were interchangeable, and most of the time it doesn't matter. It matters enough to get straight once, because the two things solve different problems.

**Partitioning** means breaking one large table into smaller pieces. The pieces can live on the same machine. Nothing about partitioning says anything about a second server.

**Sharding** means spreading those pieces across separate machines, each with its own CPU, memory, disk and connection pool. The dataset is the union of the shards, and no machine holds all of it.

So every shard is a partition, but a partition is only a shard when it sits on its own machine. The useful question isn't which word someone used, it's this: **is your data on one machine or many?** Partitioning makes one machine work more efficiently. Sharding gives you more machines. If you're out of CPU or out of disk, only the second one helps.

The vocabulary is inconsistent across products, so don't let it trip you up. Cassandra, Kafka and DynamoDB all say "partition" for pieces that definitely live on different machines. MongoDB and Vitess say "shard". Nobody is wrong, and an interviewer who says "partition" when they mean "shard" is not testing you.

Before you reach for more machines, it's worth knowing what the cheaper option buys you, because a surprising number of teams shard when partitioning alone would have held them for another two years.

## 2. What partitioning alone buys you

Take an `orders` table with 500 million rows and 2 TB of data, all on one instance. A query for last month's orders scans the whole thing. The index on `created_at` is enormous, so it no longer fits comfortably in memory and every lookup drags pages off disk. `VACUUM` has to walk 500 million rows. Rebuilding an index locks you out for hours.

Partitioning splits that one table into many child tables by some rule, and the database tracks which rows went where. The data hasn't moved off the machine. But now the query for last month touches one child table of 15 million rows instead of 500 million, because the planner can prove the other children can't contain matching rows. That's called **partition pruning**, and it's most of the win.

The rest of the win is operational, and it's the part people underrate:

- Each partition has its own indexes, so each index is small enough to stay in memory and fast to rebuild.
- `VACUUM` and `ANALYZE` run per partition, so maintenance stops being one enormous job.
- Deleting old data becomes `DROP TABLE orders_2023_01`, which is instant and reclaims disk immediately. The `DELETE` it replaces would have taken hours, generated enormous WAL, and left the space to be vacuumed later.

In Postgres you declare it and the planner does the rest:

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

Here's the limit, and it's absolute. Those partitions share one set of cores, one disk, one WAL, one connection limit. Partitioning makes each query cheaper, so you get more headroom out of the machine you already own. It does not give you a second machine. When the bottleneck is total write throughput or total storage, partitioning cannot help you, and that's the moment sharding becomes the answer rather than an over-engineering mistake.

## 3. Two directions to cut a table

Whether you stay on one machine or spread across many, there are only two ways to cut a table, and it's worth being precise about which one you mean.

![One orders table cut by row into horizontal partitions, and cut by column into vertical partitions](assets/partitioning-and-sharding/01-horizontal-vs-vertical.svg)

**Horizontal partitioning** splits by row. Every piece has the identical schema and holds a disjoint subset of rows: orders 1 to 10 million here, 10 to 20 million there. This is the one that scales, because rows are what you have 500 million of, and it's what people mean 95% of the time they say sharding.

**Vertical partitioning** splits by column. Same rows, fewer columns per piece. You keep the columns you read constantly in the main table and move the bulky, rarely-read ones somewhere else.

Vertical partitioning is less famous and genuinely useful in one specific case. Suppose your `payments` table carries a `gateway_response` JSON column averaging 40 KB, which you read only when a dispute comes in. Postgres stores rows in 8 KB pages, so a wide row means fewer rows per page, and a query reading ten small columns still drags all that JSON through the buffer cache. Move the blob to a `payment_responses` table keyed by `payment_id` and the main table's rows shrink dramatically, so far more of them fit per page and in memory. Common queries get faster without any new hardware.

What you pay is a join or a second lookup on the rare path that does want the blob. That's usually an easy trade, but notice it's a one-time improvement: you've made rows smaller, not given yourself more machines. Run out of capacity again and you're back to splitting rows.

So horizontal is the direction that scales. The rest of this note is about doing it across machines.

## 4. Sharding is two decisions, not one

Once you've decided to shard, people tend to collapse the whole thing into one sentence: "I'll shard by user ID." That sentence is only half an answer, and the missing half is where the failures come from.

There are two separate decisions:

1. **What you shard by.** A field in your data, called the **shard key**. It decides how rows get grouped: all of user 42's rows belong together because they share a shard key value.
2. **How you distribute those groups.** The rule that assigns a shard key value to an actual machine. This is a function you choose, and it decides how evenly data lands and how painful it is to add machines later.

Choosing `user_id` as the shard key says nothing about whether you're using ranges, a hash, or a lookup table to place those users. You need both, they fail in different ways, and we'll take them in order.

## 5. Choosing the shard key

This is the decision that's hard to undo. Change it later and you rewrite every row into a new layout, which is a migration measured in weeks. So it's worth getting right, and getting it right means looking at your queries rather than at your schema.

A good shard key does three things.

**It has high cardinality.** Cardinality is just the number of distinct values the field can take. You need many, because the number of distinct values is a hard ceiling on the number of shards you can ever have. Shard by `is_premium` and you get two shards, forever, no matter how many machines you buy. Shard by `country` and you get roughly 200, except they're wildly uneven. Shard by `user_id` with 50 million users and you'll never run out of room to split.

**Its values spread evenly.** High cardinality isn't sufficient, because what matters is how rows and traffic actually distribute. `country` has 200 values and is still a poor key when 70% of your users are American: that one shard holds most of the data and takes most of the load while the others idle.

**It matches how you query.** This is the one people skip, and it's the one that quietly ruins designs. If a query names the shard key, the router knows exactly which machine to ask and sends one query to one shard. If it doesn't, the router has no idea where the answer lives, so it asks every shard and merges the results. The difference between those two is the difference between a 2 ms query and a query that costs you 64 network round trips and waits for the slowest one.

Some concrete calls:

- `user_id` for a social app is close to perfect. Millions of distinct values, naturally even, and nearly every query is already scoped to one user: their feed, their posts, their notifications.
- `order_id` for an order-lookup service works well. Huge cardinality, even by construction, and the common query is "fetch this order".
- `tenant_id` for a B2B SaaS product is the standard choice, and it's the one case where range sharding shines, which section 6 gets to. Each customer's data stays together, which is exactly what their queries want and often what their compliance team wants too.
- `is_premium` or any boolean is a non-answer. Two shards, permanently, and one of them holds 95% of your users.
- `created_at` on a growing table is the classic trap. It has millions of distinct values and spreads evenly *across history*, but all new writes carry today's date, so every insert lands on whichever shard owns the present. You've built a system where one machine takes 100% of the write load and the rest serve old reads.

There's a tension here you can't always escape. In our payments service, the heaviest read is "show me this account's payments", which wants `account_id`. But support staff look up payments by `payment_id`, which under an `account_id` key could live on any shard. You can't optimize for both with one key, so you optimize for the frequent query and buy your way out of the rare one, which section 11 covers.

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

Ranges have a real advantage that hashing can never give you: **order is preserved**, so a query for a span of keys touches a small number of adjacent shards instead of all of them. "Every order between IDs 500,000 and 600,000" is one shard. If you shard a time-series table by timestamp, "everything from last Tuesday" is one shard. Ranges also split gracefully. When one gets too big, you cut it in two at a midpoint and only that range's data moves.

The problem is that real access patterns are almost never uniform across a range. Shard by `created_at` and you get the trap from the last section in its purest form: the shard holding the current month absorbs every write while the other shards sit nearly idle, holding data nobody reads. Even by `user_id`, if IDs are assigned sequentially then your newest users are your most active users and they're all crowded onto the last shard.

Range sharding earns its place when different users genuinely query different ranges. Multi-tenant SaaS is the clean case: give each customer a range, and customer A's queries never touch customer B's shards, so load spreads by customer activity instead of by recency. It's also a good fit when range scans dominate your workload and you'd lose too much by scattering keys.

For most workloads, though, you want the opposite property: you'd rather give up ordered scans and get even distribution for free. That's what hashing does.

## 7. Hash-based sharding, and the problem with modulo

Run the shard key through a hash function and use the result to pick a shard. A hash scrambles its input, so neighbouring keys land in completely different places and any input distribution comes out roughly uniform. You stop caring whether user IDs are sequential or clustered.

The obvious implementation is modulo:

```text
shard = hash(user_id) % 4

user 42  → hash → 2938471  % 4 = 3  → shard 3
user 43  → hash → 8172633  % 4 = 1  → shard 1
user 44  → hash → 1029384  % 4 = 0  → shard 0
```

This is genuinely good. Distribution is even without you doing anything, routing is one cheap computation with no lookup table, and new users spread themselves automatically. If somebody says "hash sharding" with no further detail, this is what they mean, and it's the default most interviewers assume.

Now add a fifth shard, and watch what happens.

Every key is recomputed as `% 5` instead of `% 4`. A key keeps its home only if `h % 5` happens to equal `h % 4`, which is rare. Work it out for the general case of going from `N` shards to `N+1`: a key stays put only when `h % (N+1) == h % N`, which holds for roughly one key in `N+1`. So about `N/(N+1)` of your keys move. Going from 4 shards to 5 relocates about 80% of your data. Going from 8 to 9 relocates about 89%.

![Keys under hash modulo when a fifth shard is added, with the keys that change home highlighted](assets/partitioning-and-sharding/03-modulo-remap.svg)

That's not merely slow, it's dangerous, and the reason is subtle. During the migration, a key's data is still on its old shard while the routing function already points at the new one. Reads miss. For a cache, that means your hit rate collapses to near zero and all that traffic lands on the database behind it, which is how a routine capacity increase turns into an outage. For a database, it means moving 20 TB while serving traffic that can't find its own rows.

You could freeze writes, move everything, and restart. At 20 TB that's a maintenance window measured in days, which nobody will give you.

What you actually want is a distribution rule where adding a machine moves only the data that machine will own, and leaves every other key exactly where it is. That rule exists, it's called consistent hashing, and it's the next section.

## 8. Consistent hashing

Consistent hashing was invented for web caches at MIT in 1997, where the problem was sharper than in a database: a cache node dies, and with modulo routing every client suddenly disagrees about where everything lives. The goal was a rule with this property:

> When the number of nodes changes from `N` to `N+1`, about `1/N` of the keys move, and only between neighbours. Every other key stays exactly where it was.

Here's how it gets there.

### The ring

Start with the output space of your hash function, say the integers from 0 to 2³²−1. Bend it into a circle, so the number after the maximum wraps around to 0. That circle is the **ring**, and it's fixed forever. It doesn't change when machines come and go, which is the whole trick.

Now place things on it:

1. **Hash each node's identity** (its hostname, say) to get a position on the ring.
2. **Hash each key** the same way to get its position.
3. **A key belongs to the first node you meet going clockwise** from the key's position, wrapping past 0 if you run off the end.

That's the entire algorithm. There's no shard count in it anywhere, which is why adding a node doesn't recompute everybody.

Let's do it with real numbers. The ring below runs 0 to 999 instead of 0 to 2³²−1 so the arithmetic stays readable, and positions are `md5(name) mod 1000`, so you can reproduce every value here.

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

To look this up you don't walk anything. Keep the node positions in a sorted array and binary search for the first position greater than the key's, which is `O(log N)` and runs in nanoseconds. Each router holds a copy; the array is tiny.

### What happens when you add a node

Now bring up `node-d`, which hashes to 831.

![The same ring after node-d joins at position 831, with the single arc that changes hands](assets/partitioning-and-sharding/05-consistent-hash-add-node.svg)

`node-d` claims the arc from 650 to 831, the span between it and the node before it. That arc used to belong to `node-a`, because `node-a` owned everything from 650 all the way round past 0 up to 164.

Count what moved. `account:104` at 656 is now inside `node-d`'s arc, so it transfers from `node-a` to `node-d`. That's it. `account:88` and `account:17` stay on `node-a`. All three keys on `node-b` never move, and `node-b` isn't even involved in the operation. One key of six moved, and exactly one pair of machines exchanged data.

Removing a node is the mirror image. Take `node-c` away and its arc merges into the next node clockwise, which inherits those keys. Nobody else is affected.

Compare that to modulo, where adding a fifth shard rewrote 80% of everything and every machine shipped data to every other machine.

### Why the plain ring is unbalanced

Look at that first ring again and you'll notice something uncomfortable. `node-c` at 650 owns the arc from 623 to 650. That's 27 units out of 1000, so it owns 2.7% of the key space while `node-b` owns 46%. In the worked example, `node-c` holds **none** of the six keys.

This isn't bad luck with my example, it's what random placement does. Drop `N` points at random on a circle and the gaps between them vary enormously; some are several times the average. Simulating it with real hashes, the busiest node's share compared to a perfectly fair share comes out like this:

```text
nodes   busiest node holds
   3    1.8x its fair share
  10    2.9x
  50    4.5x
```

A system where one machine out of fifty carries four and a half times its share has not solved the problem it set out to solve.

### Virtual nodes

The fix is to stop giving each machine one position and give it many. Instead of hashing `node-a` once, hash `node-a#0`, `node-a#1`, `node-a#2` and so on, placing each result on the ring as a separate point that all route back to the same physical machine. These points are **virtual nodes**, or **vnodes**.

![node-a, node-b and node-c each placed at three points on the ring instead of one](assets/partitioning-and-sharding/06-virtual-nodes.svg)

Each machine now owns many small arcs scattered around the ring rather than one large arc of random size. Averaging many independent draws is far more stable than taking one, and the imbalance shrinks roughly as 1/√V. Running the same simulation with `V` positions per machine:

```text
          V=1     V=10    V=50    V=100   V=256
 10 nodes 2.90x   1.55x   1.23x   1.16x   1.10x
 50 nodes 4.50x   1.84x   1.35x   1.24x   1.14x
```

At 100 to 256 virtual nodes each, the busiest machine carries 10 to 25% more than its share, which is a normal thing to operate. That's why real implementations use numbers in that range: the classic memcached `ketama` client uses 160 points per server.

Virtual nodes buy a second thing that matters more during an incident. With one position each, a dead machine dumps its entire load onto the single node clockwise from it, which may well tip that one over too. With 200 positions, its load splits into 200 pieces that scatter across every surviving machine, so each one absorbs a small increase.

Cassandra exposes this directly as `num_tokens`, which has defaulted to 16 since Cassandra 4.0 and was 256 before that. The reduction looks like it contradicts everything above, and it doesn't: 4.0 also ships an allocation algorithm that *places* tokens deliberately to balance the ring instead of hashing them at random, and a smart placement of 16 beats a random 256.

### What consistent hashing does not fix

It distributes *keys* evenly. It knows nothing about how much traffic each key gets, so a single celebrity key still lands on exactly one machine and hammers it. It also doesn't equalize bytes, so a shard that happens to own a few enormous rows stays large. Those are separate problems, handled in section 12.

So consistent hashing solves resizing beautifully. But it's not the only way to solve it, and it's not what most systems you'll actually use have chosen.

## 9. The fixed partition count, and when to prefer it

Here's the alternative, and it's worth understanding because Kafka, Elasticsearch, Citus, Riak and Couchbase all work this way.

Go back to plain modulo and notice precisely what went wrong: we computed `hash(key) % number_of_machines`, which tied the key's identity to a number that changes. So don't do that. Use a number that never changes.

Pick a partition count `P` up front, much larger than your machine count, and keep it forever:

```text
key → partition       hash(key) % 64        fixed for the life of the system
partition → machine   a lookup table         changed whenever you like
```

With 64 partitions on 8 machines, each machine owns 8 partitions. Add a ninth machine and you move 7 whole partitions onto it, one from most of the existing machines. Every key keeps the same partition number it always had. Only the second map changed.

![The two maps: keys to a fixed set of 64 partitions, and partitions to the machines that currently hold them](assets/partitioning-and-sharding/07-fixed-partitions.svg)

This moves roughly the same *fraction* of data as consistent hashing, about `1/N`. What differs is everything around the move:

- The unit of movement is a whole partition, so it's a bulk sequential file transfer rather than a scattered key-by-key copy.
- A controller can assign partitions by **measured** size and load, instead of hoping hash positions come out even. If partition 23 is twice the size of the others, put it alone on a machine. The ring can't express that.
- The map is a small explicit table you can read, audit and hand-edit during an incident.

The cost is that `P` is a commitment. Too few partitions and a single partition eventually grows past the point where you can rebuild a replica of it in reasonable time. Too many and you pay per-partition overhead on every machine (file handles, memory, metadata) and every query that fans out pays for each one. Pick `P` so that a single partition stays small enough to move and rebuild comfortably, and so that `P` divides nicely by the machine counts you expect to run. Powers of two between 64 and 4096 cover most systems. Kafka makes this concrete and slightly painful: you can increase a topic's partition count later, but doing so changes which partition a key hashes to, so key-based ordering breaks across the change.

**So when do you use which?** It comes down to whether a central authority exists.

Consistent hashing shines where there is **no coordinator**. Nodes join and leave on their own, and every participant must independently agree on where a key lives using only a list of members. That's peer-to-peer systems, gossip-based clusters like Cassandra and Riak, and client-side sharding of a memcached pool where fifty application servers must agree without talking to each other. Each client computes the ring and gets the same answer.

The fixed partition count wins where a **control plane already exists**: a Kafka controller, an Elasticsearch master, a Vitess topology service. Once something authoritative is already tracking cluster state, an explicit partition map is simpler to reason about and balances better, because it can act on real measurements instead of hash geometry.

If you're designing a system in an interview and you've already got a coordinator in your diagram, reach for fixed partitions. If you're sharding a cache from the client side, reach for consistent hashing.

There's a third option that throws out formulas entirely, and it's the right answer more often than its reputation suggests.

## 10. Directory-based sharding

Keep a lookup table that says where each key lives, and consult it on every request.

```text
user_to_shard
  user 15    → shard 1
  user 87    → shard 4
  user 204   → shard 2
```

No formula, which means no constraints. You can put one enormous customer on their own dedicated hardware. You can migrate a single tenant to a different shard overnight without touching anyone else. You can honour "this customer's data must stay in Germany" by pinning their row. No hash function will ever let you do any of that.

What you pay is a lookup before every query, which adds latency to the hot path and makes the directory a dependency that can fail. If the directory is down, your perfectly healthy shards are unreachable, because nothing knows where anything is. In practice you cache the directory aggressively in every application process and accept a small staleness window during migrations, which removes most of the latency cost but adds the complication of invalidating those caches when a key moves.

The usual compromise is to use the directory at a coarse grain: map *partitions* to machines through a directory rather than individual keys. That's exactly what section 9 described, and it's why the fixed partition count is really directory sharding with the key-to-partition step done by a hash.

Use a true per-key directory when tenants differ by orders of magnitude in size, or when individual customers need guarantees about placement. Otherwise take the hash. And be aware that in an interview a per-key directory invites a long detour about single points of failure, so if you propose it, say in the same breath that it's replicated and cached.

You now have a shard key and a way to place it. The remaining sections are about what sharding broke.

## 11. The queries that no longer work

Sharding quietly takes away three things you've relied on for your whole career, and it's better to meet them here than in production.

**Queries that don't name the shard key.** You sharded by `account_id`, and support asks for payment `p-7fa3`. The router has no idea which machine holds it, so it asks all 64 and waits. This is a **scatter-gather**, and the cost isn't the extra network calls, it's the tail. If a single shard answers in 2 ms typically but takes 20 ms one percent of the time, then the probability that at least one of 64 shards is slow is `1 − 0.99⁶⁴`, which is about 47%. Half your scatter-gather queries run at the slow shard's speed. Adding shards makes this worse, not better.

![A query that names the shard key against one that must ask all 64 shards](assets/partitioning-and-sharding/08-scatter-gather.svg)

You fix it by not doing it. Keep a **global secondary index**: a second sharded table mapping `payment_id → account_id`, itself sharded by `payment_id`. The lookup becomes two single-shard queries instead of 64. The cost is that writing a payment now writes to two shards, and the index is updated asynchronously in most systems, so it can briefly lag. That's an easy trade at 50 lookups a second and a bad one at 50,000.

![A local index inside each shard against a global index sharded by its own key](assets/partitioning-and-sharding/09-local-vs-global-index.svg)

The alternative, a **local index** inside each shard, makes writes cheap and keeps the index consistent with its rows, but a lookup still has to ask every shard because any of them might hold a match. Local indexes are for narrowing a query you've already routed to one shard, not for finding the shard.

**Aggregations across everything.** "Total payment volume today" has to touch every shard by definition. Don't try to make it fast; make it rare. Cache it with a short TTL, or precompute it with a background job that writes a summary row, or push it to an analytics system fed by change data capture. A dashboard refreshed every five minutes doesn't need a live 64-way fan-out.

**Joins.** A join between two tables sharded differently means pulling rows across the network to meet. The real fix is upstream: choose shard keys so the tables you join share a key, and the join stays local. Vitess, Citus and friends do support cross-shard joins, and they work, and they're slow enough that you should treat them as a signal you got the key wrong.

The pattern across all three is the same. When a query doesn't fit your sharding, you either reshape the data to fit it or you precompute the answer. What you don't do is hope the database is clever.

Queries are the easy half. Writes are worse.

## 12. Transactions that cross shards

On one machine, moving money between two accounts is a transaction and you don't think about it. Either both rows change or neither does, and the database guarantees it.

Shard by `account_id` and those two accounts sit on different machines, which have no idea the other exists. There is no transaction that spans them.

The textbook answer is **two-phase commit**. A coordinator asks every participating shard to *prepare*, meaning do the work, take the locks, and promise you can commit. Once all of them say yes, the coordinator tells everyone to commit. It's correct, and it has two properties that keep it out of most production systems. It's slow, because every write waits for the slowest participant across two full round trips. And it blocks: if the coordinator dies after the prepare and before the commit, every participant sits holding locks on rows it can neither commit nor release, and your shards freeze one at a time as other transactions queue behind those locks.

The practical answer has three parts, in order of preference.

**Design the transaction away.** This is the real fix and it goes back to the shard key. If both sides of your common transaction live under the same key, the transaction is local and nothing above applies. For a payments ledger, that means keeping all of one account's rows on one shard, which is what `account_id` already gives you. Most systems that "need" distributed transactions chose the wrong key.

**Use a saga when you truly can't.** A saga breaks the operation into a sequence of local transactions, each with a compensating action that undoes it. Transfer money: debit A on shard 1, credit B on shard 2, and if the credit fails, run a compensating credit back to A. You get eventual consistency instead of atomicity, and you must handle the window where the money has left A and not yet arrived at B, usually by modelling it explicitly as a pending transfer the user can see. [Distributed Transactions](../06-consistency/03-distributed-transactions.md) covers the failure modes properly.

**Accept eventual consistency where it's genuinely fine.** A denormalized follower count that's briefly wrong on one shard is not worth a distributed transaction. Decide deliberately which values need to be exactly right at all times, and you'll find the list is shorter than you assumed.

Both of these sections assumed the load spreads evenly across your shards. It won't.

## 13. Hot shards

A good shard key gives you even *data* distribution. It does not give you even *traffic*, because traffic per key is never uniform.

The canonical case is the celebrity problem. Shard a social network by `user_id` and Taylor Swift's row is on exactly one machine. Every profile view, every like, every reply on her posts hits that machine. It can be taking a thousand times the traffic of a typical shard while your dashboards, which average across shards, show nothing wrong at all.

![Write rate per shard with one celebrity account, and the same load after that key is split into sixteen buckets](assets/partitioning-and-sharding/10-hot-shard.svg)

Hashing does not help here and neither does adding shards. One key hashes to one shard at any shard count, so 18,000 writes a second to a single key stay on one machine whether you run 8 shards or 800. People reach for "more shards" instinctively and it accomplishes nothing.

Three things actually work.

**Split the key itself.** Add a suffix so one logical key becomes many physical ones: write to `user_42#0` through `user_42#15`, picking the suffix at random. Sixteen keys hash to sixteen different shards and the write load divides by sixteen. Reads now have to query all sixteen and merge, so apply this only to the handful of keys that need it and keep a list of which ones are split. Compound keys do the same job along a natural dimension, like `hash(user_id + date)`, which spreads one user across shards by day.

**Isolate the key.** Give the celebrity account its own dedicated shard, which is directory-based sharding earning its keep for a specific row. Simple to reason about and genuinely common at large companies.

**Put a cache in front of it.** A hot *read* key is the easiest version of this problem, because a cache absorbs it entirely. This does nothing for a hot write, which still has to be durable.

Managed systems automate part of this. DynamoDB splits a partition that grows past roughly 10 GB and shifts throughput toward busy partitions with adaptive capacity. MongoDB's balancer splits and migrates chunks on its own. But none of them can split a *single* key, so one key above the per-partition ceiling still throttles and the bucketing is still your job.

The thing to take away operationally: monitor per-shard metrics, never the average. Watch the ratio of the busiest shard to the median. An average across 64 shards will hide a shard at 100% CPU until it starts timing out.

## 14. Resharding without downtime

Eventually you need more shards. You picked 8 and you need 16, or you picked the wrong key and have to redo it.

If you chose consistent hashing or a fixed partition count, adding capacity is routine: the system moves roughly `1/N` of the data and keeps serving. Changing the shard key is a different animal, because every row has to be rewritten into a new layout, and that runs online in five steps.

```text
1  stand up the new shards, empty
2  dual-write every change to both the old and the new layout
3  backfill the history in the background
4  verify: compare row counts and checksums per key range
5  cut reads over, watch, then stop writing to the old layout
```

Step 4 is the one people skip under deadline pressure, and it's the only step that can catch a silent error. The old layout is the only thing in the world that can prove the new one is correct, so keep it readable and fully written until the comparison comes back clean. A cutover before verification turns a copy bug into missing payments you'll discover from a customer complaint six weeks later.

Vitess runs this as `Reshard` on top of VReplication; Citus moves shards with `citus_move_shard_placement`. Use the tooling if you have it.

One hard-won rule: **never let rebalancing trigger automatically on a failure signal.** A slow machine gets marked dead, the system starts copying its data elsewhere, the copy traffic saturates its neighbours, they get marked dead too, and you've turned one sick node into a cluster-wide outage. Let failover handle a dead machine. Keep data movement under a human's control.

## 15. Every shard still needs replicas

Worth stating plainly, because it's easy to lose sight of after thirteen sections about splitting: a shard is a *slice* of your data, not a *copy* of it. Sharding solved capacity and solved nothing about durability. Lose a shard with no replicas and you've lost that slice permanently, and since your rows are spread evenly, you've lost 1/64th of every customer's history rather than one customer's.

So each shard is its own replicated cluster, with a leader and followers, and everything in [Replication](01-replication.md) applies inside it.

![Four shards, each with one leader and two followers, spread so no machine holds two copies of one shard](assets/partitioning-and-sharding/11-shards-and-replicas.svg)

Two placement rules matter. Never put two replicas of the same shard on one machine or in one availability zone, or a single failure costs you two copies. And spread the leaders: 64 shards with three replicas is 192 processes and 64 leaders, and if those leaders cluster onto two machines, those two take every write and the sharding bought you nothing.

There's a bonus you get for free. Failures are now smaller. When a leader dies, one shard's worth of accounts pauses for the few seconds it takes to promote a follower, instead of your whole service going down.

## 16. What your database already does for you

Good news after all that: you almost certainly won't implement any of this yourself.

Modern distributed databases shard for you, and the main thing to know is that they don't do it the same way:

- **Cassandra** hashes your partition key with Murmur3 onto a token ring and uses virtual nodes, which is consistent hashing as described in section 8.
- **DynamoDB** hashes the partition key to place items, and splits partitions as they grow. It's hash-based, but it's managed internally and isn't a ring you interact with.
- **MongoDB** splits data into chunks over the shard key, either by range or over hashed values, and a background balancer moves chunks between shards to keep them even.
- **Vitess** and **Citus** put a sharding layer in front of MySQL and Postgres, handling routing, cross-shard queries and online resharding, so you keep SQL and your existing engine.

Your job is to pick the shard key, understand the query patterns it makes cheap and expensive, and know what happens when you need to grow. The implementation is bought, not built.

## 17. In an interview

Sharding comes up whenever you talk about scale, and the single most common mistake is reaching for it too early. A well-tuned single Postgres instance handles far more than most candidates assume, and proposing shards before you've shown the need reads as pattern-matching rather than engineering.

Establish the bottleneck first, with numbers:

> "500 million users at 5 KB each is 2.5 TB, which one instance handles fine. But we're projecting 50,000 writes a second at peak, and that's past what a single primary will do, so we need to shard."

Then walk through it in the order this note did:

1. **Name the shard key and justify it from the queries.** "Most reads are user-scoped: their feed, their posts, their notifications. So I'll shard by `user_id`, which gives high cardinality and even distribution, and keeps the common read on one shard."
2. **Name the distribution strategy.** "Hash-based. I'll use a fixed partition count of 256 mapped to machines through the coordinator, so adding capacity moves whole partitions and the key-to-partition map never changes."
3. **Volunteer what you've made expensive.** "The cost is that global queries like trending posts now fan out to every shard, so I'll precompute trending in a background job and cache it rather than compute it live."
4. **Say how you grow.** "At 256 partitions we can scale to 256 machines before we have to think about it again, and adding a machine moves about `1/N` of the data."
5. **Mention hot keys before they ask.** "A celebrity account will still hotspot one shard, so for the top few thousand accounts I'd split the key into buckets or isolate them."

Point five is what separates a good answer from a strong one. Most candidates describe the happy path; few volunteer the failure mode and arrive with a fix.

## 18. Quick Reference

```text
partitioning     split a table into pieces, possibly on one machine
sharding         horizontal partitioning across machines
horizontal       split by row, scales, what people mean by sharding
vertical         split by column, shrinks rows, a one-time win

shard key        high cardinality · even spread · matches your queries
  good           user_id, order_id, tenant_id
  bad            booleans (two shards), country (skewed), created_at (hot tail)

range            ordered scans cheap, hot tail on growing keys, good for tenants
hash % N         even spread, but N→N+1 moves ~N/(N+1) of keys
consistent hash  ring, key goes to first node clockwise, N→N+1 moves ~1/N
  vnodes         100-256 points per node → busiest node ~1.1-1.2x fair share
fixed count P    key→partition fixed, partition→machine moves; needs a coordinator
directory        explicit map, total flexibility, lookup on every request

scatter-gather   1 − 0.99^64 ≈ 47% of 64-way reads hit a slow shard
global index     2 single-shard reads, 2 shards written, usually eventual
cross-shard txn  avoid by key choice > saga > 2PC
hot key          split the key into buckets · isolate it · cache reads
resharding       dual-write → backfill → verify → cut over
```

## 19. Related Notes

- [Replication](01-replication.md): the copies inside each shard, and the failover you inherit.
- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md): the same data when the machines are 70 ms apart.
- [Data Modeling and Key Design](../03-data-modeling/01-data-modeling-and-key-design.md): choosing keys before any of this comes up.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): two-phase commit and sagas in full.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the layer that absorbs hot reads before you split anything.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): Kafka partitions, and ordering within one.
