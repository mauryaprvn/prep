# Elevator System LLD

## Interview Positioning

Elevator LLD sits at the intersection of **state machines**, **scheduling algorithms**, and **concurrent shared state**. It is a favourite staff-level question because a shallow answer (one queue, move to nearest floor) takes 10 minutes, but a rigorous answer surfaces every classic design trap:

- Who owns state and who mutates it?
- How do you prevent a car accepting a stop it cannot serve?
- How do you avoid starvation without a global lock?
- Where does the algorithm live — inside the car or outside it?
- How does a waiting passenger know which car to walk towards?

The staff signal is not the algorithm itself. It is **separating concerns cleanly, naming invariants, and calling out every concurrency hazard before the interviewer asks**.

---

## What Are We Designing?

A software control system for a bank of elevators in a single building. Scope:

- Accept hall calls (up/down buttons at each floor landing).
- Accept car requests (floor buttons inside a car).
- Dispatch cars to service calls with minimal average wait time.
- Notify passengers at the landing which car to board.
- Track each car's state (position, direction, door, load).
- Handle maintenance and emergency modes.

Not in scope: hardware firmware, PLC interlocks, access control, multi-building fleet management.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| How many floors, how many cars? | Determines whether a greedy scorer is enough or whether zone partitioning is needed. |
| Classic buttons or Destination Dispatch? | Classic = up/down at landing. Destination = enter destination floor before boarding. Completely changes the dispatcher interface. |
| What failure modes must the software handle? | Car fault mid-trip, dispatcher restart, door obstruction — each needs explicit handling. |
| How are passengers notified which car to board? | Drives whether we need a `HallDisplay` subsystem with ETAs or just a chime. |
| Any priority classes — freight, VIP, fire service? | Adds constraints to car-selection logic. |

**Assumptions:** classic buttons, 50 floors, 8 cars, hall display panels showing assigned car and ETA, fire-service mode required.

---

## How We Derive the Entities

Start from **problem-domain nouns**, then apply two filters.

**Step 1 — List every noun in the problem statement:**

> Building, Floor, Elevator, Button, Panel, Passenger, Call, Request, Door, Motor, Sensor, Controller, Display

**Step 2 — Filter out pure hardware** (the software models *events and commands*, not physics):

| Noun | Keep? | Reason |
|---|---|---|
| Building | Config only | Holds topology: floor count, car list, zones |
| Floor | No | Just an integer; no behaviour |
| Elevator car | Yes | Has state, receives commands, runs an FSM |
| Button | No | Becomes an *event* (`HallCall`, `CarRequest`) |
| Panel | No | Hardware; software sees events from it |
| Passenger | No | System has no passenger identity |
| Call / Request | Yes (value types) | The unit of work the dispatcher processes |
| Door | Sub-component of Car | Has its own states and retry logic |
| Motor | No | Hardware; software sends intent, PLC enforces |
| Sensor | Yes (event source) | Software receives typed events from hardware sensors |
| Dispatcher | Yes | The decision-maker; not in the physical world |
| Display | Yes (output sink) | Software drives the hall display after assignment |

**Step 3 — Assign one responsibility to each surviving entity:**

```
ElevatorCar   → own its physical state and route; enforce direction invariant
Dispatcher    → decide which car answers which call; score using snapshots
Sensor        → translate hardware signals into typed software events
HallDisplay   → tell waiting passengers which car to board
HallCall      → capture a passenger's intent at a landing (immutable value)
CarRequest    → capture a passenger's floor choice inside a car (immutable value)
CarSnapshot   → let the dispatcher read car state without coupling to mutable internals
```

---

## Design Patterns Used (and Why)

| Pattern | Where | Why |
|---|---|---|
| **State Machine** | `ElevatorCar` | The car has well-defined states with guarded transitions. Without a FSM, movement + door logic becomes nested if-else with shared boolean flags — untestable and fragile. |
| **Command** | `AssignStop`, `SetMode` on a channel | Decouples the Dispatcher from the Car. Commands are queued; the car processes them serially in its own goroutine. |
| **Snapshot / Value Object** | `CarSnapshot` | The Dispatcher scores cars without holding a lock across its entire scoring loop. An immutable copy solves this cleanly. |
| **Strategy** | `CostFunction` interface | The scoring algorithm (LOOK, Nearest-Car, Destination Dispatch) is swappable without touching the Dispatcher's assignment loop. |
| **Observer** | `EventBus` → `HallDisplay`, telemetry | The display and monitoring systems react to car events without polluting the FSM. |
| **Façade** | `Dispatcher` | One entry point for all external inputs. Kiosk panels, building management systems, mobile apps call one interface. |

---

## What Is a Finite State Machine (FSM)?

A **finite state machine** is a system that:
1. Can be in exactly **one state** at any moment.
2. Moves between states only via **defined transitions**.
3. Each transition is triggered by an **event** and may have a **guard** (condition) and an **action** (side effect).

**Why not just use boolean flags?**

With three flags (`isMoving`, `doorOpen`, `isFault`) you get 2³ = 8 combinations, but only 3 of them are meaningful. The other 5 are illegal states that your code must defensively guard against everywhere.

```
❌  Flag-based (fragile):
    isMoving = true, doorOpen = true   ← impossible, but nothing prevents it
    if isMoving && !doorOpen { ... }   ← guard repeated in every caller

✓  FSM (safe):
    State MovingUp   → door transitions are simply not defined from this state
    Illegal combos cannot be represented; the type system + FSM enforce it
```

**How the FSM runs in Go — the event loop:**

```go
func (c *car) run() {
    for {
        select {
        case cmd := <-c.cmdCh:      // commands from Dispatcher
            c.handleCommand(cmd)
        case ev := <-c.sensorCh:    // events from hardware sensors
            c.handleSensor(ev)
        case <-c.dwellTimer.C:      // door dwell timer expired
            c.handleSensor(SensorEvent{Type: DwellTimerExpired})
        }
    }
}

func (c *car) handleSensor(ev SensorEvent) {
    switch c.state {
    case MovingUp:
        if ev.Type == FloorArrived {
            c.floor = ev.Floor
            if c.isScheduledStop(ev.Floor) {
                c.removeStop(ev.Floor)
                c.transition(DoorOpening)
                c.notifyDisplay(ev.Floor)      // tell hall display: car arriving
            }
        }
    case DoorOpen:
        switch ev.Type {
        case ObstructionDetected:
            c.dwellTimer.Reset(dwellDuration)  // give more time
            c.doorRetries++
            if c.doorRetries >= maxDoorRetries {
                c.transition(Fault)
            }
        case DwellTimerExpired:
            c.transition(DoorClosing)
        }
    // ... other states
    }
}
```

The key property: **the FSM is the only place where state transitions happen**. No external code can write `car.state = X` directly.

---

## Sensors — How Hardware Talks to Software

Sensors are physical devices on the elevator car and shaft. The software never reads sensor hardware directly — a hardware adapter layer translates signals into typed `SensorEvent` values and pushes them onto the car's sensor channel.

### Sensor Types

| Sensor | Location | What it detects | Software event emitted |
|---|---|---|---|
| Floor sensor | Shaft, at each floor | Car deck aligned with floor | `FloorArrived{floor}` |
| Door open sensor | Door frame | Doors fully open | `DoorsFullyOpen` |
| Door close sensor | Door frame | Doors fully closed | `DoorsFullyClosed` |
| Light curtain | Door opening | Passenger/object in doorway | `ObstructionDetected` / `ObstructionCleared` |
| Weight sensor | Car floor | Total passenger load in kg | `WeightChanged{percent}` |
| Emergency button | Car interior | Passenger pressed emergency | `EmergencyStop` |
| Fault relay | Motor/electronics | Hardware fault detected | `FaultDetected{code}` |

### SensorEvent Type

```go
type SensorEventType int

const (
    FloorArrived       SensorEventType = iota
    DoorsFullyOpen
    DoorsFullyClosed
    ObstructionDetected
    ObstructionCleared
    DwellTimerExpired                    // software timer, not hardware
    WeightChanged
    EmergencyStop
    FaultDetected
)

type SensorEvent struct {
    Type      SensorEventType
    CarID     CarID
    Floor     Floor      // set for FloorArrived
    Weight    int        // set for WeightChanged (0–100 percent of capacity)
    FaultCode string     // set for FaultDetected
    At        time.Time
}
```

### How Sensor Events Drive the FSM

```
Hardware sensor triggers
        ↓
HardwareAdapter translates signal to SensorEvent
        ↓
Pushes onto car.sensorCh  (buffered channel)
        ↓
Car's goroutine dequeues in its select loop
        ↓
handleSensor(ev) — FSM transition based on (currentState, ev.Type)
        ↓
State changes, side effects (motor command, door command, display update)
```

The hardware adapter is injectable — in tests you push synthetic `SensorEvent` values directly onto `sensorCh` without any real hardware.

---

## Core Types

```go
type Floor     int
type CarID     int
type Direction int

const (
    Up   Direction =  1
    Down Direction = -1
    Idle Direction =  0
)

// HallCall — immutable; created when a passenger presses a landing button.
type HallCall struct {
    Floor     Floor
    Direction Direction
    At        time.Time
}

// CarRequest — immutable; created when a passenger presses a floor button inside a car.
type CarRequest struct {
    CarID CarID
    Floor Floor
    At    time.Time
}

// CarSnapshot — immutable view of a car's state at a point in time.
// The Dispatcher scores only snapshots; it never reads live mutable state.
type CarSnapshot struct {
    ID          CarID
    Floor       Floor
    Direction   Direction
    Door        DoorState
    Mode        CarMode
    StopQueue   []Floor
    LoadPercent int       // 0–100, from weight sensor
    At          time.Time
}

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
    Maintenance          // out of dispatch pool; manual control only
    FireService          // returning to lobby; hold doors open on arrival
    Fault                // hardware problem; safe-stopped
)
```

### Interfaces

```go
// ElevatorCar is what the Dispatcher sees.
// Real hardware adapters and in-memory fakes both implement this.
type ElevatorCar interface {
    ID() CarID
    Snapshot() CarSnapshot       // safe to call from any goroutine
    AssignStop(f Floor) error    // returns ErrCarUnavailable or ErrCapacityFull
    SetMode(m CarMode) error
}

// CostFunction scores a candidate car against a pending call.
// Lower is better; math.MaxInt means the car cannot serve the call.
type CostFunction interface {
    Cost(snap CarSnapshot, call HallCall) int
}

// HallDisplay updates the indicator panel at a floor landing.
// Called by the Dispatcher after assignment and by the car on arrival.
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

## Car FSM — Full State Diagram

```mermaid
stateDiagram-v2
    [*] --> Idle

    Idle        --> MovingUp    : AssignStop(f > currentFloor)
    Idle        --> MovingDown  : AssignStop(f < currentFloor)

    MovingUp    --> DoorOpening : FloorArrived(f) && f ∈ stopQueue
    MovingUp    --> MovingUp    : FloorArrived(f) && f ∉ stopQueue
    MovingUp    --> MovingDown  : QueueUpExhausted && stopsBelow exist
    MovingUp    --> Idle        : QueueExhausted

    MovingDown  --> DoorOpening : FloorArrived(f) && f ∈ stopQueue
    MovingDown  --> MovingDown  : FloorArrived(f) && f ∉ stopQueue
    MovingDown  --> MovingUp    : QueueDownExhausted && stopsAbove exist
    MovingDown  --> Idle        : QueueExhausted

    DoorOpening --> DoorOpen    : DoorsFullyOpen
    DoorOpen    --> DoorClosing : DwellTimerExpired
    DoorOpen    --> DoorOpen    : ObstructionDetected [retries < max] / resetTimer, retries++
    DoorOpen    --> Fault       : ObstructionDetected [retries >= max]
    DoorClosing --> MovingUp    : DoorsFullyClosed && nextStopAbove
    DoorClosing --> MovingDown  : DoorsFullyClosed && nextStopBelow
    DoorClosing --> Idle        : DoorsFullyClosed && queueEmpty

    Idle        --> Maintenance : SetMode(Maintenance)
    Maintenance --> Idle        : SetMode(Normal)

    MovingUp    --> FireService : FireAlarm
    MovingDown  --> FireService : FireAlarm
    Idle        --> FireService : FireAlarm
    FireService --> DoorOpening : FloorArrived(lobby)
    DoorOpening --> DoorOpen    : DoorsFullyOpen [FireService mode / hold open]

    MovingUp    --> Fault : FaultDetected
    MovingDown  --> Fault : FaultDetected
    DoorOpen    --> Fault : FaultDetected
    Fault       --> Idle  : TechnicianReset
```

### Direction Reversal — The LOOK Invariant in Code

```go
// nextStop returns the next floor to visit in the current direction.
// Returns -1 if no stops remain in this direction (time to reverse or go idle).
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

// afterReverse returns the first stop in the opposite direction
// once the current direction is exhausted.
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
The car is the authority on its own route. If the dispatcher managed stop ordering, it would need to hold a lock on the car's queue while computing the next step — creating contention on every sensor event. The dispatcher just names a floor; the car decides where it fits.

---

## Door State — Full Lifecycle

The door state is embedded inside the car FSM, not separate. Here is the full door lifecycle from the moment a car arrives at a floor.

```
Car arrives at floor 5 (FloorArrived event)
         │
         ▼
FSM transition: MovingUp → DoorOpening
  Side effect: send OpenDoor command to door motor controller
         │
         ▼ (DoorsFullyOpen sensor event)
FSM transition: DoorOpening → DoorOpen
  Side effect:
    - start dwell timer (e.g. 5 seconds)
    - call HallDisplay.ShowArriving(floor 5, Up, carID)
    - remove floor 5 from stopQueue
         │
    ┌────▼────────────────────────────────────────┐
    │  Waiting in DoorOpen state                  │
    │                                             │
    │  ObstructionDetected? ──→ reset dwell timer │
    │                           doorRetries++     │
    │                           if retries>=max   │
    │                             → Fault         │
    │                                             │
    │  AssignStop(5) arrives? ──→ reset dwell timer│
    │  (passenger just boarded,   (hold door open │
    │   pressed same floor)        one more cycle)│
    └────┬────────────────────────────────────────┘
         │ DwellTimerExpired
         ▼
FSM transition: DoorOpen → DoorClosing
  Side effect: send CloseDoor command to door motor controller
         │
         ▼ (DoorsFullyClosed sensor event)
FSM decision:
    if nextStop() != -1  → MovingUp / MovingDown
    if afterReverse() != -1 → change direction, MovingUp / MovingDown
    else                 → Idle
  Side effect: call HallDisplay.Clear(floor 5, Up)
```

**Why does `DoorState` appear in `CarSnapshot`?**

The dispatcher uses it in two ways:

1. **Avoid double-assigning a stationary car**: if a car is in `DoorOpen` at exactly the requested floor and direction, the dispatcher can assign it immediately — the car will hold its door open for one more dwell cycle rather than closing and reopening. Cost = 0.

2. **Accurate ETA for the hall display**: a car in `DoorOpening` or `DoorOpen` is not moving. Its ETA calculation must add the remaining dwell time, not just floor distance.

---

## Why Not a Simple Queue?

This is the first question an interviewer will ask. The intuitive answer — "FIFO queue, send the car to each floor in order" — breaks badly.

### FIFO Queue (Rejected)

Calls arrive: floor 2↑, floor 9↑, floor 3↑, floor 8↑

```
Car starts at floor 1, processes in arrival order:

  Floor:  1   2   3   4   5   6   7   8   9   10
  Trip 1: ──►                                       (to floor 2)
  Trip 2:             ────────────────────────────► (to floor 9)
  Trip 3:         ◄───                              (to floor 3)
  Trip 4:                             ────────────► (to floor 8)

Total travel: 1 + 7 + 6 + 5 = 19 floors
```

The car zigzags. Passengers at floor 9 wait while the car backtracks to floor 3 first, even though it just passed floor 3 on the way up.

### Nearest Car (Rejected as sole criterion)

Always picks the physically closest car. Fails when the closest car is heading away at full speed.

```
Call at floor 6 going Up.
  Car A: floor 7, moving Down. Distance = 1.
  Car B: floor 3, moving Up toward floor 6. Distance = 3.

Nearest-car picks Car A — it's only 1 floor away.
But Car A has to travel to floor 1, reverse, then climb to 6.
  Total extra travel ≈ 12 floors.
Car B arrives in 3 floors.
```

### LOOK (Chosen)

Cars sweep in one direction, serving all requests along the way, then reverse at the last pending request — like a disk read head.

```
Car at floor 2, moving Up. Stops queued: 4, 7, 9.
New hall call arrives at floor 5 going Up.

  Floor:  1   2   3   4   5   6   7   8   9   10
          C→          ●       ●       ●
                          ↑ new call inserted

Sorted stop queue becomes: 4, 5, 7, 9
Car visits: 2 → 4 → 5 → 7 → 9, then reverses.

Travel: 7 floors.   FIFO would have been: 2→4→7→9→5 = 10 floors.
```

The LOOK invariant: **a car never skips a requested floor in its current direction**. This is enforced by the car's stop queue, not the dispatcher.

---

## How Passengers Are Notified — Hall Display Flow

When a passenger presses the Up button on floor 5, they need to know **which car to walk towards** and **how long to wait**. This is the `HallDisplay` subsystem.

### Display Panels

Each floor landing has one display panel per car bank. The panel shows:
- Which car has been assigned (e.g., "Car C")
- Estimated arrival (e.g., "~12 sec" or just a progress indicator)
- Current floor + direction of the assigned car (e.g., "↑ floor 3")

### Full Notification Flow

```mermaid
sequenceDiagram
    participant P  as Passenger
    participant HP as HallPanel (floor 5)
    participant D  as Dispatcher
    participant C  as Car C (winner)
    participant HD as HallDisplay (floor 5)

    P->>HP: presses Up button
    HP->>D: HallCallPressed({floor:5, dir:Up, at:T})

    D->>D: Snapshot() all cars
    D->>D: score via CostFunction → Car C wins (cost=4 floors, ETA≈12s)

    D->>C: AssignStop(floor 5)   [via channel]
    D->>HD: ShowAssignment(floor:5, dir:Up, carID:C, eta:12)

    Note over HD: Panel shows "Car C — 12 sec"

    loop Car C moves upward
        C-->>D: Snapshot pushed on heartbeat
        D->>HD: ShowAssignment(floor:5, dir:Up, carID:C, eta:updated)
    end

    C->>C: FloorArrived(5) → DoorOpening → DoorOpen
    C->>HD: ShowArriving(floor:5, dir:Up, carID:C)

    Note over HD: Panel shows "Car C — Arriving ▶"

    P->>C: boards Car C
    C->>C: DwellTimerExpired → DoorClosing → DoorsFullyClosed
    C->>HD: Clear(floor:5, dir:Up)

    Note over HD: Panel clears
```

### ETA Calculation

The ETA shown to the passenger is derived from the car's snapshot at assignment time:

```go
func estimateETA(snap CarSnapshot, targetFloor Floor) int {
    floorsToTravel := cost(snap, HallCall{Floor: targetFloor}) // reuse LOOK cost
    secsPerFloor   := 3  // tunable: typical elevator travel ~2-4 sec/floor
    doorOverhead   := 0

    // Add dwell time if car is currently stopped with doors open
    if snap.Door == DoorOpen || snap.Door == DoorOpening {
        doorOverhead = dwellSeconds
    }

    return floorsToTravel*secsPerFloor + doorOverhead
}
```

ETAs are recalculated and pushed to the display on each car heartbeat (every ~1 second) so the countdown is live, not just the initial estimate.

---

## Dispatcher ↔ Car: Full Communication Protocol

The Dispatcher and each Car run in separate goroutines. All communication crosses this boundary through typed channels.

### Command Types

```go
type commandKind int

const (
    cmdAssignStop commandKind = iota
    cmdSetMode
    cmdFireAlarm   // sent directly, bypasses normal queue ordering
)

type carCommand struct {
    kind  commandKind
    floor Floor    // for cmdAssignStop
    mode  CarMode  // for cmdSetMode
}
```

### Car's Internal Channel Setup

```go
type car struct {
    id       CarID
    cmdCh    chan carCommand  // dispatcher → car; buffered (size 32)
    sensorCh chan SensorEvent // hardware adapter → car; buffered (size 64)

    // mutable state — written only by this car's goroutine
    mu          sync.RWMutex
    floor       Floor
    direction   Direction
    door        DoorState
    mode        CarMode
    stopQueue   []Floor
    doorRetries int
    loadPct     int
}
```

### AssignStop — Non-Blocking Send

```go
func (c *car) AssignStop(f Floor) error {
    snap := c.Snapshot()
    if snap.Mode != Normal {
        return ErrCarUnavailable
    }
    select {
    case c.cmdCh <- carCommand{kind: cmdAssignStop, floor: f}:
        return nil
    default:
        // channel full: car is overwhelmed with pending commands
        return ErrCapacityFull
    }
}
```

**Why non-blocking?** If the car's channel is full, the dispatcher must try the next best car — not stall every other dispatch decision waiting for this one car to drain. The `select { default: }` pattern makes this O(1).

### SetMode — Also Non-Blocking, Except Fire

```go
func (c *car) SetMode(m CarMode) error {
    if m == FireService {
        // Fire alarm is safety-critical: block briefly to guarantee delivery.
        // The channel is sized (32) so this almost never blocks in practice.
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

### Car's Run Loop — Full Select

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

func (c *car) handleCommand(cmd carCommand) {
    switch cmd.kind {
    case cmdAssignStop:
        c.mu.Lock()
        c.insertStop(cmd.floor)  // inserts in sorted order for current direction
        if c.mode == Normal && c.direction == Idle {
            c.startMoving()
        }
        c.mu.Unlock()

    case cmdSetMode:
        c.mu.Lock()
        c.mode = cmd.mode
        if cmd.mode == FireService {
            c.stopQueue = []Floor{lobbyFloor}  // clear everything, go to lobby
            c.startMoving()
        }
        c.mu.Unlock()
    }
}
```

### Snapshot — Read Under RWMutex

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

The `RWMutex` is held only for the duration of the copy — microseconds. The dispatcher's scoring loop runs entirely outside this lock.

---

## Entity and Communication Diagram

```mermaid
classDiagram
    class Dispatcher {
        +HallCallPressed(HallCall)
        +CarButtonPressed(CarRequest)
        +Snapshots() []CarSnapshot
        -assign(HallCall)
        -requeue(HallCall)
        -updateDisplays()
    }

    class ElevatorCar {
        <<interface>>
        +ID() CarID
        +Snapshot() CarSnapshot
        +AssignStop(Floor) error
        +SetMode(CarMode) error
    }

    class car {
        -cmdCh chan carCommand
        -sensorCh chan SensorEvent
        -mu sync.RWMutex
        -state CarMode
        -floor Floor
        -stopQueue []Floor
        -door DoorState
        -run()
        -handleCommand(carCommand)
        -handleSensor(SensorEvent)
        -nextStop() Floor
        -afterReverse() Floor
    }

    class HardwareAdapter {
        <<interface>>
        +SendMotorCommand(CarID, MotorCmd)
        +SendDoorCommand(CarID, DoorCmd)
        +SubscribeSensorEvents() chan SensorEvent
    }

    class HallDisplay {
        <<interface>>
        +ShowAssignment(Floor, Direction, CarID, int)
        +ShowArriving(Floor, Direction, CarID)
        +Clear(Floor, Direction)
    }

    class CostFunction {
        <<interface>>
        +Cost(CarSnapshot, HallCall) int
    }

    class LOOKCost {
        +Cost(CarSnapshot, HallCall) int
    }

    class CarSnapshot {
        +ID CarID
        +Floor Floor
        +Direction Direction
        +Door DoorState
        +Mode CarMode
        +StopQueue []Floor
        +LoadPercent int
    }

    Dispatcher --> ElevatorCar       : AssignStop / SetMode via channel
    Dispatcher --> CarSnapshot       : scores (immutable reads)
    Dispatcher --> CostFunction      : scores with
    Dispatcher --> HallDisplay       : notifies on assignment + arrival
    car        ..|> ElevatorCar
    car        --> HardwareAdapter   : motor + door commands
    car        --> HallDisplay       : ShowArriving on FloorArrived
    LOOKCost   ..|> CostFunction
    car        ..> CarSnapshot       : produces via Snapshot()
```

---

## LOOK Cost Function — Visualised

The cost function has four cases based on the car's current direction and the call's position.

```
Legend: C = car   ● = call   ⊤ = last stop in current direction   ⊥ = first stop after reverse

──────────────────────────────────────────────────────────
Case 1  Car IDLE
──────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
          C               ●

  cost = |call − car| = |7 − 3| = 4

──────────────────────────────────────────────────────────
Case 2  Car MOVING UP, call ABOVE in same direction  (best case)
──────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
          C→              ●↑

  Car will pass by naturally.
  cost = call − car = 7 − 3 = 4

──────────────────────────────────────────────────────────
Case 3  Car MOVING UP, call BELOW (or going Down)
──────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
      ●↓      C→                  ⊤

  Car must reach its top stop (9), reverse, then come back.
  cost = (top − car) + (top − call)
       = (9 − 3)     + (9 − 2)
       = 6 + 7 = 13

──────────────────────────────────────────────────────────
Case 4  Car MOVING DOWN, call ABOVE (or going Up)
──────────────────────────────────────────────────────────
  1   2   3   4   5   6   7   8   9   10
  ⊥           C←              ●↑

  Car must reach its bottom stop (1), reverse, then climb.
  cost = (car − bottom) + (call − bottom)
       = (4 − 1)        + (7 − 1)
       = 3 + 6 = 9
──────────────────────────────────────────────────────────
```

```go
func (l LOOKCost) Cost(snap CarSnapshot, call HallCall) int {
    if snap.Mode != Normal || snap.LoadPercent >= 100 {
        return math.MaxInt
    }
    pos, req := int(snap.Floor), int(call.Floor)

    switch snap.Direction {
    case Idle:
        return abs(pos - req)                               // case 1
    case Up:
        if call.Direction == Up && req >= pos {
            return req - pos                                // case 2
        }
        top := int(maxStop(snap.StopQueue))
        return (top - pos) + (top - req)                   // case 3
    case Down:
        if call.Direction == Down && req <= pos {
            return pos - req                                // case 2 mirror
        }
        bottom := int(minStop(snap.StopQueue))
        return (pos - bottom) + (req - bottom)             // case 4
    }
    return math.MaxInt
}
```

---

## Concurrency Model

```
┌──────────────────────────────────────────────────────────┐
│ HallCall arrives                                         │
│        ↓                                                 │
│  Dispatcher goroutine                                    │
│    1. Snapshot() each car  ← RWMutex held ~microseconds  │
│    2. Score snapshots      ← pure function, no locks     │
│    3. AssignStop(winner)   ← non-blocking channel send   │
│    4. Update HallDisplay   ← ShowAssignment(eta)         │
└───────────────────────────────┬──────────────────────────┘
                                │ buffered channel (size 32)
          ┌─────────────────────▼────────────────────────────┐
          │  Car goroutine  (sole writer of CarState)         │
          │    select {                                       │
          │      case cmd  := <-cmdCh    → handleCommand      │
          │      case ev   := <-sensorCh → handleSensor/FSM   │
          │      case      := <-dwellTimer.C → close doors    │
          │    }                                              │
          └──────────────────────────────────────────────────┘
```

**Why not a global lock?**

```
❌  Global mutex:
    - Every sensor event (10/sec × 8 cars = 80/sec) waits for the lock
    - Slow scoring (ML model) holds the lock for milliseconds → cars miss sensor events
    - Deadlock risk if a car callback reads dispatcher state while lock is held

✓  Snapshot + channel:
    - RWMutex held only for a memory copy (~1 µs)
    - Scoring is pure computation with zero locks held
    - AssignStop is a non-blocking send — dispatcher never stalls
    - Each car's goroutine is the sole writer; no cross-car contention
```

---

## Key Design Decisions and Rejected Alternatives

### 1. Snapshot isolation — dispatcher reads copies, not live state

**Chosen:** `Snapshot()` copies under `RWMutex`. Dispatcher scores a stable, consistent view.

**Rejected: Pass a pointer to live `CarState`.**
Data race. Even with a lock, the dispatcher would hold it across the entire scoring loop, blocking all car goroutines.

**Rejected: Car pushes state to dispatcher on every change.**
Dispatcher would need a continuously-updated cache. Under high sensor frequency, the cache is stale by scoring time. Same problem, more code.

---

### 2. Car owns stop queue ordering

**Chosen:** When `AssignStop(f)` arrives, the car inserts `f` sorted by current direction.

**Rejected: Dispatcher sends a fully-ordered route.**
The dispatcher's computed order is stale the moment the car moves. The car is the only one with real-time position knowledge.

---

### 3. Fire service bypasses the dispatcher

**Chosen:** `FireAlarm` is sent directly to each car's `cmdCh`. Dispatcher suspends new assignments.

**Rejected: Route fire alarm through dispatcher.**
A dispatcher bug, overload, or restart delays a life-safety command. Fewer hops = fewer failure points on the safety path.

---

### 4. Re-queue failed hall calls with original timestamp

**Chosen:** On car fault, unserved calls are re-inserted with their original `At` timestamp.

**Rejected: Drop the call.** Passenger waits indefinitely with no feedback.

**Rejected: Re-queue with current timestamp.** Resets wait priority; the call gets perpetually deprioritised under load — effectively dropped.

---

### 5. `CostFunction` as an injectable strategy

**Chosen:** `CostFunction` interface injected into the Dispatcher.

**Rejected: Hardcode LOOK in the dispatcher.**
Cannot test the assignment loop independent of the scoring logic. Cannot A/B test algorithms in production without a code change.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two goroutines call `AssignStop` on the same car simultaneously | `cmdCh` is a channel; the car goroutine processes commands serially. Both floors are added in order. No race. |
| Car reaches weight limit | Car sets `loadPct = 100`. Dispatcher's `CostFunction` returns `math.MaxInt` for that car. Next best car is assigned. |
| All cars Fault or Maintenance | `assign` finds no eligible car. Call enters retry queue with exponential backoff. After max-wait threshold, ops alert fires. |
| Passenger holds door open | Each obstruction resets dwell timer, increments `doorRetries`. After `maxDoorRetries`, car transitions to `Fault`. |
| Car assigned a stop it already passed | `nextStop()` returns -1 for that floor in current direction. Stop is deferred to the reverse pass. Correct by LOOK design. |
| Dispatcher restarts mid-flight | On startup, `Snapshot()` polled from every car to rebuild dispatcher state. Pending hall calls replayed from a write-ahead log. In-transit cars proceed undisturbed. |
| New call at a floor where a car is already stopped | Car is in `DoorOpen`. Dispatcher sees `snap.Door == DoorOpen && snap.Floor == call.Floor` → cost = 0. Assigns this car; car resets dwell timer rather than closing and reopening. |
| Car in `DoorClosing` when new stop assigned | Car inserts stop into queue. `DoorsFullyClosed` event arrives → car checks `nextStop()` → proceeds to new stop. |

---

## Extension Points

| Extension | Change required |
|---|---|
| **Destination Dispatch** | Replace `HallCall{Floor, Direction}` with `HallCall{Origin, Destination}`. Cost function gains a second term. Car stop queue tracks (floor, passenger-group) pairs. FSM unchanged. |
| **Express / zone elevators** | Add `FloorRange [min, max]` to car config. `CostFunction` returns `math.MaxInt` for out-of-range calls. No dispatcher logic changes. |
| **VIP / freight priority** | Add `Priority` to `HallCall`. Weighted cost function multiplies base cost by a priority factor. |
| **Predictive idle parking** | Inject `IdlePositioner` into the Dispatcher. Called on `Idle` transition. Default: stay put. Smart: move to highest-probability next-call floor for this time of day. |
| **Observability** | Wrap `Dispatcher` and `ElevatorCar` with decorators that emit metrics. No core logic changes. |

---

## Staff-Level Summary

```
HallCall / CarRequest
        ↓
   Dispatcher  (Façade + Strategy)
     - scores via injectable CostFunction      ← Strategy
     - reads only immutable CarSnapshots       ← Snapshot / Value Object
     - sends typed commands via channel        ← Command + Actor boundary
     - notifies HallDisplay on assignment      ← Observer output
        ↓
   ElevatorCar  (State Machine + Actor)
     - single goroutine owns all state writes  ← Actor model
     - FSM enforces legal state transitions    ← State pattern
     - sensor events drive FSM via channel     ← Command input
     - LOOK invariant lives in nextStop()
     - fire alarm bypasses dispatcher          ← safety invariant
        ↓
   HardwareAdapter  (injectable interface)
     - Motor, Door, Sensors
     - real adapter in production; in-memory fake in tests
```

**Five invariants to state explicitly in the interview:**

1. `CarState` is written by exactly one goroutine per car.
2. The Dispatcher scores only immutable snapshots — never live mutable state.
3. `AssignStop` is non-blocking (buffered channel + `select default`).
4. Fire service bypasses the Dispatcher — fewest possible failure points on the safety path.
5. Hall calls are never silently dropped — re-queued with original timestamp on car failure.
