# Consensus, Leases, and Fencing

Worker A owns shard `7`. It pauses just before writing. Worker B takes ownership and updates the shard. When A resumes, it sends the write it prepared earlier. Which component can tell that A's write is stale?

The coordination service records who owns shard `7`. The data store decides which writes to accept. Follow the shard from owner election to the write that the data store rejects. [Isolation and MVCC](01-transaction-isolation-and-mvcc.md) covers the case where one database can enforce the whole invariant in a transaction.

## 1. Split brain after a partition

The coordination service has three replicas and starts with one leader. Their log records ownership for shard 7. The shard's data store is a separate destination. The network separates that leader from the other two replicas. The two connected replicas elect a replacement. The old process still receives requests from clients on its side.

![A partition separates the old leader from a two-replica majority](assets/consensus-leases-and-fencing/01-split-brain.svg)

If a leader acknowledges an entry after writing only its own copy, a replacement leader can omit it. The entry can be durable on that one replica and still be missing from the majority used for failover. With a quorum-backed log, the isolated process can receive an operation, but it needs a majority to commit it. A separate data store needs a way to check ownership on its own writes. That check is the subject of [section 13](#13-fencing-tokens).

Timeouts determine when the connected replicas try an election. A heartbeat can be late because the leader is down, the network is slow, or the leader has paused. The election must preserve committed state in all three cases.

## 2. The impossibility results: Two Generals and FLP

A client sends a request and never sees an acknowledgment. The server may have received the request, and its reply may have been lost. A further acknowledgment has the same problem. The **Two Generals** result shows why any finite exchange over a lossy channel can leave the participants uncertain about what the other side knows.

The **FLP result** concerns a different problem. In a fully asynchronous system, a deterministic consensus protocol can be forced to run indefinitely with even one possible crash. A delayed process and a crashed process are indistinguishable until the delayed process responds.

Protocols such as Paxos and Raft preserve safety while messages are delayed or reordered. To make progress, they need a communicating quorum and a sufficiently stable period for one leader to drive the protocol. **Partial synchrony** describes a model where message delays become bounded eventually, even though the protocol cannot know the stabilization time in advance.

## 3. Agreement by quorum intersection

In a five-replica group, any two sets of three replicas overlap. If replicas A, B, and C accepted an earlier decision, a later majority must include at least one of them.

![Overlapping quorums in a five-replica group](assets/consensus-leases-and-fencing/02-quorum-intersection.svg)

The overlap gives the next round a way to learn earlier accepted state. Paxos adds ballot rules for how to use it. Raft constrains which log may win an election and how it may be committed.

The rest of this note uses one correctness term for single values. A system is **linearizable** if every operation appears to take effect at one instant between its start and its end, as if there were one copy of the data. A read that starts after a write has completed must return that write or a later one. This is the single-object version of the strict serializability from [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md), and it is what a stale read from an old leader violates.

A read quorum is a separate application of the same set arithmetic. With a fixed replica set, `R + W > N` forces a read quorum to intersect a completed write quorum. To infer freshness you also need the replica protocol, versions, and the treatment of concurrent writes. [Leaderless replication](../05-scaling-data/05-leaderless-replication.md) works through an overlapping-quorum history that violates linearizability.

## 4. Failure detectors and partial synchrony

A **failure detector** tells a replica which peers it suspects. Raft uses heartbeat deadlines to decide when to try an election. A missed heartbeat may be a false suspicion, so the vote and commitment rules must still enforce safety.

Failure detectors are categorized by two properties:

- **Completeness:** every actually-dead node is eventually suspected.
- **Accuracy:** no live node is ever (or is eventually never) suspected.

With eventual timing bounds, timeout-based suspicion can eventually stabilize. Until then, replicas can start competing elections and still preserve agreement.

> [!NOTE]
> Formal failure-detector models include eventual leader Ω. It requires all correct processes eventually to trust the same correct process. Under a correct-majority assumption it is a weakest detector sufficient for consensus. Eventual strong accuracy requires some correct process eventually to stop being suspected. [Cornell's failure-detector papers](https://www.cs.cornell.edu/info/people/sam/FDpapers.html).

Heartbeat intervals affect how often a follower hears from its leader. The election timeout determines when it starts looking for a replacement. Section 11 treats the separate clock assumptions for leases.

| Knob | What it controls | Failure mode if misset |
|------|------------------|------------------------|
| Heartbeat interval | How often "I'm alive" is sent | Too low: chatty. Too high: slow detection. |
| Election timeout | How long before suspecting | Too low: false elections under GC. Too high: long unavailability. |

Leader flapping can reflect timeout configuration, network instability, resource starvation, or implementation bugs. Check heartbeat delay and resource pressure before changing timeouts.

## 5. Single-decree Paxos

A set of acceptors must choose one value and preserve it when a proposer crashes or messages arrive out of order. An acceptor records the highest ballot it promised and the last value it accepted.

The trick is to do it in two phases, each with a *ballot number* that imposes order:

1. Phase 1 (prepare / promise). A proposer picks a ballot number `n`
higher than any it has used before, and asks acceptors to *promise* not to accept anything with a ballot less than `n`. Each acceptor that has not already promised something higher returns OK along with the highest-numbered value it has previously accepted (if any).

2. Phase 2 (accept / accepted). Once a majority has promised, the
proposer picks a value. Critically: if any acceptor reported a previously-accepted value, the proposer must propose that value (the one with the highest ballot among reports). Otherwise it may propose its own. It sends `accept(n, v)` to acceptors, and each accepts if it has not promised a higher ballot.

When a majority accepts `(n, v)`, the value `v` is decided.

![Single-decree Paxos: two round-trips, one decision](assets/consensus-leases-and-fencing/03-paxos-message-flow.svg)

Walk through why it works:

- **No two values decided.** Any new ballot's proposer must talk to a
majority, which intersects every prior majority. A value chosen by a previous majority must survive. A value accepted only by a minority may be absent from the new replies. The proposer preserves chosen values by following the highest-accepted-ballot rule among the responses it collects.
- **Crash safety.** Acceptors persist (a) the highest ballot they
promised and (b) the highest ballot they accepted along with its value. After a crash and restart, they can pick up where they were. No promise is forgotten.
- **Delay tolerance.** Phase 1 may be repeated with ever-higher
ballots. Old proposers' messages are ignored by acceptors that have promised higher.

Suppose ballot `7` chose `X` on A, B, and C, then its proposer died. A proposer at ballot `8` obtains fresh promises from C, D, and E.

| Acceptor | Persisted accepted state it reports |
|---|---|
| C | `(7, X)` |
| D | `(6, Y)` |
| E | No accepted value |

Which value can ballot 8 propose? It takes `X` from the highest accepted ballot it learned. The acceptor reports its own accepted value even if it never learned whether a majority chose it. Each of C, D, and E now also persists a promise to refuse smaller ballots.

A fresh ballot takes two round trips. Reusing a ballot across log slots removes the first round from the steady-state write path.

> [!NOTE]
> The proposer picks the ballot number rather than the acceptors, because the ballot also resolves races between proposers: the higher ballot wins. Ballots are usually `(round_number, proposer_id)` ordered lexicographically, which makes them unique and monotonic without coordination.

## 6. Multi-Paxos and the leader steady state

To use Paxos for a *log* (a sequence of decisions, call them slots 1, 2, 3, …), you run a separate Paxos instance per slot. That is correct but pays the two-round-trip cost forever.

Multi-Paxos's insight: if the same proposer keeps winning, skip Phase 1. A leader obtains promises covering the relevant log slots, recovers previously accepted values for those slots, and then uses that ballot for new slots until challenged. A promise for one isolated slot does not automatically cover later slots. So the steady state collapses to
*one* round-trip per decision: just Phase 2.

To make this work in practice, you elect a *distinguished proposer* called the leader. The leader handles all client writes, batches them into log entries, and runs Phase 2 on each. If the leader crashes, a new election (Phase 1 with a higher ballot) chooses a successor.

The steady-state cost depends on the time to reach a write quorum and on batching. A new leader also needs time to recover entries from previous ballots.

## 7. Raft

Raft replicates a log. Each server applies committed commands in log order so every server can rebuild the same state.

Raft splits the problem into three pieces, deliberately:

1. **Leader election**: who is in charge?
2. **Log replication**: how do entries get to followers and become
   *committed*?
3. **Safety**: what guarantees that committed entries are never lost?

### Roles and terms

Every node is in one of three states: follower, candidate, or leader. Time is divided into terms, each with at most one
leader. Every message carries the term; higher-term messages win, stale-term messages are ignored.

![Raft node state machine](assets/consensus-leases-and-fencing/04-raft-states.svg)

A follower resets its election timer every time it hears from the current leader. If the timer fires, it bumps the term, becomes a candidate, and asks peers for votes. A node grants its vote if (a) it hasn't already voted in this term, and (b) the candidate's log is at least as up-to-date as its own. If the candidate gets votes from a majority, it becomes leader.

Voters compare the candidates’ last log term first. When terms match, they compare the last index. Because a committed entry is on a majority, and a winning candidate needs votes from a majority, at least one voter holds that entry and refuses a candidate whose log lacks it. That is how the committed prefix survives elections.

Two refinements keep elections from stalling. Each follower picks its election timeout at random from a range (150 to 300 ms in the Raft paper), so one follower usually times out first and wins before others start competing. With **pre-vote**, a would-be candidate first asks whether peers would vote for it, without raising its term. Peers that still hear from a healthy leader say no. Without pre-vote, a node returning from a partition with a higher term would force the healthy leader to step down.

### Log replication and commit index

The leader appends client commands to its log, then ships them to followers via `AppendEntries`. When an entry from the leader's current term is persisted on a majority of all servers, the leader can advance its **commitIndex** to that entry. This also commits preceding entries. Followers learn the new commitIndex
through subsequent heartbeats and apply entries to their state machines in order.

![Raft log replication and commit index](assets/consensus-leases-and-fencing/05-raft-log-replication.svg)

Entry 7 (`y=8`) lives only on the leader. A client request passes four separate stages:

| Stage | What happened |
|---|---|
| Received | The leader appended entry 7 locally. |
| Committed | A quorum has the required current-term entry and the leader can advance the commit index. Entry 7 has not reached this point in the diagram. |
| Applied | The state machine executes the committed entry and calculates any response. |
| Acknowledged | The leader sends that response. If the reply is lost, the client may need an operation ID to resolve the result. |

Assume entries 1–5 were committed in earlier terms before the pictured term-3 election. Their presence in the current leader follows from leader completeness; counting their current copies alone does not establish commitment.

Entry 6 is present on only two of four servers, below the quorum of three. Entry 7 belongs to the current term but has only one copy. If entry 7 reaches three servers, the leader can commit through index 7, including entry 6. The precise rule is to count replicas of a current-term entry; older-term entries are committed indirectly through that prefix. See [Raft section 5.4.2](https://raft.github.io/raft.pdf).

### Safety properties

Raft proves five safety properties. Two of them carry the argument:

- **Election safety.** At most one leader per term. Enforced by the
majority vote rule.
- **Leader completeness.** Once an entry is committed, it appears in
every subsequent leader's log. Enforced by the "up-to-date log" vote restriction.

Together they mean no future leadership change can erase a committed entry. Raft guarantees nothing about entries that were never committed, such as entry 7 if the leader crashes now.

### Stale reads from a partitioned leader

A partitioned leader can still answer a local read from old state. For a linearizable read without appending a read command, the leader first establishes that it has committed an entry in its current term. It confirms that a quorum still recognizes its term and records a committed read index. The server serving the read waits until its state machine has applied through that index.

| Step | Example |
|---|---|
| Establish what is committed | Leader in term `4` has committed through index `12`, with an entry from term `4`. |
| Check authority | A majority confirms the leader’s term after the read begins. |
| Wait for its state machine | The serving replica has applied through `11`. It waits for `12` before reading. |
| Read | The result includes the state at index `12`. |

A supported read lease can replace the per-read quorum check while its timing guarantees hold. The serving replica still needs the applied state. [Raft §8](https://raft.github.io/raft.pdf).

### Changing the replica set

During the joint-consensus transition described in the Raft paper, elections and commits need separate majorities from the old and new configurations. This keeps an old membership and a new one from independently committing changes. A new replica can catch up from a snapshot and the remaining log before serving reads at the required index. [Raft §§6–7](https://raft.github.io/raft.pdf).

## 8. ZAB, Viewstamped Replication, and EPaxos

These protocols solve the same problem as Raft with different choices. You can skip this section on a first read.

| Protocol | How it differs from Raft | Where you meet it |
|---|---|---|
| ZAB (ZooKeeper Atomic Broadcast) | Leader-based with majority quorums, like Raft. It orders entries by a `zxid`, an `(epoch, counter)` pair, and brings followers up to date with a new leader before accepting writes. | ZooKeeper |
| Viewstamped Replication (Liskov and Oki, 1988) | An earlier leader-based protocol that Raft resembles. It calls a leader change a "view change". | Comparisons of consensus protocols |
| EPaxos | No single leader. Any replica accepts a command. Commands on different keys commit in one round trip; conflicting commands take a second round to agree on order. | Geo-replicated systems, mostly research |
| Mencius | Rotates the leader role across replicas so each client can use a nearby one. | Geo-replicated systems, mostly research |
| Flexible Paxos (Howard et al., 2016) | Only Phase 1 quorums and Phase 2 quorums must intersect, not every pair of quorums, so one can shrink if the other grows. | Sizing quorums for leader recovery versus steady-state writes |

## 9. Byzantine consensus

Every protocol above assumes a node either follows the protocol or stops. A node that can send arbitrary or contradictory messages is **Byzantine**. Tolerating `f` such nodes takes `3f + 1` replicas instead of `2f + 1`, with protocols such as PBFT, Tendermint, and HotStuff, and blockchains are their main users. A database or coordination service inside one organization assumes crash failures: its binaries are built and deployed by one team and talk over mutually authenticated connections, so the extra protocol cost buys nothing. The lease walkthrough from section 10 on makes the same assumption.

## 10. Leases, to amortize consensus

Checking with the coordination service's quorum before every write to shard `7` would add a consensus round trip to every write. A lease pays that cost once per grant or renewal instead.

At time 0 the coordination service records that worker A holds shard `7` for ten seconds. This time-bounded grant is a **lease**. A renewal can extend the deadline. Without renewal, the service can grant ownership to another worker after time 10.

![Grant, renewal, and expiry of a lease](assets/consensus-leases-and-fencing/06-lease-timeline.svg)

The service records the grant in replicated state. The holder renews it before expiry. If renewal stops, the service can issue a later grant with a higher generation. A client session can own several leases or records, depending on the service's API.

- An etcd lease can keep an ownership key alive. Session expiry removes the attached key.
- A consensus leader can use a read lease to avoid reconfirming leadership on each read. The serving replica must still be caught up.
- A replicated write still goes through the log's commit protocol. A write to a separate store needs that store's ownership check.

The holder and grantor both need a defensible rule for when a lease ends.

## 11. Clock skew, which breaks a lease

The coordination service places expiry at 10 on its time line. If A interprets the same number against a clock that is two seconds behind, A can still think it holds the lease after the service reaches 10 and grants B ownership.

A lease-only safety check needs limits on timing error. Measure durations with a monotonic clock that behaves as the design expects during suspend. Monotonicity prevents backward steps. A drift bound is separate. Account for that bound so A stops early enough and the service waits long enough before granting ownership to B.

For example, assume both clocks share a time coordinate and each differs from it by at most half a second. A can stop at its local time 9.5, which is no later than reference time 10. The service can grant after its local time 10.5, which is no earlier than reference time 10. The guard band adds a wait before the next grant.

An elapsed-time lease protocol can establish its own timing bounds. If its timing assumptions fail, use the quorum-confirmed read path.

> [!NOTE]
> Spanner's TrueTime exposes an interval of possible current times. Its algorithms use that interval as a bound. [Spanner paper](https://research.google/pubs/spanner-googles-globally-distributed-database/).

Even when A's timing check is right, A can stop executing just after the check.

## 12. A holder pauses past expiry

At time 0, A checks that its lease on shard `7` is valid, then pauses before it sends a write. No renewal arrives. At time 10 the coordination service can grant the shard to B. At time 15, A resumes at the instruction that sends its old write.

![A paused holder resumes after another worker acquires the lease](assets/consensus-leases-and-fencing/07-gc-pause-zombie.svg)

The old write might already have left A before the pause. It can arrive after B takes over even if A checks the clock again. To detect that request, the destination needs the ownership generation carried by the write.

## 13. Fencing tokens

The coordination service assigns a monotonically increasing **fencing token** to each grant for shard `7`. Worker A has `33`. Worker B acquires `34` after A's lease expires. The data store keeps the installed generation in the same durable state it uses to accept writes to the shard.

![The data store installs generation 34 before the new owner begins writing](assets/consensus-leases-and-fencing/08-fencing-token.svg)

If the data store merely remembers the highest token it has received, it can still accept a delayed write with `33` between the grant of `34` and the first request carrying `34`. For example, B receives `34` at time 10 but doesn't write until time 12. A's delayed write carrying `33` arrives at time 11, when `33` is still the highest token the store has seen, so the store accepts it. When the system needs an explicit handoff point, B installs `34` at the destination and waits for that installation to commit before starting work. A delayed `33` can only act before the handoff. After the handoff, every protected mutation checks the installed generation in the same atomic operation that changes the data.

In a SQL-backed shard, the installer checks its grant, then advances the generation conditionally. The shard update then checks equality. These statements illustrate the destination contract. In a design with multiple protected tables, compare against a locked ownership row or use a transaction that enforces the same condition across those writes.

```sql
-- Install only for a grant verified by the destination's ownership protocol.
UPDATE shard_state
   SET generation = :new_generation
 WHERE shard_id = 7 AND generation < :new_generation;

-- Each writer carries its grant and checks it as part of the mutation.
UPDATE shard_state
   SET checkpoint = :next_checkpoint
 WHERE shard_id = 7 AND generation = :my_generation;
```

The install for `34` can commit even if B loses its reply. A repeat reaches the `generation < 34` condition and changes zero rows. B reads authoritative state. If it already holds `34` for B's verified grant, the earlier install succeeded. If it holds a higher generation, B has been superseded. Every protected write still checks equality in the atomic mutation.

Two duplicate requests can both carry valid generation `34`. If repeating the mutation would duplicate a business effect, give that mutation a stable operation ID and record it atomically with the effect. A destination restart or restore must preserve the generation check so an earlier grant cannot become valid again.

### Acquiring, renewing, and releasing a lock

| Operation | Lock-service rule |
|---|---|
| Acquire | Atomically claim a free lock or join its queue. Return the grant ID and generation. A timed-out caller recovers the same acquisition using a stable attempt ID and its session. |
| Renew | Extend only the matching active grant. A delayed renewal for `33` has no effect on `34`. |
| Release | Delete only the matching grant. The operation can be retried after the client loses the reply. |
| Expire | Remove the old grant when its lease or session ends. The successor installs its generation at every destination before beginning work. |
| Wait | Watch the preceding queued request where the service supports ordered locks. Recheck ownership after reconnecting. |

If the affected data already lives in one transactional store, start by enforcing the invariant with a conditional write or constraint in that store. A distributed lock is useful when ownership must survive separate processes and destinations. If an external resource cannot enforce fencing, use a write path that can establish authority at the effect, isolate the old holder before activating the new one, or design a business operation with an explicit recovery policy. An idempotency key covers repetitions of one operation. Stale commands with different identities still need ownership enforcement.

## 14. Epoch fencing in logs

Production log systems, Kafka, Pulsar, BookKeeper, Raft logs, don't usually call this a "fencing token." They call it an **epoch** or
**term**, and they bake it into the log itself.

![Epoch fencing in replicated logs](assets/consensus-leases-and-fencing/09-epoch-fencing.svg)

A Raft follower rejects `AppendEntries` from an older term. Its log-matching checks find a conflicting suffix and replace it with the committed leader’s history. Kafka has separate rules for partition leader epochs. Requests checking an older leader epoch can receive `FENCED_LEADER_EPOCH`. Replicas use epoch history to find where their logs diverged.

Kafka made this explicit in KIP-101: every replica keeps a `leader-epoch-checkpoint` file mapping each epoch to the offset at which it started, so on rejoin a replica can correctly find the divergence point. Before KIP-101, Kafka had subtle data-loss bugs in exactly the scenarios fencing is designed to prevent.

The same idea shows up under different names:

| System | Name | Where it's enforced |
|--------|------|---------------------|
| Raft | `term` | Followers reject `AppendEntries` with stale term |
| Kafka | `leaderEpoch` | Brokers reject appends with stale epoch |
| ZooKeeper | `zxid` (epoch part) | Followers reject proposals from old primary |
| Spanner | Paxos `term` + lease | Replicas reject prepares from old leader |
| HDFS | JournalNode writer epoch | JournalNodes reject writes from an older active NameNode |
| Chubby | Lock generation number in the sequencer | Clients carry it; servers that check sequencers reject stale ones |

In each system a monotonic number records who is currently in charge, and the storage layer rejects a request that carries an older one.

## 15. STONITH and the hardware path

Software fencing assumes you can change the storage layer to validate tokens. Sometimes you can't. The "storage" is, say, a shared SAN, an old-school clustered filesystem, or a piece of network gear with no notion of tokens. The traditional answer in HA systems is STONITH: Shoot The Other Node In The Head.

When the cluster detects that node N1 should no longer be active, it literally power-cycles N1 via an out-of-band channel, IPMI, an intelligent PDU, the hypervisor's force-stop API. By the time the fence operation returns success, N1 *cannot* be writing to storage, because N1 is electrically off. Only then does the cluster allow N2 to take over.

Infrastructure fencing is an option in cluster managers such as Pacemaker. In Kubernetes, the documented non-graceful shutdown procedure uses an explicit out-of-service taint after an operator verifies that the node is shut down. The taint enables force deletion and volume detach for the affected Pods. [Kubernetes node shutdown](https://kubernetes.io/docs/concepts/cluster-administration/node-shutdown/).

STONITH leaves no doubt about the old node's state. It is also expensive: every failover involves real hardware actions, recovery time is dominated by "how long does IPMI take," and a mis-configured fence agent can take out the wrong node. Software fencing (tokens, epochs) is preferred when you control the storage layer. STONITH is the fallback when you do not.

## 16. How real systems do it

Each system below divides the work the same way: a consensus group decides ownership, a lease or session saves the owner from asking on every operation, and some component rejects a stale owner.

| System | Consensus | Lease or session | What rejects a stale owner |
|---|---|---|---|
| Chubby (Google) | Paxos, five replicas in one data center | Client sessions with keep-alives | Services that check the lock's sequencer (lock name plus generation). For services that don't, a lock-delay of up to a minute after a holder fails. |
| ZooKeeper | ZAB | Sessions; ephemeral znodes vanish when the session ends | The protected service, using a grant ID from the lock recipe. ZooKeeper doesn't check your data store for you. |
| etcd (Kubernetes' store) | Raft | Leases attached to keys | An etcd transaction that compares the owner key in the same operation as the mutation, when the data lives in etcd. Otherwise the separate store must check. |
| HDFS NameNode HA | ZooKeeper elects the active NameNode | ZooKeeper session | JournalNodes reject edit-log writes with an older epoch; a hardware fence (`sshfence`, IPMI) as backup |
| Kafka (KRaft) | Raft among controllers, for metadata only | Broker registrations with the controller | Brokers reject requests with an older `leaderEpoch` |
| Spanner | Paxos, one group per shard | Leader lease, typically 10 seconds | The Paxos term; replicas reject an old leader's messages |
| GFS and Bigtable | Chubby | Chunk leases (GFS); Chubby locks (Bigtable) | GFS secondaries accept writes only through the current primary; a Bigtable tablet server that loses its lock stops serving |

Two patterns recur. Consensus runs on small metadata (who owns what), and the high-volume data path follows its decisions: Kafka replicates messages with plain leader-based replication and uses Raft only for the controllers' metadata log. And production systems layer their fences: HDFS relies on epoch checks at the JournalNodes and keeps a hardware fence as a backup.

![Spanner Paxos group + lease + TrueTime](assets/consensus-leases-and-fencing/10-spanner-paxos-truetime.svg)

Spanner adds a bounded clock to the three layers. TrueTime returns an interval `[earliest, latest]` that contains the true time. The leader picks a commit timestamp `s` and doesn't acknowledge the commit until TrueTime's earliest bound has passed `s`. This **commit-wait** guarantees that a transaction which starts after another has committed gets a later timestamp, which gives strict serializability across the whole fleet. A valid leader lease lets a leader skip the quorum check for leadership on a read, but the read still waits until the shard's safe time covers the read timestamp.

## 17. Incidents

Each symptom below is one you will meet on call, with the signal that identifies it and the section holding the fix.

### Two nodes both believe they are the leader

Signal: two nodes report leader status; writes land on both; a divergence appears when the partition heals.

<details><summary>Cause and fix</summary>
A partition left the old leader alive and serving while the majority side elected a new one (section 1). Elections through a majority quorum prevent two leaders from being elected in the same term, so if both are writing, the writes are not fenced. A monotonic token checked at the storage layer is the fix (section 13), because no election protocol can stop a node that still believes an old truth from issuing a request.
</details>

### A process writes successfully after its lease expired

Signal: a write arrives from a holder whose lease has already been reassigned; timestamps show a multi-second gap in that process's own logs.

<details><summary>Cause and fix</summary>
The holder was frozen rather than dead, by a stop-the-world GC pause, a hypervisor live-migration, or an oversubscribed CPU, and woke up believing no time had passed (section 12). Lease expiry alone cannot prevent this, because the frozen process never observed the expiry. Fence at the resource (section 13) and compute lease validity from a monotonic clock so an NTP correction cannot extend a holder's belief.
</details>

### Lease arithmetic goes wrong after a clock correction

Signal: leases expire early or late by exactly the size of a clock step; NTP logs show a jump at the same moment.

<details><summary>Cause and fix</summary>
Lease duration was computed from the wall clock, which is allowed to jump both ways (section 11). Durations always come from a monotonic clock. Wall-clock time is for timestamps a human reads, never for deciding whether a lease is still held.
</details>

### Leaders flap and the cluster makes no progress

Signal: term or epoch numbers climb steadily; every node logs elections; no entry stays committed long.

<details><summary>Cause and fix</summary>
The election timeout is close to real round-trip latency, so a slow heartbeat looks like a dead leader (sections 4 and 7). Raise the timeout well above p99 heartbeat latency, randomize it so candidates do not collide, and enable pre-vote so a partitioned ex-leader cannot bump the term and disrupt a healthy quorum just by returning.
</details>

### The cluster cannot elect anyone and all writes stop

Signal: no leader; every node is a candidate; the surviving node count is at or below half.

<details><summary>Cause and fix</summary>
Quorum is lost, and this is correct behavior rather than a bug: with no majority, agreeing is impossible and proceeding would risk divergence (section 3). Recovery means restoring nodes, not overriding the quorum. Design against it by sizing for `2f+1` with a whole failure domain of slack and spreading replicas across availability zones, so losing one zone never costs the majority.
</details>

### A rejoining node has entries the current leader never had

Signal: a former leader rejoins and its log diverges from the leader's at a known offset.

<details><summary>Cause and fix</summary>
The old leader accepted entries it never got committed to a majority, then lost leadership (section 14). The rejoining node must truncate at the divergence point, which it locates with a leader-epoch to offset mapping rather than by comparing offsets alone; comparing offsets alone cannot distinguish "behind" from "divergent". Kafka's KIP-101 exists because offset comparison was not enough.
</details>

### A partitioned leader is still answering reads

Signal: a client reads a value older than one it already observed, from a node a new leader has since replaced.

<details><summary>Cause and fix</summary>
The replica served local state without confirming authority and freshness. In the quorum-confirmed read path, establish current-term commitment, confirm leadership, and wait for the serving replica to apply through the read index (section 7). An implementation with a valid read lease can use it for the leadership check.
</details>

### A fencing token is accepted out of order

Signal: a lower token is accepted after a higher one, letting a stale holder write; tokens near a power-of-ten boundary are involved.

<details><summary>Cause and fix</summary>
The token was compared as a string, so "9" sorts above "10" (section 13). Compare as an integer, or encode fixed-width if it must be textual. Use 64 bits: a 32-bit counter under high churn can wrap within months, and a wrapped token silently re-authorizes an old holder.
</details>

### A lock is held forever by a process that no longer exists

Signal: a lock never releases; its holder is gone; every new acquirer blocks.

<details><summary>Cause and fix</summary>
The lock had no expiry, so the holder's crash left it held permanently (section 10). A distributed owner needs an explicit recovery policy: a lease, session failure handling, administrative recovery, or another protocol. Database transaction locks can be released automatically on abort or connection cleanup without a per-lock TTL.
</details>

## 18. What this does not solve

- Consensus does not prevent two nodes from believing they are the leader. It elects at most one leader per term. An isolated former leader cannot commit a write through the replicated log. A separate destination needs its own check.
- Consensus does not give you a correct failure detector. FLP rules that out in the asynchronous model, so every real system guesses with timeouts and accepts that a slow node and a dead node are indistinguishable (sections 2 and 4).
- A quorum does not keep a minority available. Quorum intersection is what makes two conflicting decisions impossible, and the same property means the minority side must refuse to act. That is the CAP trade, taken deliberately.
- A lease does not bound how long its holder believes it. The holder's belief ends when the holder next looks at a clock, and a frozen process does not look. Expiry is a statement about the grantor's view, not the holder's.
- A fencing token does not help if the resource ignores it. The invariant lives at the thing being protected, so a storage layer that accepts a write without validating the token leaves the whole chain advisory.
- STONITH does not make software fencing unnecessary. It bounds the window, and it has its own failure mode when the fencing path shares infrastructure with the thing it fences.
- Byzantine fault tolerance is not what any of this gives you. Everything above assumes nodes crash or go silent rather than lie (section 9).

Which way each mechanism fails is a design choice, so make it deliberately:

| Situation | Choice |
|---|---|
| Quorum lost | Stop accepting writes. Never let a minority proceed |
| Lease expired, holder unreachable | Wait out the full lease before granting it again. Do not shorten the wait under pressure |
| A write arrives with no fencing token | Reject it. An unfenced write path is the bug, not the request |
| A write arrives with a lower token than one already seen | Reject it, and alert: a stale holder is live |
| Clock uncertainty exceeds the assumed bound | Use the quorum-confirmed read path and wait for the required applied state. |
| The lock service itself is down | Nothing new acquires. Existing holders keep working until their leases expire |

## 19. In an interview

A single transactional store can enforce many invariants with one conditional write. For example, two checkouts can compete for seat `14C` through the same database row. That service can use a time-limited hold ID without a separate lock service. [Scarce-resource reservation](../10-problems/07-scarce-resource-reservation.md).

For a distributed lock-manager prompt, draw the ownership service and the protected resource separately. Show a clean acquire and a timed-out acquire. Then show the same holder pausing through expiry. Name each comparison that lets the new holder take over and rejects an old release or delayed write.

### Configuration and service discovery

A client takes a linearizable snapshot of its keys at revision `r` and watches from `r+1`. On disconnect it resumes at the revision after the last one it fully applied. Apply each revision atomically or deduplicate its events on replay so a partial local update can safely restart. If etcd has compacted that history, the client takes another snapshot and starts a new watch. During an outage, stale routing metadata may be acceptable within a stated age. Authority to grant ownership requires a current quorum-backed decision. [etcd API guarantees](https://etcd.io/docs/v3.6/learning/api_guarantees/).

### Strict distributed quotas

A quota allocator grants two regions forty units each from a cap of one hundred. The grants reserve 80 units, leaving only 20 to assign. If one region loses its usage report, the allocator cannot safely return its 40 to the available pool. Reissue only verified unused rights after old spends are fenced, or hold the ambiguous portion against the cap until the quota window closes. An abuse limiter may accept a measured approximation. A paid entitlement may require the exact bound. [Distributed rate limiter](../10-problems/01-distributed-rate-limiter.md).

### Choosing the authority

Choose the component that can enforce the protected write.

![Decision flow](assets/consensus-leases-and-fencing/11-decision-flow.svg)

- Is there agreement to be reached? If so, what's underneath: a
consensus protocol (Raft, Paxos, ZAB).
- Is the cost of agreement-per-operation too high? Use a bounded lease where the operation can reuse the grant safely.
- If the work reaches a separate store, include the destination’s generation check.

Check each operation path separately. Consensus replication protects committed log entries; lease-based reads require timing and freshness checks; writes to external resources need destination-side protection against stale owners.


| Question | A good answer | What a staff answer adds |
|---|---|---|
| How do you implement a distributed lock? | A consensus-backed lock service with a TTL | That acquisition returns a monotonic token, every protected operation carries it, and the resource rejects stale ones. Without that last step the lock is advisory |
| What stops two writers? | Majority election | That election stops two from being elected, not two from believing. Fencing at storage is what stops the second write |
| Lease versus lock? | A lease is a lock with a TTL | That leases expire by time, while transaction or session locks can recover through lifecycle cleanup; the correct choice depends on the failure model |
| Why not one coordinator and no consensus? | It is a single point of failure | That making it highly available requires replicas, and agreeing which replica is active is itself consensus. There is no way around it |
| How does Spanner serve reads without locks? | The leader knows it is the leader | That lease validity, safe time, and transaction visibility must all hold before the read can return |
| Is Redlock safe? | Opinions differ | That without a fencing token no lock protocol can stop a paused holder, so the question is answered at the resource rather than in the lock service |
| What if a token wraps? | Use a big integer | That 32 bits can wrap in months under churn and that a wrapped token silently re-authorizes an old holder, which is why the counter is 64 bits |

Mistakes that cost points: treating election as sufficient to prevent two writers; using the wall clock for lease durations; omitting a lock-owner recovery policy; claiming a failure detector can be made accurate; and describing fencing without saying which component validates the token.

The problems that use this note: the [distributed rate limiter](../10-problems/01-distributed-rate-limiter.md) and the [workflow engine](../10-problems/11-workflow-engine-as-a-service.md), plus every storage design with a single-writer assumption.

### Apply the mechanism

A scheduler pauses after checking its lease, then wakes after another owner starts. Draw the stale write and name the destination that rejects it. Compare a write through a Raft log with a write to an external object store. Explain your choice aloud with a drawing in 90 seconds. Include the invariant, source of truth, and failure behavior.

<details><summary>Worked answer</summary>A stale Raft leader cannot commit new work using its old term. A paused scheduler is an ordinary client and can still submit stale work to the current leader. The replicated state machine compares the scheduler's generation with the installed generation in the same command that would apply the effect. A separate object store must enforce the equivalent condition. For example, put generation and checkpoint in the same object body. Use an object version guaranteed to change when the generation is installed. Read that version with the generation, verify ownership, then require that version in the conditional mutation. If another writer installs a different generation first, the old version fails the precondition. Reading an ownership entry in one object cannot make an unchecked write to a different object safe.</details>

## 20. Quick Reference

| Topic | Remember |
|---|---|
| Consensus | Majority agreement on a value or a log; `2f+1` nodes tolerate `f` failures. |
| Lease | Ownership granted until time T, so the owner doesn't ask the quorum on every operation. |
| Fencing | A monotonic token the destination checks in the same operation as the write. |
| Two Generals, FLP | No certainty over a lossy channel; no guaranteed deterministic consensus with one crash in an asynchronous system. Timeouts drive progress, never safety. |
| Quorum | Any two majorities overlap, so the minority side must refuse to act. |
| Linearizable | Each operation appears to happen at one instant between its start and end; a read after a completed write sees it. |
| Paxos | `prepare(n)` → promise with the highest accepted value → `accept(n, v)` → accepted by a majority means decided. |
| Multi-Paxos | A stable leader skips phase 1: one round trip per entry. |
| Raft | Terms, randomized election timeouts, votes only for an up-to-date log, commit a current-term entry on a majority. |
| Linearizable read in Raft | Confirm leadership with a quorum, record the read index, wait to apply through it, or use a read lease. |
| Pre-vote | Stops a returning node from forcing a healthy leader to step down. |
| Lease clocks | Measure with a monotonic clock; the holder stops early and the grantor waits late, by the drift bound. |
| Paused holder | Lease expiry can't stop a frozen process; only the destination's token check can. |
| Token rules | Install the new generation before the new owner writes; compare as a 64-bit integer. |
| Log epochs | Raft term, Kafka leader epoch: storage rejects older epochs; a rejoining replica truncates at the divergence point. |
| Fail directions | Quorum lost → stop writing · no token → reject · lower token → reject and alert |

## 21. Related Notes

![The boundary each consistency note covers](assets/consistency-series/series-map.svg)

- [Replication](../05-scaling-data/01-replication.md): leader election and failover, the layer consensus sits under.
- [Distributed Transactions](03-distributed-transactions.md): how replication lets a replacement coordinator recover a decision while the required quorums remain available.
- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md) and [Concurrency Control](02-concurrency-control.md): single-node isolation, which the lease and token machinery here does not provide.
- [Idempotency Tokens](04-idempotency-tokens.md): the request-level cousin of a fencing token.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): per-shard leaders, which is where most leases in a real system live.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the rebuild lock, and why a lease alone does not stop a slow holder.

Papers and reports, in the order they are useful:

- Lamport, *The Part-Time Parliament* (1998) and *Paxos Made Simple* (2001).
- Ongaro & Ousterhout, *In Search of an Understandable Consensus Algorithm* (Raft, 2014).
- Chandra, Griesemer & Redstone, *Paxos Made Live* (2007): what the papers leave out and production forces you to solve.
- Burrows, *The Chubby Lock Service* (OSDI 2006).
- Junqueira, Reed & Serafini, *ZAB: High-performance broadcast for primary-backup systems* (2011).
- Corbett et al., *Spanner* (OSDI 2012): leases plus a bounded clock, and what that buys on the read path.
- Kleppmann, *How to do distributed locking* (2016): the Redlock critique and the fencing-token argument.
- Howard et al., *Flexible Paxos* (2016): quorum intersection is the requirement, not majorities as such.
- Kafka KIP-101 (leader epoch per replica) and KIP-595 (KRaft).
- Jepsen reports on etcd, Consul, ZooKeeper, Aurora and CockroachDB.
