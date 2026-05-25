# WebSockets And Server-Sent Events Internals And Production Systems

WebSocket and Server-Sent Events are easy to oversell. "We need realtime, so use WebSockets" sounds decisive, but it skips the system design question.

A stronger staff-level answer is:

> WebSocket and SSE are browser-friendly long-lived transport patterns. Their production behavior is determined less by the JavaScript API and more by connection lifecycle, heartbeat policy, fanout topology, backpressure, replay cursors, load balancer behavior, and how the server cleans up state when clients disappear.

Use this note as a focused companion to [Connections, HTTP Versions, RPC Styles, And Realtime Patterns](connections-protocols-and-realtime.md). That note walks the whole networking ladder. This one lives inside the WebSocket and SSE slice: handshake details, frame formats, server data structures, Go implementation patterns, and the failure modes that show up when the system has millions of mostly-idle users attached to it.

The unspoken truth: most "realtime" outages are not caused by the protocol. They are caused by unbounded queues, missing resume, weak ownership of connection state, or a deploy that drops too many clients at once.

## Scope And Version Caveat

This tutorial is interview-stable, not vendor-specific. It focuses on WebSocket over HTTP/1.1 upgrade, SSE over normal HTTP responses, and the production architecture around them. HTTP/2 can carry SSE naturally. WebSocket can also be bootstrapped over HTTP/2 with extended CONNECT when every hop supports it, but many production paths still treat WebSocket as an HTTP/1.1 upgrade at the edge. WebTransport over HTTP/3 is a different protocol family and belongs in a separate note.

Speak in contracts:

| Concept | Stable contract | Version or deployment caveat |
| --- | --- | --- |
| WebSocket | Full-duplex framed messages over one long-lived connection | Upgrade behavior depends on edge, proxy, and library support |
| SSE | One HTTP response streams UTF-8 text events from server to browser | Browser connection limits and proxy buffering must be handled |
| Heartbeat | Detect dead or half-open connections faster than TCP defaults | Interval must be shorter than path idle timers |
| Backpressure | A slow client must not consume unbounded server memory | Policy differs by event type: coalesce, drop, replay, or close |
| Resume cursor | Client reconnects with last observed event ID | Needs durable retention and idempotent client reducers |
| Fanout | Deliver one event to many connected clients | Local connection maps do not replace a cross-node bus |
| Deployment | Drain long-lived sockets without a reconnect wave | Requires readiness delay, retry hints, jitter, and observability |

## Journey Map

We will build the system the way a production request becomes a long-lived connection.

```text
product requirement
  -> conversation shape
  -> handshake or HTTP stream
  -> connection state machine
  -> edge memory indexes
  -> read and write pumps
  -> bounded queues
  -> live fanout bus
  -> durable replay log
  -> reconnect and resume
  -> security, limits, and observability
  -> deployment and failure policy
```

Keep three questions in your head:

| Question | Why it matters |
| --- | --- |
| Does the client need to send asynchronously? | This is the primary fork between SSE and WebSocket. |
| What is the replay promise after disconnect? | Without replay, "realtime" loses events during normal mobile behavior. |
| What happens when one client cannot keep up? | Slow consumers turn a transport choice into a memory outage. |

---

## Beat 1. "Realtime" Is Not A Requirement

"Realtime" is an adjective, not a system design. The useful requirement is the conversation shape.

Is the browser asking for a value and receiving one response? That is normal HTTP. Is the browser opening a feed and only the server speaks after that? That is SSE. Do both sides need to send messages whenever they want? That is WebSocket.

![Request response, SSE, and WebSocket conversation shapes](./assets/websockets-sse-internals-production/01-conversation-shapes.svg)

A staff-level design starts by refusing to collapse these into one bucket.

| Need | Better default | Why |
| --- | --- | --- |
| CRUD, public API, cacheable read | HTTP request/response | Infrastructure understands it deeply |
| Browser dashboard, notifications, logs, progress | SSE | One-way push, automatic reconnect, simple HTTP |
| Browser chat, multiplayer control, collaborative editing transport | WebSocket | Full-duplex browser channel |
| Internal service stream | gRPC streaming | Typed, HTTP/2 flow control, service tooling |
| Hostile network fallback | Long polling | Works through almost everything |

The bad default is WebSocket-for-everything. It works in a demo because a demo has one browser, one server, no load balancer, no deploy, no slow consumers, and no mobile network transition. Production adds all five.

The strong default:

> Use SSE for browser server-to-client push. Use WebSocket only when the browser must also send low-latency messages on the same long-lived connection.

That rule is not anti-WebSocket. It is pro-operability. A simpler transport with the right semantics is usually better than a more powerful transport carrying responsibilities the application now has to reimplement.

---

## Beat 2. WebSocket Starts As HTTP, Then Stops Being HTTP

A WebSocket begins life as an HTTP request:

```text
GET /ws HTTP/1.1
Host: app.example.com
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: <random nonce>
Sec-WebSocket-Version: 13
Origin: https://app.example.com
```

If the server accepts, it returns:

```text
HTTP/1.1 101 Switching Protocols
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Accept: <derived value>
```

After that `101`, the connection is no longer HTTP request/response. The same TCP socket is now a framed, full-duplex message channel. That single transition is why normal HTTP middleware, request retries, body parsers, response caches, and request-level metrics stop applying after upgrade.

![WebSocket upgrade and frame anatomy](./assets/websockets-sse-internals-production/02-websocket-upgrade-and-frame.svg)

The handshake buys three things:

| Mechanism | Purpose |
| --- | --- |
| `Upgrade: websocket` | Tells HTTP-aware infrastructure that the protocol is changing |
| `Sec-WebSocket-Key` and `Sec-WebSocket-Accept` | Prevents accidental protocol confusion, not authentication |
| `Origin` header | Lets the server reject browser connections from untrusted sites |

The `Sec-WebSocket-Accept` value is not a security token. It proves the server intentionally completed the WebSocket handshake. Authentication still belongs to your application through cookies, bearer tokens, mTLS at the edge, or a short-lived connect token.

The operational consequence:

> After upgrade, the load balancer is no longer balancing requests. It is holding a pipe. If the edge node has 80,000 sockets attached, request-level thinking is gone.

That is the first mental shift. A WebSocket endpoint is not just a handler. It is a connection owner.

---

## Beat 3. WebSocket Frames Are Transport Messages, Not Business Messages

WebSocket adds a small frame envelope around bytes. Frames have an opcode, a length, optional masking, and payload bytes.

The opcodes you need to remember:

| Opcode family | Meaning | Production concern |
| --- | --- | --- |
| Text | UTF-8 payload | JSON messages usually live here |
| Binary | Arbitrary bytes | Use for protobuf, msgpack, or custom binary |
| Ping | Liveness probe | Peer should answer with pong |
| Pong | Liveness answer | Update `lastPong` and latency |
| Close | Closing handshake | Include status code and reason |

Client-to-server frames are masked. Server-to-client frames are not. Masking is not encryption. TLS does that. Masking exists to prevent browser-originated traffic from being mistaken for another protocol by old intermediaries.

Frames can be fragmented. A library usually reassembles fragments into a logical message before your code sees it. That is convenient, but it means you must set a max message size. Otherwise a malicious or broken client can stream fragments until your server buffers too much memory.

The key design line:

> A WebSocket message is just bytes with text or binary flavor. It does not give you request IDs, schemas, retries, authorization, idempotency, replay, or version negotiation.

If you need request/response over WebSocket, build an envelope:

```json
{
  "id": "req-8f84",
  "type": "subscribe",
  "version": 2,
  "channel": "room:123",
  "body": {}
}
```

And the response:

```json
{
  "id": "req-8f84",
  "type": "subscribe_ok",
  "version": 2,
  "body": {
    "cursor": "room:123:0000000188"
  }
}
```

The moment you add `id`, `type`, `version`, and `body`, you are designing an application protocol. That protocol deserves the same care you would give a REST or gRPC API: compatibility rules, error codes, auth boundaries, and observability.

---

## Beat 4. SSE Is Just A Long HTTP Response, And That Is Its Superpower

Server-Sent Events are almost aggressively simple. The browser sends a normal GET:

```text
GET /events HTTP/1.1
Accept: text/event-stream
Last-Event-ID: 101
```

The server keeps the response open:

```text
HTTP/1.1 200 OK
Content-Type: text/event-stream
Cache-Control: no-cache

id: 102
event: notification
data: {"title":"build passed"}

id: 103
event: notification
data: {"title":"deploy started"}

```

Each event is a group of lines followed by a blank line. Useful fields:

| Field | Meaning |
| --- | --- |
| `id:` | Cursor the browser remembers and sends back as `Last-Event-ID` |
| `event:` | Event type used by `addEventListener` |
| `data:` | Event payload, usually JSON text |
| `retry:` | Suggested reconnect delay in milliseconds |
| `:` comment | Heartbeat line that keeps the connection active |

Multiple `data:` lines are joined with newline characters before dispatch. SSE is text only, so binary payloads need base64 or, better, a separate fetch URL. That sounds limiting, but for notifications, dashboard updates, job progress, log tails, and most browser-visible events, JSON text is exactly what you want.

The underrated part is resume. The browser stores the last `id:` it dispatched. When the connection drops, it reconnects and sends `Last-Event-ID`. Your server can replay missed events.

![SSE resume with Last-Event-ID](./assets/websockets-sse-internals-production/06-sse-resume-flow.svg)

This does not make SSE magical. It gives you a cursor. You still need event retention, monotone IDs, authorization, and idempotent client reducers. But the browser gives you the reconnect loop and the header, which is a lot of machinery not to write.

---

## Beat 5. The Core Object Is A Connection State Machine

A long-lived connection is not "open" or "closed." It moves through states. If your code does not model those states explicitly, production will model them for you through leaks and ambiguous metrics.

![Long-lived connection state machine](./assets/websockets-sse-internals-production/03-connection-state-machine.svg)

Useful states:

| State | Meaning | Exit condition |
| --- | --- | --- |
| Handshake | HTTP accepted, auth and limits being checked | Accept or reject |
| Live | Read pump, write pump, heartbeat, subscriptions active | Error, heartbeat miss, drain, overload |
| Suspect | Ping or write deadline failed once | Recover or close |
| Draining | Server is shutting down or moving traffic | Flush bounded work then close |
| Overloaded | Queue depth or memory budget crossed | Coalesce, drop, or close |
| Closed | Socket closed and indexes cleaned | Terminal |

The heartbeat is load-bearing. TCP keepalive defaults are too slow for product-level liveness. A mobile client can switch networks, a NAT can drop the mapping, or a load balancer can kill an idle flow while both endpoints still have a file descriptor that looks valid.

For WebSocket, use ping/pong. For SSE, use comment heartbeats:

```text
: heartbeat

```

A typical public-internet policy:

```text
heartbeat interval: 20 seconds
heartbeat timeout:   5 seconds
close after:         1 or 2 missed heartbeats
```

These numbers are not universal. The invariant is:

> The heartbeat interval must be shorter than the shortest idle timeout in the path, and the timeout must be short enough that dead connections stop owning memory.

Do not hide this in a library default. Make it part of the system contract.

---

## Beat 6. A WebSocket Server Is A Memory Database Of Live Users

Once a connection is live, the edge node needs indexes. Those indexes are data structures with correctness requirements, not incidental maps.

![Realtime edge connection registry data structures](./assets/websockets-sse-internals-production/04-edge-connection-registry.svg)

The common in-memory model:

| Structure | Shape | Why it exists |
| --- | --- | --- |
| `connByID` | `connID -> *Conn` | Owns the socket, queues, metadata, cancellation |
| `userToConns` | `userID -> set(connID)` | Multi-device delivery, force logout, user direct messages |
| `channelToConns` | `channelID -> set(connID)` | Local fanout for rooms, dashboards, feeds |
| `connToChannels` | `connID -> set(channelID)` | Cleanup on close |
| `tenantCounters` | `tenantID -> counts` | Fairness, quotas, blast-radius control |
| `lastPong` | `connID -> timestamp` | Liveness and latency tracking |
| `queueDepth` | `connID -> gauge` | Backpressure and slow-consumer detection |

In Go, a minimal shape looks like this:

```go
type ConnID string
type UserID string
type ChannelID string

type OutboundMessage struct {
	ID        string
	Type      string
	Body      []byte
	CreatedAt time.Time
}

type Conn struct {
	ID       ConnID
	UserID   UserID
	TenantID string

	Send      chan OutboundMessage
	Cancel    context.CancelFunc
	LastPong  atomic.Int64
	QueueHigh atomic.Int64
}

type Hub struct {
	mu sync.RWMutex

	connByID       map[ConnID]*Conn
	userToConns    map[UserID]map[ConnID]struct{}
	channelToConns map[ChannelID]map[ConnID]struct{}
	connToChannels map[ConnID]map[ChannelID]struct{}
}
```

At small scale, one mutex is fine. At large scale, split by shard:

```go
const hubShards = 256

type ShardedHub struct {
	shards [hubShards]*Hub
}

func hubShardFor(id ConnID) int {
	h := fnv.New32a()
	_, _ = h.Write([]byte(id))
	return int(h.Sum32() % hubShards)
}
```

The point is not that 256 is magic. The point is to avoid a single global lock around every subscribe, unsubscribe, fanout, and close operation. A connection registry turns into a hot data structure long before the CPU is out of raw cycles.

Cleanup is the invariant:

```go
func (h *Hub) Remove(connID ConnID) {
	h.mu.Lock()
	defer h.mu.Unlock()

	c := h.connByID[connID]
	if c == nil {
		return
	}

	delete(h.connByID, connID)

	if set := h.userToConns[c.UserID]; set != nil {
		delete(set, connID)
		if len(set) == 0 {
			delete(h.userToConns, c.UserID)
		}
	}

	for ch := range h.connToChannels[connID] {
		if set := h.channelToConns[ch]; set != nil {
			delete(set, connID)
			if len(set) == 0 {
				delete(h.channelToConns, ch)
			}
		}
	}
	delete(h.connToChannels, connID)
}
```

Every close path must call this exactly once. If you miss it, the socket might be gone but your server still believes the user is subscribed. That is how memory leaks turn into duplicate delivery and confusing presence bugs.

---

## Beat 7. The Write Pump Is The Backpressure Boundary

Most WebSocket libraries have a rule: do not write concurrently from multiple goroutines. Even when a library serializes for you, a single writer pump is still the cleaner production shape. The fanout path puts messages into a bounded per-connection queue. The writer pump owns the socket write.

That queue is the backpressure boundary.

![Backpressure and slow consumer policy](./assets/websockets-sse-internals-production/07-backpressure-slow-consumer.svg)

Offer into the queue without blocking the whole fanout loop:

```go
var ErrSlowConsumer = errors.New("slow consumer")

func (c *Conn) Offer(msg OutboundMessage) error {
	select {
	case c.Send <- msg:
		depth := int64(len(c.Send))
		for {
			old := c.QueueHigh.Load()
			if depth <= old || c.QueueHigh.CompareAndSwap(old, depth) {
				break
			}
		}
		return nil
	default:
		return ErrSlowConsumer
	}
}
```

Now comes the product decision. When `Offer` fails, what do you do?

| Event class | Policy | Why |
| --- | --- | --- |
| Chat message ID | Close or skip live delivery, then rely on replay | Durable log owns correctness |
| Notification badge count | Coalesce to latest count | Intermediate counts are not valuable |
| Typing indicator | Drop | It is ephemeral by definition |
| Cursor position | Keep latest per actor | Old positions are stale |
| Payment state change | Never send only over socket | Must be queryable from source of truth |

The bug is treating every message the same. If you block fanout on one slow client, one bad network can slow a room. If you buffer without a cap, one bad network can consume memory until the process dies. If you drop durable events without replay, the product lies.

The invariant:

> The socket queue is a delivery cache. It is not the source of truth.

That sentence should appear in every realtime design review.

---

## Beat 8. Split The Durable Log From The Live Wake-Up Bus

A production realtime system usually needs two paths:

1. A durable log that owns replay.
2. A live bus that wakes edges quickly.

They are different jobs.

![Durable log and live fanout split](./assets/websockets-sse-internals-production/05-fanout-durable-live.svg)

The durable log can be Kafka, Redis Streams, a database table, a per-user inbox, or a domain-specific event store. The live bus can be Redis Pub/Sub, NATS, Kafka tailing, a service mesh stream, or a managed pub/sub system. The exact tool matters less than the contract.

| Path | Carries | Can lose events? | Optimized for |
| --- | --- | --- | --- |
| Durable log | Full event or pointer to payload | No, within retention and write success | Replay, ordering, audit |
| Live bus | Event ID, channel ID, small hint | Yes, if replay exists | Low-latency wake-up |
| Socket queue | Outbound delivery attempt | Yes, if replay exists | Per-connection smoothing |

Write path:

```text
1. Validate command and authorization.
2. Append event to durable log with server-assigned ID.
3. Commit the source-of-truth mutation if separate.
4. Publish event ID to live bus.
5. Edge receives ID, fetches event if needed, writes to local connections.
```

The event ID is the bridge. It lets a live bus stay lightweight while the durable log remains the recovery path.

Bad design:

```text
publish full chat message to Redis Pub/Sub
edge writes it to sockets
no durable per-channel log
```

That is fine for typing indicators. It is wrong for chat. During Redis failover, edge restart, or client disconnect, messages disappear.

Better design:

```text
append chat message to stream room:9 -> event id 103
publish room:9, id 103 on live bus
edge writes id 103 payload to online clients
offline clients replay id > last_seen_id later
```

This is not more complicated than the bad design. It is more honest about failure.

---

## Beat 9. Cursors Are The Difference Between Push And Product

The product promise is not "I can push while you are online." That is the easy part.

The product promise is:

> While you were away, here is what happened.

That promise requires a cursor.

Cursor options:

| Cursor shape | Example | Good for | Risk |
| --- | --- | --- | --- |
| Per-channel offset | `room:9:103` | Chat, collaboration, dashboards | Client tracks many cursors |
| Per-user inbox offset | `user:42:88491` | Notifications, direct events | Fanout storage multiplies |
| Partition offset | `p12:881991` | Kafka-like logs | Mapping partition to channel is extra work |
| Timestamp | `2026-05-26T10:00:00Z` | Human debugging | Clock and tie-breaker ambiguity |

Do not promise a global monotonically increasing ID unless you really have one. Most large systems do not need a global order. They need order within a channel, a user inbox, or a partition.

Client behavior:

```text
1. Receive event with ID 103.
2. Apply event idempotently.
3. Persist cursor 103 after the apply succeeds.
4. On reconnect, ask for events after 103.
5. Deduplicate any repeated ID.
```

The "persist after apply" detail matters. If the client stores the cursor before applying the event and then crashes, it can skip work forever. If it applies first and crashes before storing, it may replay one event. Replay plus idempotency is safer than skip.

Server behavior:

```text
if cursor is recent:
    replay events after cursor
    then attach to live stream
else:
    send snapshot_required
    client fetches snapshot
    stream resumes after snapshot cursor
```

The metric that tells you your retention is too small:

```text
cursor_too_old_rate
```

If that rises, users are reconnecting after your replay window expires. You either increase retention, build snapshots, or accept visible gaps. Pretending the metric does not exist is how teams ship "mostly realtime" products.

---

## Beat 10. SSE Implementation In Go

SSE uses only the Go standard library. The important parts are headers, flushing, context cancellation, heartbeats, and replay.

```go
type Event struct {
	ID   string
	Type string
	Data []byte // JSON bytes
}

type EventStore interface {
	ReplayAfter(ctx context.Context, userID string, lastID string) ([]Event, error)
	Subscribe(ctx context.Context, userID string) (<-chan Event, func(), error)
}

func SSEHandler(store EventStore) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		ctx := r.Context()
		userID, ok := authenticatedUserID(r)
		if !ok {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}

		w.Header().Set("Content-Type", "text/event-stream")
		w.Header().Set("Cache-Control", "no-cache, no-transform")
		w.Header().Set("X-Accel-Buffering", "no")

		flusher, ok := w.(http.Flusher)
		if !ok {
			http.Error(w, "streaming unsupported", http.StatusInternalServerError)
			return
		}

		live, unsubscribe, err := store.Subscribe(ctx, userID)
		if err != nil {
			http.Error(w, "subscribe failed", http.StatusServiceUnavailable)
			return
		}
		defer unsubscribe()

		lastID := r.Header.Get("Last-Event-ID")
		replay, err := store.ReplayAfter(ctx, userID, lastID)
		if err != nil {
			http.Error(w, "replay failed", http.StatusServiceUnavailable)
			return
		}

		replayIDs := make(map[string]struct{}, len(replay))
		for _, ev := range replay {
			if ev.ID != "" {
				replayIDs[ev.ID] = struct{}{}
			}
			if err := writeSSE(w, ev); err != nil {
				return
			}
			flusher.Flush()
		}

		heartbeat := time.NewTicker(20 * time.Second)
		defer heartbeat.Stop()

		for {
			select {
			case <-ctx.Done():
				return
			case <-heartbeat.C:
				if _, err := fmt.Fprint(w, ": heartbeat\n\n"); err != nil {
					return
				}
				flusher.Flush()
			case ev, ok := <-live:
				if !ok {
					return
				}
				if _, duplicate := replayIDs[ev.ID]; ev.ID != "" && duplicate {
					delete(replayIDs, ev.ID)
					continue
				}
				if err := writeSSE(w, ev); err != nil {
					return
				}
				flusher.Flush()
			}
		}
	}
}

func writeSSE(w io.Writer, ev Event) error {
	if ev.ID != "" {
		if _, err := fmt.Fprintf(w, "id: %s\n", ev.ID); err != nil {
			return err
		}
	}
	if ev.Type != "" {
		if _, err := fmt.Fprintf(w, "event: %s\n", ev.Type); err != nil {
			return err
		}
	}

	for _, line := range bytes.Split(ev.Data, []byte("\n")) {
		if _, err := fmt.Fprintf(w, "data: %s\n", line); err != nil {
			return err
		}
	}
	_, err := fmt.Fprint(w, "\n")
	return err
}
```

Production details that matter:

| Detail | Why |
| --- | --- |
| `no-transform` | Tells intermediaries not to buffer or modify the stream |
| `X-Accel-Buffering: no` | Disables buffering in common nginx setups |
| Heartbeat comments | Keeps NATs, proxies, and browser state fresh |
| `r.Context().Done()` | Detects disconnect and stops goroutines |
| Subscribe before replay | Closes the replay-to-live race, with duplicate IDs ignored |
| Auth at subscribe time | A user may be allowed to connect but not read every stream |

Be careful with `http.Server.WriteTimeout`. A normal API can use a short write timeout. A long-lived SSE route can be killed by a server-wide write timeout if the timeout covers the whole response lifetime. For streaming endpoints, either configure a server/route that supports long-lived writes or set per-write deadlines deliberately with `http.NewResponseController(w)` where your Go version and deployment path support it.

The production smell: an SSE handler that writes events but never sends heartbeats, never reads `Last-Event-ID`, and has no replay store. That is not SSE as a system. It is a long response that hopes the network behaves.

---

## Beat 11. WebSocket Implementation In Go

The WebSocket shape has three loops:

1. A read pump that receives client messages and handles close.
2. A write pump that serializes outbound messages and pings.
3. A lifecycle path that removes the connection from every index exactly once.

This example uses `github.com/coder/websocket` because its context-first API makes deadlines explicit.

```go
import "github.com/coder/websocket"

type WSMessage struct {
	ID      string          `json:"id,omitempty"`
	Type    string          `json:"type"`
	Channel string          `json:"channel,omitempty"`
	Body    json.RawMessage `json:"body,omitempty"`
}

func WebSocketHandler(hub *Hub) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		userID, ok := authenticatedUserID(r)
		if !ok {
			http.Error(w, "unauthorized", http.StatusUnauthorized)
			return
		}

		c, err := websocket.Accept(w, r, &websocket.AcceptOptions{
			OriginPatterns: []string{"https://app.example.com"},
		})
		if err != nil {
			return
		}

		ctx, cancel := context.WithCancel(r.Context())
		conn := &Conn{
			ID:     ConnID(uuid.NewString()),
			UserID: UserID(userID),
			Send:   make(chan OutboundMessage, 256),
			Cancel: cancel,
		}
		conn.LastPong.Store(time.Now().UnixMilli())

		hub.Add(conn)
		defer func() {
			cancel()
			hub.Remove(conn.ID)
			c.CloseNow()
		}()

		errc := make(chan error, 2)
		go func() { errc <- wsReadPump(ctx, hub, conn, c) }()
		go func() { errc <- wsWritePump(ctx, conn, c) }()

		<-errc
	}
}
```

Read pump:

```go
func wsReadPump(ctx context.Context, hub *Hub, conn *Conn, c *websocket.Conn) error {
	for {
		typ, data, err := c.Read(ctx)
		if err != nil {
			return err
		}
		if typ != websocket.MessageText {
			return websocket.CloseError{
				Code:   websocket.StatusUnsupportedData,
				Reason: "text messages required",
			}
		}
		if len(data) > 64*1024 {
			return websocket.CloseError{
				Code:   websocket.StatusMessageTooBig,
				Reason: "message too large",
			}
		}

		var msg WSMessage
		if err := json.Unmarshal(data, &msg); err != nil {
			return websocket.CloseError{
				Code:   websocket.StatusInvalidFramePayloadData,
				Reason: "invalid json",
			}
		}
		if err := handleClientMessage(ctx, hub, conn, msg); err != nil {
			return err
		}
	}
}
```

Write pump:

```go
func wsWritePump(ctx context.Context, conn *Conn, c *websocket.Conn) error {
	ping := time.NewTicker(20 * time.Second)
	defer ping.Stop()

	for {
		select {
		case <-ctx.Done():
			return ctx.Err()

		case <-ping.C:
			pingCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
			err := c.Ping(pingCtx)
			cancel()
			if err != nil {
				return err
			}
			conn.LastPong.Store(time.Now().UnixMilli())

		case msg := <-conn.Send:
			writeCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
			err := c.Write(writeCtx, websocket.MessageText, encodeOutbound(msg))
			cancel()
			if err != nil {
				return err
			}
		}
	}
}
```

The example hides two real decisions behind helper functions:

| Helper | Real decision |
| --- | --- |
| `authenticatedUserID` | Where token validation runs and how long a connection can outlive token expiry |
| `handleClientMessage` | Which message types are allowed, how subscription ACLs are checked, and how errors are returned |
| `encodeOutbound` | Wire schema, compression, and compatibility |
| `hub.Add` | Tenant quotas, per-IP limits, and multi-device policy |

The write pump uses `Ping` as both liveness detector and network path refresher. Some libraries expose pong handlers separately. Use them if available and record pong latency. Pong p95 rising is often an earlier signal than disconnect rate.

Do not forget close status codes. A normal app restart, auth failure, payload too large, and policy violation should not all look like "connection reset." Close reasons are cheap debugging.

---

## Beat 12. Subscription Is Authorization In Motion

Connection auth is not enough. A user can be allowed to connect and still not be allowed to subscribe to `tenant:other-company:payroll`.

Subscription handling should be a transaction against the hub:

```text
receive subscribe(channel)
  -> validate message schema
  -> authorize user for channel
  -> check tenant and per-connection subscription limits
  -> add connID to channelToConns
  -> add channelID to connToChannels
  -> return subscribe_ok with current cursor
```

In Go:

```go
func Subscribe(ctx context.Context, hub *Hub, authz Authorizer, c *Conn, ch ChannelID) error {
	if err := authz.CanSubscribe(ctx, string(c.UserID), string(ch)); err != nil {
		return err
	}

	hub.mu.Lock()
	defer hub.mu.Unlock()

	if len(hub.connToChannels[c.ID]) >= 200 {
		return errors.New("subscription limit exceeded")
	}

	if hub.channelToConns[ch] == nil {
		hub.channelToConns[ch] = make(map[ConnID]struct{})
	}
	if hub.connToChannels[c.ID] == nil {
		hub.connToChannels[c.ID] = make(map[ChannelID]struct{})
	}
	hub.channelToConns[ch][c.ID] = struct{}{}
	hub.connToChannels[c.ID][ch] = struct{}{}
	return nil
}
```

Limits are not arbitrary bureaucracy. They prevent one user from subscribing to 50,000 channels and turning every published event into a CPU scan. In a large system, every dimension needs a cap:

| Dimension | Example cap |
| --- | --- |
| Connections per user | 5 browser tabs plus mobile devices |
| Connections per IP | High enough for NAT, low enough for abuse |
| Subscriptions per connection | Based on product shape |
| Inbound message rate | Per connection and per tenant |
| Outbound queue bytes | Per connection, tenant, node |
| Frame size | Per message type |

The unspoken truth: realtime endpoints are attractive denial-of-service targets because they turn one HTTP request into long-lived memory, file descriptors, goroutines, and fanout work.

---

## Beat 13. Fanout Is A Local Operation Until It Is Not

On one edge node, fanout is a map lookup:

```go
func (h *Hub) FanoutLocal(channel ChannelID, msg OutboundMessage) {
	h.mu.RLock()
	ids := make([]ConnID, 0, len(h.channelToConns[channel]))
	for id := range h.channelToConns[channel] {
		ids = append(ids, id)
	}
	h.mu.RUnlock()

	for _, id := range ids {
		h.mu.RLock()
		conn := h.connByID[id]
		h.mu.RUnlock()
		if conn == nil {
			continue
		}
		if err := conn.Offer(msg); errors.Is(err, ErrSlowConsumer) {
			conn.Cancel()
		}
	}
}
```

That works only for clients connected to this node. The minute you have many edge nodes, you need one of these strategies:

| Strategy | How it works | Good for | Weakness |
| --- | --- | --- | --- |
| Publish to all edges | Every edge receives every channel event and filters locally | Small deployments | Wastes CPU and network |
| Channel-to-edge registry | Track which edges have subscribers for a channel | Sparse subscriptions | Registry correctness matters |
| User-to-edge registry | Direct user events route to active devices | Notifications, presence | Multi-device fanout |
| Consistent channel affinity | Same channel tends to land on same edge group | Large rooms, games | Rebalance is harder |

Do not overbuild the first version. For a small number of edges, broadcasting IDs to all edges can be acceptable because the payload is tiny and the edge filters cheaply. At larger scale, the empty work dominates.

A good intermediate contract:

```text
edge registers interest: channel room:9 has subscribers on edge-17
publisher emits event ID to bus topic room:9
only interested edges receive or process the hint
edge fetches payload from durable log if not already present
```

The registry itself can be approximate for live fanout if replay exists. If an edge misses a live hint, the client catches up from durable storage. That is the point of separating live wake-up from durable truth.

---

## Beat 14. Load Balancers Need Long-Lived Socket Settings

A normal HTTP service can survive a lot of mediocre load balancer defaults. A realtime edge usually cannot.

Checklist:

| Setting | WebSocket | SSE |
| --- | --- | --- |
| Upgrade support | Required for classic WebSocket | Not needed |
| Idle timeout | Must exceed heartbeat interval with margin | Must exceed heartbeat interval with margin |
| Proxy buffering | Usually not applicable after upgrade | Must be disabled |
| Request retry | Not valid after upgrade | Only before response starts |
| Max connection duration | Needs graceful close and reconnect | Needs graceful close and reconnect |
| HTTP version | Often HTTP/1.1 at edge | HTTP/1.1 works, HTTP/2 is better for many streams |

The path has multiple timers:

```text
browser heartbeat
  < mobile NAT idle
  < corporate proxy idle
  < CDN or load balancer idle
  < server max connection age
```

You will not know every value. Design as if the shortest unfriendly path is around a minute, then confirm with production telemetry. A 20-second heartbeat is common because it is short enough to keep many paths alive and long enough not to flood the fleet.

SSE has a special proxy trap: buffering. If a proxy buffers response chunks, the browser does not receive events until the buffer fills. The server thinks it is streaming. The client sees silence. Set headers, configure the proxy, and test through the real edge path.

WebSocket has a different trap: some L7 proxies support upgrade but still impose a max connection lifetime. That can be fine if the close is graceful and clients reconnect with jitter. It is brutal if every connection dies at exactly the same age.

---

## Beat 15. Draining Is A Realtime Feature

A deploy is not just a process restart. For a realtime edge, a deploy is a controlled migration of live users.

![Scaling realtime edges with affinity and drain](./assets/websockets-sse-internals-production/08-scaling-affinity-and-drain.svg)

A clean drain:

```text
1. Mark /readyz false.
2. Wait for load balancer propagation.
3. Stop accepting new subscriptions.
4. Tell clients to reconnect soon with jitter.
5. Flush or close bounded queues.
6. Remove connection indexes.
7. Exit after a deadline.
```

For WebSocket, send an application message before close:

```json
{
  "type": "server_draining",
  "retry_after_ms": 5000,
  "jitter_ms": 30000
}
```

Then close with a normal or service-restart code depending on library support and client behavior.

For SSE, send an event and then close:

```text
event: server_draining
data: {"retry_after_ms":5000,"jitter_ms":30000}

```

The client must jitter reconnect. Without jitter, a rolling restart becomes a reconnect storm. The mistake is thinking this is a client concern. It is a system concern. The server chooses close behavior, the client chooses reconnect behavior, and the fleet absorbs the result.

If you remember one deploy rule:

> A node with 50,000 sockets should not disappear. It should resign.

That means readiness first, drain second, exit last.

---

## Beat 16. Security Is Different On Long-Lived Endpoints

Security for WebSocket and SSE starts like HTTP but does not end there.

![Production guardrails for WebSocket and SSE](./assets/websockets-sse-internals-production/09-security-limits-observability.svg)

Connect-time checks:

| Check | Why |
| --- | --- |
| TLS only | Tokens and cookies must not cross plaintext |
| Authentication | Bind connection to user, tenant, device |
| Origin validation for WebSocket | Browser WebSockets are not protected by CORS the way fetch is |
| Token freshness | Reject stale connect attempts |
| Per-IP and per-user connection caps | Prevent cheap connection exhaustion |

Runtime checks:

| Check | Why |
| --- | --- |
| Subscription authorization | Access control can differ by channel |
| Message type allowlist | Unknown types should not reach business logic |
| Payload size limit | Prevent fragment and memory abuse |
| Message rate limit | Prevent one socket from becoming a CPU loop |
| Reauthorization on sensitive events | Permissions can change during a long session |

Cookie-based WebSocket auth needs extra care. A malicious site may be able to create a WebSocket to your domain and the browser may attach cookies. CORS does not save you in the same way it does for `fetch`. Validate `Origin` and consider short-lived explicit connect tokens.

SSE uses normal browser HTTP behavior, so CORS and cookies behave more like fetch. Still, long-lived GETs can leak data if authorization is only checked at connection start and a user's permissions change. Sensitive systems need either short max connection age, reauthorization on event delivery, or server-initiated close when permissions change.

---

## Beat 17. Observability Has To Be Connection-Native

Request metrics are not enough because most of the work happens after the request begins.

Minimum metrics:

| Metric | What it tells you |
| --- | --- |
| `active_connections` by node, tenant, transport | Capacity and imbalance |
| `connection_age_seconds` | Max-age behavior and stuck clients |
| `connect_attempts_total` and failures by reason | Auth, origin, capacity, edge failures |
| `reconnect_rate` | Network health, deploy quality, edge instability |
| `pong_latency_ms` | Path and client health before disconnect |
| `outbound_queue_depth` | Slow consumers and memory risk |
| `dropped_events_total` by event type | Product-visible degradation |
| `cursor_lag_events` | How far clients are behind durable log |
| `cursor_too_old_total` | Replay retention failures |
| `fanout_duration_ms` | Hot channel and registry efficiency |

Logs should be sparse but structured:

```text
conn_id, user_id_hash, tenant_id, transport, edge_id,
close_code, close_reason, age_ms, messages_in, messages_out,
max_queue_depth, last_cursor, remote_ip_class
```

Do not log raw user IDs, tokens, payloads, or full IPs unless your privacy model explicitly allows it. You need enough to debug fleet behavior without turning realtime logs into a sensitive data lake.

Useful SLOs:

| SLO | Example |
| --- | --- |
| Connect success | 99.9 percent of valid connect attempts succeed within 2 seconds |
| Delivery freshness | 99 percent of online clients receive durable event IDs within 1 second |
| Resume success | 99.9 percent of reconnects resume without snapshot fallback |
| Reconnect storm control | Rolling deploy increases reconnect rate by less than 3x baseline |
| Slow consumer containment | One slow client cannot increase p99 fanout latency for others |

The staff signal is not having a dashboard. It is knowing which metric proves which invariant.

---

## Beat 18. Production Patterns

The same primitives show up across product surfaces.

| Product | Better transport | Durable source | Live bus | Backpressure policy |
| --- | --- | --- | --- | --- |
| Chat | WebSocket if sending and receiving in same channel | Per-channel message log | Channel event ID | Close slow client, replay on reconnect |
| Notifications | SSE or WebSocket if app already has one | Per-user inbox | User event ID | Coalesce badge, replay notification list |
| Dashboard | SSE | Snapshot plus metric deltas | Topic update | Coalesce latest tile state |
| Job progress | SSE | Job event table | Job ID topic | Drop old progress ticks, keep terminal state |
| Presence | WebSocket heartbeat or SSE visibility | TTL state plus event log if needed | Friend or workspace topic | Batch and coalesce |
| Collaboration | WebSocket | Operation log plus snapshots | Document topic | Domain-specific, never unbounded |

Chat design in one paragraph:

> Client sends message over WebSocket. Server validates and appends to the channel log. The append returns `room:9:103`. The server publishes only that ID to the live bus. Edges subscribed to `room:9` fetch or already have event 103, then write to local sockets. Clients persist cursor 103 after applying. On reconnect, each client asks for `id > last_seen_id` and deduplicates.

Dashboard design in one paragraph:

> Client opens SSE to `/boards/7/events`. Server sends a snapshot cursor, then streams coalesced tile deltas at a bounded rate such as 5 or 10 Hz. If the browser tab is hidden, the client can disconnect or request lower frequency. On reconnect with `Last-Event-ID`, the server replays recent deltas or asks the client to fetch a fresh snapshot.

Presence design in one paragraph:

> Each connected client refreshes presence through heartbeat. The server stores `user -> online devices` with a short TTL and emits presence-change events only when the aggregate user state changes, not on every heartbeat. Large workspaces receive batched diffs. A disconnect is not "offline" until the TTL or missed-heartbeat window expires.

The repeated machine is the same:

```text
connection
  -> heartbeat
  -> subscription
  -> durable cursor
  -> live fanout
  -> bounded delivery
  -> reconnect and replay
```

The product changes. The invariants do not.

---

## Beat 19. WebSocket Versus SSE Decision Table

| Question | Choose SSE when | Choose WebSocket when |
| --- | --- | --- |
| Direction | Server sends, browser mostly listens | Both sides speak independently |
| Client complexity | You want browser-managed reconnect | You can own reconnect and resume |
| Payload | Text JSON is fine | Binary or high-frequency custom frames matter |
| Proxy path | You want plain HTTP behavior | Upgrade path is known and tested |
| Backpressure | Server can coalesce or replay | App protocol can classify inbound and outbound pressure |
| Auth | Normal GET semantics are enough | Need explicit origin and message-level controls |
| Operations | You want simple logs and handlers | You can operate connection fleets |

Memorize this interview line:

> SSE is a long HTTP response with a cursor. WebSocket is a long-lived bidirectional pipe with almost no application semantics. Choose the smaller obligation.

That last phrase is the staff-level move. Do not choose by capability. Choose by obligation.

---

## Beat 20. What This Does Not Solve

WebSocket and SSE do not solve:

| Problem | Why not |
| --- | --- |
| Exactly-once delivery | Networks retry, clients reconnect, servers fail after partial writes |
| Durable storage | Socket delivery is not storage |
| Global ordering | Most logs order only within a partition, channel, or user inbox |
| Offline mobile push | APNs and FCM are separate delivery systems |
| Conflict resolution | Collaboration needs OT, CRDT, locks, or domain-specific merging |
| Authorization revocation | Long-lived connections need explicit recheck or forced close |
| Hot channels | One celebrity livestream or giant workspace can dominate fanout |
| Abuse prevention | Long-lived endpoints need quotas and rate limits |

The most common false promise is exactly-once. A realistic contract is:

```text
server writes each durable event once
client may receive an event more than once
client deduplicates by event ID
client can recover missed events while cursor is within retention
```

That is at-least-once delivery with idempotent application. It is usually the right contract. If someone asks for exactly-once over WebSocket, ask what user-visible bug they are trying to prevent. Most of the time they need idempotency, not magic.

---

## Beat 21. Staff Interview Playbook

When asked to design chat, notifications, dashboards, live collaboration, or presence, do not start with "WebSocket." Start with the contract.

Say this:

```text
First I want to separate the transport from the delivery guarantee.
If the browser only needs server-to-client push, I will default to SSE.
If it needs full duplex low-latency messaging, I will use WebSocket.
Either way, I need heartbeats, bounded per-connection queues,
a durable event log for replay, and a reconnect cursor.
```

Then draw:

```text
client
  -> edge connection
  -> local connection registry
  -> live fanout bus
  -> durable event log
  -> replay on reconnect
```

For capacity, reason from memory and fanout:

```text
active connections per node
  * memory per connection
  + per-connection queue budget
  + subscription index overhead
  + kernel socket buffers
  + headroom for deploy and reconnect spikes
```

For correctness, name the event contract:

```text
Each event has a server-assigned monotone ID within its channel.
Clients persist the last applied ID.
Reconnect replays events after that ID.
Delivery is at least once.
Clients deduplicate by ID.
```

For operations, name the failure policy:

| Failure | Good answer |
| --- | --- |
| Edge dies | Clients reconnect with jitter and resume by cursor |
| Bus drops live hint | Durable log replay fills the gap |
| Slow client | Queue cap triggers coalesce, drop, or close based on event class |
| Deploy | Readiness false, drain, retry hint, jittered reconnect |
| Token revoked | Server closes matching connections or rechecks before sensitive delivery |
| Hot channel | Shard fanout, coalesce, or isolate large rooms |

The interview trap is obsessing over the WebSocket API and forgetting the system around it. The staff answer is boring in the best way: contracts, data structures, bounded queues, replay, and drains.

## Drill Questions

1. Design a notification system for 100 million users where web clients use SSE and mobile clients use push notifications. What is the durable source of truth?
2. A chat room has 200,000 subscribers and one message per second. How do you avoid every edge receiving every event for every room?
3. Your deploy causes reconnect rate to spike by 30x. What part of the drain or client retry policy is probably wrong?
4. A dashboard client is 60 seconds behind but still connected. Do you keep buffering, coalesce, or close? What changes if the stream is a financial trade blotter?
5. A WebSocket client sends a valid connect token, then tries to subscribe to another tenant's channel. Where should this be rejected?
6. Your SSE endpoint works locally but events arrive at the browser every 30 seconds in production. What proxy behavior do you suspect?
7. A mobile client switches from Wi-Fi to LTE. What state does the server clean up, and how does the client recover missed events?
8. A product manager asks for exactly-once WebSocket delivery. What contract do you propose instead?

## One-Page Memory Anchor

```text
SSE:
  one GET, many text events
  server -> browser
  browser reconnects
  Last-Event-ID gives resume cursor
  best default for notifications, dashboards, logs, progress

WebSocket:
  HTTP upgrade, then framed full-duplex messages
  browser <-> server
  app owns schema, ping, reconnect, resume
  best default for chat send path, games, collaboration control

Both:
  need auth, limits, heartbeat, bounded queues, fanout, durable replay,
  observability, graceful drain, and a clear slow-consumer policy
```

The final staff-level sentence:

> WebSocket and SSE are not the realtime system. They are the last-mile connection between a client and an edge. The realtime system is the durable event model, fanout topology, cursor contract, backpressure policy, and operational lifecycle around that connection.
