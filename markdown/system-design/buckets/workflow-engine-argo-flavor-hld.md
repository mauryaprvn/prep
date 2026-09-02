# Workflow Engine, Argo Flavor (Kubernetes-Native) HLD

> Companion to [Workflow Engine As A Service HLD](workflow-engine-as-a-service-hld.md).
> Same problem — durably advance a DAG across failures. Designed the opposite way. This note exists to make the comparison stick.

---

## The One Idea

If you forget everything else, keep this image.

> **Temporal is a tape recorder. Argo is a thermostat.**

|  | Temporal / WFASS | Argo |
| --- | --- | --- |
| **Mental model** | Append every fact. Replay the tape to recover. | Observe the room. Nudge it toward the setpoint. Forget the path. |
| **Source of truth** | The **history** of what happened. | The **current** Workflow object plus the **current** Pods. |
| **Recovery** | **Replay** the event log. | **Re-list** reality. |
| **Trigger style** | Edge-triggered (react to each transition). | Level-triggered (drive observed toward desired). |
| **Who runs a step** | A long-lived worker that polls a queue and leases the task. | A Pod that is born to run that step, then dies. |

One split — past-as-truth vs present-as-truth — drives every other difference. Where state lives. How recovery works. How it scales. What it can't do.

![Two philosophies for one problem](assets/workflow-engine-argo-flavor-hld/two-philosophies.svg)

---

## CreateCluster, the Argo Way

The companion note provisions a Kubernetes cluster with a Temporal-style engine: outbox row → `StartWorkflow` → workers long-poll `cluster.controlplane.create.v1`. Here is the same business process as an Argo Workflow.

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Workflow
metadata:
  generateName: create-cluster-      # generates a unique name = the instance id
  labels: {tenant: tenant-a, cluster-id: c123}
spec:
  entrypoint: provision
  arguments:
    parameters:
      - {name: cluster-id, value: c123}
      - {name: region, value: us-ashburn-1}

  templates:
    - name: provision
      dag:
        tasks:
          - {name: reserve,      template: reserve}
          - {name: network,      template: network,      dependencies: [reserve]}
          - {name: controlplane, template: controlplane, dependencies: [network]}
          - {name: nodepools,    template: nodepool,     dependencies: [controlplane],
             withParam: "{{workflow.parameters.node-pools}}"}      # fan-out
          - {name: addons,       template: addons,       dependencies: [nodepools]}
          - {name: healthy,      template: health,       dependencies: [addons]}
          - {name: ready,        template: mark,         dependencies: [healthy]}

    - name: controlplane
      retryStrategy: {limit: 3, backoff: {duration: 10s, factor: 2}}
      activeDeadlineSeconds: 2700                          # start-to-close = 45m
      container:
        image: registry.internal/cluster/controlplane:v17
        args: ["--cluster-id={{workflow.parameters.cluster-id}}"]

  onExit: compensate                                       # exit handler ≈ saga compensation
```

Three things to notice, in order:

1. **No queue, no worker, no lease.** When `controlplane` is ready, the controller creates a **Pod** named deterministically from the workflow and node. The Pod *is* the work. There is nothing for a worker to pull.
2. **The "durable start" is just a row in etcd** — the `Workflow` object itself — guarded by the Kubernetes API server. No separate `StartWorkflow` RPC, no outbox required.
3. **Versioning is an image tag** (`controlplane:v17`). There is no immutable definition record with an alias; the running `Workflow` already captured its spec.

---

## Same Problem, Opposite Answer

**What is genuinely the same.** Both are real workflow engines, not queues. Both have:

- DAGs with branches, fan-out, joins
- Retries with backoff
- Timeouts
- Compensation
- Waits for external events
- Schedules
- Concurrency limits
- An out-of-band store for big payloads

**What is different — and why.**

| Dimension | Temporal / WFASS | Argo | Root cause |
| --- | --- | --- | --- |
| **Source of truth** | Event history in a sharded DB | `Workflow.status.nodes` in etcd | Tape recorder vs thermostat |
| **Recovery** | Replay events | Re-list Pods | Edge vs level |
| **The brain** | Many history shards, each leased | One controller, leader-elected | Engine-owned DB vs K8s operator |
| **Running a step** | Long-lived worker polls a queue | Ephemeral Pod created by the controller | Worker pull vs Pod per node |
| **Determinism rules** | Workflow code must be deterministic | None — there is no replay | Replay needs determinism |
| **Long timers** | Durable timer wheel (millions of sleeps) | `suspend` + requeue (anti-pattern at scale) | Timers are first-class in Temporal |
| **Fencing** | Lease token + attempt | **Deterministic Pod name** | Different primitives |
| **Scale ceiling** | Millions of open executions, years long | etcd ~1.5 MiB / Pod churn / one leader | etcd isn't an execution store |
| **Multi-tenancy** | Engine namespaces + cells + quotas | Kubernetes Namespace + RBAC + ResourceQuota | Reuse cluster tenancy |

The most important row is **the brain**. Temporal scales the engine by sharding execution state across many owners. Argo scales by running one controller and pushing the hard work down into Kubernetes — the API server, etcd, and kube-scheduler. That trade is the whole story in one sentence.

---

## Architecture

![Argo Workflows architecture](assets/workflow-engine-argo-flavor-hld/argo-architecture.svg)

Four layers, read top to bottom:

1. **Entry.** `kubectl`, the `argo` CLI, the `argo-server` API/UI, or an Argo Events Sensor. All of them just create or patch a `Workflow` object through the Kubernetes API. There is no separate "Start API"; the API server + etcd are the durable front door.
2. **Brain.** The `workflow-controller`. Shared informers watch `Workflow` and `Pod` resources, feed a rate-limited workqueue, and call `operate(wf)` once per workflow per pass. Only **one leader is active**; standbys wait for the leader lease.
3. **Hands.** For each runnable node, the controller creates a **Pod**. The kube-scheduler places it. The Pod is the worker. It is ephemeral.
4. **Memory.** etcd holds the object and its `status`. When `status.nodes` gets too big, Argo compresses it, then offloads it to a SQL database. Completed workflows are archived to that same database so they can leave etcd.

The companion data plane has a shard router, history service, state store, event store, matching, timers, visibility — a full bespoke stack. Argo collapses all of that into one sentence: **the API server is the bus, etcd is the store, the controller is the decider, a Pod is the worker.**

---

## The Reconcile Loop, In Plain English

One pass through `operate(wf)`:

```text
1. Read the Workflow object (from the informer cache).
2. LIST the Pods owned by this workflow.        ← observe reality
3. For each node:
     a. If its Pod exists, copy the Pod's phase into status.nodes[node].
     b. If the node is runnable and its Pod does NOT exist, CREATE it.
        Pod name = hash(workflow, node) → duplicate CREATE hits AlreadyExists.
4. Recompute the workflow phase from the node tree.
5. PERSIST status back to the Workflow.          ← optimistic CAS on resourceVersion
6. Requeue the workflow (after a delay for retries / suspends / timers).
```

Two properties make this safe without an event log.

**Level-triggered means crash-tolerant by construction.** If the controller dies between step 3 and step 5, the next leader simply re-LISTs the Pods and sees the same reality. There is nothing to replay and nothing to lose. A thermostat that reboots just reads the temperature again.

**Deterministic Pod names are the fencing token.** Temporal stops a stale worker completion with a lease token + attempt number. Argo stops a duplicate dispatch because the second `CREATE` of the same Pod name fails with `AlreadyExists`. **The name *is* the idempotency key.**

The price: every meaningful transition is a write to one Kubernetes object, and every progress check is a Pod LIST. Workflow throughput is coupled to etcd write throughput and Pod count.

---

## Where State Lives — and the etcd Ceiling

State is not in an engine-owned database. It is the `status` of the `Workflow` custom resource, in etcd. Elegant for small/medium workflows. Dangerous for large ones, because **etcd caps a single object at ~1.5 MiB**.

Argo's tiered response — worth memorizing, because it explains why a SQL database shows up in a "Kubernetes-native" system:

| Stage | What happens | When |
| --- | --- | --- |
| **Inline** | `status.nodes` lives in the object | Small workflows (most) |
| **Compress** | Serialize + gzip into `status.compressedNodes` | Status approaches the etcd limit |
| **Offload** | Write node status to Postgres/MySQL; keep a pointer in etcd | Compressed status still too large |
| **Archive** | Move completed workflows out of etcd into the SQL store | `ttlStrategy` / archive policy |

The SQL database here plays the role the event-history store plays in Temporal — but only as **overflow and archive**, not as a primary always-on source of truth. etcd is the primary.

> **A workflow whose live state cannot fit in ~1.5 MiB is a smell in Argo and a non-event in Temporal.** Wide fan-outs, huge inline parameters, or thousands of nodes push you toward offload, archive, or a different engine.

The ceiling in numbers:

```text
One node's status entry ≈ ~1 KB
  ⇒ a 1 000-node fan-out ≈ 1 MB status object — already brushing the 1.5 MiB cap
etcd practical DB size ≈ 8 GB, SHARED with everything else in the cluster
  ⇒ a few thousand live medium workflows cluster-wide — not millions
Pods: one pod per step ⇒ 1 M steps/day ÷ 100 K ≈ 12 pod creations/s sustained
  — fine for the scheduler, but every pod is more churn on the same etcd
```

Compare: Temporal's sharded SQL holds millions of open executions comfortably; Argo's brain shares an 8 GB coordination store with the whole cluster. That is the ceiling, quantified.

---

## Anatomy of a Node: One Pod, Three Containers

The most Argo-specific mechanic. There is no worker SDK — there is the **emissary executor**, injected into every step Pod.

![Anatomy of an Argo node](assets/workflow-engine-argo-flavor-hld/argo-anatomy.svg)

Three containers do the job the worker SDK does in Temporal:

- **init** — loads input artifacts and parameters from the artifact repository; copies the `argoexec` binary into a shared `emptyDir`.
- **main** — your image, your business logic. The emissary wraps your command as **PID 1**, so it can capture exit code, stdout, and forward signals.
- **wait** (emissary sidecar) — saves output artifacts, records output parameters, lets the controller read the result from Pod status.

What the worker SDK *hid* in WFASS (poll → lease → heartbeat → complete, with stale-completion rejection) is replaced by what **Kubernetes already provides**: the kubelet runs the Pod, reports its status, restarts or evicts it, and the controller reconciles whatever it observes. Argo deliberately does **not** re-implement leasing and heartbeats. It borrows the Pod lifecycle.

> In Temporal the worker comes to the work. In Argo the work is born as a worker — a Pod that exists only to run one node, then dies.

---

## The Rosetta Stone

Keep this translation table. It makes any Argo↔Temporal conversation fast.

| Concept | Temporal / WFASS | Argo |
| --- | --- | --- |
| Definition | Workflow definition `vN` | `WorkflowTemplate` |
| Running instance | Workflow execution | `Workflow` object |
| Recorded progress | Event history | `status.nodes[]` |
| Unit of work | Activity task | Node (backed by a Pod) |
| Dispatcher | Matching service + task queue | kube-scheduler + controller |
| Doer | Worker process (long-poll) | Pod's main container |
| Sidecar plumbing | Worker SDK | Emissary executor |
| Source-of-truth store | Sharded history DB | etcd (+ SQL offload) |
| Wait for event | Signal / callback token | `suspend` / Argo Events Sensor |
| Schedule | Cron start (timer service) | `CronWorkflow` |
| Compensation | Compensating activity | `onExit` exit handler |
| Concurrency guard | Per-queue concurrency, quotas | `synchronization` (semaphore / mutex) |
| Public API + UI | Frontend + visibility | `argo-server` + Archive |
| Event ingress | Signal API | Argo Events (EventSource → EventBus → Sensor) |

---

## Where Argo Falls Short

Three places Argo's design choices show their seams. Naming them is the staff signal — it's the difference between "I know Argo" and "I know *when not to* use Argo."

### Long sleeps and idle waits

Temporal treats time as first-class. A durable timer service (wheel + buckets) scales to millions of sleeps, retries, and deadlines. A workflow can sleep for a year cheaply because the sleep is a row in a timer table.

Argo has no timer wheel. A sleeping workflow is a **live object in etcd**, and a long backoff means the controller keeps requeuing it. Ten million workflows each "sleeping a year" is a Temporal non-event and an Argo anti-pattern.

> Argo is excellent at *"run this DAG to completion now."*
> Argo is poor at *"hold ten million executions idle for months."*

### Horizontal scale of the brain

- **One active controller.** Multiple replicas exist for HA, but only the leader operates. The leader's reconcile throughput is a hard ceiling.
- **Sharding is by namespace / instanceID, not by load.** You scale out by running separate controllers, each scoped to a namespace or claiming workflows by an `instanceID` label. That partitions **tenants**, not **hot workflows**. A single huge namespace can't be split across controllers today.
- **etcd and the API server are the shared bottleneck.** Every transition is an object write. Every reconcile is a Pod LIST.
- **Per-step overhead is seconds, not milliseconds.** Pod scheduling and image pull dwarf the cost of waking up a warm long-poller.

> Temporal scales the engine. Argo scales the cluster.

### Versioning mid-flight

Temporal makes versioning a first-class hard problem because executions outlive deployments by months. Argo sidesteps it because workflows don't live that long:

- The image tag versions the **logic**.
- A `WorkflowTemplate` reference versions the **shape**.
- A running `Workflow` already captured its resolved spec — changing the template does not mutate in-flight runs.
- No replay means no determinism markers, no Temporal-style patch / `GetVersion`. You also cannot live-migrate logic into a running execution.

If the prompt stresses *"evolve the business process while a million executions are mid-flight for weeks,"* that is Temporal's strength and Argo's non-goal.

---

## The Decision Rule

Two questions get you 90% of the answer:

1. **Is each step naturally a container image?**
2. **Does an execution finish in hours, not months — and is most of that time spent working, not waiting?**

If both are **yes** → **Argo**. Pipelines, CI/CD, ML, batch DAGs, infra automation.

If both are **no** → **Temporal / Step Functions**. Long-running business processes, human-in-loop, signals, seconds → 1 year, millions idle.

If they're mixed → **run both side by side**. Argo for pipelines, Temporal for durable processes. The trap is forcing one engine to do the other's job.

---

## Failure Modes (Quick Reference)

| Failure | Expected behavior |
| --- | --- |
| Controller leader crashes | Standby wins lease, re-LISTs Pods, resumes. No replay. |
| Controller restarts mid-`operate` | Next pass re-derives state; resourceVersion blocks stale writes. |
| Step Pod evicted / node drained | Pod gone → retry per `retryStrategy` (new Pod, new name). |
| Container OOM or non-zero exit | Node `Failed` → retry or `onExit` runs. |
| Duplicate dispatch | Second Pod `CREATE` → `AlreadyExists`. No double-run. |
| etcd object > ~1.5 MiB | Compress → offload to SQL. Misconfigured → workflow errors. |
| API server throttling | Reconciles slow cluster-wide. Latency rises. |
| Artifact repo down | Steps that load/save artifacts fail. Pure-compute may proceed. |
| Emissary wedged | Node stranded until `activeDeadlineSeconds` fires. |
| Argo Events bus down | New event-driven workflows aren't created. Running ones unaffected. |

The pattern: **Argo's failures are Kubernetes failures.** You debug them with `kubectl get pods`, eviction events, and etcd metrics — not with an engine-specific history viewer.

---

## Sound Bites

- Temporal is a tape recorder. Argo is a thermostat.
- Edge-triggered replay vs level-triggered reconcile. Every other difference falls out of that.
- In Temporal the worker comes to the work. In Argo the work is born as a Pod.
- The deterministic Pod name *is* the idempotency key. `AlreadyExists` is Argo's fencing token.
- A workflow that can't fit in 1.5 MiB is a smell in Argo and a non-event in Temporal.
- Temporal scales the engine. Argo scales the cluster.
- Argo is great at *"run this DAG now."* Poor at *"hold a million runs idle for months."*
- Argo's failures are Kubernetes failures. You debug them with `kubectl`.

---

## Sources

- Argo Workflows architecture: https://argo-workflows.readthedocs.io/en/latest/architecture/
- Workflow concepts: https://argo-workflows.readthedocs.io/en/latest/workflow-concepts/
- Workflow executors (Emissary): https://argo-workflows.readthedocs.io/en/latest/workflow-executors/
- Offloading large workflows (etcd limit): https://argo-workflows.readthedocs.io/en/latest/offloading-large-workflows/
- High availability (leader election): https://argo-workflows.readthedocs.io/en/latest/high-availability/
- Scaling the controller: https://argo-workflows.readthedocs.io/en/latest/scaling/
- Managed namespace / instanceID sharding: https://argo-workflows.readthedocs.io/en/latest/managed-namespace/
- Retries: https://argo-workflows.readthedocs.io/en/latest/retries/
- Synchronization: https://argo-workflows.readthedocs.io/en/latest/synchronization/
- CronWorkflows: https://argo-workflows.readthedocs.io/en/latest/cron-workflows/
- Suspend templates: https://argo-workflows.readthedocs.io/en/latest/walk-through/suspending/
- WorkflowTemplates: https://argo-workflows.readthedocs.io/en/latest/workflow-templates/
- Configuring the artifact repository: https://argo-workflows.readthedocs.io/en/latest/configure-artifact-repository/
- Argo Events: https://argoproj.github.io/argo-events/
- Sunsetting the Docker executor (why Emissary): https://blog.argoproj.io/sunsetting-docker-executor-support-in-argo-workflows-77d352d601c
- Kubernetes controllers (reconcile / level-triggered): https://kubernetes.io/docs/concepts/architecture/controller/
- Companion note (Temporal / Step Functions flavor): [workflow-engine-as-a-service-hld.md](workflow-engine-as-a-service-hld.md)
