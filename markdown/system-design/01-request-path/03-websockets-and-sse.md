# WebSockets and Server-Sent Events

## 1. Interview Positioning

- What does one idle long-lived connection cost in memory, egress, and reconnect CPU?
- What is on the wire for a WebSocket and for SSE, and what does each give you for free?
- When is SSE enough, when do you need WebSocket, and when is long polling the fallback?
- What does the server keep per connection, and how do you clean it up exactly once?
- What happens when a client reads slower than the server publishes?
- Why do you need both a durable log and a live bus, and which one may lose messages?
- How does a client that was offline get what it missed, and what if the gap exceeds retention?
- How do you deploy a node holding 200,000 sockets without a reconnect storm?
- Which idle timers in the path kill long-lived connections, and how do you stay under them?
- How do presence, chat, notifications, and live dashboards map onto the same parts?

## 2. The Problem

A REST service is paid for per request: CPU while the request runs, nothing after. A realtime edge is paid for per connection that stays open for hours and is idle almost all of that time. Three costs follow:

| Cost | When it is paid | Rounded number |
|---|---|---|
| Memory per idle connection | Always, on every connection | ~33 KB on a tuned Go edge, mostly TLS and socket buffers |
| Heartbeat egress | Every interval, with no product data | ~9 GB/hour per million WebSockets at a 20 s ping |
| Reconnects per deploy | In a burst whenever a node restarts | 200,000 sockets drained in 60 s ≈ 3,300 reconnects/s |

The simple alternative, polling, pays per request instead:

```text
1,000,000 clients polling every 5 s  = 200,000 req/s, almost all "nothing new"
average delay to see an event        = 2.5 s
```

Holding the connection open brings delay down to one network trip and requests down to zero, at the cost of memory and connection state on every edge node and every middlebox in the path.

> [!IMPORTANT]
> Capacity on a realtime edge is set by memory per connection, not CPU per message. Memory is paid on every connection all the time; CPU is spent only when events flow, and spikes only during reconnect storms.

## 3. Alternatives

| Approach | How it works | Why it falls short |
|---|---|---|
| Short polling | Client sends `GET` every N seconds | Delay of N/2 on average; load scales with clients, not events |
| Long polling | Server holds the `GET` until an event or a ~25 s timeout; client re-polls at once | One request per event or timeout; higher per-message overhead; works through every proxy |
| Server-Sent Events | One long `GET` with a `text/event-stream` body | Server to client only; text only |
| WebSocket | `GET` with `Upgrade`, then a framed two-way channel | Application owns heartbeat, reconnect, resume, and message schema |
| gRPC-Web, Connect | gRPC through a proxy | Unary and server streaming only in browsers |
| WebTransport | Streams and datagrams over HTTP/3 | Recent in Safari (26.4, 2026); needs UDP and HTTP/3 on every hop; keep a WebSocket fallback |
| Mobile push (APNs, FCM) | OS wakes the app | For offline devices; not ordered, rate-limited, best effort |

Long polling stays as the last fallback because it is an ordinary HTTP request:

```go
http.HandleFunc("/poll", func(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 25*time.Second) // under common 30–60 s proxy timeouts
	defer cancel()

	since, _ := strconv.ParseInt(r.URL.Query().Get("since"), 10, 64)
	ch := events.SubscribeAfter(since)
	defer events.Unsubscribe(ch)

	select {
	case <-ctx.Done():
		w.WriteHeader(http.StatusNoContent) // client re-polls
	case ev := <-ch:
		_ = json.NewEncoder(w).Encode(ev)
	}
})
```

A client that negotiates its transport tries WebSocket (or SSE if it only listens), and falls back to long polling when the upgrade or the stream fails, for example behind a proxy that strips `Upgrade` or buffers responses.

## 4. The Mechanism

| Step | What it adds | Limit that forces the next step |
|---|---|---|
| Wire format | A long-lived channel (framed WebSocket or SSE text stream) | Each connection costs memory and goroutines |
| Connection lifecycle | States and one idempotent cleanup | Fanout needs to find connections by channel and user |
| Hub indexes | Channel and user lookup, sharded | Slow clients block fast publishers |
| Write pump and bounded queue | Per-class policy for slow consumers | Dropped messages must be recoverable |
| Heartbeat | Half-open detection under every path timer | Events must reach the node holding the socket |
| Durable log and live bus | Truth and wake-up on separate paths | Clients go offline and come back |
| Cursors and resume | "While you were away" | Many clients reconnect at once |
| Reconnect with jitter and drain | Deploys without storms | One channel with very many subscribers |
| Fanout trees | Bounded fanout per node | Long-lived authorization goes stale |
| Runtime security checks | Permissions rechecked after connect | |

### The wire

![Conversation shapes: SSE and WebSocket side by side](assets/websockets-and-sse/01-conversation-shapes.svg)

#### WebSocket upgrade and frames

```text
GET /ws HTTP/1.1
Host: edge-17.example.com
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
Sec-WebSocket-Version: 13
Origin: https://app.example.com
```

The server answers `101 Switching Protocols` with:

```text
Sec-WebSocket-Accept = base64( SHA1( key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11" ) )
                     = s3pPLMBiTxaQ9kYGzzhZRbK+xOo=     for the key above
```

Anyone can compute the accept value. It only proves the server understood the upgrade; authentication still comes from a cookie, a bearer token, or a short-lived connect token.

After `101` the socket carries frames with a 2 to 14 byte header:

![WebSocket frame header bits](assets/websockets-and-sse/02-frame-bits.svg)

| Field | Bits | Meaning |
|---|---|---|
| FIN | 1 | Last fragment of a message |
| RSV1–3 | 3 | Extension flags; RSV1 marks a compressed message under `permessage-deflate` |
| Opcode | 4 | `0x1` text, `0x2` binary, `0x8` close, `0x9` ping, `0xA` pong, `0x0` continuation |
| MASK | 1 | 1 on client-to-server frames, 0 on server-to-client |
| Payload length | 7, 7+16, or 7+64 | 0–125 inline; 126 and 127 mean a 16- or 64-bit length follows |
| Masking key | 32 | Present when MASK = 1 |

Masking (`masked[i] = payload[i] XOR key[i mod 4]`) is not encryption; TLS does that. It stops a browser's bytes from looking like an HTTP request to an old intermediary. A 5-byte text payload is 7 bytes server-to-client and 11 bytes client-to-server.

Libraries reassemble fragmented messages before your handler sees them, so the library's read limit is the real cap on message size. Set it explicitly (`conn.SetReadLimit` in `coder/websocket`, 32 KB default).

Close codes worth distinguishing:

| Code | Name | Use |
|---|---|---|
| 1000 | Normal closure | Done; client should not reconnect at once |
| 1001 | Going away | Page navigation or server drain |
| 1008 | Policy violation | Auth, origin, ACL, or rate failure |
| 1009 | Message too big | Frame over the read limit |
| 1011 | Internal error | Server bug; retry with jitter |
| 1012 | Service restart | Deploy drain (IANA-registered, not in RFC 6455) |
| 1013 | Try again later | Capacity shed (IANA-registered) |

A fleet that closes everything with 1000 cannot tell a normal disconnect from a bad deploy in its metrics.

#### SSE: a long HTTP response

```text
GET /events HTTP/1.1
Accept: text/event-stream
Last-Event-ID: 4f2a-019c

HTTP/1.1 200 OK
Content-Type: text/event-stream
Cache-Control: no-cache, no-transform
X-Accel-Buffering: no

id: 4f2a-019d
event: message
data: {"room":"r9","from":42,"text":"hey"}

: heartbeat

```

| Line | Meaning |
|---|---|
| `id: <token>` | Cursor the browser stores and sends back as `Last-Event-ID` on reconnect |
| `event: <name>` | Event type for `addEventListener` |
| `data: <utf8>` | Payload; several `data:` lines in one event are joined with `\n` |
| `retry: <ms>` | Reconnect delay the browser should use |
| `: <text>` | Comment; used as a heartbeat |
| blank line | End of the event |

```go
http.HandleFunc("/events", func(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache, no-transform")
	w.Header().Set("X-Accel-Buffering", "no")
	rc := http.NewResponseController(w)

	ch := events.SubscribeAfter(r.Header.Get("Last-Event-ID"))
	defer events.Unsubscribe(ch)
	beat := time.NewTicker(20 * time.Second)
	defer beat.Stop()

	for {
		select {
		case <-r.Context().Done():
			return
		case ev := <-ch:
			fmt.Fprintf(w, "id: %s\nevent: %s\ndata: %s\n\n", ev.ID, ev.Type, ev.JSON)
		case <-beat.C:
			fmt.Fprint(w, ": heartbeat\n\n")
		}
		_ = rc.SetWriteDeadline(time.Now().Add(10 * time.Second)) // per-write deadline
		if err := rc.Flush(); err != nil {
			return
		}
	}
})
```

SSE details that cause bugs:

1. Newlines in a payload must be split into several `data:` lines; most servers JSON-encode the payload instead.
2. Without `id:` lines the browser has no cursor, and a reconnect cannot resume.
3. The `EventSource` API cannot set request headers. Authenticate with cookies (`withCredentials: true` for cross-origin) or a short-lived token in the URL, or use a `fetch`-based SSE client that can send `Authorization`.
4. `EventSource` reconnects on network errors but stops for good on a non-2xx status or a wrong `Content-Type`. A server that wants clients to stop sends `204`.
5. Over HTTP/1.1, a browser allows 6 connections per origin across all tabs. Six open tabs with one SSE stream each use them all, and the seventh tab's requests hang. HTTP/2 removes this limit (100 streams per connection is typical).

### Connection lifecycle

![Connection state machine with what each state owns](assets/websockets-and-sse/05-state-machine.svg)

| State | Owns | Ends when |
|---|---|---|
| Handshake | TCP and TLS socket; no hub entries | Auth passes (Live) or fails (Closed) |
| Live | Read and write pumps, hub entries, heartbeat | Read or write error, missed pong, drain, revocation |
| Suspect | Same as Live; last pong is late | Pong arrives (Live) or grace expires (Closed) |
| Draining | Same; no new subscriptions; flush timer running | Queue empty or timer fires (Closed) |
| Closed | Nothing | |

Death arrives from three places: the read pump on EOF, the write pump on a write error, and the drain or revocation controller. All three call one cleanup, which must be safe to call more than once:

```go
func (h *Hub) remove(id ConnID) {
	s := h.shardFor(id)
	s.mu.Lock()
	defer s.mu.Unlock()

	c, ok := s.connByID[id]
	if !ok {
		return // already removed by another path
	}
	delete(s.connByID, id)
	if peers := s.userToConns[c.UserID]; peers != nil {
		delete(peers, id)
		if len(peers) == 0 {
			delete(s.userToConns, c.UserID)
		}
	}
	for ch := range s.connToChannels[id] {
		if set := s.channelToConns[ch]; set != nil {
			delete(set, id)
			if len(set) == 0 {
				delete(s.channelToConns, ch)
			}
		}
	}
	delete(s.connToChannels, id)
	c.Cancel()    // unblocks the read pump
	close(c.Send) // unblocks the write pump
}
```

Missing either of the last two lines leaks a parked goroutine per dead connection. The Suspect state catches half-open connections early: one missed pong triggers a shorter retry before the connection is closed, instead of waiting minutes for TCP to give up.

### The hub

The hub answers three questions: which connections subscribe to a channel, which connections belong to a user, and which indexes a closing connection must leave.

![Hub indexes and sharding](assets/websockets-and-sse/06-hub-indexes.svg)

```go
type Shard struct {
	mu             sync.RWMutex
	connByID       map[ConnID]*Conn
	userToConns    map[UserID]map[ConnID]struct{}
	channelToConns map[ChannelID]map[ConnID]struct{}
	connToChannels map[ConnID]map[ChannelID]struct{} // reverse index, used at close
}

type Hub struct{ shards [256]*Shard }

func (h *Hub) shardFor(id ConnID) *Shard { return h.shards[fnv32(string(id))%256] }
```

Without `connToChannels`, closing a connection means scanning every channel. One mutex over all maps saturates on a multi-core node with a few hot channels, so the maps are sharded by connection ID (64 to 1024 shards). Sharding by connection still means a publish to a channel with subscribers on every shard takes every shard's lock; fanout trees (below) handle that case.

Cap subscriptions per connection (for example 200). The cap bounds memory per client and stops one client from making every publish scan thousands of entries:

```go
func (s *Shard) subscribe(c *Conn, ch ChannelID) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if len(s.connToChannels[c.ID]) >= 200 {
		return ErrTooManySubscriptions
	}
	if s.channelToConns[ch] == nil {
		s.channelToConns[ch] = map[ConnID]struct{}{}
	}
	if s.connToChannels[c.ID] == nil {
		s.connToChannels[c.ID] = map[ChannelID]struct{}{}
	}
	s.channelToConns[ch][c.ID] = struct{}{}
	s.connToChannels[c.ID][ch] = struct{}{}
	return nil
}
```

### The write pump and slow consumers

A WebSocket connection must not be written from two goroutines at once. Fanout pushes into a bounded per-connection queue, and one write pump drains it to the socket. The queue is where a fast publisher meets a slow client.

![Write pump with a bounded queue and per-class policy](assets/websockets-and-sse/07-queue-policy.svg)

```go
var ErrSlowConsumer = errors.New("slow consumer")

func (c *Conn) Offer(m OutboundMessage) error {
	select {
	case c.Send <- m:
		return nil
	default:
		return ErrSlowConsumer // never block the publisher
	}
}
```

What to do when the queue is full depends on the event class:

| Event class | Policy when full | Why |
|---|---|---|
| Chat message | Drop the live copy; keep the connection | The durable log has it; the client replays on reconnect |
| Badge count | Replace with the latest value | Intermediate counts are worthless |
| Typing indicator | Drop | Ephemeral |
| Cursor position | Replace the entry per actor | Older positions are stale |
| Presence change | Coalesce per user; send transitions only | Avoids echoing every heartbeat |
| Payment or order state | Do not rely on the socket; client also fetches from the source of truth | Must be queryable |

```go
func (h *Hub) fanout(ch ChannelID, ev Event) {
	subs := h.snapshotSubscribers(ch) // copy under RLock, release before pushing
	for _, c := range subs {
		switch ev.Class {
		case ClassDurable:
			if errors.Is(c.Offer(ev.AsMessage()), ErrSlowConsumer) {
				metrics.DroppedDurable.Inc() // client replays from its cursor
			}
		case ClassCoalesce:
			c.OfferCoalesced(ev.Key, ev.AsMessage()) // keyed slot, newer overwrites older
		case ClassEphemeral:
			_ = c.Offer(ev.AsMessage())
		}
	}
}
```

A client that stays behind for longer than a threshold (queue full for 30 s, say) is closed with 1013 so it reconnects and replays from its cursor. Closing on the first full queue makes reconnect storms worse.

> [!IMPORTANT]
> The socket queue is a delivery cache, not the source of truth. Anything the user must eventually see has to be recoverable from the durable log by cursor.

### Heartbeats and the timers in the path

A long-lived connection passes through NATs, proxies, and load balancers, each with its own idle timer. The shortest one closes the connection, usually without telling either end.

![Heartbeat interval below every idle timer in the path](assets/websockets-and-sse/12-timer-stack.svg)

| Hop | Idle or lifetime limit |
|---|---|
| Mobile carrier NAT | 30–300 s, varies by carrier |
| Corporate proxy | 60–600 s; may also buffer or block upgrades |
| nginx `proxy_read_timeout` | 60 s default |
| Cloudflare proxied connection | ~100 s idle |
| AWS ALB | 60 s idle default (configurable to 4000 s) |
| GCP external Application LB | Backend service timeout (30 s default) is the maximum WebSocket lifetime, idle or not; raise it |
| Origin server | Whatever you set |

```text
heartbeat_interval < min(idle timers in the path)       ~20 s is a safe default
dead after         = 2–3 missed intervals
```

```go
func heartbeat(ctx context.Context, c *websocket.Conn, period, timeout time.Duration) {
	t := time.NewTicker(period)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			pctx, cancel := context.WithTimeout(ctx, timeout)
			err := c.Ping(pctx) // coder/websocket waits for the pong
			cancel()
			if err != nil {
				c.Close(websocket.StatusPolicyViolation, "ping timeout")
				return
			}
		}
	}
}
```

A ticker per connection is fine at tens of thousands of connections. At a million, 50,000 timer wakeups per second cost more than the crypto. Use one ticker per hub shard that pings all of its connections, or a timer wheel.

Pong latency is the earliest warning. It rises minutes before reconnect rate rises, which rises before delivery failures. A shorter interval detects failures sooner but multiplies egress and mobile battery use across every idle connection; 20 to 30 s suits chat, 5 to 10 s suits trading screens.

Path traps:

- SSE through a buffering proxy delivers events in 30-second batches in production while working locally. `Cache-Control: no-transform` and `X-Accel-Buffering: no` prevent it; compression middleware must also skip `text/event-stream`.
- Go's `http.Server.WriteTimeout` covers the whole response, so it kills every stream after that time. Set it to 0 on the streaming server and use per-write deadlines through `http.NewResponseController`.
- Some L7 load balancers do not pass `Upgrade`, or need it enabled. Test the full path.
- A load balancer with a maximum connection age closes every connection at the same moment. The disconnect graph shows a spike every N minutes. Treat it like a deploy: drain hint before the cap, jitter on reconnect.
- WebSocket over HTTP/2 (RFC 8441) and HTTP/3 (RFC 9220) share a connection with other streams, but every hop must support extended `CONNECT`. Most fleets still upgrade over HTTP/1.1.
- `permessage-deflate` with context takeover keeps a compression window per connection per direction, tens to hundreds of KB each. At 200,000 connections that is more than the rest of the budget. Disable it or negotiate `no_context_takeover`.

### Durable log and live bus

An event has two delivery jobs: survive until every client has seen it, and reach online clients within milliseconds. One system rarely does both well, so they are split.

![Durable log and live bus](assets/websockets-and-sse/08-durable-vs-live.svg)

| Property | Durable log | Live bus | Socket queue |
|---|---|---|---|
| Carries | Full event | Channel ID and event ID | Outbound copy |
| May lose? | No, within retention | Yes; replay covers it | Yes; replay covers it |
| Optimized for | Order, replay, audit | Wake-up latency | Smoothing per connection |
| Examples | Kafka, Redis Streams, NATS JetStream, a table | Redis Pub/Sub, NATS core | In-memory channel |

```text
1. Validate and authorize the command.
2. Append to the durable log; receive a server-assigned ID (room:9:00000103).
3. Publish (channel_id, event_id) on the live bus.
4. Each edge with subscribers fetches the event (cache or log) and fans out locally.
5. Offline clients get it on reconnect by cursor.
```

Two common mistakes:

- Redis Pub/Sub as both log and bus. Pub/Sub is at-most-once: a subscriber that is disconnected during a publish never gets the message, and a 10-second failover drops everything published during it with no way to recover.
- Kafka as the live wake-up path. It is durable, but consumer-group polling and rebalances do not fit sub-100 ms fanout to thousands of edges.

### Fanout across edge nodes

![Realtime fanout: clients, edges, bus, and stream](assets/websockets-and-sse/13-realtime-fanout.svg)

A socket lives on one edge node. An event produced anywhere must reach the node that holds each subscriber's socket.

| Design | How | Limit |
|---|---|---|
| Direct push between edges | Edge A calls edge B | N² links and full peer discovery; breaks past a few dozen nodes |
| Pub/sub bus | Edges subscribe to channel topics; publishers publish once | Every subscribed edge receives every event for its channels |
| Routing layer | A service maps user or channel to edges and forwards only there | The mapping service must scale and stay correct during churn |

The pub/sub bus is the usual choice. With classic Redis Cluster, `PUBLISH` is broadcast to every node in the cluster, so bus throughput does not grow with shards. Sharded Pub/Sub (`SPUBLISH`, Redis 7) routes a channel to the shard that owns its slot.

```go
func (e *Edge) pumpFromBus(ctx context.Context, userID string, c *websocket.Conn) {
	sub := e.rdb.Subscribe(ctx, "user:"+userID)
	defer sub.Close()
	for msg := range sub.Channel() {
		_ = c.Write(ctx, websocket.MessageText, []byte(msg.Payload))
	}
}
```

One subscription per user is clear in code but costs one bus subscription per connection; at scale, edges subscribe per channel or per shard and filter locally.

Affinity is routing a returning client to the same edge, so per-user state and local short-circuiting (two users in one room on one edge) keep working:

| Mechanism | Behaviour on deploys and mobile |
|---|---|
| Cookie stickiness at the LB | Survives IP changes; lost when the edge goes away |
| Source-IP hash | Breaks on NAT pools and mobile IP changes |
| Consistent hash on user ID | Only the failed node's users move |
| Routing service | Supports live migration; most moving parts |

### Cursors and resume

A cursor is the ID of the last event the client applied. It turns "push while online" into "here is what you missed".

![SSE resume with Last-Event-ID](assets/websockets-and-sse/09-sse-resume.svg)

| Cursor | Example | Fits | Trap |
|---|---|---|---|
| Per-channel offset | `room:9:00000103` | Chat, collaboration, dashboards | Client tracks a cursor per channel |
| Per-user inbox offset | `user:42:88491` | Notifications, DMs | Storage per recipient |
| Partition offset | `p12:881991` | Kafka-backed streams | Mapping partitions to channels |
| Timestamp | `2026-05-26T10:00:00.123Z` | Debugging only | Clock skew, ties |

Order per channel or per inbox is enough. A global sequence forces every write through one sequencer.

Client rules:

1. Apply the event idempotently.
2. Persist the cursor after the apply succeeds. A crash then causes one duplicate on reconnect, which idempotency absorbs. Persisting before the apply loses the event if the client crashes in between.
3. On reconnect send the cursor (`Last-Event-ID` for SSE, a query parameter or first message for WebSocket).
4. Deduplicate repeated IDs during replay.

The client owns its position; the server only needs to replay from a given ID. That keeps the server free of per-client delivery writes.

Server resume has three outcomes:

```go
func resume(ctx context.Context, log EventLog, ch ChannelID, lastID string) ([]Event, ResumeKind, error) {
	if lastID == "" {
		return nil, ResumeFresh, nil
	}
	events, err := log.ReplayAfter(ctx, ch, lastID)
	if errors.Is(err, ErrCursorTooOld) {
		return nil, ResumeSnapshot, nil // client fetches a snapshot, then resumes from its cursor
	}
	if err != nil {
		return nil, 0, err
	}
	return events, ResumeReplay, nil
}
```

![Resume tokens and gap recovery](assets/websockets-and-sse/14-resume-and-gap-recovery.svg)

On Redis Streams, a trimmed log does not report an error. `XREAD` with an old ID returns whatever entries remain after it, which hides the gap. Detect it explicitly:

```go
func replayAfter(ctx context.Context, rdb *redis.Client, ch, lastID string) ([]redis.XMessage, error) {
	info, err := rdb.XInfoStream(ctx, "chan:"+ch).Result()
	if err != nil {
		return nil, err
	}
	// Redis 7+: the highest ID removed by trimming. A cursor below it may have missed events.
	if lastID != "" && streamIDLess(lastID, info.MaxDeletedEntryID) {
		return nil, ErrCursorTooOld
	}
	return rdb.XRange(ctx, "chan:"+ch, "("+lastID, "+").Result()
}
```

```go
// producer: bounded retention per channel
rdb.XAdd(ctx, &redis.XAddArgs{
	Stream: "chan:" + ch,
	Values: map[string]any{"body": body},
	MaxLen: 10_000,
	Approx: true, // trims whole nodes; much cheaper than exact trimming
})
```

Kafka reports the same condition as `OFFSET_OUT_OF_RANGE` when `auto.offset.reset=none`.

When the cursor is too old, the server sends a snapshot and a fresh cursor instead of a replay. The client treats it as a restart, deduplicates against what it has, and shows "you may have missed messages; scroll to load history", with history paged over REST from the long-term store.

| Product | Snapshot | Delta stream |
|---|---|---|
| Chat | Last page of messages | New messages |
| Notifications | Recent inbox | New notifications |
| Collaborative document | Current document version | Operations since that version |
| Live dashboard | Current values | New ticks |
| Multiplayer game | World state | State deltas |

Track `cursor_too_old_rate = snapshot resumes / all resumes`. A rising rate means retention is shorter than how long clients actually stay away, usually mobile apps in the background.

### Reconnect with backoff and jitter

A fixed retry interval makes every disconnected client return at the same instant after an outage, overload the recovering cluster, and repeat.

```go
func reconnect(ctx context.Context, dial func(context.Context) error) error {
	const base, maxWait = 500 * time.Millisecond, 30 * time.Second
	for attempt := 0; ; attempt++ {
		if err := dial(ctx); err == nil {
			return nil
		}
		backoff := min(base<<min(attempt, 6), maxWait)
		wait := time.Duration(rand.Int64N(int64(backoff))) // full jitter: uniform in [0, backoff)
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(wait):
		}
	}
}
```

| Rule | Reason |
|---|---|
| Full jitter | Spreads retries; see AWS's [Exponential Backoff and Jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/) |
| Cap the wait (30 s) | A user returns within a bounded time once the system recovers |
| Reset the attempt count after ~60 s of a stable connection | A flapping connection otherwise climbs to the cap and stays there |
| Honour server hints (`retry_after_ms`, close code 1013, SSE `retry:`) | The server knows its own load |

A session token issued at login (user, device, expiry, signed) makes the reconnect cheap: the edge verifies a signature instead of running the full login path. The client persists the token and its cursors:

```text
on disconnect:  schedule reconnect with full jitter
on connect:     Authorization: Bearer <session token>
                send cursor per channel
                receive replay, then live events
                reset backoff after 60 s stable
```

### Deploys and reconnect storms

![Drain timeline with a jitter window](assets/websockets-and-sse/11-drain-timeline.svg)

A rolling restart closes every socket on a node, and each client reconnects with a TLS handshake, a replay read, and index writes. A drain does not reduce that work; it spreads it out.

```text
peak_reconnect_rate ≈ disconnects_per_node / max(drain_window, jitter_window)
```

| Cost per 200,000-socket node | Per reconnect | Per node restart |
|---|---|---|
| TLS 1.3 handshake | ~0.5 ms CPU | ~100 s CPU |
| Replay read | 1–5 ms | 200–1,000 s of log reads |
| Bus subscription | ~1 ms | ~200 s |

With a fixed 2 s client retry, the remaining nodes see about 3,300 reconnects per second at once. With a 30 s jitter window and 240 nodes, each remaining node absorbs about 840 reconnects at about 28 per second.

Drain protocol:

1. Fail `/readyz`; wait for the load balancer to stop sending new connections (5–15 s).
2. Stop accepting new subscriptions.
3. Send a drain message with a retry floor and a jitter window.
4. Wait a short flush window for outbound queues.
5. Close with 1012 (service restart) or 1001 (going away).
6. Remove hub entries, cancel pumps, exit.

```json
{"type": "server_draining", "retry_after_ms": 1000, "jitter_ms": 30000}
```

```text
event: server_draining
data: {"retry_after_ms":1000,"jitter_ms":30000}
```

In Go, `http.Server.Shutdown` does not track hijacked connections, so WebSockets are not drained by it. Register the drain with `srv.RegisterOnShutdown(hub.Drain)`. Keep the whole drain inside the orchestrator's grace period.

### Fanout for hot channels

A channel with 200,000 subscribers spread across every edge (a livestream chat, a workspace announcement) makes flat fanout expensive: every publish touches every shard on every edge.

![Fanout tree for a hot channel](assets/websockets-and-sse/10-fanout-tree.svg)

```text
publisher → live bus topic for the channel
          → regional aggregator (one per region per hot channel)
          → edge (one per data center per hot channel)
          → local subscribers
```

Each level fans out by 8 to 32. Four levels add about three hops, fine for chat at 200–500 ms end to end; a low-latency dashboard stops at two levels. Promote a channel to a tree only above a threshold (say 10,000 subscribers), and during promotion publish on both paths for a short overlap so no event is lost; clients deduplicate by ID.

Trees fix subscriber count, not publish rate. 100,000 subscribers × 1,000 messages per second is 100 million deliveries per second. That needs rate limits on publishers, server-side coalescing, or summaries ("1.2 K people are typing").

### Security on long-lived connections

Authorization checked only at connect time is wrong 30 minutes later if permissions change.

| At connect | Why |
|---|---|
| TLS only | Tokens and cookies must not cross plaintext |
| Authenticate user, tenant, device | Every later check needs them |
| Validate `Origin` against an allowlist (WebSocket) | Browsers do not apply CORS to WebSocket; a page on `evil.com` can open a socket with your cookies |
| Short-lived connect token from a CORS-protected request | Defeats cross-site WebSocket hijacking even if `Origin` checks are wrong |
| Per-IP and per-user connection caps | Opening connections is the cheapest attack |

| At runtime | Trigger |
|---|---|
| Check the ACL on every `subscribe` | Against current permissions, not handshake state |
| Allowlist inbound message types | Before business logic |
| Enforce frame and message size limits | On the frame |
| Rate-limit inbound messages | Per connection and per tenant |

For revocation, combine a maximum connection age (reconnects recheck permissions), reauthorization before sensitive events, and a server-initiated close for high-stakes changes (logout everywhere, account suspension). SSE inherits normal cookie and CORS behaviour, and its automatic reconnect picks up refreshed cookies, so a maximum age is easy to apply.

### Patterns built on these parts

Every realtime product uses the same five parts: fanout, affinity, heartbeat, reconnect, and resume. They differ in event types, retention, and slow-consumer policy.

| Pattern | Fanout key | Durable? | Resume | Slow-consumer policy |
|---|---|---|---|---|
| Presence | Friends or room of the user | No; TTL keys | TTL recovers by itself | Coalesce per user |
| Chat | Channel | Yes, channel log plus history store | Cursor per channel | Drop live, replay |
| Collaboration | Document | Yes, operation log plus snapshots | Snapshot plus operations since | Drop live, replay |
| Notifications | User | Yes, inbox | Inbox cursor | Coalesce badge counts |
| Live dashboard | Board or tile | No; current value | `Last-Event-ID` or snapshot | Replace with latest |

Presence is a TTL key refreshed by the heartbeat:

```go
const heartbeatPeriod = 20 * time.Second
const presenceTTL = 45 * time.Second // ~2× heartbeat: one late beat is jitter, two means gone

func markOnline(ctx context.Context, rdb *redis.Client, userID, edgeID string) error {
	return rdb.Set(ctx, "presence:"+userID, edgeID, presenceTTL).Err()
}
```

Presence changes are events too. For large rooms, coalesce a second of online and offline changes into one diff. Cache presence on the edge for a few seconds instead of querying per page load. Presence is approximate by design; for "can I deliver to this user now", use the connection mapping.

Chat appends to the channel log (critical path), publishes the event ID on the bus (best effort, since resume covers a lost publish), and writes long-term history asynchronously. Typing indicators go on the bus only and are never stored. Read receipts and unread counts are per-user cursors per channel, separate from the message log.

Collaborative editing is the chat shape plus a convergence algorithm (OT or CRDT, see [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md)). New participants load a snapshot plus the operations since it, the same shape as gap recovery.

Notifications write to a per-user inbox first (the only mandatory write), push over the socket if the user is online, and send APNs or FCM if not. The client deduplicates by notification ID across all three paths. See [Notification System](../10-problems/10-notification-system.md).

Dashboards coalesce. A metric that changes 1,000 times per second is pushed at most 10 times per second, and tiles that are off-screen (reported by the browser's `IntersectionObserver`) get 1 Hz or nothing. SSE fits, because the client only listens:

```go
t := time.NewTicker(100 * time.Millisecond) // 10 Hz cap per viewer
for {
	select {
	case <-r.Context().Done():
		return
	case <-t.C:
		snap := metrics.Snapshot()
		if snap.ID == lastID {
			continue // unchanged; send nothing
		}
		fmt.Fprintf(w, "id: %d\ndata: %s\n\n", snap.ID, snap.JSON())
		_ = rc.Flush()
		lastID = snap.ID
	}
}
```

## 5. Logical vs Physical

| Logical | Physical |
|---|---|
| WebSocket connection | A hijacked TCP (or TLS) socket, a read goroutine, a write goroutine, and a `Conn` struct in a hub shard |
| SSE stream | An HTTP response whose body never ends, held by one handler goroutine |
| Subscription | Entries in `channelToConns` and `connToChannels` in one hub shard |
| Live bus channel | A Redis Pub/Sub channel or NATS subject; no storage |
| Durable channel log | A Redis Stream key (`chan:<id>`) trimmed by `MAXLEN`, or a Kafka partition keyed by channel |
| Cursor | A string the client stores (localStorage, app storage, or the browser's `EventSource`) and sends back |
| Presence | A Redis key `presence:<user>` with a TTL, value = edge ID |
| Session token | A signed token the client stores; the server keeps only the signing key |
| Drain hint | An application message (`server_draining`) followed by close code 1012 |

## 6. Variants and Settings

### Choosing SSE or WebSocket

| Question | SSE when | WebSocket when |
|---|---|---|
| Direction | Server sends, client mostly listens | Both sides send independently on one connection |
| Reconnect and resume | Browser should do it (`EventSource`, `Last-Event-ID`) | You will build them |
| Payload | Text or JSON | Binary or high-rate custom frames |
| Path | Plain HTTP through any proxy that does not buffer | Upgrade path known and tested |
| Auth | Cookies, or a token in the URL | Headers not possible from browsers either; token in first message or URL plus `Origin` check |
| Memory | About the same per connection | About the same, plus the read pump and inbound limits |

Default to SSE for server-to-client push. Use WebSocket when the browser must also send low-latency messages on the same connection (chat typing, games, collaborative cursors). Client-to-server actions that are infrequent can go over ordinary `POST` requests next to an SSE stream.

### Memory per idle connection and how to reduce it

![Memory breakdown of one idle connection](assets/websockets-and-sse/03-memory-breakdown.svg)

| Component | Bytes |
|---|---|
| Kernel receive and send buffers (tuned to 4 KB each) | 8,192 |
| Kernel `struct sock` and TCP state | ~2,500 |
| TLS state and record buffers | ~12,000 |
| Read and write goroutines (2 KB initial stacks) | ~4,000 |
| Outbound channel, 64 × 80-byte slots | ~5,120 |
| `Conn` struct, subscription entries, fd slot | ~1,200 |
| Total | ~33 KB |

Add 20 to 40% for allocator fragmentation and buffer growth under traffic.

| Setting | Saves per connection | Cost |
|---|---|---|
| `SO_RCVBUF` and `SO_SNDBUF` at 4 KB | Up to ~160 KB vs autoscaled buffers (`tcp_rmem` max is 6 MB) | Caps inbound bursts; wrong for file transfer routes |
| TLS record size 4 KB (or TLS in a tuned sidecar) | ~8–12 KB in the app process | Slightly lower throughput per record; extra hop for a sidecar |
| Queue of 64 instead of 256 slots, or a lazily grown slice | ~15 KB | Less burst absorption |
| One goroutine instead of two (deadline-driven) | ~2 KB | Harder error handling; worth it above ~500,000 per node |
| `permessage-deflate` off or `no_context_takeover` | Tens to hundreds of KB | More bytes on the wire |

```go
func tuneSocket(rc syscall.RawConn) error {
	var serr error
	err := rc.Control(func(fd uintptr) {
		s := int(fd)
		serr = errors.Join( // the kernel doubles these; ss -m shows rb8192 tb8192
			syscall.SetsockoptInt(s, syscall.SOL_SOCKET, syscall.SO_RCVBUF, 4096),
			syscall.SetsockoptInt(s, syscall.SOL_SOCKET, syscall.SO_SNDBUF, 4096),
		)
	})
	return errors.Join(err, serr)
}
```

Setting `SO_RCVBUF` disables receive autotuning for that socket; confirm with `ss -m` that `rb` stays small.

### CPU on an idle edge

![CPU breakdown of an idle edge](assets/websockets-and-sse/04-cpu-breakdown.svg)

| Source | Cost | Fix |
|---|---|---|
| TLS handshakes at steady churn | 200,000 sockets with 30 min sessions ≈ 110/s ≈ 5% of a core | TLS 1.3, X25519, ECDSA certificates |
| TLS handshakes in a storm | 5,000/s ≈ 2.5 cores (RSA: ~15) | Session resumption with stateless tickets; jittered reconnect |
| Heartbeat timers | One wakeup per connection per interval | One ticker per shard or a timer wheel |
| GC | ~5 KB live heap × 200,000 ≈ 1 GB; sub-ms pauses on current Go | Pool buffers by size; keep `Conn` flat, few pointers |

Rule of thumb: about 5,000 tuned connections per GB of RSS and per 5% of a core. A 32-core, 64 GB node holds 200,000 to 500,000 depending on traffic. Erlang/BEAM processes are smaller (WhatsApp reported 2 million connections per server in 2012), so those numbers do not carry over to Go.

## 7. Failure Modes

| Failure | Cause | Metric or alert |
|---|---|---|
| Mobile users disconnect every few minutes | Heartbeat longer than a NAT or LB idle timer | Disconnects by connection age; clustering at one age |
| Every connection drops at the same minute mark | LB maximum connection age or backend timeout (GCP 30 s default) | Disconnect spikes aligned to the clock or to age |
| Reconnect storm after deploy | No drain hint, no jitter, fixed retry | Reconnect rate vs baseline; TLS handshakes per second |
| Memory climbs after disconnects | Cleanup not run on one death path; leaked goroutines | Goroutines per connection; hub entries vs sockets |
| One slow client raises latency for others | Unbounded or blocking writes | Outbound queue depth p99; fanout duration |
| Users miss messages after reconnect | Bus used as the log, or cursor persisted before apply | Gap reports; replay count vs live drops |
| "I missed the last hour" | Cursor older than retention | `cursor_too_old_rate` |
| SSE events arrive in batches | Proxy buffering or compression middleware | Server send time vs client receive time |
| SSE streams die at a fixed duration | `WriteTimeout` on the server | Stream duration histogram |
| Seventh tab hangs | HTTP/1.1 limit of 6 connections per origin | Protocol of SSE requests; client error reports |
| Hot channel slows its edges | Flat fanout to a very large channel | Fanout duration by channel size |
| Over-privileged connection | Authorization only at connect | Connection age vs permission change events |
| Bus failover loses live events | Redis Pub/Sub is at-most-once | Bus reconnects; replay volume afterwards |

Connection-native metrics, grouped by cost:

| Cost | Metrics |
|---|---|
| Memory | `active_connections{node,transport}`, memory per connection, connection age p50/p99 |
| Heartbeat egress | Heartbeat bytes per second, pong latency p50/p99 |
| Reconnects | Connect attempts by result, reconnect rate, TLS handshakes per second, drain duration |
| Delivery | Outbound queue depth, dropped events by class, cursor lag, `cursor_too_old_rate`, fanout duration by channel size |

| SLO | Example target |
|---|---|
| Connect success | 99.9% of valid attempts within 2 s |
| Delivery freshness | 99% of online clients receive an event within 1 s |
| Resume without snapshot | 99.9% of reconnects |
| Deploy impact | Reconnect rate below 3× baseline during a rolling deploy |

Log one structured line per connection close (connection ID, hashed user ID, tenant, transport, edge, close code, reason, age, messages in and out, max queue depth, last cursor), never one per message, and keep tokens, payloads, and full IPs out of it.

## 8. What This Does Not Solve

| Problem | Why the transport does not solve it |
|---|---|
| Exactly-once delivery | Clients reconnect and servers fail mid-write; the contract is at-least-once with idempotent apply |
| Durable storage | A socket delivers; the log stores |
| Global ordering | Order holds per channel, inbox, or partition |
| Offline devices | APNs and FCM are separate systems with their own limits |
| Conflicting edits | Needs OT, CRDTs, locks, or domain merge rules |
| Revocation latency | Needs rechecks, maximum age, or server-initiated close |
| Hot-channel publish rate | Needs rate limits, coalescing, or summaries |
| Abuse | Needs caps on connections, subscriptions, message rate, and size |

The contract to offer instead of exactly-once:

```text
Server stores each durable event once, with an ID.
Client may receive an event more than once.
Client deduplicates by ID and applies idempotently.
Client recovers missed events while its cursor is within retention; otherwise it gets a snapshot.
```

Fail open or closed:

| Situation | Choice |
|---|---|
| Live bus down | Fail open: clients get events late through polling or reconnect replay |
| Durable log append fails | Fail closed: reject the send so the user can retry; never report success for an event that was not stored |
| Presence store down | Fail open: show presence as unknown; do not block messaging |
| Auth service down at reconnect | Accept valid signed session tokens until expiry; reject new logins |
| Subscription ACL check fails or times out | Fail closed: deny the subscription |
| Edge over memory budget | Reject new connections with 1013; keep existing ones |

## 9. Numbers

```text
Memory floor at ~33 KB per connection
  50,000 per edge      ≈ 1.65 GB
  200,000 per edge     ≈ 6.6 GB
  500,000 per edge     ≈ 16.5 GB      (+20–40% in practice)

Heartbeat egress at 20 s
  WebSocket ping+pong ~50 B   → 150 B/min/conn → ~9 GB/hour per 1M connections
  SSE comment ~35 B           → 105 B/min/conn → ~6.3 GB/hour per 1M connections
  halving the interval doubles it

Reconnect storm
  200,000 sockets / 60 s drain           ≈ 3,300 reconnects/s
  × 0.5 ms TLS                            ≈ 1.65 cores of handshakes on the receiving nodes
  30 s jitter, 240 nodes                  ≈ 28 reconnects/s per remaining node

Polling vs push for 1M clients
  poll every 5 s   = 200,000 req/s, 2.5 s average delay
  push             = events/s × subscribers per event, ~1 network trip delay
```

| Number | Value |
|---|---|
| WebSocket frame header | 2–14 bytes; +4 mask bytes client to server |
| Safe heartbeat interval | ~20 s |
| Presence TTL | ~2× heartbeat (45 s for 20 s) |
| Long-poll hold time | ~25 s |
| Browser HTTP/1.1 connections per origin | 6, across all tabs |
| Reconnect backoff | 500 ms base, 30 s cap, full jitter |
| AWS ALB idle default | 60 s |
| nginx `proxy_read_timeout` | 60 s |
| GCP backend service timeout default | 30 s (maximum WebSocket lifetime) |
| TLS 1.3 handshake CPU | ~0.5 ms |

## 10. Interview Use

Bring this in when the prompt needs the server to tell the client something without being asked: chat, notifications, presence, live scores, dashboards, collaborative editing, ride tracking.

A short spoken frame:

1. Transport: "SSE for server push, WebSocket where the client also sends often, long polling as the fallback."
2. Edge: "Edges hold sockets at about 33 KB each, so a 64 GB node holds a few hundred thousand; capacity is memory."
3. Delivery: "Every event goes to a durable per-channel log first and gets an ID; the bus carries only the ID to wake the right edges."
4. Recovery: "Clients persist the last applied ID and resume from it; past retention they get a snapshot."
5. Operations: "20 s heartbeat under every path timer, full-jitter reconnect, drain with a hint before deploys."

| Prompt | What this note supplies |
|---|---|
| [Realtime messaging](../10-problems/03-realtime-messaging.md) | Edge sizing, log and bus split, cursors, presence |
| [Notification system](../10-problems/10-notification-system.md) | Inbox plus three delivery paths, dedup by ID |
| [Collaborative editing](../10-problems/09-collaborative-editing.md) | Snapshot plus operations, document channel |
| Live sports scores or stock ticker | SSE, coalescing, fanout trees for hot channels |
| Ride tracking | Per-trip channel, high-rate location coalescing, mobile reconnects |

Practice prompts:

1. An edge has 200,000 connections and 32 GB of RAM. Which three settings do you change to double density, and what does each cost?
2. A room has 200,000 subscribers and one message per second. Why does flat fanout fail, and what replaces it?
3. A deploy spikes reconnects to 30× baseline. Which of drain window, jitter window, or retry floor is wrong, and how do you tell?
4. A dashboard client is 60 s behind but connected. Buffer, coalesce, or close? What changes for a trade blotter where every tick matters?
5. A client with a valid token subscribes to another tenant's channel. Where does it fail, and what does the server send?
6. SSE works locally, but in production events arrive every 30 s. What do you suspect, and what do you set?
7. A phone moves from Wi-Fi to LTE. What server state is cleaned up, when, and how does the client recover?
8. A product manager asks for exactly-once delivery over WebSocket. What contract do you offer, and which bug does it fix?

Mistakes that cost points:

- Treating the socket as the delivery guarantee, with no log and no cursor.
- Choosing WebSocket for one-way push with no reason.
- Sizing an edge by messages per second instead of connections.
- Describing a deploy with no drain and no jitter.

## 11. Quick Reference

```text
COSTS        ~33 KB per idle connection · heartbeat egress ∝ 1/interval
             reconnect peak = disconnects / max(drain, jitter)
TRANSPORTS   SSE: long HTTP response, id: + Last-Event-ID, browser reconnects
             WebSocket: framed two-way; app owns ping, reconnect, resume
             long poll: hold GET ~25 s; universal fallback
PATHS        durable log = truth, never loses within retention
             live bus    = wake-up, carries IDs, may lose
             socket queue = cache, bounded, policy by event class
CLEANUP      one idempotent remove(); cancel ctx; close send chan
CURSOR       persist after apply; replay > cursor; snapshot when too old
HEARTBEAT    interval < min(path idle timers); ~20 s; dead after 2–3 misses
RECONNECT    full jitter, 30 s cap, reset after stable, honour server hints
DRAIN        readyz false → wait → stop subs → hint + jitter → flush → 1012 → exit
```

Terms:

- Hub: the per-node indexes from channel and user to connections.
- Write pump: the one goroutine that writes a connection's queue to its socket.
- Cursor: the ID of the last event a client applied.
- Live bus: a pub/sub system that wakes edges; it stores nothing.
- Drain: closing a node's connections in a controlled order with a reconnect hint.
- Fanout tree: aggregator layers that bound how many targets one node sends to.

## 12. Related Notes

- [Connections, HTTP Versions, and RPC Styles](01-connections-http-and-rpc.md): TCP and TLS cost, keepalive, half-open connections, and draining under these sockets.
- [Single-Threaded Servers](02-single-threaded-servers.md): the event loop that lets one edge hold hundreds of thousands of sockets.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): the durable log, offsets, and at-least-once delivery behind cursors.
- [Redis as a Distributed System](../04-storage/05-redis-as-a-distributed-system.md): Pub/Sub, Streams, and failover behaviour.
- [Realtime Messaging](../10-problems/03-realtime-messaging.md): the full design problem built on this note.
