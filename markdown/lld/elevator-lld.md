# Elevator System LLD

## Interview Positioning

Elevator LLD sits at the intersection of **state machines**, **scheduling algorithms**, and **concurrent shared state**. A shallow answer — one queue, move to the nearest floor — takes ten minutes. A rigorous answer surfaces every classic design trap:

- Who owns state and who mutates it?
- How do you prevent a car from accepting a stop it has already passed?
- Where does the scheduling algorithm live — inside the car or outside it?
- How does a waiting passenger know which car to walk toward?
- How do you coordinate the dispatcher and the car without a global lock?

The staff signal is not the algorithm. It is **separating concerns cleanly, naming invariants, and surfacing every concurrency hazard before the interviewer asks**.

---

## What Are We Designing?

A software control system for a bank of elevators in a single building:

- Accept **hall calls** — up/down buttons at each floor landing.
- Accept **car requests** — floor buttons inside a car.
- **Dispatch** cars to service calls with minimal average wait time.
- **Notify** waiting passengers which car to board and when it arrives.
- Track each car's state: position, direction, door, load.
- Handle maintenance mode and fire-service mode.

Not in scope: hardware firmware, PLC interlocks, access control, multi-building fleet.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| How many floors, how many cars? | Determines whether a greedy scorer is enough or zone partitioning is needed. |
| Classic buttons or Destination Dispatch? | Classic = up/down at landing. Destination Dispatch = enter destination before boarding. Completely changes the dispatcher interface. |
| What failure modes must software handle? | Car fault mid-trip, dispatcher restart, door obstruction — each needs explicit handling. |
| How are passengers told which car to board? | Drives whether a `HallDisplay` subsystem with live ETAs is needed, or just a chime. |
| Priority classes — freight, VIP, fire service? | Adds constraints to car-selection logic. |

**Assumptions for this design:** classic buttons, 50 floors, 8 cars, hall display panels per car bank, fire-service mode required.

---

## How We Derive the Entities

Start from **problem-domain nouns**, then filter.

**Step 1 — Nouns from the problem statement:**

> Building, Floor, Elevator, Button, Panel, Passenger, Call, Request, Door, Motor, Sensor, Controller, Display

**Step 2 — Filter out pure hardware.** Software models *events and commands*, not physics:

| Noun | Keep? | Reason |
|---|---|---|
| Building | Config only | Holds topology: floor count, car list, zones |
| Floor | No | Just an integer; no behaviour |
| Elevator car | Yes | Has state, receives commands, runs an FSM |
| Button | No | Becomes an *event* (`HallCall`, `CarRequest`) |
| Panel | No | Hardware; software sees only the events it emits |
| Passenger | No | System has no passenger identity |
| Call / Request | Yes (value types) | Unit of work the dispatcher processes |
| Door | Sub-component of Car | Has its own states and obstruction-retry logic |
| Motor | No | Hardware; software sends intent, PLC enforces |
| Sensor | Yes (event source) | Translates hardware signals into typed software events |
| Dispatcher | Yes | The decision-maker; has no physical counterpart |
| Display | Yes (output sink) | Software drives the hall panel after assignment |

**Step 3 — One responsibility per surviving entity:**

```
ElevatorCar   → own its physical state and route; enforce direction invariant
Dispatcher    → decide which car answers which call; score using snapshots only
Sensor        → translate hardware signals into typed SensorEvent values
HallDisplay   → tell waiting passengers which car to board
HallCall      → capture a passenger's intent at a landing (immutable value)
CarRequest    → capture a passenger's floor choice inside a car (immutable value)
CarSnapshot   → give the dispatcher a consistent read of car state without coupling to mutable internals
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why it fits |
|---|---|---|
| **State Machine** | `ElevatorCar` | The car has well-defined states with guarded transitions. Without an FSM, movement and door logic collapse into nested if-else on shared boolean flags — untestable and fragile. |
| **Command** | `carCommand` on a buffered channel | Decouples the Dispatcher (sender) from the Car (executor). Commands are queued; the car processes them serially in its own goroutine, with no shared lock between sender and receiver. |
| **Snapshot / Value Object** | `CarSnapshot` | The Dispatcher scores cars without holding a lock across its entire scoring loop. An immutable copy, taken briefly under `RWMutex`, solves this. |
| **Strategy** | `CostFunction` interface | The scoring algorithm (LOOK, Nearest-Car, Destination Dispatch) is swappable without touching the Dispatcher's assignment loop. |
| **Observer** | Car → `HallDisplay`, telemetry | Display panels and monitoring react to car events without polluting the FSM. |
| **Façade** | `Dispatcher` interface | One entry point for all external inputs — kiosk panels, building management systems, mobile apps. Fleet complexity is hidden behind it. |

### SOLID in This Design

**Single Responsibility** — each type has exactly one reason to change. `Dispatcher` changes only when scheduling policy changes. `CostFunction` changes only when the scoring metric changes. `HallDisplay` changes only when the passenger notification contract changes. `HardwareAdapter` changes only when the hardware I/O contract changes. No type straddles two of these concerns.

**Open / Closed** — the system is open for extension without modifying existing code. Adding Destination Dispatch means writing a new `CostFunction` implementation and injecting it — `dispatcher` is untouched. Adding a freight elevator means implementing `ElevatorCar` — `dispatcher` is untouched. Swapping PLC vendors means implementing `HardwareAdapter` — `car` is untouched. Every extension point is an interface boundary.

**Liskov Substitution** — any `CostFunction` (LOOK, nearest-car, ML model) substitutes safely in `dispatcher.assign()` because the contract is precise: lower int = better, `math.MaxInt` = ineligible. Any `ElevatorCar` (real car, in-memory fake, freight car with restricted floors) is managed correctly by `dispatcher` without it knowing the concrete type. Any `HardwareAdapter` drives `car` correctly — the FSM never cares whether the door motor is real hardware or a test stub.

**Interface Segregation** — `ElevatorCar` exposes only four methods; `dispatcher` sees no FSM internals, no channels, no sensor details. `HallDisplay` is a narrow output interface; its callers depend only on the notification contract. One area worth flagging to the interviewer: `HardwareAdapter` bundles motor commands, door commands, and sensor subscription in a single interface — if lighting or HVAC control is added later, this should be split.

**Dependency Inversion** — every high-level module depends on an abstraction, not a concrete type. `dispatcher` holds `ElevatorCar`, not `car`. `dispatcher` holds `CostFunction`, not `LOOKCost`. `car` holds `HardwareAdapter`, not any specific PLC driver. All wiring happens at construction time via dependency injection; no `new()` calls appear inside business logic.

---

## Core Types

### Primitives and Enums

```go
type Floor     int
type CarID     int
type Direction int

const (
    Up   Direction =  1
    Down Direction = -1
    None Direction =  0  // used only when car is Idle
)

type DoorState int

const (
    DoorClosed  DoorState = iota
    DoorOpening
    DoorOpen
    DoorClosing
    DoorFault
)

type CarMode int

const (
    Normal      CarMode = iota
    Maintenance          // removed from dispatch pool; manual control only
    FireService          // returning to lobby; hold doors open on arrival
    Fault                // hardware problem; safe-stopped; awaiting technician
)
```

### Value Types (Immutable)

```go
// HallCall is created when a passenger presses an up or down button at a landing.
type HallCall struct {
    Floor     Floor
    Direction Direction
    At        time.Time
}

// CarRequest is created when a passenger selects a floor on the panel inside a car.
type CarRequest struct {
    CarID CarID
    Floor Floor
    At    time.Time
}

// CarSnapshot is an immutable point-in-time view of a car's state.
// The Dispatcher works exclusively with snapshots; it never touches live mutable state.
type CarSnapshot struct {
    ID          CarID
    Floor       Floor
    Direction   Direction
    Door        DoorState
    Mode        CarMode
    StopQueue   []Floor   // copy; safe to read without a lock
    LoadPercent int       // 0–100, from weight sensor
    At          time.Time
}
```

### Interfaces

```go
// ElevatorCar is the Dispatcher's view of a car.
// Both real hardware adapters and in-memory test fakes implement this.
type ElevatorCar interface {
    ID() CarID
    Snapshot() CarSnapshot      // safe to call from any goroutine
    AssignStop(f Floor) error   // ErrCarUnavailable | ErrCapacityFull
    SetMode(m CarMode) error
}

// CostFunction scores a candidate car against a pending call.
// Lower score is better. math.MaxInt means the car cannot serve the call.
type CostFunction interface {
    Cost(snap CarSnapshot, call HallCall) int
}

// HallDisplay updates the indicator panel at a floor landing.
type HallDisplay interface {
    ShowAssignment(floor Floor, dir Direction, carID CarID, etaSec int)
    ShowArriving(floor Floor, dir Direction, carID CarID)
    Clear(floor Floor, dir Direction)
}

// Dispatcher is the single entry point for all external requests.
type Dispatcher interface {
    HallCallPressed(call HallCall)
    CarButtonPressed(req CarRequest)
    Snapshots() []CarSnapshot
}
```

---

## Entity and Communication Diagram

```mermaid
classDiagram
    %% ── Interfaces ──────────────────────────────────────────────────
    class Dispatcher {
        <<interface>>
        +HallCallPressed(HallCall) void
        +CarButtonPressed(CarRequest) void
        +Snapshots() CarSnapshot[]
    }

    class ElevatorCar {
        <<interface>>
        +ID() CarID
        +Snapshot() CarSnapshot
        +AssignStop(Floor) error
        +SetMode(CarMode) error
    }

    class CostFunction {
        <<interface>>
        +Cost(CarSnapshot, HallCall) int
    }

    class HardwareAdapter {
        <<interface>>
        +SendMotorCommand(CarID, MotorCmd) void
        +SendDoorCommand(CarID, DoorCmd) void
        +SubscribeSensorEvents() chan~SensorEvent~
    }

    class HallDisplay {
        <<interface>>
        +ShowAssignment(Floor, Direction, CarID, int) void
        +ShowArriving(Floor, Direction, CarID) void
        +Clear(Floor, Direction) void
    }

    %% ── Concrete classes ─────────────────────────────────────────────
    class dispatcher {
        -cars ElevatorCar[]
        -costFn CostFunction
        -display HallDisplay
        -pending HallCall[]
        +HallCallPressed(HallCall) void
        +CarButtonPressed(CarRequest) void
        +Snapshots() CarSnapshot[]
        -assign(HallCall) void
        -requeue(HallCall) void
    }

    class car {
        -id CarID
        -cmdCh chan~carCommand~
        -sensorCh chan~SensorEvent~
        -mu RWMutex
        -floor Floor
        -direction Direction
        -door DoorState
        -mode CarMode
        -stopQueue Floor[]
        -doorRetries int
        -loadPct int
        +ID() CarID
        +Snapshot() CarSnapshot
        +AssignStop(Floor) error
        +SetMode(CarMode) error
        -run() void
        -handleCommand(carCommand) void
        -handleSensor(SensorEvent) void
        -nextStop() Floor
        -afterReverse() Floor
        -insertStop(Floor) void
    }

    class LOOKCost {
        +Cost(CarSnapshot, HallCall) int
    }

    %% ── Value types (immutable) ──────────────────────────────────────
    class CarSnapshot {
        +ID CarID
        +Floor Floor
        +Direction Direction
        +Door DoorState
        +Mode CarMode
        +StopQueue Floor[]
        +LoadPercent int
        +At Time
    }

    class HallCall {
        +Floor Floor
        +Direction Direction
        +At Time
    }

    class CarRequest {
        +CarID CarID
        +Floor Floor
        +At Time
    }

    %% ── Realisations ─────────────────────────────────────────────────
    dispatcher ..|> Dispatcher
    car        ..|> ElevatorCar
    LOOKCost   ..|> CostFunction

    %% ── Aggregations (injected; lifecycle is independent) ────────────
    dispatcher "1" o-- "*" ElevatorCar    : manages
    dispatcher "1" o-- "1" CostFunction   : scores with
    dispatcher "1" o-- "1" HallDisplay    : updates
    car        "1" o-- "1" HardwareAdapter : drives
    car        "1" o-- "1" HallDisplay    : notifies on arrival

    %% ── Dependencies (used as parameters or return values) ───────────
    dispatcher ..> HallCall    : receives
    dispatcher ..> CarRequest  : receives
    dispatcher ..> CarSnapshot : reads
    car        ..> CarSnapshot : produces
```

---

## What Is a Finite State Machine — and Why Use One?

A **finite state machine (FSM)** has three properties:
1. The system is in **exactly one state** at any moment.
2. It moves between states only via **explicitly defined transitions**.
3. Each transition is triggered by an **event**, optionally guarded by a **condition**, and may fire a **side effect**.

**Why not boolean flags?**

With three flags — `isMoving`, `doorOpen`, `isFault` — you have 2³ = 8 combinations, but only 3 are valid. The other 5 are illegal states your code must guard against in every caller.

```
❌  Boolean flags (fragile)
    isMoving = true, doorOpen = true   ← impossible, but nothing prevents it
    if isMoving && !doorOpen { ... }   ← this guard is repeated everywhere

✓  FSM (safe)
    State MovingUp has no door transitions defined
    Illegal combinations cannot be represented — the FSM structure prevents them
```

The FSM is implemented as a goroutine with a `select` loop. Events arrive on two channels: commands from the Dispatcher, and hardware events from sensors. **No code outside the car's goroutine changes state directly.**

---

## Sensors — How Hardware Talks to Software

Sensors are physical devices on the car and shaft. A `HardwareAdapter` translates raw electrical signals into typed `SensorEvent` values and pushes them onto the car's sensor channel. The car's FSM never reads hardware registers directly.

### Sensor Map

| Sensor | Location | Detects | Event emitted |
|---|---|---|---|
| Floor sensor | Shaft, at each floor | Car deck aligned with landing | `FloorArrived{floor}` |
| Door-open sensor | Door frame | Doors fully open | `DoorsFullyOpen` |
| Door-close sensor | Door frame | Doors fully closed | `DoorsFullyClosed` |
| Light curtain | Door opening | Object blocking doorway | `ObstructionDetected` / `ObstructionCleared` |
| Weight sensor | Car floor | Total passenger load | `WeightChanged{percent}` |
| Emergency button | Car interior | Passenger pressed emergency | `EmergencyStop` |
| Fault relay | Motor / electronics | Hardware fault | `FaultDetected{code}` |

### SensorEvent

```go
type SensorEventType int

const (
    FloorArrived SensorEventType = iota
    DoorsFullyOpen
    DoorsFullyClosed
    ObstructionDetected
    ObstructionCleared
    WeightChanged
    EmergencyStop
    FaultDetected
    DwellTimerExpired  // fired by a software timer, not a physical sensor
)

type SensorEvent struct {
    Type      SensorEventType
    CarID     CarID
    Floor     Floor   // set for FloorArrived
    Weight    int     // set for WeightChanged (0–100 percent of capacity)
    FaultCode string  // set for FaultDetected
    At        time.Time
}
```

The `HardwareAdapter` is an interface. In production it wraps real PLC I/O. In tests, synthetic `SensorEvent` values are pushed directly onto `sensorCh` — no hardware required.

---

## Car FSM — Full State Diagram

```mermaid
stateDiagram-v2
    [*] --> Idle

    Idle        --> MovingUp    : AssignStop(f > currentFloor)
    Idle        --> MovingDown  : AssignStop(f < currentFloor)
    Idle        --> Maintenance : SetMode(Maintenance)
    Idle        --> FireService : FireAlarm

    MovingUp    --> DoorOpening : FloorArrived(f) && f ∈ stopQueue
    MovingUp    --> MovingUp    : FloorArrived(f) && f ∉ stopQueue
    MovingUp    --> MovingDown  : queueUpExhausted && stopsBelow
    MovingUp    --> Idle        : queueExhausted
    MovingUp    --> Fault       : FaultDetected
    MovingUp    --> FireService : FireAlarm

    MovingDown  --> DoorOpening : FloorArrived(f) && f ∈ stopQueue
    MovingDown  --> MovingDown  : FloorArrived(f) && f ∉ stopQueue
    MovingDown  --> MovingUp    : queueDownExhausted && stopsAbove
    MovingDown  --> Idle        : queueExhausted
    MovingDown  --> Fault       : FaultDetected
    MovingDown  --> FireService : FireAlarm

    DoorOpening --> DoorOpen    : DoorsFullyOpen
    DoorOpen    --> DoorClosing : DwellTimerExpired
    DoorOpen    --> DoorOpen    : ObstructionDetected [retries < max] / resetTimer++
    DoorOpen    --> Fault       : ObstructionDetected [retries >= max]
    DoorOpen    --> Fault       : FaultDetected
    DoorClosing --> MovingUp    : DoorsFullyClosed && nextStopAbove
    DoorClosing --> MovingDown  : DoorsFullyClosed && nextStopBelow
    DoorClosing --> Idle        : DoorsFullyClosed && queueEmpty

    Maintenance --> Idle        : SetMode(Normal)

    FireService --> DoorOpening : FloorArrived(lobby)
    DoorOpening --> DoorOpen    : DoorsFullyOpen [FireService / hold indefinitely]

    Fault       --> Idle        : TechnicianReset
```

### The LOOK Invariant: Stop Queue Logic

The car keeps an unordered set of pending floors. `nextStop()` always finds the correct next floor relative to the current position and direction — no pre-sorting required. `insertStop` deduplicates.

```go
// insertStop adds f to the pending queue. No-op if already scheduled.
func (c *car) insertStop(f Floor) {
    for _, existing := range c.stopQueue {
        if existing == f {
            return
        }
    }
    c.stopQueue = append(c.stopQueue, f)
}

// nextStop returns the nearest floor to visit in the current direction.
// Returns -1 if no stops remain in this direction.
func (c *car) nextStop() Floor {
    best := Floor(-1)
    for _, f := range c.stopQueue {
        switch c.direction {
        case Up:
            if f > c.floor && (best == -1 || f < best) {
                best = f
            }
        case Down:
            if f < c.floor && (best == -1 || f > best) {
                best = f
            }
        }
    }
    return best
}

// afterReverse returns the first stop in the opposite direction,
// used when the current direction is exhausted.
func (c *car) afterReverse() Floor {
    opposite := -c.direction
    best := Floor(-1)
    for _, f := range c.stopQueue {
        switch opposite {
        case Up:
            if f > c.floor && (best == -1 || f < best) {
                best = f
            }
        case Down:
            if f < c.floor && (best == -1 || f > best) {
                best = f
            }
        }
    }
    return best
}
```

**Why is this logic in the car, not the dispatcher?**
The car is the only entity with up-to-the-microsecond position. If the dispatcher controlled stop order, its computed route would be stale by the time the command arrived. The dispatcher names a floor; the car decides where it fits.

---

## Door State — Full Lifecycle

The door is where most real-world elevator faults occur. Unlike movement — which is continuous — the door operates in discrete phases separated by sensor confirmations, with a retry budget and a dwell timer that can be reset by external events. Understanding this makes the door the richest part of the FSM to discuss in an interview.

### Door Sub-State Machine

The door states are embedded inside the car FSM but form a self-contained sub-machine. Mapping them out separately makes the transitions clearer.

```mermaid
stateDiagram-v2
    [*]         --> DoorClosed

    DoorClosed  --> DoorOpening : OpenDoor command\n(car arrived at scheduled stop)
    DoorOpening --> DoorOpen    : DoorsFullyOpen sensor
    DoorOpening --> DoorFault   : TimeoutExceeded\n(door motor jammed)

    DoorOpen    --> DoorClosing : DwellTimerExpired\n[doorRetries reset to 0]
    DoorOpen    --> DoorOpen    : ObstructionDetected\n[retries < max] / resetTimer, retries++
    DoorOpen    --> DoorFault   : ObstructionDetected\n[retries ≥ max]

    DoorClosing --> DoorClosed  : DoorsFullyClosed sensor
    DoorClosing --> DoorOpening : ObstructionDetected\n(safety re-open, no retry cost)

    DoorFault   --> DoorClosed  : TechnicianReset
```

**Key safety rule:** an obstruction during `DoorClosing` always re-opens unconditionally — it does not consume a retry. Retries only count against repeated obstructions while the door is already `DoorOpen` and trying to close for the first time.

### Normal Trip: Walk-Through With Side Effects

```
  Car moving Up, arrives at floor 5 (floor 5 ∈ stopQueue)
  │
  ▼
  ╔══════════════╗
  ║  DoorClosed  ║  ← car was moving; door was closed
  ╚══════╤═══════╝
         │ OpenDoor command → HardwareAdapter
         │
         ▼
  ╔════════════════╗
  ║  DoorOpening   ║  ← waiting for physical confirmation
  ╚══════╤═════════╝
         │ DoorsFullyOpen sensor fires
         │   · start dwell timer (5 s)          ← software timer
         │   · removeStop(5) from queue
         │   · HallDisplay.ShowArriving(5, Up)
         │
         ▼
  ╔══════════════════════════════════════════════╗
  ║  DoorOpen                                    ║
  ║                                              ║
  ║  Passengers board. Three events can arrive:  ║
  ║                                              ║
  ║  1. DwellTimerExpired  ─────────────────────►║──┐ normal close
  ║                                              ║  │
  ║  2. ObstructionDetected ────────────────────►║  │ see retry loop below
  ║                                              ║  │
  ║  3. AssignStop(5) from Dispatcher ──────────►║  │ same-floor call:
  ║     (new passenger called this floor)        ║  │ reset timer, stay open
  ╚══════════════════════════════════════════════╝  │
         ▲                                          │ DwellTimerExpired
         │                                          ▼
         │                                  ╔═══════════════╗
         │                                  ║  DoorClosing  ║
         │                                  ╚══════╤════════╝
         │ ObstructionDetected                     │ DoorsFullyClosed sensor fires
         │ (unconditional re-open,                 │   · doorRetries = 0
         │  no retry consumed)                     │   · HallDisplay.Clear(5, Up)
         └──────────────────────────────────────── ┤
                                                   ▼
                                            ╔══════════════╗
                                            ║  DoorClosed  ║
                                            ╚══════╤═══════╝
                                                   │
                                         nextStop() / afterReverse()
                                                   │
                                                   ▼
                                        MovingUp / MovingDown / Idle
```

### Obstruction Retry Loop

Each time the door is blocked during the `DoorOpen` dwell period, the counter increments and the timer resets.

```
  doorRetries = 0, timer running (5 s)

  ObstructionDetected ──→  doorRetries = 1, timer reset to 5 s
       │
  ObstructionDetected ──→  doorRetries = 2, timer reset to 5 s
       │
  ObstructionDetected ──→  doorRetries = 3  (= maxDoorRetries)
       │
       └──→  Fault
              · door held open (safety: never trap passengers)
              · HardwareAdapter: send alarm signal
              · maintenance alert fired
```

The retry budget exists because a momentary obstruction (someone's hand) is normal and should not fault the car. But a persistent one (package jammed in doorway) must not block the shaft indefinitely.

### The Dwell Timer

The dwell timer is a `time.Timer` managed entirely in software. It fires a `DwellTimerExpired` event — classified as a software sensor event in `SensorEventType`, not a hardware signal — into the car's `sensorCh`.

```
Dwell too short  → doors close before passengers finish boarding → safety hazard
Dwell too long   → car sits idle → throughput drops, wait times increase
Typical value    → 3–7 seconds; tunable per building/floor/time-of-day
```

Two events extend the dwell beyond the base timer:
- **Obstruction** — resets to the full duration on each detection.
- **Same-floor `AssignStop`** — a new passenger called this floor while the door is open. Rather than closing and reopening (noisy, slow, mechanically costly), the car resets the timer for one more dwell cycle.

### Why `DoorState` Appears in `CarSnapshot`

The Dispatcher reads `DoorState` from the snapshot to make two decisions:

**1. Zero-cost same-floor assignment.**

```
  New HallCall: floor 5, direction Up
  Car C snapshot: Floor=5, Direction=Up, Door=DoorOpen

  CostFunction returns 0 — car is already there, door is open.
  Dispatcher assigns Car C; car resets its dwell timer.
  No other car is dispatched; no close/reopen cycle happens.
```

**2. Accurate ETA computation.**

A car in `DoorOpening` or `DoorOpen` is stationary. Its ETA is not just `floors × secsPerFloor` — it must include remaining dwell time. Without `DoorState` in the snapshot, the Dispatcher would underestimate ETA and show an incorrect countdown on the hall display.

---

## Why Not a Simple Queue?

### FIFO (Rejected)

Calls arrive in order: floor 2↑, floor 9↑, floor 3↑, floor 8↑.

```
Car starts at floor 1, serves in arrival order:

  Floor:  1   2   3   4   5   6   7   8   9   10
  Trip 1: ──►                                        to 2
  Trip 2:             ─────────────────────────────► to 9
  Trip 3:         ◄───                               to 3
  Trip 4:                              ────────────► to 8

Total travel: 1 + 7 + 6 + 5 = 19 floors
```

The car zigzags. Passengers at floor 9 wait while the car backtracks to floor 3 — even though it just passed floor 3 on the way up.

### Nearest Car (Rejected as sole criterion)

```
Call at floor 6 going Up.
  Car A: floor 7, moving Down.  Physical distance = 1  ← nearest
  Car B: floor 3, moving Up.    Physical distance = 3

Nearest-Car picks Car A.
Car A must travel: 7 → 1 (bottom) → 6  =  12 extra floors.
Car B arrives in 3 floors.
```

Physical proximity ignores direction. A car heading away is always more expensive than it appears.

### LOOK (Chosen)

Cars sweep in one direction, stopping at every pending request along the way, then reverse at the last pending request — exactly like a disk read head.

```
Car at floor 2, moving Up.  Stops queued: 4, 7, 9.
New hall call arrives: floor 5, going Up.

  Floor:  1   2   3   4   5   6   7   8   9   10
          C→          ●       ●       ●
                          ↑ floor 5 inserted

stopQueue is now {4, 5, 7, 9}  (unordered set; nextStop() picks 4 next)
Car visits: 2 → 4 → 5 → 7 → 9, then reverses.

Travel: 7 floors.  FIFO for same calls: 10 floors.
```

**LOOK invariant: a car never skips a pending floor in its current direction.** This is guaranteed by `nextStop()` — not by the Dispatcher.

---

## LOOK Cost Function — All Four Cases

The Dispatcher uses `CostFunction.Cost()` to score every available car. The unit is floors of travel (a proxy for seconds).

```
Legend:  C = car position   ● = requested floor
         ⊤ = last stop in current direction (reversal point)
         → moving up   ← moving down

────────────────────────────────────────────────────────────
Case 1  Car IDLE
────────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
          C               ●

  cost = |call − car| = |7 − 3| = 4

────────────────────────────────────────────────────────────
Case 2  Car MOVING UP, call is ABOVE in the SAME direction   ← best case
────────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
          C→              ●↑

  Car passes by naturally.
  cost = call − car = 7 − 3 = 4

────────────────────────────────────────────────────────────
Case 3  Car MOVING UP, call is BELOW (or going Down)
────────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
      ●↓      C→                  ⊤

  Car must reach top stop (9), reverse, then return.
  cost = (top − car) + (top − call)
       = (9 − 3)     + (9 − 2)    = 13

────────────────────────────────────────────────────────────
Case 4  Car MOVING DOWN, call is ABOVE (or going Up)
────────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
  ⊤           C←              ●↑

  Car must reach bottom stop (1), reverse, then climb.
  cost = (car − bottom) + (call − bottom)
       = (4 − 1)        + (7 − 1)          = 9
────────────────────────────────────────────────────────────
```

```go
func (l LOOKCost) Cost(snap CarSnapshot, call HallCall) int {
    if snap.Mode != Normal || snap.LoadPercent >= 100 {
        return math.MaxInt
    }
    pos, req := int(snap.Floor), int(call.Floor)

    switch snap.Direction {
    case None: // Idle
        return abs(pos - req)

    case Up:
        if call.Direction == Up && req >= pos {
            return req - pos                          // case 2
        }
        top := int(maxStop(snap.StopQueue))
        return (top - pos) + (top - req)             // case 3

    case Down:
        if call.Direction == Down && req <= pos {
            return pos - req                          // case 2 mirror
        }
        bottom := int(minStop(snap.StopQueue))
        return (pos - bottom) + (req - bottom)        // case 4
    }
    return math.MaxInt
}
```

**Tie-breaking:** same cost → prefer the car with lower `LoadPercent`, then lower `CarID` for determinism.

---

## Dispatcher ↔ Car: Full Communication Protocol

The Dispatcher and each car run in **separate goroutines**. All cross-goroutine communication uses typed channels — no shared memory, no direct state mutation from the Dispatcher.

### Command Type

```go
type commandKind int

const (
    cmdAssignStop commandKind = iota
    cmdSetMode
)

type carCommand struct {
    kind  commandKind
    floor Floor    // for cmdAssignStop
    mode  CarMode  // for cmdSetMode
}
```

### Car's Internal Structure

```go
type car struct {
    id       CarID
    cmdCh    chan carCommand  // Dispatcher → car;         buffered, capacity 32
    sensorCh chan SensorEvent // HardwareAdapter → car;   buffered, capacity 64

    // All fields below are owned by the car's goroutine.
    // Reads from other goroutines go through Snapshot() under mu.RLock.
    mu          sync.RWMutex
    floor       Floor
    direction   Direction
    door        DoorState
    mode        CarMode
    stopQueue   []Floor
    doorRetries int
    loadPct     int
    dwellTimer  *time.Timer
}
```

### AssignStop — Non-Blocking Send

```go
func (c *car) AssignStop(f Floor) error {
    if c.Snapshot().Mode != Normal {
        return ErrCarUnavailable
    }
    select {
    case c.cmdCh <- carCommand{kind: cmdAssignStop, floor: f}:
        return nil
    default:
        return ErrCapacityFull  // channel full; Dispatcher tries next best car
    }
}
```

`select { default: }` makes this O(1) and never blocks the Dispatcher's assignment loop. If the channel is full, the Dispatcher immediately moves to the next candidate.

### SetMode — Non-Blocking Except for Fire Service

```go
func (c *car) SetMode(m CarMode) error {
    if m == FireService {
        // Safety-critical: block until delivered.
        // Channel capacity (32) means this rarely waits in practice.
        c.cmdCh <- carCommand{kind: cmdSetMode, mode: FireService}
        return nil
    }
    select {
    case c.cmdCh <- carCommand{kind: cmdSetMode, mode: m}:
        return nil
    default:
        return ErrCarBusy
    }
}
```

### Car's Run Loop

```go
func (c *car) run() {
    for {
        select {
        case cmd := <-c.cmdCh:
            c.handleCommand(cmd)
        case ev := <-c.sensorCh:
            c.handleSensor(ev)
        case <-c.dwellTimer.C:
            c.handleSensor(SensorEvent{Type: DwellTimerExpired, CarID: c.id})
        }
    }
}
```

### handleCommand — Mutating State Under Lock

```go
func (c *car) handleCommand(cmd carCommand) {
    switch cmd.kind {
    case cmdAssignStop:
        c.mu.Lock()
        c.insertStop(cmd.floor)
        wasIdle := c.direction == None
        c.mu.Unlock()
        // Side effects outside the lock: avoids holding lock during I/O
        if wasIdle {
            c.startMoving() // sends motor command to HardwareAdapter
        }

    case cmdSetMode:
        c.mu.Lock()
        c.mode = cmd.mode
        if cmd.mode == FireService {
            c.stopQueue = []Floor{lobbyFloor}
        }
        c.mu.Unlock()
        if cmd.mode == FireService {
            c.startMoving()
        }
    }
}
```

> **Why lock at all if the car goroutine is the sole writer?**
> `Snapshot()` is called concurrently by the Dispatcher goroutine. It acquires `mu.RLock()`. The car goroutine must acquire `mu.Lock()` before mutating any field that `Snapshot()` reads — otherwise those reads race. The lock scope is intentionally narrow (state mutation only; side effects run outside it).

### Snapshot — Consistent Read Under RWMutex

```go
func (c *car) Snapshot() CarSnapshot {
    c.mu.RLock()
    defer c.mu.RUnlock()
    queue := make([]Floor, len(c.stopQueue))
    copy(queue, c.stopQueue)
    return CarSnapshot{
        ID:          c.id,
        Floor:       c.floor,
        Direction:   c.direction,
        Door:        c.door,
        Mode:        c.mode,
        StopQueue:   queue,
        LoadPercent: c.loadPct,
        At:          time.Now(),
    }
}
```

The `RWMutex` is held only for the memory copy — microseconds. The Dispatcher's scoring loop runs entirely outside this lock.

---

## How Passengers Are Notified — Hall Display Flow

When a passenger presses the Up button on floor 5, they need to know **which car to walk toward** and **how long to wait**.

### What the Display Shows

Each floor landing has one display panel per car bank:
- Assigned car: `"Car C"`
- Live ETA countdown: `"12 sec"` → `"9 sec"` → `"Arriving"`
- Car's current floor and direction: `"↑ floor 3"`

### Full Notification Sequence

```mermaid
sequenceDiagram
    participant P  as Passenger
    participant HP as HallPanel (floor 5)
    participant D  as Dispatcher
    participant C  as Car C
    participant HD as HallDisplay (floor 5)

    P->>HP: presses Up button
    HP->>D: HallCallPressed({floor:5, dir:Up})

    D->>D: Snapshot() all cars
    D->>D: LOOKCost scores each → Car C wins (cost=4, ETA=12s)

    D->>C: AssignStop(5)  [channel send, non-blocking]
    D->>HD: ShowAssignment(floor=5, dir=Up, carID=C, eta=12)
    Note over HD: "Car C — 12 sec"

    loop every ~1 s while Car C moves
        D->>D: Snapshot(Car C) → recompute ETA
        D->>HD: ShowAssignment(floor=5, dir=Up, carID=C, eta=updated)
    end

    C->>C: FloorArrived(5) → DoorOpening → DoorOpen
    C->>HD: ShowArriving(floor=5, dir=Up, carID=C)
    Note over HD: "Car C — Arriving ▶"

    P->>C: boards
    C->>C: DwellTimerExpired → DoorClosing → DoorsFullyClosed
    C->>HD: Clear(floor=5, dir=Up)
    Note over HD: panel clears
```

### ETA Calculation

```go
func estimateETA(snap CarSnapshot, call HallCall) int {
    floors       := costFn.Cost(snap, call)   // reuse LOOK cost; unit = floors
    secsPerFloor := 3                         // tunable: typical travel ~2–4 s/floor
    doorOverhead := 0
    if snap.Door == DoorOpen || snap.Door == DoorOpening {
        doorOverhead = dwellSeconds           // car is stationary; add remaining dwell
    }
    return floors*secsPerFloor + doorOverhead
}
```

ETAs are refreshed on each Dispatcher heartbeat (~1 s) so the display shows a live countdown, not a stale estimate.

---

## Concurrency Model

```
  Dispatcher goroutine
  ┌──────────────────────────────────────────────────────────┐
  │  HallCallPressed(call)                                   │
  │    1. Snapshot() each car   ← mu.RLock held ~1 µs       │
  │    2. CostFn.Cost() each    ← pure fn; zero locks       │
  │    3. AssignStop(winner)    ← non-blocking channel send  │
  │    4. HallDisplay.ShowAssignment(eta)                    │
  └─────────────────────────────────┬────────────────────────┘
                                    │  chan carCommand (cap 32)
           ┌────────────────────────▼──────────────────────────┐
           │  Car goroutine  (sole writer of all car state)     │
           │  select {                                          │
           │    case cmd := <-cmdCh    → handleCommand(cmd)     │
           │    case ev  := <-sensorCh → handleSensor(ev) / FSM │
           │    case     := <-dwellTimer.C → close doors        │
           │  }                                                 │
           └───────────────────────────────────────────────────┘
```

**Why not a single global mutex?**

```
❌  Global mutex
    · Every sensor event (8 cars × 10 events/s = 80/s) contends for the lock
    · A slow scorer (e.g. ML model) holds the lock for milliseconds → cars miss sensor events
    · Deadlock risk if a car callback tries to read Dispatcher state while the lock is held

✓  Snapshot + channel
    · mu.RLock held only for a slice copy (~1 µs)
    · Scoring is pure computation — zero locks held
    · AssignStop is a non-blocking send — Dispatcher never stalls
    · No cross-car contention: each car's goroutine is its sole writer
```

---

## Key Design Decisions and Rejected Alternatives

### 1. Dispatcher reads snapshots, not live state

**Chosen:** `Snapshot()` copies state under `mu.RLock`. Dispatcher scores a stable, consistent view.

**Rejected: Pointer to live `CarState`.** Data race. Even with a lock, the Dispatcher would hold it across the entire scoring loop, blocking all car goroutines.

**Rejected: Car pushes state on every change.** Dispatcher needs a continuously-updated cache that is stale by scoring time anyway. Same problem, more code.

---

### 2. Car owns stop-queue ordering

**Chosen:** `AssignStop` delivers a floor; `insertStop` deduplicates; `nextStop` picks the right next floor at runtime.

**Rejected: Dispatcher sends an ordered route.** Stale the moment the car moves one floor. The car is the only entity with real-time position.

---

### 3. Fire service bypasses the Dispatcher

**Chosen:** `SetMode(FireService)` is sent directly to each car's `cmdCh` (blocking send for guaranteed delivery). The Dispatcher suspends new assignments.

**Rejected: Route fire alarm through Dispatcher.** A Dispatcher bug, overload, or mid-restart delays a life-safety command. Fewer hops = fewer failure points.

---

### 4. Re-queue failed hall calls with original timestamp

**Chosen:** On car fault, unserved calls are re-inserted with their original `At` timestamp so they retain accumulated wait-time priority.

**Rejected: Drop the call.** Passenger waits indefinitely with no feedback.

**Rejected: Re-queue with current timestamp.** Resets wait priority; under sustained load the call is perpetually deprioritised — effectively dropped.

---

### 5. CostFunction as an injectable Strategy

**Chosen:** Interface injected into Dispatcher. Swap LOOK for Destination Dispatch or a learned model without touching the assignment loop.

**Rejected: Hardcode LOOK.** Cannot test the assignment loop independent of the scoring logic. Cannot A/B test algorithms in production.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two goroutines call `AssignStop` on the same car simultaneously | Both sends land on `cmdCh`; the car goroutine processes them serially. Both floors are inserted. No race. |
| Car reaches weight limit | `WeightChanged` event sets `loadPct = 100`. Dispatcher's `CostFn` returns `math.MaxInt`. Next best car is assigned instead. |
| All cars in Fault or Maintenance | `assign` finds no eligible car. Call enters a retry queue with exponential backoff (2 s, 4 s, 8 s…). After a max-wait threshold, an ops alert fires. |
| Passenger holds door open repeatedly | Each `ObstructionDetected` resets the dwell timer and increments `doorRetries`. After `maxDoorRetries`, car transitions to `Fault`, holds doors open, and fires a maintenance alert. |
| Car assigned a stop it already passed | `nextStop()` returns -1 for that floor in the current direction. Stop is deferred to the reverse pass. Correct by LOOK design. |
| Dispatcher restarts mid-flight | On startup, `Snapshot()` is polled from every car to rebuild fleet state. Pending hall calls are replayed from a write-ahead log. In-transit cars are left undisturbed. |
| New call at a floor where a car is already stopped | `snap.Door == DoorOpen && snap.Floor == call.Floor` → cost = 0. Car is assigned; it resets its dwell timer, avoiding a close/reopen cycle. |
| Car in `DoorClosing` when a new stop arrives | Stop is inserted into the queue via `handleCommand`. On `DoorsFullyClosed`, `nextStop()` finds it and the car proceeds. No lost assignment. |

---

## Extension Points

| Extension | What changes |
|---|---|
| **Destination Dispatch** | Replace `HallCall{Floor, Direction}` with `HallCall{Origin, Destination}`. Cost function gains a second term (pick-up to drop-off). Car stop queue tracks (floor, group) pairs. FSM is unchanged. |
| **Express / zone elevators** | Add `FloorRange [min, max]` to car config. `CostFn` returns `math.MaxInt` for out-of-range calls. No Dispatcher logic changes. |
| **VIP / freight priority** | Add `Priority` to `HallCall`. Weighted cost multiplies base score by a priority factor — high-priority calls always win ties. |
| **Predictive idle parking** | Inject an `IdlePositioner` into the Dispatcher, called when a car transitions to Idle. Default: stay put. Smart: move to the floor with the highest next-call probability for this time of day. |
| **Observability** | Wrap `Dispatcher` and `ElevatorCar` with metric-emitting decorators. Core logic is untouched. |

---

## Staff-Level Summary

```
HallCall / CarRequest
        │
        ▼
   Dispatcher  (Façade + Strategy)
     · injectable CostFunction        Strategy pattern
     · reads only CarSnapshots        Snapshot / Value Object
     · channel-based commands         Command + Actor boundary
     · drives HallDisplay             Observer output
        │
        ▼
   ElevatorCar  (State Machine + Actor)
     · single goroutine owns all writes   Actor model
     · FSM enforces legal transitions     State pattern
     · nextStop() enforces LOOK           direction invariant
     · fire alarm blocks until delivered  safety invariant
        │
        ▼
   HardwareAdapter  (injectable interface)
     · motor commands, door commands, sensor subscription
     · real PLC adapter in production; in-memory fake in tests
        │
        ▼
   HallDisplay  (injectable interface)
     · ShowAssignment → ShowArriving → Clear lifecycle per call
```

**Five invariants — state these explicitly in the interview:**

1. `CarState` is written by exactly one goroutine per car. Readers go through `Snapshot()`.
2. The Dispatcher scores only immutable snapshots — never live state.
3. `AssignStop` is always non-blocking (`select { default: }`).
4. Fire service uses a blocking send — guaranteed delivery without routing through the Dispatcher.
5. Hall calls are never silently dropped — re-queued with original timestamp on car failure.
