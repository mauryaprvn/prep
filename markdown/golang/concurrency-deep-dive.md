# Concurrency in Go: A Staff-Level Deep Dive

> Thesis: Go did not give you better threads. It gave you a cheaper unit of execution (the **goroutine**) and a first-class way to coordinate them (the **channel**), then built a scheduler that multiplexes thousands of goroutines onto a handful of OS threads. Once you internalize *"don't communicate by sharing memory; share memory by communicating,"* the locks become the exception and the channels become the default — the reverse of what your Java instincts will tell you.

This is a journey, not a reference card. Each beat assumes the one before it. We start with a single barista and end with lock-free counters and deadlock detectors. Read top to bottom; the payoff at the end only lands if you walked the path.

Throughout, a **🟦 Java aside** sits next to each Go idea so you can map what you already know onto what Go does differently. And watch for three recurring markers:

- **💡 Tip** — something that makes the code cleaner or faster.
- **🪤 Trap** — something that will bite you in code review or production.
- **🔬 Try it** — a tiny experiment to run yourself, because concurrency is learned in the terminal, not on the page.

---

## Journey Map

```mermaid
flowchart TD
    A[1. One barista, many orders<br/>Concurrency vs Parallelism] --> B[2. The unit of work<br/>Process vs Thread vs Goroutine]
    B --> C[3. The state machine<br/>Goroutine lifecycle & the scheduler]
    C --> D[4. The bug<br/>Race conditions & the -race detector]
    D --> E[5. The lock<br/>Mutex, RWMutex, TryLock]
    E --> F[6. The Go pivot<br/>Channels: share by communicating]
    F --> G[7. Coordination<br/>Producer-Consumer, Semaphore, WaitGroup, Cond]
    G --> H[8. Orchestration<br/>select, context, worker pools]
    H --> I[9. Going lock-free<br/>CAS & atomics]
    I --> J[10. When it all goes wrong<br/>Deadlock, Livelock, contention]
    J --> K[11. Put it together<br/>A thread-safe LRU cache]
```

---

## 1. One Barista, Many Orders

Picture a coffee shop with **one barista**. Five customers order at once. The barista doesn't clone herself — she starts your latte, and *while the espresso machine runs*, she takes the next order, steams milk for a third, rings up a fourth. Nobody is served truly simultaneously, yet all five orders make progress in the same stretch of time.

That is **concurrency**: dealing with many things at once by interleaving them. It is a *structure* — a way of decomposing a program into independently progressing tasks.

Now add a second barista. Two lattes are pulled at the **exact same instant**. That is **parallelism**: doing many things at once, physically, on separate hardware.

The line that took me years to fully respect, from Rob Pike:

> **Concurrency is about *dealing with* many things at once. Parallelism is about *doing* many things at once.**

Concurrency is a property of your *code*. Parallelism is a property of the *machine it runs on*. You can have concurrency on a single core (one barista, time-slicing) and you can have parallelism only if the hardware offers more than one core (two baristas).

Why you should care: every backend you will ever ship is concurrent. A web server handling 10,000 connections, a mobile app keeping the UI responsive while the network spins, a database flushing to disk while serving reads — all concurrency. Get this model wrong and you get the bugs that only show up at 3 a.m. under load.

> 🟦 **Java aside.** You've lived this already: a `Thread` per request, or a servlet container's thread pool fielding many requests on a few threads. Java made you reach for `synchronized` and `java.util.concurrent` to make it safe. Go reaches for something lighter first. That difference is the whole story — keep reading.

This next beat is the one people quote wrong in interviews. Let's make the distinction physical.

---

## 2. Concurrency vs Parallelism, Made Physical

Here is the same four tasks, scheduled two ways.

**Concurrent (one core, interleaved):** tasks take turns. Total wall-clock time ≈ sum of the work.

```mermaid
gantt
    title One Core — Concurrent (interleaved)
    dateFormat X
    axisFormat %L
    section Core 0
    Task A :0, 2
    Task B :2, 4
    Task A :4, 6
    Task C :6, 8
    Task B :8, 10
```

**Parallel (two cores, simultaneous):** tasks overlap in real time. Wall-clock time shrinks.

```mermaid
gantt
    title Two Cores — Parallel (simultaneous)
    dateFormat X
    axisFormat %L
    section Core 0
    Task A :0, 5
    section Core 1
    Task B :0, 5
```

In Go, **you write concurrency; the runtime decides the parallelism.** The knob is `GOMAXPROCS` — the number of OS threads allowed to run Go code simultaneously. Since Go 1.5 it defaults to the number of CPU cores.

```go
import "runtime"

runtime.GOMAXPROCS(1) // concurrent but never parallel — one core's worth of execution
runtime.GOMAXPROCS(8) // up to 8 goroutines truly running at the same instant
```

Here's the experiment that makes it click. A CPU-bound job — summing a huge slice — split across N workers:

```go
func sumParallel(nums []int, workers int) int {
    chunk := (len(nums) + workers - 1) / workers
    results := make(chan int, workers)

    for w := 0; w < workers; w++ {
        lo := w * chunk
        hi := min(lo+chunk, len(nums))
        go func(part []int) {                // each goroutine, its own slice
            s := 0
            for _, v := range part {
                s += v
            }
            results <- s
        }(nums[lo:hi])
    }

    total := 0
    for w := 0; w < workers; w++ {
        total += <-results                   // gather the partial sums
    }
    return total
}
```

> 🔬 **Try it.** Run this with `GOMAXPROCS=1` and then `GOMAXPROCS=8` on a slice of 100M ints. With one core, more workers make it *slightly slower* (scheduling overhead, no speedup). With eight cores, you'll see real wall-clock speedup — but never quite 8×, because of Amdahl's law and the cost of splitting and gathering. **Measure it. The number teaches more than the paragraph.**

> 🪤 **Trap.** Throwing goroutines at an **I/O-bound** problem (waiting on network/disk) scales beautifully even on one core — the waiting overlaps. Throwing goroutines at a **CPU-bound** problem only helps up to `GOMAXPROCS`. Confusing the two is the single most common "why isn't my concurrency faster?" mistake.

> 🟦 **Java aside.** Java's analog is `ForkJoinPool` / parallel streams (`list.parallelStream().mapToInt(...).sum()`) bounded by `Runtime.availableProcessors()`. Same physics, different ergonomics: in Java you configure a pool; in Go you spawn goroutines and let the scheduler place them.

So what *is* this goroutine that's so cheap to spawn? That's the next beat.

---

## 3. The Unit of Work: Process → Thread → Goroutine

To understand why Go feels different, line up the three units of execution.

| | Process | OS Thread | Goroutine |
|---|---|---|---|
| **Memory** | Isolated address space | Shared within process | Shared within process |
| **Created by** | OS (`fork`/`exec`) | OS (`clone`/`pthread_create`) | Go runtime |
| **Startup cost** | High (ms) | Medium (~μs, locks the kernel) | Tiny (~ns) |
| **Stack size** | MBs | ~1–8 MB fixed | **~2 KB, grows/shrinks** |
| **Communication** | IPC: pipes, sockets, shared mem | Shared memory + locks | **Channels** (or shared memory + locks) |
| **Context switch** | Expensive (kernel, TLB flush) | Expensive (kernel) | **Cheap (user-space, no kernel)** |
| **How many?** | Tens–hundreds | Hundreds–low thousands | **Hundreds of thousands–millions** |

**Processes** are fortresses: separate memory, so a crash in one can't corrupt another. The cost is that talking between them means IPC — serialize, copy across a boundary, deserialize. Safe but slow.

**Threads** live inside one process and *share its memory*. Sharing makes communication free (just touch the same variable) but dangerous (two threads touching the same variable is exactly the race condition we'll hit in beat 4). And each thread carries a multi-megabyte stack and a kernel-managed identity, so you can't have a million of them.

**Goroutines** are Go's twist. A goroutine is *not* an OS thread. It's a lightweight, runtime-managed task with a tiny growable stack. The Go runtime runs an **M:N scheduler**: it multiplexes M goroutines onto N OS threads.

```mermaid
flowchart TB
    subgraph Goroutines["Your code: thousands of goroutines (G)"]
        G1((G)) ; G2((G)) ; G3((G)) ; G4((G)) ; G5((G)) ; G6((G))
    end
    subgraph Scheduler["Go runtime scheduler (G-M-P model)"]
        P1[P: logical processor] ; P2[P: logical processor]
    end
    subgraph OS["OS threads (M), pinned to CPU cores"]
        M1[M] ; M2[M]
    end
    G1 --> P1 ; G2 --> P1 ; G3 --> P1
    G4 --> P2 ; G5 --> P2 ; G6 --> P2
    P1 --> M1 ; P2 --> M2
    M1 --> C1[Core 0] ; M2 --> C2[Core 1]
```

Spawning one is a single keyword:

```go
go doWork()        // doWork now runs concurrently; the caller does NOT wait
```

That `go` is doing an enormous amount of hidden work: allocating a tiny stack, registering the goroutine with the scheduler, and returning immediately. No thread pool to configure, no `Runnable` to wrap.

> 💡 **Tip.** Because a goroutine starts at ~2 KB, "spawn a goroutine per request" or even "per item" is a legitimate, idiomatic design in Go — not the reckless move it would be with OS threads. The mental tax of pooling mostly disappears.

> 🪤 **Trap.** Cheap to start does not mean free to *leak*. A goroutine blocked forever on a channel that never receives is a **goroutine leak** — invisible memory and scheduler pressure that grows until your service falls over. We'll fix this with `context` in beat 8. (Profile with `pprof`'s goroutine profile; a number that only ever climbs is the tell.)

> 🟦 **Java aside.** For 15 years Java had only the heavyweight model: `java.lang.Thread` ≈ OS thread, so you pooled them with `ExecutorService`. **Project Loom changed this in Java 21 with virtual threads** (`Thread.startVirtualThread(...)`) — green threads multiplexed onto carrier threads, conceptually very close to goroutines. The big remaining difference is *coordination philosophy*: Loom kept Java's lock-and-shared-state idioms, while Go pushes you toward channels. Same engine, different steering wheel.

A goroutine, like a thread, moves through states. Let's draw that machine.

---

## 4. The State Machine: Goroutine Lifecycle & the Scheduler

Every thread you've ever debugged moved through a lifecycle. In Java the states are explicit (`Thread.State`):

```mermaid
stateDiagram-v2
    [*] --> NEW: new Thread()
    NEW --> RUNNABLE: start()
    RUNNABLE --> RUNNING: scheduler picks it
    RUNNING --> RUNNABLE: time slice ends / yield
    RUNNING --> BLOCKED: waiting for a monitor lock
    RUNNING --> WAITING: wait() / join() / park()
    RUNNING --> TIMED_WAITING: sleep(t) / wait(t)
    BLOCKED --> RUNNABLE: lock acquired
    WAITING --> RUNNABLE: notify() / signal
    TIMED_WAITING --> RUNNABLE: timeout or signal
    RUNNING --> TERMINATED: run() returns
    TERMINATED --> [*]
```

The transition most people fumble in interviews is **BLOCKED vs WAITING**:

- **BLOCKED** = stuck trying to *acquire a lock* someone else holds. Involuntary. "I want in, the door is locked."
- **WAITING** = *voluntarily* parked until another thread signals you (`wait`/`notify`, `join`, `LockSupport.park`). "Wake me when you're ready."

Go doesn't expose goroutine states as an enum, but the same machine runs under the hood, with one beautiful difference. When a goroutine blocks on a channel, a mutex, a network read, or `time.Sleep`, the scheduler **parks the goroutine and hands its OS thread to another runnable goroutine.** The kernel thread never blocks; only the (free) goroutine does.

```mermaid
stateDiagram-v2
    [*] --> Runnable: go f()
    Runnable --> Running: scheduler assigns a P
    Running --> Runnable: preempted (~10ms) or runtime.Gosched()
    Running --> Waiting: blocks on channel / mutex / I/O / sleep
    Waiting --> Runnable: channel ready / lock free / I/O done
    Running --> Dead: f() returns
    Dead --> [*]
```

This is why Go can run a million goroutines: blocking is *almost free*. A goroutine waiting on a slow database doesn't tie up a precious OS thread the way a blocked Java platform thread (pre-Loom) does.

> 💡 **Tip.** When a goroutine makes a *blocking syscall* (not a runtime-managed wait — think a raw `cgo` call or certain file ops), the runtime detaches that thread (M) and spins up another so your other goroutines keep running. You get this for free; just know it's happening when you see your thread count rise under syscall-heavy load.

> 🔬 **Try it.** Set the env var `GODEBUG=schedtrace=1000` and run any concurrent program. Every second the runtime prints scheduler stats — runnable goroutines, threads, idle processors. Watching those numbers move is the closest you'll get to *seeing* the state machine breathe. (In Java, the equivalent learning move is logging `thread.getState()` at every transition, exactly as the classic exercise suggests.)

Now for the reason all of this machinery matters: the moment two of these tasks touch the same memory.

---

## 5. The Bug: Race Conditions

Here is the most expensive two-character bug in computing: `x++`.

It looks atomic. It is not. It's **read `x`, add one, write `x`** — three steps. Run two goroutines doing it concurrently and they interleave:

```mermaid
sequenceDiagram
    participant G1 as Goroutine 1
    participant M as Memory (x=0)
    participant G2 as Goroutine 2
    G1->>M: read x → 0
    G2->>M: read x → 0
    G1->>M: write x = 0+1 = 1
    G2->>M: write x = 0+1 = 1
    Note over M: Two increments happened.<br/>x should be 2. It's 1. One was lost.
```

In code:

```go
func main() {
    var counter int
    var wg sync.WaitGroup        // (we formally meet WaitGroup in beat 7)

    for i := 0; i < 1000; i++ {
        wg.Add(1)
        go func() {
            defer wg.Done()
            counter++            // ❌ DATA RACE — read-modify-write, unsynchronized
        }()
    }
    wg.Wait()
    fmt.Println(counter)         // almost never 1000
}
```

Run it a few times and you'll get 1000, then 987, then 994 — non-determinism, the hallmark of a race. And it's worse than a wrong number: under Go's memory model, a data race is **undefined behavior**. The compiler and CPU are allowed to reorder and cache, so a race can corrupt memory in ways far stranger than a lost increment.

Go ships the antidote in the toolchain — the **race detector**:

```bash
go run -race main.go     # instruments memory accesses, prints a report on any race
go test -race ./...      # run your whole test suite under the detector
```

```
==================
WARNING: DATA RACE
Write at 0x00c0000b4010 by goroutine 8:
  main.main.func1()
      main.go:12 +0x...
Previous write at 0x00c0000b4010 by goroutine 7:
  main.main.func1()
      main.go:12 +0x...
==================
```

> 💡 **Tip.** Run `-race` in CI on a representative test suite. It only catches races that *actually occur during the run*, so it's not a proof of absence — but in practice it's the single highest-ROI tool in concurrent Go. Treat any `-race` warning as a P1 bug, never a flake.

> 🪤 **Trap.** The classic loop-variable capture (pre-Go 1.22):
> ```go
> for _, v := range items {
>     go func() { process(v) }()   // ❌ pre-1.22: all goroutines share one v
> }
> ```
> Before Go 1.22 every goroutine closed over the *same* `v`, so they'd all process the last item. The fix was `v := v` inside the loop or passing `v` as an argument. **Go 1.22 changed loop semantics so each iteration gets a fresh `v`** — but if you target older versions or see this pattern in legacy code, recognize it instantly.

> 🟦 **Java aside.** Same hazard, fewer guardrails. Java has no built-in race detector in the standard JDK; you reach for external tools (ThreadSanitizer-style agents, the Java Concurrency Stress harness `jcstress`, or static analyzers). Go folding `-race` into `go test` is a genuinely better developer experience, and you should weaponize it.

We have the bug. Now the oldest fix in the book: the lock.

---

## 6. The Lock: Mutex, RWMutex, and TryLock

A **mutex** (mutual exclusion) is a turnstile: only one goroutine passes at a time, the rest queue. Wrap the read-modify-write in a lock and the race is gone.

```go
type Counter struct {
    mu    sync.Mutex
    count int
}

func (c *Counter) Inc() {
    c.mu.Lock()
    defer c.mu.Unlock()   // defer guarantees unlock even if the body panics
    c.count++             // ✅ exactly one goroutine here at a time
}
```

The classic exercise — a bank account — shows the stakes:

```go
type Account struct {
    mu      sync.Mutex
    balance int
}

func (a *Account) Withdraw(amount int) bool {
    a.mu.Lock()
    defer a.mu.Unlock()
    if a.balance >= amount {     // check
        a.balance -= amount      // and act — must be atomic together
        return true
    }
    return false
}
```

> 🔬 **Try it.** Delete the `Lock`/`Unlock` lines, start 100 goroutines each withdrawing from a balance of 100, and run under `-race`. You'll watch the balance go **negative** — two goroutines both pass the `balance >= amount` check before either subtracts. This *check-then-act* split is the canonical reason a mutex must wrap the *whole* invariant, not just the individual writes.

> 🪤 **Trap.** `sync.Mutex` is a **value**, not a pointer, and it must never be copied after first use. The moment you copy a struct that contains a mutex, you've duplicated the lock and protected nothing. **Always pass structs-with-mutexes by pointer.** `go vet` catches many of these — run it.

### Reader-Writer Lock: when reads dominate

A plain mutex serializes *everything*, even two readers who'd never conflict. When your workload is **reads ≫ writes** (config, caches, routing tables), that's wasteful. `sync.RWMutex` lets *many readers* in at once but gives writers exclusive access.

```go
type Config struct {
    mu   sync.RWMutex
    data map[string]string
}

func (c *Config) Get(key string) string {
    c.mu.RLock()              // shared lock: many readers concurrently
    defer c.mu.RUnlock()
    return c.data[key]
}

func (c *Config) Set(key, val string) {
    c.mu.Lock()               // exclusive lock: blocks all readers and writers
    defer c.mu.Unlock()
    c.data[key] = val
}
```

```mermaid
flowchart LR
    R1[Reader] -->|RLock ✅| D[(Shared Data)]
    R2[Reader] -->|RLock ✅| D
    R3[Reader] -->|RLock ✅| D
    W1[Writer] -.->|Lock — waits for readers to drain| D
    style W1 stroke:#c00,stroke-width:2px
```

> 💡 **Tip.** `RWMutex` is only a win when reads genuinely dominate *and* the critical section is non-trivial. It has more bookkeeping than a plain `Mutex`, so for short critical sections or balanced read/write ratios, a plain `Mutex` is often *faster*. Benchmark read-heavy vs write-heavy before assuming.

> 🪤 **Trap.** `RWMutex` is **not reentrant** (see beat 10's reentrancy discussion) and Go's implementation does not let a writer "upgrade" from a held read lock. Trying to `Lock()` while you hold `RLock()` deadlocks. Drop the read lock first.

### TryLock: don't wait, do something else

Since Go 1.18, `Mutex` and `RWMutex` have `TryLock()` — grab the lock *if it's free right now*, otherwise return `false` immediately instead of blocking.

```go
func (c *Cache) GetOrStale(key string) (string, bool) {
    if c.mu.TryLock() {            // got the lock without waiting
        defer c.mu.Unlock()
        v := c.refresh(key)        // do the expensive fresh work
        return v, true
    }
    // someone else is already refreshing — don't pile up, serve stale
    return c.lastKnown(key), false
}
```

This is the pattern for **hot paths where waiting is worse than staleness**: a metrics flush, a cache refresh, a best-effort log. If the lock is contended, bail and do useful work instead of queuing.

> 🪤 **Trap.** The Go team deliberately made `TryLock` ugly to discourage it. Quoting the docs: *"Note that while correct uses of TryLock do exist, they are rare."* If you find yourself reaching for it to paper over a design where the lock is held too long, fix the design instead. Legitimate uses are genuinely best-effort work.

> 🟦 **Java aside.** The mapping is clean:
> | Go | Java |
> |---|---|
> | `sync.Mutex` | `synchronized` block / `ReentrantLock` |
> | `sync.RWMutex` | `ReentrantReadWriteLock` |
> | `mu.TryLock()` | `lock.tryLock()` |
> | `defer mu.Unlock()` | `try { } finally { lock.unlock(); }` |
>
> Two real differences bite. **(1) Java's `synchronized` and `ReentrantLock` are reentrant; Go's `sync.Mutex` is not** — locking it twice on the same goroutine deadlocks (beat 10). **(2) Go's `defer` is cleaner than Java's `try/finally` boilerplate** but runs at *function* return, not block exit — so a function holding a lock across a long tail of work holds it longer than you might expect. Scope your critical sections in helper functions if that matters.

Locks work. But Go's headline idea is that you often shouldn't reach for them first. Here's the pivot.

---

## 7. The Go Pivot: Channels — Share Memory by Communicating

Everything so far — mutexes, RWMutex — is the *shared-memory* model: many goroutines touch one piece of state, and locks keep them orderly. It's the model Java taught you.

Go offers a second model, and makes it the default:

> **Don't communicate by sharing memory; instead, share memory by communicating.**

Instead of many goroutines reaching into shared state behind a lock, you give each value to *one* goroutine and pass it between goroutines through a **channel**. A channel is a typed, thread-safe pipe. Ownership of the data travels with the message, so at any instant only one goroutine "has" it — no lock needed, because there's nothing shared to race on.

```mermaid
flowchart LR
    subgraph Shared["❌ Shared Memory (locks)"]
        direction TB
        GA[Goroutine A] -->|Lock| S[(State)]
        GB[Goroutine B] -->|Lock| S
        GC[Goroutine C] -->|Lock| S
    end
    subgraph Chan["✅ Share by Communicating (channels)"]
        direction LR
        P[Goroutine A] -->|ch<- v| CH{{channel}}
        CH -->|<-ch| Q[Goroutine B]
    end
```

```go
ch := make(chan int)   // unbuffered channel of ints

go func() {
    ch <- 42           // send: BLOCKS until someone is ready to receive
}()

v := <-ch              // receive: BLOCKS until someone sends
fmt.Println(v)         // 42
```

The send and receive **rendezvous**: an unbuffered channel hands the value across only when a sender and receiver meet. That synchronization point is also a memory-model guarantee — everything goroutine A did before the send is visible to goroutine B after the receive. The channel gives you *both* communication and the happens-before edge, in one primitive.

**Buffered** channels add a queue, decoupling sender and receiver up to a capacity:

```go
ch := make(chan int, 3)   // holds up to 3 without a receiver
ch <- 1; ch <- 2; ch <- 3 // none of these block
ch <- 4                    // BLOCKS — buffer full, waits for a receive
```

```mermaid
flowchart LR
    S[Sender] -->|ch<- x| B["buffer: [1][2][3]"] -->|<-ch| R[Receiver]
    Note["Empty buffer → receiver blocks<br/>Full buffer → sender blocks"]
```

The two channel rules that prevent 90% of channel bugs:

1. **The sender closes a channel, never the receiver** — and only when no more values will be sent.
2. **`range` over a channel drains it until it's closed**, then exits the loop cleanly:

```go
func produce(ch chan<- int) {      // chan<- : send-only (compiler-enforced)
    for i := 0; i < 5; i++ {
        ch <- i
    }
    close(ch)                       // signal: no more values coming
}

func main() {
    ch := make(chan int)
    go produce(ch)
    for v := range ch {             // loops until ch is closed, then stops
        fmt.Println(v)
    }
}
```

> 💡 **Tip.** Use **directional channel types** in function signatures — `chan<- int` (send-only) and `<-chan int` (receive-only). The compiler then enforces who's allowed to send vs receive, turning a class of bugs into compile errors and documenting intent for free.

> 🪤 **Trap.** The big four channel panics/hangs:
> - **Send on a closed channel → panic.** (This is why only the sender closes.)
> - **Close a closed channel → panic.**
> - **Receive from a closed channel → returns the zero value immediately**, never blocks. Use the two-value form `v, ok := <-ch`; `ok == false` means closed-and-drained.
> - **Send/receive on a `nil` channel → blocks forever.** Occasionally useful (disable a `select` case), usually a bug.

> 🟦 **Java aside.** Java has no language-level channel. The closest is `BlockingQueue` (`ArrayBlockingQueue`, `LinkedBlockingQueue`) or, for the share-by-communicating *philosophy*, actor frameworks like Akka. But channels in Go are a **language primitive with `select` and compile-time direction checks**, not a library type — and that integration is what makes the idiom feel native rather than bolted on. Loom + structured concurrency is closing the gap, but the cultural default in Go is "channel first, lock when you must."

Channels are the *mechanism*. Now let's use them to build the classic coordination patterns — and watch how much machinery Go folds away.

---

## 8. Coordination Patterns: Producer-Consumer, Semaphore, WaitGroup, Cond

### Producer-Consumer & the Blocking Queue (for free)

In Java, Producer-Consumer is a rite of passage: a shared buffer, a lock, two condition variables (`notFull`, `notEmpty`), and careful `wait`/`notify` to block producers when full and consumers when empty. You build a `BlockingQueue` by hand to understand it, then switch to `java.util.concurrent`'s version.

In Go, **a buffered channel *is* a blocking queue.** The blocking semantics — producers block when full, consumers block when empty — are built into the channel. The entire pattern collapses to:

```go
func main() {
    jobs := make(chan int, 10)    // the blocking queue (capacity 10)
    done := make(chan struct{})

    // Consumer
    go func() {
        for job := range jobs {    // blocks when empty; exits when closed
            fmt.Println("processing", job)
        }
        close(done)
    }()

    // Producer
    for i := 0; i < 100; i++ {
        jobs <- i                  // blocks when the buffer is full
    }
    close(jobs)                    // tell the consumer we're done
    <-done                         // wait for the consumer to drain
}
```

```mermaid
sequenceDiagram
    participant P as Producer
    participant Q as chan (cap 10)
    participant C as Consumer
    P->>Q: jobs <- i (blocks if full)
    C->>Q: <-jobs (blocks if empty)
    Q-->>C: job
    Note over P,C: Backpressure is automatic.<br/>Slow consumer → full buffer → producer slows down.
```

That last note is the quiet superpower: **channels give you backpressure for free.** A slow consumer fills the buffer, which blocks the producer, which throttles the whole pipeline naturally. No manual flow control.

> 🟦 **Java aside.** This is the `BlockingQueue` + `ExecutorService` pattern, but the queue, the blocking, and the happens-before guarantees are one language primitive instead of three library pieces wired together. The Java exercise of "implement BlockingQueue with locks + two condition variables" is still worth doing once — it's exactly what's happening *inside* a Go channel.

### WaitGroup: wait for N goroutines to finish

You saw `WaitGroup` in beat 5. It's a countdown latch: add N, each goroutine calls `Done`, the main goroutine `Wait`s until the count hits zero.

```go
var wg sync.WaitGroup
for _, url := range urls {
    wg.Add(1)
    go func(u string) {
        defer wg.Done()     // decrement, even on panic
        fetch(u)
    }(url)
}
wg.Wait()                   // block until all fetches return
```

> 🪤 **Trap.** Call `wg.Add(n)` **before** launching the goroutine, never inside it — otherwise `Wait` may run before `Add` and return too early. And like `Mutex`, a `WaitGroup` must not be copied; pass it by pointer.

> 🟦 **Java aside.** This is `CountDownLatch` (one-shot) or `Phaser`. Go's `WaitGroup` is reusable once it returns to zero, closer to a `Phaser` in spirit.

### Semaphore: limit concurrency to N

A mutex says "one at a time." A **counting semaphore** says "at most N at a time" — perfect for capping concurrent DB connections, open files, or in-flight requests. Go has no semaphore type in `sync`, because **a buffered channel is one.** Each slot in the buffer is a permit.

```go
sem := make(chan struct{}, 5)   // 5 permits — at most 5 concurrent

for _, task := range tasks {
    sem <- struct{}{}            // acquire: blocks if 5 are already running
    go func(t Task) {
        defer func() { <-sem }() // release the permit
        t.Run()
    }(task)
}
```

`struct{}` is the zero-byte type — the channel carries *permission*, not data, so it costs nothing per slot.

```mermaid
flowchart LR
    T[100 tasks] --> S{{"sem: 5 permits"}}
    S --> W1[running] ; S --> W2[running] ; S --> W3[running] ; S --> W4[running] ; S --> W5[running]
    S -.->|blocked, waiting for a permit| WAIT[95 queued]
```

> 🔬 **Try it.** Launch 100 goroutines through a semaphore of size 5, and have each one increment a live counter on entry and decrement on exit, printing the max seen. **The number never exceeds 5.** Seeing that ceiling hold under a flood is the moment counting semaphores click.

> 💡 **Tip.** For a battle-tested, weighted version (acquire N permits at once — e.g. a big request costs 3 slots), use `golang.org/x/sync/semaphore`. It also supports `context` cancellation while waiting for a permit, which the raw-channel version doesn't.

> 🟦 **Java aside.** This is literally `java.util.concurrent.Semaphore(5)` with `acquire()`/`release()`. Go expresses the same idea with a primitive you already have, which is the recurring theme: fewer types, more composition.

### Condition Variables: the "wake me when ready" primitive

Sometimes you genuinely need the classic monitor pattern: a goroutine waits for a *condition* on shared state, and another goroutine signals when it changes. That's `sync.Cond`.

```go
type Queue struct {
    mu    sync.Mutex
    cond  *sync.Cond
    items []int
}

func NewQueue() *Queue {
    q := &Queue{}
    q.cond = sync.NewCond(&q.mu)   // a Cond is tied to a Locker
    return q
}

func (q *Queue) Put(x int) {
    q.mu.Lock()
    q.items = append(q.items, x)
    q.cond.Signal()                // wake ONE waiter
    q.mu.Unlock()
}

func (q *Queue) Get() int {
    q.mu.Lock()
    defer q.mu.Unlock()
    for len(q.items) == 0 {        // ALWAYS wait in a loop, never an if
        q.cond.Wait()              // atomically unlocks, sleeps, re-locks on wake
    }
    x := q.items[0]
    q.items = q.items[1:]
    return x
}
```

> 🪤 **Trap.** **Always re-check the condition in a `for` loop, not an `if`.** `Wait` can return *spuriously*, and even on a real signal another goroutine may have grabbed the item first. The `for len(q.items) == 0` loop is non-negotiable — this is the single most common condition-variable bug in any language.

> 💡 **Tip.** `Signal()` wakes one waiter; `Broadcast()` wakes all. Use `Broadcast` when the state change could satisfy multiple waiters (e.g. "the cache is now loaded"); use `Signal` when exactly one can proceed (e.g. "one item was added").

> 💡 **Tip — the Go reality.** In idiomatic Go, you rarely write `sync.Cond`. The `Queue` above *is just a channel*. Reach for `sync.Cond` only when channels genuinely don't fit — typically when many goroutines must wait on a complex predicate over shared state that a single channel can't express. Recognize it, know it maps to Java's `wait`/`notify`, then prefer a channel.

> 🟦 **Java aside.** `sync.Cond` ↔ `Object.wait()/notify()/notifyAll()` (with intrinsic locks) or `Condition.await()/signal()/signalAll()` (with `ReentrantLock`). The semantics — release the lock, sleep, reacquire on wake, re-check in a loop — are identical. The difference is that Go nudges you to not need it.

The **signaling pattern** the raw material calls out is exactly this family: a producer does work and signals a consumer, via channel (idiomatic) or `Cond` (when channels don't fit). It's the heartbeat of every queue, pool, and pipeline you'll build.

We can coordinate goroutines now. Next: how do we *stop* them, time them out, and pool them?

---

## 9. Orchestration: select, context, and Worker Pools

### select: wait on many channels at once

`select` is `switch` for channels. It blocks until *one* of its cases can proceed; if several are ready, it picks one at random (fairness). It's how a goroutine juggles multiple streams, timeouts, and cancellation.

```go
select {
case msg := <-ch1:
    handle(msg)
case ch2 <- value:           // a send can be a case too
    sent()
case <-time.After(2 * time.Second):
    fmt.Println("timeout!")  // nothing happened in 2s
default:
    fmt.Println("nothing ready right now")  // makes select non-blocking
}
```

> 💡 **Tip.** `time.After` inside `select` is the idiomatic timeout. But in a *hot loop*, `time.After` allocates a timer each iteration that isn't GC'd until it fires — use a reusable `time.NewTimer` and `Reset` it, or you'll leak timers under load.

### context: the cancellation backbone

A goroutine you can't stop is a goroutine that leaks. `context.Context` is Go's standard way to propagate **cancellation, deadlines, and request-scoped values** down a call tree. It's the answer to beat 3's goroutine-leak trap.

```go
func worker(ctx context.Context, jobs <-chan int) {
    for {
        select {
        case <-ctx.Done():           // cancelled or timed out → leave cleanly
            fmt.Println("stopping:", ctx.Err())
            return
        case job := <-jobs:
            process(job)
        }
    }
}

func main() {
    ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
    defer cancel()                   // ALWAYS call cancel to release resources

    jobs := make(chan int)
    go worker(ctx, jobs)
    // ... when ctx hits 5s (or you call cancel()), worker returns and is reclaimed
}
```

```mermaid
flowchart TD
    Root[context.Background] --> A[WithTimeout 5s]
    A --> B[WithCancel]
    A --> C[WithCancel]
    B --> D[goroutine]
    B --> E[goroutine]
    C --> F[goroutine]
    Cancel["cancel() or timeout fires"] -.->|ctx.Done closes| D & E & F
    style Cancel stroke:#c00,stroke-width:2px
```

Cancellation **propagates down the tree**: cancel a parent and every descendant's `Done()` channel closes. This is how you tear down an entire request's worth of goroutines when the client disconnects.

> 🪤 **Trap.** **Always `defer cancel()`** even when you use `WithTimeout` — not doing so leaks the context's internal timer and goroutine until the timeout fires. `go vet` flags the missing cancel. And pass `ctx` as the *first* parameter, never store it in a struct; that's the established convention the whole ecosystem relies on.

> 🟦 **Java aside.** The closest analog is `Future.cancel(true)` setting the interrupt flag, plus checking `Thread.interrupted()` in your loop — but Go's `context` is far more disciplined: it propagates *automatically* through the call tree and carries deadlines. Java 21's structured concurrency (`StructuredTaskScope`) finally brings something comparable, with the same goal of "cancel the parent, the children stop."

### Worker Pool: the thread pool, channel-style

The raw material's "thread pool" is, in Go, the **worker pool**: a fixed number of long-lived goroutines pulling from a shared jobs channel. You reuse goroutines and *cap concurrency* — same wins as a Java `ExecutorService`, built from channels.

```go
func workerPool(numWorkers int, jobs <-chan int, results chan<- int) {
    var wg sync.WaitGroup
    for w := 0; w < numWorkers; w++ {
        wg.Add(1)
        go func(id int) {
            defer wg.Done()
            for job := range jobs {       // each worker drains the same queue
                results <- job * job       // do work, push result
            }
        }(w)
    }
    go func() {
        wg.Wait()
        close(results)                     // close results once all workers exit
    }()
}

func main() {
    jobs := make(chan int, 100)
    results := make(chan int, 100)
    workerPool(4, jobs, results)           // exactly 4 goroutines do the work

    for i := 1; i <= 20; i++ { jobs <- i }
    close(jobs)

    for r := range results { fmt.Println(r) }
}
```

```mermaid
flowchart LR
    JQ[jobs channel] --> W1[worker 1] & W2[worker 2] & W3[worker 3] & W4[worker 4]
    W1 & W2 & W3 & W4 --> RQ[results channel]
```

> 💡 **Tip — do you even need a pool?** Because goroutines are ~2 KB, "one goroutine per job" is often fine and simpler. Reach for a *bounded* worker pool when (a) the work is unbounded and you must cap resource use (DB connections, memory, downstream rate limits), or (b) you're protecting a downstream service from a thundering herd. The pool is about *control*, not about avoiding goroutine creation cost — which is the opposite of why you pool in Java.

> 🟦 **Java aside.** `ExecutorService pool = Executors.newFixedThreadPool(4)` then `pool.submit(task)`. The motivations diverge: in Java you pool because threads are *expensive to create*. In Go goroutines are cheap to create, so you pool to *bound concurrency*. Same code shape, different reason — and getting that "why" right separates senior from staff.

So far every safety mechanism has been a lock or a channel. Can we go faster — no blocking at all? Enter atomics.

---

## 10. Going Lock-Free: CAS and Atomics

A lock makes goroutines *wait*. For the simplest shared state — a counter, a flag, a pointer swap — there's a faster path that never blocks: **atomic operations**, built on a single CPU instruction called **Compare-And-Swap (CAS)**.

CAS says: *"If this memory still holds the value X, set it to Y — all in one indivisible step. Tell me whether it worked."* If another goroutine changed it first, CAS fails and you retry.

```mermaid
flowchart TD
    A[read current value: old] --> B[compute new = old + 1]
    B --> C{CAS: is memory still == old?}
    C -->|yes| D[swap to new — success ✅]
    C -->|no, someone else changed it| A
    style D stroke:#0a0,stroke-width:2px
```

A lock-free counter, the loop that underpins every lock-free data structure:

```go
type Counter struct {
    val int64
}

func (c *Counter) Inc() {
    for {
        old := atomic.LoadInt64(&c.val)
        if atomic.CompareAndSwapInt64(&c.val, old, old+1) {
            return                  // won the race, done
        }
        // lost — another goroutine moved val; loop and retry with fresh old
    }
}
```

For plain counters and flags you don't even write the loop — the typed helpers do it for you, and Go 1.19+ gives you ergonomic atomic *types*:

```go
var counter atomic.Int64          // Go 1.19+: typed, can't forget to use atomics
counter.Add(1)                    // atomic increment, no loop, no lock
v := counter.Load()

var ready atomic.Bool
ready.Store(true)
if ready.Load() { /* ... */ }
```

```go
// The older free-function style (still everywhere in real code):
atomic.AddInt64(&n, 1)
atomic.LoadInt64(&n)
atomic.CompareAndSwapInt64(&n, old, new)
```

> 💡 **Tip.** For a hot counter, `atomic.Int64.Add(1)` can be several times faster than a `Mutex`-guarded `++` because it never parks a goroutine or makes a syscall. **But atomics protect exactly one word.** The instant your invariant spans two fields ("balance *and* transaction log"), atomics can't help — you need a mutex. The decision rule: *single value → atomic; multi-field invariant → lock.*

> 🪤 **Trap.** CAS loops are vulnerable to the **ABA problem**: value goes A → B → A, your CAS sees "still A" and succeeds, missing that it churned. For counters this is harmless; for pointer-swapping structures (lock-free stacks/queues) it's a real correctness bug, usually solved with version tags or `atomic.Pointer` + careful design. Know the name so you recognize it in review.

> 🪤 **Trap.** Don't mix atomic and non-atomic access to the same variable. If one goroutine does `atomic.AddInt64(&x, 1)` and another does a plain `x = 5`, you still have a data race — the race detector will (rightly) scream.

> 🟦 **Java aside.** This is `AtomicInteger` / `AtomicLong` / `AtomicReference`, and under the hood JVM `Atomic*` types use the same CPU CAS via `compareAndSet`. `atomic.Int64.Add(1)` ↔ `atomicLong.incrementAndGet()`. Java's `LongAdder` is the high-contention optimization (striped counters) — Go has no stdlib equivalent, so under extreme contention you'd shard manually (which is exactly beat 11's coarse-vs-fine theme). The CAS-loop exercise — "implement a lock-free counter" — is identical in both languages and worth doing once in each.

We now have locks, channels, and lock-free atomics. Time to study how concurrency *breaks*, so you can recognize the failure before it ships.

---

## 11. When It All Goes Wrong: Deadlock, Livelock & Contention

### Deadlock: everyone waits, no one moves

Two goroutines, two locks, acquired in opposite order:

```go
var muA, muB sync.Mutex

// Goroutine 1
muA.Lock()
muB.Lock()   // waits for muB...

// Goroutine 2 (concurrently)
muB.Lock()
muA.Lock()   // waits for muA... ⛔ permanent stall
```

```mermaid
flowchart LR
    G1[Goroutine 1] -->|holds| A[Lock A]
    G1 -.->|wants| B[Lock B]
    G2[Goroutine 2] -->|holds| B
    G2 -.->|wants| A
    style A stroke:#c00 ; style B stroke:#c00
```

A deadlock needs all **four Coffman conditions** at once — and you break a deadlock by **denying any one** of them:

| Coffman condition | What it means | How to break it |
|---|---|---|
| **Mutual exclusion** | Resource held by one at a time | Use lock-free/atomic where possible |
| **Hold and wait** | Hold one lock while requesting another | Acquire all locks at once, or none |
| **No preemption** | Can't force-release a held lock | Use `TryLock` with backoff |
| **Circular wait** | Cycle in the wait-for graph | **Global lock ordering** ← the usual fix |

The pragmatic fix, 95% of the time, is **lock ordering**: every goroutine acquires locks in the same global order (e.g. always lower account ID first). No cycle → no deadlock.

```go
func transfer(from, to *Account, amount int) {
    first, second := from, to
    if from.id > to.id {              // canonical order kills circular wait
        first, second = to, from
    }
    first.mu.Lock();  defer first.mu.Unlock()
    second.mu.Lock(); defer second.mu.Unlock()
    // ... move money
}
```

> 💡 **Tip — Go has a built-in deadlock detector.** If *every* goroutine is blocked (no goroutine can make progress), the runtime panics with `fatal error: all goroutines are asleep - deadlock!`. It's saved me countless times in tests. **Caveat:** it only fires on *total* deadlock. A *partial* deadlock — two goroutines stuck while others run — won't trip it. For that, grab a goroutine dump: `SIGQUIT` (Ctrl-\\) or the `pprof` goroutine profile shows you exactly which goroutines are stuck and where.

> 🟦 **Java aside.** Java has **no** built-in total-deadlock detector that panics — your threads just hang. You diagnose with `jstack` / thread dumps (which *can* detect cyclic monitor deadlocks and print them) or JMX `ThreadMXBean.findDeadlockedThreads()`. Go's automatic fatal-error on total deadlock is a real ergonomic edge for tests. The dining-philosophers exercise and lock-ordering fix are identical across both.

### Livelock: everyone moves, no one progresses

Deadlock is a frozen stall. **Livelock** is the opposite failure: goroutines stay *active*, reacting to each other, but make no real progress — like two people in a hallway who keep mirror-stepping aside, forever. The classic trigger is naïve retry: both detect a conflict, both back off the same amount, both retry simultaneously, collide again.

```go
// ❌ Livelock-prone: fixed/identical backoff means they keep colliding
for !tryAcquire() {
    time.Sleep(10 * time.Millisecond)   // everyone waits the same → re-collide
}

// ✅ Exponential backoff with jitter breaks the lockstep
backoff := time.Millisecond
for !tryAcquire() {
    jitter := time.Duration(rand.Int63n(int64(backoff)))
    time.Sleep(backoff + jitter)        // randomized → desynchronizes retries
    if backoff < time.Second {
        backoff *= 2
    }
}
```

> 💡 **Tip.** The fix for livelock is almost always **randomized exponential backoff**: grow the wait, and add jitter so contenders desynchronize. This is the same algorithm behind TCP retransmission and AWS SDK retries — the jitter is what stops the herd from re-colliding in lockstep.

### Coarse vs Fine-Grained Locking: the contention dial

Even without deadlock, a lock can *kill throughput*. One big lock around an entire map (**coarse-grained**) is dead simple and correct — but every goroutine serializes through it, so under high contention your "concurrent" map runs single-file.

```go
// Coarse: one lock, simple, but a bottleneck under load
type SafeMap struct {
    mu sync.RWMutex
    m  map[string]int
}
```

**Fine-grained** locking shards the data so unrelated keys use different locks — more parallelism, at the cost of complexity and deadlock risk:

```go
// Fine-grained: N shards, N locks → ~N× the concurrent throughput
type ShardedMap struct {
    shards [16]struct {
        mu sync.RWMutex
        m  map[string]int
    }
}

func (s *ShardedMap) shard(key string) *struct {
    mu sync.RWMutex
    m  map[string]int
} {
    h := fnv32(key)
    return &s.shards[h%16]
}
```

```mermaid
flowchart TB
    subgraph Coarse["Coarse — 1 lock"]
        L0[🔒 one lock] --> Mall[(whole map)]
        Note0["all goroutines queue here"]
    end
    subgraph Fine["Fine-grained — 16 shards"]
        L1[🔒] --> S1[(shard 0)]
        L2[🔒] --> S2[(shard 1)]
        L3[🔒] --> S3[(...)]
        L4[🔒] --> S4[(shard 15)]
        Note1["unrelated keys never contend"]
    end
```

> 🔬 **Try it.** Benchmark both under high contention (many goroutines, random keys). The sharded version pulls ahead as cores and contention rise. But measure — if contention is low, the coarse lock can *win* on simplicity and cache locality. **Don't shard on a hunch; shard on a benchmark.**

> 💡 **Tip.** Before hand-rolling a sharded map, check `sync.Map`. It's optimized for two specific cases — (1) write-once-read-many, and (2) disjoint key sets per goroutine. For general read-write workloads, a plain `map` + `RWMutex` (or a sharded one) usually beats it. Right tool, measured choice.

> 🟦 **Java aside.** Java *gives* you the fine-grained map: `ConcurrentHashMap` does lock striping (historically segment locks, now per-bin CAS + synchronized) internally, so you rarely shard by hand. Go's stdlib gives you the coarse primitive (`map` + `RWMutex`) and `sync.Map` for niche cases, leaving general sharding to you. This is Go's recurring trade: fewer batteries included, more explicit control.

Now let's assemble these pieces into the data structure every backend has.

---

## 12. Putting It Together: A Thread-Safe LRU Cache

A cache is where every concept in this tutorial meets: shared state, read-heavy access, mutation under eviction, and the cost of getting synchronization wrong. Let's build a thread-safe LRU step by step.

The single-threaded LRU is a `map` + doubly-linked list: the map gives O(1) lookup, the list tracks recency (move-to-front on access, evict from the back). The instant two goroutines touch it concurrently, `Get` (which *mutates* recency order) and `Put` (which mutates the map *and* the list *and* may evict) race catastrophically.

```go
type entry struct {
    key   string
    value int
}

type LRU struct {
    mu       sync.Mutex                    // guards EVERYTHING below
    capacity int
    ll       *list.List                    // front = most recently used
    items    map[string]*list.Element
}

func NewLRU(capacity int) *LRU {
    return &LRU{
        capacity: capacity,
        ll:       list.New(),
        items:    make(map[string]*list.Element),
    }
}

func (c *LRU) Get(key string) (int, bool) {
    c.mu.Lock()
    defer c.mu.Unlock()
    if el, ok := c.items[key]; ok {
        c.ll.MoveToFront(el)               // ← a READ that MUTATES recency order
        return el.Value.(*entry).value, true
    }
    return 0, false
}

func (c *LRU) Put(key string, value int) {
    c.mu.Lock()
    defer c.mu.Unlock()

    if el, ok := c.items[key]; ok {        // update existing
        c.ll.MoveToFront(el)
        el.Value.(*entry).value = value
        return
    }

    el := c.ll.PushFront(&entry{key, value})   // insert new
    c.items[key] = el

    if c.ll.Len() > c.capacity {           // evict least-recently-used
        oldest := c.ll.Back()
        if oldest != nil {
            c.ll.Remove(oldest)
            delete(c.items, oldest.Value.(*entry).key)
        }
    }
}
```

The decisions that make this *staff-level*, not just *working*:

1. **Why `Mutex`, not `RWMutex`?** Because `Get` *mutates* — `MoveToFront` reorders the list. A "read" that writes can't share an `RLock`. If you split reads from recency-tracking (e.g. approximate LRU, or sampled eviction), you can introduce an `RWMutex`, but the obvious design here is a plain `Mutex`. **Recognizing that `Get` is secretly a writer is the whole insight.**
2. **One coarse lock first.** Get it correct, benchmark it, *then* shard by key (beat 11) only if profiling shows the lock is the bottleneck. Premature sharding is how you ship deadlocks.
3. **`defer Unlock` everywhere.** Eviction has multiple return paths and pointer juggling; `defer` guarantees the unlock even if something panics mid-mutation.

> 🔬 **Try it.** Hammer this with 100 goroutines doing mixed `Get`/`Put` under `-race`, then **delete the `mu.Lock()` lines** and rerun. The detector lights up instantly, and on a real run you'll see map corruption (`fatal error: concurrent map writes` — Go's runtime actively panics on racy native-map access) or a mangled list. *Then* put the lock back and watch it go quiet. That before/after is the entire tutorial in one experiment.

> 💡 **Tip — caching's hardest problem is invalidation.** Add TTL expiry and you now have a background goroutine evicting entries *while* readers read — coordinate it with the same lock (or a `context` to stop it on shutdown). The synchronization you just learned is the easy 80%; correct *invalidation* under concurrency is the hard 20% that separates a cache that works in tests from one that works in production.

> 🟦 **Java aside.** You'd reach for `LinkedHashMap` with `accessOrder=true` wrapped in `Collections.synchronizedMap`, or skip straight to **Caffeine** / Guava's `Cache`, which give you concurrent LRU, TTL, and size eviction out of the box. Go's stdlib gives you `container/list` + `map` + `sync.Mutex` and expects you to assemble it — or pull a library like `hashicorp/golang-lru`. Once again: Java hands you the appliance; Go hands you the parts and a clear bench to build on.

---

## 13. The Mental Model, in One Screen

Hold these and you can reason about almost any concurrent Go code you'll read:

1. **Concurrency is structure; parallelism is execution.** You write goroutines; `GOMAXPROCS` decides how many run at the same instant.
2. **Goroutines are cheap** (~2 KB, user-space scheduled). Spawn freely; just don't *leak* them — give every goroutine a way to exit (`context`, closed channel).
3. **A data race is undefined behavior, not a wrong number.** Run `go test -race` in CI and treat any warning as a P1.
4. **Default to channels** ("share memory by communicating"); reach for `Mutex`/`atomic` when shared mutable state is genuinely simpler.
5. **Pick the lightest primitive that fits the invariant:** single word → `atomic`; one critical section → `Mutex`; reads ≫ writes → `RWMutex`; bounded concurrency → buffered-channel semaphore or worker pool; "wake me" → channel (rarely `Cond`).
6. **Go's `Mutex` is not reentrant** — locking it twice on one goroutine deadlocks. (Java's `synchronized`/`ReentrantLock` are reentrant; this is the #1 cross-language surprise.)
7. **Break deadlocks with global lock ordering; break livelocks with randomized exponential backoff.** Go's runtime panics on *total* deadlock — lean on it in tests.
8. **Measure, don't assume.** Coarse vs fine locking, `Mutex` vs `RWMutex`, atomic vs lock, pool vs goroutine-per-task — every one of these is a benchmark, not a belief.

### Go ↔ Java quick map

| Concept | Go | Java |
|---|---|---|
| Lightweight task | goroutine (`go f()`) | virtual thread (Java 21+) / `Runnable` in a pool |
| Wait for N tasks | `sync.WaitGroup` | `CountDownLatch` / `Phaser` |
| Mutual exclusion | `sync.Mutex` (non-reentrant) | `synchronized` / `ReentrantLock` (reentrant) |
| Reader-writer lock | `sync.RWMutex` | `ReentrantReadWriteLock` |
| Try without blocking | `mu.TryLock()` | `lock.tryLock()` |
| Counting semaphore | buffered channel / `x/sync/semaphore` | `java.util.concurrent.Semaphore` |
| Condition variable | `sync.Cond` (rare; prefer channels) | `Object.wait/notify`, `Condition` |
| Blocking queue | buffered channel (built-in) | `BlockingQueue` |
| Thread/worker pool | goroutines + channel | `ExecutorService` |
| Lock-free counter | `atomic.Int64` (CAS) | `AtomicLong` / `LongAdder` |
| Cancellation | `context.Context` | interrupt flag / `StructuredTaskScope` |
| Concurrent map | `map`+`RWMutex` / `sync.Map` / sharded | `ConcurrentHashMap` |
| Race detection | `go test -race` (built-in) | external (`jcstress`, agents) |

---

## Appendix: Tooling & Reading List, In Order

- **`go test -race ./...`** — make it a CI gate. The highest-ROI tool in concurrent Go.
- **`GODEBUG=schedtrace=1000`** — watch the scheduler breathe.
- **`go vet`** — catches copied mutexes, lost `cancel()`, and other concurrency footguns at compile-ish time.
- **`net/http/pprof` goroutine profile** — your goroutine-leak and partial-deadlock detector; a count that only climbs is the tell.
- **"Effective Go" → Concurrency** and **"The Go Memory Model"** (golang.org) — read the memory model once you've shipped concurrent code for a week; it then explains itself.
- **Rob Pike, "Concurrency Is Not Parallelism"** (talk) — the 30 minutes that anchor beat 1.
- **`golang.org/x/sync`** — `errgroup` (WaitGroup + error propagation + context cancel — you'll use this constantly), `semaphore`, `singleflight` (dedupe concurrent identical calls — a cache-stampede killer).
