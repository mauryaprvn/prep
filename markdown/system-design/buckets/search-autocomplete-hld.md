# Search Autocomplete / Typeahead HLD (Google Search box, Twitter search, app typeahead)

## Interview Positioning

The interviewer is not testing whether you know "use a trie." They are testing whether you can **hit a ~100 ms end-to-end budget while serving relevant, ranked, fresh, typo-tolerant suggestions** — which forces almost everything to be precomputed, in RAM, and rebuilt offline.

A staff-level answer threads three claims through the whole hour:

> 1. **The latency budget dictates the architecture.** You get ~100 ms from keystroke to suggestions, and debounce + network eat most of it. The actual lookup gets single-digit milliseconds — so you **cannot rank a subtree at query time**. Answers are **precomputed top-K per prefix, held in RAM**.
> 2. **Autocomplete is not "just a trie."** A raw trie gives prefix matching and nothing else. Ranking, typo tolerance, personalization, freshness/trending, abuse filtering, and language segmentation are all *added* on top — and naming them is the senior-vs-staff line (F12, Beat 16).
> 3. **Build offline, serve read-only, swap atomically.** The suggestion index is a periodically rebuilt, immutable artifact compiled from query logs; serving nodes mmap it and answer reads. The "real-time" parts (trending, personalization) are *overlays* on that static core, not rebuilds of it.

This note is bucket **B5** ([prompt index](../prompt-index.md)); it depends on F2 key/index design, F8 caching, and **F12 inverted index & trie** — the engine internals (trie, FST, precomputed top-K, "what a trie doesn't solve") live in [inverted-index-staff-interview-prep](../foundations/inverted-index-staff-interview-prep.md) (Beat 16) and the [DSA trie note](../../dsa/trie-staff-interview-prep-go.md). This note builds the *system* around them.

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

```text
Searches per day                    ≈ 5–10 B   (Google-scale)
Keystrokes per query                ≈ 3–6 suggestion requests (debounced)
⇒ autocomplete QPS                  ≈ 10–100× the search QPS — the read firehose

Suggestion vocabulary               ≈ a few million query strings (head + torso)
  FST encoding                       ≈ low single-digit GBs
  ⇒ REPLICATE the whole index per serving node; no scatter-gather

Per-request work                    walk to prefix node (O(prefix len)) + return stored top-K
  target server time                 < ~10 ms P99 ⇒ everything in RAM, no disk, no fan-out

Build pipeline                       query logs (TBs/day) → aggregate → compile FST → publish
  cadence                            hourly/daily full build + a minutes-fresh trending overlay
```

Two headline insights:

1. **It's the most read-heavy system in the catalog.** Every keystroke is a query; reads outnumber writes by orders of magnitude *beyond* even a news feed. So you optimize reads to the floor: precomputed, in-memory, replicated.
2. **The index is small enough to replicate.** Unlike the inverted index for full-text search (which shards across many nodes), the *suggestion* vocabulary is a few million strings — a few GB FST. Replicating it everywhere kills tail latency (no scatter-gather) and makes the read path embarrassingly parallel.

---

## 3.5 Progressive Walkthrough — From 10K Queries/Day to 10B Queries/Day

Sizing gave you the target end-state. This section walks *how a real product would arrive there*, layer by layer, using one running example: **Pixie Search** — the search box on Pixie (the same fictional company running the [rate limiter](../distributed-rate-limiter-hld.md), [object storage](../object-storage-hld.md), [ride-matching](../ride-matching-hld.md), and [notification](notification-system-hld.md) HLDs — now shipping typeahead over hashtags, users, and captions across the Pixie photo-sharing app).

Every phase states four things: **(a)** what we want at this scale, **(b)** the simplest correct design, **(c)** why it works for the current size, **(d)** the *single thing that breaks* and forces us to move to the next phase. Each phase has a Mermaid diagram of the architecture for that phase; where later abstract sections (§7–§16) formalize a decision, the Phase where it was born is cited.

The **kernel that survives every phase** — the read contract, `suggest(prefix, ctx) -> top_K[]`, and the property "the server never ranks a subtree at query time" — is set in Phase 1 and never changes. Only the *implementation under it* changes.

### Phase map — one glance

| Phase | Scale | Queries/day | Peak QPS | What we add | What breaks next |
| --- | --- | --- | --- | --- | --- |
| **1 · Beta** | 1 city, 10K DAU, hashtag-only | ~10K | ~30 | Postgres `LIKE 'prefix%'` + `popularity` index | Every keystroke hits the DB; hot prefixes (`a`, `re`) melt the primary |
| **2 · Growth** | 1M DAU, hashtags + users | ~10M | ~1K | In-memory trie w/ **precomputed top-K per node** + client **debounce** + hourly log-driven rebuild | Single node RAM/CPU cap; no HA; typos miss; nothing minutes-fresh |
| **3 · Scale-out** | 100M DAU, multi-region, 8 languages | ~1B | ~100K | **FST + build-and-swap** immutable snapshots, **replicated** serving fleet, **edge cache** of hot prefixes, fuzzy (deletion-neighborhood), personalization via **candidate-gen + re-rank** | Viral hashtags miss (hours-stale build); safety incidents; CJK segmentation; regional spikes |
| **4 · Global** | 1B DAU, 40+ languages, viral moments | ~10B | ~1M | **Trending overlay** (Count-Min + decay), **safety** classifier + suppression, **CJK/Thai segmentation**, per-region snapshot fleets w/ regional trending, PID-limited climb, shadow + canary + rollback | (Same shape; only knobs — payload, personalization depth, safety bar, freshness weight — differ per product) |

Each phase's design is a valid answer *at that scale*. Naming the trigger that forces the next move is the staff signal.

---

### Phase 1 — Beta: 10K queries/day, one city, one box

**What we want.** A tiny Pixie beta — 10K daily-active users in one city, and a search box that suggests **hashtags** as they type (users and captions come later). Product asks for "just make it work."

**Simplest correct design.** A Postgres table `hashtag(tag TEXT PRIMARY KEY, popularity INT)`, one B-tree on `tag`, and per keystroke:

```sql
SELECT tag
FROM hashtag
WHERE tag LIKE 're%'
ORDER BY popularity DESC
LIMIT 10;
```

That's it. Popularity is updated by a nightly cron aggregating `search_log`. The web app calls `/suggest?q=re` on every keystroke; the API layer forwards to Postgres.

```mermaid
flowchart LR
  U["User keystroke r-e"] --> W["Pixie web app"]
  W -->|"GET /suggest?q=re"| A["API server (single instance)"]
  A -->|"LIKE 're%' ORDER BY popularity DESC LIMIT 10"| DB[("Postgres (hashtag table, B-tree on tag)")]
  DB -->|"top 10 hashtags"| A
  A -->|"JSON"| W
  W -->|"render dropdown"| U
  L["search_log (append)"] -.->|"nightly cron: recount popularity"| DB
```

**Why this works at 10K queries/day.**

- ~30 peak QPS is nothing for a modern Postgres; a B-tree `LIKE 'prefix%'` uses the index (the `%` is at the end).
- 10K hashtags easily fit in a single table with room for many years of growth.
- One instance, one DB, one deploy — a two-day feature by one engineer. No pipeline, no cache, no build.
- Popularity from a nightly cron is fine — trending isn't a product asked-for yet.

**What breaks next.** Two things break the moment the app grows:

1. **Every keystroke is a DB query.** At 1M DAU × 4 keystrokes per search × 5 searches/day, you're at ~200 QPS peak — Postgres can still cope, but every `LIKE` on a large-ish prefix scans an index range proportional to the number of matches. Short prefixes (`a`, `re`, `new`) each match hundreds of thousands of rows; even with `LIMIT 10`, you burn cache and CPU.
2. **No behavioral ranking, no typo tolerance, no freshness.** Product now asks for "why doesn't `redd` suggest `reddit`?" and "`el` should suggest `elon` when everyone is searching him this hour." Neither is expressible in this design.

You need to (a) move the answer out of the DB and into RAM, (b) make popularity *baked into* the data structure rather than sorted-per-request, and (c) build a rebuild pipeline that can absorb log volume.

---

### Phase 2 — Growth: 1M DAU, ~1K peak QPS, one server holds it all

**What we want.** Pixie is now a real product — 1M DAU across 3 cities, hashtags **+ usernames**, ranked so `re` suggests `reddit, redis, redemption` in that order (popularity), and everything typed autocompletes in **under 100 ms** end-to-end.

**Simplest correct design.** Three additions, all still on one process:

1. **A client debounce (~50 ms).** The web app only fires `/suggest` if the user pauses. This alone cuts QPS by ~3×, and it lands in the [§7 latency budget](#7-the-latency-budget--why-everything-is-precomputed-beat-8) as the largest single lever.
2. **An in-memory trie with precomputed top-K per node** (Option B — see [§8](#8-the-index--triefst-with-precomputed-top-k-beat-7)). The server holds *the answer for every prefix* on the node itself — no subtree scan at read time. A lookup is "walk to the node, return its list": O(prefix length).
3. **An hourly offline rebuild** from `search_log` — a small script that aggregates counts and recompiles the trie. It writes a new file; the process reloads on SIGHUP.

```mermaid
flowchart TB
  subgraph WEB["Client (Pixie web app)"]
    U1["Keystroke stream"] --> DB1["Debounce ~50ms"]
  end
  DB1 -->|"/suggest?q=re"| S["Suggest server (single instance, ~8 GB RAM)"]
  subgraph MEM["Serving process (in-memory)"]
    T["Trie root -> ... -> node for 're'"]
    K["node.top_K = reddit, redis, redemption, ..."]
    T --- K
  end
  S -.->|"walk O(len prefix)"| T
  T -->|"return stored top_K"| S
  S -->|"JSON"| U1
  L2["search_log (append-only file / Kafka topic)"] -->|"hourly aggregate + rebuild"| B["Rebuild job (offline)"]
  B -->|"trie.snapshot v42 (~1 GB)"| S
```

**Why this works at 1M DAU / ~1K peak QPS.**

- The precomputed top-K makes reads O(prefix length) — a few microseconds per lookup. The debounce chops QPS by 3–4×. One process comfortably serves the fleet.
- The rebuild runs offline every hour, so the serving path has zero DB touches. A rebuild reads yesterday's logs, produces a new snapshot file, and the process hot-swaps it. Roughly the [§9 build-and-swap](#9-build-offline-serve-read-only-swap-atomically-beat-8) shape, in its youngest form.
- Ranking is *baked in* — the top-K at each node is already sorted by popularity, so we never sort at read time. This is exactly the "ranking lives at build time" principle from [§8](#8-the-index--triefst-with-precomputed-top-k-beat-7).
- A single server ~8 GB RAM easily holds a few million hashtags + a million usernames as a pointer-per-node trie.

**What breaks next.** Three problems appear at once as we cross 10M DAU:

1. **One server is not enough** — RAM ceiling (as the vocabulary grows toward tens of millions) and QPS ceiling (~10K+ at peak), and one process is a single point of failure. Restart = outage.
2. **Typos miss.** `recieve` never finds `receive`; `elno` never finds `elon`. Product tells you 3% of searches produce zero results.
3. **Trending is invisible.** A hashtag going viral at 9pm doesn't show up until the 10pm rebuild. On election night, that's a product-defining miss.
4. **The pointer trie wastes memory.** A 20 M-term vocabulary as pointer-per-node blows past a comfortable RAM budget when top-K payloads are duplicated at every ancestor node.

Now the design is forced to (a) compile the vocabulary into an **FST** so a low-GB snapshot fits every node's RAM, (b) **replicate** the snapshot across a fleet with **edge cache** for hot prefixes, (c) add **fuzzy matching**, (d) add a **trending overlay**, (e) add **personalization** for the users who bookmark heavily.

---

### Phase 3 — Scale-out: 100M DAU, ~100K peak QPS, multi-region, personalized

**What we want.** Pixie has 100M DAU across two regions (US, EU), 8 languages, and content ranges over hashtags + users + saved captions. Product wants (a) 100 ms perceived even at the edge, (b) typo tolerance, (c) personalization ("a Jakarta user typing `ja` sees `jakarta` first"), (d) at least a first cut at freshness.

**The moves stack.** Each move is a direct fix for a Phase-2 break; the whole design is still the Phase-1 kernel — "walk to the node, return precomputed top-K" — with implementations swapped underneath.

| Symptom (Phase 2) | Move | Section that owns it |
| --- | --- | --- |
| Pointer trie fat in RAM; index needs to fit on every node | Compile to **FST** (Finite State Transducer) → low-GB snapshot | §8 |
| Single-node QPS + HA + tail latency | **Build-and-swap** immutable versioned snapshots + **replicate** on serving fleet | §9 |
| Hot short prefixes hammer serving nodes | **Edge cache** hot prefixes (short TTL, shared globally) | §7 + §13 |
| Typos miss | **Deletion neighborhood** (SymSpell) for distance-1, edit-distance automaton for distance-2 | §11 |
| Can't precompute per-user top-K | **Candidate generation (FST global top-N) + per-request re-rank** (context features) | §10 |
| Rebuild lag misses fast movers | **Streaming decayed counter** (Count-Min sketch, F11) blended at query time (first cut — expanded in Phase 4) | §12 |
| Personalization defeats edge cache | Cache the **global candidate set**; personalize *after* the cache | §10 + §16.1 |

The five-step read path that ships:

```text
1. Client debounce (~50 ms, unchanged from Phase 2)
2. Edge POP: check hot-prefix cache. HIT? return.  MISS? fall through.
3. Serving node: FST walk to node -> precomputed global top-N (cheap, deterministic).
4. Fuzzy lane (if input looks misspelled): deletion-neighborhood lookup adds candidates.
5. Re-rank: (user_features, session, locale) -> top_K -> JSON.
```

```mermaid
flowchart TB
  U2["Keystroke (debounced ~50ms)"] --> EDGE["Edge POP + hot-prefix cache"]
  EDGE -->|"cache HIT (short prefixes: a, re, new)"| U2
  EDGE -->|"MISS"| N1

  subgraph FLEET["Regional serving fleet (US-EAST / EU-WEST, N replicas)"]
    N1["Serving node (FST v42 mmap-loaded, ~2 GB)"]
    N2["Serving node (FST v42)"]
    N3["Serving node (FST v42)"]
  end

  N1 -->|"walk FST, return global top-N (a few hundred)"| CG["Candidate generation"]
  CG --> FZ["Fuzzy lane (deletion-neighborhood / edit-distance-1)"]
  FZ --> RR["Re-rank (user, session, locale, small fast model)"]
  RR -->|"personalized top-K"| U2

  LOGS["Query logs (Kafka)"] --> BUILD["Offline build job"]
  BUILD -->|"aggregate + compile FST + top-K"| SNAP["Immutable snapshot v42 (versioned artifact store)"]
  SNAP -.->|"pull + atomic swap v41 -> v42"| N1
  SNAP -.->|"pull + atomic swap v41 -> v42"| N2
  SNAP -.->|"pull + atomic swap v41 -> v42"| N3
  LOGS --> TREND["Streaming counter (Count-Min + decay)"]
  TREND -.->|"trending overlay (per term)"| RR
```

**Why this works at 100M DAU / ~100K peak QPS.**

- The FST holds ~50M terms in ~2 GB — replicable on every serving node, no scatter-gather. Reads are RAM-only and single-digit ms.
- Edge cache absorbs the "everybody types `a`" pathological case — one cached response serves millions of users. Hot-prefix overload becomes a nothing-burger (see [§15.2](#152-hot-prefix-overload)).
- Build-and-swap makes **new versions safe**: canary a few serving nodes on `v43`, watch the eval metrics, then flip the rest. A bad build never poisons users because a serving node only flips its pointer after it fully loads and validates the snapshot ([§9](#9-build-offline-serve-read-only-swap-atomically-beat-8), [§15.1](#151-bad-index-build-published)).
- The FST is *global*; personalization is the last stage, so the cache-friendly global layer stays cache-friendly. Personalization runs on ~200 candidates, not the whole vocabulary — the "candidate-gen + re-rank" shape from B16.
- The trending overlay is a small numerical blend at re-rank time — no rebuild required. First cut works; Phase 4 hardens it.

**What breaks next.** At planet scale, three qualitatively new failures appear:

1. **Regional viral spikes.** A K-pop group trends in Korea in seconds; the *global* trending signal is diluted and slow to react. You need **regional trending**.
2. **Abuse and safety.** Trending amplifies whatever spikes — including bot-amplified slurs. A single unsafe suggestion at the top slot on a hot prefix is a front-page incident.
3. **Multilingual segmentation.** Chinese/Japanese/Thai have no spaces — "prefix" is not a byte prefix. Byte-level FST returns nonsense unless you segment first.
4. **Snapshot distribution latency.** A 2 GB snapshot × 5,000 serving nodes × 5 regions is a lot of bytes on every build — the naive pull-from-object-store becomes a bandwidth peak.
5. **Personalization at planet scale.** The re-rank model needs per-user features fetched in ~1 ms; a global feature store won't hit that budget from Korea to Iowa.

Now the design must go global — regionally isolated serving fleets, per-region trending, safety layered at build + trending + top-slot, and multilingual awareness threaded through tokenization and the FST.

---

### Phase 4 — Global: 1B DAU, ~1M peak QPS, 40+ languages, viral moments

**What we want.** Pixie is planetary — 1B DAU, 40+ languages, viral moments per hour, and a public brand at risk if the top suggestion for `im` under a breaking story is offensive. Product's non-negotiables: fail-open, minutes-fresh trending, safe, regionally responsive.

**The engineering that ships production.** Every row below is a direct answer to the Phase-3 breakages; each links to the §-section that owns it.

| Symptom (Phase 3) | Move | Section that owns it |
| --- | --- | --- |
| Global trending dilutes regional spikes | **Per-region trending overlay** (Count-Min sketch per region) blended at re-rank | §12, §13 |
| Bot-amplified spikes surface unsafe terms | **PID-limited climb** on trending + **abuse filter** on the counter | §12, §15.3 |
| Unsafe top slots on trending hot prefixes | **Safety classifier + suppression list** at build + on trending + on top slot | §15.5 |
| CJK/Thai bytes-are-not-prefixes | **Language-aware tokenizer + per-language FST**; segmentation before FST walk | §2 (multilingual clarifier), §8 (per-language index) |
| 2 GB × fleet × regions on every build | Distribute via **BitTorrent-style or peer-pull** + per-region artifact mirror | §9 (build pipeline) |
| Per-user features across the globe | **Local feature store per region** (recent queries, session); global user profile fetched only if needed | §10 |
| One bad build is a global incident | **Shadow + canary + auto-rollback** on eval metrics | §14.v3, §15.1 |
| Half a personalization tier degrades | Graceful degradation: **drop trending -> drop fuzzy -> drop personalization -> global top-K** | §13, §15.4 |
| Snapshot delta cost | **Delta snapshots** (v42 -> v43 diff, not full 2 GB) for incremental publishes | §9 |

The multi-region serving diagram (the shape §5 abstracts):

```mermaid
flowchart TB
  U3["Global users (1B DAU)"] --> CDN["Global CDN / Edge POPs (cache hot-prefix responses)"]

  CDN --> FUS
  CDN --> FEU
  CDN --> FAP

  subgraph USREG["US region"]
    FUS["Serving fleet (FST v42, per-language shards)"]
    TUS["Trending counter (US only)"]
    PRUS["Re-rank + user features (US local)"]
    FUS --> PRUS
    TUS -.->|"blend"| PRUS
  end

  subgraph EUREG["EU region"]
    FEU["Serving fleet (FST v42, per-language shards)"]
    TEU["Trending counter (EU only)"]
    PREU["Re-rank + user features (EU local)"]
    FEU --> PREU
    TEU -.->|"blend"| PREU
  end

  subgraph APREG["APAC region"]
    FAP["Serving fleet (FST v42, per-language shards)"]
    TAP["Trending counter (APAC only)"]
    PRAP["Re-rank + user features (APAC local)"]
    FAP --> PRAP
    TAP -.->|"blend"| PRAP
  end

  BUILD2["Global offline build pipeline (query logs -> FST + top-K)"] --> ART["Versioned artifact store"]
  ART -.->|"peer-pull v43"| FUS
  ART -.->|"peer-pull v43"| FEU
  ART -.->|"peer-pull v43"| FAP

  SAFE["Safety pipeline (classifier + suppression list + human review of top slots)"]
  SAFE -.->|"filter at build"| BUILD2
  SAFE -.->|"filter on trending path"| TUS
  SAFE -.->|"filter on trending path"| TEU
  SAFE -.->|"filter on trending path"| TAP

  PRUS -->|"personalized top-K"| U3
  PREU -->|"personalized top-K"| U3
  PRAP -->|"personalized top-K"| U3
```

**Why this works at 1B DAU / ~1M peak QPS.**

- **Region isolation.** A regional outage (bad build, provider degradation) contains blast radius to that region; the other regions serve normally. This is the same containment discipline as [multi-region-and-disaster-recovery](../multi-region-and-disaster-recovery.md) — an autocomplete-shaped version of active-active with regional trending as the local state.
- **Trending is per-region.** Korea's viral K-pop hashtag surfaces in Korea within ~30 s without contaminating US rankings. Because the counter is a decayed Count-Min sketch (F11) and *not* durable per-term rows, the memory cost is O(sketch size) not O(#terms).
- **Safety is layered.** Suppression at build time removes known-bad terms from the FST. Suppression on the trending path prevents *new* bad terms from surfacing. A separate top-slot human-review layer catches the "front page" cases. Each layer fails-open to the next weaker level.
- **Multilingual is a per-language FST.** Rather than one global byte FST, each language has its own FST + top-K, plus a tokenizer that turns Chinese/Japanese/Thai byte streams into token boundaries the FST walks. The per-language shard is picked by request locale.
- **Delta snapshots** cut bandwidth: an FST diff between `v42` and `v43` is typically ~2–5% of the full artifact size, so hourly publishes don't crush the network. Peer-pull inside a region means the artifact store isn't the bottleneck.
- **Graceful degradation** means every "smart" layer can fall away under stress and leave a working box. That is exactly the [§13 consistency-model](#13-consistency-model--per-subsystem) table's fail-open row for every subsystem.

**What breaks next (the fifth phase, out of scope for this note).** At Google-of-Google scale, the frontier moves to: **learned rankers on the serving path** (small neural models that dominate the tiny re-rank budget), **on-device personalization** (some personalization runs client-side so the global cache is not defeated at all), and **structured/entity-aware suggestions** (a Maps typeahead is really a geo-ranked entity lookup, not a term lookup). These are knob-turns on the Phase-4 shape, not a new shape.

---

### Carrying it forward

The whole progression compresses into one arrow-picture:

```text
Phase 1: 10K/day        Postgres  LIKE 'prefix%'  +  popularity B-tree
                              |
                              v  (hot prefixes melt the DB)
Phase 2: 1M DAU         In-memory trie  +  precomputed top-K  +  hourly rebuild  +  client debounce
                              |
                              v  (1 node is not enough; typos miss; trending invisible)
Phase 3: 100M DAU       FST + build-and-swap + replicated fleet + edge cache
                        + candidate-gen/re-rank + fuzzy + first-cut trending
                              |
                              v  (regional spikes; abuse; multilingual; snapshot cost)
Phase 4: 1B DAU         Per-region serving + per-region trending + safety layered
                        + per-language FST + delta snapshots + graceful degradation
```

And three principles that survive every transition — carry them into §7–§16:

1. **The read contract never changes.** `suggest(prefix, ctx) -> top_K[]` in <100 ms, and *the server never ranks a subtree*. Every phase respects it; only the implementation moves.
2. **The index is disposable, immutable, and versioned.** Every failure mode ([§15](#15-failure-modes--with-recovery-beat-10)) is answered by "roll back the pointer to the previous snapshot" or "re-pull from the artifact store." No repair-in-place.
3. **Every smart layer is a graceful-degradation off-ramp.** Trending, fuzzy, personalization can each disappear under stress and leave a working search box. That is the fail-open discipline all of §13 hangs on.

Sections 4–17 are the deep dives on the mechanisms this walkthrough introduced. Read them with the Phase in mind where each mechanism was born — the abstraction will feel familiar because you already lived through why it exists.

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

> **Bridge from §3.5.** The budget below is the formal version of the constraint that killed Phase 1: at ~30 QPS a `LIKE` query is fine, but the *single-digit ms server budget* below is why Phase 2 pushed the answer into RAM and Phase 3 pushed it further to the edge. Every subsequent design decision is downstream of this waterfall.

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

> **Bridge from §3.5.** This section formalizes the data-structure choice you first met in Phase 2 (pointer trie + precomputed top-K, "walk to node, return list") and Phase 3 (same shape, compiled to an FST so the artifact fits every replica's RAM). The **Option A vs Option B** dichotomy below is why Phase 1's `LIKE ... ORDER BY popularity` cannot survive Phase 2's QPS.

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

> **Bridge from §3.5.** Phase 2 introduced the rebuild as an hourly cron writing a file; Phase 3 formalized it as **versioned immutable snapshots** distributed to a replicated fleet; Phase 4 added **delta snapshots + peer-pull** so a 2 GB artifact × thousands of nodes × N regions doesn't crush the network on every hourly publish. This section is the abstract shape those three phases converged on.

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

> **Bridge from §3.5.** Phase 3 is where personalization *first shows up* — because "a Jakarta user typing `ja` sees `jakarta` first" is not expressible if you rebuild-per-user (impossible) and not expressible if you rank at read time (blows the ~5 ms budget from §7). Candidate-gen + re-rank is the two-stage answer that keeps the FST *global* (so it stays cacheable and small) and pushes personalization to a tiny second stage over ~200 candidates.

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

> **Bridge from §3.5.** Typo tolerance is the Phase-3 addition that closes the "3% of searches return zero results" gap you hit in Phase 2. The three strategies below are the practical menu; a production stack layers them (exact-prefix -> distance-1 -> distance-2 -> n-gram) and short-circuits as soon as enough good results appear.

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

> **Bridge from §3.5.** Phase 2's hourly rebuild left trending invisible until the next build; Phase 3 added a first-cut global overlay; Phase 4 made it **per-region** so a Korean K-pop spike surfaces in Korea in ~30 s without contaminating US rankings. The abuse and safety notes below are exactly the incidents Phase 4's PID-limited climb + safety layer were designed to survive.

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

> **Bridge from §3.5.** This playbook is the same journey compressed into version bumps: `v0` is Phase 1, `v1`–`v2` is Phase 2 -> Phase 3, `v3`–`v5` are the three Phase-3 modern-skin additions, and `v6` is the Phase-4 planet-scale hardening. Read them as retrospective version tags on the walkthrough you already lived through.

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

- **F12 in this repo — the engine**: [Inverted Index & Trie](../foundations/inverted-index-staff-interview-prep.md), Beat 16 (trie/FST, precomputed top-K, ranking by behavior, "what a trie doesn't solve") and the [DSA trie note](../../dsa/trie-staff-interview-prep-go.md). This note is the *system* around them.
- Finite State Transducers for autocomplete: Lucene's FST / the "Index 1,600,000,000 Keys with Automata and Rust" (BurntSushi) write-up.
- SymSpell (Wolf Garbe) — deletion-neighborhood spelling correction; and Levenshtein automata (Schulz & Mihov) for FST fuzzy matching.
- Count-Min sketch (Cormode & Muthukrishnan) — bounded-memory streaming frequency, for trending (F11).
- Engineering blogs: Twitter typeahead, Etsy / e-commerce search suggestions, Elasticsearch "search-as-you-type" / completion suggester.
- Foundations in this repo: [F8 caching](../foundations/caching-and-read-scaling-hld.md) (edge cache, hot keys), [F11 sketches](../data-structures-for-scale/index.md) (Count-Min for trending), [read-heavy-feeds-hld](read-heavy-feeds-hld.md) ("ranking is a read-time overlay" parallel).
