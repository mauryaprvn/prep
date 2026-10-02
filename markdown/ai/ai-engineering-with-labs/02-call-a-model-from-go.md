# 02. Call a model from plain Go

The previous [coding-agent lab](01-fix-a-go-bug-with-a-coding-agent.md) used AI to change Go code. This lab puts a model call inside a Go program. The input is a saved Kubernetes event, so you can study the HTTP boundary without a cluster or an AI framework.

The program asks for a one-sentence interpretation of a `BackOff` event and one next check. It cannot establish a root cause from that event alone. The request says so explicitly.

The runnable lab is [client.go](assets/first-model-call/lab/client.go), [main.go](assets/first-model-call/lab/main.go), [client_test.go](assets/first-model-call/lab/client_test.go), and [go.mod](assets/first-model-call/lab/go.mod). You need Go 1.22 or newer. The tests use an in-memory HTTP transport and require no API key.

## A model call crosses an HTTP boundary

![A saved event enters a Go client, which sends JSON to the Responses API and reads the result](assets/first-model-call/request-boundary.svg)

The program owns the event, the request deadline, and the decision to accept a response. The model service owns generation. Treat its output as a proposed explanation, not as an observation from your cluster.

The lab uses OpenAI's [Responses API](https://developers.openai.com/api/docs/guides/text). A request sends `model`, `instructions`, and `input` as JSON to `POST /v1/responses`. The `Authorization` header carries the API key. A successful response includes a status, an `output` array, and token usage. The raw HTTP response also has an `X-Request-ID` header for troubleshooting. The [API reference](https://developers.openai.com/api/reference/cli/resources/responses/methods/create) documents the response shape.

| Go owns | API returns |
| --- | --- |
| Which event to send | Generated output items |
| Model name, instructions, and deadline | Response status and ID |
| API key in the request header | Request ID header and token usage |
| Checks before showing the text | Text that may still be wrong |

## The saved event gives the call a concrete job

[main.go](assets/first-model-call/lab/main.go) gives the call a 30-second deadline and passes one event:

```go
ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
defer cancel()

result, err := client.Explain(ctx, Event{
    Namespace: "payments",
    Pod:       "checkout-1",
    Reason:    "BackOff",
})
if err != nil {
    log.Fatal(err)
}
fmt.Println(result.Text)
```

`BackOff` tells us that Kubernetes is delaying a restart or retry. It does not tell us which application error caused it. A useful answer names a next check, such as container logs, while keeping that uncertainty visible.

If the deadline expires, `net/http` stops waiting and the error stays an error. The caller does not get an invented explanation.

## A Go struct becomes the request JSON

The client defines the wire request with ordinary fields:

```go
type responseRequest struct {
    Model        string `json:"model"`
    Instructions string `json:"instructions"`
    Input        string `json:"input"`
}
```

`Instructions` tells the model what job to do. `Input` holds the particular event. Keeping them separate makes the request easier to inspect and change. The client marshals the struct, creates a context-bound `POST`, and sets `Content-Type: application/json` and `Authorization: Bearer ...`.

The JSON names `model`, `instructions`, and `input` are fields of the [OpenAI Responses API request](https://developers.openai.com/api/reference/cli/resources/responses/methods/create). The Go names `Model`, `Instructions`, and `Input` could be changed if their JSON tags stayed the same. The instruction sentence and event text are values we choose for this application. The same distinction matters more when the [tool lesson](04-call-one-tool.md) adds `tools` and `tool_choice`.

The model name is configuration. For this short text task, OpenAI's [model guide](https://developers.openai.com/api/docs/models) lists `gpt-6-luna` as a cost-sensitive option. Set `OPENAI_MODEL` to a model your project can use. Model availability and behavior can change, so the lab does not hard-code one into the client.

> [!CAUTION]
> The event crosses the network boundary. Use saved, non-sensitive fixtures while learning. Do not paste production pod logs, tokens, customer data, or internal identifiers into this lab without an approved data path.

## The response contains items, not one guaranteed string

An SDK may offer a convenient `OutputText()` method. In raw JSON, text sits inside a message item in the `output` array. Other items can appear before it. This shortened response illustrates the shape:

```json
{
  "status": "completed",
  "output": [
    {"type": "reasoning"},
    {"type": "message", "role": "assistant", "content": [
      {"type": "output_text", "text": "Check the container logs."}
    ]}
  ],
  "usage": {"input_tokens": 25, "output_tokens": 9}
}
```

This request did not offer any `tools`, so the lesson expects an answer in an assistant message. The [next tool lesson](04-call-one-tool.md#why-this-response-asks-for-a-tool) adds a function definition and checks for a `function_call` item instead.

The client walks the array and collects `output_text` from assistant message items. It does not assume `output[0]` is a message. Go ignores response fields the client does not need, so new metadata fields will not break this decoder. [client_test.go](assets/first-model-call/lab/client_test.go) puts a reasoning item first to check that detail.

`Result` keeps the explanation alongside the response ID, request ID, elapsed time, and input/output token counts. `main.go` prints the explanation to standard output and the operational metadata to standard error. It does not log the API key or the full request body.

## A completed HTTP exchange can still be unusable

The client checks each boundary before returning text:

| Observed result | Client behavior |
| --- | --- |
| Network error or canceled context | Return the Go error with its cause. |
| Non-200 HTTP status | Return the status, API message, and request ID. |
| Malformed or oversized JSON | Return a decode or size error. |
| Response status other than `completed` | Return the status and incomplete reason, if present. |
| Completed response with no text or a refusal | Return an error instead of a blank explanation. |

This small client reports HTTP errors without retrying. A `401` calls for credential checking; a `429` means a rate limit was hit; a `5xx` is a service-side failure. A production caller should use a typed error with the status code to make those decisions. The API's [error guide](https://developers.openai.com/api/docs/guides/error-codes) covers the status codes.

> [!CAUTION]
> A plausible sentence is still a model-generated hypothesis. Do not use it to trigger a Kubernetes change. A later lesson will ground answers in retrieved evidence and enforce actions in Go.

## Build and send the request in Go

This excerpt is the request path inside `Client.Explain`. It assumes `ctx`, `event`, `c`, `endpoint`, and `httpClient` have been set. The [runnable client](assets/first-model-call/lab/client.go) also checks that the API key and model are present and chooses defaults for the endpoint and HTTP client.

```go
input := fmt.Sprintf("Namespace: %s\nPod: %s\nReason: %s",
    event.Namespace, event.Pod, event.Reason)
requestJSON, err := json.Marshal(responseRequest{
    Model: c.Model, Instructions: instructions, Input: input,
})
if err != nil {
    return Result{}, fmt.Errorf("encode request: %w", err)
}
request, err := http.NewRequestWithContext(
    ctx, http.MethodPost, endpoint, bytes.NewReader(requestJSON),
)
if err != nil {
    return Result{}, fmt.Errorf("create request: %w", err)
}
request.Header.Set("Authorization", "Bearer "+c.APIKey)
request.Header.Set("Content-Type", "application/json")

response, err := httpClient.Do(request)
if err != nil {
    return Result{}, fmt.Errorf("send request: %w", err)
}
defer response.Body.Close()
```

`NewRequestWithContext` attaches the deadline from `main.go`; `Do` performs the network call. The body is closed even if later parsing fails. The client caps the response at 1 MiB and checks the HTTP status before decoding JSON:

```go
data, err := io.ReadAll(io.LimitReader(response.Body, maxResponseBytes+1))
if err != nil {
    return Result{}, fmt.Errorf("read response: %w", err)
}
if len(data) > maxResponseBytes {
    return Result{}, fmt.Errorf("response exceeds %d bytes", maxResponseBytes)
}
if response.StatusCode != http.StatusOK {
    return Result{}, fmt.Errorf("API HTTP %d (request ID %q)",
        response.StatusCode, response.Header.Get("X-Request-ID"))
}
```

Here `maxResponseBytes` is `1 << 20`. The runnable client also decodes the API's error message. The status check prevents an error body from being mistaken for a model answer.

## Extract assistant text from the response items

The response decoder uses this Go shape for the fields this lesson needs. Unknown JSON fields are ignored; the code still checks `status` and walks the `output` array.

```go
type responseBody struct {
    ID     string `json:"id"`
    Model  string `json:"model"`
    Status string `json:"status"`
    Output []struct {
        Type    string `json:"type"`
        Role    string `json:"role"`
        Content []struct {
            Type    string `json:"type"`
            Text    string `json:"text"`
            Refusal string `json:"refusal"`
        } `json:"content"`
    } `json:"output"`
    Usage struct {
        InputTokens  int `json:"input_tokens"`
        OutputTokens int `json:"output_tokens"`
    } `json:"usage"`
}
```

The extraction block belongs after a successful decode into `body`. It skips non-message items such as reasoning and rejects a refusal or an empty answer.

```go
var parts []string
for _, item := range body.Output {
    if item.Type != "message" || item.Role != "assistant" {
        continue
    }
    for _, content := range item.Content {
        if content.Type == "refusal" {
            return Result{}, fmt.Errorf("model refused: %s", content.Refusal)
        }
        if content.Type == "output_text" && strings.TrimSpace(content.Text) != "" {
            parts = append(parts, content.Text)
        }
    }
}
if len(parts) == 0 {
    return Result{}, fmt.Errorf("completed response has no text")
}
answer := strings.Join(parts, "\n")
```

The [full client](assets/first-model-call/lab/client.go) adds the bounded read, request ID, incomplete-response reason, and token metadata around these blocks. The [test](assets/first-model-call/lab/client_test.go) supplies a fake HTTP response with a reasoning item before the assistant message. You can read the important request and parsing logic here; use the linked files when you want to run the whole program.

## Run the checks without an API key

From the repository root:

```bash
cd markdown/ai/ai-engineering/assets/first-model-call/lab
go test ./...
go vet ./...
```

The tests check the HTTP method, path, bearer header, and JSON body. They also cover an output array with a non-message item first, a `401` response, an incomplete response, and cancellation. No request leaves the process during these tests.

The lab includes a [GitHub Actions workflow](assets/first-model-call/lab/.github/workflows/verify.yml) with the same two commands. If you copy `lab/` into its own repository, keep the workflow at `.github/workflows/verify.yml`. It needs no CI secret because the tests use an in-memory transport.

## Run one real request when you have API access

Create a key in the [OpenAI Platform API keys page](https://platform.openai.com/api-keys). This is an **API key** for your OpenAI Platform project, not your ChatGPT password. Copy it into a private shell session as `OPENAI_API_KEY`; the Go client reads that environment variable.

```bash
export OPENAI_API_KEY='paste-your-api-key-here'
export OPENAI_MODEL=gpt-6-luna
go run .
```

Run that command from the `lab/` directory used above. The `.` tells Go to build every non-test `.go` file in this package. `go run main.go` builds only `main.go`, so `Client` and `Event` from `client.go` appear undefined. `go run main.go client.go` also works, but `go run .` is the simpler command for this lab.

Do not put the key in source code or a committed `.env` file, and do not paste it into a chat or shared terminal transcript. The exact sentence will vary. The stable checks are that the program either prints text with request metadata or returns a specific error you can investigate.

Try changing `Reason` from `BackOff` to `OOMKilled`. Compare the answers and ask yourself what evidence each answer would need. Then continue with [typed incident triage](03-return-typed-incident-triage.md), where Go validates a structured result before the application uses it.
