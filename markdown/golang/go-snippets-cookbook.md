# Go Snippets Cookbook: Production & Interview

> Thesis: A growing collection of Go snippets I've reached for in real services — each one is self-contained enough to lift-and-shift into a codebase, and each doubles as a clean whiteboard answer. Lean format: **runnable code → production notes → one-line interview tip.**

Markers used throughout:

- **💡 Tip** — makes it cleaner or faster.
- **🪤 Trap** — what bites you in code review or at 3 a.m.
- **🔬 Try it** — a quick experiment to run yourself.

Sections are added incrementally. Current contents:

1. [Streaming & I/O](#1-streaming--io) ✅
2. [Concurrency control](#2-concurrency-control) ✅
3. [Resilience & time](#3-resilience--time) ✅
4. HTTP service plumbing *(planned)*
5. Data & lifecycle *(planned)*
6. Observability & ops *(planned)*

---

## 1. Streaming & I/O

The unifying rule: **never load the whole thing into memory.** Hold a reader, pull a bounded window at a time, process, discard. The snippets below are the four shapes this takes in practice.

### 1.1 Read a large stream line-by-line

The canonical "process a huge file/output without OOMing" pattern.

```go
import (
	"bufio"
	"io"
)

// processLines streams r one line at a time. Memory stays O(longest line),
// not O(file size) — safe for multi-GB inputs.
func processLines(r io.Reader, handle func(line []byte) error) error {
	sc := bufio.NewScanner(r)

	// Default token limit is 64 KB; a single long line past that returns
	// bufio.ErrTooLong. Raise the cap explicitly.
	const maxLine = 1 << 20 // 1 MB
	sc.Buffer(make([]byte, 0, 64*1024), maxLine)

	for sc.Scan() {
		// sc.Bytes() points into the scanner's reusable buffer — valid only
		// until the next Scan(). Copy (or use sc.Text()) if you retain it.
		if err := handle(sc.Bytes()); err != nil {
			return err
		}
	}
	return sc.Err() // nil at clean EOF
}
```

When lines can be arbitrarily large (you don't want to pick a cap), use `bufio.Reader.ReadString` instead — it grows as needed:

```go
func processLinesUnbounded(r io.Reader, handle func(line string) error) error {
	br := bufio.NewReader(r)
	for {
		line, err := br.ReadString('\n') // includes the trailing '\n'
		if len(line) > 0 {
			if herr := handle(line); herr != nil {
				return herr
			}
		}
		if err != nil {
			if err == io.EOF {
				return nil // last line may have no '\n' — already handled above
			}
			return err
		}
	}
}
```

**Production notes**
- 🪤 The 64 KB default `Scanner` limit is the #1 surprise — JSON-per-line logs and CSV blobs blow past it. Either `sc.Buffer(...)` or switch to `ReadString`.
- 🪤 `sc.Bytes()` is aliased into the scanner's buffer. Appending it to a slice you keep gives you a slice of garbage. `append([]byte(nil), sc.Bytes()...)` or `sc.Text()` to copy.
- 💡 Wrap the source in `bufio.NewReaderSize` only if the underlying reader is unbuffered and you read tiny chunks; `Scanner` already buffers.

> **Interview tip:** Lead with "stream it, don't slurp it" and name the 64 KB `Scanner.Buffer` trap unprompted — that's the senior signal.

### 1.2 Stream a subprocess's stdout live

Process each line as the child emits it (log tailing, `ffmpeg`/`rsync` progress, any long-running CLI) — not after it exits.

```go
import (
	"bufio"
	"context"
	"os"
	"os/exec"
)

func streamCommand(ctx context.Context, name string, args ...string) error {
	cmd := exec.CommandContext(ctx, name, args...) // ctx cancel kills the process
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	cmd.Stderr = os.Stderr

	if err := cmd.Start(); err != nil {
		return err
	}

	sc := bufio.NewScanner(stdout)
	for sc.Scan() {
		line := sc.Text()
		_ = line // handle each line as it arrives
	}
	if err := sc.Err(); err != nil {
		return err
	}

	return cmd.Wait() // call AFTER fully draining the pipe
}
```

**Production notes**
- 🪤 Order matters: `Start` → read the pipe to EOF → `Wait`. Calling `Wait` before draining can deadlock (the pipe's OS buffer fills, the child blocks on write).
- 🪤 Don't both set `cmd.Stdout` and call `StdoutPipe()` — they conflict. Pick one.
- 💡 `exec.CommandContext` ties the process lifetime to `ctx`; cancellation sends SIGKILL. For graceful SIGTERM, set `cmd.Cancel` (Go 1.20+).
- 💡 To merge stderr into the same stream, use `cmd.StderrPipe()` and read both with goroutines, or set `cmd.Stderr = cmd.Stdout`-style via `CombinedOutput` (non-streaming) — but combined streaming needs two readers.

> **Interview tip:** The deadlock answer — "drain the pipe before `Wait`" — is the thing they're probing for.

### 1.3 Stream an HTTP response body

Download/process gigabytes without buffering the whole body. `resp.Body` is just an `io.Reader`, so everything above composes.

```go
import (
	"context"
	"fmt"
	"io"
	"net/http"
	"os"
)

// streamToFile downloads url straight to disk with constant memory.
func streamToFile(ctx context.Context, url, dst string) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return err
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("unexpected status: %s", resp.Status)
	}

	f, err := os.Create(dst)
	if err != nil {
		return err
	}
	defer f.Close()

	_, err = io.Copy(f, resp.Body) // streams in 32 KB chunks, O(1) memory
	return err
}
```

To process line-by-line instead of writing to disk, just hand `resp.Body` to `processLines` from §1.1.

**Production notes**
- 🪤 Always `defer resp.Body.Close()` even on non-2xx — otherwise the connection can't be reused and you leak sockets.
- 🪤 To enable HTTP keep-alive reuse you must read the body to EOF *and* close it. `io.Copy(io.Discard, resp.Body)` before `Close()` if you're bailing early.
- 💡 In prod, don't use `http.DefaultClient` (no timeout). Use a shared client with a tuned `Transport` and a per-request `ctx` deadline. *(That snippet lands in §4.)*

> **Interview tip:** Say `resp.Body` is an `io.Reader`, so streaming downloads, line scanning, and gzip decoding (`gzip.NewReader(resp.Body)`) all compose the same way.

### 1.4 Pipeline: reader → bounded worker pool → results

When per-line work is expensive (parse + DB write + API call), one goroutine can't keep up. Fan the stream out to N workers, with a buffered channel providing **backpressure** and `errgroup` giving fail-fast cancellation.

```go
import (
	"bufio"
	"context"
	"io"

	"golang.org/x/sync/errgroup"
)

// processStream reads r line-by-line and runs work() across `workers`
// goroutines. First error cancels ctx, which stops the producer and peers.
func processStream(
	ctx context.Context,
	r io.Reader,
	workers int,
	work func(ctx context.Context, line string) error,
) error {
	g, ctx := errgroup.WithContext(ctx)
	lines := make(chan string, workers) // buffer == backpressure window

	// Producer: read lines, push downstream. Closes channel when done.
	g.Go(func() error {
		defer close(lines)
		sc := bufio.NewScanner(r)
		sc.Buffer(make([]byte, 0, 64*1024), 1<<20)
		for sc.Scan() {
			select {
			case lines <- sc.Text():
			case <-ctx.Done(): // a worker failed; stop reading
				return ctx.Err()
			}
		}
		return sc.Err()
	})

	// Consumers: N workers draining the channel.
	for i := 0; i < workers; i++ {
		g.Go(func() error {
			for line := range lines {
				if err := work(ctx, line); err != nil {
					return err // errgroup cancels ctx for everyone
				}
			}
			return nil
		})
	}

	return g.Wait() // returns the first non-nil error, or nil
}
```

**Production notes**
- 💡 The channel buffer size is your backpressure knob: a slow producer naturally throttles fast workers and vice versa — no manual rate limiting needed.
- 🪤 Only the producer closes `lines`, and only after the read loop ends. Closing from a worker, or closing twice, panics.
- 🪤 The producer's `select` on `ctx.Done()` is what prevents a goroutine leak when a worker errors — without it the producer blocks forever on a full channel.
- 💡 Output ordering is *not* preserved (workers finish out of order). If you need ordered results, tag each line with an index and reassemble, or use a single ordered writer.
- 💡 `workers = runtime.NumCPU()` for CPU-bound work; go much higher (50–500) for I/O-bound work that mostly waits.

> **Interview tip:** Name the two things that make this safe — *single closer* for the channel and *`ctx.Done()` in the producer's send* — and you've shown you know where pipelines leak.

---

## 2. Concurrency control

The unifying rule: **bound it and cancel it.** Unbounded goroutines exhaust memory and downstream quotas; goroutines with no cancellation path leak. Every snippet below caps fan-out and propagates a `ctx`.

### 2.1 `errgroup` fan-out with results

Launch one goroutine per item, collect ordered results, fail fast on the first error (which cancels the rest).

```go
import (
	"context"
	"fmt"

	"golang.org/x/sync/errgroup"
)

func fetchAll(
	ctx context.Context,
	urls []string,
	fetch func(ctx context.Context, url string) (string, error),
) ([]string, error) {
	results := make([]string, len(urls)) // pre-sized: each goroutine owns one index
	g, ctx := errgroup.WithContext(ctx)

	for i, url := range urls {
		g.Go(func() error {
			res, err := fetch(ctx, url)
			if err != nil {
				return fmt.Errorf("fetch %s: %w", url, err) // cancels ctx for peers
			}
			results[i] = res
			return nil
		})
	}

	if err := g.Wait(); err != nil {
		return nil, err
	}
	return results, nil
}
```

**Production notes**
- 💡 Writing to **distinct indices** of a pre-sized slice is race-free — no mutex needed. Don't `append` to a shared slice from goroutines; that races.
- 🪤 Go ≤ 1.21: add `i, url := i, url` inside the loop — the loop variable was shared. Go 1.22+ scopes it per-iteration, so the capture above is safe as written.
- 🪤 `g.Wait()` returns only the *first* error; later failures are dropped. Wrap with `%w` so the caller can `errors.Is`/`As`.

> **Interview tip:** "Pre-size the results slice and let each goroutine own its index" is the lock-free answer they want — beats a mutex-guarded map.

### 2.2 Bounded concurrency (run N-at-a-time)

Same fan-out, but cap how many run simultaneously — protects downstream services and your own memory.

```go
func mapBounded(
	ctx context.Context,
	items []string,
	limit int,
	work func(ctx context.Context, item string) error,
) error {
	g, ctx := errgroup.WithContext(ctx)
	g.SetLimit(limit) // at most `limit` goroutines active; Go() blocks past that

	for _, item := range items {
		g.Go(func() error {
			return work(ctx, item)
		})
	}
	return g.Wait()
}
```

Dependency-free version with a buffered channel as a counting semaphore:

```go
import "sync"

func mapBoundedChan(items []string, limit int, work func(item string)) {
	sem := make(chan struct{}, limit) // capacity == max concurrency
	var wg sync.WaitGroup

	for _, item := range items {
		sem <- struct{}{} // acquire — blocks once `limit` are in flight
		wg.Add(1)
		go func() {
			defer wg.Done()
			defer func() { <-sem }() // release
			work(item)
		}()
	}
	wg.Wait()
}
```

**Production notes**
- 💡 `g.SetLimit(n)` makes `g.Go` **block** until a slot frees — built-in backpressure. Use `g.TryGo` if you'd rather skip than wait.
- 💡 Set the limit, not goroutine count, off the bottleneck: DB max connections, API rate limit, or `runtime.NumCPU()` for CPU-bound work.
- 🪤 `SetLimit` must be called before any `Go`, and not while goroutines are active.

> **Interview tip:** "A buffered channel *is* a counting semaphore — capacity equals max concurrency." Drawing that equivalence scores points.

### 2.3 Worker pool with graceful drain

A long-lived pool fed by a jobs channel. Closing the channel signals shutdown; workers finish everything queued, *then* exit — no work dropped.

```go
import "sync"

type Job struct {
	ID   int
	Data string
}
type Result struct {
	ID  int
	Out string
}

// runPool starts `workers` goroutines draining jobs into results.
// Close `jobs` to shut down gracefully; results closes once drained.
func runPool(jobs <-chan Job, workers int, process func(Job) Result) <-chan Result {
	results := make(chan Result)
	var wg sync.WaitGroup

	for i := 0; i < workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := range jobs { // exits when jobs is closed AND drained
				results <- process(j)
			}
		}()
	}

	go func() { // close results once every worker has returned
		wg.Wait()
		close(results)
	}()

	return results
}
```

For **immediate** cancellation (abandon in-flight work) instead of draining, select on `ctx.Done()`:

```go
for {
	select {
	case <-ctx.Done():
		return // stop now, even with jobs queued
	case j, ok := <-jobs:
		if !ok {
			return
		}
		results <- process(j)
	}
}
```

**Production notes**
- 🪤 Exactly one place closes each channel: the producer closes `jobs`; the `wg.Wait()` goroutine closes `results`. Sending on a closed channel panics.
- 🪤 The unbuffered `results` means a worker blocks until the consumer reads — the consumer must keep draining or the pool stalls. Buffer it if the consumer is bursty.
- 💡 "Close jobs to drain, cancel ctx to abort" is the two-lever shutdown model — pick per use case.

> **Interview tip:** Contrast the two shutdowns: `range jobs` drains gracefully; `select` on `ctx.Done()` aborts fast. Knowing *both* exist is the signal.

### 2.4 `singleflight`: collapse duplicate concurrent calls

When 500 requests for the same cold cache key arrive at once, you want **one** backend call, not 500 (the cache-stampede / thundering-herd problem).

```go
import (
	"context"

	"golang.org/x/sync/singleflight"
)

var group singleflight.Group

func getUser(ctx context.Context, id string) (*User, error) {
	// All concurrent callers with the same key share one execution of the fn.
	v, err, shared := group.Do(id, func() (any, error) {
		return fetchUserFromDB(ctx, id)
	})
	_ = shared // true if this result was shared with other callers
	if err != nil {
		return nil, err
	}
	return v.(*User), nil
}
```

**Production notes**
- 🪤 The **error is shared too** — if the single execution fails, every waiting caller gets that same error. One transient blip fails the whole herd.
- 🪤 The fn runs under the **first** caller's `ctx`. If that caller cancels, the shared call dies for everyone. Pass a detached/background context inside the fn if that's a problem.
- 💡 `group.Do` *also* dedupes successes for the instant they overlap, but it does **not** cache — pair it with your actual cache. Call `group.Forget(key)` to stop serving a bad in-flight result.
- 💡 Use `group.DoChan` + `select` on `ctx.Done()` when a caller needs its own timeout independent of the shared execution.

> **Interview tip:** Name the problem — "cache stampede / thundering herd" — then the fix. The shared-error gotcha is the follow-up they'll dig for.

---

## 3. Resilience & time

The unifying rule: **every call to something you don't own gets a deadline, a retry policy, and a backstop.** Networks fail partially and slowly; the patterns below keep one sick dependency from taking your service down with it.

### 3.1 Context with timeout/deadline

The right way to bound *any* blocking call. A `ctx` deadline propagates down the whole call tree — DB driver, HTTP client, gRPC — and cancels them all at once.

```go
import (
	"context"
	"time"
)

func callWithTimeout(parent context.Context) error {
	ctx, cancel := context.WithTimeout(parent, 2*time.Second)
	defer cancel() // ALWAYS — even on the success path, or you leak the timer

	return doRequest(ctx) // pass ctx down; the callee selects on ctx.Done()
}

// A blocking op made cancellable: race the work against the deadline.
func doRequest(ctx context.Context) error {
	done := make(chan error, 1) // buffered so the goroutine never blocks/leaks
	go func() { done <- slowCall() }()

	select {
	case err := <-done:
		return err
	case <-ctx.Done():
		return ctx.Err() // context.DeadlineExceeded or context.Canceled
	}
}
```

**Production notes**
- 🪤 `defer cancel()` is not optional — skipping it leaks the timer goroutine until the deadline fires. `go vet` flags the missing call.
- 🪤 The `done` channel must be **buffered (cap 1)**. With an unbuffered channel, if the deadline wins the `select`, the worker goroutine blocks forever on send — a leak.
- 💡 `context.WithTimeout` is relative; `context.WithDeadline` is absolute. Use the deadline form to enforce a single end-to-end budget across several sequential calls.
- 🪤 Don't store a `ctx` in a struct; pass it as the first arg. And never pass `nil` — use `context.TODO()` if you genuinely don't have one yet.

> **Interview tip:** "Buffer the done channel so the abandoned goroutine can still send and exit" is the goroutine-leak detail interviewers probe for.

### 3.2 Retry with exponential backoff + jitter

The loop everyone rewrites badly. Back off exponentially, **add jitter** to avoid synchronized retry storms, respect `ctx`, and only retry what's retryable.

```go
import (
	"context"
	"errors"
	"math/rand/v2"
	"time"
)

func retry(
	ctx context.Context,
	maxAttempts int,
	op func(ctx context.Context) error,
) error {
	const base, cap = 100 * time.Millisecond, 10 * time.Second
	var err error

	for attempt := 0; attempt < maxAttempts; attempt++ {
		if err = op(ctx); err == nil {
			return nil
		}
		if !isRetryable(err) { // don't retry 4xx, validation errors, etc.
			return err
		}

		// Exponential backoff capped, then "full jitter": random in [0, backoff].
		backoff := min(base<<attempt, cap)
		sleep := time.Duration(rand.Int64N(int64(backoff)))

		select {
		case <-time.After(sleep):
		case <-ctx.Done():
			return errors.Join(err, ctx.Err()) // surface both causes
		}
	}
	return err // last error after exhausting attempts
}
```

**Production notes**
- 🪤 **No jitter = retry storm.** Without it, every client that failed at T retries at T+100ms together, re-DDoSing the recovering service. Full jitter is the simple, effective default.
- 🪤 Retry only **idempotent / transient** failures: timeouts, 429, 503, connection resets. Retrying a non-idempotent POST can double-charge a customer.
- 💡 Cap the backoff (`min(base<<attempt, cap)`) so attempt 20 doesn't sleep for an hour. `base<<attempt` is just `base * 2^attempt`.
- 💡 Honor a server's `Retry-After` header when present — it beats your computed backoff.

> **Interview tip:** Say "exponential backoff **with jitter**" and explain *why* jitter (decorrelate clients). Naming it without the why is the junior version.

### 3.3 Circuit breaker

A retry's backstop. After N consecutive failures, **open** the circuit and fail fast instead of hammering a dead dependency — give it room to recover.

```go
import (
	"errors"
	"sync"
	"time"
)

type state int

const (
	closed   state = iota // normal: calls flow through
	open                  // tripped: reject immediately
	halfOpen              // probing: allow one trial call
)

var ErrOpen = errors.New("circuit breaker open")

type Breaker struct {
	mu           sync.Mutex
	state        state
	failures     int
	threshold    int           // consecutive failures that trip it
	cooldown     time.Duration // how long to stay open before probing
	openedAt     time.Time
}

func NewBreaker(threshold int, cooldown time.Duration) *Breaker {
	return &Breaker{state: closed, threshold: threshold, cooldown: cooldown}
}

func (b *Breaker) Call(op func() error) error {
	b.mu.Lock()
	if b.state == open {
		if time.Since(b.openedAt) < b.cooldown {
			b.mu.Unlock()
			return ErrOpen // fail fast, don't even try
		}
		b.state = halfOpen // cooldown elapsed: allow one probe
	}
	b.mu.Unlock()

	err := op()

	b.mu.Lock()
	defer b.mu.Unlock()
	if err != nil {
		b.failures++
		if b.state == halfOpen || b.failures >= b.threshold {
			b.state = open // probe failed, or we hit the threshold
			b.openedAt = time.Now()
		}
		return err
	}
	b.failures = 0   // success resets
	b.state = closed
	return nil
}
```

**Production notes**
- 💡 Three states matter: **closed** (flowing), **open** (fail fast), **half-open** (one probe to test recovery). Skipping half-open means you either stay down forever or stampede on reopen.
- 🪤 The breaker must be **shared** across goroutines (hence the mutex) — a per-request breaker protects nothing.
- 💡 Pair with §3.2: retry handles *transient* blips; the breaker handles a *sustained* outage. Retrying into an open breaker should fail fast immediately.
- 💡 In prod, reach for a battle-tested lib (`sony/gobreaker`) rather than shipping this — but know the state machine cold.

> **Interview tip:** Draw the three-state machine and explain half-open as "the controlled probe." That transition is the whole point.

### 3.4 Token-bucket rate limiter

Cap your *outbound* call rate (respect a partner API's quota) or throttle *inbound* requests. `golang.org/x/time/rate` is the standard token bucket.

```go
import (
	"context"
	"net/http"

	"golang.org/x/time/rate"
)

// 100 events/sec sustained, bursts up to 20.
var limiter = rate.NewLimiter(rate.Limit(100), 20)

// Outbound: block until a token is free (or ctx times out).
func callDownstream(ctx context.Context) error {
	if err := limiter.Wait(ctx); err != nil {
		return err // ctx cancelled/expired while waiting
	}
	return doRequest(ctx)
}

// Inbound: reject immediately when over budget.
func limitMiddleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !limiter.Allow() { // non-blocking: token available right now?
			http.Error(w, "rate limited", http.StatusTooManyRequests)
			return
		}
		next.ServeHTTP(w, r)
	})
}
```

**Production notes**
- 💡 Two modes, two use cases: `Wait(ctx)` **blocks** (smooth your own outbound traffic); `Allow()` **rejects** (shed inbound load fast). `Reserve()` tells you *how long* you'd wait.
- 🪤 `rate.Limit` is **events per second**, not an interval. `rate.Every(time.Second/100)` is the readable way to say the same thing.
- 🪤 One global limiter throttles everyone together. For per-user/per-IP limits, keep a `map[key]*rate.Limiter` (evict idle entries so it doesn't grow unbounded).
- 💡 Burst > 1 lets short spikes through while holding the long-run average — usually what you actually want.

> **Interview tip:** "Token bucket allows bursts; leaky bucket smooths to a constant rate." Knowing the difference — and that `x/time/rate` is a token bucket — is the signal.

---

*Next up (say the word): §4 HTTP service plumbing — production `http.Server` with timeouts + graceful shutdown, a tuned reusable `http.Client`, middleware chaining, strict JSON decoding.*
