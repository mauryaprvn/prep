# Realtime Messaging & Presence HLD (WhatsApp / Discord / Twitch Chat / Messenger)

## Interview Positioning

The interviewer is not testing whether you can draw a WebSocket. They are testing whether you can **hold an ordering and delivery contract steady while the connection underneath you is unreliable, and then bound the fan-out when one message must reach a million live sockets**.

A staff-level answer threads three claims through the whole hour:

> 1. **Order is a property of the log, not of the socket.** Every message gets a per-channel sequence number when it is appended. Clients sort by seq, not by arrival time. The socket is allowed to die; the cursor is what makes delivery correct.
> 2. **"Online" is the live connection; everything durable is an inbox.** A realtime system is two systems glued together — a *live* delivery path (push to a socket that exists right now) and a *durable* catch-up path (a log/inbox you replay on reconnect). Confusing them is the senior-vs-staff line.
> 3. **Fan-out is always indirection, and its cost is the whole design.** One message → N recipients is the explosion. Whether N is 2 (WhatsApp 1:1), 200k (a Discord guild), or 1M (a Twitch room) decides everything: direct push, lazy subscription, or a hierarchical lossy tree.

Every product below — WhatsApp, Discord, Twitch chat, Messenger — is the **same five primitives** with different knobs. Find the invariant, reuse the bucket. (This bucket is B2 in [the prompt index](../prompt-index.md); it depends on F4 networking, F9 messaging, F10 reliability — see [foundations](../foundations/index.md).)

---

## 0. The Trap: Treating the Socket as the System

Spend the first two minutes naming this, because it is the single thing that separates a senior answer from a staff answer.

The naive design says: "client opens a WebSocket; on a new message, the server writes it to the socket." That works beautifully in a demo and falls over on contact with reality:

- **The socket dies constantly.** Most of your users are on mobile — subway tunnels, elevators, 3G hand-offs, app backgrounding. A connection that "stays open" is a fiction. If delivery depends on the socket being up, you lose messages every time a phone sleeps.
- **Order is not arrival order.** Two senders, retries, two of your own devices — wall-clock skews and packets reorder. "Show messages in the order they arrived at the server socket" produces different histories on different devices.
- **One message can mean a million sends.** "Write it to the socket" hides the fan-out. A celebrity Discord announcement or a hype-moment Twitch message is the *same line of code* doing 1M socket writes from one box.
- **Delivered ≠ acknowledged.** TCP delivering bytes to the OS is not the user seeing the message. The ✓✓ in WhatsApp is an *application-level* ack, a separate message class.

The four realities that break the naive model:

| Reality | What breaks | The fix |
| --- | --- | --- |
| **Flaky connections** | messages lost when the socket drops | Durable per-channel log + resume from `last_seq` |
| **Reorder / retries** | inconsistent history across devices | Order assigned by the log; clients sort by seq; dedup by `client_msg_id` |
| **Huge fan-out** | one send saturates a box | Fan-out via the bus + edges; lazy/hierarchical for big rooms |
| **Offline recipients** | "delivered" is a lie | Store-and-forward inbox; deliver + ack on reconnect |

If you architect around "the socket," the interviewer will background your app, drop your 3G, and watch the design lose messages. Architect around **the log + the cursor**; the socket is just the current, disposable transport.

---

## 1. Requirements

### Functional

- A user **sends a message** into a 1:1 chat, a group, or a room. Sender sees it as "sent" immediately, "delivered"/"read" later.
- A message is **delivered in order** within a conversation to all participants, online or offline.
- **Offline users catch up**: on reconnect they receive everything they missed, in order, exactly once.
- **Presence**: participants can see who is online / last-seen / typing.
- **Receipts**: sent, delivered, read (per the product's privacy rules).
- **Group / room membership**: join, leave, and (for big rooms) thousands–millions of concurrent participants.
- **History**: a participant can scroll back (bounded by product + privacy).
- (WhatsApp) **End-to-end encryption** across **multiple devices** per user.
- (Discord) **Voice** channels alongside text.
- (Twitch) **Massive read fan-out** with writer rate controls.

### Non-Functional

- **Delivery latency (live):** P50 < 100 ms, P99 < 500 ms from send to an *online* recipient's screen.
- **Ordering:** total order **within a conversation/channel**. No global order across conversations (nobody needs it; don't build it).
- **Durability:** for lossless products (WhatsApp/Messenger/DMs) a sent, acked message is **never lost**. For lossy products (Twitch chat) messages are **best-effort** and may be dropped under load — by design.
- **Availability:** sending and receiving must survive edge-box loss, with automatic reconnect and gap recovery. A dropped socket is a non-event.
- **Connection scale:** millions of concurrent long-lived connections; ~**100k+ sockets per edge box** (the per-connection memory/CPU math is in [websockets-sse-internals](../foundations/websockets-sse-internals-production.md)).
- **Fan-out:** bounded so no single message or room can saturate a box.

### Explicit Non-Goals (S4 — What Not To Build)

- **A globally ordered message bus across all conversations.** Order is per-channel. Cross-channel global order is impossible to need and expensive to fake.
- **Ranked / algorithmic feeds.** That's read-heavy feeds (B1). Chat is chronological by seq.
- **Media storage / transcoding.** Messages carry media *references*; bytes live in object storage + CDN (B4). (Image/voice-note upload = presigned URL, see [presigned-urls](../foundations/presigned-urls-and-pre-authenticated-requests.md).)
- **The cryptography primitives themselves.** We use the Signal protocol (X3DH + Double Ratchet) at *systems* altitude — key distribution, multi-device, blind relay — not the curve math.
- **Voice media processing** beyond routing (no server-side mixing/transcode in the baseline; an SFU forwards).
- **Search over message content.** Inverted index (B5); and for E2EE it's client-side only (server sees ciphertext).
- **Notifications to *offline* devices via push providers.** "Buzz the phone when the app is closed" is APNs/FCM — the notification bucket (B14). We hand off to it; we don't rebuild it.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. These materially change the design:

| Question | Why it changes the design |
| --- | --- |
| **Lossless or lossy delivery?** | WhatsApp/DMs: every message must arrive ⇒ durable log + ack + resume. Twitch chat: best-effort ⇒ sample/drop, no per-recipient ack. This is the **first** question; it changes the whole contract. |
| **What's the fan-out size distribution?** | 1:1 and small groups ⇒ direct push. 100k-member rooms ⇒ lazy subscription. 1M viewers ⇒ hierarchical tree. The design is a consequence of N. |
| **End-to-end encrypted?** | E2EE makes the server a **blind relay**: no server-side fan-out optimization on content, no server-side spam/search, and multi-device becomes a key-management problem (sender keys). |
| **Multiple devices per user?** | Single device is a routing problem. Multi-device is a *key* and *sync* problem: each device its own session; "read on phone" must reflect on laptop. |
| **How much history, and who can read it?** | Bounded recent window (cheap, in the log) vs full archive (cold store). E2EE forces history onto the *client* or an encrypted blob. |
| **Receipts required (delivered/read)? Typing?** | Receipts and typing are extra message classes that can **multiply traffic** (typing indicators in a big group are a fan-out storm). |
| **Voice / video in scope?** | If yes, it's a *separate* low-latency UDP/WebRTC plane (SFU), not on the chat socket. |
| **Single region or global?** | Global pushes the log and registry to geo-replication; conversations get a home region; presence/edges become region-local. |

---

## 3. Sizing — Why Connections and Fan-out Dominate

The anchor is **connections, not messages** (WhatsApp-scale):

```text
~1 B live sockets × ~50 KB each (buffers + TLS state + heartbeat timer)
  ≈ 50 TB of RAM held across the fleet — before a single message moves
  ÷ ~100 K sockets/box ⇒ ~10 K edge boxes just to hold connections

Heartbeats alone: 1 B sockets ÷ 30 s interval ≈ 33 M packets/s each direction
  — an order of magnitude more than message traffic
```

**Messages** (1 day ≈ 100K s):

```text
100 B sends/day ÷ 100 K ≈ 1.2 M sends/s avg, multi-M peak
Fan-out multiplies sends by recipients × devices:
  1:1                × ~2 devices    → ~2.5 M deliveries/s
  group of 256       × ~512 devices → one send = 512 deliveries
  100 K guild announce               → lazy: deliver only to those watching
  1 M viewer room                    → hierarchical + lossy, never per-recipient
```

**Presence** out-volumes messages: people flip online/typing far more often than they talk, and each transition fans out to the contact list ⇒ throttle, batch, make lossy.

Two headline insights, repeated:

1. **The dominant cost is holding connections, not moving messages.** Most sockets are idle most of the time, but each still costs memory, a file descriptor, and a heartbeat. Capacity planning starts from "how many sockets per box," not "how many messages per second."
2. **Fan-out is bimodal-to-extreme.** 1:1 is trivial; a 1M-viewer room is catastrophic if done naively. A single global "write to each recipient" strategy optimizes for the wrong mode. The fan-out *path* (direct → lazy → hierarchical) is chosen per room size.

If the design has "server writes the message to every recipient's socket" with no bus/edge indirection and no big-room carve-out, push back immediately — that is the senior-vs-staff line.

---

## 4. Core Entities

```text
User       { user_id, devices[], presence_ttl, privacy { last_seen, read_receipts } }
Device     { device_id, user_id, identity_pubkey, push_token? }     // multi-device
Channel    { channel_id, type: dm|group|room, members | member_count, created_at }
Message    { channel_id, seq (assigned by log), client_msg_id (idempotency),
             sender_id, sender_device, ciphertext|body_ref, ts, kind: msg|receipt|system }
Cursor     { user_id|device_id, channel_id → last_acked_seq }        // per-device read pos
Inbox      { device_id → queue of (channel_id, seq) pending while offline }   // derived
Presence   { user_id → online TTL key; typing → short TTL key }      // derived, ephemeral
Session    { device_id → which edge box holds the live socket }      // registry, ephemeral
```

What is durable and authoritative vs derived/ephemeral — say this out loud, it's a staff signal:

- **Source of truth (page someone at 3am if lost):** the **per-channel message log** (ordered, durable) and **membership**. For E2EE, also the **device identity/prekey directory**.
- **Derived / rebuildable:** per-device **inbox** (a projection of the log + cursors), the **session registry** (rebuilt as clients reconnect), and **presence** (rebuilt within one heartbeat interval).

If an inbox shard is lost, you **rebuild** it from `log ∧ cursor`. If the message log is lost, that's a data-loss incident.

---

## 5. Access Patterns

| Pattern | Frequency | Path | Notes |
| --- | --- | --- | --- |
| Send message | ~1.2 M/s | edge → append to channel log (assign seq) → fan-out | Idempotent on `client_msg_id` |
| Deliver to online recipient | ~ fan-out × sends | bus → recipient's edge → socket | The hot live path; < 100 ms |
| Catch up on reconnect | every reconnect (constant on mobile) | resume(last_seq) → replay gap from log/inbox | O(gap); snapshot if too big |
| Ack delivered/read | ≥ 1× per message | edge → update cursor → fan-out receipt to sender | Receipts are messages too |
| Presence heartbeat | every ~30 s/device | edge → refresh TTL key | Volume > messages |
| Presence subscribe | per visible roster | bus subscription | The fan-out trap (§11) |
| Join / leave room | spiky (stream start) | membership write + subscription change | Thundering herd at big-room start |
| Typing indicator | bursty | short-TTL key + bounded fan-out | Coalesce; never per-keystroke broadcast |

The two patterns that dominate capacity are **holding/serving live connections** (memory-bound) and **fan-out on send** (the 1→N explosion). Receipts, presence, and typing are *secondary message classes that can quietly out-volume primary messages* — a classic miss.

---

## 6. Source of Truth vs Derived Views

This is the spine of the design — the same discipline as read-heavy feeds, applied to delivery.

```text
SOURCE OF TRUTH (durable, authoritative)
  Channel Log     — per-channel ordered, durable message log; seq is assigned here
  Membership      — who is in each channel (+ roles for big rooms)
  Device Directory— (E2EE) identity keys + prekeys per device

DERIVED / EPHEMERAL (rebuildable, allowed to be stale or dropped)
  Per-device Inbox    — projection of the log a device hasn't acked yet
  Session Registry    — device → edge box mapping (rebuilt on reconnect)
  Presence / Typing    — TTL keys (rebuilt within one heartbeat)
  Read Cursors        — last-acked seq per device (durable-ish; small)
```

The rule, stated as a principle you can defend: **the live path is a cache of the durable path.** A socket delivery is an *optimization* of "the recipient will read this from the log/inbox anyway." This buys three things:

1. **A dropped socket is a non-event.** Whatever wasn't delivered live is still in the log; resume replays it. You never need the socket to be reliable.
2. **Recovery is "rebuild," not "restore."** Lost inbox/registry/presence are reconstructed from the log and reconnects.
3. **Exactly-once *visible*** falls out of at-least-once delivery + idempotent append (`client_msg_id`) + client dedup (by `seq`). You never need exactly-once *delivery* (impossible); you need exactly-once *effect*.

---

## 7. The Five Primitives — Baseline Architecture (Beat 8)

Draw this once. Every product is a relabeling of these five boxes — the framework is from [connections-protocols-and-realtime](../foundations/connections-protocols-and-realtime.md) ("the same five primitives, every time").

![The five primitives every realtime system shares](assets/realtime-messaging-hld/01-five-primitives.svg)

| # | Primitive | Job | Where the hard part is |
| --- | --- | --- | --- |
| 1 | **Edge** | Terminate the socket, run heartbeats, apply backpressure | Holding 100k+ live conns/box; draining on deploy without dropping users |
| 2 | **Registry** | Map `user/device → edge box` (affinity) | This is *how* "send to that user" works; must update on every reconnect |
| 3 | **Bus / Log** | Per-channel ordered, durable log + pub/sub | Assigns the seq (order) and provides durability + resume |
| 4 | **Fan-out** | Deliver one message to N live sockets | The 1→N explosion; always via indirection, never origin→N directly |
| 5 | **Resume / Sequence** | Catch a reconnecting client up from `last_seq` | The promise to tell you what you missed; bounded by the log window |

Presence is **primitive 3 reused**: a TTL key whose expiry publishes on the same bus.

The control flow: client connects to an **edge** (via a load balancer that supports sticky upgrade); edge registers the session in the **registry**; sends append to the **channel log** (which assigns seq) and are **fanned out** via the bus to the edges holding subscribed sockets; on reconnect the client **resumes** from its cursor. That's the whole skeleton — WhatsApp, Discord, and Twitch differ only in how primitives 3–5 are tuned.

---

## 8. Key & Index Design

The keys are where ordering and fan-out become concrete.

### 8.1 Message id — per-channel sequence, not a global clock

Within a channel, `seq` is a **monotonic integer assigned at append** to the channel log. Two properties we depend on:

- **Total order per channel for free.** Clients sort by `seq`; gaps are detectable (got 43 after 41 ⇒ fetch 42). No wall-clock, no global ordering service.
- **Resume is a range read.** "Give me everything after `seq=41`" is one query.

A separate **`client_msg_id`** (UUID minted by the sender) rides along for **idempotency**: a retried send (common on 3G) carries the same `client_msg_id`; the log dedups so it appears once. (Contrast Snowflake ids in read-heavy feeds, which encode *global* time-sortability; here we only need *per-channel* order, which is cheaper.)

### 8.2 Channel log key

| Choice | Key | Why |
| --- | --- | --- |
| **Message log** | partition by `channel_id`, clustered by `seq` | A conversation is a single-partition ordered range. Keeps order + resume cheap. |
| Hot room | sub-partition `(channel_id, time_bucket)` | A 1M-viewer room's log is appended and tailed by everyone; spread it. |

Partitioning by `channel_id` keeps each conversation's order authoritative in one place (the seq assigner) and makes catch-up a range scan.

### 8.3 Session registry — the routing index

`session:{device_id}` → `{edge_box, conn_id, last_seen}`, short TTL, refreshed by heartbeat. This is the index that answers "**which box holds this user's live socket?**" Reverse index `edge:{box}` → set of device_ids it holds, used for draining. Both are **ephemeral** — rebuilt as clients reconnect; never the source of truth.

### 8.4 Cursors and inbox

`cursor:{device_id}:{channel_id}` → `last_acked_seq` (small, durable). The per-device **inbox** is *derived*: `inbox(device) = { (channel, seq) : seq > cursor[device][channel] }`. You don't have to store the inbox densely — for offline users you can materialize a pending queue; for online users it's implicit in the log + cursor.

### 8.5 Membership — both directions, like the social graph

| Index | Answers | Used by |
| --- | --- | --- |
| `members:{channel_id}` → set | "who is in this channel?" | fan-out target expansion |
| `channels:{user_id}` → set | "which channels is this user in?" | reconnect: which logs to resume |

For **big rooms** you do *not* store a 1M-element member set you iterate on every message — you store a *count* + the set of **currently-subscribed** edges, and fan out to those (lazy subscription, §14).

---

## 9. Send Path — Deep Dive (Beat 8)

![Send path: order is assigned by the log](assets/realtime-messaging-hld/02-send-path-ordering.svg)

```text
1. Sender → its edge: send(channel_id, client_msg_id, body|ciphertext)
2. Edge authenticates, validates membership
3. Append to channel log → log assigns seq (durable here)        ← the ordering point
     - dedup: if client_msg_id already present, return existing seq (idempotent)
4. Ack the SENDER with the assigned seq                          ← flips ✓ "sent"
5. Fan-out: publish (channel_id, seq) to the bus
     a. expand targets (small group → member set; big room → subscribed edges)
     b. for each ONLINE device → its edge → socket write       ← live path
     c. for each OFFLINE device → enqueue in inbox             ← durable path
6. Recipients ack delivered → receipt message → fan-out back to sender (✓✓)
7. Recipient reads → read receipt (subject to privacy) → sender
```

Key decisions on this path:

- **Append before fan-out.** Durability and order are established by the log append *before* anyone is notified. If fan-out crashes, the message is safe and resume will deliver it. Never fan out something that isn't yet durably ordered.
- **The sender ack is app-level, not TCP.** ✓ "sent" means "the log accepted it and assigned seq 42," not "bytes left the phone." This is why receipts are their own message `kind`.
- **Fan-out is idempotent and at-least-once.** A device may get the same `seq` twice (retry, multi-path); it dedups by `seq`. At-least-once + dedup = exactly-once visible. (Same trick as fanout in read-heavy feeds.)
- **Backpressure, not unbounded buffering.** If a recipient's edge or socket is slow, the message still lives in the log/inbox; the edge does not buffer unboundedly. For lossless products it waits in the inbox; for lossy products (Twitch) it's dropped.

---

## 10. Ordering, Delivery & Resume (Beat 8)

This is the heart of "realtime over an unreliable network."

![Reconnect and gap recovery from a resume token](assets/realtime-messaging-hld/03-resume-and-gap-recovery.svg)

- **Order = sort by seq, always.** Clients never trust arrival order. A message with `seq=43` arriving before `seq=42` is held until 42 arrives (or 42 is fetched). This is what keeps two of your devices showing the same history.
- **Reconnect sends the cursor.** The client's first frame after reconnect is `resume(channel→last_seq)`. The server replays the gap from the log, then resumes live. The socket dying is *expected*, not exceptional — on mobile it happens constantly.
- **The log window bounds resume.** The log keeps a recent window in fast storage (memory/Redis-stream-like) and ages older entries to cold store. If the gap fits the window → replay. If the gap is bigger (long offline) → send a **snapshot** + "older messages truncated," and *do not* replay 10k messages into one socket (that's a self-inflicted stampede).
- **Multi-device convergence.** Each device has its own cursor. "Read on phone" updates the phone's cursor and fans a read-receipt that the laptop applies. All devices converge to the same per-channel order because they all sort by the same `seq`.

The mid-level mistake: treating reconnect as an error path bolted on at the end. At mobile scale, **reconnect is the most-traveled code path in the system** — design it first, not last.

---

## 11. Presence (Beat 8)

![Presence is a TTL key with a bus attached](assets/realtime-messaging-hld/04-presence-ttl-bus.svg)

Presence is **primitive 3 reused**, with one insight: **"online" is the *absence of expiry*, not a stored boolean.**

```text
heartbeat (~30s) → SET presence:user EX 45        (refresh TTL)
no heartbeat     → key expires → bus publishes "offline"
watcher          → subscribed to that user's presence → gets the event
typing           → SET typing:channel:user EX 5    (short TTL, auto-clears)
```

Why TTL not a boolean: a process crash can't run an "on disconnect set offline" handler reliably. With a TTL, *silence* is the signal — no special failure handling needed.

**The presence fan-out trap** (the thing that actually breaks at Discord scale): presence changes far more often than people talk, and naive presence broadcasts every change to everyone who could see it. In a 200k-member guild that's 200k pushes per toggle, and everyone toggles. Fixes:

- **Fan out presence only for who the client can *see*** (the rendered roster / friends), not all members.
- **Coalesce flaps** (debounce online↔offline churn from flaky networks).
- **Sample at large N**: show "12,400 online" instead of a live per-user list.
- **Pull on demand** for non-visible members instead of subscribing to all.

---

## 12. The Delivery Decision — Pick the Contract First (Beat 8)

Before choosing a fan-out mechanism, choose the **delivery contract**. This one decision separates WhatsApp from Twitch.

![Delivery decision tree](assets/realtime-messaging-hld/08-fanout-decision-tree.svg)

| Q | Answer A | Answer B |
| --- | --- | --- |
| **Q1 Loss acceptable?** | **Lossy** (Twitch): sample/coalesce/drop, no per-recipient ack, no resume | **Lossless** (WhatsApp/DMs): durable log + ack + resume |
| **Q2 Recipient online?** | **Online**: push to live socket via its edge | **Offline**: store in inbox, deliver on reconnect |
| **Q3 Fan-out size?** | **Small**: push to each recipient's edge | **Large**: publish once → edges fan out; **huge**: hierarchical tree; **huge membership, few watching**: lazy subscription |

The staff move is to **name Q1 out loud first**. A candidate who designs durable acks-and-resume for Twitch chat is over-building; one who designs sample-and-drop for WhatsApp is shipping a bug. Same five primitives, opposite contracts.

---

## 13. Skin — WhatsApp: E2EE + Multi-Device (Beats 7–8 delta)

![WhatsApp E2EE and multi-device key management](assets/realtime-messaging-hld/05-whatsapp-e2ee-multidevice.svg)

**The delta:** the server becomes a **blind relay of ciphertext**, and the hard problem moves from routing to **keys-per-device**.

- **Blind relay.** The server store-and-forwards ciphertext; it never sees plaintext. Consequence (name this — it's a staff signal): **no server-side content fan-out optimization, no server-side spam/abuse scanning of content, no server-side search.** Those move to the client or to metadata-only signals.
- **1:1 encryption (Signal protocol, systems view).** Devices agree a shared secret via **X3DH** (using prekeys published to the device directory, so you can message an offline device), then a **Double Ratchet** advances the key per message (forward secrecy + post-compromise security). You don't derive the math in the interview — you say "X3DH to establish, Double Ratchet per message," and move on.
- **Multi-device is the real problem.** Each device has its **own identity key and its own session**. A 1:1 message is encrypted **separately to each of the recipient's devices** (and to the sender's *other* devices, so your laptop sees what you sent from your phone). Companion devices link via the primary once, then operate independently (no phone-online requirement in modern multi-device).
- **Groups use *sender keys* to avoid the N×devices blow-up.** Pairwise-encrypting every group message to every member-device is O(members×devices) per message — fatal on 3G. Instead each sender distributes **one sender key** to every member-device once (pairwise), then encrypts each message **once** with that sender key and fans out a single ciphertext. **O(members) key setup, O(1) per message.** On membership change, **rotate** sender keys so an ex-member can't read new messages.
- **Flaky-3G hardening** (the "users on flaky connections in countries with weather" part): minimize round trips (prekeys let you start a session without the recipient online), resumable sessions, **dedup on resend** via `client_msg_id`, exponential backoff, and small ciphertext framing. The durable inbox + resume from §10 is what makes a 3-bar-to-no-bars transition a non-event.

**Production gotchas to land:**

| Gotcha | Why it bites | Mitigation |
| --- | --- | --- |
| **Encrypting per recipient-device** | a 256-person group × 2 devices = ~512 encryptions/message | sender keys (encrypt once, fan out one ciphertext) |
| **Blind server can't dedup spam by content** | abuse moves to metadata (rate, graph) only | rate-limit by sender/device; report-with-decrypt on the client |
| **Multi-device history sync** | new laptop must see old chats it has no keys for | encrypted history transfer from primary; or device-scoped history |
| **Key change = trust prompt** | reinstall rotates identity key ("security code changed") | surface to user; don't silently trust new keys |

WhatsApp is the **lossless, small-to-medium fan-out, blind-relay** corner of the decision tree.

---

## 14. Skin — Discord: Massive Guilds + a Voice Plane (Beats 8–9 delta)

![Discord guild fan-out and lazy subscription](assets/realtime-messaging-hld/06-discord-guild-fanout.svg)

**The delta:** persistent rooms with **100k+ members** break naive fan-out, and **voice** is a second, different transport.

- **Route by `guild_id`.** A guild (server) is owned by a guild process/shard; all its channels live there, so per-channel order is local and cheap. The client connects to an edge gateway (WS); the guild process publishes once to the bus and each edge with a subscriber delivers locally.
- **"Lazy guilds" are the key scaling move.** You **never** fan out to 200k members. A message in `#general` goes only to the **~12k currently subscribed** to that channel right now. Member lists and presence are sent only for the **window the client renders** (you don't ship a 200k-row roster). This is the room-level version of "don't materialize for inactive readers" from read-heavy feeds.
- **`@everyone` is a fan-out storm** — coalesce and rate-limit it; it must not become 200k individual pushes. Same for typing indicators in huge channels (cap or disable).
- **Voice is a separate plane — do not put it on the chat socket.** Chat is reliable/ordered (TCP/WS). Voice is low-latency/loss-tolerant (UDP via a **WebRTC SFU** — selective forwarding unit): each speaker sends one upstream, the SFU forwards to listeners without mixing or re-encoding; jitter buffers absorb wobble. Mixing all of chat's invariants into the voice path (or vice-versa) is a classic over-coupling mistake.
- **Read-state is a feed problem.** Per-user, per-channel "last read seq" across millions of users and thousands of channels is stored and updated like a B1 feed — **not** pushed on every cursor move.

**Production gotchas to land:**

| Gotcha | Why it bites | Mitigation |
| --- | --- | --- |
| **Presence in huge guilds** | toggles >> messages; naive = 200k pushes/toggle | lazy presence (visible members only), sampling, coalescing |
| **Thundering herd at stream start** | 100k users join/subscribe in seconds | subscription admission control; warm guild shards; backpressure |
| **Big member roster** | shipping 200k members to each client | windowed/lazy member list; fetch on scroll |
| **Voice on the wrong transport** | TCP head-of-line blocking ruins audio | dedicated UDP/SFU plane, separate from chat |

Discord is the **lossless, huge-fan-out-but-lazy, plaintext (server-visible), plus-a-voice-plane** corner.

---

## 15. Skin — Twitch Chat: Hierarchical, Lossy Fan-out (Beats 8–9 delta)

![Twitch hierarchical lossy fan-out](assets/realtime-messaging-hld/07-twitch-hierarchical-fanout.svg)

**The delta:** **1M passive readers, a few-K active writers**, and — crucially — **dropping messages is allowed and correct**.

- **Hierarchical fan-out (a tree).** One origin cannot write to 1M sockets. The origin orders/samples the stream and sends **one copy to each regional edge replica**; each edge fans out to its local viewers. Origin work is O(edges), not O(viewers). (This is the "fan-out is always indirection" primitive taken to its tree form.)
- **Lossy by design — the uncomfortable but correct realization.** At ~5,000 msgs/sec no human reads every line. A slow client gets messages **dropped (sampled)**, never buffered unboundedly. **Perfect consistency is neither possible nor desired**: the goal is "feels live and stays readable," so the room **samples and coalesces under load**. No per-recipient ack, no resume — those would be wasted machinery.
- **Writer rate controls do real work.** Slow mode, sub-only, follower-only, and per-user rate limits keep the *write* side tractable so the *read* fan-out stays sane. Moderation (bans, automod) is part of the write path.
- **Contrast WhatsApp explicitly.** Same fan-out tree; opposite delivery contract. In WhatsApp a dropped message is a bug; in Twitch it's load-shedding. Saying this contrast out loud is the staff signal — it proves you chose the contract (§12) rather than defaulting to one.

**Production gotchas to land:**

| Gotcha | Why it bites | Mitigation |
| --- | --- | --- |
| **Backpressure to slow readers** | one slow socket can't stall the room | per-socket bounded queue; drop oldest; never block origin |
| **Hot-moment write spikes** | a hype moment 100×'s write rate | slow mode auto-engages; sample harder; coalesce |
| **Cross-region ordering** | strict global order is impossible at this scale | per-room "good enough" order; viewers tolerate minor reordering |
| **Replay/VOD chat** | live is lossy, but VOD wants a record | persist a *sampled* log separately for playback; live path stays lossy |

Twitch chat is the **lossy, huge-read-fan-out, plaintext, hierarchical-tree** corner.

---

## 16. Consistency Model — Per-Subsystem

Staff answers name explicitly what is authoritative vs best-effort, lossless vs lossy.

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **Channel Log** | Ordered messages (durable) | **Strong order per channel**; durable for lossless products | **Fail-closed**: can't send if the log append fails |
| **Membership** | Who's in each channel | **Strong** (a removed member must stop receiving) | Fail-closed on writes; reads can be slightly stale |
| **Device Directory (E2EE)** | Identity keys, prekeys | **Strong** (wrong key = undeliverable/unsafe) | Fail-closed; surface key changes to users |
| Session Registry | device → edge | Eventually consistent (reconnect heals) | Fail-open: on miss, client reconnects and re-registers |
| Inbox | Pending per device | At-least-once; dedup by seq | Rebuild from log ∧ cursor |
| Presence / Typing | TTL keys | Eventually consistent (one heartbeat) | Fail-open: stale "online" self-heals on expiry |
| Receipts | delivered/read marks | Eventually consistent | Fail-open: receipts can lag; never block messages on them |
| **Twitch live fan-out** | (none — ephemeral) | **Best-effort, lossy** | Drop under load; that *is* the design |

The rule: **two strong islands — the channel log (order + durability) and membership/keys (who may receive). Everything else is a cache or an ephemeral signal that heals from the log and from reconnects.** Receipts and presence are allowed to lag; the message log is not allowed to lose or reorder.

---

## 17. Migration Playbook (S1) — Evolving Under Load Without Downtime

How the system grows, in order, without a rewrite:

1. **v0 — One box, in-memory pub/sub.** Clients connect to a single server that holds sockets and a per-channel list. Correct and simple; caps at one box. Fine for launch.
2. **v1 — Split edge from log.** Pull the durable per-channel **log** out (so a box restart doesn't lose messages) and put a **bus** between log and edges. Edges become stateless socket-holders; the log owns order. Now you can add edge boxes horizontally.
3. **v2 — Registry + resume.** Add the session **registry** (device→edge) and **resume from cursor**. Reconnect stops losing messages. This is the step that makes mobile usable.
4. **v3 — Big-room path.** Add **lazy subscription** (Discord) / **hierarchical edges** (Twitch) for rooms that exceed the direct-push budget. Per-room: flip large rooms onto the lazy/tree path; small rooms keep direct push. No change to the 1:1 path.
5. **v4 — Presence at scale.** Move presence to TTL+bus with visible-only fan-out, sampling, and flap coalescing. Pure scaling change.
6. **v5 — E2EE / multi-device** (if product needs it). Introduce the device directory + sender keys; the server becomes a blind relay. This is a *big* product change — sequence it late and behind a flag because it removes server-side content features.
7. **v6 — Multi-region.** Give each channel a **home region** for its log/order; edges and presence become region-local; cross-region delivery rides region-to-region bus links. Reads/sends served from the nearest edge.

The property that makes every step safe: **the live path is a cache of the log.** Any step that changes how delivery happens can fall back to "client reconnects and resumes from the log." There is never a moment where order or durability depends on a socket staying up.

---

## 18. Failure Modes — With Recovery (Beat 10)

A staff interview lives or dies here. Each gets a detection and a response.

### 18.1 Edge box dies (holding 100k sockets)

- **Detection:** edge health check / mass disconnect.
- **Response:** clients auto-reconnect (with jitter to avoid a thundering herd) to another edge, re-register in the registry, and **resume from their cursors**. No message lost — everything undelivered is still in the log. **Reconnect storms** are the real risk: mitigate with randomized backoff and connection admission control.
- **Why it's safe:** the edge held no source of truth; it was a socket cache.

### 18.2 Reconnect storm / thundering herd

- **Cause:** an edge dies, or a big stream starts and 100k clients connect within seconds.
- **Detection:** connection-rate spike, accept-queue saturation.
- **Response:** jittered client backoff, per-edge accept rate limits, and **subscription admission control** (let clients connect, then admit subscriptions gradually). Warm/standby capacity for known big events.

### 18.3 Offline → online with a huge gap

- **Cause:** a device offline for days reconnects.
- **Response:** if `gap > log window`, **send a snapshot + "older truncated"** rather than replaying tens of thousands of messages into one socket (that would self-DoS the edge). Hydrate older history lazily on scroll.
- **Designed-out failure:** never replay an unbounded gap synchronously.

### 18.4 Fan-out overload (1M-viewer room / @everyone)

- **Detection:** per-room send rate, edge egress saturation.
- **Response (lossy products):** the room **samples/coalesces and drops** to slow readers; per-socket queues are bounded; the origin never blocks. **Response (lossless):** never drop — instead the message is durably in the log and inbox; slow recipients catch up via resume, not via an unbounded server buffer.
- **Why it's safe:** the delivery *contract* (§12) tells you whether to drop or to defer — chosen up front, not improvised.

### 18.5 Duplicate / reordered delivery

- **Cause:** at-least-once fan-out, multi-path, retries.
- **Response:** **client dedups by `seq`** and orders by `seq`. Duplicate `seq` = no-op; out-of-order `seq` is buffered/fetched. Designed out at the protocol level via §8.1.

### 18.6 Presence stuck "online" / flapping

- **Cause:** a crash that skipped the offline handler; or a flaky network toggling.
- **Response:** **TTL expiry** clears a stuck "online" within one interval (no handler needed); **flap coalescing** debounces toggles. Presence is best-effort by §16.

### 18.7 (E2EE) Undeliverable to a new/changed device

- **Cause:** a recipient added a device, or rotated keys (reinstall).
- **Response:** sender fetches updated prekeys from the device directory and establishes a session; **surface key-change to the user** rather than silently trusting. Sender keys rotate on group membership change.

---

## 19. Staff-Level Tradeoffs

### 19.1 Cost Model (S2)

| Axis | Driver | Where the money goes |
| --- | --- | --- |
| **Connection holding** | concurrent sockets × per-conn memory/FD | the dominant cost — thousands of edge boxes just to *hold* idle-ish connections |
| **Fan-out egress** | Σ (message × recipients) | spikes with big rooms; lossy products cap it by dropping |
| **Log storage** | message rate × retention window | hot window in fast store (resume), cold archive cheap; E2EE = opaque blobs |
| **Presence** | heartbeat rate × watchers | can exceed message cost; controlled by visible-only fan-out + sampling |
| **Cross-region** | inter-region bus traffic | minimized by home-region per channel |

The economic argument: **you pay mostly to *hold* connections, then to *fan out*.** So the levers that matter are sockets-per-box (drives box count) and the fan-out path (direct vs lazy vs lossy). For Twitch, **lossy delivery is a cost decision as much as a UX one** — buffering for 1M slow readers would dominate spend.

### 19.2 Team Boundary Design (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| **Edge / Gateway** | socket lifecycle, heartbeats, backpressure, drain | `connect`, `resume(cursor)`, `subscribe`; emits conn events |
| **Message / Log** | per-channel ordered durable log, seq assignment, idempotency | `append(channel, client_msg_id) → seq`, `read(channel, from_seq)` |
| **Fan-out / Bus** | delivery to subscribed edges, big-room paths | consumes appends, publishes `(channel, seq)` |
| **Presence** | TTL keys + presence bus, sampling | `heartbeat`, `subscribePresence` |
| **Registry** | device → edge mapping | `register`, `lookup(device) → edge` |
| **Key Directory** (E2EE) | identity keys, prekeys per device | `getPrekeys(device)`, `rotate` |
| **Voice** (Discord) | SFU media plane | separate UDP/WebRTC service, off the chat path |

The clean cut: **Message/Log owns the source of truth (order + durability); Edge/Fan-out/Presence/Registry own derived, ephemeral state.** Voice is deliberately its own service with its own transport so the audio team isn't coupled to chat's reliability semantics — the org-level expression of "voice is a separate plane."

### 19.3 What Not To Build (S4)

Repeating the non-goals as deliberate scope cuts: no global cross-channel order, no ranked feed, no media bytes/transcoding, no server-side content search (especially under E2EE), no voice mixing, no rebuilt push-notification provider. Each is a different bucket; pulling them in dilutes the design and burns interview time. **Name the hand-off** ("offline buzz → notification bucket B14; media bytes → B4; search → B5") — naming the seam is the staff signal.

---

## 20. Mental Models To Carry Out Of This Note

1. **Order is a property of the log, not the socket.** Assign a per-channel seq on append; clients sort by seq, dedup by seq.
2. **The live path is a cache of the durable path.** A socket delivery is an optimization of "they'd read it from the log anyway." Dropped sockets are non-events.
3. **Reconnect is the most-traveled path on mobile.** Design resume-from-cursor first, not last.
4. **Pick the delivery contract before the mechanism.** Lossless (ack+resume) vs lossy (sample+drop) changes everything downstream.
5. **Fan-out is always indirection.** Origin → bus → edges → sockets. Never origin → N sockets. Big rooms go lazy or hierarchical.
6. **Presence is a TTL key with a bus attached.** "Online" = absence of expiry; presence out-volumes chat; fan out only to who can see.
7. **Exactly-once *visible* = at-least-once delivery + idempotent append + client dedup.** Never chase exactly-once *delivery*.
8. **E2EE makes the server a blind relay** — it deletes server-side fan-out tricks, spam scanning, and search, and turns multi-device into a sender-key problem.
9. **Voice is a separate UDP/SFU plane.** Don't put loss-tolerant low-latency media on the reliable ordered chat socket.
10. **Two strong islands (log order+durability, membership/keys); everything else heals from them.**

---

## 21. Canonical Prompts (Beat 12)

- **Design WhatsApp** — lossless 1:1 + groups, E2EE, multi-device, flaky mobile. (§13 is the delta.)
- **Design Facebook Messenger / a generic chat app** — like WhatsApp without (or with optional) E2EE; server-visible content enables search/spam.
- **Design Discord** — persistent rooms, massive guilds, presence at scale, voice plane. (§14.)
- **Design Slack** — Discord-shaped (workspaces/channels), more emphasis on search + integrations + threads; same delivery core.
- **Design Twitch chat / live comment streaming / live sports commentary** — 1M readers, lossy hierarchical fan-out, writer rate controls. (§15.)
- **Design "online presence" / typing indicators** — the §11 sub-problem standalone.

All are the same bucket. The differences are knobs: **delivery contract** (lossless vs lossy), **fan-out size** (1:1 → guild → 1M room), **encryption** (blind relay or not), and **extra planes** (voice). The storage model — per-channel ordered log + ephemeral live path — is identical.

---

## 22. Drill Questions (Beat 13)

- Walk a message from send to an *online* recipient and to an *offline* recipient. Where is order assigned? Where does it become durable?
- A user's phone drops off 3G mid-conversation and reconnects 20 seconds later. Trace exactly what they receive and how nothing is lost or duplicated.
- A user is offline for a week, then opens the app. What happens? Why don't you replay every message?
- Why is "online" a TTL rather than a stored boolean? What breaks if you store a boolean and the process crashes?
- A 200k-member Discord guild — someone posts in `#general`. How many sockets get written, and how do you keep it from being 200k? Now they `@everyone`.
- A Twitch stream hits 1M viewers and a hype moment 100×'s chat. Trace the fan-out. What gets dropped, and why is dropping correct here but a bug in WhatsApp?
- Design group messaging under E2EE for a 256-member group where members average 2 devices. Why is pairwise encryption fatal, and what replaces it?
- "Read on my phone" must show as read on my laptop. How, given each device has its own keys and cursor?
- Presence for a user with 5,000 friends online. What do you fan out, and what do you sample or pull?
- Where do you put voice, and why not on the chat socket?
- 10× scale: what breaks first — edge connection memory, fan-out egress, or the log? Defend your answer.
- When would you choose *lossy* delivery on purpose? Give two products and the signal that decides it.

---

## 23. References And Further Reading

- WhatsApp / Signal: "WhatsApp Encryption Overview" (technical white paper) and the Signal protocol docs — X3DH, Double Ratchet, and **Sender Keys** for groups.
- WhatsApp multi-device: Engineering posts on the multi-device architecture (companion devices without the phone online).
- Discord Engineering: "How Discord Stores Billions of Messages" (Cassandra/ScyllaDB), "Maintaining Performance in a Massive Multiplayer Game" / Elixir gateway, and the **"lazy guilds"** scaling posts.
- WebRTC / SFU: the selective-forwarding-unit model for many-listener voice/video.
- Twitch / live chat: talks on IRC-derived chat at scale, edge fan-out, and lossy delivery under hype.
- Foundations in this repo: [connections-protocols-and-realtime](../foundations/connections-protocols-and-realtime.md) (the five primitives, resume, presence, fan-out), [websockets-sse-internals](../foundations/websockets-sse-internals-production.md) (per-connection cost, hub indexes, drain), [messaging-and-streams](../foundations/messaging-and-streams.md) (delivery semantics, idempotency, outbox).
- *Designing Data-Intensive Applications* (Kleppmann), Ch. 11 — stream processing and message ordering/delivery semantics.
