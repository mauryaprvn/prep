# WebSockets And Server-Sent Events: A Cost-First Walkthrough

## Beat 1. The connection is the unit of cost

A REST service is billed in CPU-seconds per request. A realtime edge is billed differently. The unit of cost is not a request — it is a connection that exists for hours and does almost nothing most of the time.

To make that concrete, here is what one idle WebSocket actually occupies on a Linux Go server, with tuned socket buffers and the smallest reasonable goroutine stacks:

| Component | Bytes per idle connection |
| --- | --- |
| Kernel TCP receive buffer (`SO_RCVBUF` tuned to ~4 KB) | 4,096 |
| Kernel TCP send buffer (`SO_SNDBUF` tuned to ~4 KB) | 4,096 |
| Kernel `struct sock` and TCP control state | ~2,500 |
| File descriptor table slot | ~100 |
| TLS 1.3 session state (AES-GCM, no resumption cache) | ~12,000 |
| Go goroutines: read pump + write pump, 2 KB initial stacks | ~4,000 |
| Application `Conn{}` struct (IDs, atomics, cancel func, pointers) | ~512 |
| Outbound channel buffer, 64-slot × 80-byte message | ~5,120 |
| Subscription index references (avg 4 channels) | ~600 |
| **Total per idle connection** | **~33 KB** |

Two of those rows are negotiable downward but only with engineering work. Kernel socket buffers default to ~85 KB receive and ~16 KB send on Linux — getting them to 4 KB requires `setsockopt(SO_RCVBUF, SO_SNDBUF)` per connection and an honest understanding that this caps inbound burst tolerance. The TLS row drops by ~4 KB if you compile against a userspace TLS stack designed for connection density (s2n-tls, rustls with tuned record size) rather than OpenSSL. The goroutine row stays roughly constant in Go; in Erlang it would be ~1 KB per process, which is the reason WhatsApp's 2012 numbers are so different from anything achievable in Go today.

Round to **~33 KB per idle connection.** Multiply.

| Fleet shape | Connections per edge | Memory floor at 33 KB each |
| --- | --- | --- |
| Small product, single edge | 50,000 | 1.65 GB |
| Mid-size product per regional edge | 200,000 | 6.6 GB |
| Large consumer app per edge | 500,000 | 16.5 GB |
| WhatsApp/Erlang per node (Reed, 2012) | 2,000,000 | not Go territory, calibration only |

These are floor numbers. Add 20–40% for kernel slab fragmentation, goroutine stack growth under load, and `SO_RCVBUF` autoscaling when real traffic arrives. The first conclusion follows immediately:

> An edge node's capacity is set by per-connection memory, not by per-connection CPU.

CPU is a budget you spend on heartbeats, fanout, and TLS handshakes — workloads we will price in the next beats. Memory is a budget you spend on *every connection, all the time, whether it does anything or not.* That asymmetry is why a realtime edge does not look like a REST server even when the same team built both.

There is a second meter no per-connection table captures: bytes on the wire per idle minute.

A WebSocket ping is a 2-byte frame header plus 4-byte client mask plus 0-byte payload. A pong is 2 bytes. Wrap both in a TLS 1.3 record — that adds 5 bytes of record header plus 16 bytes of AEAD tag per record. Conservatively, one ping/pong round trip is ~50 bytes of ciphertext on the wire. At a 20-second heartbeat that is **150 bytes per minute per idle connection.**

For SSE the heartbeat is a comment line `: heartbeat\n\n` — 13 bytes plaintext, ~35 bytes after TLS framing, sent every 20 seconds. That is **~105 bytes per minute per idle connection.**

Multiply again. For one million idle connections, heartbeats alone produce:

- WebSocket fleet: 150 MB/minute = **9 GB/hour** of pure heartbeat egress
- SSE fleet: 105 MB/minute = **6.3 GB/hour** of pure heartbeat egress

That number is why "just make the heartbeat 5 seconds, it's cheap" is the wrong instinct at scale. A 4× shorter heartbeat is a 4× larger egress bill before a single product byte is sent.

The third meter is reconnects per deploy. A rolling restart is a controlled outage of every connection on a node. If an edge holds 200,000 sockets and the deploy closes them in 60 seconds, that one node emits **~3,300 disconnects per second.** Each client then re-handshakes — TLS handshake CPU, replay reads from the durable log, subscription index writes — against the nodes still in rotation. A naive deploy turns the fleet into a self-DDoS.

These three meters — **bytes per idle connection, bytes per idle minute, reconnects per deploy** — are the meters this document treats as primary. Every later design choice (heartbeat interval, queue cap, drain order, durable-vs-live split, cursor retention) is justified by what it does to one of those three.

---

## Beat 2. What the wire actually looks like

We just priced WebSocket and SSE traffic to the byte. Now look at those bytes directly. Everything in later beats — masking rules, max-message-size caps, SSE proxy buffering — descends from this layer.

### 2.1 WebSocket: upgrade then frames

A WebSocket begins as a normal HTTP/1.1 GET with two headers that change everything:

```
GET /ws HTTP/1.1
Host: edge-17.example.com
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
Sec-WebSocket-Version: 13
Origin: https://app.example.com
```

The server replies `101 Switching Protocols` with a derived `Sec-WebSocket-Accept` header. The derivation is deterministic and unauthenticated — it exists only to make accidental protocol confusion impossible, not to provide security:

```
accept_value = base64( SHA1( client_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11" ) )
```

For the client key above, the literal SHA-1 input is the 60-byte string `dGhlIHNhbXBsZSBub25jZQ==258EAFA5-E914-47DA-95CA-C5AB0DC85B11`, the SHA-1 output is `b3 7a 4f 2c c0 62 4f 16 90 f6 46 06 cf 38 59 45 b2 be c4 ea`, and the base64 of that is `s3pPLMBiTxaQ9kYGzzhZRbK+xOo=`. Anyone holding the client key can compute it. Authentication still lives in cookies, bearer tokens, or short-lived connect tokens — never in `Sec-WebSocket-Accept`.

After `101`, the socket is no longer HTTP. Every byte from here on is framed.

The frame header is short. The minimum is 2 bytes; the maximum with extended length and client mask is 14 bytes.

![WebSocket frame header bits](./assets/websockets-sse-internals-production/02-frame-bits.svg)

Field meanings, in the order they appear:

| Field | Bits | Meaning |
| --- | --- | --- |
| FIN | 1 | 1 = final fragment of a message; 0 = more frames follow |
| RSV1/2/3 | 1 each | Reserved for extensions (compression). 0 unless negotiated |
| Opcode | 4 | 0x1 text, 0x2 binary, 0x8 close, 0x9 ping, 0xA pong, 0x0 continuation |
| MASK | 1 | 1 on client→server, 0 on server→client |
| Payload length | 7, 7+16, or 7+64 | 0–125 inline; 126 means next 16 bits hold length; 127 means next 64 bits hold length |
| Masking key | 32 | Present iff MASK=1 |
| Payload | variable | XOR-masked with the key when MASK=1 |

Masking is one of the more confusing parts of the spec for engineers who haven't seen the wire. It is not encryption — TLS does that one layer up. It exists to make browser-originated traffic look distinguishable to legacy intermediaries that might otherwise mistake the bytes for an HTTP request and respond incorrectly. The transformation is:

```
masked[i] = payload[i] XOR mask_key[i mod 4]
```

Server-to-client frames are *not* masked. That asymmetry is why a server-side frame for a 5-byte text payload is exactly 7 bytes on the wire (2-byte header + 5-byte payload), while the client-to-server version of the same message is 11 bytes (2-byte header + 4-byte mask + 5-byte masked payload). The heartbeat numbers in Beat 1 used these counts.

Fragmentation lets a sender split a logical message across multiple frames (FIN=0 on all but the last). Most libraries reassemble fragments before your code sees the message, which means **the library, not your handler, decides the maximum buffered fragment size.** Set that cap explicitly. The default in many libraries is "unbounded until something OOMs."

Close frames carry a 2-byte status code followed by an optional UTF-8 reason. Codes worth distinguishing in production:

| Code | Name | When to use |
| --- | --- | --- |
| 1000 | Normal closure | Client or server done; do not reconnect aggressively |
| 1001 | Going away | Drain or page navigation |
| 1008 | Policy violation | Auth, origin, rate, ACL failures |
| 1009 | Message too big | Frame exceeded configured cap |
| 1011 | Internal error | Server bug; client should retry with jitter |
| 1012 | Service restart | (Non-standard but widely used) deploy drain |
| 1013 | Try again later | Backpressure, capacity shed |

A close code is the cheapest debugging signal you will ever ship. A fleet that closes everything as 1000 cannot tell normal disconnects from a bad deploy.

### 2.2 SSE: a long HTTP response, no upgrade

SSE is dramatically simpler on the wire. The browser sends:

```
GET /events HTTP/1.1
Host: edge-17.example.com
Accept: text/event-stream
Last-Event-ID: 4f2a-019c
```

The server keeps the response open and streams text:

```
HTTP/1.1 200 OK
Content-Type: text/event-stream
Cache-Control: no-cache, no-transform
X-Accel-Buffering: no

id: 4f2a-019d
event: message
data: {"room":"r9","from":42,"text":"hey"}

: heartbeat

id: 4f2a-019e
event: message
data: {"room":"r9","from":17,"text":"yo"}

```

The grammar has five line types and a record terminator:

| Line prefix | Meaning |
| --- | --- |
| `id: <token>` | Sets the cursor the browser remembers and sends back as `Last-Event-ID` on reconnect |
| `event: <name>` | Dispatch type for `addEventListener` on the client |
| `data: <utf8>` | Event payload; multiple `data:` lines in one record are joined with `\n` before dispatch |
| `retry: <ms>` | Suggested reconnect delay |
| `: <text>` | Comment, used as heartbeat or path-keepalive |
| blank line | End of one event record |

That is the entire spec. There is no binary frame, no opcode, no mask, no fragmentation. A 35-byte chat message becomes ~70 bytes on the wire after `id:`/`event:`/`data:` framing, then ~90 bytes after TLS, then whatever HTTP/2 HPACK does to the headers if the response is multiplexed.

Three line-protocol gotchas survive the simplicity:

1. **Embedded newlines must be escaped or split across multiple `data:` lines.** A raw `\n` inside a `data:` line is a record terminator if it is followed by another `\n`. Most servers JSON-encode the payload to dodge this entirely.
2. **The `id:` field is the entire replay contract.** A client that drops a connection will reconnect with the last `id:` it dispatched. If your server never emits `id:` lines, you have an unframed log, not a replayable stream.
3. **Heartbeat comments are not optional.** Without them, the response stalls long enough for some intermediary in the path to declare the connection dead — a problem we will price in Beat 12.

### 2.3 The wire-format conclusion

WebSocket gives you a framed bidirectional pipe with almost no semantics above the frame. SSE gives you a one-way text stream with a built-in cursor and reconnect loop, no binary, no client→server channel. Everything else in this document — connection lifecycle, fanout, drain — sits on top of one of these two wire formats and is the same in shape regardless of which you picked. The choice between them is therefore an *obligation* choice, not a capability choice. We will return to it in Beat 15 after the full machinery is on the page.

---

## Beat 3. Where the 33 KB comes from, and how to drop it

Beat 1 stated a number. This beat earns it. Each row in the per-connection memory table corresponds to a knob, an inspection, or a library choice.

![Memory breakdown of one idle connection](./assets/websockets-sse-internals-production/03-memory-breakdown.svg)

### 3.1 Kernel TCP buffers

Linux defaults are designed for throughput on bulk transfers, not for connection density. Check yours:

```
$ sysctl net.ipv4.tcp_rmem net.ipv4.tcp_wmem
net.ipv4.tcp_rmem = 4096 131072 6291456
net.ipv4.tcp_wmem = 4096 16384 4194304
```

The triple is `min default max`. Default receive is 128 KB, default send is 16 KB. With autoscaling enabled (`net.ipv4.tcp_moderate_rcvbuf=1`, the default), the receive buffer can grow up to 6 MB under bandwidth-delay product pressure. For an edge that holds 200,000 mostly-idle WebSockets, *one* connection that opens a large receive buffer and never closes it costs you 6 MB you didn't budget for.

The fix is per-socket explicit sizing right after accept:

```go
func tuneSocket(rawConn syscall.RawConn) error {
    var sockErr error
    err := rawConn.Control(func(fd uintptr) {
        s := int(fd)
        // 4 KB each. The kernel doubles your value for bookkeeping;
        // it will report 8192 from getsockopt.
        sockErr = errors.Join(
            syscall.SetsockoptInt(s, syscall.SOL_SOCKET, syscall.SO_RCVBUF, 4096),
            syscall.SetsockoptInt(s, syscall.SOL_SOCKET, syscall.SO_SNDBUF, 4096),
        )
    })
    if err != nil { return err }
    return sockErr
}
```

The tradeoff is explicit: a 4 KB receive buffer can hold roughly two MTU-sized TCP segments. A client that bursts more than that in one RTT will pause until the application drains. For a WebSocket carrying short chat-shaped messages this is fine. For a WebSocket carrying file chunks or large state diffs, it is wrong — use a larger buffer on those routes.

Confirm the kernel is actually honoring your tuning by sampling `/proc/net/sockstat` and `ss -m`:

```
$ ss -m sport :443 | head -4
ESTAB 0 0 10.1.0.17:443 10.4.2.88:51022
 skmem:(r0,rb8192,t0,tb8192,f0,w0,o0,bl0,d0)
```

`rb` and `tb` are the actual receive/send buffer sizes — both 8192 here because the kernel doubled the 4096 we asked for. If `rb` is reported in the hundreds of KB, autoscaling is overruling your `setsockopt`.

### 3.2 TLS session state

A TLS 1.3 session with AES-256-GCM holds: two 32-byte traffic keys, two 4-byte sequence counters, the handshake transcript hash (32 bytes), the AEAD context (~256 bytes per direction in OpenSSL), the read buffer (configurable, 16 KB default), and the write buffer (configurable, 16 KB default). The read/write buffers dominate.

The single biggest per-connection win on the TLS row is *not* changing TLS libraries — it is configuring smaller record sizes and disabling speculative buffering. With OpenSSL 3 you can set:

```c
SSL_CTX_set_max_send_fragment(ctx, 4096);  // smaller TLS records
SSL_CTX_set_split_send_fragment(ctx, 4096);
```

This brings the per-connection TLS footprint to ~8 KB at the cost of slightly worse throughput per record (more AEAD overhead amortized over less data). For chat-shaped traffic the throughput cost is invisible. For file transfer it is not.

If your TLS stack is Go's `crypto/tls`, your control is coarser — you can pool TLS connection state via the standard library's session ticket cache, but per-connection record buffer sizing is not directly exposed. Most large Go realtime fleets either accept the higher TLS row or terminate TLS in a sidecar (Envoy, HAProxy, nginx) tuned independently.

### 3.3 Go goroutines and the read/write pump pair

Each connection in the canonical design has two goroutines: one blocked in `c.Read()`, one selecting on the outbound queue and a heartbeat ticker. Each goroutine starts with a 2 KB stack and grows by doubling.

Verify the assumption at runtime:

```go
var ms runtime.MemStats
runtime.ReadMemStats(&ms)
// ms.StackInuse / runtime.NumGoroutine() is the average live stack
```

Under steady idle load this number should sit between 2 KB and 4 KB. If it climbs, you have a hot path that deep-recurses or a JSON decoder allocating large stack frames. The fix is usually to pre-size decoders (`json.Decoder` with a buffered reader) and avoid synchronous panics inside the pump.

A more aggressive design folds the two pumps into one goroutine using `net.Conn` deadlines instead of `context` cancellation — this halves the goroutine count and removes one of the two 2 KB stacks. The cost is more careful error handling: a single goroutine has to multiplex read deadlines, write deadlines, ping timers, and outbound queue selects. Most teams keep the two-pump shape because it is easier to reason about; teams running >500k connections per node usually fold.

### 3.4 The outbound queue is part of idle cost

A common `chan OutboundMessage` of capacity 256 with an 80-byte message struct allocates the entire 20 KB ring buffer on channel creation, whether the connection ever sends a message or not. That is large.

Two cheaper shapes:

1. **Smaller capacity (32 or 64).** A 64-slot ring with the same struct is 5 KB. The Beat 1 table assumes this.
2. **Slice-plus-cond.** Replace the channel with a `sync.Mutex` + `*[]OutboundMessage` + `sync.Cond`. The slice grows lazily, so an idle connection costs the slice header (24 bytes) and nothing else. The cost is more code; the win is that idle connections become truly cheap.

For shapes where the vast majority of connections will *receive* messages but not bursty ones, capacity 32 is usually right. If your slow-consumer policy is "drop and close" (Beat 7), you do not need a deep queue; you need a clear threshold.

### 3.5 Subscription index references

Each connection appears in `connByID`, in `userToConns[user]`, and in `channelToConns[ch]` for each channel it subscribes to. Map entries in Go are not free — a `map[ConnID]struct{}` with 1 entry consumes ~80 bytes on the entry plus the bucket overhead. Four subscriptions ≈ 600 bytes.

This number is small per connection and large per fleet: 600 bytes × 200,000 connections = 120 MB of pure index. Shard the hub (Beat 6) so that map is split across cores; otherwise the writes during fanout become a lock-contention hotspot before they become a memory problem.

### 3.6 The tuning ladder, ordered by payoff

| Knob | Payoff per connection | Risk |
| --- | --- | --- |
| `SO_RCVBUF`/`SO_SNDBUF` to 4 KB | -160 KB (vs. autoscaled max) | Inbound burst capped |
| TLS record size 4 KB | -8 KB | Slightly worse throughput per record |
| Outbound queue 64 instead of 256 | -15 KB | Lower burst absorption |
| Fold read/write into one goroutine | -2 KB | More complex error paths |
| Sidecar TLS termination | -12 KB (in the Go process) | Extra hop, extra ops surface |

A team tuning from "default Go server" to "33 KB idle" follows roughly this ladder. The conclusion is that the 33 KB number is not a Go limitation — it is an engineering result.

---

## Beat 4. The second meter: idle CPU and where it goes

Memory is the capacity ceiling. CPU is the operational ceiling. They fail differently — memory failures look like OOM kills, CPU failures look like p99 heartbeat-pong latency climbing 30 seconds before any disconnect appears.

Break down what an idle edge actually does per minute, per million connections.

![CPU breakdown of an idle edge](./assets/websockets-sse-internals-production/04-cpu-breakdown.svg)

### 4.1 TLS handshakes

A new connection costs one TLS handshake. On modern x86 with AES-NI and ECDHE-X25519 + Ed25519, a TLS 1.3 handshake is ~0.5 ms of server CPU. With ECDHE-P256 + RSA-2048 (still common because of cert lifecycles), it is ~3 ms — six times more.

At steady state, handshakes only happen on first connect or on reconnect. A healthy fleet sees a handshake rate equal to the *churn rate* — disconnects per second, which for a 200k-socket node with a 30-minute average session life is ~110 handshakes/sec. That is 55 ms of CPU per second per node at 0.5 ms each, or ~5.5% of one core. Tolerable.

During a deploy or a reconnect storm, the handshake rate spikes. A node receiving 5,000 reconnects/sec at 0.5 ms each is spending 2.5 cores on TLS handshakes alone. At 3 ms each (RSA), 15 cores. This is the most common reason a deploy that "should be safe" causes p99 connect latency to balloon. Mitigations in priority order:

1. **TLS 1.3 with X25519 key exchange and Ed25519 or ECDSA-P256 certs.** Free win, no downside.
2. **TLS session resumption.** A resumed handshake is ~10× cheaper. The cache lives in the server (stateful resumption) or on the client (stateless resumption with session tickets). Stateful resumption requires either node affinity or a shared resumption store; stateless avoids that but trades replay risk on 0-RTT. For deploy spikes, stateless tickets are the better default.
3. **TLS termination at a sidecar with a much larger CPU budget.** Moves the spike out of your application's runtime but adds an extra hop.

### 4.2 Heartbeat encrypt/decrypt

Every 20 seconds, every connection generates a TLS record containing a ping or a comment. AES-GCM at ~5 GB/s on modern x86 means encrypting a 50-byte record takes ~10 nanoseconds. At one million connections that is 10 ms of CPU per heartbeat cycle, distributed across the cycle as the timer wheel fires. **Negligible per record, real per fleet but not dominant.**

The dominant cost on the heartbeat path is not crypto — it is the kernel-side scheduler wakeups and the Go runtime's epoll loop processing one million timer expirations every 20 seconds. Go's `time.Ticker` per connection is the wrong shape at this density. Two cheaper alternatives:

- **Hierarchical timer wheels in user space.** Bucket connections by which 20-second slot their next ping lands in, and walk the bucket once per second. This collapses one million `time.Ticker` goroutines into one timer goroutine plus per-connection metadata.
- **Group heartbeats per connection-pump shard.** If the hub is sharded into 256 buckets (Beat 6), each shard has one timer goroutine that emits pings for all its connections. Fewer goroutines, fewer wakeups, same protocol behavior.

Per-million-connection idle CPU after these mitigations sits at roughly **8–12% of a 32-core node** — most of it spent in kernel-side `epoll_wait`, TLS record framing, and goroutine scheduling, with crypto a minor contributor.

### 4.3 Garbage collection on a connection fleet

A Go process holding 200,000 connections with ~5 KB of live application heap per connection has roughly 1 GB of live application heap, not counting goroutine stacks or pooled buffers. Live heap drives GC pause time. With Go 1.22+ pacing, p99 GC pause on a 1 GB live heap is ~0.5–1 ms — fine for chat, occasionally visible on a financial blotter.

Two design moves keep this under control:

1. **Pool outbound message buffers.** Allocating a `[]byte` per outbound message at fanout rate creates GC pressure proportional to message rate × subscriber count, which is the worst possible shape. Use `sync.Pool` keyed by size class.
2. **Keep the connection struct flat.** Pointers in `Conn{}` increase the marking work GC does per cycle. Inline `atomic.Int64` and `time.Time` rather than `*atomic.Int64` and `*time.Time`.

### 4.4 What this means for capacity planning

Putting the three idle costs together, an edge node tuned to the recipes above can carry **roughly 5,000 connections per GB of RSS and per 5% of one CPU core**, sustained, on commodity Linux. A 32-core node with 64 GB of RAM lands in the 200k–500k range depending on traffic shape and how aggressive the TLS row tuning was. Memory remains the ceiling; CPU only becomes the ceiling during reconnect storms, which we will price in Beat 11.

---

## Beat 5. The lifecycle of one connection

Up to here we have priced what a connection costs. Now we look at what a connection *is* on the server side — the state it owns, the transitions that free it, and the invariant that says "exactly one cleanup, no matter how the connection ends."

![Connection state machine with ownership annotations](./assets/websockets-sse-internals-production/05-state-machine.svg)

Five states, each defined by what it owns and what it must release before leaving:

| State | What it owns | What ends it |
| --- | --- | --- |
| **Handshake** | Accepted TCP+TLS socket, no app indexes yet | Auth check passes (→ Live) or fails (→ Closed) |
| **Live** | Read+write pumps, hub entries (`connByID`, `userToConns`, `channelToConns`), heartbeat ticker | Read error, write error, missed pong, drain signal, ACL revocation |
| **Suspect** | Same as Live, but `LastPong` is older than threshold | Pong arrives (→ Live) or grace period expires (→ Closed) |
| **Draining** | Same as Live, but new subscriptions are rejected and a close-after-flush timer is running | Outbound queue empties or timer fires (→ Closed) |
| **Closed** | Nothing | Terminal |

The bug to avoid is "the socket has gone but the hub still has entries." Every transition into Closed runs the same cleanup path:

```go
func (h *Hub) remove(connID ConnID) {
    shard := h.shardFor(connID)
    shard.mu.Lock()
    defer shard.mu.Unlock()

    c, ok := shard.connByID[connID]
    if !ok { return } // already removed; this is the idempotent guard

    delete(shard.connByID, connID)

    if peers := shard.userToConns[c.UserID]; peers != nil {
        delete(peers, connID)
        if len(peers) == 0 { delete(shard.userToConns, c.UserID) }
    }
    for ch := range shard.connToChannels[connID] {
        if set := shard.channelToConns[ch]; set != nil {
            delete(set, connID)
            if len(set) == 0 { delete(shard.channelToConns, ch) }
        }
    }
    delete(shard.connToChannels, connID)
    c.Cancel() // unblock the read pump if it's still waiting
    close(c.Send) // unblock the write pump
}
```

Two properties matter:

1. **Idempotence.** Three paths might call `remove`: the read pump on EOF, the write pump on write error, and the drain controller. The `if !ok { return }` is what makes the function safe to call from any of them without coordination.
2. **Goroutine unblock.** A connection that disappears from the hub but whose pumps are still parked on `c.Read()` is a goroutine leak. Cancel the context (unblocks read in libraries that respect it) and close the send channel (unblocks the write pump's `select`).

The Suspect state is the cheapest way to catch half-open connections. A pong is expected within ~5 seconds of every ping. If it doesn't arrive, mark the connection Suspect, keep the indexes in place, and try one more ping with a tighter timeout. If that also fails, transition to Closed. This avoids the much more expensive failure mode where a TCP-level retransmit-and-RST cycle takes minutes to surface a dead path.

---

## Beat 6. The hub: indexes that the fanout path reads

The connection is one object. The hub is the data structure that lets fanout find which connections care about an event. Its shape is dictated by three access patterns:

- **Publish to a channel** → find all `connID` for that channel → push.
- **Deliver to a user** (notification, force-logout) → find all `connID` for that user.
- **Connection closes** → remove it from every index.

The natural shape is four maps:

![Hub index layout and sharding](./assets/websockets-sse-internals-production/06-hub-indexes.svg)

```go
type Shard struct {
    mu             sync.RWMutex
    connByID       map[ConnID]*Conn
    userToConns    map[UserID]map[ConnID]struct{}
    channelToConns map[ChannelID]map[ConnID]struct{}
    connToChannels map[ConnID]map[ChannelID]struct{}
}

type Hub struct {
    shards [256]*Shard
}

func (h *Hub) shardFor(id ConnID) *Shard {
    return h.shards[fnv32(string(id))%256]
}
```

`connToChannels` is the reverse index used only at close time. It costs memory for a write-once, read-once pattern, and you might be tempted to drop it. Don't: without it, removing a connection requires scanning every channel in `channelToConns` to find ones that contain it. With 50,000 channels and 200,000 connections, that's a scan you cannot afford on every disconnect.

### Why shard

A single mutex around all four maps starts contending at low connection counts on a multi-core box. The math: if every fanout event takes 10 µs of write-lock time and you have one such event per millisecond per channel, three or four hot channels saturate one mutex. Sharding to 256 buckets makes the contention per-shard, and FNV hashing of `connID` spreads load evenly because connection IDs are random.

256 is not magic — it is "enough that random hashing rarely collides on the same shard under realistic load, but small enough to enumerate all shards during a drain or a fleet-wide scan." 64 is usually fine; 1024 is the upper end before per-shard mutex overhead starts to dominate.

### What sharding does *not* solve

Sharding by `connID` evenly distributes connections, but **fanout on a channel still touches every shard that has subscribers for that channel.** A 200,000-subscriber room scattered uniformly across 256 shards still requires 256 shard locks per publish. The fix at that scale is not more sharding — it is *channel-level* affinity, which we handle in Beat 10 with fanout trees.

Cap subscriptions per connection. A 200-channel cap per connection prevents a single misbehaving client from turning every publish into a 50,000-channel scan. The cap is enforced inside `subscribe`:

```go
func (s *Shard) subscribe(conn *Conn, ch ChannelID) error {
    s.mu.Lock()
    defer s.mu.Unlock()
    if len(s.connToChannels[conn.ID]) >= 200 {
        return ErrTooManySubscriptions
    }
    if s.channelToConns[ch] == nil {
        s.channelToConns[ch] = make(map[ConnID]struct{})
    }
    if s.connToChannels[conn.ID] == nil {
        s.connToChannels[conn.ID] = make(map[ChannelID]struct{})
    }
    s.channelToConns[ch][conn.ID] = struct{}{}
    s.connToChannels[conn.ID][ch] = struct{}{}
    return nil
}
```

The cap is also a security control. Long-lived endpoints turn one HTTP request into long-lived memory, file descriptors, goroutines, and index entries — every dimension needs a ceiling.

---

## Beat 7. The write pump is the backpressure boundary

A WebSocket library's first rule is "do not write concurrently from multiple goroutines." The natural consequence is the write pump pattern: fanout pushes messages into a bounded per-connection queue, and one goroutine drains the queue to the socket.

That queue is the boundary where fast publishers meet slow consumers.

![Write pump with bounded queue and event-class policy](./assets/websockets-sse-internals-production/07-queue-policy.svg)

The non-blocking offer:

```go
var ErrSlowConsumer = errors.New("slow consumer")

func (c *Conn) Offer(msg OutboundMessage) error {
    select {
    case c.Send <- msg:
        return nil
    default:
        return ErrSlowConsumer
    }
}
```

Now: what does fanout do when `Offer` returns `ErrSlowConsumer`? The answer depends on the *event class*. The single most common bug in realtime systems is treating every message the same.

| Event class | Policy on full queue | Why |
| --- | --- | --- |
| Chat message ID | Drop live, do not close; client replays on reconnect | Durable log owns correctness; closing makes things worse |
| Notification badge count | Coalesce to latest; replace the head of the queue | Intermediate counts have no product value |
| Typing indicator | Drop silently | Ephemeral by definition |
| Cursor position | Replace the per-actor entry in the queue | Older positions are stale |
| Presence change | Coalesce per user; deliver only state transitions | Avoid heartbeat-driven echo |
| Payment state change | Never trust the socket alone; UI must also poll the source of truth | Critical state must be queryable |

The fanout code needs to route by class:

```go
func (h *Hub) fanout(ch ChannelID, ev Event) {
    subs := h.snapshotSubscribers(ch) // copy under RLock, release before pushing
    for _, conn := range subs {
        switch ev.Class {
        case ClassDurable:
            if err := conn.Offer(ev.AsMessage()); errors.Is(err, ErrSlowConsumer) {
                metrics.DroppedDurable.Inc()
                // do NOT close; client will replay via cursor
            }
        case ClassCoalesce:
            conn.OfferCoalesced(ev.Key, ev.AsMessage())
        case ClassEphemeral:
            _ = conn.Offer(ev.AsMessage()) // best-effort, no metric noise
        }
    }
}
```

`OfferCoalesced` requires a different queue shape — a slice indexed by `ev.Key` so that pushing a newer entry overwrites the older one. This is more code than a channel, but it is the right shape for badges, cursors, and presence.

The invariant to keep on a sticky note:

> The socket queue is a delivery cache. It is not the source of truth.

Every later beat depends on this. The durable log (Beat 8) is the source of truth. The live bus (Beat 8) is a wake-up hint. The socket queue is a per-connection smoothing buffer. If your design assumes the queue is durable, replay will not save you when a connection drops mid-message.

---

## Beat 8. Two paths: durable log and live bus

A production realtime system has two delivery paths because they have different jobs.

![Durable log and live bus split](./assets/websockets-sse-internals-production/08-durable-vs-live.svg)

**The durable log** owns ordering, replay, and audit. For chat, it is a per-channel append-only log (Kafka topic, Redis Stream, or a database table partitioned by channel). For notifications, it is a per-user inbox. The contract: once a write returns success, the event is recoverable within the retention window.

**The live bus** owns low-latency wake-up. It carries event *IDs* and channel *IDs*, not payloads. The contract: when a publisher emits, every interested edge gets a hint within a few hundred milliseconds. The live bus is allowed to lose events. If it loses one, the durable log fills the gap when the client reconnects.

The two paths differ in every important property:

| Property | Durable log | Live bus | Socket queue |
| --- | --- | --- | --- |
| Carries | Full event or pointer to payload | Event ID + channel ID + minimal hint | Outbound delivery attempt |
| Loss allowed? | No, within retention | Yes, replay covers | Yes, replay covers |
| Optimized for | Replay, ordering, audit | Wake-up latency | Per-connection smoothing |
| Typical tech | Kafka, Redis Streams, RDBMS | Redis Pub/Sub, NATS, mesh | In-memory channel/slice |

The end-to-end write path becomes:

```
1. Validate command + authorize.
2. Append event to durable log; receive server-assigned ID (e.g., room:9:00000103).
3. Commit the source-of-truth mutation if separate.
4. Publish (channel_id, event_id) on the live bus.
5. Each subscribed edge receives the hint, fetches the event from cache or durable log,
   and pushes to local subscribers via fanout (Beat 7).
6. Offline subscribers see the event on next reconnect via cursor replay (Beat 9).
```

The classic mistake is publishing the full payload on Redis Pub/Sub and treating it as both live bus and durable log. That works in a demo. In production, when Redis fails over for ten seconds, every event published during the failover disappears — and there is no recovery path. The split makes the failure mode survivable: live bus down means live events are slow, not lost.

The reverse mistake is making the durable log carry the live wake-up. Kafka is durable but its consumer-group latency is wrong shape for live fanout. You want sub-100 ms wake-up for online users and you want every event to be in the durable log; you do not want to couple those two requirements into one technology.

The event ID is the bridge. The live bus carries IDs cheaply. The durable log makes IDs meaningful.

---

## Beat 9. Cursors: what makes "while you were away" work

Cursors are the contract that turns "I can push while you're online" into "here is what you missed while you weren't." Without a cursor, your realtime system is a best-effort broadcast.

![SSE resume with Last-Event-ID](./assets/websockets-sse-internals-production/09-sse-resume.svg)

The cursor shape depends on the delivery topology:

| Shape | Example | Best for | Trap |
| --- | --- | --- | --- |
| Per-channel offset | `room:9:00000103` | Chat, collaboration, dashboards | Client must track many cursors |
| Per-user inbox offset | `user:42:88491` | Notifications, direct messages | Fanout storage multiplies (one inbox per user) |
| Partition offset | `p12:881991` | Kafka-like logs | Mapping partition → channel is extra work |
| Timestamp | `2026-05-26T10:00:00.123Z` | Human debugging only | Clock skew + tie-breaking ambiguity |

A "global monotonic ID" sounds simpler than per-channel offsets but is almost always a trap: it forces all writers through a single sequencer, which is a scaling bottleneck. **Order within a channel, user inbox, or partition is sufficient.**

### Client-side behavior

```
1. Receive event with ID 103.
2. Apply event idempotently (the apply must be safe to repeat).
3. Persist cursor = 103 AFTER the apply succeeds.
4. On reconnect, send Last-Event-ID: 103 (or `?after=103` for WebSocket).
5. Deduplicate any repeated ID seen in the replay.
```

Step 3 — "persist after apply" — is the detail that matters. The alternative ordering (persist cursor, then apply) leaves a window where a crash after persist but before apply makes the event invisible forever. Persist-after-apply means a crash after apply but before persist causes one duplicate event on reconnect, which idempotency absorbs. **Replay-and-dedupe is always safer than skip.**

### Server-side resume

```go
func resume(ctx context.Context, store EventStore, userID UserID, lastID string) ([]Event, ResumeKind, error) {
    if lastID == "" {
        return nil, ResumeFresh, nil
    }
    events, err := store.ReplayAfter(ctx, userID, lastID)
    if errors.Is(err, ErrCursorTooOld) {
        return nil, ResumeSnapshot, nil // client must fetch a snapshot, then resume from snapshot cursor
    }
    if err != nil { return nil, 0, err }
    return events, ResumeReplay, nil
}
```

The three resume outcomes are the three states the client must handle:

- **Fresh** — no cursor; start streaming live.
- **Replay** — cursor is within retention; deliver missed events, then attach to live.
- **Snapshot** — cursor is older than retention; client must fetch a fresh snapshot (HTTP GET of current state), then resume.

### The retention SLO

The single most important realtime metric most teams don't track:

```
cursor_too_old_rate = (reconnects forced to snapshot) / (total reconnects)
```

If this rate is rising, your replay window is too short for your reconnect patterns. The usual culprit is mobile clients backgrounded for longer than retention. Three options:

1. Increase retention. Cheap if storage is cheap, expensive if the durable log is in RAM.
2. Build a snapshot endpoint that the client can fetch on snapshot resume. Required eventually anyway.
3. Accept visible gaps. Honest, sometimes correct, must be a product decision not a default.

Pretending the metric does not exist is how teams ship "mostly realtime" products that lose chat messages on bad networks and never know.

---

## Beat 10. Fanout at scale: when local maps stop being enough

Beat 6 sized the per-connection cost of fanout: a map lookup, a non-blocking offer per subscriber. On a single edge with a few thousand subscribers per channel, that is fine. The scaling problem arrives when one channel has *hundreds of thousands* of subscribers spread across many edges.

A WhatsApp group capped at 1,024 members never hits this. A broadcast channel, a livestream chat, or a workspace announcement does.

![Fanout tree for hot channels](./assets/websockets-sse-internals-production/10-fanout-tree.svg)

### The naive options and their failure modes

**Publish to every edge, filter locally.** Simple, works for small fleets. At 100 edges and 1,000 events/sec on the live bus, every edge receives 1,000 events/sec it doesn't care about and does a map miss on each. CPU dominated by useless work.

**Channel-to-edge registry.** Each edge registers interest in the channels it has subscribers for. The live bus routes only to interested edges. Better, but the registry becomes a hot data structure when channels are short-lived (chat rooms, ad-hoc collaboration sessions).

**User-to-edge registry.** Direct user events (notifications, force-logout) route by user ID. The registry is more stable but multi-device users complicate it: one user can be on three edges simultaneously.

### Fanout trees for hot channels

For channels with very large subscriber sets, neither flat strategy scales. The shape that does is a tree:

```
publisher
  └── live bus (channel-level topic)
        └── regional aggregator (one per region per hot channel)
              └── edge (one per data center per hot channel)
                    └── connection (one per local subscriber)
```

Each layer fans out by a bounded factor (8–32). A 200,000-subscriber channel split into a tree of depth 4 with fanout 30 means each aggregator handles only ~7,000 downstream targets — well within map-lookup cost.

The tradeoff: trees introduce latency proportional to depth. A 4-layer tree adds 3 hops. At ~100 µs per hop in-region, that is fine for chat (acceptable end-to-end is 200–500 ms). For a low-latency dashboard, two layers is the limit.

### What promotes a channel to "hot"

You don't pre-build trees for every channel — most channels never need them. The trigger is a subscriber-count threshold. Below it, channels live in the flat live bus. Above it (say, 10,000 subscribers), the channel is promoted to its own topic with an aggregator layer.

Demotion happens when subscriber count falls back below threshold. Promotion and demotion both require care because they shift where events flow, and an event published during the transition must not be lost or duplicated. The cleanest pattern is:

1. Mark channel as "promoting"; new subscribers attach to the tree topic, old subscribers stay on the flat bus.
2. Replay the durable log forward to both paths for a short overlap window.
3. Migrate old subscribers to the tree topic at next reconnect or via a server-initiated subscribe-swap message.

The pattern is symmetric for demotion.

### What this doesn't solve

Trees handle subscriber-count scaling. They do not handle **publish-rate scaling.** A channel with 100,000 subscribers and 1,000 messages/sec is a different problem (100 million message-deliveries/sec) and is usually solved at the product layer: rate-limit publishers, coalesce on the server side, or accept that some messages are summarized rather than delivered individually. There is no clever data structure for this — only product choices.

---

## Beat 11. Reconnect storm: pricing the third meter

The third meter from Beat 1 was reconnects per deploy. Now we price it concretely.

![Drain timeline with jitter window](./assets/websockets-sse-internals-production/11-drain-timeline.svg)

### Where the cost lands

A rolling deploy closes connections on each node. Each client reconnects. The reconnect path is expensive on three resources:

| Resource | Per reconnect | Per 200k-node deploy |
| --- | --- | --- |
| TLS handshake CPU (1.3, X25519) | ~0.5 ms | 100 seconds of CPU time |
| Durable log replay read | ~1–5 ms (cursor lookup + N events) | 200–1000 seconds of read time |
| Subscription index writes | ~1 µs per channel × ~4 channels | 800 ms of write-lock time |
| Live bus subscription register | ~1 ms | 200 seconds |

Most of this work has to happen *somewhere*. The question a drain controls is **how concentrated in time it is.**

### Without jitter

If a node closes 200,000 sockets in 60 seconds, and every client retries after a fixed 2-second backoff, the reconnect wave arrives at the *remaining* nodes in a 60-second window centered 2 seconds after each disconnect. Peak reconnect rate equals disconnect rate ≈ 3,300/sec. At 0.5 ms TLS handshake each, that is 1.65 cores of TLS handshake work on every remaining node simultaneously.

### With jitter

If the server sends a drain message before close with `retry_after_ms: 1000` and `jitter_ms: 30000`, clients reconnect uniformly within a 30-second window per disconnect. The reconnect wave is now spread over `30 + 60 = 90` seconds, peak rate ~2,200/sec. TLS handshake load per node drops to 1.1 cores. With a 60-second jitter the peak drops further.

The math:

```
peak_reconnect_rate ≈ disconnects_per_node / max(drain_window, jitter_window)
```

The deploy controller's job is to make `jitter_window ≥ drain_window` and to make `drain_window` long enough that the remaining nodes have headroom. Concretely:

```
healthy headroom per remaining node = (drain_window × spare_TLS_capacity) / disconnects_to_absorb
```

For a 240-node fleet draining one node at a time, the remaining 239 nodes each absorb ~200,000 / 239 ≈ 840 reconnects total. With a 30-second jitter window that is 28 reconnects/sec per node — invisible.

### The drain protocol

A clean drain on the server side:

1. Flip `/readyz` to false. Wait for load balancer propagation (typically 5–15 seconds).
2. Stop accepting new subscriptions on existing connections.
3. Send a drain message (WebSocket app frame or SSE event) with `retry_after_ms` and `jitter_ms`.
4. Wait a fixed flush window (e.g., 5 seconds) for outbound queues to drain.
5. Send close frame with code 1012 (service restart) or 1001 (going away).
6. Remove hub entries; cancel pumps.
7. Exit process.

For WebSocket:

```json
{"type": "server_draining", "retry_after_ms": 1000, "jitter_ms": 30000}
```

For SSE:

```
event: server_draining
data: {"retry_after_ms":1000,"jitter_ms":30000}

```

The client honors `retry_after_ms` as the floor and adds a uniform random delay up to `jitter_ms`. The first reconnect attempt after a drain message is therefore at `retry_after_ms + uniform(0, jitter_ms)` ms.

If you remember one rule from this beat:

> A node with 200,000 sockets should not disappear. It should resign.

Readiness first, drain second, exit last. The cost asymmetry is real: a drain takes 30–60 seconds, a panic disappearance takes one second, and the disappearance is fifty times more expensive measured in fleet-wide reconnect CPU.

---

## Beat 12. The path between client and server has its own timers

A long-lived connection is at the mercy of every intermediary in the network path. Each one has its own idle timer, and the shortest one wins.

![Timer stack inequality](./assets/websockets-sse-internals-production/12-timer-stack.svg)

A typical public-internet path:

| Hop | Typical idle timer | Notes |
| --- | --- | --- |
| Mobile carrier NAT | 60–300 seconds | Varies wildly by carrier; LTE often shorter than Wi-Fi |
| Corporate proxy | 60–600 seconds | If present, often the shortest |
| CDN / edge proxy | 60–600 seconds | Configurable; varies by tier |
| Cloud load balancer | 60–4000 seconds | AWS ALB default 60s, GCP HTTP(S) LB default 600s |
| Origin server idle timeout | application-controlled | Set this yourself |

The inequality the design must enforce:

```
heartbeat_interval < min(all idle timers in path)
```

If any hop's idle timer is shorter than your heartbeat, the connection silently dies and the client doesn't know until the next event tries to flow. A 20-second heartbeat is a safe default because it fits inside the most aggressive NAT timer you are likely to hit on real networks.

### SSE-specific traps

SSE rides over normal HTTP, which means HTTP-aware intermediaries can interfere in ways WebSocket avoids.

**Proxy buffering.** Some proxies buffer response bytes until a chunk is full before forwarding. For an SSE event stream, this means events sit in a proxy buffer for arbitrary amounts of time. The classic symptom: SSE works locally, but in production events arrive in batches every 30 seconds. Two headers prevent this:

```
Cache-Control: no-cache, no-transform
X-Accel-Buffering: no
```

`no-transform` is the standard one; `X-Accel-Buffering` is an nginx-specific opt-out that has been copied by several other proxies. Use both.

**HTTP/2 multiplexing.** Over HTTP/2, SSE streams are individual streams on a shared connection. This is usually a win — one TCP connection per origin instead of one per stream eliminates the "6 connections per origin" browser limit. The cost is that flow control is shared: a stuck SSE stream can stall other streams on the same connection if the server doesn't drain promptly. Set per-stream window sizes generously.

**`http.Server.WriteTimeout`.** Go's `http.Server` has a `WriteTimeout` that covers the entire response lifetime. For a streaming endpoint, this kills the response after the timeout, regardless of how recently you wrote. Set `WriteTimeout = 0` on the streaming server (and use per-write deadlines via `http.NewResponseController`) or run streaming on a dedicated `http.Server` instance.

### WebSocket-specific traps

**Upgrade support at the load balancer.** Not all L7 load balancers support the HTTP `Upgrade` header. AWS ALB does (with explicit configuration). NLBs pass it through transparently. Some legacy reverse proxies strip it. Test the path end-to-end before assuming.

**Max connection lifetime.** Some load balancers impose a maximum connection age (AWS ALB default: no limit; some CDNs: 30 minutes). When the LB closes the connection at max age, the symptom is exactly like a deploy disconnect — every connection on the LB cycles at the same moment. The fix is the same as for deploys: send a drain hint before the LB-imposed close fires, and rely on client jitter. Detection: a clock-aligned spike in disconnects every N minutes.

**HTTP/2 extended CONNECT for WebSocket.** RFC 8441 allows WebSocket over HTTP/2 using the `:protocol` pseudo-header. This is supported in modern proxies and gives WebSocket the same connection-multiplexing benefits as SSE-over-HTTP/2. Most fleets still upgrade WebSocket at the HTTP/1.1 layer because every intermediary in the path needs to support extended CONNECT, and one hop without it forces a fallback.

---

## Beat 13. Security on long-lived endpoints

Security for a long-lived connection has two phases — connect-time and runtime — and the bug to avoid is doing everything at connect time and nothing at runtime.

### Connect-time checks

| Check | Why |
| --- | --- |
| TLS required | Cookies and tokens must not cross plaintext |
| Authentication | Bind connection to user, tenant, device |
| `Origin` validation (WebSocket) | Browser WebSocket isn't CORS-protected the way `fetch` is |
| Connect-token freshness | Short-lived token rejects stale connect attempts |
| Per-IP and per-user connection caps | Cheap connection exhaustion is the first attack vector |
| Subscription-set quota (Beat 6) | One connection should not be able to scan all channels |

`Origin` validation deserves its own paragraph. A browser will happily open a WebSocket from `evil.com` to `app.example.com`, attaching `app.example.com`'s cookies as it does, because cookie SameSite policy is incomplete protection. CORS does not save you because WebSocket is a separate browser API. The defense is two-layered: validate `Origin` on the server side (reject anything not in your allowlist) *and* require a short-lived connect token obtained via a CORS-protected XHR. The token defeats the browser-origin bypass entirely.

### Runtime checks

A connection that was authorized at handshake can still misbehave or have permissions revoked. The four runtime gates:

| Gate | Trigger | Action |
| --- | --- | --- |
| Subscription authorization | Every `subscribe` message | Check ACL against current state, not handshake state |
| Message-type allowlist | Every inbound message | Reject unknown types before they reach business logic |
| Payload size limit | Every inbound frame | Enforce on the frame, not the assembled message |
| Inbound rate limit | Every inbound message | Per connection AND per tenant |

The hardest gate is permission revocation. A connection authorized 30 minutes ago against permissions that have since been revoked is now over-privileged. Three options, in increasing strictness:

1. **Short max-connection-age.** Force a reconnect every N minutes. Permissions are rechecked at connect time. Simple, coarse, has a cost (a 30-minute max-age implies an extra TLS handshake every 30 minutes per connection).
2. **Reauthorization on sensitive events.** For specific event types, recheck before delivery. Cheap if the sensitive-event rate is low; expensive otherwise.
3. **Server-initiated close on permission change.** When the permission system mutates, push a "close these connections" message to the realtime fleet. Requires a control-plane integration but produces the cleanest semantics.

Most fleets use a combination: short max-age for the baseline, server-initiated close for high-stakes revocations (logout-from-all-devices, account suspension), and reauthorization on a handful of explicitly sensitive event types.

### SSE-specific note

SSE travels over normal HTTP, so it inherits browser CORS and cookie behavior — `Origin` is less critical because `fetch`-style protections apply. But SSE responses are long-lived GETs, which means a stale authorization can leak data for hours. The mitigations above apply identically; the max-connection-age option is especially easy because the client's automatic reconnect will pick up new credentials transparently if your auth flow is cookie-based.

---

## Beat 14. Observability that matches the meters

A realtime fleet's metrics have to be connection-native. Request-style metrics (count, latency, status code) describe the front door; they say almost nothing about what 200,000 long-lived connections are doing.

The minimum useful set, organized by which meter they prove:

### Meter 1: per-connection memory

| Metric | What it tells you |
| --- | --- |
| `active_connections{node, tenant, transport}` | Capacity and imbalance |
| `connection_memory_bytes_avg` | Whether tuning held under load |
| `connection_age_seconds_p50/p99` | Max-age behavior and stuck clients |

### Meter 2: bytes per idle minute

| Metric | What it tells you |
| --- | --- |
| `heartbeat_egress_bytes_per_sec{node}` | Whether heartbeat interval is honored |
| `pong_latency_ms_p50/p99` | Path health before disconnect surfaces |
| `tls_record_size_bytes_avg` | Whether record-size tuning held |

### Meter 3: reconnects per deploy

| Metric | What it tells you |
| --- | --- |
| `connect_attempts_total{result}` | Auth, origin, capacity, edge failure breakdown |
| `reconnect_rate{node}` | Network health, deploy quality, edge instability |
| `tls_handshakes_per_sec{node}` | Reconnect storm pressure |
| `drain_duration_seconds{node}` | Whether drains complete cleanly |

### Cross-meter health

| Metric | What it tells you |
| --- | --- |
| `outbound_queue_depth_p99{node}` | Slow-consumer pressure |
| `dropped_events_total{event_class}` | Product-visible degradation |
| `cursor_lag_events_p99` | How far clients are behind the durable log |
| `cursor_too_old_rate` | Retention sizing failure |
| `fanout_duration_ms{channel_size_bucket}` | Hot-channel pressure |

### SLOs anchored to the meters

| SLO | Example target |
| --- | --- |
| Connect success | 99.9% of valid connect attempts succeed within 2 seconds |
| Delivery freshness | 99% of online clients receive durable event IDs within 1 second |
| Resume success | 99.9% of reconnects resume without snapshot fallback |
| Reconnect storm bound | Rolling deploy increases reconnect rate by less than 3× baseline |
| Slow-consumer containment | One slow client cannot increase p99 fanout latency for others |

### Logs

Sparse and structured. One log line per connection close, no log line per message:

```
conn_id, user_id_hash, tenant_id, transport, edge_id,
close_code, close_reason, age_ms, messages_in, messages_out,
max_queue_depth, last_cursor, remote_ip_class
```

Raw user IDs, tokens, payloads, and full IPs do not belong here unless your privacy model explicitly allows them — realtime logs are high-volume and end up in many places.

The staff signal isn't having a dashboard. It is being able to point at any production anomaly and name which of the three meters degraded first.

---

## Beat 15. Choosing between WebSocket and SSE

With the full machinery on the page, the decision becomes mechanical. The question isn't "which is more capable" — both will move events from server to browser. The question is "which obligation is smaller for this product."

![Conversation shapes side by side](./assets/websockets-sse-internals-production/01-conversation-shapes.svg)

| Question | Choose SSE when | Choose WebSocket when |
| --- | --- | --- |
| Direction | Server sends, browser mostly listens | Both sides speak independently |
| Reconnect ownership | You want the browser to manage it | You will own reconnect + resume |
| Payload | Text/JSON is fine | Binary or high-frequency custom frames |
| Proxy path | You want plain HTTP semantics | Upgrade path is known and tested |
| Backpressure | Server can coalesce or replay | App protocol can classify pressure by class |
| Auth | Normal GET + cookies are enough | You need explicit `Origin` + message-level ACLs |
| Operability | You want simple logs and handlers | You can operate a connection fleet |
| Cost shape | Per-connection memory dominates (~33 KB / conn either way) | Same, but you're paying for bidirectional capability you must justify |

The decision phrased as one sentence:

> SSE is a long HTTP response with a built-in cursor. WebSocket is a long-lived bidirectional pipe with almost no application semantics. Choose the smaller obligation.

The bad default is "WebSocket for everything." It works in a demo because a demo has one browser, one server, no load balancer, no deploy, no slow consumers, and no mobile network transitions. Production has all five.

The good default for browser server-to-client push is SSE. Use WebSocket only when the browser must also send low-latency messages on the same long-lived connection.

---

## Beat 16. What this doesn't solve

WebSocket and SSE are the last-mile transport. They do not solve:

| Problem | Why not |
| --- | --- |
| Exactly-once delivery | Networks retry, clients reconnect, servers fail mid-write. The achievable contract is at-least-once with idempotent client reducers. |
| Durable storage | Socket delivery is not storage. The durable log is. |
| Global ordering | Most logs order only within a channel, user inbox, or partition. |
| Offline mobile push | APNs and FCM are separate systems. A user offline for a day is not a realtime problem. |
| Conflict resolution | Collaboration needs OT, CRDT, locks, or domain-specific merging. |
| Authorization revocation latency | Long-lived connections need explicit recheck or server-initiated close (Beat 13). |
| Hot-channel publish rate | Trees handle subscriber count, not message rate. Product-level rate-limiting or coalescing is required. |
| Abuse prevention | Quotas, caps, and rate limits at every dimension (connections, subscriptions, message rate, payload size). |

The single most common false promise is exactly-once. The realistic contract:

```
Server writes each durable event once.
Client may receive an event more than once.
Client deduplicates by event ID.
Client can recover missed events while cursor is within retention.
```

This is at-least-once delivery with idempotent application. It is the right contract for almost every realtime product. If a stakeholder asks for exactly-once over WebSocket, ask what user-visible bug they are trying to prevent. The answer is usually "duplicate side effects from retries," which idempotency solves directly.

---

## Drill questions

1. An edge node has 200,000 connections and 32 GB of RAM. Your team wants to double connection density. What three tuning knobs do you turn first, and what does each one cost you?
2. A chat room has 200,000 subscribers and one message per second. Walk through what makes flat fanout the wrong shape, and what data structure you replace it with.
3. Your deploy causes reconnect rate to spike to 30× baseline. Which of drain window, jitter window, or `retry_after_ms` is probably misconfigured, and how do you tell which?
4. A dashboard client is 60 seconds behind but still connected. Do you keep buffering, coalesce, or close? What changes if the stream is a financial trade blotter where every tick must arrive?
5. A WebSocket client connects with a valid token, then tries to subscribe to another tenant's channel. Where in the code path does this fail, and what does the server send back?
6. Your SSE endpoint works locally but events arrive at the browser every 30 seconds in production. What proxy behavior do you suspect, and what two headers do you set?
7. A mobile client switches from Wi-Fi to LTE. What server-side state was cleaned up, when, and how does the client recover missed events?
8. A product manager asks for exactly-once delivery over WebSocket. What contract do you propose instead, and what user-visible bugs does it actually fix?

---

## One-page memory anchor

```
Three meters:
  bytes per idle connection (~33 KB)
  bytes per idle minute (~150 B/min WS, ~105 B/min SSE)
  reconnects per deploy (rate-limited by drain × jitter)

Two transports:
  SSE — long HTTP response, built-in cursor (Last-Event-ID), no client→server channel
  WebSocket — framed full-duplex pipe, app owns schema, ping, reconnect, resume

Two paths:
  durable log — owns ordering, replay, audit; never loses within retention
  live bus — owns wake-up latency; carries event IDs; allowed to lose (replay covers)

One queue per connection:
  bounded; non-blocking offer; slow-consumer policy by event class
  invariant: the socket queue is a delivery cache, not the source of truth

One cleanup path:
  idempotent remove() called from read pump, write pump, or drain controller
  cancels context, closes send chan, deletes from every index

One drain protocol:
  /readyz false → wait LB → stop subscriptions → send drain hint with jitter →
  flush queues → close → remove → exit

One sentence:
  WebSocket and SSE are the last-mile connection. The realtime system is the
  durable event model, fanout topology, cursor contract, backpressure policy,
  and operational lifecycle around that connection.
```
