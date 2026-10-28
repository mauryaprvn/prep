# WebSockets and Server-Sent Events

## 1. The prompt

> "Design the realtime layer for a chat app. 1 million users are online at once, a message must appear on the other phones in under a second, and deploys must not drop messages."

This note builds the answer in seven versions. Each version fixes what broke in the one before it. This is where it ends:

![Delivering one chat message across edge nodes](assets/websockets-and-sse/08-multi-node.svg)

Try these before you read. Each one is answered in the version named after it.

1. Why not just poll every 5 seconds? (v0)
2. When is SSE enough, and when do you need a WebSocket? (v1, v2)
3. A phone on a bad network reads slower than the room publishes. What happens to everyone else? (v3)
4. A client was offline for 10 minutes. How does it get what it missed? (v4)
5. Alice is connected to server 7 and Bob to server 31. How does Alice's message reach Bob? (v5)
6. Why do connections die after exactly 60 s, and how do you deploy a server holding 200,000 of them? (v6)

## 2. v0: Polling

![Four ways to get updates from a server](assets/websockets-and-sse/01-four-transports.svg)

The first version asks the server every 5 seconds: `GET /rooms/r9/messages?since=104`.

```text
1,000,000 clients polling every 5 s  = 200,000 req/s, almost all "nothing new"
average delay to see an event        = 2.5 s
```

Long polling fixes the delay: the server holds each `GET` until an event arrives or about 25 s pass, and the client re-polls at once. It still costs one request per event, and it is what Socket.IO starts on before it upgrades and what the Telegram Bot API's `getUpdates` uses. It stays useful as the fallback when a proxy breaks the other transports.

| Transport | Used in production for |
|---|---|
| Short polling | Job status pages, low-rate dashboards |
| Long polling | Telegram Bot API `getUpdates`; Socket.IO's first transport |
| Server-Sent Events | LLM token streaming in the OpenAI and Anthropic APIs, notification feeds, live dashboards, build logs |
| WebSocket | Slack and Discord clients, Figma multiplayer, trading screens, games |
| Mobile push (APNs, FCM) | Notifications when the app is closed |

> [!CAUTION]
> Breaks when: load grows with the number of clients instead of the number of events. Hold the connection open and push instead.

## 3. v1: SSE on one server

![An SSE response, line by line](assets/websockets-and-sse/02-sse-stream.svg)

SSE is an HTTP response with `Content-Type: text/event-stream` that the server never finishes. Each event is a few `field: value` lines and a blank line. The browser's `EventSource` parses them, remembers the last `id:`, and reconnects with `Last-Event-ID` when the stream breaks.

```go
func (s *Server) events(w http.ResponseWriter, r *http.Request) {
	user, ok := s.auth(r) // session cookie; EventSource cannot send an Authorization header
	if !ok {
		http.Error(w, "unauthorized", http.StatusUnauthorized) // EventSource stops retrying on non-2xx
		return
	}
	room := r.URL.Query().Get("room")
	if !s.acl.CanRead(user, room) {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}

	h := w.Header()
	h.Set("Content-Type", "text/event-stream")
	h.Set("Cache-Control", "no-cache")
	h.Set("X-Accel-Buffering", "no") // tells nginx not to buffer this response
	rc := http.NewResponseController(w)

	sub := s.hub.Subscribe(room, r.Header.Get("Last-Event-ID")) // replays missed events first
	defer s.hub.Unsubscribe(sub)

	write := func(msg string) error {
		_ = rc.SetWriteDeadline(time.Now().Add(10 * time.Second)) // a client that stops reading cannot hold us
		if _, err := io.WriteString(w, msg); err != nil {
			return err
		}
		return rc.Flush() // without Flush the bytes sit in a buffer
	}
	if write("retry: 3000\n\n") != nil { // also sends the headers now
		return
	}

	ping := time.NewTicker(20 * time.Second)
	defer ping.Stop()
	for {
		var msg string
		select {
		case <-r.Context().Done(): // client disconnected
			return
		case <-sub.Done(): // hub dropped us as a slow consumer; the browser reconnects and replays
			return
		case ev := <-sub.C:
			msg = fmt.Sprintf("id: %d\nevent: %s\ndata: %s\n\n", ev.Seq, ev.Type, ev.JSON)
		case <-ping.C:
			msg = ": ping\n\n"
		}
		if write(msg) != nil {
			return
		}
	}
}
```

`ev.JSON` comes from `json.Marshal`, which never emits a newline. A payload with newlines would need one `data:` line per line.

```go
srv := &http.Server{
	Addr:              ":8080",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,
	// WriteTimeout stays 0. It covers the whole response, so it would end every stream after that time.
	// Per-write deadlines through http.ResponseController replace it.
}
```

```js
const es = new EventSource("/events?room=r9", { withCredentials: true }); // withCredentials: cookies cross-origin

es.onmessage = (e) => render(JSON.parse(e.data));              // "event: message" or no event line
es.addEventListener("typing", (e) => showTyping(JSON.parse(e.data)));

es.onerror = () => {
  if (es.readyState === EventSource.CLOSED) {
    // The browser gave up: non-2xx status or wrong Content-Type. Retry with your own backoff or show an error.
  }
  // CONNECTING: the browser is already retrying after `retry:` ms and will send Last-Event-ID.
};
```

Sending a message is an ordinary `fetch("/rooms/r9/messages", { method: "POST" })` next to the stream.

| Symptom | Cause | Fix |
|---|---|---|
| Works locally; in production events arrive in batches every 30 s | A proxy or gzip middleware buffers the response | `X-Accel-Buffering: no` or `proxy_buffering off` in nginx; skip compression for `text/event-stream` |
| Every stream dies after the same duration | `http.Server.WriteTimeout`, or a load balancer timeout | `WriteTimeout: 0`, per-write deadlines, heartbeat under the LB timeout (v6) |
| `onopen` fires late, or the proxy times out before the first event | Headers are not sent until the first flush | Write `retry:` or a comment and flush at connect |
| The seventh tab hangs | HTTP/1.1 browsers allow 6 connections per origin, shared across tabs | Serve over HTTP/2 (about 100 streams per connection), or share one stream across tabs through a `SharedWorker` |
| Client never reconnects after a deploy | The new node answered 502 or 503; `EventSource` treats non-2xx as final | Return 2xx with a `retry:` hint while draining, or wrap `EventSource` with your own retry on `CLOSED` |
| Reconnect replays from the start or loses events | No `id:` lines, so no `Last-Event-ID` | Send an `id:` on every durable event |
| Need a bearer token | `EventSource` cannot set headers | Use cookies, a short-lived token in the URL, or a `fetch`-based client such as `@microsoft/fetch-event-source` |

> [!CAUTION]
> Breaks when: the client sends often. A `POST` per keystroke for typing indicators, or per mouse move for shared cursors, costs a full HTTP request each time.

## 4. v2: WebSocket on one server

![A WebSocket connection: one HTTP upgrade, then frames](assets/websockets-and-sse/03-ws-handshake.svg)

The handshake is an HTTP `GET` with `Upgrade: websocket`. The server answers `101 Switching Protocols` with `Sec-WebSocket-Accept = base64(SHA1(key + fixed GUID))`. That value only proves the server speaks WebSocket; anyone can compute it, so it is not authentication. After `101` the TCP connection carries frames in both directions.

The browser masks every frame it sends with a random 4-byte key (`payload[i] XOR key[i mod 4]`). Masking is not encryption; TLS is. It stops a page from making bytes that an old proxy would read as an HTTP request.

### Server in Go

The examples use [`github.com/coder/websocket`](https://github.com/coder/websocket) (formerly `nhooyr.io/websocket`).

![One WebSocket connection inside a Go server](assets/websockets-and-sse/04-ws-goroutines.svg)

```go
type Conn struct {
	user   string
	send   chan []byte        // bounded; only the write pump reads it
	cancel context.CancelFunc // stops both goroutines
}

// offer never blocks: a full queue means a slow client.
func (c *Conn) offer(msg []byte) bool {
	select {
	case c.send <- msg:
		return true
	default:
		return false
	}
}

func (s *Server) ws(w http.ResponseWriter, r *http.Request) {
	user, err := s.tokens.Redeem(r.URL.Query().Get("token")) // single-use, 60 s TTL
	if err != nil {
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return
	}
	c, err := websocket.Accept(w, r, &websocket.AcceptOptions{
		OriginPatterns: []string{"app.example.com"}, // other origins get 403
	})
	if err != nil {
		return // Accept already wrote the error response
	}
	defer c.CloseNow()
	c.SetReadLimit(64 << 10) // default 32 KiB; a larger message closes the connection with 1009

	ctx, cancel := context.WithCancel(r.Context())
	conn := &Conn{user: user, send: make(chan []byte, 64), cancel: cancel}
	defer s.hub.Remove(conn) // leaves every room; safe to call twice
	defer cancel()

	go s.writePump(ctx, c, conn)
	s.readLoop(ctx, c, conn) // returns on close, error, or cancel
}
```

The write pump is the only goroutine that writes. It also sends the heartbeat ping:

```go
func (s *Server) writePump(ctx context.Context, c *websocket.Conn, conn *Conn) {
	defer conn.cancel() // a write failure also stops the read loop
	ping := time.NewTicker(20 * time.Second)
	defer ping.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case msg := <-conn.send:
			wctx, cancel := context.WithTimeout(ctx, 10*time.Second)
			err := c.Write(wctx, websocket.MessageText, msg)
			cancel()
			if err != nil {
				return
			}
		case <-ping.C:
			pctx, cancel := context.WithTimeout(ctx, 10*time.Second)
			err := c.Ping(pctx) // returns when the pong arrives; needs the read loop running
			cancel()
			if err != nil {
				return
			}
		}
	}
}
```

The read loop parses each message and checks permissions on every action:

```go
type inbound struct {
	Type  string `json:"type"`
	Room  string `json:"room"`
	After int64  `json:"after"` // last applied event in this room
	Text  string `json:"text"`
}

func (s *Server) readLoop(ctx context.Context, c *websocket.Conn, conn *Conn) {
	for {
		_, data, err := c.Read(ctx) // also handles pong and close frames
		if err != nil {
			return
		}
		var m inbound
		if json.Unmarshal(data, &m) != nil {
			c.Close(websocket.StatusPolicyViolation, "bad message")
			return
		}
		switch m.Type {
		case "subscribe":
			if !s.acl.CanRead(conn.user, m.Room) { // current permissions, not the ones at connect
				conn.offer(errorEvent("forbidden", m.Room))
				continue
			}
			s.hub.Join(m.Room, conn)                // join first...
			s.replay(ctx, conn, m.Room, m.After)    // ...then replay; the client drops duplicates
		case "send":
			if !s.limits.Allow(conn.user) {
				conn.offer(errorEvent("rate_limited", m.Room))
				continue
			}
			s.chat.Post(ctx, conn.user, m.Room, m.Text) // append to the log, then publish
		default:
			c.Close(websocket.StatusPolicyViolation, "unknown type")
			return
		}
	}
}
```

> [!WARNING]
> Join the room before you replay. Replay first, then join, and an event published between the two calls is in neither, so the client never sees it.

### Browser client with reconnect

```js
let attempt = 0;
const cursors = loadCursors(); // { r9: 104 } from localStorage: last applied seq per room

async function connect() {
  let ws;
  try {
    const res = await fetch("/rt/token", { method: "POST", credentials: "include" });
    const { token } = await res.json();
    ws = new WebSocket(`wss://rt.example.com/ws?token=${token}`);
  } catch {
    return retry();
  }
  let stable;
  ws.onopen = () => {
    for (const [room, after] of Object.entries(cursors)) {
      ws.send(JSON.stringify({ type: "subscribe", room, after }));
    }
    stable = setTimeout(() => { attempt = 0; }, 60_000); // reset backoff only after 60 s connected
  };
  ws.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.type !== "event") return handleControl(ev);   // errors, server_draining
    if (ev.seq <= (cursors[ev.room] ?? 0)) return;        // duplicate from replay
    apply(ev);
    cursors[ev.room] = ev.seq;                            // save after apply, never before
    saveCursors(cursors);
  };
  ws.onclose = (e) => {
    clearTimeout(stable);
    if (e.code === 1008) return showSignIn();             // policy violation: retrying will not help
    retry();
  };
}

function retry() {
  const cap = Math.min(30_000, 500 * 2 ** attempt++);    // 0.5 s, 1 s, 2 s ... 30 s
  setTimeout(connect, Math.random() * cap);              // full jitter: uniform in [0, cap)
}

connect();
```

### Close codes

| Code | Meaning | Client should |
|---|---|---|
| 1000 | Normal closure | Not reconnect unless the user is still on the page |
| 1001 | Going away (page closed, server leaving) | Reconnect with jitter |
| 1006 | No close frame: network drop, proxy kill, crash. Never sent on the wire | Reconnect with backoff |
| 1008 | Policy violation: auth, origin, ACL | Stop; re-authenticate |
| 1009 | Message too big | Fix the client; do not retry the same message |
| 1011 | Server error | Reconnect with backoff |
| 1012 | Service restart (drain) | Reconnect with jitter |
| 1013 | Try again later (overload, slow consumer) | Reconnect after a longer delay |

Closing everything with 1000 hides the difference between a user leaving and a bad deploy in your metrics.

### WebSocket gotchas

| Gotcha | What happens | Fix |
|---|---|---|
| No `Origin` check | Browsers do not apply CORS to WebSocket. A page on `evil.com` opens a socket to you with the user's cookies (cross-site WebSocket hijacking) | Allowlist origins; never set gorilla's `CheckOrigin` to `return true` to fix a dev error; prefer a connect token over cookies |
| Browsers cannot set headers on `new WebSocket` | No `Authorization: Bearer` | Short-lived single-use token in the URL (URLs reach logs, so it must expire in seconds), or auth in the first message |
| `Ping` never returns in `coder/websocket` | The pong is read by `Read`; with no read loop nobody reads it | Always run a read loop; for push-only connections call `c.CloseRead(ctx)` |
| Two goroutines write at once | gorilla/websocket supports one concurrent writer and panics or corrupts frames otherwise; `coder/websocket` serializes writes but a slow write still blocks the caller | One write pump per connection; publishers push to its queue |
| Closing the `send` channel on disconnect | A publisher that copied the subscriber list before removal sends on a closed channel and panics | Cancel the context; let the channel be garbage collected |
| `http.Server.Shutdown` returns while sockets are open | It does not track hijacked connections | `srv.RegisterOnShutdown(hub.Drain)` and wait for the drain (v6) |
| Proxy drops the upgrade | nginx speaks HTTP/1.0 upstream by default and strips `Upgrade` | `proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade"; proxy_read_timeout 3600s;` |
| A laptop wakes from sleep and the page shows stale data | The browser does not know the TCP connection died; JavaScript cannot send ping frames | Have the server send something every 20 s; if the client hears nothing for 45 s, it closes and reconnects |
| Memory per connection jumps after enabling compression | `permessage-deflate` with context takeover keeps a compression window per connection per direction | Leave compression off, or negotiate `no_context_takeover` |

### SSE or WebSocket?

![Choosing a transport](assets/websockets-and-sse/10-choose-transport.svg)

| Question | SSE | WebSocket |
|---|---|---|
| Direction | Server to client; actions over `POST` | Both directions on one connection |
| Reconnect and resume | Built into `EventSource` with `Last-Event-ID` | You write it |
| Payload | UTF-8 text | Text or binary |
| Proxies and LBs | Ordinary HTTP response, if nothing buffers it | Needs `Upgrade` support and long timeouts on every hop |
| Auth | Cookies work as for any `GET` | Origin check plus connect token |
| HTTP/2 | Multiplexed with other requests | Usually a separate HTTP/1.1 connection (RFC 8441 support is uneven) |

Default to SSE for server push. Pick WebSocket when the client sends often enough that a `POST` per action costs too much latency or overhead: typing indicators, cursors, game input, trading orders.

> [!CAUTION]
> Breaks when: one phone on a bad network reads slower than the room publishes. If the publisher waits for its write, every member of the room waits with it.

## 5. v3: The hub and slow clients

The hub maps rooms to connections so a publish finds its subscribers. It never waits on a socket:

```go
type Hub struct {
	mu     sync.RWMutex
	rooms  map[string]map[*Conn]struct{}
	joined map[*Conn]map[string]struct{} // reverse index so Remove does not scan every room
}

func (h *Hub) Publish(room string, msg []byte) {
	h.mu.RLock()
	conns := make([]*Conn, 0, len(h.rooms[room]))
	for c := range h.rooms[room] {
		conns = append(conns, c)
	}
	h.mu.RUnlock() // never touch connections while holding the lock

	for _, c := range conns {
		if !c.offer(msg) {
			slowDrops.Inc() // queue full: drop the live copy; the client replays it from the log
		}
	}
}

func (h *Hub) Remove(c *Conn) {
	h.mu.Lock()
	defer h.mu.Unlock()
	for room := range h.joined[c] {
		delete(h.rooms[room], c)
		if len(h.rooms[room]) == 0 {
			delete(h.rooms, room)
		}
	}
	delete(h.joined, c) // a second call finds nothing
}
```

One mutex is fine up to tens of thousands of connections. Beyond that, shard the maps by room (64 to 256 shards) so publishes to different rooms do not contend. Cap rooms per connection (for example 200) so one client cannot make every publish scan huge sets.

![Publishing to a room with one slow client](assets/websockets-and-sse/05-slow-consumer.svg)

What to do with a full queue depends on the event:

| Event | When the queue is full | Why |
|---|---|---|
| Chat message | Drop the live copy, keep the connection | It is in the log; the client replays it |
| Unread badge count | Replace with the latest value | Old counts are useless |
| Typing indicator | Drop | Expires in seconds anyway |
| Cursor or location | Keep only the latest per user | Older positions are stale |
| Payment or order state | Do not rely on the socket; the client also fetches from the API | A dropped update shows the wrong status |

Close a client whose queue stays full for about 30 s with 1013. Closing on the first full queue turns a network blip into a reconnect storm.

> [!CAUTION]
> Breaks when: a dropped chat message, or one sent while a phone was in a tunnel, is simply gone. The socket is a delivery path, not storage.

## 6. v4: Event IDs and resume

![Reconnecting with the last applied event ID](assets/websockets-and-sse/07-resume.svg)

Each event gets a per-room sequence number when it is stored. The client keeps the last one it applied (its cursor), sends it on reconnect, and the server replays what came after.

```text
1. Validate and authorize the message.
2. Append to the room's log; get seq 105.        durable; fail the request if this fails
3. Publish (room r9, seq 105, body) to the hub.  best effort; replay covers a loss
```

```go
// messages(room text, seq bigint, body jsonb, primary key (room, seq))
// seq comes from UPDATE rooms SET last_seq = last_seq + 1 WHERE id = $1 RETURNING last_seq,
// in the same transaction as the INSERT.

var ErrTrimmed = errors.New("cursor older than retention")

func (l *Log) ReadAfter(ctx context.Context, room string, after int64) ([]Event, error) {
	var oldest int64
	err := l.db.QueryRowContext(ctx,
		`SELECT coalesce(min(seq), 0) FROM messages WHERE room = $1`, room).Scan(&oldest)
	if err != nil {
		return nil, err
	}
	if oldest > after+1 {
		return nil, ErrTrimmed // events after the cursor were deleted: send a snapshot instead
	}
	rows, err := l.db.QueryContext(ctx,
		`SELECT seq, body FROM messages WHERE room = $1 AND seq > $2 ORDER BY seq LIMIT 500`, room, after)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []Event
	for rows.Next() {
		var ev Event
		if err := rows.Scan(&ev.Seq, &ev.JSON); err != nil {
			return nil, err
		}
		out = append(out, ev)
	}
	return out, rows.Err()
}
```

On `ErrTrimmed` the server sends a snapshot (the last page of messages, the current document, the current dashboard values) and a fresh cursor. The client replaces its state and shows "older messages may be missing; scroll to load history".

Because `seq` increases by one per room, the client also detects gaps on the live stream: 107 after 105 means 106 was dropped, and it resubscribes with `after: 105`.

> [!WARNING]
> Redis Streams does not report a trimmed cursor. `XRANGE room:r9 (<old-id> +` returns whatever entries remain, with no error, so the gap is silent. Compare the cursor against `max-deleted-entry-id` from `XINFO STREAM` (Redis 7) first. Kafka reports the same case as `OFFSET_OUT_OF_RANGE` when `auto.offset.reset=none`.

The contract to offer instead of exactly-once:

```text
The server stores each event once, with a per-room seq.
A client may receive an event more than once (replay overlaps live).
The client drops seq <= cursor and saves the cursor after applying.
Within retention the client misses nothing; past it, it gets a snapshot.
```

Track `snapshot resumes / all resumes`. A rising rate means retention is shorter than how long clients stay away, usually mobile apps in the background.

> [!CAUTION]
> Breaks when: one server cannot hold 1 million sockets. Bob's socket ends up on a different server from the one that stored Alice's message.

## 7. v5: Many servers: the log and the bus

How many edge servers:

```text
memory      ~30 KB per idle connection on a tuned Go edge (an estimate; measure yours)
              TLS state ~12 KB, kernel socket and 4 KB buffers ~10 KB,
              2 goroutine stacks ~4 KB, queue and structs ~6 KB
            200,000 connections ≈ 6 GB, plus 20 to 40% for fragmentation
edges       1,000,000 users / 200,000 per 64 GB edge = 5 edges, plus headroom for a lost node and deploys
```

Capacity on a realtime edge is set by memory per open connection, not CPU per message. A 64 GB edge holds roughly 200,000 to 500,000 connections, depending on traffic and runtime. Erlang/BEAM processes are smaller (WhatsApp reported 2 million connections per server in 2012), so the numbers do not carry over between runtimes.

| Knob | Saves | Costs |
|---|---|---|
| `SO_RCVBUF` and `SO_SNDBUF` at 4 KB | Autotuned buffers can grow to MBs under traffic | Lower throughput per connection; disables receive autotuning |
| Queue of 64 slots instead of 256 | ~15 KB per connection | Less burst absorption |
| Compression off | Tens to hundreds of KB per connection | More bytes on the wire |

![Delivering one chat message across edge nodes](assets/websockets-and-sse/08-multi-node.svg)

Two systems split the job:

| | Durable log | Live bus |
|---|---|---|
| Job | Keep every event for replay | Tell the right edges within milliseconds |
| May lose events? | No, within retention | Yes; replay covers it |
| Examples | Postgres table, Redis Streams, Kafka, NATS JetStream | Redis Pub/Sub, NATS core |

Each edge subscribes on the bus to the rooms its local clients joined, and unsubscribes when the last local member leaves. A publish then reaches only edges with subscribers.

| Mistake | Result |
|---|---|
| Redis Pub/Sub as the only store | Pub/Sub is at-most-once. A subscriber disconnected during a publish, or a 10 s failover, loses those messages with no way to recover |
| Kafka as the live wake-up path | Consumer polling and group rebalances add hundreds of ms to seconds; fine for the log, slow for fanout |
| Classic `PUBLISH` on Redis Cluster | Every publish is broadcast to every cluster node, so adding shards does not add bus capacity. Use sharded Pub/Sub (`SPUBLISH`, Redis 7) |
| Edges calling each other directly | N² connections and peer discovery; breaks past a few dozen nodes |

Hot rooms (a livestream chat with 200,000 viewers on every edge) need more than the bus. Rate-limit publishers, coalesce ("1.2K people are typing"), and for very large rooms add a layer of regional fanout nodes so each node sends to a bounded number of targets. A tree fixes subscriber count, not publish rate: 100,000 viewers × 1,000 messages/s is 100 million deliveries per second.

Load balancer affinity (routing a returning client to the same edge) is optional when state lives in the log and the bus. It helps only for local caches; cookie stickiness survives mobile IP changes, source-IP hashing does not.

> [!CAUTION]
> Breaks when: connections die after exactly 60 s behind the load balancer, and every deploy sends 200,000 clients back at the same moment.

## 8. v6: Keeping connections alive, and deploying

### Heartbeats under every idle timer

![Idle timeouts between the browser and your server](assets/websockets-and-sse/06-idle-timers.svg)

NATs, proxies, and load balancers drop connections that stay silent past their idle timer, usually without telling either end. The client then waits forever on a dead socket (a half-open connection). A heartbeat resets every idle timer, and a missing reply tells the server the peer is gone.

```text
heartbeat interval < shortest idle timer in the path     20 s is a safe default
declare dead after   2 to 3 missed heartbeats            WebSocket: ping timeout; SSE: write error
egress              ~150 B on the wire per ping + pong with TCP/IP and TLS headers
                    1,000,000 connections at 20 s = 50,000 pings/s ≈ 7.5 MB/s ≈ 27 GB/hour
```

- WebSocket: the server pings (the write pump in v2); the browser answers with a pong automatically.
- SSE: the server writes a `: ping` comment. A dead client shows up as a write error or a passed write deadline.
- A shorter interval detects death sooner but multiplies egress and phone battery use. 20 to 30 s suits chat; 5 to 10 s suits trading screens.
- At a million connections, one `time.Ticker` per connection is 50,000 timer wakeups per second. Use one ticker per hub shard that pings all its connections.

> [!CAUTION]
> On GCP's external Application Load Balancer, the backend service timeout (30 s by default) is the maximum lifetime of a WebSocket, not an idle timeout. Heartbeats do not help; raise the timeout.

### Draining a server before a deploy

![Reconnects after restarting a node with 200,000 sockets](assets/websockets-and-sse/09-reconnect-storm.svg)

Restarting a node closes every socket on it, and each client returns with a TLS handshake, a token check, a replay read, and new bus subscriptions. A drain does not reduce that work. It spreads it:

```text
peak reconnect rate ≈ sockets closed / max(drain window, client jitter window)
200,000 sockets over a 30 s window ≈ 6,700/s × ~0.5 ms CPU per TLS 1.3 handshake ≈ 3.3 cores across the fleet
```

1. Fail `/readyz` and wait 5 to 15 s for the load balancer to stop sending new connections.
2. Send each client `{"type":"server_draining","jitter_ms":30000}` (SSE: `event: server_draining`).
3. Close in batches over the window with 1012 (WebSocket), or end the response (SSE).
4. Remove hub entries, cancel the pumps, exit before the orchestrator's grace period ends.

```go
srv.RegisterOnShutdown(func() { hub.Drain(30 * time.Second) }) // Shutdown does not wait for hijacked sockets
```

The client side is `retry()` in v2: full jitter, a 30 s cap, and a backoff reset only after 60 s connected. A fixed retry interval makes every client return at the same instant after an outage, which knocks over the recovering nodes and repeats. A load balancer with a maximum connection age causes the same storm on a schedule; treat it like a deploy.

### Security on connections that live for hours

A check at connect time is stale 30 minutes later.

| When | Check |
|---|---|
| Connect | TLS only; authenticate user, tenant, device; WebSocket `Origin` allowlist; per-IP and per-user connection caps |
| Every subscribe | ACL against current permissions |
| Every inbound message | Type allowlist, size limit (`SetReadLimit`), rate limit per connection and per tenant |
| Over time | Maximum connection age (for example 1 to 24 hours) so reconnects re-run auth; server-initiated close with 1008 on logout-everywhere or account suspension |

SSE gets cookie and CORS behaviour from normal HTTP, and its automatic reconnect picks up refreshed cookies.

## 9. Incidents

Read the symptom, guess the cause, then open the answer.

### Mobile users disconnect every few minutes

Disconnects cluster at the same connection age, mostly on cellular networks.

<details><summary>Cause and fix</summary>The heartbeat interval is longer than a carrier NAT idle timer (30 to 300 s), so the NAT forgets the connection. Send a heartbeat every 20 s (v6).</details>

### Every connection drops at the same minute mark

The disconnect graph shows a spike at the same second every few minutes, on every edge.

<details><summary>Cause and fix</summary>A load balancer idle timeout, maximum connection age, or the GCP backend service timeout (30 s default). Raise the timeout, heartbeat under it, and add jitter to reconnects.</details>

### Reconnects reach 30× baseline after each deploy

TLS handshakes per second spike on the remaining nodes and their latency rises.

<details><summary>Cause and fix</summary>No drain hint and a fixed client retry, so all 200,000 clients of the restarted node return within 2 s. Drain over a window and use full-jitter backoff (v6).</details>

### Memory climbs after users disconnect

Goroutine count is twice the socket count plus a growing remainder; hub entries outnumber sockets.

<details><summary>Cause and fix</summary>One exit path skips cleanup, so goroutines and hub entries leak. Use one idempotent `Remove` deferred in the handler, and cancel the context on every exit path (v2, v3).</details>

### One slow client makes a whole room laggy

Fanout duration for room r9 is seconds; one connection's queue sits at its cap.

<details><summary>Cause and fix</summary>The publisher writes to sockets directly or blocks on a full queue. Use a bounded queue per connection, a non-blocking offer, and a per-event policy for full queues (v3).</details>

### Users miss messages after a reconnect

Clients report gaps; the server log has the messages.

<details><summary>Cause and fix</summary>The bus was used as the only store, the client saved its cursor before applying the event, or the server replayed before joining the room. Append to the log first, save the cursor after apply, and join before replay (v2, v4).</details>

### SSE works locally, but in production events arrive in bursts every 30 s

Server send time and client receive time differ by up to 30 s.

<details><summary>Cause and fix</summary>A proxy or gzip middleware buffers the stream. Set `X-Accel-Buffering: no`, turn off `proxy_buffering`, and skip compression for `text/event-stream` (v1).</details>

### A user removed from a channel still receives its messages

Their connection is 6 hours old and the role change was 2 hours ago.

<details><summary>Cause and fix</summary>Authorization ran only at connect. Check the ACL on every subscribe, set a maximum connection age, and close with 1008 when permissions are revoked (v6).</details>

Log one line per connection close (connection ID, hashed user ID, transport, edge, close code, reason, age, messages in and out, peak queue depth), not one per message. Those fields answer most of the incidents above.

## 10. Interview Use

Bring this in when the server must tell the client something without being asked: chat, notifications, presence, live scores, dashboards, collaborative editing, ride tracking, LLM token streaming.

| The interviewer asks | Good answer | Staff answer adds |
|---|---|---|
| "How do clients get new messages?" | WebSocket | SSE for push with actions over POST; WebSocket only where the client sends often; long polling fallback; APNs or FCM when the app is closed |
| "How many servers?" | "A few, behind a load balancer" | ~30 KB per connection, so 200,000 to 500,000 per 64 GB edge; capacity is memory, not messages per second |
| "Alice and Bob are on different servers." | Redis Pub/Sub between servers | Append to a durable per-room log first; the bus only wakes edges and may lose messages |
| "Bob's phone was offline for 10 minutes." | Store messages in a database | Per-room seq, client cursor saved after apply, join then replay, snapshot past retention |
| "One client is on a slow network." | Buffer for it | Bounded queue per connection; drop, replace, or close by event type; never block the publisher |
| "How do you deploy?" | Rolling restart | Drain with a hint, 1012, full-jitter reconnect; peak = sockets / jitter window |
| "Exactly-once delivery?" | Acks | At-least-once with per-room seq and client dedupe |

| Problem | What this note supplies |
|---|---|
| [Realtime messaging](../10-problems/03-realtime-messaging.md) | Edges, log and bus, cursors, slow clients |
| [Notification system](../10-problems/10-notification-system.md) | Socket when online, push when offline, dedupe by ID |
| [Collaborative editing](../10-problems/09-collaborative-editing.md) | WebSocket, snapshot plus operations since a version |
| Live scores, stock ticker, dashboards | SSE, coalescing to a fixed rate, hot-room fanout |
| LLM chat UI | SSE streaming of tokens from one request |

Mistakes that cost points:

- The socket as the only delivery guarantee, with no log and no cursor.
- WebSocket for one-way push with no reason.
- Sizing edges by messages per second instead of open connections.
- A deploy story with no drain and no jitter.

## 11. Cheat card

```text
v0 polling        1M clients / 5 s = 200k req/s, 2.5 s delay       → push instead
v1 SSE            text/event-stream, id: + Last-Event-ID, flush,    → client sends often?
                  WriteTimeout 0, no proxy buffering
v2 WebSocket      101 upgrade, Origin allowlist, connect token,     → slow phone stalls room
                  read loop + one write pump, ctx cancel, 1012/1013
v3 hub            bounded queue, non-blocking offer, policy by event → dropped = gone
v4 resume         per-room seq, cursor after apply, join then replay,→ one server too few
                  snapshot past retention
v5 log + bus      ~30 KB/conn → 200k-500k per 64 GB edge;           → 60 s deaths, deploys
                  log durable, bus may lose
v6 operations     heartbeat 20 s < shortest idle timer;
                  drain: readyz → hint → 1012 over window; full jitter, 30 s cap
```

## 12. Related Notes

- [Connections, HTTP Versions, and RPC Styles](01-connections-http-and-rpc.md): TCP and TLS cost, keepalive, half-open connections, and draining under these sockets.
- [Single-Threaded Servers](02-single-threaded-servers.md): the event loop that lets one edge hold hundreds of thousands of sockets.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): the durable log, offsets, and at-least-once delivery behind cursors.
- [Redis as a Distributed System](../04-storage/05-redis-as-a-distributed-system.md): Pub/Sub, Streams, and failover behaviour.
- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): merging concurrent edits that arrive over these connections.
- [Realtime Messaging](../10-problems/03-realtime-messaging.md): the full design problem built on this note.
