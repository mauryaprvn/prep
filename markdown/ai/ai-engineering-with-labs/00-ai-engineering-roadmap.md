# 00. AI Engineering Roadmap for a Go, Kubernetes, and DevOps Engineer

*A build-first curriculum. Written for someone new to AI engineering and experienced in backend and infrastructure engineering. Landscape checked on 2026-09-25.*

## The goal

Become able to use a coding agent effectively in daily engineering work **and** build a small, reliable AI-enabled Go service. You do not need a course in neural-network training first. Treat a model as an external, probabilistic dependency; learn the contracts and control loops around it.

The curriculum has one running project: a **Kubernetes incident assistant**. It starts by classifying a pasted event with one HTTP request. Later it reads approved cluster data through tools, follows a runbook, and produces an evidence-backed diagnosis. All early exercises use saved fixtures; a live cluster is optional.

Each tutorial shows the Go code that carries its main idea, including the checks that protect the boundary being taught. Repeated setup may be summarized in prose or marked with a comment. A section labels excerpts when surrounding types or helpers are omitted; the linked lab contains the complete runnable program and tests. You should be able to understand the lesson from the Markdown without opening source files.

## The map: eleven reusable moves

**Delegate → Call → Constrain → Act → Loop → Connect → Package → Ground → Choose → Measure → Operate.**

Each move answers a different engineering question. Learn them in order; you can stop after any move and still have something useful. The recurring test is: **what does the model decide, and what does ordinary code enforce?**

| Move | Question you should be able to answer | Small Go artifact | Exit check |
| --- | --- | --- | --- |
| **0. Delegate** | How do I give a coding agent a bounded task and inspect its work? | A real Go bug fix done with an agent | You can explain the diff, run the relevant tests, and reject a bad change. |
| **1. Call** | What actually crosses the model API boundary? | `net/http` client with request/response structs | One request, timeout, error handling, usage logging; no AI framework. |
| **2. Constrain** | How do I turn vague language into a usable application contract? | Typed incident classification result | Validate schema, reject unknown values, and handle refusal/incomplete output. |
| **3. Act** | How can a model ask for data or actions safely? | One read-only `get_pod_events` tool | The model proposes arguments; Go validates identity, scope, and execution. |
| **4. Loop** | What makes one tool call into an agent? | Bounded Go loop around model and tool calls | It stops on success, step limit, timeout, or error; every step is traceable. |
| **5. Connect** | How do tools become portable across clients? | Small Go MCP server and client | Discover and call a tool; understand tools, resources, prompts, and transport. |
| **6. Package** | How do I make a repeated workflow reusable? | Incident-triage skill with a script and template | Another agent can follow it; trigger, inputs, steps, and output are clear. |
| **7. Ground** | How does the agent use private/current evidence? | Runbook search tool over a small corpus | Every factual diagnosis cites retrieved evidence or abstains. |
| **8. Choose** | What belongs in a provider SDK, model gateway, or framework? | The same app through two access paths | Explain which layer owns model routing, tool execution, and state. |
| **9. Measure** | Did the change make the system better? | Fixture-based eval runner | Compare two versions by failure category, cost, and latency. |
| **10. Operate** | Can this survive production conditions? | Containerized service with telemetry and limits | It behaves predictably on retries, outages, bad inputs, and concurrent requests. |

## Stage 0 — Delegate work to a coding agent

This is the highest-return starting point for day-to-day engineering. Use an agent on a small Go change before building an agent of your own.

Start with the runnable [Go handler bug-fix lab](01-fix-a-go-bug-with-a-coding-agent.md). It gives you a failing test, an agent request, a focused reference diff, and a CI check.

Learn four task shapes:

1. **Explore:** ask it to locate the code path and explain the evidence, without editing.
2. **Change:** give an observable outcome, relevant constraints, and a bounded file or package scope.
3. **Verify:** require the exact build/test commands and the result, then review the diff yourself.
4. **Recover:** when it fails, provide the failing output and ask for a focused repair, not a fresh vague attempt.

Practice on a Go handler with a failing table test. Ask the agent to find the defect, change the smallest relevant code, run `go test ./...`, and summarize the diff. Then repeat with a Kubernetes manifest change and require `kubectl` dry-run or schema validation against a fixture. Your skill here is **task specification and review**, not clever prompt wording. Keep repository-wide conventions in `AGENTS.md`; put task-specific acceptance criteria in the request. [OpenAI's recent Codex guidance](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra) emphasizes focused instructions and avoiding accumulated instruction bloat.

The reusable coding-agent patterns are:

| Pattern | Typical request | Evidence you need before accepting it |
| --- | --- | --- |
| **Trace a path** | “Where does this request reach the database?” | File/line references and the actual call chain. |
| **Repair a failure** | “Reproduce this failing Go test and fix its cause.” | Failing behavior before, passing behavior after, scoped diff. |
| **Add a slice** | “Implement one endpoint with these acceptance cases.” | Contract, tests, working endpoint, edge cases. |
| **Change many safely** | “Migrate these callers to a new API in batches.” | Inventory, bounded batch, validation after each batch, rollback route. |
| **Review a change** | “Find correctness and operability risks in this diff.” | Concrete findings tied to code, not generic style advice. |
| **Investigate operations** | “Explain why this rollout stalled.” | Observations from logs/events/metrics, hypotheses kept separate from facts. |

Move from the first two patterns to the later ones as your review discipline improves. A coding agent can be useful long before you know how to build an AI application.

Use **types, schemas, and tests as executable acceptance criteria** for coding tasks. Ask the agent to make a failing test pass, then check whether that test would fail for the wrong implementation. For a broad migration, agree on an inventory and validation command before editing. A prose plan helps coordinate complex work; the compiler and tests check behavior. This is the useful core of [spec-driven development with AI](../spec-driven-development-with-ai.md).

## Stage 1 — Call a model from plain Go

Use the runnable [first model call lab](02-call-a-model-from-go.md) for this stage. It sends a saved Kubernetes event through `net/http` and verifies the wire contract with an offline test.

Start with `net/http`, `context.Context`, `encoding/json`, and ordinary structs. Define a small client and request/response structs; pass the model name as configuration and keep the endpoint replaceable in tests. Use a saved Kubernetes event as input and request a one-sentence explanation. Record HTTP status, request ID if available, elapsed time, and usage. Add a deadline and distinguish transport, rate-limit, server, and malformed-response failures.

The learning objective is the boundary: **Go sends bytes to a remote service and receives bytes back.** Do not add an agent loop or a framework yet. Then swap the raw HTTP call for one official provider SDK and compare how much boilerplate disappears. Current Go examples include [OpenAI's Go library](https://github.com/openai/openai-go), [Anthropic's Go library](https://github.com/anthropics/anthropic-sdk-go), and [Google's Gen AI Go SDK](https://github.com/googleapis/go-genai). SDK versions, minimum Go versions, and model identifiers move; check the upstream README when implementing the lab.

**Staff-level question:** Which data may leave your service? Decide that before adding production logs, prompts, or cluster identifiers.

## Stage 2 — Constrain the output

The [typed incident triage lab](03-return-typed-incident-triage.md) adds a strict schema and Go validation to the first model call.

Now ask for a typed result such as `IncidentTriage{Category, Severity, ObservedReason, Unknowns}`. Learn the difference between a prompt instruction, a JSON schema, Go validation, and a product policy. Keep the categories small and meaningful. Allow `unknown` for category and severity; the model should not be forced to invent a root cause.

Build a pipeline:

```text
input validation → model request → schema-constrained output → Go semantic checks → accepted result or explicit failure
```

The prompt says what the task is. The schema controls shape. Go checks domain rules. An authorization rule must live in Go, not in the prompt. Learn versioned prompts, few-shot examples, instruction priority, and prompt injection in relation to this pipeline. Keep the user's request and retrieved text distinguishable from your application's instructions. Decide what context is worth sending, because the prompt, tool schemas, history, retrieved passages, and reserved output all share a finite token budget. [Structured output](https://developers.openai.com/api/docs/guides/structured-outputs) and [function calling](https://developers.openai.com/api/docs/guides/function-calling) are separate mechanisms: one shapes the answer; the other requests an action.

## Stage 3 — Give the model one tool

The [first tool call lab](04-call-one-tool.md) implements this stage with saved pod events and a fixed two-request exchange.

Implement `get_pod_events(namespace, pod)` against a fixture. Expose its name, description, and argument schema to the model. When the model requests it, your Go dispatcher parses the arguments, checks the caller's allowed namespace, executes the handler, caps the output size, and returns the result to the model.

Memorize this boundary:

```text
model proposes → runtime validates → runtime executes → model observes
```

Add one failure case at a time: unknown tool, invalid JSON, unauthorized namespace, timeout, and duplicate request. Later add `get_deployment_rollout` and a write action that requires explicit approval. Keep tools narrow. Treat each description as part of the model's routing instructions and each schema as the dispatcher's input contract. Return bounded tool errors as observations so the loop can recover, and trace each call. Tool descriptions help selection; they do not provide security. The API's documented [tool-calling flow](https://developers.openai.com/api/docs/guides/function-calling) also makes this application-side execution boundary explicit.

## Stage 4 — Build the smallest agent loop

The [bounded agent loop lab](05-build-a-bounded-agent-loop.md) extends the previous two-request exchange with a second read-only tool, explicit Go-held history, and stop conditions you can test offline.

An agent is a controlled repetition of the previous stage. The **harness** is your code around the model: context assembly, tool dispatch, state, budgets, approvals, and stopping rules. Write it yourself in Go before learning an agent framework. Capture a compact trace: model request ID, selected tool, validated arguments, tool result, duration, and final answer.

Start with one task: “Given this incident, inspect the fixture and identify the next safe diagnostic step.” A good stop condition is “produce a diagnosis with cited observations, ask for missing information, or report that the step budget was exhausted.” Then try three loop shapes: **reactive** (choose one next step from the latest observation), **plan then execute** (visible sequence for multi-step work), and **checkpoint/resume** (persist progress when work outlives one request). Keep working state explicit; do not assume the model remembers an earlier call unless the harness supplies it. A human approval gate belongs before consequential actions. Add multi-agent coordination only after one loop works.

**Staff-level question:** Which operations are safe to retry, and how will a repeated tool call be detected?

## Stage 5 — Learn MCP as a connection boundary

The [first MCP server lab](06-build-an-mcp-server.md) implements the first part of this stage with one saved-data tool, an HTTP MCP endpoint, a separate Go client, and the remote OpenAI request shape.

First understand the roles: the **host** runs the AI application, an MCP **client** connects on its behalf, and an MCP **server** exposes capabilities. Build one read-only tool over HTTP, discover and call it from a Go client, then see how OpenAI can reach a remote MCP server. Add a runbook resource and a triage prompt after that path is clear. Compare stdio with HTTP, then study auth, per-user scope, and version negotiation.

MCP is useful when several clients should use the same capability. A tool is a callable operation; a resource supplies context; a prompt is a reusable interaction template. These are protocol concepts, not three names for the same thing. Use the [official MCP Go SDK](https://github.com/modelcontextprotocol/go-sdk) for the current implementation. Its protocol support has changed substantially in 2026, so pin an SDK version and read its compatibility table instead of memorizing one old handshake.

## Stage 6 — Package a workflow as a skill

The [first skill lab](07-package-pod-triage-as-a-skill.md) packages saved pod-event triage as a `SKILL.md` plus a deterministic Go normalizer. It shows what the skill decides, what the MCP server enforces, and how to test each part.

A skill teaches an agent *when and how* to perform a repeatable workflow. For example, `triage-k8s-rollout` can specify its trigger, required inputs, ordered diagnostic steps, stop/approval conditions, and final report format. Give it a short `SKILL.md`, a `references/` runbook, a `scripts/` validator, and an `assets/` report template only where each file earns its place. Test the skill against clear and ambiguous requests.

Three useful skill methods:

| Method | Use when | Example |
| --- | --- | --- |
| Instruction-only | The agent already has the necessary tools | Review a Go PR with a fixed checklist. |
| Instruction + script | Exact computation or parsing should be repeatable | Parse rollout events into a stable JSON summary. |
| Instruction + MCP tools | The workflow needs authenticated live data or controlled actions | Inspect cluster state, then draft a diagnosis. |

**Can a skill contain commands?** Yes: it can include executable scripts and instructions to run CLI commands. A “slash command” is a host UI feature, not a portable property of every skill. MCP prompts may also appear as user-selectable commands in a host. Learn the distinction between a **skill** (workflow), **MCP server** (capabilities), and **repository instructions** (standing conventions). See the [OpenAI skill format and layout](https://developers.openai.com/plugins/build/skills) and [MCP server primitives](https://modelcontextprotocol.io/specification/2026-07-28/server/index).

## Stage 7 — Ground answers in evidence

The [grounding lab](08-ground-answers-in-evidence.md) uses saved runbooks and a pod event to compare keyword search, hand-written vector geometry, and real embeddings. It checks scope and event applicability before it cites a runbook.

Add a small set of runbooks and incident notes. Begin with keyword search; measure misses. For a short **Go lab without a model**, store hand-written vectors, compute cosine similarity, and find nearest neighbors. Then add an embedding model to turn real text into vectors. You can implement this first in memory and then in a vector-capable database. The database searches vectors; the embedding model creates them; the LLM uses the retrieved text. These are separate jobs.

RAG has two pipelines: **indexing** (`source → chunk → embed → store`) and **request-time retrieval** (`query → search → filter/rerank → assemble evidence → answer`). Learn chunking, vector search, hybrid lexical/vector retrieval, metadata filters, reranking, citations, and abstention as each is needed to fix an observed miss. Record the embedding model and version with the index; changing it may require rebuilding stored vectors. Retrieval is a way to assemble context, not a replacement for tool authorization or source-of-truth checks.

For Kubernetes diagnosis, distinguish “the runbook says this is possible” from “the cluster observation proves this happened.” Enforce tenant/namespace filters in retrieval code. Require source IDs in the answer. A high vector-similarity score means “nearby in embedding space,” not “proves the answer.” Keep a case where no source supports the claim, and expect an explicit unknown. Persistent memory is a later concern; start with current task state and a small evidence set.

## Stage 8 — Choose model access and orchestration by ownership

Do not try to memorize a count of “all SDKs” or “all frameworks.” The list changes. Learn what each layer takes off your hands and what it hides. Port the **same** incident assistant through these choices; comparing one fixed use case makes the tradeoffs visible. OpenRouter and LiteLLM fit here as **model gateways**, which route requests to models. They are distinct from a framework that owns the agent loop.

| Layer | Examples to inspect | Good reason to use it | Cost of adopting it |
| --- | --- | --- | --- |
| Raw HTTP | Go standard library | Learn the wire contract; unusual deployment constraints | You own serialization, retries, API changes. |
| Provider SDK | [OpenAI Go](https://github.com/openai/openai-go), [Anthropic Go](https://github.com/anthropics/anthropic-sdk-go), [Google Gen AI Go](https://github.com/googleapis/go-genai) | Typed requests and current provider features | Vendor API still shapes your code. |
| Model gateway | [OpenRouter](https://openrouter.ai/docs/quickstart), [LiteLLM gateway](https://docs.litellm.ai/docs/) | Central model access, routing, fallbacks, and usage controls | Another service or trust boundary; feature behavior may differ by provider. |
| Protocol SDK | [MCP Go SDK](https://github.com/modelcontextprotocol/go-sdk) | Build portable MCP clients or servers | Protocol lifecycle, auth, and compatibility work. |
| Go agent framework | [Google ADK for Go](https://github.com/google/adk-go), [LangChainGo](https://github.com/tmc/langchaingo) | You need its orchestration, session, or integration features | New abstractions and harder debugging at the wire boundary. |
| Other-language framework or managed runtime | [LangChain and LangGraph](https://docs.langchain.com/oss/python/langchain/overview), [OpenAI Agents API and runtime choices](https://developers.openai.com/api/docs/guides/agents) | Durable orchestration or hosted runtime is worth a service/language boundary | Runtime dependence and less direct Go control. |

Selection exercise: call one model directly, then send the same request through a gateway; compare feature support, selected provider, latency, cost, and data handling. Implement one tool loop in plain Go; then try exactly one framework. Keep the framework only if it removes a real burden you have measured. An SDK is usually an API client; a framework usually owns part of the agent's control flow. A managed agent runtime may own much more. LangChain provides agent components; LangGraph exposes a lower-level stateful workflow runtime, and current LangChain agents build on it.

## Stage 9 — Measure quality before optimizing

Create a small evaluation set from incident fixtures: easy diagnosis, ambiguous evidence, missing permission, malformed tool arguments, stale runbook, and a misleading instruction inside retrieved text. For each case, store the expected **behavior**, not just an ideal prose answer. Score factual support, retrieval quality, tool choice, policy compliance, task completion, latency, and cost separately.

Use three test layers:

1. **Ordinary Go tests:** schema validation, dispatch, authorization, retries, and stop rules.
2. **Offline evals:** run the same cases across prompt/model/tool changes; use programmatic judges where the contract is exact and human-calibrated review for subjective outputs.
3. **Production feedback:** sample real traces, label failures, and add them to the regression set.

Do not reduce the result to one average pass rate. Break it down by incident type, tenant, input length, evidence quality, and permission case; a strong average can hide a disastrous slice. Repeat a subset to understand run-to-run variation. Version the cases, prompt, model, tool definitions, and judge rubric so comparisons mean something.

The optimization loop is `baseline → classify failures → change one lever → rerun → inspect regressions`. Useful levers include context selection, tool descriptions, schema design, model choice, and loop budgets. [OpenAI's evaluation guidance](https://developers.openai.com/api/docs/guides/evaluation-best-practices) describes continuous evaluation; keep your fixture format vendor-neutral because hosted evaluation products change.

## Stage 10 — Make the system dependable

“Deterministic AI” is an imprecise target. You can make the **surrounding system** deterministic: fixed schemas, explicit state transitions, validation, idempotent tools, bounded retries, versioned prompts, approval gates, and reproducible eval inputs. Model wording and choices can still vary. Define acceptable variation and test behavior rather than exact sentences.

Then engineer the service like any other production dependency: latency and cost budgets, token accounting, concurrency limits, caching where semantics allow it, observability, secret handling, tenant isolation, deployment rollback, and failure policy. Manage context as a working set: choose what history, tool output, and retrieved evidence earns a place in each request. Measure prompt-cache hits before optimizing prompt layout.

Check three trust boundaries: user input entering the application, untrusted tool/retrieval output re-entering the model, and generated output leaving the application. Pair model-based guardrails with deterministic authorization, schema checks, and execution controls. Decide what fails closed, what can safely degrade, and when a human must take over. For Kubernetes and DevOps actions, start read-only; require an explicit action contract before modifying infrastructure.

## Branches to take after the core

These are distinct patterns, not a mandatory escalation ladder:

| Branch | Take it when | First exercise |
| --- | --- | --- |
| **Long-running work** | A task cannot finish in one request or needs review between steps | Persist a checkpoint and resume without repeating a side effect. |
| **Memory** | Relevant facts must survive beyond the current task | Separate current working state, durable facts, and retrievable records; give each a write/expiry rule. |
| **Multi-agent coordination** | Narrow specialists genuinely outperform one agent with tools | Keep one orchestrator responsible for budgets, handoffs, and the final answer. |
| **Advanced retrieval** | Keyword plus basic vector search misses measured cases | Add hybrid ranking, reranking, query rewriting, and freshness checks one at a time. |

The existing notes on [core agent patterns](../core-agent-patterns-week-2-session-1.md) and [multi-agent systems and memory](../multi-agent-systems-and-memory-week-2-session-2.md) provide Go labs for the first three branches. Avoid adding specialists or memory just to make the system appear more agentic.

## Existing notes worth using alongside this roadmap

| After stage | Use this note for | Caution |
| --- | --- | --- |
| 0 | [Spec-driven development with AI](../spec-driven-development-with-ai.md) for tests and types as executable contracts | Apply its review approach to a real diff. |
| 2–3 | [Prompting as an API contract](../prompting-as-an-api-contract.md) and [tool use](../tool-use-and-function-calling.md) for prompt/tool boundaries | Keep runtime authorization in Go. |
| 4 | [Core agent patterns](../core-agent-patterns-week-2-session-1.md) for reactive, planned, checkpointed, and approval-gated loops | Start with one loop pattern. |
| 5 | [MCP client/server in Go](../call-an-mcp-server-from-go.md) for the protocol shape | Its wire example uses an older MCP revision; use the current SDK for new code. |
| 7 | [RAG in Go](../rag-in-go-from-scratch.md) and [production retrieval](../tool-use-and-rag-production-week-1-session-2.md) for vector storage, the two pipelines, and evidence gates | Build from a small corpus before scaling. |
| 9–10 | [Evals](../../system-design/ai-foundations/evals.md), [context economics](../../system-design/ai-foundations/context-window-economics.md), and [guardrails](../../system-design/ai-foundations/guardrails.md) for reliability tradeoffs | Treat examples as mechanisms, then verify current vendor APIs. |

## The suggested sequence

| Pass | Focus | Deliverable |
| --- | --- | --- |
| **First weekend** | 0–2 | Use a coding agent for one reviewed Go fix; build one plain-Go model call returning typed incident JSON. |
| **Next 1–2 weeks** | 3–5 | Add a read-only tool, a bounded loop, and a small MCP server. |
| **Next 1–2 weeks** | 6–8 | Package an incident workflow as a skill, add evidence retrieval, compare one SDK/framework. |
| **Ongoing** | 9–10 | Grow eval cases from failures; harden only the bottlenecks and risks you can demonstrate. |

The capstone is a Go incident assistant that reads fixture or authorized cluster data, uses a bounded tool loop, follows a documented skill, cites evidence, and passes an eval set. At that point you can discuss frameworks, model upgrades, and optimization from measurements rather than from marketing claims.

## What to postpone

Model training internals, implementing transformers, fine-tuning, vector database tuning, multi-agent swarms, and elaborate memory architectures are optional until a concrete problem requires them. Know what embeddings, tokens, and context windows *do to your application*; study their internals only when you need to debug quality, cost, or scale.
