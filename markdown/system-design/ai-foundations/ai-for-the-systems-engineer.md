# AI For The Systems Engineer

The spine of the AI foundations arc. Its only job is to hand the reader the eight new primitives, the closest classical analog for each, and the *one specific place* each analog breaks. Every other doc in this folder opens by pointing at one row of the map below.

## You Already Own Most Of This

If you have shipped distributed systems for ten years, the AI stack is mostly a vocabulary problem.

You already own **caches** — hierarchies of them, with eviction policies you have tuned and sometimes regretted. You already own **indexes**, the spectrum from B-trees to inverted indexes to bloom filters, picked by query shape and write rate. You already own **RPCs** — the contract, the schema, the retry policy, the idempotency token, the timeout. You already own **event loops** and the scheduler patterns built on top of them. You already own **regression tests** and the ritual of treating green-on-CI as a pre-merge gate. You already own **input validation** at trust boundaries and **output validation** at API edges. You already own the pattern of depending on a *vendored remote service* — a payments provider, an email gateway, a feature flag system — and the operational tax that comes with not owning its release cadence.

That is seven primitives, all of which already live in the bones of every backend engineer who has been on call for a real product. The AI stack adds *eight* genuinely new things, and every one of them maps to one of those primitives — at least at first glance.

The map is the whole point of this doc:

| AI primitive                  | Closest classical analog                                    | Where the analog breaks                                                            |
| ----------------------------- | ----------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| **Context window**            | RAM the model computes over                                 | Bounded per call; priced per token; no swap; eviction is the *caller's* problem    |
| **Embedding + vector index**  | A semantic index over your corpus                           | No ACID; fuzzy match; recall is *not* correctness                                  |
| **Tool / function call**      | An RPC the model issues to your code                        | The model picks *when* and *which*; you own the surface and the schema             |
| **Agentic loop**              | An event loop where the model is the scheduler              | Cost and latency unbounded without an *explicit* budget                            |
| **Eval**                      | A regression test, probabilistic, judge-graded              | Pass/fail is a distribution, not a bit                                             |
| **Guardrail**                 | Input/output validation when *both* sides are probabilistic | Refusals, jailbreaks, schema drift                                                 |
| **Prompt cache**              | An L1/L2 cache, keyed on prefix tokens                      | Hit depends on *token-exact* prefix, not semantic match                            |
| **Model**                     | A vendored remote service                                   | No SLA on output shape; behavior drifts under you between versions                 |

Read the table once, slowly. Each row is a *bridge sentence* the rest of the AI foundations arc will repeatedly point back at. Every downstream doc opens by referencing the relevant row and then immediately moves to the part of the right column that bites the deepest in production.

Three things are worth naming up front.

First, *the middle column is right.* If you ignore it and try to learn the right column from scratch — by reading ML papers, or by studying the transformer architecture, or by treating "prompting" as a new craft — you will be slower and confused by what is actually a familiar shape. The middle column is what gets you *started*; it is scaffolding, and scaffolding is not the building. But the scaffolding is correct.

Second, *the right column is consistent.* Every entry in the right column is a place where one of *four classical assumptions* stopped holding:

> Determinism. Bounded cost per call. Bounded latency per call. Same input gives same output.

When something in an AI system surprises you, it is almost always because you carried one of those four assumptions across the bridge from the analog. The first diagnostic reflex should be: *which assumption did I just import from the left column that does not hold in the right?* Context window economics breaks "bounded cost per call." Evals break "same input gives same output." Agentic loops break "bounded latency per call." The pattern is so reliable it is worth treating as a checklist.

Third, *the rows have a dependency order.* You cannot reason about an agentic loop without first owning context window economics. You cannot reason about guardrails without first owning evals. You cannot reason about RAG without first owning embeddings *and* the window. The rest of the AI foundations folder walks the eight rows in that order — `AI-F1` through `AI-F9` — and each doc opens by pinning the row at the top of the page so the reader never has to flip back here.

> The new stack is not new physics. It is eight new names for things you already know — each one with one place where the name is a lie.

The rest of this doc walks each row in turn. We start where the foundations folder starts: with the **context window**, the analog that breaks the fastest and the one almost every other primitive ends up touching.
