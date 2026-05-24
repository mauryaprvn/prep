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
