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
