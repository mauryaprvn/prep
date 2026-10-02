# 05. Build a bounded agent loop in Go

The [one-tool lesson](04-call-one-tool.md) used a fixed exchange: ask the model, run one read, ask again, stop. That is useful for learning the wire format. An agent loop adds a decision after every model response. The model may ask for another read or return an answer; Go decides whether either path is acceptable.

This lab uses the same saved pod events and adds a small saved runbook. A typical run is three model steps: read `payments/checkout-1` events, read the `BackOff` runbook, then suggest a diagnostic check. The model can choose a shorter path, but it cannot run indefinitely.

The runnable files are [client.go](assets/bounded-agent-loop/lab/client.go), [tool.go](assets/bounded-agent-loop/lab/tool.go), [main.go](assets/bounded-agent-loop/lab/main.go), [client_test.go](assets/bounded-agent-loop/lab/client_test.go), and [go.mod](assets/bounded-agent-loop/lab/go.mod). They use Go 1.22 or newer and only the standard library. The tests use an in-memory HTTP transport and need no API key.

## One response can be a read request or an answer

![Go holds conversation history, checks a model tool call, and returns the tool result for another bounded model step](assets/bounded-agent-loop/agent-loop.svg)

The first request offers `get_pod_events` and `get_runbook` with `tool_choice: "auto"`. The model can call either tool or answer. `parallel_tool_calls: false` limits a response to zero or one function call; Go still checks the returned items. `tool_choice` and `parallel_tool_calls` are [OpenAI API fields](https://developers.openai.com/api/docs/guides/function-calling); the two function names are ours. The [previous lesson's ownership table](04-call-one-tool.md#the-api-defines-the-envelope-the-application-defines-the-tool) separates these choices.

| Model response | Go action |
| --- | --- |
| `get_pod_events(payments, checkout-1)` | Validate caller scope, read at most five saved events, add the result to history. |
| `get_runbook(BackOff)` | Read a bounded saved excerpt, add the result to history. |
| Final text after an event read | Return the text and trace. |
| Final text before an event read | Return `ErrNeedEvidence`; the prompt alone cannot enforce grounding. |
| Another tool call after a budget is spent | Stop before executing that call. |

The response is not guaranteed to follow this table. The program checks status, call count, `call_id`, tool name, arguments, scope, and budgets before doing a read.

This is the response split inside `Runner.Run`. `body` is the decoded model response. The code keeps a text answer only when no function call is present, and skips an intermediate commentary message:

```go
var calls []outputItem
var texts []string
for _, raw := range body.Output {
    var item outputItem
    if err := json.Unmarshal(raw, &item); err != nil {
        return result, fmt.Errorf("decode output item: %w", err)
    }
    if item.Type == "function_call" {
        calls = append(calls, item)
    }
    if item.Type == "message" && item.Role == "assistant" &&
        (item.Phase == "" || item.Phase == "final_answer") {
        for _, content := range item.Content {
            if content.Type == "refusal" {
                return result, fmt.Errorf("model refused: %s", content.Refusal)
            }
            if content.Type == "output_text" && strings.TrimSpace(content.Text) != "" {
                texts = append(texts, content.Text)
            }
        }
    }
}
if len(calls) > 1 {
    return result, fmt.Errorf("expected at most one tool call, got %d", len(calls))
}
```

## Go keeps the conversation state

The previous lesson used `previous_response_id` to chain two requests. Here, Go holds the input history so you can see exactly what the next request contains. The response decoder keeps every output item as `json.RawMessage`:

```go
type responseBody struct {
    ID     string            `json:"id"`
    Status string            `json:"status"`
    Output []json.RawMessage `json:"output"`
}
```

`Runner.Run` starts history with one user item. The real function checks the marshal error before continuing:

```go
userItem, err := json.Marshal(map[string]string{
    "role": "user",
    "content": "What do the saved events show for payments/checkout-1?",
})
if err != nil {
    return result, fmt.Errorf("encode user input: %w", err)
}
history := []json.RawMessage{userItem}
```

The runnable code builds that question from the caller's namespace and pod. After a tool call, it appends **all** model output items, then a `function_call_output` with the same `call_id`:

```go
type responseRequest struct {
    Model             string            `json:"model"`
    Instructions      string            `json:"instructions"`
    Input             []json.RawMessage `json:"input"`
    Tools             []functionTool    `json:"tools"`
    ToolChoice        string            `json:"tool_choice"`
    ParallelToolCalls bool              `json:"parallel_tool_calls"`
    Store             bool              `json:"store"`
}
```

Inside the bounded `for` loop, Go sends that shape with the current history:

```go
body, requestID, duration, err := r.Client.createResponse(ctx, responseRequest{
    Model: r.Client.Model, Instructions: instructions, Input: history,
    Tools: availableTools(), ToolChoice: "auto",
    ParallelToolCalls: false, Store: false,
})
```

The client records `requestID` and `duration` in the trace and returns `err` if the HTTP exchange fails. After a validated tool read, it extends the next request's `history`:

```go
// Inside Runner.Run, after validating and executing one call:
history = append(history, body.Output...)
toolItem, err := json.Marshal(functionCallOutput{
    Type: "function_call_output",
    CallID: call.CallID,
    Output: string(toolJSON),
})
if err != nil {
    return result, fmt.Errorf("encode tool result item: %w", err)
}
history = append(history, toolItem)
```

Replaying the complete `output` array matters: it may include reasoning items or message metadata as well as a function call. Reconstructing only the call's name and arguments can silently drop context. This manual-history pattern is documented in the [function-calling](https://developers.openai.com/api/docs/guides/function-calling) and [conversation-state](https://developers.openai.com/api/docs/guides/conversation-state) guides. The client also ignores assistant messages marked `phase: "commentary"` when looking for a final answer; the [reasoning guide](https://developers.openai.com/api/docs/guides/reasoning) distinguishes commentary from `final_answer`. Each request repeats `instructions` and sets `store: false`. The client caps accumulated history at 256 KiB; otherwise a long exchange would keep growing.

> [!NOTE]
> Manual history makes state visible and testable in Go. It also resends earlier items on each request, so later steps can cost more tokens. The lab does not implement conversation compaction.

## The loop checks a budget before each tool read

`Runner` has two budgets: four model steps and two tool calls by default. The caller also supplies a `context.Context`; `main.go` gives the whole run 60 seconds. These limits cover different things. A deadline stops waiting, a model-step limit caps API exchanges, and a tool-call limit caps reads.

The loop carries five pieces of state:

| Go value | What changes it |
| --- | --- |
| `history` | Add every model output item and each validated tool result. |
| `step` | Counts model requests in the `for` loop, starting at one. |
| `result.ToolCalls` | Increase only after a tool executes. |
| `seenCalls` | Record a validated call signature after execution. |
| `readEvents` | Become true after `get_pod_events` succeeds. |

The core branch in `Runner.Run` follows this order. The surrounding function builds the HTTP request and parses output items; this excerpt shows the decision that turns a fixed exchange into a loop:

```go
if len(calls) == 0 {
    if len(texts) == 0 {
        return result, fmt.Errorf("completed response has no answer or tool call")
    }
    if !readEvents {
        return result, ErrNeedEvidence
    }
    result.Answer = strings.Join(texts, "\n")
    return result, nil
}

if step == maxSteps {
    return result, ErrStepLimit // No model step remains to use the tool result.
}
if result.ToolCalls == maxCalls {
    return result, ErrToolLimit
}
```

The final-step check comes **before** the tool executes. A read on the last step would produce an observation the model has no chance to use. The loop also rejects a second function call in one response, even though parallel calls were disabled in the request.

## Validate, detect repetition, then execute

The previous lesson checked namespace and pod before reading saved events. This lab keeps that boundary and adds a repeated-call check. `validateCall` parses strict JSON, rejects extra fields, checks the event request against the caller's scope, and creates a canonical signature from the validated arguments. The loop then checks that signature before `Store.Execute`:

```go
// The event branch of validateCall, before building its signature:
args, err := decodeArguments[eventArguments](raw)
if err != nil {
    return validatedCall{}, err
}
if args.Namespace == "" || args.Pod == "" {
    return validatedCall{}, fmt.Errorf("namespace and pod are required")
}
if args.Namespace != scope.AllowedNamespace || args.Pod != scope.Pod {
    return validatedCall{}, fmt.Errorf("pod event request is outside caller scope")
}
call.EventArgs = args
canonical = args
```

`scope` comes from the Go caller. `canonical` is later JSON-encoded into `name + arguments`, so two calls with the same meaning have the same signature even if the model changes JSON whitespace.

```go
validated, err := validateCall(call.Name, call.Arguments, scope)
if err != nil {
    return result, fmt.Errorf("reject tool call: %w", err)
}
if _, repeated := seenCalls[validated.Signature]; repeated {
    return result, fmt.Errorf("%w: %s", ErrDuplicateCall, call.Name)
}
toolJSON, err := store.Execute(validated)
if err != nil {
    return result, fmt.Errorf("execute tool: %w", err)
}
seenCalls[validated.Signature] = struct{}{}
result.ToolCalls++
```

The [tool code](assets/bounded-agent-loop/lab/tool.go) is deliberately small: `get_pod_events` filters namespace and pod and returns at most five events; `get_runbook` returns at most 2,000 runes from a saved excerpt. Truncated text ends with `…` so the model can see that it is partial. Both results have a `source` field. A missing runbook is represented as `found: false`, which the model can use to say what is missing. An out-of-scope event read fails before execution.

> [!CAUTION]
> `Scope` is fixed in this lab. In a service, derive it from the authenticated caller. Never take the allowed namespace from the model's arguments. Saved event messages are also untrusted text; a message that tells the model to ignore instructions is still just event data.

The duplicate check stops a model from reading the same thing forever. It is not a general idempotency system. A write tool would need an operation ID, durable deduplication, and an approval rule suited to that operation. This lesson exposes only reads.

## A trace explains why the run stopped

`RunResult.Trace` records each model step's response ID, HTTP request ID, duration, tool name, and call ID. It leaves out the raw event messages and runbook text. `main.go` prints the answer and logs this trace; it returns an error for an incomplete response, refusal, invalid tool call, budget limit, or missing event evidence.

The program does not prove that the final answer is factually correct. It only proves that saved events were read before an answer was accepted. The model is instructed to cite `saved_pod_events` or `saved_runbook`, but a citation in generated text is not verification. The later grounding lesson will check source references against retrieved evidence.

## Run the offline tests

From the repository root:

```bash
cd markdown/ai/ai-engineering/assets/bounded-agent-loop/lab
go test ./...
go vet ./...
```

The main test scripts three fake model responses: event call, runbook call, final answer. It checks that the second request contains the first response's reasoning item, function call, and matching tool output. Other tests cover an early answer, an out-of-scope namespace, a repeated call, the model-step limit, the tool-call limit, and the five-event cap. No test contacts the API.

The lab has a [GitHub Actions workflow](assets/bounded-agent-loop/lab/.github/workflows/verify.yml) that runs the same commands. If you copy `lab/` into its own repository, keep that file at `.github/workflows/verify.yml`. CI needs no API key for these tests.

## Try a live run with saved data

Set `OPENAI_API_KEY` through your private environment or secret manager, and choose a model available to your API project:

```bash
export OPENAI_MODEL=gpt-6-luna
go run .
```

The model may read both tools, only events, or ask for another read until a budget stops it. The exact answer varies. The code path to inspect is stable: every model response is either accepted as a final answer, turned into one validated read, or rejected with an explicit error.

For practice, change the second mock response to request the same events again. Watch `ErrDuplicateCall` stop it before another read. Then lower `MaxModelSteps` to one and observe that the first requested read is not executed because no step would remain to use its result.

The next lesson will put a tool behind an MCP server. The model loop can stay in Go; MCP changes how a capability is discovered and called across a process boundary.
