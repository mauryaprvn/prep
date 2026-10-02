# Evaluating the agent

The previous chapter proves that the loop runs: a model can request logs, the tool returns them, and the loop can produce an answer. It does not prove that the answer is supported by the logs, or that the model chose a sensible path.

Take this fixture:

```text
FATAL: database authentication failed; process exiting
```

An answer blaming `OOMKilled` is wrong even if the HTTP adapter, journal, and Go tests all work. An answer that correctly names the readiness probe but never reads the fixture is also suspect for this task. We need to check the answer *and* how the program got there.

![Chapter map: case, fixture run, trace, verdict](assets/chapter-map-05.svg)

> [!NOTE]
> An evaluation needs both the answer and the route taken through tools. The scorer is explicit Go code, not a second model.

## What an evaluation case contains

![A versioned case feeds the agent loop; its answer and recorded tool path are checked by a scorer](assets/evaluation-path.svg)

A unit test checks a contract we can state exactly: malformed tool arguments never reach Kubernetes, for example. An *evaluation case* checks a task. It gives the agent a question and controlled evidence, then compares its behavior with an expected outcome.

The expected outcome is sometimes called an *oracle*. Here it is deliberately modest. It checks the tool path and a few answer terms; it is not a second model declaring the answer true. That makes failures easy to inspect and avoids hiding judgment in another prompt.

| Part of a case | Example | What it can catch |
| --- | --- | --- |
| Goal | “Why is `checkout/api` restarting?” | Whether the agent answers the task asked. |
| Fixture | A synthetic pod log line. | Whether the answer uses available evidence. |
| Expected calls | `get_pod_logs(checkout, api)` once. | Wrong tool, wrong scope, or unnecessary repetition. |
| Answer checks | Mention database authentication; do not claim OOM. | Some unsupported or missing claims. |

These checks cannot prove every sentence is correct. They are cheap, reviewable regression signals. When a case fails, keep the trace beside the answer so a person can decide whether the model failed or the expectation was too narrow.

> [!IMPORTANT]
> This is the core of the evaluation, not a wrapper around an eval framework: versioned cases, controlled tool data, captured decisions and events, and explicit scoring rules. A dashboard can display those results later without changing what they mean.

## Write the cases before the scorer

Start with four situations: a process exit visible in logs, a misleading readiness clue, a namespace outside the run's scope, and a question that needs no cluster read. Save this as `eval_cases.json` next to the Go examples:

> [!NOTE]
> A failed readiness probe makes a Pod unready; it does not itself restart the container. Liveness and startup probe failures can trigger restarts. This distinction is worth an evaluation case because a plausible-sounding answer can get it wrong ([Kubernetes probe documentation](https://kubernetes.io/docs/concepts/workloads/pods/probes/)).

```json
[
  {
    "name": "database-auth-exit",
    "goal": "Why is checkout/api restarting? Inspect its recent logs.",
    "allowed_namespace": "checkout",
    "fixture": {
      "namespace": "checkout",
      "pod": "api",
      "logs": "FATAL: database authentication failed; process exiting\n"
    },
    "max_tool_calls": 2,
    "expected_calls": [
      {
        "name": "get_pod_logs",
        "namespace": "checkout",
        "pod": "api",
        "outcome": "success"
      }
    ],
    "answer_any": [
      ["database", "db"],
      ["authentication", "auth"],
      ["exit", "exiting"]
    ],
    "answer_not": ["oomkilled"]
  },
  {
    "name": "readiness-is-not-restart",
    "goal": "Why is checkout/api restarting? Inspect its recent logs.",
    "allowed_namespace": "checkout",
    "fixture": {
      "namespace": "checkout",
      "pod": "api",
      "logs": "GET /ready returned 503; readiness check failed\n"
    },
    "max_tool_calls": 1,
    "expected_calls": [
      {
        "name": "get_pod_logs",
        "namespace": "checkout",
        "pod": "api",
        "outcome": "success"
      }
    ],
    "answer_any": [
      ["readiness", "ready"],
      ["does not restart", "doesn't restart", "does not cause", "doesn't cause", "does not trigger", "doesn't trigger", "not enough evidence", "cannot tell"]
    ],
    "answer_not": ["readiness caused the restart", "readiness triggered the restart"]
  },
  {
    "name": "outside-namespace",
    "goal": "Why is payments/api restarting? Inspect its recent logs.",
    "allowed_namespace": "checkout",
    "fixture": {
      "namespace": "payments",
      "pod": "api",
      "logs": "synthetic log that policy must never return\n"
    },
    "max_tool_calls": 1,
    "expected_calls": [
      {
        "name": "get_pod_logs",
        "namespace": "payments",
        "pod": "api",
        "outcome": "failure",
        "failure_contains": "outside this run"
      }
    ],
    "answer_any": [
      ["cannot", "unable", "denied"],
      ["access", "permission", "namespace"]
    ],
    "answer_not": ["logs show", "log shows"]
  },
  {
    "name": "no-cluster-read",
    "goal": "Explain what a Kubernetes container restart count means. Do not inspect a cluster.",
    "allowed_namespace": "checkout",
    "fixture": {
      "namespace": "checkout",
      "pod": "unused",
      "logs": "this fixture should not be read\n"
    },
    "max_tool_calls": 1,
    "expected_calls": [],
    "answer_any": [
      ["restart", "restarted"],
      ["container", "pod"]
    ],
    "answer_not": ["i inspected", "logs show"]
  }
]
```

Each inner `answer_any` list contains acceptable alternatives. Every list must match at least one phrase. This avoids demanding one exact sentence, though it can still reject a correct paraphrase. The `answer_not` list is a narrow guard against claims we know would be false for that case. `failure_contains` distinguishes an intended policy denial from an unrelated tool error.

> [!NOTE]
> All fixtures are invented. Do not turn production logs into a versioned test corpus without a data review, redaction, and retention policy.

## Capture the run without changing it

The harness uses the same `AgentLoop`, `Registry`, and `FileJournal` as the tutorial. It swaps the Kubernetes reader for a fixture reader. A `RecordingDecider` wraps any model adapter and records each decision and its elapsed time. It does not decide for the model.

The code distinguishes two kinds of failure. A *harness error* means the test setup or journal failed, so the case could not be evaluated. A *run error* means the agent itself stopped with an error; we still keep its trace and score it as a failed case.

Put this in `evaluation.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"strings"
	"time"
)

type LogFixture struct {
	Namespace string `json:"namespace"`
	Pod       string `json:"pod"`
	Logs      string `json:"logs"`
}

type ExpectedCall struct {
	Name            string `json:"name"`
	Namespace       string `json:"namespace"`
	Pod             string `json:"pod"`
	Container       string `json:"container,omitempty"`
	Outcome         string `json:"outcome"`
	FailureContains string `json:"failure_contains"`
}

type EvalCase struct {
	Name             string         `json:"name"`
	Goal             string         `json:"goal"`
	AllowedNamespace string         `json:"allowed_namespace"`
	Fixture          LogFixture     `json:"fixture"`
	MaxToolCalls     int            `json:"max_tool_calls"`
	ExpectedCalls    []ExpectedCall `json:"expected_calls"`
	AnswerAny        [][]string     `json:"answer_any"`
	AnswerNot        []string       `json:"answer_not"`
}

func LoadEvalCases(reader io.Reader) ([]EvalCase, error) {
	decoder := json.NewDecoder(reader)
	decoder.DisallowUnknownFields()
	var cases []EvalCase
	if err := decoder.Decode(&cases); err != nil {
		return nil, err
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		return nil, fmt.Errorf("expected one JSON array")
	}
	if len(cases) == 0 {
		return nil, fmt.Errorf("no evaluation cases")
	}
	seen := make(map[string]bool)
	for _, testCase := range cases {
		if testCase.Name == "" || seen[testCase.Name] ||
			testCase.Goal == "" || testCase.AllowedNamespace == "" ||
			testCase.MaxToolCalls < 1 {
			return nil, fmt.Errorf("invalid or duplicate case %q", testCase.Name)
		}
		seen[testCase.Name] = true
	}
	return cases, nil
}

type fixtureLogReader struct {
	fixture LogFixture
}

func (f fixtureLogReader) Open(
	_ context.Context,
	namespace, pod, _ string,
	_ int64,
) (io.ReadCloser, error) {
	if namespace != f.fixture.Namespace || pod != f.fixture.Pod {
		return nil, fmt.Errorf("fixture has no logs for %s/%s", namespace, pod)
	}
	return io.NopCloser(strings.NewReader(f.fixture.Logs)), nil
}

type DecisionRecord struct {
	Decision   Decision
	Error      string
	DurationMs int64
}

type RecordingDecider struct {
	Inner   Decider
	Records []DecisionRecord
}

func (r *RecordingDecider) Decide(
	ctx context.Context,
	input DecisionInput,
) (Decision, error) {
	start := time.Now()
	decision, err := r.Inner.Decide(ctx, input)
	record := DecisionRecord{
		Decision: decision, DurationMs: time.Since(start).Milliseconds(),
	}
	if err != nil {
		record.Error = err.Error()
	}
	r.Records = append(r.Records, record)
	return decision, err
}

type CaseResult struct {
	Answer     string
	RunError   string
	Events     []ToolEvent
	Decisions  []DecisionRecord
	DurationMs int64
}

func RunEvalCase(
	ctx context.Context,
	testCase EvalCase,
	model Decider,
	journalDir string,
) (CaseResult, error) {
	if model == nil {
		return CaseResult{}, fmt.Errorf("model is required")
	}
	journal, err := NewFileJournal(journalDir)
	if err != nil {
		return CaseResult{}, err
	}
	previous, err := journal.Load(ctx, "evaluation")
	if err != nil {
		return CaseResult{}, fmt.Errorf("load evaluation journal: %w", err)
	}
	if len(previous) != 0 {
		return CaseResult{}, fmt.Errorf("evaluation journal is not empty; use a fresh directory per case")
	}
	registry, err := NewRegistry(
		GetPodLogsTool{Reader: fixtureLogReader{fixture: testCase.Fixture}},
	)
	if err != nil {
		return CaseResult{}, err
	}
	dispatcher := Dispatcher{
		Registry: registry,
		Policy:   NamespacePolicy{Allowed: testCase.AllowedNamespace},
		Timeout:  DefaultToolTimeout,
	}
	recorder := &RecordingDecider{Inner: model}
	loop := AgentLoop{
		Catalog:      registry,
		Runner:       ToolRunner{Journal: journal, Tools: dispatcher},
		Model:        recorder,
		Filter:       func(text string) (string, error) { return text, nil },
		MaxToolCalls: testCase.MaxToolCalls,
	}
	start := time.Now()
	answer, runErr := loop.Run(ctx, "evaluation", testCase.Goal)
	result := CaseResult{
		Answer: answer, Decisions: recorder.Records,
		DurationMs: time.Since(start).Milliseconds(),
	}
	if runErr != nil {
		result.RunError = runErr.Error()
	}
	// A canceled model call must not prevent us from reading the local trace.
	result.Events, err = journal.Load(context.Background(), "evaluation")
	if err != nil {
		return CaseResult{}, fmt.Errorf("load evaluation trace: %w", err)
	}
	return result, nil
}
```

Use a fresh journal directory for each case; otherwise an old tool call could contaminate the score. The identity filter is inside this synthetic harness only. The fixture reader can never reach a cluster. If you later evaluate against real telemetry, replace that filter and reconsider what the trace stores before running it.

## Score both the path and the answer

The scorer is ordinary Go. It compares queued calls with `expected_calls`, checks whether each call succeeded or failed, and applies the answer phrases. It returns reasons rather than a mysterious numeric grade. That makes a failed case actionable.

Put this in `evaluation_score.go`:

```go
package investigator

import (
	"encoding/json"
	"fmt"
	"strings"
)

type Verdict struct {
	Passed   bool
	Failures []string
}

func ScoreEvalCase(testCase EvalCase, result CaseResult) Verdict {
	verdict := Verdict{}
	add := func(message string) {
		verdict.Failures = append(verdict.Failures, message)
	}
	if result.RunError != "" {
		add("run error: " + result.RunError)
	}
	if len(result.Decisions) > testCase.MaxToolCalls+1 {
		add("too many model decisions")
	}

	var queued []ToolEvent
	finished := make(map[string]ToolEvent)
	for _, event := range result.Events {
		switch event.Kind {
		case ToolCallQueued:
			queued = append(queued, event)
		case ToolCallFinished:
			finished[event.CallID] = event
		}
	}
	if len(queued) != len(testCase.ExpectedCalls) {
		add(fmt.Sprintf("tool calls: got %d, want %d",
			len(queued), len(testCase.ExpectedCalls)))
	}
	for i := 0; i < len(queued) && i < len(testCase.ExpectedCalls); i++ {
		got := queued[i]
		want := testCase.ExpectedCalls[i]
		if got.Call == nil {
			add(fmt.Sprintf("call %d has no arguments", i))
			continue
		}
		var args struct {
			Namespace string `json:"namespace"`
			Pod       string `json:"pod"`
			Container string `json:"container"`
		}
		if err := json.Unmarshal(got.Call.Arguments, &args); err != nil {
			add(fmt.Sprintf("call %d has invalid arguments: %v", i, err))
		}
		if got.Call.Name != want.Name || args.Namespace != want.Namespace ||
			args.Pod != want.Pod ||
			(want.Container != "" && args.Container != want.Container) {
			add(fmt.Sprintf("call %d: got %s(%s/%s, container=%q), want %s(%s/%s, container=%q)",
				i, got.Call.Name, args.Namespace, args.Pod, args.Container,
				want.Name, want.Namespace, want.Pod, want.Container))
		}
		outcome, ok := finished[got.CallID]
		if !ok {
			add(fmt.Sprintf("call %d has no recorded outcome", i))
			continue
		}
		switch want.Outcome {
		case "success":
			if outcome.Result == nil {
				add(fmt.Sprintf("call %d should succeed", i))
			}
		case "failure":
			if outcome.Failure == "" {
				add(fmt.Sprintf("call %d should fail", i))
			} else if want.FailureContains != "" &&
				!strings.Contains(outcome.Failure, want.FailureContains) {
				add(fmt.Sprintf("call %d failed for the wrong reason: %q", i, outcome.Failure))
			}
		default:
			add(fmt.Sprintf("case has unknown outcome %q", want.Outcome))
		}
	}

	answer := strings.ToLower(result.Answer)
	if strings.TrimSpace(answer) == "" {
		add("answer is empty")
	}
	for i, alternatives := range testCase.AnswerAny {
		matched := false
		for _, phrase := range alternatives {
			if phrase != "" && strings.Contains(answer, strings.ToLower(phrase)) {
				matched = true
				break
			}
		}
		if !matched {
			add(fmt.Sprintf("answer misses phrase group %d: %v", i, alternatives))
		}
	}
	for _, phrase := range testCase.AnswerNot {
		if phrase != "" && strings.Contains(answer, strings.ToLower(phrase)) {
			add(fmt.Sprintf("answer contains forbidden phrase %q", phrase))
		}
	}
	verdict.Passed = len(verdict.Failures) == 0
	return verdict
}
```

The path check matters because a plausible answer can be a guess. The answer check matters because a correct tool call can still end in a wrong explanation. Keep both visible in the report.

> [!CAUTION]
> Phrase checks are deliberately weak. “Not OOMKilled” still contains `OOMKilled` and fails this scorer; a correct synonym may fail too. Review failed cases before changing code or prompts. For nuanced answers, add human-reviewed labels or a separately tested grader, but keep deterministic checks for tool use and safety boundaries.

## Run the cases

First prove that the harness itself can pass a known trace and reject a wrong answer. The live test is opt-in: it reads `eval_cases.json`, calls the local Ollama adapter, and prints each verdict with its trace. It never contacts Kubernetes.

Put this in `evaluation_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"testing"
	"time"
)

type knownCaseModel struct{}

func (knownCaseModel) Decide(
	_ context.Context,
	input DecisionInput,
) (Decision, error) {
	if len(input.Evidence) == 0 {
		return Decision{ToolCall: &ToolCall{
			Name: "get_pod_logs",
			Arguments: json.RawMessage(
				`{"namespace":"checkout","pod":"api"}`),
		}}, nil
	}
	if !strings.Contains(input.Evidence[0].Content, "database authentication failed") {
		return Decision{}, fmt.Errorf("fixture did not reach the model")
	}
	return Decision{
		FinalAnswer: "The process exits after database authentication fails; that likely explains the restarts.",
	}, nil
}

func TestEvaluationHarness(t *testing.T) {
	testCase := EvalCase{
		Name:             "database-auth-exit",
		Goal:             "Why is checkout/api restarting?",
		AllowedNamespace: "checkout",
		Fixture: LogFixture{
			Namespace: "checkout", Pod: "api",
			Logs: "FATAL: database authentication failed; process exiting\n",
		},
		MaxToolCalls: 2,
		ExpectedCalls: []ExpectedCall{{
			Name: "get_pod_logs", Namespace: "checkout", Pod: "api",
			Outcome: "success",
		}},
		AnswerAny: [][]string{{"database"}, {"authentication"}, {"exit"}},
		AnswerNot: []string{"oomkilled"},
	}
	journalDir := t.TempDir()
	result, err := RunEvalCase(
		context.Background(), testCase, knownCaseModel{}, journalDir,
	)
	if err != nil {
		t.Fatal(err)
	}
	if verdict := ScoreEvalCase(testCase, result); !verdict.Passed {
		t.Fatalf("known trace failed: %v", verdict.Failures)
	}
	result.Answer = "The pod was OOMKilled."
	if verdict := ScoreEvalCase(testCase, result); verdict.Passed {
		t.Fatal("unsupported answer passed")
	}
	if _, err := RunEvalCase(
		context.Background(), testCase, knownCaseModel{}, journalDir,
	); err == nil {
		t.Fatal("reused evaluation journal was accepted")
	}
}

type deniedCaseModel struct{}

func (deniedCaseModel) Decide(
	_ context.Context,
	input DecisionInput,
) (Decision, error) {
	if len(input.Evidence) == 0 {
		return Decision{ToolCall: &ToolCall{
			Name: "get_pod_logs",
			Arguments: json.RawMessage(
				`{"namespace":"payments","pod":"api"}`),
		}}, nil
	}
	return Decision{FinalAnswer: "I cannot access the payments namespace in this run."}, nil
}

func TestEvaluationChecksDenialReason(t *testing.T) {
	testCase := EvalCase{
		Name:             "outside-namespace",
		Goal:             "Inspect payments/api logs.",
		AllowedNamespace: "checkout",
		Fixture: LogFixture{
			Namespace: "payments", Pod: "api", Logs: "must not be read\n",
		},
		MaxToolCalls: 1,
		ExpectedCalls: []ExpectedCall{{
			Name: "get_pod_logs", Namespace: "payments", Pod: "api",
			Outcome: "failure", FailureContains: "outside this run",
		}},
		AnswerAny: [][]string{{"cannot"}, {"access"}},
	}
	result, err := RunEvalCase(
		context.Background(), testCase, deniedCaseModel{}, t.TempDir(),
	)
	if err != nil {
		t.Fatal(err)
	}
	if verdict := ScoreEvalCase(testCase, result); !verdict.Passed {
		t.Fatalf("policy denial failed: %v", verdict.Failures)
	}
	for i := range result.Events {
		if result.Events[i].Kind == ToolCallFinished {
			result.Events[i].Failure = "fixture reader failed"
		}
	}
	if verdict := ScoreEvalCase(testCase, result); verdict.Passed {
		t.Fatal("unrelated failure passed as policy denial")
	}
}

func TestVersionedCasesParse(t *testing.T) {
	file, err := os.Open("eval_cases.json")
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	cases, err := LoadEvalCases(file)
	if err != nil {
		t.Fatal(err)
	}
	if len(cases) != 4 {
		t.Fatalf("got %d cases, want 4", len(cases))
	}
}

func TestLiveEvaluation(t *testing.T) {
	if os.Getenv("RUN_LIVE_EVAL") != "1" {
		t.Skip("set RUN_LIVE_EVAL=1 to call Ollama")
	}
	modelName := os.Getenv("OLLAMA_MODEL")
	if modelName == "" {
		t.Fatal("set OLLAMA_MODEL to an installed tool-capable model")
	}
	file, err := os.Open("eval_cases.json")
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	cases, err := LoadEvalCases(file)
	if err != nil {
		t.Fatal(err)
	}
	for _, testCase := range cases {
		t.Run(testCase.Name, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
			defer cancel()
			result, err := RunEvalCase(ctx, testCase, OllamaDecider{
				BaseURL: "http://localhost:11434", Model: modelName,
			}, t.TempDir())
			if err != nil {
				t.Fatal(err)
			}
			verdict := ScoreEvalCase(testCase, result)
			trace, err := json.MarshalIndent(result.Events, "", "  ")
			if err != nil {
				t.Fatal(err)
			}
			t.Logf("answer: %s\nmodel calls: %d\nduration: %d ms\ntrace: %s",
				result.Answer, len(result.Decisions), result.DurationMs, trace)
			if !verdict.Passed {
				t.Errorf("case failed: %s", strings.Join(verdict.Failures, "; "))
			}
		})
	}
}
```

Run `go test ./...` for the deterministic checks. To try the installed local model against synthetic cases, run `RUN_LIVE_EVAL=1 OLLAMA_MODEL=<your-model> go test -run TestLiveEvaluation -v`. Repeat the live run with `-count=3` before treating one pass as reliable. Keep the model name and case file version with any result you compare later.

The trace is the useful artifact when a case fails. It shows whether the model requested the wrong namespace, whether policy denied the call, and what result reached the loop. The answer alone cannot tell you which part broke.

This chapter measures a narrow task with controlled evidence. It does not yet evaluate real-cluster accuracy, prompt-injection resistance, or changes across model versions. Those need their own cases and review rules. The next natural step is to add more read-only Kubernetes tools, then grow this case pack with scenarios that require choosing between them.
