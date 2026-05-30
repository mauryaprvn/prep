# Chat Application LLD

## Interview Positioning

"Design a chat application" sounds like a UI problem — a list of bubbles and a
send button. A staff-level interviewer is testing whether you can model a
**real-time, multi-party, multi-device messaging engine** correctly. The note
deliberately stays at LLD altitude: the in-process domain model, interfaces,
the message lifecycle state machine, ordering algorithm, and concurrency
ownership. (Sharding the connection tier across 10k boxes, choosing Cassandra
vs. HBase for the message store, and global presence are HLD concerns — flagged
where they touch the model, but not the focus.)

The interviewer is probing five orthogonal axes at once:

- **Ordering under concurrency.** Two participants typing "at the same time"
  must converge on one agreed order for *everyone*. Wall-clock timestamps are a
  trap: clocks skew, two messages share a millisecond, and the sender's clock is
  not the receiver's. The right model is a **server-assigned, per-conversation
  monotonic sequence number** — total order within a conversation, assigned by a
  single writer.
- **The delivery state machine.** A message is not "sent or not". It walks
  `Sending → Sent → Delivered → Read`, with `Failed` off to the side. The
  WhatsApp single-tick / double-tick / blue-tick UX is a direct rendering of
  this FSM, and in a group it is an *aggregate* over N recipients across M
  devices. Getting the receipt model wrong (per-device instead of per-user,
  mutating the message row instead of a separate cursor) is the most common
  shallow answer.
- **Connection and session ownership.** Chat needs long-lived connections
  (WebSocket / XMPP / MQTT), a thread-safe `userID → {sessions}` registry, and
  correct multi-device fan-out. Reconnect-with-replay is where most designs
  silently drop or duplicate messages.
- **Fan-out and the offline problem.** Pushing a message to a participant who
  is offline, on three devices, two of which are stale, is the core difficulty.
  The choice between fan-out-on-write (per-recipient inbox copies) and
  fan-out-on-read (one log + cursors) is the load-bearing decision.
- **Ephemeral vs. durable signals.** Typing indicators and presence are
  fire-and-forget; messages and receipts are durable and ordered. Modeling them
  the same way (storing typing events, ACKing presence) is a tell that the
  candidate has not separated the two reliability regimes.

The staff-level signal is naming ownership precisely:

> **The conversation owns ordering (the seq counter and the log tail); each
> device owns two monotonic cursors (`deliveredSeq`, `readSeq`); the session
> registry owns the live connection set — and none of them block on each
> other.**

The shallow answer puts a `List<Message>` on a `User`, orders by `createdAt`,
pushes synchronously to every recipient inside the send call, and stores a
boolean `isRead` on the message. The rigorous answer makes ordering a structural
property of a single-writer conversation actor, decouples *accept* from
*deliver*, and proves no-duplicate / no-reorder by construction.

---

## What Are We Designing?

An in-process chat engine that supports:

- **1:1 (direct)** and **group** conversations.
- **Send / receive** of typed messages (text, image, file, system events).
- **Total ordering** of messages within a conversation, stable across all
  participants and devices.
- **Delivery and read receipts** (single tick → double tick → blue tick),
  correct across **multiple devices per user**.
- **Presence** (online / away / offline / last-seen) and **typing indicators**
  as ephemeral signals.
- **Offline delivery**: a message sent to an offline device is delivered on
  reconnect, exactly once from the user's perspective.
- **Group membership** changes (join / leave / add / remove) and roles
  (member / admin / owner), with membership ordered relative to messages.
- **Idempotent send**: a client retrying a send must not create a duplicate
  message.

Not in scope (HLD or product concerns): connection-tier sharding and load
balancing, the physical message store (Cassandra/HBase) and its replication,
global presence pub/sub across regions, push-notification provider integration
(APNs/FCM) beyond its interface boundary, end-to-end encryption internals (the
Signal Double Ratchet — we treat ciphertext as an opaque payload), media
upload/transcoding, and search.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| Single process or distributed cluster? | Single process means an in-memory session registry and `sync` primitives suffice; the conversation actor owns ordering. Distributed adds a per-conversation partition owner (consistent hashing + lease) and a durable shared log. |
| Is ordering required to be *total within a conversation*, or also *causal across conversations*? | Per-conversation total order → a single monotonic `SeqNo` per conversation. Cross-conversation causality → Lamport/vector clocks, far heavier. Almost always the former. |
| One device per user or many? | Multi-device makes receipts **per-user** (max over devices), forces per-device cursors and reconnect replay, and requires self-sync ("mark as read on my other devices"). |
| At-least-once or exactly-once delivery? | True exactly-once is impossible over an unreliable network. We choose **at-least-once transport + client-generated idempotency key** → effectively-once *display*. |
| Are read receipts mandatory or privacy-optional? | Optional read receipts make the `Read` state a per-user setting; the FSM still tracks `Delivered`, but `Read` is suppressed at emit time. |
| Group size cap? | Small groups (≤ ~256) → fan-out per member is fine. Large broadcast groups (10k+) → fan-out-on-read only, no per-member receipt aggregation (it would storm). |
| Are messages mutable (edit / delete)? | Edit/delete are *new ordered events* referencing the original `MessageID`, never in-place mutation — preserves the append-only log and ordering. |
| Is message history durable and replayable? | Yes → the conversation log is the source of truth and devices catch up by cursor. No → pure fan-out-on-write to ephemeral inboxes. |
| Transport: WebSocket, XMPP, or MQTT? | Affects the framing/adapter only. WebSocket is the browser-friendly default; XMPP ships presence/MUC/offline-storage built-in; MQTT is lightweight and flaky-network friendly (WhatsApp runs on MQTT). We model `Transport` as an interface; the production impl is WebSocket, tests use an in-memory fake. |

**Assumptions for this design:** single process; ordering is **total within a
conversation** via a server-assigned `SeqNo`; **multi-device** per user;
**at-least-once + client idempotency key** (effectively-once display); read
receipts on but suppressible per user; groups up to a few hundred with per-user
receipt aggregation; edits/deletes are ordered events; the conversation log is
**durable and replayable**; transport is WebSocket behind a `Transport`
interface.

---

## How We Derive the Entities

Start from the problem-domain nouns and filter aggressively. The filter step is
where staff-level modeling shows: collapsing "tick" into a *receipt cursor*, or
"typing" into an *ephemeral signal that is never stored*, signals that we model
software intent, not surface vocabulary.

**Step 1 — Nouns from the problem statement:**

> user, contact, message, text, image, attachment, chat, conversation, group,
> direct message, participant, member, admin, sequence, timestamp, tick,
> delivery receipt, read receipt, presence, online, last-seen, typing
> indicator, device, session, connection, inbox, notification, heartbeat.

**Step 2 — Filter the nouns.**

| Noun | Keep? | Reason |
|---|---:|---|
| User | Yes | Identity: id, display name, devices, presence-policy. The principal. |
| Contact | Collapsed | A relationship/edge between users; a query view, not a chat entity. |
| Message | Yes (immutable value) | The unit of content. Immutable once sequenced; edits are new events. |
| Attachment | Yes (value) | Media reference (url, kind, size) carried by a message. No lifecycle of its own here. |
| Conversation | Yes (aggregate root + **Mediator**) | Owns participants, the ordered log, and the seq counter. 1:1 and group are subtypes. The transaction/ordering boundary. |
| Group / DirectChat | Collapsed into `Conversation.Type` | Same aggregate; type changes membership rules, not structure. |
| Participant / Member | Yes (value) | Pairs `UserID` with role + per-conversation cursors. No life without the conversation. |
| Admin / Owner | Enum on Member (`Role`) | A role, not a type. |
| Sequence number | Yes (primitive) | The ordering key. Owned by the conversation. |
| Timestamp | Field on Message | Display only; never the ordering key. |
| Tick / delivery receipt / read receipt | Yes (`Receipt` value + cursors) | A receipt advances a per-device cursor; ticks are a *rendering* of aggregated cursors. Not a row mutation. |
| Presence / online / last-seen | Yes (`PresenceState`, ephemeral) | Volatile signal with TTL, not durable like a message. |
| Typing indicator | Yes (`TypingEvent`, ephemeral) | Fire-and-forget broadcast; never stored, never ACKed. |
| Device | Yes | A user's endpoint; owns its own cursors. Multi-device fan-out unit. |
| Session / Connection | Yes | A live transport binding for one device. Has a lifecycle (connect→auth→heartbeat→close). |
| Inbox / mailbox | Operation, not entity | The "inbox" is `ReadSince(convID, cursor)` over the log — a query, not a stored copy. |
| Notification | Adapter | Offline push is a pluggable `PushNotifier` channel. |
| Heartbeat | Event | A keepalive frame that resets a liveness timer. Not an entity. |

**Step 3 — One responsibility per surviving entity:**

```text
ChatService        -> entry point: route inbound frames to the right conversation actor
Conversation       -> MEDIATOR + aggregate: ordering (seq), append-only log,
                      membership, fan-out. Sole writer of its own state.
SessionRegistry    -> thread-safe userID -> {Session} map; multi-device lookup
Session            -> one live device connection; owns an outbound frame buffer
                      and a liveness/heartbeat timer
MessageLog         -> append-only, ordered-by-seq store of a conversation's messages
CursorStore        -> per-(conversation, device) deliveredSeq/readSeq cursors
PresenceTracker    -> ephemeral userID -> PresenceState with TTL; observer source
PushNotifier       -> deliver to offline devices via APNs/FCM (interface boundary)
Clock              -> single source of "now"; injectable for tests
User               -> identity, devices, presence/read-receipt policy
Message            -> immutable: id, convID, seq, sender, type, body, attachments, ts
Member             -> (UserID, Role, joinedAtSeq) value on a conversation
Receipt            -> (convID, userID, deviceID, kind, upToSeq, at) value
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
|---|---|---|
| **Mediator** | `Conversation` | The canonical GoF example *is* a chat room. Participants never message each other directly — they send to the conversation, which encapsulates routing, ordering, and membership. This collapses an N×N coupling between sessions into N→1 + 1→N through one coordinator. |
| **State** | `MessageStatus` lifecycle | `Sending → Sent → Delivered → Read` (+ `Failed`) is a finite state machine with guarded transitions. Modeling it as a `State` removes a thicket of boolean flags (`isSent`, `isDelivered`, `isRead`) that can encode impossible states. |
| **Observer** | `PresenceTracker`, delivery/typing fan-out | Multiple sessions subscribe to presence and message events for conversations they're in. The publisher does not know how many subscribers exist. Presence changes notify watchers without coupling. |
| **Command** | `SendMessage`, `Ack`, `MarkRead`, `Join`, `Leave`, `Typing` | Each inbound action is reified as an immutable command, enqueued to the conversation actor, and made idempotent by `ClientMessageID`. Retries replay the same command safely. |
| **Strategy** | `Transport`, `FanoutPolicy`, message rendering | Transport (WebSocket/XMPP/MQTT) and fan-out policy (per-member vs. read-only for huge groups) are swappable without touching the conversation logic. |
| **Factory** | `MessageFactory.New(type, ...)` | Producing the right `Message` subtype (text/image/system) from a typed request keeps construction logic out of the conversation. |
| **Repository** | `MessageLog`, `CursorStore` | Hides storage. Tests wire in-memory maps; production swaps a partitioned log store without touching the aggregate. |
| **Active Object / Actor** | per-`Conversation` goroutine + mailbox | Serializes all state mutation for one conversation onto a single goroutine. Ordering and seq assignment become race-free *by construction* — no lock around the counter. |

### SOLID in This Design

- **SRP.** Each type changes for exactly one reason. `Conversation` changes when
  ordering or membership rules change. `Session` changes when the transport
  framing changes. `CursorStore` changes when receipt storage changes. A new
  push provider never touches the conversation; a new message type never touches
  the cursor store.
- **OCP.** Adding a transport (MQTT) means one new `Transport` impl wired at the
  composition root — zero edits to `Conversation` or `ChatService`. Adding a
  message type means one `MessageFactory` case. Adding a fan-out policy for huge
  groups means one `FanoutPolicy` impl.
- **LSP.** Every `Transport` must satisfy: *(1) `Send` is non-blocking from the
  caller's perspective or returns `ErrBackpressure`; it must never block the
  conversation actor. (2) Frames delivered on one connection preserve the order
  in which `Send` was called.* Every `PushNotifier` must be idempotent on
  `(MessageID, DeviceID)`. Any impl violating these corrupts ordering or
  duplicates pushes.
- **ISP.** `MessageLog` is split into `LogReader` (`ReadSince`, `Tail`) and
  `LogWriter` (`Append`). The reconnect/replay path takes only `LogReader`; the
  send path takes both. The presence subsystem takes neither. This stops the
  read path from ever calling `Append`.
- **DIP.** `ChatService` and `Conversation` never construct a clock, transport,
  log, cursor store, or notifier. All are injected via interfaces at
  construction. The composition root is the single place that picks concretes.

---

## Core Types

### Primitives and Enums

```go
type (
    UserID          string
    DeviceID        string
    ConversationID  string
    MessageID       string // server-assigned, globally unique
    ClientMessageID string // client-generated UUID; idempotency key
    SeqNo           uint64 // per-conversation monotonic ordering key
)

type ConversationType uint8

const (
    ConvDirect ConversationType = iota // exactly 2 members
    ConvGroup                          // 2..N members, roles apply
)

type MessageType uint8

const (
    MsgText MessageType = iota
    MsgImage
    MsgFile
    MsgSystem // "Alice added Bob", "Carol left" — ordered with content
    MsgEdit   // references a prior MessageID
    MsgDelete // tombstone referencing a prior MessageID
)

// MessageStatus is the SENDER-SIDE aggregate view of one message's lifecycle.
type MessageStatus uint8

const (
    StatusSending   MessageStatus = iota // queued client-side, no server ack yet
    StatusSent                           // server accepted + sequenced (one tick)
    StatusDelivered                      // reached recipient device(s) (two ticks)
    StatusRead                           // recipient opened it (blue ticks)
    StatusFailed                         // permanent send failure
)

// ReceiptKind is the per-recipient signal that advances a cursor.
type ReceiptKind uint8

const (
    ReceiptDelivered ReceiptKind = iota
    ReceiptRead
)

type Role uint8

const (
    RoleMember Role = iota
    RoleAdmin
    RoleOwner
)

type PresenceState uint8

const (
    PresenceOffline PresenceState = iota
    PresenceOnline
    PresenceAway
)
```

### Value Types (immutable)

```go
// Message is immutable once the conversation actor assigns its SeqNo.
// Edits and deletes are NEW messages of type MsgEdit/MsgDelete that
// reference the original via Replaces.
type Message struct {
    ID         MessageID
    ConvID     ConversationID
    Seq        SeqNo           // 0 until sequenced; set exactly once by the actor
    SenderID   UserID
    ClientMsg  ClientMessageID // idempotency key for dedup
    Type       MessageType
    Body       []byte          // opaque (may be ciphertext)
    Attachments []Attachment
    Replaces   MessageID       // for MsgEdit / MsgDelete; empty otherwise
    CreatedAt  time.Time       // server receive time; DISPLAY ONLY, not ordering
}

type Attachment struct {
    ID   string
    Kind MessageType // Image / File
    URL  string
    Size int64
    Mime string
}

// Member is a participant value owned by the conversation.
type Member struct {
    UserID      UserID
    Role        Role
    JoinedAtSeq SeqNo // membership is ordered relative to messages
    MutedUntil  time.Time
}

// Receipt is the per-recipient signal flowing back from a device.
// upToSeq is monotonic: "I have <kind> everything through this seq."
type Receipt struct {
    ConvID   ConversationID
    UserID   UserID
    DeviceID DeviceID
    Kind     ReceiptKind
    UpToSeq  SeqNo
    At       time.Time
}

// Cursor is the per-(conversation, device) durable progress marker.
type Cursor struct {
    DeliveredSeq SeqNo
    ReadSeq      SeqNo
}

type TypingEvent struct { // ephemeral, never stored
    ConvID ConversationID
    UserID UserID
    Until  time.Time // auto-expire; no explicit "stopped typing" needed
}
```

### Interfaces

```go
// Clock is the sole source of "now". Production wires a wall clock; tests a fake.
type Clock interface{ Now() time.Time }

// Transport is the boundary to ONE device's live connection.
// Send must not block the caller; it returns ErrBackpressure if the
// per-session outbound buffer is full. Frame order per session is preserved.
type Transport interface {
    Send(frame Frame) error // ErrBackpressure | ErrClosed
    Close() error
}

// SessionRegistry maps users/devices to live sessions. Thread-safe; sharded.
// Called by the conversation actor during fan-out; written on connect/disconnect.
type SessionRegistry interface {
    Register(s *Session)
    Unregister(userID UserID, deviceID DeviceID)
    SessionsForUser(userID UserID) []*Session // 0..N (multi-device)
}

// LogReader is the read side of a conversation's append-only message log.
// Used by reconnect/replay and history queries; never by the send-accept path's writer role.
type LogReader interface {
    ReadSince(conv ConversationID, after SeqNo, limit int) ([]Message, error)
    Tail(conv ConversationID) (SeqNo, error)
}

// LogWriter is the write side. Append is called by exactly one actor per conversation.
type LogWriter interface {
    Append(m Message) error // m.Seq already assigned; returns ErrSeqConflict if violated
}

// CursorStore persists per-(conversation, device) progress.
type CursorStore interface {
    Get(conv ConversationID, dev DeviceID) (Cursor, error)
    Advance(conv ConversationID, dev DeviceID, c Cursor) error // monotonic max-merge
}

// PushNotifier delivers to offline devices. Idempotent on (MessageID, DeviceID).
type PushNotifier interface {
    Notify(dev DeviceID, m Message) error
}

// PresenceObserver is notified when a watched user's presence changes.
type PresenceObserver interface {
    OnPresence(userID UserID, state PresenceState, lastSeen time.Time)
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% ── Interfaces ─
    class Clock {
        <<interface>>
        +Now() time.Time
    }
    class Transport {
        <<interface>>
        +Send(f Frame) error
        +Close() error
    }
    class SessionRegistry {
        <<interface>>
        +Register(s Session) void
        +Unregister(u UserID, d DeviceID) void
        +SessionsForUser(u UserID) []Session
    }
    class LogReader {
        <<interface>>
        +ReadSince(c ConversationID, after SeqNo, n int) []Message
        +Tail(c ConversationID) SeqNo
    }
    class LogWriter {
        <<interface>>
        +Append(m Message) error
    }
    class CursorStore {
        <<interface>>
        +Get(c ConversationID, d DeviceID) Cursor
        +Advance(c ConversationID, d DeviceID, cur Cursor) error
    }
    class PushNotifier {
        <<interface>>
        +Notify(d DeviceID, m Message) error
    }

    %% ── Concrete classes ─
    class ChatService {
        -registry SessionRegistry
        -conversations map~ConversationID, Conversation~
        -clock Clock
        +Dispatch(f Frame) void
        +OpenSession(u UserID, d DeviceID, t Transport) Session
        -conversationFor(id ConversationID) Conversation
    }
    class Conversation {
        -id ConversationID
        -typ ConversationType
        -members map~UserID, Member~
        -seq SeqNo
        -mailbox chan~Command~
        -log LogWriter
        -reader LogReader
        -cursors CursorStore
        -registry SessionRegistry
        -push PushNotifier
        +Submit(cmd Command) void
        -run() void
        -handleSend(c SendCmd) void
        -handleReceipt(c ReceiptCmd) void
        -fanout(m Message) void
    }
    class Session {
        -userID UserID
        -deviceID DeviceID
        -transport Transport
        -outbound chan~Frame~
        -lastSeen time.Time
        +Deliver(f Frame) error
        -writeLoop() void
        -heartbeat() void
    }
    class ShardedRegistry {
        -shards []registryShard
        +Register(s Session) void
        +Unregister(u UserID, d DeviceID) void
        +SessionsForUser(u UserID) []Session
    }
    class InMemoryLog {
        -mu sync.RWMutex
        -byConv map~ConversationID, []Message~
        +Append(m Message) error
        +ReadSince(c ConversationID, a SeqNo, n int) []Message
        +Tail(c ConversationID) SeqNo
    }
    class PresenceTracker {
        -mu sync.RWMutex
        -state map~UserID, PresenceState~
        -observers map~UserID, []PresenceObserver~
        +Heartbeat(u UserID) void
        +Subscribe(watcher UserID, o PresenceObserver) void
    }

    %% ── Value / immutable types ─
    class Message {
        +ID MessageID
        +ConvID ConversationID
        +Seq SeqNo
        +SenderID UserID
        +ClientMsg ClientMessageID
        +Type MessageType
        +Body []byte
        +CreatedAt time.Time
    }
    class Member {
        +UserID UserID
        +Role Role
        +JoinedAtSeq SeqNo
    }
    class Receipt {
        +ConvID ConversationID
        +UserID UserID
        +DeviceID DeviceID
        +Kind ReceiptKind
        +UpToSeq SeqNo
    }
    class Cursor {
        +DeliveredSeq SeqNo
        +ReadSeq SeqNo
    }

    %% ── Realizations ─
    ShardedRegistry ..|> SessionRegistry
    InMemoryLog ..|> LogReader
    InMemoryLog ..|> LogWriter

    %% ── Aggregations / composition / dependencies ─
    ChatService o-- "1" SessionRegistry
    ChatService o-- "1" Clock
    ChatService *-- "*" Conversation
    Conversation o-- "1" LogWriter
    Conversation o-- "1" LogReader
    Conversation o-- "1" CursorStore
    Conversation o-- "1" SessionRegistry
    Conversation o-- "1" PushNotifier
    Conversation *-- "*" Member
    Session o-- "1" Transport
    SessionRegistry o-- "*" Session
    Conversation ..> Message
    Conversation ..> Receipt
    Conversation ..> Cursor
```

---

## Conceptual Foundations Needed Before Behavior

### Why a Per-Conversation Sequence Number (not timestamps, not a global clock)

![Timestamps cannot order a conversation](assets/chat-application/01-ordering-timestamp-vs-seq.svg)

Ordering is the operational core of chat. Three properties of the model are
load-bearing:

1. **Server-assigned, per-conversation, monotonic.** When a message is accepted,
   the conversation's single-writer actor does `seq++` and stamps the message.
   Because exactly one goroutine owns the counter, the assignment is race-free
   and the order is **total within the conversation**. Every participant, on
   every device, renders messages sorted by `Seq` and sees the identical thread.
2. **Timestamps are display-only.** Client clocks skew by seconds; two messages
   can share a millisecond; the sender's clock differs from the receiver's. If
   you sort by `CreatedAt` you get non-deterministic reordering (top panel of
   the SVG). `CreatedAt` is kept solely to render "sent at 10:04".
3. **Scope the order to the conversation, not the globe.** A *global* total
   order would need a single global counter (a bottleneck) or
   **Lamport/vector clocks** for causal order across conversations. Users never
   perceive cross-conversation order, so we pay only for per-conversation order
   — which a per-conversation actor gives for free.

**Where Lamport clocks fit (and why we don't need them here).** A Lamport clock
is a per-process counter `C`: bump `C = C+1` on each local/send event, attach
`C` to the message, and on receive set `C = max(C, C_msg) + 1`. It guarantees
`a → b ⇒ L(a) < L(b)` (happens-before implies lower stamp), giving a *partial*
order; ties between concurrent events are broken by `processId` for a total
order. We reject Lamport for the base case because a single conversation actor
already serializes events, so a plain counter suffices — Lamport is the right
tool only if the requirement grew to *causal ordering across* conversations.

**Real-world alternative: k-sorted Snowflake IDs.** Discord assigns each message
a 64-bit Snowflake `[42b ms-epoch][5b worker][5b process][12b per-ms seq]` and
uses it as the storage clustering key, so messages in a channel are stored
already ordered and are *roughly* time-sortable with same-millisecond ties
disambiguated by the 12-bit counter. A per-conversation `SeqNo` is the simpler
single-process equivalent; Snowflake is what you reach for when the sequencer
must be distributed without a single counter.

### What the Mediator Pattern Buys Us

The textbook GoF example of Mediator is a chat room, and it is not a
coincidence. Without a mediator, N sessions in a group each hold references to
the other N−1 and broadcast directly: an **N×N coupling** where membership
changes ripple everywhere and ordering is impossible (no single arbiter). The
`Conversation` mediator collapses this to **N→1 on send, 1→N on fan-out**:

- Senders call `Conversation.Submit(cmd)` and know nothing about recipients.
- The conversation is the *single arbiter* of order (it owns `seq`) and of
  membership (it owns `members`).
- Adding/removing a participant touches one map in one place.

### What an Actor (Single-Writer) Is and Why It Replaces Locks

An **actor** is a goroutine that owns private state and processes a serial
stream of messages from a mailbox (a channel). Three properties:

1. **No shared mutable state.** The conversation's `seq`, `log` tail, and
   `members` are touched by exactly one goroutine. There is no lock because
   there is no contention.
2. **Serial processing = a free total order.** Commands are handled one at a
   time in arrival order; that *is* the ordering algorithm.
3. **Backpressure, not blocking.** The mailbox is a bounded channel; a slow
   conversation pushes back on submitters instead of corrupting state.

The naive alternative — a global `sync.Mutex` around a shared message map —
serializes *all* conversations against each other and couples ordering to lock
acquisition order (which Go does not guarantee is FIFO). The actor confines
serialization to the one boundary that needs it: a single conversation.

### Fan-out: One Durable Log + Per-Device Cursors

![Hybrid fan-out with a log and cursors](assets/chat-application/02-fanout-log-and-cursors.svg)

The hard part of chat is not delivering to someone online — it is delivering to
someone offline on three devices. Two pure strategies and the hybrid we choose:

- **Fan-out-on-write (per-recipient inbox copy):** on send, write one copy into
  each recipient's mailbox. Great read latency, but for a 256-member group every
  message is 256 writes, and edits/deletes must touch 256 copies. Write
  amplification kills large groups.
- **Fan-out-on-read (pure):** store one copy in the conversation log; every
  client reads the log on demand. No write amplification, but a chatty client
  polls constantly and there is no push.
- **Hybrid (chosen):** the conversation log is the **single source of truth**
  (one copy per message). Online sessions get a **push** of the new message;
  offline devices catch up on reconnect by **pulling `ReadSince(deliveredSeq)`**.
  Each device carries `deliveredSeq` and `readSeq` cursors. This gives push
  latency for the online case, bounded write cost (one log append + N cheap
  pushes), and exactly-once catch-up for the offline case.

### Idempotency: Effectively-Once Display over At-Least-Once Transport

Exactly-once delivery over an unreliable network is impossible (the two-generals
problem). We get the user-visible equivalent with two cheap mechanisms:

- **Client idempotency key.** The client generates a `ClientMessageID` (UUID)
  *before* the first send and reuses it on every retry. The conversation actor
  keeps a recent-window set of seen keys; a duplicate maps to the already-
  assigned `(MessageID, Seq)` and is acked without re-appending.
- **Monotonic cursors.** Receipts and catch-up are idempotent because a cursor
  only ever moves forward (`max`-merge). Re-delivering seq 42 to a device whose
  `deliveredSeq` is already 43 is a no-op.

---

## External Inputs to the System

The chat engine has three external boundaries. Each is an interface so tests
substitute deterministic fakes.

| Boundary | Interface | Production impl | Test impl |
|---|---|---|---|
| Device connection | `Transport` | `WebSocketTransport` (gorilla/nhooyr) | `FakeTransport` (records frames into a slice) |
| Message storage | `LogReader/LogWriter`, `CursorStore` | partitioned log store (e.g. Kafka/Cassandra-backed) | `InMemoryLog`, `InMemoryCursors` |
| Offline push | `PushNotifier` | `APNsFCMNotifier` | `RecordingNotifier` |
| Wall clock | `Clock` | `realClock` | `fakeClock` with `Advance(d)` |

Inbound frames map to typed commands at the `ChatService` boundary:

| Wire frame | Command | Destination |
|---|---|---|
| `SEND` (convID, clientMsgId, type, body) | `SendCmd` | conversation actor |
| `ACK` (convID, upToSeq, deviceId) — delivered | `ReceiptCmd{Delivered}` | conversation actor |
| `READ` (convID, upToSeq, deviceId) | `ReceiptCmd{Read}` | conversation actor |
| `TYPING` (convID) | `TypingCmd` | conversation actor (ephemeral) |
| `JOIN`/`LEAVE`/`ADD`/`REMOVE` | membership commands | conversation actor |
| `PING`/`PONG` | heartbeat | session (resets liveness timer) |
| `SUBSCRIBE_PRESENCE` (userIds) | observer registration | `PresenceTracker` |

```go
type Frame struct {
    Op       Opcode
    ConvID   ConversationID
    DeviceID DeviceID
    Payload  []byte
}
```

Heartbeats and presence are **not** durable inputs: a missed `PONG` flips a
session to offline and emits a presence event; it is never logged.

---

## Core State Machine: Message Lifecycle

This is the sender-side aggregate view — what drives the tick UX.

```mermaid
stateDiagram-v2
    [*] --> Sending: client enqueues SendCmd
    Sending --> Sent: server accepts + assigns Seq\n/ ack one tick to sender
    Sending --> Failed: [retries exhausted / rejected]\n/ surface error, keep ClientMsgID for resend
    Sent --> Delivered: all required recipients' deliveredSeq >= this.Seq\n/ two ticks
    Delivered --> Read: all required recipients' readSeq >= this.Seq\n/ blue ticks
    Sent --> Delivered: (direct: the one recipient acks)
    Read --> [*]
    Failed --> Sending: client manual resend (same ClientMsgID)
```

Invariants on the FSM:

- **`Sending` is client-side only.** The server never persists a message in
  `Sending`; it is the optimistic local state before the server `ACK`.
- **Transitions are monotonic and forward-only** (except the explicit
  `Failed → Sending` manual resend). A message never goes `Read → Delivered`.
- **`Sent → Delivered → Read` are *aggregates* in a group.** For a direct chat,
  the single recipient drives them. For a group, the message is `Delivered` only
  when **every** required member's `deliveredSeq ≥ this.Seq`, and `Read` only
  when every member's `readSeq ≥ this.Seq`. This is computed on the fly from
  cursors, not stored as a per-message boolean.
- **Edit/Delete do not transition the original.** They are new ordered messages
  (`MsgEdit`/`MsgDelete`) that reference `Replaces`. The original message row is
  never mutated — the log stays append-only.

The three ticks map one-to-one onto a **3-hop ACK chain**, and the protocol
world keeps *delivered* and *read* deliberately separate:

| Tick | Transition | ACK hop | XMPP analogue |
|---|---|---|---|
| ✓ (one, grey) | `Sending → Sent` | server-ack: "stored + sequenced" | server stream ack |
| ✓✓ (two, grey) | `Sent → Delivered` | recipient *device* ack | XEP-0184 `<received/>` |
| ✓✓ (two, blue) | `Delivered → Read` | recipient *human* read | XEP-0333 `<displayed/>` |

The XEP-0184 / XEP-0333 split is the protocol-level proof that **delivered ≠
read**: a delivery receipt asserts the bytes reached a client; a chat marker
asserts a human displayed it. Conflating them is the classic shallow tell.

### Per-Recipient Receipt FSM (what feeds the aggregate)

```mermaid
stateDiagram-v2
    [*] --> Queued: message appended at Seq S
    Queued --> Delivered: device ACK upToSeq >= S\n/ Advance(deliveredSeq)
    Delivered --> Read: device READ upToSeq >= S\n/ Advance(readSeq), maybe emit Read receipt
    Queued --> Delivered: (offline device: ACK on reconnect replay)
```

The aggregate message status is `min` over recipients of their per-recipient
state — a message is only "Read by all" when the least-progressed required
member has read it.

---

## Sub-Component Lifecycle: Session / Connection

The session is the single most fault-prone surface in the design. The network
drops, devices sleep, radios flap, and a client may reconnect mid-stream having
missed messages. A bug here either **drops** a message (it was pushed while the
socket was dead) or **duplicates** it (replayed without a cursor). This deserves
its own state machine and walkthrough.

```mermaid
stateDiagram-v2
    [*] --> Connecting
    Connecting --> Authenticating: socket open
    Authenticating --> Active: [token valid]\n/ register in SessionRegistry, set presence Online
    Authenticating --> [*]: [invalid]\n/ close
    Active --> Active: PONG received\n/ reset liveness timer
    Active --> Active: deliver frame / push outbound
    Active --> Draining: graceful close (CLOSE frame)
    Active --> Zombie: liveness timer fires (missed PONGs)
    Zombie --> [*]: unregister, presence Offline, flush mailbox to log only
    Draining --> [*]: flush outbound, unregister, presence Offline
    [*] --> Resuming: reconnect with (deviceId, lastDeliveredSeq)
    Resuming --> Active: replay ReadSince(lastDeliveredSeq)\n/ re-register
```

**Normal connect + reconnect-with-replay walkthrough:**

```
[Connecting]      socket opens
[Authenticating]  validate token -> ok
[Active]          register session; presence Online; subscribe convs
                  ... receives pushes seq 41, 42; deliveredSeq -> 42
[Zombie]          radio drops; 3 PONGs missed -> liveness timer fires
                  unregister; presence Offline. (seq 43 is appended to log
                  while offline but NOT pushed to this dead session)
                  --- 30s later ---
[Resuming]        client reconnects with (deviceId, lastDeliveredSeq=42)
                  replay = ReadSince(conv, after=42) -> [43]
                  push 43; deliveredSeq -> 43; ACK upToSeq=43
[Active]          fully caught up, zero duplicates, zero drops
```

The **cursor is what makes reconnect exactly-once**. The client tells the server
"I have through 42"; the server replays strictly after 42. If the client had
*also* received 43 before the drop but not ACKed it, it replays 43 again — and
the client dedups on `MessageID` (or simply overwrites by `Seq`, which is
idempotent because messages are immutable). Either way the user sees 43 once.

**Outbound buffering (the per-session write loop):**

```
Conversation.fanout(m)
      │  Session.Deliver(frame)  (non-blocking)
      ▼
  [outbound chan, cap=256]  ── full? ── ErrBackpressure
      │                                    │
      ▼                                    ▼
  writeLoop() ──► Transport.Send       mark session slow;
   (sole writer of the socket)         rely on cursor + push-notif catch-up
```

Configurable knobs:

| Knob | Default | Too low | Too high |
|---|---|---|---|
| Heartbeat interval | 30s | Battery/Bandwidth drain; false offline | Slow dead-peer detection; stale presence |
| Missed-PONG threshold | 3 | Flaps offline on one lost packet | Dead sockets linger, push to nowhere |
| Outbound buffer cap | 256 frames | Slow client drops to backpressure too eagerly | Memory blowup hoarding frames for a dead client |
| Replay batch limit | 500 | Many round-trips to catch up | Large reconnect spike, head-of-line latency |

How the session's state appears to the conversation: the actor never inspects
session internals. It asks the `SessionRegistry` for live sessions during
fan-out; an absent session simply means "offline → rely on cursor + push". The
registry, not the conversation, owns liveness.

---

## Why Not a Simple/Naive Approach?

### Naive: order messages by `createdAt` timestamp

```text
render(conv): sort messages by m.CreatedAt
```

Two clients send near-simultaneously; client clocks skew by 400ms.

```
Alice "Hi!"  ts=10:00:00.500 (her clock runs fast)
Bob   "Hey!" ts=10:00:00.200 (his clock is correct)
sorted by ts -> Bob then Alice   <-- WRONG, Alice sent first
```

Worse, the order is **non-deterministic across devices** if each renders with
its own received-time. There is no single agreed thread. (See SVG 01.)

### Naive: broadcast to all connected clients

```text
Send(m): for each session in ALL_SESSIONS: session.push(m)
```

O(total connections) per message, leaks messages to non-participants (privacy
breach), and still has no ordering arbiter. Conversation routing is mandatory.

### Naive: push synchronously to every recipient inside the send call

```text
Send(m):
  for each recipient r:
    deliverSync(r, m)   // blocks on the slowest device's socket
  ack(sender)
```

The sender's "message sent" latency becomes the **max** over all recipients'
network latency. One sleeping phone with a full TCP window stalls the whole
group. Delivery must be decoupled from acceptance.

### Naive: store `isRead bool` on the message; one row per recipient copy

For a 256-member group, every send is 256 inserts and every read flips 256
booleans. Edits/deletes must rewrite 256 rows. And `isRead` cannot represent
"read on phone, not yet on laptop". The cursor model (one log + per-device
monotonic markers) replaces O(members) per-message state with O(devices)
per-conversation state.

---

## Chosen Algorithm — Visualised

The engine has two cooperating algorithms: **sequencing + fan-out** (forward
path) and **receipt aggregation** (backward path).

### Sequencing + fan-out (forward)

```
Client SEND (clientMsgId=c7) ─► Conversation actor (single writer)
   1. dedup: seen[c7]? -> if yes, re-ack existing (Seq=42); STOP
   2. seq := ++conv.seq            (42 -> 43)
   3. m := Message{Seq:43, ...}; log.Append(m)
   4. ack sender: SENT upToSeq=43  (one tick)
   5. fanout(m):
        for each member u != sender:
           sessions := registry.SessionsForUser(u)
           if sessions empty:  push-notif (offline); cursor stays
           for each online session: session.Deliver(frame(m))
```

Step 2 is the whole ordering story: a single goroutine increments, so seq is
strictly monotonic with no lock. Step 5 never blocks (Deliver is non-blocking;
offline → notifier).

### Receipt aggregation (backward) — group of 3

```
members (excluding sender Alice): Bob, Carol
message seq = 43

event: Bob/phone  ACK delivered upToSeq=43  -> cursor[Bob,phone].delivered=43
event: Carol/tab  ACK delivered upToSeq=43  -> cursor[Carol,tab].delivered=43
   aggregate delivered = min over members of (max over their devices)
                       = min(43, 43) = 43  -> message 43 is DELIVERED (two ticks)

event: Bob reads on phone  READ upToSeq=43  -> userReadSeq[Bob] 41->43
event: Carol reads on tab  READ upToSeq=43  -> userReadSeq[Carol] 40->43
   aggregate read = min(43, 43) = 43        -> message 43 is READ (blue ticks)
```

The aggregate is `min` over **required members** of the `max` over each member's
**devices**. The `max`-over-devices is why a read on *any* of Bob's devices
counts; the `min`-over-members is why the group only goes blue when the
last person reads.

### Multi-device read receipt — emit once per user

![Read receipt is per-user not per-device](assets/chat-application/03-multidevice-read-receipt.svg)

When Bob reads on his phone, his **user** `readSeq` advances 41→43. A `Read`
receipt to Alice fires on the *user* cursor transition, deduped by
`(convID, userID, upToSeq)` — so Bob's idle laptop does not emit a second
receipt. The laptop later receives a *self-sync* "you read up to 43 elsewhere"
so its UI clears the unread badge, but that self-sync produces **no** outbound
receipt to Alice.

---

## Chosen Algorithm — Code

The conversation actor run loop — the heart of the design:

```go
type Conversation struct {
    id      ConversationID
    typ     ConversationType
    members map[UserID]Member
    seq     SeqNo // sole writer: this goroutine
    seen    *dedupWindow // recent ClientMessageID -> assigned (MessageID, Seq)
    cursors CursorStore
    log     LogWriter
    reader  LogReader
    registry SessionRegistry
    push    PushNotifier
    clock   Clock
    mailbox chan Command
}

// run is the single goroutine that owns all mutable conversation state.
// Because every mutation happens here, seq assignment needs no lock.
func (c *Conversation) run() {
    for cmd := range c.mailbox {
        switch cmd := cmd.(type) {
        case SendCmd:
            c.handleSend(cmd)
        case ReceiptCmd:
            c.handleReceipt(cmd)
        case JoinCmd:
            c.handleJoin(cmd)
        case LeaveCmd:
            c.handleLeave(cmd)
        case TypingCmd:
            c.handleTyping(cmd) // ephemeral: fan-out, never logged
        case ReplayCmd:
            c.handleReplay(cmd) // reconnect catch-up
        }
    }
}

func (c *Conversation) handleSend(cmd SendCmd) {
    // (1) idempotency: a retried send maps to the already-assigned message.
    if prev, ok := c.seen.lookup(cmd.ClientMsg); ok {
        c.ackSender(cmd.SenderID, cmd.DeviceID, prev.Seq) // re-ack, no new row
        return
    }

    // (2) ordering: single-writer increment — race-free, lock-free.
    c.seq++
    m := Message{
        ID:        newMessageID(),
        ConvID:    c.id,
        Seq:       c.seq,
        SenderID:  cmd.SenderID,
        ClientMsg: cmd.ClientMsg,
        Type:      cmd.Type,
        Body:      cmd.Body,
        CreatedAt: c.clock.Now(), // display only
    }

    // (3) durability before delivery: append to the log (source of truth).
    if err := c.log.Append(m); err != nil {
        c.failSender(cmd.SenderID, cmd.DeviceID, cmd.ClientMsg, err)
        c.seq-- // roll back the counter; nothing was delivered
        return
    }
    c.seen.record(cmd.ClientMsg, m.ID, m.Seq)

    // (4) ack the sender: one tick. Sender's own deliveredSeq advances too.
    c.ackSender(cmd.SenderID, cmd.DeviceID, m.Seq)

    // (5) fan-out: non-blocking. Offline -> push notifier, cursor untouched.
    c.fanout(m)
}

func (c *Conversation) fanout(m Message) {
    for uid := range c.members {
        if uid == m.SenderID {
            continue
        }
        sessions := c.registry.SessionsForUser(uid)
        if len(sessions) == 0 {
            _ = c.push.Notify(deviceless(uid), m) // wake the app; cursor catches up later
            continue
        }
        frame := encode(m)
        for _, s := range sessions {
            if err := s.Deliver(frame); err != nil {
                // ErrBackpressure: slow client. Do NOT block the actor.
                // The device's cursor lags; it replays on next interaction.
            }
        }
    }
}
```

Receipt handling with monotonic cursors and once-per-user emit:

```go
func (c *Conversation) handleReceipt(cmd ReceiptCmd) {
    cur, _ := c.cursors.Get(c.id, cmd.DeviceID)

    switch cmd.Kind {
    case ReceiptDelivered:
        if cmd.UpToSeq <= cur.DeliveredSeq {
            return // idempotent: already counted
        }
        cur.DeliveredSeq = cmd.UpToSeq

    case ReceiptRead:
        if cmd.UpToSeq <= cur.ReadSeq {
            return
        }
        cur.ReadSeq = cmd.UpToSeq
        cur.DeliveredSeq = maxSeq(cur.DeliveredSeq, cmd.UpToSeq) // read implies delivered
    }
    c.cursors.Advance(c.id, cmd.DeviceID, cur) // monotonic max-merge

    // Recompute the USER's aggregate cursor (max over their devices) and only
    // emit a receipt to the sender if the user-level cursor advanced.
    before := c.userReadSeq(cmd.UserID) // cached pre-update value
    after := c.recomputeUserReadSeq(cmd.UserID)
    if cmd.Kind == ReceiptRead && after > before && c.readReceiptsEnabled(cmd.UserID) {
        c.emitReadToSenders(cmd.UserID, after) // deduped by (conv,user,upToSeq)
    }
}
```

Reconnect replay — the exactly-once catch-up:

```go
func (c *Conversation) handleReplay(cmd ReplayCmd) {
    cur, _ := c.cursors.Get(c.id, cmd.DeviceID)
    msgs, _ := c.reader.ReadSince(c.id, cur.DeliveredSeq, replayBatchLimit)
    s := c.registry.session(cmd.UserID, cmd.DeviceID)
    for _, m := range msgs {
        _ = s.Deliver(encode(m)) // client dedups by Seq; immutable -> idempotent
    }
    // deliveredSeq advances only when the device ACKs, not on send —
    // so a drop mid-replay simply replays again next time.
}
```

The single most important line is `c.seq++` inside `handleSend`: it is the
entire ordering guarantee, and it is correct *only* because exactly one
goroutine ever runs `handleSend` for this conversation.

---

## Communication Protocol

Two cross-goroutine boundaries dominate: caller→conversation and
conversation→session.

### 1. Inbound: frame → conversation mailbox

```go
type Command interface{ conv() ConversationID }

type SendCmd struct {
    SenderID  UserID
    DeviceID  DeviceID
    ClientMsg ClientMessageID
    Type      MessageType
    Body      []byte
    ConvID    ConversationID
}

const convMailboxCap = 1024 // absorbs bursts without blocking the dispatcher

func (c *Conversation) Submit(cmd Command) error {
    select {
    case c.mailbox <- cmd:
        return nil
    default:
        return ErrConversationOverloaded // backpressure to the caller, not a stall
    }
}
```

The send is **non-blocking with explicit backpressure**. A stalled conversation
must not wedge the I/O goroutine reading frames off sockets; the dispatcher
surfaces `ErrConversationOverloaded` to the client (which retries with the same
`ClientMessageID`, so no duplication). The mailbox capacity (1024) is sized to
absorb a typing burst without rejecting; beyond that, shedding load is safer
than unbounded memory growth.

### 2. Outbound: conversation → session write loop

```go
type Session struct {
    userID   UserID
    deviceID DeviceID
    transport Transport
    outbound chan Frame // cap=256; sole consumer is writeLoop
}

func (s *Session) Deliver(f Frame) error {
    select {
    case s.outbound <- f:
        return nil
    default:
        return ErrBackpressure // slow client; conversation does NOT block
    }
}

func (s *Session) writeLoop() {
    for f := range s.outbound { // single writer of the socket
        if err := s.transport.Send(f); err != nil {
            s.markDead() // triggers Zombie -> unregister; cursor handles catch-up
            return
        }
    }
}
```

The conversation actor calls `Deliver` (a non-blocking channel send) and moves
on. The per-session `writeLoop` is the **sole writer** of that socket,
preserving frame order on the wire (the `Transport` LSP contract). A slow or
dead client never blocks the conversation; it falls back to cursor-based replay.

**Why not a shared mutex over a global message map?** Quantified: with 50k
active conversations and, say, 5k messages/sec, a single mutex serializes every
unrelated conversation against every other. Lock acquisition order in Go is not
FIFO, so it would not even preserve per-conversation order reliably. The actor
confines serialization to the one boundary that needs it — a single conversation
— giving 50k-way parallelism bounded by conversation count, which is the true
ordering boundary.

---

## Notification / Output Flow

```
Conversation.handleSend
   │
   ├── log.Append (durable; source of truth)            [accept]
   │
   ├── ackSender -> SENT (one tick)                      [sender feedback]
   │
   └── fanout(m)                                         [deliver]
         │
         ├── online session ──► Session.Deliver ──► outbound chan ──► writeLoop ──► socket
         │                                                                │
         │                                          (device ACK) ◄────────┘
         │                                                │
         │                                                ▼
         │                                     ReceiptCmd{Delivered} -> two ticks
         │
         └── offline device ──► PushNotifier.Notify (APNs/FCM)
                                      │ (app wakes, reconnects)
                                      ▼
                                 ReplayCmd -> ReadSince(deliveredSeq)
```

Five rules govern this flow:

1. **Accept is decoupled from deliver.** The sender gets `SENT` the moment the
   log append is durable, never waiting on recipient sockets.
2. **Deliver never blocks the actor.** `Session.Deliver` is a non-blocking
   channel send; backpressure degrades to cursor-replay, never to a stall.
3. **Receipts are separate lightweight events, not message mutations.** A
   `Delivered`/`Read` advances a cursor; the immutable message row is never
   touched. This keeps the log append-only and makes receipts idempotent.
4. **Offline = push-notify + cursor.** An offline device is woken by the
   notifier and catches up by `ReadSince(deliveredSeq)`. Delivery is at-least-
   once; the client dedups by `Seq`.
5. **Ephemeral signals bypass the log entirely.** Typing and presence fan out to
   live sessions only; they are never appended, never ACKed, never replayed.

---

## Concurrency Model

```
  I/O goroutines (read sockets)        Conversation actor (per ConvID)
  ─────────────────────────────        ────────────────────────────────
  decode frame ─► Submit(cmd) ─► [mailbox chan cap=1024] ─► run() loop
                                                              │ sole writer of:
                                                              │  seq, log tail,
                                                              │  members, dedup window
                                                              │
                                                              ├─ log.Append
                                                              ├─ cursors.Advance
                                                              └─ fanout
                                                                   │ Session.Deliver (non-blocking)
                                                                   ▼
                                                          [outbound chan cap=256] (per session)
                                                                   ▼
                                                            writeLoop (sole socket writer)
                                                                   ▼
                                                                socket

  SessionRegistry: sharded by hash(userID), RWMutex per shard
  (reads dominate: fan-out looks up; writes only on connect/disconnect)
```

Ownership invariants:

> **For every `ConversationID`, exactly one actor goroutine writes `seq`, the
> log tail, the member set, and the dedup window.** Ordering is therefore a
> structural property, not a locked one.

> **For every `Session`, exactly one `writeLoop` goroutine writes the socket.**
> Frame order on the wire is preserved without a lock.

> **The `SessionRegistry` is the only shared mutable structure**, and it is
> sharded by `hash(userID)` with a per-shard `RWMutex`. Fan-out (read-heavy)
> takes read locks; connect/disconnect (rare) take write locks.

> **Messages are immutable after sequencing.** Replay and concurrent reads never
> observe a partially-written message; re-delivery is idempotent by `Seq`.

Rejected: a single global `sync.Mutex` over a shared message map. At 5k msg/s
across 50k conversations it serializes unrelated work, caps throughput on one
core, and does not even guarantee per-conversation FIFO (Go mutex acquisition is
not ordered). Rejected: a lock per message — too fine-grained to provide
ordering, which is inherently a per-conversation property.

---

## Key Design Decisions and Rejected Alternatives

### Decision 1: Server-assigned per-conversation `SeqNo` for ordering.

**Chosen.** A single conversation actor increments a monotonic counter; messages
render sorted by `Seq`. Total order within the conversation, identical on every
device.

**Rejected: order by client `createdAt`.** Clock skew and same-millisecond ties
reorder messages non-deterministically; the sender's clock is not authoritative.

**Rejected: a global monotonic ID / Lamport clock for all conversations.** A
global counter is a bottleneck; Lamport/vector clocks buy *causal* cross-room
order that users never perceive. We scope order to where it is observed.

### Decision 2: Conversation as a single-writer actor (Mediator + Active Object).

**Chosen.** All mutation for one conversation runs on one goroutine reading a
bounded mailbox. Ordering needs no lock; membership and dedup live in one place.

**Rejected: global mutex over a message map.** Serializes unrelated
conversations; no FIFO guarantee; single-core throughput ceiling.

**Rejected: participants broadcasting peer-to-peer.** N×N coupling, no ordering
arbiter, membership changes ripple everywhere.

### Decision 3: Hybrid fan-out — one durable log + per-device cursors.

**Chosen.** One copy per message in the conversation log (source of truth);
push to online sessions; offline devices pull `ReadSince(deliveredSeq)` on
reconnect.

**Rejected: fan-out-on-write (per-recipient inbox copy).** O(members) write
amplification; edits/deletes touch every copy; brutal for large groups.

**Rejected: pure fan-out-on-read.** No push → polling latency and load; bad UX
for real-time chat.

### Decision 4: Receipts as monotonic per-device cursors, not message-row flags.

**Chosen.** `deliveredSeq`/`readSeq` per (conversation, device); the message's
status is computed as `min`-over-members of `max`-over-devices. Receipts are
idempotent (cursor max-merge).

**Rejected: `isRead bool` per message per recipient.** Cannot represent
multi-device partial reads; O(members) row flips; mutates the append-only log;
race-prone under concurrent reads.

### Decision 5: At-least-once transport + client `ClientMessageID` (effectively-once display).

**Chosen.** Client generates the idempotency key before first send and reuses it
on retry; the actor dedups; cursors make catch-up idempotent.

**Rejected: claim exactly-once delivery.** Impossible over an unreliable network
(two-generals). Pretending otherwise hides duplicate bugs.

**Rejected: server-only message IDs.** A retry before the first ACK arrives
creates a duplicate because the server cannot recognize the resend.

### Decision 6: Edits/deletes are new ordered events, never in-place mutation.

**Chosen.** `MsgEdit`/`MsgDelete` reference `Replaces` and get their own `Seq`.
The log stays append-only; clients fold edits at render time.

**Rejected: mutate the original message row.** Breaks append-only durability,
races with in-flight reads/replays, and loses edit history/ordering.

### Decision 7: Ephemeral signals (typing, presence) bypass the durable path.

**Chosen.** Typing/presence fan out to live sessions only, with TTL auto-expiry;
never logged, never ACKed, never replayed.

**Rejected: treat them like messages.** Storing and ACKing typing events floods
the log and the receipt path with worthless, instantly-stale data.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two users send "simultaneously" | The conversation actor serializes both; whichever `SendCmd` it dequeues first gets the lower `Seq`. Total order is whatever the single writer observed — identical for everyone. |
| Client retries a send (lost ACK) | Same `ClientMessageID`. The actor's dedup window maps it to the already-assigned `(MessageID, Seq)` and re-acks without a second log append. |
| Recipient offline on all devices | `fanout` finds no live sessions → `PushNotifier.Notify`. The message sits in the durable log; on reconnect the device pulls `ReadSince(deliveredSeq)`. |
| Reconnect mid-stream | `ReplayCmd` replays strictly after the device's `deliveredSeq`. Messages already seen but un-ACKed are re-sent and deduped by `Seq` (immutable → idempotent). Zero drops, zero visible duplicates. |
| Message read on phone, laptop idle | User `readSeq` = max over devices, advances once. A single `Read` receipt fires to the sender, deduped by `(conv,user,upToSeq)`. Laptop gets a self-sync to clear its badge but emits nothing. |
| Group goes blue only when all read | Aggregate read = `min` over required members of their max-device `readSeq`. The slowest reader gates the blue tick. |
| Clock skew between devices | Irrelevant to ordering — `Seq` is the key. `CreatedAt` is display-only and may be normalized to server time. |
| Sender blocked by a slow recipient | Cannot happen: `Session.Deliver` is non-blocking; a slow client degrades to backpressure + cursor replay, never stalling the actor or the sender's ack. |
| Conversation mailbox saturated | `Submit` returns `ErrConversationOverloaded`; client retries with the same `ClientMessageID`. Load shed, not memory blowup, and no duplication. |
| Member added mid-conversation | `JoinCmd` records `JoinedAtSeq`. The new member's `deliveredSeq` starts at `JoinedAtSeq` (or 0 if history is shared) so receipt aggregation doesn't wait on messages from before they joined. |
| Member removed | `LeaveCmd` drops them from `members`; they are excluded from future fan-out and from receipt aggregation. Their cursors are retained for audit, ignored for status. |
| Edit/delete of an old message | New `MsgEdit`/`MsgDelete` at the current `Seq` referencing `Replaces`. Offline clients receive it on replay like any message; render folds it. |
| Duplicate `Delivered` ACK | `cmd.UpToSeq <= cur.DeliveredSeq` → no-op. Cursor max-merge makes all receipts idempotent. |
| Out-of-order ACKs (43 before 42) | Cursors store `upTo` semantics; a later ACK with a higher `UpToSeq` subsumes earlier ones. A lower one is ignored. |
| Two devices of the same user race on read | Both advance their device cursor independently; the user aggregate is the `max`. The sender sees the higher of the two, emitted once. |
| Huge broadcast group (100k) | Swap `FanoutPolicy` to read-only (no per-member push, no receipt aggregation). Members pull on open; receipts are sampled or disabled. |

---

## Extension Points

| Extension | What changes |
|---|---|
| Add MQTT / XMPP transport | New `Transport` impl wired at the composition root. Zero changes to `Conversation`, `ChatService`, or the registry. |
| End-to-end encryption | `Message.Body` is already opaque bytes. Encryption is a client concern; the server sequences and routes ciphertext unchanged. Add a key-exchange channel as a new message type. |
| Distributed scale-out | Replace the in-process actor map with a per-`ConversationID` partition owner chosen by consistent hashing + a lease (fencing token). The actor logic and ordering invariant are unchanged; the mailbox becomes a partitioned queue. |
| Reactions / threads | New `MessageType` (`MsgReaction`) referencing `Replaces`/`ThreadRoot`. The log and ordering are untouched; rendering folds them. |
| Read-receipt privacy toggle | `readReceiptsEnabled(userID)` already gates emit. Wire it to user settings; the cursor still advances for unread-badge logic, but no receipt is emitted. |
| Message search / history API | New consumer of `LogReader.ReadSince`. The write path is untouched (ISP split already isolates it). |
| Huge-group fan-out | Swap `FanoutPolicy` strategy to read-only; the conversation actor calls `policy.Fanout(m)` instead of the inline loop. |
| Per-tenant ordering isolation | `ChatService` becomes per-tenant; each owns its conversation map. Domain types are untouched. |
| Scheduled / disappearing messages | A `TTL` field + a sweeper that appends `MsgDelete` tombstones at expiry. Reuses the edit/delete event path. |

---

## Staff-Level Summary

```
   Client                Domain (in-process)                    Boundary
   ──────                ───────────────────                    ────────

  SEND frame ─► ChatService.Dispatch ─► Conversation (Mediator + Actor)
  (clientMsgId)            │                    │  sole writer: seq, log, members
                           │                    │
                           │                    ├─► LogWriter.Append  ──► message store
                           │                    │    (source of truth, ordered by Seq)
                           │                    │
                           │                    ├─► SessionRegistry.SessionsForUser
                           │                    │        │ (sharded RWMutex)
                           │                    │        └─► Session.Deliver ─► socket
                           │                    │            (offline ─► PushNotifier)
                           │                    │
                           │                    └─► CursorStore.Advance ◄── ACK/READ
                           │                         (per-device monotonic;
                           │                          status = min over members
                           │                          of max over devices)
                           ▼
                   Presence/Typing (Observer) — ephemeral, never logged
```

The non-negotiable invariants this design guarantees:

1. **`SeqNo` is assigned by exactly one goroutine per conversation and is
   strictly increasing.** Total order within a conversation is therefore
   structural, not lock-dependent, and identical on every device.
2. **A message is never duplicated from the user's perspective.** At-least-once
   transport is made effectively-once by the client `ClientMessageID` dedup
   window and by immutable, `Seq`-keyed messages that make replay idempotent.
3. **Accept is decoupled from deliver.** The sender's `SENT` ack depends only on
   a durable log append, never on any recipient's socket. Delivery is
   non-blocking; a slow client degrades to cursor replay, never to a stall.
4. **Delivery/read state is a per-device monotonic cursor, never a message-row
   flag.** Receipts are idempotent (max-merge); the aggregate is `min` over
   members of `max` over devices; a read receipt is emitted once per user.
5. **The message log is append-only and immutable.** Edits and deletes are new
   ordered events referencing the original; no in-place mutation, so reads and
   replays never observe a torn write.
6. **Ephemeral signals (presence, typing) never enter the durable path.** They
   fan out to live sessions with TTL and are never logged, ACKed, or replayed.

---

## Sources

- [Design A Chat System — Alex Xu / ByteByteGo](https://bytebytego.com/courses/system-design-interview/design-a-chat-system)
- [EP42: Designing a Chat Application — ByteByteGo](https://blog.bytebytego.com/p/ep-42-designing-a-chat-application)
- [EP61: The Journey of a Slack Message — ByteByteGo](https://blog.bytebytego.com/p/ep61-the-journey-of-a-slack-message)
- [Design Chat Application (LLD) — AlgoMaster.io](https://algomaster.io/learn/lld/design-chat-application)
- [Design a Messaging App Like WhatsApp — Hello Interview](https://www.hellointerview.com/learn/system-design/problem-breakdowns/whatsapp)
- [Designing chat architecture for reliable message ordering at scale — Ably](https://ably.com/blog/chat-architecture-reliable-message-ordering)
- [Lamport timestamp — Wikipedia](https://en.wikipedia.org/wiki/Lamport_timestamp)
- [Lamport Clock — Baeldung](https://www.baeldung.com/cs/lamport-clock)
- [How Discord Stores Trillions of Messages (Snowflake IDs, ScyllaDB) — Discord Engineering](https://discord.com/blog/how-discord-stores-trillions-of-messages)
- [XEP-0184: Message Delivery Receipts — XMPP](https://xmpp.org/extensions/xep-0184.html)
- [XEP-0333: Displayed Markers / Chat Markers (read receipts) — XMPP](https://xmpp.org/extensions/xep-0333.html)
- [Mediator pattern — Refactoring.Guru](https://refactoring.guru/design-patterns/mediator)
- [Mediator Pattern in Java (chat room example) — HowToDoInJava](https://howtodoinjava.com/design-patterns/behavioral/mediator-pattern/)
- [XMPP vs WebSockets — CometChat](https://www.cometchat.com/blog/xmpp-vs-websockets-instant-messaging-protocol-comparison)
- [Fan-Out Strategies — System Design Sandbox](https://www.systemdesignsandbox.com/learn/fan-out-strategies)
- [Group Chat Architecture: Fan-out & Message Routing — Witty Coder](https://wittycoder.in/courses/chat-system/group-chat)
- [Reconnection: State Sync and Recovery — WebSocket.org](https://websocket.org/guides/reconnection/)
- [The Sesame Algorithm (multi-device session management) — Signal](https://signal.org/docs/specifications/sesame/)
- [Designing WhatsApp's Typing Indicator — DEV](https://dev.to/gabrielanhaia/designing-whatsapps-typing-indicator-the-question-that-tests-your-real-time-skills-34k1)
- [Actor model: Introduction to Actors — Akka](https://doc.akka.io/libraries/akka-core/current/typed/guide/actors-intro.html)
