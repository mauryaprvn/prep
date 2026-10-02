# 06. Build and call an MCP server in Go

You already built a Go HTTP handler in [the first coding-agent lab](01-fix-a-go-bug-with-a-coding-agent.md) and sent an HTTP request to OpenAI in [the first model call](02-call-a-model-from-go.md). This lesson uses those two ideas. A Go server will expose one saved pod-event operation through MCP at `http://127.0.0.1:8080/mcp`. A separate Go client will discover the operation and call it. Only after that works will we connect the picture to OpenAI.

The complete [lab](assets/first-mcp-server/lab/go.mod) uses the official MCP Go SDK v1.8.0 and Go 1.25 or newer. Its local run needs no API key or Kubernetes cluster.

## The same Go operation can sit behind two APIs

In the first lab, a caller knew to send `GET /events?namespace=payments`. The HTTP handler parsed that request, filtered events, and returned JSON. Here the useful operation is still a Go function: given a namespace and pod, return saved events.

![A REST handler and an MCP handler can call the same Go operation](assets/first-mcp-server/http-mcp-boundary.svg)

The [events.go](assets/first-mcp-server/lab/events/events.go) file contains the complete fixture operation. You can copy it into `events/events.go`:

```go
package events

import "fmt"

// Input is the application operation's argument type. MCP exposes its JSON
// shape to clients, but the values still need to be checked before a read.
type Input struct {
	Namespace string `json:"namespace" jsonschema:"Kubernetes namespace"`
	Pod       string `json:"pod" jsonschema:"Pod name"`
}

type Event struct {
	Reason  string `json:"reason"`
	Message string `json:"message"`
}

type Output struct {
	Source string  `json:"source"`
	Events []Event `json:"events"`
}

// GetPodEvents reads one saved fixture. A real service would derive the allowed
// scope from its authenticated caller rather than hard-code it here.
func GetPodEvents(in Input) (Output, error) {
	if in.Namespace != "payments" || in.Pod != "checkout-1" {
		return Output{}, fmt.Errorf("no saved events for %s/%s", in.Namespace, in.Pod)
	}
	return Output{
		Source: "saved_pod_events",
		Events: []Event{{Reason: "FailedScheduling", Message: "Insufficient cpu"}},
	}, nil
}
```

The `json` tags name the argument and result fields on the wire. The `jsonschema` tags describe the two inputs when the MCP SDK publishes the tool. Neither tag grants permission to read a namespace. `GetPodEvents` checks the allowed fixture before returning data.

## MCP adds discovery and a standard call shape

An ordinary REST client must know the URL, method, and parameter names before it calls an endpoint. An MCP client first asks the server what it offers. Our server exposes one tool:

| Layer | Value in this lab | What it identifies |
| --- | --- | --- |
| TCP address | `127.0.0.1:8080` | The local listener. |
| HTTP path | `/mcp` | The MCP transport endpoint. |
| MCP method | `server/discover` | Learn server capabilities and select a supported protocol revision. |
| MCP method | `tools/list` | Discover available tools and their schemas. |
| MCP method | `tools/call` | Invoke a named tool with JSON arguments. |
| Tool name | `get_pod_events` | Our application operation. |
| Go function | `events.GetPodEvents` | The saved-data read that actually runs. |

The Go SDK first uses `server/discover` to learn which protocol revision the server supports. It then sends `tools/list` and `tools/call`. The latter two are JSON-RPC method names defined by [the MCP tool specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools). The following two messages show their essential shape; the SDK adds the required protocol version and client metadata to each request:

```json
{"jsonrpc":"2.0","id":1,"method":"tools/list"}
```

The response includes a tool description like this simplified excerpt; the SDK may add schema metadata:

```json
{
  "name": "get_pod_events",
  "description": "Read saved events for payments/checkout-1.",
  "inputSchema": {
    "type": "object",
    "properties": {
      "namespace": {"type": "string"},
      "pod": {"type": "string"}
    },
    "required": ["namespace", "pod"]
  }
}
```

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "get_pod_events",
    "arguments": {"namespace":"payments","pod":"checkout-1"}
  }
}
```

`tools/list` returns the name, description, and `inputSchema` for `get_pod_events`. `tools/call` carries the arguments. The server runs the Go handler and sends back a tool result. MCP does not create the Kubernetes event or decide whether this caller is authorized; our Go code owns those decisions.

> [!NOTE]
> TCP carries bytes. HTTP gives those bytes request and response boundaries. MCP's Streamable HTTP transport carries MCP messages inside HTTP requests and responses. This lab uses that transport, so it runs over TCP without defining a custom raw-TCP protocol. The [current MCP base protocol](https://modelcontextprotocol.io/specification/2026-07-28/basic/index) handles each request independently; the SDK also supports stdio for a local child process.

## Register the tool and mount the MCP HTTP handler

The complete [mcpserver/server.go](assets/first-mcp-server/lab/mcpserver/server.go) file is short enough to copy:

```go
package mcpserver

import (
	"context"
	"net/http"

	"example.com/first-mcp-server/events"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// NewHandler exposes one MCP tool at /mcp over Streamable HTTP.
func NewHandler() http.Handler {
	server := mcp.NewServer(&mcp.Implementation{
		Name: "saved-k8s-events", Version: "1.0.0",
	}, nil)

	mcp.AddTool(server, &mcp.Tool{
		Name:        "get_pod_events",
		Description: "Read saved events for payments/checkout-1. This does not query a live cluster.",
	}, func(_ context.Context, _ *mcp.CallToolRequest, in events.Input) (*mcp.CallToolResult, events.Output, error) {
		out, err := events.GetPodEvents(in)
		return nil, out, err
	})

	transport := mcp.NewStreamableHTTPHandler(
		func(*http.Request) *mcp.Server { return server },
		&mcp.StreamableHTTPOptions{JSONResponse: true, Stateless: true},
	)
	mux := http.NewServeMux()
	mux.Handle("/mcp", transport)
	return mux
}
```

Read the four calls in order:

1. `mcp.NewServer` creates an MCP server with a name and version. It has no network listener yet.
2. `mcp.AddTool` publishes `get_pod_events`. The SDK derives its input schema from `events.Input` and calls the handler when a client invokes that name.
3. `mcp.NewStreamableHTTPHandler` creates an `http.Handler` that speaks MCP over HTTP. `JSONResponse: true` keeps this lesson's responses as JSON rather than a streamed event response. `Stateless: true` lets it serve the 2026-07-28 protocol revision, where each request supplies its own metadata.
4. `mux.Handle("/mcp", transport)` gives that handler a URL path.

The tool handler returns `nil` for MCP result metadata and an `events.Output` for the structured result. The SDK serializes that output. If `GetPodEvents` returns an error, the tool result reports an error; the client still needs to inspect `IsError` after a successful network call.

## Start a normal Go HTTP server

The [server program](assets/first-mcp-server/lab/cmd/server/main.go) supplies the TCP listener that the MCP handler needs:

```go
package main

import (
	"log"
	"net/http"

	"example.com/first-mcp-server/mcpserver"
)

func main() {
	const address = "127.0.0.1:8080"
	log.Printf("MCP endpoint: http://%s/mcp", address)
	log.Fatal(http.ListenAndServe(address, mcpserver.NewHandler()))
}
```

`http.ListenAndServe` is the ordinary Go HTTP server call. It binds `127.0.0.1:8080`, accepts connections, and passes requests to the handler. Binding to loopback keeps this unauthenticated fixture server local. The URL is an MCP endpoint, so merely opening it in a browser does not perform the initialization and tool call sequence.

## Discover and call the tool from a second program

The [client program](assets/first-mcp-server/lab/cmd/client/main.go) connects to the running server. Its full code is here:

```go
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"time"

	"example.com/first-mcp-server/events"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func main() {
	endpoint := "http://127.0.0.1:8080/mcp"
	if len(os.Args) > 1 {
		endpoint = os.Args[1]
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	client := mcp.NewClient(&mcp.Implementation{Name: "lesson-client", Version: "1.0.0"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{Endpoint: endpoint}, nil)
	if err != nil {
		log.Fatal(err)
	}
	defer session.Close()
	fmt.Println("protocol:", session.InitializeResult().ProtocolVersion)

	for tool, err := range session.Tools(ctx, nil) {
		if err != nil {
			log.Fatal(err)
		}
		fmt.Println("discovered:", tool.Name)
	}

	result, err := session.CallTool(ctx, &mcp.CallToolParams{
		Name:      "get_pod_events",
		Arguments: events.Input{Namespace: "payments", Pod: "checkout-1"},
	})
	if err != nil {
		log.Fatal(err)
	}
	if result.IsError {
		log.Fatalf("tool rejected call: %+v", result.Content)
	}
	data, err := json.MarshalIndent(result.StructuredContent, "", "  ")
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println("tool result:", string(data))
}
```

`Connect` sets up the SDK client over Streamable HTTP. For the 2026-07-28 protocol revision, the wire protocol has no `initialize` handshake or persistent MCP session; the SDK still returns a `session` object as its Go interface. Its `InitializeResult()` method name remains in the SDK and reports the selected version. `session.Tools` discovers the server's tools through `tools/list`. `session.CallTool` sends `tools/call`. The `err` from `CallTool` covers a protocol or connection failure; `result.IsError` covers a tool that ran but rejected the arguments. `StructuredContent` is the returned application JSON.

## Run the server and client in two terminals

From the repository root, open a terminal and start the server:

```bash
cd markdown/ai/ai-engineering/assets/first-mcp-server/lab
go run ./cmd/server
```

Leave it running. In a second terminal, use the same lab directory:

```bash
cd markdown/ai/ai-engineering/assets/first-mcp-server/lab
go run ./cmd/client
```

The client should print the discovered tool and the saved result:

```text
protocol: 2026-07-28
discovered: get_pod_events
tool result: {
  "events": [
    {"message": "Insufficient cpu", "reason": "FailedScheduling"}
  ],
  "source": "saved_pod_events"
}
```

Stop the server with Ctrl-C. Run the [protocol test](assets/first-mcp-server/lab/mcpserver/server_test.go) and vet check from the lab directory:

```bash
go test ./...
go vet ./...
```

The test starts a temporary HTTP server, checks that the client selected protocol revision `2026-07-28`, discovers the tool, reads the allowed fixture, and confirms that `identity/login-1` is rejected. It needs no model or API key. The lab includes a [GitHub Actions workflow](assets/first-mcp-server/lab/.github/workflows/verify.yml) for those commands when you copy `lab/` into its own repository.

## OpenAI can use a remotely reachable MCP server

The previous [function-call lesson](04-call-one-tool.md) gave OpenAI a function definition. When the model returned `function_call`, Go validated the arguments, ran a function, and sent back `function_call_output`. With a remote MCP tool in the Responses API, OpenAI can connect to the MCP server itself. Its response may contain `mcp_list_tools` and `mcp_call` items; your Go program does not perform the tool call round trip in that mode. [OpenAI's MCP guide](https://developers.openai.com/api/docs/guides/tools-connectors-mcp) documents this path.

The request shape is:

```json
{
  "model": "a-model-in-your-project-that-supports-MCP",
  "input": "What do the saved events show for payments/checkout-1?",
  "tools": [{
    "type": "mcp",
    "server_label": "saved_events",
    "server_url": "https://your-server.example/mcp",
    "allowed_tools": ["get_pod_events"],
    "require_approval": "never"
  }]
}
```

The model ID and URL above are placeholders. `require_approval: "never"` is suitable only after you have reviewed this fixed, read-only fixture tool; otherwise use the approval flow described in the guide. A server at `127.0.0.1` is reachable by the Go client on your computer, but not by OpenAI's remote service. For direct Responses API access, deploy a reachable HTTPS MCP endpoint with authentication and caller scope. OpenAI also documents a [secure tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) for private servers. OpenAI does not connect to a custom raw TCP listener through `server_url`; its remote MCP support uses Streamable HTTP or HTTP/SSE.

The earlier Go agent loop offers a second path: keep the model's ordinary `function_call`, use your Go MCP client to call this local `/mcp` endpoint, and return its result as `function_call_output`. In that path your Go application is the bridge. These are two ways to use the same MCP server, with different owners for discovery and dispatch.

This lesson has one tool so you can trace every boundary. MCP resources, prompts, and reusable skills can be added after the tool and model connection are clear.
