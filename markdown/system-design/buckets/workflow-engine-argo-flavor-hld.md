# Workflow Engine, Argo Flavor (Kubernetes-Native) HLD

> Companion to [Workflow Engine As A Service HLD](workflow-engine-as-a-service-hld.md).
> That note designs a Temporal / Step-Functions-style engine: an append-only event log, a sharded history service, and workers that long-poll task queues. This note designs the **same capability the opposite way** — the way Kubernetes Argo Workflows does it — and spends most of its effort on *why the two designs diverge*.

## Interview Positioning

The weak answer is "Argo is just Temporal running on Kubernetes." It is not. They solve the same problem — **durably advance a DAG of steps across failures** — but they sit on opposite ends of one axis:

> **How do you remember what a workflow has done so far?**
>
> - **Temporal / WFASS** remembers the **past**: an immutable event history is the source of truth, and recovery means *replaying* it. This is **edge-triggered** orchestration.
> - **Argo** reconciles the **present**: the live `Workflow` object plus the live Pods *are* the truth, and recovery means *re-observing* them. This is **level-triggered** orchestration.

A staff answer threads that one distinction through every component: storage, recovery, scheduling, scaling, versioning, and failure modes all fall out of it. If you can derive the architecture from the trigger model instead of memorizing two diagrams, the comparison becomes easy.

## The One Idea To Remember

If you forget everything else, keep this pair:

> **Temporal is a tape recorder. Argo is a thermostat.**

| | Tape recorder (Temporal / WFASS) | Thermostat (Argo) |
| --- | --- | --- |
| Mental model | Append every fact; replay the tape to rebuild state. | Observe the current temperature; nudge toward the set point; forget the path taken. |
| Source of truth | The **history** of what happened. | The **current object** plus the **current Pods**. |
| Recovery | Replay events into the same decisions. | Re-list reality and reconcile the difference. |
| Trigger style | **Edge-triggered**: react to each transition. | **Level-triggered**: drive observed state toward desired state. |
| "Where is my state?" | In a sharded event-history database the engine owns. | In `etcd`, as the `status` of a Kubernetes custom resource. |
| Who runs a step | A long-lived worker that **polls** a task queue and leases the task. | A **Pod that is born** to run exactly that step, then dies. |

Everything below is an elaboration of that table. The metaphors are load-bearing: a thermostat does not care how the room got cold, only that it is cold *now* — which is exactly why Argo can crash, restart, list Pods, and keep going without an event log.

![Two philosophies: event-sourced engine versus level-triggered controller](assets/workflow-engine-argo-flavor-hld/two-philosophies.svg)

## Concrete Example First: CreateCluster, the Argo Way

The companion note provisions a Kubernetes cluster with a Temporal-style engine: `ClusterService` writes an outbox row, a launcher calls `StartWorkflow`, and service-owned workers poll `cluster.controlplane.create.v1`. Let us run the **same business process** through Argo so the contrast is concrete, not abstract.

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Workflow
metadata:
  generateName: create-cluster-          # → create-cluster-7fz9k (the instance id)
  labels:
    tenant: tenant-a
    cluster-id: c123
spec:
  entrypoint: provision
  arguments:
    parameters:
      - {name: cluster-id, value: c123}
      - {name: region, value: us-ashburn-1}
      - {name: k8s-version, value: "1.30"}
      - {name: node-pools, value: '[{"name":"system","size":3},{"name":"apps","size":6}]'}
  templates:
    - name: provision
      dag:
        tasks:
          - {name: reserve-capacity,  template: reserve}
          - {name: create-network,    template: network,       dependencies: [reserve-capacity]}
          - {name: create-controlplane, template: controlplane, dependencies: [create-network]}
          - {name: create-nodepools,  template: nodepool,       dependencies: [create-controlplane],
             withParam: "{{workflow.parameters.node-pools}}"}      # fan-out
          - {name: install-addons,    template: addons,         dependencies: [create-nodepools]}
          - {name: wait-healthy,      template: health,         dependencies: [install-addons]}
          - {name: mark-ready,        template: mark,           dependencies: [wait-healthy]}
    - name: controlplane
      retryStrategy: {limit: 3, retryPolicy: OnTransientError, backoff: {duration: 10s, factor: 2}}
      activeDeadlineSeconds: 2700          # start-to-close timeout = 45m
      container:
        image: registry.internal/cluster/controlplane:v17
        command: [provision-controlplane]
        args: ["--cluster-id={{workflow.parameters.cluster-id}}"]
  onExit: compensate                       # exit handler ≈ saga compensation
```

The shape is recognizable — a DAG with retries, timeouts, fan-out, and an exit handler. But notice what is **missing** and what is **new**:

- **No task queue, no worker registration, no lease token, no heartbeat.** When `create-controlplane` is ready, the controller creates a **Pod** named deterministically from the workflow and node. The Pod *is* the work. The kube-scheduler — not a matching service — decides which node it lands on.
- **No `StartWorkflow` RPC and no outbox is strictly required.** Submitting the workflow is `kubectl apply` (or an `argo-server` API call, or an Argo Events Sensor). The "durable start" is *a row in etcd*, guarded by the Kubernetes API server, not a row in the engine's own database.
- **The business logic is a container image (`controlplane:v17`)**, not a handler bound to a queue. Versioning is an image tag plus an optional `WorkflowTemplate` reference, not an immutable definition record with an alias.
- **`onExit` is the compensation hook.** There is no first-class saga ledger; you wire reversal as an exit handler that inspects which nodes failed.

The decoupling boundary is different too. In WFASS, the engine owns orchestration and the *service* owns the worker process. In Argo, **Kubernetes owns the runtime** (scheduling, isolation, image pull, RBAC, quotas) and the controller only owns *the decision of which Pod to create next*.

## Same Problem, Two Philosophies

This is the section an interviewer actually wants: where they overlap, and where they split.

### What is genuinely the same

Both are real workflow engines, not queues — and the companion note's boundary ("a queue delivers messages; a workflow engine owns the state machine over time") applies to both.

| Shared concern | WFASS / Temporal | Argo |
| --- | --- | --- |
| Definition vs instance split | Definition version + alias vs execution. | `WorkflowTemplate` vs `Workflow` object. |
| DAG / branch / fan-out / join | Steps, `foreach`, joins. | `dag` with `dependencies`, `steps`, `withItems`/`withParam`. |
| Retries, backoff, timeouts | Per-step retry policy + timeout types. | `retryStrategy` + `activeDeadlineSeconds`. |
| Compensation | Compensating steps. | `onExit` exit handlers. |
| Wait for external event | Signals + callback tokens. | `suspend` + resume API; Argo Events sensors. |
| Schedules | Timer service + cron starts. | `CronWorkflow`. |
| Concurrency limits | Per-queue concurrency, quotas. | `synchronization` (semaphore/mutex), `parallelism`. |
| Skip repeated work | (idempotency keys). | `memoize` (cache by key in a ConfigMap). |
| Observability is product surface | History + visibility index. | `argo-server` UI + archived workflows. |
| Large payloads go out-of-band | Blob refs in history. | Artifacts in an S3/GCS artifact repository. |

### Where they split — and why

| Dimension | WFASS / Temporal | Argo | Root cause |
| --- | --- | --- | --- |
| **Source of truth** | Append-only **event history** (sharded DB the engine owns). | **`Workflow.status.nodes`** in **etcd** (+ DB offload for big ones). | Tape recorder vs thermostat. |
| **Recovery** | **Replay** the event log → deterministic re-decision. | **Reconcile**: re-list Pods, re-derive node phases, persist. | Edge- vs level-triggered. |
| **The brain** | **History service**, horizontally **sharded** by execution; each shard owned via a lease. | **One `workflow-controller`**, **leader-elected**; one active replica drives all workflows in its scope. | Engine-owned DB shards vs a single operator over etcd. |
| **Running a step** | Put a task on a queue; a **worker long-polls** and leases it; heartbeats extend the lease. | **Create a Pod**; kube-scheduler places it; controller **watches** Pod status. | Worker-pull vs Pod-per-node. |
| **Determinism rules** | Workflow-as-code **must be deterministic** (replay safety). | **No determinism constraint** — there is no replay; state is explicit in the object. | Replay requires determinism; reconcile does not. |
| **Long waits / timers** | First-class **durable timer service** (wheel + buckets), scales to millions of sleeps. | `suspend` nodes + controller requeue; **no durable timer wheel** — long sleeps are awkward. | Timers are core to Temporal; Argo leans on Pods + requeue. |
| **Idempotent dispatch** | Idempotency key + **lease token + attempt** rejects stale completions. | **Deterministic Pod name** → create-if-not-exists is naturally idempotent. | Different fencing primitives. |
| **Scale ceiling** | Millions of **open** executions, years long. | Bounded by **etcd object size (~1.5 MiB/workflow)**, Pod churn, single-leader controller throughput. | etcd is not an unbounded execution store. |
| **Multi-tenancy** | Engine namespaces + cells + quotas. | **Kubernetes Namespaces + RBAC + ResourceQuota**; controller sharded by namespace/instanceID. | Reuse the cluster's tenancy primitives. |
| **Best-fit workload** | Long-running business processes, human-in-loop, seconds → 1 year. | CI/CD, ML & data pipelines, batch DAGs, infra automation; minutes → hours. | Pod-per-step economics. |

The single most important row is **the brain**: Temporal scales the engine by *sharding execution state across many owners*; Argo scales by *running one controller and pushing the hard scaling problem down into Kubernetes* (the API server, etcd, and the kube-scheduler). That is the whole trade in one sentence.

### The Rosetta Stone

Keep this translation table; it makes any Argo↔Temporal conversation fast.

| Concept | WFASS / Temporal term | Argo term |
| --- | --- | --- |
| The definition | Workflow definition `vN` | `WorkflowTemplate` / `ClusterWorkflowTemplate` |
| The running instance | Workflow execution | `Workflow` object (`status.phase`) |
| Recorded progress | Event history | `status.nodes[]` (node phases) |
| A unit of work | Activity task | A node backed by a **Pod** |
| The dispatcher | Matching service + task queue | kube-scheduler + the controller |
| The doer | Service worker (long-poll) | A Pod's main container |
| Sidecar plumbing | Worker SDK (poll/lease/heartbeat/complete) | **Emissary executor** (init + wait sidecar) |
| Source-of-truth store | Sharded history DB | etcd (+ Postgres/MySQL offload) |
| Wait for event | Signal / callback token | `suspend` + resume / Argo Events Sensor |
| Schedule | Cron start (timer service) | `CronWorkflow` |
| Compensation | Compensating activity | `onExit` exit handler |
| Concurrency guard | Quota / per-queue concurrency | `synchronization` semaphore/mutex |
| Public API + UI | Frontend + visibility | `argo-server` + Workflow Archive |
| Event ingestion | Signal API | **Argo Events** (EventSource → EventBus → Sensor) |

## Recommended Architecture

```mermaid
flowchart TB
    User[kubectl / CI / argo CLI] --> Server[argo-server API + UI]
    Events[Argo Events Sensor] -->|create Workflow| API[(Kubernetes API Server)]
    Server --> API
    API --> Etcd[(etcd: Workflow CR + status)]

    subgraph Control[Control loop - leader-elected]
        Informer[Shared Informers: Workflow + Pod] --> WQ[Rate-limited workqueue]
        WQ --> Operate[operate-workflow reconcile]
        Operate -->|persist status.nodes| API
        Operate -->|create / delete Pods| API
    end

    API --> Informer
    Operate -.->|offload big status| DB[(Postgres / MySQL: offload + archive)]

    subgraph Node[One node = one Pod]
        Init[init: load inputs + inject argoexec] --> Main[main: your container image]
        Wait[wait: emissary executor] -.captures outputs.-> Main
    end

    Operate -->|schedules| Sched[kube-scheduler] --> Node
    Wait -->|save / load| Artifacts[(Artifact repo: S3 / GCS / MinIO)]
    Wait -->|report result| API
```

Read it as four layers:

1. **Entry**: `kubectl`, the `argo` CLI, the `argo-server` API/UI, or an **Argo Events** Sensor — all of which just create or patch a `Workflow` object through the Kubernetes API server. There is no separate "Start API" that owns durability; the API server + etcd are the durable front door.
2. **Brain**: the `workflow-controller`. It runs **shared informers** on `Workflow` and `Pod` resources, feeds a **rate-limited workqueue**, and calls **`operate`** (the reconcile function) once per workflow per pass. Only **one leader** is active.
3. **Hands**: for each runnable node, the controller creates a **Pod**. The kube-scheduler places it. The Pod is the worker, and it is **ephemeral**.
4. **Memory**: etcd holds the object and its `status`. When `status.nodes` gets large it is compressed, then **offloaded** to a SQL database; completed workflows are **archived** to that same database so they can leave etcd.

Contrast the companion note's data plane (shard router → history service → state store + event store + matching + timers + visibility). Argo collapses most of that into **"the API server is the bus, etcd is the store, the controller is the decider, and a Pod is the worker."**

## The Reconcile Loop Is the Durable Execution Engine

The companion note's central invariant is:

> Before the engine asks the outside world to do anything, it durably records the intent. Before it advances past a result, it durably records the result.

Argo honors the **same invariant** but enforces it through reconciliation instead of an event-sourced transaction. One `operate(wf)` pass is:

```text
1. Read the Workflow object from the informer cache (etcd-backed).
2. LIST the Pods owned by this workflow (label selector). Reality, observed.
3. For each node:
     - If its Pod exists, copy the Pod's phase into status.nodes[node].
     - If the node is runnable and its Pod does NOT exist, CREATE it.
       The Pod name is a deterministic hash of (workflow, node), so
       "create" is idempotent: a duplicate operate cannot double-run it.
4. Recompute the workflow phase from the node tree (DAG dependencies).
5. PERSIST status back to the Workflow object (one optimistic update,
     guarded by resourceVersion — Kubernetes' CAS).
6. Requeue the workflow (after a delay for retries / suspends / timers).
```

Two properties make this safe without an event log:

- **Level-triggered means crash-tolerant by construction.** If the controller dies after step 3 but before step 5, the next leader simply re-LISTs the Pods and sees the same reality. There is nothing to "replay" and nothing to lose — the Pods are still running, and their existence *is* the record that the step started. A thermostat that reboots just reads the temperature again.
- **Deterministic Pod names are the fencing token.** Temporal stops a timed-out worker's stale completion with a lease token + attempt number. Argo stops a *duplicate dispatch* because the second `CREATE` of the same Pod name fails with `AlreadyExists`. The name is the idempotency key.

The price is also visible here: every meaningful transition is **a write to one Kubernetes object**, and every progress check is **a LIST of Pods**. That couples workflow throughput to etcd write throughput and to Pod count — the two ceilings we hit in scaling.

## Where State Lives, and the etcd Ceiling

State is not in an engine-owned database. It is the `status` of the `Workflow` custom resource, in etcd. That is elegant for small/medium workflows and dangerous for large ones, because **etcd caps a single object at ~1.5 MiB**.

Argo's tiered response is worth memorizing because it directly explains *why a SQL database appears in a "Kubernetes-native" system*:

| Stage | Mechanism | Trigger |
| --- | --- | --- |
| 1. Inline | `status.nodes` lives in the object. | Small workflows (most). |
| 2. Compress | Serialize + gzip into `status/compressedNodes`. | Status approaches the etcd limit. |
| 3. Offload | Write node status to **Postgres/MySQL** (`nodeStatusOffload: true`); keep a pointer in etcd. | Compressed status still too large (very wide fan-outs, thousands of nodes). |
| 4. Archive | Move **completed** workflows out of etcd into the same DB. | `ttlStrategy` / archive, to reclaim etcd. |

So the persistence database in Argo plays the role the event-history store plays in Temporal — but only as an **overflow and archive tier**, not as the primary, always-on source of truth. The primary store is still etcd. This is the cleanest example of the philosophy: *use the cluster's existing strongly-consistent store until physics forces an exception.*

The reusable lesson for the interview: **a workflow whose live state cannot fit in ~1.5 MiB is a smell in Argo and a non-event in Temporal.** Tens of thousands of fan-out nodes, or huge inline parameters, push you toward offload, archive, or a different engine entirely.

## Anatomy of a Node: One Pod, Three Containers

The most Argo-specific mechanic is how a single node executes. There is no worker SDK; there is the **emissary executor** injected into every step Pod.

![Anatomy of an Argo node: init, main, and the emissary wait sidecar](assets/workflow-engine-argo-flavor-hld/argo-anatomy.svg)

```mermaid
sequenceDiagram
    participant C as workflow-controller
    participant K as kube-scheduler
    participant P as Pod (init → main → wait)
    participant A as Artifact repo
    participant E as etcd (status)
    C->>E: persist node = Pending
    C->>K: create Pod (deterministic name)
    K->>P: schedule onto a kubelet
    Note over P: init: load input artifacts + copy argoexec binary
    P->>A: pull input artifacts
    Note over P: main: run your image; emissary wraps the command as PID 1
    Note over P: wait: emissary captures exit code + stdout + outputs
    P->>A: push output artifacts
    P-->>C: result surfaced via Pod status / annotations
    C->>E: reconcile node = Succeeded/Failed
```

Three containers do the job the worker SDK did in WFASS:

- **init container** — loads input artifacts/parameters from the artifact repository and copies the `argoexec` binary into a shared `emptyDir`. This is the analog of the SDK fetching task input.
- **main container** — your image, your business logic. The emissary wraps your command as **PID 1**, so it can capture the exit code and stdout, and forward signals for termination.
- **wait/emissary sidecar** — saves output artifacts, records output parameters, and lets the controller read the result from Pod status. This is the analog of `CompleteTask`/`FailTask` — except there is **no lease token to return**, because the Pod's identity (its deterministic name) already fences it.

What the worker SDK *hid* in WFASS (poll → lease → heartbeat → complete, with stale-completion rejection) is replaced by what **Kubernetes already provides**: the kubelet runs the Pod, reports status, restarts or evicts it, and the controller reconciles whatever it observes. Argo deliberately does **not** re-implement leasing and heartbeats; it borrows the Pod lifecycle.

> Mnemonic: **In Temporal the worker comes to the work. In Argo the work is born as a worker** — a Pod that exists only to run one node, then dies.

## Timers, Waits, and the Long-Sleep Problem

This is the sharpest *capability* difference, and a favorite interview probe.

Temporal/WFASS treats time as first-class data-plane work: a durable timer service with a near-term wheel plus long-term buckets, scaling to millions of pending sleeps, retries, and deadlines. A workflow can sleep for a year cheaply because the sleep is just a row in a timer table.

Argo has no such timer wheel. Its tools are:

| Need | Argo mechanism | Caveat |
| --- | --- | --- |
| Step timeout | `activeDeadlineSeconds` | Per node or per workflow. |
| Retry backoff | `retryStrategy.backoff` | Controller requeues after the delay. |
| Short pause | `suspend: {duration: 30m}` | Controller requeues; fine for minutes/hours. |
| Wait for approval | `suspend` (indefinite) + resume API | Human-in-loop, but the object lives in etcd the whole time. |
| Schedule | `CronWorkflow` | Creates new workflows on a cron. |

The catch: **a suspended or sleeping Argo workflow is a live object sitting in etcd**, and a long backoff means the controller keeps requeuing it. Ten million workflows each "sleeping a year" is a Temporal non-event and an Argo anti-pattern — it would pin ten million objects in etcd and ten million entries in the controller's workqueue. The staff framing:

> **Argo is excellent at "run this DAG to completion now." It is poor at "hold ten million executions idle for months."** If the dominant requirement is long, sparse waiting, that is a signal for a Temporal-style engine, not Argo.

## Retry, Timeout, and Compensation

The vocabulary maps cleanly; the enforcement does not.

```yaml
retryStrategy:
  limit: 5
  retryPolicy: OnTransientError      # Always | OnFailure | OnError | OnTransientError
  backoff: {duration: 1s, factor: 2, maxDuration: 5m}
activeDeadlineSeconds: 1800          # start-to-close timeout
```

- **Retry** creates a **new Pod** for the new attempt (a new child node under a retry node). There is no "same task, attempt 2" with a reused lease; each attempt is a fresh Pod with a fresh name. The retry node in `status.nodes` is the record of how many attempts happened.
- **Timeout** is `activeDeadlineSeconds`; on expiry the controller deletes the Pod and marks the node failed. Compare the five distinct timeout *types* in WFASS (schedule-to-start, start-to-close, heartbeat, workflow-run, callback) — Argo mainly distinguishes "node deadline" and "workflow deadline," because it has no schedule-to-start queue wait and no heartbeat protocol.
- **Compensation** is an `onExit` handler, optionally per-template. There is no saga ledger; you inspect `{{workflow.status}}` / failed nodes and run reversal steps. For `CreateCluster`, `compensate` would delete the control plane, delete the network, and release capacity — the same fan-in reversal the companion note draws, expressed as an exit DAG.

> Reusable line: **Temporal models compensation as part of the state machine; Argo models it as a teardown hook.** Both work; only Temporal makes "compensated" a first-class durable status.

## Execution Guarantees and the Exactly-Once Trap

The companion note's answer holds verbatim: **logical exactly-once progression is achievable; physical exactly-once side effects are not.** Argo just reaches the same place by a different road.

| Guarantee | What Argo provides | What you must provide |
| --- | --- | --- |
| Durable start | Object committed to etcd via the API server. | Re-submit is your responsibility (or use `generateName` carefully). |
| Logical step progression | A node runs once per deterministic Pod name; duplicate dispatch hits `AlreadyExists`. | Don't mutate node identity across reconciles. |
| Physical execution | **At-least-once**: a Pod can be evicted and retried; your container can run twice. | **Idempotent containers** (deterministic resource names, client tokens). |
| External side effect | At-least-once. | Downstream idempotency key or compensation. |
| Status visibility | Eventually consistent (informer cache lag, offload). | Read the object / archive for forensic truth. |

The trap answer, Argo edition:

> The controller guarantees a node is *dispatched* once via its deterministic Pod name and reconciled phase. It cannot guarantee your container's side effects happen once — a Pod can be evicted mid-run and a retry Pod can repeat the work. So step containers must be idempotent, exactly as activities must be in Temporal. The fencing primitive differs (Pod name vs lease token); the obligation on the workload is identical.

## Scaling and Sharding — The Real Difference

If the interviewer pushes on scale, this is where Argo's design shows its seams, and naming them is a staff signal.

- **One active controller.** HA runs multiple replicas, but **only the leader operates**; standbys wait for the leader lease. There is no per-workflow horizontal sharding of the brain the way Temporal shards its history service. The leader's reconcile throughput is a hard ceiling.
- **Sharding is by namespace / instanceID, not by load.** You scale out by running separate controllers, each scoped to a namespace (`--managed-namespace`) or claiming workflows by an `instanceID` label. That partitions *tenants*, not *hot workflows*. A single huge namespace cannot be split across controllers today.
- **etcd and the API server are the shared bottleneck.** Every transition is an object write; every reconcile is a Pod LIST. Thousands of concurrent workflows with wide fan-outs generate enormous Pod churn and watch traffic, which is felt cluster-wide, not just by Argo.
- **The kube-scheduler is your matching service.** Argo offloads placement and backpressure to Kubernetes. That is a feature (no bespoke matching layer) and a constraint (you inherit scheduler latency, quotas, and Pod startup cost — seconds of overhead *per node*, versus a worker already long-polling a warm queue).

Side by side:

| Scaling axis | WFASS / Temporal | Argo |
| --- | --- | --- |
| Brain scaling | Shard history service across many owners. | Single leader; shard by namespace/instanceID. |
| Per-step overhead | Lease a task to a warm worker (ms). | Schedule + start a Pod (seconds). |
| Hot single workflow | Spread across shards/queues. | Bounded by one object + one controller. |
| Idle-at-scale | Cheap (timer rows). | Expensive (live etcd objects). |
| The shared limit | The engine's own DB. | etcd / API server / Pod count. |

> One-liner: **Temporal scales the engine; Argo scales the cluster.** Choose based on which one your org can actually operate.

## Versioning

Temporal makes versioning a first-class, hard problem because executions outlive deployments by months. Argo mostly sidesteps it because workflows are short-lived:

- **Definitions are images + templates.** The container image tag (`controlplane:v17`) versions the *logic*; a `WorkflowTemplate` (or `ClusterWorkflowTemplate`) reference versions the *shape*. A running `Workflow` already captured the resolved spec, so changing the template does not mutate in-flight runs.
- **No replay means no determinism markers.** There is nothing equivalent to Temporal's patch/`GetVersion` markers, because Argo never replays code — it reads explicit node status. That removes an entire class of versioning bugs and removes the ability to live-migrate logic into a running execution.

> If a prompt stresses "evolve the business process while a million executions are mid-flight for weeks," that is a Temporal strength and an Argo non-goal.

## Failure Modes

| Failure | Expected Argo behavior |
| --- | --- |
| Controller (leader) crashes | A standby wins the leader lease; it re-LISTs Pods and resumes reconciling. No event replay needed. |
| Controller restarts mid-operate | Next pass re-derives state from live Pods; the optimistic `resourceVersion` update prevents a stale write. |
| Step Pod evicted / node drained | Pod disappears; controller sees it gone and retries per `retryStrategy` (new Pod). |
| Container OOM / non-zero exit | Node marked Failed/Error; retry or `onExit` runs. |
| Duplicate dispatch | Second Pod `CREATE` hits `AlreadyExists`; no double-run. |
| etcd object exceeds ~1.5 MiB | Compress, then offload node status to SQL; if misconfigured, the workflow errors. |
| Offload/archive DB down | Large or completed workflows can't persist/clean up; small live ones keep running from etcd. |
| API server throttling | Reconciles slow down cluster-wide; workflow latency rises. |
| Artifact repo unavailable | Steps that load/save artifacts fail; pure-compute steps may proceed. |
| Emissary can't report result | Controller relies on Pod status; a wedged sidecar can strand a node until timeout. |
| Argo Events bus down | New event-driven workflows aren't created; already-running ones are unaffected. |

The pattern: **Argo's failures are Kubernetes failures.** You debug them with `kubectl get pods`, eviction events, and etcd metrics — not with an engine-specific history viewer. That is either a relief or a surprise depending on the team's operational center of gravity, which is itself a design input.

## When To Use Which

The companion note's "build vs buy" becomes "which engine fits the workload." This is the S4 ("what not to build") answer.

| Choose | When the dominant requirement is | Be careful about |
| --- | --- | --- |
| **Argo Workflows** | Containerized DAGs: CI/CD, ML/data pipelines, batch, infra jobs; minutes→hours; you already run Kubernetes. | etcd object size, single-leader throughput, per-Pod startup cost, weak long-wait support. |
| **Temporal / WFASS** | Long-running, stateful business processes; human-in-loop; signals; seconds→1 year; millions idle. | Operating a sharded engine; workflow determinism; versioning discipline. |
| **Step Functions** | AWS-native managed state machines, mixed long/short classes. | Vendor lock-in, per-transition cost, service limits. |
| **Conductor** | Definition-driven orchestration with external polling workers (a middle ground). | Backend/queue tuning, operational ownership. |

Decision shortcut: **"Is each step a container, and does the run finish in hours?"** → Argo. **"Does an execution wait on humans or events for days, or live for months?"** → Temporal-class engine. Many platforms run **both**: Argo for pipelines, Temporal for durable business processes.

### Cost and team-boundary notes (S2 / S3)

- **Cost (S2)**: Argo's marginal cost is *Pods and etcd writes*. A 10,000-node fan-out is 10,000 Pod schedules + 10,000 status writes — cheap in CPU, expensive in API-server/etcd pressure and Pod startup latency. Temporal's marginal cost is *state transitions and timer rows* in its own DB. Price the workload by its node count and its idle duration, not by wall-clock.
- **Team boundary (S3)**: Argo's Conway cut is "**platform team owns the controller + artifact repo + Events; app teams own container images + templates.**" There is no worker fleet to operate per service — the trade is that app teams must ship images and accept Kubernetes as the runtime contract. In WFASS the cut is "platform owns the engine; each service owns a long-lived worker process."

## Clarifying-Question Checklist (S5)

Ask these before committing to Argo in a design round:

| Question | Why it changes the design |
| --- | --- |
| Is each step naturally a container/image? | If not (in-process steps, shared memory), Pod-per-node overhead may be wrong; Temporal activities fit better. |
| How long do executions live, and how much of that is idle waiting? | Long sparse waits punish etcd; favors a timer-based engine. |
| How wide is the largest fan-out / how big is live state? | Approaching ~1.5 MiB forces offload or a different engine. |
| Are we already operating Kubernetes at scale? | Argo inherits your cluster's reliability and your team's k8s fluency. |
| Do we need human-in-loop / external-event waits as a core feature? | Pushes toward Temporal signals or Argo Events + suspend. |
| What is the per-step latency budget? | Pod startup is seconds; warm pollers are milliseconds. |
| One huge tenant or many small ones? | Argo shards by namespace/instanceID, not by load within a namespace. |

## Migration Playbook (S1)

How an org evolves *into* Argo without downtime, and how it grows once there:

1. **Start declarative.** Run pipelines as `Workflow`/`CronWorkflow` objects; let etcd be the store. No database required yet.
2. **Add `argo-server` + Archive** when teams need history beyond etcd retention and a UI; turn on the Postgres/MySQL persistence layer.
3. **Turn on node-status offload** only when real workflows approach the etcd limit — it is opt-in because it is expensive.
4. **Shard by namespace/instanceID** as a single controller saturates: split noisy tenants into their own controller scope. This is the only horizontal lever today.
5. **Add Argo Events** when triggering shifts from cron/manual to event-driven (S3 bucket lands, Kafka message, webhook).
6. **Reach for a Temporal-class engine** when a workload needs long sparse waits, in-flight versioning, or per-workflow horizontal scale that namespace sharding can't give. Recognizing this boundary *is* the staff signal — don't bend Argo into a durable-execution platform it wasn't built to be.

## Staff-Level Sound Bites

- "Temporal is a tape recorder; Argo is a thermostat. Past-as-truth versus present-as-truth."
- "Edge-triggered replay versus level-triggered reconcile — every other difference falls out of that."
- "In Temporal the worker comes to the work; in Argo the work is born as a Pod and dies."
- "The deterministic Pod name *is* the idempotency key — `AlreadyExists` is Argo's fencing token."
- "Argo's source of truth is a Kubernetes object in etcd, not an event log the engine owns."
- "A workflow that can't fit its live state in ~1.5 MiB is a smell in Argo and a non-event in Temporal."
- "Temporal scales the engine by sharding execution; Argo scales the cluster and rides one leader."
- "Argo is great at 'run this DAG now,' poor at 'hold a million runs idle for months.'"
- "Argo's failures are Kubernetes failures — you debug with `kubectl`, not a history viewer."
- "Versioning is Temporal's hard problem precisely because its executions outlive deploys; Argo's rarely do."

## Practice Prompts

- Explain why Argo needs no event-history database but Temporal cannot live without one.
- Show how a duplicate reconcile cannot double-run a step, with no lease token in sight.
- Walk a controller crash mid-`operate` and prove no progress is lost without replay.
- Design the point at which `CreateCluster` should move from Argo to a Temporal-style engine.
- Explain why ten million "sleep for a year" executions break Argo but not Temporal.
- Map each WFASS timeout type onto its Argo equivalent and name the ones Argo lacks.
- Argue when to run both engines side by side, and which workloads go where.
- Explain how Argo achieves multi-tenancy with zero engine-specific tenancy code.

## Source Links

- Argo Workflows architecture: https://argo-workflows.readthedocs.io/en/latest/architecture/
- Argo Workflows core concepts: https://argo-workflows.readthedocs.io/en/latest/workflow-concepts/
- Workflow executors (Emissary): https://argo-workflows.readthedocs.io/en/latest/workflow-executors/
- Offloading large workflows (etcd limit, node-status offload): https://argo-workflows.readthedocs.io/en/latest/offloading-large-workflows/
- High availability (controller leader election): https://argo-workflows.readthedocs.io/en/latest/high-availability/
- Scaling the controller: https://argo-workflows.readthedocs.io/en/latest/scaling/
- Managed namespace / instanceID sharding: https://argo-workflows.readthedocs.io/en/latest/managed-namespace/
- Retries: https://argo-workflows.readthedocs.io/en/latest/retries/
- Synchronization (semaphore/mutex): https://argo-workflows.readthedocs.io/en/latest/synchronization/
- Memoization: https://argo-workflows.readthedocs.io/en/latest/memoization/
- CronWorkflows: https://argo-workflows.readthedocs.io/en/latest/cron-workflows/
- Suspend / resume templates: https://argo-workflows.readthedocs.io/en/latest/walk-through/suspending/
- Workflow templates: https://argo-workflows.readthedocs.io/en/latest/workflow-templates/
- Configuring the artifact repository: https://argo-workflows.readthedocs.io/en/latest/configure-artifact-repository/
- Argo Events overview: https://argoproj.github.io/argo-events/
- Sunsetting the Docker executor (why Emissary): https://blog.argoproj.io/sunsetting-docker-executor-support-in-argo-workflows-77d352d601c
- Architectural deep dive (Pipekit): https://pipekit.io/blog/demystifying-argo-workflows-an-architectural-deep-dive
- Kubernetes controllers (reconcile / level-triggered): https://kubernetes.io/docs/concepts/architecture/controller/
- Kubernetes API conventions, spec vs status: https://github.com/kubernetes/community/blob/master/contributors/devel/sig-architecture/api-conventions.md
- Temporal architecture (for the contrast): https://docs.temporal.io/
- Companion note (Temporal/Step-Functions flavor): workflow-engine-as-a-service-hld.md
