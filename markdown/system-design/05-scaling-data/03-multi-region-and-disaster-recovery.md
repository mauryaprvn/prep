# Multi-Region and Disaster Recovery

## 1. The prompt

> "The payment service runs in `us-east-1`: 64 partitions, three replicas each, spread over three availability zones. The business asks two questions. If the region becomes unreachable for four hours, how much data do we lose and how long are we down? And if an operator drops the `payments` table, what undoes it?"

The two questions have different answers, and a design that confuses them fails one of them. Replication copies every write, so it copies the `DROP TABLE` too. Only a backup undoes that. A backup restores slowly, so it is not an answer to a lost region.

Two numbers hold the whole note. The recovery point objective (RPO) is the data the business accepts losing, measured in time. The recovery time objective (RTO) is the downtime it accepts. The payment service targets RPO of 5 seconds and RTO of 15 minutes.

| Section | What it adds | Limit that forces the next section |
|---|---|---|
| 2 | the failure domains, and where each one stops | a zone design does not survive the region |
| 3 | backups and point-in-time recovery | a 20 TB restore takes hours |
| 4 | a warm copy in a second region | the copy is useless until traffic moves to it |
| 5 | the failover procedure | asynchronous replication bounds RPO at the lag |
| 6 | synchronous replication across regions | one more region removes the latency cost |
| 7 | writes in both regions | conflicts, and a uniqueness rule that cannot hold |
| 8 | the rest of the stateful system | a half-failed region is not a failover |
| 9 | degraded modes | a procedure nobody runs does not work |
| 10 | drills | |

## 2. Failure domains

Each layer of isolation costs more than the one below it and covers a larger failure.

![Process, host, rack, availability zone and region, with the mechanism that covers each one](assets/multi-region-and-disaster-recovery/01-failure-domains.svg)

| Domain | Typical cause | Covered by | Cost |
|---|---|---|---|
| Process | a crash, an out-of-memory kill | a restart, another instance | none |
| Host | a dead disk, a bad NIC | a replica on another host | one extra copy |
| Rack | a top-of-rack switch, a power strip | replicas spread over racks | placement rules |
| Availability zone | power, cooling, a flood | replicas in three zones | 1 ms of extra commit latency |
| Region | a control plane failure, a fibre cut, a bad deployment | a copy in another region | 70 ms of distance, and a second fleet |
| Account or provider | a deleted account, a wrong policy | backups held elsewhere | a second toolchain |
| The data itself | `DROP TABLE`, a bad migration, a corrupt page | backups with point-in-time recovery | storage and restore time |

The last two rows are the ones that designs forget. Replication cannot cross them, because replication faithfully copies whatever the leader did.

Three zones inside one region already give a lot. A zone is a separate building with separate power, and the network between zones in one region costs about 1 ms of round trip. The replication note's quorum commit over three zones therefore survives the loss of a zone with no data loss, and with the failover of about 22 seconds that note measures.

> [!IMPORTANT]
> Most of what teams call disaster recovery is the zone layer, and most real outages stop there. Build the zone layer first and prove it. A second region adds cost to every part of the system and pays only for a whole-region failure or a regulatory requirement.

## 3. Backups and point-in-time recovery

An operator means to run `DELETE FROM payments WHERE created_at < '2026-01-01'` and sends `DELETE FROM payments` instead. Three replicas in three zones apply it in milliseconds. A second region applies it a second later.

Point-in-time recovery restores a base backup and then replays the write-ahead log up to a chosen moment.

```text
base backup        nightly, 20 TB
WAL archive        continuous, to object storage in another region
restore target     2026-10-30 14:21:59, one second before the DELETE
```

```ini
# postgresql.conf on the primary
archive_mode = on
archive_command = 'aws s3 cp %p s3://pay-wal/us-east-1/%f'

# postgresql.conf on the restored instance, with recovery.signal present
restore_command      = 'aws s3 cp s3://pay-wal/us-east-1/%f %p'
recovery_target_time = '2026-10-30 14:21:59+00'
```

The arithmetic decides what this protects against.

```text
restore 20 TB at 1 GB/s           ≈ 5.5 h
replay the WAL since that backup    1 to 3 h, on one process
                                  ─────────
RTO from a backup                   7 h or more
RPO from a backup                   the archive interval, so seconds
```

Seven hours is far past the 15 minute RTO, which is the point. A backup is the only answer to a logical error and a poor answer to a lost region. Both mechanisms are needed, for different failures.

Three properties separate a backup that works from one that does not.

- It lives in another account and another region, so the event that destroys the data cannot destroy it. Object lock keeps it immutable for a retention period.
- Somebody restores it on a schedule. A backup nobody restored is a hypothesis.
- The restore test measures time. The number in the plan is the number the last restore took, not the number somebody hoped for.

> [!CAUTION]
> A replica is not a backup, and a snapshot in the same account is only half of one. Ransomware and a wrong `iam:DeleteBucket` both reach anything the production credentials can reach. The backup that saves the company is the one those credentials cannot delete.

## 4. A warm copy in a second region

The zone layer and the backups are in place. A region failure still costs seven hours, so the design needs a copy that is already current.

![One region with three zones and synchronous commit, and a second region that receives the same stream asynchronously](assets/multi-region-and-disaster-recovery/02-zones-and-regions.svg)

The second region runs a continuous asynchronous copy. The primary commits on a quorum of its own zones, and a separate sender ships the same stream to `us-west-2`, which applies it about a second later.

```text
inside us-east-1     synchronous quorum over 3 zones    +1 ms per commit
us-east-1 → us-west-2  asynchronous                      ≈ 1 s behind
```

That lag is the RPO. Section 1 asked for 5 seconds, and a healthy stream at one second meets it. The number to alert on is the worst lag, not the average, because the disaster arrives at an arbitrary moment. Aurora Global Database is the managed form of exactly this shape, with a documented cross-region lag of about one second and an unplanned failover RPO measured in seconds.

Three standby shapes trade cost against RTO.

| Shape | What runs in the second region | RTO |
|---|---|---|
| Cold | nothing; infrastructure defined as code | hours |
| Warm | the data copy, and a small fleet | minutes |
| Hot | the data copy, and a fleet sized for full load | minutes, with no scale-up |

A warm standby is the usual answer. The fleet is small, so the cost is mostly the data copy, and the scale-up happens during the failover. A warm standby needs its own capacity check: a region that has never run the full load may not get the instances when every other customer wants them too.

> [!WARNING]
> A standby that only receives data is not verified. Run real read traffic through it, such as the account statement for a sample of accounts, and compare against the primary. A replica that stopped three weeks ago looks the same from outside as one that is current.

## 5. The failover procedure

The copy is current and the region is unreachable. Nothing in this note moves traffic by itself.

![The ordered steps of a region failover, with the clock against the fifteen minute target](assets/multi-region-and-disaster-recovery/03-failover-steps.svg)

```text
0:00  declare     one named role decides; health checks alone do not promote a region
0:01  fence       stop any writer in us-east-1 that can still reach the data
0:02  promote     us-west-2 ends recovery and opens for writes
0:04  scale       the standby fleet grows to full load
0:08  reroute     DNS or the global load balancer sends traffic west
0:12  verify      a payment is written and read back, end to end
            ────
      RTO ≈ 12 minutes, inside the 15 minute target
```

The declaration is a human decision, and it belongs to one named role. A region failure is ambiguous for several minutes: health checks fail from one vantage point and succeed from another. Automatic promotion on that signal is how a network event becomes two live regions.

Fencing comes before promotion, for the reason section 6 of [Replication](01-replication.md) gives, and the distance makes it harder. The old region can be unreachable from the monitoring system and still reachable from some clients. Three mechanisms apply at this scale.

| Mechanism | What it does |
|---|---|
| A global lease with a term | one region holds the writer role, with a number that only goes up |
| Storage-level fencing | the storage layer rejects writes from the old term, so a stale writer cannot land data |
| Revoked credentials | the old region's database credentials stop working |

The order matters more than the speed of any single step. A promotion before the fence creates two writers for the length of the gap, and every write in that gap needs manual reconciliation later.

Failing back is a separate procedure and needs the same care. The old region returns with a diverged history, so it has to be rebuilt as a follower of the new primary before anything moves back. Plan the return for a quiet window, and treat it as a second planned failover rather than a rollback.

### Check yourself

<details><summary>1. The team automates the whole procedure on a health check from one monitoring region. What happens during a transit provider failure between the monitors and <code>us-east-1</code>?</summary>The monitors see a dead region, so the automation promotes <code>us-west-2</code>. Clients whose paths are unaffected keep writing to <code>us-east-1</code>. Two regions now accept payments for the same accounts, and the reconciliation is manual. Keep the declaration human, and fence before promotion.</details>

<details><summary>2. Why does the DNS step sit at 0:08 rather than 0:01?</summary>Traffic must arrive after the new region can serve it. Sending it earlier produces errors instead of a wait, and clients retry into a region that is not open yet. The TTL also sets a floor on how fast the change spreads, which is why the record carries a short TTL before any incident.</details>

## 6. Synchronous replication across regions

An RPO of zero needs the second region in the commit path. The cost is geography.

![The commit path inside one region and across two regions, with the distance that sets the floor](assets/multi-region-and-disaster-recovery/04-sync-cost.svg)

```text
us-east-1 to us-west-2     ≈ 3,900 km
light in fibre             ≈ 200,000 km/s
round trip floor           ≈ 39 ms, and about 60 to 70 ms in practice
```

No protocol removes that. A commit that took 1 ms inside the region takes about 70 ms across regions, so each connection holds a transaction 70 times longer. The same 60,000 writes a second then need 70 times the concurrency, and the write path stops being a database problem and becomes a connection count problem.

```text
60,000 writes/s × 1 ms    =    60 commits in flight
60,000 writes/s × 70 ms   = 4,200 commits in flight
```

A third region changes the arithmetic. With three regions and a quorum of two, a commit waits for the nearest other region rather than the farthest.

```text
us-east-1 ↔ us-east-2     ≈ 12 ms round trip
us-east-1 ↔ us-west-2     ≈ 70 ms round trip
quorum of 2 of 3          ≈ 12 ms per commit, and survives any one region
60,000 writes/s × 12 ms   =   720 commits in flight
```

Twelve milliseconds is a real cost and a payable one. This is the shape behind Spanner's regional and multi-region configurations, and it explains why those configurations place their voters in nearby regions. The trade is explicit: an RPO of zero costs the round trip to the second-nearest voter on every commit.

| Target | Design | Write cost |
|---|---|---|
| RPO seconds, RTO minutes | async copy to one far region | none |
| RPO zero, regional failure | quorum over three nearby regions | the second-nearest round trip |
| RPO zero, continent failure | quorum over three far regions | 70 ms or more per commit |

> [!IMPORTANT]
> Decide RPO per class of data, not for the whole system. The payment ledger justifies a quorum of nearby regions. The account's display preferences do not, and an asynchronous copy is correct for them. One global setting always overpays for some data and underprotects the rest.

## 7. Writes in both regions

Two regions that both take writes remove the cross-region write latency for every user and introduce the conflicts from section 8 of [Replication](01-replication.md). The design that keeps it workable assigns each account one home region.

![Each account has a home region; writes go there, local reads stay local, and a failover moves the home](assets/multi-region-and-disaster-recovery/05-home-region.svg)

Account 42 is homed in `us-east-1`. Every write for account 42 goes there, whatever region the user reaches first, and a European user pays the round trip on writes alone. Account 88 is homed in `eu-west-1` and pays nothing. Both regions run at full capacity and no account has two writers, so no conflict exists for an account.

Four things decide whether this holds.

- The home region of an account lives in one place that both regions agree on, and a change of home is a small failover with its own fence.
- A write that arrives in the wrong region is forwarded or rejected, never applied locally. One accepted local write recreates the conflict the design was built to avoid.
- Anything global keeps one owner. Unique email addresses, invoice numbers and sequence allocations come from one region, or from a scheme that needs no coordination, such as a UUIDv7 that carries its origin.
- Reads from the non-home region are stale by the cross-region lag. Say which reads accept that, and route the rest home.

DynamoDB global tables take the other route. Every region accepts every write and the service resolves conflicts by last writer wins, which silently drops the loser. That is correct for a user's last-seen timestamp and wrong for a balance. A payment ledger therefore stores immutable payment rows and derives the balance from them.

> [!CAUTION]
> A read-modify-write in two regions produces a lost update however good the replication is. Two regions read a balance of 100000, each subtracts a payment, and each writes its own result. Use an append-only row per payment, or a conditional write on a version, as [Concurrency Control](../06-consistency/02-concurrency-control.md) describes.

## 8. Everything that is not the database

The database copy is the part that gets attention, and it is not the part that fails. A failover fails on whichever stateful thing nobody listed.

| Component | What a second region needs |
|---|---|
| Object storage | cross-region replication, which is asynchronous and needs versioning; S3 Replication Time Control targets 15 minutes for 99.99% of objects |
| Cache | nothing copied, and a plan for a cold start, because an empty cache sends every read to the database |
| Queues and streams | mirrored topics, and a decision about offsets, which do not match between clusters |
| Schedulers and cron | exactly one active region, or every job runs twice |
| Secrets and keys | present in both regions, because a KMS key is regional and a standby cannot decrypt without one |
| Container images | a registry replica, or the new fleet cannot start |
| DNS and certificates | short TTLs set in advance, and certificates valid for both endpoints |
| Feature flags and config | replicated, and readable while the primary region is gone |
| Identity provider | reachable, or nobody can log in to run the failover |

The cold cache is the one that turns a successful failover into an outage. Every read that a 95% hit rate used to absorb now arrives at the database. A database sized for 5% of the read load meets 100% of it. Warm the cache before the traffic moves, or admit traffic in stages, or keep a small amount of cross-region cache replication for the hottest keys.

> [!WARNING]
> The failover runbook must be readable while the primary region is down. A runbook in a wiki hosted in `us-east-1`, behind an identity provider in `us-east-1`, is part of the outage. Keep a copy somewhere else and check it in the drill.

## 9. Degraded modes

A region failover is not the only outcome. Most incidents are partial, and a service that can only run fully or not at all converts every partial failure into a full one.

Decide in advance what each part of the payment service does when the primary region is unreachable.

| Capability | Degraded behaviour | Why |
|---|---|---|
| Read a balance | serve from the standby, and label the age | a stale balance is more useful than an error |
| Read the statement | serve from the standby | the same |
| Take a new payment | accept into a durable queue, confirm as pending | the money movement can wait; the promise cannot be lost |
| Refund | reject with a clear message | a refund against a stale balance is a real loss |
| Settlement batch | pause, and resume after failover | a batch that runs twice is worse than a late batch |

The queue in row three is the part to raise in an interview. A write that cannot reach the ledger can still be made durable in a region that works, as long as every consumer is idempotent, as in [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md). The user sees "pending" rather than an error, and the ledger catches up.

Each degraded mode needs a switch that an operator can throw. Test it, and set its default to the safe side. A mode that only exists in a design document is not a mode.

## 10. Drills

A procedure that nobody has run has no measured RTO, only an estimate. Run it on a schedule.

- Schedule a failover to the second region in business hours, on purpose, with the team present. A yearly one is the minimum; a quarterly one keeps the knowledge current.
- Measure the real RTO and the real RPO, and put those numbers in the plan. Replace any number that came from an estimate.
- Restore a backup to a new instance on a schedule, and compare row counts and checksums against production.
- Rotate who runs the drill, so the procedure survives the departure of its author.
- Write down what went wrong, and fix the procedure before the next one.

The first drill always finds the same class of problem. A secret exists in one region only. A scheduler ran twice. Nobody could reach the identity provider. A capacity request was denied. A certificate did not cover the second endpoint. None of those appear in a design review, and all of them appear in the first fifteen minutes of a real drill.

## 11. Logical and physical

| Logical | Physical |
|---|---|
| RPO | the worst cross-region replication lag at the moment of failure |
| RTO | the measured wall-clock time of the last drill |
| An availability zone | a separate building, about 1 ms away |
| A region | a group of zones with its own control plane, 12 to 70 ms away |
| A warm standby | a current data copy plus a small fleet and a scale-up plan |
| The writer role | one global lease with a term that only increases |
| A home region | a row that says where an account's writes go |
| Point-in-time recovery | a base backup plus the WAL archive up to a chosen second |
| A degraded mode | a tested switch, with a defined default |
| A failover | a human decision, then fence, promote, scale, reroute, verify |

## 12. Incidents

### Both regions accepted payments for the same account

Signal: duplicate or contradictory rows for one account, with timestamps on both sides of the failover.

<details><summary>Cause and fix</summary>Promotion happened before the old region was fenced, or the automation promoted on a monitoring failure, as section 5 describes. Reconciliation is manual. The fix is ordering and a global lease with a term, plus a human declaration.</details>

### The failover worked and the service is still down

Signal: the database in the second region is healthy, and requests fail on something else.

<details><summary>Cause and fix</summary>A stateful dependency that nobody replicated, from the list in section 8. The usual ones are a regional KMS key, a container registry, and an identity provider. Walk the list during the drill, not during the incident.</details>

### The database melts right after the traffic moves

Signal: database CPU at 100% in the new region, cache hit rate near zero, latency far above normal.

<details><summary>Cause and fix</summary>A cold cache, as section 8 describes. Every read that the cache used to absorb reaches the database at once. Admit traffic in stages, warm the hottest keys first, and size the first minutes for the uncached load.</details>

### Replication to the second region stopped weeks ago

Signal: the standby's lag metric is absent rather than high, and nobody noticed.

<details><summary>Cause and fix</summary>The alert watched a value that stopped arriving, so it never fired. Alert on the age of the last applied write, which rises when the stream stops, and run real read traffic through the standby as section 4 requires.</details>

### The restore is still running after six hours

Signal: a recovery from backup is in progress, and the business expected minutes.

<details><summary>Cause and fix</summary>The plan used the backup for the wrong failure. Section 3 gives the arithmetic: a 20 TB restore plus WAL replay is hours. Backups answer logical errors; a warm standby answers a lost region.</details>

### Every scheduled job ran twice after the failover

Signal: duplicate settlement batches, duplicate notifications, double charges.

<details><summary>Cause and fix</summary>The scheduler was active in both regions, as section 8 warns. Give the scheduler the same single-writer rule as the database, under the same lease, and make every job idempotent so a repeat is harmless.</details>

## 13. What this does not solve

- A second region does not undo a logical error. It copies it faithfully, which is what section 3 is for.
- Asynchronous replication cannot give RPO zero. The lag is the exposure, and nothing bounds it.
- Synchronous replication cannot remove the distance. It only moves the cost into every commit.
- Active-active does not remove conflicts. It moves them to a resolution rule the application has to own.
- A failover procedure that has never run does not have an RTO. It has an estimate.
- Nothing here covers a provider-wide control plane failure. That needs a second provider and a second toolchain, which is a different project.

| Situation | Choice |
|---|---|
| The region's health is ambiguous | fail closed: do not promote; a human declares |
| Cross-region lag above the RPO target | fail closed: alert, and treat the standby as unusable until it recovers |
| A write arrives in the wrong region | fail closed: forward it, or reject it; never apply it locally |
| The standby cannot take the full load | fail open: admit traffic in stages, and shed the lowest value first |
| A new payment during the failover | fail open: queue it as pending, with idempotent consumers |
| A refund during the failover | fail closed: reject it rather than act on a stale balance |

## 14. Interview Use

Bring this up when the prompt names money, regulation, or a global user base, and whenever an interviewer asks what happens if a region goes down. State RPO and RTO as numbers before any mechanism, because every later choice follows from them.

| Question | Good answer | What staff adds |
|---|---|---|
| What if a region fails? | promote the standby and move traffic | gives RPO and RTO as numbers, and the order of the steps |
| Multi-region for availability? | zones first, then a second region | states that most outages stop at the zone layer, with the cost of each |
| Active-active? | each account has a home region | names the uniqueness problem and the wrong-region write rule |
| Why not synchronous across regions? | it adds the round trip to every commit | gives the distance floor, and the three-region quorum that fixes it |
| What does a backup protect? | a logical error, not a lost region | gives the restore arithmetic, and immutability in another account |
| How do you avoid split brain? | one writer, with a lease | puts fencing before promotion and keeps the declaration human |
| What else has to move? | caches, queues, secrets, DNS | names the cold cache and the regional key as the usual failures |
| How do you know it works? | we drill it | quotes the RTO of the last drill, not of the plan |

Mistakes that cost points:

- RPO and RTO never stated as numbers
- "We replicate to another region" offered as the answer to a dropped table
- Automatic region failover on a health check, with no human and no fence
- Active-active with no story for uniqueness or conflicts
- A plan that covers only the database

## 15. Quick Reference

```text
§2  domains     process · host · rack · zone (1 ms) · region (12-70 ms) · account · the data
§3  backups     the only undo for a logical error ; another account, immutable, restored on a schedule
§4  standby     async copy ; RPO = worst lag ; warm = small fleet plus a scale-up plan
§5  failover    declare → fence → promote → scale → reroute → verify ; the human declares
§6  sync        70 ms across the country ; 2 of 3 nearby regions ≈ 12 ms for RPO zero
§7  active      one home region per account ; forward wrong-region writes ; one owner for unique values
§8  the rest    cache, queue, scheduler, secrets, registry, DNS, identity ; the cold cache melts it
§9  degraded    read stale, queue the write, reject the refund, pause the batch
§10 drills      the RTO is the one the last drill measured
```

| Distance | Round trip | Use |
|---|---|---|
| Same zone | under 1 ms | replicas inside one failure domain, which is not enough |
| Zone to zone | about 1 ms | the synchronous quorum for a regional service |
| Nearby regions | 10 to 15 ms | a quorum with RPO zero across regions |
| Across a continent | 60 to 70 ms | asynchronous copy only |
| Across an ocean | 70 to 90 ms | asynchronous copy, or a home region per user |

| Availability | Downtime a year | What it needs |
|---|---|---|
| 99.9% | 8.8 h | one region, zone redundancy, manual recovery |
| 99.99% | 52 min | zone redundancy, automatic failover, a drilled procedure |
| 99.999% | 5 min | multi-region writes, and everything in section 8 solved |

| Term | Means |
|---|---|
| RPO | the time span of writes the business accepts losing |
| RTO | the downtime the business accepts |
| Warm standby | a current copy plus a fleet too small for full load |
| Home region | the single region that owns writes for one account |
| Fence | the act that stops the old writer before a new one starts |
| Degraded mode | a reduced service that is defined, tested, and switched on deliberately |

## 16. Related Notes

- [Replication](01-replication.md): the mechanism under every copy here, and the fencing that section 5 scales up.
- [Partitioning and Sharding](02-partitioning-and-sharding.md): the 64 partitions that each need their own copy in the second region.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): the global lease that decides which region writes.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): what makes the queued writes in section 9 safe to replay.
- [Concurrency Control](../06-consistency/02-concurrency-control.md): the conditional write that stops the lost update in section 7.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the cache that starts cold after a failover.
- [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md): the copies that drift while a region is gone.
