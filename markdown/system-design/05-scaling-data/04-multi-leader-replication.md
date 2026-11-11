# Multi-Leader Replication

Your database has one leader, in Frankfurt. A user in Sydney edits a task title. The round trip is about 280 ms, so the edit takes a third of a second to acknowledge, and a form with four such saves feels broken. Move the leader to Sydney and you have moved the problem to Frankfurt. There is no placement that makes both fast, because the limit is the distance.

So let both cities accept writes. Each one answers its own users locally and tells the other afterwards. The latency problem disappears, and in its place you get a problem that the single-leader design never had: two machines can change the same record at the same time, neither knowing about the other, and no amount of waiting will tell you which one happened first.

## 1. Two machines that both accept writes

**Multi-leader replication** gives more than one machine the right to accept client writes directly, and has them exchange changes afterwards. Each leader has its own followers if it wants them; from below, each one looks exactly like the single-leader setup of [Replication](01-replication.md). The difference is above: a leader no longer has the only copy of the truth.

Three situations are worth the trouble.

**Writes must continue without a working link between sites.** Two regions, a cable cut between them, and a requirement that both keep serving. A single leader means one region stops writing. Two leaders means both continue and reconcile later, which is a real choice and not a free one.

**The client itself is a leader.** A phone editing a calendar on a plane accepts writes with no network at all. That phone is a leader, your server is another, and the sync that happens on landing is multi-leader replication whether or not anyone called it that. Every offline-capable app has this architecture.

**Two systems are being merged.** During a migration both databases take writes, and neither can be made read-only for the duration.

What changes is the meaning of a successful write. On a single leader, the leader's log is the record of what happened, and a write that is durable there is a fact about the system. Here, a write that is durable on the Sydney leader is a fact about Sydney. Frankfurt has not seen it, may be concurrently changing the same row, and will not learn of it for another 280 ms at best. The write is complete locally and pending everywhere else, and those two states have to be tracked separately.

That is the first thing to get straight, because it breaks a tool you have been relying on.

## 2. No single position describes the system

With one leader there was one log, one order, and one number that said how far along you were. A follower reporting position 0/1A40 told you precisely what it had and what it lacked, and the whole of [Replication](01-replication.md) leaned on that: lag was a subtraction, catch-up was a range, promotion compared two numbers.

None of that survives here. Sydney's log has a position, and so does Frankfurt's, and the two count different events. Sydney's position 400 describes four hundred things Sydney did. It makes no claim about Frankfurt at all, so you cannot subtract one from the other, and there is no number that describes the system.

What replaces it is a set: one position per origin. Frankfurt's knowledge of the world is a record like `{SYD: 106, FRA: 884, SIN: 51}`, meaning it has applied Sydney's changes through 106, its own through 884, and Singapore's through 51. Every leader keeps its own such set, and no two of them match.

This set turns out to do three different jobs at once, which is why it is worth naming before you need it. Call it the **progress vector**.

![Three leaders, each holding a different progress vector, and the same vector used to resume a stream, to reject a duplicate, and to stop a forwarding loop](assets/multi-leader-replication/01-progress-vectors.svg)

## 3. Getting changes to each other without loops or duplicates

With two leaders, exchange is easy: each sends its changes to the other and the arrangement is symmetric. With three or more you choose a **topology**, and the choice has consequences.

**All-to-all** has every leader send directly to every other. It has no single point of failure and the most paths, which is both the benefit and the complication.

**Circular** passes changes around a ring, each node forwarding what it receives. Cheap in connections, and a single failed node breaks the ring until someone reconfigures it.

**Star** routes everything through one designated hub, which is simple to reason about and makes the hub a dependency for every pair.

Any topology that forwards has the same problem. Sydney's change reaches Frankfurt, Frankfurt forwards it to Singapore, Singapore forwards it back to Sydney. Without something to stop it, that change circulates forever and is applied repeatedly.

The fix is that every change carries an identity that survives forwarding: the leader that originally accepted it, and that leader's own sequence number for it. Not the identity of whoever forwarded it last, which changes at every hop, but the identity of where it came from. A change is `(SYD, 107)` for its entire life no matter how many machines pass it along.

Now the progress vector does all three jobs with one comparison.

**It suppresses duplicates.** Frankfurt receives `(SYD, 107)` from two directions. Its vector says it has applied Sydney through 107 already, so the second copy is dropped before it touches any data.

**It stops loops.** The change Sydney sent out comes back to Sydney, which has obviously applied its own change already, so it dies there. No hop counter and no visited-node list are needed.

**It is the resume point.** When Frankfurt reconnects after an interruption, it does not ask "what did I miss", which nobody could answer. It sends its vector and asks for everything past it, and each peer computes the difference against its own log. Reconnecting after five minutes and reconnecting after five days are the same operation with a different amount of data.

> [!IMPORTANT]
> The progress vector is per origin, not per link. A change that reached Frankfurt through Singapore counts as applied, and Sydney never has to resend it even though Sydney and Frankfurt were disconnected the whole time. This is what makes a partially connected topology work at all.

There is still one thing the vector does not give you, and it is the reason the next section exists. Knowing you have applied Sydney through 107 tells you nothing about the order in which those changes arrive relative to Frankfurt's. In all-to-all, two changes that depend on each other can take different routes and arrive in the wrong order.

## 4. A change that arrives before the one it depends on

Sydney creates task 17, then renames it. Two changes, `(SYD, 107)` and `(SYD, 108)`, in that order, from one origin, so a receiver that applies Sydney's changes in sequence is fine.

Now make it interesting. Sydney creates task 17 as `(SYD, 107)`. Frankfurt, having received that, renames it as `(FRA, 885)`. Singapore is connected to both. The link from Sydney is congested and the link from Frankfurt is not, so Singapore receives the rename before the creation.

Singapore now has an update to a row that does not exist. The sequence numbers do not help: `(FRA, 885)` is the next Frankfurt change Singapore expects, so by per-origin ordering it is perfectly in order. The dependency crosses origins, and per-origin sequence numbers cannot see across origins.

The behaviour you get without a fix is one of two bad ones. The update fails and is skipped, so Singapore never has the rename and has silently diverged. Or the update is turned into an insert, and Singapore now has a task that exists nowhere else, with no creation record.

The fix follows from stating what went wrong. Frankfurt made its rename *after* seeing `(SYD, 107)`, so the rename depends on it. Frankfurt knows this, because its own progress vector at the moment of writing included `SYD: 107`. So it attaches that vector to the change. Singapore, on receiving the rename stamped `{SYD: 107, FRA: 884}`, compares it against its own progress, finds it has only reached `SYD: 106`, and holds the rename in a buffer until Sydney's 107 arrives.

This is **causal delivery**: a change is applied only once everything its author had already seen has been applied. The comparison is the same one that section 5 uses to detect conflicts, which is not a coincidence, because both questions are "what had this writer seen?"

Two costs come with it. Buffering means a change that never arrives stalls everything behind it, so the buffer needs a limit and an alarm rather than unbounded patience. And the vector travels with every change, so its size grows with the number of leaders, which is one practical reason these systems have tens of leaders rather than thousands.

<details><summary>Singapore buffers the rename waiting for Sydney's 107, and the Sydney link stays down for an hour. What is Singapore serving during that hour, and has it diverged?</summary><p>It is serving task 17 as it last knew it, without the rename, which is a stale but internally consistent state. It has not diverged, because the rename is held rather than dropped and will apply in the right order when 107 arrives. Divergence is what happens if the buffer gives up and discards the change, which is why the limit needs an alarm rather than a silent drop.</p></details>

Delivery order is now handled. It does nothing about two leaders writing the same record at the same time, where there is no order to recover.

## 5. Noticing that two writes were concurrent

Sydney and Frankfurt both edit the title of task 17 within the same second. When the two changes meet, there is no later write, only two writes that happened without knowledge of each other. Before anything can be resolved, something has to notice that, and noticing is harder than it looks: a leader receiving a change has to decide whether it happened *after* the value already held, or *alongside* it.

Timestamps cannot answer that. Two clocks disagree by some unknown amount, so a smaller timestamp does not mean earlier and a larger one does not mean later. Worse, even with perfect clocks a timestamp tells you when a write happened and not whether its author knew about the other one, and knowing is the question.

A **version vector** answers it, because it records what the writer had already seen. Each leader keeps a counter of its own writes plus the highest counter it has seen from each other leader, and attaches the whole set to every value it writes. This is the progress vector from section 2, now travelling with the data instead of with the connection.

```text
                              vector on SYD        vector on FRA
start                         {S:0, F:0}           {S:0, F:0}
SYD writes "Ship the API"     {S:1, F:0}           {S:0, F:0}
FRA writes "Ship API v2"      {S:1, F:0}           {S:0, F:1}
they exchange                 "Ship the API"  {S:1, F:0}
                              "Ship API v2"   {S:0, F:1}
```

The comparison rule: one vector supersedes another when every counter in it is greater than or equal to the other's, and at least one is strictly greater. Compare the two and neither qualifies. Sydney's is ahead on S and behind on F; Frankfurt's is the reverse. Neither writer had seen the other, so the writes are concurrent, and the system establishes that without consulting a clock.

Run it again with Frankfurt's change arriving at Sydney first. Sydney applies "Ship API v2", its vector becomes `{S:0, F:1}`, and the title it then writes carries `{S:1, F:1}`. That supersedes Frankfurt's on every counter, so Sydney's is unambiguously the later write, Frankfurt's is discarded, and nobody is asked to intervene. The same two machines and the same two values, with a completely different verdict, because this time one writer had actually seen the other.

> [!IMPORTANT]
> Version vectors detect concurrency and stop there. Learning that two writes were concurrent tells you that no order exists between them, and the question of which title the user should end up with is a question about your product. The mechanism hands you a well-posed problem; it does not answer it.

## 6. The three shapes a conflict takes

"Two writes to the same row" is three different problems wearing one name, and they need different answers. Work each one to the final state on every replica, because a rule that looks fine on one replica and different on another is the failure that matters.

### Two updates

Sydney sets the title to "Ship the API", Frankfurt to "Ship API v2", concurrently. After exchange both leaders hold two values with incomparable vectors.

```text
after exchange, before resolution
  SYD   title: "Ship the API" {S:1,F:0} | "Ship API v2" {S:0,F:1}
  FRA   title: "Ship the API" {S:1,F:0} | "Ship API v2" {S:0,F:1}
```

Both replicas hold the identical pair, which is the good case: the inputs to the decision are the same everywhere, so any rule that is a pure function of that pair gives the same answer everywhere. Pick the title with the lexically larger value, or the larger timestamp with the leader name as a tie-break, and both converge. The value chosen may be the wrong one for the user, and it will at least be the same wrong one on both machines.

### An update against a delete

Sydney renames task 17. Frankfurt deletes it. Neither saw the other.

This one has no symmetric answer, because the two outcomes are not comparable values. A deleted row is not a value that a merge rule can combine with a title. Worse, if Frankfurt simply removes the row, it has nothing left to compare against when the rename arrives, so it applies the rename and recreates the task, while Sydney receives the delete and removes it. The replicas have now converged on opposite outcomes.

```text
naive delete, no record kept
  SYD   task 17: gone
  FRA   task 17: "Ship the API"      <- permanently divergent
```

The fix is that a delete has to leave something behind: a **tombstone**, a marker that records that the row was deleted and carries a version vector like any other write. Now the delete is a value in the comparison, the rename and the tombstone are visibly concurrent on both sides, and both sides run the same rule.

Which rule is a choice with no technically correct answer, so make it deliberately and apply it everywhere. **Delete wins** is the common default and it quietly discards an edit someone made. **Update wins** resurrects a row someone deliberately removed. For a task list, delete winning is usually right. For anything where removal is destructive and recreation is cheap, the other way round.

```text
tombstone kept, delete-wins rule
  SYD   task 17: deleted
  FRA   task 17: deleted             <- converged
```

### A merge that races another merge

This is the shape people do not anticipate, and it is created by resolving the first one.

Both leaders hold the concurrent pair from the first case. Both are configured to let the application merge, so both merge. Sydney produces "Ship the API v2" with vector `{S:2, F:1}`, superseding both. Frankfurt independently produces its own merge with vector `{S:1, F:2}`, also superseding both.

Each merge supersedes the two originals, and the two merges do not supersede each other. Resolving one conflict has produced another, one level up.

Whether that terminates depends on a property of your merge function, and it is the property to check before you write one. If the merge is a pure function of the set of inputs, both leaders compute the same string from the same pair, so the two results are concurrent versions carrying an identical value. The versions disagree, the data does not, and the next round collapses them. If the merge is not deterministic, because it reads a clock, picks arbitrarily, or depends on which value arrived first, the two results differ, the next round merges those, and the system can produce conflicts faster than it resolves them.

```text
deterministic merge
  SYD   "Ship the API v2" {S:2,F:1} | "Ship the API v2" {S:1,F:2}   same value
  FRA   "Ship the API v2" {S:2,F:1} | "Ship the API v2" {S:1,F:2}   same value

non-deterministic merge
  SYD   "Ship the API v2" {S:2,F:1} | "Ship API v2 now" {S:1,F:2}   new conflict
  FRA   "Ship the API v2" {S:2,F:1} | "Ship API v2 now" {S:1,F:2}   new conflict
```

> [!WARNING]
> A merge function that reads the current time, the local hostname, or the arrival order of its inputs will not converge. It will usually look fine in testing, because tests rarely produce two concurrent merges of the same pair, and it will produce a slow accumulation of siblings in production.

## 7. Choosing a resolution rule

Across all three shapes, one requirement holds: every replica must reach the same answer from the same set of conflicting values, in any arrival order. Replicas receive changes in different orders, and a rule that depends on arrival order leaves two replicas permanently disagreeing while both report that they are converged.

**Last write wins** picks one value by a deterministic comparison, usually a timestamp with a tie-break, and discards the rest. It converges, it is trivial to implement, and it loses data by design. The loss is acceptable for a value that is a snapshot of something, such as a cursor position or a last-seen timestamp. It is unacceptable wherever each write carried information of its own.

![Two leaders each accepting a payment against the same balance, the value last-write-wins discards, and the version vector that keeps both](assets/replication/07-concurrent-writes.svg)

The figure shows why, with the case that makes it concrete. Two payments start from the same balance of 100000 cents. One deducts 2500 and the other 4000. Last write wins keeps 97500 or 96000, and either one has silently swallowed the other debit. Clock skew can also hand the win to the physically earlier write, so you cannot even predict which money disappears.

**Keeping both** stores the concurrent values as **siblings** and hands them to the application, which merges them and writes a result superseding both. This preserves the information and moves the decision to the only layer that knows what the values mean. The cost is that every reader must now handle a set of values rather than one, and your merge function must be deterministic, as section 6 showed.

A union is the usual first attempt and the usual first bug. Merging two shopping carts by union preserves every addition and resurrects every removal, because a removal is the absence of an item and a union cannot see absences. The fix is to represent removals explicitly rather than as absence, which is the whole subject of [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md).

For money, neither rule is the answer, and the reason generalises. Do not store a balance and try to merge two versions of it. Store the payments as immutable entries, each with its own identifier, and derive the balance. Two concurrent payments are then two entries rather than two values for one field, there is no conflict to resolve, and both debits survive. The conflict existed because the data model stored a running total, and changing the model removed it.

That does not make the system safe to spend from, for reasons section 10 returns to.

## 8. A partition, and the rejoin that follows

The link between Sydney and Frankfurt fails for forty minutes. This is the case multi-leader exists for, so watch what it actually costs.

During the outage both sides keep working, and both sides look healthy. Sydney accepts 1,200 writes and Frankfurt accepts 3,400, each answering its own users at local latency with no errors. Nothing in either region's dashboards distinguishes this from a normal Tuesday. The only observable signal is in the progress vectors: Frankfurt's `SYD` counter stops advancing, and the gap grows at Sydney's write rate. If you are not alerting on per-origin staleness, you are not alerting on this at all.

The link comes back, and three things happen in sequence.

**Exchange.** Each side sends its progress vector and receives everything past it. Sydney sends 1,200 changes, Frankfurt sends 3,400. There is no negotiation about what was missed and no risk of a gap, because the vectors describe exactly what each side has.

**Reconciliation.** Most of those 4,600 changes touch records the other side never touched, and they apply cleanly. Conflicts arise only where both sides wrote the same record, so the conflict count depends on the overlap rather than on the volume. Forty minutes of heavy but disjoint traffic can reconcile with zero conflicts; forty minutes of light traffic on one hot record produces a pile.

**Convergence.** The resolution rule from section 7 runs on every conflicting pair. Because both sides now hold the same set of conflicting values, and the rule is a function of that set, both compute the same outcome.

![A link failure between two leaders, both continuing to accept writes, and the reconnect that exchanges the two backlogs and resolves the overlapping records](assets/multi-leader-replication/02-partition-rejoin.svg)

The part worth planning for is that all of this lands at once. The moment the link returns, each leader receives tens of minutes of accumulated changes as fast as the network allows, while still serving its own live traffic, and each conflict costs more than a plain apply: a version comparison, possibly a sibling write, possibly an application merge. The system is under its heaviest load at the exact moment it is recovering. Rate-limit the catch-up stream rather than letting it arrive as fast as it can, or the recovery takes the site down in a way the partition did not.

> [!CAUTION]
> Longer partitions are not linearly worse, they are worse in two ways at once. The backlog grows with the duration, and the probability that both sides touched the same record grows with it too. A one-minute partition is usually invisible. A six-hour partition on a shared dataset can produce more conflicts than your merge logic has ever seen, which is when non-deterministic merges from section 6 start to show.

## 9. When a leader is lost for good

Sydney's data centre burns down. Its last 25 changes, `(SYD, 107)` through `(SYD, 131)`, were accepted and acknowledged to users and had not reached Frankfurt or Singapore.

Those writes are gone, and the structure of the loss differs from the single-leader case in a way worth understanding. There is no promotion to perform and no decision to make: Frankfurt and Singapore were already leaders, they already serve writes, and the system keeps running. Nothing degrades, nothing alerts, and the 25 changes are simply absent.

The compensation is that you can say exactly what was lost. Every surviving leader holds a progress vector, and the highest `SYD` counter any of them has reached is the boundary. If Frankfurt reached `SYD: 106` and Singapore reached `SYD: 104`, then 107 onwards existed nowhere else and 105 and 106 can be recovered from Frankfurt. The single-leader case gave you a byte range in a log you may no longer be able to read; here you get an enumerable list of change identities, which is a much better starting point for reconciling against payment processor records or client-side receipts.

The requirement this places on you is the same one from [Replication](01-replication.md) section 8, applied per leader. If losing Sydney's last few seconds is unacceptable, Sydney must not acknowledge a write until a second machine holds it, and the cheap version is a local follower in the same region rather than a remote leader. That protects against losing the machine while leaving the cross-region replication asynchronous, which is the whole point of the design.

<details><summary>Frankfurt has reached SYD:106 and Singapore SYD:104. Singapore has applied changes that Frankfurt has not. Can you still enumerate what was lost?</summary><p>Yes, and the uneven progress does not complicate it. The loss boundary is the highest SYD counter reached anywhere, which is 106, so 107 onwards is lost. Singapore being behind on Sydney only means Singapore needs 105 and 106 forwarded from Frankfurt, which is ordinary catch-up between two surviving leaders.</p></details>

The mechanisms so far all answer one question: what does each replica end up holding. There is a second question none of them touches, and it is the one that reaches users.

## 10. Converged and still wrong

Every mechanism so far works toward one goal: all replicas end up holding the same values. Reaching it does not make those values correct, and the gap between the two is where multi-leader systems hurt people.

Convergence is agreement about what was written. An **invariant** is a rule about what was allowed to be written. Checking a rule requires seeing every write it constrains, and the premise of this design is that no leader sees every write at the time it accepts one. So the three invariants below cannot be enforced by any conflict resolution rule, because by the time resolution runs, both writes have already been accepted and acknowledged.

**Uniqueness.** Two users register `jordan` at the same second in two regions. Both leaders check locally, both find it free, both accept. Resolution later picks one row, and the other person received a confirmation for an account they do not have. A random identifier avoids collisions for machine-generated keys and does nothing for a name a human chose.

**Limited stock.** One unit left. Two regions each sell it. Both orders converge into the database, and there is one item.

**Spending.** The ledger model from section 7 preserved both debits, which is strictly better than losing one. It does not stop the account going negative, because each region approved its payment against a balance that did not yet include the other.

The honest way to present this in an interview is that these are not bugs in the replication layer. They are a consequence of accepting writes without coordination, which is the property you chose multi-leader for. The fixes all work by reintroducing a single decision point for the constrained thing, as narrowly as possible.

**Give each record a home.** Assign every record one leader that owns its writes, by a stable property such as the account's region, and route writes for it there. Ownership makes concurrent writes to that record impossible, so the conflict never arises. Users far from home pay the remote latency for those writes and keep local latency for everything else, which is usually the right trade because the constrained records are a small fraction. Moving a record's home must fence the old owner exactly as a failover does, and for exactly the same reason.

**Allocate the right to act.** Rather than coordinating each decision, coordinate in advance and hand each region a budget. Give Sydney 40 of the 100 units and Frankfurt 60, and each region sells from its own allocation with no coordination at all. Nothing oversells, because the allocations are disjoint. The cost is that Sydney can be sold out while Frankfurt has stock, so you rebalance periodically. Spending limits, rate limits and sequence ranges all work this way.

**Coordinate only the constrained step.** Keep the writes local and send the one check that needs global agreement to a single service: a uniqueness registry for usernames, or a conditional write in a strongly consistent store. You pay the round trip once per registration rather than once per write.

> [!IMPORTANT]
> Decide which of your invariants are real before designing around them. "No two users with the same display name" is often a product preference that can be resolved by appending a suffix after the fact. "No two bookings for the same seat" is not. The first does not justify coordination and the second does.

## 11. Incidents

### Two replicas report converged and hold different values

Signal: the same key read from two leaders returns different data, and neither has pending changes.

<details><summary>Cause and fix</summary><p>The resolution rule is not a pure function of the conflicting set, so the two leaders computed different answers from the same inputs, as section 6 describes. The usual causes are a merge that reads a clock or hostname, or a rule that depends on arrival order. Make the rule deterministic over the value set, then force a re-comparison of the affected keys. A delete handled without a tombstone produces the same symptom for a different reason, covered in the same section.</p></details>

### A change is applied to a row that does not exist

Signal: errors referencing a missing parent row, clustered on one replica, during or after a link problem.

<details><summary>Cause and fix</summary><p>A change arrived ahead of the change it depends on, across origins, which per-origin sequence numbers cannot order. Section 4 covers it. Attach the author's progress vector to each change and buffer until the dependency is applied. If the system has been running without this, the replica has already diverged and needs the affected rows reconciled directly.</p></details>

### Siblings accumulate on a small number of keys

Signal: the sibling count per key grows over days and never drops, concentrated on hot records.

<details><summary>Cause and fix</summary><p>Merges are racing each other and producing new concurrent values faster than they collapse, which section 6 identifies as a non-deterministic merge function. Confirm by merging the same pair twice in isolation and comparing the output byte for byte. A deterministic merge converges even when two leaders run it at once.</p></details>

### The site slows down when a failed link recovers

Signal: latency rises sharply at the moment connectivity returns, not while it is broken.

<details><summary>Cause and fix</summary><p>The accumulated backlog arrives as fast as the network allows, on top of live traffic, with conflict resolution on the overlapping records, as section 8 describes. Rate-limit the catch-up stream so recovery is slower and bounded rather than fast and destabilising.</p></details>

### Two accounts exist with the same unique field

Signal: a uniqueness constraint holds on every leader individually and is violated across them.

<details><summary>Cause and fix</summary><p>Both leaders checked locally, found the value free, and accepted, which no resolution rule can undo after the fact. Section 10 covers the options: route the constrained write to an owner, allocate disjoint ranges in advance, or check against a single coordinated registry. Existing duplicates need a product decision, since both users were told they succeeded.</p></details>

### A leader's changes stop arriving and nothing alerts

Signal: discovered later, by a user noticing missing data rather than by monitoring.

<details><summary>Cause and fix</summary><p>Each leader is serving its own traffic normally, so the usual health signals are green, as section 8 notes. The only indicator is a per-origin counter that has stopped advancing. Alert on the staleness of each origin as seen from each leader, which is a matrix rather than a single number.</p></details>

## 12. What this does not solve

**It cannot enforce a rule that spans leaders.** Uniqueness, stock limits and spending limits all need one party to see every write they constrain, and the design's premise is that no party does. Section 10 lists the ways to reintroduce a decision point; none of them is free.

**It does not give you a consistent snapshot.** There is no moment at which the system had one state, and no position you can name that describes it. Reports that must balance need to run against one leader, and will be missing whatever is in flight.

**Resolution cannot recover information the data model discarded.** Two concurrent writes to a balance leave two numbers, and no rule can reconstruct the two debits from them. The repair is in the schema, not in the merge function.

**It does not reduce write volume.** Every leader eventually applies every write, so this buys local latency and availability, not capacity. When write volume is the limit, see [Partitioning and Sharding](02-partitioning-and-sharding.md).

The failure direction is the opposite of synchronous single-leader replication, and it is worth being explicit. Multi-leader **fails open**: during a partition both sides keep accepting writes, so you never lose availability and you accept that reconciliation will have work to do. There is no configuration that makes it fail closed while remaining multi-leader, because refusing writes without a reachable peer is single-leader replication with extra steps.

That choice is sound where a late reconciliation is cheaper than a refused write, which covers document editing, calendars, offline clients and most user-generated content. It is wrong where accepting a write you should have refused cannot be undone: taking payment for stock you do not have, or confirming a seat twice. Choose per dataset, not per system, and route the small constrained part through an owner.

## 13. In an interview

Reach for multi-leader when the question contains a requirement that one writer cannot meet: users on two continents needing local write latency, clients that work offline, or two regions that must keep writing through a link failure. Say which of those applies before describing any mechanism, because the mechanism is only justified by the requirement.

Then be specific about the cost in the same breath. Multi-leader converts a latency and availability problem into a correctness problem, and the work is in the conflict policy, not in the replication. An answer that proposes multi-leader without naming a resolution rule and an invariant strategy has moved the difficulty rather than addressed it.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| How do you detect a conflict? | Version vectors: compare what each writer had seen. | Explain that detection and resolution are separate, and that vectors deliberately answer only the first. |
| What if two users edit the same field? | Last write wins, or keep siblings and merge. | Give the three shapes, including update against delete and racing merges, and require a deterministic merge. |
| Can two regions both sell the last item? | Yes, and convergence does not prevent it. | Offer ownership, pre-allocated budgets, or a single coordinated check, and pick by how costly the wrong answer is. |
| What happens when a partition heals? | The two sides exchange backlogs and reconcile. | Note the load spike at reconnect and rate-limit the catch-up; name per-origin staleness as the only alert that fires. |
| How do you avoid replication loops? | Tag each change with its origin and sequence. | Show the one progress vector serving as dedup filter, loop breaker and resume point. |

The sizing question to expect is the conflict rate, and the useful answer is that it depends on write overlap rather than write volume. Two regions writing heavily to disjoint records conflict never; two regions writing occasionally to one shared record conflict constantly. Ask which records are shared before estimating anything.

## 14. Quick Reference

```text
why                 local write latency across regions · offline clients · merging two live systems
local success       a write is complete on its own leader and pending everywhere else
no global position  each leader's log counts only its own writes; state is a set, not a number
progress vector     {SYD:106, FRA:884} per leader: dedup filter, loop breaker and resume point
change identity     (origin, sequence), fixed for life, never the forwarder's identity
topologies          all-to-all (most paths) · ring (breaks at one node) · star (hub is a dependency)
causal delivery     attach the author's vector; buffer until dependencies applied; bound the buffer
detection           version vectors: neither supersedes the other means concurrent, no clock needed
conflict shapes     update vs update · update vs delete (needs a tombstone) · merge vs merge
merge rule          must be a pure function of the value set, or siblings accumulate forever
last write wins     converges, discards data; fine for snapshots, wrong for events
siblings            keeps information, needs every reader to handle a set
money               store entries and derive the total; do not merge two balances
partition           both sides healthy and diverging; only per-origin staleness shows it
rejoin              exchange by vector, reconcile the overlap, rate-limit or recovery hurts
permanent loss      no promotion to make; vectors let you enumerate exactly what was lost
invariants          uniqueness, stock and spending need an owner, an allocation, or one coordinated check
fail direction      fails open: always available, reconciliation always has work to do
```

## 15. Related Notes

- [Replication](01-replication.md): single-leader mechanics, the four states a write passes through, and the failover this design avoids.
- [Leaderless Replication](05-leaderless-replication.md): removing the leader entirely, and the quorum rules that replace it.
- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): merge rules that converge by construction, for the siblings in section 7.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): the coordination that ownership transfer in section 10 depends on.
- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md): regional placement and the recovery objectives that justify this design.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): why a change identity has to be stable across retries and forwarding.
