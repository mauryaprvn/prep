# Elevator System Design — HLD

## Interview Positioning

The junior answer is "one elevator, one queue, move to the nearest floor." That shows algorithmic thinking, not systems thinking.

The staff-level answer is:

> Model each elevator car as a finite-state machine. Use a central dispatcher that runs a fleet-scheduling algorithm (LOOK or Destination Dispatch) over real-time car state. Separate control-plane concerns (config, building topology, maintenance windows) from data-plane concerns (request routing, real-time telemetry). Make the failure modes, energy trade-offs, and scalability for multi-building deployments explicit.

This is a classic **embedded + distributed systems** hybrid. The difficulty is not CRUD — it is reasoning about concurrent state, partial failures, and latency-sensitive coordination without a traditional web-scale database on the hot path.

---

## Clarifying Questions

Ask these first, then set your assumptions.

| Question | Why it matters |
|---|---|
| How tall is the building? How many elevators? | Determines whether simple SCAN or zoned Destination Dispatch is needed. |
| Is this one building or a fleet of buildings? | Single-building is a control-systems problem; fleet-wide is a distributed systems problem. |
| Smart buttons or traditional floor buttons? | Destination Dispatch (enter destination before boarding) vs. Classic (up/down call buttons). |
| What are the SLA targets for wait time? | Shapes algorithm priority and idle car positioning. |
| Are there VIP floors, freight elevators, or service elevators? | Introduces car-type constraints and priority routing. |
| Is energy efficiency a goal? | Changes idle parking strategy and group-dispatch behavior. |
| What are the failure recovery requirements? | Must elevators be recoverable mid-trip? Stuck-car alerting? |

**Assumptions for this design:**

- Large commercial high-rise: 50 floors, 8 elevator cars, one building.
- Classic button panels (up/down at each floor landing; floor selection inside car).
- Target wait time p95 < 30 seconds during peak hours.
- Cars may fail independently; the system must route around failures gracefully.
- Cloud-connected monitoring but local control plane — the building does not lose elevator service if the internet drops.

---

## Requirements

### Functional

- Accept floor call requests (up/down at a landing) and internal car requests (specific floor from inside).
- Assign an elevator car to service each external call.
- Move each car along its route, stopping at requested floors in optimal order.
- Open/close doors safely with sensor feedback.
- Handle maintenance mode: take a car out of the dispatch pool without disrupting in-transit passengers.
- Support fire-service mode: return all cars to ground floor, disable normal dispatch.
- Surface real-time status: floor position, direction, door state, load, and fault codes.

### Non-Functional

- **Availability**: dispatch decisions are made locally; cloud outage must not stop elevators.
- **Latency**: dispatch assignment < 50 ms from button press; car telemetry lag < 200 ms.
- **Safety**: all safety-critical actions (door open, motor start/stop) go through a hardware PLC; software can only signal intent, not bypass safety interlocks.
- **Observability**: per-car fault log, per-building wait-time histogram, energy consumption metrics.
- **Scalability**: the architecture must generalize to a multi-building fleet without redesigning the core.

### Explicit Non-Goals

- Full PLC / hardware firmware design.
- Passenger authentication or access control integration (important but a separate subsystem).
- Predictive ML dispatch (mention it as a future extension, do not over-engineer now).

---

## Scale Estimation

```
Building: 50 floors, 8 cars
Peak throughput: ~500 passengers/hour (large office building morning rush)
Button presses: ~2,000/hour peak ≈ 0.6 req/sec
Telemetry events: 8 cars × 10 events/sec = 80 events/sec
State per car: ~200 bytes (position, direction, door state, queue, fault flags)
Total hot state: 8 × 200 B ≈ 1.6 KB — trivially fits in memory
```

This is **not** a big-data problem at one building. The interesting challenges are:
1. Correctness under concurrent requests and car failures.
2. Algorithm quality (wait-time SLA).
3. Architecture that scales to a fleet of thousands of buildings.

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        BUILDING LOCAL CLUSTER                        │
│                                                                     │
│  ┌──────────────┐    ┌─────────────────────┐    ┌───────────────┐  │
│  │  Floor Panel │    │   Car Controller    │    │  Car Panel    │  │
│  │  (HW Button) │    │   (Embedded FSM)    │    │  (HW Button)  │  │
│  │  Up / Down   │───▶│   per elevator car  │◀───│  Floor Select │  │
│  └──────┬───────┘    └──────────┬──────────┘    └───────────────┘  │
│         │                       │ telemetry + ack                   │
│         │ call event            ▼                                   │
│         │            ┌─────────────────────┐                        │
│         └───────────▶│    Dispatcher       │                        │
│                       │  (Fleet Scheduler)  │                        │
│                       │  - LOOK algorithm   │                        │
│                       │  - car assignment   │                        │
│                       │  - priority routing │                        │
│                       └──────────┬──────────┘                        │
│                                  │                                   │
│                       ┌──────────▼──────────┐                        │
│                       │   State Store       │                        │
│                       │   (in-process or    │                        │
│                       │    local Redis)     │                        │
│                       └──────────┬──────────┘                        │
│                                  │                                   │
│                       ┌──────────▼──────────┐                        │
│                       │  Telemetry Gateway  │                        │
│                       │  (async, buffered)  │                        │
│                       └──────────┬──────────┘                        │
└──────────────────────────────────┼─────────────────────────────────┘
                                   │ async (non-blocking)
                                   ▼
                       ┌──────────────────────┐
                       │   Cloud Control Plane │
                       │  - Fleet dashboard    │
                       │  - Alerting / SLAs    │
                       │  - Config management  │
                       │  - Predictive models  │
                       └──────────────────────┘
```

**Key architectural principle:** The local cluster is authoritative. The cloud is observability and config — never on the critical path of a dispatch decision.

---

## Core Components

### 1. Elevator Car Controller (FSM)

Each car runs an independent finite-state machine. State transitions are driven by sensor events (floor sensor, door sensor, weight sensor) and dispatcher commands.

```
States:
  IDLE        — parked, doors closed, no pending stops
  MOVING_UP   — traveling upward
  MOVING_DOWN — traveling downward
  DOOR_OPEN   — stopped at floor, doors open
  DOOR_CLOSE  — doors closing, ready to move
  MAINTENANCE — out of dispatch pool, manual control
  FAULT       — hardware fault detected, safe stop
  FIRE_SERVICE — emergency mode, returning to ground

Transitions:
  IDLE        + dispatch_command   → MOVING_UP / MOVING_DOWN
  MOVING_*    + floor_reached      → DOOR_OPEN (if stop scheduled)
  MOVING_*    + floor_reached      → continue MOVING_* (if not scheduled)
  DOOR_OPEN   + door_timer_expired → DOOR_CLOSE
  DOOR_OPEN   + obstruction_clear  → DOOR_CLOSE
  DOOR_CLOSE  + doors_confirmed    → IDLE (if queue empty) / MOVING_*
  ANY         + fault_signal       → FAULT
  ANY         + fire_alarm         → FIRE_SERVICE
```

**Responsibilities:**
- Maintain its own ordered stop queue (floors to visit in current direction).
- Acknowledge dispatcher assignments.
- Report position, direction, door state, and fault codes on every state change and on a 1-second heartbeat.
- Never accept a dispatcher command that violates hardware safety interlocks — the PLC is the final authority.

---

### 2. Dispatcher (Fleet Scheduler)

The brain of the system. Receives external call events, evaluates all car states, and assigns the optimal car.

**Input:** `CallEvent { floor: int, direction: UP|DOWN, timestamp }`

**Output:** `Assignment { car_id: int, eta_seconds: float }`

#### Scheduling Algorithm: LOOK (default for classic panels)

LOOK is a refinement of SCAN (the classic elevator algorithm):

```
For each car, compute a cost score:
  1. If car is IDLE:
       cost = |car.floor - request.floor|    ← simple distance
  2. If car is moving TOWARD the request in the same direction:
       cost = |car.floor - request.floor|    ← will naturally pass by
  3. If car is moving TOWARD the request in the OPPOSITE direction:
       cost = (distance to reverse point) + (reverse point to request)
  4. If car is moving AWAY from the request:
       cost = (full remaining route length) + (distance from end to request)

Assign the car with the lowest cost.
Ties broken by: current load → car ID (deterministic).
```

This is O(C × F) where C = number of cars and F = floors — trivially fast.

**Why LOOK over SCAN?**
SCAN reverses at the top and bottom floor even if there are no requests there. LOOK reverses at the last request in each direction, reducing unnecessary travel.

#### Destination Dispatch (for premium buildings)

Passengers enter their destination floor *before* boarding. The dispatcher groups passengers going to nearby floors into the same car, dramatically reducing stops per trip.

```
Group passengers: bin destination floors into clusters (e.g., floors 1-10, 11-20, 21-30)
Assign per group: minimize total stops × cars used
Tradeoff: requires touchscreen/keypad kiosks at landings, passenger change behavior
```

Use Destination Dispatch when: building > 30 floors, peak traffic > 1,000 passengers/hour, or energy efficiency is a hard requirement.

---

### 3. State Store

All car states and pending requests live in a shared in-memory store. At single-building scale, this is an in-process concurrent map or local Redis instance.

**Car State Record:**
```
CarState {
  car_id:          int
  current_floor:   int
  direction:       UP | DOWN | IDLE
  door_state:      OPEN | CLOSED | OPENING | CLOSING
  stop_queue:      sorted set of floors
  in_car_requests: set of floors (from internal panel)
  load_percent:    int          // weight sensor
  state:           FSM state
  last_heartbeat:  timestamp
  fault_code:      string | null
}
```

**Pending Calls (unassigned external requests):**
```
CallQueue: priority queue sorted by (timestamp)
  each entry: { floor, direction, timestamp, retry_count }
```

If the assigned car fails before servicing a call, the Dispatcher's health monitor re-queues the call to the pending pool and reassigns it.

---

### 4. Telemetry Gateway

Asynchronous, buffered pipeline from local cluster to cloud. **Never blocks dispatch decisions.**

- Car controllers push state events to a local message bus (in-process channel or local MQTT broker).
- The gateway batches and forwards to cloud (Kafka, Kinesis, or equivalent) with at-least-once delivery.
- On network partition: events are buffered locally (ring buffer, e.g., 24 hours of data). No dispatch degradation.
- Cloud consumes telemetry for: dashboards, SLA alerting (p95 wait time), predictive maintenance (vibration anomalies), energy reports.

---

### 5. Cloud Control Plane

Not on the dispatch critical path. Responsibilities:

- **Fleet dashboard**: per-building wait time histograms, car utilization, fault history.
- **Config management**: push updated scheduling policies (peak-hour zone assignments, VIP floor priorities) to local clusters.
- **Alerting**: page on-call if a car is in FAULT state > 5 minutes, or if wait-time p95 exceeds SLA.
- **Predictive models** (future): time-series traffic patterns → pre-position idle cars before morning rush.

---

## Data Model

### Building Topology (config, not hot-path)

```
Building {
  building_id:  string
  floors:       int
  cars:         List[Car]
  zones:        List[Zone]            // floor ranges served by each bank
  special_floors: {
    lobby:      int,
    freight:    List[int],
    vip:        List[int]
  }
}

Car {
  car_id:         int
  type:           PASSENGER | FREIGHT | SERVICE
  capacity_kg:    int
  min_floor:      int                 // for zone restrictions
  max_floor:      int
}

Zone {
  zone_id:        int
  floor_range:    [int, int]
  assigned_cars:  List[int]
}
```

### Runtime State (hot-path, in-memory)

```
CarState (see above)

CallEvent {
  event_id:     uuid
  floor:        int
  direction:    UP | DOWN
  timestamp:    int64 (epoch ms)
  assigned_car: int | null
  served_at:    int64 | null
}
```

---

## API Design

### Internal APIs (Dispatcher ↔ Car Controller)

These are message-passing interfaces, not REST — latency matters.

```
// Dispatcher → Car
AssignStop(car_id, floor, priority: NORMAL|HIGH)
CancelStop(car_id, floor)
SetMode(car_id, mode: NORMAL|MAINTENANCE|FIRE_SERVICE)

// Car → Dispatcher (events)
FloorReached(car_id, floor, timestamp)
DoorEvent(car_id, event: OPENED|CLOSED|OBSTRUCTED, timestamp)
FaultReport(car_id, fault_code, timestamp)
Heartbeat(car_id, state_snapshot, timestamp)
```

### External APIs (Cloud Control Plane, Building Management System)

```
GET  /buildings/{id}/cars                  → List[CarStatus]
GET  /buildings/{id}/cars/{car_id}/history → telemetry events
POST /buildings/{id}/cars/{car_id}/mode    → set MAINTENANCE / FIRE_SERVICE
GET  /buildings/{id}/metrics/wait-time     → p50/p95/p99 histograms
GET  /buildings/{id}/metrics/energy        → kWh per trip, per day
POST /buildings/{id}/config                → push scheduling policy update
```

---

## Deep Dives

### Failure Handling

**Car fails mid-trip (motor fault, door stuck):**
1. Car FSM transitions to `FAULT`, broadcasts `FaultReport`.
2. Dispatcher marks car unavailable, removes from assignment pool.
3. Any unserviced calls in the failed car's queue are re-queued as new `CallEvents` (with elevated priority to compensate for wait time already accumulated).
4. Car's in-car passengers: car stops at nearest safe floor and opens doors. Physical alarm activated.
5. Ops alert fired via cloud. Maintenance dispatched.

**Dispatcher process crashes:**
- Car controllers continue executing their current stop queues safely — they do not stop mid-trip.
- On dispatcher restart, it reads current `CarState` from each car's last heartbeat and rebuilds its view. Pending `CallEvents` that have no assignment are re-evaluated.
- For HA: run dispatcher as active/passive pair on two local servers. Failover < 1 second using a simple leader election (e.g., heartbeat + lease).

**Network to cloud drops:**
- Local cluster operates fully autonomously. Telemetry buffers locally.
- Config updates (scheduling policy) cannot be pushed during outage — this is acceptable; last-known-good config remains active.

**Door obstruction:**
- Obstacle sensor triggers `OBSTRUCTED` event. Door re-opens. Retry up to 3 times.
- After 3 failures: car transitions to `FAULT`, alerts maintenance, logs event.

---

### Algorithm Selection Trade-offs

| Algorithm | Strengths | Weaknesses | Use When |
|---|---|---|---|
| LOOK | Simple, low starvation risk, good average wait | Not optimal under heterogeneous load | Default for most buildings |
| Nearest Car (NCA) | Minimizes per-request latency | High variance, can starve distant floors | Low-traffic buildings |
| Destination Dispatch | Best throughput, energy efficient | Requires kiosk hardware, behavior change | High-rise, high-volume |
| Zone-based | Predictable wait times, scales to many cars | Underutilizes cars across zones | Buildings > 20 cars |
| Predictive (ML) | Pre-positions cars for peak load | Complex to train/operate, cold-start issues | Smart buildings with data history |

**Staff-level insight:** No single algorithm dominates. Production systems use a hybrid: zone partitioning as the outer layer (which bank handles which floors), then LOOK within each zone, switching to Destination Dispatch during peak hours if kiosks are installed. The scheduling policy is a config parameter, not a hard-coded choice.

---

### Energy Optimization

Often overlooked in interviews, important for a staff engineer:

1. **Idle parking**: when no requests pending, park cars at high-traffic floors (lobby, cafeteria floor) based on time-of-day prediction rather than leaving them at random floors.
2. **Motion coasting**: let car decelerate naturally rather than powered braking — saves ~15% energy.
3. **Group dispatch**: prefer assigning a car already serving nearby floors over dispatching a second car (reduces total car-trips).
4. **Peak/off-peak modes**: during off-peak hours (nights, weekends), take 50% of cars offline and route all traffic through remaining cars. Wake sleeping cars when queue depth exceeds threshold.

---

### Scalability to Fleet (Multi-Building)

When managing thousands of buildings:

```
Single building:     local dispatcher, local state, cloud = observability only
Fleet (1-100 bldgs): shared cloud config service, per-building local dispatch
Fleet (1,000+ bldgs): regional config pods, per-building local dispatch, global analytics
```

The local-first architecture scales linearly — adding buildings does not increase load on any existing building's dispatcher.

Cloud-side scaling:
- Telemetry ingestion: Kafka with one partition per building. Stateless consumers per building-group.
- Config management: versioned config records in a distributed KV store (etcd or DynamoDB). Local clusters poll or receive push via long-poll.
- Dashboard: pre-aggregated metrics per building, per region. Do not query raw telemetry in real-time.

---

### Observability

Metrics to track (expose via Prometheus / cloud metrics):

```
elevator_wait_time_seconds{building, direction}    histogram
elevator_trip_time_seconds{building, car_id}       histogram
elevator_car_stops_total{building, car_id}         counter
elevator_car_state{building, car_id, state}        gauge
elevator_fault_total{building, car_id, fault_code} counter
elevator_energy_kwh{building, car_id}              counter
elevator_door_obstruction_total{building, car_id}  counter
elevator_queue_depth{building}                     gauge
```

**SLO examples:**
- p95 wait time < 30 seconds during peak hours (7–9 AM, 5–7 PM)
- Car fault-to-recovery time p95 < 4 hours
- Dispatcher process availability > 99.9% per building

---

## Edge Cases to Address in the Interview

| Scenario | Handling |
|---|---|
| All cars in FAULT | Physical backup (firefighter manual operation). Alert immediately. All cars out = escalation P0. |
| Overloaded car (weight limit) | Weight sensor triggers door-reopen. Dispatcher assigns a second car. Passenger count tracked. |
| Power outage | UPS kicks in. Cars complete current trip to nearest floor, open doors, park. No new dispatch until power restored. |
| Fire alarm | Fire service mode: all cars return to lobby. Doors held open. Firefighter key switch enables manual control. |
| Flood / seismic event | Building Management System signal → all cars park at safe floor (typically 2nd or 3rd), system lockout until inspection. |
| Wheelchair / accessibility request | Priority scheduling flag: car holds door open longer, announces floor audibly. Can be set per-call. |
| VIP or secured floor | Car checks access-control token before stopping at restricted floor. Integration point for badge system. |
| Simultaneous emergency evacuations | Pre-configured evacuation program: designate 2 cars for evacuation (top → lobby), others for fire service. |

---

## What the Interviewer Is Looking For at Staff Level

| Dimension | Expectation |
|---|---|
| Breadth | Cover requirements, components, APIs, data model, failure modes — without being prompted. |
| Depth | Go deep on the scheduling algorithm AND one failure mode. Don't stay shallow everywhere. |
| Trade-offs | Explicitly name trade-offs (LOOK vs Destination Dispatch, local-first vs cloud-authoritative). |
| Scalability | Address both single-building correctness AND fleet-scale architecture. |
| Safety thinking | Distinguish software control from hardware interlocks. Interviewers notice when candidates miss the PLC layer. |
| Operability | Mention observability, SLOs, alerting, and maintenance workflows unprompted. |
| Constraint recognition | Recognize this is NOT a web-scale DB problem — hot state fits in memory, latency is the challenge. |

**The single most common mistake:** Treating the elevator dispatcher as a web server with a database. The correct mental model is a **real-time embedded control system** with a cloud observability layer bolted on.

---

## Summary

```
Local cluster (per building):
  Car Controllers (FSM) ←→ Dispatcher (LOOK scheduler) ←→ In-memory State Store
                                  ↕ async
  Telemetry Gateway → Cloud (Kafka → Metrics, Alerts, Config)

Key choices:
  - Local-first authority: cloud outage never stops elevators
  - LOOK algorithm default; Destination Dispatch for high-rise/high-volume
  - Per-car FSM with hardware interlock boundary
  - Dispatcher HA via active/passive pair; recovery via car heartbeat replay
  - Fleet scaling is horizontal: one dispatcher cluster per building
```

This architecture handles the single-building problem correctly, is explainable in a 45-minute interview, and generalizes naturally to a fleet without a redesign.
