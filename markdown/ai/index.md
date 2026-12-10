# AI for Go Developers

For first-principles study, use the [AI System Design Roadmap](ai-system-design-roadmap.md). It starts with how a model learns one weight and builds up to language models, GPU inference, and request scheduling.

In `ai-engineering/`, `00` is the roadmap and `01` onward is the tutorial order. The reader shows the same numbers in each lesson title.

Start with the [build-first AI engineering roadmap](ai-engineering/00-ai-engineering-roadmap.md) for the learning sequence across coding agents, plain-Go model calls, tools, harnesses, MCP, skills, retrieval, model gateways, frameworks, evals, and operations. The notes below are companion deep dives and labs.

The first hands-on lesson is [fix a Go HTTP handler with a coding agent](ai-engineering/01-fix-a-go-bug-with-a-coding-agent.md). It includes a failing Go test, a bounded agent request, a review example, and a GitHub Actions workflow.

The next lesson is [call a model from plain Go](ai-engineering/02-call-a-model-from-go.md). It uses `net/http`, Go structs, and an offline HTTP test to show the model API boundary.

Continue with [typed incident triage](ai-engineering/03-return-typed-incident-triage.md) to request a strict JSON shape and validate the result in Go.

Then build [one read-only model tool](ai-engineering/04-call-one-tool.md) and validate its arguments and caller scope before returning fixture data.

Next, run a [bounded agent loop in Go](ai-engineering/05-build-a-bounded-agent-loop.md). The model can request saved pod events, read a saved runbook, or answer; Go holds the history and enforces step, tool, scope, and repetition limits.

Then [build and call a Go MCP server](ai-engineering/06-build-an-mcp-server.md). A separate Go client discovers and calls one tool through a local HTTP endpoint, then the lesson shows how OpenAI can use a remote MCP server.

Later, [package pod triage as a skill](ai-engineering/07-package-pod-triage-as-a-skill.md). The lab contains a complete `SKILL.md`, a Go evidence normalizer, a fixture, and checks for the decisions an agent should make.

Then [ground an incident answer in saved evidence](ai-engineering/08-ground-answers-in-evidence.md). Its Go lab starts with keyword search, shows vector ranking, optionally calls an embedding API, and separates saved observations from runbook guidance.

Developer-integration layer: runnable code, API walkthroughs, concrete patterns for building LLM-powered systems in Go. **Code-first, no theory.**

Parallel architecture reference: `system-design/ai-foundations/` (system design, one primitive per doc).

## One-Sentence Curriculum

| Goal | Start here | Then | Then |
|---|---|---|---|
| **Build your first agent** | `build-your-first-agent-in-go.md` | `tool-use-and-function-calling.md` | `call-an-mcp-server-from-go.md` |
| **Build with OpenAI instead** | `build-your-first-agent-in-go-openai.md` | `tool-use-and-function-calling.md` | Then explore vendor differences |
| **Add semantic search to your app** | `rag-retrieval-augmented-generation.md` | `rag-in-go-from-scratch.md` | Then integrate into agent (see Build Your First Agent docs) |
| **Design a prompt contract** | `prompting-as-an-api-contract.md` | Either build path above | None; this is foundational |
| **Optimize API cost and latency** | `build-your-first-agent-in-go.md` | Then read `system-design/ai-foundations/context-window-economics.md` | Integrate caching / batching patterns |
| **Build production observability** | `build-your-first-agent-in-go.md` | Then `system-design/ai-foundations/agentic-loop.md` (section: budgets) | Instrument cost, latency, token budgets |

## Layer Definition

**This folder (`markdown/ai/`):** Code-first walkthroughs. "Here's how to call this API in Go. Here's a working example. Here's how to build a semantic search system."

**Architecture folder (`system-design/ai-foundations/`):** System design, one primitive per doc. "Here's what a context window is as a systems concept. Here's where the analogy to RAM breaks. Here's how to design indexing and caching around vector retrieval."

**Relation:** The two cross-reference. When a foundation doc needs a concrete example, it links here. When a code doc needs architectural context, it links there. They do not duplicate.

## Docs by Role

### Build Notes (Start Here)

Four runnable, production-adjacent examples. All verified to compile. Each includes wire format explanations and where to go next.

- **`build-your-first-agent-in-go.md`** — Agent loop with two tools (read file, get time), using Anthropic Messages API. Budgets, tool-use loop, error handling. Foundation for everything else.
- **`build-your-first-agent-in-go-openai.md`** — Same agent, OpenAI Chat Completions API. The 10-row wire-format difference table. When to use gpt-4o, when to use a reasoning model. Covers the migration: "same loop, different provider."
- **`call-an-mcp-server-from-go.md`** — MCP (Model Context Protocol) client and server in the same binary. JSON-RPC 2.0 over stdio. How to register MCP server tools into an agent loop. Pairs with the agent notes.
- **`rag-in-go-from-scratch.md`** — Complete retrieval-augmented generation pipeline. Three Store implementations: in-memory (Flat), Qdrant (REST), pgvector (Postgres). Chunk → embed → store → retrieve → threshold → generate. How to add semantic search to an agent.

### Foundation Concepts

Deepen the build notes. These are not theory; they are "what happens when you scale the build notes."

- **`prompting-as-an-api-contract.md`** — The instruction layer vs. the schema layer vs. the policy layer. Why a prompt is not English. How to design against it like any other unreliable API. Read this before you deploy a prompt to production.
- **`tool-use-and-function-calling.md`** — What tool definitions are, why schema matters, how models decide to call tools, how to validate the output before executing. Deepens the tool loop from the build notes.

### Bridges to Architecture

These hand off to the `system-design/ai-foundations/` folder. Read them if you're responsible for system design, cost control, or production observability.

- **`rag-retrieval-augmented-generation.md`** — Why RAG works and when. Bridges to `embeddings-and-vector-retrieval.md` (architecture) and `vector-search-internals.md` (mechanism). Start here if you're designing retrieval at scale.
- **`spec-driven-development-with-ai.md`** — AI as a code generator at the interface boundary. How to ensure generated code is safe. Bridges to `tool-surface.md` (architecture).

### Context and Deep-Dives

Foundational concepts that show up across everything.

- **`word2vec.md`** — How embeddings work. Skip unless you're implementing a custom embedding or debugging semantic search. Most reads: "use a standard off-the-shelf embedding model and move on."
- **`claude-code-superpowers-plugin.md`** — Building AI-native editor plugins. Specialized; skip unless you're building IDE integrations.

## Reading Paths

### I want to build an agent that can call tools and reason about the output.

1. Read `build-your-first-agent-in-go.md`. Understand the loop, the budgets, the tool-calling wire format.
2. Skim `tool-use-and-function-calling.md` for the schema design patterns.
3. Go back to step 1's code and add your own tools.
4. If you need to call MCP servers (Claude Desktop, Cursor, etc. as tool sources), read `call-an-mcp-server-from-go.md`.

**Time: ~2 hours. Output: a working agent.**

### I want to add semantic search to my agent (RAG).

1. Read `rag-retrieval-augmented-generation.md` (why RAG, when to use it).
2. Read `rag-in-go-from-scratch.md` (pick a Store: Flat for <1M vectors, Qdrant for scale, pgvector for Postgres).
3. Go back to your agent from the reading path above.
4. Register `search_docs` as a tool in the agent loop. The store's `Search` method is your tool handler.

**Time: ~1.5 hours. Output: an agent that can search your docs and cite them.**

### I want to migrate from OpenAI to Anthropic (or vice versa).

1. Read `build-your-first-agent-in-go.md` or `build-your-first-agent-in-go-openai.md` (pick your target).
2. Skim the "Wire Format" table in the relevant doc.
3. The loop is identical. The change is at the API boundary: request encoding, response parsing, error handling.
4. `prompting-as-an-api-contract.md` covers the parts that *don't* change (the instruction and schema layers).

**Time: ~30 minutes. Output: the same agent pointing at a different API.**

### I'm designing a system that uses AI as a component (not an AI company).

1. Read `build-your-first-agent-in-go.md` to ground what the loop actually does.
2. Read `system-design/ai-foundations/agentic-loop.md` (architecture view: budgets, scheduler, cost curves).
3. Read `system-design/ai-foundations/context-window-economics.md` (how token cost and latency couple).
4. Decide: do you need RAG? Tool use? Structured output? Each links back here for the code walkthroughs.

**Time: ~2 hours. Output: a design doc that knows what it's trading off.**

### I'm deploying an agent and need observability and cost control.

1. From `build-your-first-agent-in-go.md`, instrument the five budgets (iteration count, token budget, wall-clock timeout, cost budget, model-signal budget).
2. Log and alert on every tool call and model response.
3. Read `system-design/ai-foundations/agentic-loop.md` for the staff-level budget design patterns.
4. Instrument cost per iteration and cost per user; set alarms.

**Time: ~1.5 hours. Output: alerts that wake you when something breaks.**

## Cross-References

### From This Folder to `system-design/ai-foundations/`

| If you just read … | System design primitive | Read … |
|---|---|---|
| `build-your-first-agent-in-go.md` | What is a context window cost-wise? | `context-window-economics.md` |
| `build-your-first-agent-in-go.md` | How do budgets work at scale? | `agentic-loop.md` |
| `tool-use-and-function-calling.md` | What makes a good tool surface? | `tool-surface.md` |
| `rag-in-go-from-scratch.md` | How do vector indexes work? | `vector-search-internals.md` + `embeddings-and-vector-retrieval.md` |
| Any prompt-driven code | How do I validate this safely? | `guardrails.md` |
| Any scaling question | What are the failure modes? | `evals.md` |
| Anything cost-sensitive | How do I reason about this at staff level? | `context-window-economics.md` + `agentic-loop.md` |

### From `system-design/ai-foundations/` to This Folder

When the architecture docs need a concrete example, they link here:

- `agentic-loop.md` → `build-your-first-agent-in-go.md` (code example)
- `tool-surface.md` → `tool-use-and-function-calling.md` (schema patterns)
- `embeddings-and-vector-retrieval.md` → `rag-in-go-from-scratch.md` (Store implementations)
- `guardrails.md` → `prompting-as-an-api-contract.md` (input validation frame)

## Scope and Sequencing

**Not in this folder:**
- Tutorial blogs that don't show runnable code.
- Prompt "recipes" (these belong in tool descriptions, PR descriptions, eval suites, not top-level docs).
- LLM theory (word2vec is the exception; read it only if you're implementing custom embeddings).
- Comparisons of every model. Model choice is a one-line swap in the code.

**Sequencing principle:** All docs are written to be readable in any order, but the build notes should be read first. If a build note mentions a concept, that concept gets a dedicated foundation doc elsewhere in this folder or in `system-design/ai-foundations/`.

**Style:** Match the voice of `build-your-first-agent-in-go.md`: concrete, suspicious of hype, honest about tradeoffs. Avoid "best practices" claims; instead show *which lever to pull under which constraint*.

## If You're Lost

- **"I want to use Claude API in Go"** → Start with `build-your-first-agent-in-go.md`.
- **"I want semantic search"** → Start with `rag-retrieval-augmented-generation.md`, then `rag-in-go-from-scratch.md`.
- **"I want to understand what I'm doing"** → Read the matching doc here, then follow the "Cross-References" table to the architecture layer.
- **"I want to build this in production"** → Read the code here, then read the architecture docs to understand the cost and failure modes.
