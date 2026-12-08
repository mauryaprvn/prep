# Ticket and Inventory Reservation (Ticketmaster, Airbnb)

## Understanding the problem

Stagefern sells tickets for theatres and stadiums. Two events drive the design throughout this note. In theatre show `e7` (merchant `m9`), Cara and Dan both try to buy seat `14C` for `$30.00` at the same instant; only one buyer can get the seat, yet the winner still needs several minutes to enter payment details without losing it. In stadium show `e42`, 60,000 tickets (54,000 numbered seats and 6,000 standing tickets) go on sale at 10:00 while 1,000,000 buyers wait.

![Buyers enter an event sale, pass fair admission, temporarily hold a seat or standing ticket, authorize and collect payment, and receive a valid ticket; unpaid holds and failed payments return inventory to the available pool.](assets/scarce-resource-reservation/00-overview.svg)

> [!NOTE]
> Use this design whenever a fixed pool of scarce items faces concurrent demand and buyers need time to complete payment. The system must enforce exclusive ownership before collecting money and return abandoned claims automatically.

---

## 1. Requirements and scope

### Functional requirements

- Display seat availability for numbered venues and remaining ticket counts for general-admission standing areas.
- Let buyers claim specific seats, request the best adjacent seats in a price tier, or claim a quantity of identical standing tickets.
- Reserve claimed tickets temporarily for 10 minutes while the buyer completes payment, and return them automatically if the buyer leaves or cancels.
- Enforce all-or-nothing multi-ticket orders (every requested seat or none) and enforce a per-buyer ticket limit for each event.
- Support cancellations, seat exchanges, ticket transfers, and waitlists for returned tickets when event rules allow them.
- Run a fair waiting room for high-demand on-sales so everyone who arrives before the sale starts has an equal chance to shop.

### Non-functional requirements

| Requirement | Target or guarantee (assumptions marked) |
| --- | --- |
| Exclusivity and accounting | Every numbered seat belongs to at most one active hold or paid order. For identical standing tickets, claimed units never exceed the configured sales limit and always equal the sum of active holds and paid orders. |
| Payment safety | Money is collected only after the tickets are committed as sold to that booking. Once a booking is cancelled, a late payment can only be cancelled or refunded. |
| Bounded abandonment | No ticket remains unavailable indefinitely: every hold has an explicit deadline, and every in-flight payment has a completion deadline. |
| Hold latency | Under 300 ms at p99 for an admitted buyer's hold request, measured at the booking entry point at design peak (assumed target). Payment authorization is measured separately because card networks add seconds. |
| Availability | If the authoritative booking record is unavailable, reject new holds and sales rather than risking double bookings. Buyers can still view the most recently saved availability map. |
| Freshness | Displayed seat availability lags live state by at most 2 seconds; expired holds return to sale within 5 seconds (assumed targets). |
| Fairness | Everyone who joins a scheduled on-sale waiting room before start time receives a uniform random position; arrivals after start time queue behind them in arrival order. |
| Durability and recovery | Losing a geographic region loses zero confirmed sales or submitted payment requests, though holds created moments before failure may be lost. Sales resume within 1 minute (assumed target). |

Ticketmaster's November 2022 on-sale for Taylor Swift's Eras Tour illustrates peak scale: the platform received [3.5 billion requests](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/) (four times its prior peak) and sold more than 2 million tickets in one day. Ticketmaster paused and delayed sales to protect core booking capacity, and errors during presale-code verification caused some buyers to lose seats they had already selected.

### Out of scope

| Responsibility | Why it belongs elsewhere |
| --- | --- |
| Card processing, refunds, disputes, and settlement | Card networks, PCI scope, and double-entry accounting are owned by the payment provider, Fernpay, covered in [Payments and Ledgers](14-payments-and-ledgers.md). Stagefern only coordinates booking state around payment calls. |
| Event discovery and search indexing | Search indexes tolerate seconds or minutes of staleness and optimize text, date, and location filtering. Reservation claims never trust search results. |
| Dynamic pricing and fee calculation | Pricing rules change frequently; a hold freezes the total price shown to the buyer so later price updates cannot alter an active checkout. |
| Bot-detection and fraud-scoring models | Threat models change weekly and span login, device telemetry, and network reputation. Stagefern consumes risk decisions from Trust and Safety before a buyer enters a sale. |

### Clarifying questions

Ask three or four product questions that materially change the architecture before committing to a design:

| Question | What the answer changes |
| --- | --- |
| Does the buyer receive a specific item (seat `14C`) or any identical unit (standing ticket, shoe SKU)? | Specific items require per-item ownership tracking; identical units can share a bounded counter, while multi-night stays and arbitrary time intervals need range accounting. |
| Can one order span multiple items, multiple dates, or different external providers? | Items owned together can commit atomically; items across separate owners require multi-step coordination. |
| Is demand steady, or do crowds arrive at one scheduled second? | Steady traffic needs only direct booking; flash crowds require paced admission ahead of the booking path. |
| Must the sale be first-come, first-served, or is an asynchronous lottery acceptable? | A lottery removes the live stampede and live seat selection entirely. |
| When does the hold start (selecting a seat vs clicking Pay) and how long does it last? | Hold timing and duration set how much inventory is tied up by buyers who abandon checkout. |
| Can we authorize card funds first and collect them later, or does payment debit immediately? | Manual capture lets late approvals be voided before money moves; immediate debit requires refunds and explicit policy for late confirmations. |
| Is controlled overbooking allowed, and can external partners sell the same inventory? | Overbooking raises the sales ceiling above physical capacity (never for safety limits or assigned seats); external channels introduce late bookings that arrive after the sale happened. |
| What data may be lost if a region fails? | Determines which operations must wait for cross-region durability before acknowledging the caller. |

This note commits to the Stagefern ticket model first: buyers claim specific seats or standing tickets, holds start on selection for 10 minutes, tickets are never overbooked, Fernpay supports two-step authorization and capture, and a regional failure must lose zero confirmed sales or payment requests. Later sections extend the same core rules to flash-sale counters, hotel date ranges, continuous meeting-room intervals, multi-provider trips, overbooking, and partner channels.

---

## 2. Back-of-the-envelope sizing

Derive the traffic and data rates directly from the workload before picking storage engines or cluster layouts. All conversion rates and retry multipliers below are explicit assumptions you can swap for production measurements.

### Stadium on-sale demand (`e42`)

```text
Tickets on sale    60,000 = 54,000 numbered seats + 6,000 standing tickets
Waiting at 10:00   1,000,000 buyers
Order size         3 tickets/order (Ticketmaster Eras Tour average) -> 20,000 orders
Max buyer success  20,000 / 1,000,000 = 2% of waiting buyers can purchase
```

Ticketmaster reported that verified buyers purchased [about 3 tickets each](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/).

Compare an uncontrolled rush against paced admission:

```text
Uncontrolled rush (first minute):
  Claim attempts   1,000,000 buyers × 3 tries / 60 s       = 50,000 claims/s (99%+ fail)
  Seat map payload 54,000 seats × 2 bits/seat              = 13.5 KB raw bitmap
  Map reloads      1,000,000 buyers / every 5 s            = 200,000 req/s (21.6 Gb/s)

Paced admission (assume 60% of admitted shoppers place a hold, 75% of holds pay -> 45% buy):
  Shoppers needed  20,000 orders / 0.45                    = 44,444 shoppers
  Admit at 20/s    44,444 / 20                             = 37 minutes of admissions
  Active shoppers  20/s × 300 s avg session (Little's Law) = 6,000 concurrent (cap 12,000)
  Claim rate       20/s × 3 tries                          = 60 claims/s
  Hold rate        20/s × 60%                              = 12 holds/s (36 tickets/s)
  Paid orders      20/s × 45%                              = 9 orders/s (27 tickets/s)
  Show-up rate     70% present when called -> call 20/0.70 ≈ 29 positions/s (~63,500 called)
```

Pacing collapses claim traffic on the booking core by almost three orders of magnitude (from 50,000/s to 60/s) while keeping 950,000 buyers who can never buy from hammering live availability.

Hold duration directly controls how long a sale stays open and how many seats sit idle in abandoned checkouts. A discrete-event simulation using the rates above (including a 30-second grace buffer past the buyer's visible countdown) shows the trade-off:

| Visible countdown | 99% sold after | 99.9% sold after | Peak tickets held by abandoners |
| --- | ---: | ---: | ---: |
| 5 minutes | 45 minutes | 53 minutes | 3,147 (5.2%) |
| 10 minutes | 55 minutes | 70 minutes | 5,913 (9.9%) |
| 15 minutes | 65 minutes | 94 minutes | 8,637 (14.4%) |

At 10 minutes, nearly 10% of the stadium sits in holds that will never convert, and the event sells out in roughly an hour, matching Ticketmaster's published [stadium on-sale duration](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/).

### Annual platform volume and multi-event peak

```text
Annual sales       120M tickets/yr (40M orders/yr), 150M tickets listed/yr
Annual average     120M / 31.5M s ≈ 4 tickets/s  -> average load is trivial; peaks govern capacity

Friday 10:00 peak  50 concurrent stadium-scale sales
Write ops/sale     ~60 claims + ~27 checkout transitions + ~13 releases ≈ 100 write tx/s
Platform peak      50 sales × 100 write tx/s = 5,000 write tx/s

Logical storage (2 years kept online):
  Seat records     150M/yr × 300 B × 2 yr =  90 GB
  Order records     40M/yr × 3 KB  × 2 yr = 240 GB
  Total logical                           = 330 GB
  With indexes, audit records, and update overhead (~2.5×) ≈ 825 GB–1 TB/copy (~5 TB across 5 copies)
```

Total storage fits easily on SSDs. Contention on hot items and scheduled on-sale spikes, not raw storage capacity, shape the architecture.

### Payment-outage inventory tie-up

At 9 checkouts/s × 3 tickets = 27 tickets/s, if the payment provider stalls for 15 minutes (900 s) while new buyers keep starting checkout, `27 × 900 = 24,300` tickets (41% of `e42`) become locked awaiting payment results. Admission pacing must therefore pause immediately whenever payment latency or error rates spike.

---

## 3. Minimal baseline and core booking flow

Start with the smallest working design for a single theatre event (`e7`, seat `14C`): five components with one relational database as the sole authority for seats, holds, bookings, and tickets.

![Minimal five-component baseline: Buyer Client calls API Gateway, which routes to a stateless Booking Service backed by a single primary SQL Booking DB and external payment provider Fernpay.](assets/scarce-resource-reservation/01-baseline.svg)

**(1) Authenticated request:** Cara's app sends `POST /v1/holds` for seat `14C` with an idempotency key (`pick-1`). The API Gateway verifies Cara's session and applies per-client rate limits.

**(2) Authoritative state transition:** The stateless Booking Service runs one short transaction against the primary Booking DB to lock seat `14C`, record hold `h7` with a 10-minute deadline, and commit.

**(3) External payment coordination:** When Cara clicks Pay, the Booking Service records `booking-h7` in the Booking DB first, then calls Fernpay (`p7`) to authorize and later collect `$30.00`.

**(4) Client response:** The Booking Service returns `201 Created` with `h7` and `expires_in: 600` (a relative duration so phone clock skew never breaks the countdown). For checkout, it returns `202 Accepted` with `booking-h7` while payment runs asynchronously, and the app polls `GET /v1/bookings/booking-h7` until the ticket is ready.

Keeping seats, holds, bookings, and tickets inside one service and one database avoids split-brain failures during checkout. If a separate Inventory Service and Order Service owned two databases, a crash between updating the seat and creating the booking could orphan a reserved seat with no booking to release it.

### Public API and idempotency contract

Cara's app claims a seat with a client-generated `Idempotency-Key` stored locally before the first attempt and reused on every retry ([Idempotency Tokens](../06-consistency/04-idempotency-tokens.md)):

```http
POST /v1/holds
Authorization: Bearer <Cara's session>
Idempotency-Key: pick-1

{"event": "e7", "seats": ["14C"]}
```

A successful claim returns `201 Created` with `{"hold": "h7", "expires_in": 600, "total": 3000, "currency": "USD"}`. A conflict returns `409 Conflict` listing the unavailable seats. Stagefern stores the deadline 30 seconds past `expires_in` so a checkout request clicked at `0:01` still has network headroom to arrive.

| Endpoint | Responsibility |
| --- | --- |
| `GET /v1/events/{id}/seats` | Return seat availability map |
| `POST /v1/holds` | Hold chosen `seats`, `best` adjacent seats (`{"quantity": 3, "price_level": "A"}`), or `pool` standing tickets |
| `DELETE /v1/holds/{hold_id}` | Release a buyer's own active hold early |
| `POST /v1/holds/{hold_id}/checkout` | Create `booking-{hold_id}` and initiate payment; returns `202 Accepted` |
| `GET /v1/bookings/{booking_id}` | Return booking status and issued tickets |
| `POST /v1/bookings/{booking_id}/cancel` | Cancel a booking and void tickets if event rules permit |

Four idempotency rules prevent duplicate holds and duplicate charges:

- **Scope keys tightly and hash the payload:** Scope `Idempotency-Key` to `(event_id, buyer_id, client_key)` and store a request hash. Reject reuse of `pick-1` with a different seat list.
- **Persist failed claims too:** Suppose Cara requests `14C`, receives `409 taken`, and closes the app. If the failure were not saved, a delayed network retry of `pick-1` arriving after `14C` freed up would silently create a hold Cara does not know about, taking `14C` off sale for 10 minutes. Retrying after a rejection requires a fresh key.
- **Derive `booking_id` from `hold_id`:** One hold maps to at most one booking (`h7` → `booking-h7`). Two concurrent checkout clicks both resolve to `booking-h7`, and Fernpay receives `checkout-h7` as the payment idempotency key and `booking-h7` as the order reference.
- **Never derive a payment key from `seat_id`:** If the key were `order-14C` and Cara's hold expired before Dan bought `14C`, Dan's payment request would collide with Cara's old attempt in Fernpay.

If Cara's app crashes and loses its local `pick-1` key before reading the response, a fresh request listing seats already held by Cara's active hold returns that existing hold instead of failing with `409`.

### Core reservation mechanism: conditional update over read-then-write

A naive booking service runs `SELECT state FROM seats WHERE seat_id = '14C'`, sees `available`, and then runs `UPDATE seats SET state = 'held'`. Under concurrent traffic, Cara and Dan both read `available` before either writes, both updates succeed, and both buyers are told they own `14C`.

![Left: Cara and Dan both SELECT seat 14C as available, then both UPDATE it to held, promising the same seat twice. Right: a single conditional UPDATE locks row 14C; Cara updates 1 row and gets h7 while Dan waits, re-evaluates the predicate against the committed row, and updates 0 rows.](assets/scarce-resource-reservation/02-one-seat-race.svg)

**(1) Read-then-write race:** Because the read does not lock row `14C`, both transactions pass the availability check before either write commits.

**(2) Atomic check-and-claim:** A single conditional update acquires PostgreSQL's row lock on `14C`, checks `state = 'available'` against the latest committed row version, and writes `h7` atomically:

```sql
UPDATE seats
   SET state = 'held', hold_id = 'h7', buyer_id = 'cara',
       hold_expires_at = now() + interval '10 minutes 30 seconds'
 WHERE event_id = 'e7' AND seat_id = '14C' AND state = 'available';
```

If Cara's statement locks `14C` first, Dan's statement blocks until Cara commits. Under PostgreSQL's default Read Committed isolation, Dan's `UPDATE` then re-evaluates its `WHERE` clause against Cara's newly committed row, sees `state = 'held'`, modifies 0 rows, and returns `409 taken`.

Why not keep the database transaction open for 10 minutes while Cara types her card number? Holding a row lock across human think time exhausts the database connection pool under a few thousand shoppers, and any client disconnect aborts the transaction. Saving a durable hold (`h7`) with a deadline commits in milliseconds and frees the connection immediately while preserving exclusive ownership.

### Baseline latency budget

For an admitted single-seat hold on a healthy single-region primary, typical latency stays well below the 300 ms p99 target:

| Step | Typical time |
| --- | ---: |
| TLS termination, auth verification, and rate limit | 10 ms |
| Booking DB statements (lock, checks, update, local commit) | 10 ms |
| Response serialization and network return | 5 ms |
| **Total** | **~25 ms** |

Set `lock_timeout = '100ms'` per statement plus an overall request deadline so lock contention fails fast instead of piling up worker threads.

This five-component baseline handles a single seat on a quiet show. Six real pressures force it to evolve: multi-seat orders and expiry races, payment timeouts and late webhooks, identical-unit pools and flash-sale hotspots, million-buyer on-sales and live seat maps, complex inventory shapes and post-booking flows, and regional failures. Each of the next six sections addresses one pressure and introduces only the mechanisms and tables it requires.

---

## 4. Multi-seat claims, holds, and expiry races

### Why single-seat updates break on multi-seat orders, buyer caps, and Redis holds

Four failures hit the baseline as soon as buyers request multiple seats or hold deadlines expire under load:

- **Partial holds and deadlocks:** If Dan wants `14C` and `14D` together, running two separate updates can grant only `14D` while Cara takes `14C`, stranding Dan short one seat. Locking seats in the order each buyer clicked causes lock cycles (`14C → 14D` vs `14D → 14C`): in a 5,000-run simulation, unsorted locking produced 29,032 deadlocks, whereas sorting locks by `seat_id` eliminated every one.
- **Stale reads before writes:** Reading seats outside a `FOR UPDATE` lock and updating later produced 65,003 overwrites and 45 double-sold seats in 5,000 simulation runs.
- **Per-buyer ticket cap races:** Suppose `e7` caps each buyer at 4 tickets. If Dan fires two concurrent 4-seat claims for disjoint seats (`14A–14D` and `15A–15D`), locking only the seat rows does not serialize them; both count 0 existing seats and grant 8. In a 10,000-run simulation with 4 concurrent claims per buyer, 8,919 runs exceeded the cap without a per-buyer lock, and 0 runs exceeded it with one.
- **Split-brain holds in Redis:** Storing temporary holds in Redis while saving confirmed orders in SQL splits the source of truth. Redis Cluster [can lose acknowledged writes on failover](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/#write-safety), letting two buyers enter checkout for the same seat, and crashes can leave Redis and SQL out of sync. In May 2026, Shopify published [its migration moving inventory reservations out of Redis into the same MySQL database](https://shopify.engineering/scaling-inventory-reservations) as its stock ledger for this exact reason.

### Atomic multi-seat claim, buyer lock, and global lock order

To claim multiple seats atomically while enforcing per-buyer limits, one transaction locks the buyer's coordination row first, then locks all requested seats in ascending `seat_id` order, checks every precondition against the locked rows, and either updates all seats or updates none.

![Cara locks 14C first and commits hold h7. Dan concurrently requests 14C and 14D in sorted seat_id order, blocks on 14C, observes it held once Cara commits, locks 14D, skips the update, saves result taken, and leaves 14D available.](assets/scarce-resource-reservation/03-multi-seat-claim.svg)

**(1) Cara claims `14C`:** Cara locks `14C`, confirms it is `available`, writes `h7`, and commits.

**(2) Sorted lock wait:** Dan's claim uses `ORDER BY seat_id FOR UPDATE`, so it blocks on `14C` before touching `14D`. Because every transaction acquires seat locks in the same deterministic order, two overlapping claims cannot form a deadlock cycle.

**(3) Atomic rejection:** Once Cara commits, Dan sees `14C` is `held`, skips the seat `UPDATE`, records `taken` in `hold_requests`, and commits. Seat `14D` remains `available`.

Here is Dan's full PostgreSQL (Read Committed) claim transaction:

```sql
BEGIN;
SET LOCAL lock_timeout = '100ms';

-- 1. Confirm sales are open; shared lock coordinates with operational event pauses
SELECT pg_advisory_xact_lock_shared(:event_lock);
SELECT state, max_per_buyer
  FROM events WHERE event_id = 'e7';                         -- must be 'on_sale'

-- 2. Serialize concurrent claims by the same buyer on this event
INSERT INTO event_buyers VALUES ('e7', 'dan') ON CONFLICT DO NOTHING;
SELECT 1 FROM event_buyers WHERE event_id = 'e7' AND buyer_id = 'dan' FOR UPDATE;

-- 3. Idempotency check: return prior result or reject payload hash mismatch
SELECT request_hash, result, hold_id FROM hold_requests
 WHERE event_id = 'e7' AND buyer_id = 'dan' AND client_key = 'pick-2';

-- 4. Count active seats (separate statement so Read Committed sees prior commit)
SELECT count(*) FROM seats
 WHERE event_id = 'e7' AND buyer_id = 'dan'
   AND (state = 'sold' OR (state = 'held' AND hold_expires_at > now()));

-- 5. Lock requested seats in deterministic order, then sample wall time once
SELECT seat_id, state, allocation, hold_expires_at FROM seats
 WHERE event_id = 'e7' AND seat_id IN ('14C', '14D')
 ORDER BY seat_id FOR UPDATE;
SELECT clock_timestamp();                                    -- app reads into :now

-- 6. Update ALL rows only if every seat exists, matches Dan's allocation, and is either
--    'available' or an expired 'held' row (hold_expires_at <= :now). Otherwise skip.
UPDATE seats
   SET state = 'held', hold_id = 'h8', buyer_id = 'dan',
       hold_expires_at = :now + interval '10 minutes 30 seconds', version = version + 1
 WHERE event_id = 'e7' AND seat_id IN ('14C', '14D');

-- 7. Record final outcome ('held' with seat_count, hold_expires_at, frozen total_cents, or 'taken')
INSERT INTO hold_requests ...;
COMMIT;
```

Four PostgreSQL and connection-handling mechanics make this transaction safe under concurrency:

- **Separate statement for buyer count:** Under Read Committed, each SQL statement obtains a fresh snapshot. Running the count in a separate statement *after* locking `event_buyers` guarantees Dan's second concurrent claim sees the rows committed by the first. Combining the lock and count into one statement could read a pre-lock snapshot.
- **Explicit `SELECT ... ORDER BY seat_id FOR UPDATE`:** A bare `UPDATE ... WHERE seat_id IN (...)` does not guarantee row lock acquisition order. Pre-locking with `ORDER BY` enforces a strict deterministic order (a seat's ID is immutable, so lock waits cannot reorder rows).
- **Single `clock_timestamp()` call after locking:** PostgreSQL's [`now()` returns transaction start time](https://www.postgresql.org/docs/18/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT), which predates any lock wait. Calling `clock_timestamp()` directly inside an `UPDATE` evaluates it per row, which could assign slightly different expiry timestamps to seats in the same hold. The Booking Service reads `SELECT clock_timestamp()` once into `:now` after locks are held and passes that single value into the `UPDATE`, giving every seat in `h8` the exact same post-wait deadline.
- **Transaction-scoped locks, connection pooling, and vacuuming:** Place PgBouncer in transaction-pooling mode in front of PostgreSQL (with bounded per-event concurrency semaphores in the Booking Service) so thousands of application requests multiplex onto a few hundred DB connections without exhausting `max_connections`. Using `SET LOCAL` and `pg_advisory_xact_lock_shared` (rather than session-scoped `SET` or `pg_advisory_lock`) guarantees PostgreSQL automatically releases settings and advisory locks at `COMMIT`/`ROLLBACK` before the pooled connection returns to another request. Because holds and expirations update `seats` repeatedly under PostgreSQL MVCC, configure aggressive per-table autovacuum and `fillfactor` (< 100%) on `seats` to keep dead tuples from bloating index scans during on-sales. If the TCP connection drops *during* `COMMIT`, the Booking Service queries `hold_requests` by `(event_id, buyer_id, client_key)`: if the row exists, the commit succeeded; if absent, it retries the same transaction with the same key, and `event_buyers` serializes it if the first attempt is still finishing.

> [!TIP]
> For "best available" requests ("3 adjacent seats in tier A"), never scan 54,000 rows on the primary DB per request and never route every shopper to the single #1 block. Query an in-memory read index of ranked contiguous free blocks and pick randomly from the top 50 candidate blocks. In a simulation of 60 rows × 30 seats with a 1-second-old seat map at 12 claims/s, targeting the #1 block caused 91% claim conflicts, whereas randomizing across the top 50 cut conflicts to 23%, with up to 5 internal retries under the same `Idempotency-Key` and `FOR UPDATE SKIP LOCKED` (rolling back if fewer than 3 rows lock). Single-seat gap rules are a soft selection filter, not a lock requirement.

To keep every transaction deadlock-free, every code path acquires locks in one fixed order, skipping tables it does not touch. For the claim tables introduced so far, that order is:

1. Event advisory lock (`event_lock`)
2. `event_buyers` row
3. `seats` rows in ascending `seat_id` order

Later sections slot newly added tables into fixed positions of this order so no two transactions ever invert it.

### Hold expiry, grace periods, and where holds live

A hold becomes logically expired the instant `hold_expires_at <= clock` on the database server, even before any background job touches the row. Seat `14C` returns to circulation through two paths:

- **Lazy takeover on new claims:** Step 6 of the claim transaction treats a `held` row with `hold_expires_at <= :now` as free and overwrites `hold_id` with `h8`. A lagging expiry worker therefore never blocks new seat claims.
- **Background expiry worker:** Every second, a worker fetches expired rows per event in batches of 500 under `pg_advisory_xact_lock_shared(:event_lock)` so availability updates propagate within 5 seconds:

```sql
WITH due AS (
  SELECT event_id, seat_id FROM seats
   WHERE event_id = 'e7' AND state = 'held' AND hold_expires_at <= now()
   ORDER BY hold_expires_at
   LIMIT 500
   FOR UPDATE SKIP LOCKED
)
UPDATE seats s
   SET state = 'available', hold_id = NULL, buyer_id = NULL,
       hold_expires_at = NULL, version = version + 1
  FROM due
 WHERE s.event_id = due.event_id AND s.seat_id = due.seat_id;
```

The worker uses `now()` rather than `clock_timestamp()` because PostgreSQL [cannot push volatile `clock_timestamp()` into an index scan](https://www.postgresql.org/docs/18/xfunc-volatility.html). With `now()`, PostgreSQL performs an index range scan on a tiny partial index (`seats_to_expire`), and if waiting for the event lock makes `now()` slightly behind real time, the worker releases a seat one second later rather than one second early. `FOR UPDATE SKIP LOCKED` ensures expiry workers never block active claims.

> [!IMPORTANT]
> The row lock and `hold_id` enforce exclusivity; the database clock only decides when a hold expires. Clock drift after a failover can shorten or lengthen a hold slightly, but it cannot sell a seat twice.

| Where holds live | Behavior if cache fails over | Verdict |
| --- | --- | --- |
| Booking DB rows (this design) | No cache in the write path; holds and orders commit together | Single source of truth; preferred |
| Redis holds + SQL sales | Two buyers can start payment; SQL stops the second sale, forcing cancellation or refund | Safe only if SQL checks seats before capture; adds dual-store drift |
| Redis only | Lost lock causes silent double sales | Never use for scarce inventory |

Choose hold start timing to fit cart behavior: start holds on seat selection for assigned tickets, or at checkout start for high-abandonment retail carts (Shopify [reserves stock at payment start](https://shopify.engineering/scaling-inventory-reservations)). When embedding hosted checkout pages, match expiry ceilings: Stripe Checkout enforces a [30-minute minimum session expiry](https://docs.stripe.com/payments/checkout/managing-limited-inventory), so expire the hosted session explicitly when a 10-minute hold ends.

### Authoritative schema and key design: events, seats, and hold requests

All four tables below reside on the event's single PostgreSQL database so every claim, buyer-cap check, and idempotency record commits in one local ACID transaction.

![Authoritative PostgreSQL tables for event e7: event_buyers locked first to serialize buyer caps, seats showing 14C before and after hold h7 alongside partial indexes, and hold_requests storing both held and taken outcomes.](assets/scarce-resource-reservation/05-seat-storage-layout.svg)

**(1) Per-buyer serialization:** Locking `('e7', 'cara')` in `event_buyers` before counting `seats` prevents parallel requests from the same account from bypassing `max_per_buyer`.

**(2) Matching hold reference:** `hold_requests` records `('e7', 'cara', 'pick-1') -> held, h7, seat_count=1` and `('e7', 'dan', 'pick-2') -> taken, NULL` in the same transaction that mutates `seats`.

```sql
CREATE TABLE events (
  event_id      text PRIMARY KEY,
  state         text NOT NULL CHECK (state IN ('scheduled', 'on_sale', 'paused', 'cancelled')),
  max_per_buyer int NOT NULL
);

CREATE TABLE seats (
  event_id        text   NOT NULL,
  seat_id         text   NOT NULL,            -- '14C'
  price_level     text   NOT NULL,
  allocation      text   NOT NULL,            -- 'public', presale group, or partner
  state           text   NOT NULL CHECK (state IN ('available', 'held', 'sold', 'blocked')),
  hold_id         text,                       -- 'h7'
  buyer_id        text,
  hold_expires_at timestamptz,
  version         bigint NOT NULL DEFAULT 0,  -- monotonic per seat for derived read views
  PRIMARY KEY (event_id, seat_id),
  CHECK ((state IN ('available', 'blocked')) = (hold_id IS NULL)),
  CHECK ((state = 'held') = (hold_expires_at IS NOT NULL))
);
CREATE INDEX seats_by_hold   ON seats (event_id, hold_id)  WHERE hold_id IS NOT NULL;
CREATE INDEX seats_by_buyer  ON seats (event_id, buyer_id) WHERE buyer_id IS NOT NULL;
CREATE INDEX seats_to_expire ON seats (hold_expires_at)    WHERE state = 'held';

CREATE TABLE hold_requests (
  event_id        text    NOT NULL,
  buyer_id        text    NOT NULL,
  client_key      text    NOT NULL,           -- 'pick-1'
  request_hash    bytea   NOT NULL,
  result          text    NOT NULL,           -- 'held', 'taken', 'over_limit'
  hold_id         text    UNIQUE,             -- populated only when result = 'held'
  seat_count      int     NOT NULL DEFAULT 0,
  hold_expires_at timestamptz,
  released_early  boolean NOT NULL DEFAULT false, -- set true by DELETE /v1/holds in the same tx
  total_cents     bigint,                     -- frozen price shown to buyer
  currency        char(3),
  PRIMARY KEY (event_id, buyer_id, client_key)
);

CREATE TABLE event_buyers (
  event_id text NOT NULL,
  buyer_id text NOT NULL,
  PRIMARY KEY (event_id, buyer_id)
);
```

The `CHECK ((state = 'held') = (hold_expires_at IS NOT NULL))` constraint enforces at the storage layer that only `held` rows carry an expiry deadline, preventing any non-`held` seat from being picked up by the expiry worker.

---

## 5. Checkout, payment coordination, and late webhooks

### Why paying while `held` or releasing seats without cancelling the booking fails

Calling an external payment provider introduces multi-second latency, 3DS challenges, dropped responses, and webhooks that arrive minutes late. Three naive shortcuts break correctness:

- **Leaving seats in `held` during payment:** If Cara starts paying 15 seconds before `12:10:30` and her bank takes 20 seconds, the hold expires mid-payment and Dan claims `14C`. In a 5,000-run simulation with slow payments, leaving seats in `held` during payment forced 7,954 approved payments to be cancelled or refunded because their seats disappeared mid-flight.
- **Releasing seats without cancelling the booking:** If a timeout job frees `14C` back to `available` while leaving `booking-h7` open for payment, a late approval webhook for `p7` can mark `14C` as `sold` even though Dan already bought it. In simulation, that bug caused 368 double-sold seats.
- **Calling external eligibility services inside checkout:** Querying a presale-code or geolocation service synchronously during payment turns any blip in that service into lost tickets (as happened during the Eras Tour sale). Pre-check eligibility before checkout starts and carry the verified result in the buyer's signed session or admission token.

### Protecting seats during payment: `confirming` and the checkout-vs-expiry race

Add a `confirming` state to `seats.state` (`CHECK (state IN ('available', 'held', 'confirming', 'sold', 'blocked'))`, and include `confirming` in Section 4's active-seat count for `max_per_buyer`). Moving `14C` from `held` to `confirming` clears `hold_expires_at` (enforced by the existing `CHECK` constraint), so the hold-expiry worker and lazy takeovers can never touch `14C` while Fernpay processes the payment.

What happens when Cara clicks Pay at `12:10:29.9` right as `h7` reaches its `12:10:30` deadline? Whichever transaction acquires the row lock on `14C` first decides the outcome cleanly:

![Top: seat lifecycle from available to held, confirming, and sold with dashed return arcs on expiry, payment failure, or cancellation. Bottom: three timelines at 12:10:30 showing whichever transaction locks 14C first wins.](assets/scarce-resource-reservation/04-expiry-and-checkout.svg)

**(1) Checkout locks `14C` before `12:10:30`:** Checkout transitions `14C` from `held` to `confirming` and clears `hold_expires_at`. When the expiry worker arrives milliseconds later, it sees `confirming` and skips the row.

**(2) Expiry worker locks `14C` at or after `12:10:30`:** The worker clears `hold_id` and returns `14C` to `available`. Cara's checkout matches `WHERE hold_id = 'h7' AND state = 'held'`, updates 0 rows, rolls back, and returns `hold_expired`.

**(3) Lazy takeover locks `14C` at or after `12:10:30`:** Dan's claim replaces `h7` with `h8`. Cara's checkout matches 0 rows for `h7` and fails cleanly. Even if Cara later re-claims `14C`, it receives a new `hold_id`, so stale retries for `h7` can never mutate it.

Checkout must also verify that the number of rows transitioned to `confirming` equals `hold_requests.seat_count`. If an admin script accidentally removed one of three seats from a hold, skipping that count check charged 938 orders for more seats than they received in simulation.

### Three-transaction checkout with durable payment steps

Stagefern splits checkout into three short database transactions separated by two idempotent calls to Fernpay. No database lock stays open across any network call, and every external payment intent is persisted *before* calling Fernpay.

![Top: three short database transactions (confirming, sold, paid+ticket) separated by Fernpay manual authorization and capture with no DB lock open during network calls. Bottom: at 12:25 one transaction cancels booking-h7 and frees 14C; Dan buys 14C as booking-h8; at 12:31 a late p7 approval sees booking-h7 cancelled, voids p7, and leaves Dan's seat untouched.](assets/scarce-resource-reservation/06-checkout-and-late-payment.svg)

**(1) Transaction 1 (`held → confirming`):** Under `pg_advisory_xact_lock_shared(:event_lock)` and `events.state = 'on_sale'`, the Booking Service reads `hold_requests` for `h7` (checking `buyer_id = 'cara'`, `result = 'held'`, and loading `seat_count`, `total_cents`, and `currency`) and runs:

```sql
-- Insert booking idempotently; if 0 rows return, booking-h7 already exists!
INSERT INTO bookings (booking_id, hold_id, event_id, buyer_id, state, total_cents, currency, confirm_by)
VALUES ('booking-h7', 'h7', 'e7', 'cara', 'authorizing', 3000, 'USD', now() + interval '15 minutes')
ON CONFLICT (booking_id) DO NOTHING
RETURNING booking_id;

-- Branch in Booking Service:
--   If 0 rows returned: SELECT existing booking-h7, COMMIT, and return 202 (do NOT update seats!).
--   If 1 row returned (first checkout for h7): lock seats in sorted order and transition them.

SELECT seat_id FROM seats
 WHERE event_id = 'e7' AND hold_id = 'h7'
 ORDER BY seat_id FOR UPDATE;
SELECT clock_timestamp();                                    -- app reads into :now

UPDATE seats
   SET state = 'confirming', hold_expires_at = NULL, version = version + 1
 WHERE event_id = 'e7' AND hold_id = 'h7' AND buyer_id = 'cara'
   AND state = 'held' AND hold_expires_at > :now;
-- Must update hold_requests.seat_count rows (1 for h7); otherwise ROLLBACK and return hold_expired.

INSERT INTO payment_steps (client_key, booking_id, step, request, state, next_check_at)
VALUES ('checkout-h7', 'booking-h7', 'authorize', ..., 'pending', now());
COMMIT;
```

Branching on `RETURNING booking_id` is essential for idempotent retries and double-clicks: if Cara retries `POST /v1/holds/h7/checkout` after Transaction 1 already moved `14C` to `confirming`, `ON CONFLICT` blocks until any concurrent insert finishes, returns 0 rows, and returns the existing `booking-h7` instead of falling through to `UPDATE seats ... WHERE state = 'held'` and falsely failing with `hold_expired`.

After Transaction 1 commits durably, the API returns `202 Accepted` (`{"booking_id": "booking-h7", "state": "authorizing"}`) so multi-second bank or 3DS authorization never ties up HTTP worker threads, while Cara's app polls `GET /v1/bookings/booking-h7`. Meanwhile, the payment worker calls Fernpay with `Idempotency-Key: checkout-h7`, order reference `booking-h7`, and `"capture": "manual"`.

**(2) Transaction 2 (`confirming → sold`):** Once Fernpay confirms authorization (`p7` approved, via reply or webhook), one transaction locks `booking-h7` then its seats in `seat_id` order, verifies `booking.state = 'authorizing'` and every seat is `confirming` for `h7`, marks the seats `sold`, updates `booking-h7` to `capturing`, and inserts `capture-h7`. Only after this commits does the worker ask Fernpay to capture the `$30.00`.

**(3) Transaction 3 (`capturing → paid` + ticket + outbox):** Once Fernpay confirms capture, one transaction marks `booking-h7` as `paid`, inserts the `tickets` rows, and writes a business domain event (`ticket_issued`, `booking_paid`) to the transactional outbox table ([Distributed Transactions](../06-consistency/03-distributed-transactions.md#15-the-transactional-outbox)) so downstream consumers deliver email and wallet passes idempotently using the same `ticket_id`.

**(4) Deadline cancellation (`confirm_by`):** If `p7` is still unresolved at `12:25`, one transaction locks `booking-h7` and `14C`, marks `booking-h7` as `cancelled`, returns `14C` to `available` (clearing `hold_id`), and inserts `cancel-h7` so the worker voids `p7` at Fernpay.

**(5) Late webhook defense (`12:31`):** Even after Dan claims and buys `14C` as `booking-h8`, if Fernpay delivers a late approval for `p7` at `12:31`, the webhook handler locks `booking-h7`, sees `state = 'cancelled'`, leaves `14C` untouched, and ensures `cancel-h7` (or a refund if funds moved) runs.

With `bookings` added, the lock order extends cleanly to: `1. event_lock` → `2. event_buyers` → `3. bookings` → `4. seats (seat_id)`.

> [!IMPORTANT]
> Always commit `seats.state = 'sold'` before calling capture. That guarantees every collected dollar corresponds to committed inventory, and any approval arriving after cancellation can be voided before money leaves the buyer's card.

Every `(booking.state, payment result)` combination maps to one deterministic action:

| Booking state | Payment result | Action |
| --- | --- | --- |
| `authorizing` | Approved | Commit seats `sold`, move booking to `capturing`, enqueue `capture-h7` |
| `authorizing` | Declined | Keep seats `confirming` until `confirm_by`; let Cara retry another card under a new key (`checkout-h7-2`) |
| `authorizing` | Unknown / 3DS pending | Keep `checkout-h7` pending; poll or retry with the *exact same key* ([Payments and Ledgers](14-payments-and-ledgers.md#12-when-a-card-payments-result-is-unknown)) |
| `authorizing` past `confirm_by` | Unresolved | In one transaction: cancel `booking-h7`, release seats, enqueue `cancel-h7` |
| `capturing` | Captured | Mark booking `paid`, create tickets, append outbox event |
| `capturing` | Unknown | Keep seats `sold` and keep polling; do not issue tickets yet |
| `capturing` | Permanent failure | In one transaction: cancel booking, release seats, void remaining auth |
| `cancelled` | Late approval / capture | Never touch seats; cancel auth or issue refund |

Never start a second payment attempt (`checkout-h7-2`) while `checkout-h7` is still unknown: the first attempt may succeed asynchronously. Fernpay also enforces at most one active or paid payment per order reference (`booking-h7`).

A 5,000-run stress simulation (9 buyers, 7 seats, process crashes, slow payments, and expiry workers) confirms why each safeguard is mandatory:

| Design variant | Observed failure across 5,000 runs |
| --- | --- |
| Full design (`confirming`, atomic cancel+release, row-count check) | 0 double sales, 0 mismatched orders, every late approval cleanly cancelled |
| Release seats at timeout while leaving booking open | **368 seats sold twice** |
| Skip `confirming` (keep seats `held` during payment) | **7,954 approved payments cancelled** after holds expired mid-auth |
| Skip `updated_rows == seat_count` check at checkout | **938 orders charged** for more seats than they got |

For payment methods that cannot separate authorization from capture (instant bank transfers, some regional wallets), choose one policy before enabling the method: either wait for final confirmation before releasing seats (suitable for low-contention hotels, with a staff escalation timeout) or release at `confirm_by` and refund any late settlement (suitable for high-demand tickets, disclosed clearly before payment). In both cases, save the payment step before calling out and cancel the booking atomically with any seat release.

### Authoritative schema and key design: bookings, payment steps, and tickets

```sql
CREATE TABLE bookings (
  booking_id  text PRIMARY KEY,               -- 'booking-h7'
  hold_id     text NOT NULL UNIQUE,
  event_id    text NOT NULL,
  buyer_id    text NOT NULL,
  state       text NOT NULL CHECK (state IN ('authorizing', 'capturing', 'paid', 'cancelled')),
  total_cents bigint NOT NULL,
  currency    char(3) NOT NULL,
  confirm_by  timestamptz NOT NULL
);

CREATE TABLE payment_steps (
  client_key    text PRIMARY KEY,             -- 'checkout-h7', 'capture-h7', 'cancel-h7', 'refund-h7'
  booking_id    text NOT NULL REFERENCES bookings,
  step          text NOT NULL CHECK (step IN ('authorize', 'capture', 'cancel', 'refund')),
  request       jsonb NOT NULL,
  payment_id    text,                         -- 'p7' once Fernpay replies
  state         text NOT NULL CHECK (state IN ('pending', 'succeeded', 'failed')),
  next_check_at timestamptz
);
CREATE INDEX payment_steps_to_check ON payment_steps (next_check_at) WHERE state = 'pending';

CREATE TABLE tickets (
  ticket_id  text PRIMARY KEY,
  booking_id text NOT NULL REFERENCES bookings,
  event_id   text NOT NULL,
  seat_id    text,                            -- NULL for standing tickets
  owner_id   text NOT NULL,
  state      text NOT NULL CHECK (state IN ('valid', 'used', 'void'))
);
CREATE UNIQUE INDEX one_live_ticket_per_seat ON tickets (event_id, seat_id)
  WHERE state IN ('valid', 'used');

CREATE TABLE outbox (
  event_seq    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_id     text NOT NULL,
  topic        text NOT NULL,                 -- 'ticket_issued', 'booking_paid', 'event_sold_out'
  payload      jsonb NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz
);
CREATE INDEX outbox_unpublished ON outbox (event_seq) WHERE published_at IS NULL;
```

`one_live_ticket_per_seat` acts as defense in depth behind the `seats` row lock: even a buggy admin repair script cannot insert two live tickets for `('e7', '14C')`. Because SQL unique indexes ignore `NULL` values, standing tickets (`seat_id IS NULL`) are unconstrained by this index and are instead validated against their hold's quantity. `outbox` commits domain events atomically alongside `bookings` and `tickets`, and a background relay publishes unpublished rows to the event bus at least once while consumers deduplicate by `ticket_id` or `event_seq`.

| Identifier | Example | Invariant it enforces |
| --- | --- | --- |
| `client_key` | `pick-1` | Duplicate claim retries never reserve extra seats |
| `hold_id` | `h7` | Stale checkout, expiry, or release jobs cannot touch a seat owned by `h8` |
| `booking_id` | `booking-h7` | At most one booking per hold |
| `payment_steps.client_key` | `checkout-h7`, `capture-h7` | Retried payment steps execute at most once in Fernpay |
| `ticket_id` | `t-901` | Replayed outbox events re-send the same ticket instead of minting a second |
| `seats.version` | `0 → 1` | Out-of-order updates cannot overwrite newer state on derived maps |

---

## 6. Identical-unit pools and flash-sale row hotspots

### Why per-seat rows waste work for standing tickets, and how double-release corrupts counters

Stadium show `e42` includes 6,000 general-admission standing tickets, and a retail flash sale (`sku-5`) sells 100,000 identical pairs of shoes. Buyers are promised *any* unit, not a specific seat ID. Representing 6,000 standing tickets as one pool row (`sell_limit = 6000`, `taken = 5998`) avoids pre-creating and scanning thousands of rows, but introduces two new failure modes:

- **Double-release counter corruption:** Suppose Maya holds 2 standing tickets as `h20` (`taken = 6000`). Maya clicks Release at the exact moment the expiry worker processes `h20`. If both transactions decrement `taken` by 2 without gating on `h20`'s state, `taken` drops to `5996` while 5,998 tickets remain active, letting Stagefern oversell 2 tickets.
- **False sold-out from uncollected expired holds:** Unlike numbered seats (where a new claim lazily overwrites an expired row), expired standing holds remain counted inside `pools.taken` until released. If a claim sees `taken + 2 > sell_limit` and immediately replies `sold_out`, buyers get turned away while expired holds sit uncollected. In a 1,000-run simulation, skipping inline reclamation made 5,306 of 10,626 "none left" responses false and reduced total tickets sold by 12%.

### Guarded pool claims, state-gated releases, and expired-hold reclamation

To claim 2 standing tickets for Maya (`h20`), the transaction runs the same event lock, `event_buyers` lock, idempotency check, and buyer-cap check as numbered seats, then writes `pool_holds` and `hold_requests` *before* updating the hot `pools` row last so the row lock on `pools` is held for the shortest possible time:

```sql
INSERT INTO pool_holds (event_id, hold_id, pool_id, bucket, buyer_id, quantity, state, hold_expires_at)
VALUES ('e42', 'h20', 'standing', 0, 'maya', 2, 'held', clock_timestamp() + interval '10 minutes 30 seconds');

INSERT INTO hold_requests ...;                  -- result = 'held', hold_id = 'h20', pool_rows = 1

UPDATE pools
   SET taken = taken + 2, version = version + 1
 WHERE event_id = 'e42' AND pool_id = 'standing' AND bucket = 0
   AND taken + 2 <= sell_limit;                 -- must update 1 row; otherwise ROLLBACK
COMMIT;
```

To guarantee every released hold decrements `pools.taken` at most once, transition `pool_holds.state` first and decrement `pools.taken` in the exact same transaction *only* if the state update modified 1 row:

![Left: Maya's manual release and the expiry worker both subtract 2 from pools.taken without checking h20's state, dropping 6,000 to 5,996 and creating 2 ghost tickets. Right: both attempt UPDATE pool_holds SET state='released' WHERE state='held'; only Maya updates 1 row and decrements taken to 5,998 while the worker updates 0 rows and stops.](assets/scarce-resource-reservation/07-pool-release.svg)

**(1) Unguarded double-decrement:** Two concurrent releases each subtract 2, leaving `taken` two below actual active holds.

**(2) State-gated single decrement:** Both Maya's `DELETE /v1/holds/h20` and the expiry worker execute the same guarded pair:

```sql
UPDATE pool_holds
   SET state = 'released', hold_expires_at = NULL
 WHERE hold_id = 'h20' AND pool_id = 'standing' AND bucket = 0
   AND buyer_id = 'maya' AND state = 'held';

-- Execute ONLY if the statement above affected 1 row:
UPDATE pools
   SET taken = taken - 2, version = version + 1
 WHERE event_id = 'e42' AND pool_id = 'standing' AND bucket = 0;
COMMIT;
```

Standing holds (and mixed orders combining seats and standing tickets) follow the exact same three-transaction checkout from Section 5:

- In Transaction 1, after locking any `seats`, lock `pool_holds` rows in ascending `(hold_id, pool_id, bucket)` order, transition them from `held` to `confirming` (clearing `hold_expires_at`), and verify `updated_rows == hold_requests.pool_rows`. `pools.taken` stays unchanged because those units were already counted when held.
- In Transaction 2, transition `pool_holds` from `confirming` to `sold`. On timeout (`confirm_by`), permanent capture failure, or cancellation, use the state-gated release (`confirming → released` or `sold → released`) and decrement `pools.taken` in the same transaction.
- Add `pool_rows int NOT NULL DEFAULT 0` to `hold_requests`, and include active `pool_holds.quantity` in Section 4's per-buyer `max_per_buyer` count.

With all six authoritative booking tables now defined, every code path (claims, checkouts, cancellations, expiry workers, and admin tools) follows one complete global lock order, skipping any table it does not touch:

1. Event advisory lock (`event_lock`)
2. `event_buyers` row
3. `bookings` row
4. `seats` rows in ascending `seat_id` order
5. `pool_holds` rows in ascending `(hold_id, pool_id, bucket)` order
6. `pools` rows in ascending `(pool_id, bucket)` order

Across 1,000 simulation runs with crashes and duplicate release triggers:

| Release strategy | Runs that oversold | Runs ending with drifted count |
| --- | ---: | ---: |
| State-gated release + decrement in one transaction (this design) | **0** | **0** |
| Decrement `taken` without checking `pool_holds.state` | 282 | 1,000 |
| Decrement and commit, then mark `pool_holds` released in a second transaction | 261 | 1,000 |
| Read `taken`, compute new value in app, write back | 499 | 998 |

When `UPDATE pools` updates 0 rows because `taken` looks full, roll back and run an inline reclamation loop before telling the buyer no tickets remain:

1. In a separate short transaction, lock up to a few expired `pool_holds` rows for this pool with `FOR UPDATE SKIP LOCKED`, transition them to `released`, and subtract their quantities from `pools.taken`.
2. If any units were reclaimed, retry the claim transaction.
3. If `SKIP LOCKED` returned 0 rows while expired holds exist, another transaction is currently releasing them; back off briefly and retry.
4. After a few retries, ask the buyer to retry if expired holds remain. Otherwise save `none_now` if active `held` or `confirming` holds still exist (tickets may return), or `sold_out` only when every unit is `sold`.

In 1,000 simulation runs, this retry loop produced zero false "none left" responses while expired holds had enough stock.

Verify pool integrity periodically on the primary with a single-snapshot audit query:

```sql
SELECT p.event_id, p.pool_id, p.bucket, p.taken, COALESCE(sum(h.quantity), 0) AS counted
  FROM pools p
  LEFT JOIN pool_holds h
    ON h.event_id = p.event_id AND h.pool_id = p.pool_id AND h.bucket = p.bucket
   AND h.state IN ('held', 'confirming', 'sold')
 GROUP BY p.event_id, p.pool_id, p.bucket, p.taken
HAVING p.taken <> COALESCE(sum(h.quantity), 0);
```

### Authoritative schema and key design: pools and pool holds

```sql
CREATE TABLE pools (
  event_id   text   NOT NULL,
  pool_id    text   NOT NULL,                 -- 'standing'
  bucket     int    NOT NULL DEFAULT 0,       -- > 0 only when split for hot SKUs
  sell_limit int    NOT NULL CHECK (sell_limit >= 0),
  taken      int    NOT NULL CHECK (taken >= 0),
  version    bigint NOT NULL DEFAULT 0,       -- monotonic per bucket for derived availability counts
  PRIMARY KEY (event_id, pool_id, bucket)
);

CREATE TABLE pool_holds (
  event_id        text NOT NULL,
  hold_id         text NOT NULL,              -- 'h20'
  pool_id         text NOT NULL,
  bucket          int  NOT NULL,
  buyer_id        text NOT NULL,
  quantity        int  NOT NULL CHECK (quantity > 0),
  state           text NOT NULL CHECK (state IN ('held', 'confirming', 'sold', 'released')),
  hold_expires_at timestamptz,
  PRIMARY KEY (hold_id, pool_id, bucket),
  CHECK ((state = 'held') = (hold_expires_at IS NOT NULL))
);
CREATE INDEX pool_holds_to_expire ON pool_holds (event_id, pool_id, hold_expires_at)
  WHERE state = 'held';
```

Notice `pools` deliberately omits `CHECK (taken <= sell_limit)`. Every normal claim checks `taken + q <= sell_limit`, but operations may later shrink a standing area's safety capacity below already-sold tickets, or an external sales partner may report a sale that already occurred. Recording the true `taken` above `sell_limit` stops further sales and raises an operational case instead of rejecting facts.

### Scaling a hot counter row (`sku-5` flash sale sizing and options)

In `e42`, 12 holds/s easily fit on one `pools` row. Now consider a flash sale for shoe `sku-5`: 100,000 identical pairs with 1,000 admitted buyers/s all updating the same row. Because PostgreSQL serializes concurrent `UPDATE`s on one row until each transaction commits, row lock duration sets the hard throughput ceiling (`1,000 ms / lock_ms`):

![Throughput comparison for 100,000 pairs of sku-5 at 1,000 buyers/s: 20ms cross-region lock handles 50 claims/s (33 min); 4ms local hold handles 250/s (6.7 min); 16 split buckets handle 4,000/s (100 s); 100-claim micro-batches handle 5,000/s (100 s).](assets/scarce-resource-reservation/08-busy-pool.svg)

Four progressively stronger mechanisms lift that ceiling:

1. **Shorten the row lock (~250 claims/s):** Update `pools` as the final statement before `COMMIT`. If the database replicates synchronously to a remote region (~15 ms network round trip), a hold lock lasts ~20 ms; allowing non-external holds to commit to the primary's local disk cuts the lock to ~4 ms. Test this before adding structural complexity.
2. **Split stock into `N` buckets (~4,000 claims/s across 16 buckets):** Partition `sell_limit = 100,000` across 16 rows (`bucket = 0..15`, limits summing to 100,000; plan for ~50% utilization due to random skew). Pick a bucket at random per claim. Splitting creates a fragmentation trap near sell-out: if bucket 3 has 1 pair left and a buyer asks for 2, stopping there causes false sold-outs. In a simulation selling 6,000 units across 20 buckets (1–4 units/order, 300 sales):

| Fallback when chosen bucket lacks enough stock | False "none left" replies/sale | Units left at first false reply |
| --- | ---: | ---: |
| Stop immediately | 493 | 998 |
| Retry remaining buckets in random order | 4.5 | 2.5 |
| Fall back to multi-bucket claim in one transaction | **0** | none |

In the multi-bucket fallback, the transaction locks buckets in ascending `bucket` order, inserts one `pool_holds` row per bucket used, and releases return units to their exact source buckets. Cache a hint list of empty buckets to skip them quickly near the end, but always scan all buckets before returning `none_now` or `sold_out`.

3. **Bounded unit rows with `SKIP LOCKED`:** Give each physical unit a row so concurrent claims grab disjoint rows via `FOR UPDATE SKIP LOCKED`. Shopify [uses bounded unit rows in MySQL](https://shopify.engineering/scaling-inventory-reservations) (keeping up to 1,000 materialized rows per SKU/location and topping them up from a ledger row as they drain). Three lessons from Shopify's rollout apply directly here: start the composite primary key with `(shop_id, item_id)` to cut row locks from two to one per unit, run Read Committed so MySQL gap locks do not stall replenishment inserts, and monitor connection pool exhaustion (which saturates before database CPU). Before declaring `sold_out` on an empty `SKIP LOCKED` result, check whether other transactions simply have all remaining rows locked or replenishment is in progress.
4. **Micro-batching claims (~5,000 claims/s even with 20 ms sync commits):** A batching proxy collects claims for `sku-5` for up to 5 ms or 100 claims, locks all buyers' `event_buyers` rows in sorted order with `SKIP LOCKED` (deferring any locked buyer to the next batch), validates each buyer's idempotency key and cap individually, applies one aggregated `UPDATE pools SET taken = taken + sum_valid`, inserts all `pool_holds` and `hold_requests`, and commits once. Never reply to any caller before the batch commits; if a batch fails unexpectedly, fall back to individual claims.

Some commercial databases add engine-level fast paths: Oracle 23ai [lock-free reservations](https://docs.oracle.com/en/database/oracle/oracle-database/23/adfns/using-lock-free-reservation.html) journal numeric deltas and lock only at commit, and Alibaba Cloud RDS MySQL's [inventory hint](https://www.alibabacloud.com/help/en/rds/apsaradb-rds-for-mysql/inventory-hint) queues single-row updates for up to 31,000 tx/s (requiring the update to be the last statement). Optionally, place a Redis counter in front of the booking service to shed obvious overflow (admitting ~2× remaining stock to cover abandoned holds), while keeping PostgreSQL strictly authoritative.

| Peak demand on one SKU row | Recommended choice |
| --- | --- |
| Up to ~250 claims/s | Update pool last + local-commit holds |
| 250 to 2,000+ claims/s, fungible stock | 16+ buckets with multi-bucket fallback |
| Serialized items (coupons, serial numbers) | Bounded unit rows + `FOR UPDATE SKIP LOCKED` |
| Thousands/s requiring cross-region sync per hold | 5 ms / 100-claim micro-batching |

---

## 7. Handling million-buyer crowds and the live seat map

### Why direct access and FIFO queues fail under flash crowds

When 1,000,000 buyers arrive at 10:00 for `e42`'s 60,000 tickets, hitting the Booking Service directly sends 50,000 claims/s to PostgreSQL where 99%+ fail, prompting frantic retries. Sharding the event database does not create more tickets; it only spreads contention across more failing queries.

A simple first-come, first-served queue does not solve fairness either: it moves the stampede to when the queue opens and hands the front of the line to bots with millisecond network latency.

### Shuffled virtual waiting room, admission pacing, and fail-closed passes

Isolate crowd absorption into a dedicated Queue Service with its own Queue DB and CDN-cached status file, completely decoupled from the Booking DB.

![Three phases of the e42 waiting room: (1) 9:30-10:00 pre-sale lobby records one unnumbered entry per account after eligibility checks; (2) at 10:00 a keyed hash shuffles early entries into positions 1..1,000,000 before numbering latecomers from 1,000,001; (3) CDN caches one 500-byte status JSON (serving 18,400) so Cara (#18,211) exchanges her token for a 15-minute shopping pass while Dan (#402,877) waits.](assets/scarce-resource-reservation/09-waiting-room.svg)

**(1) Pre-sale lobby (`9:30–10:00`):** Buyers authenticate and call `POST /v1/events/e42/queue`. Stagefern runs account, presale-code, geolocation, and risk checks upfront and stores one entry per `(event_id, account_id)` with a random ID and no position yet. Opening 20 browser tabs returns the same entry.

**(2) Deterministic fair shuffle (`10:00`):** Before 10:00, Stagefern generates and stores a secret random seed (retained for post-sale fairness audits). At 10:00 sharp, a job reads all lobby entries, sorts them by `HMAC(seed, entry_id)`, and writes the complete ordered file to durable storage before assigning positions `1..1,000,000` (mirroring [Queue-it's randomization model](https://queue-it.com/blog/first-in-first-out-randomization)). Writing the ordered file first ensures a mid-job crash resumes with identical positions. Only *after* every lobby entry receives its position do latecomers receive sequential numbers starting at `1,000,001`. Clients jitter their position lookup randomly over 0–30 seconds and receive a signed position token (`event_id`, `account_id`, `position`, `presale_tier`).

**(3) Paced admission via CDN status file and signed passes:** Every 10 seconds, all 1,000,000 waiting clients poll one public, cacheable 500-byte JSON file on the CDN (`GET /v1/events/e42/queue/status`):

```json
{"state": "open", "serving": 18400}
```

A single fenced admission controller (holding a lease and epoch so a stalled prior instance cannot overwrite `serving`) runs every second:

```text
room    = 12,000 - active_shoppers
let_in  = min(20, room)                      # set to 0 if Booking DB or Fernpay degrades
serving = serving + let_in / show_up_ratio   # 20 / 0.70 ≈ 29 positions/s
```

When `position <= serving`, Cara (`#18,211`) calls `POST /v1/events/e42/passes` to exchange her signed position token for a signed 15-minute shopping pass (idempotent per `(event, account)`, capped at ~20 passes/s with small burst allowance so late-returning buyers cannot stampede). The API Gateway verifies the pass signature, expiry, account binding, and presale tier locally using cached public keys without calling the Queue Service. A pass grants permission to shop, never a seat reservation; once Cara creates `h7`, her checkout depends on `h7`'s deadline even if her pass expires.

**Local queue sizing for `e42`:**

```text
Lobby joins (30 min)  1,000,000 / 1,800 s = 556/s avg (half in last minute = 8,333/s peak)
Position assignment   1,000,000 rows bulk-loaded via batched COPY/KV (~50,000 rows/s = 20 s)
Token reads           1,000,000 reads jittered over 30 s = 33,333/s
CDN status polls      1,000,000 / 10 s    = 100,000 req/s (360M req/hr, 180 GB/hr on CDN)
```

### Authoritative schema and key design: Queue DB and admission feedback

Keep Queue DB on a dedicated store (a partitioned relational or strongly consistent KV store such as DynamoDB or sharded PostgreSQL) completely separate from the Booking DB so a 1,000,000-buyer lobby burst never shares connections, disk I/O, or CPU with checkouts:

```sql
CREATE TABLE queue_state (
  event_id         text PRIMARY KEY,
  state            text NOT NULL CHECK (state IN ('lobby', 'shuffling', 'open', 'paused', 'sold_out')),
  seed_ref         text NOT NULL,             -- KMS-encrypted seed reference for post-sale audit
  serving          bigint NOT NULL DEFAULT 0,
  controller_epoch bigint NOT NULL DEFAULT 0, -- fencing token for single admission controller
  lease_until      timestamptz
);

CREATE TABLE queue_entries (
  event_id       text NOT NULL,
  account_id     text NOT NULL,
  entry_id       text NOT NULL UNIQUE,        -- random opaque ID hashed at 10:00
  presale_tier   text NOT NULL,
  position       bigint,                      -- NULL until 10:00 shuffle bulk-loads it
  pass_issued_at timestamptz,                 -- ensures at most one shopping pass per account
  PRIMARY KEY (event_id, account_id)
);

CREATE TABLE serving_history (
  event_id         text NOT NULL,
  serving_position bigint NOT NULL,
  called_at        timestamptz NOT NULL,
  PRIMARY KEY (event_id, serving_position)
);
```

Three operational mechanics keep Queue DB fast and decoupled from Booking DB:

- **Bulk position loading instead of 1M individual updates:** At 10:00, the shuffle worker streams all lobby `entry_id`s, sorts by `HMAC(seed, entry_id)`, writes one immutable ordered file to object storage, and loads positions in large batches (`COPY` into a staging table + partitioned join/swap, or parallel batched KV writes) at ~50,000 rows/s (20 s total) rather than executing 1,000,000 single-row OLTP updates. Clients poll with 0–30 s jitter against read replicas or a key-value cache populated from the same file.
- **Tracking `active_shoppers`, `show_up_ratio`, and `"sold_out"` asynchronously:** The Queue Service never queries Booking DB directly. It computes `active_shoppers` as passes issued in the last 15 minutes minus distinct accounts whose `booking_paid` or `hold_released` events arrived asynchronously via Kafka, and computes `show_up_ratio` from the rolling 60-second ratio of passes exchanged to positions called. When the Booking Service observes zero remaining `available`, `held`, or `confirming` inventory for `e42`, it emits `event_sold_out` through the outbox; the Queue Service flips `queue_state.state = 'sold_out'` and publishes `{"state": "sold_out"}` to the CDN so the remaining 950,000 waiting buyers stop polling immediately.
- **10-minute claim window lookup:** Each time the controller advances `serving`, it appends `(event_id, serving, now())` to `serving_history`. When Cara exchanges her position token (`#18,211`), the pass issuer looks up the earliest row where `serving_position >= 18211` to check whether her position was called within the last 10 minutes.

> [!WARNING]
> The waiting room must fail closed. Letting everyone through when the queue fails shifts 1,000,000 buyers straight onto the Booking DB and takes down active checkouts too.

| Queue component failure | Resulting behavior |
| --- | --- |
| CDN status file goes stale | Waiting buyers pause briefly; positions remain intact |
| Admission controller crashes | `serving` stops advancing; current shoppers finish normally |
| Pass issuer fails | No new shoppers enter; existing pass holders finish normally |
| Queue DB is lost | Clients still hold signed position tokens; restore `serving` from last published status file |
| API Gateway cannot verify passes | Rejects requests; cached public keys remove runtime dependency on Queue Service |
| Leaked or over-issued passes | Passes bind to `account_id`; API Gateway enforces a hard per-event claim ceiling (200/s for `e42`) |

**Anti-abuse and lottery alternative:** Randomization defeats fast bots, but a bot operator controlling 10,000 accounts still wins ~1% of early slots. Defend against Denial of Inventory ([OWASP OAT-021](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-021_Denial_of_Inventory.html), repeatedly holding and abandoning seats to starve real buyers) and scalping ([OAT-005](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-005_Scalping.html)) inside the booking transaction without violating lock order:

- Allow at most one active hold per buyer per event (checked while the buyer's `event_buyers` row is locked).
- Block further holds for an event after two unpaid expirations: instead of trying to mutate Cara's `event_buyers` row during Dan's lazy takeover (which would acquire a second buyer lock after a seat lock and deadlock), count Cara's own expired rows in `hold_requests` (`result = 'held'`, `hold_expires_at <= :now`, `released_early = false`, and no matching `bookings` row; voluntary `DELETE /v1/holds` flips `released_early = true` in the same transaction) on Cara's *next* claim while her `event_buyers` row is already locked. Because `hold_requests` is keyed by `(event_id, buyer_id, client_key)`, that count is fast, durable across new passes or keys, and accurate whether holds expired via worker or lazy takeover.
- Enforce per-card-token and per-billing-address ticket caps at checkout (locking card/address rows between `event_buyers` and `bookings` in the global lock order).

When live seat selection is not required and demand dwarfs supply by 10× or more, replace the live waiting room with a lottery: collect deduplicated entries for a week (1M entries × 200 B = 200 MB), shuffle offline with a saved seed, allocate choices in a throttled background job, and grant winners 48-hour holds via email.

### Derived live seat map with WAL CDC, versioned snapshots, and SSE batches

If 6,000 admitted shoppers query PostgreSQL directly every 2 seconds for `e42`'s 54,000 seats, read traffic swamps the primary; pushing live updates to all 1,000,000 waiting buyers wastes 4 Gb/s on people who cannot click Claim yet.

Separate high-frequency availability updates from low-frequency business events:

- **WAL-based CDC (Debezium)** streams raw `seats` (`state`, `version`) and `pools` (`taken`, `sell_limit`, `version`) changes straight from PostgreSQL's write-ahead log to the Map Server. Reading the WAL avoids writing an extra `outbox` row on every single hold and expiry (cutting write amplification on the primary during hot sales).
- **Transactional `outbox`** (Section 5) carries business domain events (`ticket_issued`, `booking_paid`, `event_sold_out`) that require explicit schema contracts for Ticket Delivery, Queue feedback, and Search/Analytics.

![Booking DB WAL CDC stream feeds a per-event Map Server holding max(version) per seat and pool bucket in RAM, maintaining both a 13.5 KB bitmap and a top-50 contiguous block index, and publishing 1-second numbered batches over SSE and CDN snapshots. When a viewer receives batch 4811, misses 4812, and sees 4813, it detects the gap and reloads snapshot 4813 from CDN before resuming at 4814.](assets/scarce-resource-reservation/10-seat-map.svg)

**(1) Monotonic version filtering and best-available index:** Each mutation increments `seats.version` or `pools.version`. The Map Server for `e42` keeps the highest seen version per seat and per pool bucket in RAM, ignoring any reordered or duplicate stream event with a lower version. From that in-memory state it serves two read paths: a 13.5 KB 2-bit availability bitmap (published every second as a numbered SSE delta batch and a CDN snapshot) and a per-price-level ranked index of contiguous free blocks (answering the Booking Service's "best available" top-50 candidate lookup without scanning PostgreSQL). On restart, the Map Server records its CDC stream offset *before* scanning the DB, generates a fresh `map_id` (forcing viewers to reload so batch numbers never collide across restarts), and replays from the saved offset filtering by `version`.

**(2) Viewer gap recovery:** A shopper loads the CDN snapshot (`#4810`), opens an SSE connection (restricted to valid shopping-pass holders), and applies `#4811`. When `#4813` arrives without `#4812`, the client detects the sequence gap, reloads the latest CDN snapshot (`#4813`), pulls any tiny delta emitted during the load from the Map Server's short ring buffer, and resumes at `#4814`.

**Local map bandwidth sizing (`e42`):**

```text
Live seat changes   36 held/s + 9 released/s  = 45 changes/s (~500 B/s per viewer)
SSE (6k shoppers)   6,000 × 500 B/s × 8 bits  = 24 Mb/s (vs 4 Gb/s for 1M viewers)
2 s CDN polling     6,000 / 2 s × 13.5 KB     = 3,000 req/s (324 Mb/s on CDN)
```

Start with simple 2-second CDN snapshot polling; upgrade to SSE ([WebSockets and SSE](../01-request-path/03-websockets-and-sse.md)) only when polling bandwidth or freshness lag requires it.

> [!WARNING]
> The seat map is a visual hint, never an authority. If a claim returns `409 Conflict`, immediately grey out those seats in the client UI and suggest nearby blocks without waiting for the next batch.

---

## 8. Extending the inventory model: dates, multi-shard trips, and post-booking lifecycle

The Stagefern core covers single-event seats and standing pools. Real reservation systems introduce three additional demands: time-scoped inventory (hotels, meeting rooms, trains), orders spanning multiple shards (connecting flights), and post-sale changes (cancellations, waitlists, exchanges, and external channels).

### Choosing the right inventory storage shape

Promise the narrowest commitment the product allows, and match the database schema to that promise.

![Five inventory schemas matched to the buyer promise: per-seat rows, identical-unit pool counters, hotel nightly stock rows, PostgreSQL GiST exclusion constraints for arbitrary time ranges, and route-segment bitmasks for trains.](assets/scarce-resource-reservation/11-storage-shapes.svg)

**Multi-night hotels and deferred room assignment:** Store one row per `(property_id, room_type, night)` with `sell_limit` and `taken`. Zoe's Monday–Tuesday stay locks both night rows in ascending date order inside one transaction, verifies `taken + 1 <= sell_limit` on both, and increments both (or neither).

Why not assign Zoe to physical Room `201` at booking time? Suppose a hotel has two identical double rooms, and Yuri already holds `201` on Monday while Xan holds `202` on Tuesday:

![Left: pre-assigning Yuri to 201 on Monday and Xan to 202 on Tuesday leaves no single room free for both nights, blocking Zoe. Right: counting nightly stock and assigning rooms at check-in puts Zoe in 201 for both nights and Yuri and Xan in 202.](assets/scarce-resource-reservation/12-room-assignment.svg)

By the interval partitioning theorem ([UW CSE 421](https://courses.cs.washington.edu/courses/cse421/23au/lectures/lecture05-greedy.pdf)), as long as all rooms in a pool are fungible and none are pre-pinned, the minimum rooms needed equals the peak nightly count; every guest who arrives is guaranteed one uninterrupted room for their entire stay. In a simulation of 2,000 hotels (20 rooms each, 704,306 stays accepted by nightly counts), deferred check-in assignment seated 100% of stays, whereas greedy room assignment at booking time blocked 63,226 stays (8%) due to fragmentation. If a guest pays extra for a specific room or requires an accessible room, isolate those rooms in their own pool; mixing pre-assigned stays into a shared pool turns feasibility checking into an [NP-complete precoloring extension problem](https://portal.mardi4nfdi.de/wiki/Item:Q1198648). Restaurants use the exact same pattern by counting tables per size per seating slot and assigning physical tables on arrival.

**Arbitrary time intervals (meeting rooms, rentals):** When bookings can start and end at any minute, there is no fixed set of slot rows to lock. Store one row per booking and enforce non-overlap inside PostgreSQL with a [GiST exclusion constraint](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT):

```sql
CREATE EXTENSION btree_gist;
CREATE TABLE room_bookings (
  booking_id      text PRIMARY KEY,
  room_id         text NOT NULL,
  during          tstzrange NOT NULL,         -- half-open '[10:00, 11:00)' includes cleaning buffer
  state           text NOT NULL CHECK (state IN ('held', 'confirming', 'booked', 'ended')),
  hold_expires_at timestamptz,
  EXCLUDE USING gist (room_id WITH =, during WITH &&)
    WHERE (state IN ('held', 'confirming', 'booked'))
);
```

Half-open `[10:00, 11:00)` lets the next booking begin cleanly at `11:00`. Because partial index predicates cannot call volatile `now()`, mark overlapping expired holds `ended` inside the same transaction before inserting. Handle conflict error `23P01` as "slot taken", and retry deadlock `40P01` (which PostgreSQL can raise when two overlapping inserts race inside GiST indexing). Always store exact UTC timestamps alongside the venue's IANA time zone (plus local wall time for recurring meetings across daylight-saving changes). For shared multi-unit time capacity (such as 50 GPUs), use fixed 15-minute bucket rows locked in time order (coarser daily buckets for multi-week jobs).

**Train route segments:** A train stopping at `A–B–C–D–E` has 4 segments encoded as a bitmask per seat. Booking `A → C` (bits 1 and 2, mask `3`) runs `UPDATE train_seats SET used = used | 3 WHERE train_id = 'tr8' AND seat_id = '5A' AND (used & 3) = 0`, allowing another passenger to book `C → E` on the same seat. Because bits do not store who set them, always gate releases on transitioning a `segment_holds` row from `held` to `released` in the same transaction before clearing bits.

**Overbooking and external partner channels:** Hotels and airlines sometimes set `sell_limit` above physical capacity to offset no-shows. Consider a 100-room hotel where guests show up with 95% independent probability, each occupied room earns `$150` (no-shows pay `$0`), and walking a bumped guest costs `$400`:

| Rooms sold (`sell_limit`) | Avg rooms occupied | Chance of bumping >= 1 guest | Avg guests bumped | Expected nightly profit |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 95.0 | 0% | 0.00 | `$14,250` |
| 102 | 96.9 | 3% | 0.04 | `$14,513` |
| 103 | 97.7 | 11% | 0.14 | `$14,598` |
| 104 | 98.4 | 23% | 0.37 | `$14,617` |
| 106 | 99.4 | 56% | 1.29 | `$14,394` |

Selling 104 rooms adds only `$19/night` over 103 while more than doubling the chance of walking a guest (23% vs 11%), ignoring brand damage and correlated shocks (cancelled flights). Never overbook physical safety caps (standing crowds) or specific assigned seats; for flights, factor in statutory involuntary-bumping compensation (up to [`$1,075` or `$2,150`](https://www.govinfo.gov/content/pkg/FR-2024-10-24/html/2024-23588.htm) under US DOT rules).

When external partners sell the same inventory, either carve out dedicated allocations transactionally (moving 500 standing units from `standing` to `partner-a`, and returning only unused `sell_limit - taken` after cutoff while active holds drain) or ingest asynchronous partner bookings idempotently under the partner's booking ID, incrementing `taken` even above `sell_limit` and opening an operational conflict case rather than dropping a booking the customer already paid for. Offline box offices similarly receive dedicated seat allocations before disconnecting and reconcile before returning unsold stock.

### Multi-shard bookings (`trip-5`: flights `f1` and `f2`)

When a single order spans resources on separate shards or services (`trip-5` needs a seat on flight `f1` and connecting flight `f2`), one local SQL transaction cannot claim both. Collecting payment first and confirming each shard afterward lets one hold expire mid-flight; in a 9,000-trip simulation, that sequence left 3,538 buyers paying without getting both flights and 1,024 stuck with one flight.

When both shards support Stagefern's `confirming` state, coordinate an application-level two-phase commit ([Distributed Transactions](../06-consistency/03-distributed-transactions.md#7-the-blocking-problem)) with durable state on the trip's home shard (and no open DB transaction across RPCs):

![Left: Trip Shard prepares f1 (h51) and f2 (h52) into confirming (no local timeout), authorizes payment via Fernpay, durably commits sell, and retries delivery plus capture until acknowledged. Right: if cancel arrives at f2 before a delayed prepare, f2 ends the still-held h52 so the late prepare returns NO instead of sticking in confirming.](assets/scarce-resource-reservation/13-two-shards.svg)

**(1) Prepare both shards:** After holding `h51` on `f1` and `h52` on `f2`, the Trip Shard saves `trip-5` as `preparing` and asks both shards to move their holds to `confirming` for `trip-5`. Each shard persists its `YES` or `NO` vote idempotently. Once `confirming`, a participant shard cannot release the seat on a local timeout; only a committed decision from the Trip Shard can change it.

**(2) Authorize payment:** Only if both shards vote `YES` does the Trip Shard save a payment step and authorize funds (manual capture) with Fernpay.

**(3) Persist the irreversible decision:** On approval, the Trip Shard durably commits `decision = 'sell'` and `capture`; on decline or any `NO` vote, it commits `decision = 'cancel'`. A background worker retries delivering that decision to both shards until acknowledged. Capture is safe as soon as `sell` commits because both seats are pinned in `confirming`.

**(4) Out-of-order cancel rule:** If the Trip Shard aborts and its `cancel` reaches `f2` *before* the slow `prepare`, `f2` must end `h52` even though it is still `held`. When the late `prepare` arrives, `h52` is inactive and `f2` returns `NO`. Skipping that rule left 155 seats permanently stuck in `confirming` across 9,000 simulated trips:

| Multi-shard strategy (9,000 trips) | Paid without both flights | Got only 1 flight | Stuck in `confirming` |
| --- | ---: | ---: | ---: |
| Durable 2PC + early-cancel rule (this design) | **0** | **0** | **0** |
| Pay first, then confirm each hold | 3,538 | 1,024 | 0 |
| Allow participant shards to time out `confirming` | 1,298 | 316 | 0 |
| Ignore `cancel` arriving while hold is still `held` | 0 | 0 | 155 |

The cost of 2PC is blocking: if the Trip Shard goes down mid-commit, `f1` and `f2` stay `confirming` until the Trip Shard recovers (mitigated by 5-copy replication). If an external airline API only offers expiring holds and cannot honor `confirming`, use a [Saga](../06-consistency/03-distributed-transactions.md#13-sagas-when-commit-is-too-expensive): persist each step before calling out, book the hardest-to-cancel leg last, and compensate prior legs on failure. Whenever two items are routinely booked together inside one company, colocate them on the same shard to avoid distributed commit entirely.

### Cancellations, waitlists, exchanges, and transfers

Returning a sold seat introduces two hazards: reselling `14C` while Cara's barcode still scans at the gate, or refunding Cara before durably recording the cancellation (letting a failover leave Cara with both refund and ticket). And if the event has a waitlist, putting `14C` back into `public` stock lets random shoppers snatch it before Eli, who is first in line.

![Transaction 1 locks booking-h7 then 14C, voids Cara's ticket, cancels booking-h7, saves refund-h7, and sets 14C available with allocation='waitlist'. Transaction 2 lets the waitlist worker lock Eli in event_buyers first (preserving global lock order), claim 14C as hold h30, replicate, and then email Eli.](assets/scarce-resource-reservation/14-cancellation-waitlist.svg)

**(1) Atomic cancellation and waitlist gating:** Add `has_waitlist boolean NOT NULL DEFAULT false` to `events`, toggled under `pg_advisory_xact_lock(:event_lock)` so in-flight public claims drain before waitlist rules activate. While `has_waitlist = true`, public claims disable lazy takeover of expired holds, and every release path (cancellations, timeouts, and Section 4's expiry worker via `allocation = CASE WHEN :has_waitlist THEN 'waitlist' ELSE allocation END`) routes freed seats to `allocation = 'waitlist'` so ordinary shoppers cannot snatch them. To cancel `booking-h7`, one transaction locks `booking-h7` then `14C`, verifies the ticket is still `valid` (aborting if already `used`), flips the ticket to `void`, marks `booking-h7` `cancelled`, inserts `refund-h7`, and returns `14C` to `available` with `allocation = 'waitlist'`. After commit, the payment worker sends `refund-h7` to Fernpay. The seat can re-enter circulation immediately because Cara's ticket is voided, unless venue scanners run offline, in which case halt resale of cancelled seats early enough (for example, 2 hours before doors open) for every scanner to sync void lists.

**(2) Separate waitlist claim (preserving lock order):** A separate waitlist worker picks Eli, locks `('e7', 'eli')` in `event_buyers` *before* locking `14C`, checks Eli's ticket limit, and claims `h30` with a 30-minute hold. Splitting cancellation and waitlist claim into two transactions prevents deadlocks: combining them would hold a lock on `14C` while attempting to acquire Eli's `event_buyers` lock, inverting the global lock order.

**(3) Durable offer before email:** Only after `h30` replicates to a second region does Stagefern email Eli. If Eli does not pay, expiry keeps `allocation = 'waitlist'` for the next waiter until the list empties, when `allocation` returns to `public`.

**Exchanges and transfers:** To exchange `14C` for `12A` (`$10.00` more), hold `12A` as `h31` while keeping `14C` sold to `booking-h7`, authorize the `$10.00` delta on `booking-h31`, then in one transaction lock both bookings and both seats in sorted order, verify `14C`'s ticket is still `valid` (preventing simultaneous cancel + exchange), void `14C`'s ticket, issue `12A`'s ticket, mark `12A` `sold`, and release `14C`. For a ticket transfer from Cara to Dan, one transaction voids Cara's ticket and mints a new barcode for Dan; `one_live_ticket_per_seat` guarantees two concurrent transfers cannot both succeed. For a full event cancellation, pause the event under its exclusive lock, void and enqueue refunds in small idempotent batches (20,000 orders at 50 refunds/s takes ~7 minutes to submit), wait for any `capturing` bookings to settle before refunding, and cancel all `authorizing` holds.

---

## 9. Multi-region durability, sharding, and failover

### Why single-region primaries fail durability, and active-active seat writes fail correctness

One database server cannot survive a regional outage without losing committed sales, and one shard cannot sustain 50 simultaneous Friday on-sales (5,000 write tx/s against a load-tested ~1,000 write tx/s planning ceiling per shard). Yet accepting concurrent seat writes for `e7` in two active regions would let both regions grant `14C` before replication converges.

### Event-level sharding, 5-replica quorum, and selective synchronous commits

Each event belongs to one home region and one database shard. Distant buyers still load pages and seat maps from their local CDN edge; only claim and checkout writes traverse to the event's home primary. At 100 write tx/s per stadium sale and 50 concurrent peak sales (5,000 write tx/s), 8 shards (~625 write tx/s each at peak) isolate busy events from one another without ever splitting a single event across shards. Pre-assign headline on-sales to distinct shards ahead of time.

Each shard runs a 5-copy consensus topology (2 replicas in `east`, 2 in `central`, 1 in `west`, matching [Payments and Ledgers](14-payments-and-ledgers.md#22-several-regions)). A synchronous commit requires acknowledgment from a quorum of 3 copies, guaranteeing at least one remote region holds the WAL record and preventing the 2 isolated replicas in a partitioned region from electing a split-brain leader. That cross-region round trip adds about 15 ms to the Section 3 single-region baseline (~40 ms typical total vs ~25 ms local), staying well within the 300 ms p99 hold budget.

Because every checkout and payment triggers irreversible external effects (card calls, emails, tickets), those commits must wait for cross-region quorum (`synchronous_commit = on`). Buyer holds and voluntary releases have no external side effect, so on latency-sensitive or hot-pool workloads they can optionally opt into `SET LOCAL synchronous_commit = local` (waiting only for the primary's local disk, cutting row-lock time from ~20 ms to ~4 ms).

![East primary WAL holds h7, booking-h7, and 14C sold (replicated to 3 of 5 copies) followed by Dan's local-only hold h9 on 14D. After east fails, central promotes with 14C sold intact and h9 absent; Dan's checkout for h9 is rejected cleanly with zero payment calls and zero double sales.](assets/scarce-resource-reservation/15-failover.svg)

**(1) Ordered WAL boundary:** PostgreSQL replicates WAL records strictly in commit order. Any replica that has `booking-h7` is guaranteed to have `h7` and every preceding transaction.

**(2) Durable sales survive:** After `east` fails and `central` promotes, Cara's sold seat `14C` and every submitted `payment_steps` row remain intact.

**(3) Local-only hold dropped safely:** Dan's un-replicated hold `h9` on `14D` vanishes; `14D` returns to `available`. If Dan submits checkout naming `h9`, the new primary finds no `h9`, rejects it without calling Fernpay, and loses zero integrity. At 12 holds/s and 100 ms replication lag, roughly one in-flight hold is lost per unplanned failover.

Across 5,000 simulated failovers:

| Replication policy | Seats sold twice | Orphaned payment calls | Confirmed holds lost |
| --- | ---: | ---: | ---: |
| Every commit waits (`on`) | 0 | 0 | 0 |
| Selective: holds/releases `local`, checkouts/sales/cancels `on` | **0** | **0** | 1,038 |
| Only final `sold` waits (checkouts `local`) | 0 | **2,851** | 1,225 |
| Nothing waits (`local` everywhere) | **2,653** | **2,851** | 1,225 |

> [!TIP]
> Start with `synchronous_commit = on` for *every* transaction. Enable `local` for holds only if measured p99 latency or hot-pool throughput demands it, and only on engines with strictly ordered per-shard WAL replication.

Note one PostgreSQL edge case: if the primary restarts while a synchronous commit is waiting for standbys, PostgreSQL [considers that transaction locally committed](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION-HA) even if no standby received it. Before a payment worker calls Fernpay for a pending step, it writes a tiny "dispatching" marker with `synchronous_commit = on`; WAL ordering then proves the payment step itself has reached 3 copies before any money request leaves Stagefern.

**Five-step regional failover runbook:**

1. Set queue `let_in = 0` and fence/stop the old primary so it cannot accept stray local holds (any holds it accepted while partitioned are discarded when it rejoins as a follower).
2. Promote a replica from the quorum containing every confirmed sale and payment step; update shard routing for API servers and workers.
3. Keep claims, checkouts, and expiry workers paused until the new primary confirms 3-copy quorum health.
4. Optionally extend active holds (and holds that expired during the outage without being re-claimed) by the outage duration (capped at 5 minutes) across both `seats` and `pool_holds`. Do *not* shift `confirm_by` deadlines; normal payment reconciliation handles late results.
5. Re-enable claims and checkouts, then start expiry workers (strictly *after* extending holds!), then ramp queue admission slowly while watching DB and payment metrics.

**Choosing the authoritative database:**

| Database | Key operational trade-off for reservations |
| --- | --- |
| **PostgreSQL / MySQL** (this design) | Local ACID transactions across seats, pools, bookings, payment steps, and outbox; partial unique indexes; GiST exclusion constraints; configurable per-tx `synchronous_commit`. |
| **DynamoDB** | `TransactWriteItems` covers [up to 100 items](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html); TTL deletes expired items [asynchronously over days](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html), so claims must always check expiry predicates; 1,000 WCU/partition limit still requires bucketing hot pools. |
| **Spanner / CockroachDB** | Built-in multi-region consensus and cross-shard ACID transactions; hot rows still serialize under cross-region commit latency. |
| **Redis** | Great for rate limits and ephemeral traffic shedding; asynchronous replication can lose acknowledged writes, so never use it as the inventory authority. |

---

## 10. Full evolved architecture and end-to-end lifecycle

Every component below has now been motivated by a concrete bottleneck or correctness invariant. Four isolated planes keep a 1,000,000-buyer crowd and derived views from disturbing the authoritative booking shards.

![Full evolved four-plane architecture: Edge and Virtual Waiting Room (CDN, Queue Service, Queue DB, Trust and Presale), Request Entry and Authoritative Booking Plane (API Gateway, Booking Service, 8 event-sharded 5-copy PostgreSQL clusters, Expiry/Payment/Waitlist Workers, Fernpay), and Async Event Stream feeding Live Map Server, Ticket Delivery, and Search/Analytics.](assets/scarce-resource-reservation/16-evolved-architecture.svg)

**(1) Edge and waiting room:** Absorbs 1,000,000 waiting buyers via CDN status polling (100k req/s), runs pre-sale trust/presale checks, shuffles early arrivals fairly, and issues signed 15-minute passes at 20/s.

**(2) Authoritative booking plane:** API Gateway validates pass signatures locally and caps per-event claims. Booking Service routes each event to its home PostgreSQL shard, updating seats, pools, bookings, payment steps, and outbox in single ACID transactions.

**(3) Payment and lifecycle workers:** Background workers claim pending payment steps (sync-committed before calling Fernpay), sweep expired holds via `SKIP LOCKED`, cancel `confirm_by` timeouts atomically, and issue waitlist holds.

**(4) Async derived plane:** WAL-based CDC feeds the versioned Live Map Server (1 s SSE batches, CDN snapshots, and top-50 best-available block index), while the transactional outbox relays business events over Kafka to idempotent Ticket Delivery, Queue Sync (`booking_paid` and `event_sold_out` feedback), and Search/BI pipelines.

### End-to-end trace of Cara buying seat `S104-12C` during stadium on-sale `e42`

Theatre show `e7` (`14C`, `h7`, `booking-h7`, `p7`) skips the waiting room and runs directly through planes 2 and 3. Stadium show `e42` exercises all four planes end to end (here Cara buys numbered seat `S104-12C` for `$90.00` as hold `h42` and `booking-h42`):

1. **9:42 (Lobby):** Cara signs in and calls `POST /v1/events/e42/queue`. Trust & Presale verify her account and presale code; Queue DB saves one unnumbered entry for `('e42', 'cara')`.
2. **10:00 (Shuffle):** Queue Service sorts all 1,000,000 lobby entries by `HMAC(seed, entry_id)`, persists the file, bulk-loads positions, and assigns Cara `#18,211` in a signed token.
3. **10:11 (Admission):** Cara's app polls the CDN status file every 10 s. When `serving` passes `18,400`, she exchanges her token for a signed 15-minute shopping pass, loads the CDN seat map snapshot (`#4810`), and subscribes to 1 s SSE deltas.
4. **10:12 (Claim):** Cara selects `S104-12C` and sends `POST /v1/holds` with `Idempotency-Key: pick-42` and her pass. API Gateway verifies the signature locally; Booking Service locks `event_lock`, `event_buyers('e42', 'cara')`, and `seats('e42', 'S104-12C')`, checks her ticket cap and abandoned-hold count, sets `state = 'held'`, `hold_id = 'h42'`, `hold_expires_at = 10:22:30`, `version = 1`, saves `hold_requests`, and returns `201` (`expires_in: 600`). WAL CDC updates the Map Server within 1 second.
5. **10:15 (Checkout):** Cara clicks Pay. Transaction 1 inserts `booking-h42` (`authorizing`, `confirm_by = 10:30`), moves `S104-12C` to `confirming`, saves `checkout-h42`, waits for 3-of-5 quorum commit, and returns `202 Accepted`. Payment worker authorizes `$90.00` (manual capture, `p42`) at Fernpay.
6. **10:15:02 (Commit & deliver):** Transaction 2 marks `S104-12C` `sold`, moves `booking-h42` to `capturing`, and saves `capture-h42`. Payment worker captures `$90.00`. Transaction 3 marks `booking-h42` `paid`, inserts the `tickets` row under `one_live_ticket_per_seat`, and appends `ticket_issued` and `booking_paid` to `outbox`. Ticket Delivery emails Cara's pass idempotently, and Queue Sync decrements `active_shoppers`.

### Source of truth, derived views, and consistency summary

| Component / data | Authoritative or derived | Consistency & durability | Degraded behavior on failure |
| --- | --- | --- | --- |
| `seats`, `pools`, `pool_holds`, `hold_requests` | **Authoritative** (event shard primary) | Linearizable per event; local or 3-copy sync | Claims pause; recent local holds may drop on failover, zero double sales |
| `bookings`, `payment_steps`, `tickets`, `outbox` | **Authoritative** (same event shard) | 3-of-5 cross-region sync before any external call | Checkout pauses; workers reconcile pending steps on recovery |
| Card charge & refund status | **Authoritative in Fernpay** | Confirmed via reply/webhook/poll | Unknown steps stay pending; never start duplicate charge |
| Queue entries, `serving_history`, passes | **Authoritative** (Queue DB + signed tokens) | Immutable positions once shuffled | Fail closed (no new shoppers); active shoppers finish |
| Live seat map, pool counts & top-50 index | **Derived** (WAL CDC → Map Server + CDN) | Eventual, <= 2 s lag, monotonic `version` | Show last CDN snapshot with warning; claims check DB |
| Ticket emails, Queue Sync, search, reports | **Derived** (Outbox → Kafka consumers) | At-least-once delivery, idempotent by `ticket_id` / `event_seq` | Delayed delivery; replayable from outbox/Kafka |
| Offline venue scanners | **Derived** (synced void list) | Stale by last sync time | Stop reselling cancelled seats before doors open |

---

## 11. Failure modes and observability

| Observed symptom | First checks and safe remediation |
| --- | --- |
| **Two people hold tickets for one seat** | Inspect `seats`, both `tickets`, and `bookings`; the booking matching `seats.hold_id` is canonical. Because `one_live_ticket_per_seat` blocks normal bugs, investigate out-of-band SQL edits, offline sales, scanner lag, or split-brain failover. Never mutate the seat before staff resolve both buyers. |
| **Buyer paid but has no ticket** | Check `bookings.state`: if `capturing`, reconcile `payment_steps`; if `paid`, verify `tickets` and replay outbox; if `cancelled`, verify `cancel`/`refund` step ran. Never re-assign a seat already sold to another buyer. |
| **Seats stuck in `confirming`** | Group by `bookings.state` and age. `authorizing` past `confirm_by` signals a stalled deadline worker (restart it so cancel + release stay atomic). `capturing` seats stay locked while payment reconciles. Never blindly free aged `confirming` seats. |
| **Fernpay slows down or fails** | Set queue `let_in = 0` immediately so checkouts do not freeze 41% of the stadium. Keep unknown steps `pending`; on recovery, throttle reconciliation polling to avoid secondary overload. |
| **Expired holds not returning** | Check oldest expired `hold_expires_at` and worker health. Numbered seats without a waitlist still allow lazy takeover; waitlisted events and pools depend on workers and inline reclamation. |
| **Pool `taken` drifts from active holds** | Pause the pool and run Section 6's single-snapshot audit query. Find the unguarded release path and fix it first. After two-person approval, lock the pool, recompute `sum(quantity)`, and update `taken` in one transaction. |
| **Pool reports sold out prematurely** | Check expired holds, active `confirming` bookings, unsearched buckets, or exhausted Shopify-style unit rows. Verify clients distinguish `none_now` (retry/waitlist) from `sold_out`. |
| **Latency spikes or deadlocks** | Inspect PostgreSQL lock waits by table, PgBouncer pool wait queues, and autovacuum dead-tuple bloat on hot `seats`/`pools` tables. Hot pool rows need Section 6 scaling; hot seat blocks need top-50 randomization; deadlocks mean a query violated Section 6's global lock order (audit repair scripts and cancellations). |
| **Queue stalls or floods shoppers** | If stalled: verify controller lease, `active_shoppers`, show-up ratio, and health gates; never fail open. If flooded: set `let_in = 0`; per-event API Gateway claim caps protect the DB while active shoppers finish. |
| **Bot wave holding seats (Denial of Inventory)** | Correlate high unpaid-hold accounts by card token, device, and billing address; block abusive accounts and release holds via the standard state-gated release API so counters stay exact. |
| **Cancelled ticket scans valid at venue gate** | Check the scanner's last sync timestamp and verify the cancellation voided the ticket. Halt resale of returned seats early enough before doors open for every offline scanner to download updated void lists; resolve the seat conflict manually for both buyers. |
| **Home region fails during an active sale** | Run Section 9's 5-step failover playbook: set queue `let_in = 0`, fence the old primary, promote a synced quorum replica, extend active holds before enabling expiry workers, reconcile all pending `payment_steps`, and ramp admission slowly. |

<details><summary>Diagnostic drill 1: A pool's audit query shows zero drift, yet buyers cannot claim tickets while 40 expired holds sit in the table. Should you manually lower <code>pools.taken</code>?</summary>No. Until a hold transitions to <code>released</code>, its units validly belong in <code>pools.taken</code>. Lowering <code>taken</code> directly would let the expiry worker later transition those 40 holds to <code>released</code> and subtract their units a second time, overselling 40 tickets. Fix the expiry worker or inline reclamation path so hold transitions and counter decrements commit together.</details>

<details><summary>Diagnostic drill 2: The seat map shows 300 available seats, yet almost every claim returns <code>409 taken</code>. Is the claim service broken?</summary>Not necessarily. Check a sample of those seats on the primary DB. If their rows are already <code>held</code>, <code>confirming</code>, or <code>sold</code>, claims are working correctly and the Map Server is lagging or stuck; check its stream offset and rebuild the snapshot. If the rows truly are <code>available</code>, check <code>allocation</code> (presale/waitlist restriction), buyer caps, event state, or <code>lock_timeout</code> errors. Never weaken claims to trust the map.</details>

### Key metrics and paging thresholds

| Metric | What it catches | Page trigger |
| --- | --- | --- |
| Seats mismatching bookings/tickets, or > 1 live ticket/seat | Double sale or broken state machine | `> 0` (immediate page) |
| Pools where `taken <> sum(active pool_holds)` | Unguarded release or counter bug | `> 0` (immediate page) |
| Oldest expired hold (`seats` and `pool_holds`) | Stalled expiry worker | `> 15 s` |
| Oldest `authorizing` booking past `confirm_by` | Stalled deadline job | `> 60 s` |
| Oldest `capturing` booking & pending `payment_steps` age | Payment outage or webhook backlog | `> 5 min` |
| Share of inventory in unpaid `held` / `confirming` | Bot hoarding, bad hold length, payment stall | Spike above baseline |
| `409 taken` rate by event and seat block | Map lag, bad best-available spread, excess shoppers | Sustained > 50% |
| Lock waits, `lock_timeout`, and deadlocks by table | Hot pool row or violated lock order | Any deadlock spike |
| Seat map batch lag & offline scanner sync age | Stale UI or cancelled-ticket gate risk | Map `> 5 s`; scanner stale before doors |

Keep ticket barcodes, card tokens, and buyer PII out of application logs and queue tokens.

---

## 12. Evolution, cost model, and team boundaries

### Phased rollout and zero-downtime migrations

Build one stage at a time as measured triggers arrive rather than starting with sharded databases, waiting rooms, and split buckets on day one.

![Schematic growth staircase showing six stages: Stage 1 conditional SQL with hold_id, Stage 2 confirming and payment_steps, Stage 3 expiry worker and live map, Stage 4 shuffled queue and signed passes, Stage 5 event shards and 5-copy quorum, and Stage 6 pool buckets or micro-batching.](assets/scarce-resource-reservation/17-growth-stages.svg)

| Stage added | Prerequisite before enabling | Rollback path |
| --- | --- | --- |
| Conditional updates + `hold_id` | Every writer (API, admin, partners) routed through Booking Service | Stop reading new columns; keep schema intact |
| `confirming` + `payment_steps` | Checkout, webhooks, and deadline jobs all understand `confirming` | Pause new checkouts, drain in-flight payments, revert |
| Expiry worker + live map | `seats.version` populated + lag alerting live | Disable SSE; serve 2 s CDN snapshots |
| Shuffled waiting room | Shadow-tested under load; fail-closed tests verified | Lower `let_in` or close queue; never remove mid-sale |
| Event sharding | Exclusive pause lock + dynamic event-to-shard router | Move event back using the same live-move procedure |
| Split pool buckets | Claim/release code supports multi-bucket fallback | Stop claims on extra buckets; drain holds before merging |

Five live-migration procedures that avoid downtime:

- **Eliminating double bookings in a legacy system:** Inventory every writer (including admin tools, CSV imports, and partner jobs), resolve existing duplicate live tickets before adding `one_live_ticket_per_seat`, backfill `hold_id`/`state`, route all mutations through the Booking Service, and revoke direct table `UPDATE` grants from legacy callers before onboarding large events.
- **Moving holds from Redis to SQL (Shopify pattern):** Dual-write reservations to both Redis and SQL while Redis remains authoritative, run continuous diff checks until zero discrepancies appear, flip read/write authority to SQL while keeping shadow writes to Redis for fast rollback, and migrate low-volume events/shops first ([Shopify Engineering, 2026](https://shopify.engineering/scaling-inventory-reservations)). Never run two concurrent authorities for the same event.
- **Pausing an event cleanly:** Every booking transaction acquires `pg_advisory_xact_lock_shared(:event_lock)` and reads `events.state` in a separate statement. To pause sales without racing in-flight claims, take the matching exclusive lock:

```sql
BEGIN;
SELECT pg_advisory_xact_lock(:event_lock);     -- drains active transactions for this event
UPDATE events SET state = 'paused' WHERE event_id = 'e7';
COMMIT;
```

Waiting transactions resume under Read Committed, observe `paused`, and abort cleanly. Payment results, cancellations, and releases continue while `paused` and halt only when `state = 'moving'`.

- **Moving a live event to a dedicated shard:** Extend `events.state` with `'moving'` (which halts all mutations, including webhooks and releases, during cutover) and `'moved'` (which returns shard redirects for stale routers). Stream a base snapshot plus ongoing changes to the target shard, acquire the exclusive event lock to set `state = 'moving'` on the old shard, apply final deltas, verify row counts, pool sums, pending payments, and row hashes across shards, mark the old shard `moved`, flip the router, restore `on_sale` on the new shard, and extend active holds by the pause duration. Never run payment or expiry workers against both copies simultaneously.
- **Splitting a hot pool live:** Suppose `sell_limit = 100,000` and `taken = 20,000` on bucket `0`. In one transaction, lock bucket `0`, lower its `sell_limit` to `25,000` (leaving all `20,000` active holds undisturbed on bucket `0`), and insert buckets `1..15` with `sell_limit = 5,000` and `taken = 0`. Total limit remains `100,000`, and every bucket now has `5,000` free units. Releases always reference the bucket recorded on `pool_holds`.

### Cost model

Illustrative prices show which economic levers actually matter at Stagefern's scale (40M orders/year, `$90` average order):

| Cost line | Arithmetic and illustrative rate | Annual / per-event cost | Main lever |
| --- | --- | ---: | --- |
| `e42` CDN status file | 360M req × `$1`/M + 180 GB × `$0.05`/GB | `~$370` per stadium sale | Polling interval (10 s) |
| Booking DB fleet | 8 shards × 5 copies = 40 nodes × `$1,500`/mo | `$720,000/yr` (`1.8¢`/order) | Shard & replica sizing |
| Customer support | 0.5% of 40M orders × `$6`/ticket | `$1,200,000/yr` | Lost holds, unclear errors |
| Unsold tickets (`e42`) | 1% unsold = 600 tickets × `$30` | `$18,000` per stadium sale | Hold length & expiry speed |
| Card payment fees | 40M orders × (`2.9% × $90 + $0.30` = `$2.91`) | `$116,400,000/yr` | Payment mix & order size |

The entire multi-region database fleet costs less than `2¢` per order (under 1% of payment processing fees), and running the `e42` waiting room on the CDN costs roughly four orders of revenue. Over-optimizing database server count at the expense of lost holds, slow expiry, or double-sale support escalations is false economy.

### Team boundaries and real-world comparisons

Organize ownership along transactional and failure-isolation boundaries:

| Team | Owns | Contract others rely on |
| --- | --- | --- |
| **Booking** | `seats`, `pools`, holds, bookings, `payment_steps`, `tickets` | Sole writer; guarantees exclusivity, lock order, and atomic state transitions |
| **Queue** | Waiting room entries, shuffle, passes | Signed pass proves admission rights, never reserves inventory |
| **Seat Map** | Live Map Servers, CDN snapshots | `<= 2 s` freshness; never an authoritative claim source |
| **Payments (Fernpay)** | Card auth, capture, refunds, disputes | Idempotent keys; at most one open/paid payment per `booking_id` |
| **Event Setup** | Venue layouts, pricing, on-sale times, `sell_limit` | Audited edits; acquires exclusive event lock for live changes |
| **Entry / Scanners** | Gate validation and void-list sync | Rejects void tickets; reports offline sync lag |
| **Partner Sales** | Dedicated allocations and imported partner orders | Idempotent ingestion; opens conflict cases on oversells |
| **Trust & Safety** | Account risk, presale checks, bot signals | Runs before queue entry; provides human appeal workflow |

Seats and bookings stay in one team and one database because checkout must commit both atomically. The Queue Service sits on a separate team and database because its burst profile (1M buyers) and failure mode (fail closed while active shoppers finish) are completely independent.

| Production system | Notable architectural choice |
| --- | --- |
| **Shopify** | Reserves stock at checkout start using bounded [unit rows in MySQL](https://shopify.engineering/scaling-inventory-reservations) (replaced Redis in 2026) |
| **Ticketmaster** | Pre-sale waiting room [15–30 min prior](https://blog.ticketmaster.com/how-ticketmaster-queue-works/), strict concurrent shopper caps |
| **Queue-it** | [Pre-sale lobby randomization](https://queue-it.com/blog/first-in-first-out-randomization) at on-sale start; FIFO for latecomers |
| **Cloudflare Waiting Room** | Edge-local admission using [shared near-real-time traffic counts](https://blog.cloudflare.com/how-waiting-room-queues), supporting FIFO and random modes |
| **SeatGeek (2021)** | [Virtual waiting room](https://aws.amazon.com/blogs/architecture/build-a-virtual-waiting-room-with-amazon-dynamodb-and-aws-lambda-at-seatgeek) issuing bounded access tokens tied to available inventory |
| **Stripe Checkout** | Hosted payment sessions with [30-minute minimum expiry](https://docs.stripe.com/payments/checkout/managing-limited-inventory) and expiration webhooks |

---

## 13. Canonical variants, quick reference, and check yourself

### Canonical interview variants

For any reservation prompt, state four product dimensions upfront: what is promised (specific unit, fungible pool, date range, continuous interval, or route segments), when the hold starts, whether payment supports auth+capture, and whether external channels can sell the same stock.

- **Ticketmaster:** Seat rows, 10-min holds, `confirming`, shuffled waiting room, live versioned seat map, plus pools for standing tickets.
- **Flash sale (limited shoes):** Fungible pool with 16+ buckets or micro-batching; start holds at payment click so abandoned carts do not freeze inventory.
- **Hotels:** `(room_type, night)` rows locked in date order; assign physical rooms at check-in; tune overbooking carefully; record late partner bookings above `sell_limit` with conflict cases.
- **Airbnb:** `(listing_id, night)` rows; low per-listing contention (read/search-heavy); handle asynchronous iCal / external calendar conflicts.
- **Airlines:** Separate fare-bucket capacity from physical seat maps; 2PC or Saga across connecting legs; statutory bumping rules.
- **Trains:** Per-seat route-segment bitmasks with state-gated bit clearing on release.
- **Restaurants:** Table-size counts per seating slot with arrival assignment; lock multiple rows atomically when joining tables.
- **Meeting rooms / doctors:** Fixed slot rows for discrete appointments; PostgreSQL GiST `tstzrange` exclusion constraints with time zones and cleaning buffers for arbitrary durations.
- **Parking / EV chargers:** Specific stall rows if numbered, time-bucket pools if fungible; define overstay handling.
- **GPU clusters:** Time-bucketed capacity counts plus topology-aware scheduling when jobs require NVLink/rack colocation.
- **Coupons / warehouse stock:** Bounded pools or serialized code rows checking per-user and global caps in one transaction; physical warehouse recounts can drop stock below reserved levels and open exception cases.

### 90-second recap and key numbers

**90-second spoken summary:** Each numbered seat is one row on the event's single PostgreSQL shard. A multi-seat claim acquires locks in strict global order (event lock → `event_buyers` → seats sorted by `seat_id`), checks idempotency and buyer caps, samples `clock_timestamp()` once, and commits a short-lived hold (`h7`) with a deadline. Holds expire lazily on takeover or via a `SKIP LOCKED` worker. Checkout checks every seat in the hold, moves them to `confirming` (clearing the hold deadline), saves `booking-h7` and `checkout-h7`, and waits for 3-of-5 cross-region replication before calling Fernpay. On approval, one transaction marks seats `sold` *before* capturing funds; on timeout, one transaction cancels the booking and frees the seats so late webhooks can only cancel or refund. Identical standing units use a guarded pool counter where releases decrement `taken` only after flipping `pool_holds.state` from `held` to `released`, scaling hot flash-sale rows with buckets or micro-batches. High-demand sales sit behind a fail-closed shuffled waiting room and a CDN-cached status file, while admitted shoppers view a derived, versioned seat map.

| Key quantity | Working figure |
| --- | --- |
| Stadium `e42` demand | 60k tickets (54k seats + 6k standing), 1M waiting, 20k orders (3 tickets/order) |
| Rush vs paced admission | 50,000 claims/s uncontrolled → 20 shoppers/s, ~6k concurrent (cap 12k), 60 claims/s |
| Hold timing & sell-out | 10 min countdown + 30 s grace → 99% sold in 55 min, ~5,913 max abandoned holds |
| Multi-event peak & shards | 50 Friday sales × 100 write tx/s = 5,000 write tx/s → 8 shards (~625/s each) |
| Seat map & SSE bandwidth | 13.5 KB snapshot, <= 2 s lag, 45 updates/s ≈ 24 Mb/s for 6k shoppers |
| Hot pool throughput (`sku-5`) | 50/s (20 ms sync) → 250/s (4 ms local) → 4,000/s (16 buckets) → 5,000/s (100-batch) |
| Payment outage impact | 15 min unthrottled at 9 orders/s ties up 24,300 tickets (41% of `e42`) |
| Replication & cost | 5 copies (2 east, 2 central, 1 west), quorum 3; DB ~`1.8¢`/order vs `$2.91` card fee |

**45-minute interview sequence:** (1) Clarify unit type, order size, crowd shape, payment capture, and external channels; (2) draw seat states, atomic multi-seat claim, lock order, and expiry races; (3) trace 3-tx checkout with `confirming` and late webhook defense; (4) add pools, double-release protection, and hotspot or date extensions if prompted; (5) size `e42` and add the fail-closed shuffled waiting room + derived seat map; (6) close with 5-copy failover, cost levers, team boundaries, and migration rollout.

### Check yourself

1. **Cara and Dan claim `14C` simultaneously while Dan also wants `14D`. How does the claim prevent double holds, partial holds, and deadlocks?**
<details><summary>Answer</summary>Both transactions lock requested seat rows in ascending <code>seat_id</code> order via <code>SELECT ... ORDER BY seat_id FOR UPDATE</code>, eliminating lock-order cycles. If Cara locks <code>14C</code> first, she verifies <code>available</code>, writes <code>h7</code>, and commits. Dan waits on <code>14C</code>, sees it is now <code>held</code>, skips the <code>UPDATE</code>, records <code>taken</code> in <code>hold_requests</code>, and leaves <code>14D</code> available.</details>

2. **Why persist failed claims in `hold_requests`, and why never build a payment idempotency key from `seat_id`?**
<details><summary>Answer</summary>If a failed claim is not saved, a delayed network retry of <code>pick-1</code> arriving after <code>14C</code> frees up can silently reserve the seat for a buyer who already gave up. Building a payment key from <code>seat_id</code> (<code>order-14C</code>) causes Dan's later purchase of the same seat to collide with Cara's earlier payment attempt; always derive payment keys from the unique <code>hold_id</code>.</details>

3. **How do two concurrent 4-ticket claims from the same buyer get stopped at a 4-ticket event limit?**
<details><summary>Answer</summary>Locking only seat rows fails because the two claims target different seats. Both claims first lock Dan's shared row in <code>event_buyers</code> with <code>FOR UPDATE</code>, then run the active-seat count as a separate statement. Under Read Committed, the second claim blocks until the first commits and then reads a fresh snapshot including the first 4 seats.</details>

4. **Why introduce `confirming` instead of simply re-checking the hold after Fernpay replies?**
<details><summary>Answer</summary>Re-checking after payment stops double sales, but if the hold expired mid-authorization, someone else could claim the seat, forcing cancellation or refund of an already-approved payment (7,954 times in simulation). Moving seats to <code>confirming</code> clears <code>hold_expires_at</code> so normal hold expiry cannot touch them during payment.</details>

5. **Fernpay approves `p7` at `12:31`, six minutes after `booking-h7` timed out at `12:25` and Dan bought `14C`. What happens?**
<details><summary>Answer</summary>At <code>12:25</code>, one transaction both cancelled <code>booking-h7</code> and released <code>14C</code>. When the late approval arrives at <code>12:31</code>, the handler locks <code>booking-h7</code>, sees <code>state = 'cancelled'</code>, leaves <code>14C</code> untouched (Dan keeps it), and voids <code>p7</code> (or refunds if already captured).</details>

6. **Maya's app and the expiry worker try to release standing hold `h20` (2 tickets) at the same moment. How does `pools.taken` drop only once?**
<details><summary>Answer</summary>Both transactions execute <code>UPDATE pool_holds SET state = 'released' WHERE hold_id = 'h20' AND state = 'held'</code> first, and decrement <code>pools.taken</code> in the same transaction only if 1 row changed. Only the first transaction updates 1 row; the second sees 0 rows and skips the decrement.</details>

7. **A 16-bucket pool for `sku-5` has 50 units left across buckets, and a buyer asks for 3 units. How do you avoid false sold-outs?**
<details><summary>Answer</summary>If the randomly chosen bucket lacks 3 units, scan remaining buckets (skipping cached empty ones first, then checking all before failing), and fall back to a single transaction locking multiple buckets in ascending <code>bucket</code> order, creating one <code>pool_holds</code> row per bucket used.</details>

8. **Why does the waiting room write the shuffled lobby file before assigning any positions, and what happens if the queue service goes down?**
<details><summary>Answer</summary>Persisting the <code>HMAC(seed, entry_id)</code> order before numbering guarantees crash recovery resumes with identical positions and prevents latecomers from jumping ahead of unnumbered lobby entries. On failure, the queue fails closed: existing signed pass holders keep shopping while waiting buyers pause, protecting the Booking DB from the 1M crowd.</details>

9. **Why can a hotel guarantee Zoe one uninterrupted room for Monday and Tuesday using only nightly counts, and when does that break?**
<details><summary>Answer</summary>By interval partitioning, when rooms are fungible and assigned at check-in, peak nightly occupancy equals the rooms required, so at least one unpinned room is always free for the guest's full stay (avoiding the 8% fragmentation loss of eager room assignment). It breaks if some stays are pre-pinned to specific physical rooms inside the same pool.</details>

10. **In multi-shard `trip-5` (`f1` + `f2`), why must an early `cancel` arriving at `f2` kill a still-`held` `h52`?**
<details><summary>Answer</summary>Because network messages can reorder: if <code>cancel</code> ignores a still-<code>held</code> row, the delayed <code>prepare</code> arriving moments later will promote <code>h52</code> to <code>confirming</code> after the Trip Shard already gave up, leaving the seat permanently stuck (155 stuck seats in simulation).</details>

11. **After `east` fails, why is losing Dan's local-commit hold `h9` on `14D` safe while losing `booking-h7`'s checkout commit is unacceptable?**
<details><summary>Answer</summary>Nothing outside the database depends on <code>h9</code>; on the new primary <code>14D</code> is available, and Dan's checkout naming <code>h9</code> is rejected without calling Fernpay. Checkout triggers an external card call, so losing its record creates orphaned payments the new primary cannot track or cancel.</details>

### Mistakes that cost points

- Checking availability in a `SELECT` and updating in a second statement, or holding a DB transaction open during payment.
- Trusting Redis or the derived seat map as the authoritative decision on who owns a seat.
- Skipping `confirming` (letting holds expire mid-payment) or releasing seats without cancelling the booking in the same transaction.
- Collecting payment before committing `seats.state = 'sold'`, or starting a new payment while the previous result is still unknown.
- Omitting `updated_rows == seat_count` at checkout, omitting `event_buyers` serialization for buyer caps, or locking rows in inconsistent order.
- Decrementing `pools.taken` without gating on `pool_holds.state`, or returning `sold_out` without reclaiming expired holds or checking other buckets.
- Failing the waiting room open during an outage, or sharding a single event before measuring its actual database write load.
- Pre-assigning physical hotel rooms at booking time, letting participant shards time out `confirming` seats in 2PC, or skipping cross-region sync before external calls.

---

## 14. Related notes and references

- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md) and [Concurrency Control](../06-consistency/02-concurrency-control.md): Read Committed snapshots, row locks, and deadlock prevention.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): two-phase commit, sagas, and the transactional outbox.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) and [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md): claim keys and payment recovery.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): quorum failover and controller leases.
- [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md), [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md), and [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): partial indexes, hot rows, and event sharding.
- [Payments and Ledgers](14-payments-and-ledgers.md): Cara's payment `p7`, unknown card outcomes, refunds, and double-entry ledgers.
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): live seat-map fanout and reconnect handling.
- [Redis in a System Design](../13-redis/09-redis-in-a-system-design.md): why Redis handles traffic shaping, not inventory authority.
- PostgreSQL 18 docs: [Read Committed](https://www.postgresql.org/docs/18/transaction-iso.html#XACT-READ-COMMITTED), [Locking Clauses](https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE), [Current Date/Time](https://www.postgresql.org/docs/18/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT), [Function Volatility](https://www.postgresql.org/docs/18/xfunc-volatility.html), [Range Exclusion Constraints](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT), [`synchronous_commit`](https://www.postgresql.org/docs/18/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT), and [Synchronous Replication](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION-HA).
- Shopify Engineering (2026), [We replaced Redis with MySQL for inventory reservations, and it scaled](https://shopify.engineering/scaling-inventory-reservations).
- Ticketmaster, [Taylor Swift: The Eras Tour Onsale Explained](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/) (2022) and [How a Ticketmaster Queue Works](https://blog.ticketmaster.com/how-ticketmaster-queue-works/).
- Queue-it, [Why First-In-First-Out Queuing Isn't (Always) The Answer](https://queue-it.com/blog/first-in-first-out-randomization); Cloudflare, [How Waiting Room makes queueing decisions](https://blog.cloudflare.com/how-waiting-room-queues).
- OWASP Automated Threats: [Denial of Inventory (OAT-021)](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-021_Denial_of_Inventory.html) and [Scalping (OAT-005)](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-005_Scalping.html).
- UW CSE 421, [Greedy Algorithms & Interval Partitioning](https://courses.cs.washington.edu/courses/cse421/23au/lectures/lecture05-greedy.pdf); Biró, Hujter, and Tuza (1992), [Precoloring Extension](https://portal.mardi4nfdi.de/wiki/Item:Q1198648).
