# Connections, HTTP Versions, and RPC Styles

## 1. Interview Positioning

- What does a new HTTPS connection cost before the first request byte moves, and how does each protocol version reduce it?
- Why does the side that closes a TCP connection first pay for `TIME_WAIT`, and when does that exhaust ports?
- What is the difference between TCP keepalive, HTTP keepalive, and an application heartbeat?
- How do idle timers on the client, server, load balancer, and NAT have to be ordered?
- How do you detect a half-open connection, and how long does each layer take?
- Where does head-of-line blocking live in HTTP/1.1, HTTP/2, and HTTP/3?
- When do you choose REST, gRPC unary, gRPC streaming, or a browser streaming transport?
- Why do long-lived HTTP/2 and gRPC connections defeat an L4 load balancer?
- How do you shut down a server without failing in-flight requests?

## 2. The Problem

A phone in Bangalore calls an API in Virginia. One round trip (RTT) is about 200 ms. Each new HTTPS connection pays for handshakes before the request leaves the phone:

```text
TCP handshake                1 RTT
TLS 1.2 handshake            2 RTT      (TLS 1.3: 1 RTT)
first request + response     1 RTT
-------------------------------------
TLS 1.2: 4 RTT ≈ 800 ms      TLS 1.3: 3 RTT ≈ 600 ms
reused connection:  1 RTT ≈ 200 ms
```

A screen that makes 10 API calls on fresh connections spends 6 s on setup with TLS 1.3 if the calls run one after another. With one reused connection the setup is paid once. Fresh connections also cost the server: a TLS 1.3 handshake with X25519 is about 0.5 ms of CPU, so 5,000 reconnects per second need about 2.5 cores before any application work.

Reuse creates the second problem. A connection that stays open is state on both ends and on every NAT, proxy, and load balancer between them. Any of them can drop its state without telling the others. The client then writes into a connection that no longer exists, and the write succeeds locally.

> [!IMPORTANT]
> A connection is matching state in two kernels (sequence numbers, windows, timers). No router holds it. When either end or a middlebox loses its state, the other end does not find out until it sends something and waits for an answer.

## 3. Alternatives

| Approach | What it fixes | Why it is not enough on its own |
|---|---|---|
| New connection per request (HTTP/1.0) | Simple; no stale state | Pays 2 to 3 RTT and a TLS handshake per request |
| HTTP/1.1 persistent connections | Handshake paid once per connection | One request at a time per connection; browsers open 6 per origin for parallelism |
| Domain sharding (`cdn1.`, `cdn2.`) | More parallel HTTP/1.1 connections | More handshakes, more DNS lookups, worse congestion control; harmful under HTTP/2 |
| HTTP/1.1 pipelining | Sends request 2 before response 1 | Responses must return in order; broken proxies; browsers removed it |
| Long-lived connection with no heartbeat | Avoids reconnect cost | Dies silently when a NAT or load balancer drops idle state |
| One protocol for every call (all gRPC, all WebSocket) | One stack to learn | Loses caching and tooling (gRPC) or adds connection-fleet operations (WebSocket) where they are not needed |

## 4. The Mechanism

| Layer | What it adds | Limit that forces the next layer |
|---|---|---|
| TCP handshake | Agreed sequence numbers; loss and order detection | 1 RTT per connection; no identity or encryption |
| TLS | Server identity, encryption, protocol negotiation (ALPN) | 1 to 2 more RTT and CPU per connection |
| Connection reuse and pools | Handshakes paid once | Idle connections go stale; timers must be ordered |
| Heartbeats | Detect half-open connections | HTTP/1.1 still runs one request at a time per connection |
| HTTP/2 streams | Many requests on one connection | One lost TCP segment stalls every stream |
| HTTP/3 over QUIC | Per-stream loss recovery, connection migration | User-space CPU cost, UDP blocked on some networks |
| RPC style | Message shape, schema, streaming direction | Each style gives up something (caching, browser support, tooling) |

### TCP handshake

![TCP three-way handshake and four-way close](assets/connections-http-and-rpc/01-tcp-handshake.svg)

Both sides must agree on starting sequence numbers before they can detect loss, reordering, or duplicates.

```text
client                                   server
  SYN, seq=ISN_c          ─────────►     LISTEN → SYN_RCVD
                          ◄─────────     SYN+ACK, seq=ISN_s, ack=ISN_c+1
  ACK, ack=ISN_s+1        ─────────►
  ESTABLISHED                            ESTABLISHED
```

The initial sequence number (ISN) is randomized so an off-path attacker cannot guess it and inject packets. The handshake proves only that, at one instant, both kernels hold matching counters. It says nothing about whether the path will still work in five seconds.

TCP Fast Open lets a repeat client send data in the SYN and skip the RTT. Middleboxes strip or drop the option often enough that it is rarely used end to end. QUIC removes the same RTT by running over UDP, where middleboxes cannot interfere with transport options.

### TCP close and TIME_WAIT

```text
side A (closes first)                    side B
  FIN                     ─────────►     CLOSE_WAIT (B's app must still call close)
                          ◄─────────     ACK
                          ◄─────────     FIN
  ACK                     ─────────►
  TIME_WAIT (60 s on Linux)              CLOSED
```

Each direction closes separately, so a half-closed connection (A done sending, still receiving) is legal. A socket stuck in `CLOSE_WAIT` means the local application never called `close()`; it is a file descriptor leak, not a network problem.

The side that sends the first FIN holds the connection's 4-tuple in `TIME_WAIT` so that late segments from the old connection are not accepted by a new one that reuses the same 4-tuple. Linux fixes `TIME_WAIT` at 60 s.

`TIME_WAIT` exhausts ports only on the side that opens connections, because only that side picks an ephemeral source port per connection. A server's listening port is shared by every connection, so server-side `TIME_WAIT` costs memory, not ports.

```text
ephemeral ports (Linux default 32768–60999)   ≈ 28,000
TIME_WAIT                                      60 s
max new connections/s to ONE (dst ip, dst port) ≈ 28,000 / 60 ≈ 470/s
```

A proxy or service that opens and closes connections to one backend faster than about 470 per second runs out of source ports. The fix is connection reuse (a pool). `net.ipv4.tcp_tw_reuse` and more source IPs or backend ports raise the ceiling; they do not remove the cause.

### TLS

![TLS 1.2 vs 1.3 handshake](assets/connections-http-and-rpc/02-tls-handshake.svg)

TLS runs a second handshake on top of TCP. Certificates and key agreement are covered in [Public-Key Cryptography and Auth](../02-identity-and-access/01-public-key-cryptography-and-auth.md). The connection lifecycle needs these parts:

| Job | Mechanism |
|---|---|
| Is this the right server? | Certificate chain validation and hostname match |
| Does the server hold the certificate's key? | Signature over the handshake transcript |
| Shared secret without sending one | Ephemeral key agreement (ECDHE, X25519); gives forward secrecy |
| Protect the bytes | AES-GCM or ChaCha20-Poly1305 |
| Detect tampering with the handshake | Transcript hash in key derivation, `Finished` message |

| Version | Fresh handshake | Resumed (session ticket / PSK) |
|---|---|---|
| TLS 1.2 | 2 RTT | 1 RTT |
| TLS 1.3 | 1 RTT | 1 RTT, or 0 RTT with early data |

> [!WARNING]
> 0-RTT early data can be replayed by an attacker who captures it. Accept early data only for idempotent requests (`GET` without side effects). Servers and CDNs usually reject or replay-protect early data for other methods.

Two `ClientHello` extensions matter for system design:

- ALPN (Application-Layer Protocol Negotiation). The client lists protocols (`h2`, `http/1.1`); the server picks one. This is how port 443 serves HTTP/1.1 and HTTP/2 on the same listener, and how a load balancer decides whether it can speak HTTP/2 to the client.
- SNI (Server Name Indication). The client names the host it wants, so one IP can serve many certificates. SNI is sent in clear text, so firewalls filter on it. Encrypted Client Hello (ECH, RFC 9849) encrypts it; the server publishes its ECH key in a DNS HTTPS record.

### TCP keepalive and HTTP keepalive

Two unrelated mechanisms share the name.

TCP keepalive is a kernel probe. After an idle period the kernel sends an empty segment that requires an ACK. If several probes get no answer, the kernel closes the socket.

```text
Linux defaults                       Tuned for ~60 s detection
  TCP_KEEPIDLE   = 7200 s              TCP_KEEPIDLE   = 30 s
  TCP_KEEPINTVL  = 75 s                TCP_KEEPINTVL  = 10 s
  TCP_KEEPCNT    = 9                   TCP_KEEPCNT    = 3
```

With defaults, a dead peer is detected after more than 2 hours. Go's `net.Dialer` and `net.ListenConfig` enable it with a 15 s idle by default.

HTTP keepalive means the client and server reuse one TCP connection for many requests instead of closing it after each response. It sends no probes and detects nothing. It is the default in HTTP/1.1; `Connection: close` turns it off.

| | TCP keepalive | HTTP keepalive |
|---|---|---|
| Question it answers | Is the peer still there? | Should the socket be reused for the next request? |
| Layer | Kernel | HTTP client and server |
| Sends traffic | Probe segments when idle | None |
| Main benefit | Dead-peer detection, NAT refresh | No handshake after the first request |

Long-lived sockets need a third mechanism, an application heartbeat (WebSocket ping, HTTP/2 `PING`, gRPC keepalive), covered under half-open connections below.

### Idle timers along the path

An idle pooled connection has timers running on every hop. The first timer to fire closes the connection.

```text
HTTP client pool idle      60–90 s     (Go DefaultTransport: 90 s)
HTTP server idle           60–120 s
Load balancer idle         60 s (AWS ALB default) to 350 s (AWS NLB TCP default)
NAT idle (path)            30–300 s on mobile carriers; not visible to either end
Application heartbeat      15–30 s on long-lived sockets
```

Two ordering rules:

1. The client's idle timeout must be shorter than the server's, with margin (for example 60 s vs 120 s). The client knows when it will send the next request; the server does not. If the server closes first, its FIN can be in flight when the client writes the next request onto the socket. The write succeeds, the read returns `EOF` or `connection reset`, and the first request after an idle period fails.
2. Every idle timer you control must be shorter than every idle timer in the path you do not control (NAT, LB). Otherwise the middlebox drops its state while both ends think the connection is open. If a connection must stay idle longer, send heartbeats more often than the shortest middlebox timer.

```text
client.IdleConnTimeout  <  server.IdleTimeout  <  LB idle timeout
heartbeat interval      <  min(NAT idle, LB idle)
```

> [!NOTE]
> Behind a load balancer, the LB is the client of the backend. The backend's idle timeout must be longer than the LB's backend idle timeout, or the LB reuses connections the backend has closed and returns 502s.

### Half-open connections

![Connection state machine, including the half-open state](assets/connections-http-and-rpc/03-connection-state-machine.svg)

A half-open connection is one where one end believes the connection is open and the other end, or a middlebox, has dropped it. Common causes:

- The peer process crashed or the host lost power before its kernel sent a FIN.
- A NAT or load balancer dropped its mapping while the connection was idle.
- A mobile client moved from Wi-Fi to LTE. Its source IP changed, so the TCP 4-tuple no longer reaches it.
- A partition healed with different routes.

The local end sees nothing wrong:

```text
read()   blocks, possibly for hours
write()  succeeds: the kernel queued the bytes; they never arrive
```

TCP retransmits unacknowledged data for about 15 minutes on Linux (`tcp_retries2 = 15`) before it gives up. `TCP_USER_TIMEOUT` shortens that for sockets with unacked data.

| Layer | Mechanism | Detection time |
|---|---|---|
| Kernel | TCP keepalive | Over 2 h default; about 60 s tuned |
| HTTP/2 | `PING` frame | Seconds to tens of seconds |
| Application | WebSocket ping, gRPC keepalive, custom heartbeat | 10 to 30 s |

Request/response HTTP rarely needs any of these: the next request either succeeds or fails, and a retry on a fresh connection covers the failure for idempotent requests. A long-lived socket that waits for server pushes needs an application heartbeat. The rule: ping more often than the shortest idle timer in the path, and treat a missing pong after 2 to 3 intervals as a dead connection.

### Connection pools

A pool keeps established, TLS-negotiated connections so later requests skip the handshakes. The socket is cheap; the handshakes are what the pool saves.

```text
key:    (scheme, host, port)
value:  idle connections
get()   reuse an idle connection or dial a new one
put()   return a connection after the response body is fully read
reap()  close connections idle longer than IdleConnTimeout
```

Go's `http.DefaultClient` is unsafe for production for three reasons:

- `DefaultMaxIdleConnsPerHost = 2`. Under concurrency to one backend, connections beyond two are closed after use and re-dialed, so most requests pay the handshake.
- `MaxConnsPerHost = 0` (unlimited). A burst of 10,000 concurrent requests opens 10,000 sockets and can exhaust file descriptors or source ports.
- No `Client.Timeout`. A server that never answers holds the goroutine forever.

```go
var sharedTransport = &http.Transport{
	Proxy: http.ProxyFromEnvironment,
	DialContext: (&net.Dialer{
		Timeout:   5 * time.Second,
		KeepAlive: 30 * time.Second,
	}).DialContext,
	ForceAttemptHTTP2: true,

	MaxIdleConns:        200,
	MaxIdleConnsPerHost: 50,
	MaxConnsPerHost:     100,

	IdleConnTimeout:       60 * time.Second,
	TLSHandshakeTimeout:   5 * time.Second,
	ExpectContinueTimeout: 1 * time.Second,
	ResponseHeaderTimeout: 10 * time.Second,
}

var sharedClient = &http.Client{
	Transport: sharedTransport,
	Timeout:   30 * time.Second,
}
```

| Setting | Failure it prevents |
|---|---|
| `Dialer.Timeout` | A black-holed SYN holds the caller indefinitely |
| `Dialer.KeepAlive` | Dead peers on idle pooled connections are never detected |
| `TLSHandshakeTimeout` | A stuck TLS terminator stalls the caller |
| `ResponseHeaderTimeout` | A server that accepts the request but never answers |
| `IdleConnTimeout` | Reusing connections the server already closed (rule 1 above) |
| `MaxIdleConnsPerHost` | Re-handshaking because the pool keeps too few idle connections |
| `MaxConnsPerHost` | A burst opening unbounded sockets; excess requests queue instead |
| `Client.Timeout` | Total deadline, including reading the body |

Two rules matter more than any setting:

1. One `Transport` per process, shared by all requests. A new client per request discards the pool, and every request pays the handshake.
2. Read the response body to EOF and close it. A body that is closed early leaves the connection's read position unknown, so Go discards the connection instead of returning it to the pool. Under load the pool empties and every request dials.

```go
defer func() {
	io.Copy(io.Discard, resp.Body) // return the connection to the pool
	resp.Body.Close()
}()
```

![Client connection pool and server-side draining](assets/connections-http-and-rpc/09-connection-pool-and-draining.svg)

With HTTP/2 a pool to one host usually holds one connection carrying many streams. The limit that matters becomes `SETTINGS_MAX_CONCURRENT_STREAMS` (commonly 100; Go's server default is 250), and `MaxConnsPerHost` rarely binds.

### Draining a server

Exiting on `SIGTERM` turns every in-flight request into a client error. A drain closes connections in order:

```text
1. Fail /readyz so the load balancer stops sending new connections.
2. Wait until the LB and service discovery have removed the instance.
3. Tell keepalive clients to leave after their current request:
     HTTP/1.1: Connection: close on the next response
     HTTP/2, gRPC: GOAWAY with the last stream ID the server will process
4. Wait for in-flight requests, bounded by a deadline.
5. Close what remains, then exit.
```

```go
func main() {
	srv := &http.Server{Addr: ":8080", Handler: mux}
	go func() {
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatal(err)
		}
	}()

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGINT, syscall.SIGTERM)
	<-sig

	ready.Store(false)          // step 1
	time.Sleep(10 * time.Second) // step 2: endpoint removal must propagate

	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	if err := srv.Shutdown(ctx); err != nil { // steps 3 to 5
		log.Printf("forced shutdown: %v", err)
	}
}
```

The sleep is required. In Kubernetes, deleting a pod sends `SIGTERM` and removes the pod from endpoints at the same time. kube-proxy, ingress controllers, and cloud load balancers learn about the removal seconds later. A server that closes its listener at once gets connection-refused errors from traffic still routed to it. A `preStop` sleep hook does the same job without code. The total of sleep and shutdown deadline must fit inside `terminationGracePeriodSeconds` (30 s default), or the kubelet sends `SIGKILL`.

`GOAWAY` names the highest stream ID the server will finish. The client retries later streams on a new connection, so no in-flight request is lost. `http.Server.Shutdown` closes idle connections, sends `GOAWAY` on HTTP/2, and waits for active requests. It does not wait for hijacked connections such as WebSockets; register a callback with `srv.RegisterOnShutdown` to drain those (see [WebSockets and SSE](03-websockets-and-sse.md)).

### HTTP versions and head-of-line blocking

Head-of-line (HOL) blocking is one slow or lost item delaying unrelated items queued behind it. Each HTTP version moves it down a layer.

![Head-of-line blocking at each HTTP version](assets/connections-http-and-rpc/05-http-versions-hol.svg)

| Version | Where HOL blocking happens | What the version adds |
|---|---|---|
| HTTP/1.1 | HTTP layer: one outstanding request per connection | Persistent connections; browsers open 6 connections per origin |
| HTTP/2 | TCP layer: one lost segment stalls all streams | Multiplexed streams, HPACK header compression, flow control |
| HTTP/3 | Per stream only | QUIC over UDP, TLS 1.3 built in, connection migration |

#### HTTP/1.1

On one connection, the client sends a request and waits for the full response before sending the next. Pipelining allowed sending ahead, but responses must come back in order, so one slow response blocks the rest. Browsers removed pipelining; HTTP/1.1 parallelism comes from multiple connections.

Its advantage is that it is plain text, so `curl -v`, `tcpdump`, and every proxy can read it. Most internal traffic between a proxy and its backends still uses it.

Server-side timeouts in Go:

```go
srv := &http.Server{
	Addr:              ":443",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,   // Slowloris: headers dribbled 1 byte/min
	ReadTimeout:       15 * time.Second,  // full request
	WriteTimeout:      30 * time.Second,  // full response; set 0 on streaming servers
	IdleTimeout:       120 * time.Second, // keepalive reap; longer than client and LB idle
}
```

Leaving `ReadHeaderTimeout` unset on a public server lets one attacker hold thousands of connections by sending headers slowly.

#### HTTP/2

One TCP connection carries many streams. Frames from different streams interleave.

| Concept | Meaning |
|---|---|
| Frame | 9-byte header (length, type, flags, stream ID) plus payload |
| Stream | One request/response exchange; odd IDs are client-initiated |
| HPACK | Header compression with a shared table; repeated headers become a few bytes |
| Flow control | Per-stream and per-connection windows; sender may not exceed what the receiver advertised |
| `SETTINGS_MAX_CONCURRENT_STREAMS` | Cap on open streams per connection |
| `PING` | Liveness check; the peer echoes it at once |
| `GOAWAY` | "No new streams after ID N"; the graceful shutdown signal |
| `RST_STREAM` | Cancels one stream without closing the connection |

Browsers use HTTP/2 only over TLS, negotiated by ALPN. Plaintext HTTP/2 (`h2c`) is used inside service meshes where a sidecar handles TLS. Go supports `h2c` through `golang.org/x/net/http2/h2c`, and since Go 1.24 through `http.Server.Protocols` with `SetUnencryptedHTTP2(true)`. Server push is removed from Chrome and should not be designed around.

TCP delivers bytes in order. When one segment is lost, the receiver's kernel holds every later byte until the retransmission arrives, and every stream on the connection waits. With 1 to 2% loss on a mobile network, HTTP/2 on one connection can be slower than HTTP/1.1 on six, where a loss stalls only one connection.

Flow control is backpressure: a receiver that does not read lets its window fall to zero, and the sender's writes block. A consumer goroutine that is parked on something else stalls its producer. This is correct behaviour and a common cause of streams that stop making progress.

#### HTTP/3 and QUIC

HTTP/3 runs on QUIC, a transport implemented in user space over UDP.

| Property | QUIC |
|---|---|
| Streams | Each stream has its own ordering; a loss on stream 3 does not stall stream 5 |
| Encryption | TLS 1.3 is part of the transport; there is no plaintext QUIC |
| Handshake | 1 RTT fresh (transport and TLS together); 0 RTT on resumption |
| Connection identity | A connection ID in each packet, not the 4-tuple |
| Loss recovery | Packet numbers never reused, so ACKs are unambiguous |

Connection migration matters most for mobile. When a phone moves from Wi-Fi to LTE, its IP changes. A TCP connection dies and must be rebuilt (TCP, TLS, request retry). A QUIC connection continues: the next packet carries the same connection ID from the new address, and the server validates the new path.

> [!CAUTION]
> Migration works only if the server side routes by connection ID. An L4 load balancer that hashes the 4-tuple sends the migrated packets to a different server, which has no state for that connection. QUIC-aware load balancers encode the server identity in the connection ID.

A browser learns that a site supports HTTP/3 from an `Alt-Svc` response header or a DNS HTTPS record, so the first visit usually uses HTTP/2. It falls back to TCP when UDP 443 is blocked, which some corporate networks still do.

Costs:

- CPU. QUIC runs in user space and encrypts per packet. Kernel TCP has decades of offloads (TSO, GRO). UDP GSO/GRO narrows the gap but does not close it. Inside a datacenter with little loss, HTTP/2 over TCP is usually cheaper.
- Visibility. Middleboxes cannot inspect QUIC. Packet captures show encrypted payloads unless you export keys (`SSLKEYLOGFILE`).

The common deployment terminates HTTP/3 at the CDN or edge proxy (Cloudflare, CloudFront, Envoy, nginx) and speaks HTTP/1.1 or HTTP/2 to the origin. Go's standard library has no HTTP/3 yet; `github.com/quic-go/quic-go/http3` provides `http3.Server` and `http3.Transport` when an origin must speak it.

#### One lost packet in each version

```text
HTTP/1.1, 6 connections     loss on connection 3 stalls only its request
                            paid 6 handshakes

HTTP/2, 1 connection        loss stalls every stream until retransmit
                            paid 1 handshake

HTTP/3, 1 connection        loss stalls only the affected stream
                            paid 1 handshake; survives an IP change
```

Clients, CDNs, and origins negotiate the version per connection through ALPN. A typical system serves HTTP/3 and HTTP/2 to the public at the edge and HTTP/1.1 or HTTP/2 between the edge and the origin. Application handlers do not change.

### RPC styles

An RPC style is a convention for message shape, lifecycle, and encoding on top of the same TCP or QUIC, TLS, and HTTP stack. Choose it by the shape of the conversation.

![RPC styles by conversation shape](assets/connections-http-and-rpc/06-rpc-styles-shapes.svg)

#### REST

Resources have URLs, methods are HTTP verbs, bodies are usually JSON. Every CDN, proxy, WAF, gateway, and browser tool already understands it, and HTTP caching works up to the edge.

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
		w.WriteHeader(http.StatusNotModified) // client keeps its copy; no body sent
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("ETag", etag)
	w.Header().Set("Cache-Control", "private, max-age=10")
	_ = json.NewEncoder(w).Encode(order)
})
```

REST fits public APIs, CRUD domains, and cacheable reads. It fits poorly for high-rate internal calls (JSON size and parse cost), streaming, and strict cross-language schemas, where OpenAPI documents the contract but does not enforce it on the wire.

#### gRPC unary

gRPC runs over HTTP/2 and uses Protocol Buffers for the schema and the encoding.

| Property | Effect |
|---|---|
| Schema first | `.proto` generates clients and servers; a breaking change fails compilation |
| Binary encoding | Payloads are often a third to a half the size of JSON and parse several times faster |
| HTTP/2 transport | Many concurrent calls share one connection; deadlines propagate in the `grpc-timeout` header |
| Status codes | `grpc-status` in the HTTP/2 trailers (`NOT_FOUND`, `UNAVAILABLE`, `DEADLINE_EXCEEDED`) |

It gives up inspectability (`curl` cannot call it; use `grpcurl`), HTTP caching, and direct browser use. Browsers call gRPC through gRPC-Web or the Connect protocol via a proxy, and those support unary and server streaming only.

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
	it, err := store.GetItem(ctx, in.Id)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, status.Error(codes.NotFound, "item not found")
	}
	if err != nil {
		return nil, status.Error(codes.Internal, "db")
	}
	return &pb.Item{Id: it.ID, Name: it.Name, PriceCents: it.PriceCents}, nil
}

s := grpc.NewServer(
	grpc.KeepaliveParams(keepalive.ServerParameters{
		Time:             30 * time.Second, // PING after 30 s idle
		Timeout:          10 * time.Second, // close if no ack in 10 s
		MaxConnectionAge: 5 * time.Minute,  // GOAWAY so clients rebalance
	}),
	grpc.KeepaliveEnforcementPolicy(keepalive.EnforcementPolicy{
		MinTime:             20 * time.Second, // accept client pings this often
		PermitWithoutStream: true,
	}),
)
```

`KeepaliveParams` is gRPC's half-open detector: an HTTP/2 `PING` after `Time` of inactivity, and a closed connection if the ack does not arrive within `Timeout`. Client keepalive is off by default.

> [!WARNING]
> The server's enforcement policy defaults to `MinTime = 5 min`. A client that pings more often gets `GOAWAY` with `too_many_pings` and its connection closed. Set client `keepalive.ClientParameters.Time` and server `EnforcementPolicy.MinTime` together.

#### Load balancing long-lived connections

An L4 load balancer balances connections, not requests. A gRPC client opens one HTTP/2 connection and sends every call on it, so every call from that client reaches one backend. New backends added by autoscaling receive no traffic from existing clients.

Fixes, most common first:

1. An L7 proxy that balances per request (Envoy, a service mesh sidecar, a gRPC-aware cloud LB).
2. Client-side load balancing: the client resolves all backend addresses (DNS or xDS) and spreads calls with `round_robin` or a weighted policy.
3. `MaxConnectionAge` on the server, so clients reconnect periodically and the L4 balancer redistributes them. This bounds the imbalance; it does not remove it.

#### gRPC streaming

| Shape | Conversation |
|---|---|
| Server streaming | One request, many responses: tail a log, stream progress |
| Client streaming | Many requests, one response: upload chunks, batch writes |
| Bidirectional | Both sides send independently: chat between services, control planes |

```proto
service Telemetry {
  rpc Tail(TailRequest) returns (stream Event);       // server stream
  rpc Upload(stream Chunk) returns (UploadAck);       // client stream
  rpc Chat(stream Message) returns (stream Message);  // bidirectional
}
```

```go
func (s *telemetry) Tail(req *pb.TailRequest, srv pb.Telemetry_TailServer) error {
	ch, cancel := bus.Subscribe(req.Topic)
	defer cancel()
	for {
		select {
		case <-srv.Context().Done(): // client gone or deadline passed
			return srv.Context().Err()
		case ev := <-ch:
			if err := srv.Send(&pb.Event{Body: ev}); err != nil {
				return err
			}
		}
	}
}
```

`Send` blocks when the stream's HTTP/2 flow-control window is full. The `Done()` case is what releases the handler when the client disappears; without it a producer can stay parked until the connection's keepalive times out.

For bidirectional streams, run `Recv` in one goroutine and `Send` in another, call `CloseSend` when the client is done, and wait for `Recv` to return `io.EOF`.

#### Browser streaming

Browsers cannot use gRPC bidirectional streaming. Their options are SSE (server to client over plain HTTP, with built-in reconnect and resume), WebSocket (both directions on an upgraded connection), long polling (works through any proxy), and WebTransport over HTTP/3. [WebSockets and SSE](03-websockets-and-sse.md) covers their internals, costs, and the realtime delivery patterns built on them.

## 5. Logical vs Physical

| Logical | Physical |
|---|---|
| TCP connection | A `struct sock` in each kernel, keyed by the 4-tuple, plus a file descriptor in each process |
| NAT mapping | An entry in a middlebox table: inside 4-tuple to outside port, with an idle timer |
| QUIC connection | User-space state in the client and server, keyed by connection ID; the 4-tuple may change |
| TLS session resumption | An encrypted session ticket the client stores and presents; the server holds only the ticket key |
| HTTP/2 stream | A stream ID carried in frame headers on one TCP connection |
| gRPC call | One HTTP/2 stream: `:path /shop.v1.Catalog/GetItem`, length-prefixed protobuf messages, `grpc-status` trailer |
| Connection pool | A map from `(scheme, host, port)` to idle connections inside the client's `Transport` |
| Keepalive (TCP) | A kernel timer on the socket, set by `SO_KEEPALIVE` and `TCP_KEEPIDLE` |
| Graceful drain | Readiness flag, `GOAWAY` frame or `Connection: close` header, and a deadline in the server process |
| `TIME_WAIT` | A small kernel record holding the 4-tuple for 60 s after close |

## 6. Variants and Settings

### Choosing an HTTP version

| Situation | Version | Why |
|---|---|---|
| Public web and mobile clients | HTTP/3 with HTTP/2 fallback at the edge | Mobile loss and IP changes; fallback for blocked UDP |
| Edge to origin | HTTP/2 or HTTP/1.1 | Low loss; TCP is cheaper in CPU; simpler tooling |
| Service to service | HTTP/2 (gRPC) or HTTP/1.1 with a pool | Multiplexing; HTTP/3 rarely helps on a datacenter network |
| Debugging, legacy proxies | HTTP/1.1 | Readable on the wire; universal support |

### Choosing an RPC style

| Conversation | Style |
|---|---|
| Public, cacheable read | REST |
| Internal call, high rate, strict schema | gRPC unary |
| One request, many responses to a service | gRPC server streaming |
| One request, many responses to a browser | SSE |
| Many requests, one response | gRPC client streaming, or a chunked or multipart POST |
| Both directions between services | gRPC bidirectional |
| Both directions with a browser | WebSocket (WebTransport where supported) |
| Clients behind proxies that break streaming | Long polling as the fallback |

Use REST until a concrete need appears. Use gRPC internally where schema and density matter. Use streaming only when the data arrives over time. Use a realtime transport only when the server must tell the client something without being asked.

### Timeouts and keepalive settings

| Setting | Where | Typical value | Rule |
|---|---|---|---|
| Dial timeout | Client | 1–5 s | Bound the SYN |
| TLS handshake timeout | Client | 5 s | Bound the second handshake |
| Response header timeout | Client | Per endpoint SLO | Bound a server that never answers |
| Client idle | Client pool | 60 s | Shorter than server idle |
| Server idle | Server | 120 s | Longer than client and LB idle |
| `ReadHeaderTimeout` | Server | 5 s | Always set on public servers |
| `WriteTimeout` | Server | 30 s; 0 for streaming | Covers the whole response |
| TCP keepalive | Both | 15–30 s idle | Backstop for dead peers |
| gRPC keepalive `Time` | Client and server | 30 s in a datacenter, 10–20 s across NATs | Must match server `MinTime` |
| `MaxConnectionAge` | gRPC server | Minutes | Rebalances long-lived clients |
| Drain sleep | Server | 5–15 s | Longer than endpoint propagation |
| Shutdown deadline | Server | 15–30 s | Sleep plus deadline fits the grace period |

## 7. Failure Modes

| Failure | Cause | Metric or alert |
|---|---|---|
| First request after idle fails with `EOF` or reset | Server or backend idle timeout shorter than client or LB idle | Retries on fresh connections; LB 502 rate with `backend_connection_closed` |
| Every request pays a handshake | New client per request; body not drained; `MaxIdleConnsPerHost` too low | New connections per second vs requests per second; TLS handshakes per second |
| Outbound connect fails with `EADDRNOTAVAIL` | `TIME_WAIT` exhausted ephemeral ports to one backend | Sockets in `TIME_WAIT`; connect error rate |
| Sockets pile up in `CLOSE_WAIT` | Application never closes connections the peer closed | `CLOSE_WAIT` count; open file descriptors |
| Long-lived connections stop delivering | Half-open after NAT or LB idle drop | Time since last message per connection; heartbeat failures |
| Latency rises when one backend is slow | No per-host connection cap or deadline; requests pile up | In-flight requests per host; pool wait time |
| Stream stops making progress | HTTP/2 flow-control window full; consumer not reading | Time blocked in `Send`; stream duration |
| One gRPC backend overloaded, new ones idle | L4 balancing of long-lived HTTP/2 connections | Requests per backend skew; connections per backend |
| gRPC connections closed with `too_many_pings` | Client keepalive more frequent than server `MinTime` | `GOAWAY` reasons in client logs |
| Errors spike during every deploy | No drain sleep; no `GOAWAY`; grace period shorter than drain | 5xx and connection-refused rate per deploy |
| TLS CPU spikes during reconnects | No session resumption; RSA certificates | Handshakes per second; full vs resumed handshake ratio |
| Many cancelled streams exhaust server CPU | HTTP/2 Rapid Reset attack (CVE-2023-44487) | `RST_STREAM` rate per connection; patched server limits |
| HTTP/3 slower than HTTP/2 for some users | UDP blocked or throttled; fallback delay | HTTP/3 vs HTTP/2 share by network; connection setup time |

> [!WARNING]
> Retrying a failed request on a fresh connection is safe only if the request is idempotent. Go's transport retries automatically only when it knows the request was not sent, or the method is idempotent (or carries an `Idempotency-Key` header). A `POST` that failed after the write may have run on the server.

## 8. What This Does Not Solve

- A successful `write()` does not mean the peer received or processed the bytes. Only an application-level response or ack says that.
- TCP and TLS do not detect a peer that is alive but stuck. Only request deadlines and application heartbeats do.
- Connection reuse does not survive an IP change on TCP. Only QUIC migration does, and only with connection-ID-aware routing.
- HTTP/2 does not remove head-of-line blocking; it moves it to TCP.
- gRPC deadlines bound the caller's wait. They do not stop work already running on the server unless the handler checks `ctx.Done()`.
- None of these layers give exactly-once delivery. A retry after a timeout can run a request twice; idempotency keys handle that ([Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)).

Fail open or closed:

| Situation | Choice |
|---|---|
| Certificate validation fails | Fail closed: never skip verification to restore traffic |
| HTTP/3 or UDP unavailable | Fail open to HTTP/2 over TCP |
| 0-RTT early data on a non-idempotent request | Fail closed: reject early data and complete the full handshake |
| Pool at `MaxConnsPerHost` | Queue up to the request deadline, then fail fast with an error the caller can retry elsewhere |
| Drain deadline expires with requests in flight | Close them; clients retry idempotent requests on another instance |
| Heartbeat missed | Treat the connection as dead and reconnect; do not keep writing into it |

## 9. Numbers

```text
Setup cost, 200 ms RTT
  TCP + TLS 1.2 + request     4 RTT ≈ 800 ms
  TCP + TLS 1.3 + request     3 RTT ≈ 600 ms
  QUIC + request              2 RTT ≈ 400 ms   (1 RTT on 0-RTT resumption)
  reused connection           1 RTT ≈ 200 ms

Handshake CPU
  TLS 1.3, X25519 + ECDSA     ≈ 0.5 ms
  RSA-2048 signing            ≈ 6× that
  5,000 reconnects/s × 0.5 ms = 2.5 cores

TIME_WAIT ceiling to one backend
  28,000 ports / 60 s ≈ 470 new connections/s

Pool sizing (Little's law)
  connections needed ≈ requests/s × request latency
  2,000 req/s × 25 ms = 50 connections per host (HTTP/1.1)
  HTTP/2: 50 concurrent streams fit on 1 connection
```

| Number | Value |
|---|---|
| Linux TCP keepalive defaults | 7200 s idle, 75 s interval, 9 probes |
| Linux `TIME_WAIT` | 60 s |
| Linux ephemeral port range | 32768–60999 |
| Linux unacked-data retransmit give-up | ~15 min (`tcp_retries2 = 15`) |
| Browser HTTP/1.1 connections per origin | 6 |
| HTTP/2 max concurrent streams | 100 typical; Go server 250 |
| Go `DefaultTransport` | 2 idle per host, 90 s idle timeout, no client timeout |
| AWS ALB idle timeout | 60 s default (1–4000 s) |
| AWS NLB TCP idle timeout | 350 s default |
| gRPC server keepalive `MinTime` default | 5 min |
| Kubernetes `terminationGracePeriodSeconds` | 30 s |

## 10. Interview Use

Bring this in when:

- the design has mobile clients or a high RTT (handshake cost, HTTP/3),
- a service calls another at high rate (pools, gRPC, load balancing),
- connections stay open (heartbeats, idle timers, half-open detection),
- the interviewer asks about deploys or zero-downtime releases (draining),
- the interviewer asks "REST or gRPC?" or "WebSocket or SSE?".

A short spoken frame:

1. Cost: "A new HTTPS connection costs 2 to 3 round trips, so clients reuse connections from a shared pool."
2. Version: "HTTP/3 at the edge for mobile users, HTTP/2 to the origin."
3. Style: "REST for the public API, gRPC between services, SSE for server push to the browser."
4. Liveness: "Long-lived connections get a heartbeat shorter than the shortest NAT or LB idle timer; client idle is shorter than server idle."
5. Deploys: "Fail readiness, wait for endpoint removal, send `GOAWAY`, finish in-flight requests within the grace period."

| Prompt | What this note supplies |
|---|---|
| API gateway or load balancer | Per-request vs per-connection balancing, idle timer order, draining |
| Mobile app backend | Handshake RTT math, HTTP/3, connection migration |
| Microservice platform | gRPC, deadlines, client-side load balancing, keepalive settings |
| Realtime messaging | Heartbeats and half-open detection under the WebSocket layer |
| Video or file upload | HTTP/2 flow control, client streaming, large request timeouts |

Mistakes that cost points:

- Saying "keepalive" without saying which one.
- Choosing gRPC for a public browser API without naming the proxy it needs.
- Putting gRPC behind an L4 load balancer and assuming calls spread across backends.
- Describing a deploy as "restart the pods" with no drain.

## 11. Quick Reference

```text
handshakes      TCP 1 RTT · TLS 1.3 1 RTT (1.2: 2) · QUIC 1 RTT total · resumed 0–1
HOL blocking    1.1: per connection · 2: per TCP connection · 3: per stream
keepalive       TCP = probe for dead peer · HTTP = reuse socket · app = heartbeat
timer order     client idle < server idle < LB idle ; heartbeat < min(NAT, LB idle)
TIME_WAIT       closer holds 4-tuple 60 s ; port exhaustion on the connecting side
half-open       write succeeds, nothing arrives ; only a heartbeat or deadline detects it
drain           fail readiness → wait → GOAWAY / Connection: close → finish → exit
gRPC on L4 LB   one connection → one backend ; use L7 LB or client-side LB
```

```go
// one per process
var client = &http.Client{
	Timeout: 30 * time.Second,
	Transport: &http.Transport{
		MaxIdleConnsPerHost: 50, MaxConnsPerHost: 100,
		IdleConnTimeout: 60 * time.Second, ResponseHeaderTimeout: 10 * time.Second,
	},
}
// always: io.Copy(io.Discard, resp.Body); resp.Body.Close()
```

Terms:

- 4-tuple: source IP, source port, destination IP, destination port; identifies a TCP connection.
- ALPN: the TLS extension that picks HTTP/1.1, HTTP/2, or another protocol.
- Half-open connection: one side or a middlebox has dropped the connection and the other side does not know.
- `GOAWAY`: the HTTP/2 frame that stops new streams and names the last one the server will finish.
- Head-of-line blocking: an unrelated item waits behind a slow or lost one.
- Connection migration: a QUIC connection continuing after the client's IP or port changes.

## 12. Related Notes

- [Single-Threaded Servers](02-single-threaded-servers.md): how one server process holds many of these connections with an event loop.
- [WebSockets and SSE](03-websockets-and-sse.md): long-lived browser connections, their memory cost, and realtime delivery on top of them.
- [Public-Key Cryptography and Auth](../02-identity-and-access/01-public-key-cryptography-and-auth.md): certificates and the TLS trust model.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): making retries after timeouts safe.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): HTTP caching and CDNs in front of REST.
