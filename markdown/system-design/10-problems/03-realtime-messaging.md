# Chat and Presence (WhatsApp, Discord, Twitch)

## Understanding the problem

A realtime messaging service delivers messages between people within fractions of a second, keeps every device of every participant in the same order, and shows who is online or typing. Here, Alice sends `"On my way"` to Bob in conversation `c42` on Pigeon, a messaging app. Bob has Pigeon open on his phone while his laptop is asleep in his bag, and Alice also has Pigeon open on her tablet. The message must appear on Bob's phone within half a second, on his laptop when it wakes, and on Alice's tablet, with all four screens displaying the conversation in identical order. Alice's phone shows one tick when Pigeon has stored the message and two ticks once one of Bob's devices has received it.

![One message, three device states in conversation c42: Alice sends "On my way", Pigeon stores it first as position 105, confirms one tick, pushes it now to Bob's phone and Alice's tablet, and lets Bob's asleep laptop fetch it on wake. Socket-only traps are listed below.](assets/realtime-messaging/00-overview.svg)

Forwarding a message straight from Alice's network connection to Bob's connection fails as soon as real mobile networks and multiple devices enter the picture. Bob's asleep laptop has no open connection, so it never receives `"On my way"`. If Bob's phone switches from Wi-Fi to cellular mid-delivery, a push can vanish into a dead connection with neither side noticing. If Alice's phone times out waiting for confirmation and retries, `c42` stores `"On my way"` twice unless Pigeon recognises the retry. Ordering messages by arrival time or phone clocks also splits screens whenever two people send at once or phone clocks disagree. At the other end of the scale, the same product has to carry a 2-million-member community channel (`rustlang`, `#general`) and a 1-million-viewer live-stream chat (`live:nova`), where sending a copy to every member's mailbox collapses under fan-out.

> [!NOTE]
> The core invariant has two parts: every durable message is stored once in its conversation's ordered history before any device is notified so offline or disconnected devices catch up from their saved position, and work in huge rooms is bounded by active viewers rather than total membership.

---

## 1. Requirements and scope

### Functional requirements

- Send a text message or a message referencing attached media into a direct message (`c42`), a group of up to `1,000` members (`g7`), a community channel with up to `2 million` members (`#general` in `rustlang`), or a live-stream chat with up to `1 million` viewers (`live:nova`).
- Display every conversation in the exact same order across every device of every member.
- Catch up any device that was offline or disconnected with zero gaps and zero duplicates when it reconnects.
- Support up to `5` devices per user (for example, a phone, laptop, and tablet); every device receives all messages, including messages the user sent from another device.
- Show message receipts in DMs and small groups: stored (one tick), delivered to at least one of the recipient's devices (two ticks), and read; clearing unread state on one device clears it on the user's other devices.
- Show online presence (online now or last seen timestamp) and live typing indicators.
- Support scrolling back through full conversation history, as well as message edits, deletes, and reactions.
- Trigger a mobile or desktop push alert when a recipient has no active connection open to Pigeon.

### Non-functional requirements

| Requirement | Target or guarantee |
| --- | --- |
| Live delivery latency | In the same region, a message reaches an online recipient's screen within `500 ms` at p99, measured from the sender's send call to display on the receiver's device at daily peak. |
| Durability | Any message Pigeon confirms as stored (one tick) in a DM, group, or community channel is never lost across server, zone, or single-region failures. |
| Ordering | Strict total order within every durable conversation; zero ordering guarantee across different conversations. |
| Connection resilience | Restarting or losing a connection-handling server drops no confirmed messages and requires zero manual recovery from users. |
| Concurrent scale (assumed) | `500 million` daily active users, `20 billion` messages per day, and `200 million` concurrently connected devices at daily peak. |
| Large-room cost bound | In communities of millions, per-message delivery work scales with devices actively viewing the channel rather than total membership; in live-stream chat, slow viewers drop old updates instead of delaying others. |
| Presence freshness (assumed) | Online and offline status may lag actual connection state by up to `2 minutes`. |

### Out of scope

| Responsibility | Why it belongs elsewhere |
| --- | --- |
| Global ordering across conversations | No screen interleaves messages from unrelated conversations, and a single global counter would serialize every send worldwide. |
| Voice and video call media | Chat carries only lightweight call-setup signals; audio and video travel over UDP through a separate media relay service with distinct loss and jitter rules. |
| Storing raw image, audio, and video bytes | Large media payloads inflate message storage and stall text delivery; clients upload media directly to [Object Storage](08-object-storage.md) via [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md) and send only a lightweight reference inside the message. |
| Full-text search across message history | Searching arbitrary terms requires a separate [Inverted Index](../09-specialized-structures/03-inverted-index.md) updated asynchronously; with end-to-end encryption the server cannot read plaintext, so search runs locally on each device. |
| Operating mobile push providers | Managing Apple and Google push credentials, retries, and device token lifecycle belongs in the [Notification System](10-notification-system.md), which Pigeon invokes when a device is unreachable. |
| Exact sub-second presence | Tracking millisecond-accurate disconnect times forces synchronous status writes on every mobile handover and breaks whenever a server crashes without running cleanup code. |

Prompts asking for one author publishing to millions of followers where seconds of delay are fine belong to [Read-Heavy Feeds](02-read-heavy-feeds.md). Prompts where several people edit one shared document concurrently belong to [Collaborative Editing](09-collaborative-editing.md).

### Clarifying questions

Ask three or four product questions that materially change storage, fan-out, or privacy before committing to a design.

| Question | Agreed assumption | Why the answer changes the design |
| --- | --- | --- |
| Does the server keep full message history, or delete messages once delivered? | Keep full history (hot recent window plus long-term archive); compare delete-on-delivery as an alternative. | Full history demands petabytes per year and an archive tier; delete-on-delivery (WhatsApp's model) keeps only an offline backlog for up to 30 days. |
| How large is the largest conversation? | Up to `1,000` members for regular groups, `2 million` members for communities, and `1 million` viewers for live streams. | Per-member delivery works up to ~1,000 members; communities and live streams require separate fan-out tiers. |
| Can messages be dropped in the largest rooms? | Never in DMs, groups, or community channels; yes in live-stream chat during spikes. | Live-stream chat can trade durability and completeness for bounded bandwidth and drop-oldest protection. |
| Must messages be end-to-end encrypted (E2EE)? | Plaintext-on-server baseline for history and communities, plus an E2EE extension for DMs and groups. | E2EE removes server-side search, previews, and shared single-copy history, and forces per-device or sender-key encryption. |
| How many devices per user? | Up to `5` linked devices per user (`1.5` active per DAU on average). | Each device needs its own catch-up position, sender sync of own messages, and per-device keys under E2EE. |
| Are delivered and read receipts required in large groups? | Full receipts in DMs and small groups; own read position only in huge channels; none in live chat. | Sending per-message receipts for every member in a large group multiplies write traffic faster than messages. |
| Single region or global deployment? | Global multi-region deployment with zero loss of confirmed messages. | Requires a single home region per conversation for ordering and synchronous nearby-region durability before confirmation. |
| Are legal holds or compliance exports required? | Assume standard retention rules unless regulated. | A legal hold forces retaining server-side archives even if the product prefers deleting delivered messages. |

---

## 2. Back-of-the-envelope sizing

Derive daily volumes, peak rates, reconnect pressure, logical storage, and large-room fan-out directly from the product targets before choosing databases, queues, or server counts.

Assume `500 million` daily active users sending `20 billion` messages per day (`40` messages/user/day), a `3×` peak-to-average multiplier, `1.5` active devices per DAU (`750 million` active devices/day), and `200 million` concurrently connected devices at daily peak. Assume an average push-tier message targets about `3` devices besides the sending device (the recipients' devices plus the sender's other devices), an average logical message record uses `300 bytes` (about `100 bytes` of text plus IDs, timestamps, and metadata), and mobile network switches plus app suspensions cause about `45` reconnects per active device per day.

![Four ceilings derived from product targets: 20B messages/day yield 700K/s peak sends and 2.1M deliveries/s; 750M active devices reconnecting 45 times/day produce 390K reconnects/s; 300 B per message produces 180 TB for 30 days and 2.2 PB/year; 2M-member and 1M-viewer rooms hit 40M/s to 5B/s naive fan-out.](assets/realtime-messaging/01-problem-sizing.svg)

Use `100,000 seconds/day` for the first-pass mental check and `86,400 seconds/day` for exact capacity math ([Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) · [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)):

```text
Daily sends          20B messages / day
  Mental average     20B / 100,000 s                      = 200K msgs/s  (600K/s at 3× peak)
  Exact average      20B / 86,400 s                       ≈ 231K msgs/s  (~230K/s)
  Exact peak (3×)    231K × 3                             ≈ 694K msgs/s  (~700K/s)

Live deliveries      230K/s × 3 target devices            ≈ 700K/s avg, 2.1M/s peak
Per-msg receipts     2 receipts (delivered + read) × 700K ≈ 1.4M/s avg, 4.2M/s peak (naive)

Reconnect catch-up   500M DAU × 1.5 devices × 45/day      = 33.75B (~33.8B) reconnects/day
  Exact rate         33.75B / 86,400 s                    ≈ 390K reconnects/s

Logical history      20B msgs/day × 300 B                 = 6 TB/day (1 copy)
  30-day window      6 TB × 30                            = 180 TB (1 copy) · 540 TB (3 copies)
  Annual history     6 TB × 365                           ≈ 2.19 PB/yr (~2.2 PB, 6.6 PB at 3 copies)

Large-room ceilings
  2M community       2M members × 20 msgs/s               = 40M potential deliveries/s (1 channel)
  1M live stream     1M viewers × 5,000 msgs/s            = 5B potential deliveries/s (1 stream)
```

Four design consequences follow directly from these numbers:

**(1) Delivery and peak writes (`700K sends/s`, `2.1M deliveries/s`):** A single database cannot commit `700K` ordered messages per second, and naive per-message receipts (`1.4M/s` average, `4.2M/s` peak) would double total write traffic unless receipts compress into cumulative positions (Sections 4 and 6).

**(2) Reconnects outnumber average sends (`390K/s` vs `230K/s`):** Mobile reconnects are a primary hot path, not an edge case. Answering "what did this device miss?" must take one cheap read rather than querying every conversation a user belongs to (Section 5).

**(3) Petabyte-scale retention (`180 TB` hot vs `2.2 PB/yr`):** Keeping full history requires splitting recent active messages from a cheaper long-term archive tier, whereas a delete-after-delivery product like WhatsApp stores only a fraction of one day's `6 TB` for offline backlogs (Section 4).

**(4) One fan-out mechanism cannot serve all room sizes (`40M/s` and `5B/s`):** Writing per-member records works for DMs and groups up to `1,000` members, collapses completely on one active 2-million-member community channel, and is impossible on a 1-million-viewer live stream (Section 7).

---

## 3. Minimal baseline and core send flow

Start by solving Tier 1 (DMs and small groups) in a single region with the smallest working design: five components that hold long-lived connections, store messages durably in order before confirming them, push live updates to online devices, and trigger alerts for sleeping devices.

![Baseline architecture: five components in one region. Alice's phone connects over WebSocket to an Edge Server, which calls the Message Service. The Message Service checks membership, commits c42:105 to the Conversation Store before acknowledging Alice, and hands off to the Delivery Router to push to Bob's online phone or call the Push Notification Service for his asleep laptop.](assets/realtime-messaging/02-baseline-architecture.svg)

**(1) Client connection and send:** Each online device keeps one persistent WebSocket open to an Edge Server (a stateless connection terminator; [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) details connection lifecycle, heartbeats, and draining). Alice's phone sends `send(c42, client_msg_id=a1f3, "On my way")` over its socket, and the Edge forwards it with Alice's authenticated `user_id` and `device_id` to the Message Service.

**(2) Durable ordered commit:** The Message Service verifies Alice is an active member of `c42`, assigns the next dense integer sequence number (`seq = 105`) in `c42`'s conversation log, and commits row `(c42, 105)` to the Conversation Store.

**(3) Confirmation after commit:** Only after the Conversation Store commits `105` does the Message Service reply `stored(c42, 105)` to the Edge, which confirms it to Alice's phone. Alice's screen shows one tick (`✓`).

**(4) Best-effort live delivery or push alert:** The Message Service hands `c42:105` to the Delivery Router, which looks up each recipient's active connections, pushes `c42:105` through the Edge to Bob's online phone (and Alice's tablet), and calls the external Push Notification Service for Bob's asleep laptop.

### Public API and WebSocket protocol

Ordinary HTTP endpoints handle history scrollback, media upload links, and membership changes, while one bidirectional WebSocket per device carries live sends, deliveries, catch-up sync, acknowledgments, and typing events:

```text
HTTP control plane
  GET  /v1/conversations/{conv_id}/messages?before={seq}&limit=50   scroll history
  POST /v1/media/presign                                            get Object Storage upload URL
  GET  /v1/media/{media_id}/download?conv_id={conv_id}              get short-lived signed download URL
  POST /v1/conversations/{conv_id}/members                          add or remove members

WebSocket: client to server (baseline)
  send      { conv_id: "c42", client_msg_id: "a1f3", kind: "text", body: "On my way" }
  sync      { conv_id: "c42", after_seq: 104, limit: 100 }
  delivered { conv_id: "c42", through_seq: 105 }
  read      { conv_id: "c42", through_seq: 105 }
  typing    { conv_id: "c42" }

WebSocket: server to client (baseline)
  stored    { conv_id: "c42", client_msg_id: "a1f3", seq: 105 }
  deliver   { conv_id: "c42", seq: 105, sender: "alice", body: "On my way", sent_at }
  receipt   { conv_id: "c42", user_id: "bob", delivered_through: 105, read_through: 105 }
  typing    { conv_id: "c42", user_id: "bob" }
```

### Tracing message 105 and ordering on the device

Every device displays `c42` sorted strictly by `seq`, never by arrival time or by `sent_at`. Phone clocks routinely drift by seconds, and network retries reorder packets. `sent_at` appears next to the bubble as a human-readable timestamp and never decides order.

1. Before its first send attempt, Alice's phone generates `client_msg_id = a1f3` and shows `"On my way"` locally at the bottom of `c42` with a clock icon.
2. When `stored(c42, a1f3, seq=105)` returns, Alice's phone replaces the clock with one tick and places the message at position `105`. If Bob's concurrent message claimed `105` first, Alice's message becomes `106` and slots cleanly beneath Bob's on every screen.
3. Because `seq` is dense (every integer `1..last_seq` exists with no gaps), Bob's phone can detect missing messages immediately. If Bob holds `104` and receives `106`, his app buffers `106`, requests missing `105`, and reveals `105` and `106` together once `105` arrives.
4. Any repeated delivery of `(c42, 105)` is discarded locally because the phone already stores `(c42, 105)`.

> [!IMPORTANT]
> Confirming a send means one thing: `c42:105` is durable in `c42`'s log. Live WebSocket delivery only makes arrival fast; if an Edge or delivery worker fails afterward, devices recover `105` from storage and deduplicate by `(conv_id, seq)`, turning at-least-once delivery into exactly-once display.

This five-component baseline works cleanly for modest traffic on a single database and a handful of servers. At `700K sends/s`, `200M` connections, `390K reconnects/s`, `2.2 PB/yr` of history, `2M`-member communities, `1M`-viewer live streams, end-to-end encryption, and multi-region failover, six concrete bottlenecks force it to evolve. Sections 4 through 9 resolve one bottleneck at a time, completing the push tier first (Sections 4 to 6) before extending to large rooms, presence, encryption, and multiple regions (Sections 7 to 9).

---

## 4. Deep dive: durable conversation log, sequencing, and sharding

### Why naive IDs, split writes, and a single database break

Four failures hit the baseline Conversation Store as soon as concurrent sends and production load arrive:

1. **Timestamps or Snowflake IDs hide gaps:** Global time-sortable IDs such as Snowflake skip millions of unused integers between messages ([Unique ID Generation](../05-scaling-data/06-unique-id-generation.md)). If Bob holds message ID `384999358980050949` and receives a higher ID, his phone cannot tell whether an earlier message was dropped or no ID existed in between.
2. **Checking retries outside the write transaction duplicates messages:** If Alice's phone retries `a1f3` after a timed-out confirmation and two concurrent attempts both check `messages` before inserting, both see no row and store `"On my way"` twice as `105` and `106`.
3. **Writing to the database and calling the Delivery Router separately creates dual-write loss:** If the Message Service commits `c42:105` and crashes before notifying the Delivery Router, Alice sees one tick while Bob's phone never gets a push or alert ([Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md)).
4. **One database cannot absorb `700K sends/s` or `2.2 PB/yr`:** Both peak write throughput and multi-year history exceed a single relational primary by two orders of magnitude.

### Conversation database and key design

Pigeon splits storage by age into two stores. The hot message store holds the most recent `30 days` of active messages in a sharded relational database (MySQL via Vitess, or PostgreSQL) partitioned by `conv_id`, with synchronous majority replication across availability zones so an acknowledged message survives machine or zone loss. Because every row for `c42` (its conversation header, membership rows, messages, and pending delivery event) lives on `c42`'s shard (Shard 42), one local ACID transaction assigns `seq`, checks membership, deduplicates retries, and records the delivery event without any cross-shard coordination.

![Conversation store layout on Shard 42 and ScyllaDB archive. Shard 42 holds conversations (last_seq locked with FOR UPDATE moving 104 to 105), members, messages (PK conv_id and seq, UNIQUE conv_id, sender_device, client_msg_id), and outbox in one atomic transaction. A background job copies messages older than 30 days into ScyllaDB archive partitions keyed by (conv_id, month) and clustered by seq.](assets/realtime-messaging/03-conversation-log-schema.svg)

**(1) Row-locked dense counter (`conversations`):** Locking `c42`'s row first with `SELECT ... FOR UPDATE` serializes concurrent sends and retries for `c42` without modifying the counter yet.

**(2) Idempotent message insert (`messages`):** The primary key `(conv_id, seq)` makes range reads sequential on disk, while `UNIQUE (conv_id, sender_device, client_msg_id)` enforces retry deduplication at the storage layer.

**(3) Atomic delivery handoff (`outbox`):** Committing `outbox(c42, 105)` inside the same transaction guarantees that every committed message eventually emits a delivery event, even if the Message Service crashes right after commit.

**(4) Long-term archive (`ScyllaDB`):** Messages older than `30 days` copy asynchronously into a wide-column archive partitioned by `(conv_id, month)` and clustered by `seq`, so scrolling into old history serves a single-partition range scan.

One single-shard transaction runs on every send to `c42`:

```sql
BEGIN;
  -- 1. Serialize all concurrent sends and retries for c42 without mutating yet
  SELECT last_seq, tier FROM conversations
   WHERE conv_id = 'c42' FOR UPDATE;                                  -- last_seq = 104

  -- 2. Verify active membership on the same shard
  SELECT 1 FROM members
   WHERE conv_id = 'c42' AND user_id = 'alice' AND left_seq IS NULL;

  -- 3. Idempotency check under the lock (READ COMMITTED sees prior commits)
  SELECT seq FROM messages
   WHERE conv_id = 'c42' AND sender_device = 'alice-phone' AND client_msg_id = 'a1f3';
  -- If a row exists, this is a retry: ROLLBACK (zero wasted increment) and return its seq.

  -- 4. Advance counter, insert message, and write outbox event atomically
  UPDATE conversations SET last_seq = 105 WHERE conv_id = 'c42';
  INSERT INTO messages (conv_id, seq, sender_id, sender_device, client_msg_id,
                        kind, body, sent_at)
       VALUES ('c42', 105, 'alice', 'alice-phone', 'a1f3', 'text', 'On my way', now());
  INSERT INTO outbox (conv_id, seq, event_type) VALUES ('c42', 105, 'MessageStored');
COMMIT;
```

Locking `conversations` before checking `messages` closes the concurrent-retry race without wasting a counter increment on duplicates, and rolling back on a retry or DB failure leaves zero holes in `seq`. Holding the row lock for a ~2 ms transaction caps a single conversation at roughly `500 sends/s`. No DM or 1,000-member group approaches `500 sends/s`; a 1-million-viewer live stream does, which is one reason Section 7 moves live chat off this transactional path.

> [!TIP]
> Dense per-conversation `seq` lets every device detect dropped messages (`104` then `106` implies missing `105`) and catch up with one contiguous primary-key range scan. The trade-off is a serialized writer per conversation capped at ~500 sends/s, which fits DMs, groups, and community channels while pushing live streams onto a separate tier.

#### Modeling edits, deletes, reactions, and membership as log entries

Updating a message or removing a member silently in place fails offline devices: Bob's sleeping laptop would never learn that Alice edited `105` or that Dan left group `g7`. Instead, Pigeon appends an explicit entry to the same conversation log:

- **Edits, deletes, and reactions:** Editing `c42:105` appends `c42:131 (kind=edit, target=105)` and also updates row `105`'s current body in the hot store so future history scrollbacks read the latest text (for messages older than `30 days`, either disallow edits past the hot window or apply the update asynchronously to the archive row from event `131`). Deleting `c42:105` appends `c42:132 (kind=delete, target=105)` and tombstones row `105` in storage (plus revoking any attached media reference); offline devices receive `131` or `132` through ordinary catch-up sync and apply the change locally.
- **Membership changes ordered in the log:** When Dan leaves group `g7`, Pigeon appends `g7:120 (kind=member_removed, user=dan)` and sets `left_seq = 120` on Dan's `members` row inside the same transaction. Delivery workers fan out message `s` strictly to members where `joined_seq <= s` and (`left_seq IS NULL` or `s < left_seq`). Dan receives `119` and never receives `121`, regardless of what order asynchronous workers process events.

#### Sending media attachments without bloating chat storage

When Alice sends a 15 MB photo to `c42`, the image bytes never touch an Edge WebSocket or the hot message shards. Alice's phone first calls `POST /v1/media/presign` (which validates file size and MIME type), uploads the photo directly to [Object Storage](08-object-storage.md), and sends `send(c42, kind="media", media_id, thumbnail_meta)` only after the upload finishes. If Alice cancels or loses signal after uploading, an object-storage lifecycle rule deletes unreferenced uploads after `24 hours`. Messages never embed public bucket URLs: when Bob's phone opens the photo, it calls `GET /v1/media/{media_id}/download?conv_id=c42`, which verifies active membership in `members(c42, bob)` (and confirms the message was not deleted) before issuing a short-lived signed download URL. Section 9 explains how media uploads stay single-copy under end-to-end encryption.

### Hot store and archive sizing

Plan hot relational primaries at roughly `5,000` four-statement single-shard commits/s each (leaving headroom for failover and replication lag), and size the 30-day window from Section 2's `6 TB/day` logical volume:

```text
Hot shards (throughput)   700K peak sends/s ÷ 5,000 tx/s per primary  = 140 shards → ~150 shards
Hot storage per shard     180 TB (30d, 1 copy) ÷ 150 shards           = 1.2 TB/copy per shard
Hot storage (3 copies)    180 TB × 3                                  = 540 TB total NVMe
Archive growth            2.2 PB/yr per copy · 6.6 PB/yr (3 copies)
```

Real systems converge on the same split: [Slack migrated its message tables to Vitess](https://slack.engineering/scaling-datastores-at-slack-with-vitess/) sharded by channel ID, and [Discord stores trillions of messages](https://discord.com/blog/how-discord-stores-trillions-of-messages) partitioned by channel and a fixed time bucket (moving from 177 Cassandra nodes to 72 ScyllaDB nodes in 2022). Use change data capture (binlog or WAL tailing) or daily-partitioned outbox tables dropped in `O(1)` so outbox cleanup never generates millions of point-delete tombstones.

---

## 5. Deep dive: per-user inbox, reconnect sync, and session routing

### Why per-conversation sync and naive routing collapse

Once the Conversation Store is sharded across `150` primaries, three delivery and reconnect failures break the baseline:

1. **Per-conversation catch-up triggers `117M reads/s`:** Bob belongs to `300` conversations. When his laptop wakes, asking each of those `300` conversations "anything after my last `seq`?" sends `300` queries across dozens of shards. At `390K reconnects/s` (Section 2), that produces `300 × 390K = 117M reads/s`, over `99%` of which return empty results.
2. **Synchronous Delivery Router calls couple sends to fan-out failures:** Calling `1,000` recipients' edges synchronously from the Message Service stalls Alice's confirmation tick whenever one edge or push call is slow.
3. **Locating Bob's device across `1,400` edges:** With `200M` concurrent connections spread across more than a thousand stateless Edge Servers, fan-out workers need an `O(1)` lookup mapping `bob` to `edge-1` without broadcasting across the fleet.

### Decoupling delivery with Kafka and fan-out workers

An outbox relay reads committed `outbox` rows from each hot shard and publishes `MessageStored(c42, 105)` to Kafka, keyed by `conv_id` so all events for `c42` land on one partition in strict sequence order ([Messaging and Streams](../08-async/01-messaging-and-streams.md) · [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md)). To stop a bursty 1,000-member group from head-of-line blocking 1:1 DMs on a shared Kafka partition, route DMs and small groups onto separate Kafka topics (or dedicated worker pools) from larger push-tier groups.

Fan-out workers consume `MessageStored(c42, 105)`, resolve active members of `c42` as of `seq = 105` (Alice and Bob), and perform three idempotent actions for push-tier conversations:

1. Append a lightweight pointer to each member's per-user inbox (`inbox:alice 7730 -> c42:105`, `inbox:bob 8813 -> c42:105`). Alice gets an entry too so her tablet syncs her own sent messages. For a 1,000-member group, the worker groups recipients by user shard and batches inbox appends per shard instead of running 1,000 sequential round trips.
2. Pipeline `HGETALL sessions:{user}` lookups against the session registry, group online recipient devices by target Edge, and send one batched delivery RPC per Edge (`edge-5` for Alice's tablet, `edge-1` for Bob's phone). For `alice-phone`, which already received `stored(c42, 105)`, the Edge sends only a tiny cursor advance to `7730` so the phone advances its cursor without duplicating the bubble.
3. For registered devices absent from the session registry (Bob's asleep laptop), submit a request to the [Notification System](10-notification-system.md), which collapses multiple alerts per conversation into one notification.

Adding the per-user inbox upgrades the WebSocket sync and delivery frames from per-conversation `seq` (`sync { conv_id, after_seq }`) to a single per-user inbox cursor (`sync { after_cursor: 8810, limit: 500 }`, `deliver { cursor: 8813, conv_id: "c42", seq: 105, ... }`), while keeping per-conversation `delivered` and `read` watermarks independent of the inbox cursor (Section 6). If a fan-out worker crashes mid-batch, Kafka redelivers `MessageStored(c42, 105)`. Unique inbox constraints drop duplicate inserts, and devices ignore duplicate pushes by `(conv_id, seq)`.

### Inbox database and session registry key design

Two derived stores power fast reconnects and live routing: a user-sharded relational Inbox Store (`30-day` window matching the hot message store) and an in-memory Redis Cluster Session Registry. Because both are derived from the authoritative conversation log and membership tables, any discrepancy resolves in favor of the conversation log.

![Derived delivery views: Bob's User Shard holds user_inbox_heads (inbox_head advancing 8812 to 8813, oldest_retained_seq 6200), daily-partitioned inbox rows keyed by (user_id, inbox_seq) with UNIQUE (user_id, event_key) showing laptop cursor 8810 and phone cursor 8813, and user_convs. Redis Cluster holds sessions:bob and sessions:alice hashes with lease expiry plus edge drain sets guarded by Lua CAS on conn_id.](assets/realtime-messaging/04-inbox-and-registry-schema.svg)

**(1) Per-user monotonic inbox head (`user_inbox_heads`):** Each user shard holds one non-partitioned header row tracking `inbox_head` (`8812 -> 8813`) and `oldest_retained_seq` (`6200`). Just like `conversations.last_seq` in Section 4, every inbox append locks `user_inbox_heads` with `SELECT ... FOR UPDATE`, checks whether `(user_id, event_key)` already exists, and increments `inbox_head` only when inserting a new row. Checking under the lock prevents a Kafka replay from wasting an increment and leaving a permanent hole in `inbox_seq` that would trigger endless client catch-up loops.

**(2) Daily-partitioned inbox pointers (`inbox`):** Keyed by `(user_id, inbox_seq)`, the inbox interleaves updates across all of Bob's conversations (`c42` and `g7`) in arrival order. Dropping partitions older than `30 days` is an `O(1)` DDL operation and advances `oldest_retained_seq`, ensuring every live inbox pointer references a message still in the hot message store. The unique key `(user_id, event_key)` (for example `msg:c42:105` or `rcpt:g7:118:bob`) makes Kafka replays harmless while preventing two different group members' receipts for the same `seq` from colliding. Messenger built the same per-user ordered queue model in [Iris (2014)](https://engineering.fb.com/2014/10/09/production-engineering/building-mobile-first-infrastructure-for-messenger/).

**(3) Session hash lookup (`sessions:{user_id}`):** Fan-out runs one `HGETALL sessions:bob` per recipient. Each field maps `device_id -> {edge_id, conn_id, lease_expires_ms}`. Storing `lease_expires_ms` inside each field value (or setting per-field expiry via `HEXPIRE` in Redis 7.4+) lets fan-out ignore expired device leases immediately even while another device of the same user remains online.

**(4) Graceful edge drain and CAS delete (`edge:{edge_id}`):** Each Edge tracks its local `(user_id, device_id)` set for rolling deploys and cleans up on disconnect via a Redis Lua compare-and-delete script: delete `sessions:bob[bob-phone]` only if its stored `conn_id` still equals the closing socket's `conn_id`. If Bob's phone already reconnected on `edge-2` with `conn_id = k99`, slow cleanup on `edge-1` sees `k91 != k99` and leaves the live session untouched.

Two supporting tables sit alongside `members` and `inbox` without requiring two-phase commits across shards:

| Table | Shard key & primary key | Source of truth or derived | Answers |
| --- | --- | --- | --- |
| `members` | `conv_id` · `(conv_id, user_id)` | Authoritative | Who is in `c42` as of `seq = 105`? |
| `user_convs` | `user_id` · `(user_id, conv_id)` | Derived from `member_added` / `member_removed` Kafka events | Which conversations does Bob belong to (chat list and 30-day reset)? |
| `devices` | `user_id` · `(user_id, device_id)` | Authoritative | Registered devices, `push_token`, `device_list_version`, `identity_key` (Section 9), and `revoked_at` |

Because `members` and `user_convs` live on different sharding keys, membership changes never run a cross-shard transaction: `join` and `leave` commit to `members` plus `outbox` on the `conv_id` shard, and Kafka workers upsert `user_convs` idempotently using monotonic `joined_seq` and `left_seq` so replayed events never resurrect a removed member.

#### Revoking a lost device over long-lived WebSockets

A WebSocket stays open for hours or days, long past a short-lived authentication token's expiry. When Bob logs out a stolen laptop remotely, Pigeon sets `revoked_at` and increments `device_list_version` in `devices(bob, bob-laptop)`, looks up `sessions:bob[bob-laptop]` in Redis, and sends an immediate `disconnect(bob-laptop)` command to its Edge so the socket closes within seconds. As a backstop if that command drops, each Edge verifies active session versions periodically (for example every few minutes) and disconnects any device whose session fails validation.

### Reconnect sync without gaps or duplicates

When Bob's laptop wakes with saved cursor `8810`, the order of operations is critical. If the laptop reads `inbox:bob > 8810` first and registers its session in Redis second, a message appended as `8814` in the millisecond between the read and the registration misses both the sync query and live push, leaving `8814` invisible until a later sync.

![Reconnect sync sequence for Bob's laptop at cursor 8810. Step 1 connects to Edge 2, registers sessions:bob laptop to edge-2 in Redis first, and starts buffering incoming live deliveries. Step 2 runs sync(after=8810) to range-read 8811 to 8813 and batch-fetch c42:104, g7:52, and c42:105. Step 3 buffers arriving live 8814, flushes 8811 to 8813 then deduplicated 8814 in order. Step 4 commits messages and cursor 8814 in one local SQLite transaction. Bottom shows the 30-day reset fallback.](assets/realtime-messaging/05-reconnect-sync.svg)

**(1) Register first, buffer live pushes:** Edge 2 writes `sessions:bob[bob-laptop] -> {edge-2, k99, exp}` immediately after authentication and opens a short per-connection live buffer so incoming deliveries never race ahead of the replay.

**(2) Single range read plus batch fetch:** Bob's laptop sends `sync(after=8810, limit=500)`. Edge 2 reads Bob's inbox after `8810` (`8811`, `8812`, `8813`) in one range query and fetches `(c42:104, g7:52, c42:105)` in one batch from the hot message shards.

**(3) Ordered flush with deduplication:** Suppose live entry `8814` arrives from a fan-out worker while step 2 is in flight. Edge 2 holds `8814` in the buffer, streams `8811..8813` first, then flushes buffered live entries with `inbox_seq > 8813` (dropping any entry already covered by the sync page). If the laptop missed more than `500` entries (still within 30 days), the response sets `has_more = true` and the laptop loops from `9310`, persisting each page's cursor so a mid-sync disconnect never restarts from `8810`.

**(4) Atomic local commit:** Bob's laptop files `c42:104` and `c42:105` into `c42`, `g7:52` into `g7` by each conversation's `seq`, and saves the messages plus `cursor = 8814` in one local SQLite transaction. Saving the cursor before the messages risks losing three messages on an app crash; saving messages first risks only a harmless duplicate replay on next launch.

Devices also run a lightweight `sync` when returning to the foreground, every few minutes while idle, or immediately if a live push skips an inbox number (receiving `8813` while holding `8811`).

#### Recovering a device away longer than 30 days

Bob's tablet has sat in a drawer for six weeks, so its cursor is below `oldest_retained_seq` (`6200`). Rather than replaying tens of thousands of expired inbox rows, `sync` returns `reset`. The tablet loads a snapshot: Bob's conversation list from `user_convs` with each chat's `last_seq` and unread count, plus the newest page of messages for the chats visible on screen, and sets its cursor to Bob's current `inbox_head` (`8813`). Older history loads lazily from the hot store or ScyllaDB archive as Bob scrolls.

### Edge fleet, heartbeat, and inbox sizing

Connection state, heartbeats, and inbox writes size the delivery plane:

```text
Edge memory / conn    ~32 KB (TLS state, kernel socket buffers, goroutine stack, bounded send queue)
Per edge (200K conns) 200K × 32 KB                              = 6.4 GB connection state
Edges at 100% load    200M peak conns ÷ 200K per edge           = 1,000 edges
Edges at 70% target   1,000 ÷ 0.70                              ≈ 1,430 edges (~1,400 edges)
Heartbeats            200M conns ÷ 30 s                         ≈ 6.7M/s (~4,800/s per edge)
Batched lease renew   6.7M/s ÷ 500 sessions per Redis pipeline  ≈ 13.4K Redis pipeline calls/s

Inbox appends         20B msgs/day × ~2 members/msg (DM heavy)  = 40B entries/day
                      40B ÷ 86,400 s                            ≈ 460K/s avg · ~1.4M/s peak (3×)
Inbox storage         40B/day × ~64 B (compact row + indexes)   ≈ 2.56 TB/day per copy
30-day inbox window   2.56 TB × 30                              ≈ 77 TB per copy (~231 TB at 3 copies)
Inbox shards          1.4M/s peak ÷ 10K small appends/s/primary ≈ 150 user shards (~510 GB/copy each)
Registry lookups      ~1.4M–2.1M HGETALL/s at peak (one lookup per recipient covers all their devices)
```

Inbox primaries sustain roughly twice the transactions per second of hot message shards (`~10K/s` vs `~5K/s`) because each inbox write touches only two narrow rows without message bodies or membership checks, and fan-out workers can batch appends targeting the same user shard. The `30%` edge headroom absorbs a lost availability zone and rolling-deploy reconnects. [WhatsApp proved over 2 million TCP connections on a single Erlang/FreeBSD box](https://blog.whatsapp.com/1-million-is-so-2011), so `200K` connections per edge is conservative and must be settled by load-testing actual traffic mixes. Because heartbeats (`6.7M/s`) outnumber peak sends by `10×`, edges answer them locally and renew Redis leases in pipelined batches so heartbeats never touch the Message Service.

To stop one phone on a stalled 2G connection from exhausting edge RAM, give every WebSocket a bounded send queue (for example `256 KB` or `200` frames). If the queue fills, the Edge closes that socket cleanly; the phone reconnects when signal returns and catches up from its inbox cursor.

#### Same-region delivery latency budget

| Step | Work | Planning budget |
| --- | --- | ---: |
| Alice's phone to Edge 3 | Half a mobile round trip | `50 ms` |
| Message Service transaction | Single shard, `FOR UPDATE` + 3 writes | `10 ms` |
| Outbox relay, Kafka, fan-out worker | WAL/binlog capture + consumer handoff | `30 ms` |
| Inbox shard append | Single user shard transaction | `10 ms` |
| Redis lookup + RPC to Edge 1 | `HGETALL` + internal push | `5 ms` |
| Edge 1 to Bob's phone | Half a mobile round trip | `50 ms` |
| **Typical same-region total** | | **`~155 ms`** |

A `~155 ms` typical budget leaves `~345 ms` of headroom under the `500 ms` p99 target for slow cellular links and storage tail latency.

---

## 6. Deep dive: receipts, read state, and multi-device sync

### Why per-message receipts double fleet write traffic

Section 2 showed that sending a separate delivered event and read event for every delivered message adds `1.4M events/s` on average (`4.2M/s` peak), more than double the message send rate. Worse, in a 1,000-member group, one message would send `999` delivered receipts and `999` read receipts back to Alice within seconds. Separately, when Bob reads `c42:105` on his phone, his laptop still holds an unread badge unless read state replicates across Bob's own devices.

### Monotonic watermarks and three distinct cursors

Pigeon replaces per-message receipts with two monotonic positions per user per conversation in `read_state(conv_id, user_id)`, sharded by `conv_id` alongside `members` so checking the minimum across a small group's members stays on one shard: `delivered_through` and `read_through`. Both only ever move forward (`GREATEST(delivered_through, 105)`). Keeping three cursors distinct avoids the most common multi-device sync bug:

| Position | Scope | Stored where | Purpose |
| --- | --- | --- | --- |
| Device inbox cursor | Per `(user_id, device_id)` | Local SQLite on device (`8813` phone, `8810` laptop) | Drives reconnect `sync(after=cursor)` without skipping messages |
| `delivered_through` | Per `(conv_id, user_id)` | `read_state` table (max across Bob's devices) | Advances Alice's single tick (`✓`) to two ticks (`✓✓`) |
| `read_through` | Per `(conv_id, user_id)` | `read_state` table (max across Bob's devices) | Clears unread badges across Bob's devices and drives read receipts |

![Receipts as monotonic watermarks and multi-device badge sync. Step 1: Bob's phone sends debounced delivered(c42, 105) and read(c42, 105), advancing delivered_through and read_through from 103 to 105 in read_state. Step 2 appends one receipt into Alice's inbox marking messages up to 105 delivered and read. Step 3 appends read_state into Bob's own inbox so his laptop clears its unread badge. Bottom shows group g7 read_state rows where Dan at 112 keeps message 118 at one tick.](assets/realtime-messaging/06-receipts-and-multidevice.svg)

**(1) Cumulative per-conversation watermarks:** After saving new messages locally (whether from live pushes, `sync`, or a 30-day `reset` snapshot), Bob's phone sends debounced per-conversation watermarks such as `delivered(c42, through=105)` (and `delivered(g7, through=52)` if `g7` also advanced), batched at most once per second. Sending explicit `(conv_id, through_seq)` pairs instead of overloading a single inbox cursor ack avoids storing per-device acked inbox offsets and re-reading `inbox` on the server to map cursor ranges back to conversations. Pigeon raises Bob's `delivered_through` in `c42` from `103` to `105`. When Bob opens `c42` with `105` visible, his phone sends debounced `read(c42, through=105)`, raising `read_through` to `105`.

**(2) Single receipt to Alice's inbox:** Only if `delivered_through` or `read_through` actually increased (and Bob's privacy setting permits read receipts) does Pigeon append one `receipt(c42, bob, 105)` entry to Alice's inbox. Alice's devices mark every message of hers up to `105` as delivered or read. One event covers any burst of messages, and flowing through Alice's inbox ensures her offline devices learn of the ticks on sync.

**(3) Cross-device unread clearing via Bob's own inbox:** Raising `read_through` also appends `read_state(c42, 105)` into Bob's own inbox. His laptop receives it live (or on wake) and clears its unread badge for `c42` automatically.

#### Group receipts and large-group bounds

In group `g7`, Alice sends message `118`. Pigeon stores one `read_state` row per member (`bob: 118/118`, `carol: 118/115`, `dan: 112/112`). For small groups (say up to `50–100` members), message `118` flips to two ticks once `min(delivered_through)` across other members reaches `118`, and shows read-by-all once `min(read_through) >= 118`. Because Dan is still at `112`, `118` keeps one tick while the "Message info" view lists Bob (read), Carol (delivered), and Dan (pending). For larger groups (`100` to `1,000` members), Pigeon stops pushing per-member receipt notifications to the sender's inbox and keeps only each user's own `read_through` for unread badges, computing message-info lists on demand from `read_state`.

---

## 7. Scaling beyond 1,000 members: channel tier and live tier

Sections 3 through 6 complete the push tier for DMs and groups up to `1,000` members. Growing past `1,000` members breaks per-member inbox writes completely and introduces two distinct extensions: durable community channels (`rustlang`, `2M` members) and lossy live-stream chat (`live:nova`, `1M` viewers).

### Why the push tier collapses at 2M members

Bob joins `rustlang`, a community with `2 million` members whose `#general` channel receives `20 messages/s` during busy hours. Running the push tier writes one inbox row per member per message:

```text
One busy channel (#general)   2M members × 20 msgs/s  = 40M inbox writes/s
Entire Pigeon inbox fleet     150 shards at peak      ≈ 1.4M inbox writes/s
```

One community channel would demand nearly `30×` the write capacity of the entire global messaging fleet. Meanwhile, almost nobody in `rustlang` is reading `#general` right now: [Discord observed](https://discord.com/blog/maxjourney-pushing-discords-limits-with-a-million-plus-online-users-in-a-single-server) that roughly `90%` of connected sessions in massive servers are passive (the user has the app open, looking at another chat or server).

### Channel tier: community processes, relays, and channel heads

The channel tier preserves the durable conversation log (`#general:9001` still commits through Section 4's hot shard) and drops per-member inbox writes completely. When Kafka delivers `MessageStored(#general, 9001)` with `tier = channel`, the fan-out router forwards it to the Community Process owning `rustlang`.

![Channel tier delivery for rustlang (2M members, 200K online, zero inbox writes). Bob's #general:9001 commits to the log only and enters the Community Process, which sends one copy to each of 14 relays (step 1) pushing live to ~20K active sessions and batched summaries to ~180K passive sessions, and updates Channel Heads (step 2). Bottom shows passive Carol reading channel_heads (step 3) and loading #general through a consistent-hashed Coalesced History Cache (step 4).](assets/realtime-messaging/07-channel-tier.svg)

**(1) Active vs. passive split across relays:** The Community Process tracks `rustlang`'s `200K` online sessions in two sets: active sessions (`~10%`, `~20K` devices currently viewing `rustlang`) subscribe live only to their currently open channel (such as `#general`) so a 50-channel community does not multiply fan-out `50×`, receiving sidebar unread updates for other channels through batched `channel_heads` summaries. Passive sessions (`~90%`, `~180K` devices showing another app screen) receive only compact unread summaries every few seconds. Because one machine cannot fan out to `20K` sessions directly at `20 msgs/s`, the Community Process sends one copy of `#general:9001` to each Relay (capped at `15,000` sessions per relay, matching Discord's relay model; `200K ÷ 15K ≈ 14` relays). Each relay checks cached channel permissions locally, subscribes to kick/ban invalidation events from the Community Process (failing closed on short cache TTL expiry so a kicked user stops receiving messages within seconds), and writes to its share of edges.

**(2) Channel heads replace per-member inboxes:** The Community Process updates one row in `channel_heads`: `#general -> 9001`. Each message costs `~20K` socket writes plus `1` head update instead of `2M` inbox writes.

**(3) Passive open and unread badges:** When passive Carol switches into `rustlang`, her app fetches `channel_heads` and compares them with her local read positions (`#general: 8990 < 9001` shows unread; `#help: 412 = 412` shows read).

**(4) Request-coalesced history reads:** Right after an announcement in `#general`, `50,000` members open `#general` in the same second and request the newest page of `#general`. Routing history reads by `channel_id` via consistent hashing to a Coalesced History Cache collapses `50,000` identical concurrent requests into `1` query against `#general`'s hot shard, while Carol's session switches from passive to active.

Two special cases round out the channel tier:

- **Direct mentions vs. `@everyone`:** Mentioning `@bob` appends `1` entry to Bob's personal push inbox so he gets alerted even while passive or offline. Mentioning `@everyone` never writes `2M` inbox entries; instead it updates `everyone_seq = 9001` on `channel_heads` so clients compare it with their read position on open, and submits a single rate-limited campaign job to the [Notification System](10-notification-system.md).
- **Community Process failure recovery:** All session tracking in the Community Process is derived in-memory state. If its host crashes, a replacement process starts on another node, reloads `channel_heads` from the channel logs' `last_seq`, and edges re-subscribe their connected `rustlang` sessions with jitter over a few seconds; zero messages are lost because `#general:9001` is durable in the hot store.

### Live tier: write filters, sampled frames, and drop-oldest queues

During a hype moment on `live:nova`, `1 million` viewers watch while `5,000 viewers/s` send chat messages. Even with zero inbox writes, pushing every message to every viewer requires `5,000 × 1M = 5 billion writes/s`, and no human can read `5,000` lines per second. Live-stream chat therefore drops per-message durability and completeness on the hot path and runs as a completely isolated service sharing only the Edge fleet.

![Live tier for live:nova (1M viewers, 5,000 sends/s). Step 1 applies octagonal Write Filters (rate limit, slow mode, moderation). Step 2 samples accepted messages inside an in-memory Origin into <=20 messages per 100 ms frame (with async writes to a Replay and Mod Log). Step 3 fans frames through 10 Regional Relays to 100 Edges (10K viewers each, 2.4 Gbit/s). Step 4 shows one slow viewer's 8-frame send queue dropping oldest frame f1 so f9 fits without stalling others.](assets/realtime-messaging/08-live-room.svg)

**(1) Write filters:** Per-user rate limits ([Distributed Rate Limiter](01-distributed-rate-limiter.md)), slow mode, follower-only or subscriber-only gates, and automated moderation filter incoming sends before they enter the room.

**(2) In-memory origin with `100 ms` frame sampling:** One in-memory Origin process owns `live:nova` and skips the transactional SQL store altogether. It assigns display sequence numbers, preserves moderator and highlighted messages, samples ordinary chat down to at most `20` messages per `100 ms` frame (`10 frames/s`), and appends accepted messages asynchronously to a separate replay/moderation log for VOD chat replay.

**(3) Relay-to-edge broadcast tree:** The Origin pushes each frame (`~3 KB`) to `10` regional relays (`10 × 10 = 100 sends/s`), and each relay forwards to `10` edges (`100` edges total). Each edge serializes the frame bytes once and writes the identical buffer to its `10K` connected viewers:

```text
Edge write rate     10K viewers × 10 frames/s                 = 100K socket writes/s
Edge egress         100K writes/s × ~3 KB/frame               ≈ 2.4 Gbit/s per edge
Total stream egress 100 edges × 2.4 Gbit/s                    ≈ 240 Gbit/s for one 1M-viewer stream
```

**(4) Bounded drop-oldest viewer queues:** Each viewer socket holds an `8-frame` send queue (`800 ms` of chat). When a slow viewer's network stalls and `f9` arrives into a full queue, the edge evicts `f1` (oldest frame) rather than blocking the relay or disconnecting the viewer. New viewers joining mid-stream receive the last `50` messages straight from relay RAM; there is no reconnect resume and no receipts.

> [!TIP]
> Isolating the Live tier from DMs and groups protects durable chat from two opposite failure modes: a sudden `5,000/s` stream spike cannot saturate transactional hot shards or Kafka partitions, and a sampling bug in live chat can never silently drop a DM.

### Comparing the three delivery tiers

| Dimension | Push tier | Channel tier | Live tier |
| --- | --- | --- | --- |
| Example | `c42`, `g7` (`≤ 1,000` members) | `#general` in `rustlang` (`2M` members) | `live:nova` (`1M` viewers) |
| Stored on write path | Hot log row + 1 inbox entry per member | Hot log row only (`0` inbox writes) | None on hot path (async replay log) |
| Live delivery | Every online device of every member | Active sessions via relays (`≤15K`/relay) | `100 ms` sampled frames via relays & edges |
| Offline catch-up | Single range read from inbox cursor | Compare `channel_heads`, fetch channel log | Last `50` messages from relay RAM on join |
| Receipts | Delivered + read watermarks | Own read position only | None |
| Behavior under overload | Delays; never drops | Delays; never drops | Samples at origin; drops oldest frame per viewer |
| Work per message | `O(members × devices)` | `O(active sessions) + 1` head update | `1` frame per edge every `100 ms` |

The tier is a property of the conversation set at creation. Growing a push-tier group past `1,000` members is an explicit product promotion into a community channel because the group gives up per-member receipts and (if enabled) end-to-end encryption.

---

## 8. Deep dive: presence and typing indicators

### Why boolean status flags and contact-list pushes fail

Two obvious presence designs break immediately in production:

1. **Storing `is_online = true/false` updated on connect and disconnect:** When an Edge Server loses power or crashes, its disconnect handler never executes. Every user who was connected to that edge remains permanently "online" until someone manually cleans up the table.
2. **Pushing every online/offline change to all contacts:** Assume a user toggles online or offline `20` times per day across app opens and closes, and has `300` contacts:

```text
Status transitions    500M DAU × 20 changes/day ÷ 86,400 s    ≈ 115K changes/s
Push to all contacts  115K changes/s × 300 contacts           ≈ 35M pushes/s
```

Broadcasting `35M` presence pushes/s exceeds peak message deliveries (`2.1M/s`) by more than `16×`, and almost all of those contacts do not even have Alice visible on their screens.

### Lease-backed online status and watcher subscriptions

Pigeon derives online status from expiring session leases and pushes changes strictly to watchers (devices whose current screen actually displays that user, such as an open DM or visible rows of a contact list, matching [Slack's visible-user presence model](https://slack.engineering/real-time-messaging/)).

![Presence watcher fan-out and lease timeline. Band A contrasts pushing Alice's offline event to all 300 contacts (35M pushes/s) against pushing only to the 2 edges watching presence:alice (0.35M pushes/s, a 100x reduction). Band B shows a 90 s lease plus 30 s grace timeline: a 15 s Wi-Fi to cellular handover stays online with zero flicker, while an edge crash expires cleanly into offline at 120 s.](assets/realtime-messaging/09-presence-and-leases.svg)

**(1) Watcher-only fan-out (`presence:{user_id}`):** The Presence Service shards by `user_id` in memory. When Bob opens `c42`, his app subscribes to `presence:alice` (receiving her current status immediately); when he leaves `c42`, it unsubscribes. The shard stores watchers grouped by Edge Server (`edge-1: bob`, `edge-4: carol`) and sends `1` RPC per watching edge. Because an average user appears on only `~3` screens at a time, fleet-wide presence traffic drops `100×` from `35M/s` to `~0.35M pushes/s` (`115K × 3`). In communities with `200K` online members, the Community Process publishes a periodic aggregate count (`12,400 online`) plus watcher subscriptions only for the rows scrolled into view on the member list.

**(2) Hiding mobile handovers (`90 s` lease + `30 s` grace):** Each Edge renews a device's `90-second` session lease every `30 seconds` *only* after that device answers a heartbeat (never blindly on a timer for silent sockets). A user is online while any of their devices holds an unexpired lease. When a user's *last* device closes cleanly or its lease expires, Presence waits a `30-second` grace period before publishing `offline` and writing `last_seen`. Brief Wi-Fi-to-cellular handovers reconnect inside the window with zero status flicker.

**(3) Automatic recovery from crashed edges:** When an Edge dies without sending a disconnect event, its leases stop renewing, expire within `90 s`, wait `30 s` of grace (covering fast reconnects to surviving edges), and transition genuinely disconnected users to `offline` within the `2-minute` NFR ceiling.

### Ephemeral typing indicators

Typing events are never stored in any database or inbox. While Bob types in `c42`, his app sends `typing(c42)` at most once every `3 seconds`. Edge 1 forwards it to the devices currently viewing `c42`. Alice's app starts a `5-second` local hide timer on each event so a dropped "stopped typing" packet clears itself cleanly. In large channels with hundreds of concurrent viewers, the Community Process either collapses updates into `"several people are typing"` or suppresses typing events altogether.

---

## 9. Deep dive: end-to-end encryption and multi-region operation

### End-to-end encryption: per-device fan-out and sender keys

Under end-to-end encryption (E2EE), only participant devices hold decryption keys; Pigeon stores and routes opaque ciphertext. Removing server plaintext eliminates server-side search, server link previews, content spam filtering, and server-supplied history for newly linked devices. It also breaks two core assumptions of the plaintext push tier:

1. **One shared ciphertext breaks multi-device 1:1 chats:** Every linked device maintains its own pairwise cryptographic session (via X3DH asynchronous session setup from uploaded identity keys, signed prekeys, and one-time prekeys in a Key Directory, followed by the Double Ratchet deriving a fresh key per message). Bob's phone and laptop cannot decrypt the same pairwise ciphertext.
2. **Pairwise encryption breaks groups:** In `g7` (`12` members × `2` devices = `24` devices), encrypting pairwise forces Alice's phone to encrypt and upload `23` ciphertexts per message. At `1,000` members (`2,000` devices), one text message requires `2,000` uploads from one phone.

![End-to-end encryption comparing 1:1 client fan-out and group sender keys. Left: in c42, Alice's phone encrypts 3 separate ciphertexts (bob-phone, bob-laptop, alice-tablet), the server enforces a device-list check before assigning seq 105, and stores opaque per-device queues deleted on ack. Right: in group g7 (24 devices), Alice distributes one sender key pairwise once, then sends 1 ciphertext per message for server fan-out; when Dan leaves at g7:120, remaining senders rotate pairwise.](assets/realtime-messaging/10-e2ee.svg)

**(1) 1:1 client fan-out (`c42`):** Alice's phone encrypts `c42:105` three separate times: for `bob-phone`, `bob-laptop`, and `alice-tablet` ([WhatsApp's multi-device model](https://engineering.fb.com/2021/07/14/security/whatsapp-multi-device/)).

**(2) Device-list version check and per-device queues:** Pigeon verifies that Alice's payload covers every active device in Bob's and Alice's current device lists; if Bob recently added a device, the server rejects the send and attaches the updated device list so Alice's phone fetches its prekey bundle and retries. Once valid, Pigeon assigns `seq = 105` and writes each ciphertext into its target device's queue instead of a shared inbox pointer. Under WhatsApp's delete-on-delivery policy, the server deletes each device's ciphertext immediately upon device ack and expires undelivered copies after `30 days`. Linking a new device alters the user's cryptographic security code visibly on contacts' phones so a compromised server cannot silently inject a hidden device.

**(3) Group sender key setup (`g7`):** Before her first message in `g7`, Alice's phone creates a symmetric sender key and delivers it once to the other `23` devices over their pairwise sessions.

**(4) Single-ciphertext group sends and removal rotation:** Afterward, Alice encrypts each group message once with her sender key and uploads `1` ciphertext; Pigeon fans out those identical bytes to all `23` devices. When Dan leaves at `g7:120`, he still possesses earlier sender keys, so every remaining member generates a fresh sender key and redistributes it pairwise before sending again (`~2,000` key messages per active sender in a 1,000-member group). That `O(devices)` rotation cliff explains why E2EE groups carry a strict size cap and why 2-million-member community channels remain unencrypted on the server.

When Bob links a brand-new laptop, neither the laptop nor the server can decrypt past messages. Bob's primary phone encrypts a bundle of recent history and transfers it directly (or via an ephemeral encrypted blob) to the newly linked laptop.

Three operational details matter under E2EE:

- **Single-upload encrypted media:** Sending a 15 MB photo in a 1,000-member E2EE group never encrypts or uploads the photo `2,000` times. Alice's phone generates a fresh 256-bit symmetric media key, encrypts the photo once, uploads that single ciphertext blob to Object Storage via `POST /v1/media/presign`, and sends `(media_id, media_key, sha256)` inside the small E2EE message payload.
- **One-time prekey exhaustion:** If Bob's laptop stays offline for weeks and exhausts its batch of uploaded one-time prekeys in the Key Directory, X3DH falls back to Bob's signed prekey alone, preserving confidentiality while temporarily giving up single-message forward secrecy on the very first message until the laptop reconnects and replenishes its prekey pool.
- **Metadata remains visible to the server:** Even with E2EE message bodies and encrypted media blobs, Pigeon still observes `conv_id`, `sender_id`, recipient IDs, `sent_at`, payload byte size, and client IP addresses to route traffic, enforce rate limits, and deliver push alerts.

### Multi-region homing and failover

With global users, connecting every device to its nearest Edge Server keeps WebSocket handshakes and heartbeats local, while placing every conversation in a single home region (initially the creator's region) keeps `seq` assignment single-writer with zero cross-region consensus per send. Each user's inbox and session registry live in that user's own home region.

![Multi-region homing between Region EU (c42 home) and Region US (Bob's home). Step 1 routes Bob's US send across to EU (+80 to 100 ms RTT). Step 2 commits seq 106 on EU Hot Shard across a 2-of-3 quorum with nearby EU-B and a witness region (+15 ms, RPO 0). Step 3 mirrors MessageStored asynchronously via Kafka to US Fan-out for Bob's US inbox and edge. Step 4 shows the 3-Region Consensus Lease fencing regional failover.](assets/realtime-messaging/11-multi-region.svg)

**(1) Cross-region send to conversation home:** When Bob (in the US) sends `c42:106` into a conversation homed in EU, his US Edge forwards the send to the EU Message Service, adding `~80–100 ms` of transatlantic RTT (`~240–255 ms` total, well within the `500 ms` target).

**(2) Cross-region durability trade-off on commit:** Synchronous 2-of-2 replication between `EU` and `EU-B` alone would halt every write if `EU-B` went down, while allowing unilateral failover on partition would risk split-brain. Achieving `RPO = 0` without halting writes on a standby outage requires a 2-of-3 quorum (two nearby full-data regions `EU` and `EU-B`, plus a lightweight witness/tie-breaker region, or three nearby regions in Raft/Paxos):

| Replication mode | Latency added to send | If one region fails completely |
| --- | --- | --- |
| Synchronous 2-of-3 quorum (`EU`, nearby `EU-B`, witness) | `+10–20 ms` per send | Zero confirmed messages lost (`RPO = 0`); surviving two regions keep quorum and match the durability NFR |
| Asynchronous replication | `0 ms` added | Last `~1 s` of confirmed messages may be missing after failover; unconfirmed clients retry |

**(3) Async cross-region event fan-out:** Once committed in EU, `MessageStored(c42, 106)` mirrors asynchronously over Kafka to the US region, where a US fan-out worker appends to Bob's US inbox shard and pushes to Bob's US Edge (while Alice receives local `< 155 ms` EU delivery). Presence and typing remain regional and cross regions only for active watchers in another region.

**(4) Fenced regional failover (`3-Region Consensus Lease`):** If EU suffers a full regional outage, a standby region cannot immediately start minting `c42:107` while a partitioned-but-alive EU primary might still accept writes and create conflicting sequence numbers. A three-region consensus lease ([Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) · [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md)) grants EU exclusive write authority under `epoch = 4`. EU halts writes safely before its lease expires; the standby region (`EU-B`) waits out lease expiry plus clock-skew margin, claims `epoch = 5`, and resumes `c42` cleanly. Any outbox rows replayed after `EU-B` takes over are deduplicated safely by `UNIQUE (user_id, event_key)` on inboxes and `(conv_id, seq)` on clients.

---

## 10. Full evolved architecture and end-to-end lifecycle

Every component earned across Sections 3 through 9 now composes into three planes separated by statefulness, durability, and fan-out guarantees.

![Full evolved architecture across three planes. Plane 1: Client Devices connect to 1,400 Stateless Edges feeding Presence Shards, Push Service, and presigned Media Storage. Plane 2: Message Service and Kafka feed the Push Tier (Fan-out Workers and ReadState), Channel Tier (Community Process, 14 Relays, Channel Heads, Coalesced Cache), and isolated Live Tier (Write Filters, Live Origin, 10 Relays to 100 Edges). Plane 3: 150 Hot Shards, ScyllaDB Archive, 150 Inbox Shards, Redis Registry, E2EE Key Directory, and 3-Region Home Lease.](assets/realtime-messaging/12-evolved-architecture.svg)

**(1) Edge connectivity and presence (Plane 1):** `200M` devices terminate TLS/WebSockets on `1,400` stateless Edges (`200K` conns/edge, `6.7M` local heartbeats/s, bounded per-socket queues). Edges batch-renew `90 s` session leases, feed watcher-only Presence Shards (`0.35M` pushes/s), and offload media bytes straight to Object Storage via presigned URLs.

**(2) Durable write path (Plane 2 → Plane 3):** A push- or channel-tier send enters the conversation's home Message Service, which runs one single-shard `FOR UPDATE` transaction on its Hot Shard (checking membership, `client_msg_id`, and E2EE device lists if enabled), commits `c42:105` and `outbox(c42, 105)` across a 2-of-3 nearby-region quorum, confirms one tick to Alice, and lets the outbox relay publish `MessageStored` to Kafka keyed by `conv_id`.

**(3) Push tier (`≤ 1,000` members):** Fan-out workers consume `MessageStored` (separating DMs from larger push-tier groups), append gap-free idempotent pointers to each member's user-sharded Inbox (`150` shards, `30-day` daily partitions), pipeline `sessions:{user}` lookups in Redis Cluster, push batched deliveries to online Edges, trigger collapsed APNs/FCM pushes for asleep devices, and propagate monotonic `ReadState` watermarks (`delivered_through`, `read_through`).

**(4) Channel tier (`2M`-member communities):** Channel-tier events skip inboxes entirely, routing to the Community Process, which updates `channel_heads` and fans out through `~14` Relays to `~20K` active sessions viewing the open channel (with batched summaries for `~180K` passive sessions) while consistent-hashed Coalesced History Caches absorb concurrent channel-open bursts.

**(5) Isolated Live tier (`1M`-viewer streams):** Live chat bypasses SQL and Kafka on its hot path: Write Filters → in-memory Origin (`≤20` msgs / `100 ms` frame) → `10` Relays → `100` Edges (`8-frame` drop-oldest viewer queues), with an async replay/moderation log off the critical path.

**(6) Storage, retention, and multi-region fencing (Plane 3):** `150` Hot Shards (`180 TB` per copy for 30 days) trickle older history into ScyllaDB (`(conv_id, month)`, `2.2 PB/yr` per copy), while `150` Inbox Shards, Redis Registry, E2EE Key Directory, and 3-Region Home Leases serve derived routing, encryption, and regional failover.

### Summary of authoritative and derived stores

| Store | Role | Authoritative or derived | Consistency guarantee | Impact if unavailable |
| --- | --- | --- | --- | --- |
| Hot Message Store (`150` SQL shards) | `conversations`, `members`, 30d `messages`, `outbox` | Authoritative | Linearizable per `conv_id`; 2-of-3 nearby-region quorum | Sends to affected shards fail; devices still view cached chats |
| Archive Store (`ScyllaDB`) | History `> 30` days by `(conv_id, month)` | Authoritative (immutable) | Quorum writes/reads | Old scrollback fails; live messaging unaffected |
| Devices (`devices`) | `push_token`, `device_list_version`, `identity_key`, `revoked_at` | Authoritative | Strong per `user_id` | New device links, E2EE device-list checks, and revocations fail |
| ReadState | `delivered_through`, `read_through` per member | Authoritative (soft) | Monotonic max per `(conv_id, user_id)` | Ticks and unread badges update late; messages unaffected |
| Inbox Store (`150` SQL shards) | 30d per-user sync pointers (`user_id, inbox_seq`) and `user_convs` | Derived (rebuildable) | Dense per-user order; may lag log by fan-out delay | Reconnect sync lags; conversation log stays complete |
| Session Registry (`Redis Cluster`) | `sessions:{user}`, `edge:{id}` leases | Derived (ephemeral) | Lease-based eventual; Lua CAS on `conn_id` | Live pushes miss; reconnect sync and push alerts recover |
| Channel Heads & Coalesced Cache | Latest `seq`, `everyone_seq`, hot channel pages | Derived (rebuildable) | Eventual (`ms` lag behind channel log) | Unread markers lag briefly; rebuilds from channel logs |
| Presence Shards | Online leases, `30 s` grace, watcher edges | Derived (ephemeral) | Eventual (up to `2 min` worst-case crash lag) | Stale online dots; messaging unaffected |
| Live Origin & Relays | `100 ms` sampled frames, last `50` msgs in RAM | Ephemeral | Best-effort, lossy | Messages drop; stream playback continues uninterrupted |

---

## 11. Failure modes, evolution, cost model, and team boundaries

### Operational failure modes and runbook

| Observed symptom | First checks | Recovery and prevention |
| --- | --- | --- |
| **Bob receives messages only after opening the app** | Inspect `sessions:bob` for an old `edge` or stale `conn_id`; check Push Service errors and silent Edge write failures. | Enforce Lua CAS delete (`HDEL` only if `conn_id` matches) on disconnect so a slow old edge cannot wipe a reconnected session. Foreground sync masks this bug unless delivery-to-live-push ratio is monitored. |
| **A message appears twice on screen** | Compare `seq` on both copies. Different `seq` = server stored retry twice; identical `seq` = client failed local dedup. | Fix client retrying with fresh `client_msg_id`, verify `FOR UPDATE` + `UNIQUE (conv_id, sender_device, client_msg_id)` on Hot Shards, and key client UI deduplication strictly by `(conv_id, seq)`. |
| **Bob's phone and laptop show different message orders** | Inspect client sort comparator for `sent_at` or local receipt timestamp. | Sort every conversation strictly by `seq`, buffer gaps (`106` waits for `105`), and render `sent_at` only as display metadata. |
| **An Edge holding `200K` connections dies** | Watch reconnect rate, Edge CPU/accept queues, and Inbox read latency. | Clients apply randomized reconnect jitter (spreading `200K` reconnects over `30 s` yields `~6.7K syncs/s`); Edges rate-limit new handshakes; `30 s` presence grace hides flicker for fast reconnectors; zero messages are lost. |
| **Delivery lags by seconds for unrelated chats** | Check Kafka consumer lag by partition and top `conv_id` send rates on lagging partitions. | A hot group or runaway bot shares a Kafka partition with normal chats. Enforce per-user and per-conversation rate limits ([Distributed Rate Limiter](01-distributed-rate-limiter.md)) and move sustained high-rate rooms to the Channel tier. |
| **An announcement slows an entire 2M-member community** | Inspect Community Process CPU, Relay send-queue depth, and Hot Shard QPS for `#general`. | Verify relays own active fan-out (`≤15K` sessions/relay), passive users receive batched summaries, `@everyone` writes only `channel_heads`, and consistent-hashed history caches coalesce concurrent opens. |
| **A removed member still receives new messages** | Check whether fan-out filtered by `left_seq` at message `seq`, whether the member's Edge dropped its channel subscription, and (for E2EE) whether senders rotated keys. | Emit `member_removed` as a log entry so membership is evaluated strictly by position (`joined_seq <= s < left_seq`), push channel unsubscribe to relays, and rotate sender keys on next E2EE send. |
| **A user stays "online" hours after their phone dies** | Check Edge lease-renewal code path and heartbeat response counters. | Renew `90 s` leases *only* after the device answers a heartbeat (never blindly for every open map entry) and refresh presence when watchers subscribe. |

<details><summary>Self-check: Why is losing an entire Edge Server cheap in this design compared to losing a Hot Shard primary?</summary>An Edge holds only ephemeral WebSockets, bounded send queues, and session leases. Every durable message sits in the Hot Shards and every device holds its own SQLite inbox cursor, so reconnecting to a surviving Edge with jittered backoff and running one `sync(after=cursor)` recovers cleanly with zero data loss. Losing a Hot Shard primary requires promoting a synchronous replica (or failing over under the 3-region lease) before new sends to those conversations can obtain `seq`.</details>

#### Core telemetry

Monitor send-to-ack p99 and send-to-screen p99 latency, oldest unpublished outbox row age, Kafka consumer lag per partition (separate for DM and group topics), inbox append latency and `reset` sync rate, live-push versus reconnect-sync delivery ratio (a rising sync ratio catches silent Redis session bugs that foreground sync would otherwise hide), Edge open connection count and slow-client forced disconnect rate, presence lease expiry spikes, E2EE device-list rejection rate, and Community Relay queue depth. Never log plaintext message bodies, media keys, or push tokens in metrics or application logs.

### Growth stages and live migrations

Climb each stage only when measured load hits its operational trigger. Give every conversation `(conv_id, seq)` and `client_msg_id` on day one so core identifiers never need renumbering later.

![Four-stage schematic growth staircase for Pigeon: Stage 1 single SQL DB and WebSocket servers upgrades on deploy drops or >50K syncs/s to Stage 2 stateless edges, outbox/Kafka, Redis registry, and per-user inbox; upgrades on >1 DB shard or >1K rooms to Stage 3 150 sharded hot stores, ScyllaDB archive, channel relays, and watcher presence; upgrades on global RTT, E2EE, or live video to Stage 4 multi-region homing, per-conversation E2EE, and isolated live chat.](assets/realtime-messaging/13-growth-stages.svg)

Four zero-downtime live migrations carry Pigeon between stages:

1. **Introducing the per-user inbox (Stage 1 → 2):** Deploy fan-out workers populating the Inbox Store while legacy clients keep syncing per conversation. Shadow-compare what the inbox returns against per-conversation queries for a sample of users; once zero mismatches appear across 30 days (filling the full window), switch new clients to `sync(after=cursor)` and retire the legacy multi-conversation sync path.
2. **Sharding the Hot Message Store by `conv_id` (Stage 2 → 3):** Move conversations shard by shard via logical replication (Vitess VReplication or dual-write catch-up). At cutover for one shard range, pause sends for a fraction of a second while the target shard catches up to `last_seq`, flip routing, and resume; clients automatically retry paused sends under their original `client_msg_id` with zero duplicates.
3. **Rolling out end-to-end encryption (Stage 3 → 4):** Ship device-side search, local link previews, and encrypted device-to-device history transfer *before* turning on E2EE. Gate E2EE behind a per-conversation flag starting with new 1:1 conversations on upgraded clients so legacy conversations and servers remain unaffected during rollout.
4. **Migrating a conversation's `home_region` (Stage 4):** Replicate the conversation's rows to the destination region, briefly pause new sends on the old home, wait for the new region's replica to reach `last_seq`, flip the 3-region lease to the new home at `epoch + 1`, and resume. The Live tier is completely independent and can launch at any stage because it shares only the Edges.

### Cost model

| Component | Primary cost driver | At Pigeon's scale | Main optimization lever |
| --- | --- | --- | --- |
| Edge fleet | Peak connections × RAM/conn + heartbeats | `~1,400` servers (`200M` conns, `6.7M` hb/s) | Trim per-connection memory (`32 KB` → `16 KB` halves fleet) |
| Hot Message Store | Peak sends/s + 30d NVMe (`3×` copies) | `~150` shards, `180 TB/copy` (`540 TB` total) | Keep hot window tight (`30d` vs `90d`) |
| Archive Store | Annual logical messages × `3×` copies | `2.2 PB/yr` per copy (`6.6 PB/yr` total) | Delete-on-delivery (WhatsApp model cuts storage by `>100×`) or cold compression |
| Inbox Store | Entries/msg × `30d` (`3×` copies) | `1.4M/s` peak, `~77 TB/copy` across `~150` shards | Cap Push tier at `1,000` members; shorten inbox window (trades storage vs `reset` frequency) |
| Redis Session Registry | Peak delivery lookups + batched renewals | `2.1M` reads/s + `13.4K` renewal batches/s | Pipeline renewals by 500 sessions; store compact binary fields |
| Presence Shards | Status transitions × visible watchers | `0.35M` pushes/s vs `35M/s` naive | Watcher-only subscriptions (`100×` savings) + `30 s` grace window |
| Live Tier egress | Viewers × frame rate × frame size | `240 Gbit/s` egress per `1M`-viewer stream | Cap frame rate (`10/s`) and messages/frame (`≤20`) |

Marginal sensitivity numbers:

- Switching from full server history to WhatsApp's delete-after-delivery drops annual durable message storage from `6.6 PB/yr` (3 copies) to a rolling offline backlog under a fraction of `18 TB` (one day's 3-copy volume).
- Raising the Push tier ceiling from `1,000` to `10,000` members increases worst-case fan-out amplification by `10×` per message on a single busy group.
- Disabling watcher-only presence multiplies presence push traffic `100×` (`0.35M/s` → `35M/s`), turning presence into the largest compute consumer in the company.

### Team boundaries

| Team | Owns | Explicit contract |
| --- | --- | --- |
| Edge & Connectivity | Stateless Edges, TLS/WebSockets, heartbeats, bounded queues, draining | `connect`, `send`, `sync`, `delivered`, `read`, receives `deliver`; holds zero durable message state |
| Messaging Core | Message Service, Hot Shards, `seq` assignment, retry dedup, Outbox, Archive | `send(conv, client_msg_id, body) -> seq`, `history(conv, before, limit)` |
| Membership | `members`, `user_convs`, roles, tier promotion | `join`, `leave` (each appends a log entry), `members(conv, at_seq)` |
| Fan-out & Inbox | Kafka consumers, Inbox Shards, Session Registry lookups, ReadState, Push calls | Consumes `MessageStored`; serves `inbox(user, after)` and `read(conv, through)` |
| Presence | Presence Shards, lease expiry, `30 s` grace, watcher lists, typing relay | `subscribe(user)`, `unsubscribe(user)`, `typing(conv)` |
| Communities | Community Processes, Channel Relays, `channel_heads`, Coalesced History Cache | Consumes channel-tier `MessageStored`; serves `heads(user)` and coalesced history |
| Live Chat | Write Filters, Live Origins, Live Relays, async VOD replay log | Completely isolated service sharing only Edge sockets |
| E2EE & Keys | Key Directory (X3DH prekeys), device lists, client encryption SDK | `prekeys(device)`, `devices(user)`, security-code verification |

Two organizational boundaries protect availability and correctness: Messaging Core and Membership exclusively own authoritative durable state so Edge teams deploy hundreds of times a week with zero database coordination, and Live Chat runs in an isolated team and failure domain so lossy sampling never leaks into durable DMs.

---

## 12. Canonical prompts, quick reference, and check yourself

### Canonical interview variants

| Prompt | How Pigeon adapts |
| --- | --- |
| **WhatsApp** | Push tier + E2EE extension (Section 9): per-device client fan-out for 1:1, sender keys for groups, encrypted history transfer to new devices, server deletes messages once acked (30-day undelivered cap). |
| **Facebook Messenger (server-history mode)** | Full Push tier with server-retained 30d hot window + ScyllaDB archive, Iris-style per-user inbox with snapshot-then-delta reset, server-side search and spam filtering (note: Messenger enabled default E2EE for 1:1 chats starting in 2023). |
| **Slack** | Workspaces + Channel tier (Section 7): full history, consistent-hashed channel servers, watcher-only visible presence, server-side search index consuming committed Kafka events. |
| **Discord** | Communities of millions (Section 7): active (~10%) vs passive (~90%) sessions, Community Process + `15K`-session Relays, `channel_heads`, request-coalesced ScyllaDB history reads, separate UDP/SFU voice service. |
| **Twitch / YouTube Live** | Live tier alone (Section 7): write filters, in-memory Origin sampling `≤20` msgs / `100 ms` frame, `10` Relays → `100` Edges, `8-frame` drop-oldest queues, last `50` msgs on join, async VOD replay log. |
| **Presence & typing indicator service** | Section 8 alone: `90 s` heartbeat-backed session leases, `30 s` offline grace window, user-sharded watcher lists (`100×` fan-out cut), throttled `3 s` / `5 s` ephemeral typing. |

### 90-second recap and key numbers

Spoken summary: separate stateless WebSocket Edge Servers from the Message Service so every durable conversation owns one ordered log in a `conv_id`-sharded hot store. A single-shard `FOR UPDATE` transaction checks membership and `client_msg_id` idempotency, assigns dense `seq`, commits the message and an outbox row together (with 2-of-3 nearby-region quorum durability for `RPO = 0`), and confirms one tick before any push occurs. An outbox relay publishes to Kafka keyed by `conv_id` (isolating DMs from large push-tier groups). For DMs and groups up to `1,000` members (Push tier), fan-out workers lock `user_inbox_heads`, append gap-free idempotent pointers to each member's user-sharded 30-day inbox, pipeline `sessions:{user}` lookups in a Redis session registry guarded by `conn_id` CAS cleanup, push batched deliveries to online Edges, or invoke the Notification System for offline devices. Reconnecting devices register their session first, buffer live pushes, run one inbox range read from their saved cursor (or reset via snapshot past 30 days), and commit messages plus cursor in one local SQLite transaction, sorting every chat strictly by `seq`. Receipts travel as debounced per-conversation `delivered_through` and `read_through` watermarks. Communities of `2M` members (Channel tier) drop inbox writes and push through relays only to `~20K` active sessions viewing the open channel while tracking `channel_heads` and coalescing history reads; `1M`-viewer live streams (Live tier) run isolated with `100 ms` sampled frames and `8-frame` drop-oldest queues. Presence derives from `90 s` heartbeat-renewed leases plus a `30 s` grace window pushed strictly to visible watchers.

| Parameter | Value in this design |
| --- | --- |
| Messages | `20B/day` (`230K/s` avg, `700K/s` peak at `3×`) |
| Live deliveries | `700K/s` avg, `2.1M/s` peak (`~3` other target devices/msg) |
| Connections & Edges | `200M` peak conns, `~32 KB/conn`, `200K/edge` @ `70%` → `~1,400` edges |
| Heartbeats & Reconnects | `6.7M` heartbeats/s (local on edge); `390K` reconnects/s |
| Hot store & Archive | `6 TB/day` (1 copy); `180 TB` 30d hot across `~150` shards; `2.2 PB/yr` ScyllaDB archive |
| Inbox store | `1.4M` appends/s peak, `~77 TB` 30d window (1 copy) across `~150` user shards |
| Push tier & single-conv cap | `≤ 1,000` members; `~500 sends/s` per conversation (`~2 ms` row lock) |
| Channel tier (`rustlang`) | `2M` members, `~20K` active / `~180K` passive, `~14` relays (`≤15K` sessions each) |
| Live tier (`live:nova`) | `1M` viewers, `≤20` msgs / `100 ms` frame, `10` relays → `100` edges (`240 Gbit/s`), `8-frame` queue |
| Presence | `90 s` lease (`30 s` renew), `30 s` grace, watcher-only (`0.35M/s` vs `35M/s`) |

Pacing a 45-minute interview:

1. **0–5 min:** Clarify history retention vs delete-on-delivery, largest room size, drop tolerance in live chat, multi-device count, and E2EE.
2. **5–10 min:** Size connections, peak sends (`700K/s`), reconnects (`390K/s`), storage (`180 TB` / `2.2 PB`), and large-room fan-out (`40M/s` vs `5B/s`).
3. **10–22 min:** Draw the 5-component baseline, evolve to the `FOR UPDATE` single-shard transaction + outbox + Kafka + per-user inbox + Redis registry, and walk `c42:105` plus Bob's laptop reconnect (`8810 -> 8814`) end to end.
4. **22–34 min:** Scale to the Channel tier (`rustlang` relays + `channel_heads` + coalesced cache) and Live tier (`live:nova` frames + drop-oldest queues), then cover watcher-only presence and watermark receipts.
5. **34–45 min:** Deep dive on the interviewer's focus (E2EE sender keys vs multi-region homing/fencing), closing with failure modes, growth stages, cost levers, and team boundaries.

### Check yourself

1. Trace message `105` from Alice's phone to Bob's online phone and Bob's sleeping laptop. Where are its order and durability decided?
<details><summary>Answer</summary>Both order and durability are settled inside the single-shard `FOR UPDATE` transaction on `c42`'s Hot Shard, which locks `conversations`, verifies membership and `client_msg_id = a1f3`, advances `last_seq` to `105`, and commits `messages(c42, 105)` plus `outbox(c42, 105)` across a 2-of-3 nearby-region quorum before confirming one tick to Alice. The outbox relay publishes `MessageStored` to Kafka; a fan-out worker appends `8813 -> c42:105` to Bob's inbox, looks up `sessions:bob`, pushes live to Bob's phone on `edge-1`, and requests a collapsed push alert for his sleeping laptop, which fetches `8813` on wake.</details>

2. Bob's phone switches from Wi-Fi to cellular mid-delivery of `105`. Why is `105` neither lost nor shown twice?
<details><summary>Answer</summary>Even if the TCP write on the dead socket vanished, `105` is durable in `c42`'s log and Bob's inbox (`8813`). When the phone reconnects, its Edge registers the new session first, buffers live pushes, and replays `sync(after=cursor)`. If the phone had already applied `8813`, its cursor is past `8813` and nothing repeats; if not, sync returns `8813`. Any duplicate push is dropped locally because the client deduplicates by `(conv_id, seq)`.</details>

3. Why must Bob's laptop register its session in Redis *before* reading `inbox:bob > 8810`, and why must Edge 2 buffer live deliveries during the read?
<details><summary>Answer</summary>If Edge 2 queried the inbox before registering the session, entry `8814` could append right after the query while fan-out still saw Bob's laptop offline, leaving `8814` missed until a later sync. Registering first guarantees `8814` reaches Edge 2, and buffering live deliveries until `8811..8813` finish streaming ensures the laptop receives `8811..8814` strictly in order without advancing its cursor past a gap.</details>

4. Why keep a per-user inbox when the conversation logs already store every message?
<details><summary>Answer</summary>Without a per-user inbox, a reconnecting device in `300` conversations must query all `300` conversations (`300 × 390K reconnects/s = 117M reads/s`, over 99% empty). The inbox reduces reconnect catch-up across all conversations to a single range read plus one batch fetch, and also carries cross-device `read_state` and `receipt` updates.</details>

5. Alice's phone times out waiting for confirmation and retries `a1f3` concurrently with her first attempt. Why doesn't `c42` get duplicate rows or a skipped sequence number?
<details><summary>Answer</summary>The transaction acquires `SELECT ... FOR UPDATE` on `c42`'s `conversations` row before checking `messages` or incrementing `last_seq`. The second attempt waits until the first commits `105`, then sees the existing `(c42, alice-phone, a1f3)` row, rolls back without modifying `last_seq`, and returns `105` (backed by `UNIQUE (conv_id, sender_device, client_msg_id)`).</details>

6. Bob's tablet wakes after six weeks in a drawer. What happens when it sends `sync`?
<details><summary>Answer</summary>Its saved cursor is below `oldest_retained_seq` (`6200`) because daily inbox partitions older than `30 days` were dropped. The server returns `reset`. The tablet fetches a snapshot (Bob's conversation list with each chat's `last_seq` and unread count, plus the newest page of visible chats), advances its cursor to Bob's current `inbox_head`, and loads older history lazily from the hot store or ScyllaDB archive on scroll.</details>

7. Why does a 2-million-member community channel (`#general`) skip inbox writes, and how does passive Carol know `#general` has unread messages?
<details><summary>Answer</summary>At `20 msgs/s`, per-member inbox writes require `40M writes/s` for one channel versus `1.4M/s` for the entire fleet. Instead, `#general:9001` commits only to the channel log, the Community Process updates `channel_heads (#general -> 9001)` and pushes through `~14` relays only to `~20K` active sessions (`~180K` passive sessions get batched unread summaries). When Carol opens `rustlang`, her app compares `channel_heads` (`9001`) against her read position (`8990`), marks `#general` unread, and reads the newest page through a consistent-hashed Coalesced History Cache.</details>

8. `live:nova` hits `5,000 msgs/s` with `1M` viewers. Trace the hot path and explain why dropping messages is correct here yet a bug in `c42`.
<details><summary>Answer</summary>Write filters throttle spam first; an in-memory Origin skips SQL, preserves moderator/highlighted messages, samples ordinary chat to `≤20` messages per `100 ms` frame, and pushes frames through `10` relays to `100` edges (`10K` viewers and `2.4 Gbit/s` per edge). Each viewer has an `8-frame` queue that drops its oldest frame when full. Nobody can read `5,000` lines/s, so sampling and drop-oldest protect stream health without hurting viewers; in `c42`, every message is addressed to Bob and expected to arrive reliably.</details>

9. Why is online status backed by a `90 s` lease plus a `30 s` grace window instead of an `is_online` boolean, and why push only to watchers?
<details><summary>Answer</summary>A crashed Edge never runs disconnect handlers, leaving boolean flags stuck "online" forever; unrenewed leases expire automatically within `90 s`, and the `30 s` grace hides brief Wi-Fi-to-cellular handovers (bounding crash lag to `2 min`). Pushing every transition to all `300` contacts creates `35M pushes/s`; pushing only to the `~3` edges displaying Alice on screen cuts traffic `100×` to `~0.35M/s`.</details>

10. Why do E2EE groups use sender keys instead of pairwise encryption, and what limits E2EE group size?
<details><summary>Answer</summary>Pairwise encryption in a 24-device group (`g7`) requires `23` encryptions and `23` ciphertexts per message (`2,000` in a 1,000-member group). With sender keys, each sender distributes one symmetric sender key pairwise once, then uploads `1` ciphertext per message for server fan-out. When a member leaves (`g7:120`), every remaining active sender must generate and distribute a new sender key pairwise (`~2,000` messages per sender at 1,000 members), capping practical E2EE group size.</details>

11. Bob reads `c42:105` on his phone. How does his laptop clear its unread badge and how does Alice receive a read receipt without per-message receipt traffic?
<details><summary>Answer</summary>Bob's phone sends debounced `read(c42, through=105)`. Pigeon monotonically raises `read_through` to `105` in `read_state(c42, bob)`, appends `read_state(c42, 105)` to Bob's own inbox (which his laptop applies live or on sync to clear its badge), and if Bob allows read receipts, appends one `receipt(c42, bob, 105)` to Alice's inbox covering every message up to `105`.</details>

12. Traffic grows `10×` across the board. Which components hit a cliff first?
<details><summary>Answer</summary>Stateless Edges, Hot Shards, Inbox Shards, and ScyllaDB Archive scale horizontally as planned. The first cliffs are single-entity hotspots: busy push-tier groups hitting the `~500 sends/s` per-conversation lock limit and saturating shared Kafka partitions, huge communities saturating a single Community Process before sharding channels across processes, and single-stream egress on live video hitting regional NIC and peering limits.</details>

13. Alice sends a 15 MB photo into a 1,000-member E2EE group, and later EU suffers a full regional outage while `c42` is homed in EU. Why does the photo upload only once, and why does `RPO = 0` require 3 regions rather than 2?
<details><summary>Answer</summary>Alice's phone encrypts the 15 MB photo once with a fresh 256-bit symmetric media key, uploads one ciphertext blob via a presigned URL, and sends only `(media_id, media_key, sha256)` inside the small sender-key encrypted chat message. For regional durability, synchronous 2-of-2 replication between `EU` and `EU-B` would halt every write if `EU-B` failed, whereas a 2-of-3 quorum (`EU`, nearby `EU-B`, and a witness region) commits in `+10–20 ms`, survives any single region outage without halting writes, and lets `EU-B` resume `c42` cleanly after the 3-region consensus lease fences `EU`.</details>

### Mistakes that cost points

- Delivering messages straight over sockets with no durable log or offline catch-up path.
- Ordering messages by client `sent_at` timestamps or server arrival time instead of dense per-conversation `seq`.
- Retrying sends without a persistent `client_msg_id` checked inside the sequence-assignment transaction.
- Confirming a send or pushing to recipients before the message and outbox row commit durably.
- Querying every conversation on reconnect instead of maintaining a per-user inbox cursor, or registering the session *after* reading the inbox.
- Updating `sessions:{user}` on disconnect without a `conn_id` CAS check, letting a slow old edge wipe a fresh reconnect.
- Writing per-member inbox entries for a 2-million-member community channel or `@everyone` ping.
- Pushing every presence change to every contact instead of visible watchers, or renewing leases blindly on a timer without verifying heartbeat replies.
- Running a 1-million-viewer live-stream chat through transactional SQL and guaranteed delivery, or sharing its failure domain with DMs.
- Encrypting group messages pairwise per device instead of using sender keys, or forgetting key rotation when a member leaves.

### Related notes and references

- [Back-of-the-Envelope Estimation](../00-estimation/01-back-of-the-envelope-estimation.md) and [Number Sense for Scale](../00-estimation/02-number-sense-for-scale.md)
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): connection memory breakdown, subscribe-then-replay, heartbeats, and graceful edge draining
- [Unique ID Generation](../05-scaling-data/06-unique-id-generation.md): why Snowflake IDs skip values and cannot detect missing messages
- [Messaging and Streams](../08-async/01-messaging-and-streams.md), [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md), and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): transactional outbox, partition ordering, and idempotent consumers
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): 3-region home leases and regional failover
- [Read-Heavy Feeds](02-read-heavy-feeds.md), [Collaborative Editing](09-collaborative-editing.md), [Notification System](10-notification-system.md), [Distributed Rate Limiter](01-distributed-rate-limiter.md), [Object Storage](08-object-storage.md), and [Pre-Signed URLs](../02-identity-and-access/08-presigned-urls.md)
- Meta Engineering, [Building Mobile-First Infrastructure for Messenger](https://engineering.fb.com/2014/10/09/production-engineering/building-mobile-first-infrastructure-for-messenger/) (2014): Iris per-user ordered queue and snapshot-plus-delta sync
- Meta Engineering, [How WhatsApp enables multi-device capability](https://engineering.fb.com/2021/07/14/security/whatsapp-multi-device/) (2021): client fan-out, per-device identity keys, encrypted history transfer, and sender keys
- WhatsApp, [1 million is so 2011](https://blog.whatsapp.com/1-million-is-so-2011) (2012) and [Privacy Policy](https://www.whatsapp.com/legal/privacy-policy): high connection density and delete-after-delivery retention (up to 30 days undelivered)
- Discord, [Maxjourney: Pushing Discord's Limits with a Million+ Online Users in a Single Server](https://discord.com/blog/maxjourney-pushing-discords-limits-with-a-million-plus-online-users-in-a-single-server) (2023): guild processes, active vs. passive sessions, and 15,000-session relays
- Discord, [How Discord Stores Trillions of Messages](https://discord.com/blog/how-discord-stores-trillions-of-messages) (2023): channel + time-bucket partitions, Cassandra to ScyllaDB migration, and request coalescing
- Slack Engineering, [Real-time Messaging](https://slack.engineering/real-time-messaging/) (2023) and [Scaling Datastores at Slack with Vitess](https://slack.engineering/scaling-datastores-at-slack-with-vitess/) (2020): consistent-hashed channel servers, visible-user presence, and channel-sharded Vitess
