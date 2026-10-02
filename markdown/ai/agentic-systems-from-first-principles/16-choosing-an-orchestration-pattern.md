# Choosing an orchestration pattern

The investigator now has two tool sources: Kubernetes reads over MCP and a local runbook index. One question may need only Pod status. Another may need status and a runbook excerpt before the model makes its first decision. We do not need another agent to handle that difference. We need a small amount of Go control flow.

There are two useful moves here. *Routing* sends each approved tool name to the source that owns it. *Parallel preflight* starts independent read-only calls together, then presents their recorded results in a stable order. The ordinary model-driven loop remains the fallback when the next step depends on what an earlier read found.

![Chapter map: tool sources, router, independent reads, ordered evidence](assets/chapter-map-16.svg)

> [!NOTE]
> The router assigns one owner per tool. Parallel preflight is only for independent reads; the loop still handles uncertain next steps.

This is the point where workflow and agent differ in code. In a workflow, Go chooses a known sequence or fan-out. In the agent loop, the model chooses the next tool from a bounded menu. Both can live in one program. [Anthropic's workflow taxonomy](https://www.anthropic.com/engineering/building-effective-agents) is useful vocabulary, but we will add only the pattern this investigation needs.

## Route each tool to one owner

![A deterministic tool router joins local runbooks and remote MCP reads; independent preflight reads keep separate child journals before their evidence is merged](assets/orchestration-choices.svg)

The local runbook dispatcher and the MCP adapter both satisfy `Definitions()` and `Execute()`. A router can join them if no name is duplicated. Duplicate names are a configuration error, not an invitation to choose whichever source happens to be first.

Put this in `routed_tools.go`:

```go
package investigator

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"sort"
)

type CatalogExecutor interface {
	ToolCatalog
	ToolExecutor
}

type RoutedTools struct {
	owners      map[string]CatalogExecutor
	definitions []ToolDefinition
}

func NewRoutedTools(sources ...CatalogExecutor) (*RoutedTools, error) {
	if len(sources) == 0 {
		return nil, errors.New("tool router has no sources")
	}
	routed := &RoutedTools{owners: make(map[string]CatalogExecutor)}
	for _, source := range sources {
		if source == nil {
			return nil, errors.New("nil tool source")
		}
		for _, definition := range source.Definitions() {
			if definition.Name == "" {
				return nil, errors.New("tool source advertised an empty name")
			}
			if _, exists := routed.owners[definition.Name]; exists {
				return nil, fmt.Errorf("duplicate tool %q", definition.Name)
			}
			routed.owners[definition.Name] = source
			routed.definitions = append(routed.definitions, definition)
		}
	}
	sort.Slice(routed.definitions, func(i, j int) bool {
		return routed.definitions[i].Name < routed.definitions[j].Name
	})
	return routed, nil
}

func (r *RoutedTools) Definitions() []ToolDefinition {
	definitions := make([]ToolDefinition, len(r.definitions))
	for i, item := range r.definitions {
		definitions[i] = item
		definitions[i].InputSchema = bytes.Clone(item.InputSchema)
	}
	return definitions
}

func (r *RoutedTools) Execute(
	ctx context.Context, call ToolCall,
) (ToolResult, error) {
	owner, ok := r.owners[call.Name]
	if !ok {
		return ToolResult{}, fmt.Errorf("no owner for tool %q", call.Name)
	}
	return owner.Execute(ctx, call)
}
```

The router does not weaken either source. The MCP adapter still checks its allowed names and namespace; the runbook dispatcher applies the local policy before searching. Put Chapter 14's `SkillScope` *outside* this router if a skill should hide some of the combined tools.

```go
runbookRegistry, err := investigator.NewRegistry(
    investigator.SearchRunbooksTool{Index: index, Namespace: "checkout"},
)
if err != nil {
    return err
}
runbooks := investigator.Dispatcher{
    Registry: runbookRegistry,
    Policy: investigator.NamespacePolicy{Allowed: "checkout"},
    Timeout: investigator.DefaultToolTimeout,
}
routed, err := investigator.NewRoutedTools(mcpAdapter, runbooks)
if err != nil {
    return err
}
scope, err := investigator.NewSkillScope(skill, routed, routed)
```

For this wiring, apply the skill-policy and scope changes shown at the end of Chapter 15. Registering the local tool does not grant it to every skill. Each skill chooses from the router's catalog, and the scope enforces that choice at execution time.

## Parallelize only independent reads

Suppose the caller already knows the failure code `OOMKilled`. Pod status and a runbook search can run at the same time: neither needs the other's result. If the failing container is unknown, a previous-log call *does* depend on Pod status; keep that step sequential.

The earlier `ToolRunner` permits one pending call per run. We will leave that invariant alone. A preflight uses one child run ID per read, so each child has its own journal state. The call ID is derived from the parent ID, position, name, and arguments. Re-running preflight after a crash reuses the same queued read instead of appending another completed call.

Put this in `parallel_preflight.go`:

```go
package investigator

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"strconv"
)

func ParallelPreflight(
	ctx context.Context,
	journal Journal,
	tools ToolExecutor,
	filter EvidenceFilter,
	parentRunID string,
	calls []ToolCall,
) ([]Evidence, error) {
	if journal == nil || tools == nil || filter == nil ||
		parentRunID == "" || len(parentRunID) > 110 ||
		len(calls) < 1 || len(calls) > 2 {
		return nil, errors.New("invalid preflight configuration")
	}
	for _, call := range calls {
		if call.Name != "get_pod_status" &&
			call.Name != "get_pod_logs" &&
			call.Name != "search_runbooks" {
			return nil, fmt.Errorf("preflight refuses tool %q", call.Name)
		}
		if !json.Valid(call.Arguments) {
			return nil, errors.New("preflight arguments are not JSON")
		}
	}
	type completed struct {
		index    int
		evidence Evidence
		err      error
	}
	results := make(chan completed, len(calls))
	for index, call := range calls {
		go func(index int, call ToolCall) {
			childID := parentRunID + "-p" + strconv.Itoa(index)
			sum := sha256.Sum256([]byte(childID + "|" + call.Name +
				"|" + string(call.Arguments)))
			callID := hex.EncodeToString(sum[:16])
			runner := ToolRunner{Journal: journal, Tools: tools}
			if err := runner.Queue(ctx, childID, callID, call); err != nil {
				results <- completed{index: index, err: err}
				return
			}
			if err := runner.RunPending(ctx, childID); err != nil {
				results <- completed{index: index, err: err}
				return
			}
			state, err := runner.State(ctx, childID)
			if err != nil {
				results <- completed{index: index, err: err}
				return
			}
			input, err := BuildDecisionInput(
				"preflight", state, nil, 0, filter,
			)
			if err != nil || len(input.Evidence) != 1 {
				results <- completed{index: index,
					err: errors.New("preflight has no completed evidence")}
				return
			}
			results <- completed{
				index: index, evidence: input.Evidence[0],
			}
		}(index, call)
	}
	ordered := make([]Evidence, len(calls))
	var firstErr error
	for range calls {
		item := <-results
		if item.err != nil && firstErr == nil {
			firstErr = item.err
		}
		ordered[item.index] = item.evidence
	}
	if firstErr != nil {
		return nil, firstErr
	}
	return ordered, nil
}

type SeededDecider struct {
	Base Decider
	Seed []Evidence
}

func (d SeededDecider) Decide(
	ctx context.Context, input DecisionInput,
) (Decision, error) {
	if d.Base == nil {
		return Decision{}, errors.New("base decider is required")
	}
	input.Evidence = append(append([]Evidence(nil), d.Seed...),
		input.Evidence...)
	return d.Base.Decide(ctx, input)
}
```

The preflight uses `BuildDecisionInput` for the same filtering and 2 KiB evidence cap as the main loop. If a read fails, its journal records the failure and the model sees a bounded error as evidence. The result slice is ordered like the requested calls even if the second read finishes first.

After preflight, wrap the model and run the normal loop:

```go
evidence, err := investigator.ParallelPreflight(
    ctx, journal, scope, filter, runID,
    []investigator.ToolCall{statusCall, runbookCall},
)
if err != nil {
    return err
}
loop := investigator.AgentLoop{
    Catalog: scope,
    Runner: investigator.ToolRunner{Journal: journal, Tools: scope},
    Model: investigator.SkillDecider{
        Base: investigator.SeededDecider{Base: model, Seed: evidence},
        Skill: skill,
    },
    Filter: filter, MaxToolCalls: skill.Policy.MaxCalls,
}
answer, err := loop.Run(ctx, runID, goal)
```

Here `statusCall` and `runbookCall` are concrete `ToolCall` values with validated JSON arguments, and `goal`, `journal`, `filter`, and `model` are the earlier chapter's values. The child journals keep the preflight history. On a restart, call `ParallelPreflight` again before `loop.Run`; its deterministic IDs rebuild the same seed. The parent loop's call budget covers *additional* model-chosen calls, so budget preflight reads separately in your request limit.

> [!CAUTION]
> This helper permits only the three named read tools. Never put Chapter 13's write executor behind a parallel fan-out by adding its name to this list. Mutations need their approval and recovery state machine, not a convenience goroutine.

## Prove both concurrency and replay

The fake executor waits until both calls have started. If the implementation accidentally runs one after the other, the test times out. After release, it checks stable evidence order and runs preflight again; the second run must reuse completed child journals without calling the executor again.

Put this in `parallel_preflight_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"testing"
	"time"
)

type barrierReads struct {
	started chan string
	release chan struct{}
}

func (b *barrierReads) Execute(
	_ context.Context, call ToolCall,
) (ToolResult, error) {
	b.started <- call.Name
	<-b.release
	return ToolResult{Source: call.Name, Text: "read complete"}, nil
}

func TestPreflightRunsIndependentReadsAndReplays(t *testing.T) {
	journal, err := NewFileJournal(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	reads := &barrierReads{
		started: make(chan string, 2),
		release: make(chan struct{}),
	}
	calls := []ToolCall{
		{Name: "get_pod_status", Arguments: json.RawMessage(
			`{"namespace":"checkout","pod":"api"}`)},
		{Name: "search_runbooks", Arguments: json.RawMessage(
			`{"query":"OOMKilled"}`)},
	}
	type result struct {
		evidence []Evidence
		err      error
	}
	done := make(chan result, 1)
	filter := func(s string) (string, error) { return s, nil }
	go func() {
		evidence, err := ParallelPreflight(context.Background(),
			journal, reads, filter, "preflight-test", calls)
		done <- result{evidence: evidence, err: err}
	}()
	for range calls {
		select {
		case <-reads.started:
		case <-time.After(2 * time.Second):
			t.Fatal("reads did not start concurrently")
		}
	}
	close(reads.release)
	finished := <-done
	if finished.err != nil || len(finished.evidence) != 2 ||
		finished.evidence[0].ToolName != "get_pod_status" ||
		finished.evidence[1].ToolName != "search_runbooks" {
		t.Fatalf("ordered evidence=%+v err=%v",
			finished.evidence, finished.err)
	}
	replayed, err := ParallelPreflight(context.Background(),
		journal, reads, filter, "preflight-test", calls)
	if err != nil || len(replayed) != 2 || len(reads.started) != 0 {
		t.Fatalf("replay repeated reads: evidence=%+v err=%v",
			replayed, err)
	}
}

func TestRouterRejectsDuplicateToolNames(t *testing.T) {
	first, err := NewRegistry(
		GetPodStatusTool{Reader: &mcpStatusReader{}})
	if err != nil {
		t.Fatal(err)
	}
	source := Dispatcher{
		Registry: first,
		Policy:   NamespacePolicy{Allowed: "checkout"},
		Timeout:  DefaultToolTimeout,
	}
	if _, err := NewRoutedTools(source, source); err == nil {
		t.Fatal("duplicate owner was accepted")
	}
}
```

There is no multi-agent framework hiding in this chapter. The model loop handles uncertain next steps; Go handles fixed routing and independent reads. If a later task genuinely needs separate specialist agents, add them behind similarly explicit inputs, outputs, and budgets, then evaluate whether they improve results. For the current Kubernetes investigator, another agent would mostly add state to debug.
