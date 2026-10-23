# Replication

> Foundation node **F6** in the staff system design curriculum (`adr.md`).
> Depends on **F2 — Key and index design** and **F3 — Storage families**.
> Feeds **F7 — Consistency and transactions**, **F10 — Reliability patterns**,
> **F15 — Merkle tree**, **F16 — Consensus, leases, fencing**, and the
> [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) note.
>
> Source material: DDIA Chapter 5 (Replication), the Dynamo paper, the
> Jepsen consistency-model catalog, and a decade of on-call pages from
> Postgres, Kafka, Redis, MongoDB, MySQL, and Cassandra clusters.

---

## The opening lie

A client sends a write. A few milliseconds later it gets a `200 OK`. From the
client's point of view, the write happened.

That `200 OK` is the only thing the client will ever know. It is also the
single most overloaded word in distributed systems. Underneath it the
database has decided — quietly, on your behalf — *what survived, what was
seen, and what was ordered*. Different databases say `200 OK` for very
different things. The bug you are about to chase next quarter is hiding
inside one of those differences.

**One write becomes many copies, and every lie begins at the ACK.**

That sentence is the entire note. The rest of this document is a tour of
the lies in increasing complexity:

- *"Your write is durable."* (Then the leader catches fire and the follower never got the byte.)
- *"You can read it from anywhere."* (Then the user hits a follower and sees the world before their write.)
- *"There is one ordering of writes."* (Then two leaders both accept a write to the same key.)
- *"Three of five replicas have it."* (Then a partition heals and a fourth replica also has it — with a different value.)

Multi-region picks up on the third floor — *regions fail, what do we do?*
This note is the basement: *one write becomes many copies, and we have to
decide what a copy actually means.* Once you have that, multi-region is just
this contract evaluated under bigger latencies and uglier failure domains.

### Journey map

| # | Beat | What you walk away with |
|---|------|-------------------------|
| 0 | The physics of replication | Partial failure, no shared clock, SMR, FLP, and why this is hard at all |
| 1 | The replication contract | The three questions every system answers |
| 2 | Three families on one picture | Single-leader, multi-leader, leaderless |
| 2.5 | CAP and PACELC, read correctly | The theorem people cite wrong, and the one they should cite |
| 3 | Single-leader, the boring default | Log shipping mechanics; the diagram you reuse forever |
| 4 | Where the ACK happens | Sync, async, semi-sync, and the durability budget |
| 5 | The shape of the log | Statement / WAL / logical / trigger and why it matters |
| 6 | Replication lag | The source of every "weird" replica bug |
| 6.5 | Time, causality, and clocks | Happens-before, Lamport, vector clocks, HLC, TrueTime |
| 7 | Session guarantees | RYW, monotonic, consistent-prefix, bounded staleness, linearizability formally |
| 8 | Failover and split-brain | Fencing tokens, the divergence boundary, the data-loss window |
| 8.5 | Leader leases under clock skew | Why leases work, and the lease-lifetime inequality |
| 9 | Multi-leader | When latency or offline forces you to accept conflict |
| 10 | Conflict detection and resolution | LWW, version vectors, CRDTs, CALM, join-semilattices |
| 11 | Leaderless (Dynamo) | N, W, R, and the client as coordinator |
| 11.5 | Chain replication and CRAQ | The third topology nobody teaches |
| 12 | Quorums and their limits | Why `R + W > N` is necessary but not sufficient |
| 12.5 | Durability math and erasure coding | Probability of data loss, eleven nines, k-of-n |
| 13 | Read repair, anti-entropy, hinted handoff | How a leaderless cluster heals itself |
| 13.5 | Reconfiguration and membership change | Joint consensus, RF changes, rebalancing |
| 14 | The contract applied | Postgres, Redis, Kafka, Cassandra, S3 in one table |
| 15 | Production failure modes | What actually breaks at 3 AM |
| 16 | Interview framing | How to introduce replication, and the staff signals |

---

## Beat 0 — The physics of replication

Before we name the families, name the constraints that force them to exist. Every
replication design is a response to three facts about distributed systems that
are not negotiable. If you can quote them, the rest of the note is just
engineering on top of physics.

### Constraint 1 — Partial failure is the default

In a single process, a failure stops everything: the process dies, the
operator restarts it, work resumes. In a distributed system, **failures are
partial**: one node dies, the rest live; one network link drops, the others
deliver; one disk corrupts, the other two are fine. The system does not get
the courtesy of a clean halt.

Partial failure is what makes replication necessary and what makes it hard.
Necessary, because a single node *will* fail and the data must outlive it.
Hard, because the surviving nodes have to keep operating *without knowing*
whether the failed node is dead, slow, or partitioned from them.

> A node that is unreachable from your vantage point is **indistinguishable from
> a node that has died**. There is no network primitive that tells you which.
> Every replication protocol you will ever build has to make a decision under
> that ambiguity. This is the seed of every split-brain bug.

### Constraint 2 — There is no shared clock

Two nodes on opposite sides of a data center cannot agree on what time it is.
NTP gets them to within a few milliseconds of each other; PTP and GPS-disciplined
clocks to within microseconds; specialized hardware to within hundreds of
nanoseconds. **None of these are zero**, and none of them are reliable across
arbitrary failure modes (a frozen VM, a leap second, a misconfigured time
source). For correctness arguments, **clock skew is unbounded** unless your
infrastructure measures and bounds it explicitly.

The consequence: "happened first" is not a primitive your system has. If node A
records `t=1234.001` and node B records `t=1234.000`, you cannot conclude B's
event preceded A's — A's clock might be ahead by 2 ms. Anything you build on
wall-clock comparison is built on a lie unless you have a calibrated bound
(Spanner's TrueTime, AWS ClockBound).

This is not a curiosity. It is the reason **causality has to be tracked
explicitly** in any system that wants to know which write came first — and the
reason version vectors, Lamport clocks, and HLCs exist (Beat 6.5).

### Constraint 3 — Information travels at finite speed

The diameter of a data center is ~50–100 meters; light crosses it in ~300 ns.
A continent is ~5,000 km; light crosses it in ~17 ms one-way. Light from
Sydney to Frankfurt is ~80 ms one-way; an RTT is ~160 ms. **No protocol, no
hardware, no amount of money makes a write to two continents commit in less
than the RTT.** Network latency adds queuing, retransmission, and software
overhead on top of the photon floor.

The corollary: every synchronous cross-region commit costs at minimum an RTT
of wall-clock latency per write. This is why **multi-region designs always
trade consistency for latency** for the common case; the latency budget at the
client is finite and the speed of light is not.

The three constraints together — partial failure, no shared clock, finite
information speed — generate everything in this note.

### The unifying abstraction: state machine replication

There is exactly one model that lets you replicate *anything* (a database, a
cache, a counter, a queue) using nothing more than a network: **state machine
replication (SMR)**, introduced by Lamport (1978) and Schneider (1990).

The recipe:

1. Model the service as a **deterministic state machine**. Same input on same
   state produces same output and same next state — always.
2. Replicate the state machine on N nodes.
3. Use a protocol to make all N nodes apply the *same input sequence in the
   same order*. This sequence is the **replicated log**.
4. Each replica steps through the log independently. Because the machines are
   deterministic and the inputs are identical, the replicas end up in
   identical states without further coordination.

![State machine replication: clients append to a replicated log, replicas apply in order](assets/replication-from-first-principles/00-state-machine-replication.svg)

That is the entire trick. Every single-leader database is SMR with the leader
ordering the log. Every Raft-based system (etcd, Consul, CockroachDB, TiKV) is
SMR with consensus ordering the log. Even Kafka's per-partition log is SMR for
"the log itself is the service."

The two non-trivial pieces are:

- **Determinism.** Anything non-deterministic — `NOW()`, random IDs, reads of
  the file system, network calls — breaks replicas apart. This is the
  statement-based-replication bug class (Beat 5).
- **Agreement on the order.** Different replicas might see the writes arrive
  in different orders. The protocol that forces a single order is either
  *"one node is in charge"* (single-leader) or *"the nodes vote"* (consensus).

Multi-leader and leaderless systems break the SMR model by allowing
replicas to apply *different orders* and reconcile after the fact. They
trade strict equivalence for availability under partition. Beats 9–13 are
about the math of "reconcile after the fact."

> **Staff move.** Frame any replication design as "the replicated log of X,
> ordered by Y, applied by deterministic Z." If you can name the log, the
> orderer, and the apply function, you have characterized the system more
> precisely than 90% of candidates ever will.

### The FLP impossibility, in one paragraph

In 1985, Fischer, Lynch, and Paterson proved: **in a purely asynchronous
network with even one possibly-faulty node, there is no deterministic
protocol that always reaches consensus.** You can have safety (never
disagree), or liveness (always eventually decide), but not both — not in
the worst case.

Every real consensus protocol (Paxos, Raft, ZAB) sidesteps FLP by **adding
timing assumptions**: failure detectors that say "this node has not
responded in T seconds, assume it's dead." Those assumptions can be wrong
(a slow node, a temporarily partitioned node), which is when you get
spurious leader elections, double leaders for a window, or stuck rounds.
FLP is the ghost behind every "leader election flapping" incident.

Internalize this: **all consensus is approximate liveness under timing
assumptions**, and the timing assumptions are how it can misbehave. You
will see this haunt Beats 8 and 8.5.

### Safety vs liveness, the only two properties that matter

- **Safety.** *"Nothing bad ever happens."* No two replicas commit
  contradictory state; no acknowledged write is silently lost; no two
  nodes both believe they are the leader at the same logical generation.
- **Liveness.** *"Something good eventually happens."* The system makes
  progress; writes eventually commit; failed nodes are eventually
  replaced.

Safety violations are the catastrophes (data corruption, lost writes,
split-brain). Liveness violations are the outages (stuck on leader
election, refusing writes, blocked failover). **Most protocols choose
safety; they fail by going unavailable rather than by losing data.** When
you hear "Raft cluster cannot make progress with 2 of 5 nodes down" —
that is a deliberate liveness sacrifice to preserve safety. Cassandra
defaulting to sloppy quorums is the opposite trade.

> **Staff move.** When asked about any failure mode, decompose the answer
> as "what we preserve (safety) and what we give up (liveness)." This is
> how the field actually thinks about it.

---

## Beat 1 — The replication contract

Every replication system, no matter the name on the badge, answers three
questions. Memorize them. They are the spine of every conversation you
will ever have about replication, and they are what the interviewer is
actually probing when they ask "what happens if a replica is down?"

1. **The durability question.** *What does the client wait for before we say "done"?*
   In other words, when the ACK is sent back, how many copies of the
   write exist, and on what medium? One leader's page cache? One leader's
   fsync? One leader plus one follower in another rack? A majority of five
   replicas across three data centers?

2. **The visibility question.** *What can other readers see, and how soon?*
   After the ACK, can a read on any replica see the write? Only on the
   leader? Only after lag clears? Only after a session token expires?

3. **The ordering question.** *What happens when two writes race?*
   Are they serialized through one node? Are they reconciled later by a
   merge function? Are they kept as siblings for the application to
   resolve? Is the loser silently dropped?

Pick any system, and its identity is the triple of answers it gives to
these three questions. PostgreSQL with default settings is `(leader fsync,
leader-only reads strong / replica reads lagged, single leader orders
everything)`. DynamoDB with eventual consistency is `(N=3 nodes ack, any
N/2+1 read sees latest eventually, last-writer-wins by timestamp)`. Kafka
with `acks=all` is `(all in-sync replicas, consumers see up to high
watermark, partition leader orders within a partition)`.

The questions never change. The answers do. That is the only thing going
on.

> **Staff move.** When asked about a replication design, restate the
> question in the form *"what are we acknowledging, what can be read, and
> who breaks ties?"* You are not being clever, you are forcing the
> ambiguous part of the conversation into the open.

---

## Beat 2 — The three families on one picture

Question 3 — *who orders writes?* — partitions the entire replication
universe into three families. Every system is one of these or a hybrid of
them.

![The three replication families on one picture](assets/replication-from-first-principles/01-three-families.svg)

- **Single-leader** (a.k.a. primary/backup, master/slave). One node
  accepts writes. Others replicate from it. The leader is the linearization
  point for the data. *Examples: Postgres, MySQL, Redis, MongoDB, Kafka
  partition, etcd, ZooKeeper, S3 object metadata.*

- **Multi-leader** (a.k.a. master/master, multi-master). Two or more
  nodes accept writes; they replicate to each other and reconcile.
  *Examples: per-datacenter Postgres with logical replication both ways,
  CouchDB sync, Galera, mobile/offline-first apps like Apple Notes or
  Notion offline mode.*

- **Leaderless** (a.k.a. Dynamo-style, peer-to-peer). No node has special
  authority. The client (or a coordinator on its behalf) writes to a set
  of replicas and reads from a set. *Examples: Cassandra, Riak, Voldemort,
  ScyllaDB, DynamoDB internal storage layer.*

The shape decides what the rest of the note is allowed to say. Most
production OLTP databases are single-leader. Most globe-spanning eventually
consistent stores are leaderless. Multi-leader exists where geography or
offline operation forces it, and it is the most operationally expensive of
the three — interviewers respect candidates who admit this rather than
reach for it as a "scalability" solution.

> **Common mistake.** "Active-active means multi-leader." Not necessarily.
> A pair of active regions can be *active-active for reads, single-leader
> for writes* — the second region is just a hot replica that serves reads
> and is promoted on failover. Active-active is a deployment word.
> Single-leader / multi-leader / leaderless is a replication word. Keep
> them separate.

---

## Beat 2.5 — Reading CAP and PACELC correctly

CAP is the most-cited and least-understood theorem in distributed systems.
Most candidates produce a version of "pick two of three" that is technically
wrong and operationally useless. Staff-level means stating it precisely and
then immediately upgrading to PACELC, which is the version actually worth
keeping in your head.

### CAP, stated precisely

Brewer's CAP theorem (Gilbert and Lynch's 2002 proof formalized it) says:

> In an asynchronous network where messages can be arbitrarily delayed or
> lost (i.e., **a network partition is possible**), no replicated system
> can simultaneously guarantee **linearizable consistency** (C) and
> **availability for every non-failing node** (A).

Three things in that statement are usually missed:

1. **C means linearizability**, not "no anomalies" or "feels consistent." It
   is the strongest single-object guarantee. Weaker guarantees (sequential,
   causal, RYW) are not what CAP is about.
2. **A means every non-failing node responds**, not "the cluster as a whole
   is up." A system that returns errors from one node to preserve consistency
   has chosen C over A *for that node's clients*, even if other nodes still
   answer.
3. **P (partition tolerance) is not optional.** Networks partition. A
   real-world distributed system must handle it. The choice is not "pick two
   of three"; the choice is, **given that P will happen, do we prefer C or
   A during the partition?**

The honest restatement: **during a partition, you choose between linearizable
and available. Outside a partition, you don't have to choose.** Almost every
useful system is one of these:

- **CP under partition.** Refuse writes (or refuse reads) on the minority side
  to preserve consistency. *Examples: etcd, ZooKeeper, HBase, MongoDB with
  majority writes, single-leader RDBMS when the leader is isolated.*
- **AP under partition.** Accept writes on both sides; reconcile later.
  *Examples: Cassandra with `ONE`, Riak, DynamoDB, CouchDB.*

### PACELC, the version worth keeping

Daniel Abadi's PACELC (2010) adds the part CAP omits — **what about the
normal case, when there is no partition?** Reformulated:

> **If a Partition occurs, choose between Availability and Consistency
> (PA/PC). Else (no partition), choose between Latency and Consistency
> (EL/EC).**

This gives four labels for any system:

| System | Partition behavior | Steady-state behavior | PACELC label |
|---|---|---|---|
| Spanner | CP — refuse writes if no majority | EC — pays TrueTime wait for linearizable reads | PC/EC |
| etcd / ZooKeeper | CP — minority refuses writes | EC — Raft commits cost majority RTT | PC/EC |
| DynamoDB (default) | AP — both sides accept | EL — eventual reads from any replica are fast | PA/EL |
| Cassandra (`LOCAL_QUORUM`) | AP — local DC keeps serving | EL — local quorum is cheaper than global | PA/EL |
| MongoDB (`w:majority, readConcern:majority`) | CP | EC | PC/EC |
| Single-leader RDBMS (sync replica) | CP — writes block if sync replica down | EC — every write waits replica ack | PC/EC |
| Single-leader RDBMS (async replica) | PA (writes still ACK on leader) | EL (no wait) | PA/EL |

The second letter is the one CAP doesn't tell you, and it is *the steady-state
cost you pay 99.9% of the time*. A system that is "consistent during
partitions" but **also waits for cross-region quorums on every write** is
paying for that promise on every request, not just during the rare partition.

### What CAP does not say

This is where staff candidates separate from senior candidates:

- CAP does **not** say a system is either consistent or available "in general."
  It says you cannot have *both linearizable C and node-level A* during a
  partition. Outside partitions, both are possible.
- CAP does **not** rule out *eventually consistent* systems being usefully
  consistent in steady state. Cassandra with no partition delivers reads
  within a few ms of writes — the "eventual" window is small, often
  sub-second.
- CAP does **not** equate to "transactions vs scale." Spanner gives you
  transactions and global scale; DynamoDB gives you transactions and global
  scale. Both are PC/EC and PA/EL respectively. The trade is real, but it is
  about latency under partition, not about whether transactions exist.
- CAP does **not** apply to multi-object operations. It is a single-object
  guarantee. Multi-key atomicity (transactions across rows) is a separate
  problem (Beat 12.5 and the consensus note).

### The "harvest and yield" extension

A 1999 paper by Fox and Brewer introduced two finer-grained metrics that staff
designs sometimes lean on:

- **Yield.** *Fraction of requests answered successfully.* A system at 99.9%
  yield drops 0.1% of requests.
- **Harvest.** *Fraction of the data reflected in an answer.* A search index
  that returns results from 8 of 10 shards has harvest 0.8 — incomplete but
  not wrong.

Useful for talking about graceful degradation: when one shard is down, do you
prefer to fail the query (yield ↓, harvest stays 1.0) or return a partial
answer (yield 1.0, harvest ↓)? Search engines almost always pick the latter;
financial systems almost always pick the former.

> **Staff move.** When the interviewer says "CAP theorem," answer in *one*
> sentence ("during a partition you choose between linearizable consistency
> and serving every non-failing node"), then *immediately* upgrade to
> PACELC. Then assign the system you're designing a label like *PA/EL* and
> defend that choice. You have just moved the conversation from undergrad
> trivia to design.

---

## Beat 3 — Single-leader: the boring default

Roughly 90% of the replication you will ever debug is single-leader, and
most of the bugs you will see have the same shape. So spend time here.

### The mechanics

The leader maintains an **ordered log of writes**: the WAL in Postgres,
the redo log in MySQL/InnoDB, the binlog in MySQL replication, the oplog
in MongoDB, the partition log in Kafka, the AOF in Redis (when enabled).
The log is the source of truth for replication, and its order is the
order in which the world saw the writes.

A follower's life is a loop:

![Single-leader log shipping sequence](assets/replication-from-first-principles/02-single-leader-log-shipping.svg)

Two important things to notice.

The log carries **byte-identical replicas of the leader's intent**. The
follower does not "decide" anything; it replays. This is why single-leader
systems are easy to reason about — there is exactly one source of truth
for "what happened next."

The follower's apply is **strictly behind** the leader's commit. The gap
is the **replication lag** of Beat 6, and it is the source of every
session-guarantee bug you will hit.

### What can read from a follower

A follower is the cheap horizontal read scale of every relational
database in production. But it carries a fundamental property: a read
from a follower is **a read of the past** — specifically, the past as of
*"the most recent leader commit this follower has finished applying."*

If your business code cannot tolerate this, the follower must not be in
the read path for that operation, full stop. The number of incidents
caused by an analytics dashboard reading from a follower and showing a
stale balance is too high to count.

### Failure shapes already visible

- **Follower restarts** → it reconnects, asks "what's after my last applied
  position?", and the leader streams the tail. Cheap if the leader still
  has those bytes; expensive if it has rotated past them and the follower
  must rebase from a base backup.
- **Follower falls behind** → lag grows; reads are stale; if lag exceeds the
  leader's log retention, the follower is dead until rebuilt.
- **Leader dies** → see Beat 8. This is the hard one.

> **Production voice.** *"How many followers can we lose before the leader
> stops accepting writes?"* If your config requires N follower ACKs per
> write, you cannot tolerate losing more than (followers − N + 1)
> followers. People accidentally set `min_replicas_to_write 1` on a
> two-node Redis pair, and then a single replica reboot blocks all writes
> in production. The setting is correct in spirit; the cluster size is
> too small to honor it. Spelling out *(write quorum, cluster size,
> survivable losses)* during the design discussion catches this every
> time.

---

## Beat 4 — Where the ACK happens

This is the most leveraged decision in any replication design and it is
the one most often handwaved. The leader has to decide *at what point in
the write's life it returns to the client*. The choices form a spectrum:

![Four ACK positions across leader and two followers](assets/replication-from-first-principles/03-ack-positions.svg)

Each "ACK here?" point is a different durability contract.

| ACK position | What survives if leader dies *now* | What you pay | Real-world name |
|---|---|---|---|
| 1 — in-memory on leader | Nothing | ~0 latency | Redis default, Postgres `synchronous_commit = off` |
| 2 — after leader fsync | The write, if leader's disk survives | Disk latency (~ms) | Postgres `synchronous_commit = on`, MySQL `innodb_flush_log_at_trx_commit = 1` |
| 3 — after one local follower ack | The write, even if leader's disk is gone | Local network RTT (~1 ms) | MySQL semi-sync, Postgres `synchronous_commit = remote_write/on` + sync standbys, Kafka `acks=all` with one in-region ISR |
| 4 — after a remote follower ack | The write, even if leader's whole AZ is gone | Cross-AZ or cross-region RTT (1–200 ms) | Cross-region sync replication, Spanner-style consensus across regions |

The cost is linear in distance. The benefit is exponential in the size of
the failure you survive.

### Sync vs async vs semi-sync, formally

- **Asynchronous.** Leader ACKs at position 1 or 2 (its own state).
  Followers eventually catch up. **The data-loss window on leader
  failure equals the current replication lag.** Default for almost
  everything because it gives you single-node write latency.

- **Synchronous.** Leader waits for at least one follower to ACK before
  replying. The follower's ACK means "I have the bytes on durable
  media." **Data-loss window is zero for acknowledged writes.** You pay
  the network RTT to the slowest member of the sync set, every write.

- **Semi-synchronous.** Wait for at least one *in-region* follower to
  ACK; remote replicas are async. **Data-loss window is zero for
  AZ-level failures, equal to async lag for region-level failures.**
  This is the realistic default for most production OLTP databases and
  the one people misconfigure most.

### The semi-sync timeout trap

Semi-sync has a hidden mode you must call out in interviews: the
**fallback to async on timeout**. MySQL's `rpl_semi_sync_master_timeout`
is the canonical case. If no follower ACKs within (say) 10 seconds, the
leader degrades to async, ACKs the client, and writes a log line nobody
reads. From the client's point of view, nothing changed — but the
durability contract just silently weakened.

This is the "lie in the ACK" in its purest form. The mode change is the
right behavior (the alternative is to block writes during any small
network blip), but you must monitor it, alert on it, and treat any
sustained fallback as an incident. Otherwise the first you hear about it
is post-failover, when "0 data loss" turns out to be three minutes of
data loss.

> **Production voice.** *"What does your system do when the synchronous
> follower is unreachable?"* There are exactly two honest answers:
> "writes block" or "we degrade to async and lose the durability
> guarantee." Pick one in your head before the interviewer asks.

### The ACK budget

Every micro-decision above costs latency. Roll them up into a per-write
**ACK budget** and put numbers on it:

| Contract | Typical p50 latency | Survives |
|---|---|---|
| Leader in-memory | < 1 ms | Nothing harder than a process crash |
| Leader fsync | 1–10 ms (NVMe) / 5–20 ms (HDD/cloud EBS) | Leader process crash |
| Leader fsync + 1 same-AZ follower ack | 2–12 ms | Leader machine loss |
| Leader fsync + 1 cross-AZ follower ack | 3–15 ms | AZ loss |
| Leader fsync + cross-region follower ack | 30–200 ms | Region loss |
| Majority quorum across 3 regions (Spanner) | 60–250 ms | Region loss with strong consistency |

Each row buys you one bigger failure domain at one more order of
magnitude of latency. That is the entire economics of durability.

---

## Beat 5 — The shape of the replication log

The leader has a log. The follower replays it. But "the log" hides four
distinct formats, and the format decides what is even *possible*
downstream.

### Statement-based replication

Ship the write *statement* (`UPDATE accounts SET balance = balance - 50
WHERE id = 7;`) and let the follower re-execute it.

- **Pros.** Compact, human-readable, format-portable.
- **Cons.** Nondeterminism kills you. `NOW()`, `RAND()`, `AUTO_INCREMENT`
  with multi-row inserts, triggers, stored procs, and any side-effect
  function diverges on the follower. MySQL's statement-based replication
  was the source of an entire generation of "the replica's row count
  differs from the leader" bugs.
- **Where you still see it.** MySQL `binlog_format=STATEMENT` (legacy),
  application-level "send the request to both DBs" hacks.

### Write-ahead log (physical) replication

Ship the **byte-level changes to the storage engine's pages**: "in
page 4711, at offset 32, write these 8 bytes."

- **Pros.** Trivially deterministic. Fast to apply (just memcpy).
  Captures everything including index updates, vacuum, etc.
- **Cons.** Tied to the storage engine version. You cannot upgrade
  Postgres major versions across a replication pair without rebuilding;
  you cannot replicate Postgres → MySQL; you cannot rewrite the schema
  on the way through.
- **Where you see it.** Postgres streaming replication, MySQL InnoDB
  redo log (internal), Oracle DataGuard physical mode.

### Logical (row-based) replication

Ship **row-level facts**: "in table `orders`, row pk=99, set `status =
'shipped'`." Some systems ship "before image + after image" so the
follower can detect missing rows.

- **Pros.** Engine-version-independent. Can replicate across major
  versions, across schemas, across engines (Postgres → Kafka via
  Debezium). Powers change-data-capture (CDC), which is how you feed
  caches, search indexes, downstream warehouses, and other regions.
- **Cons.** Larger log; harder to make perfectly deterministic in face
  of schema changes; conflict resolution is application-defined.
- **Where you see it.** Postgres logical replication (`pgoutput`,
  `wal2json`), MySQL `binlog_format=ROW`, MongoDB oplog, Debezium, AWS
  DMS.

### Trigger-based replication

The application or a database trigger captures changes into a side
table; an external tool reads it and applies elsewhere.

- **Pros.** Lives entirely above the storage engine. Full flexibility.
- **Cons.** Heavy, fragile, and the most application-coupled. People
  use it when the engine offers no good built-in logical replication.

### Why the format matters for system design

The format you pick decides:

- **Whether you can upgrade independently.** Physical log → no. Logical → yes.
- **Whether you can ship to a different engine or shape.** Physical → no. Logical → yes.
- **Whether replays are safe under conflicts.** Statement → maybe.
  Physical → only against an identical engine. Logical → application
  decides.
- **How CDC works.** CDC is just "logical replication subscribed by
  something other than another database."

> **Staff move.** When asked "how do we get data from Postgres to our
> search index and our warehouse," the answer is *"subscribe both as
> logical replication consumers."* You have just promoted the database
> to an event source without writing an outbox.

---

## Beat 6 — Replication lag

Every async (and every semi-sync after timeout, and every leaderless
under partition) replica is **late**. The lag is the gap between the
leader's commit position and the follower's applied position. It has
three components:

- **Network lag.** Time to ship the log bytes.
- **Disk lag.** Time for the follower to fsync them.
- **Apply lag.** Time for the follower to run them through its own
  storage engine — often the dominant component because the apply path
  is *single-threaded* in many systems (Postgres pre-14 startup process
  is single-threaded; MySQL `slave_parallel_workers` defaults to a small
  number).

The interesting failure modes of lag are not "lag exists" — that is
obvious. They are these:

![Read-your-writes violation: user writes on leader, immediately reads stale data from follower](assets/replication-from-first-principles/04-ryw-violation.svg)

That is the **most common production bug in this whole space**: a user
performs a write, immediately reads, and the read goes to a follower
that has not yet applied the write. The user sees a world where their
own action did not happen.

Two more sibling bugs:

![Monotonic read violation: second read returns an older value than the first](assets/replication-from-first-principles/05-monotonic-read-violation.svg)

![Consistent-prefix violation: causally related writes arrive out of order](assets/replication-from-first-principles/06-consistent-prefix-violation.svg)

The third one — consistent-prefix violations — is rare in single-leader
systems (the log is ordered) but extremely common in sharded systems
where different keys live on different shards with independent
replication lags. Two writes to two shards can arrive at a follower
group in any order.

### Tail latency is the whole story

The mean replication lag is almost always boringly small (single-digit
ms). The interesting number is the **p99 and the max**. A leader doing a
big vacuum, a follower's disk doing GC, a network blip, a long
transaction holding things up — any of these can balloon lag from 5 ms
to 5 minutes. The bug only manifests during the tail.

This is why dashboards must show *lag over time per replica*, not the
mean. The number that matters is the worst replica's lag during the
last incident, not the average across the fleet at noon today.

> **Production voice.** *"What is your worst-case lag, and how often do
> you hit it?"* If the answer is "I don't know," your read-from-replica
> design is operating on hope.

---

## Beat 6.5 — Time, causality, and clocks

Replication lag is *physical* — the bytes need time to move. But how do
replicas agree on *which write came first* when their clocks disagree?
That is a different problem, and the field has spent forty years on it.
You need the vocabulary cold.

### Happens-before: causality without clocks

Lamport's 1978 paper *"Time, Clocks, and the Ordering of Events"* defined
the **happens-before** relation `→`:

- If `a` and `b` occur on the same process and `a` comes before `b` in
  program order, then `a → b`.
- If `a` is the send of a message and `b` is the receive of the same
  message, then `a → b`.
- Happens-before is transitive: if `a → b` and `b → c`, then `a → c`.

Two events that are **not related by happens-before in either direction
are concurrent** (`a ‖ b`). Concurrency here is a property of the
*information flow*, not the clock: two events can be hours apart on the
wall clock yet still concurrent if no message connected them.

This is the *only* notion of "before" that survives in a distributed
system without a shared clock. Every clock mechanism below is an attempt
to encode happens-before in a number that nodes can compare locally.

### Lamport clocks: total order, no concurrency detection

A Lamport clock is a single integer `L_i` per process. Rules:

- Increment on each local event.
- Attach `L_i` to every outgoing message.
- On receive of a message with value `m`, set `L_i := max(L_i, m) + 1`.

The resulting timestamps satisfy: **if `a → b` then `L(a) < L(b)`**. The
converse is *not* true: `L(a) < L(b)` does not imply `a → b`. Two
concurrent events get distinct numbers but you cannot tell from the
numbers alone whether they were causally related.

Lamport clocks give you a *total order* consistent with causality —
useful for serializing events into a single sequence. They are the
basis of timestamp-ordered protocols, Spanner's commit timestamps (with
TrueTime adjustments), and any "give every event a number" system.

### Vector clocks: detecting concurrency

A vector clock is a map `V` from process IDs to integers. Rules:

- Each process `i` increments `V[i]` on every local event.
- Messages carry the sender's full `V`.
- On receive of a message with `V'`, set `V := element-wise-max(V, V')`,
  then increment `V[i]`.

Comparison:

- `V_a ≤ V_b` iff `V_a[k] ≤ V_b[k]` for all `k`.
- `V_a < V_b` iff `V_a ≤ V_b` and `V_a ≠ V_b` → `a` happened before `b`.
- `V_a == V_b` → same event.
- **Neither holds** → `a` and `b` are concurrent.

This is the only mechanism that *distinguishes concurrent from
causally-ordered* events. Lamport clocks collapse concurrency into a
total order; vector clocks preserve it.

**Cost.** A vector clock is O(N) in the number of processes. In a cluster
of 1000 nodes, that is 1000 integers tagging every event. Real systems
truncate: Dynamo uses **version vectors** that are O(N) only in the
number of *writers to a particular key*, which is typically small.
Cassandra avoids vector clocks entirely and pays for it with LWW (Beat 10).

### Version vectors: vector clocks, per key

A **version vector** is exactly a vector clock scoped to a single data
item. Only the nodes that have written to that key appear in the map.
Concurrent writes to the cart of one user might involve 2–3 nodes; the
vector stays tiny.

The shopping-cart example in Beat 10 walks through how this catches
concurrent updates. The key property: **two updates with incomparable
version vectors are concurrent, and the system must preserve both as
siblings** rather than silently dropping one.

### Hybrid logical clocks (HLC)

Real systems want timestamps that are *both* wall-clock-correlated (for
debugging, for cache TTLs, for time-range queries) *and* causally
ordered. HLCs (Kulkarni et al., 2014) do exactly that.

An HLC has two parts: a wall-clock portion `pt` and a logical counter
`l`. On a local event:

```
pt' := max(pt, physical_clock_now())
if pt' > pt: l := 0
else:        l := l + 1
pt := pt'
```

On message receive with HLC `(pt_m, l_m)`:

```
pt' := max(pt, pt_m, physical_clock_now())
if pt' == pt and pt' == pt_m: l := max(l, l_m) + 1
elif pt' == pt:               l := l + 1
elif pt' == pt_m:             l := l_m + 1
else:                         l := 0
pt := pt'
```

The result: HLCs are within a small bounded offset of physical time, and
they encode happens-before. CockroachDB and MongoDB (since 3.6) use
HLCs as their cluster-wide timestamp. The bound is the maximum clock
skew across the cluster; if clocks drift past that, the HLC's wall
portion goes wrong and protocols built on it can violate causality.

### TrueTime: bounded uncertainty as a primitive

Google's Spanner uses **TrueTime**, an API that returns not a timestamp
but an *interval*: `TT.now() = [earliest, latest]`. The implementation
relies on GPS receivers and atomic clocks in every data center; the
interval width (the **uncertainty `ε`**, typically 1–7 ms) is the
maximum possible disagreement between any two TrueTime readers in the
cluster.

Spanner uses this to give linearizable transactions a wall-clock-correlated
timestamp without coordination:

1. At commit, get `s = TT.now().latest`.
2. **Wait** until `TT.now().earliest > s`. (The "commit wait.")
3. Then return.

After the wait, every TrueTime reader in the world is guaranteed to
read a `now()` that is at least `s`. The commit timestamp is now
real-world-meaningful and globally comparable. The cost is the wait —
typically a few ms — and the operational cost of running atomic clocks
in every data center.

Without TrueTime-equivalent infrastructure, you cannot build
"externally consistent" (linearizable across wall-clock-related
operations) transactions. AWS's ClockBound is a similar primitive
(2022); Azure has its own.

### The clock-skew budget

Every replication design has an implicit or explicit **clock-skew
budget** `ε`:

- **For Spanner-style external consistency:** `ε` is the TrueTime
  uncertainty, which becomes the commit-wait cost.
- **For CockroachDB / HLC systems:** `ε` is the maximum clock skew the
  protocol assumes; reads on a node whose HLC is too far ahead are
  refused.
- **For Cassandra LWW:** `ε` is unbounded *by the protocol*. You hope
  clients have synchronized clocks; you lose writes when they don't.
- **For lease-based leadership (Beat 8.5):** `ε` is the maximum clock
  skew the lease grant tolerates; lease lifetimes have to exceed
  `2ε + RTT`.

> **Staff move.** When asked "how does this handle concurrent writes,"
> name the clock mechanism: *"version vectors for concurrency detection,
> HLC for causal ordering with wall-clock correlation, or TrueTime if
> we own the data center."* You have signaled that you know there is
> more than one answer.

---

## Beat 7 — Session guarantees

The bugs in Beat 6 are not a database problem — *the database is
behaving exactly as specified.* The bugs are user-experience problems
caused by a mismatch between what the application promised and what the
database can deliver across replicas. The vocabulary the field uses for
the user-side promises is **session guarantees** (Terry et al., the
Bayou paper, 1994 — Jepsen later canonized the names).

| Guarantee | Plain English | Violated by | Implementation move |
|---|---|---|---|
| **Read-your-writes (RYW)** | "If I wrote it, my next read sees it (or newer)." | Reading from a lagging follower right after writing. | Sticky session to writing region for N seconds; or carry the LSN of your write and block reads until that LSN is applied. |
| **Monotonic reads** | "Reads never go backwards in time." | Different replicas with different lags; client load-balanced across them. | Pin a session to one replica; or carry a "min position seen" token. |
| **Consistent prefix reads** | "If I see B and B caused A, I also see A." | Multi-shard reads where one shard's lag is much greater than another's. | Order-preserving replication per causal group; cross-shard reads via snapshot or causal token. |
| **Bounded staleness** | "What I see is at most T seconds old." | Replicas that fall arbitrarily far behind. | Refuse to serve reads from replicas whose lag exceeds T; route to leader instead. |
| **Linearizable reads** | "I see the most recent write, period." | Anything weaker than read-from-leader-after-quorum-confirmed-leadership. | Read from the leader with a lease, or read via quorum (Raft `ReadIndex`), or read at a committed timestamp (Spanner). |

The hierarchy matters. Linearizability implies all the weaker ones.
Bounded staleness implies RYW with bound T from the writer's own
client. The weakest level — eventual consistency — gives you none of
them, just the promise that if all writes stop, eventually every
replica converges.

### Linearizability, formally

Herlihy and Wing (1990) defined linearizability as the strongest
single-object consistency model. The formal statement:

> An execution is **linearizable** if there exists a total order of all
> operations such that:
>
> 1. The order is consistent with the **real-time order** of
>    non-overlapping operations — if `op A` completed before `op B`
>    started (in wall-clock time), then A precedes B in the total order.
> 2. The total order is a **legal sequential history** of the object —
>    each read returns the value of the most recent preceding write in
>    the order.

The key word is *real-time*. Linearizability is the only consistency
model that respects wall-clock-observable ordering: if you wrote the
value and told a friend over the phone, your friend can read on a
different client and is guaranteed to see your write. **No other
consistency model gives you that.**

This is why linearizability is *expensive*. Implementing it requires
either:

- Reading from the leader after confirming leadership (a quorum check, a
  lease), so the leader knows it is still authoritative.
- Reading at a globally-meaningful timestamp (Spanner's commit-wait).
- Reading from a majority quorum (Raft's `ReadIndex`).

The cheap "read from any replica" is not linearizable for a system with
async replication — that read can return a value from before the most
recent committed write.

### Sequential consistency, the next-weakest sibling

Lamport (1979) defined **sequential consistency** as linearizability
without the real-time constraint. There must exist a total order
consistent with each process's program order, but operations from
different processes can be ordered however the system likes — as long
as everyone agrees on the order.

Sequential is cheaper than linearizable; it is what most modern CPUs
expose for shared memory. In distributed systems it is rarely the
target; either you want full linearizability or you accept causal /
session guarantees.

### Causal consistency, the weakest "feels normal" model

Causal consistency says: **if A → B (A happened before B in the
happens-before relation), then every replica that sees B also sees A.**
Concurrent writes can be seen in any order on different replicas.

Causal is the consistency level CRDTs and many "eventually consistent"
systems converge to in practice. It rules out the *spookiest* anomalies
(seeing a reply to a message you have not seen, seeing a transfer
deposit before the withdrawal) while being implementable without
coordination.

The full hierarchy, weakest to strongest:

```
eventual ⊂ RYW ⊂ monotonic ⊂ consistent prefix ⊂ causal
        ⊂ bounded staleness (orthogonal axis)
        ⊂ sequential
        ⊂ linearizable
        ⊂ strict serializable (linearizable + serializable transactions)
```

### Implementing RYW in practice

The classic three-tier solution:

1. **Sticky to writer.** After a write, keep the user's reads on the
   region/replica that accepted the write for a configurable window
   (often the size of the 99th percentile replication lag plus a safety
   factor). Simple, cheap, fails under failover or region pinning.
2. **Read-your-writes token.** When the leader ACKs, return the WAL
   position (LSN, oplog timestamp, partition offset). The client sends
   it on subsequent reads, and a replica refuses to serve until its
   apply position has reached the token. Stronger guarantee, costs a
   token-shaped round-trip occasionally.
3. **Forward to leader.** For a brief window after a write, route the
   user's reads to the leader. Costs leader read capacity but is
   bulletproof.

In a production system you usually use #1 by default, escalate to #2
for the screens that explicitly show "your last action," and use #3 for
the few flows that absolutely must (e.g., "did my email send?").

### The compound-violation trap

A common interview move is the interviewer asking "okay, but a user
who refreshes from a different device." That breaks the "client" abstraction
above — the second session has no knowledge of the first session's LSN.
The honest answer is **you cannot give multi-session RYW without writing
the write's commit position somewhere both sessions can see**. Server-side
session, user-pinned-to-region, or the read-from-leader fallback.

> **Staff move.** When the interviewer says "what about read-your-writes,"
> answer with three sentences: *"Per-session, we keep the user sticky to
> the writer. For correctness-critical reads we carry the commit token.
> For cross-device, we either pin the user's home region or fall back to
> reading from the leader for that operation."*

---

## Beat 8 — Failover and split-brain

The leader dies. From here, every move is risky.

### The detect-decide-promote-fence-route loop

![Failover loop: detect, decide, fence, promote, route, retry, reattach](assets/replication-from-first-principles/07-failover-loop.svg)

Each arrow is a place to lose data or duplicate it. The two hardest are:

- **Promote → Fence** (not the other way around). If you promote a new
  leader before fencing the old one, both can take writes for a window.
  This is **split-brain**, and writes accepted on both sides cannot be
  reconciled without information loss in a single-leader system.

- **Detection → Decision.** Who decides the leader is dead? If a node
  decides for itself, two healthy halves of a partition will each elect
  a leader. The only safe answer is **a quorum-based decision** — Raft,
  ZooKeeper, etcd, or a hosted control plane backed by one of these. A
  decision by a single observer is a decision to accept split-brain.

### The data-loss window

The position of the leader's log at the moment of failure, *minus* the
position the new leader had replicated, equals the **data-loss window**
(RPO realized). Async replication with 30 seconds of typical lag is a
30-second RPO under failover. Sync replication is 0. Semi-sync is 0 for
AZ failures and equal to async lag for region failures.

**The unacknowledged writes are the worst case.** A client whose write
was in flight at the moment of failure gets a connection error and
retries. If the original write was lost in the lag gap, the retry is
the only copy. If the original write actually made it and the retry
succeeds too, you have a duplicate. This is why every retry-safe
operation must be **idempotent**, and why every write that must not
duplicate carries an **idempotency key** that the application checks
before applying.

### Fencing tokens

When a node is promoted, it gets a **fencing token** — a
monotonically-increasing number representing this generation of
leadership. Every downstream system that the leader writes to (storage,
locks, dependent services) refuses operations with a token older than
the highest one it has seen.

If the old leader wakes up from a network partition believing it is
still the leader and tries to write, its writes carry the *old* token,
get rejected, and the corruption never happens. Without a fencing
token, an old leader returning is the most dangerous animal in
distributed systems.

> **Staff move.** Whenever you say "failover," immediately say "fenced
> by a generation token." Interviewers grade this.

### What clients see during failover

- **Connection errors.** The leader's connection dies; clients see
  resets. Their job is to retry with backoff.
- **Stale connection cache.** A client's DNS lookup or service-discovery
  cache may still resolve to the old leader for the cache TTL. The
  new-leader handover is not complete until those caches expire or are
  invalidated.
- **A brief read-only window.** Quorum-based systems may briefly serve
  reads only while the new leader establishes itself. Honest answer:
  "writes are unavailable for 10–30 seconds during failover" is the
  number that goes in the SLO.

---

## Beat 8.5 — Leader leases under clock skew

Fencing tokens (Beat 8) prevent split-brain *at the storage layer* —
any operation tagged with the old generation gets rejected. But the
leader still has to *know* it is the leader before doing leader-only
reads (linearizable reads from the leader without a quorum check on
every read). The mechanism is a **leader lease**.

### Why leases exist

A naive leader reads its own state and replies. But if the leader has
been silently deposed — partitioned away from the quorum that elected
a successor — its local state is stale, and its read returns a stale
value. This is the "stale leader" anomaly.

The fix is either:

- **Read via quorum on every read.** Confirm leadership by contacting a
  majority before answering. Safe but pays a quorum-RTT per read.
- **Hold a time-bounded lease.** The leader, when elected, gets a lease
  valid for `T` seconds. While the lease is valid, the leader can serve
  reads from its local state without quorum confirmation. When the
  lease expires, the leader stops serving until it renews.

Leases are why etcd, ZooKeeper, Chubby, Spanner, and CockroachDB can all
serve linearizable reads without paying a quorum round-trip per read.

### The lease lifetime inequality

A lease is correct only if no two leaders can simultaneously believe
they hold a valid lease for the same key/range. With clocks that have
bounded skew `ε`, and a lease grant that takes RTT `r` to propagate
to the leader, the safe inequality is:

```
lease_lifetime ≥ 2ε + r + safety_margin
```

Reasoning: the lease grant message says "you are leader until time T,
according to the granter's clock." The leader's clock could be ahead by
`ε` (the leader thinks it is later than it really is); the granter's
clock could be behind by `ε`. To be safe, the leader stops serving
strictly before its clock reads `T - ε`, and the granter does not give
the same lease to anyone else until *its* clock reads `T + ε`. That
window — `2ε + r` plus a safety margin — is the minimum lease lifetime.

Real numbers:

- **In a data center with PTP-synced clocks (`ε ≈ 100 µs`) and 1 ms RTT:**
  lease lifetime can be ~10 ms safely. Renew every few ms.
- **In a data center with NTP-only clocks (`ε ≈ 10 ms`) and 1 ms RTT:**
  lease lifetime must be ~50–100 ms. Renew every ~30 ms.
- **Cross-region (`ε ≈ 10 ms`, RTT 50–100 ms):** lease lifetime must be
  several hundred ms. This is why cross-region single-leader pays
  hard.

### Lease vs token: the two-mechanism defense

A production system uses **both**:

- **Leases** prevent a stale leader from serving reads. They are a
  *liveness* mechanism — the leader self-checks before serving.
- **Fencing tokens** prevent a stale leader from doing damage if the
  lease check fails (clock jumped, lease miscalculated). They are a
  *safety* mechanism — the downstream rejects the operation.

Use leases for performance (skip the quorum read), but never trust
leases as your only line of defense. If the leader's clock jumps
forward during a GC pause or VM snapshot, its lease check fires "still
valid" incorrectly, and only the fencing token catches the resulting
zombie write at the storage layer.

### Chubby's lease-and-grace-period pattern

Google's Chubby paper (2006) describes a refinement: when a lease is
about to expire and the leader has not yet received a renewal, it
enters a **grace period** — it stops serving reads but holds onto the
lease "name" for a grace window before relinquishing. This lets a
delayed renewal still succeed without re-electing a leader.

The pattern is everywhere. It is what makes lease-based protocols
resilient to transient delays. Real implementations:

- **etcd lease** TTLs default to 60 s, with `KeepAlive` heartbeats
  every 1/3 TTL.
- **Spanner** TrueTime-bounded leases of 10 s, with continuous
  extension while the leader is healthy.
- **CockroachDB** range leases of 9 s with epoch-based variants for
  large clusters.

### Why a partitioned-out leader is the worst animal

Without a lease, a partitioned-out old leader keeps serving stale reads
indefinitely (writes get fenced by the token, but reads happen locally
and are not). Clients on the leader's side of the partition see a
consistent but **stale** state — a different kind of split-brain.

With a lease, the old leader stops serving when its lease expires. If
the new leader cannot be elected (no quorum), the system goes
*unavailable* on the stale side, which is the correct safety choice. CP
under partition.

> **Staff move.** When asked "how do you do linearizable reads without
> paying a quorum-RTT?" — answer *"leader lease, with the lease
> lifetime bounded below by twice the clock skew plus the grant RTT,
> and fencing tokens at the storage layer to catch the case where the
> lease math is wrong."*

---

## Beat 9 — Multi-leader

You go multi-leader when two forces make single-leader untenable:

1. **Latency.** Users on two continents both write often, and the
   cross-continental round-trip for every write is intolerable.
2. **Offline / disconnected operation.** Mobile apps, collaborative
   editors, devices that work without a network and reconcile later.

If those forces are absent, do not pick multi-leader. It is the most
operationally expensive of the three families and it solves a problem
you might not have.

### The topology decision

![Three multi-leader topologies: star, ring, all-to-all](assets/replication-from-first-principles/08-multi-leader-topologies.svg)

- **Star.** Simple, has a single point of failure (the hub) and the
  highest hop count for non-hub-to-non-hub writes.
- **Ring.** Simple, has a chain length that grows linearly; a single
  node failure breaks the ring.
- **All-to-all.** Most resilient and the easiest to reason about for
  conflict propagation, but expensive at scale (n² connections).

For two or three regions, all-to-all is usually right. For more, the
operational complexity dominates and you should ask whether multi-leader
is still the right family at all.

### The unavoidable cost

In single-leader, two concurrent writes to the same key are resolved
*before* the ACK by the leader picking one. In multi-leader, two
concurrent writes to the same key can both be ACK'd in different
regions before either knows about the other. The cost has been deferred
— it has not been removed. Beat 10 is about paying it.

> **Common mistake.** "We're multi-leader, so we have higher write
> availability." You have higher *acceptance* — both leaders take the
> write. Whether the system *converges to the right value* depends
> entirely on the conflict-resolution discipline, which is now an
> application-level problem.

---

## Beat 10 — Conflict detection and resolution

Two writes conflict when **neither one happened before the other**. The
question splits in two:

1. **How do we detect that two writes conflict?**
2. **What do we do when we detect a conflict?**

### Detection

To detect "X happened before Y," you need an ordering primitive.
Choices:

- **Wall-clock timestamps.** Cheap but unreliable across machines
  because clocks drift. *"It is impossible to have a correct
  last-writer-wins by wall clock without a clock-synchronization story
  whose worst-case skew you can quote."* (TrueTime, NTP with PTP,
  ClockBound.)
- **Logical clocks (Lamport timestamps).** A scalar per process that
  bumps on every event and on every received message. Gives a total
  order consistent with causality but cannot distinguish "A caused B"
  from "A and B are concurrent."
- **Version vectors.** A map per object of `{node_id → counter}`. On a
  write at node N, bump N's counter. On a merge, take the
  element-wise max. Comparison rules:
  - `A < B` if `A[i] ≤ B[i]` for every i and at least one is strictly less. → B is newer; B wins.
  - `A == B` → same version.
  - **Neither holds** → A and B are concurrent. Conflict.

Version vectors are the only mechanism that **reliably distinguishes
concurrent writes from causally-ordered writes**. Lamport timestamps
order everything but lose the concurrency information; wall clocks
order based on a lie.

### Example: the cart that never loses items

A classic Dynamo example. Alice's cart is `{milk}` on node N1. She
adds eggs on N1 → `{milk, eggs}, vv=[N1:2]`. Concurrently her partner
adds bread via mobile, which hits N2 → `{milk, bread}, vv=[N1:1, N2:1]`.

When the two versions reach the same replica, the version vectors are
*incomparable*: `N1:2` vs `N1:1` (so first dominates on N1), but the
second has `N2:1` that the first lacks. Conclusion: **concurrent
writes**.

LWW would silently drop one. Dynamo instead keeps both as siblings and
the application — `merge` for a shopping cart is *union* — resolves
them to `{milk, eggs, bread}`. The user never loses anything. This is
the famous Dynamo behavior and the original motivating example.

### Resolution strategies

| Strategy | Idea | When it works | When it betrays you |
|---|---|---|---|
| **Last writer wins (LWW)** | Pick the version with the largest timestamp. | When losing the loser is genuinely fine (caches, telemetry, view counts). | Anywhere money, inventory, or user intent is at stake — silently destroys writes. |
| **Application merge** | Return siblings to the application; it computes the union/merge. | Carts, sets, append-only collections, sometimes counters. | Application authors who don't know they're supposed to merge — and you get LWW by accident. |
| **CRDTs (conflict-free replicated data types)** | Choose data structures whose merge is mathematically commutative, associative, idempotent. | Counters (G-Counter, PN-Counter), sets (OR-Set, LWW-Set), text (Yjs, Automerge), maps. | Constraints that can't be expressed commutatively (uniqueness, bounded resources). |
| **Manual reconciliation** | Surface conflicts to a human. | Source-controlled files (`git merge`), document collaboration. | Anything user-facing in real-time. |
| **Avoidance (single-owner)** | Make sure two replicas never write to the same key — partition ownership instead. | Most production multi-region systems with per-tenant or per-shard ownership. | Operations that genuinely span owners (cross-account transfer). |

> **Staff move.** When the interviewer asks how you resolve conflicts in a
> multi-leader design, do not say "LWW." Say *"the data shape dictates the
> resolution. Counters get CRDTs. Sets get OR-Sets. Records that
> represent intent (orders, payments) get single-owner so we never
> reconcile. LWW only for things where losing the loser is actually
> fine."*

### Why CRDTs actually converge: the algebra

A CRDT is not magic. It is a data structure whose state forms a
**join-semilattice** — a partially-ordered set where every two elements
have a unique least upper bound (their **join**, `⊔`). The merge
function is the join.

Three properties of `⊔` make the convergence work:

1. **Commutativity.** `a ⊔ b = b ⊔ a` — the order replicas merge in does
   not matter.
2. **Associativity.** `(a ⊔ b) ⊔ c = a ⊔ (b ⊔ c)` — grouping does not
   matter.
3. **Idempotence.** `a ⊔ a = a` — re-applying the same update is a
   no-op.

A function with all three is "ACI": it can be applied any number of
times, in any order, with the same final result. **If every update on
every replica is an ACI operation on a join-semilattice, replicas
converge — without coordination, without conflict resolution, without
ordering.** This is the *Strong Eventual Consistency* theorem (Shapiro
et al., 2011).

Concrete examples of the lattice:

- **G-Counter (grow-only counter).** State = vector `{node → count}`.
  Update increments the local node's count. Merge takes element-wise
  max. The lattice order: `v1 ≤ v2` iff `v1[i] ≤ v2[i]` for every i.
- **OR-Set (observed-remove set).** Each element carries a unique tag.
  Add appends a tag. Remove records which tags to remove. Merge unions
  the add-sets and union the remove-sets, then computes (adds −
  removes). The lattice order: `s1 ≤ s2` iff `s1.adds ⊆ s2.adds` and
  `s1.removes ⊆ s2.removes`.
- **LWW-Register.** State = `(value, timestamp)`. Merge picks the
  higher timestamp. The lattice order: lexicographic on `(timestamp,
  value)`. (This is the rare CRDT that does *destroy* concurrent
  writes — LWW-Register has the same loss properties as Cassandra
  LWW.)

The catch: **not every data type has a useful CRDT representation.**
Constraints like uniqueness, balance ≥ 0, or "exactly one of these"
cannot be expressed in a commutative merge. This is why account
balances are never CRDTs — overdraft prevention requires coordination.

### The CALM theorem

Hellerstein and Alvaro's *CALM* (Consistency As Logical Monotonicity,
2010) gives the precise condition for when a program can be made
coordination-free:

> A distributed program can be implemented without coordination if and
> only if it is **monotonic** — its output only grows (in some lattice
> sense) as inputs are added.

Monotonic operations: union, max, set membership, append. Non-monotonic
operations: deletion (without tombstones), aggregation that emits a
final answer, "is the set empty?". Any non-monotonic step in a program
is a place that must coordinate.

In practice this tells you: **anything append-only can be eventually
consistent; anything that subtracts, locks, or finalizes must
coordinate at some boundary.** This is the deep "why" behind
event-sourced architectures, immutable logs, and append-only ledgers —
they are the data shapes that the math says can scale without
coordination.

### Cassandra's honest LWW

Cassandra writes carry a client-provided (or server-default) microsecond
timestamp and resolves conflicts by **picking the cell with the higher
timestamp, per column**. There is no version vector. There are no
siblings. There is no merge. This is fast, simple, and **silently
destroys writes** when two clients race on the same column with
unsynchronized clocks. The defense is to use Cassandra's lightweight
transactions (Paxos under the hood) for writes that cannot tolerate
loss — and to know that LWT is roughly 4× slower than a normal write.
This is the trade.

---

## Beat 11 — Leaderless replication

Drop the leader entirely. Every replica is equal. The client (or a
coordinator acting on its behalf) writes to N replicas and reads from
N replicas. This is the Dynamo model, popularized by Cassandra, Riak,
and others; the original paper from Amazon is the reference text.

### The N / W / R triple

For each key:
- **N** = number of replicas (typically 3).
- **W** = number of replicas that must ACK a write before the client
  considers it durable.
- **R** = number of replicas the client reads from per query.

The client (or coordinator) sends the write to all N. It returns as
soon as W of them have ACK'd. It sends reads to all N (or to R of
them) and returns as soon as R have responded.

![Leaderless quorum: N=3, W=2, R=2, overlap on one node guarantees freshness](assets/replication-from-first-principles/09-leaderless-quorum.svg)

### The freshness guarantee

If `R + W > N`, every read set and every write set overlap in at least
one node. That node has the latest write. The client compares the
versions it receives and picks the freshest. Therefore: **every read
sees the latest acknowledged write.**

Common configurations:

| N | W | R | Behavior |
|---|---|---|---|
| 3 | 2 | 2 | Default; survives 1 node loss; freshness guaranteed |
| 3 | 3 | 1 | Cheap reads, expensive writes; no node loss tolerated for writes |
| 3 | 1 | 3 | Cheap writes, expensive reads; no node loss tolerated for reads |
| 5 | 3 | 3 | Survives 2 node losses with freshness |
| 3 | 1 | 1 | Fast everything, no freshness guarantee at all (pure eventual) |

This is what Cassandra means by `consistency = QUORUM` (W = R = ⌈N/2⌉+1)
and what DynamoDB exposes through `ConsistentRead = true`.

### What you actually buy

- **No leader to fail over.** A node dying is just "one of N is gone";
  the cluster continues. There is no detect-promote-fence-route loop.
- **Reads can be served by any replica.** Excellent for scale-out reads.
- **Tunable consistency.** Per query, you can dial W and R to trade
  latency for freshness.
- **No clean order across keys.** There is no single log of "what
  happened next"; ordering is per-key and only via version vectors.

The thing you do not get is **a transactional view of multiple keys**.
Multi-key atomicity is not in the model — that is one of the things you
gave up when you dropped the leader.

> **Production voice.** *"We're using Cassandra at QUORUM."* OK, but
> across data centers? `QUORUM` crosses DCs and pays the latency on
> every read. What you almost always actually want is `LOCAL_QUORUM`,
> which is QUORUM within the local DC and eventual to remote DCs. The
> trade is that a failed DC may take an unbounded time for its writes
> to be visible elsewhere — which is exactly what you wanted in the
> first place.

---

## Beat 11.5 — Chain replication and CRAQ

There is a third replication topology that does not get the airtime
single-leader and leaderless do, and it is what actually runs inside
several heavyweight production systems (Microsoft Azure Storage, parts
of the FaunaDB engine, AWS S3 internals, and many object-storage
implementations). It is **chain replication**, introduced by van Renesse
and Schneider (2004), and refined as CRAQ (Terrace and Freedman, 2009).

### The chain

Lay the N replicas out in a linear chain: `head → middle → ... → tail`.

- **Writes go to the head.** The head applies the write locally, then
  forwards to its successor. Each replica applies and forwards. When
  the tail applies, the tail ACKs back up the chain (or directly to
  the client).
- **Reads go to the tail.** Only the tail.

![Chain replication: writes flow head to tail, reads served by tail](assets/replication-from-first-principles/11-chain-replication.svg)

### Why this is interesting

The single-tail-reads design gives you **strong consistency without a
consensus-style quorum on every read**. Two facts about the protocol
make it work:

1. **Writes are linearized at the head**, and they are applied at every
   replica in chain order. The tail is the last to apply, so the
   tail's state lags but is a *prefix* of every other replica.
2. **Reads at the tail return only writes that have been applied at
   every replica** — i.e., committed everywhere. There is no
   "uncommitted state visible at the tail." Reads are linearizable
   without a quorum round-trip.

Compare to single-leader with a follower-read: the follower might be
behind, returning stale data. Compare to quorum reads: every read pays
N/2 nodes worth of RTT. Chain replication gives you a single-node read
(at the tail) with linearizability.

The cost: **write latency is the sum of all hop latencies**, end to
end. With N=3 replicas in one rack, that is ~3× a single fsync RTT.
With N=3 across regions, it would be intolerable. Chain replication
shines when the chain is *short* and *local*, exactly the topology
used inside a single data center for object-storage layers.

### Failure handling

If a middle replica dies, the chain reconfigures: splice it out, the
predecessor's successor pointer points at what used to be the dead
node's successor. A configuration service (often a Paxos/Raft group)
manages chain membership; it does not handle every write, just
reconfiguration events.

If the head dies, the successor is promoted to head and the
configuration service updates the client routing.
If the tail dies, the predecessor becomes the new tail.

The configuration service is the consensus dependency — chain
replication does not eliminate consensus, it *moves* it from the
data-path to the control-path. This is the same move Kafka makes:
consensus on metadata (ZooKeeper / KRaft) but not on every produce.

### CRAQ: reads at any replica, still linearizable

CRAQ (*Chain Replication with Apportioned Queries*) extends chain
replication to allow **reads at any replica** while preserving
linearizability:

- Each replica tracks, per object, whether the latest applied version
  is *clean* (committed) or *dirty* (not yet committed downstream).
- A read on a clean version returns it immediately (any replica).
- A read on a dirty version asks the tail "what version is committed?"
  and returns that.

The cost goes from N node-rtts for every read to *1 node-rtt for clean
reads* and *2 node-rtts for dirty reads* — and writes are rarely
contended in object-storage workloads, so most reads are clean.

CRAQ is the trick that makes single-rack chain replication serve
heavy read traffic. Combined with erasure coding (Beat 12.5), it is
the spine of modern object storage.

### Where you see it in the wild

- **Microsoft Azure Storage** (Calder et al., 2011) — stream layer uses
  chain replication; the storage account layer uses a single-leader
  pattern on top.
- **FaunaDB** — Calvin-style transactions over a chain-replicated log.
- **AWS S3** — public details limited, but the storage layer behaves
  consistent with chain-replicated coding groups.
- **Object storage research systems** — Ceph's CRUSH placement is
  different, but the durable-ack mechanics in primary-copy mode echo
  chain replication.

> **Staff move.** When asked "how would you build a highly-available
> object store?" and you have spare time after the basics, mention
> *"chain replication or CRAQ at the storage layer, with erasure
> coding for large objects."* This is the answer that lands at the
> staff level.

---

## Beat 12 — Quorums and their limits

`R + W > N` is necessary. It is not sufficient. The classic Dynamo paper
spells out the holes; the Jepsen analyses of Cassandra and Riak exhibit
them in real clusters.

### Hole 1: sloppy quorum

When a network partition makes some of the N replicas unreachable, the
coordinator has a choice:

- **Strict quorum.** Refuse the write. Available only if W of the
  designated N are reachable.
- **Sloppy quorum.** Accept the write onto *any* W reachable nodes,
  including nodes that are not part of the designated N for that key.
  The write is *durable* (it is on W nodes) but it is *on the wrong
  nodes* — a reader at the designated R nodes may not see it because
  the write does not live there yet.

Sloppy quorum + hinted handoff (Beat 13) trades **freshness** for
**availability under partition**. Cassandra and Riak default to sloppy.
DynamoDB does not expose the knob but behaves similarly internally.

The consequence: under a partition, even with `R + W > N`, **you can
read a value, then read it again, and see different things**. The
quorum guarantee assumed the writes landed at the *designated* nodes.

### Hole 2: concurrent writes

Two clients write to the same key at the same time. Both reach W
replicas. Both succeed. Now every replica has *two* values for the key,
neither of which dominates the other in the version vector. A
subsequent read sees siblings.

The system did not violate `R + W > N`. It just discovered that the
guarantee is "you see the latest *acknowledged* write" — and when two
writes are acknowledged concurrently, "latest" is no longer a single
value.

The application has to merge. Or the writes had to be guarded by a
compare-and-set (CAS / lightweight transaction) that serializes them.

### Hole 3: read-your-writes under leaderless

Even with `R + W > N`, a client cannot generally guarantee its own
RYW unless it remembers the version it wrote and supplies it on the
read. Without that, a client may write to nodes `{A, B}` (W = 2) and
read from nodes `{B, C}` (R = 2) — there is overlap at B, which sees
the latest version, but if B is slow during the read and C answers
first, the client may see the older value before B replies. Different
systems implement different shortcuts for client-side RYW; the
abstract guarantee does not give it to you.

### Hole 4: monotonic reads

A client reads `v=2` from one replica, then reads `v=1` from a different
replica. Quorum says "at least one replica saw v=2," but it doesn't say
*all* replicas have seen it. Read-from-one is allowed to see an older
state than read-from-quorum. Defenses: monotonic-read tokens or
pinning the session to a replica.

### When `R + W > N` is wrong by design

If you pick `R = W = 1, N = 3` for performance, you have agreed to
eventual consistency and you do not get freshness. Every read is allowed
to be arbitrarily stale. This is fine if your data tolerates it (view
counters, leaderboards, "online status indicators"); it is a disaster
if it does not.

> **Staff move.** When asked "is `R + W > N` enough to guarantee
> consistency," say *"It guarantees that some read replica saw the
> latest acknowledged write, assuming strict quorum and no concurrent
> writes to the same key. In production we run sloppy quorums and we
> see concurrent writes; the guarantee in practice is freshness-eventual,
> not linearizable."*

---

## Beat 12.5 — Durability math and erasure coding

Replication is *the* tool for durability, but there is math behind how
much durability you get for how many copies — and a second tool
(erasure coding) that buys more durability per byte of disk for the
right workload. Staff-level answers quote numbers.

### The probability of data loss

Model each replica as a disk with mean time between failures `MTBF`
and mean time to repair `MTTR`. The fraction of time a replica is
unavailable is approximately `MTTR / MTBF`.

For `N` independent replicas, the probability that **all N are
simultaneously unavailable** is approximately `(MTTR / MTBF)^N`. For
a single object stored on those N replicas, that is the per-year
probability of data loss in the simple "lose all copies" model.

Real numbers (commodity disk):

- `MTBF` ≈ 1.5 million hours (~170 years per disk, the manufacturer
  spec; real-world is ~2× worse, but use spec for the order-of-magnitude).
- `MTTR` ≈ 4 hours (auto-replacement and rebuild from base backup).
- Per-replica unavailability: `4 / 1.5e6 = 2.7e-6`.

For N = 3:

- Probability all three are simultaneously down: `(2.7e-6)^3 = 2e-17`.
- Annualized: multiply by 8760 hours/year ≈ `1.7e-13` per object per
  year.

That is "13 nines" of *per-object* durability per year — wildly more
than the marketed "eleven nines" of S3, which is closer to the real
number once you factor in **correlated failures** (rack, AZ, power,
network) and the fact that disk failures are not independent.

### Correlated failures break the math

The model above assumes independent failures. Real failures cluster:

- A rack of disks shares a power supply.
- An AZ shares a building, a generator, a network.
- A region shares a control plane.
- A bad firmware push can break a whole vendor's fleet.

The fix is **placement diversity**: spread replicas across racks, AZs,
power domains, network domains. The marketed "11 nines" of S3 reflects
multi-AZ placement and erasure coding, plus correlation-aware repair —
not the naive replication math.

A useful rule: **N copies bought without diversity gives you log(N)
worth of independent failure tolerance, not N.** If three replicas
share a rack, the probability of "all three down" is closer to the
probability of "rack power outage" than to `(per-disk)^3`.

### Replication factor economics

Three replicas (N=3) is the universal default because:

- **N=2 has no quorum.** Any single failure means you cannot vote a
  majority. The remaining replica is the only source of truth and one
  more failure is data loss. No production OLTP runs at N=2.
- **N=3 survives one failure** with a majority of 2. Repair restores
  N=3 within hours.
- **N=5 survives two failures** with a majority of 3. Used for systems
  that need consensus to survive two simultaneous failures (etcd in
  large fleets, Spanner, CockroachDB sensitive ranges).

The storage cost is linear: N=3 costs 3× the data size. N=5 costs 5×.
For warm-data workloads, this is the dominant infra cost.

### Erasure coding: durability per byte

Erasure coding stores `k` data blocks and `m` parity blocks (total
`n = k + m`) such that any `k` of the `n` blocks reconstruct the
original. Reed-Solomon codes are the most common.

The trade vs replication:

| Scheme | Storage overhead | Failures tolerated | Read cost | Write cost |
|---|---|---|---|---|
| 3× replication (N=3) | 200% | 2 | 1 block | 3 blocks |
| EC(6,3) — 6 data + 3 parity | 50% | 3 | 1 block (k from any 6 of 9) | 9 blocks |
| EC(10,4) — 10 + 4 | 40% | 4 | 1 block | 14 blocks |
| EC(14,4) — used at Backblaze | 28.5% | 4 | 1 block | 18 blocks |

The win: **same or better failure tolerance at a fraction of the
storage cost**.

The cost:

1. **Reads are cheap in the common case** (read the data blocks; no
   reconstruction). Reads are expensive when a data block is missing —
   you have to fetch `k` blocks from the surviving set and recompute.
2. **Writes are amplified**: every byte stored requires writing all
   `n = k + m` chunks. EC is **not** cheap to write.
3. **Small objects pay overhead**: a 4 KB object encoded as EC(10,4)
   creates 14 sub-objects of 0.4 KB each. The per-object metadata cost
   destroys the savings. EC is for **large objects** (>1 MB,
   typically).
4. **Repair is expensive**: rebuilding a lost block requires reading
   `k` blocks from the survivors. For EC(10,4), losing one disk
   triggers 10× read amplification across the cluster during repair.

### Where each scheme wins

- **Replication (N=3 or N=5).** OLTP databases, small mutable objects,
  hot read paths, anything that needs serializable transactions or
  per-object quorums. Latency matters more than storage cost.
- **Erasure coding.** Cold-to-warm large-object stores (S3, Azure
  Blob, Ceph for archive, HDFS for analytics). Storage cost dominates;
  read latency is acceptable; objects are large enough to amortize.

S3 uses both: small/hot objects replicated, large/cold objects erasure
coded. The marketing claim "eleven nines" applies to the combination.

### LRC and modern variants

Plain Reed-Solomon EC(10,4) repairs a single lost block by reading 10
others — bandwidth-painful at scale. **Locally Reconstructable Codes**
(LRC, Microsoft 2012; Facebook's variant 2014) add small local-parity
blocks so single-block recovery reads fewer blocks (e.g., 5 instead of
10). Storage overhead goes up slightly; repair bandwidth goes down by
a factor of 2–4×. This is what Azure Storage and Hadoop EC actually
run.

### What this means for your design

Quote durability with the assumptions:

- *"Three replicas across three AZs, MTTR under 4 hours: ~10 nines
  per object per year, before correlated failures."*
- *"Erasure-coded EC(10,4) across three AZs for large objects: ~11
  nines with smaller storage footprint."*
- *"Multi-region replication adds another nine or two by surviving
  region-loss."*

The interviewer is not checking your arithmetic. They are checking
whether you know **the math behind the marketing claim is the product
of replica diversity, repair speed, and the coding scheme** — not just
"we use 3 copies."

> **Staff move.** When durability comes up, say *"we get our nines
> from replica count, placement diversity, repair speed, and erasure
> coding for cold data. The marketed number is the product, not any
> one of them."* You have just signaled that you know the marketing
> number is a composite, not a single mechanism.

---

## Beat 13 — Read repair, anti-entropy, hinted handoff

A leaderless cluster has no leader to "push" the right state to a stale
replica. Instead it has three convergence mechanisms that, together,
make the cluster heal itself.

### Read repair (foreground)

When a client reads from R replicas and notices that some of them
returned an older version than others, the coordinator writes the
newest version back to the stale ones before returning to the client.

- **Pros.** Cheap (you already paid for the read). Hot data converges
  fast.
- **Cons.** Cold data — keys that are never read — never converges by
  this mechanism alone.

### Anti-entropy (background)

A scheduled background process compares replicas pairwise and ships the
differences. To avoid comparing every key, the system maintains a
**Merkle tree** over the keyspace: each node's children hash the
combined hashes of their children. Two replicas walk their trees in
parallel; wherever the hashes match, the subtrees are identical and can
be skipped. Wherever they differ, they descend and exchange only the
keys in the differing range.

This is also what powers efficient state diffs in systems like Cassandra
(repair), DynamoDB internal layer, distributed file systems, and even
Git's pack format. F15 in the curriculum sits here.

![Merkle-tree anti-entropy: descend only differing subtrees, exchange only differing keys](assets/replication-from-first-principles/10-merkle-anti-entropy.svg)

Anti-entropy is the safety net. Cassandra recommends running `nodetool
repair` on a schedule (weekly is a common default). Skipping it means
that quietly forgotten writes pile up — a classic source of "data that
came back from the dead."

### Hinted handoff (during partitions)

A node N1 is unreachable; the coordinator's write was supposed to go
there but couldn't. Instead the coordinator writes a **hint** on a
neighbor — "here is the write for N1, please deliver it when N1 is
back." When N1 returns, the neighbor replays the queue.

- **Pros.** Sustains availability under transient partitions. Writes
  don't fail just because one node is unreachable.
- **Cons.** The hint queue is itself fragile: if the neighbor crashes
  before replay, the hint can be lost; if N1 stays down past the hint
  TTL, the hint expires and the write is gone. Cassandra's
  `max_hint_window` defaults to a few hours.

Hinted handoff is what makes sloppy quorum tenable in practice. It
trades a small chance of write loss for a large gain in availability.

### How they compose

| Mechanism | Triggers | Coverage | Cost |
|---|---|---|---|
| **Read repair** | On every read with disagreement | Only hot keys | Cheap (piggybacks reads) |
| **Anti-entropy / repair** | Scheduled background scan | Everything | Expensive (full Merkle walk) |
| **Hinted handoff** | On write to an unreachable node | Writes during partitions | Cheap per-hint, fragile in aggregate |

A cluster needs all three. Read repair alone misses cold data;
anti-entropy alone is too slow for hot data; hinted handoff alone loses
data when the hint holder dies. The combination is what makes a
leaderless cluster "eventually consistent" in the not-too-eventual
sense.

---

## Beat 13.5 — Reconfiguration and membership change

Static clusters do not exist in real life. Replicas die and are
replaced, capacity grows, regions are added, replication factor
changes. Every replication protocol has a **reconfiguration** problem
that is often harder than the steady-state replication itself.

### Why reconfiguration is hard

The naive change ("add a new replica to the set") has a window in
which different participants disagree about who is in the set. During
that window, a write committed by the *old* majority may not include a
*new* member; a write committed by the *new* majority may not include
an *old* member. **Two majorities that do not intersect mean two
committed conflicting writes** — a safety violation.

Concretely: if cluster `{A, B, C}` reconfigures to `{B, C, D}`, the
old majority `{A, B}` and the new majority `{C, D}` have empty
intersection. A leader elected by `{A, B}` and a leader elected by
`{C, D}` could each commit a write claiming to be the latest. Split
brain via reconfiguration.

### Single-step membership change (the naive trap)

Some protocols allow single-step changes: "atomically replace `{A, B,
C}` with `{B, C, D}`." Implementing this *correctly* requires extra
care — typically the change itself goes through consensus as a special
log entry, but applying it transitions every replica's "current
configuration" at the same log position. Raft's original paper
described this; it requires the configuration change to be a log
entry that, when committed, immediately takes effect for everyone.

The subtle bug is that a node that has not seen the configuration log
entry yet still thinks the old configuration is current, and may
participate in a vote with the old quorum rules. Done carelessly, this
violates safety.

### Joint consensus (Raft's safe path)

Raft's official approach is **joint consensus**: a two-step transition
through a configuration that requires a majority of *both* the old set
*and* the new set to commit anything.

Step 1: log a `C_old,new` entry. Once committed, decisions require
joint majority. The two sets necessarily intersect (because any
majority of `C_old,new` must include a majority of `C_old` *and* a
majority of `C_new`).

Step 2: log a `C_new` entry. Once committed, the old set is
discharged. The cluster is now in `C_new` only.

During the transition, the cluster is *more conservative*, not less.
Writes still commit; they just need a quorum from both sides. This is
the only safe approach for arbitrary membership changes.

### Adding a learner (non-voting) replica

A useful pattern: add a new replica as a **learner** first. Learners
receive the log but do not vote. They cannot affect quorum decisions
while they catch up.

Once the learner has caught up to within `N` entries of the leader,
promote it to a voting member via a real configuration change. This
splits "catching up" (cheap, no protocol involvement) from "joining
the quorum" (which has to go through joint consensus).

etcd, Raft variants, CockroachDB, and TiKV all use the learner +
promotion pattern. It is the only sane way to add capacity without
disrupting the cluster.

### Replication factor changes

Changing `N` from 3 to 5 is a more invasive variant of membership
change:

- **N=3 → N=5.** Add two new learners, catch them up, promote both via
  joint consensus. New replicas must be placed in different failure
  domains than existing ones for the durability math to actually
  improve.
- **N=5 → N=3.** Demote two members to learners, then drop them. The
  cluster's failure tolerance drops *immediately* when you demote;
  plan accordingly.

A common production mistake: increasing `N` "for safety" without
checking placement diversity. Three replicas in three AZs is more
durable than five replicas in two AZs, because the failure domain that
matters is the AZ.

### Rebalancing under sharded replication

In a sharded system (Cassandra, DynamoDB, MongoDB sharded, CockroachDB),
adding a new physical node means **moving shards** so the cluster is
balanced. The move has three phases:

1. **Stream the shard's current data** to the new node. The shard is
   still read-write on the old node during streaming.
2. **Catch up the tail** — replicate writes that arrived during
   streaming.
3. **Switch ownership** atomically. The new node becomes the
   authoritative replica; the old one steps down (or remains as a
   secondary).

The "switch ownership" step is itself a small reconfiguration. It has
to be coordinated across the affected replicas and the routing layer.
Done sloppily, you get a window where neither the old nor the new node
is sure who is authoritative, and writes race or vanish.

Cassandra's `nodetool move` and DynamoDB's auto-split machinery
implement this; the speed of "switch ownership" is the main reason
why "I'm adding a node to my Cassandra cluster" can take hours during
which performance is degraded.

### Bootstrap from snapshot + log

A new replica catching up from scratch can take a long time if it has
to replay every log entry from the start of the system. The standard
optimization is **snapshot + tail**:

1. The new replica fetches a snapshot of the state as of log position
   `L_s` from a peer.
2. The new replica then streams log entries from `L_s` onward.

The snapshot is what Raft calls a "log snapshot" and Postgres calls a
"base backup." The protocol must allow log truncation before `L_s` on
the existing replicas (else the log grows forever), which requires a
coordinated snapshot mechanism across the cluster.

The two operational risks:

- **Snapshot age vs log retention.** If the snapshot is older than the
  log retention window, the streaming step can fail. Snapshots must
  be taken often enough that the tail-replay is bounded.
- **Snapshot transfer bandwidth.** A 1 TB snapshot at 1 Gbps takes ~2.5
  hours. During that window the cluster is at N-1.

### The reconfiguration availability window

Every reconfiguration has an availability cost that needs to go in the
SLO:

| Operation | Typical duration | Capacity during op |
|---|---|---|
| Add learner, promote | minutes to hours | full (learner doesn't vote until promoted) |
| Joint-consensus voting change | seconds | full (more conservative quorum) |
| Drop replica | seconds | reduced failure tolerance |
| Rebalance shard to new node | hours | reduced for that shard |
| Replication factor change | hours per added replica | full |
| Full snapshot rebuild | hours to days | N-1 |

A staff design includes a sentence like: *"adding a node takes ~4 hours
of background streaming; we operate at N-1 capacity during that
window; we never run a reconfiguration during peak."* This is what
"runs in production" actually looks like.

> **Staff move.** Whenever a design proposes "we'll add capacity by
> adding replicas," ask *"learner or voter? Joint consensus? Snapshot
> base? What's the window we run at reduced redundancy?"* You have
> just transformed an abstract scaling claim into an operational plan.

---

## Beat 14 — The contract applied

Time to collapse everything into one table. Look at how the same three
questions — *what do we acknowledge, what can be read, who breaks ties* —
get different answers from systems you use every day.

| System | Family | ACK = | Read visibility | Conflict resolution |
|---|---|---|---|---|
| **PostgreSQL** (default) | Single-leader | Leader fsync | Leader linearizable; replicas lag-bound | None — single writer |
| **PostgreSQL** (`synchronous_commit = remote_apply`) | Single-leader | Sync replica applied | Replica reads see committed writes | None |
| **MySQL** (semi-sync, default timeout) | Single-leader | One in-region replica ack, **fall back to async on timeout** | Replica lag-bound | None |
| **Redis** (default) | Single-leader, async | Leader in-memory | Leader strong; replicas lag-bound | None — single writer |
| **Redis Cluster** | Sharded single-leader | Leader in-memory (no fsync default) | Per-shard leader strong | None |
| **Redis Sentinel failover** | Single-leader with quorum-elected failover | Same as above | Same as above | None, but **failover can lose unacked writes** |
| **MongoDB** (`w: majority`, `j: true`) | Single-leader (replica set) | Majority of voting members fsync'd | Per replica's lag; `readConcern: majority` waits for majority commit | None — single writer |
| **Kafka** (`acks=all`) | Per-partition single-leader | All in-sync replicas appended | Consumers see up to **high watermark** = min replicated offset | None — partition leader orders |
| **Kafka** (`acks=all`, `unclean.leader.election.enable=true`) | Per-partition single-leader | All in-sync replicas appended | Same — until a non-ISR is elected leader, which **silently drops the tail** | None |
| **Cassandra** (`LOCAL_QUORUM`) | Leaderless | Quorum of local DC | Quorum of local DC sees the latest in-DC ack; cross-DC eventual | **LWW by timestamp**; LWT for serial writes |
| **DynamoDB** (default) | Leaderless (hidden) | 2 of 3 storage nodes | Eventual read returns any of N; consistent read reads leader | LWW by timestamp; transactions for multi-item |
| **Riak** | Leaderless | W of N | R of N; siblings returned for conflicts | Version vectors; application merges or LWW |
| **etcd / ZooKeeper** | Single-leader via Raft/ZAB | Majority quorum committed log | Linearizable read via `ReadIndex` or quorum read | None — leader serializes |
| **CockroachDB / Spanner** | Sharded consensus (Raft/Paxos per range) | Majority of range replicas | Linearizable via leases + bounded clock skew | None within a range; 2PC across ranges |
| **S3 / object storage** | Effectively single-leader per object (after 2020) | Multi-AZ persisted | Strong read-after-write (post-2020) | None — last PUT wins (LWW by PUT order) |
| **Git (push)** | Multi-leader | Local commit; push is async | Per-clone | Manual merge; conflicts are surfaced |
| **CouchDB / PouchDB** | Multi-leader | Local commit; sync is async | Per-replica | Per-document siblings; application or LWW |
| **CRDT systems** (Riak DataTypes, Yjs, Automerge) | Multi-leader / leaderless | Local | Per-replica; converges | CRDT merge (commutative) |

Read this table sideways. The "family" column is *who can write*. The
"ACK =" column is *when we tell the client*. The "read visibility"
column is *what reads see during the gap*. The "conflict" column is
*how we reconcile if more than one writer existed*. Every distributed
storage system on Earth is a row in this table. There is nothing else.

> **Staff move.** When the interviewer mentions a system you do not
> know, ask them *"single-leader, multi-leader, or leaderless? And what
> does an ACK from this system mean?"* You have just narrowed the
> entire problem to one of the rows above.

---

## Beat 15 — Production failure modes

The bugs that show up on Tuesday at 3 AM are not the ones in the
chapter intros. They are the second-order failures of the system
interacting with itself.

### Replica falls behind under load

A burst of traffic. The leader writes 10× normal. The follower's
single-threaded apply cannot keep up. Lag grows from 100 ms to 30
seconds to 5 minutes. Every read from this follower is wrong by 5
minutes. Worse, if lag grows past the WAL retention on the leader, the
follower will fall off the cliff and require a full base-backup
rebuild.

Defense: lag monitoring with both a *warning* (lag > N seconds) and a
*page* (lag > log-retention - safety margin). Auto-remove a lagging
replica from the read pool before it can serve stale data.

### Cascade on leader recovery

The leader restarts. All N followers reconnect at once and ask for the
log tail from their last applied position. The leader, just up, gets
hit with a coordinated read burst from every follower simultaneously,
plus the normal write traffic. It struggles, falls over, restarts. All
N followers reconnect again. This is the cascade restart and it has
taken down clusters.

Defense: stagger reconnects with backoff and jitter. Throttle the
catch-up bandwidth per follower. (Most modern systems do this; the bug
is invariably the one that didn't.)

### Asymmetric partition

A network blip makes the follower think the leader is down. The
follower's automation triggers a failover. Meanwhile, the leader sees
the follower disappear and starts hinting. Now both sides have a
different view of who is in charge. Without a quorum-based decision and
fencing tokens, you have a split-brain in progress.

Defense: quorum decides; fencing tokens enforce. This is also why
single-replica failover decisions are not safe; you need three or more
voters.

### Hot replica syndrome

Your read load balancer's "least connections" algorithm sends most
traffic to the replica that happens to have the lowest RTT. That
replica's apply falls behind. Now the busiest replica is the most
stale, and your stalest reads are being served to your most users.

Defense: route reads with lag-awareness. Routing weight = `1 / (1 +
lag_ms)` is a passable heuristic; many systems just refuse reads from
replicas above a threshold.

### Kafka ISR silently shrinks

`acks=all` means "all in-sync replicas." If a replica falls behind, the
broker quietly drops it from the ISR and `acks=all` now means "all
*remaining* ISR." If you started with replication factor 3 and `min.insync.replicas=1`,
and two replicas have been dropped without you noticing, your "acks=all"
write is now written to one broker. A leader failover at this moment
loses every "acked" write since the ISR shrank.

Defense: alert on ISR < expected, not on ISR < `min.insync.replicas`.
The cluster is "fine" until it isn't.

### The "promote and pray" failover

Postgres streaming replication does not include automatic failover in
the box. Your failover tool (pg_auto_failover, Patroni, RDS,
homegrown) is the thing you actually trust with your data. If it
promotes a follower whose lag was 30 seconds when the leader died,
you've lost 30 seconds of acknowledged writes. The number that goes in
the post-mortem is "we lost 30 seconds of orders" — and the customers
who placed those orders will know.

Defense: synchronous standby for any data you cannot lose; quarterly
failover drills; **never** quote a 0-second RPO unless the replication
mode genuinely supports it for the failure class you are quoting.

### The "we forgot to run repair" bug

A Cassandra cluster with no scheduled `repair`. Replicas slowly diverge.
Some keys' tombstones (deletion markers) are not propagated everywhere.
A `gc_grace_seconds` later, the tombstones are garbage-collected on
some replicas. A read pulls from a quorum of which some no longer have
the tombstone — and the *deleted row comes back from the dead*. This is
a real Cassandra bug class with a name: **zombie data**.

Defense: scheduled anti-entropy repair within `gc_grace_seconds`; alert
on repair age per keyspace.

### Replica rebuild storms

A replica fails permanently and must be rebuilt from a base backup.
The backup is on cold storage; the leader has to ship a base copy
(hundreds of GB to TB) and then catch up the WAL. Throughout, the
leader is hot and the network is saturated. If your cluster sized
itself assuming N replicas, you are now operating at N-1 with reduced
read capacity and increased blast radius until the rebuild completes
— hours, possibly a day.

Defense: have a base-backup taken regularly (S3 or a snapshot service),
rebuild from that rather than from the leader; throttle the catch-up
bandwidth; ensure you can survive at N-1.

---

## Beat 16 — Interview framing

### How to introduce replication in a system design round

Once you have identified that the system has a stateful component, the
single most useful move is to declare the replication shape per fact
*before* drawing the topology:

> *"Order records are single-leader because we need ordered writes and
> we never want two writers. User profiles are user-home-region
> single-leader because the user only writes their own. The view
> counter is leaderless because we want availability and we can
> tolerate eventual. Search index is a derived projection from the
> order log via CDC, no conflicts because it's downstream."*

Each fact gets a family. You have not drawn a single arrow yet, and
you have already separated yourself from the candidate who said "we'll
use Cassandra."

### The staff signals

For any replicated system, name:

- **The ACK boundary.** "An ACK means N replicas in M AZs have fsync'd."
- **The lag SLO.** "p99 replication lag is under 200 ms; we alert at 1 s; we page at 30 s."
- **The session guarantees offered.** "RYW per session via sticky region; monotonic via per-session replica pin."
- **The failover RTO and RPO.** "Failover under 30 seconds; 0 data loss for AZ failure (sync); up to lag-seconds for region failure (semi-sync)."
- **The conflict story.** "Single-leader so there are no conflicts; for the multi-leader audit log we use append-only, no conflicts by construction."
- **The repair story.** "Anti-entropy runs nightly; we monitor lag and ISR; we drill failover monthly."

If you can say those six things about your design, you have made a
staff-level answer.

### The drill questions

You should be able to answer these in under two minutes each, with a
diagram.

1. *Describe single-leader replication. Where is the leader's log? What
   does a follower do?*
2. *What is the difference between sync, async, and semi-sync? What is
   the data-loss window of each on leader failure?*
3. *A user writes, then immediately reads from a different replica and
   sees stale data. Why? Name three ways to fix it.*
4. *Define read-your-writes, monotonic reads, consistent-prefix reads,
   bounded staleness, and linearizable reads. Order them from weakest
   to strongest.*
5. *The leader dies. Walk through detect, decide, promote, fence,
   route. What can go wrong at each step?*
6. *What is a fencing token? Why does it have to be monotonically
   increasing?*
7. *Describe the Dynamo write path: N, W, R. What does `R + W > N`
   guarantee, and what does it not?*
8. *What is a sloppy quorum? When does it sacrifice consistency for
   availability?*
9. *Two clients write to the same key in two regions of a multi-leader
   system. Describe LWW, version vectors, and CRDT-based resolution.*
10. *How does Cassandra repair work? What is a Merkle tree's role?*
11. *What is hinted handoff? When does it lose data?*
12. *Why is Kafka with `acks=all` not necessarily a strong durability
    guarantee?*
13. *In a multi-region active-passive Postgres setup, what is your RPO
    if replication is async with 100 ms typical lag? What if a region
    isolation causes lag to grow to 30 seconds before failover?*
14. *State CAP and PACELC precisely. Label PostgreSQL with sync
    replicas, DynamoDB, and Cassandra in PACELC notation.*
15. *Define linearizability formally. Give two implementation strategies
    and what each costs.*
16. *Distinguish happens-before, Lamport clocks, vector clocks, version
    vectors, HLC, and TrueTime. What does each one buy you?*
17. *State the lease-lifetime inequality in terms of clock skew and
    grant RTT. Why does Spanner need TrueTime to make leases short?*
18. *Why do CRDTs converge? State the join-semilattice properties and
    name one CRDT that does and one that does not preserve all writes.*
19. *Walk through chain replication and CRAQ. What latency profile do
    they buy you that quorum reads don't?*
20. *Quote the durability math for N=3 replication across three AZs.
    Where does "11 nines" actually come from?*
21. *Why is reconfiguration the hardest problem in a Raft cluster?
    Walk through joint consensus.*
22. *State the FLP impossibility in one sentence. How does Raft sidestep
    it, and what's the failure mode of that sidestep?*

### Things to never say

- *"It's eventually consistent so it's fine."* Define which session
  guarantees you offer.
- *"We use Raft so split-brain is impossible."* Quorum prevents
  committed split-brain. It does not prevent a human-driven dual
  promotion. Fencing tokens prevent that.
- *"Cassandra LWW is fine."* It is fine for the data types where loss
  is fine. Say which.
- *"Active-active = multi-leader."* They are independent concepts.
- *"DR is just an async replica."* Replication is half of DR; the other
  half is runbooks, drills, and a tested failover path.

---

## Quick reference

### The three-question contract

1. **What do we ACK?** (durability boundary)
2. **What can be read?** (visibility / lag)
3. **Who breaks ties?** (ordering / conflict)

### Families

| Family | Who orders writes | Conflicts? | Examples |
|---|---|---|---|
| Single-leader | The leader | None | Postgres, MySQL, Redis, MongoDB, Kafka partition |
| Multi-leader | Multiple leaders | Yes — resolved later | Multi-DC Postgres logical, CouchDB, mobile sync |
| Leaderless | The clients (collectively) | Yes — version vectors | Cassandra, Riak, DynamoDB internal |

### ACK budget (typical p50)

| Contract | p50 | Survives |
|---|---|---|
| Leader in-memory | < 1 ms | Process crash |
| Leader fsync | 1–10 ms | Machine crash (leader's disk OK) |
| Sync local-AZ follower | 2–12 ms | Leader machine loss |
| Sync cross-AZ follower | 3–15 ms | AZ loss |
| Sync cross-region follower | 30–200 ms | Region loss |

### Session guarantees (weakest → strongest)

`eventual` → `read-your-writes` → `monotonic reads` → `consistent prefix`
→ `causal` → `bounded staleness` → `sequential` → `linearizable` →
`strict serializable`

### CAP / PACELC labels

| Class | Partition behavior | Steady-state | Examples |
|---|---|---|---|
| PC/EC | refuse on partition | pay consistency cost always | Spanner, etcd, ZooKeeper, sync RDBMS |
| PC/EL | refuse on partition | optimize for latency | Rare — most PC systems pay EC |
| PA/EC | accept on partition | pay consistency cost in steady state | Unusual |
| PA/EL | accept on partition | optimize for latency | DynamoDB, Cassandra, Riak, async RDBMS |

### Clocks ladder

| Mechanism | Encodes | Detects concurrency | Wall-clock correlated | Cost |
|---|---|---|---|---|
| Wall clock | Real time | No | Yes | 0, but lies |
| Lamport clock | Causality (total order) | No | No | O(1) |
| Vector clock | Causality + concurrency | Yes | No | O(N) |
| Version vector | Causality + concurrency, per key | Yes | No | O(writers per key) |
| HLC | Causality + approximate wall time | Partial | Yes (within skew) | O(1), needs `ε` bound |
| TrueTime | Wall time with explicit `ε` | Yes (via interval order) | Yes | needs atomic clocks |

### Durability math (back of envelope)

- N=3 replication, 3 AZs, 4h MTTR, 1.5e6 h MTBF → ~10–13 nines per object
  per year, *before* correlated failure derate.
- N=5 across 5 AZs → ~13–17 nines, similar caveat.
- EC(10,4) across 3 AZs → ~11 nines at 40% storage overhead.
- "11 nines" S3 = N=3 placement diversity + EC + correlation-aware repair.

### Reconfiguration playbook

- Add capacity: add learner → catch up → promote via joint consensus → verify.
- Change RF: phase via learners; never reduce RF below 3 in production.
- Rebalance shard: stream → tail → atomic ownership switch.
- Replace failed replica: snapshot + log tail; throttle bandwidth; expect N-1 window.

### Leaderless cheat sheet

- `R + W > N` → freshness *if* strict quorum *and* no concurrent writes.
- Sloppy quorum → availability over freshness during partition.
- Hinted handoff → writes survive node outage, may lose if hint holder dies.
- Read repair → foreground convergence for hot keys.
- Anti-entropy (Merkle) → background convergence for all keys.
- Version vectors → distinguish concurrent from causally-ordered writes.
- LWW → silent loss for incomparable writes; use only where loss is fine.

### The lies, one more time

- *"Your write is durable."* — Only as durable as the ACK boundary.
- *"You can read it from anywhere."* — Only after the lag, only with the right session guarantee.
- *"There is one ordering."* — Only with a single leader, or with a consensus protocol covering all writers.
- *"Three of five replicas have it."* — Verify the three are the *designated* three, not three random nodes hosting hints.
- *"Zero data loss."* — Quote the failure class. AZ? Region? Catastrophic data center? Each has a different number.

The job is to know exactly which lie you've signed up for, on every
fact, on every write.

---

## Source material

- **DDIA Chapter 5 — Replication.** Kleppmann's chapter is the canonical
  text. Single-leader, multi-leader, leaderless, sync vs async,
  replication lag, session guarantees, quorums, sloppy quorums, hinted
  handoff, concurrent-write detection. Read it twice.
- **Dynamo: Amazon's Highly Available Key-value Store (2007).** The
  production paper for leaderless replication. Vector clocks, sloppy
  quorum, hinted handoff, read repair, anti-entropy via Merkle trees.
  The shopping-cart example is from here.
- **Jepsen consistency model catalog** (`jepsen.io/consistency`). The
  reference for session-guarantee terminology — read-your-writes,
  monotonic reads, consistent prefix, linearizable, etc. — and for
  knowing which real-world databases actually deliver them.
- **Bayou: Managing Update Conflicts in a Weakly Connected Replicated
  Storage System (1995).** The original paper on session guarantees.
  Old, short, still the cleanest statement of the ideas.
- **The Raft paper (Ongaro & Ousterhout, 2014).** For the consensus
  underpinning of "who decides the new leader" in modern single-leader
  systems (etcd, Consul, TiKV, CockroachDB ranges).
- **Spanner: Google's Globally Distributed Database (2012).** For
  what global synchronous replication actually costs, and how
  TrueTime bounds clock skew.
- **Aphyr's Jepsen reports** on Cassandra, Riak, MongoDB, etcd, and
  many others. Required reading for the gap between what a system
  promises and what it actually delivers under partition.
- **Lamport, "Time, Clocks, and the Ordering of Events in a
  Distributed System" (1978).** The happens-before relation, Lamport
  clocks, the foundation of every clock discussion since.
- **Schneider, "Implementing Fault-Tolerant Services Using the State
  Machine Approach" (1990).** The SMR tutorial. Every replicated
  database is an instance of this paper.
- **Fischer, Lynch, Paterson, "Impossibility of Distributed Consensus
  with One Faulty Process" (1985).** The FLP theorem.
- **Brewer's CAP keynote (2000)** and **Gilbert & Lynch's proof (2002).**
  CAP, said carefully.
- **Abadi, "Consistency Tradeoffs in Modern Distributed Database System
  Design" (2010).** Where PACELC is introduced.
- **Fox & Brewer, "Harvest, Yield, and Scalable Tolerant Systems" (1999).**
  Harvest and yield as finer-grained CAP metrics.
- **Shapiro et al., "A Comprehensive Study of Convergent and Commutative
  Replicated Data Types" (2011).** The CRDT taxonomy and the SEC theorem.
- **Hellerstein & Alvaro, "Keeping CALM: When Distributed Consistency
  is Easy" (2010, restated 2020).** The CALM theorem on monotonicity
  and coordination-freedom.
- **van Renesse & Schneider, "Chain Replication for Supporting High
  Throughput and Availability" (2004).** The chain replication paper.
- **Terrace & Freedman, "Object Storage on CRAQ" (2009).** CRAQ —
  apportioned queries on chain-replicated storage.
- **Calder et al., "Windows Azure Storage: A Highly Available Cloud
  Storage Service with Strong Consistency" (2011).** Chain replication
  in a real cloud object store.
- **Burrows, "The Chubby Lock Service for Loosely-Coupled Distributed
  Systems" (2006).** Where the lease + grace-period pattern comes
  from.
- **Corbett et al., "Spanner: Google's Globally-Distributed Database"
  (2012).** TrueTime and external consistency.
- **Kulkarni et al., "Logical Physical Clocks" (2014).** Hybrid
  logical clocks.
- **Ongaro & Ousterhout, "In Search of an Understandable Consensus
  Algorithm" (2014, Raft).** Joint consensus and learner-based
  reconfiguration in particular.
- **Huang et al., "Erasure Coding in Windows Azure Storage" (2012).**
  LRC codes and the math of EC durability at cloud scale.

### Related notes in this repo

- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) — applies this contract at the region/global level.
- [Database Storage Engines](../04-storage/02-database-storage-engines.md) — what the WAL/redo log actually looks like on disk.
- [Storage Families](../04-storage/01-storage-families.md) — the family selection that includes the replication axis.
- [Redis As A Distributed System HLD](../04-storage/05-redis-as-a-distributed-system.md) — the worked example for a single-leader replication-and-failover system.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md) — Kafka as a per-partition single-leader replicated log.
