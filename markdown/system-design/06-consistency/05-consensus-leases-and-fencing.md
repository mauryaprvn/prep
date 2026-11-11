# Consensus, Leases, and Fencing

A partition can leave an old leader alive while other nodes elect a replacement. You need to distinguish choosing a leader from preventing stale operations at the resource it controls.

Consensus orders decisions across replicas. A lease can let a holder act for a bounded interval under clock assumptions. Fencing lets a protected resource reject requests from an older ownership generation. Use the mechanisms required by your access path: writes committed through a consensus log already use quorum and term checks; an external storage service may need a separate fencing token.

[Isolation and MVCC](01-transaction-isolation-and-mvcc.md) covers concurrent transactions inside a database. Here the question is which process may act after a failure.

## 1. The split brain that motivates everything

Imagine a three-node cluster. One leader, two followers. The leader sits in rack A. A top-of-rack switch wobbles. For thirty seconds, rack A is unreachable from rack B, but the leader is alive, its CPU is running, its memory is intact, it is happily serving local clients that share its rack.

The followers in rack B do not hear the heartbeat. Their election timer fires. They elect one of themselves leader. They begin accepting writes from any client that can reach rack B.

Now there are two leaders. Both alive. Both ACKing. Both confident.

![Split-brain: two leaders, both alive, both accepting writes](assets/consensus-leases-and-fencing/01-split-brain.svg)

When the switch heals, the cluster has to merge two histories. Some client somewhere was told "200 OK" for a write that will silently disappear, because there is no merge function that satisfies both realities at once.

> [!IMPORTANT]
> Timeouts alone cannot prevent split brain, because a slow node and a dead node look identical from the outside. Every mechanism in this note exists because that is true.

The fix is never "make the timeout bigger." A bigger timeout makes false positives less common, not impossible. The fix is to build mechanisms where two leaders existing simultaneously cannot both succeed at modifying state, even if both believe they are leader. For a replicated log, quorum and term checks prevent an isolated old leader from committing new entries. For external resources, enforce the ownership generation at the destination. Leases are an optional optimization with additional timing assumptions.

## 2. The impossibility results: Two Generals and FLP

Two armies camped on opposite hills must coordinate an attack on a city in the valley between them. They can only communicate by messenger, and messengers can be captured. Can they ever be certain they will attack at the same time?

The answer is no. Every confirmation message needs its own confirmation. Each side always has one more "did you get my last message?" that has not been answered. The Two Generals problem proves: over an unreliable channel, no finite number of messages can give two parties common knowledge of a fact.

That is bad enough. The Fischer-Lynch-Paterson (FLP) result is worse. It says: in a fully asynchronous system, where messages can be arbitrarily delayed and you cannot tell a slow node from a dead one no deterministic protocol can guarantee both safety and liveness in the presence of even one faulty node. You can have one or the other, but not both, in finite time.

This sounds like a death sentence for distributed systems. It is not, for two reasons:

1. We do not need to guarantee termination in every possible
scheduling. We only need to terminate *most of the time, in practice*. Real networks are asynchronous but not adversarial. We give up the worst-case guarantee and keep the common-case one.

2. We can lean on partial synchrony. Assume the network is
eventually well-behaved: there exists some unknown global stabilization time after which messages are delivered within some unknown but bounded delay. Under this model, consensus *is* solvable. Almost every real protocol, Paxos, Raft, ZAB, is correct under partial synchrony.

> [!IMPORTANT]
> Paxos guarantees safety unconditionally: no two nodes ever decide different values. It guarantees liveness only while the network is behaving, a leader is stable and a majority is alive. The protocol never violates safety and it can fail to make progress, and that asymmetry is deliberate.

## 3. Agreement by quorum intersection

Before we name any algorithm, internalize the single trick that makes all of them work.

Suppose you have N replicas. You want to write a value and later read it back, even if some replicas have failed, restarted, or missed the write entirely. You also want to be sure that two different writers, each thinking they succeeded, did not race past each other.

The move: require every write to touch a majority, and every read to touch a majority. Any two majorities of the same set must overlap by at least one node. That overlapping node has seen both operations and can tell the truth.

![Quorum intersection](assets/consensus-leases-and-fencing/02-quorum-intersection.svg)

Concretely, with N=5 and write quorum W=3, read quorum R=3: W + R = 6 > N = 5, so any read and any write share at least one replica. A consensus protocol is, at its heart, a careful protocol *around* this intersection, making sure the overlapping replica's testimony is trusted, and making sure two writers cannot both think they reached quorum with conflicting values.

The quorum move is necessary but not sufficient. Dynamo-style leaderless systems also use quorums, and they can still drop writes (see [Replication](../05-scaling-data/01-replication.md), section 8). Consensus is the *full* solution: quorum plus a protocol that enforces a total order on what the quorum agrees to.

## 4. Failure detectors and partial synchrony

Every consensus protocol secretly depends on a black box called a
*failure detector*, something that says "node X is alive" or "node X
is suspected dead." The detector is wrong sometimes. That is allowed. The protocol just has to remain *safe* when the detector lies, and only needs *liveness* when the detector is right.

Failure detectors are categorized by two properties:

- **Completeness:** every actually-dead node is eventually suspected.
- **Accuracy:** no live node is ever (or is eventually never) suspected.

In a fully asynchronous network you cannot build a detector that is both complete and accurate. With eventual timing bounds, timeout-based suspicion can eventually stabilize. The eventual-leader detector Ω eventually makes all correct processes trust the same correct process; under a correct-majority assumption, it is the weakest failure detector sufficient for consensus. Eventual strong accuracy only requires that some correct process eventually stops being suspected, not that every live process does. See [Cornell's failure-detector papers](https://www.cs.cornell.edu/info/people/sam/FDpapers.html).

The detector shows up in your configuration as three knobs:

| Knob | What it controls | Failure mode if misset |
|------|------------------|------------------------|
| Heartbeat interval | How often "I'm alive" is sent | Too low: chatty. Too high: slow detection. |
| Election timeout | How long before suspecting | Too low: false elections under GC. Too high: long unavailability. |
| Lease length | How long ownership is granted | Too low: constant renewal traffic. Too high: long fence-off window after crash. |

Leader flapping can reflect timeout configuration, network instability, resource starvation, or implementation bugs. Check heartbeat delay and resource pressure before changing timeouts.

## 5. Single-decree Paxos

Paxos is the original safe consensus protocol. It is famously hard to read in Lamport's papers because it is presented as a puzzle. Building it back up from the goal is easier.

**Goal.** A set of acceptors must decide on exactly one value, even
though proposers may crash, acceptors may crash, and messages may be lost or reordered. Once a value is decided, that decision must be permanent.

The trick is to do it in two phases, each with a *ballot number* that imposes order:

1. Phase 1 (prepare / promise). A proposer picks a ballot number `n`
higher than any it has used before, and asks acceptors to *promise* not to accept anything with a ballot less than `n`. Each acceptor that has not already promised something higher returns OK along with the highest-numbered value it has previously accepted (if any).

2. Phase 2 (accept / accepted). Once a majority has promised, the
proposer picks a value. Critically: if any acceptor reported a previously-accepted value, the proposer must propose that value (the one with the highest ballot among reports). Otherwise it may propose its own. It sends `accept(n, v)` to acceptors, and each accepts if it has not promised a higher ballot.

When a majority accepts `(n, v)`, the value `v` is decided.

![Single-decree Paxos: two round-trips, one decision](assets/consensus-leases-and-fencing/03-paxos-message-flow.svg)

Walk through why it works:

- No two values decided. Any new ballot's proposer must talk to a
majority, which intersects every prior majority. So it will see any prior accepted value and is forced to re-propose it.
- **Crash safety.** Acceptors persist (a) the highest ballot they
promised and (b) the highest ballot they accepted along with its value. After a crash and restart, they can pick up where they were. No promise is forgotten.
- **Asynchrony tolerance.** Phase 1 may be repeated with ever-higher
ballots. Old proposers' messages are ignored by acceptors that have promised higher.

The cost: two network round-trips per decision in the basic protocol. That is fine for a one-off agreement (electing a leader, choosing a master config), but it is too expensive for a database log that decides millions of values per second.

> [!NOTE]
> The proposer picks the ballot number rather than the acceptors, because the ballot also resolves races between proposers: the higher ballot wins. Ballots are usually `(round_number, proposer_id)` ordered lexicographically, which makes them unique and monotonic without coordination.

## 6. Multi-Paxos and the leader steady state

To use Paxos for a *log* (a sequence of decisions, call them slots 1, 2, 3, …), you run a separate Paxos instance per slot. That is correct but pays the two-round-trip cost forever.

Multi-Paxos's insight: if the same proposer keeps winning, skip Phase 1. A leader obtains promises covering the relevant log slots, recovers previously accepted values for those slots, and then uses that ballot for new slots until challenged. A promise for one isolated slot does not automatically cover later slots. So the steady state collapses to
*one* round-trip per decision: just Phase 2.

To make this work in practice, you elect a *distinguished proposer* called the leader. The leader handles all client writes, batches them into log entries, and runs Phase 2 on each. If the leader crashes, a new election (Phase 1 with a higher ballot) chooses a successor.

This pattern, leader does the easy thing, election does the hard thing: is the shape of every modern consensus protocol. Raft, ZAB, Viewstamped Replication: all use it. The protocols differ mostly in how they elect a leader, how they handle log gaps, and how clearly they explain themselves.

## 7. Raft

Raft is Paxos made teachable. The mechanics are the same; the exposition is engineered. If you can sketch Raft on a whiteboard, you can answer almost any consensus question in an interview.

Raft splits the problem into three pieces, deliberately:

1. **Leader election**: who is in charge?
2. **Log replication**: how do entries get to followers and become
   *committed*?
3. **Safety**: what guarantees that committed entries are never lost?

### Roles and terms

Every node is in one of three states: Follower, Candidate, or
**Leader**. Time is divided into terms, each with at most one
leader. Every message carries the term; higher-term messages win, stale-term messages are ignored.

![Raft node state machine](assets/consensus-leases-and-fencing/04-raft-states.svg)

A follower resets its election timer every time it hears from the current leader. If the timer fires, it bumps the term, becomes a candidate, and asks peers for votes. A node grants its vote if (a) it hasn't already voted in this term, and (b) the candidate's log is at least as up-to-date as its own. If the candidate gets votes from a majority, it becomes leader.

That last condition, "log is at least as up-to-date", is the safety trick. It prevents a node that lagged badly from winning an election and then truncating committed entries off other replicas' logs.

### Log replication and commit index

The leader appends client commands to its log, then ships them to followers via `AppendEntries`. When an entry from the leader's current term is persisted on a majority of all servers, the leader can advance its **commitIndex** to that entry. This also commits preceding entries. Followers learn the new commitIndex
through subsequent heartbeats and apply entries to their state machines in order.

![Raft log replication and commit index](assets/consensus-leases-and-fencing/05-raft-log-replication.svg)

The diagram shows the moment that matters in every Raft explanation: entry 7 (`y=8`) lives only on the leader. It is not committed. A client request that wrote `y=8` has not yet been ACKed. If the leader crashes right now, a new leader might or might not have entry 7, depending on which followers it talked to during the election, and that is fine, because the client was never told the write succeeded.

Assume entries 1–5 were committed in earlier terms before the pictured term-3 election. Their presence in the current leader follows from leader completeness; counting their current copies alone does not establish commitment.

Entry 6 is present on only two of four servers, below the quorum of three. Entry 7 belongs to the current term but has only one copy. If entry 7 reaches three servers, the leader can commit through index 7, including entry 6. The precise rule is to count replicas of a current-term entry; older-term entries are committed indirectly through that prefix. See [Raft section 5.4.2](https://raft.github.io/raft.pdf).

### Safety properties

Raft guarantees five properties, but two are the ones to remember:

- **Election safety.** At most one leader per term. Enforced by the
majority vote rule.
- **Leader completeness.** Once an entry is committed, it appears in
every subsequent leader's log. Enforced by the "up-to-date log" vote restriction.

Together these mean: committed means committed. No future leadership change can erase a committed entry. That is the entire contract Raft sells you.

### Stale reads from a partitioned leader

Raft does not solve "is the client talking to the real leader?" A node that *was* leader but has been partitioned away will happily accept read requests and answer with possibly-stale data. To make linearizable reads safe, you need either (a) a read-index protocol that checks quorum on every read, or (b) a *leader lease*. Which brings us to the next layer.

## 8. ZAB, Viewstamped Replication, and EPaxos

You will be asked about these because interviewers sometimes love exotic answers. Know them well enough to map them onto Raft, then move on.

ZAB (ZooKeeper Atomic Broadcast). What ZooKeeper uses internally. Same shape as Multi-Paxos and Raft: leader-based, majority-quorum, log of decisions. The differences are in election style (uses a `zxid`: a 64-bit pair of `(epoch, counter)`) and in how it recovers a new primary by synchronizing logs before accepting writes. The Apache docs call it "primary-backup atomic broadcast." For interview purposes: ZAB ≈ Raft with different vocabulary, used by ZooKeeper.

**Viewstamped Replication (VR).** Predates Paxos's popularity (Liskov
& Oki, 1988; modernized as VR Revisited). Also leader-based, also majority. The original ancestor of Raft. The "view change" protocol is VR's term for leader election. Largely a footnote unless your interviewer is a Liskov student.

EPaxos and Mencius (leaderless). EPaxos lets *any* replica accept client commands directly without going through a single leader. When two commands don't conflict (different keys), they can both commit in one round-trip. When they conflict, EPaxos runs a second round to agree on order. Mencius rotates leadership across replicas so each client talks to the nearest one. These are wonderful in geo-replicated read-mostly workloads. They are also rare in production because the operational complexity is high and the wins evaporate when conflict rates are above a few percent. Mention them if asked about geo-replicated low-latency writes.

**Flexible Paxos.** A 2016 result by Howard et al.: you don't need
*every* quorum to be a majority. You just need *Phase 1 quorums and
Phase 2 quorums to intersect*. So you can shrink one at the cost of the other. This separates the quorum requirements for leader recovery and steady-state acceptance. Fast Paxos and Vertical Paxos are earlier, distinct protocols; do not describe them as consequences of the 2016 result.

## 9. Byzantine consensus

Every protocol above assumes nodes either follow the protocol or stop (crash-stop or crash-recovery). They do not assume nodes *lie*.

If you need to tolerate up to *f* nodes that can send arbitrary, contradictory, malicious messages, that's the **Byzantine** model. Cryptocurrencies and high-assurance financial systems live here. Classical results: BFT consensus requires *3f + 1* nodes to tolerate
*f* Byzantine failures, vs. *2f + 1* for crash-only. Algorithms: PBFT
(Castro & Liskov, 1999), Tendermint, HotStuff (the basis of Diem / Libra), and Nakamoto consensus (Bitcoin's proof-of-work, which is probabilistic and not a classical consensus protocol).

In a standard FAANG interview about a database or a coordination service, you can almost always state that you assume crash-stop failures, not Byzantine, and move on. If pushed: "we are inside one trust domain, code-signed binaries, mutually-authenticated TLS, the Byzantine model adds protocol cost we don't need."

## 10. Leases, to amortize consensus

We now have a truth machine. It is correct. It is also, for everyday operations, way too slow. Every database read, every metadata lookup, every "who currently owns shard 7?" would need a Raft round-trip.

The lease move: agree once, via consensus, that node N1 owns resource R until time T. Until T, no one else is allowed to be the owner. Within that window, N1 can serve operations without consulting the consensus group, because the group has already agreed that no competing owner can exist.

A lease is a *time-bounded promise of exclusivity*.

![Lease timeline](assets/consensus-leases-and-fencing/06-lease-timeline.svg)

The mechanics:

- **Grant.** A lock service (itself running consensus internally 
Chubby, ZooKeeper, etcd) records "N1 holds R until T = wall_now + L." That record is replicated through consensus, so it survives lock service failures.
- **Renew.** N1 sends a renewal request well before T expires. If the
lock service grants, T is pushed out. Renewals are also consensus decisions, but they are cheap and batched.
- **Expire.** If N1 stops renewing: because it crashed, was
partitioned, or is paused. The lease eventually expires. The lock service refuses to grant a new lease until then. After expiry, anyone may attempt to acquire.
- **Term / epoch.** Every grant carries a monotonically increasing
number (the *epoch* or *fencing token*). This is what fencing will use later.

Leases are how you get fast, linearizable reads from a Raft leader. Spanner's leader lease lets the leader answer reads locally as long as its lease hasn't expired, without re-checking the Paxos group on every read. etcd does the same thing under the name "leader lease."

Leases are also how you get distributed mutual exclusion. Chubby sells locks. ZooKeeper sells ephemeral nodes (which are leases in drag. They vanish when the session times out). Redlock tries to sell locks too, but does so without a real consensus backbone, which is why it has been the subject of long, awkward technical blog posts.

> [!IMPORTANT]
> A lease is consensus amortized. The agreement runs once per grant and renewal instead of once per operation, and that amortization is what pays for the speed of every production system with single-leader writes.

## 11. Clock skew, which breaks a lease

A lease has the form "N1 owns R until time T." For that to be safe, two things must be true:

1. N1 must know when T has passed, so it stops behaving as owner.
2. The lock service must know when T has passed, so it can grant
a new lease without overlap.

Both depend on reading a clock. Real clocks drift, jump (NTP step adjustments), and skew between machines. If N1's clock is 30 seconds ahead of the lock service's, N1 might stop acting as owner 30 seconds
*before* the lock service is willing to hand out a new lease, wasted
unavailability. That's annoying but safe. The reverse is the dangerous case: N1's clock is 30 seconds *behind*, so N1 keeps acting as owner 30 seconds *after* the lock service has given the lease to someone else. Now two nodes both believe they own R. Split-brain, again.

The defense, in order of strength:

1. Use monotonic clocks for measuring durations. Wall-clock time
can jump backward. Monotonic clocks cannot.
2. **Conservative expiry.** The lock service treats the lease as
expired *later* than the nominal time (waits for the maximum plausible clock skew before re-granting). The lease holder treats the lease as expired *earlier* than the nominal time. This creates a guard band where neither side acts as owner, safe.
3. Use a bounded-skew clock service. Spanner's TrueTime gives the
leader a tight bound on uncertainty (typically 1–7 ms) using GPS and atomic clocks. A leader holds onto a lease and knows, with confidence, that the lock service cannot have re-granted because no plausible clock skew can move that fast.
4. Don't trust the clock at all, fence instead. See section 13.

Most systems use (1) and (2) and call it a day, then add (4) at the storage layer to catch the cases where (1) and (2) failed silently.

## 12. The GC-pause zombie

This is the most famous failure mode in distributed systems. Every staff candidate should be able to tell this story without notes.

A JVM-based service holds a lease. Its lease is, say, 10 seconds long, renewed every 3 seconds. The JVM is humming along.

Then a stop-the-world GC kicks in. The whole process is frozen for 15 seconds. The OS scheduler does not run the process. The OS clock advances normally. The lease's *real-world* expiry time passes. The lock service stops getting renewals, declares the lease expired, and hands it to a different node, N2.

The original holder, N1, wakes up. From its perspective, *no time has passed* between its last action and this one. It does not know it was frozen. It still has, in memory, the "I am the lease holder" flag. It happily writes to storage.

![The GC-pause zombie](assets/consensus-leases-and-fencing/07-gc-pause-zombie.svg)

What broke?

- The consensus group did its job: there is exactly one current
leaseholder, N2.
- The lease itself did its job: it expired on time.
- The clock did its job: it advanced honestly.
- The application did not check. Between the moment N1 had its
lease validated and the moment it actually wrote to storage, an unbounded amount of time may have passed. The "I am the leader" bit in N1's memory is stale, and there is no purely client-side defense against this.

This isn't specific to Java GC. Anything that pauses the process counts: long syscalls, page faults under memory pressure, hypervisor live-migration (yes, your VM can be paused mid-instruction for seconds while it is moved), kernel debugger attached, CPU steal under noisy-neighbor conditions, even a long log-flush on a slow disk.

You cannot fix this in the client. You must fix it in storage.

## 13. Fencing tokens

The fencing token is the smallest, sharpest idea in this whole space.

When the lock service grants a lease, it also issues a monotonically increasing number called a **fencing token**. Every operation the leaseholder performs against storage must carry that token. Storage remembers the highest token it has ever seen for that resource and rejects any operation whose token is lower.

![Fencing tokens](assets/consensus-leases-and-fencing/08-fencing-token.svg)

Walk through the GC-pause story again with fencing tokens:

- N1 was granted lease + token 33.
- N1 froze.
- The lease expired. N2 was granted lease + token 34.
- N2 performed a write to storage carrying token 34. Storage advanced
`highestToken` to 34.
- N1 woke up and tried to write with token 33. Storage rejected
because 33 < 34.

The zombie is dead. Not because N1 noticed. It didn't and it never will. The zombie is dead because the invariant lives in storage, where N1 cannot lie its way past it.

Three properties make fencing tokens work:

1. **Monotonic.** Each new lease grant strictly increases the token.
The lock service produces them; because the lock service runs consensus internally, the tokens are totally ordered.
2. **Required.** Every storage operation must include a token.
Operations without tokens are not allowed. (This is the part systems most often get wrong.)
3. Compared at the destination. The check happens at the storage
service, not at the client. The client could be a year out of date; storage will tell it so.

> [!IMPORTANT]
> A lease tells you who should be the writer. A fencing token tells storage who is allowed to be the writer. The first is advice and the second is enforcement.

## 14. Epoch fencing in logs

Production log systems, Kafka, Pulsar, BookKeeper, Raft logs, don't usually call this a "fencing token." They call it an **epoch** or
**term**, and they bake it into the log itself.

![Epoch fencing in replicated logs](assets/consensus-leases-and-fencing/09-epoch-fencing.svg)

The mechanics are identical. Every leadership change bumps the epoch. Every append carries the epoch. The log's storage layer (the brokers in Kafka, the followers in Raft) rejects any append whose epoch is less than the current one. When an old leader rejoins and tries to push entries from its stale epoch, it gets a `FENCED_LEADER_EPOCH` error and is forced to truncate its local log at the divergence point before catching up.

KIP-101 in Kafka was the moment this became explicit: every replica keeps a `leader-epoch-checkpoint` file mapping each epoch to the offset at which it started, so on rejoin a replica can correctly find the divergence point. Before KIP-101, Kafka had subtle data-loss bugs in exactly the scenarios fencing is designed to prevent.

The same idea shows up under different names:

| System | Name | Where it's enforced |
|--------|------|---------------------|
| Raft | `term` | Followers reject `AppendEntries` with stale term |
| Kafka | `leaderEpoch` | Brokers reject appends with stale epoch |
| ZooKeeper | `zxid` (epoch part) | Followers reject proposals from old primary |
| Spanner | Paxos `term` + lease | Replicas reject prepares from old leader |
| HDFS | `txid` and ZK fencing | Standby NameNode refuses to apply edits from old active |
| Chubby | `instance number` | Clients carry it; servers reject mismatches |

The pattern, every time: a monotonic number is the source of truth for "who is currently in charge," and the storage layer rejects anyone who shows up with a stale one.

## 15. STONITH and the hardware path

Software fencing assumes you can change the storage layer to validate tokens. Sometimes you can't. The "storage" is, say, a shared SAN, an old-school clustered filesystem, or a piece of network gear with no notion of tokens. The traditional answer in HA systems is STONITH: Shoot The Other Node In The Head.

When the cluster detects that node N1 should no longer be active, it literally power-cycles N1 via an out-of-band channel, IPMI, an intelligent PDU, the hypervisor's force-stop API. By the time the fence operation returns success, N1 *cannot* be writing to storage, because N1 is electrically off. Only then does the cluster allow N2 to take over.

Linux HA (Pacemaker, Corosync), Oracle RAC, and VMware's HA features all have a STONITH layer. Kubernetes calls the same idea **node fencing**; the `Node` is marked unreachable and pods with persistent volumes won't be rescheduled until either the node is back and healthy or it has been confirmed dead (often via a cluster-API call that powers it off).

STONITH is brutal but unambiguous. It is also expensive, every failover involves real hardware actions, recovery time is dominated by "how long does IPMI take," and a mis-configured fence agent can take out the wrong node. Software fencing (tokens, epochs) is preferred when you control the storage layer. STONITH is the fallback when you do not.

## 16. How real systems do it

### Chubby (Google's lock service)

Chubby is *the* lease-based lock service. Five replicas in a single data center, Paxos for replication, exposes a hierarchical file-system API. Clients open a session, optionally acquire locks on files, and hold them until session expiry. Sessions are themselves leases "this client is alive until time T," with periodic keep-alives.

Chubby's key insight, in the *Paxos Made Live* paper: most users want a coordination service, not a Paxos library. Building Paxos into every application is a tax nobody pays. Building one robust lock service that everyone calls is a tax everyone pays once. Chubby's heaviest customer is the GFS master election, exactly one GFS master holds the Chubby lock.

Chubby supports fencing via *sequencers*: when a client acquires a lock, it gets an opaque sequencer it can present to other services. Those services validate the sequencer with Chubby before acting on client requests. Crucially, Chubby acknowledges in the paper that not all backends honor sequencers, and that this is a real source of bugs.

### ZooKeeper

ZooKeeper is Chubby's open-source cousin. Same idea, different vocabulary. Replicated via ZAB. Exposes znodes (file-system-shaped data). Sessions are leases. *Ephemeral* znodes disappear when the session ends, which is the canonical primitive for leader election: candidates each try to create the same ephemeral node; only one succeeds; the winner is leader; when the winner dies, the node disappears, and the next candidate wins.

ZooKeeper provides a `cversion` on every znode (modification count), which works as a fencing token if the consumer checks it. HDFS, HBase, Kafka (in the pre-KRaft era), Storm, Solr, half the Apache stack runs on ZooKeeper.

### etcd

etcd is the modern equivalent: Raft-based, gRPC API, key-value model instead of file-system model. Used by Kubernetes for all cluster state.

etcd exposes leases as first-class objects. You create a lease with a TTL, attach keys to the lease, and when the lease expires those keys are deleted. Combined with `compare-and-swap` on a `revision` number, this gives you a complete fencing primitive: every write carries the revision it expects, and the server rejects mismatches.

The Kubernetes API server uses etcd's revision as the *resource version* on every object. When a controller writes back, it does an optimistic concurrency check on resource version. That is, structurally, fencing: an old controller with a stale resource version cannot overwrite a newer one.

### HDFS NameNode HA

HDFS originally had a single NameNode, single point of failure. HA mode runs two NameNodes (active + standby) plus a quorum of JournalNodes (typically three). The active writes edit-log entries to a majority of JournalNodes via a Paxos-style write. The standby replays the journal.

Failover is coordinated via ZooKeeper (the `ZKFailoverController`). The standby acquires a ZK ephemeral lock and is promoted to active. But, and this is the production lesson, ZK ephemeral expiration is not instant, and the old active might still be alive and writing.

HDFS solves this with two fences:

1. **JournalNode quorum fencing.** Each edit-log write carries an
   *epoch number*. The new active bumps the epoch when it takes over.
JournalNodes reject any write with a stale epoch. The old active's writes fail immediately and it kills itself.
2. STONITH as a backstop. Operators are encouraged to configure a
hardware fence (`sshfence` or IPMI) so that even if epoch fencing somehow fails, the old active's machine is killed.

The combination, software epoch fencing as the primary, STONITH as backup, is the production-grade pattern.

### Kafka KRaft

Modern Kafka (since 3.x) replaces its ZooKeeper dependency with KRaft a Raft-based controller quorum embedded in Kafka brokers. The controller manages partition leadership, broker membership, and topic metadata. Within each topic-partition, the partition leader is chosen by the controller; producers write to the leader; the leader replicates to in-sync replicas.

Two layers of consensus here:

- The controller quorum runs Raft, replicating the metadata log
across (typically) three to five controller nodes.
- Each partition has its own leader, but partition replication is
  *not* full Raft, it's leader-based replication with the controller
acting as the source of truth for who the leader is. The `leaderEpoch` is the fencing token.

This split matters. Raft is run on the *control plane* (metadata), which is low-volume and demands strong consistency. The *data plane* (actual messages) uses a simpler protocol that leans on the control plane's decisions. This is a common production pattern: run real consensus on small, important metadata; lean on it for the rest.

### Spanner

The unicorn of the case studies. Spanner shards data across many
**Paxos groups**, one per shard. Each group has a leader chosen via
Paxos, which holds a leader lease (typically 10 seconds). A valid leader lease can avoid a leadership quorum check, but a timestamped read must also satisfy safe-time and transaction-visibility conditions. Lease validity alone does not make every timestamp immediately readable.

Spanner's third layer is TrueTime. TrueTime exposes `TT.now() → [earliest, latest]`, a tight bound on uncertainty. The leader picks a commit timestamp `s` for each transaction and waits out the uncertainty. It doesn't return ACK to the client until `TT.after(s)` is true, meaning every clock in the fleet now reads later than `s`. This is the *commit-wait* protocol.

![Spanner Paxos group + lease + TrueTime](assets/consensus-leases-and-fencing/10-spanner-paxos-truetime.svg)

The combination delivers external consistency: if transaction T1 commits before T2 starts (in wall-clock terms anywhere in the fleet), T1's timestamp is less than T2's. This is strict serializability: serializable transactions whose order respects real-time completion before invocation.

Spanner is a perfect example of the layering: **Paxos** for log replication, leader lease for read amortization, TrueTime for clock-skew bounding, and *implicit* fencing through Paxos's term plus the lease's expiry. There is no separate "fencing token" because the Paxos term already serves that role.

### Bigtable / GFS (older but still instructive)

In GFS, the master leases out a chunk to a chunkserver designated as the *primary*. The primary serializes writes to that chunk during the lease. If the primary dies, the master grants a new lease only after the old one has expired. The lease + the master's coordination ensure that at most one primary writes to a chunk at a time. Fencing is implicit: the master tells secondary chunkservers who the primary is, and they refuse writes that don't come through it.

Bigtable uses Chubby to ensure exactly one tablet server owns each tablet at a time. Tablet servers acquire exclusive Chubby locks on their server files; if the lock is lost (Chubby session expired), the tablet server stops serving and exits.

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
The election timeout is close to real round-trip latency, so a slow heartbeat looks like a dead leader (section 7). Raise the timeout well above p99 heartbeat latency, add jitter so candidates do not collide, and enable pre-vote so a partitioned ex-leader cannot bump the term and disrupt a healthy quorum just by returning.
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
Reads were served from local state without confirming leadership was still held (section 10). A leader lease makes this safe only if reads honor it as strictly as writes do; otherwise confirm with a read-index round trip before answering. Serving reads from a leader is an optimization that depends on the lease being respected on the read path too.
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

- Consensus does not prevent two nodes from believing they are the leader. It prevents two from being elected in the same term. Belief is local and unfalsifiable, so a node that cannot reach the quorum still holds its old belief; only fencing stops that belief from becoming a write.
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
| Clock uncertainty exceeds the assumed bound | Stop serving lease-based reads and fall back to a quorum read |
| The lock service itself is down | Nothing new acquires. Existing holders keep working until their leases expire |

## 19. In an interview

When a question lands in this space, you have one north-star answer to give before any specifics:

> "You cannot prevent two nodes from believing they are the leader. You can only prevent both of them from successfully writing, and that is what fencing does. Consensus tells you what is true, a lease lets you act on it cheaply, and fencing stops you acting on a truth that has gone stale."

After that, every question is a specialization.

"How do you implement distributed locks?" A coordination service can run Raft/Paxos internally (etcd, ZooKeeper, Chubby). Lock ownership can be tied to a lease or session. Acquisition returns a monotonic fencing token. Every operation on the protected resource carries the token. The resource server rejects stale tokens. Renewal is required to hold the lock past TTL. *Never* use Redis SETNX without a fencing token, no matter how many blog posts say Redlock is fine. That argument has been going on for a decade and the safe answer in an interview is the fenced one.

"What if the leader stops sending heartbeats?" Followers wait out an election timeout (with jitter), then bump the term and start an election. Pre-vote (a Raft extension) prevents disruption from a partitioned ex-leader bumping the term unnecessarily. The new leader's first action is to commit a no-op so that its freshness condition is satisfied. The old leader, if it returns, discovers a higher term in any message and steps down.

"Two clients both got told they hold the lock. What now?" Either the lock service is buggy (rare; investigate) or one client is using a stale lease (common; the GC-pause story). The system *must* have a fencing token at the resource layer; if it doesn't, that's the design bug. Fix it there, not in the lock service.

"What is the difference between a lease and a lock?" A lease is a time-bounded grant. A lock expresses exclusion and may instead be tied to a transaction or session whose cleanup releases it. Specify the recovery policy; a TTL is one option, not the definition of all correct locks.

"Why not just have a single coordinator without consensus?" Because a single coordinator is a single point of failure. To make it HA you need replicas, and for the replicas to agree on which one is active you need consensus. There is no shortcut. You either accept the SPOF or you run consensus.

"How does Spanner avoid using locks for reads?" The leader holds a Paxos lease. Inside the lease window, it knows no other leader can exist for its shard, so it can answer reads from its local log without contacting peers. TrueTime gives it a tight bound on clock uncertainty, so it knows the lease is still valid even without checking. Reads also require safe time and transaction visibility; latency depends on data placement and timestamp choice.

"What happens if your fencing token wraps around?" Use 64-bit integers and you are fine for the heat death of the universe. If you use 32 bits, you are not fine, at high churn this can wrap in months. (This is a real production bug class. Pick wide counters.)

"Why don't you just use Redlock?" Because Redlock without a fencing token cannot prevent a paused client from writing under a stale lock, and Redis is not a consensus system even in cluster mode. The Kleppmann critique stands. Use a real consensus-backed lock service or use fencing tokens at the resource.

### The decision flow

When a system design problem hits a coordination boundary, walk this tree out loud:

![Decision flow](assets/consensus-leases-and-fencing/11-decision-flow.svg)

- Is there agreement to be reached? If so, what's underneath: a
consensus protocol (Raft, Paxos, ZAB).
- Is the cost of agreement-per-operation too high? Cache the result
as a lease.
- Can the leaseholder pause, partition, or lie? Add a fencing token
enforced at storage.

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

A scheduler pauses after checking its lease, then wakes after another owner starts. Draw the stale write and name the destination that rejects it. Compare a write through a Raft log with a write to an external object store; specify what that store must support. Explain your choice aloud with a drawing in 90 seconds, including the invariant, source of truth, and failure behavior.

## 20. Quick Reference

```text
The three questions, kept separate:
  consensus  what is true      majority agreement on a value or a log
  lease      who is in charge  one agreement amortized until time T
  fencing    who may write     monotonic token validated AT the resource

Impossibility, and the way around it:
  Two Generals  no agreement over a lossy channel with certainty
  FLP           no deterministic consensus with one crash, asynchronous model
  the way out   partial synchrony: assume eventual bounded delay, use timeouts
                for liveness only, never for safety

Quorum:
  2f+1 nodes tolerate f failures; any two majorities intersect
  => two conflicting decisions cannot both be made
  => the minority must refuse to act (this is the CAP choice)

Paxos / Raft, one line each:
  Paxos  prepare(n) -> promise(n, accepted) -> accept(n, v) -> accepted
  Raft   term + election timeout + log matching + commit index
         new leader commits a no-op to establish freshness
         pre-vote stops a returning ex-leader disrupting a healthy quorum

Leases:
  grant "N1 leads until T"; skip consensus until T
  duration from a MONOTONIC clock, never the wall clock
  expiry is the grantor's view; a frozen holder never observes it
  reads served under a lease must honor it as strictly as writes

Fencing:
  token = monotonically increasing integer issued at acquisition
  carried on every protected operation; resource rejects token < highest seen
  compare as INTEGER, 64-bit; string compare puts "9" above "10"
  log variant: leader epoch per entry; truncate on rejoin via epoch->offset

The failure that motivates fencing:
  holder pauses (GC, live migration) -> lease expires -> new holder works
  -> old holder wakes believing nothing happened -> writes
  no amount of lease shortening fixes this; only the resource check does

Fail directions:
  quorum lost        -> stop writing
  no token on a write -> reject the write
  lower token seen   -> reject and alert
  clock bound broken -> stop lease-based reads, fall back to quorum reads
```

## 21. Related Notes

- [Replication](../05-scaling-data/01-replication.md): leader election and failover, the layer consensus sits under.
- [Distributed Transactions](03-distributed-transactions.md): why replacing the commit coordinator with a consensus group removes the blocking problem, and where fencing stops a zombie coordinator.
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
