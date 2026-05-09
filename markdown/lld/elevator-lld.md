# Elevator System LLD

## Interview Positioning

Elevator LLD sits at the intersection of **state machines**, **scheduling algorithms**, and **concurrent shared state**. It is a favourite staff-level question because a shallow answer (one queue, move to nearest floor) takes 10 minutes, but a rigorous answer surfaces every classic design trap:

- Who owns state and who mutates it?
- How do you prevent a car accepting a stop it cannot serve?
- How do you avoid starvation without a global lock?
- Where does the algorithm live — inside the car or outside it?

The staff signal is not the algorithm itself. It is **separating concerns cleanly, naming invariants, and calling out every concurrency hazard before the interviewer asks**.

---

## What Are We Designing?

A software control system for a bank of elevators in a single building. Scope:

- Accept hall calls (up/down buttons at each floor landing).
- Accept car requests (floor buttons inside a car).
- Dispatch cars to service calls with minimal average wait time.
- Track each car's state (position, direction, door, load).
- Handle maintenance and emergency modes.

Not in scope: hardware firmware, PLC interlocks, access control, multi-building fleet management.

---

## Clarifying Questions

| Question | What it changes |
|---|---|
| How many floors, how many cars? | Determines whether a simple greedy scorer is enough or whether zone partitioning is needed. |
| Classic buttons (up/down at landing) or Destination Dispatch (enter destination before boarding)? | Completely changes the dispatcher interface and the assignment algorithm. |
| What failure modes must the software handle? | Car fault mid-trip, dispatcher restart, door obstruction — each needs explicit handling. |
| Is energy efficiency a hard constraint? | Changes idle-parking strategy and whether we batch passengers. |
| Any priority classes — freight, VIP, fire service? | Adds constraints to the car-selection logic. |

**Assumptions for this design:** classic buttons, 50 floors, 8 cars, no hard energy constraint, fire-service mode required.

---

## How We Derive the Entities

A common mistake is jumping straight to classes. The better move is to start from **problem-domain nouns**, then apply two filters.

**Step 1 — List every noun in the problem statement:**

> Building, Floor, Elevator, Button, Panel, Passenger, Call, Request, Door, Motor, Sensor, Controller

**Step 2 — Filter out pure hardware** (the software does not model the physics, it models the *events and commands*):

| Noun | Keep as entity? | Reason |
|---|---|---|
| Building | Yes (config only) | Holds topology — floor count, car list, zones |
| Floor | No | A floor is just an integer; no behaviour needed |
| Elevator car | Yes | Has state, receives commands, runs an FSM |
| Button | No | Collapses to an *event* (`HallCall`, `CarRequest`) |
| Panel | No | Pure hardware; software sees only events from it |
| Passenger | No | The system has no identity for passengers |
| Call / Request | Yes (value types) | The unit of work the dispatcher processes |
| Door | Yes (sub-component) | Has its own states and retry logic |
| Motor | No | Hardware; software sends intent, PLC enforces |
| Sensor | No | Hardware; software receives events from it |
| Dispatcher | Yes | The decision-maker; not in the physical world |

**Step 3 — Assign the single responsibility** to each surviving entity:

```
ElevatorCar   → own its physical state and route; enforce direction invariant
Dispatcher    → decide which car answers which call; know nothing about physics
HallCall      → capture a passenger's intent at a landing (immutable value)
CarRequest    → capture a passenger's floor choice inside a car (immutable value)
CarSnapshot   → let the dispatcher read car state without coupling to mutable internals
```

This gives us the minimum set of entities with non-overlapping responsibilities.

---

## Design Patterns Used (and Why)

| Pattern | Where | Why this pattern fits |
|---|---|---|
| **State Machine** | `ElevatorCar` | The car has well-defined states with guarded transitions. Without a FSM, the movement and door logic degenerates into nested if-else with shared boolean flags — untestable and fragile. |
| **Command** | `AssignStop`, `SetMode` | Decouples the sender (Dispatcher) from the executor (Car). Commands are queued on a channel; the car processes them in its own goroutine. Also makes command history and replay straightforward. |
| **Snapshot / Value Object** | `CarSnapshot` | The Dispatcher must read car state without holding a lock across its entire scoring computation. An immutable snapshot solves this cleanly. |
| **Strategy** | `CostFunction` interface | The scoring algorithm (LOOK, Nearest-Car, Destination Dispatch) is swappable without touching the Dispatcher's assignment loop. |
| **Observer** | Telemetry / fault alerts | Observers (monitoring, alerting) subscribe to car events without polluting the FSM. |
| **Façade** | `Dispatcher` | One entry point for all external inputs. Building management systems, kiosk panels, and mobile apps call one interface; the fleet complexity is hidden. |

---

## Core Entities and Relationships

```mermaid
classDiagram
    class Dispatcher {
        +HallCallPressed(HallCall)
        +CarButtonPressed(CarRequest)
        +Snapshots() []CarSnapshot
        -assign(HallCall)
        -requeue(HallCall)
    }

    class ElevatorCar {
        <<interface>>
        +ID() CarID
        +Snapshot() CarSnapshot
        +AssignStop(Floor) error
        +SetMode(CarMode) error
    }

    class CarSnapshot {
        +ID CarID
        +Floor Floor
        +Direction Direction
        +Door DoorState
        +Mode CarMode
        +StopQueue []Floor
        +LoadPercent int
        +At time.Time
    }

    class HallCall {
        +Floor Floor
        +Direction Direction
        +At time.Time
    }

    class CarRequest {
        +CarID CarID
        +Floor Floor
        +At time.Time
    }

    class CostFunction {
        <<interface>>
        +Cost(CarSnapshot, HallCall) int
    }

    class LOOKCost {
        +Cost(CarSnapshot, HallCall) int
    }

    Dispatcher --> ElevatorCar : commands via channel
    Dispatcher --> CarSnapshot : reads (immutable)
    Dispatcher --> CostFunction : scores with
    Dispatcher --> HallCall : receives
    Dispatcher --> CarRequest : receives
    LOOKCost ..|> CostFunction
    ElevatorCar ..> CarSnapshot : produces
```

---

## Why Not a Simple Queue?

This is the first question an interviewer will ask. The intuitive answer — "just use a FIFO queue and send the car to each floor in order" — breaks badly under real load.

### FIFO Queue (Rejected)

Calls arrive in order: floor 2↑, floor 9↑, floor 3↑, floor 8↑

```
Car starts at floor 1, processes in arrival order:

  Floor:  1   2   3   4   5   6   7   8   9   10
  Trip 1: ────►
  Trip 2:             ────────────────────────►
  Trip 3:         ◄───
  Trip 4:                             ────────►

Total distance: 1 + 7 + 6 + 5 = 19 floors of travel
```

The car zigzags. Passengers at floor 9 who called *after* floor 3 wait while the car backtracks to floor 3 first.

### Nearest Car (Rejected as primary algorithm)

Always picks the physically closest car. Fails when the closest car is heading in the opposite direction at full speed — it still has to finish its run before it can turn around.

```
Call at floor 6 going Up.
Car A: floor 7, moving Down at full speed.  distance = 1
Car B: floor 3, moving Up toward floor 6.   distance = 3

Nearest-car picks A. But A has to travel to floor 1 (bottom),
reverse, then climb to floor 6 — total extra travel: ~12 floors.
Car B would arrive in 3 floors.
```

### LOOK (Chosen)

Cars sweep in one direction servicing all requests along the way, then reverse at the last request — like a read head on a disk. This minimises total travel distance and prevents starvation.

```
Car at floor 2, moving Up. Pending stops: 4, 7, 9.
New hall call arrives at floor 5 going Up.

  Floor:  1   2   3   4   5   6   7   8   9   10
          C→          ●       ●       ●
                          ↑ new call

Insert 5 into queue (sorted, same direction):
  Stops in order: 4, 5, 7, 9
  Car visits 4 → 5 → 7 → 9, then reverses.

Total travel: 7 floors.
FIFO would have been: 2→4→7→9→5 = 10 floors.
```

The LOOK invariant: **a car never skips a requested floor in its current direction**. This is enforced by the car's stop queue, not by the dispatcher.

---

## Car FSM

### State Diagram

```mermaid
stateDiagram-v2
    [*] --> Idle

    Idle --> MovingUp   : AssignStop(f > currentFloor)
    Idle --> MovingDown : AssignStop(f < currentFloor)

    MovingUp   --> DoorOpening : ArrivedAt(f) && f in stopQueue
    MovingUp   --> MovingUp    : ArrivedAt(f) && f not in stopQueue
    MovingUp   --> MovingDown  : QueueExhaustedUp && pendingStopsBelow
    MovingUp   --> Idle        : QueueExhausted

    MovingDown --> DoorOpening : ArrivedAt(f) && f in stopQueue
    MovingDown --> MovingDown  : ArrivedAt(f) && f not in stopQueue
    MovingDown --> MovingUp    : QueueExhaustedDown && pendingStopsAbove
    MovingDown --> Idle        : QueueExhausted

    DoorOpening --> DoorOpen    : DoorsFullyOpen
    DoorOpen    --> DoorClosing : DwellTimerExpired
    DoorOpen    --> DoorOpen    : ObstructionDetected (reset timer, increment retry)
    DoorOpen    --> Fault       : MaxRetriesExceeded
    DoorClosing --> Idle        : DoorsFullyClosed && queueEmpty
    DoorClosing --> MovingUp    : DoorsFullyClosed && nextStopAbove
    DoorClosing --> MovingDown  : DoorsFullyClosed && nextStopBelow

    Idle        --> Maintenance : SetMode(Maintenance)
    Maintenance --> Idle        : SetMode(Normal)

    MovingUp    --> FireService : FireAlarm
    MovingDown  --> FireService : FireAlarm
    Idle        --> FireService : FireAlarm
    FireService --> Idle        : FireAlarmCleared

    MovingUp    --> Fault : FaultSignal
    MovingDown  --> Fault : FaultSignal
    DoorOpen    --> Fault : FaultSignal
    Fault       --> Idle  : TechnicianReset
```

### Direction Reversal — The LOOK Invariant in Code

```go
// nextStop returns the next floor to visit in the current direction.
// Returns -1 if no stops remain in this direction.
func (c *car) nextStop() Floor {
    best := Floor(-1)
    for _, f := range c.stopQueue {
        if c.direction == Up && f > c.floor {
            if best == -1 || f < best { best = f }
        } else if c.direction == Down && f < c.floor {
            if best == -1 || f > best { best = f }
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
        if opposite == Up && f > c.floor {
            if best == -1 || f < best { best = f }
        } else if opposite == Down && f < c.floor {
            if best == -1 || f > best { best = f }
        }
    }
    return best
}
```

**Why is this in the car, not the dispatcher?**
The car is the authority on its own route. If the dispatcher tried to manage stop order, it would need to hold a lock on the car's queue while computing the next step — creating contention on every sensor event. Keeping order logic in the car means the dispatcher only names a floor; the car decides where that floor fits.

---

## Types

```go
type Floor int
type Direction int

const (
    Up   Direction =  1
    Down Direction = -1
    Idle Direction =  0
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
    Maintenance
    FireService
    Fault
)

// HallCall — immutable value; created when a passenger presses a landing button.
type HallCall struct {
    Floor     Floor
    Direction Direction
    At        time.Time
}

// CarRequest — immutable value; created when a passenger presses a floor button inside.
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
    LoadPercent int
    At          time.Time
}
```

### Interfaces

```go
// ElevatorCar is what the Dispatcher sees.
// Real hardware adapters and in-memory test fakes both implement this.
type ElevatorCar interface {
    ID() CarID
    Snapshot() CarSnapshot         // safe to call from any goroutine
    AssignStop(f Floor) error      // ErrCarUnavailable | ErrCapacityFull
    SetMode(m CarMode) error
}

// CostFunction scores a candidate car against a pending call.
// Lower is better; math.MaxInt means the car cannot serve the call.
type CostFunction interface {
    Cost(snap CarSnapshot, call HallCall) int
}

// Dispatcher is the single entry point for all external requests.
type Dispatcher interface {
    HallCallPressed(call HallCall)
    CarButtonPressed(req CarRequest)
    Snapshots() []CarSnapshot
}
```

---

## LOOK Cost Function — Visualised

The cost function has four cases based on the car's current direction and the call's position.

```
Legend:  C = car position   ● = call floor   ⊤ = last stop in current direction
         → = moving up      ← = moving down

─────────────────────────────────────────────────────────────────
Case 1: Car IDLE
─────────────────────────────────────────────────────────────────

  1   2   3   4   5   6   7   8   9   10
          C               ●
          
  cost = |call - car| = |7 - 3| = 4

─────────────────────────────────────────────────────────────────
Case 2: Car MOVING UP, call is ABOVE, same direction
─────────────────────────────────────────────────────────────────

  1   2   3   4   5   6   7   8   9   10
          C→              ●↑
          
  Car will pass by naturally.
  cost = call - car = 7 - 3 = 4     ← best case

─────────────────────────────────────────────────────────────────
Case 3: Car MOVING UP, call is BELOW (or same floor going Down)
─────────────────────────────────────────────────────────────────

  1   2   3   4   5   6   7   8   9   10
      ●↓      C→                  ⊤
      
  Car must reach its top stop (floor 9), reverse, then come back.
  cost = (top - car) + (top - call)
       = (9 - 3)    + (9 - 2)
       = 6 + 7 = 13

─────────────────────────────────────────────────────────────────
Case 4: Car MOVING DOWN, call is ABOVE (or same floor going Up)
─────────────────────────────────────────────────────────────────

  1   2   3   4   5   6   7   8   9   10
  ⊥           C←              ●↑
  
  Car must reach its bottom stop (floor 1), reverse, then climb.
  cost = (car - bottom) + (call - bottom)
       = (4 - 1)        + (7 - 1)
       = 3 + 6 = 9
─────────────────────────────────────────────────────────────────
```

```go
func (l LOOKCost) Cost(snap CarSnapshot, call HallCall) int {
    if snap.Mode != Normal || snap.LoadPercent >= 100 {
        return math.MaxInt
    }

    pos, req := int(snap.Floor), int(call.Floor)

    switch snap.Direction {
    case Idle:
        return abs(pos - req)

    case Up:
        if call.Direction == Up && req >= pos {
            return req - pos                            // case 2
        }
        top := int(maxStop(snap.StopQueue))
        return (top - pos) + (top - req)               // case 3

    case Down:
        if call.Direction == Down && req <= pos {
            return pos - req                            // case 2 (mirror)
        }
        bottom := int(minStop(snap.StopQueue))
        return (pos - bottom) + (req - bottom)         // case 4
    }
    return math.MaxInt
}
```

---

## Concurrency Model

### The Problem

The Dispatcher and each Car run in separate goroutines. Without discipline:
- Dispatcher reads `car.floor` while the car updates it mid-move → data race.
- Dispatcher computes a cost, then calls `AssignStop` — by the time the call arrives, the car may have moved to a new state that makes the assignment nonsensical.

### The Solution — Snapshot Isolation + Command Channels

```
┌──────────────────────────────────────────────────────────┐
│ HallCall arrives                                          │
│        ↓                                                  │
│  Dispatcher goroutine                                     │
│    1. Snapshot() each car  ← holds RWMutex briefly        │
│    2. Score snapshots      ← pure function, no locks      │
│    3. AssignStop(winner)   ← sends on buffered channel    │
└───────────────────────────────────┬──────────────────────┘
                                    │ channel send (non-blocking)
          ┌─────────────────────────▼────────────────────────┐
          │  Car goroutine  (only writer of CarState)         │
          │    - dequeues commands from channel               │
          │    - dequeues sensor events from sensor channel   │
          │    - runs FSM transition                          │
          │    - writes new state under RWMutex (write lock)  │
          └──────────────────────────────────────────────────┘
```

**Invariant: `CarState` is written by exactly one goroutine (the car's own).**

### Sequence: Hall Call to Door Open

```mermaid
sequenceDiagram
    participant P as Passenger
    participant H as HallPanel
    participant D as Dispatcher
    participant C as ElevatorCar
    participant S as Sensor

    P->>H: presses Up button (floor 5)
    H->>D: HallCallPressed({floor:5, dir:Up})
    D->>C: Snapshot() [all cars]
    C-->>D: CarSnapshot (immutable copy)
    D->>D: score each car via CostFunction
    D->>C: AssignStop(floor 5)  [on channel]
    C->>C: insert floor 5 into stopQueue (sorted)
    C->>C: FSM: Idle → MovingUp
    S->>C: ArrivedAt(floor 5)
    C->>C: FSM: MovingUp → DoorOpening
    C->>C: FSM: DoorOpening → DoorOpen
    C-->>P: doors open
```

### Why Not a Global Lock?

```
❌  Global mutex approach:
    Dispatcher locks all cars → scores → assigns → unlocks
    
    Problems:
    - Every sensor event (arrives ~10/sec per car) blocks waiting for the lock
    - 8 cars × 10 events/sec = 80 contentious lock acquisitions/sec
    - A slow scoring algorithm (e.g. ML model) holds the lock for ms → cars starve
    - Deadlock risk if a car callback reads dispatcher state while lock is held
    
✓  Snapshot + channel approach:
    - Snapshot holds a per-car RWMutex for microseconds (memory copy only)
    - Scoring is pure computation with no locks held
    - AssignStop is a non-blocking channel send
    - Each car's goroutine is the sole writer; no cross-car contention
```

---

## Key Design Decisions and Rejected Alternatives

### 1. Dispatcher reads snapshots, not live state

**Chosen:** `Snapshot()` copies state under a brief `RWMutex`. The dispatcher scores a stable, consistent view.

**Rejected: Passing a reference to `CarState` directly.**
If the dispatcher held a pointer to mutable car state and read it during scoring, the car could change floor mid-read — a data race. Even with a lock, the dispatcher would hold it across the entire scoring loop, blocking all car goroutines.

**Rejected: Callback/push model (car pushes state to dispatcher on every change).**
The dispatcher would need to maintain a continuously updated cache. Under high sensor frequency, the cache would be stale by the time scoring runs anyway — same problem, more complexity.

---

### 2. Car owns its stop queue and ordering

**Chosen:** When `AssignStop(f)` is received, the car inserts `f` into its queue in sorted order relative to the current direction.

**Rejected: Dispatcher computes full route and sends an ordered list.**
The dispatcher would need to know the car's exact queue state at the moment of assignment. By the time the message arrives, the car may have already moved and processed another stop. The dispatcher's computed order would be stale. The car is the only one with up-to-date knowledge of its position.

---

### 3. Fire service bypasses the dispatcher

**Chosen:** `FireAlarm` is sent directly to each car's command channel (highest priority). The dispatcher suspends new assignments during fire mode.

**Rejected: Routing fire alarm through the dispatcher.**
If the dispatcher has a bug, is overloaded, or is being restarted, the fire command is delayed. Safety-critical commands must have the fewest possible failure points. Direct-to-car is the most robust path.

---

### 4. Re-queue failed hall calls with original timestamp

**Chosen:** When a car faults, any unserved hall call assigned to it is re-inserted into the pending queue with its original `At` timestamp.

**Rejected: Drop and let the passenger press the button again.**
The passenger has no way to know their call was dropped. They might wait indefinitely, pressed a button that is now silently ignored.

**Rejected: Re-queue with current timestamp.**
Re-queuing resets the wait time, which means this call could be perpetually deprioritised under high load — effectively dropped.

---

### 5. `CostFunction` as an injectable strategy

**Chosen:** `CostFunction` is an interface. The dispatcher takes it as a dependency. Tests pass in simple fakes; production passes LOOK; a future version could pass a learned model.

**Rejected: Hardcode LOOK in the dispatcher.**
Impossible to test the dispatcher's assignment loop independently of the scoring logic. Also makes A/B testing different algorithms in production impossible without a code change.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two goroutines call `AssignStop` on the same car simultaneously | `AssignStop` sends on a buffered channel. The car goroutine processes commands serially. Both floors are added in the order received. No race. |
| Car reaches weight limit | Car rejects further `AssignStop` with `ErrCapacityFull`. Dispatcher moves to the next best car. |
| All cars are Fault or Maintenance | `assign` finds no eligible car. Call is placed in a retry queue with exponential backoff (2s, 4s, 8s…). After a max-wait threshold, an ops alert is fired. |
| Passenger holds door open repeatedly | Each obstruction resets the dwell timer and increments a retry counter. After `maxDoorRetries` (e.g. 3), the car transitions to `Fault`, opens doors permanently, and alerts maintenance. |
| Car assigned a stop it already passed | `nextStop()` returns -1 for that floor in the current direction. The stop is deferred to the reverse pass. This is correct: the passenger called after the car passed — they wait for the next sweep. |
| Dispatcher restarts mid-flight | On startup, `Snapshot()` is polled from each car to reconstruct the dispatcher's view. Pending (unserved) hall calls are replayed from a write-ahead log. In-transit cars are left alone. |
| New call arrives at same floor the car is already stopped at | Car is in `DoorOpen` state. Dispatcher assigns the floor; car sees the stop is its current floor and door is open, so it simply holds the door open for one more dwell cycle rather than closing and reopening. |

---

## Extension Points

| Extension | Change required |
|---|---|
| **Destination Dispatch** | Replace `HallCall{Floor, Direction}` with `HallCall{Origin, Destination}`. The cost function gains a second term. The car stop queue must track (floor, passenger-group) pairs, not just floors. The FSM is unchanged. |
| **Express / zone elevators** | Add `FloorRange [min, max]` to each car's config. `CostFunction` returns `math.MaxInt` for calls outside the range. Dispatcher logic is unchanged. |
| **VIP / freight priority** | Add `Priority` to `HallCall`. Weighted cost function multiplies base cost by a priority factor. High-priority calls are always cheaper, so they win ties. |
| **Predictive idle parking** | Inject an `IdlePositioner` interface into the dispatcher. Called when a car transitions to `Idle`. Default: stay put. Smart: move to the floor with the highest historical next-call probability for this time of day. |
| **Observability** | Wrap `Dispatcher` and `ElevatorCar` with decorator structs that emit metrics (`wait_time_seconds`, `trip_floors`, `door_fault_total`) — no changes to core logic. |

---

## Staff-Level Summary

```
HallCall / CarRequest
        ↓
   Dispatcher (Façade + Strategy)
     - scores cars via CostFunction interface  ← Strategy pattern
     - reads only immutable CarSnapshots       ← Snapshot pattern
     - sends commands via buffered channels    ← Command pattern
        ↓
   ElevatorCar (State Machine)
     - single goroutine owns all state writes  ← Actor model
     - enforces LOOK direction invariant        ← in nextStop()
     - fire alarm bypasses dispatcher           ← safety invariant
        ↓
   Hardware adapters (injectable interfaces)
     - Motor, Door, Sensors
     - swap real adapter for in-memory fake in tests
```

**The five invariants that must hold — state them explicitly in the interview:**

1. `CarState` is written by exactly one goroutine per car.
2. The dispatcher scores only immutable snapshots, never live mutable state.
3. `AssignStop` is the only cross-goroutine call; it is non-blocking (buffered channel).
4. Fire service bypasses the dispatcher — fewest possible failure points on the safety path.
5. Hall calls are never silently dropped; re-queued with original timestamp on car failure.
