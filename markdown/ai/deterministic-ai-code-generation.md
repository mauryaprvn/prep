# Deterministic AI Code Generation

*A staff engineer's guide to automating, guardrailing, and integrating AI code generation — so it produces trustworthy results without a human reading every line.*

This is not about prompting better. It is about the engineering *around* the model: the harness, the gates, the sandbox, the CI wiring, and the operational discipline that turn a fuzzy generator into a pipeline stage you can trust.

---

## Journey map

| # | Section | Why it exists |
|---|---|---|
| 1 | The reframe | Why interactive prompting doesn't scale, and what "deterministic" can and cannot mean for an LLM. |
| 2 | The generate-verify-gate loop | The spine every reliable codegen system shares. |
| 3 | Pinning the inputs | Determinism starts *before* the model runs. Four inputs to nail down. |
| 4 | Spec-driven & test-driven generation | The work definitions that make codegen gateable. Full Go worked example. |
| 5 | The verification ladder + sandbox | The guardrail layer: cheap-to-expensive checks, run on untrusted code, safely. |
| 6 | Harness vs agent vs PR-native | Scaling the loop — and the determinism cost of each. |
| 7 | Wiring into CI, Git, and batch | Where the loop runs without a human. |
| 8 | Operating it | Evals, cost, observability, and how to roll it out without blast radius. |
| 9 | Decision guide | Which pattern for which job — and when not to automate at all. |

---

## 1. The reframe

### The Tuesday problem

On Monday you ask a model to generate a data-access layer. It comes back clean — typed, parameterized queries, error handling that matches your codebase. You skim it, it looks right, you merge it.

On Tuesday the *same prompt* — run by a teammate, or a scheduled job — against a barely-changed schema returns code that compiles, passes the thin tests you bothered to write, and ships. Three weeks later you discover it silently swallowed a `nil` case, or string-concatenated a query instead of parameterizing it, or imported a helper deleted last sprint. Same prompt. Same model. Different result.

That Monday-to-Tuesday gap is the entire problem. **Interactive use hides it** because *you* are the guardrail — your eyes catch the `nil` bug, your taste rejects the ugly query, your memory knows the helper is gone. The session works because a careful human reviews every token before it counts.

The moment you *automate* — run codegen in CI, on a schedule, across fifty repos, with no human reading every line — that human guardrail is gone. What remains is a component that, given identical inputs, can return materially different outputs. In production engineering we call that **non-deterministic**, and we normally treat it as a bug to hunt down and kill.

### You cannot kill it — so stop trying

Here the non-determinism is not a bug in your code. It is the *nature of the thing you are integrating*. Sampling, model-version rollouts, context-dependent attention, the provider re-tuning weights behind a stable API name: even at `temperature=0` you get no mathematical guarantee of identical output across time. Chasing "make the LLM deterministic" is chasing a unicorn.

So practitioners who run this in production make a different move:

> **You do not make the model deterministic. You make the *system around the model* deterministic.**

The model stays a fuzzy, probabilistic component — you stop fighting that. You wrap it in machinery that *is* deterministic: fixed inputs going in, a fixed battery of checks coming out, and a hard rule that nothing the model produced counts as "done" until those checks pass. The model proposes; the system disposes.

### What "deterministic" means here — precisely

Be exact about the claim, because over-claiming is how teams lose trust:

| Claim | True? | Why |
|---|---|---|
| The model emits identical tokens every run | ❌ No | Irreducible. Don't design for it. |
| The *inputs* to the model are identical every run | ✅ Yes — if you engineer it | Section 3. This is the easy, high-value win. |
| The *verdict* on a candidate is identical every run | ✅ Yes — if checks are hermetic | Section 5. A compiler is deterministic; a test is deterministic. |
| The *outcome of the loop* is stable and trustworthy | ✅ Yes | A worse candidate fails a check and is rejected or retried. **This is the goal.** |

Determinism here is a property of the **pipeline's outcome**, not the model's output. A bad Tuesday candidate still gets *generated* — it just never gets *accepted*. That is the whole trick. Everything below builds the machinery that makes it true.

---

## 2. The generate-verify-gate loop

Almost every production AI-codegen system, however elaborate it looks, is this loop underneath:

```mermaid
flowchart LR
    SPEC[Fixed inputs<br/>spec + prompt<br/>+ model + context] --> GEN
    GEN[1 · Generate<br/>model proposes a candidate] --> VER
    VER[2 · Verify<br/>deterministic checks run] --> DEC{All checks<br/>pass?}
    DEC -- yes --> GATE[3 · Gate<br/>accept / commit / open PR]
    DEC -- no --> RETRY{Retries<br/>left?}
    RETRY -- yes --> GEN
    RETRY -- no --> HUMAN[Escalate to human<br/>or fail the build]
```

Read the three stages as verbs — each is something the system *does*.

**1 · Generate.** The model proposes a candidate. This is the *only* non-deterministic stage, and we draw a hard box around it. Inputs are fixed (Section 3). What comes out is a *suspect*: an unverified draft, never a result. The load-bearing word is **candidate** — nothing the model emits has earned trust yet.

**2 · Verify.** The candidate runs a gauntlet of **deterministic** checks. Every check gives the same verdict every time for the same input: a compiler accepts or rejects; a test passes or fails; a linter's ruleset is fixed. You are deliberately converting a fuzzy artifact into a crisp boolean — *does this candidate satisfy the checks, yes or no* — and a boolean is something a machine can act on without a human.

**3 · Gate.** One decision point, no middle ground. All-green → the candidate is promoted to a real artifact (committed, PR'd, published). Anything red → rejected, full stop. The gate is what makes the system **fail closed**: the default outcome of uncertainty is "no."

The arrows matter as much as the boxes. A failed candidate loops back to Generate carrying the **failure output** — the compiler error, the failing test name, the lint violation. The model retries *with evidence of what went wrong*: the automated cousin of "that didn't compile, here's the error," now done by a script with a hard retry budget. When the budget runs out the loop does not spin forever and does not quietly give up — it **escalates**.

### The gate as an invariant

| | |
|---|---|
| **Invariant** | No artifact reaches `main` without a green verdict from every check in the gauntlet. |
| **Failure mode** | A check is advisory ("warn, don't block"), or a human can override the gate ad hoc. The gate erodes into a suggestion; broken code ships on a busy day. |
| **Design move** | The gate is a single boolean and it is enforced by infrastructure, not etiquette — a nonzero exit code, a required CI status, a branch-protection rule. Overrides require a reviewed config change, not a click. |

The honest weak point is already visible: the loop is only as good as its **inputs** and its **checks**. Sloppy inputs → automated production of garbage. A thin gauntlet → a broken candidate strolls through the gate. The next two sections harden exactly those.

---

## 3. Pinning the inputs

The Generate box is the only non-deterministic *stage* — but it has **four inputs**, and every input you leave floating is a second non-deterministic knob you bolted on yourself. The model varies because it is a model; that is physics. Your inputs vary because you forgot to nail them down; that is negligence — and it is the easy 80% of the win.

You would never call a function whose arguments silently change between runs and then act surprised. These four inputs are those arguments.

| Input | If left floating | Pin it by |
|---|---|---|
| **The spec** — what to build | "Make a user service" means something different every time a human types it; the model fills gaps differently each run. | A **versioned artifact** in the repo: an OpenAPI/JSON schema, a typed interface, a `spec.md` with acceptance criteria. Spec is the source of truth; code is its compiled output. |
| **The prompt** — how you ask | An ad-hoc prompt in a chat box is invisible, unreviewable, and gone tomorrow. | **Prompt-as-code**: a template file, version-controlled, code-reviewed, variables filled by the harness — not by a human typing prose. |
| **The model** — who answers | A floating alias (`latest`, `*-default`) silently re-points; the provider ships a new checkpoint and your Tuesday is a *different model's* Tuesday. | An **exact version string** (e.g. `claude-sonnet-4-6`) in config. Upgrades become a deliberate, reviewed, separately-tested commit. |
| **The context** — what it sees | RAG retrieval, "current" file contents, timestamps, an unsorted directory listing — all drift between runs and drag the output with them. | **Freeze and order**: pin retrieval to a commit SHA, sort file lists, strip wall-clock timestamps, assemble context with a deterministic builder. |

The through-line in the right column is identical for all four: **put it in version control.** That is the actual mechanism. Once the spec, the prompt, the model ID, and the context-builder all live in Git, a codegen run stops being a vibe and becomes a **build** — it has a commit hash, you can point at the exact inputs behind any artifact, re-run them, and diff the result.

This isolation is what makes Verify *meaningful*. If inputs drift, a failed check can never tell you whether the model regressed or you simply fed it something new. Pin the inputs and any variation you see is the model's and nothing else's.

> **Staff note — the strategic payoff.** When the *spec* is the versioned source of truth and code is its output, you have inverted the usual relationship. You no longer hand-maintain generated code — you maintain the spec and *regenerate*. The code becomes disposable; the spec becomes the asset. This is why the most reliable codegen jobs target **spec-shaped problems** — clients, types, boilerplate, migrations, adapters — rather than open-ended "write me a feature."

---

## 4. Spec-driven & test-driven generation

A spec only helps if it is **unambiguous enough to gate against**. Three spec shapes, ordered by how mechanically you can verify them:

| Spec shape | Example | Verified by | Best for |
|---|---|---|---|
| **Schema** | OpenAPI, Protobuf, JSON Schema, SQL DDL | Structural conformance + generated-code compiles | Clients, types, serializers, migrations |
| **Tests** | A `_test.go` file written before the code | The tests pass | Pure functions, algorithms, business rules |
| **Prose + criteria** | `spec.md` with acceptance bullets | LLM-judge against the criteria + whatever tests exist | Features where structure is loose |

The reliability of the whole loop tracks this table top-to-bottom. **Schema-driven** is the most deterministic (a missing field is a structural fact). **Test-driven** is close behind (a failing test is a structural fact). **Prose-driven** is the weakest — verification leans on a fuzzy judge — so you reserve it for work that genuinely cannot be pinned down, and you still bolt on every mechanical check you can.

The pattern below — **the spec is a signature plus tests; the model fills the body** — is the most reliable codegen job in production today, because the spec is unambiguous and the gauntlet is total.

### Worked example — implement-from-spec, in Go

**Repo layout**

```text
billing/
  proration.go            # spec: signature + doc, body is a stub
  proration_test.go       # spec: executable acceptance criteria
prompts/
  implement.tmpl          # prompt-as-code (Go text/template)
codegen.yaml              # pinned model, retry budget, verify commands
harness/
  main.go                 # the generate-verify-gate loop
.github/workflows/
  codegen.yml             # CI wiring
```

**The spec — a stub the model must fill**

```go
// billing/proration.go
package billing

// ProratedCharge returns the charge in cents for a partial billing cycle.
// It rounds half-to-even. It returns an error if daysUsed is negative or
// exceeds daysInCycle, or if daysInCycle is not positive.
func ProratedCharge(monthlyCents, daysUsed, daysInCycle int) (int, error) {
	panic("not implemented") // CODEGEN-TARGET
}
```

```go
// billing/proration_test.go — the executable half of the spec
package billing

import "testing"

func TestProratedCharge(t *testing.T) {
	tests := []struct {
		name                                string
		monthlyCents, daysUsed, daysInCycle int
		want                                int
		wantErr                             bool
	}{
		{"full cycle", 3000, 30, 30, 3000, false},
		{"half cycle", 3000, 15, 30, 1500, false},
		{"rounds half to even", 999, 1, 30, 33, false},
		{"rejects negative days", 3000, -1, 30, 0, true},
		{"rejects overflow", 3000, 31, 30, 0, true},
		{"rejects zero cycle", 3000, 0, 0, 0, true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := ProratedCharge(tt.monthlyCents, tt.daysUsed, tt.daysInCycle)
			if (err != nil) != tt.wantErr {
				t.Fatalf("err = %v, wantErr = %v", err, tt.wantErr)
			}
			if !tt.wantErr && got != tt.want {
				t.Errorf("got %d, want %d", got, tt.want)
			}
		})
	}
}
```

The `// CODEGEN-TARGET` marker is how the harness finds work. The tests are not an afterthought — they *are* the spec. Anything satisfying all six cases is, by definition, acceptable.

**Prompt-as-code** (`prompts/implement.tmpl`, Go `text/template` syntax)

```text
Implement the function marked `// CODEGEN-TARGET` in the Go file below.

Rules:
- Return ONLY the complete file contents. No prose, no markdown fences.
- Change only the target function body. Touch nothing else.
- Add only imports you actually use.

File: {{.TargetPath}}
{{.TargetSource}}
{{if .LastError}}
Your previous attempt failed these checks. Fix the root cause — do not paper over it:
{{.LastError}}
{{end}}
```

The `LastError` block is the retry loop's feedback channel: the gauntlet's failure output fed straight back in.

**Pinned config** (`codegen.yaml`)

```yaml
model: claude-sonnet-4-6        # exact version string, never an alias
temperature: 0                  # removes needless variance (not a determinism guarantee)
max_retries: 3                  # hard budget — the loop cannot spin forever
target: billing/proration.go
verify:                         # the gauntlet, cheap checks first
  - ["go", "build", "./billing/..."]
  - ["golangci-lint", "run", "./billing/..."]
  - ["go", "test", "./billing/..."]
```

### The harness — the loop, in Go

```go
// harness/main.go
package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"text/template"
	"time"

	"gopkg.in/yaml.v3"
)

type Config struct {
	Model      string     `yaml:"model"`
	Temp       float64    `yaml:"temperature"`
	MaxRetries int        `yaml:"max_retries"`
	Target     string     `yaml:"target"`
	Verify     [][]string `yaml:"verify"`
}

type promptData struct {
	TargetPath, TargetSource, LastError string
}

func loadConfig(path string) (Config, error) {
	var c Config
	b, err := os.ReadFile(path)
	if err != nil {
		return c, err
	}
	return c, yaml.Unmarshal(b, &c)
}

func renderPrompt(d promptData) (string, error) {
	tmpl, err := template.ParseFiles("prompts/implement.tmpl")
	if err != nil {
		return "", err
	}
	var buf bytes.Buffer
	if err := tmpl.Execute(&buf, d); err != nil {
		return "", err
	}
	return buf.String(), nil
}

// generate is the ONLY non-deterministic stage. Raw HTTP keeps the harness
// dependency-light and stable across SDK versions.
func generate(ctx context.Context, cfg Config, prompt string) (string, error) {
	body, _ := json.Marshal(map[string]any{
		"model":       cfg.Model,
		"max_tokens":  2000,
		"temperature": cfg.Temp,
		"messages":    []map[string]string{{"role": "user", "content": prompt}},
	})
	req, _ := http.NewRequestWithContext(ctx, "POST",
		"https://api.anthropic.com/v1/messages", bytes.NewReader(body))
	req.Header.Set("x-api-key", os.Getenv("ANTHROPIC_API_KEY"))
	req.Header.Set("anthropic-version", "2023-06-01")
	req.Header.Set("content-type", "application/json")

	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return "", err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return "", fmt.Errorf("api status %d", resp.StatusCode)
	}
	var out struct {
		Content []struct {
			Text string `json:"text"`
		} `json:"content"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return "", err
	}
	if len(out.Content) == 0 {
		return "", fmt.Errorf("empty model response")
	}
	return out.Content[0].Text, nil
}

// verify runs the gauntlet. It is pure determinism: each command's exit code
// is the verdict. Returns ok plus the combined output of the FIRST failure.
func verify(cfg Config) (bool, string) {
	for _, cmd := range cfg.Verify {
		c := exec.Command(cmd[0], cmd[1:]...)
		out, err := c.CombinedOutput()
		if err != nil {
			return false, fmt.Sprintf("$ %v\n%s", cmd, out)
		}
	}
	return true, ""
}

func main() {
	cfg, err := loadConfig("codegen.yaml")
	if err != nil {
		fmt.Println("config:", err)
		os.Exit(2)
	}
	original, err := os.ReadFile(cfg.Target)
	if err != nil {
		fmt.Println("read target:", err)
		os.Exit(2)
	}

	var lastError string
	for attempt := 1; attempt <= cfg.MaxRetries; attempt++ {
		prompt, err := renderPrompt(promptData{
			TargetPath: cfg.Target, TargetSource: string(original), LastError: lastError,
		})
		if err != nil {
			fmt.Println("render prompt:", err)
			os.Exit(2)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
		candidate, err := generate(ctx, cfg, prompt)
		cancel()
		if err != nil {
			fmt.Printf("attempt %d: generate failed: %v\n", attempt, err)
			lastError = err.Error()
			continue
		}

		os.WriteFile(cfg.Target, []byte(candidate), 0o644) // apply candidate
		ok, output := verify(cfg)                          // run the gauntlet

		if ok {
			fmt.Printf("PASS on attempt %d\n", attempt) // GATE: accept
			os.Exit(0)
		}
		fmt.Printf("attempt %d failed:\n%s\n", attempt, output)
		lastError = output
		os.WriteFile(cfg.Target, original, 0o644) // roll back before retry
	}

	os.WriteFile(cfg.Target, original, 0o644)
	fmt.Println("FAIL: retry budget exhausted") // GATE: fail closed
	os.Exit(1)
}
```

Read it against the loop. `generate` is the only fuzzy function. `verify` is pure determinism — subprocesses and exit codes, a boolean. `main` is the gate: `os.Exit(0)` accepts, `os.Exit(1)` fails closed, the `for` loop is the bounded retry with `lastError` carrying evidence back. Note **roll back before retry** — every attempt starts from the clean stub, so a bad candidate can never contaminate the next one.

You need not write this yourself: **Aider** (`aider --message ... --test-cmd ...`), the **Codex CLI**, and **Claude Code in non-interactive mode** (`claude -p "..."`) *are* this loop, pre-built, and drop into the same CI step. The harness is worth understanding because those tools are it — once you see the three stages, none of them is magic.

---

## 5. The verification ladder + sandbox

The example's gauntlet was three lines because the spec arrived with tests. Real work is rarely that lucky. The **verification ladder** is the full menu — order it cheap-and-high-signal first, so failures are caught fast and cheap.

| Rung | Check | Go tooling | Cost | Catches |
|---|---|---|---|---|
| 0 | Format | `gofmt -l` / `gofumpt` | ms | Style drift, non-canonical code |
| 1 | Compile | `go build ./...` | s | Doesn't exist, won't build |
| 2 | Static analysis | `go vet`, `staticcheck`, `golangci-lint` | s | Nil derefs, shadowing, suspicious constructs |
| 3 | Unit tests | `go test ./...` | s–min | Wrong behavior vs the spec |
| 4 | Race / concurrency | `go test -race` | min | Data races the happy path hides |
| 5 | Property tests | `pgregory.net/rapid`, `testing/quick` | min | Edge cases your examples missed |
| 6 | Golden / snapshot | golden files + `-update` flag | s | Unintended output drift |
| 7 | Mutation testing | `gremlins`, `go-mutesting` | min–hr | **Tests that don't actually test** |
| 8 | Semantic / LLM-judge | a judge model + rubric | s + $ | Correctness no test can express |

Three staff-level subtleties make or break this ladder:

**Rung 0's exit-code trap.** `gofmt -l` *prints* unformatted files but still **exits 0**. If your harness keys off exit codes, a formatting failure passes silently. Either wrap it (`test -z "$(gofmt -l .)"`) or let `golangci-lint` — which exits nonzero on any issue, formatting included — own that rung. This is the general lesson: **audit every check for honest exit codes** before you trust it in a gate.

**Rung 7 verifies the verifier.** When the model writes both the code *and* the tests, "tests pass" proves nothing — it may have written tests that assert nothing. Mutation testing deliberately breaks the code and checks the tests notice. It is too slow per-generation; run it **nightly against the test suite itself** as a meta-gate. A low mutation score means your whole ladder is theater.

**Rung 8 is fuzzy — quarantine it.** An LLM judge is itself non-deterministic, so it can never be your *only* gate on a path. Make it deterministic-enough — `temperature=0`, a fixed rubric, best-of-N majority vote, a pinned judge model — and treat its verdict as **advisory** (posted as a PR comment) unless every mechanical rung (0–7) has already passed. The fuzzy check never overrides the crisp ones; it only adds an opinion on top of them.

> **Hermetic verification.** The gate is only deterministic if the *checks* are. Pin tool versions (a new `staticcheck` adds rules and flips verdicts), forbid network access during tests, ban wall-clock and randomness without a fixed seed, and sort any output you snapshot. A flaky check is worse than no check: it trains everyone to ignore red.

### The sandbox — where the gauntlet runs

Rungs 1–8 **execute code the model wrote.** That code is untrusted by definition. A generated test with `os.RemoveAll("/")`, an `init()` that phones home, a build step that reads `~/.aws/credentials` — none of that is hypothetical when you run codegen across many repos unattended. The gauntlet must run in a sandbox.

| Control | Why | How |
|---|---|---|
| **Ephemeral & isolated** | A candidate must not see or corrupt anything beyond its own run. | Fresh container per run; destroy on exit. gVisor / Firecracker / Kata for a real kernel boundary. |
| **No network egress** | Stops exfiltration and "download a backdoor" supply-chain moves. | `--network none`; if deps are needed, a pinned, allow-listed proxy only. |
| **Resource limits** | An infinite loop or fork bomb must not take down the runner. | cgroup CPU/memory caps; wall-clock timeout on every check. |
| **Least privilege** | No standing credentials for the model's code to find. | Non-root user, read-only root FS, no cloud metadata, no secrets mounted. |
| **Write scope fenced** | A candidate edits only its target; no touching CI config or `go.mod`. | Restrict the diff to allow-listed paths; reject candidates that stray. |

The harness's job is to **execute** the candidate; the sandbox's job is to make that execution *not matter* if the candidate is hostile or simply wrong. Treat every candidate as potentially malicious, not because the model is adversarial, but because "untrusted code, run automatically" is exactly the threat model your security team already has a name for.

---

## 6. Harness vs agent vs PR-native

The scripted harness in Section 4 has the strongest property available: **deterministic control flow.** The *sequence of steps* is fixed Go code; the model only ever occupies one node. But a fixed script can only do spec-shaped work. Larger or vaguer tasks pull teams toward agents — and that pull has a determinism cost worth pricing explicitly.

| Pattern | Who drives control flow | Determinism | Use it for |
|---|---|---|---|
| **Scripted harness** | Your code. Fixed steps. | **Outcome + path deterministic.** The model occupies one node. | Spec-shaped, repeatable jobs: clients, types, migrations, implement-from-spec, codemods. |
| **Bounded agent** | The model. It plans and calls tools (read, edit, run) in a loop. | **Path non-deterministic, outcome still gateable.** | Multi-file changes, ambiguous tasks, exploration. |
| **PR-native async agent** | The model, triggered by an issue/label/CI event, runs in the cloud, opens a PR. | Same as bounded agent; the **gate is CI on the resulting PR**. | Backlog burn-down, "good first issue" automation, fleet-wide changes. |

The key realization: **moving right loses determinism of the *path*, never of the *outcome*.** An agent can wander — read ten files, try three approaches, backtrack — and that wandering is not reproducible. But the outcome is still whatever survives the gate. So you wrap an agent in the *exact same Section 2 loop*: its final diff is a **candidate**, and it faces the identical Section 5 gauntlet in the identical sandbox.

What changes with agents is what you must additionally constrain, because the model now also controls *actions*:

- **Tool allow-listing** — the agent may run `go test`, never `curl` or `git push`. Whitelist, don't blacklist.
- **Step budgets** — a hard cap on tool calls / tokens / wall-clock, mirroring the harness's `max_retries`. Agents that can loop, will.
- **Plan-then-apply** — make the agent emit a plan artifact first; gate or human-approve the *plan*, then let it execute. This re-inserts a deterministic checkpoint into a non-deterministic process.
- **The diff is still a candidate** — never let an agent self-merge. Its output lands on a branch and faces the gate like any other.

**Staff guidance:** reach for the rightmost pattern that the job *requires*, not the one that looks most capable. A migration that a scripted harness can do should never be handed to an agent — you would trade reproducibility for nothing. Determinism is a budget; spend it only where the task genuinely needs the autonomy.

---

## 7. Wiring into CI, Git, and batch

The loop becomes *automation* only when something other than a human starts it. Three trigger surfaces, increasing in blast radius:

**Per-change (CI on push).** The harness runs as a CI job; a nonzero exit fails the build. Generated output lands on a bot branch and opens a PR — it never commits to `main` directly.

```yaml
# .github/workflows/codegen.yml
name: codegen
on:
  push:
    paths: ["billing/**", "prompts/**", "codegen.yaml"]

jobs:
  implement:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-go@v5
        with: { go-version: "1.23" }
      - run: |
          go install github.com/golangci/golangci-lint/cmd/golangci-lint@v1.61.0
      - name: generate-verify-gate
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
        run: go run ./harness          # nonzero exit => job fails => nothing merges
      - name: open PR with the result
        if: success()
        env:
          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: |
          git config user.name  "codegen-bot"
          git config user.email "codegen-bot@users.noreply.github.com"
          git checkout -b "codegen/${{ github.run_id }}"
          git commit -am "codegen: implement from spec"
          git push -u origin HEAD
          gh pr create --fill --label codegen
```

**Scheduled (cron).** The same job on `schedule:`, scanning for `// CODEGEN-TARGET` markers or stale generated files. This is the "regenerate the world nightly" model.

**Event-driven (issue label).** An issue tagged `codegen` triggers a PR-native agent. This is where Section 6's bounded-agent guardrails apply.

Three things hold across all three triggers:

- **Branch protection is the *real* gate.** The harness's `os.Exit(1)` is the inner gate; a required, non-overridable status check on `main` is the outer one. Pinning relies on infrastructure, not on the bot behaving.
- **Idempotency.** Re-running on an already-satisfied target must be a clean no-op (the `// CODEGEN-TARGET` marker is gone → nothing to do). Without this, schedules and retries duplicate PRs.
- **Batch = the same job in a fan-out.** "Across fifty repos" is one matrix job, one shared pinned config, one dashboard. Per-repo overrides are config, never forked harness code.

---

## 8. Operating it

Shipping the loop is the start. Running it as a dependable system needs four operational disciplines.

**Evals — regression tests for the *system*, not the model.** Keep a fixed, version-controlled set of codegen tasks with known-good gates. On every change to the harness, the prompt template, or the model ID, run the whole set and measure the **pass rate** and **mean attempts-to-green**. This is the meta-gate: a prompt tweak that helps one case and quietly breaks five is caught here, before production. You are not evaluating the model in the abstract — you are evaluating *your pipeline*.

**Cost — make spend fail-closed too.** Each retry is tokens; each agent step is more. Set a per-run cost ceiling that aborts the job (a budget is just another gate). Order the ladder cheap-first so most failures never reach an expensive rung. Cache aggressively: prompt caching for the stable spec/context prefix, and skip generation entirely when inputs hash-match a prior green run.

**Observability — every run is a build, so log it like one.** Persist, per attempt: the rendered prompt, the raw candidate, every check's output, token cost, and wall-clock. Tag with a trace ID. When a Tuesday goes wrong you must be able to answer "what *exactly* did the model see, and which rung rejected it" — and a non-reproducible incident is an unfixable one. Track over time: pass rate, attempts-to-green, cost-per-merged-PR, escalation rate. A rising escalation rate is your early warning that a spec, a prompt, or a model upgrade has drifted.

**Rollout — earn autonomy in stages.** Never point a fresh codegen loop straight at `main`.

```mermaid
flowchart LR
    S[Shadow<br/>run, log, merge nothing] --> A[Advisory<br/>open PRs, humans review all]
    A --> G[Gated<br/>auto-merge only if every check is green]
    G --> AU[Autonomous<br/>green PRs merge unattended]
```

Move a task to the next stage only when the prior stage's metrics are boring. Start with the lowest-blast-radius work — boilerplate, types, test scaffolds — and treat **model upgrades as deploys**: pin, run the eval suite, canary on a slice of traffic, then promote. The pinned model ID from Section 3 is what makes that canary possible.

---

## 9. Decision guide

**Which pattern for which job:**

| The task | Pattern | Spec shape |
|---|---|---|
| Typed client / serializer / DTOs | Scripted harness | Schema (OpenAPI/Protobuf) |
| DB migration from a schema diff | Scripted harness | Schema (DDL) |
| Implement a pure function / business rule | Scripted harness | Tests |
| Large-scale mechanical refactor (codemod) | Scripted harness + AST tool | Tests + golden files |
| Multi-file feature, ambiguous edges | Bounded agent | Prose criteria + tests |
| Backlog of small well-scoped issues | PR-native async agent | Issue text + tests |
| One-off exploration / "what would this take" | Interactive session | — (not automation) |

**When *not* to automate codegen — be honest about these:**

- **You cannot write a gate for it.** No schema, no tests, no rubric → no deterministic verdict → no automation. Make it gateable first, or keep it interactive.
- **The blast radius dwarfs the toil saved.** Auth, payments, crypto, anything one bad merge ruins. Automate the *scaffold*, gate the *substance* through a human.
- **The spec is the actual work.** If 90% of the effort is deciding *what* to build, codegen automates the cheap 10%. Do the thinking; the typing was never the bottleneck.
- **Verification costs more than doing it.** If a correct gauntlet is harder to build than just writing the code, write the code.

### The one-paragraph version

You cannot make the model deterministic, so you make the **system** deterministic. Pin the four inputs (spec, prompt, model, context) so every run is a reproducible build. Wrap the model in the **generate-verify-gate loop**: it only ever proposes *candidates*, a hermetic verification ladder turns each candidate into a crisp boolean, and a fail-closed gate — enforced by branch protection, not etiquette — accepts only green. Run the gauntlet in a sandbox because it executes untrusted code. Reach for agents only when a scripted harness genuinely cannot do the job, and gate their output identically. Then operate it like any production system: eval the pipeline on every change, budget cost, log every run as a build, and earn autonomy in stages. The model stays fuzzy forever. The pipeline around it is what you make trustworthy.
