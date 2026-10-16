# Elevator System LLD

## 1. Interview Positioning

- Order: in what order does one car serve its stops, and what bounds the wait of a far stop?
- Direction: a passenger at 4 wants Down while the car goes up. Does the car stop?
- Selection: which car takes a new hall call, and how is the cost computed?
- Ownership: sensors, timers and the dispatcher all change one car. What keeps their events in order?
- Door: a passenger blocks the door again and again, and an old timer fires late. What happens?
- Faults: a car faults while it holds three hall calls. Who serves them?
- Fire: the fire alarm starts while the dispatcher is down. Do the cars still go to the lobby?

**Staff signal:** The candidate states each guarantee with its assumptions, and shows the input on which the obvious design fails.

## 2. What Are We Designing?

> Design the control system for a group of elevator cars in one building. Passengers press an Up or Down hall button on each floor, which makes a hall call, and a car button inside a car. A dispatcher uses a cost function to send a car to each hall call. Each car has a door, sensors, and hardware that runs its motor. Hall panels show where each car goes. The system must handle faults, full cars, maintenance and a fire alarm.

The design is the software between the buttons and the hardware controller. Hall buttons go to the dispatcher; car buttons, sensors and timers go straight to their car. It leaves out motor control and safety interlocks (the hardware controller does them), destination dispatch, firefighter Phase II, and several buildings.

![Who sends what to whom](assets/elevator-lld/01-system-overview.svg)

The examples use floors 0 to 9, cars A and B, and floor 0 as the recall floor. Layers 1 to 7 derive each box.

| Action | What it does | Writes? |
|---|---|---|
| `Press` | A hall button: light the button and give the call to one car. | Yes |
| `AddStop` | A car button: add a floor to the stops of that car. | Yes |
| `Snapshot` | Return an immutable copy of the state of one car. | No |
| `FireRecall` | Send every car to the recall floor and hold the door open. | Yes |
| `SetMaintenance` | Take a car out of the pool after it finishes its car calls. | Yes |
| `Reset` | Return a car to the pool after `Fault` or `FireRecall`. | Yes |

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
| Snapshot | An immutable copy of the fields of one car. The car publishes a new one after each event, and other goroutines read it without a lock. |
| Release | A car gives a hall call back to the dispatcher, which assigns it again. |
| Dwell | The time the door stays fully open before it closes. When it ends, `DwellExpired` fires. |
| Door limit | The longest time a door move may take. If no sensor event ends the move in this time, `DoorTimeout` fires and the car goes to `Fault`. |
| Reopen | The door opens again because the light curtain saw an object during `Closing`. |
| Nudge | A slow close with a buzzer that ignores the light curtain. |
| Recall floor | The floor where every car goes on a fire alarm. Here, floor 0. |
| Lantern | The arrow light and chime over a car door. It shows the direction the car will leave in. |

## 4. Clarifying Questions

| Question | What it changes |
|---|---|
| Average wait or worst-case wait? | LOOK gives every stop a bound: one full sweep each way. Layer 1. |
| Up/Down hall buttons, or destination panels? | Up/Down gives `HallCall{Floor, Dir}`, so a stop must record a direction. Layer 2. |
| Does the passenger see which car will come? | With Up/Down buttons, no; the lantern shows it at arrival. So the dispatcher can move a call to another car and nobody sees a change. Layer 6. |
| How many floors and cars? | One cost function over all cars is enough for about 16 cars. A taller building splits cars into zones. Layer 3. |
| Who enforces motion safety? | The hardware controller. The software sends intent only, so `Hardware` stays small and tests can replace it. |
| Must a car fault mid-trip be handled? | Yes. A `Fault` state, and a release of the hall calls of the car to other cars. Layer 6. |
| Is there a load sensor? | A full car passes hall calls and releases them. An overloaded car keeps its door open. Layers 5 and 6. |
| Is fire recall required? | Yes, triggered on each car by the fire panel, without the dispatcher. Layer 7. |

**Assumptions:** Up/Down hall buttons; one group of cars that serves every floor; a load sensor; fire recall (Phase I); the hardware controller enforces the interlocks.

## 5. Requirements and Use Cases

| Requirement | Primary use case | Observable result |
|---|---|---|
| Serve car calls in sweep order | Car A is at 0. Passengers press 5, 2 and 8. | The door opens at 2, 5, then 8. |
| Hall calls keep their direction | Car A at 0 has a car call to 8. Hall calls arrive: Down at 4, Up at 6. | The door opens at 6 and 8 on the way up, then at 4 on the way down. |
| Pick the cheapest car | Car A is at 6 and goes down to 0. Car B is at 2 and goes up. A passenger presses Up at 7. | Car B gets the call. It is 5 floors away; car A is 13. |
| One car for each hall call | Three passengers press Up at 5. | One car gets the call. The button lights once. |
| Events in order | Sensors, timers and the dispatcher send events to car A at once. | Car A applies them in arrival order, with no data race. |
| Door safety | A passenger blocks the doorway two times. | The door reopens two times, then nudges closed. |
| Fault | The door does not close in time. | The car goes to `Fault`. Its hall calls go to other cars. |
| Full car | Car A carries 85% of its rated load. | It passes hall calls and releases them. It still stops for car calls. |
| Maintenance | A technician turns the key in car B. | Car B releases its hall calls, finishes its car calls, then leaves the pool. |
| Fire recall | The fire alarm starts. | Every car goes to floor 0, opens its door and stays. Hall buttons stop. |

**Try it yourself:** sketch the classes and their operations, then read on.

## 6. Layer 1: Stops in Sweep Order

**Requirement:** car A is at 0. Passengers press 5, 2 and 8. The door opens at 2, 5, then 8.

**First attempt: serve stops in arrival order.**

```text
car at 0; car calls arrive: 8, 2, 7, 1
FIFO   0 -> 8 -> 2 -> 7 -> 1      8 + 6 + 5 + 6 = 25 floors
LOOK   0 -> 1 -> 2 -> 7 -> 8      8 floors
```

**Fails because:** the car passes floors where a passenger waits, then comes back for them, which breaks Serve car calls in sweep order. The nearest-stop rule (SSTF) travels less on average, but a stream of new nearby stops can make a far stop wait for ever.

**Invariant (liveness):** a car keeps its direction while a stop lies ahead and turns only when none does, so each stop waits at most one sweep up and one sweep down, while no fault stops the car.

**Smallest change:** `Stops`, one entry per floor of the building, and LOOK: `ahead` scans past a floor in one direction, and `Next` keeps the direction while a stop lies ahead:

```go
// ahead reports whether any stop lies past floor f in direction d.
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

// Next returns the direction to leave floor f. d is the direction the car had.
func (s Stops) Next(f Floor, d Direction) Direction {
	if s.ahead(f, d) {
		return d // keep the direction while stops lie ahead
	}
	if s.ahead(f, -d) {
		return -d // turn when nothing lies ahead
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

An array by floor gives a one-step insert and a scan of at most the floor count. A sorted queue needs a sort on each insert and a second queue for the other direction. LOOK turns at the last stop, not at the end of the shaft, as SCAN does.

### Your turn

Car A is idle at 4. Passengers press 7, then 1, then 6. In what order does the door open?

<details><summary>Answer</summary>7 is pressed first, so the idle car goes Up. If 6 is pressed before the car reaches the slow-down point of 6, the car stops at 6, then at 7. No stop lies above 7, so it turns and goes to 1. Order: 6, 7, 1.</details>

> [!IMPORTANT]
> **P1. Keep the direction while work lies ahead, and turn only when none does.** Holds when a far request must get a bound on its wait, and the work lies on one line.

## 7. Layer 2: Stops With a Direction

**Requirement:** car A at 0 has a car call to 8. Hall calls arrive: Down at 4, Up at 6. The door opens at 6 and 8 on the way up, then at 4 on the way down.

**First attempt: store stops as floors only.**

```text
car at 0, car call to 8, hall call Down at 4
stops = {4, 8}        no direction
0 -> 4                opens at 4: the passenger wants Down
4 -> 8                then the car comes back down to 4
```

**Fails because:** the door opens for a passenger who wants the other direction. Either they ride 8 floors up and back, or the cleared call leaves the button dark. That breaks Hall calls keep their direction.

**Invariant (safety):** a car opens its door for a hall call only when it will leave in the direction of the call.

**Smallest change:** each entry of `Stops` is a bit set of `StopCar`, `StopUp` and `StopDown`. `ShouldStop` checks the bits against the direction of the car at each `FloorReached`, and `Serve` clears only the bits that this stop satisfies:

![One LOOK sweep with direction-tagged stops](assets/elevator-lld/04-look-sweep.svg)

```go
// ShouldStop reports whether a car that reaches floor f in direction d opens its door there.
func (s Stops) ShouldStop(f Floor, d Direction) bool {
	here := s[f]
	if here&(StopCar|hallStop(d)) != 0 {
		return true // a car call, or a hall call the same way
	}
	// the opposite-way bit: stop for it only when no stop lies ahead, because the car turns here
	return here&hallStop(-d) != 0 && !s.ahead(f, d)
}

// Serve clears the stops that an open door at f satisfies, and returns the
// direction the car shows on the hall lantern.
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

The turn-point case comes before the `default`; otherwise the lantern stays off at the turn point, and the Down passenger waits. `FloorReached` arrives at the slow-down point, so a stop that arrives later waits for the next sweep in that direction.

> [!IMPORTANT]
> **P2. Record why a stop exists, not only where it is.** Holds when the same place can be wanted for different reasons, and a stop for one reason does not serve the other.

## 8. Layer 3: Pick the Cheapest Car

**Requirement:** car A is at 6 and goes down to 0. Car B is at 2 and goes up. A passenger presses Up at 7. Car B gets the call.

**First attempt: send the nearest car.**

```text
hall call Up at 7
car A at 6, moves Down to 0    distance 1   <- nearest
car B at 2, moves Up           distance 5
A arrives after 6 + 7 = 13 floors; B after 5
```

**Fails because:** distance ignores direction. Car A must finish its down sweep first, which breaks Pick the cheapest car.

**Invariant (safety):** the dispatcher predicts the travel of each car under the rules of Layers 1 and 2, and never gives a hall call to a car outside the pool or full.

**Smallest change:** the strategy `CostFunc`, with `LOOKCost` as the first rule. It follows the sweep of the car and counts floors; the number of turns names the case:

![LOOK cost by number of turns](assets/elevator-lld/05-cost-cases.svg)

```go
func (LOOKCost) Cost(s Snapshot, call HallCall) int {
	if !s.InPool || s.Full {
		return Ineligible
	}
	p, c, d := s.Floor, call.Floor, s.Dir
	if d == None {
		return dist(p, c) // idle: the distance
	}
	ahead := (c-p)*Floor(d) > 0 || (c == p && s.State == Stopped)
	if ahead && call.Dir == d {
		return dist(p, c) // on the way, no turn
	}
	turn1 := s.Stops.far(p, d, c) // the last floor before the car turns
	if call.Dir != d {
		return dist(p, turn1) + dist(turn1, c) // one turn
	}
	turn2 := s.Stops.far(turn1, -d, c) // the call is behind and the same way
	return dist(p, turn1) + dist(turn1, turn2) + dist(turn2, c) // two turns
}
```

`far` returns the floor farthest from `f` in direction `d` among the stops and the call, or `f` if nothing lies that way. The cost counts floors only; an ETA cost that adds door time is a new `CostFunc`. The dispatcher ranks the eligible cars, cheapest first, ties by `CarID`, and keeps each call in its table until a car reports `Served`, so a second press of a lit button changes nothing.

### Your turn

Car A moves Up from 2 and has a stop at 8. A passenger presses Down at 4. What does `LOOKCost` return?

<details><summary>Answer</summary>10. The call is the other direction, so one turn: the car goes up to 8, the farthest stop ahead, then down to 4: (8 − 2) + (8 − 4) = 10.</details>

> [!IMPORTANT]
> **P3. Predict a cost with the same rules that the target will follow.** Holds when the target decides its own order, and the predictor can read its current plan.

## 9. Layer 4: One Goroutine Owns Each Car

**Requirement:** sensors, timers and the dispatcher send events to car A at once. Car A applies them in arrival order, and the dispatcher never waits for a car.

**First attempt: a mutex per car, taken by each goroutine that changes it.**

```text
t1   sensor goroutine    DoorBlocked arrives; waits for the lock
t2   timer goroutine     DoorFullyClosed arrives; gets the lock first
t3   car                 door Closed; decide(): Move(Up)
t4   sensor goroutine    DoorBlocked applies to a moving car
```

**Fails because:** the mutex stops a data race but not the race for the lock, so a later event can apply before an earlier one. That breaks Events in order. A hardware call of 50 ms inside the lock also stops every goroutine that waits on it.

**Invariant (safety):** the state of a car is written by exactly one goroutine, its `Run` loop. Every other goroutine reads it only through the last published `Snapshot`, and changes it only through an `Event` on the inbox.

**Smallest change:** each `Car` is an actor with a buffered inbox of 64 events and an `atomic.Pointer[Snapshot]`. `Handle` applies one event, publishes the snapshot, then runs the listener calls that the event queued. The dispatcher uses `TrySend`, which never waits; sensors and timers use `Send`, which waits, because a lost `FloorReached` puts the car one floor off:

![Hall call 7 Up, from button to lantern](assets/elevator-lld/06-hall-call.svg)

```go
func (c *Car) Run(done <-chan struct{}) {
	for {
		select {
		case ev := <-c.inbox:
			c.Handle(ev) // one event at a time, in arrival order
		case <-done:
			return
		}
	}
}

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

// Send waits for room. Sensors, timers and the fire panel use it.
func (c *Car) Send(ev Event) { c.inbox <- ev }
```

When `TrySend` fails in step 4 of the figure, the dispatcher tries the next car in the rank. Under its lock, the dispatcher calls only `Snapshot` and `TrySend`, and neither waits on any car, so no cycle of waits can form with a car that calls `Released`.

> [!IMPORTANT]
> **P4. Let one goroutine own the state, take its inputs from one inbox, and publish an immutable snapshot for readers.** Holds when several sources change one object and their order matters, and readers can use a value that is one event old.

## 10. Layer 5: The Door

**Requirement:** a passenger blocks the doorway two times. The door reopens two times, then nudges closed. A second press of the floor while the door is open restarts the dwell, and the door does not close early.

**First attempt: start a dwell timer on each open, with no tag.**

```text
t=0 s   door Open at 4; dwell timer T1 for 3 s
t=1 s   a passenger presses 4 again: dwell restarts, timer T2 for 3 s
t=3 s   T1 fires: DwellExpired; the door closes
t=3 s   a passenger in the doorway: the door closes on them early
```

**Fails because:** an old timer fires after the door changed state, which breaks Door safety. A `time.Timer` cannot be stopped reliably once its function has started.

**Invariant (safety):** the car has one live timer at a time, and a timer from an earlier generation changes nothing. Only a door that does not finish a move within `DoorLimit` puts the car in `Fault`.

**Smallest change:** a generation counter. Each door move or arrival at `Open` starts a timer with the next generation, and `doorEvent` ignores a timer whose generation is old. A block during `Closing` reopens the door up to `MaxReopens` times, then the door nudges. Section 19 has the full door table:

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
		c.leavePool(Fault) // Layer 6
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

A hand in the doorway is normal, so it must not fault the car. A bag that stays in the doorway must not hold the car for ever, so the door nudges with the light curtain off; the door edge still limits its force in hardware.

### Your turn

`MaxReopens` is 2. A passenger blocks the door three times while it closes. What does the door do after each block?

<details><summary>Answer</summary>Block 1 during Closing: reopen, reopens = 1. Block 2 during Closing: reopen, reopens = 2. At the next DwellExpired, reopens ≥ MaxReopens, so the door nudges; block 3 during Nudging is ignored, and the door closes.</details>

> [!IMPORTANT]
> **P5. Tag each timer with a generation, and ignore a timer from an old one.** Holds when a timer cannot be cancelled reliably once it fires, and only the newest timer may act.

## 11. Layer 6: Nothing Dropped

**Requirement:** the door of car A does not close in time while it holds hall calls at 3 and 9. The car goes to `Fault`, and other cars serve its hall calls.

**First attempt: the faulted car keeps its hall calls, and tells the dispatcher before it publishes.**

```text
car A    DoorTimeout: state Fault; calls 3 Up and 9 Down stay in its stops
landings passengers at 3 and 9 wait for a car that never moves
fix 1    Released(A, [9 Down]) before publish
         dispatcher reads A's old snapshot: InPool = true
         dispatcher gives 9 Down back to car A
```

**Fails because:** a car that cannot serve a hall call holds it for ever, which breaks Fault. A release sent before the new snapshot sends the call back to the same faulted car.

**Invariant (liveness):** each lit hall call is in the table of the dispatcher, held by at most one car, until a car reports `Served`; a car that cannot serve it releases it, and the dispatcher assigns it again in press order, while some car is in the pool.

**Smallest change:** `leavePool` clears every stop and collects the hall calls; `Handle` publishes the snapshot before it runs the queued `Released` call; the dispatcher keeps a call with no car until `Retry`:

![Car A fails while it holds 9 Down](assets/elevator-lld/07-car-fault.svg)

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
		c.note(func() { c.out.Released(c.id, calls) }) // runs after publish
	}
}
```

A full car releases a hall call at its floor and passes it, but still stops for car calls; `LOOKCost` returns `Ineligible` for it. A car in maintenance releases its hall calls at once and finishes its car calls. `addStop` releases a hall call that reaches a car outside the pool, because the dispatcher used an old snapshot. `Retry` runs on each `Available` and on a 1-second ticker, because a car sends no event when its load drops.

> [!IMPORTANT]
> **P6. Give back work that you cannot do, after you publish that you cannot do it.** Holds when the one who reassigns the work reads your published state to choose the next owner.

## 12. Layer 7: Fire Recall

**Requirement:** the fire alarm starts. Every car goes to floor 0, opens its door and stays there. Hall buttons stop.

**First attempt: the fire panel tells the dispatcher, which tells each car.**

```text
fire panel   FireRecall() -> dispatcher
dispatcher   restarting after a deploy; or its lock is held
car B        inbox full; TrySend fails
result       car B carries passengers away from the lobby during a fire
```

**Fails because:** a life-safety command now depends on the dispatcher and on a send that may fail, which breaks Fire recall.

**Invariant (safety):** fire recall reaches each car directly with `Send`, which waits, and a car in `Fault` or `Maintenance` does not move.

**Smallest change:** the fire panel adapter calls `Send(StartFireRecall)` on each car and `FireRecall()` on the dispatcher, which stops hall calls. Each car in the pool releases its hall calls, clears its stops, nudges its door closed if it is open, and heads to the recall floor:

```go
	case StartFireRecall:
		if c.state == Idle || c.state == Moving || c.state == Stopped {
			c.startRecall() // leavePool(FireRecall), then head to the recall floor
		}
```

At the recall floor the door opens and stays open: `doorEvent` starts no dwell in `FireRecall`. Car calls are off in `FireRecall`, and only `Reset` by a technician returns the car to the pool.

> [!IMPORTANT]
> **P7. Send safety commands on a path that bypasses the optional components.** Holds when the optional component can be down, slow or full when the safety command matters.

## 13. How We Derive the Entities

**Nouns:** building, floor, car, passenger, hall call, car button, dispatcher, cost function, door, hardware, sensor, hall panel, fault, load, maintenance, fire alarm; from the requirements: stops, elevator, LOOK cost, call state, snapshot, event, config, listener, clock.

| Noun | Becomes | Reason |
|---|---|---|
| Car | Entity → `Car` | Layer 4: an identity, a state machine and one goroutine that owns its state. |
| Dispatcher | Entity → `Dispatcher` | Layers 3 and 6: the hall-call table, and one car for each hall call. It implements `Listener`. |
| Stops | Entity → `Stops` | Layers 1 and 2: the stops of one car by floor and reason. Without it, the car cannot decide where to stop or turn. |
| Hall call | Event → `HallCall` | A press is a fact: a floor and a direction. |
| Call state | Entity → `callState` | Layer 6: one row of the hall-call table, with the car and the press order. |
| Event | Event → `Event` | Layer 4: one input to a car: a command, a sensor signal or a timer. |
| Car button | Attribute → `Event.Kind` | The kind `AddStop` with `StopCar`. It goes straight to its car. |
| Sensor | Attribute → `Event.Kind` | Each signal is one kind: `FloorReached`, `DoorFullyOpen`, `DoorBlocked`, `LoadChanged`. |
| Fire alarm | Attribute → `Event.Kind` | Layer 7: the kind `StartFireRecall`, sent to each car. |
| Cost function | Interface → `CostFunc` | Layer 3: a strategy that scores one car for one hall call. |
| LOOK cost | Implementation → `LOOKCost` | Implements `CostFunc`: the floors a car travels before it reaches the call. |
| Elevator | Interface → `Elevator` | Layer 4: a port that gives a `Snapshot` and takes an `Event`; `Car` implements it. |
| Snapshot | Value Object → `Snapshot` | Layer 4: an immutable copy of the state of one car. |
| Floor | Value Object → `Floor` | An integer. |
| Door | Attribute → `Car.door` | Layer 5: its own state machine, but no identity apart from its car. |
| Hardware | Interface → `Hardware` | A port to the hardware controller. Software sends intent; the controller enforces safety. |
| Hall panel | Interface → `HallPanel` | A port: button lamps and lanterns. |
| Listener | Interface → `Listener` | Layer 6: a car reports `Served`, `Released` and `Available` through it. |
| Clock | Interface → `Clock` | Layer 5: a port that starts timers. Tests replace it with a fake. |
| Config | Value Object → `Config` | The building and time settings of a car. |
| Fault | Attribute → `Car.state` | Layer 6: the state `Fault`. |
| Maintenance | Attribute → `Car.state` | Layer 6: the state `Maintenance`, after the car finishes its car calls. |
| Load | Attribute → `Snapshot.Full` | The dispatcher reads only "full or not". |
| Passenger | Attribute → `Car.load` | The system has no passenger identity: a passenger exists only as a call and as load. |
| Building | Attribute → `Config.Floors` | Configuration only. |

**Responsibilities:** each type that the design keeps, with its one responsibility.

```text
Car         own one car's state; run its state machine and LOOK sweep in one goroutine
Stops       hold the stops of one car by floor; decide stop, turn and serve
Dispatcher  give each hall call to one car; keep each call until a car serves it
callState   hold the car and the press order of one hall call
CostFunc    score one car for one hall call
LOOKCost    count the floors a car travels before it reaches the call
Snapshot    give other goroutines an immutable copy of one car's state
HallCall    record a lit hall button: a floor and a direction
Event       carry one input to a car: a command, a sensor signal or a timer
Config      hold the building and time settings of a car
Elevator    give the dispatcher its view of a car
Hardware    send motion and door intent to the hardware controller
HallPanel   light hall buttons and lanterns
Listener    receive Served, Released and Available from a car
Clock       start timers; tests replace it with a fake
Floor       name one floor by its number
```

## 14. Core Types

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
type Stop uint8
const (
	StopCar  Stop = 1 << iota // a passenger in the car pressed this floor
	StopUp                    // a passenger at the landing pressed Up
	StopDown                  // a passenger at the landing pressed Down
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

```go
// HallCall is a lit hall button. It is also the key of the table of the dispatcher.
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

// Snapshot is an immutable copy of the state of one car.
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
// Stops is the table of every floor of one car: s[f] is floor f, a bit set of
// StopCar, StopUp and StopDown. Its length is cfg.Floors and never changes.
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

// LOOKCost is the number of floors the car travels before it reaches the call.
type LOOKCost struct{}
```

## 15. Entity and Communication Diagram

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

## 16. Design Patterns Used

| Pattern | Where | Why it fits |
|---|---|---|
| Strategy | `CostFunc`, `LOOKCost` | The car-selection rule changes per building and per hour. The dispatcher loop and its tests do not change (Layer 3). |
| Command | `Event` | Commands, sensor signals and timers are values in one inbox. The sender does not wait while the car is busy (Layer 4). |
| Adapter | `Hardware`, `HallPanel`, `Clock` | Production wraps the controller and real time. Tests use fakes, so every scenario in this note runs without hardware. |

### SOLID in This Design

**Single Responsibility:** `Stops` changes when the stop order rule changes. `LOOKCost` changes when the selection rule changes. `Car` changes when the state machine changes. `Dispatcher` changes when the life of a hall call changes.

**Open/Closed:** an ETA cost that adds door time is a new `CostFunc`. Destination dispatch is a new `CostFunc` and a wider `HallCall`. `Car` and `Stops` do not change in either case.

**Liskov Substitution:** every `CostFunc` must return `Ineligible` for a car that is not in the pool or is full, and must not change the snapshot. Every `Elevator` must never block in `Snapshot` or `TrySend`, because the dispatcher calls both under its lock.

**Interface Segregation:** `Elevator` gives the dispatcher three methods, not the internals of the car. `Hardware` holds motion and door commands only. If lights or fans join it, split it into `Motion` and `Doors`, so a door test does not fake the motor.

**Dependency Inversion:** `Car` holds `Hardware`, `Clock` and `Listener`. `Dispatcher` holds `Elevator`, `CostFunc` and `HallPanel`. `NewCar` and `NewDispatcher` receive all of them.

## 17. External Inputs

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

The adapters call `car.Send(ev)`, which waits for room in the inbox. Commands go the other way through `Hardware`. Tests call `Handle` directly and record `Hardware` calls in a fake.

## 18. State Machine: Car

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

`decide` runs each time the car stands with its door closed: in `Idle` after `AddStop`, and in `Stopped` after `DoorFullyClosed`. A car in `Fault` or `Maintenance` ignores `StartFireRecall` (Layer 7).

## 19. Sub-Component Lifecycle: Door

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

| Value | Too low | Too high | Typical |
|---|---|---|---|
| `Dwell` | The door closes on slow passengers. | Each stop costs more time; waits grow. | 3 to 5 s |
| `DoorLimit` | A slow but healthy door faults the car. | A jammed door holds the car before the fault. | 10 to 15 s |
| `MaxReopens` | The door nudges at a normal crowd. | One blocked doorway holds the car for minutes. | 2 to 3 |
| `BypassLoad` | Cars pass passengers who could fit. | Full cars stop where nobody can board. | 80% |

`Snapshot.State` lets the dispatcher see a car that stands at a floor: a hall call at that floor in the direction of the car costs 0, and `addStop` holds or reopens the door with no new trip.

## 20. Concurrency Model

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

The dispatcher uses a mutex, not an actor: its critical section is short and has no I/O. `Press` holds the lock for the table update and the rank, and lights the lamp after the unlock.

**Ownership invariant:** the state of a car is written by exactly one goroutine, its `Run` loop. Every other goroutine reads it only through the last published `Snapshot`, and changes it only through an `Event` on the inbox.

**Concurrency patterns:**

- Actor, in `Car`: sensors, timers and the dispatcher all change one car. One goroutine applies their events in arrival order (Layer 4).

## 21. Key Design Decisions and Rejected Alternatives

### The car orders its own stops

**Chosen:** the dispatcher sends a floor and a reason with `AddStop`; `Stops` decides the order at each `FloorReached`.

**Rejected: the dispatcher sends a full route.** The route is wrong after one floor, and only the car has its live position.

**Rejected: serve stops in arrival order, or the nearest stop first.** FIFO travels 25 floors where LOOK travels 8, and SSTF can starve a far stop. Layer 1.

### A stop records a direction

**Chosen:** a `Stop` bit set per floor.

**Rejected: a set of floors.** The car opens its door for a passenger who wants the other direction. Layer 2.

### The cheapest car under LOOK, not the nearest

**Chosen:** `LOOKCost` predicts the travel of each car under its own sweep.

**Rejected: the nearest car.** A car that is near but moves away arrives after 13 floors, not 1. Layer 3.

### One goroutine owns each car

**Chosen:** an actor with one inbox, and an `atomic.Pointer[Snapshot]` for readers.

**Rejected: a mutex per car.** Sensor, timer and dispatcher goroutines race for the lock and lose the event order. Layer 4.

### Publish the snapshot before notify

**Chosen:** `Handle` publishes the new `Snapshot`, then runs the queued `Listener` calls.

**Rejected: notify inside the handler.** The dispatcher reads the old snapshot and gives a released call back to the faulted car. Layer 6.

### Fire recall goes straight to each car

**Chosen:** the fire panel adapter calls `Send(StartFireRecall)` on each car.

**Rejected: route fire recall through the dispatcher.** A dispatcher bug, a full inbox or a restart delays a life-safety command. Layer 7.

## 22. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| A hall call arrives after the car passed the slow-down point of that floor | The car already decided at `FloorReached`. The stop waits for the next sweep in its direction. |
| Up and Down are both pressed at the floor of an idle car | `Serve` picks Up first. After the door closes with no stop above, `decide` reopens the door for Down. |
| A hall call arrives at a floor where the door is open, same direction | `addStop` calls `serveHere`: the dwell restarts and `Served` goes out. No new trip. |
| A car's inbox is full | `TrySend` returns false. `assign` tries the next car in the rank. |
| Every car is out of the pool | The call stays in the table with no car. `Retry` assigns it on `Available` or on the 1-second ticker, in press order. |
| The car is overloaded at a stop | `DwellExpired` restarts the dwell while load is above `OverLoad`. The door stays open. |
| The fire alarm starts while a passenger blocks the door | The car nudges the door closed, then goes to the recall floor. |
| A passenger presses a car button during fire recall | `addStop` ignores car calls in `FireRecall`. |
| `Served` arrives for a call that is not in the table | The delete does nothing, and the lamp goes off. |
| The dispatcher restarts | Cars keep and serve their hall calls. The hall panel adapter sends `Press` again for each lit button, which rebuilds the table. |

## 23. Extension Points

| Extension | What changes |
|---|---|
| Destination dispatch | `HallCall` gains a destination. A new `CostFunc` scores pickup plus ride. `Car` and `Stops` stay the same. |
| ETA cost with door time | A new `CostFunc`: floors × floor time + stops × stop time, from `Snapshot.Stops`. |
| Zones and express cars | `Config` gains the floors a car serves. `CostFunc` returns `Ineligible` outside them. |
| Assign again to a better car | A `RemoveStop` event kind in `Event`, and a re-rank on the `Dispatcher` ticker. |
| Park idle cars | A `Parker` interface that the `Dispatcher` calls on `Available`. |
| Firefighter Phase II | A new `State` in `Car`, reached from `FireRecall` with a key switch. |
| More hardware outputs | Split `Hardware` into `Motion` and `Doors` before lights or fans join it. |

## 24. Staff-Level Summary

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
                                LOOK: Stops, direction-tagged
                                │ publish, then notify: Served, Released
                                ▼
OUTPUT     Hardware (Adapter): Move, StopAt, OpenDoor, CloseDoor
           HallPanel (Adapter): Lamp, Lantern
```

### Invariants

1. **Single writer.** Only the `Run` goroutine of a car writes its state. Others read the published `Snapshot` or send an `Event`. Safety.
2. **Direction-tagged stops.** A car opens its door for a hall call only when it will leave in the direction of the call. Safety.
3. **No skipped stops.** A car keeps its direction while a stop lies ahead, and turns only when none does. Liveness, while the car stays in the pool.
4. **One owner per hall call.** Each lit hall call is in the table of the dispatcher, held by at most one car, until a car reports `Served`. Safety.
5. **Nothing dropped.** A car that cannot serve a hall call releases it, and the dispatcher assigns it again in press order. Liveness, while some car is in the pool.
6. **The dispatcher never waits.** Under its lock, the dispatcher uses only atomic snapshot loads and `TrySend`. Safety.
7. **Safety does not depend on the dispatcher.** Fire recall reaches each car directly, and the hardware controller enforces the interlocks. Safety.

### Sources

- [Elevator algorithm](https://en.wikipedia.org/wiki/Elevator_algorithm): SCAN and LOOK as disk scheduling.
- [LOOK algorithm](https://en.wikipedia.org/wiki/LOOK_algorithm): the turn at the last request.

## 25. Practice

### Change One Requirement

For each change, name the first decision and the smallest change. Then open the answers.

1. Passengers enter their destination at a panel in the lobby.
2. In the morning, idle cars wait at the lobby.
3. Cars 1 to 4 serve floors 0 to 20, and cars 5 to 8 serve floors 0 and 21 to 40.
4. The dispatcher may move a hall call to a better car after it assigned it.

<details><summary>Answers</summary>1. The first decision is the call key: HallCall gains a destination, a new CostFunc scores pickup plus ride, and the dispatcher sends a StopCar for the destination with the pickup; Direction-tagged stops still holds. 2. A Parker interface that the Dispatcher calls on Available sends idle cars to the lobby; Single writer holds, because parking is one more AddStop event. 3. Config gains the floors a car serves, and CostFunc returns Ineligible outside them; One owner per hall call still holds. 4. A RemoveStop event kind and a re-rank on the ticker, with a check that the old car has not served it; One owner per hall call holds only if the old car confirms the RemoveStop before the dispatcher sends AddStop to the new car.</details>

### Transfer Problem

Give this to someone who has not read this page, or do it yourself in 25 minutes on a blank page.

> Design the controller of a fleet of warehouse robots on one long aisle with 50 shelf positions. Pickers ask for a robot to bring a tote to a position, then go left or right; each robot also has tasks that its own screen adds. A dispatcher picks the robot for each pick request. A robot has a gripper that must confirm each grab within 5 seconds, and an emergency stop button on the wall must halt every robot even when the dispatcher is down. A robot with a low battery must give its requests to others.

Write the operations, the owner of each piece of state, the invariants, the method signatures, and one trace of an input on which an obvious design fails.

<details><summary>Answer key: one point each</summary>1. Each robot keeps its direction while a task lies ahead on the aisle, and turns only when none does. 2. A pick request records its position and the direction afterwards. 3. The dispatcher scores robots by their predicted travel under their own sweep, not by distance. 4. One goroutine owns each robot, with one inbox for commands, sensors and timers. 5. Each gripper timer has a generation, and a stale timer is ignored. 6. A robot with a low battery releases its pick requests after it publishes that it left the pool. 7. The emergency stop goes to every robot directly. Where a rule of this note does not apply as it is: a robot can leave the aisle to charge, so the pool changes by battery level, not only by state, and the cost must exclude a robot whose battery cannot finish the trip. A score is a diagnostic. It does not prove that the reader learned the method.</details>

### Rebuild Check

Two days after you read this page, take a blank page and 30 minutes, with no notes. Design the controller again: the types, `Stops.ShouldStop`, `Next` and `Serve`, `LOOKCost.Cost`, `Car.Run` and `Handle`, `doorEvent` and `leavePool`. Then check the result against each invariant of the Staff-Level Summary, and against your sketch from Try it yourself. Each invariant that your design breaks names the layer to read again.

### Recall Cards

<details><summary>P1. In what order does a car serve 8, 2, 7, 1 from floor 0?</summary>1, 2, 7, 8: LOOK keeps the direction while a stop lies ahead. Counterexample: FIFO travels 25 floors, and SSTF can starve a far stop.</details>

<details><summary>P2. A passenger at 4 wants Down; the car goes up to 8. Does it stop at 4?</summary>No: the stop records Down, so the car passes 4 and stops there on the way down. Counterexample: stops as floors only open the door for the wrong direction.</details>

<details><summary>P3. Which car takes Up at 7: A at 6 that moves down to 0, or B at 2 that moves up?</summary>B, at 5 floors; A must finish its sweep first, 13 floors. Counterexample: the nearest car picks A.</details>

<details><summary>P4. What keeps the events of one car in order?</summary>One goroutine owns the car and takes every event from one inbox; readers use a published snapshot. Counterexample: a mutex lets DoorFullyClosed apply before an earlier DoorBlocked.</details>

<details><summary>P5. Why does each timer carry a generation?</summary>A stale timer can fire after the door changed state; a generation that does not match is ignored. Counterexample: an old dwell closes the door on a passenger after a second press.</details>

<details><summary>P6. A car faults with hall calls. What happens to them?</summary>It publishes its new snapshot, then releases them, and the dispatcher assigns them to other cars. Counterexample: a release before publish sends the call back to the faulted car.</details>

<details><summary>P7. How does fire recall reach a car when the dispatcher is down?</summary>The fire panel sends StartFireRecall to each car directly with Send. Counterexample: through the dispatcher, a restart or a full inbox delays the recall.</details>

<details><summary>Invariant: Single writer</summary>Only Run writes the state of a car. Counterexample: a goroutine that writes car fields directly races with Run.</details>

<details><summary>Invariant: Direction-tagged stops</summary>The door opens for a hall call only in its direction. Counterexample: a car that moves up opens at 4 for a Down call.</details>

<details><summary>Invariant: No skipped stops</summary>Keep the direction while a stop lies ahead. Counterexample: nearest-first moves between 4 and 6 for ever while 9 waits.</details>

<details><summary>Invariant: One owner per hall call</summary>At most one car holds each call until Served. Counterexample: a call sent to every car makes every car stop.</details>

<details><summary>Invariant: Nothing dropped</summary>A car that cannot serve releases, and the dispatcher retries in press order. Counterexample: a faulted car that keeps its calls leaves passengers waiting for ever.</details>

<details><summary>Invariant: The dispatcher never waits</summary>Under its lock, only Snapshot and TrySend. Counterexample: a Send that waits on a stuck car freezes every press.</details>

<details><summary>Invariant: Safety does not depend on the dispatcher</summary>Fire recall goes straight to each car. Counterexample: a recall routed through the dispatcher stops when it restarts.</details>

## 26. Principles and Where Else They Apply

| Principle | Holds when | Other notes |
|---|---|---|
| P1. Keep the direction while work lies ahead, and turn only when none does | A far request must get a bound on its wait, and the work lies on one line. | None yet |
| P2. Record why a stop exists, not only where it is | The same place can be wanted for different reasons, and a stop for one reason does not serve the other. | None yet |
| P3. Predict a cost with the same rules that the target will follow | The target decides its own order, and the predictor can read its current plan. | None yet |
| P4. Let one goroutine own the state, take its inputs from one inbox, and publish an immutable snapshot for readers | Several sources change one object and their order matters, and readers can use a value that is one event old. | [Text editor](text-editor-lld.md): one goroutine owns the editor; others read a snapshot. |
| P5. Tag each timer with a generation, and ignore a timer from an old one | A timer cannot be cancelled reliably once it fires, and only the newest timer may act. | None yet |
| P6. Give back work that you cannot do, after you publish that you cannot do it | The one who reassigns the work reads your published state to choose the next owner. | None yet |
| P7. Send safety commands on a path that bypasses the optional components | The optional component can be down, slow or full when the safety command matters. | None yet |

## 27. Evidence

The lab is [labs/lld/elevator](../../labs/lld/elevator/). `go test -race ./...` passes all 24 tests.

| Claim | Test | Status |
|---|---|---|
| LOOK serves car calls in sweep order (Layer 1). | `TestLOOKSweepOrder` | Passes |
| `ShouldStop` follows the two stop rules (Layer 2). | `TestShouldStop` | Passes |
| Hall calls keep their direction in the running example (Layer 2). | `TestHallCallsKeepTheirDirection` | Passes |
| The turn point serves the other direction, and both buttons at one floor are served in turn (Layer 2). | `TestTurnPointServesTheOtherWay`, `TestBothButtonsAtOneFloor` | Passes |
| `Serve` announces the direction for the lantern (Layer 2). | `TestServeAnnouncesDirection` | Passes |
| `LOOKCost` returns the costs of the four cases (Layer 3). | `TestLOOKCostCases` | Passes |
| The nearest car is not the cheapest (Layer 3). | `TestNearestCarIsNotTheCheapest` | Passes |
| A second press changes nothing, and Served clears the lamp (Layer 3). | `TestSecondPressChangesNothing`, `TestServedClearsTheLamp` | Passes |
| A full inbox falls to the next car (Layer 4). | `TestFullInboxFallsToNextCar` | Passes |
| Many presses and snapshot reads at once, with real car goroutines, have no race (Layer 4). | `TestConcurrentPresses` | Passes |
| A stale dwell timer is ignored (Layer 5). | `TestStaleDwellTimerIsIgnored` | Passes |
| A blocked door reopens, then nudges (Layer 5). | `TestBlockedDoorReopensThenNudges` | Passes |
| An overloaded car holds the door, and a hall call at the open door is served (Layer 5). | `TestOverloadHoldsTheDoor`, `TestHallCallAtTheOpenDoor` | Passes |
| A door timeout faults the car and releases its calls (Layers 5 and 6). | `TestDoorTimeoutFaultsAndReleases` | Passes |
| Released calls move to another car; calls with no car retry in press order (Layer 6). | `TestReleasedCallsMoveToAnotherCar`, `TestWaitingCallsRetryInPressOrder` | Passes |
| A full car skips hall calls; maintenance finishes car calls (Layer 6). | `TestFullCarSkipsHallCalls`, `TestMaintenanceFinishesCarCalls` | Passes |
| Fire recall sends every car to floor 0, drops hall calls, and a faulted car ignores it (Layer 7). | `TestFireRecall`, `TestFireRecallDropsHallCalls`, `TestFaultedCarIgnoresFireRecall` | Passes |
| Fire recall reaches the cars while the dispatcher is down (Layer 7). | None | Not checked |
| The transfer-problem score shows that a reader learned the method. | None | Not checked |
