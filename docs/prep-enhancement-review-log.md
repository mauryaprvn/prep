# Prep Enhancement Review Log

Tracking ledger for the "progressive-learning enhancement" pass over `prep/markdown/**/*.md`. One row per file touched. Update after every reviewer round and after every owner directive.

## How to read this page

- **One file per run.** Each session picks one random `.md`, layers it (Phase 1 → 4 running example, diagrams, transitions), commits to a Claude branch, and notifies the owner.
- **Review state machine.** `drafted → posted-for-review → comments-received → revised → approved → merged`.
- **Reviewer rounds.** Append each round under the file's row instead of overwriting. Keeps a paper trail of what changed and why.
- **Owner directives override reviewer suggestions.** If they conflict, log both and follow the owner.

## Editing protocol

1. Pick one file at random from `prep/markdown/**/*.md` that is not already `approved` or `in-progress`.
2. Add or update a row in the Files Processed table below before starting edits.
3. Make edits on branch `claude/serene-pasteur-7n3e6n` (or the branch named in the session prompt).
4. Push, then PushNotification the owner with the branch + file.
5. Wait for review. When comments arrive, append a Round entry under that file's section.
6. Apply the agreed changes, push, update state, repeat until `approved`.

## Files Processed

| # | File | State | Branch | Last updated | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | `markdown/system-design/distributed-rate-limiter-hld.md` | merged | `claude/serene-pasteur-7n3e6n` → `main` | 2026-06-26 | PR #185 merged (squash). Open questions still pending owner decision — see Round 1 below |
| 2 | `markdown/system-design/05-scaling-data/02-partitioning-and-sharding.md` | revised | `claude/laughing-ramanujan-ekejut` | 2026-06-26 | Round 1 comment from owner: Phase 2 diagram not rendering. Fixed: quoted all Mermaid labels, repaired Phase 4 `USE` node/subgraph collision, replaced unicode `×` with ASCII. New patterns promoted to standing list. See per-file thread |
| 3 | `markdown/system-design/object-storage-hld.md` | merged | `claude/laughing-ramanujan-gyj2g9` → `main` | 2026-06-27 | PR #188 merged. New §3.5 Progressive Walkthrough (Pixie photo storage, 4 phases: 10K → 10M → 1B → 100B photos). Standing Mermaid patterns applied pre-emptively: every node + edge label quoted, ASCII-only inside diagrams, no node/subgraph id collisions (renamed Phase 3 subgraph `Place` → `FLEET` after first draft caught the same hazard as the partitioning file). Bridges added into §6, §7, §8, §9. Owner merged without inline comments — open questions still pending |
| 4 | `markdown/system-design/ride-matching-hld.md` | posted-for-review | `claude/laughing-ramanujan-bnrmw4` | 2026-06-29 | New §3.5 Progressive Walkthrough (Pixie Rides — same fictional company as the rate-limiter and object-storage files, now launching a rideshare product). 4 phases: 1 city / 1K drivers → 20 cities / 100K → 200 cities / 1M → 10K cities / 5M. Bridges added into §4, §5, §6, §9, §10, §11. Standing Mermaid patterns applied pre-emptively: all node + edge labels quoted, ASCII-only inside diagrams (`->` not `→`, `x3` not `×3`, `--` not em-dash), no node/subgraph id collisions (US_EAST/US_WEST/EU subgraphs disambiguated from inner node ids like DISCO_E/DISCO_W). Adopts Pixie as the cross-file universe — partial answer to open follow-up #1 |
| 5 | `markdown/system-design/10-problems/10-notification-system.md` | in-progress | `claude/laughing-ramanujan-s0cj0n` | 2026-06-28 | New §3.5 Progressive Walkthrough (Pixie notifications, 4 phases: 10K users / 1 channel → 1M / multi-channel → 100M / dedup+priority lanes → 1B / multi-region + provider failover). Pixie reused as the running example (extending the answer to follow-up #1). Standing Mermaid patterns applied pre-emptively. Bridges added into §8, §9, §11, §13 |
| 6 | `markdown/system-design/10-problems/02-read-heavy-feeds.md` | posted-for-review | `claude/laughing-ramanujan-pkz6ip` | 2026-06-30 | New §3.5 Progressive Walkthrough (**Pixie Feeds** — same Pixie universe as the prior four HLDs, now layering a home feed on top of Pixie photo-sharing). 4 phases: 10K users / sparse / pull from one Postgres → 1M / uniform / fanout + timeline cache → 100M / power-law / hybrid push-pull + active-only fanout + celeb cache → 1B / multi-region + ranking overlay + visibility-on-read + cursor pagination. Bridges added into §6, §7, §8, §10, §11. Standing Mermaid patterns applied pre-emptively: every node + edge label quoted, ASCII-only inside diagrams (`->`, `--`, no `∩` / `→` / `×` / em-dash / `\n` — line breaks normalized to ` -- ` separator to match the object-storage and ride-matching convention), no node/subgraph id collisions (Phase 4 subgraphs `TRUTH`, `USE_REGION`, `EU_REGION`, `AP_REGION` deliberately distinct from inner node ids like `PSU`/`FSU`; Phase 3 subgraphs `WRITE`/`READ` don't collide with any node id) |
| 7 | `markdown/system-design/10-problems/06-search-autocomplete.md` | posted-for-review | `claude/laughing-ramanujan-nsqx6q` | 2026-07-01 | New §3.5 Progressive Walkthrough (**Pixie Search** — extending the Pixie universe: photo-sharing → Rides → Notifications → Search box). 4 phases: 10K users / 100K terms / 50 rps → 10M / 1M terms / 20K rps → 100M / 10M terms / 200K rps → 1B / 100M terms / 2M rps. Standing Mermaid patterns applied pre-emptively (quoted labels, ASCII-only, disambiguated regional subgraph ids `USE_R/USW_R/EU_R/AP_R` vs inner node ids `SUG_USE/SUG_USW/SUG_EU/SUG_AP`). Bridges added into §7, §8, §9, §10, §11, §12, §13 |
| 8 | `markdown/system-design/redis-distributed-systems-hld.md` | merged | `claude/laughing-ramanujan-hw6yi9` → `main` | 2026-09-02 | PR #204 merged. New `## Progressive Walkthrough — From 1K Users to 200M` inserted between `## What Redis Is Good At` and `## Staff-Level Requirements`. Running example is **Pixie Chat** — same Pixie universe used across the rate-limiter, object-storage, ride-matching, and notification-system files, now launching a group-chat product. Four phases: **1K users / 50 RPS** → **100K / 5K** → **10M / 100K** → **200M / 5M multi-region**. Bridges added into `## Sharding`, `## Replication`, `## Hot Keys`, `## Multi-Region Redis`, `## Rate Limiter Pattern`, `## Memory Management`. Standing Mermaid patterns applied pre-emptively (labels quoted, ASCII-only, no id collisions). Cross-links added to `distributed-rate-limiter-hld.md` and `data-structures-for-scale/consistent-hashing.md`. Owner merged without inline comments — five open questions still pending |

## Per-file Review Threads

### `markdown/system-design/distributed-rate-limiter-hld.md`

**Improvements made (Round 1, 2026-06-26):**
- Inserted a new "Progressive Walkthrough — From 1 Server to 1M RPS" section between *Staff-Level Assumptions* and *Core Entities*. Four labeled phases using a single running example (Pixie photo-sharing API) — 1K → 100K → 10M → 100M users.
- Each phase states: (a) what we want, (b) the simplest correct solution, (c) what breaks at the next scale step, (d) a Mermaid diagram showing the architecture for that phase.
- Phase 2 includes the conceptual Redis Lua script so the atomicity claim is visible, not hand-waved.
- Added a four-phase summary table up front so a reader can locate themselves before diving in.
- Wrote one-sentence bridges into *Recommended Architecture*, *Algorithm Choices*, *Policy Composition*, *Hot Keys*, *Consistency Model* — each ties the next section back to a phase the reader just lived through.
- Added a final "Mental Models To Carry Away" block (three compressed pictures) before *Common Pitfalls*.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding.

**Open questions for reviewer:**
- Is Pixie the right running example, or should we reuse a more interview-canonical product (e.g., a stand-in for Stripe / Twitter)?
- Should Phase 4's diagram replace the existing static SVG, or sit alongside it?
- Mermaid renders inline in GitHub but not in the PDF export pipeline — confirm whether to also commit static SVG fallbacks for the four new diagrams under `assets/distributed-rate-limiter-hld/`.

**Round 1 comments received:** Owner accepted without inline comments and asked for merge directly (2026-06-26).

**Round 2 changes:** _(none required for merge)_

**Final approval:** Merged via PR #185 (squash) into `main` on 2026-06-26. Open questions above remain pending — answer them on the next file's first pass and backfill any retroactive edits here if a decision contradicts what shipped.

### `markdown/system-design/05-scaling-data/02-partitioning-and-sharding.md`

**Improvements made (Round 1, 2026-06-26):**
- Inserted a new "§1.5 Progressive Walkthrough — From 1 Node to 100M Customers" section between *§1 Why One Node Stops Being Enough* and *§2 Partition vs Shard*. Four labeled phases using a single running example (Acme Orders e-commerce backend) — 1 K → 100 K → 10 M → 100 M customers.
- Each phase states: (a) what we want, (b) the simplest correct solution, (c) what breaks at the next scale step, (d) a Mermaid diagram showing the architecture for that phase.
- Phase 2 includes a decision table (partition key, strategy, shard count, routing) so the trade-offs are visible up front.
- Phase 3 stacks four moves explicitly — composite key, GSI, salting, per-shard replication — and shows them as one zoomed Mermaid view.
- Added a four-phase summary table at the top of §1.5 so a reader can locate themselves before diving in.
- Wrote one-sentence bridges into *§3 Hash vs Range*, *§5 Single-Shard vs Scatter-Gather*, *§6 Hot Partitions*, *§8 Resharding*, *§10 Local vs Global Indexes* — each ties the next abstract section back to the phase the reader just lived through.
- Added a "§10.5 Mental Models to Carry Away" block (three compressed pictures: per-shard storage engines, single-shard-vs-scatter-gather decision tree, dual-write-backfill-validate-cutover migration shape) before *§11 Closing*.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding.

**Open questions for reviewer:**
- Is "Acme Orders" the right running example, or should we standardize on Pixie (used in distributed-rate-limiter) so the prep folder feels like one consistent universe? (Open follow-up #1 from prior round.)
- The four new Mermaid diagrams render inline on GitHub. Should we also commit static SVG twins under `assets/partitioning-and-sharding/` for the PDF export pipeline, as raised in Round 1 of the rate-limiter file? (Open follow-up #2.)
- §10.5 introduces a third numbering style (§10.5 rather than a fresh §11) to slot before the existing Closing. Acceptable, or rename §11 → §12 and call this §11?
- Phase 4's regional partitioning paragraph touches multi-region in a sentence — should it cross-link more aggressively to `multi-region-and-disaster-recovery.md`, or stay terse to avoid duplicating that note?

**Round 1 comments received:**
- Owner (2026-06-26): "Phase 2 — Medium Scale is not rendering."

**Round 1 fixes (2026-06-26):**
- Root cause: Phase 2 Mermaid edge label `|hash(customer_id)% 16|` contained unquoted parentheses; Mermaid's flowchart parser reads `(` as the start of a node shape inside an edge label and fails the whole diagram. Replaced with the quoted form `|"hash(customer_id) % 16"|` and quoted all sibling node labels too.
- Defensive sweep: applied the same quoted-label treatment to Phase 3's diagram (cylinder nodes and edge labels) and renamed Phase 4's `Shard 3 (zoom)` subgraph title to drop parens.
- Phase 4 had a second latent bug: a node `USE[us-east cluster]` and a `subgraph USE` shared the same id, making the subgraph wrap the node ambiguously. Removed the standalone node and let the subgraph itself be USE with a quoted title `["us-east cluster"]`. Also replaced the unicode `×3` with ASCII `x3` to avoid any font-rendering surprises in the inline preview.

**Standing pattern to apply on future files:** Always quote Mermaid node labels (`X["label"]`) and edge labels (`-->|"label"|`) when they contain any of `( ) % , : ; / -` — even when the current renderer tolerates it, the next one may not. Promoted to the Standing patterns table below.

### `markdown/system-design/object-storage-hld.md`

**Improvements made (Round 1, 2026-06-27):**
- Inserted a new "§3.5 Progressive Walkthrough — From 1K Photos to 100B Photos" section between §3 Sizing and §4 Core Entities & API. Four labeled phases using a single running example (Pixie photo-sharing storage backend) — 10K photos / 1K users → 10M / 100K → 1B / 10M → 100B / 1B.
- Each phase states: (a) what we want at this scale, (b) the simplest correct design, (c) why this works for the current size, (d) the *single* thing that breaks and forces the next phase, plus a Mermaid diagram of the architecture for that phase.
- Phase 2 explicitly seeds the commit-last ordering ("bytes durable on three nodes *then* the metadata row") so §8's full version is the same idea scaled up — not a surprise.
- Phase 3 stacks four moves explicitly in a "symptom -> move -> section that proves it" table — range-sharded index, EC(10,4), Bloom filters, presigned URLs, multipart — then shows them as one zoomed Mermaid view with a numbered PUT walk-through.
- Phase 4 enumerates the engineering that turns "EC math on a slide" into actual 11 nines (declustered repair, failure-domain placement, scrubbing, fenced GC, lifecycle tiering, async cross-region) — each row links to the §9–§14 section that owns it.
- Added a four-phase summary table at the top of §3.5 so a reader can locate themselves.
- Added a "Carrying it forward" recap at the bottom of §3.5 with a three-arrow ASCII picture compressing the whole progression.
- Wrote one-sentence bridges into §6 (Two Planes), §7 (Key & Index Design), §8 (Write Path), §9 (Durability Engine) — each ties the abstract section back to the phase the reader just lived through.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding. §16 already has the Mental Models block, so no duplicate added.

**Standing patterns applied pre-emptively:**
- Every Mermaid node label and edge label quoted (`X["..."]`, `-->|"..."|`) — labels contain `(`, `)`, `,`, `:`, `/`, `-`, `%`.
- ASCII only inside diagram labels: replaced `—` (em-dash) with `--`, `→` arrows with `->`, no unicode `×` or `≤`.
- No node/subgraph identifier collisions: first draft of the Phase 3 diagram had `Place` used as both an edge target and the `subgraph Place["..."]` id — caught by re-reading against the standing list (same hazard as the partitioning file's `USE` collision). Renamed subgraph to `FLEET` and routed the byte-transfer edge to a specific inside node (`D1`).

**Open questions for reviewer:**
- Pixie is now the running example for both the rate-limiter and this file. Confirm we want to extend it to *every* HLD pass (open follow-up #1 from the prior round). Worth a top-level `prep/README` callout?
- Mermaid renders inline on GitHub but not in the PDF pipeline — same open question as the prior two files: commit static SVG twins under `assets/object-storage/` for the four new diagrams? The existing §6, §7, §8, §9, §12 already have SVG assets; the four new Phase diagrams currently only have Mermaid.
- §3.5 slots between §3 and §4. Acceptable, or rename §4 → §4 unchanged and call this §3.5 (current choice), or renumber everything from §4 onward? Current choice mirrors the §1.5/§10.5 pattern used in `partitioning-and-sharding.md`.
- Phase 4 talks about cross-region in a paragraph plus diagram — should it cross-link more aggressively to `multi-region-and-disaster-recovery.md`, or stay terse to avoid duplicating that note? (Same open question as the prior file's regional partitioning paragraph.)
- Is the `~10^-11` durability arithmetic clear enough as a one-paragraph derivation in Phase 4, or should it cross-link to a dedicated worked example?

**Round 1 comments received:** Owner merged PR #188 without inline comments (2026-06-27).

**Round 2 changes:** _(none required for merge)_

**Final approval:** Merged via PR #188 into `main` on 2026-06-27. The five open questions above remain pending; answer them on the next file's first pass and backfill any retroactive edits here if a decision contradicts what shipped (same approach as the rate-limiter file).

### `markdown/system-design/ride-matching-hld.md`

**Improvements made (Round 1, 2026-06-29):**
- Inserted a new "§3.5 Progressive Walkthrough — From One City to a Global Fleet" section between *§3 Sizing* and *§4 Geospatial Index*. Four labeled phases using a single running example (**Pixie Rides** — a deliberate extension of the Pixie universe used in `distributed-rate-limiter-hld.md` and `object-storage-hld.md`, now launching a rideshare product).
- Phase axes: cities × drivers × peak rider RPS × pings/sec. Progression: **1 city / 1K drivers / 5 req-per-min / 250 pings-per-sec** → **20 cities / 100K / 1K rps / 25K pings-per-sec** → **200 cities / 1M / 20K rps / 250K pings-per-sec** → **10K cities / 5M / 100K rps / 1.25M pings-per-sec**.
- Each phase states: (a) what we want at this scale, (b) the simplest correct design, (c) why this works for the current size, (d) the *single thing* that breaks and forces the next phase, plus a Mermaid diagram of the architecture for that phase.
- Phase 1 introduces "PostGIS + GiST + nearest-neighbor + INSERT" as the kernel that survives all the way to Phase 4 — only the implementations under it change. This makes the API/contract stability of every dispatch system visible up front.
- Phase 2 seeds the three durable shape choices: **per-city stack**, **live position in Redis (not the trip DB)**, **CAS-protected offer ledger with batch window** — so §6, §10, and §11 are recognized as the formal versions of decisions the reader has already lived.
- Phase 3 stacks six moves explicitly in a "symptom -> move -> section that proves it" table — H3 + Ringpop + Hungarian + CH/CRP + linearizable CAS + sampled snapshots. Includes a numbered five-step MATCH walkthrough so the reader can trace exactly what happens between batch-tick and offer-push.
- Phase 4 lists nine engineered responses, each linked back to the §11–§15 section that owns it, so the production-quality layer (regional isolation, sub-sharded hot cells, decline modeling, PID surge, shadow + replay + canary) is anchored before the reader meets each one in isolation.
- Added a four-phase summary table at the top of §3.5 so a reader can locate themselves before diving in.
- Added a "Carrying it forward" recap at the bottom of §3.5 with a four-arrow ASCII picture compressing the whole progression.
- Wrote one-sentence bridges into §4 (Geospatial Index), §5 (Architecture), §6 (Location Ingest), §9 (Matching Algorithm), §10 (Offer Protocol), §11 (Consistency Model) — each ties the abstract section back to the phase the reader just lived through. §17 (Mental Models) already exists and absorbs the same shape, so no duplicate added.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding.

**Standing patterns applied pre-emptively (from prior rounds):**
- Every Mermaid node label and edge label quoted (`X["..."]`, `-->|"..."|`) — labels in this file contain `(`, `)`, `,`, `:`, `/`, `-`, `=`, and `^` (in the `n^3` complexity label inside the Phase 3 diagram).
- ASCII only inside diagram labels: replaced `→` with `->`, `×3` with `x3`, `≤1` with `<=1`, em-dash with `--`, and avoided unicode subscripts/superscripts.
- No node/subgraph identifier collisions. Three regional subgraphs (`US_EAST`, `US_WEST`, `EU`) deliberately use distinct names from their inner node ids (which are suffixed `_E`, `_W`, `_EU`), so the parser never wraps a node with a subgraph of the same id (same hazard as the partitioning file's `USE` and the object-storage Phase 3 `Place` collisions caught in earlier rounds).
- Phase 3 diagram uses `n^3` in an edge label rather than `n³` to avoid font-rendering surprises in any inline previewer.

**Open questions for reviewer:**
- Pixie is now the running example across the rate-limiter, object-storage, and ride-matching files. This file makes the cross-file universe explicit ("Pixie Rides — same fictional company..."). Confirm we want this to become the standing convention for the remaining HLDs (`workflow-engine-as-a-service-hld.md`, `redis-distributed-systems-hld.md`, `caching-and-read-scaling-hld.md`, etc.). If yes, propose a one-paragraph callout in `markdown/system-design/index.md` introducing the universe (Pixie photo-sharing → Pixie Rides → maybe Pixie Pay later).
- The four new Mermaid diagrams render inline on GitHub. Should we also commit static SVG twins under `assets/ride-matching/` for the PDF export pipeline, as raised in Round 1 of the rate-limiter file? Existing assets in this folder are already SVG (architecture, hex-vs-square, location-pipeline, etc.).
- §3.5 slots between §3 and §4. Acceptable, or rename §4 → §5 onward and call this §4? Current choice mirrors the §1.5 / §3.5 / §10.5 pattern used in `partitioning-and-sharding.md` and `object-storage-hld.md`.
- Phase 4 talks about regional isolation in a paragraph + diagram. Should it cross-link more aggressively to `multi-region-and-disaster-recovery.md`, or stay terse? (Same open question as the prior two files.)
- The Phase 1 → Phase 2 transition picks "100K drivers across 20 cities" as the second step. Is that the right jump (2 orders of magnitude on drivers, 20× on cities) or should we double both axes more gradually (e.g., 2 cities / 10K drivers as a Phase 1.5)? Current choice matches the "make the breaks loud and unmissable" intent.
- The five-step MATCH walkthrough in Phase 3 anticipates §9's worked example. Acceptable foreshadowing, or does it spoil the worked example?

**Round 1 comments received:** _(awaiting review)_

**Round 1 fixes:** _(none yet)_

**Final approval:** _(pending)_

### `markdown/system-design/redis-distributed-systems-hld.md`

**Improvements made (Round 1, 2026-07-09):**
- Inserted a new `## Progressive Walkthrough — From 1K Users to 200M` section between `## What Redis Is Good At` and `## Staff-Level Requirements`. Running example is **Pixie Chat**, extending the Pixie universe from the rate-limiter, object-storage, ride-matching, and notification-system files (this is the *dependency* HLD Redis plays for each of those products — a deliberate framing).
- Phase axes: users × peak RPS. Progression: **1K / 50 RPS** → **100K / 5K** → **10M / 100K** → **200M / 5M multi-region**.
- Each phase states: (a) what we want at this scale, (b) the simplest correct Redis design, (c) why it works, (d) the *single thing* that breaks and forces the next phase, plus a Mermaid diagram of the architecture for that phase.
- Phase 1 introduces "one Redis + cache-aside + TTL" as the kernel that survives all four phases — only the surrounding structure changes.
- Phase 2 seeds two durable moves: **primary+replica with Sentinel** and the **two-cluster split** (`cache-cluster` vs `state-cluster`) — so `## Memory Management` and `### Sentinel Failover` read as formal versions of decisions the reader has already lived. Phase 2 also introduces the Lua rate-limiter as the shape that survives to Phase 4.
- Phase 3 stacks six moves in a "symptom → move → section that proves it" table: Redis Cluster with 16,384 slots, cluster-aware client with `MOVED`/`ASK`, hash tags for atomic multi-key ops, sharded counters, read-replica keys, big-key page-splitting. Includes a worked hot-key example (`counter:trending:global`) with both read-hot and write-hot fixes.
- Phase 4 enumerates seven engineered responses to Phase-3 breaks — workload-isolated clusters, home-region routing, quota leasing for exact global limits, DB-as-source-of-truth, persistence isolation on replicas, script budgets and slowlog kill switches, proxy tier for connection storms. Each row links back to the section that owns it (`## Multi-Region Redis`, `## Memory Management`, `### Mitigate Hot Global Rate Limits`, `## Persistence Story`, `## Observability`, `## Client Routing`).
- Added a four-phase summary table at the top of the walkthrough so a reader can locate themselves before diving in.
- Added a "Carrying it forward" recap at the bottom with a three-arrow ASCII picture compressing the whole progression.
- Wrote one-sentence "From the walkthrough:" bridges into `## Sharding And Hash Slots`, `## Replication`, `## Hot Keys`, `## Multi-Region Redis`, `## Rate Limiter Pattern`, `## Memory Management` — each ties the abstract section back to the phase the reader just lived through.
- Cross-linked to `distributed-rate-limiter-hld.md` (for the full rate-limiter HLD) and `data-structures-for-scale/consistent-hashing.md` (to contrast with hash-slot sharding).
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding.

**Standing patterns applied pre-emptively (from prior rounds):**
- Every Mermaid node label and edge label quoted (`X["..."]`, `-->|"..."|`) — labels contain `(`, `)`, `,`, `:`, `/`, `-`, `%`.
- ASCII only inside diagram labels: no unicode `→`, `×`, `≤`; used `->`, `x3`, plain colons.
- No node/subgraph identifier collisions. Phase 2 uses `Sentinels` as a subgraph, with `S1`/`S2`/`S3` as inner nodes — no collision with the storage cluster node ids `CachePrim`/`StatePrim`. Phase 4 uses `US`/`EU`/`AUTH` as subgraph ids with `GWU`/`GWE` and `RLU`/`RLE`/`SU`/`SE`/`CU`/`CE`/`QU`/`QE` as inner nodes — same disambiguation pattern as the ride-matching Phase 4 (US_EAST/US_WEST/EU / _E/_W/_EU).
- Phase 2 Lua script embedded as a fenced `lua` code block (not a Mermaid diagram) — parser-safe and language-tagged.

**Open questions for reviewer:**
- This file is unusual in the pass: it's a **dependency HLD** (Redis) rather than a product HLD (rate-limiter, object-storage, ride-matching, notifications). I framed Pixie Chat as "the *product* that would sit on top of this Redis stack" so the running example still fits. Confirm this framing is right, or should dependency HLDs use a different structural convention?
- Mermaid renders inline on GitHub but not in the PDF pipeline (same standing follow-up #2). The four new Phase diagrams currently only have Mermaid. Commit static SVG twins under `assets/redis-distributed-systems/phase-{1..4}.svg`?
- Phase 3 introduces both the read-hot fix (local cache + N replica keys) and the write-hot fix (sharded counter) in one worked example. Is that too dense for one Phase, or the right level of density?
- Phase 4's "quota leasing" mention foreshadows `### Mitigate Hot Global Rate Limits` and cross-links to it. Acceptable, or does it spoil the later section?
- Adding a numerical spine (RAM, RPS, $/mo per phase) would sharpen the progression. Follow-up for a Round 2?

**Round 1 comments received:** Owner merged PR #204 without inline comments (2026-09-02).

**Round 2 changes:** _(none required for merge)_

**Final approval:** Merged via PR #204 into `main` on 2026-09-02. The five open questions above remain pending; answer them on the next file's first pass and backfill any retroactive edits here if a decision contradicts what shipped (same approach as the rate-limiter and object-storage files).

### `markdown/system-design/10-problems/10-notification-system.md`

**Improvements made (Round 1, 2026-06-28):**
- Inserted a new "§3.5 Progressive Walkthrough — From 10K Users to 1B Notifications/Day" section between §3 Sizing and §4 Core Entities. Four labeled phases using a single running example (Pixie notifications, extending the Pixie product universe from prior HLDs) — 10K users / 1 channel → 1M / multi-channel → 100M / billions of notifications + priority lanes → 1B / multi-region + provider failover.
- Each phase states: (a) what we want at this scale, (b) the simplest correct solution, (c) why it works for the current size, (d) the *single* thing that breaks and forces the next phase. Each phase has a Mermaid diagram of the architecture for that phase.
- Phase 3 includes a "symptom → move → section that proves it" table that links each Phase-3 mechanism (dedup, priority lanes, idempotency, eligibility, hygiene) back to the §-number that owns it — so the abstract sections read as deep dives on a mechanism the reader already lived through.
- Phase 3 traces a single LIKE event through the whole pipeline (eligibility, dedup, lane routing, render, idempotency check, send, receipt, hygiene) and contrasts it with a critical OTP in the same window — making the priority-lane invariant concrete.
- Phase 4 enumerates the 11 hygiene jobs that earn the production SLO, each row linked to the §-number that owns it.
- Added a four-phase summary table at the top of §3.5 (scale, what we add, what we keep, what breaks next) so a reader can locate themselves.
- Added a "Carrying it forward" recap at the bottom of §3.5 — a three-arrow ASCII picture compressing the whole progression plus three principles (decoupled producers, isolated adapters, fail-closed islands) that survive every transition.
- Wrote one-sentence bridges into §8 (Baseline Architecture), §9 (Eligibility), §11 (Dedup + Priority Lanes), §13 (Reliability) — each ties the abstract section back to the phase the reader just lived through.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding. §18 (Mental Models) was already present and is now reinforced by the §3.5 narrative, not duplicated.

**Standing patterns applied pre-emptively:**
- Every Mermaid node label and edge label quoted (`X["..."]`, `-->|"..."|`) — labels contain `(`, `)`, `,`, `:`, `/`, `-`, `%`.
- ASCII only inside diagram labels: replaced `—`, `→`, unicode arrows with `--`, `->`. Phase 4's "x3" pattern would have been `×3`; kept as plain text in the prose only.
- No node/subgraph identifier collisions: Phase 4 multi-region diagram uses `US`, `EU`, `AP` as subgraph ids and `PUS`, `PEU`, `PAP` as the per-region producer nodes — no id reuse between a node and a subgraph (same hazard as the partitioning file's `USE` collision and the object-storage file's `Place` collision).

**Open questions for reviewer:**
- Pixie is now the running example for the rate-limiter, object-storage, and notification-system HLDs. Per the standing open follow-up #1, recommend promoting this to a top-level `prep/README` callout: "Pixie photo-sharing is the canonical running example for the HLD Progressive Walkthrough sections; assume it across files unless a file overrides." Owner decision needed.
- Mermaid renders inline on GitHub but not in the PDF pipeline (still the same open follow-up #2 from prior files). The four new Phase diagrams currently only have Mermaid; the existing §7, §8, §10, §11, §13 already have SVG assets. Commit static SVG twins under `assets/notification-system-hld/phase-1.svg` … `phase-4.svg`?
- §3.5 slots between §3 and §4 — mirrors the §1.5/§3.5/§10.5 pattern used in the prior three files. Acceptable, or renumber from §4 onward?
- Phase 4's "async replication of preferences and suppression" paragraph touches multi-region briefly. Should it cross-link more aggressively to `multi-region-and-disaster-recovery.md`, or stay terse to avoid duplicating that note? (Same open question as the prior two files.)
- Phase 3's worked LIKE-event trace runs ~6 steps. Acceptable density, or factor into a numbered diagram with callouts?

**Round 1 comments received:** _(pending — awaiting owner)_

### `markdown/system-design/10-problems/02-read-heavy-feeds.md`

**Improvements made (Round 1, 2026-06-30):**
- Inserted a new "§3.5 Progressive Walkthrough — From 10K Friends to 1B Followers" section between *§3 Sizing* and *§4 Core Entities*. Four labeled phases using a single running example (**Pixie Feeds** — a deliberate extension of the Pixie universe used in `distributed-rate-limiter-hld.md`, `object-storage-hld.md`, `ride-matching-hld.md`, and `notification-system-hld.md`, now layering a home feed on top of Pixie photo-sharing).
- Phase axes: users × follower-graph shape × posts/day × derived-view complexity. Progression: **10 K users / sparse uniform / 1 K posts-per-day / pull from one Postgres** → **1 M / uniform-200-followers / 1 M posts-per-day / fanout + per-user ZSET timeline cache** → **100 M / power-law w/ 10 K celebs / 500 M posts-per-day / hybrid push-pull + active-only fanout + shared celeb cache** → **1 B / global power-law / multi-region truth + region-local caches + ranking-as-read-overlay + visibility-on-read + cursor pagination**.
- Each phase states: (a) what we want at this scale, (b) the simplest correct design, (c) why it works for the current size, (d) the *single thing* that breaks and forces the next phase, plus a Mermaid diagram of the architecture for that phase.
- Phase 1 introduces "post + follows JOIN in Postgres" as the kernel that survives all four phases — the source of truth never moves; only the derived views around it change. This is the same "API/contract stability" idea proven in ride-matching's "PostGIS + GiST + nearest-neighbor" kernel.
- Phase 2 seeds the three durable shape choices that §6–§11 formalize: **post store as truth + fanout queue + per-user timeline cache as the first derived view**, plus the at-least-once + idempotent-insert = effectively-once pattern that §9 will spell out.
- Phase 3 stacks four moves explicitly in a "symptom -> move -> section that proves it" table — hybrid fanout, celebrity post cache, active-only fanout, both-direction graph indexes (§8.4, §10, §8.5, §7.4). Includes a Beyoncé-of-Pixie write-then-read worked example so the reader can trace classifier → no-fanout → celeb-cache → reader-merge-with-visibility-check end-to-end before they meet §10's formal version.
- Phase 4 stacks four production moves with a second symptom→move table — geo-replicated truth + region-local derived caches, ranking-as-read-time-overlay, visibility-on-read against the strong-consistency island, cursor pagination on `(score, post_id)`. Each row links to the §6–§14 section that owns it. The Akiko-in-Tokyo read trace anchors the eight-step pipeline §10 formalizes.
- Added a four-phase summary table at the top of §3.5 (phase, scale, reader graph, architecture move, what breaks next) so a reader can locate themselves before diving in.
- Added a "Carrying it forward" recap at the bottom of §3.5 with a four-phase ASCII arrow picture compressing the whole progression, plus three principles (source-of-truth-vs-derived, pay-where-the-workload-is-cheap, visibility-on-read) that survive every transition.
- Wrote one-sentence bridges into §6 (Source Of Truth vs Derived Views), §7 (Key & Index Design), §8 (Fanout Decision), §10 (Read Path), §11 (Ranking) — each ties the abstract section back to the phase the reader just lived through. §16 (Mental Models) already exists and absorbs the same shape, so no duplicate added.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding.

**Standing patterns applied pre-emptively (from prior rounds):**
- Every Mermaid node label and edge label quoted (`X["..."]`, `-->|"..."|`) — labels in this file contain `(`, `)`, `,`, `:`, `/`, `-`, `=`, `{`, `}`.
- ASCII only inside diagram labels: replaced an early `∩` (set intersection) in Phase 3's `followers:{a} ∩ active` edge label with `intersect`. Replaced all `\n` line breaks inside node and edge labels with the ` -- ` separator convention used in `object-storage-hld.md` (e.g. `IDX_E["Range-sharded index -- Raft per shard, LSM engine"]`) and `ride-matching-hld.md`. No `→`, `×`, em-dash, or unicode superscripts/subscripts inside any diagram.
- No node/subgraph identifier collisions:
  - Phase 3 has subgraphs `WRITE` and `READ` and a `MERGE3` k-way-merge node spanning the two; none of `WRITE`, `READ`, `MERGE3` collide with any node id (same hazard as the partitioning file's `USE` collision and the object-storage Phase 3 `Place` collision).
  - Phase 4 has subgraphs `TRUTH`, `USE_REGION`, `EU_REGION`, `AP_REGION` deliberately distinct from inner node ids (`GPS`, `GSG`, plus the regional `PSU`/`FSU`/`TCU`/`CCU`/`RKU`, `PSE`/`FSE`/`TCE`/`CCE`/`RKE`, `PSA`/`FSA`/`TCA`/`CCA`/`RKA`). Chose `USE_REGION` over the more natural `US` precisely to keep the option open later for a node literally named `US` without renaming the subgraph (defensive against future edits).
- Mermaid edge-label content like `{user_id}` and `{me}` survives because the surrounding `"..."` quotes keep the braces from being parsed as a Mermaid node-shape opener.

**Open questions for reviewer:**
- Pixie is now the running example across **five** files (rate-limiter, object-storage, ride-matching, notification-system, and now read-heavy-feeds). This is the fifth file raising the same standing follow-up #1. Strongly recommend promoting it to a one-paragraph callout in `markdown/system-design/index.md` and `prep/README.md` so the next file's author doesn't have to keep re-asking. Owner decision needed.
- Mermaid renders inline on GitHub but not in the PDF pipeline — still the same open follow-up #2. The four new Phase diagrams currently only have Mermaid; the existing §6, §8, §10 already have SVG assets. Commit static SVG twins under `assets/read-heavy-feeds-hld/phase-1.svg` … `phase-4.svg`?
- §3.5 slots between §3 and §4 — mirrors the §1.5 / §3.5 / §10.5 pattern used in the prior four files. Acceptable, or renumber from §4 onward?
- Phase 4's geo-replication paragraph and diagram touch multi-region briefly. Should it cross-link more aggressively to `multi-region-and-disaster-recovery.md`, or stay terse to avoid duplicating that note? (Same open question as the prior three files.)
- The Phase 1 → Phase 2 transition picks "1 M users / 200 followers" as the second step (2 orders of magnitude on users + 4× on follower count). Is that the right jump, or should we add a Phase 1.5 at 100 K? Current choice matches the "make the breaks loud and unmissable" intent established in prior files.
- The Beyoncé-of-Pixie write-then-read worked example in Phase 3 anticipates the formal §10 read path. Acceptable foreshadowing, or does it spoil §10's worked example? (Same question as ride-matching's MATCH walkthrough.)
- Phase 4's Akiko-in-Tokyo eight-step read trace doubles as a preview of §10. Same foreshadowing question.

**Round 1 comments received:** _(awaiting review)_

### `markdown/system-design/10-problems/06-search-autocomplete.md`

**Improvements made (Round 1, 2026-07-01):**
- Inserted a new "§3.5 Progressive Walkthrough — From One Office To A Billion Keystrokes A Day" section between *§3 Sizing* and *§4 Core Entities*. Four labeled phases using a single running example (**Pixie Search** — a deliberate extension of the Pixie universe from `distributed-rate-limiter-hld.md`, `object-storage-hld.md`, `ride-matching-hld.md`, and `notification-system-hld.md`).
- Phase axes: users × vocab size × autocomplete rps. Progression: **10K / 100K terms / ~50 rps** → **10M / 1M / ~20K rps** → **100M / 10M / ~200K rps** → **1B / 100M / ~2M rps**.
- Each phase states: (a) what we want at this scale, (b) the simplest correct design, (c) why it works for the current size, (d) the *single thing* that breaks and forces the next phase, plus a Mermaid diagram of the architecture for that phase.
- Phase 1 anchors the kernel "walk a prefix → return a precomputed top-K in single-digit ms" as the API contract that survives all four phases — only the implementation underneath changes. Establishes the interview-critical distinction between what to keep (the contract) and what to swap (the storage).
- Phase 2 seeds three durable Option-B decisions — precomputed top-K per prefix, immutable versioned FST snapshots, atomic pointer-flip swap, replicate-don't-shard — so §8 and §9 land as formal versions of decisions the reader has already lived.
- Phase 3 stacks four overlays explicitly in a "symptom → move → section that owns it" table — trending (Count-Min + decay), typo (deletion-neighborhood), personalization (candidate-gen + re-rank), safety (suppression + abuse detector) — then walks a *single request* through all four to make the interleave concrete.
- Phase 4 lists nine engineered moves, each anchored to the §-number that owns it (§9 canary + shadow eval, §10 regional re-rank, §11 layered fuzzy + CJK segmenter, §12 PID climb-rate cap, §13/§15 fail-open protocol, §16.2 team boundaries).
- Added a four-phase summary table at the top of §3.5 (scale, add, keep, break-next).
- Added a "Carrying it forward" recap at the bottom of §3.5 with a four-arrow ASCII picture compressing the whole progression plus three principles that survive every transition (precompute the answer / overlay the freshness; replicate the small artifact / personalize per-request; fail-open in a defined order).
- Wrote one-sentence bridges into §7 (Latency Budget), §8 (Index), §9 (Build-and-Swap), §10 (Personalization), §11 (Typo), §12 (Trending), §13 (Consistency Model) — each ties the abstract section back to the phase the reader just lived through. §17 (Mental Models) already exists and absorbs the same shape, so no duplicate added.
- Did NOT delete or rewrite any existing content. The progressive narrative is additive scaffolding.

**Standing patterns applied pre-emptively (from prior rounds):**
- Every Mermaid node label and edge label quoted (`X["..."]`, `-->|"..."|`) — labels in this file contain `(`, `)`, `,`, `:`, `/`, `-`, `%`, `+`, `->`.
- ASCII only inside diagram labels: `->` not `→`, plain `<=k` not `≤k`, plain `alpha`/`beta` not `α`/`β`, `--` not em-dash.
- No node/subgraph identifier collisions. Four regional subgraphs deliberately use distinct ids from their inner nodes: subgraph ids `USE_R` / `USW_R` / `EU_R` / `AP_R`; inner node ids `SUG_USE` / `SUG_USW` / `SUG_EU` / `SUG_AP` (and matching `CDN_*`, `RR_*`, `SAFE_*`, `TREND_*`). This avoids the `USE` hazard from the partitioning file and the `Place` / `EU` collision hazards from earlier rounds — the subgraph id and every inner node id are always distinct strings.
- Phase 3 diagram uses `alpha*static + beta*trending` in prose (not the edge label) rather than trying to render Greek in Mermaid.
- Phase 4 diagram uses `<-->|"..."|` for bidirectional edges (trend ↔ suggest) with quoted labels.

**Open questions for reviewer:**
- Pixie is now the running example across five HLDs (rate-limiter, object-storage, ride-matching, notifications, search-autocomplete). This file makes the pattern feel like a standing convention. Recommend promoting it to a top-level `prep/README` or `markdown/system-design/index.md` callout — the same open follow-up #1 has been carried since Round 1 of the rate-limiter file. Owner decision needed to close it.
- Same open follow-up #2 as prior four files: the four new Mermaid diagrams render inline on GitHub but not in the PDF pipeline. Existing §7–§12 already have SVG assets under `assets/search-autocomplete-hld/`. Commit static SVG twins under `assets/search-autocomplete-hld/phase-1.svg` … `phase-4.svg`?
- §3.5 slots between §3 and §4 — mirrors the §1.5 / §3.5 / §10.5 pattern used in the prior four files. Acceptable, or renumber from §4 onward?
- Phase 4 talks about regional isolation in a paragraph + diagram. Should it cross-link more aggressively to `../foundations/multi-region-and-disaster-recovery.md`, or stay terse to avoid duplicating that note? (Fifth file raising this — worth a single owner decision.)
- Phase 3's numbered single-request walkthrough runs seven steps and covers all four overlays. Acceptable density, or split into a numbered diagram with callouts (same open question as the notification-system file's Phase 3 LIKE-event trace)?
- The Phase 1 → Phase 2 jump is 1000× on users, 10× on vocab, 400× on rps. Is that the right jump, or should we introduce a Phase 1.5 for the ~1M user "consumer launch, still one region" step where the LIKE stops working but before we build the full FST pipeline?
- Phase 4's "Where the next break would come from" preview names prefix-range sharding for entity autocomplete (Maps, product catalog). Should we sketch a Phase 5 for it, or leave it as forward-pointing in §16.1 as done?

**Round 1 comments received:** _(awaiting owner)_

**Round 1 fixes:** _(none yet)_

**Final approval:** _(pending)_

## Standing reviewer-feedback patterns to apply on future files

_Empty until first round of reviews comes back. Once patterns repeat across files (e.g., "always commit static SVG alongside Mermaid"), promote them here so the next file's first pass already incorporates them._

| Pattern | Source file | Decision date | Apply to |
| --- | --- | --- | --- |
| Always quote Mermaid node and edge labels (`X["..."]`, `-->\|"..."\|`) when they contain `( ) % , : ; / -`. Unquoted parens in edge labels break the parser silently. | `partitioning-and-sharding.md` Round 1 | 2026-06-26 | every future Mermaid diagram |
| Never give a Mermaid node and a `subgraph` the same identifier — the parser treats it ambiguously and the diagram may render with phantom edges. | `partitioning-and-sharding.md` Round 1 (Phase 4 `USE` collision) | 2026-06-26 | every future Mermaid diagram |
| Prefer ASCII (`x3`) over unicode (`×3`) in diagram labels when the inline renderer's font coverage is unknown. | `partitioning-and-sharding.md` Round 1 | 2026-06-26 | diagram labels |

## Open follow-ups across the prep folder

- [~] **Partially answered (2026-06-29, ride-matching-hld.md Round 1; reinforced 2026-06-30, read-heavy-feeds-hld.md Round 1; reinforced 2026-07-01, search-autocomplete-hld.md Round 1; reinforced 2026-07-09, redis-distributed-systems-hld.md Round 1):** Pixie is now the cross-file universe across **seven** files — rate-limiter, object-storage, ride-matching, notification-system, read-heavy-feeds, search-autocomplete, and redis-distributed-systems. The Redis file is the first to frame the universe from the *dependency* HLD side — "the dependency HLD under Pixie Chat, Pixie Rides, Pixie photo-sharing, and Pixie notifications" — rather than a product HLD. Seven files in, this is no longer a hypothesis; it is the de facto convention. Still pending owner confirmation that this becomes the *standing* convention for the remaining HLDs, plus a one-paragraph callout in `markdown/system-design/index.md` (and possibly `prep/README.md`) introducing the universe and the canonical product line.
- [ ] Confirm whether Mermaid is rendered in the PDF pipeline or whether each diagram needs a static SVG twin. (Now **seven** files raising this; promote to a single owner decision rather than re-asking per file.)
- [ ] Consider a top-level `prep/README` callout pointing readers to the four-phase structure as the canonical reading order for HLD files.
- [ ] Document the §x.5 (or `##` for files without numbered sections) numbering convention for the progressive-walkthrough insertion so the next file's author doesn't have to re-decide. Current pattern: insert immediately *before* the section that introduces the formal abstraction the walkthrough motivates. Redis file uses `##` because the source file has no numbered sections.
- [ ] Consider whether the Phase 1 → Phase 2 jump should always be a specific ratio (e.g., 100× or 1000×) across files, or scale-appropriate per system. Current files vary — search-autocomplete jumps 1000×, ride-matching jumps 100×. Standardize or document that phase ratios are per-system.
- [ ] **Convention for dependency HLDs (new, 2026-07-09):** The Redis file frames the running example as "the *products* that would use this Redis". Confirm this is the correct pattern for the remaining dependency HLDs (`caching-and-read-scaling-hld.md`, `database-storage-engines.md`, `lsm-trees.md`, `transaction-isolation-and-mvcc.md`), or should each dependency HLD invent its own scale axis?
