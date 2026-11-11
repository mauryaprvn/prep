# Distributed Transactions

A local transaction gives you one place to commit coupled changes. **ACID** is atomicity, consistency, isolation and durability, and a local transaction can provide those properties under the database's isolation, constraint, and durability configuration. The application still defines and preserves its business invariants.

![ACID: local transaction properties, and which letters this note fights for](./assets/distributed-transactions/00-acid-properties.svg)

When coupled writes span independent transaction managers, such as two shards or a database and a broker, a local commit cannot decide both outcomes: there is no shared log, no single fsync, no process that can see both sides at once, and either side can crash or be partitioned independently. Atomicity is the first casualty (a half-done money transfer, section 1); Isolation is the second (a reader that sees a torn cross-shard state, section 12). Atomic commit coordinates the outcomes; isolation controls what concurrent operations may observe. First check whether you can keep the coupled writes in one local transaction.

Three notes sit underneath this one:

- [Transaction Isolation Levels and MVCC](01-transaction-isolation-and-mvcc.md): what atomicity and isolation mean on one node. Distributed transactions are the multi-node sequel.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): the substrate. The real fix for the blocking problem in section 7 *is* consensus.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): the outbox, CDC, and idempotency machinery that section 15 leans on.


## 1. The dual-write that loses money

Two accounts, two shards. Alice's balance lives on shard A, Bob's on shard B because the bank sharded by account ID. Alice transfers $60 to Bob. The naive code does the obvious thing:

```go
// THE BUG. Two independent local transactions, no atomic bracket around them.
func transfer(ctx context.Context, from, to AccountID, amount Money) error {
    if err := shardOf(from).Debit(ctx, from, amount); err != nil {
        return err // nothing committed yet, safe
    }
    // <-- process crashes here, or the network to shard B is down -->
    if err := shardOf(to).Credit(ctx, to, amount); err != nil {
        return err // DISASTER: the debit already committed
    }
    return nil
}
```

Each call is a perfectly good single-node transaction. `Debit` commits durably on shard A. Then the process is OOM-killed, or shard B is mid-failover, or a GC pause stretches past the RPC deadline. The credit never runs. The system is now in a state no single-node transaction could ever produce: $60 has left the universe.

![A dual-write that half-commits and loses money](./assets/distributed-transactions/01-dual-write-failure.svg)

The failure is not a bug in `Debit` or `Credit`. Both are correct. The bug is structural: there is no point in this code where both mutations are simultaneously *provisional*. The instant `Debit` returns, it is committed and visible. Shard A has no idea shard B exists, and nothing can tell shard A to take it back atomically with shard B's success.

Flip the order and you get a different, equally bad failure: credit first, crash, and you've minted $60. Wrap both in a retry loop and a crash after the debit re-runs the debit on retry, now Alice is down $120. Every reordering and every naive retry produces a different way to corrupt the ledger.

State the goal precisely, because the rest of the note is about achieving it:

Atomic commit: across all participants, either every one commits its part or every one aborts its part, even though each can fail independently and the network can lose any message.

That is the property a local `COMMIT` gives you for free on one machine. Across machines, you have to build it. The protocols that build it are the subject of sections 3 to 11. The reasons you might choose *not* to build it are sections 13 to 16.


## 2. Why retries and queues are not atomicity

Before building a protocol, kill the two workarounds every engineer reaches for first, because an interviewer will expect you to dismiss them cleanly.

"Just retry the second write until it succeeds." Retrying turns a lost update into a different bug. If the debit committed and the credit failed, retrying the credit *can* work, but only if the credit is idempotent and the retry actually runs. If the process died, there is no retry loop left alive to run it. You have moved the durability of the recovery action into the same volatile process whose death caused the problem. Retries are necessary (everything here assumes them) but they are a delivery mechanism, not an atomicity mechanism. See [idempotency tokens](04-idempotency-tokens.md) for why every retried write needs a dedup key.

"Just put it on a queue." Publishing "credit Bob $60" to a durable queue feels safer. The broker won't lose it. But now you have *two* systems to keep in sync: the debit in shard A and the message in the broker. Writing to both is the very dual-write you started with, one layer down. If the debit commits and the publish fails, the credit never happens; if the publish commits and the debit's transaction rolls back, you credit Bob for a debit that never occurred. The queue relocated the problem; it did not solve it. (section 15 shows the actual fix, the transactional outbox, which makes the DB write and the "I will publish" record atomic *because they share one local transaction*.)

The through-line: you cannot assemble atomicity across two systems out of two independently-durable writes. You need a single point that durably decides the outcome for everyone, and a protocol that lets every participant discover that decision and survive crashes in the middle. That is what the next beats build.


## 3. The five properties atomic commit requires

The atomic commit problem has a precise specification, due to Gray and later sharpened by Bernstein, Hadzilacos, and Goodman. A set of **participants** (also called cohorts or resource managers) each did some work and now hold a *vote*: can I commit my part, or must I abort? A **coordinator** (transaction manager) collects votes and announces one outcome. The protocol must guarantee:

![The atomic commit problem: coordinator, participants, and the five properties](./assets/distributed-transactions/02-atomic-commit-problem.svg)

| # | Property | Plain English |
| --- | --- | --- |
| AC1 | Agreement | No two participants decide differently. Not "commit here, abort there." |
| AC2 | Stability | A decision, once reached, is final. You cannot un-commit. |
| AC3 | Validity | Commit is possible only if all participants voted Yes. One No forces a global abort. |
| AC4 | Non-triviality | If all voted Yes and no failures occur, the decision is Commit. (Rules out a protocol that always aborts.) |
| AC5 | Termination (liveness) | Every non-faulty participant eventually decides. No one waits forever. |

AC1–AC4 are **safety**: nothing bad happens. AC5 is **liveness**: something good eventually happens. The cruel result you will spend sections 7 to 9 on:

Two-Phase Commit satisfies AC1–AC4 always, but satisfies AC5 only while the necessary coordinator and participants can recover and communicate. A single coordinator failure can violate termination. Participants block, holding locks, unable to decide.

This is not a quality-of-implementation issue. It is fundamental, and it rhymes with the FLP impossibility result and the consensus story in the [consensus note](05-consensus-leases-and-fencing.md): a prepared participant cannot safely invent an outcome while the durable decision is unavailable. The fix is to make the *decision itself* fault-tolerant, which is consensus (section 9). Hold that thought; first, the mechanism everyone actually ships.


## 4. Two-Phase Commit

Two-Phase Commit (2PC) is the canonical atomic commit protocol. Two phases, two round trips, one durable decision.

![Two-Phase Commit happy path with the durable log points marked](./assets/distributed-transactions/03-2pc-happy-path.svg)

Phase 1, voting (also called prepare). The coordinator sends `PREPARE` to every participant. Each participant does all the work it can *short of committing*: validates, acquires locks, and force-writes a **prepare record** to its own durable log containing enough redo/undo information to either finish or roll back after a crash. Then it replies:

- `VOTE-YES`: "I am prepared. I have durably logged everything. I surrender my right to abort on my own. I will do whatever you decide."
- `VOTE-NO`: "I cannot commit (constraint violation, deadlock, lock timeout). I have already rolled back my part."

A `VOTE-NO` (or a timeout waiting for a vote) lets the coordinator decide `ABORT` immediately.

**Phase 2, Decision.** If and only if every participant voted Yes, the coordinator force-writes a `COMMIT` record to its own log. That write is the commit point: the instant the transaction is irrevocably committed, before any participant has been told. It then sends `COMMIT` to all participants. Each durably records the commit outcome before exposing committed changes and releasing transactional locks, then replies `ACK`. The exact redo and visibility mechanics depend on the engine. Once all acks arrive, the coordinator writes an `END` record and forgets the transaction.

For Alice's transfer, the happy path is:

```text
Coordinator → A: PREPARE        Coordinator → B: PREPARE
A: lock Alice's row, log prepare, reply VOTE-YES
B: lock Bob's row,   log prepare, reply VOTE-YES
Coordinator: all YES → force-write COMMIT  (★ commit point)
Coordinator → A: COMMIT          Coordinator → B: COMMIT
A: durably log commit, expose debit, release lock, ACK
B: durably log commit, expose credit, release lock, ACK
Coordinator: all ACK → write END
```

Two properties make this work where the naive code failed. First, between the two phases, both mutations are simultaneously provisional: locked and durably recoverable, with changes not yet committed or externally visible. That is the window the dual-write never had. Second, the outcome is decided in exactly one place at one instant: the coordinator's `COMMIT` log write, so AC1 (agreement) is structural: there is only one decision to agree on.

The thing that makes 2PC actually correct under crashes is not the message flow, it's what "prepared" means and what each log record lets a recovering process conclude. That is section 5.


## 5. The prepared state

The single most important state in all of distributed transactions is **prepared**. When a participant votes Yes, it transitions into a state with a brutal property:

> [!IMPORTANT]
> A prepared participant has given up the right to decide its own fate. It cannot commit (others may have voted No) and it cannot abort (the coordinator may already have committed). It must hold its locks and wait for orders, and it must survive a crash without forgetting that it is waiting.

That is why the prepare record is force-written (fsync'd) before the Yes vote leaves the wire. If the participant crashes one millisecond after voting Yes, it must come back up, read its log, see the prepare record, and know: *I am in-doubt. I am still holding a promise. I must not touch these rows and I must ask the coordinator what happened.* A participant that voted Yes and then forgot, committed amnesia, would be free to release locks and let other transactions read or overwrite the rows, breaking AC1 the moment the coordinator says "commit."

Three consequences fall out of this, and each is a staff-level talking point:

1. Locks are held across the network round trip, not just across local work. On one machine, a row lock lasts until the transaction ends; its duration depends on the work inside that transaction. In 2PC, a row stays locked from `PREPARE` until `COMMIT` is applied, which spans the slowest participant's prepare, the coordinator's decision fsync, and the commit broadcast. Lock-hold time is now a network-and-fsync quantity, not a CPU quantity. Section 11 turns this into a throughput ceiling.

2. The coordinator's log is the system's memory. Everything hinges on the coordinator durably recording the decision before announcing it. If the coordinator can lose that log (single disk, no replication), the whole protocol's safety rests on one disk. Section 9 replaces that disk with a consensus group precisely because of this.

3. Heuristic decisions are a controlled violation of AC1. In the XA standard (the X/Open interface that lets a transaction manager drive 2PC across heterogeneous databases and brokers), an in-doubt participant that has been blocked too long can be *heuristically* resolved by an operator, forced to commit or abort without the coordinator. This is sometimes operationally necessary and is always a known correctness hazard: if the operator guesses wrong, you get exactly the "commit here, abort there" split AC1 forbids. XA even has a return code for it (`XA_HEURMIX`). The existence of this escape hatch is itself evidence of how painful section 7's blocking is in production.


## 6. Recovery from each crash point

2PC is correct only because every crash point has a defined recovery action, derived entirely from what is (or isn't) in the durable logs. Walk the matrix; this is the part interviewers probe to separate "I've heard of 2PC" from "I've operated it."

| Who crashes | When | On recovery, the rule is | Why it's safe |
| --- | --- | --- | --- |
| Participant | before writing its prepare record | No prepare record → unilaterally abort | It never promised anything; coordinator will see a missing vote and abort globally. |
| Participant | after prepare, before decision (in-doubt) | Has prepare record, no outcome → ask the coordinator and wait | It surrendered autonomy; only the coordinator knows the outcome. |
| Participant | after applying the decision | Has commit/abort record → redo/undo from log, idempotent | The decision is already durable locally; just finish. |
| Coordinator | before writing the COMMIT record | No decision logged → abort (presumed abort) | No participant can have committed, because commit follows the log write. |
| Coordinator | after COMMIT logged, before all sent | Decision logged → re-send COMMIT to everyone, idempotently | The commit point passed; participants are in-doubt waiting for exactly this. |

Two optimizations come straight out of this table and you should name them:

**Presumed abort.** If a recovering coordinator finds *no* record for a transaction, it answers any inquiry with "abort." This means the coordinator does not need to force-write an `ABORT` record or remember aborted transactions at all. Absence *is* the abort decision. It saves log writes and messages on the abort path, which is why presumed abort is the default in most implementations. (Presumed commit is the dual optimization, optimizing the commit path instead, but it requires logging the participant list before prepare and is less common.)

The cooperative termination protocol. An in-doubt participant doesn't *have* to sit on its hands waiting only for the coordinator. It can ask its peers: "Do any of you know the outcome?" If any peer has already received `COMMIT` or `ABORT`, it shares it, and the in-doubt participant unblocks. This rescues many real outages, but, critically, not all of them. If every reachable participant is also in-doubt and the coordinator is unreachable, no one knows the decision and everyone blocks. That residual case is the blocking problem, and it is not an implementation gap. It is inherent to having a single coordinator, which the next section takes up.


## 7. The blocking problem

Here is the failure that defines 2PC and motivates everything after it. Every participant voted Yes. They are all prepared, holding locks. The coordinator force-writes `COMMIT`, or maybe it didn't get that far, nobody outside knows, and then the coordinator dies (or a network partition cuts it off from the participants).

![The 2PC blocking window: a dead coordinator leaves prepared participants holding locks](./assets/distributed-transactions/04-2pc-blocking.svg)

Now put yourself in a prepared participant's position. You voted Yes. You cannot:

- Commit on your own: maybe the coordinator decided abort (it might have heard a No you didn't), and committing would violate AC1.
- Abort on your own: maybe the coordinator decided commit and already told another participant, who already released locks and exposed the committed value. Aborting now would also violate AC1.

So you wait. You hold your locks. And here is the part that makes it a production incident rather than an academic footnote: every other transaction that needs those locked rows is now blocked behind you. A coordinator outage doesn't stall one transaction. It stalls a growing fan-out of transactions that touch any row held by any in-doubt participant. Lock-wait queues build, connection pools saturate, and the latency blast radius spreads well beyond the rows the original transfer touched.

Quantify it so the interviewer sees you've felt this. If a hot row is locked by an in-doubt transaction and the coordinator is down for 30 seconds, then for 30 seconds the throughput on that row is zero, and every transaction that queued on it eats the full 30-second stall (or times out). One stuck coordinator can convert a localized failure into a fleet-wide latency event.

This is exactly the AC5 (termination) violation from section 3, now concrete:

> [!IMPORTANT]
> 2PC is a blocking protocol. The loss of a single process, the coordinator, can prevent all prepared participants from terminating, for as long as that process stays down.

The cooperative termination protocol (section 6) reduces how often you hit the *fully* stuck case but cannot eliminate it: when the coordinator and everyone who learned the decision are simultaneously unreachable, the survivors genuinely do not have the information to decide. There are exactly two honest ways out: (a) reduce the probability and duration of coordinator unavailability so close to zero that blocking is rare and short, or (b) change the protocol so the decision survives the loss of any single node. Section 8 is the famous attempt at (b) that doesn't quite work; section 9 is the one that does.


## 8. Three-Phase Commit, and the split it allows

The obvious diagnosis of section 7: participants block because, when the coordinator vanishes, an in-doubt participant cannot tell the difference between "the coordinator decided commit" and "the coordinator decided abort." Three-Phase Commit (3PC, Skeen 1981) attacks exactly that ambiguity by inserting a phase.

![Three-Phase Commit adds pre-commit; a partition still splits the decision](./assets/distributed-transactions/05-3pc-states.svg)

The phases become:

1. **CanCommit?**: coordinator asks, participants vote Yes/No (as in 2PC phase 1, but no locks-and-log "prepared" yet in the strict variant).
2. **PreCommit**: if all Yes, coordinator sends `PRE-COMMIT`; participants acknowledge and enter a *pre-committed* state. The key invariant this buys: no participant has committed yet, but every participant now knows the decision will be commit.
3. **DoCommit**: coordinator sends `DO-COMMIT`; participants commit.

The payoff: a recovery coordinator (elected after the original dies) can run a **termination rule** that 2PC could not. It polls the reachable participants:

- A known terminal decision must be preserved.
- A pre-committed state provides evidence that all participants voted Yes. Recovery must bring the surviving participants through the required state transitions before commit.
- With only waiting states and no terminal or pre-committed evidence, recovery can abort under the protocol's synchronous failure assumptions.

Because there is now a buffer state between "agreed to commit" and "committed," a termination protocol can use the reachable states together with the synchronous failure assumptions to reach a safe outcome. Polling arbitrary reachable nodes is not sufficient under partitions. Under a synchronous network with fail-stop crashes (no partitions), 3PC is non-blocking. That's the theorem, and it's why 3PC shows up in textbooks.

So why does essentially no production system ship 3PC? Two reasons, and stating both is the staff-level answer:

1. It assumes away the failure that actually happens: network partitions. 3PC's safety rests on the synchronous model, bounded message delay, reliable failure detection. Under an asynchronous network with partitions, it breaks. Suppose a partition splits the participants into two groups. One group contains pre-committed participants and elects a recovery coordinator that decides commit. The other group contains participants that never reached pre-commit, elects its own coordinator, and decides abort. When the partition heals, you have a committed-here / aborted-there split, a direct AC1 violation. 3PC traded *blocking* (a liveness failure, recoverable) for *split-brain* (a safety failure, corrupting). That is a bad trade.

2. It adds a third round trip and more forced log writes to every transaction, raising latency and lowering throughput, in exchange for a non-blocking guarantee that only holds in a failure model the real world doesn't obey.

The deep lesson, which connects directly to the [consensus note](05-consensus-leases-and-fencing.md):

You cannot get correct, non-blocking atomic commit by adding more *fixed-shape phases* to a protocol with a single decision-maker. Tolerating the loss of the decision-maker, under an asynchronous network, is the consensus problem. So use consensus.


## 9. Replacing the coordinator with consensus

2PC blocks for one reason: the decision lives in one place: the coordinator's disk, so losing that place strands every prepared participant (section 7). 3PC failed because it let *any reachable* group decide, so a partition produced two decisions (section 8). The real fix puts the decision in a majority-quorum replicated log: consensus (Paxos/Raft). The atomic-commit protocol built on it is **Paxos Commit** (Gray & Lamport, 2006).

![Single-coordinator 2PC versus a consensus-replicated commit decision](./assets/distributed-transactions/06-replicated-commit.svg)

- Each participant's **vote** goes into a consensus instance over `2F+1` acceptors (surviving `F` failures); commit = every vote decided Yes.
- Any node that reaches a majority can read the decision: no single coordinator's death can hide it.
- Liveness holds while a majority is up; losing the leader is a normal election, not a block.

Why this beats 3PC: quorum intersection. Any two majorities of a set share a node, so at most one majority can exist at a time. Under a partition only the majority side can decide; the minority blocks (safe) instead of diverging (corrupt). The new leader doesn't *deduce* the outcome from whoever it can reach (3PC's mistake). It wins a majority election and *reads the already-committed decision.* You give up the minority's availability (that's CAP), never agreement; a stale ex-coordinator can't reach a majority and is fenced by the newer term ([fencing](05-consensus-leases-and-fencing.md)).

> [!IMPORTANT]
> 2PC is exactly Paxos Commit with a single acceptor (F = 0), which is precisely why it blocks when that one acceptor, the coordinator, dies. Add acceptors and you buy non-blocking commit.

With the standard optimizations this costs the same message delays as 2PC on the happy path. You pay in replicas, not latency. That is the backbone of what Spanner and CockroachDB do (section 10).


## 10. How Spanner and CockroachDB commit

Production systems don't implement Paxos Commit literally. They compose the two protocols you now know: 2PC across shards for agreement, Raft/Paxos within each shard for durability. Every single point of failure in textbook 2PC becomes a replicated group.

### The only change from section 4: one substitution

The protocol is unchanged, same coordinator, participants, two phases, single commit point. The only change is what each actor is: in section 4 it's one machine with one disk (every "force-write" = one fsync); here it's a Raft group (every "force-write" = replicate to a majority).

![One transaction across two axes: 2PC across shards, Raft within each shard](./assets/distributed-transactions/07-2pc-over-raft.svg)

- **Across shards (horizontal):** the section 4 2PC, unchanged: coordinator ↔ participant *leaders*.
- Within a shard (vertical): Raft: each leader replicates the write to a majority of its copies instead of fsync-ing one disk.

That one swap turns blocking (one disk can vanish) into non-blocking (a whole majority must). The prepare is still durably logged, just replicated, not fsync'd to one disk. (CockroachDB keeps no separate prepare record: the transaction's **write intents** *are* the prepared state, Raft-replicated as written.)

### Why it's a "Raft log," not just a shipped database WAL

A database already ships its WAL to replicas, so why "Raft log"? Because it differs in the two things atomic commit needs:

![WAL shipping versus a Raft consensus log](./assets/distributed-transactions/08-wal-vs-raft-log.svg)

| | Shipped DB WAL | Raft log |
| --- | --- | --- |
| "Commit" = | the primary's local fsync | a majority holds the entry |
| Failover | external (orchestrator/human promotes) | part of the protocol (majority election) |
| Acked-write loss | possible (async replica behind) | impossible (new leader holds every committed entry) |
| Split-brain | possible; needs bolted-on fencing | impossible in a term; fencing is intrinsic |

Shipped WAL copies out decisions one node already made; a Raft log uses the log to *make* the decision collectively. They stack: each replica still has a local WAL underneath, and Raft "committed (majority)" is built on each replica's "durable (fsync)." (In etcd the persisted Raft-log file is literally "the WAL"; see [storage engines](../04-storage/02-database-storage-engines.md).)

A Raft log is a WAL whose commit point is a quorum and whose leader election is part of the protocol: agreement, not just shipping one node's bytes.

### Walking one transfer: Alice → Bob

CockroachDB vocabulary (Spanner = same shape over Paxos). Alice's row is on Range A, Bob's on Range B: each a Raft group.

1. **Write Alice −$60** → Range A's leader lays a **write intent** (provisional value + pointer to the txn record), Raft-replicated to a majority. The **txn record** is created on Range A as `PENDING`, and the coordinator heartbeats it. The intent locks Alice.
2. **Write Bob +$60** → Range B lays Bob's intent, Raft-replicated. Both intents are now durable in their shards = "both prepared," neither yet visible.
3. Commit = flip the record `PENDING → COMMITTED` via Range A's Raft. The instant that one-key write is majority-committed, the whole two-shard transaction is committed.
4. **Resolve intents** (async): provisional → real, locks drop; if the coordinator died, the next reader resolves them.

(section 4 mapping: intent = PREPARE + prepare-log + VOTE-YES; record flip = the COMMIT log write / commit point; resolve = phase-2 apply + release.)

### Which single point of failure this removes

- **Replicating the shards** protects against a participant dying: but shards replicate anyway, and that was never section 7's problem.
- **The coordinator** was the blocking SPOF, removed by a different move: its decision is the replicated txn record, not a private-disk write. A crash can't lose it (majority-replicated) or hide it (any node reads it).

### Coordinator dies right after prepare: how the locks clear

After prepare the record is `PENDING` and the intents lock Alice and Bob; then the coordinator dies. The diagram walks the recovery:

![Coordinator dies after prepare; a conflicting txn aborts via compare-and-set and releases the locks](./assets/distributed-transactions/09-coordinator-recovery.svg)

Recovery is lazy: the record's heartbeat expires, and the next transaction that touches a locked row follows its intent → record, sees `PENDING` + expired, atomically flips the record to `ABORTED`, then resolves the intents to release the locks. (Had the coordinator reached `COMMITTED` first, the reader rolls the intent *forward* instead, the transfer stands.)

The linchpin: the outcome is an atomic compare-and-set on one replicated key. A racing ex-coordinator (`→COMMITTED`) and recovery (`→ABORTED`) hit the *same key in one Raft group*, so Raft picks exactly one winner: no split, nothing to "deduce" (3PC's mistake). You stall only if a majority of the record's range is down.

### Latency in practice

- **Parallel Commit (CockroachDB):** write the record `STAGING` with its intent-key list and replicate the intents *in parallel* → implicitly committed once `STAGING` + all intents are present, collapsing the critical path to ~one consensus round.
- Coordinator co-located with a leader → the coordinator hop is usually a local call.

CockroachDB uses **HLC** + a max clock offset; Spanner uses **TrueTime** + commit-wait (the bridge to section 12).

A common distributed database design combines cross-shard atomic commit with consensus replication inside shards. That composition tolerates coordinator-process failures while the required replica quorums remain available. Loss of a necessary quorum can still block progress. The price is latency (section 11).


## 11. The cost: round trips, fsyncs, and the lock-hold ceiling

Distributed commit is correct and it is expensive, and the expense has a shape you can compute. Converting "2PC is slow" into a number and a capacity ceiling is what makes the rest of this note's advice actionable.

![The commit cost: round trips, fsyncs, and the lock-hold throughput ceiling](./assets/distributed-transactions/10-commit-cost.svg)

**The latency floor.** A single-node commit is one forced log write, call it an fsync, ~0.1–1 ms on power-loss-protected NVMe. A 2PC commit is, at minimum:

```text
commit_latency ≈ 2 × RTT(coordinator↔participants)     // prepare round + commit round
              + fsync at each participant (×2: prepare, commit)
              + fsync at coordinator (decision)
```

If each participant is *replicated*, every one of those forced writes is no longer a local fsync. It is a consensus round to a majority of that group, i.e. another `RTT` to the group's followers:

```text
replicated_commit_latency ≈ 2 × RTT(coordinator↔leaders)
                          + 2 × RTT(leader↔followers, intra-group consensus)
```

Now substitute real network numbers and the design space appears:

| Illustrative topology | Assumed round-trip time | Illustrative 2PC-over-consensus commit |
| --- | --- | --- |
| Same availability zone | ~0.3–0.5 ms | ~1–3 ms |
| Cross-AZ, one region | ~1–2 ms | ~4–10 ms |
| Cross-region (e.g. us-east ↔ us-west) | ~30–70 ms | ~120–300 ms |
| Intercontinental | ~70–150 ms | ~300–600 ms |

These are illustrative estimates, not vendor limits or measured benchmarks. Protocol overlap, coordinator placement, quorum placement, batching, and acknowledgment policy change the critical path. A 4–6× RTT budget can describe a serialized WAN path; it is not a universal multiplier for cross-region transactions. This is why Spanner is engineered to keep a transaction's participant leaders in the same region whenever possible, and why "just make it strongly consistent across regions" is a sentence that should make you flinch about latency.

The lock-hold ceiling, the number that actually bounds your design. Recall section 5: locks are held from prepare to commit-applied, i.e. for the entire `commit_latency`. For any single contended key, transactions serialize, so:

```text
max_throughput_per_contended_key ≈ 1 / lock_hold_time ≈ 1 / commit_latency
```

Make it concrete. A hot row (a popular seller's inventory count, a shared counter, a celebrity's follower row) updated under cross-region 2PC with a 150 ms commit latency tops out at:

```text
1 / 0.150 s ≈ 6.7 transactions per second, for that one key, no matter how many cores you own.
```

That ceiling is invisible in a load test that spreads writes across many keys and lethal the moment real traffic concentrates on one. It is the single most important number in distributed-transaction design, and the reason the rest of the note is about *avoiding* contended distributed commits: co-locate the contended data on one shard (section 16), or relax the consistency model (sections 13 to 15) so the hot key isn't held across a network round trip.

Under a partition, 2PC can block to preserve atomic agreement. CAP's consistency property is linearizability; atomic commit alone does not establish it. State the required isolation and read behavior separately, especially for money or inventory.


## 12. A snapshot that spans shards

Atomic commit (sections 3 to 11) makes every participant reach the same outcome. Look closely at what that agreement is over: the decision, not the instant each participant makes its part visible. Each shard applies its half when the commit message reaches it, at its own local time, and no shard is wrong about anything. A reader that samples shard A after it applied and shard B before it applied therefore sees a state both shards consider correct and the transaction never produced. On one node MVCC rules this out for free, because one clock orders every version (see the [isolation note](01-transaction-isolation-and-mvcc.md)). Across shards there is no such clock, and the gap between the two apply instants is its own anomaly.

![A torn read across shards, fixed by a global commit timestamp](./assets/distributed-transactions/11-cross-shard-snapshot.svg)

The torn read: Alice's transfer commits on shard A at A's local clock-time and on shard B at B's local clock-time. A reporting query reads shard A *after* the debit landed and shard B *before* the credit landed. It observes $60 missing, the exact inconsistent state 2PC was supposed to prevent, except 2PC only guaranteed the *writes* were atomic, not that a *reader* sees a consistent cut across shards. Each shard's MVCC snapshot is internally consistent; there is no shared notion of "the same instant" across shards to anchor them to.

The fix is a globally meaningful commit timestamp so that "read as of T" means the same cut on every shard. The industry has four named answers; know the trade-offs:

| Approach | How it gets a global order | Cost / catch |
| --- | --- | --- |
| Spanner, TrueTime | GPS + atomic clocks expose a bounded uncertainty interval `[earliest, latest]`, ε≈1–7 ms. Commit picks `s ≥ TT.now().latest` then commit-waits until `TT.now().earliest > s` before releasing locks. | Externally consistent (linearizable) reads. Costs the commit-wait (~2ε) on every read-write txn; needs special hardware. |
| Percolator (Google) | A single global Timestamp Oracle hands out monotonically increasing `start_ts`/`commit_ts`; snapshot isolation; client-driven 2PC over Bigtable with a designated *primary lock* per txn for atomic state flips. | The oracle is a centralized sequencer (made HA, but a throughput focus point). Lazy lock cleanup on read. |
| CockroachDB, HLC + uncertainty | Hybrid logical clocks plus a configured max offset; a read that sees a value inside its uncertainty window restarts ("read refresh") to avoid returning a stale-but-newer value. | No special hardware. Serializable, but not the same external-consistency guarantee as TrueTime for causally-unrelated txns. Restarts add tail latency under contention. |
| Calvin (deterministic) | A Paxos-replicated sequencing layer orders all transactions into a global log *first*; every replica then executes that order deterministically. | No 2PC for the *outcome*, agreement on the input order replaces agreement on the commit decision. Needs read/write sets known up front (or a recon step). |

Underneath all four, distributed isolation is the problem of agreeing on a single timeline. TrueTime buys the timeline with hardware-bounded physical clocks; Percolator and CockroachDB buy it with a logical sequencer or logical clocks; Calvin buys it by agreeing on order before execution instead of agreeing on outcome after. Whichever you pick, a cross-shard *consistent read* is not free. It costs either a wait (commit-wait), a hop (oracle), a restart (uncertainty), or a pre-ordering (Calvin).

A snapshot is a promise about a single point in time. On many machines, "a single point in time" is the thing you have to manufacture, and manufacturing it is the cost of distributed isolation.


## 13. Sagas, when commit is too expensive

sections 11 to 12 priced strong distributed transactions: cross-service or cross-region atomic commit can cost hundreds of milliseconds and cap contended throughput at single digits per second. For long-lived, cross-service, or cross-organization business processes, that price, and the requirement that every participant support 2PC/prepare, is often unpayable. Booking a trip touches a flight service, a hotel service, and a car service, each owned by a different team or company, none of which will hold a prepared lock for the minutes a human takes to confirm. You cannot 2PC across the internet.

The escape hatch is the **Saga** (Garcia-Molina & Salem, 1987): model the business transaction as a sequence of local transactions, each committed independently and immediately, where every step `Tᵢ` has a **compensating transaction** `Cᵢ` that semantically undoes it.

![A saga: forward steps each commit locally, compensations unwind on failure](./assets/distributed-transactions/12-saga-compensation.svg)

```text
Forward:   T1 book flight → T2 book hotel → T3 book car → done
Failure at T3:  run C2 (cancel hotel) → C1 (cancel flight)  → saga aborted
```

The defining shift from 2PC: a saga never holds a distributed lock. Each `Tᵢ` commits locally and releases its locks right away. There is no prepared state, no blocking, no coordinator holding the system hostage. In exchange, you give up atomicity-as-invisibility: the intermediate states *are visible*, and "undo" is a new compensating action that runs forward, not a rollback of a log.

Backward vs forward recovery. Backward recovery compensates the already-completed steps (cancel the hotel, then the flight). Forward recovery retries the failed step until it succeeds, used when the step *must* eventually happen (charging an account that is only temporarily down). Most sagas compensate backward up to a pivot, then push forward after it (section 14).

### Orchestration vs choreography

The other axis, *who decides what runs next*, is the saga design decision interviewers probe, so know both shapes cold. Take the canonical e-commerce flow: Order → Payment → Inventory → Shipping.

![Choreography versus orchestration for a saga](./assets/distributed-transactions/13-saga-orchestration-choreography.svg)

Choreography, services react to events, no central brain. Each service runs its local transaction and publishes a domain event; the next service subscribes to that event and reacts. Order publishes `OrderCreated` → Payment charges and publishes `PaymentCompleted` → Inventory reserves and publishes `StockReserved` → Shipping ships. On failure a service emits a `*Failed` event that earlier services subscribe to and run their compensations against. No coordinator exists; the saga is an emergent property of who-listens-to-what.

- **Good:** loose coupling, no central component to build or run, natural for 2–3 steps.
- **Bad:** the saga's logic is smeared across every service, so "where is this order, and why is it stuck?" has no single answer; event chains can form cycles; and the flow is hard to test or monitor as one unit.

Orchestration, a central orchestrator drives every step. A **saga orchestrator** (a state machine, usually a [workflow engine](../10-problems/11-workflow-engine-as-a-service.md), Temporal, AWS Step Functions, Camunda) sends a command to each participant, awaits the reply, advances its state, and on failure issues compensation commands in reverse. Participants are dumb: execute a command, report back, know nothing about each other.

- **Good:** the whole flow lives in one observable, testable place; participants stay decoupled; complex branching and compensation are explicit.
- **Bad:** the orchestrator is one more service to build and operate, and there is a pull toward a fat orchestrator with anemic participants.

An orchestrator is not a 2PC coordinator. The orchestrator itself holds no database prepare locks across services. It only sequences commands between independent, already-committed local transactions. Losing it *pauses* progress; it never blocks anyone's rows (contrast section 7).

| Choose | When |
| --- | --- |
| Choreography | 2–3 steps, simple linear flow, teams that want no shared component |
| Orchestration | ≥ 4 steps, branching/parallel steps, real compensation logic, or you need to *see and operate* the flow |

The default beyond a handful of steps is orchestration: in production, "where is this order?" must have a single answer.

Compensations must be designed, not assumed. A compensation is rarely a perfect inverse. You cannot un-send an email; you send an apology. You cannot un-ship a package; you start a return. Compensations are semantic, idempotent, and must themselves never fail-and-stay-failed (if `C2` can fail, it needs its own retry/forward-recovery, or the saga gets stuck half-undone). The retries lean directly on [idempotency tokens](04-idempotency-tokens.md) and the at-least-once delivery machinery in the [messaging note](../08-async/01-messaging-and-streams.md).

A saga composes durable local transactions with business compensations. It does not provide the all-or-nothing rollback or isolation of one ACID transaction. A refund is a new visible operation, and compensation can fail or need manual repair. Cross-service invariants require application design. Section 14 explains those visible intermediate states.


## 14. The isolation a saga does not give you

Because every saga step commits immediately and visibly, other transactions can observe and act on intermediate states that may later be compensated away. You have re-introduced, at the business level, the exact anomalies the [isolation note](01-transaction-isolation-and-mvcc.md) showed at the database level, only now no database isolation level can save you, because the "transaction" spans services and minutes.

The three you must be able to name:

- **Lost update.** Saga S1 reads a value, another saga S2 overwrites it, S1's later step overwrites S2: S2's update is lost. (Two trip bookings adjusting the same loyalty balance.)
- **Dirty read.** S2 reads a value S1 wrote in step T2 *before* S1 fails and compensates it away. S2 acted on data that, in the end, never really existed. (A dashboard bills a customer for an order that gets cancelled.)
- **Fuzzy/non-repeatable read.** S2 reads the same datum twice during S1's run and sees it change underfoot.

The staff-level framing of saga structure comes from a transaction taxonomy (Garcia-Molina; popularized by Caitie McCaffrey and Chris Richardson). Every step is one of three kinds, split around a single **pivot**:

![Saga step taxonomy: compensatable, pivot, retriable](./assets/distributed-transactions/14-saga-taxonomy.svg)

- **Compensatable transactions**: steps before the pivot. Each can be undone by a compensation if a later step fails.
- **The pivot transaction**: the point of no return. Once it commits, the saga *will* run to completion; if it aborts, the whole saga compensates. Choose it deliberately: it's the last reversible decision, or the first irreversible one (the actual money capture, the physical ship).
- **Retriable transactions**: steps after the pivot. They are designed to always eventually succeed (idempotent, no business reason to fail), so the saga never needs to compensate past the pivot.

Structuring a saga as *[compensatable...] → pivot → [retriable...]* is what makes its failure handling tractable: before the pivot you can always back out; after it you can always push forward; you never face "I need to undo something that can't be undone."

To control the missing-isolation anomalies, you apply **countermeasures** (Richardson's catalog). These are the staff-level vocabulary:

| Countermeasure | What it does | Use when |
| --- | --- | --- |
| Semantic lock | Mark the record with an in-progress flag (e.g. `ORDER_PENDING`); other sagas see the flag and wait, reject, or branch. | The most common; turns an invisible dirty read into an explicit, handled state. |
| Commutative updates | Design operations so order doesn't matter (increment/decrement instead of set), so a lost update can't occur. | Counters, balances where +/- commutes. |
| Pessimistic view | Reorder saga steps so the riskiest (most-likely-to-be-dirty-read) update happens last, shrinking the exposure window. | When a specific read is high-stakes. |
| Reread value | Optimistic check: re-read and compare (version/`updated_at`) before writing; abort and restart on mismatch. | Lost-update protection without locks. |
| Version file / by value | Record operations so they can be reordered/replayed; or route high-risk requests to 2PC and low-risk to sagas by value. | Mixed-criticality flows. |

> [!WARNING]
> A saga trades the database's invisible, automatic isolation for explicit, application-level isolation you design by hand. The semantic lock plus the pivot/retriable structure is most of that design. A saga design that does not say how dirty reads are prevented has specified only its happy path.


## 15. The transactional outbox

Section 1's dual-write was two databases. The most common production instance is subtler: a service must update its database and publish an event ("order placed") so other services react. These are two systems, the DB and the broker, and writing to both is the dual-write, with all of section 1's failure modes. You cannot wrap a Postgres commit and a Kafka publish in one atomic action.

The standard fix is the **transactional outbox**, and it's elegant because it converts a distributed-atomicity problem back into a *local* one:

![The transactional outbox: one local commit, then a relay publishes](./assets/distributed-transactions/15-outbox.svg)

```sql
BEGIN;
  INSERT INTO orders (id, status, ...) VALUES (...);      -- the business write
  INSERT INTO outbox (id, topic, payload) VALUES (...);   -- the "I will publish" record
COMMIT;                                                   -- ONE local transaction → atomic
```

The business row and the intent-to-publish are written in one local transaction, so they are atomic by the single-node guarantee you already trust. A separate **relay** then reads the outbox and publishes to the broker:

- **Polling relay**: a worker `SELECT`s unpublished rows, publishes, marks them sent. Simple; adds poll latency and DB load.
- **CDC relay**: a change-data-capture tool (Debezium et al.) tails the database's replication log and publishes outbox inserts. Lower latency, no polling load, but operationally heavier. (See [messaging §15](../08-async/01-messaging-and-streams.md) for the outbox/CDC mechanics in depth.)

Now the honest part, because "exactly once" is the phrase interviewers use to bait you. The relay can crash after publishing but before marking the row sent → it republishes on restart. So delivery is at-least-once, not exactly-once. The system achieves *effectively* exactly-once only by pairing at-least-once delivery with an idempotent consumer that dedups on a stable event ID:

```text
effective-exactly-once  =  at-least-once delivery  +  idempotent consumer (dedup by event ID)
```

This is the same contract as everywhere else in distributed systems. There is no true exactly-once delivery over an unreliable network; there is at-least-once plus idempotency, which is observationally equivalent and the only thing actually achievable. (The same equivalence shows up in the [messaging note](../08-async/01-messaging-and-streams.md) and is enforced with [idempotency tokens](04-idempotency-tokens.md).)

> [!WARNING]
> The outbox doesn't make publishing atomic with the DB write. It makes a *promise to publish* atomic with the DB write, then delivers that promise at-least-once. Idempotency on the consumer turns at-least-once into "looks exactly once." Treat any "exactly once" claim that does not name an idempotent consumer as incomplete.


## 16. How to not need a distributed transaction

Here is the staff move the whole note has been building toward. The best distributed transaction is the one you designed out of existence. When a problem looks like it needs cross-node atomicity, walk this ladder top to bottom and stop at the first rung that holds.

![Decision tree: from co-location to 2PC to saga](./assets/distributed-transactions/16-decision-tree.svg)

1. Can the data be co-located on one shard? Choose a partition key (or a *colocation* / entity-group key) that puts the rows that must change together on the same node, and the cross-node problem evaporates into a local transaction. A bank that shards by `customer_id` makes "transfer between two of my own accounts" local; a marketplace that colocates an order with its line items makes "place order" local. This is the single highest-leverage move and the one strong candidates reach for first. (See [partitioning and sharding](../05-scaling-data/02-partitioning-and-sharding.md) and [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md).)

2. Can the operation be made a single idempotent write that fixes itself on retry? If atomicity is really "this one effect must happen exactly once," an [idempotency key](04-idempotency-tokens.md) plus a retry loop is far cheaper than a protocol.

3. Does it truly need cross-shard atomic commit with isolation (money, inventory, double-booking)? Then 2PC over a consensus-replicated store (section 10), Spanner, CockroachDB, YugabyteDB. Accept the latency (section 11) and keep participants in one region. Pay this cost only where a torn state is a correctness incident.

4. Is it a multi-step business process across services, tolerant of brief visible intermediate states? Then a saga (sections 13 to 14) with explicit semantic locks and a clear pivot. Cross-service, cross-org, long-lived → saga, not 2PC.

5. Is one side just "tell others what happened"? Then a **transactional outbox** (section 15) + idempotent consumers. Eventual consistency, no distributed lock.

The recognition signals, compressed into a table you can recall under pressure:

| Signal in the prompt | Reach for |
| --- | --- |
| "Transfer between two accounts," strong consistency, low latency, same region | Co-locate → local txn (rung 1) |
| "Exactly once charge," single effect | Idempotency key + retry (rung 2) |
| "Reserve inventory and take payment atomically," correctness-critical, must not oversell | 2PC over consensus store (rung 3) |
| "Book flight + hotel + car across services," human-in-the-loop, minutes-long | Saga + compensations (rung 4) |
| "When an order is placed, notify shipping/analytics/email" | Outbox + idempotent consumers (rung 5) |

> [!CAUTION]
> The reflex to resist is reaching for two-phase commit the moment data spans nodes. Ask first whether the atomic part has to span nodes at all. A distributed transaction is a last resort with a price tag rather than a default.

## 17. Incidents

Each of these is a symptom you will see in a dashboard or a page, with the signal that identifies it and the section holding the fix.

### Transactions pile up on rows nobody is writing to

Signal: lock-wait queues grow on a handful of rows; the transactions holding them are in `prepared` state with no active session; in-doubt transaction age climbs.

<details><summary>Cause and fix</summary>
The coordinator died after prepare, so prepared participants are holding locks and waiting for a decision that nobody can supply (section 7). Short term, lock-wait timeouts abort the waiters so the blast radius stops growing, and an operator resolves the in-doubt branches. Long term this is the reason to put the decision in a replicated transaction record rather than on one coordinator's disk (section 10). Alert on the age of the oldest in-doubt transaction, not on coordinator liveness.
</details>

### One branch of a transaction committed and another aborted

Signal: a reconciliation job finds a debit with no matching credit; the amounts balance nowhere.

<details><summary>Cause and fix</summary>
An operator issued heuristic decisions on in-doubt XA branches and guessed differently on two of them, which is a direct AC1 violation (section 5). XA returns `XA_HEURMIX` for exactly this. The fix is procedural before it is technical: make recovery automatic so no human is ever asked to guess, and if a heuristic was issued, treat it as a data-corruption incident requiring reconciliation rather than a resolved ticket.
</details>

### A coordinator that was replaced issues a commit anyway

Signal: a commit or abort arrives for a transaction the current coordinator already resolved, from a process everyone believed was gone.

<details><summary>Cause and fix</summary>
The old coordinator was paused, not dead, usually by a long GC pause, and woke up still believing it was in charge. Nothing in 2PC itself rejects its message. Participants must refuse any instruction carrying an older epoch, which is fencing, covered in [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md). A lease that expired is not the same as a holder that knows it expired.
</details>

### Commit latency jumps from milliseconds to hundreds of milliseconds

Signal: p99 commit latency steps up and stays there; contended-key throughput collapses at the same moment.

<details><summary>Cause and fix</summary>
A transaction quietly began spanning regions, usually because a participant leader moved or a new shard joined the transaction (section 11). Commit latency depends on the sequential WAN and consensus waits on this transaction's critical path, and the contended-key ceiling of `1 / commit_latency` falls with it. Pin participant leaders to one region, alert when a transaction's participants span regions at all, and capacity-plan contended keys by lock-hold time rather than by CPU.
</details>

### External consistency breaks while every node reports healthy

Signal: a read that should have seen a committed write does not; TrueTime epsilon or measured clock offset spiked shortly before.

<details><summary>Cause and fix</summary>
Commit-wait is only as sound as the clock-uncertainty bound it waits out (section 12). A bad GPS or NTP source widens real uncertainty beyond the assumed bound, so the wait ends too early and a later reader can miss the write. Monitor epsilon directly and refuse to commit when it exceeds a ceiling, which is what Spanner does rather than committing on a bound it no longer trusts.
</details>

### A business process is neither completed nor cleanly undone

Signal: sagas sitting in a non-terminal state past their expected duration; a compensation retrying and failing repeatedly.

<details><summary>Cause and fix</summary>
A compensation failed and stayed failed, so the saga is stranded part-way through its unwind (section 13). Compensations need the same idempotency and retry treatment as forward steps, and anything past the pivot must be designed to eventually succeed rather than to be undone. Operationally this needs a dead-letter path and a runbook, because a stuck saga is a business-state problem that no amount of retrying will always fix.
</details>

### Someone acted on a value that later ceased to exist

Signal: a customer was billed, notified, or shipped for an order that was subsequently cancelled by a compensation.

<details><summary>Cause and fix</summary>
A saga's intermediate state was visible and another actor read it before it was compensated away, which is the dirty read sagas structurally permit (section 14). Local isolation levels do not isolate the whole workflow across services. Add a semantic lock so the in-progress state is explicit and other readers branch on it, and reorder the saga so the riskiest update happens as late as possible.
</details>

### Events stop arriving while the database looks fine

Signal: outbox depth and oldest-unpublished age both climbing; downstream consumers idle; no errors in the writing service.

<details><summary>Cause and fix</summary>
The relay fell behind or died (section 15). The business writes are committing correctly, which is exactly why this is invisible from the writing service's own metrics. Monitor the age of the oldest unpublished outbox row rather than the publish rate, and make consumers idempotent so they survive the flood when the relay recovers and republishes.
</details>

## 18. What this does not solve

- Two-Phase Commit does not give you termination. It satisfies AC1 to AC4 unconditionally and AC5 only while the necessary coordinator and participants can recover and communicate, which is the blocking problem and is inherent to a single decision-maker rather than a gap in any implementation.
- Replicating the participants does not make 2PC non-blocking. Shards replicate anyway, and a replicated participant was never what stranded the transaction. Only replicating the decision does it.
- Three-Phase Commit does not fix blocking under the failures that actually occur. Its non-blocking proof assumes a synchronous network with no partitions; add a partition and it produces committed-here, aborted-there instead.
- Atomic commit does not give isolation. Its agreement covers the outcome rather than the instant each participant applies it, so a reader crossing shards between those instants sees a cut no shard disagrees with. Ruling that out needs a manufactured shared timeline (section 12).
- A global commit timestamp is not free. It costs a wait, a hop to a sequencer, a restart, or a pre-ordering, and the choice among those is the design decision.
- A saga does not automatically provide global ACID atomicity or isolation. Local steps are atomic and durable; global consistency depends on reservations, compensations, retries, and reconciliation.
- The outbox does not make publishing atomic with the database write. It makes the promise to publish atomic, then delivers that promise at least once.
- Nothing here gives exactly-once delivery, because it does not exist over an unreliable network. At-least-once plus an idempotent consumer is observationally equivalent and is the achievable thing.

Where these protocols fail, they fail in a chosen direction, and the choice is the design:

| Decision | Choice |
|---|---|
| Partition isolates a participant majority, money involved | Preserve atomic agreement by waiting for recovery; separately define read isolation |
| Partition isolates a minority under consensus commit | A required shard without quorum blocks the transaction, even if other shards retain their majorities |
| An in-doubt branch has blocked past any reasonable SLO | Abort the waiters, never heuristically resolve the branch |
| Clock uncertainty exceeds the assumed bound | Refuse to commit rather than commit on a bound you do not trust |
| A compensation has failed repeatedly | Dead-letter and escalate. Do not retry forever and do not silently give up |
| A step is irreversible | Make it the pivot. Everything after it must be retriable, never compensatable |

## 19. In an interview

Raise this topic only after you have said which writes must be mutually invisible until commit. The reflex to avoid is reaching for 2PC the moment data spans nodes; the move that reads as senior is asking whether the atomic part has to span nodes at all.

> "I'd first try to co-locate the atomically coupled data on one shard, so this is a local transaction. If it genuinely must span shards and isolation is correctness-critical, money or inventory, I'd use 2PC over a consensus-replicated store and keep the participant leaders in one region, accepting the commit latency. If it's a multi-service process that tolerates brief visible intermediate states, a saga with compensations, an explicit pivot and semantic locks. For 'tell other services this happened', a transactional outbox with idempotent consumers. And I'd commit to at-least-once plus idempotency rather than to exactly-once."

Five questions that change the design, worth asking before you pick a mechanism:

- Must the coupled writes be mutually invisible until commit, or is a brief visible intermediate state acceptable? This is the 2PC versus saga fork.
- Same region or cross-region? This sets the latency and the contended-throughput ceiling.
- Is the cross-node write contended on one hot key, or spread across many? This decides whether the lock-hold ceiling matters at all.
- Do all participants support prepare, or are some third-party services? You cannot 2PC the internet.
- Is any step irreversible? That step is the pivot, and it determines the saga's shape.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why does 2PC block? | The coordinator holds the only copy of the decision | That it is an AC5 violation, inherent to one decision-maker, and that 2PC is Paxos Commit at F=0 |
| Why not 3PC? | It is more round trips | A concrete partition that yields committed-here and aborted-there, and the framing that it trades a liveness failure for a safety failure |
| What does Spanner do differently? | It uses Paxos | 2PC across shards for agreement, consensus within each shard for durability, so every force-write becomes a majority rather than one disk |
| How fast can a contended row go? | It depends on the network | `1 / commit_latency`, computed out loud: 150 ms cross-region gives about 6.7 TPS on that key regardless of hardware |
| Is a saga a distributed transaction? | It achieves the same outcome | That compensation is a new business operation, local commits remain visible, and semantic reservations or failed compensation can delay other workflows |
| Can you do exactly-once? | No | The contract actually shipped: at-least-once delivery plus a consumer that dedups on a stable event ID |
| When would you not use any of this? | When eventual consistency is fine | Co-location as the first move, since the highest-leverage fix is making the atomic part local |

Mistakes that cost points: proposing 2PC before asking whether the data can be co-located; proposing 3PC as the fix for blocking; saying "exactly once" without naming an idempotent consumer; describing a saga without saying how dirty reads are prevented; and quoting cross-region strong consistency without quoting its latency.

The problems that use this note: [Distributed Coordination](../10-problems/11-workflow-engine-as-a-service.md) for orchestration, and any design touching payments, inventory, or booking, where a torn state is a correctness incident rather than a stale number.

### Drills


1. A teammate proposes fixing the section 1 dual-write by "wrapping both account updates in a try/catch and retrying the failed one." Give two distinct scenarios where this still corrupts the ledger, and name the property (AC1–AC5) each one violates.
2. Walk the 2PC recovery action for all five crash points in section 6 from memory. For the in-doubt participant case, explain why the cooperative termination protocol helps but cannot guarantee termination.
3. Explain to a skeptical senior engineer why 3PC is not the answer to the blocking problem, using a concrete partition scenario that produces a committed-here / aborted-there split.
4. State the sense in which "2PC is Paxos Commit with F = 0," and use it to explain precisely why 2PC blocks and consensus-backed commit does not.
5. A hot inventory row for a flash sale is updated under cross-region 2PC with a 120 ms commit latency. Compute the maximum sustained TPS on that single row, then propose two design changes that raise the ceiling without weakening correctness.
6. Two shards each run internally-consistent MVCC, yet a cross-shard report observes money that has left the system. Explain the anomaly and how a global commit timestamp (pick TrueTime or an HLC-with-uncertainty) removes it, including what that fix costs on the write path.
7. Design the saga for "book flight + hotel + car." Identify the pivot, classify each step as compensatable/pivot/retriable, and name the specific countermeasure you'd use to prevent another booking from dirty-reading a hotel reservation that later gets compensated.
8. A PM asks for "exactly-once order events to the analytics service." Write the one-line contract you'd actually commit to, and describe the producer-side and consumer-side mechanisms that make it true.
9. You join a team where two microservices perform XA 2PC against each other on nearly every request and on-call is miserable. Frame the fix as a team-boundary / data-colocation argument (S3), not just a code change.


### Apply the mechanism

A transfer succeeds on two shards, then one shard loses its quorum. Distinguish the durable transaction outcome from the availability of a subsequent read. Explain which evidence recovers the outcome and which quorums must return. Explain your choice aloud with a drawing in 90 seconds, including the invariant, source of truth, and failure behavior.

## 20. Quick Reference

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
  (intents) and the txn record are majority-replicated → able to recover coordinator-process failures while required quorums remain available.

Cost:
  commit ≈ 2×RTT + fsyncs; replicated ≈ 2×RTT(leaders) + 2×RTT(consensus).
  cross-region: derive the sequential WAN waits; 4–6× RTT is only an illustrative budget.
  LOCK-HOLD CEILING: max TPS per contended key ≈ 1 / commit_latency. Hot key + WAN = single digits.
  2PC preserves atomic agreement by blocking; CAP consistency additionally concerns linearizability.

Isolation across shards:
  per-shard MVCC doesn't compose → torn reads. Need a shared timeline:
  TrueTime+commit-wait (Spanner) · timestamp oracle (Percolator) · HLC+uncertainty (CRDB) ·
  pre-ordering (Calvin). A consistent cross-shard read is never free.

Escape hatches:
  Saga = local txns + compensations. No distributed lock. local ACID steps; compensation is not global ACID rollback.
    structure: [compensatable...] → PIVOT → [retriable...]; countermeasure = semantic lock.
    orchestration (central, default) vs choreography (event-driven).
  Outbox = business write + "publish" row in ONE local txn; relay (poll/CDC) ships it.
    exactly-once = at-least-once delivery + idempotent consumer. State the effect and deduplication boundary explicitly.

Decision ladder (stop at first that holds):
  1 co-locate on one shard → local txn      2 idempotent single write + retry
  3 2PC over consensus store (money/inventory, accept latency, one region)
  4 saga (cross-service, tolerates visible intermediate state)
  5 outbox + idempotent consumers (just notify others)

One sentence:
  Distributed atomicity is rebuilding one machine's single COMMIT decision across machines
  that fail independently, and the staff move is to co-locate / idempotent-retry / saga your
  way out so you pay for true cross-node commit only where a torn state is a real incident.
```

## 21. Related Notes

- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): what atomicity and isolation mean on one node, and the anomalies a saga re-introduces at the business level.
- [Concurrency Control](02-concurrency-control.md): the locking and MVCC machinery underneath a participant's prepare.
- [Idempotency Tokens](04-idempotency-tokens.md): the dedup key every retried write and every compensation needs.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): the substrate that makes the commit decision survive the coordinator, and the fencing that stops a zombie coordinator.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): choosing a key that makes the coupled writes local, which is the first rung of section 16.
- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): co-location and entity groups.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): outbox and CDC mechanics in depth.
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): what happens downstream when the relay stalls.

Papers and books, in the order they are useful:

- Gray & Lamport, *Consensus on Transaction Commit* (2006): the Paxos Commit construction and the "2PC is the F=0 case" framing.
- Bernstein, Hadzilacos & Goodman, *Concurrency Control and Recovery in Database Systems* (1987): the AC1 to AC5 specification, presumed abort, and cooperative termination.
- Skeen, *Nonblocking Commit Protocols* (1981): 3PC and the synchronous-model assumption it rests on.
- Garcia-Molina & Salem, *Sagas* (1987): compensations and the long-lived-transaction motivation.
- Corbett et al., *Spanner* (2012): TrueTime, commit-wait, and 2PC over Paxos groups.
- Peng & Dabek, *Percolator* (2010): snapshot-isolation 2PC over Bigtable and the timestamp oracle.
- Thomson et al., *Calvin* (2012): agreeing on order before execution instead of on outcome after it.
- CockroachDB design docs: write intents, the transaction record, Parallel Commit, HLC uncertainty intervals.
- Kleppmann, *Designing Data-Intensive Applications*, chapter 9.

Protocol sources: [Gray and Lamport, Consensus on Transaction Commit](https://www.microsoft.com/en-us/research/publication/consensus-on-transaction-commit/), [Spanner paper](https://research.google/pubs/spanner-googles-globally-distributed-database/), and [Saga pattern and its isolation countermeasures](https://learn.microsoft.com/en-us/azure/architecture/patterns/saga).
