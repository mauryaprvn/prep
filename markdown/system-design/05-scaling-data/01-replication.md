# Replication

Your service runs on one database and it has been completely fine. Backups run nightly, the disk is healthy, and nobody has had to think about it in a year.

Then one of three things happens. The machine dies at 3 a.m. and you discover that "nightly backup" means you just lost up to a day of orders. Or reads grow until the database burns all its CPU serving them and writes start queueing behind. Or someone asks how you'll do a minor version upgrade without a maintenance window, and the honest answer is that you can't.

All three have the same fix: keep more than one copy of the data, on more than one machine. That's replication. It's the foundation under almost everything else in distributed systems, and it introduces a specific family of bugs that this note is mostly about.

## 1. One leader, many followers

The obvious way to keep two copies in sync is to let both machines accept writes. That turns out to be the hardest design in the whole topic, for reasons we'll get to in section 7, so almost nobody starts there.

Instead you nominate one machine as the **leader** (you'll also see "primary" or "master"). Every write goes to the leader. The other machines are **followers** (also "replicas", "standbys", "secondaries"), and they never accept writes from clients. They get their data from the leader and from nowhere else.

The leader sends every change it makes to each follower, and each follower applies those changes in the same order the leader did. Because the order is identical and the starting point was identical, the followers end up in the same state. Order is doing real work in that sentence: if two followers applied the same set of changes in different orders, they'd disagree about a row that was written twice.

This buys you all three things from the opening. If the leader's disk dies, a follower still has the data. If reads are drowning you, followers can serve them. And an upgrade becomes a staged operation: upgrade a follower, promote it, upgrade the old leader.

### How a follower comes into existence

A follower has to start somewhere, and it can't replay the log from the beginning of time because the leader doesn't keep it that long. So bootstrapping is three steps. Take a consistent snapshot of the leader's data files without stopping writes (`pg_basebackup`, MySQL's clone plugin). Record the exact log position that snapshot corresponds to. Then connect, ask for every change from that position onward, and apply them.

The follower replays until it reaches the end of the leader's log, and then it keeps the connection open and consumes changes as they are produced. Nothing distinguishes those two phases. Catching up and keeping up are the same loop running against a log that happens to have an end or not.

That design has a consequence worth stating plainly, because it explains why followers are cheap to build. Replay has to be safe to repeat: a follower that crashes mid-replay restarts from its last flushed position and re-applies records it may already have applied. Physical replication gets this for free, because every data page carries the log position of the last change written to it, so a record at or behind the page's position is skipped. This is the identical machinery a standalone server uses to recover from a crash. A follower is a server deliberately stuck in recovery forever, which is why Postgres calls a read-serving follower a hot standby: it is in recovery, and also answering queries.

The leader has bookkeeping of its own. It must retain log from the oldest position any follower still needs, or a follower that falls behind will ask for bytes that have been recycled and has to be rebuilt from the snapshot step. Postgres tracks this with a **replication slot**, a named marker on the leader holding the oldest position one follower still requires, and the leader will not recycle past it. That fixes the rebuild problem and creates the sharpest edge in single-leader Postgres: a slot belonging to a replica that is never coming back retains log forever, until the leader's disk fills and it stops accepting writes. `max_slot_wal_keep_size` (Postgres 13 and later, default `-1` for unlimited) caps the retention and invalidates the slot instead, trading one replica rebuild for a leader that stays up. Set it.

Information flows back up the connection too. Each follower reports its own position to the leader periodically, which is how the leader can tell you how far behind each one is. That report is load-bearing rather than cosmetic: synchronous replication in section 5 blocks on it, and failover in section 6 chooses a winner by comparing it across candidates.

All of which raises the question this whole note answers: when the leader tells a client "saved", what has actually happened on the other machines? Before we can get there, we need to know what the leader is actually sending.

## 2. What actually gets sent

You have a few options for what to put on the wire, and the choice has consequences that show up much later.

**Send the SQL statement.** The leader forwards `UPDATE accounts SET balance = balance - 25 WHERE id = 42` and the follower runs it. Simple, compact, and subtly broken. Any statement calling `NOW()`, `RANDOM()` or `UUID()` produces a different result on each machine, so the copies silently diverge. Statements with side effects and triggers can diverge too. MySQL supported this for years and it caused enough grief that row-based replication became the default.

**Send the write-ahead log.** Every serious database already writes each change to an append-only log before touching the data files, so it can recover from a crash. That log is an exact, ordered record of every byte that changed, and it's already on disk. So just ship it. The follower replays the log and reaches a byte-identical state. This is **physical replication**, and it's what Postgres streaming replication does.

Physical replication is fast because the follower isn't re-deciding anything, it's applying changes that the leader already computed and validated. The cost is that the log describes changes at the level of disk pages, so both machines must run the same major version and the same page layout. A Postgres 16 follower cannot replay a Postgres 17 leader's WAL.

**Send logical row changes.** Decode the log into a stream of "row X in table Y changed from this to that". This costs more CPU to produce, but it decouples the two sides: different versions, different storage engines, even an entirely different system on the receiving end. This is how you feed a search index or a data warehouse, how you do a major version upgrade with seconds of downtime, and what change data capture tools like Debezium consume.

For keeping replicas of your database, use physical replication; it's the default for good reason. Use logical replication when the receiver isn't an identical copy of the sender. Section 8 of [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) covers what happens to those downstream copies when they drift.

A warning that applies to all three, and it's the most important sentence in this section: **a replica is not a backup.** Replication faithfully copies whatever the leader did, including `DROP TABLE orders`. That statement reaches your replicas in milliseconds and destroys the data there too. Replication protects you from a machine dying. Only a backup protects you from a command.

Now, the actual question: how long does the leader wait for the followers before it answers the client?

## 3. Asynchronous replication, and the window it leaves open

The default almost everywhere is to not wait at all. The leader writes the change to its own log, flushes it to its own disk, tells the client "saved", and separately, on its own schedule, ships the change to followers. That's **asynchronous replication**.

It's fast, because the client's latency doesn't include a network round trip to anyone. It's also resilient in a specific way people undervalue: if a follower is slow, or down, or someone forgot to turn it back on after maintenance, the leader doesn't care. Writes keep working at full speed.

The change doesn't reach a follower instantly, though, and the gap is **replication lag**. It's worth being precise about what you're measuring, because a change passes through four distinct states on its way, and each one means something different.

![One change travelling from the leader's commit to a visible row on the follower, with the four positions Postgres reports](assets/replication/01-wal-path.svg)

In Postgres you can watch all four in `pg_stat_replication`. The leader has **sent** the bytes to the socket; the follower has **written** them to its operating system; the follower has **flushed** them to its disk; the follower has **replayed** them into its data files. Only after that last step can a query on the follower see the row.

The distinction between flushed and replayed is the one that catches people. A follower can hold every byte safely on disk and still answer queries with data from ten seconds ago, because it hasn't applied them yet. When someone quotes you a lag number, ask which one they mean.

Healthy lag on a local network is a few milliseconds. It is not bounded, though, and it blows out exactly when you'd least like it to: during a bulk import, a long-running `VACUUM`, or a network hiccup. One structural reason, specific to Postgres, is that replay is single-threaded. One process applies the log on the follower, so a follower cannot use eight cores to keep up with a leader that used eight cores to generate the work. MySQL applies its relay log with several worker threads and raises that ceiling.

Here's the part that matters. Say account 42 just paid 25.00, the balance went from 100000 to 97500, the customer saw a confirmation, and the leader's host dies before that change ships.

![Commits on the leader, the follower's position behind them, and the commits that exist on only one machine](assets/replication/02-lag-window.svg)

Every change the leader confirmed but hadn't yet shipped exists on exactly one machine, and that machine is gone. You promote a follower, and the balance there still reads 100000. The payment is not pending or queued anywhere; it never existed outside the dead machine. The customer holds a receipt for it.

**The amount of data you can lose equals the replication lag at the instant of failure.** Not the average lag, the worst lag, because failures don't wait for a convenient moment. If lag spikes to 40 seconds during your nightly import, then for that window you're risking 40 seconds of writes.

For a lot of systems that's an acceptable trade and you should say so out loud rather than pretend otherwise. For anything involving money, it isn't. Section 5 closes the window. But first there's a bug waiting in the thing we built replicas for in the first place.

## 4. Reading from a replica, and the bug it creates

Point your read traffic at the followers and the leader is suddenly doing almost no work. This is the single most effective scaling move available to most applications, because most applications read far more than they write.

Then you ship it, and support forwards a complaint. A customer paid 25.00, saw the confirmation, went straight to their account page, and the balance still showed the old 100000. They refreshed a second later and it was correct.

![The customer writes through the leader and reads through a follower a few milliseconds later, getting the balance from before their own payment](assets/replication/03-read-your-writes.svg)

Nothing is broken, which is the maddening part. The write went to the leader. The read went to a follower that hadn't replayed it yet, and that follower returned a perfectly accurate picture of the world as it was a few milliseconds earlier, which happened to be just before the customer's own payment.

This is a **read-your-writes** violation, and it's the first of four guarantees you silently gave up when you added a replica:

- **Read your writes**: after you write something, you can read it back. Broken above.
- **Monotonic reads**: you never see time go backwards. If two consecutive reads hit two different followers, one further behind than the other, a user watches their change appear and then disappear. This one generates furious bug reports.
- **Consistent prefix**: you see causally related writes in the order they happened. Otherwise you can see a reply to a comment that doesn't exist yet.
- **Bounded staleness**: the data you read is at most N seconds old. Without a limit, a badly lagging follower can serve data from last Tuesday with no indication anything is wrong.

A single database gives you all four for free, which is why nobody thinks about them until the day they add a replica.

There are three fixes, and the right choice depends on the read.

**Send the read to the leader.** The simplest thing that works. The catch is that it gives back the capacity you were trying to gain, so apply it surgically: route the handful of reads that immediately follow a write to the leader, and leave everything else on followers. The account page straight after a payment goes to the leader. The transaction history from last March doesn't.

**Carry the write position with the user.** When the leader commits, it knows the exact log position of that commit. Hand that position back to the client, have the client send it with the next read, and have the follower wait until it has replayed past that position before answering.

```sql
-- on the leader, right after the write
SELECT pg_current_wal_lsn();            -- returns e.g. 1A/40, hand this to the client

-- on the follower, before serving that client's next read
CALL pg_wal_replay_wait('1A/40');       -- Postgres 18+, blocks until replay passes it
```

This is precise: you pay the wait only on the one request that actually needs it, and it costs nothing when lag is low. The price is plumbing, since the position has to ride along in a cookie, header or session, and you need a policy for when the wait takes too long. (`pg_wal_replay_wait` is a procedure and must run outside a transaction block, because an open snapshot would block the very replay it's waiting for.)

**Pin the session to one replica.** Route a given user to the same follower for a few minutes. This gets you monotonic reads cheaply, and read-your-writes only as long as the pin holds. It's a decent cheap improvement, not a guarantee.

One thing never to do: add a `sleep(100ms)` after writes and hope. Lag is unbounded, so the sleep is useless precisely when it matters, and it slows down every write that was fine anyway.

> [!CAUTION]
> Never read from a replica when the next write depends on the result. Check a balance on a stale follower, approve a payment based on it, and you've authorized an overdraft the database never saw. Reads that guard a write go to the leader, or take a proper lock.

Replicas now serve reads safely. The data loss window from section 3 is still open, and closing it means changing what "saved" means.

## 5. Synchronous replication, and what it costs

Make the leader wait. Before telling the client "saved", it waits for a follower to confirm it has the change too. Now a confirmed write exists on two machines, and losing one machine loses nothing.

What exactly should it wait for? That's the four-stage path from section 3 again, and Postgres lets you pick your stopping point with `synchronous_commit`:

![Where each synchronous_commit level returns to the client](assets/replication/04-sync-levels.svg)

- `off` doesn't even wait for the leader's own disk flush. You can lose recent commits in a crash of just the leader.
- `local` waits for the leader's disk only. This is asynchronous replication.
- `remote_write` waits for the follower's OS to have the bytes. Survives the follower's process crashing, not its host losing power.
- `on` waits for the follower to flush to disk. **This is the default**, and it's the one that closes the window.
- `remote_apply` waits for the follower to actually apply the change, so a read there will see it. This is the only level that fixes section 4's stale read, and it makes every write pay the replay time.

The cost is a network round trip plus a remote disk flush on every commit: roughly half a millisecond to two milliseconds inside one datacentre. That sounds trivial and mostly is, but notice the second-order effect. Each commit holds its connection open longer, so the number of in-flight transactions rises proportionally, and at high write rates you'll need a bigger connection pool before you need a bigger database.

Now the trap, and it's a good one.

If you configure exactly one synchronous follower, you have built a chain. When that follower's disk stalls, your leader's commits stall with it. You added a replica for availability and made write availability strictly worse than a single machine, because now two machines have to be healthy instead of one.

The fix is to name several candidates and require any one of them:

```ini
# wait for whichever of the three answers first
synchronous_standby_names = 'ANY 1 (follower_a, follower_b, follower_c)'
synchronous_commit = on
```

`ANY 1 (a, b, c)` waits for the fastest. One slow follower is now irrelevant, and you still guarantee every confirmed write is on at least two machines. `FIRST 1 (a, b, c)` instead insists on `a` whenever `a` is connected, which gives you a predictable second copy and reintroduces the stall. Use the quorum form.

Other systems express the identical trade in their own vocabulary. Kafka is the clearest: with replication factor 3 and `min.insync.replicas=2`, a producer using `acks=all` needs two copies before the write counts, and if too many brokers are down the partition refuses writes rather than accept one it might lose. `unclean.leader.election.enable` defaults to `false` to enforce that. MongoDB's `w: "majority"` has been the implicit default since 5.0. MySQL calls it semi-synchronous replication. Redis replicates asynchronously and offers `WAIT`, which only reports after the fact and doesn't make the write durable.

> [!WARNING]
> `synchronous_commit = on` with an empty `synchronous_standby_names` waits for nothing remote. The remote levels quietly degrade to local behaviour. A cluster that lost this setting during a failover looks configured and is running fully asynchronous. Alert on `sync_state` in `pg_stat_replication`, not on what the config file says.

Your writes are durable and your reads scale. The leader is still a single machine, and single machines die.

## 6. Failover, and the two leaders problem

Failover is promoting a follower when the leader dies. Conceptually it's four steps, and each one hides a decision.

**Detect.** Something notices the leader stopped answering. The only knob that really matters is how long you wait before deciding, and it's a genuine dilemma: wait 2 seconds and a brief network blip triggers an unnecessary failover; wait 60 seconds and every real failure costs a minute of downtime. Ten to thirty seconds is the usual compromise, and in an interview you should name a number and say why.

**Elect.** Pick a follower. You want the one with the most data, meaning the highest flushed log position, because every change it's missing is a change that's about to be lost forever.

**Promote.** That follower stops following and starts accepting writes.

**Reroute.** Clients have to find the new leader, through a proxy, a virtual IP, or DNS.

Something outside the database has to run this, because a machine can't reliably diagnose that it is the one that failed. Patroni with etcd is the standard Postgres answer; MySQL has Orchestrator and Group Replication; Kafka has its controller quorum. That coordinator needs to survive failure itself, which is what [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) is about.

Now the interesting failure. The old leader didn't actually die. It lost the network for forty seconds, and it's back.

![A promoted follower taking writes while the old leader returns, still believing it is the leader](assets/replication/05-failover-fencing.svg)

From its own point of view nothing happened. It still thinks it's the leader. It still holds writes it accepted that nobody else has. And some client with a cached connection is still sending it traffic. You now have two machines accepting writes for the same rows, which is **split brain**, and every write either of them takes during this window has to be reconciled by a human afterwards.

Stopping it takes three mechanisms together, and teams routinely implement one and assume they're covered.

**One authoritative record of who the leader is.** A lease in etcd, held by exactly one machine, carrying a **term number** that only ever increases. When B is promoted it takes the lease at term 8; A held term 7.

**Fencing at the data path.** This is the piece people miss, and it's the one that actually saves you. Every write carries the term of the machine that issued it, and whatever sits in front of the data (the proxy, or the storage layer) rejects any write carrying a term older than the one it has seen. A's writes now arrive stamped term 7, the proxy knows about term 8, and it refuses them. The old leader can believe whatever it likes; it can't land data. A token like this is called a **fencing token**, and the property that makes it work is simply that the number never goes backwards.

**Self-demotion.** A machine that can't renew its lease must stop accepting writes *before* the lease expires. The timing has to be deliberate: the old leader has to go read-only before the new one goes writable, or there's a window where both are live. Patroni does this by demoting a primary that loses its etcd key.

What about the writes the old leader took and nobody else has? They can't be merged back; its history diverged from the moment of promotion. Postgres gives the promoted machine a new timeline so the old one can't rejoin by accident, and `pg_rewind` rolls it back to the divergence point and discards them. That's only acceptable because of section 5: with synchronous replication, no client was ever told those writes succeeded.

Which is the point worth carrying: **automatic failover on an asynchronous cluster is a silent data loss machine**, and the amount lost is the lag at that moment. Pick deliberately and write the choice down.

Everything so far funnels every write through one machine, and accepts a window of downtime whenever that machine has to be replaced. Some systems cannot accept either.

## 7. When one leader isn't enough

**Multi-leader replication** means two or more machines accept writes and replicate to each other. It has the worst failure mode in this note and exactly three situations where you need it:

- Writes in two regions, where a cross-region round trip of 70 ms on every write is unacceptable.
- Clients that work offline. A phone editing a calendar with no signal is a leader; your server is another.
- Two systems being merged, where neither can stop taking writes during the migration.

### Getting the changes to each other

Two leaders is the easy case: each one ships its changes to the other, and the arrangement is symmetric. With three or more you have to pick a **topology**. All-to-all has every leader send directly to every other. Circular passes changes around a ring, each node forwarding what it receives. Star routes everything through one designated hub.

Every one of them needs an answer to the same question: what stops a change from circulating forever? A writes a row and sends it to B, B applies it and forwards to C, C forwards to A, and A applies its own write a second time, then forwards it again. The fix is that each change carries the identifier of the leader that originated it along with the leaders that have already applied it, and a leader discards any change whose list already contains itself. MySQL tags transactions with the originating server's UUID and keeps a record of applied transaction identifiers for exactly this reason.

All-to-all is the usual choice. Circular and star need fewer connections, and both have a single point of failure in the data path: one node down breaks the route for everyone behind it, so you are reconfiguring the topology in the middle of an outage. All-to-all avoids that and introduces a subtler problem. Two paths between the same pair of leaders have different latencies, so a change can arrive ahead of another change that causally preceded it, and a replica applies an update to a row before the insert that created it. That is the consistent-prefix violation from section 4 arriving by a different route, and the fix is the same metadata that solves the next problem.

### Detecting that a conflict happened at all

Two leaders accept a write to the same row at the same time, neither knows about the other, and when their logs meet there is no "later" write, only two writes that happened concurrently. Before anything can resolve that, something has to notice it, and noticing is harder than it sounds: a replica receiving a change has to decide whether that change happened after the value it already holds, or alongside it.

Timestamps cannot answer that. A **version vector** can, because it records not when a write happened but what the writer had already seen when it made the write. Each leader keeps a counter of its own writes plus the highest counter it has seen from every other leader, and attaches the whole set to each value it writes.

```text
                      vector on A        vector on B
start                 {A:0, B:0}         {A:0, B:0}
A writes "blue"       {A:1, B:0}         {A:0, B:0}
B writes "green"      {A:1, B:0}         {A:0, B:1}
they exchange         blue  {A:1, B:0}
                      green {A:0, B:1}
```

The comparison rule is: one vector supersedes another when every counter in it is greater than or equal to the other's, and at least one is strictly greater. Compare blue and green and neither qualifies. Blue is ahead on A and behind on B, green the reverse. Neither write saw the other, so they are concurrent, and the system knows it without consulting a clock.

Now run it again with B's change arriving at A first. A applies green, its vector becomes `{A:0, B:1}`, and the write it then makes carries `{A:1, B:1}`. That supersedes green on every counter, so blue is unambiguously the later write and green is discarded with no ambiguity and nobody asked to intervene. The same two writes, the same two values, and a completely different verdict, because the second time around one writer had actually seen the other.

### Resolving it

Whatever rule you pick has one hard requirement: every replica must reach the same answer from the same set of conflicting values, no matter what order they arrive in. Replicas receive changes in different orders, and a rule that depends on arrival order leaves two replicas permanently disagreeing while both believe they are converged.

**Last write wins** satisfies that requirement and is the default most systems offer. Compare timestamps, keep the higher one, discard the other. It converges, it needs no application code, and it loses data silently. In the figure below two payments land on two leaders against the same 100000 balance, one for 25.00 and one for 40.00. Last write wins keeps one balance and throws the other away, so one of those payments is now a row in your ledger that no balance reflects. It also puts your correctness on your clocks: a machine running 200 ms behind loses every race for 200 ms of real time regardless of which write genuinely came first.

![Two leaders each accepting a payment against the same balance, the value last-write-wins discards, and the version vector that keeps both](assets/replication/07-concurrent-writes.svg)

**Keeping both** satisfies it a different way. Store the concurrent values side by side as **siblings**, and hand them to the application on the next read, which merges them and writes back a single value whose vector supersedes both. Convergence holds because storing a set is order-independent; the merge decision is deferred to the one place that knows the semantics. Riak works this way. For a shopping cart the merge is obvious, take the union, and an item you deleted reappearing is a far better outcome than a purchase vanishing.

For a balance there is no merge. Which is why serious financial systems do not store a mutable balance at all: they store immutable rows, one per transaction, and derive the balance by summing them. Immutable rows cannot conflict, so the problem never arises. [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md) covers data types built to merge safely by construction.

### Avoiding it

The best thing to do with a conflict is not have one. Give every record a **home leader**, chosen by hashing something stable about it such as the owning account, and route all writes for that record there regardless of which region the client is in. Two leaders now never write the same row, and there is nothing to merge. Writes are local for users whose home is nearby and a cross-region round trip for everyone else, which is a cost you can see and reason about, unlike a conflict rate you discover later.

This is what most production multi-leader deployments actually do, and it degrades honestly. When a region is unreachable you either fail writes homed there or temporarily accept conflicts, and you decide which in advance rather than during the incident. Genuinely unrestricted multi-leader writes are rare outside offline-first clients, where you have no choice because the client is a leader whether you like it or not.

One constraint survives all of this: **uniqueness cannot hold across two leaders.** Both can accept the same username, and you find out at merge time instead of insert time. Allocate unique values from a single owner, or use identifiers that are unique by construction like a UUID.

Multi-leader keeps the leader and multiplies it. The next design asks what happens if you remove it.

## 8. Leaderless replication and quorums

There's a third design, popularised by Amazon's Dynamo paper and used by Cassandra and Riak. Drop the leader entirely. Any replica accepts any write, and the client decides how many copies constitute success.

Which replicas hold a given key is not arbitrary, and it is not looked up anywhere. It's the consistent hash ring from [Partitioning and Sharding](02-partitioning-and-sharding.md): hash the key to a position, walk clockwise, and the first N distinct nodes you meet own it. That ordered list is the key's **preference list**. Every node computes it independently from its own copy of the ring, which is the reason this design has no directory to consult and no leader to ask. Production rings add a constraint to the walk, skipping nodes that would put two copies in the same rack or availability zone, so that N=3 means three independent failure domains rather than three machines on one switch.

A write then runs like this. The client sends it to any node at all, and that node becomes the **coordinator** for this one request. The coordinator computes the preference list, sends the write to all N replicas, and returns success to the client as soon as W of them acknowledge. Sending to all N while waiting for only W is the whole trick: the stragglers usually receive the write too, just not in time to be counted, so the data is typically on more machines than you promised. A read is the mirror image. The coordinator asks the replicas on the list, waits for R responses, reconciles what came back, and answers.

Three numbers define the behaviour:

- **N**: how many replicas hold each key.
- **W**: how many must acknowledge a write before it counts.
- **R**: how many must answer a read.

The rule that makes it work is **R + W > N**.

![Two quorum settings over three replicas, showing the overlap that guarantees a fresh read and the gap that does not](assets/replication/06-quorum.svg)

The reasoning is pigeonhole arithmetic, and it's worth doing once. With N=3 and W=2, a write lands on two of three replicas. With R=2, a read asks two of three. Two subsets of a three-element set, of size two each, must share at least one member. So the read is guaranteed to touch at least one replica that has the latest write, and by comparing version metadata across the replicas it heard from, it returns the newest. Set R=1 instead and R+W=3, which doesn't exceed N, so the single replica you asked might be the one that missed the write.

### What "the newest" actually means

"Return the newest" hides the most consequential design choice in this model, because the systems disagree about what the version is and what it covers.

Cassandra timestamps every column value rather than every row, and reconciles per cell: for each column independently, keep the value with the highest timestamp. Two concurrent writes touching different columns of the same row therefore both survive, which is usually what you want. Two concurrent writes to the same column resolve by last write wins, with no sibling stored and no notification to anyone. Cassandra has no conflict resolution you can hook into; it has a merge rule, and the rule is cell-level last write wins. That is why an `INSERT` and an `UPDATE` are the same operation there, why a write to a row that does not exist simply creates it, and why clock skew between nodes is a correctness concern rather than a monitoring concern.

Dynamo and Riak attach a version vector, the same construction as section 7, and keep concurrent values as siblings for the application to merge on read. More honest and more work: your client code has to be prepared for a read that returns two answers and a rule for combining them.

Both are defensible. What is not defensible in an interview is saying "the read returns the newest value" without saying which of these you mean, because the first silently discards one of two concurrent writes and the second refuses to.

### Why this is not linearizability

The appeal of the whole design is that there's no failover and no single machine to lose. With N=3, W=2, R=2, any one replica can be down and both reads and writes keep working at full speed, with no promotion, no election, and no downtime window.

What you have not bought is a consistent view, and the interleaving that shows it is small enough to hold in your head. Take N=3, W=2, R=2. A write is in flight: it has landed on replica 1, and replicas 2 and 3 have not got it yet, so the writing client has not received its second acknowledgement and does not know whether the write succeeded. Reader X asks replicas 1 and 2, sees the new value on 1, and returns it. Reader Y, strictly later, asks replicas 2 and 3, sees only the old value on both, and returns that.

Both reads satisfied R=2. Both are correct by the rules. A client has observed the new value and a later client has observed the old one, so from the outside the write un-happened. The overlap argument counts the W replicas that already hold a write against the R replicas a read consults, and `R + W > N` forces those two sets to share a member. A write still in flight has reached fewer than W replicas, so there is no set of W for the read to intersect, and the protocol gives nobody a way to ask whether such a write exists. Add a coordinator that dies after reaching one replica and the write stays in that state indefinitely.

The catch is that a quorum write deliberately leaves one replica behind, so three mechanisms exist to catch it up:

**Hinted handoff.** When the coordinator can't reach replica C, it writes the data anyway on some other node, tagged "this really belongs to C", and delivers it when C comes back. Cassandra keeps these hints for three hours by default and drops them after that, so a replica down for longer comes back genuinely missing data.

**Read repair.** When a read collects different values from different replicas, the coordinator returns the newest and writes it back to the stale ones. Elegant, and it only fixes keys somebody reads. Cold keys stay wrong.

**Anti-entropy.** A background process compares replicas and fixes the differences. Comparing millions of keys directly would be hopeless, so replicas exchange a **Merkle tree**: a tree where each leaf hashes one small key range and each parent hashes its children. Two replicas compare root hashes; if they match, everything below matches and they're done in one comparison. If not, they compare the two children, recurse into whichever subtree differs, and converge on exactly the ranges that disagree, exchanging a logarithmic number of hashes instead of the whole dataset. Cassandra runs this as `nodetool repair`, and a cluster that never runs it accumulates divergence forever.

That last one has a sharp edge. Deletes in these systems are **tombstones**, markers that say "this was deleted", because an absent row and a deleted row look identical during a comparison. Tombstones expire. If a replica misses a delete and repair doesn't run before the tombstone expires, anti-entropy sees one replica with a row and one without, concludes the row is missing, and resurrects deleted data. Run repair inside the tombstone window.

The preference list is also what a **sloppy quorum** bends. When a node on the list is unreachable, the coordinator keeps walking clockwise and counts an acknowledgement from a node that does not own the key at all, which holds the data as a hint for the rightful owner. W is satisfied, the write survives the outage, and the overlap argument is void: the R nodes a later read consults are drawn from the preference list, and one of the W acknowledgements came from outside it. Dynamo did this deliberately, choosing write availability over the guarantee. Cassandra keeps the quorum strict for `QUORUM` writes and uses hints only as extra insurance on top, so its quorum math holds and a write fails when too few owners are up.

> [!WARNING]
> `R + W > N` is a durability and availability property, not a consistency guarantee. It is broken by a sloppy quorum, by concurrent writes, by a read interleaving with a write in progress, and by a coordinator dying mid-write.

So you have a design with no failover window that cannot tell you whether a write happened, and a design that answers that question precisely but needs an external coordinator, three fencing mechanisms and a downtime window to replace its leader. The last model refuses that trade.

## 9. Consensus replication, where election and replication are one protocol

Everything so far has a seam in it. Single-leader replication moves data with one protocol and decides who the leader is with a completely different one, run by something outside the database, which is why section 6 had to spend its length on fencing and split brain. Leaderless replication removes the leader and gives up linearizability to do it. There is a fourth arrangement that closes the seam, and it is what most systems designed after about 2012 actually use.

Replicate the log with a consensus protocol, usually Raft or Multi-Paxos, and let that same protocol choose the leader. A group of replicas, typically three or five, holds one copy of the log each. A leader appends an entry, sends it to the followers, and commits it once a majority have durably stored it, at which point it is irrevocable and can be applied. Replacing a dead leader is not a separate mechanism bolted on top: a follower that stops hearing from the leader stands for election, collects votes from a majority, and the term number it campaigned with is exactly the fencing token from section 6, produced by the protocol instead of by an etcd lease you wired up yourself.

**Commit means majority, so there is no sync-versus-async choice to get wrong.** Section 5 was a decision you had to make and could lose during a failover. Here it is not configurable. A write that was acknowledged is on a majority by definition, so a minority failure loses nothing and a new leader cannot be elected without the committed entries, because any majority that could elect it necessarily contains a replica that has them.

**Split brain is structurally impossible rather than defended against.** Two leaders would need two majorities of the same group in the same term, and two majorities of one set always intersect. The old leader of a partitioned minority can believe whatever it likes and cannot commit anything, because it cannot assemble a majority. Compare the three separate mechanisms section 6 needed.

**The failover window is an election timeout, not an operator decision.** Typically a few hundred milliseconds to a few seconds, and it is per group.

Per group, because these systems do not run one consensus group for the whole database. CockroachDB, TiKV, YugabyteDB and Spanner split the keyspace into ranges or tablets of a few dozen to a few hundred megabytes and give each one its own Raft group with its own leader, scattered across every node in the cluster. A node holds leadership for thousands of groups and follower replicas for thousands more. Losing a node interrupts only the groups it led, each recovering independently in its own election, which is why these clusters fail over in seconds without a human and why they scale horizontally: replication and sharding are the same partitioning. Kafka reached the same place from the other direction, replacing its ZooKeeper dependency with a Raft quorum of controllers, and its per-partition leader with `min.insync.replicas` is the same majority-commit idea in different vocabulary.

The costs are real and you should name them. Every write pays a round trip to a majority, so the slowest member of the majority sets your write latency and placing a group across regions puts the speed of light in your commit path, which is what [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md) is about. Group membership changes are a protocol operation rather than a configuration edit. And a majority is a hard floor: a three-member group survives one failure and no more, which is why five-member groups exist for data that must tolerate two.

[Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) works through the election and log-matching rules themselves.

### Replicating underneath the database instead

Aurora takes a different cut through the same problem: leave the database engine single-leader and move replication below it, into the storage layer. The writer ships only redo log records, not data pages, to six storage nodes spread two per availability zone across three zones. A write commits on a four-of-six quorum, and reads need three of six, so overlap is guaranteed by the same arithmetic as section 8 with the gap closed by the fact that a single writer serialises everything. Losing an entire availability zone plus one more node still leaves a read quorum, and losing any two nodes still leaves a write quorum.

The consequence that matters for design is that the storage volume is shared. Replicas do not replay a log to build their own copy of the data; they read the same pages the writer wrote, with their buffer caches invalidated by redo notifications. So adding a read replica copies no data and takes minutes rather than hours, and promoting one is fast because there is nothing to catch up on. What remains is a short cache-invalidation lag on reads, usually tens of milliseconds, and the same single-writer ceiling you started with. Aurora buys you durability, replica cost and failover time. It does not buy you a second machine that can accept writes.

## 10. What your database already does for you

You won't build most of this. What you need is to place the system in front of you into one of the four models, because the failure modes differ completely and the questions worth asking differ with them.

- **Postgres and MySQL**: single leader, physical replication, asynchronous by default. Failover needs an external tool (Patroni, Orchestrator). You own the sync-versus-async decision, and section 6 is yours to get right.
- **MongoDB**: a replica set that elects its own primary by majority vote, with `w: "majority"` the default write concern since 5.0. Closer to section 9 than to section 6, though the data path is still one primary per set.
- **Cassandra**: leaderless, tunable per query, cell-level last write wins. `QUORUM` and `LOCAL_QUORUM` are the settings you actually choose, and `nodetool repair` is the chore you cannot skip.
- **DynamoDB**: leaderless underneath, exposed as one choice per read. An eventually consistent read asks a single replica; a strongly consistent read costs twice as much and asks enough of them to satisfy the overlap rule.
- **CockroachDB, TiDB, YugabyteDB, Spanner**: per-range Raft groups. No sync-versus-async knob, no fencing to wire up, and a write latency set by the slowest member of each majority.
- **Kafka**: per-partition leaders over an in-sync replica set, with a Raft controller quorum. `min.insync.replicas` plus `acks=all` is the majority-commit idea in Kafka's vocabulary.
- **Managed single-leader services** (RDS Multi-AZ, Cloud SQL): synchronous replication and automatic failover configured for you. Know your provider's RPO and failover time, because they are now your numbers.
- **Aurora**: single writer over a quorum-replicated shared storage volume, so replica lag is cache invalidation rather than log replay.

## 11. In an interview

Replication comes up the moment you draw a database, and the mistake that costs points isn't forgetting it, it's saying "we'll add a read replica" and moving on. The follow-up is always about what the next read sees.

The first move is to name which of the four models you are proposing, because every follow-up depends on it. Single leader asks you about lag and failover. Multi-leader asks you for a conflict rule. Leaderless asks you for N, W and R and what the version metadata is. Consensus asks you where the group members sit and what that does to write latency.

A strong answer names the model, the durability setting, and the consequence, in that order:

> "Single leader with two synchronous followers across availability zones, using a quorum so one slow follower can't stall writes. Reads go to followers, except reads that immediately follow a write, which go to the leader. That costs about a millisecond per write and means we lose nothing if we lose a machine."

Specific things worth volunteering, because they separate a good answer from a strong one:

- Name which lag you mean when you say "a few milliseconds of lag".
- Say the quiet part about async failover: the data loss equals the lag.
- Mention fencing when you mention failover. Most candidates stop at "promote a replica".
- Say "a replica is not a backup" before someone asks you about an accidental `DELETE`.
- If you propose multi-leader or a quorum, state the conflict resolution rule in the same breath, and say whether concurrent writes are discarded or kept.
- If you propose a Raft-replicated store, say that commit means majority and that this removes the sync-versus-async decision rather than answering it. Then say where the group members sit, because that is the write latency.
- Know that a version vector records what the writer had seen, not when it wrote. Candidates who say "vector clocks" without being able to compare two of them get found out.

## 12. Quick Reference

```text
what travels      statements (unsafe) · WAL pages (same version) · logical rows (anything)
the four stages   sent → written → flushed → replayed ; only replayed is visible

async             no wait, fast, data loss window = lag at the moment of failure
sync (on)         waits for a follower's disk flush ; ~0.5-2 ms ; closes the window
ANY 1 (a,b,c)     quorum, so one slow follower cannot stall every commit
remote_apply      also fixes stale reads, pays replay time on every write

read your writes  route to leader · carry the LSN and wait · pin the session (never sleep)
four guarantees   read-your-writes · monotonic reads · consistent prefix · bounded staleness

failover          detect (10-30 s) → elect highest flushed → promote → reroute
split brain       one lease with a term + fencing at the data path + self-demotion
                  async failover = silent data loss equal to the lag

multi-leader      only for multi-region writes, offline clients, migrations
                  topology all-to-all/ring/star ; drop a change that already saw you
                  version vector = what the writer had seen ; neither dominates = concurrent
                  LWW loses data silently · siblings defer the merge · no uniqueness
                  best answer is a home leader per record, so no conflict arises

leaderless        preference list = walk the ring clockwise, first N distinct nodes
                  coordinator sends to all N, counts W ; read asks R, reconciles
                  R + W > N overlaps the read and write sets, for completed writes only
                  Cassandra = per-cell timestamp LWW · Dynamo/Riak = vectors + siblings
                  hinted handoff (3 h default) · read repair (hot keys only) · Merkle repair
                  repair before tombstones expire or deletes come back
                  sloppy quorum trades the overlap guarantee for write availability

consensus         commit = durable on a majority ; election and replication, one protocol
                  term number is the fencing token ; two majorities cannot both exist
                  one Raft group per range, thousands per node, independent failover
                  cost: a majority round trip per write, and 3 members tolerate only 1
```

## 13. Related Notes

- [Partitioning and Sharding](02-partitioning-and-sharding.md): what to do when one machine can't hold the data at all.
- [Multi-Region and Disaster Recovery](03-multi-region-and-disaster-recovery.md): these same choices when the round trip is 70 ms.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): how the coordinator in section 6 decides, and why it needs a quorum of its own.
- [Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): the row versions behind the replica read conflicts in section 4.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): making the retries in section 6 safe to repeat.
- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): merge rules for the siblings in section 7.
