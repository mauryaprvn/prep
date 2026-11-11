# Multi-Region and Disaster Recovery

A database replicated across availability zones can survive a zone failure and still depend on one region. Regional loss needs a copy and serving capacity elsewhere. An accidental `DELETE FROM payments` needs retained history, because live replicas copy the deletion too.

These failures need different recovery mechanisms. Choose the acceptable loss and interruption for each capability, then check that data, compute and operational dependencies can recover within those limits.

## 1. Recovery objectives

Two business requirements constrain the recovery design.

**RPO, recovery point objective: how much data you can afford to lose, measured in time.** An RPO of five seconds means that after a disaster, you accept that up to five seconds of the most recent writes are gone forever.

**RTO, recovery time objective: how long you can afford to be down.** An RTO of fifteen minutes means you're expected to be serving traffic again within fifteen minutes of the disaster starting.

Set objectives per capability and failure model. An acknowledged ledger entry may require zero loss, while activity timestamps can tolerate missing updates. Also distinguish recording a payment request from authorising or settling it: the latter may need current balances and external services.

For the running example, assume the business explicitly accepts up to five seconds of lost recent updates and fifteen minutes of interruption for the service being recovered. Those are illustrative requirements, not recommended defaults for a financial ledger. If acknowledged entries require zero loss, use the synchronous alternative in section 5 or a separately durable authoritative record.

## 2. Where failures actually stop

Identify the failure domain before choosing the copy placement. A mechanism that tolerates one host failure does not automatically tolerate a zone, region, account or operator error.

![Process, host, rack, availability zone and region, with the mechanism that covers each](assets/multi-region-and-disaster-recovery/01-failure-domains.svg)

A **process** crashes, and a restart or another instance covers it. A **host** loses a disk, and a replica on another host covers it. A **rack** loses its top-of-rack switch, and spreading replicas across racks covers it.

An **availability zone** is an isolated location within a region and can contain one or more data centres. Zones have low-latency networking, which can make synchronous replication practical. To survive one zone loss without losing acknowledged writes, place durable copies across zones and enforce safe promotion rules; three machines alone do not establish that guarantee. [AWS regions and zones](https://docs.aws.amazon.com/global-infrastructure/latest/regions/aws-regions-availability-zones.html).

A **region** is a separate geographic area. Cross-region communication usually adds more delay, and a remote standby also needs application capacity and supporting services. Section 5 explains the placement/latency trade-off.

Two more levels sit above region and get forgotten in design reviews. Your **account or provider** can fail: a misapplied IAM policy, a billing problem, a deleted bucket. And then there's **the data itself**: a bad migration, a corrupted page, a `DELETE` without a `WHERE`.

Live replication normally reproduces logical changes. An accidental `DROP TABLE` can therefore reach every live copy. Independent backups, retained object versions or another recoverable history can preserve a state from before the error. Storage corruption is engine-specific: physical checksums and independent copies may detect or repair it rather than reproducing it exactly like a SQL command.

Start with the required fault model. Multi-zone placement may meet a service’s availability objective; regional recovery is an additional requirement with additional costs. A control-plane failure can prevent provisioning without stopping every existing data-plane request, so avoid making recovery depend on launching resources during that failure. [AWS disaster-recovery guidance](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html).

Retained history is required independently of where your live replicas run.

## 3. Backups, and why they're a different tool

**Point-in-time recovery**, or PITR, restores a chosen earlier state from a base backup and subsequent log records. It addresses the deletion case because it retains changes needed to reconstruct history instead of keeping only the latest state.

Take a valid base backup and retain the complete WAL sequence needed to recover from it. To undo a destructive transaction, restore into an isolated instance and stop at a verified point before that transaction. Validate the restored data, then decide how to recover legitimate updates made afterwards. The recovery point does not automatically identify which later operations are safe to replay. [PostgreSQL PITR procedure](https://www.postgresql.org/docs/18/continuous-archiving.html).

For an illustrative restore budget, assume 20 TB must be copied at a sustained 1 GB/s, followed by 1.5 hours of log replay:

```text
copy:    20,000 GB / 1 GB/s = 20,000 s ≈ 5.56 h
replay:                                      1.50 h (assumption)
total:                                       7.06 h
```

This particular path misses the fifteen-minute target. Snapshot-backed restores, parallel copying and smaller datasets can behave differently, so measure your recovery method. A backup’s achievable recovery point depends on the latest safely archived log; a nightly backup alone may expose almost a day of changes. Recovery time depends on provisioning, restore, replay and validation.

Three properties separate a backup that saves you from one that just consumes storage:

**It has independent retention and access controls.** Keep a recovery copy in another account or security boundary, with appropriate immutability and protected encryption keys. The production credential that can delete live data should not also be able to erase all recovery history. A separate provider is an additional cost and operating choice, rather than a universal requirement.

**Someone restores it on a schedule.** Exercise the restore path and validate contents, log continuity and decryption. A successful upload job cannot prove the backup can start a usable database.

**Its recovery estimate comes from a drill.** Record data size, restore throughput, replay volume and validation time. Re-test when those assumptions or the recovery tooling change.

<details><summary>Your standby is one second behind, but every replica received an accidental table deletion. Which recovery objective does that one-second lag help with?</summary><p>It describes potential exposure during failover to the standby. It does not restore the pre-deletion state. Recover from retained history at a verified earlier point, then reconcile later legitimate changes; measure that restore path separately.</p></details>

If measured backup recovery misses the regional interruption target, keep a usable remote copy and sufficient serving capacity ready.

## 4. A warm standby in a second region

For this asynchronous design, the primary uses synchronous replicas across its own zones and streams changes to a remote region without waiting for remote acknowledgement.

![One region with a synchronous quorum across three zones, and a second region receiving the same stream asynchronously](assets/multi-region-and-disaster-recovery/02-zones-and-regions.svg)

Asynchrony removes remote delay from commit latency, but allows the remote copy to miss acknowledged writes. It fits the example only while the exposure remains within the accepted loss target. Synchronous regional replication is a valid alternative when the stronger durability requirement justifies its latency.

RPO is the business objective, not the observed lag. The promoted copy’s missing durable history determines actual loss. Monitor durable receive progress as well as replay progress, and test behaviour when lag exceeds five seconds: alerting alone does not enforce a bound. You may need to block writes, stop acknowledging locally, or accept an explicit exception. A managed option such as Aurora Global Database still needs its documented failover and progress metrics checked. [Aurora Global Database](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-global-database.html).

Standby capacity changes both cost and the work needed during recovery:

**Backup and restore.** Recreate the serving stack and restore the data after the incident. This has low standing compute cost but depends heavily on provisioning and restore time.

**Warm standby.** Run a reduced but functional serving stack with a current data copy. It can handle a defined reduced load immediately; scaling must complete before full traffic arrives. Choose the retained capacity from measured demand and recovery time.

**Hot standby.** Reserve sufficient capacity to serve the recovery load without a scale-up dependency. This costs more continuously, but reduces the work required during failover. It does not eliminate fencing, routing and validation time.

Warm capacity may be unavailable when you request it, especially if other customers are recovering simultaneously. Reserve capacity where supported or keep enough running to meet the minimum service objective. Include reservations and idle infrastructure in the cost comparison.

Continuously test the standby. A canary can write a uniquely identified record through the primary and verify its arrival and visibility remotely. Alert separately on excessive delay and missing telemetry so a stopped metrics pipeline cannot look healthy. Sampled data comparisons can detect other drift, but do not prove that every row is correct.

The copy is useful only if the recovery procedure can make it authoritative and serve traffic.

## 5. Synchronous cross-region replication

A zero-loss requirement changes the acknowledgement rule: a write must reach durable copies outside the region before the client receives success. The placement and promotion policy must preserve that write after the regional failure.

Distance imposes a lower bound on communication time. For an illustrative 3,900 km fibre path at approximately 200,000 km/s, propagation alone takes 19.5 ms one way or 39 ms round trip. Real links also include routing and equipment delays; measure the chosen region pair rather than treating a latency example as a guarantee.

For the figure, assume a 1 ms local commit, a 12 ms quorum path to a nearby region and a 70 ms path to a distant region. These are illustrative complete commit latencies for comparing concurrency; they are not measurements of the named regions.

A protocol cannot remove propagation time from a response that must wait for remote participation. It can pipeline independent operations or batch work to improve throughput.

![What a commit waits for inside one region versus across two, and the in-flight transactions that result](assets/multi-region-and-disaster-recovery/04-sync-cost.svg)

At 60,000 independent commits/s, Little’s law gives about 60 commits in flight at 1 ms, 720 at 12 ms and 4,200 at 70 ms. These counts do not prove a throughput limit. Batching, transaction dependencies, contention and the client model determine whether the system can sustain that concurrency.

For a simple three-region design, place one voter in each region and require two votes. If the leader’s local vote plus a nearby region form the majority, it can commit without waiting for the farthest region. A region loss leaves two voters, but the resulting path may be slower. Verify every required failure case, and use a consensus protocol whose election rules preserve committed entries.

Spanner also uses synchronously replicated Paxos groups, but its actual configurations have specific read/write voters, witnesses and placements. Do not replace those details with the simplified one-voter-per-region example. [Spanner replication](https://docs.cloud.google.com/spanner/docs/replication).

Choose asynchronous replication when the accepted loss and write-availability policy permit it. Choose supported synchronous placement when zero loss is required, and include its measured latency and partition behaviour in the design.

The same acknowledgement choice constrains which region may safely become the next writer.

## 6. Failing over

The asynchronous standby in this example uses an operator-approved regional promotion. A system can automate failover safely if its authority, fencing and health-evaluation rules are sufficient; automation itself is not the failure.

![The ordered steps of a region failover against a fifteen minute target](assets/multi-region-and-disaster-recovery/03-failover-steps.svg)

**Declare recovery under a defined policy.** In this example, an incident commander compares independent signals and accepts the stated exposure before promotion. One failed health check cannot establish that the region is dead; some clients may still reach it. A tested automatic policy needs to handle the same ambiguity and ownership rules.

**Fence the old region before promoting.** Prevent its writer from accepting further operations, including through existing connections. A supported control plane might use expiring ownership with enforced demotion, storage fencing or infrastructure isolation. Recording a new term alone does not revoke old writes; the side-effect path must enforce it. If the required fencing cannot be established, stop rather than create two authorities. [Replication](01-replication.md), section 6, explains this boundary.

**Promote, prepare capacity, verify, then move traffic.** Confirm the candidate’s durable history and accepted loss, promote it, and establish the required capacity. Perform a controlled write/read test before admitting customer traffic, then shift gradually and verify again under load. DNS caches and persistent client connections can delay movement; test their actual behaviour in advance.

The figure allocates twelve minutes as an illustrative recovery budget against a fifteen-minute objective. It is not a measured RTO. A drill must include detection and decision time from the start of disruption, along with fencing, preparation and traffic recovery. Other designs can legitimately recover much faster or slower.

Failback is another controlled ownership transfer. Reconcile the former region’s history and establish it as a current follower before moving writes. Rebuild or rewind where the engine supports that procedure. Returning traffic before its accepted history is current can lose writes made after the original failover.

## 7. Serving writes from both regions

One authoritative region can add remote latency for users elsewhere. If the product needs lower write latency near several user populations, assign independent records to different owners.

A **home region** is the region that owns writes for a record.

![Two users in Europe whose accounts are homed in different regions](assets/multi-region-and-disaster-recovery/05-home-region.svg)

Every account has one region that owns its writes. A European request for account 42, homed in `us-east-1`, is forwarded there; account 88, homed in `eu-west-1`, stays local. The figure assumes 70 ms versus 2 ms request latency to illustrate the routing cost. Enforced single ownership prevents independent regional updates to the same account; ordinary concurrent transactions at that owner still need concurrency control.

Four things decide whether it holds up:

- The home region assignment lives in one place both regions agree on, and changing an account's home is a small failover with its own fencing.
- A write arriving in the wrong region is forwarded or rejected, never applied locally. One accepted local write recreates the exact conflict the design exists to prevent.
- Anything globally unique keeps one owner: usernames, invoice numbers, sequences. Or use identifiers that need no coordination, like a UUID.
- Reads from a non-home copy can be stale. Use its observed progress and a fresh snapshot to decide which reads can use it; route current-state operations home.

Alternatively, a product can accept writes in several regions and coordinate or reconcile them. DynamoDB global tables provide multi-Region eventual consistency (MREC), which asynchronously replicates and resolves concurrent item changes using last writer wins, and multi-Region strong consistency (MRSC), which synchronously replicates before success. Those modes have different restrictions and failure behaviour; check the chosen mode rather than assuming all global tables reconcile asynchronously. [DynamoDB consistency modes](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/V2globaltables_HowItWorks.html).

> [!CAUTION]
> In an asynchronously reconciled multi-writer design, both regions can read the same balance and independently accept incompatible deductions. A version condition evaluated against each region’s local copy does not establish global exclusivity. Append-only entries preserve events but still need a rule for authorising total spend. Use an enforced owner or a suitable globally coordinated operation for that invariant. [DynamoDB concurrency guidance](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/BestPractices_ImplementingVersionControl.html).

## 8. Everything that isn't the database

The application can fail recovery even when the database is ready. Include each required dependency in the recovery path and its own loss/availability objective:

- **Object storage.** Check what is replicated, including versions and deletions. S3 RTC covers 99.9% of newly uploaded objects within 15 minutes; it is not a five-second guarantee for every object. If a database record refers to a receipt or attachment, define how reads behave when that object is not yet present. [S3 Replication Time Control](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-time-control.html).
- **Caches.** Rebuild disposable cache entries from authoritative data. A non-replicated session or deduplication record is not disposable unless losing it is part of the application contract.
- **Queues and streams.** Establish the durability of acknowledged requests and the recovery position of consumers. Mirrored clusters may use different offsets; deduplicate by stable operation IDs and reconcile gaps rather than assuming offsets are interchangeable.
- **Schedulers and cron.** Enforce ownership for jobs that must run once, and make their external effects idempotent. A disabled standby scheduler alone does not fence an isolated primary scheduler.
- **Secrets and encryption keys.** Verify that the standby can decrypt its copy without a failed-region dependency. AWS KMS offers both regional and related multi-Region keys; multi-Region key policies and grants still require management in each region. [AWS KMS multi-Region keys](https://docs.aws.amazon.com/kms/latest/developerguide/multi-region-keys-overview.html).
- **Container images.** Ensure recovery can pull the required versions from a reachable registry or retained image cache.
- **DNS and certificates.** Prepare valid endpoints and certificates, and test DNS, connection-pool and client retry behaviour before an incident.
- **Your identity provider.** If nobody can log in to run the failover, you don't have a failover.
- **The runbook itself.** A document in a wiki hosted in the failed region, behind an SSO provider in the failed region, is part of the outage.

Suppose the cache normally absorbs 95% of reads. An empty cache sends up to 100% to the database, twenty times the previous 5% request fraction, assuming equal read costs. Warm selected keys, coalesce misses and admit traffic gradually. The database must survive the chosen ramp, not merely a health-check request.

## 9. Running degraded instead of down

Recovery can restore some capabilities before others. Define a degraded service state instead of assuming every operation can resume together.

So decide in advance, per capability, what the degraded behaviour is. For a payments service:

- **Reading a balance**: serve an explicitly dated, non-authoritative snapshot if the product permits it. Prevent that response from authorising spending.
- **Recording a payment request**: acknowledge “pending” only after a stable request ID and the obligation to process it reach storage that meets the required failure model. If the surviving queue cannot provide that durability, reject the request. Idempotency prevents duplicate effects during replay but cannot restore a lost request.
- **Issuing a refund**: reject it with a clear message. A refund computed against a stale balance is a real loss, and "try again in an hour" is an acceptable answer.
- **The nightly settlement batch**: pause it. A late batch is recoverable; a batch that ran twice is a reconciliation project.

A queued operation needs durable intent, a consumer that can retry safely and a defined final outcome. An operation requiring unavailable current state must wait or fail explicitly. Put each degraded mode behind an exercised control and make its user-visible promise precise.

## 10. Proving any of this works

Measure recovery with controlled exercises that preserve the chosen safety constraints.

Schedule failover exercises at a frequency appropriate to the service’s risk and rate of change. Establish scope, abort conditions and monitoring before starting. Measure the recovered data point and time to restore each required capability; a basic health endpoint does not establish either.

Restore backups into isolated instances and validate them against a known checkpoint or test dataset. Comparing an old restore directly to a changing production table produces expected differences. Rotate operators and update the procedure after each exercise.

Test missing secrets, cold caches, scheduler ownership and denied scale-up requests deliberately. Record detection time, decision time, actual missing history, throughput after cutover and the ability to fail back. These observations determine whether the next plan is credible.

<details><summary>The business requires zero loss of acknowledged ledger entries, but the only remote copy is two seconds behind. Is it enough to alert when lag passes five seconds?</summary><p>No. The design already allows acknowledged entries to exist only in the region that may fail. Alerting observes the exposure; it does not close it. Change the acknowledgement rule to require suitable remote durability, retain an independent authoritative record that meets the requirement, or obtain an explicit change to the business objective.</p></details>

## 11. In an interview

Ask which failure must be tolerated, what an acknowledgement promises, and which capabilities must recover first. A five-second loss target for disposable updates and a zero-loss ledger requirement imply different acknowledgement rules.

For the running asynchronous example, justify a reduced standby only if its current capacity plus a tested ramp can restore the required service within fifteen minutes. The platform team owns fencing and promotion, application owners verify retries and degraded modes, and the incident commander owns the manual declaration in this runbook. Define who can halt the cutover when history or capacity checks fail.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What are RPO and RTO? | Accepted loss and accepted interruption. | Separate business targets from measured exposure and per-capability recovery results. |
| What if a region is unreachable? | Promote a suitable copy after fencing the old owner. | Distinguish network isolation from region loss and identify the actual fencing enforcement point. |
| Can both regions accept writes? | Use home ownership or a supported coordinated/reconciled mode. | State the invariant, conditional-write scope and behaviour when regions cannot communicate. |
| Why keep backups? | Live copies reproduce destructive changes. | Protect retained history and keys, test restoration and reconcile legitimate later writes. |

Compare warm and hot capacity using standing compute, data replication, cross-region transfer and drill/operations costs. The cheaper option is acceptable only if it meets the capacity and recovery objective under the planned failure. Do not add a second region solely to improve an architecture diagram; add it when the fault model or locality requirement justifies the cost.

## 12. Quick Reference

```text
RPO               business objective for accepted data loss
RTO               business objective for service interruption
actual exposure   acknowledged history missing from the recovery copy
failure domains   process → host/rack → zone → region; account and logical error also matter
history           backups/retained versions + tested restore; independent of live replication
standby           retained capacity determines immediate service and scale-up dependence
async             avoids remote commit wait; lag can violate the accepted loss objective
sync              remote durable participation; placement controls latency and failure tolerance
concurrency       rate × latency = average in flight; not a throughput benchmark
failover          detect/declare → fence → promote → prepare → verify → reroute → verify
home ownership    route writes to one owner; fence ownership transfers
multi-writer      local version checks do not enforce an asynchronous global invariant
dependencies      objects · queues · schedulers · keys · registry · routing · access
pending request   durable intent + stable ID + retry-safe processing + final outcome
drills            measure each capability; include detection, decision, validation and failback
```

## 13. Related Notes

- [Replication](01-replication.md): the mechanism underneath every copy here, and the fencing this note scales up.
- [Partitioning and Sharding](02-partitioning-and-sharding.md): the shards that each need their own copy in the second region.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md): the lease that decides which region may write.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): what makes the queued writes in section 9 safe to replay.
- [Concurrency Control](../06-consistency/02-concurrency-control.md): transaction and conditional-update rules at an authoritative writer; section 7 explains their regional scope.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the cache that starts cold after a failover.
