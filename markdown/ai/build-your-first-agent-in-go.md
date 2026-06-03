# Build Your First Agent In Go

> The build rung. `system-design/ai-foundations/` is the **architecture** view — why your bill explodes, why your cache breaks, why your agent runs away. The rest of `markdown/ai/` is the **integration** view in fragments. This doc is the one place the two meet a compiler: from an empty directory to a running process that loops, calls your Go code, and stops on a budget — in about fifteen minutes. Calibrated for a backend engineer who has an Anthropic API key and has never wired an agent before. No ML, no framework, no third-party dependencies.

## You Have Read The Architecture. Now Run It.

Every other AI doc in this repo hands you a mental model. `agentic-loop.md` draws the loop; `tool-surface.md` draws the tool; `context-window-economics.md` draws the buffer. None of them is a thing you can `go run`. That is deliberate — they teach you to *design and review.* But there is a gap on the far side of all that architecture, and it is the gap you felt: **you still cannot sit down and build one.**

This doc closes it. The whole agent is ~250 lines of dependency-free Go. By the end you will have a binary that does this:

```text
   you: What time is it in Tokyo, and what does welcome.txt say?
     [iter 1] model → emits TWO tool calls (get_current_time, read_file)
              harness runs both, hands the results back
     [iter 2] model → reads the results, emits a final answer, stops
   assistant: It's 23:14 JST in Tokyo, and welcome.txt says "Welcome to your first Go agent."
```

The agent is the same shape every production agent is — a loop where **the model is the scheduler and the budget is the part you own.** You are about to write the harness around it.

## What You'll Build

A command-line agent with two tools and a hard budget. Small on purpose; every line maps to a foundation you have already read.

| Piece | What it demonstrates | Foundation it makes concrete |
| --- | --- | --- |
| The HTTP call to `/v1/messages` | The model is a vendored remote service | spine, Row 8 |
| `Tool` structs with JSON schemas | The tool surface the model reads every call | `tool-surface.md` (AI-F3) |
| The `for` loop over `stop_reason` | The agentic loop — round trips become a task | `agentic-loop.md` (AI-F4) |
| Errors returned as `tool_result` | Tool failures are data the model recovers from, not exceptions | `tool-use-and-function-calling.md` |
| The `Budget` watchdog | The five budgets; fail closed, return partial | `agentic-loop.md` |
| The `read_file` sandbox | Schema constrains, the harness enforces (Layer-2 validation) | `tool-surface.md` |

## Prerequisites

- **Go 1.21 or newer.** `go version` to check.
- **An Anthropic API key.** Create one in the console, then `export ANTHROPIC_API_KEY=sk-ant-...`.
- **Nothing else.** No SDK, no framework. The program imports only the Go standard library.

That last choice is pedagogical, not stylistic. The official `anthropic-sdk-go` is what you would reach for in production — it gives you typed params, retries, and streaming for free. But it also *hides the wire*, and the wire is exactly what `tool-surface.md` and `agentic-loop.md` spent pages describing in the abstract. For one read-through, talk to the raw API so you can watch `tool_use` and `tool_result` go by with your own eyes. Swap in the SDK the moment you ship.

## The Shape Of One Call

Before the loop, the atom. A single request to the Messages API carries four things that matter: the **model**, a **max_tokens** output reservation, the **tools** you expose, and the **messages** so far. Here is a real request, serialized exactly as the program sends it:

```json
{
  "model": "claude-sonnet-4-6",
  "max_tokens": 1024,
  "system": "be concise",
  "tools": [
    {
      "name": "get_current_time",
      "description": "...",
      "input_schema": {
        "type": "object",
        "properties": { "timezone": { "type": "string" } },
        "required": ["timezone"]
      }
    }
  ],
  "messages": [
    { "role": "user", "content": [ { "type": "text", "text": "time in Tokyo?" } ] }
  ]
}
```

The response comes back as an array of **content blocks** plus a **stop_reason** and a **usage** meter:

```json
{
  "content": [
    { "type": "text", "text": "Let me check." },
    { "type": "tool_use", "id": "toolu_01", "name": "get_current_time",
      "input": { "timezone": "Asia/Tokyo" } }
  ],
  "stop_reason": "tool_use",
  "usage": { "input_tokens": 612, "output_tokens": 40 }
}
```

Read `stop_reason` first. It is the branch the whole loop turns on:

- `tool_use` — the model wants you to run one or more tools and call it back.
- `end_turn` — the model is done talking. Return its text to the user.
- `max_tokens` / `stop_sequence` — the model was cut off. Also a stop.

That `usage` block is the two meters from `context-window-economics.md`, reported per call. Sum it across the loop and you have the task's bill.

## The Loop Is The Whole Game

When `stop_reason` is `tool_use`, you do four things, then go around again:

```text
   ┌──────────────────────────────────────────────────────────┐
   │  1. assemble: system + tools + full message history      │
   │  2. call the model                                       │
   │  3. branch on stop_reason:                               │
   │        end_turn  → return the text. DONE.               │
   │        tool_use  → run each tool, append tool_results   │
   │  4. loop — back to (1) with the new turns appended       │
   └──────────────────────────────────────────────────────────┘
              ▲                                    │
              └───────────  budget ok?  ───────────┘
                       (else: stop, return partial)
```

The thing that makes step 4 work is that you feed the model's own previous turn *back to it verbatim*, then add the tool results as a new user turn. Here is exactly what the next request's `messages` look like after the `tool_use` response above — the assistant turn echoed back, followed by the `tool_result`:

```json
[
  {
    "role": "assistant",
    "content": [
      { "type": "text", "text": "Let me check." },
      { "type": "tool_use", "id": "toolu_01", "name": "get_current_time",
        "input": { "timezone": "Asia/Tokyo" } }
    ]
  },
  {
    "role": "user",
    "content": [
      { "type": "tool_result", "tool_use_id": "toolu_01",
        "content": "Wednesday 23:14 JST" }
    ]
  }
]
```

The `tool_use_id` is the join key — it tells the model *which* call this result answers. Every iteration the `messages` array grows by two turns, which is the linear-history growth that `agentic-loop.md` showed compounding into a quadratic bill. You will watch it happen in the `usage` numbers.

## The Code, Part By Part

The program is one file. Walk it in five pieces; the complete listing is in the next section.

### 1 — The wire types

Plain structs that marshal to the JSON above. The one trick: a message's `content` is *polymorphic* — text, `tool_use`, and `tool_result` blocks share one struct, tagged by `Type`, with `omitempty` so each block only carries its own fields.

```go
type Tool struct {
	Name        string          `json:"name"`
	Description string          `json:"description"`
	InputSchema json.RawMessage `json:"input_schema"`
}

type ContentBlock struct {
	Type string `json:"type"`

	// type == "text"
	Text string `json:"text,omitempty"`

	// type == "tool_use" (assistant asks us to run a tool)
	ID    string          `json:"id,omitempty"`
	Name  string          `json:"name,omitempty"`
	Input json.RawMessage `json:"input,omitempty"`

	// type == "tool_result" (we hand a tool's output back)
	ToolUseID string `json:"tool_use_id,omitempty"`
	Content   string `json:"content,omitempty"`
	IsError   bool   `json:"is_error,omitempty"`
}
```

`InputSchema` is a `json.RawMessage` so your hand-written JSON schema embeds as a real object, not a quoted string.

### 2 — The tool registry

A tool is a definition (what the model sees) plus a handler (what your code runs). Registration puts both in a map.

```go
type Handler func(ctx context.Context, input json.RawMessage) (string, error)

var tools = map[string]registeredTool{}

func register(def Tool, h Handler) { tools[def.Name] = registeredTool{def: def, handler: h} }

// toolDefs returns the surface in a STABLE order. Deterministic ordering keeps
// the prompt prefix byte-identical across calls, which is what the prompt cache
// is keyed on (see ai-foundations/prompt-cache.md).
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
```

That `sort` is not cosmetic. Go map iteration is randomized; serialize your tools straight from a map and the surface bytes reshuffle between runs, silently killing your prompt-cache hit rate on every deploy. `prompt-cache.md` calls this out by name — here is the one line that prevents it.

### 3 — Two tools

`get_current_time` is a clean read: parse args, do the work, return a string. Note the **error path** — an unknown timezone comes back as a normal error, which the harness will turn into a `tool_result` the model can read and retry.

```go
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
```

`read_file` is where the foundations earn their keep. The schema says the argument is "a string." The schema cannot say it is a *safe* string. The model — or a prompt injection riding in through it — can ask for `../../etc/passwd`, and that request is schema-valid. So the **harness enforces the meaning** the schema only gestured at: anchor the path at root, `Clean` away the `..`, and refuse anything that escapes the workspace. This is Layer-2 validation from `tool-surface.md`, in eight lines.

```go
func readFile(_ context.Context, input json.RawMessage) (string, error) {
	var args struct {
		Path string `json:"path"`
	}
	if err := json.Unmarshal(input, &args); err != nil {
		return "", fmt.Errorf("bad arguments: %w", err)
	}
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
```

The truncation at the bottom is the *oversized payload* lever from `agentic-loop.md`: a tool that returns a whole 50 KB file dumps it into every later iteration's input. Cap it.

### 4 — The model call

Marshal, POST with the three required headers, decode, surface API errors. No retries, no streaming — deliberately (see the gaps section).

```go
func callModel(ctx context.Context, apiKey string, req apiRequest) (*apiResponse, error) {
	body, _ := json.Marshal(req)
	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, apiURL, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	httpReq.Header.Set("x-api-key", apiKey)
	httpReq.Header.Set("anthropic-version", apiVersion)
	httpReq.Header.Set("content-type", "application/json")
	httpResp, err := http.DefaultClient.Do(httpReq)
	if err != nil {
		return nil, err
	}
	defer httpResp.Body.Close()
	raw, _ := io.ReadAll(httpResp.Body)
	var resp apiResponse
	if err := json.Unmarshal(raw, &resp); err != nil {
		return nil, fmt.Errorf("decode response (status %d): %w\nbody: %s", httpResp.StatusCode, err, raw)
	}
	if resp.Error != nil {
		return nil, fmt.Errorf("api error (%s): %s", resp.Error.Type, resp.Error.Message)
	}
	return &resp, nil
}
```

### 5 — The loop and its budget

The `Budget` is the part you own. The model controls exactly one of the five budgets — when it emits `end_turn`. You enforce the other four. The watchdog checks them *before* spending another call, and when one trips it **fails closed and returns whatever the model has produced so far** instead of a bare error.

```go
type Budget struct {
	MaxIterations int           // hard ceiling on model calls
	MaxTokens     int           // cumulative input+output across the task
	Deadline      time.Duration // wall-clock from task start
}

func runAgent(ctx context.Context, apiKey, system, userPrompt string, budget Budget) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, budget.Deadline)
	defer cancel()

	messages := []Message{{Role: "user", Content: []ContentBlock{{Type: "text", Text: userPrompt}}}}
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

		resp, err := callModel(ctx, apiKey, apiRequest{
			Model: defaultModel, MaxTokens: maxOutputTokens,
			System: system, Tools: toolDefs(), Messages: messages,
		})
		if err != nil {
			if ctx.Err() != nil {
				return finalize(messages, "deadline reached during call"), nil
			}
			return "", err
		}
		usedTokens += resp.Usage.InputTokens + resp.Usage.OutputTokens

		messages = append(messages, Message{Role: "assistant", Content: resp.Content})
		if resp.StopReason != "tool_use" {
			return collectText(resp.Content), nil // the model is done
		}

		var results []ContentBlock
		for _, block := range resp.Content {
			if block.Type != "tool_use" {
				continue
			}
			out, _ := dispatch(ctx, block)
			results = append(results, out)
		}
		messages = append(messages, Message{Role: "user", Content: results})
	}
}
```

`dispatch` is where a tool error becomes a *result*, not a panic — the model reads `ERROR: ...` on the next turn and decides what to do, exactly as `tool-use-and-function-calling.md` prescribes.

## The Complete Program

Two files. Make a fresh directory (not inside this notes repo), drop these in, and run.

`go.mod`:

```text
module agent

go 1.21
```

`main.go`:

```go
// Command agent is a minimal, dependency-free AI agent in Go.
//
// It talks to the Anthropic Messages API over plain HTTP (no SDK), exposes two
// tools, and runs the tool-use loop until the model is done or a budget trips.
//
//	export ANTHROPIC_API_KEY=sk-ant-...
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

// ---------- Wire types: exactly what goes on the /v1/messages wire ----------

// Tool is one entry in the surface the model sees on every call.
type Tool struct {
	Name        string          `json:"name"`
	Description string          `json:"description"`
	InputSchema json.RawMessage `json:"input_schema"`
}

// ContentBlock is one piece of a message. The API is polymorphic: a single
// message's content is an array of these, each tagged by Type.
type ContentBlock struct {
	Type string `json:"type"`

	// type == "text"
	Text string `json:"text,omitempty"`

	// type == "tool_use" (assistant asks us to run a tool)
	ID    string          `json:"id,omitempty"`
	Name  string          `json:"name,omitempty"`
	Input json.RawMessage `json:"input,omitempty"`

	// type == "tool_result" (we hand a tool's output back)
	ToolUseID string `json:"tool_use_id,omitempty"`
	Content   string `json:"content,omitempty"`
	IsError   bool   `json:"is_error,omitempty"`
}

// Message is one turn. Role is "user" or "assistant".
type Message struct {
	Role    string         `json:"role"`
	Content []ContentBlock `json:"content"`
}

type apiRequest struct {
	Model     string    `json:"model"`
	MaxTokens int       `json:"max_tokens"`
	System    string    `json:"system,omitempty"`
	Tools     []Tool    `json:"tools,omitempty"`
	Messages  []Message `json:"messages"`
}

type apiResponse struct {
	Content    []ContentBlock `json:"content"`
	StopReason string         `json:"stop_reason"`
	Usage      struct {
		InputTokens  int `json:"input_tokens"`
		OutputTokens int `json:"output_tokens"`
	} `json:"usage"`

	// populated only on an API error
	Type  string `json:"type"`
	Error *struct {
		Type    string `json:"type"`
		Message string `json:"message"`
	} `json:"error"`
}

// ---------- Tool registry ----------

// Handler runs a tool. It receives the raw JSON the model produced for the
// tool's arguments and returns a string the model will read next.
type Handler func(ctx context.Context, input json.RawMessage) (string, error)

type registeredTool struct {
	def     Tool
	handler Handler
}

var tools = map[string]registeredTool{}

func register(def Tool, h Handler) {
	tools[def.Name] = registeredTool{def: def, handler: h}
}

// toolDefs returns the surface in a STABLE order. Deterministic ordering keeps
// the prompt prefix byte-identical across calls, which is what the prompt cache
// is keyed on (see ai-foundations/prompt-cache.md).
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
	register(Tool{
		Name: "get_current_time",
		Description: "Get the current wall-clock time in a given IANA timezone " +
			"(e.g. \"Europe/Paris\", \"Asia/Tokyo\", \"UTC\"). Use when the user " +
			"asks what time it is somewhere.",
		InputSchema: json.RawMessage(`{
  "type": "object",
  "properties": {
    "timezone": {
      "type": "string",
      "description": "IANA timezone name, e.g. America/New_York."
    }
  },
  "required": ["timezone"]
}`),
	}, getCurrentTime)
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
		// Surface a clear, actionable error. The model reads this and adapts.
		return "", fmt.Errorf("unknown timezone %q; try an IANA name like Europe/Paris", args.Timezone)
	}
	return time.Now().In(loc).Format("Monday 2006-01-02 15:04:05 MST"), nil
}

// ---------- Tool 2: read_file (sandboxed) ----------

const workspaceDir = "workspace"

func init() {
	register(Tool{
		Name: "read_file",
		Description: "Read a UTF-8 text file from the agent's workspace directory. " +
			"Paths are relative to the workspace root. Use when the user asks about " +
			"the contents of a file. Cannot read outside the workspace.",
		InputSchema: json.RawMessage(`{
  "type": "object",
  "properties": {
    "path": {
      "type": "string",
      "description": "Path relative to the workspace root, e.g. notes.txt"
    }
  },
  "required": ["path"]
}`),
	}, readFile)
}

func readFile(_ context.Context, input json.RawMessage) (string, error) {
	var args struct {
		Path string `json:"path"`
	}
	if err := json.Unmarshal(input, &args); err != nil {
		return "", fmt.Errorf("bad arguments: %w", err)
	}

	// Layer-2 validation (ai-foundations/tool-surface.md): the schema said "a
	// string"; the harness decides whether it is a SAFE string. Neutralize path
	// traversal by anchoring at root and Clean-ing away any "..".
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
		// Oversized tool payloads compound in every later iteration's input.
		// Truncate loudly rather than blow the budget (ai-foundations/agentic-loop.md).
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
	apiURL          = "https://api.anthropic.com/v1/messages"
	apiVersion      = "2023-06-01"
	defaultModel    = "claude-sonnet-4-6"
	maxOutputTokens = 1024
)

func callModel(ctx context.Context, apiKey string, req apiRequest) (*apiResponse, error) {
	body, err := json.Marshal(req)
	if err != nil {
		return nil, err
	}
	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, apiURL, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	httpReq.Header.Set("x-api-key", apiKey)
	httpReq.Header.Set("anthropic-version", apiVersion)
	httpReq.Header.Set("content-type", "application/json")

	httpResp, err := http.DefaultClient.Do(httpReq)
	if err != nil {
		return nil, err
	}
	defer httpResp.Body.Close()

	raw, err := io.ReadAll(httpResp.Body)
	if err != nil {
		return nil, err
	}

	var resp apiResponse
	if err := json.Unmarshal(raw, &resp); err != nil {
		return nil, fmt.Errorf("decode response (status %d): %w\nbody: %s", httpResp.StatusCode, err, raw)
	}
	if resp.Error != nil {
		return nil, fmt.Errorf("api error (%s): %s", resp.Error.Type, resp.Error.Message)
	}
	if httpResp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("unexpected status %d: %s", httpResp.StatusCode, raw)
	}
	return &resp, nil
}

// ---------- The agent loop (the whole game) ----------

// Budget is the part of the system you own. The model decides when IT stops
// (the model-signal budget); you enforce the other four (ai-foundations/agentic-loop.md).
type Budget struct {
	MaxIterations int           // hard ceiling on model calls
	MaxTokens     int           // cumulative input+output across the task
	Deadline      time.Duration // wall-clock from task start
}

func runAgent(ctx context.Context, apiKey, system, userPrompt string, budget Budget) (string, error) {
	ctx, cancel := context.WithTimeout(ctx, budget.Deadline)
	defer cancel()

	messages := []Message{
		{Role: "user", Content: []ContentBlock{{Type: "text", Text: userPrompt}}},
	}

	usedTokens := 0
	for i := 1; ; i++ {
		// Watchdog: check every non-model budget BEFORE spending another call.
		if i > budget.MaxIterations {
			return finalize(messages, "iteration cap reached"), nil
		}
		if usedTokens >= budget.MaxTokens {
			return finalize(messages, "token budget reached"), nil
		}
		if ctx.Err() != nil {
			return finalize(messages, "deadline reached"), nil
		}

		resp, err := callModel(ctx, apiKey, apiRequest{
			Model:     defaultModel,
			MaxTokens: maxOutputTokens,
			System:    system,
			Tools:     toolDefs(),
			Messages:  messages,
		})
		if err != nil {
			if ctx.Err() != nil {
				return finalize(messages, "deadline reached during call"), nil
			}
			return "", err
		}
		usedTokens += resp.Usage.InputTokens + resp.Usage.OutputTokens

		fmt.Printf("  [iter %d] stop=%-9s tokens=%d (cum %d)\n",
			i, resp.StopReason, resp.Usage.InputTokens+resp.Usage.OutputTokens, usedTokens)

		// Record the assistant turn verbatim so the next call has full history.
		messages = append(messages, Message{Role: "assistant", Content: resp.Content})

		if resp.StopReason != "tool_use" {
			// end_turn, max_tokens, stop_sequence -> the model is done.
			return collectText(resp.Content), nil
		}

		// The model asked for one or more tools. Run each; gather tool_results.
		var results []ContentBlock
		for _, block := range resp.Content {
			if block.Type != "tool_use" {
				continue
			}
			out, err := dispatch(ctx, block)
			results = append(results, out)
			if err != nil {
				fmt.Printf("    tool %s -> ERROR: %v\n", block.Name, err)
			} else {
				fmt.Printf("    tool %s -> ok\n", block.Name)
			}
		}
		// Tool results go back as a single user turn.
		messages = append(messages, Message{Role: "user", Content: results})
	}
}

// dispatch runs one tool_use block and returns a tool_result block. Tool errors
// come back as RESULTS, not exceptions: the model reads the error and recovers.
func dispatch(ctx context.Context, block ContentBlock) (ContentBlock, error) {
	result := ContentBlock{Type: "tool_result", ToolUseID: block.ID}
	t, ok := tools[block.Name]
	if !ok {
		result.Content = fmt.Sprintf("ERROR: unknown tool %q", block.Name)
		result.IsError = true
		return result, fmt.Errorf("unknown tool %q", block.Name)
	}
	out, err := t.handler(ctx, block.Input)
	if err != nil {
		result.Content = "ERROR: " + err.Error()
		result.IsError = true
		return result, err
	}
	result.Content = out
	return result, nil
}

func collectText(blocks []ContentBlock) string {
	var b strings.Builder
	for _, blk := range blocks {
		if blk.Type == "text" {
			b.WriteString(blk.Text)
		}
	}
	return b.String()
}

// finalize is the "fail closed, return partial" path: a budget tripped, so hand
// back the best text the model produced so far instead of a bare error.
func finalize(messages []Message, reason string) string {
	for i := len(messages) - 1; i >= 0; i-- {
		if messages[i].Role != "assistant" {
			continue
		}
		if txt := collectText(messages[i].Content); txt != "" {
			return fmt.Sprintf("[stopped: %s]\n%s", reason, txt)
		}
	}
	return fmt.Sprintf("[stopped: %s — no answer produced]", reason)
}

func main() {
	apiKey := os.Getenv("ANTHROPIC_API_KEY")
	if apiKey == "" {
		fmt.Fprintln(os.Stderr, "set ANTHROPIC_API_KEY first: export ANTHROPIC_API_KEY=sk-ant-...")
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

	fmt.Printf("you: %s\n", prompt)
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
mkdir my-agent && cd my-agent
# create go.mod and main.go from the listing above
export ANTHROPIC_API_KEY=sk-ant-...
go run .
```

A representative transcript (the exact times and token counts vary run to run):

```text
you: What time is it in Tokyo right now, and what does welcome.txt say?
  [iter 1] stop=tool_use  tokens=648 (cum 648)
    tool get_current_time -> ok
    tool read_file -> ok
  [iter 2] stop=end_turn  tokens=121 (cum 769)

assistant: It's Wednesday 2026-06-03 23:14:02 JST in Tokyo, and welcome.txt
says: "Welcome to your first Go agent. This file lives in the agent's
workspace. Ask the agent to read welcome.txt."
```

Two things to notice in that trace. First, **iteration 1 ran two tools** — the model emitted both `tool_use` blocks in a single response, and the loop ran both before continuing. That is the parallel-tool-call latency lever from `agentic-loop.md`, and you got it for free because the loop collects *every* `tool_use` block in the response, not just the first. Second, the whole task cost **769 tokens** — call it a twentieth of a cent on a workhorse-tier model. Watch that `cum` number climb if you ask a harder question, and you are watching the cost curve from `agentic-loop.md` draw itself.

Try a few more:

```bash
go run . "what's the time in UTC and in Asia/Kolkata?"
go run . "read the file at ../../../etc/passwd"   # watch Layer-2 validation refuse it
go run . "what is 17 * 23?"                        # no tool fits — the model just answers
```

The third one is the lesson from `agentic-loop.md`'s closer: not every task needs a tool. The model answers arithmetic directly, `stop_reason` is `end_turn` on iteration 1, and the loop exits without ever touching your surface. *If a flowchart would work, the agent doesn't fire.*

## What Just Happened, Mapped To The Foundations

Every mechanic in those 250 lines is a foundation made executable:

| In the code | The foundation it realizes |
| --- | --- |
| `usage.input_tokens` / `output_tokens` summed per call | The two meters — `context-window-economics.md` (AI-F1) |
| `messages` growing by two turns per iteration | Linear history growth → quadratic bill — `agentic-loop.md` (AI-F4) |
| `Tool` structs, descriptions, `input_schema` | The tool surface the model routes on — `tool-surface.md` (AI-F3) |
| `toolDefs()` sorting by name | Prefix stability for the cache — `prompt-cache.md` (AI-F7) |
| The `read_file` path guard | Schema constrains, harness enforces — `tool-surface.md` |
| `dispatch` returning `IsError` results | Errors as tool results — `tool-use-and-function-calling.md` |
| The `Budget` watchdog + `finalize` | Five budgets, fail closed — `agentic-loop.md` |
| `for ... range resp.Content` over tool_use blocks | Parallel tool calls — `agentic-loop.md` |

## What This Quickstart Skips (On Purpose)

A demo that fits on two screens is not a production system. Each gap below is a deliberate omission with a pointer to the doc that owns it. This list is the difference between *"it ran on my laptop"* and *"it serves a million requests a day."*

- **No SDK.** Production uses the official `anthropic-sdk-go` for typed params, automatic retries, and streaming. Raw HTTP was the teaching choice; it is not the shipping choice.
- **No retries or backoff.** A `429` or `529` or a dropped connection kills the task. Backoff belongs in `callModel`, inside one iteration, so the model never sees the flake — `tool-use-and-function-calling.md` and `agentic-loop.md` (tool-failure spirals).
- **No streaming.** The program blocks until each full response arrives. Streaming cuts time-to-first-token, the latency lever from `agentic-loop.md`.
- **No prompt caching.** Every iteration re-ships the system prompt and the whole tool surface at full price. Mark them with `cache_control` and the steady-state input bill drops ~10× on a hot path — `prompt-cache.md`.
- **No observability.** A production loop emits a span per tool call (name, args, result, latency) and tracks iteration-count and budget-trip distributions. The trace, not the call, is the unit — `tool-use-and-function-calling.md` ("tool calls are spans"), and the forthcoming AI-F8.
- **Read tools only.** Both tools are safe reads. The moment you add a *write* — refund, delete, email — it goes behind the propose-confirm-execute split with Layer-3 intent validation, never a direct execute. `tool-surface.md` is unambiguous: the model may *propose* anything; it may *execute* only what is bounded, reversible, or auditable.
- **No real guardrails.** There is no scope check or injection classifier on the way in. And note the sharp edge: `read_file`'s output is **external content** — a file an attacker could have written. In production it gets wrapped in an `<external_content>` envelope before re-entering the loop, or it is a context-poisoning vector. That is Wall 3 from `guardrails.md`.
- **No memory.** History lives in a slice and dies with the process. Cross-session memory is the hierarchical-memory machinery from `context-window-economics.md` and its companion doc.
- **Tools are hardcoded in-process.** To expose them to *other* clients — Claude Desktop, an IDE, a teammate's agent — you publish them as an **MCP** server and the tool surface becomes a portable network protocol. `tool-use-and-function-calling.md` has the MCP section.

## The Staff Bar

What separates this toy from a system you would put on call:

1. **The loop is trivial; the harness is everything.** Termination, budgets, validation, sanitization, retries, observability — all of it is code *around* the model, not prompts *to* it. Prompts pull; code enforces.
2. **The budget is the part you own.** The model owns one stop condition. You own four. Set all of them, fail closed, return partial.
3. **Every tool is an attack surface and a cost line.** Validate meaning, not just shape. Truncate payloads. Treat any externally-writable output as untrusted.
4. **The wire is the spec.** `stop_reason`, content blocks, `tool_use_id`, `usage` — once you can read the raw exchange, every framework is just sugar over it, and every bug is one you can trace.

You came in unable to build one. You leave with a process that loops, calls your code, defends its own budget, and refuses a path-traversal — and with every line tied to the architecture you already understood. The frameworks are faster; this is what they are doing underneath.

### Where this hands off

| Next read | What it adds on top of this doc |
| --- | --- |
| `build-your-first-agent-in-go-openai.md` | The same agent against the OpenAI API (GPT & Codex) — same harness, different wire. |
| `tool-use-and-function-calling.md` | The same loop with production depth: parallel calls, rate limiting, spans, oversized payloads, MCP. |
| `prompting-as-an-api-contract.md` | The system prompt and structured outputs as a contract you version and test. |
| `rag-retrieval-augmented-generation.md` | Add a `search` tool whose body is a real retrieval pipeline. |
| `system-design/ai-foundations/agentic-loop.md` | The architecture this code implements — cost math, failure modes, plan-vs-react. |
| `system-design/ai-foundations/tool-surface.md` | The surface-design discipline behind the two tools you just wrote. |
| `system-design/ai-foundations/guardrails.md` | The three walls this quickstart left out, including the envelope `read_file` needs. |
