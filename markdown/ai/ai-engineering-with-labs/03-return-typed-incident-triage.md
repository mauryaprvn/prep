# 03. Turn a model response into a Go value

The [plain Go model call](02-call-a-model-from-go.md) returned a sentence about a saved Kubernetes event. A sentence is readable, but a program cannot safely branch on phrases such as "might be a restart issue." This lesson asks for a typed `IncidentTriage` result and rejects responses that do not meet the contract.

The runnable lab is [client.go](assets/typed-incident-triage/lab/client.go), [triage.go](assets/typed-incident-triage/lab/triage.go), [main.go](assets/typed-incident-triage/lab/main.go), [client_test.go](assets/typed-incident-triage/lab/client_test.go), and [go.mod](assets/typed-incident-triage/lab/go.mod). It uses Go 1.22 or newer and only the standard library. The tests need no API key.

## The application needs fields it can inspect

For the saved `BackOff` event, a cautious result could be:

```json
{
  "category": "unknown",
  "severity": "unknown",
  "observed_reason": "BackOff",
  "summary": "The event shows a retry delay, but not its cause.",
  "unknowns": ["Cause of retry delay"],
  "next_check": "Read container logs"
}
```

`unknown` is a valid answer. One event reason cannot establish incident severity or a root cause. The result records what was observed, what remains unclear, and a read-only next check.

The Go type in [triage.go](assets/typed-incident-triage/lab/triage.go) mirrors those fields:

```go
type IncidentTriage struct {
    Category       string   `json:"category"`
    Severity       string   `json:"severity"`
    ObservedReason string   `json:"observed_reason"`
    Summary        string   `json:"summary"`
    Unknowns       []string `json:"unknowns"`
    NextCheck      string   `json:"next_check"`
}
```

This struct is a value your program can inspect. It is not proof that the summary is correct.

## Instructions, schema, and Go checks have different jobs

![An event moves through a model request, JSON decode, and Go validation before the application uses it](assets/typed-incident-triage/contract-gates.svg)

| Layer | What it does in this lab | What it cannot prove |
| --- | --- | --- |
| Instructions | Ask for a cautious triage and one safe check. | That the model followed the request. |
| JSON schema | Constrain field names, types, and enum values. | That a valid field value is factually justified. |
| Go validation | Check the echoed reason against the input and reject empty operational fields. | That the diagnosis matches unseen cluster evidence. |

The client first checks that `namespace`, `pod`, and `reason` are present. It then sends the event with a schema. On return, it checks the response status and refusal, decodes the JSON into `IncidentTriage`, and runs domain validation. Each failed step returns an error.

## The request carries a strict JSON schema

The previous request had `model`, `instructions`, and `input`. This one adds `text.format`:

```go
Text: responseTextConfig{Format: responseFormat{
    Type:   "json_schema",
    Name:   "incident_triage",
    Strict: true,
    Schema: triageSchema(),
}},
```

The runnable [triageSchema function](assets/typed-incident-triage/lab/triage.go) builds the schema object. It restricts `category` to `restart`, `scheduling`, `resource`, or `unknown`, and `severity` to `low`, `medium`, `high`, or `unknown`. Every field is required. The object sets `additionalProperties: false`, so the model cannot add an unplanned `action` field to a schema-compliant result.

These requirements follow the current [OpenAI Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs), which documents `text.format` for the Responses API, required fields, and `additionalProperties: false`. The schema is built in Go so the same enum slices can be used by the validator.

> [!NOTE]
> Structured Outputs constrains the normal generated result. A refusal can take a different response shape, and an incomplete response may contain only part of the answer. Check those cases before decoding the triage JSON.

## Decode the model text before using it

The model response still has an `output` array. The client finds an assistant `output_text` item, then decodes that item's text as JSON. The complete `decodeTriage` function appears below. It rejects unknown fields and trailing data, then calls `validateTriage`. The separate `ErrIncomplete`, `ErrRefused`, and `ErrInvalidOutput` values let a caller distinguish those outcomes with `errors.Is`.

## Go checks the response against the request

The schema can say `observed_reason` is a string. It cannot compare that string with the event sent in this request. The Go validator below does that comparison.

The validator also rejects values outside the two enums, a blank summary, an empty `unknowns` list, blank unknown items, and a blank `next_check`. The enum check may look redundant when `strict` is enabled. It protects the application if a fixture, mock, alternate provider, or future integration returns a value outside this contract.

> [!CAUTION]
> A schema-valid result can still make an unsupported claim. `BackOff` plus a correct `observed_reason` does not prove that a database outage caused the event. Keep this result advisory until the application has checked real evidence. Do not authorize actions through model text or schema alone.

## Write the schema and Go validation

The complete schema function below belongs in `triage.go`, beside `IncidentTriage`. It names every field, makes each required, and disallows extra properties. The enum slices are reused by Go validation.

```go
var (
    categories = []string{"restart", "scheduling", "resource", "unknown"}
    severities = []string{"low", "medium", "high", "unknown"}
)

func triageSchema() map[string]any {
    return map[string]any{
        "type": "object",
        "properties": map[string]any{
            "category": map[string]any{"type": "string", "enum": categories},
            "severity": map[string]any{"type": "string", "enum": severities},
            "observed_reason": map[string]any{
                "type": "string", "description": "Copy the event reason exactly as supplied.",
            },
            "summary": map[string]any{
                "type": "string", "description": "One sentence without claiming a root cause.",
            },
            "unknowns": map[string]any{
                "type": "array", "items": map[string]any{"type": "string"},
            },
            "next_check": map[string]any{
                "type": "string", "description": "One read-only diagnostic check.",
            },
        },
        "required": []string{
            "category", "severity", "observed_reason",
            "summary", "unknowns", "next_check",
        },
        "additionalProperties": false,
    }
}
```

The function is copied into `text.format.schema` in the request shown earlier. The schema can restrict JSON structure, but this validator checks the result against the event that was actually sent:

```go
func validateTriage(triage IncidentTriage, event Event) error {
    if !slices.Contains(categories, triage.Category) {
        return fmt.Errorf("category %q is not allowed", triage.Category)
    }
    if !slices.Contains(severities, triage.Severity) {
        return fmt.Errorf("severity %q is not allowed", triage.Severity)
    }
    if triage.ObservedReason != event.Reason {
        return fmt.Errorf("observed_reason %q does not match input reason %q",
            triage.ObservedReason, event.Reason)
    }
    if strings.TrimSpace(triage.Summary) == "" {
        return fmt.Errorf("summary is empty")
    }
    if len(triage.Unknowns) == 0 {
        return fmt.Errorf("unknowns must name at least one missing fact")
    }
    for _, unknown := range triage.Unknowns {
        if strings.TrimSpace(unknown) == "" {
            return fmt.Errorf("unknowns contains an empty item")
        }
    }
    if strings.TrimSpace(triage.NextCheck) == "" {
        return fmt.Errorf("next_check is empty")
    }
    return nil
}
```

`decodeTriage` is the last gate. It rejects unknown fields and a second JSON value, then applies the validator. You can copy this complete function into the client file:

```go
func decodeTriage(text string, event Event) (IncidentTriage, error) {
    decoder := json.NewDecoder(strings.NewReader(text))
    decoder.DisallowUnknownFields()
    var triage IncidentTriage
    if err := decoder.Decode(&triage); err != nil {
        return IncidentTriage{}, fmt.Errorf("decode triage JSON: %w", err)
    }
    var extra any
    if err := decoder.Decode(&extra); err != io.EOF {
        return IncidentTriage{}, fmt.Errorf("triage JSON contains trailing data")
    }
    if err := validateTriage(triage, event); err != nil {
        return IncidentTriage{}, fmt.Errorf("validate triage: %w", err)
    }
    return triage, nil
}
```

The [runnable client](assets/typed-incident-triage/lab/client.go) supplies HTTP setup, response-status and refusal handling, and metadata. Its [tests](assets/typed-incident-triage/lab/client_test.go) drive malformed JSON, extra fields, mismatched reasons, incomplete responses, and refusals through these gates.

## Run the contract tests offline

From the repository root:

```bash
cd markdown/ai/ai-engineering/assets/typed-incident-triage/lab
go test ./...
go vet ./...
```

The tests use an in-memory HTTP transport. They verify the request path, bearer header, strict schema, and result parsing. They also cover malformed JSON, an extra field, an invalid category, a mismatched observed reason, missing unknowns, trailing JSON, an incomplete response, a refusal, and an HTTP error. No API key or live model is involved.

The lab includes a [GitHub Actions workflow](assets/typed-incident-triage/lab/.github/workflows/verify.yml) that runs the same checks. Copy `lab/` to the root of a standalone repository to use that workflow there.

## Try one real request and inspect the result

With `OPENAI_API_KEY` set through your private environment or secret manager, run:

```bash
export OPENAI_MODEL=gpt-6-luna
go run .
```

Use a model available to your API project. The program prints the validated triage as JSON and logs request ID, response ID, duration, and token usage to standard error. The offline tests cover the code path; a live request is still needed to confirm API access and actual model output.

For practice, add `observed_pod` to the Go struct, schema, validator, and mock response. Make one test return a different pod name and watch it fail. That small change shows how a typed output contract evolves across both sides of the API boundary.

Continue with [one read-only model tool](04-call-one-tool.md) to let the model request saved pod events while Go checks the caller's scope.
