# Replication From First Principles

> Foundation node **F6** in the staff system design curriculum (`adr.md`).
> Depends on **F2 — Key and index design** and **F3 — Storage families**.
> Feeds **F7 — Consistency and transactions**, **F10 — Reliability patterns**,
> **F15 — Merkle tree**, **F16 — Consensus, leases, fencing**, and the
> [Multi-Region and Disaster Recovery](multi-region-and-disaster-recovery.md) note.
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
| 1 | The replication contract | The three questions every system answers |
| 2 | Three families on one picture | Single-leader, multi-leader, leaderless |
| 3 | Single-leader, the boring default | Log shipping mechanics; the diagram you reuse forever |
| 4 | Where the ACK happens | Sync, async, semi-sync, and the durability budget |
| 5 | The shape of the log | Statement / WAL / logical / trigger and why it matters |
| 6 | Replication lag | The source of every "weird" replica bug |
| 7 | Session guarantees | RYW, monotonic, consistent-prefix, bounded staleness |
| 8 | Failover and split-brain | Fencing tokens, the divergence boundary, the data-loss window |
| 9 | Multi-leader | When latency or offline forces you to accept conflict |
| 10 | Conflict detection and resolution | LWW, version vectors, CRDTs |
| 11 | Leaderless (Dynamo) | N, W, R, and the client as coordinator |
| 12 | Quorums and their limits | Why `R + W > N` is necessary but not sufficient |
| 13 | Read repair, anti-entropy, hinted handoff | How a leaderless cluster heals itself |
| 14 | The contract applied | Postgres, Redis, Kafka, Cassandra, S3 in one table |
| 15 | Production failure modes | What actually breaks at 3 AM |
| 16 | Interview framing | How to introduce replication, and the staff signals |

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

```mermaid
flowchart LR
    subgraph SL["Single-leader"]
        direction TB
        L1((Leader)) --> F1a((Follower))
        L1 --> F1b((Follower))
        C1[Client] -->|writes| L1
        C1 -.reads.-> L1
        C1 -.reads.-> F1a
    end

    subgraph ML["Multi-leader"]
        direction TB
        L2a((Leader A)) <--> L2b((Leader B))
        C2a[Client A] -->|writes| L2a
        C2b[Client B] -->|writes| L2b
    end

    subgraph LL["Leaderless"]
        direction TB
        N1((Replica))
        N2((Replica))
        N3((Replica))
        C3[Client] -->|writes to N| N1
        C3 -->|writes to N| N2
        C3 -->|writes to N| N3
    end
```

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

```mermaid
sequenceDiagram
    participant C as Client
    participant L as Leader
    participant F as Follower
    C->>L: write x=42
    Note over L: append to log<br/>position 4711
    L-->>C: ACK (somewhere in this region<br/>see Beat 4)
    L->>F: ship log [4710, 4711, ...]
    Note over F: append to local log<br/>apply to local state
    F-->>L: acked through 4711
    Note over F: now serving x=42<br/>to read clients
```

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

```mermaid
sequenceDiagram
    participant C as Client
    participant L as Leader
    participant F1 as Follower (same AZ)
    participant F2 as Follower (other AZ)
    C->>L: write
    Note right of L: 1. ACK here?<br/>(in-memory)
    Note right of L: 2. ACK here?<br/>(after fsync)
    L->>F1: ship
    F1-->>L: ack
    Note right of L: 3. ACK here?<br/>(local sync)
    L->>F2: ship
    F2-->>L: ack
    Note right of L: 4. ACK here?<br/>(remote sync)
    L-->>C: 200 OK
```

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

```mermaid
sequenceDiagram
    participant U as User
    participant L as Leader
    participant F as Follower
    U->>L: write balance=100
    L-->>U: 200 OK
    U->>F: read balance
    F-->>U: 90  (stale!)
    Note over U,F: "I just paid in, where's my money?"<br/>Read-your-writes violation
```

That is the **most common production bug in this whole space**: a user
performs a write, immediately reads, and the read goes to a follower
that has not yet applied the write. The user sees a world where their
own action did not happen.

Two more sibling bugs:

```mermaid
sequenceDiagram
    participant U as User
    participant Fa as Follower A (caught up)
    participant Fb as Follower B (behind)
    U->>Fa: read balance
    Fa-->>U: 100
    U->>Fb: read balance
    Fb-->>U: 90
    Note over U,Fb: User sees time go backwards.<br/>Monotonic read violation
```

```mermaid
sequenceDiagram
    participant L as Leader
    participant F1 as Follower (ordered)
    participant F2 as Follower (out-of-order)
    L->>L: write "Q: Anyone here?"
    L->>L: write "A: Yes!" (reply)
    L->>F1: ship Q then A
    L->>F2: ship A first, then Q
    Note over F2: Reader sees the answer<br/>before the question.<br/>Consistent-prefix violation
```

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

```mermaid
flowchart LR
    A[Leader stops<br/>responding] --> B[Detection<br/>10–30s heartbeat timeout]
    B --> C[Decision<br/>who decides?]
    C --> D[Promote<br/>new leader]
    D --> E[Fence old leader<br/>revoke writes]
    E --> F[Route clients<br/>to new leader]
    F --> G[In-flight writes<br/>retried by clients]
    G --> H[Old leader returns<br/>as follower or destroyed]
```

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

```mermaid
flowchart LR
    subgraph star["Star (one hub)"]
        H[(Hub)] <--> A1[(Leaf A)]
        H <--> B1[(Leaf B)]
        H <--> C1[(Leaf C)]
    end
    subgraph ring["Ring"]
        A2[(A)] --> B2[(B)]
        B2 --> C2[(C)]
        C2 --> A2
    end
    subgraph mesh["All-to-all"]
        A3[(A)] <--> B3[(B)]
        B3 <--> C3[(C)]
        A3 <--> C3
    end
```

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

```mermaid
flowchart TB
    C[Client] --> A((N1))
    C --> B((N2))
    C --> D((N3))
    Note1[Write returns when W=2 of 3 ACK<br/>Read returns when R=2 of 3 respond<br/>R + W > N → overlap → freshness]
```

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

```mermaid
flowchart TB
    R[Root hash<br/>same?] -->|differ| L1[Level 1 hashes<br/>which children differ?]
    L1 -->|two children differ| L2[Descend only<br/>those subtrees]
    L2 -->|leaves| K[Exchange the actual<br/>differing keys]
```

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
→ `bounded staleness` → `linearizable`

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

### Related notes in this repo

- [Multi-Region and Disaster Recovery](multi-region-and-disaster-recovery.md) — applies this contract at the region/global level.
- [Database Storage Engines](database-storage-engines.md) — what the WAL/redo log actually looks like on disk.
- [Storage Families](storage-families.md) — the family selection that includes the replication axis.
- [Redis As A Distributed System HLD](redis-distributed-systems-hld.md) — the worked example for a single-leader replication-and-failover system.
- [Messaging and Streams](messaging-and-streams.md) — Kafka as a per-partition single-leader replicated log.
