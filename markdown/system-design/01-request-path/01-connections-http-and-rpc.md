# Connections, HTTP, and RPC

## 1. Opening a connection: the TCP handshake

IP moves packets from one machine to another and promises nothing else. A congested router can drop a packet, a retransmission can deliver it twice, and two packets can take different routes and arrive out of order. An HTTP request needs all of its bytes in order, so HTTP runs on TCP, which builds that guarantee on top of IP.

TCP numbers every byte it sends. The receiver acknowledges how far it has received without a gap, and the sender retransmits whatever stays unacknowledged for too long. The receiver uses the same numbers to put out-of-order bytes back in place and to throw away duplicates, so the application reading the socket sees one ordered stream.

Numbering works only if each side knows where the other side's numbers start. Before any data moves, each side picks a random **initial sequence number**, sends it, and waits for the other side to acknowledge it. The server's reply acknowledges the client's number and carries its own number in the same packet, so the exchange takes three packets. This is the **three-way handshake**:

```text
client → server   SYN         my bytes start at x
server → client   SYN + ACK   I have x; my bytes start at y
client → server   ACK         I have y
```

The client can't send its request until the SYN + ACK arrives, so the handshake costs one round trip before the first byte of data leaves. The start numbers are random because a predictable one would let an attacker who can't see the traffic guess valid sequence numbers and inject bytes that the receiver accepts.

When the handshake completes, each kernel keeps a record for the connection. The record holds the **4-tuple** that identifies the connection (source IP, source port, destination IP, destination port), the sequence numbers sent and acknowledged in each direction, the receive window, and the retransmission timers. The routers between the two machines keep none of this. They forward each packet on its own.

Some devices on the path do keep an entry per connection. A NAT records which public port it mapped to which private address, and an L4 load balancer records which backend it picked for the connection. These devices are called **middleboxes**. Neither end can see their entries, and a middlebox can delete an entry without telling either end.

> [!IMPORTANT]
> A connection's state lives in the two kernels and in each middlebox on its path, and none of them is told when another loses its copy. An end learns that the connection is broken only when it sends something and no acknowledgment comes back. Sections 5 and 6 deal with the consequences.

> [!NOTE]
> TCP Fast Open lets a returning client put request bytes in the SYN, which saves the handshake's round trip. Middleboxes strip the option often enough that it rarely works across the internet. QUIC, in section 8, removes the same round trip in a way middleboxes can't interfere with.

## 2. Securing the connection: TLS

TCP delivers the bytes, but anyone on the path can read or change them, and the client has no proof of who is at the other end. The client reached an IP address, and nothing in TCP shows that the machine at that address belongs to the owner of `api.example.com`. TLS adds encryption, tamper detection, and server identity, using a second handshake that runs on the new TCP connection.

### The TLS 1.3 handshake

The client sends a `ClientHello` that lists the cipher suites it supports. It also includes a **key share**, the public half of a Diffie-Hellman key pair it generated for this connection, usually on the X25519 curve. The server answers in one flight with its own key share, its certificate chain, a signature, and a `Finished` message. Each side combines its own private half with the other side's public half and arrives at the same shared secret, which never crosses the network. Both sides derive the encryption keys from that secret.

The rest of the server's flight lets the client check who it's talking to. The certificate chain ties the hostname to a public key, signed by a certificate authority the client already trusts. The server's signature covers the handshake transcript so far, so only a server that holds the certificate's private key could have produced it. `Finished` carries a MAC over the whole transcript. If something on the path altered any handshake message, the two sides compute different values and the handshake fails. The client checks all of this, sends its own `Finished`, and sends the HTTP request right behind it. From then on, every record is encrypted and authenticated with an AEAD cipher such as AES-GCM or ChaCha20-Poly1305.

The Diffie-Hellman key pairs exist for one handshake and are then discarded. The certificate's private key only signs, and it never encrypts session data. So if that key leaks a year later, a recording of today's traffic still can't be decrypted. This property is **forward secrecy**.

TLS 1.2 took two round trips, because the client had to learn which key exchange the server picked before it could send a key share. In TLS 1.3 the client guesses and sends a key share for its preferred group in the first message. The guess is almost always right, so the handshake finishes in one round trip.

### Resuming a session

A server can spare a returning client most of this work. After a handshake, a TLS 1.3 server sends the client a **session ticket**: the session's resumption secret, encrypted under a ticket key that only the servers hold. On the next connection, the client presents the ticket in its `ClientHello`, the server decrypts it, and both sides derive new keys from the stored secret plus a fresh key exchange. The server skips the certificate and the signature, which are most of its CPU cost. The handshake still takes one round trip.

Resumption also allows **early data**, or 0-RTT. The client encrypts its first request with a key derived from the ticket and sends it in the same flight as the `ClientHello`, so the request leaves with no wait.

> [!WARNING]
> Early data can be replayed. An attacker who captures that first flight can send it again, and the server runs the request a second time. Accept early data only for requests that are safe to run twice.

| | fresh | resumed |
|---|---|---|
| TLS 1.2 | 2 RTT | 1 RTT |
| TLS 1.3 | 1 RTT | 1 RTT, or 0 with early data |

A ticket helps only if the server that receives it can decrypt it. Behind a load balancer, the next connection can land on any instance, so every instance must share the ticket key. Otherwise resumption falls back to a full handshake without any error.

### ALPN and SNI

Two `ClientHello` extensions affect how you deploy servers.

**ALPN** (Application-Layer Protocol Negotiation) lists the application protocols the client speaks, such as `h2` for HTTP/2 and `http/1.1`. The server picks one and names it in its reply. The HTTP version is therefore settled inside the TLS handshake at no extra cost, and one listener on port 443 can serve every version.

**SNI** (Server Name Indication) carries the hostname the client wants. A server that hosts many sites on one IP address reads it to decide which certificate to send. SNI goes out unencrypted, because the server needs it before any keys exist, and that is why firewalls and corporate proxies can filter on it. Encrypted Client Hello (ECH) hides it by encrypting the inner `ClientHello` with a public key that the server publishes in a DNS HTTPS record.

## 3. What a fresh request costs

With both handshakes in place, you can add up what one request costs. The answer depends on the hop, so the rest of this note follows two calls with very different round-trip times, loss rates, and call rates.

The first call starts on a phone in Bangalore. When the user opens the order screen, the app makes ten API calls such as `GET /v1/orders/4217` to an edge server in Virginia. The round trip is 200 ms, the mobile network loses 1 to 2% of packets, and the phone's IP address changes when it switches networks. The second call runs inside the datacenter behind that edge: the order service calls the catalog service with `GetItem(sku-91)` 2,000 times a second. That round trip is 1 ms, loss is rare, and each call takes the catalog service 25 ms.

![The request path from the phone to the catalog service, the round trip of each hop, and the two calls this note follows](assets/connections-http-and-rpc/01-request-path.svg)

### Round trips on the phone's hop

Start with the simplest design, the one HTTP/1.0 used. Each request opens a connection, sends the request, reads the response, and closes the connection. On the phone's hop, the request can't leave until both handshakes have finished.

![A fresh HTTPS request at 200 ms RTT: the TCP handshake, the TLS 1.3 handshake, then the call](assets/connections-http-and-rpc/02-handshakes.svg)

```text
TCP handshake    1 RTT  ┐
TLS 1.3          1 RTT  ┘ setup
the request      1 RTT
                 ─────
                 3 RTT = 600 ms
```

Two of the three round trips are setup, so 400 ms of each 600 ms call goes to handshakes. Ten calls in sequence take 6 s. Ten connections in parallel bring the screen down to about 600 ms, but then the phone and the edge both pay for ten handshakes.

![Round trips before the response arrives, for TLS 1.2, TLS 1.3, QUIC, and a connection already open](assets/connections-http-and-rpc/03-setup-cost.svg)

The setup share changes with the protocol. TLS 1.2 adds a round trip, which makes a fresh call 800 ms. QUIC, covered in section 8, combines the transport and TLS handshakes into one round trip, for 400 ms. A connection that is already open pays only for the request itself, 200 ms. Section 4 brings every call after the first down to that bottom row.

### Handshake CPU on the server

The server pays for every fresh handshake in CPU. The key exchange and the certificate signature are public-key operations, which are far slower than encrypting the data that follows them.

```text
TLS 1.3 full handshake, X25519 + ECDSA P-256   ≈ 0.5 ms of CPU
× 5,000 fresh handshakes/s                     = 2.5 cores, before any application code runs
```

An RSA-2048 signature costs several times as much as an ECDSA one, and a resumed handshake skips the signature entirely. Both choices matter on the day many clients reconnect at once, such as after a deploy or a network outage. The handshake rate jumps, and CPU follows it.

### Closing, and the port ceiling on the order service's hop

On the internal hop, setup costs 3 ms per call, which the order service can tolerate. The problem there appears when connections close.

TCP closes each direction separately. A side that has finished sending sends a FIN, and the other side acknowledges it. The other direction stays open until that side sends its own FIN. A connection with one direction closed and the other still open is legal, and is called half-closed.

![The four-way close, which side holds TIME_WAIT, and the port ceiling that follows](assets/connections-http-and-rpc/04-close-and-timewait.svg)

Two states from this sequence come up in production. A socket sits in `CLOSE_WAIT` after its peer's FIN has arrived and before the local application calls `close()`. A count of `CLOSE_WAIT` sockets that keeps growing means the application leaks sockets, usually on a code path that returns without closing a response body or a connection. The network has no part in it.

`TIME_WAIT` belongs to the side that sent the first FIN. That side keeps the 4-tuple reserved for 60 s, a value compiled into Linux with no tunable. The wait exists because a delayed segment from the old connection could otherwise arrive after a new connection reused the same four numbers, and the new connection would accept that segment as its own data.

The 4-tuple also explains why only the side that opens connections runs out of ports. When the order service connects to the catalog service, three of the four numbers are fixed: its own IP, the catalog's IP, and port 443. Only the source port varies, and the kernel picks it from the ephemeral range, 32768 to 60999 on Linux by default. The catalog service accepts every connection on its one listening port, so it never needs a new port. If the order service closes first, each port it used stays in `TIME_WAIT` for 60 s, and that caps its rate of new connections to one destination:

```text
28,232 ephemeral ports ÷ 60 s in TIME_WAIT     ≈ 470 new connections/s to one destination
order service, one connection per call            2,000/s
```

The order service needs four times the ceiling. Once every port is waiting, `connect()` fails with `EADDRNOTAVAIL`. Enabling `net.ipv4.tcp_tw_reuse`, widening the port range, or spreading calls over more destination addresses raises the ceiling to a higher number, and a growing call rate reaches that number too.

Both hops are paying for the same design choice. A connection that carries one request and then closes costs the phone 400 ms of setup on every call, and it costs the order service a source port that stays unusable for 60 s. Keeping the connection open after the response removes both costs.

## 4. Reusing connections: keepalive and the pool

HTTP/1.1 made it the default for a connection to stay open after a response, so the next request on it skips both handshakes. HTTP calls this a **persistent connection**, or **keepalive**. A `Connection: close` header asks for the old one-request behavior.

For the phone, only the first call now pays for setup:

```text
ten calls, a fresh connection each   10 × 600 ms        = 6.0 s
ten calls, one reused connection     600 + 9 × 200 ms   = 2.4 s
```

The calls still go one at a time. On HTTP/1.1, a connection carries one request and must deliver the whole response before the next request can use it. Section 7 removes that limit.

The order service benefits in a different way. A connection it reuses is one it never opens or closes, so it consumes no ephemeral port and leaves no `TIME_WAIT` record. With reuse, the 470-per-second ceiling stops applying.

### The connection pool

A client that makes many calls keeps its open connections in a **pool**, a map from each destination `(scheme, host, port)` to a list of idle connections. When code makes a call, the client takes an idle connection for that destination, or dials a new one if none is free. When the response has been read, the client puts the connection back. A connection that stays idle past a limit gets closed. The socket itself is cheap to create. The pool exists to keep the TCP and TLS handshakes that each connection has already paid for.

![The pool keyed by scheme, host and port, the three operations on it, and the habit that empties it](assets/connections-http-and-rpc/05-pool.svg)

A pool needs enough connections to cover the calls in flight at the same moment. On HTTP/1.1 each connection carries one call at a time, so by Little's law the number in flight is the call rate times how long each call holds its connection:

```text
2,000 calls/s × 25 ms = 50 calls in flight  →  about 50 connections to the catalog service
```

### Configuring Go's HTTP client

Go's `http.DefaultClient` is set up for a program that makes occasional calls. For the order service, three of its defaults cause trouble.

| Default | Effect at 2,000 calls/s |
|---|---|
| `DefaultMaxIdleConnsPerHost` = 2 | the pool keeps 2 of the 50 connections between calls, so the rest close and get redialed with fresh handshakes |
| `MaxConnsPerHost` = 0, unlimited | a burst opens one socket per call |
| no `Client.Timeout` | a server that never answers holds the calling goroutine forever |

A transport sized for the catalog service looks like this:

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

Each setting covers one way a call can hang or a connection can go to waste:

| Setting | Without it |
|---|---|
| `Dialer.Timeout` | a SYN that nothing answers holds the caller |
| `Dialer.KeepAlive` | a dead peer on an idle connection goes unnoticed (section 6) |
| `TLSHandshakeTimeout` | a stuck TLS terminator stalls the caller |
| `ResponseHeaderTimeout` | a server accepts the request and never replies |
| `IdleConnTimeout` | the pool hands out connections the server already closed (section 5) |
| `MaxIdleConnsPerHost` | the pool closes connections it could have kept |
| `MaxConnsPerHost` | a burst opens an unbounded number of sockets |
| `Client.Timeout` | the call has no overall deadline, body included |

The pool lives inside the `Transport`, so these settings help only if every call goes through the same one. Create one per process and share it. A client built inside a request handler starts with an empty pool on each request, so every call dials and handshakes again.

> [!IMPORTANT]
> Read each response body to the end, then close it. On HTTP/1.1 the next response starts where the current one ends, so the client can reuse the connection only after it has read the whole body. A handler that reads two fields and returns makes the client discard the connection, and under load the pool empties.

```go
defer func() {
	io.Copy(io.Discard, resp.Body) // finish it, so the connection returns to the pool
	resp.Body.Close()
}()
```

## 5. Idle timers on a pooled connection

A pooled connection spends most of its life idle between calls, and several parties on its path each time that idle period separately. The client pool, the server, a load balancer, and a NAT each close the connection, or delete their entry for it, when their own timer expires. The connection therefore lasts only as long as the shortest timer on its path.

![Idle timers on the client, server, load balancer, and NAT along one pooled connection](assets/connections-http-and-rpc/06-idle-timers.svg)

The figure follows the phone's pooled connection to the edge. The app's pool closes idle connections after 60 s, the mobile carrier's NAT drops idle mappings after 45 s, the L4 load balancer in front of the edge keeps idle flows for 350 s, and the edge server closes idle connections after 120 s. Your team controls the pool, the load balancer, and the edge server. The NAT belongs to the carrier, and neither end can see its timer. Typical values for each:

```text
client pool idle     60–90 s      (Go DefaultTransport: 90 s)
server idle          60–120 s
load balancer idle   AWS ALB 60 s by default; AWS NLB 350 s by default for TCP
carrier NAT idle     30–300 s, invisible to both ends
```

Two rules decide how these values must relate to each other.

### The client must time out first

Only the client knows when it will send its next request, so the client should decide when a connection has been idle too long. Suppose the edge server's timer were the shorter one. When it fires, the edge sends a FIN. While that FIN is still in flight, the phone's pool hands the same connection to a new call, and the phone writes `GET /v1/orders/4217` onto it. The write succeeds, because it only copies the bytes into the phone's kernel. Then the read returns `EOF` or a connection reset. The first call after a quiet period fails, and a retry on a fresh connection succeeds. Go's transport retries automatically when the failed request is idempotent, such as a `GET`, so this problem often shows up only on `POST` calls.

An L4 load balancer, such as AWS NLB, forwards the client's TCP connection to the server and keeps a flow entry for it with its own idle timer. That entry must outlast both ends. If it expires first, the load balancer answers the next packet on that connection with a reset. Together, these give one ordering:

```text
client idle  <  server idle  <  L4 load balancer idle
```

> [!NOTE]
> An L7 load balancer, such as AWS ALB, ends the client's connection and opens its own connection to the backend. It is the server on the first connection and the client on the second, so the rule applies to each connection separately. On the backend connection the load balancer is the client, so the backend's idle timeout must exceed the load balancer's. When it's the other way round, the load balancer reuses connections the backend already closed and returns 502s.

### A heartbeat must beat the timers you can't see

The carrier NAT's 45 s timer is shorter than all three timers your team controls. When it expires, the NAT deletes the phone's mapping and sends no FIN to either side. A request that the phone sends on that connection 50 s after the last one goes nowhere, and it fails only when its own deadline passes.

A pooled request connection can live with that, because a retry on a fresh connection fixes it, and section 6 explains why. A connection that must stay open through long idle periods, such as one that waits for the server to push updates, can't. Keeping it alive takes traffic: one side sends a small message often enough that no middlebox timer on the path ever expires.

```text
heartbeat interval  <  min(NAT idle, load balancer idle)
```

### The server's four clocks

The idle timeout is one of four clocks a server runs on each connection. The other three bound a request that is already in progress.

```go
srv := &http.Server{
	ReadHeaderTimeout: 5 * time.Second,   // headers must arrive promptly
	ReadTimeout:       15 * time.Second,  // whole request, body included
	WriteTimeout:      30 * time.Second,  // whole response; 0 for a stream
	IdleTimeout:       120 * time.Second, // above the client's 60 s
}
```

Set `ReadHeaderTimeout` first on anything public, such as the edge. Without it, a client can send its headers one byte a minute and hold a connection and its goroutine for as long as it likes. A few thousand such clients exhaust the server while using almost no bandwidth. This is the Slowloris attack.

## 6. Detecting a connection that is already gone

When the carrier NAT drops its mapping, the phone still believes the connection is open. The edge server has either closed its side already or never hears from the phone again. A connection that one end still holds open after the rest of the path has forgotten it, with no FIN sent, is **half-open**.

![A half-open connection: the client's write succeeds into a path with no state for it](assets/connections-http-and-rpc/07-half-open.svg)

From the phone's side, nothing looks wrong:

```text
read()   blocks, possibly for hours
write()  succeeds, because the kernel accepted the bytes
```

A successful `write()` means only that the local kernel copied the bytes into its send buffer. Whether they reach the peer stays unknown until an acknowledgment comes back.

Several events leave a connection half-open:

- the peer process crashed, or its host lost power, before a FIN went out
- a NAT or load balancer dropped its idle entry, as in section 5
- the phone moved from Wi-Fi to LTE, so its IP changed and packets for the old 4-tuple no longer reach it
- a network partition healed onto different routes, through middleboxes that hold no entry for the connection

If the phone has unacknowledged data in flight, its kernel keeps retransmitting, and Linux gives up only after about 15 minutes (`tcp_retries2 = 15`). The socket option `TCP_USER_TIMEOUT` shortens that limit. A connection idle in both directions has nothing unacknowledged, so the limit never starts, and the connection can stay half-open indefinitely. Detecting it needs something that sends traffic on purpose and expects a reply.

### Two things called keepalive

Two unrelated mechanisms share the name keepalive, and only one of them sends anything.

| | TCP keepalive | HTTP keepalive |
|---|---|---|
| Question it answers | is the peer reachable? | may I reuse this socket? |
| Layer | kernel | HTTP client and server |
| Sends while idle | probe segments | nothing |
| Gives you | dead-peer detection, NAT refresh | no handshake after the first call |

HTTP keepalive, from section 4, only keeps the socket open for reuse. It sends nothing while idle, so it can't notice a dead peer. TCP keepalive makes the kernel send a probe on an idle connection and expect an acknowledgment, which detects a dead peer and also refreshes NAT entries. Its Linux defaults are far too slow for either job:

```text
                         Linux default    tuned for ~60 s
tcp_keepalive_time           7200 s            30 s
tcp_keepalive_intvl            75 s            10 s
tcp_keepalive_probes              9               3
```

With the defaults, a dead peer takes 7200 + 9 × 75 = 7,875 s to detect, which is over two hours. Go overrides them: sockets it dials or accepts use a 15 s idle time unless you configure otherwise, and `http.DefaultTransport` sets 30 s.

### Choosing a detector for each hop

TCP keepalive proves only that the peer's kernel answers. A process stuck in a deadlock or a long garbage-collection pause still runs on a kernel that acknowledges probes. A detector higher in the stack checks more of the path:

| Layer | Mechanism | Detects in |
|---|---|---|
| kernel | TCP keepalive | 2 h by default, about 60 s tuned |
| HTTP/2 | a `PING` frame that the peer echoes at once (section 7) | seconds to tens of seconds |
| application | WebSocket ping, gRPC keepalive (section 9) | 10 to 30 s |

Request and response traffic usually needs none of them. The next call either succeeds or fails within its own deadline, and a retry on a fresh connection covers the failure. The order service's connections also never sit idle long enough for anything to drop them, because 2,000 calls a second keep every pooled connection busy.

A connection that waits for the server to speak first does need a detector, because no next request will expose the problem. A chat or notification stream can stay silent for minutes in normal operation. For those, send a heartbeat more often than the shortest idle timer on the path, and treat two or three missed replies as a dead connection. Waiting for certainty means waiting 15 minutes for the kernel, or forever on a connection with nothing in flight.

## 7. Many requests on one connection: HTTP/2

Reuse removed the handshakes, and the timers and heartbeats from sections 5 and 6 keep a reused connection usable. One cost from section 4 remains: HTTP/1.1 carries one request at a time per connection. The phone's ten calls still take 2.4 s, and the order service still needs 50 connections for 50 calls in flight.

The underlying problem is **head-of-line blocking**: an item that can't proceed delays unrelated items queued behind it. In HTTP/1.1 it happens at the HTTP layer. The second request on a connection can't start until the first response has fully arrived, however slow that response is.

HTTP/1.1 had two workarounds, and neither worked well. **Pipelining** let a client send several requests back to back without waiting, but the server still had to return the responses in request order, so one slow response delayed every response behind it. Many proxies also mishandled pipelined requests, and browsers shipped with pipelining turned off. **Domain sharding** spread a site's assets across hostnames such as `cdn1.` and `cdn2.` to get more parallel connections. Each extra hostname costs a DNS lookup and handshakes, and each new connection starts with a small congestion window that grows only as acknowledgments arrive. Browsers settled on six connections per origin and paid for six handshakes.

![Six connections that each carry one request, against one connection whose frames interleave three streams](assets/connections-http-and-rpc/08-http2-streams.svg)

HTTP/2 lets many requests share one connection. It splits each request and response into **frames**, and each frame's header names the **stream** it belongs to, where one stream is one request and its response. Frames from different streams interleave on the connection, and the receiver reassembles each stream by its ID. A slow response now holds up only its own stream.

| Term | Means |
|---|---|
| Frame | a 9-byte header followed by a payload |
| Stream | one request and response exchange; streams the client opens have odd IDs |
| HPACK | header compression against a table both sides keep |
| Flow control | per-stream and per-connection windows that limit unread data |
| `SETTINGS_MAX_CONCURRENT_STREAMS` | the cap on open streams per connection, set by the receiver |
| `PING` | a liveness check that the peer echoes at once (section 6) |
| `GOAWAY` | a notice that the server accepts no streams above ID N (section 10) |
| `RST_STREAM` | cancels one stream and leaves the connection open |

The phone's ten calls can now leave together. They pay one TCP and TLS setup, 400 ms, and then about one round trip for all ten responses, so the screen loads in roughly 600 ms instead of 2.4 s.

Browsers speak HTTP/2 only over TLS, and ALPN from section 2 negotiates it. Plaintext HTTP/2, called `h2c`, suits a service mesh where a sidecar already handles TLS. Go serves `h2c` through `golang.org/x/net/http2/h2c`, or from Go 1.24 through `http.Server.Protocols`. HTTP/2 also defined server push, but Chrome removed support for it, so don't design around it.

### How the pool changes

One connection to a host now carries many streams, so a different limit applies:

```text
HTTP/1.1   50 calls in flight → 50 connections        MaxConnsPerHost is the limit
HTTP/2     50 calls in flight → 50 streams on 1       SETTINGS_MAX_CONCURRENT_STREAMS is the limit
           servers typically advertise 100–128; Go's server advertises 250
```

The transport from section 4 won't use HTTP/2 as written. Go enables HTTP/2 automatically only on a transport whose dial and TLS settings it controls, and the custom `DialContext` turns that off. Add `ForceAttemptHTTP2: true` to the transport.

### Flow control and backpressure

Each stream has a flow-control window: the number of bytes the sender may send before the receiver reports that it has consumed them. When the receiving application stops reading, the window reaches zero and the sender's writes block. A consumer goroutine that is parked on something else therefore stalls the producer at the other end.

This is flow control working as intended, because it keeps a slow reader from having to buffer unbounded data. It is also the most common reason a stream stops moving with no error logged anywhere, since nothing has failed.

### Head-of-line blocking moves into TCP

![One lost segment under HTTP/1.1 on six connections, HTTP/2 on one, and HTTP/3 on one](assets/connections-http-and-rpc/09-hol-blocking.svg)

HTTP/2 streams exist only at the HTTP layer. Underneath, TCP still delivers one ordered byte stream and can't tell which bytes belong to which stream. When one segment is lost, the receiving kernel holds back every later byte until the retransmission arrives, including bytes of streams that lost nothing, and every stream waits.

In the figure, one lost segment under HTTP/1.1 stalls one of six connections. Under HTTP/2 the same loss stalls all six streams, because they share one TCP connection. HTTP/2 removed head-of-line blocking from the HTTP layer and left it in the transport, where it now affects every stream at once.

On the internal hop, where loss is rare, that trade is a good one. On the phone's hop it's a bad one: at 1 to 2% loss, HTTP/2 on one connection can finish behind HTTP/1.1 on six.

## 8. HTTP/3 over QUIC

HTTP/2 left the phone's hop with two problems, and both come from TCP. TCP knows only one ordered byte stream, and it identifies a connection by its 4-tuple:

```text
one lost segment   stalls every stream
the IP changes     ends the connection
```

QUIC is a transport that moves streams down into the transport layer itself. It runs over UDP and is implemented in user space instead of the kernel, and running over UDP let a new transport ship at all. Middleboxes drop or rewrite TCP packets that carry unfamiliar options, while a UDP packet with an encrypted payload gives them nothing to rewrite. HTTP/3 is HTTP mapped onto QUIC streams.

| Property | QUIC |
|---|---|
| Streams | each ordered on its own, so a loss on stream 3 doesn't delay stream 5 |
| Encryption | TLS 1.3 is built in; there is no plaintext QUIC |
| Handshake | 1 RTT for transport and TLS together, 0 on resumption |
| Identity | a connection ID in every packet, independent of the 4-tuple |
| Loss recovery | packet numbers never repeat, so an ACK always identifies which transmission arrived |

Because the transport and TLS handshakes are one exchange, a fresh call on the phone's hop costs two round trips instead of three. That is the QUIC row in the setup-cost figure in section 3.

### Connection migration

![A phone that changes network under TCP, where the connection ends, and under QUIC, where the connection ID carries it over](assets/connections-http-and-rpc/10-quic-migration.svg)

When the phone moves to LTE, its IP address changes. Under TCP the 4-tuple no longer matches, so the connection is dead, and the client must redo both handshakes and resend the request. Under QUIC, the phone's next packet carries the same connection ID from the new address. The server checks that the new path works, and the streams continue.

> [!IMPORTANT]
> Migration works only when the server side routes by connection ID. An L4 load balancer that hashes the 4-tuple sends the migrated packets to a server that holds no state for them. QUIC-aware load balancers encode the server's identity inside the connection ID.

### What QUIC costs

A browser learns that a site speaks HTTP/3 from an `Alt-Svc` response header or a DNS HTTPS record, so the first visit usually runs over HTTP/2. On a network that blocks UDP port 443, the client falls back to TCP.

QUIC also costs more CPU. It encrypts and processes every packet in user space, while kernel TCP has decades of offloads, such as segmentation done by the network card. UDP GSO and GRO, which batch packets through the kernel, narrow the gap without closing it, so inside a datacenter HTTP/2 is usually cheaper. QUIC is also harder to debug. Middleboxes can't inspect it, and a packet capture shows only encrypted payloads unless an endpoint exports its keys through `SSLKEYLOGFILE`.

These costs lead to the usual deployment. Terminate HTTP/3 at the CDN or edge, where the loss and the address changes happen, and speak HTTP/2 or HTTP/1.1 from the edge to the origin. Go's standard library has no HTTP/3, so an origin that must speak it uses `github.com/quic-go/quic-go/http3`.

```text
HTTP/1.1, 6 conns   loss stalls 1 call        6 handshakes
HTTP/2,   1 conn    loss stalls every stream  1 handshake
HTTP/3,   1 conn    loss stalls 1 stream      1 handshake, survives an IP change
```

ALPN settles the version on each connection separately. The edge can serve HTTP/3 with an HTTP/2 fallback while the services behind it run HTTP/1.1, and the handlers don't change.

## 9. Choosing an RPC style

The connection underneath stays the same whichever RPC style you choose. The style sits on top of it and decides the shape of the conversation: how messages are encoded, whether a schema defines them, and which side may send when.

![Four conversation shapes: one request and one response, one request and many responses, many requests and one response, and both directions at once](assets/connections-http-and-rpc/11-rpc-shapes.svg)

The phone's call and the order service's call have different shapes and constraints, so they end up with different styles.

### REST

REST gives each resource a URL, uses HTTP methods as the verbs, and usually sends JSON bodies. Every CDN, proxy, WAF, API gateway, and browser tool already understands that, so HTTP caching works all the way out to the edge.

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

The `ETag` lines matter on a 200 ms hop. The phone sends back the ETag it holds in `If-None-Match`, and when the order hasn't changed, the server replies `304 Not Modified` with no body. A repeat read then costs one small round trip. For the phone's hop, this settles the choice: REST over HTTP/3 or HTTP/2 to the edge.

REST fits public APIs, CRUD domains, and cacheable reads. At high call rates, the size of JSON and the cost of parsing it start to show. REST also has no built-in answer for data that arrives over time, or for a contract that must hold across services written in different languages.

### gRPC unary calls

gRPC runs over HTTP/2 and uses Protocol Buffers for both the schema and the wire encoding. Each call is one HTTP/2 stream, so everything in section 7 applies directly.

| Property | Effect |
|---|---|
| Schema first | a `.proto` file generates both sides, and a breaking change fails the build |
| Binary | a third to a half of JSON's size, and several times faster to parse |
| HTTP/2 | calls share one connection, and deadlines travel in the `grpc-timeout` header |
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

gRPC gives up what REST gets from plain HTTP. You can't read its messages in a proxy log, HTTP caches don't understand it, and a browser can't call it directly. `curl` doesn't work, so you use `grpcurl` instead. Browsers reach gRPC through gRPC-Web or Connect behind a translating proxy, and those carry only unary and server-streaming calls.

The order service's 2,000 `GetItem` calls a second suit gRPC well. The contract is internal and stable, the rate is high, the messages are small, and no browser or CDN sits in the path.

gRPC's keepalive settings are the section 6 detector, configured on the server:

```go
s := grpc.NewServer(
	grpc.KeepaliveParams(keepalive.ServerParameters{
		Time:             30 * time.Second, // PING after 30 s idle
		Timeout:          10 * time.Second, // close if no ack
		MaxConnectionAge: 5 * time.Minute,  // GOAWAY, so clients rebalance (section 10)
	}),
	grpc.KeepaliveEnforcementPolicy(keepalive.EnforcementPolicy{
		MinTime:             20 * time.Second, // accept pings no more often
		PermitWithoutStream: true,
	}),
)
```

> [!WARNING]
> The server's `MinTime` defaults to 5 minutes. A client that pings more often receives `GOAWAY` with `too_many_pings` and loses its connection. Client keepalive is off by default, so this appears only after someone turns it on. Set the client's `Time` and the server's `MinTime` together.

### gRPC streaming

A unary call is one request and one response. gRPC also carries the other three shapes from the figure, each as one long-lived stream.

| Shape | Typical use |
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

`Send` blocks when the stream's flow-control window is full, which is the backpressure from section 7 appearing in application code. The `Done()` case is how the handler learns that the client has left or the deadline has passed. Without it, a handler waiting on a quiet topic never finds out, and it keeps its subscription and its goroutine.

For a bidirectional stream, run `Recv` and `Send` in separate goroutines. When the client has nothing more to send, it calls `CloseSend` and keeps reading until `Recv` returns `io.EOF`.

### Streaming to a browser

A browser can't open a gRPC bidirectional stream. For updates from the server it uses SSE, WebSocket, long polling, or WebTransport over HTTP/3. [WebSockets and SSE](03-websockets-and-sse.md) covers how they work.

### Choosing by conversation shape

| Conversation | Style |
|---|---|
| Public, cacheable read | REST |
| Internal, high rate, fixed schema | gRPC unary |
| One request, many responses, between services | gRPC server stream |
| One request, many responses, to a browser | SSE |
| Many requests, one response | gRPC client stream, or a chunked POST |
| Both directions, between services | gRPC bidirectional |
| Both directions, with a browser | WebSocket, or WebTransport where available |
| Proxies that break streams | long polling |

Start with REST and move away from it only for a specific reason. Use gRPC between services where the schema and the smaller messages are worth the tooling you lose. Use a stream only when the data really does arrive over time.

## 10. Balancing and draining long-lived connections

HTTP/2 and gRPC turn the order service's traffic into one long-lived connection to the catalog service, carrying all 2,000 calls a second. That's efficient per call, and it breaks two things that needed no extra work when every connection was short: spreading load across backends, and stopping a process for a deploy.

### Balancing per connection or per call

![One HTTP/2 connection through an L4 load balancer and through an L7 proxy](assets/connections-http-and-rpc/12-l4-vs-l7.svg)

An L4 load balancer chooses a backend when a connection opens and then forwards its bytes. With one long-lived connection, every call goes to the backend chosen at the start. When autoscaling adds instances, the existing connection sends them nothing. The first backend stays busy, so the autoscaler keeps adding instances that also sit idle.

Three changes fix this, each with its own cost. An L7 proxy reads each HTTP/2 stream and sends each call to whichever backend it chooses, at the cost of one more hop to run. Client-side balancing opens a connection to every backend and spreads calls itself, learning the backend list from DNS or from a control plane such as xDS; it needs no extra hop, but every client must carry the balancing policy. `MaxConnectionAge` makes the server close each connection after a set age with `GOAWAY`, so clients reconnect and get placed again. That limits how long an imbalance lasts without preventing it.

### Draining before a deploy

A process that exits as soon as it receives `SIGTERM` turns every call in flight into a client error. With long-lived connections, it also breaks the calls that clients were about to send on those connections.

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
> Teams often skip step 2. Kubernetes sends `SIGTERM` and removes the pod from its endpoints at the same moment, and kube-proxy, ingress controllers, and cloud load balancers learn about the removal seconds later. A listener that closes at once answers that still-routed traffic with connection-refused. A `preStop` sleep does the same job without code. The sleep plus the shutdown deadline must fit inside `terminationGracePeriodSeconds`, which is 30 s by default.

`GOAWAY` lets step 3 finish without losing a call. It carries the highest stream ID the server will complete, so the client knows which calls will finish and resends the rest on another connection. In Go, `http.Server.Shutdown` closes idle connections, sends `GOAWAY` on HTTP/2 connections, and waits for active requests. It doesn't wait for hijacked connections such as WebSockets, so register cleanup for those with `srv.RegisterOnShutdown`.

## 11. Check yourself

### Connection setup

<details><summary>1. The edge terminates TLS 1.2 instead of 1.3. What do the phone's ten sequential calls cost on fresh connections?</summary>Each call costs 4 RTT, so 800 ms, and ten calls cost 8 s. Setup is 3 of those 4 round trips, so 6 s of the 8 s goes to handshakes. TLS 1.3 saves one round trip per call, which is 2 s over the ten calls.</details>

<details><summary>2. The catalog service closes each connection first, instead of the order service. What happens to the order service's port ceiling, and is the problem solved?</summary>The ceiling goes away for the order service, because <code>TIME_WAIT</code> belongs to the side that closes first, and the order service's ports are freed as soon as its own close finishes. The catalog service now holds about 2,000 × 60 = 120,000 <code>TIME_WAIT</code> records, which costs some kernel memory. Linux still accepts a new SYN for a 4-tuple in <code>TIME_WAIT</code> when TCP timestamps show it is newer. Every call still pays a TCP and TLS handshake, with 3 ms of latency and handshake CPU on both sides, so connection reuse is still the fix.</details>

### Pools

<details><summary>3. Catalog latency goes from 25 ms to 100 ms at the same 2,000 calls/s. What does a <code>MaxConnsPerHost: 100</code> pool do?</summary>Calls in flight become 2,000 × 0.1 s = 200, which is over the cap. The pool hands out 100 connections, and the other calls queue inside the client. Caller latency therefore rises above the 100 ms the catalog service added. The cap trades a socket per call for a queue in the client, so time spent waiting for a pooled connection is the metric to watch.</details>

<details><summary>4. A team sets <code>MaxIdleConnsPerHost: 50</code> but builds the <code>http.Client</code> inside the request handler. What does "TLS handshakes per second" show?</summary>It tracks the request rate, near 2,000/s. Each handler builds a fresh <code>Transport</code> with an empty pool, dials, handshakes, and then becomes garbage. The setting never reaches a second request.</details>

### Idle timers

<details><summary>5. The edge's pool toward the order service keeps Go's 90 s default, and the order service sets <code>IdleTimeout: 60s</code>. What does the error rate look like?</summary>The ordering is inverted, so the server closes a connection 30 s before the client stops offering it. Calls that land in that window hit a closed socket and fail with <code>EOF</code> or a reset. A small, steady share of calls fails and then succeeds on retry, clustered after quiet periods. Raise the server to 120 s, or lower the pool to 45 s.</details>

<details><summary>6. With the values in the idle-timer figure, which timer must a heartbeat beat?</summary>The 45 s carrier NAT, not the 350 s load balancer. The rule takes the minimum over the whole path, and the timer that sets the limit is usually one that no console shows. This is where heartbeat intervals of 15 to 30 s come from.</details>

### Half-open connections

<details><summary>7. A 30 s heartbeat beats the 45 s NAT, and traffic flows normally. Why does the connection still die when the phone enters a lift?</summary>Loss of coverage stops the heartbeats from arriving at all. The server misses two and closes its side, which is correct. The phone meanwhile holds writes that nothing acknowledges, and learns nothing until its own missed-reply count trips. Both ends need the rule.</details>

<details><summary>8. Why is a 60 s TCP keepalive not a substitute for an application heartbeat?</summary>It proves that the peer's kernel answers, and the peer's application may still not be reading. A process in a deadlock, in a long garbage-collection pause, or stuck on a lock still acknowledges probes. TCP keepalive also runs below any proxy, so it tests the socket to the nearest hop rather than the path to the peer.</details>

### HTTP/2 and HTTP/3

<details><summary>9. The phone's ten calls run over HTTP/2 on one connection, and one segment of response 3 is lost. What happens to the bytes of responses 4 to 10 that arrive after it, and what changes under HTTP/3?</summary>They wait in the phone's kernel until the retransmission arrives, which takes at least one more round trip, 200 ms, and longer if the sender has to wait for a retransmission timeout. Some of those responses may be complete, and the app still can't read them. Under HTTP/3, QUIC holds back only stream 3 and delivers the other streams as they arrive.</details>

<details><summary>10. Catalog responses are 2 MB each. Streams stall although the catalog service is fast. Where do you look?</summary>At flow control, and at whether the caller drains each body. Fifty concurrent 2 MB responses exhaust the per-connection window long before the per-stream windows. Every stream then waits on a receiver that isn't reading. Fix the body handling from section 4, then raise the connection and stream windows.</details>

<details><summary>11. The internal hop moves to HTTP/3. CPU rises on both sides and latency does not improve. Why?</summary>The datacenter hop has almost no loss, so per-stream recovery has nothing to fix. At 1 ms RTT the saved handshake round trip is worth 1 ms. That leaves only the extra cost of user-space work on every packet, without the kernel offloads. HTTP/3 pays off where loss and round-trip time are high.</details>

<details><summary>12. After the edge enables HTTP/3, users on one corporate network report that the site got slower. What is the likely cause?</summary>That network blocks or throttles UDP 443. The client tries QUIC, waits for it to fail, and then falls back to TCP, so those users pay a delay before their first useful handshake. Watch the HTTP/3 and HTTP/2 share by network alongside setup time, and shorten the fallback timer.</details>

### RPC styles

<details><summary>13. A team wants gRPC for the phone-facing API too, for one schema everywhere. What does that cost?</summary>A proxy that translates gRPC-Web or Connect, and no bidirectional stream from the browser. HTTP caching also goes, so the <code>ETag</code> exchange stops working and every repeat read reaches the origin. Debugging moves from <code>curl</code> and browser tools to <code>grpcurl</code>. Generate the REST layer from the same schema instead.</details>

<details><summary>14. <code>Tail</code> drops the <code>Done()</code> case and only sends. A client disconnects mid-stream. When does the handler return?</summary>Only on its next <code>Send</code> after the stream has ended. The handler spends most of its time blocked on <code>&lt;-ch</code>, and a closed stream doesn't wake a channel receive. The stream ends at once if the client closed cleanly, or after about <code>Time + Timeout</code> = 40 s of keepalive if the client vanished without a FIN. Either way the handler waits for the next event before <code>Send</code> returns an error, and on a quiet topic that event may never come, so the subscription and goroutine leak.</details>

### Balancing and draining

<details><summary>15. Someone sets <code>MaxConnectionAge: 30s</code> to spread load faster. What does the order service pay?</summary>A TCP and TLS handshake and a new HTTP/2 preamble on every connection every 30 s, with the handshake CPU from section 3 on both sides. Calls in flight stay safe, because <code>GOAWAY</code> goes first. Short ages also synchronize, so connections opened together expire together and cause reconnect spikes. An age of minutes, with jitter, is the usual choice.</details>

<details><summary>16. The drain looks right, but every deploy spikes 5xx, and the errors are connection-refused rather than timeouts. Why?</summary>Connection-refused means traffic arrived after the listener closed, so the fault is in step 2, not step 4. Either the sleep is shorter than endpoint propagation, or the sleep plus the deadline exceeds the grace period and <code>SIGKILL</code> closes the listener mid-drain.</details>

## 12. Incidents

### First call after a quiet period fails, retry succeeds

Signal: `EOF` or reset on pooled connections, clustered after idle gaps, with a healthy backend.

<details><summary>Cause and fix</summary>The server or load balancer closed the idle connection before the client stopped offering it. Section 5 gives the ordering: client idle below server idle below L4 load balancer idle, and backend idle above an L7 load balancer's. Check those values against each other before you look at the application.</details>

### Every call pays a TLS handshake

Signal: new connections per second tracks requests per second, and handshakes per second is high with a low resumed share.

<details><summary>Cause and fix</summary>The pool isn't being reused. The usual causes are a new client per request, a body that nobody reads to the end, or <code>MaxIdleConnsPerHost</code> below real concurrency. Section 4 covers all three, with the 50-connection sizing the setting must cover.</details>

### Outbound connections fail with EADDRNOTAVAIL

Signal: tens of thousands of sockets in `TIME_WAIT` toward one destination, while that destination is healthy.

<details><summary>Cause and fix</summary>Ephemeral ports to one destination are exhausted. Section 3 puts the ceiling at about 470 new connections a second when the caller closes first. Connection reuse is the fix. A wider port range and more destination addresses only raise the ceiling.</details>

### Sockets pile up in CLOSE_WAIT

Signal: the `CLOSE_WAIT` count and open file descriptors both climb, and no traffic explains it.

<details><summary>Cause and fix</summary>The peer closed and the application never called <code>close()</code>. Section 3 explains why this is a file descriptor leak in application code and not a network fault. Find the code path that returns without closing a response body or a connection.</details>

### A long-lived connection goes quiet with no error

Signal: time since the last message exceeds the heartbeat interval, while the socket still reads as open.

<details><summary>Cause and fix</summary>The connection is half-open, usually because a NAT or load balancer dropped its idle entry. Sections 5 and 6 give the rule: a heartbeat shorter than the shortest idle timer on the path, and two or three missed replies treated as dead, on both ends.</details>

### gRPC connections closed with too_many_pings

Signal: `GOAWAY` with `too_many_pings` in client logs, and a reconnect rate that rose after a config change.

<details><summary>Cause and fix</summary>The client's keepalive interval is below the server's enforcement minimum, which defaults to 5 minutes. Section 9 shows the two values that must be set together: the client's <code>Time</code> and the server's <code>MinTime</code>.</details>

### One backend saturated, new ones idle

Signal: requests per second skewed across backends, while connections per backend are equal and few.

<details><summary>Cause and fix</summary>An L4 load balancer balances long-lived HTTP/2 connections, so each client stays on one backend. Section 10 gives the fixes: per-call L7 balancing or client-side balancing, with <code>MaxConnectionAge</code> as a bound.</details>

### A stream stops and nothing logs

Signal: time blocked in `Send` climbs, stream duration climbs, and nothing logs an error or a timeout.

<details><summary>Cause and fix</summary>The flow-control window is full because the receiver isn't reading. Section 7 explains why this is backpressure working correctly. Find the parked consumer, and check that the handler selects on the request context as section 9 shows.</details>

### Errors spike on every deploy

Signal: 5xx and connection-refused rates correlate with rollouts and stop when they end.

<details><summary>Cause and fix</summary>The drain is missing or in the wrong order. Section 10 covers it. Two faults are common: no wait for endpoint propagation, or a grace period shorter than the drain.</details>

### TLS CPU spikes whenever clients reconnect together

Signal: handshakes per second spikes with a low resumed share, and CPU follows it.

<details><summary>Cause and fix</summary>Clients pay full handshakes instead of resumed ones, at the cost section 3 calculates. Enable session resumption across the whole fleet with a shared ticket key, because a ticket is useless if the next connection lands on an instance that can't decrypt it (section 2). Prefer ECDSA certificates over RSA-2048.</details>

## 13. Limits of these mechanisms

- A successful `write()` means the local kernel took the bytes. Only a response shows that the peer received and processed them.
- TCP and TLS can't detect a peer that is reachable but stuck. Deadlines and application heartbeats can.
- On TCP, a connection can't survive an IP change. QUIC migration can, and only with connection-ID routing.
- HTTP/2 removes head-of-line blocking from the HTTP layer and leaves it in TCP, where one lost segment delays every stream on the connection.
- A gRPC deadline bounds how long the caller waits. Work already running on the server stops only if the handler checks its context.
- Nothing here gives exactly-once delivery. A retry after a timeout can run a request twice. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

When one of these mechanisms fails, decide whether the call fails closed, refusing to continue, or fails open, continuing in a weaker mode:

| Situation | Choice |
|---|---|
| Certificate validation fails | closed; never disable verification |
| HTTP/3 or UDP 443 unavailable | open; fall back to HTTP/2 |
| 0-RTT on a request that can't run twice | closed; complete the full handshake |
| Pool at `MaxConnsPerHost` | queue until the deadline, then fail fast |
| Drain deadline expires | close the remaining connections; clients retry the safe calls |
| Heartbeat missed 2 to 3 times | treat the connection as dead and reconnect |

> [!WARNING]
> A retry on a fresh connection is safe only for requests that can run twice. Go retries automatically only when it knows the request never left, or when the method is idempotent. A `POST` that failed after its bytes went out may already have run.

## 14. Interview use

This material belongs in an answer when the design has mobile clients or a high round-trip time, when one service calls another at a high rate, when connections stay open for a long time, or when the discussion turns to deploys and autoscaling.

A common form of the question is "the order screen is slow on mobile; what would you change?" A strong answer works through the costs in the same order as this note and puts a number on each step:

1. A fresh HTTPS call costs 3 RTT, so 600 ms at 200 ms RTT, and ten sequential calls cost 6 s.
2. Reusing one connection brings that to 2.4 s. Check the pool size and that every response body is read.
3. HTTP/2 sends the ten calls together on one connection, for about 600 ms.
4. HTTP/3 at the edge handles the phone's loss and network changes. Session resumption cuts handshake CPU, and 0-RTT helps requests that are safe to replay.
5. Cut the number of calls. An endpoint that returns everything the screen needs turns ten requests into one, and `ETag` revalidation makes repeat reads cheap.

| Question | Good answer | What a staff-level answer adds |
|---|---|---|
| Cost of an HTTPS request? | 3 RTT with TLS 1.3, so 600 ms at 200 ms RTT | handshake CPU; resumption and ECDSA keep a reconnect storm affordable |
| REST or gRPC? | REST for public APIs, gRPC internally | names the proxy a browser needs and the HTTP caching that is lost |
| Which keepalive? | the kernel probe versus socket reuse | adds the application heartbeat, and which hop needs which |
| Idle timeouts? | `client < server < LB` | only the client knows when it sends next; the timer that sets the limit is often an invisible NAT |
| Does HTTP/2 fix head-of-line blocking? | it multiplexes streams on one connection | it moved the blocking into TCP; six connections can win on a lossy path |
| Why is one backend hot? | L4 balancing of long-lived connections | L7 or client-side balancing as the fix, `MaxConnectionAge` as a bound |
| Deploy without failed requests? | fail readiness, drain, exit | the propagation wait, the last stream ID in `GOAWAY`, the grace period |

Mistakes that cost points:

- using the word "keepalive" without saying which one
- proposing gRPC for a public browser API without mentioning the proxy
- putting gRPC behind an L4 load balancer and assuming calls spread
- offering "restart the pods" as a deploy story
- claiming that HTTP/3 is faster everywhere

## 15. Quick reference

```text
§1  TCP         handshake = 1 RTT; state lives in two kernels and any middlebox on the path
§2  TLS 1.3     1 RTT fresh; resumption skips the signature; 0-RTT can be replayed
§3  cost        TCP 1 + TLS 1 + call 1 = 600 ms @ 200 ms RTT
                closer holds TIME_WAIT 60 s → ~470 new conns/s per destination
§4  reuse       one Transport per process · drain the body · pool size = rate × latency
§5  timers      client < server < L4 LB ; heartbeat < min(NAT, LB)
§6  liveness    TCP keepalive = dead peer · HTTP keepalive = socket reuse · app = heartbeat
§7  HTTP/2      streams on one connection ; head-of-line blocking moves to TCP
§8  HTTP/3      per-stream recovery ; migration needs connection-ID routing
§9  style       REST public · gRPC internal · stream when data arrives over time
§10 ops         L4 balances connections, L7 balances calls
                drain = readiness → wait → GOAWAY → finish → exit
```

| Timeout | Where | Typical | Rule |
|---|---|---|---|
| Dial | client | 1–5 s | bound the SYN |
| TLS handshake | client | 5 s | bound the second handshake |
| Response header | client | per endpoint SLO | bound a server that never answers |
| Client idle | client pool | 60 s | below server idle |
| Server idle | server | 120 s | above client idle, below an L4 load balancer's |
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
| `TIME_WAIT` | 60 s, fixed on Linux |
| Ephemeral ports | 32768–60999, so 28,232 |
| Give-up on unacknowledged data | about 15 min (`tcp_retries2 = 15`) |
| Browser connections per origin | 6 |
| Max concurrent streams | 100–128 typical, Go 250 |
| Go `DefaultTransport` | 2 idle per host, 90 s idle, no timeout |
| AWS ALB idle | 60 s default, 1–4000 s |
| AWS NLB idle | 350 s default; TCP listeners 60–6000 s, TLS listeners fixed |
| gRPC server `MinTime` | 5 min |
| Kubernetes grace period | 30 s |

| Mechanism | Where it lives |
|---|---|
| TCP connection | a socket record in each kernel, plus a file descriptor per process |
| NAT mapping | a row in a middlebox table, with an idle timer |
| QUIC connection | user-space state keyed by connection ID; the 4-tuple may change |
| TLS resumption | a ticket the client stores; the servers keep only the ticket key |
| HTTP/2 stream | a stream ID in frame headers on one TCP connection |
| gRPC call | one HTTP/2 stream, ending with a `grpc-status` trailer |
| Connection pool | a map from `(scheme, host, port)` to idle connections |
| TCP keepalive | a kernel timer on the socket |
| Graceful drain | a readiness flag, a `GOAWAY` frame, and a deadline |
| `TIME_WAIT` | a small kernel record that holds the 4-tuple for 60 s |

| Term | Means |
|---|---|
| 4-tuple | source IP and port, destination IP and port |
| ALPN | the TLS extension that picks the HTTP version |
| Half-open | one end still holds the connection after the rest of the path forgot it |
| `GOAWAY` | stops new streams and names the last one the server will finish |
| Head-of-line blocking | an item waits behind a slow or lost one it doesn't depend on |
| Middlebox | a NAT, firewall, or load balancer that keeps per-connection state |
| Migration | a QUIC connection surviving an address change |

## 16. Related notes

- [Single-Threaded Servers](02-single-threaded-servers.md): how one process holds many of these connections.
- [WebSockets and SSE](03-websockets-and-sse.md): long-lived browser connections and realtime delivery.
- [Public-Key Cryptography](../02-identity-and-access/01-public-key-cryptography.md): certificates and the TLS trust model behind section 2.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): how to make these retries safe.
- [Caching and Read Scaling](../07-read-path/01-caching-and-read-scaling.md): the HTTP caching layer in front of REST.
