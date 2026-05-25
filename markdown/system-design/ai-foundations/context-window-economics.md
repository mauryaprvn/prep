# Context Window Economics

The first foundation. The LLM is a process. The **context window** is its RAM. And you — yes, you, the systems engineer who has not hand-managed a buffer in fifteen years — are now the page replacement algorithm. This doc unpacks what that sentence actually costs.

## You Are The Page Replacement Algorithm Now

Every system you have ever shipped has quietly handed memory management to someone else.

The OS pages dirty memory to disk for you. The JVM runs a generational GC for you. Postgres evicts hot buffers from the shared buffer pool for you. Redis runs LRU — or LFU, or whatever you configured three years ago and stopped thinking about — for you. Even the L1 cache on your CPU has a replacement policy baked into silicon. You write `make([]byte, 1<<20)` in Go and forget the byte ever existed.

The context window hands the entire job back to you.

There is no kernel here. There is no swap. There is no `vm.overcommit_memory` to tune, no `maxmemory-policy` to set on a cluster, no Horizontal Pod Autoscaler that grows the deployment when the heap fills up. The window is a *fixed-size buffer of tokens* — call it 200,000 today, because that's roughly the going rate on the frontier models — and on every single call:

```text
   your code packs the buffer
   ──────────────────────────►
   ┌──────────────────────────────────────────┐
   │ system │ tools │ history │ rag │ user │ ?│   ← model writes its reply into the tail
   └──────────────────────────────────────────┘
                                              ▲
                                   meter stops here, invoice arrives
```

Pack, model writes, buffer is discarded, meter runs. There is no continuity between call 46 and call 47 except *whatever bytes you chose to ship again.*

Whatever ends up in that buffer on call number 47 is whatever your code put there. There is no library that does the packing for you. There is no abstraction that hides it from you. If you do not decide, the framework you are using decided — and the framework's choice is almost certainly wrong for your workload, because the right choice depends on a tradeoff between cost, latency, and answer quality that no general-purpose library can guess from outside.

Here is what that looks like in practice. A team I worked with shipped a "remember the last 50 turns" feature on a Tuesday. By Thursday morning their LLM bill was up 38×. No traffic spike. No model change. They had simply — in classical-systems terms — taken every active session's *entire conversation history* and pinned it into the working set on every call, multiplied by every active user, every turn. There was no swap to soak the damage. There was no GC to find the dead objects. The window grew, the meter ran, and the invoice arrived on Friday.

That is not a bug in the code. It is a bug in the *resource model* the team was using. They were thinking about context the way they think about a database row — store it once, read it cheaply forever. Context is the other shape. It is a working set *you re-ship in full, on every call, and you pay rent on every byte, every time.*

> The staff-level question is not *"how big is the context window?"* It is *"who is your page replacement algorithm, and is it any good?"*

If the answer is "the framework," you do not have one. If the answer is "the model will figure it out," you do not have one. If the answer is "we truncate when we hit the limit" — you have one, and now we can talk about whether it is the right one.

The rest of this foundation is about earning a better answer.

## The Buffer Has Six Slots, Not One

When we said *"your code packs the buffer,"* we glossed over an uncomfortable fact. The buffer is not one slot. It is at least six. And on most production calls, the thing the user actually typed is the *smallest* of them.

Here is the diagram from the opening, expanded:

```text
  ┌──────┬──────┬───────────┬─────────────────┬───────┬─────────────┐
  │  1   │  2   │     3     │        4        │   5   │      6      │
  │ sys  │ tool │ retrieval │  conversation   │ user  │  reserved   │
  │prompt│specs │   (RAG)   │   history       │ turn  │   output    │
  └──────┴──────┴───────────┴─────────────────┴───────┴─────────────┘
     │      │        │             │             │           │
     │      │        │             │             │           └─ space the model needs to write into
     │      │        │             │             └─ the only thing the user typed this turn
     │      │        │             └─ everything said earlier in this session
     │      │        └─ chunks pulled from your vector store this call
     │      └─ JSON schemas for every tool you exposed
     └─ persona, rules, refusal policy, formatting hints
```

Walk them in order. For each slot the question is the same: *who put this here, what does it cost, and what happens when I shrink it?*

**Slot 1 — the system prompt.** Instructions the model sees before anything else. Persona, allowed behaviors, refusal policy, formatting requirements, that one weird rule a teammate added in March to fix that one weird bug. The same bytes on *every single call.* That feels free; it is the most expensive thing in the room. A 4,000-token system prompt at one million calls per day is four billion input tokens per day before anyone has typed anything. The good news: this slot is the prime candidate for **prompt caching**, where the provider gives you a discount for re-sending an exact byte-for-byte prefix. The bad news: cache hits are *token-prefix exact*, so the moment someone A/B-tests two system prompts side by side, the cache splits and the discount evaporates.

**Slot 2 — tool specifications.** If you are doing tool calling, you ship the JSON schema of *every* tool the model is allowed to invoke, on every call. A surface of thirty tools with three-paragraph descriptions and nested parameter schemas is easily 8,000–15,000 tokens. The reader who has not measured this is usually shocked the first time they do. *Tools cost tokens whether the model uses them or not.* We will dedicate `AI-F3` to the tool surface for exactly this reason — it is its own design problem.

**Slot 3 — retrieved context.** RAG chunks pulled from your vector store this call. Sized by *your* retrieval policy — top-k, max-tokens, dedup, rerank cutoff. The most variable slot, and the one with the worst signal-to-noise ratio in production: most teams leave top-k at 10 and never look again, paying for ten chunks when three would answer the question.

**Slot 4 — conversation history.** Everything the user and the model have said earlier in this session. The slot that broke the team in the opening beat. Unbounded in principle, *re-shipped in full on every turn*, growing linearly with session length. Almost every catastrophic LLM bill in the wild originates here.

**Slot 5 — the user turn.** What the user just typed. Usually the smallest slot in the buffer by a wide margin. It is faintly painful how much energy goes into prompt-engineering this slot while slots 1–4 — which on a typical call are 50× larger — go un-audited.

**Slot 6 — reserved output budget.** Not bytes you wrote. Bytes you promised *not* to use, because the model needs room to write its reply into the same buffer. Skip this reservation and you set up a class of bugs where a long enough input silently truncates the model's reply mid-token. This slot is where input and output draw from the same pool — a thread we will pull on hard in the next beat.

Now, a real call. Here is what a representative production "support chatbot, sixth turn, RAG enabled, modest tool surface" looks like in tokens, on a 200k-window model:

| Slot                          | Typical tokens | % of window | Who controls it                    |
| ----------------------------- | -------------: | ----------: | ---------------------------------- |
| 1. System prompt              |          4,000 |        2.0% | Architect. Same every call.        |
| 2. Tool specs                 |          9,000 |        4.5% | Architect. Same every call.        |
| 3. RAG chunks                 |          6,000 |        3.0% | Retrieval policy.                  |
| 4. Conversation history       |         12,000 |        6.0% | Grows linearly with turns.         |
| 5. User turn                  |            120 |        0.1% | The user.                          |
| 6. Reserved output            |          4,000 |        2.0% | Architect. Bytes saved, not spent. |
| **Total per call**            |     **35,120** |   **17.6%** |                                    |

Two things to notice.

First: the user's actual question is *0.1%* of the buffer. Everything else is scaffolding. Second: slots 1, 2, and 6 are completely under your control as an architect — they have nothing to do with what the user asked — and together they account for 8.5% of every call, forever.

> The slots you control statically dwarf the slot the user drives. That is the working set.

That is what you are the page replacement algorithm *over*. Not "the user's question." The whole stack underneath it.

## Two Meters Drinking From One Pool

Every LLM call is metered twice.

You pay for the tokens you put *into* the window — the system prompt, the tool specs, the RAG chunks, the history, the user turn. You pay separately for the tokens the model *writes out* — its reply, the JSON it emits for a tool call, the chain of thought it produces if thinking is enabled. Two distinct lines on the invoice. The *same* fixed window.

```text
                              ┌─────────── one fixed pool ───────────┐
        $ per million in   →  │  system │ tools │ rag │ history │ ↘  │
                              │                                   ↘  │  ← model writes here
        $ per million out  ←  │                                    ↘ │
                              └──────────────────────────────────────┘
                               ▲                                    ▲
                       meter 1: input                       meter 2: output
```

Two things in this picture are not classical.

First, the meters run at *different rates*. Output is structurally more expensive than input — across providers, across model tiers, across years, the ratio holds: roughly **four to five times more per token to write than to read.** Today's frontier pricing makes the asymmetry concrete:

| Tier (today)                  | Input ($/M tok) | Output ($/M tok) | Ratio |
| ----------------------------- | --------------: | ---------------: | ----: |
| Frontier large (Opus-class)   |          ~15.00 |           ~75.00 |    5× |
| Workhorse mid (Sonnet-class)  |           ~3.00 |           ~15.00 |    5× |
| Cheap small (Haiku-class)     |           ~0.80 |            ~4.00 |    5× |
| Self-host open-weight ~70B    |           ~0.20 |            ~0.60 |    3× |

Specific numbers drift quarter to quarter; the *ratio* is durable. Plan for it.

Second, both meters draw from the same physically shared buffer. Input bytes and output bytes do not have separate capacity budgets. They have the *same* budget. Whatever input does not consume, output may — and not a token more.

In classical systems, **cost and capacity are different levers.** A bigger Postgres instance gives you more RAM (capacity) and a bigger bill (cost), but you can pull each independently — you can buy RAM you don't use, or use the RAM you have without buying more. In the context window, capacity *is* cost. Every token you allocate is a token you are billed for. There is no idle headroom you can leave on the table to save money for later, because there is no "later" — the buffer is allocated and billed *per call*, then destroyed.

Apply both facts to the support-chatbot call from the previous beat. Input across slots 1–5 totals 31,120 tokens. Say the model writes a 2,000-token reply on the Sonnet tier:

```text
   input:   31,120 × $3.00  / 1,000,000  =  $0.0934
   output:   2,000 × $15.00 / 1,000,000  =  $0.0300
   ──────────────────────────────────────────────────
   total per call                          =  $0.1234
```

The reply is *6% of the tokens* and *24% of the cost.* That is the asymmetry, on one page.

Now re-read the previous beat's table *as a budget,* with each slot's share of the bill instead of its share of the window:

| Slot                          | Tokens | Cost share | Notes                                  |
| ----------------------------- | -----: | ---------: | -------------------------------------- |
| 1. System prompt              |  4,000 |       9.7% | Architect-controlled. Same every call. |
| 2. Tool specs                 |  9,000 |      21.9% | Architect-controlled. Same every call. |
| 3. RAG chunks                 |  6,000 |      14.6% | Retrieval policy.                      |
| 4. Conversation history       | 12,000 |      29.2% | Grows linearly with turns.             |
| 5. User turn                  |    120 |       0.3% | The thing everyone tunes.              |
| 6. Output (actual written)    |  2,000 |      24.3% | Priced 5× input rate.                  |

The architect-controlled slots (1, 2) eat ~32% of every bill before the user has typed anything. The history (4) eats another ~29% and grows linearly. The reply (6) eats ~24% on a *short* reply and grows fast if the model gets chatty. The user's question (5) is a rounding error.

There is a second-order consequence the previous beat foreshadowed. The reservation in slot 6 is not just bytes saved from the budget — it is *bytes that compete with the prompt for room.* Inflate the system prompt and you do not merely pay more; you push the ceiling down on how long the model is allowed to reply on this same call. Beyond a certain prompt size the model is silently *forced* to be terse, or to truncate, or to refuse complex outputs that don't fit.

> Every token you spend on the prompt is a token the model cannot spend on the reply. Cost and capacity are the same lever, pulled in opposite directions.

That is the deepest break from RAM in this whole document. RAM does not care what you write in it. The context window cares about the shape of *both ends at once.*

> The staff-level question is not *"can I afford this call?"* It is *"which slot do I shrink next, and what does the answer get worse at when I do?"*

That question is what the next beat is built around.

## Fix What You Own Before You Fight What You Don't

The previous beat split the six slots into two camps without naming them. Name them now: **architect-controlled** (slots 1, 2, 6) and **session-driven** (slots 3, 4, 5).

The architect-controlled slots have two properties the session-driven slots do not. First, *no answer-quality regression* when you shrink them — a leaner system prompt or a smaller tool surface only hurts if you remove something the model actually needed, and the user never notices the slot got smaller. Shrinking conversation history, by contrast, can directly make the model forget the user's name. Second, *permanent payoff* — a fix here saves tokens on every call you will ever serve from that point forward. A fix to history saves tokens only on *this* session.

Architect-controlled slots are therefore where you start. *Always.* Before any eviction strategy, before any summarization, before any caching trick — fix the static slots first, because the math is one-sided.

Three disciplines, in order of leverage.

**1. System prompt minification.** Most production system prompts are full of bytes that earn nothing. Three patterns recur. *Restating model defaults* — "Be helpful. Be honest. Refuse harmful requests." — the model has been trained for this; you are paying to remind it of its own personality. *Stale few-shots* — five three-paragraph examples that worked great for the prototype and were never re-evaluated against the current model, which is two generations newer and no longer needs them. *Instructions that belong in tool descriptions* — telling the model *how* to call the lookup tool, in the system prompt, when the tool's own JSON schema is where the model actually looks during a tool call. A typical refactor:

```text
   before:  4,000 tokens
   after:   1,400 tokens   (delete model-default reminders, drop stale few-shots,
                            move tool how-tos into the tool descriptions)
   savings: 2,600 tokens × every call, forever
```

The discipline: every line in the system prompt earns its keep by being something the model *demonstrably gets wrong without it.* If no one on the team can produce the failing example, the line goes.

**2. Lazy tool surfaces.** Shipping thirty tool specs on every call when the model uses two of them is the most expensive habit in modern LLM apps. The fix is a **router**: a small upstream call — often to a cheaper model (Haiku-class) or a fine-tuned classifier — that decides which subset of tools the main call actually needs, and only ships those specs.

```text
                    ┌─ user turn ─┐
                    │             │
                    ▼             │
              ┌──────────┐        │   ┌─────────────────────────┐
              │  router  │ ───────▶  │   main LLM call          │
              │  (cheap) │  picks    │   ships only the         │
              └──────────┘  3 of 30  │   3 relevant tool specs  │
                                     └─────────────────────────┘
```

A typical refactor:

```text
   before:  9,000 tokens of tool specs on every expensive call
   after:   1,200 tokens (3 picked specs) + ~150 tokens of router prompt on a cheap call
   savings: ~7,650 tokens per call on the expensive tier
```

The two-stage cost is almost always net-positive: the router is small, runs on a cheap tier, and prevents the expensive tier from re-reading a tool catalog it does not need. There is a *latency* cost — one extra round trip — that you accept consciously, or hide behind tool-spec caching on the main call (see `AI-F7`).

**3. Defensive output budgeting.** The reserved-output slot is the one engineers either ignore or over-provision. Both fail. Ignoring means a long enough input silently truncates the reply mid-token in production. Over-provisioning — reserving 8,000 tokens "just in case" on routes that reply with 200 — costs nothing on the bill (the meter runs on actual output) but costs *headroom*: every reserved token is a token unavailable to the prompt. The correct discipline is **per-route reservation**, calibrated from real output distributions in your traces, not vibes.

```text
   bad:   reserve 8,000 on every route       → cap your prompt at 192k on a 200k model
   good:  reserve p99(observed_output) × 1.2 → tight headroom per route
```

A "classify this ticket" route reserves 50. A "draft a customer reply" route reserves 800. A "produce a structured extraction" route reserves whatever the schema demands plus a safety margin. Three numbers, three routes — measured, not guessed.

Run the three disciplines on the support-chatbot from the previous beats and the architect-controlled budget collapses:

| Slot                              | Before | After | Per-call savings |
| --------------------------------- | -----: | ----: | ---------------: |
| 1. System prompt                  |  4,000 | 1,400 |            2,600 |
| 2. Tool specs                     |  9,000 | 1,200 |            7,800 |
| 6. Output reservation             |  4,000 |   800 |       (headroom) |
| **Architect-controlled subtotal** | 17,000 | 3,400 |       **10,400** |

At one million calls per day on the Sonnet tier, that is **$31,200 per day** in input cost saved — every day, indefinitely, with no change to answer quality and no risk to user experience. The numbers are five times bigger on an Opus-class tier and scale linearly with call volume. Most teams have never run this audit, which is why the savings are sitting on the floor.

> Before you architect a summarization pipeline or a vector-recall layer, run the audit on slots 1, 2, and 6. The payoff is permanent, the regression risk is zero, and most teams have never done it.

The next beat is where it gets harder: the session-driven slots, where every eviction tactic is *also* an answer-quality tradeoff, and the engineer's job stops being "delete the obvious waste" and starts being "decide what the model is allowed to forget."

## Deciding What The Model Is Allowed To Forget

Now the hard part.

The static slots had one-sided math: shrink them, save money, no regression. The session-driven slots do not. Every byte you remove from the conversation history is a byte the model can no longer reference, and the failure mode is not *"the call got cheaper."* It is: *"the model confidently answered using a stale version of the user's account, because the turn where the user said 'no, the* other *account' fell out of the window three turns ago."*

So this beat is not a list of tactics ranked by cheapness. It is a list ranked by *which class of information each one preserves.* Pick the one whose preservation guarantee matches your workload. Pick wrong and you will not learn until production.

Five tactics, in order of increasing sophistication and operational surface.

**1. Hard truncation.** When the buffer approaches its limit, drop the oldest tokens until you have room. Simple, cheap, and almost always wrong for stateful conversations. The model loses *the entire prefix* — including slot 1 if you're not careful — and has no memory that anything was lost. *Failure mode:* the user opens with *"I want to cancel my Pro subscription, my account is X"* on turn 1. By turn 30, that turn is truncated. The model says: *"Sure! What's the account number?"* — a question the user has already answered. Acceptable only for *stateless, single-turn* workloads where the next call does not depend on the previous one (one-shot translation, classification, extraction).

**2. Sliding window with anchor.** Always keep slot 1. Always keep the last N turns. Drop everything in the middle. The default in most chat frameworks because it is conservative without being trivial — the system prompt is never lost, and the model has full fidelity on what *just* happened.

```text
   buffer:  [ system │ turn-N-9 │ turn-N-8 │ ... │ turn-N-1 │ turn-N ]
                     └────────── always the most recent N ─────────┘
   dropped: turns 1..N-10            ← invisible to the model
```

*Failure mode:* anything the user said in the middle is gone. A 50-turn support session where the critical detail was on turn 7 looks identical to one where turn 7 never happened.

**3. Rolling summarization.** When the history grows past a threshold, send it to the *model itself* (often a cheaper tier) with the prompt: *"Summarize the conversation so far, preserving any facts the user stated about themselves or their intent."* Replace the dropped history with the summary on the next call. You now carry a compressed representation of the past instead of the verbatim past.

```text
   turn 30:  [ system │ ← summary of turns 1..20 → │  turns 21..30  ]
                       │←       ~800 tokens      →│ │←  verbatim  →│
```

Works dramatically better than truncation for long stateful conversations. But it has a quiet and devastating *failure mode:* **the summarizer decides what is important.** If the model summarizing turns 1–20 does not think the user's mention of being a Type 1 diabetic on turn 4 is relevant to a refund conversation, it drops it. Three turns later when the user asks about insulin pump returns, the model has no idea. You will not catch this in evals unless your evals specifically test for *long-tail facts buried in early turns* — and most evals do not.

**4. Semantic recall from a side store.** Stop carrying history in the window at all. Write each turn to a vector store as it happens. On every new call, embed the *current user turn,* retrieve the top-k most semantically similar past turns from this session (or across sessions), and inject only those into slot 3 of the next call.

```text
                   ┌──────────────────────────┐
    each turn ───▶ │  per-session vector DB   │
                   └────────────┬─────────────┘
                                │  query: embed(current turn)
                                ▼
                        top-k relevant past turns
                                │
                                ▼
                     injected into slot 3 of next call
```

Solves the "long-tail fact buried in turn 4" problem — *if* the user's new turn is semantically close to turn 4. *Failure mode:* recall quality is now your problem. If the user says *"what about the pump?"* and your embedding model does not know "pump" is semantically close to "diabetic" from turn 4, the relevant turn is not retrieved, and the model is back to amnesia. You have also pushed the problem one layer down — you now own the vector store, the embedding model drift, and stale-turn eviction *there.* (This is exactly the surface `AI-F2` is about.)

**5. Hierarchical memory.** Combine 2 and 4 with explicit promotion and demotion rules. Recent turns live verbatim in the window (sliding window — the *short-term* memory). When they age out, they are summarized and either written to a per-session vector store (the *long-term* memory) or discarded by rule. On each new call, the packer composes: system prompt + summary of mid-history + last N turns verbatim + top-k recalled long-term turns relevant to the current turn.

```text
    ┌────────────────── one packed buffer ─────────────────────┐
    │ sys │ tools │ recalled-LTM │ summary │ last-N │ user │ ✎ │
    └──────────────────────────────────────────────────────────┘
              ▲           ▲          ▲          ▲
              │           │          │          │
           static    long-term    mid-history  short-term
                     recall       summary      verbatim window
```

This is what the "memory" features in production assistants actually do under the hood. It is also where the engineering surface explodes: you now own promotion policies, demotion policies, store eviction, embedding refresh, recall evaluation, *and* the per-call packing logic. No library gets this right for you — the rules are workload-specific. (For the concrete implementation — STM as a Redis list, MTM as a per-session summary blob, LTM as a vector store with importance/TTL/dedup eviction, plus the packer function and the known failure modes — see `hierarchical-memory-implementation.md`.)

Lay the five side by side along the dimensions that matter:

| Tactic                  | Tokens saved | Preserves verbatim         | Can lose                                   | Operational surface          |
| ----------------------- | -----------: | -------------------------- | ------------------------------------------ | ---------------------------- |
| Hard truncation         |         high | Most-recent turns          | Everything older                           | Trivial                      |
| Sliding window + anchor |         high | System + recent N          | All middle turns                           | Trivial                      |
| Rolling summarization   |         high | Recent N + compressed past | Whatever the summarizer omitted            | + one extra model call       |
| Semantic recall         |    very high | Only retrieved past turns  | Anything semantically distant from "now"   | + vector store, embedder     |
| Hierarchical memory     |    very high | Recent + summary + recall  | The interaction of all three failure modes | Significant                  |

Now match tactic to workload. Match wrong and you eat one of the failure modes above; match right and per-call cost stays bounded as conversation length grows.

| Workload shape                                          | Use                          | Why                                                                          |
| ------------------------------------------------------- | ---------------------------- | ---------------------------------------------------------------------------- |
| One-shot, stateless (classify, translate, extract)      | Hard truncation (or nothing) | No history to preserve.                                                      |
| Short coherent task (5–10 turns, single intent)         | Sliding window + anchor      | Recency is enough; middle has nothing the recent turns don't cover.          |
| Long narrative (30+ turns, single session)              | Rolling summarization        | Linear cost in turns. Accept the summarizer's blind spots and eval for them. |
| Long-tail factual recall within a session               | Semantic recall              | "User mentioned X on turn 4" is exactly the case verbatim history fails at.  |
| Cross-session personal memory (remember me next week)   | Hierarchical memory          | Nothing else gives both persistence and bounded per-call cost.               |

> The staff-level question is no longer *"which strategy is best?"* It is *"what is my workload's shape, and which forgetting mode can I tolerate?"*

Pick the simplest tactic whose forgetting mode is acceptable. The next beat closes the doc by collapsing all five beats into a single checklist, and points at where this foundation hands off to the rest of the AI arc.

## The Budget Is The Design

Five beats. One frame. The whole thing collapses to a checklist you can carry into a design review.

1. **Measure every slot.** Not *"the prompt is too long"* — break it into the six slots from beat 2 and put a token count on each. Most teams cannot recite their own numbers.
2. **Fix the architect-controlled slots first.** Minify the system prompt. Lazy-load the tool surface through a cheap router. Reserve output budget per-route from real production p99s. The savings are permanent and the answer-quality regression is zero.
3. **Match a session-slot eviction tactic to your workload shape, not to your taste.** Stateless one-shot? Truncate. Coherent task? Sliding window. Long narrative? Summarize, and eval for the summarizer's blind spots. Long-tail recall? Side store. Cross-session memory? Hierarchical, and accept the operational tax.
4. **Treat cost and capacity as one number.** Every token in the prompt is a token unavailable to the reply, and the meter runs on both. There is no *"I'll fix the cost later, after I optimize for quality"* — the levers are the same lever, pulled in opposite directions.
5. **Re-measure after every prompt change.** A 200-token addition to the system prompt at one million calls per day is six billion input tokens per month. Prompts drift. The audit is not a one-time event.

That is the staff-level discipline. It does not require any AI-specific knowledge beyond what this list contains. It does require treating the context window with the same care you treat memory budgets in classical systems — which most teams do not, because the analog is invisible until the invoice arrives.

The rest of the AI foundations arc builds on this one:

| Next foundation                          | What it adds on top of this doc                                                                  |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------ |
| `AI-F2` — Embeddings & vector retrieval  | The side store the semantic-recall and hierarchical-memory tactics depend on.                    |
| Companion: hierarchical memory, implemented | The concrete data structures, packer, and eviction policies for tactic 5.                      |
| Companion: vector search internals          | The mechanism layer under AI-F2 — metrics, indexes, threshold/rerank.                          |
| `AI-F3` — Tool surface                   | A deep dive on slot 2 — the slot that surprised us most. The router pattern formalized.          |
| `AI-F4` — The agentic loop               | Where this whole pool gets re-paid *per iteration.* The math here multiplies, fast.              |
| `AI-F5` — Evals                          | The only way to know if your summarizer or your recall quietly dropped a fact that mattered.     |
| `AI-F7` — Prompt & response caching      | The discount on the static slots you decided to keep. Where prefix-exact and TTL gotchas live.   |
| `AI-F9` — Cost & latency budgets         | Capacity planning over this resource — model routing, batching, per-tenant budgets.              |

Every doc in that table will open by referencing this one. They will assume the reader knows what a slot is, what the two meters cost, and why *"the framework will handle it"* is not an answer.

The immediate next read is `AI-F2`. It picks up the side store the eviction tactics in beat 5 quietly depended on, and gives it the same first-principles treatment we just gave the buffer.

> You came into this doc assuming the LLM was the system. Leave it knowing the *buffer* is the system, and you are the OS.
