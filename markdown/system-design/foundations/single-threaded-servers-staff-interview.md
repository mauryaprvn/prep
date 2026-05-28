# Single-Threaded Servers: Staff-Level Learning Pass

> Canonical merged note. This replaces the old learning-pass and staff-interview split. The goal is one flow: understand the mechanics first, then turn that understanding into an interview-ready answer.

## Journey Map

| Beat | What You Should Learn |
| --- | --- |
| 1. The wall | Why thread-per-connection stops scaling even when the CPU is not doing much useful work. |
| 2. What "single-threaded" means | The loop is single-threaded, not the whole machine. |
| 3. The kernel line | Why syscalls and kernel crossings matter. |
| 4. Blocking | What it means for a thread to park on a kernel wait queue. |
| 5. Nonblocking I/O | How `EAGAIN` lets the loop keep moving. |
| 6. Readiness vs completion | Why epoll says "try now" and io_uring says "done." |
| 7. Core architecture | Which parts live in kernel space, user space, shared rings, workers, and remote systems. |
| 8. epoll loop | Readiness first, then user-space `accept`, `read`, and `write` calls. |
| 9. io_uring loop | Operation first, then shared-ring completions. |
| 10. Connection state | Explicit state replaces the per-request call stack. |
| 11. Timeline | One callback at a time, many request lifetimes in flight. |
| 12. Backpressure | Where to invoke it and what each pressure signal does. |
| 13. Performance math | Why one loop maps to one callback CPU core. |
| 14. Worker pools | CPU or blocking work leaves the loop through a bounded side queue. |
| 15. Thread safety | Which races disappear and which ones still need design. |
| 16. Scaling | One loop, many cores, many workers, then many machines. |
| 17. Fit and failure | When this model wins and when it breaks. |
| 18. epoll details | Readable, writable, level-triggered, edge-triggered. |
| 19. Observability | Loop lag, queue depth, buffer bytes, and saturation. |
| 20. Interview close | Invariants, traps, and a two-minute answer. |

![One-hour staff interview talk track](assets/single-threaded-servers-staff-interview/09-one-hour-interview-map.svg)

---

## 1. The Wall

Picture a chat gateway. One process, one TCP port, thousands of open connections. Most users are idle, but every connection must stay open so the server can push messages.

The natural implementation is one thread per connection:

```text
accept connection
read request
query DB or cache
write response
loop for keep-alive
```

That model is easy to reason about because the request's state lives on the thread stack. But at high concurrency, most of those stacks are just waiting.

A Linux pthread may reserve megabytes of virtual address space for its stack. A JVM thread commonly carries a large stack plus runtime bookkeeping. Even if the resident memory is lower, the server still pays for kernel task structures, scheduler bookkeeping, thread-local storage, and cache churn.

What each waiting thread can occupy is not one neat number. It depends on OS, runtime, stack settings, and workload. But the shape is stable:

| Per waiting thread | Typical cost shape | Why it matters |
| --- | --- | --- |
| User stack reservation | Often large virtual memory, for example glibc pthread defaults around MB-scale reservation. | Even if pages are committed lazily, address space and guard regions are consumed. |
| Resident stack pages | Smaller at first, then grows with call depth and local variables. | Deep handlers, TLS, runtime frames, and large locals make "idle" threads less cheap. |
| Kernel task metadata | Kernel task structure, scheduler entity, kernel stack, wait-queue links. | The scheduler and wakeup path must track the parked thread. |
| Runtime metadata | JVM, Go, C library, profiler, GC, or tracing per-thread bookkeeping. | These costs are outside the kernel but still real memory and CPU overhead. |
| Cache footprint | Recently touched stack, TLS, locks, allocator state. | Waking many threads can destroy cache locality. |

The exact numbers are interview trivia. The invariant is not: a parked thread is a full execution context, not just a boolean saying "socket 17 is waiting."

![Thread memory and wait queues](assets/single-threaded-servers-staff-interview/14-thread-memory-wait-queues.svg)

The problem is not only memory. When many mostly-idle threads become runnable together, the scheduler has to pick among them, context switches increase, CPU caches go cold, and tail latency rises for work that was otherwise small.

The key staff-level phrasing:

> A thread is an expensive container for "I am waiting."

The event-loop model asks a sharper question: can waiting be represented as small explicit state instead of as an OS thread?

![Thread per connection vs event loop](assets/single-threaded-servers-staff-interview/01-thread-per-connection-vs-event-loop.svg)

---

## 2. What "Single-Threaded" Actually Means

"Single-threaded server" is often said too loosely. It does not mean the whole machine has one thread, or that only one request lifetime exists at a time.

Use this definition:

> A single-threaded server uses one user-space event-loop thread to coordinate many connections. The loop never waits on slow I/O. Each connection is explicit state. When the OS, a worker, a timer, or a remote dependency reports progress, the loop advances that connection a little and returns to the loop.

Different systems use this shape differently:

| System shape | What is single-threaded | What may still run in parallel |
| --- | --- | --- |
| Classic event-loop HTTP server | One loop thread owns socket events and callbacks. | Kernel networking, remote services, worker pool. |
| Nginx-style workers | Each worker process is mostly event-driven and single-threaded. | Many worker processes run on different cores. |
| Node.js service | JavaScript callbacks run on the main event loop. | libuv worker pool, OS I/O, child processes, remote services. |
| Redis-style command server | Main command execution is serialized. | Persistence, replication, kernel work, optional I/O helper threads. |

The interview correction:

> It is one callback at a time, not one request lifetime at a time.

Request A can be waiting on a database, request B can be waiting on a cache, and request C can be writing a response. Only the short user-space callback slice is single-threaded.

---

## 3. The Line Between User Space And Kernel Space

Your server code runs in user space. It owns its heap, buffers, runtime, and connection table. It cannot directly read from a NIC, manipulate TCP socket buffers, schedule threads, or touch another process's memory.

The kernel owns device drivers, the TCP stack, socket buffers, filesystems, page tables, and the scheduler. When user space needs kernel-owned work, it crosses the boundary with a syscall.

```text
USER SPACE
  event loop
  connection table
  input/output buffers
  worker queues

        read(fd, buf, n)
              |
              v
        syscall boundary
              |
              v

KERNEL SPACE
  socket buffers
  TCP state
  epoll ready list
  scheduler
  device drivers
```

A syscall is not free. The direct boundary crossing may be small, often hundreds of nanoseconds to a few microseconds depending on hardware, kernel, mitigations, and workload, but the indirect cost matters too: kernel code can disturb cache locality, and many tiny syscalls turn into a toll booth.

This is why event APIs evolve in the same direction:

| API family | Main idea |
| --- | --- |
| `select` / `poll` | Ask the kernel about a large set every time. |
| `epoll` / `kqueue` | Register interest once, then ask for the ready subset. |
| `io_uring` / IOCP-style completion | Submit operations, then consume completed operations in batches. |

The common trick is amortization: pay one boundary crossing for a batch of useful work.

---

## 4. What Blocking Actually Does

When a blocking `read(fd, buf, n)` finds no bytes, the kernel does not spin. It parks the thread.

Mechanically:

1. The kernel checks the socket receive buffer.
2. If bytes exist, kernel-mode code running for this syscall copies from the kernel socket buffer into the user-space address passed as `buf`, then the syscall returns to the same user thread.
3. If no bytes exist, it removes the thread from the scheduler's run queue.
4. It places the thread on a wait queue associated with that socket.
5. When data arrives, the kernel wakes the thread and puts it back on the run queue.

```text
run queue:
  thread A, thread C, thread D

socket 42 wait queue:
  thread B
```

That parked thread is not consuming CPU, but it still owns memory and scheduler identity. With one thread per connection, the server can have tens of thousands of parked stacks.

The wording matters: "the kernel copies bytes" does not mean the kernel did work spontaneously without a syscall. It means the user thread crossed into kernel mode through `read(fd, buf, n)`, and kernel code executed the copy before returning to user mode. If no bytes existed, the same syscall did not return immediately; the thread was parked, then later resumed at the same `read` call when the kernel had a result.

That is the wall from Beat 1 in kernel terms.

---

## 5. Nonblocking I/O: Do Not Park, Ask

When you set a socket to nonblocking mode, `read` changes behavior:

```text
blocking read, no bytes:
    park this thread on the socket wait queue

nonblocking read, no bytes:
    return EAGAIN / EWOULDBLOCK immediately
```

Now the loop can try a socket, learn there is no work, and move on without sleeping.

That alone is not enough. If you have 100,000 sockets, you cannot spin over all of them calling `read` just to receive 99,990 `EAGAIN`s. That would be 100,000 syscalls per loop turn.

So the loop needs one larger question:

> Which sockets can probably make progress right now?

That question is the job of the poller.

---

## 6. Readiness Versus Completion

This distinction is the center of the epoll versus io_uring confusion.

| Model | Kernel tells you | User-space does next |
| --- | --- | --- |
| Readiness: `epoll`, `kqueue` | "fd 17 may be readable now." | Call `read(fd 17, buffer, n)` yourself. It may still return `EAGAIN`. |
| Completion: `io_uring`, IOCP | "The read you submitted for fd 17 completed." | Consume the completion and advance connection state. |

Readiness means: try the operation now.

Completion means: the operation you asked for has finished.

The important io_uring detail is where the queues live. The submission queue and completion queue are not ordinary kernel-only queues. They are ring buffers mapped into the creating process with `mmap`. User space can write submission queue entries into its view of the ring, while the kernel accesses the same ring state from the kernel side. The rings are bound to that process's io_uring instance, not global queues shared by every process on the machine.

![Readiness versus completion with io_uring shared rings](assets/single-threaded-servers-staff-interview/10-readiness-completion-shared-rings.svg)

This answers the "one syscall" question:

```text
epoll path:
    epoll_wait() returns many ready fds
    read(fd A)
    read(fd B)
    write(fd C)
    ...

io_uring path:
    write many SQEs into shared memory
    io_uring_enter() once for the batch
    kernel consumes SQEs and performs operations
    user drains many CQEs from shared memory
```

io_uring is not "zero syscalls forever." It is "one syscall can submit and/or wait for a batch." With SQ polling and specific configurations, the syscall count can fall further, but the interview-safe answer is batching through shared rings.

Also be precise about "push." The kernel is not pushing arbitrary reads into your application. Your process submits an operation with a target fd and buffer. The kernel later completes that operation and posts a CQE. Your loop still owns buffer limits, partial reads, retries, cancellation, and resubmission.

---

## 7. Core Architecture

The high-level architecture is small. Color matters here: blue is kernel-owned, green is user-space loop state, amber is shared `io_uring` ring memory, and purple is the optional worker side path.

![Single-threaded server architecture](assets/single-threaded-servers-staff-interview/02-single-threaded-server-architecture.svg)

| Component | Responsibility | Staff nuance |
| --- | --- | --- |
| Nonblocking sockets | `accept`, `read`, and `write` return immediately if they cannot progress. | One accidental blocking call can stall every connection. |
| Poller or completion API | Reports readiness or completed operations. | epoll and io_uring differ in operation ownership. |
| Event loop | Drains events, advances state, schedules work, enforces budgets. | It is a cooperative scheduler. |
| Connection table | Stores parser state, buffers, deadlines, pending work, and interest masks. | This replaces the per-request stack. |
| Timers | Enforce read, write, request, idle, and upstream deadlines. | Missing deadlines create leaked state. |
| Worker pool | Runs CPU-heavy or unavoidable blocking work. | Submission and completion queues must be bounded. |

The next two beats are intentionally detailed. The pseudocode is not real Go, C, Java, or JavaScript. It is pseudocode whose job is to expose the state transitions and queues.

---

## 8. epoll Loop: Readiness First, Operation Second

An epoll loop has one main loop. It does not have one loop per connection.

```text
while server_running:
    deadline = next_timer_deadline()

    ready_events = epoll_wait(epoll_fd, deadline)

    worker_results = drain_worker_completion_queue()
    for result in worker_results:
        conn = connection_table[result.conn_id]
        apply_worker_result(conn, result)
        mark conn READY_TO_WRITE or READY_TO_CONTINUE

    run_expired_timers()

    for event in ready_events:
        if event.fd == listen_fd:
            repeat until accept budget is spent:
                conn_fd, err = accept(listen_fd)
                if err == EAGAIN:
                    break
                if err:
                    record_accept_error()
                    break
                set_nonblocking(conn_fd)
                connection_table[conn_fd] = new_connection(conn_fd)
                epoll_add(conn_fd, READABLE)
            continue

        conn = connection_table[event.fd]

        if event has READABLE:
            repeat until read budget is spent:
                n, err = read(conn.fd, conn.input.free_space)
                if n > 0:
                    conn.input.commit(n)
                    parse_available_bytes(conn)
                    continue
                if err == EAGAIN:
                    break
                close(conn)
                continue with next event

        while conn has complete requests and handler budget remains:
            action = run_handler_until_it_would_wait(conn)

            if action == PRODUCED_RESPONSE:
                conn.output.append(action.response_bytes)

            if action == NEEDS_ASYNC_IO:
                submit_nonblocking_db_or_rpc(conn, action)
                conn.state = WAITING_FOR_ASYNC_IO
                break

            if action == NEEDS_CPU_OR_BLOCKING_WORK:
                if worker_submission_queue is full:
                    apply_backpressure_or_fail_fast(conn)
                    break
                job_id = worker_submission_queue.push(conn.id, action.job)
                conn.state = WAITING_FOR_WORKER(job_id)
                break

        if event has WRITABLE or conn.output has bytes:
            repeat until write budget is spent or output is empty:
                n, err = write(conn.fd, conn.output.pending_bytes)
                if n > 0:
                    conn.output.consume(n)
                    continue
                if err == EAGAIN:
                    break
                close(conn)
                continue with next event

        epoll_update_interest(conn)

    record_loop_lag_and_queue_depths()
```

Read the loop as phases:

| Phase | What happens | Why it matters |
| --- | --- | --- |
| Wait | `epoll_wait` returns a batch of ready fds. | One syscall asks about many connections. |
| Resume workers | Worker completions are drained on the loop thread. | Worker results rejoin connection state safely. |
| Accept/read/write | User space still calls `accept`, `read`, and `write`. | Readiness is not completion. |
| Handler step | Handler runs only until it would wait. | No blocking inside the loop. |
| Offload | CPU or blocking work enters a bounded worker queue. | The loop avoids work that would stall everyone. |
| Interest update | The loop tells epoll what to report next. | Avoid useless writable events and stale reads. |

![epoll pseudocode trace](assets/single-threaded-servers-staff-interview/11-epoll-loop-trace.svg)

The worker pool is a side path, not a second event loop. The event-loop thread pushes jobs into a bounded submission queue. Worker threads pop jobs, run them, and push results into a completion queue. The loop drains that completion queue on a later turn.

The location of the queues:

![Queue location map for epoll and io_uring](assets/single-threaded-servers-staff-interview/12-queue-location-map.svg)

The epoll ready list is kernel-owned. Your input buffers, output buffers, timer heap, connection table, worker submission queue, and worker completion queue are user-space structures. io_uring's SQ and CQ rings are the exception: shared memory mappings visible to both the creating process and the kernel.

---

## 9. io_uring Loop: Operation First, Completion Second

The earlier confusing version had several loops, which made it look like three user-space loops were running at once. That is not the right mental model.

Use one event-loop turn with phases:

```text
while server_running:
    cqes = drain_io_uring_completion_ring()
    for cqe in cqes:
        op = operation_table[cqe.user_data]
        conn = connection_table[op.conn_id]

        if cqe failed:
            close_or_retry(conn, cqe.result)
            continue

        if op.kind == READ:
            conn.read_in_flight = false
            conn.input.commit(cqe.bytes_read)
            parse_available_bytes(conn)

        if op.kind == WRITE:
            conn.write_in_flight = false
            conn.output.consume(cqe.bytes_written)

    worker_results = drain_worker_completion_queue()
    for result in worker_results:
        conn = connection_table[result.conn_id]
        apply_worker_result(conn, result)

    run_expired_timers()

    for conn in runnable_connections while loop budget remains:
        while conn has complete requests and handler budget remains:
            action = run_handler_until_it_would_wait(conn)

            if action == PRODUCED_RESPONSE:
                conn.output.append(action.response_bytes)

            if action == NEEDS_ASYNC_IO:
                submit_nonblocking_db_or_rpc(conn, action)
                conn.state = WAITING_FOR_ASYNC_IO
                break

            if action == NEEDS_CPU_OR_BLOCKING_WORK:
                if worker_submission_queue is full:
                    apply_backpressure_or_fail_fast(conn)
                    break
                job_id = worker_submission_queue.push(conn.id, action.job)
                conn.state = WAITING_FOR_WORKER(job_id)
                break

        if conn should read and not conn.read_in_flight:
            if submission_ring has no free SQE:
                stop_submitting_this_turn()
                break
            op_id = remember_operation(conn.id, READ)
            place SQE in submission ring:
                READ conn.fd into conn.input.free_space
                user_data = op_id
            conn.read_in_flight = true

        if conn.output has bytes and not conn.write_in_flight:
            if submission_ring has no free SQE:
                stop_submitting_this_turn()
                break
            op_id = remember_operation(conn.id, WRITE)
            place SQE in submission ring:
                WRITE conn.output.pending_bytes to conn.fd
                user_data = op_id
            conn.write_in_flight = true

    submit_count = number_of_SQEs_prepared_this_turn()

    if submit_count > 0 or no immediate user_space_work_remains:
        io_uring_enter(
            submit = submit_count,
            wait_for = desired_completion_count_or_zero,
            timeout = next_timer_deadline()
        )

    record_loop_lag_and_queue_depths()
```

This is still one user-space loop. The phases happen sequentially:

1. Drain completed kernel operations.
2. Drain completed worker jobs.
3. Advance connection state.
4. Prepare new read/write SQEs.
5. Enter the kernel once for the batch, often submitting and optionally waiting.
6. On a later return or next turn, drain the CQEs that finished.

![io_uring pseudocode trace](assets/single-threaded-servers-staff-interview/13-io-uring-loop-trace.svg)

The kernel can make progress on submitted SQEs while the user-space loop is not executing those operations. That is the point. But user space still controls what operations exist, which buffers they target, how many are in flight, and how completions map back to connection state.

Accept follows the same pattern:

```text
if server should accept and not accept_in_flight:
    place SQE in submission ring:
        ACCEPT listen_fd
        user_data = accept_operation_id
    accept_in_flight = true

on ACCEPT completion:
    accept_in_flight = false
    conn_fd = cqe.result
    set_nonblocking(conn_fd)
    connection_table[conn_fd] = new_connection(conn_fd)
    mark connection should read
```

For sockets, be careful in interviews: io_uring does not remove partial reads, backpressure, cancellation, buffer lifetime, or overload. It changes the operation contract and batching model.

---

## 10. Connection State Replaces The Stack

In a thread-per-connection server, the call stack stores "where this request is":

```text
handle_request
  read_body
  query_database
  render_response
```

In an event-loop server, that stack cannot stay parked. The loop stack is constantly reused for different connections. So every connection needs explicit state:

```text
connection_table[fd] = {
    fd,
    input_buffer,
    parse_state,
    output_buffer,
    handler_state,
    pending_async_operation,
    pending_worker_job,
    read_in_flight,
    write_in_flight,
    deadlines,
    interest_mask
}
```

![Connection state machine](assets/single-threaded-servers-staff-interview/03-connection-state-machine.svg)

Your intuition is right: the design did not make waiting free. It changed what waits.

In the thread-per-connection model, waiting is represented by a parked thread: stack, scheduler identity, kernel wait-queue membership, and runtime bookkeeping. In the event-loop model, waiting is represented by kernel socket state plus a user-space connection object. That object still consumes memory, and its buffers can dominate memory if you size them lazily or let them grow unbounded.

| Waiting representation | Memory exists? | What is avoided |
| --- | --- | --- |
| Parked thread per connection | Yes: stack, task metadata, scheduler state, wait-queue links, runtime state. | Nothing. This is the baseline cost. |
| Socket plus connection object | Yes: fd, kernel socket buffers, parser state, app buffers, deadlines, pending operation ids. | Per-connection user stack, scheduler entity, blocked call stack, context-switch pressure. |

So the sharper statement is:

> Event loops do not eliminate per-connection memory. They replace parked execution contexts with explicit data structures and event notifications.

That replacement only wins if the connection object is kept bounded. If each connection preallocates a 1 MB input buffer, the event loop has merely moved the memory problem from stacks to buffers.

Every event is a small transition:

| Event | State transition |
| --- | --- |
| socket readable | bytes enter input buffer, parser advances. |
| request complete | handler runs until it produces output or waits. |
| DB/RPC completion | waiting handler resumes with result. |
| worker completion | CPU/blocking result becomes loop-owned state again. |
| socket writable | output buffer drains partially or fully. |
| timeout | connection closes or request fails. |

This is why event-loop debugging can be harder. You cannot always read one synchronous stack trace. You inspect connection state and event history.

One more nuance: the transition is applied synchronously by the event-loop thread, but the trigger may be asynchronous. A readable socket, io_uring CQE, DB response, worker completion, or timer expiry can arrive while the loop is doing something else. The loop later drains that event source and applies the state change in a bounded callback.

---

## 11. Timeline Mental Model

This is the small example that usually makes the model click:

![Readiness timeline](assets/single-threaded-servers-staff-interview/04-readiness-timeline.svg)

```text
t0: loop accepts request A
t1: loop reads A, sends DB request, stores "A waits for DB"
t2: loop reads request B
t3: loop reads request C
t4: DB response for A arrives
t5: loop resumes A and writes response bytes
```

No request owns a thread while waiting. The one loop thread is used only for the short slices where user-space state can move forward.

That is the concise answer to:

> "But isn't it only one request at a time?"

It is one callback at a time. Many request lifetimes overlap.

---

## 12. Backpressure: Every Queue Needs A Full Behavior

Backpressure is the signal from a slower consumer to a faster producer: slow down, stop, shed, or close.

![Backpressure flow control](assets/single-threaded-servers-staff-interview/06-backpressure-flow-control.svg)

TCP already does this. If your application stops reading, the socket receive buffer fills. The kernel advertises a smaller receive window. The sender's TCP stack slows down. Eventually the sender's application sees `write` block or return `EAGAIN`.

Application-level backpressure is the same idea applied to your own queues. The key is to say where you invoke it, what mechanism you use, and who feels the slowdown.

| Pressure point | How you invoke backpressure | What happens next |
| --- | --- | --- |
| Accept path | Stop calling `accept`, lower accept budget, or close early with overload response. | Listen backlog fills, load balancer sees failures or latency, new clients slow down or retry elsewhere. |
| Per-connection input buffer | Stop reading from that fd when high watermark is hit. | Kernel receive buffer fills, TCP receive window shrinks, sender's TCP stack slows down. |
| Request body | Enforce max body size, read deadline, streaming parser, per-tenant body budget. | Large or slow uploads fail before consuming unbounded memory. |
| Parser and handler queue | Limit ready callbacks per turn and route-level concurrency. | Hot routes cannot starve every other connection. Excess work is delayed or shed deliberately. |
| Output buffer | Stop producing more bytes when high watermark is hit; keep writable interest only while output exists. | Slow clients stop accumulating unlimited response memory. Write timeout can close them. |
| Upstream DB/RPC | Use connection-pool limits, deadlines, circuit breakers, and cancellation. | The service stops creating more upstream work than dependencies can handle. |
| Worker submission queue | Use a bounded queue. If full, reject, degrade, or fail fast. | CPU/blocking work cannot build an invisible memory backlog. |
| io_uring SQ ring | Stop preparing SQEs when ring capacity is low. | The loop waits for completions before adding more in-flight kernel work. |
| io_uring CQ ring | Drain CQEs every turn and alert on overflow or high occupancy. | Slow completion draining is treated as loop saturation, not ignored. |
| Whole loop | Watch loop lag and shed load when lag crosses budget. | The system protects tail latency by refusing work before memory grows without bound. |

The unspoken truth: an event-loop server without backpressure can look excellent right up to the moment it becomes an OOM incident. Async does not remove overload. It often hides overload longer.

---

## 13. Cooperative Scheduling And Performance Math

The event loop is a cooperative scheduler. It runs one callback until that callback returns. The OS does not preempt a callback and run another connection's callback on the same loop thread.

That is why the loop is fast: no per-callback OS scheduling, less locking, better locality.

That is also why it is fragile: one bad callback can delay every connection.

Use two pieces of math in interviews.

Little's Law:

```text
concurrency = throughput * latency
```

At `10,000 rps` and `50 ms` average latency:

```text
10,000 * 0.050 = 500 in-flight requests
```

Loop CPU demand:

```text
loop_cpu_seconds_per_second = rps * loop_cpu_time_per_request
```

If each request uses `100 microseconds` on the loop:

```text
10,000 * 0.0001 = 1 CPU core at 100%
```

At a safer `70%` target:

```text
0.70 / 0.0001 = 7,000 rps per loop
```

If each request uses `1 ms` on the loop:

```text
0.70 / 0.001 = 700 rps per loop
```

The lesson is not "single-threaded is slow." The lesson is: a single event loop is excellent when per-request loop CPU is tiny and waiting happens outside the loop.

---

## 14. Worker Pools: Where Heavy Work Goes

Some work should not run on the loop:

| Work | Why it leaves the loop |
| --- | --- |
| Password hashing | CPU-heavy by design. |
| Large JSON parse or serialization | CPU and allocation heavy. |
| Compression | CPU-heavy, sometimes input-size dependent. |
| Image/video processing | Long CPU bursts. |
| Synchronous file I/O | Can block unpredictably. |
| Synchronous DNS | Fast until it is very slow. |
| Legacy blocking clients | They park a thread, so park a worker, not the loop. |

![Offload CPU-bound work](assets/single-threaded-servers-staff-interview/07-offload-cpu-bound-work.svg)

Worker thread pseudocode:

```text
worker_thread:
    while pool_running:
        job = worker_submission_queue.pop_blocking()
        result = run_cpu_or_blocking_job(job)
        worker_completion_queue.push(job.conn_id, job.id, result)
        wake_event_loop()
```

Event-loop side:

```text
if handler needs CPU_OR_BLOCKING_WORK:
    if worker_submission_queue is full:
        apply_backpressure_or_fail_fast(conn)
    else:
        job_id = worker_submission_queue.push(conn.id, job)
        conn.state = WAITING_FOR_WORKER(job_id)
    return to loop
```

The pool is intentionally small and bounded. For CPU work, it is often near the number of cores. For unavoidable blocking I/O, it may be larger, but every extra worker is another real OS thread with memory, scheduling, and failure-mode costs.

Do not say "just add a worker pool." A staff answer says: add a bounded worker pool with queue limits, deadlines, cancellation, saturation metrics, and an overload policy.

---

## 15. Thread Safety And State

Single-threading removes one class of bug: two CPU threads cannot simultaneously mutate the same loop-owned connection object. That is useful, but it is narrower than people think.

Concurrency still appears in four places.

| Where concurrency still exists | Example bug | Design move |
| --- | --- | --- |
| External state | Two requests read account balance `100`, both write back `90`. | DB transaction, compare-and-swap, version column, idempotency key. |
| Async callback ordering | Request is cancelled, then a late DB response tries to write to a closed connection. | Operation id, generation number, cancellation token, ignore stale completions. |
| Worker pool results | Worker finishes after timeout and pushes a result for state that no longer exists. | Completion validates `conn_id` plus request generation before applying. |
| Multiple event-loop workers | Worker 3 updates local cache, worker 7 serves stale value. | External cache invalidation, single-writer ownership, sharding, pub/sub, or no local correctness cache. |

Inside one loop, state mutation is synchronous: the loop drains an event and applies the transition. Across the system, events can arrive in any order. That is why you still need explicit ownership and versioning.

Practical rules:

| Rule | Why it solves the real problem |
| --- | --- |
| Keep connection state loop-owned. | Avoid locks on the hot path and make transitions easy to reason about. |
| Put correctness-sensitive shared state outside the loop. | Databases, Redis, queues, or coordinators can provide transactions, leases, or CAS. |
| Attach operation ids to async work. | Late completions cannot accidentally mutate the wrong request. |
| Make retries idempotent. | Network retries and late completions become safe to replay or ignore. |
| Prefer single-writer per key when possible. | It turns cross-worker concurrency into routing and ownership instead of locking. |

Good interview phrasing:

> Single-threaded removes loop-local data races. It does not remove logical races, stale async completions, worker-result races, or cross-process coordination problems.

---

## 16. Scaling Across Cores

One event loop uses at most one CPU core for user-space callback execution because one thread is executing that loop. The kernel may process packets on other cores, the NIC may do DMA, worker threads may run elsewhere, and remote services may do work in parallel. But the callback code owned by that loop cannot run on two CPU cores at the same instant. https://superuser.com/questions/1727628/are-the-threads-in-each-process-limited-to-1-cpu

On a 10-core machine, a single loop can still become CPU-limited while nine cores are mostly idle. The usual answer is not to make one loop magically parallel. The usual answer is to run multiple loop workers.

![Scale across cores](assets/single-threaded-servers-staff-interview/08-scale-across-cores.svg)

The scaling ladder:

| Step | What you do | New problem introduced |
| --- | --- | --- |
| One loop, one machine | Simplest event-loop worker. | One CPU core limits callback throughput. |
| One loop plus worker pool | Offload CPU-heavy or blocking work. | Worker queue saturation, cancellation, stale completions. |
| Multiple loops on one machine | Run N processes or N loop threads across cores. | Connection distribution, per-worker memory, cross-worker state. |
| `SO_REUSEPORT` on one machine | Each process binds the same port; kernel distributes new connections. | Distribution can skew, especially with long-lived connections. |
| Local load balancer or master process | One acceptor or local proxy distributes to workers. | Extra hop and a possible bottleneck if poorly designed. |
| Multiple machines | External load balancer spreads connections across hosts. | Global state, failover, draining, sticky sessions, hot shards, capacity planning. |

`SO_REUSEPORT` is mainly a same-machine scaling tool. It lets multiple processes bind the same `(ip, port)` and lets the kernel choose which worker receives a new connection. It avoids a single acceptor bottleneck and the old thundering-herd problem, but it does not solve cross-machine load balancing or shared state.

Common patterns:

| Pattern | How it works | Tradeoff |
| --- | --- | --- |
| Multiple processes behind a load balancer | Each process owns its own loop and connection table. | Simple, but in-memory state is per process. |
| `SO_REUSEPORT` | Multiple processes bind the same port and the kernel distributes accepts. | Can skew with long-lived connections or uneven 4-tuples. |
| Runtime cluster mode | A master supervises or distributes to worker processes. | Adds lifecycle and restart behavior. |
| External shared state | Redis, DB, or queue stores correctness-sensitive state. | Adds latency and consistency decisions. |
| Worker pool | The loop offloads CPU or unavoidable blocking calls. | Queueing and saturation become design concerns. |

`SO_REUSEPORT` exists because sharing one accept queue can create a thundering herd. With reuseport, each worker can have its own listening socket, and the kernel chooses one for a new connection.

The staff framing:

> N loops is closer to N small servers on one machine than one magical shared-memory server.

If worker 3 has a cache entry and worker 7 needs it invalidated, you have a coordination problem. You solve that with external state, ownership, sharding, or messaging.

Once one machine is saturated, multiple machines add a second layer of the same questions: how do connections get distributed, where does session state live, how do you drain a host, how do you avoid hot tenants, and how does backpressure propagate to the load balancer instead of piling up inside every worker?

---

## 17. Where This Model Wins And Breaks

| Dimension | Event-loop server | Thread-per-request server |
| --- | --- | --- |
| Idle connection cost | Low, explicit state plus buffers. | Higher, thread stack and scheduler identity. |
| Programming model | Async state machine, callbacks, futures, continuations. | Straight-line blocking code. |
| Latency risk | One blocking callback hurts everyone on the loop. | One blocked thread hurts one request until the thread pool saturates. |
| CPU parallelism | Requires multiple loops or worker pools. | Natural across request threads. |
| Backpressure | Must be designed into every queue. | Still needed, but the failure shape is often more visible. |
| Debugging | Async histories and state machines. | Synchronous stack traces are easier. |

Wins when:

| Workload shape | Why it fits |
| --- | --- |
| Many mostly idle connections | Waiting becomes cheap state. |
| I/O-bound requests | The loop handles short slices while remote systems wait. |
| Small per-request CPU | Cooperative scheduling stays fair. |
| Protocol gateways, proxies, WebSockets | Lots of open sockets, little per-event work. |
| Teams with good operational discipline | Backpressure, deadlines, and loop-lag metrics are maintained. |

Breaks when:

| Failure shape | Why it hurts |
| --- | --- |
| CPU-heavy handlers | One loop core becomes the bottleneck. |
| Blocking libraries | One call can park the entire loop. |
| Unbounded buffers | Slow clients become memory outages. |
| No deadlines | Dead connections and upstream waits leak state. |
| Poor observability | Loop stalls are misdiagnosed as generic CPU or network issues. |

Do not present event loops as universally better. The mature answer names the workload.

---

## 18. Readable, Writable, Level, And Edge

A readable socket usually means one of these:

| Readable means | What the loop does |
| --- | --- |
| New data is available | Read into the input buffer. |
| Peer closed | Read returns EOF and the loop closes state. |
| Error is pending | Read fails and the loop records/cleans up. |
| Listening socket has connections | Accept until budget or `EAGAIN`. |

A writable socket means the kernel send buffer may accept some bytes. It does not mean the whole response will fit.

Write loop:

```text
while output_buffer.not_empty and write_budget_remaining:
    n, err = write(fd, output_buffer.next_chunk)

    if n > 0:
        output_buffer.consume(n)
        continue

    if err == EAGAIN:
        keep WRITABLE interest
        return

    close_connection()
    return

if output_buffer.empty:
    remove WRITABLE interest
```

The subtle point: register writable interest only when you have output. Most sockets are writable most of the time, so permanent writable interest can spin the loop.

For epoll modes:

| Mode | Meaning | Common bug |
| --- | --- | --- |
| Level-triggered | Keep reporting while the condition remains true. | Repeated wakeups if you leave data unread. |
| Edge-triggered | Report when readiness changes from not-ready to ready. | If you do not drain until `EAGAIN`, you may never get another event. |

Staff phrasing:

> With edge-triggered readiness, drain until would-block, subject to fairness budgets. With level-triggered readiness, the loop can be simpler but may receive more repeated notifications.

---

## 19. Observability

Monitoring CPU is not enough. A loop can have terrible tail latency before CPU is pegged.

| Signal | What it tells you |
| --- | --- |
| Event-loop lag | Timers fired late because callbacks blocked the loop. |
| Callback duration | Which route or handler monopolizes the loop. |
| Ready event batch size | Whether the loop is falling behind socket readiness. |
| Open connections | fd and memory pressure. |
| Per-connection input/output bytes | Slow clients, large bodies, and large responses. |
| Worker submission queue depth | Worker-pool saturation. |
| Worker completion queue depth | Loop is not draining completed work fast enough. |
| io_uring SQ/CQ occupancy | Submission pressure or completion-drain pressure. |
| Timeout and cancellation counts | Slow clients or slow dependencies. |
| Accepted, rejected, dropped, closed | Overload policy in action. |

If the design doc says "we will monitor CPU and errors," it is not interview-ready. For event loops, loop lag and queue depth are first-class correctness signals.

---

## 20. Interview Answer Skeleton

Two-minute version:

```text
Single-threaded servers are usually event-driven. One event-loop thread owns request progression for many connections. Sockets are nonblocking, and the loop uses a poller like epoll/kqueue or a completion API like io_uring to learn when work can progress.

In the epoll model, the kernel reports readiness, then user space calls read or write. In the io_uring model, user space submits operations through shared SQ ring memory, enters the kernel for a batch, and later drains CQEs from shared completion ring memory.

The loop never waits on slow work. If a request needs a DB call, cache call, timer, disk call, or CPU-heavy job, the loop schedules that work and stores explicit connection state. A worker pool is used only for CPU-heavy or unavoidable blocking work, and its queues must be bounded.

This gives high concurrency for I/O-bound workloads because many request lifetimes overlap while only one callback executes at a time. It fails when code blocks the loop, burns too much CPU on the loop, buffers unbounded data, lacks backpressure, or hides saturation. Production systems scale across cores with multiple event-loop workers, SO_REUSEPORT or load balancers, worker pools, and external state for cross-worker correctness.
```

Common traps:

| Trap | Better answer |
| --- | --- |
| "Single-threaded means one request at a time." | One callback at a time, many request lifetimes in flight. |
| "Nonblocking means nothing waits." | Waiting still happens, just not on the loop thread. |
| "epoll reads data for me." | epoll reports readiness; user space still calls `read`. |
| "io_uring pushes reads into my app." | User submits operations; kernel posts completions for those operations. |
| "io_uring always uses one syscall." | It can submit/wait for batches with one syscall; exact count depends on mode and workload. |
| "No locks means no races." | Loop-local data races reduce, but logical and distributed races remain. |
| "Just add workers." | Worker queues need bounds, deadlines, cancellation, and saturation behavior. |
| "Writable means write all bytes." | Writable means the kernel may accept some bytes. Partial writes are normal. |

Final invariants to protect:

| Invariant | Why |
| --- | --- |
| The event-loop thread never blocks. | One block stalls every connection on that loop. |
| Callback CPU is bounded. | Cooperative scheduling has no preemptive rescue inside the loop. |
| Every queue has a bound and a full behavior. | Unbounded async queues become memory outages. |
| Every connection has deadlines. | Dead clients and slow dependencies cannot leak forever. |
| Worker submission is bounded. | Otherwise the worker pool recreates the original thread wall as a queue wall. |
| Writable interest is conditional. | Always-writable sockets can create useless wakeups. |
| Loop lag, queue depth, and buffer bytes are measured. | These reveal the model's real failure modes. |
| Cross-worker state is explicit. | Multiple loops form a small distributed system. |

Closing sentence:

> A single-threaded server turns waiting into explicit state and events. It is powerful for high-concurrency I/O-bound work, but only if the design keeps the loop nonblocking, bounds every queue, propagates backpressure, and uses workers or extra loops deliberately.
