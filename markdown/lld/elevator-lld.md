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

## Core Entities and Relationships

```
Building
  └── has many  ElevatorCar
  └── has many  Floor

Floor
  └── has one   HallPanel  (up/down call buttons)

ElevatorCar
  └── has one   CarPanel   (floor selection buttons)
  └── has one   DoorController
  └── has one   MotorController
  └── owns      CarState   (mutable, mutex-protected)

Dispatcher
  └── observes  all ElevatorCar states
  └── receives  HallCall events
  └── sends     StopAssignment commands to ElevatorCar
```

The key ownership rule: **`CarState` is mutated only by the car's own goroutine**. The `Dispatcher` reads snapshots; it never writes into a car directly.

---

## Types

### Primitives

```go
type Floor int
type Direction int

const (
    Up   Direction = 1
    Down Direction = -1
    Idle Direction = 0
)

type CarID int
```

### Requests

```go
// HallCall is pressed at a floor landing.
type HallCall struct {
    Floor     Floor
    Direction Direction
    At        time.Time
}

// CarRequest is pressed on the panel inside a car.
type CarRequest struct {
    CarID CarID
    Floor Floor
    At    time.Time
}
```

### Car State

```go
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
    Maintenance         // out of dispatch pool
    FireService         // return to lobby, hold open
    Fault               // hardware problem, safe-stopped
)

// CarSnapshot is an immutable read-only view of a car's state.
// The Dispatcher always works from snapshots, never from live mutable state.
type CarSnapshot struct {
    ID          CarID
    Floor       Floor
    Direction   Direction
    Door        DoorState
    Mode        CarMode
    StopQueue   []Floor   // ordered stops in current direction
    LoadPercent int       // 0–100 from weight sensor
    At          time.Time // snapshot timestamp
}
```

### Car Controller Interface

```go
// ElevatorCar is what the Dispatcher sees.
// Implementations can be real hardware adapters or in-memory fakes for tests.
type ElevatorCar interface {
    ID() CarID

    // Snapshot returns a consistent read of current state.
    // Must be safe to call from any goroutine.
    Snapshot() CarSnapshot

    // AssignStop asks the car to add floor f to its stop queue.
    // Returns ErrCarUnavailable if the car is in Maintenance, Fault, or FireService.
    // Returns ErrCapacityFull if adding this stop would exceed the queue limit.
    // The car may reorder its queue but will always visit f.
    AssignStop(f Floor) error

    // SetMode transitions the car to a new operating mode.
    SetMode(m CarMode) error
}
```

### Dispatcher Interface

```go
// Dispatcher is the single entry point for all external requests.
type Dispatcher interface {
    // HallCallPressed is called when a passenger presses an up or down button
    // at a floor landing. It is non-blocking; assignment happens asynchronously.
    HallCallPressed(call HallCall)

    // CarButtonPressed is called when a passenger selects a floor inside a car.
    CarButtonPressed(req CarRequest)

    // Snapshots returns the current state of all cars.
    Snapshots() []CarSnapshot
}
```

---

## Elevator Car FSM

The car FSM runs in its own goroutine. External commands arrive on a channel; sensor events arrive on a separate sensor channel. **The FSM is the only writer of CarState.**

```
States:
  Idle         — parked, queue empty, doors closed
  MovingUp     — traveling upward
  MovingDown   — traveling downward
  DoorOpening  — arrived at floor, opening doors
  DoorOpen     — doors fully open, dwell timer running
  DoorClosing  — doors closing
  Maintenance  — removed from dispatch; manual control only
  FireService  — returning to lobby; hold doors open on arrival
  Fault        — safe-stopped; awaiting technician

Key transitions:

  Idle        + AssignStop          → MovingUp / MovingDown  (based on target vs current floor)
  MovingUp    + ArrivedAtFloor(f)   → DoorOpening            (if f is in stop queue)
  MovingUp    + ArrivedAtFloor(f)   → MovingUp               (if f not in stop queue)
  MovingUp    + QueueExhausted      → Idle                   (no more stops in this direction)
  DoorOpening + DoorsFullyOpen      → DoorOpen
  DoorOpen    + DwellTimerExpired   → DoorClosing
  DoorOpen    + ObstructionCleared  → DoorClosing            (after re-open retry)
  DoorClosing + DoorsFullyClosed    → Idle / MovingUp / MovingDown
  DoorOpen    + ObstructionPersists → DoorOpen               (re-open, increment retry counter)
  DoorOpen    + MaxRetriesExceeded  → Fault
  Any         + FaultSignal         → Fault
  Any         + FireAlarm           → FireService
  Fault       + TechnicianReset     → Idle
```

### Direction Reversal (LOOK invariant)

The car continues in its current direction until the stop queue is exhausted **in that direction**, then reverses. This is the core of the LOOK algorithm expressed as a per-car rule.

```go
// nextStop returns the next floor to visit given current position and direction.
// Returns -1 if there are no more stops in the current direction.
func (c *car) nextStop() Floor {
    best := Floor(-1)
    for _, f := range c.stopQueue {
        if c.direction == Up && f > c.floor {
            if best == -1 || f < best {
                best = f
            }
        } else if c.direction == Down && f < c.floor {
            if best == -1 || f > best {
                best = f
            }
        }
    }
    return best
}

// afterReverse returns the first stop in the opposite direction once
// the current direction is exhausted.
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

---

## Dispatcher: Car Selection Algorithm

### The Cost Function (LOOK-based scoring)

When a `HallCall` arrives, the dispatcher scores every available car and picks the lowest cost.

```go
// cost returns the estimated travel time in floors for car c to answer call hc.
// Lower is better. Returns math.MaxInt if the car cannot serve the call.
func cost(snap CarSnapshot, hc HallCall) int {
    if snap.Mode != Normal {
        return math.MaxInt // unavailable
    }
    if snap.LoadPercent >= 100 {
        return math.MaxInt // full
    }

    pos := int(snap.Floor)
    req := int(hc.Floor)

    switch snap.Direction {
    case Idle:
        return abs(pos - req)

    case Up:
        if hc.Direction == Up && req >= pos {
            // car is heading toward the call in the same direction — will pass by naturally
            return req - pos
        }
        // car must finish its upward journey, reverse, then come back
        top := maxStop(snap.StopQueue) // furthest stop in current direction
        return (int(top) - pos) + (int(top) - req)

    case Down:
        if hc.Direction == Down && req <= pos {
            return pos - req
        }
        bottom := minStop(snap.StopQueue)
        return (pos - int(bottom)) + (req - int(bottom))
    }
    return math.MaxInt
}

func (d *dispatcher) assign(hc HallCall) {
    snaps := d.snapshots() // atomic read of all car states
    best, bestCost := CarID(-1), math.MaxInt
    for _, s := range snaps {
        if c := cost(s, hc); c < bestCost {
            best, bestCost = s.ID, c
        }
    }
    if best == -1 {
        d.requeue(hc) // all cars full or unavailable; retry after backoff
        return
    }
    d.cars[best].AssignStop(hc.Floor)
}
```

### Why This Cost Function?

| Case | Intuition |
|---|---|
| Idle car | Pure distance. No penalty. |
| Moving toward call, same direction | Car passes by naturally — cost is just remaining distance. Best case. |
| Moving toward call, opposite direction | Car must reach its reversal point first, then come back. Cost = trip to end + trip back. |
| Moving away from call | Equivalent to opposite-direction case. |

This prevents the classic mistake of assigning a car that is heading away at full speed just because it is physically closer right now.

---

## Concurrency Model

```
┌─────────────────────────────────────────────────┐
│                 Dispatcher goroutine             │
│  - receives HallCall events on channel           │
│  - calls Snapshot() on each car (lock-free read) │
│  - calls AssignStop() on winning car             │
└───────────────────────┬─────────────────────────┘
                        │ AssignStop (crosses goroutine boundary)
          ┌─────────────▼──────────┐
          │   Car goroutine        │  ← only goroutine that writes CarState
          │   - processes commands │
          │   - processes sensors  │
          │   - runs FSM           │
          └────────────────────────┘
```

**Snapshot isolation**: `Snapshot()` copies state under a per-car `sync.RWMutex`. The dispatcher reads a copy and releases the lock immediately. No dispatcher logic runs under the lock.

**Command delivery**: `AssignStop` sends to a buffered channel owned by the car goroutine. It never blocks the dispatcher (channel full = car is overwhelmed = return `ErrCapacityFull`).

**Why not a global lock?** A single mutex covering all car state creates a bottleneck as car count grows and also risks deadlock if a car callback tries to read dispatcher state.

---

## Key Design Decisions

### 1. Dispatcher reads snapshots, never live state

If the dispatcher read live car state while assigning, a car could change floor mid-decision, causing the cost calculation to use stale data and assign the wrong car. Snapshots make the scoring function pure: same inputs → same output, trivially testable.

### 2. Car owns its stop queue, not the dispatcher

The car re-orders its queue when a new stop is added (insert in sorted order for current direction). This keeps the LOOK invariant local to the car. The dispatcher just names the floor; it does not dictate order.

Tradeoff: the dispatcher cannot see the precise queue order after assignment. It works from a snapshot that may be slightly stale. This is acceptable because the car is the authority on its own route.

### 3. Hall calls are re-queued on car failure, not lost

When a car faults, the dispatcher's health monitor (periodic `Snapshot()` polling) detects `Mode == Fault`. Any `HallCall` that was assigned to that car but not yet served is re-queued with its original timestamp so it retains its wait-time priority.

### 4. Fire service bypasses the dispatcher entirely

A `FireAlarm` signal goes directly to each car's command channel, not through the dispatcher. This prevents a dispatcher bug or overload from delaying an evacuation command. The dispatcher suspends all new assignments when `BuildingMode == FireService`.

---

## Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Two dispatchers assign the same car simultaneously | `AssignStop` is serialized through the car's command channel. The car processes both; both floors are added. No race. |
| Car reaches capacity (weight sensor) | Car rejects further `AssignStop` with `ErrCapacityFull`. Dispatcher re-evaluates remaining cars. |
| All cars in Fault or Maintenance | `assign` finds no eligible car; call is queued with exponential backoff up to a max wait, then surfaces an alert. |
| Passenger holds door open | Each obstruction detection re-opens the door and resets the dwell timer. After `maxDoorRetries` (e.g. 3), car transitions to Fault and alerts maintenance. |
| Car assigned a stop it already passed | The car's `nextStop()` returns -1 for that floor in the current direction; the stop is deferred until the direction reverses. Correct by design. |
| Dispatcher process restarts | On startup, each car's `Snapshot()` is polled to reconstruct dispatcher state. Unassigned hall calls in the pending queue are replayed from a durable log (write-ahead log or persistent queue). |
| Destination Dispatch extension | Replace `HallCall{Floor, Direction}` with `HallCall{Origin, Destination}`. The cost function gains a second term (trip from pick-up to drop-off). The car's stop queue must now track passenger groups, not just floors. This is a significant interface change — worth flagging as a versioned API boundary. |

---

## Extension Points

- **Car type constraints** (freight, VIP): add `CarType` to `ElevatorCar` and a `Constraints` field to `HallCall`. The dispatcher filters eligible cars before scoring.
- **Zoned dispatch** (express elevators): add `FloorRange [min, max]` to each car. `cost()` returns `math.MaxInt` for calls outside the range.
- **Predictive idle parking**: add an `IdlePositioner` interface that the dispatcher calls when a car goes idle. Default: stay put. Smart: move to the floor with the highest predicted next call based on time-of-day histograms.
- **Destination Dispatch**: replace the `HallCall` type and the cost function. Everything else (car FSM, concurrency model, snapshot isolation) is unchanged.
- **Observability hooks**: wrap `Dispatcher` and `ElevatorCar` with decorators that emit metrics (`wait_time_seconds`, `trip_time_seconds`, `door_fault_total`) without touching core logic.

---

## Staff-Level Summary

The design has three clean layers:

```
HallCall / CarRequest
        ↓
   Dispatcher          ← scores cars using LOOK cost function on snapshots
        ↓
   ElevatorCar         ← FSM, owns stop queue, serializes all writes through its goroutine
        ↓
   Hardware adapters   ← Motor, Door, Sensors (injectable for tests)
```

The invariants that must hold:

1. `CarState` is written by exactly one goroutine per car.
2. The dispatcher scores only immutable snapshots.
3. `AssignStop` is the only cross-boundary call; it is non-blocking (buffered channel).
4. Fire service bypasses the dispatcher to eliminate a single point of failure on the safety path.
5. Hall calls are never silently dropped; they are re-queued with their original timestamps on car failure.
