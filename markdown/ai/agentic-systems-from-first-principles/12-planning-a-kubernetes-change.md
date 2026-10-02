# Planning a Kubernetes change

So far every tool observes the cluster. A request such as "add one replica to checkout/api" is different. The model can suggest it, but the model should not decide that it is authorized, safe, or ready to run.

We will separate a *proposal* from an *effect*. A proposal names an exact Deployment, current replica count, desired count, and Kubernetes resource version. The planner reads the Deployment and asks the API server to validate a candidate update with dry-run. It returns a plan for review. It does not apply the update.

![Chapter map: scale request, planner checks, dry-run, plan](assets/chapter-map-12.svg)

> [!NOTE]
> Dry-run checks a candidate against the API server. `ScalePlan` is review material, not permission to update.

Why scale by one? The operation is small enough to inspect, but it still teaches the hard parts: policy limits, admission, concurrent changes, and the fact that a dry-run is not approval. The same shape can later apply to a rollout annotation or a configuration patch.

> [!IMPORTANT]
> This example is for a Deployment that is not managed by a HorizontalPodAutoscaler or another replica controller. If something else owns `spec.replicas`, a successful update can be immediately changed back. Determine field ownership and workload policy before enabling this operation in a real cluster.

## Name the plan before writing code

![A proposed scale change becomes a bounded plan, passes Kubernetes dry-run, waits for approval, then may be committed in a later chapter](assets/change-lifecycle.svg)

A plan must be precise enough that a reviewer can approve *this* change, not a vague instruction that the agent may reinterpret later.

| Field | Why it is present |
| --- | --- |
| Deployment UID and resource version | Tie the plan to the object and version we inspected. |
| From and to | Show the numerical effect without making a later executor recompute it. |
| Operation ID | Give retries one stable name. Chapter 13 will write it on the Deployment. |
| Digest | Bind approval to the stored plan bytes; it is not itself an authorization token. |

The policy for this exercise allows only namespace `checkout`, a target between one and five replicas, and a change of exactly one replica. Those limits are Go checks, not prompt instructions. Kubernetes RBAC still needs to restrict the identity that performs the eventual update.

Put this in `scale_plan.go` in package `investigator`:

```go
package investigator

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"

	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/client-go/kubernetes"
)

const scaleOperationAnnotation = "agent.example.com/scale-operation"

type ScaleRequest struct {
	Namespace  string
	Deployment string
	Target     int32
}

type ScalePlan struct {
	ID              string `json:"id"`
	Namespace       string `json:"namespace"`
	Deployment      string `json:"deployment"`
	UID             string `json:"uid"`
	ResourceVersion string `json:"resource_version"`
	From            int32  `json:"from"`
	To              int32  `json:"to"`
	Digest          string `json:"digest"`
}

func PlanDeploymentScale(
	ctx context.Context,
	client kubernetes.Interface,
	allowedNamespace string,
	request ScaleRequest,
) (ScalePlan, error) {
	if client == nil || allowedNamespace == "" ||
		request.Namespace != allowedNamespace ||
		request.Deployment == "" || request.Target < 1 || request.Target > 5 {
		return ScalePlan{}, errors.New("scale request is outside policy")
	}
	deployment, err := client.AppsV1().Deployments(request.Namespace).Get(
		ctx, request.Deployment, metav1.GetOptions{},
	)
	if err != nil {
		return ScalePlan{}, fmt.Errorf("read deployment: %w", err)
	}
	if deployment == nil || deployment.Spec.Replicas == nil ||
		deployment.UID == "" || deployment.ResourceVersion == "" {
		return ScalePlan{}, errors.New("deployment has no stable version")
	}
	from := *deployment.Spec.Replicas
	if request.Target != from+1 && request.Target != from-1 {
		return ScalePlan{}, errors.New("this planner changes one replica at a time")
	}
	id, err := NewCallID()
	if err != nil {
		return ScalePlan{}, err
	}
	candidate := deployment.DeepCopy()
	candidate.Spec.Replicas = &request.Target
	if candidate.Annotations == nil {
		candidate.Annotations = make(map[string]string)
	}
	candidate.Annotations[scaleOperationAnnotation] = id
	checked, err := client.AppsV1().Deployments(request.Namespace).Update(
		ctx, candidate,
		metav1.UpdateOptions{DryRun: []string{metav1.DryRunAll}},
	)
	if err != nil {
		return ScalePlan{}, fmt.Errorf("Kubernetes dry-run rejected scale: %w", err)
	}
	if checked == nil || checked.Spec.Replicas == nil ||
		*checked.Spec.Replicas != request.Target {
		return ScalePlan{}, errors.New("dry-run changed the requested replica count")
	}
	plan := ScalePlan{
		ID: id, Namespace: request.Namespace, Deployment: request.Deployment,
		UID:             string(deployment.UID),
		ResourceVersion: deployment.ResourceVersion,
		From:            from, To: request.Target,
	}
	encoded, err := json.Marshal(plan)
	if err != nil {
		return ScalePlan{}, err
	}
	sum := sha256.Sum256(encoded)
	plan.Digest = hex.EncodeToString(sum[:])
	return plan, nil
}
```

`NewCallID` comes from Chapter 3. The candidate carries the fetched resource version, so Kubernetes can reject a concurrent change. The planner does not create a second Deployment object in our journal; it stores only the fields a reviewer and executor need. A dry-run request runs normal server validation and admission without persisting the update ([Kubernetes dry-run](https://kubernetes.io/docs/reference/using-api/api-concepts/#dry-run)).

> [!CAUTION]
> Dry-run tells us that this candidate was acceptable *at planning time*. It does not reserve the object. Another actor may update the Deployment before approval. Chapter 13 must check the UID, resource version, and old replica count again; it cannot treat a green dry-run as a promise that a later write will succeed.

## Test the boundary before adding approval

A fake Kubernetes client does not enforce dry-run semantics by itself. In the test, a reactor inspects the update options and returns the candidate without storing it. That makes the assertion meaningful: if the planner forgets `DryRunAll`, the test fails.

Put this in `scale_plan_test.go`:

```go
package investigator

import (
	"context"
	"fmt"
	"testing"

	appsv1 "k8s.io/api/apps/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	"k8s.io/client-go/kubernetes/fake"
	ktesting "k8s.io/client-go/testing"
)

func TestScalePlanUsesDryRunAndDoesNotPersist(t *testing.T) {
	replicas := int32(2)
	client := fake.NewSimpleClientset(&appsv1.Deployment{
		ObjectMeta: metav1.ObjectMeta{
			Namespace: "checkout", Name: "api",
			UID: types.UID("deployment-uid"), ResourceVersion: "7",
		},
		Spec: appsv1.DeploymentSpec{Replicas: &replicas},
	})
	dryRunSeen := false
	client.PrependReactor("update", "deployments",
		func(action ktesting.Action) (bool, runtime.Object, error) {
			update := action.(ktesting.UpdateActionImpl)
			opts := update.GetUpdateOptions()
			if len(opts.DryRun) != 1 || opts.DryRun[0] != metav1.DryRunAll {
				return true, nil, fmt.Errorf("update was not a dry-run")
			}
			candidate := update.GetObject().(*appsv1.Deployment)
			if candidate.Annotations[scaleOperationAnnotation] == "" {
				return true, nil, fmt.Errorf("operation ID was not attached")
			}
			dryRunSeen = true
			return true, candidate, nil
		})
	plan, err := PlanDeploymentScale(
		context.Background(), client, "checkout",
		ScaleRequest{Namespace: "checkout", Deployment: "api", Target: 3},
	)
	if err != nil {
		t.Fatal(err)
	}
	if !dryRunSeen || plan.From != 2 || plan.To != 3 ||
		plan.ResourceVersion != "7" || plan.Digest == "" {
		t.Fatalf("incomplete plan: %+v", plan)
	}
	stored, err := client.AppsV1().Deployments("checkout").Get(
		context.Background(), "api", metav1.GetOptions{},
	)
	if err != nil || *stored.Spec.Replicas != 2 {
		t.Fatalf("dry-run changed stored replicas: %+v, err=%v", stored, err)
	}
}

func TestScalePlanRejectsOutOfScopeRequestBeforeKubernetes(t *testing.T) {
	client := fake.NewSimpleClientset()
	_, err := PlanDeploymentScale(context.Background(), client, "checkout",
		ScaleRequest{Namespace: "payments", Deployment: "api", Target: 3})
	if err == nil || len(client.Actions()) != 0 {
		t.Fatalf("out-of-scope request reached Kubernetes: %v", err)
	}
}
```

The test uses a fake API boundary; it does not prove that a real admission webhook accepts the update. For a deployment test, run the same planner against a disposable namespace and verify the object stays unchanged. The code has done its job when it produces a reviewable plan, not when it quietly updates the cluster.

Chapter 13 will give that plan a durable approval record and an executor. The executor will not ask the model to invent another target after approval.
