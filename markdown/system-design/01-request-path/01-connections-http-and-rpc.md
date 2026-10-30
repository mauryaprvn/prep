# Connections, HTTP, and RPC

## 1. The prompt

> "A phone in Bangalore opens the order screen of your app. The screen needs ten API calls from your edge in Virginia, 200 ms away, and the order service behind that edge calls the catalog service 2,000 times a second. Which protocol carries each hop, how many connections are open, and what keeps them working across an idle period and a deploy?"

![The four hops, their round-trip times, and the two calls this note follows](assets/connections-http-and-rpc/01-request-path.svg)

The two hops need different answers because their round-trip time, loss rate and call rate are nothing alike.

| | phone → edge | order → catalog |
|---|---|---|
| RTT | 200 ms | 1 ms |
| Loss | 1–2% | rare |
| Volume | 10 calls per screen | 2,000 calls/s |
| The call | `GET /v1/orders/4217` | `GetItem(sku-91)`, 25 ms |


## 2. A new connection for every request

HTTP/1.0 opened a connection, sent one request, read the response and closed. Nothing is kept between requests, so nothing can go stale.

It costs the phone three round trips before the answer starts.

![Round trips before the response arrives, for TLS 1.2, TLS 1.3, QUIC, and a connection already open](assets/connections-http-and-rpc/03-setup-cost.svg)

```text
TCP         1 RTT  ┐
TLS 1.3     1 RTT  ┘ setup
the call    1 RTT
            ──────
            3 RTT = 600 ms
```

Two thirds of it is setup. Ten calls in sequence cost 6 s. Ten parallel connections cost 600 ms and ten handshakes; section 6 says why browsers stop at six.

### The handshakes, message by message

![A fresh HTTPS request at 200 ms RTT: the TCP handshake, the TLS 1.3 handshake, then the call](assets/connections-http-and-rpc/02-handshakes.svg)

Three packets for TCP, three more for TLS 1.3. The request rides out with the client's `Finished`.

Why sequence numbers come first: without an agreed start number, the receiver cannot tell a lost segment from a reordered one. The number is randomized so an attacker who cannot see the traffic cannot guess it and inject bytes.

> [!IMPORTANT]
> A connection is matching state in two kernels. No router in between holds it. The handshake proves both kernels agreed once, and says nothing about five seconds later.

TCP Fast Open lets a client that returns skip this round trip. Middleboxes strip the option often enough that it is rarely usable end to end. Section 7 removes the same round trip in a way they cannot touch.

### What TLS adds

| Question | Answered by |
|---|---|
| Right server? | certificate chain, hostname match |
| Holds the private key? | signature over the transcript |
| Shared secret, unsent? | ECDHE / X25519, forward secrecy |
| Bytes protected? | AES-GCM or ChaCha20-Poly1305 |
| Handshake untampered? | transcript hash, checked by `Finished` |

| | fresh | resumed |
|---|---|---|
| TLS 1.2 | 2 RTT | 1 RTT |
| TLS 1.3 | 1 RTT | 1 RTT, or 0 with early data |

Two `ClientHello` extensions decide things at the system level.

ALPN carries the client's protocol list (`h2`, `http/1.1`) and the server picks one. That is how a single port 443 listener serves several HTTP versions.

SNI carries the hostname, so one IP address serves many certificates. It travels in clear text, which is why firewalls filter on it. Encrypted Client Hello encrypts it, with the server's key published in a DNS HTTPS record.

> [!WARNING]
> 0-RTT early data can be captured and replayed, which runs the request twice. Allow it only for requests that are safe to repeat.

### What the handshakes cost the server

```text
TLS 1.3, X25519 + ECDSA     ≈ 0.5 ms of CPU
× 5,000 fresh handshakes/s  = 2.5 cores, before any application code
```

An RSA-2048 signature costs several times an ECDSA one. A resumed handshake skips almost all of it. Both show up in CPU graphs during a reconnect storm.

### Closing, and the port ceiling

![The four-way close, which side holds TIME_WAIT, and the port ceiling that follows](assets/connections-http-and-rpc/04-close-and-timewait.svg)

Each direction closes on its own, so a half-closed connection is legal.

- Sockets stuck in `CLOSE_WAIT` mean the local application never called `close()`. That is a file descriptor leak, not a network fault.
- The side that sends the first FIN holds the 4-tuple in `TIME_WAIT`, 60 s on Linux and not tunable. It stops a late duplicate from the old connection when a new one reuses the same four numbers.

Only the side that opens connections runs out of ports, because only it picks a fresh source port each time. A server's listening port is shared by everything it accepts.

```text
28,232 ephemeral ports ÷ 60 s  ≈  470 new connections/s to one destination
the order service needs            2,000/s
```

Four times over, so `connect()` fails with `EADDRNOTAVAIL`. `tcp_tw_reuse`, a wider port range and more destination addresses all raise the ceiling. None removes it.

Both hops now fail, for unrelated reasons:

```text
phone           600 ms on every call
order service   out of source ports
```

Both failures come from one cause. The design throws the connection away after a single request, so both go away when it keeps the connection.

### Check yourself

<details><summary>1. The edge terminates TLS 1.2 instead of 1.3. What do the phone's ten sequential calls cost?</summary>4 RTT each, so 800 ms per call and 8 s for ten. Setup is 3 of those 4 round trips, so 6 s of the 8 is handshake. TLS 1.3 saves one RTT per call, which is 2 s.</details>

<details><summary>2. The catalog service closes each connection instead of the order service. Does the port ceiling go away?</summary>No. The order service still burns a fresh source port per connection. What moves is <code>TIME_WAIT</code>: the catalog service now holds those records and pays memory for them. The port churn is unchanged, so the answer is still reuse.</details>

## 3. Reusing one connection: keepalive and the pool

Keep the connection open after the response, and the handshakes are paid once instead of once per call.

HTTP calls this keepalive. It is the default in HTTP/1.1; `Connection: close` turns it off.

```text
ten calls, a fresh connection each   10 × 600 ms         = 6.0 s
ten calls, one reused connection     600 + 9 × 200 ms    = 2.4 s
```

The order service gains something different. A connection it keeps is one it never has to open. It spends no ephemeral port and creates no `TIME_WAIT` record, so the section 2 ceiling no longer applies.

### The pool

![The pool keyed by scheme, host and port, the three operations on it, and the habit that empties it](assets/connections-http-and-rpc/05-pool.svg)

Keyed by where the connection leads. The socket is cheap. The finished handshake is what the pool holds.

How many does the order service need? Concurrency is rate × latency:

```text
2,000 calls/s × 25 ms = 50 in flight  →  ~50 connections
```

Go's `http.DefaultClient` gets three things wrong for a service like this:

| Default | Why it hurts |
|---|---|
| `DefaultMaxIdleConnsPerHost` = 2 | needs 50; the rest re-dial and re-handshake |
| `MaxConnsPerHost` = 0 (unlimited) | a burst opens a socket per call |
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

Each setting exists to stop one failure:

| Setting | Stops |
|---|---|
| `Dialer.Timeout` | a silently dropped SYN hanging the caller |
| `Dialer.KeepAlive` | dead peers going unnoticed (section 5) |
| `TLSHandshakeTimeout` | a stuck TLS terminator after TCP succeeded |
| `ResponseHeaderTimeout` | a server that accepts and never replies |
| `IdleConnTimeout` | handing out connections already closed (section 4) |
| `MaxIdleConnsPerHost` | re-handshaking connections it could have kept |
| `MaxConnsPerHost` | unbounded sockets in a burst |
| `Client.Timeout` | no overall deadline, body included |

None of those settings take effect unless the `Transport` is shared. Keep one per process and hand it to every caller. A new client per request throws the pool away, so every call pays a handshake and the settings never reach a second request.

> [!IMPORTANT]
> Read the response body to the end and close it. Until it is fully read, the client does not know where the next response starts, so it discards the connection instead of pooling it. A handler that reads two fields and returns will empty the pool under load.

```go
defer func() {
	io.Copy(io.Discard, resp.Body) // finish it so the connection can be reused
	resp.Body.Close()
}()
```

### Check yourself

<details><summary>1. Catalog latency goes from 25 ms to 100 ms at the same 2,000 calls/s. What does a <code>MaxConnsPerHost: 100</code> pool do?</summary>In-flight calls become 2,000 × 0.1 = 200, over the cap. The pool hands out 100 and the rest queue inside the client, so caller latency exceeds the 100 ms the catalog service added. The cap is doing its job; pool wait time is the metric to watch, and without <code>Client.Timeout</code> the queued calls have no deadline.</details>

<details><summary>2. A team sets <code>MaxIdleConnsPerHost: 50</code> but builds the <code>http.Client</code> inside the handler. What does "TLS handshakes per second" show?</summary>It tracks the request rate, near 2,000/s. Every handler gets a fresh <code>Transport</code> with an empty pool, dials, handshakes, then becomes garbage. The setting never reaches a second request.</details>

## 4. Ordering the idle timers

A pooled connection is mostly idle, and every hop it crosses is timing that idle period. First timer to fire closes the connection.

![Idle timers on the client, server, load balancer, and NAT along one pooled connection](assets/connections-http-and-rpc/06-idle-timers.svg)

The figure uses one concrete set: client 60 s, order service 120 s, NLB 350 s, carrier NAT 45 s. Only the first three are anyone's to configure.

```text
client pool idle     60–90 s      (Go DefaultTransport: 90 s)
server idle          60–120 s
load balancer idle   60 s (ALB default) … 350 s (NLB, fixed)
NAT idle             30–300 s on carriers, invisible to both ends
```

Those timers have to be ordered against each other in two ways.

```text
client idle  <  server idle  <  LB idle
heartbeat    <  min(NAT idle, LB idle)
```

Why the client must be shortest: it is the only side that knows when it will send next. Suppose the server's timer fires first. Its FIN can still be in flight when the client takes that connection from the pool and writes `GET /v1/orders/4217` onto it. The write succeeds locally. The read returns `EOF`. The symptom is a failure on the first call after a quiet period, which then succeeds on retry.

Your timers must also beat the ones you cannot see, because a middlebox that drops its state sends no FIN to anybody. Section 5 covers what that leaves behind.

> [!NOTE]
> Behind a load balancer, the load balancer is the client of the backend, and the rule applies again one hop in. Backend idle must exceed the load balancer's backend idle. Reversed, the load balancer reuses connections the backend already closed and returns 502s.

### The server's four clocks

The idle timeout is one of four clocks the server runs on a connection. The other three bound a request that is already in progress.

```go
srv := &http.Server{
	ReadHeaderTimeout: 5 * time.Second,   // headers must arrive promptly
	ReadTimeout:       15 * time.Second,  // whole request, body included
	WriteTimeout:      30 * time.Second,  // whole response; 0 when streaming
	IdleTimeout:       120 * time.Second, // above the client's 60 s
}
```

`ReadHeaderTimeout` is the one to set first on anything public. Without it, a client sends its headers one byte per minute and holds a connection and its goroutine for as long as it likes. A few thousand such clients exhaust the server on almost no bandwidth.

### Check yourself

<details><summary>1. The edge pool keeps Go's 90 s default; the order service sets <code>IdleTimeout: 60s</code>. What does the error rate look like?</summary>Inverted ordering: the server closes 30 s before the client stops offering. Calls landing in that window hit an already-closed socket and fail with <code>EOF</code> or a reset, so a small steady share fails and succeeds on retry, clustered after quiet periods. Raise the server to 120 s or drop the pool to 45 s.</details>

<details><summary>2. With the figure's values, which timer does a heartbeat have to beat?</summary>The 45 s NAT, not the 350 s NLB. The rule takes the minimum over the whole path, and the binding timer is usually the one you cannot see in any console. That is where 15 to 30 s heartbeats come from.</details>

## 5. Detecting a connection that is already gone

Half-open: one end still believes the connection is open, and the other end or a middlebox has dropped it. No FIN was ever sent, so nothing announced it.

![A half-open connection: the client's write succeeds into a path with no state for it](assets/connections-http-and-rpc/07-half-open.svg)

```text
read()   blocks, possibly for hours
write()  succeeds, because the kernel accepted the bytes
```

A successful `write()` means the kernel accepted the bytes into its send buffer, and nothing more than that.

How it happens:

- the peer process was killed, or its host lost power, before a FIN went out
- a NAT or load balancer dropped idle state, which is what section 4 leaves open
- the phone moved Wi-Fi → LTE, so its IP changed and the old 4-tuple no longer reaches it
- a partition healed onto different routes

Linux retransmits unacknowledged data for about 15 minutes (`tcp_retries2 = 15`) before it gives up. `TCP_USER_TIMEOUT` shortens that. A connection idle in both directions has nothing unacknowledged, so even that backstop never starts.

### Two things called keepalive

| | TCP keepalive | HTTP keepalive |
|---|---|---|
| Asks | is the peer reachable? | reuse this socket? |
| Layer | kernel | HTTP client and server |
| Sends when idle | probe segments | nothing |
| Gives you | dead-peer detection, NAT refresh | no handshake after the first call |

HTTP keepalive sends nothing, so it detects nothing. TCP keepalive probes, but not fast enough by default:

```text
                         Linux default    tuned for ~60 s
tcp_keepalive_time           7200 s            30 s
tcp_keepalive_intvl            75 s            10 s
tcp_keepalive_probes              9               3
```

Defaults detect a dead peer after 7200 + 9 × 75 s, over two hours. Go sets 15 s on sockets it dials and accepts when nothing is configured, and `http.DefaultTransport` asks for 30 s.

### Which detector each hop needs

| Layer | Mechanism | Detects in |
|---|---|---|
| kernel | TCP keepalive | 2 h default, ~60 s tuned |
| HTTP/2 | `PING`, echoed at once (section 6) | seconds to tens of seconds |
| application | WebSocket ping, gRPC keepalive (section 8) | 10–30 s |

Request/response traffic usually needs none of them. The next call either works or fails inside its own deadline, and a retry on a fresh connection covers it. The order service at 2,000 calls/s is never idle long enough to be dropped.

A connection that waits for the server to speak first does need a detector, because no next request will ever reveal the problem. Ping more often than the shortest idle timer on the path. Treat two or three missed replies as a dead connection, and do not wait for certainty.

### Check yourself

<details><summary>1. A 30 s heartbeat beats the figure's 45 s NAT, and traffic flows normally. Why does the connection still die when the phone goes into a lift?</summary>Losing coverage stops the heartbeats arriving at all, so the server misses two and closes, which is correct. The phone meanwhile has writes sitting unacknowledged and learns nothing until its own missed-reply count trips. Both ends need the rule; only the server having it leaves the phone writing into nothing.</details>

<details><summary>2. Why is a 60 s TCP keepalive not a substitute for an application heartbeat?</summary>It proves the peer's kernel answers, not that the peer's application reads. A process deadlocked, in a long GC pause, or stuck on a lock still acks probes. It also sits below any proxy, so it tests the nearest hop's socket rather than the path to the peer.</details>

## 6. Many requests on one connection: HTTP/2 streams

Reuse and liveness are settled, and one limit is left: HTTP/1.1 carries one request at a time per connection. The phone's ten calls still take 2.4 s, and the order service still needs 50 connections for 50 calls.

Head-of-line blocking is one slow or lost item that delays unrelated items behind it. In HTTP/1.1 it sits at the HTTP layer: call two cannot start until response one is fully read.

Two ways around it inside HTTP/1.1, both abandoned:

| Attempt | Why it failed |
|---|---|
| Pipelining | responses must return in order, so a slow one still blocks; proxies broke it |
| Domain sharding (`cdn1.`, `cdn2.`) | more DNS and handshakes, congestion control split across rival connections |

What browsers actually do is open six connections per origin and pay the handshakes.

![Six connections each carrying one request, against one connection whose frames interleave three streams](assets/connections-http-and-rpc/08-http2-streams.svg)

HTTP/2 puts many requests on one connection. Every frame names its stream, so frames interleave on the wire and are sorted out at the other end.

| Term | Means |
|---|---|
| Frame | 9-byte header (length, type, flags, stream ID) + payload |
| Stream | one request/response exchange; client IDs are odd |
| HPACK | header compression against a shared table |
| Flow control | per-stream and per-connection windows |
| `SETTINGS_MAX_CONCURRENT_STREAMS` | cap on open streams per connection |
| `PING` | liveness, echoed at once (section 5) |
| `GOAWAY` | no new streams after ID N (section 9) |
| `RST_STREAM` | cancel one stream, keep the connection |

The phone's ten calls now go out together: one handshake, then roughly one RTT.

Browsers speak HTTP/2 only over TLS, negotiated by ALPN. Plaintext `h2c` is for service meshes where a sidecar already handles TLS; Go reaches it through `golang.org/x/net/http2/h2c`, or from Go 1.24 through `http.Server.Protocols`. Server push is gone from Chrome, so do not design around it.

### What the pool looks like now

One connection to a host, many streams on it. The binding limit changes:

```text
before   50 calls → 50 connections,  MaxConnsPerHost mattered
after    50 calls → 50 streams on 1, SETTINGS_MAX_CONCURRENT_STREAMS matters
         typical cap 100–128 advertised; Go's server 250
```

The section 3 transport will not get there on its own. Go negotiates HTTP/2 automatically only on a transport it fully controls, and a custom `DialContext` turns that off, so add `ForceAttemptHTTP2: true`.

### Flow control and backpressure

Each stream has a window. A receiver that stops its reads lets the window reach zero, and the sender's writes block. A consumer goroutine parked elsewhere therefore stalls its producer.

This is correct behaviour. It is also the most common reason a stream stops dead with no error anywhere.

### Head-of-line blocking at the transport

![One lost segment under HTTP/1.1 on six connections, HTTP/2 on one, and HTTP/3 on one](assets/connections-http-and-rpc/09-hol-blocking.svg)

TCP delivers bytes in order and cannot know they belong to independent streams. One lost segment makes the kernel that receives hold every later byte until the retransmission lands. Every stream waits with it.

In the figure, the same loss stalls one connection of six under HTTP/1.1 and all six streams under HTTP/2. The blocking moved from the HTTP layer down to the transport, where one connection carries everything.

Good trade on the internal hop, where loss is rare. Bad on the phone's: at 1–2% loss, HTTP/2 on one connection can finish behind HTTP/1.1 on six.

### Check yourself

<details><summary>1. Ten calls over HTTP/2 on a clean network. What does the phone pay, against 2.4 s in section 3?</summary>400 ms of handshake (TCP + TLS 1.3 at 200 ms RTT), then all ten in flight together: about 600 ms. The saving is nine serialized round trips removed, not a cheaper handshake.</details>

<details><summary>2. Catalog responses are 2 MB each. Streams stall although the catalog service is fast. Where do you look?</summary>Flow control, and whether the caller drains each body. Fifty concurrent 2 MB responses exhaust the per-connection window long before the per-stream ones, so every stream waits on a receiver that is not reading. Fix the body handling from section 3, then raise the connection and stream windows. A 100-stream cap is irrelevant here; the limit is bytes in flight.</details>

## 7. HTTP/3 over QUIC

Section 6 left two problems on the phone's hop, and both have the same root. Streams are an HTTP-layer idea on top of a transport that knows one ordered byte stream, identified by its 4-tuple.

```text
one lost segment   stalls every stream
the IP changes     ends the connection
```

QUIC moves streams into the transport and runs in user space over UDP. That is how a new transport can ship at all, because middleboxes mangle changes to TCP.

| Property | QUIC |
|---|---|
| Streams | ordered independently; a loss on 3 misses 5 |
| Encryption | TLS 1.3 is part of it; no plaintext QUIC |
| Handshake | 1 RTT transport + TLS together, 0 on resumption |
| Identity | connection ID in every packet, not the 4-tuple |
| Loss recovery | packet numbers never reused, so ACKs are unambiguous |

QUIC folds the two handshakes together and takes the phone from 3 RTT to 2. That is the QUIC bar in the first figure of section 2.

### Connection migration

![A phone changing network under TCP, where the connection ends, and under QUIC, where the connection ID carries it over](assets/connections-http-and-rpc/10-quic-migration.svg)

The phone moves to LTE and its IP changes. The next packet carries the same connection ID from the new address, the server revalidates the path, and the streams continue. The TCP equivalent is rebuilt from nothing and the request retried.

> [!IMPORTANT]
> Only if the server side routes by connection ID. An L4 balancer hashing the 4-tuple sends the migrated packets to a server holding no state for them. QUIC-aware balancers encode the server's identity inside the connection ID.

### What it costs

A browser learns a site speaks HTTP/3 from `Alt-Svc` or a DNS HTTPS record, so the first visit is usually HTTP/2. Blocked UDP 443 falls back to TCP.

- CPU. Per-packet encryption in user space, against kernel TCP's decades of offloads. UDP GSO and GRO narrow the gap but do not close it, so inside a datacenter HTTP/2 is usually cheaper.
- Visibility. Middleboxes cannot inspect it, and captures show encrypted payloads unless the endpoint exports keys via `SSLKEYLOGFILE`.

Hence the usual shape, and the answer for the first hop: HTTP/3 at the CDN or edge, HTTP/2 or HTTP/1.1 to the origin. Go's standard library has no HTTP/3; `github.com/quic-go/quic-go/http3` supplies `http3.Server` and `http3.Transport`.

```text
HTTP/1.1, 6 conns   loss stalls 1 call        6 handshakes
HTTP/2,   1 conn    loss stalls every stream  1 handshake
HTTP/3,   1 conn    loss stalls 1 stream      1 handshake, survives an IP change
```

Version is settled per connection by ALPN, so the edge can serve HTTP/3 with an HTTP/2 fallback while the inside runs HTTP/1.1. Handlers do not change.

### Check yourself

<details><summary>1. The internal hop moves to HTTP/3. CPU rises on both sides, latency does not improve. Why?</summary>Almost no loss, so per-stream recovery has nothing to fix, and at 1 ms RTT the saved handshake round trip is worth 1 ms. What remains is user-space per-packet work without the kernel offloads. HTTP/3 pays where loss and RTT are high and clients change networks: the phone's hop, not this one.</details>

<details><summary>2. After enabling HTTP/3 at the edge, users on one corporate network say the site got slower. Likely cause?</summary>UDP 443 blocked or throttled. The client tries QUIC, waits for it to fail, then falls back, so those users pay a delay before their first useful handshake. Watch HTTP/3 vs HTTP/2 share by network alongside setup time; fix the fallback timing rather than disabling HTTP/3 for everyone.</details>

## 8. Choosing an RPC style

The connection, the version and the timers underneath stay the same. An RPC style sets the shape of the conversation, how messages are encoded, and who may speak when.

![Four conversation shapes: one request and one response, one request and many responses, many requests and one response, and both directions at once](assets/connections-http-and-rpc/11-rpc-shapes.svg)

The prompt has two calls with different shapes, so they get different answers.

### REST

Resources get URLs, methods are HTTP verbs, and bodies are usually JSON. Every CDN, proxy, WAF, gateway and browser tool already understands that, and HTTP caching works all the way out to the edge.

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

REST suits public APIs, CRUD domains and cacheable reads. It suits high call rates poorly, because JSON size and parse cost start to show. It also has no answer for data that arrives over time, or for a contract that must hold across languages rather than only describe itself.

### gRPC unary

HTTP/2 underneath, Protocol Buffers for schema and encoding. One call is one stream, so everything in section 6 applies directly.

| Property | Effect |
|---|---|
| Schema first | `.proto` generates both sides; a break fails the build |
| Binary | a third to a half of JSON size, parses several times faster |
| HTTP/2 | calls share one connection; deadlines ride in `grpc-timeout` |
| Status | `grpc-status` in trailers: `NOT_FOUND`, `UNAVAILABLE` |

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

gRPC gives up inspectability, HTTP caching and direct use from a browser. `curl` cannot call it, so you reach for `grpcurl` instead. Browsers reach it through gRPC-Web or Connect behind a proxy, and those carry unary and server-streaming calls only.

The 2,000 `GetItem` calls are exactly its case: fixed internal contract, high rate, small messages, no browser or CDN in the path.

Its keepalive settings are section 5's detector in gRPC's own words:

```go
s := grpc.NewServer(
	grpc.KeepaliveParams(keepalive.ServerParameters{
		Time:             30 * time.Second, // PING after 30 s idle
		Timeout:          10 * time.Second, // close if no ack
		MaxConnectionAge: 5 * time.Minute,  // GOAWAY so clients rebalance (section 9)
	}),
	grpc.KeepaliveEnforcementPolicy(keepalive.EnforcementPolicy{
		MinTime:             20 * time.Second, // accept pings no more often
		PermitWithoutStream: true,
	}),
)
```

> [!WARNING]
> Server `MinTime` defaults to 5 minutes. A client pinging faster gets `GOAWAY` with `too_many_pings` and loses its connection. Client keepalive is off by default, so this only appears once someone enables it. Set the client's `Time` and the server's `MinTime` together.

### gRPC streaming

| Shape | For |
|---|---|
| Server streaming | tail a log, follow job progress |
| Client streaming | upload chunks, batch writes |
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

`Send` blocks when the window is full. This is section 6's backpressure, now visible in application code. The `Done()` case is what releases the handler when the client vanishes. Without it the handler stays parked and holds its subscription and goroutine, until keepalive closes the connection.

For bidirectional, run `Recv` and `Send` in separate goroutines, call `CloseSend` when done, and wait for `Recv` to return `io.EOF`.

### Streaming to a browser

A browser cannot open a gRPC bidirectional stream. Its options are SSE, WebSocket, long polling and WebTransport over HTTP/3. [WebSockets and SSE](03-websockets-and-sse.md) has their internals.

### Pick by shape

| Conversation | Style |
|---|---|
| Public, cacheable read | REST |
| Internal, high rate, fixed schema | gRPC unary |
| One request → many responses, service | gRPC server streaming |
| One request → many responses, browser | SSE |
| Many requests → one response | gRPC client streaming, or chunked POST |
| Both directions, services | gRPC bidirectional |
| Both directions, browser | WebSocket (WebTransport where available) |
| Proxies that break streaming | long polling |

Use REST until something specific calls for more. Use gRPC internally where the schema and the smaller messages repay the tooling you lose. Use a streaming style only when the data truly arrives over time.

### Check yourself

<details><summary>1. A team wants gRPC for the phone-facing API too, for one schema everywhere. What does that cost?</summary>A translating proxy for gRPC-Web or Connect, no bidirectional streaming from the browser, and no HTTP caching, so the <code>ETag</code> exchange stops working and every repeat read reaches the origin. Debugging moves from <code>curl</code> and browser tools to <code>grpcurl</code>. The schema win is real and usually cheaper to get by generating the REST layer from the same source.</details>

<details><summary>2. <code>Tail</code> drops the <code>Done()</code> case and only sends. A client disconnects mid-stream. When does the handler return?</summary>Not on disconnect. It stays blocked on the channel, or in <code>Send</code> once the window fills, holding its subscription and goroutine. It returns when the transport closes, which the keepalive settings above put at <code>Time + Timeout</code>, so 40 s. With many disconnects the leak grows faster than it drains.</details>

## 9. Balancing and draining long-lived connections

Sections 6 and 8 produced a connection that lasts. One HTTP/2 connection now carries all 2,000 calls a second. Efficient per call, and it breaks two operational assumptions.

### Balancing per connection and per call

![One HTTP/2 connection through an L4 load balancer and through an L7 proxy](assets/connections-http-and-rpc/12-l4-vs-l7.svg)

An L4 balancer picks a backend when the connection opens, then forwards bytes. One long-lived connection therefore means every call from that client lands on one backend. Autoscaling adds instances; existing callers send them nothing; utilisation stays high and the autoscaler adds more.

| Fix | Trade |
|---|---|
| L7 proxy balancing per call (Envoy, mesh sidecar) | even spread; a hop to size and operate |
| Client-side balancing (DNS or xDS + `round_robin`) | no extra hop; policy lives in every client |
| `MaxConnectionAge` + `GOAWAY` | bounds the imbalance, does not prevent it |

### Draining before a deploy

A process that exits on `SIGTERM` turns every in-flight call into a client error. With long-lived connections it also drops the calls about to arrive on them.

![The order in which a server stops taking traffic, and the propagation gap that makes the wait necessary](assets/connections-http-and-rpc/13-drain.svg)

```text
1  fail /readyz            stop being chosen
2  wait                    the removal has to propagate
3  GOAWAY / Connection: close   tell connected clients to leave
4  finish in-flight        bounded by a deadline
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
> Step 2 is the one people skip. Kubernetes sends `SIGTERM` and removes the pod from endpoints at the same moment, and kube-proxy, ingress controllers and cloud balancers learn seconds later. Close the listener immediately and traffic still being routed gets connection-refused. A `preStop` sleep does the same job without code. Sleep + deadline must fit inside `terminationGracePeriodSeconds`, 30 s by default.

`GOAWAY` makes step 3 lossless. It names the highest stream ID the server will finish, so the client knows what is safe and reissues the rest elsewhere. `http.Server.Shutdown` closes idle connections, sends `GOAWAY`, and waits for active requests. It does not wait for hijacked connections such as WebSockets; those need `srv.RegisterOnShutdown`.

### Check yourself

<details><summary>1. Someone sets <code>MaxConnectionAge: 30s</code> to spread load faster. What does the order service pay?</summary>A TCP + TLS handshake and a new HTTP/2 preamble on every connection every 30 s, with the section 2 CPU on both sides. In-flight calls are safe because <code>GOAWAY</code> goes first. Short ages also synchronize, so connections made together expire together and produce reconnect spikes. Minutes with jitter is the usual choice, and per-call balancing is the real fix.</details>

<details><summary>2. The drain looks right but every deploy spikes 5xx, and the errors are connection-refused rather than timeouts.</summary>Connection-refused means traffic arrived after the listener closed, so the problem is step 2, not step 4. Either the sleep is shorter than endpoint propagation, or sleep + deadline exceeds the grace period and <code>SIGKILL</code> closes the listener mid-drain.</details>

## 10. Incidents

### First call after a quiet period fails, retry succeeds

Signal: `EOF` or reset on pooled connections, clustered after idle gaps, backend healthy.

<details><summary>Cause and fix</summary>The server or load balancer closed the idle connection before the client stopped to offer it. Section 4: client idle below server idle below LB idle. Check those three against each other before looking at the application.</details>

### Every call pays a TLS handshake

Signal: new connections/s tracks requests/s; handshakes/s high with a low resumed share.

<details><summary>Cause and fix</summary>The pool is not being reused: a new client per request, a body not read to the end, or <code>MaxIdleConnsPerHost</code> below real concurrency. All three are in section 3, with the 50-connection sizing the setting has to cover.</details>

### Outbound connections fail with EADDRNOTAVAIL

Signal: tens of thousands of sockets in `TIME_WAIT` toward one destination; the destination is healthy.

<details><summary>Cause and fix</summary>Ephemeral ports to one destination exhausted, which section 2 puts at about 470 new connections a second. Reuse is the fix; <code>tcp_tw_reuse</code>, a wider range and more addresses only raise the ceiling.</details>

### Sockets pile up in CLOSE_WAIT

Signal: the `CLOSE_WAIT` count and open file descriptors both climb, and no traffic explains it.

<details><summary>Cause and fix</summary>The peer closed and the application never called <code>close()</code>. Section 2: a file descriptor leak in application code, not a network fault. Find the path that returns without closing a body or connection.</details>

### A long-lived connection goes quiet with no error

Signal: time since last message exceeds the heartbeat interval while the socket still reads as open.

<details><summary>Cause and fix</summary>Half-open, usually a NAT or load balancer that dropped idle state. Section 5: heartbeat below the shortest idle timer on the path, two or three missed replies treated as dead, on both ends.</details>

### gRPC connections closed with too_many_pings

Signal: `GOAWAY` with `too_many_pings` in client logs; reconnect rate up after a config change.

<details><summary>Cause and fix</summary>Client keepalive interval below the server's enforcement minimum, 5 minutes by default. Section 8 has the two values that must be set together.</details>

### One backend saturated, new ones idle

Signal: requests/s skewed across backends while connections per backend are equal and few.

<details><summary>Cause and fix</summary>L4 balancing of long-lived HTTP/2 connections. Section 9: per-call L7 or client-side balancing as the fix, <code>MaxConnectionAge</code> as a bound.</details>

### A stream stops progressing, nothing logs

Signal: time blocked in `Send` climbs, stream duration climbs, and nothing logs an error or a timeout.

<details><summary>Cause and fix</summary>The flow-control window is full because the receiver is not reading. Section 6 calls this backpressure working correctly. Find the parked consumer, and check the handler selects on the request context as section 8 shows.</details>

### Errors spike on every deploy

Signal: 5xx and connection-refused correlate with rollouts and stop when they end.

<details><summary>Cause and fix</summary>Drain missing or mis-ordered. Section 9, usually one of two faults: no wait for endpoint propagation, or a grace period shorter than the drain.</details>

### TLS CPU spikes whenever clients reconnect together

Signal: handshakes/s spikes with a low resumed share; CPU follows.

<details><summary>Cause and fix</summary>Full handshakes instead of resumed ones, at the section 2 cost. Enable session resumption fleet-wide, since tickets are useless if the next connection lands on an instance that cannot decrypt them, and prefer ECDSA over RSA-2048.</details>

## 11. What this does not solve

- A successful `write()` means the local kernel took the bytes. Only a response says the peer received and processed them.
- TCP and TLS cannot detect a peer that is reachable but stuck. Only deadlines and application heartbeats do.
- Connection reuse does not survive an IP change on TCP. Only QUIC migration does, and only with connection-ID routing.
- HTTP/2 does not remove head-of-line blocking. It moves it to the transport, where one connection makes it everyone's problem.
- A gRPC deadline bounds the caller's wait, not the work already running on the server, unless the handler checks its context.
- Nothing here gives exactly-once. A retry after a timeout can run a request twice: [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

| Situation | Choice |
|---|---|
| Certificate validation fails | closed, never disable verification |
| HTTP/3 or UDP 443 unavailable | open, fall back to HTTP/2 |
| 0-RTT on a non-repeatable request | closed, complete the full handshake |
| Pool at `MaxConnsPerHost` | queue to the deadline, then fail fast |
| Drain deadline expires | close them; clients retry the safe ones |
| Heartbeat missed 2–3 times | treat as dead, reconnect |

> [!WARNING]
> Retrying on a fresh connection is safe only for requests that can run twice. Go retries automatically only when it knows the request was never sent, or the method is idempotent. A `POST` that failed after the bytes went out may already have run.

## 12. Interview Use

Bring this material into an answer when the design has mobile clients or a high RTT. It also applies when one service calls another at a high rate, when connections stay open, and when the talk turns to deploys.

| Question | Good answer | What staff adds |
|---|---|---|
| Cost of an HTTPS request? | 3 RTT with TLS 1.3, 600 ms at 200 ms RTT | handshake CPU; resumption and ECDSA are what survive a reconnect storm |
| REST or gRPC? | REST public, gRPC internal | names the proxy a browser needs and the lost HTTP caching |
| Which keepalive? | kernel probe vs socket reuse | adds the application heartbeat, and which hop needs which |
| Idle timeouts? | `client < server < LB` | the client is the only side that knows when it sends next; the binding timer is often an invisible NAT |
| Does HTTP/2 fix HOL blocking? | it multiplexes on one connection | it moved the blocking to TCP; on a lossy path six connections can win |
| Why is one backend hot? | L4 balancing of long-lived connections | L7 or client-side as the fix, `MaxConnectionAge` as a bound |
| Deploy without failing requests? | fail readiness, drain, exit | the propagation wait, `GOAWAY`'s last stream ID, fitting the grace period |

Mistakes that cost points:

- the word "keepalive" with no statement of which one
- gRPC for a public browser API with no mention of the proxy
- gRPC behind an L4 balancer, on the assumption that calls spread
- "restart the pods" as a deploy story
- the claim that HTTP/3 is faster everywhere

## 13. Quick Reference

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

| Constant | Value |
|---|---|
| TCP keepalive defaults | 7200 s / 75 s / 9 probes |
| `TIME_WAIT` | 60 s, fixed |
| Ephemeral ports | 32768–60999 → 28,232 |
| Unacked give-up | ~15 min (`tcp_retries2 = 15`) |
| Browser conns per origin | 6 |
| Max concurrent streams | 100–128 typical, Go 250 |
| Go `DefaultTransport` | 2 idle/host, 90 s idle, no timeout |
| ALB / NLB idle | 60 s (1–4000) / 350 s fixed |
| gRPC server `MinTime` | 5 min |
| k8s grace period | 30 s |

| Term | Means |
|---|---|
| 4-tuple | source IP/port + destination IP/port |
| ALPN | TLS extension that picks the HTTP version |
| Half-open | one side dropped it without telling the other |
| `GOAWAY` | stops new streams, names the last one finished |
| Head-of-line blocking | an item waiting behind a slow one |
| Migration | a QUIC connection surviving an address change |

## 14. Related Notes

- [Single-Threaded Servers](02-single-threaded-servers.md): how one process holds many of these connections.
- [WebSockets and SSE](03-websockets-and-sse.md): long-lived browser connections and realtime delivery.
- [Public-Key Cryptography](../02-identity-and-access/01-public-key-cryptography.md): certificates and the TLS trust model behind section 2.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): how to make these retries safe.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the HTTP caching layer in front of REST.
