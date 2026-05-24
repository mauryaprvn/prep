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
