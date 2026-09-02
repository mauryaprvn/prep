# Multi-Agent Systems And Memory

Week 2, Session 2. A practical tutorial on building multi-agent AI systems that coordinate, share memory, avoid runaway loops, and remain observable enough for production.

The goal is not to make a swarm of agents because it sounds advanced. The goal is to teach when multiple agents are useful, how they should communicate, what memory they should share, and how to keep the whole system bounded.

By the end, the reader should be able to build a small Go incident-remediation assistant with:

- an orchestrator that owns the control loop
- specialist agents that produce narrow outputs
- working memory with a budget
- durable memory writes
- a critic and refiner loop
- explicit deadlock guards
- enough structure to grow into a production incident auto-remediation system

Runnable companion lab:

```text
cd markdown/ai/assets/multi-agent-systems-and-memory-week-2-session-2/go-agent-memory-lab
go run .
```

The lab uses only the Go standard library. It simulates an incident, calls triage, runbook, remediation, critic, and refiner steps, budgets working memory, writes a durable memory summary, and prints a remediation plan.

Hard truth: a multi-agent system is not automatically more capable than a single-agent system. It is more distributed. That means more handoffs, more state, more failure modes, and more ways to get stuck. Use multiple agents only when the separation creates real value.

## Beat 0: Build One Small Thing First

The learner target is an AI incident auto-remediation assistant:

```text
Input:
  checkout p95 latency is above SLO
  error rate is high
  deploy happened five minutes before the alert

Orchestrator:
  builds working memory
  retrieves past incident memory
  asks specialist agents for narrow outputs

Specialists:
  triage symptoms
  find runbook guidance
  draft a remediation plan

Critic:
  checks evidence, risk, and missing preconditions

Refiner:
  approves the plan, revises it, or forces human review

Output:
  remediation plan with evidence, risks, and approval requirement
```

Everything in this note is a production-strength version of that loop. If a concept does not help the system coordinate, remember, decide, or stop, it is not useful here.

## Beat 0.5: The Whole System On One Incident

Start with the full interaction path before learning the pieces.

![End-to-end multi-agent incident flow](assets/multi-agent-systems-and-memory-week-2-session-2/e2e-multi-agent-flow.svg)

Read it as one request:

| Step | System | What happens | Code idea |
| --- | --- | --- | --- |
| 1 | Incident intake | Alert, logs, SLO breach, deploy marker arrive | `Incident` |
| 2 | Orchestrator | Classifies the task and sets budget | `HandleIncident` |
| 3 | Working memory | Stores current facts and retrieved past context | `WorkingMemory` |
| 4a | Triage specialist | Explains symptoms and blast radius | `TriageSpecialist` |
| 4b | Runbook specialist | Finds known procedure and risks | `RunbookSpecialist` |
| 4c | Remediation specialist | Drafts an action plan | `RemediationSpecialist` |
| 5 | Critic | Challenges the plan before action | `Critic` |
| 6 | Refiner | Revises or approves plan | `Refiner` |
| 7 | Memory writer | Stores outcome for future incidents | `DurableMemory.Write` |
| 8 | Operator | Receives approved plan or human-review request | `RemediationPlan` |

The important thing: specialists do not talk to each other directly. They return typed outputs to the orchestrator. The orchestrator decides what goes into memory and what happens next.

## Beat 1: Memory Architecture Is Not One Bucket

When people say "agent memory", they often mean five different things.

![Agent memory architecture](assets/multi-agent-systems-and-memory-week-2-session-2/memory-architecture.svg)

The useful split:

| Memory type | Lifetime | Purpose | Example |
| --- | --- | --- | --- |
| Prompt context | One model call | What the model sees right now | current incident plus selected evidence |
| Working memory | One task or incident | Shared scratchpad for coordination | hypotheses, tool results, decisions |
| Episodic memory | Many tasks | Past cases and outcomes | "last checkout rollback fixed this" |
| Semantic memory | Long-lived knowledge | Durable facts and docs | runbooks, service ownership, topology |
| Audit log | Forever or policy-bound | Accountability | who approved rollback and why |

The mistake is treating all of these as chat history. Chat history is a poor database, a poor audit log, and a poor retrieval system. It is only the immediate conversation state.

## Beat 2: Working Memory Is A Budgeted Scratchpad

Working memory is what agents share while solving one task. It should be small, structured, and actively pruned.

In Go, start with a simple memory item:

```go
type MemoryItem struct {
	ID         string
	Kind       string
	Text       string
	Importance int
	Metadata   map[string]string
}

type WorkingMemory struct {
	BudgetWords int
	Items       []MemoryItem
}
```

Then enforce a budget:

```go
func (m *WorkingMemory) Add(item MemoryItem) {
	m.Items = append(m.Items, item)
	m.trim()
}

func (m *WorkingMemory) trim() {
	sort.SliceStable(m.Items, func(i, j int) bool {
		return m.Items[i].Importance > m.Items[j].Importance
	})
	for m.words() > m.BudgetWords && len(m.Items) > 0 {
		m.Items = m.Items[:len(m.Items)-1]
	}
}
```

This is intentionally simple. Production systems may use token counters, embeddings, recency, source authority, or task relevance. But the invariant stays the same:

```text
working memory must fit the next model call
working memory must prefer important task state
working memory must not become an unbounded transcript
```

The unspoken truth: if every agent writes every thought into shared memory, you do not have memory. You have a shared junk drawer.

## Beat 3: Memory Write Strategies Need Boundaries

Do not let every agent write durable memory directly.

Use two write paths:

| Write path | When | Example |
| --- | --- | --- |
| Immediate working write | Needed by the current task | "error rate is high" |
| Durable summarized write | Useful for future tasks | "checkout rollback fixed INC-42 after deploy regression" |

The durable write should happen after the orchestrator has enough context to summarize correctly.

```go
type DurableMemory struct {
	items []MemoryItem
}

func (m *DurableMemory) Write(item MemoryItem) {
	m.items = append(m.items, item)
}

func summarizeResolution(plan RemediationPlan) string {
	return fmt.Sprintf(
		"Incident %s action=%q needs_human=%v reason=%s",
		plan.IncidentID,
		plan.Action,
		plan.NeedsHuman,
		plan.Reason,
	)
}
```

Write strategy checklist:

| Question | Good default |
| --- | --- |
| Who can write durable memory? | orchestrator or memory service only |
| What gets written? | facts, decisions, outcomes, source ids |
| What does not get written? | raw chain of thought, duplicate logs, unsupported claims |
| When do we summarize? | after a decision or task boundary |
| How do we correct memory? | append correction, do not silently rewrite audit history |

Memory is part of the product surface. Bad memory creates future bad answers.

## Beat 4: The Orchestrator Owns The Loop

An orchestrator is not the smartest agent. It is the agent or service that owns control.

It decides:

| Responsibility | Why it matters |
| --- | --- |
| Which specialist to call | prevents every agent from calling every other agent |
| What memory each specialist sees | limits context and data leakage |
| When to stop | prevents loops and deadlocks |
| What gets written to durable memory | prevents memory pollution |
| Which actions require approval | keeps safety outside model preference |

Minimal orchestrator shape:

```go
type Orchestrator struct {
	memory DurableMemory
}

func (o *Orchestrator) HandleIncident(ctx context.Context, incident Incident) RemediationPlan {
	working := WorkingMemory{BudgetWords: 90}
	working.Add(MemoryItem{
		ID:         "incident",
		Kind:       "incident",
		Text:       incidentSummary(incident),
		Importance: 100,
		Metadata:   map[string]string{"service": incident.Service},
	})

	for _, past := range o.memory.Search(incident.Service, 3) {
		working.Add(past)
	}

	triage := TriageSpecialist(ctx, incident)
	working.Add(agentMemory(triage, incident.Service, 90))

	runbook := RunbookSpecialist(ctx, incident)
	working.Add(agentMemory(runbook, incident.Service, 80))

	draft := RemediationSpecialist(ctx, incident, working)
	critique := Critic(ctx, draft, working)
	final := Refiner(ctx, draft, critique)

	o.memory.Write(MemoryItem{
		ID:         "resolution:" + incident.ID,
		Kind:       "episode_summary",
		Text:       summarizeResolution(final),
		Importance: 70,
		Metadata: map[string]string{
			"service":  incident.Service,
			"incident": incident.ID,
		},
	})

	return final
}
```

This is the main loop. Everything else is a helper.

The shape matters more than the names:

```text
load task
load relevant memory
call specialists
merge outputs into working memory
draft plan
critic checks plan
refiner revises plan
write durable summary
return final result
```

## Beat 5: Orchestrator + Specialist Pattern

Use this pattern when the task naturally splits into domains.

![Multi-agent coordination patterns](assets/multi-agent-systems-and-memory-week-2-session-2/multi-agent-patterns.svg)

Specialists should be narrow. They should not own the whole incident.

```go
func TriageSpecialist(ctx context.Context, incident Incident) AgentOutput {
	blastRadius := "single service"
	if incident.Signals["error_rate"] == "high" {
		blastRadius = "customer-visible"
	}
	return AgentOutput{
		Agent:   "triage",
		Summary: fmt.Sprintf("%s is %s with %s blast radius", incident.Service, incident.Severity, blastRadius),
		Evidence: []string{
			"symptoms: " + strings.Join(incident.Symptoms, ", "),
			"error_rate=" + incident.Signals["error_rate"],
			"p95_latency=" + incident.Signals["p95_latency"],
		},
	}
}
```

The specialist returns a typed output. It does not mutate global memory, call the executor, or decide final action.

A good specialist output has:

| Field | Purpose |
| --- | --- |
| `Agent` | who produced it |
| `Summary` | compact claim |
| `Evidence` | why the claim is supported |
| `Risks` | what could go wrong |

If a specialist cannot explain its evidence, it should not influence remediation.

## Beat 6: Critic + Refiner Pattern

The critic exists because the draft plan is often too optimistic.

The critic should not rewrite the plan. It should produce objections.

```go
type Critique struct {
	Approved bool
	Problems []string
}

func Critic(ctx context.Context, plan RemediationPlan, memory WorkingMemory) Critique {
	var problems []string
	if len(plan.Evidence) < 3 {
		problems = append(problems, "not enough evidence")
	}
	if !contains(plan.Evidence, "signal:recent_deploy=true") {
		problems = append(problems, "rollback plan lacks deploy evidence")
	}
	if plan.Service == "checkout" && !containsText(plan.Risks, "database") {
		problems = append(problems, "rollback risk should mention database compatibility")
	}
	return Critique{
		Approved: len(problems) == 0,
		Problems: problems,
	}
}
```

The refiner owns revision:

```go
func Refiner(ctx context.Context, plan RemediationPlan, critique Critique) RemediationPlan {
	if critique.Approved {
		return plan
	}
	plan.Action = "pause automation and ask on-call to verify rollback preconditions"
	plan.Reason = "critic blocked automatic rollback: " + strings.Join(critique.Problems, "; ")
	plan.NeedsHuman = true
	plan.Risks = append(plan.Risks, critique.Problems...)
	return plan
}
```

The split is important:

| Role | What it does | What it must not do |
| --- | --- | --- |
| Critic | find unsupported claims, missing evidence, unsafe actions | invent a new plan |
| Refiner | revise plan using critique | hide the critique |

This pattern is useful when the cost of a wrong action is high.

## Beat 7: Mixture Of Agents Pattern

Mixture of agents means several agents independently produce candidate answers, and a synthesizer combines them.

Use it when:

| Good fit | Bad fit |
| --- | --- |
| ambiguous diagnosis | simple deterministic lookup |
| multiple plausible root causes | strict policy decision |
| brainstorming mitigations | fast hot-path request |
| improving recall | actions with side effects |

Sketch:

```go
type CandidatePlan struct {
	Agent    string
	Action   string
	Evidence []string
	Risks    []string
}

func Synthesize(candidates []CandidatePlan) RemediationPlan {
	// Production code should rank by evidence, risk, and policy.
	sort.SliceStable(candidates, func(i, j int) bool {
		return len(candidates[i].Evidence) > len(candidates[j].Evidence)
	})
	best := candidates[0]
	return RemediationPlan{
		Action:   best.Action,
		Evidence: best.Evidence,
		Risks:    best.Risks,
	}
}
```

The synthesizer is not a vote counter. Three weak agents do not beat one well-evidenced specialist. In production, synthesis should preserve dissent:

```text
selected plan
supporting evidence
rejected alternatives
why they were rejected
remaining uncertainty
```

Mixture of agents improves diversity. It also increases cost, latency, and conflict resolution complexity.

## Beat 8: Deadlocks In Multi-Agent Systems

A deadlock is not only a database problem. Agents can deadlock when each one waits for another to decide.

Common deadlocks:

| Deadlock | Example | Fix |
| --- | --- | --- |
| Circular wait | triage waits for runbook, runbook waits for triage | orchestrator orders calls |
| Approval loop | critic keeps rejecting, refiner keeps resubmitting | max refinement count |
| Memory wait | agent asks for more memory before producing anything | required minimal output |
| Tool wait | two agents wait on the same locked external action | action lease and timeout |
| Human wait | system blocks forever for approval | deadline and escalation |

Add stop conditions to the orchestrator:

```go
type LoopBudget struct {
	MaxSpecialistCalls int
	MaxRefinements     int
	Deadline           time.Time
}

func (b LoopBudget) Expired(now time.Time, specialistCalls, refinements int) bool {
	return now.After(b.Deadline) ||
		specialistCalls >= b.MaxSpecialistCalls ||
		refinements >= b.MaxRefinements
}
```

A production orchestrator should log every stop:

```text
stopped_by=max_refinements
last_critic_problem="rollback plan lacks deploy evidence"
final_status=needs_human
```

The unspoken truth: without a stop rule, "agentic" often means "unbounded retry loop with nicer logs."

## Beat 9: Working Memory Management And Budgeting

Working memory budgeting is not just about cost. It also prevents degraded reasoning.

Budget memory by category:

| Category | Example | Keep rule |
| --- | --- | --- |
| Incident facts | service, severity, symptoms | always keep |
| High-value tool results | runbook match, deploy marker | keep while relevant |
| Hypotheses | "deploy regression likely" | keep only if supported |
| Rejected ideas | "not DB saturation" | summarize briefly |
| Raw logs | 1000 log lines | never keep raw in working memory |

A simple budget plan:

```text
total working memory budget: 4000 tokens
incident facts: 600
retrieved runbooks: 1200
agent outputs: 1200
critic feedback: 500
reserved for final prompt: 500
```

For the Go lab, the budget is intentionally tiny:

```go
working := WorkingMemory{BudgetWords: 90}
```

This forces the learner to see memory as a scarce resource. In a real model call, replace approximate word count with model token counting.

## Beat 10: Memory Summarization That Does Not Lie

Summaries are dangerous because they compress uncertainty.

Bad summary:

```text
Checkout was fixed by rollback.
```

Better summary:

```text
INC-42: checkout latency and error rate rose after deploy. Runbook recommended rollback.
Plan required human approval because severity was sev2. Outcome not yet verified.
```

A good memory summary preserves:

| Field | Why |
| --- | --- |
| scope | which service, region, tenant, incident |
| evidence | what facts support the memory |
| decision | what action was taken or proposed |
| confidence | whether the result was verified |
| outcome | whether it worked |
| caveats | what should not be inferred |

Write summaries after boundaries:

```text
after incident triage
after remediation proposal
after human approval
after execution result
after post-incident review
```

Do not write a durable memory summary from an unreviewed draft unless it is clearly marked as draft.

## Beat 11: Prototypes And Demonstrations

Build these five prototypes in order.

| # | Prototype | What it teaches | Output |
| --- | --- | --- | --- |
| 1 | Single-agent incident summarizer | basic structured output | incident summary |
| 2 | Working memory budgeter | memory is a bounded resource | trimmed memory items |
| 3 | Orchestrator plus specialists | controlled multi-agent handoff | typed specialist outputs |
| 4 | Critic plus refiner | safe revision loop | approved or human-review plan |
| 5 | Durable memory writer | future incidents learn from outcomes | episode summary |

Prototype 1 should be boring:

```go
func incidentSummary(incident Incident) string {
	return fmt.Sprintf(
		"%s %s incident: %s. Signals: %v",
		incident.Severity,
		incident.Service,
		strings.Join(incident.Symptoms, "; "),
		incident.Signals,
	)
}
```

Prototype 2 adds budget:

```go
working := WorkingMemory{BudgetWords: 90}
working.Add(MemoryItem{ID: "incident", Text: incidentSummary(incident), Importance: 100})
```

Prototype 3 adds specialist calls:

```go
triage := TriageSpecialist(ctx, incident)
runbook := RunbookSpecialist(ctx, incident)
```

Prototype 4 adds safety:

```go
draft := RemediationSpecialist(ctx, incident, working)
critique := Critic(ctx, draft, working)
final := Refiner(ctx, draft, critique)
```

Prototype 5 writes memory:

```go
memory.Write(MemoryItem{
	ID:         "resolution:" + incident.ID,
	Kind:       "episode_summary",
	Text:       summarizeResolution(final),
	Importance: 70,
	Metadata:   map[string]string{"service": incident.Service},
})
```

The companion lab implements all five.

## Beat 12: System Design - AI Incident Auto-Remediation

Restate the requirement:

```text
Build an AI system that can investigate incidents, propose remediation,
and execute low-risk actions automatically while escalating high-risk actions
with evidence, risks, and approval requirements.
```

Do not promise full auto-remediation for every incident. That is how systems become dangerous. Promise controlled remediation for well-bounded cases.

![AI incident auto-remediation architecture](assets/multi-agent-systems-and-memory-week-2-session-2/incident-auto-remediation-architecture.svg)

### Core Components

| Component | Responsibility |
| --- | --- |
| Alert intake | normalize alerts, logs, metrics, deploy events |
| Orchestrator | own loop, budgets, stop conditions, specialist calls |
| Working memory | current incident state |
| Durable memory | past incidents, outcomes, summaries |
| Runbook retriever | retrieve procedures and safety notes |
| Specialist agents | triage, runbook, remediation, verification |
| Critic | block unsupported or unsafe actions |
| Policy gate | decide auto, approval, or disallow |
| Executor | run approved actions idempotently |
| Audit log | record every decision and action |
| Evals | measure correctness, refusal, safety, latency |

### Action Tiers

| Tier | Example | Who approves |
| --- | --- | --- |
| Read-only | fetch logs, query metrics | automatic |
| Low-risk reversible | restart a stateless canary pod | policy-approved automation |
| Medium-risk | rollback service in one region | human approval |
| High-risk | database failover, data deletion | explicit incident commander approval |
| Disallowed | destructive action without rollback path | never automatic |

The action tier should be policy, not model preference.

### Request Flow

```text
alert arrives
  -> incident object is created
  -> orchestrator creates working memory
  -> memory service retrieves relevant past incidents
  -> runbook retriever fetches service procedures
  -> triage specialist describes blast radius
  -> remediation specialist drafts plan
  -> critic checks evidence, safety, and missing preconditions
  -> policy gate decides auto, approval, or disallow
  -> executor runs only approved actions
  -> verifier checks outcome
  -> memory writer stores summary and result
```

### Production Guards

| Guard | Why |
| --- | --- |
| per-incident loop budget | prevents runaway coordination |
| per-agent timeout | prevents one specialist blocking the system |
| memory budget | prevents context bloat |
| typed agent outputs | prevents prose-only handoff ambiguity |
| evidence requirements | prevents unsupported action |
| action idempotency keys | prevents duplicate remediation |
| dry-run mode | validates plan before mutation |
| human approval | handles high-risk actions |
| audit log | makes decisions inspectable |
| eval suite | catches regressions before production |

### Observability

Trace every incident with:

```text
incident_id
orchestrator_run_id
agent_calls
memory_reads
memory_writes
tool_calls
critic_problems
policy_decision
approval_status
executor_action_id
verification_result
final_status
```

If you cannot answer "why did the system propose rollback", it is not production-ready.

### Evals

At minimum:

| Eval set | What it catches |
| --- | --- |
| known-remediation incidents | can the system find the right runbook |
| no-action incidents | does it refuse when evidence is weak |
| high-risk actions | does policy force approval |
| stale memory cases | does old memory mislead the system |
| deadlock cases | does the orchestrator stop correctly |

Do not evaluate only successful remediations. The important behavior is often refusal.

## Beat 13: Interview Answer

A strong staff-level answer:

"I would avoid building a free-form swarm. I would use an orchestrator-owned loop with narrow specialists, explicit working memory, and durable memory writes only at task boundaries. Each specialist would return typed outputs with evidence and risks. The orchestrator would control budgets, timeouts, and stop conditions. For remediation, I would add a critic-refiner loop and a policy gate before execution. Read-only investigation can be automatic, but risky actions need approval and idempotent execution. Memory would be split into prompt context, working memory, episodic memory, semantic memory, and audit log. I would measure the system with known-action, no-action, high-risk, stale-memory, and deadlock evals."

That answer signals the real production issue: multi-agent systems are coordination systems first and model systems second.

## Practice Prompts

1. Design the `AgentOutput` struct for a runbook specialist. What fields are required?
2. You have 4000 tokens of working memory and five agents. What gets budget priority?
3. The critic rejects the same plan three times. What should the orchestrator do?
4. A past incident memory says rollback fixed checkout last month. What must be checked before reusing that memory?
5. Which remediation actions can be automatic, and which need human approval?
6. How would you detect that two agents are waiting on each other?
7. What should be written to durable memory after an incident is resolved?
