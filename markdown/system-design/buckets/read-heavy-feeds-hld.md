# Read-Heavy Feeds HLD (Twitter / Facebook / Instagram / LinkedIn)

## Interview Positioning

The interviewer is not testing whether you know the word "fanout". They are testing whether you can **separate the durable source of truth from the disposable derived views, and then make a defensible fanout choice that survives the celebrity tail**.

A staff-level answer threads three claims through the whole hour:

> 1. The home timeline is a **derived view**, not a record. The only durable state is the post store and the social graph. Every timeline can be deleted and rebuilt.
> 2. The workload is **read-heavy by 2–3 orders of magnitude**. So we pay at write time to make reads O(1) — except where write cost explodes, which is exactly the celebrity tail.
> 3. There is no single fanout strategy. **Push for the body of the follower distribution, pull for the tail.** The whole design is a consequence of that split.

Every architectural choice below follows from those three claims. The interview becomes easy when you can derive the design from these principles rather than memorizing "Twitter uses Redis".

---

## 0. The Trap: Treating All Users Equally

Spend the first two minutes naming this, because it is the single thing that separates a senior answer from a staff answer.

The naive design says: "on a post, insert the post id into every follower's timeline." That works beautifully until you remember the distribution of followers is **power-law, not uniform**:

- A normal user has 100–1,000 followers. Fanout-on-write is a few hundred cheap inserts. Perfect.
- A celebrity has 10M–500M followers. The same post is **half a billion inserts** for one tweet. At celebrity post rates this saturates the fanout tier and blows your write SLO.
- An inactive user (logged in once last year) gets posts pushed to a timeline **nobody will ever read**. Pure waste, and inactive users are often the *majority* of the follower set.
- A private account changes the visibility rule: a post must only reach approved followers, and an unfollow/block must retroactively hide it.

The four populations that break the uniform model:

| Population | What breaks | The fix |
| --- | --- | --- |
| **Celebrities** (high out-degree) | Write amplification explodes; hot partitions on their post log | Don't fan out; pull their posts at read time |
| **Inactive users** (dead readers) | Push work wasted on timelines never read | Don't materialize; rebuild lazily on return |
| **Private accounts** (visibility) | Post must respect follow-approval + block edges | Filter at read; never trust a stale materialized copy |
| **Ranking** (not chronological) | "Latest first" assumption baked into storage | Keep storage chronological; rank as a read-time overlay |

If you commit to one global fanout strategy, the interviewer will hand you a celebrity and watch your design fall over. Name the populations first, then design for them.

---

## 1. Requirements

### Functional

- A user **publishes a post** (text, media refs, links). Author-visible immediately.
- A post **fans out** to followers' home timelines.
- A user **reads their home timeline**: posts from accounts they follow, newest-relevant first, paginated.
- A user reads a **profile timeline**: one author's own posts in reverse-chronological order.
- **Follow / unfollow** changes who appears in a home timeline going forward.
- **Delete / edit / hide** a post must remove or update it from all derived timelines.
- **Visibility rules**: private accounts, blocks, mutes, geo/age restrictions are enforced on read.
- Pagination is **stable** under concurrent writes (no dupes, no skips while scrolling).

### Non-Functional

- **Read latency:** P50 < 100 ms, P99 < 400 ms for a home-timeline page (before media bytes).
- **Write visibility (own post):** < 1 s to author's own view; eventual to followers.
- **Fanout propagation:** P50 < 5 s, P99 < 30 s for a normal user's post to land in followers' timelines. Celebrity posts are pull, so "propagation" is N/A.
- **Read:write ratio:** assume **~100:1 to 1000:1**. This is the defining property of the bucket — optimize reads, tolerate write cost.
- **Availability:** reads must stay up even when fanout is backlogged. Feeds are allowed to be slightly stale; they are not allowed to be down.
- **Durability:** posts and the social graph are durable and strongly consistent enough to never lose a post or silently drop a follow. Timelines are best-effort.

### Explicit Non-Goals (S4 — What Not To Build)

- **A globally consistent timeline.** Two users refreshing at the same instant may see slightly different orderings. Acceptable; do not build cross-user consensus.
- **Exact ordering across all sources.** Merged push+pull feeds are ordered "best effort by score/time", not by a global clock.
- **Real-time messaging / DMs.** That is the realtime-messaging bucket (B2); different invariant (delivery + presence), different design.
- **The ranking model itself.** We design the *serving* path for ranking (candidate generation → scoring → hydration). The model training pipeline is a separate system.
- **Media storage and transcoding.** Posts store media *references*; bytes live in the media/CDN bucket (B4).
- **Search.** Querying "all posts about X" is the inverted-index bucket (B5), not the feed.
- **Notifications.** "Alice liked your post" is the notification/scheduler bucket (B14).

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. These materially change the design:

| Question | Why it changes the design |
| --- | --- |
| **What is the read:write ratio and follower distribution?** | 1000:1 with power-law followers ⇒ hybrid fanout. Symmetric graph (mutual friends, like FB) ⇒ different cap on out-degree, fanout-on-write goes further. |
| **Chronological or ranked feed?** | Chronological is a sorted merge. Ranked needs a candidate-gen + scoring + hydration pipeline on the read path. We design so storage doesn't change between them. |
| **Hard delete or tombstone?** | Decides whether derived timelines need cleanup writes or can filter at read. Legal "right to be forgotten" forces hard delete + propagation. |
| **Private accounts / blocks in scope?** | Forces visibility enforcement on **read**, never trusting a materialized copy. |
| **How fresh must a follower's view be?** | Sub-second forces synchronous fanout (rarely worth it). Seconds-tolerant lets fanout be async — the normal choice. |
| **Edit allowed, or append-only?** | Edits force re-hydration of post bodies and cache invalidation; append-only is much simpler. |
| **Single region or global?** | Global pushes the social graph and post store into geo-replication, and timelines become region-local caches. |

---

## 3. Sizing — Why "Read-Heavy" Is The Whole Game

Everything derives from one anchor — 300M DAU — plus per-user behavior: ~1.5 posts/DAU/day (counting replies/retweets) → 500M posts/day; a few hundred timeline fetches/DAU/day (opens × pagination) → 100B reads/day; avg 200 followers.

**Traffic** (1 day ≈ 100K s; peak ≈ 5× avg):

```text
Posts:  500 M/day ÷ 100 K ≈ 6 K/s avg,   ~30 K/s peak
Reads:  100 B/day ÷ 100 K ≈ 1.2 M/s avg,  ~5 M/s peak
Ratio:  100 B ÷ 500 M = 200 : 1
```

200:1 fits the social-content norm (~100:1). If the assumptions produce anything near 1:1 for a feed, an assumption is wrong.

**Write amplification** — fanout multiplies writes by followers:

```text
Push everything:  6 K posts/s × 200 followers = 1.2 M timeline inserts/s   — feasible
One celeb post:   1 post × 100 M followers    = 100 M inserts
                  ≈ 80 seconds of the entire global fanout budget          — not feasible
```

That last line is the fanout decision (§8).

**Storage** — rate × size × retention × replication:

```text
Post store:  500 M/day × 1 KB = 500 GB/day → ×365 ≈ 180 TB/yr
             × 3 replicas × years ⇒ petabytes ⇒ cold tier + hot cache
```

**Timeline cache** — hot items × size:

```text
300 M users × 800 ids × 16 B (post_id 8 B + score 8 B) ≈ 3.8 TB payload
× 3–5 for ZSET structure overhead + replicas ⇒ 10–15 TB hot
÷ ~100 GB per Redis node ⇒ 100+ nodes, sharded
```

**Bandwidth:** 1.2 M reads/s × ~10 KB hydrated page ≈ 12 GB/s egress — one reason hydration fetches only the final page, not the whole candidate set (§10).

Two headline insights, repeated:

1. **Reads dominate by ~200×.** Every microsecond shaved off the read path is multiplied by 200 relative to the write path. This is *why* we pre-materialize timelines (pay once on write, read many times for free).
2. **The fanout cost is bimodal.** 99.9% of posts are cheap to push; 0.1% (celebrities) are catastrophic to push. A single global strategy optimizes for the wrong mode. Split it.

If the design has "fan out every post to every follower" with no celebrity carve-out, push back immediately — that is the senior-vs-staff line.

---

## 3.5 Progressive Walkthrough — From 10K Friends to 1B Followers

Before we meet the abstractions — derived views, hybrid fanout, ranking-as-overlay, visibility-on-read — let's earn them. The same running example threads through four phases. Each phase adds one order of magnitude (or one new hostile constraint), and **exactly one thing breaks** so the next move is forced rather than guessed.

We extend the **Pixie** product universe from prior HLDs (Pixie photo-sharing → Pixie Rides → Pixie Notifications, and now → **Pixie Feeds**). Pixie users post photos; their friends see those photos in a home feed. This is the same feed problem Twitter/Instagram/Facebook/LinkedIn solve. The goal here is to *live* each scale point so the §4–§15 deep dives feel like deja vu rather than novelty.

### Phase map (where we're going)

| Phase | Scale | Reader graph | Architecture move | What breaks next |
| --- | --- | --- | --- | --- |
| **1 — Toy** | 10 K users, ~50 followers each, 1 K posts/day | Uniform, sparse | Pull on read from a single Postgres | DB CPU at 200:1 read ratio |
| **2 — Normal** | 1 M users, ~200 followers, 1 M posts/day | Uniform, denser | Fanout-on-write + per-user timeline cache | One celeb post = 100 M inserts; inactive timelines wasted |
| **3 — Power-law** | 100 M users, 10 K celebs (1 M+ followers), 500 M posts/day | Power-law | Hybrid push/pull + active-only fanout + celeb cache | Single-region latency; chronological-only feed; visibility drift |
| **4 — Production** | 1 B users, multi-region, ranked feed, blocks/privacy/deletes | Power-law, global | Geo-replicated truth + region-local caches + ranking overlay + visibility-on-read | (handed to §4–§15 as polish: hot-cell sub-sharding, A/B ranking, lifecycle) |

The *only* invariant that survives all four phases: **`Post` and `FollowEdge` are the source of truth; everything else is a derived view we can delete and rebuild.** Every move below is a different way to derive those views.

---

### Phase 1 — Toy scale (10 K users, sparse graph, pull on read)

**What we want.** A user opens Pixie. The home feed shows the latest photos from accounts they follow, newest first, ~50 per page.

**The simplest correct design.** One API server, one Postgres. Two tables: `posts(author_id, post_id, body, created_at)` and `follows(follower_id, followee_id)`. On post → `INSERT INTO posts`. On feed read → a JOIN:

```sql
SELECT p.* FROM posts p
JOIN follows f ON p.author_id = f.followee_id
WHERE f.follower_id = :me
ORDER BY p.post_id DESC
LIMIT 50;
```

```mermaid
flowchart LR
  A1["Author"] -->|"POST /photo"| API1["API server"]
  R1["Reader"] -->|"GET /home"| API1
  API1 -->|"INSERT posts"| PG1[("Postgres -- posts + follows")]
  API1 -->|"SELECT JOIN follows"| PG1
  API1 -->|"home feed page"| R1
```

**Why it works at this size.**

- 10 K users × 50 followers each = 500 K edges. Fits in RAM with room.
- 1 K posts/day = ~0.01 posts/sec. Writes are silent.
- Reads at 200:1 = ~2 reads/sec. The JOIN does an index range scan per follower; Postgres serves it in milliseconds.
- The data model is **literally the source of truth** — no derived state to keep in sync, no fanout to debug. Junior engineers can read the codebase in an hour.

**What we'd say in an interview.** "At this size, pure pull is the right answer. Building a fanout pipeline now is premature. The DB *is* the cache."

**What breaks at the next step.** Pixie hits 1 M users. Two things go wrong at once:

1. The JOIN reads ~200 followees worth of post rows per refresh; users refresh 5–10×/session; we're at **~1.2 M reads/sec** (target). The DB JOIN now scans tens of thousands of rows per request to find the latest 50. Postgres CPU pegs at 100 % and P99 latency crosses 2 s.
2. Reads are **200× more frequent than writes**. We're doing the same JOIN work over and over for the same followee set. *That's exactly the workload pre-materialization was invented for.*

The next move is forced: stop computing the feed at read time. Compute it at write time, store it per-user, and serve reads from there.

---

### Phase 2 — Normal scale (1 M users, fanout-on-write + timeline cache)

**What we want.** P50 read latency under 100 ms. Author still sees their own post immediately. Followers see it within a few seconds. **Reads must be O(1)**, regardless of how many people they follow.

**The simplest correct design.** Split the problem in two:

- **Source of truth** unchanged: `posts` and `follows` stay durable in Postgres (later: dedicated post store + social graph).
- **Derived view (new):** `timeline:{user_id}` — a Redis ZSET of `(post_id, score=post_id)`, **capped at ~800 entries**. One per user.
- **Write path:** ack the author after the post-store write; enqueue a fanout job onto a durable queue. Workers expand `followers:{author_id}`, then `ZADD` the post_id into every follower's timeline ZSET.
- **Read path:** `ZREVRANGE timeline:{me} 0 49` → 50 post_ids → hydrate bodies/media from the post store → return.

```mermaid
flowchart LR
  A2["Author"] -->|"POST /photo"| PS2["Post Service"]
  PS2 -->|"INSERT post -- ack author"| PST2[("Post store")]
  PS2 -->|"enqueue PostCreated"| Q2[["Fanout queue (durable)"]]
  Q2 --> W2["Fanout workers"]
  W2 -->|"read followers:{author}"| SG2[("Social graph")]
  W2 -->|"ZADD post_id score=post_id"| TC2[("Redis timeline cache -- timeline:{user_id} ZSET cap=800")]
  R2["Reader"] -->|"GET /home"| FS2["Feed Service"]
  FS2 -->|"ZREVRANGE timeline:{me}"| TC2
  FS2 -->|"hydrate bodies for top 50"| PST2
  FS2 -->|"page"| R2
```

**Why it works at this size.**

- 1 M posts/day × 200 followers avg = **200 M ZADDs/day ≈ 2.3 K/sec** — trivial for a Redis cluster.
- 1.2 M reads/sec × `ZREVRANGE` (O(log N + 50)) is the *cheapest possible* read shape. No JOIN, no scan.
- The post store still owns the truth. If we lose every timeline in Redis tomorrow, we can **rebuild** by replaying posts through the fanout queue.
- Author ack is decoupled from fanout: the post-store write returns in <50 ms; followers see the post a few seconds later. The 1 s vs 5 s SLO split from §1 falls out for free.

**Idempotency.** Workers crash mid-job and retry. The same post_id is `ZADD`-ed twice — same score, same member — Redis dedupes naturally. **At-least-once delivery + idempotent insert = effectively-once.** (This is the same pattern §9 spells out.)

**What breaks at the next step.** Pixie's growth curve sprouts a power-law tail. Three things break at once:

1. **One celeb posts → 100 M inserts.** A Pixie influencer hits 10 M followers. One post enqueues 10 M ZADDs. At celebrity post rates this saturates the fanout worker tier, head-of-line-blocks every *other* author's fanout, and pegs the timeline-cache shards for those followers all at once.
2. **Wasted work on inactive readers.** ~60 % of users haven't opened the app in 30 days. We are diligently pushing posts into their timeline ZSETs. Pure waste of CPU, network, and Redis memory.
3. **A single global fanout strategy is now wrong.** The cheapest move for 99.9 % of authors (push) is the most expensive move for 0.1 % of authors (celebs).

The next move is forced: stop treating all users equally.

---

### Phase 3 — Power-law scale (100 M users, hybrid push/pull + active-only fanout)

**What we want.** Keep P99 read latency under 400 ms even when 10 K celebrity accounts post during peak. Stop wasting fanout work on dormant timelines. Bound write cost for the tail while keeping reads O(1) for the body.

**The simplest correct design.** Four stacked moves, each closing a specific hole the previous phase opened.

| Symptom in Phase 2 | Move in Phase 3 | Section that proves it |
| --- | --- | --- |
| Celeb post = 100 M inserts saturates the fanout tier | **Hybrid fanout:** push for normal authors; **don't push** for celebs (followers ≥ threshold). Reader pulls celeb posts at read time. | §8.4 |
| Reader pull would be O(followees) every read | **Celebrity post cache:** recent posts of high-out-degree authors, hot + replicated. Cache hit ratio ~100 % because millions read the same key. | §10 |
| Inactive readers get pushed-to needlessly | **Active-only fanout:** workers filter `followers:{author}` to users active in last N days. Returning users get a **lazy rebuild** from pull on first refresh. | §8.5 |
| Push and pull need the graph in *both* directions | **Both indexes:** `followers:{user}` (for push) and `following:{user}` (for pull). | §7.4 |

```mermaid
flowchart LR
  subgraph WRITE["Write path"]
    A3["Author"] -->|"POST /photo"| PS3["Post Service"]
    PS3 -->|"durable write"| PST3[("Post store -- by author_id")]
    PS3 -->|"classify(author)"| CL3{"celeb?"}
    CL3 -->|"no"| Q3N[["fanout queue -- small-author lane"]]
    CL3 -->|"yes"| CC3[("Celebrity post cache -- shared, replicated")]
    Q3N --> W3["Fanout workers"]
    W3 -->|"followers:{a} intersect active"| SG3[("Social graph -- followers + following")]
    W3 -->|"ZADD only active followers"| TC3[("Per-user timeline cache -- ZSET cap=800")]
  end

  subgraph READ["Read path"]
    R3["Reader"] -->|"GET /home"| FS3["Feed Service"]
    FS3 -->|"ZREVRANGE timeline:{me}"| TC3
    FS3 -->|"following:{me} -> celebs followed"| SG3
    FS3 -->|"recent posts of those celebs"| CC3
    FS3 -->|"merge push + pull -- dedupe by post_id -- visibility check vs SG3"| MERGE3["k-way merge"]
    MERGE3 -->|"hydrate top 50"| PST3
    MERGE3 -->|"page + cursor"| R3
  end
```

**Why it works at this size.**

- Normal authors (99.9 % of posts) still pay write-time fanout — bounded by their (small) follower count.
- Celebrity authors pay **zero fanout**. Their post lands once in the celeb cache. 10 M followers read the *same cached key* → cache hit rate ~100 %, the read-merge is cheap (a user follows ~5–50 celebs).
- Active-only fanout cuts push work by roughly the inactive-user fraction (~60 %) — often the single biggest cost reduction in this phase.
- The threshold is a **knob, not a constant**. Pick it where `followers × post_rate × push_cost` crosses `followers × read_rate × pull_cost`. Configurable per-author override for edge cases.

**One worked write-then-read.** Beyoncé-of-Pixie posts:

1. Post Service writes to the post store, classifier sees followers = 50 M, returns *celeb*. **No fanout job enqueued.** The post lands in the celebrity cache. Author ack in <100 ms.
2. A normal user opens Pixie. Feed Service:
   - `ZREVRANGE timeline:{me}` → 50 push-source post_ids from non-celeb friends.
   - `following:{me}` → the user follows 12 celebs; pull their recent posts from the celeb cache (12 cheap GETs, ~all hits).
   - Merge by `post_id` desc, dedupe, **visibility-check** each id against the social graph (block? mute? private follow pending?), drop tombstones.
   - Hydrate the surviving top 50 from the post store.
   - Return page + cursor `(last_post_id)`.

**What breaks at the next step.** Pixie is now planet-scale (1 B users) and the product manager wants three more things at once:

1. **Reads served globally** — a Tokyo user shouldn't pay a trans-Pacific RTT to a US-East Redis.
2. **Ranked feed** — the chronological ordering must give way to a relevance score (engagement, affinity, recency). And the ranking team wants to ship a new model every two weeks without a data migration.
3. **Privacy/deletes/blocks** must be **always correct** — a block applied after a post was fanned out must instantly hide that post; a deleted post must never appear, ever.

The next move is forced: split reads geographically, lift ordering out of storage, and harden visibility as an authoritative read-time check.

---

### Phase 4 — Production scale (1 B users, multi-region + ranked + visibility-correct)

**What we want.** P99 < 400 ms for a Tokyo user reading from Tokyo. Ranking can be re-shipped weekly without rewriting storage. Blocks and deletes are honored on the *very next read*, regardless of what's already materialized in any timeline anywhere on the planet.

**The simplest correct design.** Four moves, each one a deep-dive section in §6–§14.

| Symptom in Phase 3 | Move in Phase 4 | Section that owns it |
| --- | --- | --- |
| Single-region latency for global users | **Geo-replicate the truth** (post store + social graph). **Region-local** timeline caches and celeb caches — rebuildable from the truth. | §6, §13 step 6 |
| Storing the feed already-ordered would freeze ranking forever | **Ranking as read-time overlay:** timeline cache holds *unordered* post-ids; a Ranking Service joins features and scores on read. Chronological is just `score = timestamp`. | §11 |
| Stale block/delete still appears via materialized timeline | **Visibility-on-read against the strongly consistent social graph + tombstone filter at hydrate.** Never trust the materialized copy. | §10, §12, §14.2, §14.4 |
| Pagination skips/dupes under concurrent writes | **Cursor pagination** anchored on `(score, post_id)`, never offset. | §10 |

```mermaid
flowchart TB
  subgraph TRUTH["Global source of truth (strong, geo-replicated)"]
    GPS["Post store (region-replicated)"]
    GSG["Social graph (region-replicated) -- follows + blocks + privacy"]
  end

  subgraph USE_REGION["us-east region"]
    PSU["Post Service (US)"]
    FSU["Feed Service (US)"]
    TCU[("Timeline cache (US)")]
    CCU[("Celeb cache (US)")]
    RKU["Ranking Service (US)"]
  end

  subgraph EU_REGION["eu-west region"]
    PSE["Post Service (EU)"]
    FSE["Feed Service (EU)"]
    TCE[("Timeline cache (EU)")]
    CCE[("Celeb cache (EU)")]
    RKE["Ranking Service (EU)"]
  end

  subgraph AP_REGION["ap-northeast region"]
    PSA["Post Service (AP)"]
    FSA["Feed Service (AP)"]
    TCA[("Timeline cache (AP)")]
    CCA[("Celeb cache (AP)")]
    RKA["Ranking Service (AP)"]
  end

  PSU --> GPS
  PSE --> GPS
  PSA --> GPS

  GPS -.->|"async replicate"| TCU
  GPS -.->|"async replicate"| TCE
  GPS -.->|"async replicate"| TCA

  FSU -->|"candidate gen"| TCU
  FSU --> CCU
  FSU -->|"visibility check (auth)"| GSG
  FSU -->|"score, top-K"| RKU
  FSU -->|"hydrate"| GPS

  FSE --> TCE
  FSE --> CCE
  FSE -->|"visibility check (auth)"| GSG
  FSE --> RKE
  FSE --> GPS

  FSA --> TCA
  FSA --> CCA
  FSA -->|"visibility check (auth)"| GSG
  FSA --> RKA
  FSA --> GPS
```

**Tracing one global read.** Akiko in Tokyo opens Pixie:

1. Request lands at the AP Feed Service. Tokyo RTT ~10 ms.
2. `ZREVRANGE timeline:{akiko}` from the **AP** timeline cache (region-local) → ~200 candidate post_ids (push source).
3. `following:{akiko}` → 18 celebs followed → pull from the **AP** celeb cache (region-local, hot).
4. Merge the two sets into one unordered candidate list of ~250 post_ids.
5. **Visibility check** each candidate against the (strongly consistent) social graph: drop blocked authors, drop posts the viewer was muted from, drop posts whose author flipped to private after the post was fanned out, drop tombstoned post_ids. *This is the line that turns "stale block bug" from a constant incident into a non-issue.*
6. **Ranking Service** scores the survivors using viewer features (affinity, recency, predicted engagement). Take top 50. (Chronological mode = `score = post_id`; same code path.)
7. **Hydrate** bodies, media URLs, and *live* counters for the 50 winners only — never the full candidate set.
8. Return page + cursor `(score, post_id)`.

**Why this works at this size.**

- Reads stay region-local: ~10 ms RTT for the hot path. Truth is **async-replicated** to regions for storage but visibility is authoritative — see the next bullet.
- The **strong-consistency island** is exactly two surfaces: the post store and the visibility-relevant part of the social graph. Everything else is a cache that heals from those two. (Detailed in §12.)
- The ranking overlay is a **read-path deploy**, not a storage migration. The ranking team can A/B per user, shadow-evaluate, and roll back in a deploy — no backfill of billions of timelines, ever.
- Cursor pagination: a user scrolling while new posts arrive doesn't see dupes or skips. `(score, post_id)` anchors the page even as the candidate set grows.
- Privacy/delete failure modes (§14.2, §14.4) are **designed out**, not patched. We don't chase deletes into a billion timelines; we filter on read against the truth.

**Where does this still bend?** Phase 4 isn't the end of refinement — it's the production *floor*. The next layer is the polish §4–§15 spell out: hot-cell sub-sharding for individual mega-celebrity reads, ranked-page caching for very active users, lifecycle/scrub jobs for legal hard-delete (§14.2), and the dial-down/dial-up of the celebrity threshold under load (§14.1). Each is a tuning move on top of this floor, not a structural change to it.

---

### Carrying it forward — one picture

```text
   Phase 1                Phase 2                  Phase 3                       Phase 4
  (10K users)            (1M users)              (100M users)                 (1B users, global)
   pull on read   --->   push + timeline   --->   hybrid push/pull       --->  geo-replicated truth
   from one DB           cache per user           + active-only fanout         + region-local caches
                                                  + celeb cache                + ranking overlay
                                                                               + visibility on read
                                                                               + cursor pagination
   --------------------------------------------------------------------------------------------
                           Source of truth (posts + follows) NEVER moves.
                           Every move above is a different derived view of those two tables.
```

Three principles survive every transition. Carry them into §4 and beyond:

1. **Source of truth vs derived view.** `Post` + `FollowEdge` are durable; timelines, celeb caches, ranked pages are all derived. Lose a derived view → rebuild. Lose the truth → page someone at 3 am.
2. **Pay where the workload is cheap.** Read-heavy by 200:1 ⇒ pay at write time (push) — *except* where write cost explodes (celebs), where you flip to pay-at-read (pull). Hybrid is the only choice that bounds both axes.
3. **Visibility is enforced on read, against the truth, every time.** The materialized timeline is a candidate list. The authoritative block/privacy/delete check happens on the read path. This is what makes "privacy drift" and "delete drift" non-issues by construction.

§4 onward formalizes the entities (Phase 1 named them), §6 makes "source vs derived" the spine (Phase 1–4 lived it), §8 picks the fanout strategy (Phase 3 forced it), §10 walks the read path (Phase 4 traced it), §11 lifts ordering off storage (Phase 4 proved it's free), §12 names the strong-consistency islands (Phase 4 drew them), and §14 catalogs the failure modes (Phase 1–4 each foreshadowed one). You'll recognize every section.

---

## 4. Core Entities

```text
User        { user_id, handle, is_private, follower_count, is_celebrity (derived), region }
FollowEdge  { follower_id, followee_id, created_at, state: active|pending|blocked }
Post        { post_id (Snowflake, time-sortable), author_id, body_ref, media_refs[],
              created_at, visibility, reply_to?, deleted: bool }
FeedItem    { post_id, author_id, score_or_ts, source: push|pull }   // derived, in timeline cache
Timeline    { owner_id → ordered list<FeedItem> }                    // derived view
RankFeature { post_id, author_affinity, recency, engagement_rate, ... }  // for ranked feed
VisibilityRule { author privacy, viewer block/mute, geo/age gate }   // evaluated on read
```

Two of these are durable and authoritative. The rest are derived:

- **Source of truth:** `Post` (in the post store) and `FollowEdge` (in the social graph).
- **Derived, rebuildable:** `Timeline` / `FeedItem` (timeline cache), `RankFeature` (feature store), any ranked-feed cache.

The discipline that earns staff signal: **say out loud which entities you would happily delete and rebuild, and which you would page someone at 3am if you lost.** Lose a timeline → rebuild from posts + graph. Lose a post → data-loss incident.

---

## 5. Access Patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| Write post | ~6 K/s | Post Service → post store → fanout queue | Author sees it immediately; followers eventually |
| Fan out to followers | ~1.2 M inserts/s | Fanout workers → timeline cache | Push for normal authors only |
| Read home feed | ~1.2 M/s | Feed Service → timeline cache (+ celeb pull) → hydrate | The hot path; must be O(1)-ish |
| Paginate | bundled w/ read | cursor on post_id / score | Stable cursor, not offset |
| Read profile timeline | ~100 K/s | query post store by author_id | Cheap; single-author range scan |
| Follow / unfollow | ~10 K/s | Social Graph Service | Async backfill/trim of timeline |
| Delete / hide post | low | mark deleted in post store | Filter at read; lazy cleanup of caches |
| Visibility check | every read item | evaluate against viewer's block/mute/privacy | Never trust a materialized copy |

The two patterns that dominate capacity planning are **read home feed** (latency-critical, 1.2M/s) and **fanout inserts** (throughput-critical, 1.2M/s). Everything else is rounding error by comparison.

---

## 6. Source Of Truth vs Derived Views

This is the spine of the whole design. The §3.5 walkthrough already lived this split — Phase 1's pull-from-Postgres was *only* truth, Phase 2 added the first derived view (the timeline cache), Phase 3 added more derived views (celeb cache, both-direction graph indexes), and Phase 4 geo-replicated the truth while keeping the derived views region-local and rebuildable. This section is the formal restatement of that hard-won invariant.

![Architecture](assets/read-heavy-feeds-hld/architecture.svg)

```text
SOURCE OF TRUTH (durable, authoritative)
  Post Store      — every post, immutable + tombstones, time-sortable ids
  Social Graph    — follow edges, blocks, privacy state

DERIVED VIEWS (caches, rebuildable, allowed to be stale or dropped)
  Timeline Cache  — per-user list of post-ids pushed by fanout
  Celebrity Cache — recent posts of high-out-degree authors, pulled at read
  Ranking Features— per-post / per-edge features for scoring
  Ranked Feed     — optional materialized ranked page for hot users
```

The rule, stated as a principle you can defend: **derived views are functions of the source of truth.** If a timeline disagrees with `post_store ⋈ social_graph`, the timeline is wrong, full stop. This buys three things:

1. **Disaster recovery is "rebuild", not "restore".** A corrupted timeline shard is repaired by replaying posts for the affected users, not by restoring a backup of derived state.
2. **You can change the derived representation freely.** Move from a chronological list to a ranked list, change the cache engine, re-shard — without touching the authoritative model. (This is the migration story in §13.)
3. **Deletes and privacy are correct by construction** if you always re-check the source of truth on read. The materialized copy is a hint, not an authority.

---

## 7. Key & Index Design

The keys are where the design becomes concrete. Get these wrong and the celebrity/hot-partition problem becomes unfixable. Phase 2 introduced `timeline:{user_id}` and Phase 3 forced both `followers:{user}` and `following:{user}`; this section gives those keys their formal data shapes and partitioning rules.

### 7.1 Post id — Snowflake, time-sortable

`post_id` is a 64-bit Snowflake: `[timestamp_ms | shard/worker | sequence]`. Two properties we depend on:

- **Sortable by id ≈ sortable by time.** Pagination and merge can use the id directly; no separate timestamp index needed for chronological order.
- **Roughly monotonic, but sharded** so id generation is not a single point of contention.

### 7.2 Post store key

| Choice | Key | Why |
| --- | --- | --- |
| **Author's posts (profile)** | partition by `author_id`, clustered by `post_id desc` | Profile read is a single-partition reverse range scan. |
| Hot author (celebrity) | sub-partition `(author_id, bucket)` | A 200M-follower author's post log is read by everyone — spread it. |

Partitioning posts by `author_id` keeps a profile timeline and the celebrity pull both as single-author range scans.

### 7.3 Timeline cache key

`timeline:{user_id}` → capped, sorted structure (e.g. Redis ZSET / sorted list) of `(post_id, source)`, **capped at ~800 entries**. Beyond the cap, fall back to the post store. Rationale: nobody scrolls past ~hundreds of items; an unbounded timeline is an unbounded memory and fanout cost.

### 7.4 Social graph keys — both directions

The single most common junior mistake here: storing the follow edge in only one direction.

| Index | Answers | Used by |
| --- | --- | --- |
| `followers:{user_id}` → set | "who follows me?" | **fanout-on-write** (push to these on a post) |
| `following:{user_id}` → set | "who do I follow?" | **fanout-on-read** (pull from these celeb logs) |

You need both directions because push and pull traverse the graph in opposite directions. Forgetting `following` makes the celebrity pull impossible.

### 7.5 Technology Choices — Requirements First, Then Names

Never lead with a brand. For each store, state the requirements the design already derived, then name an engine and one alternative. The interviewer *will* ask "what is the post store, physically?" — this is the answer.

| Store | Requirements (already on the board) | Choice | Alternative |
| --- | --- | --- | --- |
| **Post store** | 30 K writes/s peak, append-only + tombstones, petabytes, access = "one author's posts, newest first" (§7.2) | **Cassandra / ScyllaDB** — write-optimized LSM; partition key + clustering key is exactly the §7.2 layout | Sharded MySQL (Twitter ran this for years); DynamoDB |
| **Social graph** | 1-hop adjacency both directions (§7.4), ~10 K writes/s, strong consistency for blocks/privacy (§12) | **Sharded MySQL/Postgres + cache tier** (the Facebook TAO shape) — edges table, two indexes | Any KV store with both directions materialized |
| **Timeline cache** | Capped sorted set per user, ~TBs hot, idempotent insert, range read (§7.3, §9) | **Redis ZSET** — dedupe-by-member and sorted range reads are the exact operations the write and read paths need | Memcached + app-side ordering (weaker: loses the dedupe property idempotent fanout relies on) |
| **Fanout queue** | Durable, partitioned, at-least-once, priority lanes (§9) | **Kafka** | SQS/PubSub-class queue |
| **Counters / features** | Approximate, eventually consistent, fail-open (§12) | Redis counters + periodic flush; KV feature store | — |

Two points here carry staff signal on their own:

1. **The graph-database trap.** It is *called* a social graph, but every query in the design is 1-hop: `followers:{id}`, `following:{id}`, `canView(viewer, author)`. That is adjacency lists — key-value shaped. A graph database (Neo4j-class) buys multi-hop traversal we never do and costs operational maturity we would feel every day. Saying this out loud is requirements-before-technology in one sentence.
2. **The key design already chose the database.** §7.2's `(partition key, clustering key)` layout *is* the Cassandra data model — the physical schema was derived before the engine was named. Connecting those makes the choice look inevitable rather than fashionable.

The timeline-cache sizing in §3 already includes the 3–5× ZSET structure overhead.

---

## 8. The Fanout Decision — The First Real Choice

This is where junior, senior, and staff answers diverge. The junior answer is "push". The senior answer is "push, but pull for celebrities". The staff answer walks all three options, names the cost on each axis, and *commits with a rule for when each applies*. The reader just lived this decision: Phase 1 used pull (correct for 10 K users), Phase 2 switched to push (correct for 1 M with a uniform graph), and Phase 3 was *forced* to hybrid the moment the power-law tail appeared. This section formalizes the rule that made each switch defensible.

![Fanout strategies](assets/read-heavy-feeds-hld/fanout-strategies.svg)

### 8.1 The three strategies

| Strategy | Write cost | Read cost | Storage | Where it breaks |
| --- | --- | --- | --- | --- |
| **Fanout-on-write (push)** | O(followers) — insert into every follower timeline | O(1) — one range read | High — sum of all timelines | Celebrity write amplification; wasted work for inactive readers |
| **Fanout-on-read (pull)** | O(1) — append to own log | O(followees) — fetch + k-way merge every read | Low — no derived feeds | Read latency + cost, *repeated on every refresh* — terrible for a 200:1 read-heavy load |
| **Hybrid** | O(non-celeb followers) | O(1) + small celeb merge | Medium | Two code paths to reconcile (worth it) |

### 8.2 Why pure push fails

Push is the natural fit for a read-heavy load: pay once on write, reads are free. But the write cost is `O(followers)`, and the follower distribution is power-law. One Justin-Bieber-class post = 100M+ inserts. That single post can:

- Saturate the fanout worker tier, starving every *other* author's fanout (head-of-line blocking).
- Create a multi-minute backlog so normal users' posts appear "slow".
- Hammer the timeline-cache shards of every follower at once.

And separately, push wastes enormous effort materializing timelines for **inactive users** who will never read them.

### 8.3 Why pure pull fails

Pull makes writes trivial, but it pays `O(followees)` on **every read** — and reads outnumber writes 200:1. You would be doing a k-way merge across hundreds of followees' post logs, 1.2M times per second, repeating the identical work every time the same user refreshes. It throws away the entire advantage of a read-heavy workload. Pull is right only for the *narrow* slice where push is too expensive.

### 8.4 The committed stance — hybrid by author class

> **Push for the body of the follower distribution. Pull for the celebrity tail.**

Concretely:

1. **Normal author (followers < threshold, e.g. 100K):** fanout-on-write. On post, enqueue a fanout job; workers expand `followers:{author}` and insert the post id into each *active* follower's timeline cache.
2. **Celebrity author (followers ≥ threshold):** **no fanout.** The post stays in the author's own post log and in a hot **celebrity post cache**. It is never pushed.
3. **At read time:** the reader's precomputed timeline (push) is merged with a pull of recent posts from the *celebrity accounts that reader follows* (typically a handful). See §10.

The threshold is a tuning knob, not a constant — pick it where `followers × post_rate` crosses the cost of a read-time pull. Document it as configurable.

### 8.5 Don't fan out to inactive readers

Even for normal authors, skip pushing to followers who haven't opened the app in N days. Their timeline is **rebuilt lazily** the first time they return (pull their followees' recent posts once, then resume push). This is often the single biggest fanout-cost reduction, because inactive users dominate most follower sets.

---

## 9. Write Path — Deep Dive

```text
1. Author POSTs → Post Service
2. Validate, assign Snowflake post_id, write to Post Store   (durable; author can now see it)
3. Ack the author immediately (their own view reads from post store / their profile)
4. Enqueue a fanout job onto the durable Fanout Queue        (decoupled from the ack)
5. Fanout workers:
     a. classify author: celebrity? → DONE (no push; rely on read-time pull)
     b. normal author → load followers:{author}
     c. filter to ACTIVE followers
     d. batch-insert post_id into each timeline:{follower} (capped, with backpressure)
6. (optional) emit a ranking-feature event for the new post
```

Key decisions on this path:

- **Ack before fanout.** The write SLO is "author sees their post < 1s". Followers seeing it is eventual. So the post-store write is synchronous; fanout is async behind a durable queue. Never block the author's ack on a million inserts.
- **The queue is durable and partitioned.** A fanout worker crash must not lose a post's propagation. Partition the queue so one celebrity post (even if mis-classified) can't head-of-line-block the rest — e.g. separate high-priority lane for small authors, throttled lane for large ones.
- **Fanout is idempotent.** Jobs may be retried; inserting the same post id into a timeline twice must be a no-op (ZSET by post_id handles this naturally). At-least-once delivery + idempotent insert = effectively-once.
- **Backpressure, not unbounded buffering.** If timeline-cache shards are hot, fanout workers slow down and the queue absorbs the burst. Reads keep serving from whatever is already materialized.

---

## 10. Read Path — Deep Dive

This is the hot path: ~1.2M/s, latency-critical. It is where the hybrid model pays off. Phase 4 already traced one global read through these exact steps for Akiko in Tokyo (candidate gen → visibility check → rank → hydrate → cursor); this section is the per-step deep dive on the decisions that hot-path lives or dies by.

![Hybrid read assembly](assets/read-heavy-feeds-hld/hybrid-read-assembly.svg)

```text
1. Feed Service receives get-home-feed(user_id, cursor)
2. Read precomputed timeline:{user_id}  (push source) — one cheap range read
3. Pull recent posts from celebrity accounts in following:{user_id}
     - usually a handful of celebs; their posts come from the hot celebrity cache
4. Merge the two sources (k-way by time or by score), dedupe by post_id
5. Apply visibility on the SOURCE OF TRUTH:
     - author privacy, viewer blocks/mutes, deleted/tombstoned posts, geo/age gates
6. (ranked mode) score the merged candidate set, take top-K
7. Hydrate: fetch post bodies, media URLs, live counters for the K survivors only
8. Return a page + a stable cursor (last post_id / score)
```

Decisions that matter:

- **Hydrate last, hydrate little.** Steps 2–6 operate on lightweight `(post_id, author, ts/score)` tuples. Only the final K (one page, ~20–50) get their bodies, media URLs, and *live* counters fetched. Counters (likes, reposts) are deliberately read fresh at hydration so they aren't stale in the cache.
- **The celebrity pull is small and shared.** A user follows maybe 5–50 celebrities; their recent posts sit in a hot, shared cache (the same post is read by millions, so cache hit rate is ~100%). The read-time merge cost is tiny — this is the whole reason hybrid works.
- **Stable cursor pagination, never offset.** Use `(score, post_id)` as the cursor. Offset pagination double-counts or skips items when new posts arrive mid-scroll. A cursor anchored to an id is stable under concurrent writes.
- **Visibility is enforced here, on read, against the source of truth** — never trusted from the materialized timeline. A block applied after fanout must still hide the post. This is what makes "privacy rule drift" (a named failure mode) a non-issue: the materialized copy is only a candidate list; the authoritative check happens every read.

---

## 11. Ranking — Chronological → Ranked Without Rewriting Storage (Staff Signal)

This is the explicit staff signal the prompt asks for: **show how the feed evolves from chronological to ranked without rewriting the storage model.** Phase 4 already asserted "ranking is a read-time overlay, storage stays ranking-agnostic forever" as a property; this section is the proof, with the v1→v2 evolution spelled out as a read-path deploy rather than a data migration.

The insight that makes it free: the timeline cache stores **post-id references, not rendered, ordered feed pages.** Ordering is applied *after* the candidate set is assembled. So ranking is a read-path overlay, not a storage change.

### 11.1 Chronological feed (v1)

The stored timeline is a set of post-ids. "Order" = sort by `post_id` (≈ time) descending. The candidate set *is* the answer. Merge push+pull by timestamp, done.

### 11.2 Ranked feed (v2) — same storage, new read stage

```text
candidate generation  →  scoring  →  truncate top-K  →  hydrate
  (the SAME merged       (rank        (one page)         (bodies,
   push+pull post-ids)    service                          media,
                          scores each                       counters)
                          candidate)
```

Nothing about the **storage** changes:

- The timeline cache still holds an *unordered-ish* (or time-sorted) candidate set of post-ids.
- The post store, social graph, and fanout are untouched.
- We add a **Ranking Service** on the read path that takes the candidate post-ids, joins per-post and per-edge features (author affinity, recency, predicted engagement, content type, viewer history), produces a score, and sorts by score instead of by time.

Because ordering moved out of storage and into a read-time stage:

- v1 → v2 is a **read-path deploy**, not a data migration. You can A/B it per user, shadow it, and roll back instantly.
- The chronological feed is just the ranked feed with `score = timestamp`. They are the *same code path* with a different scoring function.

### 11.3 Why this is the staff answer

The mid-level mistake is to store the feed *already ordered* (e.g. a per-user ranked list materialized at write time). That bakes the ordering policy into the storage model, so every ranking change becomes a backfill of billions of timelines. By keeping storage as an unordered candidate set and ranking on read, the storage model is **ranking-agnostic** — it never has to be rewritten. That is exactly the property the prompt is probing for.

(The cost: ranking on read adds latency. Mitigations: cache the ranked page for hot users with a short TTL, pre-score in the background for very active users, and cap the candidate set before scoring.)

---

## 12. Consistency Model — Per-Subsystem

Staff answers name explicitly what is authoritative vs best-effort, fail-open vs fail-closed.

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **Post Store** | Posts (immutable + tombstones) | **Strong / read-your-writes for the author** | **Fail-closed**: can't post if it's down |
| **Social Graph** | Follow edges, blocks, privacy | **Strong for visibility-relevant edges** (block must take effect) | Fail-closed on writes; reads can use a slightly stale follower set |
| Timeline Cache | Pushed post-ids | Eventually consistent (fanout lag) | Fail-open: serve stale; rebuild from source |
| Celebrity Cache | Recent celeb posts | Eventually consistent (seconds) | Fail-open: fall back to post-store range read |
| Fanout Queue | Pending propagations | At-least-once | Idempotent insert dedupes |
| Ranking / Features | Scores, features | Eventually consistent | Fail-open: degrade to chronological |
| Counters | Likes/reposts | Eventually consistent, read fresh on hydrate | Fail-open: show last-known |

The rule: **two strong-consistency islands — the post store and the visibility-relevant parts of the social graph. Everything else is a cache that heals from those two.**

Why visibility must be strong while the rest is eventual: a stale *timeline* shows an old post (annoying, harmless). A stale *block* shows a blocked person's post to someone who blocked them (a safety/trust failure). So blocks and privacy reads go to an authoritative path even when timelines are served stale.

---

## 13. Migration Playbook (S1) — Evolving Under Load Without Downtime

How the system grows, in order, without a rewrite:

1. **v0 — Pure pull, single DB.** Launch. Post to a table; read = "select posts from people I follow, order by time". Correct, simple, slow. Fine at low scale.
2. **v1 — Add push + timeline cache.** Introduce the fanout queue and per-user timeline cache. Reads now hit the cache; on miss, fall back to the v0 pull (which becomes the rebuild path). Dual-read during rollout: serve from cache, compare against pull in shadow, cut over when match rate is high.
3. **v2 — Carve out celebrities (hybrid).** Add the celebrity classifier and celebrity cache. Stop fanning out for high-out-degree authors; start pulling them at read. Migration is per-author: flip an author to "celebrity", stop pushing, let the read-time pull cover them. Existing pushed copies age out of the capped timeline naturally.
4. **v3 — Skip inactive readers.** Add lazy timeline rebuild on return; stop pushing to dormant users. Pure cost reduction, no API change.
5. **v4 — Ranked feed.** Add the Ranking Service as a read-path stage (§11). No storage migration — chronological is `score = timestamp`. A/B per user, shadow, roll back instantly.
6. **v5 — Geo / multi-region.** Geo-replicate post store and social graph; timeline caches become region-local and rebuildable. Reads served from the nearest region.

The property that makes every step safe: **timelines are derived, so any step that changes how they're built can fall back to "rebuild from post store + graph".** There is never a moment where you risk the source of truth.

---

## 14. Failure Modes — With Recovery

A staff interview lives or dies here. The prompt names four; each gets a detection and a response.

### 14.1 Fanout backlog (queue falls behind)

- **Cause:** a traffic spike, a mis-classified large author, or a slow timeline-cache shard.
- **Detection:** queue depth / propagation-lag P99 alarm.
- **Response:** fanout is async and idempotent, so a backlog only delays *follower visibility*, never the author's ack or reads. Shed by lowering the celebrity threshold (push less, pull more), prioritizing small-author lanes, and letting the durable queue absorb the burst. **Reads stay up the whole time**, serving slightly staler timelines.
- **Why it's safe:** propagation lag is a freshness degradation, not an outage or data loss.

### 14.2 Stale / ghost feed items after delete

- **Cause:** a post is deleted/hidden but its id still sits in millions of materialized timelines.
- **Detection:** N/A — designed out.
- **Response:** **filter on read against the source of truth.** A deleted post is tombstoned in the post store; the read path drops tombstoned ids during hydration (or earlier). We do **not** chase down every timeline to delete the entry — that's an unbounded write. Lazy cleanup trims tombstones from the cache opportunistically. The user never sees a deleted post because the authoritative check happens every read.
- **Hard-delete (legal):** also enqueue a best-effort scrub, but correctness never depends on it completing.

### 14.3 Celebrity hot partition

- **Cause:** one celebrity's post log (or their entry in the celebrity cache) is read by tens of millions of followers at once.
- **Detection:** per-key QPS / shard CPU hotspot.
- **Response:** (1) the celebrity cache is *read-mostly and shared* — one cached copy serves all followers, and it's replicated across read replicas; (2) sub-partition the author's post log by time bucket so the range scan spreads; (3) add a short-TTL local cache at the Feed Service for the hottest celebs. The combination turns "100M readers hit one key" into "100M readers hit a replicated, cached key".
- **Why pull not push here:** pushing a celebrity post would create the *write*-side hot partition (100M inserts) instead; pull + caching is strictly cheaper for read-heavy load.

### 14.4 Privacy / visibility rule drift

- **Cause:** a block or privacy change applied *after* a post was already fanned out, so a materialized timeline still references a now-forbidden post.
- **Detection:** N/A — designed out.
- **Response:** **never trust the materialized copy for visibility.** Every read re-evaluates author privacy + viewer block/mute against the (strongly consistent) social graph. The timeline is only a candidate list. So a block takes effect on the very next read regardless of what's materialized. This is exactly why visibility lives in a strong-consistency island (§12).

### 14.5 Timeline cache shard loss

- **Detection:** shard health / connection errors.
- **Response:** treat as a cache miss. Reads fall back to the pull path (the v0 query) and re-warm the cache. No data loss because the timeline is derived. Worst case: elevated read latency for users on that shard until re-warm.

### 14.6 Fanout worker crash mid-job

- **Response:** the job is still on the durable queue; another worker retries. Idempotent inserts make partial completion safe. No post is lost from any follower's timeline.

---

## 15. Staff-Level Tradeoffs

### 15.1 Cost Model (S2)

| Axis | Push (fanout-on-write) | Pull (fanout-on-read) | Hybrid |
| --- | --- | --- | --- |
| Cost per write | High, ∝ followers | ~free | Bounded (∝ non-celeb followers) |
| Cost per read | ~free | High, ∝ followees, ×200 reads | Low (O(1) + small merge) |
| Storage | High (Σ timelines, ~TBs) | Low (no derived feeds) | Medium |
| **Dominant cost** | write tier + cache memory | read tier CPU (the worst place to pay, given 200:1) | balanced |

The economic argument for hybrid: in a 200:1 read-heavy system, **read cost is multiplied by 200**, so you must keep reads O(1) (push). But push's write cost is unbounded for celebrities, so you cap the tail with pull. Hybrid is the only option that bounds *both* axes. Concretely: a back-of-envelope says timeline-cache memory (~TBs of Redis) and the read tier dominate spend; the celebrity carve-out is what keeps the write/fanout tier from dominating during celebrity events.

### 15.2 Team Boundary Design (S3)

Conway-law cut that matches the data flow:

| Service | Owns | Contract |
| --- | --- | --- |
| **Post Service** | post lifecycle, post store | `createPost`, `getPost`, `deletePost`; emits `PostCreated` event |
| **Social Graph Service** | follow/block/privacy edges, both-direction indexes | `follow`, `block`, `getFollowers`, `getFollowing`, `canView(viewer, author)` |
| **Fanout Service** | the queue + workers, celebrity classification | consumes `PostCreated`, writes timeline cache |
| **Feed Service** | read assembly, hydration, pagination | `getHomeFeed`, `getProfileFeed` |
| **Ranking Service** | candidate scoring, feature join | `rank(viewer, candidates[]) → scored[]`; swappable behind Feed Service |

The clean cut: **Post and Social Graph own the source of truth; Fanout and Feed own derived views.** Ranking is deliberately a separate service behind a narrow `rank()` contract so the ranking team can iterate (models, features, A/B) without touching storage or fanout. This is the org-level expression of "ranking is a read-time overlay".

### 15.3 What Not To Build (S4)

Repeating the non-goals as deliberate scope cuts, because naming them is a staff signal: no global feed consistency, no exact cross-source ordering, no DMs, no model training pipeline, no media bytes, no search, no notifications. Each is a different bucket with a different dominant invariant; pulling them in dilutes the design and burns interview time.

---

## 16. Mental Models To Carry Out Of This Note

1. **Timelines are derived; posts and the graph are the truth.** If a timeline disagrees with the source, the timeline is wrong. Rebuild, don't restore.
2. **Read-heavy means pay at write time** — except where write cost explodes (celebrities), where you flip to read time.
3. **No single fanout strategy. Push the body, pull the tail.** The whole design follows from this split.
4. **Don't treat all users equally.** Celebrities, inactive readers, private accounts, and ranking each break the uniform model in a different way.
5. **Visibility is enforced on read against the source of truth, every time.** Materialized copies are candidate lists, not authorities — that's what kills delete-drift and privacy-drift.
6. **Hydrate last, hydrate little.** Operate on post-id tuples; fetch bodies/media/counters only for the final page.
7. **Ranking is a read-time overlay, not a storage change.** Chronological is just `score = timestamp`. Storage stays ranking-agnostic forever.
8. **Reads must never go down because writes are backlogged.** Fanout is async, idempotent, behind a durable queue; reads serve whatever is materialized.
9. **Cursor pagination, never offset.** Stable under concurrent writes.
10. **Two strong-consistency islands (post store, visibility); everything else heals from them.**

---

## 17. Canonical Prompts (Beat 12)

- Design the Twitter / X home timeline.
- Design the Facebook News Feed.
- Design the Instagram feed / activity feed.
- Design the LinkedIn feed.
- Design a "following" feed for any social product with a power-law follower graph.

All four are the same bucket. The differences are knobs: Twitter's graph is asymmetric with extreme celebrities (hybrid is mandatory); Facebook's friend graph is symmetric and out-degree-capped (push goes further); Instagram leans heavily ranked + media-hydration; LinkedIn weights professional-affinity ranking. The *storage model and fanout decision framework are identical.*

---

## 18. Drill Questions (Beat 13)

- Walk through the write path for a normal user and for a 200M-follower celebrity. Where do they diverge and why?
- A celebrity posts during peak. Trace exactly what happens in the fanout tier and what each follower sees, and when.
- A user blocks someone *after* that person's post was fanned out. Show why the blocked post never appears, citing the consistency model.
- Pick the celebrity threshold. What signals set it, and what happens if you set it too high / too low?
- Evolve the chronological feed to a ranked feed. What changes in storage? (Answer: nothing.) What changes on the read path?
- Size the timeline cache: memory, shard count, eviction policy, cap per user. What store would you pick?
- A post is hard-deleted for legal reasons. How do you guarantee it never appears again without writing to a billion timelines?
- The fanout queue is 10 minutes behind. What do users see? What do you shed first?
- Design stable pagination for a feed that's being written to while the user scrolls.
- 10× scale: where does this break first — read tier, fanout tier, or timeline-cache memory? Defend your answer.
- When would you choose pure pull over hybrid? (Hint: read:write ratio near 1:1, or tiny follower counts.)
- How does the design change for a symmetric friend graph (Facebook) vs an asymmetric follow graph (Twitter)?

---

## 19. References And Further Reading

- Twitter Engineering: "Timelines at Scale" (Raffi Krikorian) — the canonical push/pull/hybrid talk.
- Facebook Engineering: News Feed ranking and "Multifeed" aggregator posts.
- Instagram Engineering: feed ranking and supervised-learning-for-feed posts.
- LinkedIn Engineering: "Feed" / follow-feed ("Concourse") and FollowFeed posts.
- Yao, "Fanout on write vs fanout on read" — the standard framing taught in system design.
- *Designing Data-Intensive Applications* (Kleppmann), Ch. 1 — uses the Twitter timeline as the motivating example for derived data and fanout.
- Snowflake id scheme (Twitter) — time-sortable distributed id generation.
