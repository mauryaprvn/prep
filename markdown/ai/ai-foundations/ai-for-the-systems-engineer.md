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

Every row-walk below has the same four moves: *the analog* (the classical primitive you already own), *the break* (the one assumption that does not survive the crossing), *the example* (the production failure mode that lands the break), *the read-next* (the foundation doc for the full treatment). Read them in order; by row three the rhythm will be obvious.

## Row 1 — Context Window: Capacity Is Cost

**Analog.** The context window is the **RAM** the model computes over for a single call. Like RAM, it has a fixed upper bound. Like RAM, what is in it during the call determines what the computation can use. Most analogies stop there. This one stops one sentence later.

**Break.** In classical RAM, capacity and cost are *separate levers* — you can buy RAM you do not use, or use RAM you have already paid for. In the context window, **capacity *is* cost.** Every token you allocate is a token you are billed for, on every call, with no idle headroom you can leave on the table. There is no swap. There is no GC. There is no *"later"* — the buffer is allocated, billed, and destroyed *per call.*

**Example.** A team ships a "remember the last 50 turns" chat feature on a Tuesday. The bill is up 38× by Thursday — not because traffic spiked, but because every active session's full history now re-ships on every turn, multiplied across every user. The bug is not in the code. It is in the resource model: they were thinking of context the way they think of a database row (store once, read cheap) when it is the other shape — a working set re-paid in full on every call.

**Read next.** `AI-F1` for the full treatment — anatomy of the six slots, two-meter pricing, the architect-controlled vs session-driven split, and the five eviction tactics matched to workload shape.

## Row 2 — Embedding + Vector Index: Recall Is Not Correctness

**Analog.** An embedding plus a vector index is a **semantic index** over your corpus — query by meaning instead of by token. The data structure under the hood is new (HNSW, IVF-PQ, flat-flat depending on scale), but the API shape is the inverted index you already know: insert documents, query with a key, get top-k results.

**Break.** A classical index returns *the rows that match the predicate.* A vector index returns *the rows nearest to the query in embedding space* — which is not the same thing. There is no `WHERE field = value`; there is *"the ten points closest to this point in a 1,536-dimensional cloud,"* and "closest" is a property of the embedding model, not of your domain. **Recall is not correctness.** A top-k that scored 80% relevant on a benchmark can be 30% relevant on the specific query the user typed at 3 AM, and your system has no `NOT FOUND` to fall back on — it always returns *something.*

**Example.** A docs-search-and-cite system over engineering runbooks returns three runbooks for the query *"increase pod memory limit"*: one about pod CPU, one about memory leaks, one about resource quotas. The first two share keywords; none answer the question. The vector index did its job; the embedding model's notion of "close" did not match the engineer's. There is no constraint failure, no exception, no log line — just a top-3 that looks plausible until someone reads the actual answer.

**Read next.** `AI-F2` for embedding model choice, index structures at scale, hybrid (BM25 + vector) retrieval, and the recall/precision discipline that turns *"always returns something"* into a useful system.

## Row 3 — Tool / Function Call: The Model Picks When And Which

**Analog.** A tool call is an **RPC the model issues to your code.** You define an interface (the tool's name, description, JSON argument schema); the model emits a "call this with these args" message; your code executes; you return the result; the model reads it and continues. Same wire shape you have shipped in a hundred microservices.

**Break.** In a classical RPC, *the caller is your code* — you decided to call `payments.charge()` and you passed the arguments. In a tool call, **the model is the caller.** It decides *whether* to call, *which* tool to call, *what* arguments to pass, and *how* to react to the response. You own the surface (which tools exist, what they accept, what they return) and the schema (the contract the model is expected to honor); you do not own the choice of when to invoke. That inversion is the whole shift: every tool you expose is one the model might invoke unexpectedly, with arguments you did not anticipate, in a sequence you did not design.

**Example.** A team exposes a `delete_user(user_id)` tool to a support assistant, with a description that says *"Use this to deactivate a user account."* On the 200th call of the day, a user asks the assistant to *"clean up my old account from years ago"* — the model picks `delete_user` with the *current* user's ID. No retry policy, no idempotency token, no circuit breaker would have caught it. The classical reflexes apply to the *transport*; the new reflex is to ask of every tool, *what does this let the model do if it takes me at my word in a way I did not expect?*

**Read next.** `AI-F3` for tool-surface design — naming, description writing, schema constraints, the router pattern for lazy tool exposure, and the rule for which actions belong behind tools at all versus behind a confirm-with-human step.

## Row 4 — Agentic Loop: Cost And Latency Are Unbounded By Default

**Analog.** An **agentic loop** is an event loop where the model is the scheduler. The pattern is familiar: receive an event (the user's turn), dispatch work (tool calls), read results, decide what to do next, repeat until done. You have written this in Go with channels, in Node with `async/await`, in Kubernetes with controllers reconciling state.

**Break.** Every event loop you have ever written had a *termination condition you wrote.* In an agentic loop, **the model decides when to stop.** It also decides how many tool calls to issue per iteration, whether to retry a failed call, and whether to recurse. Without an explicit budget — a hard cap on iterations, on tokens, on wall-clock, on dollars — the loop runs until the *model* decides it is done, which can be one iteration or fifty. And the context pool from row 1 gets re-paid on *every* iteration, so a six-iteration loop costs roughly six times the per-call number, with each iteration's response folding into the next iteration's history.

**Example.** A code-review bot is asked to *"make sure the PR is consistent with the codebase."* It runs grep, reads twenty files, runs grep again, runs the test suite, reads more files, asks itself for a second opinion, and three minutes later returns a 40-line summary that costs $7. No code is broken. The bot did exactly what was asked. The team did not write a budget, and the model read *"make sure"* as license to keep looking.

**Read next.** `AI-F4` for the loop controller, the three classes of budget (iteration count, token spend, wall-clock), the *planner / dispatcher / tool-surface / loop-controller* frame, and the patterns for resuming a loop after a timeout without re-paying from scratch.

## Row 5 — Eval: Pass/Fail Is A Distribution

**Analog.** An **eval** is a regression test — a body of inputs with expected outputs you run against the system to catch behavior change. Same instinct as your unit tests: define inputs, define expected outputs, fail the build if the deltas exceed a threshold.

**Break.** A classical test produces *one bit*: pass or fail, deterministically, every time. An eval against an LLM produces a **distribution.** The same input run twice may give different outputs; the same output may be "right" for some users and "wrong" for others; *"right"* itself is often graded by *another model* whose judgment is also a distribution. Pass/fail is a number between 0 and 1, with a confidence interval, and a regression is *"the score moved from 0.84 to 0.79 — is that noise or a real change?"* The discipline of testing is the same; the statistical machinery you have to wrap around it is new.

**Example.** A team ships a tweak to the system prompt to make the assistant *"more concise."* Their unit tests pass. Their eval suite reports the *helpfulness* score dropped from 0.82 to 0.78. They argue for two days about whether to ship: 0.78 is still above the threshold, but the *helpfulness-on-complex-questions* subscore moved from 0.71 to 0.62. They needed a per-segment eval breakdown, a confidence interval, and a holdout set to know whether they were looking at sampling noise or at the prompt change actually making the assistant worse at the hard questions.

**Read next.** `AI-F5` for eval taxonomy (golden sets, head-to-head, judge-graded, human-rated), the discipline of holdout sets and confidence intervals, and the rule of pairing every prompt change with a paired-sample test before shipping.

## Row 6 — Guardrail: Both Sides Are Probabilistic

**Analog.** A **guardrail** is input/output validation — a layer at the trust boundary that decides whether bytes get through. Same instinct as the validator in front of your REST API: reject malformed input, sanitize untrusted output.

**Break.** Classical validation has *one probabilistic side and one deterministic side.* The input might be hostile, but the *check* is deterministic — a regex matches or it does not, a JSON schema validates or it does not. With an LLM, **both sides are probabilistic.** The input may be a normal user request or a prompt-injection attempt encoded in three layers of indirection; the output may obey your schema, or it may not, with the failure mode being "valid JSON of the wrong shape" or "almost-JSON that needs one bracket fixed." The validator itself is sometimes *another model call* — probabilistic checks on probabilistic outputs — and the failure categories are new: jailbreaks, refusals, schema drift across model versions, the model *"helpfully"* reformatting its response.

**Example.** An extraction pipeline that pulls structured fields from invoices ships fine for six months. A vendor updates their invoice template. The model now returns the right fields but in a slightly different JSON shape — the `total` field is now `total_amount`. Schema validation rejects every output for two hours before someone wakes up. The fix is not just a schema update; it is the realization that the contract with the model is a *soft contract* that can drift under you between vendor template changes you do not control and model version changes you only partly control.

**Read next.** `AI-F6` for guardrail patterns at both ends (input classifiers, output validators, structured-output enforcement), refusal handling, jailbreak surfaces, and the rule for when to fall back to a deterministic extractor when the probabilistic one drifts.

## Row 7 — Prompt Cache: Hits Are Byte-Exact, Not Semantic

**Analog.** A **prompt cache** is the L1/L2 caching pattern: hot items get served faster and cheaper than cold ones. Providers charge a fraction of the input rate (today, ~10%) for tokens served from a cached prefix instead of recomputed from scratch. Familiar shape: cache key, cache value, hit rate, TTL.

**Break.** Every cache you have ever shipped lets you choose the **cache key.** You hash the request after normalizing case, sorting query parameters, stripping whitespace. The prompt cache does not give you that choice — the key is the *byte-exact token prefix* of your input. One whitespace change at position 5 invalidates everything from position 5 onward. There is no semantic match (*"these two prompts mean the same thing — serve the cached one"*); there is only "are the tokens identical, in order, from the start, up to some boundary." TTLs are short (minutes today). And the moment two engineers A/B-test two system prompts side by side, the cache splits and the discount evaporates on both branches.

**Example.** A team enables prompt caching, sees their input bill drop 40%, and celebrates. Two weeks later an experimentation framework starts swapping a single-line phrasing change in slot 1 for 50% of traffic. The discount vanishes on both arms of the experiment because each arm now has a unique byte prefix; the bill snaps back to pre-cache levels. The bug is not in the cache — the cache worked exactly as advertised. The bug is in *believing* the cache was keyed on what the prompt *meant* rather than on the literal bytes.

**Read next.** `AI-F7` for cache-hit accounting, the prefix-stability discipline (lock the static slots so the prefix never moves), TTL management, and how prompt caching interacts with the static-vs-session split from `AI-F1`.

## Row 8 — Model: The SLA Is A Release-Note Diff

**Analog.** The **model** is a vendored remote service — same shape as the payments provider, the email gateway, the geocoder you have already integrated. You do not own the implementation; you call an endpoint, you read a response, you pay per call.

**Break.** Every vendored service you have ever depended on has *some* SLA on output shape — the payments API returns a `charge` object with documented fields; the geocoder returns coordinates in a defined format. Schema changes are versioned, communicated, deprecation-windowed events. With a model, **there is no SLA on the output shape.** The vendor publishes a new model version; the old one eventually deprecates; your prompts produce subtly different outputs against the new version even when you have not touched a line of code. The drift is not malicious — it is intrinsic. The model is a learned function and the new function is *slightly different* than the old one, in ways the release notes only partially describe. Worse, even on a *single* model version, the same prompt produces a distribution of outputs (back to row 5), so *"did our prompt actually break, or are we looking at sampling variance?"* is a real question to answer before rolling back.

**Example.** A team pins to a specific model version (good!). Six months later, the vendor deprecates it. They migrate to the successor on a Friday afternoon. By Monday, three structured-extraction pipelines are silently producing fields in subtly different units — dates as `2026-05-24` instead of `05/24/2026`, currencies as `1500.00` instead of `$1,500.00`. Schema validators caught some of it. Evals caught some of it. Downstream consumers (which had not been instrumented for drift) caught the rest, in the form of customer complaints.

**Read next.** No single foundation doc here — the model-as-service concern is woven through the rest. `AI-F5` (evals) is how you detect drift *across* versions. `AI-F8` (observability) is how you detect drift *within* a version. `AI-F9` (cost & latency budgets) is how you manage the multi-model routing pattern that lets you migrate without a flag day.

## How To Use This Doc

The spine is a reference, not a tutorial. Three uses.

**Pre-flight a new design.** Before you start, walk the rows the design touches and ask, for each, *which assumption from the right column am I about to import without realizing it?* Most production AI bugs are pre-existing in this exact form — `bounded cost per call` imported into the agentic loop section of the design, `same input gives same output` imported into the test plan, `byte-equal == semantic-equal` imported into the cache layer.

**Diagnose a surprise in production.** When something breaks unexpectedly, find the row whose right-column entry matches the surprise. Then open the corresponding foundation doc for the depth needed to actually fix it. Most LLM production incidents are *one row deep* — the team carried a single assumption across a single bridge.

**Onboard another engineer.** Hand them this doc first. The eight bridges are the fastest way to make their distributed-systems instincts useful instead of misleading. The wrong onboarding move — *"go read the transformer paper"* — produces engineers who understand attention heads and still ship `delete_user` from a tool surface.

Reading order for the rest of the folder follows the dependency lines in `index.md` and the numbered prefix:

```text
   spine ──► AI-F1 ──► AI-F2 ──► AI-F3 ──► AI-F4 ──► AI-F5 ──► AI-F6 ──► AI-F7 ──► AI-F8 ──► AI-F9
              │          │          │          │          │          │          │          │
              └──────────┴──────────┴──────────┴── each opens by pinning its row ──────────┘
```

`AI-F1` is the immediate next read. It picks up the context-window row and gives it the full treatment — anatomy, two-meter economics, eviction, the staff-level checklist. The rest of the arc opens against the row above and walks one further into the right column.

> Seven primitives you already own. Eight new names. One place where each name is a lie. The rest of the folder is the field guide to the lies.
