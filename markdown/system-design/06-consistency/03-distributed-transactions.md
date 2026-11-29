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

Each call is a correct single-node transaction. `Debit` commits durably on shard A. Then the process is OOM-killed, or shard B is mid-failover, or a GC pause stretches past the RPC deadline. The credit never runs. Alice is $60 poorer, Bob is no richer, and no record anywhere says a credit is owed.

![A dual-write that half-commits and loses money](./assets/distributed-transactions/01-dual-write-failure.svg)

`Debit` and `Credit` each do their job. The problem is that the code never has a moment when both changes are done but neither is final. The instant `Debit` returns, it is committed and visible. Shard A has no idea shard B exists, and nothing can tell shard A to undo its commit if shard B fails.

Reversing the order fails the other way: credit first, crash, and Bob has $60 that came from nowhere. Retrying is no better. If the retry is a new attempt at the whole transfer, a crash after the debit leads to a second debit, and Alice is down $120.

The missing piece is a state in which each shard has done its work and made it durable, but hasn't made it visible, and can still go either way. Each shard's part of the transaction is called a **branch**. If every branch can wait in that state for one shared decision, all branches end the same way even when messages are lost. Section 4 builds that state.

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

AC1–AC4 are **safety**: nothing bad happens. AC5 is **liveness**: something good eventually happens.

The protocol in section 4, Two-Phase Commit, satisfies AC1 to AC4 as long as its durable logs survive. It does not satisfy AC5. A participant that has promised to commit can be left waiting indefinitely if the coordinator's decision becomes unreachable, and sections 7 to 9 are about that gap.

No change to 2PC's messages fixes this while one process holds the only copy of the decision. A waiting participant can't guess, because the decision might already have been carried out elsewhere. The fix is to store the decision on several machines so that losing one doesn't make it unreachable. That is consensus, which section 9 applies and [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) teaches in full.


## 4. Two-Phase Commit

Two-Phase Commit (2PC) is the standard atomic commit protocol. It takes two round trips from the coordinator to the participants and records one durable decision.

![Two-Phase Commit happy path with the durable log points marked](./assets/distributed-transactions/03-2pc-happy-path.svg)

**Phase 1, voting (also called prepare).** The coordinator sends `PREPARE` to every participant. Each participant does all the work it can *short of committing*: validates, acquires locks, and force-writes a **prepare record** to its own durable log containing enough redo/undo information to either finish or roll back after a crash. Then it replies:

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

A participant that votes Yes enters the **prepared** state, and every recovery rule in this note depends on what that state allows:

> [!IMPORTANT]
> Once a participant votes Yes, its log must preserve the prepared state across crashes. It waits for the authoritative decision because a different participant may already have learned either outcome.

That is why the prepare record is force-written (fsync'd) before the Yes vote leaves the wire. If the participant crashes one millisecond after voting Yes, it must come back up, read its log, see the prepare record, and know: *I am in-doubt. I am still holding a promise. I must not touch these rows and I must ask the coordinator what happened.* A participant that voted Yes and then forgot would release its locks and might abort on its own, breaking AC1 if the coordinator decided commit.

The prepared state has three practical effects:

1. Locks are held across the network round trip, not just across local work. On one machine, a row lock lasts until the transaction ends; its duration depends on the work inside that transaction. In a locking 2PC implementation, a row can be locked during local work and stays locked through `PREPARE` until the decision is applied, which spans the slowest participant's prepare, the coordinator's decision fsync, and the commit broadcast. Lock-hold time is now a network-and-fsync quantity, not a CPU quantity. Section 11 turns this into a throughput ceiling.

2. The coordinator's log is the system's memory. Everything hinges on the coordinator durably recording the decision before announcing it. If the coordinator can lose that log (single disk, no replication), the whole protocol's safety rests on one disk. Section 9 replaces that disk with a consensus group precisely because of this.

3. Heuristic decisions are a controlled violation of AC1. In the XA standard (the X/Open interface that lets a transaction manager drive 2PC across heterogeneous databases and brokers), an in-doubt participant that has been blocked too long can be *heuristically* resolved by an operator, forced to commit or abort without the coordinator. This is sometimes operationally necessary and is always a known correctness hazard: if the operator guesses wrong, you get exactly the "commit here, abort there" split AC1 forbids. XA even has a return code for it (`XA_HEURMIX`). XA offers this override because the blocking in section 7 can last long enough that operators need some way out.


## 6. Recovery from each crash point

After a crash during `t60`, each recovering process checks its durable record before acting. Match an incoming decision to the transaction ID. Repeating an already applied decision leaves the same local outcome.

| Who crashes | When | On recovery, the rule is | Why it's safe |
| --- | --- | --- | --- |
| Participant | before writing its prepare record | No prepare record → unilaterally abort | It never promised anything; coordinator will see a missing vote and abort globally. |
| Participant | after prepare, before decision (in-doubt) | Has prepare record, no outcome → ask the coordinator and wait | It surrendered autonomy; only the coordinator knows the outcome. |
| Participant | after applying the decision | Has commit/abort record → redo/undo from log, idempotent | The decision is already durable locally; just finish. |
| Coordinator | before writing the COMMIT record | No commit in the intact authoritative log → abort under the protocol’s recovery rules | No participant can have committed, because commit follows the log write. |
| Coordinator | after COMMIT logged, before all sent | Decision logged → re-send COMMIT to everyone, idempotently | The commit point passed; participants are in-doubt waiting for exactly this. |

**Presumed abort** saves the coordinator work on aborts. It writes no durable record for an abort and forgets the transaction at once. Later, if an in-doubt participant asks about `t60` and the coordinator's log has no record of it, the coordinator answers abort. This is safe because a COMMIT record is never forgotten early: the coordinator keeps it until every participant has acknowledged. So "no record" can only mean the transaction aborted or never reached a decision. The rule needs a log that was read successfully. An unreachable log or an unavailable replica is not "no record," and a participant must keep waiting. **Presumed commit** is the opposite trade: commits need no ACKs, but the coordinator must durably record the participant list before sending `PREPARE`.

The client uses a separate rule. If the reply for `t60` was lost, it recovers the business outcome by transfer ID. The coordinator is allowed to forget protocol state after completion. See [Idempotency Tokens](04-idempotency-tokens.md).

A prepared participant can also ask the other participants, which is called the **cooperative termination protocol**. If any peer has already learned the outcome, or never voted Yes and so knows the result must be abort, the participant can finish. If every reachable peer is also prepared and the coordinator's decision is unreachable, the participant remains in doubt.

## 7. The blocking problem

Shard A restarts with `PREPARED t60` in its log. It cannot reach the coordinator or shard B.

![The 2PC blocking window: a dead coordinator leaves prepared participants holding locks](./assets/distributed-transactions/04-2pc-blocking.svg)

| Possible history | What shard A sees |
|---|---|
| B rejected the transaction and the coordinator decided ABORT. | Its own `PREPARED t60` and no decision. |
| B voted Yes, the coordinator recorded COMMIT, and B already applied the credit. | Its own `PREPARED t60` and no decision. |

The same local evidence is compatible with opposite decisions. A must hold the prepared state until it can verify the outcome. In a locking implementation, that can delay other updates to Alice's row. If an inaccessible decision keeps the row locked for 30 seconds, conflicting writes cannot complete during that interval. A wait timeout can release a caller waiting behind the prepared branch. The prepared branch itself still needs a decision.

Two designs try to shorten that wait. Three-Phase Commit adds another phase so that participants can work out the decision themselves. Section 9 instead stores the decision on several machines.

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

Almost no production system uses 3PC, for two reasons:

1. It assumes away the failure that actually happens: network partitions. 3PC's safety rests on the synchronous model, bounded message delay, reliable failure detection. Under an asynchronous network with partitions, it breaks. Suppose a partition splits the participants into two groups. One group contains pre-committed participants and elects a recovery coordinator that decides commit. The other group contains participants that never reached pre-commit, elects its own coordinator, and decides abort. When the partition heals, you have a committed-here / aborted-there split, a direct AC1 violation. 3PC traded *blocking* (a liveness failure, recoverable) for *split-brain* (a safety failure, corrupting). That is a bad trade.

2. It adds a third round trip and more forced log writes to every transaction, raising latency and lowering throughput, in exchange for a non-blocking guarantee that holds only in a failure model that production networks violate.

3PC tries to let participants infer the decision. The approach that works in production keeps one authoritative decision and makes it survive the loss of any single machine.


## 9. Replacing the coordinator with consensus

In 2PC the decision lives on one disk. Replace that disk with a group of `2F+1` machines, called **acceptors**, and count a value as decided once a majority of them (`F+1`) has stored it durably. Any two majorities of the same group share at least one machine. So when the coordinator dies, a replacement coordinator that reads from any majority is guaranteed to reach a machine that holds the decision, if one was made. With 5 acceptors (`F=2`), any two can fail and the decision is still reachable. [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md) shows how the consensus protocol keeps two coordinators from storing conflicting values in the same group.

![A single coordinator log and a quorum-replicated decision](./assets/distributed-transactions/06-replicated-commit.svg)

**Paxos Commit** (Gray and Lamport) applies this to 2PC. Each participant's vote, Prepared or Aborted, is decided by its own consensus instance on the shared acceptors. The transaction commits only if every instance decides Prepared. A participant no longer depends on one coordinator: it can read every vote from a majority of acceptors and compute the outcome itself. Plain 2PC is the `F=0` case: one acceptor, the coordinator's disk, so losing it loses the decision.

Blocking doesn't disappear. If a majority of acceptors is unreachable, nobody can read or write the decision, and prepared participants wait. The difference is that waiting now needs `F+1` simultaneous failures instead of one. [Consensus on Transaction Commit](https://www.microsoft.com/en-us/research/publication/consensus-on-transaction-commit/).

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
| `STAGING` | The record lists the transaction's in-flight writes. If every listed write succeeded, the transaction is committed even though the record still says `STAGING`. Recovery checks each listed write before deciding. |
| `COMMITTED` | The record establishes commitment. Intents can be resolved to committed values. |
| `ABORTED` | Roll back or remove any remaining intents. |

![Recovery uses the durable record and, for STAGING, the named in-flight writes](./assets/distributed-transactions/09-coordinator-recovery.svg)

**Parallel Commit** is why `STAGING` exists. A plain 2PC writes the intents, waits, then writes `COMMITTED`, which is two sequential consensus writes. CockroachDB instead writes the `STAGING` record with the list of intents at the same time as the intents themselves, and acknowledges the client as soon as all of those writes succeed. That saves one round of consensus latency. It flips the record to `COMMITTED` afterwards, in the background.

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

Measure how long a transaction holds the exclusive lock, from acquisition to release. Take a cross-region 2PC with a 50 ms round trip between the coordinator and each participant, and assume each durable write takes one round trip to a quorum in other regions:

```text
lock taken during local work on shard A          ~0 ms
PREPARE round trip (slowest participant)         50 ms
coordinator writes COMMIT to its quorum          50 ms
COMMIT reaches shard A, which applies it,
  then releases the lock                         50 ms
mean exclusive lock hold                        ~150 ms
```

Only one transaction holds the row's lock at a time, so the row completes at most `1 / 0.150 s ≈ 6.7` writes per second. At 120 ms, it is about `8.3` writes/s. Queuing adds client latency but doesn't raise that ceiling.

Moving range leaders nearer each other can shorten the network waits. Moving coupled writes into one transaction boundary can remove a coordination round. If the invariant allows partitioning, send independent keys to independent rows.

## 12. A snapshot that spans shards

Shard A applies Alice's debit. Shard B has the same committed transaction to apply, but has yet to expose Bob's credit. A query that reads A and B independently can observe an apparent $60 loss.

![Cross-shard snapshot using one read timestamp and a check on each range](./assets/distributed-transactions/11-cross-shard-snapshot.svg)

Transfer `t60` commits at timestamp `s=20`. The report asks for `T=23`. Both ranges must provide versions that include the transfer. A range can serve a read at timestamp 23 only when it knows it holds every write with a timestamp up to 23 and won't accept another one below it; Spanner calls this the range's safe time and CockroachDB its closed timestamp. Range A is safe to read at 23, but range B has applied only through 19. The report waits for B or resolves the provisional write. If the caller explicitly permits stale data, it can restart the whole read at a supported timestamp before 20. It returns the result only after verifying that both ranges served the same supported timestamp.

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

**Backward and forward recovery.** Backward recovery compensates the already-completed steps (cancel the hotel, then the flight). Forward recovery retries the failed step until it succeeds, used when the step *must* eventually happen (charging an account that is only temporarily down). Most sagas compensate backward up to a pivot, then push forward after it (section 14).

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

Each compensation has to be designed as its own business operation, because it is rarely a perfect inverse. You cannot un-send an email; you send an apology. You cannot un-ship a package; you start a return. Compensations are semantic, idempotent, and must themselves never fail-and-stay-failed (if `C2` can fail, it needs its own retry/forward-recovery, or the saga gets stuck half-undone). The retries lean directly on [idempotency tokens](04-idempotency-tokens.md) and the at-least-once delivery machinery in the [messaging note](../08-async/01-messaging-and-streams.md).

A saga composes durable local transactions with business compensations. It does not provide the all-or-nothing rollback or isolation of one ACID transaction. A refund is a new visible operation, and compensation can fail or need manual repair. Cross-service invariants require application design. Section 14 explains those visible intermediate states.


## 14. The isolation a saga does not give you

A saga commits each local step independently. An inventory service can publish a reservation as pending while payment is unresolved. If fulfillment treats pending as ready, it may ship an order the saga later cancels. The provisional state was committed locally. The business workflow still needed a rule about what other services could do with it.

The anomalies from [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md) come back at the workflow level. A lost update: a saga step reads a hotel booking, a customer edit changes it, and the step writes back a value computed from its stale read. A non-repeatable read: a step reads the trip as `PENDING`, another saga cancels it, and a later step reads it as `CANCELLED` within the same saga. Each local database isolates its own transaction, but nothing isolates the saga as a whole. The countermeasures at the end of this section are the workflow-level fixes.

Saga structure is usually described with a taxonomy of steps (Garcia-Molina and Salem; popularized by Caitie McCaffrey and Chris Richardson). Every step is one of three kinds, split around a single **pivot**:

![Saga step taxonomy: compensatable, pivot, retriable](./assets/distributed-transactions/14-saga-taxonomy.svg)

- **Compensatable transactions**: steps before the pivot. Each can be undone by a compensation if a later step fails.
- **The pivot transaction**: the point of no return. Once it commits, recovery works forward. If it aborts before taking effect, reverse the completed steps that need compensation. Choose it deliberately: it's the last reversible decision, or the first irreversible one (the actual money capture, the physical ship).
- **Retriable transactions**: steps after the pivot. Make these steps idempotent and repeatable after transient failures. If retries are exhausted or manual action is necessary, keep the saga state available for repair.

Before the pivot, run durable compensations for completed steps when required. After the pivot, retry or escalate unfinished work. Name the owner and status exposed to the customer in both cases.

To control the missing-isolation anomalies, apply **countermeasures** from Chris Richardson's catalog:

| Countermeasure | What it does | Use when |
| --- | --- | --- |
| Semantic lock | Mark the record with an in-progress flag (e.g. `ORDER_PENDING`); other sagas see the flag and wait, reject, or branch. | Expose that a business operation is provisional and require readers to handle it. |
| Commutative updates | Design operations so order doesn't matter (increment/decrement instead of set), so a lost update can't occur. | Counters, balances where +/- commutes. Use a separate guard for a capacity or nonnegative-balance rule. |
| Pessimistic view | Delay publication of the state other services must act on until its prerequisites are durable. | When a specific read is high-stakes. |
| Reread value | Optimistic check: re-read and compare (version/`updated_at`) before writing; abort and restart on mismatch. | Lost-update protection without locks. |
| Version file | Record each operation on a record as it arrives, so operations that arrive out of order (a cancel before its booking) can be applied in the right order. | Steps that can arrive reordered through a broker. |
| By value | Choose the mechanism per request by its risk: route high-value requests through a distributed transaction and low-value ones through the saga. | Mixed-criticality flows. |

> [!WARNING]
> Treat a pending business state as pending even after its local transaction commits. Check that payment and allocation reached the required state before publishing a fulfillment event.

## 15. The transactional outbox

Section 1's dual write spanned two databases. The more common case is a service that must update its database and publish an event ("order placed") so other services react. The database and the broker are two systems, so writing to both has all of section 1's failure modes, and a PostgreSQL commit and a Kafka publish can't share one transaction.

The **transactional outbox** turns the problem back into a local transaction:

![The transactional outbox: one local commit, then a relay publishes](./assets/distributed-transactions/15-outbox.svg)

```sql
BEGIN;
  INSERT INTO orders (id, status, ...) VALUES (...);      -- the business write
  INSERT INTO outbox (id, topic, payload) VALUES (...);   -- the "I will publish" record
COMMIT;                                                   -- ONE local transaction → atomic
```

The business row and the intent-to-publish are written in one local transaction, so they are atomic by the single-node guarantee you already trust. A separate **relay** then reads the outbox and publishes to the broker:

- **Polling relay**: a worker `SELECT`s unpublished rows, publishes, marks them sent. Simple; adds poll latency and DB load.
- **CDC relay**: a change-data-capture tool (Debezium et al.) tails the database's replication log and publishes outbox inserts. Lower latency, no polling load, but operationally heavier. (See [Messaging and Streams](../08-async/01-messaging-and-streams.md) for choosing between a polling relay, CDC on the outbox, raw CDC, and listen-to-yourself.)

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

1. Can the data be co-located on one shard? Choose a partition key (or a colocation or entity-group key) that puts the rows that must change together on the same node, and the operation becomes a local transaction. A bank that shards by `customer_id` makes "transfer between two of my own accounts" local; a marketplace that colocates an order with its line items makes "place order" local. Ask this first, because a yes removes every protocol below. (See [partitioning and sharding](../05-scaling-data/02-partitioning-and-sharding.md) and [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md).)

2. Can the operation be made a single idempotent write that fixes itself on retry? If atomicity is really "this one effect must happen exactly once," an [idempotency key](04-idempotency-tokens.md) plus a retry loop is far cheaper than a protocol.

3. Does it truly need cross-shard atomic commit with isolation (money, inventory, double-booking)? Then 2PC over a consensus-replicated store (section 10), Spanner, CockroachDB, YugabyteDB. Accept the latency (section 11) and keep participants in one region. Pay this cost only where a torn state is a correctness incident.

4. Is it a multi-step business process across services, tolerant of brief visible intermediate states? Then a saga (sections 13 to 14) with explicit business states and a defined irreversible transition.

5. Is one side just "tell others what happened"? Then a **transactional outbox** (section 15) + idempotent consumers. Eventual consistency, no distributed lock.

Check durable notification as a separate boundary. A saga step can use an outbox to publish an event after its local state commits. A local transaction can use the same pattern.

| Signal in the prompt | Reach for |
| --- | --- |
| "Transfer between two accounts," strong consistency, low latency, same region | Co-locate → local txn (rung 1) |
| "Resolve one provider charge after a timeout" | Durable operation, provider identity, and evidence-based recovery ([Idempotency Across External Effects](06-idempotency-for-external-effects.md)). |
| "Reserve inventory and use an external payment provider" | Durable inventory guard and an idempotent checkout saga. Typical payment APIs do not participate in prepare. |
| "Book flight + hotel + car across services," human-in-the-loop, minutes-long | Saga + compensations (rung 4) |
| "When an order is placed, notify shipping/analytics/email" | Outbox + idempotent consumers (rung 5) |

> [!CAUTION]
> Don't reach for two-phase commit as soon as data spans nodes. Ask first whether the atomic part has to span nodes at all. A distributed transaction adds the latency in section 11 and the blocking in section 7 to every write it covers.

> [!IMPORTANT]
> Every participant must end with one decision, and the decision must survive a failure. 2PC keeps it on the coordinator's disk and blocks when that disk is unreachable; a consensus-replicated commit keeps it on a majority. Shrink the boundary first: co-locate the data, then use a saga or an outbox, and pay for atomic commit only where a split outcome is an incident.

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
Commit-wait waits out the assumed clock-uncertainty bound, so it is correct only while real clock error stays inside that bound (section 12). A bad GPS or NTP source widens real uncertainty beyond the assumed bound, so the wait ends too early and a later reader can miss the write. Monitor the assumed clock bounds. If they cannot be established, stop serving operations that depend on them or use a supported fallback.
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

Each protocol has a defined behavior when it can't make progress. Choose it deliberately:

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
- Do all participants support prepare, or are some third-party services? Public payment, hotel, and email APIs don't offer a prepare step.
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
9. You join a team where two microservices perform XA 2PC against each other on nearly every request and on-call is miserable. Frame the fix as a question of service boundaries and data co-location as well as code.

<details><summary>Answer sketches</summary>
1. A crash after the debit and before the credit loses the retry with the process, leaving a committed debit and no credit (AC1, agreement). If shard B rejects the credit for good (Bob's account is closed), retrying never succeeds, yet shard A has already committed: one participant effectively voted No while another committed (AC3, validity).<br>
2. See the section 6 table. The cooperative protocol helps when some peer has a decision or never voted Yes. It can't guarantee termination because every reachable peer may also be prepared while the coordinator's log is unreachable.<br>
3. Use the section 8 partition: pre-committed participants on one side recover to commit, waiting participants on the other recover to abort.<br>
4. Plain 2PC stores the decision on one acceptor, the coordinator's disk. With `2F+1` acceptors, any `F` can fail and a majority still holds every vote. A prepared participant still blocks if `F+1` acceptors are unreachable.<br>
5. `1 / 0.120 ≈ 8.3` writes/s. Co-locate the participants in one region to cut the hold time, and split the stock into several rows, each with its own share of the units, so different buyers lock different rows.<br>
6. Each shard served its own latest state, so the report saw the debit on one shard and not yet the credit on the other. Read both at one timestamp and have each range confirm it has applied every write up to that timestamp; writes pay for timestamp assignment (commit-wait or uncertainty restarts).<br>
7. Flight and hotel are compensatable, the car booking (or the payment capture) is the pivot, and the remaining steps are retriable. Mark the hotel reservation `PENDING` (semantic lock) until the pivot commits.<br>
8. "Each order event is delivered at least once, and the analytics consumer applies each event ID at most once." Producer: transactional outbox. Consumer: inbox table with a unique event ID, committed with the effect.<br>
9. If two services must commit together on nearly every request, their data belongs behind one service and one database, where a local transaction replaces XA.
</details>


### Apply the mechanism

A transfer succeeds on two shards, then one shard loses its quorum. Distinguish the durable transaction outcome from the availability of a subsequent read. Explain which evidence recovers the outcome and which quorums must return. Explain your choice aloud with a drawing in 90 seconds, including the invariant, source of truth, and failure behavior.

## 20. Quick Reference

| Topic | Remember |
|---|---|
| The problem | Two local commits can't be made atomic; a crash between them leaves one done. |
| Atomic commit | AC1 agreement · AC2 stability · AC3 validity · AC4 non-triviality · AC5 termination |
| 2PC | `PREPARE` → each participant force-logs and votes → the coordinator force-logs `COMMIT` (the commit point) → `COMMIT` → `ACK` → `END` |
| Prepared state | The participant can't abort alone and holds its locks until it learns the decision. |
| Blocking | 2PC meets AC1 to AC4 but not AC5: an unreachable coordinator log leaves prepared participants waiting. |
| Presumed abort | No record of the transaction means abort, because a `COMMIT` record is kept until every participant acknowledges. |
| 3PC | Adds pre-commit. Safe only without partitions, so not used in production. |
| Paxos Commit | Votes stored on `2F+1` acceptors; survives `F` failures. 2PC is the `F=0` case. |
| Spanner, CockroachDB | 2PC across shards, each shard a consensus group. CockroachDB's Parallel Commit saves one round of consensus. |
| Cost | Commit ≈ slowest prepare + decision write + slowest apply. A contended row completes at most `1 / lock hold` writes/s (150 ms → 6.7). |
| Cross-shard reads | One read timestamp, and each range must have applied every write up to it. |
| Saga | Local commits plus compensations: compensatable steps → pivot → retriable steps. A semantic lock marks visible pending states. |
| Outbox | Business row and event in one local transaction; the relay publishes at least once; the consumer commits the event ID with its effect. |
| Choosing the boundary | 1 co-locate · 2 idempotent single write · 3 atomic commit · 4 saga · 5 outbox |

## 21. Related Notes

![The boundary each consistency note covers](assets/consistency-series/series-map.svg)

- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): what atomicity and isolation mean on one node, and the anomalies a saga re-introduces at the business level.
- [Concurrency Control](02-concurrency-control.md): the locking and MVCC machinery underneath a participant's prepare.
- [Idempotency Tokens](04-idempotency-tokens.md): the dedup key every retried write and every compensation needs.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): the substrate that makes the commit decision survive the coordinator, and the fencing that stops a zombie coordinator.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): choosing a key that makes the coupled writes local, which is the first rung of section 16.
- [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): co-location and entity groups.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): choosing how to publish events (outbox relay, CDC, listen-to-yourself), delivery guarantees, and ordering.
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
