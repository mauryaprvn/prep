# Elevator System LLD

> Design the control system for a group of elevators in one building. Passengers press an Up or Down hall button on each floor and a floor button inside a car. A scheduler uses a rule to send a car to each call. Each car has a door, a motor and sensors. Displays show where each car goes. The system must handle faults, full cars, maintenance and a fire alarm.

## 1. Interview Positioning

What the interviewer grades:

- A stop records a direction. A hall call for Up at floor 4 must not open the door of a car that goes down.
- LOOK inside each car: keep the direction while a stop lies ahead, and turn only when no stop does.
- Car selection as a cost function behind an interface. The LOOK cost counts the turns a car makes before it reaches the call: zero, one or two.
- The car as a state machine, with the door as a separate lifecycle: reopen, nudge, and a timeout that puts the car in `Fault`.
- One goroutine owns each car. Other goroutines send events to it and read an immutable snapshot.
- No hall call is dropped. A faulted or full car releases its hall calls, and the dispatcher assigns them again.
- Fire recall reaches each car without the dispatcher.

**Staff signal:** The dispatcher picks which car, the car picks the order of its stops, and the candidate names the invariant each side keeps.

## 2. What Are We Designing?

The software between the buttons and the hardware controller. The figure shows every message in the design. Hall buttons go to the dispatcher. Car buttons, sensors and timers go straight to their car.

![Who sends what to whom](assets/elevator-lld/01-system-overview.svg)

| Action | What it does | Writes? |
|---|---|---|
| `Press` | A hall button: light the button and give the call to one car. | Yes |
| `AddStop` | A car button: add a floor to that car's stops. | Yes |
| `Snapshot` | Return an immutable copy of one car's state. | No |
| `FireRecall` | Send every car to the recall floor and hold the door open. | Yes |
| `SetMaintenance` | Take a car out of the pool after it finishes its car calls. | Yes |
| `Reset` | Return a car to the pool after `Fault` or `FireRecall`. | Yes |

Out of scope: motor control and safety interlocks (the hardware controller does them), destination dispatch (see Extension Points), firefighter Phase II, and several buildings.

## 3. Glossary

| Term | Meaning in this design |
|---|---|
| Hall call | A lit Up or Down button at a landing. It has a floor and a direction. |
| Car call | A lit floor button inside a car. It has a floor only. |
| Stop | A reason for a car to open its door at a floor: a car call, a hall call Up, or a hall call Down. |
| Sweep | The travel of a car in one direction while a stop lies ahead. |
| Turn point | The floor where a car reverses because no stop lies ahead. |
| Slow-down point | The position before a floor where the hardware must start to brake. The car decides to stop or pass there. |
| Pool | The cars that may get hall calls: cars in `Idle`, `Moving` or `Stopped` with no maintenance request. |
| Dispatcher | The component that gives each hall call to one car. |
| Car state | The `State` of the whole car: `Idle`, `Moving`, `Stopped`, `Fault`, `Maintenance` or `FireRecall`. |
| Door state | The `DoorState` of the door only: `DoorClosed`, `DoorOpening`, `DoorOpen`, `DoorClosing` or `DoorNudging`. The car stays `Stopped` through a full door cycle. |
| Snapshot | An immutable copy of the fields of one car: car state, door state, floor, direction, stops, `Full` and `InPool`. The car publishes a new one after each event. Other goroutines read it without a lock. |
| Release | A car gives a hall call back to the dispatcher, which assigns it again. |
| Door move | The door is `Opening`, `Closing` or `Nudging`: the motor runs, for 1 to 2 s. A sensor event ends the move: `DoorFullyOpen`, `DoorFullyClosed`, or `DoorBlocked` during `Closing`. |
| Dwell | The time the door stays fully open before it closes. When it ends, `DwellExpired` fires. |
| Door limit | The longest time a door move may take. If no sensor event ends the move in this time, `DoorTimeout` fires and the car goes to `Fault`. |
| Reopen | The door opens again because the light curtain saw an object during `Closing`. |
| Nudge | A slow close with a buzzer that ignores the light curtain. |
| Recall floor | The floor where every car goes on a fire alarm. Here, floor 0. |
| Lantern | The arrow light and chime over a car door. It shows the direction the car will leave in. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Up/Down hall buttons, or destination panels at the landing? | Up/Down gives `HallCall{Floor, Dir}`. Destination panels give the destination at the press, so the dispatcher assigns a car and shows it to the passenger. |
| Does the passenger see which car will come? | With Up/Down buttons, no. The lantern shows it at arrival. So the dispatcher can move a call to another car and nobody sees a change. |
| How many floors and cars? | One cost function over all cars is enough for about 16 cars. A taller building splits cars into zones, which is a filter in the cost function. |
| Who enforces motion safety? | The hardware controller. The software sends intent only, so `Hardware` stays small and tests can replace it. |
| Must a car fault mid-trip be handled? | Yes. A `Fault` state, and a release of the car's hall calls to other cars. |
| Is there a load sensor? | A full car passes hall calls and releases them. An overloaded car keeps its door open. |
| Is fire recall required? | Yes. A `FireRecall` state that the fire panel triggers on each car, without the dispatcher. |
| Average wait or worst-case wait? | LOOK gives every stop a bound: one full sweep each way. A pure nearest-stop rule can make a passenger wait forever. |

**Assumptions:** Up/Down hall buttons; one group of cars that serves every floor; a load sensor; fire recall (Phase I); the hardware controller enforces the interlocks. The examples use floors 0 to 9, cars A and B, and floor 0 as the recall floor.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Serve car calls in sweep order | Car A is at 0. Passengers press 5, 2 and 8. | The door opens at 2, 5, then 8. |
| Hall calls keep their direction | Car A at 0 has a car call to 8. Hall calls arrive: Down at 4, Up at 6. | The door opens at 6 and 8 on the way up, then at 4 on the way down. |
| Pick the cheapest car | Car A is at 6 and goes down to 0. Car B is at 2 and goes up. A passenger presses Up at 7. | Car B gets the call. It is 5 floors away; car A is 13. |
| One car for each hall call | Three passengers press Up at 5. | One car gets the call. The button lights once. |
| Door safety | A passenger blocks the doorway two times. | The door reopens two times, then nudges closed. |
| Fault | The door does not close in time. | The car goes to `Fault`. Its hall calls go to other cars. |
| Full car | Car A carries 85% of its rated load. | It passes hall calls and releases them. It still stops for car calls. |
| Fire recall | The fire alarm starts. | Every car goes to floor 0, opens its door and stays. Hall buttons stop. |
| Maintenance | A technician turns the key in car B. | Car B releases its hall calls, finishes its car calls, then leaves the pool. |

## 6. How We Derive the Entities

**Nouns:** building, floor, elevator, passenger, hall button, car button, scheduler, rule, door, motor, sensor, display, fault, load, maintenance, fire alarm.

| Noun | Becomes | Reason |
|---|---|---|
| Building | Attribute → `Config.Floors` | Configuration only. It has no behaviour in software. |
| Floor | Value Object → `Floor` | An integer. Two floors with the same number are the same floor. |
| Elevator | Entity → `Car` | It has an identity, a state machine and a lifecycle. "Car" is the one name in this note. |
| Passenger | Attribute → `Car.load` | The system has no passenger identity. A passenger exists only as a call and as load. |
| Hall button | Event → `HallCall` | A press is a fact: a floor and a direction. The dispatcher keeps it until a car serves it. |
| Car button | Event → `Event` | An `Event` of kind `AddStop` with `StopCar`. It goes straight to its car, because no other car can serve it. |
| Scheduler | Entity → `Dispatcher` | It holds the hall-call table, and each call in it lives from the press until `Served`. |
| Rule | Interface → `CostFunc` | A strategy: a swappable score for one car and one call. |
| Door | Attribute → `Car.door` | It has its own state machine, but no identity apart from its car. |
| Motor | Interface → `Hardware` | A port to the hardware controller. Software sends intent; the controller enforces safety. |
| Sensor | Event → `Event` | Each signal becomes an `Event`: `FloorReached`, `DoorFullyOpen`, `DoorBlocked`, `LoadChanged`. |
| Display | Interface → `HallPanel` | A port: button lamps and lanterns. It never decides anything. |
| Fault | Attribute → `Car.state` | The state `Fault`. The car leaves the pool until `Reset`. |
| Load | Attribute → `Snapshot.Full` | A percentage from the weight sensor. The dispatcher reads only "full or not". |
| Maintenance | Attribute → `Car.state` | The state `Maintenance`, reached after the car finishes its car calls. |
| Fire alarm | Event → `Event` | An `Event` of kind `StartFireRecall`, sent to each car. |

```text
Car         own one car's state; run its state machine and LOOK sweep in one goroutine
Stops       hold the stops of one car by floor; decide stop, turn and serve
Dispatcher  give each hall call to one car; keep each call until a car serves it
CostFunc    score one car for one hall call
LOOKCost    count the floors a car travels before it reaches the call
Snapshot    give other goroutines an immutable copy of one car's state
HallCall    record a lit hall button: a floor and a direction
Event       carry one input to a car: a command, a sensor signal or a timer
Config      hold the building and timing settings of a car
Elevator    give the dispatcher its view of a car
Hardware    send motion and door intent to the hardware controller
HallPanel   light hall buttons and lanterns
Listener    receive Served, Released and Available from a car
Clock       start timers; tests replace it with a fake
```

## 7. Core Types

The full code, with a test for each example in this note, is in [labs/lld/elevator](../../labs/lld/elevator/). Run it with `go test -race ./...`.

### Primitives and Enums

```go
type Floor int
type CarID string

// Direction is the way a car travels, or the way a passenger wants to go.
type Direction int8

const (
	Down Direction = -1
	None Direction = 0 // the car has no work
	Up   Direction = 1
)

// Stop is a set of reasons to open the door at one floor.
// Each reason has its own bit, so one floor can hold any mix of them.
//
//	s[f]   bits   meaning
//	0      000    no stop
//	1      001    Car
//	2      010    Up
//	3      011    Car + Up
//	4      100    Down
//	5      101    Car + Down
//	6      110    Up + Down
//	7      111    Car + Up + Down
type Stop uint8

const (
	StopCar  Stop = 1 << iota // bit 0, value 1: a passenger in the car pressed this floor
	StopUp                    // bit 1, value 2: a passenger at the landing pressed Up
	StopDown                  // bit 2, value 4: a passenger at the landing pressed Down
)

// State is the top-level state of a car.
type State int

const (
	Idle        State = iota // no stops; door closed
	Moving                   // the motor runs in Dir
	Stopped                  // the car stands at Floor; the door cycle runs
	Fault                    // the hardware reported a fault; out of the pool until Reset
	Maintenance              // a technician owns the car
	FireRecall               // go to the recall floor, open the door, stay
)

type DoorState int

const (
	DoorClosed DoorState = iota
	DoorOpening
	DoorOpen
	DoorClosing
	DoorNudging // slow close with a buzzer; the light curtain is ignored
)

// EventKind names one input to a car.
type EventKind int

const (
	AddStop         EventKind = iota // command: Floor, Stop
	SetMaintenance                   // command: On
	StartFireRecall                  // command
	Reset                            // command: a technician clears Fault or FireRecall
	FloorReached                     // sensor: Floor; the car is at the slow-down point
	DoorFullyOpen                    // sensor
	DoorFullyClosed                  // sensor: closed and locked
	DoorBlocked                      // sensor: the light curtain sees an object
	LoadChanged                      // sensor: Load, percent of rated load
	HardwareFault                    // sensor
	DwellExpired                     // timer: Gen
	DoorTimeout                      // timer: Gen; a door move took too long
)
```

### Value Types

All value types are immutable after creation. A goroutine that receives one may keep it without a lock.

```go
// HallCall is a lit hall button. It is also the key of the dispatcher's table.
type HallCall struct {
	Floor Floor
	Dir   Direction
}

// Event is one input to a car. Each kind uses only the fields named in its comment.
type Event struct {
	Kind  EventKind
	Floor Floor
	Stop  Stop
	On    bool
	Load  int
	Gen   uint64 // timer generation; the car ignores a timer from an old generation
}

// Snapshot is an immutable copy of one car's state.
// The car publishes a new one after each event.
type Snapshot struct {
	ID     CarID
	State  State
	Floor  Floor // the last floor reached
	Dir    Direction
	Door   DoorState
	Stops  Stops // a copy
	Full   bool  // load at or above Config.BypassLoad
	InPool bool  // the dispatcher may give this car hall calls
}

type Config struct {
	Floors      int
	RecallFloor Floor
	Dwell       time.Duration // how long the door stays open
	DoorLimit   time.Duration // the longest time a door move may take
	MaxReopens  int           // reopens in one door cycle before the door nudges
	BypassLoad  int           // percent; a car at or above it passes hall calls
	OverLoad    int           // percent; above it the door stays open
}
```

### Interfaces

```go
// Elevator is called by Dispatcher; implemented by Car and by a fake in tests.
type Elevator interface {
	ID() CarID
	Snapshot() Snapshot   // never blocks
	TrySend(ev Event) bool // false when the inbox is full
}

// CostFunc is called by Dispatcher; implemented by LOOKCost.
// It scores one car for one hall call. Lower is better; Ineligible excludes the car.
type CostFunc interface {
	Cost(s Snapshot, call HallCall) int
}

// Hardware is called by Car; implemented by the controller adapter and by a fake in tests.
type Hardware interface {
	Move(d Direction)     // run the motor; the controller reverses safely if needed
	StopAt(f Floor)       // stop level with floor f
	OpenDoor()
	CloseDoor(nudge bool) // nudge: slow close, buzzer, light curtain off
}

// HallPanel is called by Dispatcher; implemented by the landing hardware adapter.
type HallPanel interface {
	Lamp(f Floor, d Direction, on bool)      // the light in a hall button
	Lantern(car CarID, f Floor, d Direction) // the arrow and chime over a car door
}

// Listener is called by Car after it publishes a snapshot; implemented by Dispatcher.
type Listener interface {
	Served(car CarID, call HallCall)      // the door opened for this hall call
	Released(car CarID, calls []HallCall) // the car gives these hall calls back
	Available(car CarID)                  // the car is back in the pool
}

// Clock is called by Car to start timers; implemented by RealClock and by a fake in tests.
type Clock interface {
	AfterFunc(d time.Duration, f func())
}
```

### Entities

```go
// Stops is one car's table of every floor in the building: s[f] is floor f.
// Its length is cfg.Floors and never changes. It is not a list of calls.
// A call sets a bit in the entry of its floor; s[f] == 0 means no stop at f.
//
//   - Each entry is a bit set of StopCar, StopUp and StopDown. One floor can
//     hold StopUp and StopDown at the same time: two passengers, two hall buttons.
//   - The dispatcher gives a hall call to the car with the lowest predicted cost.
//     It can give a Down call to a car that goes Up.
//   - Assignment only sets the bit here (stops[f] |= st). The car does not stop at once.
//   - At each floor, ShouldStop checks the bits against the car's direction:
//     a car call stops the car, a hall call the same way stops the car,
//     and a hall call the other way waits while stops lie ahead.
//   - When the door opens, Serve clears only the bits that this stop satisfies.
//     A Down call stays set if the car opened its door on the way Up.
//
// Example: a car goes Up from 2, has a stop at 8, and gets a Down call at 5.
// It passes 5, stops at 8, turns Down, then stops at 5.
type Stops []Stop

// Car is one elevator. One goroutine, Run, owns every field below inbox.
type Car struct {
	id    CarID
	cfg   Config
	hw    Hardware
	clock Clock
	out   Listener
	inbox chan Event                // buffered, 64
	snap  atomic.Pointer[Snapshot] // the last published state

	state     State
	floor     Floor
	dir       Direction
	door      DoorState
	stops     Stops
	load      int
	reopens   int      // reopens in this door cycle
	gen       uint64   // the generation of the one live timer
	toService bool     // maintenance requested: finish car calls, then stop
	notes     []func() // listener calls, run after the snapshot is published
}

// Dispatcher gives each hall call to one car. It holds every call from the press until Served.
type Dispatcher struct {
	mu     sync.Mutex
	cars   []Elevator
	cost   CostFunc
	panel  HallPanel
	calls  map[HallCall]*callState
	seq    uint64
	onFire bool
}

type callState struct {
	car CarID  // "" while the call waits for a car
	seq uint64 // press order; a released call keeps its place
}
```

## 8. Entity and Communication Diagram

```mermaid
classDiagram
    direction LR
    %% ── Interfaces ──
    class Elevator {
        <<interface>>
        +ID() CarID
        +Snapshot() Snapshot
        +TrySend(ev Event) bool
    }
    class CostFunc {
        <<interface>>
        +Cost(s Snapshot, call HallCall) int
    }
    class Hardware {
        <<interface>>
        +Move(d Direction) void
        +StopAt(f Floor) void
        +OpenDoor() void
        +CloseDoor(nudge bool) void
    }
    class HallPanel {
        <<interface>>
        +Lamp(f Floor, d Direction, on bool) void
        +Lantern(car CarID, f Floor, d Direction) void
    }
    class Listener {
        <<interface>>
        +Served(car CarID, call HallCall) void
        +Released(car CarID, calls HallCall[]) void
        +Available(car CarID) void
    }
    class Clock {
        <<interface>>
        +AfterFunc(d Duration, f func) void
    }
    %% ── Concrete classes ──
    class Car {
        -inbox chan~Event~
        -snap atomic.Pointer~Snapshot~
        -state State
        -floor Floor
        -dir Direction
        -door DoorState
        -stops Stops
        -reopens int
        -gen uint64
        +ID() CarID
        +Snapshot() Snapshot
        +TrySend(ev Event) bool
        +Send(ev Event) void
        +Run(done chan) void
        +Handle(ev Event) void
    }
    class Dispatcher {
        -mu Mutex
        -calls map~HallCall,callState~
        -seq uint64
        -onFire bool
        +Press(call HallCall) void
        +Served(car CarID, call HallCall) void
        +Released(car CarID, calls HallCall[]) void
        +Available(car CarID) void
        +Retry() void
        +FireRecall() void
        -assign(call HallCall) void
        -rank(call HallCall) Elevator[]
    }
    class LOOKCost {
        +Cost(s Snapshot, call HallCall) int
    }
    class Stops {
        +ShouldStop(f Floor, d Direction) bool
        +Next(f Floor, d Direction) Direction
        +Serve(f Floor, d Direction) Direction
    }
    class callState {
        +car CarID
        +seq uint64
    }
    %% ── Value types ──
    class HallCall {
        +Floor Floor
        +Dir Direction
    }
    class Event {
        +Kind EventKind
        +Floor Floor
        +Stop Stop
        +On bool
        +Load int
        +Gen uint64
    }
    class Snapshot {
        +ID CarID
        +State State
        +Floor Floor
        +Dir Direction
        +Door DoorState
        +Stops Stops
        +Full bool
        +InPool bool
    }
    class Config {
        +Floors int
        +RecallFloor Floor
        +Dwell Duration
        +DoorLimit Duration
        +MaxReopens int
        +BypassLoad int
        +OverLoad int
    }
    %% ── Realizations ──
    Car ..|> Elevator
    LOOKCost ..|> CostFunc
    Dispatcher ..|> Listener
    %% ── Aggregations (injected) ──
    Dispatcher "1" o-- "*" Elevator : assigns to
    Dispatcher "1" o-- "1" CostFunc : scores with
    Dispatcher "1" o-- "1" HallPanel : lights
    Car "1" o-- "1" Hardware : drives
    Car "1" o-- "1" Listener : reports to
    Car "1" o-- "1" Clock : times with
    %% ── Compositions ──
    Car "1" *-- "1" Stops : owns
    Car "1" *-- "1" Config : owns
    Dispatcher "1" *-- "*" callState : hall-call table
    %% ── Dependencies ──
    Car ..> Snapshot : publishes
    Car ..> Event : receives
    Dispatcher ..> HallCall : receives
    CostFunc ..> Snapshot : reads
```

## 9. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| State | `Car`, `State`, `DoorState` | Each event is legal only in some states. Boolean flags allow "motor on with the door open"; one state value does not. |
| Strategy | `CostFunc`, `LOOKCost` | The car-selection rule changes per building and per hour. The dispatcher loop and its tests do not change. |
| Actor | `Car` | Sensors, timers and the dispatcher all change one car. One goroutine applies their events in arrival order, so no data race can occur. |
| Command | `Event` | Commands, sensor signals and timers are values in one inbox. The sender does not wait while the car is busy. |
| Immutable snapshot | `Snapshot` | The dispatcher scores every car without a lock on any car. It can never read half a change. |
| Observer | `Listener`, `Dispatcher` | The car reports `Served` and `Released` without knowledge of the dispatcher. A test records the same calls. |
| Adapter (port) | `Hardware`, `HallPanel`, `Clock` | Production wraps the controller and real time. Tests use fakes, so every scenario in this note runs without hardware. |

### SOLID in This Design

**Single Responsibility:** `Stops` changes when the stop order rule changes. `LOOKCost` changes when the selection rule changes. `Car` changes when the state machine changes. `Dispatcher` changes when the life of a hall call changes.

**Open/Closed:** an ETA cost that adds door time is a new `CostFunc`. Destination dispatch is a new `CostFunc` and a wider `HallCall`. `Car` and `Stops` do not change in either case.

**Liskov Substitution:** every `CostFunc` must return `Ineligible` for a car that is not in the pool or is full, and must not change the snapshot. Every `Elevator` must never block in `Snapshot` or `TrySend`, because the dispatcher calls both under its lock.

**Interface Segregation:** `Elevator` gives the dispatcher three methods, not the car's internals. `Hardware` holds motion and door commands only. If lights or fans join it, split it into `Motion` and `Doors`, so a door test does not fake the motor.

**Dependency Inversion:** `Car` holds `Hardware`, `Clock` and `Listener`. `Dispatcher` holds `Elevator`, `CostFunc` and `HallPanel`. `NewCar` and `NewDispatcher` receive all of them; no business method constructs a dependency.

## 10. Conceptual Foundations

### State machine

A finite state machine has three properties:

1. The system is in exactly one state at a time.
2. It changes state only through a listed transition.
3. An event triggers each transition. A guard can block it, and an effect can follow it.

Three flags `moving`, `doorOpen` and `fault` give 8 combinations. Some are illegal, for example `moving` and `doorOpen` both true. Each caller must check for them. A single `state` field cannot hold an illegal combination. In Go, the machine is a `switch` on the event in `Handle`, with guards on `c.state` and `c.door`.

### LOOK

LOOK is a disk-scheduling algorithm that fits a car well:

1. The car keeps its direction while a stop lies ahead.
2. It turns at the last stop, not at the end of the shaft (that variant is SCAN).
3. Each stop waits at most one sweep up and one sweep down.

The nearest-stop rule (SSTF) travels fewer floors on average, but a stream of new nearby stops can make a far stop wait forever. LOOK gives a bound.

### Actor

An actor is a goroutine with three properties:

1. It owns its state. No other goroutine reads or writes those fields.
2. It receives work only as messages on its inbox.
3. It handles one message at a time, in arrival order.

The car needs this because three sources change it: the dispatcher, the sensors and its own timers. A mutex stops a data race, but it does not order the events. It also tempts code to call hardware while it holds the lock. The Go form is one channel, one `for`/`select` loop, and an `atomic.Pointer` that publishes a copy for readers.

## 11. External Inputs

| Physical signal | Source | Event |
|---|---|---|
| Car reaches the slow-down point of a floor | Floor sensor in the shaft | `FloorReached{Floor}` |
| Door fully open | Door operator limit switch | `DoorFullyOpen` |
| Door fully closed and locked | Door lock contact | `DoorFullyClosed` |
| Object in the doorway | Light curtain | `DoorBlocked` |
| Load changes | Weight sensor under the car floor | `LoadChanged{Load}` |
| Controller error | Hardware controller | `HardwareFault` |
| Floor button inside the car | Car panel | `AddStop{Floor, StopCar}` |
| Fire alarm | Fire panel | `StartFireRecall` |
| Dwell or door limit ends | `Clock` | `DwellExpired{Gen}`, `DoorTimeout{Gen}` |

`Event` is in Core Types. Each kind uses only the fields named in its comment.

The adapters call `car.Send(ev)`, which waits for room in the inbox. A sensor event must not be lost: a lost `FloorReached` puts the car one floor off. Commands go the other way through `Hardware`. Tests replace both sides: they call `Handle` directly and record `Hardware` calls in a fake.

> [!IMPORTANT]
> `FloorReached` arrives at the slow-down point, before the car is level with the floor. The car decides to stop or pass at that moment. A stop that arrives later waits for the next sweep in that direction.

## 12. State Machine: Car

![State machine: Car](assets/elevator-lld/02-car-state-machine.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | start | | Idle | publish snapshot |
| Idle | AddStop | stop at another floor | Moving | Move(dir) |
| Idle | AddStop | stop at this floor | Stopped | open door; Served for a hall call |
| Idle | SetMaintenance(on) | | Maintenance | release hall calls |
| Idle | StartFireRecall | | FireRecall | release hall calls; Move toward the recall floor |
| Idle | HardwareFault | | Fault | release hall calls |
| Moving | FloorReached | ShouldStop is false | Moving | set floor |
| Moving | FloorReached | ShouldStop is true | Stopped | StopAt; open door; Served for a hall call |
| Moving | FloorReached | car full | Moving | release hall calls at this floor |
| Moving | SetMaintenance(on) | | Moving | release hall calls; keep car calls |
| Moving | StartFireRecall | | FireRecall | release hall calls; clear stops; Move toward the recall floor |
| Moving | HardwareFault | | Fault | release hall calls |
| Stopped | AddStop | this floor, same direction | Stopped | hold or reopen the door; Served |
| Stopped | DoorFullyClosed | stops remain in the Next direction | Moving | Move(dir) |
| Stopped | DoorFullyClosed | turn point with a hall call the other way here | Stopped | reopen door; Served |
| Stopped | DoorFullyClosed | no stops; maintenance requested | Maintenance | |
| Stopped | DoorFullyClosed | no stops | Idle | |
| Stopped | SetMaintenance(on) | | Stopped | release hall calls; keep car calls |
| Stopped | DoorTimeout | | Fault | release hall calls |
| Stopped | HardwareFault | | Fault | release hall calls |
| Stopped | StartFireRecall | | FireRecall | release hall calls; clear stops; nudge the door closed |
| Maintenance | SetMaintenance(off) | | Idle | Available |
| Fault | Reset | | Idle | Available |
| FireRecall | FloorReached | recall floor | FireRecall | StopAt; open door; hold it open |
| FireRecall | Reset | door open | Stopped | start dwell; Available |
| FireRecall | Reset | door closed | Idle | Available |

`decide` runs each time the car stands with its door closed: in `Idle` after `AddStop`, and in `Stopped` after `DoorFullyClosed`. It holds three rows of the table:

```go
func (c *Car) decide() {
	if c.state == FireRecall {
		c.headToRecall()
		return
	}
	f := c.floor
	dir := c.stops.Next(f, c.dir)
	switch {
	case c.stops[f] != 0 && (dir == None || dir != c.dir):
		c.openDoors() // a call here, or the call the other way at the turn point
	case dir != None:
		c.state, c.dir = Moving, dir
		c.hw.Move(dir)
	case c.toService:
		c.state, c.dir = Maintenance, None
	default:
		c.state, c.dir = Idle, None
	}
}
```

`leavePool` is the one path into `Fault` and `FireRecall`. It clears every stop and collects the hall calls, so the dispatcher can give them to other cars:

```go
func (c *Car) leavePool(s State) {
	c.state = s
	c.gen++ // any live timer is now stale
	var calls []HallCall
	for f := range c.stops {
		for _, d := range []Direction{Up, Down} {
			if c.stops[f]&hallStop(d) != 0 {
				calls = append(calls, HallCall{Floor(f), d})
			}
		}
		c.stops[f] = 0
	}
	if len(calls) > 0 {
		c.note(func() { c.out.Released(c.id, calls) })
	}
}
```

A car in `Fault` or `Maintenance` ignores `StartFireRecall`. A faulted car must not move, and a car in maintenance is under a technician's manual control.

## 13. Sub-Component Lifecycle: Door

Most faults of a car occur at the door. Its moves need sensor confirmation, a passenger can block it at any time, and two timers race with the sensors. The states in the figure and the table are the `DoorState` values without the `Door` prefix.

The door is still in `Closed` and `Open`. It moves in `Opening`, `Closing` and `Nudging`. Two timers watch the door, one for each kind of state:

| Timer | Event | Starts when | In a normal stop | Effect when it fires |
|---|---|---|---|---|
| `Dwell`, 3 to 5 s | `DwellExpired` | The door reaches `Open` | It fires. | Close the door, or restart the dwell if the car is overloaded. |
| `DoorLimit`, 10 to 15 s | `DoorTimeout` | A door move starts | It does not fire. The sensor event comes first, and the timer becomes stale. | The motor or the track is stuck: the car goes to `Fault`. |

`Dwell` is a planned wait for passengers. `DoorLimit` is a watchdog that acts only when the hardware fails.

![Sub-component lifecycle: Door](assets/elevator-lld/03-door-lifecycle.svg)

| From | Event | Guard | To | Effect |
|---|---|---|---|---|
| [*] | start | | Closed | |
| Closed | open command | the car stops at a floor | Opening | OpenDoor; start DoorLimit |
| Opening | DoorFullyOpen | | Open | start Dwell |
| Opening | DoorTimeout | | Fault | car leaves the pool |
| Open | AddStop | a call at this floor | Open | restart Dwell; Served |
| Open | DwellExpired | load > OverLoad | Open | restart Dwell |
| Open | DwellExpired | reopens < MaxReopens | Closing | CloseDoor; start DoorLimit |
| Open | DwellExpired | reopens ≥ MaxReopens | Nudging | CloseDoor(nudge); start DoorLimit |
| Closing | DoorBlocked | | Opening | reopens++; OpenDoor; start DoorLimit |
| Closing | AddStop | a call at this floor, same direction | Opening | OpenDoor; Served |
| Closing | DoorFullyClosed | | Closed | reopens = 0; decide() |
| Closing | DoorTimeout | | Fault | car leaves the pool |
| Nudging | DoorBlocked | | Nudging | ignore |
| Nudging | DoorFullyClosed | | Closed | reopens = 0; decide() |
| Nudging | DoorTimeout | | Fault | car leaves the pool |

### Normal stop at floor 6

```text
FloorReached(6)    ShouldStop is true: hall call Up at 6
   │  hw.StopAt(6), hw.OpenDoor(), timer DoorLimit (gen 1)
   │  Served(A, 6 Up) → dispatcher: lamp 6▲ off, lantern A 6▲
   ▼
┌─────────┐
│ Opening │
└────┬────┘
     │ DoorFullyOpen
     │ timer Dwell (gen 2); the gen 1 timer is now stale
     ▼
┌─────────┐
│  Open   │   passengers leave and enter
└────┬────┘
     │ DwellExpired (gen 2)
     │ hw.CloseDoor(false), timer DoorLimit (gen 3)
     ▼
┌─────────┐
│ Closing │
└────┬────┘
     │ DoorFullyClosed: reopens = 0, gen 4
     ▼
┌─────────┐
│ Closed  │ ──► decide(): Move(Up), reopen at the turn point, or Idle
└─────────┘
```

### Blocked doorway, MaxReopens = 2

```text
reopens = 0   DwellExpired      → Closing   CloseDoor(false)
              DoorBlocked       → Opening   reopens = 1, OpenDoor
              DoorFullyOpen     → Open      start Dwell
reopens = 1   DwellExpired      → Closing   CloseDoor(false)
              DoorBlocked       → Opening   reopens = 2, OpenDoor
              DoorFullyOpen     → Open      start Dwell
reopens = 2   DwellExpired      → Nudging   CloseDoor(true): slow, buzzer
              DoorBlocked       → Nudging   ignored
              DoorFullyClosed   → Closed    reopens = 0, decide()
```

A hand in the doorway is normal, so it must not fault the car. A bag that stays in the doorway must not hold the car for ever, so the door nudges. The door edge still limits its force in hardware. Only a door that does not finish a move within `DoorLimit` puts the car in `Fault`.

### Stale timers

Each door move, and each arrival at `Open`, starts a timer. An old timer can fire after the door has changed state. A passenger presses floor 4 again while the door is open at 4: the dwell restarts. The first dwell timer then fires 2 seconds later and, without a check, closes the door early.

```go
// startTimer replaces the live timer. A new generation makes the old timer a no-op.
func (c *Car) startTimer(kind EventKind, d time.Duration) {
	c.gen++
	gen := c.gen
	c.clock.AfterFunc(d, func() { c.Send(Event{Kind: kind, Gen: gen}) })
}

func (c *Car) doorEvent(ev Event) {
	if (ev.Kind == DwellExpired || ev.Kind == DoorTimeout) && ev.Gen != c.gen {
		return // a timer from an earlier door move
	}
	switch {
	case ev.Kind == DoorTimeout:
		c.leavePool(Fault)
	case ev.Kind == DoorFullyOpen && c.door == DoorOpening:
		c.door = DoorOpen
		if c.state == FireRecall {
			c.gen++ // hold the door open; no dwell
			return
		}
		c.startTimer(DwellExpired, c.cfg.Dwell)
	case ev.Kind == DwellExpired && c.door == DoorOpen:
		if c.load > c.cfg.OverLoad {
			c.startTimer(DwellExpired, c.cfg.Dwell) // stay open until someone leaves
			return
		}
		c.closeDoors() // CloseDoor(nudge) when reopens >= MaxReopens
	case ev.Kind == DoorBlocked && c.door == DoorClosing:
		c.reopens++
		c.door = DoorOpening
		c.hw.OpenDoor()
		c.startTimer(DoorTimeout, c.cfg.DoorLimit)
	case ev.Kind == DoorFullyClosed && (c.door == DoorClosing || c.door == DoorNudging):
		c.door, c.reopens = DoorClosed, 0
		c.gen++
		c.decide()
	}
}
```

A `time.Timer` cannot be stopped reliably once its function has started, so the generation check is the fix. The car has one live timer at a time: the door limit during a move, the dwell while the door is open.

> [!WARNING]
> Without the generation check, the bug shows only under load. The door closes on a passenger after a second press of the same floor.

### Timer and load limits

| Value | Too low | Too high | Typical |
|---|---|---|---|
| `Dwell` | The door closes on slow passengers. | Each stop costs more time; waits grow. | 3 to 5 s |
| `DoorLimit` | A slow but healthy door faults the car. | A jammed door holds the car before the fault. | 10 to 15 s |
| `MaxReopens` | The door nudges at a normal crowd. | One blocked doorway holds the car for minutes. | 2 to 3 |
| `BypassLoad` | Cars pass passengers who could fit. | Full cars stop where nobody can board. | 80% |

### The door in the snapshot

`Snapshot.State` lets the dispatcher see a car that stands at a floor. A hall call at that floor, in the car's direction, costs 0 (Case 2 below). The dispatcher gives the call to that car, and `addStop` holds or reopens the door without a new trip. No production code reads `Snapshot.Door`. It is for monitoring and tests, for example a check that a car never moves with an open door.

## 14. Why Not the Naive Approach?

### Naive 1: Serve stops in arrival order (FIFO)

```text
Car at 0. Car calls arrive: 8, 2, 7, 1.

floor   0  1  2  3  4  5  6  7  8  9
FIFO    0 ────────────────────► 8       8 floors
              2 ◄───────────────┘       6 floors
              └────────────► 7          5 floors
           1 ◄───────────────┘          6 floors
                                        total 25 floors
LOOK    0► 1► 2 ───────────► 7► 8       8 floors
```

**Fails because:** the car passes floors where a passenger waits, then comes back for them. It travels 25 floors where LOOK travels 8.

### Naive 2: Go to the nearest stop first (SSTF)

```text
Car at 5. Stop at 9 (a passenger waits).
t=0  stops {9, 4}       nearest 4 → go to 4
t=1  new stop 6         stops {9, 6}     nearest 6 → go to 6
t=2  new stop 4         stops {9, 4}     nearest 4 → go to 4
...  the car moves between 4 and 6; floor 9 never comes up
```

**Fails because:** a stream of nearby stops starves a far stop. LOOK reaches 9 on the current up sweep, because 9 lies ahead.

### Naive 3: Store stops as floors only

```text
Car at 0, car call to 8. Hall call Down at 4.
stops = {4, 8}      no direction

floor   0  1  2  3  4  5  6  7  8
        0 ────────► 4                   opens at 4: the passenger wants Down
                    └─────────► 8       then the car comes back down to 4
```

**Fails because:** the door opens for a passenger who wants the other direction. Either they ride 8 floors up and back, or they wait and the cleared call leaves the button dark.

### Naive 4: Send the nearest car

```text
Hall call Up at 7.
Car A at 6, goes Down to 0.   distance 1   ← nearest
Car B at 2, goes Up.          distance 5

floor   0  1  2  3  4  5  6  7  8
A       0 ◄────────────── 6             6 floors
        └──────────────────► 7          7 floors, total 13
B             2 ───────────► 7          5 floors
```

**Fails because:** distance ignores direction. Car A must finish its down sweep first, so it arrives after 13 floors; car B arrives after 5.

## 15. Chosen Algorithm: Visualised

There are two algorithms. Inside a car, `Stops` applies four rules at each floor. Between cars, `LOOKCost` scores each car for a hall call.

![One LOOK sweep with direction-tagged stops](assets/elevator-lld/04-look-sweep.svg)

The car stops for four reasons and keeps or changes its direction by two rules:

| Rule | When | Result |
|---|---|---|
| Rule 1 | A car call here, or a hall call here in the car's direction | Stop. |
| Rule 2 | A hall call here in the other direction | Stop only if no stop lies ahead. This floor is the turn point. |
| Rule 3 | After the door closes, a stop lies ahead | Keep the direction. |
| Rule 4 | After the door closes, no stop lies ahead | Turn if a stop lies behind; otherwise go to `Idle`. |

The dispatcher must predict where the car will go under these rules. `LOOKCost` follows the car's sweep and counts floors. The count of turns names the case.

![LOOK cost by number of turns](assets/elevator-lld/05-cost-cases.svg)

### Case 1: Idle car

```text
floor   0  1  2  3  4  5  6  7  8  9
              A ───────────► ▲
cost = |call − car| = |7 − 2| = 5
```

**Result:** an idle car goes straight to the call, so the cost is the distance.

### Case 2: Call ahead, same direction (0 turns)

```text
floor   0  1  2  3  4  5  6  7  8  9
              A ────────► ▲     ●       car moves Up, stop at 8
cost = call − car = 6 − 2 = 4
```

**Result:** the call lies on the current sweep, so the cost is the distance. A car stopped at the call's floor in the same direction costs 0.

### Case 3: Call in the other direction (1 turn)

```text
floor   0  1  2  3  4  5  6  7  8  9
              A ──────────────► ●       car moves Up, stop at 8
                    ▼ ◄─────────┘       turn at 8, the farthest stop ahead
cost = (8 − 2) + (8 − 4) = 10
```

**Result:** the car finishes its sweep to the farthest stop ahead, turns, and comes back. The call's own floor counts as a stop if it lies ahead.

### Case 4: Call behind, same direction (2 turns)

```text
floor   0  1  2  3  4  5  6  7  8  9
                       A ─────► ●       car moves Up, stops at 8 and 1
           ● ◄──────────────────┘       turn 1 at 8
           └───► ▲                      turn 2 at 1, then up to 3
cost = (8 − 5) + (8 − 1) + (3 − 1) = 12
```

**Result:** the car passed the call and must also finish the sweep the other way before it comes back. A car in `Moving` counts a call at its own floor as behind, because it is past the slow-down point.

## 16. Chosen Algorithm: Code

Naive 1 shows that arrival order is not useful, and Naive 3 shows that a floor alone is not enough. So `Stops` has one entry per floor, with one bit for each reason to stop there. A call sets its bit with `stops[f] |= st`.

The car reads `Stops` at a small set of events. Each event asks one question, and each question is one function:

| Event | Question | Function |
|---|---|---|
| A call arrives | Where do I record it? | `stops[f] \|= st` in `addStop` |
| `FloorReached` | Do I open the door here? | `ShouldStop` (Rules 1 and 2) |
| The door opens | Which calls does this stop satisfy? Which lantern? | `Serve` |
| The door closes, or an idle car gets a call | Which direction do I go next? | `Next` in `decide` (Rules 3 and 4) |
| The dispatcher scores the car | Where does the car turn? | `far` in `LOOKCost` |

Each question needs to know if a stop lies past a floor in one direction. `ahead` is that scan, and the other functions use it. Each scan reads at most the floor count.

```go
// ahead reports whether any stop lies past floor f in direction d.
// d is +1 or -1, so it is also the loop step. None would loop forever.
func (s Stops) ahead(f Floor, d Direction) bool {
	if d == None {
		return false
	}
	for g := f + Floor(d); g >= 0 && int(g) < len(s); g += Floor(d) {
		if s[g] != 0 {
			return true
		}
	}
	return false
}

// ShouldStop reports whether a car that reaches floor f in direction d opens its door there.
func (s Stops) ShouldStop(f Floor, d Direction) bool {
	here := s[f]
	// Car going Up: StopCar|hallStop(Up) = 0b001|0b010 = 0b011.
	// The AND is non-zero if the car bit or the same-way bit is set.
	if here&(StopCar|hallStop(d)) != 0 {
		return true // Rule 1: a car call, or a hall call the same way
	}
	// Rule 2: hallStop(-d) is the opposite-way bit (StopDown for a car going Up).
	// Stop for it only when no stop lies ahead, because the car turns here.
	return here&hallStop(-d) != 0 && !s.ahead(f, d)
}

// Next returns the direction to leave floor f. d is the direction the car had.
func (s Stops) Next(f Floor, d Direction) Direction {
	if s.ahead(f, d) {
		return d // Rule 3: keep the direction while stops lie ahead
	}
	if s.ahead(f, -d) {
		return -d // Rule 4: turn when nothing lies ahead
	}
	if d == None { // an idle car goes toward the nearest stop
		for k := Floor(1); k < Floor(len(s)); k++ {
			if up := f + k; int(up) < len(s) && s[up] != 0 {
				return Up
			}
			if down := f - k; down >= 0 && s[down] != 0 {
				return Down
			}
		}
	}
	return None
}
```

`ahead` starts at `f + d`, so `Next` never reads floor `f`. Two results follow. An idle car has `d == None`, so `ahead` is false both ways, and `Next` needs its own scan to the nearest stop. And a hall call at `f` is invisible to `Next`, so `Serve` reads `s[f]` first.

`Serve` runs when the door opens. It clears the car call and the hall call in the direction the car will leave in. It returns that direction for the lantern:

```go
// Serve clears the stops that an open door at f satisfies.
// It returns the direction the car shows on the hall lantern.
// x &^= b clears the bits of b in x (AND NOT).
func (s Stops) Serve(f Floor, d Direction) Direction {
	s[f] &^= StopCar
	dir := d
	switch {
	case d == None && s[f]&StopUp != 0:
		dir = Up
	case d == None && s[f]&StopDown != 0:
		dir = Down
	case d == None:
		dir = s.Next(f, None)
	case s[f]&hallStop(d) != 0 || s.ahead(f, d):
		// keep d
	case s[f]&hallStop(-d) != 0:
		dir = -d // the turn point
	default:
		dir = s.Next(f, d)
	}
	s[f] &^= hallStop(dir)
	return dir
}
```

| `d` | At floor `f`, and ahead | `dir` | Example |
|---|---|---|---|
| `None` | Up bit | `Up` | Idle at 5, Up pressed at 5. If Down is also set, it gets the next door cycle. |
| `None` | Down bit | `Down` | Idle at 5, Down pressed at 5 |
| `None` | No hall bit | `Next(f, None)` | Idle at 5, a passenger inside presses 5 |
| `Up` | Up bit, or a stop ahead | `Up` | Up call at 5, or a stop at 8 |
| `Up` | Only the Down bit, no stop ahead | `Down` | Down call at 8, nothing above 8. `Next` returns `None` here. |
| `Up` | No hall bit, no stop ahead | `Next(f, Up)` | Car call at 8, one stop at 2: `Down` |

The order matters. The turn-point case comes before the `default`. Otherwise the lantern stays off, and the Down passenger at 8 waits.

> [!IMPORTANT]
> A hall call Down at a floor where the car stops on its way up stays set. The passenger who wants to go down sees the Up lantern and waits for the down sweep.

The cost function follows the four cases. `far` returns the floor farthest from `f` in direction `d` among the stops and one extra floor, or `f` if nothing lies that way.

```go
func (LOOKCost) Cost(s Snapshot, call HallCall) int {
	if !s.InPool || s.Full {
		return Ineligible
	}
	p, c, d := s.Floor, call.Floor, s.Dir
	if d == None {
		return dist(p, c) // Case 1: idle
	}
	ahead := (c-p)*Floor(d) > 0 || (c == p && s.State == Stopped)
	if ahead && call.Dir == d {
		return dist(p, c) // Case 2: on the way, no turn
	}
	turn1 := s.Stops.far(p, d, c) // the last floor before the car turns
	if call.Dir != d {
		return dist(p, turn1) + dist(turn1, c) // Case 3: one turn
	}
	turn2 := s.Stops.far(turn1, -d, c) // the call is behind and the same way
	return dist(p, turn1) + dist(turn1, turn2) + dist(turn2, c) // Case 4: two turns
}
```

The cost counts floors only. Each intermediate stop also costs about 10 seconds of door time. An ETA cost that adds `stops × stop time` is a new `CostFunc` (see Extension Points).

## 17. Communication Protocol

```mermaid
sequenceDiagram
    participant P as Hall panel adapter
    participant D as Dispatcher
    participant A as Car A goroutine
    participant B as Car B goroutine
    participant H as Hardware
    P->>D: Press(HallCall 7 Up)
    Note over D: lock
    D->>A: Snapshot() atomic load
    D->>B: Snapshot() atomic load
    Note over D: LOOKCost A = 13, B = 5
    D->>B: TrySend(AddStop 7 StopUp)
    Note over D: table[7 Up] = B, unlock
    D->>P: Lamp(7, Up, on)
    H->>B: Send(FloorReached 7)
    Note over B: ShouldStop, Rule 1
    B->>H: StopAt(7), OpenDoor()
    Note over B: publish snapshot
    B->>D: Served(B, 7 Up)
    D->>P: Lamp(7, Up, off), Lantern(B, 7, Up)
```

**Command type.** `Event` with a typed `EventKind`, not a string or `any`. One inbox carries commands, sensor signals and timers, so the car sees them in one order.

**Channel.** `chan Event` with a buffer of 64. A car gets about 10 events per second: a floor each 1.5 s, four door events and some load changes per stop. 64 events cover several seconds of a slow handler. A full inbox means the car goroutine is stuck, and the dispatcher must then treat the car as unavailable.

**Send.** Two send calls, chosen by who sends:

```go
// TrySend delivers an event if the inbox has room. The dispatcher uses it,
// so a slow car never stalls the dispatcher.
func (c *Car) TrySend(ev Event) bool {
	select {
	case c.inbox <- ev:
		return true
	default:
		return false
	}
}

// Send waits for room in the inbox. Sensors, timers and the fire panel use it,
// because the car must not lose these events.
func (c *Car) Send(ev Event) { c.inbox <- ev }
```

The dispatcher has an alternative when `TrySend` fails: the next car in the rank. A sensor has no alternative, so it waits.

**Run loop and handler.** `Handle` applies the event, publishes the snapshot, then runs the listener calls that the event queued:

```go
func (c *Car) Run(done <-chan struct{}) {
	for {
		select {
		case ev := <-c.inbox:
			c.Handle(ev)
		case <-done:
			return
		}
	}
}

func (c *Car) Handle(ev Event) {
	switch ev.Kind {
	case AddStop:
		c.addStop(ev.Floor, ev.Stop)
	case FloorReached:
		c.floorReached(ev.Floor)
	case DoorFullyOpen, DoorFullyClosed, DoorBlocked, DwellExpired, DoorTimeout:
		c.doorEvent(ev)
	case LoadChanged:
		c.load = ev.Load
	case HardwareFault:
		c.leavePool(Fault)
	case StartFireRecall:
		if c.state == Idle || c.state == Moving || c.state == Stopped {
			c.startRecall() // a car in Fault or Maintenance does not move
		}
	case SetMaintenance:
		c.setMaintenance(ev.On)
	case Reset:
		if c.state == Fault || c.state == FireRecall {
			c.reset()
			c.note(func() { c.out.Available(c.id) })
		}
	}
	c.publish()
	notes := c.notes
	c.notes = nil
	for _, n := range notes {
		n()
	}
}

func (c *Car) publish() {
	c.snap.Store(&Snapshot{ID: c.id, State: c.state, Floor: c.floor, Dir: c.dir, Door: c.door,
		Stops: append(Stops(nil), c.stops...), Full: c.load >= c.cfg.BypassLoad, InPool: c.inPool()})
}
```

`addStop` is the receiver of the dispatcher's command. A hall call to a car outside the pool goes straight back, because the dispatcher used an old snapshot:

```go
func (c *Car) addStop(f Floor, st Stop) {
	if f < 0 || int(f) >= len(c.stops) {
		return
	}
	if hall := st &^ StopCar; hall != 0 && !c.inPool() {
		c.release(HallCall{f, dirOf(hall)}) // the dispatcher had an old snapshot
		return
	}
	if c.state != Idle && c.state != Moving && c.state != Stopped {
		return // car calls are off in Fault, Maintenance and FireRecall
	}
	c.stops[f] |= st
	switch {
	case c.state == Idle:
		c.decide()
	case c.state == Stopped && f == c.floor && (c.dir == None || st&(StopCar|hallStop(c.dir)) != 0):
		c.serveHere() // a call at the open door: hold or reopen, no new trip
	}
}
```

**The dispatcher side.** `Press` holds the lock only for the table update and the rank. The lamp is I/O, so it runs after the unlock:

```go
func (d *Dispatcher) Press(call HallCall) {
	d.mu.Lock()
	if _, lit := d.calls[call]; lit || d.onFire {
		d.mu.Unlock()
		return // a second press of a lit button changes nothing
	}
	d.seq++
	d.calls[call] = &callState{seq: d.seq}
	d.assign(call)
	d.mu.Unlock()
	d.panel.Lamp(call.Floor, call.Dir, true)
}

// assign gives call to the cheapest car that accepts it. The caller holds mu.
func (d *Dispatcher) assign(call HallCall) {
	rec := d.calls[call]
	rec.car = ""
	for _, car := range d.rank(call) { // eligible cars, cheapest first, ties by CarID
		ev := Event{Kind: AddStop, Floor: call.Floor, Stop: hallStop(call.Dir)}
		if car.TrySend(ev) {
			rec.car = car.ID()
			return
		}
	}
	// No car can take it now. Retry gives it another chance.
}
```

**Why not one shared mutex?** At 8 cars and 10 events per second each, a global mutex has no throughput problem. It fails on event order: sensor, timer and dispatcher goroutines race for the lock, so a later `DoorFullyClosed` can apply before an earlier `DoorBlocked`. It also fails on lock scope. A controller call of 50 ms inside the lock stops all cars, and a call outside it can interleave with the change of another goroutine. The actor removes both problems.

## 18. Notification Flow

```mermaid
sequenceDiagram
    participant H as Hardware
    participant A as Car A goroutine
    participant D as Dispatcher
    participant B as Car B goroutine
    participant P as Hall panel adapter
    Note over A: holds hall call 9 Down
    H->>A: Send(HardwareFault)
    Note over A: state = Fault, clear stops
    Note over A: publish snapshot, InPool = false
    A->>D: Released(A, [9 Down])
    Note over D: lock, rank skips A
    D->>B: TrySend(AddStop 9 StopDown)
    Note over D: table[9 Down] = B, unlock
    Note over P: lamp 9 Down stays on
```

A car tells the dispatcher three things through `Listener`:

| Call | When | Dispatcher action |
|---|---|---|
| `Served` | The door opened for a hall call. | Delete the call from the table; lamp off; lantern on. |
| `Released` | Fault, fire recall, maintenance, a full car, or a hall call that reached a car outside the pool. | Assign each call again if this car still holds it. |
| `Available` | `Reset`, or the end of maintenance. | `Retry` each call with no car, in press order. |

> [!WARNING]
> The car must publish its snapshot before it calls the listener. In the other order, the dispatcher reads `InPool = true` from the old snapshot and gives the released call back to the faulted car.

A failed lamp or lantern does not undo a change. The panel calls run after the dispatcher unlocks, and the table stays the source of truth. A call with no eligible car stays in the table with `car = ""`. `Retry` runs on each `Available` and on a 1-second ticker, because a car sends no event when its load drops below `BypassLoad`.

## 19. Concurrency Model

```text
 hall panel adapter                        fire panel adapter
 (a goroutine per press)                          │
        │ Press                                   │ Send(StartFireRecall)  waits
        ▼                                         │ FireRecall()
 ┌───────────────────────────────┐                │
 │ Dispatcher         (one mutex)│◄───────────────┘
 │  rank: Snapshot() ────────────┼──── atomic load, never waits
 │  TrySend(AddStop) ────────────┼──┐  never waits
 └───────────────▲───────────────┘  │
                 │                  ▼
                 │       chan Event, buffered 64, one per car
                 │                  │ ◄── Send: sensors, timers, car buttons (waits)
                 │                  ▼
                 │   ┌──────────────────────────────────┐
                 └───┤ Car goroutine: Run()             │
     Served,         │ Handle → publish → notify        │
     Released,       │ the only writer of car state     │
     Available       └────────────────┬─────────────────┘
                                      ▼ Move, StopAt, OpenDoor, CloseDoor
                                   Hardware
```

The dispatcher uses a mutex, not an actor. Its critical section is short and has no I/O: one atomic load and one cost per car, then one `TrySend`. Hall presses arrive a few times per second.

The two goroutine types call each other, so the lock order matters. A car goroutine calls `Released`, which takes the dispatcher lock. Under that lock, the dispatcher calls only `Snapshot` and `TrySend`, and neither waits on any car. So no cycle of waits can form.

**Ownership invariant:** The state of a car is written by exactly one goroutine, its `Run` loop. Every other goroutine reads it only through the last published `Snapshot`, and changes it only through an `Event` on the inbox.

## 20. Key Design Decisions and Rejected Alternatives

### The car orders its own stops

**Chosen:** the dispatcher sends a floor and a reason with `AddStop`; `Stops` decides the order at each `FloorReached`.

**Rejected: the dispatcher sends a full route.** The route is wrong after one floor. The dispatcher would also need the car's live position, which only the car has.

**Rejected: a sorted queue in the car.** It needs a sort on each insert and a second queue for the other direction. An array by floor gives a one-step insert and a scan of at most the floor count.

**Rejected: two heaps, one for each direction.** A heap entry has no reason to stop, and a served stop needs a lazy delete. For 100 floors or fewer, a scan is as fast.

### A stop records a direction

**Chosen:** a `Stop` bit set per floor with `StopCar`, `StopUp` and `StopDown`.

**Rejected: a set of floors.** The car opens its door for a passenger who wants the other direction. It also clears a call that it did not serve.

### The dispatcher assigns each hall call once

**Chosen:** a hall call stays with its car until `Served`, or until the car releases it.

**Rejected: assign again on each tick.** The average wait can drop. But it needs a `RemoveStop` command and a race check, or two cars stop for one passenger. It is an extension, not the base design.

**Rejected: send the call to every car.** Every car stops at the floor, and only one finds the passenger.

### One goroutine owns each car

**Chosen:** an actor with one inbox, and an `atomic.Pointer[Snapshot]` for readers.

**Rejected: a mutex per car.** It stops data races, but sensor, timer and dispatcher goroutines then race for the lock and lose the event order.

**Rejected: one global mutex.** A slow hardware call under the lock stops every car.

### Publish the snapshot before notify

**Chosen:** `Handle` publishes the new `Snapshot`, then runs the queued `Listener` calls.

**Rejected: notify inside the handler.** The dispatcher reads the old snapshot and gives a released call back to the same faulted car.

### Fire recall goes straight to each car

**Chosen:** the fire panel adapter calls `Send(StartFireRecall)` on each car and `FireRecall()` on the dispatcher.

**Rejected: route fire recall through the dispatcher.** A dispatcher bug, a full inbox or a restart then delays a life-safety command.

## 21. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| Three passengers press Up at 5 | `Press` finds the call in the table and returns. One car gets it; the lamp lights once. |
| Two passengers press different floors at the same moment | The dispatcher lock serializes the two `Press` calls. Each car's inbox serializes its events. Tested under `-race`. |
| A hall call arrives after the car passed the slow-down point of that floor | The car already decided at `FloorReached`. The stop waits for the next sweep in its direction, and `LOOKCost` scores it as Case 4. |
| An idle car with no stops gets a call at 8 | `ahead(f, None)` is false both ways. `Next` scans 1, 2, 3 floors away, Up before Down, and moves toward the nearest stop. |
| A passenger at 4 wants Down while the car goes up to 8 | Rule 2: the car passes 4. It stops at 4 on the down sweep. |
| Up and Down are both pressed at the floor of an idle car | `Serve` picks Up first. After the door closes with no stop above, `decide` reopens the door for Down. |
| A hall call arrives at a floor where the door is open, same direction | `addStop` calls `serveHere`: the dwell restarts and `Served` goes out. No new trip. |
| The dispatcher assigns a call to a car that just faulted | `addStop` sees the car outside the pool and releases the call. The dispatcher assigns it to another car. |
| A car's inbox is full | `TrySend` returns false. `assign` tries the next car in the rank. |
| Every car is out of the pool | The call stays in the table with no car. `Retry` assigns it on `Available` or on the 1-second ticker, in press order. |
| A full car reaches a floor with a hall call | It releases the hall call and passes. It still stops for car calls. `LOOKCost` returns `Ineligible` for it. |
| The car is overloaded at a stop | `DwellExpired` restarts the dwell while load is above `OverLoad`. The door stays open. |
| A passenger blocks the door again and again | Two reopens, then the door nudges closed with the light curtain off. |
| The door motor jams | `DoorTimeout` fires. The car goes to `Fault` and releases its hall calls. |
| An old dwell timer fires after a reopen | Its `Gen` does not match `c.gen`, so `doorEvent` ignores it. |
| The dispatcher is down during a fire alarm | The fire panel sends `StartFireRecall` to each car directly with `Send`. |
| The fire alarm starts while a passenger blocks the door | The car nudges the door closed, then goes to the recall floor. |
| A car in `Fault` gets `StartFireRecall` | It ignores the command. A faulted car must not move. |
| A passenger presses a car button during fire recall | `addStop` ignores car calls in `FireRecall`. |
| A technician starts maintenance with passengers inside | The car releases its hall calls at once, finishes its car calls, then enters `Maintenance`. |
| `Served` arrives for a call that is not in the table | The delete does nothing, and the lamp goes off. |
| The dispatcher restarts | Cars keep and serve their hall calls. The hall panel adapter sends `Press` again for each lit button, which rebuilds the table. |

## 22. Extension Points

| Extension | What changes |
|---|---|
| Destination dispatch | `HallCall` gains a destination. A new `CostFunc` scores pickup plus ride. The dispatcher sends a `StopCar` for the destination with the pickup. `Car` and `Stops` stay the same. |
| ETA cost with door time | A new `CostFunc`: floors × floor time + stops × stop time, from `Snapshot.Stops`. The dispatcher stays the same. |
| Zones and express cars | `Config` gains the floors a car serves. `CostFunc` returns `Ineligible` outside them. |
| Assign again to a better car | A `RemoveStop` event kind in `Event`, and a re-rank on the `Dispatcher` ticker. |
| Park idle cars | A `Parker` interface that the `Dispatcher` calls on `Available`. In the morning it sends idle cars to the lobby. |
| Up-peak and down-peak modes | A scheduler swaps the `CostFunc` by time of day. |
| Firefighter Phase II | A new `State` in `Car`, reached from `FireRecall` with a key switch. Only the firefighter's car calls apply. |
| Metrics | Decorators around `Hardware`, `HallPanel` and `Listener`. The core code stays the same. |
| More hardware outputs | Split `Hardware` into `Motion` and `Doors` before lights or fans join it. |

## 23. Staff-Level Summary

```text
INPUT      hall buttons ──► HallPanel adapter         car buttons, sensors, timers
                                │ Press                         │ Send (waits)
                                ▼                               │
DECIDE     Dispatcher  ─ hall-call table, one mutex             │
           which car     Strategy: CostFunc (LOOKCost)          │
                         reads Snapshot (immutable, atomic)     │
                                │ TrySend(AddStop)              │
                                ▼                               ▼
ACT        Car (one goroutine)  Actor + Command (Event inbox) ◄─┘
           which order          State machine: Car, Door
                                LOOK: Stops rules 1 to 4
                                │ publish, then notify (Observer: Served, Released)
                                ▼
OUTPUT     Hardware (Adapter): Move, StopAt, OpenDoor, CloseDoor
           HallPanel (Adapter): Lamp, Lantern
```

### Invariants

1. **Single writer.** Only the car's `Run` goroutine writes car state. Others read the published `Snapshot` or send an `Event`.
2. **Direction-tagged stops.** A car opens its door for a hall call only when it will leave in the call's direction.
3. **No skipped stops.** A car keeps its direction while a stop lies ahead, and turns only when none does.
4. **One owner per hall call.** Each lit hall call is in the dispatcher's table, held by at most one car, until a car reports `Served`.
5. **Nothing dropped.** A car that cannot serve a hall call releases it, and the dispatcher assigns it again in press order.
6. **The dispatcher never waits.** Under its lock, the dispatcher uses only atomic snapshot loads and `TrySend`.
7. **Safety does not depend on the dispatcher.** Fire recall reaches each car directly, and the hardware controller enforces the interlocks.

### Sources

- [Elevator algorithm](https://en.wikipedia.org/wiki/Elevator_algorithm): SCAN and LOOK as disk scheduling.
- [LOOK algorithm](https://en.wikipedia.org/wiki/LOOK_algorithm): the turn at the last request.
