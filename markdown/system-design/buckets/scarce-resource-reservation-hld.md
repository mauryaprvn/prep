# Scarce-Resource Reservation HLD (Ticketmaster, Airbnb booking, flash sale)

## Interview Positioning

The interviewer is not testing whether you know "use a lock." They are testing whether you can **let one physical unit be claimed by exactly one of many simultaneous claimants — never two — while a thundering herd hammers a single row, and a 10-minute human checkout sits in the middle.** That tension between **must-not-oversell** (a correctness/safety invariant, fail closed) and **extreme contention + human think-time** is the whole bucket.

A staff-level answer threads three claims through the hour:

> 1. **The claim must be one atomic conditional write, never read-then-write.** "Check if available, then book it" is the time-of-check-to-time-of-use (TOCTOU) race that oversells. The fix is a single compare-and-set whose `WHERE` clause *is* the guard, and you trust the **rowcount**, not a prior read. (F7 — [Concurrency Control](../foundations/concurrency-control.md).)
> 2. **Hold and confirm are two phases, because you cannot hold a DB lock across human think-time.** A short, **auto-expiring lease** ("seat held for 10:00") is soft state; the durable **confirm** is a separate commit. This decouples "I'm choosing" from "I paid" and is what makes the system both correct *and* live.
> 3. **Confirm is a saga, not a transaction.** It spans inventory + an external card charge + fulfillment, so you orchestrate forward steps with compensations and make every step **idempotent** — "exactly once" is an *effect* you engineer, never a guarantee you assume. (F7 + F10 — [Distributed Transactions](../foundations/distributed-transactions.md), [Idempotency Tokens](../idempotency-tokens.md).)

This note is bucket **B6** ([prompt index](../prompt-index.md)); it depends on **F2 key & index design** (the inventory key shape decides the bottleneck), **F7 consistency & transactions** (the atomic claim and the confirm saga), and **F10 reliability patterns** (idempotency, leases, reconciliation, fail-closed). The closest sibling is **B7 money/ledger** — same idempotency-and-double-entry instincts; this bucket reserves *units*, that one reserves *money*.

---

## 0. The Trap: Read-Check-Then-Write (TOCTOU)

Spend the first two minutes naming this, because it is the senior-vs-staff line.

![TOCTOU race vs one atomic conditional claim](assets/scarce-resource-reservation-hld/01-toctou-and-atomic-claim.svg)

The naive design says: "`SELECT` the seat; if it's `available`, `UPDATE` it to `booked`." It is correct on one thread and catastrophic under contention:

- **Two buyers both read `available`.** The window between the read and the write is the race. Both decide "it's free," both write, both commit — **oversold**. One seat, two confirmed holders, one real-money incident.
- **More readers makes it worse, not better.** At on-sale QPS, thousands of threads sit in that window simultaneously.

The fix is to **collapse check-and-write into one atomic conditional write** and let the database serialize it:

```sql
UPDATE seat SET state='held', holder=:me, expires_at=:t
WHERE id=:seat AND state='available';
-- 1 row changed  -> you won the seat
-- 0 rows changed -> someone beat you; retry or pick another
```

There is **no separate read**. The `WHERE state='available'` predicate is the guard; the row is the lock; `affected_rows = 0` is how you learn you lost. If your design ever reads, branches in application code, then writes the decision back, push on it immediately — that is the trap.

| Reality | What breaks the naive model | The fix |
| --- | --- | --- |
| Concurrent claimants | read-then-write has a race window | **atomic CAS**, check rowcount (§8) |
| 10-min human checkout | can't hold a DB lock that long | **lease/hold with TTL**, then confirm (§9) |
| One hot unit / counter | a single row caps throughput | **shard the counter / serialize the writer** (§11) |
| Confirm spans payment | no 2PC across an external charge | **saga + idempotency + reconciliation** (§12) |

---

## 1. Requirements

### Functional

- **Browse availability**: show what's open (seat map, "N left", calendar of free nights).
- **Hold / reserve**: claim a specific unit (or *one of* N fungible units) for a short window so the buyer can check out.
- **Confirm**: turn a hold into a durable booking, usually after payment.
- **Release / expire**: an abandoned hold returns to the pool automatically.
- **Cancel / refund**: a confirmed booking can be returned to inventory (with a compensation/policy).
- (Scope knob) **Multi-unit atomic reservation**: 4 *adjacent* seats, or a *3-night* stay — all-or-nothing across several units.

### Non-Functional

- **Never oversell.** This is the cardinal invariant; it must **fail closed**. (Exception: *deliberate* overbooking — see §16, a business decision, not a bug.)
- **Handle extreme contention / thundering herd.** 10:00:00 on-sale, flash drops: demand ≫ supply, concentrated on the second.
- **Don't undersell.** Held-but-abandoned units are lost revenue; reclaim them fast.
- **Low-latency claim** under load (a hold should feel instant); **browse** can be slightly stale.
- **Durability of confirmed bookings** is non-negotiable; **holds are soft state** and may be lost.
- **Fairness** during a herd (FIFO-ish admission, not "fastest bot wins" where it matters).

### Explicit Non-Goals (S4 — What Not To Build)

- **The payment processor.** Card networks, PCI vaulting, settlement — that's B7 / an external provider. We *call* payment idempotently; we don't build it.
- **Listing search / ranking.** "Find me a hotel in Lisbon under $200" is B1/B5 search. Airbnb = **B6 reservation + B1 search**; this bucket owns the *claim*, not the discovery.
- **A general distributed lock manager.** Leases here are per-resource and DB-backed; a Chubby/ZooKeeper-style lock service is B11/F16. We borrow leases and fencing, we don't build the coordinator.
- **Seat-map rendering / UI.**
- **Global serializability across unrelated resources.** Each event/property/SKU is independent; you almost never need a transaction spanning two events. Don't pay for coordination you don't need.

---

## 2. Clarifying Questions (S5)

Ask three or four, then commit. Each of these *materially* changes the design:

| Question | Why it changes the design |
| --- | --- |
| **Assigned or fungible units?** | Seat 14C / room #237 (a specific row, CAS on it) vs "1 of 100 identical" (a counter, decrement-with-floor). Biggest fork (§7). |
| **What's the contention profile?** | Steady trickle (optimistic CAS is fine) vs thundering-herd on-sale / flash sale (waiting room + serialize the hot key). |
| **How long is the hold?** | Seconds (flash sale, no real checkout) vs minutes (seat + payment). Drives lease TTL and whether you even need a hold phase. |
| **Is overselling ever acceptable?** | Airlines/hotels deliberately overbook with a bump/compensation policy; a wedding venue is strictly one. Changes the invariant from `= capacity` to `<= capacity x (1+overbook)`. |
| **Single resource per booking, or multi-unit atomic?** | 1 seat vs 4 adjacent seats vs a 3-night stay (3 unit-nights, all-or-nothing). Multi-unit needs an atomic group claim (§7). |
| **One region or global?** | Does a resource live in one region (pin it, avoid cross-region consensus on the hot path) or must it be claimable worldwide (stronger store, higher claim latency)? |
| **What does confirm span?** | Just inventory, or inventory + payment + a third-party (the saga scope, §12). |
| **Per-user limits / anti-abuse?** | Caps on holds-per-user, bot defense, scalper throttling — real requirements for public drops, not nice-to-haves. |

---

## 3. Sizing — Reads Are Cheap, the Contended Write Is the Whole Game

```text
Browse / availability QPS         very high, cacheable, can be stale   -> cheap, scale with replicas + cache
Hold (claim) QPS                  spiky; on-sale concentrates on ONE event/SKU at T  -> the bottleneck
Confirm QPS                       << hold QPS (only the winners pay)    -> lower volume, but spans payment
Inventory size                    seats: 10^4-10^5 rows / event; hotels: rooms x nights (calendar); SKUs: a counter
Hold lease store                  one short-TTL key per active hold; sized to peak concurrent holds, not total demand
```

Two headline insights:

1. **The money is in the contended write, not the read volume.** Browse is a cache problem (F8); the design difficulty is the *hold* on a hot unit. A million-RPS browse is easy; a thousand-RPS claim on **one row** is the hard part.
2. **Supply is small and bounded; demand is huge and bursty.** 1,000 tickets, 1,000,000 buyers. You are not scaling storage — you are scaling *arbitration over a tiny contended resource*. That reframing (admission control + serialization, not sharding for capacity) is the staff tell.

---

## 4. Core Entities

```text
Resource       { resource_id, type: seat|room|sku|slot, ... }     // the unit (or unit-type for fungible)
InventoryUnit  { resource_id, state: available|held|confirmed,    // assigned: one row per unit
                 holder_id?, expires_at?, version }
StockCounter   { sku_id, available:int, [shard_id] }              // fungible: a counter (optionally sharded)
Hold           { hold_id, resource_id, user_id, expires_at }      // the lease (soft state, TTL)
Booking        { booking_id, resource_id(s), user_id, state, payment_ref, idempotency_key }  // durable
OverbookPolicy { resource_type, overbook_pct, bump_compensation } // optional, deliberate
WaitingToken   { user_id, position, admit_at }                    // admission control during a spike
```

Durable/authoritative vs soft/derived:

- **Source of truth:** the **inventory ledger** — each unit's authoritative `state` (and the confirmed `Booking`). Strongly consistent, durable. (§6)
- **Soft state (safe to lose):** the **Hold/lease**. If the lease store is wiped, the worst case is users re-hold; you must *never* let a volatile store be the only record of a **confirmed** booking.
- **Derived (rebuildable, eventually consistent):** the **availability view** (seat map, "N left", calendar) — a cached projection of the ledger. Always re-validated against truth at claim time.

---

## 5. Access Patterns

| Pattern | Frequency | Consistency need | Path |
| --- | --- | --- | --- |
| Browse availability | very high | eventually consistent (stale OK) | edge/cache -> availability view (derived) |
| **Hold / claim** | spiky, contended | **strong (atomic)** | reservation svc -> **atomic CAS on the ledger** |
| Confirm | low (winners only) | strong + durable | saga: reserve -> pay -> issue -> mark confirmed |
| Release / expire | continuous | strong (idempotent) | sweeper / TTL -> conditional release |
| Cancel / refund | low | strong + compensating | saga rollback returns the unit |

The dominant, design-defining pattern is **hold** — latency-critical, contended, must be exactly-once-correct. Everything else is comparatively easy. **Display can be stale; the claim must be exact** — that asymmetry is the load-bearing idea (§13).

---

## 6. Source Of Truth vs Derived Views

```text
SOURCE OF TRUTH (strong, durable)
  Inventory ledger   - each unit's state (available/held/confirmed); the ONLY writer is the reservation service
  Bookings           - confirmed reservations (+ payment_ref, idempotency_key)

SOFT STATE (safe to lose; never the record of a sale)
  Holds / leases     - short-TTL claims; lost lease => user just re-holds

DERIVED (rebuildable, eventually consistent)
  Availability view  - seat map / "N left" / calendar = projection(ledger) via CDC or read-replica
  Edge cache         - hot availability reads
```

The rule, stated as a principle: **inventory has exactly one writer and one source of truth; everything a buyer *sees* is a derived projection that gets re-validated at claim time.** This buys three things:

1. **No oversell from stale reads.** The seat map can say "2 left" when it's really 0 — fine as UX. You only ever *commit* against the ledger's atomic guard, which will reject the loser.
2. **The hold is disposable.** Losing the lease store degrades to "everyone re-holds," never to a lost sale or a double-allocation — *because the ledger, not the lease store, is truth.*
3. **Cheap, scalable browse.** The read firehose hits caches/replicas; the precious strong-consistency budget is spent only on the claim.

---

## 7. Key Design (F2) — Assigned Units vs Fungible Count

This is where **F2** ([Index Design](../foundations/index-design.md), [Data Modeling and Key Design](../foundations/data-modeling-and-key-design.md)) earns its keep. The inventory's *shape* decides both the claim mechanism and the bottleneck.

![Assigned units (row per unit) vs fungible counter, with counter sharding](assets/scarce-resource-reservation-hld/03-assigned-vs-fungible.svg)

**Assigned / distinguishable units** (seat 14C, room #237, a specific Jan-3 night):

- **One row per unit**, keyed by identity: `(event_id, seat_id)`, `(property_id, date)`.
- Claim = **conditional `UPDATE` on that one row** (`WHERE id=X AND state='available'`).
- Contention is **naturally spread across many rows** — but a *single hot event* still colocates all its seats on one partition, so the **partition** is hot even though the rows differ. Mitigate by sub-partitioning seats/sections and by a waiting room.
- Composite, sortable keys also serve the seat-map read (`WHERE event_id=X ORDER BY seat_id`).

**Fungible / interchangeable units** (100 identical flash-sale items, "180 economy seats", 50 GPU slots):

- You don't care *which* unit — only the **count**. Inventory is a **counter**: `stock(sku).available = N`.
- Claim = **atomic decrement with a floor**: `UPDATE stock SET available = available - 1 WHERE sku=X AND available > 0`. The `available > 0` guard is what prevents going negative — i.e., what prevents overselling.
- The counter is a **single hot row** — the worst-case bottleneck. Two scaling moves (§11): **shard the counter** (split 100 into 10x10, route by `hash(user)`, sum for display) or **serialize the writer** (Redis `DECR` in a Lua script / a per-SKU actor queue) to turn contention into sequential throughput.

**Idempotency key design (F10 lives in F2):** every claim/confirm carries a client-supplied `idempotency_key` (e.g., `hash(user, resource, attempt)`), unique-indexed so a retried request maps to the *same* outcome instead of a second booking. The key's *shape* is a key-design decision (§12).

**Multi-unit atomic claim:** "4 adjacent seats" or "3 nights" must be **all-or-nothing**. Either (a) one transaction that conditionally updates all N rows and commits only if all N changed, or (b) claim sequentially with compensation (release the ones you got if any fails). For date ranges, model the calendar as one row per `(property_id, night)` and claim the interval atomically — the classic hotel "no double-booked night" invariant.

---

## 8. The Atomic Claim — Compare-and-Set on the Ledger (Beat 7, F7)

The mechanics behind §0, grounded in **F7** ([Concurrency Control](../foundations/concurrency-control.md), [Transaction Isolation and MVCC](../transaction-isolation-and-mvcc.md)):

- **Optimistic / CAS (default).** The conditional `UPDATE` + rowcount check holds **no lock between requests**; the DB serializes the writes to the row. Great when contention is moderate. Under *extreme* contention it degrades — everyone's CAS on the same row fails and retries (§11).
- **Pessimistic (`SELECT ... FOR UPDATE`).** Correct and simple: lock the row, decide, write, commit. But it **holds a lock**, capping throughput, and you must commit fast — you **cannot** hold it across a 10-minute checkout. Use it for the brief hold transaction, never for think-time.
- **Isolation matters.** Under weaker isolation, two transactions can both believe a unit is free (a write-skew/phantom). The conditional `WHERE` predicate + a unique constraint (or `SERIALIZABLE`/`SELECT FOR UPDATE`) is what closes it. Name the isolation level you're relying on — that's a staff signal (see [Transaction Isolation and MVCC](../transaction-isolation-and-mvcc.md)).
- **Trust the rowcount, not a prior read.** The entire correctness argument is "the DB applied my predicate atomically and told me whether I won." No application-side `if available then book`.

---

## 9. The Lease Lifecycle — Hold Then Confirm (Beat 8)

![Reservation lifecycle: AVAILABLE -> HELD -> CONFIRMED with expire/release/cancel](assets/scarce-resource-reservation-hld/02-reservation-lifecycle.svg)

You cannot keep a database lock open while a human enters their card for ten minutes. So the claim is a **two-phase reservation**:

1. **Hold** (`AVAILABLE -> HELD`): an atomic CAS sets `holder` and `expires_at = now + TTL`. The hold is **soft state** — a lease. If it's lost, the user simply re-holds.
2. **Confirm** (`HELD -> CONFIRMED`): after payment, a durable commit flips the unit to `confirmed`. Only the holder can confirm, once.
3. **Expire / Release** (`HELD -> AVAILABLE`): the TTL elapses (sweeper/timing wheel) or the user cancels the cart → the unit returns to the pool. This step must be **idempotent and race-safe** with confirm (§14, diagram 7).
4. **Cancel / Refund** (`CONFIRMED -> AVAILABLE`): returns a confirmed unit via the saga's compensation.

Why a lease and not a lock: a lease is **self-healing** (it expires on its own, so a crashed client can't strand inventory forever) and **non-blocking** (no DB resource pinned to a human). The TTL is the single most important tuning knob — too long strands inventory under a no-show (undersell); too short evicts buyers mid-checkout. This is exactly the **timeout/lease** reliability pattern from **F10** ([Failure Modes And Repair Playbook](../foundations/failure-modes-and-repair-playbook.md)).

---

## 10. Baseline Architecture (Beat 8)

![Baseline architecture: waiting room, reservation service, inventory SoT, availability view, confirm saga, sweeper](assets/scarce-resource-reservation-hld/04-architecture.svg)

```text
READ path (eventually consistent):
  client -> gateway -> Availability Service -> Availability View (derived, cached)
            ^ Availability View is fed by CDC / a read replica from the ledger

CLAIM path (strong + durable):
  client -> [Waiting Room] -> gateway -> Reservation Service
         -> atomic CAS on Inventory Store (SOURCE OF TRUTH)
         -> set lease in Hold/Lease Store (Redis TTL, soft state)

CONFIRM path (saga):
  Reservation Service -> Checkout Orchestrator
         -> Payment (external, idempotent) -> Fulfillment (issue ticket)
         -> mark CONFIRMED in the ledger

RECLAIM:
  Sweeper / timing wheel -> expire stale holds -> unit returns to AVAILABLE (idempotent)
```

The seams that matter:

- **One writer of inventory.** The **Reservation Service** owns the atomic claim. Nothing else writes unit state — that's what keeps the invariant in one place (§16, Conway cut).
- **Source of truth vs derived, color-coded.** The **Inventory Store** is strong + durable; the **Availability View** is a cacheable projection re-validated at claim. **Holds** are soft state; the **sweeper** is async.
- **Waiting Room in front (for spikes).** A virtual queue admits buyers at a controlled rate, converting a herd into a stream the reservation service can actually serve (§11).
- **Confirm is its own orchestration.** The saga spans payment + fulfillment behind a narrow contract, so those teams iterate without touching the claim.

---

## 11. Scaling Bottleneck — The Contention Playbook (Beat 9)

![Contention playbook: pick the claim mechanism by contention profile](assets/scarce-resource-reservation-hld/05-contention-playbook.svg)

The bottleneck is always the same: **a popular resource concentrates writes on one row/partition.** There is no single "lock" answer — you pick by contention profile, and real systems **layer** all four:

| Mechanism | When | How | Cost |
| --- | --- | --- | --- |
| **Optimistic CAS** | moderate contention, distinguishable units | conditional `UPDATE` + rowcount; retry on 0 | retry storm if too hot (but no held locks) |
| **Lease, not lock** | long human think-time | short-TTL hold, sweeper reclaims | tune TTL; phantom holds if sweeper lags |
| **Single-writer serialize** | one hot fungible unit/counter | Redis Lua `DECR` / per-key actor queue; sequential | per-key throughput ceiling -> **shard the counter** |
| **Waiting room** | extreme on-sale spike | admit at controlled rate at the edge; FIFO tokens | wait UX; must be fair, not random |

Two traps to name out loud:

1. **Pessimistic `SELECT ... FOR UPDATE`** is correct but caps throughput and can't span think-time — use a lease.
2. **Naive optimistic retry collapses under extreme contention** — a million clients retrying the *same* row amplify load. Put a **waiting room** in front and **serialize/shard** the hot key.

**Hot-event (assigned) vs hot-SKU (fungible):** assigned inventory spreads across seat rows but still colocates per event — sub-partition sections, and gate with a waiting room. Fungible inventory is a single counter — **shard it** (`100 -> 10 x 10`, route by hash, sum for display, steal from a sibling bucket when one empties) and/or serialize on a single fast writer.

---

## 12. The Confirm Saga — F7 + F10 (Beat 8/10)

![Confirm saga with compensations and idempotency keys](assets/scarce-resource-reservation-hld/06-confirm-saga-idempotency.svg)

Confirm spans **inventory + an external card charge + fulfillment**. You **cannot** run a two-phase commit across a third-party payment API, so you use a **saga** ([Distributed Transactions](../foundations/distributed-transactions.md)): forward steps, each with a **compensation**, and an **idempotency key** on every step so retries are no-ops ([Idempotency Tokens](../idempotency-tokens.md)).

```text
FORWARD:   S1 Reserve (hold->pending) -> S2 Charge card -> S3 Issue ticket -> S4 Mark CONFIRMED
COMPENSATE (on failure, reverse order):   C2 Refund/void  <-  C1 Release hold
idempotency_key = hash(order_id, step)  -> a replayed step that already ran is a no-op
```

- **The nightmare to pre-empt: charged but not confirmed.** A crash between S2 (money taken) and S4 (ticket issued) must not silently lose money or oversell. A **durable saga log + transactional outbox** commits "I charged" together with the charge, so a recovery worker resumes from the last committed step; idempotency makes the replay safe (re-charge is a no-op).
- **"Charged but unissued" is a *reconcilable* state**, not a corruption — a sweeper resolves it (issue, or refund). That is the F10 discipline: design the partial-failure state so a job can repair it, rather than praying it never happens.
- **Exactly-once is an effect, not a guarantee.** At-least-once delivery + idempotent steps + reconciliation = the *effect* of exactly-once. Anyone who says "exactly-once delivery" has missed the point.
- **Reserve-then-pay vs pay-then-reserve:** most systems reserve (hold) *then* pay, so a failed payment just releases a hold (cheap compensation). Pay-then-reserve risks charging for something you then can't allocate (forced refund). Reserve-then-pay + short lease + waiting room is the standard shape.

---

## 13. Consistency Model — Per Subsystem

| Subsystem | What's stored | Consistency | Failure response |
| --- | --- | --- | --- |
| **Inventory ledger** | each unit's authoritative state | **Strong, durable** (the claim is atomic) | **Fail closed** — refuse the claim rather than risk oversell |
| **Bookings** | confirmed reservations | Strong, durable | Reconcile via saga log/outbox |
| Holds / leases | short-TTL claims | Soft, self-expiring | **Safe to lose** — user re-holds; never holds a *confirmed* record |
| Availability view | seat map / "N left" / calendar | Eventually consistent | Fail-open: serve slightly stale; re-validate at claim |
| Waiting room | admission tokens | Best-effort, fair-ish | Fail-open: widen/narrow admission rate |

The rule: **the display fails open, the claim fails closed.** Showing "2 left" when it's really 0 is acceptable; *confirming* a unit that isn't there is not. Every read can be stale and every soft-state store can be lost, because correctness lives entirely in the ledger's atomic guard.

---

## 14. Failure Modes — With Recovery (Beat 10)

### 14.1 Oversell (the cardinal sin)

- **Cause:** non-atomic claim (TOCTOU), trusting a cache as truth, or split-brain across counter shards.
- **Response:** atomic conditional write on the ledger; unique constraint as a backstop; reconcile shard sums. **Fail closed** — when in doubt, reject. Overselling is a real-money incident; underselling one seat is not.

### 14.2 Undersell / phantom holds (inventory leak)

- **Cause:** holds that never confirm and never expire — sweeper down, lease store lost, TTL too long under no-shows.
- **Response:** the TTL is a **hard backstop** (even if the sweeper lags, `expires_at <= now()` makes a hold non-confirmable); an idempotent sweeper; a periodic **reconciliation job** comparing held-but-unconfirmed against actual bookings.

### 14.3 Expiry vs confirm race

![Expiry vs confirm race and the guarded CAS that resolves it](assets/scarce-resource-reservation-hld/07-expiry-confirm-race.svg)

- **Cause:** at `t ~ expires_at`, the sweeper releases while the holder confirms — unguarded, you oversell (released + confirmed) or charge for a released unit.
- **Response:** **one guarded conditional write per writer on the same row**, so the DB serializes them. Confirm: `... WHERE holder=A AND state='held' AND expires_at > now()`. Expire: `... WHERE state='held' AND expires_at <= now()`. The loser gets 0 rows and backs off. `now()` is the **DB clock** (authority), not the sweeper's wall clock; for a hold in a *separate* store (Redis), add a **fencing token** ([Consensus, Leases, Fencing](../foundations/consensus-leases-and-fencing.md)).

### 14.4 Double-confirm / double-charge

- **Cause:** the buyer retries confirm, or the saga re-runs.
- **Response:** **idempotency keys** on confirm and on the charge; confirm guarded by `WHERE state='held' AND holder=X`. The second attempt returns the *same* booking, charges once.

### 14.5 Lease store (Redis) wiped

- **Response:** holds are **soft state** — losing them means active buyers re-hold (minor). The ledger remains the truth for *confirmed* units, so nothing is double-allocated. The design rule that makes this safe: **never let a volatile store be the only record of a confirmed sale.**

### 14.6 Payment captured but confirm write fails

- **Response:** the **saga log + outbox** make "charged but unissued" reconcilable; a recovery worker resumes (issue) or compensates (refund). Idempotency makes resume safe. (§12.)

### 14.7 Thundering-herd overload at on-sale

- **Response:** **waiting room** admits at a controlled, fair rate; **serialize/shard** the hot key; degrade browse to cached/stale; shed load before it reaches the ledger. Never let the herd retry-storm the contended row directly.

---

## 15. Migration Playbook (S1) — Evolving Under Load Without Downtime

1. **v0 — single DB, `SELECT ... FOR UPDATE` per unit; hold = transaction.** Correct, simple; dies under contention and can't span checkout. Fine at tiny scale.
2. **v1 — lease columns (`holder`, `expires_at`) + conditional `UPDATE` + a sweeper.** Replace the long lock with a soft lease; decouple think-time from DB locks. The core unlock.
3. **v2 — Redis hot-path for holds + a cached availability view (CDC from the ledger).** Speed up the claim and offload browse; the DB stays the source of truth for *confirmed*.
4. **v3 — shard inventory by resource (event/property); shard the counter for fungible SKUs.** Spread the hot partition / hot row.
5. **v4 — waiting room + admission control** for on-sale spikes; FIFO fairness, bot defense, per-user hold caps.
6. **v5 — confirm saga + outbox + idempotency** as confirm grows to span payment and fulfillment.
7. **v6 — multi-region with a strongly-consistent store** (Spanner / CockroachDB / Dynamo conditional writes). **Pin each resource to a home region** so the hot-path claim avoids cross-region consensus; only the rare cross-region booking pays the latency.

The property that makes each step safe: **the invariant lives in one atomic guard on a single source of truth; holds and views are disposable.** Every step changes performance, not correctness.

---

## 16. Staff-Level Tradeoffs

### 16.1 Cost Model (S2)

| Axis | Driver | Where the money goes |
| --- | --- | --- |
| **Contended-write throughput** | claim QPS on hot units | the real cost; bought down by serialize/shard + waiting room |
| **Browse / availability** | read QPS | cheap — caches + read replicas; stale is fine |
| **Lease store** | peak *concurrent* holds | sized to concurrency, not total demand; small |
| **Saga / payment** | confirm volume | the external charge dominates per-confirm cost |
| **Reconciliation / sweeper** | held-but-unconfirmed volume | amortized background cost; protects against leak |

The economic argument: **you spend on arbitrating a tiny contended resource, not on storage.** A waiting room is dramatically cheaper than letting a herd hammer the DB; sharding the counter trades a little display-accuracy complexity for linear write throughput.

### 16.2 Team Boundary Design (S3)

| Service | Owns | Contract |
| --- | --- | --- |
| **Reservation Service** | inventory ledger + the atomic claim | `hold() / confirm() / release()` |
| **Availability Service** | browse / seat map (read views) | `availability(resource) -> view` |
| **Checkout Orchestrator** | the confirm saga | drives reserve -> pay -> issue -> confirm |
| **Payment** | charging (idempotent) | `charge(idempotency_key) -> receipt` |
| **Waiting Room / Edge** | admission control + fairness | `admit(user) -> token` |

The Conway cut that matters: **the atomic claim must live in exactly one service.** If two services can write inventory state, the invariant fractures and you will oversell. Everything else (search, payment, fulfillment, admission) is a collaborator behind a narrow contract.

### 16.3 What Not To Build (S4)

Repeating the cuts: no payment processor (B7/provider), no listing search/ranking (B1/B5 — Airbnb pulls in search but this bucket owns the *claim*), no general lock manager (B11/F16), no UI, no global serializability across unrelated resources. Name the seams — "discovery -> search; charging -> payment; coordination -> lock service" — naming them *is* the staff signal.

### 16.4 When Overselling Is a Feature, Not a Bug

Airlines and hotels **deliberately overbook** (model no-shows, sell `capacity x (1 + overbook_pct)`, and **bump** with compensation when everyone shows). The invariant becomes "≤ capacity × (1 + policy)" with a compensation budget. Knowing that the "never oversell" rule is sometimes a *business* dial — and where the compensation cost lives — separates a staff answer from a rote one.

---

## 17. Mental Models To Carry Out Of This Note

1. **The claim is one atomic conditional write; trust the rowcount.** Never read-check-then-write. (§0, §8)
2. **Hold then confirm.** A short auto-expiring **lease** spans human think-time; the durable **confirm** is separate. A lease self-heals; a lock strands. (§9)
3. **Assigned vs fungible is the key-design fork.** Row-per-unit CAS vs counter-decrement-with-floor; the counter is the hot row you shard or serialize. (§7)
4. **Display fails open, claim fails closed.** Stale "N left" is fine; a committed oversell is an incident. (§13)
5. **One writer of inventory.** The invariant lives in a single atomic guard on a single source of truth. (§16)
6. **Confirm is a saga, not a transaction.** Forward steps + compensations + idempotency + reconciliation = exactly-once *effect*. (§12)
7. **Tame the herd before it reaches the row.** Waiting room + serialize/shard; naive optimistic retry storms collapse. (§11)
8. **Holds are disposable; confirmed bookings are sacred.** Never let a volatile store be the only record of a sale. (§6, §14.5)
9. **The expiry/confirm race is a guarded CAS on one row**, with `now()` from the DB clock (or a fencing token across stores). (§14.3)
10. **"Never oversell" can be a dial.** Overbooking + bump compensation is a deliberate business choice. (§16.4)

---

## 18. Canonical Prompts (Beat 12)

- **Design Ticketmaster** (the classic) — assigned seats, extreme on-sale herd, waiting room, hold-then-confirm. (§9–11.)
- **Design a flash-sale / limited-drop system** (PS5 restock, sneaker drop) — fungible counter, single hot row, serialize/shard, short holds. (§7, §11.)
- **Design Airbnb / hotel booking** — date-range room-nights, multi-night atomic claim, overbooking policy, **+ B1 listing search**. (§7, §16.4.)
- **Design airline seat booking** — assigned seats + deliberate overbooking + multi-leg (multi-unit atomic across segments). (§7, §16.4.)
- **Design OpenTable / appointment / parking / EV-charging / GPU-quota reservation** — time-slot resources; same hold-then-confirm machinery. (§9.)

All are the same bucket. The knobs are: **assigned vs fungible**, **contention profile**, **hold length**, **overbook policy**, **single vs multi-unit atomic**, and **single-region vs global**. The core — atomic claim, lease lifecycle, confirm saga — is identical.

---

## 19. Drill Questions (Beat 13)

- Two buyers click "book seat 14C" in the same millisecond. Trace the exact mechanism that lets only one win. What does `affected_rows = 0` mean, and why is there no prior `SELECT`?
- Why can't you hold a DB lock across a 10-minute checkout? What replaces it, and what's the one tuning knob?
- Assigned vs fungible: write the claim SQL for each. Where's the bottleneck in each, and how do you scale it?
- A flash sale has 100 units in one counter row. Show the hot-row bottleneck and three ways to scale the write. What does the buyer see when a shard empties?
- The sweeper fires at the same instant the holder confirms. Draw the race and the two guarded writes that resolve it. Whose clock decides `expires_at`?
- 1,000,000 buyers at 10:00:00 for 1,000 tickets. Walk the path that keeps the ledger alive. Why does naive optimistic retry collapse, and what do you put in front?
- Payment is captured but the confirm write crashes. What does the buyer see, and how does the system reconcile without double-charging or overselling?
- A 3-night stay needs Jan-3, 4, 5 all free. How do you claim all three atomically? What if night 4 is taken mid-claim?
- Redis (the lease store) is flushed. What's lost and is it safe? Now answer the same for the confirmed-bookings store — why is the answer different?
- When is overselling the *correct* behavior? Model the policy and the compensation budget.
- 10x the on-sale traffic: what breaks first — the contended write, the lease store, or the waiting room? Defend it.

---

## 20. References And Further Reading

- **Foundations this bucket builds on**:
  - **F2** — [Index Design](../foundations/index-design.md), [Data Modeling and Key Design](../foundations/data-modeling-and-key-design.md) (inventory key shape, composite keys, hot partitions, idempotency-key design).
  - **F7** — [Concurrency Control](../foundations/concurrency-control.md), [Transaction Isolation and MVCC](../transaction-isolation-and-mvcc.md), [Distributed Transactions](../foundations/distributed-transactions.md) (atomic claim, isolation, saga vs 2PC).
  - **F10** — [Failure Modes And Repair Playbook](../foundations/failure-modes-and-repair-playbook.md), [Idempotency Tokens](../idempotency-tokens.md), [Multi-Region Design and Disaster Recovery](../foundations/multi-region-and-disaster-recovery.md) (leases, retries, reconciliation, fail-closed).
  - **F16** — [Consensus, Leases, Fencing](../foundations/consensus-leases-and-fencing.md) (fencing a hold that lives outside the ledger).
- **Sibling buckets**: [B7 Money / Ledger](../prompt-index.md) (idempotency + double-entry; reserves money rather than units — *defined, note pending*); [B1 Read-Heavy Feeds](read-heavy-feeds-hld.md) (Airbnb's listing-search half); [B3 Ride Matching](ride-matching-hld.md) (the "offer race" — two drivers offered one rider — is the same one-resource-many-claimants claim); [B11 Distributed Rate Limiter](distributed-rate-limiter-hld.md) (leases/fencing reused).
- **Substrate**: [Redis Internals (Production)](../foundations/redis-internals-production.md) — `DECR`/Lua for the serialized counter and TTL leases.
- **Industry**: Ticketmaster "Smart Queue" / virtual waiting room; Cloudflare Waiting Room; Shopify flash-sale / "throttle" write-ups; airline revenue-management overbooking literature; "booking system" double-booking case studies.
