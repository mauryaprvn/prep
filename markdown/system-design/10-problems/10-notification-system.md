# Notification System

## Interview Positioning

The interviewer is not testing whether you can draw a queue. They are testing whether you can **deliver one logical event across channels that each have different delivery semantics, failure modes, and rate limits — without spamming the user, double-sending an OTP, or letting a dead email provider stall push notifications.**

A staff-level answer threads three claims through the whole hour:

> 1. **"Notification" hides two invariants — say which you're designing.** *WHEN* (fire a job at time T — a scheduler/timing-wheel problem) is separate from *HOW/WHERE* (get this to the user across push/email/SMS/in-app). This note is the **delivery** system; the scheduler is a different bucket. Conflating them is the first trap.
> 2. **The channels are the problem, not the pipeline.** The shared pipeline (filter → dedup → render → fan out) is easy. The hard, channel-specific parts — push-token churn, email suppression/reputation, SMS cost and legally-mandated opt-out, in-app being a feed — are where the design earns its keep.
> 3. **At-least-once + idempotency, batched for humans, laned by priority.** Delivery is at-least-once with an idempotency key so retries don't double-send; noise is collapsed into digests; and a critical lane (OTP/2FA) bypasses all batching and quiet hours.

This note is bucket **B14 (delivery flavor)** ([prompt index](../12-curriculum/03-prompt-index.md)); it depends on F9 messaging/streams and F10 reliability, and explicitly **complements** the scheduler/timing-wheel HLD ([Workflow Engine As A Service](11-workflow-engine-as-a-service.md)) rather than duplicating it.

---

## 0. The Trap: One Channel, or a Scheduler, Pretending to Be a Notification System

Spend the first two minutes here — there are actually *two* traps, and naming both separates senior from staff.

**Trap A — designing a scheduler.** Many candidates hear "notification system" and design timing wheels and "fire N jobs at T." That's the *when* — a real problem, but a different bucket ([workflow-engine HLD](11-workflow-engine-as-a-service.md)). The notification *delivery* problem starts *after* something (an event or a fired schedule) says "notify user U now."

**Trap B — designing one channel and calling it done.** "Send a push via FCM" ignores that the same event may go to email, SMS, and an in-app inbox, each of which:

- **fails differently** — a push token silently expires; an email hard-bounces and tanks your sender reputation; an SMS costs money and is legally bound by STOP/opt-out; an in-app notification is really a feed write.
- **is rate-limited differently** — APNs vs an email domain's reputation throttle vs an SMS carrier's throughput cap.
- **needs different content** — a 4-line email, a 160-char SMS, a tiny push payload, a rich in-app card.

The realities that break the naive model:

| Reality | What breaks | The fix |
| --- | --- | --- |
| **"When" vs "how"** | designing a scheduler, not a deliverer | split them; this note is delivery (§7) |
| **Per-channel failure** | one channel's quirk corrupts the whole send | isolate behind per-channel adapters (§8, §10) |
| **Notification fatigue** | 50 "X liked your post" → uninstall | dedup + digest + frequency caps (§11) |
| **Retries double-send** | a re-tried OTP arrives twice | at-least-once + idempotency key (§13) |

If the design is "a queue and a `sendPush()`," push back immediately — that's the senior-vs-staff line.

---

## 1. Requirements

### Functional

- Accept a **notification event** ("notify user U about X") from many producer services.
- Resolve the user's **channel preferences** and deliver via one or more of **push, email, SMS, in-app**.
- Respect **user preferences**: per-category opt-ins, **quiet hours**, **frequency caps**, unsubscribe/opt-out.
- **Dedup** repeated events and **digest/batch** high-volume low-value ones ("X and 49 others…").
- **Priority lanes**: transactional/critical (OTP, 2FA, security) bypass batching and quiet hours; bulk/marketing can wait and batch.
- **Templating + localization** per channel and locale.
- Track **delivery status** (sent/delivered/failed/opened) via provider receipts.
- **Retry** transient failures; **DLQ** the rest; **fail over** providers.

### Non-Functional

- **Critical-path latency:** OTP/2FA/security P99 within **seconds**. Bulk: minutes is fine.
- **Delivery guarantee:** **at-least-once with idempotent send** — never lose a critical notification; never double-send (especially OTP/SMS — real money + bad UX).
- **Throughput:** millions of notifications/min at peak (a viral event, a marketing blast); must absorb spikes without dropping critical traffic.
- **Isolation:** one channel/provider failing (email provider down) must **not** stall other channels.
- **Availability:** producers fire-and-forget into a durable queue; the pipeline drains asynchronously.
- **Cost-aware:** SMS costs real money per message; the design must let you control/route spend.

### Explicit Non-Goals (S4 — What Not To Build)

- **The scheduler / "fire at time T".** Timing wheels, cron, "remind me in 3 days" — that's the [workflow-engine/scheduler HLD](11-workflow-engine-as-a-service.md). We consume its triggers.
- **The realtime transport for in-app.** Live "buzz the open app" delivery is B2 (realtime messaging); we *write the inbox* and hand the live push to B2.
- **The in-app inbox feed itself** as a ranking/storage problem — that's a B1 read-heavy feed; we produce into it.
- **Building APNs/FCM/SMTP/carrier infra.** We integrate providers, we don't reimplement them.
- **Content/ML for *what* to notify** (recommendations deciding to ping you) — that's B16; we deliver what we're told to.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. These materially change the design:

| Question | Why it changes the design |
| --- | --- |
| **Which channels, and is this transactional or marketing?** | OTP/security (transactional) → low latency, high reliability, bypass batching. Marketing → batch, throttle, strict opt-out, cost-controlled. Very different SLAs. |
| **Who decides the channel — user preference or sender?** | Preference-driven → a preference service + fallback ladder (push → email if no push). Sender-pinned → simpler routing. |
| **What's the dedup / digest policy?** | "Every event is its own notification" vs "collapse 50 likes into one digest" changes the whole batching layer and the user's inbox volume. |
| **Required delivery guarantee?** | At-least-once + idempotent is the default. "Best-effort" (marketing) lets you shed under load; "must deliver" (OTP) needs dedicated capacity + failover. |
| **Quiet hours / frequency caps / regulatory (GDPR/TCPA/CAN-SPAM)?** | Forces timezone-aware quiet hours, hard opt-out enforcement, and audit trails — legal, not optional, for email/SMS. |
| **Expected volume + spike shape?** | A marketing blast or viral event drives the queue/worker sizing and the need to protect the critical lane from bulk floods. |
| **Do we need delivery/open receipts and analytics?** | Drives the receipt-ingestion + observability subsystem and per-channel metrics. |

---

## 3. Sizing — Spiky, Channel-Skewed, Cost-Asymmetric

The anchor: 500M users × ~40 notifications/user/day ≈ **20B notifications/day**.

**Traffic** (1 day ≈ 100K s):

```text
20 B/day ÷ 100 K ≈ 200 K/s average
Spike shape: a marketing blast or viral event = 10–100× ⇒ multi-M/s bursts
  workers drain ~200–500 K/s ⇒ a 10-min 2 M/s blast queues ~1 B events
  ⇒ the queue is a shock absorber BY DESIGN: bulk waits, critical never does
```

**Cost asymmetry** — the multiplication that makes routing a budget decision:

```text
in-app ≈ free (a feed write)     push ≈ ~free (APNs/FCM)
email  ≈ fractions of a cent     SMS  ≈ ~1¢ each
If even 1% of 20 B/day routed to SMS: 200 M × $0.01 = $2 M/day
⇒ "prefer push, fall back to email, SMS only for critical" is simultaneously
  a UX rule and a spend cap
```

**Device tokens:**

```text
500 M users × ~2 devices = 1 B tokens; several % go stale every month
  = tens of millions of dead tokens/month
⇒ token cleanup from provider feedback is a first-class job, not an afterthought
```

Two headline insights:

1. **The pipeline is spiky and must shed *bulk*, never *critical*.** Sizing is about absorbing 10–100× bursts (marketing/viral) in a durable queue while keeping OTP latency flat. That's what the priority lanes (§11) are for.
2. **Cost is channel-asymmetric.** In-app/push are nearly free; SMS is real money. So routing ("prefer push, fall back to email, use SMS only for critical") is simultaneously a UX and a cost decision.

---

## 3.5 Progressive Walkthrough — From 10K Users to 1B Notifications/Day

> The rest of this HLD presents the finished design. To build intuition, we first grow that design step by step using one running example. Each phase introduces one new constraint, shows what breaks in the previous solution, then evolves the architecture. Skim this section linearly; the deep dives later will then read as elaborations rather than new ideas.

We continue with **Pixie**, the photo-sharing product we used in the [object-storage](08-object-storage.md) and [distributed-rate-limiter](01-distributed-rate-limiter.md) HLDs. Pixie needs to tell users that someone liked their photo, that a friend joined, that a 2FA code is waiting, and that a marketing campaign is live. We grow the notification system through four phases — each one keeps everything that worked and only changes what the next constraint forces us to change.

### Phase summary

| Phase | Scale | What we add | What we keep from the previous phase | What breaks next |
| --- | --- | --- | --- | --- |
| **1 — Small Scale** | 10K users, push only, low volume | Inline `sendPush()` from the app server | — (greenfield) | The app blocks on the provider; one bad provider call stalls product code |
| **2 — Medium Scale** | 1M users, multi-channel (push + email + SMS + in-app) | Durable ingest queue, worker pool, **per-channel adapters**, basic retry | Phase 1's single-channel send becomes one of four adapters | A marketing blast spams users; OTPs get stuck behind 50M "X liked your post" sends; failed retries double-send SMS |
| **3 — High Scale** | 100M users, billions/day | Eligibility (prefs + quiet hours + suppression + frequency caps), dedup + digest, **priority lanes** (critical vs bulk), **idempotency ledger**, receipts + token hygiene | The same pipeline shape; adapters now have first-class retry/DLQ rules | One provider's outage takes a whole channel down; the idempotency store becomes a hot key under a viral event; regional users complain about latency |
| **4 — Hyperscale** | 1B users, multi-region, regulated | **Per-region** pipelines, **provider failover + circuit breakers**, dedicated **critical-lane capacity**, async cross-region replication of preferences/suppression, full hygiene (token cleanup, reputation monitoring) | Everything from Phase 3, sharded by region | (We're now at staff-level depth; further scale is sizing, not structure) |

---

### Phase 1 — Small Scale: 10K users, one channel

**What we want.** Pixie has 10K beta users on iOS. When a user gets a like, ping their phone. That's it — no email, no SMS, no in-app inbox, no marketing campaigns.

**Simplest correct solution.** The app server, after writing the `Like` row, calls a `sendPush(user, message)` helper that hits APNs synchronously. One process, one channel, one provider, no queue.

```mermaid
flowchart LR
  U["User likes a photo"] --> API["Pixie API server"]
  API --> DB[("Photos DB")]
  API --> PUSH["sendPush(user, msg)"]
  PUSH --> APNS["APNs (Apple)"]
  APNS --> DEV["Recipient device"]
```

**Why this works at 10K users.** Daily volume is in the thousands — well within the API server's spare cycles. The product team ships fast, no infra to operate.

**What breaks at the next scale step.**

- A slow APNs response **blocks the API request** that triggered it — user's `Like` POST hangs for 2 seconds.
- The instant Pixie ships Android, that synchronous call becomes "if iOS call APNs, else call FCM" — and now your product code branches on platform.
- Marketing wants to send an email digest. You can't squeeze SMTP into the `Like` handler.
- A 5xx from APNs **loses the notification entirely** — no retry, no queue, gone.

One channel and a trickle of volume are the only conditions under which the inline call holds up. Phase 2 puts a durable queue between the producer and the provider.

---

### Phase 2 — Medium Scale: 1M users, multi-channel

**What we want.** Pixie now runs on iOS + Android + email + SMS. Producers — the Likes service, the Auth service (for OTPs), Marketing — all emit "notify user U about X" events. Volume is ~50M notifications/day, spiky around marketing pushes.

**Simplest correct solution.** Producers fire-and-forget into a **durable queue**. A pool of **worker** processes pulls events and dispatches to one of four **channel adapters** — push (APNs+FCM), email (SES/SendGrid), SMS (Twilio), in-app (a feed write into B1). Each adapter owns its provider's protocol, retries on transient errors, and respects per-provider rate limits.

```mermaid
flowchart LR
  P1["Likes service"] --> Q[("Ingest queue (durable)")]
  P2["Auth (OTP)"]   --> Q
  P3["Marketing"]    --> Q
  Q --> W["Worker pool"]
  W --> ADAPT["Channel routing"]
  ADAPT --> AP["Push adapter"]
  ADAPT --> AE["Email adapter"]
  ADAPT --> AS["SMS adapter"]
  ADAPT --> AI["In-app adapter"]
  AP --> APNS["APNs / FCM"]
  AE --> SMTP["Email provider"]
  AS --> CARR["SMS carrier"]
  AI --> INBOX[("Per-user inbox (B1)")]
```

**What changed vs Phase 1, and why.**

- **Decoupling** — the producer no longer waits on a provider. The `Like` handler returns in milliseconds even when APNs is slow.
- **Per-channel adapters** — adding email/SMS is a new adapter, not a branch inside product code. Failure isolation is automatic: a Twilio outage backs up the SMS adapter only.
- **Basic retry** — each adapter retries transient errors (5xx, throttling) with exponential backoff. A permanent error (bad token) gets dropped from this naive design.

**Why this works at 1M users.** ~50M notifications/day ÷ 86,400s ≈ 600/sec average. A modest worker pool handles it. The queue absorbs marketing-blast spikes.

**What breaks at the next scale step.**

- **Notification fatigue.** When a viral photo gets 10K likes, the photo's owner gets 10K push notifications. The user uninstalls.
- **Bulk floods critical.** A marketing blast piles 5M emails into the queue. An OTP fired one second later sits behind all of them — login latency goes from 2 seconds to 10 minutes.
- **Retries double-send.** The queue redelivers a half-acked SMS; the carrier sends the OTP twice; the user's account gets charged twice for the OTP gate.
- **No respect for users (or the law).** No opt-outs, no quiet hours, no suppression — sending to a user who replied STOP is a TCPA violation.
- **Tokens accumulate.** Reinstalled-app tokens stay in the registry forever; push throughput is wasted on dead devices.

Phase 3 is where the pipeline starts making decisions about a send instead of only moving it: eligibility checks against preferences, quiet hours and suppression; dedup and digesting, so 10K likes become one notification; separate lanes, so bulk cannot delay critical; and an idempotency ledger that makes at-least-once delivery safe. Delivery receipts and token cleanup arrive with them.

---

### Phase 3 — High Scale: 100M users, billions of notifications/day

**What we want.** Pixie at 100M users, ~10B notifications/day, mix of marketing blasts, OTPs, social activity, fraud alerts. Quiet hours respected per timezone. No double-send on OTP. A viral event must not delay a login code.

**Simplest correct solution.** Layer four mechanisms onto the Phase 2 pipeline — none of them change the producer contract.

| Symptom (Phase 2) | Move (Phase 3) | Section that proves it |
| --- | --- | --- |
| Fatigue from 10K likes on a viral post | Dedup + digest: collapse same `(user, type)` into "X and 49 others" over a rolling window | §11 |
| Marketing blast blocks OTP | **Priority lanes**: critical and bulk on separate queues with separate worker capacity; bulk is sheddable | §11 |
| User receives OTP twice on retry | **Idempotency ledger** keyed by `hash(event_id, user_id, channel)`; seen → no-op | §13 |
| Marketing email goes to opted-out user | **Eligibility check** reads strongly-consistent preferences + fail-closed suppression list before render | §9 |
| Push at 3am Tokyo because the worker is in Virginia | **Timezone-aware quiet hours** in eligibility; defer or drop unless critical | §9 |
| Wasted sends to dead tokens | Provider feedback feeds **token hygiene** job; receipts feed **delivery analytics** | §10.1, §13 |

```mermaid
flowchart LR
  IN["Ingest queue (durable)"] --> ELIG["Eligibility: prefs / quiet hours / caps / suppression"]
  ELIG -->|"drop if opted-out or in quiet hours"| X["Discard / digest later"]
  ELIG --> DEDUP["Dedup + digest (rolling window)"]
  DEDUP --> SPLIT{"Priority?"}
  SPLIT -->|"critical (OTP, 2FA, security)"| LC[("Critical lane queue")]
  SPLIT -->|"bulk (marketing, social)"| LB[("Bulk lane queue")]
  LC --> WC["Critical worker pool (dedicated capacity)"]
  LB --> WB["Bulk worker pool (sheddable)"]
  WC --> RENDER["Template + localize"]
  WB --> RENDER
  RENDER --> IDEMP{"Idempotency ledger: seen key?"}
  IDEMP -->|"yes"| NOOP["No-op"]
  IDEMP -->|"no, mark + send"| FAN["Per-channel adapters"]
  FAN --> APUSH["Push (APNs/FCM)"]
  FAN --> AEM["Email"]
  FAN --> ASM["SMS"]
  FAN --> AIN["In-app inbox (B1)"]
  APUSH --> REC["Receipt webhook ingest"]
  AEM --> REC
  ASM --> REC
  REC --> LEDG[("Delivery ledger + analytics")]
  REC --> HYG["Token + suppression hygiene"]
```

**A single event traced through Phase 3:**

1. Likes service publishes `{event_id, user_id=U42, type=LIKE, dedup_key=photo:9821, priority=bulk}`.
2. Eligibility loads U42's prefs: opted into LIKE on push + in-app, opted out of LIKE on email. It's 11pm in Tokyo where U42 lives — *defer push to the morning, write the in-app inbox now*.
3. Dedup sees `(U42, LIKE, photo:9821)` already has 48 likes pending in the rolling window — it merges this into the digest, doesn't fire a new push.
4. At the digest's flush time, the priority lane is **bulk**; the bulk worker pulls the event, renders the "X and 48 others liked your photo" template in U42's locale.
5. The idempotency check on `hash(event_id, U42, push)` is new → mark + send. The push adapter ships to APNs/FCM with an idempotency token; the receipt comes back delivered; the delivery ledger records it.
6. If APNs responds 410 `Unregistered`, the hygiene job prunes U42's stale token. No retry.

**A critical event in the same window:** an OTP for U42 takes the **critical lane**, bypasses dedup + quiet hours + frequency caps, goes through immediately on dedicated capacity. A 5M-message marketing blast running on the bulk lane cannot delay it.

**Why this works at 100M users.** Critical SLO is protected by isolated capacity; bulk is allowed to back up. Idempotency turns at-least-once retries into a safe pattern. Eligibility-before-render means wasted work is capped. Token + suppression hygiene keeps provider reputation healthy and per-send cost down.

**What breaks at the next scale step.**

- **Single provider, single region.** Email provider degrades worldwide → email channel goes dark. SMS carrier hits a regional cap → OTPs to that region fail.
- **Cross-region latency.** Eligibility reads from a single-region prefs DB; users in APAC see seconds of added latency on every send.
- **Compliance variance.** GDPR in EU, TCPA in US, country-specific SMS routing — one global pipeline can't satisfy them all.
- **The idempotency store becomes a hot region.** A viral global event funnels through one cluster.

Every item in that list is the same limit: one of something where there needs to be several. Phase 4 runs a pipeline per region and keeps a second provider warm inside each channel.

---

### Phase 4 — Hyperscale: 1B users, multi-region, regulated

**What we want.** Pixie at 1B users across regions. No single provider failure can blank a channel. Critical-lane SLO is regional. Suppression and preferences are honored everywhere, not just in the home region.

**Simplest correct solution.** Run the Phase 3 pipeline **once per region**, with three additions:

1. **Provider failover + circuit breakers** inside each channel adapter — primary + secondary providers, health-checked, with the idempotency key spanning providers so failover never double-sends.
2. **Per-region capacity** for the critical lane — OTPs handled by workers nearest the user; bulk can spill cross-region when local capacity saturates.
3. **Async cross-region replication** of the two fail-closed islands — UserPrefs and Suppression/opt-out — so a user who opts out in EU is honored when a campaign runs from US.

```mermaid
flowchart LR
  subgraph US["us-east region"]
    PUS["Producers (US)"] --> QUS[("Ingest queue (US)")]
    QUS --> PIPEUS["Eligibility -> Dedup -> Lanes -> Adapters"]
    PIPEUS --> PRUS["Primary providers (US)"]
    PIPEUS --> SCUS["Secondary providers (US)"]
  end
  subgraph EU["eu-west region"]
    PEU["Producers (EU)"] --> QEU[("Ingest queue (EU)")]
    QEU --> PIPEEU["Eligibility -> Dedup -> Lanes -> Adapters"]
    PIPEEU --> PREU["Primary providers (EU)"]
    PIPEEU --> SCEU["Secondary providers (EU)"]
  end
  subgraph AP["ap-south region"]
    PAP["Producers (APAC)"] --> QAP[("Ingest queue (APAC)")]
    QAP --> PIPEAP["Eligibility -> Dedup -> Lanes -> Adapters"]
    PIPEAP --> PRAP["Primary providers (APAC)"]
    PIPEAP --> SCAP["Secondary providers (APAC)"]
  end
  PREFS[("UserPrefs + Suppression (global, async-replicated)")]
  PIPEUS -. "read strong (regional copy)" .-> PREFS
  PIPEEU -. "read strong (regional copy)" .-> PREFS
  PIPEAP -. "read strong (regional copy)" .-> PREFS
  LEDG[("Delivery ledger (per-region)")]
  PIPEUS --> LEDG
  PIPEEU --> LEDG
  PIPEAP --> LEDG
```

**What changed vs Phase 3, and why.**

- **Provider hedging is per-adapter, not global.** Each channel adapter has a primary and at least one secondary; a circuit breaker trips on health-check failure and routes new sends to the secondary. The idempotency key is provider-independent — failover during retry cannot double-send.
- **Critical lane has dedicated regional capacity.** OTPs do not share workers with marketing; bulk can be sheddable while critical stays flat.
- **Prefs + suppression are globally replicated, asynchronously.** Reads are strong against the regional copy; writes propagate within seconds. Brief replication lag tolerates the rare "user opted out in EU, US campaign sent one extra email" case — and the idempotency + suppression invariant ensures we **never double-send**, only ever "send one more before propagation catches up." For ironclad compliance flows (e.g. unsubscribe-confirmation), the write fans out synchronously.
- **Regulatory routing.** EU producers' queue routes to EU adapters with EU providers (GDPR data-residency). SMS routing per country. The shape of the pipeline doesn't change — only the configuration per region.

**The 11 hygiene jobs that earn the SLO** (linked back to the relevant section):

| Job | What it does | Owns |
| --- | --- | --- |
| Token cleanup (§10.1) | Prune dead push tokens from feedback channel | Push adapter |
| Bounce + complaint ingest (§10.2) | Auto-add to suppression on hard bounce / complaint | Email adapter |
| Reputation monitor (§10.2) | Track per-domain bounce + complaint rates; throttle if creeping | Email adapter |
| STOP/opt-out ingest (§10.3) | Receive inbound carrier messages; add to suppression | SMS adapter |
| Provider health check (§13, §16.1) | Circuit-breaker state per provider | Adapter |
| Receipt ingestion (§13) | Webhook → delivery ledger | Per-adapter |
| Idempotency GC (§13) | Expire old keys at a TTL longer than max retry window | Ledger |
| DLQ replay (§16.7) | Manual reprocess of poison messages after fix | Operator |
| Suppression replication (§14) | Async cross-region propagation | Platform |
| Quiet-hours scheduler (§9, §11) | Wake deferred bulk at user-timezone morning | Pipeline |
| Cost dashboard (§17.1) | Per-channel-per-region spend; alert on SMS spike | Ops |

**Why this works at 1B users.** No single provider failure can blank a channel. No single region failure can blank a service. Critical SLO is regional; bulk is sheddable globally. The two fail-closed islands remain authoritative, and the idempotency invariant survives failover and replication.

---

### Carrying it forward

```text
Phase 1 (10K)      ──>  Phase 2 (1M)        ──>  Phase 3 (100M)        ──>  Phase 4 (1B)
inline sendPush         queue + adapters         eligibility + dedup        regional pipelines
                                                 + priority lanes           + provider failover
                                                 + idempotency              + global prefs/suppression
                                                 + hygiene                  + critical-lane dedicated capacity

                  decouple        respect users               regional + redundant
                  & isolate       + protect critical          + reputation/cost-managed
                  channels        + idempotent
```

Three rules did not change from Phase 1 to Phase 4:

1. **Producers are decoupled by a durable queue.** Phase 1's synchronous call is the only thing that ever changed — every later phase grows the consumer side, not the producer contract.
2. **Channels are isolated behind adapters.** From Phase 2 onward, every channel's quirk (token churn, reputation, opt-out, feed write) is owned by that channel's adapter and nothing else.
3. **Fail-closed islands are sacred.** Preferences + suppression + idempotency are strongly consistent (or replicated with explicit semantics); everything else is at-least-once and heals.

Each move above gets its own section from §4 onward, together with the failure it answers.

---

## 4. Core Entities

```text
NotificationEvent { event_id, user_id, type, payload, priority, dedup_key, ts }
UserPrefs        { user_id, channel opt-ins, quiet_hours+timezone, freq_caps, locale }
DeviceToken      { user_id, device_id, platform: ios|android, token, last_valid }   // push
ContactInfo      { user_id, email (+verified), phone (+opt-out state) }
Template         { type, channel, locale → rendered content }
Delivery         { event_id, channel, provider, status, idempotency_key, attempts, receipt }
Suppression      { email/phone on suppression/opt-out list }                        // do-not-send
InboxItem        { user_id → notifications }   // in-app = a B1 feed
```

Durable/authoritative vs derived:

- **Source of truth (page someone if wrong):** **UserPrefs**, **ContactInfo + Suppression/opt-out** (sending to an opted-out number is a legal violation), and the **Delivery** ledger (for idempotency + audit).
- **Derived / maintained:** **DeviceToken** validity (pruned by provider feedback), **Templates**, the **InboxItem** feed (a B1 view).
- **Ephemeral:** in-flight queue messages (durable but transient), receipts being ingested.

The discipline: **the suppression/opt-out list and idempotency ledger are sacred.** You may lose a marketing email; you may *not* send to someone who pressed STOP or double-charge an SMS.

---

## 5. Access Patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| Ingest event | the firehose | producer → durable queue (F9) | fire-and-forget; decoupled |
| Eligibility check | per event | worker → UserPrefs/Suppression | opt-ins, quiet hours, caps |
| Dedup / digest | per event | dedup store + time-window rollup | collapse noise |
| Render + route | per surviving event | template + channel selection | per channel/locale |
| Channel send | per (event×channel) | adapter → provider | at-least-once + idempotency |
| Receipt ingest | per send | provider webhook → status update | delivery analytics |
| Token cleanup | continuous | provider feedback → prune | keeps push efficient |
| Read inbox | user-driven | in-app feed read (B1) | unread counts |

The two dominant patterns: **ingest+eligibility** (throughput-critical, must absorb spikes) and **channel send** (the per-provider hot path with idempotency). Receipt ingestion and token cleanup are the unglamorous jobs that keep the system healthy.

---

## 6. Source Of Truth vs Derived Views

```text
SOURCE OF TRUTH (durable, authoritative)
  UserPrefs            — channel opt-ins, quiet hours, caps
  ContactInfo + Suppression/opt-out — addresses + DO-NOT-SEND state (legal)
  Delivery ledger      — per (event,channel) status + idempotency key (audit + dedup)

DERIVED / MAINTAINED
  DeviceToken validity — pruned by provider feedback (dead tokens removed)
  Templates            — content per type/channel/locale
  In-app inbox         — a B1 feed view of delivered notifications

EPHEMERAL
  Queue messages (durable but transient), receipts in flight
```

The rule, stated as a principle: **preferences and suppression are authoritative and checked on every send; everything else is a cache or a ledger.** A stale template is cosmetic; a stale *opt-out* is a legal incident. This is why eligibility (§9) reads strongly-consistent prefs/suppression while tolerating eventually-consistent token lists.

---

## 7. The Two Invariants — Scheduler vs Delivery (Beat 2, the framing)

![When (scheduler) vs how/where (delivery) split](assets/notification-system-hld/01-when-vs-howwhere-split.svg)

Open by drawing this split — it's the recognition signal for the whole bucket:

| | **WHEN — Scheduler** | **HOW/WHERE — Delivery** (this note) |
| --- | --- | --- |
| Question | "fire job J at time T" | "get this to user U across channels" |
| Mechanism | timing wheels, bucketed timers, no scan-per-tick | preferences → dedup → render → per-channel adapters |
| Invariant | exactly-once *trigger* at the right time | at-least-once *delivery*, idempotent, per-channel semantics |
| Covered by | [Workflow Engine / scheduler HLD](11-workflow-engine-as-a-service.md) | **this HLD** |

They connect — a fired schedule *produces* a delivery event — but they solve opposite problems. Saying "I'll design the delivery half; the scheduling half is the timing-wheel system, and here's the seam" is the staff move. (This is also the coverage-gap fix the [prompt index](../12-curriculum/03-prompt-index.md) flags: B14 had a scheduler HLD but no delivery HLD until now.)

---

## 8. Baseline Architecture — Shared Pipeline, Isolated Adapters (Beat 8)

> This is the Phase 2 pipeline from §3.5, drawn in its grown-up form. The "queue + workers + per-channel adapters" shape you saw the moment Pixie added a second channel is the same shape it stays at 1B users — every later phase only changes what each stage owns, not the topology.

![Delivery pipeline with per-channel adapters](assets/notification-system-hld/02-delivery-pipeline.svg)

```text
producer → INGEST queue (durable, F9)
        → ELIGIBILITY (prefs, quiet hours, freq caps, suppression)
        → DEDUP + BATCH (collapse repeats; digest if eligible)
        → TEMPLATE + LOCALIZE (render per channel; pick channel(s) by pref + priority)
        → fan out to per-channel ADAPTERS:
             push (APNs/FCM) · email (provider) · SMS (carrier) · in-app (inbox feed)
        → provider → RECEIPT → retry / DLQ (per adapter)
```

The load-bearing decision: **everything before the fan-out is shared; everything channel-specific is isolated behind an adapter boundary.** Each adapter owns its provider protocol, rate limits, retry policy, token/suppression handling, and receipt parsing. Consequences:

- **Failure isolation.** Email provider down → the email adapter's queue backs up and retries; push/SMS/in-app are untouched.
- **Independent scaling + rate-limiting.** Each adapter is throttled to its provider's limits independently.
- **Clean ownership.** A team can own "email deliverability" without touching the routing core (§18.2).

Producers **fire-and-forget** into the durable ingest queue, so a slow downstream never blocks the app emitting the event. The whole pipeline drains asynchronously (F9).

---

## 9. Eligibility — Preferences, Quiet Hours, Caps, Suppression (Beat 8)

> This is the layer Phase 3 added the moment Pixie tried to respect users (and the law). The two fail-closed islands you saw in §3.5 — UserPrefs and Suppression — both live here, ahead of the render so the cheap drop happens before the expensive template.

Before rendering anything, decide **whether and where** to send. Do it early — it's cheaper to drop than to render-then-suppress.

```text
for each event:
  1. opt-in?         user opted into this category on some channel?     (else drop)
  2. suppressed?     email/phone on suppression or opt-out list?         (else drop — legal)
  3. quiet hours?    within user's quiet window (in THEIR timezone)?     (defer or drop, unless CRITICAL)
  4. frequency cap?  already hit max N for this user/channel today?      (drop or roll into digest)
  5. channel pick    choose channel(s) by preference + priority + fallback ladder
```

Staff details:

- **Quiet hours are timezone-aware.** "No notifications 10pm–8am" means *the user's* 10pm. Getting this wrong buzzes people at 3am.
- **Suppression/opt-out is fail-closed and legal.** Sending marketing to an opted-out address/number violates CAN-SPAM/TCPA/GDPR. This check reads the **authoritative** suppression list, never a stale cache.
- **Critical bypasses most of this** (§11): OTP/security ignore quiet hours and frequency caps.
- **Channel fallback ladder.** "Push; if no valid token, email; SMS only if critical." Encodes both UX preference and cost.

---

## 10. The Channels — Where the Real Work Is (Beats 8–9, the deltas)

![Per-channel semantics and failure modes](assets/notification-system-hld/03-channel-semantics-matrix.svg)

Each channel is a "skin" with a defining failure mode. **Naming these unprompted is the staff signal.**

### 10.1 Push (APNs / FCM)

- **Defining problem: tokens rotate and die.** You **must** process provider **feedback** (and 410/`Unregistered` responses) to **prune dead tokens** — otherwise you waste sends and hurt sender reputation. The device-token registry + feedback cleanup is a first-class job.
- Payload size caps; silent vs alert push; one provider per OS (APNs for iOS, FCM for Android). Low cost, near-instant.

### 10.2 Email

- **Defining problem: sender reputation is fragile.** Hard/soft **bounces** and spam **complaints** must feed a **suppression list**; keep mailing dead addresses and you get spam-foldered. Requires **SPF/DKIM/DMARC** auth and respects **per-domain rate limits**. Rich content, not instant, cheap.

### 10.3 SMS

- **Defining problem: it costs real money and is legally constrained.** Per-message cost + carrier **throughput caps**; **STOP/opt-out is legally mandated** (maintain an opt-out registry, honored before every send); country-specific routing; 160-char segments. High open rate → reserve for **critical/high-value** (OTP, fraud alerts).

### 10.4 In-app

- **Defining realization: it's a feed, not a push.** The per-user inbox is a **read-heavy feed (B1)**; the unread badge is a **counter**. Live "appear instantly while the app is open" delivery rides **realtime messaging (B2)**. Free, durable history, but only seen when the app is open — so it pairs with push to get attention.

The point of the matrix: a notification system is "one pipeline, four channels," and it only works if **each channel's quirk is handled in its adapter** — token cleanup (push), suppression+auth (email), opt-out+cost (SMS), feed write (in-app).

---

## 11. Dedup, Digest, and Priority Lanes (Beat 8)

> Phase 3's twin pain points were *fatigue* (10K likes on a viral post → uninstall) and *bulk blocking critical* (a marketing blast → delayed OTPs). Dedup + digest fixes the first; priority lanes fix the second. They are independent levers, but you almost always need both at the same scale.

![Dedup, digest, frequency caps, and priority lanes](assets/notification-system-hld/04-dedup-batch-priority-lanes.svg)

This is the difference between "helpful" and "uninstalled."

- **Dedup.** A `dedup_key` collapses repeats (the same event delivered twice, or fan-in from multiple producers).
- **Digest / batch.** 50 "X liked your post" → one "**X and 49 others** liked your post." A time-window rollup per `(user, type)` turns a notification storm into a single useful message. Drives **batch send times** (which the scheduler fires).
- **Frequency caps + quiet hours.** Max N per user per channel per day; no sends during the user's quiet window. Enforced in eligibility (§9).
- **Priority lanes — the critical staff point.** **Batching and quiet hours must NEVER touch transactional/critical traffic.**

| Lane | Examples | Treatment |
| --- | --- | --- |
| **Critical** | OTP/2FA, security, "your ride is here" | bypass digest + quiet hours + caps; fastest channel; dedicated capacity; tightest SLO |
| **Bulk** | marketing, social digests, PYMK | batch aggressively; respect quiet hours + caps; cheaper channels; **sheddable** under load |

Separate queues/lanes ensure a marketing blast can never delay a login code. Under overload you shed **bulk**, never **critical**.

---

## 12. Templating & Localization (Beat 8)

- **One logical event → many rendered forms.** A 160-char SMS, a tiny push payload, a rich HTML email, an in-app card — all from one event + a per-channel/per-locale template.
- **Localization** by the user's locale (language, date/number/currency formats). Templates are versioned and testable; rendering is idempotent (same event → same content), which matters for the idempotency key (§13).
- Keep templates out of code: a template service so non-engineers can iterate copy without a deploy.

---

## 13. Reliability — At-Least-Once + Idempotency + Retry/DLQ (Beat 8, S-signal)

> The "OTP arrived twice" incident from Phase 3 is the one this section prevents — and Phase 4's provider failover only stays safe because the idempotency key here is provider-independent. If you remember one thing from this whole HLD, it's the idempotency key.

![At-least-once delivery with idempotency key, retry, DLQ, failover](assets/notification-system-hld/05-retry-dlq-idempotency.svg)

Providers fail and the queue redelivers, so delivery is **at-least-once** — which means you **must** dedup on send:

- **Idempotency key = `hash(event_id, user_id, channel)`.** Before sending, check the idempotency store: seen → **no-op**; new → mark + send. A retried-but-actually-delivered send becomes a no-op. This is what prevents a **double-charged SMS or a doubled OTP** — a real incident, not a theoretical one. (Same idempotency discipline as F9/[idempotency-tokens](../06-consistency/04-idempotency-tokens.md) and B2's `client_msg_id`.)
- **Retry transient errors** with exponential backoff + jitter (2s, 4s, 8s, 16s…). The retry re-checks the idempotency key, so failover/retry can't double-send.
- **Distinguish transient from permanent.** Transient (provider 5xx, throttle) → retry. **Permanent** (bad token, suppressed address, opted-out number) → **don't retry; clean up the registry** (prune the token / add to suppression). Blindly retrying permanent failures wastes capacity and worsens reputation.
- **DLQ** after exhausting retries: park the message, alert, allow manual replay. Never silently drop a critical notification.
- **Provider failover.** Primary email/SMS provider down or throttling → fail over to a secondary; health-check + circuit-break per provider. The idempotency key spans providers, so failover is safe.

---

## 14. Consistency Model — Per-Subsystem

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **UserPrefs** | opt-ins, quiet hours, caps | **Strong** (respect the latest preference) | Fail-closed: if unknown, default conservative |
| **Suppression / opt-out** | do-not-send list | **Strong** (legal) | **Fail-closed**: when in doubt, don't send (esp. marketing) |
| **Delivery ledger / idempotency** | per-send status + key | Strong enough to dedup | Fail-closed on the idempotency check for critical |
| Ingest queue | pending events | At-least-once, durable | Redelivery + idempotent send |
| DeviceToken validity | live tokens | Eventually consistent (feedback prunes) | Dead token → permanent failure → prune |
| Templates | content | Eventually consistent | Fall back to a default template |
| In-app inbox | delivered items | Eventually consistent (B1 feed) | Rebuild from delivery ledger |
| Receipts/analytics | open/delivered stats | Eventually consistent | Best-effort; never block sends on analytics |

The rule: **two fail-closed islands — user preferences and suppression/opt-out (sending wrongly is a trust/legal failure) and the idempotency ledger (double-send is an incident). Everything else is at-least-once or best-effort and heals.** Marketing email is allowed to be lost; an opt-out is not allowed to be ignored.

---

## 15. Migration Playbook (S1) — Evolving Under Load Without Downtime

1. **v0 — Inline single channel.** The app calls `sendPush()` synchronously. Couples the producer to the provider; one channel; no retry. Fine for an MVP.
2. **v1 — Durable queue + worker.** Producers fire-and-forget into a queue; a worker sends and retries. Decoupled, spike-absorbing, at-least-once. The first real unlock.
3. **v2 — Multi-channel adapters.** Add email/SMS/in-app behind a common adapter interface; isolate each provider's quirks + rate limits. Failure isolation across channels.
4. **v3 — Eligibility + preferences.** Add the preference service, suppression/opt-out, quiet hours, frequency caps. Now you're respecting users (and the law).
5. **v4 — Dedup + digest.** Collapse noise into digests; cut notification fatigue. Drives batch send windows.
6. **v5 — Priority lanes.** Split critical from bulk into separate queues/capacity so a blast can't delay OTPs; shed bulk under load.
7. **v6 — Idempotency ledger + provider failover.** Harden against double-send; add secondary providers + circuit breakers.
8. **v7 — Receipts + analytics + token hygiene.** Ingest delivery/open receipts; continuous token cleanup; per-channel cost/delivery dashboards.

The property that makes every step safe: **producers are decoupled by a durable queue, and the suppression/idempotency islands are authoritative.** Each step adds a stage without changing the producer contract or risking a double-send / wrongful send.

---

## 16. Failure Modes — With Recovery (Beat 10)

### 16.1 Provider outage (e.g., email or SMS provider down)

- **Detection:** error-rate spike / health check per provider.
- **Response:** the channel adapter **retries** (backoff) and **fails over** to a secondary provider; **circuit-break** the dead one. Other channels are unaffected (isolation). The idempotency key prevents failover double-sends.

### 16.2 Notification storm / marketing blast vs critical traffic

- **Cause:** a viral event or a marketing campaign 100×'s volume.
- **Response:** the durable queue absorbs the burst; **priority lanes** keep critical (OTP) flowing on dedicated capacity while **bulk is throttled/sheddable**. Under sustained overload you shed bulk, never critical.

### 16.3 Stale device tokens

- **Cause:** users reinstall/upgrade; tokens rotate.
- **Response:** treat provider `Unregistered`/feedback as a **permanent** failure → **prune the token**. Don't retry. Keeps push efficient and protects sender reputation.

### 16.4 Email reputation collapse

- **Cause:** mailing dead addresses / generating complaints.
- **Response:** bounces + complaints feed the **suppression list** automatically; respect per-domain limits; maintain SPF/DKIM/DMARC. Reputation is a slow-to-rebuild asset — protect it proactively.

### 16.5 Retry double-send (OTP/SMS)

- **Cause:** at-least-once redelivery or failover.
- **Response:** the **idempotency key** makes a duplicate send a no-op. Designed out, not patched. This is the single most important reliability property for transactional channels.

### 16.6 Wrongful send to an opted-out user

- **Cause:** stale suppression cache.
- **Response:** the suppression check is **fail-closed against the authoritative list**; when uncertain, **don't send** (especially marketing). A legal/trust failure is worse than a missed marketing email.

### 16.7 Poison message

- **Cause:** a malformed event that always fails rendering/sending.
- **Response:** bounded retries → **DLQ** + alert; never let one bad message block the queue. Manual replay after fix.

---

## 17. Staff-Level Tradeoffs

### 17.1 Cost Model (S2)

| Axis | Driver | Where the money goes |
| --- | --- | --- |
| **SMS** | per-message carrier cost × volume | the dominant *external* cost; route + cap + reserve for critical |
| **Email** | provider per-message + reputation | cheap per message; reputation is the real asset |
| **Push / in-app** | ~free | compute + storage of the inbox feed |
| **Pipeline compute** | events × stages × fan-out | workers, dedup store, idempotency ledger |
| **Token/suppression hygiene** | cleanup jobs | cheap, but skipping it raises waste + reputation cost |

The economic argument: **channel choice is a cost decision.** "Prefer free (in-app/push), fall back to cheap (email), use expensive (SMS) only for critical" is both better UX and lower spend. Batching/digests cut volume (and provider cost) directly. The highest-leverage cost control is the channel **fallback ladder** + **frequency caps**.

### 17.2 Team Boundary Design (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| **Ingest / Router** | event intake, eligibility, dedup, routing | `notify(event)`; emits per-channel send jobs |
| **Preference service** | opt-ins, quiet hours, caps | `getPrefs(user)`, `isSuppressed(addr)` |
| **Template service** | content per type/channel/locale | `render(event, channel, locale)` |
| **Channel adapters** (1 per channel) | provider protocol, rate limit, retry, tokens/suppression, receipts | `send(rendered) → receipt` |
| **Delivery ledger** | status + idempotency + audit | `markSent`, `isDuplicate(key)` |
| **In-app inbox** | the feed (B1) | `writeInbox`, `getInbox`, `unreadCount` |

The clean cut: **the Router owns the shared decision logic; each channel adapter owns one provider's mess; preferences/suppression and the idempotency ledger are authoritative shared services.** Conway-aligned: an "email deliverability" team owns the email adapter without touching routing; a "platform" team owns preferences/suppression as the compliance surface.

### 17.3 What Not To Build (S4)

Repeating the cuts: no scheduler/timing-wheel (that's the workflow-engine bucket — we consume its triggers), no realtime in-app transport (B2), no inbox ranking (B1), no provider reimplementation, no "what to notify" ML (B16). Name the seams — "when → scheduler HLD; live in-app → B2; inbox feed → B1" — naming them is the staff signal and resolves the prompt-index conflation.

---

## 18. Mental Models To Carry Out Of This Note

1. **"Notification" = two invariants.** WHEN (scheduler/timing wheel) vs HOW/WHERE (delivery). Say which you're designing.
2. **The channels are the problem.** Push = token churn; email = reputation/suppression; SMS = cost + legal opt-out; in-app = a feed. The shared pipeline is the easy part.
3. **Isolate channels behind adapters.** One provider's failure must not stall the others.
4. **Eligibility before rendering.** Opt-ins, timezone-aware quiet hours, frequency caps, and fail-closed suppression — drop early.
5. **At-least-once + idempotency key.** Retries and failover must never double-send (OTP/SMS especially).
6. **Dedup + digest beat fatigue.** "X and 49 others," not 50 pings.
7. **Priority lanes.** Critical (OTP) bypasses batching/quiet hours and has dedicated capacity; bulk is sheddable.
8. **Distinguish transient vs permanent failures.** Retry transient; clean up the registry (prune token / suppress) on permanent.
9. **Channel choice is a cost decision.** Prefer free → cheap → expensive; SMS only for critical.
10. **Two fail-closed islands (preferences/suppression, idempotency ledger); everything else is at-least-once and heals.**

---

## 19. Canonical Prompts (Beat 12)

- **Design a notification system** (push/email/SMS/in-app) — the full multi-channel deliverer (this note).
- **Design a notification/alerting service for a product** — same, scoped to a few channels + categories.
- **Design an email/SMS delivery service** — one or two channels deep: suppression, reputation, opt-out, cost.
- **Design "X liked your post" notifications at scale** — emphasis on dedup/digest + fatigue + the in-app feed (B1) + live push (B2).
- **Design OTP / 2FA delivery** — the critical lane: low latency, idempotent, SMS+fallback, no batching.
- **Design a distributed reminder / scheduled-notification system** — *composite*: the scheduler (timing wheel) HLD for *when* **plus** this delivery HLD for *how/where*.

All are the same delivery bucket. The differences are knobs: **channels in scope**, **transactional vs marketing** (SLA + opt-out strictness), **dedup/digest policy**, and **how much of the scheduler** you also own. The pipeline — ingest → eligibility → dedup → render → per-channel adapters with idempotent retry — is identical.

---

## 20. Drill Questions (Beat 13)

- "Design a notification system." First move: what two invariants do you separate, and which are you building?
- Walk one event through the pipeline to four channels. Where do preferences, dedup, and idempotency apply?
- A push token is dead. How do you find out, and what do you do? Why not retry?
- An email campaign tanks your sender reputation. What in your design prevents it / recovers it?
- An OTP is sent twice. Trace the bug and the fix. Why is the idempotency key `hash(event,user,channel)`?
- A marketing blast (100× volume) lands while logins are happening. How do OTPs stay fast?
- Quiet hours: a user in Tokyo, a server in Virginia. How do you not buzz them at 3am?
- 50 likes in 5 minutes. What does the user receive, and how did you build it?
- The SMS provider goes down mid-send. What happens? How do you avoid double-charging on failover?
- Where does the in-app notification live, and which other buckets does it reuse?
- Distinguish a transient from a permanent failure for each channel. What's the action for each?
- 10× scale: what breaks first — ingest, the idempotency store, or an adapter's provider limit? Defend it.

---

## 21. References And Further Reading

- The other half of B14 — the scheduler: [Workflow Engine As A Service HLD](11-workflow-engine-as-a-service.md) and [Argo-flavor](12-workflow-engine-argo-flavor.md) (timing wheels / "fire at T").
- Apple APNs and Firebase Cloud Messaging (FCM) docs — token lifecycle, feedback, payload limits, priority.
- Email deliverability: SPF/DKIM/DMARC; AWS SES / SendGrid suppression-list and reputation guidance; bounce/complaint handling.
- SMS: Twilio / carrier docs — opt-out (STOP) handling, throughput limits, country routing, cost.
- Engineering blogs: Uber, Slack, LinkedIn, Pinterest notification-platform posts (channel routing, preference management, fatigue/digest, priority lanes).
- Foundations in this repo: [F9 messaging & streams](../08-async/01-messaging-and-streams.md) (durable queue, at-least-once, idempotency, outbox, DLQ), [idempotency-tokens](../06-consistency/04-idempotency-tokens.md), [websockets-and-sse](../01-request-path/03-websockets-and-sse.md) (inbox plus three delivery paths). Reuses: in-app inbox = [read-heavy feeds (B1)](02-read-heavy-feeds.md); live in-app push = [realtime messaging (B2)](03-realtime-messaging.md).
