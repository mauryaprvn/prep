# Connections, HTTP, and RPC

## 1. The prompt

> "A phone in Bangalore opens the order screen of your app. The screen needs ten API calls from your edge in Virginia, 200 ms away, and the order service behind that edge calls the catalog service 2,000 times a second. Which protocol carries each hop, how many connections are open, and what keeps them working across an idle period and a deploy?"

![The four hops, their round-trip times, and the two calls this note follows](assets/connections-http-and-rpc/01-request-path.svg)

The two hops need different answers, because their round-trip time, loss rate and call rate are nothing alike.

| | phone → edge | order → catalog |
|---|---|---|
| Round trip | 200 ms | 1 ms |
| Loss | 1–2% | rare |
| Volume | 10 calls per screen | 2,000 calls/s |
| The call | `GET /v1/orders/4217` | `GetItem(sku-91)`, 25 ms |

Each layer below solves the limit that the layer above it hits.

| Layer | What it adds | Limit that forces the next layer |
|---|---|---|
| TCP handshake | agreed sequence numbers | 1 RTT per connection, no identity |
| TLS | server identity, encryption, ALPN | 1 to 2 more RTT, and CPU per connection |
| Reuse and pools | handshakes paid once | idle connections go stale |
| Ordered timers | the connection survives an idle gap | a middlebox can drop state silently |
| Heartbeats | half-open connections become visible | HTTP/1.1 still sends one request at a time |
| HTTP/2 streams | many calls on one connection | one lost segment stalls every stream |
| HTTP/3 over QUIC | per-stream recovery, migration | user-space CPU, UDP sometimes blocked |
| RPC style | message shape and schema | each style gives something up |

## 2. A new connection for every request

HTTP/1.0 opened a connection, sent one request, read the response and closed it. Nothing survives between requests, so nothing goes stale.

The phone pays three round trips before the answer starts.

![Round trips before the response arrives, for TLS 1.2, TLS 1.3, QUIC, and a connection already open](assets/connections-http-and-rpc/03-setup-cost.svg)

```text
TCP         1 RTT  ┐
TLS 1.3     1 RTT  ┘ setup
the call    1 RTT
            ──────
            3 RTT = 600 ms
```

Setup takes two thirds of that. Ten calls in sequence cost 6 s. Ten parallel connections cost 600 ms, but the phone pays ten handshakes. Section 6 explains why browsers stop at six.

### The handshakes, message by message

![A fresh HTTPS request at 200 ms RTT: the TCP handshake, the TLS 1.3 handshake, then the call](assets/connections-http-and-rpc/02-handshakes.svg)

TCP needs three packets. TLS 1.3 needs three more. The request leaves with the client's `Finished` message.

Both sides must agree on start sequence numbers first. Without them, the receiver cannot tell a lost segment from a reordered one. TCP randomizes the number, so an attacker who cannot see the traffic cannot guess it and inject bytes.

> [!IMPORTANT]
> A connection exists only as state in two kernels: sequence numbers, windows and timers. No router between them holds it. The handshake proves that both kernels agreed once. It says nothing about five seconds later.

TCP Fast Open lets a client that returns skip this round trip. Middleboxes strip the option often enough that it rarely works end to end. Section 7 removes the same round trip in a way they cannot touch.

### What TLS adds

| Question | Answered by |
|---|---|
| Right server? | certificate chain, hostname match |
| Holds the private key? | signature over the transcript |
| Shared secret, never sent? | ECDHE or X25519, with forward secrecy |
| Bytes protected? | AES-GCM or ChaCha20-Poly1305 |
| Handshake untampered? | transcript hash, checked by `Finished` |

| | fresh | resumed |
|---|---|---|
| TLS 1.2 | 2 RTT | 1 RTT |
| TLS 1.3 | 1 RTT | 1 RTT, or 0 with early data |

Two `ClientHello` extensions decide things at the system level.

ALPN carries the client's protocol list, such as `h2` and `http/1.1`. The server picks one. One listener on port 443 therefore serves several HTTP versions.

SNI carries the hostname the client wants, so one IP address serves many certificates. SNI travels in clear text, which is why firewalls filter on it. Encrypted Client Hello hides it, and the server publishes its key in a DNS HTTPS record.

> [!WARNING]
> An attacker can capture TLS 1.3 early data and replay it, which runs the request twice. Allow early data only for requests that are safe to repeat.

### What the handshakes cost the server

```text
TLS 1.3, X25519 + ECDSA     ≈ 0.5 ms of CPU
× 5,000 fresh handshakes/s  = 2.5 cores, before any application code
```

An RSA-2048 signature costs several times an ECDSA one. A resumed handshake skips almost all of this work. Both facts show up in CPU graphs when many clients reconnect at once.

### Closing, and the port ceiling

![The four-way close, which side holds TIME_WAIT, and the port ceiling that follows](assets/connections-http-and-rpc/04-close-and-timewait.svg)

Each direction closes on its own, so a half-closed connection is legal.

- Sockets stuck in `CLOSE_WAIT` mean the local application never called `close()`. This is a file descriptor leak in the application, not a network fault.
- The side that sends the first FIN holds the 4-tuple in `TIME_WAIT`. Linux fixes this at 60 s and exposes no tunable. It stops a late duplicate from the old connection when a new one reuses the same four numbers.

Only the side that opens connections runs out of ports, because only that side picks a fresh source port each time. Every connection a server accepts shares its one listening port.

```text
28,232 ephemeral ports ÷ 60 s  ≈  470 new connections/s to one destination
the order service needs            2,000/s
```

Four times over, so `connect()` fails with `EADDRNOTAVAIL`. `tcp_tw_reuse`, a wider port range and more destination addresses all raise the ceiling. None of them removes it.

### What else could serve each hop

| Approach | Why it falls short |
|---|---|
| A new connection per request | 2 to 3 RTT and a handshake every time |
| Persistent connections (section 3) | one request at a time per connection |
| Domain sharding (`cdn1.`, `cdn2.`) | more DNS lookups and handshakes, split congestion control |
| HTTP/1.1 pipelining | responses must return in order, and proxies broke it |
| A long connection with no heartbeat | dies in silence when a middlebox drops state |
| One protocol everywhere | loses caching and tooling, or adds a connection fleet to run |

Both hops now fail, for unrelated reasons:

```text
phone           600 ms on every call
order service   out of source ports
```

Both failures have one cause. The design throws the connection away after a single request. Both go away when it keeps the connection.

### Check yourself

<details><summary>1. The edge terminates TLS 1.2 instead of 1.3. What do the phone's ten sequential calls cost?</summary>Each call costs 4 RTT, so 800 ms, and ten calls cost 8 s. Setup is 3 of those 4 round trips, so 6 s of the 8 s is handshake. TLS 1.3 saves one round trip per call, which is 2 s.</details>

<details><summary>2. The catalog service closes each connection instead of the order service. Does the port ceiling go away?</summary>No. The order service still spends a fresh source port on every connection it opens. Only the <code>TIME_WAIT</code> records move to the catalog service, which then pays the memory. The port churn does not change, so the answer is still reuse.</details>

## 3. Reusing one connection: keepalive and the pool

A connection that stays open after the response pays its handshakes once, not once per call.

HTTP calls this keepalive. HTTP/1.1 enables it by default, and `Connection: close` turns it off.

```text
ten calls, a fresh connection each   10 × 600 ms         = 6.0 s
ten calls, one reused connection     600 + 9 × 200 ms    = 2.4 s
```

The order service gains something different. A connection it keeps is one it never has to open. It spends no ephemeral port and creates no `TIME_WAIT` record, so the section 2 ceiling no longer applies.

### The pool

![The pool keyed by scheme, host and port, the three operations on it, and the habit that empties it](assets/connections-http-and-rpc/05-pool.svg)

The pool keys connections by where they lead. The socket is cheap. The finished handshake is what the pool protects.

Concurrency is rate × latency, so the order service needs about 50 connections:

```text
2,000 calls/s × 25 ms = 50 calls in flight  →  ~50 connections
```

Go's `http.DefaultClient` gets three things wrong for a service like this.

| Default | Why it hurts |
|---|---|
| `DefaultMaxIdleConnsPerHost` = 2 | the caller needs 50, so most calls re-dial and re-handshake |
| `MaxConnsPerHost` = 0, unlimited | a burst opens one socket per call |
| no `Client.Timeout` | a server that never answers holds the goroutine |

```go
var catalogTransport = &http.Transport{
	Proxy: http.ProxyFromEnvironment,
	DialContext: (&net.Dialer{
		Timeout:   5 * time.Second,
		KeepAlive: 30 * time.Second,
	}).DialContext,

	MaxIdleConns:        200,
	MaxIdleConnsPerHost: 50,  // the 50 above, kept idle between bursts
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

Each setting stops one failure.

| Setting | Stops |
|---|---|
| `Dialer.Timeout` | a SYN that nothing answers holds the caller |
| `Dialer.KeepAlive` | dead peers on idle connections stay unnoticed |
| `TLSHandshakeTimeout` | a stuck TLS terminator stalls the caller |
| `ResponseHeaderTimeout` | a server accepts the request and never replies |
| `IdleConnTimeout` | the pool hands out connections the server already closed |
| `MaxIdleConnsPerHost` | the pool drops connections it could have kept |
| `MaxConnsPerHost` | a burst opens unbounded sockets |
| `Client.Timeout` | no overall deadline, body included |

None of those settings take effect unless every caller shares the `Transport`. Keep one per process and hand it to each caller. A new client per request throws the pool away, so every call pays a handshake.

> [!IMPORTANT]
> Read the response body to the end, then close it. Until the body is complete, the client does not know where the next response starts, so it discards the connection instead of pooling it. A handler that reads two fields and returns empties the pool under load.

```go
defer func() {
	io.Copy(io.Discard, resp.Body) // finish it, so the connection returns to the pool
	resp.Body.Close()
}()
```

### Check yourself

<details><summary>1. Catalog latency goes from 25 ms to 100 ms at the same 2,000 calls/s. What does a <code>MaxConnsPerHost: 100</code> pool do?</summary>Calls in flight become 2,000 × 0.1 s = 200, which is over the cap. The pool hands out 100 connections, and the rest queue inside the client. Caller latency therefore exceeds the 100 ms the catalog service added. The cap does its job, and pool wait time is the metric to watch.</details>

<details><summary>2. A team sets <code>MaxIdleConnsPerHost: 50</code> but builds the <code>http.Client</code> inside the request handler. What does "TLS handshakes per second" show?</summary>It tracks the request rate, near 2,000/s. Each handler builds a fresh <code>Transport</code> with an empty pool, dials, handshakes, and then becomes garbage. The setting never reaches a second request.</details>

## 4. Ordering the idle timers

A pooled connection is idle most of its life, and every hop it crosses times that idle period. The first timer to fire closes the connection.

![Idle timers on the client, server, load balancer, and NAT along one pooled connection](assets/connections-http-and-rpc/06-idle-timers.svg)

The figure uses one concrete set of values: client 60 s, order service 120 s, load balancer 350 s, carrier NAT 45 s. A team controls only the first three.

```text
client pool idle     60–90 s      (Go DefaultTransport: 90 s)
server idle          60–120 s
load balancer idle   60 s (ALB default) … 350 s (NLB, fixed)
NAT idle             30–300 s on carriers, invisible to both ends
```

Those timers need two orderings.

```text
client idle  <  server idle  <  load balancer idle
heartbeat    <  min(NAT idle, load balancer idle)
```

The client must be shortest, because only the client knows when it will send next. Suppose the server's timer fires first. Its FIN can still be in flight when the client takes that connection from the pool and writes `GET /v1/orders/4217` onto it. The write succeeds locally. The read then returns `EOF`. The first call after a quiet period fails, and the retry succeeds.

Your timers must also beat the ones you cannot see. A middlebox that drops its state sends no FIN to anybody. Section 5 covers what that leaves behind.

> [!NOTE]
> Behind a load balancer, the load balancer is the client of the backend, so the rule applies again one hop in. Backend idle must exceed the load balancer's backend idle. Reversed, the load balancer reuses connections the backend already closed and returns 502s.

### The server's four clocks

The idle timeout is one of four clocks a server runs on a connection. The other three bound a request that is already in progress.

```go
srv := &http.Server{
	ReadHeaderTimeout: 5 * time.Second,   // headers must arrive promptly
	ReadTimeout:       15 * time.Second,  // whole request, body included
	WriteTimeout:      30 * time.Second,  // whole response; 0 for a stream
	IdleTimeout:       120 * time.Second, // above the client's 60 s
}
```

Set `ReadHeaderTimeout` first on anything public. Without it, a client sends its headers one byte per minute and holds a connection and its goroutine for as long as it likes. A few thousand such clients exhaust the server on almost no bandwidth.

### Check yourself

<details><summary>1. The edge pool keeps Go's 90 s default, and the order service sets <code>IdleTimeout: 60s</code>. What does the error rate look like?</summary>The ordering is inverted, so the server closes 30 s before the client stops to offer the connection. Calls that land in that window hit a closed socket and fail with <code>EOF</code> or a reset. A small steady share of calls fails and then succeeds on retry, clustered after quiet periods. Raise the server to 120 s, or drop the pool to 45 s.</details>

<details><summary>2. With the figure's values, which timer must a heartbeat beat?</summary>The 45 s carrier NAT, not the 350 s load balancer. The rule takes the minimum over the whole path, and the timer that binds is usually the one no console shows. This is where heartbeats of 15 to 30 s come from.</details>

## 5. Detecting a connection that is already gone

A connection is half-open when one end still believes it is open and the other end, or a middlebox, has dropped it. Nobody sent a FIN, so nothing announced the change.

![A half-open connection: the client's write succeeds into a path with no state for it](assets/connections-http-and-rpc/07-half-open.svg)

```text
read()   blocks, possibly for hours
write()  succeeds, because the kernel accepted the bytes
```

A successful `write()` means the kernel accepted the bytes into its send buffer, and nothing more than that.

Four situations produce it:

- the peer process died, or its host lost power, before a FIN went out
- a NAT or load balancer dropped idle state, which is what section 4 leaves open
- the phone moved from Wi-Fi to LTE, so its IP changed and the old 4-tuple no longer reaches it
- a partition healed onto different routes

Linux retransmits unacknowledged data for about 15 minutes (`tcp_retries2 = 15`) before it gives up. `TCP_USER_TIMEOUT` shortens that. A connection idle in both directions has nothing unacknowledged, so even that backstop never starts.

### Two things called keepalive

| | TCP keepalive | HTTP keepalive |
|---|---|---|
| Asks | is the peer reachable? | may I reuse this socket? |
| Layer | kernel | HTTP client and server |
| Sends when idle | probe segments | nothing |
| Gives you | dead-peer detection, NAT refresh | no handshake after the first call |

HTTP keepalive sends nothing, so it detects nothing. TCP keepalive does probe, but its defaults are far too slow.

```text
                         Linux default    tuned for ~60 s
tcp_keepalive_time           7200 s            30 s
tcp_keepalive_intvl            75 s            10 s
tcp_keepalive_probes              9               3
```

With the defaults, a dead peer takes 7200 + 9 × 75 s to detect, which is over two hours. Go sets 15 s on sockets it dials and accepts when nothing else is configured, and `http.DefaultTransport` asks for 30 s.

### Which detector each hop needs

| Layer | Mechanism | Detects in |
|---|---|---|
| kernel | TCP keepalive | 2 h by default, about 60 s tuned |
| HTTP/2 | `PING`, echoed at once (section 6) | seconds to tens of seconds |
| application | WebSocket ping, gRPC keepalive (section 8) | 10 to 30 s |

Request and response traffic usually needs none of them. The next call either works or fails inside its own deadline, and a retry on a fresh connection covers it. The order service runs 2,000 calls a second, so its connections are never idle long enough to be dropped.

A connection that waits for the server to speak first does need a detector, because no next request will reveal the problem. Ping more often than the shortest idle timer on the path. Treat two or three missed replies as a dead connection, and do not wait for certainty.

### Check yourself

<details><summary>1. A 30 s heartbeat beats the figure's 45 s NAT, and traffic flows normally. Why does the connection still die when the phone enters a lift?</summary>Loss of coverage stops the heartbeats from arriving at all. The server misses two and closes its side, which is correct behaviour. The phone meanwhile holds writes that nothing acknowledges, and learns nothing until its own missed-reply count trips. Both ends need the rule.</details>

<details><summary>2. Why is a 60 s TCP keepalive not a substitute for an application heartbeat?</summary>It proves that the peer's kernel answers, not that the peer's application reads. A process in deadlock, in a long garbage-collection pause, or stuck on a lock still acknowledges probes. TCP keepalive also sits below any proxy, so it tests the nearest hop's socket rather than the path to the peer.</details>

## 6. Many requests on one connection: HTTP/2 streams

Reuse and liveness are settled. One limit is left: HTTP/1.1 carries one request at a time per connection. The phone's ten calls still take 2.4 s, and the order service still needs 50 connections for 50 calls.

Head-of-line blocking is one slow or lost item that delays unrelated items behind it. In HTTP/1.1 it sits at the HTTP layer, because call two cannot start until response one is complete. Section 2 lists the two escapes that failed, pipelining and domain sharding. Browsers instead open six connections per origin and pay the handshakes.

![Six connections that each carry one request, against one connection whose frames interleave three streams](assets/connections-http-and-rpc/08-http2-streams.svg)

HTTP/2 puts many requests on one connection. Every frame names its stream, so frames interleave on the wire and the far end sorts them out.

| Term | Means |
|---|---|
| Frame | a 9-byte header and a payload |
| Stream | one request and response exchange; client IDs are odd |
| HPACK | header compression against a shared table |
| Flow control | per-stream and per-connection windows |
| `SETTINGS_MAX_CONCURRENT_STREAMS` | cap on open streams per connection |
| `PING` | liveness check, echoed at once (section 5) |
| `GOAWAY` | no new streams after ID N (section 9) |
| `RST_STREAM` | cancel one stream, keep the connection |

The phone's ten calls now leave together. They cost one handshake, then roughly one round trip.

Browsers speak HTTP/2 only over TLS, and ALPN negotiates it. Plaintext `h2c` suits a service mesh, where a sidecar already handles TLS. Go reaches `h2c` through `golang.org/x/net/http2/h2c`, or from Go 1.24 through `http.Server.Protocols`. Chrome dropped server push, so do not design around it.

### What the pool looks like now

One connection to a host carries many streams, so a different limit binds.

```text
before   50 calls → 50 connections,  MaxConnsPerHost mattered
after    50 calls → 50 streams on 1, SETTINGS_MAX_CONCURRENT_STREAMS matters
         servers advertise 100–128 typically; Go's server 250
```

The section 3 transport will not reach HTTP/2 on its own. Go negotiates it automatically only on a transport it fully controls, and a custom `DialContext` turns that off. Add `ForceAttemptHTTP2: true`.

### Flow control and backpressure

Each stream has a window. A receiver that stops its reads lets the window reach zero, and then the sender's writes block. A consumer goroutine parked elsewhere therefore stalls its producer.

This is correct behaviour. It is also the most common reason a stream stops dead with no error anywhere.

### Head-of-line blocking at the transport

![One lost segment under HTTP/1.1 on six connections, HTTP/2 on one, and HTTP/3 on one](assets/connections-http-and-rpc/09-hol-blocking.svg)

TCP delivers bytes in order and cannot know they belong to independent streams. One lost segment makes the kernel hold every later byte until the retransmission lands. Every stream waits with it.

In the figure, the same loss stalls one connection of six under HTTP/1.1, and all six streams under HTTP/2. The blocking moved from the HTTP layer down to the transport, where one connection carries everything.

That trade suits the internal hop, where loss is rare. It suits the phone's hop badly. At 1 to 2% loss, HTTP/2 on one connection can finish behind HTTP/1.1 on six.

### Check yourself

<details><summary>1. Ten calls over HTTP/2 on a clean network. What does the phone pay, against 2.4 s in section 3?</summary>400 ms of handshake, which is TCP plus TLS 1.3 at 200 ms RTT, and then all ten calls in flight together. The total is about 600 ms. The saving comes from nine serialized round trips removed, not from a cheaper handshake.</details>

<details><summary>2. Catalog responses are 2 MB each. Streams stall although the catalog service is fast. Where do you look?</summary>At flow control, and at whether the caller drains each body. Fifty concurrent 2 MB responses exhaust the per-connection window long before the per-stream windows. Every stream then waits on a receiver that does not read. Fix the body handling from section 3, then raise the connection and stream windows.</details>

## 7. HTTP/3 over QUIC

Section 6 left two problems on the phone's hop, and both have the same root. Streams are an HTTP-layer idea on top of a transport that knows one ordered byte stream, identified by its 4-tuple.

```text
one lost segment   stalls every stream
the IP changes     ends the connection
```

QUIC moves streams into the transport and runs in user space over UDP. That is how a new transport ships at all, because middleboxes mangle changes to TCP.

| Property | QUIC |
|---|---|
| Streams | ordered on their own, so a loss on 3 misses 5 |
| Encryption | TLS 1.3 is part of it; plaintext QUIC does not exist |
| Handshake | 1 RTT for transport and TLS together, 0 on resumption |
| Identity | a connection ID in every packet, not the 4-tuple |
| Loss recovery | packet numbers never repeat, so ACKs are unambiguous |

QUIC folds the two handshakes together and takes the phone from 3 RTT to 2. That is the QUIC bar in the first figure of section 2.

### Connection migration

![A phone that changes network under TCP, where the connection ends, and under QUIC, where the connection ID carries it over](assets/connections-http-and-rpc/10-quic-migration.svg)

The phone moves to LTE and its IP changes. Its next packet carries the same connection ID from the new address. The server revalidates the path, and the streams continue. A TCP connection instead dies, and the client rebuilds it and retries the request.

> [!IMPORTANT]
> Migration works only when the server side routes by connection ID. An L4 load balancer that hashes the 4-tuple sends the migrated packets to a server that holds no state for them. QUIC-aware load balancers encode the server's identity inside the connection ID.

### What it costs

A browser learns that a site speaks HTTP/3 from an `Alt-Svc` header or a DNS HTTPS record, so the first visit usually runs HTTP/2. A network that blocks UDP 443 forces a fallback to TCP.

- CPU. QUIC encrypts each packet in user space, against decades of kernel TCP offloads. UDP GSO and GRO narrow the gap but do not close it, so inside a datacenter HTTP/2 is usually cheaper.
- Visibility. Middleboxes cannot inspect QUIC, and a capture shows encrypted payloads unless the endpoint exports keys through `SSLKEYLOGFILE`.

This produces the usual shape, and the answer for the first hop. Terminate HTTP/3 at the CDN or edge, and speak HTTP/2 or HTTP/1.1 to the origin. Go's standard library has no HTTP/3, so an origin that must speak it uses `github.com/quic-go/quic-go/http3`.

```text
HTTP/1.1, 6 conns   loss stalls 1 call        6 handshakes
HTTP/2,   1 conn    loss stalls every stream  1 handshake
HTTP/3,   1 conn    loss stalls 1 stream      1 handshake, survives an IP change
```

ALPN settles the version per connection. The edge can therefore serve HTTP/3 with an HTTP/2 fallback while the inside runs HTTP/1.1. Handlers do not change.

### Check yourself

<details><summary>1. The internal hop moves to HTTP/3. CPU rises on both sides and latency does not improve. Why?</summary>The datacenter hop has almost no loss, so per-stream recovery has nothing to fix. At 1 ms RTT the saved handshake round trip is worth 1 ms. What remains is user-space work on every packet without the kernel offloads. HTTP/3 pays off where loss and round-trip time are high.</details>

<details><summary>2. After the edge enables HTTP/3, users on one corporate network report that the site got slower. What is the likely cause?</summary>That network blocks or throttles UDP 443. The client tries QUIC, waits for it to fail, and then falls back to TCP. Those users pay a delay before their first useful handshake. Watch the HTTP/3 and HTTP/2 share by network alongside setup time, and fix the fallback timer.</details>

## 8. Choosing an RPC style

The connection, the version and the timers underneath stay the same. An RPC style sets the shape of the conversation, the encoding, and who may speak when.

![Four conversation shapes: one request and one response, one request and many responses, many requests and one response, and both directions at once](assets/connections-http-and-rpc/11-rpc-shapes.svg)

The prompt holds two calls with different shapes, so they get different answers.

### REST

Resources get URLs, methods are HTTP verbs, and bodies are usually JSON. Every CDN, proxy, WAF, gateway and browser tool already understands that. HTTP caching works all the way out to the edge.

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
		w.WriteHeader(http.StatusNotModified) // phone keeps its copy, no body sent
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("ETag", etag)
	w.Header().Set("Cache-Control", "private, max-age=10")
	_ = json.NewEncoder(w).Encode(order)
})
```

The two `ETag` lines pay for themselves on a 200 ms hop. A 304 carries no body, so a repeat read costs one small round trip. That settles the first hop: REST over HTTP/3 or HTTP/2 to the edge.

REST suits public APIs, CRUD domains and cacheable reads. It suits high call rates poorly, because JSON size and parse cost start to show. It also has no answer for data that arrives over time, or for a contract that must hold across languages.

### gRPC unary

gRPC runs over HTTP/2 and uses Protocol Buffers for the schema and the encoding. One call is one stream, so everything in section 6 applies directly.

| Property | Effect |
|---|---|
| Schema first | a `.proto` file generates both sides, and a break fails the build |
| Binary | a third to a half of JSON size, and several times faster to parse |
| HTTP/2 | calls share one connection, and deadlines ride in `grpc-timeout` |
| Status | `grpc-status` in trailers, such as `NOT_FOUND` and `UNAVAILABLE` |

```proto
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

gRPC gives up inspectability, HTTP caching and direct use from a browser. `curl` cannot call it, so you reach for `grpcurl` instead. Browsers reach gRPC through gRPC-Web or Connect behind a proxy, and those carry unary and server-stream calls only.

The 2,000 `GetItem` calls are exactly its case: a fixed internal contract, a high rate, small messages, and no browser or CDN in the path.

Its keepalive settings are the section 5 detector in gRPC's own words.

```go
s := grpc.NewServer(
	grpc.KeepaliveParams(keepalive.ServerParameters{
		Time:             30 * time.Second, // PING after 30 s idle
		Timeout:          10 * time.Second, // close if no ack
		MaxConnectionAge: 5 * time.Minute,  // GOAWAY, so clients rebalance (section 9)
	}),
	grpc.KeepaliveEnforcementPolicy(keepalive.EnforcementPolicy{
		MinTime:             20 * time.Second, // accept pings no more often
		PermitWithoutStream: true,
	}),
)
```

> [!WARNING]
> The server's `MinTime` defaults to 5 minutes. A client that pings faster receives `GOAWAY` with `too_many_pings` and loses its connection. Client keepalive is off by default, so this appears only after someone enables it. Set the client's `Time` and the server's `MinTime` together.

### gRPC streaming

| Shape | For |
|---|---|
| Server stream | tail a log, follow job progress |
| Client stream | upload chunks, batch writes |
| Bidirectional | control planes, service-to-service chat |

```proto
service Telemetry {
  rpc Tail(TailRequest) returns (stream Event);       // server
  rpc Upload(stream Chunk) returns (UploadAck);       // client
  rpc Chat(stream Message) returns (stream Message);  // both
}
```

```go
func (s *telemetry) Tail(req *pb.TailRequest, srv pb.Telemetry_TailServer) error {
	ch, cancel := bus.Subscribe(req.Topic)
	defer cancel()
	for {
		select {
		case <-srv.Context().Done(): // client gone, or deadline passed
			return srv.Context().Err()
		case ev := <-ch:
			if err := srv.Send(&pb.Event{Body: ev}); err != nil {
				return err
			}
		}
	}
}
```

`Send` blocks when the window is full. This is the section 6 backpressure, now visible in application code. The `Done()` case releases the handler when the client disappears. Without it the handler stays parked and holds its subscription and goroutine, until keepalive closes the connection.

For a bidirectional stream, run `Recv` and `Send` in separate goroutines. Call `CloseSend` when the client finishes, then wait for `Recv` to return `io.EOF`.

### Streaming to a browser

A browser cannot open a gRPC bidirectional stream. Its options are SSE, WebSocket, long polling and WebTransport over HTTP/3. [WebSockets and SSE](03-websockets-and-sse.md) covers their internals.

### Pick by shape

| Conversation | Style |
|---|---|
| Public, cacheable read | REST |
| Internal, high rate, fixed schema | gRPC unary |
| One request, many responses, service | gRPC server stream |
| One request, many responses, browser | SSE |
| Many requests, one response | gRPC client stream, or a chunked POST |
| Both directions, services | gRPC bidirectional |
| Both directions, browser | WebSocket, or WebTransport where available |
| Proxies that break streams | long polling |

Use REST until something specific calls for more. Use gRPC internally where the schema and the smaller messages repay the tooling you lose. Use a stream only when the data truly arrives over time.

### Check yourself

<details><summary>1. A team wants gRPC for the phone-facing API too, for one schema everywhere. What does that cost?</summary>A proxy that translates gRPC-Web or Connect, and no bidirectional stream from the browser. HTTP caching also goes, so the <code>ETag</code> exchange stops working and every repeat read reaches the origin. Debugging moves from <code>curl</code> and browser tools to <code>grpcurl</code>. Generate the REST layer from the same schema instead.</details>

<details><summary>2. <code>Tail</code> drops the <code>Done()</code> case and only sends. A client disconnects mid-stream. When does the handler return?</summary>Not on disconnect. It stays blocked on the channel, or inside <code>Send</code> once the window fills, and holds its subscription and goroutine. It returns when the transport closes, which the keepalive settings put at <code>Time + Timeout</code>, so 40 s. With many disconnects the leak grows faster than it drains.</details>

## 9. Balancing and draining long-lived connections

Sections 6 and 8 produced a connection that lasts. One HTTP/2 connection now carries all 2,000 calls a second. That is efficient per call, and it breaks two operational assumptions.

### Balancing per connection and per call

![One HTTP/2 connection through an L4 load balancer and through an L7 proxy](assets/connections-http-and-rpc/12-l4-vs-l7.svg)

An L4 load balancer picks a backend when the connection opens, then forwards bytes. One long-lived connection therefore sends every call to one backend. Autoscaling adds instances, existing callers send them nothing, and utilisation stays high, so the autoscaler adds more.

| Fix | Trade |
|---|---|
| L7 proxy that balances per call | even spread, and one more hop to run |
| Client-side balancing over DNS or xDS | no extra hop, and policy in every client |
| `MaxConnectionAge` with `GOAWAY` | bounds the imbalance, does not prevent it |

### Draining before a deploy

A process that exits on `SIGTERM` turns every in-flight call into a client error. With long-lived connections it also drops the calls about to arrive on them.

![The order in which a server stops new traffic, and the propagation gap that makes the wait necessary](assets/connections-http-and-rpc/13-drain.svg)

```text
1  fail /readyz                  stop being chosen
2  wait                          the removal must propagate
3  GOAWAY / Connection: close    tell connected clients to leave
4  finish in-flight              bounded by a deadline
5  close and exit
```

```go
ready.Store(false)           // step 1
time.Sleep(10 * time.Second) // step 2

ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
defer cancel()
if err := srv.Shutdown(ctx); err != nil { // steps 3 to 5
	log.Printf("forced shutdown: %v", err)
}
```

> [!IMPORTANT]
> Teams skip step 2. Kubernetes sends `SIGTERM` and removes the pod from endpoints at the same moment, and kube-proxy, ingress controllers and cloud load balancers learn seconds later. A listener that closes at once answers routed traffic with connection-refused. A `preStop` sleep does the same job without code. Sleep plus deadline must fit inside `terminationGracePeriodSeconds`, 30 s by default.

`GOAWAY` makes step 3 lossless. It names the highest stream ID the server will finish, so the client knows what is safe and reissues the rest elsewhere. `http.Server.Shutdown` closes idle connections, sends `GOAWAY`, and waits for active requests. It does not wait for hijacked connections such as WebSockets, which need `srv.RegisterOnShutdown`.

### Check yourself

<details><summary>1. Someone sets <code>MaxConnectionAge: 30s</code> to spread load faster. What does the order service pay?</summary>A TCP and TLS handshake and a new HTTP/2 preamble on every connection every 30 s, with the section 2 CPU on both sides. Calls in flight stay safe, because <code>GOAWAY</code> goes first. Short ages also synchronize, so connections made together expire together and produce reconnect spikes. Minutes with jitter is the usual choice.</details>

<details><summary>2. The drain looks right, but every deploy spikes 5xx, and the errors are connection-refused rather than timeouts.</summary>Connection-refused means traffic arrived after the listener closed, so the fault is in step 2, not step 4. Either the sleep is shorter than endpoint propagation, or sleep plus deadline exceeds the grace period and <code>SIGKILL</code> closes the listener mid-drain.</details>

## 10. Logical and physical

| Logical | Physical |
|---|---|
| TCP connection | a `struct sock` in each kernel, plus a file descriptor per process |
| NAT mapping | a row in a middlebox table, with an idle timer |
| QUIC connection | user-space state keyed by connection ID; the 4-tuple may change |
| TLS resumption | a ticket the client stores; the server keeps only the ticket key |
| HTTP/2 stream | a stream ID in frame headers on one TCP connection |
| gRPC call | one HTTP/2 stream, with a `grpc-status` trailer |
| Connection pool | a map from `(scheme, host, port)` to idle connections |
| TCP keepalive | a kernel timer on the socket |
| Graceful drain | a readiness flag, a `GOAWAY` frame, and a deadline |
| `TIME_WAIT` | a small kernel record that holds the 4-tuple for 60 s |

## 11. Incidents

### First call after a quiet period fails, retry succeeds

Signal: `EOF` or reset on pooled connections, clustered after idle gaps, with a healthy backend.

<details><summary>Cause and fix</summary>The server or load balancer closed the idle connection before the client stopped to offer it. Section 4 gives the ordering: client idle below server idle below load balancer idle. Check those three against each other before you look at the application.</details>

### Every call pays a TLS handshake

Signal: new connections per second tracks requests per second, and handshakes per second is high with a low resumed share.

<details><summary>Cause and fix</summary>The pool is not reused. The usual causes are a new client per request, a body that nobody reads to the end, or <code>MaxIdleConnsPerHost</code> below real concurrency. Section 3 covers all three, with the 50-connection sizing the setting must cover.</details>

### Outbound connections fail with EADDRNOTAVAIL

Signal: tens of thousands of sockets in `TIME_WAIT` toward one destination, while that destination is healthy.

<details><summary>Cause and fix</summary>Ephemeral ports to one destination are exhausted. Section 2 puts the ceiling at about 470 new connections a second. Connection reuse is the fix. A wider port range and more destination addresses only raise the ceiling.</details>

### Sockets pile up in CLOSE_WAIT

Signal: the `CLOSE_WAIT` count and open file descriptors both climb, and no traffic explains it.

<details><summary>Cause and fix</summary>The peer closed and the application never called <code>close()</code>. Section 2 names this a file descriptor leak in application code, not a network fault. Find the path that returns without closure of a response body or a connection.</details>

### A long-lived connection goes quiet with no error

Signal: time since the last message exceeds the heartbeat interval, while the socket still reads as open.

<details><summary>Cause and fix</summary>The connection is half-open, usually because a NAT or load balancer dropped idle state. Section 5 gives the rule: a heartbeat below the shortest idle timer on the path, and two or three missed replies treated as dead, on both ends.</details>

### gRPC connections closed with too_many_pings

Signal: `GOAWAY` with `too_many_pings` in client logs, and a reconnect rate that rose after a config change.

<details><summary>Cause and fix</summary>The client's keepalive interval sits below the server's enforcement minimum, which defaults to 5 minutes. Section 8 shows the two values that must be set together: the client's <code>Time</code> and the server's <code>MinTime</code>.</details>

### One backend saturated, new ones idle

Signal: requests per second skewed across backends, while connections per backend are equal and few.

<details><summary>Cause and fix</summary>An L4 load balancer balances long-lived HTTP/2 connections, so each client sticks to one backend. Section 9 gives the fixes: per-call L7 balancing or client-side balancing, with <code>MaxConnectionAge</code> as a bound.</details>

### A stream stops and nothing logs

Signal: time blocked in `Send` climbs, stream duration climbs, and nothing logs an error or a timeout.

<details><summary>Cause and fix</summary>The flow-control window is full because the receiver does not read. Section 6 calls this backpressure that works correctly. Find the parked consumer, and check that the handler selects on the request context as section 8 shows.</details>

### Errors spike on every deploy

Signal: 5xx and connection-refused rates correlate with rollouts and stop when they end.

<details><summary>Cause and fix</summary>The drain is missing or mis-ordered. Section 9 covers it. Two faults are usual: no wait for endpoint propagation, or a grace period shorter than the drain.</details>

### TLS CPU spikes whenever clients reconnect together

Signal: handshakes per second spikes with a low resumed share, and CPU follows it.

<details><summary>Cause and fix</summary>Clients pay full handshakes instead of resumed ones, at the section 2 cost. Enable session resumption across the whole fleet, because a ticket is useless if the next connection lands on an instance that cannot decrypt it. Prefer ECDSA over RSA-2048.</details>

## 12. What this does not solve

- A successful `write()` means the local kernel took the bytes. Only a response proves the peer received and processed them.
- TCP and TLS cannot detect a peer that is reachable but stuck. Only deadlines and application heartbeats do.
- Connection reuse does not survive an IP change on TCP. Only QUIC migration does, and only with connection-ID routing.
- HTTP/2 does not remove head-of-line blocking. It moves the blocking to the transport, where one connection makes it everyone's problem.
- A gRPC deadline bounds the caller's wait. It does not stop work already under way on the server, unless the handler checks its context.
- Nothing here gives exactly-once delivery. A retry after a timeout can run a request twice. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

| Situation | Choice |
|---|---|
| Certificate validation fails | closed; never disable verification |
| HTTP/3 or UDP 443 unavailable | open; fall back to HTTP/2 |
| 0-RTT on a request that cannot repeat | closed; complete the full handshake |
| Pool at `MaxConnsPerHost` | queue to the deadline, then fail fast |
| Drain deadline expires | close them; clients retry the safe ones |
| Heartbeat missed 2 to 3 times | treat as dead and reconnect |

> [!WARNING]
> A retry on a fresh connection is safe only for requests that can run twice. Go retries automatically only when it knows the request never left, or when the method is idempotent. A `POST` that failed after the bytes went out may already have run.

## 13. Interview Use

Bring this material into an answer when the design has mobile clients or a high round-trip time. It also applies when one service calls another at a high rate, when connections stay open, and when the talk turns to deploys.

| Question | Good answer | What staff adds |
|---|---|---|
| Cost of an HTTPS request? | 3 RTT with TLS 1.3, so 600 ms at 200 ms RTT | handshake CPU; resumption and ECDSA survive a reconnect storm |
| REST or gRPC? | REST public, gRPC internal | names the proxy a browser needs, and the lost HTTP caching |
| Which keepalive? | kernel probe against socket reuse | adds the application heartbeat, and which hop needs which |
| Idle timeouts? | `client < server < LB` | only the client knows when it sends next; the binding timer is often an invisible NAT |
| Does HTTP/2 fix HOL blocking? | it multiplexes on one connection | it moved the blocking to TCP; six connections can win on a lossy path |
| Why is one backend hot? | L4 balancing of long-lived connections | L7 or client-side as the fix, `MaxConnectionAge` as a bound |
| Deploy without failed requests? | fail readiness, drain, exit | the propagation wait, the last stream ID in `GOAWAY`, the grace period |

Mistakes that cost points:

- the word "keepalive" with no statement of which one
- gRPC for a public browser API with no mention of the proxy
- gRPC behind an L4 load balancer, on the assumption that calls spread
- "restart the pods" as a deploy story
- the claim that HTTP/3 is faster everywhere

## 14. Quick Reference

```text
§2  setup       TCP 1 + TLS 1.3 1 + call 1 = 600 ms @ 200 ms RTT
                closer holds TIME_WAIT 60 s → ~470 conns/s per destination
§3  reuse       one Transport per process · drain the body · size = rate × latency
§4  timers      client < server < LB ; heartbeat < min(NAT, LB)
§5  liveness    TCP keepalive = dead peer · HTTP keepalive = socket reuse · app = heartbeat
§6  HTTP/2      streams on one connection ; HOL blocking moves to TCP
§7  HTTP/3      per-stream recovery ; migration needs connection-ID routing
§8  style       REST public · gRPC internal · stream when data arrives over time
§9  ops         L4 balances connections, L7 balances calls
                drain = readiness → wait → GOAWAY → finish → exit
```

| Timeout | Where | Typical | Rule |
|---|---|---|---|
| Dial | client | 1–5 s | bound the SYN |
| TLS handshake | client | 5 s | bound the second handshake |
| Response header | client | per endpoint SLO | bound a server that never answers |
| Client idle | client pool | 60 s | below server idle |
| Server idle | server | 120 s | above client and load balancer idle |
| `ReadHeaderTimeout` | server | 5 s | always set it on a public server |
| `WriteTimeout` | server | 30 s, 0 for a stream | covers the whole response |
| TCP keepalive | both | 15–30 s idle | backstop for dead peers |
| gRPC keepalive `Time` | both | 30 s inside, 10–20 s across NATs | must match server `MinTime` |
| `MaxConnectionAge` | gRPC server | minutes | rebalances long-lived clients |
| Drain sleep | server | 5–15 s | above endpoint propagation |
| Shutdown deadline | server | 15–30 s | sleep plus deadline fits the grace period |

| Constant | Value |
|---|---|
| TCP keepalive defaults | 7200 s, 75 s, 9 probes |
| `TIME_WAIT` | 60 s, fixed |
| Ephemeral ports | 32768–60999, so 28,232 |
| Give-up on unacked data | about 15 min (`tcp_retries2 = 15`) |
| Browser connections per origin | 6 |
| Max concurrent streams | 100–128 typical, Go 250 |
| Go `DefaultTransport` | 2 idle per host, 90 s idle, no timeout |
| ALB and NLB idle | 60 s (1–4000), 350 s fixed |
| gRPC server `MinTime` | 5 min |
| Kubernetes grace period | 30 s |

| Term | Means |
|---|---|
| 4-tuple | source IP and port, destination IP and port |
| ALPN | the TLS extension that picks the HTTP version |
| Half-open | one side dropped it without a word to the other |
| `GOAWAY` | stops new streams, names the last one the server finishes |
| Head-of-line blocking | an item waits behind a slow one |
| Migration | a QUIC connection survives an address change |

## 15. Related Notes

- [Single-Threaded Servers](02-single-threaded-servers.md): how one process holds many of these connections.
- [WebSockets and SSE](03-websockets-and-sse.md): long-lived browser connections and realtime delivery.
- [Public-Key Cryptography](../02-identity-and-access/01-public-key-cryptography.md): certificates and the TLS trust model behind section 2.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): how to make these retries safe.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the HTTP caching layer in front of REST.
