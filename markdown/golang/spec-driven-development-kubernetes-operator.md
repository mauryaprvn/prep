# Spec-Driven Development for a Multi-Controller Kubernetes Operator

This guide builds one practical example end to end: adding a feature to a Kubernetes operator that has many controllers. The point is not to worship process. The point is to stop AI from scattering plausible code across reconciler loops without a shared contract.

## Journey Map

1. Start with the concrete operator and the feature request.
2. Turn the request into a spec that controls multiple controllers.
3. Split the spec into invariants, API shape, reconciliation behavior, and failure semantics.
4. Convert the spec into an implementation plan and task graph.
5. Use AI agents safely without losing architectural control.
6. Validate with tests, status conditions, event traces, and evidence bundles.
7. Compare how Spec Kit, BMAD, OpenSpec, GSD, Superpowers, and Skills would structure the same work.

## Beat 1: The Small Feature That Touches Every Controller

Imagine you own a Kubernetes operator called `WorkspaceOperator`. It manages a custom resource named `Workspace`:

```yaml
apiVersion: platform.example.com/v1
kind: Workspace
metadata:
  name: payments-prod
spec:
  team: payments
  environment: prod
  quotaClass: large
  networkProfile: restricted
  addOns:
    - metrics
    - secrets-sync
```

The operator is not one reconciler with one job. It is a small distributed system hidden inside one binary.

| Controller | Owns | What It Reconciles |
|---|---|---|
| `WorkspaceController` | Lifecycle | Creates the namespace, finalizers, base labels, and top-level status |
| `QuotaController` | Capacity | Applies `ResourceQuota` and `LimitRange` from `spec.quotaClass` |
| `RbacController` | Access | Creates team role bindings and service account permissions |
| `NetworkPolicyController` | Isolation | Applies namespace network policies from `spec.networkProfile` |
| `AddOnController` | Platform add-ons | Installs optional agents such as metrics and secrets sync |
| `StatusController` | User-visible truth | Aggregates conditions from all other controllers |

Now product asks for something that sounds tiny:

> Add `spec.suspend: true` so platform engineers can freeze a workspace during an incident without deleting the namespace or losing state.

This is exactly the kind of task where AI coding feels amazing for the first hour and expensive by the third day.

If you ask an agent, "add suspend support to `Workspace`," it will probably update the CRD, add a field to the Go type, and patch one or two obvious reconciliation branches. That looks productive. It may even pass the existing tests.

But suspension is not a field. Suspension is a cross-controller contract.

When `spec.suspend` becomes `true`, should `QuotaController` stop reconciling quotas or keep enforcing the last known quota? Should `RbacController` remove user access, preserve admin access, or only block workload service accounts? Should `AddOnController` uninstall add-ons, pause them, or leave them alone? Should `NetworkPolicyController` tighten ingress while preserving observability egress? Should the status say `Ready=False`, `Suspended=True`, or both? If the user flips `suspend` back to `false`, which controller is allowed to repair drift first?

The dangerous part is that every answer can be locally reasonable and globally wrong.

That is the practical reason spec-driven development matters for AI coding. The spec is not a prettier prompt. It is the place where you force the hidden coupling between controllers into the open before code exists.

For this feature, the staff-level move is to define the contract before touching reconcilers:

```yaml
feature: Workspace suspension
goal: Freeze tenant-initiated changes without deleting workspace state.

non_goals:
  - Do not delete the namespace.
  - Do not uninstall add-ons.
  - Do not remove platform-admin access.
  - Do not mutate user workloads directly.

invariants:
  - A suspended workspace keeps its namespace, labels, finalizer, quotas, and network policies.
  - Tenant write access is removed while platform-admin access remains.
  - Add-ons remain installed but must not roll forward to a new version during suspension.
  - Status exposes Suspended=True with a reason and lastTransitionTime.
  - Ready must not mean "serving traffic"; Ready means the operator has converged to the desired suspended or active state.

resume_behavior:
  - Re-apply desired RBAC from spec.team.
  - Re-enable add-on upgrades.
  - Reconcile quota and network policy against the latest spec.
  - Clear Suspended only after all controllers report their part complete.
```

This is already more useful than a generic architecture document because it gives the AI something concrete to obey. It also gives the human reviewer something concrete to reject.

The unspoken truth: if a feature touches five controllers and your spec only describes the API field, you have not specified the feature. You have specified the knob, not the machine behind it.

The rest of the flow is about turning this contract into implementation steps without letting the AI invent semantics controller by controller.

## Beat 2: Write the Feature Spec Before the Agent Writes Code

The first useful artifact is not a ticket that says "add suspend support." That is too vague for a human and dangerously vague for an AI agent.

For a multi-controller operator, the feature spec needs to answer five questions:

| Question | Why It Matters |
|---|---|
| What changes in the public API? | Prevents the agent from inventing fields, annotations, or magic labels |
| What state must remain stable? | Protects user data, namespace identity, finalizers, and owned resources |
| What does each controller do while suspended? | Prevents each reconciler from making a locally plausible but incompatible choice |
| What status tells the user the truth? | Avoids `Ready=True` lying during an incident |
| What proves resume is complete? | Prevents the operator from clearing `Suspended` before all controllers converge |

Here is the kind of spec I would hand to an AI coding agent before allowing it to touch the operator.

```yaml
id: workspace-suspend
title: Add suspension support to Workspace
owner: platform-control-plane
status: draft

problem:
  statement: >
    Platform engineers need to temporarily freeze tenant-initiated workspace
    changes during incidents without deleting namespace state or breaking
    platform-admin recovery access.
  trigger_example: >
    A tenant deploy script is creating bad workloads during a production
    incident. The platform team wants to suspend the Workspace so tenant
    write access is removed and add-on upgrades stop until the incident ends.

public_api:
  workspace_spec:
    suspend:
      type: boolean
      default: false
      description: >
        When true, the operator converges the Workspace into a suspended
        state. Existing namespace state is preserved. Tenant write access
        is blocked. Platform-admin access remains available.
  workspace_status_conditions:
    - type: Ready
      values: ["True", "False", "Unknown"]
      meaning: >
        True means the operator has converged to the desired mode, active or
        suspended. It does not mean tenant workloads are serving traffic.
    - type: Suspended
      values: ["True", "False", "Unknown"]
      meaning: >
        True means all suspension responsibilities have converged. False means
        the workspace is active. Unknown means at least one controller has not
        reported its state yet.

non_goals:
  - Delete namespaces, PVCs, Secrets, ConfigMaps, or user workloads.
  - Disable platform-admin access.
  - Reinterpret suspension as deletion, quarantine, or disaster recovery.
  - Add a new controller only for suspension.
  - Require users to edit annotations or labels directly.

global_invariants:
  - The Workspace finalizer remains installed while suspended.
  - The namespace remains present.
  - Existing owner references are not rewritten.
  - Operator-owned labels remain consistent with the active Workspace spec.
  - Each controller must be idempotent when reconciling suspended state.
  - Resuming the workspace must not require a manual cleanup step.
```

Notice the `Ready` condition. This is a real design choice, not a naming detail. Many teams accidentally make `Ready=False` mean "not active" and also mean "operator failed to converge." That burns you later because dashboards, alerts, and humans cannot tell whether the system is intentionally suspended or broken.

For this operator, the cleaner contract is:

| `spec.suspend` | `Suspended` | `Ready` | Meaning |
|---|---|---|---|
| `false` | `False` | `True` | Active mode converged |
| `false` | `True` or `Unknown` | `False` | Resume is still in progress |
| `true` | `True` | `True` | Suspended mode converged |
| `true` | `False` or `Unknown` | `False` | Suspension is still in progress |

That table is the difference between a spec that controls implementation and prose that merely sounds official.

Now define the controller contracts. This is where most weak SDD attempts fail. They stop at API shape and never assign responsibility to each reconciler.

```yaml
controller_contracts:
  WorkspaceController:
    while_active:
      - Ensure namespace exists.
      - Ensure finalizer exists.
      - Ensure base labels match spec.team and spec.environment.
    while_suspended:
      - Continue ensuring namespace, finalizer, and base labels exist.
      - Do not delete or recreate the namespace.
      - Publish controller state WorkspaceLifecycleReady=True.

  QuotaController:
    while_active:
      - Reconcile ResourceQuota and LimitRange from spec.quotaClass.
    while_suspended:
      - Keep enforcing the last desired quota from the Workspace spec.
      - Do not remove quota objects.
      - Do not freeze quota if spec.quotaClass changes while suspended.
    resume_rule:
      - Reconcile quota against the latest spec.quotaClass.

  RbacController:
    while_active:
      - Grant tenant roles derived from spec.team.
      - Grant platform-admin recovery roles.
    while_suspended:
      - Remove tenant write role bindings managed by the operator.
      - Preserve platform-admin recovery role bindings.
      - Preserve read-only tenant access if the existing product contract allows it.
    resume_rule:
      - Recreate tenant role bindings from the latest spec.team.

  NetworkPolicyController:
    while_active:
      - Reconcile policies from spec.networkProfile.
    while_suspended:
      - Keep baseline isolation policies installed.
      - Preserve observability and platform-control-plane egress.
      - Do not add a blanket deny policy unless it is explicitly named in the spec.
    resume_rule:
      - Reconcile policies against the latest spec.networkProfile.

  AddOnController:
    while_active:
      - Install and upgrade add-ons from spec.addOns.
    while_suspended:
      - Keep installed add-ons present.
      - Stop version roll-forward for existing add-ons.
      - Do not install newly requested add-ons until resume.
      - Do not uninstall removed add-ons until resume.
    resume_rule:
      - Reconcile add-ons against the latest spec.addOns.

  StatusController:
    while_active:
      - Set Suspended=False after all controllers report active convergence.
      - Set Ready=True only after active convergence.
    while_suspended:
      - Set Suspended=True only after all controllers report suspended convergence.
      - Set Ready=True only after suspended convergence.
      - Include the first blocking controller in reason/message while convergence is incomplete.
```

Two decisions in this contract are intentionally opinionated.

First, quota and network policy continue reconciling while suspended. That may feel surprising, but it keeps safety controls current. If an incident requires lower quota or tighter network policy, the platform should still be able to push that desired state. Suspension blocks tenant change, not platform control.

Second, add-on changes are frozen while suspended. Add-ons often carry migration risk, restart risk, or controller-specific side effects. During an incident freeze, you normally want observability and recovery tooling to stay alive, not roll forward underneath you.

The spec should also name the forbidden shortcuts. This is blunt, but useful with AI agents.

```yaml
forbidden_implementation_moves:
  - Do not branch only in WorkspaceController and assume other controllers inherit suspension semantics.
  - Do not use annotations as hidden source of truth for suspension.
  - Do not make status depend on wall-clock sleeps.
  - Do not update status from every controller if the existing architecture has a single StatusController.
  - Do not remove RBAC objects that are not owned by this operator.
  - Do not delete user workloads to enforce suspension.
  - Do not clear Suspended=True until every controller reports convergence.
```

At this point, the spec is still small enough to review, but it is precise enough to catch bad code. A reviewer can point to one line and say, "This patch violates the add-on freeze rule" or "This test does not prove platform-admin access survives suspension."

That is the practical threshold for spec-driven flow: the spec must be concrete enough that rejection is mechanical. If the reviewer has to re-argue the product semantics during code review, the spec did not do its job.

## Beat 3: Convert the Spec Into Controller-Sized Tasks

The next artifact is the implementation plan. This is where a staff engineer uses the spec to stop AI from turning one feature into a repo-wide smear of edits.

Do not ask the agent to "implement suspension." That prompt has the wrong unit of work. The right unit is one contract boundary at a time: API, shared mode helper, one controller behavior, status aggregation, then tests.

Assume the operator has a typical Go layout:

```text
api/v1/workspace_types.go
controllers/workspace_controller.go
controllers/quota_controller.go
controllers/rbac_controller.go
controllers/network_policy_controller.go
controllers/addon_controller.go
controllers/status_controller.go
internal/workspace/mode.go
internal/status/conditions.go
test/envtest/workspace_suspend_test.go
```

The task graph should look like this:

```mermaid
flowchart TD
    A["Task 1: API and status types"] --> B["Task 2: shared suspension mode helper"]
    B --> C["Task 3: lifecycle controller"]
    B --> D["Task 4: quota controller"]
    B --> E["Task 5: RBAC controller"]
    B --> F["Task 6: network policy controller"]
    B --> G["Task 7: add-on controller"]
    C --> H["Task 8: status aggregation"]
    D --> H
    E --> H
    F --> H
    G --> H
    H --> I["Task 9: end-to-end validation"]
```

That graph has one important property: the shared semantics land before any reconciler changes. If each controller independently interprets `spec.suspend`, drift is almost guaranteed.

### Task 1: API And Status Types

| Field | Value |
|---|---|
| Owned files | `api/v1/workspace_types.go`, generated CRD manifests |
| Human decision | `Ready=True` means desired mode converged, not "tenant traffic is active" |
| Agent instruction | Add the public API and condition constants only. Do not change controller logic yet. |
| Acceptance check | CRD schema includes `spec.suspend` with default `false`; Go types expose `Suspend bool`; condition constants compile |

Expected change shape:

```go
type WorkspaceSpec struct {
    Team           string   `json:"team"`
    Environment    string   `json:"environment"`
    QuotaClass     string   `json:"quotaClass"`
    NetworkProfile string   `json:"networkProfile"`
    AddOns         []string `json:"addOns,omitempty"`

    // Suspend freezes tenant-initiated changes while preserving workspace state.
    // +kubebuilder:default=false
    Suspend bool `json:"suspend,omitempty"`
}

const (
    WorkspaceConditionReady     = "Ready"
    WorkspaceConditionSuspended = "Suspended"
)
```

The hidden review check: if the agent adds `Paused`, `Frozen`, annotations, or controller-specific fields, reject the patch. The spec chose one public knob.

### Task 2: Shared Suspension Mode Helper

| Field | Value |
|---|---|
| Owned files | `internal/workspace/mode.go`, small unit test for mode behavior |
| Human decision | Controllers should ask the same helper what mode the workspace wants |
| Agent instruction | Create a small helper that converts `Workspace` into `ModeActive` or `ModeSuspended`. Keep it boring. |
| Acceptance check | No controller directly invents its own mode names or status meaning |

Expected change shape:

```go
package workspace

import platformv1 "example.com/platform/api/v1"

type Mode string

const (
    ModeActive    Mode = "Active"
    ModeSuspended Mode = "Suspended"
)

func DesiredMode(ws *platformv1.Workspace) Mode {
    if ws != nil && ws.Spec.Suspend {
        return ModeSuspended
    }
    return ModeActive
}
```

This helper is intentionally small. The goal is not abstraction theater. The goal is to make semantic duplication obvious in code review.

### Task 3: WorkspaceController Keeps Identity Stable

| Field | Value |
|---|---|
| Owned file | `controllers/workspace_controller.go` |
| Active behavior | Ensure namespace, finalizer, and base labels |
| Suspended behavior | Keep doing the same identity work; do not delete or recreate anything |
| Acceptance check | A suspended workspace still gets namespace repair if the namespace is missing |

Implementation instruction for the agent:

```text
Update WorkspaceController so suspension does not bypass lifecycle reconciliation.
The controller must continue to ensure namespace, finalizer, and base labels.
Do not add deletion behavior. Do not special-case suspension as terminal state.
Return a controller result that StatusController can read using the existing pattern.
```

Bad patch smell: `if ws.Spec.Suspend { return ctrl.Result{}, nil }` near the top of the reconciler. That is usually wrong because it skips identity repair.

### Task 4: QuotaController Keeps Safety Controls Current

| Field | Value |
|---|---|
| Owned file | `controllers/quota_controller.go` |
| Active behavior | Reconcile quota from `spec.quotaClass` |
| Suspended behavior | Continue reconciling quota from latest `spec.quotaClass` |
| Acceptance check | Changing `quotaClass` while suspended updates `ResourceQuota` |

Implementation instruction for the agent:

```text
Keep QuotaController behavior identical for active and suspended workspaces.
Add explicit tests proving quota still reconciles while suspended.
Do not freeze quota at the value observed when suspension began.
```

The bias to challenge here is "suspend means stop all controllers." That intuition is too broad. For quotas, suspension should preserve platform safety, not pause it.

### Task 5: RbacController Removes Tenant Writes, Not Recovery Access

| Field | Value |
|---|---|
| Owned file | `controllers/rbac_controller.go` |
| Active behavior | Ensure tenant and platform-admin bindings |
| Suspended behavior | Remove operator-owned tenant write bindings; preserve platform-admin bindings |
| Acceptance check | Tenant write binding disappears; platform-admin binding remains |

Implementation instruction for the agent:

```text
Split RBAC reconciliation into desired tenant bindings and recovery bindings.
When suspended, reconcile recovery bindings and delete only operator-owned tenant write bindings.
Never delete RBAC objects that do not carry this operator's ownership labels.
```

This task is where ownership labels matter. If the existing operator cannot distinguish its own tenant bindings from external RBAC, the honest task is not "delete tenant access." The honest task is first "make ownership explicit." AI often skips that because it wants a shorter patch.

### Task 6: NetworkPolicyController Preserves Platform Paths

| Field | Value |
|---|---|
| Owned file | `controllers/network_policy_controller.go` |
| Active behavior | Reconcile policies from `spec.networkProfile` |
| Suspended behavior | Keep baseline isolation, observability, and control-plane egress |
| Acceptance check | Suspension does not create a blanket deny policy unless the spec names one |

Implementation instruction for the agent:

```text
Make suspension explicit in policy rendering.
Use the same baseline isolation policy in both modes.
Preserve observability and platform-control-plane egress while suspended.
Do not invent a new quarantine profile.
```

The trap here is security theater. A blanket deny looks decisive, but it can cut off metrics, logs, and recovery controllers during the exact moment operators need them.

### Task 7: AddOnController Freezes Add-On Drift

| Field | Value |
|---|---|
| Owned file | `controllers/addon_controller.go` |
| Active behavior | Install, upgrade, and uninstall add-ons to match `spec.addOns` |
| Suspended behavior | Keep installed add-ons present, but do not apply add-on set or version changes |
| Acceptance check | While suspended, new add-ons are not installed and removed add-ons are not uninstalled |

Implementation instruction for the agent:

```text
Add a suspended-mode branch around the add-on diff application.
In suspended mode, health-check existing operator-owned add-ons but skip install,
upgrade, and uninstall actions. On resume, reconcile against the latest spec.addOns.
```

This is deliberately different from `QuotaController`. SDD is useful because it lets different controllers have different suspension semantics without making the whole design feel arbitrary.

### Task 8: StatusController Aggregates Mode Convergence

| Field | Value |
|---|---|
| Owned files | `controllers/status_controller.go`, `internal/status/conditions.go` |
| Active behavior | `Suspended=False`, `Ready=True` after active convergence |
| Suspended behavior | `Suspended=True`, `Ready=True` after suspended convergence |
| Acceptance check | `Ready=False` while any required controller is incomplete |

Implementation instruction for the agent:

```text
Update status aggregation so Ready is derived from convergence to DesiredMode.
For spec.suspend=true, set Suspended=True only after Workspace, Quota, RBAC,
NetworkPolicy, and AddOn responsibilities have reported suspended-mode success.
For spec.suspend=false, set Suspended=False only after active-mode convergence.
Report the first blocking controller in Reason and Message.
```

A useful condition model:

| Controller | Internal signal | Blocks `Suspended=True`? | Blocks `Ready=True`? |
|---|---|---|---|
| WorkspaceController | `WorkspaceLifecycleReady` | Yes | Yes |
| QuotaController | `QuotaReady` | Yes | Yes |
| RbacController | `RbacSuspensionReady` | Yes | Yes |
| NetworkPolicyController | `NetworkPolicyReady` | Yes | Yes |
| AddOnController | `AddOnsSuspensionReady` | Yes | Yes |

If your actual operator does not have internal controller signals, do not let AI fake them with sleeps or optimistic status updates. Add the reporting path as a first-class task.

### Task 9: End-To-End Validation

| Field | Value |
|---|---|
| Owned file | `test/envtest/workspace_suspend_test.go` |
| Scope | Full reconcile behavior across the CR, namespace resources, RBAC, add-ons, and status |
| Acceptance check | Active to suspended to active round trip works without manual cleanup |

Implementation instruction for the agent:

```text
Write envtest coverage for the suspend and resume lifecycle.
Create a Workspace, wait for Ready=True and Suspended=False.
Set spec.suspend=true, wait for Suspended=True and Ready=True.
Assert namespace, finalizer, quota, baseline network policy, platform-admin RBAC,
and existing add-ons remain.
Assert tenant write RBAC is removed and add-on set changes are not applied.
Set spec.suspend=false, wait for Suspended=False and Ready=True.
Assert tenant RBAC and add-on reconciliation resume from the latest spec.
```

This is the implementation plan I would hand to AI agents. One agent can take API and helper work. Separate agents can take quota, RBAC, network policy, and add-ons if the repo is clean enough. Status and envtest should usually come after the controller contracts land because they integrate the results.

The unspoken truth: parallel AI work is only safe after the spec creates independent ownership boundaries. Without those boundaries, "parallel agents" mostly means parallel inconsistency.

## Beat 4: Map the Same Feature Across the SDD Repos

The useful way to compare SDD repos is not "which one is best?" That question is usually lazy. The better question is: where does this framework believe reliability comes from?

For the `WorkspaceOperator` suspension feature, each repo would put control in a different place.

| Repo | Reliability Theory | How It Would Shape `spec.suspend` | Best Fit | Failure Mode |
|---|---|---|---|---|
| [Spec Kit](https://github.com/github/spec-kit) | Constitution and phase gates | Put operator-wide rules in a constitution, then generate spec, plan, tasks, and implementation from that governing layer | Multi-team platform repos where rules must survive sessions | Heavy setup can become ceremony if the constitution is vague |
| [BMAD-METHOD](https://github.com/bmad-code-org/BMAD-METHOD) | Named expert roles | PM clarifies product semantics, Architect owns controller contracts, Developer breaks implementation stories, Test Architect defines verification | Teams that need cross-functional thinking before code | Role play can hide weak decisions if nobody challenges the output |
| [OpenSpec](https://github.com/Fission-AI/OpenSpec) | Change folders | Put the whole feature in one change folder with proposal, specs, design, and tasks, then archive it into source-of-truth docs after shipping | Brownfield codebases where one change must stay reviewable | Lightweight process can miss global operator principles |
| [GSD](https://github.com/gsd-build/get-shit-done) | Context engineering | Keep project state in persistent docs, split work into phase plans, execute controller tasks in fresh subagent contexts | Long tasks where context bloat and parallel execution are the bottleneck | Automation can outrun architectural judgment |
| [Superpowers](https://github.com/obra/superpowers) | Auto-triggered skills and TDD discipline | Force brainstorming, plan writing, test-first implementation, subagent review, and finishing workflow through agent behavior | Developers who want discipline embedded into the agent loop | If the generated plan is wrong, disciplined execution still builds the wrong thing |
| [Skills](https://github.com/mattpocock/skills) | Design discipline over owned process | Use grilling, shared language, TDD, diagnosis, and architecture improvement as composable practices around the feature | Senior engineers who want control without a framework owning the workflow | Too little structure for teams that need repeatable governance |

This table is the practical comparison. The same operator feature exposes each framework's bias.

### Spec Kit: Put Operator Law In The Constitution

Spec Kit's natural move is to create a local project constitution before feature work. For this operator, the constitution should not contain generic values like "write clean code." That is too soft to constrain AI.

A useful operator constitution would say:

```markdown
# WorkspaceOperator Constitution

## Controller Ownership

Each controller owns one reconciliation concern. A feature that changes cross-controller behavior must define each controller's responsibility before implementation.

## Public API Is The Only User Contract

Controllers must not introduce annotations, labels, or hidden ConfigMaps as user-facing control surfaces unless the spec explicitly adds them to the API contract.

## Status Means Convergence

`Ready=True` means the operator has converged to the desired mode. It does not mean tenant workloads are serving traffic.

## Suspension Is Not Deletion

Suspension must preserve namespaces, finalizers, quotas, baseline network policies, platform-admin access, and existing add-ons unless a feature spec explicitly says otherwise.

## Tests Must Prove Cross-Controller Semantics

Any feature touching more than one controller requires at least one integration-style test that proves the controllers converge together.
```

Then the flow becomes:

```text
/speckit.constitution
/speckit.specify workspace suspension
/speckit.clarify
/speckit.plan
/speckit.tasks
/speckit.analyze
/speckit.implement
```

What I would expect from a good Spec Kit run:

| Artifact | What It Must Contain For This Feature |
|---|---|
| Constitution | The controller ownership and status semantics above |
| Spec | The API field, invariants, non-goals, and per-controller contracts |
| Plan | Go/Kubebuilder implementation strategy, envtest approach, generated CRD update path |
| Tasks | The nine controller-sized tasks from Beat 3 |
| Analyze output | A mismatch check: every invariant has at least one task and one validation path |

Spec Kit is the strongest fit when the operator belongs to a platform org with multiple contributors. Its value is not the templates. Its value is that a future AI session should still know that suspension is not deletion.

The sharp critique: if your constitution says nothing more concrete than "write maintainable code and add tests," you have built a shrine, not a control system.

### BMAD-METHOD: Make Roles Argue Before Code

BMAD's useful move is not that the agents have names. The useful move is forcing different professional lenses before implementation.

For the operator feature, I would run the discussion like this:

| Role Lens | Question It Must Answer |
|---|---|
| Product / PM | What does "freeze a workspace" mean to the platform engineer during an incident? |
| Architect | Which controllers must change, and which invariants must hold globally? |
| Developer | What task slices can be implemented independently without semantic drift? |
| Test Architect | What tests prove suspension and resume across all controllers? |
| Tech Writer | How do users understand `Ready` versus `Suspended` without misreading dashboards? |

The BMAD version of the output would look less like one spec file and more like a packet:

```text
prd-workspace-suspend.md
architecture-workspace-suspend.md
stories/
  01-api-and-mode-helper.md
  02-rbac-suspension.md
  03-addon-freeze.md
  04-status-aggregation.md
test-strategy-workspace-suspend.md
decision-log.md
```

The decision log matters. For example:

```markdown
Decision: QuotaController continues reconciling while suspended.
Reason: Suspension blocks tenant change, not platform safety controls.
Rejected alternative: Freeze quota at the value observed when suspension began.
Risk: A quotaClass change during suspension can still affect workloads.
Mitigation: Only platform-owned spec changes are allowed during suspension.
```

BMAD is useful when the hard part is not coding but getting agreement. On a multi-controller operator, that is common. RBAC, networking, add-ons, and status often have different owners, and the first wrong answer tends to be socially convenient: "just pause everything."

The sharp critique: named agents do not create expertise by themselves. If the "Architect" fails to identify cross-controller invariants, you just get a well-formatted wrong answer.

### OpenSpec: Treat Suspension As A Brownfield Change

OpenSpec maps cleanly to this example because `spec.suspend` is a change to an existing operator, not a new project.

The change folder would be:

```text
openspec/changes/workspace-suspend/
  proposal.md
  specs/
    workspace-suspension.md
  design.md
  tasks.md
```

`proposal.md` should stay short:

```markdown
# Proposal: Workspace Suspension

## Why

Platform engineers need to freeze tenant-initiated changes during incidents without deleting namespace state or losing recovery access.

## What Changes

Add `spec.suspend` to `Workspace`.
Define suspended-mode behavior across lifecycle, quota, RBAC, network policy, add-on, and status controllers.

## What Does Not Change

Suspension is not deletion, quarantine, or disaster recovery.
```

The spec file would hold the contracts from Beat 2. `design.md` would explain the shared mode helper and status aggregation model. `tasks.md` would hold the nine tasks from Beat 3.

OpenSpec's strength is reviewability. A staff engineer can review the change folder before code generation and ask, "Did we cover every controller this feature touches?" That is exactly the right question for a brownfield operator.

The sharp critique: OpenSpec is intentionally lighter than constitutional systems. For this operator, I would add a local "operator invariants" section inside the change spec or project docs. Otherwise every change has to rediscover the same rules.

### GSD: Keep The Main Context Small While Agents Work

GSD's premise is that long AI sessions degrade as context grows. That maps to operator work because the agent must understand API types, generated manifests, reconciler patterns, status conventions, and tests. A single stuffed session is likely to forget one of them.

The GSD-shaped phase plan could be:

| Phase | Work |
|---|---|
| Phase 1 | Map existing controller conventions and status patterns |
| Phase 2 | Add API field, generated manifests, and shared mode helper |
| Phase 3 | Implement controller contracts in parallel where file ownership is independent |
| Phase 4 | Implement status aggregation and envtest coverage |
| Phase 5 | Verify, diagnose failures, and ship |

Persistent state should capture decisions that must survive context resets:

```markdown
# STATE.md excerpt

Current phase: Phase 3, controller contracts

Accepted decisions:
- `Ready=True` means desired mode converged.
- Quota and network policy continue reconciling while suspended.
- Add-on install, upgrade, and uninstall are frozen while suspended.
- RBAC removes operator-owned tenant write bindings only.

Do not reopen unless tests prove the decision unsafe:
- Suspension is not deletion.
- No annotations as hidden control plane.
```

GSD is strongest when you trust the spec and now need throughput. Controller tasks can run in parallel because file ownership is clear:

```text
Wave 1:
- API and mode helper

Wave 2:
- QuotaController
- RbacController
- NetworkPolicyController
- AddOnController

Wave 3:
- StatusController
- envtest lifecycle coverage
```

The sharp critique: GSD can make bad plans faster. If Phase 1 fails to understand the operator's status model, later phases will produce clean commits with bad semantics.

### Superpowers: Force The Agent To Behave

Superpowers is less about a spec folder and more about making the coding agent follow a disciplined workflow automatically.

For this feature, the good Superpowers path is:

```text
brainstorming
writing-plans
test-driven-development
subagent-driven-development
requesting-code-review
finishing-a-development-branch
```

That maps to the operator like this:

| Superpowers Step | Operator Output |
|---|---|
| Brainstorming | Clarifies whether suspension means pause, quarantine, deletion, or access freeze |
| Writing plans | Produces the nine file-specific tasks from Beat 3 |
| TDD | Forces failing tests before controller changes |
| Subagent-driven development | Gives each controller task to a fresh agent with spec compliance review |
| Code review | Blocks violations such as deleting namespaces or inventing annotations |
| Finishing branch | Verifies tests and presents merge choices |

The most valuable part here is test-first pressure. For example, before touching `RbacController`, write the failing test:

```go
func TestSuspendedWorkspaceRemovesTenantWriteRBACButKeepsPlatformAdmin(t *testing.T) {
    // Create active Workspace and wait for tenant + admin RBAC.
    // Set spec.suspend=true.
    // Assert tenant write binding is gone.
    // Assert platform-admin binding remains.
}
```

If an agent writes code before the test, the workflow should reject it. That sounds strict until you remember the feature is incident-control behavior. "Looks right" is not enough.

The sharp critique: discipline cannot rescue the wrong design. If the approved plan says "pause all controllers," Superpowers can execute that mistake beautifully.

### Skills: Use The Dissent Instead Of Ignoring It

Matt Pocock's `skills` repo is useful here because it pushes against process-owning frameworks. The claim worth taking seriously is that frameworks can steal control from the engineer and hide design weakness behind generated process artifacts.

For the operator feature, the Skills-style flow would be smaller:

```text
/grill-me
/grill-with-docs
/tdd
/diagnose
/improve-codebase-architecture
```

The grilling questions are the core:

| Question | Why It Matters |
|---|---|
| What exactly is tenant-initiated change? | Determines whether RBAC, add-ons, quotas, and network policy should freeze |
| Who can modify `spec.suspend`? | Determines whether suspension itself needs admission or authorization checks |
| Does `Ready=True` mean active traffic or operator convergence? | Prevents status semantics from lying |
| What resources are operator-owned versus user-owned? | Prevents accidental deletion of external RBAC or workloads |
| What is the minimum test that proves resume is safe? | Prevents one-way suspension features |

This is not anti-spec. It is anti-outsourcing-your-design-brain. In a real FAANG-scale codebase, that critique matters. The operator may already have conventions for finalizers, conditions, events, ownership labels, and envtest helpers. A generic SDD workflow that ignores those conventions will produce alien code.

The sharp critique cuts both ways: composable skills preserve senior-engineer control, but they rely on the senior engineer actually supplying control. If the human is vague, a lighter process gives the agent more room to drift.

### The Staff Engineer Choice

For this `WorkspaceOperator`, I would not blindly pick one repo. I would combine the theories:

| Need | Tooling Move |
|---|---|
| Durable operator laws | Spec Kit-style constitution |
| Brownfield feature review | OpenSpec-style change folder |
| Design pressure | Skills-style grilling before implementation |
| Parallel controller work | GSD-style fresh contexts after task ownership is clear |
| Test discipline | Superpowers-style TDD and code review gates |
| Cross-functional ambiguity | BMAD-style role lenses when product, platform, and SRE disagree |

The practical flow I would actually use:

```text
1. Grill the requirement until "suspend" has one meaning.
2. Write the operator invariants once.
3. Create a change folder for workspace-suspend.
4. Produce spec, design, tasks, and validation contract.
5. Run a consistency check: every invariant has a task and test.
6. Dispatch independent controller tasks only after ownership is clear.
7. Review for spec compliance before code style.
8. Merge only with an evidence bundle.
```

That is the non-theatrical version of SDD. The framework is not the point. The point is putting the feature's semantics somewhere more durable than chat history and more reviewable than generated code.

### Detailed Flow: Spec Kit Style

Spec Kit is the best mental model when the operator has rules that must outlive one feature. For `WorkspaceOperator`, the flow should feel like constitutional engineering first, code generation second.

| Step | Input | Output | Gate |
|---|---|---|---|
| 0. Inspect the codebase | Existing controllers, CRD types, status helpers, tests | Controller map and current conventions | Do not write a constitution before understanding how the operator already works |
| 1. Write constitution | Operator invariants | Durable principles for controller ownership, status, deletion, RBAC, and tests | Reject generic principles that cannot fail a patch |
| 2. Specify feature | `spec.suspend` request | Feature spec with public API, non-goals, invariants, per-controller contracts | Every controller touched by suspension has an explicit responsibility |
| 3. Clarify unknowns | Ambiguous product and platform semantics | Answered questions or explicit deferred decisions | No code until "suspend" has one meaning |
| 4. Plan implementation | Spec plus repo conventions | Technical plan with files, generation commands, test strategy, risks | Plan follows existing Kubebuilder and status patterns |
| 5. Generate tasks | Plan | Ordered task list with file ownership and acceptance checks | No task spans unrelated controllers unless it is an integration task |
| 6. Analyze consistency | Constitution, spec, plan, tasks | Traceability matrix | Every invariant maps to at least one task and one validation |
| 7. Implement | Tasks | Code changes, tests, generated manifests | Implement one task at a time and reject semantic drift |

The traceability matrix is the underrated artifact. For this feature, it should look like this:

| Invariant | Implementation Task | Validation |
|---|---|---|
| Suspension is not deletion | WorkspaceController identity task | Envtest asserts namespace and finalizer remain |
| Tenant write access is removed | RbacController task | RBAC test asserts tenant write binding is absent |
| Platform-admin access remains | RbacController task | RBAC test asserts admin binding remains |
| Add-ons do not roll forward | AddOnController task | Envtest asserts new add-on is not installed while suspended |
| Quota remains current | QuotaController task | Test updates `quotaClass` while suspended |
| `Ready=True` means mode converged | StatusController task | Status test covers active and suspended convergence |

A strong Spec Kit-style implementation prompt would be:

```text
Implement Task 5: RbacController suspension behavior.

Authority order:
1. WorkspaceOperator constitution
2. workspace-suspend spec
3. implementation plan
4. existing repo conventions

Scope:
- Modify controllers/rbac_controller.go and its direct tests only.
- Do not change Workspace API types.
- Do not change StatusController.

Contract:
- Active mode reconciles tenant and platform-admin role bindings.
- Suspended mode removes only operator-owned tenant write role bindings.
- Suspended mode preserves platform-admin recovery bindings.
- Do not delete RBAC objects missing this operator's ownership labels.

Stop and report instead of coding if ownership labels are not sufficient to
distinguish operator-owned tenant RBAC from external RBAC.
```

The staff-level review is not "does the code look clean?" First review is constitutional: did the patch violate operator law? Only after that does code style matter.

### Detailed Flow: BMAD Style

BMAD is useful when the feature needs argument before implementation. For `spec.suspend`, the danger is that platform, security, SRE, and product all hear different meanings in the word "freeze."

The flow should create disagreement early:

| Phase | Role Lens | Concrete Output |
|---|---|---|
| Analysis | Product / PM | Incident story, user journey, scope, non-goals |
| Planning | Architect | Controller responsibility map and failure semantics |
| Solutioning | Developer + Architect | Story breakdown with file ownership |
| Test Strategy | Test Architect | Unit, integration, envtest, and regression plan |
| Documentation | Tech Writer | User-facing condition semantics and runbook notes |
| Readiness Gate | All roles | PASS, CONCERNS, or FAIL before implementation |

The BMAD packet for this feature should include these artifacts:

```text
01-prd-workspace-suspend.md
02-architecture-workspace-suspend.md
03-test-strategy-workspace-suspend.md
04-decision-log.md
stories/
  WS-SUSP-001-api-and-mode-helper.md
  WS-SUSP-002-lifecycle-and-quota.md
  WS-SUSP-003-rbac-suspension.md
  WS-SUSP-004-network-policy.md
  WS-SUSP-005-addon-freeze.md
  WS-SUSP-006-status-aggregation.md
  WS-SUSP-007-envtest-roundtrip.md
```

A useful role debate would look like this:

| Question | PM Answer | Architect Challenge | Final Decision |
|---|---|---|---|
| Does suspend block all changes? | It freezes tenant changes | Platform safety controls must still update | Quota and network policy continue reconciling |
| Does suspend remove access? | Tenant should not mutate workspace | Recovery access must survive | Remove tenant write RBAC only |
| Does suspend stop add-ons? | Avoid disruption during incident | Existing agents may be needed for recovery | Keep installed add-ons, freeze changes |
| Is `Ready=True` allowed while suspended? | That sounds confusing | Ready means operator convergence | `Ready=True` and `Suspended=True` is valid |

The implementation-readiness gate should be blunt:

```markdown
Readiness: CONCERNS

Blocking concerns:
- We have not defined who is authorized to set `spec.suspend`.
- Existing RBAC objects do not all have ownership labels.
- StatusController currently cannot tell which controller is blocking convergence.

Decision:
- Do not implement controller deletion logic until RBAC ownership is explicit.
- Add a prerequisite story for ownership labeling if the current repo lacks it.
```

BMAD's strength is that it makes ambiguity visible. Its weakness is that a polished packet can feel like progress even when the decisions are still mushy. The gate has to be willing to say FAIL.

### Detailed Flow: OpenSpec Style

OpenSpec is the cleanest fit when you want the feature to live as a reviewable brownfield change. You do not start by reorganizing the repo. You create one change folder and make the delta explicit.

The folder should be:

```text
openspec/changes/workspace-suspend/
  proposal.md
  design.md
  tasks.md
  specs/
    workspace.md
    rbac.md
    status.md
```

`proposal.md` answers why the change exists:

```markdown
# Workspace Suspension

## Problem

During incidents, platform engineers need to freeze tenant-initiated changes
without deleting workspace state or losing recovery access.

## Scope

Add `spec.suspend` and define suspended-mode behavior across lifecycle, quota,
RBAC, network policy, add-on, and status controllers.

## Out Of Scope

- Deleting namespaces or workloads
- Replacing disaster recovery
- Introducing annotation-based control
```

`specs/workspace.md` should express requirements as scenarios:

```markdown
## ADDED Requirements

### Requirement: Workspace exposes suspend intent

The `Workspace` API MUST include `spec.suspend` as a boolean field defaulting to
`false`.

#### Scenario: Workspace enters suspended mode

Given a Workspace with `spec.suspend=false`
When a platform engineer sets `spec.suspend=true`
Then the operator must converge the Workspace into suspended mode
And the namespace, finalizer, quota, baseline network policy, platform-admin RBAC,
and existing add-ons must remain.
```

`specs/rbac.md` should isolate access semantics:

```markdown
## ADDED Requirements

### Requirement: Suspension removes tenant write access

When a Workspace is suspended, the operator MUST remove operator-owned tenant
write role bindings and MUST preserve platform-admin recovery bindings.

#### Scenario: External RBAC exists

Given a RoleBinding not labeled as owned by WorkspaceOperator
When the Workspace is suspended
Then the operator must not delete that RoleBinding.
```

`design.md` explains how the operator will satisfy those requirements:

```markdown
# Design

## Shared Mode Helper

All controllers call `workspace.DesiredMode(ws)` instead of interpreting
`spec.suspend` independently.

## Controller Behavior

Quota and network policy continue reconciling because they are platform safety
controls. Add-on install, upgrade, and uninstall are frozen because they can
introduce incident-time drift.

## Status

`Ready=True` means the operator converged to the desired mode. During suspended
mode, `Ready=True` and `Suspended=True` can both be true.
```

`tasks.md` is the Beat 3 task graph, but with checkboxes:

```markdown
- [ ] Add `spec.suspend` and condition constants.
- [ ] Add shared `DesiredMode` helper.
- [ ] Keep WorkspaceController lifecycle repair active while suspended.
- [ ] Prove QuotaController continues reconciling while suspended.
- [ ] Remove tenant write RBAC and preserve platform-admin RBAC.
- [ ] Preserve baseline network policies and platform egress.
- [ ] Freeze add-on install, upgrade, and uninstall while suspended.
- [ ] Aggregate status from per-controller convergence.
- [ ] Add envtest active-to-suspended-to-active round trip.
```

The OpenSpec review gate is simple:

```text
Before code:
- Does proposal explain why this change exists?
- Does every modified behavior appear under specs/?
- Does design explain cross-controller semantics?
- Does tasks.md cover every requirement?

Before archive:
- Did shipped behavior match the change spec?
- Did any requirement change during implementation?
- Were the final docs updated from the accepted delta?
```

OpenSpec's power is that a reviewer can inspect one folder and understand the whole change. The missing piece is global operator law. If the repo has repeated SDD changes, add a stable operator-invariants doc and link it from each change.

### Detailed Flow: GSD Style

GSD is useful after the design is clear and the bottleneck is context management. The goal is to keep the main session small while fresh agents do bounded work.

The flow should start with a codebase map:

```markdown
# CONTEXT.md

Relevant files:
- api/v1/workspace_types.go: public Workspace API and conditions
- controllers/workspace_controller.go: namespace and finalizer lifecycle
- controllers/quota_controller.go: ResourceQuota and LimitRange
- controllers/rbac_controller.go: tenant and platform-admin access
- controllers/network_policy_controller.go: namespace isolation
- controllers/addon_controller.go: add-on install and upgrade
- controllers/status_controller.go: user-visible status aggregation

Repo conventions:
- Controllers do not update public status directly except StatusController.
- Operator-owned resources carry `platform.example.com/owner=workspace-operator`.
- Envtest waits for status conditions through `Eventually`.
```

Then define persistent project state:

```markdown
# PROJECT.md

Goal: Add `spec.suspend` to Workspace without deleting namespace state or
breaking platform-admin recovery.

Reliability theory: preserve main context for decisions; use fresh subagents for
bounded controller changes.
```

```markdown
# REQUIREMENTS.md

R1: `spec.suspend=false` remains default behavior.
R2: Suspended mode preserves namespace identity and platform safety controls.
R3: Suspended mode removes tenant write access only.
R4: Suspended mode freezes add-on changes.
R5: Status reports convergence to active or suspended mode.
R6: Resume reconciles from the latest spec without manual cleanup.
```

The execution plan is wave-based:

| Wave | Agents | Reason |
|---|---|---|
| 1 | API/helper agent | Everyone else depends on the field and shared mode helper |
| 2 | Quota, RBAC, network policy, add-on agents | Independent controller files after mode helper exists |
| 3 | Status agent | Needs controller signals from Wave 2 |
| 4 | Envtest agent | Needs all behavior integrated |
| 5 | Verification agent | Checks spec compliance and failure evidence |

Each subagent gets a narrow context packet:

```text
You are implementing Wave 2, RBAC only.

Read:
- REQUIREMENTS.md
- CONTEXT.md
- controllers/rbac_controller.go
- existing RBAC tests

Do:
- Remove operator-owned tenant write bindings while suspended.
- Preserve platform-admin bindings.
- Add tests for both behaviors.

Do not:
- Modify API types.
- Modify StatusController.
- Delete external RBAC.
- Interpret suspension differently from `workspace.DesiredMode`.

Return:
- Files changed
- Tests added
- Spec requirements covered
- Any blocker that prevented full compliance
```

The main session should not keep all code details in memory. It should keep decisions, risks, and merge state:

```markdown
# STATE.md

Wave 2 status:
- Quota: complete, test added for quotaClass update while suspended.
- RBAC: blocked, ownership labels inconsistent in existing fixtures.
- NetworkPolicy: complete, baseline egress preserved.
- AddOn: complete, install/upgrade/uninstall skipped while suspended.

Current blocker:
RBAC needs ownership-label cleanup before safe deletion can be implemented.
```

The critical GSD gate is after every wave:

```text
Wave review:
- Did any agent edit outside its owned files?
- Did any agent reopen a settled semantic decision?
- Did every completed task add or update a test?
- Did any blocker reveal a missing prerequisite task?
```

GSD is not a replacement for design. It is a way to keep the AI from drowning in its own context after the design has already become crisp.

### Detailed Flow: Superpowers Style

Superpowers is strongest when you want the agent's behavior to enforce discipline. The flow is less about where files live and more about what the agent is allowed to do next.

The practical flow:

| Step | Rule | Operator Example |
|---|---|---|
| Brainstorm | No code until ambiguity is surfaced | What does "freeze" mean for RBAC, add-ons, quota, and status? |
| Write plan | Plan uses exact files and 2-to-5 minute tasks | One task for API field, one for mode helper, one per controller |
| TDD | Test must fail before implementation | RBAC test proves tenant write removed and admin retained |
| Implement | Smallest code to pass the test | Change only RBAC rendering/deletion path |
| Refactor | Improve shape without changing behavior | Extract tenant binding classification helper |
| Subagent review | First spec compliance, then code quality | Does code delete only operator-owned RBAC? |
| Finish | Verify full branch and present merge options | Run unit tests and envtest, summarize evidence |

The plan should be extremely mechanical:

```markdown
# Plan: Workspace Suspension

## Task 1: API field

Files:
- api/v1/workspace_types.go

Steps:
1. Add `Suspend bool`.
2. Add condition constant.
3. Regenerate CRD.
4. Run API package tests.

## Task 2: RBAC failing test

Files:
- controllers/rbac_controller_test.go

Steps:
1. Create active Workspace.
2. Assert tenant write and platform-admin bindings exist.
3. Set `spec.suspend=true`.
4. Expect tenant write binding removed.
5. Expect platform-admin binding retained.
6. Confirm the test fails before implementation.
```

The TDD loop for RBAC should be:

```text
RED:
- Add failing test for suspended RBAC behavior.
- Confirm it fails because tenant write binding remains.

GREEN:
- Add suspended-mode branch in desired RBAC calculation.
- Delete only operator-owned tenant write binding.
- Preserve platform-admin binding.

REFACTOR:
- Extract `isOperatorOwnedTenantWriteBinding`.
- Keep behavior unchanged.
```

The subagent review prompt:

```text
Review this RBAC change in two passes.

Pass 1: Spec compliance
- Does suspended mode remove tenant write access?
- Does it preserve platform-admin access?
- Does it avoid deleting external RBAC?
- Does it avoid changing unrelated controllers?

Pass 2: Code quality
- Is ownership classification readable?
- Are tests deterministic?
- Are errors surfaced instead of swallowed?

Return only blocking issues first.
```

The hidden value is sequencing. The agent is not trusted to "be careful." The workflow narrows what it may do next.

### Detailed Flow: Skills Style

The Skills-style flow starts with discomfort: before writing artifacts, force the engineer to prove they understand the design.

The `/grill-me` pass should ask questions like:

| Question | Bad Answer | Better Answer |
|---|---|---|
| What does suspend freeze? | Everything | Tenant-initiated mutation and add-on drift, not platform safety controls |
| Who can resume? | Anyone with update access | Only platform operators or automation with explicit RBAC |
| Is suspended ready? | No | It can be `Ready=True` if suspended mode converged |
| What should happen to new add-ons in spec? | Install later maybe | Do not install while suspended; reconcile latest spec on resume |
| What does the operator own? | The namespace | Only resources with its ownership contract |

Then `/grill-with-docs` creates the shared language:

```markdown
# Ubiquitous Language

Suspension:
The desired mode where tenant write access and add-on drift are frozen while
workspace state and platform recovery paths remain intact.

Active mode:
The desired mode where all controllers reconcile the latest Workspace spec.

Converged:
All required controllers have reconciled their responsibility for the desired
mode and StatusController has observed those signals.

Operator-owned RBAC:
RBAC objects created and labeled by WorkspaceOperator. External RBAC is not
owned by this feature and must not be deleted.
```

Then use `/tdd` around the riskiest behavior first. Do not start with the API field because that is easy. Start with the semantic danger:

```text
First TDD target:
Suspended workspace removes tenant write RBAC but keeps platform-admin RBAC.

Why first:
This is the highest blast-radius behavior. A bug can lock out recovery or leave
tenant mutation open during an incident.
```

Use `/diagnose` when the design hits a codebase truth:

```markdown
Diagnosis: RBAC ownership is not explicit enough.

Observed:
- Some tenant role bindings have owner labels.
- Older fixtures do not.
- Deletion code cannot safely distinguish operator-owned tenant write RBAC from external RBAC.

Conclusion:
The suspension feature has a prerequisite: normalize ownership labels before
implementing deletion.

Decision:
Add a migration-safe ownership classification task before RBAC suspension.
```

Use `/improve-codebase-architecture` only if the feature exposes a structural flaw:

```markdown
Architecture improvement candidate:

Problem:
Each controller writes partial status independently, making it impossible to
derive `Ready` from whole-mode convergence.

Deep module move:
Introduce `internal/status` as the only status aggregation layer. Controllers
publish internal readiness signals; StatusController translates them into public
conditions.

Boundary:
Do not refactor all status behavior in the same PR as suspension unless the
current status model blocks correctness.
```

Skills-style work is powerful because it keeps the human responsible for design. The price is that it needs a strong human. A vague engineer with lightweight skills is still vague.

### Detailed Combined Flow I Would Use

For a real production operator, I would use a hybrid flow:

| Order | Move | Why |
|---|---|---|
| 1 | Skills-style grilling | Kill ambiguity before process starts |
| 2 | Spec Kit-style invariants | Preserve operator law across sessions |
| 3 | OpenSpec-style change folder | Keep this feature reviewable as one brownfield change |
| 4 | Beat 3 task graph | Create file ownership boundaries |
| 5 | Superpowers-style TDD on risky controllers | Prove behavior before implementation |
| 6 | GSD-style parallel execution | Use fresh contexts only after tasks are independent |
| 7 | BMAD-style readiness gate if teams disagree | Force unresolved product/platform/SRE conflict into the open |
| 8 | Evidence bundle | Merge with proof, not confidence |

The final evidence bundle should be boring and specific:

```markdown
# Evidence: Workspace Suspension

Spec:
- workspace-suspend proposal reviewed
- controller contracts reviewed
- unresolved questions: none

Tests:
- API default test passed
- RBAC suspension test passed
- Add-on freeze test passed
- Quota update while suspended test passed
- Active -> suspended -> active envtest passed

Manual review:
- No namespace deletion path added
- No annotation-based control surface added
- No controller directly redefines suspension mode
- Status semantics match spec table

Known risks:
- Existing external RBAC without ownership labels is preserved
- Add-on health checks continue, but add-on upgrades wait until resume
```

That is the flow I trust: spec before code, tests before risky behavior, parallelism only after ownership is clear, and merge only after evidence exists. Everything else is branding.
