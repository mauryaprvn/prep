# Build Your First Agent In Go — OpenAI / Codex Edition

> The sibling of `build-your-first-agent-in-go.md`. Same agent, same harness, same two tools — pointed at the **OpenAI Chat Completions API** instead of Anthropic, so you can drive GPT and **Codex** models. Read the Anthropic note first if you have not; this one assumes it and spends its pages on *what changes when the vendor changes.* Calibrated for a backend engineer with an OpenAI API key. No ML, no framework, no third-party dependencies.

## Same Harness, Different Wire

`ai-foundations/ai-for-the-systems-engineer.md` calls the model **a vendored remote service with no SLA on output shape.** Row 8. Porting this agent from Anthropic to OpenAI is that row made literal: the *loop is identical*, the *tools are identical*, the *budget is identical* — and yet almost every byte on the wire moves. Swapping providers is writing an **adapter, not a rewrite**, and the adapter is the whole lesson here.

Ten things change between the two APIs. Memorize the shape; the rest of the doc is the corollaries.

| Concern | Anthropic Messages | OpenAI Chat Completions |
| --- | --- | --- |
| Endpoint | `/v1/messages` | `/v1/chat/completions` |
| Auth header | `x-api-key` + `anthropic-version` | `Authorization: Bearer <key>` |
| System prompt | a top-level `system` field | a `{"role":"system"}` message |
| Tool definition | flat: `name` / `description` / `input_schema` | nested: `type:"function"`, `function.{name,description,parameters}` |
| "Run a tool" signal | `stop_reason == "tool_use"` | `finish_reason == "tool_calls"` |
| Tool-call arguments | `input` is a JSON **object** | `function.arguments` is a JSON **string** (you parse it) |
| Tool result | a `tool_result` content block inside a **user** message | a separate `{"role":"tool", "tool_call_id":...}` message |
| Tool-error flag | `is_error: true` on the block | no field — put `ERROR:` in the content by convention |
| Output cap | `max_tokens` | `max_completion_tokens` |
| Usage meter | `input_tokens` / `output_tokens` | `prompt_tokens` / `completion_tokens` / `total_tokens` |

Everything below the wire — the `for` loop, the five-budget watchdog, the tool registry, the sandboxed `read_file`, errors-as-results — is **byte-for-byte the same Go** as the Anthropic note. That is the point.

## Prerequisites

- **Go 1.21 or newer** (`go version`).
- **An OpenAI API key**: `export OPENAI_API_KEY=sk-...`.
- **Optional model override**: `export OPENAI_MODEL=gpt-5-codex` (defaults to `gpt-4o`, which runs out of the box — see the Codex section).
- **Nothing else.** Standard library only, so you watch the raw wire go by.

## The Wire, For Real

Here is exactly what the program sends. Note the tool schema nested under `function` → `parameters`, the system prompt as a message, and `max_completion_tokens`:

```json
{
  "model": "gpt-4o",
  "messages": [
    { "role": "system", "content": "be concise" },
    { "role": "user", "content": "time in Tokyo?" }
  ],
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "get_current_time",
        "description": "...",
        "parameters": {
          "type": "object",
          "properties": { "timezone": { "type": "string" } },
          "required": ["timezone"]
        }
      }
    }
  ],
  "max_completion_tokens": 1024
}
```

When the model wants a tool, the choice comes back with `finish_reason: "tool_calls"` and the arguments as a **string**. To continue, you echo the assistant message back, then add one `role:"tool"` message **per tool call** — answer every `tool_call_id` or the next request is rejected:

```json
[
  {
    "role": "assistant",
    "tool_calls": [
      { "id": "call_1", "type": "function",
        "function": { "name": "get_current_time",
                      "arguments": "{\"timezone\":\"Asia/Tokyo\"}" } }
    ]
  },
  { "role": "tool", "tool_call_id": "call_1", "content": "Wednesday 23:14 JST" }
]
```

That `"arguments": "{\"timezone\":...}"` is a string with escaped quotes, not an object. Forgetting to `json.Unmarshal` it a second time is the single most common porting bug. The code below does it in `dispatch`.

## The Complete Program

Two files in a fresh directory. Identical to the Anthropic version except the wire layer.

`go.mod`:

```text
module agent

go 1.21
```

`main.go`:

```go
// Command agent is a minimal, dependency-free AI agent in Go, targeting the
// OpenAI Chat Completions API (GPT and Codex models).
//
// It talks to the API over plain HTTP (no SDK), exposes two tools, and runs the
// tool-call loop until the model is done or a budget trips.
//
//	export OPENAI_API_KEY=sk-...
//	# optional: export OPENAI_MODEL=gpt-5-codex
//	go run .
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

// ---------- Wire types: OpenAI Chat Completions shape ----------

// Tool is one entry in the surface. Note the nesting: OpenAI wraps the schema
// under "function" and tags the block "type":"function". (Anthropic is flat.)
type Tool struct {
	Type     string       `json:"type"` // always "function"
	Function ToolFunction `json:"function"`
}

type ToolFunction struct {
	Name        string          `json:"name"`
	Description string          `json:"description"`
	Parameters  json.RawMessage `json:"parameters"`
}

// Message is one turn. Role is system | user | assistant | tool.
type Message struct {
	Role       string     `json:"role"`
	Content    string     `json:"content,omitempty"`
	ToolCalls  []ToolCall `json:"tool_calls,omitempty"`   // assistant asks for tools
	ToolCallID string     `json:"tool_call_id,omitempty"` // tool answers a specific call
}

// ToolCall is one function the assistant wants run. Arguments arrives as a JSON
// STRING you must parse. (Anthropic hands you a JSON object directly.)
type ToolCall struct {
	ID       string       `json:"id"`
	Type     string       `json:"type"`
	Function FunctionCall `json:"function"`
}

type FunctionCall struct {
	Name      string `json:"name"`
	Arguments string `json:"arguments"`
}

type chatRequest struct {
	Model               string    `json:"model"`
	Messages            []Message `json:"messages"`
	Tools               []Tool    `json:"tools,omitempty"`
	MaxCompletionTokens int       `json:"max_completion_tokens,omitempty"`
}

type chatResponse struct {
	Choices []struct {
		Message      Message `json:"message"`
		FinishReason string  `json:"finish_reason"`
	} `json:"choices"`
	Usage struct {
		PromptTokens     int `json:"prompt_tokens"`
		CompletionTokens int `json:"completion_tokens"`
		TotalTokens      int `json:"total_tokens"`
	} `json:"usage"`

	Error *struct {
		Type    string `json:"type"`
		Message string `json:"message"`
	} `json:"error"`
}

// ---------- Tool registry ----------

// Handler runs a tool. Identical signature to the Anthropic version — the
// harness and the tools do not change between providers; only the wire does.
type Handler func(ctx context.Context, input json.RawMessage) (string, error)

type registeredTool struct {
	def     Tool
	handler Handler
}

var tools = map[string]registeredTool{}

func register(name, description string, params json.RawMessage, h Handler) {
	tools[name] = registeredTool{
		def: Tool{Type: "function", Function: ToolFunction{
			Name: name, Description: description, Parameters: params,
		}},
		handler: h,
	}
}

// toolDefs returns the surface in a STABLE order so the prompt prefix stays
// byte-identical across calls (prompt-cache discipline).
func toolDefs() []Tool {
	names := make([]string, 0, len(tools))
	for n := range tools {
		names = append(names, n)
	}
	sort.Strings(names)
	defs := make([]Tool, 0, len(tools))
	for _, n := range names {
		defs = append(defs, tools[n].def)
	}
	return defs
}

// ---------- Tool 1: get_current_time ----------

func init() {
	register("get_current_time",
		"Get the current wall-clock time in a given IANA timezone "+
			"(e.g. \"Europe/Paris\", \"Asia/Tokyo\", \"UTC\"). Use when the user "+
			"asks what time it is somewhere.",
		json.RawMessage(`{
  "type": "object",
  "properties": {
    "timezone": {
      "type": "string",
      "description": "IANA timezone name, e.g. America/New_York."
    }
  },
  "required": ["timezone"]
}`),
		getCurrentTime)
}

func getCurrentTime(_ context.Context, input json.RawMessage) (string, error) {
	var args struct {
		Timezone string `json:"timezone"`
	}
	if err := json.Unmarshal(input, &args); err != nil {
		return "", fmt.Errorf("bad arguments: %w", err)
	}
	loc, err := time.LoadLocation(args.Timezone)
	if err != nil {
		return "", fmt.Errorf("unknown timezone %q; try an IANA name like Europe/Paris", args.Timezone)
	}
	return time.Now().In(loc).Format("Monday 2006-01-02 15:04:05 MST"), nil
}

// ---------- Tool 2: read_file (sandboxed) ----------

const workspaceDir = "workspace"

func init() {
	register("read_file",
		"Read a UTF-8 text file from the agent's workspace directory. "+
			"Paths are relative to the workspace root. Use when the user asks about "+
			"the contents of a file. Cannot read outside the workspace.",
		json.RawMessage(`{
  "type": "object",
  "properties": {
    "path": {
      "type": "string",
      "description": "Path relative to the workspace root, e.g. notes.txt"
    }
  },
  "required": ["path"]
}`),
		readFile)
}

func readFile(_ context.Context, input json.RawMessage) (string, error) {
	var args struct {
		Path string `json:"path"`
	}
	if err := json.Unmarshal(input, &args); err != nil {
		return "", fmt.Errorf("bad arguments: %w", err)
	}

	// Layer-2 validation: the schema said "a string"; the harness decides whether
	// it is a SAFE string. Neutralize path traversal.
	clean := filepath.Clean("/" + args.Path)
	full := filepath.Join(workspaceDir, clean)
	if full != workspaceDir && !strings.HasPrefix(full, workspaceDir+string(os.PathSeparator)) {
		return "", fmt.Errorf("path %q escapes the workspace", args.Path)
	}
	data, err := os.ReadFile(full)
	if err != nil {
		return "", fmt.Errorf("cannot read %q: %w", args.Path, err)
	}
	const max = 4000
	if len(data) > max {
		return string(data[:max]) + "\n...[truncated]...", nil
	}
	return string(data), nil
}

func seedWorkspace() error {
	if err := os.MkdirAll(workspaceDir, 0o755); err != nil {
		return err
	}
	sample := filepath.Join(workspaceDir, "welcome.txt")
	if _, err := os.Stat(sample); errors.Is(err, os.ErrNotExist) {
		content := "Welcome to your first Go agent.\n" +
			"This file lives in the agent's workspace. Ask the agent to read welcome.txt.\n"
		if err := os.WriteFile(sample, []byte(content), 0o644); err != nil {
			return err
		}
	}
	return nil
}

// ---------- The model call ----------

const (
	apiURL          = "https://api.openai.com/v1/chat/completions"
	defaultModel    = "gpt-4o"
	maxOutputTokens = 1024
)

func modelName() string {
	if m := os.Getenv("OPENAI_MODEL"); m != "" {
		return m
	}
	return defaultModel
}

func callModel(ctx context.Context, apiKey string, req chatRequest) (*chatResponse, error) {
	body, err := json.Marshal(req)
	if err != nil {
		return nil, err
	}
	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, apiURL, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	httpReq.Header.Set("Authorization", "Bearer "+apiKey)
	httpReq.Header.Set("Content-Type", "application/json")

	httpResp, err := http.DefaultClient.Do(httpReq)
	if err != nil {
		return nil, err
	}
	defer httpResp.Body.Close()

	raw, err := io.ReadAll(httpResp.Body)
	if err != nil {
		return nil, err
	}

	var resp chatResponse
	if err := json.Unmarshal(raw, &resp); err != nil {
		return nil, fmt.Errorf("decode response (status %d): %w\nbody: %s", httpResp.StatusCode, err, raw)
	}
	if resp.Error != nil {
		return nil, fmt.Errorf("api error (%s): %s", resp.Error.Type, resp.Error.Message)
	}
	if httpResp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("unexpected status %d: %s", httpResp.StatusCode, raw)
	}
	if len(resp.Choices) == 0 {
		return nil, fmt.Errorf("no choices in response: %s", raw)
	}
	return &resp, nil
}

// ---------- The agent loop (the whole game) ----------

// Budget is the part of the system you own. Identical to the Anthropic version.
type Budget struct {
	MaxIterations int           // hard ceiling on model calls
	MaxTokens     int           // cumulative tokens across the task
	Deadline      time.Duration // wall-clock from task start
}

func runAgent(ctx context.Context, apiKey, system, userPrompt string, budget Budget) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, budget.Deadline)
	defer cancel()

	// OpenAI carries the system prompt as a message, not a top-level field.
	messages := []Message{
		{Role: "system", Content: system},
		{Role: "user", Content: userPrompt},
	}

	usedTokens := 0
	for i := 1; ; i++ {
		if i > budget.MaxIterations {
			return finalize(messages, "iteration cap reached"), nil
		}
		if usedTokens >= budget.MaxTokens {
			return finalize(messages, "token budget reached"), nil
		}
		if ctx.Err() != nil {
			return finalize(messages, "deadline reached"), nil
		}

		resp, err := callModel(ctx, apiKey, chatRequest{
			Model:               modelName(),
			Messages:            messages,
			Tools:               toolDefs(),
			MaxCompletionTokens: maxOutputTokens,
		})
		if err != nil {
			if ctx.Err() != nil {
				return finalize(messages, "deadline reached during call"), nil
			}
			return "", err
		}
		usedTokens += resp.Usage.TotalTokens

		choice := resp.Choices[0]
		fmt.Printf("  [iter %d] finish=%-11s tokens=%d (cum %d)\n",
			i, choice.FinishReason, resp.Usage.TotalTokens, usedTokens)

		// Echo the assistant turn verbatim (content + any tool_calls).
		messages = append(messages, choice.Message)

		if choice.FinishReason != "tool_calls" {
			// stop, length, content_filter -> the model is done.
			return choice.Message.Content, nil
		}

		// Answer EVERY tool_call_id, in order, or the next request is rejected.
		for _, tc := range choice.Message.ToolCalls {
			out, err := dispatch(ctx, tc)
			messages = append(messages, out)
			if err != nil {
				fmt.Printf("    tool %s -> ERROR: %v\n", tc.Function.Name, err)
			} else {
				fmt.Printf("    tool %s -> ok\n", tc.Function.Name)
			}
		}
	}
}

// dispatch runs one tool_call and returns a role:"tool" message. Tool errors
// come back as RESULTS (in content), not exceptions. OpenAI's tool message has
// no is_error field — the convention is to put "ERROR:" in the content.
func dispatch(ctx context.Context, tc ToolCall) (Message, error) {
	msg := Message{Role: "tool", ToolCallID: tc.ID}
	t, ok := tools[tc.Function.Name]
	if !ok {
		msg.Content = fmt.Sprintf("ERROR: unknown tool %q", tc.Function.Name)
		return msg, fmt.Errorf("unknown tool %q", tc.Function.Name)
	}
	args := tc.Function.Arguments
	if strings.TrimSpace(args) == "" {
		args = "{}" // some models send "" for a no-argument call
	}
	out, err := t.handler(ctx, json.RawMessage(args))
	if err != nil {
		msg.Content = "ERROR: " + err.Error()
		return msg, err
	}
	msg.Content = out
	return msg, nil
}

// finalize is the "fail closed, return partial" path.
func finalize(messages []Message, reason string) string {
	for i := len(messages) - 1; i >= 0; i-- {
		if messages[i].Role == "assistant" && messages[i].Content != "" {
			return fmt.Sprintf("[stopped: %s]\n%s", reason, messages[i].Content)
		}
	}
	return fmt.Sprintf("[stopped: %s — no answer produced]", reason)
}

func main() {
	apiKey := os.Getenv("OPENAI_API_KEY")
	if apiKey == "" {
		fmt.Fprintln(os.Stderr, "set OPENAI_API_KEY first: export OPENAI_API_KEY=sk-...")
		os.Exit(1)
	}
	if err := seedWorkspace(); err != nil {
		fmt.Fprintln(os.Stderr, "seed workspace:", err)
		os.Exit(1)
	}

	prompt := "What time is it in Tokyo right now, and what does welcome.txt say?"
	if len(os.Args) > 1 {
		prompt = strings.Join(os.Args[1:], " ")
	}

	system := "You are a concise assistant with tools. " +
		"Use a tool when it answers the question; otherwise answer directly. " +
		"If a tool returns an ERROR, tell the user plainly — never invent the result."

	budget := Budget{MaxIterations: 8, MaxTokens: 50_000, Deadline: 60 * time.Second}

	fmt.Printf("you: %s  (model: %s)\n", prompt, modelName())
	answer, err := runAgent(context.Background(), apiKey, system, prompt, budget)
	if err != nil {
		fmt.Fprintln(os.Stderr, "agent error:", err)
		os.Exit(1)
	}
	fmt.Printf("\nassistant: %s\n", answer)
}
```

## Run It

```bash
mkdir my-openai-agent && cd my-openai-agent
# create go.mod and main.go from the listing above
export OPENAI_API_KEY=sk-...
go run .
```

A representative transcript (times and token counts vary run to run):

```text
you: What time is it in Tokyo right now, and what does welcome.txt say?  (model: gpt-4o)
  [iter 1] finish=tool_calls tokens=712 (cum 712)
    tool get_current_time -> ok
    tool read_file -> ok
  [iter 2] finish=stop        tokens=143 (cum 855)

assistant: It's Wednesday 2026-06-03 23:14:02 JST in Tokyo, and welcome.txt
says: "Welcome to your first Go agent."
```

Same two-iteration shape as the Anthropic run, same parallel tool calls in iteration 1 — and the `finish_reason` reads `tool_calls` then `stop` where Anthropic read `tool_use` then `end_turn`. The harness did not notice the difference, because the difference is entirely in the four wire-type structs.

## Targeting Codex And Reasoning Models

`gpt-4o` is the default because it just works: it supports tools, the `system` role, and returns content immediately. To drive a **Codex** model — OpenAI's coding-optimized tier — set the env var:

```bash
export OPENAI_MODEL=gpt-5-codex   # or whatever the current Codex model id is
go run . "refactor the function in welcome.txt and explain the change"
```

Codex-family and the broader GPT-5 line are **reasoning models**, and three things follow that the architecture docs warned about (`context-window-economics.md` on the two meters; the reasoning-token gap):

1. **Reasoning burns hidden output tokens.** Before the visible answer, the model spends *reasoning tokens* that you pay for at the output rate and that count against `max_completion_tokens`. They show up in `usage.completion_tokens_details.reasoning_tokens`. If `max_completion_tokens` is too small, the model spends the whole budget thinking and returns `finish_reason:"length"` with **empty content**. Raise the cap (4k–8k+) for reasoning models — `maxOutputTokens` in the code is the knob.
2. **Use `max_completion_tokens`, never `max_tokens`.** The older `max_tokens` field is deprecated and reasoning models *reject* it. The code already uses the correct field, which is exactly why it ports across model tiers without edits.
3. **The `system` role is mostly fine, but watch older o-series.** GPT-5-era models accept `role:"system"`. Some earlier o-series reasoning models required `role:"developer"` instead. If you target one and get a role error, rename the first message's role — a one-line change in `runAgent`.

This is the reasoning-economics story made concrete: same code, but the cost meter and the output-budget math shift under you the moment you point `OPENAI_MODEL` at a thinking model. Measure `usage` per call and you will see it.

## What Changed, What Didn't

The honest accounting of the port:

| Stayed identical (the harness) | Changed (the adapter) |
| --- | --- |
| The agent loop and its control flow | The four wire-type structs |
| The five-budget watchdog + `finalize` | The endpoint, auth header, and request/response field names |
| Both tool handlers (`getCurrentTime`, `readFile`) | How tool definitions nest (`function.parameters`) |
| The sandbox / Layer-2 validation | How tool calls signal (`finish_reason`) and pass args (a string) |
| The registry and stable tool ordering | How tool results are returned (`role:"tool"` message) |
| Errors-as-results, fail-closed, truncation | The output-cap field (`max_completion_tokens`) |

Two-thirds of the file never moved. That ratio is the takeaway: **a provider migration is an adapter at the wire boundary, not a rewrite of your agent.** Build the harness once; keep the vendor-specific marshaling behind a thin seam and you can run either provider — or both, behind a router (the multi-model-routing pattern, and the forthcoming AI-F9).

## What This Skips (Same As The Sibling)

Every production gap from the Anthropic note applies here unchanged — no retries/backoff, no streaming, no prompt caching, no observability spans, read-only tools, no input/output guardrails, no persistence, in-process tools. See the *"What This Quickstart Skips"* section of `build-your-first-agent-in-go.md`; each item points at the foundation that owns it.

One OpenAI-specific note on what comes next: this uses **Chat Completions**, the stable, widely-supported surface. OpenAI's newer **Responses API** (`/v1/responses`) is the more agentic shape — server-side conversation state, built-in tools, and the native surface the Codex agent itself is built on. It is the natural upgrade once you outgrow the hand-rolled loop, the same way the official SDK is the upgrade from raw HTTP. The loop you just wrote is what it does underneath.

### Where this hands off

| Next read | What it adds on top of this doc |
| --- | --- |
| `build-your-first-agent-in-go.md` | The Anthropic sibling. The parts identical here are explained in full there. |
| `tool-use-and-function-calling.md` | Production depth on the same loop: rate limiting, spans, oversized payloads, MCP. |
| `system-design/ai-foundations/agentic-loop.md` | The architecture both editions implement — cost math, failure modes, plan-vs-react. |
| `system-design/ai-foundations/context-window-economics.md` | The two meters and why reasoning tokens change the bill on Codex/GPT-5 models. |
| `system-design/ai-foundations/tool-surface.md` | The surface-design discipline behind the two tools, provider-independent. |
