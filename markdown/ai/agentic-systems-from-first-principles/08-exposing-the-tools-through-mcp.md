# Exposing the tools through MCP

Our investigator can already answer a question inside one Go process. Suppose you want a desktop coding agent to use the same Kubernetes reads. Copying the log and status code into that agent would create a second policy boundary to maintain. An MCP server gives the other program a way to discover and call the tools we have already built.

MCP is a protocol between a *client* and a *server*. The client lives in the host application; the server advertises tools and handles calls. The host may let a model choose a tool, but the server does not become a model or an agent loop. Here it will expose two read-only operations over standard input and output, using the official [Go MCP SDK](https://github.com/modelcontextprotocol/go-sdk/blob/main/docs/quick_start.md).

![Chapter map: MCP call, server, dispatcher policy, Kubernetes read](assets/chapter-map-08.svg)

> [!NOTE]
> MCP transports a tool call. The existing registry and Kubernetes RBAC still decide what the server can do.

## Keep the two boundaries separate

![An MCP client calls the Go server, which passes the request through the dispatcher and namespace policy before client-go reads Kubernetes](assets/mcp-boundary.svg)

The program now has two handoffs:

| Boundary | Responsibility |
| --- | --- |
| MCP server | Publish tool names and schemas, decode a call, return a protocol result. |
| Registry | Validate arguments again, enforce the namespace policy, run the approved tool. |

This is a real MCP server: another client can list and call its tools. It is also an adapter around our existing Go implementation. That is intentional. We are not shelling out to `kubectl`, and the protocol layer does not get a second copy of Kubernetes policy.

> [!IMPORTANT]
> A tool schema and an MCP `readOnlyHint` help a client understand a tool. Neither grants or restricts Kubernetes access. The dispatcher's namespace policy and the Kubernetes identity's RBAC permissions enforce the boundary.

The local `AgentLoop` from chapter 4 is not running inside this server. When an MCP host calls a tool, the host owns its own decision loop. Our `FileJournal` does not automatically record those external calls; if you deploy this beyond a local exercise, add an audit trail at this MCP execution boundary without storing raw logs.

## Bind the registry to the Go SDK

The SDK handles MCP message framing and schema validation. We reuse each `ToolDefinition` from the registry as the advertised name, description, and input schema. The handler then marshals the decoded arguments back into a `ToolCall` and calls `Dispatcher.Execute`. This second validation is deliberate: an MCP client is not a trusted caller.

The output type carries the same three fields as our `ToolResult`. Keeping `truncated` visible matters when a client might otherwise treat a 64 KiB excerpt as a complete log.

This chapter uses `github.com/modelcontextprotocol/go-sdk/mcp` v1.8.0, which supports the MCP `2026-07-28` revision and requires Go 1.25 or newer ([SDK releases](https://github.com/modelcontextprotocol/go-sdk/releases), [SDK module](https://github.com/modelcontextprotocol/go-sdk/blob/v1.8.0/go.mod)). In the module from chapter 2, run `go get github.com/modelcontextprotocol/go-sdk/mcp@v1.8.0`.

Put this in `mcp_server.go` in package `investigator`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"fmt"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type MCPReadOutput struct {
	Source    string `json:"source"`
	Text      string `json:"text"`
	Truncated bool   `json:"truncated"`
}

type MCPToolSource interface {
	Definitions() []ToolDefinition
	Execute(context.Context, ToolCall) (ToolResult, error)
}

func NewReadOnlyMCPServer(source MCPToolSource) (*mcp.Server, error) {
	if source == nil {
		return nil, fmt.Errorf("tool source is required")
	}
	definitions := source.Definitions()
	if len(definitions) != 2 {
		return nil, fmt.Errorf("MCP server requires exactly the two read-only tools")
	}
	byName := make(map[string]ToolDefinition, len(definitions))
	for _, definition := range definitions {
		byName[definition.Name] = definition
	}
	for _, name := range []string{"get_pod_status", "get_pod_logs"} {
		if _, ok := byName[name]; !ok {
			return nil, fmt.Errorf("required read-only tool %q is missing", name)
		}
	}

	server := mcp.NewServer(&mcp.Implementation{
		Name: "kube-investigator", Version: "v0.1.0",
	}, nil)
	for _, name := range []string{"get_pod_status", "get_pod_logs"} {
		definition := byName[name]
		toolName := name
		mcp.AddTool(server, &mcp.Tool{
			Name:        toolName,
			Description: definition.Description,
			InputSchema: json.RawMessage(definition.InputSchema),
			Annotations: &mcp.ToolAnnotations{ReadOnlyHint: true},
		}, func(
			ctx context.Context, _ *mcp.CallToolRequest, input map[string]any,
		) (*mcp.CallToolResult, MCPReadOutput, error) {
			arguments, err := json.Marshal(input)
			if err != nil {
				return nil, MCPReadOutput{}, fmt.Errorf("encode tool arguments: %w", err)
			}
			result, err := source.Execute(ctx, ToolCall{
				Name: toolName, Arguments: arguments,
			})
			if err != nil {
				return nil, MCPReadOutput{}, err
			}
			return nil, MCPReadOutput{
				Source: result.Source, Text: result.Text,
				Truncated: result.Truncated,
			}, nil
		})
	}
	return server, nil
}
```

The server registers only `get_pod_status` and `get_pod_logs`, and rejects a registry with extra names. This is a fail-closed *registration* rule; it is not a substitute for inspecting what those Go implementations do. In this tutorial, the executable below constructs the registry from the two concrete read-only tool types.

The SDK puts successful typed output in `structuredContent` and also supplies a text fallback. An ordinary error from `Dispatcher.Execute` becomes an MCP tool result with `isError: true`, so the client can distinguish a failed read from a successful empty result ([Go SDK tool documentation](https://github.com/modelcontextprotocol/go-sdk/blob/main/docs/server.md)).

> [!CAUTION]
> The structured result and text fallback can carry the same log excerpt twice. That is fine for these small fixtures. Before serving real logs, measure response size and consider a smaller cap or one text representation, with a client-compatibility test.

> [!NOTE]
> The Go SDK handles JSON-RPC framing. The registry supplies the tool definitions; the dispatcher runs the registered implementations. There is no second hand-maintained input schema. Another program can discover and call these operations through MCP.

## Start a local stdio server

For local use, the host launches the server as a subprocess and speaks MCP over `stdin` and `stdout`. Those streams are reserved for protocol messages; diagnostics go to `stderr` ([MCP stdio transport](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2026-07-28/basic/transports/stdio.mdx)).

This executable requires an explicit kubeconfig path and one namespace. It does not accept a namespace from the MCP client as a change to its policy; the client's namespace argument must match the fixed one.

Put this in `cmd/kube-investigator-mcp/main.go`. If your module path differs from `example.com/investigator`, change that one import:

```go
package main

import (
	"context"
	"flag"
	"log"
	"os"
	"strings"

	"example.com/investigator"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"k8s.io/client-go/kubernetes"
	"k8s.io/client-go/tools/clientcmd"
)

func main() {
	log.SetOutput(os.Stderr)
	namespace := flag.String("namespace", "", "one namespace this server may read")
	kubeconfig := flag.String("kubeconfig", "", "path to a read-only kubeconfig")
	flag.Parse()
	if strings.TrimSpace(*namespace) == "" ||
		strings.TrimSpace(*kubeconfig) == "" || flag.NArg() != 0 {
		log.Fatal("provide -namespace and -kubeconfig, with no positional arguments")
	}

	config, err := clientcmd.BuildConfigFromFlags("", *kubeconfig)
	if err != nil {
		log.Fatal(err)
	}
	client, err := kubernetes.NewForConfig(config)
	if err != nil {
		log.Fatal(err)
	}
	registry, err := investigator.NewRegistry(
		investigator.GetPodStatusTool{Reader: investigator.KubernetesStatus{Client: client}},
		investigator.GetPodLogsTool{Reader: investigator.KubernetesLogs{Client: client}},
	)
	if err != nil {
		log.Fatal(err)
	}
	dispatcher := investigator.Dispatcher{
		Registry: registry,
		Policy:   investigator.NamespacePolicy{Allowed: *namespace},
		Timeout:  investigator.DefaultToolTimeout,
	}
	server, err := investigator.NewReadOnlyMCPServer(dispatcher)
	if err != nil {
		log.Fatal(err)
	}
	if err := server.Run(context.Background(), &mcp.StdioTransport{}); err != nil {
		log.Fatal(err)
	}
}
```

Use a Kubernetes identity with namespaced `get` permission on `pods` and `pods/log`, as in chapters 2 and 6. Do not point this tutorial binary at a broad personal admin kubeconfig and mistake the Go namespace check for the whole security model. The policy constrains these two tools; RBAC constrains the credential even if this process has a bug.

Build it with `go build -o kube-investigator-mcp ./cmd/kube-investigator-mcp`, then configure an MCP host to launch that binary with `-namespace checkout -kubeconfig /absolute/path/to/read-only-kubeconfig`. Host configuration formats differ, so use your host's stdio-server settings. Running the binary in a terminal will not produce a human-readable session; it waits for MCP messages on `stdin`.

> [!CAUTION]
> This is a local stdio server, not a network service. Do not change the transport to HTTP and expose it remotely without designing authentication, per-request identity, authorization, and audit logging. A local namespace flag is not remote-user authorization.

The example also sends tool text and ordinary error messages back to its client. Previous logs can contain secrets, and Kubernetes errors may include sensitive details. Before using this against production workloads, add redaction at the result boundary and decide what the MCP client is allowed to retain.

## Test the protocol boundary without a cluster

The earlier tests called the dispatcher directly. This one speaks MCP in memory: it lists the advertised tools, calls one, and checks that an out-of-scope namespace returns `isError` without reaching the fake Kubernetes reader. It also verifies that `previous=true` survives the protocol adapter.

Put this in `mcp_server_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type mcpStatusReader struct{ calls int }

func (f *mcpStatusReader) Read(
	_ context.Context, namespace, pod string,
) (PodSnapshot, error) {
	f.calls++
	if namespace != "checkout" || pod != "api" {
		return PodSnapshot{}, fmt.Errorf("unexpected pod %s/%s", namespace, pod)
	}
	return PodSnapshot{Phase: "Running", Containers: []ContainerSnapshot{{
		Name: "api", State: "running", RestartCount: 1,
	}}}, nil
}

type mcpLogReader struct {
	currentCalls  int
	previousCalls int
}

func (f *mcpLogReader) Open(
	_ context.Context, _, _, _ string, _ int64,
) (io.ReadCloser, error) {
	f.currentCalls++
	return io.NopCloser(strings.NewReader("server started\n")), nil
}

func (f *mcpLogReader) OpenPrevious(
	_ context.Context, _, _, _ string, _ int64,
) (io.ReadCloser, error) {
	f.previousCalls++
	return io.NopCloser(strings.NewReader("FATAL: database authentication failed\n")), nil
}

type unlistedTool struct{}

func (unlistedTool) Definition() ToolDefinition {
	return ToolDefinition{
		Name: "delete_namespace", Description: "must never be exposed",
		InputSchema: json.RawMessage(`{"type":"object"}`),
	}
}

func (unlistedTool) Prepare(json.RawMessage) (PreparedCall, error) {
	return PreparedCall{}, fmt.Errorf("not implemented")
}

func TestMCPRejectsExtraTool(t *testing.T) {
	registry, err := NewRegistry(
		GetPodStatusTool{Reader: &mcpStatusReader{}},
		GetPodLogsTool{Reader: &mcpLogReader{}}, unlistedTool{},
	)
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	if _, err := NewReadOnlyMCPServer(dispatcher); err == nil {
		t.Fatal("an unlisted tool was accepted")
	}
}

func TestMCPListsAndCallsOnlyReadTools(t *testing.T) {
	status := &mcpStatusReader{}
	logs := &mcpLogReader{}
	registry, err := NewRegistry(
		GetPodStatusTool{Reader: status}, GetPodLogsTool{Reader: logs},
	)
	if err != nil {
		t.Fatal(err)
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	server, err := NewReadOnlyMCPServer(dispatcher)
	if err != nil {
		t.Fatal(err)
	}
	client := mcp.NewClient(&mcp.Implementation{
		Name: "tutorial-test", Version: "v0.1.0",
	}, nil)
	clientTransport, serverTransport := mcp.NewInMemoryTransports()
	ctx := context.Background()
	serverSession, err := server.Connect(ctx, serverTransport, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer serverSession.Close()
	clientSession, err := client.Connect(ctx, clientTransport, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer clientSession.Close()

	listed, err := clientSession.ListTools(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	names := make(map[string]bool)
	for _, tool := range listed.Tools {
		names[tool.Name] = true
		if tool.Annotations == nil || !tool.Annotations.ReadOnlyHint {
			t.Fatalf("read-only hint missing for %s", tool.Name)
		}
	}
	if len(names) != 2 || !names["get_pod_status"] || !names["get_pod_logs"] {
		t.Fatalf("unexpected MCP tools: %v", names)
	}

	result, err := clientSession.CallTool(ctx, &mcp.CallToolParams{
		Name:      "get_pod_status",
		Arguments: map[string]any{"namespace": "checkout", "pod": "api"},
	})
	if err != nil || result.IsError || status.calls != 1 {
		t.Fatalf("status call failed: result=%+v, err=%v", result, err)
	}
	encoded, err := json.Marshal(result.StructuredContent)
	if err != nil {
		t.Fatal(err)
	}
	var output MCPReadOutput
	if err := json.Unmarshal(encoded, &output); err != nil {
		t.Fatal(err)
	}
	if output.Source != "pod status" || !strings.Contains(output.Text, `"restart_count":1`) {
		t.Fatalf("unexpected structured output: %+v", output)
	}

	result, err = clientSession.CallTool(ctx, &mcp.CallToolParams{
		Name: "get_pod_logs",
		Arguments: map[string]any{
			"namespace": "checkout", "pod": "api", "container": "api", "previous": true,
		},
	})
	if err != nil || result.IsError || logs.previousCalls != 1 || logs.currentCalls != 0 {
		t.Fatalf("previous-log call failed: result=%+v, err=%v", result, err)
	}

	result, err = clientSession.CallTool(ctx, &mcp.CallToolParams{
		Name: "get_pod_logs",
		Arguments: map[string]any{
			"namespace": "payments", "pod": "api", "container": "api",
		},
	})
	if err != nil || !result.IsError || logs.currentCalls != 0 {
		t.Fatalf("namespace denial was bypassed: result=%+v, err=%v", result, err)
	}
}
```

Run `go test ./...`. No model or cluster is needed. The in-memory transport exercises the same `tools/list` and `tools/call` surface a host would use. The result should show exactly two tools; a namespace outside `checkout` must fail even though it passed through the MCP SDK.

At this point we have built an MCP server, not an MCP-powered agent. A host can now call our tools, while our local Go loop can continue to call the dispatcher directly. The shared part is the checked read operation. The next production question is how to bind requests to a caller and record safe audit metadata if this server moves beyond one trusted local process.
