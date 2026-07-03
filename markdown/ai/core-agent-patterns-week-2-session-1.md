# Core AI Agent Patterns

Week 2, Session 1. A practical tutorial on how agents observe, reason, plan, act, persist context, resume long work, and involve humans before risky actions.

This session is about the step beyond a single LLM call. A single call answers from the prompt it was given. An agent keeps moving: it reads state, chooses an action, calls tools, records results, decides whether to continue, and stops only when the harness or the task definition says it is done.

The hard truth: most failed agents are not failed models. They are vague loops. The model was allowed to wander, tools returned too much context, the state lived only in chat history, and nobody wrote a stop condition sharper than "finish the task."

Runnable companion lab:

```text
cd markdown/ai/assets/core-agent-patterns-week-2-session-1/go-agent-patterns-lab
go run . --reset all
```

The lab uses only the Go standard library. It demonstrates seven small prototypes:

| Demo | Command | Pattern |
| --- | --- | --- |
| 1 | `go run . ota` | Observe-Think-Act |
| 2 | `go run . ralph` | Fresh-context checkpoint loop |
| 3 | `go run . react` | ReAct trace |
| 4 | `go run . plan` | Plan and Execute |
| 5 | `go run . fs` | File system as context |
| 6 | `go run . checkpoint` then `go run . resume` | Checkpoint and Resume |
| 7 | `go run . paper` then `go run . --approve paper` | Paper to Code Agent with Human in the Loop |

## Journey Map

We will build the idea in one direction.

First, an agent is only a loop. Then the loop gets structure: observe, think, act. Then it gets traceability through ReAct. Then it gets foresight through Plan and Execute. Once the loop can run more than a few seconds, we need durable context, checkpoints, and human approval gates. Finally, we put the pieces together as a Paper to Code Agent: it reads a design paper, writes a plan, waits for approval, and generates a tiny service skeleton.

The unspoken design lesson is that "agent" is not one pattern. It is a stack of patterns:

| Layer | What it controls | Examples |
| --- | --- | --- |
| Inner reasoning loop | How the model chooses the next move | Observe-Think-Act, ReAct, Plan and Execute |
| Runtime harness | What code is allowed to happen | tool validation, budgets, sandboxing |
| Durable state | What survives context loss | files, checkpoints, artifacts |
| Governance | When the agent must stop and ask | human approval, review gates, escalation |

If you mix these layers, debugging gets muddy. ReAct will not fix missing persistence. Checkpoints will not fix a bad plan. A human approval gate will not save you if the agent never exposes the risky action clearly.

## Beat 1: A Single LLM Call Is A Sentence, An Agent Is A Loop

Start with the smallest contrast.

A single model call is like asking a smart person one question with one sheet of paper in front of them. The model reads the prompt, predicts an answer, and stops. That is enough for summarization, drafting, classification, and many Q&A tasks.

An agent is what happens when the model is allowed to take another step after the first answer. It can inspect a file, run a search, write a plan, call a tool, observe the result, and then choose the next action. The model is no longer just answering. It is scheduling work.

That sounds powerful, but the power is exactly where the danger lives. Once the model can decide the next step, your system needs a loop controller.

```text
user goal
   |
   v
assemble context
   |
   v
model chooses next move
   |
   +--> final answer     -> return
   |
   +--> tool/action      -> validate -> execute -> record observation
                                  ^                         |
                                  |                         v
                                  +------ continue? --------+
```

The loop controller owns the boring parts that make the system reliable: maximum iterations, maximum cost, allowed tools, timeouts, state writes, tool result size, and stop conditions. The model can propose. The runtime decides.

Here is the shape in Go:

```go
type StepResult struct {
	Done        bool
	FinalAnswer string
	Action      *Action
}

func RunAgent(ctx context.Context, goal string, budget Budget) (string, error) {
	state := NewState(goal)
	for budget.AllowNextStep(state) {
		input := AssembleInput(state)
		next, err := ModelChooseNextStep(ctx, input)
		if err != nil {
			return "", err
		}
		if next.Done {
			return next.FinalAnswer, nil
		}
		result, err := DispatchAction(ctx, next.Action)
		state.Record(next.Action, result, err)
	}
	return state.PartialAnswer(), ErrBudgetExhausted
}
```

This code hides the model call, but it exposes the real architecture. The agent is not "the LLM." The agent is the loop, the model, the tools, the state, and the budget working together.

## Beat 2: Observe-Think-Act Is The Smallest Useful Agent Pattern

Once you see the loop, split one iteration into three moves.

Observe means the agent reads the current state of the world. That could be a user message, a file tree, a failing test, a Jira ticket, logs, a retrieved document, or a prior checkpoint.

Think means the agent decides what the observation implies. Thinking is not magic. In production, it should usually produce a small structured decision: continue, call a tool, ask for help, or finish.

Act means the runtime performs one validated operation. The action can be a read, write, search, test run, API call, ticket update, or user-facing response.

```text
Observe: out/ota-plan.md is missing.
Think: the smallest useful next action is to write the plan.
Act: write out/ota-plan.md.
```

Run it:

```text
cd markdown/ai/assets/core-agent-patterns-week-2-session-1/go-agent-patterns-lab
go run . --reset ota
```

The demo does not use a real model because the point is the control flow. A real model would fill in the `Think` step. Your runtime would still own the file write.

```go
obs, err := observeWorkspace(lab)
if err != nil {
	return err
}

action := "write out/ota-plan.md"
if fileExists(filepath.Join(lab.Root, "out", "ota-plan.md")) {
	action = "finish because out/ota-plan.md already exists"
}

fmt.Println("Observe:", obs)
fmt.Println("Think:", action)

if strings.HasPrefix(action, "write ") {
	return writeRelative(lab, "out/ota-plan.md", planMarkdown)
}
```

The first practical lesson is not "make the model smarter." It is "make each iteration small enough that you can inspect it." If an agent goes from vague goal to code changes in one invisible leap, you do not have an agent you can operate. You have a slot machine with a nice prompt.

## Beat 3: ReAct Adds A Trace You Can Debug

Observe-Think-Act gives the loop its skeleton. ReAct gives it a visible trace.

ReAct stands for reasoning and acting. The useful version is not that you expose private chain-of-thought to users. The useful version is that each step has a concise public rationale, a concrete action, and an observation from the environment.

```text
Thought: I need evidence before I generate code.
Action: read_file(sample-paper.md)
Observation: The paper asks for POST /convert and an approval gate.

Thought: The next useful artifact is a contract, not source code.
Action: write_file(out/react-contract.md)
Observation: The contract now names route, input, output, and risks.
```

Run it:

```text
go run . --reset react
```

The trace is not decorative. It gives you a review surface. If the agent reads the wrong file, you see it. If the agent chooses a destructive action too early, you see it. If the agent repeats the same action, you can stop it.

In code, keep the trace explicit:

```go
type Trace struct {
	Thought     string
	Action      string
	Observation string
}

traces := []Trace{
	{
		Thought:     "I need evidence before I generate code.",
		Action:      "read_file(sample-paper.md)",
		Observation: "The paper asks for POST /convert and an approval gate.",
	},
}
```

The weakness of ReAct is also visible here. It is local. It helps the next step be grounded, but it does not guarantee the whole task is efficient. A ReAct agent can still read five files, change its mind, read the same files again, and burn the budget while looking thoughtful at each step.

That limitation leads to the next pattern.

## Beat 4: Plan And Execute Separates Strategy From Motion

ReAct asks, "what should I do next?" Plan and Execute asks, "what sequence would solve this task before I start moving?"

That difference matters when the task has dependencies. If the agent needs to read a paper, extract requirements, write a plan, get approval, generate code, and run a compile check, a plan makes the expected path visible before the first risky action happens.

```text
Plan:
  P1 Extract product promise.
  P2 Extract API route.
  P3 Write prototype README.

Execute:
  Run P1.
  Run P2.
  Run P3.
```

Run it:

```text
go run . --reset plan
```

The practical shape is simple:

```go
plan := []PlanStep{
	{ID: "P1", Title: "Extract product promise", Status: "todo"},
	{ID: "P2", Title: "Extract API route", Status: "todo"},
	{ID: "P3", Title: "Write prototype README", Status: "todo"},
}

for i := range plan {
	err := ExecuteStep(ctx, plan[i])
	if err != nil {
		return err
	}
	plan[i].Status = "done"
}
```

Plan and Execute is not automatically better than ReAct. For open-ended exploration, a rigid plan can be fake confidence. For implementation work, migrations, multi-file edits, and anything requiring review, planning usually pays for itself because it exposes intent before side effects.

The staff-level question is: "What changes if the plan is wrong?" If the answer is "the agent will damage real state," then the plan needs review, sandboxing, or both.

## Beat 5: The Ralph Loop Is An Outer Reliability Loop

Now separate a useful but often-confused idea.

"Ralph Loop" is not a standard reasoning pattern like ReAct. Current public writeups use the name around Ralph or Ralph Wiggum style agent workflows, where a fresh worker repeatedly picks up durable task state, does bounded work, writes progress, and hands off to the next run. See [Ralph CLI's Ralph Loop](https://ralph-cli.dev/docs/core-concepts/ralph-loop/) and [AgentPatterns' Ralph Wiggum Loop](https://agentpatterns.ai/agent-design/ralph-wiggum-loop/) for the naming context.

That is not inner cognition. It is process supervision.

```text
worker starts with fresh context
   |
   v
reads checkpoint and artifacts
   |
   v
does one bounded step
   |
   v
writes checkpoint and handoff
   |
   v
exits
```

Run it a few times:

```text
go run . --reset ralph
go run . ralph
go run . ralph
```

Each run reloads `.agent-state/ralph.json`, performs one step, writes progress, and exits. That is the whole point. The next worker does not need the previous chat transcript because the real state lives in durable files.

```go
cp, err := loadOrNewCheckpoint(statePath, goal)
if err != nil {
	return err
}

step := &cp.Plan[cp.CurrentStep]
err = ExecuteOneStep(ctx, step)
if err != nil {
	return err
}

step.Status = "done"
cp.CurrentStep++
cp.UpdatedAt = time.Now().Format(time.RFC3339)
return saveJSON(statePath, cp)
```

The unspoken truth: a fresh-context loop is only as good as the checkpoint schema. If the agent writes vague handoff notes like "continue from here," the next worker inherits confusion. Good checkpoints record goal, plan, current step, completed artifacts, open questions, blockers, and approval state.

## Beat 6: File System As Context Turns Memory Into An Interface

Once an agent can resume, the file system becomes more than storage. It becomes a context API.

Chat history is convenient but unstable. It gets summarized, truncated, hidden behind UI boundaries, or lost when the process restarts. Files are explicit. A plan file can be reviewed. A checkpoint can be parsed. A generated artifact can be diffed. A decision log can be audited later.

Run it:

```text
go run . --reset fs
```

The demo writes three durable context files:

```text
.agent-state/facts.json
.agent-state/decision-log.md
.agent-state/todo.md
```

Then it builds a context pack from those files. This is the operational move: do not stuff every fact into every prompt forever. Store durable facts in stable files, then load only the files relevant to the next step.

```go
files := []string{
	".agent-state/facts.json",
	".agent-state/decision-log.md",
	".agent-state/todo.md",
}

pack, err := buildContextPack(lab, files)
if err != nil {
	return err
}
input := AssemblePrompt(goal, pack)
```

The file system does not make an agent intelligent by itself. It makes the agent inspectable. That is the property you are buying.

Bad filesystem context:

```text
notes.txt
scratch.md
final2.md
summary-latest.md
```

Good filesystem context:

```text
.agent-state/
  checkpoint.json
  facts.json
  decision-log.md
  approvals.json
out/
  paper-to-code-plan.md
  sketchflow_service.go
```

The difference is not aesthetics. The second layout tells a future agent what is state, what is output, and what needs human trust.

## Beat 7: Checkpoint And Resume Makes Long Work Honest

Long-running agents fail in ordinary ways. The process dies. The model hits a context limit. A tool times out. A user goes offline. A reviewer pauses the task. If the only state is chat history, the agent cannot resume reliably.

A checkpoint is a compact contract for continuation.

```go
type Checkpoint struct {
	RunID        string        `json:"run_id"`
	Goal         string        `json:"goal"`
	CurrentStep  int           `json:"current_step"`
	Plan         []PlanStep    `json:"plan"`
	Observations []Observation `json:"observations"`
	Done         bool          `json:"done"`
	WaitingOn    string        `json:"waiting_on,omitempty"`
	UpdatedAt    string        `json:"updated_at"`
}
```

Run the first half:

```text
go run . --reset checkpoint
```

Then resume:

```text
go run . resume
```

The second command does not "remember" because of conversation magic. It reads `.agent-state/checkpoint.json`, sees the next incomplete step, writes `out/resume-summary.md`, and marks the checkpoint complete.

That is the key design move. Resume should be a normal code path, not an emergency reconstruction. If your long-running agent cannot resume from its checkpoint in a clean process, then the checkpoint is theater.

## Beat 8: Human In The Loop Is A Control Boundary, Not A Button

Human in the Loop often gets reduced to a UI prompt: approve or reject. That misses the system design point.

A human gate is a control boundary. It says: before this class of action crosses from reversible to risky, stop the loop, write down the intended action, show the diff or plan, and wait for explicit approval.

For a coding agent, risky actions include:

| Action | Why it needs a gate |
| --- | --- |
| Overwriting generated code | It can destroy useful work |
| Updating external tickets | It creates visible organizational state |
| Running production commands | It can change live systems |
| Sending messages as the user | It can create social or compliance risk |

The Paper to Code demo includes this gate. First run it without approval:

```text
go run . --reset paper
```

It writes a plan and stops:

```text
Approval required. Review out/paper-to-code-plan.md, then run `go run . --approve paper`.
```

Then approve:

```text
go run . --approve paper
```

That second run writes generated source files. The gate is not just a pause. It is a durable state transition.

```go
if !approve {
	cp := Checkpoint{
		RunID:     "paper-to-code",
		Goal:      "Generate code from sample-paper.md",
		WaitingOn: "human approval to write generated source files",
	}
	return saveJSON(".agent-state/paper-to-code-approval.json", cp)
}

return writeRelative(lab, "out/sketchflow_service.go", generatedService())
```

The sharp version of Human in the Loop is not "ask the user whenever nervous." That creates interruption fatigue. The sharp version is "define which actions require trust, capture the exact proposed action, and resume only after approval."

## Beat 9: Paper To Code Agent, From System Design To Prototype

Now combine the patterns into one system.

The product idea: a Paper to Code Agent reads a short design paper and generates a first service skeleton. It should not pretend to build the whole product. It should produce a useful starting point: contract, route, simple handler, README, and explicit unsolved risks.

The design follows the stack we built:

```mermaid
flowchart TD
    U["User: build from this paper"] --> O["Observe: read paper and existing out/ files"]
    O --> P["Plan: extract API, outputs, constraints"]
    P --> H{"Human approval required?"}
    H -- "yes" --> A["Write approval checkpoint and stop"]
    H -- "approved" --> C["Generate code skeleton"]
    C --> V["Verify: compile or run tests"]
    V --> R["Report artifacts, risks, next steps"]
```

The demo's sample paper asks for `POST /convert`. The generated service exposes that route and returns JSON with `title`, `components`, and `risks`.

```go
func convert(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	body, err := io.ReadAll(r.Body)
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	text := strings.ToLower(string(body))
	resp := ConvertResponse{
		Title:      "generated design sketch",
		Components: detectComponents(text),
		Risks: []string{
			"no authentication",
			"no request size limit",
			"keyword extraction only",
		},
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(resp)
}
```

This is intentionally modest. The goal is not to impress you with a fake autonomous engineer. The goal is to make the control boundaries concrete:

| Concern | Design move |
| --- | --- |
| The model may overreach | Generate a plan before code |
| The code write is risky | Require approval |
| The process may stop | Save checkpoint |
| The next run needs context | Store plan and state in files |
| The generated code is incomplete | Write risks into the README |

The missing production pieces are also clear:

| Missing piece | Why it matters |
| --- | --- |
| Real parser | The demo uses simple string extraction |
| Compile/test harness | The generated code should be verified automatically |
| Diff-based review | Approval should show exact changes |
| Sandboxed execution | Generated code should run in a restricted environment |
| Evals | You need examples of papers and expected outputs |
| Artifact versioning | Later runs should not overwrite useful work |

That honesty is part of the pattern. A reliable agent does not hide what it cannot prove.

## Beat 10: Choosing The Right Loop

Use the smallest loop that gives you enough control.

| Task shape | Best starting pattern | Why |
| --- | --- | --- |
| One obvious next move | Observe-Think-Act | Fast and easy to inspect |
| Needs evidence before every step | ReAct | Makes action and observation visible |
| Multi-step implementation | Plan and Execute | Exposes strategy before side effects |
| Work may span many runs | Ralph-style fresh-context loop | Forces durable handoff |
| Context must survive truncation | File system as context | Creates inspectable memory |
| Work may be interrupted | Checkpoint and Resume | Makes continuation reliable |
| Risky external side effects | Human in the Loop | Creates an approval boundary |

The best agents mix these patterns deliberately. A Paper to Code Agent can plan first, use ReAct inside execution, store context in files, checkpoint after every phase, and require approval before writing source.

The worst agents mix them accidentally. They "think" in long hidden messages, call tools until the budget trips, write files with no plan, and ask humans vague questions after the state is already muddy.

## Interview Framing

If asked to design an agent system, start here:

1. What is the task boundary?
2. What tools can the model request?
3. What state is durable outside the prompt?
4. What budgets bound the loop?
5. What actions require approval?
6. What artifacts prove progress?
7. How does the system resume after interruption?
8. How do you know the output is good?

Then say the uncomfortable part out loud: the model is not the reliability boundary. The harness is.

## Practice Prompts

1. Take the companion lab and add a compile check for `out/sketchflow_service.go`.
2. Extend the checkpoint schema with `Artifacts []string` and `OpenQuestions []string`.
3. Add a diff review file before `--approve paper` writes generated code.
4. Change the Paper to Code Agent so it refuses if the paper does not define an API route.
5. Add a maximum-iterations budget to the Ralph loop.
6. Split the generated service into `main.go` and `handler.go`, but require a plan update first.
7. Write three eval papers and expected generated routes.

The point of these exercises is not more code. It is to feel where the control surfaces belong. Once you feel that, agent design stops being vibes and starts becoming engineering.
