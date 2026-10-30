# Partitioning and Sharding

## 1. The prompt

> "The payment service grew. It now takes 60,000 writes a second and holds 20 TB, and every follower replays all 60,000 writes. The two reads that matter are the account statement, `WHERE account_id = 42`, and the support lookup by `payment_id`. Split the data so that writes scale, and say what each of those two reads costs after the split."

[Replication](01-replication.md) gave three copies of the same data. Every copy holds all of it and replays every write, so replication scales reads and leaves the write path where it was. Partitioning splits the data into disjoint pieces, so each piece takes a share of the writes.

The same account carries through this note. Account 42 is an ordinary payer, and account 9 is a marketplace that collects payments from thousands of buyers.

| Section | What it adds | Limit that forces the next section |
|---|---|---|
| 2 | the three limits of one node | a split needs a rule for which row goes where |
| 3 | the partition key | the key alone does not say range or hash |
| 4 | range and hash assignment | the client still has to find the right partition |
| 5 | routing | a read that does not use the key has no partition |
| 6 | secondary indexes | one key can still take most of the traffic |
| 7 | hot partitions | growth changes the number of partitions |
| 8 | rebalance and resharding | some queries touch every partition anyway |
| 9 | cross-partition reads and writes | a partition is still a single copy |
| 10 | replication inside each partition | |

## 2. What one node runs out of

Three separate limits arrive at different times, and each one alone forces the split.

![The write CPU, the data volume, and the recovery time of one node against the load in section 1](assets/partitioning-and-sharding/01-three-walls.svg)

```text
write CPU     0.5 ms × 60,000/s      = 30 cores needed, 16 on the node
data          20 TB                   on one volume, and one vacuum, one backup
recovery      20 TB ÷ 1 GB/s         ≈ 5.5 h to rebuild a replica from a backup
```

The CPU wall is the one most designs hit first. The recovery wall decides how large a single partition may get. It sets how long the system runs with one copy fewer after a failure.

A fourth reason is independent of load. One node is one blast radius. A bad migration, a hot row, or a corrupt page takes down every account at once. Eight partitions make that one eighth of the accounts, if nothing else couples them.

> [!NOTE]
> Partition only after the cheaper moves are gone: an index that removes a sequential scan, a cache in front of the hot reads, a bigger instance, and old rows moved to cold storage. Partitioning adds a routing layer, cross-partition queries, and a resharding project. Reach for it when the write rate or the data volume has no other answer.

Choose a partition count that fits the recovery wall, not the current node count.

```text
20 TB ÷ 64 partitions = 312 GB each   → a replica rebuilds in about 5 minutes
60,000 writes ÷ 64    = 940 writes/s each
64 partitions ÷ 8 nodes = 8 per node
```

Sixty-four partitions on eight nodes leaves room to grow to sixteen or thirty-two nodes with no change to the partition count. Section 8 shows what that fixed count buys.

## 3. The partition key

The partition key is the column the system hashes or ranges to decide which partition owns the row. It is the single most expensive decision in the note, because it sets which queries stay cheap and which ones become a fan-out to every partition.

Pick it from the access path, not from the table definition.

| Read | Frequency | Needs |
|---|---|---|
| the account statement, `WHERE account_id = 42` | 40,000/s | all payments of one account, together |
| the support lookup, `WHERE payment_id = 'p-7fa3'` | 50/s | one row, from anywhere |
| the daily settlement by merchant | 1/day | a scan of one merchant's payments |

`account_id` wins. The statement is the hot read and it touches one partition, and the write for a payment lands in the same partition as the account it belongs to.

![How account 42 reaches a partition and then a node, with the two mappings that this note keeps separate](assets/partitioning-and-sharding/02-key-to-partition.svg)

Two mappings exist and they change at different times. Key to partition is fixed by the key and the partition count. Partition to node changes whenever a node joins, leaves, or takes over for a failed one. Section 8 moves the second one and never the first.

The row key inside the partition is a separate choice. `(account_id, created_at, payment_id)` keeps one account's payments together and in time order, so the statement is one ordered range read.

> [!CAUTION]
> `payment_id` as the partition key spreads writes perfectly and destroys the statement. The 40,000 statement reads a second would each touch 64 partitions, which multiplies the load by 64 and ties every read to the slowest partition. Optimise the key for the read you do most, then pay for the rare read in another way.

That leaves the support lookup with no partition. Two answers exist, and section 6 covers the second one.

- Put the partition in the identifier. `p-23-7fa3` carries the partition number `23`, so the lookup needs no index at all. The identifier must then be issued where the row is written.
- Keep a global index from `payment_id` to `account_id`, which is one extra read.

### Check yourself

<details><summary>1. A team picks <code>created_at</code> as the partition key so that old data can be dropped a partition at a time. What happens?</summary>Every write goes to the partition that holds the current time, so the write rate of the whole system lands on one partition and the other 63 are idle. This is the monotonic key problem in section 4. Partition by account and keep time as the row key, or add a time dimension on top of a hashed key.</details>

<details><summary>2. Why is the partition key hard to change later?</summary>It decides the physical home of every row, so a change rewrites all 20 TB into a new layout. It also changes which queries are single-partition, so application code and index design move with it. That is a migration of the kind in section 8, not a configuration change.</details>

## 4. Range and hash assignment

The key says which value decides, and the assignment rule says which partition that value lands in.

![The same eight accounts under range assignment and under hash assignment, with the query each one makes cheap](assets/partitioning-and-sharding/03-range-vs-hash.svg)

Range assignment gives each partition a contiguous interval of the key. Keys stay in order, so a scan across a range of keys reads a few adjacent partitions. HBase, Bigtable, MongoDB with ranged keys, and any Postgres table with `PARTITION BY RANGE` work this way.

Hash assignment applies a hash to the key and uses the result to pick the partition. The spread is even for any key distribution, and the order is gone. Cassandra, DynamoDB, Redis Cluster, Kafka, and Citus work this way.

| | Range | Hash |
|---|---|---|
| Ordered scan across keys | one or a few partitions | every partition |
| Even spread | only when the keys are even | yes, by construction |
| A key that grows with time | all writes on the last partition | spread |
| Split a partition that grew | split the interval in place | the partition count is fixed, so move whole partitions |

The payment service hashes `account_id`. Accounts arrive in rough time order, so a range on the account identifier would put every new account on the last partition. The statement read needs one account and not a range of accounts, so nothing is lost.

A compound choice gets both: hash the account and keep `created_at` as the row key. Cassandra states this directly, with a partition key and clustering columns.

```sql
CREATE TABLE payments (
  account_id  bigint,
  created_at  timestamp,
  payment_id  text,
  amount_cents int,
  PRIMARY KEY ((account_id), created_at, payment_id)
) WITH CLUSTERING ORDER BY (created_at DESC);
```

The double parentheses mark the partition key. Rows for account 42 live together on one partition, in time order, so the statement reads the newest twenty with one seek.

> [!IMPORTANT]
> Use the hash of the key only to choose a partition. Do not use `hash(key) % node_count` to choose a node. The node count changes, and that formula moves almost every key when it does. Section 8 explains the arithmetic.

## 5. Routing

The client holds `account_id = 42` and needs a connection to one of 64 partitions. Three designs answer that, and they differ in who holds the map.

![A client that reaches partition 23 through a routing table, through a proxy, and through a node that redirects it](assets/partitioning-and-sharding/04-routing.svg)

| Design | The map lives in | Cost |
|---|---|---|
| Client-side routing | the driver, refreshed from the cluster | every client language needs the logic |
| Proxy | one hop in front of the data nodes | one more network hop and one more thing to run |
| Redirect | the data nodes, which answer with the right address | the first request to a moved key pays two round trips |

Cassandra drivers route on the client, after they learn the token ranges from gossip. Vitess puts `vtgate` in front, and the application sees one MySQL endpoint. Redis Cluster redirects: a node that does not own the slot answers `MOVED 2116 10.0.0.7:6379`, and the client updates its map.

The map itself must come from one place that survives a node failure. A cluster that lets every node hold its own opinion of ownership accepts writes for the same key in two places. The store behind it is the one in [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md).

Redis Cluster shows the two-level mapping as plain numbers. It hashes the key into one of 16,384 slots with CRC16, and assigns slots to nodes. The slot count never changes, and slot ownership moves during a resharding.

```text
CRC16("account:42") mod 16384 = 2116   → slot 2116
slot 2116                              → node 10.0.0.7
```

A hash tag forces two keys into the same slot: `{account:42}:payments` and `{account:42}:balance` hash only `account:42`, so both land in slot 2116. That is how a multi-key command stays legal after the split, and it is the same idea as a compound partition key.

### Check yourself

<details><summary>1. A client caches the partition map and a resharding moves slot 2116. What does the client see?</summary>Its next request goes to the old node, which no longer owns the slot. With redirect routing it receives <code>MOVED</code> with the new address and retries, so one request pays an extra round trip and the map is corrected. With client-side routing it depends on the refresh, which is why those drivers also handle a per-request redirect.</details>

<details><summary>2. Why can a proxy not remove the need for a consistent map?</summary>The proxy holds the map rather than the client, so the question of who may change it is unchanged. Two proxies with different maps send writes for one key to two nodes. The map still needs one owner with a quorum behind it.</details>

## 6. Secondary indexes

The support lookup has `payment_id` and no `account_id`, so nothing in sections 3 to 5 tells it where to go. A secondary index on a partitioned table can be built two ways, and the choice decides whether the read or the write pays.

![A local index inside each partition against a global index partitioned by its own key](assets/partitioning-and-sharding/05-local-vs-global-index.svg)

A local index indexes the rows of its own partition. The write is cheap, because the row and its index entry are in the same partition and the same transaction. The read is a fan-out to all 64 partitions, because any of them could hold the entry. Cassandra calls this a secondary index, and DynamoDB calls it a local secondary index.

A global index is its own partitioned table, keyed by the indexed column. The read goes to one partition, and the write now touches two partitions: one for the row and one for the index entry. DynamoDB calls this a global secondary index and updates it asynchronously, so the index can lag behind the table by a short time.

| | Local index | Global index |
|---|---|---|
| Read by the indexed column | asks every partition | asks one partition |
| Write cost | one partition | two partitions |
| Consistency | with the row, in one transaction | eventual, unless a distributed transaction pays for it |
| Fits | a filter inside one account's payments | the support lookup by `payment_id` |

For 50 support lookups a second, a global index is the right choice and its cost is small. For 40,000 statement reads a second, the lookup must stay inside one partition, which is why `account_id` is the partition key.

> [!WARNING]
> A global index that updates asynchronously can return a row identifier that the table no longer matches, and it can miss a row that was just written. Treat it as a derived copy with lag, in the sense of [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md). Never resolve a uniqueness constraint with it.

## 7. Hot partitions

Hash assignment spreads keys evenly. It does not spread traffic evenly, because traffic per key is not even.

Account 9 is a marketplace that takes 18,000 payments a second, which is 30% of the system. Its partition takes 30% of the write load however many partitions exist, and the other 63 partitions share the rest.

![Write rate per partition with the marketplace account on partition 23, then the same load after the account is split into sixteen buckets](assets/partitioning-and-sharding/06-hot-partition.svg)

```text
before   partition 23   18,000 writes/s   the other 63 average  660 writes/s
after    16 buckets      1,125 writes/s each, spread over 16 partitions
```

Split the hot key itself. Write to `account_id#bucket`, where the bucket is a random number from 0 to 15 at write time.

```sql
-- write: one of sixteen buckets, chosen at random
INSERT INTO payments (account_bucket, created_at, payment_id, amount_cents)
VALUES ('9#07', now(), 'p-7fa3', 2500);

-- read: the statement for account 9 now reads sixteen partitions and merges
SELECT * FROM payments
WHERE account_bucket IN ('9#00','9#01', ... ,'9#15')
ORDER BY created_at DESC LIMIT 20;
```

The write is spread and the read costs sixteen partition reads plus a merge. Apply the split to the few keys that need it, and keep a list of which accounts are split, because a read must know how many buckets to ask.

Two other answers exist and both have narrower uses. A write-through cache or a counter in Redis absorbs a hot read, but not a hot write that must be durable. A per-key write buffer that batches many payments into one write reduces the rate, at the cost of a delay and a batch that can be lost.

Managed systems do part of this automatically. DynamoDB splits a partition that exceeds about 10 GB, and it moves throughput toward a hot partition with adaptive capacity. Neither mechanism splits a single partition key. One key above the per-partition ceiling, roughly 3,000 read units or 1,000 write units, still throttles, and the application has to bucket it.

> [!IMPORTANT]
> Measure traffic per partition, not traffic per node and not an average. A node that serves eight partitions hides one hot partition inside an average that looks healthy. The alert that catches this is the ratio of the busiest partition to the median partition.

### Check yourself

<details><summary>1. The marketplace account is split into sixteen buckets. What did the statement read cost before, and what does it cost now?</summary>Before: one partition read with an ordered range scan, about 2 ms. Now: sixteen reads in parallel, each returning its newest twenty rows, and a merge of 320 rows to find the top twenty. Latency is set by the slowest of the sixteen, which is the tail effect in section 9. Only the split accounts pay it.</details>

<details><summary>2. A team raises the partition count from 64 to 256 to fix the hot partition. Does it work?</summary>No. The marketplace is one key, so it hashes to exactly one partition at any partition count, and that partition still takes 18,000 writes a second. More partitions help with an uneven spread of many keys, not with one key that is hot. The fix has to split the key.</details>

## 8. Rebalance and resharding

Eight nodes now serve 60,000 writes a second. Volume grows, and the cluster needs a ninth node. The question is how many keys move.

![Key movement when the node count changes under hash modulo, under consistent hashing, and under a fixed partition count](assets/partitioning-and-sharding/07-rebalance.svg)

`hash(key) % 8` to `hash(key) % 9` moves about 89% of all keys, because the remainder changes for almost every key. The cluster copies most of 20 TB while it still serves traffic. Growth to sixteen nodes moves only half, which hides the problem until the first addition of a single node.

Two designs avoid that.

Consistent hashing places nodes and keys on one ring, and a key belongs to the next node clockwise. Add a node and only the keys between it and its predecessor move, which is about `1/N` of the data. Each physical node takes many positions on the ring, called virtual nodes, so the load stays even and a departure spreads over all the others. Cassandra sets this with `num_tokens`, which has defaulted to 16 since Cassandra 4.0 and was 256 before that.

A fixed partition count decides the partitions once and moves whole partitions between nodes. Sixty-four partitions over eight nodes is eight each; over sixteen nodes it is four each. The key to partition mapping never changes, and only the partition to node mapping does. Kafka, Elasticsearch, Riak, and Citus work this way.

| | Consistent hashing | Fixed partition count |
|---|---|---|
| Data moved when a node joins | about `1/N` | whole partitions, about `1/N` |
| Partition count | implied by the tokens | chosen once, at creation |
| Split a partition that grew | add tokens | needs a resharding, as below |
| Operational shape | a ring to reason about | a count to plan |

Pick a partition count that covers several years of growth. Too few and a single partition grows past the recovery wall in section 2. Too many and every scatter-gather read in section 9 pays for each one.

### The resharding itself

A partition count that was set too low needs a true resharding, and so does a change of the partition key. It runs online, in five steps.

```text
1  create the new partitions and their replicas
2  double-write every change to the old and the new layout
3  backfill the history in the background
4  verify, by comparison of row counts and checksums per key range
5  cut reads over, watch, then stop the old writes
```

Vitess runs this as `Reshard` with VReplication, and Citus moves shards with `citus_move_shard_placement`. The dangerous step is 4. A cutover before verification turns a silent copy error into missed payments, and the old layout is the only thing that can prove the new one. Keep the old layout readable until the comparison is clean.

> [!CAUTION]
> Never rebalance automatically on a failure signal alone. A node that is slow gets removed, its partitions move, the copy traffic slows its neighbours, and they get removed too. Automatic rebalance plus automatic failure detection is the standard shape of a cascade. Let failover handle a dead node, as in section 6 of [Replication](01-replication.md), and keep the data move under an operator's control.

## 9. Cross-partition reads and writes

Most reads name the key and touch one partition. The rest fan out, and that changes their latency distribution rather than their average.

![A single-partition read against a read that asks all 64 partitions and waits for the slowest](assets/partitioning-and-sharding/08-scatter-gather.svg)

A scatter-gather read waits for the slowest answer, so the slow tail of each partition becomes the typical case for the whole query.

```text
one partition        p50 2 ms      p99 20 ms
64 partitions, each with a 1% chance of a 20 ms answer:
P(at least one slow) = 1 − 0.99^64 ≈ 47%
```

Nearly half of these reads land on at least one slow partition. The fix is not a faster partition. Remove the fan-out: make the query name the partition key, add a global index as in section 6, or keep a separate derived table that answers it in one partition.

A write that spans partitions is the harder case. A transfer from account 42 to account 9 touches two partitions, and no single-node transaction covers it.

| Approach | What it gives |
|---|---|
| Keep related rows in one partition | a local transaction, and a partition key that groups them |
| Two-phase commit | atomicity across partitions, with a coordinator and blocked locks |
| An outbox and an idempotent consumer | eventual consistency, with no distributed lock |
| A saga with compensations | a long business action, with explicit reversal steps |

[Distributed Transactions](../06-consistency/03-distributed-transactions.md) covers the last three. The design move is the first one: choose a partition key that puts the rows a transaction touches in the same partition, so the common case needs no protocol at all.

## 10. Replication inside each partition

A partition is a slice of the data and not a copy of it. The three limits in section 2 are now solved, and the durability from [Replication](01-replication.md) is not. Each partition needs its own replica group.

![Four partitions, each with one leader and two followers, spread over four nodes so no node holds two copies of one partition](assets/partitioning-and-sharding/09-partitions-and-replicas.svg)

Two rules govern the placement.

- No two replicas of one partition on one node, and in a cloud, not in one availability zone. A single failure must cost at most one copy of any partition.
- Leaders spread across nodes. Sixty-four partitions with three replicas is 192 replicas and 64 leaders. If the leaders cluster on two nodes, those nodes take every write and the split achieved nothing.

Everything from the replication note now applies per partition: the synchronous commit setting, the failover with a fencing token, and the lag. Failover is also smaller. One partition's leader fails, and 1/64 of the accounts pause for the detection interval rather than all of them.

```text
64 partitions × 3 replicas = 192 replicas
8 nodes                    → 24 replicas per node, of which 8 are leaders
one node fails             → 8 partitions elect a new leader, 1/8 of writes pause
```

A replica that is a follower for one partition and a leader for another is normal, and it is how a cluster uses every node for writes.

## 11. Logical and physical

| Logical | Physical |
|---|---|
| A partition | a key range or a hash range, with its own files and its own replica group |
| The partition key | the column that the hash or the range is applied to |
| A shard | a partition plus its replicas, often as one database instance |
| Key to partition | a fixed function of the key and the partition count |
| Partition to node | a map held by a quorum store, which changes on every move |
| A Redis Cluster slot | one of 16,384 numbers, owned by one node at a time |
| A virtual node | one of many token positions that one physical node owns |
| A global index entry | a row in another partitioned table, keyed by the indexed column |
| A salted hot key | sixteen partition keys that the read path has to merge |
| A resharding | double-write, backfill, verify, cut over |

## 12. Incidents

### One node is at 90% CPU while the others are at 20%

Signal: write latency rises on a subset of accounts, and the node's CPU is flat at the top.

<details><summary>Cause and fix</summary>One hot partition, almost always one hot key, as in section 7. Check the write rate per partition rather than per node, because an average over eight partitions hides it. Split that key into buckets and keep a list of the split keys for the read path.</details>

### Reads got slower after the partition count went up

Signal: p99 of one query class rose with the partition count, while p50 did not move.

<details><summary>Cause and fix</summary>That query is a scatter-gather, so it waits for the slowest of N partitions, and N went up. Section 9 gives the arithmetic. Make the query name the partition key, or serve it from a global index or a derived table.</details>

### A resharding finished and some payments are missing

Signal: row counts per key range differ between the old and the new layout, and support finds a payment the new layout cannot return.

<details><summary>Cause and fix</summary>Step 4 of section 8 did not run or did not cover the ranges that drifted. The usual cause is a double-write that did not cover every path, such as a batch job that writes directly. Keep the old layout readable, compare per key range, and cut over only on a clean comparison.</details>

### The cluster rebalances during an incident and gets worse

Signal: a slow node is marked down, data copies start, and the nodes beside it slow down and are marked down too.

<details><summary>Cause and fix</summary>Automatic rebalance on a failure signal, which section 8 warns about. The copy traffic competes with production traffic and widens the failure. Disable automatic data movement, let failover promote a replica, and move data under an operator's control.</details>

### A key stops working after the cluster grows

Signal: a lookup returns no row, and the row is present on another node.

<details><summary>Cause and fix</summary>Something used <code>hash(key) % node_count</code> to place data, so the node count change moved the key's home, as section 8 shows. The usual place is a cache or a queue beside the database rather than the database itself. Move it to consistent hashing or to a fixed partition count.</details>

### A multi-key command fails after the split

Signal: `CROSSSLOT Keys in request don't hash to the same slot` from Redis Cluster.

<details><summary>Cause and fix</summary>The two keys landed in different slots, so no single node can run the command. Section 5 gives the answer: a hash tag, so <code>{account:42}:balance</code> and <code>{account:42}:payments</code> share a slot. The general form is a partition key that groups the rows one operation touches.</details>

## 13. What this does not solve

- Partitioning does not make a copy. Each partition is one copy of its own data until section 10 replicates it.
- It does not spread one hot key. Only an explicit split of that key does.
- It does not keep a transaction atomic across two partitions. A protocol does, at a cost.
- It does not keep ordered scans cheap under hash assignment. The scan becomes a fan-out.
- It does not remove the partition key decision. The key is fixed in practice once 20 TB sit in it.
- A global index does not give a uniqueness constraint across partitions. Allocate unique values from one owner.

| Situation | Choice |
|---|---|
| A read without the partition key | fail open: fan out, and cap the concurrency |
| One partition unavailable in a scatter-gather | fail closed: a partial answer is a wrong answer for a statement |
| A write to a partition whose leader is in election | fail closed: reject it, and let the client retry |
| A key over the per-partition throughput limit | fail closed: throttle it, which DynamoDB does |
| A resharding verification that does not match | fail closed: do not cut over |

## 14. Interview Use

Bring this up when the write rate or the data volume exceeds one node, when a single table dominates, or when a prompt says "hundreds of millions of users". The partition key belongs in the first five minutes of the data section, because everything else follows from it.

| Question | Good answer | What staff adds |
|---|---|---|
| How do you shard this? | by the key the hottest read uses | states the second read it makes expensive, and what pays for it |
| Range or hash? | hash for spread, range for scans | names the monotonic key trap, and the compound key that gets both |
| How does a client find a shard? | a routing layer holds the map | names the two mappings, and who owns the second one |
| What about a celebrity user? | split that key into buckets | gives the read cost of the split, and only for listed keys |
| How do you add nodes? | consistent hashing or fixed partitions | gives the key movement under modulo, and why rebalance stays manual |
| Secondary indexes? | local or global | picks per query by read rate, and calls the global index a derived copy |
| Cross-shard transactions? | avoid them by key choice | names two-phase commit and the outbox, with their costs |
| How many shards? | enough for the write rate | sizes from the recovery time per partition, not from the node count |

Mistakes that cost points:

- A partition key chosen from the primary key of the table rather than from the reads
- "Consistent hashing" as an answer with no statement of what it fixes
- More partitions offered as a fix for a hot key
- A shard count equal to the node count, so every node addition is a resharding
- No mention of replication inside each partition

## 15. Quick Reference

```text
§2  when        write CPU · data volume · recovery time per partition · blast radius
§3  key         from the hottest read ; row key orders inside the partition
§4  rule        hash spreads and loses order · range scans and goes hot on a growing key
§5  routing     key → partition (fixed) · partition → node (moves) ; one owner for the map
§6  index       local = cheap write, fan-out read · global = one-partition read, two-partition write
§7  hot key     split into buckets ; measure per partition, not per node
§8  growth      % N moves ~half ; ring or fixed count moves ~1/N ; reshard = write, backfill, verify, cut
§9  fan-out     1 − 0.99^64 ≈ 47% of 64-way reads hit a slow partition
§10 copies      no two replicas of one partition on one node ; spread the leaders
```

| System | Unit | Assignment | Growth |
|---|---|---|---|
| Cassandra | token range | hash, `num_tokens` 16 since 4.0 | tokens on a ring |
| Redis Cluster | 1 of 16,384 slots | CRC16 of the key, hash tags to group | slots move, `MOVED` and `ASK` |
| Kafka | partition | `murmur2` of the key, modulo the count | the count may only grow, and keys then move |
| DynamoDB | partition | hash of the partition key | automatic, about 10 GB per partition |
| Elasticsearch | shard | hash of the routing value | fixed at index creation |
| Vitess | keyspace shard | a vindex | `Reshard` with VReplication |
| Citus | shard table | hash of the distribution column | `citus_move_shard_placement` |

| Term | Means |
|---|---|
| Partition key | the column that decides which partition owns the row |
| Row key | the order of rows inside a partition |
| Virtual node | one of many ring positions that one physical node owns |
| Scatter-gather | a read sent to every partition, merged by the caller |
| Salting | extra bits added to a hot key so it spans several partitions |
| Hash tag | the part of a Redis key, inside braces, that the hash uses |

## 16. Related Notes

- [Replication](01-replication.md): the copies inside each partition, and the failover that section 10 inherits.
- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md): the same split when the partitions sit in different regions.
- [Data Modeling and Key Design](../03-data-modeling/01-data-modeling-and-key-design.md): how the key and the row key are chosen before any split.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): the protocols for the cross-partition write in section 9.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): the store that owns the partition map.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): Kafka partitions, and ordering inside one of them.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the layer that absorbs a hot read before a split is needed.
