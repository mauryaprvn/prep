# Workflow Engine as a Service

A customer asks ClusterService to create a Kubernetes cluster. ClusterService saves cluster `c123` as `CREATING` and returns `202 Accepted`. The request may take minutes to finish. A workflow engine runs the steps that reserve capacity, create the network and control plane, provision node pools, and check health.

![ClusterService saves c123 as CREATING. The workflow engine advances run r123 through provisioning and health checks. ClusterService marks c123 ACTIVE after the checks pass.](assets/workflow-engine-hld/01-one-cluster.svg)

**(1)** ClusterService saves the customer-visible cluster and a durable request to start the workflow. **(2)** The engine opens run `r123` using an immutable definition, `create_cluster:v17`. It records which steps have finished and which work can run next. **(3)** ClusterService workers call the capacity, network, and Kubernetes APIs. **(4)** The last worker writes `ACTIVE` to the cluster record and reports completion to the engine.

ClusterService owns the cluster and its status. The engine owns the run and its progress. The client can poll the service for the status of the long-running operation. OCI uses this pattern in its public CreateCluster example, which returns a work request ID with `202 Accepted`. [OCI asynchronous work requests](https://docs.oracle.com/en-us/iaas/Content/API/Concepts/workrequests.htm)

## 1. What a queue leaves uncertain

The worker creates the Kubernetes control plane and crashes before acknowledging its message. The queue can redeliver that message. The new worker still needs to know whether the provider created the control plane, and the engine needs to know whether it can start creating node pools.

The engine records the intent before giving work to a worker. Once it has an accepted result, it records that result and the next eligible work in one commit. If a worker loses its response from the provider, the activity resolves the uncertainty through a stable request token or a provider lookup. A queue can still deliver the work. The execution record gives the engine the context to decide what happens next.

> [!IMPORTANT]
> Dispatch only work backed by committed intent. Advance a run only from a committed outcome. The execution store accepts a single outcome for each logical step, even when workers make several attempts.

Use this design when a process spans services, deployments, or long waits and must resume from completed steps. For a daily job that just starts at 02:00, a scheduler and queue may be enough. Once the job has downstream dependencies, a callback, and a compensating action, the platform must retain the state of those decisions.

## 2. Requirements

A **namespace** groups a team's definitions, runs, worker permissions, and quotas. ClusterService uses `cluster-vending-prod`.

### What callers need

- Publish versioned definitions with branches, parallel activities, joins, waits, retries, and compensation. An **activity** is a step that a worker performs, such as creating one node pool.
- Start a run idempotently. Read its status and history by ID, search recent runs, and send an external signal or callback. Support cancellation, pause and resume, and explicit operator redrive of eligible failed work.
- Let service-owned workers poll task queues, report progress, and submit results. Provide approved HTTP, event, and cloud connectors as managed activities where several teams need them.
- Start runs from schedules and let workflows sleep or wait for an external result without holding a worker.
- Keep tenant data and work isolated. Limit starts, open executions, dispatch, retries, and payload sizes.

### Availability and consistency

Use one region with three zones for the first deployment. Make accepted starts, signals, and activity outcomes durable within the cell. A run's writes and its by-ID status read go to the authoritative execution store. Search can lag. Keep the run's definition available until the run closes and its supported recovery window ends.

As planning targets, aim for p99 start acknowledgement below 200 ms and p99 schedule-to-start below 2 s while eligible workers have capacity. Measure timer lag separately. A cluster can spend minutes waiting on a provider even when the engine meets its targets. Start and status availability, work dispatch latency, and workflow completion rate need separate measurements.

### Clarifying questions (S5)

| Question | Design decision |
| --- | --- |
| Are definitions declarative, or do teams need replayable workflow code? | A declarative plan can run inside the engine. Replayable code needs a deterministic runtime and compatible worker code. |
| Who hosts workers, and can they reach the engine? | Service-owned workers can poll over a private connection and use their own scoped privileges. Managed workers add runtime isolation and secret handling. |
| How long can runs wait, and how much fan-out is typical? | Duration sizes active state and timer retention. Fan-out sizes per-run contention and queue bursts. |
| Can providers deduplicate or look up a request after a timeout? | The answer determines whether a worker can retry automatically or must reconcile before proceeding. |
| What happens during a region loss? | Choose a recovery point objective for possible state loss and a recovery time objective for how long progress can pause. |
| Which data may appear in history or search? | Limit what is stored inline, indexed, retained, or exposed to operators. |

### Scope (S4)

Start with declarative plans and customer-owned handlers. Defer arbitrary user-code hosting, a visual editor, and active-active execution of one run. Put customer business logic in activities. Use a durable sequence of activities for cross-service changes, with explicit cleanup when a business operation can be reversed.

## 3. Sizing (S2)

Start with **100 million workflow starts per day** across the platform. For quick calculations, a day is about 100,000 seconds. Assume peak starts reach about 10 times the daily average. The typical run in this estimate takes 3 hours, executes about five activities, commits roughly ten state-changing transactions, and records about 50 events. Validate those multipliers using a sample of real definitions.

| Quantity | Calculation | What it sizes |
| --- | --- | --- |
| Start rate | `100M / 100K ≈ 1K/s` average, `10K/s` peak | Start admission and start deduplication |
| Open runs | `1K/s × 3 hours ≈ 10M` | Active state, waits, and open-run quotas |
| Transition writes | `10K starts/s × ~10 transactions/run ≈ 100K/s` | Execution store throughput if the steady peak mix holds |
| Claims | `10K starts/s × ~5 activities/run ≈ 50K/s` | Matching and worker capacity before retries |
| Event appends | `10K starts/s × ~50 events/run ≈ 500K/s` | Rows appended, including events grouped in one transaction |
| History | `100M runs/day × 50 events × 2 KB ≈ 10 TB/day` | About 300 TB for 30 days before copies and indexes |

A lease heartbeat is another write path. A million leased tasks sending a heartbeat every 30 seconds generate about 30,000 updates per second. Many open runs are waiting on timers or signals and have no active lease. Retrying during a provider outage can raise the claim rate even as new starts fall. Measure these maxima independently and test mixed load under a zone or shard failure.

Doubling average run duration at the same arrival rate doubles the open inventory. Doubling the number of steps increases the work on storage and workers. The two changes lead to different capacity investments. [Back-of-the-envelope estimation](../00-estimation/01-back-of-the-envelope-estimation.md)

## 4. APIs and access patterns

| Actor | Operation | Access pattern |
| --- | --- | --- |
| Deployment automation | Publish a definition, register worker permissions, move a release alias | Validate and commit a version or configuration change |
| ClusterService | Start a run with a logical workflow ID and an idempotency key | Write to the run's shard, return a stable run ID |
| Application or operator | Describe a run, page through its history, or search by status | Point read and ordered scan from execution storage. Search uses a projection. |
| Application or operator | Signal, cancel, pause, resume, or redrive | Command to the authoritative run with an idempotency key |
| Worker | Long-poll a queue, heartbeat, complete, or fail | Match by namespace and queue. Record lease and outcome on the run shard. |
| External system | Complete a callback | Consume a scoped token for one waiting step |

The caller's `workflow_id` names the logical process, `cluster:c123:create`. The returned `run_id` names one execution, `r123`. The `idempotency_key` identifies one start request and lets the engine return the same response after a timeout. Retrying that request with changed input returns a conflict. A new request to rerun the logical workflow follows a separate reuse policy.

Customer-facing cluster reads still come from ClusterService. The engine can report `SUCCEEDED` for `r123` and retain the steps that led to it. The cluster's own database answers whether `c123` is active now. See [API and SDK examples](#api-and-sdk-examples) for request shapes.

## 5. Source of truth

The service has a **control plane database** for definitions and a **data plane execution database** for runs. The order of the run's history is durable. The engine also stores a current-state row so it can advance a run without replaying every event on every request.

![A definition row pins create_cluster to v17. Data plane storage holds the execution row for r123, ordered history, and pending transfer work. ClusterService stores the cluster row for c123 in its own database.](assets/workflow-engine-hld/02-stored-records.svg)

**(1)** The control plane publishes `create_cluster:v17`. An alias such as `prod` is a separate row that can move to a different version. **(2)** The data plane stores `r123`, its resolved version, and the event history for that run. The same transactional boundary covers current state and pending work, including activity intent, timer intent, and internal outbox entries. **(3)** ClusterService stores `c123`, its status, and its correlation to `r123` in its own database.

The execution history can reconstruct orchestration state. The durable work records carry live details such as a lease deadline or a pending delivery. A heartbeat can update its lease without appending a full history event. Rebuilding the current-state cache from history therefore still requires the live lease, timer, and delivery records. This matters when a shard moves or a standby region is promoted.

Large inputs, results, and artifacts live in protected object storage. Commit a reference only after the blob is durable. Keep it for as long as a run, replay, or audit still refers to it. The run store records a checksum and the reference. See [storage rows](#storage-rows) for sample records and keys.

## 6. Queues, caches, and searchable status

The engine can rebuild its dispatch queues from pending work and transfer records. A match entry tells a worker that work may be available. The run shard decides whether the task can still be leased. A stale queue item is safe to discard after checking the run.

The visibility projector reads committed events and updates a search document keyed by `(namespace, run_id)`. It applies updates by event sequence and ignores older deliveries. Operators can search by workflow type, status, owner, time, and allowlisted attributes. Exact outcomes and activity attempts come from the by-ID execution and history APIs.

Data plane cells cache immutable plans by version. Cache entries for namespace permissions and aliases carry a configuration generation. An existing run only needs its pinned plan and a usable policy snapshot. A start that cannot verify the required definition or authorization returns an error. A stale search result never grants permission to read history.

## 7. Keys and partitions

The service places a run's history, current state, activities, waits, and transfer records on the same logical shard. That makes one run transition one transaction. Assign each namespace a cell. Within the cell, hash `(namespace, workflow_id)` to a stable virtual shard. All starts for that logical workflow reach the same shard, so the engine can check the start receipt and the workflow's reuse policy together. A run ID or routing entry identifies that shard for later calls.

| Lookup | Key or access path |
| --- | --- |
| Pinned definition | `(namespace, workflow_type, version)` |
| History page | `(namespace, run_id, event_id)` in increasing event order |
| Start receipt | `(namespace, workflow_id, idempotency_key)` on the workflow's shard |
| Activity | `(namespace, run_id, activity_id)` with latest attempt and lease |
| Matching | `(namespace, queue_name, partition)` with tenant and priority admission |
| Due timers | Time bucket plus shard subpartition. The pending timer still belongs to its run. |

An activity ID identifies one visit to a step, including an iteration or branch key when applicable. An attempt identifies one try of that activity. Retries advance the attempt without changing the identity of the logical work. This lets the engine reject stale attempts without asking the external system to treat each retry as a new operation.

## 8. Control plane and data plane

![The control plane publishes validated definitions and policy to a regional data plane cell. The cell routes start, signal, and query calls to execution shards. A dispatcher sends tasks to matching and timers. Service workers poll matching and return outcomes to the cell.](assets/workflow-engine-hld/03-two-planes.svg)

**(1)** The control plane onboards the namespace, assigns its cell, registers queues and worker identities, and validates the workflow definition. It stores immutable versions, aliases, quotas, retention rules, connector permissions, and an audit trail of configuration changes.

**(2)** A versioned configuration bundle delivers the compiled definition, queue contracts, and policy to the cell. The control plane makes `prod` resolvable to `v17` after the serving cell confirms the plan is installed. Publish verifies input and output schemas, legal state transitions, retry limits, and the availability of compatible workers before routing production starts.

**(3)** The data plane routes start, callback, signal, and query requests. The execution shard applies state transitions. A dispatcher hands pending work to task matching or the timer index. A visibility projector builds search from committed events. A control plane interruption can delay publishes or policy changes. Runs in a healthy cell continue with their pinned plans while the required policy data remains valid.

**(4)** Workers long-poll the queues they are authorized to use. ClusterService deploys and scales those workers and owns their provider credentials. A managed connector follows the same activity and lease rules.

OCI WFaaS documents service-owned workers that poll for assignments and report results. Its dashboard groups launch with the control plane APIs and tracks worker dispatch separately. This design places `StartWorkflow` in the data plane because it creates execution state. [OCI WFaaS assignment dashboard, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=20558832653)

### How the engine advances a run

![Starts, worker results, signals, and timers enter the run shard. The shard reads the pinned plan and current state, then commits history, state, and pending work together. A dispatcher sends ready work to matching, and the worker result or due timer returns to the shard.](assets/workflow-engine-hld/12-transition-loop.svg)

**(1)** A start, worker result, signal, or timer reaches the run shard. **(2)** The shard evaluates that input against the pinned definition and current state. In one transaction it records what happened, updates the run, and records any work that became eligible. **(3)** Dispatch and timer services act on those work records. An activity result or a due timer supplies the next input. The run stays on disk between inputs, and a timer or callback wait can last for hours without keeping an activity assigned to a worker.

### Creating and publishing a definition

`v17` calls `ReserveCapacity`, `CreateNetwork`, and `CreateControlPlane` in order. It starts work for the requested node pools, waits for the successful branches, installs add-ons, checks health, and marks the cluster ready. Each activity declares its queue, deadline, retry policy, input and output contract, and cleanup action where one exists. A branch can only depend on captured inputs and recorded outcomes. Activities perform external calls.

The service team authors the plan in YAML or uses a typed SDK that emits the same artifact. The control plane checks the graph, data mappings, and worker contracts, then compiles and stores an immutable version. Install that version in the cell and test it with compatible workers before routing production starts to it. A code-first engine also needs a replay runtime that uses recorded time, signals, and activity outcomes. [Definition construction and fields](#definition-and-worker-contract) · [Temporal workflow replay](https://docs.temporal.io/workflows)

## 9. From a cluster request to a durable run

![ClusterService commits c123 and its start request together. It can then return 202. The workflow nanny retries StartWorkflow until the engine commits r123 or returns its previous start receipt.](assets/workflow-engine-hld/04-start-outbox.svg)

**(1)** ClusterService authenticates the request and checks the cluster name, quota, region, and shape. In one database transaction it creates `c123` as `CREATING` and a pending outbox row for `cluster:c123:create`. An **outbox** is stored work that another process can deliver after the transaction. Retry of the customer request returns the same resource and request receipt within its documented window.

**(2)** The service returns `202` after the local commit. The **workflow nanny** is a ClusterService process that scans and claims pending start requests. It sends `StartWorkflow` with a stable idempotency key. If the process crashes, another nanny reclaims the row after its claim expires. A lost response leads to the same call with the same key. [Transactional outbox pattern](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)

**(3)** The execution shard checks the start receipt before resolving the latest alias again. For a new request it pins `v17`, stores `r123` and `WorkflowStarted`, records the first activity intent, and commits the start receipt. The next delivery of the same key returns `r123` even if `prod` now points to `v18`. The nanny records the returned run ID and marks its outbox row delivered.

A `202` from ClusterService means its request was stored. A successful `StartWorkflow` means the engine stored the run. An overdue start row belongs to ClusterService. An overdue timer or lost dispatch for `r123` belongs to the engine's reconciler. Retry temporary admission failures with backoff. For a permanent rejection, ClusterService records the reason and marks the request failed. [Nanny claim and recovery](#workflow-nanny)

## 10. From a queued activity to the next step

### Scheduling and matching

![Run r123 commits the intent for activity a42 and a transfer row. The dispatcher publishes the ready entry. Matching proposes it to a polling worker and the run shard commits the worker lease.](assets/workflow-engine-hld/05-commit-and-dispatch.svg)

**(1)** The previous activity records network creation. In the same transaction, the shard schedules `CreateControlPlane` as `a42` and writes a transfer entry naming queue `cluster.controlplane.create.v1`. The transfer entry is the engine's outbox.

**(2)** The dispatcher sends the entry to matching and acknowledges delivery only after matching stores it. If the dispatcher loses the acknowledgement, it can send again. The ready entry is identified by the activity and its dispatch generation. Matching long-polls serve workers when there is compatible work and available concurrency. The shard can reissue a ready entry if processing stalls.

**(3)** Before answering a poll, the data plane asks the run shard to claim `a42`. The shard checks that the activity is still ready and grants attempt 1 with a lease token and deadline. A lost poll response can leave a valid lease with no active worker. The recorded deadline gives the engine a way to recover it.

A **lease** is permission to report progress and results for a specified attempt before a deadline. A heartbeat extends the lease within the overall activity deadline. It can also record a checkpoint for the next worker. Work performed by a timed-out process can finish at the provider, so the activity needs an external request identity too. [Temporal task polling and activity attempts](https://docs.temporal.io/tasks)

### Worker capacity and health

A worker registers the handler versions it can run and polls only when it has a free execution slot. Matching checks namespace, queue, and handler compatibility before the run shard grants a lease. A worker with every slot occupied can be healthy and have no poll in flight. During a rollout the old worker stops polling, keeps heartbeats going for its existing work, and drains within its shutdown deadline.

Process health, polling capacity, and progress on one activity answer different questions. A responsive process can still have one handler stuck. The run shard uses that activity's recorded heartbeat deadline to decide when another attempt is eligible. Check oldest eligible work, compatible pollers, free slots, and heartbeat age together. [Worker polling and health checks](#worker-polling-and-health)

### Completion and retry after lease expiry

![Attempt 1 creates the control plane but loses its response. The lease expires. Attempt 2 uses the same provider request key and recovers the resource ID. A late completion from attempt 1 is rejected.](assets/workflow-engine-hld/06-expired-lease.svg)

**(1)** Attempt 1 sends the provider key `c123:control-plane:create`. The provider creates a control plane, but the engine receives no completion. **(2)** The lease expires. The shard records the attempt's timeout and a retry deadline. After backoff, it grants attempt 2 a new token.

**(3)** Attempt 2 uses the same provider key. If the provider supports this key, the request returns the previous resource or the worker looks up the operation by its recorded identity. A late `Complete` from attempt 1 fails the shard's attempt and lease checks. **(4)** The accepted completion records the resource ID, closes `a42`, and schedules work for the node pools in one transaction. Retry of that same accepted completion can return the recorded receipt.

A request timeout at the provider leaves an unknown outcome. A retry key only protects the operation for as long as the provider honors it. For providers that lack deduplication, use a unique resource identity with a reliable lookup, or mark the activity for reconciliation when the outcome remains uncertain. If the provider returns an asynchronous work request, save its ID and verify its terminal result before enabling dependent work. Compensation needs an identified resource and ownership check before deleting it. The engine's lease protects its own writes. Provider-side idempotency or fencing protects the side effect. [Idempotency across external effects](../06-consistency/06-idempotency-for-external-effects.md)

## 11. Timers, callbacks, and operator actions

### Durable waits and retries

A workflow can spend hours waiting for a provider without holding a worker. After a retryable health probe failure, `r123` records a timer ID, its deadline, and the action to take when it fires. A scanner reads due timers from a time index and asks the owning shard to fire them. The shard verifies that the timer is still pending and checks its generation and deadline. In one commit it consumes the timer, appends the fact that it fired, and makes the next probe eligible. A repeated scan finds the timer already consumed.

Use exponential backoff, jitter, and a maximum number of attempts. An expired heartbeat, an activity that ran too long, and a task that waited too long in the queue are different failures. Record them separately so operators can distinguish a dead worker from insufficient capacity. Put a deadline on the whole run and on callback waits as well.

For periodic runs, assign each planned occurrence a stable start key derived from the schedule ID and intended fire time. Store the next due occurrence and choose a catch-up policy such as skip missed occurrences, run one, or run a bounded backlog. Set an overlap policy for runs that last longer than the interval. Throttle due work after a restart so timers and retries do not flood the same worker pool.

### Callbacks and signals

Some tenants require approval before provisioning. Use a saved wait in that variant of the definition.

![The shard commits approval wait w8 and its deadline. The approval callback and the deadline both attempt to resolve w8. The shard accepts the first valid resolution and records one next state.](assets/workflow-engine-hld/07-callback-race.svg)

**(1)** The engine commits wait `w8` and its deadline, then gives the approver a scoped callback token. **(2)** A callback and a timer may both arrive at the shard near the deadline. The shard checks the current wait, expiry, and token scope in its transaction. **(3)** If approval wins, the transaction consumes the token, records the outcome, and enables the next step. If time runs out first, the timeout path owns that transition. Retrying a consumed callback can return its recorded receipt.

A signal is an authenticated event addressed to a run. Give it a sender-provided event ID and record it before acknowledging. Define whether a signal received before a matching wait is buffered, refused, or handled by a different branch. Scope callback tokens to the tenant, run, wait, and expiry. Store a token hash and keep the token out of logs. [Step Functions callback task tokens](https://docs.aws.amazon.com/step-functions/latest/dg/connect-to-resource.html#connect-wait-token)

### Cancellation, pause, and redrive

Cancellation records an operator or client request and stops scheduling ordinary new work. Workers already holding leases get a cooperative cancellation request. The owning service checks the provider before declaring an uncertain resource gone. If the plan requires cleanup, the engine schedules it as activities with their own timeouts and retry policies.

A pause stops new dispatch for the run. It can still receive results from work that was already leased. Choose and document how absolute deadlines behave while paused. A force termination closes the run and can leave resources to reconcile. A redrive is an explicit request to resume eligible failed work from recorded progress. It checks the pinned definition, the state of any external effects, and the age of the recovery record. A replay reconstructs engine state from recorded history. [Step Functions redrive](https://docs.aws.amazon.com/step-functions/latest/dg/redrive-executions.html)

## 12. Parallel steps and compensation

![The provisioner starts the system and apps node pools as separate branch activities. The join opens only after both branches succeed, then schedules InstallAddons.](assets/workflow-engine-hld/08-fanout-join.svg)

**(1)** After `a42` completes, the run records one branch per requested node pool. Use stable keys for `system` and `apps`. Limit how many branch tasks can be eligible at once. **(2)** The shard records each branch outcome by branch ID. A duplicate success for `system` still leaves `apps` pending. **(3)** When every required branch has succeeded, the shard closes the join and schedules `InstallAddons` in one transaction. The join can open once.

The example handles a small number of pools in the parent run. Large fan-out can generate thousands of completions for one shard. Group work into bounded child runs and join summaries when individually tracking every result in the parent would overload it.

![The apps pool fails permanently after the system pool succeeds. Cleanup deletes the known system pool, control plane, and network, then releases capacity.](assets/workflow-engine-hld/09-compensation.svg)

**(1)** Suppose `apps` fails permanently after `system` succeeds. Before cleanup, check the state of any other leased branch whose result is unknown. **(2)** The engine schedules actions for the resources known to exist. It deletes the successful pool, then the control plane and network, and finally releases capacity. This order follows the resource dependencies. **(3)** ClusterService records `FAILED` after cleanup, or `CLEANUP_REQUIRED` if an action still needs attention.

A **compensation** is a new operation that reverses or mitigates an earlier effect. It has its own stable request identity and a durable result. Some effects can only be mitigated. If a delete cannot finish, keep the affected resource ID and cleanup status available for repair. Operators need to see the original failure and the current cleanup state together. [Saga pattern](https://learn.microsoft.com/en-us/azure/architecture/reference-architectures/saga/saga)

## 13. Shards, cells, and backpressure

![A namespace routes to Cell A, which contains independent execution shards, matching partitions, and timer scanners. Cell B serves another namespace. When Cell A's shard moves to a new owner, storage checks the new epoch.](assets/workflow-engine-hld/10-cells-and-shards.svg)

**(1)** The namespace catalog assigns each namespace to a regional **cell**, an independently deployed slice of the engine. Each cell has its own router, execution storage, dispatch path, and timer processing. A large tenant can get a dedicated cell. Workflows in Cell B can continue when Cell A's execution store is down.

**(2)** Execution shards serialize writes for their runs. Matching partitions scale by queue and tenant independently of the execution shards. A busy queue can spread ready work across partitions, while each claim and outcome still goes to the corresponding run shard. Due timers are scanned by deadline and subpartition, so no single timer owner has to scan every active run.

**(3)** Shard ownership is leased. When an owner changes, it gets a higher epoch. The storage service verifies that epoch on every mutation. A restarted owner reloads current state and resumes pending transfers and timers from durable records and checkpoints. A worker token guards one activity attempt. The shard epoch guards writes by an execution owner. The two checks solve different races. [Consensus, leases, and fencing](../06-consistency/05-consensus-leases-and-fencing.md)

### Find the first saturated resource

| Symptom | Likely constraint | Response |
| --- | --- | --- |
| State commits slow across every queue in a cell | Storage latency, hot shard, or retry write load | Check commit latency and per-shard writes. Spread virtual shards or move the tenant. |
| A single run cannot accept completions fast enough | Contention on one run | Bound fan-out. Use child runs or aggregate progress. |
| One queue's oldest eligible task grows while commits stay healthy | Worker capacity, matching, or provider concurrency | Compare poll throughput, available worker slots, claim latency, and provider errors. Split or allocate capacity at the saturated layer. |
| Timer lag spikes after an outage | Too many overdue waits in one partition or too little scanner capacity | Spread time buckets, limit catch-up, and reserve capacity for current deadlines. |
| Search gets slower with stable by-ID reads | Visibility projector or search index | Check the projection watermark and recover the index independently. |

Apply tenant quotas to starts, open runs, state writes, dispatch and payload size. Share worker slots fairly across tenants within a queue. Reserve capacity for accepted work, including results and heartbeats, before accepting more starts. Use a retry budget per dependency and probe the dependency gradually after an outage. Surface the quota reason and a retry hint when admission refuses a request.

Measure event growth per run and cap inline payload size. Archive closed history after its supported online recovery period. Keep history and blobs for active runs. For a run that grows without a natural end, use an explicit continuation checkpoint that saves the state needed for a successor run. Publish the successor and preserve enough identity to deduplicate external operations across the boundary.

## 14. Failure modes and recovery

| Failure | Expected behavior | Evidence to inspect |
| --- | --- | --- |
| ClusterService returns `202` and its workflow nanny stops | The pending local outbox survives. The next nanny sends the same start request. | Oldest pending start, request receipt, cluster-to-run link |
| Engine start commits and the response is lost | Same start key returns `r123` and its original pinned version. | Start receipt and `WorkflowStarted` |
| Execution owner crashes after committing the next activity | New owner resumes pending transfer delivery. The same activity generation can be matched again. | Owner epoch, transfer backlog, ready age |
| Worker disappears or replies late | Lease timeout permits a retry. Stale results are rejected. A provider result may still require reconciliation. | Attempt, heartbeat age, deadline, downstream request ID |
| Timer or callback is delivered twice | The run shard accepts one resolution of the pending wait. | Timer ID, wait generation, callback receipt |
| Control plane is down | Healthy cells serve installed versions and valid policy snapshots. Publishing and changes that require fresh policy wait. | Config generation, authorization freshness, plan availability |
| Visibility store is down | By-ID status and history remain available through execution storage. Search may lag. | Projection watermark, history commit rate |
| A task repeatedly fails validation or hits a provider bug | The retry budget ends. Run state and failed work are available for operator action. | Error class, attempt history, failed-task view |
| A bad definition or worker is released | Shift new traffic to a compatible version and inspect affected runs. Diagnose in-flight runs against the versions they actually pinned. | Failure rate by definition, queue, and worker version |

Track start latency, schedule-to-start age, lease expiry rate, retry rate by dependency, timer lag, and history commit latency. Record operator actions and configuration changes for audit. A working status view should identify whether a run is waiting for a worker, a timer, a callback, or explicit operator action. Inspect the run's history and the owning service's resource records before changing business state. The reconciler repairs delivery from committed work records and sends its repairs back through the run shard. [Run and attempt states](#run-and-activity-states) · [Rebuilding lost dispatch](#reconciliation-and-fault-tolerance) · [OCI WFaaS assignment dashboard, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=20558832653)

### Region loss

![Region A owns writes for the namespace. A standby in Region B follows committed state. After write authority in A ends, B restores to its durable checkpoint, reconciles uncertain work, and starts dispatching.](assets/workflow-engine-hld/11-region-recovery.svg)

**(1)** A namespace has one active region. A warm standby receives consistent replication of history, current state, start receipts, and pending work, along with the pinned plans and access to referenced blobs. Record a checkpoint through which the replica can reconstruct a run. That checkpoint determines how much recent progress is at risk.

**(2)** End the source region's write authority before promotion. Use a mechanism that both regions enforce, such as an authority lease that expires within a bounded interval and makes the source fail closed. The standby takes a new epoch only after the old authority has ended. Moving traffic alone leaves the old writer able to accept work during a partition.

**(3)** Rebuild matching and due timer indexes at the checkpoint. Revalidate leases. Some provider operations may have finished in the missing tail, so reconcile uncertain effects using stable provider keys and resource identities before redispatching them. Confirm worker capacity, credentials, and routing before resuming. Reconcile the old region before any failback.

Use backup and restore for workloads that can wait longer, and a warm standby where the recovery objectives justify it. Replicate acknowledged state synchronously if the requirement is to tolerate region loss without losing the latest accepted transition. The write path then depends on cross-region latency and connectivity. [Multi-region and disaster recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md)

## 15. Rollouts, cost, and ownership

### Definition and engine migration (S1)

Publish `v18` as another immutable definition. Deploy a compatible worker before routing `v18` work to it. Validate input and output contracts, queue names, and required policies, and run a canary through the actual dispatch path. Shift new starts through the `prod` alias only after the cell has acknowledged the compiled plan. Runs already pinned to `v17` keep their plan and a compatible worker pool for as long as they can execute or be redriven.

An alias rollback affects future starts. Identify runs already opened on `v18` through their stored definition version and keep a compatible worker available. For a run that must change versions, stop it at an explicit checkpoint, verify that its results and resource IDs can carry forward, then link it to a successor in one shard transaction. For execution-store upgrades, deploy readers that understand the new event and row formats before the engine writes them. Test replay before migration. For a cell move, copy history and pending work, catch up through a verified checkpoint, fence the old owner, and open the new owner under a higher epoch. [Version routing and run migration](#version-routing-and-migration) · [OCI WFaaS major-version upgrade notes, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=17682282251)

### Cost (S2)

Model cost per million runs as execution-store transactions, history bytes retained, queue claims, heartbeat writes, matching connections, timer processing, visibility indexing, and blob storage. Report worker CPU and provider calls separately so a team can see what the orchestration service costs and what its own work costs.

At the example scale, one million runs produce around 10 million transaction commits and 100 GB of history before replication and indexing. A retry storm raises claims and provider calls even if the same number of runs finish. Hot storage should cover active history and the online recovery window. Compress and archive closed history. Measure recovery time from an archive before deciding what can leave the hot store.

### Ownership and trust (S3)

| Owner | Responsibilities |
| --- | --- |
| Workflow platform | Definition validation and publication, namespace routing, run history, leases, retries, dispatch, and recovery |
| ClusterService | Customer API and cluster status, activity code and its provider permissions, idempotency or reconciliation, cleanup decisions |
| Shared infrastructure | Replicated databases and blob storage, network and identity services |
| Operator | Authorized redrive, termination, or compensation review. Store who acted, why, and which run or resource changed. |

Authenticate each caller as a service identity and scope its operations to a namespace. Grant worker groups only the queues they can poll. Treat a task or callback token as a capability for one attempt or wait. Apply least-privilege provider credentials to activities and managed connectors. Store references to secrets and protected payloads. Limit search to allowlisted fields and redact sensitive data in diagnostics.

### Choosing an existing engine

A managed state machine fits when the platform already has the connectors and runtime guarantees the service needs. A workflow-as-code engine fits teams that want a replayable activity-driven program and can maintain compatible workflow code. A Kubernetes-native controller fits when work is mainly a graph of Pods and the deployment model values Kubernetes reconciliation. Build an engine if tenancy, policy, retention, or integration requirements make operating a custom execution store worthwhile. [Step Functions workflow types](https://docs.aws.amazon.com/step-functions/latest/dg/choosing-workflow-type.html) · [Temporal workflows](https://docs.temporal.io/workflows) · [Argo workflow design](12-workflow-engine-argo-flavor.md)

## 16. Canonical prompts

| Prompt | Decision to emphasize |
| --- | --- |
| Provision cloud resources across several APIs | Durable acceptance, provider idempotency, and cleanup of partially created resources |
| Start an ML or batch DAG | Bounded fan-out, child runs, artifact storage, and queue partitioning |
| Run a human approval process | Durable waits, a scoped callback, timeout policy, and audit |
| Schedule recurring maintenance | Occurrence identity, overlap, catch-up, and capacity protection |
| Coordinate payment and fulfillment | Externally idempotent operations, explicit compensation, and business reconciliation |

## 17. Drill questions

1. ClusterService commits its outbox, the engine starts `r123`, and the response is lost. What does the next workflow nanny do?
<details><summary>Answer</summary>Retry with the same logical workflow ID and start idempotency key. The shard returns the stored receipt for r123. The nanny stores the run ID and marks the outbox delivered.</details>

2. A timed-out worker creates a resource. How can the second worker finish the activity without creating another resource?
<details><summary>Answer</summary>Use the same provider key or confirm the resource through a reliable lookup. The engine accepts completion from the current lease only. If the provider result remains uncertain, stop automatic retries and reconcile.</details>

3. The timer fires at the same time as an approval callback. Why does the run advance once?
<details><summary>Answer</summary>Both commands check the same pending wait on the run shard. The first valid transaction consumes it and records the result. The later command sees the consumed wait or a stale generation.</details>

4. The `prod` alias moves to `v18` and the original worker pool is retired. Why can a `v17` run still fail?
<details><summary>Answer</summary>A pinned definition preserves the plan, but its existing activities still require compatible workers. Deploy the new pool before routing new starts. Keep the old pool until old runs finish or reach an explicit migration boundary.</details>

5. A warm standby has the latest timer row, but the latest history and start receipts are missing. What needs to happen before dispatch resumes?
<details><summary>Answer</summary>Recover to a consistent checkpoint that includes the run, pending work, and receipts. Fence the previous region, rebuild dispatch from that checkpoint, and reconcile external operations whose outcomes may be in the missing tail.</details>

For a 45-minute interview, establish the API and scope, draw the two planes, and trace `r123` from the outbox to a completed activity. Use the worker-crash case to test correctness. Use one waiting or fan-out example and one scaling or regional failure to show what changes when the service grows.

## 18. Related reading

- The [original workflow engine note](11-workflow-engine-as-a-service.md) includes the longer SDK examples and reference scan. The [Argo variant](12-workflow-engine-argo-flavor.md) uses a Kubernetes controller and Pods.
- The [notification system](10-notification-system.md) covers asynchronous delivery and subscriber policies. [Distributed transactions](../06-consistency/03-distributed-transactions.md) explains the boundaries of transactions across stores.
- The cell storage model, lease claims, API examples, and capacity assumptions are design choices for this exercise. OCI WFaaS documents the operating experience behind assignment dispatch and worker compatibility. [Assignment dashboard, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=20558832653) · [Major-version upgrade notes, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=17682282251)

## 19. Appendix

<a id="storage-rows"></a>

### Storage rows

![Database rows show the published v17 definition, the prod alias, and the worker contract that accepts control-plane work.](assets/workflow-engine-hld/13-control-plane-rows.svg)

The control plane stores the **definition**, the **alias**, and the **worker contract** in distinct tables. Publishing `v18` adds a definition row. Promoting it updates the alias in a new configuration generation. A worker group authorizes an identity for particular queues and handler contracts. The namespace catalog also stores region, cell, quotas, and retention. Schedule rows store the recurrence and version selection for future starts.

![Five metadata rows for run r123 show its pinned version, ordered event, current activity attempt, transfer record, and start receipt.](assets/workflow-engine-hld/14-execution-rows.svg)

The data plane keeps the run data on one shard. These rows show `r123` after it grants attempt 1 of `a42`. The `ActivityScheduled` event records the decision to run `a42`. The activity row records the current lease and its deadline. The transfer row records delivery to matching. If matching loses its index later, the shard uses the current activity row to decide whether that transfer should be sent again.

Wait rows carry `timer_id` or `wait_id`, purpose, deadline, generation, and status. Callback rows carry a token hash. A completion receipt is keyed by `(namespace, run_id, activity_id, attempt)` and stores the accepted result and the request fingerprint. A start receipt keeps the logical workflow ID, input fingerprint, original run ID, and expiry. The application still needs a reuse policy for that logical workflow after the request receipt expires.

<a id="api-and-sdk-examples"></a>

### API and SDK calls

![Three callers use different API groups. Deployment publishes and promotes definitions. ClusterService starts and queries runs. Workers poll, heartbeat, and submit outcomes.](assets/workflow-engine-hld/15-api-boundaries.svg)

Deployment automation publishes definitions, configures schedules and worker groups, and changes aliases. ClusterService calls `StartWorkflow` and may send a signal or cancellation. Operators can read history, search runs, and issue authorized resume, redrive, or termination commands. Workers use `PollTask`, `Heartbeat`, `CompleteTask`, and `FailTask`.

```json
{
  "namespace": "cluster-vending-prod",
  "workflow_type": "create_cluster",
  "alias": "prod",
  "workflow_id": "cluster:c123:create",
  "idempotency_key": "create:c123:request-88421",
  "input": {
    "cluster_id": "c123",
    "region": "us-ashburn-1",
    "node_pools": [{"pool_name": "system"}, {"pool_name": "apps"}]
  }
}
```

The response records `run_id=r123` and `definition_version=17`. A retry with the same key and request returns that receipt. The worker SDK manages transport retries, poll cancellation, and heartbeat delivery. The handler executes the business operation and resolves uncertain provider results.

<a id="definition-and-worker-contract"></a>

### Definition construction and fields

![Definition creation starts with YAML or a typed SDK plan. The control plane validates and compiles it, stores an immutable candidate, installs it in the cell, and promotes the alias after a canary with compatible workers.](assets/workflow-engine-hld/16-definition-publish.svg)

**(1)** The ClusterService team defines the plan and implements its handlers. A typed SDK can build the same plan as YAML. The author chooses the entry step and names each step and edge. **(2)** The control plane checks reachability, the schemas at each boundary, allowed queues, and limits on deadlines, retries, loops, and fan-out. It also checks that failure paths and terminal states are defined. Normalize the plan, hash its content, and publish it as immutable `v17`. Publishing the same content under an existing version can return the existing artifact. A conflicting checksum needs a new version.

**(3)** The target cell installs the compiled plan and reports its generation. Deployment checks authorized workers can still serve the required contracts. **(4)** Start a canary by explicit version and exercise the real claim, handler, and completion path. Promote `prod` only after the canary and readiness checks pass. Step Functions also publishes immutable versions and accepts version or alias at start. [Step Functions state machine versions](https://docs.aws.amazon.com/step-functions/latest/dg/concepts-state-machine-version.html)

![A v17 definition and its CreateControlPlane step show the input schema, entry step, step ID, handler contract, input and output, next step, retry and timeout, and compensation.](assets/workflow-engine-hld/17-definition-fields.svg)

The **definition** carries identity, version, input schema, entry step, and run deadline. A **step** carries a stable ID, type, queue or capability, typed input and output mappings, allowed next states, and policies. The policies cover timeout, retryable outcomes, backoff, retry limits, and compensation. For fan-out, also record the collection expression, branch identity, parallelism limit, and join rule. Use secret references for credentials.

In the example, `CreateControlPlane` reads `cluster_id` and `region` from the run input. `ControlPlaneResultV1` returns the provider resource ID that the next steps use. `cluster.controlplane.create.v1` selects workers compatible with that contract. The engine resolves defaults when it compiles the plan so retries use the same settings throughout the run. Authorization and revocation still follow live policy.

```yaml
namespace: cluster-vending-prod
workflow: create_cluster
version: 17
input_schema: CreateClusterInput
start_at: ReserveCapacity
run_timeout: 3h
steps:
  - id: ReserveCapacity
    queue: cluster.capacity.reserve.v1
    compensate: ReleaseCapacity
    next: CreateNetwork
  - id: CreateNetwork
    queue: cluster.network.create.v1
    output_schema: NetworkResultV1
    compensate: DeleteNetwork
    next: CreateControlPlane
  - id: CreateControlPlane
    type: activity
    queue: cluster.controlplane.create.v1
    handler_contract: CreateControlPlaneV1
    input_schema: ControlPlaneRequestV1
    input:
      cluster_id: input.cluster_id
      region: input.region
    output_schema: ControlPlaneResultV1
    start_to_close_timeout: 45m
    heartbeat_timeout: 60s
    retry:
      max_attempts: 3
      initial_backoff: 10s
      max_backoff: 5m
      jitter: true
    compensate: DeleteControlPlane
    next: CreateNodePools
  - id: CreateNodePools
    type: foreach
    for_each: input.node_pools
    branch_key: pool_name
    max_parallelism: 20
    join: all_successful
    queue: cluster.nodepool.create.v1
    compensate: DeleteNodePool
    next: InstallAddons
  - id: InstallAddons
    queue: cluster.addons.install.v1
    next: WaitForHealthy
  - id: WaitForHealthy
    probe_queue: cluster.health.probe.v1
    retry_on: NOT_READY
    next: MarkReady
  - id: MarkReady
    queue: cluster.status.mark-ready.v1
    end: true
```

<a id="version-routing-and-migration"></a>

### Version routing and run migration

![After prod routes new starts to v18, r123 stays on v17 and reaches v1-compatible workers. A new run r200 uses v18 and v2-compatible workers. A separate checkpoint path links r123 to v18 successor r124 only if its state can be carried forward.](assets/workflow-engine-hld/18-version-and-migration.svg)

**(1)** Move `prod` from `v17` to `v18` only after compatible workers and the candidate plan are ready. Suppose `v18` requires a new `network_id` field in the control plane handler request. Register `CreateControlPlaneV2` on `cluster.controlplane.create.v2`. **(2)** Existing `r123` keeps `v17` and can still reach workers for contract 1. A new `r200` pins `v18` and uses contract 2. A compatible binary may advertise both. The stored definition version controls the plan, and the handler contract controls which workers can execute a task.

An alias rollback routes future starts back to `v17`. Keep contract 2 workers available for runs already on `v18`. Track eligibility and oldest ready age by definition and handler contract. To retire an old pool, check running and waiting runs, outstanding leases, and runs that can still be redriven. OCI WFaaS rollout guidance documents launch-time pinning and proposes readiness gates, controlled routing, and explicit drain checks. [OCI WFaaS version rollout, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=20577565180)

**(3)** Migrate an existing run only when the team can describe a checkpoint and a mapping for its state. For `r123`, a possible checkpoint is after network creation and before the control plane task is leased. Persist the intent to pause dispatch. Drain or resolve outstanding attempts and reconcile uncertain provider effects. Map the completed network step's result into the new `network_id` input. Carry forward resource IDs and stable effect keys. Verify pending callbacks, waits, and retries can move under the new plan, or leave the run on `v17`.

On the same logical workflow shard, atomically write an audited checkpoint, close `r123` as `MIGRATED`, and create `r124` pinned to `v18`. Move the current-run pointer and schedule the successor from the verified checkpoint in that transaction. Deduplicate on `migration_id`. `DescribeRun(r123)` exposes the successor so a caller with the old ID can find it. An operator can resume the original if validation fails before the handoff. After the handoff, reconcile `r124` before any further move.

<a id="worker-polling-and-health"></a>

### Worker polling and health

![The worker manager advertises a free slot and a compatible queue contract. Matching proposes a ready task, the run shard commits a lease, and the worker sends heartbeats and a completion while holding that lease.](assets/workflow-engine-hld/19-worker-polling.svg)

**(1)** On startup the manager loads handlers and credentials. Its poll requests carry the worker identity, namespace, queue, and supported contracts. It reserves a local slot before opening a long poll and releases the slot after a no-work response or a finished assignment. Idle long polls can expire normally. Back off with jitter on transport errors or throttles.

**(2)** Matching finds an eligible ready entry. The run shard checks the current activity and commits the attempt and lease before the poll returns. An assignment carries `run_id`, `activity_id`, `attempt`, lease token, input reference, heartbeat deadline, and absolute activity deadline. A lost response leaves an assignment that its timer can expire.

**(3)** The worker runs the handler. For the example's 60-second heartbeat timeout, a 15-second heartbeat interval leaves time for a delayed renewal. Tune those values with measured network and worker delays, expected recovery time, and step deadlines. A heartbeat can record a checkpoint, such as a provider work request ID. The shard extends the deadline up to the absolute limit. Stop making new external calls once lease loss is known, then reconcile any provider operation already in flight. OCI WFaaS guidance discusses the trade-off between renewal load, detection time, and duplicate work. [OCI WFaaS operational best practices, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=13302809589)

![A worker process moves from starting to serving to draining to stopped. Process probes, poll capacity, and activity heartbeats are three different health signals.](assets/workflow-engine-hld/20-worker-state-health.svg)

A worker's process state belongs to the worker manager. In `SERVING` it can be busy enough to have zero free slots. In `DRAINING` it cancels outstanding polls and keeps renewing existing valid assignments while they finish. At its shutdown deadline it stops. A released or expired lease is handled by the run shard.

| Health question | Evidence | What it tells you |
| --- | --- | --- |
| Is the process alive and ready? | Process probe and handler initialization | The manager is running and can serve its configured contracts. |
| Is a queue getting compatible capacity? | Matching pollers, free and occupied slots, oldest eligible task | Whether workers are missing, saturated, or polling the wrong queue or contract |
| Is this assignment still healthy? | Lease deadline, last heartbeat, progress checkpoint, provider operation status | Whether one attempt may need to time out or reconcile |

Worker gauges can be stale. Assignment ownership comes from the lease row. A healthy worker can have one hung handler. A rapidly growing backlog with free slots and zero compatible polls points to routing or rollout before it points to fleet size.

<a id="workflow-nanny"></a>

### Workflow nanny

![The workflow nanny claims a pending row from the ClusterService outbox, sends StartWorkflow with a stable key, and records r123 in the source database. If it crashes, a new claim retries the same key.](assets/workflow-engine-hld/21-workflow-nanny.svg)

**(1)** The ClusterService API commits the business row and the start outbox together. The outbox stores the immutable start payload, start key, due time, and delivery state. **(2)** A nanny claims a bounded batch of due rows using a claim deadline and a generation. Its transaction ends before the remote call. The nanny sends `StartWorkflow` and treats a confirmed start receipt as success. **(3)** It records `r123` and marks the row delivered only if it still owns the claim. If a call timed out or the process died, the next claim sends the same key. A stale nanny cannot overwrite a newer claim's result.

When the engine throttles a tenant, set a later due time and reduce its launch concurrency. Track the age of the oldest pending row, claim expiries, and permanent rejections. Retry within the start-receipt window. For a much older ambiguous row, first look up the stable workflow ID or reconcile the request with the owner. Sending it with a new key can create another run.

OCI's service framework shows a service-specific nanny implemented as a workflow whose launch step delegates to a launcher library. The Network Load Balancer control plane documents queue scans and a proposal for bounded parallel launches while preserving launch identity. A team that runs the nanny as a recurring workflow needs an external bootstrap or schedule and an alert when scans stop. The row-claim scheme above runs the nanny in ClusterService's worker deployment. The engine has its own repair processes for timers and transfers of already-started runs. [OCI framework nanny launcher, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=11817791701) · [OCI Network Load Balancer workflow improvements, Confluence](https://confluence.oraclecorp.com/confluence/pages/viewpage.action?pageId=20922803078)

<a id="run-and-activity-states"></a>

### Run and activity states

![A run starts in RUNNING and may succeed, compensate, or close with a terminal reason. An activity is READY, LEASED, completed, parked for retry, or held for reconciliation.](assets/workflow-engine-hld/22-run-and-activity-states.svg)

The **run** is the business process. It can remain `RUNNING` with a wait reason while a timer, signal, or activity is outstanding. A pause blocks new ordinary dispatch. Compensation can have its own activities and waits. Record the terminal reason and any unresolved resources. A terminated run can still need provider reconciliation.

The **activity** tracks one logical step, and **attempt** tracks one try. `a42` becomes `READY` when eligible, then `LEASED` when claimed. A successful attempt closes the activity and may enable the next step. A retryable failure waits until its backoff timer makes another attempt ready. If a provider effect is uncertain and automatic retry is unsafe, record that reason and wait for reconciliation. The operator can submit verified evidence or choose an allowed next action. Each accepted outcome, timer, cancellation, or redrive uses the same run transaction rules.

<a id="reconciliation-and-fault-tolerance"></a>

### Reconciliation and fault tolerance

![The reconciler reads durable READY, LEASED, and WAIT records. It repairs lost delivery or submits due timeout and timer commands through the current run owner.](assets/workflow-engine-hld/23-durable-recovery.svg)

**(1)** After a shard owner crashes, the replacement acquires a higher epoch. It reloads the durable current state and pending work. If the current-state cache is missing, it rebuilds it from committed history and the live work records. Recovery reuses recorded results and does not call the providers through a history replay.

**(2)** The repair process finds ready activities without usable delivery, expired leases, and overdue waits. It can replay pending transfers or recreate the ready index for an activity that still needs a worker. Retain a sharded checkpoint for scans and bound their batch and replay rates. If a visibility index is lost, rebuild it independently from history. A lagged search view never authorizes a repair.

**(3)** A repair goes back through the current run owner and checks the current epoch, state, and record generation. If an old repair races a successful completion, the current record decides. A lease expiry can make another attempt eligible according to policy. A timed-out worker's provider call can still finish, so resolve uncertain effects before recovering into a new non-idempotent call.

| What failed | Repair starts from |
| --- | --- |
| Service nanny after client acceptance | Pending start outbox and stable start key |
| Matcher or its queue | Durable ready activities and transfer records |
| Worker process or heartbeat path | Current activity lease and the provider request identity |
| Timer scanner or due index | Pending timer rows and saved deadlines |
| History owner | Committed history, live work records, and a newly fenced owner |
| Entire region | Consistent standby checkpoint, authority fencing, and reconciliation of the missing tail |

<a id="assignment-and-timer-checks"></a>

### Assignment, completion, and timer checks

![Result and timer commands both enter the run shard. The shard checks its epoch and the relevant lease or timer generation, then makes one durable state transition.](assets/workflow-engine-hld/24-fenced-mutations.svg)

**(1)** The shard checks ownership on all writes. **(2)** Completion checks the attempt token and deadline. A timer command checks its pending flag, generation, and deadline. An exact duplicate of an accepted completion returns its stored receipt. **(3)** The accepted command commits history, current state, and next work together.

```text
complete(request):
    begin transaction on the run shard
        check current owner epoch
        if receipt matches this accepted completion:
            return saved result
        check leased activity, attempt, token, and deadline
        append ActivityCompleted
        close the activity and save the receipt
        record the next eligible tasks or waits
    commit

fire(timer):
    begin transaction on the run shard
        check current owner epoch
        check timer generation, pending status, and due time
        consume the timer and append TimerFired
        record the work made eligible
    commit
```

Use datastore time for deadline checks. A heartbeat can renew a live attempt and save progress in its lease row. A timeout command can replace an attempt only after checking the same row. This keeps renewal, timeout, completion, and retry consistent even when multiple servers send the commands.
