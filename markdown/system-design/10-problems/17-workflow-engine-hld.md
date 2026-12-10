# Workflow Engine as a Service

## Understanding the problem

A team in Pune asks ClusterService to create Kubernetes cluster `c123` in Mumbai. It gets `202 Accepted` and a request ID it can check while capacity, networking, and the control plane come up. A workflow engine records which steps succeeded and decides what can run next. If a worker restarts during provisioning, the engine can continue from the recorded progress. [OCI asynchronous work requests](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/workrequests.htm)

![A request creates cluster c123 in CREATING, proceeds through capacity, network, control plane, node pools and health checks, and ends with c123 ACTIVE or a failure with a reason.](assets/workflow-engine-hld/25-cluster-request.svg)

## 1. Requirements and scope

### Functional requirements

- Publish versions of a plan. A run is one execution of that plan. It can take different branches, run steps in parallel, and wait for the required branches to finish.
- Start a run, retry a lost start response without creating a second run, and read its status and history by ID. Operators can search recent runs by team, status, and time.
- Let a team's workers request work, report progress, and submit results. Retry eligible failures within a budget. Report an uncertain result when the engine cannot safely repeat an operation.
- Start recurring runs and let an active run wait for a deadline, a provider result, or an approval. Accept a cancellation request and run any required cleanup.

### Non-functional requirements

- Assume p99 below 200 ms from receipt of a valid engine start request to durable acknowledgement within the home region. The cluster creation API has a separate acknowledgement. Provider completion is measured separately from both.
- Assume p99 below 2 s from a step becoming eligible to assignment, when compatible workers have free slots and the tenant is within quota. Target p99 below 5 s from a deadline becoming due to recording that it fired. Measure worker shortages and overdue waits separately.
- Target 99.95% monthly availability for start and by-ID status in the home region, including loss of one availability zone. An acknowledged start, result, or approval survives that zone loss. Region loss is a separate recovery decision.
- By-ID reads reflect committed progress. Search may lag by up to 30 s in normal operation. Keep 30 days of completed-run history available and retain active-run history until the run ends. Limit access to approved team identities and constrain how much work each team can submit.

### Out-of-scope responsibilities

- ClusterService owns decisions about valid cluster configurations, provider permissions, and which resources may be deleted. The engine owns when a step is eligible and which result can advance the run.
- Teams host their own workers. Hosting arbitrary team code would require a separate isolation, secrets, and resource management model.
- The first design uses plans whose steps and decisions the engine can interpret. Supporting general-purpose workflow code adds compatibility requirements for replay. A visual editor adds an authoring product to the same execution problem.
- One region owns a run at a time. Simultaneous writes in multiple regions would require coordination on every decision about the run. Add regional recovery if the product has a recovery target that requires it.

### Clarifying questions

| Question | Why the answer changes the design |
| --- | --- |
| Can the provider confirm which resource a timed-out request created? | That determines which steps can retry automatically and which need operator review. |
| How long can a run wait, and how many branches can it start at once? | An approval can keep a run open for days. Thousands of branch results can arrive in seconds. They stress different parts of the service. |
| When an approval reaches the engine near its deadline, which timestamp decides? | A deadline based on recorded acceptance has different outcomes from one based on the sender's timestamp. |
| Can an operator recover a failed run, and for how long? | Recovery extends the time the original definition, worker contract, and result records must remain usable. |
| How long can progress stop during a regional outage? How many acknowledged changes can be lost? | These determine whether restoration from backups is sufficient or whether progress must be copied continuously across regions. |

## 2. Back-of-the-envelope sizing

Assume 1,000 teams average 1,000 runs per day across provisioning, maintenance, and other internal automation. That gives 1 million runs per day across the platform. The Mumbai example is one type of run in that mix. For a first pass, assume a run stays open for an hour, executes eight worker steps including branches, and records about 30 small events at 1 KB each. Start with a peak three times the daily average for clustered deployments and scheduled work. Check the assumption against the busiest start and completion intervals independently. [Back-of-the-envelope estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Number sense for scale](../00-estimation/02-number-sense-for-scale.md)

| Quantity | Derivation | Design use |
| --- | --- | --- |
| Starts | `1M ÷ 100,000 s ≈ 10/s` average, `≈ 30/s` peak. With `86,400 s`, use `11.6/s` average and `35/s` peak. | Start admission and acceptance load |
| Open runs | `1M / 24 h × 1 h ≈ 42,000` at the mean arrival rate | Number of executions that can hold unfinished state |
| Worker steps | `11.6 runs/s × 8 ≈ 93 steps/s` average, about `280/s` at a sustained peak with the same mix | Dispatch and result reporting before retries |
| History | `1M × 30 × 1 KB = 30 GB/day`, about `900 GB` for 30 days | Retention before indexes, replicas, or large payloads |

If the average run waits four hours, about 167,000 runs are open at the same arrival rate. Assignments per second stay the same if the number of steps stays the same. If 50,000 runs receive an approval at 09:00 and each enables four branches, the service has 200,000 new eligible steps even if nobody starts a run at 09:00. Size the normal path from the first estimate and the recovery and burst paths from outstanding work and the desired drain time.

## 3. Baseline execution

A **definition** lists the steps and which result enables each next step. A worker performs an **activity**, one instance of a definition step. A **queue** is a named group of eligible activities that workers poll. The baseline uses the preinstalled definition `create_cluster:v17`, an engine API, one replicated relational database, and ClusterService workers. A **namespace** is the team boundary for authorization and workload accounting. ClusterService uses `cluster-vending-prod`.

![ClusterService starts or reads a run through the engine. Workers request eligible activities and submit results through the same engine. The engine stores definitions and run progress in PostgreSQL. Workers call provider APIs.](assets/workflow-engine-hld/26-baseline.svg)

### Public interface

| Operation | Contract |
| --- | --- |
| `StartWorkflow(namespace, workflow_id, start_key, definition, input)` | Returns the run ID and resolved definition version after commit. Repeating the same request returns its original receipt. Reusing its key with a different request returns a conflict. |
| `DescribeRun(namespace, run_id)` | Reads current state and the reason progress is paused from the authoritative database. |
| `GetHistory(namespace, run_id, after_event_id, limit)` | Reads events after an exclusive cursor, in increasing event order. |
| `PollTask(namespace, queue)`, `ReportOutcome(task_token, outcome)` | A worker requests an eligible activity from an authorized queue. It submits an outcome for its assignment. |

`cluster:c123:create` is the caller's logical workflow ID. The start key `req88421` identifies one request. `r123` identifies the run the engine creates. A release alias such as `prod` is a name that points to the definition version serving new starts. ClusterService shows whether `c123` is currently active. The engine shows how far `r123` progressed.

### From an accepted start to the next activity

1. ClusterService calls `StartWorkflow` with `cluster:c123:create`, `req88421`, definition selector `create_cluster:prod`, and input containing `cluster_id=c123` and `region=Mumbai`. The engine commits run `r123`, pins `v17`, records the start receipt, and marks `ReserveCapacity` ready. Only then does the engine acknowledge the start.
2. A worker polls its capacity queue. The engine claims the ready row in a short transaction and returns the assignment after commit. The worker reserves capacity and reports the reservation ID.
3. The engine checks the assignment, records the result, and creates the ready row for `CreateNetwork` in one transaction. Workers continue until health checks pass and `MarkReady` updates ClusterService. The engine records the final result and closes `r123`.

A queue can redeliver the capacity assignment after a crash. The recorded reservation and next-step intent tell the engine whether to advance past it. The recovery path also needs a way to learn what happened at the provider if the worker died before reporting.

## 4. Execution database and keys

Suppose `CreateNetwork` creates `net7` and the worker reports success. If the engine saves the success and dies before making `CreateControlPlane` eligible, the run can stop with no next activity to claim. Put both writes in the same transaction, alongside the run progress that describes them.

### Run, event, and activity rows

Use PostgreSQL for the run, its append-only history, and its live work. The run row holds current status and the highest event ID. Those values serve by-ID reads and let the engine apply a transition without reading the whole history. The activity stores the work a worker can claim and its current attempt. The diagram shows one commit, with unrelated earlier rows omitted.

![Execution tables around network completion. For r123 the last event moves from 7 to 9. Activity a41 changes from LEASED to SUCCEEDED with net7, a42 is inserted as READY, and events 8 and 9 record both changes. Primary keys and the queue-ready index are shown.](assets/workflow-engine-hld/27-execution-rows.svg)

`ns` in the layouts means `cluster-vending-prod`. The primary key `(ns, run_id, event_id)` gives history pagination an ordered range scan. The activity primary key `(ns, run_id, activity_id)` distinguishes `a41` and `a42`. Allocate event IDs under the run's lock. If an input is rejected or the transaction rolls back, the event cursor, activity outcome, and next work stay at their previous committed values.

To claim work, select a candidate from a partial index on ready activities, ordered by `(ns, queue, ready_at, run_id, activity_id)`. Treat the selected row as a candidate. Lock the run and then the activity in that order, check eligibility again, and record the attempt with its deadline. Completions and deadline checks use the same lock order. Keep the transaction short and do provider I/O after the commit. A worker that loses the poll response leaves a saved assignment that can expire. [PostgreSQL row locks](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS)

Serve authoritative reads from the writer. Replicate accepted writes synchronously to a failover-eligible standby in another zone before returning success. Promotion must choose a replica that includes acknowledged commits and fence the old writer. [PostgreSQL synchronous replication](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION)

### Start deduplication and concurrent requests

Two requests can check for `cluster:c123:create` before either sees a run. Use `workflow_head` with primary key `(ns, workflow_id)`. Insert that row if absent and lock it during start. Check the receipt keyed by `(ns, workflow_id, start_key)` under that lock. The receipt stores the request fingerprint, original `run_id`, version, and expiry. The fingerprint covers the requested definition selector and inputs. It excludes the alias's current value.

![The workflow head and the start receipt share cluster:c123:create. The receipt for req88421 stores the request fingerprint, r123 and version 17.](assets/workflow-engine-hld/35-start-receipt-rows.svg)

On a matching retry, return the original receipt before resolving the selector again. A different key for an existing create intent returns a conflict containing the existing run ID if the caller may read it. This example retains the logical ID for the lifetime of the create intent even after the receipt expires. A separately authorized attempt to provision again gets its own logical ID. For example, keep receipts for seven days and cap automatic source retries at 24 hours. An authorized lookup by logical ID can reconcile an older request with an ambiguous outcome.

Once the logical workload needs multiple databases, route the head, receipt, run, and work for a logical ID together. [Execution shards](#10-execution-shards-and-tenant-capacity) covers physical placement.

### Transaction and storage load

Each baseline run costs one start commit plus eight claims and eight outcomes, or `17 commits/run`. The peak estimate gives `35 × 17 ≈ 595 commits/s` before retries, heartbeats, timeouts, and extra control actions. The 30-event estimate adds about `35 × 30 ≈ 1,050 history inserts/s` at that peak. Inserts can share a transaction. Capacity depends on commit latency under replication, index maintenance, and contention on the busiest run as well as aggregate throughput. Benchmark that mix with a zone unavailable before deciding the first database is too small.

Cap inline payloads at an assumed 16 KiB. For larger results, write a protected object first and commit its reference and checksum with the result. A failed transaction can leave an unreferenced object. Garbage collection needs a grace period and a check for committed references before deletion. Pin referenced objects for the required execution and recovery windows.

## 5. Accepting a cluster request before the run exists

If ClusterService commits `c123` as `CREATING` and crashes before calling the engine, the customer can wait indefinitely. Calling the engine first can start provisioning before there is a cluster record for the result. ClusterService needs a durable instruction to start `r123` as part of the same commit as the new cluster.

### ClusterService database and start outbox

An **outbox** is a table of work a service has committed for later delivery. In its own relational database, ClusterService creates `c123` and the start outbox row together. It associates the cluster with the customer's request key in that commit. Afterward it can return `202`. A launcher, sometimes called a workflow nanny, reads due rows and calls `StartWorkflow` with the saved input and key. The engine acknowledges its own commit independently. [Transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)

![The ClusterService cluster and start_outbox tables have matching c123 IDs. The outbox row keeps req88421, a claim version and a due time. Its state changes from pending to delivered with run_id r123.](assets/workflow-engine-hld/28-start-outbox-rows.svg)

Use an index on `(next_try_at, cluster_id)` for pending rows. Claim a bounded batch by incrementing `claim_gen` and moving `next_try_at` to the claim expiry. End that transaction before the remote call. PostgreSQL's `FOR UPDATE SKIP LOCKED` lets multiple launchers claim different due rows. The update that saves `r123` and marks the row delivered requires the same claim generation. A launcher that loses its claim may still call the engine, so every delivery uses `req88421`. [PostgreSQL locking clauses](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)

If the engine commits and the response is lost, the next launcher gets `r123` from the start receipt. Back off on temporary failures and alert on the oldest pending row. Record permanent rejection on the cluster request so the client can see it. After the automatic retry window, look up the logical workflow ID before acting on an unresolved row. ClusterService owns recovery until the engine has accepted the run.

## 6. Worker leases and provider retries

Worker A claims `a42`, creates the control plane, and loses the provider response. The engine still sees an assigned activity. It needs a deadline after which it may give the work to another worker. The replacement also needs a way to recover the provider's result.

### Assignment and result checks

A **lease** grants one attempt permission to report until a deadline. Claiming `a42` increments `attempt` and sets `status=LEASED`, a token hash, and the expiry on the activity row. The worker gets the token and the deadlines. A heartbeat extends a live lease, up to the absolute attempt deadline. It can save a checkpoint, such as a provider work request ID, so a later attempt can finish checking the same request.

| Time limit | Starts at | On expiry |
| --- | --- | --- |
| Schedule-to-start | Activity becomes eligible | Report queue delay or missing compatible capacity. Apply any explicit queue deadline. |
| Heartbeat lease | Claim or last accepted heartbeat | Another attempt can become eligible after timeout handling and backoff. |
| Start-to-close | Claim | Bounds one attempt even if it still heartbeats. |
| Overall activity deadline | First scheduling of the activity | Ends further attempts, including ones waiting in backoff. |

Serialize renewal, expiry, and outcome acceptance on the run and activity rows. Read database time after obtaining the locks, so a completion that waited for a lock past its deadline is stale. In PostgreSQL, `clock_timestamp()` reads current wall time. `now()` uses the start of the transaction. Run deadline and lease comparisons need a trusted, monitored database clock. [PostgreSQL time functions](https://www.postgresql.org/docs/current/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT)

Record a fingerprint and token hash with the accepted result. A partial unique index on outcome events keyed by `(ns, run_id, activity_id, attempt)` lets an exact retry return its receipt even after the lease is gone. A different payload for an already accepted attempt is a conflict. If there is no receipt, the engine requires the current attempt, a matching token, and a live lease before it records an outcome and enables more work. Engine-generated timeout events have a separate type. Workers can fail an attempt, and that accepted failure also has a receipt.

### An expired attempt can still change the provider

![Attempt 1 sends the stable provider key and loses its response. After the lease deadline and backoff, attempt 2 sends the same key and recovers cp7. The engine rejects the late completion for attempt 1.](assets/workflow-engine-hld/29-lease-timeline.svg)

**(1)** Attempt 1 sends `c123:control-plane:create`. The provider creates `cp7`. The worker never records that outcome at the engine.

**(2)** The lease expires and the retry policy schedules attempt 2 after backoff. The second worker sends the same provider key and gets `cp7` back. The provider must honor the key across both requests.

**(3)** A late outcome from attempt 1 has no accepted receipt and its lease is invalid. Attempt 2 records `cp7` and enables the node-pool activities.

Scope provider keys to a resource, action, and logical operation. Keep the key across attempts and across a migration that continues the same operation. Use a new key for a deliberately new effect. Automatic retries can use exponential backoff with jitter up to the attempt budget and deadline. Stop before the provider's deduplication window ends unless there is another reliable way to establish the outcome. If a provider exposes a lookup by operation identity, confirm the result through that lookup. If neither guarantee is available and the outcome remains uncertain, hold the activity for reconciliation. Workers should stop issuing new calls when they learn they have lost the lease. Calls already in flight can still finish. [Idempotency for external effects](../06-consistency/06-idempotency-for-external-effects.md) · [Temporal activity idempotency](https://docs.temporal.io/activity-definition)

### Heartbeats and worker capacity

If a step occupies a worker slot for 30 s on average, the steady peak requires `280 steps/s × 30 s ≈ 8,400 slots`. At a 15 s heartbeat interval that is roughly `560 heartbeat writes/s` if every occupied slot renews on that cadence. A worker waiting in an idle poll holds no activity lease. A workflow waiting for hours should have no occupied slot. If a provider returns a work request ID, persist the ID with the transition and schedule a later probe or wait for its callback. Free the worker while the provider runs.

Workers poll only with a reserved free slot. A draining worker stops polling and renews existing leases until its shutdown deadline. To explain an old eligible task, compare worker free slots, compatible polls, assignment RPC latency, and heartbeat age. A healthy process can be fully occupied or have one stalled handler.

## 7. Durable deadlines and external events

An approver may take hours to answer. Holding a worker or relying on a process timer ties the wait to that process. Store each wait and its deadline with the run so another engine process can pick it up after a restart.

### Wait rows and due-time index

Some cluster requests require approval before reserving capacity. In that variant, the approval wait `w8` lives in the same PostgreSQL database as `r123`. It stores the deadline and a hash of the token the approver presents. Approval removes the wait from the due index and stores a receipt.

![The waits table holds w8 for r123. The pending row appears in the due index until a callback resolves the wait and saves its receipt.](assets/workflow-engine-hld/34-wait-rows.svg)

Write the pending `w8` and record that the run is waiting in one commit. A scanner reads pending waits due at or before the database time. It submits `FireTimer(r123, w8, generation=1)` as a candidate. The owning transaction checks that the wait is still pending, its generation matches, and its deadline has passed. It consumes the wait and records the next action together. Late or duplicated scans are harmless. A retry backoff uses the same mechanism with a timer whose action makes an activity ready again. A separate partial index on `(lease_until, ns, run_id, activity_id)` finds expired leases. An expiry command checks the observed attempt and its current deadline again because a heartbeat may have renewed it after the scan.

### Callback racing its deadline

Deliver the scoped token only after committing `w8` and its token hash. Bind it to the namespace, run, wait, generation, and expiry. If delivery is lost, an authorized token reissue increments the generation and replaces the hash while the wait is still pending. The scanner can find the new generation at the same deadline. Approval and timeout lock the same run and wait. A callback can win at a database time strictly before `10:00:00Z`. At or after the deadline only timeout can resolve the pending wait, even when the scanner is late. An exact callback retry gets its saved receipt while the caller is authorized and the receipt is retained.

![Two possible schedules for wait w8. Approval checked at 09:59:59Z resolves it before the deadline. In the second schedule an approval at 10:00:01Z is rejected and a delayed timer resolves the wait at 10:00:03Z.](assets/workflow-engine-hld/30-approval-deadline.svg)

General signals are authenticated events addressed to a run. Use a sender and event ID to deduplicate them on the run. In the first version, reject an event with no eligible handler. Buffering early events would require retention and a rule for which later step consumes them. [Callback task tokens in Step Functions](https://docs.aws.amazon.com/step-functions/latest/dg/connect-to-resource.html#connect-wait-token)

### Recurring runs

A schedule needs a saved next occurrence because the scheduler can crash after starting one. Keep it in the relational database for team configuration. Key `schedules` by `(ns, schedule_id)` and index `next_fire_at` to find due rows. Store the time zone, catch-up policy, and whether an outstanding run causes the next occurrence to be skipped.

Before calling the engine, materialize the occurrence under `(ns, schedule_id, fire_at_utc)` with the start inputs and selector. An edit to the schedule leaves that saved request intact. Derive the logical ID and start key from the same occurrence key. Advance `next_fire_at` only after confirming that occurrence's start or recording a deliberate skip, and update only if it still points to the processed occurrence. A second scanner can reuse the same request safely. Bound catch-up admission separately from new work.

## 8. Parallel branches and cleanup

After the control plane succeeds, the `system` and `apps` node pools can be created in parallel. A counter decremented on every reported success would let a retransmitted `system` result release the join before `apps` exists.

### Branch and join rows

Allocate activity IDs for stable branch keys. In the same transaction that creates the two branch activities, create `joins(ns, run_id, join_id, remaining, state)` with primary key `(ns, run_id, join_id)`. Both branch rows reference `jPools` within `r123`. Lock the run before changing a branch. An accepted branch's first transition to `SUCCEEDED` decrements `remaining`. The transaction that changes it from 1 to 0 also changes the join to `RELEASED` and schedules `InstallAddons`. An accepted outcome retry returns its receipt without changing the counter.

![The join for r123 starts with two pending branches. The first system result takes remaining from 2 to 1, a duplicate leaves it at 1, and the apps result takes it to 0 and schedules InstallAddons.](assets/workflow-engine-hld/31-join-rows.svg)

For a small graph, count two stored successful branches directly. A materialized counter avoids rescanning a larger branch set on every result at the cost of maintaining it in the same transaction. A counter still uses the run's lock. If 10,000 branch results reach one run and testing shows it can commit only 200 results/s, recording all of them takes at least 50 s. Bound active branches first. If that still misses the target, use child runs with their own transactions and join their summaries in the parent. Pass a stable child ID when creating a child and a stable child result ID when reporting back.

### Permanent failures and cancellation

Suppose `system` succeeds and `apps` fails permanently. The engine records the original error and stops issuing ordinary work. Reconcile any branch request still in flight before choosing what to delete. Use recorded resource IDs and ownership checks. Delete the successful pool before deleting `cp7`, then delete `net7` and release capacity. These new activities are **compensation**. Each has its own retry budget, stable provider key, and recorded result. If cleanup exhausts its budget, leave the failed run visible with a cleanup reason and the unresolved resource IDs. [Saga compensation](https://learn.microsoft.com/en-us/azure/architecture/reference-architectures/saga/saga)

A cancellation can race the last activity, `MarkReady`. ClusterService serializes the decision on the cluster row. Cancellation claims `CREATING → CANCELLING`. `MarkReady` conditionally changes `CREATING → ACTIVE` and records the operation identity so a retry can recognize its own success. If activation wins, cancellation returns a conflict and the client can make a separate cluster delete request. If cancellation wins, the same ClusterService transaction stores an instruction to send an idempotent cancel command to the engine. `MarkReady` then sees `CANCELLING` and stops. The run can accept results from valid in-flight attempts so it can find resources to clean up. A final idempotent update records the cancelled or cleanup-required outcome in ClusterService.

If the start is in flight when cancellation arrives, the launcher resolves the start using `req88421` and then delivers the cancel command to that run. A missing start response is insufficient evidence that provisioning never began.

An operator can pause new claims while outstanding leases drain. Absolute deadlines continue to apply. To recover a failed run, use **redrive**, an audited request to resume an eligible step from recorded progress. Verify the original worker contract and reconcile external effects before making the step ready with a new recovery deadline. The next claim gets a new attempt number and token. Replaying history to reconstruct state uses recorded outcomes and invokes no providers. [Step Functions redrive](https://docs.aws.amazon.com/step-functions/latest/dg/redrive-executions.html)

## 9. Publishing and routing definitions

If a team replaces the definition in place, a worker could finish a step started under `v17` and hand its result to rules from `v18`. Keep the plan immutable and record which version every run uses.

### Definition and alias database

The **control plane** handles configuration changes such as definition publication, worker permissions, and schedules. Keep those in a relational configuration database. The **data plane** serves starts, worker assignments, and run transitions. It installs a durable local copy of each serving definition and the namespace's current routing and authorization configuration.

![The configuration database has immutable definition rows for create_cluster versions 17 and 18, a prod alias whose generation advances from 41 to 42, and route rows for the two compatible handler contracts. Run r123 keeps its pinned version 17.](assets/workflow-engine-hld/32-definition-rows.svg)

A definition contains the entry step, typed inputs and outputs, permitted transitions, deadlines, and policies for retry and cleanup. For `CreateControlPlane`, `v17` takes the recorded network ID `net7` and the cluster's region, routes to queue `cp.create.v1`, and requires a result containing the control plane ID. Compile the plan from YAML or an SDK representation. Check that all referenced steps exist, that mappings match the declared contracts, and that retry, fan-out, and run duration have bounds. Store a content hash under the immutable version key. Declarative decisions depend on recorded inputs and results. External calls run inside activities. Replay-based code has an additional constraint because replay must reproduce decisions made by the earlier code. [Step Functions definition versions](https://docs.aws.amazon.com/step-functions/latest/dg/concepts-state-machine-version.html) · [Temporal workflow determinism](https://docs.temporal.io/workflow-definition)

To move `prod` from `v17` to `v18`, install the candidate and deploy workers for `cp.create.v2`. Run a canary by explicit version. Change the alias with a compare-and-set on its generation, then wait for the serving routers to install that generation before declaring rollout complete. Starts in the propagation interval can use either installed version. Store the resolved version in the start receipt. The plan is immutable, so a cache hit by version is safe. Cells can use installed plans during a control plane outage while their authorization data remains usable. Alias and authorization updates carry generations. A known revocation takes priority over a cached allow, and an expired authorization snapshot cannot authorize a request.

Keep workers for `cp.create.v1` while `r123` can still reach that step. Changing `prod` back to `v17` changes new starts. Runs already on `v18` need their own compatible handlers. Retire a worker contract only after checking running, waiting, and recoverable runs against it.

## 10. Execution shards and tenant capacity

A shared database can meet aggregate targets and still miss them for tenants sharing a busy writer. First measure per-tenant write load, storage commit latency, and contention on individual runs. Use the results to decide whether to add physical writers, isolate a tenant, or change the shape of one workflow.

### Placement and recovery of an execution shard

A **virtual shard** is a stable unit of database placement. Hash `(ns, workflow_id)` to one, then look up its physical PostgreSQL cluster. The logical workflow head, start receipts, run, activity, wait, and join rows move together. Include the virtual shard ID in an opaque run handle so a by-run command can route directly. `r123` is the display shorthand used here. Keep its namespace in all row keys and authorize each request even if the handle is valid.

A **cell** is an independently deployed copy of the execution service and storage for a set of namespaces. Start with one regional cell. Split when a tenant's load or the outage impact justifies separate capacity. Within a cell, give each shard one current owner when it needs a dedicated processor for ready queues and timers. Persist its epoch with the shard. Mutations verify ownership in the same storage transaction, using a shared lock on the epoch row or a storage-enforced equivalent that conflicts with handoff. Changing the epoch waits out old transactions and prevents later writes by the old owner. A task lease still governs the worker's result. [Consensus, leases, and fencing](../06-consistency/05-consensus-leases-and-fencing.md)

On an owner crash, reacquire ownership, reload authoritative rows, and resume scanning ready activities and due deadlines. History can reconstruct business progress if its events are complete. Heartbeat checkpoints and lease expiry are live activity fields and may be absent from history. Recovery that needs those fields must restore the operational tables too.

### Polling across shards

A worker polling 20 shards for a single assignment can spend most of its time on empty queries. When poll amplification becomes material, add **matching**, a service that holds long polls and routes workers toward known ready work. A dispatcher reads committed ready rows and sends hints keyed by `(ns, queue, run_id, activity_id, ready_gen)`. The activity row increments `ready_gen` when it becomes eligible again. Index ready rows by their next notification time and periodically send hints again while they remain ready. Duplicate or lost hints are tolerable because the authoritative claim still checks readiness, generation, and contract. Rebuild matching from ready rows after losing its in-memory state. Pace re-announcement and spread busy queues across matching partitions.

One hot run still serializes its transitions. More matching partitions help an overloaded queue, while child runs help an overloaded parent. Rate-limit starts, fan-out, and retries by tenant and dependency. Reserve write and worker capacity for current assignments, completions, and due waits before admitting more new runs.

### Writer capacity

At the sustained peak, the planning mix contains about 595 baseline commits/s and up to 560 heartbeat writes/s at the assumed cadence. If each renewal commits independently, that is about 1,155 commits/s before retries, timer work, and dispatch bookkeeping. Suppose failover testing finds 500 commits/s per writer for this mix at the latency target. With a planned 70% utilization ceiling, budget `500 × 0.70 = 350 commits/s/writer` and start the partitioning estimate at `ceil(1,155 ÷ 350) = 4 writers`. The 500 figure is an example benchmark result. Measure the real limit and account for uneven placement, history I/O, and spikes. Each writer here is a replicated database cluster with standby capacity sized for promotion.

A burst of 200,000 newly eligible steps with a ten-minute drain target needs about `200,000 ÷ 600 ≈ 333 additional assignments/s`, before any results or follow-up work. If providers cannot absorb that burst, enforce bounded release and expose the expected delay. Measure overdue work from eligibility, including work delayed by that policy.

## 11. Run search and history retention

An operator looking for failed Mumbai runs would otherwise query every shard. Frequent scans could compete with claims and completions. Keep by-ID status and history on the owning shard. Build a separate, derived search view from committed run changes.

### Search key and rebuild

Use a search document keyed by `(ns, run_id)` with state, version, workflow type, region, and update time. The projector consumes committed changes from each shard and upserts a full run summary with its event sequence. Apply an update only if its sequence exceeds the indexed one. Full snapshots make this check safe when updates arrive out of order. Retain a change-stream position per shard. If a consumer falls behind the stream's retention, rebuild from a consistent database snapshot and resume from its corresponding position. Measure lag against the source position and display freshness in the search UI.

Filter searches by authenticated namespace and index only approved fields. Fetch authoritative details by ID and check current permissions there too. Keep closed history online for the promised 30 days. If a longer audit window is needed, place older history in protected object storage and document how to retrieve it. Retain blobs, versioned plans, and recovery receipts as long as the advertised execution or recovery behavior needs them. Publish versioned deletions for expired search results and rebuild only from records still within the retention window.

## 12. Full architecture and request lifecycle

![The control plane installs definitions and route generations in the Mumbai cell. ClusterService retries its committed start outbox through the engine API. The execution store holds run history and live work. Matching routes hints to workers, deadline scans submit due commands, and the search projector updates its derived index. Workers call the providers and report results to the engine API.](assets/workflow-engine-hld/33-evolved-architecture.svg)

**(1)** Deployment installs `v17` and verifies compatible workers. ClusterService commits `c123` with `req88421` in its outbox and acknowledges the customer.

**(2)** The launcher retries the recorded start. The engine stores `r123`, its pinned plan, and eligible work on the owning shard. The start receipt survives a lost response.

**(3)** Matching routes ready activity hints to workers. The engine commits a lease before assigning `a42`. The worker recovers `cp7` with the same provider key after its first attempt times out.

**(4)** Deadline scans turn pending waits into commands. Worker results or due commands advance the run under the same transaction rules. The node-pool join enables add-ons and health checks. `MarkReady` updates `c123`, and the engine records its accepted outcome.

**(5)** The customer reads cluster status from ClusterService. Operators read exact run progress from the engine by ID or use the search view to find runs to inspect.

## 13. Operations and recovery

### Failure symptoms and first checks

| Symptom | First check | Recovery |
| --- | --- | --- |
| `c123` stays `CREATING` and there is no run ID | Age of the ClusterService outbox row and its last rejection | Resume delivery with `req88421`. If the result is ambiguous beyond the retry window, look up the logical ID. |
| `a42` has been ready for a long time | Ready age by queue and contract, compatible polls, and claim latency | Recover ready hints or add capacity where it is missing. Keep serving already leased work. |
| Many workers lose leases together | Renewal errors, database load, clock health, and provider outliers | Restore renewal capacity, throttle retries, and reconcile uncertain effects. |
| Approvals time out late | Due-to-fire lag per shard and the count of due waits | Bound overdue scans and reserve capacity for current deadlines. Deadline checks still reject late callbacks. |
| By-ID reads work but search misses recent runs | Projection positions and lag | Resume or rebuild the index independently. |
| Starts pin an unexpected version | Alias generation installed at the serving router and the start receipt | Roll back the alias for future starts. Recover existing runs with the versions they actually pinned. |

### Regional failure

A three-zone deployment still loses its serving region if Mumbai is unreachable. Use backup and restore when the allowed recovery time permits it. When the business needs a short pause, a warm standby in Hyderabad can follow a transactionally consistent stream from each Mumbai shard. The **recovery point objective** bounds the acceptable loss of acknowledged progress. The **recovery time objective** bounds the pause before the service can make progress again.

Fence Mumbai before enabling writes in Hyderabad. An authority lease with a bounded lifetime can work if both regions enforce it on storage mutations and clock uncertainty has an explicit bound. The old region must lose write authority even if it can still reach clients. Restore the run and live work tables, receipts, pinned plans, and referenced payloads to a consistent point. Rebuild matching and scanners, verify worker credentials and capacity, then reopen dispatch. Use the last applied checkpoint to bound uncertain provider work. Leases from Mumbai may still have provider calls in flight, so recover their effects with stable identities before issuing new requests. [Multi-region and disaster recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)

An asynchronous standby can lose acknowledged writes that fell beyond the checkpoint. A start in that interval might have reached the provider even though Hyderabad cannot find its receipt. Reconcile against ClusterService's committed request and provider operation identities before recreating the run. If the requirement is to preserve every acknowledged transition through region loss, the acknowledgement must depend on durable replication across the required failure boundary. This adds network latency to commits and can stop progress when the regions cannot coordinate.

### Moving a live shard or run

For a planned shard move, copy state while the source serves traffic. Catch up from its change stream. Briefly stop new source commits for that shard, drain in-flight transactions, and apply through a verified checkpoint. Fence the source before routing the stable shard ID to the destination. Accepted work and request receipts move with it. Other shards continue serving. If callers see timeouts during handoff, they can retry with the same keys. For storage format changes, deploy readers that understand both formats before enabling new writes. Test history reconstruction and rebuild before removing the old format.

Move an individual run to a new definition only at a checkpoint whose state can be translated. For example, pause `r123` after `net7` is saved and before `a42` is leased. Preserve completed resource IDs and provider keys. Verify outstanding waits and expire or reissue any affected callback tokens. In one shard transaction, record the migration request ID, close `r123` as migrated, create its successor pinned to `v18`, and move the workflow head. The old run keeps the successor link. An unmappable state is a reason to keep serving the original plan.

## 14. Cost and ownership

### Cost per million runs

The base estimate yields 17 million execution commits and about 30 GB of logical history per million runs. A three-copy deployment puts those uncompressed history bytes near 90 GB across replicas before row overhead, indexes, backups, or payload objects. At a 30 s average worker occupancy per activity, eight steps per run add `8M × 30 s ÷ 3,600 ≈ 66,700 slot-hours` per million runs. Slot occupancy measures concurrency. Measure CPU and memory separately when valuing worker compute.

Multiply measured transactions, stored GB-months, and worker resources by the corresponding unit costs. Do the same for heartbeat traffic, index writes, payloads, and cross-region replication if used. Attribute provider requests and worker compute to the workflow owner. A provider outage can raise retry and reconciliation cost while successful completions fall. Break down the bill by attempt and dependency as well as by completed run.

### Team responsibilities

| Owner | Responsible for |
| --- | --- |
| Workflow platform | Namespace admission, the run API, plan installation, durable transitions, assignment checks, timers, and dispatch recovery |
| ClusterService | Customer acceptance and status, reliable delivery of starts, handler contracts, provider credentials, effect identity, and cleanup decisions |
| Operators and infrastructure teams | Restore exercises, database failover, audited redrive and reconciliation, and verification before regional promotion |

Worker identities have access only to specified queues and operations. Task and callback tokens authorize only their attempt or wait. The engine validates tenant scope before checking a receipt. Log who authorized redrive, migration, or termination and which version and resource IDs were affected. Keep secrets and callback tokens out of history and logs.

If the workload is mainly recurring independent jobs, a scheduler and queue may suffice. Choose an existing workflow service if its tenant, recovery, retention, and worker deployment contracts fit the requirements. A workflow-as-code service fits teams prepared to maintain compatible replay code. A Kubernetes-native controller fits a workload composed mainly of Pods and artifacts. [Argo-flavored workflow engine](12-workflow-engine-argo-flavor.md)

## 15. Canonical prompts and practice

| Prompt | Exercise |
| --- | --- |
| Provision a cluster across multiple providers | Draw the two acceptance commits and explain how the next worker finds a control plane created before a timeout. |
| Run a batch DAG with thousands of tasks | Derive release rate, show how one join counts results, and test whether the parent run needs child runs. |
| Wait for a human approval | Pick a deadline rule, show the callback and timer updates, and explain how an exact retry gets its result. |
| Run recurring maintenance | Derive a stable occurrence key and choose catch-up and overlap behavior. |

Take 45 minutes. Spend 5 on requirements, 5 on sizing, and 10 drawing the baseline and the run transaction. Spend 15 tracing a lost provider response and an approval deadline. Use the last 10 to diagnose a bottleneck, describe how to migrate its state, and name the team that owns recovery.

1. ClusterService times out after the engine commits the start. What happens on the next call, if `prod` now points to `v18`?

   <details><summary>Answer</summary>The receipt for req88421 returns r123 and its pinned v17 before the engine resolves prod. ClusterService saves r123 and marks the outbox delivered.</details>

2. A callback reaches the API at 09:59:59Z but waits for the run lock until 10:00:01Z. The timer scanner is late. Which path can advance the run?

   <details><summary>Answer</summary>Only timeout can resolve w8. The transaction checks database time after taking the lock. A callback already accepted before the deadline could still retrieve its receipt.</details>

3. Attempt 1 reports success after attempt 2 has claimed `a42`. What protects engine state, and how does the provider avoid a second control plane?

   <details><summary>Answer</summary>The current lease check rejects attempt 1. The provider must honor the same operation key or offer a reliable lookup. If the result is uncertain and neither is available, reconcile before retrying.</details>

4. Search finds no failed runs after promotion, and Hyderabad recovered to a checkpoint 40 s behind Mumbai. What would you inspect?

   <details><summary>Answer</summary>Inspect the consistent recovery checkpoint, authoritative run rows, projection lag, and ClusterService's start receipts and outbox. Provider effects may exist beyond the restored tail. Recover those effects before repeating uncertain operations.</details>

## 16. Related reading

- [Workflow Engine as a Service, earlier design note](11-workflow-engine-as-a-service.md) · [Argo-flavored workflow engine](12-workflow-engine-argo-flavor.md)
- [Distributed transactions](../06-consistency/03-distributed-transactions.md) · [Idempotency tokens](../06-consistency/04-idempotency-tokens.md)
