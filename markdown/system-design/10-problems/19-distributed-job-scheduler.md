# Distributed Job Scheduler

## Understanding the problem

Meera runs Pune Foods, a tiffin delivery business. At 08:55 she asks for yesterday's order and sales report to start at 09:00 IST. Generating the PDF takes about 20 seconds. The API returns job ID `j1` immediately so she can check progress and download the result. She can also run the report now or schedule it every weekday.

![Meera asks for a Pune Foods order report. The platform accepts job j1, waits until 09:00 IST, and makes the PDF available after the report finishes.](assets/distributed-job-scheduler/00-morning-report.svg)

[Baseline architecture](#3-baseline-architecture) · [Worker recovery](#4-recovering-a-job-when-its-worker-stops) · [Detailed architecture](#9-detailed-regional-architecture) · [Database and key design](#10-database-and-key-design)

## 1. Requirements and scope

### Functional requirements

- Accept immediate, delayed, fixed-time, and recurring jobs. Give each actual run its own job ID.
- Let Meera read job status, download the result, and subscribe to a completion notification. Cancel pending jobs and let a running job stop at a safe point.
- Retry eligible failures within a deadline and attempt limit. Keep exhausted jobs available for an operator to inspect and replay after a fix.
- Keep short, urgent jobs moving when long-running work or a single tenant uses up its capacity.

### Non-functional requirements

| Assumed target | Where to measure |
| --- | --- |
| Accept a job in under 200 ms at p99 | From a valid, in-quota request to a durable receipt. Monthly availability target for create, read, and cancel is 99.9%. |
| Start within 5 s at p99 for confirmed jobs | Measure from the promised due time to the first line of job code. Use acceptance time for immediate jobs. Count jobs still waiting at 5 s as misses. |
| Allow up to 250 ms of clock error | A start can lead the stated time by at most the clock-error budget. |
| Recover from one zone loss within 60 s | Keep acknowledged jobs and count any delayed starts against the start target. |

Work may run again after a failure. Each job type needs a policy for repeated actions such as refunds and emails.

### Clarifying questions

| Ask | Assume here |
| --- | --- |
| Does 09:00 mean a start time or a completed report? | It's the earliest start. Meera expects to open the PDF after its runtime. |
| What if the service misses several runs? | The schedule can skip, run the latest, or catch up within a defined limit. |
| Can today's run start while yesterday's is still active? | The schedule can allow overlap or skip a new run while a previous job is still open. |
| Can every action be repeated? | Generating a PDF is safe to repeat. For a refund, the payment provider must recognize a repeat request, or an operator must resolve the uncertainty. |

### Out of scope

Step dependencies, approval waits, and compensation belong to a workflow engine. Hard real-time deadlines require dedicated capacity and bounded execution under faults. Arbitrary tenant code belongs on a separate execution product with a stronger isolation contract. This scheduler runs registered handlers with known resource and retry requirements.

## 2. Workload sizing

Estimate 100,000 businesses producing about 90 jobs each per day. That gives 9 million new jobs a day, roughly 100/s using 86,400 seconds per day. Assume a 5× sustained peak, 80% submitted through the API, two status reads per job, and one extra attempt for 20% of jobs. A running attempt occupies one execution slot until it finishes.

![A 5× peak turns 100 average jobs per second into 500 peak jobs per second. Retries raise that to 600 attempts per second. At five seconds per attempt the fleet needs about 3,000 busy slots.](assets/distributed-job-scheduler/12-workload-sizing.svg)

| Path | Average | Sustained peak |
| --- | ---: | ---: |
| New jobs | 100/s | 500/s |
| API submissions | 80/s | 400/s |
| Status reads | 200/s | 1,000/s |
| Attempt starts | 120/s | 600/s |

Meera's report takes 20 s. The fleet-wide mean of 5 s includes shorter jobs.

At 2 KB per job, inputs add 18 GB/day. A 1 KB summary per job and 1 KB per attempt give about 140 GB of raw records over seven days. If 1% of jobs write a 1 MB result file, seven days of files add 630 GB.

When 1,000 kitchens request a 09:00 start, about 200 reports must start each second to meet the five-second target. None will finish within those five seconds, so the pool needs almost 1,000 free slots at once. [Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md)

## 3. Baseline architecture

If Meera waits on `GET /report` and her connection drops, she can't tell whether the report ran. Save the job and a submission receipt in a database before replying. A worker can claim the job independently when it has capacity.

![Baseline architecture. Meera uses the job API to submit or read a job. The job database stores the receipt and job row. A report worker polls, claims, and saves the result directly in the database.](assets/distributed-job-scheduler/14-baseline-architecture.svg)

The API looks up a single job by ID. The worker scans for jobs whose start times have arrived. Both read the same database.

### Request flow for Meera's report

![The API commits j1 then returns 202. At 09:00, a worker claims j1 and later commits the result pointer.](assets/distributed-job-scheduler/01-report-claim.svg)

1. The API commits Meera's submission receipt with the job. A retry can read that receipt after a lost HTTP response.
2. A worker with a free slot claims the row in a short transaction. The worker starts generating the PDF after that transaction commits.
3. The worker stores a result pointer. Meera's status request can now return the report.

### Public API

| Request | Result |
| --- | --- |
| `POST /jobs` | Accept a registered type, its input, optional notification subscription, and either `run_at` or `delay_seconds`. Omit both for immediate work. Return `202` and the job ID after commit. |
| `GET /jobs/j1` | Return due time, state, attempt count, and the authorized result reference when present. Read the writer initially so a new job is immediately visible. |
| `POST /jobs/j1/cancel` | Cancel pending work or request a cooperative stop. Repeat calls return the current state. |
| `POST /jobs/j1/replay` | After an operator resolves the failure, create one linked job per replay request key. |
| `POST /schedules` and `PATCH /schedules/s1` | Create or change the calendar rule, time zone, template, and missed-run and overlap policies. Changes apply to occurrences not yet created. |

### Job database, submission keys, and due-time index

Meera sends `report-7` as an idempotency key so she can retry the same submission. PostgreSQL commits the receipt under `(tenant, request_key)` with the job under `(tenant, job_id)`. The receipt stores `j1` and a fingerprint of what she submitted.

If two creates race, the unique receipt key allows one to commit. The other rolls back its proposed job and reads the winning receipt. The same input returns `j1` and its original due time, even for a relative delay. Different input returns `409`. Keep the receipt through the supported retry period.

Workers need a different lookup from the API. They want the earliest eligible jobs. A partial B-tree index contains only `SCHEDULED` rows and orders them by `(available_at, tenant, job_id)`.

![The (pune-foods, report-7) receipt points to j1. At 09:00, the due-time scan includes j1 and stops before j2 at 09:10.](assets/distributed-job-scheduler/02-report-due-index.svg)

A worker selects a batch with `SELECT ... FOR UPDATE SKIP LOCKED`, sets the rows to `RUNNING`, and commits. A concurrent worker can skip a locked row and claim the next one, so ordering is approximate. The scan uses a fixed cutoff from the database clock and the same `state = 'SCHEDULED'` filter as the index. [PostgreSQL row locking](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE), [PostgreSQL partial indexes](https://www.postgresql.org/docs/current/indexes-partial.html), [PostgreSQL database time](https://www.postgresql.org/docs/current/functions-datetime.html)

Store times in UTC and display them in IST for Meera. A retry keeps the original `run_at` and moves `available_at` to the next eligible time.

## 4. Recovering a job when its worker stops

A crash after the baseline claim leaves `j1` permanently running. Give the worker a 10 s lease, the period in which it can renew ownership and commit the result. Each new owner gets a higher token. Renewal cannot extend ownership past the 30 s cap on a report attempt.

![A claims j1 at 09:00:00 and expires at :10. B claims at :12, renews its lease, and commits at :32. A's result at :20 is rejected. In a separate deadline example, a renewal at +25 seconds stops at the +30 second deadline.](assets/distributed-job-scheduler/03-lease-and-deadline.svg)

### Attempt keys and the lease-expiry index

The job row stores owner, lease token, lease expiry, and the two deadlines. The claim transaction adds an attempt record under `(tenant, job_id, attempt_no)` with start time, handler version, and an outcome field. A small process called the reaper finds expired attempts through the partial index on `(lease_until, tenant, job_id)` for running jobs.

![At 09:00:12, j1 points to attempt 2 with token 2 and a lease until 09:00:22. The attempt table retains A's expired attempt alongside B's current attempt.](assets/distributed-job-scheduler/15-job-attempt-keys.svg)

Claiming `j1` updates the job row and inserts B's attempt in one transaction. A status read goes straight to the job row. An attempt-history read uses the shared `(tenant, job_id)` prefix to fetch both attempts.

Renewal, completion, and reaping take the same job-row lock, then read the database clock. A worker write requires `RUNNING`, matching owner and token, and a time earlier than all three limits below.

`min(lease_until, attempt_deadline, job_deadline)`

Every 5 s the worker asks for another 10 s, capped at the earlier deadline. A local watchdog measures elapsed time on a monotonic clock. The reaper records whether the lease or a deadline ended the attempt and applies the retry policy.

The token is a fence because the database checks it when the worker writes. It protects the job result even while A is still running. A and B upload to different immutable keys, `pune-foods/j1/1.pdf` and `pune-foods/j1/2.pdf`. Only the successful guarded commit makes its key visible to Meera. Clean up an unused artifact after its attempt can no longer publish. Authorize access before returning a short-lived download URL. [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md), [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md)

### Cancellation and worker health

Pending work can become `CANCELLED` immediately. For running work the API sets `cancel_requested_at` under the row lock. If success commits first, the client reads the result. If cancellation commits first, the worker cannot publish success.

Renewals return the cancel flag and stop extending the lease. The worker stops at a safe point and acknowledges under its remaining lease, or the reaper finalizes the cancellation at expiry. Run work in a separate process or container when the watchdog needs to terminate it.

A worker heartbeat serves a different purpose. The worker registry uses it to find usable slots and handler versions. Missing heartbeats remove a worker from the available pool. The reaper still checks each job's lease expiry in the database before recovering it.

## 5. Retrying a job with an external effect

Generating the same PDF twice mainly costs compute. Refunding ₹500 twice costs Meera money. The handler, the code that runs the refund job, stores its intent before contacting the payment provider. It sends a stable key so the provider can recognize a repeat during its deduplication window.

![A stores the intent for order 108 before sending a ₹500 refund. The provider may apply it even when A crashes. The next worker reads the intent and either retries with the same protected key, reconciles, or holds the job.](assets/distributed-job-scheduler/07-effect-intent.svg)

### Effect ledger and the idempotency key

The refund service owns a relational effect record keyed by `(pune-foods, refund/order-108)`. Its unique row stores the immutable amount, the first time a call could have been sent, and the provider reference when available. It commits the intent before any provider call. Store a confirmed outcome when one arrives. For an effect in the same local database, the receipt and business update can commit together.

![One refund row is shared by the original and recovery attempts. Its primary key is the business action. The row keeps ₹500, the first possible send time, and the provider reference when known.](assets/distributed-job-scheduler/16-refund-ledger.svg)

Use the business key to look up the row on recovery, even if an operator has created a different job ID. Reuse its recorded provider key and verify that the amount matches. Keep the effect record through the reconciliation and replay windows. Otherwise a replay could treat an unresolved refund as new work.

An open intent after a crash means the call may have happened. Recovery checks the row before it can call the provider again. It reuses the provider key while deduplication still covers the first possible call. After that, it looks up the refund by reference and sets `NEEDS_RECONCILIATION` if the outcome stays unknown.

An empty lookup can race with a paused sender. Before allowing another call, establish that the old sender can no longer act, or have the destination enforce ownership. [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md), [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests)

### Retry and dead-letter policy

| Failure | Action |
| --- | --- |
| Temporary failure before any effect | Retry within both the attempt limit and overall deadline. |
| A rate-limited destination | Respect its retry delay and a shared dependency budget. |
| Ambiguous effect | Follow the effect record and the provider's contract. |
| Permanent failure or exhausted budget | Mark the job `DEAD_LETTERED` and keep the reason for review. |

After failures 1, 2, and 3, pick a random delay from 0–2 s, 0–4 s, or 0–8 s, up to a configured cap. This is full jitter. It spreads retries after a common failure. A dependency's requested delay is a minimum, and the next attempt must fit the job deadline.

Share a retry budget across callers of the same dependency. Four attempts in the scheduler and four in the client library can turn one job into 16 calls.

Retrying changes `available_at` and returns the job to `SCHEDULED`. A dead letter preserves the failure, handler version, and restricted input reference. Replay in small batches after a fix. A replay gets a new job ID and attempt budget. It keeps the same effect key unless the business intent changed. If only the original operator request timed out, reuse its request key to avoid creating a second replay job.

## 6. Converting a weekday rule into jobs

Meera's one-off `j1` is one row. Her calendar rule `s1` can create a new report on each enabled day. Store `0 9 * * MON-FRI`, the zone `Asia/Kolkata`, and a cursor, `next_fire_at`, for the next occurrence. On Monday 7 December 2026, 09:00 IST is 03:30 UTC.

![The schedule cursor advances from Monday to Tuesday while Monday's unique occurrence and its new job j3 commit together.](assets/distributed-job-scheduler/06-weekday-occurrence.svg)

### Schedule and occurrence keys

The materializer turns each due time into a job. It finds enabled schedules through `(next_fire_at, tenant, schedule_id)` and locks the schedule by its primary key `(tenant, schedule_id)`. In one transaction it checks the revision, inserts Monday's occurrence and job, and advances the cursor to Tuesday.

An abort leaves Monday due. After a commit, a rescan of Monday finds the receipt under `(tenant, schedule_id, scheduled_for_utc)` and cannot create another job for that time. Keep occurrence receipts through the recovery window.

Suppose Monday's `j3` is still open on Tuesday because its dependency is down. With the `FORBID` policy, both the next occurrence and an operator replay check the same schedule row.

![Tuesday's occurrence and an operator replay both check schedule s1. While j3 is open, Tuesday is skipped and the replay is rejected.](assets/distributed-job-scheduler/13-overlap.svg)

Creating a job increments `open_jobs`, including a replay linked to that schedule. A guarded terminal transition decrements it once. Retries and unresolved effects keep the job open. Updating the count and deciding whether to admit another job under the same row lock keeps the two paths from racing. Use a consistent lock order whenever an operation touches both schedule and job rows.

The count governs which jobs can be open. After a lease expires, a stale worker can still execute code. A handler that needs strict exclusion at a shared destination needs destination-enforced fencing or a protocol that waits for the earlier execution to stop. Different occurrences have different effect keys, so deduplicating one occurrence cannot enforce exclusion across days.

### Missed runs and calendar changes

A minute-by-minute rule misses 09:00, 09:01, and 09:02 during an outage. The service comes back at 09:02:30.

| Policy | Action on recovery |
| --- | --- |
| `SKIP` | Advance to 09:03. |
| `LATEST` | Create the 09:02 run if it is within its grace period. |
| `CATCH_UP` | Create all three in bounded batches if they fit the age and tenant limits. |

A recovered run retains its original due time, even when it starts late.

Pune Foods uses IST for this rule. If Meera adds a New York kitchen, a 01:30 local rule can occur twice during the autumn clock change. This API chooses the earlier instant. A rule due during a nonexistent spring-forward time skips that occurrence. Store the resolved UTC instant and keep time-zone rules consistent across writers. Recompute only unmaterialized times after a deliberate rules update. [Cron time matching](https://www.man7.org/linux/man-pages/man5/crontab.5.html), [Kubernetes CronJob policies](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/)

## 7. Delivering ready jobs to workers

Thousands of idle slots can generate thousands of database polls per second. Batch and back off first. If those reads still increase start delay, let a smaller scanner fleet find due rows and let workers pull ready references from a broker.

### Outbox publication keys and ready-generation identity

A direct database update followed by a broker publish leaves a gap. A crash between them can leave a `READY` job with no message. When the scanner marks the job ready, it also commits an outbox entry, the record of what to send. Both share a generation, a number incremented each time the row becomes ready. A relay sends the recorded message.

![Before promotion, j1 is SCHEDULED and has no ready publication. After one transaction on its job shard, j1 is READY at generation 1 and pub-1 contains the reference for that generation.](assets/distributed-job-scheduler/04-ready-outbox-commit.svg)

The outbox row is keyed by `(pune-foods, pub-1)`. The job reference inside it is `(pune-foods, j1, READY, 1)`. The relay scans unpublished rows by `(next_publish_at, tenant, publish_id)` and marks them sent after the broker confirms publication.

If the relay crashes after sending but before marking the row, it sends the same reference again. The worker's claim checks `READY` and the message's generation. Once the scanner promotes `j1` to generation 2, a generation-1 reference cannot start it.

A worker acknowledges the message after confirming the lease committed. If it loses the claim response, it leaves the message unacknowledged until it resolves the outcome. A crash after acknowledgment is recoverable from the committed lease.

Broker visibility is how long the message stays hidden from other workers. Since acknowledgment comes before execution, a report can run longer than that timeout. The database lease still governs who can renew or commit the job. [Amazon SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html)

An acknowledged publish can still expire in broker retention. A bounded scan of `READY` jobs ordered by `(next_repair_at, tenant, job_id)` finds references due for repair. Under the job lock, insert a new publication for the same generation and advance the cooldown. If a publication for that generation is still pending, let the relay send it. Cap repair throughput during outages. [Derived Data Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md)

### Job transitions and completion notifications

A retry or a capacity deferral returns a job to the same due-time index. It keeps the original requested time. The two paths differ in whether an attempt was consumed.

![Scheduled jobs become ready and then running. Capacity deferral or retry returns work to scheduled. Running can end in success, a dead letter, cancellation, or a reconciliation hold.](assets/distributed-job-scheduler/10-job-states.svg)

Pending work can be cancelled or expire into `DEAD_LETTERED`. For expiry, scan `(job_deadline, tenant, job_id)` over `SCHEDULED` and `READY` rows with deadlines, then recheck the state under lock.

A reconciliation hold releases the worker slot and stays visible past its execution deadline. A cancellation request stays on the record while the effect is unresolved. The operator records a terminal outcome when the effect is known, or authorizes a retry if the remaining work is safe and still within deadline.

Terminal transitions write a completion event into the outbox for subscribed jobs. Webhook delivery owns its own attempts and deduplicates by `(subscription_id, event_id)`. Job status is readable even while the webhook retries. [Notification Delivery](10-notification-system.md)

### Choosing a due-time data structure

| Design | When it helps | Cost |
| --- | --- | --- |
| Database time index | Delay, cancellation, and audit share a durable row. | Scans and index churn use the writer's capacity. |
| Min-heap | One process frequently asks which timer comes next. | O(log n) inserts and removals. Rebuild from durable rows and wake the scanner if an earlier timer arrives. |
| Redis sorted set | Processes need a shared view ordered by due time. | If derived, recover from durable rows. A Redis pop and a SQL commit are separate operations. [Redis sorted sets](https://redis.io/docs/latest/develop/data-types/sorted-sets/) |
| Hierarchical timing wheel | Many short timers can share a fixed tick. | The tick limits precision, and one crowded slot still costs work proportional to the timers in it. Preserve durable state for recovery. |
| Retained partitioned log | Consumers need to replay work in partition order. | Concurrent completion needs per-message progress tracking before advancing a shared offset. [Kafka consumer groups and offsets](../14-kafka/03-consumer-groups-and-offsets.md) |

## 8. Admitting the 09:00 burst

A pool cannot satisfy a five-second start target by discovering at 09:00 that it needs 1,000 slots. Before confirming a due window, reserve start permits and slots in that window. Use a separate reporting pool so a long video export can't spend those slots.

![With 200 startup slots per second for five seconds and 1,000 report slots free, the pool can reserve exactly 1,000 starts between 09:00:00 and 09:00:05. A further request must use another window or explicitly accept best effort.](assets/distributed-job-scheduler/08-burst-admission.svg)

### Capacity reservation keys and fairness

Each start permit covers one launch in a one-second bucket. It also books a slot through the end of that bucket plus the 30 s attempt cap. That means coverage through +35 s for the last bucket. The 200 starts/s represents measured delivery capacity with workers already warm, after allowing for other bookings and control-path headroom. A later window or explicit best effort gives the 1,001st submission a clear outcome.

Store launch and occupancy counters under `(pool, capacity_shard, second)`. Allocate each shard part of the pool budget. To book `r1` for `j1`, lock the affected seconds in time order, check the limits, and write the reservation. Keep one active reservation per job or occurrence.

For a one-off job, commit the booking, job, and submission receipt together. For recurring work, book ahead by occurrence key and attach the reservation when the materializer creates the job.

Workers use the booked start bucket when claiming the job and keep its capacity away from best-effort work. Cancellation or a schedule edit releases unused reservations once. A future occurrence outside the booking horizon has no confirmed window yet. If an outage causes a job to miss a booked window, release the old reservation, count the miss, and recover the job under backlog limits.

Reserve launches for urgent work and share the rest with weighted turns. A 6:3:1 split in starts fits similar runtimes. When runtimes differ, charge by occupied slot-seconds.

The claim also reserves a tenant slot until the attempt ends or the reaper closes it. If a best-effort job hits the tenant limit, return it to `SCHEDULED` after a random delay without consuming an attempt. Apply tenant and dependency limits when booking confirmed work so it can pass the claim check later.

### Fleet size and backlog recovery

About 3,000 occupied slots at peak need 4,000 provisioned slots at 75% utilization. A node with 20 suitable slots implies about 200 such nodes if the workload is homogeneous. Size CPU, I/O, memory, and GPU pools separately. Use queue age and available slots in addition to depth. Set a warm floor for tightly timed work, and stop claiming new jobs before draining workers.

Five minutes at 600 attempts/s yields about 180,000 attempt-equivalents. With recovery throughput at 900/s and normal arrivals at 600/s, the surplus 300/s clears them in about ten minutes. Scale only within downstream limits. During an outage, cap retries and catch-up independently so they leave some capacity for ordinary work.

### Writer capacity and cost

At 600 attempts/s, promotion, claim, and completion or retry imply about 1,800 job-row updates/s before attempt rows, outbox writes, and index maintenance. Another 500 jobs renewing every 5 s add 100 updates/s. Measure writer latency, due scan efficiency, and write-ahead log volume before sharding.

Use stable tenant-based virtual shards to keep jobs, receipts, and schedules together. If a large tenant needs multiple lanes, route each submission key or schedule to a stable lane. Encode the virtual shard in the job ID. Assign scanner groups to shards to reduce duplicate work. Atomic promotion still handles brief ownership overlap. Partition terminal history by date when deletes interfere with claims. Keep future and running jobs outside those expiry partitions.

Per million new jobs, the example spends roughly 1,700 occupied slot-hours, about 2,200 provisioned at 75%, and adds about 2 GB of inputs, 2.2 GB of summary and attempt records, and 10 GB of artifacts. Add broker operations, replicated storage, and download egress to the bill. Track retry compute and unused reserved capacity separately so an operator can see which policy drives cost.

## 9. Detailed regional architecture

The control plane decides when jobs can start and owns their durable state. The execution plane runs handlers. The database holds schedules, leases, and outcomes. The broker transports ready references. Object storage holds results, and a separate consumer delivers webhooks.

![Detailed regional architecture. The API, due scanner, recurring materializer, and lease reaper write to job shards. The relay publishes committed events to separate ready and terminal broker lanes. Workers claim and renew leases through the database, write PDFs to object storage, and log refund intents in the effect store. The webhook consumer delivers terminal events.](assets/distributed-job-scheduler/05-detailed-architecture.svg)

1. The API commits `j1` and its receipt to the same job shard. The shard holds the 09:00 IST due time and any booked capacity.
2. At 09:00 the due scanner marks generation 1 ready. The relay sends its reference to the report pool's ready lane.
3. A claims `j1`, then stops renewing. The reaper closes attempt 1. At 09:00:12 B claims generation 2 and token 2. A's late result fails the guard.
4. B uploads the PDF and commits its result pointer at 09:00:32. Meera can download it before the terminal event reaches her webhook.

### Zone recovery and regional promotion

Run the API, workers, and scanners across zones. Acknowledge database writes only after a synchronous copy reaches another zone. On writer loss, fence the old writer and promote a replica with those writes. Rebuild ready deliveries from the database. Store the PDF durably across zones too, so the committed result pointer still works.

Synchronous writes add latency and can stall when too few standbys are available. Test recovery against the 60 s target. [PostgreSQL synchronous replication](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION)

In a multi-region extension, keep one writable home per shard. After asynchronous disaster recovery, the new writer may still show an obsolete lease. Give the promoted writer a new epoch, a monotonically increasing ownership version issued by the failover authority. Include that epoch in claim, renewal, and completion checks.

![The promoted region sees j1 with an old lease from epoch 7. It fences the old writer and installs epoch 8. Even if the copied lease has time left, an epoch-7 result is rejected.](assets/distributed-job-scheduler/09-region-epoch.svg)

Fence the old writer before enabling epoch 8. Serialize the epoch change with lease writes at the new writer and reap attempts from older epochs. If the authority cannot establish one owner, pause promotion.

Use the epoch in PDF keys such as `pune-foods/j1/e8/2.pdf`. An attempt number can repeat after restoring older data, and the epoch keeps the object names distinct. Reconcile any external actions lost from the replica's history before replaying jobs. A zero-loss regional guarantee needs synchronous writes across regions, which cost latency and can reduce availability during a partition.

## 10. Database and key design

| Store | Key | What it owns |
| --- | --- | --- |
| PostgreSQL job shard | `(tenant, job_id)` | Job state, current lease, and result reference. Related receipts, attempts, schedules, reservations, and outbox entries commit on the same shard as the transition they support. |
| Refund ledger | `(tenant, effect_key)` | Refund intent and outcome, including across job replays. |
| Object storage | `result_key` | Immutable PDF bytes for one attempt. |

### Looking up Meera's PDF

At 09:00:32, B has committed the result. In this example, the public job ID `v03:j1` encodes virtual shard `v03` and local job ID `j1`. The earlier figures use the shorter form.

![The request's public job ID v03:j1 routes to shard v03. The job row for (pune-foods, j1) is SUCCEEDED and points to pune-foods/j1/2.pdf. Meera reads those bytes through a signed link.](assets/distributed-job-scheduler/17-job-result-lookup.svg)

1. Route to shard `v03` from the public ID. The API derives `pune-foods` from Meera's credentials and uses it in the lookup.
2. Read `(pune-foods, j1)` from the shard's writer. It returns `SUCCEEDED` and the object key that B committed. Only a published result gets a download link.
3. Meera follows the signed link to `pune-foods/j1/2.pdf`. Object storage serves the bytes at that key.

### Routing writes and scanning due jobs

Route submissions by tenant or a stable lane for the request key. Route a recurring job and its reservation by its schedule. That keeps a retry's receipt lookup and the writes it protects on one shard. [PostgreSQL primary and unique keys](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-PRIMARY-KEYS)

Status is a point lookup. Background scans use time first. At 09:00 the scheduled index on `(available_at, tenant, job_id)` finds `j1` before `j2`, which is due at 09:10. Promotion removes `j1` from that index. B's claim adds it to the running index on `(lease_until, tenant, job_id)` so the reaper can find it if B stops renewing. [PostgreSQL partial indexes](https://www.postgresql.org/docs/current/indexes-partial.html)

## 11. Operating and migrating the scheduler

### Finding the stalled step

| Signal | First check |
| --- | --- |
| Overdue `SCHEDULED` rows grow | Clock checks, scanner assignment, due-scan throughput, and writer latency. |
| Unpublished entries age | Relay errors and broker confirmation lag. |
| `READY` rows age while publication stays current | Pool capacity, dependency quotas, or broker retention. Repair old references under a rate budget. |
| Leases expire or watchdogs kill jobs | Worker pauses, drain behavior, renewal latency, and deadline enforcement. |
| Dead letters or reconciliation holds increase | Error fingerprints, handler version, and the effect record before replay. |

Record job ID, attempt, ready generation, worker ID, and handler version in traces. Use bounded dimensions such as pool and region for metrics. Measure handler entry and retain the count and age of jobs still waiting, so a total stop cannot leave the start percentile looking healthy.

### Switching delivery without losing work

A broker migration changes two actors at once. A worker may still try the old direct path while the scanner promotes the same row. First run a shadow scan that compares eligible rows without writing. Put the delivery mode in the claim and promotion transactions so both paths consult the same choice.

![Database pull is the first stage. A shadow scanner compares candidates, then a shard switches atomically to broker delivery. Rollback lets direct workers claim existing READY rows as well as newly due rows.](assets/distributed-job-scheduler/11-migration.svg)

Backfill the state fields and indexes before switching the first shard. Existing leases keep running across the switch. Test both a crash after outbox commit and broker retention loss before expanding.

To move a shard to a different writer, copy its data and stream new writes. Fence the source, apply its final writes, then switch routing. Move the receipts, reservations, occurrence keys, attempts, and outbox entries with the jobs. Moving back after new writes requires another copy and fence.

### Team contracts and access

The scheduler team owns admission, time rules, claim semantics, and incident recovery. Handler teams own resource class, runtime behavior, supported checkpoints, effect keys, and recovery of ambiguous outcomes. Storage and delivery teams own zone durability, artifact access, broker guarantees, and notification delivery. Keep stored handler versions runnable across deploys.

Authorize every client operation against the tenant. Authenticate workers and restrict them to permitted job types and credentials. Validate job inputs, run handlers with resource limits, and audit cancellation, reconciliation, and replay. Restrict access to result objects and dead-letter payloads.

## 12. Scheduler and workflow engine boundaries

A job scheduler owns the execution of individual jobs. A workflow engine also owns the rules and progress that connect a sequence of steps. Both can start work on a schedule, persist work across failures, and use worker leases and retries. Handlers in either system still need idempotency for external effects.

| Decision | Job scheduler | Workflow engine |
| --- | --- | --- |
| What makes work ready? | The job's due time arrives. Capacity determines when a worker can take it. | A step's prerequisites are met, such as a prior step succeeding, a timer firing, or an approval arriving. |
| What survives a restart? | Each job's due time, attempts, status, and result. | The workflow run's completed steps, outputs, pending waits, and progress through its definition. |
| What does recovery repeat? | The failed job, which can resume from a checkpoint if its handler saved one. | The failed step. The engine can reuse the recorded outputs of steps that already succeeded. |

Meera's 09:00 report fits one scheduled job. Once the PDF is saved, the scheduler has done its work. This keeps the data model and operations focused on due times, capacity, and attempts. A handler can perform several actions inside one job. If those actions need separate recovery points or an approval that survives a restart, the application has to store that progress itself.

Generating the PDF, waiting for Meera's approval, and emailing suppliers fits a workflow. The engine keeps the PDF reference and the pending approval while the worker goes back to the pool. If delivery fails after approval, the workflow can retry the send step with the same PDF and approval. That recovery is the gain. The cost is storing and operating per-run state, including how runs already in progress handle a change to the workflow definition.

A workflow engine can dispatch through its own worker queues or submit ready steps to a scheduler. In the second design, the workflow decides when the send is ready, and the scheduler takes care of claiming and running it. [Workflow Engine as a Service](11-workflow-engine-as-a-service.md#how-this-differs-from-a-job-scheduler), [Durable deadlines and external events](17-workflow-engine-hld.md#7-durable-deadlines-and-external-events)

## 13. Check yourself

### Interview variants

For distributed cron, emphasize occurrence identity and missed runs. For delayed reminders, emphasize due-time indexes and burst capacity. For a multi-tenant execution platform, emphasize pool isolation, admission, and retry budgets.

### The late write

A's lease ended at 09:00:10. A finishes at 09:00:20, after B claims `j1`. What can Meera see?

<details><summary>Answer</summary>A may have uploaded its own PDF. It cannot update the result pointer. Meera sees B's PDF only after B commits under the current lease.</details>

### The missing refund response

The refund intent exists for order 108 but the deduplication window closed. A lookup returns empty and the old sender might still act. Can you issue another refund?

<details><summary>Answer</summary>Hold the job. Resolve whether the call was applied and prevent the old sender from issuing a late call before authorizing another refund.</details>

### The 1,001st report

Meera requests one more report in a fully reserved 09:00 window. What can the API promise?

<details><summary>Answer</summary>Offer another window with a reservation. Meera may also opt into best effort, which carries no five-second start promise for 09:00.</details>

### The lost ready message

The broker loses `j1`'s generation-2 message. What does repair send?

<details><summary>Answer</summary>It republishes generation 2 with the same work identity. A generation-1 message stays stale, and a second generation-2 message cannot claim a job that has already moved to RUNNING.</details>

### The approved report fails to send

Meera approves the saved PDF. The email attempt fails and the service restarts. What does the scheduler need to resume the send job? What does the workflow need to remember about the whole run?

<details><summary>Answer</summary>The scheduler needs the send job's input, attempt outcome, and retry time. The workflow keeps the completed report and its PDF reference, Meera's approval, and the unfinished send step. It can retry sending without regenerating the report or asking for approval again.</details>
