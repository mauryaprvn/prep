# Packaging a skill in Go

We have tools that read Pods, a planner that prepares a change, and an approval path that may execute it. How should an investigator learn the *procedure* for a recurring task such as diagnosing a restart?

We will package that procedure as a skill. In this guide, a skill is a versioned bundle of instructions plus an executable policy. The instructions tell the model what evidence to seek. The policy tells Go which tools it may call and how many calls it gets. This is an application pattern, not a claim that every agent product uses the same skill format.

![Chapter map: skill bundle, validation, tool scope, model procedure](assets/chapter-map-14.svg)

> [!NOTE]
> Skill instructions guide model behavior; `SkillScope` is the Go boundary that limits executable tools.

A tool is an operation with arguments and an effect. A skill is a way of using operations for a task. The distinction matters when the model ignores an instruction: Go still has to refuse a tool outside the skill's scope.

| Bundle part | Used by | Authority |
| --- | --- | --- |
| `SKILL.md` | Model context | Guidance. It cannot grant access. |
| `policy.json` | Go scope and call budget | Enforced only after Go validates and applies it. |
| Tool implementation | Registry or MCP server | Performs the checked operation. |

## Write one small, reviewable bundle

![A trusted skill bundle supplies procedure text to the model and an enforceable tool scope to the Go loop](assets/skill-scope.svg)

Place these two files in a fixed, packaged directory such as `skills/restart-investigation/`. Do not let a user prompt choose an arbitrary filesystem path for a skill.

`SKILL.md`:

```markdown
# Investigate a restarting Pod

Read Pod status first when the failing container is unknown. Use its container
name and last termination reason to decide whether previous-container logs
would add evidence. If the log tool fails, state that the logs were unavailable.

Answer with the observed facts and what they do not prove. Do not recommend
a cluster change from one log line.
```

`policy.json`:

```json
{
  "name": "restart-investigation",
  "version": "1.0.0",
  "allowed_tools": ["get_pod_status", "get_pod_logs"],
  "max_calls": 3
}
```

The prose is deliberately short. It describes a decision the model can make, not a transcript to memorize. The JSON carries constraints that the application can check. A `version` field helps you tie an evaluation run to the skill bytes you deployed; the string alone is not a signature or integrity check.

## Load the bundle from a trusted location

The loader rejects unknown policy fields, empty instructions, an excessive call budget, and unknown tool names. It caps file sizes so a mistaken bundle cannot consume the whole model context. The caller still chooses the directory from a deployment configuration or a compiled list, never from model output.

Put this in `skill_bundle.go`:

```go
package investigator

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
)

type SkillPolicy struct {
	Name         string   `json:"name"`
	Version      string   `json:"version"`
	AllowedTools []string `json:"allowed_tools"`
	MaxCalls     int      `json:"max_calls"`
}

type SkillBundle struct {
	Policy       SkillPolicy
	Instructions string
}

func readSkillFile(path string, limit int64) ([]byte, error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil || int64(len(data)) > limit {
		return nil, errors.New("skill file is too large or unreadable")
	}
	return data, nil
}

func LoadSkillBundle(dir string) (SkillBundle, error) {
	if dir == "" {
		return SkillBundle{}, errors.New("skill directory is required")
	}
	policyBytes, err := readSkillFile(filepath.Join(dir, "policy.json"), 4096)
	if err != nil {
		return SkillBundle{}, err
	}
	decoder := json.NewDecoder(bytes.NewReader(policyBytes))
	decoder.DisallowUnknownFields()
	var policy SkillPolicy
	if err := decoder.Decode(&policy); err != nil {
		return SkillBundle{}, err
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		return SkillBundle{}, errors.New("skill policy has trailing data")
	}
	if policy.Name == "" || policy.Version == "" ||
		policy.MaxCalls < 1 || policy.MaxCalls > 4 ||
		len(policy.AllowedTools) == 0 {
		return SkillBundle{}, errors.New("skill policy is incomplete")
	}
	instructions, err := readSkillFile(filepath.Join(dir, "SKILL.md"),
		16*1024)
	if err != nil {
		return SkillBundle{}, err
	}
	if strings.TrimSpace(string(instructions)) == "" {
		return SkillBundle{}, errors.New("skill instructions are empty")
	}
	return SkillBundle{Policy: policy, Instructions: string(instructions)}, nil
}

type SkillScope struct {
	catalog  ToolCatalog
	executor ToolExecutor
	allowed  map[string]bool
}

func NewSkillScope(
	skill SkillBundle, catalog ToolCatalog, executor ToolExecutor,
) (*SkillScope, error) {
	if catalog == nil || executor == nil ||
		skill.Policy.MaxCalls < 1 || skill.Policy.MaxCalls > 4 ||
		strings.TrimSpace(skill.Instructions) == "" {
		return nil, errors.New("skill scope is not configured")
	}
	available := make(map[string]bool)
	for _, definition := range catalog.Definitions() {
		available[definition.Name] = true
	}
	allowed := make(map[string]bool)
	for _, name := range skill.Policy.AllowedTools {
		if name != "get_pod_status" && name != "get_pod_logs" {
			return nil, fmt.Errorf("skill cannot grant tool %q", name)
		}
		if !available[name] || allowed[name] {
			return nil, fmt.Errorf("unknown or duplicate skill tool %q", name)
		}
		allowed[name] = true
	}
	if len(allowed) == 0 {
		return nil, errors.New("skill has no usable tools")
	}
	return &SkillScope{
		catalog: catalog, executor: executor, allowed: allowed,
	}, nil
}

func (s *SkillScope) Definitions() []ToolDefinition {
	var selected []ToolDefinition
	for _, definition := range s.catalog.Definitions() {
		if s.allowed[definition.Name] {
			selected = append(selected, definition)
		}
	}
	return selected
}

func (s *SkillScope) Execute(
	ctx context.Context, call ToolCall,
) (ToolResult, error) {
	if !s.allowed[call.Name] {
		return ToolResult{}, fmt.Errorf("tool %q is outside this skill", call.Name)
	}
	return s.executor.Execute(ctx, call)
}
```

The hard-coded read-tool ceiling is intentional. A malicious or mistaken `policy.json` cannot add `scale_deployment` merely by naming it. In a larger system, that ceiling belongs in a reviewed application policy rather than in a prompt or a downloaded skill file.

> [!CAUTION]
> Load skills from an immutable, reviewed bundle. If an attacker can edit `SKILL.md`, they can influence model decisions; if they can edit `policy.json`, they can request tools up to whatever ceiling Go allows. A skill's markdown is trusted *procedure text* only because you chose its source, not because Markdown is inherently safe.

## Attach the procedure to the model input

The Chapter 4 `DecisionInput` has no procedure field yet. Add `Procedure string` to it. In `OllamaDecider.Decide`, append that field to the existing system message when it is nonempty:

```go
if input.Procedure != "" {
    messages[0].Content += "\nProcedure:\n" + input.Procedure
}
```

Place those lines after the initial `messages` slice is built, before evidence is appended. Do not append retrieved runbook text here; Chapter 15 will treat retrieved content as lower-trust evidence.

The wrapper below injects only the trusted, loaded skill instructions. It does not modify the user's goal:

```go
type SkillDecider struct {
    Base  Decider
    Skill SkillBundle
}

func (d SkillDecider) Decide(
    ctx context.Context, input DecisionInput,
) (Decision, error) {
    if d.Base == nil {
        return Decision{}, errors.New("base decider is required")
    }
    input.Procedure = d.Skill.Instructions
    return d.Base.Decide(ctx, input)
}
```

Append this to `skill_bundle.go`; `context` and `errors` are already imported. Wire the skill into the existing loop:

```go
scope, err := investigator.NewSkillScope(
    skill, registry, registry,
)
if err != nil {
    return err
}
loop := investigator.AgentLoop{
    Catalog: scope,
    Runner: investigator.ToolRunner{Journal: journal, Tools: scope},
    Model: investigator.SkillDecider{Base: model, Skill: skill},
    Filter: filter,
    MaxToolCalls: skill.Policy.MaxCalls,
}
```

This wiring uses the same scope twice on purpose. It restricts both the model's menu and the runner's actual executor. Hiding a tool from the model without restricting `Execute` would leave a route for a malformed or adversarial model response to call it anyway.

## Test the execution boundary

Put this in `skill_bundle_test.go`:

```go
package investigator

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type skillExecutor struct{ calls int }

func (e *skillExecutor) Execute(
	_ context.Context, _ ToolCall,
) (ToolResult, error) {
	e.calls++
	return ToolResult{Source: "test", Text: "ok"}, nil
}

type skillCatalog struct{}

func (skillCatalog) Definitions() []ToolDefinition {
	return []ToolDefinition{
		{Name: "get_pod_status"}, {Name: "get_pod_logs"},
		{Name: "scale_deployment"},
	}
}

func TestSkillScopeCannotGrantWriteTool(t *testing.T) {
	bundle := SkillBundle{Policy: SkillPolicy{
		Name: "restart-investigation", Version: "1.0.0",
		AllowedTools: []string{"get_pod_status"}, MaxCalls: 2,
	}, Instructions: "Read status first."}
	executor := &skillExecutor{}
	scope, err := NewSkillScope(bundle, skillCatalog{}, executor)
	if err != nil {
		t.Fatal(err)
	}
	if len(scope.Definitions()) != 1 {
		t.Fatal("model saw tools outside the skill")
	}
	_, err = scope.Execute(context.Background(), ToolCall{
		Name: "scale_deployment", Arguments: json.RawMessage(`{}`),
	})
	if err == nil || executor.calls != 0 {
		t.Fatal("write tool passed the skill scope")
	}
	bundle.Policy.AllowedTools = []string{"scale_deployment"}
	if _, err := NewSkillScope(bundle, skillCatalog{}, executor); err == nil {
		t.Fatal("skill policy granted a write tool")
	}
}

func TestSkillBundleLoadsAndRejectsUnknownPolicyField(t *testing.T) {
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, "SKILL.md"),
		[]byte("# Restart investigation\nRead status first."), 0600); err != nil {
		t.Fatal(err)
	}
	policy := `{"name":"restart-investigation","version":"1.0.0","allowed_tools":["get_pod_status"],"max_calls":2}`
	if err := os.WriteFile(filepath.Join(dir, "policy.json"),
		[]byte(policy), 0600); err != nil {
		t.Fatal(err)
	}
	loaded, err := LoadSkillBundle(dir)
	if err != nil || !strings.Contains(loaded.Instructions, "Read status") {
		t.Fatalf("bundle=%+v err=%v", loaded, err)
	}
	if err := os.WriteFile(filepath.Join(dir, "policy.json"),
		[]byte(strings.Replace(policy, `"max_calls":2`,
			`"max_calls":2,"shell":true`, 1)), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadSkillBundle(dir); err == nil {
		t.Fatal("unknown policy field was accepted")
	}
}
```

The skill is now more than a prompt file. It has a constrained loader, an explicit model-context route, an execution ceiling, and a test that proves a named write tool cannot slip through. Chapter 15 will add runbook evidence without giving retrieved text the same authority as this reviewed procedure.
