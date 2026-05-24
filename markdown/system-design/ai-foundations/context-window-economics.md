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
