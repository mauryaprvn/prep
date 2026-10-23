# Hierarchical Memory, Implemented

> Companion deep-dive to `context-window-economics.md`. That doc explained *why* you need hierarchical memory and listed five eviction tactics — but stopped at the architecture diagram. This doc walks through the actual implementation: data structures, the lifecycle of a single turn, the packer that composes each call's buffer, the eviction policies that keep storage bounded, and the failure modes the implementation must guard against. Written for a software engineer who has built classical caches and queues but never wired up an LLM "memory" before.

## Journey Map

Five short sections. Each one builds on the previous.

| Part | What you can build after reading | Cumulative state |
| --- | --- | --- |
| **1. The three drawers** | A correctly-shaped storage for STM, MTM, LTM | You know *where* things live |
| **2. Lifecycle of a turn** | An ingestion path that puts a new turn in the right drawer | You know *when* things move |
| **3. The packer** | The function that builds the prompt for call N+1 | You know *how* a call gets composed |
| **4. Eviction in LTM** | TTL, importance, semantic dedup — bounded growth forever | You know *what to throw away* |
| **5. Failure modes** | Mitigations for summarizer drops, recall misses, tenant leaks | You know *what breaks and how to defend* |

A worked end-to-end walkthrough closes the doc, so you can see the whole machine running on one 30-turn conversation.

---

## Part 1 — The Three Drawers

Hierarchical memory is three storage tiers, each with a different shape, lifetime, and access pattern. The parent doc gave them names — Short-Term (STM), Mid-Term (MTM), Long-Term (LTM). Here is what each one actually *is* in storage.

![STM verbatim ring, MTM summary blob, LTM vector store](assets/hierarchical-memory-implementation/01-three-drawers.svg)

Walk them in order.

**STM is a ring buffer of verbatim turns.** Storage: a Redis list keyed by `session_id`, or an in-process slice if your service is sticky-routed. Contents: the last N turns of the conversation, byte-for-byte as the user and model said them, with metadata (role, timestamp, token count, any tool calls). Access pattern: O(1) append on each new turn, full scan on every model call. **Lifetime: until tokens exceed `STM_CAP`**, at which point the oldest turns roll out.

Concretely, the schema is something like:

```python
# STM, per session
session_id = "sess_42"
stm = [
  {"role": "user",      "text": "I want to cancel my Pro",
   "tokens": 38, "ts": 1716620100, "tool_calls": []},
  {"role": "assistant", "text": "Sure, what's your account email?",
   "tokens": 24, "ts": 1716620101, "tool_calls": []},
  # … N most recent turns …
]
```

You will reach for Redis for this 90% of the time. It gives you the right primitives (lists, hashes, atomic operations) and the right latency (sub-millisecond) for something you touch on every call.

**MTM is a single string per session.** Storage: a Postgres row, a KV blob, a column in your session table — any place that holds one mutable string per `session_id`. Contents: a natural-language summary of the turns that have aged out of STM. Access pattern: read on every model call, *rewritten* when STM overflows triggers a summarize cycle. **Lifetime: as long as the session is alive** (or as long as you decide a "session" lasts — minutes, hours, days, depending on the product).

```python
mtm[session_id] = (
  "User is a Type-1 diabetic in California on the Pro plan. "
  "Asked about a refund on May 12; offered prorated credit but declined. "
  "Has now moved to questions about insulin pumps."
)
```

One row, one string. The complexity is not in the storage; it's in *what gets written* (Part 5's failure modes).

**LTM is a vector store with metadata.** Storage: Qdrant, pgvector, Weaviate, Milvus — whichever index you picked from `vector-search-internals.md`. Contents: rows representing *atomic facts* extracted from past turns, each with an embedding, the original text, an importance score, a last-used timestamp, the source turn ID, and (critically) the tenant or user ID. Access pattern: on every model call, embed the current user turn and pull the top-k most similar facts. **Lifetime: long. Across sessions. Possibly forever — bounded only by the eviction rules in Part 4.**

```python
ltm_row = {
  "fact_id":     "f_8b21",
  "tenant_id":   "user_alice",
  "session_id":  "sess_42",
  "source_turn": "sess_42:t4",
  "text":        "User is a Type-1 diabetic.",
  "embedding":   [0.012, -0.084, …, -0.027],   # 1,536 floats
  "importance":  0.94,
  "created_at":  1716620104,
  "last_used":   1716711200,
  "use_count":   3,
}
```

Two design rules collapse out of just these three definitions:

1. **STM is the only tier that holds verbatim recent context.** If you want to make sure the model sees a turn exactly as said, that turn must be in STM. Once it ages out, fidelity is lost forever.
2. **LTM is the only tier that survives across sessions.** Anything you want the assistant to "remember next week" must be promoted into LTM before the session ends. MTM disappears with the session.

The parent doc's hierarchical-memory diagram was correct but glossed over storage details. This is what *fills in* the boxes.

---

## Part 2 — Lifecycle Of A Turn

Now follow a single turn through the system, from the moment the user hits send to the moment its descendants are searchable across future sessions.

![Sequence: arrive → STM → pack → reply → overflow → summarize → LTM-promote → next call recalls](assets/hierarchical-memory-implementation/02-turn-lifecycle.svg)

Read top to bottom.

**1. Turn arrives.** A new user message comes in for `session_id = sess_42`. The orchestrator appends it to STM. No token math yet — append is cheap and unconditional.

**2. Pack and call.** The orchestrator runs the *packer* (Part 3) which assembles the next-call buffer from all three tiers. The model produces a reply. The reply is *also* appended to STM (every assistant turn counts as a turn).

**3. Overflow check (the eviction trigger).** After the reply is in STM, the orchestrator checks: is `total_tokens(STM) > STM_CAP`? If no, done — wait for the next turn. If yes, *promote.*

**4. Promote.** The oldest M turns are removed from STM (say, the oldest 4 turns). Those 4 turns go through two parallel pipelines:

- **Summarize → MTM.** The 4 evicted turns are passed (along with the existing MTM summary, if any) to a cheap model with a structured prompt: *"Update this summary to incorporate the new turns. Preserve identity facts, plan/account details, health/legal disclosures, and the user's stated intent. Be concise."* The new summary string replaces the old MTM blob.
- **Extract → LTM.** The same 4 turns are passed to a fact-extraction call: *"Extract atomic facts the user stated about themselves or their situation. Return JSON: `[{text, importance}]`. Importance: 0.0–1.0, higher for stable identity facts, lower for ephemeral preferences."* Each returned fact is embedded and upserted into LTM, with `tenant_id`, `session_id`, `source_turn`, and a fresh timestamp.

```python
# pseudocode — runs after a turn is added to STM
def maybe_promote(session_id):
    if stm_tokens(session_id) <= STM_CAP:
        return
    old_turns = pop_oldest(session_id, count=M)
    new_summary = summarizer_call(
        prior_summary=mtm[session_id],
        turns=old_turns,
        guard="preserve identity, health, plan, account, intent",
    )
    mtm[session_id] = new_summary

    facts = fact_extractor_call(turns=old_turns)
    for f in facts:
        if not duplicate_in_ltm(tenant_id, f.text):   # see Part 4
            ltm.upsert({
                "tenant_id": tenant_id,
                "session_id": session_id,
                "source_turn": f.source_turn,
                "text": f.text,
                "embedding": embed(f.text),
                "importance": f.importance,
                "created_at": now(), "last_used": now(), "use_count": 0,
            })
```

**5. Next call recalls.** When the *next* turn arrives, the packer queries LTM with `embed(current_user_turn)`, gets the top-k most-similar facts (filtered by `tenant_id`), and injects them back into the buffer. This is the moment a fact from turn 4 can resurface on turn 27 without ever being shipped verbatim again.

Zoom out and the picture across 30 turns of one session is a sliding STM window with an accumulating MTM and a growing LTM behind it:

![Sliding STM window and the eviction-loop pseudocode](assets/hierarchical-memory-implementation/04-promotion-timeline.svg)

A subtle point worth naming: **the promotion is asynchronous to the user-visible call.** Step 2 (model call) is on the user's latency-critical path. Step 4 (summarize + extract + embed) is *not* — fire it on a background worker and the user never waits for it. The next user turn might happen 5 seconds later or 5 minutes later; either way the promotion has typically completed by then. If it hasn't, the packer falls back to whatever LTM/MTM state exists and the system degrades gracefully.

---

## Part 3 — The Packer

The packer is the heart of the system. Given a new user turn, it produces *one* string (or message array, depending on your provider's API) that becomes the next model call's input buffer. Every other piece of the memory architecture exists to *feed* the packer.

![The packer composes from three drawers plus statics into one bounded buffer](assets/hierarchical-memory-implementation/03-packer.svg)

The signature is small. The logic is what matters.

```python
def pack(session_id, user_turn, tenant_id, route_name):
    # 1. Bookkeeping: figure out the budget.
    sys_tokens   = STATIC_SYS_TOKENS                   # cached, constant
    tool_tokens  = tool_specs_for(route_name).tokens   # see tool-surface doc
    out_reserve  = OUTPUT_RESERVE[route_name]          # per-route p99 × 1.2
    budget       = CTX_TOTAL - sys_tokens - tool_tokens - out_reserve

    # 2. Compose the variable-size slots, in priority order.
    user_part    = render(user_turn)
    budget      -= user_part.tokens                    # user turn is non-negotiable

    stm_part     = render_stm(session_id)              # all of STM (already capped at STM_CAP)
    budget      -= stm_part.tokens

    mtm_part     = render(mtm.get(session_id, ""))     # MTM blob, already capped at MTM_CAP
    budget      -= mtm_part.tokens

    # 3. LTM is the elastic slot — it fills whatever budget remains.
    ltm_query    = expand_query(user_turn, mtm_part)   # see Part 5 (recall blind spot)
    ltm_hits     = ltm.search(
                       tenant_id=tenant_id,
                       embedding=embed(ltm_query),
                       k=LTM_K,
                       threshold=LTM_THETA,            # the no-match floor
                   )
    ltm_part     = render_ltm(ltm_hits, max_tokens=budget)

    # 4. If something doesn't fit (rare if STM_CAP/MTM_CAP are sane), shed in this order:
    #    LTM hits (least painful) → MTM (re-summarize shorter) → oldest STM turn (most painful).
    return assemble(static_sys, tool_specs, ltm_part, mtm_part, stm_part, user_part)
```

Three things to read off this code:

**The order of composition is not the order of priority.** The packer subtracts in *priority order* (user turn first — it cannot be dropped), but the final string assembles in *narrative order* (system → tools → LTM → MTM → STM → user turn). This way, if you have to shed bytes, you shed from the lowest-priority slot — but the model still reads the conversation in a sensible left-to-right order.

**LTM is the elastic slot.** STM and MTM have hard caps (set by their eviction loops in Parts 2 and 4); they fit by construction. The user turn is non-negotiable. The system prompt and tools are static. *Everything else's leftover budget belongs to LTM recall.* If the budget is generous, you inject 8 facts; if tight, 2; if zero, none — and the model still gets a correct call.

**The output reservation is part of the input math.** Reserve too little and a long input silently truncates the reply mid-token (a class of bug your error pages won't catch). Reserve too much and you cap the prompt below what it could be. The right number is the per-route `p99(observed_output) × 1.2`, measured from real production traces — covered in the parent doc.

The packer is a pure function: same `(session_id, user_turn, tenant_id, route_name)` plus the same tier contents always produces the same prompt. That property is worth preserving — it makes the packer trivially testable and makes prompt-caching (`prompt-cache.md`) actually work.

---

## Part 4 — Eviction In LTM

STM evicts by token cap and a sliding window — easy. MTM gets rewritten on every promotion and re-summarized if it grows too long — also easy. LTM is where eviction earns its name: the store accumulates rows *across sessions, forever,* and without active pruning it grows unboundedly and recall quality degrades.

Three policies run together. None is sufficient alone.

![TTL, importance, semantic dedup — three eviction policies side by side](assets/hierarchical-memory-implementation/05-eviction.svg)

**Policy 1 — TTL (time-to-live).** Drop any fact whose `last_used` is older than some threshold (typical: 90 days). `last_used` is updated *on every recall hit*, so frequently-used facts never expire. Stale ones — *"the user ordered pizza six months ago"* — quietly fall off.

```python
# nightly job
DELETE FROM ltm WHERE last_used < now() - interval '90 days';
```

**Policy 2 — Importance threshold.** When the fact extractor writes a row, it tags it with an `importance` score in `[0, 1]`. Stable identity facts ("Type-1 diabetic", "lives in California", "uses metric units") score high. Ephemeral preferences ("liked the joke about cats", "wanted blue this time") score low. The pruner drops rows whose importance is below a threshold *and* whose `last_used` is more than (say) 7 days old.

```python
DELETE FROM ltm
 WHERE importance < 0.3
   AND last_used < now() - interval '7 days';
```

You can also *decay* importance over time so unused-but-flagged facts eventually drop too. Bump importance on recall hits (the same place you bump `last_used`) so genuinely useful facts climb the importance ladder by being used.

**Policy 3 — Semantic dedup on write.** Before inserting a new fact, run a small ANN query against this tenant's existing rows. If `cosine(new, nearest) ≥ 0.92` (or whatever bar you tune), don't insert — *merge* by bumping the existing row's `use_count` and `last_used`. The user is going to repeat themselves dozens of times over a long relationship ("I'm diabetic", "remember I'm diabetic", "Type 1 diabetes here") — without dedup you'd embed all of them, the index would bloat, and recall would slow down with no quality gain.

```python
def upsert_with_dedup(tenant_id, text, importance):
    e = embed(text)
    hit = ltm.search(tenant_id=tenant_id, embedding=e, k=1)
    if hit and hit[0].cosine >= 0.92:
        ltm.update(hit[0].fact_id,
                   last_used=now(),
                   use_count=hit[0].use_count + 1,
                   importance=max(hit[0].importance, importance))
    else:
        ltm.insert({"tenant_id": tenant_id, "text": text,
                    "embedding": e, "importance": importance, …})
```

Run together, the three policies give LTM a *bounded* steady state: a fast-growing front edge of new facts, a long tail of important-or-recent ones that survive, and continuous shedding of the unused, unimportant, or duplicate. A well-tuned LTM for an active user typically stabilizes around a few hundred to a few thousand facts. Without these policies, it grows linearly with usage and hits its breaking point around the time the user stops being a beta tester.

---

## Part 5 — Failure Modes And Defenses

The naive version of every component above has a known failure mode. Production-grade hierarchical memory is built from the naive version *plus* the defenses below.

### 5.1 — The summarizer drops the critical fact

The most cited failure of summarization-based memory. Turn 4 mentions the user is a Type-1 diabetic. The summarizer rewrites turns 1–22 into a summary about a refund conversation, judges the diabetes mention off-topic, and drops it. Turn 27 asks about insulin pumps — and the model has amnesia.

![Summarizer judges diabetes mention off-topic and drops it](assets/hierarchical-memory-implementation/06-summarizer-blindspot.svg)

Three defenses, stacked:

1. **Structured summarizer prompt.** Don't say *"summarize this."* Say: *"Update this summary to incorporate the following turns. Preserve all user-stated facts about identity, health, location, plan, account, and stated intent. Be concise on everything else."* Specifying the preservation categories explicitly costs ~50 tokens in the summarizer's prompt and catches the most common drops.
2. **Fact extraction in parallel with summarization.** This is why Part 2's promotion runs *two* pipelines on the same evicted turns — the summary is what the model reads as narrative, the LTM facts are the safety net. Even if the summarizer drops "diabetic," the fact extractor catches it as an atomic claim and embeds it. Turn 27's LTM recall finds it.
3. **Eval for long-tail-fact preservation.** Build test conversations where a critical fact appears early and is only needed late. Run them through the pipeline. Measure: does the model still answer correctly on the late turn? This is the single most valuable eval for a memory-enabled product, and most teams don't have it.

### 5.2 — The recall query misses

Suppose the summarizer *didn't* drop the diabetes fact. It's safely in LTM. The user types "do you carry insulin pumps?" The packer embeds that turn, queries LTM, and… the diabetes fact is at cosine ~0.31, well below the threshold. The recall returns nothing. The model doesn't know the user is diabetic. Same wrong answer, different cause.

![Naive recall misses "diabetic" when query is "pump"; expansion brings them together](assets/hierarchical-memory-implementation/07-recall-blindspot.svg)

The fix is **query expansion**: don't embed the raw user turn. Embed a *rewritten* query that includes context from STM and MTM.

```python
def expand_query(user_turn, mtm_summary):
    # cheap model call, ~50 tokens out
    return small_model.call(
      f"User just asked: {user_turn}\n"
      f"Session context: {mtm_summary[:500]}\n"
      f"Rewrite the user's question as a self-contained search query "
      f"that includes any relevant context from the session."
    )
```

The expanded query for our example: *"User who is a Type-1 diabetic asks whether the company carries insulin pumps and whether they're covered."* That embedding lands much closer to the "diabetic" fact. Recall fires.

There's a cheaper variant: skip the model call and **string-concatenate** the user turn with the MTM summary before embedding. Crude, but for many workloads it lifts recall enough to be the right tradeoff. Measure both on your labeled set.

### 5.3 — Cross-tenant leak

The catastrophic failure mode of LTM, and the one that's a P0 incident. Alice asks a personal question; LTM recall returns Bob's medical history because the `tenant_id` filter wasn't applied or was applied wrong.

![Tenant filter must run inside the ANN search, not above it](assets/hierarchical-memory-implementation/08-multitenant.svg)

The defenses are unglamorous and non-negotiable:

1. **`tenant_id` is a `NOT NULL` schema constraint** on every LTM row. The store cannot hold a tenant-less fact.
2. **The filter happens inside the ANN search**, using your index's payload filter (Qdrant payload filter, pgvector `WHERE tenant_id = $1`, Weaviate `where` operator). Filtering *above* the index — fetch top-k from the index then filter in application code — is wrong: the index might return all 10 nearest, all 10 belong to the wrong tenant, and you return *zero results* when the right tenant had perfect matches.
3. **The recall call requires `tenant_id`** as a function argument with no default. Drop the call entirely (return empty list) if `tenant_id` is missing or empty. Do not "default to the current session's tenant" — that silently masks bugs.
4. **Periodic cross-tenant eval.** A scheduled job picks a random Alice query, runs LTM recall as if it were Bob, and *asserts zero hits.* Page someone if it ever returns hits.

### 5.4 — Summary-of-summary drift

If MTM is re-summarized every time it grows past `MTM_CAP`, you eventually have *the summary of a summary of a summary,* and each pass loses information. Drift compounds.

Two defenses:

- **Cap the re-summarization depth.** Track a `compression_generation` counter on the MTM blob. After (say) generation 3, instead of re-summarizing the MTM, *evict the MTM entirely* into LTM as a single fact ("Session 42 history: …"), and start a fresh MTM. The narrative continuity moves into the long-term store rather than being compressed forever.
- **Re-summarize from source, not from summary, when possible.** If your STM/audit log retains the full transcript on disk (cheap — it's not in the prompt), re-summarize from the raw turns when you re-summarize, not from the prior summary. Drift goes to zero. The cost: you need the raw turns in storage.

### 5.5 — LTM hits crowd out STM

A lower-stakes-but-still-painful failure: the packer's LTM recall returns 8 hits totalling 4,000 tokens, which leaves the STM slot only enough budget for the last 2 verbatim turns. The model loses immediate context to make room for less-relevant long-term facts.

Defense: the packer's order from Part 3. **STM gets its full budget first** (already capped by `STM_CAP`). MTM gets its full budget next. *Then* LTM fills whatever remains. LTM never starves STM.

A secondary defense: cap `LTM_K` modestly (3–5, not 20). The point of LTM recall is to surface a handful of high-signal facts, not to flood the prompt with marginal hits. If your top-5 isn't enough, the threshold/embedding is the problem — not the budget.

---

## End-to-End Walkthrough

Bring everything together. One user. One session. Thirty turns.

![30-turn walkthrough showing what lives where at each phase](assets/hierarchical-memory-implementation/09-full-walkthrough.svg)

**Turns 1–8.** STM holds every turn verbatim. MTM is empty. LTM is empty (or has facts from prior sessions, if this user has been here before). User says on turn 4: *"btw I'm Type 1 diabetic."* That statement is currently in STM only.

**Turn 9.** STM token count crosses `STM_CAP`. The eviction loop triggers. Turns 1–3 are popped from STM and:

- Summarized into a fresh MTM blob.
- Fed to the fact extractor, which returns `[{"text": "user is Type-1 diabetic", "importance": 0.94}]`. Cosine-dedup check (no prior matching fact) → insert into LTM. The diabetes fact is now safe across all future turns and even all future sessions.

**Turns 10–22.** Each new turn appends to STM. As STM overflows, the eviction loop runs again, pushing more of the past into MTM (re-summarized to incorporate new context) and adding facts to LTM as they're stated. MTM stays around `MTM_CAP` tokens; LTM accumulates 3–4 atomic facts total.

**Turn 27.** *"Do you carry insulin pumps, and are they covered?"*

The packer runs:

1. Subtract sys (4k), tools (1.2k), output reserve (4k) from the 200k window. Budget for variables: ~191k.
2. Take the user turn (~120 tokens). Subtract.
3. Take STM (turns 22–27, ~8k). Subtract.
4. Take MTM (~700 tokens). Subtract.
5. **Expand the query.** Run the small model: *"User who is a Type-1 diabetic asks about insulin pumps and coverage."* Embed that expanded string.
6. **Query LTM.** With the expanded query and `tenant_id=user_alice`. Top-3 hits: the diabetes fact (cos 0.81), the plan fact (cos 0.42, below θ, dropped), and a stale "ordered pizza" fact (cos 0.18, below θ, dropped). Just the diabetes fact survives.
7. Inject the surviving LTM hit (~80 tokens).
8. Assemble the buffer.

The model receives, in order: system prompt + tools + LTM recall (*"User is Type-1 diabetic"*) + MTM summary + STM (last 6 turns) + user turn. Total: ~19k of the 200k window.

The model answers: *"Yes, we carry insulin pumps; given your Pro plan, here's what's covered..."* — with full awareness of the diabetes context from 23 turns ago, without that turn ever being re-shipped verbatim, and with the prompt size bounded forever regardless of conversation length.

Compare with the naive *"keep the last 50 turns verbatim"* approach: by turn 27, the buffer is ~35k tokens and growing by ~1k tokens per turn. At turn 100, it's ~80k tokens per call. At turn 500, it's blown past 200k entirely and the system either truncates blindly or refuses. The hierarchical version doesn't care — its per-call cost stays flat past turn 1,000.

---

## Closer — The Staff-Level Checklist

Five things to carry into a design review:

1. **Pick storage that fits the tier's access pattern.** STM is a Redis list (or in-process slice). MTM is a single mutable string per session. LTM is a vector store with metadata. Different tools because the access patterns are different.
2. **Promotion is two parallel pipelines, not one.** Summarize for the narrative; extract facts for the long-term store. The fact extractor is your defense against the summarizer's blind spots.
3. **The packer is a pure function with a fixed priority order.** User turn → STM → MTM → LTM (elastic). Output reserve is *part of the input math*. Bound STM and MTM by hard caps so the packer never has to be smart about them.
4. **LTM eviction is three policies running together.** TTL, importance threshold, semantic dedup on write. Without all three, LTM grows unboundedly and recall degrades.
5. **The failure modes are known and named.** Summarizer drops, recall misses, cross-tenant leak, summary-of-summary drift, LTM-crowds-STM. For each one, you need a specific defense — and an eval that catches the regression.

You came in with a theoretical box marked "hierarchical memory." You leave with a working system: three drawers, a promotion pipeline, a packer, an eviction loop, and a list of defenses for the failure modes that come for every team building this for the first time.

> The buffer is still the system, and you are still the OS. Hierarchical memory is the page replacement algorithm built well enough that *"I'll fix it when bills get bad"* never becomes a sentence anyone says.

### Where this hands off

| Next read | What it adds on top of this doc |
| --- | --- |
| `context-window-economics.md` | The parent doc. The "why" and the slot math. |
| `vector-search-internals.md` | Mechanism layer of the LTM store: cosine, indexes, threshold, rerank. |
| `embeddings-and-vector-retrieval.md` | The contract for LTM as a "side store" with a `NOT_FOUND` discipline. |
| `evals.md` | Where the long-tail-fact eval, the cross-tenant eval, and the recall-on-expansion eval live and get versioned. |
| `prompt-cache.md` | Why the packer's order matters for cache hit rates on the static prefix. |
| `tool-surface.md` | The packer's `tool_specs_for(route_name)` is exactly the lazy-router pattern from that doc. |
