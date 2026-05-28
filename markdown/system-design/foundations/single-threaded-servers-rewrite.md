# Single-Threaded Servers — A Learning Pass

> Rewrite of `single-threaded-servers-staff-interview.md` under the `writing-beats` skill. Read this one if you want the *understanding*; read the original if you want the interview checklist. Every concept the original assumes is introduced here as its own beat before it's used.

## Journey Map

```
1. The Wall                          ─ the problem to solve
2. What A Thread Actually Costs      ─ put numbers on the pain
3. The Line                          ─ user-space vs kernel-space
4. What "Blocking" Actually Means    ─ the wait-queue mechanic
5. Where The Time Actually Goes      ─ one request's timeline
6. Don't Park, Ask                   ─ non-blocking I/O & EAGAIN
7. Who Tells You What's Ready?       ─ select → poll → epoll → io_uring
8. Readiness vs Completion           ─ two kernel contracts
9. The Event Loop, Finally           ─ the loop itself
10. The Connection State Machine     ─ explicit state replaces the stack
11. Where The Queues Live            ─ the queue inventory
12. Backpressure: The Feedback       ─ TCP window → app-level controls
13. One Callback At A Time           ─ cooperative scheduling
14. CPU-Bound Work & Worker Pools    ─ the escape hatch
15. Concurrency vs Parallelism       ─ the frame for scaling out
16. Why SO_REUSEPORT Exists          ─ thundering herd → kernel hashing
17. Multiple Loops — Shared What?    ─ per-loop vs per-process vs external
18. When It Wins, When It Breaks     ─ the tradeoffs
19. Invariants To Protect            ─ the closing checklist
```

Each beat assumes only what came before it. If a term shows up before its beat, that's a bug; tell me.

---

## 1. The Wall

Picture a chat server. One process, one machine, one TCP port. A thousand users connect, then ten thousand, then a hundred thousand. Most are idle — typing, reading, glancing at the screen — but every one holds an open connection so the server can push them notifications.

The most natural way to write this is one thread per connection. The thread reads the request, does the work, writes the response, loops. The code reads like a normal program. Threading is the OS's job.

At a hundred concurrent connections, it works fine. At a thousand, still fine. Somewhere between ten thousand and a hundred thousand, the server falls over — and the surprise is *how* it falls over.

It doesn't run out of CPU doing real work. It runs out of memory holding thread stacks for connections that are doing nothing. The kernel scheduler burns more time choosing which idle thread to wake than your code spends serving requests. Garbage pauses get worse because the heap is fragmented across thread-local data. Tail latency grows not because requests are slow but because the OS is exhausted from managing the *waiting*.

This is the wall. The event loop — the thing people mean when they say "single-threaded server" — exists to get past this specific wall.

But "exists to get past it" is too vague to design around. Before we look at the loop, the next beat puts a number on the pain.

---

## 2. What A Thread Actually Costs

A thread, on Linux, is not a small object.

When you create one, the kernel allocates a tracking structure for it (a `task_struct`, a few KB), and the runtime allocates a stack. The default pthread stack on Linux reserves **8 MB of address space**, with pages committed lazily as the thread uses them. In practice a mostly-idle thread holds tens to a few hundred KB resident, plus whatever your runtime's per-thread bookkeeping costs — thread-local storage, GC roots, scheduler queues.

So when people quote "1 MB per thread," they're rounding. The real range is wide: a JVM thread carries roughly 1 MB of stack plus ~50–100 KB of bookkeeping. A goroutine starts at 2 KB and grows on demand. A pthread reserves 8 MB of virtual space and uses a few hundred KB resident under load.

That's the **standing cost**. The dynamic cost is sharper. Every time the OS pauses one thread and resumes another, it pays for:

- The **context switch** itself: about 1–5 µs of CPU, varying with kernel version and security mitigations.
- **Cache pollution**: the resumed thread's working set is cold. L1, L2, sometimes L3 refill from RAM. The visible cost — extra cache misses across the next thousand instructions — often exceeds the switch itself.
- **Scheduler overhead**: the kernel must choose which thread to run next, walking run queues that grow with thread count.

Now do the math. A server holding 100,000 mostly-idle connections, one thread each:

```
stack memory:    100,000 × ~256 KB resident ≈ 25 GB
kernel objects:  100,000 × ~4 KB           ≈ 400 MB
scheduler load:  100,000 schedulable entities the kernel must consider
```

The box pays this bill even when nothing is happening. And the moment a few hundred of those connections become runnable in the same millisecond — say, a server-wide notification fanout — the scheduler thrashes, cache hit rates collapse, and tail latency spikes for *every* request on the machine, including the ones doing real work.

That's the underlying fact: **a thread is an expensive container for "I am waiting."** The event loop's design starts from the suspicion that we don't actually need a container for the waiting — we just need to remember where the wait was, and come back to it when there's progress to make.

Which raises the obvious question: how much of a typical request *is* waiting? But before we can answer that, we need vocabulary for *where* a thread is when it's waiting, and *who* it's waiting on. There's a single line that runs through every later concept — non-blocking I/O, syscalls, event loops, zero-copy — and the next beat draws that line clearly.

---

## 3. The Line That Runs Through Everything

Your server process runs in **user-space**. So does your code, your runtime, your libraries, your buffers. User-space is sandboxed: the CPU is in a restricted mode where it cannot touch device registers, cannot read another process's memory, cannot directly speak to the network card. If your code wants to do *anything* outside its own address space — read from a socket, write to disk, allocate a page, look at the clock — it has to ask the kernel.

The **kernel** runs in a privileged CPU mode. It owns the device drivers, the network stack, the file systems, the page tables, the scheduler. When your user-space process wants something only the kernel can do, the CPU jumps the line: it traps into kernel mode, the kernel runs the requested operation, and control returns to your process. That trip is a **syscall**.

The picture:

```
┌─────────────────────────────────────────┐
│  USER-SPACE                             │
│   your server code                      │
│   runtime, libraries, buffers           │
│                                         │
│         read(fd, buf, n)                │
│                │                        │
│                ▼                        │
│        ════ syscall trap ════           │
└────────────────┼────────────────────────┘
                 ▼
┌─────────────────────────────────────────┐
│  KERNEL-SPACE                           │
│   socket buffers, TCP stack, drivers,   │
│   NIC, scheduler, page tables           │
└─────────────────────────────────────────┘
```

The trap is not free. A syscall on modern Linux costs roughly **100–1000 nanoseconds** of CPU just for the boundary crossing, before the actual work happens. CPU security mitigations (Spectre, Meltdown) made this worse: the kernel must flush certain caches and reload page tables on each crossing, doubling or tripling the cost in some configurations.

That's only the direct cost. The indirect cost is larger. When you cross into the kernel, your hot data in L1 and L2 cache gets evicted by kernel code. When you cross back, your code refetches from main memory. A syscall that does 50 ns of useful kernel work might cost you 500 ns of cache misses on the return trip. The shape matters: a server that makes many small syscalls per request mostly pays tolls; a server that batches work into one big syscall pays the toll once and gets work done.

This line runs through every later beat. "Non-blocking I/O" will mean asking the kernel a question that returns immediately instead of one that parks your thread. "Event demultiplexing" will mean asking the kernel one question about thousands of file descriptors at once, to amortize the crossing. "Zero-copy" will mean avoiding the data copy between the kernel's buffer and yours.

Now we have vocabulary. The next beat uses it.

---

## 4. What "Blocking" Actually Means

When people say a syscall "blocks," they usually wave their hands. Let's be exact, because the whole event-loop design is a reaction to this specific mechanic.

You call `read(fd, buf, 4096)` on a socket. The kernel checks the socket's receive buffer. If there are bytes there, it copies them into your buffer and returns. Done.

But if there are no bytes — the peer hasn't sent anything yet — the kernel does something specific: it removes your thread from the **run queue** (the list of threads the scheduler picks from) and adds it to a **wait queue** attached to that socket. Your thread is now invisible to the scheduler. It is not running, it is not runnable. It is *parked* on that socket, like a car waiting for someone to unlock it.

```
┌────────────── run queue ──────────────┐
│  thread A   thread C   thread D       │   ← scheduler picks from here
└───────────────────────────────────────┘

       socket #42 wait queue
       ┌──────────────────┐
       │   thread B       │   ← B is here, off the CPU entirely
       └──────────────────┘
```

When a packet arrives for that socket, the kernel does the reverse: walks the wait queue, removes your thread, puts it back on the run queue. Eventually the scheduler picks it. The `read` call returns the bytes. Your thread resumes.

That is what "blocking" means: your thread is **literally taken off the CPU and pinned to a kernel data structure** until the kernel decides to wake it. Memory for the stack stays allocated. The scheduler still tracks it. Other threads on the run queue keep going, blissfully unaware.

Now the thread-per-connection cost from Beat 2 makes a sharper kind of sense. Most of those 100,000 threads aren't doing anything bad. They're just *parked* — one on each socket's wait queue — sitting there holding their stacks, waiting for the kernel to wake them.

The next beat shows how lopsided this is.

---

## 5. Where The Time Actually Goes

Take one HTTP request handler. A typical shape:

```
parse request headers      ~100 µs    (CPU work, in user-space)
look up user in database   ~20 ms     (blocked on network)
render JSON response       ~100 µs    (CPU work)
write response             ~100 µs    (mostly kernel, fast)
```

Add it up. The request takes ~20.3 ms wall-clock. The thread does ~300 µs of actual CPU work. That's **~1.5%**. The other 98.5% of the time, the thread is parked on a wait queue — the database socket's, mostly — holding its stack, contributing nothing.

Now multiply. 100,000 concurrent requests, each spending 98.5% of its life parked. The machine is running 100,000 threads to do the work of ~1,500 active ones. The other 98,500 are parked containers for waiting.

This is the design opportunity, and it's now precise: **we don't need a thread per connection. We need a thread per unit of active work.** The waiting can be represented as something cheaper — a small struct on a heap somewhere — because waiting isn't *doing* anything.

The catch: if we don't park a thread on the socket, *something* still has to notice when bytes arrive. The kernel was doing that for us via the wait queue. If we want it to stop, we need a different deal with the kernel.

The next beat strikes that deal.

---

## 6. Don't Park, Ask

The deal is called **non-blocking I/O**, and it's a single flag on the socket.

When you mark a file descriptor non-blocking and then call `read(fd, buf, 4096)`, the kernel changes its behavior. If there are bytes, it copies and returns, same as before. But if there *aren't* any bytes, instead of parking your thread on the socket's wait queue, the kernel returns immediately with a special error code: **`EAGAIN`** (or its synonym `EWOULDBLOCK`).

`EAGAIN` translates to: "I have nothing for you right now. Try again later. I did not park your thread."

```
       blocking read                non-blocking read
       ─────────────                ─────────────────
  call read(fd, ...)             call read(fd, ...)
         │                              │
         ▼                              ▼
    bytes ready?                   bytes ready?
    ┌────┴────┐                   ┌────┴────┐
   yes        no                  yes        no
    │          │                   │          │
    ▼          ▼                   ▼          ▼
  return    park thread          return    return EAGAIN
            on wait queue                   (thread stays running)
```

That changes everything. Your thread is no longer at the mercy of the kernel's wait-queue mechanic. It can ask one socket, get `EAGAIN`, ask the next socket, get bytes, process them, ask a third socket, get `EAGAIN`, and so on — never parking, never being descheduled by `read` itself.

But now you have a new problem. With one thread and a hundred thousand sockets, you can't just loop over all of them calling `read` to see if anything's ready. That's a hundred thousand syscalls per spin of the loop, and we just learned (Beat 3) that each syscall costs hundreds of nanoseconds before it does any work. A hundred thousand `EAGAIN`s per millisecond would burn the CPU just on syscall overhead.

You need to ask the kernel *one* question: "Of these hundred thousand sockets, which ones have something to tell me right now?" That question has a name, and several increasingly clever answers.

---

## 7. Who Tells You What's Ready?

The kernel offers a family of syscalls for this exact question. They've evolved over decades because each generation hit a scaling ceiling.

**`select` (1983).** You hand the kernel a bitmap of file descriptors you care about. It scans them, fills in another bitmap of which are ready, and returns. The catch: the bitmap is fixed-size (1024 fds on most systems), you rebuild it every call, and the kernel scans every fd you asked about every time. Cost is O(N) per call where N is fds watched. Fine at 100 connections, terrible at 100,000.

**`poll` (1986).** Same idea, no bitmap limit — you pass an array. Still O(N) per call. Still rebuilt every time. A bigger bucket, not a smarter one.

**`epoll` (Linux 2.6, 2002).** A different shape. You create an *epoll instance* (a kernel-side data structure) once. You add fds to it as connections arrive. The kernel keeps the set; you don't rebuild it. When you call `epoll_wait`, the kernel returns only the fds that *became* ready since you last asked — not all fds. Cost is O(R) where R is the number of ready fds, regardless of how many you're watching. 100,000 idle connections plus 10 active ones is a 10-element return, not a 100,010-element scan.

**`kqueue` (BSD/macOS, 2000).** Same shape as epoll, slightly earlier, more general (watches files, signals, processes too).

**`io_uring` (Linux 5.1, 2019).** Goes further. Instead of "tell me what's ready and I'll then issue the read," you submit the read itself into a shared ring buffer with the kernel. The kernel performs it and posts the completion into another ring buffer. You drain completions in batches. The syscall boundary from Beat 3 is crossed *once per batch*, not once per operation.

```
   select / poll:   "Here are all my fds. Which are ready?"   O(N) every call
   epoll / kqueue:  "Anything new on the set you're holding?" O(R)
   io_uring:        "Here's a batch of operations. Tell me when done."
```

The journey is: stop re-asking about idle fds, then stop crossing the kernel boundary for every operation. Each step is the same trick — *amortize the toll from Beat 3 across more useful work*.

For the rest of this guide, when we say "the demultiplexer" or "the poller," picture epoll. The principles transfer.

---

## 8. Readiness vs Completion

There's a subtle but important distinction between the epoll family and the io_uring family. It's worth one beat because the wording gets confused in interviews.

| Model | What the kernel tells you | What you do next |
|---|---|---|
| **Readiness** (`epoll`, `kqueue`) | "Socket #42 may have bytes you can read." | You call `read` yourself. It might still return `EAGAIN` if the bytes vanished. |
| **Completion** (`io_uring`, IOCP) | "The read you submitted on socket #42 is done; here are 1,400 bytes." | You consume the bytes. The work is already finished. |

Readiness means *try now*. Completion means *I tried for you*.

Readiness is cheaper per registration but pays per operation. Completion is heavier per registration but amortizes the operation itself. Both let one thread serve many sockets without parking — that's the property we needed. Pick the one that matches your platform and workload.

Here's what each model looks like in code.

**Readiness (epoll).** Register interest, wait, then call the syscall yourself:

```
// once, at connection accept time
epoll.add(conn_fd, READABLE)

// every loop turn
events = epoll_wait(epoll_fd, timeout)
for event in events:
    conn = connection_table[event.fd]
    if event.readable:
        while conn.read_budget_remaining:
            bytes = read(conn.fd, conn.input_buffer)   // you call read()
            if bytes > 0:
                parser.consume(bytes)
            elif bytes == EAGAIN:
                break     // drained; wait for the next readiness signal
            else:
                close_connection(conn)
                break
```

The OS notifies you. You do the I/O. `EAGAIN` is normal — it means "you drained the buffer, ask again when more arrives."

**Completion (io_uring).** Submit the operation upfront. The kernel executes it. You only harvest results:

```
// once, at connection accept time — pre-arm a read
sqe = io_uring_get_sqe(ring)
io_uring_prep_recv(sqe, conn_fd, conn.input_buffer, buf_len, 0)
sqe.user_data = conn_id         // tag so we know which connection this is
io_uring_submit(ring)

// every loop turn
cqe = io_uring_wait_cqe(ring)   // block until at least one operation is done
conn = connection_table[cqe.user_data]
if cqe.res > 0:
    parser.consume(cqe.res)     // kernel already filled conn.input_buffer
    rearm_recv(conn)            // submit the next read SQE immediately
elif cqe.res == 0:
    close_connection(conn)      // peer closed
else:
    handle_error(conn, cqe.res)
io_uring_cqe_seen(ring, cqe)    // advance the completion ring
```

Notice: there is no `read()` call anywhere in the loop body. Ownership of the buffer passed to the kernel at submission and returned to you at completion. You never check `EAGAIN` because there is no "was it actually ready?" question — the kernel only posts the CQE after the operation is done.

The structural consequence: with readiness, the loop reacts to signals and then runs syscalls. With completion, the loop pre-declares intent and processes results. The loop looks similar from outside, but the syscall boundary from Beat 3 moves — `io_uring` lets the kernel batch many operations and cross back once, rather than once per `read`/`write`.

Here's the boundary-crossing cost laid out visually for the same workload:

![epoll vs io_uring syscall boundary crossings](assets/single-threaded-servers-staff-interview/10-epoll-vs-iouring-syscalls.svg)

The asymmetry comes from two design choices io_uring makes that epoll doesn't:

1. **Batching.** One `io_uring_enter` syscall submits N operations and one harvests N completions. With epoll you have to call `read` / `write` once per operation.
2. **Shared memory rings.** The SQ and CQ are mmap'd pages visible to both user and kernel. Pushing an SQE or popping a CQE is a plain memory write/read — no syscall required to touch them. With epoll, every interaction with the ready list goes through `epoll_wait`.

Now we have every prerequisite: non-blocking sockets (Beat 6), one big question to the kernel (Beat 7), and a clear notion of what the answer means — including what the code looks like — (Beat 8). The loop writes itself.

---

## 9. The Event Loop, Finally

### Readiness loop (epoll)

```
while server_running:
    timeout = time_until_next_timer()
    events = epoll_wait(epoll_fd, timeout)   # one syscall, returns ready fds

    run_due_timers()

    for event in events:
        conn = connection_table[event.fd]

        if event.readable:
            read_until_eagain_or_budget(conn)
            if conn.has_complete_request:
                start_handler(conn)        # may schedule async work, returns fast

        if event.writable:
            write_until_eagain_or_budget(conn)

        update_interest(conn)              # tell poller what to watch next

    drain_completed_async_work()
    record_loop_lag()
```

Read it with the prior beats in mind:

- `epoll_wait` is the one big question from Beat 7. It's the only place we ever block, and we block on *everything at once*.
- `read_until_eagain` is Beat 6 in code: keep reading until the kernel says "no more right now."
- `_or_budget` exists because one chatty connection could otherwise monopolize the loop — a fairness constraint we'll formalize as backpressure in Beat 12.
- `start_handler` cannot itself block. If the handler needs a database call, it has to *schedule async work* and return. We'll see in Beat 14 what "async work" means concretely.
- `update_interest` is housekeeping: after we read, do we want to be woken on the next byte (readable) or wait until we have something to write (writable)?

### Completion loop (io_uring)

The io_uring loop looks different in one key way: you never call `read()` or `write()` inside the loop body. Instead, you submit operations (SQEs — submission queue entries) and harvest results (CQEs — completion queue entries). The kernel performs the actual I/O between those two steps.

```
# at server startup — pre-arm the listen socket accept
submit_accept_sqe(ring, listen_fd)

while server_running:
    run_due_timers()

    # block until at least one operation completes
    nr_ready = io_uring_wait_cqe_nr(ring, cqes, max_batch)

    for cqe in cqes[:nr_ready]:
        if cqe.user_data == ACCEPT_TOKEN:
            conn = new_connection(cqe.res)       # cqe.res is the new conn_fd
            connection_table[conn.fd] = conn
            submit_recv_sqe(ring, conn)          # pre-arm the first read
            submit_accept_sqe(ring, listen_fd)   # re-arm to accept the next

        elif cqe.user_data is a RECV_TOKEN:
            conn = connection_table[cqe.user_data.fd]
            if cqe.res > 0:
                parser.consume(cqe.res)          # bytes are already in conn.input_buffer
                if conn.has_complete_request:
                    start_handler(conn)
                submit_recv_sqe(ring, conn)      # re-arm for the next read
            elif cqe.res == 0:
                close_connection(conn)           # peer closed
            else:
                handle_error(conn, cqe.res)

        elif cqe.user_data is a SEND_TOKEN:
            conn = connection_table[cqe.user_data.fd]
            conn.output_buffer.advance(cqe.res)
            if conn.output_buffer.has_more:
                submit_send_sqe(ring, conn)      # keep draining

        io_uring_cqe_seen(ring, cqe)

    io_uring_submit(ring)                        # flush any newly queued SQEs
    record_loop_lag()
```

The shape change from the epoll loop:

| epoll loop | io_uring loop |
|---|---|
| `event.readable` → call `read()` → handle `EAGAIN` | submit `recv` SQE → harvest CQE with byte count |
| `event.writable` → call `write()` → handle `EAGAIN` | submit `send` SQE → harvest CQE with bytes sent |
| `update_interest` tells epoll what to watch next | re-arming means submitting the next SQE |
| syscall per `read`/`write` call | one `io_uring_submit` drains all pending SQEs in batch |

The invariants from Beat 13 still apply: the loop must return quickly, no blocking calls. What changes is *where* the syscall boundary sits. With epoll you cross it once to ask what's ready, then cross it again for every `read`/`write`. With io_uring you cross it once to submit a batch of work and once to harvest a batch of results — the kernel does the actual I/O while your loop is doing other things.

The loop is short. The discipline is everything. One blocking call anywhere in the body parks the whole thread (Beat 4), which parks every connection (potentially hundreds of thousands), which is the worst kind of outage — silent, server-wide, hard to attribute.

What this loop *can't* show you yet is the state. Each connection is partway through something — half a request parsed, waiting on a database, three quarters of a response written. The next beat names that state.

---

## 10. The Connection State Machine

In the thread-per-connection world, "where am I in this request?" was answered by the thread's call stack. Line 42 of the handler, three frames deep, holding two local variables — that *was* the state. When the thread parked on a socket read, the stack stayed intact, and when it woke, execution resumed at the same line.

The event loop has no per-connection stack. One thread serves everyone, and its stack churns through callbacks for different connections every few microseconds. So the state that *was* implicit in the call stack now has to be **explicit data** somewhere we can find it by fd.

```
connection_table[fd] = {
    fd,
    input_buffer,         partial bytes received
    parse_state,          which header line we're on, content-length seen, etc.
    output_buffer,        bytes ready to send, what's already been sent
    handler_state,        WAITING_FOR_DB | WRITING_RESPONSE | KEEP_ALIVE_IDLE
    pending_async_op,     correlation id for the in-flight DB call
    deadlines,            { read_by, write_by, idle_until, request_by }
    interest_mask,        what we currently ask the poller to watch
}
```

When the poller wakes us about fd 17, we look up `connection_table[17]`, find we're mid-parse with 200 bytes of headers buffered, copy the new bytes in, and try to advance the parse. When the database driver tells us correlation id `abc123` is done, we look up which connection was waiting on `abc123`, copy the result into its output buffer, and ask the poller to wake us when the socket is writable.

Every transition is a tiny step on this state machine. No step waits. Each step does one of: read, parse, advance, schedule async work, write, close. Then it returns to the loop.

This is what people mean by "explicit state replaces the call stack." It's also why event-loop debugging is harder — you can't read a single stack trace and understand a request's history. You have to read the connection record.

---

## 11. Where The Queues Live

The event-loop world is built of queues. Each one is the boundary between two parts of the system that move at different speeds. If you can name them and say where they live, you can reason about every backpressure and capacity decision later.

```
┌─ KERNEL ─────────────────────────────────────────────────────────────┐
│                                                                      │
│  NIC RX ring  →  socket recv buffer (per fd)  →  listen accept queue │
│                                                                      │
│  NIC TX ring  ←  socket send buffer (per fd)  ←                      │
│                                                                      │
│  epoll ready list (the kernel's "fds with something to report")      │
└──────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼ (poller.wait returns)
┌─ USER-SPACE (event-loop thread) ─────────────────────────────────────┐
│                                                                      │
│  per-connection input buffer   ←  read() copies bytes here           │
│  per-connection output buffer  →  write() copies bytes from here     │
│                                                                      │
│  pending-handlers queue (work the loop will get to this turn)        │
│  ready-continuations queue (async ops that completed, ready to fire) │
│  timer wheel (deadlines, ordered by fire time)                       │
└──────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼ (loop.submit(blocking_work))
┌─ WORKER POOL (separate threads, see Beat 14) ────────────────────────┐
│  submission queue   →   workers pick up jobs                         │
│  completion queue   →   loop drains results                          │
└──────────────────────────────────────────────────────────────────────┘
```

Every queue has the same four questions: **who pushes**, **who pops**, **how big can it get**, **what happens when it's full**.

- **NIC RX ring** — NIC pushes packets, kernel pops. Fixed size. Full = packet drops at the wire.
- **Socket recv buffer** — kernel TCP code pushes, your `read` pops. Sized by `net.core.rmem`. Full = TCP window closes (we'll come back to this in Beat 12).
- **Socket send buffer** — your `write` pushes, kernel TCP pops as ACKs arrive. Full = `write` returns `EAGAIN`.
- **Accept queue** — kernel pushes completed handshakes, your `accept` pops. Sized by `listen(fd, backlog)`. Full = new SYNs dropped.
- **Epoll ready list** — kernel pushes, `epoll_wait` drains. Unbounded in principle, bounded in practice by the number of fds watched.
- **Input buffer (yours)** — `read` pushes, parser pops. Sized by you. Full = stop reading from this socket (deliberately).
- **Output buffer (yours)** — handler pushes, `write` pops. Sized by you. Full = stop accepting work that would produce more output.
- **Pending handlers** — loop pushes when a request is complete, loop pops next turn. Bounded by your design.
- **Ready continuations** — async sources push, loop pops. Bounded by your design.
- **Timer wheel** — loop pushes on `set_timer`, loop pops by deadline. Bounded by number of in-flight requests.
- **Worker pool submission** — loop pushes, worker threads pop. **Must be bounded** or you reinvent the original wall.
- **Worker pool completion** — workers push, loop pops. Same.

When something goes wrong in production, the question is almost always "which queue is filling up, and why isn't the thing draining it draining fast enough?" Now you have the map.

### The same map under io_uring

io_uring rearranges this inventory. The same NIC and socket buffers exist in the kernel; the per-connection input/output buffers still exist in user-space (though they're now pre-registered with the kernel). But two structural changes follow from Beat 8:

- The **epoll ready list** disappears. Its job — telling user-space which fds are ready — is taken over by the **Completion Queue** in shared memory.
- A new **Submission Queue** appears as the user-to-kernel channel for "please do this operation."

Side-by-side:

![epoll vs io_uring queue inventory](assets/single-threaded-servers-staff-interview/11-epoll-vs-iouring-queues.svg)

The queue count is roughly the same. What changes is *where* the queues live and who has to cross the boundary to touch them:

| Concern | epoll | io_uring |
|---|---|---|
| "What's ready?" channel | epoll ready list (kernel only) — needs `epoll_wait` syscall to read | CQ ring (shared mmap) — plain memory read |
| "Do this I/O" channel | direct `read`/`write` syscall per op | SQ ring (shared mmap) — plain memory write, batched submit |
| Data path (kernel buffer → user buffer) | copied via `read`/`write` syscall | kernel writes user buffer directly (no syscall, optionally zero-copy) |
| Boundary crossings per op | 2 (epoll_wait amortized + read/write) | ~0 (amortized across batch) |

Both still need backpressure on the same queues (Beat 12 will cover this). The only "new" full-condition you have to design for is **CQ overflow** — if user-space falls so far behind that the CQ fills, additional completions are stashed in an overflow list and you've recreated the original wall in miniature.

---

## 12. Backpressure: The Feedback Signal

Backpressure is a feedback signal from a slow consumer to a faster producer telling it to slow down. That's the whole concept. Everything else is where you apply it.

The cleanest example lives inside TCP itself, and once you see it there, the application-level versions feel obvious.

When the kernel's socket receive buffer (Beat 11) fills up because your application isn't calling `read` fast enough, the kernel doesn't just drop the bytes. It shrinks the **TCP receive window** it advertises to the sender. The next ACK going back over the wire says, in effect, "I can only accept 1 KB more before you have to stop." The sender's TCP stack obeys: it stops sending until the window opens again. The slowness has propagated, hop by hop, all the way back to the original producer.

```
your handler is slow → input buffer fills → kernel recv buffer fills
   → kernel shrinks TCP window → ACKs carry the smaller window
   → sender's TCP stack stops sending → sender's send buffer fills
   → sender's write() returns EAGAIN → sender's application slows down
```

That whole chain is backpressure. No data is lost. No queue grows unboundedly. The system runs at the speed of its slowest stage.

Application-level backpressure is the same idea applied to every queue you own. Look back at Beat 11's queue list — for each one, you need an answer to "what happens when it's full," and "drop the producer's input rate" should usually be on the list.

| Queue (from Beat 11) | Backpressure move |
|---|---|
| Per-connection input buffer | Stop calling `read` on that fd. Kernel will shrink the TCP window automatically — TCP backpressure for free. |
| Per-connection output buffer (high watermark hit) | Stop calling handlers that would produce more output for this fd. Wait for the watermark to drop. |
| Pending-handlers queue | Stop reading from the listen socket (don't `accept`) — or accept and immediately close with 503. |
| Worker pool submission queue | Reject the submission. Handler must decide: shed, queue elsewhere, fail closed, fail open. |
| Timer wheel | Bounded by in-flight requests; if it explodes, the upstream limits are wrong. |
| Whole loop ("event-loop lag" exceeds budget) | Shed load at the edge: 503 fast, reject new connections, scale out. |

The pattern: **don't drop, don't buffer unboundedly. Push the slowness backward until it reaches something that can decide what to do — usually the load balancer or the client.**

A server without backpressure is not a server with a bug. It's a server that works perfectly until the day it doesn't, and then it works in a worse way than any thread-per-connection server would, because the failure is silent: memory growth, then OOM, then nothing.

---

## 13. One Callback At A Time — Cooperative Scheduling

The thread-per-connection model relied on the OS to be fair. The kernel scheduler would preempt any thread that ran too long and give other threads a turn. You could write a 50 ms CPU-bound handler and other requests would still progress, because the scheduler kept slicing.

The event loop has no such safety net. The loop is a **cooperative scheduler**: it runs one callback to completion, then runs the next. Nothing preempts a callback. If your handler takes 50 ms of CPU, every other connection waits 50 ms.

That's not a bug. It's the deal. Cooperative scheduling is *why* event loops are fast — no context switches between callbacks, no scheduler bookkeeping, hot cache. But the deal requires that every callback yield quickly.

"Quickly" has a budget. If your loop wants to handle 10,000 events per second with one core, the average callback has 100 µs of CPU to spend before it's eating into the next event's budget. Spend 1 ms and you've blown the budget by 10×.

The implications cascade:

- **No synchronous CPU work that scales with input size.** Parsing a 1 KB JSON is fine. Parsing a 10 MB JSON on the loop is a 50 ms stall.
- **No blocking syscalls, even ones that "usually" return fast.** `getaddrinfo` (synchronous DNS) is the classic trap. Usually 1 ms. Sometimes 5 seconds. The whole server hangs for 5 seconds.
- **No locks that contend.** If a callback takes a mutex and waits 10 ms for it, the loop is stuck for 10 ms.
- **No "big batch" work.** If you process a queue of 1000 items in one callback, the 999 connections waiting behind you are unhappy.

The two escape hatches: **slice the work** (process 50 items, schedule the next 50 to run on a future loop turn) or **offload the work** (hand it to a worker pool). Beat 14 covers the second.

The diagnostic for "did I violate cooperative scheduling" is a metric called **event-loop lag**: how much later did a timer fire than it was scheduled to? If lag is small (sub-millisecond), callbacks are yielding. If lag spikes to 50 ms, somebody ran a 50 ms callback. Every production event-loop server should be plotting loop lag continuously.

---

## 14. CPU-Bound Work And The Worker Pool

Some work cannot be made non-blocking. Password hashing burns CPU on purpose (that's the point). Image resizing doesn't have a "non-blocking" version — it computes pixels. Large JSON serialization is just allocation and copying.

For these, the escape hatch is a **worker pool**: a small set of OS threads that exist purely to absorb work the event loop refuses to do.

```
   event loop                worker pool
   ──────────                ───────────
   handler runs:
     validate request
     submit("hash password", input, callback_id=42)
     ── push to submission queue ──>  worker thread picks up
     return to loop                   computes hash (50 ms of CPU)
     [loop serves other requests]     pushes result + callback_id
                                      to completion queue
   loop drains completions:
     find connection waiting on id 42
     resume: write response
```

The worker pool restores parallelism for the heavy work without contaminating the loop. The threads are real OS threads, the kernel scheduler runs them across cores, the loop never blocks.

But the worker pool inherits the original wall from Beat 1, in miniature. If you have one worker and three CPU-bound requests arrive at once, two of them wait. If you have a thousand workers, you've recreated the thread-per-connection problem. So the pool is small and bounded — typically `~num_cores` for CPU-bound work, larger for genuinely blocking I/O that you can't fix any other way (legacy DB drivers, synchronous file I/O).

The submission queue (Beat 11) must be bounded, and the bound must trigger backpressure (Beat 12): if the queue is full, the handler must reject the work, not enqueue forever. Otherwise the queue grows to memory exhaustion and you've built a slow, silent outage instead of a fast, loud one.

One more subtle point: results come back on the *completion queue*, which the loop drains. If the loop is slow to drain (because it's busy with other callbacks), completed work piles up. So even with a worker pool, the loop's discipline from Beat 13 still applies.

---

## 15. Concurrency vs Parallelism

Before we talk about scaling across cores, lock down a distinction the next beats depend on.

- **Concurrency**: many tasks in flight, interleaved on however many CPUs you have.
- **Parallelism**: many tasks actually executing simultaneously, requiring multiple CPUs.

A single-threaded event loop is **massively concurrent and minimally parallel**: one core can have 100,000 connections in flight, but only one callback executes at any instant. That's fine for I/O-bound work because most connections are waiting (Beat 5), not computing.

It is not fine for CPU-bound work, because there's only one core doing the computing. To use the other cores on the machine, you need *more than one event loop*. The next two beats show how.

The misunderstanding to avoid: "single-threaded" describes the *user-space request-progression thread*, not the whole machine. The kernel is using every core (network stack, packet processing). The NIC is doing parallel DMA. The worker pool from Beat 14 uses cores. Even Redis, the canonical "single-threaded server," runs background threads for persistence and replication. The loop being single-threaded is a design choice about *one specific thread*, not a claim about the rest of the system.

---

## 16. Why `SO_REUSEPORT` Exists

The natural way to use N cores is to run N processes, each with its own event loop, each on the same machine. They all need to accept connections on the same port (say, 443). And there's the problem.

Historically, only one process could `bind()` to a port. So the pattern was: one parent process binds and `accept`s, then hands the fd to a worker. Or all workers share a single accept fd by inheritance — and now you've got the **thundering herd**: a new connection arrives, the kernel wakes every worker waiting on `accept`, all N of them race, one wins, N-1 go back to sleep having burned a context switch each.

`SO_REUSEPORT` (Linux 3.9, 2013) is the kernel's answer. It's a socket option that lets *multiple* processes bind to the same port, and the kernel itself distributes incoming connections across them.

```
   without SO_REUSEPORT          with SO_REUSEPORT
   ────────────────────          ─────────────────
   one accept queue              N accept queues (one per process)
   N processes contend           kernel hashes (src_ip, src_port, dst_ip, dst_port)
   thundering herd                 → routes connection to one queue
                                 no contention
                                 the chosen process wakes alone
```

The distribution is by 4-tuple hash. For a typical workload — many clients, varied IPs and ports — the distribution is approximately uniform. For pathological workloads it isn't:

- **Few clients with many connections each**: a single hot client's 4-tuples hash to a narrow band, overloading some workers.
- **Connections from a NAT or proxy fleet**: many connections share `(src_ip, src_port)` ranges, biasing the hash.
- **Long-lived WebSocket connections**: a worker that accepted many at startup keeps them all; the distribution skews until those connections die.

The fix for skew is usually a load balancer in front (HAProxy, an L4 LB) that itself does fairer distribution. `SO_REUSEPORT` is excellent for the common case and a foot-gun for the long-tail case.

---

## 17. Multiple Loops — What's Shared, What Isn't

Once you're running N event loops to use N cores, the question becomes: what do they share?

| What | Shared across loops? | Consequence |
|---|---|---|
| File descriptors | No (different processes) | Each loop has its own connection table; no cross-loop reads. |
| Heap memory | No (different processes) | Caches are per-process. 4 loops × 1 GB cache = 4 GB total, with 4× the cache misses. |
| In-memory state (sessions, counters) | No | Must live in shared external state (Redis, DB) or be partitioned. |
| Configuration | Yes, by re-reading | Hot reload needs each process to re-read. |
| Listen port | Yes via `SO_REUSEPORT` (Beat 16) | Kernel distributes. |
| OS resources (file limit, memory) | No (per-process limits) | Tune per-process, not per-machine. |

The cleanest mental model: **N event loops is N small servers behind a shared accept port**, not "one server with N threads." They cooperate only through external state.

Some runtimes (Node.js cluster mode, Nginx worker model) hide this by giving you one logical service that happens to be implemented as N processes. The hiding is leaky. The moment you want a request on worker 3 to invalidate a cache entry on worker 7, you've discovered that you don't have shared memory — you have a small distributed system on one machine, with all the consistency questions that implies.

A few production patterns:

- **Stateless workers + shared external cache**: simplest. Each worker is interchangeable; state lives in Redis. Backpressure (Beat 12) per worker; the LB does global load shedding.
- **Sticky sessions**: route the same client to the same worker, so worker-local state is correct. Cheap, but breaks on rebalance and biases load.
- **Sharded state**: each worker owns a slice of the key space (`hash(key) mod N`). Inside its slice, no coordination needed. Between slices, RPC. This is the model Redis Cluster takes inside one machine.

Pick the pattern that matches your state, not the other way around.

---

## 18. When It Wins, When It Breaks

Now the tradeoffs land on solid ground, because every term has been earned.

**Wins when:**

- Most of each request is waiting on the network (Beat 5), so the per-thread savings from Beats 2 and 6 are real.
- Per-request CPU is small enough to fit the cooperative budget (Beat 13).
- Connections are numerous and mostly idle — chat, push, gateways, proxies.
- The state machine per connection (Beat 10) is tractable to express.
- The team has the discipline to never block the loop and to monitor loop lag.

**Breaks when:**

- Per-request CPU is large and can't be sliced or offloaded (Beat 14 can't save you).
- Blocking libraries dominate the codebase and async alternatives don't exist.
- One tenant's request can produce unbounded in-memory work — and backpressure isn't designed in (Beat 12).
- Debugging needs to attribute a problem to a single request flow — the loss of the call-stack-as-state (Beat 10) hurts more than it helps.
- The team treats it like a thread-per-request server with one thread, instead of the cooperative scheduler it actually is.

The honest interview answer: the model is excellent for I/O-bound network services with disciplined operators, and dangerous for compute-bound services or teams that haven't internalized cooperative scheduling.

---

## 19. Invariants To Protect

If you were reviewing a single-threaded server in production, these are the lines whose violation is almost always the cause of a real incident. Each maps back to a beat.

- The event-loop thread never makes a blocking syscall. *(Beats 4, 6.)*
- The event-loop thread never runs CPU work that exceeds the per-callback budget. *(Beat 13.)*
- Every queue from Beat 11 has a bound and a documented full-behavior.
- Every connection has explicit deadlines: read, write, request, idle. *(Beat 10.)*
- Backpressure propagates: somewhere in the chain, something must be allowed to fail or shed. *(Beat 12.)*
- The worker pool's submission queue is bounded. *(Beat 14.)*
- Loop lag is plotted continuously and alerts. *(Beat 13.)*
- Cross-worker state lives somewhere that admits being a small distributed system. *(Beat 17.)*

That's the discipline. The model isn't magic — it's a precise trade: give up the OS's safety nets in exchange for amortizing the costs we identified in Beats 2 and 3. If you keep the trade honest, you get the win.
