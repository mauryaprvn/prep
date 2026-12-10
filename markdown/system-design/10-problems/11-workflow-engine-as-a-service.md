# Workflow Engine as a Service

## Interview Positioning

Putting tasks in a queue and retrying them solves one-step asynchronous work only, and it keeps no record of how far a multi-step process has progressed. The system this prompt asks for is:

> Build a managed workflow engine that owns durable execution state, exposes a control plane for definitions, tenancy, policy, and versioning, and runs a high-throughput data plane that advances workflow instances through event history, timers, leases, retries, callbacks, and worker task queues.

This service may also be called a work engine, durable execution platform, saga orchestrator, or distributed workflow engine. A distributed job scheduler is related, but smaller: it fires work at a time. A workflow engine owns the state machine over time.

The key boundary: a queue delivers messages, a scheduler fires work at a time, but a workflow engine owns the state machine over time.

## Concrete Example First: CreateCluster

Imagine a `ClusterService` that vends Kubernetes clusters to customers.

The customer calls:

```http
POST /v1/clusters
Idempotency-Key: tenant-a:create:mobile-app:88421

{
  "name": "payments-prod",
  "region": "us-ashburn-1",
  "kubernetes_version": "1.30",
  "node_pools": [
    {"name": "system", "shape": "standard-4", "size": 3},
    {"name": "apps", "shape": "standard-8", "size": 6}
  ]
}
```

`ClusterService` should not hold the HTTP request open while it allocates capacity, creates networking, provisions a control plane, creates node pools, installs add-ons, waits for health checks, and updates customer-facing status. That process can take minutes and can fail halfway.

The service does this instead:

1. Validate the request synchronously: auth, quota, region, version, shape, and basic policy.
2. Create a `clusters` row in its own database with status `CREATING`.
3. Create a `workflow_outbox` row in the same database transaction.
4. Return `202 Accepted` with `cluster_id`.
5. A small outbox launcher reads the pending row and calls `WFASS.StartWorkflow`.
6. WFASS stores durable workflow history and schedules step work.
7. Cluster workers poll WFASS task queues and run the real business logic.
8. The final `MarkClusterReady` activity updates the `clusters` row to `ACTIVE`.

The important decoupling: WFASS does not know how to create a Kubernetes cluster. It knows how to durably schedule `cluster.controlplane.create.v1`, lease it to a worker, retry it safely, time it out, and record the result. `ClusterService` owns the domain model, database, cloud/Kubernetes clients, reconciliation logic, and customer-facing API.

The contract is easiest to see as two separate integrations: definition-time calls to the WFASS control plane, and runtime calls to the WFASS data plane.

![ClusterService to WFASS control plane and data plane contract](assets/workflow-engine-as-a-service-hld/cluster-wfass-contract.svg)

Workflow definitions live in the WFASS control plane definition store. A compiled copy is replicated into each data-plane cell so execution does not need to call the control plane for every transition.

Workflow executions live in the WFASS data plane. The data plane owns execution state, event history, timers, task queues, leases, and visibility projections. `ClusterService` stores only its own business state and correlation fields such as `workflow_id`.

The control plane receives slow-changing setup: namespace, task queues, worker identity, workflow definition version, schema, timeout/retry policy, and alias such as `prod -> v17`.

The data plane receives live execution calls: `StartWorkflow`, `SignalWorkflow`, `PollTask`, `Heartbeat`, `CompleteTask`, and `FailTask`. These calls create and advance workflow execution state.

## Problem Statement

Design a shared platform service that lets internal teams define, start, observe, and operate long-running workflows across services.

Cluster provisioning is only one consumer. The same platform can run user onboarding, payment fulfillment, ML pipelines, internal maintenance jobs, and incident runbooks. The platform should be reusable because application services should not reimplement distributed state machines, retry schedulers, timer wheels, worker leasing, and execution history for every business process.

## Requirements

### Functional

- Register versioned workflow definitions.
- Start a workflow instance with input arguments and an idempotency key.
- Advance workflows through steps, branches, parallel fan-out, joins, waits, retries, and compensation.
- Assign step work to service-owned workers through task queues.
- Support long-running activities through leases and heartbeats.
- Support timers, cron-like starts, delayed steps, callbacks, and external signals.
- Expose status, history, current state, pending tasks, retry attempts, and final output.
- Support cancel, pause, resume, terminate, retry from failed step, and replay from history.
- Provide service integrations such as HTTP, queue publish, cloud API connector, webhook callback, and event bus publish.
- Enforce tenant quotas, worker permissions, workflow-level policies, and payload limits.

### Non-Functional

- Durable: once a workflow start is acknowledged, the engine must not silently lose it.
- Highly available: no single scheduler, queue owner, or database node should block the whole service.
- Scalable: support many tenants, millions of active executions, and high state-transition volume.
- Auditable: answer "what happened and why?" from an immutable execution history.
- Idempotent by design: every external side effect must have a stable idempotency key or compensation plan.
- Operable: provide lag metrics, stuck-workflow detection, DLQs, replay tools, and per-tenant throttles.
- Evolvable: support workflow definition changes without breaking already-running executions.
- Secure: isolate tenants, protect secrets, scope callback tokens, and redact sensitive input/output.

### Explicit Non-Goals

- Replacing Kubernetes for long-running service deployment.
- Replacing a low-latency RPC path.
- Providing ACID distributed transactions across services.
- Guaranteeing exactly-once external side effects without cooperation from downstream services.
- Storing large payloads directly in workflow history.

## Clarifying Questions

| Question | Why it matters |
| --- | --- |
| Are workflows defined as DSL, code, or both? | Changes determinism, versioning, language support, and UI design. |
| Are workers hosted by teams or by the platform? | Changes blast radius, dependency ownership, and security model. |
| What is the longest execution duration? | Affects retention, timer storage, and history compaction. |
| Do steps call external systems directly? | Determines connector model, secrets, IAM, and retry semantics. |
| What guarantees are needed? | At-least-once physical execution is cheaper than exactly-once logical progression. |
| Is multi-region active-active required? | Cross-region workflow execution is much harder than regional failover. |
| How many tenants and state transitions per second? | Drives sharding, quotas, queue design, and storage choices. |

## Staff-Level Assumptions

- Internal platform for thousands of services.
- 10,000 workflow starts per second at peak.
- 100,000 state transitions per second at peak.
- 100 million workflow instances per day.
- 10 million concurrently open workflow instances.
- Workflows range from seconds to one year.
- Most custom work is executed by service-owned workers.
- The platform provides system tasks such as HTTP, wait, callback, event publish, and cloud API connectors.
- Workflow history retention is configurable, for example 30 to 365 days, with archival to object storage.
- Regional data plane first. Multi-region disaster recovery is supported, but not every workflow runs active-active by default.

## Sizing

The assumptions above become load numbers with three multiplications, and the surprise is that throughput is modest. The real product is durable state.

```text
Starts:      100 M instances/day ÷ 100 K ≈ 1 K starts/s avg, 10 K/s peak

Transitions: each workflow ≈ tens of history events (task scheduled/started/
             completed, timers, signals) ⇒ 100 K transitions/s peak
             Every transition is a transactional write + history append
             ⇒ far beyond one database (~1–10 K writes/s)
             ⇒ sharding is mandatory on day one, not an optimization

History:     100 M/day × ~50 events × ~2 KB ≈ 10 TB/day of event history
             × 30–365 d retention ⇒ 0.3–3.6 PB live
             ⇒ archival to object storage is a feature, not cleanup

In-flight:   Little's law: L = λ × W
             1 K starts/s × ~3 h avg lifetime ≈ 10 M open instances ✓
             (matches the assumption) — and every open instance may own
             durable timers ⇒ tens of millions of pending timers that must
             fire on time across crashes and shard moves

Matching:    workers long-poll; matcher throughput ≈ transitions (100 K/s)
             ⇒ the task queue is sized like a message bus, not a side table
```

## Control Plane vs Data Plane

AWS uses this distinction broadly: control planes manage administrative CRUDL-style resources, while data planes provide the service's day-to-day primary function. For workflow engines, this distinction is especially useful because definition management and live execution have very different availability and latency needs.

### Control Plane

The control plane changes what the platform knows and is allowed to do.

| Responsibility | Examples |
| --- | --- |
| Tenant and namespace management | Create namespace, map namespace to cell, configure retention and quotas. |
| Workflow definition registry | Validate, compile, version, publish, deprecate, rollback definitions. |
| Task type registry | Register task names, input/output schemas, owner service, task queue, timeout defaults. |
| Worker group management | Configure worker identity, allowed task queues, max concurrency, routing domains. |
| Policy and quota | Per-tenant starts/sec, transitions/sec, open executions, payload limits, retry budgets. |
| Connector configuration | HTTP allowlists, cloud API permissions, secret references, callback auth. |
| Deployment safety | Version aliases, canaries, compatibility checks, migration plans. |
| Admin and visibility | Search, dashboards, audit logs, stuck workflow tools, DLQ controls. |

Control-plane operations should be strongly validated, auditable, and slower is acceptable. They should not be required for every state transition.

### Data Plane

The data plane executes live workflows.

| Responsibility | Examples |
| --- | --- |
| Start ingestion | Accept `StartWorkflow`, dedupe by idempotency key, create execution history. |
| State progression | Append events, update mutable state, schedule next step. |
| Task dispatch | Place activity tasks onto task queues and match them to polling workers. |
| Leases and heartbeats | Assign work with tokens, extend leases, detect crashed workers. |
| Timers | Fire delayed steps, retries, sleeps, deadline timeouts, cron starts. |
| Signals and callbacks | Resume a blocked execution from an external event or task token. |
| Retry and compensation | Apply retry policy, schedule backoff, trigger compensating steps. |
| Visibility indexing | Project execution state into queryable search/index stores. |
| Reconciliation | Sweep stuck tasks, repair missed timers, replay histories, move poison work to DLQ. |

Data-plane operations should be horizontally scalable, partitionable, and able to keep serving existing workflows even if parts of the control plane are impaired.

## Recommended Architecture

```mermaid
flowchart LR
    Client[Client Service] --> SDK[Workflow SDK]
    SDK --> StartAPI[Start and Signal API]
    SDK --> QueryAPI[Query API]

    subgraph CP[Control Plane]
        Tenant[Tenant and Namespace Service]
        Registry[Definition Registry]
        Compiler[Validator and Compiler]
        Policy[Policy and Quota Service]
        WorkerReg[Worker and Task Registry]
        Secrets[Connector and Secret Registry]
        Admin[Admin UI and Audit]
    end

    subgraph DP[Data Plane Cell]
        Router[Shard Router]
        History[History Service]
        State[(Execution State Store)]
        Events[(Event History Store)]
        Matching[Matching and Task Queue Service]
        Timers[Timer Service]
        Callback[Callback and Signal Ingress]
        Reconciler[Sweeper and Reconciler]
        Visibility[Visibility Projector]
    end

    subgraph Workers[Service Owned Workers]
        W1[Payment Worker]
        W2[Email Worker]
        W3[Provisioning Worker]
    end

    Registry --> Router
    Policy --> Router
    WorkerReg --> Matching
    Secrets --> History

    StartAPI --> Router
    QueryAPI --> Visibility
    Router --> History
    Callback --> History
    History --> Events
    History --> State
    History --> Matching
    History --> Timers
    Matching --> W1
    Matching --> W2
    Matching --> W3
    W1 --> Matching
    W2 --> Matching
    W3 --> Matching
    Timers --> History
    Reconciler --> History
    Events --> Visibility
```

The data plane is usually deployed as many cells. A cell is a mostly independent slice of the service with its own routers, history shards, queues, timer processors, and storage partitions. The control plane assigns namespaces to cells and publishes immutable workflow definitions to them.

## Core Entities

| Entity | Definition | Example |
| --- | --- | --- |
| Namespace | Tenant isolation boundary. | `payments-prod`, `identity-staging`. |
| Workflow definition | Immutable description of states and transitions. | `create_cluster:v17`. |
| Workflow alias | Mutable pointer to a definition version. | `create_cluster:prod -> v17`. |
| Workflow instance | One running or completed execution. | `wf_01H...`. |
| Workflow input | Arguments captured when the instance starts. | `{cluster_id, tenant_id, region}`. |
| Event history | Append-only log of workflow facts. | `WorkflowStarted`, `ActivityScheduled`, `ActivityCompleted`. |
| Mutable state | Materialized current state derived from history. | current step, open activities, attempts. |
| Step or activity | A unit of work with timeout and retry policy. | `CreateControlPlane`, `CreateNodePool`. |
| Task queue | Logical queue workers poll for a task type or service. | `cluster.controlplane.create.v1`. |
| Assignment | A leased task handed to a worker. | task id plus lease token. |
| Heartbeat | Worker progress signal that extends liveness. | `50 percent uploaded`. |
| Timer | Durable wake-up for a workflow. | retry after 30 seconds. |
| Signal | External event sent to a workflow instance. | `ApprovalReceived`. |
| Callback token | Scoped token that lets an external system resume a waiting step. | one-time URL token. |
| Compensation | Undo or mitigation step after partial success. | refund after inventory reservation fails. |

## API Surface

### Control Plane APIs

```http
POST /v1/namespaces
POST /v1/workflows/definitions
POST /v1/workflows/definitions/{name}/versions/{version}:publish
POST /v1/workflows/aliases/{alias}:pointToVersion
POST /v1/task-types
POST /v1/worker-groups
POST /v1/policies/quotas
GET  /v1/audit/events
```

### Data Plane APIs

```http
POST /v1/{namespace}/executions:start
POST /v1/{namespace}/executions/{execution_id}:signal
POST /v1/{namespace}/executions/{execution_id}:cancel
POST /v1/{namespace}/executions/{execution_id}:pause
POST /v1/{namespace}/executions/{execution_id}:resume
POST /v1/{namespace}/task-queues/{queue}:poll
POST /v1/{namespace}/tasks/{task_id}:heartbeat
POST /v1/{namespace}/tasks/{task_id}:complete
POST /v1/{namespace}/tasks/{task_id}:fail
GET  /v1/{namespace}/executions/{execution_id}
GET  /v1/{namespace}/executions/{execution_id}/history
GET  /v1/{namespace}/executions:search
```

### Product API Surface Coverage

Some workflow system design prompts are phrased as a SaaS product rather than an internal platform. The engine internals remain the same, but the public surface grows around them.

| Product capability | Where it belongs in this design |
| --- | --- |
| User management | Usually delegated to company IAM or SaaS identity; represented here as namespace, service identity, RBAC, and audit. |
| Workflow CRUD | Control plane definition registry, aliases, validation, versioning, and deprecation. |
| Visual editor | Control plane UI over the definition registry and compiler. It should produce the same immutable definition artifact as API upload. |
| Mobile client | Thin client over query, approval, notification, and manual-action APIs. It should not execute workflow logic. |
| Task management | Data plane task queues, leases, heartbeats, completion, failure, retry, and DLQ controls. |
| Execution logs | Event history plus visibility index. History is source of truth; visibility is searchable projection. |
| Schedules | Timer service plus cron-start definitions. |
| Collaborators | Namespace/team membership and per-workflow RBAC. |
| Notifications/subscriptions | Visibility/event projector emits workflow events to notification channels. |
| External integrations | Connector registry, service integrations, callback tokens, HTTP/cloud API tasks, and event bus publish. |
| Analytics | Visibility index, metrics, retention store, and optional warehouse export. |
| Cache | Safe for definitions, policy, and visibility reads; unsafe as the only source of execution truth. |

Product features should not bypass the engine's correctness model. A visual editor, mobile approval screen, or notification subscription ultimately writes a validated control-plane object or sends a data-plane signal.

### Start Request

```json
{
  "workflow": "create_cluster",
  "version": "prod",
  "workflow_id": "cluster:c123:create",
  "idempotency_key": "tenant-a:create-cluster:mobile-app:88421",
  "input": {
    "cluster_id": "c123",
    "tenant_id": "tenant-a",
    "region": "us-ashburn-1",
    "kubernetes_version": "1.30",
    "node_pools": [
      {"name": "system", "shape": "standard-4", "size": 3},
      {"name": "apps", "shape": "standard-8", "size": 6}
    ]
  },
  "start_policy": {
    "if_already_running": "return_existing",
    "if_completed": "reject"
  }
}
```

The `workflow_id` is the business key for the execution. The `idempotency_key` deduplicates retries of the same start request. These are related but not identical.

## Workflow Definition Model

A DSL-first engine looks like Step Functions, Google Workflows, or Conductor.

```yaml
name: create_cluster
version: 17
input_schema: CreateClusterInput
start_at: ReserveCapacity
steps:
  ReserveCapacity:
    type: activity
    task_queue: cluster.capacity.reserve.v1
    timeout: 60s
    retry:
      max_attempts: 3
      backoff: exponential
      initial_delay: 1s
    compensation: ReleaseCapacity
    next: CreateNetwork

  CreateNetwork:
    type: activity
    task_queue: cluster.network.create.v1
    timeout: 5m
    retry:
      max_attempts: 5
      backoff: exponential
    compensation: DeleteNetwork
    next: CreateControlPlane

  CreateControlPlane:
    type: activity
    task_queue: cluster.controlplane.create.v1
    timeout: 45m
    heartbeat_timeout: 60s
    retry:
      max_attempts: 3
      backoff: exponential
    compensation: DeleteControlPlane
    next: CreateNodePools

  CreateNodePools:
    type: foreach
    items: $.node_pools
    task_queue: cluster.nodepool.create.v1
    timeout: 30m
    heartbeat_timeout: 60s
    compensation: DeleteNodePools
    next: InstallAddons

  InstallAddons:
    type: activity
    task_queue: cluster.addons.install.v1
    timeout: 20m
    next: WaitForHealthy

  WaitForHealthy:
    type: activity
    task_queue: cluster.health.wait.v1
    timeout: 30m
    heartbeat_timeout: 30s
    retry:
      max_attempts: 2
      backoff: exponential
    next: MarkReady

  MarkReady:
    type: activity
    task_queue: cluster.status.mark-ready.v1
    timeout: 30s
    end: true
```

The workflow definition is configuration. The activity implementation lives in the owning service's worker.

### DSL vs Workflow-As-Code

There are two different things people call "workflow as code."

The first is definition-as-code: Go, Java, or TypeScript code builds the same workflow definition that YAML would have described. This is what ClusterService wants for `create_cluster`: type checking, shared constants, and reviewable code, without putting business side effects inside the definition.

The second is deterministic workflow-as-code: the workflow itself is a replayable function that schedules activities. That model is powerful, but it comes with determinism rules: no direct database calls, no direct HTTP calls, no `time.Now` for decisions, no random numbers, and careful version markers.

For this note, assume ClusterService uses definition-as-code plus typed activity workers. That keeps the consuming-service integration intuitive: the definition goes to the control plane, starts and task completions go to the data plane, and business logic stays inside ClusterService workers.

### Workflow SDK Definition Example

The cluster team can also define the same workflow through a Go SDK instead of YAML. This is still definition code, not cluster provisioning code. It sends a workflow definition artifact to the WFASS control plane.

```go
package clusterworkflows

import (
	"time"

	wfass "company.internal/wfass/sdk-go"
)

func CreateClusterDefinition() wfass.Definition {
	return wfass.NewDefinition("create_cluster", 17, wfass.SchemaOf[CreateClusterInput]()).
		StartAt("ReserveCapacity").
		Activity("ReserveCapacity", wfass.ActivitySpec{
			Queue:        "cluster.capacity.reserve.v1",
			Timeout:      60 * time.Second,
			Retry:        wfass.ExponentialRetry(3, time.Second, time.Minute),
			Compensation: "ReleaseCapacity",
			Next:         "CreateNetwork",
		}).
		Activity("CreateNetwork", wfass.ActivitySpec{
			Queue:        "cluster.network.create.v1",
			Timeout:      5 * time.Minute,
			Retry:        wfass.ExponentialRetry(5, time.Second, 2*time.Minute),
			Compensation: "DeleteNetwork",
			Next:         "CreateControlPlane",
		}).
		Activity("CreateControlPlane", wfass.ActivitySpec{
			Queue:            "cluster.controlplane.create.v1",
			Timeout:          45 * time.Minute,
			HeartbeatTimeout: 60 * time.Second,
			Retry:            wfass.ExponentialRetry(3, 10*time.Second, 5*time.Minute),
			Compensation:     "DeleteControlPlane",
			Next:             "CreateNodePools",
		}).
		ForEach("CreateNodePools", wfass.ForEachSpec{
			ItemsJSONPath:     "$.node_pools",
			Queue:             "cluster.nodepool.create.v1",
			Timeout:           30 * time.Minute,
			HeartbeatTimeout:  60 * time.Second,
			Compensation:      "DeleteNodePools",
			Next:              "InstallAddons",
			MaxParallelism:    20,
		}).
		Activity("InstallAddons", wfass.ActivitySpec{
			Queue:   "cluster.addons.install.v1",
			Timeout: 20 * time.Minute,
			Next:    "WaitForHealthy",
		}).
		Activity("WaitForHealthy", wfass.ActivitySpec{
			Queue:            "cluster.health.wait.v1",
			Timeout:          30 * time.Minute,
			HeartbeatTimeout: 30 * time.Second,
			Retry:            wfass.ExponentialRetry(2, time.Minute, 10*time.Minute),
			Next:             "MarkReady",
		}).
		Activity("MarkReady", wfass.ActivitySpec{
			Queue:   "cluster.status.mark-ready.v1",
			Timeout: 30 * time.Second,
			End:     true,
		})
}
```

The SDK builder produces the same kind of immutable artifact as the DSL. The control plane stores it as `create_cluster:v17`; the data plane only receives a compiled, immutable copy.

## How ClusterService Uses WFASS

ClusterService consumes WFASS through a small SDK. It does not import the workflow engine internals, and WFASS does not import cluster business code.

### 1. Control-Plane SDK: Publish The Contract

This code is run by deployment automation, not on every customer request. It sends namespace, task queue, worker group, workflow definition, and alias specs to the WFASS control plane.

```go
package bootstrap

import (
	"context"
	"time"

	wfass "company.internal/wfass/sdk-go"
	"company.internal/cluster/workflows"
)

func ApplyWFASSConfig(ctx context.Context, cp *wfass.ControlPlaneClient) error {
	return cp.Apply(ctx, wfass.Bundle{
		Namespace: wfass.NamespaceSpec{
			Name:            "cluster-vending-prod",
			OwnerTeam:       "cluster-platform",
			Retention:       90 * 24 * time.Hour,
			MaxOpenRuns:     2_000_000,
			MaxStartsPerSec: 500,
		},
		TaskQueues: []wfass.TaskQueueSpec{
			{Name: "cluster.capacity.reserve.v1", OwnerService: "cluster-vending"},
			{Name: "cluster.network.create.v1", OwnerService: "cluster-vending"},
			{Name: "cluster.controlplane.create.v1", OwnerService: "cluster-vending"},
			{Name: "cluster.nodepool.create.v1", OwnerService: "cluster-vending"},
			{Name: "cluster.addons.install.v1", OwnerService: "cluster-vending"},
			{Name: "cluster.health.wait.v1", OwnerService: "cluster-vending"},
			{Name: "cluster.status.mark-ready.v1", OwnerService: "cluster-vending"},
		},
		WorkerGroups: []wfass.WorkerGroupSpec{
			{
				Name:            "cluster-workers",
				ServiceIdentity: "spiffe://prod/cluster-vending/worker",
				AllowedQueues:   []string{"cluster.*"},
				MaxConcurrency:  10_000,
			},
		},
		Definitions: []wfass.Definition{
			workflows.CreateClusterDefinition(),
		},
		Aliases: []wfass.AliasSpec{
			{Workflow: "create_cluster", Alias: "prod", Version: 17},
		},
	})
}
```

After this call, `create_cluster:v17` lives in the control-plane definition store. The data plane gets a compiled copy, but the source of truth for definitions remains the control plane.

### 2. Data-Plane SDK: Start An Execution

The customer API still writes ClusterService state first. The outbox launcher later turns the local row into a WFASS data-plane `StartWorkflow` call.

```go
type CreateClusterInput struct {
	ClusterID         string
	TenantID          string
	Region            string
	KubernetesVersion string
	NodePools         []NodePoolSpec
	RequestID         string
}

func enqueueCreateCluster(tx *sql.Tx, req CreateClusterRequest) (string, error) {
	clusterID := stableClusterID(req.TenantID, req.ClientRequestToken)
	workflowID := "cluster:" + clusterID + ":create"
	idempotencyKey := req.TenantID + ":create-cluster:" + req.ClientRequestToken

	input := CreateClusterInput{
		ClusterID:         clusterID,
		TenantID:          req.TenantID,
		Region:            req.Region,
		KubernetesVersion: req.KubernetesVersion,
		NodePools:         canonicalizeNodePools(req.NodePools),
		RequestID:         req.ClientRequestToken,
	}

	// Same transaction as the clusters row.
	_, err := tx.Exec(`
		insert into workflow_outbox(idempotency_key, workflow_id, workflow_name, payload, status)
		values (?, ?, 'create_cluster', ?, 'PENDING')
		on conflict(idempotency_key) do nothing`,
		idempotencyKey, workflowID, mustJSON(input))
	return clusterID, err
}

func launchCreateCluster(ctx context.Context, dp *wfass.DataPlaneClient, row OutboxRow) error {
	_, err := wfass.StartWorkflow[CreateClusterInput](ctx, dp, wfass.StartWorkflowRequest[CreateClusterInput]{
		Namespace:      "cluster-vending-prod",
		Workflow:       "create_cluster",
		Alias:          "prod",
		WorkflowID:     row.WorkflowID,
		IdempotencyKey: row.IdempotencyKey,
		Input:          mustDecode[CreateClusterInput](row.Payload),
		ConflictPolicy: wfass.ReturnExistingRun,
	})
	if errors.Is(err, wfass.ErrAlreadyStarted) {
		return nil
	}
	return err
}
```

After `StartWorkflow` commits, the execution lives in the data plane. The data plane stores an execution row, appends `WorkflowStarted` to event history, resolves `create_cluster:prod` to version `17`, and schedules the first activity task.

### 3. Worker SDK: Register Handlers, Not Engine Logic

Cluster workers use the SDK to bind task queues to local handlers. The SDK owns polling, lease tokens, heartbeat calls, stale completion handling, and complete/fail calls.

```go
func RunClusterWorkers(ctx context.Context, dp *wfass.DataPlaneClient, h ClusterHandlers) error {
	worker := wfass.NewWorker(dp, wfass.WorkerOptions{
		Namespace: "cluster-vending-prod",
		WorkerID:  hostname(),
		Identity:  "spiffe://prod/cluster-vending/worker",
	})

	worker.Handle("cluster.capacity.reserve.v1",
		wfass.ActivityHandler[ReserveCapacityInput, ReserveCapacityOutput]{
			Run: h.ReserveCapacity,
		})

	worker.Handle("cluster.controlplane.create.v1",
		wfass.ActivityHandler[CreateControlPlaneInput, CreateControlPlaneOutput]{
			HeartbeatEvery: 10 * time.Second,
			Run:            h.CreateControlPlane,
		})

	worker.Handle("cluster.health.wait.v1",
		wfass.ActivityHandler[WaitForHealthyInput, WaitForHealthyOutput]{
			HeartbeatEvery: 15 * time.Second,
			Run:            h.WaitForHealthy,
		})

	return worker.Run(ctx)
}

type ClusterHandlers interface {
	ReserveCapacity(context.Context, ReserveCapacityInput) (ReserveCapacityOutput, error)
	CreateControlPlane(context.Context, CreateControlPlaneInput) (CreateControlPlaneOutput, error)
	WaitForHealthy(context.Context, WaitForHealthyInput) (WaitForHealthyOutput, error)
}
```

The handler implementation is cluster business code and can live in another package. The WFASS-facing code only says: "for this task queue, call this handler with this typed input and output."

### 4. What The Worker SDK Hides

Under the hood, the SDK does a fenced poll-execute-complete loop. This is platform plumbing, not code every service team should rewrite.

```go
func (w *Worker) runOne(ctx context.Context, queue string, handler rawHandler) {
	task, err := w.dp.PollTask(ctx, PollTaskRequest{
		Namespace: w.namespace,
		TaskQueue: queue,
		WorkerID:  w.workerID,
		MaxWait:   30 * time.Second,
	})
	if err != nil {
		return
	}

	activityCtx := newActivityContext(ctx, w.dp, task)
	output, runErr := handler(activityCtx, task.Input)

	if runErr == nil {
		err = w.dp.CompleteTask(ctx, CompleteTaskRequest{
			TaskID:     task.ID,
			Attempt:    task.Attempt,
			LeaseToken: task.LeaseToken,
			Output:     output,
		})
		if errors.Is(err, ErrStaleLease) {
			return
		}
		return
	}

	_ = w.dp.FailTask(ctx, FailTaskRequest{
		TaskID:     task.ID,
		Attempt:    task.Attempt,
		LeaseToken: task.LeaseToken,
		ErrorType:  classify(runErr),
		Retryable:  isRetryable(runErr),
	})
}
```

The SDK always sends `task_id`, `attempt`, and `lease_token` back to WFASS. That is what lets the data plane reject stale completions when a timed-out worker tries to complete after another attempt already started.

### 5. Decoupling Boundary

WFASS owns orchestration state: definitions, execution history, mutable execution state, timers, retries, worker leases, heartbeat deadlines, stale completion rejection, visibility, and workflow versioning.

ClusterService owns business state: the `clusters` table, customer-facing status, resource records, capacity interpretation, cloud API clients, Kubernetes bootstrap logic, and cleanup semantics.

The contract is intentionally small. Control-plane SDK calls publish definitions and worker permissions. Data-plane SDK calls start executions and drive workers. Customer APIs read `ClusterService` state. WFASS visibility is for operators and debugging, not the customer-facing source of truth.

## Durable Execution Model

The central invariant:

> Before the engine asks the outside world to do anything, it durably records the intent. Before it advances past a result, it durably records the result.

That turns failure recovery into replay.

```mermaid
stateDiagram-v2
    [*] --> Created
    Created --> Running: WorkflowStarted
    Running --> WaitingOnActivity: ActivityScheduled
    WaitingOnActivity --> WaitingOnActivity: HeartbeatRecorded
    WaitingOnActivity --> Running: ActivityCompleted
    WaitingOnActivity --> RetryBackoff: ActivityFailed retryable
    RetryBackoff --> WaitingOnActivity: TimerFired
    WaitingOnActivity --> Failed: AttemptsExhausted
    Running --> WaitingOnCallback: CallbackTokenCreated
    WaitingOnCallback --> Running: SignalReceived
    Running --> Completed: WorkflowCompleted
    Running --> Cancelled: CancelRequested
    Failed --> Compensating: CompensationScheduled
    Compensating --> Failed: CompensationCompleted
```

### Event History

Event history is append-only.

```text
1  WorkflowStarted(input_hash, definition_version)
2  WorkflowTaskScheduled
3  WorkflowTaskStarted(worker=engine-decider-7)
4  ActivityTaskScheduled(name=ReserveCapacity, attempt=1)
5  ActivityTaskStarted(worker=capacity-worker-12, lease=abc)
6  ActivityTaskCompleted(result_ref=blob://...)
7  ActivityTaskScheduled(name=CreateControlPlane, attempt=1)
8  ActivityTaskStarted(worker=control-plane-worker-4, lease=def)
9  ActivityTaskHeartbeat(progress="api server bootstrapping")
10 ActivityTaskCompleted(result_ref=blob://...)
11 ActivityTaskScheduled(name=WaitForHealthy, attempt=1)
12 TimerStarted(fire_at=2026-05-15T10:00:30Z)
13 TimerFired
14 WorkflowCompleted(output_hash)
```

Mutable state is a cached projection.

```text
execution_id: wf_123
status: RUNNING
definition_version: 17
current_step: WaitForHealthy
open_activities: [cluster.health.wait.v1]
open_timers: [health_retry_timer_789]
pending_callbacks: []
last_event_id: 57
state_version: 18
```

On crash, a history owner can rebuild mutable state from history. In practice, the engine stores both history and mutable state. Every transaction must keep them consistent.

### Transaction Boundary

When a task completes:

```text
Begin transaction
  Verify task lease token and attempt number
  Append ActivityTaskCompleted event
  Update mutable execution state
  Insert outgoing transfer task for next activity, timer, or callback
  Insert visibility update event
Commit
```

The transfer task is an internal outbox row. A background processor eventually moves it into the matching service or timer queue. This prevents "history says schedule next task, but queue insert was lost."

## Data Storage Model

| Store | Access pattern | Notes |
| --- | --- | --- |
| Definition store | Read by name/version, write on publish. | Immutable definitions; aliases are mutable pointers. |
| Execution state store | Strong read/write by execution id. | Current state, CAS version, open tasks, open timers. |
| Event history store | Append and range scan by execution id. | Source of truth for replay and audit. |
| Task queue store | Enqueue, long poll, lease, ack. | Partition by task queue and priority. |
| Timer store | Query due timers by time bucket. | Use near-term wheel plus durable long-term buckets. |
| Idempotency store | Conditional put by namespace and key. | Dedupe starts, signals, callbacks, task completions. |
| Visibility index | Search by status, owner, type, time, custom fields. | Eventually consistent; never source of truth. |
| Blob store | Large inputs, outputs, logs, artifacts. | Store references in history, not large payloads. |

### Partitioning

| Data | Partition key |
| --- | --- |
| Execution history | `hash(namespace, execution_id)` |
| Mutable state | same as history |
| Task queue item | `hash(namespace, task_queue, priority_bucket)` |
| Timer | `fire_at_bucket + hash(execution_id)` |
| Visibility | search-index-defined, with namespace filter |
| Idempotency | `namespace + idempotency_key` |

The history partition owns workflow truth. Task queues and timers can be rebuilt from history plus internal outbox state if necessary.

## Sharding And Cell Architecture

```mermaid
flowchart TB
    CP[Global Control Plane] --> Catalog[(Namespace Catalog)]
    Catalog --> CellA[Cell A]
    Catalog --> CellB[Cell B]
    Catalog --> CellC[Cell C]

    subgraph CellA[Regional Data Plane Cell A]
        A1[History Shards 0-511]
        A2[Matching Partitions]
        A3[Timer Partitions]
        A4[(Cell Storage)]
    end

    subgraph CellB[Regional Data Plane Cell B]
        B1[History Shards 512-1023]
        B2[Matching Partitions]
        B3[Timer Partitions]
        B4[(Cell Storage)]
    end

    subgraph CellC[Regional Data Plane Cell C]
        C1[Dedicated Large Tenant Shards]
        C2[Dedicated Queues]
        C3[Dedicated Timers]
        C4[(Cell Storage)]
    end
```

A cell is the unit of blast-radius control. A large or risky tenant can be moved into a dedicated cell. A control-plane outage should not prevent already-running workflows in a healthy cell from advancing.

### Shard Ownership

Each history shard has one active owner at a time.

| Mechanism | Why it exists |
| --- | --- |
| Membership service | Tracks live history service instances. |
| Shard lease | Fences ownership so two hosts do not mutate the same shard concurrently. |
| Range or epoch number | Monotonic generation checked on every write. |
| CAS state version | Prevents stale owner from committing old mutable state. |
| Background queue checkpoints | Let shard owner resume timer and transfer processing after restart. |

The workflow engine can use a database transaction plus fencing token instead of a separate consensus system for every transition. Consensus is still needed somewhere for membership, leader election, or database replication, but not on every task assignment.

## Matching And Task Queues

The matching service connects scheduled work to workers.

```mermaid
flowchart LR
    History[History Service] --> Transfer[Transfer Task]
    Transfer --> Matching[Matching Service]
    Matching --> Q1[Task Queue payment.charge]
    Matching --> Q2[Task Queue email.send]
    Matching --> Q3[Task Queue provision.cluster]
    W1[Payment Workers] --> Q1
    W2[Email Workers] --> Q2
    W3[Provisioning Workers] --> Q3
```

### Polling vs Push

| Model | Strengths | Weaknesses |
| --- | --- | --- |
| Worker polling | Works through NAT, backpressure is natural, workers control concurrency. | Slight dispatch latency, long-poll infrastructure needed. |
| Server push | Lower latency for always-connected workers. | Connection management, tenant isolation, and backpressure are harder. |
| Queue broker only | Simple and proven. | Harder to attach workflow history, leases, task tokens, and visibility. |

Use long polling as the default. It is the model used by systems such as Temporal and Conductor because service teams can scale workers independently and the engine does not need to know every worker address.

### Task Lease Semantics

An assignment includes:

```json
{
  "task_id": "task_456",
  "execution_id": "wf_123",
  "attempt": 2,
  "lease_token": "opaque_fenced_token",
  "heartbeat_deadline": "2026-05-15T10:15:30Z",
  "start_to_close_deadline": "2026-05-15T10:30:00Z",
  "input_ref": "blob://workflow-inputs/task_456"
}
```

The engine accepts `CompleteTask` only if the lease token and attempt match the current open task. If a timed-out worker later reports success, the completion is rejected or recorded as stale.

## Timers, Schedules, And Catch-Up

Timers are first-class data-plane work.

| Timer type | Example |
| --- | --- |
| Sleep | Wait 30 minutes before next step. |
| Retry backoff | Retry payment in 1, 2, 4, 8 minutes. |
| Heartbeat timeout | Worker stopped making progress. |
| Start-to-close timeout | Activity exceeded max duration. |
| Callback timeout | Approval did not arrive within seven days. |
| Cron start | Start a reconciliation workflow every hour. |

Implementation:

- Store long-term timers in a durable timer table partitioned by fire-time bucket.
- Load near-term timers into in-memory priority queues.
- On fire, append `TimerFired` to history before scheduling follow-up work.
- Use idempotent timer IDs so duplicate scanner runs do not fire the same timer twice.
- Throttle catch-up after outage so millions of overdue timers do not stampede workers.
- Apply jitter to retry timers for common downstream outages.

## Execution Guarantees

| Guarantee | What the engine can provide | What the caller must provide |
| --- | --- | --- |
| Durable start | Once acknowledged, execution exists in history. | Retry start with same idempotency key. |
| Logical step progression | Completed step is not advanced twice in the workflow state machine. | Worker completion must include lease token and task attempt. |
| Physical activity execution | At-least-once in the real world. | Idempotent activity side effects. |
| External API call | Usually at-least-once. | Downstream idempotency key or compensation. |
| Callback | At-most-once token consumption by engine. | Sender retries with same callback token. |
| Query visibility | Usually eventually consistent. | Read source-of-truth history for forensic detail. |

### The Exactly-Once Trap

Interviewers often ask whether the service guarantees exactly-once execution.

The answer:

> The engine can guarantee exactly-once logical state progression for a workflow step, assuming its state store transaction commits correctly. It cannot guarantee exactly-once real-world side effects against arbitrary downstream systems. Therefore activities must be idempotent, fenced, or compensatable.

For `CreateCluster`, this means capacity reservation uses a reservation key, network creation uses deterministic names or client tokens, control-plane creation uses an idempotency token, node-pool creation keys by `cluster_id + pool_name`, status updates use upserts, and events include stable event IDs so consumers can dedupe.

## Retry, Timeout, And Compensation

Retries handle transient failure. Compensation handles business reversal after partial success.

```mermaid
flowchart LR
    A[Reserve Capacity] --> B[Create Network]
    B --> C[Create Control Plane]
    C --> D[Create Node Pools]
    D --> E[Install Add-ons]
    E --> F[Wait For Healthy]
    F --> G[Mark Cluster Ready]
    D -->|fails permanently| H[Delete Control Plane]
    H --> I[Delete Network]
    I --> J[Release Capacity]
    J --> K[Mark Cluster Failed]
```

### Retry Policy

```yaml
retry:
  max_attempts: 5
  initial_delay: 1s
  max_delay: 5m
  backoff: exponential
  jitter: true
  retry_on:
    - Timeout
    - RateLimited
    - DependencyUnavailable
  do_not_retry_on:
    - ValidationError
    - Unauthorized
```

### Timeout Types

| Timeout | Meaning |
| --- | --- |
| Schedule-to-start | Task sat in queue too long before a worker picked it up. |
| Start-to-close | Worker picked task up but did not finish before max duration. |
| Heartbeat | Worker stopped reporting progress. |
| Workflow run | Entire execution exceeded deadline. |
| Callback wait | External event did not arrive in time. |

Each timeout should append a distinct event. Operators need to know whether work was never picked up, picked up and hung, or blocked on external input.

## Workflow Versioning

Versioning is one of the hardest production problems.

| Strategy | Behavior |
| --- | --- |
| Immutable versions | Already-running workflows continue on the version they started with. |
| Alias for new starts | `prod` points new executions to a new version. |
| Patch markers | Workflow-as-code can branch safely during replay. |
| Migration workflow | Explicitly moves old instances to a new shape. |
| Continue-as-new | Long-running workflows compact history and pick up a newer version at a boundary. |
| Drain old version | Stop new starts and wait for old executions to finish. |

Default recommendation: immutable definitions for in-flight executions. Migrate only when the business requires it.

## Payload And History Management

Workflow history grows quickly.

Capacity estimate:

```text
100M executions/day
25 events/execution
1 KB/event average
30 day retention
= 75 TB raw event history before replication and indexes
```

Design choices:

- Keep event payloads small.
- Store large inputs and outputs in blob storage.
- Store hashes and references in history.
- Compress history segments.
- Archive old histories to object storage.
- Continue-as-new for very long-running or looping workflows.
- Expose payload redaction and field-level encryption for sensitive data.

## Observability

The workflow engine is on the critical path for many teams, so observability is product functionality, not a nice-to-have.

| View | Questions it answers |
| --- | --- |
| Execution graph | Which step am I in? What is blocked? |
| Event history | What exactly happened? |
| Queue depth | Are workers keeping up? |
| Schedule-to-start lag | Is matching slow or are workers underprovisioned? |
| Heartbeat age | Which tasks are likely dead? |
| Retry heatmap | Which dependency is failing? |
| DLQ and poison tasks | What needs operator action? |
| Tenant quota dashboard | Who is throttled or noisy? |
| Definition rollout dashboard | Did v43 increase failure rate? |

Metrics:

```text
workflow_starts_total{namespace, workflow, version}
workflow_transitions_total{namespace, event_type}
workflow_open_executions{namespace, workflow}
workflow_completion_latency_seconds{workflow}
task_queue_depth{namespace, queue}
task_schedule_to_start_seconds{queue}
task_attempts_total{queue, activity, result}
task_heartbeat_lag_seconds{queue}
timer_fire_lag_seconds{cell}
history_append_latency_seconds{cell}
visibility_projection_lag_seconds{cell}
dlq_items{namespace, queue, reason}
```

### Product And Business Metrics

Platform teams and SaaS prompts often expect metrics beyond engine health.

| Metric | Why it matters |
| --- | --- |
| Availability by API | Separates start, signal, query, poll, and control-plane availability. |
| Workflow success rate | Detects definition or dependency regressions. |
| Workflow failure rate by step | Finds broken activities faster than aggregate failure rate. |
| MTTR for failed workflows | Measures operator recovery experience. |
| MTBF for workflow platform incidents | Measures platform reliability trend. |
| Cost per workflow execution | Captures state transitions, storage, worker CPU, connector calls, and notifications. |
| Cost per tenant or namespace | Enables chargeback, quota tuning, and noisy-neighbor detection. |
| User engagement | Useful for SaaS UI: active users, workflows created, approvals completed. |
| Collaboration activity | Comments, manual actions, approvals, and definition edits. |
| Notification delivery success | Avoids silent approval or alert failures. |

Keep business metrics out of the critical execution transaction. Emit events from committed history and project them asynchronously.

## Security And Multi-Tenancy

| Concern | Design choice |
| --- | --- |
| Namespace isolation | Every API call scoped by namespace and service identity. |
| Worker authorization | Worker can poll only registered task queues. |
| Callback security | Opaque, single-use, expiring callback tokens. |
| Secrets | Pass secret references, not secret values, through history. |
| Connector IAM | Each workflow runs with a scoped service account. |
| Payload privacy | Redaction, encryption, retention policy, and search-index allowlist. |
| UI access | RBAC by namespace, workflow, and operation. |
| Audit | Record definition changes, operator actions, replay, terminate, and manual retry. |
| Noisy neighbor | Per-tenant quotas, per-queue concurrency, retry budgets, and cell isolation. |

Never put raw credentials or large PII blobs into event history. History is intentionally durable and widely used for debugging.

## Failure Modes

| Failure | Expected behavior |
| --- | --- |
| Start API times out after commit | Client retries with same idempotency key and gets existing execution. |
| Worker crashes mid-task | Heartbeat timeout fires; task is retried with a new attempt. |
| Worker completes after lease expired | Completion rejected as stale. |
| History service crashes after event append | New shard owner reloads state and processes internal outbox. |
| Queue insert fails after state update | Internal transfer task remains and is retried. |
| Timer scanner crashes | Another scanner or shard owner resumes from checkpoint. |
| Visibility index is down | Execution continues; search is degraded. |
| Control plane is down | Existing workflows continue with cached definitions and policies. |
| Definition bug published | Roll alias back; in-flight executions stay on old immutable version unless migrated. |
| Downstream dependency outage | Retries use exponential backoff, jitter, retry budgets, and circuit breakers. |
| Poison task | Attempts exhaust; execution fails or moves to DLQ with operator action. |
| Hot task queue | Split queue by tenant, priority, routing key, or dedicated cell. |
| Regional outage | Fail over namespaces according to DR policy; avoid active-active unless required. |

## Regional And Multi-Region Design

### Default: Regional Execution

Each workflow executes in one region/cell. Workers for that workflow poll from the same region. Replicate definitions globally, but keep execution state local.

Pros:

- Simpler consistency model.
- Lower latency to state store.
- Easier debugging.
- Fewer duplicate side effects.

Cons:

- Regional outage can pause workflows until failover.
- Cross-region dependencies may add latency.

### Disaster Recovery

Options:

| Option | RPO/RTO | Complexity |
| --- | --- | --- |
| Backup and restore histories | Higher RPO/RTO | Low |
| Async replicate histories to standby | Low RPO, moderate RTO | Medium |
| Active-passive with warm workers | Low RPO/RTO | High |
| Active-active execution | Lowest regional dependency | Very high |

Active-active is hard because the same workflow instance must not be advanced by two regions independently. If required, use a global single-writer assignment per execution, strong fencing, and downstream idempotency everywhere.

## How This Differs From A Job Scheduler

| Capability | Job scheduler | Workflow engine |
| --- | --- | --- |
| Trigger work at time | Yes | Yes, internally |
| One execution record | Yes | Yes |
| DAG dependencies | Sometimes | Yes |
| Wait for external event | Rare | Core feature |
| Step retries and timeouts | Basic | Per-step and durable |
| Compensation | No | Yes |
| Event history | Often shallow | Core source of truth |
| Worker leases and heartbeats | Sometimes | Core feature |
| Human-in-the-loop | Awkward | Natural |
| Versioned business process | Rare | Core feature |

The workflow engine uses a scheduler internally for timers and cron starts. It uses queues internally for task dispatch. But it adds durable orchestration state above them.

The [Distributed Job Scheduler](19-distributed-job-scheduler.md) follows an independent job from its due time through claim, retry, and completion. This workflow design adds eligibility based on step dependencies and external events.

## Control Plane Data Model

```text
namespaces(
  namespace_id,
  owner_team,
  assigned_cell,
  retention_policy,
  quotas,
  status
)

workflow_definitions(
  namespace_id,
  workflow_name,
  version,
  definition_blob_ref,
  compiled_plan_ref,
  checksum,
  created_by,
  created_at,
  status
)

workflow_aliases(
  namespace_id,
  workflow_name,
  alias,
  target_version,
  updated_at
)

task_types(
  namespace_id,
  task_type,
  queue_name,
  owner_service,
  input_schema,
  output_schema,
  default_timeouts,
  default_retry_policy
)

worker_groups(
  namespace_id,
  group_name,
  service_identity,
  allowed_queues,
  max_concurrency,
  routing_domain
)
```

## Data Plane Data Model

```text
executions(
  namespace_id,
  execution_id,
  workflow_name,
  definition_version,
  status,
  current_state,
  state_version,
  last_event_id,
  created_at,
  updated_at,
  closed_at
)

history_events(
  namespace_id,
  execution_id,
  event_id,
  event_type,
  event_time,
  attributes_ref_or_json,
  checksum
)

activity_tasks(
  namespace_id,
  task_id,
  execution_id,
  event_id,
  task_queue,
  attempt,
  status,
  lease_token_hash,
  lease_expires_at,
  schedule_to_start_deadline,
  start_to_close_deadline
)

timers(
  namespace_id,
  timer_id,
  execution_id,
  fire_at,
  status,
  purpose,
  idempotency_key
)

idempotency_keys(
  namespace_id,
  key,
  operation,
  result_ref,
  expires_at
)
```

## Backpressure And Quotas

Workflow engines can amplify outages if retrying is unchecked.

Controls:

- Limit starts per namespace.
- Limit transitions per namespace.
- Limit open executions per workflow type.
- Limit concurrent tasks per task queue.
- Limit retries per minute per dependency.
- Add retry budget per workflow and per namespace.
- Add global circuit breaker per connector.
- Shed low-priority starts before starving critical system workflows.
- Apply fair scheduling across tenants.
- Support priority queues, but avoid letting priority become starvation.

Backpressure should be visible to callers. Return `RESOURCE_EXHAUSTED`, `Retry-After`, and quota reason when rejecting starts.

## Build vs Buy

| Option | Use when | Be careful about |
| --- | --- | --- |
| AWS Step Functions | AWS-native service integration, managed state machines, mixed long-running and high-throughput classes. | Vendor lock-in, ASL complexity, cost per transition, service limits. |
| Azure Durable Functions | Azure Functions users want code-based orchestrators with event-sourcing replay. | Determinism constraints and task hub scaling details. |
| Google Workflows | GCP workflows that call APIs/connectors with YAML and callbacks. | Heavy custom worker execution may fit less naturally. |
| Temporal | Teams want workflow-as-code, durable execution, signals, queries, strong OSS ecosystem. | Operating Temporal at scale is non-trivial; workflow determinism and versioning need discipline. |
| Conductor | Teams want definition-driven orchestration with external workers and task queues. | Backend and queue tuning, operational ownership, versioning discipline. |
| Custom platform | You need company-specific tenancy, control plane, compliance, and integration with internal service mesh/IAM. | You are signing up to build a database-backed distributed system. |

For an interview, design the custom platform to show understanding. In real life, strongly consider Temporal, Step Functions, Durable Functions, Workflows, or Conductor unless company constraints demand a custom engine.

## Reference PDF Mapping

The attached PDF appears to be an idea dump. The useful concepts map cleanly to production terms:

| PDF phrase | Production term |
| --- | --- |
| Workflow definition | Immutable workflow definition version. |
| Workflow arguments | Start input captured in `WorkflowStarted`. |
| State model | Durable state machine plus mutable-state projection. |
| Business logic | Activity worker code owned by application teams. |
| WFASS owns workflow instances | Workflow engine data plane owns execution state and history. |
| Step queues | Matching service task queues. |
| Leases | Assignment tokens with heartbeat deadlines. |
| Retries | Retry policy plus durable retry timers. |
| Heartbeat | Worker progress signal and lease extension. |
| Assignment | Poll response from matching service to worker. |
| State progression | Append event, update state, schedule next task. |
| Nanny scans DB queue | Outbox launcher that bridges local service DB commits to `StartWorkflow`. |
| Surrogate key | Workflow id or idempotency key. |
| Control plane onboarding and provisions | Namespace, definition, worker, policy, and connector setup. |
| Data plane uniform for teams | Shared execution substrate used by all services. |

The main correction: the "nanny" should not be the workflow engine and should not own business state. It should be a reliable bridge from a service's local outbox to the workflow service.

## One-Hour Interview Flow

1. Clarify whether the scope is job scheduler, workflow engine, or durable execution platform.
2. Define entities: workflow definition, instance, event history, activity, task queue, lease, timer, signal.
3. Split control plane from data plane.
4. Draw data plane: start API, shard router, history, state store, matching, workers, timers, callbacks, visibility.
5. Explain the durable execution invariant: persist intent before side effect, persist result before progression.
6. Address guarantees: logical exactly-once progression, physical at-least-once activities.
7. Deep dive worker leasing, heartbeats, retries, stale completions, and idempotency.
8. Deep dive sharding/cells, timer scale, and hot queues.
9. Discuss versioning, observability, security, and failure modes.
10. Compare buy vs build and name where AWS, Azure, GCP, Temporal, and Conductor fit.

## Staff-Level Sound Bites

- "A workflow engine is a database-backed state machine executor, not a fancy queue."
- "History is the source of truth; queues are derived dispatch mechanisms."
- "The engine can make workflow progression exactly-once, but activities are at-least-once unless downstream systems dedupe."
- "Control plane publishes definitions and policy; data plane must continue advancing existing workflows from cached immutable definitions."
- "Every assignment needs a fenced lease token, attempt number, and heartbeat timeout."
- "The local outbox launcher avoids dual writes between a service DB and workflow start."
- "Visibility indexes are for search, not correctness."
- "Versioning is not optional. Running workflows outlive deployments."
- "Timers need catch-up throttling, or recovery becomes a self-inflicted outage."
- "If a workflow contains direct I/O in deterministic orchestration code, replay becomes unsafe."

## Practice Prompts

- Design `StartWorkflow` idempotency for duplicate client retries.
- Explain how a task can be executed twice but the workflow still advances once.
- Design timer storage for 100 million delayed retries.
- Show how to roll out workflow version 43 while version 42 has one million open executions.
- Explain how a payment step should be idempotent.
- Design stuck workflow detection.
- Decide when to use a workflow engine versus Kafka choreography.
- Explain how your data plane survives a control-plane outage.

## Appendix: Source Scan

The design above is synthesized from public systems, but the sources are supporting material rather than the main narrative.

AWS Step Functions is useful for thinking about state machines, Standard versus Express execution classes, service integrations, activities, task tokens, and heartbeats. Azure Durable Functions is especially useful for task hubs, history tables, control queues, work-item queues, event-sourcing replay, and deterministic orchestrator constraints. Google Cloud Workflows is useful for YAML-first workflows, HTTP calls, connectors, callbacks, and managed waits.

Temporal is the strongest public reference for the internal engine split: Frontend, History, Matching, Worker services, task queues, event history, signals, queries, and replay. Conductor reinforces a definition-driven model where workers poll task queues and own the actual business code.

Hello Interview material is useful for interview framing around multi-step processes, job schedulers, retries, visibility, and idempotency. Medium-style posts on job schedulers, sagas, and durable execution are useful for intuition, but I would not cite them for hard guarantees. A search pass did not surface a high-signal Substack article worth pulling into the main design.

## Source Links

- AWS Step Functions overview: https://docs.aws.amazon.com/step-functions/latest/dg/welcome.html
- AWS Step Functions workflow type choice: https://docs.aws.amazon.com/step-functions/latest/dg/choosing-workflow-type.html
- AWS Step Functions activities: https://docs.aws.amazon.com/step-functions/latest/dg/concepts-activities.html
- AWS Step Functions heartbeats: https://docs.aws.amazon.com/step-functions/latest/apireference/API_SendTaskHeartbeat.html
- AWS control plane and data plane: https://docs.aws.amazon.com/whitepapers/latest/aws-fault-isolation-boundaries/control-planes-and-data-planes.html
- Azure Durable Functions task hubs: https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-task-hubs
- Azure Durable orchestrator constraints: https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-code-constraints
- Azure Durable orchestration instances: https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-instance-management
- Google Cloud Workflows overview: https://cloud.google.com/workflows/docs/overview
- Google Cloud Workflows connectors: https://cloud.google.com/workflows/docs/connectors
- Google Cloud Workflows callbacks: https://cloud.google.com/workflows/docs/creating-callback-endpoints
- Temporal docs: https://docs.temporal.io/
- Temporal architecture overview: https://github.com/temporalio/temporal/blob/main/docs/architecture/README.md
- Temporal History Service architecture: https://github.com/temporalio/temporal/blob/main/docs/architecture/history-service.md
- Conductor architecture: https://docs.conductor-oss.org/devguide/architecture/index.html
- Conductor concepts: https://orkes.io/content/core-concepts
- Azure Architecture Center saga pattern: https://learn.microsoft.com/en-us/azure/architecture/reference-architectures/saga/saga
- Hello Interview multi-step processes: https://www.hellointerview.com/learn/system-design/patterns/multi-step-processes
- Hello Interview job scheduler: https://www.hellointerview.com/learn/system-design/problem-breakdowns/job-scheduler
- Medium job scheduler architecture example: https://dilipkumar.medium.com/distributed-job-scheduler-system-design-8ae13a8dee83
- Medium saga pattern overview: https://medium.com/@guts./the-saga-pattern-a-deep-dive-bb4ed313952c
