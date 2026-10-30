# Connections, HTTP, and RPC

## 1. The prompt

> "A phone in Bangalore opens the order screen of your app. The screen needs ten API calls from your edge in Virginia, 200 ms away, and the order service behind that edge calls the catalog service 2,000 times a second. Which protocol carries each hop, how many connections are open, and what keeps them working across an idle period and a deploy?"

```text
phone (Bangalore)  ──200 ms RTT──►  edge (Virginia)  ──1 ms──►  order service  ──1 ms──►  catalog service
     mobile network, loss and IP changes              datacenter network, low loss, high call rate
```

A round trip (RTT) is the time for one packet to reach the other end and its answer to come back. The phone's 200 ms is a realistic Bangalore-to-Virginia figure, and the 1 ms inside a datacenter is the number to carry for any same-region hop.

The two hops answer the prompt differently because their RTT, their loss rate, and their call rate differ by orders of magnitude. The screen's first call, `GET /v1/orders/4217`, and the order service's call to the catalog service, `GetItem(sku-91)` at 2,000 a second and 25 ms each, are the two calls every section returns to.

## 2. A new connection for every request

Start with the design HTTP/1.0 used: open a connection, send one request, read the response, close. Nothing is kept, so nothing can go stale.

The phone pays for the setup before any byte of the answer arrives:

```text
                                     round trips   at 200 ms RTT
TCP handshake                             1           200 ms
TLS 1.3 handshake                         1           200 ms
GET /v1/orders/4217 and its response      1           200 ms
---------------------------------------------------------------
fresh connection, TLS 1.3                 3           600 ms
fresh connection, TLS 1.2                 4           800 ms
```

![Round trips before the response arrives, for TLS 1.2, TLS 1.3, QUIC, and a connection already open](assets/connections-http-and-rpc/01-setup-cost.svg)

Two thirds of that 600 ms is setup. Ten calls one after another cost 6 s. The screen can run them on ten connections at once and finish in about 600 ms, which replaces the latency problem with ten handshakes to pay for, and section 6 shows why browsers cap that parallelism at six.

### The TCP handshake

```text
client                                   server
  SYN, seq=ISN_c          ─────────►     LISTEN → SYN_RCVD
                          ◄─────────     SYN+ACK, seq=ISN_s, ack=ISN_c+1
  ACK, ack=ISN_s+1        ─────────►
  ESTABLISHED                            ESTABLISHED
```

Both sides have to agree on starting sequence numbers before either can tell a lost segment from a reordered one or a duplicate. The initial sequence number (ISN) is randomized so that an attacker who cannot see the traffic cannot guess it and inject bytes into the stream.

The third packet carries the client's ACK, and the client may send its request alongside it. That is why the handshake costs one RTT of waiting rather than one and a half.

> [!IMPORTANT]
> A connection is matching state in two kernels: sequence numbers, windows, and timers. No router in between holds it. The handshake proves only that both kernels held matching counters at one instant, and says nothing about whether the path still works five seconds later. Section 5 is about what happens when that stops being true.

TCP Fast Open lets a returning client put data in the SYN and skip this round trip. Middleboxes strip or drop the option often enough that it is rarely usable end to end. Section 7 removes the same round trip in a way that middleboxes cannot interfere with.

### What TLS adds

TLS runs a second handshake on top of the first one. Certificates and key agreement belong to [Public-Key Cryptography](../02-identity-and-access/01-public-key-cryptography.md); the connection lifecycle needs these five jobs from it:

| Job | Mechanism |
|---|---|
| Is this the right server? | Certificate chain validation and a hostname match |
| Does the server hold that certificate's private key? | A signature over the handshake transcript |
| Agree a shared secret without sending one | Ephemeral key agreement (ECDHE, X25519), which also gives forward secrecy |
| Protect the bytes | AES-GCM or ChaCha20-Poly1305 |
| Detect tampering with the handshake itself | The transcript hash feeds key derivation, checked by the `Finished` message |

| Version | Fresh handshake | Resumed from a session ticket |
|---|---|---|
| TLS 1.2 | 2 RTT | 1 RTT |
| TLS 1.3 | 1 RTT | 1 RTT, or 0 RTT with early data |

Two `ClientHello` extensions change system design. ALPN (Application-Layer Protocol Negotiation) carries the client's list of protocols, such as `h2` and `http/1.1`, and the server picks one. That negotiation is how a single port 443 listener serves several HTTP versions, and how the edge decides which version it can speak back. SNI (Server Name Indication) carries the hostname the client wants, so one IP address can serve certificates for many sites. SNI travels in clear text, which is why firewalls can filter on it; Encrypted Client Hello encrypts it, with the server publishing its key in a DNS HTTPS record.

> [!WARNING]
> TLS 1.3 early data (0-RTT) can be captured and replayed by an attacker, which runs the request twice. Accept early data only for requests that are safe to repeat, such as a `GET` with no side effects. Servers and CDNs reject or replay-protect it for everything else.

### What the handshakes cost the server

A fresh TLS 1.3 handshake with X25519 key agreement and an ECDSA P-256 certificate costs the server a few hundred microseconds of CPU for the asymmetric work, with the exact figure depending on the CPU and the TLS library. Taking 0.5 ms, a server absorbing 5,000 fresh connections a second spends 2.5 cores before it runs any application code:

```text
5,000 handshakes/s × 0.5 ms = 2.5 cores of pure handshake
```

An RSA-2048 certificate makes the server's signature several times more expensive than ECDSA, which is why certificate choice shows up in CPU graphs during a reconnect storm. A resumed handshake skips the asymmetric work almost entirely.

### Closing the connection, and TIME_WAIT

```text
side A (closes first)                    side B
  FIN                     ─────────►     CLOSE_WAIT (B's app must still call close)
                          ◄─────────     ACK
                          ◄─────────     FIN
  ACK                     ─────────►
  TIME_WAIT (60 s on Linux)              CLOSED
```

Each direction closes separately, so a connection where A has finished sending and still reads is legal. A socket sitting in `CLOSE_WAIT` means the local application never called `close()` on a connection the peer already finished with. That is a file descriptor leak in the application, not a network fault.

The side that sends the first FIN then holds that connection's 4-tuple (source IP, source port, destination IP, destination port) in `TIME_WAIT`. The purpose is to keep a late, duplicated segment from the connection that just ended out of a new connection that reuses the same four numbers. Linux fixes the wait at 60 s and does not expose a tunable for it.

Only the side that opens connections can run out of ports, because only that side picks a fresh ephemeral source port each time. A server's listening port is shared by every connection it accepts, so `TIME_WAIT` on a server costs memory and not ports.

That makes the internal hop the one at risk. The order service opens the connections to the catalog service, and closing one per call gives it a hard ceiling:

```text
ephemeral ports (Linux default 32768–60999)             28,232
TIME_WAIT                                               60 s
new connections/s to one (dst IP, dst port)   28,232 / 60 ≈ 470/s
```

The prompt asks for 2,000 calls a second to one catalog address, four times that ceiling, so `connect()` starts failing with `EADDRNOTAVAIL`. Setting `net.ipv4.tcp_tw_reuse`, widening the port range, or adding backend addresses raises the ceiling, and none of them removes the reason it exists.

Both hops have now failed for unrelated reasons: the phone waits 600 ms per call, and the order service runs out of source ports. The fix for both is to stop throwing the connection away.

### Check yourself

<details><summary>1. The edge terminates TLS 1.2 and the phone's screen makes its ten calls one after another on fresh connections. How much of the total is setup?</summary>Each call costs 4 RTT, of which 3 are setup: 800 ms total and 600 ms of setup. Ten calls cost 8 s, 6 s of it setup. Moving the edge to TLS 1.3 saves one RTT per call, so 2 s.</details>

<details><summary>2. The catalog service closes each connection after answering instead of the order service closing it. Does that remove the port ceiling?</summary>No. The order service still picks a fresh ephemeral source port for every connection it opens, and it cannot reuse that port until the 4-tuple is free. What changes is where <code>TIME_WAIT</code> sits: the catalog service now holds the records, paying memory, and the order service's own sockets clear sooner. The ceiling moves but the port churn stays, so the answer remains connection reuse.</details>

## 3. Reusing one connection: keepalive and the pool

Keeping the connection open after the response means the handshakes are paid once instead of once per call. HTTP calls this keepalive, it is the default in HTTP/1.1, and `Connection: close` on a request or response turns it off for that connection.

For the phone, the first call still costs 600 ms and each later call costs one RTT:

```text
ten calls, fresh connection each   10 × 600 ms          = 6.0 s
ten calls, one reused connection   600 ms + 9 × 200 ms  = 2.4 s
```

For the order service, reuse removes the port ceiling outright. A connection it keeps is a connection it never has to open, so no ephemeral port is consumed and no `TIME_WAIT` record is created.

### The pool

A client keeps its open, already-negotiated connections in a pool, keyed by where they lead:

```text
key     (scheme, host, port)
value   idle connections to that destination
get()   take an idle connection, or dial a new one if none is idle
put()   return the connection once the response body has been read to the end
reap()  close connections that have been idle longer than the idle timeout
```

The socket itself is cheap. The handshakes are what the pool is saving, which is why a pool that holds too few connections is close to having no pool at all.

How many does the order service need? Concurrency is arrival rate multiplied by service time (Little's law):

```text
2,000 calls/s × 25 ms = 50 calls in flight at any instant
```

With one request per connection at a time, 50 in flight needs about 50 connections to the catalog service, plus headroom for jitter. Section 6 changes this number.

Go's `http.DefaultClient` is the wrong starting point for a service like this, for three reasons:

- `DefaultMaxIdleConnsPerHost` is 2. The order service needs about 50, so connections past the second are closed after use and re-dialed, and most calls pay a handshake.
- `MaxConnsPerHost` is 0, meaning unlimited. A burst opens as many sockets as there are concurrent calls and can exhaust file descriptors or ports.
- `http.DefaultClient` has no `Timeout`, so a catalog instance that accepts the connection and never answers holds the caller's goroutine indefinitely.

```go
var catalogTransport = &http.Transport{
	Proxy: http.ProxyFromEnvironment,
	DialContext: (&net.Dialer{
		Timeout:   5 * time.Second,
		KeepAlive: 30 * time.Second,
	}).DialContext,

	MaxIdleConns:        200,
	MaxIdleConnsPerHost: 50, // the 50 from Little's law, kept idle between bursts
	MaxConnsPerHost:     100,

	IdleConnTimeout:       60 * time.Second,
	TLSHandshakeTimeout:   5 * time.Second,
	ResponseHeaderTimeout: 10 * time.Second,
}

var catalogClient = &http.Client{
	Transport: catalogTransport,
	Timeout:   30 * time.Second,
}
```

| Setting | Failure it prevents |
|---|---|
| `Dialer.Timeout` | A SYN that is silently dropped holds the caller until the kernel gives up |
| `Dialer.KeepAlive` | Dead peers on idle pooled connections are never noticed (section 5) |
| `TLSHandshakeTimeout` | A stuck TLS terminator stalls the caller after the TCP handshake succeeded |
| `ResponseHeaderTimeout` | A server that accepts the request and never sends a status line |
| `IdleConnTimeout` | Handing out connections the server has already closed (section 4) |
| `MaxIdleConnsPerHost` | Re-handshaking because the pool threw away connections it could have kept |
| `MaxConnsPerHost` | An unbounded socket count during a burst; calls past the cap queue instead |
| `Client.Timeout` | No overall deadline, including the time spent reading the body |

Two habits matter more than any of those values.

The first is one `Transport` per process, shared by every caller. A new `http.Client` with a new `Transport` per request throws the pool away each time, so every request handshakes and the settings above never take effect.

> [!IMPORTANT]
> The second is to read the response body to the end and close it. Until the body is fully read, the client does not know where the next response starts on that connection, so it discards the connection rather than returning it to the pool. A handler that reads only the fields it needs and returns will empty the pool under load, and every call starts dialing again.

```go
defer func() {
	io.Copy(io.Discard, resp.Body) // finish the body so the connection can be reused
	resp.Body.Close()
}()
```

### Check yourself

<details><summary>1. The catalog service's latency rises from 25 ms to 100 ms while the call rate stays at 2,000/s. What happens to a pool capped at <code>MaxConnsPerHost: 100</code>?</summary>In-flight calls become 2,000/s × 100 ms = 200, above the cap of 100. The pool hands out its 100 connections and the remaining calls queue inside the client waiting for one, so client-side latency grows beyond the 100 ms the catalog service is adding. The cap is doing its job by bounding sockets, and the queue wait is the signal to watch; without <code>Client.Timeout</code> those queued calls have no deadline.</details>

<details><summary>2. A caller sets <code>MaxIdleConnsPerHost: 50</code> but creates its <code>http.Client</code> inside the request handler. What does the metric "TLS handshakes per second" show?</summary>It tracks the request rate, close to 2,000/s. Each handler builds a new <code>Transport</code> with an empty pool, dials, handshakes, and then becomes garbage, so the idle setting never applies to a second request.</details>

## 4. Ordering the idle timers

A pooled connection spends most of its life idle, and every hop it passes through is counting that idle time with a timer of its own. The first timer to fire closes the connection, and whoever closes it decides whether the next request fails.

![Four idle timers counting the same idle period, with the carrier NAT expiring first](assets/connections-http-and-rpc/02-idle-timers.svg)

The figure takes one set of values: a 60 s client pool, a 120 s order service, a 350 s network load balancer, and a 45 s carrier NAT. Only the first three are configured by anyone on the team. The ranges those come from:

```text
HTTP client pool idle      60–90 s     (Go DefaultTransport: 90 s)
HTTP server idle           60–120 s
Load balancer idle         60 s (AWS ALB default, range 1–4000 s) to 350 s (AWS NLB, TCP, fixed)
NAT idle on the path       30–300 s on mobile carriers, and invisible to both ends
```

Two orderings follow from this, and they are the answer to "what keeps the connection working across an idle period".

The client's idle timeout must be shorter than the server's, with margin, such as 60 s against 120 s. The client is the only side that knows when it intends to send the next request. If the server's timer fires first, its FIN can still be travelling when the client takes that same connection out of the pool and writes `GET /v1/orders/4217` onto it. The write succeeds locally, because the kernel accepts the bytes into its send buffer, and then the read returns `EOF` or `connection reset`. The visible symptom is that the first request after a quiet period fails and an immediate retry succeeds.

Every timer you control must be shorter than every timer on the path you do not control, which means the NAT and the load balancer. A middlebox that drops its state while both ends still believe the connection is open leaves nobody to send a FIN, which is the subject of section 5. When a connection has to stay idle for longer than the shortest timer on the path, something must keep sending on it.

```text
client idle timeout  <  server idle timeout  <  load balancer idle timeout
heartbeat interval   <  min(NAT idle, load balancer idle)
```

> [!NOTE]
> Behind a load balancer the LB is the client of the backend, so the rule applies again one hop in: the backend's idle timeout has to exceed the LB's idle timeout for its backend connections. Reversed, the LB hands out connections the backend has already closed and turns them into 502s.

### The server's own timers

Idle time is one of four clocks a server runs on a connection. The other three bound a request that is in progress:

```go
srv := &http.Server{
	Addr:              ":8443",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,   // headers must arrive promptly
	ReadTimeout:       15 * time.Second,  // the whole request, body included
	WriteTimeout:      30 * time.Second,  // the whole response; 0 on a streaming server
	IdleTimeout:       120 * time.Second, // longer than the client's 60 s and the LB's
}
```

`ReadHeaderTimeout` is the one to set first on anything public. Without it, a client that sends its headers one byte per minute occupies a connection and its goroutine for as long as it likes, and a few thousand such connections from one attacker exhaust the server with almost no bandwidth. `WriteTimeout` covers the entire response, so a server that streams a long response must set it to 0 and bound the work another way, through the request context.

### Check yourself

<details><summary>1. The edge pool uses Go's default 90 s idle timeout, and the order service behind it has <code>IdleTimeout: 60 * time.Second</code>. What does the error rate look like?</summary>The ordering is inverted: the server's timer fires 30 s before the client stops reusing the connection. Calls that land in that 30 s window go out on a connection the order service has already closed and fail with <code>EOF</code> or a reset, so a small, constant share of calls fails and succeeds on retry, concentrated after quiet periods. Raising the server to 120 s, or lowering the edge pool to 45 s, restores the ordering.</details>

<details><summary>2. With the figure's values, the NLB tolerates 350 s of idle time and the carrier NAT drops its mapping after 45 s. Which value does a heartbeat interval have to beat?</summary>The 45 s NAT timer, because the rule takes the minimum over every timer on the path and not the one visible in a console. The NLB's 350 s never binds; the carrier NAT is both the shortest and the one neither end can observe, so the heartbeat has to sit well under 45 s, which is where the usual 15 to 30 s comes from.</details>

## 5. Detecting a connection that is already gone

A connection is half-open when one end still believes it is open and the other end, or a middlebox along the path, has dropped its state. No FIN was ever sent, so nothing told the surviving end.

![A half-open connection: the client's write succeeds into a path with no state for it](assets/connections-http-and-rpc/03-half-open.svg)

It arises from any of these:

- The peer process was killed or its host lost power before its kernel could send a FIN.
- A NAT or load balancer dropped its mapping while the connection was idle, which is the case section 4 leaves open.
- The phone moved from Wi-Fi to LTE, so its source IP changed and the old 4-tuple no longer reaches it.
- A network partition healed onto different routes.

The surviving end sees nothing wrong:

```text
read()   blocks, possibly for hours, because no bytes and no FIN arrive
write()  succeeds, because the kernel has accepted the bytes into its send buffer
```

A successful `write()` means the kernel took the bytes, and nothing more. For data the kernel has queued and cannot get acknowledged, Linux retransmits for about 15 minutes before giving up (`tcp_retries2 = 15`), and `TCP_USER_TIMEOUT` shortens that for sockets with unacknowledged data. A connection that is idle in both directions produces no unacknowledged data, so even that 15-minute backstop never starts.

### Two things called keepalive

The name is used for two mechanisms at different layers, and an interview answer that does not say which one is being described cannot be scored.

| | TCP keepalive | HTTP keepalive |
|---|---|---|
| Question it answers | Is the peer still reachable? | Should this socket be reused for the next request? |
| Layer | Kernel | HTTP client and server |
| Sends traffic when idle | Probe segments | Nothing at all |
| What it gives you | Dead-peer detection and NAT refresh | No handshake after the first request (section 3) |

HTTP keepalive sends no bytes and therefore detects nothing. TCP keepalive sends an empty segment that requires an ACK after a configured idle period, and closes the socket when several probes in a row go unanswered. Its stock Linux settings are too slow to be useful for this:

```text
Linux defaults                        Tuned for ~60 s detection
  tcp_keepalive_time   = 7200 s         30 s
  tcp_keepalive_intvl  =   75 s         10 s
  tcp_keepalive_probes =    9            3
```

With the defaults a dead peer is noticed after 7200 + 9 × 75 seconds, which is over two hours. Go sets a 15 s idle period on sockets it dials and accepts when none is configured, and `http.DefaultTransport` asks for 30 s, so a Go service is already better off than the kernel default suggests.

### Three detectors, and which one each hop needs

| Layer | Mechanism | Detection time |
|---|---|---|
| Kernel | TCP keepalive | Over 2 h with defaults, about 60 s tuned |
| HTTP/2 | `PING` frame, echoed immediately by the peer (section 6) | Seconds to tens of seconds |
| Application | WebSocket ping, gRPC keepalive (section 8), a custom heartbeat | 10 to 30 s |

Request and response traffic rarely needs any of them. The next request on a pooled connection either succeeds or fails within its own deadline, and a retry on a fresh connection covers the failure as long as the request is safe to repeat. The order service calling the catalog service at 2,000 a second is in this category: its connections are never idle long enough to be dropped.

A connection that waits for the server to speak first is the case that needs a detector, because there is no next request to reveal the problem. The phone holding a connection open for push notifications can sit silent for minutes, and every one of those minutes is a chance for the carrier NAT to drop the mapping. Ping more often than the shortest idle timer on the path, and treat two or three missed replies as a dead connection rather than waiting for certainty.

### Check yourself

<details><summary>1. A long-lived connection carries a heartbeat every 30 s, under the figure's 45 s carrier NAT. Traffic flows normally, so why does the connection still die after the phone is carried into a lift?</summary>It does not die from the idle timer, which the 30 s heartbeat beats. Losing radio coverage stops the heartbeats from arriving at all, so the server misses two in a row and closes its side, which is the intended behaviour. The phone, meanwhile, has writes sitting unacknowledged in its kernel and sees nothing until its own missed-reply count trips. Both ends need the missed-reply rule; only the server having one leaves the phone writing into a connection that no longer exists.</details>

<details><summary>2. Why is tuning TCP keepalive to 60 s detection not a substitute for an application heartbeat on that connection?</summary>TCP keepalive proves the peer's kernel is answering, which does not prove the peer's application is reading. A process that is deadlocked, paused by a long garbage-collection cycle, or stuck on a lock still has a kernel that acks probes, so the connection looks healthy while no work is being done. An application heartbeat crosses the application layer on both ends and fails when the application cannot answer. TCP keepalive also sits below any proxy in the path and tests only the nearest hop's socket.</details>

## 6. Many requests on one connection: HTTP/2 streams

One limit survives everything so far. An HTTP/1.1 connection carries one request at a time, so the phone's ten calls on one reused connection still take 2.4 s, and the order service still needs about 50 connections to keep 50 calls in flight.

Head-of-line blocking is the name for one slow or lost item delaying unrelated items queued behind it. In HTTP/1.1 it sits at the HTTP layer: call two cannot start until call one's response is fully read. Two attempts to work around it inside HTTP/1.1 both failed:

- Pipelining lets the client send call two before response one arrives, but responses must come back in the order the requests were sent, so one slow response still blocks the ones behind it. Proxies handled it badly and browsers removed it.
- Domain sharding spread assets over `cdn1.`, `cdn2.` and so on to escape the six-connections-per-origin cap. It multiplies DNS lookups and handshakes, and splits congestion control across connections that are competing with each other.

What browsers actually do is open up to six connections per origin and accept the handshakes. HTTP/2 replaces that with one connection that carries many requests at once.

| Concept | What it is |
|---|---|
| Frame | A 9-byte header (length, type, flags, stream ID) and a payload |
| Stream | One request and response exchange, identified by a stream ID; client-initiated IDs are odd |
| HPACK | Header compression against a table both ends maintain, so repeated headers cost a few bytes |
| Flow control | Per-stream and per-connection windows; a sender may not exceed what the receiver has advertised |
| `SETTINGS_MAX_CONCURRENT_STREAMS` | The cap on simultaneously open streams per connection |
| `PING` | A liveness check the peer echoes immediately, which is the detector from section 5 |
| `GOAWAY` | "No new streams after ID N", used for graceful shutdown in section 9 |
| `RST_STREAM` | Cancels one stream and leaves the connection open |

Frames from different streams interleave on the wire, so the phone's ten calls go out together on one connection and the responses come back as they are ready, in any order. The ten calls cost one handshake and finish in roughly one RTT after it.

Browsers speak HTTP/2 only over TLS, negotiated through the ALPN extension from section 2. Plaintext HTTP/2 (`h2c`) is used inside service meshes where a sidecar has already handled TLS; Go reaches it through `golang.org/x/net/http2/h2c`, or from Go 1.24 through `http.Server.Protocols` with `UnencryptedHTTP2` set. HTTP/2 server push is removed from Chrome and is not worth designing around.

### What the pool looks like now

A pool to one host under HTTP/2 usually holds a single connection carrying many streams, so the binding limit changes. The order service's 50 concurrent calls to the catalog service no longer need 50 connections; they are 50 streams on one, well inside the usual cap of 100 to 128 that a server advertises (Go's HTTP/2 server defaults to 250). `MaxConnsPerHost` stops being the setting that matters, and `SETTINGS_MAX_CONCURRENT_STREAMS` takes its place.

The transport in section 3 will not get there on its own. Go negotiates HTTP/2 automatically only on a transport it fully controls, and setting a custom `DialContext` turns that off, so a pool that is meant to speak HTTP/2 also needs `ForceAttemptHTTP2: true`.

### Flow control and backpressure

Each stream has a window, and a receiver that stops reading lets its window fall to zero, at which point the sender's writes block. A consumer goroutine parked on something else therefore stalls its producer. This is the mechanism working as designed, and it is also the most common reason a stream stops making progress with no error anywhere.

### Head-of-line blocking at the transport

![One lost segment under HTTP/1.1 on six connections, HTTP/2 on one, and HTTP/3 on one](assets/connections-http-and-rpc/04-hol-blocking.svg)

TCP delivers bytes in order, and it cannot know that the bytes belong to independent streams. When one segment is lost, the receiving kernel holds every later byte it has already received until the retransmission arrives, and every stream on that connection waits with it. In the figure, the same lost segment stalls one connection out of six under HTTP/1.1 and all six streams under HTTP/2: head-of-line blocking moved from the HTTP layer down to the transport, where one connection carries everything.

That trade is good on the internal hop, where loss is rare, and it can be bad on the phone's. With 1 to 2% packet loss on a mobile network, HTTP/2 on one connection can finish behind HTTP/1.1 on six, where a loss stalls one connection and the other five keep delivering, which is the top panel of the figure.

### Check yourself

<details><summary>1. The phone's screen makes its ten calls over HTTP/2 on a network with no loss. What does it pay, compared with the 2.4 s from section 3?</summary>One handshake of 400 ms (TCP plus TLS 1.3 at 200 ms RTT) and then all ten calls in flight together, so about 600 ms in total. The saving comes from removing nine serialized round trips, not from a cheaper handshake.</details>

<details><summary>2. The order service's calls to the catalog service each return 2 MB. Streams keep stalling even though the catalog service is not slow. Where would you look first?</summary>At flow control, and at whether the caller is reading each response body promptly. Fifty concurrent 2 MB responses on one connection exhaust the per-connection window long before the per-stream windows, so every stream waits on a receiver that is not draining. The fix is to read bodies to the end as section 3 requires, and to raise the connection and stream window sizes for a high-throughput link. A per-stream cap of 100 streams does not help here, because the limit is bytes in flight and not stream count.</details>

## 7. HTTP/3 over QUIC

Section 6 left two problems on the phone's hop. One lost segment stalls every stream on the connection, and when the phone changes network its IP changes, which ends the connection and forces a full handshake. Both come from the same place: the streams are an HTTP-layer idea layered on a transport that knows only one ordered byte stream, identified by its 4-tuple.

QUIC moves streams into the transport. It runs in user space over UDP, which is how a new transport can be deployed at all when middleboxes mangle changes to TCP.

| Property | What QUIC does |
|---|---|
| Streams | Each stream is ordered independently, so a loss on stream 3 does not hold up stream 5 |
| Encryption | TLS 1.3 is part of the transport; there is no plaintext QUIC |
| Handshake | 1 RTT for transport and TLS together, or 0 RTT on resumption |
| Connection identity | A connection ID carried in every packet, instead of the 4-tuple |
| Loss recovery | Packet numbers are never reused, so an ACK is never ambiguous |

Combining the transport and TLS handshakes is what takes the phone's fresh request from 3 RTT to 2 RTT, which is the 400 ms bar in the section 2 figure.

Connection migration is the part that matters for the prompt's mobile client. Because the connection is identified by its connection ID and not by the 4-tuple, the phone moving from Wi-Fi to LTE sends its next packet from a new address with the same connection ID, the server validates the new path, and the connection continues. The equivalent TCP connection would have to be rebuilt and its request retried.

> [!IMPORTANT]
> Migration works only if the server side routes by connection ID. An L4 load balancer that hashes the 4-tuple sends the migrated packets to a different server, which holds no state for that connection and drops them. QUIC-aware load balancers encode the server's identity inside the connection ID so that routing follows the connection.

A browser does not know a site speaks HTTP/3 until it is told, through an `Alt-Svc` response header or a DNS HTTPS record, so the first visit usually runs over HTTP/2 and later ones upgrade. When UDP 443 is blocked, which some corporate networks still do, the client falls back to TCP.

Two costs decide where HTTP/3 is worth running:

- CPU. QUIC encrypts and processes each packet in user space, while kernel TCP has decades of offloads behind it. UDP GSO and GRO narrow the gap without closing it, so on the internal hop, where loss is rare, HTTP/2 over TCP is usually cheaper for the same work.
- Visibility. Middleboxes cannot inspect QUIC, and a packet capture shows encrypted payloads unless the endpoint exports its keys through `SSLKEYLOGFILE`.

This is why the usual deployment, and the answer to the prompt's first hop, terminates HTTP/3 at the CDN or edge proxy and speaks HTTP/2 or HTTP/1.1 from there to the origin. Go's standard library has no HTTP/3; `github.com/quic-go/quic-go/http3` supplies `http3.Server` and `http3.Transport` when an origin has to speak it directly.

Putting one lost packet through all three versions gives the comparison to carry:

```text
HTTP/1.1, 6 connections   loss on connection 3 stalls only that connection's call
                          paid 6 handshakes; no call shares a connection with 9 others

HTTP/2, 1 connection      loss stalls every stream until the retransmission arrives
                          paid 1 handshake

HTTP/3, 1 connection      loss stalls only the affected stream
                          paid 1 handshake; survives the phone changing network
```

Clients and servers settle the version per connection through ALPN, so a system can serve HTTP/3 with an HTTP/2 fallback at the edge and HTTP/1.1 inside, and the application handlers do not change.

### Check yourself

<details><summary>1. The team moves the internal hop from HTTP/2 to HTTP/3 and CPU on both services rises with no latency improvement. Why?</summary>The datacenter hop has almost no loss, so per-stream loss recovery has nothing to fix, and the 1 ms RTT makes the saved handshake round trip worth 1 ms. What remains is QUIC's per-packet user-space encryption and processing without the kernel offloads TCP gets. HTTP/3 pays off where loss and RTT are high and where clients change networks, which describes the phone's hop and not this one.</details>

<details><summary>2. HTTP/3 is enabled at the edge, and a group of users on one corporate network reports that the site got slower rather than faster. What is the likely cause?</summary>Their network blocks or throttles UDP 443. The client tries QUIC, waits for it to fail, and then falls back to TCP, so those users pay a delay before their first useful handshake. The signal is HTTP/3 versus HTTP/2 share split by network alongside connection setup time; the remedy is the fallback timing, not disabling HTTP/3 for everyone.</details>

## 8. Choosing an RPC style

Everything so far is the same for every call: a connection, a version, and timers. An RPC style is the convention layered on top for the shape of the conversation, the encoding of the messages, and who may speak when. The prompt has two calls with different shapes, `GET /v1/orders/4217` from a phone and `GetItem(sku-91)` between two services, and they get different answers.

![Four conversation shapes: one request and one response, one request and many responses, many requests and one response, and both directions at once](assets/connections-http-and-rpc/05-rpc-shapes.svg)

### REST

Resources have URLs, the method is an HTTP verb, and the body is usually JSON. Every CDN, proxy, web application firewall, gateway, and browser developer tool already understands it, and HTTP caching works all the way out to the edge.

```go
mux.HandleFunc("GET /v1/orders/{id}", func(w http.ResponseWriter, r *http.Request) {
	order, err := store.GetOrder(r.Context(), r.PathValue("id"))
	if errors.Is(err, sql.ErrNoRows) {
		http.Error(w, "not found", http.StatusNotFound)
		return
	}
	if err != nil {
		http.Error(w, "internal", http.StatusInternalServerError)
		return
	}

	etag := fmt.Sprintf(`"%d"`, order.Version)
	if r.Header.Get("If-None-Match") == etag {
		w.WriteHeader(http.StatusNotModified) // the phone keeps its copy; no body sent
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("ETag", etag)
	w.Header().Set("Cache-Control", "private, max-age=10")
	_ = json.NewEncoder(w).Encode(order)
})
```

The `ETag` exchange is worth the two extra lines on the phone's hop, because a 304 with no body turns a repeat call into one small round trip. That is the first hop decided: REST over HTTP/3 or HTTP/2 to the edge.

REST fits public APIs, CRUD domains, and cacheable reads. It fits badly where call rates are high and JSON size and parse cost start to show, where data arrives over time, and where a contract has to be enforced across languages, since OpenAPI documents the contract without enforcing it on the wire.

### gRPC unary

gRPC runs over HTTP/2 and uses Protocol Buffers for both the schema and the encoding. One call is one HTTP/2 stream, so everything in section 6 applies to it directly.

| Property | Effect |
|---|---|
| Schema first | A `.proto` file generates both sides, and a breaking change fails the build rather than a request |
| Binary encoding | Payloads are commonly a third to a half of the JSON size and parse several times faster |
| HTTP/2 transport | Many calls share one connection; deadlines travel with the call in the `grpc-timeout` header |
| Status codes | `grpc-status` in the HTTP/2 trailers, with codes such as `NOT_FOUND` and `UNAVAILABLE` |

```proto
syntax = "proto3";
package shop.v1;

service Catalog {
  rpc GetItem (GetItemRequest) returns (Item);
}
message GetItemRequest { string id = 1; }
message Item {
  string id          = 1;
  string name        = 2;
  int64  price_cents = 3;
}
```

```go
func (c *catalog) GetItem(ctx context.Context, in *pb.GetItemRequest) (*pb.Item, error) {
	it, err := store.GetItem(ctx, in.Id) // ctx carries the caller's deadline
	if errors.Is(err, sql.ErrNoRows) {
		return nil, status.Error(codes.NotFound, "item not found")
	}
	if err != nil {
		return nil, status.Error(codes.Internal, "db")
	}
	return &pb.Item{Id: it.ID, Name: it.Name, PriceCents: it.PriceCents}, nil
}
```

What gRPC gives up is inspectability, since `curl` cannot call it and `grpcurl` is needed instead, along with HTTP caching and direct use from a browser. Browsers reach gRPC through gRPC-Web or Connect by way of a proxy, and those carry unary and server-streaming calls only.

The 2,000 calls a second to `GetItem(sku-91)` are the case gRPC is for: a fixed internal contract, high rate, small messages, and no browser or CDN in the path.

Its keepalive settings are the section 5 detector in gRPC's own configuration:

```go
s := grpc.NewServer(
	grpc.KeepaliveParams(keepalive.ServerParameters{
		Time:             30 * time.Second, // PING after 30 s of inactivity
		Timeout:          10 * time.Second, // close if the ack does not come back
		MaxConnectionAge: 5 * time.Minute,  // GOAWAY, so clients rebalance (section 9)
	}),
	grpc.KeepaliveEnforcementPolicy(keepalive.EnforcementPolicy{
		MinTime:             20 * time.Second, // accept client pings no more often
		PermitWithoutStream: true,
	}),
)
```

> [!WARNING]
> The server's enforcement policy defaults to a `MinTime` of 5 minutes, and a client that pings more often than that is sent a `GOAWAY` with `too_many_pings` and has its connection closed. Client keepalive is off by default, so the failure appears only after someone enables it. Set the client's `Time` and the server's `MinTime` together, as above.

### gRPC streaming

| Shape | Conversation | Example |
|---|---|---|
| Server streaming | One request, many responses | Tail a log, follow a long job's progress |
| Client streaming | Many requests, one response | Upload in chunks, batch writes |
| Bidirectional | Both sides send when they have something | Control planes, service-to-service chat |

```proto
service Telemetry {
  rpc Tail(TailRequest) returns (stream Event);       // server streaming
  rpc Upload(stream Chunk) returns (UploadAck);       // client streaming
  rpc Chat(stream Message) returns (stream Message);  // bidirectional
}
```

```go
func (s *telemetry) Tail(req *pb.TailRequest, srv pb.Telemetry_TailServer) error {
	ch, cancel := bus.Subscribe(req.Topic)
	defer cancel()
	for {
		select {
		case <-srv.Context().Done(): // the client went away, or its deadline passed
			return srv.Context().Err()
		case ev := <-ch:
			if err := srv.Send(&pb.Event{Body: ev}); err != nil {
				return err
			}
		}
	}
}
```

`Send` blocks when the stream's flow-control window is full, which is section 6's backpressure reaching application code. The `Done()` case is what releases this handler when the client disappears; without it the handler stays parked on the channel until keepalive eventually closes the connection, holding its subscription and its goroutine. For a bidirectional stream, run `Recv` in one goroutine and `Send` in another, call `CloseSend` when the client has finished, and wait for `Recv` to return `io.EOF`.

### Streaming to a browser

Browsers cannot open a gRPC bidirectional stream. Their options are SSE for server-to-client over plain HTTP with reconnection and resume built in, WebSocket for both directions on an upgraded connection, long polling where a proxy breaks everything else, and WebTransport over HTTP/3. [WebSockets and SSE](03-websockets-and-sse.md) covers their internals and the realtime delivery patterns built on them.

### The choice, by conversation shape

| Conversation | Style |
|---|---|
| Public, cacheable read | REST |
| Internal call, high rate, fixed schema | gRPC unary |
| One request, many responses to a service | gRPC server streaming |
| One request, many responses to a browser | SSE |
| Many requests, one response | gRPC client streaming, or a chunked or multipart POST |
| Both directions between services | gRPC bidirectional |
| Both directions with a browser | WebSocket, or WebTransport where it is available |
| Clients behind proxies that break streaming | Long polling as the fallback |

Use REST until a specific need appears for something else. Use gRPC internally where the schema and the message density earn the lost tooling. Use a streaming style only when the data genuinely arrives over time, and a realtime transport only when the server has to speak without being asked.

### Check yourself

<details><summary>1. A team proposes gRPC for the phone-facing API to get one schema across the whole system. What does that cost?</summary>A proxy in the path to translate gRPC-Web or Connect, no bidirectional streaming from the browser, and the loss of HTTP caching, so the <code>ETag</code> and <code>Cache-Control</code> exchange above stops working and every repeat read reaches the origin. Debugging moves from <code>curl</code> and browser developer tools to <code>grpcurl</code>. The schema benefit is real and is usually better bought by generating the REST layer from the same source.</details>

<details><summary>2. The <code>Tail</code> handler above drops the <code>Done()</code> case and only sends. A client disconnects mid-stream. When does the handler return?</summary>Not when the client disconnects. It stays blocked on the channel receive, or blocked in <code>Send</code> once the flow-control window fills, holding its subscription and goroutine. It returns only when the transport closes the connection, which the section 5 keepalive settings put at <code>Time</code> plus <code>Timeout</code>, so 40 s with the values above. With many disconnecting clients the leak grows faster than it drains, which is why the context case is required rather than an improvement.</details>

## 9. Balancing and draining long-lived connections

Sections 6 and 8 together produced a connection that lasts: the order service holds one HTTP/2 connection to the catalog service and sends all 2,000 calls a second over it. That is efficient per call and it breaks two operational assumptions.

### Balancing per connection and per call

![One HTTP/2 connection through an L4 load balancer and through an L7 proxy](assets/connections-http-and-rpc/06-l4-vs-l7.svg)

An L4 load balancer picks a backend when the connection is established and then forwards bytes. With one long-lived connection per client, every call from that client reaches the one backend chosen at connection time. Autoscaling adds catalog instances and existing callers send them nothing, so load stays on the original instances while the new ones sit idle and the autoscaler sees high utilisation and adds more.

Three fixes, most common first:

1. An L7 proxy that understands HTTP/2 and balances per call, such as Envoy, a service mesh sidecar, or a gRPC-aware cloud load balancer. The call rate spreads evenly and the proxy becomes the thing to size and operate.
2. Client-side load balancing, where the caller resolves every backend address through DNS or xDS, opens a connection to each, and spreads calls with `round_robin` or a weighted policy. No extra hop, at the cost of the policy living in every client.
3. `MaxConnectionAge` on the server, from the section 8 configuration, so that connections are recycled with a `GOAWAY` and the L4 balancer gets to place them again. This bounds how long an imbalance lasts without preventing it.

### Draining before a deploy

The second assumption is that a process can exit when it is told to. Exiting on `SIGTERM` turns every in-flight call into a client error, and with long-lived connections it also drops the calls that were about to arrive on them.

![The order in which a server stops taking traffic, and the propagation gap that makes the wait necessary](assets/connections-http-and-rpc/07-drain.svg)

```text
1. Fail /readyz, so the load balancer and service discovery stop choosing this instance.
2. Wait for that removal to propagate. The process cannot observe this; it has to wait.
3. Tell clients already connected to leave after their current call:
     HTTP/1.1   Connection: close on the next response
     HTTP/2     GOAWAY naming the last stream ID this server will finish
4. Wait for in-flight calls to finish, bounded by a deadline.
5. Close what is left and exit.
```

```go
func main() {
	srv := &http.Server{Addr: ":8443", Handler: mux}
	go func() {
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatal(err)
		}
	}()

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGINT, syscall.SIGTERM)
	<-sig

	ready.Store(false)           // step 1
	time.Sleep(10 * time.Second) // step 2

	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	if err := srv.Shutdown(ctx); err != nil { // steps 3 to 5
		log.Printf("forced shutdown: %v", err)
	}
}
```

> [!IMPORTANT]
> The sleep in step 2 is required. Deleting a Kubernetes pod sends `SIGTERM` and removes the pod from its endpoints at the same moment, and kube-proxy, ingress controllers, and cloud load balancers all learn about that removal seconds later. A server that closes its listener immediately returns connection-refused to traffic that is still being routed to it. A `preStop` sleep hook does the same job without application code. The sleep plus the shutdown deadline has to fit inside `terminationGracePeriodSeconds`, 30 s by default, or the kubelet sends `SIGKILL` and undoes the drain.

`GOAWAY` is what makes step 3 lossless on a multiplexed connection. It names the highest stream ID the server will finish, so the client knows exactly which calls are safe and reissues anything later on a new connection to another instance. `http.Server.Shutdown` closes idle connections, sends `GOAWAY` on HTTP/2 connections, and waits for active requests. It does not wait for hijacked connections such as WebSockets, which need `srv.RegisterOnShutdown` to drain separately.

### Check yourself

<details><summary>1. A team adds <code>MaxConnectionAge: 30 * time.Second</code> to spread load faster across catalog instances. What does the order service pay?</summary>A reconnect on every connection every 30 s, so a TCP and TLS handshake and a new HTTP/2 connection preamble at that rate, plus the CPU for them on both sides from section 2. Calls in flight are safe because the server sends <code>GOAWAY</code> first. Short ages also synchronize: connections established together expire together, which produces reconnect spikes rather than a smooth spread, so values in minutes with jitter are the usual choice, and per-call balancing is the real fix.</details>

<details><summary>2. A service drains correctly but 5xx errors still spike on every deploy, and the errors are connection-refused rather than timeouts. What is wrong?</summary>Connection-refused means traffic arrived after the listener closed, which points at step 2 rather than step 4. Either the drain sleep is shorter than endpoint propagation, or the sleep plus the shutdown deadline exceeds <code>terminationGracePeriodSeconds</code> and <code>SIGKILL</code> closes the listener mid-drain. Compare the sleep against how long the load balancer takes to deregister, and check that the total fits the grace period.</details>

## 10. Incidents

### The first request after a quiet period fails, and the retry succeeds

Signal: `EOF` or `connection reset` on pooled connections, clustered after idle gaps, with a healthy backend.

<details><summary>Cause and fix</summary>The server or the load balancer closed the idle connection before the client stopped offering it, so the client wrote a request onto a socket that was already closing. Section 4 has the ordering: the client's idle timeout below the server's, and both below the load balancer's. Check the three values against each other before looking at the application.</details>

### Every request pays a TLS handshake

Signal: new connections per second tracks requests per second; TLS handshakes per second is high and the resumed-handshake share is low.

<details><summary>Cause and fix</summary>The pool is not being reused. The usual causes are a new <code>http.Client</code> or <code>Transport</code> per request, a response body that is not read to the end, or <code>MaxIdleConnsPerHost</code> below the concurrency the caller actually runs. All three are in section 3, along with the 50-connection sizing that <code>MaxIdleConnsPerHost</code> has to cover.</details>

### Outbound connections fail with EADDRNOTAVAIL

Signal: sockets in `TIME_WAIT` in the tens of thousands toward one destination, and `connect()` failures while the destination is healthy.

<details><summary>Cause and fix</summary>Ephemeral ports to one (destination IP, destination port) pair are exhausted, which section 2 puts at about 470 new connections a second per destination. Connection reuse is the fix; <code>tcp_tw_reuse</code>, a wider port range, and more destination addresses only raise the ceiling.</details>

### Sockets accumulate in CLOSE_WAIT

Signal: a rising `CLOSE_WAIT` count and a rising open file descriptor count, with no matching traffic.

<details><summary>Cause and fix</summary>The peer closed and the local application never called <code>close()</code>, which section 2 identifies as a file descriptor leak in application code rather than a network fault. Find the path that returns without closing a response body or a connection.</details>

### A long-lived connection stops delivering, with no error on either side

Signal: time since the last message on a connection grows past the heartbeat interval while the socket still reads as open.

<details><summary>Cause and fix</summary>The connection is half-open, usually because a NAT or load balancer dropped idle state. Section 5 covers detection: a heartbeat below the shortest idle timer on the path, with two or three missed replies treated as dead, on both ends.</details>

### gRPC connections are closed with too_many_pings

Signal: `GOAWAY` with `too_many_pings` in client logs, and reconnect rate rising after a client configuration change.

<details><summary>Cause and fix</summary>The client's keepalive interval is shorter than the server's enforcement minimum, which defaults to 5 minutes. Section 8 shows the two values that have to be set together, the client's <code>Time</code> and the server's <code>MinTime</code>.</details>

### One backend is saturated while newly scaled instances stay idle

Signal: requests per second skewed across backends, with connections per backend nearly equal and small.

<details><summary>Cause and fix</summary>Long-lived HTTP/2 or gRPC connections are being balanced per connection by an L4 load balancer. Section 9 has the three fixes, with per-call L7 balancing or client-side balancing as the real ones and <code>MaxConnectionAge</code> as the bound.</details>

### A stream stops making progress and nothing logs an error

Signal: time blocked in `Send` grows; stream duration grows; no errors and no timeouts.

<details><summary>Cause and fix</summary>The HTTP/2 flow-control window is full because the receiver is not reading, which section 6 describes as backpressure behaving correctly. Find the consumer that is parked, and on the server side check that the handler selects on the request context as section 8 shows.</details>

### Errors spike on every deploy

Signal: 5xx and connection-refused rates correlate with rollouts and end when the rollout ends.

<details><summary>Cause and fix</summary>The drain is missing or mis-ordered. Section 9 has the sequence, and the two usual faults are no wait for endpoint propagation and a grace period shorter than the drain.</details>

### TLS CPU spikes whenever clients reconnect together

Signal: handshakes per second spikes with a low resumed share, and CPU follows it.

<details><summary>Cause and fix</summary>Full handshakes are being paid instead of resumed ones, at the cost section 2 gives. Enable session resumption across the whole fleet, since tickets are useless if the next connection lands on an instance that cannot decrypt them, and prefer ECDSA over RSA-2048 certificates.</details>

## 11. What this does not solve

- A successful `write()` says the local kernel accepted the bytes. Only an application-level response says the peer received and processed them.
- TCP and TLS cannot detect a peer that is reachable but stuck. Only request deadlines and application heartbeats do, which is why section 5 keeps them separate.
- Connection reuse does not survive the client's IP changing on TCP. Only QUIC migration does, and only where routing follows the connection ID.
- HTTP/2 does not remove head-of-line blocking. It moves it from the HTTP layer to the transport, where one connection makes it affect every stream.
- A gRPC deadline bounds the caller's wait. It does not stop work already running on the server unless the handler checks its context.
- None of these layers gives exactly-once delivery. A retry after a timeout can run a request twice, which [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) handles.

| Situation | Choice |
|---|---|
| Certificate validation fails | Fail closed, and never disable verification to restore traffic |
| HTTP/3 or UDP 443 unavailable | Fail open to HTTP/2 over TCP |
| 0-RTT early data on a request that is not safe to repeat | Fail closed: reject the early data and complete the full handshake |
| The pool is at `MaxConnsPerHost` | Queue up to the request deadline, then fail fast so the caller can try elsewhere |
| The drain deadline expires with calls in flight | Close them; clients retry the safe ones on another instance |
| A heartbeat reply is missed two or three times | Treat the connection as dead and reconnect rather than writing into it |

> [!WARNING]
> Retrying on a fresh connection is safe only for a request that can run twice. Go's transport retries automatically only when it knows the request was never sent, or when the method is idempotent. A `POST` that failed after the bytes went out may already have run on the server.

## 12. Interview Use

Bring this material in when the design has mobile clients or a high RTT, when one service calls another at a high rate, when connections stay open, or when the discussion reaches deploys and zero-downtime releases.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What does an HTTPS request cost before the response? | 3 RTT with TLS 1.3, so 600 ms at 200 ms RTT, which is why clients reuse connections | The server-side CPU of the handshake, and that resumption and ECDSA over RSA are what make a reconnect storm survivable |
| REST or gRPC? | REST for the public API, gRPC between services | Names what gRPC costs, the proxy a browser needs and the loss of HTTP caching, and keeps the public contract generated from the same schema |
| Which keepalive do you mean? | Distinguishes the kernel's dead-peer probe from HTTP connection reuse | Adds the third mechanism, the application heartbeat, and says which hop needs which |
| How do you set idle timeouts? | Client below server below load balancer | Explains that the client is the only side that knows when it will send next, and that the binding timer is often an invisible carrier NAT |
| Does HTTP/2 fix head-of-line blocking? | It multiplexes streams on one connection | Says it moved the blocking to TCP, and that on a lossy mobile path HTTP/2 on one connection can lose to HTTP/1.1 on six |
| Why is one backend hot after autoscaling? | L4 balancing of long-lived connections | Gives per-call L7 or client-side balancing as the fix and `MaxConnectionAge` as a bound, not a fix |
| How do you deploy without failing requests? | Fail readiness, drain, then exit | Includes the endpoint propagation wait, `GOAWAY` with its last stream ID, and fitting the total inside the grace period |

Design prompts that use this note:

| Prompt | What this note supplies |
|---|---|
| API gateway or load balancer | Per-call versus per-connection balancing, timer ordering, draining |
| Mobile app backend | Handshake round-trip math, HTTP/3, connection migration |
| Microservice platform | gRPC, deadlines, client-side balancing, keepalive settings |
| Realtime messaging | Heartbeats and half-open detection under the WebSocket layer |
| File or video upload | HTTP/2 flow control, client streaming, request timeouts for large bodies |

Mistakes that cost points: saying "keepalive" without saying which one; choosing gRPC for a public browser API without naming the proxy it needs; putting gRPC behind an L4 load balancer and assuming calls spread; describing a deploy as restarting the pods with no drain; claiming HTTP/3 is faster everywhere when the internal hop has no loss to recover from.

## 13. Quick Reference

```text
2  fresh setup     TCP 1 RTT + TLS 1.3 1 RTT + call 1 RTT = 600 ms at 200 ms RTT
                   closer holds TIME_WAIT 60 s; ~470 new conns/s per destination
3  reuse           one Transport per process; drain the body; size by rate × latency
4  timer order     client idle < server idle < LB idle; heartbeat < min(NAT, LB)
5  liveness        TCP keepalive = dead peer · HTTP keepalive = socket reuse · app = heartbeat
6  HTTP/2          streams on one connection; HOL blocking moves to TCP
7  HTTP/3          per-stream loss recovery; migration needs connection-ID routing
8  RPC style       REST public and cacheable · gRPC internal · streaming when data arrives over time
9  operations      L4 balances connections, L7 balances calls; drain = readiness, wait, GOAWAY, finish
```

| Constant | Value |
|---|---|
| Linux TCP keepalive defaults | 7200 s idle, 75 s interval, 9 probes |
| Linux `TIME_WAIT` | 60 s, not tunable |
| Linux ephemeral port range | 32768–60999, so 28,232 ports |
| Linux give-up on unacknowledged data | about 15 min (`tcp_retries2 = 15`) |
| Browser HTTP/1.1 connections per origin | 6 |
| HTTP/2 max concurrent streams | 100 to 128 typical; Go's server 250 |
| Go `DefaultTransport` | 2 idle connections per host, 90 s idle timeout, no client timeout |
| AWS ALB idle timeout | 60 s default, range 1 to 4000 s |
| AWS NLB TCP idle timeout | 350 s, fixed |
| gRPC server keepalive `MinTime` default | 5 min |
| Kubernetes `terminationGracePeriodSeconds` | 30 s |

Terms used above: the 4-tuple is the source IP, source port, destination IP, and destination port that identify a TCP connection. ALPN is the TLS extension that selects the HTTP version. A half-open connection is one that one side, or a middlebox, has dropped without the other side learning of it. `GOAWAY` is the HTTP/2 frame that stops new streams and names the last one the server will finish. Head-of-line blocking is an item waiting behind a slow or lost one. Connection migration is a QUIC connection continuing after the client's address changes.

## 14. Related Notes

- [Single-Threaded Servers](02-single-threaded-servers.md): how one process holds many of these connections on an event loop.
- [WebSockets and SSE](03-websockets-and-sse.md): long-lived browser connections, their memory cost, and realtime delivery on top of them.
- [Public-Key Cryptography](../02-identity-and-access/01-public-key-cryptography.md): certificates and the TLS trust model behind section 2.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): making the retries this note recommends safe.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the HTTP caching and CDN layer in front of REST.
