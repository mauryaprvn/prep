# Distributed Transactions

Transfer `t60` moves $60 from Alice to Bob. One database can record both entries in a single transaction. Here shard A owns Alice's account and shard B owns Bob's. Either can fail while the other continues.

![Atomicity and isolation in a database transaction](./assets/distributed-transactions/00-acid-properties.svg)

**Atomic commit** gives every participant the same outcome. **Isolation** controls what a concurrent reader can observe. The first example shows why the shards need one decision. [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) explains the quorum and epoch rules used to make that decision accessible after a failure.

## 1. The dual-write that loses money

Shard A records the debit first. If the process dies before sending the credit to shard B, the two ledgers disagree about transfer `t60`.

```go
// THE BUG. Two independent local transactions, no atomic bracket around them.
func transfer(ctx context.Context, from, to AccountID, amount Money) error {
    if err := shardOf(from).Debit(ctx, from, amount); err != nil {
        return err // a transport error can leave this debit’s outcome unknown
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

Each branch can both prepare its own change and wait for a shared outcome. That lets all branches make the same commit or abort decision even when messages are lost.

### A ledger in one database

Start with one transfer ID, `t60`. In one transaction, the service checks Alice's spendable balance and records two immutable USD entries:

| Transfer | Account | Change in cents |
|---|---|---:|
| `t60` | Alice | −6000 |
| `t60` | Bob | +6000 |

The entries sum to zero for USD. The transaction also updates any authoritative balance used by the spendable-funds check. A uniqueness constraint on `t60` lets a client retry after losing the commit reply. No posting API may bypass the balanced journal and funds check. [Payments and ledgers](../10-problems/14-payments-and-ledgers.md) works through the wider design, including reconciliation.

If the accounts can live under one transaction manager, keep these steps together. Separate shards need a way to share the outcome.

## 2. Why retries and queues are not atomicity

A retry loop in the transfer process disappears when the process dies. If debit and credit are independently visible, the system can have a durable debit with no durable instruction to credit Bob.

If the process sends that instruction to a broker separately, either system can acknowledge first. A crash between those two writes still leaves one missing. A [transactional outbox](#15-the-transactional-outbox) works when a committed instruction is sufficient and the business can tolerate the time before it runs. An atomic commit requirement needs participants to wait for a common outcome.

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

With intact durable logs and participants that follow the protocol, Two-Phase Commit preserves agreement, stability, and validity. In a failure-free run with all Yes votes, it commits. A prepared participant can block while the authoritative decision is unavailable.

This is not a quality-of-implementation issue. It is fundamental, and it rhymes with the FLP impossibility result and the consensus story in the [consensus note](05-consensus-leases-and-fencing.md): a prepared participant cannot safely invent an outcome while the durable decision is unavailable. The fix is to make the *decision itself* fault-tolerant, which is consensus (section 9). Hold that thought; first, the mechanism everyone actually ships.


## 4. Two-Phase Commit

Two-Phase Commit (2PC) is the canonical atomic commit protocol. Two phases, two round trips, one durable decision.

![Two-Phase Commit happy path with the durable log points marked](./assets/distributed-transactions/03-2pc-happy-path.svg)

Phase 1, voting (also called prepare). The coordinator sends `PREPARE` to every participant. Each participant does all the work it can *short of committing*: validates, acquires locks, and force-writes a **prepare record** to its own durable log containing enough redo/undo information to either finish or roll back after a crash. Then it replies:

- `VOTE-YES`: "I am prepared. I have durably logged everything. I surrender my right to abort on my own. I will do whatever you decide."
- `VOTE-NO`: "I cannot commit (constraint violation, deadlock, lock timeout). I have already rolled back my part."

A `VOTE-NO` (or a timeout waiting for a vote) lets the coordinator decide `ABORT` immediately.

**Phase 2, Decision.** If and only if every participant voted Yes, the coordinator force-writes a `COMMIT` record to its own log. That write is the commit point: the instant the transaction is irrevocably committed, before any participant has been told. It then sends `COMMIT` to all participants. Each durably records the commit outcome before exposing committed changes and releasing transactional locks, then replies `ACK`. The exact redo and visibility mechanics depend on the engine. The coordinator keeps the commit decision until all required participants acknowledge completion. It can then write `END` and discard the protocol record. The application separately keeps the outcome for transfer ID `t60` so a lost client reply is recoverable.

For `t60`, the participants and coordinator record different facts.

```text
Coordinator → A and B: PREPARE t60
A: persist PREPARED for Alice −$60, reply YES
B: persist PREPARED for Bob +$60, reply YES
Coordinator: persist COMMIT t60
Coordinator → A and B: COMMIT t60
A and B: persist the outcome, finish locally, reply ACK
Coordinator: after both ACKs, write END t60
```

The rows are provisional while both participants prepare. A participant exposes its change only after applying the coordinator's decision. The two participants can apply it at different moments. Section 12 shows what that means for a reader spanning both shards.

## 5. The prepared state

The single most important state in all of distributed transactions is **prepared**. When a participant votes Yes, it transitions into a state with a brutal property:

> [!IMPORTANT]
> Once a participant votes Yes, its log must preserve the prepared state across crashes. It waits for the authoritative decision because a different participant may already have learned either outcome.

That is why the prepare record is force-written (fsync'd) before the Yes vote leaves the wire. If the participant crashes one millisecond after voting Yes, it must come back up, read its log, see the prepare record, and know: *I am in-doubt. I am still holding a promise. I must not touch these rows and I must ask the coordinator what happened.* A participant that voted Yes and then forgot, committed amnesia, would be free to release locks and let other transactions read or overwrite the rows, breaking AC1 the moment the coordinator says "commit."

Three consequences fall out of this, and each is a staff-level talking point:

1. Locks are held across the network round trip, not just across local work. On one machine, a row lock lasts until the transaction ends; its duration depends on the work inside that transaction. In a locking 2PC implementation, a row can be locked during local work and stays locked through `PREPARE` until the decision is applied, which spans the slowest participant's prepare, the coordinator's decision fsync, and the commit broadcast. Lock-hold time is now a network-and-fsync quantity, not a CPU quantity. Section 11 turns this into a throughput ceiling.

2. The coordinator's log is the system's memory. Everything hinges on the coordinator durably recording the decision before announcing it. If the coordinator can lose that log (single disk, no replication), the whole protocol's safety rests on one disk. Section 9 replaces that disk with a consensus group precisely because of this.

3. Heuristic decisions are a controlled violation of AC1. In the XA standard (the X/Open interface that lets a transaction manager drive 2PC across heterogeneous databases and brokers), an in-doubt participant that has been blocked too long can be *heuristically* resolved by an operator, forced to commit or abort without the coordinator. This is sometimes operationally necessary and is always a known correctness hazard: if the operator guesses wrong, you get exactly the "commit here, abort there" split AC1 forbids. XA even has a return code for it (`XA_HEURMIX`). The existence of this escape hatch is itself evidence of how painful section 7's blocking is in production.


## 6. Recovery from each crash point

After a crash during `t60`, each recovering process checks its durable record before acting. Match an incoming decision to the transaction ID. Repeating an already applied decision leaves the same local outcome.

| Who crashes | When | On recovery, the rule is | Why it's safe |
| --- | --- | --- | --- |
| Participant | before writing its prepare record | No prepare record → unilaterally abort | It never promised anything; coordinator will see a missing vote and abort globally. |
| Participant | after prepare, before decision (in-doubt) | Has prepare record, no outcome → ask the coordinator and wait | It surrendered autonomy; only the coordinator knows the outcome. |
| Participant | after applying the decision | Has commit/abort record → redo/undo from log, idempotent | The decision is already durable locally; just finish. |
| Coordinator | before writing the COMMIT record | No commit in the intact authoritative log → abort under the protocol’s recovery rules | No participant can have committed, because commit follows the log write. |
| Coordinator | after COMMIT logged, before all sent | Decision logged → re-send COMMIT to everyone, idempotently | The commit point passed; participants are in-doubt waiting for exactly this. |

**Presumed abort** is a recovery convention for this protocol. An in-doubt participant may treat an authoritative missing coordinator decision as abort. A committed decision remains available until the required completion acknowledgments arrive, so a participant with a legitimate in-doubt branch cannot confuse a forgotten commit with an abort. An unreachable log or an unavailable replica is not an authoritative missing record. Presumed commit is the dual optimization and requires durable participant registration before prepare.

The client uses a separate rule. If the reply for `t60` was lost, it recovers the business outcome by transfer ID. The coordinator is allowed to forget protocol state after completion. See [Idempotency Tokens](04-idempotency-tokens.md).

A prepared participant can also ask a peer that already learned the outcome. If every reachable participant is still prepared and the authoritative decision is inaccessible, the participant remains in doubt.

## 7. The blocking problem

Shard A restarts with `PREPARED t60` in its log. It cannot reach the coordinator or shard B.

![The 2PC blocking window: a dead coordinator leaves prepared participants holding locks](./assets/distributed-transactions/04-2pc-blocking.svg)

| Possible history | What shard A sees |
|---|---|
| B rejected the transaction and the coordinator decided ABORT. | Its own `PREPARED t60` and no decision. |
| B voted Yes, the coordinator recorded COMMIT, and B already applied the credit. | Its own `PREPARED t60` and no decision. |

The same local evidence is compatible with opposite decisions. A must hold the prepared state until it can verify the outcome. In a locking implementation, that can delay other updates to Alice's row. If an inaccessible decision keeps the row locked for 30 seconds, conflicting writes cannot complete during that interval. A wait timeout can release a caller waiting behind the prepared branch. The prepared branch itself still needs a decision.

Keeping the coordinator's state reachable reduces the time participants spend waiting. Compare two designs that change the failure assumptions. Three-Phase Commit adds another phase. Section 9 instead replicates the decision record.

## 8. Three-Phase Commit, and the split it allows

The obvious diagnosis of section 7: participants block because, when the coordinator vanishes, an in-doubt participant cannot tell the difference between "the coordinator decided commit" and "the coordinator decided abort." Three-Phase Commit (3PC, Skeen 1981) attacks exactly that ambiguity by inserting a phase.

![Three-Phase Commit adds pre-commit; a partition still splits the decision](./assets/distributed-transactions/05-3pc-states.svg)

The phases become:

1. **CanCommit?**: coordinator asks, participants vote Yes/No (as in 2PC phase 1, but no locks-and-log "prepared" yet in the strict variant).
2. **PreCommit**: if all Yes, coordinator sends `PRE-COMMIT`; participants acknowledge and enter a *pre-committed* state. The key invariant this buys: no participant has committed. Recipients of PRE-COMMIT have evidence that all participants voted Yes.
3. **DoCommit**: coordinator sends `DO-COMMIT`; participants commit.

The payoff: a recovery coordinator (elected after the original dies) can run a **termination rule** that 2PC could not. It polls the reachable participants:

- A known terminal decision must be preserved.
- A pre-committed state provides evidence that all participants voted Yes. Recovery must bring the surviving participants through the required state transitions before commit.
- With only waiting states and no terminal or pre-committed evidence, recovery can abort under the protocol's synchronous failure assumptions.

The termination protocol can use these states under its assumed failure model, including a bound on communication and a means to distinguish a failed participant from a slow one. Arbitrary partitions remove that premise.

So why does essentially no production system ship 3PC? Two reasons, and stating both is the staff-level answer:

1. It assumes away the failure that actually happens: network partitions. 3PC's safety rests on the synchronous model, bounded message delay, reliable failure detection. Under an asynchronous network with partitions, it breaks. Suppose a partition splits the participants into two groups. One group contains pre-committed participants and elects a recovery coordinator that decides commit. The other group contains participants that never reached pre-commit, elects its own coordinator, and decides abort. When the partition heals, you have a committed-here / aborted-there split, a direct AC1 violation. 3PC traded *blocking* (a liveness failure, recoverable) for *split-brain* (a safety failure, corrupting). That is a bad trade.

2. It adds a third round trip and more forced log writes to every transaction, raising latency and lowering throughput, in exchange for a non-blocking guarantee that only holds in a failure model the real world doesn't obey.

The deep lesson, which connects directly to the [consensus note](05-consensus-leases-and-fencing.md):

The failure is about access to an authoritative decision. The next design stores it where a replacement coordinator can recover it from a quorum.


## 9. Replacing the coordinator with consensus

Replicating a 2PC decision lets a replacement coordinator recover it when one process or disk fails. The new coordinator must read and act through the authoritative quorum-backed state. Participants can still block when a required quorum is unavailable.

![A single coordinator log and a quorum-replicated decision](./assets/distributed-transactions/06-replicated-commit.svg)

**Paxos Commit** uses a separate consensus instance for each participant's prepared-or-aborted outcome. The global decision is Commit only if every instance chooses Prepared. With `2F+1` acceptors it can make progress through `F` acceptor failures under the protocol's liveness assumptions. Basic 2PC is the `F=0` case in the Gray–Lamport construction.

A set of acceptors used by one ballot can overlap a set used by another ballot. The ballot rules and persisted accepted values are what keep the two majorities from deciding conflicting outcomes. [Consensus on Transaction Commit](https://www.microsoft.com/en-us/research/publication/consensus-on-transaction-commit/) · [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md).

## 10. How Spanner and CockroachDB commit

A distributed database can replicate a shard's state and still need to coordinate one transaction across multiple shards.

![Atomic commit coordinates participants whose durable state is replicated](./assets/distributed-transactions/07-2pc-over-raft.svg)

### Spanner

In the original Spanner design, each participant is a Paxos group. One participant group also holds the coordinator's decision. Participants prepare under their local transaction machinery. The coordinator chooses a commit timestamp, records the decision in its group, and follows the TrueTime commit-wait protocol. Participants apply the decision using their replicated state. [Spanner paper](https://research.google/pubs/spanner-googles-globally-distributed-database/).

### CockroachDB

CockroachDB stores provisional writes, called **intents**, on the ranges that own the affected keys. Each intent points to replicated transaction metadata.

| Observed state | Evidence and recovery |
|---|---|
| `PENDING` | The transaction has not established a committed outcome. Recovery may resolve an abandoned record to `ABORTED` using the database’s transaction protocol. |
| `STAGING` | Parallel Commit names in-flight writes. A reader can establish implicit commitment by verifying that all named writes succeeded. The recovery protocol handles missing writes before deciding an outcome. |
| `COMMITTED` | The record establishes commitment. Intents can be resolved to committed values. |
| `ABORTED` | Roll back or remove any remaining intents. |

![Recovery uses the durable record and, for STAGING, the named in-flight writes](./assets/distributed-transactions/09-coordinator-recovery.svg)

For Alice and Bob on ranges A and B, the intents for both accounts live in their ranges. If the record is `STAGING` and all named writes succeeded, the transaction is committed even if the process died before flipping its state to `COMMITTED`. To verify it or resolve an intent, the system needs access to the relevant replicated state. An unavailable range can still prevent recovery or subsequent reads. [CockroachDB transaction layer](https://docs.cockroachlabs.com/docs/stable/architecture/transaction-layer).

### Replication and acknowledgment

![Asynchronous WAL shipping and a consensus log have different acknowledgment rules](./assets/distributed-transactions/08-wal-vs-raft-log.svg)

In asynchronous WAL shipping, the primary can acknowledge a commit before the promoted standby has it. A consensus log uses a quorum to decide commitment and constrains which replica may become leader. Each replica still uses its own persistent storage. The latency calculation needs both the inter-shard messages and the time for the necessary quorums to record their state.

## 11. The cost: round trips, fsyncs, and the lock-hold ceiling

Bookkeeping for a cross-shard transaction costs time on the commit path. Assume a synchronous textbook protocol where the client waits for all completion acknowledgments.

![Prepare, decision, and completion waits on the commit path](./assets/distributed-transactions/10-commit-cost.svg)

```text
commit latency ≈ slowest prepare branch
               + durable coordinator decision
               + slowest completion branch
```

A branch includes its network round trip and durability step. A replicated branch can include another wait for its quorum. The participants work in parallel within a phase, so use the slowest participating branch. Batching and overlapped protocols such as Parallel Commit change this path. A design that acknowledges before all branches finish can have a shorter client-visible path while still retaining some locks or intents.

### Throughput at one contended row

Measure how long a transaction holds the exclusive lock, from acquisition to release. If that takes 150 ms on average, the upper bound for this one row is about `1 / 0.150 = 6.7` successful writes/s. At 120 ms, it is about `8.3` writes/s. Queuing adds client latency. It does not increase the work the row can complete.

Moving range leaders nearer each other can shorten the network waits. Moving coupled writes into one transaction boundary can remove a coordination round. If the invariant allows partitioning, send independent keys to independent rows.

## 12. A snapshot that spans shards

Shard A applies Alice's debit. Shard B has the same committed transaction to apply, but has yet to expose Bob's credit. A query that reads A and B independently can observe an apparent $60 loss.

![Cross-shard snapshot using one read timestamp and a check on each range](./assets/distributed-transactions/11-cross-shard-snapshot.svg)

Transfer `t60` commits at timestamp `s=20`. The report asks for `T=23`. Both ranges must provide versions that include the transfer. Range A is safe to read at 23, but range B has applied only through 19. The report waits for B or resolves the provisional write. If the caller explicitly permits stale data, it can restart the whole read at a supported timestamp before 20. It returns the result only after verifying that both ranges served the same supported timestamp.

| System | How it supports the read |
|---|---|
| Spanner | TrueTime bounds clock uncertainty. Commit-wait helps order transactions by real time. A range serves a timestamp only after its safe time and transaction state allow it. |
| Percolator | A timestamp oracle issues start and commit timestamps. Readers can resolve a provisional write through its transaction's primary lock. The resulting isolation contract is snapshot isolation. |
| CockroachDB | Hybrid logical clocks and uncertainty handling govern timestamp selection and retries. A follower serving a historical timestamp needs a closed timestamp and the corresponding applied Raft state. |
| Calvin | Replicas agree on input order and execute deterministically. The read uses a state consistent with the agreed sequence. |

A consistent snapshot gives one cut across the shards. Strict serializability also requires the transaction order to respect real-time completion before invocation. [Spanner external consistency](https://cloud.google.com/spanner/docs/true-time-external-consistency) · [CockroachDB transaction layer](https://docs.cockroachlabs.com/docs/stable/architecture/transaction-layer).

## 13. Sagas, when commit is too expensive

A trip booking uses separately owned flight, hotel, and car APIs. Each API can commit a reservation locally, provide a way to check its outcome, and accept a later cancellation if its rules allow it. Their public APIs need not support prepare.

A **saga** uses a sequence of local transactions. A reversible step can have a separate compensating action, such as canceling a reservation. Irreversible steps need a forward recovery policy.

![A saga: forward steps each commit locally, compensations unwind on failure](./assets/distributed-transactions/12-saga-compensation.svg)

```text
Forward:   T1 book flight → T2 book hotel → T3 book car → done
T3 confirms decline: C2 cancel hotel → C1 cancel flight → saga compensated
T3 reply lost:      resolve the existing car operation before choosing an action
```

Each step commits locally and releases its transaction locks. Other services can observe the pending trip, so they need to know which state allows billing or fulfillment. A cancellation records a new action, and the car API can still report success after a lost reply. Resolve that result with the original operation ID before compensating earlier steps.

Backward vs forward recovery. Backward recovery compensates the already-completed steps (cancel the hotel, then the flight). Forward recovery retries the failed step until it succeeds, used when the step *must* eventually happen (charging an account that is only temporarily down). Most sagas compensate backward up to a pivot, then push forward after it (section 14).

### Orchestration vs choreography

Use the same trip to decide who starts the next action.

- With **choreography**, Flight records the reservation and publishes `FlightBooked`. Hotel observes the event, records its reservation, and publishes `HotelBooked`. Car consumes it and publishes its outcome. The services subscribe to the relevant failure events to run their own compensations.
- With **orchestration**, a [workflow engine](../10-problems/11-workflow-engine-as-a-service.md) records the trip's progress and sends the next command. After `FlightBooked`, it asks Hotel to book. After `HotelBooked`, it asks Car to book. After a confirmed car decline, the workflow engine asks Hotel and then Flight to cancel.

Choreography distributes the transitions across subscriptions. A team needs to be able to trace each event and see which service owns its response. Orchestration puts the decisions in one durable workflow. Each participant still owns its local operation and outcome.

An orchestrator is not a 2PC coordinator. The orchestrator itself holds no database prepare locks across services. It only sequences commands between independent, already-committed local transactions. Losing it *pauses* progress; it never blocks anyone's rows (contrast section 7).

| Choose | When |
| --- | --- |
| Choreography | Linear event dependencies small enough to trace and operate across teams |
| Orchestration | Branching, parallel steps, explicit compensation, or a need to query the state of the whole flow |

Choose the option that gives the on-call team enough evidence to locate and resume a stalled trip. The figure transfers these two approaches to a checkout workflow.

![Choreography versus orchestration for checkout](./assets/distributed-transactions/13-saga-orchestration-choreography.svg)

Compensations must be designed, not assumed. A compensation is rarely a perfect inverse. You cannot un-send an email; you send an apology. You cannot un-ship a package; you start a return. Compensations are semantic, idempotent, and must themselves never fail-and-stay-failed (if `C2` can fail, it needs its own retry/forward-recovery, or the saga gets stuck half-undone). The retries lean directly on [idempotency tokens](04-idempotency-tokens.md) and the at-least-once delivery machinery in the [messaging note](../08-async/01-messaging-and-streams.md).

A saga composes durable local transactions with business compensations. It does not provide the all-or-nothing rollback or isolation of one ACID transaction. A refund is a new visible operation, and compensation can fail or need manual repair. Cross-service invariants require application design. Section 14 explains those visible intermediate states.


## 14. The isolation a saga does not give you

A saga commits each local step independently. An inventory service can publish a reservation as pending while payment is unresolved. If fulfillment treats pending as ready, it may ship an order the saga later cancels. The provisional state was committed locally. The business workflow still needed a rule about what other services could do with it.

Separate two other cases. A later step that writes a value based on an old read can overwrite a concurrent change. A step that reads the same record twice can see different workflow states. Use a conditional write for the first case and decide which version or state a workflow needs in the second.

The staff-level framing of saga structure comes from a transaction taxonomy (Garcia-Molina; popularized by Caitie McCaffrey and Chris Richardson). Every step is one of three kinds, split around a single **pivot**:

![Saga step taxonomy: compensatable, pivot, retriable](./assets/distributed-transactions/14-saga-taxonomy.svg)

- **Compensatable transactions**: steps before the pivot. Each can be undone by a compensation if a later step fails.
- **The pivot transaction**: the point of no return. Once it commits, recovery works forward. If it aborts before taking effect, reverse the completed steps that need compensation. Choose it deliberately: it's the last reversible decision, or the first irreversible one (the actual money capture, the physical ship).
- **Retriable transactions**: steps after the pivot. Make these steps idempotent and repeatable after transient failures. If retries are exhausted or manual action is necessary, keep the saga state available for repair.

Before the pivot, run durable compensations for completed steps when required. After the pivot, retry or escalate unfinished work. Name the owner and status exposed to the customer in both cases.

To control the missing-isolation anomalies, you apply **countermeasures** (Richardson's catalog). These are the staff-level vocabulary:

| Countermeasure | What it does | Use when |
| --- | --- | --- |
| Semantic lock | Mark the record with an in-progress flag (e.g. `ORDER_PENDING`); other sagas see the flag and wait, reject, or branch. | Expose that a business operation is provisional and require readers to handle it. |
| Commutative updates | Design operations so order doesn't matter (increment/decrement instead of set), so a lost update can't occur. | Counters, balances where +/- commutes. Use a separate guard for a capacity or nonnegative-balance rule. |
| Pessimistic view | Delay publication of the state other services must act on until its prerequisites are durable. | When a specific read is high-stakes. |
| Reread value | Optimistic check: re-read and compare (version/`updated_at`) before writing; abort and restart on mismatch. | Lost-update protection without locks. |
| Version file / by value | Record operations so they can be reordered/replayed; or route high-risk requests to 2PC and low-risk to sagas by value. | Mixed-criticality flows. |

> [!WARNING]
> Treat a pending business state as pending even after its local transaction commits. Check that payment and allocation reached the required state before publishing a fulfillment event.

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

The relay waits for the broker's required durability acknowledgment before marking event `e17` as sent. If the acknowledgment is lost or the relay crashes before recording it, the relay can publish `e17` again. The consumer stores that same identity with its local mutation.

```text
Consumer receives event e17.
BEGIN
  Insert e17 into the inbox with a unique event ID.
  If the insert won, apply the local business mutation.
COMMIT
Acknowledge the event.
```

If the consumer crashes before commit, both writes roll back and a retry can apply them. If it crashes after commit and before acknowledgment, a retry finds the inbox row and skips the mutation. The guarantee covers this database's effect. If updates to one order must stay ordered, relay workers need to preserve that order before publishing, or consumers need to validate an entity version and handle gaps. Routing an entity key to one broker partition preserves the order the broker received. A provider call needs a separate durable operation and recovery protocol. [Messaging and Streams](../08-async/01-messaging-and-streams.md) · [Idempotency Across External Effects](06-idempotency-for-external-effects.md).

## 16. Choosing the transaction boundary

Choose the smallest transaction boundary that can enforce the operation’s invariant.

![Decision tree: from co-location to 2PC to saga](./assets/distributed-transactions/16-decision-tree.svg)

1. Can the data be co-located on one shard? Choose a partition key (or a *colocation* / entity-group key) that puts the rows that must change together on the same node, and the cross-node problem evaporates into a local transaction. A bank that shards by `customer_id` makes "transfer between two of my own accounts" local; a marketplace that colocates an order with its line items makes "place order" local. This is the single highest-leverage move and the one strong candidates reach for first. (See [partitioning and sharding](../05-scaling-data/02-partitioning-and-sharding.md) and [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md).)

2. Can the operation be made a single idempotent write that fixes itself on retry? If atomicity is really "this one effect must happen exactly once," an [idempotency key](04-idempotency-tokens.md) plus a retry loop is far cheaper than a protocol.

3. Does it truly need cross-shard atomic commit with isolation (money, inventory, double-booking)? Then 2PC over a consensus-replicated store (section 10), Spanner, CockroachDB, YugabyteDB. Accept the latency (section 11) and keep participants in one region. Pay this cost only where a torn state is a correctness incident.

4. Is it a multi-step business process across services, tolerant of brief visible intermediate states? Then a saga (sections 13 to 14) with explicit business states and a defined irreversible transition.

5. Is one side just "tell others what happened"? Then a **transactional outbox** (section 15) + idempotent consumers. Eventual consistency, no distributed lock.

Check durable notification as a separate boundary. A saga step can use an outbox to publish an event after its local state commits. A local transaction can use the same pattern.

| Signal in the prompt | Reach for |
| --- | --- |
| "Transfer between two accounts," strong consistency, low latency, same region | Co-locate → local txn (rung 1) |
| "Resolve one provider charge after a timeout" | Durable operation, provider identity, and evidence-based recovery (Chapter 6). |
| "Reserve inventory and use an external payment provider" | Durable inventory guard and an idempotent checkout saga. Typical payment APIs do not participate in prepare. |
| "Book flight + hotel + car across services," human-in-the-loop, minutes-long | Saga + compensations (rung 4) |
| "When an order is placed, notify shipping/analytics/email" | Outbox + idempotent consumers (rung 5) |

> [!CAUTION]
> The reflex to resist is reaching for two-phase commit the moment data spans nodes. Ask first whether the atomic part has to span nodes at all. A distributed transaction is a last resort with a price tag rather than a default.

## 17. Incidents

Each of these is a symptom you will see in a dashboard or a page, with the signal that identifies it and the section holding the fix.

### Transactions pile up on rows nobody is writing to

Signal: lock-wait queues grow on a handful of rows; the transactions holding them are in `prepared` state with no active session; in-doubt transaction age climbs.

<details><summary>Cause and fix</summary>
The coordinator died after prepare, so prepared participants are holding locks and waiting for a decision that nobody can supply (section 7). Bound the waiters’ lock waits and recover the in-doubt branches from their authoritative durable decision. If the decision is unavailable, escalate and keep those branches prepared. Long term this is the reason to put the decision in a replicated transaction record rather than on one coordinator's disk (section 10). Alert on the age of the oldest in-doubt transaction, not on coordinator liveness.
</details>

### One branch of a transaction committed and another aborted

Signal: a reconciliation job finds a debit with no matching credit; the amounts balance nowhere.

<details><summary>Cause and fix</summary>
An operator issued heuristic decisions on in-doubt XA branches and guessed differently on two of them, which is a direct AC1 violation (section 5). XA returns `XA_HEURMIX` for exactly this. The fix is procedural before it is technical: make recovery automatic so no human is ever asked to guess, and if a heuristic was issued, treat it as a data-corruption incident requiring reconciliation rather than a resolved ticket.
</details>

### A coordinator that was replaced issues a commit anyway

Signal: a commit or abort arrives for a transaction the current coordinator already resolved, from a process everyone believed was gone.

<details><summary>Cause and fix</summary>
A paused coordinator can resume and send a message from an older epoch. Check who may issue a new instruction at the destination. An already durable decision survives ownership changes. The replacement coordinator reads and re-delivers that same decision under its current authority. [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md#13-fencing-tokens).
</details>

### Commit latency jumps from milliseconds to hundreds of milliseconds

Signal: p99 commit latency steps up and stays there; contended-key throughput collapses at the same moment.

<details><summary>Cause and fix</summary>
A transaction quietly began spanning regions, usually because a participant leader moved or a new shard joined the transaction (section 11). Commit latency depends on the sequential WAN and consensus waits on this transaction's critical path, and the contended-key ceiling of `1 / mean_exclusive_lock_hold_time` falls with it. Pin participant leaders to one region, alert when a transaction's participants span regions at all, and capacity-plan contended keys by lock-hold time rather than by CPU.
</details>

### External consistency breaks while every node reports healthy

Signal: a read that should have seen a committed write does not; TrueTime epsilon or measured clock offset spiked shortly before.

<details><summary>Cause and fix</summary>
Commit-wait is only as sound as the clock-uncertainty bound it waits out (section 12). A bad GPS or NTP source widens real uncertainty beyond the assumed bound, so the wait ends too early and a later reader can miss the write. Monitor the assumed clock bounds. If they cannot be established, stop serving operations that depend on them or use a supported fallback.
</details>

### A business process is neither completed nor cleanly undone

Signal: sagas sitting in a non-terminal state past their expected duration; a compensation retrying and failing repeatedly.

<details><summary>Cause and fix</summary>
A compensation failed and stayed failed, so the saga is stranded part-way through its unwind (section 13). Compensations need the same idempotency and retry treatment as forward steps, and anything past the pivot must be designed to eventually succeed rather than to be undone. Operationally this needs a dead-letter path and a runbook, because a stuck saga is a business-state problem that no amount of retrying will always fix.
</details>

### Someone acted on a value that later ceased to exist

Signal: a customer was billed, notified, or shipped for an order that was subsequently cancelled by a compensation.

<details><summary>Cause and fix</summary>
Another actor used a committed local state that the business workflow still considered provisional (section 14). Local isolation levels do not isolate the whole workflow across services. Add a semantic lock so the in-progress state is explicit and other readers branch on it, and reorder the saga so the riskiest update happens as late as possible.
</details>

### Events stop arriving while the database looks fine

Signal: outbox depth and oldest-unpublished age both climbing; downstream consumers idle; no errors in the writing service.

<details><summary>Cause and fix</summary>
The relay fell behind or died (section 15). The business writes are committing correctly, which is exactly why this is invisible from the writing service's own metrics. Monitor the age of the oldest unpublished outbox row rather than the publish rate, and make consumers idempotent so they survive the flood when the relay recovers and republishes.
</details>

## 18. What this does not solve

- Two-Phase Commit preserves agreement under its failure assumptions, including retention of required durable state. Progress requires the necessary participants and decision record to be reachable.
- Replicate the decision and the participant state needed to recover. Losing access to any required quorum can still delay resolution.
- Three-Phase Commit does not fix blocking under the failures that actually occur. Its non-blocking proof assumes a synchronous network with no partitions; add a partition and it produces committed-here, aborted-there instead.
- Atomic commit supplies a shared outcome. A cross-shard read needs a common snapshot and enough applied state on each shard to serve it (section 12).
- A global commit timestamp is not free. It costs a wait, a hop to a sequencer, a restart, or a pre-ordering, and the choice among those is the design decision.
- A saga does not automatically provide global ACID atomicity or isolation. Local steps are atomic and durable; global consistency depends on reservations, compensations, retries, and reconciliation.
- The outbox does not make publishing atomic with the database write. It makes the promise to publish atomic, then delivers that promise at least once.
- A relay can publish the same outbox event twice. Commit the event ID with the consumer's local mutation so a retry cannot repeat that mutation.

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

Start by naming the writes that need a shared outcome and what a concurrent reader is allowed to see. Check whether those writes can share one local transaction.

Five questions that change the design, worth asking before you pick a mechanism:

- Must the participants reach a single atomic outcome? What should a read spanning those participants see during recovery?
- Same region or cross-region? This sets the latency and the contended-throughput ceiling.
- Is the cross-node write contended on one hot key, or spread across many? This decides whether the lock-hold ceiling matters at all.
- Do all participants support prepare, or are some third-party services? You cannot 2PC the internet.
- Is any step irreversible? That step is the pivot, and it determines the saga's shape.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why does 2PC block? | The coordinator holds the only copy of the decision | That it is an AC5 violation, inherent to one decision-maker, and that 2PC is Paxos Commit at F=0 |
| Why not 3PC? | It is more round trips | A concrete partition that yields committed-here and aborted-there, and the framing that it trades a liveness failure for a safety failure |
| What does Spanner do differently? | It uses Paxos | 2PC across shards for agreement, consensus within each shard for durability, so every force-write becomes a majority rather than one disk |
| How fast can a contended row go? | It depends on the network | `1 / mean_exclusive_lock_hold_time`, computed out loud: 150 ms mean hold time gives about 6.7 writes/s on the contended key |
| What commits in a saga? | Local steps commit. A later action can compensate an earlier one. | That compensation is a new business operation, local commits remain visible, and semantic reservations or failed compensation can delay other workflows |
| What guarantee does the outbox give the consumer? | At-least-once delivery when the relay and broker recover. | Commit the event identity and local mutation together. A separate provider effect needs the provider’s retry or resolution contract. |
| When would you not use any of this? | When eventual consistency is fine | Co-location as the first move, since the highest-leverage fix is making the atomic part local |

Mistakes that cost points: proposing 2PC before asking whether the data can be co-located; proposing 3PC as the fix for blocking; saying "exactly once" without naming an idempotent consumer; allowing fulfillment to act on a provisional saga state; and quoting cross-region strong consistency without quoting its latency.

The problems that use this note: [Workflow Engine](../10-problems/11-workflow-engine-as-a-service.md) for orchestration, and any design touching payments, inventory, or booking, where a torn state is a correctness incident rather than a stale number.

### Drills


1. A teammate proposes fixing the section 1 dual-write by "wrapping both account updates in a try/catch and retrying the failed one." Give two distinct scenarios where this still corrupts the ledger, and name the property (AC1–AC5) each one violates.
2. Walk the 2PC recovery action for all five crash points in section 6 from memory. For the in-doubt participant case, explain why the cooperative termination protocol helps but cannot guarantee termination.
3. Explain to a skeptical senior engineer why 3PC is not the answer to the blocking problem, using a concrete partition scenario that produces a committed-here / aborted-there split.
4. State the sense in which "2PC is Paxos Commit with F = 0," and use it to explain which coordinator failure a replicated quorum can tolerate and when a prepared participant can still block.
5. A hot inventory row for a flash sale is updated under cross-region 2PC with a 120 ms mean exclusive lock hold. Compute the maximum sustained TPS on that single row, then propose two design changes that raise the ceiling without weakening correctness.
6. Two shards each run internally-consistent MVCC, yet a cross-shard report observes money that has left the system. Explain the anomaly and how a common read timestamp and a readiness check on each range prevent the partial result, including what that fix costs on the write path.
7. Design the saga for "book flight + hotel + car." Identify the pivot, classify each step as compensatable/pivot/retriable, and name the specific countermeasure you'd use to keep another service from treating a provisional hotel reservation as final.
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
  Safety assumes preserved protocol state. Prepared participants can block when the
  authoritative decision is unavailable.
  Presumed abort applies to authoritative missing protocol state under its retention rules.
  A lost client reply is resolved by business operation ID.

3PC:
  adds PRE-COMMIT so a new coordinator can deduce the outcome. Non-blocking ONLY under
  synchronous network + no partitions. Under a partition → split-brain (AC1 broken). Dead.

The fix = consensus:
  Paxos Commit: replicate votes/decision across 2F+1 acceptors. Survives F failures.
  2PC = Paxos Commit with F=0 (one acceptor) → that's exactly why it blocks.
  Spanner/CockroachDB: 2PC across shards, each shard a Raft/Paxos group; prepared writes
  (intents) and the txn record are majority-replicated → able to recover coordinator-process failures while required quorums remain available.

Cost:
  synchronous commit: slowest prepare + durable decision + slowest completion.
  cross-region: derive the sequential WAN waits; 4–6× RTT is only an illustrative budget.
  LOCK-HOLD CEILING: max TPS per contended key ≈ 1 / mean_exclusive_lock_hold_time. Hot key + WAN = single digits.
  2PC preserves atomic agreement by blocking; CAP consistency additionally concerns linearizability.

Isolation across shards:
  cross-shard reads need a shared timestamp and evidence each range can serve it:
  TrueTime, safe time (Spanner) · timestamp oracle (Percolator) ·
  HLC, uncertainty handling, closed timestamps (CockroachDB) · input order (Calvin).

Escape hatches:
  Saga = local txns + compensations. No distributed lock. local ACID steps; compensation is not global ACID rollback.
    structure: [compensatable...] → PIVOT → [retriable...]; countermeasure = semantic lock.
    orchestration (central, default) vs choreography (event-driven).
  Outbox: commit business change and event together, then publish.
  Consumer: commit event ID and local effect together, then acknowledge.

Choose the atomic scope first. Check durable notification separately:
  1 co-locate on one shard → local txn      2 idempotent single write + retry
  3 atomic commit over replicated participants that support prepare
  4 saga (cross-service, tolerates visible intermediate state)
  5 outbox + idempotent consumers (just notify others)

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
