# Search Autocomplete

## Interview Positioning

The interviewer is not testing whether you know "use a trie." They are testing whether you can **hit a ~100 ms end-to-end budget while serving relevant, ranked, fresh, typo-tolerant suggestions** — which forces almost everything to be precomputed, in RAM, and rebuilt offline.

A staff-level answer threads three claims through the whole hour:

> 1. **The latency budget dictates the architecture.** You get ~100 ms from keystroke to suggestions, and debounce + network eat most of it. The actual lookup gets single-digit milliseconds — so you **cannot rank a subtree at query time**. Answers are **precomputed top-K per prefix, held in RAM**.
> 2. **Autocomplete is not "just a trie."** A raw trie gives prefix matching and nothing else. Ranking, typo tolerance, personalization, freshness/trending, abuse filtering, and language segmentation are all *added* on top — and naming them is the senior-vs-staff line (F12, Beat 16).
> 3. **Build offline, serve read-only, swap atomically.** The suggestion index is a periodically rebuilt, immutable artifact compiled from query logs; serving nodes mmap it and answer reads. The "real-time" parts (trending, personalization) are *overlays* on that static core, not rebuilds of it.

This note is bucket **B5** ([prompt index](../12-curriculum/03-prompt-index.md)); it depends on F2 key/index design, F8 caching, and **F12 inverted index & trie** — the engine internals (trie, FST, precomputed top-K, "what a trie doesn't solve") live in [inverted-index-staff-interview-prep](../09-specialized-structures/03-inverted-index.md) (Beat 16) and the [DSA trie note](../../dsa/trie-staff-interview-prep-go.md). This note builds the *system* around them.

---

## 0. The Trap: Ranking at Query Time

Spend the first two minutes naming this, because it is the single thing that separates a senior answer from a staff answer.

The naive design says: "store all terms in a trie; on each keystroke, walk to the prefix node, collect every completion in the subtree, sort by popularity, return the top 10." It is correct and it is too slow where it matters most:

- **Hot prefixes are catastrophic.** Typing `a`, `re`, or `new` matches *millions* of completions. Walking and ranking that subtree on every keystroke, at the QPS of every search box on the internet, blows the few-ms lookup budget instantly.
- **The budget is mostly gone before you start.** Of the ~100 ms, client debounce takes ~50 ms and the network round trip ~40 ms. The server has **single-digit milliseconds** — no room for a subtree scan + sort.
- **"Popularity" isn't in the trie.** A trie encodes *spelling*, not *behavior*. You want `reddit` before `redis` because more people search it — that ranking signal has to come from somewhere and be baked in.
- **A trie answers none of the real asks.** Typos, personalization, trending, safety — a raw trie does zero of these.

The four realities that break the naive model:

| Reality | What breaks | The fix |
| --- | --- | --- |
| **Tiny lookup budget** | query-time subtree ranking is too slow | **precompute top-K per prefix node** (Option B) |
| **Behavioral ranking** | trie knows spelling, not popularity | build rank from query logs into the index |
| **Stale index** | offline build lags reality by hours | a real-time **trending overlay** blended at query time |
| **Messy human input** | exact-prefix misses typos | edit-distance / deletion-neighborhood fuzziness |

If the design is "walk the trie and sort on each keystroke," push back immediately — that's the senior-vs-staff line.

---

## 1. Requirements

### Functional

- As a user types a **prefix**, return the top **N** completions (typically 5–10), updating per keystroke.
- Completions are **ranked by relevance** (popularity, behavior), not alphabetically.
- **Typo tolerance**: a small misspelling still surfaces the intended term.
- **Freshness**: newly popular / trending terms appear within minutes, not at the next full rebuild.
- **Personalization / context**: results can reflect the user, their location, language, and session.
- **Safety**: offensive, unsafe, or abusive completions are suppressed.
- (Scope knob) **Query autocomplete** (suggest search queries) vs **entity autocomplete** (suggest specific things — users, places, products). Same machinery, different payloads.

### Non-Functional

- **End-to-end latency:** ~**100 ms** perceived (keystroke → rendered suggestions); server lookup **P99 < ~10 ms**.
- **QPS:** very high — potentially several keystrokes per query per user, across all users. Reads dominate massively.
- **Freshness window:** trending terms reflected in **minutes**; the bulk index rebuilt **hourly/daily**.
- **Availability:** suggestions are an *enhancement* — degrade gracefully (fewer/staler suggestions) rather than block the search box. **Fail-open.**
- **Index size:** the suggestion vocabulary (millions of terms) compresses to **low GBs** as an FST — small enough to replicate per serving node.

### Explicit Non-Goals (S4 — What Not To Build)

- **Full-text search / the results page.** Ranking *documents* for a complete query is the search bucket proper (inverted index, scatter-gather, BM25). Autocomplete suggests the *query*, then hands off.
- **The crawler / corpus.** Where terms come from (web crawl, product catalog) is B13 / upstream.
- **The ranking *model* training.** We design the *serving* path (candidate generation → re-rank). Model training is a separate offline system (like B1's ranking and B16).
- **Spell-correction of the final query** beyond suggestion-time fuzziness ("did you mean") is a related but separate feature.
- **General KV/caching internals** — that's F8.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. These materially change the design:

| Question | Why it changes the design |
| --- | --- |
| **Query suggestions or entity suggestions?** | Queries → suggest popular search strings (log-driven). Entities (users/places/products) → suggest from a catalog with per-entity attributes and access control. Different sources, same trie/FST. |
| **How personalized?** | Global-only → one shared precomputed index, trivially cacheable. Per-user → candidate-generation + per-request re-rank (you can't precompute per user). |
| **Typo tolerance required, and how aggressive?** | None → plain FST. Light → distance-1. Heavy/messy input → deletion-neighborhood or n-gram fallback, with more CPU/memory. |
| **How fresh must trending be?** | "Next rebuild is fine" → just the offline pipeline. "Within minutes" → a real-time decayed-counter overlay merged at query time. |
| **Multilingual / CJK?** | Languages without spaces (Chinese/Japanese) need segmentation; the "prefix" is not a byte prefix. Changes tokenization and the FST alphabet. |
| **What's the suggestion vocabulary size and update rate?** | Millions of terms ≈ low-GB FST → replicate. Hundreds of millions (entities) → may need prefix-range sharding. |
| **Safety bar?** | Public-facing autocomplete needs offensive/unsafe suppression and abuse-resistant trending — a real requirement, not a nicety. |

---

## 3. Sizing — Reads Dominate, the Index Is Small

The anchor: 5B searches/day, and each search emits ~5 suggestion requests (keystrokes, debounced).

```text
Traffic:  5 B × 5 = 25 B suggest requests/day ÷ 100 K ≈ 250 K/s avg, ~1 M/s peak
          — several × the search QPS itself; every keystroke is a query

Index — the counter-surprise, it's SMALL:
          a few M head+torso strings × ~40 B ≈ ~200 MB raw
          → FST with per-prefix top-K payloads ≈ low single-digit GB
          ⇒ fits in RAM on EVERY node: replicate, never scatter-gather

Serving:  in-memory prefix walk + stored top-K ≈ well under 1 ms
          ⇒ ~50–100 K QPS/node ⇒ 1 M/s peak ÷ 50 K ≈ ~20 nodes/region
          P99 < 10 ms holds because nothing leaves RAM and nothing fans out

Build:    query logs (TBs/day) → aggregate → compile FST → publish
          hourly/daily full build + a minutes-fresh trending overlay
```

Two headline insights:

1. **It's the most read-heavy system in the catalog.** Every keystroke is a query; reads outnumber writes by orders of magnitude *beyond* even a news feed. So you optimize reads to the floor: precomputed, in-memory, replicated.
2. **The index is small enough to replicate.** Unlike the inverted index for full-text search (which shards across many nodes), the *suggestion* vocabulary is a few million strings — a few GB FST. Replicating it everywhere kills tail latency (no scatter-gather) and makes the read path embarrassingly parallel.

---

## 3.5 Progressive Walkthrough — From One Office To A Billion Keystrokes A Day

Read §1–§3 as *what* we're building and *why* the numbers force a particular shape. This section shows *how* the shape earns itself, one scale step at a time — so the abstract sections that follow (§7 latency budget, §8 the index, §9 build-and-swap, §10 personalization, §11 typo tolerance, §12 trending, §13 consistency model) read as deep dives on decisions the reader already lived through.

The running example is **Pixie Search** — the search box shipped by the same fictional company from `distributed-rate-limiter-hld.md` (Pixie photo API), `object-storage-hld.md` (Pixie photo bytes), `ride-matching-hld.md` (Pixie Rides), and `notification-system-hld.md` (Pixie notifications). It starts as the in-app typeahead inside the photo product, then grows into a public consumer search competing with the Big Search Box.

### 3.5.1 Phases At A Glance

| Phase | Scale (users / vocab / autocomplete rps) | What we add | What we keep from the prior phase | What breaks next |
| --- | --- | --- | --- | --- |
| **1 — Office** | 10K / 100K terms / ~50 rps | Postgres `LIKE 'prefix%'` + b-tree | correct prefix contract | hot prefixes (`a`, `re`) scan tens of thousands of rows; ranking is alphabetic; popularity writes contend with reads |
| **2 — City** | 10M / 1M terms / ~20K rps | in-RAM FST + precomputed top-K per prefix + offline build + atomic snapshot swap + edge cache | prefix contract; behavior-based rank baked in at build | index reflects yesterday; everyone gets the same top-K; typos still miss; one region owns the world |
| **3 — Country** | 100M / 10M terms / ~200K rps | candidate-gen -> re-rank (personalization); deletion-neighborhood (SymSpell) for typos; Count-Min + decay for trending; safety filter; log flywheel | immutable-versioned artifact; edge cache of the *global* candidates; fail-open per overlay | one-region trending taints the world; bots push offensive spikes; CJK users get nothing; RTT to a single re-ranker breaks the budget for EU/AP |
| **4 — Planet** | 1B / 100M terms / ~2M rps | multi-region replicated FST + **regional** overlays; CJK/multilingual segmenter; PID climb-rate cap; safety classifier + human-review allowlist; canary + shadow-eval before regional flip | replicate-the-small-artifact, personalize-per-request, fail-open protocol | cost — the "replicate everywhere" rule starts to fray as the vocab crosses 100M and per-region overlays multiply |

Notation: every phase both **adds** a mechanism and **keeps** the shape of the phase before it. The kernel that survives all four phases is "walk a prefix -> return a precomputed top-K, in a few milliseconds." Only the implementation underneath changes.

---

### 3.5.2 Phase 1 — Office (10K users, 100K terms, ~50 rps)

**What we want.** 10K Pixie employees use an internal photo-collection tool. The search box autocompletes hashtags, collection names, and colleague handles. Vocabulary is ~100K rows. Peak concurrent typers ~50, and each debounces at 200 ms on the client so we see ~50 rps on the server.

**Simplest correct design.** A single Postgres table `suggestions(term TEXT PRIMARY KEY, popularity INT, safe BOOL)` with a b-tree index on `term`. Read path is one query:

```sql
SELECT term
FROM suggestions
WHERE term LIKE 'red%' AND safe
ORDER BY popularity DESC
LIMIT 10;
```

Client debounces at 200 ms. One app server, one Postgres, one small Redis in front for hot exact-prefix results (optional).

```mermaid
flowchart LR
  U["User keystroke"] --> APP["App server<br/>(one box)"]
  APP -->|"LIKE 'red%'"| PG[("Postgres<br/>suggestions(term, pop, safe)<br/>b-tree on term")]
  PG -->|"top-10 by popularity"| APP
  APP --> U
```

**Why it works at this size.** The b-tree makes `LIKE 'prefix%'` a range scan bounded to a small slice; Postgres cache holds hot pages; server-side latency sits around 15–25 ms even for a warm scan. The vocabulary is small enough that popularity updates (nightly batch) cause no contention. One box, one truth, correct prefix semantics.

**What breaks next.** When Pixie launches the search box on its consumer product, three problems arrive at once but only one is fatal:

1. **Hot prefix `a` matches 80K rows.** Postgres has to read every matching key (or at least sort them) before `LIMIT 10` can trim. On a 20K-rps read firehose, the CPU melts.
2. **Ranking is stale and alphabetic.** `popularity` is a column value updated nightly; there is no behavior-based re-ranking, no CTR, no recency.
3. **Every keystroke round-trips to Postgres.** The 100 ms budget in §7 evaporates the moment RTT + connection cost + query planning add up.

The hot prefix scan is the fatal one. The other two degrade the suggestions; this one caps how many requests the design can serve at all. Phase 2 keeps the prefix contract and stops scanning at read time: the top ten for every prefix is computed before the request arrives.

---

### 3.5.3 Phase 2 — City (10M users, 1M terms, ~20K rps)

**What we want.** 10M Pixie users hit the consumer search box; each search averages ~4 debounced keystrokes; peak ~20K rps on `suggest()`. Vocabulary is ~1M query strings, aggregated from 30 days of query logs. Server budget: <10 ms P99.

**Simplest correct design.** Split into an **offline build** and an **online read**:

- Nightly (or hourly) job: pulls the last 30 days of `QueryLogEvent` rows -> counts + weights by recency/CTR -> compiles a Finite State Transducer (**FST** — a compressed automaton whose states/edges spell all terms; the same structure used by Lucene as its term dictionary, F12/Beat 16) -> **precomputes top-10 per prefix node** and writes them into the FST payload -> publishes an immutable, versioned snapshot `v42` to object storage.
- Each of 12 serving nodes `mmap`s `v42` (~2 GB) into RAM. `suggest(prefix)` walks the FST — O(len(prefix)) — and returns the payload. No scan, no sort.
- An **atomic swap** replaces `v41` with `v42`: the node loads `v42` fully, then flips a single pointer. A half-built index is *never* served. Rollback is one pointer flip.
- **Replicate, don't shard.** The FST is small enough (~2 GB) to fit on every node — every node answers every prefix. No scatter-gather, no cross-node fan-out.
- **Edge cache the hot prefixes.** CDN caches short prefixes (`a`, `re`, `new`) for tens of seconds; one cached answer serves millions.

```mermaid
flowchart LR
  subgraph READ["Read path (server time < 10 ms)"]
    U["User keystroke"] --> CDN["Edge cache<br/>hot prefixes (a, re, new)"]
    CDN -->|"miss"| LB["Load balancer"]
    LB --> N1["Suggest node 1<br/>mmap FST v42 (~2 GB)"]
    LB --> N2["Suggest node 2<br/>mmap FST v42"]
    LB --> N3["Suggest node N<br/>mmap FST v42"]
  end
  subgraph BUILD["Build path (hourly / daily, offline)"]
    LOG[("Query logs<br/>append-only, source of truth")]
    LOG --> AGG["Aggregate + weight<br/>(popularity, recency, CTR)"]
    AGG --> COMP["Compile FST<br/>+ top-10 per prefix node"]
    COMP --> ART[("Snapshot store (S3)<br/>v41, v42, v43 (immutable)")]
  end
  ART -.->|"pull v43, then flip pointer v42 -> v43"| N1
  ART -.->|"pull v43, then flip pointer"| N2
  ART -.->|"pull v43, then flip pointer"| N3
  U -.->|"typed + chosen"| LOG
```

**Why it works at this size.** Server-side latency drops to 2–4 ms P99 because the answer already exists at the prefix node. The hot prefix `a` costs a single CDN hit for the whole planet. Ranking by behavior is baked in — `reddit` precedes `redis` because the build weighed them by usage. The index is disposable: a corrupt node just re-pulls `v42` from S3. And the flywheel now closes — every logged keystroke feeds the next build.

**What breaks next.** Three sharp things arrive together as the product globalizes:

1. **The index is hours stale.** An election happens at 21:00; the current FST was built at 03:00. `el` still returns `elephant` first for another six hours.
2. **Everyone sees the same top-K.** A developer typing `ja` gets `japan` not `javascript`. Personalization is impossible against a globally shared FST.
3. **Typos are ignored.** `recieve` returns nothing; the FST does exact prefixes only.

Each of the three is a real bug, and none of them is a reason to rebuild the FST. Phase 3 leaves the index as it is and adds **overlays** that read at query time, one for freshness, one for personalization, one for typos.

---

### 3.5.4 Phase 3 — Country (100M users, 10M terms, ~200K rps)

**What we want.** 100M active searchers, 10M-term vocab (query + trending topics), ~200K rps on `suggest()`. Deliver minutes-fresh trending, per-user relevance, typo tolerance, and offensive-term suppression — all inside the same ~5 ms server budget.

**Simplest correct design.** Four overlays on the Phase-2 core, none of which touch the FST build itself:

1. **Personalization = candidate-gen + re-rank.** The FST returns a global **top-200** for the prefix (cheap, precomputed, shared). A per-request re-ranker scores those 200 using user history, locale, session, and a small model, then returns the top-10. Crucially: the edge cache holds the *global top-200*, and re-rank happens *after* the cache — so cache hit rate stays high.
2. **Typo tolerance = deletion-neighborhood (SymSpell).** Precompute every string reachable by ≤k deletions from each term into a hash-lookup dictionary. At query time, generate the input's delete-variants and hash-match. Cap edit distance by input length; bias corrections toward popular terms so `recieve` -> `receive` beats a rare exact-but-unhelpful match.
3. **Freshness = Count-Min sketch + decay.** A streaming pipeline consumes the live query log; a Count-Min sketch (F11) keeps bounded-memory approximate frequencies; exponential decay ages spikes out; `trendingScore(term)` is blended at query time as `final = alpha*static + beta*trending`.
4. **Safety = suppression + trending abuse filter.** Build-time suppression list on offensive completions; a per-term abuse detector on the trending path (drop spikes whose climb rate is bot-shaped).

Symptom -> move -> section that formalizes it:

| Symptom at Phase 2 -> 3 boundary | Move in Phase 3 | Section that owns the deep dive |
| --- | --- | --- |
| yesterday's ranks on breaking events (`el` -> `elephant` on election night) | streaming Count-Min + exponential decay, blended at read time | §12 Trending |
| `recieve` returns nothing | precomputed deletion-neighborhood, layered with distance-1 then n-gram fallback | §11 Typo |
| every user sees the same top-K | candidate-gen (FST global top-200) -> per-request re-rank; personalize *after* the edge cache | §10 Personalization |
| offensive terms surface in top slots | build-time suppression list + trending abuse detector | §12 gotcha + §15.5 |
| edge cache defeated by personalization | cache the *global* candidates; personalization is a downstream stage | §10 "cache fragmentation" row |

Numbered walk-through of a single Phase-3 read, so the reader can see all four overlays fire in one request. A user in Berlin types `rec` at 21:03 during breaking news:

1. **Client debounces** ~50 ms; on pause, POSTs `suggest(prefix="rec", ctx)` to the nearest edge.
2. **Edge cache miss** — `rec` in this locale isn't warmed yet.
3. **Suggest node** walks the FST for `rec` -> global top-200 candidates in ~1 ms; also enumerates delete-variants of `rec` and unions their matches (typo overlay).
4. **Trending overlay** injects `rec_recall_ballot` and `rec_election_2026` (both spiking now in EU); blends `alpha*static + beta*trending`.
5. **Re-ranker** applies user features — this developer historically clicked `redis`, `react` when typing `rec` — plus locale (EU) and time-of-day.
6. **Safety filter** drops one candidate whose classifier score exceeds threshold and one on the suppression list.
7. **Return top-10** in ~5 ms server time; the client renders. The `(prefix, chosen)` pair is logged, feeding tomorrow's FST build.

```mermaid
flowchart LR
  U["User keystroke"] --> CDN["Edge cache<br/>global candidates (top-200)"]
  CDN -->|"miss"| LB["Load balancer"]
  LB --> SUG["Suggest node<br/>FST v43 + delete-neighborhood dict"]
  SUG -->|"top-200 candidates"| RERANK["Re-ranker<br/>user history + locale + fast model"]
  SUG <-->|"trendingScore(term)"| TREND["Trending service<br/>Count-Min + decay"]
  RERANK --> SAFE["Safety filter<br/>suppression list + classifier"]
  SAFE --> U
  U -.->|"logged: (prefix, chosen)"| LOG[("Query logs")]
  LOG --> STREAM["Streaming counter<br/>bounded memory (F11)"]
  STREAM --> TREND
  LOG --> BUILD["Nightly build<br/>-> FST v44"]
  BUILD -.->|"atomic swap"| SUG
```

**Why it works at this size.** The FST payload stays global-shared — one build serves everyone — while the *smart* parts (freshness, taste, forgiveness, safety) live as small overlays each of which respects the ~5 ms budget individually. Fail-open drops overlays one by one: no trending -> serve static ranks; no re-rank -> serve global candidates; no fuzzy -> serve exact prefixes only. The box always helps.

**What breaks next.** Four failure modes surface once traffic goes global:

1. **A single region owns trending.** A US spike leaks into EU rankings, and vice versa; a US outage takes trending offline everywhere.
2. **Bots weaponize the trending path.** A coordinated fleet drives an offensive term into the top-K within minutes; the abuse detector wasn't tight enough because there was no rate-limit on climb.
3. **CJK users get nothing.** "Prefix" is byte-prefix; Chinese/Japanese have no spaces, so the FST alphabet is wrong.
4. **Re-rank latency for EU/AP** — the model server lives in US-East; every EU request eats 150 ms of RTT just to score candidates.

Two of the four come from one global copy: trending is computed in a single region, and the re-rank model is served from a single region. Phase 4 replicates the index and the overlays per region, caps how fast a term may climb into trending, segments languages that do not put spaces between words, and gates every regional flip behind an evaluation.

---

### 3.5.5 Phase 4 — Planet (1B users, 100M terms, ~2M rps)

**What we want.** 1B DAUs, ~100M-term vocab (query + entity autocomplete), ~2M rps aggregate `suggest()`. Sub-100 ms globally, all major languages, adversarial abuse defended, every ranking change evaluated before shipping to any user.

**Simplest correct design — nine engineered moves.** Each is a Phase-3 concept made regional or hardened; each links to the §-number that owns the formal treatment.

| # | Move | Why | Section that owns it |
| --- | --- | --- | --- |
| 1 | **Multi-region serving.** US-East, US-West, EU, and AP each carry the full FST snapshot and their own overlays. | RTT + regulatory + failure isolation | §9, §16.2 |
| 2 | **Regional trending overlays.** A spike in EU stays in EU rankings; global-only spikes still propagate through a slower global overlay. | freshness signals are local | §12 |
| 3 | **Canary + shadow eval before regional flip.** A new FST version serves 1% of a region while the old version serves the rest; metrics gate the flip. | you cannot roll a bad ranking to 250M users at once | §14 v3 + §15.1 |
| 4 | **Layered fuzzy: deletion-neighborhood + Levenshtein automaton + n-gram fallback.** Cascade returns as soon as enough good results exist. | messy mobile input, long inputs, gram-scale typos | §11 |
| 5 | **PID controller on trending climb rate.** Rate-limits how fast a term can climb the overlay; kills bot-shaped spikes before they hit top-K. | trending is an attack surface | §12 gotcha + §15.3 |
| 6 | **Safety classifier + human-review allowlist for top slots on high-traffic prefixes.** Auto-filter is the floor; human review is the ceiling for the very top. | offensive amplification is correctness, not polish | §15.5 |
| 7 | **CJK / multilingual segmenter as the FST alphabet.** "Prefix" becomes segmenter-aware (e.g., bigram-prefix for Chinese), not byte-prefix. | languages without spaces | §11 note + §2 CJK question |
| 8 | **Per-user candidate-gen model (light) + per-request re-rank (heavy).** Cold-start users still get the global candidates; personalization is stage 2. | budget-preserving personalization at 1B users | §10 |
| 9 | **Fail-open protocol codified per overlay.** Drop trending -> static; drop re-rank -> global candidates; drop fuzzy -> exact prefix. Ordered, drilled. | every smart layer must degrade in a defined order | §13, §15 |

```mermaid
flowchart TB
  subgraph GLOB["Global fabric"]
    GLOG[("Global query logs<br/>append-only, replicated cross-region")]
    CANARY["Canary + shadow eval<br/>gates every regional FST flip"]
  end
  subgraph USE_R["US-East region"]
    CDN_USE["CDN US-E"] --> SUG_USE["Suggest US-E<br/>FST v44 + fuzzy"]
    SUG_USE --> RR_USE["Re-rank US-E"]
    RR_USE --> SAFE_USE["Safety US-E<br/>classifier + allowlist"]
    SUG_USE <--> TREND_USE["Trend US-E<br/>Count-Min + PID climb cap"]
  end
  subgraph USW_R["US-West region"]
    CDN_USW["CDN US-W"] --> SUG_USW["Suggest US-W<br/>FST v44 + fuzzy"]
    SUG_USW --> RR_USW["Re-rank US-W"]
    RR_USW --> SAFE_USW["Safety US-W"]
    SUG_USW <--> TREND_USW["Trend US-W<br/>PID climb cap"]
  end
  subgraph EU_R["EU region"]
    CDN_EU["CDN EU"] --> SUG_EU["Suggest EU<br/>FST v44 + fuzzy"]
    SUG_EU --> RR_EU["Re-rank EU"]
    RR_EU --> SAFE_EU["Safety EU"]
    SUG_EU <--> TREND_EU["Trend EU<br/>PID climb cap"]
  end
  subgraph AP_R["AP region (CJK segmenter)"]
    CDN_AP["CDN AP"] --> SUG_AP["Suggest AP<br/>FST v44 + segmenter"]
    SUG_AP --> RR_AP["Re-rank AP"]
    RR_AP --> SAFE_AP["Safety AP"]
    SUG_AP <--> TREND_AP["Trend AP<br/>PID climb cap"]
  end
  GLOG --> SUG_USE
  GLOG --> SUG_USW
  GLOG --> SUG_EU
  GLOG --> SUG_AP
  CANARY -.->|"1% flip -> full flip"| SUG_USE
  CANARY -.-> SUG_USW
  CANARY -.-> SUG_EU
  CANARY -.-> SUG_AP
```

**Why it works at this size.** Each region is a self-contained failure domain: an outage in AP does not drop trending in EU. Each ranking change lands via canary + shadow eval, so a bad build is caught before it reaches even 1% of a region's users. The core kernel — "walk a prefix, return a precomputed top-K in single-digit ms" — is unchanged from Phase 2; only the *count* of copies and the *sophistication* of the overlays around it have grown.

**Where the next break would come from (Phase 5 preview).** Cost. Replicating a 100M-term FST across four regions, N nodes per region, plus the memory for four overlays, eventually costs more than the "replicate everywhere" rule is worth. The next move would be prefix-range sharding within a region, for an entity vocabulary (Maps places, a product catalog) that crosses ~10 GB per shard. Reach for it only when the vocabulary forces it; §16.1 has the cost model and §9 explains why replication is the default.

---

### 3.5.6 Carrying It Forward

The four phases and the additions between them:

```text
Phase 1: LIKE 'prefix%' on Postgres
         (correct prefix contract, dies at hot prefixes)
   |
   v add: precomputed top-K per node, offline build, atomic swap, replicate, edge cache
Phase 2: FST + top-K, mmap, one snapshot for the world
         (single-digit ms reads, hours stale, one-size-fits-all)
   |
   v add: candidate-gen -> re-rank, deletion-neighborhood typos, Count-Min trending, safety
Phase 3: FST core + four query-time overlays
         (minutes-fresh, personalized, forgiving, safe -- single region)
   |
   v add: regional isolation, PID climb cap, CJK segmenter, canary + shadow eval, fail-open drill
Phase 4: multi-region replicated FST + regional overlays + adversarial defense
         (planet-scale, all languages, gated releases, degrades gracefully)
```

Three properties held through every transition, and §7–§13 build on them:

1. **Precompute the answer; overlay the freshness.** The FST is always yesterday's; the smart parts are always overlays. Rebuilds are batch; freshness is streaming.
2. **Replicate the small artifact; personalize per-request.** The index is global-shared and cacheable. Personalization is a downstream stage that follows the edge cache, not upstream — otherwise the cache fragments per user and dies.
3. **Fail-open in a defined order.** Drop trending first, drop re-rank second, drop fuzzy third. A static global top-K is always better than an empty box. §13 codifies this per subsystem; §15 drills each drop.

---

## 4. Core Entities

```text
Term          { text, popularity_score, language, type: query|entity, safe: bool }
PrefixNode    { prefix → top-K [ (term, score) ] }       // the precomputed payload (Option B)
SuggestIndex  { immutable FST snapshot, version }         // built offline, mmap'd, replicated
TrendingDelta { term → decayed recent count }             // real-time overlay (minutes fresh)
UserContext   { user_id, locale, location, recent_queries, session }  // for re-rank
QueryLogEvent { prefix, chosen_suggestion, ts, user }     // feeds tomorrow's build
```

Durable/authoritative vs derived:

- **Source of truth:** the **query logs** (and any entity catalog). Everything else is derived from them.
- **Derived, rebuildable:** the **SuggestIndex** (FST + top-K) — compiled from logs; can be rebuilt anytime. The **TrendingDelta** — a decayed view of the recent log stream.
- **Per-request, ephemeral:** the re-ranked, personalized result list.

The discipline: the index is **disposable**. If a serving node's snapshot is corrupt, you re-pull the last good immutable version — you never repair it in place.

---

## 5. Access Patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| Prefix lookup | the firehose | edge cache → serving node FST → top-K | < 10 ms; mostly cache/RAM |
| Re-rank (personalized) | per request (if on) | candidate gen → re-rank with context | stage 2, small set |
| Typo-tolerant lookup | per request (if fuzzy) | edit-distance automaton / deletion table | bounded distance |
| Trending merge | per request | blend TrendingDelta into score | minutes-fresh overlay |
| Build index | hourly/daily | logs → aggregate → FST → publish | offline, atomic swap |
| Update trending | continuous | stream → Count-Min + decay | bounded memory (F11) |
| Log keystroke/choice | per request | append to query logs | closes the data flywheel |

The dominant pattern by far is **prefix lookup** — latency-critical, in-memory, edge-cached. Everything else exists to keep that lookup's answer relevant and fresh.

---

## 6. Source Of Truth vs Derived Views

```text
SOURCE OF TRUTH (durable)
  Query Logs        — every prefix typed + suggestion chosen; the behavioral signal
  Entity Catalog    — (entity mode) the things being suggested

DERIVED (rebuildable, disposable)
  Suggest Index     — FST + precomputed top-K per prefix = aggregate(logs)
  Trending Delta    — decayed recent counts = stream(logs)
  Edge cache        — hot prefixes' results
```

The rule, stated as a principle: **the suggestion index is a compiled, cached function of the query logs.** This buys:

1. **Recovery is "rebuild," not "repair."** A bad index version is fixed by republishing from logs or rolling back to the previous immutable snapshot.
2. **The data flywheel.** Usage produces logs; logs produce a better index; a better index drives more usage. The system improves itself — *if* you log choices.
3. **Free experimentation.** Ranking changes are a new build + A/B, not a storage migration — the same "ranking is a read-time/build-time overlay, not a storage change" property as read-heavy feeds.

---

## 7. The Latency Budget — Why Everything Is Precomputed (Beat 8)

![The ~100 ms budget waterfall](assets/search-autocomplete-hld/01-latency-budget-waterfall.svg)

> **Bridge from §3.5.** Phase 1's LIKE was fine because 50 rps hid the true budget. Phase 2 made it non-negotiable — this section is the formal accounting of the ~5 ms the server actually gets, and why "precompute + replicate + edge cache" is the only architecture that respects it.

Start the design from the budget, because it forces every later decision:

| Stage | ~Time | Lever |
| --- | --- | --- |
| Client **debounce** | ~50 ms | wait out the next keystroke — *deliberate*, cuts QPS dramatically |
| Network **RTT** (each way) | ~20 ms ×2 | edge POPs close to users |
| **Edge cache** hot prefixes | ~0 on hit | short prefixes (`a`, `re`) are cached and shared |
| **Server lookup** | **< ~10 ms** | precomputed top-K in RAM — *no* subtree scan |
| Render | a few ms | client |

The consequence drives the whole note: **the server gets single-digit milliseconds, so the answer must already exist.** That is why §8 precomputes top-K per node, §9 keeps the index in RAM and replicated, and the "smart" parts (personalization, trending) are *small overlays* on a precomputed core, not full computations.

(Debounce is the cheapest, most-forgotten lever: it both cuts perceived latency churn and slashes backend QPS by only firing after the user pauses.)

---

## 8. The Index — Trie/FST With Precomputed Top-K (Beat 7)

![Trie/FST with precomputed top-K per prefix node](assets/search-autocomplete-hld/02-trie-fst-topk-node.svg)

> **Bridge from §3.5.** This is the abstract form of Phase 2's kernel — top-K per prefix, mmap'd, replicated. Phase 3 stacked overlays on top of it without changing the payload; Phase 4 replicated it per region unchanged. If a single decision in this HLD is load-bearing, it is Option B (precomputed top-K), and this section is where you defend it against the interviewer's "why not just walk the subtree?" pushback.

The data structure (engine details in F12, Beat 16):

- **A path from the root spells a prefix.** Typing `red` walks three edges to the node representing all terms under `red`.
- **Store the answer at the node (Option B).** Each prefix node holds its **precomputed top-K completions**, ranked by behavior. A lookup is "walk to the node, return its list" — O(prefix length), predictable, no subtree scan.
- **Option A (walk + rank at query time)** is simpler but dies on hot prefixes (`a`, `re`) — too slow for the budget. **High-QPS systems pay the build cost (Option B)** to make reads predictable. (Same "precompute to make the tail predictable" instinct as Block-Max WAND in F12.)
- **What ships is an FST, not a pointer trie.** A Finite State Transducer compresses millions of sorted terms into a compact automaton that fits in RAM — often *the same FST* as the term dictionary used for full-text search (F12, Beat 16). The interview tell is knowing a raw pointer-per-node trie is a teaching tool, not the production structure.
- **Ranking lives at build time.** The top-K stored at each node is computed from query-log popularity (+ recency, CTR). "Ranked by behavior, not text" is the whole reason `reddit` precedes `redis`.

**The memory↔update tradeoff:** Option B costs memory (top-K at every node) and build complexity (recompute on each rebuild). That's the price of a predictable few-ms read, and it's the right trade for a read-firehose.

---

## 9. Build Offline, Serve Read-Only, Swap Atomically (Beat 8)

![Build-and-swap pipeline](assets/search-autocomplete-hld/03-build-and-swap-pipeline.svg)

> **Bridge from §3.5.** Phase 2 first ran the build → swap → serve loop; Phase 3 added overlays (trending, personalization, fuzzy, safety) without touching this pipeline; Phase 4 wrapped the flip in canary + shadow evaluation before letting any region promote a new snapshot. The "immutable, versioned, roll back by pointer flip" property below is what made every one of those additions safe.

The serving/build split:

```text
OFFLINE (minutes–hours):
  query logs → aggregate (count, weight by recency/CTR, dedup) → build FST + top-K
            → publish an immutable, versioned snapshot (v42)

ONLINE (read path, <100 ms):
  keystroke → edge cache → serving node (mmap'd FST v42, in RAM) → top-K
           → (and the keystroke/choice is logged, feeding tomorrow's build)
```

Decisions that matter:

- **Serving is read-only against an immutable snapshot.** No serving node ever mutates the index. Builds happen elsewhere; the result is shipped as a versioned artifact.
- **Atomic swap.** A serving node loads `v42` fully, then flips a pointer from `v41`→`v42` in one step. A half-built index is **never** served. Roll back = flip the pointer back.
- **Replicate, don't shard (usually).** A few-million-term FST is low-GB — replicate the whole thing on every serving node so any node answers any prefix with no scatter-gather. Shard by prefix-range only when a vertical (e.g., Maps) outgrows a node.
- **The flywheel closes here.** Logged keystrokes and chosen suggestions are the input to the next build, so the system learns what to suggest from what people actually pick.

---

## 10. Modern Skin — Personalization via Candidate Generation + Re-Rank (Beats 8–9 delta)

![Candidate generation then per-request re-rank](assets/search-autocomplete-hld/04-candidate-gen-rerank.svg)

> **Bridge from §3.5.** Phase 3's "everyone-sees-the-same" break is what forces this section. The move — split into candidate-gen and re-rank, and *cache the global candidates* so personalization sits downstream of the edge cache — is what keeps the box both personal and fast. Phase 4 keeps the same two stages but makes the re-rank regional so EU users don't cross an ocean to score 200 candidates.

**The delta:** you cannot precompute top-K for a billion users × every prefix. So split into two stages (the same shape as recommendations, B16):

1. **Candidate generation** — the FST returns a **global top-N** for the prefix (cheap, precomputed, shared). N is a few hundred.
2. **Re-rank per request** — score those candidates with **user/context signals**: search history (a developer typing `ja` → `javascript`), location (in Jakarta → `jakarta`), session context, recency, and a small fast model. Return the personalized top-K.

Why two stages: ranking the whole vocabulary per request is too slow; generating a small candidate set first (the FST's job) means you spend the precious ranking budget on only a few hundred items. **Personalization lives entirely in stage 2 — the index stays global and shared**, which is what keeps it cacheable and small.

**Production gotchas to land:**

| Gotcha | Why it bites | Mitigation |
| --- | --- | --- |
| **Re-rank latency** | personalization must fit ~5 ms | tiny model, precomputed user features, cap candidate count |
| **Privacy leakage** | one user's private queries must not suggest to another | per-user signals stay per-user; never fold private queries into the global index |
| **Cold-start users** | no history to personalize on | fall back to global + location/locale defaults |
| **Cache fragmentation** | personalization defeats edge caching | cache the *global* candidate set; personalize after the cache |

---

## 11. Modern Skin — Typo Tolerance (Beats 8–9 delta)

![Three typo-tolerance strategies](assets/search-autocomplete-hld/05-typo-tolerance.svg)

> **Bridge from §3.5.** Phase 3 introduced deletion-neighborhood (SymSpell) as the first typo overlay. Phase 4 layered all three approaches below into a cascade and swapped the FST alphabet from bytes to a CJK segmenter for AP. This section is the menu you pick from at each of those steps.

**The delta:** a raw FST does exact prefixes only; humans misspell. Three approaches, layered in practice:

| Strategy | How | Trade |
| --- | --- | --- |
| **A · Deletion neighborhood (SymSpell)** | precompute all strings reachable by ≤k deletions from each term; at query time, hash-match the input's delete-variants | + very fast lookups · − large precomputed dictionary |
| **B · Edit-distance automaton** | build a Levenshtein automaton for the input at distance k, intersect with the term FST (handles insert/delete/substitute/transpose) | + no extra dictionary, exact recall · − more CPU/query (what Lucene/ES fuzzy uses) |
| **C · N-gram fallback** | index char 2–3-grams; a typo still shares most grams; rank by overlap | + robust to messy input · − fuzzier, needs re-ranking |

A production stack **layers** them: exact-prefix → distance-1 → distance-2 → n-gram, returning as soon as enough good results appear. Two staff details: **cap edit distance by input length** (short words get stricter tolerance) and **bias corrections toward popular terms** so `recieve`→`receive` beats a rare exact-but-unhelpful match.

---

## 12. Modern Skin — Freshness / Trending (Beats 8–9 delta)

![Trending: streaming counter, decay, blend into rank](assets/search-autocomplete-hld/06-trending-decay-merge.svg)

> **Bridge from §3.5.** Phase 3 introduced Count-Min + exponential decay + blend-at-query-time as the fix for a hours-stale FST. Phase 4 added a PID controller on climb rate (so a bot fleet can't push a term into the top-K in five minutes) and made the counters regional so a US spike doesn't taint EU rankings. This section is where each of those pieces is formalized.

**The delta:** the offline build is hours stale, but some terms spike *now* (election night, a breaking name, a viral product). A real-time overlay fixes it:

```text
live query stream → streaming counter (Count-Min sketch / top-K, F11 — bounded memory)
                  → exponential time decay (recent weighs more; old spikes fade)
                  → blend at query time: score = α·static_popularity + β·trending_now
```

So `el` returns `elon, elephant, …` normally, but `election results, electoral college, …` on election night — within minutes, without rebuilding the whole index.

**Production gotchas to land:**

| Gotcha | Why it bites | Mitigation |
| --- | --- | --- |
| **Manipulation** | spikes are easy to fake (bot queries) | abuse/spam filtering on the trending path; rate-limit climb speed |
| **Unsafe amplification** | trending can surface misinformation/offensive surges | safety classifier + allowlists; human review for top slots |
| **Decay tuning** | too slow = stale, too fast = jittery | tune half-life per vertical; smooth |

Freshness buys relevance; it also buys an attack surface. Naming that tension is a staff signal.

---

## 13. Consistency Model — Per-Subsystem

> **Bridge from §3.5.** This table is the formal statement of Phase 4's fail-open protocol — the ordered degradation drilled in Phase 3 (drop trending -> static; drop re-rank -> global; drop fuzzy -> exact) shows up here as the "failure response" column, per subsystem. Read the table as "for each smart layer, what invariant survives when it falls over?"

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **Query Logs** | typed prefixes + choices | Durable, append-only (source of truth) | Buffer/retry; lossless |
| **Suggest Index** | FST + top-K snapshot | **Immutable, versioned**; eventually fresh (rebuild lag) | **Fail-open**: serve last good version; roll back on bad build |
| Edge cache | hot prefix results | Eventually consistent (short TTL) | Fail-open: miss → serving node |
| Trending Delta | decayed counts | Approximate, eventually consistent | Fail-open: drop overlay, serve static ranks |
| Personalization | per-user features | Best-effort | Fail-open: global results |
| Entity catalog (entity mode) | suggestible entities | Stronger (don't suggest deleted/private entities) | Filter on read against catalog |

The rule: **autocomplete is a fail-open enhancement.** Every "smart" layer (trending, personalization, fuzzy) can be dropped under stress to degrade to "static global top-K," and the box still helps. The only strong requirement is that **the index served is a complete, valid snapshot** (never half-built) and, in entity mode, that you **don't suggest things the user can't access**.

---

## 14. Migration Playbook (S1) — Evolving Under Load Without Downtime

1. **v0 — DB `LIKE 'prefix%'`.** Launch. A SQL prefix query with an index. Correct, simple, dies under QPS and can't rank by behavior. Fine at tiny scale.
2. **v1 — In-memory trie/FST + precomputed top-K.** Build the suggestion index from logs; serve from RAM. The core unlock — reads become single-digit ms.
3. **v2 — Build-and-swap pipeline + edge cache.** Move the build offline, ship immutable versioned snapshots, atomic-swap, and cache hot prefixes at the edge. Now you scale reads horizontally by replicating the snapshot.
4. **v3 — Typo tolerance.** Add fuzzy lookup (distance-1, then deletion-neighborhood / n-gram fallback). Pure read-path addition.
5. **v4 — Trending overlay.** Add the streaming decayed-counter blended at query time for minutes-fresh suggestions. Independent of the bulk build.
6. **v5 — Personalization.** Add candidate-generation + per-request re-rank with user/context features. The index stays global; personalization is a read-time stage (cache the global candidates *before* personalizing).
7. **v6 — Safety + multilingual.** Suppression lists / classifier on completions and trending; segmentation for CJK.

The property that makes every step safe: **the index is a disposable, immutable artifact derived from logs.** Every change is a new build or a new read-time overlay — never a migration of authoritative state. You can A/B and roll back instantly.

---

## 15. Failure Modes — With Recovery (Beat 10)

### 15.1 Bad index build published

- **Detection:** post-build validation (size, sample queries, eval metrics) before publish; canary serving nodes.
- **Response:** the snapshot is **immutable and versioned** — roll back the pointer to the previous good version. A half-built index is never swapped in. No user-visible corruption.

### 15.2 Hot-prefix overload

- **Cause:** `a`, `re`, `new` — short prefixes hit by everyone.
- **Response:** these are **edge-cached and shared** (one cached answer serves millions); the precomputed top-K means even a cache miss is a cheap node read. Debounce thins the QPS further.

### 15.3 Trending pipeline lag or manipulation

- **Detection:** overlay staleness alarm; anomaly detection on climb rate.
- **Response:** **fail-open** — drop the trending overlay and serve static ranks (slightly stale, still useful). For manipulation: spam-filter the counter, rate-limit how fast a term can climb, safety-gate top slots.

### 15.4 Personalization/model slow or down

- **Response:** **fail-open** to the **global candidate set** (skip stage 2). The user still gets good generic suggestions; nobody sees an empty box.

### 15.5 Unsafe suggestion surfaces

- **Detection:** safety classifier + suppression list at build and on the trending path.
- **Response:** suppress offensive/unsafe completions; allowlist for sensitive prefixes; human review for the very top suggestions on high-traffic prefixes. Treat this as correctness, not polish.

### 15.6 Serving node snapshot corruption / loss

- **Response:** re-pull the last good immutable version (the index is derived/disposable). Worst case: a node serves slightly stale until re-warm. No data loss.

---

## 16. Staff-Level Tradeoffs

### 16.1 Cost Model (S2)

| Axis | Driver | Where the money goes |
| --- | --- | --- |
| **Serving RAM** | index size × replicas | the FST is replicated on every node — RAM × fleet is the main cost |
| **Read CPU** | QPS × per-lookup work | kept tiny by precomputed top-K + edge cache; debounce cuts QPS |
| **Build pipeline** | log volume × rebuild cadence | TBs of logs aggregated hourly/daily; offline, batchable |
| **Trending** | stream volume | bounded by sketches (F11), not per-term rows |
| **Personalization** | per-request re-rank | a small model × QPS; cap candidate count |

The economic argument: **you trade build cost and serving RAM for a single-digit-ms read at enormous QPS.** Replicating a small index is cheap relative to the read volume it serves; debounce + edge cache are the highest-leverage cost cuts. Personalization is the one thing that fights caching, so you cache the *global* layer and personalize after.

### 16.2 Team Boundary Design (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| **Suggest Serving** | FST lookup, top-K read, fuzzy match | `suggest(prefix, ctx) → candidates[]` |
| **Index Build** | logs → aggregate → FST → publish | emits versioned immutable snapshots |
| **Trending** | streaming counter + decay | `trendingScore(term)` overlay |
| **Personalization / Ranking** | candidate re-rank, user features | `rerank(user, candidates[]) → ranked[]` |
| **Safety** | suppression list / classifier | filters completions + trending |
| **Logging** | capture prefixes + choices | the flywheel input |

The clean cut: **Index Build owns the offline artifact; Serving owns the read path; Trending and Personalization are overlays behind narrow contracts** so they iterate without touching the core index. Ranking is deliberately a separate `rerank()` service (same pattern as read-heavy feeds) so the model team ships independently.

### 16.3 What Not To Build (S4)

Repeating the cuts: no full-text results ranking (that's the search-results system), no crawler, no model-training pipeline, no general cache infra. Autocomplete suggests the *query/entity* in <100 ms and hands off. Name the seams — "results page → full-text search; corpus → crawler B13; training → offline ML" — naming them is the staff signal.

---

## 17. Mental Models To Carry Out Of This Note

1. **The latency budget designs the system.** ~5 ms server time ⇒ precomputed, in-RAM, replicated. Everything follows.
2. **Precompute top-K per prefix node (Option B).** Never rank a subtree at query time; hot prefixes make that fatal.
3. **What ships is an FST, not a pointer trie** — and often the *same* FST as the term dictionary.
4. **Build offline, serve read-only, swap atomically.** Immutable versioned snapshots; roll back by pointer flip.
5. **Replicate, don't shard** — the suggestion vocabulary is small (low-GB); replication kills tail latency.
6. **Autocomplete is not a trie** — ranking, typos, personalization, trending, safety are added layers (F12, Beat 16).
7. **Personalization = candidate generation + per-request re-rank** (the B16 shape); keep the index global, personalize after the cache.
8. **Trending = a decayed streaming counter blended at query time** — minutes-fresh overlay on an hours-stale index.
9. **Fail open.** Drop trending → static; drop personalization → global; drop fuzzy → exact. The box always helps.
10. **The data flywheel:** log choices → better index → more usage. If you don't log, you don't learn.

---

## 18. Canonical Prompts (Beat 12)

- **Design typeahead / search autocomplete** (the classic) — FST + precomputed top-K, ~100 ms budget, build-and-swap. (§7–9.)
- **Design typeahead with personalization and typo tolerance** (the modern version) — add candidate-gen + re-rank, fuzzy lookup, trending. (§10–12.)
- **Design Google search-box suggestions** — all of the above at planet scale, with safety and multilingual.
- **Design Twitter / Twitter-search autocomplete** — query + entity (users, hashtags) suggestions; heavy trending weight (what's happening *now*).
- **Design an e-commerce / app search typeahead** — entity suggestions from a catalog, with availability/locale filters and product ranking.

All are the same bucket. The differences are knobs: **payload** (query strings vs entities with attributes), **personalization depth**, **typo aggressiveness**, **freshness/trending weight**, and **safety bar**. The core — precomputed top-K FST, served from RAM, built offline and swapped — is identical.

---

## 19. Drill Questions (Beat 13)

- Decompose the 100 ms budget. Where does it go, and how much does the server actually get?
- Why can't you rank the subtree at query time? Which prefixes make that fatal, and what do you do instead?
- Walk the build pipeline from raw query logs to a served suggestion. Where does ranking get baked in?
- Why replicate the index instead of sharding it? When would you shard?
- How do you publish a new index without ever serving a half-built one? How do you roll back?
- Add typo tolerance. Compare deletion-neighborhood vs edit-distance automaton vs n-grams. Which for messy mobile input?
- A term goes viral at 9pm. How does it reach suggestions by 9:05 without rebuilding the whole index?
- You can't precompute per-user top-K. How do you personalize within the latency budget?
- Personalization breaks your edge cache. How do you keep both?
- An offensive term starts trending from bot traffic. Trace every defense in your design.
- For CJK languages with no spaces, what changes about "prefix"?
- 10× QPS: what breaks first — serving RAM, read CPU, or the build pipeline? Defend it.

---

## 20. References And Further Reading

- **F12 in this repo — the engine**: [Inverted Index & Trie](../09-specialized-structures/03-inverted-index.md), Beat 16 (trie/FST, precomputed top-K, ranking by behavior, "what a trie doesn't solve") and the [DSA trie note](../../dsa/trie-staff-interview-prep-go.md). This note is the *system* around them.
- Finite State Transducers for autocomplete: Lucene's FST / the "Index 1,600,000,000 Keys with Automata and Rust" (BurntSushi) write-up.
- SymSpell (Wolf Garbe) — deletion-neighborhood spelling correction; and Levenshtein automata (Schulz & Mihov) for FST fuzzy matching.
- Count-Min sketch (Cormode & Muthukrishnan) — bounded-memory streaming frequency, for trending (F11).
- Engineering blogs: Twitter typeahead, Etsy / e-commerce search suggestions, Elasticsearch "search-as-you-type" / completion suggester.
- Foundations in this repo: [F8 caching](../07-read-path/01-caching-and-read-scaling.md) (edge cache, hot keys), [F11 sketches](../09-specialized-structures/00-overview.md) (Count-Min for trending), [read-heavy-feeds-hld](02-read-heavy-feeds.md) ("ranking is a read-time overlay" parallel).
