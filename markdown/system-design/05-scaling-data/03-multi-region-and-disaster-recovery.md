# Multi-Region and Disaster Recovery

Everything you've built so far lives in `us-east-1`. The database has followers in three availability zones, the writes are durable, failover is automated and tested. By the standards of most production systems that's a good place to be.

Then one morning `us-east-1` has a bad day. Not your database: the region's control plane. You can't launch instances, your load balancers won't reconfigure, and the console won't load. Your service is down and there is no button you can press, because every button is in the region that's broken.

Afterwards someone senior asks two questions that sound like one question and aren't:

1. If a whole region disappears for four hours, how much data do we lose and how long are we down?
2. If an engineer runs `DELETE FROM payments` without the `WHERE` clause, what undoes it?

The answers are completely different mechanisms, and a design that conflates them fails one of them. This note is about both.

## 1. RPO and RTO, the two numbers everything hangs off

Before any mechanism, you need the two numbers that decide which mechanisms are even worth discussing. They sound like consultant vocabulary and they're genuinely useful.

**RPO, recovery point objective: how much data you can afford to lose, measured in time.** An RPO of five seconds means that after a disaster, you accept that up to five seconds of the most recent writes are gone forever.

**RTO, recovery time objective: how long you can afford to be down.** An RTO of fifteen minutes means you're expected to be serving traffic again within fifteen minutes of the disaster starting.

The reason to write these down first is that they're business decisions wearing engineering clothes, and the honest answers vary enormously by data. For a payments ledger, RPO is probably zero and you'll spend real money to get it. For "last seen online" timestamps, losing an hour costs nothing. Teams that pick one RPO for the whole system always overpay for some data and underprotect the rest.

Say your business lands on RPO of five seconds and RTO of fifteen minutes. Hold those; every choice below either meets them or doesn't.

## 2. Where failures actually stop

"The region went down" is one specific failure, and it's far from the most likely. Failures come in a nested hierarchy, and each level needs a different answer and costs roughly ten times the one below.

![Process, host, rack, availability zone and region, with the mechanism that covers each](assets/multi-region-and-disaster-recovery/01-failure-domains.svg)

A **process** crashes, and a restart or another instance covers it. A **host** loses a disk, and a replica on another host covers it. A **rack** loses its top-of-rack switch, and spreading replicas across racks covers it.

An **availability zone** is where this gets interesting. A zone is a physically separate building with its own power and cooling, a few kilometres from its neighbours, connected by dedicated fibre. That proximity matters enormously: the round trip between zones in one region is about a millisecond, which is cheap enough that you can replicate **synchronously** across zones without anyone noticing. So three replicas in three zones gives you zero data loss when a zone fails, and failover in seconds.

A **region** is a different animal, because regions are hundreds or thousands of kilometres apart and the speed of light starts billing you. That's section 5.

Two more levels sit above region and get forgotten in design reviews. Your **account or provider** can fail: a misapplied IAM policy, a billing problem, a deleted bucket. And then there's **the data itself**: a bad migration, a corrupted page, a `DELETE` without a `WHERE`.

Those last two are the ones replication cannot touch, for a reason worth sitting with. **Replication faithfully reproduces whatever the leader did.** It is a machine for copying actions, and a destructive action is an action. Your `DROP TABLE` reaches all three zones in milliseconds and the second region a second later. Every copy you own is now equally destroyed, and you did it faster than a single machine could have.

Here's the calibration worth taking away: most real outages stop at the zone level, and multi-AZ handles them. Build that first, prove it works, and only then spend on a second region. A second region adds cost and complexity to every single component, not just the database.

So before any of that, you need the one thing that protects you from yourself.

## 3. Backups, and why they're a different tool

Point-in-time recovery is the answer to question 2, and it works on a principle unlike everything else in this note: it keeps the *history*, not just the current state.

You take a full backup periodically, say nightly. Between backups you continuously archive the write-ahead log, which is the ordered record of every change. To recover, you restore the last full backup and replay the log forward, stopping at a timestamp you choose, which is one second before the bad command.

```ini
# on the primary: ship every log segment off to object storage as it fills
archive_mode = on
archive_command = 'aws s3 cp %p s3://pay-wal/us-east-1/%f'

# on the machine you're restoring onto
restore_command      = 'aws s3 cp s3://pay-wal/us-east-1/%f %p'
recovery_target_time = '2026-10-29 14:21:59+00'
```

Now do the arithmetic, because it determines what this tool is for:

```text
restore 20 TB from object storage at ~1 GB/s     ≈ 5.5 hours
replay the log from the backup to the target       1 to 3 hours
                                                 ─────────────
total time to recover                              7 hours or more
```

Seven hours against an RTO of fifteen minutes. That gap isn't a failure of your backup strategy, it's the whole point: **backups give you excellent RPO and terrible RTO.** They're the only thing that undoes a logical error, and they're a poor answer to a region failure. You need both tools because you have both problems.

Three properties separate a backup that saves you from one that just consumes storage:

**It lives where your production credentials can't reach it.** A different account, ideally a different provider, with object lock making it immutable for a retention period. Ransomware and a misapplied `DeleteBucket` policy both reach exactly as far as your credentials do. A snapshot sitting in the same account as the thing it's protecting is half a backup.

**Someone restores it on a schedule.** A backup nobody has restored is a hypothesis, not a backup. The failure mode here is specific and common: backups that have been silently writing zero bytes for months, discovered on the day you need them.

**The number in your plan is the number your last restore actually took.** Not an estimate. Restore drills exist to replace guesses with measurements.

Backups cover the destructive-command problem. They don't get you back in fifteen minutes, so for that you need a copy that's already current.

## 4. A warm standby in a second region

Run a second region that continuously receives your changes. The primary commits using a synchronous quorum of its own zones, which costs about a millisecond, and separately streams those same changes to the second region asynchronously.

![One region with a synchronous quorum across three zones, and a second region receiving the same stream asynchronously](assets/multi-region-and-disaster-recovery/02-zones-and-regions.svg)

It has to be asynchronous. Waiting for a 70 ms round trip on every commit is not something your write path will survive, which section 5 shows properly.

That asynchrony is where your RPO comes from, and it's a direct equation: **your RPO is the replication lag at the instant the region fails.** A healthy cross-region stream runs about a second behind, which meets a five-second target comfortably. The number to alert on is the worst lag, not the average, because disasters don't wait for a quiet period. Aurora Global Database is the managed version of exactly this shape, with typical cross-region lag under a second.

How much you run in that second region is a cost dial with three settings:

**Cold.** Nothing running. Your infrastructure is defined as code and you build the region during the disaster. Cheapest, and RTO is hours. Fine for internal tools, not for revenue.

**Warm.** The data copy is live and current, plus a small fleet, maybe 10% of production. You scale up during failover. RTO in minutes. **This is the right default for most systems**, because the expensive part is keeping data current and the compute is cheap to add when you need it.

**Hot.** Full capacity running in both regions all the time. RTO is as fast as you can move traffic, and you're paying double. Justified when the RTO is minutes and you cannot risk a scale-up failing.

One trap in the warm option worth naming: a region that has never run your full load may not be able to get the instances when you ask. Capacity isn't infinite, and a regional failure means every other customer with the same plan is asking for the same instance types at the same moment. Reserve capacity if your RTO depends on getting it.

A second trap is worse because it's silent. A standby that only *receives* data is not verified. Replication can stop and the metric that would have told you can stop reporting at the same time, so nothing fires. Run real read traffic through the standby continuously, even a small sample, and compare answers against the primary. A replica that quietly stopped applying three weeks ago looks identical from the outside to one that's current, right up until you promote it.

Now you have a current copy. Nothing about having it moves traffic to it.

## 5. Why not just replicate synchronously?

If asynchronous replication is what costs you data, why not make the cross-region copy synchronous and get RPO to zero?

Because of the speed of light, and it's worth doing the arithmetic once so you know it's physics and not a vendor limitation.

`us-east-1` to `us-west-2` is about 3,900 km. Light in fibre travels at roughly 200,000 km/s, two thirds of its speed in vacuum. So the one-way minimum is 19.5 ms, and the round trip minimum is **39 ms**. That's with a perfectly straight dedicated fibre and zero equipment in the path. Real measured round trips run 60 to 70 ms because fibre follows terrain and every hop costs something.

No protocol improves this. No vendor improves this.

![What a commit waits for inside one region versus across two, and the in-flight transactions that result](assets/multi-region-and-disaster-recovery/04-sync-cost.svg)

So a commit that took 1 ms now takes 70 ms. Your throughput doesn't just degrade, it changes shape: each transaction holds its connection 70 times longer, so sustaining the same write rate needs 70 times the concurrent transactions. At 60,000 writes a second you go from about 60 in-flight commits to 4,200, and you'll hit connection and lock limits long before the database itself is the problem.

There is a way to get RPO zero across regions, and it's a genuinely clever one: **use three nearby regions and require a quorum of two.** A commit then waits for the *second-nearest* region rather than the farthest one. `us-east-1` to `us-east-2` is about 12 ms, so a quorum of two out of three costs 12 ms per commit and survives the loss of any single region. Twelve milliseconds is a real cost and a payable one. This is the shape behind Spanner's multi-region configurations, and it's why those configurations place their voting replicas in nearby regions rather than spreading them for maximum geographic separation.

So: asynchronous to one far region if seconds of RPO are acceptable, a quorum across three nearby regions if it isn't, and accept that spanning a continent synchronously is not a thing you do to a write path.

With the copy in place, the hard part is the procedure for actually using it.

## 6. Failing over

Nothing here moves traffic automatically, and that's deliberate.

![The ordered steps of a region failover against a fifteen minute target](assets/multi-region-and-disaster-recovery/03-failover-steps.svg)

**A human declares the disaster.** This is the step people try to automate and shouldn't. A region failure is genuinely ambiguous for several minutes: health checks fail from one vantage point and succeed from another, because what's broken might be the path between your monitoring and the region rather than the region itself. Automatic promotion on that signal is precisely how a network partition becomes two live regions writing to the same accounts. One named role makes the call.

**Fence the old region before promoting the new one.** Same principle as section 6 of [Replication](01-replication.md), harder at this distance, because `us-east-1` can be unreachable from your monitoring and perfectly reachable from a subset of customers. You need a global lease with a term that only increases, storage that rejects writes carrying an old term, and credentials that can be revoked. Order matters more than speed here: promote before you fence and every write in that gap needs manual reconciliation.

**Then promote, scale up the fleet, move traffic, and verify.** Verification means writing a real record and reading it back end to end, not checking that a health endpoint returns 200. Traffic moves last, after the region can actually serve it, and the DNS TTL needs to have been short *before* the incident, because lowering it now takes one TTL to propagate.

Twelve minutes of this is a realistic, drilled RTO. Thirty seconds is not.

Failing back afterwards is a separate procedure with the same care. The old region comes back with a diverged history, so it has to be rebuilt as a follower of the new primary before anything returns. Schedule it for a quiet window and treat it as a second planned failover, never a rollback.

## 7. Serving writes from both regions

Everything so far keeps one region authoritative. If your users are spread across continents, that means half of them pay a cross-ocean round trip on every write, and eventually someone asks whether both regions can take writes.

They can, and the mechanism that keeps it sane is to give each record a **home region**.

![Two users in Europe whose accounts are homed in different regions](assets/multi-region-and-disaster-recovery/05-home-region.svg)

Every account has exactly one region that owns its writes. Account 42 is homed in `us-east-1`, so a write for account 42 goes there regardless of which region the user's request lands in first, paying 70 ms. Account 88 is homed in `eu-west-1` and pays nothing. Both regions run at full capacity, and because no account ever has two writers, **no account ever has a conflict**. You get local writes for most users and you never have to resolve a conflicting balance.

Four things decide whether it holds up:

- The home region assignment lives in one place both regions agree on, and changing an account's home is a small failover with its own fencing.
- A write arriving in the wrong region is forwarded or rejected, never applied locally. One accepted local write recreates the exact conflict the design exists to prevent.
- Anything globally unique keeps one owner: usernames, invoice numbers, sequences. Or use identifiers that need no coordination, like a UUID.
- Reads from the non-home region are stale by the replication lag. Decide explicitly which reads tolerate that and route the rest home.

The alternative is true multi-master, where every region accepts every write and conflicts get resolved after the fact. DynamoDB global tables do this with last-writer-wins, which silently discards the loser. That's correct for a "last seen" timestamp and catastrophic for a balance.

> [!CAUTION]
> A read-modify-write in two regions produces a lost update no matter how good the replication is. Both regions read a balance of 100000, each subtracts its own payment, each writes its result, and one payment vanishes. Use append-only rows per transaction, or a conditional write on a version number, as [Concurrency Control](../06-consistency/02-concurrency-control.md) describes.

## 8. Everything that isn't the database

The database gets all the attention in design reviews and it is reliably not the thing that breaks your failover. Walk this list, because the first real drill always finds two or three of them:

- **Object storage.** Cross-region replication is asynchronous and requires versioning. S3's Replication Time Control targets 15 minutes for 99.99% of objects, so your files have a much worse RPO than your database.
- **Caches.** Nothing replicates, and that's usually fine. What isn't fine is the cold start, covered below.
- **Queues and streams.** Topics can be mirrored, but offsets don't match between clusters, so consumers need a story for where to resume.
- **Schedulers and cron.** Exactly one region may be active, or every scheduled job runs twice. Duplicate settlement runs are a genuinely bad day.
- **Secrets and encryption keys.** A KMS key is regional. If your standby can't decrypt the database because the key only exists in the dead region, nothing else matters.
- **Container images.** No registry replica means the fleet you're scaling up can't pull and won't start.
- **DNS and certificates.** Short TTLs set in advance, certificates valid for both endpoints.
- **Your identity provider.** If nobody can log in to run the failover, you don't have a failover.
- **The runbook itself.** A document in a wiki hosted in the failed region, behind an SSO provider in the failed region, is part of the outage.

The cold cache deserves its own paragraph because it's what turns a technically successful failover into a continuing outage. Your database is sized assuming a cache absorbs 95% of reads. Move traffic to a region with an empty cache and 100% of reads hit a database provisioned for 5% of them. It falls over immediately, which looks like the failover failing. Admit traffic in stages, warm the hottest keys before you cut over, or accept that the first few minutes need the database sized for uncached load.

## 9. Running degraded instead of down

A region failover is an all-or-nothing move, and most incidents aren't all-or-nothing. If your service can only run fully or not at all, every partial failure becomes a total one.

So decide in advance, per capability, what the degraded behaviour is. For a payments service:

- **Reading a balance**: serve it from the standby and label it as of a timestamp. A stale balance is more useful than an error page.
- **Taking a payment**: accept it into a durable queue and show the user "pending". The money movement can wait; the promise must not be lost. This works only if every consumer is idempotent, which [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) covers.
- **Issuing a refund**: reject it with a clear message. A refund computed against a stale balance is a real loss, and "try again in an hour" is an acceptable answer.
- **The nightly settlement batch**: pause it. A late batch is recoverable; a batch that ran twice is a reconciliation project.

The pattern is to separate operations that merely need to *eventually* happen from operations that need current state to be correct. The first group can be queued; the second must fail cleanly. Each mode needs a switch an operator can actually throw, tested, defaulting to the safe side.

## 10. Proving any of this works

Everything above is a hypothesis until you run it.

Schedule a real failover to the second region, during business hours, with the team present and customers served. Annually is the minimum. Quarterly keeps the knowledge alive as people change teams. Measure the actual RTO and RPO and replace the numbers in your plan with the measured ones.

Restore a backup to a fresh instance on a schedule and compare row counts and checksums against production. Rotate who runs the drill so the procedure survives its author leaving. Write down what went wrong and fix it before the next one.

The first drill always finds the same class of problem. A secret that only exists in one region. A scheduler that ran twice. An identity provider nobody could reach. A capacity request that got denied. A certificate that didn't cover the second endpoint. None of these show up in a design review, and all of them show up in the first fifteen minutes of a real drill.

That's the actual deliverable of this note: not an architecture, but a number you've measured and can defend.

## 11. In an interview

This comes up whenever the prompt involves money, regulation, or a global user base, and whenever someone asks what happens if a region goes down.

Lead with the two numbers, because every mechanism follows from them:

> "I'd target RPO of five seconds and RTO of fifteen minutes for the ledger. That rules out backup-only recovery, which is hours, and it doesn't require synchronous cross-region replication, which would put 70 ms on every commit. So: multi-AZ synchronous within the region, asynchronous replication to a warm standby in a second region, and a drilled failover procedure."

Things worth volunteering, because most candidates miss them:

- Separate the two problems explicitly. Replication handles a dead region; only backups handle a dropped table. Say this before you're asked.
- Say the failover declaration is human and explain why ambiguity makes automation dangerous.
- Mention fencing before promotion.
- Name something that isn't the database. The cold cache or the regional KMS key both show you've actually done this.
- Quote the RTO from a drill, not from a plan.

The common mistake is proposing active-active multi-region early because it sounds impressive. It multiplies cost across every component and introduces conflict resolution you then have to defend. Multi-AZ plus a warm standby covers the overwhelming majority of real outages, and knowing that is the senior signal.

## 12. Quick Reference

```text
RPO   how much data you can lose, in time   → set by replication lag
RTO   how long you can be down              → set by your drilled procedure

failure domains   process · host · rack · zone (~1 ms) · region (12-70 ms)
                  · account/provider · the data itself
                  replication copies DROP TABLE faithfully; only backups undo it

backups    excellent RPO, terrible RTO (20 TB ≈ 7 h)
           another account · immutable · restored on a schedule
standby    cold (hours) · warm (minutes, the default) · hot (double cost)
           RPO = worst cross-region lag, ~1 s healthy

distance   3,900 km ÷ 200,000 km/s = 39 ms floor, 60-70 ms real
           sync across a continent = 70 ms on every commit
           quorum of 2 of 3 nearby regions ≈ 12 ms, RPO zero

failover   human declares → fence → promote → scale → reroute → verify
active     one home region per record, forward wrong-region writes,
           one owner for anything globally unique

forgotten  object storage · cache (cold start!) · queues · schedulers ·
           KMS keys · registry · DNS TTL · identity provider · the runbook

degraded   read stale and label it · queue the write · reject the refund · pause the batch
```

## 13. Related Notes

- [Replication](01-replication.md): the mechanism underneath every copy here, and the fencing this note scales up.
- [Partitioning and Sharding](02-partitioning-and-sharding.md): the shards that each need their own copy in the second region.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): the lease that decides which region may write.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): what makes the queued writes in section 9 safe to replay.
- [Concurrency Control](../06-consistency/02-concurrency-control.md): the conditional write that prevents the lost update in section 7.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the cache that starts cold after a failover.
