# Connections, HTTP Versions, RPC Styles, And Realtime Patterns

A walkthrough of the networking stack as it actually shows up in production interviews, built one beat at a time. Each beat does one thing — sets up a problem, introduces one concept, or anchors an idea with a concrete example — and then stops, ready for the next move.

## "This Connection Is Open"

Picture this. Two machines on opposite sides of the planet. A user taps a button on a phone in Bangalore. A server somewhere in Virginia answers. We say: *the connection between them is open.* The phrase is so familiar that we stop hearing it.

But what *is* open, exactly?

Nothing physical. There is no tube of bytes running through the Atlantic. There is no router in the middle that "knows about" the connection — every router the packet passes through is stateless about that conversation. There isn't even a piece of wire that belongs to it.

What is open is an *agreement*. Two pieces of memory, one on each end, hold matching state — sequence numbers, window sizes, a few timers, a state machine — and as long as both pieces of memory agree that they belong to the same conversation, the connection exists. The instant either side forgets, it does not.

That sounds like a metaphysical hair-split. It is actually the single most important idea in this whole topic, and it never goes away. It just changes costume. Later, it becomes "the NAT box silently dropped the mapping," or "the load balancer reset the socket," or "the mobile client's IP changed and the connection died," or "the server thinks the keepalive is still valid but the client crashed an hour ago."

Every one of those failures is the same failure: **one party's belief about the connection no longer matches the other's, and neither one knows.**

So we're going to be careful from the start to keep three things separate, because real systems break exactly when they get fused:

- **What the transport guarantees.** A narrow, mechanical fact — for example, "if I write bytes to this socket and the write does not error, the kernel has accepted them for delivery." That is the floor. It says nothing about whether the peer will read them, or whether the path is still alive.
- **What the path can quietly do.** Routers, NATs, load balancers, proxies, firewalls. They are not part of either endpoint's state machine, and they do not have to tell anyone when they change their mind.
- **What the application has to layer on top.** Heartbeats, timeouts, retries, reconnects, resume tokens. Everything we build above the socket exists to detect and recover from disagreements between the first two.

Hold that frame. Every layer we add — TCP, TLS, HTTP, gRPC, WebSocket, the whole realtime patterns arc — is really an answer to one of those three concerns at a particular point in the stack. When we get lost, the way out will always be to ask: *which of the three am I actually doing right now, and what assumption am I making about the other two?*

## A Handshake Is The Cost Of Agreeing To Anything

The TCP three-way handshake is the first thing every textbook covers and the first thing every interviewer assumes you can sketch. The interesting question isn't "what packets does it send." The interesting question is **why does it exist, and what is it actually buying you?**

The handshake exists for exactly one reason: both sides need to agree on a starting sequence number before they can detect loss, reordering, or duplication. You cannot just start sending bytes. You must first synchronize counters that the rest of the connection will use to make sense of every packet that follows.

![TCP three-way handshake and four-way close](./assets/connections-protocols-and-realtime/01-tcp-handshake.svg)

Three packets, in order:

```text
client                                            server
  SYN, seq=ISN_c            ────────────────►       (LISTEN → SYN_RCVD)
                            ◄────────────────       SYN+ACK, seq=ISN_s, ack=ISN_c+1
  ACK, ack=ISN_s+1          ────────────────►
  ESTABLISHED                                       ESTABLISHED
```

The `ISN` (Initial Sequence Number) is randomized for security — predictable ISNs let an off-path attacker spoof packets into the connection. The handshake's third ACK is technically the moment both ends transition to ESTABLISHED, and it is the moment the application can start writing bytes.

Notice what the handshake gives you, narrowly: **one party's belief that the other party also has matching state**. It does not give you a wire. It does not give you delivery. It does not give you that the path will still be alive in five seconds. It gives you, at one specific instant, mutual acknowledgement that two ends have synchronized counters.

That's it.

The cost of that agreement is **one round trip** from the client's perspective before any application byte moves. One round trip from a phone in Bangalore to a server in Virginia is roughly 180–220 ms. From a mobile user in Lagos to a server in Frankfurt, it can be 250 ms or more. Every fresh TCP connection pays that bill before saying hello.

That is the number you have to internalize. **One round trip of pure setup, before the first byte of useful work.** Every subsequent optimization in this entire document — keepalive, connection pooling, HTTP/2 multiplexing, TLS resumption, HTTP/3's 0-RTT — exists to amortize, hide, or eliminate that bill. The handshake is the tax that everything else is structured to avoid paying twice.

There is one TCP feature, **TCP Fast Open**, that lets a client piggyback application data on the third ACK and skip the round trip on repeat connections. It is rarely deployed end-to-end because middleboxes strip the option. The lesson the protocol designers took from TFO's failure is the lesson the next protocols learned: if you want to skip handshakes, you cannot rely on the existing TCP path to cooperate. You have to start over. That is part of why HTTP/3 lives on UDP.

## The Close Is Where Real Operational Cost Hides

The handshake gets the textbook treatment. The close gets ignored. Then, in production, an operator wakes up at 3 a.m. to a load balancer running out of source ports, and discovers that closing is twice as expensive as opening.

TCP close is a **four-way** dance:

```text
side A                                              side B
  FIN                       ────────────────►       (CLOSE_WAIT — app must close too)
                            ◄────────────────       ACK
                            ◄────────────────       FIN (after app calls close)
  ACK                       ────────────────►
  TIME_WAIT (2 · MSL)                               CLOSED
```

It is four-way because each direction is independently closed. A "half-close" — where one side has said "I'm done sending" but is still willing to receive — is a perfectly legal TCP state. The application on each side has to actively call `close()` for its half to FIN.

Now the part nobody likes to remember. The side that *initiates* the close lands in **`TIME_WAIT`** for `2 · MSL` (Maximum Segment Lifetime, typically 60 seconds on Linux, sometimes 120). `TIME_WAIT` exists for a specific reason: if a stray retransmit of the dead connection's last segments arrives at the same four-tuple after the connection is closed, the kernel must be able to tell it apart from a brand-new connection that happens to reuse that four-tuple. The only way to be sure is to wait long enough that all such stragglers have died in flight.

The operational consequence:

> The side that closes first pays the resource cost. On a busy load balancer that initiates closes, `TIME_WAIT` sockets accumulate, and they hold ephemeral ports. You can run out of source ports long before you run out of CPU or memory.

This is why, in a well-designed system, **the client closes, not the server**. If the server closes first, every closed connection ties up a server port for a minute. If the client closes first, the cost lands on the client, where there's exactly one connection per user and it doesn't matter. We will see this principle re-emerge when we talk about HTTP idle timeouts — the rule "client idle timeout shorter than server idle timeout" is exactly the principle of letting the client be the one to FIN.

The narrow lesson is about ports. The general lesson is wider:

> Every state machine has a "winding down" phase that is more expensive than the "running" phase. Designs that account only for the steady state will fall over during shutdown.

Hold that. We'll meet it again under the name **draining** when we get to graceful shutdown.

## TLS Adds Identity And Forward Secrecy For The Cost Of Another Round Trip

The TCP handshake gives you "bytes from somewhere to somewhere else." It does not tell you *who* is at the other end, and it does not protect the bytes from anyone on the path. Both of those are the job of TLS, which sits on top of TCP as a second handshake.

The deep treatment of why TLS does what it does — the cryptographic primitives, the certificate chain, the trust binding, the *should I trust this public key in front of me right now* problem — lives in the public-key cryptography note. Here we will say only as much as the connection-lifecycle conversation needs.

![TLS 1.2 vs 1.3 handshake — what each round trip is doing](./assets/connections-protocols-and-realtime/02-tls-handshake.svg)

What TLS gives you on top of TCP:

| Job | Primitive doing it |
| --- | --- |
| "Am I talking to the right server?" | Certificate chain validation + hostname match (trust binding). |
| "Does this server actually possess the key in its certificate?" | A signature during the handshake, over data both sides can reproduce. |
| "How do we get a shared symmetric secret without sending one?" | Ephemeral key agreement (ECDHE). |
| "How do we protect the actual bytes of the request and response?" | Symmetric authenticated encryption — AES-GCM or ChaCha20-Poly1305. |
| "How do we make sure the handshake itself wasn't tampered with?" | A transcript hash mixed into key derivation, plus a `Finished` message authenticating the whole exchange. |

The cost — and this is the part the connection lifecycle has to absorb — is **another round trip** in TLS 1.3, or two in TLS 1.2.

| Version | Fresh handshake | Resumed (PSK / ticket) |
| --- | --- | --- |
| TLS 1.2 | 2 RTT | 1 RTT |
| TLS 1.3 | 1 RTT | 0 RTT (with `early_data`) |

Stack that on top of TCP's one RTT, and a brand-new HTTPS connection costs:

- **Fresh TLS 1.2**: 1 (TCP) + 2 (TLS) = 3 RTT before the first request. To a mobile user in Bangalore, ≈ 600 ms gone before "GET / HTTP/1.1" leaves the phone.
- **Fresh TLS 1.3**: 1 + 1 = 2 RTT. ≈ 400 ms.
- **Resumed TLS 1.3**: 1 + 0 = 1 RTT, or even 0 if you stack HTTP/3 on top (which we'll get to).

These numbers are why connection reuse, which we are about to spend several beats on, is not a micro-optimization. It is the difference between a snappy product and a sluggish one. The whole point of HTTP keepalive, of connection pooling, of session resumption, of HTTP/3's 0-RTT, is to make sure that the *next* request the user makes does not pay these bills again.

One subtle TLS-on-top-of-TCP feature worth naming explicitly, because it shows up in interview questions: **ALPN**, Application-Layer Protocol Negotiation. During the TLS `ClientHello` the client advertises the application protocols it speaks (`h2`, `http/1.1`, etc.), and the server picks one. This is how a single TLS port (443) transparently serves HTTP/1.1, HTTP/2, and even hands off to entirely different protocols on the same socket. Without ALPN, multi-version HTTP on a single port would not work.

The other one to name is **SNI**, Server Name Indication: the client tells the server in the `ClientHello` which hostname it wants, so a server hosting many virtual hosts on one IP can return the right certificate. SNI is what makes multi-tenant HTTPS possible. It is also what censors and corporate firewalls inspect to do hostname-based blocking, because it is one of the few parts of TLS still visible on the wire. (Encrypted Client Hello, ECH, is the work-in-progress that closes that gap.)

That's enough TLS for our purposes. The transport is now safe and authenticated; the handshakes are paid for. The question we have to spend the next several beats on is: **what does it cost not to pay those handshakes again?**

## Keepalive Is Two Different Things With The Same Name

Almost every confused on-call call about "the connection died" is a person using "keepalive" to mean one thing while their colleague uses it to mean a different thing. Let's burn this distinction in once.

There are two completely different mechanisms in production that share the word *keepalive*. They solve different problems, they live at different layers, and confusing them produces the worst kind of bug — the one where everyone is sure they configured it correctly.

**TCP keepalive** is an OS-level probe. After a long idle period, the kernel sends a tiny packet to the peer that demands an acknowledgement. If no ACK comes back after several retries, the kernel concludes the peer is dead and closes the socket. The defaults are pessimistic for interactive workloads:

```text
Linux defaults
  TCP_KEEPIDLE   = 7200s  (2 hours of idle before first probe)
  TCP_KEEPINTVL  = 75s    (between probes)
  TCP_KEEPCNT    = 9      (probes before giving up)
```

Two hours of idle before the first probe. The kernel was designed for an era where "idle" meant a forgotten telnet session, not a mobile chat app. Default TCP keepalive is essentially useless for detecting a dead peer in any reasonable time. If you want fast detection (≈ 60 s end-to-end), you tune all three on the listening socket:

```text
Practical tuning
  TCP_KEEPIDLE   = 30s
  TCP_KEEPINTVL  = 10s
  TCP_KEEPCNT    = 3
```

**HTTP keepalive** is something else entirely. It is the convention that a TCP connection, once established, is *reused* for many HTTP requests instead of being closed after each response. It does not send any probe packet. It does not detect anything. It just means "don't `close()` me when you finish this response — the next request is coming."

In HTTP/1.1, keepalive is the default. `Connection: keep-alive` is implicit. You opt out by sending `Connection: close`. The keepalive's mechanism is purely an agreement between client and server about whether to leave the socket open.

The two mechanisms are unrelated. You can have:

- TCP keepalive on + HTTP keepalive off → kernel probes a connection that is closed after every request anyway.
- TCP keepalive off + HTTP keepalive on → the typical setup; HTTP holds the socket open, kernel never probes.
- Both on → typical for long-lived gRPC connections; HTTP keeps it open, TCP probes for dead peers.
- Both off → a fresh TCP handshake for every request and no dead-peer detection. Very 1995.

The mental model that keeps these straight:

> **TCP keepalive** asks: *is the peer still there?*
> **HTTP keepalive** asks: *should we reuse the socket for the next request?*
>
> They answer different questions and they fail in different ways.

In real systems, HTTP keepalive is the optimization. It is the single most important latency win on any chatty API, because it eliminates the handshake bill for every request after the first. TCP keepalive is a backstop — useful, but its defaults are wrong and you have to set them yourself.

When we get to long-lived sockets (WebSocket, gRPC streaming), we will meet a **third** thing also called keepalive — an application-level ping/pong on top of an already-established socket. That one is yet again different. We'll name it carefully when we get there. For now, just two.

## Idle Timeouts Are A Race, And The Loser Pays

Once a connection is sitting idle in a pool, it has multiple timers ticking against it, and the first one to fire decides who closes the socket. Whoever closes the socket pays the cost we covered in the close beat — `TIME_WAIT`, port held, etc. And whoever's timer fires *while the other side is preparing to reuse it* causes the most annoying intermittent bug in HTTP networking.

Here is the full pyramid of timers, in roughly the order you have to think about them:

```text
TCP keepalive (kernel)         ── if enabled at all, minutes
HTTP client pool idle          ── 60–90s
HTTP server idle               ── 60–120s
Application heartbeat          ── 10–30s (only on long-lived sockets)
NAT idle timeout (path)        ── 60–600s, opaque to both ends
Load balancer idle             ── 60–350s, varies wildly
```

Two rules govern this pyramid.

**Rule 1: the client's idle timeout must be shorter than the server's, by a comfortable margin.** The client is the one that knows whether it intends to reuse a particular socket — its application is what decides when the next request happens. So the client should be the side that voluntarily tears down a no-longer-useful connection.

If you reverse this — server idle shorter than client idle — you produce the classic *first request after idle fails with `EOF` or `broken pipe`* bug. The server's idle timer fired one millisecond before the client tried to reuse the socket. The server sent FIN. The client wrote a request onto a socket whose FIN was already in flight. The write succeeds, the read returns EOF, the request fails for no reason the user understands.

The fix is one number:

```text
client.IdleConnTimeout  <  server.IdleTimeout       (by ≥ 2x)
```

**Rule 2: the entire client/server pyramid must be shorter than any NAT idle timeout in the path.** Otherwise the NAT silently drops its mapping for the connection while both ends still think it's alive. Now you have a half-open connection (next beat), and neither end will notice until the next write fails.

This rule is harder to satisfy than it sounds, because NAT timeouts vary by box and by traffic class, and you cannot see them. The defensive setting is: assume the path's idle is at least 60 s on cellular networks and tune everything else below that. If you actually need to hold a connection idle longer, send an application-level heartbeat that resets the NAT timer.

This is the *first* place we will name an application heartbeat as the answer to a transport-layer problem. It will not be the last. The pattern is general: when the transport's invisible state can go stale and you cannot tell, you push activity through the connection at a rhythm fast enough to keep the state alive. Every long-lived protocol on top of TCP rediscovers this, gives it a different name, and ships it as a feature.

## The Half-Open Connection Is The Silent Killer

Now the failure mode that defines all the patterns to come.

A **half-open connection** is one where one end believes the connection is alive and the other end does not. The causes are mundane:

- The peer process crashed, and its kernel did not get a chance to send a FIN.
- The peer machine power-cycled.
- A NAT or load balancer in the middle dropped its mapping while idle.
- A mobile client moved from Wi-Fi to LTE — the source IP changed, the four-tuple is no longer valid, and (in TCP) the connection is gone, even though the application still has a "live" socket handle.
- A network partition healed, but the routing table changed in the meantime, and packets that go out never come back.

What does the local end see during a half-open?

```text
read()    → blocks forever, or returns nothing for hours
write()   → succeeds (the kernel queues the bytes), and goes nowhere
peer      → if alive, may have already given up and forgotten this connection
```

This is the worst possible failure mode in a distributed system: a state of *false success*. The local end has no way to know. The kernel's view of the socket is fine. The file descriptor is open. The application's pointer is non-nil. None of those tell you that the *agreement* underneath is gone.

![Connection state machine, including the half-open trap](./assets/connections-protocols-and-realtime/03-connection-state-machine.svg)

There are three layers at which you can detect a half-open, and they correspond to three different time horizons:

| Layer | Mechanism | How fast it can detect | Cost |
| --- | --- | --- | --- |
| Kernel | TCP keepalive | Minutes (with default settings), tens of seconds (tuned) | Negligible |
| HTTP/2 | `PING` frame | Tens of seconds | Small framing overhead |
| Application | WebSocket ping, gRPC keepalive, your own | 10–30 s | A small heartbeat packet at your chosen rhythm |

For request/response HTTP, you usually do not need any of these — the request itself is the heartbeat, and a failed retry on a fresh connection covers the case. For long-lived sockets, the application heartbeat is **not optional**.

The mental model from here on out:

> Every long-lived socket needs an application-level ping. The interval must be shorter than every idle timeout in the path. The absence of a pong within a small multiple of the interval is your "the connection is dead, even though it looks fine" signal.

Burn that in. It is the same shape we will give to WebSocket, to gRPC streaming, to chat, to dashboards, to every realtime pattern in part 4. The transport cannot tell you the connection is dead. You have to build the detector.

## A Pool Is A Cache Of Handshakes, Not Of Connections

Now we can talk about pooling. And we can talk about it from the right angle.

The phrase *connection pool* is a little misleading. What you are caching is not the socket. The socket is cheap. What you are caching is the **handshake** — the 1–3 RTTs and the cryptographic work you already paid for to get to the ESTABLISHED state. Once you have an ESTABLISHED, encrypted, ALPN-negotiated connection to a host, throwing it away after one request is throwing away the most expensive thing in the request lifecycle.

A pool is, structurally, a cache:

```text
key:    (scheme, host, port)
value:  []connection
ops:    take()  → reuse an idle connection or dial a new one
        give()  → return a connection if still alive
        reap()  → close connections idle longer than IdleConnTimeout
```

Every HTTP client library implements one. Go's `http.Transport` is the canonical reference. The default `http.DefaultClient` uses `http.DefaultTransport`, which is fine for hobby code and lethal for production. Three reasons, and each one is a fully-formed interview answer:

- **`MaxIdleConnsPerHost = 2`**. If you call one backend heavily, every third concurrent request opens a brand-new connection — and pays the handshake bill — because the pool can only cache two idle ones at a time.
- **No per-host max in flight**. A burst of 10 000 concurrent requests to the same host produces 10 000 sockets. You will exhaust file descriptors before you exhaust everything else.
- **No `Timeout` on the client**. A hung server hangs your goroutine forever. Your service inherits its dependencies' failure modes for free.

The shape of a production-grade transport, then, is not interesting because of any one knob. It is interesting because **every knob is a defence against a specific production failure**:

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

Read it as a defensive specification, not a configuration:

| Knob | What failure it defends against |
| --- | --- |
| `Dialer.Timeout` | Bounds the SYN — a network black hole cannot park a goroutine indefinitely. |
| `Dialer.KeepAlive` | Turns on OS-level TCP keepalive so dead peers are eventually detected. |
| `TLSHandshakeTimeout` | Same, for the second handshake. A misbehaving TLS terminator cannot stall you. |
| `ResponseHeaderTimeout` | A slow server that accepts your request but never responds is bounded. |
| `IdleConnTimeout` | The reaper that satisfies rule 1 from the previous beat (client < server). |
| `MaxIdleConnsPerHost` | The cache-size knob; too small and you re-handshake constantly. |
| `MaxConnsPerHost` | The DoS-protection-of-yourself knob; bursts queue rather than DoS the backend. |
| `Client.Timeout` | The total deadline — including reading the response body. The blunt outer fence. |

There is one rule about transports that is more important than any individual knob:

> **One Transport per process, shared across all requests.** Allocating a new `http.Client` per call defeats the entire pool. Every request pays the handshake bill. Every connection becomes a one-shot. This is the single most common Go HTTP performance bug in real services.

And one rule about responses that is its peer:

> **Always drain the response body before closing it.** Otherwise the framing position of the underlying socket is undefined and Go cannot tell where the next response starts, so the connection is dropped from the pool. `io.Copy(io.Discard, resp.Body)` then `resp.Body.Close()`. If you forget, your pool slowly empties under load and you start dialing fresh sockets for no apparent reason.

![Connection pool on the client; graceful drain on the server](./assets/connections-protocols-and-realtime/09-connection-pool-and-draining.svg)

A side note about HTTP/2 that this beat would be incomplete without. Because HTTP/2 multiplexes many concurrent streams over one TCP connection, your pool to a single host typically converges to **one connection**, with hundreds of concurrent streams interleaved on it. `MaxConnsPerHost` becomes a cap on a non-issue. The relevant ceiling shifts to `SETTINGS_MAX_CONCURRENT_STREAMS`, negotiated per direction during the connection. Go's transport handles this transparently; you mostly don't tune it. The lesson is that the *shape* of pooling changes when the underlying protocol multiplexes — but the *purpose* (don't pay the handshake bill twice) does not.

## Draining Is The Mirror Image Of Connecting

A node has to shut down. There are in-flight requests on long-lived connections. The bytes are halfway through being written. The keepalive socket is sitting idle waiting for the next request. What do you do?

The wrong answer is `os.Exit(0)`. Every in-flight request becomes a client-visible error. Every keepalive socket dies in mid-conversation. Your p99 spikes. Your on-call wakes up.

The right answer is a **drain**, which is the mirror image of connecting: the state machine has to walk back through its states deliberately, with each transition acknowledged, just like the four-way close at the TCP layer but raised to the application's connection lifecycle.

A clean drain has five steps:

```text
1. Stop accepting new clients.
   (Flip /readyz to 503 so the LB stops sending traffic.)

2. Tell existing keepalive clients to go away after their current request.
   (HTTP/1.1: Connection: close on the response.
    HTTP/2 and gRPC: GOAWAY frame with the last accepted stream id.)

3. Wait for in-flight requests to finish.
   (Bounded by a deadline so a stuck request cannot block forever.)

4. Force-close anything still hanging when the deadline expires.

5. Exit.
```

The shape in Go is canonical:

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

	ready.Store(false)              // step 1: LB starts draining us
	time.Sleep(5 * time.Second)     // wait for LB to actually notice

	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	if err := srv.Shutdown(ctx); err != nil {
		log.Printf("forced shutdown: %v", err)
	}
}
```

That `time.Sleep` looks ugly. It is also load-bearing. Step 1 only works if the load balancer notices the `/readyz` flip *before* you stop accepting. A Kubernetes readiness probe runs every 5–10 s by default. If you go straight from "ready" to "shut down" you race the probe, and the LB will send new requests to a server that has already closed its listener — those requests get connection refused.

The pattern, in one sentence:

> A graceful drain is two-phase: first announce that you are leaving, wait for the system to notice, *then* actually leave.

This is the same pattern that shows up later in **edge-node deploys** for realtime systems, where you'd have a chat server with 50 000 WebSockets attached that needs to rotate cleanly. The drain steps are the same; only the messages change. We will return to this in the realtime arc.

One subtle thing about draining HTTP/2 in particular: the `GOAWAY` frame carries the highest stream ID the server promises to process. Streams beyond that ID are rejected — the client is expected to retry them on a new connection. Done correctly, this gives you a graceful rebalance: clients shed onto other nodes one stream at a time, and no in-flight request is lost. Done incorrectly — typically by forgetting to send `GOAWAY` at all — you produce the same broken-pipe storm as a naive shutdown.

Two paragraphs that close the connection-lifecycle arc.

We have walked the full lifecycle: a TCP handshake to agree on counters, a TLS handshake on top to agree on identity and keys, a pool to amortize the cost of those agreements across many requests, idle and heartbeat policies to keep the pool's contents honest, a half-open detector for when the transport silently disagrees with us, and a drain to take it all down without breaking anything. Every later layer assumes this floor.

The floor's recurring lesson, in one line: **every long-lived agreement decays silently if you don't push something through it at a rhythm shorter than every timer in the path.** Hold that. We're going to climb on top of it now.

## HTTP Versions Are Three Answers To One Question

We are about to spend three beats on HTTP/1.1, HTTP/2, and HTTP/3. They look like three different protocols. They are best understood as **three successive answers to the same question:**

> How do we put more concurrent requests on fewer connections?

The motivation is everything we just covered. Connections are expensive — three round trips of handshake, plus a TLS handshake, plus a cold pool to populate. The browser wants to load a hundred resources for one page. The mobile app wants to call ten APIs for one screen. The naive design — one TCP connection per HTTP request — pays the handshake bill a hundred times per page. The protocol designers spent thirty years pushing that bill down.

Each version chips away at a different head-of-line blocker. **Head-of-line blocking** (HOL) is the situation where one slow item delays an unrelated item that happens to be queued behind it. The history of HTTP is the history of pushing HOL down one layer at a time.

![Head-of-line blocking moves down the stack with each HTTP version](./assets/connections-protocols-and-realtime/05-http-versions-hol.svg)

| Version | HOL lives at | The fix it brings |
| --- | --- | --- |
| HTTP/1.1 | The HTTP layer (one request at a time per connection) | Persistent connections; six parallel connections per origin as a workaround |
| HTTP/2 | The TCP layer (loss on one segment stalls every stream) | Streams multiplexed on one connection; HPACK; flow control |
| HTTP/3 | Nowhere, by design (per-stream sequence over UDP) | QUIC; built-in TLS; connection migration; mandatory encryption |

Read across the rows and you can see the pattern. Each version's "fix" creates a new ceiling that the next version has to break. HTTP/1.1's six-connection workaround is what HTTP/2's multiplexing eliminates. HTTP/2's TCP-level HOL is what HTTP/3 eliminates by abandoning TCP. None of these protocols are about "better features." They are all about the same number: **how many independent things can move on one connection without blocking each other?**

The three beats that follow take one version each. The question to carry through them is not "how does it work?" but "what is the new floor it sets, and what does that floor cost?"

## HTTP/1.1: One Request At A Time, Pretending Otherwise

HTTP/1.0 opened a fresh TCP connection per request. HTTP/1.1 added **persistent connections** as the default — `Connection: keep-alive` is implicit — and a feature called **pipelining**, which lets the client send request 2 without waiting for response 1.

Pipelining sounds like multiplexing. It is not. Pipelining requires responses to come back **in order**. If response 1 is slow, response 2 is sitting on the server's send buffer, fully ready, but it cannot be transmitted until response 1 is done. Worse, if response 1 is so slow that the client gives up and retries, every pipelined request behind it has to be re-sent too.

This is HOL at the HTTP layer. Browsers tried pipelining, hit two specific failure modes — broken intermediaries that did not respect the ordering rule, and the catastrophic re-send pattern — and gave up around 2014. Pipelining is effectively dead in real browsers. Persistent connections are universal.

So in HTTP/1.1, the practical situation is:

```text
on one persistent connection: one outstanding request at a time
to get parallelism: open more connections
to avoid the handshake tax: reuse them
```

That last line is the *raison d'être* of the connection pool. Browsers settled on **six parallel connections per origin** as a de facto default, which is why developers used to do "domain sharding" — serving images from `cdn1.example.com`, `cdn2.example.com`, etc., to get more parallel connections. The whole industry built workarounds around this number.

The Go code for an HTTP/1.1 client is interesting only for what *fails* in it. The naive version:

```go
// DON'T do this in real code.
resp, _ := http.Get("https://api.example.com/users/1")
defer resp.Body.Close()
data, _ := io.ReadAll(resp.Body)
```

Three production sins in three lines: no shared transport (default pool), no timeout, no error handling. The version that ships looks like the production transport from the previous beat, plus disciplined response handling:

```go
resp, err := sharedClient.Get("https://api.example.com/users/1")
if err != nil {
	return fmt.Errorf("get user: %w", err)
}
defer func() {
	io.Copy(io.Discard, resp.Body) // drain so socket returns to pool
	resp.Body.Close()
}()
if resp.StatusCode/100 != 2 {
	return fmt.Errorf("get user: status %d", resp.StatusCode)
}
return json.NewDecoder(resp.Body).Decode(out)
```

The server side has its own discipline. Every public-facing `http.Server` in Go needs the timeout pyramid, which is the same pyramid from the idle-timeout beat, expressed as Go fields:

```go
srv := &http.Server{
	Addr:              ":443",
	Handler:           mux,
	ReadHeaderTimeout: 5 * time.Second,   // defends against Slowloris
	ReadTimeout:       15 * time.Second,  // full request must arrive in time
	WriteTimeout:      30 * time.Second,  // response must complete in time
	IdleTimeout:       120 * time.Second, // keepalive socket reap
}
```

`ReadHeaderTimeout` is the most often missed knob. Without it, a Slowloris-style attacker can dribble headers one byte every minute and your server will hold the connection open indefinitely, eating goroutines. There is no good reason ever to leave it unset on a public-facing server.

HTTP/1.1 is dismissed by people who like newer things, but it has a quality those newer things still envy: it is **fully debuggable with `curl` and a tcpdump**. Every header is plain text. Every request is independent. Every error is observable in tooling that has existed for thirty years. That is not a small property in production, and it is one of the reasons HTTP/1.1 will outlive everyone reading this.

But the ceiling — one request per connection, even with pipelining — is real, and it is what HTTP/2 exists to break.

## HTTP/2 Multiplexes At The Cost Of Coupling

HTTP/2 fixed HOL at the HTTP layer the way you would expect: by letting many requests share a connection. The mechanism is **streams**.

One TCP connection carries many independent virtual channels, each identified by a stream ID. Frames from different streams are interleaved on the wire. The client can have a hundred requests in flight at once on the same socket, each with its own response.

The vocabulary you should be able to draw on a whiteboard:

| Concept | What it is |
| --- | --- |
| **Frame** | The unit of transmission. 9-byte header (length, type, flags, stream id) plus payload. |
| **Stream** | A virtual channel. Odd-numbered IDs are client-initiated; even are server-initiated. |
| **HPACK** | Header compression. Both sides maintain a dynamic table; common headers become 1-byte references. |
| **Flow control** | Per-stream and per-connection windows. The receiver advertises how many bytes it'll buffer; the sender must not exceed. |
| **`MAX_CONCURRENT_STREAMS`** | A negotiated cap on simultaneous streams (typical default: 100–250). |
| **`PING` frame** | Application-level liveness check; the peer must echo immediately. |
| **`GOAWAY` frame** | "I will not accept new streams beyond ID N." The graceful-shutdown primitive. |

The improvement over HTTP/1.1 is dramatic on clean wires. One connection, no head-of-line at the HTTP layer, header compression that often shrinks a 1 KB request to 100 bytes after the first few. For a typical web page with 100 resources from one origin, HTTP/2 cuts both the handshake count and the per-request overhead by an order of magnitude.

Then comes the catch, and you have to know it for the interview:

> **Head-of-line blocking still exists in HTTP/2 — but it has moved down to the TCP layer.**

Why? Because all those streams are multiplexed onto a single TCP connection. TCP gives the application bytes *in order*. If a single segment is lost in transit, TCP's receiver buffers everything after it and pauses delivery until the missing segment is retransmitted and reassembled. From the application's perspective, *every* stream pauses until that one packet is recovered. With HTTP/1.1's six connections, a packet loss only stalls one stream. With HTTP/2's single connection, it stalls all of them.

On a clean wire — a wired browser to a datacenter — this is invisible. On a noisy wire — a 4G phone moving between towers, with 1–3% packet loss — HTTP/2 can actually be *worse* than HTTP/1.1's six connections, because every loss now stalls every concurrent request instead of just one. This is the entire motivation for HTTP/3, which we get to next.

Flow control is the other HTTP/2 concept that surprises people in production. The receiver advertises a window — "I am willing to buffer N bytes for this stream" — and the sender must not send more than the window allows. If a consumer is slow to read, its window shrinks; the sender's writes block once the window hits zero. Done right, this is exactly the backpressure you want — the slow consumer cannot overwhelm itself. Done naively, you produce a stream that mysteriously stops making progress because the consumer goroutine was parked waiting on something else, and the producer is blocked on the window. The lesson:

> **HTTP/2 has built-in backpressure. The peer that doesn't `read()` quickly enough will block the peer that's trying to `write()`.** Park a consumer goroutine for too long and you stall the corresponding producer. This is correct behavior. It is also surprising the first time you meet it.

In Go, HTTP/2 is on by default when you use TLS. `http.Server` with `tls.Config` advertises `h2` via ALPN and auto-negotiates. `http.Transport` does the same on the client side. To confirm, check `resp.Proto`:

```go
resp, _ := sharedClient.Get("https://example.com/")
log.Println(resp.Proto) // "HTTP/2.0" if negotiated
```

For plaintext HTTP/2 (`h2c`, used inside a service mesh where the sidecar handles TLS), the standard library does not negotiate it for you; you need `golang.org/x/net/http2/h2c`:

```go
import "golang.org/x/net/http2"
import "golang.org/x/net/http2/h2c"

h2s := &http2.Server{}
srv := &http.Server{
	Addr:    ":8080",
	Handler: h2c.NewHandler(mux, h2s),
}
```

That is the entire HTTP/2-specific surface you typically touch in Go. The rest of the protocol is hidden underneath the same `http.Handler` interface, which is one of the standard library's quieter achievements.

## HTTP/3 Moves The Problem Off TCP Entirely

HTTP/3 takes the next logical step. If TCP is the problem — its single sequence space, its all-or-nothing delivery — then to remove the problem you have to move off TCP. HTTP/3 runs on **QUIC**, a transport protocol that lives in user space on top of UDP.

The pitch is straightforward:

| Property | What QUIC does |
| --- | --- |
| **Streams** | Each stream has its own sequence space. A drop on stream 3 does not stall streams 5 or 7. |
| **Encryption** | Mandatory and folded into the transport. There is no unencrypted QUIC. |
| **Handshake** | 1 RTT for fresh connections (TLS 1.3 is integrated, not layered). 0 RTT on resumption. |
| **Connection ID** | A connection is identified by an opaque ID inside the packet, not by the four-tuple. |
| **Loss recovery** | Modern, packet-number based. ACKs explicitly identify the packets they cover. |
| **User-space implementation** | Stack lives in the application, not the kernel. |

The connection-ID property is the one that matters most to mobile. With TCP, a connection's identity *is* its four-tuple `(src ip, src port, dst ip, dst port)`. The instant any one of those changes — and on mobile, the source IP changes every time you walk from Wi-Fi to LTE — the connection is gone. The application has to reconnect, re-handshake, re-resume, all of it.

With QUIC, the connection ID is what identifies the conversation. The four-tuple can change underneath. The client's IP changes from a Wi-Fi address to a 4G address; the next QUIC packet arrives with the same connection ID, the server recognizes it, and the conversation **migrates** seamlessly. No handshake, no retry, no user-visible pause. For a chat app or a video stream, this is the difference between "it just works" and "the call dropped when I left the building."

The honest tradeoffs are real:

- QUIC's stack lives in user space. The CPU cost per byte is higher than kernel TCP, which has had thirty years of hardware offload and tuning. Datacenter east-west traffic on reliable networks is often *slower* with QUIC than with TCP+TLS+HTTP/2. The win is on noisy, mobile, public-internet links.
- The mandatory encryption is good security; it also means middleboxes cannot inspect QUIC the way they can inspect TLS-over-TCP (where SNI and ALPN are visible). Some networks block UDP, some throttle it, and corporate proxies frequently can't terminate it.
- Operational tooling is younger. Wireshark works; tcpdump shows you encrypted nonsense; debugging is harder than with HTTP/1.1.

The deployment pattern that has emerged in 2025-era production: **terminate HTTP/3 at the edge** (CloudFront, Cloudflare, Envoy with quic-go) and let the origin speak HTTP/2 over TCP. This captures the mobile-side wins without taking on the QUIC maturity risk in your own code. Until your origin servers have a real reason to need connection migration or per-stream loss recovery, the edge is where HTTP/3 belongs.

In Go, the standard library does not yet ship HTTP/3. The community library is `github.com/quic-go/quic-go/http3`, which exposes a familiar shape:

```go
import "github.com/quic-go/quic-go/http3"

// server
srv := &http3.Server{
	Addr:    ":443",
	Handler: mux,
}
log.Fatal(srv.ListenAndServeTLS("cert.pem", "key.pem"))

// client
client := &http.Client{
	Transport: &http3.RoundTripper{},
}
resp, err := client.Get("https://example.com/")
```

That is fine for experiments and the rare production case where the origin really should speak HTTP/3. For most services, the answer is to terminate at the edge and not touch quic-go in your own code.

## A Single Lost Packet Is The Whole Story

Now stack the three versions on top of each other in your head. The question — "what happens when one segment is lost?" — is the cleanest way to compare them.

```text
HTTP/1.1, six connections
  loss on connection 3 → stream 3 stalls
  streams 1, 2, 4, 5, 6 keep going
  the other five connections paid handshake costs you could have avoided

HTTP/2, one connection
  loss on the one connection → ALL streams stall
  recovery is fast on a clean wire, brutal on a noisy one
  but the handshake was paid once

HTTP/3, one connection, many streams over UDP
  loss on stream 3 → only stream 3 stalls
  other streams keep going
  handshake paid once, mobile migration handled for free
```

That is the entire history of HTTP performance in three bullets. Each version trades a different cost. HTTP/1.1 trades handshake bills for HOL isolation. HTTP/2 trades HOL isolation for handshake amortization. HTTP/3 tries to get both at the cost of moving to user space and giving up some middlebox compatibility.

You will not pick a single answer for your whole product. A typical 2026 system serves HTTP/3 at the edge to mobile users, HTTP/2 for the long tail and east-west origin traffic, and falls back to HTTP/1.1 transparently for clients that don't speak the newer versions. The browser, the CDN, and the origin negotiate via ALPN per connection. The application code does not change. This is the protocol stack working as intended.

That closes the HTTP-versions arc. We have established what a connection costs, how to keep one warm, and how the protocol on top of it has been rewritten three times to put more work on fewer connections. The next arc moves up another layer: **once you have a bidirectional ordered byte stream, what conventions can you build on top of it for application-level communication?** That is the RPC styles arc.

## An RPC Style Is A Convention Over The Same Bytes

We have spent ten beats getting to "encrypted, multiplexed, ordered, authenticated bytes between client and server." Now we have to decide what to *say* with those bytes. That is the RPC styles question.

It is worth saying out loud what an RPC style is and is not. An RPC style is **a convention about message shape, lifecycle, and serialization** layered on top of the transport we just built. It is not a new transport. It is not a separate protocol stack. REST, gRPC, WebSocket, SSE, and long polling all run over the same TCP-or-QUIC plus TLS plus HTTP foundation. They differ in what they teach you to *do* with that foundation.

![Six RPC shapes — pick by the conversation, not by fashion](./assets/connections-protocols-and-realtime/06-rpc-styles-shapes.svg)

The question to ask of any RPC style, every time, is:

> What shape of conversation does this style make easy, and what shape does it make hard?

Some styles make request/response easy (REST, gRPC unary) and streaming awkward. Some make streaming easy (gRPC streaming, WebSocket, SSE) and caching awkward. Some make browser compatibility easy (REST, WebSocket, SSE) and high-throughput binary RPC awkward. None of them is universally better. The mistake an L4 engineer makes is "we should use gRPC for everything because it's faster." The mistake an L5 engineer makes is "we should use WebSocket for everything because realtime is the future." The staff-level move is to match the style to the conversation shape and to be able to defend the choice.

The next six beats take one shape each. Carry this question through them: *what conversations does this make natural, and what conversations does it make wrong?*

## Request/Response Is The Default For A Reason

**REST** is HTTP used the way HTTP intends to be used. Resources have URLs. Verbs are HTTP methods. Representations are JSON (usually) over the wire. Cacheability falls out of the protocol. No framework on top, no IDL, no codegen, no special infrastructure. Anyone with `curl` can poke it.

The honest argument for REST in 2026, against all the fashion: **it is the only RPC style that is fully observable, fully cacheable, and fully understood by every piece of infrastructure between you and the user**. Every CDN, every load balancer, every proxy, every API gateway, every browser dev-tool, every WAF, every monitoring tool knows what an HTTP request is. The instant you adopt a more exotic shape, you start losing pieces of that stack.

When REST is right:

- Public APIs consumed by unknown clients. Anyone with a tool from any vendor can use it.
- CRUD-shaped domains — entities with IDs, lifecycles, validation.
- Cacheable reads. `Cache-Control`, `ETag`, `If-None-Match`, `Vary` are mature and work all the way to the edge.
- Anywhere "human-readable in a log" is operationally valuable.

When REST is wrong:

- High-frequency internal RPC between services. The verbosity of JSON and the parsing cost add up. gRPC will be 5–10× faster on the wire and 5× smaller, often without changing your service code.
- Streaming. You *can* hack streams onto REST (chunked transfer encoding, server-sent events), but a protocol designed for streams is cleaner.
- Strict cross-language schemas. You can document REST APIs with OpenAPI, but the schema is not the wire format, and the discipline depends on humans.

A handler that ships:

```go
mux.HandleFunc("GET /v1/orders/{id}", func(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")

	order, err := store.GetOrder(r.Context(), id)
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
		w.WriteHeader(http.StatusNotModified)
		return
	}

	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("ETag", etag)
	w.Header().Set("Cache-Control", "private, max-age=10")
	_ = json.NewEncoder(w).Encode(order)
})
```

This handler is six lines of business logic and nine lines of HTTP discipline. The discipline matters: the `ETag` gives any well-behaved client (or any well-behaved CDN) a path to skip the body when nothing has changed. The `Cache-Control` tells the client and any private cache to hold the response for 10 seconds. None of that is REST being clever. It is HTTP being HTTP, with REST being the convention that lets you use it correctly.

The mental model:

> REST gets a lot of leverage for free, because the infrastructure between client and server understands HTTP natively. Every other style on this list has to either reimplement that leverage or live without it.

## gRPC Trades Inspectability For Density

**gRPC** is a framework that runs over HTTP/2 and uses **Protocol Buffers** as its IDL and wire format. A unary gRPC call is structurally identical to a REST request — one request, one response — but with three properties REST does not natively provide.

| Property | What it gives you |
| --- | --- |
| **Schema-first** | A `.proto` file defines messages and services. Code generation in every major language. Breakage is a compile error, not a runtime error. |
| **Binary, compressed** | A typical Protobuf payload is 30–50% the size of equivalent JSON, and parses 5–10× faster. |
| **Multiplexed for free** | Because gRPC speaks HTTP/2, hundreds of concurrent calls share one connection. No client-side connection management. |

The cost is what gRPC gives up by being a binary, non-HTTP-native protocol:

- Inspectability. `curl` cannot speak gRPC. You need `grpcurl` (which most engineers don't have installed). Wireshark needs the proto descriptors to decode payloads. Logs are gibberish unless you instrument explicitly.
- Cacheability. There is no `ETag`-equivalent in gRPC. Every call hits the server.
- Browser support. Browsers cannot speak gRPC directly; you need gRPC-Web with a proxy, and gRPC-Web supports only unary and server-streaming.
- Operational tooling. Less mature than HTTP. Fewer dashboards know what a `code.NotFound` is.

So the right reading is: **gRPC is the right answer for internal service-to-service RPC where density and schema discipline matter, and the wrong answer for public APIs where ergonomics and inspectability dominate.** Plenty of companies have learned this the expensive way by starting with gRPC for everything and ending up with REST gateways in front of every gRPC service.

A unary call's schema and code shape:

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
// server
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

func serve() error {
	ln, err := net.Listen("tcp", ":50051")
	if err != nil { return err }
	s := grpc.NewServer(
		grpc.KeepaliveParams(keepalive.ServerParameters{
			Time:    30 * time.Second,
			Timeout: 10 * time.Second,
		}),
	)
	pb.RegisterCatalogServer(s, &catalog{})
	return s.Serve(ln)
}
```

The `KeepaliveParams` lines are the part that matters for the lifecycle arc. They configure gRPC's own keepalive — a periodic HTTP/2 `PING` frame sent every `Time` seconds, with the connection torn down if the peer doesn't pong within `Timeout`. **This is gRPC's answer to the half-open detection problem we identified earlier.** Without it, a long-idle gRPC connection through a NAT silently breaks, and the next call hangs until the OS-level TCP keepalive eventually fires (minutes later, if at all).

On the client side, the symmetric configuration is `keepalive.ClientParameters`. The interview-relevant rule:

> gRPC keepalive interval must be shorter than the shortest NAT idle timeout in the path. For service-to-service inside a datacenter, 30 s is fine. For traffic that crosses cellular networks or hostile middleboxes, drop it to 10–20 s.

This is the same rule from the idle-timeout beat, applied to a long-lived RPC connection. The mechanism is gRPC-specific; the principle is universal.

## The Three Shapes Of A Stream

gRPC exposes three streaming shapes, and each one fits a different conversation:

| Shape | The conversation |
| --- | --- |
| **Server streaming** | One request, many responses. "Tail this log." "Stream me progress events." "Give me the search results as they arrive." |
| **Client streaming** | Many requests, one response. "Upload these chunks; ack me with the total when done." "Batch these writes; commit them atomically." |
| **Bidirectional** | Both sides send asynchronously. "Chat." "Telemetry with server-driven backpressure." "Two-way control plane." |

The schema:

```proto
service Telemetry {
  rpc Tail(TailRequest) returns (stream Event);              // server stream
  rpc Upload(stream Chunk) returns (UploadAck);              // client stream
  rpc Chat(stream Message) returns (stream Message);         // bidi
}
```

The server-streaming shape — one of the most useful and least-used patterns in gRPC:

```go
func (s *telemetry) Tail(req *pb.TailRequest, srv pb.Telemetry_TailServer) error {
	ch, cancel := bus.Subscribe(req.Topic)
	defer cancel()

	for {
		select {
		case <-srv.Context().Done():
			return srv.Context().Err()
		case ev := <-ch:
			if err := srv.Send(&pb.Event{Body: ev}); err != nil {
				return err // peer gone
			}
		}
	}
}
```

The shape is identical to the SSE handler we will see later. The mechanism is different — HTTP/2 streams instead of `text/event-stream` — but the *conversation* is the same: one request kicks off a long-running pump of events to the caller. The choice between gRPC server streaming and SSE is the choice between "the consumer is another service" (gRPC) and "the consumer is a browser" (SSE).

The bidi shape requires interleaving sends and receives, typically in two goroutines:

```go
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

	for line := range readLines(os.Stdin) {
		if err := stream.Send(&pb.Message{Body: line}); err != nil {
			return err
		}
	}
	stream.CloseSend()
	return <-done
}
```

The thing to know about gRPC streaming that surprises engineers in production:

> `Send` blocks when the per-stream HTTP/2 flow-control window is exhausted. If you call `Send` faster than the peer drains, your goroutine parks until the window opens.

This is the HTTP/2 backpressure mechanism from the previous beat, reaching up through gRPC into your application code. It is correct behavior — the slow consumer must be able to slow the fast producer — but it surprises people who expect a fire-and-forget. The defensive shape is to wrap `Send` in a `select` against `srv.Context().Done()` so that a dead client unblocks you:

```go
select {
case <-srv.Context().Done():
	return srv.Context().Err()
default:
}
if err := srv.Send(&pb.Event{...}); err != nil {
	return err
}
```

Without the `Done()` check, a peer that crashes mid-stream can park your producer for a long time before the underlying connection times out. With it, you get prompt cleanup.

## A WebSocket Is Just A Promise Both Sides Will Keep Reading

WebSocket is the protocol that gives browsers an honest bidirectional channel. A WebSocket starts as a normal HTTP/1.1 request with `Upgrade: websocket`. The server responds `101 Switching Protocols`. After that, the same TCP socket is reused as a framed bidirectional message channel — both ends can send any time without an HTTP round-trip per message.

The right way to think about a WebSocket is not as a "real-time protocol." It is as **a promise both sides make to keep reading**. The transport gives you a bidirectional byte stream; WebSocket adds tiny framing so you can send discrete messages; everything else — what messages mean, when to ping, how to reconnect, how to recover from a gap — is your application's job.

When WebSocket is the right answer:

- Browsers, two-way conversation. gRPC bidirectional streaming does not work in browsers (gRPC-Web supports only unary + server-stream). WebSocket is the path of least resistance.
- Game-shaped interactions, where every keystroke or mouse-move matters and the per-message HTTP overhead is too much.
- Any browser ↔ server conversation where the server needs to push *and* receive, and where SSE's one-way limit is too restrictive.

When WebSocket is the wrong answer:

- Server-to-client only (notifications, dashboards, log streams). **SSE is simpler, browser-native, and reconnects itself.**
- Server-to-server inside a datacenter. gRPC bidi is faster, typed, and has better tooling.

A server that ships, using `coder/websocket` (formerly `nhooyr.io/websocket`, the cleaner of the two popular Go libraries):

```go
import "github.com/coder/websocket"

http.HandleFunc("/ws", func(w http.ResponseWriter, r *http.Request) {
	conn, err := websocket.Accept(w, r, &websocket.AcceptOptions{
		OriginPatterns: []string{"app.example.com"},
	})
	if err != nil { return }
	defer conn.CloseNow()

	ctx, cancel := context.WithTimeout(r.Context(), 10*time.Minute)
	defer cancel()

	go pinger(ctx, conn) // mandatory, see below

	for {
		typ, data, err := conn.Read(ctx)
		if err != nil { return }
		if err := conn.Write(ctx, typ, data); err != nil { return }
	}
})

func pinger(ctx context.Context, c *websocket.Conn) {
	t := time.NewTicker(20 * time.Second)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			pingCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
			err := c.Ping(pingCtx)
			cancel()
			if err != nil {
				c.Close(websocket.StatusPolicyViolation, "ping timeout")
				return
			}
		}
	}
}
```

The pinger is not decoration. It is load-bearing. Without it, a WebSocket through a NAT will silently die — the four-tuple gets dropped, neither end notices, and reads block until the OS-level TCP keepalive fires (typically too late to matter). With it, you have an application heartbeat at a rhythm shorter than any path timer.

This is the *third* time we have named this pattern. We saw it at the kernel level (TCP keepalive), at the protocol level (HTTP/2 `PING` frame, gRPC keepalive), and now at the application level for WebSocket. Every layer in the stack rediscovers the same idea: **if the agreement underneath you can decay silently, push something through it on a rhythm**.

One last thing about WebSocket that often gets missed: **the message-framing semantics are weak**. A "message" is either text or binary, and that is the whole type system. WebSocket does not give you request/response correlation — if you want it, you build it yourself by including a message ID and matching it up on the receiver. The minute you find yourself building request/response over WebSocket, you have rebuilt a poorer version of HTTP/2 streaming. That is a signal to step back and ask whether WebSocket was the right shape in the first place.

## SSE Is The Forgotten Right Answer

**Server-Sent Events** is the simplest possible streaming protocol, and it is the right answer for an embarrassingly large number of "we need realtime" requirements that get answered with WebSocket.

The shape: an HTTP GET that never closes, with a response body of `data: ...\n\n` events. The browser exposes it as `new EventSource('/stream')`. Built-in automatic reconnect. Built-in resume via a `Last-Event-ID` header that the browser sends on reconnect with the ID it last saw. No special framing, no upgrade, no proxy gymnastics, no special LB handling. It is just HTTP, with the response body left open.

It goes one direction: server to client. That is the only thing it does. If you need bidirectional, you need WebSocket. If you do not, SSE is almost certainly the right answer.

A server that ships:

```go
http.HandleFunc("/stream", func(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	flusher, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "streaming not supported", http.StatusInternalServerError)
		return
	}

	lastID, _ := strconv.ParseInt(r.Header.Get("Last-Event-ID"), 10, 64)
	ch := events.SubscribeAfter(lastID)
	defer events.Unsubscribe(ch)

	for {
		select {
		case <-r.Context().Done():
			return
		case ev := <-ch:
			fmt.Fprintf(w, "id: %d\nevent: %s\ndata: %s\n\n", ev.ID, ev.Type, ev.JSON)
			flusher.Flush()
		}
	}
})
```

Look at what is happening in 25 lines. The browser opens the stream. The server reads `Last-Event-ID` from the request headers (the browser sends it automatically on reconnect, with the last ID it saw before the disconnect). The server replays from that point, then live-tails new events. If the connection dies, the browser reconnects automatically with backoff, sends the new `Last-Event-ID`, and the server resumes from there.

We are going to spend a whole beat on resume tokens in the realtime arc. SSE is the *built-in* version of that pattern, baked into the protocol, costing you three lines of code. It is one of the cleanest engineering designs in the whole web stack, and it is wildly underused.

SSE versus WebSocket, side by side:

| | SSE | WebSocket |
| --- | --- | --- |
| Direction | server → client only | bidirectional |
| Reconnect | built into browser | DIY |
| Resume | built in (`Last-Event-ID`) | DIY |
| Goes through proxies | yes, it's plain HTTP | usually but verify |
| Binary | text only (base64 for binary) | yes |
| Browser support | universal | universal |
| Number of connections from one tab | limited to 6 over HTTP/1.1 per origin (HTTP/2 fixes this) | one per `new WebSocket()` |
| Complexity to ship right | low | medium |

The rule:

> For server-to-client push, **default to SSE**. Adopt WebSocket only when you actually need client-to-server messaging on the same connection.

Slack, Discord, and Notion all use SSE for non-trivial subsets of their realtime fanout, despite being famous for "WebSocket-shaped" products. The shape of the conversation, not the brand of the company, determines the right answer.

## Long Polling Is The Floor Of The Fallback Pyramid

The last RPC shape we have to name is the one nobody puts on their resume: **long polling**.

Long polling is REST. The client sends a normal HTTP GET. The server *holds the response open* until it has something to say, or until a timeout (typically 25–30 s), at which point it closes the response and the client immediately reopens.

```go
http.HandleFunc("/poll", func(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 25*time.Second)
	defer cancel()

	since, _ := strconv.ParseInt(r.URL.Query().Get("since"), 10, 64)
	ch := events.SubscribeAfter(since)
	defer events.Unsubscribe(ch)

	select {
	case <-ctx.Done():
		w.WriteHeader(http.StatusNoContent) // client will repoll
	case ev := <-ch:
		_ = json.NewEncoder(w).Encode(ev)
	}
})
```

It is the floor of the fallback pyramid for one reason: **it works absolutely everywhere**. Every corporate proxy that strips `Upgrade` headers and breaks WebSocket. Every weird captive portal. Every smart-TV browser with a deficient HTTP/2 stack. Every embedded device with a tiny TCP stack. Every IPS that nukes long-lived connections. Long polling crosses them all, because it is just an HTTP request that takes 25 seconds to complete.

The cost is real. Long polling is the most expensive of the realtime options per message — every event roughly costs an HTTP request and a fresh connection cycle (with HTTP/2 in flight, this is much less painful, but still nontrivial). Latency per message is higher because of the request-cycle overhead. Throughput is worse.

But the lesson is one staff engineers internalize:

> Build your realtime client to negotiate a transport: try WebSocket first, fall back to SSE if WebSocket fails, fall back to long polling if SSE fails. The fallback exists for the 0.1% of traffic that runs through environments you cannot fix.

In 2026, Slack still has a long-polling path. Facebook Messenger still has one. Every serious realtime product still has one. It is not glamorous, but it is what makes the system *reachable*.

## Picking The Right Shape Is Picking The Right Conversation

The decision matrix you can carry into an interview:

| Conversation shape | The style that matches |
| --- | --- |
| Public, cacheable read | REST |
| Internal service-to-service RPC, dense traffic | gRPC unary |
| One request, many responses to a service | gRPC server streaming |
| One request, many responses to a browser | SSE |
| Many requests, one response | gRPC client streaming, or chunked POST |
| Two-way, server-to-server | gRPC bidirectional |
| Two-way, browser ↔ server | WebSocket |
| Server-to-browser firehose | SSE (default), WebSocket (if also receiving) |
| Anywhere weird proxies live | Long polling fallback |

The anti-pattern this matrix is trying to prevent: **adopting the most exotic shape "in case we need it later."** WebSocket-for-everything looks slick in a demo and turns into an ops nightmare — every load balancer, every health check, every retry policy, every metric dashboard has to understand long-lived sockets, and most of them don't, by default. The defensive rule is the staff-level move:

> REST until you have a concrete reason. gRPC for internal where the density wins. Streaming only when the data shape demands it. Realtime only when the user-experience requirement is "tell me without me asking" — not just "tell me quickly when I do ask."

That closes the RPC styles arc. We can now build conversations of every shape on top of a single connection. The next arc is the highest: **what do you actually build with these shapes when the product is realtime?**

## A Realtime System Is A Promise To Catch You Up

You might think that the hard problem in a realtime system is the *push* — how to deliver a message to a user *while they're online*. It is not. The push is easy. You have a socket; you write to it.

The hard problem is the **reconnect**.

A user closes their laptop. A train enters a tunnel. A phone runs out of battery. A network switches from Wi-Fi to LTE. A deploy rolls the edge node holding the connection. A flaky middleware drops the socket. In every one of these cases, the user disappears, and the system has to keep working without them — and then, when they come back, **the system has to catch them up on what they missed**.

That is the promise. It is the core of every realtime product. "While you were away, here is what happened." Chat: here are the messages. Notifications: here are the alerts. Dashboards: here is the new state. Collaboration: here are the edits, in an order that converges with what everyone else saw.

Without that promise, "realtime" is a euphemism. With it, you have a product that feels alive across disconnects.

The promise sounds simple. It is not. Implementing it correctly is what separates a one-week prototype from a production system that survives network partitions, rolling deploys, multi-region failures, and millions of concurrent users. The next several beats unpack what the promise actually demands.

The first question to settle, because every later piece depends on it:

> When the user comes back, **how does the server know what they missed?**

If you can answer that for your system in one sentence — "every event has a server-assigned monotone ID, and the client persists the last one it saw" — you have the kernel of a real realtime architecture. If you cannot, you do not yet have a realtime system. You have a stateful push system that loses messages when the connection breaks.

We will spend several beats unpacking that answer, but it is the heart of everything that follows.

## The Same Five Primitives, Every Time

Before we dive into any specific realtime feature, we are going to name the parts. The same five primitives appear in every realtime system worth shipping. Once you can name them, every product — chat, dashboards, presence, collaboration, notifications, multiplayer — becomes "the same machine with different events on top."

![The cast of characters in any realtime architecture](./assets/connections-protocols-and-realtime/07-realtime-fanout.svg)

The five primitives, in the order you'll meet them in any design conversation:

1. **Fanout.** One event needs to reach N subscribers. The backend has to know who is interested. Usually a pub/sub bus does the hard part.
2. **Connection affinity.** Once a client is connected to edge node X, the system has to know that, so events for that client are delivered through X. If a deploy moves the user to node Y, the affinity has to follow.
3. **Heartbeat.** An application-level ping/pong on every long-lived connection. The transport cannot tell you when a connection is half-open; you have to build the detector.
4. **Reconnect.** When the connection dies, the client must reopen — with backoff, with jitter, with a session token that the server can use to skip re-authentication and skip cold-start work.
5. **Resume token + delivery gap recovery.** When the client reconnects, it tells the server the last event ID it acknowledged. The server replays everything since, then resumes the live stream.

This is the **Core Realtime Sentence**, and it will be the skeleton every subsequent beat hangs off:

> A client maintains a connection to an edge node. The edge node delivers events from a fanout bus. A heartbeat keeps the connection honest. On disconnect, the client reconnects with a session token and a resume cursor. The server replays missed events and the live stream resumes.

When we look at presence, chat, collaboration, notifications, dashboards — we will, in each case, name how that pattern uses these five primitives. The technologies change. The skeleton does not.

The reason this works as a frame is that **none of the five primitives are optional**. A system that skimps on any one of them fails in a characteristic way:

| Missing primitive | The bug you'll ship |
| --- | --- |
| No fanout abstraction | Edge nodes form an N² mesh. Cannot scale past a few dozen nodes. |
| No affinity | Cross-node routing for every event. Bus melts under load. |
| No heartbeat | Half-open connections accumulate. Presence becomes a lie. |
| No reconnect-with-jitter | Thundering herd on every outage recovery. Cluster self-DoSes. |
| No resume token | Every disconnect loses messages. Users see gaps in chat history. |

This table is the cheat sheet for "what would you build for X?" The answer always starts: **the same five primitives. The pattern decides what each carries.**

## Fanout Is Always Indirection

The first primitive. A user emits an event. Some N subscribers need to see it. The question: **how does the event get from one to N?**

There are essentially three architectures, and you should be able to name all of them in an interview:

**Architecture A: Direct push.** Edge servers — the ones holding the WebSockets — talk to each other directly. When edge-1 receives a message for a user on edge-2, edge-1 makes a direct call to edge-2 and asks it to deliver. Works fine for a dozen edge nodes. Falls apart at hundreds because of N² mesh complexity, brittle service discovery, and the impossibility of routing without a full peer map.

**Architecture B: Pub/sub bus.** All edge nodes subscribe to a message bus — Redis pub/sub, NATS, Kafka, RabbitMQ, whatever. When an event happens, the originating edge publishes to a channel; every edge subscribed to that channel receives it and pushes to its local clients. The bus handles cross-node routing. The edges become stateless about each other.

**Architecture C: Routing layer.** A separate service maintains the "user → edge node" mapping. Events go to the routing service, which forwards to exactly the right edges. More efficient than broadcast (no edge wakes up for events that don't concern its clients), more complex than pub/sub (needs its own scaling story for the routing service).

In practice, **B is the right answer for 95% of systems**, including Slack, Discord, Pusher, and most internal company-built platforms. The reason is operational: the pub/sub bus is the single point you have to scale, and there is mature infrastructure for doing so. Direct push has worse failure modes; routing layers add complexity that is rarely justified until you are very large.

The shape in Go with Redis pub/sub:

```go
type Edge struct {
	rdb     *redis.Client
	clients sync.Map // userID → *websocket.Conn
}

func (e *Edge) Attach(userID string, c *websocket.Conn) {
	e.clients.Store(userID, c)
	go e.pumpFromBus(userID, c)
}

func (e *Edge) pumpFromBus(userID string, c *websocket.Conn) {
	sub := e.rdb.Subscribe(context.Background(), "user:"+userID)
	defer sub.Close()
	ch := sub.Channel()
	for msg := range ch {
		_ = c.Write(context.Background(), websocket.MessageText, []byte(msg.Payload))
	}
}

// Anywhere in the system: emit an event to a user.
func Publish(rdb *redis.Client, userID, body string) error {
	return rdb.Publish(context.Background(), "user:"+userID, body).Err()
}
```

This is the kernel of every "send a message to a user no matter which server they're on" system. The bus does the cross-node routing for you. You scale by adding edge nodes; the bus absorbs the fan-in.

One specific gotcha you should know cold:

> **Redis pub/sub is at-most-once.** A subscriber that disconnects mid-publish loses the message. There is no replay buffer.

For at-most-once fanout (events that are ephemeral and can be missed — typing indicators, cursor positions, low-importance dashboards), Redis pub/sub is perfect. For at-least-once fanout (chat messages, notifications, anything the user expects to see when they come back), you need **Redis Streams** or **Kafka** with consumer groups instead. We come back to this exact distinction in the resume-token beat — fanout and persistence are different concerns and the right architecture uses one bus for each, not one for both.

The mental model:

> **Fanout is always indirection.** The bus exists so that producers don't have to know who the consumers are, and consumers don't have to know where the producers live. The pattern is the same whether you implement it with Redis, NATS, Kafka, Postgres LISTEN/NOTIFY, or in-memory channels in a monolith.

## Affinity Is What Lets You Send To "That User"

Once a client is connected to edge node X over a long-lived socket, **that socket lives on node X**. There is no migrating it. If the next event for that user lands on node Y, node Y has no socket to write to. Either:

- The bus broadcasts to every edge, and only X reacts because only X has the subscription. (Pub/sub model.)
- A router knows the user is on X, and routes to X. (Routing-layer model.)

In both architectures, *new* connections from the same user should preferably land on the same edge node. Cache locality, reconnect locality, the simple fact that some state (like a per-user rate limiter or a session cursor) is cheaper to keep on one node than to replicate. This is **affinity**.

Four ways to implement it, in increasing order of sophistication:

| Mechanism | How it works | When to use |
| --- | --- | --- |
| **Cookie-based** | LB sets a cookie on first connect; subsequent connections from the same cookie go to the same backend. | Browsers; works for most consumer products. |
| **Source IP hash** | LB hashes the client IP to pick a backend. | Stable IP environments; breaks on NAT and mobile. |
| **Consistent hashing on user ID** | Client gets a token whose contents map to a node via a hash ring. | Multi-region, partition-tolerant, application-aware routing. |
| **Sharded by user ID at a router** | A separate routing service owns the mapping. | Largest scales; gives you online migration. |

For a chat product with millions of users, the typical layout: L4 or L7 load balancer in front, sticky by an `sid` cookie that maps to a backend via consistent hashing. New users get assigned to the least-loaded shard by a placement service. The mapping survives LB restarts because it's deterministic.

Why affinity matters even when your bus is broadcasting to everyone:

> Without affinity, every event hits the bus, even events between two users on the same edge. With affinity, the edge node can short-circuit those: if Alice sends a typing indicator to a chat where the only other connected user is Bob, and Bob is on the same edge, the edge delivers it locally without round-tripping the bus.

For chat with bursty typing indicators, this is the difference between "the bus is the bottleneck at 100K users" and "the bus is the bottleneck at 10M users." Affinity is the optimization that lets you scale fanout to the size of the bus, not the size of the user base.

One subtle thing about affinity that surprises designers: **it must survive deploys**. If you rotate an edge node and all its users land on different new nodes, you have shed the affinity benefit until they settle. With consistent hashing on a stable user ID, the rebalance is minimal — only the keys in the failed node's range move. With cookie-based stickiness, every reconnect is fresh. With source IP hashing, mobile users churn constantly. The choice has long tails in operational behavior.

## Heartbeats Live At Three Layers, And You Need All Three

We have now seen application heartbeats three times, in three different costumes:

1. TCP keepalive in the kernel.
2. HTTP/2 `PING` frames at the protocol layer.
3. WebSocket ping (or gRPC keepalive) at the application layer.

For a realtime system, you need to think about all three at once, because each catches a different failure at a different time scale:

| Layer | Catches | Time scale | Tuning |
| --- | --- | --- | --- |
| Kernel TCP keepalive | Dead peer, NAT mapping eviction | Minutes (defaults), tens of seconds (tuned) | `KEEPIDLE=30s, KEEPINTVL=10s, KEEPCNT=3` |
| HTTP/2 PING | Half-open at the transport | Tens of seconds | gRPC `keepalive.Time = 30s` |
| Application ping | App deadlock, slow consumer, NAT idle on long sockets | 10–30 s | WebSocket ping every 20 s |

The application heartbeat is the only one fast enough to support an interactive product. Build it into the client and server from day one. The generic shape, in Go:

```go
func heartbeat(ctx context.Context, ping func(context.Context) error, period, timeout time.Duration) {
	t := time.NewTicker(period)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			pingCtx, cancel := context.WithTimeout(ctx, timeout)
			err := ping(pingCtx)
			cancel()
			if err != nil {
				// the connection is dead; let the outer code decide what to do
				return
			}
		}
	}
}
```

That is the entire pattern. Tick on a period; ping with a timeout; bail if it fails. Every realtime system in the world has some version of this loop running per-connection.

A production refinement to know about:

> **Instrument pong latency as a metric.** A creeping pong latency precedes a connection failure by minutes. It is your earliest signal that a path is getting sick — before any actual error has happened.

If you have to pick one metric to graph on your realtime dashboard, pong p95 is a strong candidate. It rises before reconnect rate rises, which rises before failed-message-delivery rises. The closer to the symptom, the later the signal.

One last subtlety. There is a trap where engineers reach for "send a `PING` more often, so we detect failures faster." This is a tempting move. It is also a way to set the heartbeat rate that breaks under load — every connection, even idle ones, generates traffic; the cluster wakes up constantly; mobile users burn battery. The right rate is **the longest interval that still detects failures within your product's tolerance**, which is usually 20–30 s for chat and 5–10 s for trading-class dashboards. Tighter than that and you are buying detection speed at a cost that compounds across millions of connections.

## Reconnect Is The Most Underestimated Code Path

Connections die. The client must reopen, and it must do so **politely**. A thundering herd of reconnects after a deploy or an outage can take a cluster down that would otherwise have recovered fine.

The mistake to avoid is the immediate fixed-rate retry:

```go
// DON'T do this in real code.
for {
	if err := dial(); err == nil { return }
	time.Sleep(1 * time.Second)
}
```

Every client retries at the same rhythm. The system that just came back up sees a precisely-aligned wave of reconnects every second. It saturates and falls over again, restarting the wave.

The defensive pattern is **exponential backoff with full jitter**:

```go
func reconnect(ctx context.Context, dial func(context.Context) error) error {
	const base = 500 * time.Millisecond
	const max = 30 * time.Second
	attempt := 0

	for {
		err := dial(ctx)
		if err == nil {
			return nil
		}
		attempt++

		backoff := base * (1 << min(attempt, 6)) // capped doubling
		if backoff > max {
			backoff = max
		}
		wait := time.Duration(rand.Int63n(int64(backoff))) // FULL jitter

		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(wait):
		}
	}
}
```

Three rules govern the reconnect strategy:

| Rule | Why |
| --- | --- |
| **Always jitter.** Uniform random in `[0, backoff]` is the "full jitter" strategy, and empirically the best. | Synchronized retries cause synchronized outages. Jitter desynchronizes the herd. |
| **Cap the maximum.** A client that's been disconnected for an hour should retry every 30 s, not every 4 h. | A disconnect that lasts forever should still let the user reconnect within a bounded time once the system recovers. |
| **Reset on lasting success.** After a successful connection that survives, say, 60 s, reset `attempt = 0`. | Otherwise a flapping connection ramps up its backoff forever and the user never reconnects promptly. |

The **session token** is what makes reconnect cheap. On first connect, the server issues a token bound to the user's session, validity window, and some routing hints. On reconnect, the client presents the token; the server skips re-authentication, skips cold-start work, and resumes the stream from the cursor (next beat).

A reasonable session token shape:

```text
{
  "user_id":   "u_123",
  "session":   "sess_abc",
  "device":    "dev_ios_42",
  "issued_at": 1716480000,
  "expires_at": 1716566400
}
```

Signed by the server (JWT or simpler), validated on every reconnect. The session token is what lets reconnect be a fast path — the slow path of "verify password, look up user, load profile, attach devices" runs once at first login and not on every cellular handover.

The full picture for a robust reconnect loop:

```text
client persists:
  - session token (issued at first login)
  - last_event_id (resume cursor, updated continuously)

on disconnect:
  schedule reconnect with full-jitter exponential backoff
  on retry:
    dial WS with Authorization: Bearer <session_token>
    on connect:
      send Last-Event-ID: <last_event_id>
      receive replay of events > last_event_id
      receive live stream from there
      reset backoff counter after 60s of stability
```

That loop is the spec for the realtime client in every shipping product. Memorize the shape.

## A Resume Token Is The System's Promise To Tell You What You Missed

This is the central beat of the realtime arc. The mechanic deserves its own page, because it is the one that turns a fragile push system into a durable one.

The promise: **the client was offline; messages came in; on reconnect, the client gets everything it missed, in order, with no gaps.**

The mechanism that delivers the promise:

1. Every event the system emits has a **monotonically increasing ID**, assigned by the server. Per stream or per user, depending on the granularity.
2. The client **persists the last ID it acknowledged** — in localStorage, in app state, on disk. The persistence is non-negotiable; if the client forgets, you cannot resume.
3. On reconnect, the client sends the last ID it saw, in a header or in the first message: `Last-Event-ID: 12345`.
4. The server's reconnect path: replay every event with `id > 12345` for the channels this client subscribes to, then resume the live stream.

![Resume token and delivery gap recovery](./assets/connections-protocols-and-realtime/08-resume-and-gap-recovery.svg)

This requires the server to **retain events** for at least the longest expected client disconnect. Three storage shapes solve this in production:

| Storage shape | What it gives | What it costs |
| --- | --- | --- |
| **Per-user inbox** | Pending events queued per recipient; drained on delivery and ACK | Multiplies storage by recipient count; bad for high-fanout channels |
| **Per-channel log** | Events appended to a channel's log; subscribers track cursors | Scales beautifully; native to Kafka, Redis Streams, NATS JetStream |
| **Hybrid** | Channel logs plus per-user cursors | Cleanest for products with both user-targeted and channel-targeted events |

Per-channel log is the dominant choice for modern systems. Slack, Discord, and most modern chat products use a variant. The shape is straightforward to implement on Redis Streams:

```go
// Producer: append an event to a channel's stream.
func emit(rdb *redis.Client, channel string, body []byte) (string, error) {
	return rdb.XAdd(ctx, &redis.XAddArgs{
		Stream: "chan:" + channel,
		Values: map[string]any{"body": body},
		MaxLen: 10000, // keep the last 10K events; older are trimmed
		Approx: true,  // approximate trimming is much cheaper
	}).Result()
}

// Consumer: replay from the client's last seen ID, then live-tail.
func consume(rdb *redis.Client, channel, lastID string, out func(id string, body []byte)) error {
	if lastID == "" {
		lastID = "0" // "from the beginning"
	}
	for {
		res, err := rdb.XRead(ctx, &redis.XReadArgs{
			Streams: []string{"chan:" + channel, lastID},
			Block:   30 * time.Second,
			Count:   100,
		}).Result()
		if err == redis.Nil {
			continue // no new messages within the block window; loop
		}
		if err != nil {
			return err
		}
		for _, s := range res {
			for _, m := range s.Messages {
				body := []byte(m.Values["body"].(string))
				out(m.ID, body)
				lastID = m.ID
			}
		}
	}
}
```

`XREAD` with `BLOCK` is a long-lived call that returns when new messages arrive — same idea as long polling, but happening *inside the system* between the edge and the bus. The combination of **trimmed stream** (`MaxLen`) and **client cursor** gives you a bounded storage budget with up-to-`MaxLen` of gap recovery.

The interview-level summary of the resume mechanism, in one sentence to memorize:

> **Every event carries a monotone server-assigned ID. The client persists the last ID it saw. On reconnect, the server replays everything after that ID, then resumes the live stream. Delivery is at-least-once; the client deduplicates by ID.**

There is one more thing to know, because it is the source of the most common subtle bug in resume implementations:

> **The cursor must be persisted by the *client*, not by the server.** If the server tries to track per-client cursors authoritatively, it has to write on every ACK — which scales poorly and creates a single point of failure. The client persists the cursor locally; the server is stateless about delivery and only knows how to replay from a given point. This is the same shape as Kafka consumer offsets being held by the consumer, not the broker.

That is the gap-recovery primitive. The next beat handles the case where the gap is bigger than your retention can hold.

## What Happens When The Gap Is Bigger Than Memory

The client was offline for a week. Your stream only retains 10 000 events. The cursor is invalid — it points at a position that has been trimmed away.

There is no clever way around this. The retention window is finite. The disconnect window is unbounded. Sometimes they cross.

The right response is to **fall back to a snapshot**, treating the reconnect as a fresh start:

1. **The server detects the cursor is too old.** The requested ID is older than the stream's trim point. `XREAD` returns an explicit error in Redis Streams; Kafka returns `OFFSET_OUT_OF_RANGE`.
2. **The server sends a snapshot of the current state instead of a replay.** For chat: the last page of messages in the channel. For a dashboard: the current chart state. For a collaborative document: the current canonical version. Plus a fresh cursor pointing at "now."
3. **The client treats the snapshot as a restart.** It deduplicates by message ID against anything it already had; it shows the user that they may have missed messages; it then begins live-tailing from the new cursor.
4. **The user is notified.** "You missed N messages — scroll up to load history." Pagination over the historical store, not the live stream.

The snapshot-plus-stream pattern is everywhere once you start looking:

| Product surface | Snapshot | Live stream |
| --- | --- | --- |
| Chat | Last page of messages | New messages on the channel |
| Notifications | Recent inbox | New notification events |
| Collaborative doc | Current canonical document | Subsequent ops/edits |
| Live dashboard | Current chart state | New metric ticks |
| Multiplayer game | Current world state | New state deltas |
| Kafka consumer | Compacted topic latest values | New messages on the topic |

**One mechanism. Six product surfaces.** This is the staff-level realization: the same primitive — snapshot + delta stream, with a cursor that bridges them — solves problems that look superficially unrelated. Every realtime product has to choose its snapshot shape, its delta shape, and the cursor format that lets the two compose.

The operational signal you have to watch:

> **Track the "cursor too old" rate as an SLI.** It is a leading indicator that your retention window is undersized for the actual user disconnect distribution. If it climbs, either you increase retention, you build snapshots, or you accept some user-visible gaps.

Most products that look like they "just work" actually have all three lined up: long-enough retention for the median case, snapshot fallback for the long tail, and a UI that gracefully tells the user when they have missed something. The interview-quality answer to "what happens when the user has been offline for a month?" is not "we replay everything." It is "we have a snapshot path; here is what triggers it; here is what the user sees."

## Presence Is A TTL With A Bus Attached

Now we can apply the five primitives to specific patterns. The first one, presence — "show me who's online" — turns out to be the simplest, which is why we start with it.

The shape:

- Every connected client emits a heartbeat. You can use the WebSocket ping for free, or send an application message every N seconds.
- The server records a **TTL key** per user: "`user X` is online on `edge Y` until time `T`." Each heartbeat refreshes the TTL.
- When `T` passes without refresh, the key expires. The user is offline.
- Queries — "is this user online?" — are a key lookup. Listing online users in a group is a batch lookup.

In Redis, the implementation is almost embarrassingly small:

```go
const presenceTTL = 45 * time.Second
const heartbeatPeriod = 20 * time.Second

func markOnline(rdb *redis.Client, userID, edgeID string) error {
	return rdb.Set(ctx, "presence:"+userID, edgeID, presenceTTL).Err()
}

func renew(rdb *redis.Client, userID string) error {
	return rdb.Expire(ctx, "presence:"+userID, presenceTTL).Err()
}

func onlineIn(rdb *redis.Client, userIDs []string) ([]string, error) {
	keys := make([]string, len(userIDs))
	for i, u := range userIDs {
		keys[i] = "presence:" + u
	}
	vals, err := rdb.MGet(ctx, keys...).Result()
	if err != nil { return nil, err }
	online := make([]string, 0, len(userIDs))
	for i, v := range vals {
		if v != nil {
			online = append(online, userIDs[i])
		}
	}
	return online, nil
}
```

The whole pattern is one Redis key per user, refreshed on every heartbeat. The interesting choices are in the constants:

| Constant | Why this value |
| --- | --- |
| `heartbeatPeriod = 20s` | Shorter than typical NAT idle. Frequent enough to be responsive. |
| `presenceTTL = 45s` | About 2× the heartbeat. One missed beat is normal jitter; two means the user really is gone. |

**The 2× ratio is the rule.** TTL = 2 × heartbeat is the defensive setting. Equal to the heartbeat and a single missed packet drops the user offline. Much more than 2× and the system shows users as online long after they have left.

Where presence gets interesting:

> **Presence changes are themselves events.** When user X comes online, every friend of X should be notified. That is a fanout. For sparse social graphs (typical chat), publish to a `presence:friends_of_X` channel. For dense graphs (a Slack workspace with 10 000 members), batch the notification — coalesce the "online" events from the last second into one update, send the diff.

Two production rules:

- **Don't query presence per page load.** Cache the result on the edge for a few seconds. A workspace UI that re-fetches presence on every keystroke will melt your Redis.
- **Don't put authoritative state in presence.** Presence is approximate by design — the TTL gives you a 45 s window of "I might be wrong." If your application needs a hard "is this user reachable right now?" decision, use the connected-edge mapping directly, not the presence cache.

Presence is the cheapest pattern in this arc to implement and the most often broken in production, because engineers assume TTL keys "just work" and don't think about the 2× rule, the cache-on-the-edge rule, or the change-fanout rule until something breaks.

## Chat Is A Channel Log Plus A Bus

Chat is the canonical realtime product, and once presence is in place, almost everything else falls out of the five primitives.

The shape:

- A **channel** is a per-conversation stream. Redis Stream or Kafka topic, partitioned by channel ID with consistent hashing.
- A **send** appends to the channel's stream (`XADD`) and publishes a notification on the bus (`PUBLISH chan:<id>`). The publish carries only the message ID; the body lives in the stream.
- An **edge node** subscribed to `chan:<id>` receives the notification, fetches the message from the stream, and writes it to the WebSocket of every locally connected client subscribed to that channel.
- A **client** receives the message, displays it, and updates its persisted `last_seen_id` for that channel.
- **History** lives in a separate store (Cassandra, DynamoDB) and is paged in over REST.

The send path, in Go:

```go
type Deps struct {
	Stream *Streams  // wraps Redis XADD / XREAD
	Bus    *PubSub   // wraps Redis PUBLISH / SUBSCRIBE
	Hist   *History  // wraps Cassandra / DynamoDB writes
}

func sendMessage(ctx context.Context, d *Deps, channelID, userID, body string) error {
	msg := Message{
		From: userID,
		Body: body,
		TS:   time.Now().UnixMilli(),
	}

	id, err := d.Stream.Add(ctx, channelID, msg)
	if err != nil { return err }

	// Fanout: notify subscribers via the bus.
	if err := d.Bus.Publish(ctx, "chan:"+channelID, id); err != nil {
		// Best-effort. Live readers may miss this one event; resume will recover it.
		log.Warn(ctx, "bus publish", "err", err)
	}

	// Persist for history (async — durable but not on the critical path).
	go d.Hist.Append(context.Background(), channelID, msg)

	return nil
}
```

A few decisions encoded in those 20 lines that are worth defending in an interview:

| Decision | Why |
| --- | --- |
| Stream write is on the critical path | The stream is the source of truth for resume; lose it and the message is lost. |
| Bus publish is best-effort | If it fails, the message is still in the stream; live readers will see it on their next XREAD anyway. |
| History write is async | Persistence for paging old messages is durable but doesn't block the user's send. |
| Bus carries the message ID, not the body | Decouples fanout from payload size; lets the bus stay lightweight. |

The properties you should be able to name:

| Property | How achieved |
| --- | --- |
| **Ordering** | Within a channel, strictly ordered (one stream, monotone IDs). Across channels, no guarantees. |
| **Delivery** | At-least-once. Clients deduplicate by message ID. |
| **Resume** | The client persists `last_seen_id` per channel; on reconnect, XREAD from that ID. |
| **Read receipts** | Separate from the message stream — a per-user "last_read_id per channel" map, updated on viewport scroll. |
| **Storage tiering** | Last N messages in the fast stream (Redis); everything else in the historical store (Cassandra). Pagination from history is plain REST. |

The send path is straightforward. The interesting parts of chat are the *edges*: read receipts (separate stream of read events), typing indicators (high-frequency, at-most-once on the bus, never persisted), unread counts (per-user-per-channel cursor difference), reactions (sub-events on the message), edits and deletes (separate event types on the stream that supersede the original). Each one is a small variation on the same shape: an event on a channel, fanned out via the bus, resumed via the cursor.

A whole realtime product can be built by repeating this pattern for different event types. It is the same machine.

## Collaboration Is Chat With A Convergence Algorithm On Top

Multi-user collaborative editing — Google Docs, Figma, Notion, Linear — looks like a different problem. It is mostly the same problem, with one extra layer on top.

The shape:

- Below the convergence layer is **exactly the chat shape** from the previous beat. A document has a channel. Every edit is an event on the channel. Edges deliver events to all clients editing the document. Resume is by event ID.
- Above the chat shape sits a **convergence algorithm**. Every client applies every edit it receives in *some* order. The algorithm guarantees that all clients converge to the same final state, no matter what order they apply edits in.

The two convergence families:

| Family | How it converges | Notable users |
| --- | --- | --- |
| **OT (Operational Transformation)** | Every edit is "transformed" against concurrent edits before being applied. Requires a central authority (the server) to mediate. | Google Docs, Etherpad |
| **CRDT (Conflict-free Replicated Data Type)** | Operations commute by construction. Clients can apply them in any order and converge without a server mediator. | Figma, Linear, Notion (blocks), Apple Notes |

Both can work over the chat-shaped substrate. OT typically routes every operation through the server which transforms and re-broadcasts; CRDT can be more peer-to-peer in principle but is usually still server-mediated for fanout and durability.

The interesting realtime problem in collaboration is *not* the convergence algorithm. It is **the snapshot**. After 200 000 edits, a new participant cannot replay the entire history. So the system periodically compacts the operation log into a snapshot. New clients load `snapshot + ops_since(snapshot_id)` — the same shape as the snapshot-plus-stream pattern from the gap-recovery beat.

That is the staff-level insight worth carrying:

> The "snapshot plus delta stream" pattern that solves gap recovery for chat is the *same* pattern that solves bootstrap for a collaborative editor. The unit is different — messages vs. operations — but the shape is the same.

This is why a senior engineer can reason about collaborative editing and chat using the same vocabulary. They are not separate systems. They are the same system with different events.

## Notifications Are An Inbox With Three Delivery Threads

Notifications — the badge counts, banner alerts, "@mentions", and push-to-phone-when-offline — look like push messaging. They are actually **a persistent per-user inbox with three different delivery threads layered on top**.

The shape:

- **Persistence**: an inbox table or stream per user. Durable, paginated, queryable. The notification is the row; everything else is a delivery channel.
- **Delivery thread 1 — live socket push**. If the user is online, push the notification through the realtime fanout (bus + edge + WebSocket).
- **Delivery thread 2 — mobile push** (APNs for iOS, FCM for Android). If the user is *not* online, ask the OS to wake their device with the notification.
- **Delivery thread 3 — durable inbox sync**. When the user comes back online and opens the app, sync the inbox from the durable store. This is the catch-up path.

The three threads are not exclusive. A typical notification fans out to all three at once: store it in the inbox, push to the connected socket if any, and send to APNs/FCM if not. The client deduplicates by notification ID.

```go
type Notification struct {
	ID        string
	UserID    string
	Type      string
	Body      string
	CreatedAt time.Time
}

func notify(ctx context.Context, d *NotifDeps, n Notification) error {
	// 1. Durable inbox — always.
	if err := d.Inbox.Insert(ctx, n); err != nil {
		return err
	}

	// 2. If user is online, push via realtime.
	if edge, ok := d.Presence.WhereOnline(ctx, n.UserID); ok {
		_ = d.Bus.Publish(ctx, "user:"+n.UserID+"@"+edge, n.ID)
	} else {
		// 3. Not online → mobile push.
		_ = d.MobilePush.SendToDevice(ctx, n.UserID, n)
	}
	return nil
}
```

A few notes on the design that show up in interviews:

- The inbox write is the *only* mandatory write. Everything else is best-effort delivery.
- The presence check is an optimization. Even without it, the bus publish is harmless when the user is offline (the publish has no subscribers and is dropped).
- The client deduplicates. The same notification arriving through inbox sync, live push, and mobile push is fine — the ID is the dedupe key.
- The notification ID, like every event ID in this arc, is the **cursor** the client uses for resume. When the app launches, it asks the inbox API "give me notifications after `last_seen_id`" and gets the catch-up batch.

This is the same machine as chat. The persistence is per-user instead of per-channel; the live push targets the user instead of a channel; mobile push is the new delivery thread for offline users. The five primitives — fanout, affinity, heartbeat, reconnect, resume — are all present, in slightly different costumes.

## Live Dashboards Are Coalesced Push, Tiered By Visibility

The last pattern in this arc is the dashboard — numeric metrics that update in near real-time on a viewer's screen. Stock tickers, server health graphs, ad spend, multi-tenant analytics, ridesharing supply maps.

Live dashboards have a property the previous patterns don't: **the underlying data updates much faster than any human can perceive.** A metric that updates 1 000 times per second is no more useful at 1 000 Hz than at 10 Hz on a screen — a human cannot tell the difference. This unlocks two design moves that change the shape of the system:

**Move 1: Coalesce.** Aggregate updates on the server side. Sample at 10 Hz, or send the latest value every 100 ms. Never push every underlying tick to the client. This is the difference between a dashboard that costs you 1 KB/s per viewer and one that costs 100 KB/s.

**Move 2: Tier by visibility.** A user looking at a tile in the foreground gets 10 Hz updates. A tile scrolled off-screen gets 1 Hz (or zero). A tile in another browser tab gets nothing — the browser pauses the connection anyway. Use the `IntersectionObserver` API in the browser to tell the server what's visible; tune the rate per subscription.

The right transport is almost always **SSE**, because:

- Dashboards are server → client only. There is no client → server messaging on the same channel; the user filters or drills down through a separate REST call.
- Browser native reconnect + resume is exactly what you want for a long-lived chart.
- Throughput per connection is modest (10 Hz × small payload = a few KB/s), so the per-message overhead of SSE doesn't matter.

```go
func dashboardStream(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	flusher := w.(http.Flusher)

	t := time.NewTicker(100 * time.Millisecond) // 10 Hz
	defer t.Stop()

	var lastID int64
	for {
		select {
		case <-r.Context().Done():
			return
		case <-t.C:
			snap := metrics.Snapshot()
			if snap.ID == lastID {
				continue // nothing changed; save bytes
			}
			fmt.Fprintf(w, "id: %d\ndata: %s\n\n", snap.ID, snap.JSON())
			flusher.Flush()
			lastID = snap.ID
		}
	}
}
```

That is a complete dashboard backend in 20 lines, with reconnect-resume for free, throughput bounded to 10 Hz per viewer, and an obvious place to add visibility-based throttling.

The mental model:

> **Dashboards are a coalesce-and-deliver pattern, not a push-everything pattern.** The product requirement is "current state to within a fraction of a second"; the engineering response is "push 10 Hz; never push more."

This sounds obvious. It is the most commonly violated rule in dashboard design. Engineers reach for WebSocket and stream every underlying tick because that feels "real time," and end up with systems that crumble under load when nobody bothered to coalesce.

## The Failure Mode Tour

Every staff-level realtime answer ends with **what fails and how you detect it**. The interviewer is not asking for the happy path; they are asking for the catalogue of broken paths.

Here is the production catalogue, organized by symptom:

| Symptom | Likely root cause | Where to look |
| --- | --- | --- |
| Random "EOF" on first request after idle | Server `IdleTimeout` shorter than client pool idle | Align timeouts: client < server, with margin |
| Mobile users disconnect every few minutes | NAT idle timeout shorter than your heartbeat | Ping every 20–30 s, not every 5 minutes |
| Connection count climbs after deploy | Old pool not draining; new pool built; orphans | `Transport.CloseIdleConnections()` on rotation |
| Latency spikes when one host is slow | No `MaxConnsPerHost`; pile-up | Cap per-host concurrency; circuit-break the slow host |
| Streaming RPC pauses indefinitely | Flow-control window exhausted; peer not reading | Backpressure-aware producer; instrument send-blocked time |
| Realtime push reaches some clients but not others | Affinity mismatch with fanout topology | Single source of truth for user → edge mapping |
| Thundering herd after outage | No jitter on reconnect | Full jitter, capped backoff, reset on stable connect |
| Messages dropped during deploy | No drain, or bus is at-most-once | Drain edges; use persistent stream for durable channels |
| "I missed the last hour of chat" | Cursor older than stream retention | Snapshot fallback; alert on `cursor too old` rate |
| TLS handshake CPU spikes during ramp-up | No session resumption; fresh certs every time | Enable tickets / PSK; OCSP stapling |
| Presence shows users online who left an hour ago | Heartbeat interval too long, or TTL too long | Heartbeat 20 s, TTL 45 s; check 2× ratio |
| Dashboard CPU melts under load | Pushing every underlying tick instead of coalescing | Sample at 10 Hz on the server; tier by visibility |

This table is the cheat sheet for "what would you monitor?" — every row is a metric you should emit, an SLI you should track, and an alert you should consider. The staff-level engineer doesn't just know the symptoms; they know which symptom maps to which line of config or code.

A senior interviewer often asks: "your system is mostly working, but a small percentage of users complain X." The table is the menu of plausible answers. Practice naming the candidates aloud — *here are three things that could cause this; here's how I'd narrow down* — and you will sound like someone who has on-call'd the thing.

## Putting It All Together: A Realtime Chat At Scale

To synthesize everything, imagine you have to design WhatsApp-shaped chat for 100M concurrent users. You should be able to sketch this in 30 minutes on a whiteboard. The point of this beat is to show that nothing in the design is invented — every choice is one of the patterns we have walked through.

**Client side.**
WebSocket over TLS 1.3 to a regional edge cluster, with ALPN fallback to `h2` and graceful fallback to SSE + long polling for restricted networks. Application-level ping every 20 s with a 5 s pong timeout. Reconnect with full jitter, capped at 30 s. Persistent local store for `last_event_id` per channel and a session token bound to user + device, 24 h validity.

**Edge tier.**
Stateless Go servers running `coder/websocket`. ~50 K connections per node (a 32-core box can hold 500 K but we keep margin for spike absorption). Behind an L4 LB (NLB or HAProxy) that hashes on a sticky cookie set during the WebSocket handshake. Edge nodes subscribe to per-channel Redis pub/sub channels for live fanout and to a per-user channel for direct events.

**Routing and bus tier.**
Redis Cluster for ephemeral fanout (pub/sub for "notify the edges, here is the ID"). Redis Streams (or Kafka, for higher durability) for durable per-channel logs. Streams are sharded by channel ID with consistent hashing. The bus carries only the message ID; the payload lives in the stream.

**Persistence tier.**
Cassandra for message history, partitioned by `(channel_id, time_bucket)` for cheap pagination. Object store (S3) for media. A separate inbox-cursor service that tracks per-user-per-channel `last_read_id` for unread counts and read receipts.

**Presence.**
Redis with 45 s TTL keys, refreshed on every WebSocket ping. Friend-graph fanout for presence-change events on small workspaces; batched diff broadcasts on large ones.

**Deploys.**
Every edge node sets `readyz=false` 10 s before SIGTERM, flips a `GOAWAY` on its WebSockets, waits for in-flight messages to drain or 30 s to elapse, and exits. Clients reconnect with full jitter, so the cluster sees a smooth ramp instead of a wave.

**Failure scenarios you'd answer for.**

- **Edge dies hard.** Presence TTL expires within 45 s; clients reconnect; LB hashes them to a healthy edge; resume via `last_event_id`.
- **Redis shard fails.** Cluster failover (~15–30 s); pub/sub gap on that shard's channels; clients reconnect, use stream cursor to recover from the durable store.
- **Mobile user changes Wi-Fi → LTE.** WebSocket dies (no QUIC migration on WS); reconnect with backoff; resume from last event ID; no data loss.
- **A channel goes viral (1 M subscribers).** Publish rate-limited per channel; consumer streams isolated per shard; UI shows aggregated "1.2 K typing" instead of 1.2 K individual events.

Every one of those answers maps to a pattern we walked through. The five primitives are visible in every layer. The `time.Sleep(5s)` in the drain is from the connection-lifecycle arc. The HTTP/2 GOAWAY is from the HTTP versions arc. The 2× TTL ratio is from the presence beat. The full-jitter backoff is from the reconnect beat.

This is what the synthesis looks like in an interview: not a new design, but a confident assembly of pieces you have already justified individually. Each component is a recognizable pattern, named, with its tradeoffs called out.

## What To Take Into The Interview Room

Forty beats in, the recurring frames are worth restating in one place.

**Beat 1's frame.** Every layer in the stack is some answer to one of three questions: what the transport guarantees, what the path can quietly do, what the application has to layer on top. When you get lost in a design, ask which of the three you are talking about.

**The handshake tax.** Every fresh connection costs one to three round trips before any byte of real work moves. Every optimization above the transport layer exists to amortize, hide, or eliminate that bill. Connection reuse is not a micro-optimization; it is what separates a snappy product from a sluggish one.

**The half-open killer.** Every long-lived agreement decays silently if you don't push something through it on a rhythm shorter than every timer in the path. Application heartbeats are not optional on long-lived sockets.

**The drain is the mirror of the connect.** Every state machine has a winding-down phase that costs more than the steady state. Graceful shutdown is two-phase: announce that you are leaving, wait for the system to notice, then leave.

**HTTP versions are pushing HOL down a layer at a time.** HTTP/1.1 trades handshake bills for HOL isolation. HTTP/2 trades HOL isolation for handshake amortization. HTTP/3 tries to have both at the cost of user-space CPU.

**Pick the RPC style that matches the conversation.** REST until you have a reason. gRPC for internal where density wins. Streaming only when the data shape demands it. WebSocket only when you also need to receive. Long polling for the 0.1% that can't run anything else.

**The five primitives of realtime.** Fanout, affinity, heartbeat, reconnect, resume token. Every realtime product is the same machine with different events on top.

**The promise of realtime.** "While you were away, here is what happened." Catch-up is what separates a stateful push system from a real product. Resume tokens are how you keep the promise.

If you remember one sentence from this entire document, make it this one:

> **Every long-lived connection needs a heartbeat, a backoff, and a resume token.** The heartbeat tells you the connection is alive. The backoff tells the cluster you respect it. The resume token tells the user you didn't forget what they missed.

Those three things turn a fragile demo into a system that survives production. Everything else in this document is a variation on that theme.

## Appendix — Quick Reference

### Timeout pyramid (smaller-to-larger, in roughly this order)

```text
TCP SYN dial               5s
TLS handshake              5s
HTTP request header read   5s
HTTP request total         30s
HTTP idle (client pool)    60s
HTTP idle (server)         120s     ← must be > client idle
NAT idle (assumed)         ≥ 300s   ← bound below by app heartbeat
TCP keepalive              kernel-managed; not fast enough on its own
App heartbeat (long socket) 20–30s
```

### The five primitives, mapped to each pattern

| Pattern | Fanout | Affinity | Heartbeat | Reconnect | Resume |
| --- | --- | --- | --- | --- | --- |
| Presence | Pub/sub on friends-of-X | n/a (presence is per-user) | WS ping doubles as TTL refresh | Standard | TTL recovers on its own |
| Chat | Pub/sub on channel | Sticky to edge | WS ping | Standard | Per-channel cursor |
| Collaboration | Pub/sub on doc | Sticky to edge | WS ping | Standard | Snapshot + ops since |
| Notifications | Pub/sub on user | Sticky to edge | WS ping | Standard | Inbox cursor |
| Live dashboards | Pub/sub on tile/board | Stateless OK | SSE built-in reconnect | SSE auto | `Last-Event-ID` |

### Knob → where → why

| Knob | Lives in | Why |
| --- | --- | --- |
| `Dialer.Timeout` | client | Bound the SYN |
| `TLSHandshakeTimeout` | client | Bound the TLS handshake |
| `ResponseHeaderTimeout` | client | A slow server cannot stall you indefinitely |
| `IdleConnTimeout` | client transport | Reap idle pool entries |
| `MaxConnsPerHost` | client transport | DoS protection of *yourself* |
| `ReadHeaderTimeout` | server | Defends against Slowloris |
| `IdleTimeout` | server | Bound resources for idle keepalive |
| `Shutdown(ctx)` | server | Graceful drain |
| `KeepaliveParams.Time` | gRPC server | Half-open detection on long-lived RPC |
| WS `Ping` interval | application | Half-open detection on long-lived sockets |
| Stream `MaxLen` | bus / stream | Bounded gap-recovery window |
| Full-jitter backoff | client | Thundering-herd avoidance |
| 2× ratio of TTL to heartbeat | presence | One missed beat is jitter; two means gone |
