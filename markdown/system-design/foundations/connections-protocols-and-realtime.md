# Connections, HTTP Versions, RPC Styles, And Realtime Patterns

> A staff-level, first-principles tutorial. Written in beats. Heavy on diagrams. Heavy on Go.
>
> The promise: by the end you can sit in a system design interview and reason about *every* byte that moves between a client and a server — from the SYN flag through the TLS Finished, through HTTP/2 stream IDs, through gRPC bidirectional channels, through WebSocket heartbeats, through resume tokens that survive a 4G handover.

---

## Journey Map

```text
Part 1  Connection lifecycle    TCP handshake → TLS → keepalive → pooling → draining → half-open
Part 2  HTTP versions           1.1 reuse / HOL → 2 multiplexing / flow control → 3 / QUIC on UDP
Part 3  RPC styles              REST · gRPC unary · gRPC streaming · WebSocket · SSE · long poll
Part 4  Realtime patterns       presence · chat · collaboration · notifications · dashboards
                                fanout · affinity · heartbeat · reconnect · resume · gap recovery
```

Each part stacks on the previous. We will not introduce a concept before the concept it depends on. By Part 4 we are wiring up sticky-session affinity and resume tokens; you will already know why TLS is expensive, why HTTP/2 multiplexing has its own backpressure, and why WebSockets need application-level pings.

A note on Go: the code is not theoretical. It is the code you'd commit. Errors are checked. Contexts propagate. Connections close. Wherever a snippet looks "trivial" it is teaching one production knob — the timeout, the buffer size, the `Set-Cookie`, the `MaxConnsPerHost`.

---

# Part 1 — Connection Lifecycle

## 1.1 The Mental Model: A Connection Is An Agreement, Not A Wire

There is no physical wire. A TCP connection is a *shared piece of memory between two machines* — a four-tuple `(src ip, src port, dst ip, dst port)` plus sequence numbers, window sizes, and a state machine on each end. Nothing in the network "owns" it. A router in the middle has no idea you have a connection; it just forwards packets.

That is the entire mental shift you need. Once you stop imagining a tube of water and start imagining two state machines exchanging packets and timers, every weird production behavior becomes obvious. A NAT box "drops" your connection because *it* threw away its mapping — your endpoints still think it's alive. A load balancer "drains" by refusing new sockets while letting old ones finish their state machines. A keepalive is a packet sent purely to *prove* the four-tuple is still mapped end to end.

Hold that picture. We'll add to it for the next 40 pages.

## 1.2 TCP Three-Way Handshake — What Each Flag Actually Buys You

The handshake exists for one reason: **both sides must agree on a starting sequence number** before they can detect loss, reordering, or duplication. You cannot just start sending bytes; you must first synchronize counters.

![TCP handshake and close](./assets/connections-protocols-and-realtime/01-tcp-handshake.svg)

Three packets, in order:

1. **SYN** — client picks `ISN_c` (initial sequence number, random for security) and sends it. State: `SYN_SENT`.
2. **SYN+ACK** — server picks `ISN_s`, acknowledges `ISN_c + 1`, sends both. State on server: `SYN_RCVD`.
3. **ACK** — client acks `ISN_s + 1`. Both sides go `ESTABLISHED`.

One round trip from the client's perspective; the client *can* piggyback data on the third ACK (TCP Fast Open does exactly this, but it's rarely deployed end-to-end because middleboxes drop it).

**Why this matters for latency math.** Every new TCP connection costs **1 RTT** before a single byte of application data moves. From a US user to an EU server that's ~80 ms gone. Add TLS (next beat) and you're at ~240 ms of pure setup. That's why connection reuse is not a micro-optimization; it's the difference between a snappy and a sluggish service.

**Closing is asymmetric.** TCP close is a four-way dance (`FIN`, `ACK`, `FIN`, `ACK`) because each direction is independently closed — a "half-close" is a legal state. The side that initiates close lands in `TIME_WAIT` for `2 * MSL` (Maximum Segment Lifetime, typically 60–120 s on Linux). `TIME_WAIT` exists so that stray retransmits from the dead connection cannot be confused with a new connection that happens to reuse the same four-tuple. On a busy load balancer that initiates closes, `TIME_WAIT` accumulation is a real ops problem — you run out of ephemeral ports.

### A minimal Go TCP client and server, with deadlines that matter

```go
// server.go
package main

import (
	"io"
	"log"
	"net"
	"time"
)

func main() {
	ln, err := net.Listen("tcp", ":4000")
	if err != nil { log.Fatal(err) }
	defer ln.Close()
	log.Println("listening on :4000")

	for {
		conn, err := ln.Accept()
		if err != nil { log.Println("accept:", err); continue }
		go handle(conn)
	}
}

func handle(c net.Conn) {
	defer c.Close()
	// Bound how long a single client can hold a server goroutine.
	c.SetDeadline(time.Now().Add(30 * time.Second))

	buf := make([]byte, 4096)
	for {
		n, err := c.Read(buf)
		if err != nil {
			if err != io.EOF { log.Println("read:", err) }
			return
		}
		if _, err := c.Write(buf[:n]); err != nil { return }
		c.SetDeadline(time.Now().Add(30 * time.Second)) // sliding deadline
	}
}
```

```go
// client.go
package main

import (
	"log"
	"net"
	"time"
)

func main() {
	d := net.Dialer{Timeout: 5 * time.Second, KeepAlive: 30 * time.Second}
	c, err := d.Dial("tcp", "127.0.0.1:4000")
	if err != nil { log.Fatal(err) }
	defer c.Close()

	c.SetWriteDeadline(time.Now().Add(2 * time.Second))
	if _, err := c.Write([]byte("hello\n")); err != nil { log.Fatal(err) }

	c.SetReadDeadline(time.Now().Add(2 * time.Second))
	buf := make([]byte, 64)
	n, err := c.Read(buf)
	if err != nil { log.Fatal(err) }
	log.Printf("got %q", buf[:n])
}
```

Two production knobs are already on the page. `Dialer.Timeout` bounds the SYN; `KeepAlive` enables OS-level TCP keepalive on the resulting socket (we'll dissect what that *actually* sends in 1.4). The server uses a **sliding deadline** so a stalled client cannot occupy a goroutine forever — every successful read pushes the timeout forward. This is the basic shape of every network server you will ever write in Go.

## 1.3 TLS Handshake — One More RTT, Or Zero If You're Careful

TLS sits on top of TCP. Once the TCP handshake completes, the client and server perform a **second** negotiation that establishes a symmetric encryption key without anyone on the network seeing it.

![TLS 1.2 vs 1.3 handshake](./assets/connections-protocols-and-realtime/02-tls-handshake.svg)

**TLS 1.2** required 2 RTTs of handshake on top of TCP:

1. `ClientHello` → cipher suites, random.
2. `ServerHello` + certificate + `ServerKeyExchange` + `ServerHelloDone`.
3. `ClientKeyExchange` + `ChangeCipherSpec` + `Finished`.
4. `ChangeCipherSpec` + `Finished`. *Now* you can send HTTP.

**TLS 1.3** collapsed this to 1 RTT and made 0-RTT possible on resumption:

1. `ClientHello` carries the client's key share and an early signal of intended cipher.
2. `ServerHello` + EncryptedExtensions + Certificate + CertificateVerify + `Finished`, all encrypted. The client can send its first request *with* its `Finished`.

For resumed sessions, **0-RTT** lets the client send application data in the very first flight using a pre-shared key (PSK) from a prior session. The catch: 0-RTT data is **replayable** by an attacker who captured the original. Use it only for idempotent requests (GETs, never POSTs that mutate).

**The certificate is the slow part of a fresh handshake.** It's a few KB. It may chain to an intermediate that the client must fetch. Signature verification is a CPU hit. This is why **session resumption** (session IDs, then session tickets, then TLS 1.3 PSKs) is universal — it skips the certificate exchange entirely.

### Production knobs you should be able to name

- **Cipher suite selection** — modern stacks prefer AEAD ciphers (`AES-GCM`, `ChaCha20-Poly1305`). The latter is faster on mobile devices that lack AES hardware acceleration.
- **OCSP stapling** — server pre-fetches and embeds the cert's revocation status so the client doesn't have to call out to the CA mid-handshake.
- **ALPN** (Application-Layer Protocol Negotiation) — the TLS handshake also negotiates which application protocol runs over it: `h2`, `http/1.1`, `h3`. This is how a single port (443) serves HTTP/1.1 and HTTP/2 transparently.
- **SNI** (Server Name Indication) — the client tells the server which hostname it wants *before* the server returns a certificate. This is what makes multi-tenant TLS (one IP, many certs) work.

### Go: an `http.Server` with explicit TLS tuning

```go
srv := &http.Server{
	Addr:              ":443",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,
	ReadTimeout:       15 * time.Second,
	WriteTimeout:      30 * time.Second,
	IdleTimeout:       120 * time.Second,
	TLSConfig: &tls.Config{
		MinVersion: tls.VersionTLS13,
		NextProtos: []string{"h2", "http/1.1"},
		CurvePreferences: []tls.CurveID{
			tls.X25519, tls.CurveP256,
		},
	},
}
log.Fatal(srv.ListenAndServeTLS("cert.pem", "key.pem"))
```

`ReadHeaderTimeout` is the most often missed knob — without it, a Slowloris-style client can dribble headers forever. Every public-facing `http.Server` in Go should set it. `IdleTimeout` is the one that governs HTTP keepalive reuse; we'll come back to it.

## 1.4 Keepalive — Two Different Things With The Same Name

This trips up almost everyone. **TCP keepalive** and **HTTP keepalive** are unrelated mechanisms that solve different problems.

**TCP keepalive** is an OS-level probe. After a long idle (default on Linux: 7200 s — two hours!), the kernel sends a 1-byte probe to see if the peer still acks. If not, after a few retries it closes the socket. Useful to detect dead peers (crashed server, vanished NAT mapping). Useless if you want fast detection — defaults are far too slow.

```go
// Enable with TCP_KEEPIDLE / TCP_KEEPINTVL / TCP_KEEPCNT on Linux.
// Go exposes only the on/off + interval at the std-lib level:
d := net.Dialer{KeepAlive: 15 * time.Second}
```

For tighter control you need `syscall.SetsockoptInt` on the raw FD. Production services typically set `KEEPIDLE=30s, KEEPINTVL=10s, KEEPCNT=3` to detect a dead peer in ~60 s.

**HTTP keepalive** is the convention that a TCP connection is *reused* for multiple HTTP requests instead of being closed after each response. In HTTP/1.1 it's the default (`Connection: keep-alive` is implicit; `Connection: close` opts out). It does not send any probe packet — it just means "don't `close()` me when you finish this response."

### Why HTTP keepalive is the single most important latency optimization

Without it, every request pays a fresh TCP+TLS handshake (≥2 RTTs over TLS 1.3, ≥3 over TLS 1.2). With it, after the first request the connection sits warm and the next request lands instantly. A typical mobile RTT is 70–150 ms; on a chatty API a single page load saves seconds.

The server-side knob is `IdleTimeout`. The client-side knob in Go is in the `http.Transport` (see the pool section). Both sides race: whoever's idle timer fires first sends the FIN. If you've ever debugged a flaky API where every Nth request fails with "EOF" or "broken pipe", it is almost certainly **server `IdleTimeout` < client pool idle timeout**, and the server closed the socket the millisecond before the client tried to reuse it.

## 1.5 Idle Timeout — Whose Timer Wins?

Three timers govern an idle HTTP connection:

| Layer | Linux default | Typical production setting | Who closes? |
|---|---|---|---|
| TCP keepalive (kernel) | 2 h | 30–60 s | Either side |
| HTTP server `IdleTimeout` | none | 60–120 s | Server |
| HTTP client pool idle | 90 s (Go default) | 60–90 s | Client |
| NAT / load balancer | varies | 60–350 s | Middlebox (silent!) |

**Rule:** client idle < server idle, by a comfortable margin (e.g., 60 s vs 120 s). The client should be the one tearing connections down because *the client knows whether it intends to reuse them*. If the server closes first, the client's next request will race the FIN.

**Rule:** all of the above must be shorter than any NAT idle timeout in the path. Otherwise the NAT silently drops the mapping and you get a half-open connection (next beat).

## 1.6 The Half-Open Connection — The Silent Killer

A **half-open** connection is one where one end thinks the connection is alive and the other does not. Causes:

- The peer crashed without sending FIN/RST.
- A NAT or load balancer in the middle dropped its mapping while idle.
- The mobile client moved from Wi-Fi to LTE — the four-tuple is now meaningless because the source IP changed (without QUIC's connection ID, the connection is gone).

The local end has no way to *know* until it tries to send and gets nothing back. TCP keepalive can detect this eventually, but for an interactive service "eventually" is too slow. Real systems layer an **application-level heartbeat** on top.

![Connection state machine](./assets/connections-protocols-and-realtime/03-connection-state-machine.svg)

For HTTP this is usually invisible — the request itself is the heartbeat, and a failed retry on a fresh connection covers it. For long-lived sockets (WebSocket, gRPC streaming) it is non-negotiable: send a ping every 20–30 s, close if you don't see a pong within a few seconds. We will see exact code in Part 4.

## 1.7 Connection Pooling — Reuse, Or Pay The Handshake Tax

A **connection pool** is the client-side cache of established (TCP+TLS+HTTP) connections, keyed by `(scheme, host, port)`. The pool's purpose is to amortize the handshake cost across many requests.

![Connection pool and draining](./assets/connections-protocols-and-realtime/09-connection-pool-and-draining.svg)

Go's `http.Transport` is the canonical implementation. The default `http.DefaultClient` uses `DefaultTransport`, which is fine for hobby code and lethal for production. Three reasons:

1. **`MaxIdleConnsPerHost = 2`**. If you call one backend heavily, every third request opens a new connection.
2. **No per-host max in flight**. Burst of 10 000 requests → 10 000 sockets to the same host. You will exhaust file descriptors.
3. **No `Timeout` on the client**. A hung server hangs your goroutine forever.

The shape of a production-grade Transport:

```go
var sharedTransport = &http.Transport{
	Proxy: http.ProxyFromEnvironment,
	DialContext: (&net.Dialer{
		Timeout:   5 * time.Second,
		KeepAlive: 30 * time.Second,
	}).DialContext,
	ForceAttemptHTTP2:     true,
	MaxIdleConns:          200,
	MaxIdleConnsPerHost:   50,
	MaxConnsPerHost:       100,
	IdleConnTimeout:       60 * time.Second, // less than server IdleTimeout
	TLSHandshakeTimeout:   5 * time.Second,
	ExpectContinueTimeout: 1 * time.Second,
	ResponseHeaderTimeout: 10 * time.Second,
}

var sharedClient = &http.Client{
	Transport: sharedTransport,
	Timeout:   30 * time.Second, // total deadline, including body read
}
```

**One transport per process, shared.** Allocating a new `http.Client` per request defeats the pool. This is the single most common Go performance bug in real services.

**The pool is per host.** That includes scheme: `http://api` and `https://api` are separate pools. So is `api.example.com` vs the IP it resolves to.

**`MaxConnsPerHost` is the safety valve.** When exceeded, callers block in `Transport.RoundTrip` until a slot frees. Without it, you DoS the backend. With it, you exert backpressure into your own server.

### What about HTTP/2? Doesn't it use one connection?

Yes — that's the point of multiplexing (Part 2). With HTTP/2 to a single host you typically need **one** connection. `MaxConnsPerHost` is then a cap on a non-issue, but `MaxConcurrentStreams` (negotiated per direction) is the new ceiling. Go's transport handles this transparently; you mostly don't tune it.

## 1.8 Connection Draining — Graceful Shutdown Done Right

A node has to shut down. There are in-flight requests on long-lived connections. What do you do?

The wrong answer is `os.Exit(0)`. The right answer is a **drain**:

1. **Stop accepting new connections.** Close the listener, or — better in front of a load balancer — flip a health check to "unhealthy" so the LB stops sending you new clients while you keep serving in-flight work.
2. **Tell existing keepalive connections to go away after their current request.** In HTTP/1.1, set `Connection: close` on the response. In HTTP/2, send a `GOAWAY` frame with the highest stream ID you'll process.
3. **Wait for in-flight requests to finish**, bounded by a deadline.
4. **Force-close** anything still hanging when the deadline expires.

Go's `http.Server.Shutdown` implements steps 1–3. It does **not** kill in-flight requests; you need a context deadline for that:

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
	log.Println("draining...")

	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	if err := srv.Shutdown(ctx); err != nil {
		log.Printf("forced shutdown: %v", err)
	}
}
```

For the load balancer pattern, add a `/livez` and `/readyz` split:

```go
var ready atomic.Bool

mux.HandleFunc("/livez", func(w http.ResponseWriter, r *http.Request) {
	w.WriteHeader(http.StatusOK)
})
mux.HandleFunc("/readyz", func(w http.ResponseWriter, r *http.Request) {
	if !ready.Load() { w.WriteHeader(503); return }
	w.WriteHeader(200)
})
ready.Store(true)

// on shutdown:
ready.Store(false) // LB drains us
time.Sleep(5 * time.Second) // wait for LB to notice
srv.Shutdown(ctx)
```

The `time.Sleep` looks ugly but is real — a Kubernetes `readinessProbe` typically checks every 5–10 s, so you must pause long enough for the next probe cycle to mark you out of rotation before you start refusing requests. This is the **drain delay** and it must be tuned to the LB.

---

# Part 2 — HTTP Versions

The HTTP protocol has been rewritten three times for one underlying reason: **to put more concurrent requests on fewer connections**. Each version chips away at a different head-of-line blocker.

![HTTP versions and head-of-line blocking](./assets/connections-protocols-and-realtime/05-http-versions-hol.svg)

## 2.1 HTTP/1.1 — Reuse, But One Request At A Time

HTTP/1.0 opened a fresh TCP connection per request. HTTP/1.1 added **persistent connections** (keepalive is the default) and **pipelining** — you can send request 2 without waiting for response 1.

Pipelining sounds great. In practice nobody uses it, because of **head-of-line blocking**: responses must come back *in order*. If response 1 is slow, response 2 sits on the server's send buffer waiting. Browsers gave up on pipelining around 2014. The workaround was **six parallel connections per origin**, the de facto browser default for years.

So in HTTP/1.1, on one connection: one outstanding request at a time. To get parallelism, open more connections. To avoid the handshake tax, keep them warm.

### Go: HTTP/1.1 client/server, with the right knobs

```go
// server.go
mux := http.NewServeMux()
mux.HandleFunc("/hello", func(w http.ResponseWriter, r *http.Request) {
	fmt.Fprintln(w, "hello")
})
srv := &http.Server{
	Addr:              ":8080",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,
	IdleTimeout:       120 * time.Second,
}
log.Fatal(srv.ListenAndServe())
```

```go
// client.go — reuses one connection across many requests
client := &http.Client{
	Transport: &http.Transport{
		MaxIdleConnsPerHost: 32,
		IdleConnTimeout:     90 * time.Second,
	},
	Timeout: 5 * time.Second,
}
for i := 0; i < 1000; i++ {
	resp, err := client.Get("http://localhost:8080/hello")
	if err != nil { log.Fatal(err) }
	io.Copy(io.Discard, resp.Body) // must drain body to return conn to pool
	resp.Body.Close()
}
```

**You must drain the body or the connection is not returned to the pool.** This is the second most common Go HTTP bug after forgetting to share the transport. `io.Copy(io.Discard, resp.Body)` then `resp.Body.Close()`. If you don't read the body, Go can't tell where the next response starts.

## 2.2 HTTP/2 — Multiplexing And Flow Control

HTTP/2 fixed head-of-line at the HTTP layer with **streams**. One TCP connection carries many concurrent streams; each stream is an independent request/response. Frames from different streams are interleaved on the wire.

Key concepts to be able to draw on a whiteboard:

- **Frame**: the unit of transmission. Has a 9-byte header (length, type, flags, stream id) and a payload.
- **Stream**: a virtual channel identified by an odd or even stream ID (odd = client-initiated, even = server-initiated for push).
- **HPACK**: header compression. Maintains a dynamic table on both sides; common header names and values become 1-byte references. This is why HTTP/2 cuts header overhead dramatically.
- **Flow control**: per-stream and per-connection windows. The receiver advertises how many bytes it's willing to buffer; the sender must not exceed that window. This is how HTTP/2 prevents one giant stream from monopolizing the connection or starving the receiver.
- **`SETTINGS_MAX_CONCURRENT_STREAMS`**: each side advertises a cap. Common default is 100. Go's server defaults to 250.

**Head-of-line blocking still exists — at the TCP layer.** Because HTTP/2 multiplexes onto one TCP connection, a single lost packet pauses *all* streams until TCP retransmits and reorders. On a clean wire this is invisible; on lossy mobile networks it can be worse than HTTP/1.1's six connections, because HTTP/1.1 only loses one stream per drop. This is the entire motivation for HTTP/3.

### Go: HTTP/2 is on by default — but verify

`http.Server` with TLS auto-negotiates HTTP/2 if ALPN advertises `h2`. The standard library's `http.Transport` does too. Confirm by checking `resp.Proto`:

```go
resp, _ := client.Get("https://example.com/")
log.Println(resp.Proto) // "HTTP/2.0" if negotiated
```

For plaintext HTTP/2 (`h2c`, used inside a service mesh where the sidecar handles TLS), you need `golang.org/x/net/http2/h2c`:

```go
h2s := &http2.Server{}
srv := &http.Server{
	Addr:    ":8080",
	Handler: h2c.NewHandler(mux, h2s),
}
```

For tuning flow-control windows on hot paths:

```go
http2.ConfigureServer(srv, &http2.Server{
	MaxConcurrentStreams: 500,
	MaxReadFrameSize:     1 << 20, // 1 MiB frames
})
```

## 2.3 HTTP/3 / QUIC — Moving To UDP To Beat TCP

QUIC is HTTP/2's idea — multiplexed streams with flow control — rebuilt on UDP so that **a lost packet only stalls its own stream**, not all of them. It also folds TLS 1.3 directly into the transport: the connection setup and the cryptographic handshake are the same round trip. Resumption is 0-RTT.

What you should be able to claim about QUIC in an interview:

- **Stream-level loss recovery.** Each QUIC stream has its own sequence numbers. A drop on stream 3 does not block stream 5.
- **Connection ID** decouples the connection from the four-tuple. When a mobile client switches from Wi-Fi to LTE, its IP changes — TCP would die, QUIC migrates seamlessly because the connection is identified by an opaque ID inside the QUIC header.
- **1-RTT handshake by default; 0-RTT on resumption.** Same caveat as TLS 1.3 — 0-RTT data is replayable.
- **Encryption is mandatory.** There is no plaintext QUIC. Even the transport headers (sequence numbers, ACK frames) are mostly encrypted, which prevents middleboxes from ossifying the protocol the way they did to TCP.
- **User-space implementation.** QUIC lives in the application, not the kernel. This is why iteration has been so fast — no waiting for kernel rollouts — but also why CPU costs are higher than TCP (more context switches, less hardware offload).

**When QUIC matters most:** mobile networks with high packet loss and frequent handovers. Video streaming, real-time games, large-file uploads from phones. Google reported double-digit-percent latency improvements on YouTube long-tail.

**When QUIC matters least:** datacenter east-west traffic on reliable networks where TCP is already near-optimal and kernel TCP is faster than user-space QUIC.

### Go: HTTP/3 with `quic-go`

The standard library does not yet support HTTP/3. The community library is `github.com/quic-go/quic-go/http3`:

```go
import "github.com/quic-go/quic-go/http3"

srv := &http3.Server{
	Addr:    ":443",
	Handler: mux,
}
log.Fatal(srv.ListenAndServeTLS("cert.pem", "key.pem"))
```

```go
client := &http.Client{
	Transport: &http3.RoundTripper{},
}
resp, err := client.Get("https://example.com/")
```

For production today: terminate HTTP/3 at the edge (CloudFront, Cloudflare, Envoy) and let the origin speak HTTP/2. That captures the mobile-side wins without taking on the maturity risk in your own code.

## 2.4 Side-By-Side Comparison

| | HTTP/1.1 | HTTP/2 | HTTP/3 |
|---|---|---|---|
| Transport | TCP | TCP | UDP (QUIC) |
| Multiplexing | No (1 req/conn) | Yes, streams | Yes, streams |
| Header compression | None | HPACK | QPACK |
| Encryption | Optional (TLS) | Effectively required | Mandatory |
| HOL blocking | At HTTP layer | At TCP layer | Per-stream only |
| Handshake | TCP + TLS = 2–3 RTT | Same | 1 RTT (0 on resume) |
| Connection migration | No | No | Yes (connection ID) |
| Server push | No | Yes (mostly deprecated) | Yes |
| Where it shines | Simple, debuggable | Datacenter, multi-asset pages | Mobile, lossy networks |

---

# Part 3 — RPC Styles

A reminder of what the layers buy you: TCP + TLS + HTTP/2 give us a multiplexed, encrypted, ordered byte channel between two endpoints. **RPC styles are conventions about how to use that channel.** Each one is right for a different *shape* of interaction.

![RPC styles compared](./assets/connections-protocols-and-realtime/06-rpc-styles-shapes.svg)

## 3.1 REST — The Default, And Why It Stays The Default

REST is HTTP used as REST intended: resources at URLs, verbs are methods, state is in representations. No special protocol — just HTTP. That's the entire point.

When REST is right:
- **Public APIs** consumed by unknown clients. Anyone with `curl` can poke it.
- **CRUD-shaped** domains: things have IDs, you create/read/update/delete them.
- **Cacheable reads**. HTTP caching (`Cache-Control`, `ETag`, `Vary`) is mature and works through every proxy.
- **Resource discoverability** matters (HATEOAS, sitemap-like APIs).

When REST is wrong:
- **High-frequency internal RPC** between services. The overhead of JSON parsing and verbose HTTP semantics adds up. gRPC will be 5–10× faster and 5× smaller on the wire.
- **Streaming**. You can hack streams onto REST (chunked transfer encoding, SSE), but a protocol designed for streams is cleaner.

```go
// A boring REST handler in idiomatic Go.
mux.HandleFunc("GET /v1/orders/{id}", func(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	order, err := db.GetOrder(r.Context(), id)
	if errors.Is(err, sql.ErrNoRows) {
		http.Error(w, "not found", 404); return
	}
	if err != nil { http.Error(w, "internal", 500); return }
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "private, max-age=10")
	json.NewEncoder(w).Encode(order)
})
```

That handler ships. The `Cache-Control` header lets a CDN or a client cache the response for 10 seconds. The `ETag` header (omitted for brevity) lets the client send `If-None-Match` and get a 304 with no body. This is the kind of leverage REST gives you for free.

## 3.2 gRPC Unary — Typed, Binary, Multiplexed

gRPC is a framework that runs over HTTP/2 and uses **Protocol Buffers** as the IDL and wire format. A unary call is request → response, just like REST, but with three properties REST does not give you:

- **Schema-first.** The `.proto` file defines messages and services. Generated stubs in any language. Breakage is a compile error.
- **Binary, compressed.** A typical gRPC payload is 30–50% the size of equivalent JSON, and parses 5–10× faster.
- **Multiplexed for free.** Because gRPC speaks HTTP/2, hundreds of concurrent calls share one connection. No client-side connection management.

```proto
syntax = "proto3";
package shop.v1;

service Catalog {
  rpc GetItem (GetItemRequest) returns (Item);
}

message GetItemRequest { string id = 1; }
message Item { string id = 1; string name = 2; int64 price_cents = 3; }
```

```go
// server
type catalog struct{ pb.UnimplementedCatalogServer }

func (c *catalog) GetItem(ctx context.Context, in *pb.GetItemRequest) (*pb.Item, error) {
	it, err := db.GetItem(ctx, in.Id)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, status.Error(codes.NotFound, "item not found")
	}
	if err != nil { return nil, status.Error(codes.Internal, "db") }
	return &pb.Item{Id: it.ID, Name: it.Name, PriceCents: it.PriceCents}, nil
}

func main() {
	ln, _ := net.Listen("tcp", ":50051")
	s := grpc.NewServer(
		grpc.KeepaliveParams(keepalive.ServerParameters{
			Time:    30 * time.Second,
			Timeout: 10 * time.Second,
		}),
	)
	pb.RegisterCatalogServer(s, &catalog{})
	log.Fatal(s.Serve(ln))
}
```

```go
// client
conn, err := grpc.NewClient("localhost:50051",
	grpc.WithTransportCredentials(insecure.NewCredentials()),
	grpc.WithKeepaliveParams(keepalive.ClientParameters{
		Time:                20 * time.Second,
		Timeout:             5 * time.Second,
		PermitWithoutStream: true,
	}),
)
if err != nil { log.Fatal(err) }
defer conn.Close()

client := pb.NewCatalogClient(conn)
ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
defer cancel()
item, err := client.GetItem(ctx, &pb.GetItemRequest{Id: "abc"})
```

Two production knobs are visible. **gRPC keepalive** is an HTTP/2 ping every `Time` seconds; if no pong inside `Timeout`, the connection is dropped. This is gRPC's answer to half-open detection — without it, a long-idle gRPC connection through a NAT silently breaks. Tune it to be shorter than your shortest middlebox idle timeout.

## 3.3 gRPC Streaming — Server, Client, And Bidirectional

gRPC exposes three streaming shapes:

- **Server streaming**: client sends one request, server sends N responses on the same stream. Use for: large result sets, progress events, log tailing.
- **Client streaming**: client sends N messages, server sends one response. Use for: chunked uploads, batched writes that need a single ack.
- **Bidirectional**: both sides send asynchronously on the same stream. Use for: chat, collaboration, telemetry with backpressure.

```proto
service Telemetry {
  rpc Tail(TailRequest) returns (stream Event);              // server stream
  rpc Upload(stream Chunk) returns (UploadAck);              // client stream
  rpc Chat(stream Message) returns (stream Message);         // bidi
}
```

```go
// Server streaming: tail a feed.
func (s *telemetry) Tail(req *pb.TailRequest, srv pb.Telemetry_TailServer) error {
	ch, cancel := bus.Subscribe(req.Topic)
	defer cancel()
	for {
		select {
		case <-srv.Context().Done():
			return srv.Context().Err()
		case ev := <-ch:
			if err := srv.Send(&pb.Event{Body: ev}); err != nil {
				return err // client gone
			}
		}
	}
}
```

```go
// Client streaming: aggregate then ack.
func (s *telemetry) Upload(srv pb.Telemetry_UploadServer) error {
	var total int64
	for {
		c, err := srv.Recv()
		if err == io.EOF {
			return srv.SendAndClose(&pb.UploadAck{Bytes: total})
		}
		if err != nil { return err }
		total += int64(len(c.Data))
	}
}
```

```go
// Bidi: chat — interleave sends and receives in two goroutines.
func chat(client pb.TelemetryClient) error {
	stream, err := client.Chat(context.Background())
	if err != nil { return err }
	done := make(chan error, 1)
	go func() {
		for {
			msg, err := stream.Recv()
			if err != nil { done <- err; return }
			fmt.Println("<-", msg.Body)
		}
	}()
	for line := range readUserInput() {
		if err := stream.Send(&pb.Message{Body: line}); err != nil { return err }
	}
	stream.CloseSend()
	return <-done
}
```

**Backpressure on a stream is real and silent.** `Send` blocks when the per-stream HTTP/2 flow-control window is exhausted. If you call `Send` faster than the peer drains, your goroutine parks. This is correct behavior — it's the whole point of flow control — but it surprises people who expect a fire-and-forget. Wrap `Send` in a `select` with `srv.Context().Done()` so a dead client unblocks you.

## 3.4 WebSocket — A Long-Lived Bidirectional Pipe

A WebSocket starts as an HTTP/1.1 request with `Upgrade: websocket`. After the server agrees, the same TCP socket is reused as a framed bidirectional message channel — both sides can send at any time without an HTTP round-trip per message.

Why use WebSocket instead of gRPC bidi?

- **Browsers.** Browsers do not speak gRPC over HTTP/2 with bidirectional streams (gRPC-Web is unary + server stream only). For a web client, WebSocket is the path of least resistance.
- **No schema overhead.** You can send JSON, MessagePack, plain text, or anything else. Easy to iterate.
- **Easy to terminate at a proxy.** Any HTTP-aware LB (nginx, HAProxy, ALB) speaks WebSocket.

When NOT to use WebSocket:

- One-way server-to-client. **SSE** (next beat) is simpler.
- Server-to-server inside a datacenter. gRPC bidi is faster and typed.

```go
// Server using nhooyr/websocket (simpler API than gorilla).
import "github.com/coder/websocket" // formerly nhooyr.io/websocket

http.HandleFunc("/ws", func(w http.ResponseWriter, r *http.Request) {
	conn, err := websocket.Accept(w, r, &websocket.AcceptOptions{
		OriginPatterns: []string{"app.example.com"},
	})
	if err != nil { return }
	defer conn.CloseNow()

	ctx, cancel := context.WithTimeout(r.Context(), 10*time.Minute)
	defer cancel()

	go pinger(ctx, conn)

	for {
		typ, data, err := conn.Read(ctx)
		if err != nil { return }
		// echo
		if err := conn.Write(ctx, typ, data); err != nil { return }
	}
})

func pinger(ctx context.Context, c *websocket.Conn) {
	t := time.NewTicker(20 * time.Second)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done(): return
		case <-t.C:
			pingCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
			err := c.Ping(pingCtx)
			cancel()
			if err != nil { c.Close(websocket.StatusPolicyViolation, "ping timeout"); return }
		}
	}
}
```

**The pinger is mandatory.** Without it, a half-open WebSocket (NAT dropped the mapping, client wandered into a tunnel) sits forever. The ping forces a round-trip; a missing pong is your "client is gone" signal.

## 3.5 Server-Sent Events — The Forgotten One-Way Channel

SSE is the simplest possible streaming protocol: an HTTP GET that never closes, with a response body of `data: ...\n\n` events. The browser exposes it as `new EventSource('/stream')`. Built-in reconnect with `Last-Event-ID` resume. No frames, no upgrade, no special LB handling. It only goes server → client.

```go
http.HandleFunc("/stream", func(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	flusher, ok := w.(http.Flusher)
	if !ok { http.Error(w, "no flusher", 500); return }

	lastID, _ := strconv.ParseInt(r.Header.Get("Last-Event-ID"), 10, 64)
	ch := events.SubscribeAfter(lastID)
	defer events.Unsubscribe(ch)

	for {
		select {
		case <-r.Context().Done(): return
		case ev := <-ch:
			fmt.Fprintf(w, "id: %d\nevent: %s\ndata: %s\n\n", ev.ID, ev.Type, ev.JSON)
			flusher.Flush()
		}
	}
})
```

**`Last-Event-ID` is built into the protocol.** When the browser reconnects (which it will, automatically, with backoff), it sends the last ID it saw. You resume from there. This is the simplest **resume token** you will see in this tutorial and it cost you 3 lines of code.

When to use SSE over WebSocket:

| | SSE | WebSocket |
|---|---|---|
| Direction | server → client only | bidirectional |
| Reconnect | built into browser | DIY |
| Resume | built in | DIY |
| Goes through proxies | yes (it's just HTTP) | usually but check |
| Binary | text only (base64 if needed) | yes |
| Browser support | universal | universal |

Notifications, log streams, dashboards: **prefer SSE**. Chat, collaboration: WebSocket.

## 3.6 Long Polling — The Fallback That Still Ships

Long polling is REST: client makes a request, server **holds it open** until there is something to say (or a timeout, e.g. 25 s), then responds. Client immediately reopens.

```go
http.HandleFunc("/poll", func(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 25*time.Second)
	defer cancel()

	since, _ := strconv.ParseInt(r.URL.Query().Get("since"), 10, 64)
	ch := events.SubscribeAfter(since)
	defer events.Unsubscribe(ch)

	select {
	case <-ctx.Done():
		w.WriteHeader(http.StatusNoContent) // 204, client repolls
	case ev := <-ch:
		json.NewEncoder(w).Encode(ev)
	}
})
```

Why it still exists in 2026:

- Corporate proxies that strip `Upgrade` headers.
- Older mobile networks where SSE/WebSocket are unreliable.
- Smart-TV and embedded clients with poor HTTP/2 support.

It is the **universal fallback**. Build your client to try WebSocket → SSE → long poll. Slack, Facebook Messenger, and most chat platforms still have a long-poll path that 0.1% of traffic uses in 2026.

## 3.7 Decision Matrix — Picking The Right Shape

| Interaction shape | Pick |
|---|---|
| Public, cacheable read | REST |
| Internal service-to-service RPC | gRPC unary |
| One request, many responses (server tail) | gRPC server stream, or SSE for browsers |
| Many requests, one response (batched upload) | gRPC client stream, or chunked POST |
| Two-way conversation, server-to-server | gRPC bidi |
| Two-way conversation, browser ↔ server | WebSocket |
| Notification firehose to browsers | SSE |
| Anywhere weird proxies live | Long polling fallback |

The mistake to avoid: **picking the most exotic shape "in case we need it later"**. WebSocket-for-everything looks slick in a demo and turns into an ops nightmare — every load balancer, every health check, every retry policy has to understand long-lived sockets. REST until you have a concrete reason; gRPC for internal; streaming only when the data shape demands it.

---

# Part 4 — Realtime Patterns

Now we stack everything. Realtime systems are built on top of long-lived connections (WebSocket, SSE, gRPC streaming) plus a backend that has to route messages from any producer to any subscriber, survive node failures, and recover gaps when clients disconnect.

Five patterns recur. They share the same primitives.

## 4.1 The Shared Primitives — Five Things Every Realtime System Has

Before any specific pattern, here is the cast of characters:

1. **Fanout** — one event needs to reach N subscribers. The backend must know who to push to.
2. **Connection affinity** — once a client is connected to node X, where do you put the routing state so that an event for that client reaches node X?
3. **Heartbeat** — application-level ping/pong on the long-lived connection. Detects half-open. Required.
4. **Reconnect** — when the connection dies, the client must reopen — with backoff, with jitter, with a session token so the server can re-authenticate it.
5. **Resume token + delivery gap recovery** — when the client reconnects, it tells the server the last event ID it saw; the server replays everything since.

![Realtime fanout architecture](./assets/connections-protocols-and-realtime/07-realtime-fanout.svg)

Once you can draw these five on a whiteboard you can design any realtime feature. The patterns differ only in *what* the events are and *how* the fanout works.

## 4.2 Fanout — Three Architectures

The hard question of any realtime system is: **a user emits an event; which servers does it need to reach?**

**Architecture A: Direct push.** Edge servers (the ones holding the WebSockets) talk to each other directly. Works for tens of edge nodes. Falls over at hundreds because of N² mesh complexity.

**Architecture B: Pub/sub bus.** All edge nodes subscribe to a message bus (Redis, NATS, Kafka). When an event happens, publish to the bus; every interested edge node receives it and pushes to its local clients. This is the dominant design. Slack, Discord, Pusher all use a variant.

**Architecture C: Routing layer.** A separate service maintains "user → edge node" mapping. Events are sent to the routing service which forwards to exactly the right edges. More efficient than broadcast, more complex than pub/sub. Used when fanout is huge (Twitter timeline) or message volume is huge (high-frequency trading dashboards).

For 95% of systems, **B** is the right choice. Here is the sketch in Go using Redis pub/sub:

```go
// Edge node: holds WebSockets, subscribes to Redis channels for its users' rooms.
type Edge struct {
	rdb     *redis.Client
	clients sync.Map // userID -> *websocket.Conn
}

func (e *Edge) Attach(userID string, c *websocket.Conn) {
	e.clients.Store(userID, c)
	go e.pumpFromRedis(userID, c)
}

func (e *Edge) pumpFromRedis(userID string, c *websocket.Conn) {
	sub := e.rdb.Subscribe(context.Background(), "user:"+userID)
	defer sub.Close()
	ch := sub.Channel()
	for msg := range ch {
		c.Write(context.Background(), websocket.MessageText, []byte(msg.Payload))
	}
}

// Anywhere: emit an event to a user.
func Publish(rdb *redis.Client, userID, body string) error {
	return rdb.Publish(context.Background(), "user:"+userID, body).Err()
}
```

This is the heart of every "send a message to a user no matter which server they're on" system. The bus does the cross-node routing for you. You scale by adding edge nodes — Redis takes the fan-in.

**Watch out:** Redis pub/sub is **at-most-once**. A subscriber that disconnects mid-publish loses the message. For at-least-once you need Redis Streams, Kafka, or a persistent queue per user. We come back to this in 4.6 (resume tokens).

## 4.3 Connection Affinity — Sticky Sessions, And Why

When a client connects to edge node X over a long-lived socket, that socket lives on node X for as long as it lives. If the next event for that user goes to node Y, node Y has no socket to deliver it on. Either:

- **The bus tells everyone**, and only X reacts because only X has the subscription. (Pub/sub model.)
- **A router knows the user is on X**, and routes to X. (Routing model.)

In both cases, *new* connections from the same user should preferably land on the same edge node — for caching, for reconnect locality, for stateful protocols. This is **affinity**.

Common implementations:

1. **Cookie-based** — LB sets a cookie on first connect, routes subsequent connections from the same cookie to the same backend. Easy, works in browsers.
2. **Hash on source IP** — LB hashes client IP to pick a backend. Breaks when the client's IP changes (mobile handover, corporate proxy).
3. **Consistent hashing on user ID** — application-aware. Client gets a token or a hint that maps to a node. Survives LB restarts; rebalances minimally when nodes are added.
4. **Sharded by user ID at the routing layer** — the routing service knows which node owns which user. Most flexible, most code.

For a chat product with millions of users, the typical layout: behind an L7 LB, sticky by a `sid` cookie that maps to a backend through consistent hashing. New users get assigned to the least-loaded shard via a placement service.

### Why affinity matters even if your bus does broadcast

Without affinity, a user's typing-indicator events on the chat they have open right now must round-trip the bus every keystroke. With affinity and *local optimization* — typing indicators only fanned out to clients on the same node, others delivered via bus — you save the bus 90% of its load.

## 4.4 Heartbeat — At Three Layers, All The Time

We've now seen heartbeats three times. Here is the full picture:

| Layer | Mechanism | Period | Detects |
|---|---|---|---|
| TCP | kernel keepalive | minutes | dead peer, eventually |
| HTTP/2 | `PING` frame | tens of seconds | half-open at transport |
| Application | WebSocket ping / gRPC keepalive / your own | 10–30 s | half-open in middle, app deadlock |

**The application heartbeat is the only one fast enough for an interactive product.** Build it into the client and server from day one. Pattern:

```go
// Generic heartbeat for any duplex stream.
func heartbeat(ctx context.Context, send func() error, period, timeout time.Duration) {
	t := time.NewTicker(period)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done(): return
		case <-t.C:
			c, cancel := context.WithTimeout(ctx, timeout)
			err := send() // a PING-like message; peer must echo
			cancel()
			_ = c
			if err != nil { return }
		}
	}
}
```

In production, also instrument **pong latency** as a metric. A creeping pong latency precedes a connection failure by minutes — it's your earliest signal of a sick path.

## 4.5 Reconnect — Backoff, Jitter, And A Session Token

Connections die. The client must reopen, and it must do so politely — a thundering herd of reconnects after a deploy can knock the cluster over.

The standard pattern is **exponential backoff with jitter**:

```go
func reconnect(ctx context.Context, dial func(ctx context.Context) error) error {
	base := 500 * time.Millisecond
	max := 30 * time.Second
	attempt := 0
	for {
		err := dial(ctx)
		if err == nil { return nil }
		attempt++
		backoff := base * (1 << min(attempt, 6)) // capped doubling
		if backoff > max { backoff = max }
		// "Full jitter": uniform in [0, backoff]
		wait := time.Duration(rand.Int63n(int64(backoff)))
		select {
		case <-ctx.Done(): return ctx.Err()
		case <-time.After(wait):
		}
	}
}
```

Three rules:

1. **Always jitter.** Synchronized retries cause synchronized outages. "Full jitter" (uniform in `[0, backoff]`) is empirically best.
2. **Cap the maximum.** A client that's been disconnected for an hour should retry every 30 s, not every 4 h.
3. **Reset on success.** After a successful connect that survives, say, 60 s, reset `attempt = 0`. Otherwise a flapping connection ramps up forever.

The **session token** is what makes reconnect cheap. On first connect, the server issues a token bound to the user's session + a server-side cursor. On reconnect, the client presents the token; the server skips re-auth and resumes the stream from the cursor. Format is up to you — usually a signed string with `{user_id, session_id, expires_at}`.

## 4.6 Resume Token + Delivery Gap Recovery

The client was offline. Messages came in. Now it's back. **What did it miss?**

![Resume token and gap recovery](./assets/connections-protocols-and-realtime/08-resume-and-gap-recovery.svg)

Mechanism: every event has a monotonically increasing ID. The client persists the last ID it acknowledged (in localStorage, in app state, on disk). On reconnect, it sends `Last-Event-ID: 12345`. The server's job: replay every event with `id > 12345` for the channels this user is subscribed to, then resume the live stream.

This requires the server to **retain events** for at least the longest expected disconnect. Three storage shapes:

- **Per-user inbox** — a list of pending events, drained on delivery. Cheap, but doesn't support multiple devices well unless each device has its own cursor.
- **Per-channel log** — events appended to a channel's log; each subscriber tracks its position. Scales beautifully. Implemented natively by Kafka topics, Redis Streams, NATS JetStream.
- **Hybrid** — global event log + per-user cursors. Discord and Slack use variants of this.

In Go, with Redis Streams (the simplest production-grade choice):

```go
// Producer: append an event to a channel's stream.
func emit(rdb *redis.Client, channel string, body []byte) (string, error) {
	id, err := rdb.XAdd(ctx, &redis.XAddArgs{
		Stream: "chan:" + channel,
		Values: map[string]any{"body": body},
		MaxLen: 10000, // keep last 10k events
		Approx: true,
	}).Result()
	return id, err
}

// Consumer: replay from the client's last seen ID, then live-tail.
func consume(rdb *redis.Client, channel, lastID string, out func(id string, body []byte)) error {
	if lastID == "" { lastID = "0" }
	for {
		res, err := rdb.XRead(ctx, &redis.XReadArgs{
			Streams: []string{"chan:" + channel, lastID},
			Block:   30 * time.Second,
			Count:   100,
		}).Result()
		if err == redis.Nil { continue }
		if err != nil { return err }
		for _, s := range res {
			for _, m := range s.Messages {
				out(m.ID, []byte(m.Values["body"].(string)))
				lastID = m.ID
			}
		}
	}
}
```

`XRead` with `Block` is a long-lived call that returns when new messages arrive — same idea as long polling, but inside the system. The combination of **trimmed stream** (`MaxLen`) and **client cursor** gives you bounded storage with up-to-`MaxLen` worth of gap recovery.

### Gap recovery when the gap is bigger than retention

The client was offline for a week. Your stream only retains 10 000 events. The cursor is invalid. What do you do?

- **Detect it.** The server returns an error (`cursor too old`) when the requested ID is older than the stream's trim point.
- **Fall back to snapshot.** Send the client the current state (e.g., the latest 50 messages in the channel) and a fresh cursor. The client treats this as a "restart" — same idea as Kafka consumer `earliest` vs `latest`.
- **Notify the user.** "You missed N messages, scroll up to load more." Pagination over the historical store, not the live stream.

This snapshot-plus-stream pattern is everywhere: collaborative editors load the document state then subscribe to ops, dashboards load the chart then subscribe to ticks, chat loads the last page then subscribes to new messages.

## 4.7 Pattern: Presence

**Problem:** show who's online. Show typing indicators. Show "last seen 2 minutes ago."

**Shape:** every connected client emits a heartbeat (or you reuse the WebSocket ping). The server records "user X is online on node Y until time T." When T passes without renewal, user is offline.

```go
// Pseudocode for presence using Redis with TTL.
func markOnline(rdb *redis.Client, userID, edgeID string) {
	key := "presence:" + userID
	rdb.Set(ctx, key, edgeID, 45*time.Second) // expires if not renewed
}

// Renew on every ping (every 20s with 45s TTL gives 2x safety margin).
func renew(rdb *redis.Client, userID string) { rdb.Expire(ctx, "presence:"+userID, 45*time.Second) }

// Query: who in this group is online?
func onlineIn(rdb *redis.Client, userIDs []string) []string {
	keys := make([]string, len(userIDs))
	for i, u := range userIDs { keys[i] = "presence:" + u }
	vals, _ := rdb.MGet(ctx, keys...).Result()
	online := []string{}
	for i, v := range vals { if v != nil { online = append(online, userIDs[i]) } }
	return online
}
```

**Gotchas:**

- **TTL is 2× the heartbeat interval.** One missed ping is normal jitter; two missed in a row is "the user really is gone."
- **Presence changes are themselves events.** When user X goes online, every friend of X should be notified — that's a fanout. For sparse social graphs (typical chat), publish to a `presence:friends_of_X` channel. For dense graphs (a Slack workspace) you batch.
- **Don't query presence per page-load.** Cache on the edge.

## 4.8 Pattern: Chat

**Problem:** persistent text/media messages, ordered within a channel, delivered to every member, retained for history, gap-recoverable.

**Shape:** every channel is a stream (Redis Stream, Kafka topic, or your own). Producers `XADD`; consumers `XREAD` from their last cursor. Edge nodes hold the WebSockets; routing is by channel ID (consistent hash → which Redis shard owns the stream).

The decisions you should be able to name:

- **Ordering** — within a channel, strictly ordered. Across channels, no guarantees. Achieved by single-writer per channel (the Redis Stream is the single writer).
- **Delivery semantics** — at-least-once. Clients must dedupe by message ID (they already do, to handle local optimistic UI).
- **Storage tiering** — last N messages in fast store (Redis), everything else in a historical store (Cassandra, DynamoDB, S3). Pagination from history is REST.
- **Read receipts and unread counts** — separate from the message stream. Usually a per-user "last_read_id per channel" map.

```go
// Chat send path: persist + fanout.
func send(ctx context.Context, deps *Deps, channelID, userID, body string) error {
	id, err := deps.Stream.Add(ctx, channelID, &Msg{From: userID, Body: body, TS: time.Now().UnixMilli()})
	if err != nil { return err }
	deps.Bus.Publish(ctx, "chan:"+channelID, id) // tell edges to pull
	return nil
}

// Edge: when bus notifies, pump new messages from the stream cursor.
```

Note the indirection: bus carries **just the message ID**, edges fetch the body from the stream. This decouples fanout from payload size and lets the bus stay lightweight.

## 4.9 Pattern: Collaboration

**Problem:** multiple users edit the same document simultaneously. Edits must converge to the same final state on every client.

**Shape:** above the realtime layer is a **convergence algorithm**. The two camps:

- **OT (Operational Transformation)** — every edit is transformed against concurrent edits before being applied. Google Docs. Requires a server to mediate.
- **CRDT (Conflict-free Replicated Data Types)** — operations commute by construction. Each client applies in any order and converges. Figma, Linear, Notion blocks.

The realtime layer's job is the same as chat: **deliver every op to every connected client, in some order, with gap recovery**. The convergence algorithm sits above and reconciles.

**The hard problem in production collaboration is not the algorithm — it's the snapshot.** The doc has 200 000 ops in its history; a new participant cannot replay them all. So: periodically compact ops into a snapshot. New clients load `snapshot + ops_since(snapshot_id)`. Same pattern as gap recovery, just with bigger numbers.

## 4.10 Pattern: Notifications

**Problem:** badge counts, banner alerts, "@" mentions, push to a phone if the user isn't connected.

**Shape:** notifications are events on a **per-user inbox**. Persistence matters; ordering matters less. Delivery is best-effort to connected sockets, with a fallback to mobile push (APNs/FCM) when the user isn't currently online.

```go
type Notification struct{ ID, UserID, Type, Body string; CreatedAt time.Time }

func notify(ctx context.Context, deps *Deps, n Notification) error {
	if err := deps.Inbox.Insert(ctx, n); err != nil { return err }   // durable
	if edge, ok := deps.Presence.WhereOnline(ctx, n.UserID); ok {
		deps.Bus.Publish(ctx, "user:"+n.UserID+"@"+edge, n.ID)        // realtime push
	} else {
		deps.Push.SendToDevice(ctx, n.UserID, n)                      // mobile push
	}
	return nil
}
```

Three threads of delivery: durable inbox, live socket push, mobile push. The client reconciles all three by ID — same notification arriving twice is fine, you dedupe.

## 4.11 Pattern: Live Dashboards

**Problem:** numeric metrics that update in near real-time on a viewer's screen. Stock tickers, server health, ad spend, ridesharing supply maps.

**Shape:** this is where you want **server push of small deltas at a controlled rate**. Two design moves matter:

- **Coalesce.** A metric that updates 1000 times per second can be sampled to 10 Hz before pushing — the human can't tell. Aggregate on the server, not on the client.
- **Tier by visibility.** A user looking at a tile gets 10 Hz updates; a tile scrolled off screen gets 1 Hz; a tile in another tab gets 0 (the browser pauses the connection anyway).

Transport: SSE is excellent here — server-only push, browser-native reconnect, no WebSocket complexity. WebSocket only if you also need client → server (e.g., the user filters or drills down through the socket).

```go
// Dashboard: push throttled snapshots over SSE.
func dashboardStream(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	flusher := w.(http.Flusher)

	t := time.NewTicker(100 * time.Millisecond) // 10 Hz
	defer t.Stop()
	var lastID int64

	for {
		select {
		case <-r.Context().Done(): return
		case <-t.C:
			snap := metrics.Snapshot()
			if snap.ID == lastID { continue } // no change, save bytes
			fmt.Fprintf(w, "id: %d\ndata: %s\n\n", snap.ID, snap.JSON())
			flusher.Flush()
			lastID = snap.ID
		}
	}
}
```

## 4.12 Failure Mode Tour — What Breaks In Production

A staff-level answer never stops at "happy path." Here is what fails, and where to look:

| Symptom | Likely root cause | Where to look |
|---|---|---|
| Random "EOF" on first request after idle | Server `IdleTimeout` < client pool idle | Align timeouts; client < server |
| Mobile users disconnect every few minutes | NAT idle timeout < your heartbeat | Ping every 20–30 s, not 5 min |
| Connection count climbs after deploy | Old pool not draining; new pool built; orphans | `Transport.CloseIdleConnections()` on rotation |
| Latency spikes when one host is slow | No `MaxConnsPerHost`; pile-up | Cap per-host concurrency; circuit-break |
| Streaming RPC pauses | Flow-control window exhausted; peer not reading | Backpressure-aware producer; instrument |
| Realtime push reaches some clients not others | Affinity mismatch with fanout topology | Single source of truth for user→edge mapping |
| Thundering herd after outage | No jitter on reconnect | Full jitter, capped backoff |
| Messages dropped during deploy | No drain, or bus is at-most-once | Drain edges; use persistent stream |
| "I missed the last hour of chat" | Cursor older than stream retention | Snapshot fallback; alert on `cursor too old` |
| TLS handshake CPU spikes | No session resumption; new certs every time | Enable tickets / PSK; OCSP staple |

This table is the cheat sheet for the interview question "what would you monitor?" — every row is a metric you should emit and an alert you should consider.

## 4.13 An End-To-End Sketch — Realtime Chat At Scale

To stitch everything: imagine you must design WhatsApp-shaped chat for 100M concurrent users.

**Client side**: WebSocket over TLS 1.3, ALPN `h2` fallback if WS upgrade is blocked. Application-level ping every 20 s with 5 s pong timeout. Reconnect with full jitter, max 30 s. Last-seen event ID persisted on disk. Session token bound to user + device, valid 24 h.

**Edge tier**: stateless Go servers running `coder/websocket`. ~50K connections per node (a 32-core box can hold 500K but we keep margin for spike). Behind an L4 LB (NLB or HAProxy) that hashes on a sticky cookie set during the WS upgrade. Edge nodes subscribe to Redis pub/sub channels for each connected user's open chats.

**Routing / bus tier**: Redis Cluster for ephemeral fanout (pub/sub for "tell the edges"). Redis Streams (or Kafka) for durable per-channel logs. Streams are sharded by channel ID with consistent hashing.

**Persistence tier**: Cassandra for message history (writes to channel partitions, reads by `(channel_id, time_bucket)`). Object store for media. A separate "inbox cursor" service that tracks per-user-per-channel `last_read_id`.

**Presence**: Redis with TTL keys; renewed on each WS ping. Friend graph fanout for presence changes.

**Deploys**: each edge sets `readyz=false` 10 s before SIGTERM, flips a connection-level `GOAWAY`/`Connection: close`, waits for in-flight messages to drain or 30 s to elapse, exits. Clients reconnect with full jitter so the cluster sees a smooth ramp, not a wave.

**Failure scenarios you'd answer for**:
- Edge dies hard → presence TTL expires within 45 s, clients reconnect, land on a healthy edge via consistent hash.
- Redis shard fails → cluster failover (15–30 s); pub/sub gap on that shard's channels; clients reconnect, use stream cursor to recover.
- Mobile user changes from Wi-Fi to LTE → WS breaks (no QUIC migration on WS); reconnect with backoff; resume from last event ID; no data loss.
- A channel goes viral (1M subscribers fan-in) → publish rate-limited per channel; consumer streams isolated per shard; UI shows aggregated "1.2K typing" rather than 1.2K individual events.

You should be able to whiteboard this in 30 minutes. Practice it.

---

## Closing Beat — How To Use This Document In An Interview

The interviewer asks: "Design X with realtime."

Open with the **transport choice**, and *justify it from the constraints*:
- "You said it's a browser, so WebSocket over TLS 1.3, with SSE as a fallback for restrictive networks."
- "You said mobile-heavy, so I want HTTP/3 at the edge to handle handovers and packet loss."
- "You said server-to-server, so gRPC with keepalive tuned for our NAT path."

Sketch the **five primitives**: fanout, affinity, heartbeat, reconnect, resume. Make it explicit.

Then **walk the failure modes**: deploy, edge crash, mobile handover, gap exceeds retention. For each, name the recovery mechanism. This is where staff-level signal lives — the L5 candidate stops at the happy path; the staff candidate keeps going.

If you remember nothing else from this document, remember this: **every long-lived connection needs a ping, a backoff, and a resume token**. Those three things turn a fragile demo into a production system.

---

## Appendix — Quick-Reference Tables

### Timeout pyramid (smaller-to-larger)

```text
TCP SYN dial         5s
TLS handshake        5s
HTTP req header read 5s
HTTP req total       30s
HTTP idle (client)   60s
HTTP idle (server)   120s
NAT idle (assumed)   ≥300s
TCP keepalive        kernel-managed, irrelevant for fast detection
App heartbeat        20-30s
```

### Knob → place → why

| Knob | Lives in | Why |
|---|---|---|
| `Dialer.Timeout` | client | bound SYN |
| `TLSHandshakeTimeout` | client | bound TLS |
| `ResponseHeaderTimeout` | client | bound slow server |
| `IdleConnTimeout` | client transport | reap idle pool |
| `MaxConnsPerHost` | client transport | DoS protection of *yourself* |
| `ReadHeaderTimeout` | server | Slowloris |
| `IdleTimeout` | server | bound resources for idle keepalive |
| `Shutdown(ctx)` | server | graceful drain |
| `keepalive.ServerParameters` | gRPC server | half-open detection |
| WS `Ping` | app | half-open detection on long sockets |
| Stream `MaxLen` | bus | bounded gap-recovery window |
| Backoff + jitter | client | thundering herd avoidance |
