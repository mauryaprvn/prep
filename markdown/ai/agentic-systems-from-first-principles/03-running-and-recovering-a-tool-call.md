# Running and recovering a tool call

The log tool now has a guarded entry point. The runner can call `Dispatcher.Execute` and receive a `ToolResult`. There is still a gap: what happens if the process exits while that call is in flight?

Imagine this sequence:

1. The model asks for pod logs.
2. The runner reads them.
3. The process exits before recording the result.

After a restart, the runner cannot tell whether the read finished. The only recorded fact may be "the model requested logs." Asking the model to fill in the missing result would turn a process failure into fabricated evidence.

![Chapter map: queued call, read, completed call, rebuilt state](assets/chapter-map-03.svg)

> [!NOTE]
> The journal records the request before the read. Replay rebuilds state; retrying a pending read is a separate action.

For `get_pod_logs`, the rule is simple: record the request first; if it is still pending after a restart, read the logs again. A read can be repeated without changing the cluster, though the returned logs may have changed. A future tool that changes the cluster will need a different recovery rule.

## What the runner records

![A tool call recorded before execution and completed after it, with a possible restart between the read and the completion record](assets/tool-call-recovery.svg)

Chapter 1 sketched events with separate Go types. We will use one struct with a `Kind` field and optional data for the tool portion of the run, so it can be stored as JSON. That is a storage choice, not a change to the reducer idea. Each event still states a fact that has already happened.

| Event | Meaning | Must be recorded |
| --- | --- | --- |
| `tool_call_queued` | This run recorded a model-proposed call to attempt. | Before touching Kubernetes. |
| `tool_call_finished` | The call produced a result or a failure. | After execution. |

The model proposal becomes `tool_call_queued` only after the runner has checked that it is a tool-call decision rather than an answer. The dispatcher checks the registered name, arguments, and namespace when execution begins. If any of those checks fail, that failure becomes a `tool_call_finished` event too.

Every queued call gets a `CallID`. It links the request to its outcome and stays the same across retries. *Idempotent* means that repeating an operation has the same intended effect as doing it once. A `CallID` in our journal does not make a Kubernetes operation idempotent; Kubernetes never sees this ID.

The *journal* is a logical append-only store of events for one run. Its two operations are `Append` and `Load`. `Load` must return events in commit order. `Append` must commit an event before reporting success. We will test the runner with an in-memory journal, then save the same events to a local file so they survive a process restart.

> [!IMPORTANT]
> A pending call means "we recorded the request but have not recorded its outcome." It does **not** mean the Kubernetes request definitely never happened.

## Rebuilding the tool state

The reducer now tracks one pending call and the outcomes already recorded. We allow one tool call at a time, matching the decision loop in chapter 1. The full run state will also hold the goal, evidence selected for the model, and final answer; this listing covers only the tool lifecycle.

Put the following in `tool_events.go` in the same `investigator` package as chapter 2:

```go
package investigator

import "fmt"

type ToolEventKind string

const (
	ToolCallQueued   ToolEventKind = "tool_call_queued"
	ToolCallFinished ToolEventKind = "tool_call_finished"
)

type ToolEvent struct {
	Kind    ToolEventKind `json:"kind"`
	CallID  string        `json:"call_id"`
	Call    *ToolCall     `json:"call,omitempty"`
	Result  *ToolResult   `json:"result,omitempty"`
	Failure string        `json:"failure,omitempty"`
}

type PendingToolCall struct {
	ID   string
	Call ToolCall
}

type ToolOutcome struct {
	CallID  string
	Result  *ToolResult
	Failure string
}

type ToolState struct {
	Pending  *PendingToolCall
	Queued   []PendingToolCall
	Outcomes []ToolOutcome
}

func ReduceTool(state ToolState, event ToolEvent) (ToolState, error) {
	if event.CallID == "" {
		return state, fmt.Errorf("event has no call ID")
	}

	switch event.Kind {
	case ToolCallQueued:
		if event.Call == nil || event.Call.Name == "" || len(event.Call.Arguments) == 0 ||
			event.Result != nil || event.Failure != "" {
			return state, fmt.Errorf("invalid queued event")
		}
		if state.Pending != nil {
			return state, fmt.Errorf("call %q is already pending", state.Pending.ID)
		}
		for _, earlier := range state.Queued {
			if earlier.ID == event.CallID {
				return state, fmt.Errorf("call ID %q was already used", event.CallID)
			}
		}
		entry := PendingToolCall{ID: event.CallID, Call: *event.Call}
		next := state
		next.Pending = &entry
		next.Queued = append(append([]PendingToolCall(nil), state.Queued...), entry)
		return next, nil

	case ToolCallFinished:
		hasResult := event.Result != nil
		hasFailure := event.Failure != ""
		if event.Call != nil || hasResult == hasFailure {
			return state, fmt.Errorf("finished event needs one result or failure")
		}
		if state.Pending == nil || state.Pending.ID != event.CallID {
			return state, fmt.Errorf("call %q is not pending", event.CallID)
		}
		outcome := ToolOutcome{
			CallID:  event.CallID,
			Result:  event.Result,
			Failure: event.Failure,
		}
		next := state
		next.Pending = nil
		next.Outcomes = append(append([]ToolOutcome(nil), state.Outcomes...), outcome)
		return next, nil

	default:
		return state, fmt.Errorf("unknown event kind %q", event.Kind)
	}
}

func RebuildTools(events []ToolEvent) (ToolState, error) {
	var state ToolState
	for i, event := range events {
		next, err := ReduceTool(state, event)
		if err != nil {
			return ToolState{}, fmt.Errorf("event %d: %w", i, err)
		}
		state = next
	}
	return state, nil
}
```

The condition on `ToolCallFinished` enforces exactly one of `Result` or `Failure`. If a tool is denied by policy, the result is a failure event. That is useful evidence: the model may need to say it could not inspect the requested namespace rather than quietly ignoring the denial.

`RebuildTools` does not call the registry. It replays recorded facts to recover state. Notice that it rejects a completion for the wrong call ID, as well as a second queued call while one is pending. Those errors tell us the event history is inconsistent; the runner must stop instead of guessing which call to execute.

> [!NOTE]
> Replay rebuilds state; it never repeats effects. `RunPending` is a separate step that decides whether the recovered state calls for an actual tool read.

## The effect runner

The runner needs two dependencies. `Journal` records and loads events. `ToolExecutor` executes a checked call; the `Registry` from chapter 2 already satisfies that interface. The runner does not need to know whether the registry uses a fake reader or `client-go`.

`Queue` receives a call ID generated by its caller. Generate it once and reuse it if `Append` returns an uncertain error. The helper below uses random bytes to make IDs for this example. `RunPending` loads the state, calls the tool once, then records either its result or its error.

Put this in `tool_runner.go`:

```go
package investigator

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
)

type Journal interface {
	Load(ctx context.Context, runID string) ([]ToolEvent, error)
	Append(ctx context.Context, runID string, event ToolEvent) error
}

type ToolExecutor interface {
	Execute(ctx context.Context, call ToolCall) (ToolResult, error)
}

type ToolRunner struct {
	Journal Journal
	Tools   ToolExecutor
}

func NewCallID() (string, error) {
	var value [16]byte
	if _, err := rand.Read(value[:]); err != nil {
		return "", err
	}
	return hex.EncodeToString(value[:]), nil
}

func (r ToolRunner) State(ctx context.Context, runID string) (ToolState, error) {
	if r.Journal == nil {
		return ToolState{}, errors.New("journal is not configured")
	}
	events, err := r.Journal.Load(ctx, runID)
	if err != nil {
		return ToolState{}, fmt.Errorf("load run %q: %w", runID, err)
	}
	return RebuildTools(events)
}

func (r ToolRunner) Queue(
	ctx context.Context,
	runID, callID string,
	call ToolCall,
) error {
	if callID == "" || call.Name == "" || len(call.Arguments) == 0 {
		return errors.New("call ID, tool name, and arguments are required")
	}
	state, err := r.State(ctx, runID)
	if err != nil {
		return err
	}
	for _, earlier := range state.Queued {
		if earlier.ID == callID {
			if earlier.Call.Name == call.Name &&
				bytes.Equal(earlier.Call.Arguments, call.Arguments) {
				return nil // retry after an uncertain Append response
			}
			return fmt.Errorf("call ID %q has different arguments", callID)
		}
	}
	if state.Pending != nil {
		return fmt.Errorf("call %q is already pending", state.Pending.ID)
	}
	return r.Journal.Append(ctx, runID, ToolEvent{
		Kind:   ToolCallQueued,
		CallID: callID,
		Call:   &call,
	})
}

func (r ToolRunner) RunPending(ctx context.Context, runID string) error {
	if r.Tools == nil {
		return errors.New("tool executor is not configured")
	}
	state, err := r.State(ctx, runID)
	if err != nil {
		return err
	}
	if state.Pending == nil {
		return nil
	}

	pending := *state.Pending
	result, callErr := r.Tools.Execute(ctx, pending.Call)
	finished := ToolEvent{Kind: ToolCallFinished, CallID: pending.ID}
	if callErr != nil {
		finished.Failure = callErr.Error()
		if finished.Failure == "" {
			finished.Failure = "tool failed"
		}
	} else {
		finished.Result = &result
	}
	if err := r.Journal.Append(ctx, runID, finished); err != nil {
		return fmt.Errorf("record outcome for call %q: %w", pending.ID, err)
	}
	return nil
}
```

`RunPending` returning `nil` means it recorded an outcome, not necessarily that the tool succeeded. The caller reads `State.Outcomes` to see the result or failure. This keeps tool errors inside the run history, where the next model decision can use them.

The code assumes one worker owns a run at a time. Without that rule, two workers could both load the same pending call and execute it. A production journal needs a lease or a compare-and-swap claim: an atomic update that takes the call only if nobody else has claimed it.

> [!CAUTION]
> Do not persist raw production logs or raw tool errors as shown here. Either can contain secrets. Put a tested sanitizer between `Tools.Execute` and `Journal.Append`, and apply the same discipline before building model context. The test below uses invented log text.

## A journal that survives a local restart

The easiest durable exercise is one JSON file per run. On each append, we load the old event list, add one event, write a temporary file in the same directory, sync it, and rename it over the old file. This rewrites the file rather than appending bytes, but the *event history* remains append-only. A mutex keeps one `FileJournal` instance from writing concurrently.

This is a local, single-owner implementation for macOS or Linux on a filesystem with atomic same-directory rename. Atomic here means a reader sees the old file or the new one, not half a file. Go's [`os.Rename` documentation](https://pkg.go.dev/os#Rename) warns that rename is not atomic on every platform. This journal also does not coordinate two processes writing the same run. Use a private directory and move to a transactional store before running multiple workers.

Put this in `file_journal.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"sync"
)

type FileJournal struct {
	dir string
	mu  sync.Mutex
}

func NewFileJournal(dir string) (*FileJournal, error) {
	if dir == "" {
		return nil, fmt.Errorf("journal directory is required")
	}
	if err := os.MkdirAll(dir, 0700); err != nil {
		return nil, err
	}
	return &FileJournal{dir: dir}, nil
}

func (j *FileJournal) path(runID string) (string, error) {
	if runID == "" || len(runID) > 128 {
		return "", fmt.Errorf("invalid run ID")
	}
	for _, c := range runID {
		valid := c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' ||
			c >= '0' && c <= '9' || c == '-' || c == '_'
		if !valid {
			return "", fmt.Errorf("invalid run ID")
		}
	}
	return filepath.Join(j.dir, runID+".json"), nil
}

func (j *FileJournal) Load(
	ctx context.Context,
	runID string,
) ([]ToolEvent, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	path, err := j.path(runID)
	if err != nil {
		return nil, err
	}
	data, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var events []ToolEvent
	if err := json.Unmarshal(data, &events); err != nil {
		return nil, fmt.Errorf("decode journal: %w", err)
	}
	return events, nil
}

func (j *FileJournal) Append(
	ctx context.Context,
	runID string,
	event ToolEvent,
) error {
	j.mu.Lock()
	defer j.mu.Unlock()

	events, err := j.Load(ctx, runID)
	if err != nil {
		return err
	}
	for _, old := range events {
		if old.CallID == event.CallID && old.Kind == event.Kind {
			if reflect.DeepEqual(old, event) {
				return nil // same append retried after an uncertain response
			}
			return fmt.Errorf("conflicting event for call %q", event.CallID)
		}
	}
	events = append(events, event)
	if _, err := RebuildTools(events); err != nil {
		return err
	}
	data, err := json.Marshal(events)
	if err != nil {
		return err
	}
	path, err := j.path(runID)
	if err != nil {
		return err
	}

	tmp, err := os.CreateTemp(j.dir, ".events-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	if _, err := tmp.Write(data); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Sync(); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	if err := os.Rename(tmp.Name(), path); err != nil {
		return err
	}
	directory, err := os.Open(j.dir)
	if err != nil {
		return err
	}
	defer directory.Close()
	return directory.Sync()
}
```

`FileJournal.Append` checks the entire event sequence with the reducer before replacing the file. If the process exits while writing the temporary file, the previous journal remains readable. After a rename, the new journal is visible. `Sync` asks the OS to flush the file and directory metadata ([Go `File.Sync`](https://pkg.go.dev/os#File.Sync)). This is enough for the local exercise, not a promise that every filesystem or storage device has identical crash behavior.

The event file contains tool results. Even with private file permissions, that is a reason to use fabricated logs here and to design retention and redaction before putting this on a real cluster.

## Replaying a crash in a test

The test journal can fail a completion append in two ways. It can reject the write before committing it, leaving a pending call for the restarted runner to retry. It can also commit the outcome and lose its response; after a restart, the finished event is already there, so the tool must not run again.

Put this in `tool_runner_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"errors"
	"testing"
)

type memoryJournal struct {
	events                    []ToolEvent
	failNextFinish            bool
	commitThenErrorNextFinish bool
}

func (j *memoryJournal) Load(_ context.Context, _ string) ([]ToolEvent, error) {
	return append([]ToolEvent(nil), j.events...), nil
}

func (j *memoryJournal) Append(
	_ context.Context,
	_ string,
	event ToolEvent,
) error {
	if event.Kind == ToolCallFinished && j.failNextFinish {
		j.failNextFinish = false
		return errors.New("simulated crash before commit")
	}
	j.events = append(j.events, event)
	if event.Kind == ToolCallFinished && j.commitThenErrorNextFinish {
		j.commitThenErrorNextFinish = false
		return errors.New("simulated lost commit response")
	}
	return nil
}

type countingTool struct {
	calls int
}

func (t *countingTool) Execute(
	_ context.Context,
	_ ToolCall,
) (ToolResult, error) {
	t.calls++
	return ToolResult{Source: "pod logs", Text: "probe failed\n"}, nil
}

func TestPendingReadIsRetriedAfterLostOutcome(t *testing.T) {
	ctx := context.Background()
	journal := &memoryJournal{failNextFinish: true}
	tool := &countingTool{}
	first := ToolRunner{Journal: journal, Tools: tool}
	call := ToolCall{
		Name:      "get_pod_logs",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	}
	if err := first.Queue(ctx, "run-1", "call-1", call); err != nil {
		t.Fatal(err)
	}
	if err := first.RunPending(ctx, "run-1"); err == nil {
		t.Fatal("expected outcome append to fail")
	}

	state, err := first.State(ctx, "run-1")
	if err != nil {
		t.Fatal(err)
	}
	if state.Pending == nil || len(state.Outcomes) != 0 {
		t.Fatalf("expected a pending call, got %+v", state)
	}

	restarted := ToolRunner{Journal: journal, Tools: tool}
	if err := restarted.RunPending(ctx, "run-1"); err != nil {
		t.Fatal(err)
	}
	state, err = restarted.State(ctx, "run-1")
	if err != nil {
		t.Fatal(err)
	}
	if tool.calls != 2 || state.Pending != nil || len(state.Outcomes) != 1 {
		t.Fatalf("unexpected recovery: calls=%d, state=%+v", tool.calls, state)
	}
	if state.Outcomes[0].CallID != "call-1" {
		t.Fatalf("lost call ID: %+v", state.Outcomes[0])
	}
	if err := restarted.RunPending(ctx, "run-1"); err != nil {
		t.Fatal(err)
	}
	if tool.calls != 2 {
		t.Fatalf("completed call ran again: %d executions", tool.calls)
	}
}

func TestReducerRejectsWrongCompletion(t *testing.T) {
	_, err := RebuildTools([]ToolEvent{
		{Kind: ToolCallQueued, CallID: "a", Call: &ToolCall{
			Name:      "get_pod_logs",
			Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
		}},
		{Kind: ToolCallFinished, CallID: "b", Failure: "timeout"},
	})
	if err == nil {
		t.Fatal("expected mismatched call ID to fail")
	}
}

func TestCommittedOutcomeIsNotRepeatedAfterLostResponse(t *testing.T) {
	ctx := context.Background()
	journal := &memoryJournal{commitThenErrorNextFinish: true}
	tool := &countingTool{}
	runner := ToolRunner{Journal: journal, Tools: tool}
	if err := runner.Queue(ctx, "run-2", "call-2", ToolCall{
		Name:      "get_pod_logs",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	}); err != nil {
		t.Fatal(err)
	}
	if err := runner.RunPending(ctx, "run-2"); err == nil {
		t.Fatal("expected the commit response to be lost")
	}

	restarted := ToolRunner{Journal: journal, Tools: tool}
	if err := restarted.RunPending(ctx, "run-2"); err != nil {
		t.Fatal(err)
	}
	state, err := restarted.State(ctx, "run-2")
	if err != nil {
		t.Fatal(err)
	}
	if tool.calls != 1 || state.Pending != nil || len(state.Outcomes) != 1 {
		t.Fatalf("unexpected replay: calls=%d, state=%+v", tool.calls, state)
	}
}

func TestFileJournalSurvivesReopen(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	journal, err := NewFileJournal(dir)
	if err != nil {
		t.Fatal(err)
	}
	tool := &countingTool{}
	first := ToolRunner{Journal: journal, Tools: tool}
	call := ToolCall{
		Name:      "get_pod_logs",
		Arguments: json.RawMessage(`{"namespace":"checkout","pod":"api"}`),
	}
	if err := first.Queue(ctx, "run-3", "call-3", call); err != nil {
		t.Fatal(err)
	}

	reopened, err := NewFileJournal(dir)
	if err != nil {
		t.Fatal(err)
	}
	restarted := ToolRunner{Journal: reopened, Tools: tool}
	if err := restarted.Queue(ctx, "run-3", "call-3", call); err != nil {
		t.Fatal("retrying the same queue event should be safe:", err)
	}
	if err := restarted.RunPending(ctx, "run-3"); err != nil {
		t.Fatal(err)
	}
	state, err := restarted.State(ctx, "run-3")
	if err != nil {
		t.Fatal(err)
	}
	if tool.calls != 1 || state.Pending != nil || len(state.Outcomes) != 1 {
		t.Fatalf("unexpected disk recovery: calls=%d, state=%+v", tool.calls, state)
	}
}
```

Save these four files alongside the chapter 2 Go files and run `go test ./...`. The fake executor lets us count reads without a cluster. The final test reopens the journal from disk before executing its pending call.

The `memoryJournal` is useful only for failure injection. `FileJournal` survives a local restart, but rewrites an entire run file on each event and supports one owner per run. A multi-worker service needs a transactional journal that can claim a pending call before executing it. It must also deduplicate a retried append of the *same* event: an error response can arrive even when a commit succeeded. A duplicate call ID with different content must be rejected. These are storage requirements, not details the reducer can repair later.

There is no exactly-once claim here. If the read succeeds and the completion cannot be committed, the read happens again. That is acceptable for `get_pod_logs`. Before adding a mutating tool, we will need either an idempotency key that the *external API* recognizes to reject duplicate changes, or a way to inspect that system and reconcile what happened. A call ID kept only in our journal cannot provide either guarantee.

We can now stop at a pending call, restart, and know what to try again. The next chapter can give the model a compact view of the recorded outcome and decide whether another tool call is worth making.
