# Notification System

A user taps "Log in" and waits for a six-digit code. One second earlier, Marketing started a campaign that put 5 million emails into the same queue, and the code is behind all of them. Login takes minutes instead of seconds. The queue treats a login code and a promotional email as the same kind of work, so the code waits its turn.

A notification system takes one event, such as "user 42 got a like" or "user 42 needs a login code", and delivers it on whichever channels apply: a push notification to the phone, an email, an SMS, or an entry in the app's inbox. The path from producer to provider is short: a durable queue, a pool of workers, and one call per provider. The design work sits around that call, because each channel behaves differently.

Each channel fails in its own way. A push token stops working when the user reinstalls the app, and APNs or FCM reports it only when you next send to it. An email that hard-bounces counts against your sender reputation, and once that reputation drops, the receiving domains throttle or filter the rest of your mail. An SMS costs money every time, and in the US the Telephone Consumer Protection Act (TCPA) requires you to stop texting a number that replied STOP. An in-app notification is a write to the user's inbox feed, so it fails the way a database write fails.

The limits differ as well. Push providers cap how fast you send, a receiving mail domain slows you down when your reputation is poor, and an SMS carrier caps your throughput. The content differs too: a few lines of email, 160 characters of SMS, a small push payload, a card in the app.

You'll hear "notification system" used for a second problem, so separate the two before you design anything.

![The scheduler decides when a notification fires; the delivery system decides how and where it reaches the user](assets/notification-system-hld/01-when-vs-howwhere-split.svg)

The left half of the figure decides when something should fire: "remind me in three days", "send the weekly digest on Monday morning". That's a scheduling problem, built from timing wheels and bucketed timers, and its job is to fire each trigger once, at the right time. [Workflow Engine As A Service](11-workflow-engine-as-a-service.md) designs it. The right half starts once something, an event or a fired trigger, says "notify user 42 now", and gets the message to the user on each channel. Delivery is at-least-once, so the same send can be attempted more than once, and the design has to keep the user from seeing it twice. This note designs the right half, the delivery system, and treats the scheduler as one more producer. The fired trigger is the only thing that crosses between them.

The delivery system has to hold four properties:

1. A slow or failed provider stalls only its own channel. Each channel sits behind its own adapter (section 7, with per-channel details in section 9).
2. A burst of low-value events doesn't reach the user one at a time. Fifty separate "X liked your post" pushes are how a user ends up uninstalling the app, so the pipeline deduplicates events and folds them into digests such as "X and 49 others liked your post" (section 10).
3. A bulk campaign never delays a login code. Critical messages such as OTP and 2FA codes get their own lane, which skips batching and quiet hours (section 10).
4. A retry doesn't send the same message again. Delivery is at-least-once, so every send claims an idempotency key in a ledger before the provider call, which closes every duplicate window except one narrow case (section 12).

---

## 1. Requirements

### Functional

- Accept a notification event ("notify user U about X") from any producer service.
- Deliver it on one or more channels (push, email, SMS, in-app), chosen from the user's preferences.
- Honour per-category opt-ins, quiet hours, frequency caps, and unsubscribe and STOP requests.
- Collapse repeated events, and fold high-volume, low-value ones into digests ("X and 49 others…").
- Send critical messages (OTP, 2FA, security alerts) ahead of everything else, without digests or quiet hours. Marketing and social traffic can wait and be batched.
- Render each message per channel and per locale.
- Track delivery status (sent, delivered, failed, opened) from provider receipts and from reports by the app.
- Retry transient failures, park the rest in a dead-letter queue, and switch providers when one fails.

### Non-functional

- Latency: a critical message reaches its provider within seconds at p99. Bulk traffic can take minutes.
- Delivery: at-least-once, with an idempotency check on every send. A critical message is never lost, and a retry doesn't send it again. A duplicate OTP costs money and confuses the user.
- Throughput: millions of notifications a minute at peak, during a campaign or a viral event, without slowing critical traffic.
- Isolation: when one channel's provider fails, say the email provider, the other channels keep sending.
- Availability: producers write to a durable queue and move on, and the pipeline drains it asynchronously.
- Cost: SMS costs money per message, so the design has to let you choose and cap what goes to SMS.

### What not to build (S4)

Five neighbouring problems stay out of this design. Each one meets it at a single point.

- The scheduler. Timing wheels, cron and "remind me in 3 days" belong to [Workflow Engine As A Service](11-workflow-engine-as-a-service.md). This system consumes the triggers it fires.
- The realtime transport for in-app. Updating an open app the instant a notification arrives is the job of [Realtime Messaging](03-realtime-messaging.md). This system writes the inbox and hands the live update over.
- The inbox feed itself, its storage and its ranking. That's a [read-heavy feed](02-read-heavy-feeds.md), and this system writes into it.
- Push, email and SMS infrastructure. You integrate APNs, FCM, an email provider and an SMS provider. You don't build them.
- Deciding what to notify about. A recommendation model that chooses to ping a user is a separate system, and this one delivers what producers send it.

---

## 2. Clarifying questions (S5)

Ask three or four of these, then commit to a design. Each answer changes a specific part of it.

| Question | What the answer changes |
| --- | --- |
| Which channels, and is the traffic transactional or marketing? | Transactional traffic (OTP, security) needs low latency, high reliability and no batching. Marketing traffic is batched, throttled, cost-capped, and held to strict opt-out rules. The two get different SLOs. |
| Does the user's preference pick the channel, or does the sender? | User preference needs a preference service and a fallback order, such as email when the user has no valid push token. A channel pinned by the sender needs only routing. |
| What's the dedup and digest policy? | Sending every event versus collapsing 50 likes into one digest decides whether a batching layer exists at all, and how much lands in the user's inbox. |
| What delivery guarantee does each kind of message need? | At-least-once with an idempotency check is the default. Best-effort marketing can be shed under load. Must-deliver OTPs need dedicated capacity and a second provider. |
| Which rules apply: quiet hours, frequency caps, GDPR, TCPA, CAN-SPAM? | They require timezone-aware quiet hours, enforced opt-outs and an audit trail. For email and SMS these are legal requirements. |
| What's the expected volume, and how spiky is it? | A campaign or viral event sets the queue and worker sizing, and decides how hard the critical lane must be protected from bulk. |
| Do you need delivery and open receipts, and analytics? | Receipts need an ingestion path, a delivery ledger and per-channel metrics. |

---

## 3. Sizing: traffic, bursts and per-channel cost

Take 500M users who each receive about 40 notifications a day. That's 20B notifications a day, which puts the design between Phase 3 and Phase 4 of section 4.

```text
20 B/day ÷ ~100 K s/day ≈ 200 K/s on average
a campaign or viral event: 10x to 100x that, so bursts of several M/s
workers drain ~200-500 K/s, so a 10-minute burst at 2 M/s
  leaves ~1 B events waiting in the queue
```

You can't provision workers for the burst, because they'd sit idle the rest of the day. The queue holds the backlog instead, and that's acceptable only when the backlog is bulk traffic. A login code that lands behind a billion queued events waits as long as the backlog takes to drain, which is why critical traffic gets its own lane (section 10).

The channels also cost very different amounts:

```text
in-app  ~free (a feed write)        push  ~free (APNs, FCM)
email   fractions of a cent         SMS   ~1 cent each

1% of 20 B/day sent as SMS: 200 M x $0.01 = $2 M/day
```

Two million dollars a day for one percent of the traffic makes channel choice a budget decision. A fallback order of push first, then email, with SMS only for critical messages, is the better experience for the user, and it's also the cap on spend.

Push tokens go stale at a steady rate:

```text
500 M users x ~2 devices = ~1 B push tokens
a few percent go stale each month = tens of millions of dead tokens a month
```

Every send to a dead token fails and wastes push throughput, and it keeps failing for every later event until someone removes the token. Pruning tokens from provider feedback is therefore a job that runs all the time (section 9).

The delivery ledger from section 12 is written on every send:

```text
each send: one write to claim its idempotency key, one to record the result
200 K sends/s or more x 2 writes = 400 K+ ledger writes/s on average
```

That rate is beyond a single database primary, so the ledger is a store partitioned by idempotency key.

These numbers describe the finished system. Section 4 builds it from a single server, adding each part when the scale makes the previous design fail.

---

## 4. Growing the design from 10K users to 1B

Pixie, the photo-sharing product from [Object Storage](08-object-storage.md) and [Distributed Rate Limiter](01-distributed-rate-limiter.md), needs to tell users that someone liked their photo, that a friend joined, that a 2FA code is waiting, and that a campaign is live. The design grows in four phases. Each phase keeps what worked and changes only what the next constraint forces.

### Phase 1: 10K users, one channel

Pixie has 10K beta users, all on iOS. When someone likes a photo, the owner's phone should buzz. There's no email, SMS, inbox, or marketing yet.

After the API server writes the `Like` row, it calls a `sendPush(user, message)` helper, which calls APNs and waits for the reply. Nothing sits between the API server and APNs.

```mermaid
flowchart LR
  U["User likes a photo"] --> API["Pixie API server"]
  API --> DB[("Photos DB")]
  API --> PUSH["sendPush(user, msg)"]
  PUSH --> APNS["APNs (Apple)"]
  APNS --> DEV["Recipient device"]
```

At 10K users this is enough. Daily volume is in the thousands, which the API server handles with spare cycles, and the team has no extra infrastructure to run.

It breaks as soon as the setup changes. If APNs takes two seconds to answer, the user who tapped Like waits two seconds too, because the push call runs inside their request. If APNs returns a 5xx, the notification is gone: nothing stored it, so nothing can retry it. Shipping Android turns `sendPush` into a branch on platform, APNs for iOS and FCM for Android, inside product code. And when Marketing asks for an email digest, the `Like` handler is no place for an SMTP call.

You could wrap the APNs call in a retry loop, but that makes the slow case slower for the user who tapped Like, and the retry still dies with the process if the server restarts. The notification has to be stored somewhere that outlives the request.

The inline call holds up only with one channel and low volume. Phase 2 puts a durable queue between the producers and the providers.

### Phase 2: 1M users, several channels

Pixie grows to 1M users on iOS, Android, email and SMS. Several services now send notifications, among them Likes, Auth (for login codes) and Marketing, and each emits the same kind of event: "notify user U about X". Volume is about 50M notifications a day, with spikes when Marketing runs a campaign.

Producers now write the event to a durable queue and return without waiting for any provider. A pool of workers reads the queue and hands each event to the adapter for its channel: push (APNs and FCM), email (SES or SendGrid), SMS (Twilio), or in-app, which writes to the user's inbox feed. [Read-Heavy Feeds](02-read-heavy-feeds.md) designs that feed. Each adapter speaks its provider's protocol and stays under that provider's rate limit.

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
  AI --> INBOX[("Per-user inbox")]
```

The `Like` handler now returns in milliseconds even when APNs is slow, because the only thing it waits for is the queue write. Adding a channel means adding an adapter, and product code never learns which provider is behind it. Each adapter retries a transient error, such as a 5xx or a throttling response, with exponential backoff, and drops a permanent one, such as a token the provider reports as unregistered.

Adapters give each provider's failures one place to be handled, but the isolation isn't complete yet. The workers are shared, so while Twilio is down, the SMS adapter's retries hold workers that push and email also need. Phase 3 gives each channel its own send queue and workers.

At 1M users the load itself is small. 50M a day is about 580 a second on average (50M ÷ 86,400 s), which a modest worker pool handles, and the queue holds the backlog during a campaign spike.

Five problems appear at this scale:

- When a photo goes viral and collects 10K likes, its owner gets 10K push notifications, and uninstalls the app.
- A campaign puts 5M emails into the queue. A login code produced one second later waits behind all of them, and login takes minutes instead of seconds.
- A worker sends an SMS and crashes before it acknowledges the event. The queue redelivers the event to another worker, which sends the code again. The user gets two codes and Pixie pays for both texts.
- Nothing checks opt-outs, quiet hours, or suppression lists. Texting a user who replied STOP violates the TCPA.
- Dropping a send to an unregistered token leaves the token in the device registry, so every later event for that user tries it again and wastes push throughput.

In Phase 3 the pipeline starts deciding whether, when and how to send: eligibility checks against preferences, quiet hours and suppression; dedup and digests, so 10K likes become one notification; separate lanes, so bulk cannot delay critical; and an idempotency ledger that makes at-least-once delivery safe. Delivery receipts and token cleanup arrive with them.

### Phase 3: 100M users, billions of notifications a day

Pixie reaches 100M users and about 10B notifications a day: campaigns, OTPs, social activity, fraud alerts. Quiet hours have to follow each user's timezone, an OTP must not arrive twice, and a viral event must not delay a login code.

Each Phase 2 problem gets its own fix, and none of the fixes changes what producers send:

- An eligibility check reads the user's preferences and the suppression list before anything is rendered, so an event for an opted-out user is dropped before it costs anything (section 8).
- Quiet hours are evaluated in the user's timezone, so a worker in Virginia doesn't buzz a phone in Tokyo at 3 a.m. Bulk sends are deferred until morning, and critical ones go out (section 8).
- The pipeline deduplicates events and folds a burst for the same user and type into a digest such as "X and 49 others" over a rolling window (section 10).
- Critical and bulk traffic go to separate queues with separate workers, and bulk can be shed under load (section 10).
- After rendering, each channel gets its own send queue, one per lane, with its own workers, so a dead provider backs up only its own channel (section 7).
- Before each provider call, the adapter claims an idempotency key derived from `(event_id, user_id, channel)` in a delivery ledger, so a redelivered event doesn't send again (section 12).
- Provider feedback drives a job that prunes dead tokens, and receipts feed delivery analytics (sections 9 and 12).

```mermaid
flowchart LR
  IN["Ingest queue (durable)"] --> ELIG["Eligibility: prefs / quiet hours / caps / suppression"]
  ELIG -->|"opted out: drop; quiet hours: defer"| X["Drop or defer"]
  ELIG --> DEDUP["Dedup + digest (rolling window)"]
  DEDUP --> SPLIT{"Priority?"}
  SPLIT -->|"critical (OTP, 2FA, security)"| LC[("Critical lane queue")]
  SPLIT -->|"bulk (marketing, social)"| LB[("Bulk lane queue")]
  LC --> WC["Critical workers (dedicated capacity)"]
  LB --> WB["Bulk workers (sheddable)"]
  WC --> RENDER["Template + localize"]
  WB --> RENDER
  RENDER --> FAN["Per-channel send queues (one per lane)"]
  FAN --> APUSH["Push adapter"]
  FAN --> AEM["Email adapter"]
  FAN --> ASM["SMS adapter"]
  FAN --> AIN["In-app adapter"]
  APUSH -. "claim key" .-> LEDGER[("Delivery ledger")]
  AEM -. "claim key" .-> LEDGER
  ASM -. "claim key" .-> LEDGER
  AIN -. "claim key" .-> LEDGER
  APUSH --> REC["Receipt ingest"]
  AEM --> REC
  ASM --> REC
  REC --> HYG["Token + suppression cleanup"]
```

One like, traced through Phase 3:

1. The Likes service publishes `{event_id, user_id=U42, type=LIKE, dedup_key=photo:9821, priority=bulk}`.
2. Eligibility loads U42's preferences: likes on push and in-app, not on email. It's 11 p.m. in Tokyo, where U42 lives, so the push is deferred to the morning and the in-app inbox is written now.
3. Dedup finds 48 likes for `photo:9821` already pending for U42 in the rolling window, so this one joins the digest instead of producing its own push.
4. When the digest flushes, it goes to the bulk lane. A bulk worker renders "X and 48 others liked your photo" in U42's locale and puts one send job on the bulk push queue.
5. The push adapter claims the key `hash(digest_event_id, U42, push)` in the ledger, calls APNs, and records the result. A 200 from APNs means APNs accepted the notification. Whether the phone displayed it is something only the app can report.
6. If APNs answers 410 `Unregistered` instead, the token is dead. The adapter doesn't retry, and the cleanup job removes the token.

An OTP for U42 in the same minute takes the critical lane. It skips dedup, quiet hours and frequency caps, and it runs on workers and queues that the 5M-message campaign on the bulk lane can't reach.

At 100M users this holds because bulk traffic is allowed to back up while the critical lane keeps capacity that bulk can't take. The idempotency check makes most redeliveries harmless, and section 12 covers the case it can't close. Eligibility runs before rendering, so an event that won't be sent costs only a preference lookup. Token and suppression cleanup keep sends from going to addresses that can't receive them.

Phase 3 still has four limits:

- Each channel has one provider, in one region. When the email provider degrades worldwide, email stops. When an SMS carrier hits a regional throughput cap, OTPs to that region fail.
- Eligibility reads preferences from a database in one region, so every send for a user in APAC pays a cross-region round trip of 150 ms or more.
- Regulations differ: GDPR in the EU, the TCPA in the US, SMS routing rules per country. One global configuration can't satisfy all of them.
- The ledger runs in one region, so a viral global event sends every claim through one cluster.

All four come from having one of something where Pixie needs several: one provider, one region, one configuration, one ledger cluster. Phase 4 runs a pipeline per region and keeps a second provider ready in each channel.

### Phase 4: 1B users in several regions

Pixie reaches 1B users across regions. No single provider failure may stop a channel, the critical lane's latency target holds in every region, and an opt-out made in one region is honoured by campaigns run from any other.

Phase 4 runs the Phase 3 pipeline once per region and adds three things:

1. A primary and a secondary provider inside each channel adapter, with a circuit breaker per provider. When health checks fail, the breaker opens and new sends go to the secondary. The idempotency key doesn't include the provider, so a send retried on the secondary is still recognised as the same send.
2. Critical-lane capacity in every region, so OTPs are handled by workers near the user. Bulk work can spill to another region when local capacity runs out.
3. Asynchronous replication of preferences and the suppression list between regions, so an opt-out made in the EU reaches the US copy within seconds.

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
  PREFS[("UserPrefs + Suppression (async-replicated)")]
  PIPEUS -. "read regional copy" .-> PREFS
  PIPEEU -. "read regional copy" .-> PREFS
  PIPEAP -. "read regional copy" .-> PREFS
  LEDG[("Delivery ledger (per region)")]
  PIPEUS --> LEDG
  PIPEEU --> LEDG
  PIPEAP --> LEDG
```

Replication is asynchronous, so for a few seconds a US campaign can read a copy that hasn't seen an EU opt-out yet, and the user can get one more message. That's a different failure from a double send. The idempotency key still stops the same message from going out twice, and the window closes once replication catches up. Where one extra message isn't acceptable, such as the confirmation of an unsubscribe, the write goes to every region synchronously before the request returns.

EU traffic goes to adapters that use EU-hosted providers. That keeps EU users' personal data in the EU and avoids GDPR's rules for transferring it out. SMS routing is chosen per country. The pipeline has the same shape in every region, and only its configuration differs.

Eleven background jobs keep the pipeline healthy. Each one is explained in the section named beside it:

| Job | What it does | Owner |
| --- | --- | --- |
| Token cleanup (section 9) | Removes push tokens that APNs or FCM reports as unregistered | Push adapter |
| Bounce and complaint ingest (section 9) | Adds hard-bounced and complaining addresses to the suppression list | Email adapter |
| Reputation monitor (section 9) | Tracks bounce and complaint rates per receiving domain, and slows sending when they rise | Email adapter |
| STOP ingest (section 9) | Reads inbound replies from the carrier and adds STOP numbers to the suppression list | SMS adapter |
| Provider health check (sections 12 and 15) | Keeps each provider's circuit-breaker state | Each adapter |
| Receipt ingest (section 12) | Writes provider webhooks into the delivery ledger | Each adapter |
| Ledger expiry (section 12) | Deletes idempotency keys older than the longest retry window | Ledger |
| DLQ replay (section 12) | Re-runs parked messages after the cause is fixed | Operator |
| Suppression replication (section 13) | Copies opt-outs to every region | Platform |
| Quiet-hours release (sections 8 and 10) | Releases deferred bulk sends in the morning of each user's timezone | Pipeline |
| Cost dashboard (section 17) | Shows spend per channel and region, and alerts on an SMS spike | Operations |

At 1B users, no single provider failure stops a channel and no single region failure stops the service. Critical latency is held per region, while bulk can be shed anywhere. Preferences, suppression and the ledger stay authoritative, and the idempotency key means the same thing across failover and replication.

### What stayed the same across the phases

```text
Phase 1 (10K)      ──>  Phase 2 (1M)        ──>  Phase 3 (100M)        ──>  Phase 4 (1B)
inline sendPush         queue + adapters         eligibility + dedup        regional pipelines
                                                 + priority lanes           + provider failover
                                                 + send queue per channel   + replicated prefs/suppression
                                                 + idempotency ledger       + critical capacity per region
                                                 + cleanup jobs
```

Three things stayed fixed from Phase 2 onward:

1. Producers write to a durable queue and don't wait. Every later phase changed the consumer side, and the producer contract has been the same since Phase 2.
2. Each channel's behaviour lives in its adapter: token churn for push, reputation for email, opt-out and cost for SMS, the feed write for in-app.
3. Preferences, suppression and the idempotency ledger are read from an authoritative copy, or replicated with a stated lag. Everything else is at-least-once and recovers by retrying or rebuilding.

The sections from here on take each mechanism in turn, starting with the records it reads and writes.

---

## 5. Core entities and the source of truth

```text
NotificationEvent { event_id, user_id, type, payload, priority, dedup_key, ts }
UserPrefs        { user_id, channel opt-ins, quiet_hours+timezone, freq_caps, locale }
DeviceToken      { user_id, device_id, platform: ios|android, token, last_valid }   // push
ContactInfo      { user_id, email (+verified), phone (+opt-out state) }
Template         { type, channel, locale → rendered content }
Delivery         { idempotency_key, event_id, channel, provider, state, provider_msg_id, attempts }
Suppression      { email/phone on suppression/opt-out list }                        // do-not-send
InboxItem        { user_id → notifications }                                        // in-app inbox, a feed
```

Three of these are authoritative, and a wrong value in any of them is an incident. UserPrefs says what a user agreed to receive. ContactInfo and Suppression say where you may send and where you must not, and sending to a number that replied STOP is a legal violation. The Delivery ledger records every send and its idempotency key, which is what stops duplicates and what you show an auditor.

The rest can be rebuilt. DeviceToken validity comes from provider feedback, templates come from the template service, and the in-app inbox is a view built from deliveries. Queue messages and receipts in flight are durable but short-lived.

The difference decides how each record is read. A stale template sends slightly old copy, which nobody notices. A stale opt-out sends to someone who said no, which is a legal incident. So eligibility (section 8) reads preferences and suppression from the authoritative store, while the token list can be eventually consistent, since a dead token only costs a failed send.

A send must never skip the suppression check or the ledger. Losing a marketing email is acceptable. Sending to someone who replied STOP, or paying for the same SMS twice, isn't.

How often each of these records is read and written decides where the load lands.

---

## 6. Access patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| Ingest event | every event | producer → durable queue | producer doesn't wait |
| Eligibility check | per event | worker → UserPrefs, Suppression | opt-ins, quiet hours, caps |
| Dedup and digest | per event | dedup store + time-window rollup | collapses repeats |
| Render and route | per surviving event | template + channel selection | per channel and locale |
| Channel send | per (event, channel) | adapter → ledger → provider | at-least-once + idempotency |
| Receipt ingest | per send | provider webhook → ledger | delivery analytics |
| Token cleanup | continuous | provider feedback → registry | keeps push efficient |
| Read inbox | when the user opens it | in-app feed read | unread counts |

Two of these set the design. Ingest and eligibility run on every event and have to absorb bursts. The channel send is the per-provider hot path, and it's where the idempotency check runs. Receipt ingest and token cleanup are background work that keeps the other two efficient.

Section 7 arranges these patterns into the stages of one pipeline.

---

## 7. Baseline architecture: a shared pipeline and isolated adapters

This is the Phase 3 pipeline from section 4 without the scaling detail. The order of stages stays the same through Phase 4, which changes only what runs inside a stage and how many copies of it run.

![Delivery pipeline: one event, shared stages, per-channel adapters](assets/notification-system-hld/02-delivery-pipeline.svg)

```text
producer → INGEST queue (durable)
        → ELIGIBILITY (prefs, quiet hours, freq caps, suppression)
        → DEDUP + DIGEST (collapse repeats; digest if eligible)
        → TEMPLATE + LOCALIZE (render per channel; pick channel(s) by pref + priority)
        → per-channel SEND QUEUES (one per lane) → ADAPTERS:
             push (APNs/FCM) · email (provider) · SMS (carrier) · in-app (inbox feed)
        → provider → RECEIPT → retry / DLQ (per adapter)
```

Everything before the fan-out is shared. Everything that depends on the channel sits behind an adapter: the provider's protocol, its rate limits, the retry policy, token or suppression handling, and receipt parsing. The fan-out step writes one send job per channel onto that channel's queue, with separate queues for the critical and bulk lanes, and each adapter has its own workers.

Why put a queue in front of each adapter instead of calling the providers from the router's workers? A provider call can take seconds or time out, and a worker waiting on it can't route anything else. With a queue per channel, a slow provider shows up as a growing queue for that channel only. When the email provider is down, the email queues back up while push, SMS and in-app keep draining.

The split also lets each adapter be throttled to its own provider's limits, and it gives teams a clean boundary: a team can own email deliverability without touching the routing code (section 17).

Producers write to the ingest queue and return, so a slow stage never blocks the service that emitted the event. [Messaging and Streams](../08-async/01-messaging-and-streams.md) covers the queue's delivery semantics.

The first stage after ingest decides whether an event should be sent at all.

---

## 8. Eligibility: preferences, quiet hours, caps and suppression

Eligibility decides whether to send at all, and on which channels. It runs before rendering because dropping an event is cheaper than rendering it and then throwing it away.

```text
for each event:
  1. opted in?        has the user opted into this category on any channel?    no  -> drop
  2. suppressed?      is the address or number on the suppression list?         yes -> drop
  3. quiet hours?     is it inside the user's quiet window, in their timezone?  yes -> defer or drop, unless critical
  4. frequency cap?   has the user hit N for this channel today?                yes -> drop or add to digest
  5. pick channels    by preference, priority and the fallback order
```

Quiet hours are evaluated in the user's timezone. "No notifications from 10 p.m. to 8 a.m." means the user's 10 p.m., and a worker that uses its own clock buzzes someone at 3 a.m. For marketing texts in the US, the TCPA's rules on telephone solicitation also limit sends to between 8 a.m. and 9 p.m. in the recipient's local time, so for those messages the window is a legal requirement as well.

The **suppression list** holds every address and number you must not send to: hard bounces, spam complaints, unsubscribes and STOP replies. The check against it fails closed. Sending marketing to an address or number that opted out violates CAN-SPAM, the TCPA or GDPR, depending on where the user is, so this check reads the authoritative list and never a cache that might be stale. If the list can't be read, the event waits in the queue.

A deferred send runs the suppression check again when it's released, because the user may have opted out while it waited overnight or in a digest window.

Critical messages skip most of this. An OTP or a security alert ignores quiet hours and frequency caps (section 10).

The fallback order encodes both preference and cost: push if the user has a valid token, otherwise email, and SMS only for critical messages.

Once eligibility has picked the channels, each channel's adapter takes over, and each one fails differently.

---

## 9. The channels

![Failure modes and cleanup job per channel](assets/notification-system-hld/03-channel-semantics-matrix.svg)

Each channel fails in its own way, and its adapter owns both the failure and the cleanup job that goes with it.

### Push (APNs and FCM)

Tokens change when the user reinstalls the app or restores a phone, and the old token stops working. APNs answers a send to a dead token with 410 `Unregistered`, and FCM with an `UNREGISTERED` error. Treat both as permanent: remove the token from the registry and don't retry. If you skip this, every later event for the user wastes a send on that token, and with a billion tokens of which a few percent die each month, that adds up to tens of millions of dead tokens (section 3).

APNs serves iOS and FCM serves Android, so the push adapter speaks both. Both cap a notification's payload at 4 KB, and both distinguish a visible alert from a silent background push. Push costs close to nothing and arrives within seconds when the phone is online. When the phone is offline, APNs keeps only the most recent notification for each app and delivers that one when the phone reconnects, so push alone can't be the record of what a user was told. The in-app inbox is that record.

### Email

A sender's reputation decides whether its mail reaches the inbox. Hard bounces, which mean the address doesn't exist, and spam complaints both count against it, so both go straight onto the suppression list. Keep mailing dead addresses and receiving domains start putting all of your mail in spam, password resets included.

Receiving domains also want proof that the mail is yours. SPF, DKIM and DMARC authenticate the sender, and since 2024 Gmail and Yahoo require all three from bulk senders, along with one-click unsubscribe and a spam complaint rate below 0.3%. Each receiving domain also throttles how fast it accepts your mail, so the adapter rate-limits per domain. Email is cheap and carries rich content, but it isn't instant.

### SMS

Every SMS costs money, and carriers cap how many messages a second you can send. In the US, the TCPA and carrier rules require you to honour a STOP reply, so the adapter reads inbound replies and writes STOP numbers to the suppression list before the next send. Routing rules differ per country. A segment holds 160 characters of the GSM alphabet, or 70 if the text needs Unicode, and a longer message is billed as several segments. People read SMS more reliably than the other channels, which is why it's kept for OTPs and fraud alerts.

### In-app

An in-app notification is a write to the user's inbox, which is a [read-heavy feed](02-read-heavy-feeds.md), and the unread badge is a counter. Making it appear instantly in an open app is the job of [Realtime Messaging](03-realtime-messaging.md). In-app costs nothing and keeps a durable history, but the user sees it only when they open the app, so it's paired with push to get their attention.

With each channel handled by its adapter, the remaining risk is volume: too many messages for one user, and bulk traffic crowding out critical.

---

## 10. Dedup, digests and priority lanes

Phase 2 had two problems that look alike and need separate fixes. Ten thousand likes on a viral photo produced ten thousand pushes, and a campaign delayed login codes. Dedup and digests fix the first, priority lanes fix the second, and at Pixie's scale you need both.

![Dedup, digests, frequency caps and priority lanes](assets/notification-system-hld/04-dedup-batch-priority-lanes.svg)

A dedup key collapses repeats: the same event delivered twice by the queue, or the same fact reported by two producers. A **digest** goes further and folds different events together. All the likes for one user and one type inside a time window become one message, "X and 49 others liked your post". The end of the window is a time to send, and the scheduler fires it.

How long should the window be? Long enough that a burst collapses into one message, and short enough that the first like isn't stale when it arrives. Every bulk notification that enters a digest waits up to the window's length, so the window is a latency cost you choose, and critical messages never enter one.

Frequency caps and quiet hours are enforced in eligibility (section 8): at most N sends per user per channel per day, and nothing inside the user's quiet window.

A **priority lane** is a separate path through the pipeline for one class of traffic. Batching and quiet hours never apply to the critical lane:

| Lane | Examples | Treatment |
| --- | --- | --- |
| Critical | OTP and 2FA codes, security alerts, "your ride is here" | skips digests, quiet hours and caps; fastest channel; dedicated capacity; tightest SLO |
| Bulk | marketing, social digests, "people you may know" | batched aggressively; respects quiet hours and caps; cheaper channels; can be shed under load |

The lanes are separate queues with separate workers all the way to the provider, including the per-channel send queues from section 7. If they merged anywhere, a campaign could delay a login code at that point. Under overload you shed bulk, and critical keeps flowing.

Once the pipeline knows what to send and when, it renders the message for each channel.

---

## 11. Templates and localization

One event becomes several messages: a 160-character SMS, a small push payload, an HTML email, an in-app card. Each comes from the event plus a template for that channel and locale.

Rendering uses the user's locale for language and for date, number and currency formats. Templates are versioned and testable, and rendering is deterministic: the same event and template version produce the same content. That matters for retries, because a retried send should carry the same text, and for an OTP, the same code.

Keep templates in a template service rather than in code, so the people who write the copy can change it without a deploy.

Deterministic rendering makes a retry carry the same content. Section 12 decides whether a retry should go out at all.

---

## 12. Reliability: the idempotency ledger, retries, DLQ and failover

The queue redelivers events and providers fail, so delivery is at-least-once: the same send can be attempted more than once. This section keeps a second attempt from reaching the user, and shows the one case it can't close. It's also what makes Phase 4's provider failover safe, because the check doesn't depend on which provider handles the send.

![Claiming an idempotency key in the ledger, retries, the DLQ and provider failover](assets/notification-system-hld/05-retry-dlq-idempotency.svg)

Every send has an **idempotency key**, `hash(event_id, user_id, channel)`. The channel is part of the key because one event sent by push and by email is two sends. The provider isn't part of it, so a send retried on the secondary provider has the same key as the first attempt. For a digest, the event ID is the digest's own.

The adapter handles each send in three steps against the delivery ledger:

1. Claim. Insert a ledger row for the key with state `pending`, but only if no row exists. If a row already says `sent`, this attempt is a duplicate, and the adapter acknowledges the event without calling the provider.
2. Call. Send to the provider.
3. Record. Set the row to `sent` with the provider's message ID, or to `failed` with the error.

Why not mark the key as done before calling the provider? Because if the worker crashes between the mark and the call, the retry finds the key marked and skips the send, and the message is lost. Why not mark it only after? Because then a crash after the provider accepted the send leaves no record, and the retry sends again. The `pending` state covers exactly that gap. A retry that finds a `pending` row knows only that an earlier attempt may or may not have reached the provider.

What the retry does with `pending` depends on the channel, because APNs, FCM and the usual email and SMS APIs (SES, SendGrid, Twilio) don't deduplicate sends for you:

- For push, send again with a collapse identifier set to the idempotency key: `apns-collapse-id` on APNs, the notification `tag` on Android through FCM. If both copies arrive, the phone shows one, because the second replaces the first.
- For an OTP by SMS, send again. Rendering is deterministic (section 11), so the user gets the same code twice, which is confusing but still works, and Pixie pays for both texts.
- For marketing email, treat a `pending` row older than the retry window as sent. Losing one marketing email costs less than sending it twice.

So the ledger closes the duplicate window everywhere except for a crash between the provider accepting a send and the ledger recording it. [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md) teaches the same claim, call and record pattern for payments, where the provider does accept a key.

Transient errors, a 5xx or a throttling response, are retried with exponential backoff and jitter: 2 s, 4 s, 8 s, 16 s. Each retry goes through the claim step again. Permanent errors aren't retried. A dead token, a suppressed address or an opted-out number won't start working, so the adapter cleans up the registry instead, pruning the token or adding the suppression. Retrying them wastes capacity, and for email it hurts reputation.

After the last retry, the message goes to a **dead-letter queue** (DLQ). It's parked, an alert fires, and an operator can replay it after fixing the cause. A critical notification is never dropped without an alert.

Email and SMS adapters each have a primary and a secondary provider, health-checked, with a circuit breaker per provider. When the primary is down or throttling, new sends go to the secondary. Because the key spans providers, a retry on the secondary finds the same ledger row as the attempt on the primary.

Ledger rows expire after a TTL longer than the longest retry window. A row that expired too early would let a late redelivery send again.

The ledger is one of three stores the pipeline can't afford to read wrong. Section 13 sets the consistency of every store and what happens when one can't be read.

---

## 13. Consistency per store

| Store | What's stored | Consistency | When it can't be read |
| --- | --- | --- | --- |
| UserPrefs | opt-ins, quiet hours, caps | authoritative within a region; replicated to other regions with a lag of seconds | fail closed: don't send bulk until it can be read |
| Suppression | the do-not-send list | authoritative within a region; unsubscribe confirmations written to every region synchronously | fail closed: when unsure, don't send, especially marketing |
| Delivery ledger | per-send state and key | strong per key (a conditional insert) | fail closed: the event stays queued and retries the claim |
| Ingest queue | pending events | at-least-once, durable | redelivery plus the ledger check |
| DeviceToken validity | live tokens | eventually consistent, pruned from feedback | a dead token is a permanent failure, then pruned |
| Templates | content | eventually consistent | fall back to a default template |
| In-app inbox | delivered items | eventually consistent | rebuild from the delivery ledger |
| Receipts and analytics | delivered and open counts | eventually consistent | best effort; never block a send on analytics |

Three stores fail closed. Sending against wrong preferences or a stale suppression list is a trust and legal failure, and a ledger the pipeline can't check produces duplicates. Everything else is at-least-once or best effort and recovers by retrying or rebuilding. A lost marketing email is acceptable, and an ignored opt-out isn't.

Section 14 covers how a running Phase 1 system reaches this design without downtime.

---

## 14. Migration playbook (S1)

Each step adds one stage to a running system:

1. Inline single channel. The app calls `sendPush()` synchronously. This is fine for an MVP, but the producer waits on the provider and nothing retries.
2. Durable queue and a worker. Producers write to the queue and return, and a worker sends and retries. This is the one step that changes producers, so it comes first.
3. Channel adapters. Email, SMS and in-app arrive behind a common adapter interface, each with its provider's rate limits.
4. Eligibility. Add the preference service, the suppression list, quiet hours and frequency caps.
5. Dedup and digests.
6. Priority lanes. Split critical from bulk into separate queues and workers.
7. Idempotency ledger, then provider failover. Failover waits for the ledger, because without it a retry on the secondary provider can send twice.
8. Receipts, analytics and token cleanup.

Enforce suppression from the day it exists, since sending to an opted-out user is a legal violation. Frequency caps and digests can run in shadow mode first, logging what they would drop while every event still goes out, until the numbers look right. Then switch them to enforce.

Every step after step 2 is safe to ship under load because producers only talk to the durable queue, so a new stage changes nothing they depend on.

Even with every stage in place, the system fails in a handful of recognisable ways.

---

## 15. Failure modes

Each incident is named by the symptom you'd see first.

### One channel's send queue grows while the others drain

Signal: the email or SMS adapter's error rate and queue depth climb together, and push and in-app stay flat.

<details><summary>Cause and fix</summary>The channel's provider is down or throttling. The adapter retries with backoff until its circuit breaker opens, and then new sends go to the secondary provider (section 12). The other channels are unaffected because each has its own send queues and workers (section 7). The idempotency key spans providers, so the failover doesn't double-send.</details>

### Login codes arrive minutes late during a campaign

Signal: critical-lane p99 latency rises in step with the bulk queue's depth.

<details><summary>Cause and fix</summary>Critical and bulk traffic share a queue or a worker pool somewhere between ingest and the provider, often the per-channel send queue. Keep the lanes separate end to end, with dedicated critical capacity (section 10), and shed bulk under sustained overload.</details>

### Push failures grow a little every month

Signal: a rising share of push sends end in APNs 410 `Unregistered` or FCM `UNREGISTERED`.

<details><summary>Cause and fix</summary>Dead tokens aren't being removed, so every event for those users tries them again. Treat both errors as permanent, prune the token, and don't retry (section 9).</details>

### Email opens fall across every campaign at once

Signal: bounce and complaint rates rise at the major receiving domains, followed by a drop in opens everywhere.

<details><summary>Cause and fix</summary>Mailing dead addresses or generating complaints has damaged sender reputation, and receiving domains are filtering your mail. Feed bounces and complaints into the suppression list automatically, rate-limit per domain, and keep SPF, DKIM and DMARC in place (section 9). Reputation recovers slowly, so these controls have to be running before the damage.</details>

### A user receives the same OTP twice

Signal: the SMS provider's logs show two messages for one idempotency key.

<details><summary>Cause and fix</summary>Either a redelivery or failover hit the window between the provider accepting the first send and the ledger recording it, or a send path skipped the claim step. Check the ledger. A second attempt that found a <code>pending</code> row is the known window from section 12. No row at all means a path bypasses the ledger, and that's the bug to fix.</details>

### A user who opted out gets a marketing message

Signal: a complaint or STOP reply from an address or number that's already on the suppression list.

<details><summary>Cause and fix</summary>Eligibility read a stale cached copy of the list, a deferred send went out without re-checking, or an opt-out made in another region hadn't replicated yet. Read the authoritative list and fail closed, re-check suppression when a deferred send is released (section 8), and write unsubscribe confirmations to every region synchronously (section 13).</details>

### One message fails on every retry and its queue stops moving

Signal: the same event ID appears in repeated failures while consumer lag grows on one partition.

<details><summary>Cause and fix</summary>A poison message, a malformed event that always fails rendering or sending, is being retried at the head of the queue. Bound the retries, move it to the DLQ with an alert, and replay it after the fix (section 12).</details>

---

## 16. What this does not solve

- Delivery to the person. A provider's acceptance means the provider has the message. APNs keeps only the latest notification for an offline phone, email can land in spam, and carriers filter SMS. Opens come from the app or a tracking pixel, and they're incomplete.
- Exactly-once sends. The ledger narrows duplicates to a crash between the provider accepting a send and the ledger recording it (section 12). Collapse identifiers hide that duplicate for push. For SMS and email, the user can see it.
- An instant opt-out across regions. Replication takes seconds, so a campaign run from another region can send one more message, except for flows written to every region synchronously (section 4).
- When to send. Scheduling belongs to the workflow engine. Digest windows and quiet-hour releases are triggers it fires.
- What to send. Choosing which users to notify belongs to the producers and to any recommendation system behind them.

Preferences, suppression and the ledger fail closed: when the pipeline can't read them, it doesn't send, and the event waits. Receipts and analytics fail open, so a broken receipt path never blocks a send. A missing template falls back to a default.

---

## 17. Staff-level tradeoffs

| Question an interviewer asks | A good answer | What a staff answer adds |
| --- | --- | --- |
| Is this a scheduler? | No, it delivers messages. | Separates when from how and where, names the fired trigger as the only interface between them, and scopes the scheduler out (opening). |
| How do you avoid sending an OTP twice? | An idempotency key. | Claim, call, record, and what each channel does with a <code>pending</code> row, including the window no provider closes (section 12). |
| What happens when the SMS provider goes down? | Retry. | A circuit breaker, a secondary provider, and a key that spans providers, while the other channels keep draining their own queues (sections 7 and 12). |
| How do OTPs stay fast during a campaign? | A priority queue. | Separate lanes end to end, including the per-channel send queues, with dedicated capacity and bulk that can be shed (section 10). |
| How do you avoid spamming users? | A per-user rate limit. | Dedup, digests with a bounded window, frequency caps, quiet hours in the user's timezone, and the legal sending windows (sections 8 and 10). |
| How much does it cost? | Providers charge per message. | One percent of traffic on SMS is $2M a day, so the fallback order is the main cost control (section 3 and below). |
| What breaks first at 10x? | The queue. | Queues scale by adding partitions. The ledger's write rate and the providers' throughput caps are harder, and provider caps can't be bought past quickly (section 3). |

### Cost model (S2)

| Axis | Driver | Where the money goes |
| --- | --- | --- |
| SMS | carrier cost per message × volume | the largest external cost; route, cap, and keep it for critical messages |
| Email | provider cost per message, plus reputation | cheap per message; reputation is what you can't afford to lose |
| Push and in-app | close to free | compute, and storage for the inbox feed |
| Pipeline compute | events × stages × channels | workers, the dedup store, the ledger |
| Cleanup jobs | token, bounce and STOP processing | cheap to run; skipping them raises waste and damages reputation |

Channel choice is the largest cost decision in the system. Push and in-app first, email as the fallback, and SMS only for critical messages gives the user a better experience and costs less. Digests cut volume, and therefore provider cost, directly. The fallback order and frequency caps together control most of the spend.

### Team boundaries (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| Ingest and router | event intake, eligibility, dedup, routing | `notify(event)`; emits per-channel send jobs |
| Preference service | opt-ins, quiet hours, caps, suppression | `getPrefs(user)`, `isSuppressed(addr)` |
| Template service | content per type, channel and locale | `render(event, channel, locale)` |
| Channel adapters, one per channel | provider protocol, rate limits, retries, tokens or suppression, receipts | `send(rendered) → receipt` |
| Delivery ledger | send state, idempotency keys, audit | `claim(key)`, `record(key, result)` |
| In-app inbox | the feed | `writeInbox`, `getInbox`, `unreadCount` |

The router owns the shared decisions, and each adapter owns one provider's failures. Preferences, suppression and the ledger are shared services that everyone reads and nobody bypasses. An email deliverability team can own the email adapter without touching routing, and a platform team owns preferences and suppression as the compliance surface. Product teams see only `notify(event)`: a producer says what happened and to whom, and never which provider to use.

---

## 18. Canonical prompts

You're in this problem when one event has to reach a user over channels with different failure modes, and the user's preferences and the law decide which channels. These prompts are all this problem:

- Design a notification system for push, email, SMS and in-app.
- Design a notification or alerting service for a product, scoped to a few channels and categories.
- Design an email or SMS delivery service, one or two channels in depth: suppression, reputation, opt-out, cost.
- Design "X liked your post" notifications at scale, with the weight on dedup, digests, the in-app feed and live updates.
- Design OTP and 2FA delivery: the critical lane alone, with low latency, idempotent sends, SMS and a fallback.
- Design a reminder or scheduled-notification system. This one is two problems: the scheduler decides when, and this design decides how and where.

They differ in the channels in scope, in transactional versus marketing traffic, in the digest policy, and in how much of the scheduler you also own. The pipeline stays the same: ingest, eligibility, dedup, render, and per-channel adapters with idempotent retries.

---

## 19. Drill questions

<details><summary>You're asked to design a notification system. Which two problems do you separate first, and which one do you build?</summary>Scheduling, which decides when something fires, and delivery, which decides how and where it reaches the user. You build delivery and treat the scheduler as one more producer whose fired triggers arrive as events.</details>

<details><summary>Walk one event to four channels. Where do preferences, dedup and the idempotency check apply?</summary>Eligibility runs right after ingest and reads preferences, suppression, quiet hours and caps. Dedup and digests come next, then rendering per channel and locale. The fan-out writes a send job to each channel's queue, and each adapter claims the idempotency key for its own channel just before the provider call.</details>

<details><summary>A push token is dead. How do you find out, and why not retry?</summary>The next send fails with APNs 410 <code>Unregistered</code> or FCM <code>UNREGISTERED</code>. That's permanent, so a retry can't succeed. Remove the token from the registry so later events stop trying it.</details>

<details><summary>A campaign damages your sender reputation. What should have prevented it, and how do you recover?</summary>Bounces and complaints should feed the suppression list automatically, sending should be rate-limited per receiving domain, and SPF, DKIM, DMARC and one-click unsubscribe should be in place, with the complaint rate under the 0.3% that Gmail and Yahoo require. Recovery is slow: stop mailing bad addresses, cut volume, and ramp back up while watching bounce and complaint rates.</details>

<details><summary>An OTP arrives twice. Trace the cause. Why is the key hash(event_id, user_id, channel), and why isn't the provider in it?</summary>A worker crashed or failed over after the provider accepted the SMS and before the ledger recorded it, so the retry found a <code>pending</code> row and sent again. The event ID identifies the message, and the channel separates the push and email sends of the same event. The provider is left out so that a retry on the secondary provider finds the same row.</details>

<details><summary>A campaign at 100x normal volume runs during peak logins. How do OTPs stay fast?</summary>OTPs travel in the critical lane, which has its own queues and workers all the way to the provider. The bulk backlog grows in the bulk queues, and under sustained overload bulk is shed.</details>

<details><summary>A user is in Tokyo and the worker is in Virginia. How do you avoid a push at 3 a.m.?</summary>Store the user's timezone with their preferences and evaluate quiet hours in it. Bulk sends inside the window are deferred to the user's morning, and the deferred send re-checks suppression when it's released. Critical messages still go out.</details>

<details><summary>Fifty likes arrive in five minutes. What does the user get, and how did the design produce it?</summary>One push: "X and 49 others liked your post". The likes share a dedup key for the user, type and photo, so they collect in a digest during its time window, and the digest is sent once when the window ends.</details>

<details><summary>The SMS provider fails in the middle of a send. What happens, and how do you avoid paying twice?</summary>The circuit breaker opens and new sends go to the secondary provider. Sends whose ledger rows say <code>sent</code> are skipped. Rows still <code>pending</code> are the ambiguous ones: for OTPs you resend with the same code and accept paying twice for those few messages.</details>

<details><summary>Where does an in-app notification live, and which other designs does it reuse?</summary>In the user's inbox, which is a read-heavy feed. The live update to an open app comes from the realtime messaging design. The notification system only writes the inbox and hands the update over.</details>

<details><summary>For each channel, give a transient and a permanent failure, and the action for each.</summary>Push: a 5xx or throttling response is transient, and a 410 or <code>UNREGISTERED</code> is permanent. Email: a provider 5xx or a soft bounce is transient, and a hard bounce or complaint is permanent. SMS: throttling is transient, and a STOP reply or an invalid number is permanent. In-app: a failed database write is transient. Retry transient failures with backoff, and clean up the registry for permanent ones.</details>

<details><summary>At 10x scale, what breaks first: ingest, the ledger, or a provider limit?</summary>Ingest scales by adding queue partitions. The ledger goes past 4M writes a second and needs more partitions, which is work but within your control. Provider throughput caps, an SMS carrier's rate or a receiving domain's throttle, can't be raised quickly, so they break first for the channels they govern. The response is routing, caps and negotiating capacity ahead of time.</details>

### Mistakes that cost points

- Designing the scheduler when the question is about delivery.
- Putting critical and bulk traffic in one queue anywhere in the pipeline.
- Marking a send as done before calling the provider.
- Retrying a dead token or a suppressed address.
- Evaluating quiet hours in the server's timezone.
- Reading the suppression list from a cache.
- Treating a provider's 200 as proof the user saw the message.

---

## 20. Quick reference

```text
Opening      delivery, not scheduling; isolation, digests, lanes, no duplicate sends
1  Requirements   at-least-once + idempotent; critical p99 in seconds; S4 cuts
2  Questions      transactional vs marketing, who picks the channel, digests, guarantees, law, volume
3  Sizing         20 B/day ≈ 200 K/s; bursts 10-100x; 1% on SMS = $2 M/day; 400 K+ ledger writes/s
4  Phases         inline -> queue + adapters -> eligibility, digests, lanes, ledger -> regions + failover
5  Entities       authoritative: prefs, suppression, ledger; rebuildable: tokens, templates, inbox
6  Access         ingest + eligibility per event; send per (event, channel)
7  Pipeline       shared stages, then a send queue per channel and lane
8  Eligibility    opt-in, suppression (fail closed), quiet hours (user's TZ), caps, fallback order
9  Channels       push: prune 410s; email: reputation + auth; SMS: cost + STOP; in-app: feed write
10 Digests/lanes  dedup key + digest window; critical skips batching and quiet hours
11 Templates      per channel + locale; deterministic rendering
12 Reliability    claim (pending) -> call -> record (sent); collapse id for push; DLQ; failover
13 Consistency    fail closed: prefs, suppression, ledger; the rest heals
14 Migration      queue first; suppression enforced from day one; caps and digests in shadow first
15 Incidents      named by symptom; each points to its section
```

---

## 21. Related notes and references

- The scheduler: [Workflow Engine As A Service](11-workflow-engine-as-a-service.md) and [Workflow Engine, Argo flavor](12-workflow-engine-argo-flavor.md).
- The in-app inbox: [Read-Heavy Feeds](02-read-heavy-feeds.md). Live in-app updates: [Realtime Messaging](03-realtime-messaging.md) and [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md).
- Foundations: [Messaging and Streams](../08-async/01-messaging-and-streams.md) for the durable queue, at-least-once delivery and the outbox; [Messaging in Production](../08-async/04-messaging-in-production.md) for retries and DLQs; [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md); [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md).
- Curriculum: bucket B14, delivery flavor, in the [prompt index](../12-curriculum/03-prompt-index.md).
- Apple's APNs and Google's Firebase Cloud Messaging documentation: token lifecycle, error responses, payload limits, collapse identifiers, priority.
- Email deliverability: SPF, DKIM and DMARC; the Gmail and Yahoo bulk-sender requirements from 2024; SES and SendGrid guidance on suppression lists and reputation.
- SMS: Twilio and carrier documentation on STOP handling, throughput limits, country routing and cost.
- Engineering blogs from Uber, Slack, LinkedIn and Pinterest on their notification platforms: channel routing, preference management, digests, priority lanes.
