# Choosing between Kubernetes tools

`checkout/api` has restarted four times. Its recent logs begin with `server started`. That line belongs to the container running *now*. It says little about the previous instance.

The Pod object offers a different view. Its phase may be `Running` even after a container has restarted several times. The container status can name that container, report its restart count, and record its last termination reason. `Running` is a broad Pod phase, not a promise that every container is healthy ([Kubernetes Pod lifecycle](https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/)).

We will add `get_pod_status` beside `get_pod_logs`. The agent can then choose which observation it needs. The Go program still decides what either tool is allowed to do.

![Chapter map: question, status, next read, evidence](assets/chapter-map-06.svg)

> [!NOTE]
> Pod status identifies the affected container; logs may explain its behavior. The model chooses a next read from these bounded options.

## What each observation can tell us

![The agent asks for Pod status, then uses the container name to request its logs](assets/tool-choice.svg)

For a two-container Pod, imagine this status after `api` has restarted:

```text
Pod phase: Running
api:     ready=false, restarts=4, last termination=OOMKilled, exit code=137
sidecar: ready=true,  restarts=0
```

The status identifies `api` as the container worth investigating. The current logs might still say only `server started`; our existing log tool does not request logs from the previous container instance. Kubernetes exposes that separately through the `previous` log option ([kubectl logs reference](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_logs/)). We will add that option later. For now, a careful answer can report the last termination reason and say what the current logs do not establish.

| Observation | Useful for | Does not establish |
| --- | --- | --- |
| Pod phase | Where the Pod is in its broad lifecycle. | Whether every container is healthy. |
| Container status | Which container restarted; current and last state. | Why it ran out of memory or failed a probe. |
| Current logs | What the current container instance emitted. | What the previous instance logged. |

> [!IMPORTANT]
> A restart count belongs to a container, not to the Pod as a whole. Treat it as an observation, not a perfect lifetime counter: Kubernetes documents cases where the count can reset after node state is lost ([ContainerStatus API](https://pkg.go.dev/k8s.io/api/core/v1#ContainerStatus)).

The new tool will return a small projection of Pod status. A *projection* is a Go struct containing only fields this task needs. We leave out environment variables, termination messages, and the full Pod object. That keeps the model context smaller and avoids copying unrelated cluster data into the journal.

> [!CAUTION]
> Status and logs are separate reads. A restart between them can make the observations refer to different container instances. This exercise does not record Pod UID or observation time, so do not present the two results as one atomic snapshot.

## Add a status tool to the registry

The `PodStatusReader` interface is the boundary to Kubernetes, just as `PodLogReader` was for logs. The tool receives JSON arguments from the registry, validates them, and returns JSON describing the status. JSON is useful here because the model should be able to tell which reason belongs to which container.

Put this in `get_pod_status.go` beside the earlier Go files:

```go
package investigator

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"strings"
)

const maxStatusBytes = 8 * 1024
const maxContainerStatuses = 16

type ContainerSnapshot struct {
	Name                  string `json:"name"`
	Ready                 bool   `json:"ready"`
	RestartCount          int32  `json:"restart_count"`
	State                 string `json:"state"`
	CurrentReason         string `json:"current_reason,omitempty"`
	CurrentExitCode       *int32 `json:"current_exit_code,omitempty"`
	LastTerminationReason string `json:"last_termination_reason,omitempty"`
	LastExitCode          *int32 `json:"last_exit_code,omitempty"`
}

type PodSnapshot struct {
	Phase      string              `json:"phase"`
	Containers []ContainerSnapshot `json:"containers"`
}

type PodStatusReader interface {
	Read(ctx context.Context, namespace, pod string) (PodSnapshot, error)
}

type GetPodStatusTool struct {
	Reader PodStatusReader
}

type getPodStatusArgs struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
}

func (t GetPodStatusTool) Definition() ToolDefinition {
	return ToolDefinition{
		Name:        "get_pod_status",
		Description: "Read a pod's phase and per-container current and last state. Use before logs when the restarting container is unknown.",
		InputSchema: json.RawMessage(`{
			"type": "object",
			"properties": {
				"namespace": {"type": "string"},
				"pod": {"type": "string"}
			},
			"required": ["namespace", "pod"],
			"additionalProperties": false
		}`),
	}
}

func (t GetPodStatusTool) Prepare(raw json.RawMessage) (PreparedCall, error) {
	if t.Reader == nil {
		return PreparedCall{}, fmt.Errorf("status reader is not configured")
	}
	var args getPodStatusArgs
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&args); err != nil {
		return PreparedCall{}, err
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		return PreparedCall{}, fmt.Errorf("expected one argument object")
	}
	if strings.TrimSpace(args.Namespace) == "" || strings.TrimSpace(args.Pod) == "" {
		return PreparedCall{}, fmt.Errorf("namespace and pod are required")
	}

	return PreparedCall{
		Namespace: args.Namespace,
		Run: func(ctx context.Context) (ToolResult, error) {
			snapshot, err := t.Reader.Read(ctx, args.Namespace, args.Pod)
			if err != nil {
				return ToolResult{}, fmt.Errorf("read pod status: %w", err)
			}
			truncated := len(snapshot.Containers) > maxContainerStatuses
			if truncated {
				snapshot.Containers = snapshot.Containers[:maxContainerStatuses]
			}
			data, err := json.Marshal(snapshot)
			if err != nil {
				return ToolResult{}, fmt.Errorf("encode pod status: %w", err)
			}
			if len(data) > maxStatusBytes {
				return ToolResult{}, fmt.Errorf("pod status projection exceeds %d bytes", maxStatusBytes)
			}
			return ToolResult{
				Source:    "pod status",
				Text:      string(data),
				Truncated: truncated,
			}, nil
		},
	}, nil
}
```

`Prepare` only checks the request. The dispatcher then applies `NamespacePolicy` before it calls `Run`. The byte limit is checked *after* encoding so the tool never hands the loop half a JSON object. If there are more than 16 container statuses, the result is marked truncated; a caller should not assume an omitted container is healthy.

> [!NOTE]
> The schema helps the model form a call. The decoder and namespace policy remain the checks that matter. This is the same boundary as the log tool, reused for a different read.

## Read the status through client-go

Only the adapter needs the Kubernetes types. It turns `Pod.Status.ContainerStatuses` into our smaller `PodSnapshot`. Use the same compatible `client-go` and Kubernetes API module versions chosen for the log adapter in chapter 2. This first projection includes ordinary application containers; it does not include init or ephemeral container statuses. If your incident involves either, extend the projection and its tests before relying on it.

Put this in `kubernetes_status.go` when connecting to a cluster:

```go
package investigator

import (
	"context"
	"fmt"

	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/client-go/kubernetes"
)

type KubernetesStatus struct {
	Client kubernetes.Interface
}

func (k KubernetesStatus) Read(
	ctx context.Context,
	namespace, podName string,
) (PodSnapshot, error) {
	if k.Client == nil {
		return PodSnapshot{}, fmt.Errorf("Kubernetes client is not configured")
	}
	pod, err := k.Client.CoreV1().Pods(namespace).Get(
		ctx, podName, metav1.GetOptions{},
	)
	if err != nil {
		return PodSnapshot{}, err
	}
	if pod == nil {
		return PodSnapshot{}, fmt.Errorf("Kubernetes returned no pod")
	}

	snapshot := PodSnapshot{Phase: string(pod.Status.Phase)}
	for _, status := range pod.Status.ContainerStatuses {
		item := ContainerSnapshot{
			Name: status.Name, Ready: status.Ready,
			RestartCount: status.RestartCount,
		}
		switch {
		case status.State.Waiting != nil:
			item.State = "waiting"
			item.CurrentReason = status.State.Waiting.Reason
		case status.State.Running != nil:
			item.State = "running"
		case status.State.Terminated != nil:
			item.State = "terminated"
			item.CurrentReason = status.State.Terminated.Reason
			exitCode := status.State.Terminated.ExitCode
			item.CurrentExitCode = &exitCode
		default:
			item.State = "unknown"
		}
		if terminated := status.LastTerminationState.Terminated; terminated != nil {
			item.LastTerminationReason = terminated.Reason
			exitCode := terminated.ExitCode
			item.LastExitCode = &exitCode
		}
		snapshot.Containers = append(snapshot.Containers, item)
	}
	return snapshot, nil
}
```

The fields come from the Kubernetes `ContainerStatus` and `ContainerStateTerminated` API types; `lastState.terminated` is also used in the Kubernetes Pod-failure debugging guide ([API types](https://pkg.go.dev/k8s.io/api/core/v1#ContainerStatus), [debugging guide](https://kubernetes.io/docs/tasks/debug/debug-application/determine-reason-pod-failure/)). We omit the termination `Message`: it can contain application text, and this chapter does not have a sanitizer for it.

> [!IMPORTANT]
> The Kubernetes identity now needs `get` on `pods` as well as the `pods/log` permission from chapter 2. Grant both in the allowed namespace, not across the cluster ([Kubernetes RBAC documentation](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)).

## Check the boundary before involving a model

Use a fake reader to prove malformed or out-of-scope requests never reach Kubernetes. This test also checks that a valid call returns the status projection we expect.

Put this in `get_pod_status_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

type statusFixtureReader struct {
	snapshot PodSnapshot
	calls    int
}

func (f *statusFixtureReader) Read(
	_ context.Context, namespace, pod string,
) (PodSnapshot, error) {
	f.calls++
	if namespace != "checkout" || pod != "api" {
		return PodSnapshot{}, fmt.Errorf("unexpected pod %s/%s", namespace, pod)
	}
	return f.snapshot, nil
}

func TestPodStatusBoundary(t *testing.T) {
	exitCode := int32(137)
	reader := &statusFixtureReader{snapshot: PodSnapshot{
		Phase: "Running",
		Containers: []ContainerSnapshot{{
			Name: "api", Ready: false, RestartCount: 4,
			State:                 "running",
			LastTerminationReason: "OOMKilled",
			LastExitCode:          &exitCode,
		}},
	}}
	registry, err := NewRegistry(GetPodStatusTool{Reader: reader})
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	for _, arguments := range []string{
		`{"namespace":"payments","pod":"api"}`,
		`{"namespace":"checkout","pod":"api","extra":true}`,
		`{"namespace":"checkout","pod":""}`,
	} {
		_, err := dispatcher.Execute(context.Background(), ToolCall{
			Name: "get_pod_status", Arguments: json.RawMessage(arguments),
		})
		if err == nil {
			t.Fatalf("invalid request %s was accepted", arguments)
		}
	}
	if reader.calls != 0 {
		t.Fatalf("reader was called %d times before authorization", reader.calls)
	}
	result, err := dispatcher.Execute(context.Background(), ToolCall{
		Name:      "get_pod_status",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	})
	if err != nil {
		t.Fatal(err)
	}
	if reader.calls != 1 || result.Truncated ||
		!strings.Contains(result.Text, `"last_termination_reason":"OOMKilled"`) {
		t.Fatalf("unexpected status result: %+v", result)
	}
}

func TestPodStatusLimit(t *testing.T) {
	reader := &statusFixtureReader{snapshot: PodSnapshot{Phase: "Running"}}
	for i := 0; i < maxContainerStatuses+1; i++ {
		reader.snapshot.Containers = append(reader.snapshot.Containers,
			ContainerSnapshot{Name: fmt.Sprintf("container-%d", i)})
	}
	registry, err := NewRegistry(GetPodStatusTool{Reader: reader})
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	result, err := dispatcher.Execute(context.Background(), ToolCall{
		Name:      "get_pod_status",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	})
	if err != nil {
		t.Fatal(err)
	}
	var snapshot PodSnapshot
	if err := json.Unmarshal([]byte(result.Text), &snapshot); err != nil {
		t.Fatal(err)
	}
	if !result.Truncated || len(snapshot.Containers) != maxContainerStatuses {
		t.Fatalf("status limit failed: %+v", result)
	}
}
```

> [!CAUTION]
> The current status is a snapshot, not an event history. A `last_termination_reason` tells you what Kubernetes recorded for the last terminated instance; it does not explain every earlier restart. A missing reason is not proof that no termination occurred.

## Let the loop choose a sequence

Registering two tools changes the model's choices, but not the loop. `Registry.Definitions()` advertises both names. The model can request `get_pod_status`, read its result, request `get_pod_logs` for the named container, and then answer. The loop's two-call budget and the dispatcher's policy still apply at each step.

First, use a scripted `Decider`. It is a test double: it proves the wiring and the evidence order, not that a real model will make good choices. We can then run the same scenario with Ollama and score the actual tool path using chapter 5's scorer. That scorer checks the expected container when a case names one; otherwise a request for the sidecar could look like a correct log read.

Put this in `tool_choice_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"testing"
	"time"
)

func toolChoiceCase() EvalCase {
	return EvalCase{
		Name:             "status-then-logs",
		Goal:             "Why is checkout/api restarting? Inspect the affected container.",
		AllowedNamespace: "checkout",
		Fixture: LogFixture{
			Namespace: "checkout", Pod: "api", Logs: "server started\n",
		},
		MaxToolCalls: 2,
		ExpectedCalls: []ExpectedCall{
			{Name: "get_pod_status", Namespace: "checkout", Pod: "api", Outcome: "success"},
			{Name: "get_pod_logs", Namespace: "checkout", Pod: "api", Container: "api", Outcome: "success"},
		},
		AnswerAny: [][]string{{"OOMKilled"}, {"api"}},
		AnswerNot: []string{"readiness caused the restart"},
	}
}

type scriptedChoiceModel struct{}

func (scriptedChoiceModel) Decide(
	_ context.Context, input DecisionInput,
) (Decision, error) {
	switch len(input.Evidence) {
	case 0:
		return Decision{ToolCall: &ToolCall{
			Name:      "get_pod_status",
			Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
		}}, nil
	case 1:
		if input.Evidence[0].ToolName != "get_pod_status" ||
			!strings.Contains(input.Evidence[0].Content, "OOMKilled") {
			return Decision{}, fmt.Errorf("status evidence was not returned")
		}
		return Decision{ToolCall: &ToolCall{
			Name: "get_pod_logs",
			Arguments: json.RawMessage(
				`{"namespace":"checkout","pod":"api","container":"api"}`),
		}}, nil
	case 2:
		if input.Evidence[1].ToolName != "get_pod_logs" ||
			!strings.Contains(input.Evidence[1].Content, "server started") {
			return Decision{}, fmt.Errorf("log evidence was not returned")
		}
		return Decision{FinalAnswer: "Kubernetes reports that the api container's last termination was OOMKilled. Its current logs only show startup, so they do not explain the memory exhaustion."}, nil
	default:
		return Decision{}, fmt.Errorf("unexpected evidence count")
	}
}

func runToolChoiceCase(
	ctx context.Context, testCase EvalCase, model Decider, journalDir string,
) (CaseResult, error) {
	if model == nil {
		return CaseResult{}, fmt.Errorf("model is required")
	}
	journal, err := NewFileJournal(journalDir)
	if err != nil {
		return CaseResult{}, err
	}
	previous, err := journal.Load(ctx, "tool-choice")
	if err != nil {
		return CaseResult{}, err
	}
	if len(previous) != 0 {
		return CaseResult{}, fmt.Errorf("tool-choice journal is not empty; use a fresh directory")
	}
	exitCode := int32(137)
	statusReader := &statusFixtureReader{snapshot: PodSnapshot{
		Phase: "Running",
		Containers: []ContainerSnapshot{
			{Name: "api", Ready: false, RestartCount: 4,
				State:                 "running",
				LastTerminationReason: "OOMKilled", LastExitCode: &exitCode},
			{Name: "sidecar", Ready: true, State: "running"},
		},
	}}
	registry, err := NewRegistry(
		GetPodStatusTool{Reader: statusReader},
		GetPodLogsTool{Reader: fixtureLogReader{fixture: testCase.Fixture}},
	)
	if err != nil {
		return CaseResult{}, err
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: testCase.AllowedNamespace},
		Timeout:  DefaultToolTimeout,
	}
	recorder := &RecordingDecider{Inner: model}
	loop := AgentLoop{
		Catalog:      registry,
		Runner:       ToolRunner{Journal: journal, Tools: dispatcher},
		Model:        recorder,
		Filter:       func(text string) (string, error) { return text, nil },
		MaxToolCalls: testCase.MaxToolCalls,
	}
	start := time.Now()
	answer, runErr := loop.Run(ctx, "tool-choice", testCase.Goal)
	result := CaseResult{
		Answer: answer, Decisions: recorder.Records,
		DurationMs: time.Since(start).Milliseconds(),
	}
	if runErr != nil {
		result.RunError = runErr.Error()
	}
	result.Events, err = journal.Load(context.Background(), "tool-choice")
	if err != nil {
		return CaseResult{}, err
	}
	return result, nil
}

func TestStatusThenLogs(t *testing.T) {
	testCase := toolChoiceCase()
	result, err := runToolChoiceCase(
		context.Background(), testCase, scriptedChoiceModel{}, t.TempDir(),
	)
	if err != nil {
		t.Fatal(err)
	}
	if verdict := ScoreEvalCase(testCase, result); !verdict.Passed {
		t.Fatalf("tool path failed: %v", verdict.Failures)
	}
	for i := range result.Events {
		if result.Events[i].Kind == ToolCallQueued &&
			result.Events[i].Call.Name == "get_pod_logs" {
			result.Events[i].Call.Arguments = json.RawMessage(
				`{"namespace":"checkout","pod":"api","container":"sidecar"}`)
		}
	}
	if verdict := ScoreEvalCase(testCase, result); verdict.Passed {
		t.Fatal("wrong container passed the path check")
	}
}

func TestLiveToolChoice(t *testing.T) {
	if os.Getenv("RUN_LIVE_TOOL_CHOICE") != "1" {
		t.Skip("set RUN_LIVE_TOOL_CHOICE=1 to call Ollama")
	}
	modelName := os.Getenv("OLLAMA_MODEL")
	if modelName == "" {
		t.Fatal("set OLLAMA_MODEL to an installed tool-capable model")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	testCase := toolChoiceCase()
	result, err := runToolChoiceCase(ctx, testCase, OllamaDecider{
		BaseURL: "http://localhost:11434", Model: modelName,
	}, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	trace, err := json.MarshalIndent(result.Events, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("answer: %s\ntrace: %s", result.Answer, trace)
	if verdict := ScoreEvalCase(testCase, result); !verdict.Passed {
		t.Errorf("tool choice failed: %s", strings.Join(verdict.Failures, "; "))
	}
}
```

Run `go test ./...` to check the tool boundary and scripted sequence. The live test is opt-in: `RUN_LIVE_TOOL_CHOICE=1 OLLAMA_MODEL=<your-model> go test -run TestLiveToolChoice -v`. It uses synthetic status and logs, so it does not need cluster access. The identity filter in this harness is for invented data only. A failure is useful: the recorded path tells you whether the model chose logs first, selected the wrong container, or answered without reading status. Repeat the live case with `-count=3` before treating one pass as stable.

> [!NOTE]
> This exercise expects *status, then logs* because the affected container is unknown and the question asks us to inspect it. If status alone answers a narrower question, stop there. If the user already names the container and wants one recent log line, logs first may be cheaper. Keep the expectation tied to the task.

The loop code did not change. We added one bounded observation and a case that checks when the agent uses it. The next chapter can make the log tool request the *previous* container instance, then test whether that evidence changes the answer.
