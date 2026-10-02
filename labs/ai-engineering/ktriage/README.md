# ktriage lab

Starting repo for [model-call-from-go.md](../../../markdown/ai-engineering/model-call-from-go.md). A Go CLI that reads `kubectl get events -o json` on stdin and asks a model which objects are failing and why, through the OpenAI Responses API (default), the Anthropic Messages API, or a local model in Ollama.

```bash
cp -R labs/ai-engineering/ktriage ~/labs/ktriage
cd ~/labs/ktriage && git init -q && git add -A && git commit -qm "lab start"
make check     # offline: tests replay recorded responses, no API key needed
make input     # what the model would see for testdata/events-shop.json
make eval      # score the recorded replies in testdata/cases
```

Layout:

- `internal/events`: turns the kubectl JSON into one short line per event.
- `internal/report`: the `EventReport` struct, its JSON Schema, and a validator that rejects invented evidence and non-read-only commands.
- `internal/llm`: one `Client` interface with OpenAI, Anthropic and Ollama implementations, plus a `Recorder` that saves raw responses.
- `internal/triage`: one call, plus one repair call when validation fails.
- `internal/eval`: known incidents in `testdata/cases`, a grader, and record/replay of model replies.
- `cmd/ktriage`: flags, usage and cost output.
- `cmd/ktriage-eval`: prints a score for the recorded replies (offline) or a live model (`-provider`).

The files in `internal/llm/testdata` are hand-written in each API's response format. Replace them with real ones by running with `-record dir`.
