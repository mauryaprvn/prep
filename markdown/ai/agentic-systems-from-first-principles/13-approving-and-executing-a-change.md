# Approving and executing a change

The scale plan from Chapter 12 is a description, not permission. A dry-run may have succeeded, but nobody has agreed to change the Deployment. We need a point where a human reviews the exact plan and a separate executor applies exactly those bytes.

The approval path has one rule worth keeping in view: **the model never calls the approval function**. An authenticated human-facing API or CLI supplies the approval. The agent may present the plan and wait. It does not convert a persuasive answer into authorization.

The [change lifecycle diagram](assets/change-lifecycle.svg) now reaches its last two boxes. The file store below is deliberately single-worker, like Chapter 3's journal. It lets us rehearse a restart; it is not a distributed lock or a substitute for a transactional database.

![Chapter map: stored plan, human approval, live recheck, apply or refuse](assets/chapter-map-13.svg)

> [!NOTE]
> Approval comes from an authenticated human-facing path, never from the model. The executor rechecks the exact plan before updating.

## Store the plan and its approval

The record has three phases: `planned`, `approved`, and `applied`. Approval stores the plan digest and reviewer identity supplied by the trusted approval entry point. The digest detects a plan mismatch; it is not a signature and does not prove who approved it.

Put this in `scale_store.go`:

```go
package investigator

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sync"
)

type ScaleRecord struct {
	Plan       ScalePlan `json:"plan"`
	Phase      string    `json:"phase"`
	ApprovedBy string    `json:"approved_by,omitempty"`
}

type ScaleFileStore struct {
	dir string
	mu  sync.Mutex
}

func NewScaleFileStore(dir string) (*ScaleFileStore, error) {
	if dir == "" {
		return nil, errors.New("scale store directory is required")
	}
	if err := os.MkdirAll(dir, 0700); err != nil {
		return nil, err
	}
	return &ScaleFileStore{dir: dir}, nil
}

func validScalePlan(plan ScalePlan) bool {
	digest := plan.Digest
	plan.Digest = ""
	encoded, err := json.Marshal(plan)
	if err != nil {
		return false
	}
	sum := sha256.Sum256(encoded)
	return digest != "" && digest == hex.EncodeToString(sum[:])
}

func (s *ScaleFileStore) path(id string) (string, error) {
	if len(id) != 32 {
		return "", errors.New("invalid scale plan ID")
	}
	for _, c := range id {
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return "", errors.New("invalid scale plan ID")
		}
	}
	return filepath.Join(s.dir, id+".json"), nil
}

func (s *ScaleFileStore) load(path string) (ScaleRecord, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return ScaleRecord{}, err
	}
	var record ScaleRecord
	if err := json.Unmarshal(data, &record); err != nil {
		return ScaleRecord{}, err
	}
	if !validScalePlan(record.Plan) {
		return ScaleRecord{}, errors.New("stored plan digest is invalid")
	}
	return record, nil
}

func (s *ScaleFileStore) Load(id string) (ScaleRecord, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	path, err := s.path(id)
	if err != nil {
		return ScaleRecord{}, err
	}
	return s.load(path)
}

func (s *ScaleFileStore) Create(plan ScalePlan) error {
	if !validScalePlan(plan) {
		return errors.New("invalid plan digest")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	path, err := s.path(plan.ID)
	if err != nil {
		return err
	}
	if _, err := os.Stat(path); err == nil {
		return errors.New("plan already exists")
	} else if !os.IsNotExist(err) {
		return err
	}
	return s.write(path, ScaleRecord{Plan: plan, Phase: "planned"})
}

func (s *ScaleFileStore) Change(
	id string, edit func(*ScaleRecord) error,
) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	path, err := s.path(id)
	if err != nil {
		return err
	}
	record, err := s.load(path)
	if err != nil {
		return err
	}
	if err := edit(&record); err != nil {
		return err
	}
	return s.write(path, record)
}

func (s *ScaleFileStore) write(path string, record ScaleRecord) error {
	if !validScalePlan(record.Plan) {
		return errors.New("refusing to store a changed plan")
	}
	file, err := os.CreateTemp(s.dir, "scale-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	if err := file.Chmod(0600); err != nil {
		file.Close()
		return err
	}
	if err := json.NewEncoder(file).Encode(record); err != nil {
		file.Close()
		return err
	}
	if err := file.Sync(); err != nil {
		file.Close()
		return err
	}
	if err := file.Close(); err != nil {
		return err
	}
	if err := os.Rename(file.Name(), path); err != nil {
		return fmt.Errorf("commit scale record: %w", err)
	}
	return nil
}
```

The path check rejects anything except a 32-character lowercase hex ID. The store writes a temporary file, syncs it, then renames it over the record. This is sufficient for a local exercise with one process and a filesystem where same-directory rename is atomic. It does not coordinate multiple workers, and it does not make power-loss durability guarantees across all filesystems. Use a transactional store and a unique plan ID constraint before running several replicas.

The approval function changes only a stored plan. It accepts the digest the reviewer saw and refuses to approve a different one:

```go
func ApproveScale(
    store *ScaleFileStore,
    planID, displayedDigest, verifiedApprover string,
) error {
    if store == nil || verifiedApprover == "" {
        return errors.New("store and verified approver are required")
    }
    return store.Change(planID, func(record *ScaleRecord) error {
        if record.Phase != "planned" ||
            record.Plan.Digest != displayedDigest {
            return errors.New("plan is not approvable or digest changed")
        }
        record.Phase = "approved"
        record.ApprovedBy = verifiedApprover
        return nil
    })
}
```

Append that function to `scale_store.go`; its `errors` import is already present. The name `verifiedApprover` is a contract with the caller, not proof created by this function. Only an authenticated approval endpoint should call it. Do not register `ApproveScale` as an MCP tool. In a real system, the endpoint should record a separate audit event with the authenticated subject and the plan digest.

## Apply the exact plan, then verify

The executor does not accept a new target count. It loads the approved record, fetches the Deployment, and compares UID, resource version, and current replicas with the plan. It writes the operation ID as an annotation in the same Kubernetes update as the new replica count. If the update response is lost, the next read can tell whether that exact operation marker is present.

Put this in `scale_execute.go`:

```go
package investigator

import (
	"context"
	"errors"
	"fmt"

	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/client-go/kubernetes"
)

func ApplyApprovedScale(
	ctx context.Context,
	client kubernetes.Interface,
	store *ScaleFileStore,
	allowedNamespace string,
	planID string,
) error {
	if client == nil || store == nil || allowedNamespace == "" {
		return errors.New("scale executor is not configured")
	}
	record, err := store.Load(planID)
	if err != nil {
		return err
	}
	if record.Phase == "applied" {
		return nil
	}
	if record.Phase != "approved" || record.ApprovedBy == "" {
		return errors.New("scale plan has no human approval")
	}
	plan := record.Plan
	if plan.Namespace != allowedNamespace || plan.To < 1 || plan.To > 5 ||
		plan.To != plan.From+1 && plan.To != plan.From-1 {
		return errors.New("stored plan is outside scale policy")
	}
	deployments := client.AppsV1().Deployments(plan.Namespace)
	current, err := deployments.Get(ctx, plan.Deployment, metav1.GetOptions{})
	if err != nil {
		return fmt.Errorf("read before apply: %w", err)
	}
	if current == nil || string(current.UID) != plan.UID ||
		current.Spec.Replicas == nil {
		return errors.New("deployment identity or replica state changed")
	}
	if current.Annotations[scaleOperationAnnotation] == plan.ID {
		if *current.Spec.Replicas != plan.To {
			return errors.New("operation marker exists but replicas changed")
		}
		return markScaleApplied(store, planID)
	}
	if current.ResourceVersion != plan.ResourceVersion ||
		*current.Spec.Replicas != plan.From {
		return errors.New("deployment changed after approval; make a new plan")
	}
	candidate := current.DeepCopy()
	candidate.Spec.Replicas = &plan.To
	if candidate.Annotations == nil {
		candidate.Annotations = make(map[string]string)
	}
	candidate.Annotations[scaleOperationAnnotation] = plan.ID
	_, updateErr := deployments.Update(ctx, candidate, metav1.UpdateOptions{})
	if updateErr != nil {
		// The server might have committed before the response was lost.
		observed, getErr := deployments.Get(ctx, plan.Deployment,
			metav1.GetOptions{})
		if getErr != nil || observed == nil ||
			string(observed.UID) != plan.UID ||
			observed.Spec.Replicas == nil ||
			observed.Annotations[scaleOperationAnnotation] != plan.ID ||
			*observed.Spec.Replicas != plan.To {
			return fmt.Errorf("update not confirmed: %w", updateErr)
		}
	}
	return markScaleApplied(store, planID)
}

func markScaleApplied(store *ScaleFileStore, planID string) error {
	return store.Change(planID, func(record *ScaleRecord) error {
		if record.Phase != "approved" && record.Phase != "applied" {
			return errors.New("scale record changed during apply")
		}
		record.Phase = "applied"
		return nil
	})
}
```

The executor repeats the namespace and replica limits from the planner. The resource-version comparison is a local precondition check; Kubernetes also uses the version on the update to detect a race after our `Get` ([Kubernetes resource versions](https://kubernetes.io/docs/reference/using-api/api-concepts/#resource-versions)). If it conflicts, this code does not fetch a fresh version and push the old plan through. It asks for a new plan and approval.

Run the write executor under a separate ServiceAccount with `get` and `update` on `deployments.apps` in `checkout`. Do not add `update` to Chapter 10's read-only MCP server identity. The approval endpoint, executor, and model loop can be separate processes; sharing their credentials would erase the boundary we just built.

> [!CAUTION]
> The operation annotation lets us recognize our own write after a lost response. It does not make all Kubernetes writes idempotent. If another actor later changes replicas but leaves the annotation, we report a conflict instead of claiming success. This example also assumes one local executor owns the file store; two concurrent executors need a transactional claim or lease.

## Replay the awkward cases

The tests use the fake client to prove that no approval means no write, an old resource version is rejected, and a lost response after a committed update can be reconciled. Put this in `scale_execute_test.go`:

```go
package investigator

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"testing"

	appsv1 "k8s.io/api/apps/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	"k8s.io/client-go/kubernetes/fake"
	ktesting "k8s.io/client-go/testing"
)

func scaleFixture(t *testing.T) (*ScaleFileStore, ScalePlan) {
	t.Helper()
	store, err := NewScaleFileStore(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	plan := ScalePlan{
		ID:        "0123456789abcdef0123456789abcdef",
		Namespace: "checkout", Deployment: "api",
		UID: "deployment-uid", ResourceVersion: "7", From: 2, To: 3,
	}
	encoded, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(encoded)
	plan.Digest = hex.EncodeToString(sum[:])
	if err := store.Create(plan); err != nil {
		t.Fatal(err)
	}
	return store, plan
}

func deploymentFixture(version string) *appsv1.Deployment {
	replicas := int32(2)
	return &appsv1.Deployment{
		ObjectMeta: metav1.ObjectMeta{
			Namespace: "checkout", Name: "api",
			UID: types.UID("deployment-uid"), ResourceVersion: version,
		},
		Spec: appsv1.DeploymentSpec{Replicas: &replicas},
	}
}

func TestScaleNeedsMatchingApproval(t *testing.T) {
	store, plan := scaleFixture(t)
	client := fake.NewSimpleClientset(deploymentFixture("7"))
	if err := ApplyApprovedScale(context.Background(), client, store, "checkout",
		plan.ID); err == nil {
		t.Fatal("unapproved plan ran")
	}
	if len(client.Actions()) != 0 {
		t.Fatal("unapproved plan reached Kubernetes")
	}
	if err := ApproveScale(store, plan.ID, "wrong digest", "reviewer"); err == nil {
		t.Fatal("wrong digest was approved")
	}
	if err := ApproveScale(store, plan.ID, plan.Digest, "reviewer"); err != nil {
		t.Fatal(err)
	}
	reopened, err := NewScaleFileStore(store.dir)
	if err != nil {
		t.Fatal(err)
	}
	record, err := reopened.Load(plan.ID)
	if err != nil || record.Phase != "approved" {
		t.Fatalf("approval did not survive reopen: %+v, %v", record, err)
	}
}

func TestScaleRejectsChangedDeployment(t *testing.T) {
	store, plan := scaleFixture(t)
	if err := ApproveScale(store, plan.ID, plan.Digest, "reviewer"); err != nil {
		t.Fatal(err)
	}
	client := fake.NewSimpleClientset(deploymentFixture("8"))
	if err := ApplyApprovedScale(context.Background(), client, store, "checkout",
		plan.ID); err == nil {
		t.Fatal("stale plan was applied")
	}
	for _, action := range client.Actions() {
		if action.GetVerb() == "update" {
			t.Fatal("stale plan reached the write API")
		}
	}
}

func TestScaleRecognizesCommitAfterLostReply(t *testing.T) {
	store, plan := scaleFixture(t)
	if err := ApproveScale(store, plan.ID, plan.Digest, "reviewer"); err != nil {
		t.Fatal(err)
	}
	client := fake.NewSimpleClientset(deploymentFixture("7"))
	updates := 0
	client.PrependReactor("update", "deployments",
		func(action ktesting.Action) (bool, runtime.Object, error) {
			updates++
			changed := action.(ktesting.UpdateAction).GetObject().(*appsv1.Deployment)
			resource := appsv1.SchemeGroupVersion.WithResource("deployments")
			if err := client.Tracker().Update(resource, changed,
				"checkout"); err != nil {
				return true, nil, err
			}
			return true, nil, errors.New("response lost")
		})
	if err := ApplyApprovedScale(context.Background(), client, store, "checkout",
		plan.ID); err != nil {
		t.Fatal(err)
	}
	if err := ApplyApprovedScale(context.Background(), client, store, "checkout",
		plan.ID); err != nil || updates != 1 {
		t.Fatalf("retry repeated write: err=%v updates=%d", err, updates)
	}
	record, err := store.Load(plan.ID)
	if err != nil || record.Phase != "applied" {
		t.Fatalf("result was not stored: %+v, %v", record, err)
	}
}
```

An `applied` record means this plan was executed before. It does not claim the Deployment still has that replica count; another controller or human may have changed it since. Use a fresh read for current state.

These are application tests, not a claim that the fake client reproduces API-server concurrency perfectly. Test a real conflict and admission failure in a disposable cluster before exposing the write path. The change is now programmatic and reviewable: the model proposes, Go plans, an authenticated human approval path supplies the decision, and the executor applies or refuses the exact plan. This chapter defines that approval boundary; it does not implement the human-facing authentication service.
