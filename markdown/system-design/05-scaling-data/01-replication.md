# Replication

## 1. The prompt

> "One Postgres node holds the `payments` table of a payment service. It takes 4,000 writes a second, serves 40,000 reads a second, and holds 1.2 TB. Two product rules apply: a payment that returned `201 Created` must never disappear, and the payer must see the new balance on the next read. What does a second copy of the data buy, when does the client hear `201`, and what does that next read see?"

One transaction carries the whole note. Account 42 pays 25.00, so the balance moves from 100000 cents to 97500 cents.

```sql
BEGIN;
INSERT INTO payments (id, account_id, amount_cents) VALUES ('p-7fa3', 42, 2500);
UPDATE accounts SET balance_cents = balance_cents - 2500 WHERE id = 42;
COMMIT;
```

The node answers the current write rate. It still fails three separate requirements.

| Requirement | One node |
|---|---|
| Durability | the node and its disk fail together, so the data has one failure domain |
| Read capacity | every read competes with every write for the same cores |
| Availability | a minor version upgrade is a write outage |

Replication keeps the same data on more than one node. Each section adds one mechanism and ends at the limit that forces the next one.

| Section | What it adds | Limit that forces the next section |
|---|---|---|
| 2 | a second copy, and the unit that the leader ships | nothing yet says when the copy arrives |
| 3 | one asynchronous follower | a confirmed write can disappear at failover |
| 4 | reads from the follower | the payer reads a balance older than their own payment |
| 5 | the commit waits for a follower | one slow follower stalls every commit |
| 6 | automatic failover and fencing | one leader is still a single point of coordination |
| 7 | quorum writes with no leader | concurrent writes have no order between them |
| 8 | two leaders that both accept writes | conflicts need an explicit resolution rule |
| 9 | logical copies for other systems | the copy is a derived system with its own failures |

## 2. One copy, and the unit the leader ships

A read on the single node costs about 0.3 ms of CPU, because it is an index lookup that the buffer cache answers. A write transaction costs about 0.5 ms.

```text
reads   0.3 ms × 40,000/s = 12 cores
writes  0.5 ms ×  4,000/s =  2 cores
                            ────────
                            14 of the 16 cores on the node
```

Reads use six times the CPU that writes use. A second copy that serves reads therefore buys more capacity than a bigger node does, and it also removes the single failure domain.

A copy needs a source of truth for the order of changes. Postgres already has one: every change goes into the write-ahead log (WAL) before it reaches a data page. The WAL is an ordered byte stream, and a position in it is a log sequence number (LSN). The pay transaction above occupies one range of that stream.

Four units are in common use, and the choice sets what the copy can do.

| Unit | What travels | Cost of the choice |
|---|---|---|
| SQL statement | the text of the statement | `now()` and `random()` give a different result on each node |
| Write-ahead log | byte-level page changes | the copy must run the same major version and page layout |
| Logical row change | the row before and after, per table | more CPU to decode, and no copy of index files |
| Command stream | the client command, as Redis replicas receive it | the copy must apply commands in the same order |

Physical replication of the WAL is the default for a database such as Postgres, because the receiver applies bytes that the sender already proved valid. Logical replication costs more CPU, and section 9 shows what that extra cost buys.

> [!IMPORTANT]
> A replica that applies the WAL is a copy of the storage, not a copy of the queries. It therefore reproduces corruption that the leader wrote, and it reproduces `DELETE FROM payments` in about the time the leader took. Replication protects against lost hardware. It does not protect against a bad command or a bad deployment. Only a backup with point-in-time recovery does, and section 3 of [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) covers it.

## 3. One asynchronous follower

The leader keeps a sender process per follower. The sender reads the WAL and writes it to a receiver on the follower. The receiver writes the bytes to its own WAL, flushes them, and a separate process replays them into data pages.

![The path of one WAL record from the leader's commit to a visible row on the follower, with the four positions that Postgres reports](assets/replication/01-wal-path.svg)

Four positions on that path have names, because each one answers a different question.

| Position | Means | Survives |
|---|---|---|
| `sent_lsn` | the leader's sender wrote the bytes to the socket | nothing; the bytes may still be in flight |
| `write_lsn` | the follower gave the bytes to its operating system | a crash of the follower's Postgres process |
| `flush_lsn` | the follower flushed the bytes to its disk | a crash of the follower's host |
| `replay_lsn` | the follower applied the bytes, so a reader there sees the row | a crash of the follower's host |

`pg_stat_replication` on the leader reports all four, plus `write_lag`, `flush_lag` and `replay_lag` as time intervals. The time form is the useful one for an alert. Seconds of lag translate into lost writes and stale reads, and a byte count does not.

Asynchronous means the leader does not wait for any of those four positions. It flushes its own WAL, commits, and returns `201 Created`. The pay transaction reaches account 42 on the follower a short time later.

```text
healthy, same availability zone        1 to 5 ms of replay lag
during a 4 GB bulk load               30 to 60 s, because replay is one process
```

Replay is the ceiling that surprises people. One Postgres process applies the WAL on a follower, so a follower cannot use eight cores to catch up with a leader that used eight cores to write. At 4,000 transactions a second and 0.2 ms of replay work each, replay needs 0.8 of one core and keeps up. At 40,000 writes a second it cannot. MySQL applies the relay log with several worker threads and raises that ceiling, at the cost of extra rules to keep the apply order safe.

> [!WARNING]
> A follower that falls behind needs WAL that the leader has not yet recycled. A replication slot gives that guarantee by design, so the leader keeps the WAL until the follower consumes it. A follower that stays down therefore fills the leader's disk and stops the leader. Cap the slot with `max_slot_wal_keep_size` and alert on slot size, or accept that one dead follower takes the primary with it.

### The window that async replication leaves open

![Six commits on the leader, the follower's replay position behind them, and the commits that no other node holds when the leader dies](assets/replication/02-lag-window.svg)

The leader confirmed the pay transaction at `0x1A/40` and died with the follower at `0x1A/18`. Two commits sit between those positions, so they exist on exactly one node, and that node is gone. A promotion of the follower loses both, and the payer already holds a `201 Created` for `p-7fa3`.

The size of the window is `flush_lag` at the moment of failure, which is 20 ms in the figure. Nothing bounds that number. A follower that pauses for 40 s during a bulk load holds a 40 s window at that moment. The exposure therefore follows the worst lag, not the average one.

That breaks the first product rule from section 1. Section 5 closes the window, and the next section shows why the second rule needs an answer first.

### Check yourself

<details><summary>1. A dashboard shows <code>replay_lag</code> of 12 s and <code>flush_lag</code> of 20 ms. Which number bounds the data loss at failover, and which bounds the stale read?</summary>Data loss is bounded by <code>flush_lag</code>, so 20 ms of commits exist on one node only. The stale read is bounded by <code>replay_lag</code>, so a reader on the follower sees the world as it was 12 s ago. The gap between the two numbers means the follower has the bytes on disk but has not applied them. A long query on the follower is the usual cause.</details>

<details><summary>2. Why does a second follower not raise the write rate the cluster accepts?</summary>Every follower replays every write, so each one carries the full 4,000 transactions a second. Followers divide the read load and never divide the write load. Only partitions do that, which is the subject of the <a href="02-partitioning-and-sharding.md">Partitioning and Sharding</a> note.</details>

## 4. Reads from the follower

Point read traffic at the follower and the leader keeps 2 cores of write work plus its own share of reads. Three followers serve 40,000 reads a second with room to grow, and the leader no longer competes with them.

The payer now breaks. Their browser writes through the leader and reads through the follower, and the read arrives before the replay does.

![The payer writes through the leader and reads through a follower 8 ms later, so the balance reads as the value before the payment](assets/replication/03-read-your-writes.svg)

The client holds a `201 Created` for payment `p-7fa3` and reads `balance_cents = 100000`. Nothing is corrupt. The follower is a correct copy of an earlier moment.

Four separate guarantees fail in this setup, and each one needs its own fix.

| Guarantee | What the client sees without it | Fix |
|---|---|---|
| Read your writes | the balance before their own payment | route the client to the leader, or wait for an LSN |
| Monotonic reads | 97500, then 100000 again on the next read | pin the client to one follower |
| Consistent prefix | the payment row before the account row that pays for it | one ordered log, so one partition or one leader |
| Bounded staleness | an unknown age, with no limit | eject a follower from the pool above a lag threshold |

A single-node design gives all four for free. That is the real cost of the second copy, and it is why the second product rule in section 1 needs an explicit mechanism.

### Three ways to keep read-your-writes

The first way sends the read to the leader. Simple, correct, and it gives back the read capacity that the follower was supposed to add. Apply it to the account balance alone, and leave the payment history on followers.

The second way passes the write position with the client. The leader returns the LSN that the commit reached, the client sends it with the next read, and the follower waits for its own replay to pass that position.

```sql
-- on the leader, in the same transaction as the pay
SELECT pg_current_wal_lsn();          -- 0x1A/40, returned to the client

-- on the follower, before the read, outside any transaction block
CALL pg_wal_replay_wait('1A/40', 50); -- Postgres 18 and later, 50 ms timeout
SELECT pg_last_wal_replay_lsn();      -- any version: compare, then retry or read the leader
```

This keeps the read on the follower and moves the wait to the one request that needs it. The token travels in a cookie, a header, or a session row. `pg_wal_replay_wait` is a procedure and it must run outside a transaction block, because an open snapshot would block the replay it waits for. The cost is a client that must carry the position, and a policy for the case where the wait expires.

The third way pins a session to one node for a short period. It gives monotonic reads cheaply and gives read-your-writes only while the pin holds. A deployment that moves the session breaks it silently, so treat it as a cheap improvement rather than a guarantee.

### Two failure modes the follower adds

A long read on the follower blocks replay, because replay wants to remove a row version that the read still needs. Postgres waits for `max_standby_streaming_delay`, 30 s by default, and then cancels the query with `ERROR: canceling statement due to conflict with recovery`. Raise the delay and reads win at the cost of lag. Lower it and lag wins at the cost of cancelled reports.

`hot_standby_feedback = on` solves the same conflict from the other end. The follower tells the leader which row versions its readers still need, and the leader's vacuum leaves them alone. The cost moves to the leader as table bloat, and one forgotten analytics query on a follower can bloat the leader's tables for hours.

> [!CAUTION]
> Do not route a read to a follower when the next write depends on its result. A balance check that passes on a stale follower and then authorizes a payment is an overdraft that the database never saw. Read the row that a write depends on through the leader, or take the lock the [Concurrency Control](../06-consistency/02-concurrency-control.md) note describes.

### Check yourself

<details><summary>1. A team adds a 50 ms sleep after each write so the follower has time to replay. What is wrong with it?</summary>It is a guess at a value that nothing bounds. Replay lag is 2 ms when healthy and 40 s during a bulk load, so the sleep is useless exactly when it matters. It also adds 50 ms to every write that did not need it. The LSN wait above costs nothing when lag is low and still works when lag is high.</details>

<details><summary>2. A report runs for 10 minutes on a follower with <code>max_standby_streaming_delay = 30s</code> and <code>hot_standby_feedback = off</code>. What breaks?</summary>The report gets cancelled when replay needs a row version that the report holds. Nothing breaks on the leader. Turn on <code>hot_standby_feedback</code> and the report survives, but the leader keeps those row versions and its tables bloat. A dedicated follower with a long delay and no production reads is the usual answer.</details>

## 5. The commit waits for a follower

Section 3 left a window of lost commits that nothing bounds. Close it by moving the ACK later: the leader holds the commit until a follower confirms a chosen position.

![The same path as section 3, with the position each synchronous_commit level waits for before the client hears 201](assets/replication/04-sync-levels.svg)

| `synchronous_commit` | The commit waits for | Loss if the leader's host dies now |
|---|---|---|
| `off` | nothing, not even its own flush | up to 3 × `wal_writer_delay`, so 600 ms by default |
| `local` | its own WAL flush | every commit the follower has not received |
| `remote_write` | the follower's operating system | commits lost only if both hosts die |
| `on` (the default) | the follower's disk flush | none, as long as one copy survives |
| `remote_apply` | the follower's replay | none, and a read on that follower sees the commit |

`on` is the default and it closes the section 3 window. The cost is one network round trip plus one remote flush on every commit.

```text
same availability zone     0.5 to 1 ms added per commit
across zones               1 to 2 ms added per commit
across regions           > 60 ms added per commit, so not this
```

The payment service commits 4,000 times a second, and each commit now holds its connection about 1 ms longer.

```text
before   4,000/s × 0.5 ms = 2 commits in flight
after    4,000/s × 1.5 ms = 6 commits in flight
```

Six concurrent commits is still small. The ratio is the part to carry forward: the connections the write path needs rise with the commit time, and section 6 of [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) applies the same ratio to a 70 ms round trip.

> [!IMPORTANT]
> Synchronous commit changes durability, and it does not change what a reader sees. `on` guarantees that the bytes are on the follower's disk. A read on that follower can still miss the row, because replay has not applied it. Only `remote_apply` ties the two together, and it pays the replay time on every commit.

### One slow follower stalls every commit

A single synchronous follower turns the cluster into a chain. The follower's disk stall becomes the leader's commit stall, and write availability drops below what one node had.

Name more than one candidate and require a quorum of them.

```ini
# any one of the three must flush, so one slow follower does not matter
synchronous_standby_names = 'ANY 1 (follower_a, follower_b, follower_c)'
synchronous_commit = on
```

`ANY 1 (a, b, c)` waits for the fastest of the three. `FIRST 1 (a, b, c)` waits for `a` while `a` is connected, and moves to `b` only when `a` disconnects. That names a predictable copy, and a slow `a` still stalls every commit. The quorum form is the usual production choice, because it tolerates one slow node without an operator.

Other systems express the same trade with their own names.

| System | Durable write |
|---|---|
| Postgres | `synchronous_commit = on` with `ANY 1 (…)` over three followers |
| MySQL | semi-synchronous replication, wait point `AFTER_SYNC`, which acknowledges after a relay-log write and before an apply |
| Kafka | `acks=all` with `min.insync.replicas=2` and replication factor 3 |
| MongoDB | `w: "majority"`, the implicit default since MongoDB 5.0 |
| Cassandra | `QUORUM`, or `LOCAL_QUORUM` inside one datacenter |
| Redis | asynchronous by default; `WAIT 1 100` asks after the fact and does not make the commit durable |

Kafka states the trade most plainly. With replication factor 3 and `min.insync.replicas=2`, a producer that sets `acks=all` needs two copies. Lose two brokers and the partition rejects writes rather than accept a write it cannot keep. `unclean.leader.election.enable` is `false` by default, so Kafka prefers an unavailable partition over a leader that lacks committed records.

> [!WARNING]
> `synchronous_commit = on` with an empty `synchronous_standby_names` waits for nothing remote. The remote levels silently degrade to local behaviour. A cluster that lost the setting during a failover looks configured and is asynchronous. Alert on `sync_state` in `pg_stat_replication`, not on the config file.

### What the three choices cost each other

```text
durability     every extra copy in the ACK path adds latency
latency        every removed copy widens the loss window
availability   every required copy is one more node that can block a commit
```

A quorum of three followers with `ANY 1` buys durability and availability at a cost of about 1 ms. That is the usual answer for a payment service, and section 6 of [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) shows why the same answer across regions is not.

### Check yourself

<details><summary>1. With <code>synchronous_commit = on</code> and one synchronous follower, the follower's disk slows to 50 ms per flush. What does the client see?</summary>Commit latency on the leader becomes about 50 ms, so write throughput collapses although the leader is healthy. The leader is not in trouble and its own disk is idle. <code>ANY 1</code> over three followers removes this, because the fastest follower answers. Watch commit latency against the follower's flush time to find it.</details>

<details><summary>2. A team sets <code>remote_apply</code> to fix the stale read in section 4. What does that cost, and what does it still not give?</summary>Every commit waits for one follower to replay, so write latency now includes replay time, which rises under load exactly when writes are busiest. It also guarantees nothing about the other two followers, so a read routed to either of them can still be stale. The per-request LSN wait from section 4 costs less and covers every follower.</details>

## 6. Automatic failover and fencing

The copies are durable and they serve reads. The leader is still one node, and a node fails. Failover is the move of the leader role to a follower, and it has four steps.

```text
1  detect     health checks fail for N intervals
2  elect      the external manager picks the follower with the highest flush_lsn
3  promote    that follower ends recovery and starts a new timeline
4  reroute    clients send writes to the new address
```

A manager outside the database runs those steps, because a node cannot decide on its own that it is the one that failed. Patroni with etcd is the common Postgres answer, Orchestrator or Group Replication for MySQL, and a controller quorum for Kafka. The store that holds the decision must itself tolerate failure, which is the subject of [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md).

```text
detect   10 s   three failed 3 s health checks
elect     2 s
promote   5 s   end recovery, open for writes
reroute   5 s   proxy or DNS points at the new leader
         ────
         22 s   of write downtime, with no lost commits
```

Detection sets the floor and nothing else does. Shorten it and a 2 s network blip promotes a healthy cluster for no reason. Lengthen it and every real failure costs that much write downtime. Ten to thirty seconds is the usual compromise, and a staff answer states the number and the reason.

### The old leader comes back

![A promoted follower takes writes while the old leader returns with commits that no other node holds, and the fencing check that stops it](assets/replication/05-failover-fencing.svg)

The old leader lost the network, not its disk. It still believes it is the leader, and it still holds the 20 ms of commits that nothing replicated. A client that caches its address still sends writes to it. Both nodes now accept writes for account 42, which is split brain.

Three mechanisms stop it, and a production cluster needs all three.

| Mechanism | What it does |
|---|---|
| A single source of truth for the role | one lease in etcd, held by one node, with a term number |
| Fencing at the data path | the proxy rejects a write that carries an old term, so a late write cannot land |
| Self-demotion | a node that cannot renew its lease stops accepting writes before the lease expires |

Self-demotion is the step teams forget. Patroni demotes a primary that loses its etcd lease, and a node that is only slow still has to lose. The timing rule is that the old leader must stop writes before the new leader starts them, so the demotion deadline must be shorter than the promotion delay.

The 20 ms of unreplicated commits cannot be merged back. The old leader has a diverged history from the promotion point, so Postgres rejects it as a follower on the new timeline. `pg_rewind` rolls it back to the divergence point and discards those commits. Section 5 is the reason that choice is acceptable: with `synchronous_commit = on`, no client ever heard `201` for a discarded commit.

> [!CAUTION]
> Failover that cannot lose data needs synchronous replication under it. Automatic failover on an asynchronous cluster converts every leader failure into silent data loss, and the loss equals the lag at that moment. Choose deliberately, and write the choice down: lose writes, or lose write availability.

### Check yourself

<details><summary>1. Health checks fail for 10 s because of a network blip, the manager promotes a follower, and the old leader returns 3 s later. With fencing and <code>synchronous_commit = on</code>, what did the cluster lose?</summary>Write availability for the length of the failover, about 22 s, and no committed data. Writes in flight at the cut fail and the clients retry them. The old leader demotes itself and <code>pg_rewind</code> discards anything it held alone, which no client was told about. The cost of a false promotion is downtime, which is why detection is not set to 2 s.</details>

<details><summary>2. Why does the manager pick the follower with the highest <code>flush_lsn</code> rather than the highest <code>replay_lsn</code>?</summary><code>flush_lsn</code> is the most WAL any follower holds on disk, so that node loses the fewest commits. Replay is only how far it has applied, and it catches up on its own after promotion. A node with a high <code>replay_lsn</code> and a low <code>flush_lsn</code> is simply behind.</details>

## 7. Quorum writes with no leader

Every section so far routes all writes through one node. That node is a bottleneck for writes, and its failover is a write outage of about 22 s. A leaderless design removes both: any replica takes a write, and the client decides how many copies make the write count.

Three numbers set the behaviour. `N` is the number of replicas for a key, `W` is the copies that must confirm a write, and `R` is the copies that must answer a read.

![Two quorum settings over three replicas, with the overlap that guarantees a fresh read and the gap that does not](assets/replication/06-quorum.svg)

With `R + W > N` the read set and the write set share at least one replica, so a read sees the newest confirmed write. `N=3, W=2, R=2` is the standard choice: it tolerates one dead replica for both reads and writes.

| Setting | Property |
|---|---|
| `W=3, R=1` | cheap fast reads, and writes fail when any replica is down |
| `W=2, R=2` | one replica may be down, for reads and for writes |
| `W=1, R=1` | lowest latency, and a read can miss the newest write |
| `W=2, R=1` with `N=3` | `R + W = N`, so no overlap is guaranteed and reads go stale |

Three repair mechanisms keep the copies together, because a quorum write leaves one replica without the value.

- Hinted handoff: a coordinator that cannot reach replica C stores the write for C and delivers it when C returns. Cassandra keeps hints for three hours by default and drops them after that.
- Read repair: a read that collects different values for account 42 returns the newest and writes it back to the stale replica. Frequently read keys therefore converge quickly and cold keys do not.
- Anti-entropy: a background comparison of key ranges with Merkle trees finds the differences that reads never touched. Cassandra's `nodetool repair` runs it, and a cluster that never runs it accumulates divergence.

> [!WARNING]
> `R + W > N` is not a consistency guarantee. A sloppy quorum counts a hinted write on the wrong replica toward `W`, so the overlap argument no longer holds. Concurrent writes, a read that interleaves with an incomplete write, and a coordinator failure between replicas all break it too. Quorums give high durability and availability, not linearizability.

### Writes with no order between them

A partition separates replica A from replica C. One client pays 25.00 against A and another pays 40.00 against C, and no replica saw both writes. There is no later write here, only two writes that are concurrent.

![Two concurrent writes to account 42, the value that last-write-wins discards, and the version vector that keeps both](assets/replication/07-concurrent-writes.svg)

Last-write-wins keeps the write with the higher timestamp and discards the other one in silence. It needs clocks that agree. Replica C has a clock 200 ms behind, so its write carries the lower timestamp although it happened later, and the 40.00 payment disappears. Nothing reports an error, because the rule worked as written.

A version vector instead records what each replica had seen, so the database can tell "newer than" from "concurrent with". Concurrent values survive as siblings and the application resolves them. Riak returns siblings, and a shopping cart merges them by union. A balance cannot be merged that way, which is the real reason a payment ledger stores immutable payment rows and derives the balance from them.

| Resolution | Use it for | Cost |
|---|---|---|
| Last-write-wins | immutable rows, or a value where loss is acceptable | silent loss under clock skew |
| Version vector plus merge | carts, sets, counters, presence | the application must handle siblings |
| Immutable events plus a derived total | ledgers, balances, audit trails | the read path must sum or snapshot |
| One leader per key | anything that needs a single order | the section 6 failover cost |

[CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md) covers merge rules that always converge.

### Check yourself

<details><summary>1. A team runs <code>N=3, W=2, R=1</code> for speed and asks why reads go stale.</summary><code>R + W = 3</code>, which does not exceed <code>N</code>, so the single replica a read touches need not be one of the two the write reached. The read is stale until read repair or anti-entropy copies the value. Either move to <code>R=2</code>, or accept staleness and state the bound.</details>

<details><summary>2. Cassandra runs with <code>LOCAL_QUORUM</code> and no repair for six months. Reads look correct. What is the risk?</summary>Keys that nobody reads never get read repair, so divergence accumulates on cold keys and in deleted rows. Deletes are the dangerous part: a tombstone that expires before repair lets the old value return as a live row. Scheduled repair inside the tombstone window is the fix, not a read-path setting.</details>

## 8. Two leaders that both accept writes

A second leader looks like the answer to the write bottleneck in section 7 and to the write outage in section 6. It is the design with the worst failure mode in this note, and it has exactly three justified uses.

| Case | Why one leader fails |
|---|---|
| Writes in two regions, each with local latency | a cross-region commit costs more than 60 ms |
| An offline client that edits and then syncs | the device is a leader without a network |
| Two systems joined by a migration | neither side can stop writes during the move |

Both leaders accept a write to account 42, and the conflict appears when the two logs meet. One leader took the 25.00 payment and wrote a balance of 97500. The other took a 40.00 payment and wrote 96000. Both succeeded locally, and neither balance counts the other payment.

The resolution rule is the design. No default is safe to accept.

| Rule | Behaviour |
|---|---|
| Last-write-wins by timestamp | converges, and discards one real payment |
| One home leader per key | no conflicts for that key, at the cost of remote latency for its owner |
| Append-only rows plus derived totals | no conflict exists, because no row is ever updated twice |
| Application merge on read | correct, and every reader must hold the rule |

> [!CAUTION]
> A uniqueness constraint cannot hold across two leaders. Two leaders both accept `payments.id = 'p-7fa3'`, or two accounts with the same email, and the conflict surfaces at merge time rather than at insert time. Allocate the unique value from one owner, or make the key globally unique by construction, such as a UUIDv7 that carries the node identity.

Multi-leader across regions has its own note, because its cost is latency and its failure mode is a partition. Section 7 of [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) covers it.

## 9. Logical copies for other systems

The payment service needs a search index of payments, a data warehouse table, and a cache. None of them can replay Postgres WAL pages, because none of them stores Postgres pages.

Logical replication decodes the WAL into row changes and publishes them per table.

```sql
-- on the leader
CREATE PUBLICATION payments_pub FOR TABLE payments, accounts;

-- on the receiver
CREATE SUBSCRIPTION payments_sub
  CONNECTION 'host=leader dbname=pay'
  PUBLICATION payments_pub;
```

The same decoded stream feeds a change data capture pipeline. Debezium reads the replication slot and writes the row changes to Kafka, and each consumer builds its own copy.

| Property | Physical (section 3) | Logical |
|---|---|---|
| Unit | WAL pages | row changes per table |
| Scope | the whole cluster | chosen tables and columns |
| Versions | the same major version on both sides | different versions, and different databases |
| Writes on the receiver | none, the copy is read-only | allowed, which is how multi-leader works |
| Cost | low; the receiver applies bytes | decode CPU on the leader, and no index files travel |
| Receiver builds indexes | no, they arrive in the WAL | yes, from the rows it applies |

Three uses pay for the extra cost. A major version upgrade replicates logically from the old version to the new one and switches clients with seconds of downtime. A schema migration runs on the receiver first. A search index or warehouse table consumes the row stream and never queries the primary.

The copy is now a separate system with its own failures. An index that falls behind is silently stale. A retried message applies a row change twice, and a consumer that reorders two changes to one row ends with the older value. [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) covers detection and repair, and [Messaging and Streams](../08-async/01-messaging-and-streams.md) covers the delivery guarantees underneath.

> [!IMPORTANT]
> Logical replication in Postgres does not copy DDL. Add a column on the publisher and the subscriber keeps the old table definition. The next change to that table then fails to apply, and the slot stops. The leader then keeps WAL for a slot that never moves, which is the section 3 disk failure. Apply DDL on the subscriber first, in the compatible order.

## 10. Logical and physical

| Logical | Physical |
|---|---|
| A write that is durable | a WAL record flushed on at least two hosts |
| Replication lag | a difference between two LSNs, reported as a time |
| A follower | a Postgres instance in recovery, plus a slot on the leader |
| A synchronous follower | a name in `synchronous_standby_names` that the leader waits for |
| The leader role | one lease in etcd with a term number |
| A fencing token | the term number carried in a write, checked by the proxy |
| A promotion | the end of recovery plus a new timeline ID |
| A quorum write | `W` acknowledgements out of `N` replicas for that key |
| A hinted write | a row stored by a coordinator for a replica that is down |
| A logical subscription | a replication slot plus a worker that applies row changes |
| A read-your-writes token | an LSN in a cookie or a header |

## 11. Incidents

### A promotion loses confirmed payments

Signal: payment IDs in the application log have no row after failover, and `flush_lag` was non-zero before the failure.

<details><summary>Cause and fix</summary>The cluster replicated asynchronously, so commits existed on the old leader alone. Section 3 shows the window, and section 5 closes it with <code>synchronous_commit = on</code> over a quorum of followers. Check <code>sync_state</code> in <code>pg_stat_replication</code>, because an empty <code>synchronous_standby_names</code> makes a configured cluster asynchronous.</details>

### The payer does not see their own payment

Signal: a read right after a `201` returns the previous balance, and a reload a second later is correct.

<details><summary>Cause and fix</summary>The read went to a follower that had not replayed the commit. Section 4 gives three fixes: route that read to the leader, carry the commit LSN and wait for it, or pin the session. Do not add a sleep, because lag is unbounded exactly when it matters.</details>

### Replication lag grows with no change in write rate

Signal: `replay_lag` climbs while `flush_lag` stays flat, and the follower's CPU sits on one core.

<details><summary>Cause and fix</summary>Replay is one process and it has saturated that core, or a long query on the follower blocks it. Section 3 states the single-process limit, and section 4 covers the query conflict and <code>max_standby_streaming_delay</code>. Move heavy reads to a separate follower with its own delay.</details>

### The leader's disk fills while write volume is normal

Signal: `pg_wal` grows steadily, and a replication slot's `restart_lsn` has not advanced for hours.

<details><summary>Cause and fix</summary>A follower or a logical subscriber stopped consuming, and the slot holds the WAL for it. Section 3 names <code>max_slot_wal_keep_size</code> as the cap, and section 9 names a schema change on a subscriber as the usual reason a logical slot stalls. Drop the dead slot or cap it, then fix the consumer.</details>

### Two nodes both accept writes after a network event

Signal: a sequence or an identity column issues values that already exist, and two nodes report themselves as primary.

<details><summary>Cause and fix</summary>Split brain, because the old leader did not demote itself or the data path did not reject its writes. Section 6 names the three required mechanisms: one lease with a term, fencing at the proxy, and self-demotion before the lease expires. Fix the demotion deadline against the promotion delay, not the health check interval.</details>

### Commit latency triples with no change on the leader

Signal: `pg_stat_replication` shows one follower with a high `flush_lag`, and the leader's own disk is idle.

<details><summary>Cause and fix</summary>A single synchronous follower put its disk in the commit path. Section 5 replaces <code>FIRST 1</code> or a single name with <code>ANY 1 (a, b, c)</code>, so the fastest of three answers. Alert on commit latency against each follower's flush time.</details>

### A deleted row comes back

Signal: a row that a `DELETE` removed appears in later reads on a leaderless cluster.

<details><summary>Cause and fix</summary>A replica that missed the delete kept the old value, the tombstone expired, and anti-entropy then treated the old value as current. Section 7 requires repair inside the tombstone window. Shorten nothing in the read path; schedule the repair.</details>

### The search index is behind the database by hours

Signal: payments appear in `payments` and not in search results, and the consumer reports no errors.

<details><summary>Cause and fix</summary>The logical subscription or the change data capture consumer stopped advancing, often after a schema change as section 9 describes. Check the slot's position, not the consumer's health check. Repair needs a backfill from the primary, which <a href="../08-async/03-derived-data-failure-modes.md">Derived Data: Failure Modes and Repair</a> covers.</details>

## 12. What this does not solve

- Replication copies every write, so it copies a bad `DELETE` and a corrupt page too. Only backups with point-in-time recovery undo those.
- A synchronous follower bounds data loss and not read staleness. A read on another follower is still behind.
- `R + W > N` does not give linearizability. Section 7 lists the four cases that break the overlap argument.
- Followers scale reads and never scale writes, because each one replays every write. Partitions scale writes.
- Automatic failover costs write availability for the detection interval. Nothing removes that floor.
- A conflict between two leaders cannot be resolved correctly by the database alone. The application supplies the rule.
- Nothing here makes a retry safe. A client that retries after a timeout can pay twice. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

| Situation | Choice |
|---|---|
| The synchronous follower is down | fail closed: reject writes, or demote the quorum deliberately |
| Follower lag above the threshold | fail closed for reads: take it out of the read pool |
| No in-sync replica holds the data (Kafka) | fail closed by default: the partition stops rather than lose records |
| Two nodes claim the leader role | fail closed: the proxy rejects the old term |
| A quorum read finds siblings | fail open: return them and let the application merge |
| Logical subscriber cannot apply a change | fail closed: the slot stops and the leader keeps WAL |

## 13. Interview Use

Bring this material in when a design states a durability rule, or when read volume is many times write volume. It also applies whenever an interviewer asks what happens if a database node fails. Any answer that says "we add a read replica" needs the staleness answer with it.

| Question | Good answer | What staff adds |
|---|---|---|
| How do you scale this database? | followers for reads, partitions for writes | the CPU split that shows reads dominate, and the single-process replay limit |
| What does the ACK mean? | the leader flushed its own WAL | names the level, and the loss window each level leaves |
| Read replica staleness? | the read can be older than the write | picks a fix per read: leader route, LSN wait, or session pin |
| What happens when the leader dies? | a follower is promoted | the four steps, the detection floor, and that the data loss equals the lag |
| How do you stop split brain? | one node holds the leader lease | adds fencing at the data path and self-demotion before lease expiry |
| Is `R + W > N` consistent? | the read set overlaps the write set | names sloppy quorums and concurrent writes as the cases that break it |
| Multi-leader for two regions? | each region takes local writes | states the conflict rule first, and that uniqueness cannot hold |
| How does the search index stay current? | change data capture from the WAL | treats the index as a derived system with lag, repair, and a backfill plan |

Mistakes that cost points:

- "Add a read replica" with no statement about what the next read sees
- Automatic failover on an asynchronous cluster, presented as no data loss
- A quorum described as strong consistency
- Multi-leader replication with no conflict rule
- A number for lag with no statement of which lag, flush or replay

## 14. Quick Reference

```text
§2  unit        WAL pages (same version) · logical rows (any receiver) · statements (unsafe)
§3  async       sent → write → flush → replay ; loss window = flush_lag ; replay is one process
§4  reads       followers scale reads ; fix read-your-writes per read, not with a sleep
§5  sync        on = follower flushed ; ANY 1 (a,b,c) so one slow node cannot stall commits
§6  failover    detect → elect (highest flush_lsn) → promote → reroute ; ~22 s, fence the old leader
§7  quorum      R + W > N overlaps ; hinted handoff, read repair, anti-entropy ; repair before tombstones expire
§8  two leaders conflict rule first ; no cross-leader uniqueness
§9  logical     per table, cross version, feeds search and warehouse ; DDL does not travel
```

| Setting | System | Effect |
|---|---|---|
| `synchronous_commit` | Postgres | `off`, `local`, `remote_write`, `on` (default), `remote_apply` |
| `synchronous_standby_names` | Postgres | `ANY n (…)` for quorum, `FIRST n (…)` for priority; empty means local |
| `max_standby_streaming_delay` | Postgres | 30 s by default; how long replay waits for a conflicting query |
| `hot_standby_feedback` | Postgres | off by default; on protects follower reads and bloats the leader |
| `max_slot_wal_keep_size` | Postgres | caps the WAL a stalled slot can hold |
| `min.insync.replicas` + `acks=all` | Kafka | 2 with replication factor 3; `acks=all` is the producer default since 3.0 |
| `unclean.leader.election.enable` | Kafka | `false`; an unavailable partition over a leader without the records |
| `w: "majority"` | MongoDB | the implicit default since 5.0 |
| `LOCAL_QUORUM` | Cassandra | a quorum inside one datacenter; `num_tokens` defaults to 16 since 4.0 |
| `WAIT` | Redis | counts replicas after the write; replication stays asynchronous |

| Term | Means |
|---|---|
| LSN | a position in the write-ahead log |
| Lag | the difference between two positions, as bytes or as time |
| Timeline | a history ID that changes at promotion, so a diverged node cannot rejoin |
| Fencing token | a term number that lets the data path reject an old leader |
| Sloppy quorum | `W` acknowledgements from any live nodes, not from the key's replicas |
| Sibling | two concurrent values for one key, kept for the application to merge |

## 15. Related Notes

- [Partitioning and Sharding](02-partitioning-and-sharding.md): the mechanism that scales writes, with replication inside each partition.
- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md): the same choices when the round trip is 70 ms and a whole region fails.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): how the manager in section 6 decides, and why it needs a quorum.
- [Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): the row versions behind the follower conflicts in section 4.
- [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md): the copies in section 9 once they drift.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the read layer in front of the followers.
- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): merge rules for the siblings in section 7.
