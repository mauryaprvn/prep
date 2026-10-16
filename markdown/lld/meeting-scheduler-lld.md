# Meeting Scheduler LLD

## Interview Positioning

Meeting Scheduler is a deceptively dense LLD. On the surface it looks like
"intervals + a notify call". A staff-level interviewer is actually probing five
orthogonal axes at once:

- **Interval algebra under concurrency.** Two organizers trying to book the same
  room at overlapping times must end with exactly one winner. The naive "read
  list, check overlap, append" is a textbook lost-update race.
- **Recurrence and exceptions.** A daily standup with one cancelled Friday and a
  rescheduled Tuesday cannot be modelled as a list of N rows. The right model is
  a *recurrence rule plus a sparse override map*, and you have to materialise
  concrete occurrences on demand without storing them all.
- **Time zones and DST.** "Lunch every weekday at 12:30" is a local-clock rule,
  not a UTC offset. When DST shifts, the rule must still fire at 12:30 in the
  organizer's zone. Storing UTC alone silently corrupts repeating events.
- **Conflict detection performance.** Per-attendee free/busy across N attendees
  and M rooms over a date range cannot be a linear scan per request. Interval
  trees, segment indexing, or sorted-set merges are required to keep p99 in
  check.
- **Notification fan-out.** The booking commit must not be coupled to email,
  SMS, push, Slack, or calendar-sync delivery. Failure of any one channel must
  not roll back the meeting. This is where Observer plus Command (with at-least
  once retry) actually earns its keep.

The staff-level signal is not "I added an Observer pattern". It is naming
ownership precisely:

> **Room inventory owns the room's interval set, the meeting aggregate owns
> attendee status, and the notification dispatcher owns delivery — and none of
> them block on each other.**

The shallow answer puts `List<Meeting>` on a `User`, scans linearly for
conflicts, and fires emails inside the booking transaction. The rigorous answer
separates *commit* from *deliver*, models recurrence as a generator, and proves
double-booking is impossible by structure, not by lock.

---

## What Are We Designing?

An in-process meeting scheduler service that supports:

- Creating, updating, cancelling **one-time** and **recurring** meetings.
- Booking optional physical or virtual **rooms** with capacity.
- Adding/removing **attendees**, with RSVP states (accepted, declined,
  tentative, no-response).
- **Conflict detection** for any attendee or room over an arbitrary window.
- **Free/busy** lookups and **find-a-slot** queries (the "next 30-minute slot
  where Alice, Bob, and Room-7 are all free between 9am–6pm").
- **Notifications** on create, update, cancel, and reminder events through
  pluggable channels (email, push, in-app, calendar sync).
- **Timezones** stored per-user and per-meeting, with correct DST behavior for
  recurring events.

Not in scope: federated calendar protocols (CalDAV/Exchange wire format),
end-to-end encryption, video-call provisioning, billing, distributed multi-
region replication, mobile UX. Those are HLD or product concerns.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| Single process or distributed service? | Single process means in-memory repositories and `sync` primitives suffice. Distributed adds row-versioning, leases, and a transactional outbox for notifications. |
| Are meetings minute-aligned or to-the-second? | Minute alignment lets us use `uint32` minute offsets and a TreeMap by minute. Second granularity forces full `time.Time` keys. |
| Do recurring meetings have a hard cap? | Without `UNTIL` or `COUNT`, recurrence is infinite — must be materialised lazily by a generator, never stored as rows. |
| Are recurring exceptions allowed (skip Friday, reschedule Tuesday)? | Yes → need EXDATE and per-instance overrides keyed by `(seriesId, originalStart)`. |
| Is the room calendar authoritative or advisory? | Authoritative means the room's interval set is the conflict source of truth; advisory means rooms are tags and conflict is computed per attendee. |
| Can a user attend two meetings at once? | If yes (large-org reality), per-user conflict is a warning, not a reject. If no, it is a hard constraint and must be enforced atomically. |
| Are reminders configured per-meeting or per-user? | Per-meeting reminders are values on the meeting; per-user defaults live on `UserPreferences` and merge at dispatch time. |
| What is the largest realistic time window for a free/busy query? | A month of 5-minute slots = 8640 slots. An interval tree per attendee/room is essential to keep this under 10ms. |
| Notifications synchronous or async? | Synchronous-in-commit risks blocking the booker on SMTP. Async via outbox + worker decouples the commit from delivery and lets us retry. |
| RSVP changes — do they re-notify everyone? | Usually no; only organizer gets a digest. Otherwise we storm the inbox. |

**Assumptions for this design:** single process, minute-aligned, recurrence
with EXDATE + per-instance overrides supported, room calendar is authoritative,
a user **may** attend overlapping meetings (we warn but do not block), reminders
are per-meeting with per-user defaults, notifications are committed via an
in-memory outbox and dispatched asynchronously with retry.

---

## How We Derive the Entities

Start from the problem-domain nouns and filter aggressively. The filter step
is where staff-level modeling shows: collapsing "email" into a notification
*channel*, or "reminder" into a *scheduled command*, signals that we model
software intent and not surface vocabulary.

**Step 1 — Nouns from the problem statement:**

> Meeting, organizer, attendee, user, room, calendar, slot, interval,
> recurrence, occurrence, exception, RSVP, notification, reminder, email,
> push, conflict, free-busy, timezone, booking.

**Step 2 — Filter the nouns.**

| Noun | Keep? | Reason |
|---|---:|---|
| Meeting | Yes (aggregate root) | Owns title, organizer, time, attendees, recurrence rule, location. The transaction boundary. |
| Organizer | Collapsed into `Meeting.organizerId` | Just a role of `User`. |
| Attendee | Yes (value type) | Pairs a `UserId` with an `RsvpStatus`. Not a separate entity — has no lifecycle without the meeting. |
| User | Yes | Has identity, time zone, default reminder preferences. |
| Room | Yes | Bookable resource with capacity and an interval set. Has its own conflict surface. |
| Calendar | Collapsed | A "calendar" is a query view over meetings where the user is organizer or attendee. Not an entity, not a table. |
| Slot / Interval | Yes (value type) | Immutable `[start, end)` half-open pair. The unit of conflict checking. |
| Recurrence | Yes (value type) | An RFC 5545 RRULE plus EXDATE and RDATE sets. Pure data. |
| Occurrence | Materialised on demand | A *(seriesId, originalStart)* projection. Stored only if overridden. |
| Exception / override | Yes | A delta meeting keyed by series + originalStart that supersedes the rule for one occurrence. |
| RSVP | Enum on `Attendee` | Not its own type. |
| Notification | Yes | An outbound event with a channel and a payload. |
| Reminder | Yes | A `ScheduledCommand` (fire at T-15min). Not a separate aggregate. |
| Email / push / SMS | Adapter | Channels are pluggable implementations of `NotificationChannel`. |
| Conflict | Operation result | Not an entity. The return type of `Detector.Check`. |
| Free-busy | Query | A read-side operation, not a stored entity. |
| Timezone | Value type | An IANA name string with conversion methods. |

**Step 3 — One responsibility per surviving entity:**

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
SchedulerService      -> orchestrate book/update/cancel and route queries
MeetingRepository     -> persist and load meeting aggregates by id
RoomRepository        -> persist rooms and their bookings
UserRepository        -> persist users and timezone preferences
ConflictDetector      -> answer "does this interval clash on these calendars"
OccurrenceGenerator   -> materialise concrete occurrences from a recurrence rule
NotificationDispatcher-> deliver notifications via channels, with retry
Clock                 -> single source of "now"; injectable for tests
Meeting               -> aggregate: title, organizer, intervals, attendees,
                         recurrence, version
Room                  -> resource: capacity, interval set, location
User                  -> identity: id, name, email, timezone, reminder defaults
Interval              -> immutable [start, end) value
Recurrence            -> RRULE + EXDATE + RDATE
Attendee              -> (UserId, RsvpStatus) value
Notification          -> (channel, recipient, payload, attempt) value
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
|---|---|---|
| **Strategy** | `ConflictDetector` and `AllocationPolicy` | The "is this booking allowed?" question has multiple valid policies: strict (no overlap on any attendee), permissive (warn only), or room-only. Each is a swap of strategy without touching `SchedulerService`. |
| **Observer** | `NotificationDispatcher` | Multiple delivery channels (email, push, in-app, calendar sync) react to the same `MeetingEvent`. The publisher does not know how many or which subscribers exist. |
| **Command** | `Booking`, `Cancel`, `Reschedule`, `Reminder` | Each booking operation is reified as an immutable command, enqueued to the per-room or per-user worker, and made idempotent by a `commandId`. Reminders are commands scheduled into a delay queue. |
| **Factory** | `OccurrenceGenerator.NextOccurrences(rule, from, to)` | Producing concrete occurrences from an RRULE is the canonical factory: rule in, materialised meetings out. Keeps the recurrence engine isolated from storage. |
| **Composite** | `Recurrence = RRULE - EXDATE + RDATE` | Composes a base rule with positive and negative date sets. Each piece is independently testable and serialisable. |
| **Template Method** | `BookingPipeline.Run` | The booking flow has a fixed skeleton: validate → detect conflict → allocate → persist → publish. Subclasses (e.g. `TentativeBookingPipeline`) override individual steps. |
| **Repository** | `MeetingRepository`, `RoomRepository`, `UserRepository` | Hides the storage choice from the domain. In tests we wire in-memory fakes; in production we swap a SQL store without touching the aggregate. |
| **Optimistic Concurrency** | `Meeting.version`, CAS on save | Conflict between two organizers editing the same series is detected at write time without holding a lock across the user's think time. |

### SOLID in This Design

- **SRP.** Each type changes for exactly one reason. `Meeting` changes when
  meeting state shape changes. `ConflictDetector` changes when the rules of
  overlap change. `NotificationDispatcher` changes when channels or retry
  policy changes. Crucially, the repository never changes when a notification
  channel changes — these are decoupled.
- **OCP.** Adding a new notification channel (e.g. WhatsApp) requires writing
  one new struct implementing `NotificationChannel` and registering it at
  construction time. No existing code is edited. Same for a new conflict
  strategy — implement `ConflictDetector` and wire it in.
- **LSP.** Every `NotificationChannel` must satisfy: *(1) `Deliver` is
  idempotent on `(notification.Id, channel)` — repeated calls with the same id
  yield the same external state. (2) `Deliver` returns a typed error
  distinguishing retryable transport failures from permanent recipient
  errors.* Any implementation that violates this corrupts the retry loop.
- **ISP.** `MeetingRepository` is deliberately split into `Reader`
  (`Find`, `FindByUser`, `FindInRange`) and `Writer` (`Save`, `Delete`). The
  conflict detector takes only `Reader`; the booking pipeline takes both. This
  prevents the query path from accidentally calling `Save`.
- **DIP.** `SchedulerService` never constructs a clock, repository, channel, or
  generator. All five are injected via interfaces at construction time. The
  composition root is the single place that picks concrete implementations.

---

## Core Types

### Primitives and Enums

```go
type (
    MeetingID    string
    SeriesID     string
    UserID       string
    RoomID       string
    CommandID    string // idempotency key
)

type RsvpStatus uint8

const (
    RsvpNoResponse RsvpStatus = iota
    RsvpAccepted
    RsvpDeclined
    RsvpTentative
)

type MeetingStatus uint8

const (
    StatusProposed MeetingStatus = iota
    StatusConfirmed
    StatusCancelled
    StatusCompleted
)

type ConflictSeverity uint8

const (
    NoConflict ConflictSeverity = iota
    SoftConflict // attendee double-booked; warn
    HardConflict // room double-booked; reject
)

type Frequency uint8

const (
    FreqNone Frequency = iota
    FreqDaily
    FreqWeekly
    FreqMonthly
    FreqYearly
)
```

### Value Types (immutable)

```go
// Interval is a half-open [start, end) range. Both endpoints are stored as
// UTC instants; the originating timezone lives separately on the meeting.
type Interval struct {
    Start time.Time // UTC
    End   time.Time // UTC, strictly after Start
}

func (i Interval) Overlaps(o Interval) bool {
    // half-open: meetings that touch at the boundary do NOT conflict
    return i.Start.Before(o.End) && o.Start.Before(i.End)
}

// Recurrence is a complete recurrence specification: a base rule, plus
// positive RDATE additions and negative EXDATE exclusions. All dates are
// the *local* start time in the meeting's timezone, stored as RFC3339.
type Recurrence struct {
    Freq      Frequency
    Interval  int            // every N freq units; 1 if zero
    ByWeekday []time.Weekday // for WEEKLY
    Until     *time.Time     // UTC end of series; nil = open-ended
    Count     int            // 0 = open-ended
    ExDates   []time.Time    // local-time exclusions
    RDates    []time.Time    // local-time additions
}

type Attendee struct {
    UserID   UserID
    Status   RsvpStatus
    Optional bool
}

type Notification struct {
    ID         string       // stable; same on retry
    Channel    string       // "email", "push", "in_app", ...
    Recipient  UserID
    Payload    []byte
    Attempt    int
    NotBefore  time.Time    // for reminders / backoff
}
```

### Interfaces

```go
// Clock is the sole source of "now". Production wires a wall clock; tests
// wire a deterministic fake.
type Clock interface {
    Now() time.Time
}

// MeetingReader is the read side of the meeting repository.
// Called by ConflictDetector and free/busy queries; never by writers.
type MeetingReader interface {
    Find(id MeetingID) (*Meeting, error)
    FindByUserInRange(uid UserID, window Interval) ([]*Meeting, error)
    FindByRoomInRange(rid RoomID, window Interval) ([]*Meeting, error)
}

// MeetingWriter is the write side. Save is a CAS on (id, version).
type MeetingWriter interface {
    Save(m *Meeting) error // returns ErrStaleVersion on CAS miss
    Delete(id MeetingID) error
}

// ConflictDetector answers "is this interval bookable?" for a given proposed
// meeting. Strategy interface — pluggable per organization policy.
type ConflictDetector interface {
    Check(proposed *Meeting) ConflictReport
}

// OccurrenceGenerator materialises occurrences from a recurrence rule.
// Pure function of (rule, window) — no I/O.
type OccurrenceGenerator interface {
    Expand(seriesStart time.Time, tz *time.Location, rule Recurrence,
        window Interval) []time.Time
}

// NotificationChannel is the boundary to one delivery transport.
// Implementations must be idempotent on Notification.ID and must
// distinguish retryable transport errors from permanent ones.
type NotificationChannel interface {
    Name() string
    Deliver(n Notification) error // ErrTransient or ErrPermanent
}

// NotificationDispatcher publishes meeting events to subscribed channels.
// Owned by the scheduler; consumed by no domain code.
type NotificationDispatcher interface {
    Publish(evt MeetingEvent)
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% ── Interfaces ─
    class Clock {
        <<interface>>
        +Now() time.Time
    }
    class MeetingReader {
        <<interface>>
        +Find(id MeetingID) Meeting
        +FindByUserInRange(uid UserID, w Interval) []Meeting
        +FindByRoomInRange(rid RoomID, w Interval) []Meeting
    }
    class MeetingWriter {
        <<interface>>
        +Save(m Meeting) error
        +Delete(id MeetingID) error
    }
    class ConflictDetector {
        <<interface>>
        +Check(proposed Meeting) ConflictReport
    }
    class OccurrenceGenerator {
        <<interface>>
        +Expand(start time.Time, tz Location, rule Recurrence, w Interval) []time.Time
    }
    class NotificationChannel {
        <<interface>>
        +Name() string
        +Deliver(n Notification) error
    }
    class NotificationDispatcher {
        <<interface>>
        +Publish(evt MeetingEvent) void
    }

    %% ── Concrete classes ─
    class SchedulerService {
        -reader MeetingReader
        -writer MeetingWriter
        -rooms RoomRepository
        -users UserRepository
        -detector ConflictDetector
        -gen OccurrenceGenerator
        -dispatcher NotificationDispatcher
        -clock Clock
        +Book(cmd BookCommand) (MeetingID, error)
        +Reschedule(cmd RescheduleCommand) error
        +Cancel(cmd CancelCommand) error
        +Rsvp(cmd RsvpCommand) error
        +FindSlot(q SlotQuery) []Interval
        +FreeBusy(uid UserID, w Interval) []Interval
    }
    class IntervalTreeDetector {
        -reader MeetingReader
        +Check(proposed Meeting) ConflictReport
    }
    class RRuleGenerator {
        +Expand(start time.Time, tz Location, rule Recurrence, w Interval) []time.Time
    }
    class OutboxDispatcher {
        -outbox chan~Notification~
        -channels []NotificationChannel
        +Publish(evt MeetingEvent) void
        -worker() void
    }
    class EmailChannel {
        -smtp SMTPClient
        +Name() string
        +Deliver(n Notification) error
    }
    class PushChannel {
        -apns APNSClient
        +Name() string
        +Deliver(n Notification) error
    }
    class InMemoryMeetingRepo {
        -mu sync.RWMutex
        -byId map~MeetingID, Meeting~
        -byRoom map~RoomID, IntervalTree~
        -byUser map~UserID, IntervalTree~
        +Find(id MeetingID) Meeting
        +Save(m Meeting) error
        +Delete(id MeetingID) error
    }

    %% ── Value / immutable types ─
    class Meeting {
        +ID MeetingID
        +SeriesID SeriesID
        +Title string
        +OrganizerID UserID
        +RoomID RoomID
        +TZ Location
        +BaseInterval Interval
        +Recurrence Recurrence
        +Attendees []Attendee
        +Reminders []time.Duration
        +Status MeetingStatus
        +Version uint64
    }
    class Room {
        +ID RoomID
        +Name string
        +Capacity int
        +Location string
    }
    class User {
        +ID UserID
        +Email string
        +TZ Location
        +DefaultReminders []time.Duration
    }
    class Interval {
        +Start time.Time
        +End time.Time
        +Overlaps(o Interval) bool
    }
    class Recurrence
    class Attendee
    class ConflictReport {
        +Severity ConflictSeverity
        +Reasons []ConflictReason
    }
    class Notification
    class MeetingEvent {
        +Kind EventKind
        +MeetingID MeetingID
        +ChangedAt time.Time
    }

    %% ── Realizations ─
    IntervalTreeDetector ..|> ConflictDetector
    RRuleGenerator ..|> OccurrenceGenerator
    OutboxDispatcher ..|> NotificationDispatcher
    EmailChannel ..|> NotificationChannel
    PushChannel ..|> NotificationChannel
    InMemoryMeetingRepo ..|> MeetingReader
    InMemoryMeetingRepo ..|> MeetingWriter

    %% ── Aggregations / dependencies ─
    SchedulerService o-- "1" MeetingReader
    SchedulerService o-- "1" MeetingWriter
    SchedulerService o-- "1" ConflictDetector
    SchedulerService o-- "1" OccurrenceGenerator
    SchedulerService o-- "1" NotificationDispatcher
    SchedulerService o-- "1" Clock
    OutboxDispatcher o-- "*" NotificationChannel
    IntervalTreeDetector o-- "1" MeetingReader
    Meeting *-- "1" Interval
    Meeting *-- "1" Recurrence
    Meeting *-- "*" Attendee
    SchedulerService ..> Meeting
    SchedulerService ..> ConflictReport
    OutboxDispatcher ..> Notification
    OutboxDispatcher ..> MeetingEvent
```

---

## Conceptual Foundations Needed Before Behavior

### What Is Interval Algebra and Why It Matters

Conflict detection is the operational core of this design, and "do two intervals
overlap?" looks trivial — until you have to do it 50,000 times per request for
a 30-attendee, 30-day free/busy query. Three properties of the model are
load-bearing:

1. **Half-open intervals `[start, end)`.** Two meetings that touch at the
   boundary (10:00–11:00 and 11:00–12:00) do *not* conflict. If you use closed
   intervals you get spurious conflicts every hour-mark. Every overlap check in
   this design uses `i.Start.Before(o.End) && o.Start.Before(i.End)`. Note the
   strict `Before` — equality at the boundary is non-overlap.
2. **Single canonical clock.** All intervals are stored as UTC instants. The
   originating timezone is metadata on the meeting (so we can render
   "12:30 local" correctly across DST), but conflict math runs in UTC where
   monotonicity is guaranteed.
3. **Indexed, not scanned.** For N stored meetings and a query interval, the
   naive answer is O(N). The right data structure is an **interval tree** (or,
   in many production codebases, a per-resource `TreeMap[start] -> end`
   keyed by start). Both reduce per-query work to O(log N + K) where K is the
   number of intersecting intervals.

### What Is a Recurrence Rule

A recurrence rule is *not* a list of dates. It is a generator function. The
canonical form is RFC 5545 RRULE: `FREQ=WEEKLY;BYDAY=MO,WE,FR;UNTIL=...`. The
implementation is a stateless function:

```
expand(seriesStart, tz, rule, window) -> []time.Time
```

The output is the set of *local* start times inside `window`, with EXDATEs
removed and RDATEs added, then converted to UTC. The key staff-level decision
is to never *store* expansions. Reasons:

- Infinite series (no `UNTIL` / `COUNT`) cannot be stored as rows.
- A series of 500 weekly occurrences with 3 overrides is 500 rows of mostly
  identical data. Drift between rule and storage is a class of bug.
- An organizer editing the series ("all future Mondays move to 10am") becomes
  a single rule update, not a 200-row UPDATE.

Overrides are stored as **delta meetings** keyed by `(seriesId, originalStart)`
and short-circuit the generator at expansion time.

### What Is an Outbox

The booking commit and the notification delivery are two different reliability
problems. The commit needs ACID — at most one meeting can win the room. The
delivery needs at-least-once with retry — email or push may be down. Coupling
them is a known anti-pattern: if SMTP times out inside the commit, either the
booking is rolled back (frustrating user) or the email never goes out
(silent loss).

The **transactional outbox** decouples them. In the same transaction as
`meetings.Save`, we append an `outbox` row. A background worker drains the
outbox, calls each registered `NotificationChannel`, and on transient failure
re-enqueues with exponential backoff. The booking commit returns success the
moment the outbox row is durable; the user is never blocked on SMTP.

In this single-process LLD the outbox is a buffered channel and a `sync.Map` of
in-flight ids. The interface contract (idempotent delivery, typed errors) is
the same as a SQL-backed implementation, so the storage swap is mechanical.

---

## External Inputs to the System

The scheduler has three external boundaries. Each is an interface so tests can
substitute deterministic fakes.

| Boundary | Interface | Production impl | Test impl |
|---|---|---|---|
| Wall clock | `Clock` | `realClock` (`time.Now()`) | `fakeClock` (incrementing on demand) |
| Storage | `MeetingReader/Writer` | `SQLMeetingRepo` | `InMemoryMeetingRepo` |
| Delivery | `NotificationChannel` | `EmailChannel`, `PushChannel`, `SlackChannel` | `RecordingChannel` (captures into a slice) |

Reminders are scheduled commands, not external inputs. They live in a delay
queue inside the dispatcher and fire when `Clock.Now() >= notification.NotBefore`.
In tests, the fake clock's `Advance(d)` method drains all reminders due by then
deterministically.

---

## Core State Machine: Meeting Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Proposed: Book(cmd)
    Proposed --> Confirmed: [hardConflict==false]\n/ persist + publish Created
    Proposed --> [*]: [hardConflict==true]\n/ return ErrRoomDoubleBooked
    Confirmed --> Confirmed: Reschedule(cmd) [conflict free]\n/ persist + publish Updated
    Confirmed --> Cancelled: Cancel(cmd)\n/ persist + publish Cancelled
    Confirmed --> Completed: [Now >= End]\n/ persist (no publish)
    Cancelled --> [*]
    Completed --> [*]
```

Key invariants on the FSM:

- `Proposed` is a transient in-memory state inside `SchedulerService.Book`. It
  is never persisted with that status; a meeting that fails conflict detection
  is dropped without a save.
- `Cancelled` and `Completed` are terminal. Reschedule on a terminal meeting
  returns `ErrTerminalMeeting`.
- The `Confirmed -> Completed` edge is driven by a scanner that runs every
  minute on `Clock.Now()`. It does *not* publish a notification (no one wants
  "your meeting has ended" spam); it exists only to make the read model
  consistent with reality.

A reschedule that changes the time is implemented as `Confirmed -> Confirmed`
with re-running of conflict detection and re-issue of a `MeetingUpdated`
event — *not* as Cancel + Book, which would lose the meeting id and break
attendee references.

---

## Sub-Component Lifecycle: Recurring Series Expansion

The recurrence engine is the single most fault-prone surface in this design.
Bugs here are silent (an attendee sees a meeting on Tuesday when the organizer
moved it to Wednesday) and time-sensitive (a DST transition silently shifts a
weekly standup by one hour). It deserves its own state diagram and walkthrough.

```mermaid
stateDiagram-v2
    [*] --> ParseRule
    ParseRule --> Iterate: [valid]
    ParseRule --> [*]: [invalid] / return parse error
    Iterate --> EmitCandidate: next local-time tick
    EmitCandidate --> CheckEXDATE
    CheckEXDATE --> Iterate: [excluded] / skip
    CheckEXDATE --> CheckOverride: [not excluded]
    CheckOverride --> EmitOverride: [override exists] / yield override.Interval
    CheckOverride --> EmitBase: [no override] / yield rule.tick
    EmitOverride --> Iterate
    EmitBase --> Iterate
    Iterate --> [*]: [tick > window.End or count reached]
```

**Normal-path walkthrough (weekly standup, no overrides, query window = next
14 days):**

```
[ParseRule] rule = FREQ=WEEKLY;BYDAY=MO;TZ=America/Los_Angeles
[Iterate]   seed = 2026-05-18 09:30 PT  (next Monday)
[EmitCand]  candidate = 2026-05-18 09:30 PT
[CheckEX]   not in EXDATE -> pass
[CheckOvr]  no override   -> emit base
[Iterate]   candidate = 2026-05-25 09:30 PT
[CheckEX]   not in EXDATE -> pass
[CheckOvr]  no override   -> emit base
[Iterate]   candidate = 2026-06-01 09:30 PT > window.End -> stop
output:     [05-18 16:30 UTC, 05-25 16:30 UTC]
```

**DST-transition walkthrough (US DST ended 2025-11-02; query crosses it):**

```
seed = 2025-10-27 09:30 PT (PDT, UTC-7)  -> 16:30 UTC
next = 2025-11-03 09:30 PT (PST, UTC-8)  -> 17:30 UTC   <-- UTC shifts
next = 2025-11-10 09:30 PT (PST, UTC-8)  -> 17:30 UTC
```

The candidate tick stays at 09:30 **local** time. The UTC instants shift by
one hour because the offset changed. If we had stored the seed as a UTC offset
(e.g. `09:30 -0700`) and added a constant 7 days in UTC, the rule would fire
at 08:30 PT after DST ended — a silent corruption. This is exactly the bug the
Nylas RRULE post warns about.

**Override walkthrough (Friday 11/07 standup is cancelled, Monday 11/10 moved
to 10am):**

```
seed       = 2025-11-03 09:30 PT
overrides  = {
    (series, 2025-11-07 09:30 PT): cancelled,
    (series, 2025-11-10 09:30 PT): newInterval=10:00–10:30 PT,
}

[Iterate] 2025-11-03 -> no override -> emit base 09:30
[Iterate] 2025-11-07 -> override.cancelled -> skip
[Iterate] 2025-11-10 -> override.newInterval -> emit 10:00 PT
```

The override store is keyed by `originalStart` (not `currentStart`) so the
organizer can move an instance multiple times without losing identity.

Configurable knobs:

| Knob | Default | Too low | Too high |
|---|---|---|---|
| Max occurrences per expand | 1000 | Long-range queries truncate silently | OOM on infinite series |
| Window cap | 18 months | Calendar UI can't show a year | Quadratic blowup on conflict checks |
| Override map fan-out cap | 500 | Reject legitimate rescheduling | Series degenerates into a row list |

---

## Why Not a Simple/Naive Approach?

Each room and each person has a calendar. When someone books a meeting, the scheduler must refuse it if the room or an attendee already has a meeting at that time. The check must be fast, and two bookings in the same second must not both get the same room.

### Naive: scan all meetings on every book

**Problem:** Bob books room 7 from 10:00 to 11:00. The scheduler must refuse if room 7, or anyone that Bob invites, already has a meeting that overlaps.

```text
Book(M):
  all := repo.AllMeetings()
  for each m in all:
    if M.interval.Overlaps(m.interval): reject
  repo.Save(M)
```

For 10k stored meetings and 100 books/sec, this is 1M comparisons per second
of pure conflict math — and that is *before* recurrence expansion. The wasted
work scales linearly with calendar size, not with what's actually nearby.

**Bigger problem:** the read-then-write is a lost-update race. Two organizers
booking room 7 at 10:00 will both observe "no conflict" and both succeed.

```
T1: Book(10:00-11:00 room7) -> reads list, no conflict, writes row A
T2: Book(10:30-11:30 room7) -> reads list (still no A), no conflict, writes row B
result: room 7 is double-booked.
```

### Naive: lock the whole repository

**Problem:** Two people book room 7 at 10:00 in the same second. Only one of them may get it.

Single `sync.Mutex` around all repository ops fixes the race but turns every
book into a serial event. With 50 booking pipelines per second and 5ms per
booking, the mutex queue alone caps throughput at 200/sec and degrades p99 to
hundreds of milliseconds. Worse: the lock is held across notification
publishing if we are not careful, coupling delivery latency to throughput.

### Naive: precompute a giant boolean array per room ("is minute t free?")

**Problem:** Users ask two questions: is room 7 free from 10:00 to 11:00, and when are Alice, Bob and room 7 all free? Both answers must come back fast.

For a year of minute-resolution slots, that is 525,600 bits per room — 65 KB
per room, manageable. But updates are O(window) bit-flips, range queries are
O(window) scans, and the structure does not generalise to "find me a slot
where Alice, Bob, and Room-7 are all free" (you would have to AND the
bitmaps every query, which gets expensive at attendee count > 10).

The chosen approach below indexes per-resource and unions on demand.

---

## Chosen Algorithm — Visualised

**Problem:** Room 7 has hundreds of meetings. To check a new booking, the scheduler must find the few meetings near that time, not read all of them.

The data structure is a **per-resource sorted interval index**, in practice a
balanced BST keyed by `start` with each node carrying the subtree's max `end`
(an interval tree, Cormen 14.3). Each room, and each user, has one.

For a proposed interval `Q = [qs, qe)` on resource R, the overlap query is:

```
overlaps(R.root, Q):
  result := []
  for each node n in dfs(R.root):
      if n.max < qs: prune
      if n.left and n.left.max >= qs: recurse left
      if n.start < qe and n.end > qs: result.append(n)
      if n.start < qe: recurse right
  return result
```

This is O(log N + K) — logarithmic depth to find the leftmost overlap, plus
output-size cost. For a tree of 10k meetings and a typical 0–2 overlap query,
that's roughly 14 comparisons.

### Visualised: a single-room booking attempt

```
Room-7 tree (intervals shown as [start–end), all in UTC minutes after 09:00):

                         [180–200) max=260
                        /                  \
              [060–090) max=090         [220–260) max=260
              /        \                /         \
         [020–050)  [100–130)      [210–230)  [240–260)
```

Query `Q = [125–145)`. Walk:

1. Root `[180–200)`. `Q.end=145 <= 180`, so `Q` ends before root starts. Go
   left only (right subtree's `min start = 220 > 145`).
2. Node `[060–090)`. `node.end=090 <= 125 = Q.start`, no overlap here. But
   `node.right.max = 130 >= Q.start = 125`, so recurse right.
3. Node `[100–130)`. `100 < 145` and `130 > 125` — **overlap** with the
   existing 10:40 meeting. Reject the booking.

Total comparisons: 3 nodes, 6 bound checks. Even on 10k meetings the depth is
~14.

### Visualised: multi-attendee `FindSlot`

For "first 30-min slot in [09:00, 18:00) where Alice, Bob, and Room-7 are all
free", we do a **k-way sweep merge** of busy intervals:

```
Alice busy : [09:00–10:00) [12:00–13:00)
Bob   busy :                 [11:30–12:00) [15:00–16:00)
Room7 busy : [09:00–09:30)                            [16:30–17:30)

Sweep events (start=+, end=-):
09:00 +Alice +Room7    busy=2
09:30 -Room7           busy=1
10:00 -Alice           busy=0  <-- free starts here
11:30 +Bob             busy=1
12:00 -Bob +Alice      busy=1
13:00 -Alice           busy=0  <-- free
15:00 +Bob             busy=1
16:00 -Bob             busy=0
16:30 +Room7           busy=1
17:30 -Room7           busy=0  <-- free
```

Free windows of `>= 30 min` between 09:00–18:00: `[10:00–11:30)`,
`[13:00–15:00)`, `[16:00–16:30)`, `[17:30–18:00)`. First slot = **10:00**.
Cost: O((N+M+R) log(N+M+R)) where N, M, R are interval counts for each
participant in the window — strictly bounded by the window size.

---

## Chosen Algorithm — Code

```go
// IntervalTreeDetector implements ConflictDetector against a per-resource
// interval index loaded from the reader.
type IntervalTreeDetector struct {
    reader MeetingReader
    gen    OccurrenceGenerator
    policy DetectorPolicy // strict, permissive, room-only
}

func (d *IntervalTreeDetector) Check(p *Meeting) ConflictReport {
    rpt := ConflictReport{Severity: NoConflict}
    window := p.expansionWindow() // bounded by series + lookahead

    // 1. Room conflict — HARD. Authoritative resource.
    if p.RoomID != "" {
        roomBusy, _ := d.reader.FindByRoomInRange(p.RoomID, window)
        for _, occ := range d.expandOccurrences(p, window) {
            for _, m := range roomBusy {
                if m.ID == p.ID { // skip self (reschedule case)
                    continue
                }
                for _, mOcc := range d.expandOccurrences(m, occ.expand()) {
                    if occ.Overlaps(mOcc) {
                        rpt.Severity = HardConflict
                        rpt.Reasons = append(rpt.Reasons, ConflictReason{
                            Kind:    "room",
                            With:    m.ID,
                            Overlap: occ.Intersect(mOcc),
                        })
                    }
                }
            }
        }
    }

    // 2. Attendee conflict — SOFT. We warn but never reject.
    for _, a := range p.Attendees {
        if a.Optional {
            continue
        }
        userBusy, _ := d.reader.FindByUserInRange(a.UserID, window)
        for _, occ := range d.expandOccurrences(p, window) {
            for _, m := range userBusy {
                if m.ID == p.ID || m.Status == StatusCancelled {
                    continue
                }
                for _, mOcc := range d.expandOccurrences(m, occ.expand()) {
                    if occ.Overlaps(mOcc) {
                        if rpt.Severity < SoftConflict {
                            rpt.Severity = SoftConflict
                        }
                        rpt.Reasons = append(rpt.Reasons, ConflictReason{
                            Kind: "attendee", With: m.ID, UserID: a.UserID,
                            Overlap: occ.Intersect(mOcc),
                        })
                    }
                }
            }
        }
    }

    return rpt
}
```

The booking pipeline that drives it:

```go
func (s *SchedulerService) Book(cmd BookCommand) (MeetingID, error) {
    // (1) validate
    if err := cmd.Validate(s.clock.Now()); err != nil {
        return "", err
    }

    proposed := cmd.ToMeeting() // assigns new ID, sets Version=0

    // (2) detect — strategy-injected
    rpt := s.detector.Check(proposed)
    if rpt.Severity == HardConflict {
        return "", ErrRoomDoubleBooked{Reasons: rpt.Reasons}
    }

    // (3) persist — repo enforces CAS on Version
    if err := s.writer.Save(proposed); err != nil {
        if errors.Is(err, ErrStaleVersion) {
            // someone wrote the same resource concurrently;
            // single retry after re-check
            return s.retryBook(cmd)
        }
        return "", err
    }

    // (4) publish — non-blocking. Outbox is durable; SMTP is not.
    s.dispatcher.Publish(MeetingEvent{
        Kind: EventCreated, MeetingID: proposed.ID, ChangedAt: s.clock.Now(),
    })

    return proposed.ID, nil
}
```

The recurrence expander (with timezone correctness):

```go
func (g *RRuleGenerator) Expand(seriesStart time.Time, tz *time.Location,
    rule Recurrence, window Interval) []time.Time {

    if rule.Freq == FreqNone {
        if window.Contains(seriesStart) {
            return []time.Time{seriesStart}
        }
        return nil
    }

    localSeed := seriesStart.In(tz)
    step := rule.step() // 1 day, 7 days, 1 month, etc. — calendar step, not duration

    exSet := toUTCSet(rule.ExDates, tz)
    rSet := toUTCSet(rule.RDates, tz)

    out := []time.Time{}
    cur := localSeed
    for i := 0; ; i++ {
        if i >= rule.Count && rule.Count > 0 {
            break
        }
        if rule.Until != nil && cur.After(*rule.Until) {
            break
        }
        if cur.After(window.End) {
            break
        }

        curUTC := cur.UTC()
        if !exSet[curUTC] && !cur.Before(window.Start) {
            out = append(out, curUTC)
        }
        cur = addCalendar(cur, step, tz, rule.ByWeekday) // <-- key: add in tz
        if len(out) > maxExpansionCap {
            break
        }
    }
    for d := range rSet {
        if window.Contains(d) {
            out = append(out, d)
        }
    }
    sort.Slice(out, func(i, j int) bool { return out[i].Before(out[j]) })
    return out
}
```

The crucial line is `addCalendar(cur, step, tz, ...)`. Adding seven days
*in the timezone* lets `time.Date` resolve DST correctly — adding `7 * 24h`
in UTC would silently shift the local clock by one hour on the DST boundary.

---

## Communication Protocol

The scheduler has two cross-boundary channels:

### 1. Per-resource booking serialisation

To make CAS retries cheap and avoid the global-lock anti-pattern, write traffic
is partitioned by `RoomID` (or `UserID` when there is no room). Each partition
has a single goroutine consuming a buffered channel.

```go
type bookReq struct {
    cmd    BookCommand
    replyC chan bookResp
}
type bookResp struct {
    id  MeetingID
    err error
}

// striped per RoomID, capacity reflects expected burst
const bookChanCap = 64

func (s *SchedulerService) submitBook(cmd BookCommand) (MeetingID, error) {
    req := bookReq{cmd: cmd, replyC: make(chan bookResp, 1)}
    stripe := s.stripeFor(cmd.RoomID, cmd.OrganizerID)
    select {
    case stripe.in <- req:
    default:
        return "", ErrBookingOverloaded // backpressure, surfaced to caller
    }
    resp := <-req.replyC
    return resp.id, resp.err
}

func (st *bookingStripe) run() {
    for req := range st.in {
        id, err := st.svc.Book(req.cmd) // sole writer for this stripe
        req.replyC <- bookResp{id: id, err: err}
    }
}
```

The send is **non-blocking** with explicit backpressure (`ErrBookingOverloaded`)
because a stuck booker is far worse than a rejected book — the caller can retry,
but a stalled goroutine wedges the stripe. The reply channel is buffered with
capacity 1 so the worker never blocks on a slow caller.

### 2. Notification outbox

```go
type OutboxDispatcher struct {
    outbox   chan Notification
    channels []NotificationChannel
    clock    Clock
    inFlight sync.Map // notificationID -> struct{}
}

func (d *OutboxDispatcher) Publish(evt MeetingEvent) {
    for _, n := range buildNotifications(evt) {
        select {
        case d.outbox <- n:
        default:
            // outbox full -> drop to durable spill (file) or alert.
            // Never block the booking goroutine on a slow channel.
            d.spill(n)
        }
    }
}

func (d *OutboxDispatcher) worker() {
    for n := range d.outbox {
        for _, ch := range d.channels {
            if n.Channel != "" && n.Channel != ch.Name() {
                continue
            }
            if err := ch.Deliver(n); err != nil {
                if isTransient(err) {
                    n.Attempt++
                    n.NotBefore = d.clock.Now().Add(backoff(n.Attempt))
                    d.requeue(n)
                }
                // permanent error: log + drop. Do not retry.
            }
        }
    }
}
```

Why not a shared mutex over the meetings map for booking? Quantified: 200
books/sec, each holding the lock for ~3ms across conflict math, gives 60% mutex
saturation before queueing delay dominates. Striping by `RoomID` reduces
contention to *within-room* serial, which is the actual correctness boundary —
two different rooms never need to coordinate.

---

## Notification / Output Flow

```
SchedulerService.Book
       │
       ├── repo.Save (CAS commit; outbox row appended atomically in SQL case)
       │
       └── dispatcher.Publish(MeetingEvent)
                  │ (non-blocking enqueue)
                  ▼
              outbox chan
                  │
                  ▼
            dispatcher.worker  ──► EmailChannel.Deliver  ──► SMTP
                  │              ──► PushChannel.Deliver  ──► APNS
                  │              ──► InAppChannel.Deliver ──► WebSocket
                  ▼
            (on transient err) requeue with backoff
            (on permanent err) drop + log
```

Five rules govern this flow:

1. **Publish never blocks the caller.** The Book call returns the moment the
   outbox enqueue returns, success or spill.
2. **Channel delivery is idempotent on `Notification.ID`.** The retry loop will
   re-deliver the same id; the channel must not generate a duplicate email.
   For SMTP this means an idempotency-keyed transactional template, not a raw
   send.
3. **Permanent errors are not retried.** `ErrPermanent` (e.g. invalid email)
   moves the notification to a dead-letter bucket, never the queue.
4. **Reminders are notifications with `NotBefore` in the future.** The worker
   peeks the queue and re-enqueues anything with `NotBefore > Now`; this
   replaces a separate timer wheel.
5. **The dispatcher never reads from the meeting repository.** The
   `MeetingEvent` carries the meeting id plus the projected fields needed for
   the notification. This breaks the cycle that would otherwise make a flaky
   channel observable to the read path.

---

## Concurrency Model

```
   Caller goroutine               Booking stripe (per RoomID)
   ─────────────────              ────────────────────────────
   submitBook(cmd) ──► [chan bookReq cap=64] ──► run() loop
                                                  │
                                                  ├─ detector.Check (read)
                                                  ├─ writer.Save (CAS)
                                                  └─ dispatcher.Publish
                                                                │
                                                                ▼
                                                       [outbox chan cap=4096]
                                                                │
                                                                ▼
                                                          worker goroutine
                                                                │
                                                  ┌─────────────┼─────────────┐
                                                  ▼             ▼             ▼
                                             EmailCh        PushCh        InAppCh
```

Ownership invariants:

> **For every `RoomID`, exactly one booking-stripe goroutine writes meeting
> state that references that room.** Two organizers booking room 7 are
> serialised by this stripe, regardless of how many caller goroutines spawn
> the requests.

> **The outbox channel is the sole bridge between the write path and the
> delivery path.** The delivery worker never holds a reference to any aggregate.

> **The Meeting aggregate is itself immutable per write.** `Save` writes a new
> snapshot at `version+1`; readers see the previous snapshot until commit
> completes. This eliminates the partial-read class of races entirely.

Rejected: a single `sync.Mutex` over the whole repository. At 200 bookings/sec
and ~3ms per booking, the lock saturates above ~330/sec total, and p99 grows
to hundreds of milliseconds during bursts. The stripe approach gives N-way
parallelism bounded by room count, which is the true contention boundary.

Rejected: lock-free CAS-only with no stripe. CAS is correct but every
contended booking does the full conflict check twice. Striping reduces
contended retries to near zero in normal traffic.

---

## Key Design Decisions and Rejected Alternatives

### Decision 1: Store the recurrence rule, not the materialised occurrences.

**Chosen.** Meetings carry a `Recurrence` value; occurrences are produced on
demand by `OccurrenceGenerator`. Overrides are stored sparsely keyed by
`(seriesId, originalStart)`.

**Rejected: materialise all occurrences as rows.** Cannot represent
open-ended recurrence. Drift between rule and rows is a silent-bug factory.
Series-edits become bulk UPDATEs.

**Rejected: materialise lazily but persist on first access.** Same drift,
plus the first read becomes write — surprising under load and breaks readonly
replicas.

### Decision 2: Half-open intervals everywhere.

**Chosen.** All overlaps use `start.Before(other.End) && other.Start.Before(end)`.
A 10:00–11:00 meeting and an 11:00–12:00 meeting are *not* a conflict.

**Rejected: closed intervals.** Generates a spurious conflict at every
adjacent boundary. Every UI then has to add ±1ms shims, which is brittle.

### Decision 3: Booking serialised per resource via stripes; outbox decouples
delivery.

**Chosen.** One goroutine per `RoomID` consumes booking commands. CAS on
`Meeting.version` covers cross-resource edits (e.g. re-assigning rooms). The
outbox channel hands off to a separate worker for delivery.

**Rejected: global mutex.** Throughput cliff at ~330/sec single-process; p99
unacceptable.

**Rejected: optimistic-only, no stripe.** Every contended booking re-runs the
expensive conflict check on retry. Stripe pays for itself within seconds.

**Rejected: publish inside the booking goroutine.** Couples user-visible
booking latency to SMTP/APNS availability. A 200ms SMTP timeout becomes a
200ms book latency.

### Decision 4: Room conflicts are hard; attendee conflicts are soft.

**Chosen.** Rooms are physical resources where double-booking is a
correctness violation. People are not; modern orgs routinely have overlapping
optional meetings. We warn on attendee overlap, reject on room overlap.

**Rejected: both hard.** Frustrating in practice; users want to attend two
optional meetings or have one in listen-only mode.

**Rejected: both soft.** Two real meetings cannot occupy the same room.

### Decision 5: Store UTC instants; carry tz as metadata.

**Chosen.** `Interval.Start/End` are UTC. The meeting carries
`TZ *time.Location` so the UI can render and the generator can step in local
time.

**Rejected: store local time + offset.** DST transitions silently shift
recurring meetings. Cross-tz comparisons require constant re-normalisation.

**Rejected: store UTC only, drop tz.** Recurrence is fundamentally a
local-clock rule. "Every weekday at 09:30 UTC" misfires across DST for any
non-UTC user.

### Decision 6: ConflictDetector is a strategy interface, not a method on Meeting.

**Chosen.** `ConflictDetector` is an injected interface. `Meeting` itself has
no detection logic.

**Rejected: `Meeting.HasConflictWith(other Meeting) bool`.** Couples the
aggregate to the global calendar. Cannot evolve the policy (strict vs. soft)
without changing the aggregate. Cannot mock for tests.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two organizers book the same room at overlapping times simultaneously | The room's booking stripe serialises them. The second one's conflict check sees the first one's committed row and returns `HardConflict`. CAS on `Meeting.version` is a defence-in-depth in case stripes are bypassed (e.g. distributed scale-out). |
| Organizer cancels just one Friday of a weekly meeting | Insert an EXDATE for that Friday's `originalStart` in the override store. The generator skips it. The series rule is untouched. |
| Organizer moves a single Tuesday occurrence from 09:30 to 10:00 | Insert an override delta keyed by `(seriesId, original 09:30 Tuesday)` with `newInterval = 10:00–10:30`. Future expansions yield 10:00. The series rule is untouched. |
| Organizer edits "all future" Mondays to 10:00 | Mutate the series rule's start to next Monday 10:00; existing past overrides remain keyed by their original start and continue to apply. |
| DST starts mid-series | Generator steps in the meeting's tz, so the local clock is preserved. UTC instant shifts by one hour, which is the *correct* behavior. |
| User in Tokyo joins a meeting created by an organizer in SF | Both see the same UTC interval; each UI renders in the viewer's tz. Free-busy queries run in UTC. |
| Free-busy query of 30 days × 30 attendees | Per-attendee interval-tree range query (`O(log N + K)`), then a k-way sweep merge of K total intervals. Even at 30k intervals total, the merge is ~milliseconds. |
| Notification channel is down for 20 minutes | Channel returns `ErrTransient`. Dispatcher requeues with exponential backoff capped at 5 minutes. Booking commit was never blocked. |
| Outbox channel is full | `Publish` falls back to a durable spill (file or DB outbox). Booking still commits successfully. An ops alert fires when spill is non-empty. |
| User declines a meeting | `RsvpStatus -> Declined` on their `Attendee`. The meeting itself is unchanged. The organizer alone receives a digest notification. |
| User is invited to a series after it has started | Series rule applies forward only; the user sees future occurrences. Past occurrences are not back-filled into their calendar. |
| Reschedule conflicts with another meeting | Same path as Book: detector returns `HardConflict`, reschedule fails. The original meeting remains intact at its old time. |
| Meeting ends crossing midnight on DST end | The interval is stored in UTC; the math is unaffected. The UI may render two date headers; the engine does not care. |
| Organizer is deleted | User-deletion event triggers a sweep: cancel all meetings where the user is the organizer; remove them as attendee from others; emit `MeetingCancelled` for each. |
| Room is decommissioned | Mark `Room.status = Decommissioned`. The booking stripe refuses new books; existing future meetings on that room are flagged but not auto-moved (operator decision). |

---

## Extension Points

| Extension | What changes |
|---|---|
| Add WhatsApp / Slack notifications | New `NotificationChannel` impl registered with the dispatcher at construction. Zero changes to scheduler, repository, or domain. |
| Switch from in-memory repo to SQL | Replace `InMemoryMeetingRepo` with `SQLMeetingRepo` implementing both `MeetingReader` and `MeetingWriter`. The outbox becomes a SQL table written in the same transaction as `meetings`. |
| Strict org policy (no double-booking even for attendees) | Swap `IntervalTreeDetector{policy: Permissive}` for `IntervalTreeDetector{policy: Strict}`. Attendee conflicts become `HardConflict` and book is rejected. Zero changes to the booking pipeline. |
| Pay-per-room booking with billing | Insert a `BillingMiddleware` step into `BookingPipeline` between `detect` and `persist`. Template Method makes this a one-line wire-up. |
| Smart find-slot ranking (prefer mornings) | `FindSlot` already returns candidates; wrap with a `SlotRanker` strategy. The candidate generator is untouched. |
| External CalDAV sync | New `NotificationChannel` that translates `MeetingEvent` to a CalDAV PUT. Same retry path. |
| Multi-region replication | Replace per-`RoomID` stripe with a per-region lease over `RoomID`. Conflict detector and meeting aggregate are unchanged; the stripe coordinator becomes distributed. |
| Per-tenant policy isolation | `SchedulerService` becomes per-tenant; the composition root wires a `ConflictDetector` configured with tenant policy. Domain types are untouched. |

---

## Staff-Level Summary

```
   Caller                Domain                 Boundary
   ──────                ──────                 ────────

  BookCmd  ──►  SchedulerService  ──►  MeetingRepository (CAS) ──► storage
                       │
                       ├──► ConflictDetector (Strategy)
                       │         │
                       │         └──► MeetingReader (range query, interval tree)
                       │
                       ├──► OccurrenceGenerator (Factory)
                       │
                       └──► NotificationDispatcher (Observer)
                                  │
                                  └──► outbox chan ──► [Email | Push | InApp | ...]
                                                          (per-channel idempotent
                                                           delivery with backoff)
```

The non-negotiable invariants this design guarantees:

1. **No room is ever double-booked.** Either the per-room stripe serialises
   the contending writes, or CAS on `Meeting.version` aborts the loser. Both
   mechanisms must agree, and the conflict detector is rerun on retry.
2. **A recurring series is one row plus sparse overrides — never N
   materialised rows.** The recurrence rule is the source of truth; the
   generator is the only producer of concrete occurrences.
3. **Recurrence ticks step in the organizer's timezone, not UTC.** This is the
   only correct behavior across DST and the only point at which `time.Location`
   matters in the math.
4. **Booking commit is decoupled from notification delivery.** The book
   returns success the moment the outbox row is durable. Delivery is
   at-least-once, idempotent per `Notification.ID`, with typed retryable vs.
   permanent errors.
5. **The Meeting aggregate is written by exactly one goroutine per room.** All
   other parties read snapshots. This eliminates partial-read races by
   structure.
6. **Half-open intervals are the only interval semantics in the system.** No
   code path uses closed intervals; adjacent meetings never conflict.

---

## Sources

- [Design Meeting Room Scheduler — AlgoMaster.io](https://algomaster.io/learn/lld/design-meeting-room-scheduler)
- [Low Level Design for meeting room — LeetCode Discuss](https://leetcode.com/discuss/interview-question/object-oriented-design/5016546/Low-Level-Design-for-meeting-room/)
- [LLD-6 Meeting Scheduler — Akhilesh Mahajan, Medium](https://akhileshmj.medium.com/lld-6-meeting-scheduler-0eb8b23d9b04)
- [Building a Low-Level Design for Meeting Room Scheduler — Suma Shreya, Medium](https://medium.com/@sumashreyatv/building-a-low-level-design-for-meeting-room-scheduler-2f461639d0db)
- [The Deceptively Complex World of Calendar Events and RRULEs — Nylas](https://www.nylas.com/blog/calendar-events-rrules/)
- [RFC 5545 §3.8.5.3 Recurrence Rule — iCalendar.org](https://icalendar.org/iCalendar-RFC-5545/3-8-5-3-recurrence-rule.html)
- [Recurring events — Google Calendar API](https://developers.google.com/calendar/api/guides/recurringevents)
- [Solving Double-Booking at Scale — ITNEXT](https://itnext.io/solving-double-booking-at-scale-system-design-patterns-from-top-tech-companies-4c5a3311d8ea)
- [Concurrency Conundrum in Booking Systems — Abhishek Ranjan, Medium](https://medium.com/@abhishekranjandev/concurrency-conundrum-in-booking-systems-2e53dc717e8c)
- [Handling the Double-Booking Problem in Databases — Adam Djellouli](https://adamdjellouli.com/articles/databases_notes/07_concurrency_control/04_double_booking_problem)
- [Design Calendar System — AlgoMaster.io](https://algomaster.io/learn/system-design-interviews/design-calendar-system)
- [System Design: Design Calendly — TechInterview.org](https://www.techinterview.org/post/3233474486/system-design-design-calendly-scheduling-platform-availability-booking-timezone-integration-conflict-detection-reminders/)
- [LeetCode 1229 Meeting Scheduler — algo.monster](https://algo.monster/liteproblems/1229)
