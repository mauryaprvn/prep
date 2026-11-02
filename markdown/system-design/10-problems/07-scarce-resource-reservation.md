# Ticket and Inventory Reservation (Ticketmaster, Airbnb)

## What This Problem Really Is

Strip away the product names and every system in this family is doing the same thing: letting **one physical unit be claimed by exactly one of many people who all want it at the same moment**. A concert seat, a hotel room for a given night, one of a hundred limited-edition sneakers — there is one of it, and there are thousands of hands reaching for it.

Two forces pull against each other, and holding both at once is the entire challenge:

- You must **never sell the same unit twice**. Overselling is a real-money, real-trust incident, so when in doubt the system must refuse rather than risk it.
- You face **enormous, bursty contention**. At 10:00:00 on sale day, a million people press "buy" on the same thousand tickets in the same second, and a real checkout takes minutes while the buyer enters a card.

An interviewer asking you to "design Ticketmaster" is really asking whether you can prevent the double-sale under that contention without freezing the system solid. Three ideas carry the whole answer, and the rest of this note unpacks each one:

1. **Claim a unit with a single conditional write, never a read followed by a write.** Checking "is it free?" and then writing "it's mine" as two separate steps leaves a gap where two people both see "free." The fix is one database operation that checks and writes together. This is §0 and §8.
2. **Separate a short, expiring hold from the durable confirmation.** You cannot keep a database lock open for the ten minutes a person spends at checkout, so you give them a temporary hold that releases itself if they wander off, and only make it permanent once they pay. This is §9.
3. **Treat confirmation as a multi-step workflow, not a single transaction.** Confirming touches inventory, an outside payment provider, and ticket delivery — three systems that cannot share one database transaction — so you sequence them with undo steps and make each step safe to retry. This is §12.

This is bucket **B6** in the curriculum ([prompt index](../12-curriculum/03-prompt-index.md)). It builds on three foundations: **F2, key and index design**, because how you store inventory decides where it bottlenecks; **F7, consistency and transactions**, because the claim and the confirmation are concurrency problems; and **F10, reliability patterns**, because holds, retries, and reconciliation are what keep it correct when things fail. Its closest relative is **B7, money and ledgers**, which uses the same instincts to reserve money instead of units.

---

## Core Vocabulary — Defined Once, Used Throughout

The summary above already used six terms that the rest of the note leans on. Here is what each one means in plain language; the section that owns each idea explains it more deeply where it comes up.

| Term | What it means | Why it matters here |
| --- | --- | --- |
| **Assigned vs fungible unit** | An *assigned* unit is a specific, identifiable thing — seat 14C, room #237. A *fungible* unit is interchangeable, so you only care about the count, like "one of 100 identical items." | This single distinction decides how you store inventory and how you claim it. It is the biggest fork in the design (§7). |
| **Conditional update (compare-and-set)** | One `UPDATE` statement whose `WHERE` clause carries the condition for the change. The database checks the condition and writes in one indivisible step, then tells you how many rows it changed. | It is the only safe way to claim a contended unit, because it removes the gap between checking and writing (§0, §8). |
| **Lease (or "soft hold")** | A claim that carries an expiry time and releases itself automatically if it is not confirmed in time. It is "soft" because losing it is harmless. | It lets a buyer hold a unit through a multi-minute checkout without the system holding a database lock that whole time (§9). |
| **Saga with compensations** | A workflow of several steps where each forward step has a matching undo step, used when the steps cannot all fit inside one database transaction. | Confirming spans inventory, an outside card charge, and fulfillment, which cannot be one transaction (§12). |
| **Idempotency key** | A unique identifier attached to an operation and stored so that repeating the operation produces the same result instead of doing it twice. | It makes a retried hold, confirm, or charge safe, so a network retry never double-books or double-charges (§12, §14). |
| **Source of truth vs derived view** | The *source of truth* is the one authoritative, durable copy of the data. A *derived view* is a rebuildable copy (a cache or projection) that is allowed to be slightly out of date. | The inventory ledger is the source of truth; the seat map a buyer sees is a derived view, re-checked against truth at the moment of claiming (§6). |

The sections then flow as one argument rather than a checklist. First we establish **why the problem is hard** (§0–§3: the race, the requirements, the load). Then we pin down **what is authoritative** (§4–§6: the data, how it is used, the source of truth). Then we build **the core mechanism** (§7–§9: how to store inventory, how to claim it safely, how the hold-then-confirm lifecycle works). Then we assemble and scale it (§10–§12: the architecture, the bottleneck under load, the confirmation workflow). Finally we cover **running it in production** (§13–§16: consistency, failures, growth, and tradeoffs) and **recall** (§17–§20).

---

## 0. The Trap: Checking Then Writing (the Double-Booking Race)

The first thing to name in the interview is the mistake almost every naive design makes, because spotting it is what separates a senior answer from a junior one.

![The double-booking race versus a single atomic conditional claim](assets/scarce-resource-reservation-hld/01-toctou-and-atomic-claim.svg)

The tempting design reads like plain logic: "look up the seat; if it is available, mark it booked." On a single thread this is correct. Under contention it fails, because the looking and the marking are two separate steps:

- Two buyers both run the lookup at nearly the same time, and both see "available." Each then writes "booked," and both writes succeed. Now one seat has two owners. The window between the read and the write is the race, and it is where the double-sale is born.
- Adding more traffic makes it worse, not better. At on-sale volume, thousands of requests sit inside that window simultaneously.

The fix is to stop treating the check and the write as separate steps. Instead you issue a single update whose condition is part of the write itself, and let the database decide the winner:

```sql
UPDATE seat SET state='held', holder=:me, expires_at=:t
WHERE id=:seat AND state='available';
-- 1 row changed  -> you won the seat
-- 0 rows changed -> someone beat you; retry or pick another
```

It is worth being precise about what this statement is, because the whole design rests on it. A **conditional update** is an `UPDATE` whose `WHERE` clause carries the precondition for the change — here, `state='available'`. The database evaluates that condition and performs the write as one indivisible step, so no other transaction can slip in between the check and the write. It then reports how many rows it actually changed. If that count is `1`, the condition held and you won the seat; if it is `0`, the condition was already false because someone else got there first, and you lost. This same pattern is often called **compare-and-set**: compare the row to the state you expect, and set it only if it still matches. That is exactly what replaces the unsafe "read, then decide in your code, then write" with a check-and-write the database guarantees cannot be interrupted.

Notice there is no separate `SELECT`. The condition in the `WHERE` clause is the guard, the row itself acts as the lock, and the changed-row count is how you learn whether you won. If a design ever reads a value, branches on it in application code, and then writes the decision back, that is the trap — point it out immediately.

The same shape recurs for every hard part of this system, and the rest of the note is largely about applying it well:

| The difficulty | Why the naive version breaks | The fix, and where it is covered |
| --- | --- | --- |
| Many people claim at once | a read-then-write has a race window | a single conditional update; check the row count (§8) |
| Checkout takes ten human minutes | you cannot hold a database lock that long | a self-expiring hold, then a separate confirm (§9) |
| One unit (or counter) is extremely popular | a single row caps how fast you can write | split the counter or serialize the writer (§11) |
| Confirming spans an outside payment | you cannot wrap an external charge in one transaction | a saga with idempotency and reconciliation (§12) |

---

## 1. Requirements

With the central trap named, here is the scope the design has to cover.

### Functional

- **Browse availability.** Show what is open: a seat map, an "N left" count, or a calendar of free nights.
- **See availability update in real time.** Reflect units being taken by other people within a second or two, so a buyer is not chasing seats that are already gone (§10.1).
- **Hold a unit.** Claim a specific unit, or any one of a pool of interchangeable units, for a short window so the buyer can check out.
- **Confirm the hold.** Turn a temporary hold into a durable booking, usually after payment.
- **Release or expire a hold.** An abandoned hold returns to the pool on its own.
- **Cancel or refund.** A confirmed booking can be handed back to inventory, subject to a policy.
- **(A scope choice) Claim several units at once, atomically.** Four adjacent seats, or a three-night stay, must all succeed together or not at all.

### Non-Functional

- **Never oversell.** This is the one invariant that cannot bend, so the system must err toward refusing a claim rather than risk a double-sale. (The one exception, deliberate overbooking, is a business decision covered in §16.)
- **Survive a thundering herd.** On-sale moments and flash drops concentrate enormous demand into a single second against a tiny supply.
- **Do not undersell either.** A unit held by someone who walked away is lost revenue, so abandoned holds have to be reclaimed quickly.
- **Make claiming feel instant** under load, even while browsing is allowed to be slightly stale.
- **Never lose a confirmed booking.** Holds, by contrast, are disposable and may be lost without harm.
- **Be fair during a rush.** Roughly first-come-first-served, not "whoever has the fastest bot wins," wherever fairness matters.

### What We Will Not Build, and Why

Being explicit about the edges keeps the design focused, and naming these boundaries is itself a signal of seniority.

- **The payment processor.** Card networks, PCI compliance, and settlement belong to a payment provider or to bucket B7. This system *calls* payment safely; it does not implement it.
- **Search and discovery.** Finding "a hotel in Lisbon under \$200" is a search problem (buckets B1 and B5). Designing Airbnb means combining this reservation bucket with that search bucket; here we own the claim, not the discovery.
- **A general-purpose lock service.** The leases here are per-unit and live in the database. A standalone coordinator like ZooKeeper or Chubby is a different system (bucket B11, foundation F16). We borrow the ideas of leases and fencing without building the coordinator.
- **Seat-map rendering and the rest of the UI.**
- **One giant transaction spanning unrelated resources.** Each event, property, or product is independent, so you almost never need a transaction that touches two of them. Do not buy coordination you will not use.

---

## 2. Questions to Ask Before Designing

A few clarifying questions change the design enough that you should ask them before committing to an approach. These are the staff-signal questions — the ones whose answers actually move the architecture.

| Question | Why the answer changes the design |
| --- | --- |
| **Are the units specific or interchangeable?** | Seat 14C is a specific row you compare-and-set; "one of 100 identical" is a counter you decrement. This is the biggest fork (§7). |
| **What is the contention like?** | A steady trickle is fine with plain conditional updates. A thundering-herd on-sale needs a waiting room in front and a serialized hot path. |
| **How long is the hold?** | Seconds (a flash sale with no real checkout) versus minutes (a seat plus a card payment). This sets the lease length and even whether a hold phase is needed at all. |
| **Is overselling ever acceptable?** | Airlines and hotels deliberately overbook and compensate; a single wedding venue is strictly one. This changes the invariant from "exactly capacity" to "capacity plus a policy margin." |
| **One unit per booking, or several at once?** | One seat, four adjacent seats, or a three-night stay all differ. Several-at-once needs an all-or-nothing group claim (§7). |
| **One region or worldwide?** | If a unit lives in one region you can pin it there and avoid cross-region coordination on the hot path; if it must be claimable globally, the claim gets slower and the store stronger. |
| **What does confirmation touch?** | Just inventory, or inventory plus payment plus an outside fulfillment step? This sets the scope of the saga (§12). |
| **Are there per-user limits or abuse to defend against?** | Caps on holds per person, bot defense, and scalper throttling are real requirements for public drops, not extras. |
| **Is a live seat map needed?** | A map where seats grey out the instant others pick them needs a real-time push tier (§10.1); a plain refresh does not. |

---

## 3. Sizing: Where the Load Actually Is

Size one hot on-sale, because that is where the entire difficulty lives: **10K seats, 1M interested buyers, doors open at 10:00:00.**

```text
Browse:  1 M buyers polling the seat map every ~5 s ≈ 200 K reads/s
         cacheable, seconds-stale is fine ⇒ replicas + cache; routine

Claims:  most of the 1 M click within the first minute ⇒ ~16 K holds/s,
         ALL aimed at the same 10 K rows of ONE event
         supply : demand = 10 K : 1 M = 1% ⇒ 99% of claims MUST fail
         ⇒ the work is arbitration, not throughput: admit, order, reject early

Confirm: only winners pay ⇒ ~10 K confirms spread over minutes — tiny volume,
         but each spans a minutes-long payment ⇒ holds must expire on a lease

State:   hold store ≤ peak concurrent holds ≈ tens of K keys — trivially small
         inventory 10^4–10^5 rows/event ⇒ a whole event fits in ONE shard
```

Two conclusions matter. First, the cost and the difficulty live in the **contended write**, not in read volume. Browsing is an ordinary caching problem; the hard part is the claim on one popular unit. Serving a million reads per second is routine, while a thousand claims per second against a single row is the genuine challenge. Second, **supply is small and fixed while demand is huge and bursty** — a thousand tickets against a million buyers. You are not scaling storage; you are arbitrating access to a tiny contended resource. That reframing, toward admission control and serialization rather than sharding for capacity, is the key insight to lead with.

---

## 4. The Data: Core Entities

Here are the entities the rest of the design refers to. The comments mark which are authoritative and which are disposable.

```text
Resource       { resource_id, type: seat|room|sku|slot, ... }     // the unit, or unit-type for fungible
InventoryUnit  { resource_id, state: available|held|confirmed,    // assigned: one row per unit
                 holder_id?, expires_at?, version }
StockCounter   { sku_id, available:int, [shard_id] }              // fungible: a counter, optionally split
Hold           { hold_id, resource_id, user_id, expires_at }      // the lease; soft state with a TTL
Booking        { booking_id, resource_id(s), user_id, state, payment_ref, idempotency_key }  // durable
OverbookPolicy { resource_type, overbook_pct, bump_compensation } // optional and deliberate
WaitingToken   { user_id, position, admit_at }                    // admission control during a spike
```

Sorting these by how much you trust them sets up the next two sections. The **inventory ledger** — each unit's authoritative `state`, plus the confirmed `Booking` — is the source of truth: strongly consistent and durable. The **hold** is soft state; if the store holding leases is wiped, the worst outcome is that buyers re-acquire their holds, which is why a volatile store must never be the only record of a *confirmed* booking. The **availability view** that buyers browse — the seat map, the "N left" count, the calendar — is a derived projection of the ledger, allowed to lag and always re-checked against the truth at the moment of claiming.

---

## 5. How the System Is Used: Access Patterns

Those entities are touched in five distinct ways, and noticing how different they are is what lets you spend effort where it counts.

| Pattern | How often | Consistency it needs | Path it takes |
| --- | --- | --- | --- |
| Browse availability | very high | eventually consistent; stale is fine | edge cache, then the derived availability view |
| **Hold / claim** | spiky and contended | **strong and atomic** | reservation service runs a conditional update on the ledger |
| Confirm | low; only winners | strong and durable | the saga: reserve, pay, issue, mark confirmed |
| Release / expire | continuous | strong and idempotent | a sweeper or TTL runs a conditional release |
| Cancel / refund | low | strong and compensating | the saga runs in reverse to return the unit |

The pattern that defines the system is the **hold**: it is latency-critical, heavily contended, and must be exactly right. Everything else is comparatively easy. The load-bearing observation, which the consistency model in §13 returns to, is that **what a buyer sees may be stale, but the claim itself must be exact**.

---

## 6. What Is Authoritative, and What Is Just a Cached View

Section 4 sorted the data by trust; this section turns that into the governing rule of the design.

```text
SOURCE OF TRUTH (strong, durable)
  Inventory ledger   - each unit's state (available/held/confirmed); only the reservation service writes it
  Bookings           - confirmed reservations, with payment reference and idempotency key

SOFT STATE (safe to lose; never the record of a sale)
  Holds / leases     - short-lived claims; a lost lease just means the buyer re-holds

DERIVED (rebuildable, eventually consistent)
  Availability view  - the seat map, "N left", calendar; a projection of the ledger via CDC or a read replica
  Edge cache         - hot availability reads
```

The rule is this: **inventory has exactly one writer and one source of truth, and everything a buyer sees is a derived copy that gets re-checked against that truth at the moment of claiming.** Three good things follow.

First, stale reads can never cause a double-sale, because a buyer only ever commits against the ledger's atomic guard, which rejects the loser. A seat map that says "2 left" when the real number is 0 is a harmless display glitch, not an oversell.

Second, the hold becomes disposable. Losing the store that holds leases degrades the system to "everyone re-holds," never to a lost sale or a unit handed to two people, precisely because the ledger — not the lease store — is the truth.

Third, browsing stays cheap and scalable. The read firehose hits caches and replicas, leaving the expensive strong-consistency budget to be spent only on the claim itself.

---

## 7. How to Store Inventory: Specific Units vs an Interchangeable Count

Now we reach the core mechanism, and it starts with a modelling decision. Before you can claim a unit you have to decide how inventory is stored, and this one choice drives everything downstream: how the claim query is written, and where the system jams up under load. It is the part of the design that draws most heavily on the F2 foundation, data modelling and key design. There are two shapes, and the first clarifying question in §2 exists precisely to tell them apart.

![Specific units as one row each, versus an interchangeable counter, including counter sharding](assets/scarce-resource-reservation-hld/03-assigned-vs-fungible.svg)

**Specific, identifiable units** are things like seat 14C, hotel room #237, or the night of January 3rd. Each unit is its own database row, keyed by whatever identifies it, such as `(event_id, seat_id)` or `(property_id, date)`. To claim one, you run the conditional update from §0 against that single row. Because different buyers usually want different seats, the writes spread naturally across many rows. The catch is that all of one popular event's seats live together in a single partition, so that partition runs hot even though the individual rows are not colliding. You relieve it by splitting an event's seats across partitions — by section, for example — and by placing a waiting room in front during a rush.

**Interchangeable units** are things like 100 identical items in a flash sale, "180 economy seats," or 50 GPU slots. Nobody cares which specific one they get, only that they get one, so inventory collapses to a single number: a counter such as `available = 100`. To claim one, you decrement the counter but refuse to let it go negative:

```sql
UPDATE stock SET available = available - 1 WHERE sku = X AND available > 0;
```

That `available > 0` condition is the entire oversell guard. When the count reaches zero the update changes no rows and the buyer is told it is sold out. The downside is that every buyer is now writing to the same single row, which is the most concentrated contention possible. Section 11 covers the two ways out: split the counter into several smaller counters, or funnel all the writes through one fast, single-threaded path.

Two more concerns sit on top of this choice. The first is **how the idempotency key is shaped**, which is itself a key-design decision and the reason F2 and F10 meet here: every claim and confirm carries a unique key, often something like `hash(user, resource, attempt)`, stored under a unique index so that a retried request lands on the same outcome instead of creating a second booking (§12 returns to this). The second is **claiming several units at once**, where four adjacent seats or three consecutive nights must succeed or fail together. You handle that either with one transaction that conditionally updates all the rows and commits only if every one of them changed, or by claiming them one at a time and releasing the ones you got if any fails. For date ranges, modelling the calendar as one row per `(property_id, night)` lets you claim the whole interval atomically — this is the classic "no double-booked night" guarantee.

---

## 8. Claiming a Unit Safely: The Conditional Update in Detail

Sections 0 and 7 both relied on the conditional update. This section looks at exactly how that claim behaves and what it depends on, drawing on the F7 foundation (concurrency control, and transaction isolation and MVCC).

There are two families of concurrency control, and the difference is one of attitude:

- **Optimistic control assumes conflicts are rare and catches them at write time.** You take no lock; you simply run the conditional update, and if it changes zero rows you know someone got there first and you retry. This is the default here, and it is what the §0 statement is doing. It holds no lock between requests — the database briefly serializes the writes to the contended row — which makes it fast when contention is moderate. Under extreme contention it starts to struggle, because everyone's update targets the same row and most attempts fail and retry (§11 addresses this). The equivalent form for a counter is a **version check**: `UPDATE stock SET available = available - 1, version = version + 1 WHERE id = X AND version = :read_version`, where zero rows changed means a concurrent writer moved the version, so you retry. This is the pattern ByteByteGo uses for hotel inventory.
- **Pessimistic control assumes conflicts will happen and prevents them up front** by locking the row. `SELECT ... FOR UPDATE` takes the lock, then you decide, write, and commit. It is correct and simple, but it holds a lock, which caps throughput, and you must commit quickly — so it is fine for the brief hold transaction but must never be stretched across a ten-minute checkout.

One subtlety is worth saying out loud: **the isolation level you run at is part of the correctness argument.** Under weaker isolation, two transactions can both conclude a unit is free (a write-skew or phantom read). The conditional `WHERE` predicate, backed by a unique constraint or by serializable isolation, is what closes that hole. Stating which isolation level you are relying on is a mark of a careful answer.

The thread running through all of this is the same one from §0: **trust the row count, not a prior read.** The entire correctness claim is "the database applied my condition atomically and told me whether I won." There is no place for an application-side "if available, then book."

---

## 9. Holding Then Confirming: The Lease Lifecycle

We can claim a unit safely, but a real purchase is not instantaneous — the buyer needs minutes to pay. Since §8 just established that you must not hold a database lock for minutes, the claim is split into two phases.

![The reservation lifecycle: available, then held, then confirmed, with expiry, release, and cancel paths](assets/scarce-resource-reservation-hld/02-reservation-lifecycle.svg)

A unit moves through four transitions:

1. **Hold** moves it from *available* to *held*. The conditional update from §8 sets the holder and an expiry time, `expires_at = now + TTL`. This hold is soft state — a lease — so if it is lost the buyer simply holds again.
2. **Confirm** moves it from *held* to *confirmed*. After payment, a durable write flips the unit to confirmed. Only the holder can confirm it, and only once.
3. **Expire or release** moves it back from *held* to *available*. Either the expiry time passes and a background sweeper reclaims it, or the buyer abandons the cart. This step has to be idempotent and safe against a simultaneous confirm, which §14.3 examines closely.
4. **Cancel or refund** moves it from *confirmed* back to *available*, returning the unit through the saga's compensation.

The reason to use a lease rather than a lock is that a lease is **self-healing and non-blocking**. It expires on its own, so a buyer whose browser crashes cannot tie up a seat forever, and it pins no database resource to a waiting human. The expiry time is the single most important tuning knob in the whole system: set it too long and abandoned holds starve real buyers (undersell); set it too short and you evict people in the middle of paying. This is the timeout-and-lease reliability pattern from the F10 foundation.

---

## 10. Putting It Together: The Baseline Architecture

With the data model, the safe claim, and the lease lifecycle in hand, the components fall into place.

![The baseline architecture: waiting room, reservation service, inventory source of truth, availability view, confirmation saga, and sweeper](assets/scarce-resource-reservation-hld/04-architecture.svg)

```text
READ path (eventually consistent):
  client -> gateway -> Availability Service -> Availability View (derived, cached)
            the Availability View is fed from the ledger by CDC or a read replica

CLAIM path (strong and durable):
  client -> [Waiting Room] -> gateway -> Reservation Service
         -> conditional update on the Inventory Store (the source of truth)
         -> set the lease in the Hold/Lease Store (a Redis TTL key; soft state)

CONFIRM path (a saga):
  Reservation Service -> Checkout Orchestrator
         -> Payment (external, idempotent) -> Fulfillment (issue the ticket)
         -> mark CONFIRMED in the ledger

RECLAIM:
  Sweeper / timing wheel -> expire stale holds -> the unit returns to available (idempotently)
```

A few design decisions are doing the real work here. The **reservation service is the single writer of inventory**: nothing else changes a unit's state, which is what keeps the never-oversell invariant in one place (§16 returns to this as a team boundary). The **inventory store is the strong, durable source of truth, while the availability view is a cacheable projection** that gets re-checked at claim time, so reads scale cheaply without endangering correctness. A **waiting room sits in front during spikes**, admitting buyers at a controlled rate so a herd arrives as a manageable stream rather than a wall (§11). And **confirmation is its own orchestration**, so the payment and fulfillment steps can evolve behind a narrow contract without touching the claim.

### 10.1 Showing Seats Filling Up in Real Time

One refinement, and a favourite interview deep-dive, is making the seat map update live. When many people stare at the same map, you want a seat to grey out the instant someone grabs it, so buyers stop building carts around seats that are already gone.

![Pushing seat-status changes to every viewer with SSE or WebSocket](assets/scarce-resource-reservation-hld/08-realtime-seatmap-sse.svg)

The mechanism is a publish-and-subscribe fan-out. When a buyer selects a seat — a short soft hold — the booking service publishes that change to a per-event channel (Redis publish/subscribe, or a message bus). Every viewer keeps a long-lived connection to that channel and receives the update, so their map repaints. The connection is usually **Server-Sent Events**, which is a simple, cheap, one-way stream from server to client that reconnects on its own; you reach for a **WebSocket** only if you genuinely need two-way communication. Because a hot on-sale has an enormous number of simultaneous viewers, this is really the real-time fan-out problem from bucket B2 and foundation F4, so you shard the connections by event and drop slow consumers.

The point to keep straight is that **this live map is a display convenience, not a correctness mechanism.** It is a derived projection, so two people can still both see a green seat and race for it — and the conditional update from §8 decides who actually gets it, not the push notification. You never let overselling depend on the real-time update; it exists to cut wasted clicks and load. (The brief "being selected" state can itself be a very short soft hold, so two people do not both build a cart on the same seat, but it still expires and is not the durable confirmation.)

---

## 11. The Bottleneck Under Load, and How to Relieve It

The architecture is sound, but under a real on-sale it strains in exactly one place. The bottleneck is always the same: a popular resource concentrates writes onto a single row or partition. There is no one "correct lock" to reach for; you choose by the shape of the contention, and real systems layer several of these together.

![Choosing the claim mechanism by the contention profile](assets/scarce-resource-reservation-hld/05-contention-playbook.svg)

| Mechanism | When to use it | How it works | What it costs |
| --- | --- | --- | --- |
| **Optimistic conditional update** | moderate contention on distinguishable units | run the update, check the row count, retry on zero | retries pile up if it gets very hot, though no locks are held |
| **Lease instead of a lock** | long human think-time | a short-lived hold that a sweeper reclaims | you must tune the expiry; a lagging sweeper leaves stale holds |
| **Serialize through one writer** | a single very hot counter | a Redis Lua decrement or a per-key queue, processed in order | one key has a throughput ceiling, so you also split the counter |
| **Waiting room in front** | an extreme on-sale spike | admit buyers at a controlled rate at the edge, in fair order | it adds a wait, and it must be fair rather than random |

Two failure patterns are worth naming aloud. A pessimistic `SELECT ... FOR UPDATE` is correct but it holds a lock, so it caps throughput and cannot span think-time — prefer a lease. And naive optimistic retrying actually collapses under extreme contention, because a million clients all retrying the same row amplify the load rather than relieving it; the answer is to put a waiting room in front and to serialize or split the hot key.

To make the two shapes concrete: a hot *event* of assigned seats spreads across many seat rows but still colocates on one partition, so you sub-partition the sections and gate with a waiting room. A hot *fungible* SKU is a single counter, so you split it (turning 100 units into ten buckets of ten, routing buyers by a hash, summing the buckets for display, and borrowing from a sibling bucket when one empties) and serialize the writer.

### 11.1 The Flash-Sale Pipeline: Shedding Load in Layers

For a pure flash sale — interchangeable units and an extreme herd — the established approach is to stack cheap rejections so that only about as many writes as there are units ever reach the durable store. Each layer turns away traffic earlier and more cheaply than the next.

![The layered flash-sale write pipeline](assets/scarce-resource-reservation-hld/09-flash-sale-pipeline.svg)

1. A **static product page on a CDN** absorbs the read flood so it never reaches the origin.
2. A **waiting room**, backed by a Redis sorted set (a structure that keeps its members ordered by a numeric score — here, the join timestamp), admits buyers in controlled, fair batches rather than letting the fastest bots win.
3. A **token gate mints exactly as many tokens as there are units**. With no token, a buyer is told "sold out" instantly, without ever touching the database, which sheds the vast majority of the herd right here.
4. An **atomic Redis Lua decrement** performs the actual claim as one indivisible operation (`if stock > 0 then stock--`), so it cannot oversell and has no race window.
5. A **queue such as Kafka** receives the order event, decoupling the fast in-memory claim from the slower durable order write and flattening the spike so the database never sees the herd.
6. An **order worker** then creates the durable order asynchronously, carrying an idempotency key so a retry creates the order only once.
7. A **unique constraint in the database** is the final backstop, rejecting any duplicate that somehow slips through.

The mental shift is that you are building a funnel that sheds load, not a bigger database. The Redis counter is the fast source of truth on the hot path, while the SQL order is written behind the queue at a sustainable rate. For assigned seats rather than a fungible pool, you swap steps 3 and 4 for the per-seat conditional update and pair it with the real-time seat map from §10.1.

---

## 12. Confirming Across Services: The Saga and Idempotency

Holding is safe and scalable; confirming is where the difficulty moves, because confirmation reaches outside the system. It touches inventory, an external card charge, and fulfillment, and you cannot wrap a third-party payment API in a single database transaction. So you use a **saga**: a sequence of forward steps, each paired with a compensating undo step, where every step carries an idempotency key so that retries do nothing the second time.

![The confirmation saga, with compensations and idempotency keys](assets/scarce-resource-reservation-hld/06-confirm-saga-idempotency.svg)

```text
FORWARD:   S1 Reserve (hold -> pending) -> S2 Charge card -> S3 Issue ticket -> S4 Mark CONFIRMED
COMPENSATE (on failure, in reverse):       C2 Refund / void  <-  C1 Release hold
idempotency_key = hash(order_id, step)  -> a replayed step that already ran does nothing
```

The case to design for is a crash between charging the card (S2) and confirming the booking (S4): money is taken but no ticket exists. You make this survivable by committing the fact that you charged in the same database transaction as the charge record — a **transactional outbox**, meaning the "I charged" event is written atomically alongside the state change so the two cannot diverge. A recovery worker then resumes from the last committed step, and idempotency makes that resume safe, because re-charging does nothing. A "charged but not yet issued" state is therefore something a background job can reconcile — by issuing the ticket or refunding — rather than a corruption you have to pray never happens. This is the reliability discipline from F10: design the partial-failure state so that a job can repair it.

This is also why **"exactly once" is an effect you engineer, not a delivery guarantee you assume.** At-least-once delivery, plus idempotent steps, plus reconciliation, together produce the *effect* of exactly once. Anyone promising exactly-once delivery has misunderstood the problem.

A related choice is **reserve-then-pay versus pay-then-reserve**. Most systems reserve first and pay second, so a failed payment simply releases a cheap hold. Paying first risks charging for something you then cannot allocate, forcing a refund. Reserve-then-pay, with a short lease and a waiting room, is the standard shape.

---

## 13. What Consistency Each Part Needs

Confirmation completes the happy path. Before covering failures, it helps to state, per component, how strong the consistency has to be and how each part behaves when something breaks.

| Component | What it holds | Consistency | What it does on failure |
| --- | --- | --- | --- |
| **Inventory ledger** | each unit's authoritative state | strong and durable; the claim is atomic | fails closed — refuses the claim rather than risk an oversell |
| **Bookings** | confirmed reservations | strong and durable | reconciled from the saga log and outbox |
| Holds / leases | short-lived claims | soft, self-expiring | safe to lose — the buyer re-holds; never the record of a confirmed sale |
| Availability view | seat map, "N left", calendar | eventually consistent | fails open — serves slightly stale data, re-checked at claim |
| Waiting room | admission tokens | best-effort, roughly fair | fails open — widen or narrow the admission rate |

The summary is that **the display fails open and the claim fails closed.** Showing "2 left" when the true count is zero is acceptable; confirming a unit that is not there is not. Every read may be stale and every soft-state store may be lost, because all of the correctness lives in the ledger's atomic guard.

---

## 14. What Goes Wrong, and How to Recover

Each of these is a real production failure with a concrete recovery, not a hypothetical.

**Overselling — the failure that matters most.** It comes from a non-atomic claim (the §0 trap), from trusting a cache as if it were the truth, or from counter shards disagreeing after a split-brain. You prevent it with the atomic conditional update on the ledger, a unique constraint as a backstop, and reconciliation of the shard sums. When genuinely in doubt, refuse: overselling is a real-money incident, while underselling a single seat is not.

**Underselling through phantom holds.** Holds that never confirm and never expire — because the sweeper is down, the lease store was lost, or the expiry was set too long for the no-show rate — quietly lock up inventory. The defence is that the expiry time is a hard backstop: even if the sweeper lags, the condition `expires_at <= now()` already makes the hold non-confirmable. You back that with an idempotent sweeper and a periodic reconciliation job that compares held-but-unconfirmed units against actual bookings.

**The expiry-versus-confirm race.** This one is subtle and easy to miss.

![The expiry-versus-confirm race, and the guarded conditional updates that resolve it](assets/scarce-resource-reservation-hld/07-expiry-confirm-race.svg)

Right around the expiry instant, the sweeper may try to release a hold at the exact moment the holder tries to confirm it. Unguarded, that either oversells (the unit is released and confirmed) or charges someone for a unit that was just released. The fix is one guarded conditional update per writer, both targeting the same row so the database serializes them. The confirm writes only `WHERE holder = A AND state = 'held' AND expires_at > now()`, and the expiry writes only `WHERE state = 'held' AND expires_at <= now()`. Whichever runs first wins; the other changes zero rows and backs off. Crucially, `now()` is the database's clock, not the sweeper's wall clock, and for a hold that lives in a separate store such as Redis you add a **fencing token** — a number that increases with every new lease, so the ledger can reject a write that carries a stale, smaller token (foundation F16).

**Double-confirming or double-charging.** This happens when a buyer retries a confirm or the saga re-runs. Idempotency keys on the confirm and the charge solve it, with the confirm additionally guarded by `WHERE state = 'held' AND holder = X`, so the second attempt returns the same booking and charges once. It helps to separate two cases that look alike: the *same* user double-submitting (a network retry or a double-click) is solved by an idempotency key, often the `reservation_id` minted up front and echoed back by the client and stored under a unique index; whereas *different* users racing for the last unit is solved by the atomic claim in §8. Conflating the two is a common mistake.

**The lease store is wiped.** Because holds are soft state, losing them only means active buyers re-acquire their holds. The ledger remains the truth for confirmed units, so nothing is handed to two people. The rule that makes this safe is that a volatile store is never the only record of a confirmed sale.

**Payment captured but the confirm write failed.** The saga log and outbox make "charged but not issued" a reconcilable state, and a recovery worker resumes by issuing the ticket or compensates by refunding; idempotency makes the resume safe (§12).

**A thundering herd overwhelms the on-sale.** The waiting room admits buyers at a controlled, fair rate; you serialize or split the hot key, degrade browsing to cached and stale data, and shed load before it reaches the ledger. You never let the herd retry-storm the contended row directly.

---

## 15. How the System Grows: A Migration Path

A staff-level answer can describe how this evolves from a small launch to on-sale scale without downtime — the migration story the rubric calls staff signal S1. Each step changes performance, never correctness.

1. **A single database with `SELECT ... FOR UPDATE` per unit, where the hold is the transaction.** Correct and simple; it cannot span checkout and dies under contention, but it is fine at small scale.
2. **Lease columns (`holder`, `expires_at`) plus a conditional update and a sweeper.** This replaces the long lock with a soft lease and decouples human think-time from database locks. It is the key unlock.
3. **A Redis hot path for holds, plus a cached availability view fed from the ledger.** This speeds up the claim and offloads browsing, while the database stays the source of truth for confirmed units.
4. **Sharding inventory by resource, and splitting the counter for fungible SKUs.** This spreads the hot partition and the hot row.
5. **A waiting room with admission control.** This handles on-sale spikes, with fair ordering, bot defence, and per-user hold caps.
6. **The confirmation saga, with an outbox and idempotency,** as confirming grows to span payment and fulfillment.
7. **A globally strong store (Spanner, CockroachDB, or DynamoDB conditional writes) for multi-region.** Pin each resource to a home region so the hot-path claim avoids cross-region coordination, and let only the rare cross-region booking pay that latency.

What makes every step safe is that the invariant lives in one atomic guard on a single source of truth, while holds and views are disposable.

---

## 16. The Hard Tradeoffs

### 16.1 What It Costs

| Where the cost is | What drives it | The takeaway |
| --- | --- | --- |
| **Contended-write throughput** | claim QPS on hot units | the real expense; reduced by serializing or splitting the hot key and by the waiting room |
| **Browsing** | read QPS | cheap, served by caches and read replicas; staleness is acceptable |
| **Lease store** | peak *concurrent* holds | sized to concurrency rather than total demand, so it stays small |
| **Saga and payment** | confirm volume | the external charge dominates the per-confirm cost |
| **Reconciliation and sweeper** | held-but-unconfirmed volume | a steady background cost that protects against leaks |

The economic point is that you spend on arbitrating a tiny contended resource, not on storage. A waiting room is far cheaper than letting a herd pound the database, and splitting the counter trades a little display-accuracy complexity for a large gain in write throughput.

### 16.2 How to Split It Across Teams

| Service | What it owns | Its contract |
| --- | --- | --- |
| **Reservation Service** | the inventory ledger and the atomic claim | `hold()`, `confirm()`, `release()` |
| **Availability Service** | browsing and the seat map (read views) | `availability(resource) -> view` |
| **Checkout Orchestrator** | the confirmation saga | drives reserve, pay, issue, confirm |
| **Payment** | charging, idempotently | `charge(idempotency_key) -> receipt` |
| **Waiting Room / Edge** | admission control and fairness | `admit(user) -> token` |

The boundary that matters most is that **the atomic claim lives in exactly one service.** If two services can write inventory state, the invariant fractures and you will eventually oversell. Everything else — search, payment, fulfillment, admission — is a collaborator behind a narrow contract.

### 16.3 What to Leave Out

To restate the cuts from §1 with their reasons: no payment processor (that is bucket B7 or a provider), no listing search or ranking (buckets B1 and B5 — Airbnb pulls in search, but this bucket owns only the claim), no general lock manager (bucket B11, foundation F16), no UI, and no global serializability across unrelated resources. Being able to name those seams — discovery goes to search, charging goes to payment, coordination goes to a lock service — is itself the signal of a senior answer.

### 16.4 When Overselling Is Deliberate

Airlines and hotels overbook on purpose. They model no-show rates, sell slightly more than capacity, and compensate ("bump") the unlucky few when everyone actually shows up. For them the invariant is not "exactly capacity" but "capacity plus a policy margin," backed by a compensation budget. Recognising that "never oversell" is sometimes a business dial rather than an absolute — and knowing where the compensation cost sits — is what separates a considered answer from a rote one.

---

## 17. The Ideas Worth Remembering

1. **A claim is one conditional update, and you trust the row count.** Never read, then decide, then write (§0, §8).
2. **Hold, then confirm.** A short self-expiring lease covers human think-time, and a separate durable write makes it permanent. A lease heals itself; a lock strands inventory (§9).
3. **Specific versus interchangeable units is the central fork.** One row per unit with a conditional update, or a counter you decrement with a floor; the counter is the hot row you split or serialize (§7).
4. **The display fails open; the claim fails closed.** A stale "N left" is fine, but a committed oversell is an incident (§13).
5. **Inventory has exactly one writer.** The whole invariant rests on a single atomic guard over a single source of truth (§16).
6. **Confirmation is a workflow, not a transaction.** Forward steps, compensations, idempotency, and reconciliation together give the effect of exactly once (§12).
7. **Calm the herd before it reaches the row.** A waiting room plus serializing or splitting the hot key; naive optimistic retrying collapses under a real rush (§11).
8. **Holds are disposable; confirmed bookings are sacred.** A volatile store must never be the only record of a sale (§6, §14).
9. **The expiry-versus-confirm race is resolved by guarded conditional updates on one row,** with the time taken from the database clock, or a fencing token across stores (§14).
10. **"Never oversell" can be a deliberate dial.** Overbooking with compensation is a real business choice (§16.4).
11. **The live seat map is a derived view, not the truth.** Push selections over SSE or WebSocket to cut wasted clicks, but the atomic claim still decides who gets the seat (§10.1).
12. **A flash sale is a load-shedding funnel:** CDN, waiting room, token gate, Redis decrement, queue, database — each layer turning away traffic earlier than the last (§11.1).

---

## 18. Interview Prompts This Bucket Answers

- **Design Ticketmaster** (the classic): assigned seats, an extreme on-sale herd, a waiting room, and hold-then-confirm (§9–§11).
- **Design a flash sale or limited drop** (a PS5 restock, a sneaker release): a fungible counter, a single hot row, serializing and splitting, and very short holds (§7, §11).
- **Design Airbnb or hotel booking**: date-range room-nights, an all-or-nothing multi-night claim, an overbooking policy, combined with listing search from bucket B1 (§7, §16.4).
- **Design airline seat booking**: assigned seats, deliberate overbooking, and multi-leg bookings that must succeed across segments (§7, §16.4).
- **Design OpenTable, appointment, parking, EV-charging, or GPU-quota reservation**: time-slot resources running the same hold-then-confirm machinery (§9).

These are all the same bucket. The knobs that vary are whether units are specific or interchangeable, the contention profile, the hold length, the overbooking policy, whether claims are single or multi-unit, and whether it is single-region or global. The core — an atomic claim, a lease lifecycle, and a confirmation saga — does not change.

---

## 19. Questions to Practice On

- Two buyers click "book seat 14C" in the same millisecond. Trace the exact mechanism that lets only one win. What does a changed-row count of zero mean, and why is there no prior `SELECT`?
- Why can you not hold a database lock across a ten-minute checkout? What replaces it, and what is the one tuning knob?
- For specific units and for interchangeable units, write the claim SQL for each. Where is the bottleneck in each, and how do you scale it?
- A flash sale has 100 units in one counter row. Show the hot-row bottleneck and three ways to scale the write. What does a buyer see when a counter shard empties?
- The sweeper fires at the same instant the holder confirms. Draw the race and the two guarded writes that resolve it. Whose clock decides the expiry?
- A million buyers arrive at 10:00:00 for a thousand tickets. Walk the path that keeps the ledger alive. Why does naive optimistic retrying collapse, and what do you put in front of it?
- Payment is captured but the confirm write crashes. What does the buyer see, and how does the system reconcile without double-charging or overselling?
- A three-night stay needs January 3rd, 4th, and 5th all free. How do you claim all three atomically, and what happens if the 4th is taken mid-claim?
- The Redis lease store is flushed. What is lost, and is it safe? Now answer the same for the confirmed-bookings store, and explain why the answer is different.
- When is overselling the correct behaviour? Model the policy and the compensation budget.
- At ten times the on-sale traffic, what breaks first: the contended write, the lease store, or the waiting room? Defend your answer.
- Many people watch one seat map. How do you grey out a seat the instant someone selects it, and why must overselling still not depend on that push?
- A flash sale has a thousand units and a million buyers. Draw the funnel that keeps the database alive and show where roughly 999,000 requests are turned away. Why enqueue the order rather than writing it synchronously?

---

## 20. References and Further Reading

- **Foundations this bucket builds on.**
  - **F2, key and index design** — [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md) and [Access Patterns and Keys](../03-data-modeling/01-access-patterns-and-keys.md): the inventory key shape, composite keys, hot partitions, and idempotency-key design.
  - **F7, consistency and transactions** — [Concurrency Control](../06-consistency/02-concurrency-control.md), [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md), and [Distributed Transactions](../06-consistency/03-distributed-transactions.md): the atomic claim, isolation levels, and saga versus two-phase commit.
  - **F10, reliability patterns** — [Failure Modes and Repair Playbook](../08-async/03-derived-data-failure-modes.md), [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md), and [Multi-Region Design and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): leases, retries, reconciliation, and failing closed.
  - **F16, consensus, leases, and fencing** — [Consensus, Leases, Fencing](../06-consistency/05-consensus-leases-and-fencing.md): fencing a hold that lives outside the ledger.
- **Sibling buckets.** [B7, Money and Ledger](../12-curriculum/03-prompt-index.md) reserves money rather than units with the same idempotency and double-entry instincts (defined, note pending); [B1, Read-Heavy Feeds](02-read-heavy-feeds.md) is Airbnb's listing-search half; [B3, Ride Matching](04-ride-matching.md) has an "offer race" — two drivers offered one rider — that is the same one-resource-many-claimants claim; [B11, Distributed Rate Limiter](01-distributed-rate-limiter.md) reuses leases and fencing.
- **Substrate.** [Redis as a Distributed System](../04-storage/05-redis-as-a-distributed-system.md): the Lua decrement for the serialized counter and the TTL leases.
- **Industry practice.** Ticketmaster's "Smart Queue" virtual waiting room; Cloudflare Waiting Room; Shopify's flash-sale and throttle write-ups; the airline revenue-management literature on overbooking; and published double-booking case studies.
- **Interview write-ups this note was checked against.** Hello Interview's "Design Ticketmaster" and its "Dealing with Contention" pattern (a status field with a TTL and a sweeper, a virtual queue, and a real-time seat map); ByteByteGo's "Hotel Reservation System" (an idempotency key equal to the reservation id, a "total reserved is at most inventory" check with optimistic version locking, and a saga); and the flash-sale or seckill pattern (CDN, waiting room, token gate, Redis Lua decrement, queue, and a database unique constraint). This note goes a step deeper than the typical write-up on three points: the specific-versus-interchangeable fork (§7), the expiry-versus-confirm race (§14), and treating exactly-once as an engineered effect (§12).

---

*Curriculum coverage: this note works the thirteen writing beats from the ADR — the trap, the dominant invariant, the recognition signal, access patterns, source of truth, derived views, key design, baseline architecture, the scaling bottleneck, failure modes, staff tradeoffs, canonical prompts, and drill questions — and the five staff signals: migration (§15), cost (§16.1), team boundaries (§16.2), what not to build (§1 and §16.3), and the clarifying-question checklist (§2).*
