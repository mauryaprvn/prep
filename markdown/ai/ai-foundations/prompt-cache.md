# Prompt Cache

> Foundation `AI-F7`. Depends on `AI-F1` (the six-slot buffer the cache covers), `AI-F3` (the tool surface is the part of the prefix you most want cached), and `AI-F4` (every iteration re-ships the same prefix — caching is what keeps loops affordable). Picks up Row 7 of the translation map: the L1/L2 analog that turns out to be keyed on bytes, not on meaning.

## The Timestamp That Quadrupled The Bill

Tuesday morning. A team has been quietly pleased with itself for two months.

They enabled **prompt caching** on their support assistant in March. The dashboard told a clean story: a static 9,000-token tool surface, a 1,400-token system prompt, a RAG layer that mostly served the same dozen-or-so chunks per tenant. Internally they had been calling it *"70% of every call is the same bytes anyway"* — and the math matched. Cache hit rate on input tokens settled at around 62% within a week. The input bill dropped by roughly 55%. The CFO got a friendly email. Nobody got paged.

On a Thursday in late April a well-meaning engineer on the team shipped a one-line change to the system prompt. The complaint was real: an internal eval had caught the assistant occasionally giving stale-feeling answers — quoting *"as of last year"* when the user asked about a recent policy change. The fix was the sort of thing every engineer has shipped at some point in their career:

```
   - You are a support assistant for ExampleCo. Be concise, accurate, and ...
   + You are a support assistant for ExampleCo. The current time is
   +   2026-04-23T14:07:32.481Z. Be concise, accurate, and ...
```

One line. Forty-three extra tokens. Eight lines down from the top of the system prompt. The eval went green. The PR shipped on a Thursday afternoon.

Friday morning the on-call engineer opened the cost dashboard for an unrelated reason and saw the LLM input line item up **4.1×** versus the prior Friday. No traffic spike. No model change. No new tenants. The cache hit rate, plotted on the same dashboard, had fallen from 62% to **0.4%** overnight — and the 0.4% was rounding noise from a few requests that happened to hit within the same millisecond.

The postmortem took fifteen minutes once someone bisected the system prompt. The fix took two — move the timestamp into a *user-turn-adjacent* slot at the bottom of the prompt, behind the static parts. Cache hit rate climbed back to 61% by lunchtime. The bill normalized by Monday. The dollar damage over the bad weekend was roughly **$18,000** of input cost that should have been about $4,400, and the *only* thing that changed was where forty-three bytes lived in the prompt.

> The cache did not break. The cache worked exactly as advertised. The team's mental model of *what* the cache was keyed on — that broke.

This is the gap the rest of the doc closes. The classical reflex says *"a cache keys on the inputs and returns the output."* That reflex is right about half the words and wrong about the most important one. Prompt caches at LLM providers do not key on the inputs. They key on the **token-exact prefix** of the inputs. Two prompts that mean the same thing share zero cache if their first divergence happens at byte 47. Two prompts that are *byte-identical* through byte 5,999 share 5,999 tokens of discount even if the 6,000th token is gibberish.

The new design discipline falls out: *structure your prompt so the stable parts come first and the variable parts come last.* The longer the byte-exact common prefix across calls, the longer the cached run. Everything else in this doc is the operational machinery around that one rule.

## Hash-Keyed vs Prefix-Keyed

Every cache you have ever shipped — Redis, memcached, your CDN, the CPU's L1 — has the same shape. There is a key. There is a value. The lookup is: *compute hash of key, probe table, return value if hit.* Equality on the key is binary: the key matches, or it does not.

```
   classical cache (hash-keyed)
   ────────────────────────────

       request ──► hash(request) ──► probe ──► hit / miss
                                                  │
                                                  └──► return stored value

       Key equality is BINARY. The whole key matches, or no part does.
       You choose the key (often after normalizing case, sorting params,
       stripping whitespace). Two requests with the same normalized key
       are interchangeable; everything else is a miss.
```

A prompt cache does not work like this. It does not hash the request and probe a table. It walks the input *forward, token by token*, and matches as far as the bytes match. The first token that diverges from a previously-seen prefix ends the cache hit *there* — and everything from that token onward is recomputed.

```
   prompt cache (prefix-keyed)
   ───────────────────────────

       request: [ tok0 tok1 tok2 tok3 tok4 tok5 tok6 tok7 ... tokN ]
                  │    │    │    │    │    │    │    │
                  ▼    ▼    ▼    ▼    ▼    ▼    ▼    ▼
       walk the trie of previously-seen prefixes:

                  ✓    ✓    ✓    ✓    ✓    ✗
                                            │
                                            │  divergence at tok5
                                            ▼
                  ┌──────── cached ────────┐ ┌──── recomputed ────┐
                  tok0 .. tok4 (discount)    tok5 .. tokN (full price)

       Key equality is PARTIAL. Any prefix length is a valid cache hit.
       The cache stores not a key-value pair but a TREE of token paths.
```

The data structure on the provider side is, conceptually, a **trie** of token sequences keyed off your organization. Every distinct prefix the provider has computed recently is a path through the tree. A new request walks the tree down as far as it can, returns the cached intermediate state (in transformer terms, the cached attention key-value tensors), and computes the rest from there.

Stack the two side by side along the dimensions that bite:

| Dimension              | Classical cache                | Prompt cache                                                              |
| ---------------------- | ------------------------------ | ------------------------------------------------------------------------- |
| Key shape              | Hash of (normalized) inputs    | Token-exact prefix of input                                               |
| Key equality           | Binary — match or miss         | Partial — match up to first divergence                                    |
| You choose the key     | Yes — normalize, hash, decide  | No — the bytes you send *are* the key                                     |
| Storage shape          | Key → value table              | Trie of token paths → cached intermediate state                           |
| What you cache         | The *output*                   | The *prefix's intermediate computation* (not the output)                  |
| What a "hit" saves     | Recomputing the value          | Recomputing the prefix's attention state                                  |
| Semantic equivalence   | You can normalize for it       | Impossible — two byte-different prompts share zero cache                  |
| TTL                    | Whatever you set               | Short, provider-controlled — typically 5–10 minutes                       |
| Invalidation           | You write it                   | Silent — your bytes either match or they do not                           |
| Hit/miss visibility    | You count it                   | Only in provider usage fields after the fact                              |

Two consequences fall out of the right column that the left column does not prepare you for.

First, **the cache is not a key-value store of outputs.** It is a precomputation cache of the *prefix's transformer state.* The model still runs. The model still generates a (probabilistic) output. What the cache saves is the work of *re-reading* the prefix — the part of inference that scales with input length. The output is not cached; only the input-side computation is. This is why prompt caching does not turn an LLM into a deterministic function — same prompt, cache hit on the prefix, *different output still possible.* The cache is an input-side optimization, not an output-side memoization.

Second, **you do not get to pick the key.** In every classical cache, the engineer's lever is the cache key — what gets hashed, what gets normalized, what gets dropped. In a prompt cache the key is the literal token stream you send. Your only lever is the *shape of what you send.* Stable bytes first; variable bytes last. The rest of this doc is about pulling that lever well.

> Classical caches let you choose the key. Prompt caches make the key the literal bytes of the prompt. The new design move is structuring the bytes, not designing the key.

## Anatomy Of A Cache Hit

Walk one request end to end, the way the provider walks it. Pick the support-chatbot from `AI-F1`: a 4,000-token system prompt, 9,000 tokens of tool specs, 6,000 tokens of RAG context, 12,000 tokens of conversation history, a 120-token user turn. 31,120 input tokens. Say the model writes a 600-token reply.

```
   Iteration on the wire — what the provider does on receipt:

   ┌────────────────────────────────────────────────────────────────────┐
   │ 1. Tokenize the entire input message.                              │
   │ 2. Look up the longest cached prefix in this org's trie that       │
   │    byte-matches this token stream from position 0.                 │
   │ 3. Load the cached attention state for that prefix length.         │
   │ 4. Compute the remaining (uncached) suffix on top of it.           │
   │ 5. Generate output tokens normally from the combined state.        │
   │ 6. Bill input tokens at two rates:                                 │
   │      cached_read_input_tokens  × ~10% of base input rate           │
   │      uncached_input_tokens     × 100% of base input rate           │
   │    Bill output tokens at the normal output rate (no discount).    │
   └────────────────────────────────────────────────────────────────────┘
```

Visualize the split for our example, assuming the first 19,000 tokens (system + tools + RAG) are byte-stable across calls and the trailing 12,120 (history + user turn) change every call:

```
   ┌────────────┬─────────┬─────────┬───────────────────┬────────┐
   │  system    │  tools  │   RAG   │   history         │ user   │
   │   4,000    │  9,000  │  6,000  │  12,000           │  120   │
   └────────────┴─────────┴─────────┴───────────────────┴────────┘
   ◀────────── cached prefix ───────▶◀──── uncached suffix ─────▶
       19,000 tokens at ~10% rate         12,120 tokens at 100% rate
```

Pricing math on a workhorse mid-tier model ($3.00 per million input tokens, $15.00 per million output, cached-read at $0.30 per million — the typical 10% ratio):

```
   uncached baseline (no caching):
     input:   31,120 × $3.00  / 1,000,000  =  $0.0934
     output:     600 × $15.00 / 1,000,000  =  $0.0090
     ──────────────────────────────────────────────
     per call                                =  $0.1024

   with a 19,000-token cached prefix:
     cached read: 19,000 × $0.30 / 1,000,000 =  $0.0057
     uncached:    12,120 × $3.00 / 1,000,000 =  $0.0364
     output:         600 × $15.00 / 1,000,000 = $0.0090
     ──────────────────────────────────────────────
     per call                                =  $0.0511

   savings per call: $0.0513   (~50%)
```

At one million calls per day that is roughly **$51,300 per day** in saved input cost, every day, with no answer-quality regression and no risk to the user experience. The Opus-class tier scales the absolute savings up by ~5×. The discount is real; the only question is how much of your prefix you can keep byte-stable.

There is a wrinkle worth naming. Most providers charge a small *write* premium the first time a prefix is cached — Anthropic, for example, prices cache-creation input tokens at ~125% of the base input rate. The arithmetic still works out positive for any prefix that sees more than a couple of reads before its TTL expires, but it is *not* free to plant the cache. A prefix that is touched once and never again costs *more* than not caching at all. The break-even is somewhere around two-to-three reads per write under typical pricing.

```
   one call to a prefix that won't be reused:
     cache-write rate ~125%   →   you lose ~25% vs uncached on this call
                                  AND the prefix expires unread

   two calls to the same prefix within TTL:
     call 1 writes  (125%)        →   small loss
     call 2 reads   ( 10%)        →   ~90% savings on that prefix
     net across two calls         →   ~32% savings on prefix tokens

   ten calls to the same prefix within TTL:
     1 write + 9 reads            →   ~78% savings on prefix tokens
```

The implication: **caching pays off on hot prefixes, loses on cold ones.** The architectural slots from `AI-F1` — system prompt, tool surface, slot 6 reservation — are the natural targets, because they are byte-stable by construction across every call your service makes. RAG chunks are sometimes targets, sometimes not, depending on whether the same chunks recur. History and the user turn are almost never targets.

Now the same picture rendered as a *bill,* with each slot annotated by whether it is paying full freight or discounted:

| Slot                       | Tokens | Rate           | Per-call cost | Cacheable? |
| -------------------------- | -----: | -------------- | ------------: | ---------- |
| 1. System prompt           |  4,000 | cached-read    |        $0.0012 | Yes — same every call |
| 2. Tool surface            |  9,000 | cached-read    |        $0.0027 | Yes — same every call |
| 3. RAG chunks              |  6,000 | cached-read    |        $0.0018 | Sometimes — only if chunks repeat |
| 4. Conversation history    | 12,000 | uncached       |        $0.0360 | No — varies turn to turn |
| 5. User turn               |    120 | uncached       |        $0.0004 | No — by definition |
| 6. Output                  |    600 | full output    |        $0.0090 | No (output is never cached) |
| **Total per call**         | 31,720 |                |  **$0.0511**   |            |

That table is the bill on a *good* day. The next beat walks what kills it.

## What Kills Cache Hits

Every entry below is a real production failure mode. Each one is the same shape: a small change at a small offset in the prompt invalidates everything from that offset forward. Memorize the shape; the specific examples are a sampler.

### Timestamps anywhere in the prefix

The opening war story. Any timestamp — `2026-04-23T14:07:32Z`, `Current time: 14:07`, `Date: 2026-04-23` — placed inside the cached prefix invalidates the cache on every call, because every call has a different timestamp.

```
   bad:    [ ... You are a support assistant. The current time is
              2026-04-23T14:07:32.481Z. Be concise ... ]
                                       ▲
                                       │ unique on every call.
                                       │ cache hit ends here.

   good:   [ ... You are a support assistant. Be concise ... ]
           [ ...static slots... ]
           [ history ]
           [ user: "<current time = 2026-04-23T14:07:32Z> hello" ]
                                       ▲
                                       │ timestamp moved into the suffix.
                                       │ cache hit covers everything above.
```

If the model *needs* the current time — and it usually doesn't, the way a developer thinks it does — put the timestamp at the tail of the prompt, inside the user-turn-adjacent block. The cost difference between *"in the system prompt"* and *"adjacent to the user turn"* is the entire static prefix.

### Request IDs, trace IDs, session IDs in the prefix

A team adds *"Request ID: req_8f3a..."* to the system prompt because their observability team asked for prompt-level trace propagation. The intention is good; the placement is wrong. Every request now has a unique prefix. Cache hit rate goes to zero on the affected route, silently. The fix is the same: trace IDs go in the suffix or, better, on the HTTP envelope where the provider's own telemetry already has them.

### Randomized few-shot example shuffling

Some teams shuffle few-shot examples in the system prompt — the well-intentioned theory being that fixed order biases the model. The byte-level theory is grim: every shuffle is a new prefix. *Pick an order. Lock it. If you want to evaluate a different order, do it offline, ship the winner, leave it alone.*

### Adding "personalization" early in the prompt

A natural and devastating reflex: put the user's name, plan tier, or recent context *near the top* of the system prompt, because *"the model should know who it's talking to."* That is now a per-user prefix. The cache shards by user — your *static surface is now a per-user object* — and at a typical B2C scale that means zero cache reuse on the static surface across users.

```
   bad:  [ You are a support assistant for ExampleCo.
           The user is Maria Hernandez (Pro tier, since 2024-03-12).
           ... tool surface ... ]
                                   ▲
                                   │ user-specific from byte ~80.
                                   │ cache hit window: ~80 tokens.

   good: [ You are a support assistant for ExampleCo. ... tool surface ... ]
         [ ... static slots that are SAME for every user ... ]
         [ user_context: "name=Maria Hernandez, tier=Pro, since=2024-03-12" ]
         [ user turn ]
                                   ▲
                                   │ user-specific only in the suffix.
                                   │ cache hit window: thousands of tokens.
```

### Tool order shuffling

Tool surfaces are serialized into the prompt in the order the SDK ships them. If your tool registration code uses a `map` (Go), an unsorted `dict` (older Python), or any other non-deterministic ordering, your *tool surface bytes change between deployments,* invalidating the cache for that entire slot. Sort the tool surface by name at registration time. This is the kind of bug that does not show up in any eval and only manifests as a cache hit rate that mysteriously drops on every deploy.

### Newline and whitespace drift

Two prompts that look identical to a human can tokenize to different prefixes if one has a trailing space, an extra newline, or a different newline convention (`\n` vs `\r\n`). The first time you see this, it is hard to believe. The diagnostic is to print the literal bytes of the prompt you ship and `diff` against the last known good version. Lock prompt templates the way you lock SQL migrations.

### Model version pinning leaks

A subtle one. Some providers cache *per model version.* Switching from `claude-foo-2026-04-01` to `claude-foo-2026-05-01` invalidates all cached prefixes for the old version. If you migrate models without scheduling cache warmup on the new version, the first hours after the switch run at full input rates. This is not really a *prompt* problem — it is a *deployment* problem — but it shows up in the cache hit dashboard the same way.

### The "we'll just add one line" reflex

Half the failures in this list are not failures of design — they are failures of *discipline.* Someone adds one line to the system prompt to fix one bug. The line happens to contain a timestamp, or a request ID, or moves an existing variable region two bytes to the left. The cache hit rate falls. The bill rises. The author is three desks away and the trace from "we shipped this PR" to "the bill went up" is not always obvious. The defense is in the next two beats.

A compact reference for the wall:

| What kills the cache       | Where the bytes land           | Fix                                       |
| -------------------------- | ------------------------------ | ----------------------------------------- |
| Timestamps in system prompt| Early in the prefix            | Move to suffix or remove                  |
| Request/trace/session IDs  | Anywhere in the prefix         | Move to suffix or HTTP envelope           |
| Few-shot example shuffling | Inside system prompt           | Fix the order; leave it                   |
| User name/tier at top      | After ~80 tokens of the prefix | Move to user-turn-adjacent block          |
| Tool order non-deterministic | Inside the tool surface      | Sort tools by name at registration        |
| Whitespace/newline drift   | Anywhere                       | Lock the template; diff bytes on deploy   |
| Model version migration    | Implicit                       | Schedule cache warmup post-switch         |

Every entry is *byte-exact divergence*, somewhere in the prefix. The cache is a prefix tree; your prompt is the path; any divergence ends the walk.

## The Design Move — Stable Prefix, Variable Suffix

The architectural answer is a single sentence: **put the byte-stable parts at the front, in fixed order, and put everything that varies between calls at the back, adjacent to the user turn.** Every operational fix in the previous beat is a corollary.

The six slots from `AI-F1` were ordered for *exposition* — the order in which they enter a designer's mental model. Reorder them for *cacheability:*

```
   The AI-F1 ordering (canonical, in the buffer)
   ┌──────┬──────┬───────────┬─────────────┬───────┬─────────────┐
   │ sys  │ tool │ retrieval │ conversation│ user  │  reserved   │
   │prompt│specs │   (RAG)   │   history   │ turn  │   output    │
   └──────┴──────┴───────────┴─────────────┴───────┴─────────────┘

   The AI-F7 ordering (sorted by byte-stability across calls)

       MOST STABLE ──────────────────────────────────► MOST VARIABLE
   ┌──────┬──────┬───────────────┬───────────────┬───────────────┐
   │ sys  │ tool │  static       │ session-      │ this turn's   │
   │prompt│specs │  context      │ specific      │ user message  │
   │      │      │  (per-tenant  │ context       │ + per-call    │
   │      │      │  facts that   │ (user name,   │ variables     │
   │      │      │  outlive any  │ tier, recent  │ (timestamps,  │
   │      │      │  one session) │ history)      │ trace IDs)    │
   └──────┴──────┴───────────────┴───────────────┴───────────────┘
   ◀────── cached across all calls ──────▶◀──── cached only within session ────▶◀── never cached ──▶
```

Two design rules drop out, in order of leverage.

### Rule 1 — Stratify the prefix by stability domain

Pick the *coarsest* stable domain you can put first, then the next coarsest, then the next. *Globally stable* (system prompt, tool surface — same for every call, every user, every tenant) goes at the very front. *Per-tenant stable* (a multi-tenant SaaS where each tenant has a custom persona or policy) goes next. *Per-session stable* (the user's name, plan tier, the conversation summary that's persisted for this chat) goes after that. *Per-call variable* (timestamp, request ID, the user's actual message) goes last.

```
   globally stable ──► per-tenant stable ──► per-session stable ──► per-call variable
        (largest                                                          (smallest
         cache reuse —                                                     cache reuse —
         every call                                                        zero, by
         from every                                                        construction)
         user)
```

The longer the run of globally-stable bytes at the front, the bigger the cache reuse across your *whole* user base. The longer the per-session-stable run, the bigger the reuse within one user's session. Every byte you move from "per-call variable" up into "per-session stable" — by, for example, computing a session summary once and freezing it for the duration of the session, instead of regenerating it on every turn — is a byte that earns its rent.

### Rule 2 — The variable tail is what you intend it to be, nothing more

Inside the variable tail, be ruthless about what is actually variable. A timestamp is variable. A trace ID is variable. The user's message is variable. Three things, not thirty. Resist the urge to "freshen up" the prefix on every call with anything that could just as easily live in the suffix. The check is mechanical: take any byte in your prefix and ask *"will this byte be the same on the next call?"* If yes, it belongs further forward. If no, it belongs in the tail.

The model, by and large, does not care about this reordering. It reads the whole prompt; it weights recent tokens more heavily than early ones (recency bias is real and is, in fact, why you put the user's most urgent context near the end anyway); it produces an output. What changes is the *bill,* not the *behavior.*

One subtlety. Most provider APIs let you mark *explicit cache breakpoints* in your prompt — points in the input you are *telling* the provider to consider as cache anchors. On Anthropic, this is `cache_control: { "type": "ephemeral" }` attached to a message or system block. Use these to express the stratification you just designed:

```
   message 0  (system prompt)         cache_control: ephemeral
   message 1  (tool surface)          cache_control: ephemeral
   message 2  (static tenant context) cache_control: ephemeral
   message 3  (session summary)       cache_control: ephemeral
   message 4  (user turn — variable)  (no breakpoint — varies every call)
```

Each marked breakpoint is a candidate cache anchor. The provider caches up to *each* anchor independently, so even if the session-summary block changes mid-day, the static tenant context above it still hits cache. Without the explicit breakpoints, the provider's heuristics may or may not pick the boundaries you would have picked.

> The model does not care about the order of the prefix. The cache cares enormously. The new design discipline is to write prompts in the order the *cache* wants, not the order the *designer's mental model* suggested.

## TTL, Scope, And The Multi-Tenant Trap

Three properties of the cache that classical engineers regularly assume wrong on first encounter.

### TTL is short, provider-controlled, and not negotiable

Today's prompt cache TTLs are measured in **minutes**, not hours. Anthropic's default is roughly five minutes from last use; their extended option gets you to about an hour at a per-write premium. OpenAI's prompt caching has a similar order-of-magnitude TTL. There is no `expires_at` field you can set to a week. There is no LRU you can resize.

The implication: **prompt caching is for hot prefixes touched within minutes of each other, not for cold prefixes touched once a day.** A surface that handles 10K calls per minute keeps its cache warm trivially. A surface that handles 5 calls per hour effectively does not cache at all — every call writes the prefix, no read ever hits it before the TTL expires. The break-even from beat 3 (roughly 2–3 reads per write within TTL) is the gate.

A consequence worth naming: there is a class of low-traffic but expensive-per-call route (a nightly batch job over a 50K-token prompt template) where prompt caching does *nothing useful.* For those, the cost optimization lives elsewhere — model routing (`AI-F9`), batching, or just biting the input bill.

### Scope is per-organization (typically), not per-user

Providers scope the cache to *your* organization or API key, not to the end-user behind the request. From the provider's perspective, two requests from the same API key with the same prefix can share a cache hit even if they were on behalf of two different end-users. From your perspective, this is exactly the property you want — your static surface caches across your entire user base, not per-user.

What it does *not* mean: it does not mean your tenants' data leaks across tenants. The cache stores the *prefix's intermediate computation*, not the *outputs* of prior calls. A cache hit on the static surface does not leak any tenant's content to another tenant, because nothing tenant-specific was in the cached prefix to begin with. The output is freshly generated against whatever tenant-specific suffix the current call carries.

But there is a multi-tenant trap that bites teams who skip the previous beat.

### The multi-tenant trap

Suppose you build a B2B platform: each tenant has a custom system prompt, custom tool subset, custom RAG corpus. The natural first design — the one most teams ship in week one — is to drop the tenant ID *into the system prompt:*

```
   bad:  [ You are an assistant for tenant=acme_corp. ... ]
           [ ... acme-specific tool surface ... ]
           [ ... acme-specific RAG ... ]
           [ user turn ]
                            ▲
                            │ "tenant=acme_corp" lives at byte ~40.
                            │ this prefix is unique to acme_corp.
                            │ cache reuse exists *within* acme but
                            │ not *across* tenants.
```

This is sometimes fine — if every tenant has truly different static content, there is nothing to share across tenants and the cache is doing all the work it can. *Within* acme_corp the cache reuses the full static surface across all of acme's users; *across* tenants there is no reuse, because the prefixes diverge at byte 40.

But many real B2B systems have a large *globally common* prefix (the same agent persona, the same base tool surface, the same root system instructions) plus a *small per-tenant overlay.* The above ordering forfeits the cross-tenant reuse on the common part. The fix is the same stratification from the previous beat:

```
   good: [ globally common system prompt ]                ◀── cached across ALL tenants
         [ globally common base tool surface ]            ◀── cached across ALL tenants
         [ tenant=acme_corp overlay: extra tools, ... ]   ◀── cached within acme only
         [ acme-specific RAG chunks ]                     ◀── cached within acme only
         [ user turn ]
```

At medium-tenant-count scale this can be the difference between a 30% hit rate and a 70% hit rate on the static surface. The byte ordering is the entire fix.

A quick mental model:

| Workload shape                                          | Cache hit rate dominated by         | Architectural move                           |
| ------------------------------------------------------- | ----------------------------------- | -------------------------------------------- |
| Single-tenant B2C, high call volume                     | The single static surface           | Lock the prefix; nothing else matters as much |
| Multi-tenant B2B, large per-tenant variance             | Per-tenant prefix within each tenant | Stratify per-tenant content behind globals   |
| Multi-tenant B2B, mostly-shared base + thin overlay     | Cross-tenant shared base            | Aggressively front-load the global section   |
| Low traffic per route, high per-call cost               | (not the cache)                     | Cost optimization belongs elsewhere          |

> The cache is a property of bytes the *provider* sees, scoped to *your* organization, evicted on a clock *they* set. Your only lever is the order and stability of the bytes. Order them like you mean it.

## You Cannot Tune What You Cannot Measure

Every classical cache exposes hit rate as a first-class metric. You have shipped Grafana dashboards with `cache_hits / (cache_hits + cache_misses)` on them more times than you can count. Prompt caches do not surface this as a dashboard — they surface it as **fields in the usage section of every API response.**

On Anthropic's API, every response includes:

```
   usage: {
     input_tokens:                  120,       ← uncached input tokens
     cache_creation_input_tokens: 18,500,      ← writes to the cache this call
     cache_read_input_tokens:     12,400,      ← reads from the cache this call
     output_tokens:                 600
   }
```

OpenAI's API exposes the equivalent in its own shape — typically `cached_tokens` under `prompt_tokens_details`. The exact field names drift; the underlying signal is the same across providers: how many input tokens were billed at the discounted cached-read rate versus the full uncached rate versus the (rare, transient) cache-write rate.

The observability discipline is mechanical:

```
   ┌──────────────────────────────────────────────────────────────────┐
   │  The dashboard every LLM service should have                     │
   ├──────────────────────────────────────────────────────────────────┤
   │                                                                  │
   │  panel 1   Cache hit rate per route (per-day, per-week)          │
   │            = cache_read / (cache_read + uncached_input)          │
   │            Alert when a route drops > 15 points day-over-day.    │
   │                                                                  │
   │  panel 2   Cost saved vs cost-if-uncached                        │
   │            = (cache_read × 0.9 × input_rate) summed              │
   │            Tells finance the cache is earning its keep.          │
   │                                                                  │
   │  panel 3   Cache hit rate by deploy SHA                          │
   │            Overlay deploy markers on the time series.            │
   │            Drops align with deploys → bisect the prompt diff.    │
   │                                                                  │
   │  panel 4   Top-5 routes by uncached-input-token volume           │
   │            Where the bill actually comes from.                   │
   │                                                                  │
   │  panel 5   Cache-write rate                                      │
   │            Persistent high write rate with low read rate → your  │
   │            TTL is being missed; your prefix is being thrown      │
   │            away unread.                                          │
   └──────────────────────────────────────────────────────────────────┘
```

Panel 3 is the workhorse for incident response. When the hit rate falls overnight, the question is always the same: *which PR shipped between the two data points?* Bisect the system-prompt diff. The cause is almost always one of the entries from the kill-list in beat 4.

A worked example. Imagine a route whose static prefix is 19,000 tokens. The dashboard shows hit rate has fallen from 72% to 38% in 24 hours. The cost-saved panel shows the daily savings collapsed from $14,200 to $3,800. The deploy-marker panel shows two deploys in that window. `git diff` between the two SHAs on the system-prompt file shows seventeen lines added — fifteen of them stable, two of them with `time.Now()` in them. The fix is a one-line move; the savings recover overnight. The whole loop — alert → diagnose → fix → confirm — takes thirty minutes if the panels exist.

Without the panels, the same loop takes a finance escalation, an all-hands postmortem, and a week.

> Hit rate is a measurement, not a setting. The provider does not turn dials for you. You turn dials by changing bytes; you confirm the dial worked by reading the usage fields. Every other discipline in this doc depends on the loop being closed.

The thread connects directly to `AI-F8` — observability for LLM apps. The cache panels above are one corner of a larger observability surface; `AI-F8` is where it all comes together.

## The Discipline Is Structural

Six beats. One frame: **the cache is a prefix tree the provider walks; your prompt is the path; structure the path so the long bytes are the same on every call.** Collapse to a checklist:

1. **Front-load by stability domain.** Globally stable (system prompt, tool surface) first. Per-tenant stable next. Per-session stable next. Per-call variable last. The ordering is not aesthetic; it is a cost decision priced in dollars.
2. **No timestamps, request IDs, or session IDs in the prefix.** If the model genuinely needs the value, put it in the user-turn-adjacent suffix. Most of the time the model does not need the value the developer thought it needed.
3. **Sort the tool surface deterministically.** Tools serialized from a `map` or unsorted `dict` reorder across deploys and silently invalidate the cache. Sort by name at registration time and pin the order.
4. **Lock the prompt template like a SQL migration.** Whitespace drift, newline drift, "small wording tweaks" — every one is a byte change in the prefix. Review prompt diffs with the same rigor as schema diffs.
5. **Use explicit cache breakpoints if the provider exposes them.** Mark the boundaries between stability domains. Do not leave the cache anchors to provider heuristics on a prefix you understand better than they do.
6. **Measure hit rate per route, every day, with deploy overlays.** A drop of 15+ points day-over-day is an incident, not a curiosity. Diagnose by diffing the prompt between the two deploys.
7. **Know which routes the cache cannot help.** Low-traffic + high-per-call + short TTL = cache spends most of its life cold. Spend optimization effort on model routing or batching for those; do not chase cache hits there.

That is the staff-level discipline. None of it requires deep ML knowledge. All of it requires treating the prompt as a *byte stream the cache walks*, not as a *semantic blob the model interprets.* The model interprets meaning; the cache reads bytes. They are different layers of the same call.

The rest of the AI foundations arc connects in:

| Adjacent foundation | What this doc adds on top |
| --- | --- |
| `AI-F1` — Context window economics | The six slots from F1 are *exactly* the units the cache operates over. F7 is the discount that makes the architect-controlled slots cheap to keep, and it is what makes the static-vs-session split from F1 a cost decision instead of an aesthetic one. |
| `AI-F3` — Tool surface | The tool surface IS the cached prefix on most production calls. The router pattern in F3 was sold on selection accuracy and per-call cost; cache reuse is the third leg of that argument — a router that picks 6 of 30 tools also produces a more stable, more cacheable per-route surface. |
| `AI-F4` — The agentic loop | Loops compound cache savings. Every iteration in F4 re-ships the same static surface; cached prefixes turn the quadratic cost growth's *constant* down by an order of magnitude. The break-even from beat 3 is trivially met by any loop with more than two iterations. |
| `AI-F8` — Observability for LLM apps | The usage-field tracking and per-route hit-rate dashboards from beat 7 are the first panels on the F8 dashboard. Drift in cache hit rate is one of the cheapest early warning signs of prompt drift, deploy regressions, or model migrations. |
| `AI-F9` — Cost & latency budgets | Capacity planning assumes a hit rate. A 60% hit rate vs a 0% hit rate is the difference between two budget regimes. F9 is where the per-tenant and per-route budgets get set against the rate this doc tells you to measure. |

Every doc in that table assumes the reader knows what a prefix-keyed cache is, why timestamps in the system prompt are an emergency, and why hit rate lives in the usage fields. They will not re-derive any of it.

The immediate next read for a reader walking the foundations in order is `AI-F8` — **observability for LLM apps.** This doc gave you one signal — cache hit rate — and told you to dashboard it. The next doc is where the rest of the LLM observability stack lives: traces, prompts, drift, replay. The cache panels are one corner; the surface is much bigger.

> You came into this doc thinking the cache was keyed on what your prompt *meant.* Leave it knowing the cache is keyed on what your prompt *is,* byte for byte, and that the new design move is structuring the bytes so the meaning still works.
