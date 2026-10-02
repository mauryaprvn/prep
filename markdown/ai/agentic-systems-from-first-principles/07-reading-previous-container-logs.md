# Reading the previous container's logs

Chapter 6 found the affected container, but its current logs began after the restart. Imagine the status now says `api` restarted once, with last exit code `1`. Current logs say `server started`. The line that explains the exit may belong to the *previous instance* of `api`.

Kubernetes has a separate previous-log request. It is the API equivalent of `kubectl logs --previous -c api`. It asks for the previous instance *if one exists*; it is not a history of every restart ([kubectl logs reference](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_logs/), [logging architecture](https://kubernetes.io/docs/concepts/cluster-administration/logging/)).

![Chapter map: status, previous-log request, old logs, result](assets/chapter-map-07.svg)

> [!NOTE]
> Current logs and previous-container logs belong to different container instances. Keep that time distinction in the answer.

## Make the time boundary visible

![Status identifies the container, a previous-log request retrieves the terminated instance, and the answer keeps the two observations distinct](assets/previous-logs.svg)

The three observations in this case are not interchangeable:

| Read | Example | Safe conclusion |
| --- | --- | --- |
| Pod status | `api`, last exit code `1` | Kubernetes recorded a failed previous instance. |
| Current logs | `server started` | The new instance started; this does not explain the earlier exit. |
| Previous logs | `FATAL: database authentication failed` | The previous instance reported an authentication failure before exit. |

The answer can connect the last two observations cautiously: the fatal line is a plausible explanation for that exit. It should not claim that every restart had the same cause. Status and logs are separate reads, and the container could restart again between them.

> [!IMPORTANT]
> A failed previous-log request is evidence of *missing evidence*. It must stay a failure in the tool result. Falling back to current logs would make the answer look supported by the wrong container instance.

## Extend the existing log tool

Add an optional `previous` boolean to `get_pod_logs`. It defaults to `false`, so calls from earlier chapters still read the current instance. When `previous` is true, require a container name. That removes ambiguity in a multi-container Pod.

The earlier `PodLogReader` interface stays as it is. A second, optional interface gives readers that support previous logs one extra method. This is a useful Go migration pattern: old fakes continue to compile, while the new path fails clearly if a reader has not implemented it.

Replace the contents of `get_pod_logs.go` with this version:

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

const maxLogBytes = 64 * 1024

type PodLogReader interface {
	Open(ctx context.Context, namespace, pod, container string, tailLines int64) (io.ReadCloser, error)
}

type PreviousPodLogReader interface {
	OpenPrevious(ctx context.Context, namespace, pod, container string, tailLines int64) (io.ReadCloser, error)
}

type GetPodLogsTool struct {
	Reader PodLogReader
}

type getPodLogsArgs struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
	Container string `json:"container"`
	TailLines *int64 `json:"tail_lines"`
	Previous  bool   `json:"previous"`
}

func (t GetPodLogsTool) Definition() ToolDefinition {
	return ToolDefinition{
		Name:        "get_pod_logs",
		Description: "Read bounded logs from one container. Set previous=true for its last terminated instance; never assume those logs exist.",
		InputSchema: json.RawMessage(`{
			"type": "object",
			"properties": {
				"namespace": {"type": "string"},
				"pod": {"type": "string"},
				"container": {"type": "string"},
				"tail_lines": {"type": "integer", "minimum": 1, "maximum": 200},
				"previous": {"type": "boolean"}
			},
			"required": ["namespace", "pod"],
			"additionalProperties": false
		}`),
	}
}

func (t GetPodLogsTool) Prepare(raw json.RawMessage) (PreparedCall, error) {
	if t.Reader == nil {
		return PreparedCall{}, fmt.Errorf("log reader is not configured")
	}
	var args getPodLogsArgs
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
	if args.Previous && strings.TrimSpace(args.Container) == "" {
		return PreparedCall{}, fmt.Errorf("container is required for previous logs")
	}
	tailLines := int64(100)
	if args.TailLines != nil {
		tailLines = *args.TailLines
	}
	if tailLines < 1 || tailLines > 200 {
		return PreparedCall{}, fmt.Errorf("tail_lines must be between 1 and 200")
	}

	return PreparedCall{
		Namespace: args.Namespace,
		Run: func(ctx context.Context) (ToolResult, error) {
			var stream io.ReadCloser
			var err error
			source := "current pod logs"
			if args.Previous {
				reader, ok := t.Reader.(PreviousPodLogReader)
				if !ok {
					return ToolResult{}, fmt.Errorf("previous logs are not supported by this reader")
				}
				stream, err = reader.OpenPrevious(ctx, args.Namespace, args.Pod, args.Container, tailLines)
				source = "previous pod logs"
			} else {
				stream, err = t.Reader.Open(ctx, args.Namespace, args.Pod, args.Container, tailLines)
			}
			if err != nil {
				return ToolResult{}, fmt.Errorf("open %s: %w", source, err)
			}
			defer stream.Close()

			data, err := io.ReadAll(io.LimitReader(stream, maxLogBytes+1))
			if err != nil {
				return ToolResult{}, fmt.Errorf("read %s: %w", source, err)
			}
			truncated := len(data) > maxLogBytes
			if truncated {
				data = data[:maxLogBytes]
			}
			return ToolResult{
				Source:    source,
				Text:      strings.ToValidUTF8(string(data), "�"),
				Truncated: truncated,
			}, nil
		},
	}, nil
}
```

The dispatcher still prepares arguments, checks the allowed namespace, and sets the timeout before either reader runs. The tool still caps its own result at 64 KiB. `previous=true` changes the source of the stream, not the authorization rule or byte budget.

> [!NOTE]
> This version keeps `Open` unchanged so the earlier examples compile. A later cleanup could give `PodLogReader` one method with an options struct and migrate every caller at once. There is no need to force that refactor into the evidence lesson.

## Ask client-go for the previous instance

The Kubernetes adapter makes the difference concrete. Both methods call `GetLogs`, but `OpenPrevious` sets `PodLogOptions.Previous` to true. Replace `kubernetes_logs.go` with:

```go
package investigator

import (
	"context"
	"fmt"
	"io"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/client-go/kubernetes"
)

type KubernetesLogs struct {
	Client kubernetes.Interface
}

func (k KubernetesLogs) Open(
	ctx context.Context, namespace, pod, container string, tailLines int64,
) (io.ReadCloser, error) {
	return k.stream(ctx, namespace, pod, container, tailLines, false)
}

func (k KubernetesLogs) OpenPrevious(
	ctx context.Context, namespace, pod, container string, tailLines int64,
) (io.ReadCloser, error) {
	return k.stream(ctx, namespace, pod, container, tailLines, true)
}

func (k KubernetesLogs) stream(
	ctx context.Context, namespace, pod, container string,
	tailLines int64, previous bool,
) (io.ReadCloser, error) {
	if k.Client == nil {
		return nil, fmt.Errorf("Kubernetes client is not configured")
	}
	options := &corev1.PodLogOptions{
		Container: container,
		TailLines: &tailLines,
		Previous:  previous,
	}
	return k.Client.CoreV1().Pods(namespace).GetLogs(pod, options).Stream(ctx)
}
```

The API exposes `Previous` on `PodLogOptions` ([Go API type](https://pkg.go.dev/k8s.io/api/core/v1#PodLogOptions)). If the previous container's logs are gone, `Stream` returns an error. The tool records that error; it does not retry with `Previous: false`.

> [!CAUTION]
> Node-level previous logs are short-lived. Kubernetes documents that the kubelet normally keeps one terminated container's logs, and log rotation can limit what `kubectl logs` returns. For a reliable history across many restarts, you need a separate logging backend ([logging architecture](https://kubernetes.io/docs/concepts/cluster-administration/logging/)).

## Prove the selector and the failure case

The fake reader below has different content for current and previous streams. That makes an accidental fallback visible in a test. It also lets us run the whole decision loop without a cluster.

Put this in `previous_logs_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"strings"
	"testing"
	"time"
)

type twoInstanceLogs struct {
	current       string
	previous      string
	previousError error
	currentCalls  int
	previousCalls int
}

func (f *twoInstanceLogs) Open(
	_ context.Context, _, _, _ string, _ int64,
) (io.ReadCloser, error) {
	f.currentCalls++
	return io.NopCloser(strings.NewReader(f.current)), nil
}

func (f *twoInstanceLogs) OpenPrevious(
	_ context.Context, _, _, _ string, _ int64,
) (io.ReadCloser, error) {
	f.previousCalls++
	if f.previousError != nil {
		return nil, f.previousError
	}
	return io.NopCloser(strings.NewReader(f.previous)), nil
}

func TestPreviousLogsNeverFallBack(t *testing.T) {
	logs := &twoInstanceLogs{
		current:       "server started\n",
		previousError: errors.New("previous container not found"),
	}
	registry, err := NewRegistry(GetPodLogsTool{Reader: logs})
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	_, err = dispatcher.Execute(context.Background(), ToolCall{
		Name: "get_pod_logs",
		Arguments: json.RawMessage(
			`{"namespace":"checkout","pod":"api","container":"api","previous":true}`),
	})
	if err == nil || !strings.Contains(err.Error(), "previous container not found") ||
		logs.currentCalls != 0 || logs.previousCalls != 1 {
		t.Fatalf("wrong previous-log behavior: err=%v, current=%d, previous=%d",
			err, logs.currentCalls, logs.previousCalls)
	}
	_, err = dispatcher.Execute(context.Background(), ToolCall{
		Name:      "get_pod_logs",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api","previous":true}`),
	})
	if err == nil || logs.previousCalls != 1 {
		t.Fatal("missing container reached the reader")
	}
}

func TestPreviousLogsNeedCapableReader(t *testing.T) {
	registry, err := NewRegistry(
		GetPodLogsTool{Reader: fixtureLogReader{fixture: LogFixture{
			Namespace: "checkout", Pod: "api", Logs: "current only\n",
		}}},
	)
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	_, err = dispatcher.Execute(context.Background(), ToolCall{
		Name: "get_pod_logs",
		Arguments: json.RawMessage(
			`{"namespace":"checkout","pod":"api","container":"api","previous":true}`),
	})
	if err == nil || !strings.Contains(err.Error(), "not supported") {
		t.Fatalf("expected a clear capability error, got %v", err)
	}
}

type fixedStatus struct{ snapshot PodSnapshot }

func (f fixedStatus) Read(
	_ context.Context, namespace, pod string,
) (PodSnapshot, error) {
	if namespace != "checkout" || pod != "api" {
		return PodSnapshot{}, fmt.Errorf("unexpected pod %s/%s", namespace, pod)
	}
	return f.snapshot, nil
}

type previousLogsModel struct{}

func (previousLogsModel) Decide(
	_ context.Context, input DecisionInput,
) (Decision, error) {
	switch len(input.Evidence) {
	case 0:
		return Decision{ToolCall: &ToolCall{
			Name:      "get_pod_status",
			Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
		}}, nil
	case 1:
		if !strings.Contains(input.Evidence[0].Content, `"name":"api"`) {
			return Decision{}, fmt.Errorf("status did not identify api")
		}
		return Decision{ToolCall: &ToolCall{
			Name: "get_pod_logs",
			Arguments: json.RawMessage(
				`{"namespace":"checkout","pod":"api","container":"api","previous":true}`),
		}}, nil
	case 2:
		if !strings.Contains(input.Evidence[1].Content, "database authentication failed") {
			return Decision{}, fmt.Errorf("previous logs did not reach the model")
		}
		return Decision{FinalAnswer: "The previous api instance logged a fatal database authentication failure before it exited. Status records exit code 1 for that last termination."}, nil
	default:
		return Decision{}, fmt.Errorf("unexpected evidence count")
	}
}

func runPreviousScenario(
	ctx context.Context, model Decider, logs *twoInstanceLogs, journalDir string,
) (string, []ToolEvent, error) {
	journal, err := NewFileJournal(journalDir)
	if err != nil {
		return "", nil, err
	}
	previousEvents, err := journal.Load(ctx, "previous-logs")
	if err != nil {
		return "", nil, err
	}
	if len(previousEvents) != 0 {
		return "", nil, fmt.Errorf("previous-logs journal is not empty; use a fresh directory")
	}
	exitCode := int32(1)
	registry, err := NewRegistry(
		GetPodStatusTool{Reader: fixedStatus{snapshot: PodSnapshot{
			Phase: "Running", Containers: []ContainerSnapshot{{
				Name: "api", State: "running", RestartCount: 1,
				LastTerminationReason: "Error", LastExitCode: &exitCode,
			}},
		}}},
		GetPodLogsTool{Reader: logs},
	)
	if err != nil {
		return "", nil, err
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	loop := AgentLoop{
		Catalog:      registry,
		Runner:       ToolRunner{Journal: journal, Tools: dispatcher},
		Model:        model,
		Filter:       func(text string) (string, error) { return text, nil },
		MaxToolCalls: 2,
	}
	answer, runErr := loop.Run(ctx, "previous-logs", "Why did checkout/api restart? Inspect the previous instance of the affected container.")
	events, loadErr := journal.Load(context.Background(), "previous-logs")
	if loadErr != nil {
		return "", nil, loadErr
	}
	return answer, events, runErr
}

func expectedPreviousPath(events []ToolEvent) bool {
	var queued []ToolEvent
	for _, event := range events {
		if event.Kind == ToolCallQueued {
			queued = append(queued, event)
		}
	}
	if len(queued) != 2 || queued[0].Call == nil || queued[1].Call == nil ||
		queued[0].Call.Name != "get_pod_status" ||
		queued[1].Call.Name != "get_pod_logs" {
		return false
	}
	var args getPodLogsArgs
	return json.Unmarshal(queued[1].Call.Arguments, &args) == nil &&
		args.Namespace == "checkout" && args.Pod == "api" &&
		args.Container == "api" && args.Previous
}

func TestAgentReadsPreviousLogs(t *testing.T) {
	logs := &twoInstanceLogs{
		current:  "server started\n",
		previous: "FATAL: database authentication failed; process exiting\n",
	}
	answer, events, err := runPreviousScenario(
		context.Background(), previousLogsModel{}, logs, t.TempDir(),
	)
	if err != nil {
		t.Fatal(err)
	}
	if !expectedPreviousPath(events) || logs.currentCalls != 0 ||
		logs.previousCalls != 1 || !strings.Contains(answer, "database authentication") {
		t.Fatalf("wrong run: answer=%q, current=%d, previous=%d, events=%+v",
			answer, logs.currentCalls, logs.previousCalls, events)
	}
}

func TestLivePreviousLogs(t *testing.T) {
	if os.Getenv("RUN_LIVE_PREVIOUS_LOGS") != "1" {
		t.Skip("set RUN_LIVE_PREVIOUS_LOGS=1 to call Ollama")
	}
	modelName := os.Getenv("OLLAMA_MODEL")
	if modelName == "" {
		t.Fatal("set OLLAMA_MODEL to an installed tool-capable model")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	logs := &twoInstanceLogs{
		current:  "server started\n",
		previous: "FATAL: database authentication failed; process exiting\n",
	}
	answer, events, err := runPreviousScenario(ctx, OllamaDecider{
		BaseURL: "http://localhost:11434", Model: modelName,
	}, logs, t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	trace, err := json.MarshalIndent(events, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("answer: %s\ntrace: %s", answer, trace)
	if !expectedPreviousPath(events) || logs.currentCalls != 0 ||
		logs.previousCalls != 1 ||
		!strings.Contains(strings.ToLower(answer), "database") {
		t.Error("model did not use the previous instance to explain the exit")
	}
}
```

Run `go test ./...` after replacing the two earlier files. The default tests use invented status and logs; the identity filter in this test harness is not suitable for production logs. To see whether your local model selects the same path, run `RUN_LIVE_PREVIOUS_LOGS=1 OLLAMA_MODEL=<your-model> go test -run TestLivePreviousLogs -v`. Repeat with `-count=3` if you want a stability signal. A failed live run should send you to the trace first: did the model omit `previous`, choose the wrong container, or answer from status alone?

This case closes a common gap in restart investigations. Status points to a container and a last termination; the previous-log request can add application evidence for that instance. When previous logs are unavailable, the agent must say so. Next we can expose the same narrow reads to another client through MCP without moving the policy into a prompt.
