# 04. Give a Go program one read-only model tool

The [typed triage lesson](03-return-typed-incident-triage.md) asked a model to interpret a saved event supplied in the request. This time the model can ask for data through one tool: `get_pod_events(namespace, pod)`. Go still owns the data and decides whether the request is allowed.

The lab makes two model requests. The first returns a proposed tool call. Go validates it and reads a small event fixture. The second sends the tool result back under the original `call_id` and receives a final answer. There is no loop yet, so you can inspect each handoff on its own.

The runnable files are [client.go](assets/first-tool-call/lab/client.go), [tool.go](assets/first-tool-call/lab/tool.go), [main.go](assets/first-tool-call/lab/main.go), [client_test.go](assets/first-tool-call/lab/client_test.go), and [go.mod](assets/first-tool-call/lab/go.mod). They use Go 1.22 or newer and the standard library. Offline tests need no API key.

## The model requests a tool; Go executes it

![Sequence of a model function call, a validated fixture read, and a final model answer](assets/first-tool-call/tool-round-trip.svg)

The first request advertises a function named `get_pod_events`. A function definition has a name, a description, and a JSON schema for its arguments. The schema helps the model form a call. It does not grant access to the named namespace or pod. OpenAI's [function calling guide](https://developers.openai.com/api/docs/guides/function-calling) describes this request and response flow.

## The API defines the envelope; the application defines the tool

The program sends an HTTP `POST` to `/v1/responses` with a JSON body. `POST`, the endpoint, and the request field names come from the [OpenAI Responses API](https://developers.openai.com/api/reference/cli/resources/responses/methods/create). The values inside some of those fields are your design choices. This illustrative request uses the lab's field shape with shorter instruction and description text:

```json
{
  "model": "your-model-id",
  "instructions": "Use saved pod events as evidence. State only what they support.",
  "input": "What do the saved events show for checkout-1 in payments?",
  "tools": [{
    "type": "function",
    "name": "get_pod_events",
    "description": "Read saved Kubernetes events for one pod.",
    "parameters": {
      "type": "object",
      "properties": {
        "namespace": {"type": "string"},
        "pod": {"type": "string"}
      },
      "required": ["namespace", "pod"],
      "additionalProperties": false
    },
    "strict": true
  }],
  "tool_choice": {"type": "function", "name": "get_pod_events"},
  "parallel_tool_calls": false,
  "store": true
}
```

The lab's actual tool description has more detail. The important ownership split is:

| Part of the request | Who defines it? | Meaning here |
| --- | --- | --- |
| `POST /v1/responses`, `model`, `instructions`, `input`, `tools` | OpenAI API | The HTTP route and recognized request fields. |
| Text inside `instructions` and `input` | Your application | The task policy and this particular question. The wording is chosen for the lab. |
| `type: "function"`, `name`, `description`, `parameters`, `strict` | OpenAI function-tool format | Recognized fields for describing a callable function. |
| `get_pod_events`, `namespace`, `pod` | Your application | A tool name and argument names you chose; the model sees them in the request. |
| `type`, `properties`, `required`, `additionalProperties` inside `parameters` | JSON Schema vocabulary | Rules for the argument object. The property names under `properties` are yours. |
| `tool_choice`, `parallel_tool_calls`, `store` | OpenAI API | Tool selection, call count behavior, and response storage controls. |

The [function-calling guide](https://developers.openai.com/api/docs/guides/function-calling) specifies the function-tool shape and strict-schema rules. You can call the tool `inspect_pod_events` instead. Change the name in the tool definition, the forced `tool_choice`, the Go dispatcher, and the mock response used by the test. The model is told which name is available on each request; OpenAI does not have a built-in `get_pod_events` implementation.

In Go, `ToolChoice` is merely a struct field. Its JSON tag `json:"tool_choice"` is what produces the API field. You could rename the Go field to `Choice` while keeping the JSON tag; you cannot rename the wire field to `my_tool_choice` and expect the API to use it.

## Why this response asks for a tool

Compare the first request in each lesson:

| Lesson | Tools offered in the request | Tool selection | What Go looks for in the response |
| --- | --- | --- | --- |
| [First model call](02-call-a-model-from-go.md) | None | `tool_choice` omitted | An assistant `message` containing `output_text`. |
| This lesson | `get_pod_events` | Force `get_pod_events` | A `function_call` item. |
| [Bounded agent loop](05-build-a-bounded-agent-loop.md) | Two functions | `"auto"` | A `function_call` **or** an assistant `message`. |

In this lesson, Go both offers the function and sets `tool_choice` to require it. The model is **not independently deciding that a tool is needed** here. The API response contains a structured request to call the function, not a sentence such as “I need a tool.” A shortened response looks like this (other output items and metadata are omitted):

```json
{
  "id": "resp_example",
  "status": "completed",
  "output": [{
    "type": "function_call",
    "name": "get_pod_events",
    "call_id": "call_1",
    "arguments": "{\"namespace\":\"payments\",\"pod\":\"checkout-1\"}"
  }]
}
```

Go scans `output` for `type: "function_call"`. `arguments` is a JSON-encoded string, so Go must decode it before using it. `call_id` identifies this call when the program sends the result back. The response ID identifies the model response; it serves a different purpose. At this point, no Go tool has run and no event data has been read.

The exchange is an OpenAI **Responses API function-call round trip**:

1. Go sends the function definition in `tools` to `POST /v1/responses`.
2. The API returns a `function_call` item with a name, arguments, and a generated `call_id`.
3. Go validates the arguments and calls its own `Store.GetPodEvents` function. The API does not execute that Go function.
4. Go sends a second `POST /v1/responses` with a `function_call_output` item bearing the same `call_id`.
5. The API returns the model's next response, which this lab expects to be final text.

This wire format is specific to the OpenAI Responses API. MCP is a separate protocol for exposing tools from a server to a client; this lab has no MCP server. The later MCP lesson will keep the distinction visible: the model's tool request and the connection to a tool server are different boundaries. See the [Responses API reference](https://developers.openai.com/api/reference/cli/resources/responses/methods/create) and the [function-calling guide](https://developers.openai.com/api/docs/guides/function-calling).

## A strict schema describes the available read

[tool.go](assets/first-tool-call/lab/tool.go) defines two required string arguments, `namespace` and `pod`. Its schema sets `additionalProperties: false` and the tool sets `strict: true`, as required for strict function calling in the [current API guide](https://developers.openai.com/api/docs/guides/function-calling).

The lab's instruction text is also ours:

```go
const instructions = "Use saved pod events as evidence. State only what the events support, and name what remains unknown. Do not propose a cluster change."
```

The first sentence names the evidence source, the second limits what can be inferred from it, and the third keeps the answer to diagnostics. That is why those sentences are in this lab. They are not protocol constants; you can rewrite them for a different task. The namespace rule stays in Go even if the instructions say the same thing.

`tool_choice` is an API field with [documented modes](https://developers.openai.com/api/docs/guides/function-calling):

| Value | Meaning | Use in this course |
| --- | --- | --- |
| `{"type":"function","name":"get_pod_events"}` | Require this named function. | First request in this lab. |
| `"none"` | Do not call a tool. | Follow-up request in this lab. |
| `"auto"` | Model may answer or request a tool. | The bounded loop lesson. |
| `"required"` | Require at least one tool call. | A later option when evidence is mandatory. |

The first request forces this specific function with `tool_choice: {"type":"function","name":"get_pod_events"}`. The function-calling guide defines that as exactly one call to that function. `parallel_tool_calls: false` is redundant while the function is forced; the lab keeps it to make the one-call rule explicit before the next lesson switches to `tool_choice: "auto"`. With `auto`, the model may answer without a tool call, and `parallel_tool_calls: false` limits it to at most one tool call. The Go client still checks the response shape and `call_id` before dispatch.

> [!NOTE]
> A tool definition is an interface offered to the model. The Go function behind it runs only when the application dispatches a validated call. Writing a tool schema does not run code.

## Caller scope is checked before any fixture read

The lab's caller scope is fixed in [main.go](assets/first-tool-call/lab/main.go): namespace `payments`, pod `checkout-1`. The event store also contains an `identity` event. The full validator below rejects unknown fields, missing values, trailing JSON, unknown tool names, and a namespace or pod outside the caller's scope.

After validation, `Store.GetPodEvents` filters both namespace and pod and returns at most five saved events. A pod with no matching saved event gets an empty `events` array. That says nothing about a live cluster.

> [!CAUTION]
> In a service, derive `AllowedNamespace` from the authenticated caller and apply the same check in the data access layer. A model's tool arguments, prompt, and tool description are not authorization. The fixture read here is intentionally local and read-only.

## The tool result returns under the same call ID

Go serializes the filtered events as JSON and sends one `function_call_output` item, as shown in the request code below.

The follow-up request includes `previous_response_id: first.ID`, so the API can connect the tool result to the earlier model response. It repeats the top-level instructions because those instructions do not carry over automatically. It sets `tool_choice: "none"`, an API-defined value that asks for no further tool calls: this lesson allows one read, followed by a final answer. The [conversation state guide](https://developers.openai.com/api/docs/guides/conversation-state) documents response chaining.

This lab sets `store: true` so the prior response can be referenced by ID, and sends only synthetic events. `store` is a fixed API field; `true` is our choice for this lab. Stored API responses have a retention period described in the [same guide](https://developers.openai.com/api/docs/guides/conversation-state). Before using this pattern with real incident data, decide what may be sent and retained. The [next lesson](05-build-a-bounded-agent-loop.md) uses `store: false` and keeps the full history in Go instead.

## The second response must be a final answer

The client rejects an incomplete first or second response, an unexpected second tool call, a refusal, and a final response without exactly one text item. It stops after this exchange. The next lesson will add a loop with a step budget.

The model's final sentence is still a claim about supplied evidence. Saved event messages can contain arbitrary text, including prompt injection. Go sends them as data, but the model may still be influenced by them. A consequential operation would need a separate policy check. No write tool is exposed here.

## Define the function and enforce caller scope

The offered function is a JSON interface. This code belongs in `tool.go` and can be copied alongside the shown types. The `strict` schema helps produce well-formed arguments; Go still checks who is allowed to read them.

```go
const toolName = "get_pod_events"

type Scope struct {
    AllowedNamespace string
    Pod              string
}

type toolArguments struct {
    Namespace string `json:"namespace"`
    Pod       string `json:"pod"`
}

type functionTool struct {
    Type        string         `json:"type"`
    Name        string         `json:"name"`
    Description string         `json:"description"`
    Parameters  map[string]any `json:"parameters"`
    Strict      bool           `json:"strict"`
}

func podEventsTool() functionTool {
    return functionTool{
        Type: "function", Name: toolName, Strict: true,
        Description: "Read saved Kubernetes events for one pod; do not change the cluster.",
        Parameters: map[string]any{
            "type": "object",
            "properties": map[string]any{
                "namespace": map[string]any{"type": "string"},
                "pod": map[string]any{"type": "string"},
            },
            "required": []string{"namespace", "pod"},
            "additionalProperties": false,
        },
    }
}
```

This complete validation function is the important security boundary. It decodes the model-supplied JSON and compares both arguments with caller-owned scope:

```go
func validateToolCall(name, rawArguments string, scope Scope) (toolArguments, error) {
    if name != toolName {
        return toolArguments{}, fmt.Errorf("unknown tool %q", name)
    }
    decoder := json.NewDecoder(strings.NewReader(rawArguments))
    decoder.DisallowUnknownFields()
    var arguments toolArguments
    if err := decoder.Decode(&arguments); err != nil {
        return toolArguments{}, fmt.Errorf("decode tool arguments: %w", err)
    }
    var extra any
    if err := decoder.Decode(&extra); err != io.EOF {
        return toolArguments{}, fmt.Errorf("tool arguments contain trailing data")
    }
    if arguments.Namespace == "" || arguments.Pod == "" {
        return toolArguments{}, fmt.Errorf("tool arguments require namespace and pod")
    }
    if arguments.Namespace != scope.AllowedNamespace || arguments.Pod != scope.Pod {
        return toolArguments{}, fmt.Errorf("tool arguments are outside caller scope")
    }
    return arguments, nil
}
```

## Pass the validated result into the second request

The following is the central excerpt from `Client.Ask`. The helper `createResponse` handles JSON, authorization, bounded reads, and status errors; those mechanics are the same as the earlier HTTP lesson.

```go
tools := []functionTool{podEventsTool()}
first, _, err := c.createResponse(ctx, firstRequest{
    Model: c.Model, Instructions: instructions,
    Input: fmt.Sprintf("What do the saved events show for pod %s in namespace %s?",
        scope.Pod, scope.AllowedNamespace),
    Tools: tools,
    ToolChoice: forcedToolChoice{Type: "function", Name: toolName},
    ParallelToolCalls: false,
    Store: true,
})
if err != nil {
    return Answer{}, err
}
if first.Status != "completed" || first.ID == "" {
    return Answer{}, fmt.Errorf("first response status %q or ID is invalid", first.Status)
}
var calls []functionCall
for _, item := range first.Output {
    if item.Type == "function_call" {
        calls = append(calls, functionCall{
            Name: item.Name, CallID: item.CallID, Arguments: item.Arguments,
        })
    }
}
if len(calls) != 1 || calls[0].CallID == "" {
    return Answer{}, fmt.Errorf("expected one function call with a call_id, got %d", len(calls))
}
call := calls[0]
arguments, err := validateToolCall(call.Name, call.Arguments, scope)
if err != nil {
    return Answer{}, fmt.Errorf("reject tool call: %w", err)
}
result := store.GetPodEvents(arguments)
toolJSON, err := json.Marshal(result)
if err != nil {
    return Answer{}, fmt.Errorf("encode tool result: %w", err)
}
final, _, err := c.createResponse(ctx, followupRequest{
    Model: c.Model,
    Instructions: instructions,
    PreviousResponseID: first.ID,
    Input: []functionCallOutput{{
        Type: "function_call_output", CallID: call.CallID, Output: string(toolJSON),
    }},
    Tools: tools, ToolChoice: "none", Store: true,
})
if err != nil {
    return Answer{}, err
}
if final.Status != "completed" {
    return Answer{}, fmt.Errorf("final response status %q", final.Status)
}
// The runnable client extracts one assistant output_text item here.
```

The final text checks are in the [runnable client](assets/first-tool-call/lab/client.go). The [tool file](assets/first-tool-call/lab/tool.go) shows `Store.GetPodEvents`, including its five-event cap, and the [tests](assets/first-tool-call/lab/client_test.go) verify that an out-of-scope request stops before the second model call.

## Run the offline checks

From the repository root:

```bash
cd markdown/ai/ai-engineering/assets/first-tool-call/lab
go test ./...
go vet ./...
```

The in-memory HTTP test checks both requests, the strict schema, `call_id` reuse, and the filtered tool output. Other tests reject a call for the `identity` namespace, malformed or extra arguments, a different pod, a missing function call, and more than five matching events. The included [GitHub Actions workflow](assets/first-tool-call/lab/.github/workflows/verify.yml) runs the same commands when `lab/` is used as the root of a standalone repository.

## Run one live exchange when you have API access

Set `OPENAI_API_KEY` through your private environment or secret manager. Then run:

```bash
export OPENAI_MODEL=gpt-6-luna
go run .
```

Use a model available to your API project. The client prints the final answer and logs the `call_id`, two request IDs, event count, and duration. The offline tests verify the wire flow and authorization check; a live call is still needed to confirm your project's model access and the model's actual behavior.

For practice, change the first mock response to request `identity/login-1`. The test should show that Go rejects the call before sending any event data back to the model. Then change `tool_choice` to `auto` and decide how the client should handle a response with no tool call. The [bounded agent loop](05-build-a-bounded-agent-loop.md) implements that branch and adds explicit stop conditions.
