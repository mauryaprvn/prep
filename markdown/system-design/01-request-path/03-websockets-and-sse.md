# WebSockets and Server-Sent Events

## 1. The prompt

> "Design the realtime layer for a chat app. 1 million users are online at once, a message must appear on the other phones in under a second, and deploys must not drop messages."

The design below develops through seven versions, from polling one server to routing updates across several servers. In the later design, Alice and Bob can connect to different servers, so accepting Alice's message also requires finding Bob's connection and delivering it there:

![Delivering one chat message across edge nodes](assets/websockets-and-sse/08-multi-node.svg)

Each version addresses a question raised by the chat's requirements:

1. Why not just poll every 5 seconds? (v0)
2. When is SSE enough, and when do you need a WebSocket? (v1, v2)
3. A phone on a bad network reads slower than the room publishes. What happens to everyone else? (v3)
4. A client was offline for 10 minutes. How does it get what it missed? (v4)
5. Alice is connected to server 7 and Bob to server 31. How does Alice's message reach Bob? (v5)
6. Why do connections die after exactly 60 s, and how do you deploy a server holding 200,000 of them? (v6)

## 2. v0: Polling

Bob's phone has loaded the conversation through message 104. To check for new messages without downloading the whole conversation again, it sends `GET /rooms/r9/messages?since=104`. Here, a **room** is the conversation whose updates the app wants. In this example, `r9` identifies a group chat with Alice, Bob, and Carol. A direct message thread can use the same design with two members. The query `since=104` asks for messages after 104 in that conversation. If Alice's message is already stored as 105, the server returns it and Bob's next check asks for messages after 105. If nothing has changed, Bob keeps asking after 104.

### Checking every five seconds

With **short polling**, Bob's phone makes that request every five seconds and the server answers immediately with whatever is available. If Alice sends just after a check, Bob waits almost five seconds for the next one. If she sends just before a check, he barely waits at all.

Assume one client per online user and that message arrival times are evenly distributed across the polling interval. The wait below is just the time until the next poll. Network and server time come on top of it.

```text
1,000,000 clients ÷ 5 s = 200,000 requests per second
Average wait for the next poll = 5 s ÷ 2 = 2.5 s
```

Even the average wait exceeds the one-second target. Checking more often reduces the wait but raises the request rate. At one check per second the server receives a million requests per second, even if no one sends a message. On a quiet chat service, most of those responses are empty.

### Letting the server wait for a message

With **long polling**, Bob sends the same GET, but if there are no new messages the server keeps the request pending. If Alice's message arrives during that wait, the server replies immediately. If nothing arrives within, say, 25 seconds, it sends an empty response. In either case, Bob's phone starts another GET as soon as the response completes.

At idle, one million clients with a 25-second timeout replace about 40,000 requests per second, assuming they send the next GET immediately and the timeouts are spread out. The server also holds roughly one pending request per client. If a message arrives between requests, the next GET can pick it up using Bob's last message number.

> [!NOTE]
> **One new GET per response.** A long poll ends when the server replies. That reply can carry several messages at once, such as 105 and 106 if both are ready. Bob then sends another GET asking for messages after 106. The new request can reuse the existing HTTP connection if it is still open.

![Four ways to get updates from a server](assets/websockets-and-sse/01-four-transports.svg)

Long polling can be a fallback when the network path does not support streaming or WebSocket. Telegram's bot API offers it through `getUpdates`. Socket.IO v4 starts with long polling by default and can upgrade to a faster transport. [Telegram Bot API](https://core.telegram.org/bots/api#getupdates) · [Socket.IO v4](https://socket.io/docs/v4/how-it-works/#upgrade-mechanism)

| Transport | Where it fits |
|---|---|
| Short polling | Job status pages and dashboards that can tolerate a delay |
| Long polling | Clients that need prompt updates through ordinary HTTP requests |
| Server-Sent Events | LLM token streams, notification feeds, live dashboards, and build logs |
| WebSocket | Chat, collaborative editing, trading screens, and games |
| Mobile push (APNs, FCM) | Notifications when the app is closed |

Long polling lets the server answer as soon as it has something to send. For a busy conversation, Bob still has to reopen the request after every response. If the server could keep writing new messages into the same response, Bob could receive the next one without sending another GET. That is the change SSE makes.

## 3. v1: SSE on one server

A long poll ends when the server replies. With **Server-Sent Events (SSE)**, Bob gets Alice's message and the server keeps the same HTTP response open for the next update.

### Receiving updates

Bob's browser has messages through 104. It opens `/rooms/r9/events?since=104` with `EventSource`, which makes a GET. The server sends the headers once, with status `200` and `Content-Type: text/event-stream`. EventSource requires that media type and reads the UTF-8 text as it arrives.

![One SSE response with its field guide on the right](assets/websockets-and-sse/02-sse-stream.svg)

Each event ends with a blank line, so Bob can see message 105 before the HTTP response finishes. The HTTP client handles the end of the response separately. An app-defined `finish` event only stops EventSource if the client handles it and calls `close()`.

This curl command prints the headers and shows the response body as it arrives. Supply session credentials if the server requires them. [Curl manual](https://curl.se/docs/manpage.html#-N)

```sh
curl -N -i -H 'Accept: text/event-stream' \
  'https://chat.example.com/rooms/r9/events?since=104'
```

### Sending and reconnecting

Bob sends a separate `POST /rooms/r9/messages` while he continues to receive SSE updates. With HTTP/1.1, the POST normally uses another connection. With HTTP/2, the GET and POST can share one connection on separate streams.

If the response ends, EventSource normally reconnects. After reading event 105, it sends `Last-Event-ID: 105` so the server can replay later messages. This is the last ID EventSource saw. Section 6 covers recovery from the last event the app actually applied. Calling `close()` or receiving an HTTP `204` on a subsequent request stops automatic retries. [EventSource processing rules](https://html.spec.whatwg.org/multipage/server-sent-events.html#processing-model)

```js
const es = new EventSource("/rooms/r9/events?since=104");

es.onmessage = (e) => render(JSON.parse(e.data));              // "event: message" or no event line
es.addEventListener("typing", (e) => showTyping(JSON.parse(e.data)));

es.onerror = () => {
  if (es.readyState === EventSource.CLOSED) {
    showStreamUnavailable();
  }
  // In CONNECTING, EventSource handles the retry.
};
```

### Diagnosing SSE delivery

| Symptom | Cause | Fix |
|---|---|---|
| Works locally; in production events arrive in batches every 30 s | A proxy or gzip middleware buffers the response | `X-Accel-Buffering: no` or `proxy_buffering off` in nginx; skip compression for `text/event-stream` |
| Every stream dies after the same duration | `http.Server.WriteTimeout`, or a load balancer timeout | `WriteTimeout: 0`, per-write deadlines, heartbeat under the LB timeout (v6) |
| `onopen` fires late, or the proxy times out before the first event | Headers are not sent until the first flush | Write `retry:` or a comment and flush at connect |
| The seventh tab hangs | The browser hit its HTTP/1.1 per-origin connection limit, often six across tabs | Serve over HTTP/2, where concurrent stream limits are negotiated, or share one stream across tabs through a `SharedWorker` |
| Client never reconnects after a deploy | The final response was 502 or 503. EventSource requires 200 and `text/event-stream` | Keep healthy servers available during a rollout. If the app retries a failed stream, close the old EventSource and use backoff |
| Reconnect replays from the start or loses events | No `id:` lines, so no `Last-Event-ID` | Give each stored message an ID, retain its history, and resume after the requested ID |
| Need a bearer token | `EventSource` cannot set headers | Use a session cookie or a short-lived stream ticket. Avoid logging URLs containing tickets |

> [!CAUTION]
> A POST per keystroke or mouse move creates a request for every update. Use WebSocket when the client needs to send frequent small updates.

[Go SSE example](#go-sse-example)

## 4. v2: WebSocket on one server

With SSE, Bob receives updates on a GET and sends messages on a separate POST. A WebSocket carries both directions over one connection. For HTTP/1.1, the browser starts with a GET containing `Upgrade: websocket` and `Connection: Upgrade`. The server agrees with `101 Switching Protocols`. Once the browser validates that reply, both sides start exchanging WebSocket frames on the same connection.

> [!NOTE]
> **Both sides must agree to switch protocols.** Suppose the browser asks `/chat` to switch to WebSocket. If `/chat` is an ordinary web endpoint, it might reply `200 OK` with a web page. If the browser started sending WebSocket frames anyway, the endpoint would still interpret those bytes as HTTP. The browser waits for a valid `101 Switching Protocols` reply so both sides know how to read the bytes that follow.

The browser checks that the server accepted this particular upgrade. The exchange goes like this.

> **Browser:** “Can we switch to WebSocket? Here's a fresh value for this request.” The browser sends it in `Sec-WebSocket-Key`.
>
> **Server:** “Yes. Here's the answer I calculated from your value.” The server appends a fixed GUID from the WebSocket spec to the key text, hashes the combined text with SHA-1, and Base64-encodes the hash. It returns the result in `Sec-WebSocket-Accept`.
>
> **Browser:** “My calculation gives the same answer. We can switch.” The browser uses the same key and GUID to compute the expected answer. It rejects a missing or mismatched answer.

TLS on `wss://` verifies the server's identity, and the app authenticates Bob separately. [Opening handshake](https://www.rfc-editor.org/rfc/rfc6455.html#section-4)

![A WebSocket connection: one HTTP upgrade, then frames](assets/websockets-and-sse/03-ws-handshake.svg)

HTTP/2 and HTTP/3 can instead carry WebSocket frames on one stream using Extended CONNECT when supported. The other streams remain available for HTTP requests. [HTTP/2](https://www.rfc-editor.org/rfc/rfc8441.html#section-5) · [HTTP/3](https://www.rfc-editor.org/rfc/rfc9220.html#section-3)

### Frames and masking

TCP gives the receiver a stream of bytes. To read a **frame**, the receiver starts with its header. The **length** says how many payload bytes to read. Once those bytes are read, the next byte starts the next frame's header. The **opcode** identifies what's inside, such as text, binary data, or a ping. **FIN** tells the receiver when it has the last frame of a message. [Frame format](https://www.rfc-editor.org/rfc/rfc6455.html#section-5)

Masking protects against a broken proxy that keeps reading the connection as HTTP after the browser and server have switched to WebSocket. A page chooses the message, but the browser picks a fresh random four-byte mask and changes the payload bytes with XOR before sending each frame. The WebSocket server reads that mask from the header and recovers the original message. The broken proxy sees the changed bytes, so the page cannot reliably choose bytes that the proxy would interpret as an HTTP request. The mask travels in the frame because the server needs it to undo the change. TLS keeps the traffic private in transit. [Masking rationale](https://www.rfc-editor.org/rfc/rfc6455.html#section-10.3)

### Reading requests and sending updates

![One WebSocket connection inside a Go server](assets/websockets-and-sse/04-ws-goroutines.svg)

Opening the socket gives Bob a channel to the server. Bob then **subscribes** to room `r9`, meaning he asks the server to send updates for that conversation to this connection. Bob's group membership gives him permission to read it. His subscription tells the server which open connection should receive the updates. The **hub** keeps track of which connections want each room's updates. On the diagram, the read loop handles that request and the hub places outgoing updates in Bob's bounded send queue. The write pump takes those updates off the queue and writes them to his socket.

```text
on connection:
    authenticate client, check Origin, and accept upgrade
    create a send channel with room for 64 messages
    start write pump and run read loop
    when either loop stops, cancel the connection and remove its subscriptions

read loop:
    read the next message and validate it
    on subscribe(room, after):
        check read permission and register interest in the room
        if resuming, catch up after the saved position (section 6)
    on send(room, text):
        check write permission and rate limit, then store and publish the message

hub publishes:
    offer the update to each subscribed connection's send channel
    if a channel is full, apply the slow-client policy (section 5)

write pump:
    take each queued update and write it to the socket with a deadline
    periodically ping the peer and stop if it doesn't reply in time
```

[Go WebSocket example](#go-websocket-example)

### Reconnecting the browser

A new socket gives Bob a new connection. The app must ask for its rooms again and tell the server where it left off. Keep the list of rooms separate from saved positions so the app also resubscribes to a room it has just opened.

```text
connect:
    obtain a fresh connection token and open the WebSocket
    for each open room, subscribe with its last applied message number
    reset retry attempts after the connection stays healthy for 60 seconds

on a room event:
    ignore it if its number is at or below the saved position
    if it skips a required number, recover from the saved position (section 6)
    otherwise apply it, then save its number

on connection failure or closure:
    stop if the user left or the app needs new credentials or permission
    otherwise wait a random delay up to min(30 seconds, 0.5 seconds × 2^attempt)
    increment attempt and reconnect
```

### WebSocket gotchas

- **Check `Origin` on browser handshakes.** If your server authenticates with cookies, a page from another origin can try opening a socket with those cookies. Accept only the origins your app uses. [Origin checks](https://www.rfc-editor.org/rfc/rfc6455.html#section-10.2)
- **Plan how the browser passes credentials.** The browser's WebSocket constructor accepts a URL and optional subprotocols. For a service that expects a bearer token, issue a short-lived, single-use connection token and keep it out of URL logs. [WebSocket constructor](https://websockets.spec.whatwg.org/#the-websocket-interface)
- **Keep reading even on a socket that mostly sends.** In `coder/websocket`, `Ping` waits for a pong that the reader processes. Run a read loop or use `CloseRead` on a connection that receives only control frames. [Go library Ping](https://pkg.go.dev/github.com/coder/websocket#Conn.Ping)
- **Configure the proxy to pass the HTTP/1.1 upgrade.** For nginx, explicitly forward the `Upgrade` and `Connection` headers upstream. Otherwise the backend can receive an ordinary HTTP request. [nginx WebSocket proxying](https://nginx.org/en/docs/http/websocket.html)
- **Measure memory before enabling compression.** With context takeover, WebSocket compression retains history across messages. At high connection counts, measure the memory cost and consider disabling compression or negotiating no context takeover. [WebSocket compression](https://www.rfc-editor.org/rfc/rfc7692.html#section-7.1)

### SSE or WebSocket?

![Choosing a transport](assets/websockets-and-sse/10-choose-transport.svg)

| Question | SSE | WebSocket |
|---|---|---|
| Direction | Server to client; actions over `POST` | Both directions on one connection |
| Reconnect and resume | EventSource reconnects with the last ID. The server handles replay | You write it |
| Payload | UTF-8 text | Text or binary |
| Proxies and LBs | Ordinary HTTP response, if nothing buffers it | HTTP/1.1 needs Upgrade support. Check timeouts on every hop |
| Auth | Cookies work as for any `GET` | Origin check plus connect token |
| HTTP/2 | Multiplexed with other requests | Can use Extended CONNECT where supported |

Default to SSE for server push. Pick WebSocket when the client sends often enough that a `POST` per action costs too much latency or overhead: typing indicators, cursors, game input, trading orders.

> [!CAUTION]
> A phone on a slow network can fall behind the room. If the publisher waits for that socket to finish writing, updates to the other phones can wait too.

## 5. v3: The hub and slow clients

Alice's message 105 is ready to go to everyone in room `r9`. Bob is on a slow network, and his socket is still sending earlier messages. If the hub writes directly to Bob's socket and waits, Alice and Carol can end up waiting too. Give each connection its own send queue and let its write pump handle the socket.

![Publishing to a room with one slow client](assets/websockets-and-sse/05-slow-consumer.svg)

Follow the arrows from left to right. The first arrow brings an update to the hub. The three branches lead to separate connection queues. Filled slots are queued items, and empty slots are available space. The arrows show where the update goes. The angle of a branch carries no timing information.

- **Alice has space.** The hub puts 105 in her queue and moves on. Her write pump sends it when it reaches the front.
- **Bob's queue is full.** The hub moves on without waiting. For a stored chat message, Bob needs a way to recover 105. Put his connection into recovery or close it so he reconnects and requests missed messages. If the server keeps the connection open, a later sequence gap can trigger recovery. If 105 was the last message, the app needs a separate check against stored history to notice it was missed.
- **Carol shows a different kind of update.** If her full queue already has an unread count, a newer count for the same badge can replace it. That works because the new count is a complete value. Replacing chat message 104 with 105 would lose part of the conversation.

### Why the queue fills

Suppose the room produces five updates per second and Bob's write pump can send only three. His queue grows by two updates each second. With eight free slots, it fills in about four seconds if both rates hold. That growth rate is the slope you would see if you plotted queue size over time. A larger queue gives Bob more time to catch up, but it also lets more updates wait behind each other.

### What the hub does

The hub looks up connections by room. It also keeps the reverse lookup, from a connection to its rooms, so a disconnect only touches the rooms that connection joined.

```text
publish(room, update):
    under the lock, copy the room's current subscriber list
    release the lock
    for each subscriber:
        try to enqueue the update without waiting
        if the queue is full, apply the policy for that update

disconnect(connection):
    under the lock:
        remove the connection from every room it joined
        remove empty rooms and clear the reverse lookup
```

Measure lock contention before splitting the room index into shards. Sharding helps different rooms proceed independently, while a single busy room still has many connections to notify. Cap rooms per connection to bound the work of joining and disconnecting, and cap queue length to bound how much each connection can hold.

Other updates have different rules. A typing indicator can be dropped if it will expire before delivery. A cursor or location update can replace an older position for the same user when intermediate positions are optional. For a payment or order, the client can check the current status through the API.

A brief backlog can clear on its own. If a connection stays backed up, use a bounded grace period before closing it. For example, the server can use close code 1013 to ask the client to try again later. Choose the grace period based on how long updates can wait. If you skip a stored update during that period, Bob still needs a recovery path.

### Sharing a connection across rooms

Bob's WebSocket can carry updates from both `r9` and a busy livestream. A single FIFO queue lets a flood from the livestream make Bob wait for a message in `r9`. Give each room a queue with its own byte budget, and cap the total bytes on the connection. The write pump gives each ready room a turn with a bounded batch of bytes. It preserves order within each room. If a room reaches its limit, its own recovery or drop policy applies.

### Combining updates when only the latest value matters

Suppose the livestream publishes complete viewer counts three times in 100 ms. The edge can send one count at the end of that window. This is **coalescing**. Keep the newest version for each counter, even if an older update arrives later.

| Output window | Counts that arrive, in arrival order | Count sent at the end |
|---|---|---|
| First 100 ms | Version 21 says 120, version 23 says 124, version 22 says 122 | 124, from version 23 |
| Next 100 ms | Version 25 says 128, then a delayed version 24 says 126 | 128, from version 25 |

This works because 128 is the complete count. If the payloads are changes like `+2` and `-1`, keeping only `-1` gives the wrong result. Use a fresh complete count or aggregate all the required changes. Stored chat messages each matter, so they keep their ordered delivery and replay rules.

### Detecting an app that falls behind

Bob's browser can read bytes quickly while its app struggles to update the conversation. The edge queue may be empty even though the app has applied only through 105 and the edge has written through 110. Have Bob acknowledge the last message he applied in order. The gap lets the edge limit how much it sends ahead of the app. If progress stalls, pause that room until the app catches up. Close the connection if it exceeds the recovery budget. Keep its cursor at the last applied message so recovery can pick up there. A Pong only tells the server that the peer responded to a heartbeat.

Bob can also miss messages while his phone is offline. Both cases raise the same question for the next section: how does his client say where it left off?

## 6. v4: Event IDs and resume

Bob's phone had applied messages through 104 when it lost its connection. Alice kept sending messages. When Bob reconnects, the server needs to know where to start. The group chat keeps the same ID, `r9`, as messages come and go. Each stored message gets a sequence number within that conversation. Bob saves the last number he has applied. That saved number is his **cursor**. A request with `after=104` asks for messages starting at 105.

![Reconnecting with the last applied event ID](assets/websockets-and-sse/07-resume.svg)

- **Top row:** The room log still holds messages 101 through 110. The dashed boxes show messages the log has already removed under its retention policy.
- **Client A (Bob):** The green bar ends at 104. The blue bar shows 105–108 being sent from storage. Messages 109 and 110 arrive while Bob is catching up and are delivered after 108.
- **Client B:** Its cursor is 98, so it needs 99 and 100 as well. Those messages are outside this log's retention window. The server sends a **snapshot**, such as the latest page of chat messages as of 110, with cursor 110. The client replaces its local view and offers to load older history separately if it's available. The snapshot gets the client current even if some individual updates can no longer be replayed.

### Save before publishing

When Alice sends to `r9`, the server checks that she can post there. If the last stored message in `r9` was 104, the server gives her new message sequence number 105. It commits the message under `(r9, 105)` before publishing it to the hub. Another conversation can have a message 105 of its own. If the commit fails, the send fails. If the commit succeeds and the live notification is missed, replay can still read the stored message.

In a relational database, keep one row per conversation in the `rooms` table. Its `last_seq` column stores the highest message number assigned so far. For `r9`, that row starts at `last_seq = 104` in this example. The counter lives in the database, so every server sending to `r9` uses the same value.

```text
Begin transaction
    Increment rooms.last_seq for r9 and read the new value → 105
    Insert Alice's message into messages with (room_id=r9, seq=105)
Commit transaction
```

In PostgreSQL, one `UPDATE ... SET last_seq = last_seq + 1 ... RETURNING last_seq` statement increments the value and returns it. If Carol sends to `r9` at the same time, her transaction waits for Alice's update to finish. If Alice commits 105, Carol gets 106. If Alice's insert fails and the transaction rolls back, the counter goes back to 104, so Carol can use 105. Sends to other conversations update their own rows. [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED)

### What Bob sends when he subscribes

On his new WebSocket, Bob sends an application message that says `subscribe(room=r9, after=104)`. The room ID tells the server which conversation to follow. The number 104 is Bob's **last applied message**. He is asking the server to start at 105 and keep sending updates for `r9`. The server reads its own **latest stored message**, 108 in this example, to decide where this replay ends.

A client opening the chat for the first time gets its starting cursor with the initial history. If that response shows the conversation as of 108, the client asks for updates after 108. This design uses message numbers because several messages can share a timestamp. A timestamp-based cursor would need a tie-breaker that preserves the same order on every read.

### Sending missed messages before live updates

The server starts listening for new messages **before** it checks how far the stored history goes. This makes sure it hears about 109 even if 109 arrives while it's reading 105–108. The server holds 109 in a temporary buffer for Bob. **Listening for live messages and sending them to Bob are separate steps.**

![Two subscription timelines showing replay with a buffered update and live delivery with an empty replay range](assets/websockets-and-sse/11-replay-or-live.svg)

Bob receives 105 through 109 in order, even though the server saw 109 before it finished replay. If the buffer also contains a copy of 108, the server skips that copy because it already sent 108 from storage. It drains the buffer in order before switching to live delivery. For long histories, it replays in pages and checks that required messages are still available. If the buffer fills, the server restarts recovery from the client's saved position.

### When there's no replay or the history is missing

If Bob subscribes after 108 and the latest stored message is 108, he's caught up. The server has nothing to replay and can start sending live updates. Missing history is different. A client may still need earlier messages the server no longer has.

Replay reads stored messages. A regular chat messages table can serve as the history, even if the app has no separate event log. If the missing messages have expired from the replay store, the server can send a fresh view from another authoritative source. For example, send the latest chat page as it looked at message 110 with cursor 110. Bob replaces his local view and then asks for updates after 110. The page and cursor must describe the same point in time.

If the service has neither the missed messages nor a stored current view, it has nothing to replay or restore. It can start delivering future events and tell Bob that it couldn't recover the missing ones. A subscription alone cannot recover messages the service never kept.

### Saving the last message Bob added

Applying message 105 means Bob's app adds it to the local conversation. Only then can Bob's cursor advance from 104 to 105. If the app saves 105 first and crashes before adding the message, the next subscription asks for messages after 105 and skips it.

Bob ignores another copy of 105 once he has applied and saved it. If 107 arrives while his cursor is 105, he asks for messages after 105 and waits for 106. A periodic check against the server's latest stored number can also expose a missed final message. When state and cursor are persisted, save them together if possible. If they are saved separately, make adding the same message ID twice harmless.

### What Alice's confirmation means

For message 105, the three confirmations describe different steps.

| Confirmation | Who can establish it |
|---|---|
| Stored | The message service confirms its database transaction committed. |
| Applied on Bob's phone | The phone reports that it added all messages through 105 to its local conversation. |
| Read by Bob | Bob's app reports that its read-receipt rule was met, for example when 105 was visible in the open conversation. |

The phone can send an applied acknowledgement on its WebSocket or as a separate HTTP request alongside SSE. Scope it to the authenticated device and conversation, and reject positions beyond what the server sent to that device. Bob's laptop keeps its own applied position. If Alice's UI shows “delivered,” decide whether that means one of Bob's devices applied it or all of them did.

### Resuming SSE from what the app applied

Suppose EventSource parses messages 105 and 106, but Bob's app has saved only through 104 when the stream breaks. A native reconnect can send `Last-Event-ID: 106`. If the server resumes after 106, it skips two messages the app still needs. [EventSource dispatch and IDs](https://html.spec.whatwg.org/multipage/server-sent-events.html#event-stream-interpretation)

For recovery based on applied messages, let the app own the retry. Close the old EventSource, wait with backoff, then open a new one at `/rooms/r9/events?since=104&resume=applied`, using the cursor saved with the local conversation. In this mode the server uses `since` and disregards `Last-Event-ID`, even if a native retry slipped in. The server can resend a message safely because the app deduplicates by sequence. After a page reload, restore the local conversation and its saved cursor together, or load fresh history and use its cursor. Typing updates carry no new event ID and do not advance the app's chat cursor.

> [!NOTE]
> Storage IDs have their own rules. Redis Streams range reads can return only the entries that remain without reporting that earlier ones were trimmed. Check deletion and retention metadata, such as `max-deleted-entry-id` in Redis 7+, against the resume position. Kafka consumers can use `auto.offset.reset=none` to surface an invalid offset instead of resetting automatically. [Redis Streams metadata](https://redis.io/docs/latest/commands/xinfo-stream/) · [Kafka consumer configuration](https://kafka.apache.org/40/configuration/consumer-configs/#auto.offset.reset)

Track how often resumes need a snapshot. A rising share can mean clients are staying away longer than the replay window covers.

So far, one server holds Bob's connection and can publish directly to it. Once the chat needs several servers, Alice's message may be accepted by one server while Bob is connected to another. The next section follows the message across that boundary.

## 7. v5: Many servers: the log and the bus

On one server, the same process held the sockets, ran the room hub, and handled sends. With multiple servers, Alice's socket is open on edge 3 and Bob's on edge 1. Each **edge server** holds only its own open connections and send queues. A separate **message service** checks who can send, assigns message numbers, and reads or writes the shared room history. This lets the two pools scale independently.

### Open one WebSocket per device

Alice and Bob both connect to the public address at `/ws`. The load balancer forwards each handshake to an edge and keeps forwarding traffic for that connection to that edge. The phones only need the public address. The blue lines in the diagram are two separate WebSockets through the same load balancer, one for Alice and one for Bob. Alice uses hers to send messages and receive updates. [WebSocket target routing](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-target-group-attributes.html)

![WebSocket chat architecture showing connection routing, shared storage, and message delivery across edges](assets/websockets-and-sse/08-multi-node.svg)

### Follow message 105 from Alice to Bob

1. **Alice sends on her open socket.** Her app sends `send(room=r9, text="Yes.", token=m7)`. The load balancer forwards those bytes to edge 3 on the connection it already set up. Edge 3 reads the message and calls the message service internally, passing Alice's authenticated identity along with the room and text.
2. **The message service saves it.** It checks Alice's room permission, assigns sequence 105 in `r9`, and commits the message with a pending notification in an **outbox** table. Edge 3 can now send a stored confirmation back on Alice's socket. That confirms the save. Bob may still be waiting for the live update. If Alice loses the confirmation and retries with the same token, the service returns the saved result instead of assigning another sequence number. It records the token and result in the same transaction and enforces uniqueness for each sender's token within the room. [Transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)
3. **The worker publishes it.** The publisher reads the committed outbox entry and sends `(r9, 105)` and the message on topic `room:r9`. The topic is chosen from the room ID. The bus matches it to the edges subscribed to that topic.
4. **Each edge sends to its local sockets.** Edge 1 puts 105 in Bob's and Carol's send queues. Edge 3 can also send it back to Alice because she's watching `r9`. Her app can match the live copy and the stored confirmation by `(r9, 105)`, whichever arrives first. An edge with nobody watching `r9` doesn't subscribe to the topic and gets no copy.

An edge subscribes to `room:r9` when its first authorized local connection starts watching that room. The edge waits for the bus subscription to be active before taking the replay boundary from section 6. Other devices on that edge can share the subscription. When the last local watcher leaves, the edge can unsubscribe.

### Where the HTTP API fits

Login or a request to load an older page of messages can still use HTTPS. The load balancer routes those calls to HTTP handlers, which share a deployment with the message service in this example. In the main flow above, clicking Send uses the WebSocket. The send call from edge 3 to the message service stays inside the backend.

With SSE, the receive connection carries updates from the server, so the app sends `POST /rooms/r9/messages` separately. That POST and the WebSocket send handler can both reuse the same storage logic.

### What keeps the clients in sync

The shared database stores one row per message. Its key is `(room_id, seq)`, so different rooms can both have a message 105.

```text
room_id   seq   sender_id   body
r9        104   bob         "Are you there?"
r9        105   alice       "Yes."
r12       105   carol       "See you soon."
```

If Bob disconnects after 104, he can reconnect to a different edge and subscribe with `after=104`. That edge requests the missing messages from the message service, which checks access and reads the same committed history. It buffers live arrivals during replay as in section 6. Use the database primary or another read path with equivalent visibility to find the latest committed sequence.

### Keeping track of devices and presence

Bob opens `r9` on his phone and laptop. Each device keeps its own connection and cursor. They may land on different edges, and the bus can reach both without tracking individual devices. If the app also needs to look up a particular device's connection, keep a session record keyed by user and device, with the owning edge, a unique connection ID, and an expiry time.

Assume the service allows one current connection per device. Bob's phone loses its connection on edge 1 and reconnects on edge 3. Edge 3 replaces the phone's session record with the new connection ID. When edge 1 eventually cleans up, it deletes the record only if its old ID still matches. Make that check and delete one atomic operation. Renew only a matching, unexpired lease, so a delayed heartbeat from the old edge cannot renew the replacement or recreate the old session.

For a simple presence policy, Bob is **online** while any of his devices has an unexpired session. Each edge renews its session's lease while the connection meets the liveness policy. If an edge crashes, its leases expire. Losing the phone leaves Bob online if the laptop is still connected. Publish a presence change when the user goes from zero active sessions to at least one, or back to zero. Send it only to authorized watchers, such as contacts whose screens show Bob's status. Load current presence when a watcher subscribes and recheck it periodically so a missed update cannot leave Bob looking online indefinitely.

### How this compares with other chat designs

ByteByteGo and Hello Interview both use WebSocket for the chat send path in their interview designs. Hello Interview routes to user topics and keeps a pending inbox per recipient. This example routes to room topics and uses a shared room history with a cursor on each device. [ByteByteGo chat design](https://bytebytego.com/courses/system-design-interview/design-a-chat-system) · [Hello Interview WhatsApp design](https://www.hellointerview.com/learn/system-design/problem-breakdowns/whatsapp)

Slack's published send flow goes through its Webapp API, while WebSocket gateways deliver the live updates. Slack describes storing messages in Vitess. Discord describes partitioning stored messages by channel and time bucket, which is a different layout for shared conversation history. The diagram above is the tutorial's deployment, with a room topic bus and a shared message service. [Slack send and storage](https://slack.engineering/load-testing-with-koi-pond/) · [Slack live delivery](https://slack.engineering/real-time-messaging/) · [Discord storage](https://discord.com/blog/how-discord-stores-trillions-of-messages)

### Recovering when a notification is missed

Postgres, Redis Streams, Kafka, or NATS JetStream can hold replayable history, depending on how persistence and retention are configured. Redis Pub/Sub and Core NATS can carry live updates to connected subscribers. If an edge is disconnected from an at-most-once bus when 105 is published, that bus cannot replay it. The edge can still read 105 from the log. [Redis Pub/Sub delivery semantics](https://redis.io/docs/latest/develop/pubsub/#delivery-semantics) · [Core NATS](https://docs.nats.io/nats-concepts/core-nats)

If the message service crashes after committing 105, the publisher can still find its outbox entry. If the worker crashes after publishing but before marking that entry sent, it can publish 105 again. The message keeps the same room and sequence so the edge and client can recognize the duplicate.

An edge can still miss a live notification even if publication succeeded. If 106 arrives after 104, the edge can read the gap from storage. If 105 is the last message, no later event reveals the gap. Periodically compare the latest stored sequence with delivery progress for active rooms, then catch up any edge that fell behind. Bob's reconnect cursor still determines what his device needs after a disconnect.

### Sizing the edges

Measure both idle and busy connections. As an illustration, suppose an idle Go connection uses about 32 KB, including 12 KB of TLS state, 10 KB of kernel socket state and buffers, 4 KB of goroutine stacks, and 6 KB for the queue and connection record. At 200,000 connections, that is about 6.4 GB before allocator overhead and queued payloads.

If load tests show that each 64 GB edge can serve 200,000 connections at the target latency, one million connections need five edges in steady state and at least six to carry that same load after losing one. This assumes one connection per online user and even distribution. Check CPU and network traffic as well as memory, especially when a room sends to many clients.

| Setting | Tradeoff |
|---|---|
| Smaller socket buffers | Can reduce kernel memory, but can also reduce throughput on slower paths. Measure with real network conditions. |
| 64 queue slots instead of 256 | Less memory in a backlog and less room for bursts. The savings depend on which payloads are shared and how large they are. |
| Compression off | Less compression state per connection, but potentially more network traffic. |

### Scaling a busy room

Redis Cluster's classic Pub/Sub forwards messages across the cluster. Redis 7 introduced sharded Pub/Sub, which uses `SPUBLISH` to limit that traffic to the relevant shard. If you use a durable broker such as Kafka for live delivery too, measure end-to-end latency during consumer rebalances and after an edge reconnects. [Redis sharded Pub/Sub](https://redis.io/docs/latest/develop/pubsub/#sharded-pubsub) · [Kafka consumer configuration](https://kafka.apache.org/40/configuration/consumer-configs/)

In a hot room, 100,000 viewers receiving 1,000 messages per second means 100 million client deliveries per second. A tree of regional fanout servers reduces the number of destinations each upstream server sends to. The clients still receive the same total volume. Rate limits reduce the number of incoming messages. Combining replaceable updates, such as sending a single typing count, reduces the outgoing volume where the product allows it.

The architecture still needs a load test from send to display under realistic room traffic. To check the deploy requirement, verify that an acknowledged message survives the expected failure modes and is recoverable when the publisher or an edge restarts. The log lets Bob recover after his edge restarts. A deploy can still disconnect hundreds of thousands of sockets and send their reconnects to the remaining edges at once. Section 8 covers how to keep connections healthy and spread that reconnect load.

## 8. v6: Keeping connections alive, and deploying

An edge can lose Bob's connection while the room is quiet or when we deploy a new version. The edge needs to detect the first case and manage the second. In both cases Bob can reconnect to a healthy edge and resume from the last message his app applied.

### Keeping an idle connection open

A load balancer, proxy, or NAT can close a connection after it sees no qualifying traffic for a configured period. A **heartbeat** sends traffic while the room is quiet. Set its interval below the shortest relevant idle timeout, with enough margin for delay, and verify that each hop counts the traffic you send.

![An idle deadline moves when traffic arrives, while a maximum-age deadline stays fixed](assets/websockets-and-sse/06-idle-timers.svg)

In the figure, traffic at 20 seconds moves a 30-second idle deadline to 50 seconds. Traffic at 40 moves it to 70. A separate maximum age of 60 seconds still ends that example connection at 60, regardless of traffic. Check the actual load balancer mode. Google Cloud's classic external Application Load Balancer applies its backend timeout to active and idle WebSockets, while the global external mode applies that timeout to idle WebSockets and has a separate 24-hour limit for active connections. [Google Cloud WebSocket timeout rules](https://docs.cloud.google.com/load-balancing/docs/https/request-distribution#timeouts_and_retries)

With **WebSocket**, the edge can send a protocol Ping and wait for a Pong. The browser answers automatically. If the edge gets no Pong by its deadline, it closes the socket so the client can reconnect when it detects the closure. With **SSE**, the edge can flush a comment such as `: ping`. This sends traffic without calling an event handler. SSE has no Pong, so the server relies on request cancellation, write errors, or a bounded write deadline to stop a stream it can no longer serve. [WebSocket control frames](https://www.rfc-editor.org/rfc/rfc6455.html#section-5.5) · [SSE authoring notes](https://html.spec.whatwg.org/multipage/server-sent-events.html#authoring-notes)

Shorter intervals detect problems sooner but cost more traffic and client battery. At one million connections and a 20-second interval, the fleet sends about 50,000 Pings per second. At an assumed 150 bytes per round trip, that is about 7.5 MB/s **across both directions**. Measure the actual bytes and spread the schedules so the edges don't send all their heartbeats at once.

### Draining an edge before a deploy

Suppose we need to restart edge 1, where Bob's socket is open. **Draining** means taking the edge out of rotation for new connections and giving its existing clients a bounded period to move. The shared message history and outbox remain available, so messages can still be saved while Bob switches edges.

![First reconnect attempts after 200,000 sockets close, comparing fixed delay with jitter](assets/websockets-and-sse/09-reconnect-storm.svg)

The upper chart shows a sudden shutdown followed by every client retrying at the same two-second delay. The lower chart shows those same first attempts spread randomly over 30 seconds. That works out to **about 6,700 attempts per second on average**. Individual seconds can be busier. The charts use different vertical scales. A planned drain can also spread the actual closures before clients apply their retry delays.

1. **Stop new connections.** Put the edge into drain mode, mark it unready, and confirm that the load balancer has stopped routing new handshakes to it. Leave existing sockets open long enough to drain them. [Target deregistration](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-target-group-attributes.html#deregistration-delay)
2. **Close in batches.** Optionally send a `server_draining` event so clients can prepare. Close WebSockets with 1012 (service restart) or finish SSE responses. Bound the close and cleanup work by the deployment grace period. [WebSocket close code registry](https://www.iana.org/assignments/websocket/websocket.xhtml#close-code-number)
3. **Reconnect and catch up.** Clients retry after a randomized delay, authenticate again, and subscribe on a healthy edge. Bob picks up after his saved cursor. If Alice lost a stored confirmation during the restart, she can retry with the same send token from section 7.

Each reconnect may need a handshake, authentication, a replay read, and a new room subscription. Check that the remaining fleet can handle those alongside normal traffic, and cap concurrent reconnects and replay work at the server. WebSocket clients can use the backoff from section 4. With native EventSource, coordinate any app-managed retry with its built-in reconnect so the app opens only one replacement stream.

In Go, the edge must track and wait for its upgraded WebSocket connections separately. `http.Server.Shutdown` doesn't wait for them, and a `RegisterOnShutdown` callback can start the drain but doesn't make shutdown wait for it. [Go HTTP shutdown](https://pkg.go.dev/net/http#Server.Shutdown)

### Checking access on long-lived connections

Bob can stay connected after his permissions change. Check at the point where the app uses them, and remove subscriptions whose access has been revoked.

| When | Check |
|---|---|
| Open a connection | Require TLS, authenticate the session, validate browser WebSocket origins, and cap connections per user and IP. |
| Subscribe or send | Check current room access for the requested action. Validate incoming message type and size and enforce rate limits. |
| Access changes | Remove the room subscription or close the connection if the session was revoked. Set a maximum connection age if the app needs periodic reauthentication. |

For SSE, cookies and CORS follow HTTP rules. A reconnect can use the current cookie, and the server checks it on the new request.

## 9. Diagnosing live delivery

For each symptom, decide what you would measure before opening the answer.

### Mobile users disconnect after quiet periods

Cellular clients disconnect after a stretch without traffic. Busy conversations usually stay connected.

<details><summary>What to check</summary>Compare the time since the last traffic with the time since the socket opened. If quiet time predicts the drop, check idle timers along the cellular and proxy path. Set the heartbeat below the shortest measured idle timeout and verify that each hop sees it.</details>

### Active connections all expire at the same age

Bob's connection closes at the same age on every reconnect, even while messages and Pongs are arriving.

<details><summary>What to check</summary>Check maximum connection age and the exact load balancer mode. An age limit can close a busy connection. Adjust the limit if the platform allows it and spread reconnects so connections that opened together do not all return together.</details>

### Reconnects spike after a deploy

Handshake rate rises sharply on the remaining edges, followed by a rise in history reads and chat latency.

<details><summary>What to check</summary>Compare socket closures and first reconnect attempts by second. A batch of closes and a fixed client delay can create a second batch of reconnects. Drain in smaller groups, randomize client retries, and cap concurrent authentication and replay work.</details>

### Memory grows after users disconnect

The number of open sockets falls, but goroutines and room entries stay high.

<details><summary>What to check</summary>Compare live socket, writer, and room membership counts after connections close. Check whether both read and write failures cancel the connection and remove all its memberships. Make cleanup safe to run twice and verify that the bus subscription ends when the room's last local watcher leaves.</details>

### One slow client makes a room lag

Bob's send queue is full and even clients with empty queues receive updates late.

<details><summary>What to check</summary>Check whether the hub waits for Bob's socket or blocks trying to enqueue to it. Give each connection a bounded queue and offer updates without waiting. If Bob misses a stored message, recover it or reconnect from his cursor. Replaceable updates such as badge counts can keep the latest value instead.</details>

### Bob reconnects and skips a stored message

Bob's phone last applied 104. The database has 105 and 106, but the app shows 106 first.

<details><summary>What to check</summary>Compare Bob's saved cursor, the replay boundary, and the order in which the edge enqueued messages. Start buffering live updates before the history read, send the missing range in order, then release the buffer. Bob advances his cursor only after applying the next required message.</details>

### Bob stays connected but misses the last message

Message 105 is stored, Bob is still at 104, and the room goes quiet.

<details><summary>What to check</summary>Compare the database's latest room sequence with the edge's delivery progress. Check whether the publisher still has pending work or whether the edge missed a live notification. A later sequence would expose the gap. When none arrives, a periodic comparison with storage must trigger the repair.</details>

### SSE events arrive in bursts in production

The server logs a steady stream of sends. The browser receives several events together every 30 seconds.

<details><summary>What to check</summary>Compare arrival times at the backend and through the public route. Verify that the handler flushes each event. If only the proxied response arrives in bursts, check proxy buffering and compression. For nginx, see the buffering options in section 3.</details>

### A removed member still receives updates

Bob loses access to r9, but the socket he opened earlier keeps getting messages from it.

<details><summary>What to check</summary>Trace whether the edge learned about the permission change and canceled Bob's subscription. Recheck permissions on subscribe and send. For existing subscriptions, apply revocations or revalidate them within a defined period, and discard queued room updates when removing the subscription.</details>

Log connection opens and closes with the edge, transport, reason, connection age, and peak queue depth. Track replay lag and reconnect rate separately. A healthy socket count alone cannot tell you whether Bob applied message 105.

## 10. Using the design in an interview

Start with Alice and Bob on one server. Pick the transport, then follow one message all the way from Send to Bob's screen. Show where the message is saved, which edge holds each socket, and what Bob sends when he reconnects. Introduce the bus when Alice and Bob land on different edges.

| If the interviewer asks… | Explain what happens |
|---|---|
| Why WebSocket here? | Alice sends and Bob receives over their existing sockets. For server-heavy updates, SSE can use one receive stream with separate HTTP requests for user actions. |
| What happens when Alice and Bob connect to different edges? | Alice's edge passes the send to the message service. The service commits the message and outbox entry. A worker publishes by room, and each subscribed edge delivers to its local sockets. |
| Why might Alice retry a successful send? | The stored confirmation can disappear with the connection. Reuse the same idempotency token so the service can return the previous result. A stored confirmation says nothing about whether Bob applied or read the message. |
| Bob just came back online. What does he send? | His last applied sequence for the room. Buffer live arrivals while replaying from shared history. If the required history expired, send a current view with its matching cursor when available. |
| What happens when Bob is slow? | Bound his queue and keep the publisher moving. Recover missed stored messages. Replace or drop updates only when their meaning allows it. |
| How many edges do you need? | Count simultaneous device connections. Measure memory, CPU and network use under realistic fanout, then leave headroom for a failed edge and the resulting reconnects. |
| How does a deploy avoid losing messages? | Stop new connections to the draining edge, close existing ones in batches, and randomize retries. Clients resume from stored history. Measure retry and replay capacity separately from steady-state delivery. |

The same decisions show up in notifications, dashboards, live scores, and collaborative editing. The workload determines whether updates can be replaced, which history must be preserved, and whether a client needs to send frequently.

## 11. Cheat card

| Version | Remember |
|---|---|
| v0 · Polling | At one million clients, a five-second interval means 200,000 requests/s and 2.5 s average wait until the next check. Long polling replies when data arrives and can batch several messages in one response. |
| v1 · SSE | One HTTP response carries multiple events. A blank line ends each event. EventSource can reconnect with its last event ID. Client actions use separate HTTP requests. |
| v2 · WebSocket | After the upgrade, both sides can send frames on the connection. Check browser origin and assign a read loop and a write pump for each connection. |
| v3 · Hub | Look up sockets by room. Bound each send queue and offer without waiting. Recover missed stored messages and coalesce values that can be replaced. |
| v4 · Resume | Subscribe with the last applied sequence. Buffer live updates, replay through the latest committed sequence, then release the buffer in order. |
| v5 · Log and bus | Alice sends over her socket. Commit message and outbox together. Publish by room and deliver through subscribed edges. Use shared history to repair delivery gaps. |
| v6 · Operations | Heartbeats move idle deadlines and maximum age stays fixed. Drain edges in batches, spread reconnects, and resume from the client's saved cursor. |

## 12. Related Notes

- [Connections, HTTP, and RPC](01-connections-http-and-rpc.md): TCP and TLS cost, keepalive, half-open connections, and draining under these sockets.
- [Single-Threaded Servers](02-single-threaded-servers.md): the event loop that lets one edge hold hundreds of thousands of sockets.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): the durable log, offsets, and at-least-once delivery behind cursors.
- [Redis Streams and Work Queues](../13-redis/06-streams-and-work-queues.md), [Redis Cluster](../13-redis/08-redis-cluster.md#63-streams-and-pubsub), and [Redis Replication and Failover](../13-redis/07-replication-and-failover.md): Streams, Pub/Sub on a cluster, and failover behaviour.
- [CRDTs and Operational Transformation](../09-specialized-structures/04-crdts-and-operational-transformation.md): merging concurrent edits that arrive over these connections.

<a id="go-websocket-example"></a>

## 13. Go WebSocket example

The server uses [coder/websocket](https://pkg.go.dev/github.com/coder/websocket). The snippets assume the app supplies the token store, room permissions, rate limiter, hub, and chat storage. The app must authorize writes in `chat.Post` and implement `subscribeInOrder` by registering for live events before reading history, buffering those live events during replay, and releasing them in room order. Registering only after replay can miss messages published in the gap. Section 6 explains recovery.

### Connection setup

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

### Write pump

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

### Read loop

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
			s.subscribeInOrder(ctx, conn, m.Room, m.After)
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

<a id="go-sse-example"></a>

## 14. Go SSE example

Go 1.22+ with `net/http`. Register the handler as `GET /rooms/{room}/events`. The app supplies authentication, room permissions, and a hub that delivers missed events before live updates.

```go
func (s *Server) events(w http.ResponseWriter, r *http.Request) {
	user, ok := s.auth(r)
	if !ok {
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return
	}
	room := r.PathValue("room")
	if !s.acl.CanRead(user, room) {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}

	h := w.Header()
	h.Set("Content-Type", "text/event-stream")
	h.Set("Cache-Control", "no-cache")
	h.Set("X-Accel-Buffering", "no") // tells nginx not to buffer this response
	rc := http.NewResponseController(w)

	after := r.URL.Query().Get("since")
	if r.URL.Query().Get("resume") != "applied" {
		if id := r.Header.Get("Last-Event-ID"); id != "" {
			after = id
		}
	}
	sub := s.hub.Subscribe(room, after)
	defer s.hub.Unsubscribe(sub)

	write := func(msg string) error {
		if err := rc.SetWriteDeadline(time.Now().Add(10 * time.Second)); err != nil {
			return err
		}
		if _, err := io.WriteString(w, msg); err != nil {
			return err
		}
		if err := rc.Flush(); err != nil {
			return err
		}
		return rc.SetWriteDeadline(time.Time{}) // allow idle time between writes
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
		case ev, ok := <-sub.C:
			if !ok {
				return
			}
			msg = fmt.Sprintf("event: %s\ndata: %s\n\n", ev.Type, ev.JSON)
			if ev.Seq > 0 {
				msg = fmt.Sprintf("id: %d\n", ev.Seq) + msg
			}
		case <-ping.C:
			msg = ": ping\n\n"
		}
		if write(msg) != nil {
			return
		}
	}
}
```

```go
srv := &http.Server{
	Addr:              ":8080",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,
	// Leave WriteTimeout at zero for this streaming server.
	// The handler gives each write its own deadline.
}
```
