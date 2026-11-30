# Single-Threaded Servers

## 1. Interview Positioning

- What does a thread cost while it waits, and why does thread-per-connection fail at 100,000 connections?
- What does "blocking" mean inside the kernel, and what does a non-blocking socket return instead?
- How do `select`, `poll`, `epoll`, and `io_uring` differ, and what is readiness vs completion?
- What state does an event loop keep per connection, and what replaces the call stack?
- Where are the queues in an event-loop server, and what happens when each one fills?
- Why must every callback be short, and how do you measure that it is?
- Where does CPU-heavy or blocking work go, and what new limits does a worker pool add?
- How does a single-threaded server use many cores, and what do the loops share?
- How do virtual threads and goroutines change the trade-off?

## 2. The Problem

A chat server holds 100,000 connections. Most are idle; each must stay open so the server can push messages. The direct design gives each connection a thread that calls `read` and waits.

![Three idle connections: parked threads vs saved records](assets/single-threaded-servers/01-parked-vs-saved.svg)

```text
kernel memory    100,000 × (16 KB kernel stack + ~10 KB task_struct)   ≈ 2.6 GB
user stacks      100,000 × 8 KB to 256 KB touched                      ≈ 0.8 to 25 GB
mappings         2 per thread stack; vm.max_map_count = 65,530         → about 32,000 threads per process
scheduler        100,000 entities; a fanout wakes thousands at once
```

A pthread reserves 8 MB of virtual address space for its stack, but only the pages it touches use RAM. A thread blocked in a shallow `read` touches 8 to 16 KB; a JVM thread deep in a framework can touch hundreds of KB. A JVM platform thread reserves 1 MB by default. A goroutine starts at 2 KB. A process often hits `vm.max_map_count` before it runs out of memory, then `pid_max` or `kernel.threads-max`.

The threads are almost always waiting. One request's timeline:

```text
parse headers           ~100 µs   CPU
query database          ~20 ms    waiting on the network
render JSON             ~100 µs   CPU
write response          ~100 µs   mostly kernel
```

The thread uses about 300 µs of CPU in a 20.3 ms request, about 1.5%; for the other 98.5% it holds its stacks and does nothing. An idle chat connection is worse: it waits minutes between messages. CPU demand comes from the request rate, not from the thread count, so the extra threads cost memory, limits, and scheduler work. When many become runnable together, each context switch (1 to 5 µs plus cold caches) adds tail latency to every request on the machine.

> [!IMPORTANT]
> A request needs a thread only while it uses the CPU. While it waits, it needs only a record of where it stopped. An event loop stores that record as data and runs one thread over all connections.

## 3. Alternatives

| Approach | What it fixes | Why it is not enough on its own |
|---|---|---|
| Thread per connection | Straight-line blocking code; the OS schedules | Memory and scheduler cost grow with idle connections |
| Fixed thread pool with blocking I/O | Bounds thread count | Concurrency is capped at the pool size: 200 threads ÷ 20 ms = 10,000 req/s at best, and a slow dependency holds every thread |
| Pre-forked processes (classic Apache) | Isolation between requests | Each process is even more expensive than a thread |
| Event loop with non-blocking I/O | Cost scales with active work, not open connections | Callbacks must never block; per-connection state is explicit |
| Virtual threads, goroutines (M:N scheduling) | Blocking-style code at event-loop cost | The runtime runs an event loop underneath; you still need backpressure, and pinned or CPU-heavy tasks still stall carriers |

Go has always worked like the last row: `net` sockets are non-blocking, and a goroutine that would block is parked while the runtime's netpoller (epoll, kqueue) waits. Java 21 added virtual threads with the same model, and Java 24 removed most pinning from `synchronized` blocks. The mechanism below is what those runtimes do for you, and what nginx, Node.js, Redis, Envoy, and Netty expose directly.

## 4. The Mechanism

| Step | What it adds | Limit that forces the next step |
|---|---|---|
| Syscalls across the user/kernel boundary | Access to sockets | Each crossing costs CPU |
| Blocking read | Simple code | Thread parked per connection |
| Non-blocking read | Thread never parks on one socket | Polling 100,000 sockets wastes syscalls |
| Readiness API (`epoll`) | One call reports which sockets can progress | Still one syscall per `read`/`write` |
| Completion API (`io_uring`) | Batched operations through shared rings | More complex buffer ownership |
| Event loop and state table | Many connections on one thread | One slow callback stalls everyone |
| Bounded queues and backpressure | Overload has a defined behaviour | CPU-heavy work still blocks the loop |
| Worker pool | Heavy work off the loop | One loop is still one core |
| Many loops | All cores used | Loops share no memory |

### The user/kernel boundary

Server code runs in user space and cannot touch the network card or another process's memory. To read a socket it makes a syscall: the CPU switches to kernel mode, the kernel does the work, and control returns.

```text
┌──────────────────────────────┐
│ USER SPACE                   │
│  server code, runtime, bufs  │
│        read(fd, buf, n)      │
│ ═══════ syscall trap ═══════ │
├──────────────────────────────┤
│ KERNEL                       │
│  socket buffers, TCP stack,  │
│  drivers, scheduler          │
└──────────────────────────────┘
```

A crossing costs roughly 100 ns to 1 µs before any work, more with Spectre and Meltdown mitigations (KPTI), plus cache misses afterwards. Every later step reduces the number of crossings per unit of useful work.

### Blocking

`read(fd, buf, 4096)` on a socket with an empty receive buffer removes the thread from the scheduler's run queue and adds it to the socket's wait queue. The thread is off the CPU, its stack still allocated. When a packet arrives, the kernel moves it back to the run queue. One parked thread per idle connection is the cost from section 2.

### Non-blocking sockets and EAGAIN

With `O_NONBLOCK` set, `read` on an empty socket returns at once with `EAGAIN` (also called `EWOULDBLOCK`) and the thread keeps running.

```text
      blocking read                 non-blocking read
  bytes ready?                   bytes ready?
   yes → return bytes             yes → return bytes
   no  → park on wait queue       no  → return EAGAIN, thread keeps running
```

One thread can now visit many sockets. Calling `read` on all 100,000 to find the few with data is 100,000 syscalls per pass, so the thread needs one call that answers "which sockets have something?"

### Readiness APIs: select, poll, epoll, kqueue

| API | Year | How it works | Cost per call |
|---|---|---|---|
| `select` | 1983 | Pass a bitmap of fds; kernel scans all; limit 1024 fds | O(watched fds) |
| `poll` | 1986 | Same, with an array and no fd limit | O(watched fds) |
| `kqueue` | 2000 (BSD, macOS) | Kernel keeps the interest set; returns changes | O(ready fds) |
| `epoll` | 2002 (Linux 2.6) | `epoll_ctl` registers once; `epoll_wait` returns only ready fds | O(ready fds) |
| IOCP | Windows | Completion ports | O(completions) |

With `epoll`, 100,000 idle connections and 10 active ones return a 10-element list.

### Readiness vs completion

| Model | Kernel says | Next step |
|---|---|---|
| Readiness (`epoll`, `kqueue`) | "fd 42 may have bytes" | You call `read`; it can still return `EAGAIN` |
| Completion (`io_uring`, IOCP) | "Your read on fd 42 finished; 1,400 bytes are in your buffer" | You use the bytes |

![Reading 3 ready sockets: epoll vs io_uring](assets/single-threaded-servers/02-readiness-vs-completion.svg)

`io_uring` (Linux 5.1, 2019) puts a submission queue (SQ) and completion queue (CQ) in memory shared by the process and the kernel. The process writes submission entries (SQEs) describing operations, then makes one `io_uring_enter` call that submits the batch and can also wait for completions. It reads completion entries (CQEs) from the CQ. Writing an SQE or reading a CQE is a memory access, not a syscall. epoll needs 1 + N syscalls for N ready sockets; io_uring needs one per batch.

```text
// readiness: register, wait, then do the I/O yourself
epoll.add(conn_fd, READABLE)
events = epoll_wait(epoll_fd, timeout)
for event in events:
    conn = connections[event.fd]
    while conn.read_budget_remaining:
        n = read(conn.fd, conn.input_buffer)     // you call read()
        if n > 0:                parser.consume(n)
        elif n == 0:             close_connection(conn); break   // peer closed
        elif errno == EAGAIN:    break                            // drained; wait for the next event
        else:                    close_connection(conn); break   // error
```

```text
// completion: submit the read, harvest the result
sqe = io_uring_get_sqe(ring)
io_uring_prep_recv(sqe, conn_fd, conn.input_buffer, buf_len, 0)
sqe.user_data = conn_id
io_uring_submit_and_wait(ring, 1)          // one syscall: submit, then sleep for a CQE

cqe = io_uring_peek_cqe(ring)
conn = connections[cqe.user_data]
if cqe.res > 0:    parser.consume(cqe.res); rearm_recv(conn)   // bytes already in the buffer
elif cqe.res == 0: close_connection(conn)                       // peer closed
else:              handle_error(conn, cqe.res)
io_uring_cqe_seen(ring, cqe)
```

With completion, the buffer belongs to the kernel from submission until the CQE arrives; the code must not reuse it in between. The kernel still copies socket data into that buffer. Registered buffers (`IORING_REGISTER_BUFFERS`) only save pinning the pages on every operation; zero-copy send (`IORING_OP_SEND_ZC`, Linux 6.0) is a separate feature.

> [!CAUTION]
> `io_uring` has had many kernel privilege-escalation bugs. Google disabled it on its production servers in 2023, Docker's default seccomp profile blocks it, and Linux 6.6 added the `kernel.io_uring_disabled` sysctl. Check that the target environment allows it before you design around it; `epoll` is available everywhere on Linux.

### The event loop

![One event-loop turn](assets/single-threaded-servers/03-loop-turn.svg)

```text
while server_running:
    timeout = time_until_next_timer()
    events = epoll_wait(epoll_fd, timeout)   # the only place the thread waits

    run_due_timers()
    for event in events:
        conn = connections[event.fd]
        if event.readable:
            read_until_eagain_or_budget(conn)
            if conn.has_complete_request:
                start_handler(conn)          # schedules async work and returns
        if event.writable:
            write_until_eagain_or_budget(conn)
        update_interest(conn)                # readable, writable, or neither

    run_ready_continuations()                # promises resolved this turn: DB replies, worker results
    record_loop_lag()
```

- `epoll_wait` is the only wait, and it covers every connection, the DB connections, and the eventfd that worker threads use to wake the loop.
- `_or_budget` stops one busy connection from using the whole turn.
- `start_handler` must not block. A database call is sent on a non-blocking socket, and the handler returns.
- `update_interest` registers for writable events only while output is pending.

The `io_uring` version has no `read` or `write` in the loop body. Each turn enters the kernel once to submit the SQEs queued in the last turn and wait for completions, then drains the CQ and queues new SQEs:

```text
queue_accept_sqe(ring, listen_fd)
while server_running:
    io_uring_submit_and_wait_timeout(ring, 1, time_until_next_timer())   # the only wait and the only syscall
    run_due_timers()
    for cqe in drain_cq(ring, max_batch):
        if cqe.user_data == ACCEPT:
            conn = new_connection(cqe.res)       # cqe.res is the new fd
            queue_recv_sqe(ring, conn)
            queue_accept_sqe(ring, listen_fd)    # re-arm accept
        elif cqe.user_data is RECV(conn):
            if cqe.res > 0:
                parser.consume(cqe.res)
                if conn.has_complete_request: start_handler(conn)
                queue_recv_sqe(ring, conn)       # re-arm read
            else:
                close_or_error(conn, cqe.res)    # 0 = peer closed, < 0 = -errno
        elif cqe.user_data is SEND(conn):
            conn.output_buffer.advance(cqe.res)
            if conn.output_buffer.has_more: queue_send_sqe(ring, conn)
        io_uring_cqe_seen(ring, cqe)
    record_loop_lag()
```

The `queue_*` calls only write SQEs into the ring. They reach the kernel at the top of the next turn, so the accept queued before the loop is submitted by the first wait. Multishot accept (Linux 5.19) and multishot recv (Linux 6.0) stay armed after each completion, which removes the re-arm lines.

| epoll loop | io_uring loop |
|---|---|
| Readable event, then `read()`, handle `EAGAIN` | Submit `recv` SQE, harvest CQE with byte count |
| Writable event, then `write()`, handle `EAGAIN` | Submit `send` SQE, harvest CQE with bytes sent |
| `update_interest` changes what epoll watches | Re-arming means queuing the next SQE |
| 1 + N syscalls for N ready sockets | One `io_uring_enter` per turn |

Runtimes order the phases differently (Node.js runs timers, pending callbacks, poll, check, close), but each turn waits once and then runs bounded work.

### Many requests in flight on one thread

![Requests A, B, C on one loop thread](assets/single-threaded-servers/04-overlapping-requests.svg)

```text
t0  accept A
t1  read A, send DB query, store "A waiting for DB"
t2  read B, send cache lookup
t3  read C, no upstream, write C's response
t4  cache reply for B arrives, write B's response
t5  DB reply for A arrives, write A's response
```

One callback runs at a time; many request lifetimes overlap, because most of each lifetime is waiting outside the thread.

### Connection state replaces the call stack

With a thread per connection, the thread's stack records where the request stopped. The event loop's single stack moves between connections every few microseconds, so that position must be stored as data, found by fd:

```text
connections[fd] = {
    fd,
    input_buffer,       partial bytes received
    parse_state,        header line reached, Content-Length seen
    output_buffer,      bytes queued, bytes already sent
    state,              READING | HANDLING | WAITING_UPSTREAM | WRITING | KEEPALIVE_IDLE
    pending_op,         correlation ID of the in-flight upstream call
    deadlines,          read_by, write_by, idle_until, request_by
    interest_mask,      what the poller watches for this fd
}
```

![States of one HTTP connection in the loop](assets/single-threaded-servers/05-connection-states.svg)

The HTTP lifecycle on this state:

1. The listening socket becomes readable; accept until `EAGAIN` and create a record per connection.
2. The connection becomes readable; read into the input buffer and advance the parser.
3. When the request is complete, run the handler. If it needs an upstream call, send it, record the correlation ID, and return.
4. The upstream reply arrives as another event; find the waiting connection and fill its output buffer.
5. Write when the socket is writable; on keepalive return to reading, otherwise close.

A stack trace no longer shows a request's history. Debugging means reading the connection record and logs keyed by request ID.

### Readable, writable, and edge-triggered events

A readable socket has data, a pending error, or a closed peer (`read` returns 0). A readable listening socket has connections to accept. A writable socket has room in its kernel send buffer; it does not mean the whole response fits. Partial writes are normal.

```text
while conn.output_buffer.not_empty and conn.write_budget_remaining:
    n = write(conn.fd, conn.output_buffer.next_chunk)
    if n > 0:                conn.output_buffer.discard_prefix(n); continue
    if errno == EAGAIN:      poller.update(conn.fd, READABLE | WRITABLE); return
    close_connection(conn); return
if conn.output_buffer.empty:
    poller.update(conn.fd, READABLE)    # stop watching writable
```

Most sockets are writable most of the time. Watching writable without pending output makes the loop wake on every turn for nothing.

| `epoll` mode | Reports | Common bug |
|---|---|---|
| Level-triggered (default) | While the condition holds | Repeated wakeups for a condition you did not handle |
| Edge-triggered (`EPOLLET`) | When the condition changes to true | Not reading until `EAGAIN`, so the next event never comes |

With edge-triggered mode, read or write until `EAGAIN` within the budget; if the budget ends first, keep the connection on a local ready list, because the kernel will not report it again.

### The queues

![Queues on one request's path and what happens when each is full](assets/single-threaded-servers/06-queue-map.svg)

| Queue | Pushed by | Popped by | When full |
|---|---|---|---|
| NIC RX ring | NIC | Kernel | Packets dropped |
| Accept queue | Kernel (completed handshakes) | `accept` | New SYNs and final ACKs dropped, so clients retry after 1 s or more; size is min(`listen` backlog, `somaxconn`) |
| Socket receive buffer | Kernel TCP | `read` | TCP window shrinks; the sender slows |
| Socket send buffer | `write` | Kernel TCP as ACKs arrive | `write` returns `EAGAIN` |
| epoll ready list | Kernel | `epoll_wait` | Bounded by watched fds |
| Input buffer | `read` | Parser | Stop reading this fd |
| Output buffer | Handler | `write` | Stop producing output for this fd |
| Ready callbacks | Async completions | Loop | Bounded by in-flight work |
| Timer heap or wheel | `set_timer` | Loop, by deadline | Bounded by in-flight requests |
| Worker submission queue | Loop | Workers | Reject the job |
| Worker completion queue | Workers, then a write to the loop's eventfd | Loop | Workers wait |

Under `io_uring`, the CQ replaces the epoll ready list and the SQ is added; the socket buffers, input and output buffers, and worker queues stay. If the process falls behind and the CQ fills, the kernel keeps extra completions in an overflow list; that is the same overload in a new place.

In an incident, the question is which queue is growing and why its consumer is slow.

### Backpressure

Backpressure is a signal from a slow consumer that makes a faster producer slow down. Across a TCP connection the kernel does it once the application stops reading:

![Backpressure from a slow handler to the sender](assets/single-threaded-servers/07-tcp-backpressure.svg)

Only step 2 is application code: dropping read interest when the input buffer is full. The application must do the same for every queue it owns:

| Pressure point | Control |
|---|---|
| Accepting connections | Listen backlog, accept budget per turn, per-IP and per-tenant connection caps |
| Request body | Max body size, read timeout, streaming parser, pause reading at a high watermark |
| Handlers | Per-turn work budget, per-route concurrency limit, bounded queues |
| Upstream calls | Timeouts, cancellation, circuit breakers, connection pool limits |
| Response writes | Output buffer limit, write timeout, close clients that do not read |
| Whole loop | When loop lag exceeds budget, return 503 at once and stop accepting |

Unbounded buffers turn overload into memory growth and then an OOM kill, with no error before it. Push the slowness back until it reaches something that can choose: the load balancer, the client, or a 503.

### Cooperative scheduling and loop lag

The OS preempts threads. Nothing preempts a callback. A callback that takes 50 ms of CPU delays every other connection by 50 ms.

At 10,000 events per second on one core, the average callback has 100 µs. Work that does not fit:

- parsing or serializing a large JSON document, compression, regex on untrusted input (catastrophic backtracking),
- password hashing, signing, image processing, ML inference,
- synchronous DNS (`getaddrinfo` is usually 1 ms and sometimes 5 s), synchronous file I/O,
- a lock held by another thread,
- looping over a large collection in one callback.

Two fixes: slice the work across turns (process 50 items, schedule the rest), or move it to a worker pool.

Event-loop lag is how late a timer fires compared with when it was scheduled. Sub-millisecond lag means callbacks yield. A 50 ms spike means a 50 ms callback ran. Node.js exposes it through `perf_hooks.monitorEventLoopDelay`. CPU utilization does not show it: a loop at 30% CPU can still have 200 ms lag spikes from one slow callback.

### Worker pools

![Offloading a CPU job and getting the result back to the loop](assets/single-threaded-servers/08-worker-pool.svg)

```text
on_request(req):
    validate_small_inputs(req)
    job = worker_pool.try_submit(transform_and_compress, req.path)
    if job == FULL:
        return respond(503)                  # bounded queue: reject, do not wait
    conn.state = WAITING_FOR_WORKER(job.id)
    return                                   # back to the loop

on_worker_done(job_id, result):           # run by the loop when the eventfd is readable
    conn = waiting[job_id]
    conn.output_buffer.append(result)
    poller.update(conn.fd, WRITABLE)
```

Workers are OS threads, so the kernel runs them on all cores. The pool brings back the thread limits in a smaller form:

- Size it near the core count for CPU work; larger only for blocking calls that have no async version.
- Bound the submission queue and reject when it is full.
- Give jobs deadlines and cancellation; a job whose client left is wasted work.
- A worker pushes its result to the completion queue and writes to an eventfd in the loop's epoll set; that makes the loop wake (libuv's `uv_async_send` does this).
- The loop drains completions, so a busy loop delays results that are already done.

> [!WARNING]
> Node.js runs `fs`, `dns.lookup`, `crypto.pbkdf2`, and `zlib` on the libuv thread pool, which has 4 threads by default (`UV_THREADPOOL_SIZE`). Four slow DNS lookups can stall every file read in the process. Use `dns.resolve` (network, not the pool) or raise the pool size.

### Concurrency, parallelism, and many cores

Concurrency is many tasks in progress. Parallelism is many tasks running at the same instant on different cores. One event loop has high concurrency and no parallelism for callbacks. "Single-threaded" describes the thread that advances requests. The kernel network stack, the NIC, worker pools, and background threads still use other cores. Redis runs commands on one thread but persists and replicates in background threads, and can use I/O threads for socket reads and writes (Redis 6+, reworked in Valkey 8).

To use N cores, run N loops, usually one process or thread per core. They must accept on one port:

![Four loop processes accepting on port 443](assets/single-threaded-servers/09-reuseport.svg)

- A shared listening socket watched by every loop's `epoll` wakes all N on each new connection, and N−1 find nothing (thundering herd). `EPOLLEXCLUSIVE` (Linux 4.5) wakes one waiter instead.
- `SO_REUSEPORT` (Linux 3.9) gives each process its own listening socket and accept queue on the same port; the kernel hashes the 4-tuple to choose one.

`SO_REUSEPORT` hashing is blind to load. It skews when few client IPs (a NAT pool, a few upstream proxies) send most connections, and with long-lived connections: a worker that accepted many WebSockets at startup keeps them. During a rolling restart, a closing listener resets the connections waiting in its accept queue unless `net.ipv4.tcp_migrate_req` is set.

What the loops share:

| Resource | Shared? | Consequence |
|---|---|---|
| Connections and fds | No | Each loop has its own connection table |
| Heap and in-process caches | No | 4 loops × 1 GB cache = 4 GB and 4 separate hit rates |
| Session state, counters | No | Put it in Redis or a database, or partition keys by loop |
| Listen port | Yes, through `SO_REUSEPORT` | Kernel distributes connections |
| Config | By re-reading | Hot reload must reach every process |

N loops on one machine are N small servers behind a shared port, which is a small distributed system. Invalidating a cache entry held by another worker needs a message, not a function call.

| Pattern | How | Trade-off |
|---|---|---|
| Stateless workers, shared external store | All state in Redis or a DB | Simplest; a network call per state access |
| Sticky routing | Same client to same worker | Local state works; rebalancing loses it and skews load |
| Sharded ownership | Worker owns `hash(key) % N` | No locks inside a shard; cross-shard calls needed |

### What a single thread does not make safe

The loop thread removes data races on loop-owned memory: an in-process map or LRU cache needs no lock, and Redis commands are atomic because they run one at a time. It does not remove:

- logical races between async steps: two requests read a balance, both await a database call, both write,
- races across worker processes, which share no memory,
- races in external systems, which still need transactions, compare-and-swap, leases, or idempotency keys.

## 5. Logical vs Physical

| Logical | Physical |
|---|---|
| Connection | A non-blocking fd plus a record in the loop's connection table |
| Waiting request | A `state` value and a correlation ID, not a thread |
| Interest in readiness | An entry in the kernel's epoll interest list (`epoll_ctl`), with `EPOLLIN`/`EPOLLOUT` bits |
| Ready event | A `struct epoll_event` returned by `epoll_wait`, carrying the fd or a pointer |
| io_uring operation | An SQE in a shared ring, tagged with `user_data`; its result is a CQE in another ring |
| Timer | An entry in a min-heap or timer wheel keyed by deadline; the loop's `epoll_wait` timeout is the earliest one |
| Worker job | An item in a bounded in-memory queue read by a pool of OS threads; completion signalled through an eventfd |
| Multiple loops | N processes (or threads), each with its own epoll instance and, with `SO_REUSEPORT`, its own listening socket |
| Goroutine or virtual thread waiting on I/O | A parked user-space task registered with the runtime's netpoller (epoll or kqueue underneath) |

## 6. Variants and Settings

### Runtimes

| System | Model | Notes |
|---|---|---|
| nginx | One event loop per worker process; `worker_processes auto` | `reuseport` on `listen`; thread pools for blocking file I/O |
| Node.js | One JavaScript loop (libuv); worker threads optional | libuv pool of 4 for fs, DNS lookup, crypto, zlib |
| Redis / Valkey | One command thread; optional I/O threads | Commands are atomic; one slow command (`KEYS`, big `SORT`) stalls all clients |
| Envoy | One loop per worker thread; connections pinned to a worker | Listener balances new connections across workers |
| Netty | `EventLoopGroup` of N loops; each channel bound to one loop | Never block a channel handler; use a separate executor |
| Go | M:N goroutines on a netpoller | Blocking-style code; GOMAXPROCS threads run goroutines |
| Java 21+ | Virtual threads on carrier threads | Blocking-style code; avoid pinning and heavy CPU on virtual threads |

### Event loop vs thread per request

| Dimension | Event loop | Thread per request |
|---|---|---|
| Cost per idle connection | A few KB of state | A stack and a kernel task |
| Programming model | Callbacks, promises, async/await, state machines | Straight-line blocking code |
| Effect of one slow handler | Delays every connection on that loop | Delays its own request until the pool is exhausted |
| Shared in-process state | No locks within one loop | Locks or ownership rules |
| CPU parallelism | Needs N loops or a worker pool | Natural across threads |
| Debugging | Async stacks, interleavings | Ordinary stack traces |
| Fits | Many connections, I/O-bound, short callbacks | Blocking libraries, heavy CPU per request |

Virtual threads and goroutines give the right-hand programming model with close to the left-hand cost per connection.

### Settings that matter

| Setting | Where | Why |
|---|---|---|
| `ulimit -n` / `LimitNOFILE` | Process | One fd per connection; default 1024 on many systems |
| `net.core.somaxconn`, `listen` backlog | Kernel, socket | Accept queue size during bursts |
| `epoll` level vs edge | Socket registration | Edge needs drain-until-`EAGAIN` discipline |
| Read/write budget per turn | Loop | Fairness between connections |
| Output buffer high watermark | Per connection | Bounds memory per slow client |
| Worker pool size and queue bound | Process | Bounds CPU work and its memory |
| Callback duration alert threshold | Loop | Finds handlers that exceed the budget |

## 7. Failure Modes

| Failure | Cause | Metric or alert |
|---|---|---|
| Every connection stalls at once | Blocking syscall on the loop (sync DNS, file read, lock) | Loop lag p99; slow-callback log with stack |
| Latency spikes at moderate CPU | One CPU-heavy callback (large JSON, regex, hashing) | Callback duration by route; loop lag |
| Memory grows until OOM | Unbounded output buffers for slow clients, or unbounded queues | Buffered bytes per connection; queue depth; RSS |
| Requests time out but CPU is idle | Worker pool saturated, or libuv pool blocked by slow DNS | Worker queue depth and wait time |
| Dead connections hold memory | Missing idle, read, or write deadlines | Open connections vs active; connection age |
| `accept` fails with `EMFILE` | fd limit reached | Open fds vs limit; accept errors |
| SYNs dropped during bursts | Accept queue full | `ListenOverflows` and `ListenDrops` in `netstat -s` |
| One worker hot, others idle | `SO_REUSEPORT` skew or long-lived connections accepted early | Connections and CPU per worker |
| Connections reset during restarts | Closed `SO_REUSEPORT` listener drops its accept queue | Resets per deploy |
| Loop spins at 100% CPU with no work | Watching writable with nothing to send; level-triggered event never handled | Wakeups per second vs events handled |
| Pause stalls every callback | GC pause in the runtime | GC pause p99 |
| Lost update between async steps | Read-modify-write across an `await` | Data audits; version conflicts if you use CAS |

> [!WARNING]
> A blocked loop fails health checks too, so the orchestrator restarts it and the cause disappears. Log any callback over a threshold (for example 20 ms) with its route and stack before the restart hides it.

## 8. What This Does Not Solve

- It does not make CPU-heavy requests faster. It makes them harmful to every other request on the loop.
- It does not give parallelism. One loop is one core; scaling needs more loops or worker pools.
- It does not remove race conditions across async steps, processes, or machines.
- It does not bound memory by itself. Every queue and buffer needs an explicit limit.
- It does not help when the libraries only offer blocking calls; those must go to a worker pool, which reintroduces threads.
- It does not survive a slow dependency without timeouts. Waiting is cheap per request, but unbounded waiting still accumulates state until memory runs out.

Fail open or closed:

| Situation | Choice |
|---|---|
| Loop lag above budget | Fail fast: return 503 and stop accepting until lag drops |
| Worker queue full | Reject the job (503 or degraded response); never block the loop to wait for space |
| Output buffer over the high watermark | Close the slow client; do not buffer without limit |
| Upstream deadline passed | Fail the request and cancel the upstream call |
| Connection limit reached | Reject new connections; keep serving existing ones |

## 9. Numbers

Little's law gives concurrent requests from throughput and latency:

```text
in_flight = throughput × latency
10,000 req/s × 50 ms = 500 requests in flight
```

The loop's CPU budget comes from CPU per request, not latency:

```text
loop CPU = req/s × CPU per request on the loop

100 µs per request:  10,000 req/s = 1 core at 100%
                     at a 70% target: 0.70 / 0.0001 = 7,000 req/s per loop
1 ms per request:    0.70 / 0.001  =   700 req/s per loop
```

A 10× increase in CPU per request is a 10× drop in capacity per loop, even if latency stays the same.

```text
Memory for 100,000 mostly idle connections
  thread per connection    100,000 × (26 KB kernel + 8 to 256 KB user stack)              ≈ 3 to 28 GB
  event loop               100,000 × (~4 KB state + ~2.5 KB kernel socket + small buffers) ≈ 1 GB
  goroutine per connection 100,000 × (2 to 8 KB stack + state + kernel socket)            ≈ 1 GB
```

| Number | Value |
|---|---|
| Syscall crossing | ~100 ns to 1 µs |
| Context switch | ~1 to 5 µs plus cache refill |
| pthread default stack | 8 MB virtual |
| Kernel stack per thread (x86-64) | 16 KB |
| `vm.max_map_count` default | 65,530 (about 32,000 threads) |
| JVM thread stack default | 1 MB |
| Goroutine initial stack | 2 KB |
| Callback budget at 10k events/s on one core | ~100 µs average |
| `select` fd limit | 1024 |
| libuv thread pool default | 4 |
| Default fd limit (`ulimit -n`) on many systems | 1024 |

## 10. Interview Use

Bring this in when:

- a component holds many connections (gateway, proxy, WebSocket edge, chat),
- the interviewer asks how Redis, nginx, or Node.js handle so many clients,
- a design has a CPU-heavy step on a server that also holds connections,
- a latency problem appears with low CPU.

A two-minute answer:

> Single-threaded servers are event-driven. Sockets are non-blocking, and an OS poller such as epoll tells one loop thread which sockets can make progress. The loop accepts, reads what is available, advances a parser and handler, writes what the socket will take, and stores everything else as per-connection state. It never waits on slow I/O: a database call is sent and the handler returns; the reply arrives as another event. That gives high concurrency for I/O-bound work, because only short CPU slices use the thread. It breaks when code blocks the loop, runs heavy CPU, or buffers without limit. To use many cores you run one loop per core with `SO_REUSEPORT`, move CPU work to a bounded worker pool, and keep shared state in an external store.

For a longer discussion, follow this order:

1. Mechanics: non-blocking sockets, `EAGAIN`, readiness and completion.
2. Lifecycle: accept, read, parse, async wait, write, keepalive.
3. Invariants: short callbacks, no blocking, explicit state, deadlines.
4. Backpressure: watermarks, bounded queues, fairness budgets.
5. Scaling: loops per core, worker pools, external state.
6. Failure modes and metrics: loop lag, buffer growth, fd limits, GC.

| Trap | Better answer |
|---|---|
| "It handles one request at a time." | One callback at a time; many request lifetimes in flight. |
| "Non-blocking means nothing waits." | Waiting happens outside the loop thread, in the kernel and upstream systems. |
| "No locks means no races." | No data races in loop memory; logical and distributed races remain. |
| "Async scales without limit." | It scales until loop CPU, memory, fds, downstreams, or worker queues saturate. |
| "Add a worker pool." | With a bounded queue, deadlines, cancellation, and a rejection path. |
| "Writable means the response can be written." | The kernel may accept part of it; partial writes are normal. |
| "Use an event loop for everything." | CPU-heavy services and blocking codebases fit threads or virtual threads better. |

## 11. Quick Reference

```text
blocking read      thread parked on the socket wait queue
non-blocking read  returns EAGAIN; thread continues
epoll              register once, epoll_wait returns ready fds, O(ready)
io_uring           write SQEs, one io_uring_enter submits and waits, read CQEs
loop rule          only epoll_wait waits; every callback is short
state              per-connection record replaces the call stack
queues             every queue: bound + defined behaviour when full
lag                timer fire delay; the metric for a blocked loop
workers            bounded queue, reject when full, wake the loop with an eventfd
cores              one loop per core; SO_REUSEPORT or EPOLLEXCLUSIVE; no shared memory
```

Invariants to check in a review:

- The loop thread never makes a blocking call and never runs unbounded CPU work.
- Every connection has read, write, request, and idle deadlines.
- Reads and writes are bounded per turn.
- Every buffer and queue has a high watermark and a defined action when full.
- Async work has a timeout, cancellation, and a bounded queue.
- Overload has a chosen behaviour: shed, reject, degrade, or close.
- Metrics cover loop lag, callback duration, open connections, buffered bytes, worker queue depth, timeouts, and dropped work.
- State shared across workers lives in a system built for coordination.

## 12. Related Notes

- [Connections, HTTP, and RPC](01-connections-http-and-rpc.md): what each connection the loop holds costs and how it dies.
- [WebSockets and SSE](03-websockets-and-sse.md): long-lived connection lifecycle, application queues, subscriptions, recovery, and gateway capacity.
- [How Redis Runs Commands](../13-redis/02-command-execution.md): a single-threaded command loop in production.
- [Concurrency Control](../06-consistency/02-concurrency-control.md): the races a single thread does not remove.
