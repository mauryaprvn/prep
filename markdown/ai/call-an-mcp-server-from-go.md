# Call An MCP Server From Go

> The third build rung, after the two agent quickstarts. Your agent's tools lived *inside the binary*. **MCP** — the Model Context Protocol — is how a tool becomes a *portable service* any client can launch: Claude Desktop, Claude Code, Cursor, or your own Go app. This note builds a complete, dependency-free MCP **client and server** in one Go binary, speaking JSON-RPC 2.0 over stdio, and runs the whole handshake end to end. No API key — this is pure protocol. Then it shows how to plug an MCP server's tools into the agent loop from `build-your-first-agent-in-go.md`.

## Why MCP Exists

`tool-use-and-function-calling.md` ends with the one-line version: *MCP is the tool surface as a network protocol.* Here is the problem it solves. In the agent quickstarts, `get_current_time` and `read_file` were Go functions compiled into the agent. That works — until a second app wants the same tools, or a third team wants to ship tools *you* consume without you linking their code. You would be back to writing bespoke glue per integration.

MCP standardizes that glue. A **server** exposes tools (and resources, and prompts) behind a small JSON-RPC interface. A **client** launches the server, asks what it offers, and calls it. Write the tool once; every MCP-aware client gets it for free.

```text
   ┌─────────────┐   JSON-RPC 2.0 over stdio    ┌─────────────┐
   │ MCP CLIENT  │  ───── initialize ─────────▶ │ MCP SERVER  │
   │             │  ◀──── capabilities ──────── │             │
   │ (your Go    │  ───── tools/list ─────────▶ │ (your tool  │
   │  app, Claude│  ◀──── [get_current_time] ── │  surface as │
   │  Desktop,   │  ───── tools/call ─────────▶ │  a process) │
   │  Cursor...) │  ◀──── result ───────────────│             │
   └─────────────┘                              └─────────────┘
        the model's host                  one process per server,
        connects to many servers          launched and owned by the client
```

The transport is **JSON-RPC 2.0**, and over stdio the framing is dead simple: **one JSON object per line** on stdin/stdout. (There is also a Streamable HTTP transport for remote servers — same messages, different pipe.) Four messages carry the whole tool interaction:

| Message | Direction | Purpose |
| --- | --- | --- |
| `initialize` (request) | client → server | Handshake: exchange protocol version + capabilities |
| `notifications/initialized` | client → server | Notification (no reply): "handshake done" |
| `tools/list` (request) | client → server | "What tools do you have?" |
| `tools/call` (request) | client → server | "Run this tool with these args" |

## Prerequisites

- **Go 1.21 or newer.**
- **Nothing else.** Standard library only, and **no API key** — there is no model in this note, just the protocol. (You wire the model back in at the end.)

## The Wire, For Real

Here are the exact bytes the server emits, captured by piping requests into the program's `serve` mode. Note `id` correlates each response to its request, and the `notifications/initialized` line gets **no** reply because a notification has no `id`:

```text
→ {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"demo","version":"1"}}}
← {"jsonrpc":"2.0","id":1,"result":{"capabilities":{"tools":{}},"protocolVersion":"2025-06-18","serverInfo":{"name":"go-mcp-demo","version":"0.1.0"}}}

→ {"jsonrpc":"2.0","method":"notifications/initialized"}
  (no response — it is a notification)

→ {"jsonrpc":"2.0","id":2,"method":"tools/list"}
← {"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"get_current_time","description":"Get the current time in an IANA timezone (e.g. Asia/Tokyo).","inputSchema":{"type":"object","properties":{"timezone":{"type":"string"}},"required":["timezone"]}}]}}

→ {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_current_time","arguments":{"timezone":"Asia/Tokyo"}}}
← {"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"Wednesday 2026-06-03 20:29:56 JST"}],"isError":false}}
```

That is the whole protocol for tools. Everything below is Go that produces and consumes those four lines.

## The Complete Program

One binary, two roles. `go run . serve` is the server; `go run .` is a client that launches the server as a subprocess and drives the handshake.

`go.mod`:

```text
module mcpdemo

go 1.21
```

`main.go`:

```go
// Command mcpdemo is a self-contained Model Context Protocol (MCP) client AND
// server in one Go binary, speaking JSON-RPC 2.0 over stdio with no third-party
// dependencies.
//
//	go run .          # runs the CLIENT, which spawns this same binary as a
//	                  # SERVER, performs the MCP handshake, lists tools, calls one.
//	go run . serve    # runs only the SERVER (what a real MCP client launches).
package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"time"
)

// ---------- JSON-RPC 2.0 envelopes (the MCP wire) ----------

type rpcRequest struct {
	JSONRPC string          `json:"jsonrpc"`
	ID      *int            `json:"id,omitempty"` // omitted => notification (no reply)
	Method  string          `json:"method"`
	Params  json.RawMessage `json:"params,omitempty"`
}

type rpcResponse struct {
	JSONRPC string          `json:"jsonrpc"`
	ID      *int            `json:"id,omitempty"`
	Result  json.RawMessage `json:"result,omitempty"`
	Error   *rpcError       `json:"error,omitempty"`
}

type rpcError struct {
	Code    int    `json:"code"`
	Message string `json:"message"`
}

// ---------- MCP payloads ----------

type toolSpec struct {
	Name        string          `json:"name"`
	Description string          `json:"description"`
	InputSchema json.RawMessage `json:"inputSchema"`
}

type contentBlock struct {
	Type string `json:"type"`
	Text string `json:"text,omitempty"`
}

const protocolVersion = "2025-06-18"

// ---------- The server side ----------

var timeTool = toolSpec{
	Name:        "get_current_time",
	Description: "Get the current time in an IANA timezone (e.g. Asia/Tokyo).",
	InputSchema: json.RawMessage(`{"type":"object","properties":{"timezone":{"type":"string"}},"required":["timezone"]}`),
}

func callTimeTool(args json.RawMessage) (text string, isError bool) {
	var a struct {
		Timezone string `json:"timezone"`
	}
	if err := json.Unmarshal(args, &a); err != nil {
		return "ERROR: bad arguments", true
	}
	loc, err := time.LoadLocation(a.Timezone)
	if err != nil {
		return fmt.Sprintf("ERROR: unknown timezone %q", a.Timezone), true
	}
	return time.Now().In(loc).Format("Monday 2006-01-02 15:04:05 MST"), false
}

func runServer() error {
	in := bufio.NewScanner(os.Stdin)
	in.Buffer(make([]byte, 1<<20), 1<<20) // allow large messages
	out := json.NewEncoder(os.Stdout)

	for in.Scan() {
		var req rpcRequest
		if err := json.Unmarshal(in.Bytes(), &req); err != nil {
			continue
		}
		switch req.Method {
		case "initialize":
			result, _ := json.Marshal(map[string]any{
				"protocolVersion": protocolVersion,
				"capabilities":    map[string]any{"tools": map[string]any{}},
				"serverInfo":      map[string]any{"name": "go-mcp-demo", "version": "0.1.0"},
			})
			out.Encode(rpcResponse{JSONRPC: "2.0", ID: req.ID, Result: result})

		case "notifications/initialized":
			// a notification has no id and gets no reply

		case "tools/list":
			result, _ := json.Marshal(map[string]any{"tools": []toolSpec{timeTool}})
			out.Encode(rpcResponse{JSONRPC: "2.0", ID: req.ID, Result: result})

		case "tools/call":
			var p struct {
				Name      string          `json:"name"`
				Arguments json.RawMessage `json:"arguments"`
			}
			json.Unmarshal(req.Params, &p)
			var text string
			var isErr bool
			if p.Name == timeTool.Name {
				text, isErr = callTimeTool(p.Arguments)
			} else {
				text, isErr = fmt.Sprintf("ERROR: unknown tool %q", p.Name), true
			}
			result, _ := json.Marshal(map[string]any{
				"content": []contentBlock{{Type: "text", Text: text}},
				"isError": isErr,
			})
			out.Encode(rpcResponse{JSONRPC: "2.0", ID: req.ID, Result: result})

		default:
			if req.ID != nil { // only requests (with an id) get an error reply
				out.Encode(rpcResponse{JSONRPC: "2.0", ID: req.ID,
					Error: &rpcError{Code: -32601, Message: "method not found: " + req.Method}})
			}
		}
	}
	return in.Err()
}

// ---------- The client side (a reusable MCP client) ----------

type MCPClient struct {
	cmd   *exec.Cmd
	stdin io.WriteCloser
	enc   *json.Encoder
	scan  *bufio.Scanner
	id    int
}

// StartMCPClient launches an MCP server as a subprocess and connects to its
// stdio. command/args is how you start ANY MCP server (your binary, a Python
// server via "uvx ...", a Node server via "npx ...").
func StartMCPClient(command string, args ...string) (*MCPClient, error) {
	cmd := exec.Command(command, args...)
	cmd.Stderr = os.Stderr // server logs go to our stderr, never the protocol stream
	stdin, err := cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return nil, err
	}
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	scan := bufio.NewScanner(stdout)
	scan.Buffer(make([]byte, 1<<20), 1<<20)
	return &MCPClient{cmd: cmd, stdin: stdin, enc: json.NewEncoder(stdin), scan: scan}, nil
}

func (c *MCPClient) call(method string, params any) (rpcResponse, error) {
	c.id++
	id := c.id
	raw, _ := json.Marshal(params)
	if err := c.enc.Encode(rpcRequest{JSONRPC: "2.0", ID: &id, Method: method, Params: raw}); err != nil {
		return rpcResponse{}, err
	}
	if !c.scan.Scan() {
		return rpcResponse{}, fmt.Errorf("server closed the stream: %v", c.scan.Err())
	}
	var resp rpcResponse
	if err := json.Unmarshal(c.scan.Bytes(), &resp); err != nil {
		return rpcResponse{}, err
	}
	if resp.Error != nil {
		return resp, fmt.Errorf("rpc error %d: %s", resp.Error.Code, resp.Error.Message)
	}
	return resp, nil
}

func (c *MCPClient) notify(method string, params any) error {
	raw, _ := json.Marshal(params)
	return c.enc.Encode(rpcRequest{JSONRPC: "2.0", Method: method, Params: raw})
}

// Initialize performs the MCP handshake and returns a human-readable server id.
func (c *MCPClient) Initialize() (string, error) {
	resp, err := c.call("initialize", map[string]any{
		"protocolVersion": protocolVersion,
		"capabilities":    map[string]any{},
		"clientInfo":      map[string]any{"name": "go-mcp-client", "version": "0.1.0"},
	})
	if err != nil {
		return "", err
	}
	var r struct {
		ProtocolVersion string `json:"protocolVersion"`
		ServerInfo      struct {
			Name    string `json:"name"`
			Version string `json:"version"`
		} `json:"serverInfo"`
	}
	json.Unmarshal(resp.Result, &r)
	// the spec requires this notification after a successful initialize
	if err := c.notify("notifications/initialized", map[string]any{}); err != nil {
		return "", err
	}
	return fmt.Sprintf("%s v%s (protocol %s)", r.ServerInfo.Name, r.ServerInfo.Version, r.ProtocolVersion), nil
}

// ListTools asks the server what it can do.
func (c *MCPClient) ListTools() ([]toolSpec, error) {
	resp, err := c.call("tools/list", map[string]any{})
	if err != nil {
		return nil, err
	}
	var r struct {
		Tools []toolSpec `json:"tools"`
	}
	json.Unmarshal(resp.Result, &r)
	return r.Tools, nil
}

// CallTool invokes one tool and returns its text content plus the error flag.
func (c *MCPClient) CallTool(name string, args map[string]any) (string, bool, error) {
	resp, err := c.call("tools/call", map[string]any{"name": name, "arguments": args})
	if err != nil {
		return "", false, err
	}
	var r struct {
		Content []contentBlock `json:"content"`
		IsError bool           `json:"isError"`
	}
	json.Unmarshal(resp.Result, &r)
	text := ""
	if len(r.Content) > 0 {
		text = r.Content[0].Text
	}
	return text, r.IsError, nil
}

func (c *MCPClient) Close() error {
	c.stdin.Close() // EOF tells the server to exit its read loop
	return c.cmd.Wait()
}

func runClient() error {
	self, err := os.Executable()
	if err != nil {
		return err
	}
	client, err := StartMCPClient(self, "serve") // spawn ourselves as the server
	if err != nil {
		return err
	}
	defer client.Close()

	info, err := client.Initialize()
	if err != nil {
		return err
	}
	fmt.Println("connected:", info)

	toolsList, err := client.ListTools()
	if err != nil {
		return err
	}
	fmt.Print("tools advertised:")
	for _, t := range toolsList {
		fmt.Printf(" %s", t.Name)
	}
	fmt.Println()

	text, isErr, err := client.CallTool("get_current_time", map[string]any{"timezone": "Asia/Tokyo"})
	if err != nil {
		return err
	}
	fmt.Printf("tools/call get_current_time(Asia/Tokyo) -> %q (isError=%v)\n", text, isErr)
	return nil
}

func main() {
	if len(os.Args) > 1 && os.Args[1] == "serve" {
		if err := runServer(); err != nil {
			fmt.Fprintln(os.Stderr, "server:", err)
			os.Exit(1)
		}
		return
	}
	if err := runClient(); err != nil {
		fmt.Fprintln(os.Stderr, "client:", err)
		os.Exit(1)
	}
}
```

## Run It

```bash
mkdir mcp-demo && cd mcp-demo
# create go.mod and main.go from the listing above
go run .
```

Actual output (the client launched the server, handshook, listed tools, called one):

```text
connected: go-mcp-demo v0.1.0 (protocol 2025-06-18)
tools advertised: get_current_time
tools/call get_current_time(Asia/Tokyo) -> "Wednesday 2026-06-03 20:29:56 JST" (isError=false)
```

## Use It As A Real Server

The `serve` mode is a genuine MCP server. Any MCP client can launch it. Build the binary and point a client's config at it:

```bash
go build -o mcpdemo .
```

In an MCP client's server config (the shape is the same across Claude Desktop, Claude Code, Cursor — a `command` and `args`):

```json
{
  "mcpServers": {
    "go-demo": { "command": "/absolute/path/to/mcpdemo", "args": ["serve"] }
  }
}
```

Restart the client and `get_current_time` appears as a tool the model can call — with **zero** client-side glue, because the contract is the protocol, not your code. That is the entire payoff: the same server you just wrote is now usable by every MCP host on your machine.

## Bridge MCP Tools Into Your Agent

The `MCPClient` above is the missing link between this note and the agent quickstarts. An MCP tool is just a tool — so register each one into the agent's surface, with a handler that forwards to `CallTool`. This is the adapter that lets your Go agent consume *any* MCP server (a filesystem server, a GitHub server, a database server) without hand-writing a single tool:

```go
// Plugs into the tool registry from build-your-first-agent-in-go.md.
// Start any MCP server: your binary, or e.g. an off-the-shelf one via npx/uvx.
client, err := StartMCPClient("npx", "-y", "@modelcontextprotocol/server-filesystem", "/data")
if err != nil { log.Fatal(err) }
defer client.Close()
if _, err := client.Initialize(); err != nil { log.Fatal(err) }

specs, err := client.ListTools()
if err != nil { log.Fatal(err) }
for _, t := range specs {
    name := t.Name // shadow the loop variable so each closure binds its own (Go < 1.22)
    register(name, t.Description, t.InputSchema,
        func(ctx context.Context, input json.RawMessage) (string, error) {
            var args map[string]any
            if err := json.Unmarshal(input, &args); err != nil {
                return "", err
            }
            out, isErr, err := client.CallTool(name, args)
            if err != nil {
                return "", err
            }
            if isErr {
                return "", fmt.Errorf("%s", out) // surfaces as an ERROR tool_result
            }
            return out, nil
        })
}
```

Notice what this buys you: the MCP server's `inputSchema` becomes the tool's schema verbatim, and the model selects and calls these tools exactly like the in-process ones. Your agent's tool surface is now extensible by *dropping in a server*, not editing the binary. That is MCP's whole reason to exist, realized in twenty lines.

## What This Skips (On Purpose)

A real MCP integration goes further than four happy-path messages:

- **The official SDK.** `github.com/modelcontextprotocol/go-sdk` (maintained with Google) is the production path — typed tools, both transports, lifecycle handled. This note hand-rolled the wire so you can read it; reach for the SDK to ship.
- **The Streamable HTTP transport.** Stdio is for local servers the client launches. Remote servers use HTTP (with SSE for streaming) and add **auth** (OAuth). Same JSON-RPC messages, different pipe.
- **Resources and prompts.** Tools are one of three MCP primitives. `resources/*` exposes readable data (files, rows) and `prompts/*` exposes reusable prompt templates. Same request/response shape.
- **Concurrency and IDs.** This client is synchronous — one request, one response, in lockstep. A real client matches responses to requests by `id` and can have many in flight, plus cancellation (`notifications/cancelled`) and progress.
- **Pagination and capabilities.** `tools/list` can paginate via a cursor, and you should honor the capabilities the server advertised in `initialize` rather than assuming `tools` exists.
- **Untrusted output is still untrusted.** A tool result from a third-party MCP server is **external content** — wrap it for the model exactly as `guardrails.md` Wall 3 prescribes. An MCP boundary is not a trust boundary.

### Where this hands off

| Next read | What it adds on top of this doc |
| --- | --- |
| `build-your-first-agent-in-go.md` | The agent whose tool registry the bridge section plugs into. |
| `tool-use-and-function-calling.md` | The conceptual MCP section and the broader tool-surface discipline. |
| `system-design/ai-foundations/tool-surface.md` | Why a server's tool names/descriptions/schemas are load-bearing prose. |
| `system-design/ai-foundations/guardrails.md` | Why an MCP server's output must be treated as untrusted external content. |
