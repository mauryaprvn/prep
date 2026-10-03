# Logging Framework LLD

> Design an in-process logging library. Application code writes records with a level, a message and key-value fields. The library filters by level, formats each record, and writes it to one or more destinations such as stderr and a size-rotated file.

## 1. Interview Positioning

What the interviewer grades:

- A level check that costs one atomic load, and no allocation inside the library, when the level is off.
- Encode on the caller goroutine and write on one writer goroutine. The bytes are a snapshot of the fields, and disk latency stays off the request path.
- A bounded queue with a stated overflow policy. Error records wait for room; Debug, Info and Warn records can drop, and the log itself records how many dropped.
- `Flush` and `Close` that write every queued record before exit, with no send on a closed channel.
- A disk failure that never crashes or stalls the app. Records go to stderr, and the file reopens after a wait that doubles.
- A level change at run time by dotted name, such as `app.db` to Debug, that reaches loggers already built.

**Staff signal:** A strong answer states what the caller pays for each call, and what happens to a record when the disk is slow, full, or gone.

## 2. What Are We Designing?

The library runs inside one process. A central log store, search and retention are HLD concerns and are out of scope. A separate agent tails the file and sends it on. Figure 1 shows the path of one call.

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
| Sink | The part that takes a record from the logger and delivers its bytes to an output. |
| Output | The destination of bytes: a file, stderr or a buffer. |
| Queue | The bounded FIFO channel between callers and the writer goroutine of an async sink. |
| Writer goroutine | The one goroutine of an async sink that calls the output. |
| Drop | The async sink discards a record because the queue is full. |
| Flush | Wait until every record queued before the call is written and synced. |
| Fallback | The writer that gets records while the file is broken, normally stderr. |
| Rotation | Rename the full file to a backup name and open a new empty file. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Can a log call make a request wait? | The overflow policy of each async sink: `Block` waits for room, `DropBelowError` drops low levels. |
| May the library drop records? | Which levels can drop. Errors never drop, and each gap gets a Warn record with the count. |
| Printf messages or structured fields? | Key-value `Field` values. The message is a constant string, so the disabled path formats nothing. |
| Several destinations with different formats? | Each sink owns one `Encoder` and one `Output`. A logger holds a list of sinks. |
| Change levels without a restart? | Each name has an atomic level. `SetLevel` stores new values; loggers read them on the next call. |
| One level for the app, or one per package? | Dotted names. The closest rule up the name wins, then the root level. |
| Who rotates the file? | `RotatingFile` rotates by size. An external tool such as logrotate can also rename it and send SIGHUP. |
| What if the disk fails? | The file moves to Broken. Records go to stderr until a reopen works. |
| Must every record be on disk before a crash? | `Flush` before exit. An `fsync` for each record is possible with a `SyncSink`, but it costs milliseconds per call. |
| Must records keep their order? | Order is FIFO per sink, in the order the sends happened. There is no total order across sinks. |

**Assumptions:** one Go process; outputs are local (file, stderr); a typical record is under 1 KB; the app calls `Registry.Close` on shutdown; a separate process sends the file to remote storage.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Filter by level | Production runs at Info. A hot loop calls `log.Debug`. | Nothing is written, and the library allocates nothing. |
| Structured fields | A handler calls `log.With(F("req", id))` and logs twice. | Both records carry `req=r-7`. The parent logger does not change. |
| Several outputs | Text to stderr and JSON to `app.log`. | One call produces one line in each output. |
| Level change at run time | An operator sets `app.db` to Debug while the app runs. | The next call on `app.db.pool` writes Debug records. `app.dbx` does not change. |
| Slow disk | The disk stalls for 50 ms during a burst. | Callers do not wait while the queue has room. When it is full, low levels drop and Error waits. |
| Visible drops | 2 Info records drop. | The log contains `records dropped: queue full count=2`. |
| Clean exit | The app returns from `main`. | `Close` writes every queued record, syncs, and closes the file. |
| Size rotation | `app.log` reaches `MaxBytes`. | It becomes `app.log.1`, older backups shift, and the oldest is deleted. |
| Disk failure | The log directory disappears. | Records go to stderr. The file reopens after 1 s, 2 s, 4 s, up to the cap. |
| Safe message content | A message holds a newline and a fake `ERROR` line. | The text encoder quotes it. One record is always one line. |

## 6. How We Derive the Entities

**Nouns:** logger, log message, level, timestamp, field, context, formatter, layout, appender, handler, destination, file, console, queue, buffer, rotation, configuration, filter, disk error.

| Noun | Becomes | Reason |
|---|---|---|
| Logger | Entity → `Logger` | The API that app code calls. It holds a name, a level and the sinks. |
| Log message | Value Object → `Record` | All fields fixed at the call. Two records with equal fields are equal. |
| Level | Value Object → `Level` | An ordered enum. The threshold check is one integer compare. |
| Timestamp | Attribute → `Record.Time` | A field of the record, set from an injected clock. |
| Field | Value Object → `Field` | A key-value pair with no identity. |
| Context | Attribute → `Logger.fields` | Fields that `With` adds to every record of a child logger. |
| Formatter | Interface → `Encoder` | A strategy: text and JSON are two rules behind one method. |
| Layout | Synonym → `Encoder` | The log4j name for a formatter. |
| Appender | Interface → `Sink` | A strategy for delivery: on the caller goroutine, or through a queue. |
| Handler | Synonym → `Sink` | The `slog` name for an appender. |
| Destination | Interface → `Output` | A port to the file system or a stream. Tests replace it with a buffer. |
| File | Entity → `RotatingFile` | It has a lifecycle: Open, Broken, Closed, and a retry timer. |
| Console | Attribute → `Stream.W` | stderr is an `io.Writer` inside the `Stream` adapter. |
| Queue | Attribute → `AsyncSink.queue` | A bounded channel that the async sink owns. |
| Buffer | Attribute → `SyncSink.buf` | A byte slice that the sync sink reuses under its lock. |
| Rotation | Attribute → `RotateConfig.MaxBytes` | A rule inside `RotatingFile`: a size limit and a backup count. |
| Configuration | Entity → `Registry` | It owns the level rules, the levels of each name, and the sinks. It lives from start to `Close`. |
| Filter | Attribute → `Logger.level` | The only filter in scope is the threshold. A general filter is an extension point. |
| Disk error | Event → `RotatingFile.fail` | An error from the OS. It moves the file to Broken. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Logger        the call API; checks the level, copies fields, builds the Record, calls each Sink
Registry      builds named loggers; owns level rules, the atomic level of each name, and the sinks
Record        one log event, fixed at the call
Field         one key-value pair on a Record
Encoder       turns a Record into bytes (TextEncoder, JSONEncoder)
Sink          delivers a Record to an Output (SyncSink, AsyncSink)
SyncSink      encodes and writes on the caller goroutine under one lock
AsyncSink     encodes on the caller goroutine; one writer goroutine writes from a bounded queue
Output        a byte destination with Write, Sync and Close (RotatingFile, Stream)
RotatingFile  a file that rotates by size and falls back to stderr when the disk fails
Stream        adapts stderr or a buffer to Output
```

## 7. Core Types

The full code, with a test for each behaviour in this note, is in [labs/lld/logging](../../labs/lld/logging/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
// Level is the severity of a record. A logger writes a record only when
// the record's level is at or above the logger's threshold.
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

// Record is immutable after Logger.log builds it.
// Fields is a new slice that no caller can change.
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
	mu       sync.RWMutex // Write and Flush hold it to read; Close holds it to write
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

## 8. Entity and Communication Diagram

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

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `Encoder`: `TextEncoder`, `JSONEncoder` | stderr wants text and the file wants JSON. Each sink picks its encoder; the logger does not know about formats. |
| Strategy | `Sink`: `SyncSink`, `AsyncSink` | Where the write runs is a per-destination choice. stderr is cheap and runs inline; a file can stall and goes through a queue. |
| Adapter | `Output`: `RotatingFile`, `Stream` | The sinks see three methods. Tests replace the disk with a buffer, and `Stream` makes stderr look like a file. |
| Prototype | `Logger.With` | A child logger is a copy with more fields. Request code adds context without a lock and without a change to the parent. |
| Registry | `Registry` | One owner for level rules, so `SetLevel` reaches every logger with that name prefix. |
| Null Object | `Off` threshold | A muted logger keeps the same API. Callers do not check for nil. |

### SOLID in This Design

**Single Responsibility:** `Logger` changes when the call API changes; an `Encoder` changes with a format; `AsyncSink` changes with queue and overflow rules; `RotatingFile` changes with file and failure rules; `Registry` changes with level configuration.

**Open/Closed:** a logfmt or protobuf format is a new `Encoder`. A syslog or network destination is a new `Output`. `Logger`, `Registry` and both sinks stay as they are.

**Liskov Substitution:** every `Encoder` appends exactly one record with one trailing newline and never fails. Every `Sink` copies what it needs before `Write` returns and returns `ErrClosed` after `Close`. Every `Output` treats one `Write` call as one record and makes `Close` idempotent.

**Interface Segregation:** `Encoder` has one method; `Output` is `io.Writer` plus `Sync` and `Close`. `Sink` is at risk: if stats such as `Dropped` or `Failed` move into it, `SyncSink` must fake them. Keep stats on the concrete types, or add a separate `Stats` interface.

**Dependency Inversion:** `Logger` holds `[]Sink`; sinks hold `Encoder` and `Output`. All of them are wired in `NewRegistry`, `NewSyncSink` and `NewAsyncSink`. No business method calls `os.OpenFile` except `RotatingFile`, which is the adapter.

## 10. Conceptual Foundations

### Level threshold

A threshold is one integer per logger name. A record passes when `record.Level >= threshold`. The levels are ordered, so one compare replaces a per-level handler chain. The check runs before the logger builds anything:

```go
func (l *Logger) Enabled(lv Level) bool { return lv >= Level(l.level.Load()) }

func (l *Logger) log(lv Level, msg string, fields []Field) {
	if !l.Enabled(lv) { // before any allocation or formatting
		return
	}
	// ...
}
```

The variadic `fields` slice stays on the caller's stack, so a disabled `log.Debug("x", F("k", 1))` allocates nothing (`TestLevelFilterSkipsBeforeBuildingRecord`). The call site can still allocate before the check: Go boxes a non-constant value into `any` on the heap when it can escape. zap avoids that with typed fields such as `zap.Int`, which keep an integer in a struct field instead of `any`. A field whose value is costly to compute also runs before the call. Guard it with `if log.Enabled(Debug) { ... }`.

### Dotted names

`Registry.resolve` walks up the name until it finds a rule:

```text
name: app.db.pool
  rules["app.db.pool"]?  no
  rules["app.db"]?       yes → Debug
name: app.dbx
  rules["app.dbx"]?      no
  rules["app"]?          no
  root                   → Warn        ("app.db" is not a dotted prefix of "app.dbx")
```

Each name has one `*atomic.Int32`, shared by every `Logger` with that name. `SetLevel` resolves all names again under the registry lock and stores the results. The hot path does one atomic load and no map lookup. Writes are rare (an operator command), reads happen on every call, so the cost goes to the write.

### Encode on the caller, write on the writer goroutine

An async sink can encode in two places. If the writer goroutine encodes, the record holds caller memory, such as a map in a field, until the writer reads it. The caller can change that map in the meantime: the log shows a later value, and `-race` reports a data race. So `AsyncSink.Write` encodes on the caller goroutine into a pooled buffer, and only bytes go on the queue. The caller pays for the encode, which is about a microsecond. The writer goroutine pays for the `write` syscall and any disk stall, which can be 10 to 100 ms.

## 11. External Inputs

The library meets the operating system at the `Output` boundary. Each OS signal becomes a typed call or state change:

| OS signal | Software event | Handler |
|---|---|---|
| `write` returns `ENOSPC` or `EIO` | Write error | `RotatingFile.fail`: Broken, fallback, retry timer |
| `rename` or `open` fails during rotation | Rotate error | `RotatingFile.fail` |
| SIGHUP after logrotate renames the file | Reopen request | `RotatingFile.Reopen` |
| Operator command or config reload | Level change | `Registry.SetLevel` |
| Process shutdown (`main` returns, SIGTERM) | Close request | `Registry.Close` |
| A slow disk or a full pipe on stderr | Long `Write` call | The writer goroutine waits; the queue absorbs the burst |

`Output` is the adapter. Production wires `RotatingFile` and `Stream{os.Stderr}`; tests wire a `bytes.Buffer` or the `gated` fake, which holds each `Write` until the test opens a gate. The app wires signals to the library in `main`:

```go
hup := make(chan os.Signal, 1)
signal.Notify(hup, syscall.SIGHUP)
go func() {
	for range hup {
		file.Reopen()
	}
}()
defer reg.Close() // drains every queue before main returns
```

> [!WARNING]
> `os.Exit` and `log.Fatal` skip deferred calls. Call `reg.Close()` before `os.Exit`, or the queued records are lost.

## 12. State Machine: AsyncSink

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

`Close` returns only after the Closing to Closed step, because it waits on `done`. A second `Close` also waits on `done` and returns nil.

## 13. Sub-Component Lifecycle: RotatingFile

The file is the only part that touches a disk, so it is the part that fails. A full disk, a deleted directory or a revoked permission must not crash the app, and must not make each call wait on a failed `open`. `RotatingFile` has its own state and a retry wait that doubles.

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

A failed first open returns an error from `OpenRotatingFile`. A bad path is a configuration error, and startup is the time to report it.

### Rotation with MaxBytes = 10, Backups = 2

Each line is 8 bytes, so two lines never fit in one file:

```text
write "a"   app.log: a                                    size 8
write "b"   8+8 > 10 → rotate
            ┌──────────────────────────────────────────┐
            │ close app.log                            │
            │ rename app.log.1 → app.log.2  (none yet) │
            │ rename app.log   → app.log.1             │
            │ open new app.log                         │
            └──────────────────────────────────────────┘
            app.log: b    app.log.1: a
write "c"   rotate        app.log: c    app.log.1: b    app.log.2: a
write "d"   rotate        app.log: d    app.log.1: c    app.log.2: b     ("a" is overwritten)
```

The loop shifts from the oldest backup down, so `rename` never overwrites a file that it still has to move. `TestRotateKeepsNewestBackups` checks this sequence.

### Disk failure, MinRetry = 1 s, MaxRetry = 4 s

```text
t=0s  write "one"    Open     file
      (directory deleted)
t=0s  write "two"    rotate: rename fails → Broken, retry = 1s, retryAt = 1s    fallback, lost 1
t=1s  write "three"  now ≥ retryAt, open fails → retry = 2s, retryAt = 3s       fallback, lost 2
t=2s  write "four"   now < retryAt                                              fallback, lost 3
      (directory back)
t=3s  write "five"   now ≥ retryAt, open ok → Open, retry = 0                   file
```

`TestBrokenFileUsesFallbackThenRecovers` runs these steps with a fake clock.

### Configuration limits

| Knob | Too low | Too high |
|---|---|---|
| `MaxBytes` | Many small files; rotation (two renames and an open) runs often. | One file is too large to open or ship quickly. |
| `Backups` | History is lost before anyone reads it. | Disk use grows; the disk fills and the file moves to Broken. |
| `MinRetry` | A failed disk gets an `open` call on almost every write. | A short failure keeps records on stderr longer than needed. |
| `MaxRetry` | Same as a low `MinRetry` during a long outage. | The file stays broken for minutes after the disk is back. |

### The file in the snapshot

`State()` and `Lost()` report the file's part of the health snapshot. A health endpoint shows `Broken` and the lost count, and an alert fires on `Broken`. `AsyncSink.Dropped()` and `Failed()` are the queue's part of the same snapshot.

## 14. Why Not the Naive Approach?

### Naive 1: Format first, check the level later

```text
log.Debug(fmt.Sprintf("row %v", row))       production level: Info
  Sprintf runs: reflection, one allocation        ~300 ns, 1-3 allocs
  logger checks level → Debug < Info → discard
10 Debug calls per request × 20k requests/s = 200k Sprintf calls/s, all discarded
```

**Fails because:** the caller pays the full format cost for records that nobody writes. Constant messages with typed fields and a level check before the record exists make the disabled call free.

### Naive 2: A chain of handlers, one for each level

```text
Error handler → Warn handler → Info handler → Debug handler
log.Info("x"): Error? no → Warn? no → Info? yes → write
               + each handler holds its own outputs
```

**Fails because:** the levels are ordered, so the chain only rebuilds `level >= threshold` with N pointer hops. It also couples "which records" with "where they go". A per-sink threshold, if needed, is one more integer on the sink.

### Naive 3: Write to the file under one global mutex on the caller goroutine

```text
16 request goroutines, 50k records/s total, normal write ~5 µs
t=0ms    G1 takes the mutex, write() → disk stall 50 ms
t=0-50ms G2..G16 wait on the mutex           15 goroutines × 50 ms = 750 ms of request time lost
         p99 request latency jumps by 50 ms
```

**Fails because:** disk latency becomes request latency, and one stall stops every goroutine that logs. The global mutex also serializes the encode work, which needs no lock.

### Naive 4: An unbounded queue, or one goroutine per record

```text
disk stalls 10 s at 50k records/s, 300 bytes each
unbounded slice:   500k records × 300 B = 150 MB of new heap, GC pauses grow
goroutine/record:  500k goroutines × ~4 KB stack = 2 GB; no order between records
```

**Fails because:** the cost of a slow disk becomes memory growth with no limit, and the process can die of OOM. A goroutine per record also loses FIFO order. A bounded queue makes the trade explicit: wait, or drop and count.

## 15. Chosen Algorithm: Visualised

`AsyncSink.Write` decides what happens to one record. The queue below has capacity 4.

### Case 1: The queue has room

```text
queue  [r1 r2 __ __]   Write(r3, Info)
       [r1 r2 r3 __]   send succeeds at once
```

**Result:** the caller pays the encode and one channel send, then returns. This is the normal path.

### Case 2: The queue is full, policy Block

```text
queue  [r1 r2 r3 r4]   Write(r5, Debug), policy Block
       caller waits ......... writer takes r1
       [r2 r3 r4 r5]   send succeeds
```

**Result:** no record is lost. The caller waits as long as the writer needs for one record. Back-pressure reaches the app.

### Case 3: The queue is full, policy DropBelowError, level below Error

```text
queue  [r1 r2 r3 r4]   Write(r5, Info), policy DropBelowError
       discard r5, dropped = 1, return at once
later  writer writes r1, then sees dropped = 1:
       WARN logging "records dropped: queue full" count=1
```

**Result:** the caller never waits for Debug, Info or Warn. The log shows the size of each gap.

### Case 4: The queue is full, policy DropBelowError, level Error

```text
queue  [r1 r2 r3 r4]   Write(e1, Error), policy DropBelowError
       caller waits ......... writer takes r1
       [r2 r3 r4 e1]
```

**Result:** Error records behave as in Case 2. The records that explain an incident are the last ones the library may lose.

### Case 5: The sink is closed

```text
closed = true          Write(r9, Error)
       return ErrClosed; nothing is encoded or queued
```

**Result:** a late call from a goroutine that outlives shutdown gets an error and cannot panic on a closed channel. `Logger` counts the error in `Registry.Errors`.

## 16. Chosen Algorithm: Code

```go
func (s *AsyncSink) Write(r Record) error {
	s.mu.RLock()
	defer s.mu.RUnlock()
	// Case 5
	if s.closed {
		return ErrClosed
	}
	// Encode now, on the caller's goroutine: the bytes are a snapshot of
	// every field value at the moment of the call.
	bp := s.pool.Get().(*[]byte)
	*bp = s.enc.Encode((*bp)[:0], r)
	e := entry{buf: bp}

	// Case 1
	select {
	case s.queue <- e:
		return nil
	default:
	}
	// Case 3
	if s.policy == DropBelowError && r.Level < Error {
		s.dropped.Add(1)
		s.total.Add(1)
		s.put(bp)
		return nil
	}
	// Case 2 and Case 4
	s.queue <- e
	return nil
}
```

The first `select` with `default` tries the send without a wait. Only a full queue reaches the policy check, so the common path has no branch on the policy.

## 17. Communication Protocol

```mermaid
sequenceDiagram
    participant C as Caller goroutine
    participant L as Logger
    participant A as AsyncSink.Write
    participant Q as queue (cap 1024)
    participant W as Writer goroutine
    participant O as RotatingFile
    C->>L: Info("start", F("path", "/orders"))
    L->>L: Enabled(Info), copy fields, build Record
    L->>A: Write(record)
    A->>A: RLock, encode into pooled buf
    A->>Q: send entry{buf}
    A-->>C: return (no disk I/O)
    W->>Q: receive entry
    W->>O: Write(buf)
    W->>W: return buf to pool, report drops
    C->>A: Flush()
    A->>Q: send entry{flush: ack}
    W->>Q: receive flush marker
    W->>O: Sync()
    W-->>C: ack ← Sync result
    C->>A: Close()
    A->>A: Lock, closed = true, close(queue), Unlock
    W->>Q: drain the rest
    W->>O: Sync(), Close()
    W-->>C: close(done)
```

The command type is `entry`. A record and a flush marker travel on the same channel, so a flush marker is behind every record sent before it. `Flush` needs no second channel and no counter.

```go
type entry struct {
	buf   *[]byte    // encoded record; nil for a flush marker
	flush chan error // non-nil for a flush marker; gets the Sync result
}
```

The queue capacity is 1024 entries. At 100k records/s, 1024 entries absorb a 10 ms disk stall with no wait and no drop. At 300 bytes a record, the full queue holds about 300 KB.

`Flush` sends a marker and waits for the answer. It holds the read lock only for the send, so `Close` can start while a `Flush` waits for its ack:

```go
func (s *AsyncSink) Flush() error {
	ack := make(chan error, 1)
	s.mu.RLock()
	if s.closed {
		s.mu.RUnlock()
		return ErrClosed
	}
	s.queue <- entry{flush: ack}
	s.mu.RUnlock()
	return <-ack
}
```

The writer goroutine is the only reader of the queue and the only caller of the output:

```go
func (s *AsyncSink) run() {
	defer close(s.done)
	for e := range s.queue { // ends when Close closes the queue and it is empty
		if e.flush != nil {
			s.reportDrops()
			e.flush <- s.out.Sync()
			continue
		}
		s.write(*e.buf)
		s.put(e.buf)
		s.reportDrops()
	}
	s.reportDrops()
	s.closeErr = errors.Join(s.out.Sync(), s.out.Close())
}
```

`Close` takes the write lock. Every sender holds the read lock for its whole send, so when `Close` has the lock, no send is in progress, and `close(queue)` cannot panic a sender:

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
	<-s.done
	return s.closeErr
}
```

A sender that waits in Case 2 holds the read lock, so `Close` waits for it. That wait ends, because the writer goroutine continues to drain the queue. Go's `RWMutex` stops new readers once a writer waits, so new `Write` calls after `Close` starts see `closed` and return `ErrClosed`.

**Why not a shared mutex around the output?** With a mutex, each caller does its own `write` syscall. At 50k records/s and 5 µs a write, the lock is held 25% of the time, and callers queue on it even with a fast disk. During a 50 ms stall every caller waits 50 ms. The channel gives the same single-writer order, and the caller waits only when 1024 records are already in front of it.

## 18. Concurrency Model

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

Shared state and its guard:

| State | Writer | Readers | Guard |
|---|---|---|---|
| A logger's level | `Registry.SetLevel` | every log call | `atomic.Int32` |
| `Registry.rules`, `loggers` | `SetLevel`, `Logger` | `SetLevel`, `Logger` | `Registry.mu` |
| `Logger.fields` | `With`, once, at creation | log calls | immutable after creation |
| `AsyncSink.closed`, the queue's open state | `Close` | `Write`, `Flush` | `AsyncSink.mu` (RW) |
| The output of an `AsyncSink` | the writer goroutine | none | one goroutine |
| `RotatingFile` fields | `Write`, `Reopen`, `Close` | `State`, `Lost` | `RotatingFile.mu` |

`RotatingFile` keeps a mutex, although its async sink calls it from one goroutine. `Reopen` comes from the SIGHUP goroutine, and a `SyncSink` can also wrap the file.

**Ownership invariant:** the `Output` of an `AsyncSink` is written by exactly one goroutine, the writer goroutine of that sink, and a `Record` is never changed after `Logger.log` builds it.

**Concurrency patterns:**

- Producer-consumer, in `AsyncSink` queue and writer goroutine: disk latency moves off the caller. The bounded queue makes the cost of a slow disk an explicit policy, not memory growth.

## 19. Key Design Decisions and Rejected Alternatives

### Encode on the caller goroutine

**Chosen:** `AsyncSink.Write` encodes into a pooled buffer before the send. Only bytes cross to the writer goroutine.

**Rejected: put the `Record` on the queue and encode on the writer goroutine.** A field that holds a map or a pointer is read later on another goroutine. The log shows a later value, and the race detector reports a data race.

### A bounded queue with a policy for each sink

**Chosen:** a 1024-entry channel. `Block` for an audit log; `DropBelowError` for the app log, with a Warn record for each gap.

**Rejected: an unbounded queue.** A long stall turns into heap growth and an OOM kill, which loses every record.

**Rejected: always drop when full.** The Error records that explain an incident are the ones that arrive in a burst, when the queue is full.

### An atomic level for each name

**Chosen:** `Registry` keeps one `*atomic.Int32` per name and stores new values on `SetLevel`.

**Rejected: resolve the dotted name on every call.** That is a map lookup and a string walk on the hot path, under a lock.

**Rejected: copy the level into each `Logger` at creation.** A level change would not reach loggers that already exist, which are most of them.

### Errors never reach the caller

**Chosen:** a log call returns nothing. Sink errors increment `Registry.Errors`; the file falls back to stderr.

**Rejected: return an error from `Info`.** Nobody checks it, and no caller can do better than the library about a full disk.

**Rejected: panic on a write error.** A logging failure takes down a service that was otherwise healthy.

### Close under a write lock, sends under a read lock

**Chosen:** `RWMutex`: senders hold the read lock for the send; `Close` takes the write lock, sets `closed`, then closes the channel.

**Rejected: a `quit` channel in a `select` with the send.** If both cases are ready, `select` picks one at random. A record can enter the buffer after the writer's last drain and is lost with no error.

**Rejected: `recover` from the panic of a send on a closed channel.** It hides the race, and the record is still lost.

### Size rotation inside the library

**Chosen:** `RotatingFile` rotates by size and also exposes `Reopen` for logrotate.

**Rejected: only external rotation with copy and truncate.** Records written between the copy and the truncate are lost, and the file offset can leave a hole of zero bytes.

## 20. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| A disabled `log.Debug` in a hot loop | `Enabled` returns first; the library allocates nothing, tested with `testing.AllocsPerRun`. A non-constant value boxed into `any` can still allocate at the call site. |
| A field value is costly to compute | The caller guards it with `if log.Enabled(Debug)`. The library cannot skip an argument that is already evaluated. |
| The caller reuses its `[]Field` slice after the call | `log` copies the fields into a new slice. `TestRecordDoesNotAliasCallerSlice` changes the slice afterwards. |
| Two children of one parent call `With` | The full slice expression `fields[:n:n]` forces a copy, so neither child overwrites the other's field. |
| A message contains `\n2026 ERROR fake` | `TextEncoder` quotes the message; `JSONEncoder` escapes `\n`. One record is one line. |
| A field value is a channel or `NaN` | `json.Marshal` fails, so the encoder writes `fmt.Sprint(v)` as a string. The record is not lost. |
| A rule on `app.db` and a logger named `app.dbx` | `resolve` walks by dots, so `app.dbx` does not match. |
| `SetLevel("app", Off)` while `app.db` has a rule | The closer rule wins, so `app.db.pool` still writes. |
| The disk stalls and the queue fills | `DropBelowError` drops Debug, Info and Warn and counts them. Error waits. `Block` waits for all. |
| 8 goroutines write while another calls `Close` | Each `Write` succeeds or returns `ErrClosed`; no panic. Tested under `-race`. |
| `Flush` while other goroutines write | The marker follows every record sent before `Flush`. Later records can land after it. |
| `os.Exit(1)` after an error | Deferred `Close` does not run. Call `reg.Close()` first. |
| `Close` called two times | The second call waits on `done` and returns nil. |
| The log directory is deleted | Rotation fails; Broken; records go to stderr; reopen after 1 s, 2 s, 4 s. |
| logrotate renames the file | Records go to the old inode until SIGHUP calls `Reopen`. |
| One record is larger than `MaxBytes` | The guard `size > 0` writes it to an empty file, so rotation cannot loop. |
| One 1 MB record | Its buffer is not returned to the pool (cap > 64 KB), so the pool does not keep 1 MB slices. |
| The writer goroutine hangs in `write` (NFS) | `Block` callers wait as well. With `DropBelowError`, only Error calls wait. A `Close` timeout is an extension. |

## 21. Extension Points

| Extension | What changes |
|---|---|
| A new format such as logfmt | A new `Encoder`. Sinks and `Logger` do not change. |
| syslog, journald or a network collector | A new `Output`. Put it behind an `AsyncSink`, so network latency stays off the caller. |
| Rotation by time (daily files) | A new rule in `RotatingFile`: rotate when the day of `Now()` changes. `Output` does not change. |
| Sampling (first 100 per second, then 1 in 100) | A `SamplingSink` that wraps a `Sink` and counts by message per second. `Logger` does not change. |
| A per-sink threshold (Debug to file, Warn to stderr) | A `LevelSink` wrapper that checks `r.Level` before it calls the inner `Sink`. |
| A general filter (by field, by message) | A `Filter` interface with `Allow(Record) bool`, checked in a wrapper `Sink`. |
| Caller file and line | `Logger.log` calls `runtime.Caller(2)` when a registry option is on, and adds a `Record.Caller` field. It costs about 1 µs. |
| Trace ID from `context.Context` | `Logger.InfoContext(ctx, ...)` reads the trace ID and adds it as a `Field`. |
| `Close` with a deadline | `AsyncSink.CloseTimeout(d)`: stop the wait on `done` after `d` and report the count still queued. |
| Records that redact secrets | A `Redactor` step in the `Encoder` that masks keys such as `password` or `token`. |

## 22. Staff-Level Summary

```text
CALL     Logger.Info ──► Enabled? (atomic load)              Null object: Off; one load when disabled
            │ yes
            ▼
         build Record (copy fields)                          Prototype: With; Record is immutable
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

1. **Free when off.** For a record below the threshold, the library does one atomic load, allocates nothing and formats nothing.
2. **Immutable record.** A `Record` and its bytes never change after the call returns; an async sink queues bytes, not caller memory.
3. **Single writer.** The output of an `AsyncSink` is written by exactly one goroutine, so records keep FIFO order per sink.
4. **No silent loss.** A dropped record is counted and reported in the log; an Error record is never dropped; `Close` drains every queued record.
5. **No panic on shutdown.** No goroutine sends on a closed queue; a late `Write` returns `ErrClosed`.
6. **Logging never fails the app.** A disk error moves the file to Broken and records go to the fallback; no log call returns an error or panics.
7. **One record, one line.** Each `Output.Write` call gets exactly one whole record, and encoders escape newlines.

### Sources

- [Go `log/slog` package](https://pkg.go.dev/log/slog): the `Handler` and `Record` model, and the `Enabled` check before a record is built.
- [Uber zap: performance notes](https://github.com/uber-go/zap#performance): typed fields, encode once per sink, and zero allocations on the disabled path.
- [lumberjack](https://github.com/natefinch/lumberjack): size-based rotation with numbered backups for Go.
- [Log4j 2 Async Appender](https://logging.apache.org/log4j/2.x/manual/appenders/delegating.html#AsyncAppender): the bounded queue and its full-queue policy.
