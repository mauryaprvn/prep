# Consuming MCP tools from the Go agent

Chapter 8 gave another program a way to call our Kubernetes reads. This time our Go investigator is the caller. Imagine that the MCP server runs as a separate local process: the agent can ask it for pod status or logs without holding a Kubernetes client itself.

That changes one connection in the program. The model still makes a proposed `ToolCall`. The runner still records the call and its outcome. But instead of sending the call to the in-process dispatcher, the runner sends it through an MCP client session. On the other side, the server's dispatcher checks the namespace and calls the Kubernetes reader.

![Chapter map: tool call, MCP adapter, remote server, result](assets/chapter-map-09.svg)

> [!NOTE]
> The adapter replaces the local execution connection, not the agent loop. The remote server checks the request again.

The *client session* is the SDK's open conversation with one server. Our *adapter* will translate between that session and the two application interfaces we already have: `Definitions()` for the model's menu of tools, and `Execute()` for the runner. MCP is the wire protocol, not a replacement for the loop.

> [!NOTE]
> When the Go agent and tools live in one process, calling the local dispatcher from chapter 4 is simpler. This chapter is useful when the tools live behind a process boundary or are supplied by another MCP server. We are paying for that boundary deliberately.

## Make the model's tool menu replaceable

![The Go loop uses an MCP client adapter to call a separate server; the server keeps the Kubernetes policy and reader](assets/mcp-client-path.svg)

`ToolRunner` already accepts any `ToolExecutor`. Chapter 4 gave the loop a `ToolCatalog` interface because it needs only `Definitions()`. Both `*Registry` and the MCP adapter below satisfy that interface. The field is named `Catalog`, which describes what the loop reads rather than where the definitions came from.

The two paths now meet at the same application boundary:

| Inside one process | Across MCP |
| --- | --- |
| `Registry.Definitions()` | Adapter imports the server's allowed tool definitions. |
| `Dispatcher.Execute(call)` | Adapter sends `tools/call`, then returns a `ToolResult` or error. |

Neither path gives the model direct access to `client-go`. The model proposes a name and JSON arguments; Go decides whether to execute them.

## Import only the tools this agent can use

An MCP server may advertise more tools than our investigator needs. We should not hand its whole catalog to the model. This adapter accepts only `get_pod_status` and `get_pod_logs`, requires both to exist, and rejects any call to another name. It also checks the fixed namespace before sending a request. The server repeats its own check; the client-side check is useful because an out-of-scope request never leaves this process.

The adapter reads all `tools/list` pages through the SDK iterator. It copies the advertised JSON input schemas into our `ToolDefinition` values. That means the existing `OllamaDecider` can present the same tool shape to the model without knowing MCP exists.

Put this in `mcp_tool_adapter.go` in package `investigator`:

```go
package investigator

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"sort"
	"strings"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const maxMCPErrorBytes = 2 * 1024

type MCPToolAdapter struct {
	session     *mcp.ClientSession
	policy      NamespacePolicy
	definitions []ToolDefinition
	allowed     map[string]bool
}

func NewMCPToolAdapter(
	ctx context.Context, session *mcp.ClientSession, namespace string,
) (*MCPToolAdapter, error) {
	if session == nil || strings.TrimSpace(namespace) == "" {
		return nil, errors.New("MCP session and namespace are required")
	}
	allowed := map[string]bool{
		"get_pod_status": true,
		"get_pod_logs":   true,
	}
	adapter := &MCPToolAdapter{
		session: session, policy: NamespacePolicy{Allowed: namespace},
		allowed: allowed,
	}
	seen := make(map[string]bool)
	for tool, err := range session.Tools(ctx, nil) {
		if err != nil {
			return nil, fmt.Errorf("list MCP tools: %w", err)
		}
		if tool == nil || !allowed[tool.Name] {
			continue
		}
		if seen[tool.Name] {
			return nil, fmt.Errorf("duplicate MCP tool %q", tool.Name)
		}
		seen[tool.Name] = true
		schema, err := json.Marshal(tool.InputSchema)
		if err != nil || !bytes.HasPrefix(bytes.TrimSpace(schema), []byte("{")) {
			return nil, fmt.Errorf("invalid input schema for %q", tool.Name)
		}
		adapter.definitions = append(adapter.definitions, ToolDefinition{
			Name: tool.Name, Description: tool.Description,
			InputSchema: schema,
		})
	}
	if len(seen) != len(allowed) {
		return nil, errors.New("MCP server is missing a required read tool")
	}
	sort.Slice(adapter.definitions, func(i, j int) bool {
		return adapter.definitions[i].Name < adapter.definitions[j].Name
	})
	return adapter, nil
}

func (a *MCPToolAdapter) Definitions() []ToolDefinition {
	definitions := make([]ToolDefinition, len(a.definitions))
	for i, item := range a.definitions {
		definitions[i] = item
		definitions[i].InputSchema = bytes.Clone(item.InputSchema)
	}
	return definitions
}

func (a *MCPToolAdapter) Execute(
	ctx context.Context, call ToolCall,
) (ToolResult, error) {
	if !a.allowed[call.Name] {
		return ToolResult{}, fmt.Errorf("MCP tool %q is not allowed", call.Name)
	}
	var arguments map[string]json.RawMessage
	if err := json.Unmarshal(call.Arguments, &arguments); err != nil || arguments == nil {
		return ToolResult{}, errors.New("tool arguments must be a JSON object")
	}
	var namespace string
	if err := json.Unmarshal(arguments["namespace"], &namespace); err != nil {
		return ToolResult{}, errors.New("tool namespace must be a string")
	}
	if err := a.policy.Allow(ctx, call.Name, namespace); err != nil {
		return ToolResult{}, fmt.Errorf("local MCP policy: %w", err)
	}
	callCtx, cancel := context.WithTimeout(ctx, 8*time.Second)
	defer cancel()
	result, err := a.session.CallTool(callCtx, &mcp.CallToolParams{
		Name: call.Name, Arguments: call.Arguments,
	})
	if err != nil {
		return ToolResult{}, fmt.Errorf("MCP call %q: %w", call.Name, err)
	}
	if result == nil {
		return ToolResult{}, errors.New("MCP server returned no result")
	}
	if result.IsError {
		return ToolResult{}, errors.New("MCP tool error: " + mcpErrorText(result))
	}
	if result.StructuredContent == nil {
		return ToolResult{}, errors.New("MCP tool returned no structured result")
	}
	encoded, err := json.Marshal(result.StructuredContent)
	if err != nil {
		return ToolResult{}, fmt.Errorf("encode MCP result: %w", err)
	}
	var output MCPReadOutput
	if err := json.Unmarshal(encoded, &output); err != nil || output.Source == "" {
		return ToolResult{}, errors.New("MCP tool returned an invalid read result")
	}
	return ToolResult{
		Source: output.Source, Text: output.Text, Truncated: output.Truncated,
	}, nil
}

func mcpErrorText(result *mcp.CallToolResult) string {
	for _, item := range result.Content {
		if text, ok := item.(*mcp.TextContent); ok {
			message := text.Text
			if len(message) > maxMCPErrorBytes {
				message = strings.ToValidUTF8(message[:maxMCPErrorBytes], "�") + " [cut]"
			}
			return message
		}
	}
	return "server reported failure without text"
}
```

There are two kinds of failure here. A transport error means we could not complete the MCP request. `IsError` means the server received the call but its tool failed, for example because the pod was missing. Both become Go errors so `ToolRunner` records a failed outcome. A successful result must have the structured shape our chapter 8 server promised; guessing from a free-form text block could silently change the meaning of a read.

> [!IMPORTANT]
> Pin and review the MCP server you connect to. Tool descriptions and schemas are data supplied by that server, and this adapter passes them to the model. An allowlist limits *which* tools appear; it does not make arbitrary server text trustworthy. The server's namespace policy and Kubernetes RBAC remain the enforcement points for Kubernetes access.

> [!CAUTION]
> The adapter caps a returned tool-error message, but the journal still stores that message and successful tool text. The model filter from chapter 4 runs later, before evidence is sent to the model. It does not scrub the journal. Use invented logs in this exercise; design log redaction and retention before connecting real production workloads.

## Connect a separate local server

The in-memory test below does not launch a subprocess. For a real local boundary, the SDK's `CommandTransport` starts the binary from chapter 8 and keeps a session over its standard streams ([Go SDK transport](https://github.com/modelcontextprotocol/go-sdk/blob/v1.8.0/mcp/cmd.go)):

```go
client := mcp.NewClient(&mcp.Implementation{
	Name: "kube-investigator-agent", Version: "v0.1.0",
}, nil)
session, err := client.Connect(ctx, &mcp.CommandTransport{
	Command: exec.Command(
		"/absolute/path/to/kube-investigator-mcp",
		"-namespace", "checkout",
		"-kubeconfig", "/absolute/path/to/read-only-kubeconfig",
	),
}, nil)
if err != nil {
	return err
}
defer session.Close()
adapter, err := NewMCPToolAdapter(ctx, session, "checkout")
if err != nil {
	return err
}
```

This snippet belongs in a function that already has `ctx`; import `os/exec` and the MCP package. The fixed namespace appears in both processes on purpose. The server does not trust the client-side value, and the client does not send an out-of-scope request. Keep the kubeconfig limited by RBAC as in chapter 8.

With `adapter` connected, the familiar loop wiring is:

```go
loop := AgentLoop{
	Catalog: adapter,
	Runner: ToolRunner{Journal: journal, Tools: adapter},
	Model: model, Filter: filter, MaxToolCalls: 2,
}
answer, err := loop.Run(ctx, runID, "Why is checkout/api restarting?")
```

Here `journal`, `model`, `filter`, and `runID` are the values you already supplied in chapter 4. In particular, do not replace the evidence filter with an identity function for real logs. The connection changes where tools execute, not who owns the budget, the recorded state, or the final answer.

## Prove the loop uses the protocol

This test connects the chapter 8 server and our adapter with in-memory MCP transports. A scripted decider first asks for pod status, then previous-container logs, then answers. The fake readers let us check exactly which read happened. It also tries an out-of-scope namespace, a failed server-side read, and an unlisted tool.

Put this in `mcp_tool_adapter_test.go`. It reuses the `mcpStatusReader` and `mcpLogReader` fakes from chapter 8:

```go
package investigator

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type mcpDecisionScript struct{ step int }

func (s *mcpDecisionScript) Decide(
	_ context.Context, input DecisionInput,
) (Decision, error) {
	s.step++
	switch s.step {
	case 1:
		return Decision{ToolCall: &ToolCall{
			Name:      "get_pod_status",
			Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
		}}, nil
	case 2:
		if len(input.Evidence) != 1 ||
			!strings.Contains(input.Evidence[0].Content, `"restart_count":1`) {
			return Decision{FinalAnswer: "missing status evidence"}, nil
		}
		return Decision{ToolCall: &ToolCall{
			Name:      "get_pod_logs",
			Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api","container":"api","previous":true}`),
		}}, nil
	default:
		if len(input.Evidence) != 2 ||
			!strings.Contains(input.Evidence[1].Content, "database authentication failed") {
			return Decision{FinalAnswer: "missing previous logs"}, nil
		}
		return Decision{FinalAnswer: "The previous api container failed database authentication."}, nil
	}
}

func TestAgentLoopConsumesMCPTools(t *testing.T) {
	status := &mcpStatusReader{}
	logs := &mcpLogReader{}
	registry, err := NewRegistry(
		GetPodStatusTool{Reader: status}, GetPodLogsTool{Reader: logs})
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
		Name: "agent-test", Version: "v0.1.0",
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

	adapter, err := NewMCPToolAdapter(ctx, clientSession, "checkout")
	if err != nil {
		t.Fatal(err)
	}
	if len(adapter.Definitions()) != 2 {
		t.Fatal("model did not receive exactly two allowed tools")
	}
	journal, err := NewFileJournal(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	model := &mcpDecisionScript{}
	loop := AgentLoop{
		Catalog:      adapter,
		Runner:       ToolRunner{Journal: journal, Tools: adapter},
		Model:        model,
		Filter:       func(text string) (string, error) { return text, nil },
		MaxToolCalls: 2,
	}
	answer, err := loop.Run(ctx, "mcp-run", "Why is checkout/api restarting?")
	if err != nil {
		t.Fatal(err)
	}
	if answer != "The previous api container failed database authentication." ||
		status.calls != 1 || logs.previousCalls != 1 ||
		logs.currentCalls != 0 || model.step != 3 {
		t.Fatalf("answer=%q status=%d previous=%d current=%d decisions=%d",
			answer, status.calls, logs.previousCalls, logs.currentCalls, model.step)
	}
	state, err := loop.Runner.State(ctx, "mcp-run")
	if err != nil || len(state.Outcomes) != 2 {
		t.Fatalf("journal state=%+v err=%v", state, err)
	}

	_, err = adapter.Execute(ctx, ToolCall{
		Name:      "get_pod_logs",
		Arguments: json.RawMessage(`{"namespace":"payments","pod":"api"}`),
	})
	if err == nil || logs.currentCalls != 0 {
		t.Fatal("client-side namespace check did not stop the call")
	}
	_, err = adapter.Execute(ctx, ToolCall{
		Name:      "get_pod_status",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"missing"}`),
	})
	if err == nil || !strings.Contains(err.Error(), "MCP tool error:") {
		t.Fatalf("server-side tool failure was lost: %v", err)
	}
	_, err = adapter.Execute(ctx, ToolCall{
		Name:      "delete_namespace",
		Arguments: json.RawMessage(`{"namespace":"checkout"}`),
	})
	if err == nil {
		t.Fatal("unlisted tool was accepted")
	}
}
```

Run `go test ./...`. The test should pass without a model, kubeconfig, or cluster. The script stands in for the model because this test is about the transport and the application boundary, not whether a model chooses sensible tools. Chapter 5's evaluation cases are where that choice belongs.

One detail remains: a call was journaled before it crossed MCP. If the client loses the reply after the server completed the read, the runner can retry after a restart, just as in chapter 3. For these read-only operations, a duplicate read is acceptable. A mutating MCP tool would need a different recovery contract, usually an operation ID and server-side idempotency. Do not add one to this loop by changing only the allowlist.
