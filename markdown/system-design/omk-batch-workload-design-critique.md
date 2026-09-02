# OMK Batch Workload Design: Critique

## Verdict

This is **not a problem invented from thin air**. A managed, multi-tenant cluster that pre-creates one node pool per failure domain can genuinely strand usable compute when its autoscaler requires near-perfect pool balance. Kubernetes schedules Pods; it does not define a namespace-level, topology-aware capacity-fairness policy for cloud node pools.

However, the proposal currently calls too many existing Kubernetes capabilities a new "batch mode". Its strongest form is a narrow **OMK capacity-allocation extension**, built on native Kubernetes batch primitives—not a replacement batch platform.

## What Kubernetes can already do

| Proposal concern | Native Kubernetes capability | Design implication |
| --- | --- | --- |
| Run-to-completion work | `Job`, `CronJob`, indexed Jobs, retries and `activeDeadlineSeconds` | Require Jobs for supported batch work. Do not make bare Pods the normal model. |
| Finished-pod cleanup | `Job.spec.ttlSecondsAfterFinished` | Default or require a TTL; it removes the Job and dependent Pods after completion. |
| No liveness probe for finite work | Pods do not natively require a liveness probe | This is an OMK admission policy change, not a Kubernetes feature gap. A Job can instead have a deadline, retry limit, and failure policy. |
| Graceful stop before node removal | `terminationGracePeriodSeconds` and the Eviction API | Validate a bounded grace period. Do not describe it as guaranteeing the Job can finish: termination can still end the attempt. |
| Scale-down blocked by unmanaged Pods | Jobs establish ownership; cluster tooling can identify controller-managed Pods. The CA `safe-to-evict` annotation is also available. | The "ownerless batch Pods" premise is a workload-contract issue. Solve it first by requiring a Job/controller. |
| Bin packing | A scheduler profile can select `NodeResourcesFit` with `MostAllocated`; Pods select it with `schedulerName` | No separate scheduler implementation is needed merely to pack nodes. OMK can operate a second kube-scheduler profile if its control-plane model permits it. |
| Pod placement across failure domains | `topologySpreadConstraints`, node affinity, taints/tolerations | These control Pod counts / placements, not node-pool capacity allocation. Batch should normally use soft or no spread rather than a hard HA constraint. |

Sources: [Jobs](https://kubernetes.io/docs/concepts/workloads/controllers/job/), [Scheduler configuration](https://kubernetes.io/docs/reference/scheduling/config/), [Topology spread constraints](https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/), [Disruptions](https://kubernetes.io/docs/concepts/workloads/pods/disruptions/), [well-known autoscaler annotations](https://kubernetes.io/docs/reference/labels-annotations-taints/).

## The genuine OMK gap

The scheduler chooses *existing nodes*. The node autoscaler creates and removes cloud VMs. Neither standard Kubernetes object expresses this policy:

> "For this tenant's retryable batch Jobs, use spare capacity in AD-2/3 when AD-1 is exhausted, but cap the resulting per-namespace node-pool skew so one tenant cannot permanently monopolize the available domains."

`ResourceQuota` is aggregate namespace accounting; topology spread is Pod placement. Neither is a per-domain quota/reservation mechanism. A managed service that owns node-pool creation and wants this guarantee needs OMK-specific autoscaler policy (or a node-autoscaler integration that supports the policy).

## Issues to fix before design approval

1. **Namespace is a poor workload type.** A namespace can contain a Deployment, Job, debug Pod, and an operator. An annotation makes all of them batch by accident and allows users to mislabel services. Classify at the Pod/workload level: controller is `Job` (and optionally an OMK `BatchClass`), plus an admission-injected scheduler profile and policies. A namespace allowlist can be a guardrail, not the identity.

2. **Define "batch" operationally, not rhetorically.** Require: Job ownership, resource requests, retryability/idempotency or checkpointing, deadline, bounded termination grace, and terminal cleanup. State explicit exceptions for GPU, local PV, singleton/non-retryable work, and long-running worker pools.

3. **Do not force scale down based solely on node-pool age.** Age identifies a fairness concern; it does not make a running task safe to kill. Drain only evictable Job Pods, honor PDBs where applicable, apply a bounded grace period, and rely on Job retry semantics. For checkpointable work, integrate a pre-eviction checkpoint contract. Otherwise "force" can turn capacity fairness into repeated lost work.

4. **Separate two skews.** Pod topology skew and node-pool/VM capacity skew are different quantities. The draft moves between them. Define the exact capacity measure (nodes, allocatable CPU, memory, or a normalized shape) and whether it is scoped to a namespace, workload class, and instance shape.

5. **A fixed node-count skew is likely the wrong fairness metric.** It breaks with different shapes and ignores already-used vs reserved capacity. Prefer a per-domain burst allowance measured in requested/allocatable resources, with an expiry/decay and an explicit priority order for contention.

6. **Packing needs protection against bad requests.** `MostAllocated` packs *requested* resources, not actual use. Enforce accurate requests/limits (and consider VPA recommendations) or the design simply creates fragmentation and noisy-neighbor risk in a different pattern.

7. **The term "terminal pod cleanup contract" is vague.** Name the mechanism: require `ttlSecondsAfterFinished`, set a platform default, or run a cleanup controller. Also specify log retention and debugging implications.

8. **Liveness is not the right replacement for a deadline.** Liveness detects a failed process only if the probe is meaningful; `activeDeadlineSeconds` bounds Job execution. For a batch Job, consider `backoffLimit`, `podFailurePolicy`, and `restartPolicy: Never` / `OnFailure` together.

## Recommended narrower design

1. Admission recognizes an approved `batch/v1 Job` (not a namespace annotation alone) and rejects missing resource requests, `activeDeadlineSeconds`, bounded `terminationGracePeriodSeconds`, and a cleanup TTL.
2. Admission injects `schedulerName: omk-batch` and optional soft topology preferences. `omk-batch` should first be a kube-scheduler profile using `NodeResourcesFit: MostAllocated`, not a bespoke scheduler.
3. The OMK node-pool autoscaler admits a finite per-tenant, per-domain burst budget when normal balanced growth is blocked by unavailable capacity. It must expose the decision, budget consumed, expiry, and rejection reason.
4. Consolidation drains only safe/retryable Jobs and follows standard eviction semantics. An age threshold may trigger *review for consolidation*, never unconditional eviction.
5. Keep service workloads on current defaults, and make class assignment auditable and policy-controlled.

## Questions that must be answered with data

- How often do pending batch Pods fail solely because another domain cannot add nodes, versus quota, wrong requests, shape exhaustion, affinity, or a service workload's hard spread constraint?
- What fraction of the scale-down blockers are bare Pods, completed Job Pods lacking TTL, non-evictable storage users, PDBs, or daemonsets?
- For each candidate Job, can it safely retry after eviction without corruption or duplicate side effects?
- What cap satisfies fairness, and what is the user-visible SLO: queue time, completion time, or a share of per-domain capacity?
- Can OMK operate multiple scheduler profiles on every supported Kubernetes version and control-plane deployment model?

Only if the first two measurements confirm the stated mechanisms should OMK build the autoscaler extension. The native admission/scheduling cleanup should be implemented independently; it is beneficial even if the asymmetric-capacity feature is deferred.

## Review of revised sections 6.3--6.5.1

The revision is directionally better: it explicitly uses `NodeResourcesFit: MostAllocated`, retains a stated capacity cap, and correctly notes that the placement diagram is a preference rather than a guarantee. It is still not approval-ready for the following reasons.

### 6.3: admission

- **Use the Job API for Job cleanup.** `omk.oracleiaas.com/terminalPodTTL` is an OMK-only second lifecycle for a Job's dependent Pods. For a Job, require or default `Job.spec.ttlSecondsAfterFinished`; its TTL controller deletes the completed Job and its Pods together. A per-Pod TTL can be justified only for the deliberately supported bare-Pod escape hatch, and that path should be exceptional.
- **Put the total deadline on the Job.** `Pod.spec.activeDeadlineSeconds` bounds one Pod attempt. A retrying Job needs `Job.spec.activeDeadlineSeconds` to bound the whole logical unit of work across retries. Specify whether OMK requires both, and their relationship. Otherwise a Job with many short attempts can outlive the intended batch window.
- **The grace-period comparison is necessary but not sufficient.** `terminationGracePeriodSeconds <= activeDeadlineSeconds` is syntactically sensible, but it does not reserve that grace after a deadline. State the real SLO: deadline initiates termination, then the kubelet may allow up to the configured grace before killing the containers. Do not promise “time to complete” after eviction; an eviction terminates the attempt.
- **Define the supported object set.** `restartPolicy: Never|OnFailure` is a valid Job template constraint. The stated "container-level restart policies" need exact API/version language: native restartable sidecars use `initContainers[*].restartPolicy: Always`, not an arbitrary restart policy on every container. Avoid a broad validator that rejects legal Jobs or relies on a feature gate OMK does not support.
- **Validation should not be namespace-only.** An opt-in namespace may contain operators, Deployments, and one-off diagnostic Pods. Either require that all Pods be Job-owned (then reject the others), or use a workload-level class/label and apply the mutations only to matching Pods. A namespace annotation alone is not a batch identity.

### 6.4: scheduling

- **This is a scheduler profile, not necessarily a custom scheduler.** A kube-scheduler profile with a distinct `schedulerName` and `NodeResourcesFit` / `MostAllocated` is native. Describe it that way unless OMK truly writes and operates custom plugin code. That reduces implementation, upgrade, and HA risk.
- **MostAllocated does not preserve pool spreading by itself.** It scores individual nodes. The design must state the injected `topologySpreadConstraints` (usually a `ScheduleAnyway` preference over the OMK AD/FD label) and its score/weight interaction. Otherwise all eligible batch Pods can pack into the same pool/AD.
- **The diagram needs request-based wording.** Packing is based on requested resources, not actual CPU/memory usage. A node is removable only if it is drainable and all of its Pods can fit elsewhere subject to PDBs, storage, affinity, disruption policy, and autoscaler rules; "empty" is sufficient, not necessary.
- **A different `schedulerName` should be rejected only for the matched batch workload.** Otherwise the namespace policy prevents a legitimate system/operator scheduler. The admission controller also needs an idempotency rule and protection against users later changing the selector/labels to bypass it.

### 6.5--6.5.1: autoscaling

- **Filter candidates before the expander, not after it.** If the expander chooses a skew-disallowed node group and OMK rejects it afterward, it may miss another eligible group that fits the cap. The skew rule belongs in node-group eligibility/simulation (or the expander's candidate set), then the existing expander can rank the legal choices.
- **A hard force-drain does not re-balance a live Job.** The Job controller may create replacement Pods immediately, potentially triggering fresh scale-up in the same pools. Corrective action needs a workload-level revocation sequence: stop new admission / suspend or rate-limit eligible Jobs, drain only retry-safe work, and then delete nodes. It must be explicit about checkpointing and duplicate side effects.
- **Node-count skew is an incomplete fairness control.** Nodes can have different shapes and consumption is driven by requested resources. Use node count only if all pools have identical shapes. Otherwise the policy should budget requested/allocatable CPU, memory, and scarce resources per namespace *and* domain, with a time-bounded burst lease.
- **Per-namespace maxSkew cannot prove global fairness.** Several namespaces can each remain under their own cap while collectively exhausting AD-2/3. The proposal needs a regional/per-domain admission budget or reservation policy, a contention order (priority/fair-share), and observable denial reasons. Without it, "to make capacity available for other users" is an aspiration rather than a guarantee.
- **Backoff must have an expiry and observability contract.** Include the failed domain in calculation, as stated, but define how cloud-capacity failures are distinguished from quota, invalid shape, image/affinity constraints, and transient provider errors. Export per-namespace/domain capacity, burst lease, skew, rejected additions, and pending-pod reason metrics.

## Approval condition

Approve native Job admission rules and the scheduler-profile experiment separately. Gate the OMK autoscaler fork on a trace-driven proof that existing balance rules cause material pending time and that the new burst budget improves completion SLOs without violating a defined per-domain fairness SLO.

## Implementing mixed service and batch workloads in one namespace

Make the namespace an **allowlist**, and make the workload object the **classification point**.

```text
Namespace: payments
  omk.oracleiaas.com/batch-allowed: "true"

Deployment / StatefulSet                 Job / CronJob with class=batch
-------------------------                --------------------------------
normal service admission                 batch admission rules
default-scheduler                        schedulerName: omk-batch
liveness policy remains                  deadline / retry / TTL policy
normal placement                          MostAllocated + soft AD/FD spread
```

### Admission flow

1. A validating/mutating admission webhook receives a `Job` or `CronJob` create/update request.
2. It treats the request as batch only when the workload explicitly asks for an approved class, for example `omk.oracleiaas.com/workload-class: batch`, and its namespace has `batch-allowed: "true"`.
3. The webhook validates the Job contract: requests, `restartPolicy`, `backoffLimit`, Job-level `activeDeadlineSeconds`, bounded `terminationGracePeriodSeconds`, retry/failure policy, and `ttlSecondsAfterFinished`. It defaults safe values where OMK wants a platform default.
4. The webhook patches the **Job Pod template** with `schedulerName: omk-batch`, the batch class label, and the chosen soft topology-spread preference. A `CronJob` is patched at `spec.jobTemplate.spec.template`, so every generated Job inherits it.
5. The Job controller creates Pods from that template. Services and other Pods in the namespace do not match the class and are untouched.
6. A second validating rule rejects attempts to use `schedulerName: omk-batch` without the approved Job class, and rejects a batch-labelled bare Pod unless OMK explicitly supports that exceptional path.

Patching the Job template is more reliable than trying to infer Pod type at Pod admission time: the Job is the place where retry, deadline, and cleanup semantics are visible and enforceable.

### Scheduler configuration

Run a second **kube-scheduler profile** named `omk-batch` with `NodeResourcesFit` configured for `MostAllocated`. This is a configuration profile of the standard scheduler, not a separate scheduling algorithm. The normal `default-scheduler` profile remains unchanged.

The batch profile should retain normal filter plugins (resources, taints, affinity, volume constraints) and use a soft `PodTopologySpread` rule over OMK's AD/FD/node-pool topology label. `MostAllocated` packs within a pool; the soft spread is the distinct policy that prefers not to place all batch work into one failure domain.

### Example shape

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: reconcile-ledger
  labels:
    omk.oracleiaas.com/workload-class: batch
spec:
  activeDeadlineSeconds: 3600
  backoffLimit: 3
  ttlSecondsAfterFinished: 1800
  template:
    spec:
      restartPolicy: Never
      terminationGracePeriodSeconds: 120
      containers:
        - name: reconcile
          image: example.invalid/reconcile:v1
          resources:
            requests: {cpu: "1", memory: 2Gi}
            limits: {cpu: "1", memory: 2Gi}
```

OMK admission would inject `schedulerName: omk-batch` rather than making clients set it. A normal Deployment in `payments` continues to use `default-scheduler` and the service validation rules.
