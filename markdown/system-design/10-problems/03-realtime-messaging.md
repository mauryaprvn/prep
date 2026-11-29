# Chat and Presence (WhatsApp, Discord, Twitch)

Alice sends "On my way" to Bob in Pigeon, a chat app. Bob has Pigeon open on his phone, his laptop is asleep in his bag, and Alice also has Pigeon on her tablet. The message has to appear on Bob's phone within half a second, on his laptop when it wakes, and on Alice's tablet, and all four screens have to show the conversation in the same order. Alice's phone shows one tick when Pigeon has stored the message and two ticks when one of Bob's devices has it.

![Alice's message stored as 105 in c42, pushed to Bob's phone and Alice's tablet now, fetched by Bob's laptop later](assets/realtime-messaging/01-one-message.svg)

The conversation between Alice and Bob is `c42`. Pigeon stores every message of `c42` in one ordered list, the **conversation log**, and numbers the entries 1, 2, 3 and so on. That number is the message's **sequence number** (`seq`). Alice's message becomes `c42:105`. A phone or laptop running Pigeon is a **device**, and each online device holds one long-lived WebSocket to an **edge server**. The edge servers hold connections and nothing else; [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) covers how a single connection stays open, resumes and drains.

The figure shows the three cases every design here has to handle at once: a device that is online gets the message pushed now, a device that is offline fetches it later, and the sender's other devices need it too. The rest of the note builds Pigeon for 500M daily users, then extends it to a 2M-member community and a 1M-viewer live stream.

---

## 1. The trap, the invariant, and the recognition signal

### The trap

The usual first answer is "the server writes the message to Bob's socket". It works on a demo with two laptops on one Wi-Fi network, and fails four ways in production:

- Bob's laptop has no socket. A design that delivers only through sockets has nowhere to put 105 for it, so the laptop never shows it.
- Bob's phone loses its connection while 105 is in flight, for example when it moves from Wi-Fi to cellular. The server's write succeeded into a dead TCP connection, and nothing tells either side that 105 never arrived.
- Alice's phone doesn't get the acknowledgement in time and sends again. Without a way to recognise the retry, `c42` now holds "On my way" twice.
- Bob is in a community with 2M members. "Write it to every member's socket" turns one message into 2M writes, and a busy channel sends 20 messages a second.

A related mistake orders messages by arrival time or by the sender's clock. Two people sending at once, phone clocks that disagree, and retries mean different devices see different orders.

### The invariant

Every message is stored once, in its conversation's log, with the next sequence number, before any device is told about it. Every device shows each conversation sorted by `seq` and, after any disconnect, catches up from a position it saved. Pushing a message over a socket only makes delivery fast; when the push fails, the device still gets the message from storage, so nothing is lost.

A second rule bounds the cost: the work one message causes is bounded by the number of devices watching it, whatever the number of members. Section 12 applies this rule to large rooms.

### The recognition signal

The prompt asks for messages between people that arrive within a second, often with online status or typing indicators. Words such as chat, DM, group chat, messaging, live comments, presence or "who's online" point here. If one author writes for many readers and seconds of delay are fine, it's [Read-Heavy Feeds](02-read-heavy-feeds.md). If several people edit one shared document, it's [Collaborative Editing](09-collaborative-editing.md). If the prompt is about notifying a phone that has the app closed, it's the [Notification System](10-notification-system.md), which this design hands work to.

---

## 2. Requirements

### Functional

- Send a text message, or a message with a media reference, into a DM, a group of up to 1,000 members, or a channel in a community of up to millions of members.
- Every device of every member shows each conversation in the same order.
- A device that was offline gets everything it missed when it reconnects, with no gaps and no duplicates.
- A user has a phone and up to four other devices. Each device gets every message, including the user's own messages sent from another device.
- Receipts in DMs and groups: stored (one tick), delivered to at least one of the recipient's devices (two ticks), read.
- Presence: online now, or last seen at a time. Typing indicators.
- Scroll back through history.
- Edit and delete a message, and react to it.
- A device with no connection gets a push notification.

### Non-functional

- A message reaches an online recipient's screen within 500 ms at p99 when both users are in the same region.
- A message that Pigeon acknowledged is never lost.
- Order is total within a conversation. Pigeon gives no order across conversations.
- Losing an edge server, or a deploy that restarts edges, loses no message.
- 200M connections at the daily peak.
- One message in a community costs work proportional to the number of devices watching the channel, whatever the channel's membership.

### What not to build (S4)

- A global order across conversations. No screen shows two conversations interleaved, and a global sequencer would put one counter on every send.
- Voice and video media. The chat connection carries call setup messages only. Media travels over UDP through a selective forwarding unit (SFU), a separate service with its own latency and loss rules.
- Storing media bytes. A message holds a reference; the client uploads the file through a [presigned URL](../02-identity-and-access/08-presigned-urls.md) to [Object Storage](08-object-storage.md).
- Search over message text. That needs an [inverted index](../09-specialized-structures/03-inverted-index.md). With end-to-end encryption the server can't read the text, so search runs on the device.
- The push providers. The [Notification System](10-notification-system.md) talks to APNs and FCM; Pigeon asks it to send.
- Exact presence. Online status may lag by up to two minutes (section 13).

---

## 3. Clarifying questions (S5)

Ask three or four of these, then commit to a design.

| Question | What the answer changes |
| --- | --- |
| Does the server keep history, or only hold a message until it is delivered? | Keeping history needs petabytes and an archive tier (section 4). Holding until delivery keeps only the backlog for offline devices. WhatsApp deletes a message from its servers once it is delivered and keeps an undelivered one for up to 30 days. |
| How large is the largest conversation? | Up to about 1,000 members, Pigeon can write a record of each message for every member (section 7). Communities of millions need a different delivery tier (section 12). |
| For the largest rooms, can messages be dropped? | Yes for live-stream chat, where nobody reads 5,000 messages a second. No for DMs, groups and community channels. |
| End-to-end encrypted? | The server can no longer read, search or filter messages, and each device needs its own keys (section 14). |
| How many devices per user? | One device makes delivery a lookup. Several devices each need their own position in the stream and, with encryption, their own copy of each message. |
| Receipts and typing in groups? | Each is an extra message type. Section 11 sends receipts as positions so that they don't multiply traffic. |
| One region or global? | Global gives each conversation a home region that assigns its sequence numbers (section 15). |
| Retention and legal rules? | A legal hold or an export requirement keeps the server-side archive even if the product would rather delete. |

---

## 4. Sizing

The assumptions: 500M daily active users, 20B messages a day, a peak of 3 times the average, and 200M devices connected at the daily peak. A day has 86,400 seconds.

```text
Messages     20B / 86,400 s               ≈ 230K/s average, 700K/s peak
Connections  200M at peak
Heartbeats   200M connections / 30 s      ≈ 6.7M/s
```

### Connections

An edge server holding 200K idle connections at about 32 KB each uses 6.4 GB for connection state. [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) breaks the 32 KB into TLS state, kernel buffers, goroutine stacks and the send queue.

```text
200M connections / 200K per edge  = 1,000 edges at full load
run at 70% of tested load         ≈ 1,400 edges
```

The 30% headroom absorbs a lost zone and the reconnects from a deploy. WhatsApp reported over 2 million TCP connections on one FreeBSD server running Erlang in 2012, so 200K is conservative; the right number depends on memory per connection and on how much traffic each connection carries, and only a load test settles it.

Heartbeats outnumber messages by about 10 to 1 at peak (6.7M/s against 700K/s). The edges answer them locally and renew registry leases in batches, so they never reach the message service. Capacity planning for this system starts from connections.

### Messages and deliveries

A message reaches about 3 devices besides the one that sent it: the recipients' devices and the sender's other devices.

```text
Deliveries  230K/s × 3   ≈ 700K/s average, 2.1M/s peak
Receipts    a delivered and a read receipt per device would add 1.4M/s on average
```

Section 11 replaces per-message receipts with positions, which removes most of that traffic.

### Storage

```text
message      ~300 bytes: 100 bytes of text, ids, timestamps, index overhead
per day      20B × 300 B = 6 TB; 3 copies = 18 TB
per year     ≈ 2.2 PB; 3 copies ≈ 6.6 PB
hot window   30 days × 6 TB = 180 TB per copy
inbox        ~2 entries per message × 32 B × 20B = 1.3 TB a day; 38 TB per copy for 30 days
```

Keeping all history is a petabyte-scale store. Holding messages only until delivery keeps a backlog for offline devices, a small fraction of one day's 6 TB.

### Reconnects

Phones drop connections when they change networks and when the OS suspends the app. With 1.5 devices per user and 45 reconnects per device a day:

```text
500M × 1.5 × 45 / 86,400  ≈ 390K reconnects/s
```

That is more than the average send rate. Each reconnect asks "what did this device miss?", so the answer has to be cheap. Section 7 makes it one range read.

---

## 5. Access patterns

| Operation | Rate | Path | Target |
| --- | --- | --- | --- |
| Send a message | 230K/s average, 700K/s peak | edge → message service → hot message store | ack p99 200 ms |
| Deliver live | 700K/s average, 2.1M/s peak | Kafka → fan-out worker → inbox, registry → edge | p99 500 ms send to screen |
| Sync after reconnect | ~390K/s | edge → inbox range read → batch read of messages | p99 300 ms |
| Open a conversation or scroll | ~100K/s (assumed) | hot message store; archive past 30 days | p99 200 ms |
| Receipts | up to 1.4M/s before batching | edge → read state → sender's devices | seconds |
| Heartbeat | 6.7M/s | edge only; leases renewed in batches | none |
| Presence change | ~115K/s | registry lease → presence shard → watchers | seconds |
| Typing | bursty | edge → devices viewing the conversation; never stored | best effort |

Connections and reconnects size the edge fleet. Sends and deliveries size the message store, Kafka and the fan-out workers. Presence and receipts cost little per event, and section 11 and section 13 keep them from outnumbering messages.

---

## 6. Source of truth

```text
Conversation { conv_id, kind: dm | group | channel | live, tier: push | channel | live,
               last_seq, home_region }
Member       { conv_id, user_id, role, joined_seq, left_seq }
Message      { conv_id, seq, sender_id, sender_device, client_msg_id,
               kind: text | media | edit | delete | reaction | member_added | member_removed,
               body, sent_at }
ReadState    { conv_id, user_id, delivered_through, read_through }
Device       { user_id, device_id, push_token, identity_key }
```

The conversation log is the `Message` rows of one conversation, sorted by `seq`. `last_seq` on the conversation row is the highest number handed out so far. `Member` records the `seq` at which a user joined and left, so membership has a position in the same order as the messages (section 8). `ReadState` holds, per member, the highest `seq` delivered to any of their devices and the highest `seq` they have read.

Losing a message or a membership row loses user data. Losing read state marks messages unread again, which users notice and recover from. Everything in the next section is computed from these tables and can be rebuilt.

---

## 7. Derived views: the inbox, the registry and presence

### The inbox

Bob is in 300 conversations. When his laptop wakes, it has to find out what changed in any of them. Asking each conversation "anything after the `seq` I have?" costs 300 reads per reconnect, and at 390K reconnects a second that's 117M reads a second, almost all of which find nothing.

Pigeon keeps a second list per user, the **inbox**. Every time a message lands in one of Bob's conversations, a fan-out worker appends an entry to Bob's inbox that points at it: `8813 → c42:105`. The inbox has its own counter, the **inbox seq**, that runs across all of Bob's conversations. Each of Bob's devices saves the last inbox seq it has applied, its **cursor**.

![Conversation logs c42 and g7, Bob's inbox pointing into them, and the laptop syncing from cursor 8810](assets/realtime-messaging/03-two-logs.svg)

The figure shows both lists. The conversation logs at the top hold the messages, ordered by `seq` within each conversation. Bob's inbox in the middle lists the same messages in the order they reached Bob, across conversations. The phone's cursor is at 8813, so it is up to date. The laptop's cursor is at 8810, so on wake it asks for `sync(after=8810)`, gets three entries in one range read, fetches the three messages they point to, and files each into its conversation by `seq`.

The conversation log serves history and scrolling: what is in `c42`, in order. The inbox serves sync: what is new for Bob since position 8810. Messenger built the same structure in 2014: Iris, a totally ordered queue of messaging updates per user, with a pointer per consumer. Iris also carried read-state changes, and so does Pigeon's inbox (section 11).

### The session registry

The **session registry** maps each user to their connected devices: `sessions:bob → phone on edge 1`. An edge writes an entry when a device connects and renews its lease while the device answers heartbeats. Fan-out workers read it to find which edge to send to. When an edge dies, its entries expire, and reconnecting devices write new ones.

### Presence, the conversation list and channel heads

Presence is computed from the registry: a user is online while any of their devices has an unexpired lease (section 13). Bob's conversation list, his chats sorted by last activity with unread counts, is computed from his inbox and his read state. The channel tier adds one more view, the latest `seq` of each community channel, which section 12 uses for unread markers.

When a derived view disagrees with the conversation log, the derived view is wrong. A lost inbox shard can be rebuilt from membership and the logs, which is slow but complete. A lost registry rebuilds itself as devices reconnect.

---

## 8. Key design

### Message key and sequence number

A message's key is `(conv_id, seq)`, and `seq` is dense: every integer from 1 to `last_seq` is a message, with no holes. Density gives the device two checks. If it holds 103 and receives 105, it knows 104 exists and asks for it. And "everything after 104" is one range read on the primary key. A timestamp or a global id gives neither. Discord orders messages by Snowflake ids, which sort by time but skip values, so a client can't tell a missing message from an id nobody used.

### Assigning the sequence number

All sends to `c42` go to the shard of the hot message store that owns `c42`. One transaction assigns the number and stores everything the send needs:

```text
BEGIN
  UPDATE conversations SET last_seq = last_seq + 1 WHERE conv_id = 'c42' RETURNING last_seq   -- 105
  SELECT seq FROM messages
   WHERE conv_id = 'c42' AND sender_device = 'alice-phone' AND client_msg_id = 'a1f3'
  -- a row comes back: this is a retry. ROLLBACK and return that row's seq.
  INSERT INTO messages (conv_id, seq, sender_id, sender_device, client_msg_id, kind, body, sent_at)
       VALUES ('c42', 105, 'alice', 'alice-phone', 'a1f3', 'text', 'On my way', now())
  INSERT INTO outbox (conv_id, seq) VALUES ('c42', 105)
COMMIT
```

The `UPDATE` takes the conversation row's lock first. If Carol sends to `c42` at the same moment, her transaction waits; if Alice commits 105, Carol gets 106, and if Alice's transaction rolls back, the counter returns to 104. The outbox row is committed with the message, so a crash after the commit can't lose the event that starts delivery ([Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) covers the outbox).

Holding the row lock until commit caps one conversation at roughly 500 sends a second, at about 2 ms per transaction. No DM or group comes close. A live-stream chat does, which is one reason it uses a different path (section 12).

Shard the hot store by `conv_id`, so the counter, the messages, the retry check and the outbox row for one conversation sit on one shard and the transaction never crosses shards. At 700K sends a second at peak and a few thousand of these transactions a second per primary, that is about 150 shards, each holding about 1.2 TB of the 30-day window. Slack moved its message data to Vitess with the goal of sharding it by channel id.

A background job copies messages older than 30 days into an archive: a wide-column store partitioned by `(conv_id, month)` and clustered by `seq`, so a scroll into old history is a range read on one partition. Discord stores all its messages this way, partitioned by channel and a fixed time window; in 2022 it moved them from 177 Cassandra nodes to 72 ScyllaDB nodes.

### Retries and client_msg_id

Alice's phone generates `client_msg_id = a1f3` before the first attempt and sends the same value on every retry. The `SELECT` in the transaction finds the earlier row and returns its `seq`, so a retry after a lost acknowledgement gets "stored as 105" again instead of creating 106. A unique index on `(conv_id, sender_device, client_msg_id)` backs up the check. Until the acknowledgement arrives, the phone shows the message at the bottom of the conversation with a clock icon. When it learns 105, it moves the message into place by `seq`; if Carol's message took 105 first, Alice's becomes 106 and sits below Carol's.

### Edits, deletes and membership as log entries

An edit, a delete or a reaction is a new log entry, such as `c42:131 edit of 105`. The `messages` row for 105 is updated too, so history reads show the current text, but devices learn about the change the same way they learn about a message: through the log, the inbox and sync. A device that was offline during the edit gets it on its next sync.

Joining and leaving work the same way. When Dan leaves `g7`, the log gets `g7:120 member_removed(dan)`, and his `Member` row gets `left_seq = 120`. The fan-out worker sends message `s` to the members whose `joined_seq ≤ s` and whose `left_seq` is empty or greater than `s`. Message 119 reaches Dan and message 121 doesn't, whatever order the workers process them in, because the rule depends only on positions in the log.

### Inbox

```text
inbox    PRIMARY KEY (user_id, inbox_seq)
         columns: conv_id, seq, kind (message | read_state | receipt)
unique   (user_id, conv_id, seq, kind)    -- a replayed fan-out job inserts nothing
```

The inbox seq is assigned the way `last_seq` is: an `inbox_head` column on the user's row, incremented in the same transaction as the insert, on the shard that owns the user. The unique constraint makes the fan-out worker's retries harmless. Inbox writes peak at about 1.4M a second (about 2 entries per message), so the inbox store has about as many shards as the hot message store. Entries older than 30 days are dropped by daily partition, matching the hot window, so every inbox entry points at a message still in the hot store.

### Session registry

```text
key     sessions:{user_id}                         Redis hash
field   device_id → edge, conn_id, lease_expires
key     edge:{edge_id}                             set of (user_id, device_id), used to drain an edge
```

The fan-out worker does one `HGETALL sessions:bob` per recipient. When Bob's phone reconnects on another edge, the new edge overwrites the field with a new `conn_id`; the old edge removes the field only if its `conn_id` still matches, so a slow cleanup can't delete the new session. [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) explains this check.

### Membership in both directions

| Key | Answers | Read by |
| --- | --- | --- |
| `members(conv_id)` | Who is in this conversation, from which `seq`? | fan-out workers, the send permission check |
| `user_convs(user_id)` | Which conversations is this user in? | the conversation list, a full resync |

### Technology choices

| Store | Requirement from the sections above | Choice | Alternative |
| --- | --- | --- | --- |
| Hot message store | 700K sends/s at peak, a dense counter per conversation, retry check and outbox in one transaction | Sharded MySQL (Vitess) or Postgres, keyed by `conv_id` | A single owner process per conversation that assigns `seq` in memory and writes to a wide-column store, with fencing on failover |
| Archive | ~2.2 PB a year per copy, range reads by conversation | Cassandra or ScyllaDB, `(conv_id, month)` partitions | Object storage with an index, for rarely read history |
| Inbox | 1.4M appends/s at peak, dense per-user counter, range read by user | Same sharded SQL setup, keyed by `user_id` | A replicated per-user log service, as Messenger's Iris |
| Event stream | Durable, ordered per conversation, replayable | Kafka, keyed by `conv_id` | Pulsar, or Redis Streams at small scale |
| Session registry | 2.1M lookups/s at peak, leases that expire | Redis Cluster | An in-memory service sharded by user |
| Presence | Leases plus watcher lists, sharded by user | In-memory presence service | Redis with keyspace notifications |

---

## 9. Baseline architecture: DMs and groups

This first version handles DMs and groups of up to 1,000 members, the **push tier**: every message gets an inbox entry for every member. Section 12 adds tiers for larger rooms.

![Send path from Alice's phone through the message service, Kafka and the fan-out worker to Bob's devices](assets/realtime-messaging/02-send-path.svg)

1. Alice's phone sends `send(c42, client_msg_id=a1f3, "On my way")` on its WebSocket. Edge 3 holds that connection.
2. Edge 3 passes the request to the message service with Alice's authenticated user and device. The message service checks that Alice is a member of `c42` and runs the transaction from section 8 on `c42`'s shard. It assigns 105.
3. The message service replies, and edge 3 sends `stored(c42, 105)` to Alice's phone. The phone shows one tick.
4. An outbox relay reads the committed outbox row and publishes `MessageStored(c42, 105)` to Kafka, keyed by `c42`, so the events of one conversation stay in order.
5. A fan-out worker reads the members of `c42` as of 105 (Alice and Bob) and appends an inbox entry for each: `inbox:alice 7730` and `inbox:bob 8813`. Alice gets an entry too, so her tablet receives her own message.
6. The worker reads `sessions:alice` and `sessions:bob` and sends `deliver(inbox_seq, c42:105, message)` to edge 5 for Alice's tablet and edge 1 for Bob's phone. It skips Alice's phone, which already has the acknowledgement. Each edge writes the message to the device's socket.
7. Bob's laptop has no session, so the worker asks the push service to send a notification through APNs or FCM. Notifications for one conversation are collapsed, so ten messages produce one notification.
8. Bob's phone stores 105, then acks inbox 8813. Pigeon records that 105 reached Bob and sends Alice a receipt (section 11). Alice's phone shows two ticks.

The acknowledgement in step 3 means one thing: 105 is committed in `c42`'s log. Everything after step 3 can fail and retry. If the fan-out worker crashes after step 5, Kafka redelivers the event, the inbox inserts hit the unique constraint and change nothing, and step 6 delivers 105 again; the device drops the copy because it already has `c42:105`. If edge 1 dies during step 6, Bob's phone reconnects and syncs. At-least-once delivery plus a device that ignores copies gives each message exactly one appearance on screen.

### Latency budget

| Step | Work | Budget |
| --- | --- | --- |
| Alice's phone to edge 3 | half a mobile round trip | 50 ms |
| Message service transaction | one shard, four statements | 10 ms |
| Outbox relay, Kafka, worker | change capture or polling every few ms | 30 ms |
| Inbox transaction | one shard per recipient | 10 ms |
| Registry lookup and send to edge 1 | Redis read, one RPC | 5 ms |
| Edge 1 to Bob's phone | half a mobile round trip | 50 ms |

That's about 155 ms in one region. The 500 ms p99 target leaves room for slow mobile networks, which dominate the tail.

### Showing messages in order on the device

The device keeps each conversation sorted by `seq` and never by arrival time or by `sent_at`. `sent_at` is shown next to the message but plays no part in ordering, because phone clocks disagree. If 106 arrives while the device holds 104, the device keeps 106 aside, asks for `c42` after 104, and shows 105 and 106 once 105 arrives. A copy of a message it already holds is dropped. Every device sorts by the same numbers, so Bob's phone and laptop show the same conversation.

---

## 10. Reconnect and sync

Reconnecting happens about 390K times a second (section 4), more often than sending, so design it as one of the main paths of the system. Bob's laptop wakes with cursor 8810, as in the figure in section 7:

1. The laptop opens a WebSocket to edge 2 and authenticates. Edge 2 writes `sessions:bob laptop → edge 2`. From this moment, fan-out workers send new messages to the laptop.
2. The laptop sends `sync(after=8810)`.
3. Edge 2 reads Bob's inbox after 8810, up to 500 entries: 8811, 8812 and 8813. It reads the three messages they point to, `c42:104`, `g7:52` and `c42:105`, in one batch from the hot store.
4. Edge 2 sends the three messages, then any live deliveries that arrived during steps 3 and 4, such as 8814. It drops a live delivery whose inbox seq it has already sent.
5. The laptop files each message into its conversation by `seq` and saves the messages and the new cursor, 8813, in one local transaction.

The laptop registers in step 1 before reading in step 3. In the other order, a message whose inbox entry was written after the read and whose live delivery found no session would reach the laptop only on its next sync. [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) shows the same subscribe-then-replay order for a single room.

If the laptop saved the cursor before the messages and crashed in between, its next sync would start after 8813 and skip three messages. Saving both in one transaction prevents that. If it saves the messages and crashes before the cursor, the next sync sends them again, and the copies are dropped.

The client also syncs when the app comes to the foreground and every few minutes while it is open. A live delivery that was lost, and that no later message reveals, shows up on the next sync. A device that receives inbox 8813 while its cursor is 8811 syncs at once.

### A device that was away too long

Bob's tablet has been in a drawer for six weeks. Its cursor points at an entry older than the 30-day inbox window, so the sync returns `reset`. The tablet then loads a snapshot instead of a replay: the conversation list with each conversation's `last_seq` and Bob's read position, and the newest page of each conversation it shows. Its cursor becomes Bob's current inbox head. Older messages load from the hot store or the archive as Bob scrolls. Messenger's sync worked the same way: a snapshot, then deltas.

A sync costs one range read on the inbox and one batch read on the hot store. At 390K syncs a second that's well within a store sized for 1.4M inbox appends a second.

---

## 11. Receipts and multiple devices

### Delivered and read as positions

A receipt per message per device would add up to 1.4M events a second (section 4). Pigeon sends positions instead.

After applying entries up to 8813, Bob's phone acks inbox 8813. Pigeon raises `delivered_through` for Bob in `c42` to 105 and, if the value went up, sends Alice one receipt: `(c42, bob, delivered_through=105)`. Alice's phone marks every message of hers up to 105 as delivered. One receipt covers any number of messages.

Bob then opens `c42` on his phone with 105 on screen. The phone sends `read(c42, through=105)`, at most once a second per conversation. Pigeon raises `read_through` to 105; the value never goes down. If Bob's privacy setting allows read receipts, Alice gets one.

Receipts reach Alice's devices as inbox entries of kind `receipt`, so a device that was offline still learns about them on sync.

### Read on the phone, cleared on the laptop

When Bob reads `c42` on his phone, Pigeon also appends `read_state(c42, 105)` to Bob's own inbox. His laptop gets it live or on its next sync and clears the unread badge for `c42`. Read position is per user, the highest across his devices. Delivered position is per user too, raised by whichever device acks first; the cursor that drives sync is per device.

### Receipts in a group

In `g7`, Alice sends message 118. Pigeon keeps one `ReadState` row per member:

| Member | delivered_through | read_through |
| --- | --- | --- |
| bob | 118 | 118 |
| carol | 118 | 115 |
| dan | 112 | 112 |

Message 118 shows two ticks once the smallest `delivered_through` among the other members is at least 118, and shows as read by everyone once the smallest `read_through` is. The message info screen lists the members whose `read_through` is at least 118. Here, Bob has read it, Carol has it but hasn't read it, and Dan's devices haven't received it yet. Community channels have no receipts; each member keeps only their own read position.

---

## 12. Scaling bottleneck: big conversations

### Why the push tier fails at 2M members

Bob joins rustlang, a community with 2M members. Its `#general` channel gets 20 messages a second at busy times. In the push tier each message writes an inbox entry for every member:

```text
2M members × 20 messages/s  = 40M inbox writes/s for one channel
Pigeon's whole inbox tier   ≈ 1.4M writes/s at peak
```

Most of those members don't have rustlang open. In Discord's large servers, about 90% of the connections between a user and a server were passive: the user was connected to Discord but looking at something else.

### The channel tier

A community channel keeps the conversation log and drops the per-member inbox entries. Bob's message in `#general` still goes through the transaction in section 8 and gets `seq` 9001. The fan-out worker sees `tier = channel` and, instead of writing inboxes, hands the message to the **community process** that owns rustlang.

![Bob's message 9001 goes from the community process through relays to active sessions; passive Carol reads channel heads when she opens rustlang](assets/realtime-messaging/04-channel-tier.svg)

The community process tracks every connected session of a rustlang member, split in two groups:

- An **active** session has rustlang open on screen. It gets every message in the channels it can see, about 20K sessions here.
- A **passive** session is connected but showing another part of the app. It gets a batched summary of which channels have new messages, at most every few seconds, and mentions of the user. About 180K sessions here.

One process sending to 20K sessions saturates one machine, so the community process sends one copy of each message to each **relay**, and each relay checks channel permissions and sends to its share of sessions. Discord's relays handle up to 15,000 sessions each. At 200K sessions rustlang needs about 14 relays.

The community process also updates the **channel head**, `#general → 9001`. When Carol, who is passive, opens rustlang, her app reads the heads of the channels she belongs to and compares them with her read positions. `#general` is at 9001 and she has read up to 8990, so it shows as unread. When she opens `#general`, her app reads the newest page of the channel log and her session becomes active.

```text
per message   ~20K socket writes + 1 head update     instead of 2M inbox writes
history read  newest page of #general, read by thousands of members at once
```

Thousands of members opening `#general` after an announcement read the same rows. Route history reads by channel id to one cache instance and let it run one query for concurrent identical requests. Discord's data services do this, routing by channel id with consistent hashing.

Mentions still need a per-user entry. `@bob` in `#general` appends one inbox entry for Bob, so he sees it even if he is passive or offline. `@everyone` in a 2M-member community would mean 2M entries, so it is stored on the channel head instead (`everyone_seq = 9001`), and each app compares it with the member's read position. Push notifications for `@everyone` go to the notification system as one campaign, which rate-limits them.

### The live tier

nova streams to 1M viewers, and at a hype moment 5,000 viewers a second type something. Delivering every message to every viewer would be 5B socket writes a second, and no person can read 5,000 lines a second anyway. Live-stream chat drops the requirement that every message reaches every viewer.

![Live room: write filters, an origin that samples into 100 ms frames, relays, edges, and a viewer queue that drops its oldest frame](assets/realtime-messaging/05-live-room.svg)

- Write filters run first: per-user rate limits, slow mode, follower-only or subscriber-only modes, and moderation. They decide how many messages enter the room at all.
- The **origin** for `live:nova` is one process. It skips the transactional store, because nothing in this room has to be durable per message. It numbers messages for display, groups them into 100 ms frames, and caps each frame at 20 messages. When more arrive, it keeps messages from moderators and highlighted messages and samples the rest.
- The origin sends each frame to 10 regional relays, and each relay to its 10 edges. The edge serializes the frame once and writes the same bytes to each of its 10K viewers.
- Each viewer has a send queue of 8 frames. If the viewer's network can't keep up and the queue is full, the edge drops the oldest frame. A slow viewer misses messages; the relay and the other viewers are never held up.
- A viewer who joins gets the last 50 messages from the relay's memory. There is no resume and there are no receipts.
- The origin also writes accepted messages to a log off the live path, for moderation and for replaying chat alongside the recorded video.

The cost lands on the edges: 10K viewers × 10 frames a second × about 3 KB per frame is about 2.4 Gbit/s per edge, and 240 Gbit/s across 100 edges for one stream.

### Three tiers

| | Push tier | Channel tier | Live tier |
| --- | --- | --- | --- |
| Example | `c42`, `g7` (up to 1,000 members) | `#general` in rustlang (2M members) | `live:nova` (1M viewers) |
| Stored per message | log entry + one inbox entry per member | log entry | nothing on the live path |
| Live delivery | every online device of every member | active sessions, through relays | 100 ms frames through relays and edges |
| Catch-up | sync from the inbox cursor | read heads, then the channel log | last 50 messages on join |
| Receipts | delivered and read | own read position only | none |
| Under overload | delays, never drops | delays, never drops | drops messages for slow viewers |
| Work per message | members × devices | active sessions + 1 head update | one frame per edge every 100 ms |

The tier is a property of the conversation, set when it is created: DMs and groups are push, community channels are channel, stream chats are live. A group that wants to grow past 1,000 members becomes a community channel through an explicit product action, because it loses receipts and, if the group was end-to-end encrypted, its encryption (section 14).

---

## 13. Presence and typing

### Online and last seen

Bob is **online** while any of his devices has an unexpired session lease (section 7). The edge renews a session's lease every 30 seconds while the device answers heartbeats, and a lease lasts 90 seconds. When the last session of a user ends, by a clean close or by the lease expiring, the presence service waits 30 seconds before publishing "offline" and recording **last seen**. Phones lose and regain connections often; without the wait, every network handover would flip Bob offline and back.

A crashed edge can't run an "on disconnect, mark offline" handler. Leases need no handler: the crashed edge stops renewing, its leases expire, and its users go offline within 90 seconds plus the wait.

### Who gets told

![Pushing Alice's presence change to all 300 contacts compared with pushing it to the two watchers whose screens show her](assets/realtime-messaging/06-presence.svg)

Assume a user goes online or offline about 20 times a day as they open and close the app, and has 300 contacts. Pushing each change to every contact:

```text
500M users × 20 changes/day / 86,400  ≈ 115K changes/s
× 300 contacts                        ≈ 35M pushes/s
```

That is 50 times the rate of message deliveries, for a status most contacts aren't looking at. Pigeon pushes a change only to **watchers**: devices whose screen currently shows the user. When Bob opens his chat with Alice, his app subscribes to `presence:alice` and gets her current status; when he leaves the chat, it unsubscribes. A contact list subscribes for the rows on screen. A user is on about three such screens at a time, so the fleet sends about 0.35M presence pushes a second. Slack's presence service works this way: clients get presence only for users visible on screen.

Presence shards by user id. The shard for Alice holds her status and her watchers as a list of edges, and sends one message per watching edge.

In a community with 200K online members, nobody needs 200K individual statuses. The community process publishes a count ("12,400 online") every few seconds and, for the member list, the status of the rows on screen.

### Typing

Typing indicators are never stored. Bob's app sends `typing(c42)` at most once every 3 seconds while he types, and the edge forwards it only to devices that have `c42` open. Alice's app hides the indicator if no new one arrives within 5 seconds, so a lost "stopped typing" message clears itself. In a channel with thousands of viewers, the community process sends "several people are typing" instead of individual names, or nothing.

---

## 14. End-to-end encryption

With end-to-end encryption, only devices can read messages. The server stores and forwards ciphertext. That removes everything that needs the text on the server: search, link previews, spam filtering by content, and history for a new device.

Each device has its own identity key pair. It uploads a signed prekey and a batch of one-time prekeys to a key directory. Alice's phone can fetch a bundle for Bob's laptop and set up an encrypted session with it while the laptop is offline (X3DH in the Signal protocol), and the Double Ratchet then derives a new key for every message.

![1:1 messages encrypted once per device, and group messages sent with one sender key and one ciphertext](assets/realtime-messaging/07-e2ee.svg)

### 1:1 messages: one ciphertext per device

Each device has its own session, so Alice's phone encrypts 105 three times: for Bob's phone, for Bob's laptop, and for her own tablet. WhatsApp calls this client fan-out. The send carries the three ciphertexts, the message service still assigns one `seq`, and each ciphertext goes into a per-device queue instead of a shared inbox entry. The server deletes each copy once its device acks it. WhatsApp deletes delivered messages from its servers and keeps undelivered ones for up to 30 days.

The sender has to encrypt for every current device, so the server returns Bob's device list and rejects a send that doesn't cover it, with the current list attached. Signal's server answers a send with a missing or stale device this way. When Bob adds a device, his contacts' security codes change, because the code covers all of his device identities. That change is visible to users, so a server can't add a device unnoticed.

### Groups: sender keys

In `g7`, 12 members with 2 devices each, encrypting per device would mean 23 ciphertexts for every message. With **sender keys**, Alice's phone creates a sender key once and sends it to each of the other 23 devices over their pairwise sessions. After that it encrypts each message once with the sender key, and the server sends the same ciphertext to all 23 devices. WhatsApp uses this scheme for groups.

When Dan leaves, he still holds the sender keys he received. Every remaining member creates a new sender key and sends it pairwise to the remaining devices, so Dan can't read anything sent after he left. In a 1,000-member group with 2 devices each, one membership change triggers about 2,000 pairwise key messages from each member who sends next. That cost is one reason encrypted groups have a size cap and community channels usually aren't end-to-end encrypted.

### A new device

A new laptop has no keys for old messages, and the server has nothing it can decrypt. In WhatsApp, the phone encrypts a bundle of recent chats and transfers it to the newly linked device. Pigeon would do the same: history for a new device comes from another device of the same user.

---

## 15. Multiple regions

Devices connect to an edge in the nearest region. Each conversation has a **home region**, initially the region of the user who created it, and the shard that assigns its `seq` lives there. A conversation has one writer, so its order needs no coordination between regions.

When Alice, in Europe, and Bob, in the US, share `c42` homed in Europe, Bob's send crosses the Atlantic to be committed, which adds about 80 to 100 ms to his acknowledgement and stays within the 500 ms target. Each user's inbox and registry live in their own home region. The `MessageStored` event replicates to the US, where a fan-out worker appends to Bob's inbox and delivers to his edge.

If the European region fails, conversations homed there stop accepting sends until another region takes over their shards. With asynchronous replication, messages committed in the last second or so before the failure may not have reached the replica, and Pigeon has acknowledged them. Two options:

- Replicate each commit synchronously to a second, nearby region before acknowledging. No acknowledged message is lost; every send pays one extra inter-region round trip, about 10 to 20 ms between nearby regions.
- Replicate asynchronously and accept a small loss window on a region failure. Senders whose messages were lost don't see them in the log after failover, and their phones resend anything still unacknowledged.

The first matches the requirement that an acknowledged message is never lost. Presence and typing stay inside a region and cross regions only for watchers in another region. [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md) covers home regions and failover in general.

---

## 16. Failure modes

### Bob gets messages only after he opens the app

Check `sessions:bob`: an entry that points at an old edge or an old `conn_id` sends deliveries to a connection that no longer exists. Check push notification failures for his device. Check whether the edge's writes to his socket are failing silently.

The usual cause is a session entry left behind by a reconnect. The new edge must overwrite the entry with its own `conn_id`, and the old edge may delete it only if the `conn_id` still matches. The foreground sync from section 10 hides the problem from Bob once he opens the app, which is why it can go unnoticed.

### A message appears twice

Check whether the duplicates have different `seq` values. If they do, the server stored a retry as a new message: the phone generated a new `client_msg_id` on retry, or the check ran outside the transaction. If they have the same `seq`, the device didn't drop a repeated delivery; it is matching on a local id instead of `(conv_id, seq)`.

### Bob's phone and laptop show different orders

One of the clients sorts by `sent_at` or by arrival time. Phone clocks disagree by seconds, and retries reorder arrivals. Sort by `seq` everywhere and show `sent_at` only as a label.

### An edge holding 200K connections dies

200K devices reconnect. Without jitter they all retry within the same second and overload the other edges and the inbox. Clients wait a random delay before reconnecting, edges limit the rate at which they accept new connections, and each reconnect costs one inbox range read: 200K syncs spread over 30 seconds is about 7K a second. The dead edge's leases expire, and the 30-second wait before publishing "offline" keeps most of those users from showing as offline. No message is lost, because the edge held only connections.

<details><summary>Why is losing an edge cheap in this design?</summary>The edge holds connections, send queues and leases, and all of them are rebuilt by reconnecting. Messages live in the hot store and positions live in the inbox and on the device, so a reconnected device asks for everything after its cursor and gets exactly what it missed.</details>

### Delivery lags by seconds for everyone in one partition

Check Kafka consumer lag per partition. A bot or a very busy group sends hundreds of messages a second into one conversation, and every conversation whose key hashes to the same partition waits behind it. Rate-limit sends per conversation and per user ([Distributed Rate Limiter](01-distributed-rate-limiter.md)), and move conversations with sustained high rates to the channel tier.

### An announcement in a big community slows the whole community

The community process does the fan-out itself, or one relay holds too many sessions. Check CPU on the community process and relay queue depth. Move fan-out to relays, keep passive sessions on batched summaries, and store `@everyone` on the channel head instead of writing per-member entries.

### A removed member still sees new messages

Check whether fan-out uses the membership as of the message's `seq` or the membership at the moment the worker runs, and whether the member's edges still hold a channel subscription. Make membership changes log entries (section 8), so the rule is decided by position. In an encrypted group, check that remaining members rotated their sender keys.

### A user shows as online hours after their phone died

The edge renews leases for connections it hasn't heard from, for example because it renews every registered session on a timer instead of only those that answered a heartbeat. Renew a lease only after the device answers, and have watchers re-read presence when they subscribe.

---

## 17. Migration playbook (S1)

1. Launch on one database and a few WebSocket servers. Give every conversation a `last_seq` counter and store messages under `(conv_id, seq)` from day one; adding sequence numbers later means renumbering every stored conversation.
2. Separate edges from the message service, and add the outbox, Kafka and fan-out workers. Edges become replaceable.
3. Add the session registry and push notifications for devices without a connection.
4. Add the inbox. New clients sync by inbox cursor while old clients keep asking per conversation. Compare what both paths return for a sample of users, then retire the per-conversation path.
5. Shard the hot store by `conv_id` and add the archive. Move conversations shard by shard; each move pauses sends to that conversation for a moment, and clients retry with the same `client_msg_id`.
6. Add the channel tier for communities, with relays and channel heads. DMs and groups don't change.
7. Move presence to watchers only, with the 30-second offline wait.
8. Add end-to-end encryption for DMs and groups, behind a per-conversation flag, starting with new conversations on new clients. Search, previews and server-side spam checks stop working for those conversations, so ship their device-side replacements first.
9. Add regions. Assign home regions, then move each conversation's home by pausing its sends, waiting for the new region's replica to reach `last_seq`, and switching the owner.

The live tier is separate and can be built at any point, because it shares only the edges.

---

## 18. Staff-level tradeoffs

### Cost model (S2)

| Component | What drives its cost | At this note's numbers |
| --- | --- | --- |
| Edges | connections × memory per connection, plus heartbeats | about 1,400 servers for 200M connections; 6.7M heartbeats/s |
| Hot message store | sends/s and 30 days of messages | about 150 shards, 180 TB per copy |
| Archive | all history | about 2.2 PB a year per copy, 6.6 PB with 3 copies |
| Inbox | entries per message × 30 days | 1.4M appends/s at peak, 38 TB per copy |
| Fan-out and registry | deliveries/s | 2.1M deliveries and registry reads/s at peak |
| Presence | changes × watchers | 0.35M pushes/s, against 35M/s if pushed to every contact |
| Live tier | viewers × frame rate × frame size | 240 Gbit/s of egress for one 1M-viewer stream |

Most of the spend is the edge fleet and the archive. Four settings move it: memory per connection sets the number of edges; keeping all history or holding until delivery changes storage by orders of magnitude; the inbox window trades storage against how often devices need a full reset; and the push-tier size cap decides how many inbox writes a message can cause.

### Team boundaries (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| Edge | connections, heartbeats, send queues, draining | `connect`, `sync(after)`, `send`, `ack`; receives `deliver` |
| Message service | conversation logs, `seq` assignment, retries, outbox, archive | `send(conv, client_msg_id, body) → seq`, `history(conv, before, limit)` |
| Membership | members, roles, tiers | `join`, `leave` (each writes a log entry), `members(conv, at_seq)` |
| Fan-out and inbox | inbox store, delivery to edges, push requests | consumes `MessageStored`; `inbox(user, after)` |
| Presence | leases, watchers, counts | `subscribe(user)`, `unsubscribe(user)` |
| Communities | community processes, relays, channel heads | consumes channel-tier `MessageStored`; `heads(user)` |
| Live chat | origins, relays, write filters | separate service sharing only the edges |
| Keys (with encryption) | key directory, device lists | `prekeys(device)`, `devices(user)` |

The message service and membership own the source of truth; the rest own derived state or connections. The edge team can deploy without coordinating with anyone, because edges hold no data. Live chat is its own service because it has the opposite delivery promise, and keeping it apart stops a sampling change from affecting DMs.

### Consistency per store

| Store | Consistency | When it fails |
| --- | --- | --- |
| Hot message store | linearizable per conversation through the shard's primary | Sends to that shard's conversations fail; devices keep showing what they have. |
| Membership | strong, ordered with messages through log entries | Joins and leaves fail; sends check the last known membership. |
| Inbox | per-user order; may lag the log by the fan-out delay | Devices sync late; the conversation log is still complete. |
| Session registry | leases, eventually correct | Live delivery misses; sync and push notifications cover it. |
| Presence | eventual, up to a lease plus the wait | Stale online status for up to two minutes. |
| Read state and receipts | monotonic, may lag | Ticks and badges update late. |
| Live tier | best effort | Messages dropped; the stream keeps going. |

Order and durability are strict only in the conversation log and membership. Everything else may lag, because a device that falls behind catches up from the log.

---

## 19. Canonical prompts

- Design WhatsApp: DMs and groups, end-to-end encryption, several devices per user, unreliable mobile networks, server holds messages only until delivery.
- Design Facebook Messenger as it was before end-to-end encryption became the default in 2023: the server keeps history, so search and spam filtering run server-side.
- Design Slack: workspaces and channels, full history, search, the channel tier for large workspaces. Slack's channel servers map channels to hosts by consistent hashing.
- Design Discord: communities with millions of members, active and passive sessions, relays, and a separate voice service.
- Design live chat for Twitch or YouTube Live: the live tier with sampling and write filters.
- Design presence or typing indicators: section 13 alone, with the watcher subscription and lease.

---

## 20. Drill questions

1. Trace message 105 from Alice's phone to Bob's phone and to Bob's sleeping laptop. Where is its order decided, and when is it durable?
<details><summary>Answer</summary>The message service's transaction on c42's shard increments last_seq to 105 and commits the message and an outbox row together. The order and durability are both settled at that commit, before any device hears of it. The outbox relay publishes MessageStored to Kafka; a fan-out worker appends inbox entries for Alice and Bob, looks up their sessions, and delivers to Bob's phone through edge 1. The laptop has no session, so it gets a push notification and later syncs from its inbox cursor.</details>

2. Bob's phone moves from Wi-Fi to cellular while 105 is being delivered. What does he receive, and why is nothing lost or shown twice?
<details><summary>Answer</summary>The write to the old connection may or may not have reached the phone. The phone reconnects, registers its new session, and syncs after its saved cursor. If it had applied 105, the cursor is past 8813 and nothing repeats; if it had not, the sync returns 8813. A delivery that arrives twice is dropped because the phone already holds c42:105.</details>

3. Why keep a per-user inbox when the conversation logs already hold everything?
<details><summary>Answer</summary>Without it, a reconnecting device asks each of its conversations whether anything changed: 300 reads per reconnect, about 117M reads a second at 390K reconnects a second. The inbox answers "what is new for this user after position N" with one range read, and it carries read-state changes and receipts as well.</details>

4. Alice's phone retries a send after a timeout. How does Pigeon avoid storing the message twice?
<details><summary>Answer</summary>The phone sends the same client_msg_id on every attempt. Inside the transaction, after taking the conversation row's lock, the message service looks for an existing row with that conversation, device and client_msg_id. If it finds one, it rolls back and returns the stored seq. A unique index backs the check up.</details>

5. Bob's tablet reconnects after six weeks. What happens?
<details><summary>Answer</summary>Its cursor is older than the 30-day inbox window, so sync returns reset. The tablet loads the conversation list with each conversation's last_seq and Bob's read positions, plus the newest page of the conversations it shows, and sets its cursor to the current inbox head. Older history loads on scroll from the hot store or the archive.</details>

6. A message is posted in #general of a 2M-member community. How many writes happen, and why not 2M?
<details><summary>Answer</summary>One log entry, one channel head update, and one socket write per active session, about 20K, sent through about 14 relays. Passive sessions get a batched unread summary. Members who open the community later compare channel heads with their read positions and read the channel log. Writing an inbox entry per member would be 40M writes a second at 20 messages a second, about 30 times the whole inbox tier.</details>

7. nova's stream hits 5,000 chat messages a second with 1M viewers. Trace the fan-out. Why is dropping messages correct here and a bug in WhatsApp?
<details><summary>Answer</summary>Write filters cut what enters the room. The origin groups messages into 100 ms frames of at most 20 and sends each frame to 10 relays, which send to 100 edges, which write the same bytes to 10K viewers each. A full viewer queue drops its oldest frame. Nobody can read 5,000 lines a second, so sampling loses nothing a viewer would have read. A WhatsApp message is addressed to specific people who expect to read every one, so dropping it loses something a person needed.</details>

8. Why is "online" a lease and not a stored boolean?
<details><summary>Answer</summary>A boolean needs someone to set it to false. When an edge crashes, no code runs to do that, and the user stays online forever. A lease expires on its own if the edge stops renewing it, so a crash turns into "offline" within the lease time plus the 30-second wait.</details>

9. Alice has 300 contacts. What do you push when she goes offline?
<details><summary>Answer</summary>Only to watchers, the devices whose screens show Alice right now, typically two or three. Everyone else reads her status when a screen that shows her opens. Pushing to all contacts would be 35M pushes a second across the fleet against about 0.35M.</details>

10. Design group messaging for g7 under end-to-end encryption. Why not encrypt per device, and what happens when Dan leaves?
<details><summary>Answer</summary>Per device would mean 23 encryptions and 23 ciphertexts for every message. With sender keys, each sender sends its sender key once to the other 23 devices over pairwise sessions, then encrypts each message once, and the server fans out one ciphertext. When Dan leaves, every remaining member creates a new sender key and sends it pairwise again, so Dan can't read later messages.</details>

11. Bob reads c42 on his phone. How does his laptop clear the badge, and how does Alice get a read receipt?
<details><summary>Answer</summary>The phone sends read(c42, through=105). Pigeon raises Bob's read_through, appends read_state(c42, 105) to Bob's inbox, which the laptop receives live or on sync, and, if Bob allows read receipts, appends a receipt entry to Alice's inbox. One position covers every message up to 105.</details>

12. Traffic grows 10 times. What breaks first?
<details><summary>Answer</summary>The edge fleet and the archive grow linearly and are planned for. The first thing to break is usually the largest conversations: a few groups and channels hit the per-conversation send limit and the hottest Kafka partitions, and big communities overload their community process. Watch per-conversation send rates and partition lag, and move conversations to the channel tier before they hit the limit.</details>

### Mistakes that cost points

- Delivering only through sockets, with nothing for offline devices.
- Ordering messages by timestamp or arrival time.
- Retries without an idempotency key.
- Notifying devices before the message is committed.
- One cursor per conversation for sync, instead of one per device.
- Writing an inbox entry per member in a community of millions.
- Pushing every presence change to every contact.
- Durable, acknowledged delivery for a 1M-viewer live chat.
- Encrypting group messages per device instead of using sender keys.

---

## 21. Quick reference

The 90-second answer: each conversation has an ordered log, and a transaction on the conversation's shard gives every message the next `seq` and commits it with an outbox row before any device hears of it. A fan-out worker appends a pointer to each member's inbox and pushes the message to their online devices through the session registry, or asks for a push notification. Each device saves an inbox cursor and, after any disconnect, syncs everything after it in one range read; it sorts each conversation by `seq` and drops copies. A receipt is a position that covers every message up to it. Communities skip the inbox and push only to active sessions through relays; live-stream chat samples into frames and drops for slow viewers. Presence is a lease, pushed only to watchers.

| Item | Value |
| --- | --- |
| Messages | 230K/s average, 700K/s peak |
| Connections | 200M at peak, 200K per edge, about 1,400 edges |
| Heartbeats | 6.7M/s, about 10 times peak messages |
| Deliveries | 2.1M/s at peak |
| Reconnects | about 390K/s |
| Storage | 6 TB a day per copy; 30-day hot window of 180 TB |
| Inbox | 1.4M appends/s at peak, 30-day window |
| Push tier cap | 1,000 members |
| Per-conversation send limit | about 500/s |
| Presence | 90 s lease, 30 s offline wait, push to watchers only |
| Live tier | 100 ms frames, at most 20 messages, 8-frame viewer queue |

The order to present in 45 minutes:

1. Ask about history, the largest conversation, encryption and devices per user.
2. Size connections first, then messages.
3. Draw the send path and walk message 105 through it.
4. Walk a reconnect with the inbox cursor.
5. Add the channel and live tiers when the interviewer grows the room.
6. Cover presence, receipts and failures, then the staff signals.

---

## 22. Related notes and references

- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): one connection's lifecycle, subscribe-then-replay, heartbeats, edge sizing and draining.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md), [Kafka Consumer Groups and Offsets](../14-kafka/03-consumer-groups-and-offsets.md), and [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): Kafka partitions, consumer lag, the outbox and idempotent consumers.
- [Read-Heavy Feeds](02-read-heavy-feeds.md): the same push or pull choice for followers instead of members.
- [Notification System](10-notification-system.md): push notifications for devices without a connection.
- [Distributed Rate Limiter](01-distributed-rate-limiter.md): per-user and per-conversation send limits.
- [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): home regions and failover.
- Meta Engineering, [Building Mobile-First Infrastructure for Messenger](https://engineering.fb.com/2014/10/09/production-engineering/building-mobile-first-infrastructure-for-messenger/) (2014): Iris, the per-user ordered queue with a pointer per consumer, and snapshot-plus-delta sync.
- Meta Engineering, [How WhatsApp enables multi-device capability](https://engineering.fb.com/2021/07/14/security/whatsapp-multi-device/) (2021): client fan-out, per-device identity keys, history transfer to a new device, sender keys for groups.
- WhatsApp, [Privacy Policy](https://www.whatsapp.com/legal/privacy-policy): delivered messages deleted, undelivered kept up to 30 days.
- WhatsApp, [1 million is so 2011](https://blog.whatsapp.com/1-million-is-so-2011) (2012): over 2 million connections on one server.
- Discord, [Maxjourney: Pushing Discord's Limits with a Million+ Online Users in a Single Server](https://discord.com/blog/maxjourney-pushing-discords-limits-with-a-million-plus-online-users-in-a-single-server) (2023): guild processes, passive sessions, relays of up to 15,000 sessions.
- Discord, [How Discord Stores Trillions of Messages](https://discord.com/blog/how-discord-stores-trillions-of-messages) (2023): channel and time-bucket partitions, the move to ScyllaDB, request coalescing.
- Slack Engineering, [Real-time Messaging](https://slack.engineering/real-time-messaging/) (2023): channel servers on a consistent-hash ring, gateway servers, presence for visible users only.
- Slack Engineering, [Scaling Datastores at Slack with Vitess](https://slack.engineering/scaling-datastores-at-slack-with-vitess/) (2020): moving message data to shards keyed by channel.
