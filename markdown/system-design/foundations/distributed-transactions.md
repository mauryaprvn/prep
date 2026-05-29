# Distributed Transactions: Atomic Commit When Machines Fail Independently

## Start here: ACID, and which letters break across machines

A single database hands you four guarantees you stop noticing — **ACID** — and one `BEGIN … COMMIT` delivers all four on one machine, for free.

![ACID: what one machine's commit gives you for free, and which letters this note fights for](./assets/distributed-transactions/00-acid-properties.svg)

The moment your data spans two machines — two shards, two services, a database plus a broker — that gift is gone: there is no shared log, no single fsync, no process that can see both sides at once, and either side can crash or be partitioned independently. **Atomicity** is the first casualty (a half-done money transfer, Beat 1); **Isolation** is the second (a reader that sees a torn cross-shard state, Beat 12). This note is about rebuilding those two across the gap, exactly how each protocol fails, and the staff-level skill that matters most in an interview: **knowing when the correct answer is to not have a distributed transaction at all.**

This note builds on three you should read first or alongside:

- [Transaction Isolation Levels and MVCC](../transaction-isolation-and-mvcc.md) — what atomicity and isolation mean on **one** node. Distributed transactions are the multi-node sequel.
- [Consensus, Leases, and Fencing](consensus-leases-and-fencing.md) — the substrate. The real fix for the blocking problem in Beat 7 *is* consensus.
- [Messaging and Streams](messaging-and-streams.md) — the outbox, CDC, and idempotency machinery that Beat 15 leans on.

### Journey map

```text
Primer   ACID on one node                       → all four free locally; A and I break across machines
Beat 1   A dual-write loses money               → why local atomicity does not cross the wire
Beat 2   Retries and queues are not atomicity    → why we need a protocol, not a workaround
Beat 3   Atomic commit, stated precisely         → AC1–AC5, the properties to hit
Beat 4   Two-Phase Commit, the mechanism         → prepare/vote then commit/abort
Beat 5   "Prepared" is a promise in the WAL      → the durable state that gives 2PC its power
Beat 6   The recovery matrix                     → who heals from which crash, presumed-abort
Beat 7   The blocking problem                    → 2PC's defining flaw: a stuck coordinator
Beat 8   Three-Phase Commit and why it's dead    → trades blocking for split-brain
Beat 9   Replace the coordinator with consensus  → Paxos Commit; 2PC is the F=0 special case
Beat 10  How Spanner / CockroachDB commit        → 2PC over replicated participants
Beat 11  The cost model                          → round trips, fsyncs, the lock-hold ceiling
Beat 12  Distributed isolation                   → a snapshot that spans shards; TrueTime
Beat 13  When commit is too expensive: Sagas     → local txns + compensations
Beat 14  Sagas have no I                         → the anomalies you inherit, and how to fence them
Beat 15  The dual-write returns                  → outbox, CDC, and "exactly once"
Beat 16  The decision framework                  → how to not need a distributed transaction
Beat 17  Production failure modes catalog
Beat 18  Interview framing and staff signals
Beat 19  One sentence to take with you
```

The arc is deliberate: motivate the problem with a concrete failure, build 2PC, break it, fix the break with consensus, price the whole thing, then show the two escape hatches (relaxed isolation via sagas, relaxed atomicity via the outbox) and the decision tree that tells you which to reach for.

---

## Beat 1 — The dual-write that ate the money

Two accounts, two shards. Alice's balance lives on shard A, Bob's on shard B because the bank sharded by account ID. Alice transfers $60 to Bob. The naive code does the obvious thing:

```go
// THE BUG. Two independent local transactions, no atomic bracket around them.
func transfer(ctx context.Context, from, to AccountID, amount Money) error {
    if err := shardOf(from).Debit(ctx, from, amount); err != nil {
        return err // nothing committed yet — safe
    }
    // <-- process crashes here, or the network to shard B is down -->
    if err := shardOf(to).Credit(ctx, to, amount); err != nil {
        return err // DISASTER: the debit already committed
    }
    return nil
}
```

Each call is a perfectly good single-node transaction. `Debit` commits durably on shard A. Then the process is OOM-killed, or shard B is mid-failover, or a GC pause stretches past the RPC deadline. The credit never runs. The system is now in a state no single-node transaction could ever produce: **$60 has left the universe.**

![A dual-write that half-commits and loses money](./assets/distributed-transactions/01-dual-write-failure.svg)

The failure is not a bug in `Debit` or `Credit`. Both are correct. The bug is structural: there is no point in this code where both mutations are simultaneously *provisional*. The instant `Debit` returns, it is committed and visible — shard A has no idea shard B exists, and nothing can tell shard A to take it back atomically with shard B's success.

Flip the order and you get a different, equally bad failure: credit first, crash, and you've minted $60. Wrap both in a retry loop and a crash after the debit re-runs the debit on retry — now Alice is down $120. Every reordering and every naive retry produces a different way to corrupt the ledger.

State the goal precisely, because the rest of the note is about achieving it:

> **Atomic commit:** across all participants, either every one commits its part or every one aborts its part — even though each can fail independently and the network can lose any message.

That is the property a local `COMMIT` gives you for free on one machine. Across machines, you have to build it. The protocols that build it are the subject of Beats 3–11. The reasons you might choose *not* to build it are Beats 13–16.

---

## Beat 2 — Retries and queues are not atomicity

Before building a protocol, kill the two workarounds every engineer reaches for first, because an interviewer will expect you to dismiss them cleanly.

**"Just retry the second write until it succeeds."** Retrying turns a lost update into a different bug. If the debit committed and the credit failed, retrying the credit *can* work — but only if the credit is idempotent and the retry actually runs. If the process died, there is no retry loop left alive to run it. You have moved the durability of the recovery action into the same volatile process whose death caused the problem. Retries are necessary (everything here assumes them) but they are a delivery mechanism, not an atomicity mechanism. See [idempotency tokens](../idempotency-tokens.md) for why every retried write needs a dedup key.

**"Just put it on a queue."** Publishing "credit Bob $60" to a durable queue feels safer — the broker won't lose it. But now you have *two* systems to keep in sync: the debit in shard A and the message in the broker. Writing to both is the very dual-write you started with, one layer down. If the debit commits and the publish fails, the credit never happens; if the publish commits and the debit's transaction rolls back, you credit Bob for a debit that never occurred. The queue relocated the problem; it did not solve it. (Beat 15 shows the actual fix — the transactional outbox — which makes the DB write and the "I will publish" record atomic *because they share one local transaction*.)

The through-line: **you cannot assemble atomicity across two systems out of two independently-durable writes.** You need a single point that durably decides the outcome for everyone, and a protocol that lets every participant discover that decision and survive crashes in the middle. That is what the next beats build.

---

## Beat 3 — Atomic commit, stated precisely

The atomic commit problem has a precise specification, due to Gray and later sharpened by Bernstein, Hadzilacos, and Goodman. A set of **participants** (also called cohorts or resource managers) each did some work and now hold a *vote*: can I commit my part, or must I abort? A **coordinator** (transaction manager) collects votes and announces one outcome. The protocol must guarantee:

![The atomic commit problem: coordinator, participants, and the five properties](./assets/distributed-transactions/02-atomic-commit-problem.svg)

| # | Property | Plain English |
| --- | --- | --- |
| **AC1** | Agreement | No two participants decide differently. Not "commit here, abort there." |
| **AC2** | Stability | A decision, once reached, is final. You cannot un-commit. |
| **AC3** | Validity | Commit is possible only if **all** participants voted Yes. One No forces a global abort. |
| **AC4** | Non-triviality | If all voted Yes and no failures occur, the decision is Commit. (Rules out a protocol that always aborts.) |
| **AC5** | Termination (liveness) | Every non-faulty participant eventually decides. No one waits forever. |

AC1–AC4 are **safety**: nothing bad happens. AC5 is **liveness**: something good eventually happens. The cruel result you will spend Beats 7–9 on:

> Two-Phase Commit satisfies AC1–AC4 always, but satisfies AC5 only when the coordinator stays up. A single coordinator failure can violate termination — participants block, holding locks, unable to decide.

This is not a quality-of-implementation issue. It is fundamental, and it rhymes with the FLP impossibility result and the consensus story in the [consensus note](consensus-leases-and-fencing.md): you cannot have a non-blocking atomic commit protocol that tolerates failures using a single decision-maker. The fix is to make the *decision itself* fault-tolerant, which is consensus (Beat 9). Hold that thought; first, the mechanism everyone actually ships.

---

## Beat 4 — Two-Phase Commit, the mechanism

Two-Phase Commit (2PC) is the canonical atomic commit protocol. Two phases, two round trips, one durable decision.

![Two-Phase Commit happy path with the durable log points marked](./assets/distributed-transactions/03-2pc-happy-path.svg)

**Phase 1 — Voting (a.k.a. prepare).** The coordinator sends `PREPARE` to every participant. Each participant does all the work it can *short of committing*: validates, acquires locks, and force-writes a **prepare record** to its own durable log containing enough redo/undo information to either finish or roll back after a crash. Then it replies:

- `VOTE-YES` — "I am prepared. I have durably logged everything. I surrender my right to abort on my own. I will do whatever you decide."
- `VOTE-NO` — "I cannot commit (constraint violation, deadlock, lock timeout). I have already rolled back my part."

A `VOTE-NO` (or a timeout waiting for a vote) lets the coordinator decide `ABORT` immediately.

**Phase 2 — Decision.** If and only if every participant voted Yes, the coordinator force-writes a `COMMIT` record to its own log. **That write is the commit point** — the instant the transaction is irrevocably committed, before any participant has been told. It then sends `COMMIT` to all participants. Each applies its prepared changes, releases locks, force-writes a `COMMIT` record, and replies `ACK`. Once all acks arrive, the coordinator writes an `END` record and forgets the transaction.

For Alice's transfer, the happy path is:

```text
Coordinator → A: PREPARE        Coordinator → B: PREPARE
A: lock Alice's row, log prepare, reply VOTE-YES
B: lock Bob's row,   log prepare, reply VOTE-YES
Coordinator: all YES → force-write COMMIT  (★ commit point)
Coordinator → A: COMMIT          Coordinator → B: COMMIT
A: apply debit, release lock, log commit, ACK
B: apply credit, release lock, log commit, ACK
Coordinator: all ACK → write END
```

Two properties make this work where the naive code failed. First, **between the two phases, both mutations are simultaneously provisional** — locked, logged, but not applied. That is the window the dual-write never had. Second, **the outcome is decided in exactly one place at one instant** — the coordinator's `COMMIT` log write — so AC1 (agreement) is structural: there is only one decision to agree on.

The thing that makes 2PC actually correct under crashes is not the message flow — it's what "prepared" means and what each log record lets a recovering process conclude. That is Beat 5.

---

## Beat 5 — "Prepared" is a promise you cannot take back

The single most important state in all of distributed transactions is **prepared**. When a participant votes Yes, it transitions into a state with a brutal property:

> A prepared participant has given up the right to decide its own fate. It cannot commit (others may have voted No) and it cannot abort (the coordinator may already have committed). It must hold its locks and wait for orders — and it must survive a crash without forgetting that it is waiting.

That is why the prepare record is **force-written** (fsync'd) before the Yes vote leaves the wire. If the participant crashes one millisecond after voting Yes, it must come back up, read its log, see the prepare record, and know: *I am in-doubt. I am still holding a promise. I must not touch these rows and I must ask the coordinator what happened.* A participant that voted Yes and then forgot — committed amnesia — would be free to release locks and let other transactions read or overwrite the rows, breaking AC1 the moment the coordinator says "commit."

Three consequences fall out of this, and each is a staff-level talking point:

1. **Locks are held across the network round trip, not just across local work.** On one machine, a row lock lives for microseconds. In 2PC, a row stays locked from `PREPARE` until `COMMIT` is applied — which spans the slowest participant's prepare, the coordinator's decision fsync, and the commit broadcast. Lock-hold time is now a network-and-fsync quantity, not a CPU quantity. Beat 11 turns this into a throughput ceiling.

2. **The coordinator's log is the system's memory.** Everything hinges on the coordinator durably recording the decision before announcing it. If the coordinator can lose that log (single disk, no replication), the whole protocol's safety rests on one disk. Beat 9 replaces that disk with a consensus group precisely because of this.

3. **Heuristic decisions are a controlled violation of AC1.** In the XA standard (the X/Open interface that lets a transaction manager drive 2PC across heterogeneous databases and brokers), an in-doubt participant that has been blocked too long can be *heuristically* resolved by an operator — forced to commit or abort without the coordinator. This is sometimes operationally necessary and is always a known correctness hazard: if the operator guesses wrong, you get exactly the "commit here, abort there" split AC1 forbids. XA even has a return code for it (`XA_HEURMIX`). The existence of this escape hatch is itself evidence of how painful Beat 7's blocking is in production.

---

## Beat 6 — The recovery matrix: who heals from which crash

2PC is correct only because every crash point has a defined recovery action, derived entirely from what is (or isn't) in the durable logs. Walk the matrix; this is the part interviewers probe to separate "I've heard of 2PC" from "I've operated it."

| Who crashes | When | On recovery, the rule is | Why it's safe |
| --- | --- | --- | --- |
| Participant | before writing its prepare record | No prepare record → **unilaterally abort** | It never promised anything; coordinator will see a missing vote and abort globally. |
| Participant | after prepare, before decision (in-doubt) | Has prepare record, no outcome → **ask the coordinator** and wait | It surrendered autonomy; only the coordinator knows the outcome. |
| Participant | after applying the decision | Has commit/abort record → **redo/undo from log**, idempotent | The decision is already durable locally; just finish. |
| Coordinator | before writing the COMMIT record | No decision logged → **abort** (presumed abort) | No participant can have committed, because commit follows the log write. |
| Coordinator | after COMMIT logged, before all sent | Decision logged → **re-send COMMIT** to everyone, idempotently | The commit point passed; participants are in-doubt waiting for exactly this. |

Two optimizations come straight out of this table and you should name them:

**Presumed abort.** If a recovering coordinator finds *no* record for a transaction, it answers any inquiry with "abort." This means the coordinator does not need to force-write an `ABORT` record or remember aborted transactions at all — absence *is* the abort decision. It saves log writes and messages on the abort path, which is why presumed abort is the default in most implementations. (Presumed commit is the dual optimization, optimizing the commit path instead, but it requires logging the participant list before prepare and is less common.)

**The cooperative termination protocol.** An in-doubt participant doesn't *have* to sit on its hands waiting only for the coordinator. It can ask its **peers**: "Do any of you know the outcome?" If any peer has already received `COMMIT` or `ABORT`, it shares it, and the in-doubt participant unblocks. This rescues many real outages — but, critically, **not all of them.** If every reachable participant is also in-doubt and the coordinator is unreachable, no one knows the decision and everyone blocks. That residual case is the blocking problem, and it is not an implementation gap — it is inherent to having a single coordinator. Beat 7.

---

## Beat 7 — The blocking problem

Here is the failure that defines 2PC and motivates everything after it. Every participant voted Yes. They are all prepared, holding locks. The coordinator force-writes `COMMIT` — or maybe it didn't get that far, nobody outside knows — and then **the coordinator dies** (or a network partition cuts it off from the participants).

![The 2PC blocking window: a dead coordinator leaves prepared participants holding locks](./assets/distributed-transactions/04-2pc-blocking.svg)

Now put yourself in a prepared participant's position. You voted Yes. You cannot:

- **Commit on your own** — maybe the coordinator decided abort (it might have heard a No you didn't), and committing would violate AC1.
- **Abort on your own** — maybe the coordinator decided commit and already told another participant, who already released locks and exposed the committed value. Aborting now would also violate AC1.

So you wait. You hold your locks. And here is the part that makes it a production incident rather than an academic footnote: **every other transaction that needs those locked rows is now blocked behind you.** A coordinator outage doesn't stall one transaction — it stalls a growing fan-out of transactions that touch any row held by any in-doubt participant. Lock-wait queues build, connection pools saturate, and the latency blast radius spreads well beyond the rows the original transfer touched.

Quantify it so the interviewer sees you've felt this. If a hot row is locked by an in-doubt transaction and the coordinator is down for 30 seconds, then for 30 seconds the throughput on that row is **zero**, and every transaction that queued on it eats the full 30-second stall (or times out). One stuck coordinator can convert a localized failure into a fleet-wide latency event.

This is exactly the AC5 (termination) violation from Beat 3, now concrete:

> 2PC is a **blocking** protocol. The loss of a single process — the coordinator — can prevent all prepared participants from terminating, for as long as that process stays down.

The cooperative termination protocol (Beat 6) reduces how often you hit the *fully* stuck case but cannot eliminate it: when the coordinator and everyone who learned the decision are simultaneously unreachable, the survivors genuinely do not have the information to decide. There are exactly two honest ways out: (a) reduce the probability and duration of coordinator unavailability so close to zero that blocking is rare and short, or (b) change the protocol so the decision survives the loss of any single node. Beat 8 is the famous attempt at (b) that doesn't quite work; Beat 9 is the one that does.

---

## Beat 8 — Three-Phase Commit, and why nobody ships it

The obvious diagnosis of Beat 7: participants block because, when the coordinator vanishes, an in-doubt participant cannot tell the difference between "the coordinator decided commit" and "the coordinator decided abort." Three-Phase Commit (3PC, Skeen 1981) attacks exactly that ambiguity by inserting a phase.

![Three-Phase Commit adds pre-commit; a partition still splits the decision](./assets/distributed-transactions/05-3pc-states.svg)

The phases become:

1. **CanCommit?** — coordinator asks, participants vote Yes/No (as in 2PC phase 1, but no locks-and-log "prepared" yet in the strict variant).
2. **PreCommit** — if all Yes, coordinator sends `PRE-COMMIT`; participants acknowledge and enter a *pre-committed* state. The key invariant this buys: **no participant has committed yet, but every participant now knows the decision will be commit.**
3. **DoCommit** — coordinator sends `DO-COMMIT`; participants commit.

The payoff: a recovery coordinator (elected after the original dies) can run a **termination rule** that 2PC could not. It polls the reachable participants:

- If anyone is in `PRE-COMMIT`, then everyone passed the CanCommit gate → **commit**.
- If no one is in `PRE-COMMIT`, no participant can possibly have committed → **abort**.

Because there is now a buffer state between "agreed to commit" and "committed," a new coordinator can always deduce a safe outcome from whatever states it finds. Under a **synchronous network with fail-stop crashes (no partitions)**, 3PC is non-blocking. That's the theorem, and it's why 3PC shows up in textbooks.

So why does essentially no production system ship 3PC? Two reasons, and stating both is the staff-level answer:

1. **It assumes away the failure that actually happens: network partitions.** 3PC's safety rests on the synchronous model — bounded message delay, reliable failure detection. Under an asynchronous network with partitions, it breaks. Suppose a partition splits the participants into two groups. One group contains pre-committed participants and elects a recovery coordinator that decides **commit**. The other group contains participants that never reached pre-commit, elects its own coordinator, and decides **abort**. When the partition heals, you have a committed-here / aborted-there split — a direct AC1 violation. 3PC traded *blocking* (a liveness failure, recoverable) for *split-brain* (a safety failure, corrupting). That is a bad trade.

2. **It adds a third round trip and more forced log writes** to every transaction, raising latency and lowering throughput, in exchange for a non-blocking guarantee that only holds in a failure model the real world doesn't obey.

The deep lesson, which connects directly to the [consensus note](consensus-leases-and-fencing.md):

> You cannot get correct, non-blocking atomic commit by adding more *fixed-shape phases* to a protocol with a single decision-maker. Tolerating the loss of the decision-maker, under an asynchronous network, **is** the consensus problem. So use consensus.

---

## Beat 9 — The real fix: replace the coordinator with consensus

Reframe the blocking problem one more time. 2PC blocks because the commit decision lives in exactly one place — the coordinator's log — and when that one place is unreachable, the decision is unreachable. Everything else (locks held, participants waiting) is downstream of that single point of failure.

So don't make the decision live in one place. Make it live in a **replicated, fault-tolerant log** that survives the loss of any minority of nodes. That is consensus (Paxos/Raft), and the resulting protocol is **Paxos Commit** (Gray and Lamport, *Consensus on Transaction Commit*, 2006).

![Single-coordinator 2PC versus a consensus-replicated commit decision](./assets/distributed-transactions/06-replicated-commit.svg)

The construction, at the level you'd describe in an interview:

- Each participant's **prepare vote** is not sent to one coordinator and stored on one disk. It is submitted into a consensus instance and agreed by a set of `2F+1` acceptors, so the vote survives the loss of up to `F` of them.
- The global decision is a deterministic function of the agreed votes: **commit iff every participant's consensus instance decided Yes.** Because the votes are replicated, the decision can be recomputed by any node that can reach a majority of acceptors — there is no longer a single coordinator whose death hides the outcome.
- Liveness now degrades gracefully: as long as a **majority of acceptors is reachable**, the protocol terminates. Losing the leader/coordinator triggers a normal consensus leader election, not an indefinite block.

**Why this succeeds exactly where 3PC failed (Beat 8): quorum.** 3PC tried to remove the coordinator's single point of failure by letting *any reachable* group elect a stand-in coordinator and deduce the outcome from local states — with no majority requirement, which is why a partition lets two groups decide differently (split-brain). Consensus closes that hole with one property: any decision needs a **majority**, and *any two majorities of the same set share at least one node*, so **at most one majority can exist at a time.** During a partition, only the side holding a majority can decide; the minority side is *unable* to commit or change the decision, so it **blocks (safe)** instead of **diverging (corrupt)**. The new leader doesn't "deduce" the answer from whoever it can reach — it wins a majority election, then *reads the already majority-committed decision from the replicated log*. That is the difference between trading the SPOF for split-brain (3PC) and actually removing it (consensus): you give up the minority partition's availability — unavoidable, that is CAP — but never agreement. A stale old coordinator that wakes up can't reach a majority and is rejected by the newer term/epoch ([fencing](consensus-leases-and-fencing.md)).

The elegant punchline you should be able to deliver:

> **2PC is exactly Paxos Commit with a single acceptor (F = 0).** A single acceptor tolerates zero failures, which is precisely why 2PC blocks when that one acceptor — the coordinator — fails. Increase the acceptor count and you buy non-blocking commit. 2PC was never a different protocol; it was consensus with the fault tolerance turned down to zero.

And the cost is not as bad as "now I run Paxos on every commit" sounds. Lamport's analysis shows Paxos Commit, with the standard optimizations, commits in the **same number of message delays** as 2PC in the normal failure-free case, while tolerating `F` coordinator failures. You pay in messages and replicas, not in extra round-trip latency on the happy path. This is the theoretical backbone under what Spanner and CockroachDB actually do — Beat 10.

---

## Beat 10 — How Spanner and CockroachDB actually commit

Production systems don't implement Paxos Commit literally. They **compose two protocols you already know**: 2PC for agreement *across* shards, and Raft/Paxos for the durable replication of every record 2PC writes *within* a shard. The result is non-blocking in practice because every single point of failure in textbook 2PC has been replaced by a replicated group.

### The only change from Beat 4: one substitution

The 2PC protocol does not change — same coordinator, same participants, same two phases, same single commit point. The only change is **what each actor is.** In Beat 4 each participant and the coordinator is one machine with one disk, so every "force-write to my log" is a single local fsync. Here each is a **Raft group**, so every "force-write to my log" becomes "**replicate to a majority of my group**."

![One transaction across two axes: 2PC across shards, Raft within each shard](./assets/distributed-transactions/07-2pc-over-raft.svg)

Hold it as two axes:

- **Across shards (horizontal) — the Beat 4 2PC, unchanged.** The coordinator sends PREPARE/COMMIT to the participant *leaders*.
- **Within a shard (vertical) — Raft.** Each leader, instead of fsync-ing to one disk, replicates the write to a majority of that shard's copies.

"2PC sideways, Raft downward." Mind the shard/replica distinction the diagram makes explicit: a **column is one shard** (a slice of the data) stored as several **copies**; a "consensus group" is that column of copies — never a group of shards. ([Partitioning](partitioning-and-sharding.md) and [replication](replication-from-first-principles.md) are those two axes studied on their own.) That single substitution — fsync-to-one-disk → replicate-to-a-majority — is the *entire* difference, and it is what turns the blocking protocol (one disk can vanish, Beat 7) into the non-blocking one (a whole majority must vanish, Beat 9). Nothing else about the protocol moves. In particular the participant's prepare is still durably logged — "force-write the prepare record" just becomes "replicate the prepared intent to a majority," and each replica still fsyncs it locally. (CockroachDB has no separate prepare record at all: the transaction's **write intents** *are* the prepared state, replicated via Raft as they are written, so "I voted Yes" means "all my intents are durably replicated.")

### Why it's a "Raft log," not just a shipped database WAL

Fair objection: a database already has a WAL and already replicates it to replicas (streaming replication / WAL shipping) — so why call this a "Raft log"? Because a Raft log differs from shipped-WAL replication in exactly the two things atomic commit depends on.

![WAL shipping versus a Raft consensus log](./assets/distributed-transactions/08-wal-vs-raft-log.svg)

| | Shipped DB WAL | Raft log |
| --- | --- | --- |
| "Commit" defined by | the primary's **local fsync** | a **majority** of the group holding the entry |
| Failover | **external** — an orchestrator or human promotes a replica | **part of the protocol** — majority election |
| Acked-write loss on failover | possible (an async replica was behind) | impossible (a new leader must already hold every committed entry) |
| Split-brain | possible; needs bolted-on fencing | impossible within a term; fencing is intrinsic |

Shipped WAL is a byte-stream of decisions *one node already made*; the replicas are copies and failover is bolted on — which is exactly where acknowledged-write loss and split-brain come from. A Raft log uses the log to **make** the decision collectively: an entry isn't committed until a majority holds it, and a new leader is chosen by majority vote under a rule that guarantees it holds every committed entry. Losing the leader is then a routine election, not a data-loss event.

They are not competitors — they **stack.** Each Raft replica still uses a **local WAL underneath** for its own crash durability; the Raft log sits above it. Raft's "committed (majority)" is literally *built on* each replica's WAL "durable (fsync)": a replica counts toward the majority only after it has durably persisted the entry. (In etcd, the on-disk file that persists the Raft log is *called* "the WAL"; in CockroachDB, Raft entries live in Pebble, which has its own WAL. See [storage engines](database-storage-engines.md).)

> A Raft log is a WAL whose **commit point is a quorum** and whose **leader election is part of the protocol** — agreement, not just shipping one node's bytes to followers.

### Walking one transfer: Alice → Bob across two groups

Concretely, in CockroachDB vocabulary (Spanner is the same shape over Paxos). Alice's row is on **Range A** (a Raft group); Bob's is on **Range B** (another Raft group).

1. **Write Alice −$60.** The coordinator sends the write to Range A's leader, which lays a **write intent** — a provisional value tagged with the txn ID and a pointer to the transaction record — and replicates it through Range A's Raft to a majority. Because Alice is the first key written, the **transaction record is created on Range A** with status `PENDING`; the coordinator starts **heartbeating** it. The intent also locks Alice.
2. **Write Bob +$60.** Range B's leader lays Bob's intent (pointing back to the record on Range A), replicated through Range B's Raft. Locks Bob. → Both provisional writes are now durably replicated in their own shards: this is "both prepared / both voted Yes," and neither is yet visible as committed.
3. **Commit = one key flip.** The coordinator flips the record `PENDING → COMMITTED`, replicated through Range A's Raft to a majority. **The instant that entry is majority-committed, the entire two-shard transaction is atomically committed** — the commit point has reduced to an atomic write of *one key*.
4. **Resolve intents (async, off the critical path).** The provisional values on both ranges become real and the locks drop; if the coordinator never gets to it, the next reader of Alice or Bob follows the intent → record → `COMMITTED` and resolves it.

Mapping back to Beat 4: laying an intent = PREPARE + force-write prepare + VOTE-YES; the record flip = the coordinator's COMMIT log write (the commit point); resolving intents = phase-2 apply + release locks.

### Which single point of failure this actually removes

Be precise, because two different failures get conflated:

- **Replicating the shards** — a participant leader dies, a new leader finds the prepared intent in its Raft log — protects against **participant** failure. But shards are replicated with or without distributed transactions, and a participant was never what caused Beat 7's blocking.
- **The coordinator** was the blocking SPOF, and it is removed by a *different* move: **the coordinator's decision does not live on its private disk — it *is* the transaction record, a single key in a replicated group.** A coordinator crash can neither lose the decision (it was majority-replicated before it counted) nor hide it (any node can read the record).

So "every durable write is replicated" buys *both* protections, but only the second one answers the real question — *how is the coordinator no longer a single point of failure.*

### Coordinator dies right after prepare: how the locks clear

The exact scenario that exposed the SPOF. After prepare, both intents are replicated, the record is `PENDING`, and the coordinator — having flipped nothing yet — dies.

![Coordinator dies after prepare; a conflicting txn aborts via compare-and-set and releases the locks](./assets/distributed-transactions/09-coordinator-recovery.svg)

Recovery is **lazy and driven by contention**, never by the dead coordinator:

1. The record's **heartbeat expires** (the coordinator stopped bumping it). The intents keep Alice and Bob locked — safe, because nothing is committed or visible.
2. The next transaction T2 that touches Alice or Bob hits an intent, follows its pointer to the record on Range A, and reads the status.
3. `PENDING` + expired heartbeat ⇒ T2 **atomically flips the record to `ABORTED`** (a normal Raft write on Range A, served by whichever node leads it now).
4. T2 **resolves the intents** on both ranges (deletes the provisional values), **releasing the locks.** The transfer never happened — correct, it never committed. T2 proceeds.

The **symmetric branch**: if the coordinator had reached `COMMITTED` before dying, step 3 instead reads `COMMITTED`, and T2 **rolls the intent forward** into a real value — the transfer stands; the client, lacking an ack, retries and discovers it already committed (idempotent).

**Why takeover is safe — the linchpin.** The outcome is an **atomic compare-and-set on one replicated key.** If a not-actually-dead coordinator races `PENDING → COMMITTED` against recovery's `PENDING → ABORTED`, both operate on the *same key in the same Raft group*; Raft linearizes them, **exactly one wins**, the loser is rejected. There is nothing to *deduce* from scattered participants (3PC's fatal move) — there is one record, and you CAS it. The deepest version: an intent becomes a *visible* committed value only **by reference to** a `COMMITTED` record, so no participant ever "commits locally" on a message a crash could lose — visibility is always derived from that one replicated record. The **only** residual stall is a *majority of the record's range* being down — the irreducible consensus bound, not a single coordinator.

### Latency in practice

Naive 2PC-over-Raft is two sequential consensus rounds (replicate the intents, then replicate the record flip). Two optimizations matter in follow-up questions:

- **Parallel Commit (CockroachDB).** Write the record in a `STAGING` state listing the intent keys and replicate the intents *in parallel*; the transaction is **implicitly committed** the moment the record is `STAGING` *and* all listed intents are replicated — collapsing the critical path to roughly **one** consensus round. A recoverer that finds `STAGING` treats it as committed iff all intents are present, otherwise aborts.
- **Coordinator co-located with a participant leader**, so the coordinator hop is often a local call rather than a network round trip.

CockroachDB times all this with **hybrid logical clocks** plus a max-offset assumption; Spanner with **TrueTime** and commit-wait — the bridge into distributed isolation (Beat 12).

> A modern distributed transaction is **2PC for the agreement, Raft/Paxos for the durability of every step of that agreement.** That composition — not a new protocol — is what makes it non-blocking. The price is latency, paid in Beat 11.

---

## Beat 11 — The cost model: round trips, fsyncs, and the lock-hold ceiling

Distributed commit is correct and it is expensive, and the expense has a shape you can compute. This is the beat that earns staff signal, because it converts "2PC is slow" into numbers and a capacity ceiling.

![The commit cost: round trips, fsyncs, and the lock-hold throughput ceiling](./assets/distributed-transactions/10-commit-cost.svg)

**The latency floor.** A single-node commit is one forced log write — call it an fsync, ~0.1–1 ms on power-loss-protected NVMe. A 2PC commit is, at minimum:

```text
commit_latency ≈ 2 × RTT(coordinator↔participants)     // prepare round + commit round
              + fsync at each participant (×2: prepare, commit)
              + fsync at coordinator (decision)
```

If each participant is *replicated*, every one of those forced writes is no longer a local fsync — it is a consensus round to a majority of that group, i.e. another `RTT` to the group's followers:

```text
replicated_commit_latency ≈ 2 × RTT(coordinator↔leaders)
                          + 2 × RTT(leader↔followers, intra-group consensus)
```

Now substitute real network numbers and the design space appears:

| Topology | One-way RTT | Rough 2PC-over-consensus commit |
| --- | --- | --- |
| Same availability zone | ~0.3–0.5 ms | ~1–3 ms |
| Cross-AZ, one region | ~1–2 ms | ~4–10 ms |
| Cross-region (e.g. us-east ↔ us-west) | ~30–70 ms | **~120–300 ms** |
| Intercontinental | ~70–150 ms | **~300–600 ms** |

The cross-region row is the whole game. A distributed transaction that spans regions is 4–6× the cross-region RTT, because you pay for two 2PC phases *and* each phase waits on a cross-region consensus quorum. This is why Spanner is engineered to keep a transaction's participant leaders **in the same region** whenever possible, and why "just make it strongly consistent across regions" is a sentence that should make you flinch about latency.

**The lock-hold ceiling — the number that actually bounds your design.** Recall Beat 5: locks are held from prepare to commit-applied, i.e. for the entire `commit_latency`. For any **single contended key**, transactions serialize, so:

```text
max_throughput_per_contended_key ≈ 1 / lock_hold_time ≈ 1 / commit_latency
```

Make it concrete. A hot row (a popular seller's inventory count, a shared counter, a celebrity's follower row) updated under cross-region 2PC with a 150 ms commit latency tops out at:

```text
1 / 0.150 s ≈ 6.7 transactions per second — for that one key, no matter how many cores you own.
```

That ceiling is invisible in a load test that spreads writes across many keys and lethal the moment real traffic concentrates on one. It is the single most important number in distributed-transaction design, and the reason the rest of the note is about *avoiding* contended distributed commits: co-locate the contended data on one shard (Beat 16), or relax the consistency model (Beats 13–15) so the hot key isn't held across a network round trip.

The CAP framing, stated correctly so you don't get dinged: 2PC chooses **C over A**. Under a partition that isolates the coordinator or a participant majority, it **blocks** — it sacrifices availability to preserve agreement. That is the right default for money and inventory and the wrong default for a "like" count.

---

## Beat 12 — Distributed isolation: a snapshot that spans shards

Atomic commit (Beats 3–11) is about **writes** landing all-or-nothing. It says nothing about what **readers** see. On one node, MVCC gives a reader a consistent snapshot for free (see the [isolation note](../transaction-isolation-and-mvcc.md)). Across shards, snapshots don't compose for free, and the failure is its own anomaly.

![A torn read across shards, fixed by a global commit timestamp](./assets/distributed-transactions/11-cross-shard-snapshot.svg)

The torn read: Alice's transfer commits on shard A at A's local clock-time and on shard B at B's local clock-time. A reporting query reads shard A *after* the debit landed and shard B *before* the credit landed. It observes $60 missing — the exact inconsistent state 2PC was supposed to prevent, except 2PC only guaranteed the *writes* were atomic, not that a *reader* sees a consistent cut across shards. Each shard's MVCC snapshot is internally consistent; there is no shared notion of "the same instant" across shards to anchor them to.

The fix is a **globally meaningful commit timestamp** so that "read as of T" means the same cut on every shard. The industry has four named answers; know the trade-offs:

| Approach | How it gets a global order | Cost / catch |
| --- | --- | --- |
| **Spanner — TrueTime** | GPS + atomic clocks expose a bounded uncertainty interval `[earliest, latest]`, ε≈1–7 ms. Commit picks `s ≥ TT.now().latest` then **commit-waits** until `TT.now().earliest > s` before releasing locks. | Externally consistent (linearizable) reads. Costs the commit-wait (~2ε) on every read-write txn; needs special hardware. |
| **Percolator (Google)** | A single global **Timestamp Oracle** hands out monotonically increasing `start_ts`/`commit_ts`; snapshot isolation; client-driven 2PC over Bigtable with a designated *primary lock* per txn for atomic state flips. | The oracle is a centralized sequencer (made HA, but a throughput focus point). Lazy lock cleanup on read. |
| **CockroachDB — HLC + uncertainty** | Hybrid logical clocks plus a configured max offset; a read that sees a value inside its **uncertainty window** restarts ("read refresh") to avoid returning a stale-but-newer value. | No special hardware. Serializable, but not the same external-consistency guarantee as TrueTime for causally-unrelated txns. Restarts add tail latency under contention. |
| **Calvin (deterministic)** | A Paxos-replicated **sequencing layer** orders all transactions into a global log *first*; every replica then executes that order deterministically. | No 2PC for the *outcome* — agreement on the input order replaces agreement on the commit decision. Needs read/write sets known up front (or a recon step). |

The unifying idea worth stating out loud: **distributed isolation is the problem of agreeing on a single timeline.** TrueTime buys the timeline with hardware-bounded physical clocks; Percolator and CockroachDB buy it with a logical sequencer or logical clocks; Calvin buys it by agreeing on order before execution instead of agreeing on outcome after. Whichever you pick, a cross-shard *consistent read* is not free — it costs either a wait (commit-wait), a hop (oracle), a restart (uncertainty), or a pre-ordering (Calvin).

> A snapshot is a promise about a single point in time. On many machines, "a single point in time" is the thing you have to manufacture — and manufacturing it is the cost of distributed isolation.

---

## Beat 13 — When commit is too expensive: the Saga pattern

Beats 11–12 priced strong distributed transactions: cross-service or cross-region atomic commit can cost hundreds of milliseconds and cap contended throughput at single digits per second. For long-lived, cross-service, or cross-organization business processes, that price — and the requirement that every participant support 2PC/prepare — is often unpayable. Booking a trip touches a flight service, a hotel service, and a car service, each owned by a different team or company, none of which will hold a prepared lock for the minutes a human takes to confirm. You cannot 2PC across the internet.

The escape hatch is the **Saga** (Garcia-Molina & Salem, 1987): model the business transaction as a **sequence of local transactions**, each committed independently and immediately, where every step `Tᵢ` has a **compensating transaction** `Cᵢ` that semantically undoes it.

![A saga: forward steps each commit locally, compensations unwind on failure](./assets/distributed-transactions/12-saga-compensation.svg)

```text
Forward:   T1 book flight → T2 book hotel → T3 book car → done
Failure at T3:  run C2 (cancel hotel) → C1 (cancel flight)  → saga aborted
```

The defining shift from 2PC: a saga **never holds a distributed lock.** Each `Tᵢ` commits locally and releases its locks right away. There is no prepared state, no blocking, no coordinator holding the system hostage. In exchange, you give up atomicity-as-invisibility: the intermediate states *are visible*, and "undo" is a new compensating action that runs forward, not a rollback of a log.

**Backward vs forward recovery.** Backward recovery compensates the already-completed steps (cancel the hotel, then the flight). Forward recovery retries the failed step until it succeeds — used when the step *must* eventually happen (charging an account that is only temporarily down). Most sagas compensate backward up to a pivot, then push forward after it (Beat 14).

### Orchestration vs choreography

The other axis — *who decides what runs next* — is the saga design decision interviewers probe, so know both shapes cold. Take the canonical e-commerce flow: **Order → Payment → Inventory → Shipping.**

![Choreography versus orchestration for a saga](./assets/distributed-transactions/13-saga-orchestration-choreography.svg)

**Choreography — services react to events, no central brain.** Each service runs its local transaction and **publishes a domain event**; the next service **subscribes** to that event and reacts. Order publishes `OrderCreated` → Payment charges and publishes `PaymentCompleted` → Inventory reserves and publishes `StockReserved` → Shipping ships. On failure a service emits a `*Failed` event that earlier services subscribe to and run their compensations against. No coordinator exists; the saga is an emergent property of who-listens-to-what.

- **Good:** loose coupling, no central component to build or run, natural for 2–3 steps.
- **Bad:** the saga's logic is **smeared across every service**, so "where is this order, and why is it stuck?" has no single answer; event chains can form **cycles**; and the flow is hard to test or monitor as one unit.

**Orchestration — a central orchestrator drives every step.** A **saga orchestrator** (a state machine, usually a [workflow engine](../buckets/workflow-engine-as-a-service-hld.md) — Temporal, AWS Step Functions, Camunda) sends a **command** to each participant, awaits the **reply**, advances its state, and on failure issues **compensation commands** in reverse. Participants are dumb: execute a command, report back, know nothing about each other.

- **Good:** the whole flow lives in **one observable, testable place**; participants stay decoupled; complex branching and compensation are explicit.
- **Bad:** the orchestrator is one more service to build and operate, and there is a pull toward a **fat orchestrator with anemic participants.**

> An orchestrator is **not** a 2PC coordinator. It holds **no locks** and prepares nothing — it only sequences commands between independent, already-committed local transactions. Losing it *pauses* progress; it never blocks anyone's rows (contrast Beat 7).

| Choose | When |
| --- | --- |
| **Choreography** | 2–3 steps, simple linear flow, teams that want no shared component |
| **Orchestration** | ≥ 4 steps, branching/parallel steps, real compensation logic, or you need to *see and operate* the flow |

The default beyond a handful of steps is **orchestration** — in production, "where is this order?" must have a single answer.

Compensations must be designed, not assumed. A compensation is rarely a perfect inverse — you cannot un-send an email; you send an apology. You cannot un-ship a package; you start a return. **Compensations are semantic, idempotent, and must themselves never fail-and-stay-failed** (if `C2` can fail, it needs its own retry/forward-recovery, or the saga gets stuck half-undone). The retries lean directly on [idempotency tokens](../idempotency-tokens.md) and the at-least-once delivery machinery in the [messaging note](messaging-and-streams.md).

A saga gives you **A, C, D but not I** — atomicity (eventually, via compensation), consistency (each local txn preserves invariants), durability (each commits), but **no isolation.** That missing I is not a footnote. It is Beat 14.

---

## Beat 14 — Sagas have no I: the anomalies you inherit, and how to fence them

Because every saga step commits immediately and visibly, other transactions can observe and act on intermediate states that may later be compensated away. You have re-introduced, at the business level, the exact anomalies the [isolation note](../transaction-isolation-and-mvcc.md) showed at the database level — only now no database isolation level can save you, because the "transaction" spans services and minutes.

The three you must be able to name:

- **Lost update.** Saga S1 reads a value, another saga S2 overwrites it, S1's later step overwrites S2 — S2's update is lost. (Two trip bookings adjusting the same loyalty balance.)
- **Dirty read.** S2 reads a value S1 wrote in step T2 *before* S1 fails and compensates it away. S2 acted on data that, in the end, never really existed. (A dashboard bills a customer for an order that gets cancelled.)
- **Fuzzy/non-repeatable read.** S2 reads the same datum twice during S1's run and sees it change underfoot.

The staff-level framing of saga structure comes from a transaction taxonomy (Garcia-Molina; popularized by Caitie McCaffrey and Chris Richardson). Every step is one of three kinds, split around a single **pivot**:

![Saga step taxonomy: compensatable, pivot, retriable](./assets/distributed-transactions/14-saga-taxonomy.svg)

- **Compensatable transactions** — steps before the pivot. Each can be undone by a compensation if a later step fails.
- **The pivot transaction** — the point of no return. Once it commits, the saga *will* run to completion; if it aborts, the whole saga compensates. Choose it deliberately: it's the last reversible decision, or the first irreversible one (the actual money capture, the physical ship).
- **Retriable transactions** — steps after the pivot. They are designed to **always eventually succeed** (idempotent, no business reason to fail), so the saga never needs to compensate past the pivot.

Structuring a saga as *[compensatable...] → pivot → [retriable...]* is what makes its failure handling tractable: before the pivot you can always back out; after it you can always push forward; you never face "I need to undo something that can't be undone."

To control the missing-isolation anomalies, you apply **countermeasures** (Richardson's catalog) — these are the staff-level vocabulary:

| Countermeasure | What it does | Use when |
| --- | --- | --- |
| **Semantic lock** | Mark the record with an in-progress flag (e.g. `ORDER_PENDING`); other sagas see the flag and wait, reject, or branch. | The most common; turns an invisible dirty read into an explicit, handled state. |
| **Commutative updates** | Design operations so order doesn't matter (increment/decrement instead of set), so a lost update can't occur. | Counters, balances where +/- commutes. |
| **Pessimistic view** | Reorder saga steps so the riskiest (most-likely-to-be-dirty-read) update happens last, shrinking the exposure window. | When a specific read is high-stakes. |
| **Reread value** | Optimistic check: re-read and compare (version/`updated_at`) before writing; abort and restart on mismatch. | Lost-update protection without locks. |
| **Version file / by value** | Record operations so they can be reordered/replayed; or route high-risk requests to 2PC and low-risk to sagas by value. | Mixed-criticality flows. |

> A saga trades the database's invisible, automatic isolation for **explicit, application-level isolation you design by hand.** The semantic lock plus the pivot/retriable structure is most of that design. If a candidate proposes "we'll use sagas" and cannot say how they'll prevent dirty reads, they've described the happy path only.

---

## Beat 15 — The dual-write returns: outbox, CDC, and "exactly once"

Beat 1's dual-write was two databases. The most common production instance is subtler: a service must **update its database and publish an event** ("order placed") so other services react. These are two systems — the DB and the broker — and writing to both is the dual-write, with all of Beat 1's failure modes. You cannot wrap a Postgres commit and a Kafka publish in one atomic action.

The standard fix is the **transactional outbox**, and it's elegant because it converts a distributed-atomicity problem back into a *local* one:

![The transactional outbox: one local commit, then a relay publishes](./assets/distributed-transactions/15-outbox.svg)

```sql
BEGIN;
  INSERT INTO orders (id, status, ...) VALUES (...);      -- the business write
  INSERT INTO outbox (id, topic, payload) VALUES (...);   -- the "I will publish" record
COMMIT;                                                   -- ONE local transaction → atomic
```

The business row and the intent-to-publish are written in **one local transaction**, so they are atomic by the single-node guarantee you already trust. A separate **relay** then reads the outbox and publishes to the broker:

- **Polling relay** — a worker `SELECT`s unpublished rows, publishes, marks them sent. Simple; adds poll latency and DB load.
- **CDC relay** — a change-data-capture tool (Debezium et al.) tails the database's replication log and publishes outbox inserts. Lower latency, no polling load, but operationally heavier. (See [messaging §15](messaging-and-streams.md) for the outbox/CDC mechanics in depth.)

Now the honest part, because "exactly once" is the phrase interviewers use to bait you. The relay can crash after publishing but before marking the row sent → it republishes on restart. So delivery is **at-least-once**, not exactly-once. The system achieves *effectively* exactly-once only by pairing at-least-once delivery with an **idempotent consumer** that dedups on a stable event ID:

```text
effective-exactly-once  =  at-least-once delivery  +  idempotent consumer (dedup by event ID)
```

This is the same contract as everywhere else in distributed systems — there is no true exactly-once delivery over an unreliable network; there is at-least-once plus idempotency, which is observationally equivalent and the only thing actually achievable. (The same equivalence shows up in the [messaging note](messaging-and-streams.md) and is enforced with [idempotency tokens](../idempotency-tokens.md).)

> The outbox doesn't make publishing atomic with the DB write. It makes a *promise to publish* atomic with the DB write, then delivers that promise at-least-once. Idempotency on the consumer turns at-least-once into "looks exactly once." Anyone who says "exactly once" without saying "idempotent consumer" hasn't shipped it.

---

## Beat 16 — The decision framework: how to not need a distributed transaction

Here is the staff move the whole note has been building toward. The best distributed transaction is the one you designed out of existence. When a problem looks like it needs cross-node atomicity, walk this ladder **top to bottom** and stop at the first rung that holds.

![Decision tree: from co-location to 2PC to saga](./assets/distributed-transactions/16-decision-tree.svg)

1. **Can the data be co-located on one shard?** Choose a partition key (or a *colocation* / entity-group key) that puts the rows that must change together on the **same node**, and the cross-node problem evaporates into a local transaction. A bank that shards by `customer_id` makes "transfer between two of my own accounts" local; a marketplace that colocates an order with its line items makes "place order" local. This is the single highest-leverage move and the one strong candidates reach for first. (See [partitioning and sharding](partitioning-and-sharding.md) and [data modeling and key design](data-modeling-and-key-design.md).)

2. **Can the operation be made a single idempotent write that fixes itself on retry?** If atomicity is really "this one effect must happen exactly once," an [idempotency key](../idempotency-tokens.md) plus a retry loop is far cheaper than a protocol.

3. **Does it truly need cross-shard atomic commit with isolation (money, inventory, double-booking)?** Then **2PC over a consensus-replicated store** (Beat 10) — Spanner, CockroachDB, YugabyteDB. Accept the latency (Beat 11) and keep participants in one region. Pay this cost only where a torn state is a correctness incident.

4. **Is it a multi-step business process across services, tolerant of brief visible intermediate states?** Then a **saga** (Beats 13–14) with explicit semantic locks and a clear pivot. Cross-service, cross-org, long-lived → saga, not 2PC.

5. **Is one side just "tell others what happened"?** Then a **transactional outbox** (Beat 15) + idempotent consumers. Eventual consistency, no distributed lock.

The recognition signals, compressed into a table you can recall under pressure:

| Signal in the prompt | Reach for |
| --- | --- |
| "Transfer between two accounts," strong consistency, low latency, same region | Co-locate → local txn (rung 1) |
| "Exactly once charge," single effect | Idempotency key + retry (rung 2) |
| "Reserve inventory and take payment atomically," correctness-critical, must not oversell | 2PC over consensus store (rung 3) |
| "Book flight + hotel + car across services," human-in-the-loop, minutes-long | Saga + compensations (rung 4) |
| "When an order is placed, notify shipping/analytics/email" | Outbox + idempotent consumers (rung 5) |

> The interview trap is to leap to "we'll use two-phase commit" the moment data spans nodes. The staff answer is the opposite reflex: *can I make this not span nodes for the atomic part?* Distributed transactions are a last resort with a price tag, not a default.

---

## Beat 17 — Production failure modes catalog

The incidents that actually page you. Each is a thing to monitor and a thing to mention.

| Failure mode | What happens | Defense |
| --- | --- | --- |
| **Coordinator amnesia** | Coordinator loses its decision log (single disk, no replication) → in-doubt participants can never learn the outcome; permanent block or heuristic guess. | Replicate the transaction record via consensus (Beat 10). Never single-disk the coordinator. |
| **Blocking lock storm** | Coordinator down 30 s → prepared participants hold hot-row locks → lock-wait queues fan out fleet-wide (Beat 7). | Short coordinator-recovery SLO; replicated coordinator; lock-wait timeouts with abort; alert on in-doubt-txn age. |
| **Heuristic split** | Operator force-commits one in-doubt branch and force-aborts another (XA `XA_HEURMIX`) → AC1 violated, data diverges. | Avoid manual heuristics; make recovery automatic; reconcile + alert if a heuristic was ever issued. |
| **Clock-skew commit-wait breach** | TrueTime ε spikes (bad GPS/NTP) → commit-wait too short → external consistency violated. | Monitor ε; refuse to commit if ε exceeds a ceiling (Spanner does); tight NTP/GPS ops. |
| **Zombie coordinator after GC pause** | Old coordinator pauses, a new one takes over, old one wakes and issues stale commit/abort. | **Fencing tokens / epochs** so stale messages are rejected (see [fencing](consensus-leases-and-fencing.md)). |
| **Saga stuck half-undone** | A compensation `Cᵢ` fails and stays failed → business state neither done nor cleanly undone. | Compensations must be idempotent + retried (forward recovery); alert on stuck sagas; dead-letter + human runbook. |
| **Saga dirty-read damage** | Another actor acted on an intermediate state that got compensated away (Beat 14). | Semantic locks; pivot/retriable structure; pessimistic ordering of risky steps. |
| **Outbox lag / silent stall** | Relay falls behind or dies → events delayed or undelivered while DB writes look fine. | Monitor outbox depth & oldest-unpublished age; alert; idempotent consumers absorb the eventual flood. |
| **Cross-region latency cliff** | A txn quietly starts spanning regions → commit latency jumps to hundreds of ms, contended throughput collapses (Beat 11). | Pin participant leaders to one region; alert on cross-region 2PC; capacity-plan by lock-hold time. |

---

## Beat 18 — Interview framing and staff signals

**The five-sentence framing.** When a prompt needs cross-node consistency, say this shape: *"First I'd try to co-locate the atomically-coupled data on one shard so this is a local transaction. If it genuinely must span shards and isolation is correctness-critical — money, inventory — I'd use 2PC over a consensus-replicated store like Spanner/CockroachDB, accepting ~Nms commit latency and keeping leaders in one region. If it's a multi-service business process that tolerates brief visible intermediate states, I'd use a saga with compensations, a clear pivot, and semantic locks for isolation. For 'notify others when X happened,' a transactional outbox plus idempotent consumers. And I'd treat exactly-once as at-least-once-plus-idempotency, because that's the only thing actually achievable."*

**Clarifying questions that change the design (S5).** Ask these before committing to a mechanism:

- Must the coupled writes be **mutually invisible until commit** (true isolation), or is a brief visible intermediate state acceptable? → 2PC vs saga.
- Same region or **cross-region**? → sets the latency/throughput ceiling (Beat 11).
- Is the cross-node part **contended on a hot key**, or spread across keys? → decides whether the lock-hold ceiling even matters.
- Do all participants **support prepare/2PC**, or are some third-party services? → can't 2PC the internet → saga.
- What is the **failure semantics the business needs** — can a step be compensated, or is it irreversible (the pivot)?

**The staff signals (S1–S5) for this topic:**

- **[S1] Migration playbook.** How to evolve from a working single-shard design to a sharded one without a flag day: introduce idempotency keys first; add the outbox before splitting; move to 2PC-over-consensus only for the truly-coupled writes; backfill with double-writes guarded by a feature flag and reconcile.
- **[S2] Cost model.** Commit latency from RTTs and fsyncs; the `1 / lock_hold_time` contended-throughput ceiling; cross-region as a 4–6× multiplier. Be able to compute the hot-key TPS cap on a whiteboard.
- **[S3] Team boundary design.** Atomic coupling is a Conway's-law signal: data that must commit together wants to live in one service/shard. If two teams' services must 2PC constantly, the service boundary is probably cut in the wrong place — that's a re-org argument, not just an architecture one.
- **[S4] What not to build.** Don't build 3PC. Don't build cross-region 2PC for non-critical data. Don't promise exactly-once. Don't 2PC across third-party APIs. Don't hand-roll a coordinator on a single disk.
- **[S5] Clarifying checklist.** The five questions above.

---

## Beat 19 — One sentence to take with you

> A local `COMMIT` is atomic because one machine owns one log and one fsync; **distributed atomicity is the work of rebuilding that single decision across machines that fail independently** — 2PC builds it but blocks on the coordinator, consensus makes the decision survive the coordinator's death, isolation across shards requires manufacturing a shared timeline, and the senior reflex is to co-locate, idempotently retry, or saga your way out so you pay for true cross-node commit only where a torn state is an actual incident.

---

## Drill questions

1. A teammate proposes fixing the Beat 1 dual-write by "wrapping both account updates in a try/catch and retrying the failed one." Give two distinct scenarios where this still corrupts the ledger, and name the property (AC1–AC5) each one violates.
2. Walk the 2PC recovery action for all five crash points in Beat 6 from memory. For the in-doubt participant case, explain why the cooperative termination protocol helps but cannot guarantee termination.
3. Explain to a skeptical senior engineer why 3PC is not the answer to the blocking problem, using a concrete partition scenario that produces a committed-here / aborted-there split.
4. State the sense in which "2PC is Paxos Commit with F = 0," and use it to explain precisely why 2PC blocks and consensus-backed commit does not.
5. A hot inventory row for a flash sale is updated under cross-region 2PC with a 120 ms commit latency. Compute the maximum sustained TPS on that single row, then propose two design changes that raise the ceiling without weakening correctness.
6. Two shards each run internally-consistent MVCC, yet a cross-shard report observes money that has left the system. Explain the anomaly and how a global commit timestamp (pick TrueTime or an HLC-with-uncertainty) removes it — including what that fix costs on the write path.
7. Design the saga for "book flight + hotel + car." Identify the pivot, classify each step as compensatable/pivot/retriable, and name the specific countermeasure you'd use to prevent another booking from dirty-reading a hotel reservation that later gets compensated.
8. A PM asks for "exactly-once order events to the analytics service." Write the one-line contract you'd actually commit to, and describe the producer-side and consumer-side mechanisms that make it true.
9. You join a team where two microservices perform XA 2PC against each other on nearly every request and on-call is miserable. Frame the fix as a team-boundary / data-colocation argument (S3), not just a code change.

---

## Further reading

- Gray & Lamport, *Consensus on Transaction Commit* (2006) — the Paxos Commit construction and the "2PC is the F=0 case" framing.
- Bernstein, Hadzilacos & Goodman, *Concurrency Control and Recovery in Database Systems* (1987) — the AC1–AC5 atomic-commit spec, presumed-abort/presumed-commit, cooperative termination.
- Skeen, *Nonblocking Commit Protocols* (1981) — 3PC and its synchronous-model assumptions.
- Garcia-Molina & Salem, *Sagas* (1987) — the original; compensations and the long-lived-transaction motivation.
- Corbett et al., *Spanner: Google's Globally-Distributed Database* (2012) — TrueTime, commit-wait, 2PC over Paxos groups.
- Peng & Dabek, *Large-scale Incremental Processing Using Distributed Transactions and Notifications* (Percolator, 2010) — snapshot-isolation 2PC over Bigtable, the timestamp oracle.
- Thomson et al., *Calvin: Fast Distributed Transactions for Partitioned Database Systems* (2012) — deterministic ordering instead of commit-time agreement.
- CockroachDB design docs — write intents, the transaction record, Parallel Commit, HLC and uncertainty intervals.
- Richardson, *Microservices Patterns* (2018) — the saga countermeasure catalog and the orchestration/choreography trade-off.
- Kleppmann, *Designing Data-Intensive Applications*, ch. 9 — the practical synthesis of the above.

---

## One-page memory anchor

```text
The problem:
  local COMMIT is atomic (one log, one fsync). Across machines there is no shared log.
  Atomic commit = all commit or all abort despite independent failures.
  AC1 agreement · AC2 stability · AC3 validity · AC4 non-triviality · AC5 termination

2PC:
  Phase 1 PREPARE → votes; force-write prepare record; "prepared" = surrendered autonomy.
  Phase 2 coordinator force-writes COMMIT (★ commit point) → broadcast → ACK → END.
  Safe (AC1–AC4) always. Blocks (AC5) if coordinator dies → prepared participants hold locks.
  Presumed abort: no record = abort. Cooperative termination: ask peers (helps, not enough).

3PC:
  adds PRE-COMMIT so a new coordinator can deduce the outcome. Non-blocking ONLY under
  synchronous network + no partitions. Under a partition → split-brain (AC1 broken). Dead.

The fix = consensus:
  Paxos Commit: replicate votes/decision across 2F+1 acceptors. Survives F failures.
  2PC = Paxos Commit with F=0 (one acceptor) → that's exactly why it blocks.
  Spanner/CockroachDB: 2PC across shards, each shard a Raft/Paxos group; prepared writes
  (intents) and the txn record are majority-replicated → non-blocking in practice.

Cost:
  commit ≈ 2×RTT + fsyncs; replicated ≈ 2×RTT(leaders) + 2×RTT(consensus).
  cross-region = 4–6× the cross-region RTT (~120–600 ms).
  LOCK-HOLD CEILING: max TPS per contended key ≈ 1 / commit_latency. Hot key + WAN = single digits.
  2PC chooses C over A: blocks under partition.

Isolation across shards:
  per-shard MVCC doesn't compose → torn reads. Need a shared timeline:
  TrueTime+commit-wait (Spanner) · timestamp oracle (Percolator) · HLC+uncertainty (CRDB) ·
  pre-ordering (Calvin). A consistent cross-shard read is never free.

Escape hatches:
  Saga = local txns + compensations. No distributed lock. A,C,D but NO isolation.
    structure: [compensatable...] → PIVOT → [retriable...]; countermeasure = semantic lock.
    orchestration (central, default) vs choreography (event-driven).
  Outbox = business write + "publish" row in ONE local txn; relay (poll/CDC) ships it.
    exactly-once = at-least-once delivery + idempotent consumer. Nothing else is real.

Decision ladder (stop at first that holds):
  1 co-locate on one shard → local txn      2 idempotent single write + retry
  3 2PC over consensus store (money/inventory, accept latency, one region)
  4 saga (cross-service, tolerates visible intermediate state)
  5 outbox + idempotent consumers (just notify others)

One sentence:
  Distributed atomicity is rebuilding one machine's single COMMIT decision across machines
  that fail independently — and the staff move is to co-locate / idempotent-retry / saga your
  way out so you pay for true cross-node commit only where a torn state is a real incident.
```
