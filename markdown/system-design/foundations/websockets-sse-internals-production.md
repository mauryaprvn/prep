# WebSockets and Server-Sent Events: A Production Field Guide

> A REST request is a taxi ride: billed per trip, gone when it ends. A realtime connection is a tenant on a lease: you pay rent for every connection, all the time, whether or not anyone is home. Internalize that one shift and the rest of this guide follows.

This is the understanding pass. Each beat leads with a mental model and **one rounded anchor** (e.g. "~33 KB, mostly TLS"); the exact byte, CPU, and GB figures live in **Receipts** blocks you skim once to believe the anchor, then forget. Keep the principle and the reason, not the digits.

The whole guide in one breath: **three meters, two transports, two paths, one queue, one cleanup, one drain.**

## Journey Map

```
THE METERS — what a connection costs
   1. The connection is the unit of cost  ─ three meters: memory, idle egress, reconnects
   2. What the wire actually looks like    ─ WS frames vs SSE text, to the byte
   3. Where the ~33 KB comes from          ─ the tuning ladder, biggest lever first
   4. Idle CPU and where it goes           ─ memory is the ceiling; CPU bites on storms

THE MACHINE — what a connection is
   5. The lifecycle of one connection      ─ five states, one idempotent cleanup
   6. The hub                              ─ four maps, sharded by connection
   7. The write pump = backpressure        ─ the queue is a cache, not the truth
   8. Durable log vs live bus              ─ truth vs doorbell; the event ID bridges them
   9. Cursors                              ─ "while you were away"; persist after apply
  10. Fanout at scale                      ─ trees fix subscriber count, not publish rate

THE OPERATIONS — what a fleet does
  11. Reconnect storm                      ─ a node should resign, not disappear
  12. The path has its own timers          ─ heartbeat < shortest idle timer in the path
  13. Security on long-lived endpoints     ─ check at connect AND at runtime
  14. Observability                        ─ metrics organized by the three meters

THE DECISION
  15. Choosing WebSocket vs SSE            ─ both work; pick the smaller obligation
  16. What this doesn't solve              ─ at-least-once + idempotent, not exactly-once

  + Drill questions   + One-page memory anchor
```

Each beat assumes only what came before it.

---

## Beat 1. The connection is the unit of cost

A REST service is billed per request: CPU-seconds while it runs, nothing once it returns. A realtime edge is billed per **connection that lives for hours and does almost nothing**. That change of unit drives every decision in this guide, so name it first.

A connection is a lease, and you pay for it on **three meters**. These three are the spine of everything that follows:

1. **Standing rent** — memory per idle connection, paid by every connection always. Anchor: **~33 KB**.
2. **The meter that ticks while the room is empty** — heartbeat bytes per idle minute, paid even when no product data flows.
3. **The stampede** — reconnects per deploy, paid in a burst whenever a node restarts.

### Meter 1: standing rent (~33 KB per idle connection)

On a tuned Linux/Go edge, one idle WebSocket occupies about **33 KB**, and the single biggest slice is **TLS buffering, not your application**. That is the number to keep. The exact split is reference:

**Receipts — exact idle-connection footprint** (skim once; keep "~33 KB, mostly TLS," not the rows):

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

Two rows move with engineering effort: the TLS row (~12 KB, the biggest single line) and the kernel socket buffers. The Go goroutine row is roughly fixed — in Erlang it would be ~1 KB per process, which is why WhatsApp's 2012 numbers don't transfer to Go. Beat 3 earns the 33 KB and shows how to drop it.

Multiply by fleet size and you have a memory floor:

**Receipts — memory floor at ~33 KB each:**

| Fleet shape | Connections per edge | Memory floor |
| --- | --- | --- |
| Small product, single edge | 50,000 | 1.65 GB |
| Mid-size product per regional edge | 200,000 | 6.6 GB |
| Large consumer app per edge | 500,000 | 16.5 GB |
| WhatsApp/Erlang per node (Reed, 2012) | 2,000,000 | not Go territory, calibration only |

These are floors; add 20–40% for kernel slab fragmentation and buffer autoscaling under real traffic. The first conclusion follows immediately:

> Capacity is set by per-connection **memory**, not per-connection CPU. Memory is paid on every connection, all the time; CPU is spent only on events.

### Meter 2: heartbeat egress (the meter that ticks while the room is empty)

A keepalive carries no product data, yet at fleet scale it is a real bill. Anchor: roughly **tens of MB per minute per million connections**, just for heartbeats — and it scales inversely with the interval.

> A 4× shorter heartbeat is a 4× larger egress bill before a single product byte is sent.

**Receipts — heartbeat egress at a 20 s interval:** a WebSocket ping/pong is ~50 bytes of ciphertext per round trip ≈ 150 B/min/connection ≈ **9 GB/hour per million connections**. An SSE `: heartbeat` comment is ~35 bytes after TLS framing ≈ 105 B/min/connection ≈ **6.3 GB/hour per million**.

### Meter 3: reconnects per deploy (the stampede)

A rolling restart is a controlled outage of every socket on a node. Anchor: a 200k-socket node drained over 60 seconds emits **~3,300 disconnects per second**, and each client then re-handshakes against the nodes still in rotation. Done naively, a deploy turns the fleet into a self-DDoS. Beat 11 prices and tames this.

> Three meters — **memory per idle connection, bytes per idle minute, reconnects per deploy.** Every later choice (heartbeat interval, queue cap, drain order, retention) is justified by what it does to one of these three.

Next, look at the bytes directly — the wire format every later mechanism sits on.

---

## Beat 2. What the wire actually looks like

> **WebSocket is a framed binary pipe. SSE is a long text response with a built-in cursor.** Everything later — masking, message caps, proxy buffering, resume — descends from this one layer.

### 2.1 WebSocket: upgrade, then frames

A WebSocket begins as an ordinary HTTP/1.1 GET with two headers that change everything:

```
GET /ws HTTP/1.1
Host: edge-17.example.com
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
Sec-WebSocket-Version: 13
Origin: https://app.example.com
```

The server replies `101 Switching Protocols` with a derived `Sec-WebSocket-Accept`. The derivation is deterministic and unauthenticated — its only job is to make accidental protocol confusion impossible, never to provide security:

```
accept_value = base64( SHA1( client_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11" ) )
```

Anyone holding the client key can compute it, so authentication still lives in cookies, bearer tokens, or short-lived connect tokens — never in `Sec-WebSocket-Accept`.

**Receipts — the accept value is just a hash:** for the client key above, the SHA-1 input is the 60-byte string `dGhlIHNhbXBsZSBub25jZQ==258EAFA5-E914-47DA-95CA-C5AB0DC85B11`, the output is `b3 7a 4f 2c c0 62 4f 16 90 f6 46 06 cf 38 59 45 b2 be c4 ea`, and its base64 is `s3pPLMBiTxaQ9kYGzzhZRbK+xOo=`.

After `101`, the socket is no longer HTTP. Every byte from here is framed. The header is 2–14 bytes:

![WebSocket frame header bits](./assets/websockets-sse-internals-production/02-frame-bits.svg)

| Field | Bits | Meaning |
| --- | --- | --- |
| FIN | 1 | 1 = final fragment of a message; 0 = more frames follow |
| RSV1/2/3 | 1 each | Reserved for extensions (compression). 0 unless negotiated |
| Opcode | 4 | 0x1 text, 0x2 binary, 0x8 close, 0x9 ping, 0xA pong, 0x0 continuation |
| MASK | 1 | 1 on client→server, 0 on server→client |
| Payload length | 7, 7+16, or 7+64 | 0–125 inline; 126 means next 16 bits hold length; 127 means next 64 bits hold length |
| Masking key | 32 | Present iff MASK=1 |
| Payload | variable | XOR-masked with the key when MASK=1 |

Two parts of the frame trip people up.

**Masking is not encryption** — TLS does that one layer up. Client→server frames XOR their payload with a 4-byte key; server→client frames are not masked. It exists so legacy intermediaries can't mistake browser bytes for a real HTTP request:

```
masked[i] = payload[i] XOR mask_key[i mod 4]
```

The asymmetry has a visible consequence: a 5-byte text payload is **7 bytes** server→client but **11 bytes** client→server (the extra 4-byte mask). Those are the counts behind Beat 1's heartbeat math.

**Fragmentation** lets a sender split a message across frames (FIN=0 until the last). Most libraries reassemble before your handler sees the message — so the library, not your code, picks the maximum buffered size. Set that cap explicitly; the default in many libraries is "unbounded until something OOMs."

Close frames carry a 2-byte status code. The codes worth distinguishing in production:

| Code | Name | When to use |
| --- | --- | --- |
| 1000 | Normal closure | Client or server done; do not reconnect aggressively |
| 1001 | Going away | Drain or page navigation |
| 1008 | Policy violation | Auth, origin, rate, ACL failures |
| 1009 | Message too big | Frame exceeded configured cap |
| 1011 | Internal error | Server bug; client should retry with jitter |
| 1012 | Service restart | (Non-standard but widely used) deploy drain |
| 1013 | Try again later | Backpressure, capacity shed |

> A close code is the cheapest debugging signal you'll ever ship. A fleet that closes everything as 1000 can't tell a normal disconnect from a bad deploy.

### 2.2 SSE: a long HTTP response, no upgrade

SSE is dramatically simpler. The browser sends a normal GET:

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

The entire grammar is five line types plus a blank-line terminator:

| Line prefix | Meaning |
| --- | --- |
| `id: <token>` | Sets the cursor the browser remembers and sends back as `Last-Event-ID` on reconnect |
| `event: <name>` | Dispatch type for `addEventListener` on the client |
| `data: <utf8>` | Event payload; multiple `data:` lines in one record are joined with `\n` before dispatch |
| `retry: <ms>` | Suggested reconnect delay |
| `: <text>` | Comment, used as heartbeat or path-keepalive |
| blank line | End of one event record |

That is the whole spec — no binary frame, no opcode, no mask, no fragmentation. Three line-protocol gotchas survive the simplicity:

1. **Embedded newlines must be escaped or split across `data:` lines** — most servers JSON-encode the payload to dodge this entirely.
2. **The `id:` field is the entire replay contract** — no `id:` lines means an unframed log, not a replayable stream (Beat 9).
3. **Heartbeat comments are not optional** — without them an intermediary eventually declares the connection dead (Beat 12).

### 2.3 The wire-format conclusion

> WebSocket gives a framed bidirectional pipe with almost no semantics above the frame. SSE gives a one-way text stream with a built-in cursor and reconnect loop. Everything else in this guide sits on one of these two and is the same shape either way — so the choice between them (Beat 15) is an **obligation** choice, not a capability choice.

---

## Beat 3. Where the ~33 KB comes from, and how to drop it

> The 33 KB is an **engineering result, not a law.** Each row of the memory table is a knob, an inspection, or a library choice — and two rows dominate the budget.

![Memory breakdown of one idle connection](./assets/websockets-sse-internals-production/03-memory-breakdown.svg)

### 3.1 Kernel TCP buffers — the biggest lever

Linux defaults favor throughput on bulk transfers, not connection density. Check yours:

```
$ sysctl net.ipv4.tcp_rmem net.ipv4.tcp_wmem
net.ipv4.tcp_rmem = 4096 131072 6291456
net.ipv4.tcp_wmem = 4096 16384 4194304
```

The triple is `min default max`. Default receive is 128 KB and, with autoscaling on, can grow to **6 MB** under bandwidth-delay pressure. One connection that opens a large receive buffer and never closes it costs you megabytes you never budgeted. Fix it per-socket right after accept:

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

The tradeoff is explicit: a 4 KB receive buffer holds roughly two MTU-sized segments — fine for short chat-shaped messages, wrong for file chunks or large state diffs (use a larger buffer on those routes). Confirm the kernel honored it:

```
$ ss -m sport :443 | head -4
ESTAB 0 0 10.1.0.17:443 10.4.2.88:51022
 skmem:(r0,rb8192,t0,tb8192,f0,w0,o0,bl0,d0)
```

`rb` and `tb` are the actual buffer sizes — 8192 because the kernel doubled the 4096 we asked for. If `rb` is in the hundreds of KB, autoscaling is overruling your `setsockopt`.

### 3.2 TLS session state — the second big lever

The read/write **record buffers** (16 KB each by default) dominate the TLS row, not the keys. The biggest win isn't switching libraries — it's smaller records:

```c
SSL_CTX_set_max_send_fragment(ctx, 4096);  // smaller TLS records
SSL_CTX_set_split_send_fragment(ctx, 4096);
```

This drops the TLS footprint to ~8 KB at the cost of slightly worse throughput per record (invisible for chat, not for file transfer). Go's `crypto/tls` exposes record sizing only coarsely, so large Go fleets either accept the higher row or terminate TLS in a sidecar (Envoy, HAProxy, nginx) tuned independently.

### 3.3 Goroutines — the read/write pump pair

Each connection has two goroutines: one blocked in `c.Read()`, one selecting on the outbound queue and a heartbeat ticker, each starting at a 2 KB stack. Verify at runtime:

```go
var ms runtime.MemStats
runtime.ReadMemStats(&ms)
// ms.StackInuse / runtime.NumGoroutine() is the average live stack
```

Steady idle should sit at 2–4 KB. If it climbs, you have a deep-recursing hot path or a JSON decoder allocating large stack frames. Folding the two pumps into one (using `net.Conn` deadlines instead of context cancellation) saves one 2 KB stack but costs careful error handling — teams above ~500k connections per node usually fold; most others keep two pumps because it's easier to reason about.

### 3.4 The outbound queue is part of idle cost

A `chan OutboundMessage` of capacity 256 with an 80-byte struct allocates the entire ~20 KB ring on creation, used or not. Two cheaper shapes: capacity 32–64 (the Beat 1 table assumes 64 ≈ 5 KB), or a `sync.Mutex` + slice + `sync.Cond` that grows lazily so an idle connection costs only a 24-byte slice header. If your slow-consumer policy is "drop and close" (Beat 7), you need a clear threshold, not a deep queue.

### 3.5 Subscription index references

Each connection sits in `connByID`, `userToConns`, and `channelToConns` per channel; Go map entries aren't free (~80 bytes plus bucket overhead). Small per connection (~600 bytes), large per fleet (120 MB at 200k). Shard the hub (Beat 6) so the map splits across cores before it becomes a lock-contention hotspot.

### 3.6 The tuning ladder, biggest lever first

| Knob | Payoff per connection | Risk |
| --- | --- | --- |
| `SO_RCVBUF`/`SO_SNDBUF` to 4 KB | -160 KB (vs. autoscaled max) | Inbound burst capped |
| TLS record size 4 KB | -8 KB | Slightly worse throughput per record |
| Outbound queue 64 instead of 256 | -15 KB | Lower burst absorption |
| Fold read/write into one goroutine | -2 KB | More complex error paths |
| Sidecar TLS termination | -12 KB (in the Go process) | Extra hop, extra ops surface |

> The 33 KB is where this ladder lands, not where Go starts. "Default Go server → 33 KB idle" is a climb you choose.

---

## Beat 4. Idle CPU and where it goes

> **Memory is the capacity ceiling; CPU is the operational ceiling.** They fail differently: memory dies as an OOM kill, CPU dies as p99 pong latency climbing 30 seconds before any disconnect appears.

![CPU breakdown of an idle edge](./assets/websockets-sse-internals-production/04-cpu-breakdown.svg)

Anchor: a tuned node idles at roughly **8–12% of a 32-core box per million connections**, and that cost is mostly `epoll` and scheduling, not crypto. Three contributors.

### 4.1 TLS handshakes — cheap at rest, brutal in storms

A modern TLS 1.3 handshake (X25519 + Ed25519) is **~0.5 ms** of server CPU; the old RSA-2048 path is ~6× that. At steady state handshakes equal the **churn rate** and cost a few percent of a core. During a deploy or reconnect storm they spike into **multiple cores** — the usual reason a "safe" deploy balloons p99 connect latency. Mitigations in order:

1. **TLS 1.3 with X25519 and Ed25519/ECDSA certs** — free win, no downside.
2. **Session resumption** — ~10× cheaper per handshake; stateless tickets are the better default for deploy spikes (no node affinity required).
3. **Sidecar TLS termination** — moves the spike out of your runtime at the cost of a hop.

**Receipts:** a 200k-socket node with 30-minute sessions sees ~110 handshakes/sec ≈ 5.5% of a core. A reconnect storm at 5,000/sec is ~2.5 cores at 0.5 ms each (15 cores at RSA's ~3 ms).

### 4.2 Heartbeat crypto is negligible; the wakeups aren't

Encrypting a 50-byte record is ~10 nanoseconds — nothing. The real cost is **one million timer expirations every 20 seconds** waking the scheduler and the Go runtime's epoll loop. A `time.Ticker` per connection is the wrong shape at this density. Collapse it with a hierarchical timer wheel in user space, or one timer goroutine per hub shard (Beat 6) that emits pings for all its connections.

### 4.3 GC on a connection fleet

~5 KB live heap × 200k ≈ 1 GB live, which drives pause time (~0.5–1 ms p99 on Go 1.22+ — fine for chat, occasionally visible on a financial blotter). Two moves keep it down: pool outbound buffers by size class (allocating a `[]byte` per message at fanout rate is the worst possible shape), and keep `Conn{}` flat (inline `atomic.Int64` and `time.Time` rather than pointers, so GC marks less per cycle).

### 4.4 Capacity rule of thumb

> Roughly **5,000 tuned connections per GB of RSS and per 5% of one core.** A 32-core / 64 GB node lands at 200k–500k depending on traffic shape. Memory is the ceiling; CPU only becomes the ceiling during reconnect storms (Beat 11).

---

## Beat 5. The lifecycle of one connection

> We've priced what a connection costs; now look at what it **is** on the server. The one invariant: **exactly one cleanup, no matter how the connection dies.**

![Connection state machine with ownership annotations](./assets/websockets-sse-internals-production/05-state-machine.svg)

Five states, each defined by what it owns and what releases it:

| State | What it owns | What ends it |
| --- | --- | --- |
| **Handshake** | Accepted TCP+TLS socket, no app indexes yet | Auth passes (→ Live) or fails (→ Closed) |
| **Live** | Read+write pumps, hub entries, heartbeat ticker | Read/write error, missed pong, drain, ACL revocation |
| **Suspect** | Same as Live, but `LastPong` is past threshold | Pong arrives (→ Live) or grace expires (→ Closed) |
| **Draining** | Same as Live, but no new subscriptions, close-after-flush timer running | Outbound queue empties or timer fires (→ Closed) |
| **Closed** | Nothing | Terminal |

The bug to avoid is "the socket is gone but the hub still has entries." Every path into Closed runs the same cleanup:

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

Two properties make it safe:

1. **Idempotence.** Three callers might invoke `remove` — the read pump on EOF, the write pump on write error, the drain controller — and `if !ok { return }` lets any of them call it without coordination.
2. **Goroutine unblock.** Cancel the context (unblocks `Read`) and close the send channel (unblocks the write pump's `select`), or you leak a parked goroutine per dead connection.

The **Suspect** state is the cheap way to catch half-open connections: a missed pong keeps the indexes in place and tries one tighter ping before giving up — far cheaper than waiting minutes for a TCP retransmit-and-RST cycle to surface a dead path.

> Death can arrive three ways; cleanup must be one idempotent path.

---

## Beat 6. The hub: the indexes fanout reads

> The connection is one object; the hub is the structure that answers **"who cares about this event?"** Its shape is dictated by three access patterns:

- **Publish to a channel** → find all connIDs for that channel → push.
- **Deliver to a user** (notification, force-logout) → find all connIDs for that user.
- **Connection closes** → remove it from every index.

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

`connToChannels` is the reverse index, used only at close time. Tempting to drop — don't: without it, removing a connection means scanning every channel in `channelToConns` to find ones that contain it, a scan you can't afford on every disconnect.

**Why shard.** A single mutex over all four maps contends almost immediately on a multi-core box — three or four hot channels saturate it. Sharding by `connID` (FNV hash; random IDs spread evenly) makes contention per-shard.

> 256 isn't magic: enough that random hashing rarely collides under realistic load, small enough to enumerate during a drain. 64 is usually fine; 1024 is the upper end before per-shard mutex overhead dominates.

**What sharding doesn't solve.** Sharding by `connID` spreads connections, but **fanout on a channel still touches every shard that has a subscriber.** A 200k-subscriber room scattered across 256 shards still takes 256 locks per publish. The fix at that scale isn't more shards — it's channel-level fanout trees (Beat 10).

**Cap subscriptions per connection.** A 200-channel cap stops one misbehaving client from turning every publish into a 50k-channel scan, and it's also a security control — long-lived endpoints turn one HTTP request into long-lived memory, file descriptors, goroutines, and index entries, and every dimension needs a ceiling:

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

---

## Beat 7. The write pump is the backpressure boundary

> A WebSocket library's first rule: never write concurrently from two goroutines. So fanout pushes into a bounded per-connection queue and one goroutine drains it. **That queue is where fast publishers meet slow consumers** — and the rule to tattoo on it: **the socket queue is a delivery cache, not the source of truth.**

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

The single most common realtime bug is treating every message the same when the queue is full. The right answer depends on the **event class**:

| Event class | Policy on full queue | Why |
| --- | --- | --- |
| Chat message ID | Drop live, do not close; client replays on reconnect | Durable log owns correctness; closing makes it worse |
| Notification badge count | Coalesce to latest; replace head of queue | Intermediate counts have no value |
| Typing indicator | Drop silently | Ephemeral by definition |
| Cursor position | Replace the per-actor entry | Older positions are stale |
| Presence change | Coalesce per user; deliver only transitions | Avoid heartbeat-driven echo |
| Payment state change | Never trust the socket alone; UI must also poll source of truth | Critical state must be queryable |

Fanout routes by class:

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

`OfferCoalesced` needs a different shape — a slice keyed by `ev.Key` so a newer entry overwrites the older one. More code than a channel, but the right shape for badges, cursors, and presence.

> The socket queue is a delivery cache. The durable log (Beat 8) is the source of truth; the live bus is a wake-up hint. If your design treats the queue as durable, replay won't save you when a connection drops mid-message.

---

## Beat 8. Two paths: durable log and live bus

> A production system has two delivery paths because they have two different jobs. **The durable log is the truth; the live bus is a doorbell.** Memorize which one is allowed to lose: the doorbell.

![Durable log and live bus split](./assets/websockets-sse-internals-production/08-durable-vs-live.svg)

**The durable log** owns ordering, replay, and audit — a per-channel append-only log (Kafka, Redis Streams, a partitioned table) or a per-user inbox. Contract: once a write returns success, the event is recoverable within the retention window. It never loses.

**The live bus** owns low-latency wake-up. It carries event **IDs** and channel **IDs**, not payloads. Contract: when a publisher emits, every interested edge gets a hint within a few hundred milliseconds. It is allowed to lose — the durable log fills the gap on reconnect.

| Property | Durable log | Live bus | Socket queue |
| --- | --- | --- | --- |
| Carries | Full event or payload pointer | Event ID + channel ID + hint | Outbound delivery attempt |
| Loss allowed? | No, within retention | Yes, replay covers | Yes, replay covers |
| Optimized for | Replay, ordering, audit | Wake-up latency | Per-connection smoothing |
| Typical tech | Kafka, Redis Streams, RDBMS | Redis Pub/Sub, NATS, mesh | In-memory channel/slice |

The end-to-end write path:

```
1. Validate command + authorize.
2. Append event to durable log; receive server-assigned ID (e.g., room:9:00000103).
3. Commit the source-of-truth mutation if separate.
4. Publish (channel_id, event_id) on the live bus.
5. Each subscribed edge receives the hint, fetches the event from cache or durable log,
   and pushes to local subscribers via fanout (Beat 7).
6. Offline subscribers see the event on next reconnect via cursor replay (Beat 9).
```

Two classic mistakes:

- **Publishing full payloads on Redis Pub/Sub as both log and bus.** Works in a demo; in production a 10-second Redis failover silently drops every event published during it, with no recovery path. The split makes the failure survivable: live bus down means live events are slow, not lost.
- **Making the durable log carry the live wake-up.** Kafka is durable, but its consumer-group latency is the wrong shape for sub-100 ms fanout. Don't couple the two requirements into one technology.

> The event ID is the bridge: the live bus carries IDs cheaply; the durable log makes them meaningful.

---

## Beat 9. Cursors: what makes "while you were away" work

> A cursor is what turns "I can push while you're online" into "here's what you missed." Without one, your realtime system is best-effort broadcast. **The one rule: persist the cursor AFTER you apply the event — replay-and-dedupe always beats skip.**

![SSE resume with Last-Event-ID](./assets/websockets-sse-internals-production/09-sse-resume.svg)

The cursor shape depends on topology:

| Shape | Example | Best for | Trap |
| --- | --- | --- | --- |
| Per-channel offset | `room:9:00000103` | Chat, collaboration, dashboards | Client tracks many cursors |
| Per-user inbox offset | `user:42:88491` | Notifications, direct messages | Fanout storage multiplies (one inbox per user) |
| Partition offset | `p12:881991` | Kafka-like logs | Mapping partition → channel is extra work |
| Timestamp | `2026-05-26T10:00:00.123Z` | Human debugging only | Clock skew + tie-breaking ambiguity |

A "global monotonic ID" sounds simpler but is a trap — it forces every writer through one sequencer, a scaling bottleneck. **Order within a channel, inbox, or partition is enough.**

Client side:

```
1. Receive event with ID 103.
2. Apply event idempotently (the apply must be safe to repeat).
3. Persist cursor = 103 AFTER the apply succeeds.
4. On reconnect, send Last-Event-ID: 103 (or ?after=103 for WebSocket).
5. Deduplicate any repeated ID seen in the replay.
```

Step 3 is the whole game. Persist-before-apply leaves a window where a crash hides the event forever; persist-after-apply means a crash causes one duplicate on reconnect, which idempotency absorbs.

Server-side resume:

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

Three outcomes = three client states:

- **Fresh** — no cursor; start streaming live.
- **Replay** — cursor within retention; deliver missed events, then attach to live.
- **Snapshot** — cursor older than retention; fetch a fresh snapshot (HTTP GET of current state), then resume.

The retention SLO most teams don't track:

```
cursor_too_old_rate = (reconnects forced to snapshot) / (total reconnects)
```

If it rises, your replay window is too short for your reconnect patterns — usually mobile clients backgrounded longer than retention. Three options: increase retention (cheap on disk, expensive in RAM), build a snapshot endpoint (needed eventually anyway), or accept visible gaps (honest, but a product decision, not a default).

> Pretending this metric doesn't exist is how teams ship "mostly realtime" products that quietly lose messages on bad networks.

---

## Beat 10. Fanout at scale: when local maps stop being enough

> A map lookup per subscriber is fine until one channel has **hundreds of thousands** of subscribers across many edges. **Trees fix subscriber count — not publish rate.** Keep those two problems separate.

A 1,024-member WhatsApp group never hits this. A broadcast channel, a livestream chat, or a workspace-wide announcement does.

![Fanout tree for hot channels](./assets/websockets-sse-internals-production/10-fanout-tree.svg)

Naive options and how they fail:

- **Publish to every edge, filter locally** — simple, but every edge burns CPU on a map miss for events it doesn't want.
- **Channel-to-edge registry** — routes only to interested edges, but the registry churns when channels are short-lived.
- **User-to-edge registry** — stable for direct events, but multi-device users complicate it (one user on three edges).

For very large subscriber sets, the shape that scales is a tree:

```
publisher
  └── live bus (channel-level topic)
        └── regional aggregator (one per region per hot channel)
              └── edge (one per data center per hot channel)
                    └── connection (one per local subscriber)
```

Each layer fans out by a bounded factor (8–32), so a 200k-subscriber channel at depth 4 and fanout 30 leaves each aggregator ~7,000 downstream targets — back in map-lookup territory. The tradeoff: depth adds latency (a 4-layer tree ≈ 3 hops, fine for chat at 200–500 ms end-to-end; a low-latency dashboard caps at two layers).

**Promotion is threshold-driven.** Don't pre-build trees — most channels never need them. Below the threshold a channel lives on the flat live bus; above it (say, 10k subscribers) it gets its own topic plus an aggregator layer. Promotion and demotion must not lose or duplicate in-flight events; the clean pattern is mark-promoting → replay to both paths over a short overlap window → migrate at next reconnect (symmetric for demotion).

**What trees don't solve:** publish-rate scaling. 100k subscribers × 1,000 msg/sec = 100M deliveries/sec is a product problem — rate-limit publishers, coalesce server-side, or summarize. No data structure saves you.

---

## Beat 11. Reconnect storm: pricing the third meter

> The third meter, priced. **A node with 200,000 sockets should not disappear — it should resign.** Readiness first, drain second, exit last.

![Drain timeline with jitter window](./assets/websockets-sse-internals-production/11-drain-timeline.svg)

A rolling deploy closes every socket on a node; each client reconnects, and the reconnect path is expensive on TLS handshakes, durable-log replay, and index writes. Most of that work has to happen somewhere — **the only thing a drain controls is how concentrated in time it is.**

**Receipts — where the cost lands, per 200k-node deploy:**

| Resource | Per reconnect | Per 200k-node deploy |
| --- | --- | --- |
| TLS handshake CPU (1.3, X25519) | ~0.5 ms | 100 seconds of CPU time |
| Durable log replay read | ~1–5 ms (cursor lookup + N events) | 200–1000 seconds of read time |
| Subscription index writes | ~1 µs per channel × ~4 channels | 800 ms of write-lock time |
| Live bus subscription register | ~1 ms | 200 seconds |

The mechanism is one formula worth remembering:

```
peak_reconnect_rate ≈ disconnects_per_node / max(drain_window, jitter_window)
```

Without jitter, a fixed 2-second backoff makes every client pile back at once — peak ≈ the disconnect rate (~3,300/sec), about 1.65 cores of handshake on every remaining node simultaneously. Add a server-sent drain hint with a 30-second jitter window and the same wave spreads out, roughly halving the peak; widen the window and it keeps dropping. For a 240-node fleet draining one node at a time, the other 239 each absorb ~840 reconnects total — at 30-second jitter that's ~28/sec/node, invisible.

The drain protocol:

1. Flip `/readyz` to false. Wait for load balancer propagation (typically 5–15 seconds).
2. Stop accepting new subscriptions on existing connections.
3. Send a drain message (WebSocket app frame or SSE event) with `retry_after_ms` and `jitter_ms`.
4. Wait a fixed flush window (e.g., 5 seconds) for outbound queues to drain.
5. Send close frame with code 1012 (service restart) or 1001 (going away).
6. Remove hub entries; cancel pumps.
7. Exit process.

```json
{"type": "server_draining", "retry_after_ms": 1000, "jitter_ms": 30000}
```

```
event: server_draining
data: {"retry_after_ms":1000,"jitter_ms":30000}

```

The client treats `retry_after_ms` as a floor and adds a uniform random delay up to `jitter_ms`.

> A drain costs 30–60 seconds; a panic-disappearance costs 1 second — and is ~50× more expensive measured in fleet-wide reconnect CPU. Resign, don't vanish.

---

## Beat 12. The path between client and server has its own timers

> A long-lived connection is at the mercy of every box in the path, and **the shortest idle timer wins.** The whole beat is one inequality: **heartbeat < the shortest idle timer in the path.**

![Timer stack inequality](./assets/websockets-sse-internals-production/12-timer-stack.svg)

A typical public-internet path, ordered by how short the timer tends to be:

| Hop | Typical idle timer | Notes |
| --- | --- | --- |
| Mobile carrier NAT | 60–300 s | Varies wildly by carrier; LTE often shorter than Wi-Fi |
| Corporate proxy | 60–600 s | If present, often the shortest |
| CDN / edge proxy | 60–600 s | Configurable; varies by tier |
| Cloud load balancer | 60–4000 s | AWS ALB default 60s, GCP HTTP(S) LB default 600s |
| Origin server idle timeout | application-controlled | Set this yourself |

```
heartbeat_interval < min(all idle timers in path)
```

If any hop's idle timer is shorter than your heartbeat, the connection dies silently and the client only finds out when the next event fails to flow. **~20 seconds is a safe default** — it fits inside the most aggressive carrier NAT you're likely to meet.

### SSE-specific traps

SSE rides over normal HTTP, so HTTP-aware intermediaries can interfere in ways WebSocket avoids.

- **Proxy buffering.** Some proxies hold response bytes until a chunk fills, so events arrive in 30-second batches in production but work fine locally. Two headers prevent it: `Cache-Control: no-cache, no-transform` and `X-Accel-Buffering: no`. `no-transform` is standard; `X-Accel-Buffering` is nginx's opt-out, copied by several other proxies. Use both.
- **HTTP/2 multiplexing.** SSE streams share one connection (killing the "6 per origin" limit), but they also share flow control — a stuck stream can stall siblings if the server doesn't drain promptly. Set per-stream window sizes generously.
- **`http.Server.WriteTimeout`.** It covers the entire response lifetime, so it kills a stream regardless of how recently you wrote. Set `WriteTimeout = 0` on the streaming server (use per-write deadlines via `http.NewResponseController`) or run streaming on a dedicated server instance.

### WebSocket-specific traps

- **Upgrade support at the load balancer.** Not every L7 LB passes the `Upgrade` header. AWS ALB does (with explicit config); NLBs pass it through transparently; some legacy proxies strip it. Test the path end-to-end before assuming.
- **Max connection lifetime.** Some LBs cap connection age; when the cap fires, every connection on the LB cycles at once — the symptom looks exactly like a deploy. Same fix: drain hint before the close fires, plus client jitter. Detection: a clock-aligned disconnect spike every N minutes.
- **HTTP/2 extended CONNECT (RFC 8441).** Gives WebSocket the same multiplexing as SSE-over-HTTP/2, but every hop must support it — one that doesn't forces a fallback, so most fleets still upgrade at the HTTP/1.1 layer.

---

## Beat 13. Security on long-lived endpoints

> Security has two phases — connect-time and runtime — and **the bug to avoid is doing everything at connect and nothing at runtime.** A connection authorized 30 minutes ago, against permissions since revoked, is now over-privileged.

Connect-time checks:

| Check | Why |
| --- | --- |
| TLS required | Cookies and tokens must not cross plaintext |
| Authentication | Bind connection to user, tenant, device |
| `Origin` validation (WebSocket) | Browser WebSocket isn't CORS-protected the way `fetch` is |
| Connect-token freshness | Short-lived token rejects stale connect attempts |
| Per-IP and per-user connection caps | Cheap connection exhaustion is the first attack vector |
| Subscription-set quota (Beat 6) | One connection should not be able to scan all channels |

`Origin` deserves a paragraph. A browser will happily open a WebSocket from `evil.com` to `app.example.com`, attaching `app.example.com`'s cookies as it does, because SameSite is incomplete protection and CORS doesn't cover the WebSocket API. The defense is two layers: validate `Origin` server-side against an allowlist **and** require a short-lived connect token obtained via a CORS-protected XHR — the token defeats the browser-origin bypass outright.

Runtime gates:

| Gate | Trigger | Action |
| --- | --- | --- |
| Subscription authorization | Every `subscribe` message | Check ACL against current state, not handshake state |
| Message-type allowlist | Every inbound message | Reject unknown types before business logic |
| Payload size limit | Every inbound frame | Enforce on the frame, not the assembled message |
| Inbound rate limit | Every inbound message | Per connection AND per tenant |

The hardest gate is permission revocation. Three options, increasing in strictness: **short max-connection-age** (reconnect rechecks permissions; simple, but costs a handshake every N minutes), **reauthorization on sensitive events** (cheap if the sensitive-event rate is low), and **server-initiated close on permission change** (cleanest semantics, needs control-plane integration). Most fleets combine all three: short max-age baseline, server-initiated close for high-stakes revocations (logout-from-all-devices, suspension), and reauth on a handful of explicitly sensitive event types.

**SSE note.** SSE rides normal HTTP, so it inherits browser CORS and cookie behavior — `Origin` matters less. But long-lived GETs mean a stale authorization can leak data for hours; the mitigations apply identically, and max-connection-age is especially easy because the automatic reconnect transparently picks up new cookie-based credentials.

---

## Beat 14. Observability that matches the meters

> Request-style metrics (count, latency, status) describe the front door; they say almost nothing about 200,000 long-lived connections. **Make the metrics connection-native, and organize them by the three meters** — that mapping is the recall device.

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
| `connect_attempts_total{result}` | Auth, origin, capacity, edge-failure breakdown |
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
| Slow-consumer containment | One slow client cannot raise p99 fanout latency for others |

Logs stay sparse and structured — one line per connection close, never one per message:

```
conn_id, user_id_hash, tenant_id, transport, edge_id,
close_code, close_reason, age_ms, messages_in, messages_out,
max_queue_depth, last_cursor, remote_ip_class
```

Raw user IDs, tokens, payloads, and full IPs don't belong here unless your privacy model explicitly allows them — realtime logs are high-volume and end up in many places.

> The staff signal isn't owning a dashboard. It's being able to point at any production anomaly and name which of the three meters degraded first.

---

## Beat 15. Choosing between WebSocket and SSE

> With the machinery on the page, the decision is mechanical. Both move events server→browser, so the question isn't capability — it's **which obligation is smaller for this product.**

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
| Cost shape | Per-connection memory dominates (~33 KB either way) | Same, but you pay for bidirectional capability you must justify |

> SSE is a long HTTP response with a built-in cursor. WebSocket is a long-lived bidirectional pipe with almost no application semantics. **Choose the smaller obligation.**

The bad default is "WebSocket for everything." It works in a demo because a demo has one browser, one server, no load balancer, no deploy, no slow consumers, and no mobile network transitions. Production has all five. **Default to SSE for server→client push; reach for WebSocket only when the browser must also send low-latency messages on the same long-lived connection.**

---

## Beat 16. What this doesn't solve

> WebSocket and SSE are the **last-mile transport.** Naming what they don't do is what separates a staff answer from a demo.

| Problem | Why the transport doesn't solve it |
| --- | --- |
| Exactly-once delivery | Networks retry, clients reconnect, servers fail mid-write. The achievable contract is at-least-once with idempotent client reducers. |
| Durable storage | Socket delivery is not storage. The durable log is. |
| Global ordering | Most logs order only within a channel, user inbox, or partition. |
| Offline mobile push | APNs and FCM are separate systems. A user offline for a day is not a realtime problem. |
| Conflict resolution | Collaboration needs OT, CRDT, locks, or domain-specific merging. |
| Authorization revocation latency | Long-lived connections need explicit recheck or server-initiated close (Beat 13). |
| Hot-channel publish rate | Trees handle subscriber count, not message rate. Product-level rate-limiting or coalescing is required. |
| Abuse prevention | Quotas, caps, and rate limits at every dimension (connections, subscriptions, message rate, payload size). |

The most common false promise is exactly-once. The realistic contract:

```
Server writes each durable event once.
Client may receive an event more than once.
Client deduplicates by event ID.
Client can recover missed events while cursor is within retention.
```

This is at-least-once delivery with idempotent application — the right contract for almost every realtime product. If a stakeholder asks for exactly-once over WebSocket, ask which user-visible bug they're preventing. The answer is usually "duplicate side effects from retries," which idempotency solves directly.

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
THE METERS — what a connection costs
  bytes per idle connection ......... ~33 KB, mostly TLS buffers
  bytes per idle minute ............. heartbeats; 4x shorter = 4x the egress bill
  reconnects per deploy ............. rate = disconnects / max(drain, jitter)

TWO TRANSPORTS — the wire
  SSE ......... long HTTP response + built-in cursor (Last-Event-ID), no client->server
  WebSocket ... framed full-duplex pipe; app owns schema, ping, reconnect, resume

TWO PATHS — delivery
  durable log ... the TRUTH: owns ordering, replay, audit; never loses within retention
  live bus ...... the DOORBELL: owns wake-up latency; carries event IDs; allowed to lose
  event ID ...... the bridge between them

ONE QUEUE — per connection
  bounded; non-blocking offer; slow-consumer policy BY EVENT CLASS
  invariant: the socket queue is a delivery CACHE, not the source of truth

ONE CLEANUP — the lifecycle
  idempotent remove() callable from read pump, write pump, or drain controller
  cancels context, closes send chan, deletes from every index

ONE DRAIN — the deploy
  /readyz false -> wait LB -> stop subscriptions -> drain hint with jitter ->
  flush queues -> close -> remove -> exit         (a node should resign, not vanish)

ONE SENTENCE
  WebSocket and SSE are the last-mile connection. The realtime SYSTEM is the
  durable event model, fanout topology, cursor contract, backpressure policy,
  and operational lifecycle around that connection.
```
