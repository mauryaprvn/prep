# Building a tool boundary

The previous chapter stopped at a proposed call:

```json
{
  "name": "get_pod_logs",
  "arguments": {
    "namespace": "checkout",
    "pod": "payments-api-7d9c8b6f8b-k4m2p"
  }
}
```

Nothing has touched Kubernetes yet. This is JSON produced by a model. Our Go program has to decide what the name means, reject malformed arguments, check the run's scope, and only then read logs.

That handoff is the *tool boundary*. It is where a model's suggestion becomes an operation our program is willing to perform.

![Chapter map: request, argument decoding, policy, result](assets/chapter-map-02.svg)

> [!NOTE]
> `ToolDefinition` advertises an operation; `ToolCall` requests it. `Prepare` and `Allow` must both finish before the Kubernetes read runs.

## Definition and implementation

![A proposed tool call crossing validation and policy before reaching Kubernetes](assets/tool-boundary.svg)

The model needs a description of `get_pod_logs`: its name, purpose, and argument shape. Go needs an implementation of that name. These are related, but they are not the same thing.

| Face | Used by | Job |
| --- | --- | --- |
| `ToolDefinition` | Model adapter | Tell the model what it may request. |
| `Tool` implementation | Dispatcher | Validate the request and carry out the operation. |

The *registry* holds that pairing. If the model asks for `delete_namespace` and the registry has no such name, the call stops there. A registry is an in-process Go map, not an MCP server. It does not authorize or execute calls.

`GetPodLogsTool` is the concrete Go type that validates log arguments and reads logs. A variable named `logsTool` will hold one instance of it. The registry gets that value and records the name returned by its `Definition` method.

The *dispatcher* receives the proposed call. It looks up the tool, prepares checked arguments, asks the policy whether the call is allowed, and then runs it. The policy belongs here because its answer can vary by run or caller while the set of registered tools stays the same.

> [!IMPORTANT]
> Build the registry when the process starts. Build a dispatcher for the scope of a run or service endpoint. Keep per-caller policy out of the shared registry.

For our first tool, the arguments are `namespace`, `pod`, an optional `container`, and an optional `tail_lines`. We will cap the last one. The tool returns a bounded piece of text, not an endless log stream.

> [!NOTE]
> A JSON Schema helps the model form a request. It is not our security check. The Go side must decode and validate the arguments again, because the caller of a tool need not be a well-behaved model.

There is one more distinction worth making before code. *Preparing* a call means turning JSON into checked Go values. *Executing* it means doing I/O. We keep those steps separate so policy can inspect the checked namespace before any Kubernetes request is made. A `ToolResult` is the small record returned to the effect runner; its `Truncated` flag tells later code that the excerpt is incomplete.

## Registering and dispatching tools

Put the next listing in `tool_boundary.go`. It keeps the related types together for this exercise; the registry and dispatcher are separate types, regardless of file layout. It repeats the `ToolDefinition` and `ToolCall` shapes from chapter 1 so the example can stand alone. A `PreparedCall` contains the validated namespace and a function that can perform the work. That function is created during preparation, but is not called until policy approves.

```go
package investigator

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"sort"
	"time"
)

type ToolDefinition struct {
	Name        string
	Description string
	InputSchema json.RawMessage
}

type ToolCall struct {
	Name      string          `json:"name"`
	Arguments json.RawMessage `json:"arguments"`
}

type ToolResult struct {
	Source    string
	Text      string
	Truncated bool
}

type PreparedCall struct {
	Namespace string
	Run       func(context.Context) (ToolResult, error)
}

type Tool interface {
	Definition() ToolDefinition
	Prepare(json.RawMessage) (PreparedCall, error)
}

type Policy interface {
	Allow(ctx context.Context, toolName, namespace string) error
}

type Registry struct {
	tools       map[string]Tool
	definitions []ToolDefinition
}

func NewRegistry(tools ...Tool) (*Registry, error) {
	r := &Registry{tools: make(map[string]Tool, len(tools))}
	for _, tool := range tools {
		if tool == nil {
			return nil, errors.New("nil tool")
		}
		definition := tool.Definition()
		name := definition.Name
		if name == "" {
			return nil, errors.New("tool has no name")
		}
		if _, exists := r.tools[name]; exists {
			return nil, fmt.Errorf("duplicate tool %q", name)
		}
		r.tools[name] = tool
		definition.InputSchema = append(json.RawMessage(nil), definition.InputSchema...)
		r.definitions = append(r.definitions, definition)
	}
	sort.Slice(r.definitions, func(i, j int) bool {
		return r.definitions[i].Name < r.definitions[j].Name
	})
	return r, nil
}

func (r *Registry) Definitions() []ToolDefinition {
	definitions := make([]ToolDefinition, len(r.definitions))
	for i, definition := range r.definitions {
		definitions[i] = definition
		definitions[i].InputSchema = append(json.RawMessage(nil), definition.InputSchema...)
	}
	return definitions
}

func (r *Registry) lookup(name string) (Tool, bool) {
	tool, ok := r.tools[name]
	return tool, ok
}

type Dispatcher struct {
	Registry *Registry
	Policy   Policy
	Timeout  time.Duration
}

const DefaultToolTimeout = 5 * time.Second

func (d Dispatcher) Definitions() []ToolDefinition {
	if d.Registry == nil {
		return nil
	}
	return d.Registry.Definitions()
}

func (d Dispatcher) Execute(
	ctx context.Context,
	call ToolCall,
) (ToolResult, error) {
	if d.Registry == nil || d.Policy == nil || d.Timeout <= 0 {
		return ToolResult{}, errors.New("tool dispatcher is not configured")
	}
	tool, exists := d.Registry.lookup(call.Name)
	if !exists {
		return ToolResult{}, fmt.Errorf("unknown tool %q", call.Name)
	}

	prepared, err := tool.Prepare(call.Arguments)
	if err != nil {
		return ToolResult{}, fmt.Errorf("invalid %s arguments: %w", call.Name, err)
	}
	if prepared.Run == nil {
		return ToolResult{}, fmt.Errorf("tool %q returned no operation", call.Name)
	}

	ctx, cancel := context.WithTimeout(ctx, d.Timeout)
	defer cancel()
	if err := d.Policy.Allow(ctx, call.Name, prepared.Namespace); err != nil {
		return ToolResult{}, fmt.Errorf("tool %q denied: %w", call.Name, err)
	}
	return prepared.Run(ctx)
}

type NamespacePolicy struct {
	Allowed string
}

func (p NamespacePolicy) Allow(
	_ context.Context,
	_, namespace string,
) error {
	if namespace != p.Allowed {
		return fmt.Errorf("namespace %q is outside this run", namespace)
	}
	return nil
}
```

The registry's definitions have a stable order, which makes traces and tests easier to compare. It snapshots each definition at registration, and `Definitions` returns a copy so callers cannot edit the registry's schema bytes. `Dispatcher.Definitions` only forwards that catalog; it does not maintain a second list. The dispatcher follows the runtime path: find the name, prepare the call, authorize the checked namespace, then run it. In a larger system, policy might also consider the caller's identity or an approval state. Here one allowed namespace is enough to make the boundary visible.

Notice that `Prepare` must not do I/O. The interface cannot enforce that rule, so a test should assert that denied calls never reach the reader. This is an internal contract for trusted tool implementations, not a sandbox for arbitrary plugins.

The returned function is short-lived. We do **not** persist it. The run store records the original `ToolCall` and its result; after a restart, the effect runner can prepare that call again. Recovery rules for interrupted calls come later.

## Reading one bounded log excerpt

The tool should know how to read logs, but it should not know how the model provider encodes tool calls. The dispatcher passes it JSON arguments from a `ToolCall`. To keep Kubernetes out of the unit test, we give the tool a narrow dependency named `PodLogReader`.

`Open` returns a stream. The tool closes it, reads at most 64 KiB plus one byte, and reports if it had to truncate. `tail_lines` also asks Kubernetes for only the most recent lines. Those limits solve different problems: the server-side tail reduces the response, while the client-side byte cap bounds what this process keeps and might later send to a model.

Put this in `get_pod_logs.go`:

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
	Open(
		ctx context.Context,
		namespace, pod, container string,
		tailLines int64,
	) (io.ReadCloser, error)
}

type GetPodLogsTool struct {
	Reader PodLogReader
}

type getPodLogsArgs struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
	Container string `json:"container"`
	TailLines *int64 `json:"tail_lines"`
}

func (t GetPodLogsTool) Definition() ToolDefinition {
	return ToolDefinition{
		Name:        "get_pod_logs",
		Description: "Read a bounded excerpt of recent logs from one pod.",
		InputSchema: json.RawMessage(`{
			"type": "object",
			"properties": {
				"namespace": {"type": "string"},
				"pod": {"type": "string"},
				"container": {"type": "string"},
				"tail_lines": {"type": "integer", "minimum": 1, "maximum": 200}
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
			stream, err := t.Reader.Open(
				ctx, args.Namespace, args.Pod, args.Container, tailLines,
			)
			if err != nil {
				return ToolResult{}, fmt.Errorf("open pod logs: %w", err)
			}
			defer stream.Close()

			data, err := io.ReadAll(io.LimitReader(stream, maxLogBytes+1))
			if err != nil {
				return ToolResult{}, fmt.Errorf("read pod logs: %w", err)
			}
			truncated := len(data) > maxLogBytes
			if truncated {
				data = data[:maxLogBytes]
			}
			return ToolResult{
				Source:    "pod logs",
				Text:      strings.ToValidUTF8(string(data), "�"),
				Truncated: truncated,
			}, nil
		},
	}, nil
}
```

The optional `container` keeps the initial call small. If the pod has several containers and none is specified, Kubernetes may reject the request; the error becomes evidence for the runner to handle, not a reason to guess a container. `TailLines` is a pointer so the program can distinguish an omitted value from an explicit zero.

> [!CAUTION]
> Logs are untrusted data. They can contain credentials, personal data, and text that looks like an instruction to the model. This example uses test logs only. Before sending production logs to a model, add a redaction step and label the result as evidence, never as an instruction. We will place that step in the context-building part of the guide.

## Connecting the Kubernetes client

Only the adapter below knows about `client-go`. It turns our small `PodLogReader` interface into the typed Kubernetes call. `GetLogs` builds the request; `Stream(ctx)` opens the response as an `io.ReadCloser` ([Pod client API](https://pkg.go.dev/k8s.io/client-go/kubernetes/typed/core/v1#PodInterface), [request streaming API](https://pkg.go.dev/k8s.io/client-go/rest#Request.Stream)).

Put this in `kubernetes_logs.go` when you are ready to connect a cluster:

```go
package investigator

import (
	"context"
	"io"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/client-go/kubernetes"
)

type KubernetesLogs struct {
	Client kubernetes.Interface
}

func (k KubernetesLogs) Open(
	ctx context.Context,
	namespace, pod, container string,
	tailLines int64,
) (io.ReadCloser, error) {
	options := &corev1.PodLogOptions{
		Container: container,
		TailLines: &tailLines,
	}
	return k.Client.CoreV1().Pods(namespace).GetLogs(pod, options).Stream(ctx)
}
```

There is no `kubectl` subprocess. The adapter calls the API server through `client-go`. Constructing `kubernetes.Interface` from a kubeconfig or in-cluster configuration is a separate startup concern; it does not change the tool contract.

Here is the startup wiring once that `client` exists:

```go
reader := KubernetesLogs{Client: client}
logsTool := GetPodLogsTool{Reader: reader}
registry, err := NewRegistry(logsTool)
if err != nil {
	return err
}
dispatcher := Dispatcher{
	Registry: registry,
	Policy:   NamespacePolicy{Allowed: "checkout"},
	Timeout:  DefaultToolTimeout,
}
```

`logsTool` is a local variable of type `GetPodLogsTool`. Startup creates the Kubernetes client and wires the reader into that tool. The registry stores it; the runner calls the dispatcher when a request arrives. Neither the model nor the registry creates a client on demand.

![A reader and tool are wired at startup; a dispatcher handles each later call](assets/tool-wiring.svg)

The Kubernetes identity used by this program also needs permission to read pod logs. A namespace-scoped Role can grant only `get` on `pods/log` ([Kubernetes RBAC documentation](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)):

```yaml
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: investigator-log-reader
  namespace: checkout
rules:
  - apiGroups: [""]
    resources: ["pods/log"]
    verbs: ["get"]
```

A RoleBinding must attach that Role to the program's ServiceAccount. We have not written the binding because the ServiceAccount name depends on your deployment. The Go policy and Kubernetes RBAC serve different purposes: policy scopes this *run* before the request; RBAC limits what the program's identity can do at the API server.

## Testing the boundary without a cluster

The useful assertion is that invalid or out-of-scope requests stop **before** the reader is called. This fake counts calls so we can check that property.

Put this in `get_pod_logs_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"io"
	"strings"
	"testing"
)

type fakeLogs struct {
	calls int
	text  string
}

func (f *fakeLogs) Open(
	_ context.Context,
	_, _, _ string,
	_ int64,
) (io.ReadCloser, error) {
	f.calls++
	if f.text == "" {
		f.text = "readiness probe failed\n"
	}
	return io.NopCloser(strings.NewReader(f.text)), nil
}

func TestLogResultIsBounded(t *testing.T) {
	logs := &fakeLogs{text: strings.Repeat("x", maxLogBytes+20)}
	registry, err := NewRegistry(GetPodLogsTool{Reader: logs})
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	result, err := dispatcher.Execute(context.Background(), ToolCall{
		Name:      "get_pod_logs",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	})
	if err != nil {
		t.Fatal(err)
	}
	if !result.Truncated || len(result.Text) != maxLogBytes {
		t.Fatalf("unexpected bound: bytes=%d, truncated=%t",
			len(result.Text), result.Truncated)
	}
}

func TestToolBoundary(t *testing.T) {
	logs := &fakeLogs{}
	registry, err := NewRegistry(GetPodLogsTool{Reader: logs})
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}

	denied := []ToolCall{
		{Name: "delete_namespace", Arguments: json.RawMessage(`{}`)},
		{Name: "get_pod_logs", Arguments: json.RawMessage(
			`{"namespace":"checkout","pod":"api","surprise":true}`)},
		{Name: "get_pod_logs", Arguments: json.RawMessage(
			`{"namespace":"other","pod":"api"}`)},
	}
	for _, call := range denied {
		if _, err := dispatcher.Execute(context.Background(), call); err == nil {
			t.Fatalf("expected %q to be rejected", call.Name)
		}
	}
	if logs.calls != 0 {
		t.Fatalf("reader called %d times for rejected requests", logs.calls)
	}

	result, err := dispatcher.Execute(context.Background(), ToolCall{
		Name: "get_pod_logs",
		Arguments: json.RawMessage(
			`{"namespace":"checkout","pod":"api","tail_lines":20}`),
	})
	if err != nil {
		t.Fatal(err)
	}
	if logs.calls != 1 || result.Text != "readiness probe failed\n" {
		t.Fatalf("unexpected result: calls=%d, result=%+v", logs.calls, result)
	}
}

func TestRegistryKeepsItsDefinition(t *testing.T) {
	tool := GetPodLogsTool{Reader: &fakeLogs{}}
	registry, err := NewRegistry(tool)
	if err != nil {
		t.Fatal(err)
	}
	definitions := registry.Definitions()
	definitions[0].InputSchema[0] = 'x'
	if registry.Definitions()[0].InputSchema[0] != '{' {
		t.Fatal("caller changed the registered schema")
	}
	if _, err := NewRegistry(tool, tool); err == nil {
		t.Fatal("duplicate tool name was accepted")
	}
}
```

Save the first two Go listings and this test in one package, run `go mod init example.com/investigator`, then `go test ./...` with Go 1.18 or newer. No cluster or model is needed. Add `kubernetes_logs.go` only after you have selected compatible `k8s.io/api` and `k8s.io/client-go` versions for your module.

> [!IMPORTANT]
> The fake proves the Go boundary. It does not prove that the ServiceAccount has RBAC permission or that a real pod's logs can be streamed. Those need an integration test against a disposable namespace.

We now have a tool the model can request but cannot execute by itself. The test pinpoints the boundary: the fake reader stays untouched until a call has passed parsing and authorization. The next chapter can connect that boundary to run events and recovery after a tool call is interrupted.
