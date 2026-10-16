# Logging Framework LLD

## 1. Interview Positioning

- Cost: what does a `log.Debug` call cost when production runs at Info?
- Fields: how do child loggers add fields without a change to the parent?
- Levels: how does a level change at run time reach loggers that already exist?
- Slow disk: where does the write run, and what does the caller wait for?
- Full queue: what happens to a record when the queue is full, and how does anyone know?
- Shutdown: how do `Flush` and `Close` write every queued record with no panic?
- Disk failure: what happens to records when the log directory disappears?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design an in-process logging library. Application code writes records with a level, a message and key-value fields. The library filters by level, encodes each record, and writes it to one or more outputs such as stderr and a size-rotated file.

The library runs inside one process. A central log store, search and retention are HLD concerns; a separate agent tails the file and sends it on. The figure shows the path of one call.

![One log call, from Logger.Info to the file](assets/logging-framework-lld/01-log-call-path.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Logger.Info` (and `Debug`, `Warn`, `Error`) | Check the level, build a record, give it to each sink. | Yes |
| `Logger.With` | Return a child logger that adds fields to every record. | No |
| `Registry.Logger` | Return the logger for a dotted name, with its resolved level. | No |
| `Registry.SetLevel` | Change the level of a name and every name under it, at run time. | Yes |
| `Registry.Flush` | Wait until every queued record is written and synced. | Yes |
| `Registry.Close` | Drain the queues, then sync and close every output. | Yes |
| `RotatingFile.Reopen` | Close and open the same path after an external tool renames the file. | Yes |

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Record | One log event: time, level, logger name, message and fields. It does not change after the logger builds it. |
| Level | The severity of a record: Debug, Info, Warn or Error. |
| Threshold | The lowest level a logger writes. `Off` is a threshold that writes nothing. |
| Field | One key-value pair on a record, such as `user=alice`. |
| Dotted name | A logger name such as `app.db.pool`. A rule on `app.db` applies to it. |
| Encoder | The rule that turns a record into bytes, such as one text line or one JSON object. |
| Sink | The part that takes a record from the logger and delivers its bytes to an output. Log4j calls it an appender, and `slog` a handler. |
| Output | The destination of bytes: a file, stderr or a buffer. |
| Queue | The bounded FIFO channel between callers and the writer goroutine of an async sink. |
| Writer goroutine | The one goroutine of an async sink that calls the output. |
| Drop | The async sink discards a record because the queue is full. |
| Fallback | The writer that gets records while the file is broken, normally stderr. |
| Rotation | Rename the full file to a backup name and open a new empty file. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Printf messages or structured fields? | Key-value `Field` values. The message is a constant string, so the disabled path formats nothing. Layer 1. |
| Change levels without a restart? | Each name has an atomic level that `SetLevel` stores. Layer 3. |
| One level for the app, or one per package? | Dotted names. The closest rule up the name wins, then the root level. Layer 3. |
| Can a log call make a request wait? | Only by the overflow policy of an async sink. Layers 4 and 5. |
| May the library drop records? | Debug, Info and Warn, with a count in the log. Error never drops. Layer 5. |
| Must every record be on disk before a crash? | `Flush` before exit. An `fsync` for each record costs milliseconds per call. Layer 6. |
| What if the disk fails? | Records go to stderr until a reopen works. Layer 7. |
| Several destinations with different formats? | Each sink owns one `Encoder` and one `Output`. A logger holds a list of sinks. |
| Must records keep their order? | FIFO per sink, in the order of the sends. There is no total order across sinks. |

**Assumptions:** one Go process; outputs are local (file, stderr); a typical record is under 1 KB; the app calls `Registry.Close` on shutdown; a separate process sends the file to remote storage.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Filter by level | Production runs at Info. A hot loop calls `log.Debug`. | Nothing is written, and the library allocates nothing. |
| Structured fields | A handler calls `log.With(F("req", id))` and logs two times. | Both records carry `req=r-7`. The parent logger does not change. |
| Several outputs | Text to stderr and JSON to `app.log`. | One call produces one line in each output. |
| Level change at run time | An operator sets `app.db` to Debug while the app runs. | The next call on `app.db.pool` writes Debug records. `app.dbx` does not change. |
| Slow disk | The disk stalls for 50 ms during a burst. | Callers do not wait while the queue has room. |
| Visible drops | The queue is full, and 2 Info records drop. | The log contains `records dropped: queue full count=2`. Error records wait. |
| Clean exit | The app returns from `main`. | `Close` writes every queued record, syncs, and closes the file. |
| Disk failure | The log directory disappears. | Records go to stderr. The file reopens after 1 s, 2 s, 4 s, up to the cap. |
| Size rotation | `app.log` reaches `MaxBytes`. | It becomes `app.log.1`, older backups shift, and the oldest is deleted. |
| Safe message content | A message holds a newline and a fake `ERROR` line. | The text encoder quotes it. One record is always one line. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Filter by Level

**Requirement:** production runs at Info, and a hot loop calls `log.Debug` 200,000 times a second. Nothing is written, and the library allocates nothing.

**First attempt: format the message first, then check the level.**

```text
call       log.Debug(fmt.Sprintf("row %v", row))
Sprintf    reflection, 1 to 3 allocations, about 300 ns
logger     Debug < Info: discard
per sec    200,000 Sprintf calls, all discarded
```

**Fails because:** the caller pays the full format cost for records that nobody writes, which breaks Filter by level.

**Invariant (safety):** for a record below the threshold, the library does one atomic load, allocates nothing and formats nothing.

**Smallest change:** a constant message with typed `Field` values, and `Logger.Enabled`, which `log` calls before it builds anything:

```go
func (l *Logger) Enabled(lv Level) bool { return lv >= Level(l.level.Load()) }

func (l *Logger) log(lv Level, msg string, fields []Field) {
	if !l.Enabled(lv) { // before any allocation or formatting
		return
	}
	all := make([]Field, 0, len(l.fields)+len(fields)) // Layer 2: a copy
	all = append(all, l.fields...)
	all = append(all, fields...)
	r := Record{Time: l.now(), Level: lv, Logger: l.name, Msg: msg, Fields: all}
	for _, s := range l.sinks {
		if err := s.Write(r); err != nil {
			l.errs.Add(1) // a log call never returns an error
		}
	}
}
```

The levels are ordered, so one compare replaces a chain of handlers for each level. The variadic `fields` slice stays on the stack of the caller. The call site can still allocate before the check: Go boxes a non-constant value into `any` on the heap when it can escape. zap avoids that with typed fields such as `zap.Int`.

### Your turn

Production runs at Info. What runs for `log.Debug("cache miss", F("key", k))`, and what for `log.Debug("x", F("v", expensive()))`?

<details><summary>Answer</summary>For the first call, one atomic load and a return; the library allocates nothing, though the box of k into any can allocate at the call site. For the second, expensive() runs before the call, because Go evaluates arguments first. Guard it with if log.Enabled(Debug).</details>

> [!IMPORTANT]
> **P1. Check whether the work is wanted before you do it.** Holds when the check is cheaper than the work, and reads no lock.

## 7. Layer 2: Fields Without Shared Slices

**Requirement:** a handler calls `log.With(F("req", id))` and logs two times. Both records carry `req=r-7`, and the parent does not change.

**First attempt: `With` appends to the field slice of the parent.**

```text
parent     fields len 1, cap 2: [svc=api, _]
child A    append req=r-7   writes slot 1: [svc=api, req=r-7]
child B    append req=r-8   writes slot 1: [svc=api, req=r-8]
child A    logs req=r-8
```

**Fails because:** both children share the backing array of the parent, so B overwrites A's field. That breaks Structured fields. A caller that reuses its own `[]Field` after the call has the same problem with the record.

**Invariant (safety):** a `Record` and a child logger never share a backing array with another logger or with the caller.

**Smallest change:** `With` uses the full slice expression, which sets the capacity to the length, so `append` always copies. `log` copies the fields of the call into a new slice (Layer 1):

```go
// With returns a child logger that adds fields to every record.
func (l *Logger) With(fields ...Field) *Logger {
	c := *l
	c.fields = append(l.fields[:len(l.fields):len(l.fields)], fields...)
	return &c
}
```

> [!IMPORTANT]
> **P2. Copy a slice before you keep it or append to it, when another owner can still write it.** Holds when the slice came from a caller or a parent that may reuse its backing array.

## 8. Layer 3: Level Change at Run Time

**Requirement:** an operator sets `app.db` to Debug while the app runs. The next call on `app.db.pool` writes Debug records, and `app.dbx` does not change.

**First attempt: copy the resolved level into each `Logger` when it is built.**

```text
start      reg.Logger("app.db.pool")    level copied: Info
later      reg.SetLevel("app.db", Debug)
next call  pool.Debug("x")              still Info: dropped
```

**Fails because:** the change does not reach loggers that already exist, and most loggers are built at start. That breaks Level change at run time. A lookup of the dotted name on every call reaches them, but puts a map lookup and a lock on the hot path.

**Invariant (safety):** after `SetLevel` returns, every logger of a name that matches sees the new level on its next call. A rule on `app.db` never matches `app.dbx`.

**Smallest change:** the `Registry` keeps one `*atomic.Int32` for each name, shared by every `Logger` of that name. `SetLevel` resolves every name again under the registry lock and stores the results:

```go
func (r *Registry) SetLevel(prefix string, lv Level) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if prefix == "" {
		r.root = lv
	} else {
		r.rules[prefix] = lv
	}
	for name, v := range r.loggers {
		v.Store(int32(r.resolve(name)))
	}
}
```

`resolve` walks up the dotted name: `app.db.pool`, then `app.db`, then `app`, then the root level. It splits only at dots, so a rule on `app.db` never matches `app.dbx`. A change of level is rare, and a read happens on every call, so the cost goes to the write.

> [!IMPORTANT]
> **P3. Pay the cost on the rare write, so that the frequent read is one load.** Holds when writes are rare, and the set of readers is known to the writer.

## 9. Layer 4: Write Off the Caller

**Requirement:** the disk stalls for 50 ms during a burst. Callers do not wait while the queue has room.

**First attempt: encode and write on the caller, under one mutex.**

```text
16 goroutines, 50k records/s, a write is about 5 µs
t=0 ms      G1 holds the mutex; write() stalls 50 ms
t=0-50 ms   G2 to G16 wait for the mutex
result      p99 request latency rises by 50 ms
```

**Fails because:** disk latency becomes request latency, which breaks Slow disk. A queue of `Record` values that the writer goroutine encodes fails another way: a field that holds a map is read later on another goroutine, so the log shows a later value and `-race` reports a data race.

**Invariant (safety):** the output of an `AsyncSink` is written by exactly one goroutine, so records keep FIFO order per sink, and the queue carries bytes, never caller memory.

**Smallest change:** `AsyncSink` encodes on the caller into a pooled buffer, sends the bytes on a bounded channel of `entry` values, and one writer goroutine writes them:

```go
func (s *AsyncSink) run() {
	defer close(s.done)
	for e := range s.queue { // ends when Close closes the queue and it is empty
		if e.flush != nil { // Layer 6
			s.reportDrops()
			e.flush <- s.out.Sync()
			continue
		}
		s.write(*e.buf)
		s.put(e.buf) // a buffer above 64 KB is not kept in the pool
		s.reportDrops() // Layer 5
	}
	s.reportDrops()
	s.closeErr = errors.Join(s.out.Sync(), s.out.Close())
}
```

The caller pays the encode, about a microsecond. The writer goroutine pays the `write` syscall and any stall. `SyncSink` stays for cheap outputs such as stderr: it encodes and writes on the caller under one lock, with a reused buffer.

> [!IMPORTANT]
> **P4. Do the slow I/O on one owner goroutine, and hand it a snapshot.** Holds when the caller does not need the result of the I/O, and the snapshot is cheap to make.

## 10. Layer 5: A Full Queue

**Requirement:** the disk stalls long enough to fill the queue. Debug, Info and Warn records may drop, but the log shows `records dropped: queue full count=2`, and Error records wait.

**First attempt: an unbounded queue, so nothing ever waits or drops.**

```text
disk stalls 10 s at 50k records/s, 300 bytes each
queued     500k records
heap       +150 MB; GC pauses grow
end        OOM kill: every record is lost
```

**Fails because:** the cost of a slow disk becomes memory growth with no limit. A queue that always drops when full fails the other way: the Error records that explain an incident arrive in a burst, when the queue is full. Both break Visible drops.

**Invariant (safety):** a dropped record is counted and reported in the log, and an Error record is never dropped. **Liveness:** a caller that waits gets room, while the writer goroutine drains the queue.

**Smallest change:** a channel of 1024 entries and an `Overflow` policy for each sink. `Block` waits for room; `DropBelowError` drops low levels and counts them, and the writer goroutine writes a Warn record with the count:

```go
func (s *AsyncSink) Write(r Record) error {
	s.mu.RLock()
	defer s.mu.RUnlock()
	if s.closed { // Layer 6
		return ErrClosed
	}
	bp := s.pool.Get().(*[]byte)
	*bp = s.enc.Encode((*bp)[:0], r) // the bytes are a snapshot of every field
	e := entry{buf: bp}
	select {
	case s.queue <- e: // the queue has room
		return nil
	default:
	}
	if s.policy == DropBelowError && r.Level < Error {
		s.dropped.Add(1) // reportDrops writes the count later
		s.total.Add(1)
		s.put(bp)
		return nil
	}
	s.queue <- e // Block, or an Error record: wait for room
	return nil
}
```

At 100k records/s, 1024 entries absorb a 10 ms stall with no wait and no drop, and a full queue holds about 300 KB.

### Your turn

The queue is full, and the policy is `DropBelowError`. One Warn call and one Error call arrive. What does each caller see?

<details><summary>Answer</summary>The Warn call returns at once: the record is dropped and counted, and the writer later writes a Warn record with the count. The Error call waits until the writer takes one entry, then sends.</details>

> [!IMPORTANT]
> **P5. Bound every queue, and state what happens when it is full.** Holds when the producer can outrun the consumer for longer than memory allows.

## 11. Layer 6: Flush and Close

**Requirement:** the app returns from `main`. `Close` writes every queued record, syncs, and closes the file. A late `Write` from another goroutine returns an error and never panics.

**First attempt: `Close` sets `closed` and closes the queue, with no lock around the send.**

```text
G1      Write: reads closed = false
main    Close: closed = true; close(queue)
G1      queue <- e: panic, send on closed channel
```

**Fails because:** the check and the send are two steps, and `Close` runs between them, which breaks Clean exit. A `quit` channel in a `select` with the send does not help: if both cases are ready, `select` picks one at random, and a record can enter the buffer after the last drain.

**Invariant (safety):** no goroutine sends on a closed queue, a late `Write` returns `ErrClosed`, and `Close` returns only after every queued record is written.

**Smallest change:** an `RWMutex` in `AsyncSink`. Every sender holds the read lock for its whole send; `Close` takes the write lock, so no send is in progress when it closes the channel:

![Write, Flush and Close through AsyncSink](assets/logging-framework-lld/04-write-flush-close.svg)

```go
func (s *AsyncSink) Close() error {
	s.mu.Lock() // waits until no Write or Flush is inside a send
	if s.closed {
		s.mu.Unlock()
		<-s.done
		return nil
	}
	s.closed = true
	close(s.queue)
	s.mu.Unlock()
	<-s.done // the writer goroutine drains the queue, syncs and closes
	return s.closeErr
}
```

`Flush` sends a flush marker under the read lock and waits for the `Sync` result. The marker travels on the same channel as the records, so it is behind every record sent before it, with no second channel and no counter. A sender that waits for room holds the read lock, so `Close` waits for it; that wait ends, because the writer goroutine continues to drain. Go's `RWMutex` stops new readers once a writer waits.

> [!WARNING]
> `os.Exit` and `log.Fatal` skip deferred calls. Call `reg.Close()` before `os.Exit`, or the queued records are lost.

> [!IMPORTANT]
> **P6. Close a channel only under a lock that every sender holds for its send.** Holds when several goroutines send and one goroutine decides to stop.

## 12. Layer 7: Disk Failure

**Requirement:** the log directory disappears. Records go to stderr, and the file reopens after 1 s, 2 s, 4 s, up to the cap.

**First attempt: return the write error to the caller, or panic.**

```text
t=0s    directory deleted
t=0s    log.Info("order paid")   write: ENOENT
        returns err: nobody checks it, the record is gone
        panic: a healthy service dies over a log line
```

**Fails because:** a log failure becomes an app failure or a silent loss, which breaks Disk failure. A reopen on every write keeps the writer goroutine busy with a failed `open` for each record.

**Invariant (safety):** a log call never returns an error or panics because of the disk, and a broken file sends every record to the fallback. **Liveness:** the file is open again within `MaxRetry` after the disk is back.

**Smallest change:** `RotatingFile` gets the states `Open`, `Broken` and `Closed`, a fallback writer, and a retry wait that doubles. In `Broken`, a write before `retryAt` goes to the fallback; a write after it tries `open`, and a failure calls `fail` again:

```go
// fail moves to Broken and doubles the wait before the next reopen.
func (w *RotatingFile) fail() {
	if w.f != nil {
		w.f.Close()
		w.f = nil
	}
	w.state = FileBroken
	w.retry = min(max(2*w.retry, w.cfg.MinRetry), w.cfg.MaxRetry)
	w.retryAt = w.cfg.Now().Add(w.retry)
}
```

With `MinRetry` 1 s and `MaxRetry` 4 s, a failure at t=0 sends records to stderr, a failed open at t=1 s sets the next try to t=3 s, and an open that works at t=3 s moves the file back to `Open`. The same `Write` rotates by size: before a write that would pass `MaxBytes`, it renames `path.N-1` to `path.N` down to `path` to `path.1`, from the oldest backup down, so `rename` never overwrites a file that it still has to move. The guard `size > 0` writes a record larger than `MaxBytes` to an empty file, so rotation cannot loop. A failed rotation also calls `fail`. On SIGHUP after logrotate renames the file, `main` calls `Reopen`.

> [!IMPORTANT]
> **P7. Let a side dependency that fails fall back, and retry it with a wait that doubles up to a cap.** Holds when the main work does not depend on the result, and a fallback exists.

## 13. How We Derive the Entities

**Nouns:** record, level, message, field, encoder, output, rotating file, console, filter; from the requirements: logger, registry, sink, sync sink, async sink, entry, queue, buffer, text encoder, JSON encoder, stream, rotate config, rotation, context, timestamp, disk error.

| Noun | Becomes | Reason |
|---|---|---|
| Logger | Entity → `Logger` | Layer 1: the API that app code calls, with a name, a shared level and the sinks. |
| Registry | Entity → `Registry` | Layer 3: owns the level rules and one atomic level per name. Without it, `SetLevel` cannot reach loggers that exist. |
| Record | Event → `Record` | Layer 2: one call logged one message at one time. All fields are fixed at the call. |
| Level | Value Object → `Level` | Layer 1: an ordered enum. The threshold check is one compare. |
| Field | Value Object → `Field` | A key-value pair with no identity. |
| Message | Attribute → `Record.Msg` | The text of one call, fixed with the record. |
| Sink | Interface → `Sink` | Layer 4: a strategy for delivery, on the caller or through a queue. |
| Sync sink | Implementation → `SyncSink` | Implements `Sink`: encode and write on the caller under one lock. |
| Async sink | Implementation → `AsyncSink` | Implements `Sink`: encode on the caller; one writer goroutine writes from a bounded queue (Layers 4 to 6). |
| Entry | Value Object → `entry` | Layers 4 and 6: one queued item, an encoded record or a flush marker. |
| Encoder | Interface → `Encoder` | A strategy: text and JSON are two rules behind one method. |
| Text encoder | Implementation → `TextEncoder` | Implements `Encoder`: one text line for each record; it quotes newlines. |
| JSON encoder | Implementation → `JSONEncoder` | Implements `Encoder`: one JSON object for each record. |
| Output | Interface → `Output` | A port to the file system or a stream. Tests replace it with a buffer. |
| Rotating file | Implementation → `RotatingFile` | Implements `Output`. Layer 7: the states `Open`, `Broken`, `Closed`, and a retry wait. |
| Stream | Implementation → `Stream` | Implements `Output`: it adapts stderr or a buffer. |
| Rotate config | Value Object → `RotateConfig` | The path, the size limit, the backup count and the retry waits of one file. |
| Queue | Attribute → `AsyncSink.queue` | Layer 5: a bounded channel that the async sink owns. |
| Buffer | Attribute → `SyncSink.buf` | A byte slice that the sync sink reuses under its lock. |
| Context | Attribute → `Logger.fields` | Layer 2: fields that `With` adds to every record of a child logger. |
| Timestamp | Attribute → `Record.Time` | A field of the record, set from an injected clock. |
| Rotation | Attribute → `RotateConfig.MaxBytes` | A rule inside `RotatingFile`: a size limit and a backup count. |
| Console | Attribute → `Stream.W` | stderr is an `io.Writer` inside the `Stream` adapter. |
| Filter | Attribute → `Logger.level` | The only filter in scope is the threshold. |
| Disk error | Attribute → `RotatingFile.state` | An error from the OS. `fail` sets the state `FileBroken`. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Logger        the call API; checks the level, copies fields, builds the Record, calls each Sink
Registry      builds named loggers; owns level rules, the atomic level of each name, and the sinks
Record        one log event, fixed at the call
Field         one key-value pair on a Record
Encoder       turns a Record into bytes
TextEncoder   writes one text line for each Record
JSONEncoder   writes one JSON object for each Record
Sink          delivers a Record to an Output (SyncSink, AsyncSink)
SyncSink      encodes and writes on the caller goroutine under one lock
AsyncSink     encodes on the caller goroutine; one writer goroutine writes from a bounded queue
entry         one queued item: an encoded record or a flush marker
Output        takes bytes with Write, Sync and Close
RotatingFile  a file that rotates by size and falls back to stderr when the disk fails
RotateConfig  holds the path, the size limit, the backup count and the retry waits of one file
Stream        adapts stderr or a buffer to Output
Level         orders the severities; the threshold check is one compare
```

## 14. Core Types

The full code, with a test for each behaviour in this note, is in [labs/lld/logging](../../labs/lld/logging/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Level is the severity of a record. A logger writes a record only when
// its level is at or above the threshold of the logger.
type Level int32
const (
	Debug Level = iota
	Info
	Warn
	Error
	Off // threshold only: a logger at Off writes nothing
)

// Overflow says what AsyncSink.Write does when the queue is full.
type Overflow int
const (
	Block          Overflow = iota // wait for room; no record is lost
	DropBelowError                 // drop Debug, Info and Warn; Error still waits
)

type FileState int
const (
	FileOpen   FileState = iota // writes go to the file
	FileBroken                  // writes go to the fallback until a reopen works
	FileClosed
)
```

### Value Types

```go
// Field is one key-value pair. Immutable by convention.
type Field struct {
	Key   string
	Value any
}

// Record is immutable after Logger.log builds it. Fields is a new slice.
type Record struct {
	Time   time.Time
	Level  Level
	Logger string
	Msg    string
	Fields []Field
}

// entry is one item on an AsyncSink queue: an encoded record or a flush marker.
type entry struct {
	buf   *[]byte    // encoded record; nil for a flush marker
	flush chan error // non-nil for a flush marker; gets the Sync result
}

// RotateConfig is fixed when the file opens.
type RotateConfig struct {
	Path     string
	MaxBytes int64         // rotate before a write that would pass this size
	Backups  int           // keep path.1 .. path.N; path.1 is the newest
	Fallback io.Writer     // os.Stderr in production
	MinRetry time.Duration // first wait in Broken before a reopen
	MaxRetry time.Duration // the wait doubles up to this cap
	Now      func() time.Time
}
```

### Interfaces

```go
// Encoder is called by SyncSink and AsyncSink; implemented by TextEncoder and JSONEncoder.
// It appends one record, with its trailing newline, to dst.
type Encoder interface {
	Encode(dst []byte, r Record) []byte
}

// Sink is called by Logger; implemented by SyncSink and AsyncSink.
// Write must not keep r.Fields after it returns.
type Sink interface {
	Write(r Record) error
	Flush() error
	Close() error
}

// Output is called by SyncSink and AsyncSink; implemented by RotatingFile and Stream.
// Each Write call gets exactly one encoded record.
type Output interface {
	io.Writer
	Sync() error
	Close() error
}
```

### Entities

```go
type Logger struct {
	name   string
	level  *atomic.Int32 // owned by the Registry; changed at run time
	sinks  []Sink
	fields []Field // from With; never changed after creation
	now    func() time.Time
	errs   *atomic.Int64 // sink errors; a log call never returns an error
}

type Registry struct {
	mu      sync.Mutex
	root    Level
	rules   map[string]Level         // prefix → level, set by SetLevel
	loggers map[string]*atomic.Int32 // name → resolved level, shared with each Logger
	sinks   []Sink
	now     func() time.Time
	errs    atomic.Int64
}

type SyncSink struct {
	mu     sync.Mutex
	enc    Encoder
	out    Output
	buf    []byte // reused under mu, so a write allocates nothing
	closed bool
}

type AsyncSink struct {
	enc      Encoder
	out      Output
	policy   Overflow
	queue    chan entry
	mu       sync.RWMutex  // Write and Flush hold it to read; Close holds it to write
	closed   bool
	done     chan struct{} // closed when the writer goroutine exits
	closeErr error         // set by the writer goroutine before done
	dropped  atomic.Int64  // drops not reported yet
	total    atomic.Int64  // all drops since start
	failed   atomic.Int64  // Output.Write errors
	pool     sync.Pool     // *[]byte buffers
}

type RotatingFile struct {
	mu      sync.Mutex
	cfg     RotateConfig
	state   FileState
	f       *os.File
	size    int64
	retry   time.Duration // current wait in Broken
	retryAt time.Time
	lost    int64 // writes sent to the fallback
}

// Stream adapts stderr or a buffer to Output. Close does not close W.
type Stream struct{ W io.Writer }

type TextEncoder struct{}
type JSONEncoder struct{}
```

## 15. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Encoder {
        <<interface>>
        +Encode(dst []byte, r Record) []byte
    }
    class Sink {
        <<interface>>
        +Write(r Record) error
        +Flush() error
        +Close() error
    }
    class Output {
        <<interface>>
        +Write(p []byte) (int, error)
        +Sync() error
        +Close() error
    }
    %% ── Concrete classes ──
    class Registry {
        -mu sync.Mutex
        -root Level
        -rules map of string to Level
        -loggers map of string to atomic.Int32
        -sinks []Sink
        +Logger(name string) *Logger
        +SetLevel(prefix string, lv Level) void
        +Flush() error
        +Close() error
    }
    class Logger {
        -name string
        -level *atomic.Int32
        -sinks []Sink
        -fields []Field
        +Enabled(lv Level) bool
        +Info(msg string, fields []Field) void
        +With(fields []Field) *Logger
    }
    class SyncSink {
        -mu sync.Mutex
        -enc Encoder
        -out Output
        -buf []byte
        +Write(r Record) error
        +Flush() error
        +Close() error
    }
    class AsyncSink {
        -enc Encoder
        -out Output
        -policy Overflow
        -queue chan~entry~
        -mu sync.RWMutex
        -dropped atomic.Int64
        +Write(r Record) error
        +Flush() error
        +Close() error
        +Dropped() int64
    }
    class RotatingFile {
        -mu sync.Mutex
        -state FileState
        -f *os.File
        -size int64
        -retryAt time.Time
        +Write(p []byte) (int, error)
        +Sync() error
        +Close() error
        +Reopen() error
    }
    class Stream {
        +W io.Writer
        +Write(p []byte) (int, error)
        +Sync() error
        +Close() error
    }
    class TextEncoder {
        +Encode(dst []byte, r Record) []byte
    }
    class JSONEncoder {
        +Encode(dst []byte, r Record) []byte
    }
    %% ── Value types ──
    class Record {
        +Time time.Time
        +Level Level
        +Logger string
        +Msg string
        +Fields []Field
    }
    class Field {
        +Key string
        +Value any
    }
    class entry {
        +buf *[]byte
        +flush chan~error~
    }
    class RotateConfig {
        +Path string
        +MaxBytes int64
        +Backups int
        +Fallback io.Writer
        +MinRetry time.Duration
        +MaxRetry time.Duration
    }
    %% ── Realizations ──
    TextEncoder ..|> Encoder
    JSONEncoder ..|> Encoder
    SyncSink ..|> Sink
    AsyncSink ..|> Sink
    RotatingFile ..|> Output
    Stream ..|> Output
    %% ── Aggregations and compositions ──
    Registry o-- "*" Sink
    Logger o-- "*" Sink
    SyncSink o-- "1" Encoder
    SyncSink o-- "1" Output
    AsyncSink o-- "1" Encoder
    AsyncSink o-- "1" Output
    AsyncSink "1" *-- "*" entry : queue
    Logger "1" *-- "*" Field : With fields
    Record "1" *-- "*" Field
    RotatingFile "1" *-- "1" RotateConfig
    %% ── Dependencies ──
    Registry ..> Logger : builds
    Logger ..> Record : builds per call
    Sink ..> Record : reads
    Encoder ..> Record : reads
```

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Encoder`: `TextEncoder`, `JSONEncoder` | stderr wants text and the file wants JSON. Each sink picks its encoder; the logger knows no format. |
| Strategy | `Sink`: `SyncSink`, `AsyncSink` | Where the write runs is a choice for each destination: stderr inline, a file through a queue (Layer 4). |
| Adapter | `Output`: `RotatingFile`, `Stream` | The sinks see three methods. `Stream` makes stderr look like a file, and tests use a buffer. |
| Registry | `Registry` | One owner for level rules, so `SetLevel` reaches every logger with that name prefix (Layer 3). |

### SOLID in This Design

**Single Responsibility:** `Logger` changes when the call API changes; an `Encoder` changes with a format; `AsyncSink` changes with queue and overflow rules; `RotatingFile` changes with file and failure rules; `Registry` changes with level configuration.

**Open/Closed:** a logfmt or protobuf format is a new `Encoder`. A syslog or network destination is a new `Output`. `Logger`, `Registry` and both sinks do not change.

**Liskov Substitution:** every `Encoder` appends exactly one record with one trailing newline and never fails. Every `Sink` copies what it needs before `Write` returns and returns `ErrClosed` after `Close`. Every `Output` treats one `Write` call as one record and makes `Close` safe to call two times.

**Interface Segregation:** `Encoder` has one method; `Output` is `io.Writer` plus `Sync` and `Close`. `Sink` is at risk: if stats such as `Dropped` move into it, `SyncSink` must fake them. Keep stats on the concrete types, or add a separate `Stats` interface.

**Dependency Inversion:** `Logger` holds `[]Sink`; sinks hold `Encoder` and `Output`. All of them are wired in `NewRegistry`, `NewSyncSink` and `NewAsyncSink`. Only `RotatingFile`, the adapter, calls `os.OpenFile`.

## 17. State Machine: AsyncSink

![State machine: AsyncSink](assets/logging-framework-lld/02-async-sink-states.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | NewAsyncSink | | Running | start the writer goroutine |
| Running | Write | queue has room | Running | enqueue the encoded record |
| Running | Write | queue full, policy Block | Running | wait for room, then enqueue |
| Running | Write | queue full, level ≥ Error | Running | wait for room, then enqueue |
| Running | Write | queue full, policy DropBelowError, level < Error | Running | discard; dropped++ |
| Running | Flush | | Running | enqueue a flush marker; wait for the Sync result |
| Running | Close | | Closing | closed = true; close(queue) |
| Closing | Drain | queue not empty | Closing | write the next entry |
| Closing | Write | | Closing | return ErrClosed |
| Closing | Flush | | Closing | return ErrClosed |
| Closing | Drain | queue empty | Closed | report drops; Sync and Close the output; close(done) |
| Closed | Write | | Closed | return ErrClosed |
| Closed | Close | | Closed | return nil |

`Close` returns only after the step from Closing to Closed, because it waits on `done` (Layer 6).

## 18. Sub-Component Lifecycle: RotatingFile

![State machine: RotatingFile](assets/logging-framework-lld/03-rotating-file-states.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | OpenRotatingFile | open ok | Open | size = file size |
| Open | Write | size + n ≤ MaxBytes, or size = 0 | Open | write; size += n |
| Open | Write | size + n > MaxBytes, rotate ok | Open | shift backups; open a new file; write |
| Open | Write | rotate fails | Broken | write to fallback; retry = max(2·retry, MinRetry), capped at MaxRetry |
| Open | Write | write fails | Broken | write to fallback; retry grows |
| Open | Reopen | open ok | Open | close and open the same path |
| Broken | Write | now < retryAt | Broken | write to fallback; lost++ |
| Broken | Write | now ≥ retryAt, open fails | Broken | write to fallback; lost++; retry doubles |
| Broken | Write | now ≥ retryAt, open ok | Open | retry = 0; write to the file |
| Broken | Reopen | open ok | Open | retry = 0 |
| Open | Close | | Closed | close the file |
| Broken | Close | | Closed | |
| Closed | Write | | Closed | return ErrClosed |

A failed first open returns an error from `OpenRotatingFile`: a bad path is a configuration error, and startup is the time to report it. `State()` and `Lost()` give the part of the file in a health snapshot, and an alert fires on `Broken`.

## 19. Concurrency Model

```text
 caller goroutines (any number)                            one writer goroutine per AsyncSink
 ┌──────────────────────────────┐                        ┌──────────────────────────────────┐
 │ Logger.log                   │                        │ run: for e := range queue        │
 │   level.Load()   (atomic)    │    queue: chan entry   │   out.Write(buf)                 │
 │   copy fields, build Record  │ ─────────────────────► │   pool.Put(buf)                  │
 │ AsyncSink.Write              │    buffered, cap 1024  │   reportDrops()                  │
 │   RLock, encode, send        │    FIFO                │   on flush marker: out.Sync()    │
 └──────────────────────────────┘                        └──────────────────────────────────┘
          │                                                              │
          │ SetLevel: Registry.mu, then atomic stores                    ▼
          ▼                                                   RotatingFile (own mutex for Reopen)
   Registry (mutex for rules and names)
```

`RotatingFile` keeps a mutex, although its async sink calls it from one goroutine: `Reopen` comes from the SIGHUP goroutine.

**Ownership invariant:** the `Output` of an `AsyncSink` is written by exactly one goroutine, the writer goroutine of that sink, and a `Record` never changes after `Logger.log` builds it.

**Concurrency patterns:**

- Producer-consumer, in `AsyncSink`: callers encode and send, and one writer goroutine writes. The bounded queue turns a slow disk into an explicit policy, not memory growth.

## 20. Key Design Decisions and Rejected Alternatives

### Encode on the caller goroutine

**Chosen:** `AsyncSink.Write` encodes into a pooled buffer before the send. Only bytes cross to the writer goroutine.

**Rejected: queue the `Record` and encode on the writer goroutine.** A field that holds a map is read later on another goroutine, which is a data race. Layer 4.

### A bounded queue with a policy for each sink

**Chosen:** a 1024-entry channel. `Block` for an audit log; `DropBelowError` for the app log, with a Warn record for each gap.

**Rejected: an unbounded queue.** A long stall turns into heap growth and an OOM kill. Layer 5.

**Rejected: always drop when full.** The Error records of an incident arrive in a burst, when the queue is full. Layer 5.

### An atomic level for each name

**Chosen:** `Registry` keeps one `*atomic.Int32` per name and stores new values on `SetLevel`.

**Rejected: copy the level into each `Logger` at creation.** A change does not reach loggers that exist. Layer 3.

**Rejected: resolve the dotted name on every call.** A map lookup and a lock on the hot path. Layer 3.

### Close under a write lock, sends under a read lock

**Chosen:** senders hold the read lock for the send; `Close` takes the write lock, sets `closed`, then closes the channel.

**Rejected: a `quit` channel in a `select` with the send.** A record can enter the buffer after the last drain and is lost. Layer 6.

## 21. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| A message contains `\n2026 ERROR fake` | `TextEncoder` quotes the message; `JSONEncoder` escapes `\n`. One record is one line. |
| A field value is a channel or `NaN` | `json.Marshal` fails, so the encoder writes `fmt.Sprint(v)` as a string. The record is not lost. |
| `SetLevel("app", Off)` while `app.db` has a rule | The closer rule wins, so `app.db.pool` still writes. |
| The writer goroutine hangs in `write` (NFS) | `Block` callers wait as well. With `DropBelowError`, only Error calls wait. A `Close` timeout is an extension. |

## 22. Extension Points

| Extension | What changes |
|---|---|
| A new format such as logfmt | A new `Encoder`. Sinks and `Logger` do not change. |
| syslog, journald or a network collector | A new `Output`, behind an `AsyncSink`, so network latency stays off the caller. |
| Rotation by time (daily files) | A new rule in `RotatingFile`: rotate when the day of `Now()` changes. |
| A threshold for each sink | A `LevelSink` wrapper that checks `r.Level` before it calls the inner `Sink`. |

## 23. Staff-Level Summary

```text
CALL     Logger.Info ──► Enabled? (atomic load)              one load when disabled
            │ yes
            ▼
         build Record (copy fields)                          Record is immutable
            │
            ▼ for each Sink                                  Strategy: Sink
   ┌────────┴──────────────┐
SyncSink                AsyncSink.Write                      Strategy: Encoder (text, JSON)
lock, encode, write      encode on caller, send ──► queue    Producer-consumer; bounded; Block or Drop
   │                                                │
   ▼                                                ▼
Stream{stderr}                          writer goroutine ──► RotatingFile   Adapter: Output
                                                             Open ⇄ Broken (fallback, backoff)

CONFIG   Registry: dotted-name rules ──► one atomic level per name ──► every Logger with that name
```

### Invariants

1. **Free when off.** For a record below the threshold, the library does one atomic load, allocates nothing and formats nothing. Safety.
2. **Immutable record.** A `Record` and its bytes never change after the call returns; an async sink queues bytes, not caller memory. Safety.
3. **Single writer.** The output of an `AsyncSink` is written by exactly one goroutine, so records keep FIFO order per sink. Safety.
4. **No silent loss.** A dropped record is counted and reported in the log, an Error record is never dropped, and `Close` drains every queued record. Liveness, while the writer goroutine can write.
5. **No panic on shutdown.** No goroutine sends on a closed queue; a late `Write` returns `ErrClosed`. Safety.
6. **Logging never fails the app.** A disk error moves the file to Broken and records go to the fallback; no log call returns an error or panics. Safety.
7. **One record, one line.** Each `Output.Write` call gets exactly one whole record, and encoders escape newlines. Safety.

### Sources

- [Go `log/slog` package](https://pkg.go.dev/log/slog): the `Handler` and `Record` model, and the `Enabled` check before a record is built.
- [Uber zap: performance notes](https://github.com/uber-go/zap#performance): typed fields, and zero allocations on the disabled path.
- [lumberjack](https://github.com/natefinch/lumberjack): size-based rotation with numbered backups for Go.
- [Log4j 2 Async Appender](https://logging.apache.org/log4j/2.x/manual/appenders/delegating.html#AsyncAppender): the bounded queue and its policy when full.

## 24. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Records also go to a network collector that can be down for minutes.
2. Debug records go to the file, but only Warn and above go to stderr.
3. An audit log must never drop a record.
4. Files rotate every day, not by size.

<details><summary>Answers</summary>1. The first decision is where the latency goes: a new Output for the collector behind its own AsyncSink with DropBelowError, so a down collector never makes callers wait; No silent loss still holds through the drop count. 2. A LevelSink wrapper around the stderr sink checks r.Level; the logger threshold stays Debug, and Free when off still holds for levels below Debug. 3. An AsyncSink with the Block policy for the audit sink; callers wait when the queue is full, and Single writer still holds. 4. A rule in RotatingFile that rotates when the day of Now() changes; Output does not change, and One record, one line still holds.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the metrics client inside a web service. Request handlers add to counters and record timings, about 200,000 calls a second. Every 10 seconds the client sends the values to a collector over the network, which can be slow or down. An operator can turn off one metric family at run time. The service must not slow down or crash when the collector fails, and it must send what it has on shutdown.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. A check that a metric family is on, with one atomic load, before any work. 2. Handlers update values without the network; one goroutine sends on a timer. 3. Anything that the sender reads later is a snapshot, not memory that handlers still change. 4. The state between handlers and the sender is bounded, with a stated rule when it is full, and a count of what was lost. 5. Shutdown sends the last values under a rule that no update runs on a closed structure. 6. A failed send keeps the values, and retries with a wait that doubles. Where a rule of this note does not apply as it is: counters add up, so a full buffer can merge updates into one value rather than drop them, and the order of updates does not matter. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the library again: the types, `Logger.log`, `Logger.With`, `Registry.SetLevel`, `AsyncSink.Write`, `AsyncSink.Close` and `RotatingFile.Write`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. What does a disabled log.Debug cost?</summary>One atomic load and a return; the library allocates nothing. Counterexample: Sprintf before the check costs about 300 ns and allocations for a record that nobody writes.</details>

<details><summary>P2. Why does With use fields[:n:n]?</summary>It sets cap to len, so append copies, and two children never share an array. Counterexample: with spare capacity, child B overwrites the req field of child A.</details>

<details><summary>P3. How does SetLevel reach loggers that already exist?</summary>Each name has one atomic level, shared by its loggers; SetLevel stores new values. Counterexample: a level copied at creation never changes.</details>

<details><summary>P4. Where does an async sink encode?</summary>On the caller, into a pooled buffer; only bytes go on the queue. Counterexample: a writer that encodes reads a caller map later, a data race.</details>

<details><summary>P5. The queue is full. What happens to an Info record and an Error record?</summary>With DropBelowError, Info drops and is counted; Error waits. Counterexample: an unbounded queue grows 150 MB in a 10 s stall and the process dies.</details>

<details><summary>P6. What stops a send on a closed queue?</summary>Senders hold the read lock for the send; Close takes the write lock before close(queue). Counterexample: without it, a Write reads closed = false, Close runs, and the send panics.</details>

<details><summary>P7. The log directory disappears. What happens?</summary>The file moves to Broken, records go to stderr, and a reopen runs after 1 s, 2 s, 4 s. Counterexample: a panic on the write error takes down a healthy service.</details>

<details><summary>Invariant: Free when off</summary>Below the threshold: one atomic load, no allocation. Counterexample: a level check after the format.</details>

<details><summary>Invariant: Immutable record</summary>A Record and its bytes never change after the call. Counterexample: a caller that reuses its []Field changes a queued record.</details>

<details><summary>Invariant: Single writer</summary>One goroutine writes the output of an AsyncSink. Counterexample: one goroutine per record loses FIFO order.</details>

<details><summary>Invariant: No silent loss</summary>Drops are counted and logged, Error never drops, Close drains. Counterexample: a quit channel in a select loses a record after the last drain.</details>

<details><summary>Invariant: No panic on shutdown</summary>A late Write returns ErrClosed. Counterexample: close(queue) without the write lock panics a sender.</details>

<details><summary>Invariant: Logging never fails the app</summary>A disk error moves the file to Broken. Counterexample: a returned error loses the record, because nobody checks it.</details>

<details><summary>Invariant: One record, one line</summary>One Write call per record, and encoders escape newlines. Counterexample: a message with \n2026 ERROR fake forges a second record.</details>

## 25. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Check whether the work is wanted before you do it | The check is cheaper than the work, and reads no lock. | None yet |
| P2. Copy a slice before you keep it or append to it, when another owner can still write it | The slice came from a caller or a parent that may reuse its backing array. | None yet |
| P3. Pay the cost on the rare write, so that the frequent read is one load | Writes are rare, and the set of readers is known to the writer. | None yet |
| P4. Do the slow I/O on one owner goroutine, and hand it a snapshot | The caller does not need the result of the I/O, and the snapshot is cheap to make. | [Chat application](chat-application-lld.md): one socket goroutine per connection. |
| P5. Bound every queue, and state what happens when it is full | The producer can outrun the consumer for longer than memory allows. | [Chat application](chat-application-lld.md): a full queue closes the connection. |
| P6. Close a channel only under a lock that every sender holds for its send | Several goroutines send, and one goroutine decides to stop. | None yet |
| P7. Let a side dependency that fails fall back, and retry it with a wait that doubles up to a cap | The main work does not depend on the result, and a fallback exists. | None yet |

## 26. Evidence

The lab is [labs/lld/logging](../../labs/lld/logging/). `go test -race ./...` passes all 16 tests.

| Claim | Test | Status |
|---|---|---|
| A disabled call allocates nothing in the library (Layer 1). | `TestLevelFilterSkipsBeforeBuildingRecord` | Passes |
| Two children of one parent do not share fields (Layer 2). | `TestWithChildrenDoNotShareFields` | Passes |
| A record does not alias the slice of the caller (Layer 2). | `TestRecordDoesNotAliasCallerSlice` | Passes |
| Dotted names inherit levels, and `app.dbx` does not match `app.db` (Layer 3). | `TestDottedNamesInheritLevels` | Passes |
| `SetLevel` reaches loggers that already exist (Layer 3). | `TestSetLevelReachesExistingLoggers` | Passes |
| The async sink keeps order, and `Flush` waits for earlier records (Layers 4 and 6). | `TestAsyncKeepsOrderAndFlushWaits` | Passes |
| `DropBelowError` drops and counts low levels and keeps errors (Layer 5). | `TestDropBelowErrorKeepsErrors` | Passes |
| `Block` loses nothing (Layer 5). | `TestBlockPolicyLosesNothing` | Passes |
| `Close` drains the queue and rejects later writes (Layer 6). | `TestCloseDrainsAndRejectsLaterWrites` | Passes |
| `Close` that races with writers never panics (Layer 6). | `TestCloseRacesWithWriters` | Passes |
| A broken file uses the fallback, then recovers after the waits (Layer 7). | `TestBrokenFileUsesFallbackThenRecovers` | Passes |
| Rotation keeps the newest backups (Layer 7). | `TestRotateKeepsNewestBackups` | Passes |
| `Reopen` after an external rename writes to the new file (Layer 7). | `TestReopenAfterExternalRename` | Passes |
| The text encoder quotes newlines, and the JSON encoder gives valid JSON. | `TestTextEncoderQuotesNewlines`, `TestJSONEncoderIsValidJSON` | Passes |
| The registry works end to end. | `TestRegistryEndToEnd` | Passes |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
