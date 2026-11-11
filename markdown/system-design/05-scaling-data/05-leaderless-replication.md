# Leaderless Replication

A write to a leaderless database either succeeds or it does not, and the one that does not is still there afterwards. It was accepted by two of the five machines it was sent to, the third never answered, the client got a timeout and moved on, and those two copies sit on disk. A read an hour later can find them and return the value as current. Nothing rolled back, because there is nothing in the design that could roll anything back.

That one property explains most of what follows. Drop the leader and you drop the thing that decided what had happened; what is left is a set of machines each holding an opinion, and a client that collects enough opinions to form an answer.

## 1. Dropping the leader, and deciding who owns a key

The design comes from Amazon's [Dynamo paper](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf) and is used by Cassandra and Riak. Any replica accepts any write, no machine is special, and the client decides how many copies constitute success.

With no leader to ask, every node has to work out which machines hold a given key without consulting anyone. That is the consistent hash ring from [Partitioning and Sharding](02-partitioning-and-sharding.md): hash the key to a position on the ring, walk clockwise, and the first N distinct nodes you meet own it. For `cart:42` with N=3 those are n2, n3 and n4, in that order, and the ordered list is the key's **preference list**.

Every node computes that list independently from its own copy of the ring membership, which is the reason this design has no directory to consult and no leader to ask. Production rings constrain the walk so that it skips a node that would put a second copy in the same rack or availability zone, so N=3 means three independent failure domains rather than three machines behind one switch.

A client sends its request to any node at all. That node becomes the **coordinator** for this one request: it is not an owner of the key necessarily, and it holds no special role a moment later. It computes the preference list, talks to the owners, and answers the client.

Three numbers then define the behaviour.

- **N**: how many replicas hold each key.
- **W**: how many must acknowledge a write before the coordinator calls it a success.
- **R**: how many must answer a read before the coordinator will respond.

Those are the parameters. The mechanism is in what the coordinator actually does with them.

## 2. One write, end to end

A client adds a book to `cart:42`. Here is every step, because the failure cases later are all failures of one of these.

1. **The request reaches a coordinator.** Any node. Call it n7, which does not own this key.
2. **The coordinator computes the preference list.** Hash `cart:42`, walk the ring, get n2, n3, n4.
3. **It assigns version metadata.** The new value needs something that lets a later reader order it against other values. Depending on the system this is a timestamp, or a version vector as in [Multi-Leader Replication](04-multi-leader-replication.md) section 5. This happens at the coordinator, before the value is sent anywhere, and the choice made here determines what a conflict looks like later.
4. **It sends the write to all three owners.** All N, not W. This matters: the coordinator is not trying to hit exactly two machines, it is trying to hit all of them and willing to answer once two have confirmed.
5. **Each owner that receives it persists it locally** and replies.
6. **The coordinator counts replies.** At W=2 it has what it needs.
7. **It answers the client success.**
8. **The third reply may arrive afterwards, or never.** Either way the client has already been told.

![A write sent to all three owners, answered to the client after two acknowledge, with the third arriving late or not at all](assets/leaderless-replication/01-quorum-write.svg)

Step 4 is the part people misread. Sending to all N while waiting for only W means the data is usually on more machines than you promised, because the stragglers normally do receive it, just not in time to be counted. W is a latency bound, not a replication target: it caps how long the client waits on the slowest owner, which is why W=2 of 3 is dramatically faster at the tail than W=3 while usually storing three copies anyway.

Step 6 needs a deadline, and the deadline is where the trouble starts. If only one owner has replied when the timeout expires, the coordinator has to tell the client something, and section 4 is about what that something means.

## 3. One read, end to end

A read is the mirror image with one extra decision at the end.

1. **A coordinator computes the same preference list.**
2. **It asks the owners for the value**, again all N.
3. **It waits for R replies.** At R=2 it stops there.
4. **It compares the versions it received.** This is the step that has no equivalent on the write path, and the whole consistency behaviour of the system lives in it.
5. **It decides what to return.** One value if the versions are ordered, something else if they are not.
6. **It may repair the replicas that were behind**, and may or may not wait for that repair before answering.

Step 4 has three possible outcomes and they are worth separating.

**The versions are identical.** Every replica that answered agrees. Return the value.

**One version supersedes the other.** Replica n2 holds a value whose version is strictly later than n3's. The reader returns the later one, and now knows n3 is stale.

**Neither supersedes the other.** Two writes were made concurrently, by writers who had not seen each other, and no amount of inspection will order them. What happens next is the single biggest difference between systems in this family, covered in section 5.

For the `R + W > N` arithmetic to mean anything, those read and write sets have to overlap.

![Two quorum settings over three replicas, showing set overlap for a completed write and a read that can miss it](assets/replication/06-quorum.svg)

With N=3 and W=2, a completed write holds acknowledgements from two owners. An R=2 read must include at least one of those two, because two sets of size two cannot be disjoint inside a set of three. With R=1 the read may land on the single owner that missed the write, and return the old value with no indication anything was wrong.

That argument is sound and it is narrower than it looks. It covers a write that *completed*, over a replica set that did not *change*, and it says only that the sets intersect. It does not say what the reader does with what it finds. The next three sections each remove one of those assumptions.

## 4. A write that fails is not undone

Take N=3, W=2, R=2. The coordinator sends the write to n2, n3 and n4. Only n2 replies before the deadline. The coordinator reports failure to the client.

Now ask what the system contains. The write is on n2. Possibly also on n3 or n4, if they received it and their replies were lost rather than the request. Nothing anywhere has been instructed to remove it, and no component exists whose job is to remove it, because there is no transaction and no coordinator state that survives the request.

So a failed write is a partially applied write that stays partially applied. The consequences take a while to surface.

A read at R=2 that happens to ask n3 and n4 sees only the old value and returns it. A read that asks n2 and n3 sees the new value on n2, sees it supersede n3's, and returns the new value. The failed write has now been served to a client as current data. Worse, step 6 of section 3 may write it back to n3 to repair the disagreement, at which point the failed write is on two replicas and will win every future read. The system has promoted a failure into the truth.

This is also why the overlap argument from section 3 cannot establish linearizability. Consider: an in-flight write has reached n2 only. Reader X asks n2 and n3, sees the new value, returns it. Reader Y starts later, asks n3 and n4, sees only the old value, returns that. Both reads got R=2 responses and the later read returned the earlier value. Nothing was violated, because `R + W > N` guarantees intersection with a *completed* write, and this write never completed.

> [!WARNING]
> Treat "the write failed" as "the write may or may not be visible later, on some replicas, and may become visible on all of them". The only safe response is to make the operation idempotent and retry it, exactly as in [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md). An operation that is not safe to repeat has no correct behaviour here.

The special case that catches people is the counter. "Add 1 to the view count" is not idempotent, and with no rollback and no way to tell whether a timed-out increment landed, retrying can double-count and not retrying can lose the count. This is why counters in these systems are a separate feature with their own implementation rather than an ordinary value you can increment, and why the ordinary advice is to store the events and count them rather than maintain a running total.

<details><summary>Your client gets a timeout on a write, retries with the same idempotency key, and the retry succeeds at W=2. How many copies of the value exist, and is that a problem?</summary><p>Possibly three or four replica-copies of what is logically one write: whatever the first attempt left behind plus the two or three the retry reached. It is not a problem precisely because the key makes them the same write. Version comparison treats them as one value with one identity, so repair converges them rather than accumulating them. Without that key the two attempts would be two concurrent values and you would have manufactured a conflict.</p></details>

That covers one writer whose attempt partly landed. Two writers who both succeed leave a different situation, and what the system does about it was settled back at step 3 of section 2.

## 5. Two coordinators writing at once

Two customers share `cart:42`. One adds a book through coordinator n7, the other adds a lamp through n9, at the same moment. Each coordinator computes the same preference list, assigns version metadata at step 3, and sends to n2, n3 and n4.

Neither coordinator knew the other existed. There was no point at which either could have learned, because there is no leader to serialise through and no lock. So the owners receive two values for one key, and the order they arrive in differs per owner depending on network timing: n2 might get the book first and n4 the lamp first.

What the system does now depends entirely on the metadata chosen at step 3, and the two families of answer give genuinely different products.

**A timestamp picks one and discards the other.** Each value carries the time its coordinator assigned. The larger one wins, with a deterministic tie-break so every replica picks the same winner. Convergence is guaranteed and one customer's addition is gone, with no error and no trace. The failure mode is worse than it sounds, because "larger timestamp" is not "happened later": the two coordinators read two different clocks, so a write that physically happened second can carry the smaller number and lose. Cassandra works this way for ordinary cells, with the refinement that the unit is the cell rather than the row, so two writes touching different columns both survive and only same-cell writes collide.

**A version vector keeps both.** Each value carries what its writer had seen. Comparing the book's vector with the lamp's shows neither supersedes the other, so both are retained as **siblings**. The next reader receives two values and the application merges them, which for a cart means a cart with a book and a lamp. Dynamo's original design works this way, as does Riak in its sibling-enabled configuration.

The choice is not about replication at all. It is about whether your data model can lose a concurrent write without anyone noticing. A cart cannot. A "last seen at" timestamp happily can, and paying for sibling handling there is wasted complexity.

> [!IMPORTANT]
> Say which of these two your system does before you discuss consistency with anyone. "Leaderless with quorums" describes both, and they differ on whether a concurrent write can silently vanish, which is usually the only property the person asking cares about.

## 6. When an owner is unavailable

n4 is down. A write to `cart:42` can reach n2 and n3 only. With W=2 that is still a success, and nothing has changed. Take n3 down as well and the question becomes real: one owner is reachable and W is 2.

**A strict quorum fails the write.** The coordinator counts acknowledgements only from nodes on the preference list, finds one, and reports failure. The data stays consistent with the overlap argument from section 3, and you have lost write availability for every key whose owners are mostly down. This is Cassandra's behaviour for a `QUORUM` write, and it is the reason its quorum arithmetic can be trusted.

**A sloppy quorum succeeds it.** The coordinator keeps walking clockwise past the end of the preference list, finds n5, and asks it to accept the write even though n5 does not own this key. n5 stores it in a holding area marked as belonging to n4, acknowledges, and the coordinator counts that acknowledgement toward W. The write survives the outage and the client sees success.

The second is a deliberate trade and it voids the guarantee, which is worth being exact about rather than hand-waving. The overlap argument needs the read set and the write set to be drawn from the same N nodes. Here one of the two acknowledgements came from n5, which is not on the preference list. A later read consults the preference list, so it asks n2, n3 and n4, and can get R=2 answers from n3 and n4 without ever touching the machine holding the data. Two sets of size two inside a set of three must intersect; a set of size two drawn from a *different* three need not intersect it at all.

Dynamo took that trade on purpose, choosing write availability over the read guarantee, on the reasoning that a shopping cart addition that is hard to read for a few minutes beats a shopping cart addition that was refused. Cassandra declines it for quorum operations and keeps hints as extra insurance layered on top of a strict quorum rather than as a substitute for one, so a write genuinely fails when too few owners are up.

> [!WARNING]
> `R + W > N` establishes intersection for a completed write over a fixed set of owners. Section 4 removed "completed", this section removes "fixed set", and section 11 removes it again for a different reason. The inequality is necessary and nowhere near sufficient.

## 7. Hinted handoff, and what it cannot do

n5 is holding a write that belongs to n4. The mechanism that gets it home is **hinted handoff**: n5 keeps the value in a local holding area, watches for n4 to come back, and delivers it when it does. n4 applies it, n5 deletes the hint, and the replica set is whole again.

Three properties of that holding area decide how much you can rely on it.

**The hint lives on exactly one machine, unreplicated.** It is a note in n5's local storage, not a replicated value. If n5's disk dies while holding it, the hint is gone, and the only record that the write should have reached n4 has gone with it. A mechanism for repairing replication is itself not replicated.

**Hints expire.** The holding area has a configured window, commonly a few hours, after which the hint is discarded whether or not it was delivered. Without that, a node that is down permanently accumulates hints on its neighbours until their disks fill. The window means an outage longer than the window is not covered by this mechanism at all, and nothing announces the transition.

**Hints only cover writes made during a detected outage.** If a write is simply dropped, or a node is up but misses a message, or a node was being written to by a coordinator that crashed mid-request, no hint was created, because nobody noticed anything to make a note about.

Each of those is a gap, and they share a shape: hinted handoff is an optimisation that makes the common short outage recover quickly, not a mechanism that guarantees replicas converge. Something else has to provide the guarantee, and the next two sections are the two things that do.

## 8. Read repair

A read at R=2 asks n2 and n3. n2 returns the cart with the book, version later; n3 returns the cart without it. The coordinator has, as a side effect of answering a read, discovered that n3 is stale and learned exactly what it is missing. **Read repair** uses that: it writes the newer value back to n3.

The design decision is whether the client waits.

**Non-blocking repair** answers the client immediately and sends the repair in the background. The read is fast. The problem shows up in the next read: it can ask n3 and n4, neither of which has been repaired yet, and return the older value. A client that reads twice in a row sees the new cart and then the old one, which is a monotonic-reads violation of the kind [Replication](01-replication.md) section 7 describes, now arising from a different cause.

**Blocking repair** completes the write-back to the stale replicas before answering. The read is slower by one round trip. In exchange, by the time the client has its answer, enough replicas hold the new value that a following quorum read cannot miss it, so successive reads do not go backwards.

```text
non-blocking:  read 1 asks n2,n3 -> book      (repair to n3 still in flight)
               read 2 asks n3,n4 -> no book   <- went backwards
blocking:      read 1 asks n2,n3 -> repairs n3, then answers book
               read 2 asks n3,n4 -> book      <- n3 was repaired first
```

The limit of read repair is structural and easy to state: it only ever repairs keys that someone reads. A key written once and read a year later sits unrepaired for a year, on however many replicas missed the original write, and the replica count silently degrades. Popular keys stay healthy and cold keys rot, which is the opposite of what you want, because the cold ones are where you are least likely to notice.

## 9. Anti-entropy, and the Merkle tree that makes it affordable

Cold keys, outages longer than the hint window, and hints lost with a disk all need a mechanism that compares replicas directly rather than waiting for traffic. That is **anti-entropy**: a scheduled process that takes two replicas of the same key range and finds the differences.

The naive version is unaffordable. Two replicas holding ten million keys would have to exchange ten million keys and values to find the three that differ. What makes it practical is a **Merkle tree**.

Build it like this. Split the key range into buckets, four for this example. Hash the contents of each bucket; those four hashes are the leaves. Hash each adjacent pair together to get two nodes, then hash those to get a root. Each node's hash summarises everything beneath it, so two nodes with equal hashes have identical data below them.

![Two replicas' Merkle trees compared from the root down, with the matching subtree skipped and the comparison descending only into the branch whose hashes differ](assets/leaderless-replication/02-merkle-compare.svg)

Comparison walks down from the root. Equal roots mean the two replicas are identical and the whole comparison cost two hashes. Unequal roots mean descending into the children and continuing only into the subtrees that differ. One differing bucket out of four is located in five comparisons, and only that bucket's keys are transferred.

The saving is real and it is not unconditional. One differing bucket in four costs five hashes instead of sixteen keys, and the ratio improves as the tree grows. Three differing buckets in four means walking nearly the whole tree and shipping nearly everything, plus the hashes, so repair after a long outage costs far more than the tree's shape suggests. Building the tree in the first place requires reading the data to hash it, which is a full scan of the range on both replicas, so anti-entropy is a scheduled maintenance operation with real cost rather than something that runs continuously.

That cost is the reason this repair path is operator-scheduled in practice. It is also the reason it gets skipped, deferred, and eventually forgotten, which matters a great deal for the next section.

## 10. Deletes, and the value that comes back

Deleting is the operation that breaks first in a system built on comparing replicas, and the reason is worth working through.

The customer empties `cart:42`. n2 and n3 receive the delete and remove the row. n4 is offline and receives nothing. n4 comes back holding the cart.

Now anti-entropy runs. It compares n4 against n2 and finds that n4 has a value and n2 does not. From the comparison's point of view this is indistinguishable from n2 having missed a write, and the repair for a missed write is to copy the value across. So the cart is copied back to n2 and n3, and the customer's emptied cart has items in it again. The repair mechanism caused the bug.

The absence of a row carries no information, which is the whole problem. A delete has to leave something behind.

A **tombstone** is that something: a marker recording that the key was deleted, carrying a version like any other write. Now n4's value is visibly older than the tombstone, the comparison orders them correctly, and repair propagates the delete to n4 instead of propagating the value back.

![A delete reaching two of three replicas, the offline replica returning with the old value, and the two outcomes depending on whether the tombstone still exists](assets/leaderless-replication/03-tombstone-resurrection.svg)

Tombstones cannot be kept forever. They occupy space proportional to everything ever deleted, and they cost read time, because a read over a key range has to scan past the tombstones in it to establish that those keys are gone. A workload that deletes heavily can reach a state where reads spend most of their time skipping records that no longer exist. So tombstones are garbage collected after a configured window.

Which reinstates the original bug on a timer. If the tombstone is purged before n4 learns about the delete, the comparison once again sees a value on n4 and nothing on n2, and once again copies it back.

That gives one hard operational rule, and it is the kind of thing that is obvious in writing and forgotten in practice:

> [!CAUTION]
> Anti-entropy repair must complete more often than the tombstone garbage-collection window. If repair is scheduled every ten days and tombstones are collected after seven, deleted data will come back, and it will come back for exactly the replicas that were offline longest. Skipping repair during a busy quarter is enough to cause it.

The failure also has a long delay built in, which makes it hard to attribute. The delete succeeds, everything looks right for a week, and the data reappears later with no event near it to explain it.

<details><summary>You shorten the tombstone window from ten days to two, to reduce read latency on a heavily deleted table. What else must change?</summary><p>The repair schedule, which must now complete a full cycle in under two days for every replica of that data. If a full repair takes three days, shortening the window has guaranteed resurrection rather than merely risked it. The read latency problem is real, and the other fix is a data model that does not accumulate deletes in a scanned range, since the scan cost comes from tombstones sitting in the path of range reads.</p></details>

Repair compares two replicas of the same key range, which takes for granted that both machines agree on who owns that range. Growing the cluster is where that stops being true.

## 11. Changing who owns a key

Everything so far assumed the preference list for `cart:42` is n2, n3, n4. Adding a node changes it.

Bring n6 into the ring at a position between n2 and n3. Walking clockwise from `cart:42`'s hash now yields n2, n6, n3. The key has a new owner, n3 and n4 have shifted, and n4 is no longer an owner at all. None of this happens instantly across the cluster, because every node learns about n6 through gossip and they learn at different times.

That breaks the overlap argument a third time. A write completed at W=2 against n2 and n4 under the old list. A read at R=2 under the new list asks n2 and n6. They intersect at n2 only by luck; if the read had asked n6 and n3, the two sets would be disjoint and the completed write would be invisible. The arithmetic was never about node counts, it was about two subsets of *the same* set, and during a membership change there are two different sets in play.

The mechanism that contains this is a controlled transfer with an explicit intermediate state. n6 does not simply become an owner. It first enters a pending state in which it receives all new writes for the range while n4 continues to receive them too, and while the existing data streams from the old owners to n6. Only once the stream completes is n6 treated as an owner for reads, and only then does n4 stop being one. For the duration, the range has four machines taking writes rather than three, which costs capacity and is the price of not losing reads.

Two operational consequences follow.

**The transfer is the expensive part.** Streaming a node's worth of data while serving production traffic takes hours on a large cluster, and during those hours the range is carrying extra write load. Adding capacity to a cluster that is already saturated makes it slower before it makes it faster.

**Membership is itself replicated state, and can disagree.** Nodes learn the ring through gossip, so for a window they hold different views of it, and two coordinators can compute different preference lists for the same key. A node that repeatedly drops in and out makes this continuous rather than transient, and each flap starts another round of hint creation and transfer. A flapping node is worse for the cluster than a cleanly dead one, which is why failure detectors here are built to be slow to declare recovery rather than fast.

## 12. Where quorums stop being enough

Quorums give you durability and availability. They do not give you agreement on a decision, and the gap is sharp.

A username registration is read-modify-write: check whether `jordan` is taken, and claim it if not. Both halves can be done at quorum, and the pair still races. Two clients both read at R=2, both find it free, both write at W=2, and both succeed. Nothing in the quorum rules serialises the two, because they never overlap in time in a way the protocol can see: the reads happen, then the writes happen, and each operation individually satisfied its guarantee.

No setting of N, W and R fixes this. The operation needs agreement about which of two attempts happened first, and that is consensus, which is a different protocol with a different cost.

Systems in this family provide it as a separate opt-in path. Cassandra's lightweight transactions run Paxos over the replicas for a single partition, giving a compare-and-set that genuinely serialises, at roughly four round trips against one for a normal quorum write. That cost is why it is opt-in: you use it for the registration and not for the cart.

The rule to carry away is to classify operations rather than systems. Most of what a leaderless store handles is blind writes and reads that tolerate a stale or merged answer, and quorums serve those at low cost. A small set of operations need a decision, and those take the consensus path and pay for it. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) covers how that protocol earns the guarantee.

## 13. Incidents

### Deleted data reappears days later

Signal: rows that were removed come back, with no write that would explain them, often after a node was down or replaced.

<details><summary>Cause and fix</summary><p>A tombstone was garbage collected before every replica learned about the delete, so repair saw a value on one replica and nothing on another and copied it back, as section 10 describes. Confirm by comparing the last successful repair time for that range against the tombstone window. The fix is to make full repair complete inside the window, and to treat a skipped repair cycle as an incident rather than a deferred chore.</p></details>

### Two successive reads return the newer value and then the older one

Signal: a client reads its own write successfully, then the next read does not see it.

<details><summary>Cause and fix</summary><p>Read repair is running without blocking, so the first read returned the newer value while the write-back to the stale replicas was still in flight, and the second read reached replicas that had not yet been repaired, as section 8 shows. Use the blocking mode for reads that need monotonicity. A write that never reached W, from section 4, produces the same symptom and needs a different fix.</p></details>

### A write reported as failed shows up later as current data

Signal: a client logged a failure, did not retry, and the value is present days afterwards.

<details><summary>Cause and fix</summary><p>The write reached some replicas before the deadline and nothing removes it, which section 4 covers: there is no rollback in this design. A later read found it, saw it supersede the older value, and read repair spread it. This is the designed behaviour, so the correction is in the client: make the operation idempotent, retry on timeout, and never treat a failure response as proof that nothing happened.</p></details>

### Writes succeed while owners are down, and later reads cannot find them

Signal: a write acknowledged during an outage is not returned by a quorum read afterwards.

<details><summary>Cause and fix</summary><p>A sloppy quorum counted an acknowledgement from a node outside the preference list, so the read and write sets were drawn from different node sets and need not intersect, as section 6 explains. The data is on a substitute node waiting to be handed off. If you need the quorum arithmetic to hold, use an operation mode that counts only owners and accept that the write fails when too few owners are up.</p></details>

### One node's disks fill while the cluster is otherwise idle

Signal: storage grows on the neighbours of a node that is down or flapping.

<details><summary>Cause and fix</summary><p>Hinted handoff is accumulating writes on behalf of the unavailable node, as section 7 describes. A flapping node makes this continuous, because each cycle starts a fresh round of hints and transfers. Either bring the node back properly or remove it from the ring, and check that the hint window is bounded. Hints lost this way are not an emergency on their own, since repair is the mechanism that guarantees convergence, but they do mean repair now has more to do.</p></details>

### Read latency climbs on a table that is not growing

Signal: p99 read latency rises over weeks while the row count is flat.

<details><summary>Cause and fix</summary><p>Tombstones are accumulating in ranges that reads scan, so each read is skipping an increasing number of deleted records, which section 10 notes. Shortening the collection window reduces the scan and tightens the repair deadline at the same time, so the two have to move together. The durable fix is a data model that does not leave deletes in the path of range reads.</p></details>

## 14. What this does not solve

**It has no rollback.** A failed write is a partially applied write that stays applied, and can be promoted to the visible value later by repair. Every operation must be safe to retry, and operations that are not safe to repeat, counters above all, need a different mechanism.

**It does not serialise anything.** Two clients can both read, both decide, and both write, each satisfying every quorum rule. Uniqueness, stock limits and anything else with a read-modify-write shape need the consensus path in section 12.

**Quorum arithmetic is weaker than it looks.** `R + W > N` assumes a completed write over a fixed owner set, and sections 4, 6 and 11 each break one of those. The inequality is a necessary condition and not a consistency proof.

**Convergence depends on an operational task.** Hints expire and read repair only touches what is read, so anti-entropy is the only mechanism that guarantees replicas converge, and it is scheduled by a human. A cluster that stops running repair is a cluster that is slowly diverging, and nothing reports it.

The failure direction is tunable, which is the design's real selling point. Writing and reading at quorum fails closed on durability and stays available through a single node loss. Dropping to W=1 or R=1 fails open, trading the overlap guarantee for latency and availability. A sloppy quorum fails open on writes specifically. You can set these per operation rather than per cluster, which is the right granularity, and it means the guarantee you have is the one the calling code asked for rather than one the cluster provides.

That tunability is also how teams get into trouble, because the defaults in a client library were chosen by someone who did not know your invariants.

## 15. In an interview

Bring this up when the requirement is to keep serving writes through node and zone failures without a promotion step, and the data tolerates a merged or slightly stale answer. Shopping carts, session state, sensor and event data, and user-generated content all fit. Say the fit out loud, because proposing leaderless for an account balance is the fastest way to lose the thread.

Then show that you know what the quorum inequality does and does not buy. Most candidates can state `R + W > N`; the distinguishing answer is that it covers a completed write over an unchanging replica set and says nothing further, and then names the no-rollback property as the thing that actually bites.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why `R + W > N`? | The read and write sets must overlap, so a read sees the write. | Name the three assumptions it needs: a completed write, a fixed owner set, and a reader that reconciles what it finds. |
| What happens to a failed write? | It may have reached some replicas. | There is no rollback, so repair can promote it to current later; the client must be idempotent and should retry. |
| How do replicas converge? | Hinted handoff, read repair, anti-entropy. | Give each one's gap: hints are unreplicated and expire, read repair misses cold keys, so only scheduled repair guarantees it. |
| Can you delete data? | Yes, with a tombstone. | Tie the collection window to the repair interval and explain the resurrection that follows if repair falls behind. |
| Can two users claim one username? | Yes; quorums do not serialise. | Reach for the compare-and-set path over consensus for that one operation, and keep quorums for everything else. |

The sizing instinct to show is that W and R are latency controls as much as consistency controls. Sending to all N and waiting for W means the client waits on the W-th fastest replica rather than the slowest, so W=2 of 3 removes one straggler from every write's tail latency while usually still storing three copies.

## 16. Quick Reference

```text
ownership         hash the key, walk the ring, first N distinct nodes; that list is the preference list
coordinator       any node, per request; computes the list, talks to owners, answers the client
write path        send to all N, answer at W, stragglers usually land anyway
read path         ask all N, wait for R, compare versions, decide, maybe repair
W is latency      waiting for W of N drops the slowest replicas out of the tail
R + W > N         intersection for a COMPLETED write over a FIXED owner set, nothing more
no rollback       a failed write stays on whatever replicas took it; repair can promote it later
retries           every operation must be idempotent; counters need their own mechanism
concurrent writes timestamp picks one and loses data · version vector keeps both as siblings
strict quorum     counts only owners; fails the write when too few are up
sloppy quorum     counts a substitute; the write survives and the overlap guarantee is void
hinted handoff    one unreplicated copy, expires after a window, only covers detected outages
read repair       fixes what is read; blocking prevents reads going backwards; cold keys rot
anti-entropy      Merkle tree narrows comparison to differing ranges; the only convergence guarantee
merkle cost       cheap when little differs, near-full cost when much does, plus a full scan to build
tombstones        a delete must leave a marker, or repair copies the old value back
gc rule           repair must complete faster than the tombstone window, or data resurrects
membership        a changing owner set breaks the overlap argument; transfer before promoting
consensus path    read-modify-write needs compare-and-set over consensus, at several times the cost
```

## 17. Related Notes

- [Replication](01-replication.md): the single-leader design this one removes, and the four states a write passes through.
- [Multi-Leader Replication](04-multi-leader-replication.md): version vectors, sibling merging and the convergence rule, in the design that keeps leaders.
- [Partitioning and Sharding](02-partitioning-and-sharding.md): the consistent hash ring that section 1 builds the preference list from.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): the protocol behind the compare-and-set path in section 12.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): making the retries that section 4 requires safe to repeat.
- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): merge rules for the siblings in section 5.
