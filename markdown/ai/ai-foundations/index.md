# AI Foundations

System design tutorials for AI-powered systems. This folder mirrors `system-design/foundations/` but covers the primitives, patterns, and worked designs introduced by LLMs.

This document is the handoff brief. A session opening it cold should be able to pick the next note to write without asking further questions.

## Framing

AI system design is not a new discipline. It is **classical system design plus a handful of new primitives, minus a few assumptions that break** — determinism, bounded cost, bounded latency, and "same input gives same output."

Every doc in this folder should attach to that frame. A reader who already knows classical foundations (caching, replication, indexes, queues) should be able to *transfer* that intuition — not relearn it. New primitives are introduced by analogy to what the reader already owns, then the doc shows where the analogy breaks.

## Three Layers

| Layer | Lives in | What it covers | Mirrors |
|---|---|---|---|
| Foundations | `ai/ai-foundations/` (this folder) | One new primitive per doc | `system-design/01-request-path/` to `09-specialized-structures/` |
| Patterns | `ai/ai-foundations/patterns/` | Combinations of primitives | `06-consistency/04-idempotency-tokens.md`, `05-scaling-data/01-replication.md` |
| Worked HLDs | `system-design/10-problems/` | Capstone designs that use the primitives end-to-end | `07-read-path/01-caching-and-read-scaling.md`, `10-problems/04-ride-matching.md` |

## Spine doc — write first

`ai-for-the-systems-engineer.md`. Its only job is to translate each AI primitive into a systems concept the reader already owns:

| AI primitive | Systems analog | Where the analog breaks |
|---|---|---|
| Context window | RAM, but priced per token and bounded per call | Not infinite; no swap; eviction is the caller's problem |
| Embedding + vector index | Semantic index, no ACID | Fuzzy match; recall is not correctness |
| Tool / function call | RPC the model issues | Model picks when and what; you own the surface and the schema |
| Agentic loop | Event loop where the model is the scheduler | Cost and latency unbounded without an explicit budget |
| Eval | Regression test, probabilistic, judge-graded | Pass/fail is a distribution, not a bit |
| Guardrail | Input/output validation when both sides are probabilistic | Refusals, jailbreaks, schema drift |
| Prompt cache | L1/L2 cache, but keyed on prefix tokens | Cache hit depends on token-exact prefix, not semantic match |
| Model | A vendored remote service with no SLA on output shape | Versioning is the vendor's; behavior drifts under you |

Without this map, every later doc has to re-explain what is new. With it, every later doc says "remember the analog from the spine — here is where it breaks further."

Write this doc first. Every subsequent doc opens by referencing the relevant row.

## Foundation DAG

Like `foundations/index.md`: do not pre-create all notes. Create each when it becomes the active study node. The spine doc is the only exception — write it before anything else.

- [AI-F1] Context window economics — depends: spine — the new RAM
- [AI-F2] Embeddings & vector retrieval — depends: spine, F2 (Key and index design) — the new index
- [AI-F3] Tool surface — depends: spine — the contract between model and your code
- [AI-F4] The agentic loop — depends: AI-F3 — the new event loop, with a cost budget
- [AI-F5] Evals — depends: AI-F1 — the new test suite
- [AI-F6] Guardrails — depends: AI-F1, AI-F3 — probabilistic validation on both ends
- [AI-F7] Prompt and response caching — depends: AI-F1, F8 (Caching and CDNs) — where token-prefix caches fit the old cache hierarchy and where they do not
- [AI-F8] Observability for LLM apps — depends: AI-F1, AI-F4 — tracing prompts, measuring drift, replaying failures
- [AI-F9] Cost & latency budgets — depends: AI-F1, AI-F4 — per-token pricing, model routing, batching

### Companion deep-dives (mechanism layer for the foundations above)

- `vector-search-internals.md` — opens up the metrics (cosine, L2, dot), the index structures (Flat, IVF, HNSW, IVF-PQ), and the retrieval levers (threshold θ, cross-encoder re-rank, k). Companion to AI-F2.
- `hierarchical-memory-implementation.md` — concrete storage, lifecycle, packer, and eviction policies for the hierarchical-memory tactic from AI-F1.

## Patterns (once enough foundations are stable to combine)

- RAG — AI-F2 + AI-F1
- Tool use — AI-F3 + AI-F4
- Multi-model routing — AI-F9
- Human-in-the-loop — AI-F6 + classical workflow
- Structured extraction — AI-F1 + AI-F6
- Agentic workflows — AI-F4 + AI-F8. Frontier. **One doc max, not a sub-layer.**

## Worked HLDs (capstones)

These sit in `system-design/10-problems/` next to the ride-matching design, not inside this folder. They reference foundations the same way classical HLDs reference replication and caching.

- Design an on-call assistant for Kubernetes
- Design a doc-search-and-cite system over runbooks
- Design a code-review bot
- Design a structured-extraction pipeline

## Voice spec

This track keeps its own voice, separate from the system-design notes, which follow `markdown/system-design/AGENTS.md` instead. Concretely:

- One move per section; assertion-style headers.
- Opening hook in-scene, like *"Imagine I walk up to you and hand you …"*.
- Block quotes for memorable punchlines.
- Italics for *stress*; **bold** for first-use technical terms.
- 3–4 column comparison tables that contrast "what it gives you" vs "what it does NOT give you."
- ASCII diagrams over prose where possible.
- Returning frames: introduce a small frame once (e.g., for tool use: *planner / dispatcher / tool-surface / loop-controller*), then reuse it for the rest of the doc.
- "The staff-level question is …" pauses for the hard parts.
- Foreshadow the next foundation in the closing beat, so the folder reads as an arc and not a pile.

Calibrate the reader: staff engineer, deep distributed-systems experience, **no ML background**. Skip ML theory unless it changes a design decision. Use Go and Kubernetes examples when a concrete example is needed.

## Scope tradeoff — deliberate

This folder is opinionated about **AI as a component in classical systems**, not **agents as the system**. The choice is deliberate:

- Component patterns are stable and shipping in production today.
- Agentic patterns are still moving; teaching them as foundations would date the folder in months.
- 95% of what a backend engineer at a non-AI company builds is the first kind.

Agentic workflows get one pattern doc. They do not get a layer.

## Relation to `markdown/ai/`

`markdown/ai/` is the **developer integration** view — how to call the API, write a prompt as a contract, wire tool use, build a RAG pipeline. Code-first, SDK-level.

This folder is the **architecture** view — how to design a system that *contains* those pieces, with the same rigor the rest of `system-design/` applies to caching and replication.

The two cross-reference. They do not duplicate. When a foundation doc here needs a concrete code example, link out to the matching `markdown/ai/` doc instead of repeating it.

## Note policy

Same as `foundations/index.md`: do not create all foundation notes upfront. Create each when it becomes the active study node. The spine doc is the only exception — it gets written first because every other doc references it.
