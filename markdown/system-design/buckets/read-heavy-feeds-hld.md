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

## 3.5. Progressive Walkthrough — From 1K Users to 1B Reads/Day

Before we jump into entities and access patterns, let's build the feed **one order of magnitude at a time**, using a single running example — **Pixie Social**, the following-feed inside Pixie's photo-sharing product (same fictional universe as [`distributed-rate-limiter-hld`](../distributed-rate-limiter-hld.md), [`object-storage-hld`](../object-storage-hld.md), [`ride-matching-hld`](../ride-matching-hld.md), and [`notification-system-hld`](notification-system-hld.md)).

At each phase, the same three questions:

1. **What do we want** at this scale?
2. **What is the simplest correct design** that answers it?
3. **What single thing breaks** and forces the next phase?

Every phase keeps the API contract identical (`GET /feed?cursor=…`). Only the implementation under it changes. That stability is the point.

### Phase axes at a glance

| Phase | DAU | Posts / day | Peak feed reads/s | Read : write | Design in one line |
| --- | --- | --- | --- | --- | --- |
| **1 · Small** | 1 K | 1 K | 30 | 30 : 1 | Pull. Single Postgres. `posts JOIN follows`. |
| **2 · Medium** | 1 M | 100 K | 30 K | 300 : 1 | Push. Redis ZSET timeline cache. Async fanout queue. |
| **3 · Large** | 100 M | 500 M | 1.2 M | 200 : 1 | Hybrid. Push body + pull celebrity tail. Ranking on read. |
| **4 · Prod-grade** | 300 M+ (global) | 1 B+ | 5 M | 200 : 1 | Multi-region derived caches. Two strong-consistency islands. Priority lanes. Disaster-rebuild from source of truth. |

Notice the read : write ratio is roughly stable across phases — the workload is *intrinsically* read-heavy, not accidentally so. That is what forces the design to keep amortizing work into the write path.

---

### Phase 1 — Small Scale (1K users): "Just query the database"

**What we want.** A user opens the app, hits `GET /feed`, sees the newest posts from accounts they follow, paginated by time.

**Simplest correct design.** One Postgres. Two tables. One query on read.

```sql
-- Tables
CREATE TABLE posts   (post_id BIGINT PK, author_id BIGINT, body TEXT, created_at TIMESTAMPTZ);
CREATE TABLE follows (follower_id BIGINT, followee_id BIGINT, PRIMARY KEY (follower_id, followee_id));
CREATE INDEX ON posts (author_id, created_at DESC);

-- Read path
SELECT p.*
FROM   posts p
JOIN   follows f ON f.followee_id = p.author_id
WHERE  f.follower_id = :viewer
ORDER  BY p.created_at DESC
LIMIT  50;
```

```mermaid
flowchart LR
  U["User"] --> API["Feed API"]
  API --> DB[("Postgres<br/>posts + follows")]
  DB -- "JOIN + ORDER BY + LIMIT" --> API
  API --> RESP["Page of 50 posts"]
```

**Why it works at 1K DAU.**
- 30 reads/s and ~0.01 writes/s. A single Postgres handles both trivially.
- The average user follows a hundred accounts; the JOIN scans a few thousand rows, uses the `(author_id, created_at)` index, returns in <20 ms.
- Nothing is derived. If the DB is up, the feed is correct. If it's down, everything is down — that's fine, it's one machine, and downtime affects 1K people.

**What breaks going to 1M DAU.**
- **Fanout on read explodes.** At 30 K reads/s, that JOIN becomes `30 K reads/s × ~100 followees × ~10 rows` = tens of millions of row-fetches per second. Postgres tips over.
- Every refresh **redoes identical work** — Alice opens the app 20× today, and each time Postgres re-joins her 100 followees. In a read-heavy world, that repetition is the enemy.
- Nothing is cached that a user actually wants: *their own timeline*.

The pull-on-read pattern is fine for a hobby app. It cannot survive one order of magnitude of readers.

---

### Phase 2 — Medium Scale (1M DAU): "Materialize the answer"

**What we want.** Home-feed page in P99 < 400 ms at 30 K reads/s. The author sees their own post in <1 s; followers can see it a few seconds later.

**The one big idea.** Reads outnumber writes by ~300 : 1, so **pay at write time**. Every time an author publishes, expand `followers:{author}` and prepend the `post_id` to each follower's already-computed timeline. Reads become one range read from a per-user cache.

**Simplest correct design (five moving parts).**

1. **Post Store** — Postgres, still. Authoritative for post bodies. `(author_id, post_id)` clustered.
2. **Social Graph** — Postgres. Two indexes: `followers:{u}` (for push) and `following:{u}` (for later — we'll need it in Phase 3).
3. **Fanout Queue** — Kafka. On post-created, publish one job per post. Durable + at-least-once.
4. **Fanout Workers** — read the job, load `followers:{author}`, `ZADD post_id → timeline:{follower}` in Redis. Idempotent by post_id.
5. **Timeline Cache** — Redis ZSET, capped at ~800 entries per user (`ZREMRANGEBYRANK` after every insert to trim the tail). The score is `post_id` (Snowflake, time-sortable).

```mermaid
flowchart LR
  A["Author"] --> POSTAPI["Post API"]
  POSTAPI --> POSTS[("Post store<br/>(Postgres)")]
  POSTAPI --> Q["Fanout queue<br/>(Kafka)"]
  Q --> FW["Fanout workers"]
  FW -- "for each follower: ZADD" --> TC[("Timeline cache<br/>(Redis ZSET)")]
  R["Reader"] --> FEEDAPI["Feed API"]
  FEEDAPI -- "ZRANGE timeline:{uid} 0 49" --> TC
  FEEDAPI -- "hydrate bodies for 50" --> POSTS
  FEEDAPI --> RESP["Page + cursor"]
```

**Why it works at 1M DAU.**
- **Reads are O(1).** One `ZRANGE` and one bulk `SELECT` — sub-10 ms warm.
- **Writes are bounded.** Average user has ~200 followers, so each post is ~200 inserts spread across Redis shards — cheap, batchable, and the author's ack doesn't wait for any of it.
- **Author read-your-writes is free.** The author's own view can read straight from the post store or a local write-through cache; the fanout can catch up asynchronously.
- **Fanout is idempotent.** Retries are safe because `ZADD` by `post_id` is a no-op on duplicate.
- **Rebuild is trivial.** Drop the timeline cache and the workers repopulate it from `posts × follows` — the same query as Phase 1. The cache is a hint, not a source of truth. This principle survives every future phase (§6).

**What breaks going to 100M DAU.**
- **Celebrities.** One user with 100 M followers posts. That is 100 M inserts. Even at 200 K inserts/s per shard, it's ~8 minutes of fanout for a single post — during which the fanout tier is starved for everyone else's posts (head-of-line blocking).
- **Inactive users.** 60% of a follower set hasn't opened the app in weeks. We're materializing feeds nobody will read — that's a majority of the fanout budget wasted.
- **Ranking.** Chronological is fine at 1M; at 100M, engagement drops because the feed is 90% low-quality posts. Product wants a *ranked* feed.
- **Privacy drift.** A user blocks someone whose post was already fanned out. The block must take effect on the next read, but the `post_id` is still sitting in the materialized timeline.

The uniform push model has one setting; the real world has four populations that don't fit.

---

### Phase 3 — Large Scale (100M DAU): "One strategy per population"

**What we want.** 1.2 M feed reads/s at P99 < 400 ms. Celebrity posts should not degrade normal-user fanout. Ranked feed. Blocks/privacy take effect instantly. All while the API contract stays identical.

**The one big idea.** No single fanout strategy fits the power-law follower distribution. **Push for the body, pull for the tail** — and stop wasting work on readers who aren't reading.

Each break of Phase 2 is a specific move (each links to the section that proves it out):

| Symptom (from Phase 2) | Phase 3 move | Section that owns it |
| --- | --- | --- |
| Celebrity write amplification | Hybrid: no push for authors above threshold; pull them at read | §8 Fanout Decision |
| Dead-reader fanout waste | Skip pushing to inactive users; lazy rebuild on return | §8.5 |
| Chronological feed too noisy | Ranking Service as a **read-time overlay**, storage unchanged | §11 |
| Block/delete drift | Visibility re-checked on read against the source of truth | §14.4 |
| Fanout HOL blocking | Priority lanes on the queue (small-author lane, throttled celeb-mistake lane) | §9 |
| Offset pagination skipping under writes | Cursor pagination on `(score, post_id)` | §10 |

**The design, split into a write path and a read path.**

```mermaid
flowchart LR
  subgraph WRITEPATH ["Write path"]
    A["Author"] --> CLS["Classifier<br/>celeb? active-followers?"]
    A --> PS[("Post store")]
    CLS -- "normal + active only" --> Q["Fanout queue<br/>priority lanes"]
    Q --> FW["Fanout workers"]
    FW --> TC[("Timeline cache<br/>Redis ZSET, capped 800")]
    CLS -- "celebrity: no push" --> CC[("Celebrity cache<br/>recent posts, shared, read-mostly")]
  end
  subgraph READPATH ["Read path"]
    R["Reader"] --> FS["Feed Service"]
    FS -- "range read timeline:{uid}" --> TC
    FS -- "pull recent posts for celebs in following:{uid}" --> CC
    FS --> MRG["Merge + dedup by post_id"]
    MRG --> VIS["Visibility check<br/>vs social graph (strong)"]
    VIS --> RNK["Ranking Service<br/>candidate to score"]
    RNK --> TOPK["Top-K (~50)"]
    TOPK --> HYD["Hydrate bodies, media, counters<br/>for K survivors only"]
    HYD --> RESP["Page + stable cursor"]
  end
```

**Why it works at 100M DAU.**
- **The write cost is bounded** — even the worst celebrity does not push. Pull cost stays flat because a reader follows only a handful of celebs, and those posts sit in a shared, hot celebrity cache with ~100% hit rate (the same post is read by tens of millions).
- **The read tier stays O(1)** — one range read + a tiny merge with the celeb tail + one visibility check + a ranking pass on ~200 candidates. Hydration happens **only for the final page of ~50** (§10). This is where 200:1 read economics is banked.
- **Ranking is free to iterate** — because the timeline cache stores post-ids, not rendered pages, the Ranking Service can be redeployed A/B without touching storage or fanout. Chronological is just `score = timestamp` (§11).
- **Privacy is correct by construction** — every read re-evaluates against the (strong-consistency) social graph. Even a block applied one millisecond ago hides the post on the very next read (§12, §14.4).
- **Fanout backlog is a freshness issue, not an outage** — reads keep serving from whatever is already materialized (§14.1).

**What breaks going to 1B / global.**
- **Cross-region latency.** A follower in Frankfurt reading a post authored in São Paulo can't cross the Atlantic on every read. The timeline cache must be **region-local**.
- **Provider / region failure.** If the timeline-cache region goes dark, reads must degrade to a pull fallback — not to a 5xx.
- **Blocklist / GDPR delete** must propagate globally *and* be enforceable everywhere within seconds.
- **Celebrity storm during peak** — one celeb, 500 M followers, 1 M reads/s hitting the celebrity cache for a single key. Even a shared cache can hot-shard.
- **Ranking feature freshness** — features need to be fresh globally, but the model server can't be a single-region SPOF.

---

### Phase 4 — Production Grade (300M+ global, 1B posts/day, 5M reads/s)

**What we want.** Every guarantee from Phase 3, evaluated **from any region**, surviving **any single region loss**, respecting **legal deletes and blocks globally**, at P99 < 400 ms.

**The one big idea.** Keep the two strong-consistency islands (post store, visibility-relevant graph) and make **everything else region-local, rebuildable, and fail-open**. When something breaks, the derived views absorb the damage — the source of truth is never risked.

The nine engineered responses (each links to the section that owns it):

| Concern | Move | Section |
| --- | --- | --- |
| Cross-region read latency | Region-local timeline cache + region-local celeb cache | §13 (v6) |
| Post durability + global replication | Post store replicated async across regions; strong within region | §12 |
| Block / privacy propagation | Social-graph writes synchronously to a small strongly-consistent core; reads go there for visibility every time | §12, §14.4 |
| GDPR / legal hard delete | Tombstone at source; read path drops tombstones; best-effort scrub of caches (correctness never depends on scrub) | §14.2 |
| Celebrity storm | Sub-partition celeb post log by time bucket; multi-tier cache (regional → per-DC → per-Feed-Service local) | §14.3 |
| Fanout HOL blocking | Multiple priority lanes (small-author, medium, throttled-large, retry) | §9 |
| Ranking model rollout | A/B and shadow the Ranking Service per user; instant rollback because it's a read-time overlay | §11.3 |
| Feature freshness | Regional feature store with async cross-region replication; ranker degrades to chronological on feature miss | §12 (fail-open row) |
| Cache region loss | Fallback to Phase-1 pull (`posts JOIN follows`) — slower, but correct, and reads stay up | §14.5 |

```mermaid
flowchart TB
  subgraph CORE ["Global strong-consistency islands"]
    PS[("Post store<br/>sharded + async cross-region replication")]
    SG[("Social graph<br/>strong on blocks/privacy edges")]
  end
  subgraph USREG ["us-east region"]
    QUS["Fanout queue<br/>priority lanes"]
    FWUS["Fanout workers"]
    TCUS[("Timeline cache<br/>US shards")]
    CCUS[("Celeb cache<br/>US, sub-partitioned by time bucket")]
    FSUS["Feed Service"]
    RKUS["Ranking Service<br/>US"]
    FFUS[("Feature store<br/>US")]
  end
  subgraph EUREG ["eu-west region"]
    QEU["Fanout queue"]
    FWEU["Fanout workers"]
    TCEU[("Timeline cache<br/>EU shards")]
    CCEU[("Celeb cache<br/>EU, sub-partitioned")]
    FSEU["Feed Service"]
    RKEU["Ranking Service<br/>EU"]
    FFEU[("Feature store<br/>EU")]
  end
  PS -. "async replicate posts + tombstones" .-> CCUS
  PS -. "async replicate posts + tombstones" .-> CCEU
  SG == "synchronous read for visibility" ==> FSUS
  SG == "synchronous read for visibility" ==> FSEU
  QUS --> FWUS --> TCUS
  QEU --> FWEU --> TCEU
  FSUS --> TCUS
  FSUS --> CCUS
  FSUS --> RKUS --> FFUS
  FSEU --> TCEU
  FSEU --> CCEU
  FSEU --> RKEU --> FFEU
```

**Why this holds under real failure.**
- Lose an **entire region**: Feed Service in the surviving region serves its own users normally. Fanout for the lost region backfills when it returns; readers in the lost region are redirected. The source of truth never left the surviving side.
- Lose the **timeline cache** for a region: Feed Service degrades to the Phase-1 pull for that region. Elevated latency, no data loss, no ghost items — because visibility was never trusted from the cache anyway.
- **Legal delete** issued globally: tombstone lands in the post store, replicates async; every read (any region) sees the tombstone via the strong-consistency post-store lookup at hydration, drops the row. Scrub is opportunistic.
- **Celebrity storm** (a global superstar posts): the post lands in the celeb cache of every region; sub-partitioning by time bucket spreads the range-scan; per-Feed-Service local caching absorbs the last mile. Zero pushes anywhere.
- **Ranking model regresses** in an A/B: flip one flag, degrade to chronological (`score = timestamp`), continue serving. No storage change, no rollback risk.

### Carrying it forward

Compressed to one picture — the same API, four implementations under it:

```text
Phase 1                Phase 2                Phase 3                       Phase 4
Postgres JOIN   -->    Push + Redis    -->    Push body, pull celeb  -->    Multi-region islands
(1K DAU)               (1M DAU)               + rank on read                 + fail-open caches
                                              (100M DAU)                     (1B reads/day)
```

Three principles survive every transition. Committing to them at Phase 1 is what lets the design absorb 6 orders of magnitude without a rewrite:

1. **Timelines are derived; posts and the graph are the truth.** Every phase adds a derived view; none touch the two islands.
2. **Pay at write time, then flip at the tail.** Push amortizes reads; hybrid caps the celebrity blowup.
3. **Enforce visibility on read, always.** The materialized copy is a candidate list — never an authority.

These three are the same three claims from the *Interview Positioning* box at the top of this doc. The progressive walkthrough is what makes them earned rather than asserted.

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

This is the spine of the whole design. Every phase in §3.5 added a new derived view (timeline cache in Phase 2, celeb cache in Phase 3, region-local twins in Phase 4) while the two islands — the post store and the visibility-relevant part of the social graph — never changed. That's not a coincidence; it's the property that let the design absorb six orders of magnitude without a rewrite.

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

The keys are where the design becomes concrete. Get these wrong and the celebrity/hot-partition problem becomes unfixable.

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

This is where junior, senior, and staff answers diverge. The junior answer is "push". The senior answer is "push, but pull for celebrities". The staff answer walks all three options, names the cost on each axis, and *commits with a rule for when each applies*. This is the formal treatment of the Phase 2 → Phase 3 transition in §3.5: pure push was the right call at 1M DAU and became a self-inflicted wound at 100M once the power-law tail showed up.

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

This is the hot path: ~1.2M/s, latency-critical. It is where the hybrid model pays off. The eight-step trace below is the fully-annotated version of the Phase 3 "read path" side of the split diagram in §3.5 — same shape, now with the exact operations named.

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

This is the explicit staff signal the prompt asks for: **show how the feed evolves from chronological to ranked without rewriting the storage model.** Concretely, this is the Phase 2 → Phase 3 upgrade that §3.5 introduced: ranking arrives as a *read-time overlay*, and the fact that storage stays untouched is the whole reason the migration is safe under load.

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

This is the same evolution as §3.5's four phases, retold at the version-number level of an operator rolling it out. The mapping: v0 = Phase 1, v1 = Phase 2, v2 = v3 = Phase 3 mechanics, v4 = the ranking overlay motivated in Phase 3, v5 = Phase 4 geo. How the system grows, in order, without a rewrite:

1. **v0 — Pure pull, single DB.** Launch. Post to a table; read = "select posts from people I follow, order by time". Correct, simple, slow. Fine at low scale.
2. **v1 — Add push + timeline cache.** Introduce the fanout queue and per-user timeline cache. Reads now hit the cache; on miss, fall back to the v0 pull (which becomes the rebuild path). Dual-read during rollout: serve from cache, compare against pull in shadow, cut over when match rate is high.
3. **v2 — Carve out celebrities (hybrid).** Add the celebrity classifier and celebrity cache. Stop fanning out for high-out-degree authors; start pulling them at read. Migration is per-author: flip an author to "celebrity", stop pushing, let the read-time pull cover them. Existing pushed copies age out of the capped timeline naturally.
4. **v3 — Skip inactive readers.** Add lazy timeline rebuild on return; stop pushing to dormant users. Pure cost reduction, no API change.
5. **v4 — Ranked feed.** Add the Ranking Service as a read-path stage (§11). No storage migration — chronological is `score = timestamp`. A/B per user, shadow, roll back instantly.
6. **v5 — Geo / multi-region.** Geo-replicate post store and social graph; timeline caches become region-local and rebuildable. Reads served from the nearest region.

The property that makes every step safe: **timelines are derived, so any step that changes how they're built can fall back to "rebuild from post store + graph".** There is never a moment where you risk the source of truth.

---

## 14. Failure Modes — With Recovery

A staff interview lives or dies here. The prompt names four; each gets a detection and a response. Every one of these was previewed in §3.5's Phase-3 and Phase-4 "what breaks" rows — the sections below are the formal treatment of the same failure modes, now with the recovery mechanism named.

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
