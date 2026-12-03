# Ticket and Inventory Reservation (Ticketmaster, Airbnb)

Stagefern sells tickets for theatres and stadiums. This note uses two of its events:

- A theatre show, `e7`. Cara and Dan both want seat 14C, which costs $30.00. The theatre is merchant `m9`.
- A stadium show, `e42`. It has 60,000 tickets. Sales start at 10:00, and a million people are waiting.

Each seat can be sold to only one person. The theatre show explains how Stagefern makes sure of that, even when messages arrive late or a server stops. The stadium show adds the crowd.

![Left: Cara's and Dan's requests both read seat 14C as available, then both save their own hold, so both are told they have the seat. Right: each request runs one conditional update. Cara's locks the row and changes 1 row. Dan's waits, checks the new row, finds it held and changes 0 rows.](assets/scarce-resource-reservation/01-one-seat.svg)

Suppose the booking service reads seat 14C, sees that it's available, and then saves the buyer. Cara's and Dan's requests can both read the seat before either of them saves anything. Both see `available`, both save, and both people are told they have the seat.

A **conditional update** checks the seat and changes it in one statement:

```sql
UPDATE seats
   SET state = 'held', hold_id = 'h7', hold_expires_at = now() + interval '10 minutes'
 WHERE event_id = 'e7' AND seat_id = '14C' AND state = 'available';
```

The database locks the row before changing it. If Cara's update gets the lock first, Dan's waits. After Cara's commits, the database checks Dan's condition against the new version of the row. The seat is now `held`, so Dan's update changes 0 rows, and Dan is told that the seat is taken. Cara's update changed 1 row, so Cara has it.

Cara still needs a few minutes to pay. A database transaction that stayed open that long would keep the row locked and use up a connection. If the connection dropped, the database would cancel the transaction. Instead, the update saves a **hold**, `h7`, with a deadline, and commits straight away. If Cara hasn't started to pay by then, someone else can take the seat.

When Cara presses Pay, the seat moves from `held` to `confirming`. A `confirming` seat has no hold deadline, so it can't go to someone else in the middle of a payment. Fernpay handles the payment, which is `p7` in [Payments and Ledgers](14-payments-and-ledgers.md). Stagefern runs the theatre's booking system, so it makes the calls that note describes as coming from the theatre. It asks Fernpay to reserve $30.00 on Cara's card, marks the seat as sold, and then asks Fernpay to collect the money.

The rest of the note builds on this. It covers tickets without seat numbers, busy counters, the queue for `e42`, and bookings for dates and times. It also covers trips with two flights, cancellations, overbooking, other sales channels, and losing a region.

---

## 1. The trap, the invariants, and the recognition signal

### The trap

A common first answer locks the seat in Redis for 10 minutes, calls Stripe, and marks the seat as sold when the payment webhook arrives. It leaves six problems:

- The lock can expire during the payment, and someone else can take the seat. Either the seat is sold twice, or someone has paid for nothing and needs a refund.
- A late webhook can mark a seat as sold after it has gone to someone else.
- A Redis failover can lose a lock it has already confirmed. Two people can then pay for the same seat.
- Tickets without seat numbers share a counter. If the same hold is released twice, its tickets are added back twice and sold twice.
- With a million people trying to buy 60,000 tickets, almost every request fails. People try again, which adds more load.
- If the queue lets everyone in when it fails, the booking system fails next.

### The invariants

1. A seat belongs to at most one active hold or booking.
2. For tickets without seat numbers, a request can't take the number used above its limit. The number used always equals the total in active holds and bookings.
3. Only the current hold can change its seat. A late request, job or payment result for any other hold changes nothing.
4. An order gets every seat in its hold, or none of them.
5. Money is collected only after the seats are saved as sold to that booking. After a booking is cancelled, a payment can only be cancelled or refunded.
6. No seat is unavailable without a reason. Every hold has a deadline, and every unfinished booking has a job that checks on it.

Three rules keep these true:

- **Check and change together.** Make the decision in the same transaction as the change, after locking the rows.
- **Name the hold.** Every later step must match the hold's id. `h7` can't change a seat that now belongs to `h8`.
- **Save before you act.** Commit first, then ask for a payment, send a ticket or start a refund. If the database needs to fail over, the record must already be safe in a second region (section 24).

> [!IMPORTANT]
> The row lock and the hold id stop two people from getting the same seat. The clock only decides when a hold ends. If the database's clock is wrong, a hold can end too early or too late, but the seat still can't be sold twice.

### The recognition signal

There's a limited amount of something, several people can ask for it at once, and the person who gets it needs time to finish. "Design Ticketmaster", "design a flash sale" and "design a hotel booking system" are typical prompts.

| If the prompt is mainly about | Use |
| --- | --- |
| Charging a card or tracking money | [Payments and Ledgers](14-payments-and-ledgers.md) |
| Finding a nearby driver and giving the driver to one rider | [Ride Matching](04-ride-matching.md), which uses the same kind of claim |
| Searching hotels or events | [Read-Heavy Feeds](02-read-heavy-feeds.md) and [Inverted Index](../09-specialized-structures/03-inverted-index.md) |
| Matching buyers and sellers by price | An exchange (6.3 in [Problem Patterns](../12-curriculum/04-problem-patterns.md)) |
| Letting people edit the same thing together | [Collaborative Editing](09-collaborative-editing.md), where both changes should usually survive |
| Limiting requests over time | [Distributed Rate Limiter](01-distributed-rate-limiter.md) |

---

## 2. Requirements

### Functional

- Show which seats and tickets are available.
- Let buyers choose seats, or ask for the best seats together. Sell tickets without seat numbers too.
- Hold the tickets for 10 minutes while the buyer pays. Put them back on sale if the buyer leaves.
- Sell the whole order or none of it.
- Limit how many tickets each buyer can have for an event.
- Let buyers cancel or change their tickets. Offer returned tickets to a waitlist.
- Run a fair queue for popular sales.

### Non-functional

- Correctness: the invariants hold through crashes, repeated requests and failovers.
- Availability: if the booking database is down, there are no new holds or sales. People can still see the latest saved seat map.
- Latency: for someone who's been let in, a hold takes less than 300 ms at p99.
- Freshness: the seat map is at most 2 seconds behind. Expired seats are back on sale within 5 seconds.
- Fairness: everyone who joins before 10:00 has the same chance of each place in the queue.
- Durability: losing a region doesn't lose a sale or a payment request. It can lose holds made moments before.
- Recovery: sales start again within 1 minute after a region fails.

Ticketmaster's sale for Taylor Swift's Eras Tour in November 2022 shows the scale. It got [3.5 billion requests](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/), four times its previous peak, and sold more than 2 million tickets that day. Ticketmaster slowed some sales and delayed others to keep its systems working. Errors while checking presale codes also made some buyers lose tickets they had already chosen. Section 13 covers how to avoid that.

### What not to build (S4)

- Payments. Fernpay handles them, along with refunds, disputes and settlement.
- Event search. It can be out of date, so a claim never relies on it.
- A separate lock service. The seat's row already decides who has it, so a second lock would be another thing to keep in sync.
- Shards within one event. Section 4 shows that one database can handle even `e42`.
- A worldwide database that accepts writes for a seat in several regions. Each seat needs one place to decide who gets it.
- Software to detect bots. Buy it, and use its results when people join the queue.
- Pricing. A hold saves the price the buyer was shown, so later price changes don't affect it.

---

## 3. Clarifying questions (S5)

Ask three or four, then commit to a design.

| Question | What the answer changes |
| --- | --- |
| Does the buyer get a specific item, or any one of many? | A specific seat has its own row. Identical items can share a counter (section 6). |
| Can one order include several items or dates, or items from different companies? | Items in one database can be claimed in one transaction. Others need the steps in section 19. |
| How many people will try to buy at the same moment? | A steady flow needs only the booking service. A big sale also needs a queue (section 16). |
| Does it have to be first come, first served? | A lottery avoids the rush (section 16). |
| How long do buyers need to pay? When does the hold start? | This sets the hold length, and how many seats are waiting for buyers who won't pay (section 12). |
| Can we reserve money on a card first and collect it later? | If not, a late payment can take money from someone whose booking is cancelled (section 13). |
| Is overbooking allowed, and what happens to people who can't be given a place? | This sets the sales limit. Some limits can never be raised (section 21). |
| Who else sells the same tickets or rooms? | Other systems may make sales before we hear about them (section 22). |
| What can we lose if a region fails? | This decides which commits wait for another region (section 24). |

This note assumes that buyers get specific seats or standing tickets, and the buyer who claims a seat first gets it. Tickets aren't overbooked. Stagefern can reserve money on a card before collecting it. Losing a region must not lose a sale or a payment request.

---

## 4. Sizing

These estimates are for `e42`, the hardest sale. The shares and rates are assumptions, so replace them with your own measurements.

```text
Tickets      60,000 = 54,000 numbered seats + 6,000 standing tickets
People       1,000,000 waiting at 10:00
Order size   3 tickets, so 20,000 orders. At most 2% of people can buy.
```

Ticketmaster says buyers with presale codes [buy about 3 tickets each](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/).

### Without a queue

If each person makes three claims in the first minute, that's 50,000 a second. The sale needs only 20,000 successful orders in total, so nearly all of those claims fail. If everyone also reloads a 13.5 KB seat map every 5 seconds, that's 200,000 requests and 21.6 Gb a second. The seat map is easy to cache, but every claim needs the database.

### With a queue

Suppose 60% of the people who are let in hold tickets, and 75% of those holds are paid for. Then 45% of them buy:

```text
People to let in        20,000 / 45%             = 44,444
At 20 people a second   44,444 / 20              = 37 minutes
Shopping at once        20/s × 300 s on average  = 6,000. The limit is 12,000.
Claims                  20/s × 3 tries each      = 60/s
Holds                   20/s × 60%               = 12/s, or 36 tickets/s
Paid orders             20/s × 45%               = 9/s
```

More than 950,000 people never reach the seat map. The queue should tell them as soon as everything is sold, so they don't keep waiting.

Some people aren't there when their turn comes. If only 70% are, letting in 20 people a second means calling about 29 positions a second. The sale calls about 63,500 positions in total.

### Hold length

A buyer who leaves after making a hold can keep the tickets off sale until it ends. This simulation uses the numbers above and runs until 99.9% of the tickets are sold. It includes a 30-second grace period (section 12):

| Countdown | 99% sold after | 99.9% sold after | Most tickets held by people who leave |
| --- | ---: | ---: | ---: |
| 5 minutes | 45 minutes | 53 minutes | 3,147 |
| 10 minutes | 55 minutes | 70 minutes | 5,913 |
| 15 minutes | 65 minutes | 94 minutes | 8,637 |

With a 10-minute countdown, up to 10% of the tickets are waiting on people who won't buy them. Ticketmaster says a stadium show usually takes [about an hour](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/) to sell, which is close to this result.

### Queue and seat map

```text
Joining          1,000,000 over 30 minutes = 556/s
                 If half join in the last minute, that's 8,333/s
Positions        1,000,000 writes at 50,000/s = 20 s
                 1,000,000 reads over 30 s    = 33,333/s
Queue status     one 500-byte file from the CDN, checked every 10 s
                 = 100,000 requests/s, 360M an hour and 180 GB an hour
Seat map         54,000 seats × 2 bits = 13.5 KB
Map updates      36 held + 9 released = 45 changes/s, or about 500 bytes/s per viewer
                 6,000 viewers   = 24 Mb/s
                 1,000,000 viewers = 4 Gb/s
```

The queue status is the same for everyone, so the CDN can answer almost all of those requests. Only shoppers get live map updates (section 17).

### Database

Each sale needs about 100 write transactions a second. That's 60 for claims, about 27 for checkouts (9 orders × 3 transactions), and the rest to release holds. Suppose 50 big sales start at 10:00 on a Friday:

```text
Write transactions   50 sales × 100 = 5,000/s
Planning limit       1,000/s on each shard, set from load tests
Shards               at least 5. Use 8, or 625/s each, if the sales are spread evenly.
```

Stagefern also sells 120 million tickets a year. That's an average of only about 4 a second, so size the system for peaks in sales. It puts 150 million tickets on sale a year:

```text
Seat rows    150M × 300 bytes  =  45 GB a year
Orders        40M × 3 KB       = 120 GB a year
Kept online  2 years           = 330 GB per copy, or 1.65 TB for five copies
```

The database is small. Shards stop one busy sale from slowing down the others, and no event needs more than one of them.

### A flash sale

Shoe `sku-5` has 100,000 identical pairs, and 1,000 people are let in each second. Each claim updates the same row:

| How claims are saved | Claims a second on that row | Time to claim 100,000 pairs |
| --- | ---: | ---: |
| Row locked for 20 ms while the commit waits for another region | 50 | 33 minutes |
| Row updated last, with a commit that doesn't wait for another region (4 ms) | 250 | 6.7 minutes |
| 16 rows, each with part of the stock | 4,000 in total | 100 seconds |
| Groups of 100 claims, each locking the row for 20 ms | 5,000 | 100 seconds |

In the last two cases, the row isn't the limit. Only 1,000 people are let in each second, so the sale takes 100 seconds. Every buyer needs the same row, so it's far busier than any seat in `e42`. Section 15 explains the options, and section 24 explains when a commit doesn't need to wait.

### A payment outage

`e42` gets about 9 checkouts a second, each for 3 tickets. If payments stop for 15 minutes but people keep starting checkouts, 24,300 tickets are stuck in `confirming`. That's 41% of the stadium. Stop letting people in when payments fail or slow down (section 16).

---

## 5. API and access patterns

Cara's app asks for a hold:

```http
POST /v1/holds
Authorization: Bearer <Cara's session>
Idempotency-Key: pick-1

{"event": "e7", "seats": ["14C"]}
```

For an event with a queue, such as `e42`, the request also needs a shopping pass (section 16). A successful response is `201` with `{"hold": "h7", "expires_in": 600, "total": 3000, "currency": "USD"}`. If someone else has any of the seats, the response is `409`, and lists them. `expires_in` is a number of seconds, because the clock on Cara's phone may be wrong. Stagefern keeps the hold for 30 seconds longer than the countdown, so a request sent at the last moment still has time to arrive.

| Call | What it does |
| --- | --- |
| `POST /v1/events/e42/queue` | Joins the queue |
| `GET /v1/events/e42/queue/status` | Returns a public file with the latest position called and the state of the sale |
| `POST /v1/events/e42/passes` | Exchanges a called position for a shopping pass |
| `GET /v1/events/e42/seats` | Returns the seat map and its batch number. `/seats/updates` sends live changes. |
| `POST /v1/holds` | Holds chosen seats, the best seats together or standing tickets |
| `DELETE /v1/holds/h7` | Releases a hold early |
| `POST /v1/holds/h7/checkout` | Creates `booking-h7` and starts its payment |
| `GET /v1/bookings/booking-h7` | Returns the booking's state and tickets |
| `POST /v1/bookings/booking-h7/cancel` | Cancels the booking, if the rules allow it |

Instead of `seats`, a hold can ask for `"best": {"quantity": 3, "price_level": "A"}` or `"pool": "standing", "quantity": 2`.

### Keys and repeated requests

The client creates an `Idempotency-Key` when the buyer asks for tickets. It saves the key and uses it for every retry. [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) covers the details. Stagefern has four rules:

- A key belongs to one buyer, one event and one type of request. Stagefern also saves a hash of the request, and rejects the key if it's used for something different.
- Failed claims are saved too. Suppose Cara tries for 14C, finds that it's taken, and gives up. Without a saved result, a late copy of that request could hold the seat after it becomes available. Cara wouldn't know, and nobody else could buy it until that hold ended. If Cara tries again, the app uses a new key.
- There's one booking for each hold. Its id comes from the hold, so two checkout requests for `h7` both return `booking-h7`. The first payment key is `checkout-h7`, and Fernpay gets `booking-h7` as the order reference.
- **Never make a payment key from the seat number.** If the key were `order-14C` and the seat were later sold to Dan, Dan's request would match Cara's old payment.

If the app loses its key, it creates a new one. If every seat it asks for is already in one of Cara's active holds, Stagefern returns that hold.

### Access patterns

| Request | How it finds the data | What it needs |
| --- | --- | --- |
| Claim seats | `(event_id, seat_id)` | locked rows on the primary |
| Repeat a claim | `(event_id, buyer_id, client_key)` | the saved result |
| Check the buyer's limit | `(event_id, buyer_id)` | a locked row for the buyer, then a count |
| Start a checkout | `(event_id, hold_id)` | every seat in the hold, locked |
| Take standing tickets | `(event_id, pool_id, bucket)` | the limit checked in the update |
| Find expired holds | an index on `hold_expires_at` | only rows that are still held |
| Match a payment result | `booking_id` | the locked booking |
| Show the seat map | the map server's memory, then the CDN | data up to 2 seconds old |
| Check the queue | one public file for each event | data up to 10 seconds old |

---

## 6. How to store inventory

Start with what the buyer is promised. If it's a specific seat, each seat needs its own row. If it's any one of many identical items, a row with a count is enough.

![Four ways to store inventory. Seats: one row per seat, and 14C is held by h7. Pool: one row with a limit of 6,000 and 5,998 taken. Nights: one row per room type and night, with 2 rooms and 1 booked on Monday and Tuesday. Times: one row per booking, with a rule that bookings for the same room can't overlap.](assets/scarce-resource-reservation/03-storage-shapes.svg)

| What the buyer gets | Store | To claim it | Example |
| --- | --- | --- | --- |
| A specific item | one row for each item | change the row if it's free | seat 14C |
| Any of many identical items | one **pool** row with a limit and the number taken | add to `taken`, up to the limit | standing tickets, `sku-5` |
| Any room of one type, for several nights | one row for each room type and night | add 1 to every night, or change none of them | hotels (section 18) |
| A specific item, starting and ending at any time | one row for each booking, with a rule against overlaps | insert it if nothing overlaps | meeting rooms (section 18) |
| A seat for part of a train trip | one row for each seat, with a bit for each part of the route | set the bits if none of them are set | trains (section 18) |

**Promise as little as the product allows.** A hotel that promises "a double room" can count rooms for each night and choose one at check-in. If it promises room 201, it must find nights when that exact room is free. In a simulation, choosing a room when each stay was booked blocked 8% of the stays that the counts would have allowed (section 18).

Choose one of these as the truth for each type of item. A seat map might also show "320 seats left", but that number is a copy that can be out of date. Claims don't use it.

---

## 7. Source of truth

| Fact | Where the truth is |
| --- | --- |
| Who has seat 14C, and until when | The seat's row: its state, hold id and deadline |
| How many standing tickets are taken | The pool's row, changed in the same transaction as each hold |
| Whether a hold on standing tickets is still active | Its row in `pool_holds` |
| What Cara asked for, and the result | The saved hold request |
| The price, and whether an order is being paid, paid or cancelled | The booking |
| What Stagefern asked Fernpay to do | Payment steps, saved before each call |
| Whether Cara's card was charged | Fernpay and its providers. Stagefern keeps the result, but doesn't decide it. |
| Whether a ticket can be used | The ticket's row |
| Someone's place in the queue | The queue's record, which is also in a signed token |

> [!WARNING]
> Never decide a claim from a seat map, cache, search result, queue pass or payment webhook. They can all be out of date. Only the locked rows in the booking database can give someone a seat.

---

## 8. Derived views

These can be rebuilt:

- The seat map and counts, built from changes to seats and pools (section 17).
- The queue status file, built from the queue's saved state.
- Event search, including whether an event has tickets left.
- Ticket emails and wallet passes. They show a ticket that's stored in the database. If one is sent twice, it's still the same ticket.
- Reports for venues, finance and fraud teams.

Services save events in an **outbox** table in the same transaction as the change, and a separate process copies them to Kafka. It can send an event more than once, so each consumer saves the event id with its own change. [Distributed Transactions](../06-consistency/03-distributed-transactions.md#15-the-transactional-outbox) explains this in detail.

Expired holds don't need a separate timer service. Their deadlines are in the database, and a small index finds them.

---

## 9. Key design

Each shard stores all of these rows for its events, so one transaction can change a seat, its booking and its payment steps. Stagefern uses PostgreSQL at Read Committed, the default isolation level. Only the indexes needed for this note's steps are shown.

### Events, seats and hold requests

```sql
CREATE TABLE events (
  event_id      text PRIMARY KEY,
  state         text NOT NULL CHECK (state IN ('scheduled', 'on_sale', 'paused', 'moving', 'moved', 'cancelled')),
  has_waitlist  boolean NOT NULL DEFAULT false,
  max_per_buyer int NOT NULL
);

CREATE TABLE seats (
  event_id        text   NOT NULL,
  seat_id         text   NOT NULL,            -- '14C'
  price_level     text   NOT NULL,
  allocation      text   NOT NULL,            -- who can buy it: 'public', a presale or a partner
  state           text   NOT NULL
                  CHECK (state IN ('available', 'held', 'confirming', 'sold', 'blocked')),
  hold_id         text,                       -- 'h7'
  buyer_id        text,
  hold_expires_at timestamptz,
  version         bigint NOT NULL DEFAULT 0,  -- goes up with each change, for the seat map
  PRIMARY KEY (event_id, seat_id),
  CHECK ((state IN ('available', 'blocked')) = (hold_id IS NULL)),
  CHECK ((state = 'held') = (hold_expires_at IS NOT NULL))
);
CREATE INDEX seats_by_hold   ON seats (event_id, hold_id)  WHERE hold_id IS NOT NULL;
CREATE INDEX seats_by_buyer  ON seats (event_id, buyer_id) WHERE buyer_id IS NOT NULL;
CREATE INDEX seats_to_expire ON seats (hold_expires_at)    WHERE state = 'held';

CREATE TABLE hold_requests (
  event_id     text    NOT NULL,
  buyer_id     text    NOT NULL,
  client_key   text    NOT NULL,              -- 'pick-1'
  request_hash bytea   NOT NULL,
  result       text    NOT NULL,              -- held, taken, none_now, sold_out or over_limit
  hold_id      text    UNIQUE,                -- only if the result is 'held'
  seat_count   int     NOT NULL DEFAULT 0,    -- how many seat rows the hold must still have
  pool_rows    int     NOT NULL DEFAULT 0,    -- how many pool_holds rows it must still have
  total_cents  bigint,                        -- the price the buyer was shown
  currency     char(3),
  PRIMARY KEY (event_id, buyer_id, client_key)
);

CREATE TABLE event_buyers (                   -- locked while checking a buyer's limit
  event_id text NOT NULL,
  buyer_id text NOT NULL,
  PRIMARY KEY (event_id, buyer_id)
);
```

A deadline is stored only on rows with the state `held`. Moving a seat to `confirming` clears it, so nothing can expire that seat by mistake. The check constraint makes sure of this.

### Pools

```sql
CREATE TABLE pools (
  event_id   text NOT NULL,
  pool_id    text NOT NULL,                   -- 'standing'
  bucket     int  NOT NULL DEFAULT 0,         -- above 0 only if the pool is split (section 15)
  sell_limit int  NOT NULL CHECK (sell_limit >= 0),
  taken      int  NOT NULL CHECK (taken >= 0),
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

`taken` must always equal the total `quantity` of the pool's rows that are `held`, `confirming` or `sold`. There's deliberately no check that `taken` stays within `sell_limit`. Every request checks it, but the limit can be lowered after tickets have been sold. A partner can also report a sale that has already happened (section 22). The database has to record both.

### Bookings, payment steps and tickets

```sql
CREATE TABLE bookings (
  booking_id    text PRIMARY KEY,             -- 'booking-h7'
  hold_id       text NOT NULL UNIQUE,
  event_id      text NOT NULL,
  buyer_id      text NOT NULL,
  state         text NOT NULL
                CHECK (state IN ('authorizing', 'capturing', 'paid', 'cancelled')),
  total_cents   bigint NOT NULL,
  currency      char(3) NOT NULL,
  confirm_by    timestamptz NOT NULL          -- the deadline for approving the payment
);

CREATE TABLE payment_steps (
  client_key    text PRIMARY KEY,             -- 'checkout-h7' or 'capture-h7'
  booking_id    text NOT NULL REFERENCES bookings,
  step          text NOT NULL CHECK (step IN ('authorize', 'capture', 'cancel', 'refund')),
  request       jsonb NOT NULL,
  payment_id    text,                         -- 'p7', once Fernpay replies
  state         text NOT NULL CHECK (state IN ('pending', 'succeeded', 'failed')),
  next_check_at timestamptz                   -- null when finished
);
CREATE INDEX payment_steps_to_check ON payment_steps (next_check_at) WHERE state = 'pending';

CREATE TABLE tickets (
  ticket_id  text PRIMARY KEY,
  booking_id text NOT NULL REFERENCES bookings,
  event_id   text NOT NULL,
  seat_id    text,                            -- null for standing tickets
  owner_id   text NOT NULL,
  state      text NOT NULL CHECK (state IN ('valid', 'used', 'void'))
);
CREATE UNIQUE INDEX one_live_ticket_per_seat ON tickets (event_id, seat_id)
  WHERE state IN ('valid', 'used');
```

The seat's row already prevents a double sale. `one_live_ticket_per_seat` is a second check that also catches mistakes in an admin tool or a repair script. A unique index ignores rows with a null `seat_id`, so it doesn't limit standing tickets. For those, compare the number of tickets issued with each hold's quantity.

### What each id protects

| Id | Example | Stops |
| --- | --- | --- |
| Client key | `pick-1`, for one buyer and event | a repeated claim holding more tickets |
| Hold id | `h7` | an old request or job changing a seat that now has a different hold |
| Booking id | `booking-h7`, made from the hold id | two bookings for one hold |
| Payment key | `checkout-h7`, `capture-h7` | a repeated payment step running twice |
| Ticket id | one for each ticket | a repeated event sending a different ticket |
| Seat version | a number that goes up with each change | an old update replacing a newer one on the map |

### Lock order

Every transaction takes the locks it needs in this order. It skips any it doesn't need:

1. The event's shared lock, used to pause a sale (section 26).
2. The buyer's row in `event_buyers`.
3. The booking.
4. Seats, in `seat_id` order.
5. `pool_holds` rows, in `(hold_id, pool_id, bucket)` order.
6. Pools, in `(pool_id, bucket)` order.

Jobs that release expired holds use `SKIP LOCKED`, so they never wait for a seat or hold that someone else is using. They can wait for the event lock, which comes first, or a pool, which comes last. In a simulation where claims and checkouts locked seats in the order the buyer chose them, there were 29,032 deadlocks in 5,000 runs. Locking them in order avoided all of them. A single `UPDATE` with several seat ids doesn't promise any lock order. To control it, first run `SELECT ... ORDER BY seat_id FOR UPDATE`. A seat's id never changes, so a wait can't change that order.

### Choosing a database

| Database | What to know |
| --- | --- |
| PostgreSQL or MySQL | One transaction can change seats, bookings, payment steps and the outbox. This note uses PostgreSQL. |
| DynamoDB | A transaction can change [up to 100 items](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html), each with a condition. Expired items are deleted [within a few days](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html), so claims must check the deadline themselves. One partition handles [up to 1,000 write units a second](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-partition-key-design.html), so a busy counter still needs to be split. |
| Spanner or CockroachDB | They keep copies in several regions and can change rows on several shards in one transaction. A busy row is still busy, and each commit waits for other copies. |
| Redis | It's fast enough for a queue or to limit requests. It can [lose a write it has confirmed](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/#write-safety), so it can't be the only record of who has a seat (section 12). |

---

## 10. Baseline architecture

![Buyers reach the CDN, which serves the queue status and seat map. The queue service issues shopping passes. The API checks passes and limits requests, then calls the booking service, which owns seats, holds, bookings, payment steps and tickets on eight database shards. A payment worker calls Fernpay. Change events feed the map server, emails and wallet passes, and search and reports. Workers release expired holds and check unfinished payments.](assets/scarce-resource-reservation/02-architecture.svg)

- The CDN serves event pages, the queue status and the saved seat map.
- The queue service adds people to the queue, calls positions and issues shopping passes. It has its own database, so a busy queue can't slow down bookings.
- The API checks who's signed in and limits requests for each event. If the event has a queue, it also checks the shopping pass. A pass lets someone try to buy tickets, but doesn't hold any for them.
- The booking service is the only service that changes seats, holds, bookings, payment steps and tickets. All of them for one event are on the same shard. The event id chooses the shard, and big sales are placed on separate shards in advance.
- Workers release expired holds, send payment steps and check unfinished ones. They all use the same transactions as the API.
- The map server builds the live seat map from changes in the database.
- Consumers send tickets, update search and fill reports from the event stream.

Some designs put seats and checkout in separate services, each with its own database. Starting a checkout changes the seat, creates the booking and saves the first payment step. With two databases, a crash between the changes could leave a seat in `confirming` with no booking to release it. Here, one service owns all three, so one transaction can change them together. Fernpay is separate, so saved payment steps and their keys connect the two.

### Following Cara's booking

1. Cara's app asks for seat 14C with the key `pick-1`. The API checks that Cara is signed in. `e7` has no queue, so Cara doesn't need a pass.
2. The booking service locks Cara's `event_buyers` row and the seat, saves `h7` and the result, and commits (section 11).
3. Cara presses Pay. The booking service moves the seat to `confirming`, and saves `booking-h7` and `checkout-h7` in one transaction. Then it calls Fernpay (section 13).
4. Fernpay authorizes $30.00 on Cara's card. In one transaction, the booking service marks the seat as sold and saves `capture-h7`. Then it asks Fernpay to collect the money.
5. Once the money has been collected, one transaction marks the booking as paid, creates the ticket and adds an outbox event. Consumers send the email and wallet pass.

### Latency budget

These are typical times for a hold, not p99 times:

| Step | Time |
| --- | ---: |
| TLS, the API's checks and the request limit | 10 ms |
| About ten database statements, at 1 ms each | 10 ms |
| The commit, including a copy in another region | 15 ms |
| Sending the response | 5 ms |
| **Total** | **about 40 ms** |

The 300 ms p99 limit leaves room for slow networks, lock waits and failed attempts at best-available seats. A request waits at most 100 ms for any one row lock. It also has a limit on its total time, because each lock wait can add to the total. Checkout takes longer, because the card networks and banks have to reply. The app shows "processing" and checks the booking until there's a result.

---

## 11. Claiming numbered seats

Cara asks for 14C. At the same time, Dan asks for 14C and 14D. Dan should get both seats or neither. If Dan got only 14D, Dan's group would be one seat short, and nobody else could buy 14D until the hold ended.

![Cara's request and Dan's request run at the same time. Cara locks 14C, sees that it's available, saves h7 and commits. Dan waits for 14C, then locks 14C and 14D. Dan sees that 14C is held, saves the result taken and changes neither seat, so 14D stays available.](assets/scarce-resource-reservation/04-claim.svg)

### One transaction

This is Dan's claim. Cara's is the same, but with one seat:

```sql
BEGIN;
SET LOCAL lock_timeout = '100ms';

-- 1. Make sure that sales are open, and that nobody can pause them before this commits (section 26)
SELECT pg_advisory_xact_lock_shared(:event_lock);
SELECT state, has_waitlist, max_per_buyer
  FROM events WHERE event_id = 'e7';                         -- state must be 'on_sale'

-- 2. Handle one claim at a time for this buyer
INSERT INTO event_buyers VALUES ('e7', 'dan') ON CONFLICT DO NOTHING;
SELECT 1 FROM event_buyers WHERE event_id = 'e7' AND buyer_id = 'dan' FOR UPDATE;

-- 3. If this key has been used before, return its saved result, or reject a different request
SELECT request_hash, result, hold_id FROM hold_requests
 WHERE event_id = 'e7' AND buyer_id = 'dan' AND client_key = 'pick-2';

-- 4. Count the buyer's numbered seats. Add their standing tickets from pool_holds.
--    If the claim would go over the limit, save 'over_limit' and commit.
SELECT count(*) FROM seats
 WHERE event_id = 'e7' AND buyer_id = 'dan'
   AND (state IN ('confirming', 'sold') OR (state = 'held' AND hold_expires_at > now()));

-- 5. Lock the seats in order, then read the time once
SELECT seat_id, state, allocation, hold_expires_at FROM seats
 WHERE event_id = 'e7' AND seat_id IN ('14C', '14D')
 ORDER BY seat_id FOR UPDATE;
SELECT clock_timestamp();                                    -- saved as :now

-- 6. Update both seats if both rows were found, Dan can buy them, and each one is 'available',
--    or 'held' with hold_expires_at <= :now and no waitlist. Otherwise, skip this update.
UPDATE seats
   SET state = 'held', hold_id = 'h8', buyer_id = 'dan',
       hold_expires_at = :now + interval '10 minutes 30 seconds', version = version + 1
 WHERE event_id = 'e7' AND seat_id IN ('14C', '14D');

-- 7. Save the result: 'held' with h8, the two seats and the price, or 'taken'
INSERT INTO hold_requests ...;
COMMIT;
```

In this example, Cara locks 14C first. Dan's step 5 waits, then finds that 14C is held. Dan's claim skips step 6, saves `taken` and commits. Nothing changes on either seat, so 14D is still available.

Three details matter:

- The claim checks the seats after locking them. The check and update both use locked rows, so nobody can change the seats in between. If the claim read the seats first and saved them later, it could replace another buyer's hold or even a sale. In a simulation, that happened 65,003 times in 5,000 runs, and 45 seats were sold twice. The version above did neither.
- It reads the time once, after locking the seats. `now()` is when [the transaction started](https://www.postgresql.org/docs/18/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT), which could be before a long wait for a lock. `clock_timestamp()` is the actual time, but PostgreSQL works it out separately for each row. If the update used it directly, two seats in one hold could get slightly different deadlines.
- It locks seats in order. If Cara locks 14C and then 14D, while Dan locks 14D and then 14C, each can end up waiting for the other. This is a **deadlock**, and PostgreSQL ends it by cancelling one of the transactions.

A short conditional update is enough for one seat when there's nothing else to check. A claim needs the locks when it has several seats, a buyer limit or another rule to check first.

### Lost replies and repeated requests

Suppose Cara's hold commits, but the reply is lost. The app sends `pick-1` again, and Stagefern returns the saved `h7` with the time that's left. If `h7` has ended, it says so. It never starts a new hold for an old key.

If the connection drops while the service is committing, it doesn't know whether the commit worked. It looks up the key. If the result is there, the commit worked. If not, the service sends the whole transaction again with the same key. The `event_buyers` lock makes the second attempt wait if the first is still running.

It's also safe to repeat a transaction that PostgreSQL cancels because of a deadlock or lock timeout. Use the same key, and wait a random, short time first. After a few tries, ask the buyer to try again.

### Limits for each buyer

Suppose each buyer can have four tickets. If two claims for four tickets each count Dan's seats at the same time, both see zero and Dan gets eight. They change different rows, so locking the seats doesn't prevent this. Locking Dan's `event_buyers` row makes the second claim wait. At Read Committed, its count is a new statement, so it includes the first claim's seats. If you put the lock and count in one statement, the count can use an older view of the data.

In a simulation with four claims from one buyer running at the same time, the buyer went over the limit in 8,919 of 10,000 runs without the lock, and never with it. People can use several accounts, so check limits by card and address before approving the sale too (section 23).

### Choosing the best seats

Some buyers just ask for "3 seats together, as close as possible". The map server lists groups of free seats, with the best first. If everyone gets the same best group, only one person can claim it.

This simulation used 60 rows of 30 seats and a map that could be a second old. With 12 requests a second, 91% of claims failed when everyone tried the best group. When each request chose at random from the best 50 groups, 23% failed. If a claim fails, the server can try another group without asking the buyer again, up to five times. The client's key is the same for every try, and the server saves one final result. The whole request has a time limit.

You can also use `FOR UPDATE SKIP LOCKED` to skip seats that another claim has already locked. Check that it locked every seat in the group. If not, undo that try and choose another group.

Many venues don't allow a choice that leaves a single empty seat between two groups. Check this when the buyer chooses. It's a sales preference, so the claim doesn't need to lock the seats on either side.

---

## 12. Holds and expiry

### What each state allows

![A seat starts as available. Claiming it makes it held. Starting checkout makes it confirming, and an approved payment makes it sold. A held seat becomes available again if the hold is released or expires. A confirming seat becomes available if the payment fails or the booking is cancelled at its deadline. A sold seat can be resold after the booking is cancelled and its ticket is void.](assets/scarce-resource-reservation/05-seat-states.svg)

| Change | What must be true, with the rows locked |
| --- | --- |
| `available` → `held` | The buyer is allowed to buy the seat and has room under the limit. |
| `held` → a new hold | The old hold has reached its deadline. The new hold replaces its id. |
| `held` → `available` | The request names the current hold and its buyer, or the deadline has passed. |
| `held` → `confirming` | All of the hold's seats are still held by it, its deadline hasn't passed, and the request is from its buyer. |
| `confirming` → `sold` | `booking-h7` is still `authorizing`, its payment is approved, and every seat is `confirming` for `h7`. |
| `confirming` → `available` | The same transaction cancels the booking, because the payment failed for good or `confirm_by` has passed. |
| `sold` → `available` | The same transaction cancels the booking and its ticket, or moves the buyer to another seat. If there's a waitlist, the seat is kept for it (section 20). |

Staff can move a seat between `available` and `blocked`. To take a seat out of a hold, they must release the whole hold or agree it with the buyer.

### When a hold ends

A hold ends at its deadline, even if its row hasn't changed yet. It's still `held` in the database until one of these happens:

- Another claim takes the seat. Step 6 in section 11 treats an expired hold the same as an available seat, and saves the new hold id. An event with a waitlist doesn't allow this (section 20).
- The expiry worker releases it. Every second, it finds events with expired holds. For each one, it takes the event's shared lock and checks that the event isn't being moved. Then it runs this query, which also leads to an update on the seat map:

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

For numbered seats, a slow worker doesn't stop new claims. The map just shows expired seats as taken for longer. Pools are different, because an expired hold still counts towards `taken` until something releases it (section 14).

This worker can use `now()`, because it starts a new transaction for each event and never waits for seats. If it waits for the event's lock, `now()` is a little early. The worker might leave a seat until its next run, but it won't release one too soon. PostgreSQL [can't use `clock_timestamp()` in an index condition](https://www.postgresql.org/docs/18/xfunc-volatility.html), because its value can change for each row. With it, the worker might read every seat that's on hold to find the few that have expired.

### When checkout and expiry happen together

Cara held 14C at 12:00:00. The countdown ends at 12:10:00, and the hold ends at 12:10:30. Near that time, three different things could happen:

![Three timelines for seat 14C near 12:10:30. In the first, Cara's checkout gets the lock before the deadline, the seat becomes confirming, and the worker does nothing. In the second, the worker makes the seat available at 12:10:30, and Cara's checkout finds no seat for h7. In the third, the worker is late. Dan's claim replaces h7 with h8, and Cara's checkout changes nothing.](assets/scarce-resource-reservation/06-expiry-and-checkout.svg)

| What gets the row lock first | What happens |
| --- | --- |
| Cara's checkout, before 12:10:30 | The seat becomes `confirming`. The worker and Dan's claim both leave it alone. |
| The worker, at or after 12:10:30 | The seat becomes `available`. Cara's checkout finds no seats for `h7` and returns `hold_expired`. |
| Dan's claim, at or after 12:10:30 | Dan's hold, `h8`, replaces `h7`. Cara's checkout finds no seats for `h7` and returns `hold_expired`. |

Checking the hold id matters even if Cara gets 14C back later, because it will have a different hold. An old checkout, release or cleanup job for `h7` can't change that new one.

A checkout also counts its seats. If `h7` has three seats, checkout must change exactly three rows, or it rolls back. All the seats in a hold have the same deadline, so they normally end together. The count catches cases where only some of the seats are left, such as when the box office takes one back by mistake. In a simulation that included this mistake, skipping the count charged 938 orders for more seats than they got.

### Whose clock decides?

Use the database's clock. Phone and API server clocks can be different, so the app counts down from `expires_in`. That countdown ends 30 seconds before the hold does.

After a failover, the new primary's clock might be slightly different. This can make holds end a little early or late, but it can't sell a seat twice. Monitor the clocks on every copy. Section 24 explains how to extend holds after an outage.

### Choosing the hold length

Longer holds give buyers more time to pay. They also keep more seats waiting for people who don't buy them, as the table in section 4 shows. Start with 10 minutes for tickets. Five may be enough if buyers are signed in and have saved a card. Don't extend a hold every time the page is refreshed, because someone could keep seats off sale without paying. Payments don't need longer holds, because starting one moves the seats to `confirming`.

Decide when each hold starts:

- When the buyer chooses suits tickets. Once Cara has chosen 14C, it stays reserved while Cara enters a card.
- When payment starts suits most shops. Many carts are abandoned, so holding every item in them would hide stock from other buyers. Shopify [reserves stock when payment starts](https://shopify.engineering/scaling-inventory-reservations), for a few minutes.
- When the buyer sends the booking can work if there's little competition and payment is quick. A hotel guest with a saved card is one example.

If you use hosted payment pages, check how long they stay open. A Stripe Checkout page can't be set to expire [in less than 30 minutes](https://docs.stripe.com/payments/checkout/managing-limited-inventory). When a 10-minute hold ends, also cancel its page. If the buyer has already paid, follow section 13's rules.

### Where to keep holds

| Holds kept in | If Redis loses a confirmed hold | What to know |
| --- | --- | --- |
| Booking database rows (this design) | not possible, because Redis isn't used | Holds, bookings and payment steps change together. |
| Redis, with seats marked as sold in the database | Two people can start paying for a seat. The database stops the second sale, and that payment is cancelled or refunded. | This is safe only if the database checks the seat before money is collected. Redis and the database can also disagree after a crash. |
| Only Redis | The seat can be sold twice. | Don't do this. |

Shopify used to keep reservations in Redis and its stock ledger in MySQL. In May 2026, it described [moving reservations to the same MySQL database](https://shopify.engineering/scaling-inventory-reservations) as the ledger. Before that, it couldn't update both in one step, so stock could be oversold or kept back by mistake. If you need Redis to control traffic, don't use it to decide who gets a seat.

---

## 13. Checkout and payment

### The normal path

![Cara's checkout moves 14C to confirming and saves booking-h7 and checkout-h7 in one transaction. Stagefern asks Fernpay to authorize 30 dollars. After approval, one transaction marks the seat as sold and saves capture-h7. Stagefern asks Fernpay to capture the money. After that, another transaction marks the booking as paid and creates the ticket. No transaction is open during either call.](assets/scarce-resource-reservation/07-checkout.svg)

There are three short transactions, with a Fernpay call after each of the first two. Nothing is locked during a call.

**1. Start the checkout.** After taking the event lock and checking that sales are open, as in section 11, this transaction runs:

```sql
INSERT INTO bookings (booking_id, hold_id, ..., state, confirm_by)
VALUES ('booking-h7', 'h7', ..., 'authorizing', now() + interval '15 minutes')
ON CONFLICT (booking_id) DO NOTHING;           -- if it's already there, return that booking

SELECT seat_id FROM seats
 WHERE event_id = 'e7' AND hold_id = 'h7'
 ORDER BY seat_id FOR UPDATE;
-- Read clock_timestamp() once, as :now

UPDATE seats
   SET state = 'confirming', hold_expires_at = NULL, version = version + 1
 WHERE event_id = 'e7' AND hold_id = 'h7' AND buyer_id = 'cara'
   AND state = 'held' AND hold_expires_at > :now;
-- This must change seat_count rows, which is 1 for h7. If not, roll back.

INSERT INTO payment_steps (client_key, booking_id, step, request, state, next_check_at)
VALUES ('checkout-h7', 'booking-h7', 'authorize', ..., 'pending', now());
COMMIT;                                         -- waits for a copy in another region
```

If the hold includes standing tickets, the same transaction moves their `pool_holds` rows to `confirming` too, and checks that it changed `pool_rows` of them. The number `taken` stays the same, because those tickets were already counted.

Then Stagefern asks Fernpay for $30.00. It uses `checkout-h7` as the key, `booking-h7` as the order reference, and `"capture": "manual"`. This reserves the money without collecting it.

**2. Mark the seats as sold after approval.** This transaction locks `booking-h7`, then its seats in order. The booking must still be `authorizing`, and each of its seats must be `confirming` for `h7`. If so, it marks them as `sold`, changes the booking to `capturing` and saves `capture-h7`. It does the same for any standing tickets. After it commits, Stagefern asks Fernpay to collect the money.

**3. Finish after the money is collected.** This transaction changes the booking to `paid`, creates a ticket for each seat, and adds an event to the outbox. Consumers then send the email and wallet pass. If they get the event twice, they use the same ticket ids.

Before a worker sends a payment step, it saves that it's working on it, and waits for that commit to reach another region. Changes are copied in order, so once this commit has arrived, the step itself has too. Repeated calls use the same request and key, following the rules in [Payments and Ledgers](14-payments-and-ledgers.md#12-when-a-card-payments-result-is-unknown). A webhook can also bring the result. It uses the same transactions as a reply, so either can arrive first or be repeated safely.

> [!IMPORTANT]
> Mark the seats as sold before you collect the money. Then every payment you collect has its seats. If an approval arrives after the booking is cancelled, you can cancel it before any money is collected.

### What to do with each result

| Booking | Result | What to do |
| --- | --- | --- |
| `authorizing` | Approved | Mark the seats as sold and start the capture. |
| `authorizing` | Declined | Let Cara try another card until `confirm_by`. Save a new step with a new key, such as `checkout-h7-2`. |
| `authorizing` | Unknown, or Cara still has to approve it | Keep the same step. Check for a result, or send it again with the same key. |
| `authorizing`, and `confirm_by` has passed | Not approved yet | Cancel the booking, release the seats and ask Fernpay to cancel the payment. |
| `capturing` | Captured | Mark the booking as paid and create the tickets. |
| `capturing` | Unknown | Leave the seats sold, and keep checking. Don't create tickets yet. |
| `capturing` | Failed for good | Cancel the booking, release the seats, and ask Fernpay to cancel what's left of the authorization. |
| `cancelled` | Approved later | Cancel the payment. If it has already collected money, refund it. Don't change any seats. |

Only start a new payment after the last one has definitely failed. An unknown result might turn out to be approved. Fernpay also allows only one open or paid payment for `booking-h7`, so a mistake here can't charge Cara twice.

### When the result arrives too late

Suppose Fernpay still hasn't said whether Cara's payment was approved by 12:25, which is the `confirm_by` deadline. One transaction locks `booking-h7`, cancels it, makes 14C available and saves `cancel-h7`. Then Stagefern asks Fernpay to cancel `p7`. If Dan buys 14C and `p7` is approved afterwards, it can't change Dan's booking:

![At 12:25, one transaction cancels booking-h7, makes seat 14C available and saves cancel-h7. Dan holds the seat as h8 and buys it as booking-h8. At 12:31, Fernpay says that p7 was approved. Booking-h7 is cancelled, so Stagefern cancels p7 and doesn't change the seat. Dan keeps it.](assets/scarce-resource-reservation/08-late-payment.svg)

Releasing the seat this early is safe because Stagefern is the only one that can ask Fernpay to collect the money. That happens only after the seat is sold, and the seat is sold only while the booking is `authorizing`. Once the booking is cancelled, neither can happen. Fernpay cancels `p7`, or cancels it later if it's still waiting for the result. Cara's bank might still show the reservation for a few days.

**Cancel the booking and release its seats in the same transaction.** Suppose a job releases the seats but leaves the booking open. A late approval could then mark those seats as sold, even if Dan now has them.

### What the simulation found

Each version ran 5,000 times, with nine buyers, seven seats, crashes, slow payments and an expiry worker:

| Version | Result |
| --- | --- |
| This design | No seat was sold twice. Every paid booking had all of its seats, and every late approval was cancelled. |
| A job released seats at the deadline but left the booking open, and a late approval marked them as sold without checking who had them | 368 seats were sold twice. |
| Seats stayed `held` during payment, so their holds could expire | No seat was sold twice, but 7,954 approved payments had to be cancelled because their seats had gone. |
| Checkout didn't count its seats | 938 orders paid for more seats than they got. |

The design cancelled 4,687 approved payments, but all of them took longer than its payment deadline. Without `confirming`, a payment could be lost even when it was fast, if the hold had almost ended when it started. If Stagefern didn't reserve money first, those 7,954 buyers would have paid and needed refunds. The model has many slow payments, so these counts don't predict how often this will happen in production.

### Payments that collect money immediately

Some bank transfers and wallets can't reserve money first. An approval means that the money has already been collected. Before sending the request, decide what happens if its result is late:

- Wait for the result before releasing the seats. This suits bookings with little competition. Decide how long staff will wait, because some results can take days.
- Release the seats at the deadline. If the payment succeeds later, refund it. This suits tickets in high demand. Explain this before the buyer pays.

In both cases, save the payment request first. If you release the seats, cancel the booking in the same transaction. A late payment never takes a seat back.

### Check everything you can before checkout

If checkout relies on another service, that service can stop sales. During the Eras Tour sale, some buyers lost tickets they had chosen because of [errors checking their presale codes](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/). Check the buyer's account, presale code and location before they join the queue. Save the result in the signed shopping pass, so checkout doesn't need to check them again. Save the price and fees when you create the hold.

---

## 14. Selling identical units

Maya wants two standing tickets for `e42`. The pool's limit is 6,000, and 5,998 are taken.

### Taking units from a pool

The claim starts like the one in section 11. It checks that sales are open, locks Maya's `event_buyers` row, and checks for a saved result and the ticket limit. Then it runs:

```sql
INSERT INTO pool_holds (event_id, hold_id, pool_id, bucket, buyer_id, quantity, state, hold_expires_at)
VALUES ('e42', 'h20', 'standing', 0, 'maya', 2, 'held', clock_timestamp() + interval '10 minutes 30 seconds');

INSERT INTO hold_requests ...;                  -- result 'held', h20, pool_rows = 1

UPDATE pools SET taken = taken + 2
 WHERE event_id = 'e42' AND pool_id = 'standing' AND bucket = 0
   AND taken + 2 <= sell_limit;                 -- must change 1 row
COMMIT;
```

`taken` is now 6,000. If another claim for two tickets arrives, its update changes 0 rows and the claim rolls back. Nothing is saved yet, because some of the 6,000 tickets might be in expired holds. The claim checks for those first.

The pool is updated last because every buyer needs that row. It's locked only while the database runs the update and commits. If it were updated first, it would also stay locked during the two inserts.

### Returning units once

Suppose Maya's app sends a request to release `h20` just as the expiry worker tries to release it. Both find a hold on two tickets. If both subtract 2, the pool says that 5,996 are taken when 5,998 are still in use. Two extra tickets can then be sold.

![Left: both Maya's release and the expiry worker subtract 2 without checking the hold, so taken falls from 6,000 to 5,996 even though 5,998 tickets are in use. Right: each first tries to change h20 from held to released. Maya's request changes 1 row and subtracts 2. The worker changes 0 rows and leaves the pool alone, so taken is 5,998.](assets/scarce-resource-reservation/09-pool-release.svg)

Change the hold's state and the pool in the same transaction. Only change the pool if the hold's state changed:

```sql
UPDATE pool_holds
   SET state = 'released', hold_expires_at = NULL
 WHERE hold_id = 'h20' AND pool_id = 'standing' AND bucket = 0
   AND buyer_id = 'maya' AND state = 'held';

-- Only if that changed 1 row:
UPDATE pools SET taken = taken - 2
 WHERE event_id = 'e42' AND pool_id = 'standing' AND bucket = 0;
COMMIT;
```

The expiry worker uses the same two steps. Instead of checking the buyer, it locks the hold with `SKIP LOCKED` and checks that its deadline has passed. A failed payment uses them too, but changes `confirming` to `released`. A cancelled order changes `sold` to `released`. If a hold uses several buckets, return all of them in one transaction. If someone repeats any of these steps, the hold's state no longer matches, so nothing changes.

These results are from 1,000 runs of each version, with crashes and repeated releases:

| Version | Runs that sold too many | Runs that ended with the wrong count |
| --- | ---: | ---: |
| This design | 0 | 0 |
| Subtract without checking the hold | 282 | 1,000 |
| Subtract, commit, and then release the hold | 261 | 1,000 |
| Read the count, then save a new one | 499 | 998 |

### When a pool looks full

Claims for numbered seats can take over expired holds. In a pool, the tickets in those holds still count towards `taken`. If the worker is slow, a pool can look full even when it has expired holds.

After an update changes 0 rows and the claim rolls back, it tries these steps:

1. In a separate transaction, release some expired holds in this pool. Use `SKIP LOCKED` to choose them, then follow the same release steps.
2. If it released any, try the claim again.
3. If it can't lock any expired holds, another transaction is probably already releasing them. Wait for a moment and try the claim again.
4. After a few tries, if expired holds are still waiting, ask the buyer to try again. If there aren't any, save `none_now` when other buyers still have holds or unfinished payments. Save `sold_out` when every ticket has been sold.

`none_now` tells people that some tickets might come back, so the app can offer to keep trying or add them to a waitlist. `sold_out` means that nobody is still in the middle of buying one.

In the simulation, the first version of this check released up to five holds and tried only once. If another transaction was already releasing them, it skipped them and told buyers that none were left. The version above waits and tries again. In 1,000 runs, it never told a buyer that none were left while expired holds had enough. Without this step, 5,306 of the 10,626 "none left" answers were wrong, and 12% fewer tickets were sold.

### Checking the count, and changing the limit

Run this check on the primary. It uses a single statement, so it sees the pools and their holds at the same moment:

```sql
SELECT p.event_id, p.pool_id, p.bucket, p.taken, COALESCE(sum(h.quantity), 0) AS counted
  FROM pools p
  LEFT JOIN pool_holds h
    ON h.event_id = p.event_id AND h.pool_id = p.pool_id AND h.bucket = p.bucket
   AND h.state IN ('held', 'confirming', 'sold')
 GROUP BY p.event_id, p.pool_id, p.bucket, p.taken
HAVING p.taken <> COALESCE(sum(h.quantity), 0);
```

If it finds a difference, pause sales from that pool and find the cause before fixing the number.

`sell_limit` can be lowered below `taken`. For example, the stadium might make the standing area smaller. This stops new sales, but the tickets already sold stay in the database. If too many have been sold, open a case. Staff can move people to another area or refund them. Don't hide the problem by stopping `taken` from going above the limit.

---

## 15. Scaling bottleneck: a busy pool

In the `sku-5` sale, 1,000 people are let in each second, and they all need the same row. A transaction that updates the row locks it until it commits, so claims wait for each other.

![Four ways to claim 100,000 pairs. One row locked for 20 ms: 50 claims a second, 33 minutes. The same row locked for 4 ms: 250 a second, 6.7 minutes. Sixteen rows: up to 4,000 a second in total, 100 seconds with 1,000 people let in each second. Groups of 100 claims: up to 5,000 a second, also 100 seconds.](assets/scarce-resource-reservation/10-busy-pool.svg)

### Lock the row for less time

Update the pool last, as in section 14. Waiting for another region is the slowest part of a commit, at about 15 ms. A hold can skip that wait, because losing one can't sell anything twice (section 24). The row is then locked for about 4 ms, which is enough for about 250 claims a second. Test this before adding anything more complex.

### Split the stock

Put part of the stock in each of 16 buckets, so that their limits add up to 100,000. Choose a random bucket for each claim. Together, they can handle up to 4,000 claims a second. Plan for half that, because claims won't be spread evenly.

Splitting the stock can make it look sold out when some buckets still have pairs. This simulation sold 6,000 units from 20 buckets in 300 sales, with one to four units in each order:

| If the chosen bucket doesn't have enough | Wrong "none left" answers in each sale | Units left when the first one happened |
| --- | ---: | ---: |
| Stop and say that none are left | 493 | 998 |
| Try the others in a random order | 4.5 | 2.5 |
| If they all fail, combine units from several buckets | 0 | no wrong answers |

In the last version, the order takes units from several buckets in one transaction. It locks the buckets in order and adds a `pool_holds` row for each. Releasing a hold returns units to those same buckets.

Near the end, many claims check every bucket. Keep a cached list of empty buckets so that most claims can skip them. The list can be out of date, so check every bucket before saying that none are left. The number shown to buyers is also a cached total.

### Use a row for each unit

Give each unit its own row. Claims then choose free rows with `FOR UPDATE SKIP LOCKED`, so two buyers usually choose different rows. This works well when units already have ids, such as coupon codes or serial numbers.

Shopify [uses unit rows in MySQL](https://shopify.engineering/scaling-inventory-reservations), but not for all of its stock. Each product has up to 1,000 available rows at each location, and the rest of the stock is a number in the ledger. As rows are used, Shopify adds more. If they run out during a sale, one transaction adds more while the others wait, so buyers don't get a false "sold out". Shopify also found these problems:

- A composite primary key that starts with the shop and item reduced the row locks from two per unit to one.
- MySQL's default isolation level locked gaps between rows, which stopped new rows from being added. Read Committed fixed this.
- The database connections ran out before the CPU did. Shopify labelled its queries to find which work was using them.

If `SKIP LOCKED` returns no rows, other transactions may be using them all. Check the total and whether more rows are being added before saying that nothing is left.

### Save claims in groups

A server can collect claims for the same row for up to 5 ms, or until it has 100. It locks the buyers' `event_buyers` rows in order, using `SKIP LOCKED`. If a row is already locked, it leaves that claim for the next group. It checks each claim's key and limit. Then it updates the pool once for the claims that fit, saves each result and commits. With groups of 100, a row that's locked for 20 ms can handle up to 5,000 claims a second, even when each commit waits for another region.

Don't tell any buyer that their claim worked until the group commits. Check each claim before updating the pool, so that one bad request doesn't make the whole group fail. If the group does fail, send its claims separately. A buyer may have to wait 5 ms, plus time for earlier groups.

### Database features for busy rows

Some databases have features for this. Oracle's [lock-free reservations](https://docs.oracle.com/en/database/oracle/oracle-database/23/adfns/using-lock-free-reservation.html) record each change to a number in a journal. They only lock the row at commit, when the change is applied. Alibaba Cloud's MySQL service can [queue updates to a row and commit straight away](https://www.alibabacloud.com/help/en/rds/apsaradb-rds-for-mysql/inventory-hint). Alibaba says it has reached 31,000 transactions a second on one row. Test these features with your own transactions, because they have limits. For example, Alibaba's version must be the transaction's last statement.

### Which one to use

| If you need | Use |
| --- | --- |
| Up to about 250 claims a second on one row | Update the pool last, and don't make holds wait for another region. |
| Thousands of claims a second for simple stock | Buckets |
| A specific unit for each order, such as a serial number | A row for each unit, with a limited number of available rows |
| Thousands of claims a second, even if each commit has to wait | Groups of claims |

Redis can also limit how many claims reach the database. Let through about twice as many claims as there are units, because some buyers won't pay. The database still decides who gets the units. If Redis loses its count and lets too many through, the database rejects the extra claims. If too few get through, some units won't sell, so update the Redis count from the database.

---

## 16. Scaling bottleneck: the crowd

Without a queue, `e42` would get 50,000 claims a second at 10:00, and almost all of them would fail. Each failure makes someone try again. Sharding doesn't create more tickets. The queue limits how many people can try at once. It also decides the order fairly, so the fastest bots don't go first.

![Three steps. Before 10:00, people who join get an entry but no place in the queue. At 10:00, Stagefern saves their shuffled order as positions 1 to 1,000,000, and latecomers go at the end. During the sale, the status file says that positions up to 18,400 have been called. Cara is at 18,211, so Cara gets a shopping pass. Dan, at 402,877, keeps waiting.](assets/scarce-resource-reservation/11-waiting-room.svg)

### Before the sale

The queue opens at 9:30. Each person signs in and makes one request to join. Stagefern checks their account, presale code and location, and then saves one entry for `(event, account)`. If someone opens 20 tabs, they still have one entry. It has a random id, but no position.

### Shuffling the queue

With a first-come, first-served queue, the real sale starts when the queue opens. Being faster by a few milliseconds would be an advantage, so bots would do well. Instead, everyone who joins by 10:00 has an equal chance of each position. Queue-it [uses the same approach](https://queue-it.com/blog/first-in-first-out-randomization) for scheduled sales.

1. Choose a secret random seed and save it before the sale.
2. At 10:00, read all the saved entries. Sort them by a keyed hash of their ids, with the seed as the key, and save that order as one file. The entries in this file are the early group.
3. Give out positions from 1, using the saved file. A position is saved only if the entry doesn't already have one. If the job stops, it uses the same file when it starts again, so nobody's position changes.
4. Once every position in the file has been saved, number everyone else in the order they arrive. Here, they start at 1,000,001. Someone who isn't in the file is late, even if their request began before 10:00. A database sequence can give out these numbers, and gaps don't matter. If this started any sooner, someone in the early group could ask for their position before it was saved and get a late one.

Each phone waits a random time of up to 30 seconds before asking for its position. If the position isn't ready, it asks again later. The response contains a signed token with the event, account and position. If the queue service restarts, the token still proves that person's place. Keep the seed, so an auditor can check the order after the sale.

If the order uses anything besides chance, say so. In May 2026, Ticketmaster's president [said they didn't know where the idea that queue positions are random came from](https://www.ticketnews.com/2026/05/ticketmaster-presidents-queue-comments-open-new-transparency-questions-over-ticket-sales-process/). When the report was published, Ticketmaster hadn't explained how it chooses them.

### Calling people

Stagefern calls positions in order. The status file says how far it has got:

```json
{"state": "open", "serving": 18400}
```

Cara's position is 18,211, so it's been called. Dan's is 402,877, so Dan keeps waiting. Everyone gets the same file, so the CDN can cache it. Each phone compares the number with its own position and estimates the wait. At 10:00, a million people checking every 10 seconds make 100,000 requests a second. Almost none of those requests reach the queue service.

One controller runs every second. It uses a lease and an epoch, so an old controller can't keep changing `serving`:

```text
room    = 12,000 - people shopping now
let_in  = 20, or room if it's smaller. If the booking database or payments are failing, use 0.
serving = serving + let_in / recent share of people who show up     # 20 / 70% = about 29
```

People whose position has been called have 10 minutes to start shopping. The controller saves the time of each change to `serving`, so Stagefern can work out when a position was called. If all of the missing people come back at once, the number of shoppers could jump. So passes have a limit too: they're given out at about 20 a second, with a small extra amount for short bursts. Someone who comes back late might wait a little longer, but they keep their turn.

### Shopping passes

When Cara's position is called, the app exchanges the signed token for a pass. The queue service saves one pass for each event and account, so asking again returns the same one. The pass is signed. It includes the event, account, presale result and an end time 15 minutes away. The API checks the signature, the end time and that Cara is signed in to that account. It doesn't have to call the queue service. A pass can't be used for another event or account.

A pass lets Cara shop, but doesn't reserve a ticket. If it ends after Cara has made a hold, Cara can still pay while the hold lasts.

Ticketmaster says that [only a few hundred people](https://blog.ticketmaster.com/how-ticketmaster-queue-works/) can shop at once, and fewer at smaller venues. Stagefern lets in up to 12,000. Choose the limit using three measurements: how many claims fail because someone else has the tickets, how many payments Fernpay can handle, and how busy the database is.

### If the queue fails

Never let everyone in when the queue fails. That would send the crowd to the booking system.

| What fails | What happens |
| --- | --- |
| The status file is old | People wait longer, but keep their positions. |
| The controller stops | No new positions are called. People who are already shopping can finish. |
| The queue service can't issue passes | Nobody new can start shopping. People with passes can finish. |
| The queue database is lost | Signed tokens still prove people's positions. Restore the last number called from a saved copy of the status file. |
| An API server can't check passes | It rejects requests. Each server keeps a copy of the public keys, so it doesn't need to call another service for every check. |
| Passes are leaked, or too many are issued | Each pass only works for its own account. The API also limits claims for each event. For `e42`, the limit is 200 a second. |

Cloudflare's Waiting Room makes decisions in [each data center](https://blog.cloudflare.com/how-waiting-room-queues) using counts that can be a few seconds old. It's designed to keep traffic near or below the customer's limit, so it might make people wait a little early. Stagefern has the same goal.

### Bots

After the shuffle, a fast bot has no advantage, but one with many accounts does. If 10,000 of the million entries belong to one bot operator, that operator can expect 1% of every group of positions. To prevent this, check each account when it joins. Look for signs that several accounts belong to the same person, such as a shared payment card, phone number or address. Apply the ticket limit to each person as well as each account (section 23).

### Using a lottery instead

If the sale doesn't have to be first come, first served, a lottery avoids the rush. For example, people can enter any time for a week:

1. Save one entry for each person, with their choices and the number of tickets they want. Remove entries that share a card or address.
2. After entries close, shuffle them as you would the queue and save the order.
3. Go through the order and give each person the first choice that still has enough tickets. Save this as one set of results. Run it as a job, so there isn't a rush.
4. Give each winner a hold with 48 hours to pay, and then email them. If they don't pay, offer their tickets to the next people in the saved order.

A million entries at 200 bytes each is only 200 MB. The payment calls and emails can also be spread out. A lottery is slower, and buyers can't choose from a live seat map. It suits events where most people will miss out however you sell the tickets.

---

## 17. The live seat map

Shoppers need to see seats change, so they don't keep trying to claim seats that have gone. The map can be up to 2 seconds behind, because every claim checks the database.

![The map server reads seat changes, keeps the highest version of each seat in memory, and sends one numbered batch each second. A viewer gets batch 4811 but misses 4812. When 4813 arrives, it isn't the next batch, so the viewer reloads the saved map at batch 4813. It's then ready for 4814.](assets/scarce-resource-reservation/12-seat-map.svg)

### How it works

1. A map server for each event reads the stream of database changes. Each change includes the seat's `version`, so the server ignores any that are older than what it has.
2. Once a second, it sends all the changes as one numbered batch. It also saves the full map to the CDN with the number of the last batch it includes.
3. A viewer loads the saved map, at batch 4810 for example, and starts with batch 4811. Each batch must be one higher than the last.
4. If a batch is missing, the viewer loads the saved map again. The map server keeps each batch for a few seconds, so the viewer can ask for any that were sent while the map was loading.

If a map server restarts, it reads every seat from the database and gives the map a new id. Viewers load the new map when they see that id. This way, a batch number from the old server can't be mixed up with one from the new server. Before the server reads the seats, it saves its place in the change stream. It then applies the changes from that place. Some are already in the seats it read, so it skips those using their versions.

The map shows only whether each seat is free. Expired holds look taken until the expiry worker releases them, which should take less than 5 seconds. Only people with a shopping pass get live updates. That's 6,000 viewers, or 24 Mb/s. Sending them to all million people would use 4 Gb/s, even though most of them can't buy tickets yet.

Server-Sent Events (SSE) work well, because updates only need to go from the server to the viewer. [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md) covers connections, slow viewers and reconnecting. Start with something simpler: viewers can load the 13.5 KB map from the CDN every 2 seconds. With 6,000 viewers, that's 3,000 requests and 324 Mb a second. Use SSE if that's too slow or uses too much data.

> [!WARNING]
> A seat that looks free is only a hint. If a claim returns `409`, mark its seats as taken straight away and suggest others nearby. Never put the buyer's hold on a seat just because the map shows it as free.

---

## 18. Dates and times

### Rooms for several nights

A hotel has two double rooms. For each night, it stores a row with the limit and the number taken. Zoe wants to stay on Monday and Tuesday, which takes one transaction:

1. Check that bookings are open, lock Zoe's buyer row and look for a saved result, as in section 11.
2. Lock the Monday and Tuesday rows in date order. Both must be there, and each must have at least one room left.
3. Add 1 to `taken` for both nights, and save a hold that lists both nights.

If Tuesday is full, neither night changes. If a row is missing because the hotel hasn't opened that night, the claim fails. To release the hold, change its state first. If that works, subtract 1 from both nights in the same transaction, as in section 14. Expired holds also still count until they're released, so try those steps before saying that the hotel is full.

### Choosing rooms at check-in

Zoe needs the same room for both nights, so it might seem that the hotel has to check each room separately. Usually it can just count rooms, and choose one when Zoe arrives.

Suppose Xan has booked Tuesday and Yuri has booked Monday. Each night still has one room free, but Zoe may not be able to stay in the same room:

![Left: Yuri is tied to room 201 on Monday and Xan to room 202 on Tuesday. Each night has one free room, but they're different, so Zoe can't stay in one room for both nights. Right: rooms are chosen at check-in. Yuri gets 202 on Monday, Zoe gets 201 for both nights, and Xan gets 202 on Tuesday.](assets/scarce-resource-reservation/13-room-assignment.svg)

If the hotel has already put Yuri in 201 and Xan in 202, only 202 is free on Monday and only 201 on Tuesday. If it waits to choose, Yuri can have 202 on Monday. Zoe can have 201 for both nights, and Xan can have 202 on Tuesday.

**If the rooms are identical and nobody has a room in advance, nightly counts are enough.** When a guest arrives, count that stay and every stay that already has a room that night. The counts never allow more stays than rooms, so at least one room must be free for the new guest. No future stay has been given that room, so the guest can keep it until they leave. This is the [interval partitioning](https://courses.cs.washington.edu/courses/cse421/23au/lectures/lecture05-greedy.pdf) result: the number of rooms needed is the largest number in use at one time.

In 2,000 simulated hotels with 20 rooms, every one of the 704,306 stays accepted by the counts got one room for its whole length. If each stay was given the first suitable room when it was booked, 63,226 stays had no single room free, even though the counts had enough. That's 8% of the stays that the counts would have allowed.

Counts aren't enough if:

- Some stays already have rooms. A guest may have paid for room 201, or need an accessible room. Give rooms like that their own pool. If a fixed stay still has to share a pool, find a room for every stay before accepting a new one. This can be hard. Even if each room has at most two fixed stays, it's [an NP-complete problem](https://portal.mardi4nfdi.de/wiki/Item:Q1198648) in general. Give the search a time limit and keep the number of fixed stays small.
- A room can't be used. Lower the limit for each affected night. If a night is already over its limit, treat it like an overbooked night (section 21).
- A guest stays longer. Check every extra night before agreeing, even though the guest already has a room. Other bookings may need it.

Restaurants can use the same approach. They can count the tables of each size for each time, and choose a table when the guests arrive.

### Exact times

A meeting room can be booked for any length of time, so there's no fixed set of rows to lock. Each booking has its own row. PostgreSQL can stop bookings for the same room from overlapping:

```sql
CREATE EXTENSION btree_gist;
CREATE TABLE room_bookings (
  booking_id      text PRIMARY KEY,
  room_id         text NOT NULL,
  during          tstzrange NOT NULL,         -- '[10:00, 11:00)'
  state           text NOT NULL CHECK (state IN ('held', 'confirming', 'booked', 'ended')),
  hold_expires_at timestamptz,
  EXCLUDE USING gist (room_id WITH =, during WITH &&)
    WHERE (state IN ('held', 'confirming', 'booked'))
);
```

`[10:00, 11:00)` includes 10:00 but not 11:00, so another booking can start at 11:00. If each meeting needs 15 minutes for cleaning, include that time in `during`. The booking's displayed end time can be a separate column.

This [exclusion constraint](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT) applies to expired holds too. Its condition can't check the current time, because [index functions must always give the same result for the same input](https://www.postgresql.org/docs/18/sql-createindex.html). First, change any overlapping expired holds to `ended`, and then insert the new one in the same transaction. If a valid booking overlaps it, the insert fails with error `23P01`.

If two people try to book the same room for overlapping times at the same moment, each insert can wait for the other. PostgreSQL [cancels one of them](https://github.com/postgres/postgres/blob/REL_18_STABLE/src/backend/executor/execIndexing.c) with a deadlock error, `40P01`. Run that transaction again. It will either succeed or find that the time is taken.

Store `during` as exact moments, and save the place's time zone too. For a recurring 10:00 meeting, also store the local time. Daylight saving or a new time zone rule can change the exact moment.

### Fixed times, shared capacity and trains

- Fixed appointments, such as 10:00, 10:15 and 10:30, can have a row for each time, like seats.
- Shared capacity, such as 50 GPUs, can have a row for each 15 minutes. A booking for four and a half hours updates 18 rows in time order, and needs all of them to have enough GPUs. Use longer periods for long bookings. A three-week booking would need 2,016 rows of 15 minutes, but only 21 daily rows.
- Train seats can be sold for part of a route. If a train stops at A, B, C, D and E, it has four parts, and each seat has four bits. A trip from A to C uses the first two. This update claims them if they're both free:

```sql
UPDATE train_seats
   SET used = used | 3                        -- bits 1 and 2: A to B and B to C
 WHERE train_id = 'tr8' AND seat_id = '5A'
   AND (used & 3) = 0;
```

Another passenger can take the same seat from C to E, which uses the last two bits. To release part of a seat, first change its hold's state. If that works, clear its bits in the same transaction. Bits don't show who reserved them, so another hold's bits could be cleared if you skip that check.

---

## 19. Booking across two shards

A trip, `trip-5`, needs a seat on flight `f1` and another on `f2`. They're on different shards, so one ordinary database transaction can't claim both. If you pay first and then turn each hold into a booking, one hold might expire in between. The customer would have paid for both but have only one flight.

![Trip-5's shard asks f1's and f2's shards to move their holds to confirming. Each saves yes or no. If both say yes, the trip gets its payment approved, saves the decision to sell, and tells both shards. Only that saved decision can change a confirming seat. If a release arrives before the request to confirm, it ends the hold, so the late request gets a no.](assets/scarce-resource-reservation/14-two-shards.svg)

1. **Hold both.** Each shard makes its own hold: `h51` for `f1` and `h52` for `f2`. Each has a deadline.
2. **Ask both to confirm.** When checkout starts, the trip's home shard saves `trip-5` as `preparing`. It asks each flight's shard to move its hold to `confirming` for `trip-5`. Each shard saves a yes or no, and gives the same answer if it's asked again.
3. **Get the payment approved.** If both say yes, save the payment step and ask Fernpay to reserve the money. Don't collect it yet.
4. **Save the decision.** If payment is approved, the home shard saves `sell` and the step to collect the money. If not, it saves `cancel`. Once saved, a decision never changes.
5. **Tell both shards.** They mark their seats as sold or release them. Keep sending the decision until both reply. Once `sell` is saved, it's safe to collect the money, because both seats are in `confirming` and can't go to anyone else.

While a seat is `confirming`, its shard can't release it because of a timeout. Only a saved decision can change the seat. If the home shard is down, the seats stay in `confirming` until it returns, so it needs copies and a recovery worker. This is the main cost of two-phase commit, and [Distributed Transactions](../06-consistency/03-distributed-transactions.md#7-the-blocking-problem) explains why. Here, it only blocks the trip's seats, and no database transaction stays open.

Messages can arrive out of order. Suppose the home shard gives up and sends a release, and it arrives before the earlier request to confirm. The release ends the hold even if it's still `held`. When the late request arrives, `h52` is no longer active, so the answer is no. Without this rule, the late request could move the seat to `confirming` after the trip has been cancelled.

This simulation used 9,000 trips, with messages that were delayed, repeated or out of order:

| Version | Paid without getting both flights | Got exactly one flight | Stuck in `confirming` |
| --- | ---: | ---: | ---: |
| This design | 0 | 0 | 0 |
| Pay, then confirm each hold | 3,538 | 1,024 | 0 |
| Shards release `confirming` seats after a timeout | 1,298 | 316 | 0 |
| Releases ignore seats that are still `held` | 0 | 0 | 155 |

These steps depend on each shard being able to save `confirming`. Another airline's API might only offer a hold with a time limit. In that case, use a [saga](../06-consistency/03-distributed-transactions.md#13-sagas-when-commit-is-too-expensive). Save each step before its call, and book the part that's hardest to cancel last. If one part fails, cancel the others or refund the customer. Some cancellations have fees, so decide who pays before you start selling these trips.

Shards only need these steps when different services or databases own the items. If one service often books several items together, try to put them on the same shard. Some distributed databases can also update both in one transaction, but each commit takes longer.

---

## 20. Cancellations, exchanges and waitlists

### Cancelling a paid booking

Suppose the theatre's rules let Cara cancel `booking-h7`. There are two possible problems. If 14C is sold again while Cara's ticket still works, two people could get in. If the refund is sent before the cancellation is saved, a failover could lose the record of the cancellation, so Cara could keep both the ticket and the money.

One transaction locks `booking-h7`, then 14C. It checks that the rules still allow the cancellation, and then:

1. Changes the ticket from `valid` to `void`. If it has already been used, the transaction stops.
2. Changes the booking to `cancelled`.
3. Saves `refund-h7`, with the amount the rules allow.
4. Makes 14C available. If the event has a waitlist, it keeps the seat for the people on it.

After that commit reaches another region, Stagefern asks Fernpay for the refund, using `refund-h7` as the key. The seat can be sold again while the refund is still pending, because Cara's ticket no longer works. If the refund fails, staff follow it up without changing the seat.

![One transaction changes Cara's ticket from valid to void, cancels booking-h7, saves refund-h7, and makes seat 14C available only to the waitlist. Stagefern then asks Fernpay for the refund. Separately, a worker claims 14C for Eli as hold h30, with 30 minutes to pay. If Eli doesn't pay, the seat is offered to the next person.](assets/scarce-resource-reservation/15-cancellation.svg)

A ticket scanner may be offline and still accept a ticket that's now void. If scanners can work offline, stop reselling seats early enough for every scanner to get the changes. Two hours before doors open might be enough. After that, a returned seat can only be sold where staff can check tickets online.

### Waitlists

When a seat comes back, don't put it on public sale and then email the waitlist. Someone else could take it before anyone on the list. Instead:

1. Turn on the waitlist by changing the event's row under its exclusive lock (section 26). From then on, claims don't take over expired seats. Every transaction that releases a public seat sets its `allocation` to `waitlist`, so public claims can't take it.
2. A worker finds the first person on the list who could use the seat. It claims the seat for them with section 11's transaction, but gives them 30 minutes to pay. This also checks their ticket limit. Eli gets 14C as `h30`.
3. After that commit reaches another region, Stagefern emails Eli. If the email came first and the hold were lost in a failover, Eli would have an offer for a seat that isn't reserved.
4. If Eli doesn't pay, the expiry worker keeps the seat for the waitlist, and the next person gets an offer. If nobody else can use the seat, change its `allocation` back to `public`.

The worker locks the buyer before the seat, so it follows the same lock order as other claims. If one transaction both released the seat and gave it to Eli, it would already have locked the seat when it needed to lock Eli's row. That breaks the lock order and could cause a deadlock.

### Exchanges

Cara wants to swap 14C for 12A, which costs $10.00 more. Keep 14C sold to `booking-h7` until the new seat has been paid for:

1. Hold 12A as `h31`.
2. Start its checkout with a new booking, `booking-h31`, for the extra $10.00. The new booking saves which seat and ticket it will replace.
3. After Fernpay approves the $10.00, one transaction locks both bookings and both seats in order. It checks that 14C's ticket is still `valid`, voids it and creates one for 12A. It also marks 12A as sold, changes `booking-h31` to `capturing`, takes 14C out of `booking-h7`, and releases it.
4. Collect the $10.00. If that fails for good, ask Cara for another payment. Cara keeps 12A, because 14C may already belong to someone else.

If the $10.00 isn't approved, 12A is released and Cara keeps 14C. If the check in step 3 fails, perhaps because Cara has already cancelled 14C, 12A is released and the payment is cancelled. This means that 14C can't be both cancelled and exchanged. The ticket limit doesn't count the seat being replaced. If the new seat costs the same or less, steps 1 and 3 can be one transaction with no payment. Any refund is saved as its own payment step. Work out later refunds from the payments for each seat, so a later cancellation doesn't refund too much.

### Transferring a ticket

If Cara gives the ticket to Dan, one transaction voids Cara's ticket and creates a new one for Dan. The unique index allows only one live ticket for each seat, so if two transfers start together, only one works. Dan's ticket has a new barcode, so Cara's screenshot doesn't work. A resale also needs a payment, so don't change the ticket until the buyer's payment has been approved.

### Cancelling an event

First, close sales using the event's lock (section 26). For each paid booking, void its tickets, cancel it, and save a refund step. If a booking is still `authorizing`, cancel it and its payment. If it's `capturing`, wait for the result. Once the money is captured, cancel the booking and refund it. Process the bookings in small batches. If the job stops, it can safely start again, because each refund has its own key. At 50 refunds a second, 20,000 orders take about 7 minutes to send. Fernpay and the banks may take longer to finish them. For a postponed event, keep the bookings and tickets unless the buyer asks for a refund.

---

## 21. Overbooking

Some guests don't arrive, so a hotel can sell more rooms than it has. Suppose it has 100 rooms, and each guest arrives with a 95% chance, independently of the others. Each occupied room earns $150 and a guest who doesn't arrive pays nothing. If the hotel is full, it costs $400 to move a guest to another hotel:

| Rooms sold | Average rooms used | Chance of moving at least one guest | Average guests moved | Average profit a night |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 95.0 | 0% | 0 | $14,250 |
| 102 | 96.9 | 3% | 0.04 | $14,513 |
| 103 | 97.7 | 11% | 0.14 | $14,598 |
| 104 | 98.4 | 23% | 0.37 | $14,617 |
| 106 | 99.4 | 56% | 1.29 | $14,394 |

At 104 rooms, profit is highest, but the hotel moves at least one guest on 23% of nights. At 103 rooms, that happens on 11% of nights, and profit is only $19 lower. That's probably a better choice, because $400 may not cover bad reviews and lost customers.

In practice, guests don't decide independently. A cancelled flight or conference can change many plans at once, so use data from similar nights and test the limit on past bookings. If guests pay even when they don't arrive, work out the profit again. The business sets this limit, and the night's `sell_limit` holds the result. Claims use the same update as before. Each change to the limit is approved, dated and limited to certain nights.

Before you allow overbooking, decide:

- Who gets moved? Ask for volunteers first.
- What does the guest get? For flights, US rules limit the required payment to [$1,075 or $2,150](https://www.govinfo.gov/content/pkg/FR-2024-10-24/html/2024-23588.htm), depending on the delay. Airlines can offer more. Other countries have their own rules.
- Who pays, and who approves it? Record each guest moved and the cost. Include that cost when you set the next limit.

Never overbook a limit that's there for safety, such as the size of a standing crowd. Don't overbook a specific seat either.

---

## 22. Selling in several places

If the box office, website and call centre all use the booking service, they follow the same rules. The harder cases are sales made somewhere else.

### Setting tickets aside

Suppose a travel company gets 500 standing tickets to sell until 1 May. They go in their own pool, `partner-a`. One transaction locks the two pools in order. It checks that the `standing` pool has at least 500 tickets left, lowers its `sell_limit` by 500, and raises `partner-a`'s limit by 500.

On 1 May, another transaction moves only the unsold tickets back. It lowers `partner-a`'s limit to its current `taken` and raises the limit of `standing` by the same amount. Tickets in unpaid holds still count towards `taken`, so they stay in `partner-a` for now. The job keeps running until none of those holds are left, so it also moves tickets that are released later. Numbered seats work in a similar way. Their `allocation` says who can buy them. A seat can be moved to `public` only if it's available, or its hold has expired.

### Sales made in another system

Hotels often sell rooms through partner sites that keep their own counts. If a partner sells the last room before its count is updated, the hotel hears about the booking after it has been made. The hotel can't reject it like a new request, because the guest already has a booking.

Save the booking under the partner's unique booking number, so that repeated messages don't create it twice. Add it to each night's `taken` even if that goes above `sell_limit`. Then open a case with an owner and a deadline. As with overbooking, the hotel might upgrade the guest, move them to another hotel or contact the partner. Any direct booking that's already been confirmed stays in place too.

If two partners sell the same specific room, only one can have it. Save both bookings, but tie the room to only one of them. The other goes to a case, so staff can find another room. Never replace one booking with the other without telling anyone.

To reduce these cases, send updates to partners quickly and keep the last few rooms off their sites. Compare confirmed bookings and the remaining count with each partner every day. If updates stop reaching a partner, ask it to stop selling. Until it confirms that it has, keep enough rooms back to cover what it might still sell.

A box office that has to work offline needs its own seats and tickets. Give them to it before it disconnects, and don't sell them anywhere else until it's connected again and its sales have been recorded.

---

## 23. Security and abuse

### Taking seats without buying them

A bot can hold seats, let the holds end and then hold them again, so nobody else can buy them. OWASP calls this [Denial of Inventory](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-021_Denial_of_Inventory.html). It's different from [scalping](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-005_Scalping.html), where someone buys the tickets to resell them.

- Allow each buyer to have only one active hold for an event. Check this in the same transaction as the ticket limit.
- After two of a buyer's holds for an event end without a checkout, don't give that buyer another. Count them in the booking database, so a new idempotency key or shopping pass doesn't reset the count.
- Look for accounts that often let holds end and share a card, device, address or network. Use several signs together, because many people can share one network.
- Monitor the share of seats in unpaid holds. If it rises quickly, check the accounts before changing the rules for everyone.

### Ticket limits

Section 11 checks each account's limit before it makes a hold. At checkout, Stagefern can also check the payment card and billing address, because one person might use several accounts. In the same transaction, it locks a row for each card and address, in order. It counts active holds and completed bookings that use them, then starts the checkout only if the limits allow it. To use this, put these rows between the buyer's row and the booking in the lock order. Use a code from Fernpay that identifies the card without storing its number. People can share a card or address, so staff need a way to review mistakes.

### Checking every request

- Take the buyer's id from the signed-in session or pass, never from the request body.
- Use long, random ids for holds. Still check that each hold belongs to the buyer, because someone else might find out its id. `h7` is a short name for this note.
- Check that the pass is for this event and allows these seats. The server sets the price, so never use one from the request.
- Verify each payment webhook, save it, and then process it, as [Payments and Ledgers](14-payments-and-ledgers.md#12-when-a-card-payments-result-is-unknown) explains.
- Make barcodes hard to copy. Changing them often helps, but an offline scanner needs a way to check the changing codes. Scanners also need to know which tickets are void.
- Staff tools use the booking service and save who made each change. Releasing many seats at once needs a second person's approval. Nobody should run one-off SQL changes on a live sale.
- Don't show buyers' details in the seat map, queue token, hold id or logs.

---

## 24. Several regions

### One place decides

Each event has one home region. Its claims, bookings and expiry jobs all use the primary database in that region. If two regions accepted claims separately, each could give 14C to a different person. Distant buyers can still load pages and the seat map from a nearby CDN. The extra network time affects only holds, checkouts and changes.

Each shard has the same five copies as in [Payments and Ledgers](14-payments-and-ledgers.md#22-several-regions): two in east, two in central and one in west. An ordinary commit waits until three copies have it, so at least one is outside the home region. That usually takes about 15 ms. The leader must be chosen safely, and the old one must be stopped before the new one accepts changes. The two copies left in a disconnected region can't form the required group of three.

### Which commits need to wait

A commit must wait if Stagefern will do something afterwards that a failover can't undo. These include starting a checkout, marking seats as sold, saving a cancellation or refund, creating a ticket, and making an offer that will be sent by email. Otherwise, a failover could lose a sale and sell the seat again. It could also lose the only record of a payment Stagefern has already asked for.

A buyer's own hold, or a release, doesn't need to wait, because nothing outside the database depends on it. PostgreSQL lets [each transaction choose](https://www.postgresql.org/docs/18/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT) whether to wait. A hold uses `SET LOCAL synchronous_commit = local`, which waits only for the primary's disk. A checkout uses the normal setting, `on`.

This works because copies receive database changes **in order**. Every copy with a later change also has all the earlier ones. If `booking-h7` has reached three copies, the hold it came from has too.

![The primary's log has hold h7, the start of booking-h7's checkout, 14C's sale, and then hold h9 on 14D. The first three changes have reached another region, but h9 hasn't. After a failover, 14C is still sold to booking-h7. H9 is gone and 14D is available. Dan's checkout for h9 is rejected, and no payment was requested.](assets/scarce-resource-reservation/16-failover.svg)

Suppose Dan holds 14D as `h9` just before the primary fails. If that hold hasn't reached another copy, the new primary doesn't have it and shows 14D as available. Someone else can hold the seat. If Dan tries to check out with `h9`, the new primary rejects it and no payment is requested. Dan loses the seat, but it isn't sold twice. At 12 holds a second, a copy that's 100 ms behind would be missing about one hold.

This simulation used 5,000 failovers. A commit that waits keeps its row locked until another region has the change:

| Version | Seats with two tickets | Payment requests with no record | Confirmed holds lost |
| --- | ---: | ---: | ---: |
| Every commit waits | 0 | 0 | 0 |
| This design: holds and releases don't wait | 0 | 0 | 1,038 |
| Only sales wait | 0 | 2,851 | 1,225 |
| Nothing waits | 2,653 | 2,851 | 1,225 |

"Only sales wait" shows why checkout must wait too. It didn't sell seats twice, but Stagefern had already asked for payments that the new primary had no record of. The simulation had a failover in every run and copied changes slowly, so failures happened much more often than normal.

Start by making every commit wait, because that's simpler. Only let holds skip it if their delay or the lock on a busy pool is a problem. This design needs a database with ordered replication and a setting for each transaction. Don't assume that every database works this way.

If a commit is waiting and the client disconnects, check the hold or payment step on the current primary. If the primary restarts during the wait, PostgreSQL [treats the transaction as committed](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION-HA), even if no other copy received it. Finding the change on the primary isn't enough to show that it's safe. A worker first makes its own commit that waits, and only then sends the payment step. This proves that the step has also been copied, because changes are copied in order.

### During a failover

1. Stop letting in new shoppers, and stop the old primary.
2. Choose a new primary that has all confirmed sales and payment steps. Update the routing, so API servers and workers use only that primary.
3. Keep claims, checkouts and expiry workers paused. Check that the new primary can save to three copies.
4. If the outage lasted a minute, add a minute to holds that haven't expired. Include holds that ended during the outage, as long as nobody has taken those seats. Check seats and pool holds. Don't change payment deadlines, because their normal checks will find late results.
5. Turn on claims and checkouts, followed by the expiry workers. Then let shoppers in slowly, while watching the database and payment results.

Step 4 is a product choice. A fixed rule, such as "add the length of the outage, up to 5 minutes", can apply to every buyer. Start the expiry workers after changing the deadlines. Otherwise, they could release seats before their extra time is added.

If east is cut off but still running, its old primary might still accept holds that don't wait. It can't start a checkout or save a sale, because it can't get three copies. The new primary doesn't know about those holds, so they can't be used there. When east comes back, its old primary must copy the new primary's history. Never merge the holds it accepted while it was cut off.

### What still works

The CDN can show event pages and the last saved seat map, with a warning that sales are paused. Queue positions stay the same. Don't show a claim, checkout or refund as successful until the new primary is ready. If Fernpay can't deliver a webhook during the outage, it tries again later. After recovery, workers also check every unfinished payment step.

---

## 25. Failure modes

### Two people have tickets for the same seat

Check the seat's row, both tickets and their bookings. The booking that matches the seat's hold id is the valid sale. The unique index should have prevented the second ticket, so look for a change made outside the booking service. Also check for data lost in a failover, a sale made while offline, or a scanner with an old list. Don't change the seat until staff choose what to do for both people. Use the cause to find any other seats with the same problem.

### Someone paid but has no ticket

Start with their booking. If it's `capturing`, check its payment step. If it's `paid`, check its tickets and the outbox event. Send the event again if needed. If it's `cancelled`, the payment needs to be cancelled or refunded, so check that step. Don't give back a seat that someone else has bought.

### Seats stay in `confirming`

Group these seats by the state and age of their bookings. If a booking is `authorizing` and past `confirm_by`, the deadline job isn't keeping up. Start it again, so it can cancel the booking and release its seats together. If the booking is `capturing`, keep its seats and check the payment. For a trip on two shards, check the saved decision. Don't release seats just because they've been `confirming` for a long time.

### Payments slow down or fail

If many checkouts are waiting, stop letting in shoppers before they tie up more seats. Keep unknown results pending, and don't start new payments for the same orders. When payments recover, check old steps at a limited rate, so they don't cause another outage. Bookings past `confirm_by` follow section 13's rules.

### Expired seats don't come back

Find the oldest expired hold and check the worker. For numbered seats without a waitlist, new claims can still take over expired seats, even though the map shows them as taken. With a waitlist, those seats have to wait for the worker. In pools, claims release some expired holds themselves, so also check whether those releases are failing.

### A pool's count is wrong

Pause sales from the pool and run the check in section 14. Compare releases that lowered `taken` with holds whose state changed. The difference usually comes from one job or tool that changed only one of them. Fix it before selling more. After two people approve the correction, use one transaction. Lock the pool, count its active holds again, and save the correct number.

### A pool looks sold out when it isn't

Check for expired holds, unfinished payments and units in other buckets. If each unit has its own row, check whether more rows should have been added. Also check whether other transactions had locked all the available rows. Look at the difference between `none_now` and `sold_out`. If claims return `sold_out` while some tickets are still on hold, buyers will leave too early.

<details><summary>The pool's count is right, but its tickets are in expired holds. Does the count need to be fixed?</summary>No. Until a hold's row changes to <code>released</code>, its units still count towards <code>taken</code>. The count is correct, but the worker or the claim's cleanup step is behind. Release each expired hold and subtract its units in one transaction. If you only lowered <code>taken</code>, the worker could later release the same holds and subtract their units again.</details>

### Claims are slow, or deadlocks increase

Check which rows have lock waits. A busy pool needs the options in section 15. If many claims are for the same seats, check how the best seats are chosen. After a deadlock, compare the SQL with the lock order in section 9. Repair scripts and cancellations often get this wrong. If waits are short but requests are slow, check whether something is keeping database connections open.

### Buyers keep hearing that seats are taken

Check how far the map is behind, and how many claims fail for each group of seats. Too many claims may be trying the same best group. There may also be too many shoppers for the number of seats left, or bots holding them. Let fewer people in as the event sells out.

<details><summary>The map shows 300 free seats, but almost every claim is rejected. Does that mean the claim code is broken?</summary>Not necessarily. Look up some of those seats on the primary. If their rows say <code>held</code>, <code>confirming</code> or <code>sold</code>, the claims are correct and the map is out of date. Check its last change and batch number, then rebuild it. If the rows are available, check their allocation, the buyer's access and limit, whether sales are open, and any lock timeouts. Don't change the claim so that it trusts the map.</details>

### The queue stops or lets in too many people

If it stops, check that the controller has the lease and can write to its database. Then check the number of current shoppers, the show-up estimate, and whether database or payment problems have stopped new entries. Don't let everyone in to fix it.

If too many people get in, set `let_in` to zero. Let current shoppers finish within their time limits. Check for old controllers, an incorrect show-up estimate, or too many passes. The limit on claims for each event gives you time to fix the problem.

### A bot is holding lots of seats

Compare unpaid holds with the cards, devices and networks used. Block the accounts for now and end their active holds. Use the release code, so that each seat and pool is updated safely. Review the results before blocking any wider groups, because real buyers may share those networks. Make sure that released seats go back on sale.

### A cancelled ticket gets someone in

Find the scanner's last update. If it was offline, its list may be old. If the seat was sold again, staff need to find somewhere else for one of the buyers. Stop reselling returned seats until all offline scanners have the latest list. Also check that the cancellation voided the ticket.

### A region fails

Follow section 24. Stop the old primary, and find a new one with every confirmed sale and payment step. Let in shoppers only after claims and checkouts work. Give buyers who lose a hold a clear message, and let them choose new seats if any are left. Check every unfinished payment step before saying that recovery is complete.

### What to monitor

| Measure | What it finds |
| --- | --- |
| Seats that don't match their bookings and tickets, with a target of zero | a double sale, or a step that didn't finish |
| Pools where `taken` is different from the units in their holds | tickets released twice or not at all |
| Oldest expired hold, for seats and pools | a slow expiry worker |
| Oldest `authorizing` booking past `confirm_by` | a slow deadline job |
| Oldest `capturing` booking, and payment steps by age | payments without a result |
| Share of seats held, confirming and sold | bots, payment problems or holds that are too long |
| Claims rejected because the seats are taken, by event and group of seats | too many shoppers, an old map, or everyone trying the same group |
| Lock waits, timeouts and deadlocks, by row type | busy rows or the wrong lock order |
| How far the seat map is behind | updates that are late |
| Queue positions called, people who show up and current shoppers | a queue that's too fast or too slow |
| Scanners that haven't had recent updates | cancelled tickets that might still work |

Page someone if a seat has two live tickets, or a pool's count doesn't match its holds. Keep barcodes and payment details out of logs.

---

## 26. Migration playbook (S1)

Start with one database, and add each part when you need it:

| Step | What it needs first | How to go back |
| --- | --- | --- |
| Conditional updates and hold ids | every path that changes a seat | Keep the new columns and stop using them. |
| `confirming` and payment steps | checkout, webhooks and deadline jobs that all use it | Stop new checkouts and let current ones finish before going back. |
| Expiry worker and live map | seat versions and monitoring | Turn off the live map and show the saved one. |
| Queue | tests of its speed, limits and failures | Keep it closed, or lower the rate. Don't remove the queue during a sale. |
| More shards | a way to pause events, and routes that can change | Move an event back with the same steps. |
| Buckets | code that can claim and release from several buckets | Stop new claims in the extra buckets, and wait for their holds to end before moving their units back. |

### Stopping double bookings in an existing system

1. Find every way that seats can be changed. Include admin pages, scripts, imports and partner sales.
2. Look for seats with more than one live ticket. Work out what should happen to each one before adding a unique index. Building the index fails if there are any left.
3. Add the new columns to existing seats and load their current state. Check the results before sending claims to the new code.
4. Move every way of changing seats to the booking service. Then remove the old code's permission to change them. One old script is enough to undo the new checks.
5. Run sales for a small event, compare seats with bookings and tickets, and then add more events.

### Moving holds out of Redis

Shopify [ran its Redis and MySQL systems together](https://shopify.engineering/scaling-inventory-reservations) before switching. Each reservation was written to both. While Redis was still the truth, Shopify compared the two. It then made MySQL the truth, and kept writing to both so that it could switch back. It moved one group of shops at a time, starting with the quietest.

Use the same approach. Before switching an event, check that both systems have the same holds. If they can't run together, stop new holds, and wait for existing holds and payments to finish. Then switch to the database. Don't run two separate sources of truth for one event.

### Pausing an event

Claims and checkouts check that the event is `on_sale`. But a transaction could read `on_sale`, and then commit after staff pause the event. Every booking transaction takes a shared lock to prevent this. To pause sales, take the same lock as exclusive:

```sql
BEGIN;
SELECT pg_advisory_xact_lock(:event_lock);     -- waits for this event's current transactions
UPDATE events SET state = 'paused' WHERE event_id = 'e7';
COMMIT;
```

Each booking transaction takes the shared lock and then reads the event in a separate statement. At Read Committed, a transaction that was waiting for the pause sees `paused` and stops. `event_lock` is a 64-bit number made from the event id. If two events get the same number, they might wait for each other, but they can't share seats by mistake.

Payment results, cancellations and releases can continue while sales are `paused`. They stop if the event is `moving` to another shard. This works only if every transaction that changes the event takes the shared lock and checks its state. That includes expiry and payment workers.

### Moving an event to another shard

It's best to place big events before their sale starts. If an event has to move later:

1. Copy its seats, holds, bookings, payment steps and tickets to the new shard. Then keep copying changes.
2. Use the exclusive lock to change its state to `moving`. After that commits, nothing else can change the event on the old shard.
3. Copy the last changes. Compare row counts, pool totals, unfinished payments and a hash of the rows on both shards.
4. On the old shard, change the event to `moved`, so it rejects late requests and sends them to the new shard. Then change the route. On the new shard, change the event from `moving` back to its earlier state, such as `on_sale`.
5. Keep the old rows for a limited time, but don't allow them to change.

If moving the event takes a minute, add that time to its active holds before sales start again. A payment worker checks the event's state under the shared lock before it starts a step. It might already be calling Fernpay when the event moves. Once the route changes, its result is saved to the new shard with the same key. Never run workers on both copies.

### Splitting a pool

Suppose a pool's limit is 100,000 and 20,000 are taken. In one transaction, lock the pool and add 15 buckets. Each starts with `taken = 0` and a limit of 5,000. The original bucket's limit becomes 25,000, and its 20,000 taken units stay there, because its holds already use bucket 0. The limits add up to 100,000, and all 16 buckets have 5,000 free units. Commit all 16 rows before any service uses them. Releases use the bucket saved with each hold.

To combine them again, stop new claims in the extra buckets. Release or sell their holds before moving unused limits back. Don't delete a bucket while any hold still uses it. Keep it for as long as the records of its sales.

### Adding the queue

Run the queue for a small event, but at first only use it to record what would have happened. Check sign-ins, shuffling, positions, passes and limits before using it to let people in. Test what happens if the controller stops, the number of shoppers jumps or payments fail. It should slow down or close each time, and never let everyone in. Then use it for larger sales. Practise the full sale before the first one that really needs it.

---

## 27. Staff-level tradeoffs

### Cost model (S2)

These prices are assumptions, so replace them with your own:

| Cost | Example | What changes it |
| --- | --- | --- |
| Queue status for `e42` | 360M requests and 180 GB an hour. At $1 a million requests and $0.05/GB, that's about $370. | how often phones check |
| Database | 8 shards × 5 copies = 40 servers. At $1,500 a month each, that's $720,000 a year, or 1.8 cents an order. | shards, copies and server size |
| Payment fees | At 2.9% plus 30 cents, a $90 order costs $2.91. For 40 million orders, that's $116 million a year. | order size and payment method |
| Customer support | If 0.5% of orders need help at $6 each, that's $1.2 million a year. | lost holds, double sales and unclear messages |
| Unsold tickets | If 1% of `e42` doesn't sell, that's 600 tickets, or $18,000. | hold length and how fast expired tickets return |

The queue costs about as much as four $90 orders bring in. The database costs far less than the payment fees. Reducing support costs or unsold tickets can save more than using fewer database servers, but compare each change with your own numbers.

The table doesn't include double sales. Each one can mean a refund, staff time, a replacement ticket and a customer who doesn't come back.

### Team boundaries (S3)

| Team | Owns | What others can rely on |
| --- | --- | --- |
| Booking | seats, pools, holds, bookings, payment steps and tickets | Only this team's service can change them. It provides claims, releases, checkouts and cancellations. |
| Queue | entries, positions and shopping passes | A signed pass shows who can shop, but never reserves a ticket. |
| Seat map | live updates and saved maps | The map is at most 2 seconds behind, and a claim always checks the database. |
| Payments (Fernpay) | card payments and refunds | It allows one open or paid payment for each order, and repeated keys are safe. |
| Event setup | seats, prices, sale times and limits | Changes are approved, and sales are paused for changes that affect them. |
| Entry | scanners and checking tickets | Scanners reject void tickets and show when they were last updated. |
| Partner sales | tickets set aside and imported bookings | Each partner booking number is saved once, and every conflict has an owner. |
| Trust and safety | account checks and bot signals | Checks finish before the sale. People can review mistakes. |

One team owns seats and bookings because one transaction has to change both. If partner sales or admin tools could update seats directly, their changes might skip the checks and lock order. The queue belongs to another team because its traffic and failures are different. If it's down, new shoppers have to wait, but current ones can finish.

### Consistency by component

| Data | Consistency | If it fails |
| --- | --- | --- |
| Seats, pool limits and holds | Each event has one primary. Changes are made in order. | Claims stop. Recent holds might be lost, but sales aren't. |
| Bookings, payment steps and tickets | Copies in two regions before an outside call or ticket delivery | Checkout stops. Payment workers continue after the database recovers. |
| Queue positions | Once assigned, they don't change. | No new people are let in. Signed tokens keep their places. |
| Seat map and counts | Usually up to 2 seconds old | Show the saved map with a warning. Claims check the database. |
| Payment results | Confirmed by Fernpay | Keep them pending and check again. |
| Offline scanners | The last update before they disconnected | Stop reselling returned seats before the doors open. |
| Imported partner bookings | Saved when Stagefern hears about them | Open a case for each conflict. |

### Comparing real systems

| System | How it works |
| --- | --- |
| Shopify | Reserves stock when payment starts. Its MySQL database has a limited number of [unit rows](https://shopify.engineering/scaling-inventory-reservations) for each item and location. |
| Ticketmaster | Opens its waiting room [15 to 30 minutes before a sale](https://blog.ticketmaster.com/how-ticketmaster-queue-works/). It says a few hundred people can shop at once. |
| Queue-it | Gives early arrivals [random positions](https://queue-it.com/blog/first-in-first-out-randomization) when the sale starts. People who arrive later join the end. |
| Cloudflare Waiting Room | Each data center decides who gets in using [recent traffic and shared limits](https://blog.cloudflare.com/how-waiting-room-queues). It also offers [random and first-come, first-served queues](https://developers.cloudflare.com/waiting-room/reference/queueing-methods/). |
| SeatGeek | A [2021 post](https://aws.amazon.com/blogs/architecture/build-a-virtual-waiting-room-with-amazon-dynamodb-and-aws-lambda-at-seatgeek) described using DynamoDB and Lambda. It created one access token for each available ticket, and released the token after the buyer finished or left. |
| AWS Virtual Waiting Room | [People got a queue number](https://aws.amazon.com/blogs/compute/introducing-aws-virtual-waiting-room/), checked the number being served, and exchanged theirs for a signed token. AWS has since [retired this solution](https://aws.amazon.com/solutions/implementations/virtual-waiting-room-on-aws/). |
| Stripe Checkout | Limits how long a payment page stays open and sends [an event when it expires](https://docs.stripe.com/payments/checkout/managing-limited-inventory). Your system still has to return the stock once. |

These examples don't show every detail of how each system works. Use them to compare options, and test the choices that matter for your own sale.

---

## 28. Canonical prompts

- **Ticketmaster**: seat rows, short holds, `confirming`, a shuffled queue and a live seat map. Add pools for standing tickets.
- **A flash sale, such as limited shoes**: a pool, with buckets or grouped claims if it gets busy. Start holds at payment so that abandoned carts don't reserve shoes.
- **Hotel booking**: one row for each room type and night. Choose rooms at check-in and set a careful overbooking limit. Record partner sales even if they go over it.
- **Airbnb**: usually one row for each home and night. Each home has few competing requests, so most of the traffic comes from search. Bookings from other calendars may arrive late.
- **Airline seats**: separate the number of fares sold from each physical seat. A trip with several flights may need section 19's steps. Overbooking has legal rules.
- **Train tickets**: each seat has bits for the parts of its route, so it can be sold again after someone gets off. Change the hold's state before clearing its bits.
- **Restaurants**: count tables of each size for each time, then choose one when the guests arrive. If two tables can be joined, reserve both rows together.
- **Meeting rooms or doctors**: use fixed slots when the times are set. For any start or end time, use a rule against overlaps. Include time zones and cleaning time.
- **Parking spaces or EV chargers**: a reserved space needs a row. If any space will do, use a pool for each time. Decide what happens if someone stays too long.
- **GPUs**: count the GPUs available in each period. Keep related GPUs together if the job needs a fast connection between them. Finding a set that works may need a scheduler.
- **Coupons**: use a limited pool, or one row for each code. Check the buyer and the coupon's overall limit in the same transaction.
- **Shop inventory**: keep stock for each warehouse. Reserve each item in a warehouse that can deliver it. A physical count is a fact and may lower the available stock below what's reserved, so open a case.

For each prompt, first say what the buyer gets: a specific item, any identical item, a date range, or parts of a trip. Then say when the hold starts, when payment can start, and whether another system can also sell it.

---

## 29. Drill questions

1. Cara and Dan ask for seat 14C at the same time. Trace both updates. What does each number of changed rows mean?
<details><summary>Answer</summary>Each conditional update needs to lock 14C's row. If Cara's gets it first, the seat becomes held by <code>h7</code> and Cara's update changes 1 row. Dan's update waits, then checks the new row. The seat is no longer available, so it changes 0 rows and Dan gets <code>taken</code>. If each request first read the row and then saved its own hold, both could see an available seat and both could be told that they got it.</details>

2. Cara needs 10 minutes to pay. Why not keep the transaction open with 14C locked?
<details><summary>Answer</summary>The connection and row lock would be used for 10 minutes, and losing the connection would roll everything back. Instead, a short transaction saves <code>h7</code> and its deadline, and then commits. Other transactions can use the database. They check the row, so they know that 14C is reserved. When Cara starts to pay, the seat moves to <code>confirming</code>, which doesn't expire with the hold.</details>

3. Cara asks for 14C while Dan asks for 14C and 14D. Cara gets the lock first. What happens to 14D, and why lock seats in order?
<details><summary>Answer</summary>Dan's transaction waits for 14C, then locks 14D. It sees that Cara already holds 14C, so it saves <code>taken</code> and leaves both seats as they are. 14D is still available. Every transaction locks seats in <code>seat_id</code> order, so two claims for the same seats can't wait for each other and cause a deadlock. In the simulation without this order, there were 29,032 deadlocks in 5,000 runs.</details>

4. Cara's claim commits, but the reply is lost. What if the app sends the same key again, uses it for another seat, or uses a new key? Why save failed claims?
<details><summary>Answer</summary>The same key and request return the saved <code>h7</code>, with the time left. If the key is used for another request, Stagefern rejects it. A new key can start a new claim, but if it asks for seats already in Cara's active hold, Stagefern returns that hold. Failed claims are saved too. Otherwise, a late copy of a failed claim might hold a seat for Cara after Cara has given up on it. A new attempt needs a new key.</details>

5. The limit is four tickets. Two claims for four seats, from the same buyer, start together. How do you prevent eight tickets?
<details><summary>Answer</summary>Both claims lock the same buyer's row in <code>event_buyers</code> before counting tickets. The second waits until the first commits. At Read Committed, its count runs as a separate statement and includes the first four seats, so it returns <code>over_limit</code>. Locking only the seats doesn't work, because the claims might choose different ones. Without the buyer lock, 8,919 of 10,000 simulation runs went over the limit.</details>

6. `h7` ends at 12:10:30. Cara's checkout, the expiry worker and Dan's claim arrive together. What can happen? Which clock decides, and when should each transaction read it?
<details><summary>Answer</summary>Whichever transaction gets the seat's lock first decides what happens. If Cara's checkout gets it before the deadline, the seat becomes <code>confirming</code>, and the worker and Dan's claim leave it alone. If the worker gets it after the deadline, the seat becomes available, and Cara's checkout finds no seats. If Dan's claim gets it after the deadline, <code>h8</code> replaces <code>h7</code> and Cara's checkout again finds nothing. Claims and checkouts read the database's actual time once, after taking their locks. That means a long wait can't use an old time. If the claim used <code>clock_timestamp()</code> directly for each row, its seats could get slightly different deadlines.</details>

7. A hold has three seats, but the box office takes one back by mistake. What should checkout do?
<details><summary>Answer</summary>It must change exactly as many seats as the hold originally had. It finds only two of the three, so it rolls back, and no payment starts. The buyer chooses again, or staff fix the hold. If it continued with two seats, the buyer could pay for three and get two. In the simulation, this charged 938 orders for more seats than they got.</details>

8. Why does the design need `confirming`? Can't it just check the hold again after payment?
<details><summary>Answer</summary>Checking again can still prevent a double sale. But if the hold ended during payment, someone else could now have the seat, so the approved payment would have to be cancelled. If payment collected the money immediately, it would need a refund. Moving the seats to <code>confirming</code> before payment stops the normal hold deadline from releasing them. In the simulation without it, 7,954 approved payments had to be cancelled because the seats had gone.</details>

9. Fernpay approves `p7` at 12:31, but `booking-h7` was cancelled at 12:25 and Dan bought 14C. What happens? What if the payment had collected money immediately?
<details><summary>Answer</summary>Stagefern saves the approval, sees that <code>booking-h7</code> is cancelled and cancels <code>p7</code>. Dan keeps 14C. Cancelling the booking and releasing its seat were in one transaction, so a late result couldn't mark that seat as sold. If the payment collected money straight away, Stagefern would refund Cara. It wouldn't give Cara back the seat.</details>

10. Why mark the seats as sold before collecting the money? What if collecting it later fails?
<details><summary>Answer</summary>If the money were collected first, the seat might be gone before Stagefern could save the sale. Marking the seats as sold first means that every collected payment belongs to a booking with its seats. If the payment's result is unknown, the booking stays <code>capturing</code>, its seats stay sold, and Stagefern keeps checking. If it definitely fails, one transaction cancels the booking and releases its seats. Stagefern then cancels any remaining authorization.</details>

11. Maya's app sends a request to release `h20` twice while the expiry worker also tries to release it. How does `taken` go down only once?
<details><summary>Answer</summary>Each transaction first tries to change <code>h20</code> from <code>held</code> to <code>released</code>. Only one can change 1 row. That same transaction lowers <code>taken</code> by two, so both changes commit together or neither does. The other transactions change 0 rows and leave <code>taken</code> alone. If each one lowered <code>taken</code> without checking the hold, the same tickets could be sold again.</details>

12. A pool says that all 6,000 tickets are taken, but 40 are in expired holds. What should a claim do?
<details><summary>Answer</summary>It rolls back, then uses a separate transaction to release expired holds from this pool and lower <code>taken</code>. If another transaction has already locked those holds, the claim waits a moment and tries again. After a few tries, it asks the buyer to try again if expired holds are still waiting. Otherwise, it saves <code>none_now</code> if tickets might come back, or <code>sold_out</code> if every ticket has been sold. A count that includes expired holds doesn't mean the event has sold out.</details>

13. `sku-5` needs 1,000 claims a second, but one row can handle only 50. What would you try?
<details><summary>Answer</summary>First, update the pool last, and don't make holds wait for another region. This may be enough for about 250 claims a second. For simple stock, use buckets with limits that add up to the same total. If one bucket can't fill an order, try the others and then combine units from several buckets before saying that none are left. If each unit has an id, use unit rows and <code>SKIP LOCKED</code>. If every commit must wait, save up to 100 claims together, while keeping each buyer's key and result separate. Measure each option on your own database before choosing it.</details>

14. A million people want 60,000 tickets at 10:00. Explain the queue and its main numbers.
<details><summary>Answer</summary>With three tickets in each order, there are 20,000 orders. If 45% of the people who start shopping buy tickets, the queue needs to let in about 44,444 people. At 20 a second, that takes 37 minutes. If each person shops for five minutes, about 6,000 people are shopping at once. If 70% of the people called show up, the queue calls about 29 positions a second. The CDN serves one status file to everyone. The database gets about 60 claims a second, not 50,000. If the queue fails, nobody new gets in, but current shoppers can finish.</details>

15. Why shuffle early entries? If the job restarts, how do positions stay the same? When can late entries get positions?
<details><summary>Answer</summary>Shuffling gives everyone who joined before the sale started an equal chance, so faster internet or bots don't help. Read the saved entries once, sort them with a hidden random seed, and save the order before giving out any positions. If the job restarts, it uses the same file and doesn't change positions it has already saved. Only give late positions after every early position has been saved. Otherwise, someone in the saved order could be treated as late.</details>

16. The viewer gets seat-map batch 4811, but the next one to arrive is 4813. Can it keep using the map? Can it use the map to decide who gets a seat?
<details><summary>Answer</summary>It can't apply 4813 yet, because 4812 may have changed a seat. It loads the saved map again, and then applies any later batches in order. If the map id has changed, it starts again with that map. Even a map that's up to date can be behind by the time someone claims a seat. A claim always uses the locked rows in the booking database.</details>

17. Zoe wants the same hotel room on Monday and Tuesday. When are nightly counts enough?
<details><summary>Answer</summary>They're enough if the rooms are identical and rooms are chosen at check-in. Each night must have space, and Zoe's two nights are claimed together. When Zoe arrives, the counts allow enough rooms for that stay and everyone already in a room, so at least one room is free. Nobody has been promised that room for the next night, so Zoe can keep it for both. If other guests have already been given different rooms, each night may have a free room, but not the same one. Fixed stays need their own pool, or a check that every stay can still get a room.</details>

18. `trip-5` needs flights on two shards. Flight `f1` is confirming, but `f2` hasn't replied. Can `f1`'s shard release its seat after a timeout? What if a release reaches `f2` before the request to confirm?
<details><summary>Answer</summary>Once <code>f1</code> is <code>confirming</code>, its shard can't decide on its own to release it. The trip's home shard must save a cancel decision first. The release then ends the hold on <code>f2</code>, even if it's still <code>held</code>. When the late request to confirm arrives, that hold is no longer active, so the shard says no. The release also ends the confirming hold on <code>f1</code>. The home shard keeps sending the cancel decision until both shards reply. In the simulation, a version that ignored early releases left 155 seats stuck in <code>confirming</code>.</details>

19. A primary fails just after Dan holds 14D as `h9`. Why can `h9` be lost without selling 14D twice? Why can't `booking-h7`'s checkout skip the wait?
<details><summary>Answer</summary>The new primary might not have <code>h9</code>, so 14D is available and someone else can hold it. Dan's checkout names <code>h9</code>, so the new primary rejects it without asking for a payment. A checkout must wait for another region because Stagefern asks Fernpay for a payment after it commits. Without the wait, the new primary might not have the booking or the payment step. Changes are copied in order, so a saved checkout also includes the hold and everything before it.</details>

20. Cara cancels seat 14C. How can Eli, who's first on the waitlist, get it before anyone else? What if a ticket scanner is offline?
<details><summary>Answer</summary>One transaction voids Cara's ticket, cancels the booking, saves the refund, and makes 14C available only to the waitlist. After that commit reaches another region, Stagefern asks for the refund. The waitlist worker checks Eli's ticket limit, claims 14C as <code>h30</code>, and waits for that commit to reach another region before emailing Eli. Claims can't take over expired seats while the waitlist is on. If a scanner can work offline, stop reselling returned seats until it has the list that shows Cara's ticket as void.</details>

21. A hotel has 100 rooms, and 5% of guests don't arrive. Should it sell 103 or 104 rooms? What should it do if a partner sells another room after it reaches the limit?
<details><summary>Answer</summary>With this note's costs, selling 104 rooms earns $19 more a night than selling 103. But the hotel would have to move a guest on 23% of nights, compared with 11%. If $400 doesn't cover all the costs of moving someone, 103 is probably better. Guests don't always decide independently, so test this on real bookings. If a partner reports a sale above the limit, it has already happened. Save it once under the partner's booking number, add it to <code>taken</code>, and open a case. Reject new requests, but don't reject that booking. Never overbook a safety limit or a specific seat.</details>

### Mistakes that cost points

- Reading whether a seat is available, then saving it in a separate step.
- Keeping a database transaction open while the buyer pays.
- Using Redis or the seat map as the final decision about who gets a seat.
- Letting a hold expire during payment.
- Letting an old payment result or release change a seat that now has another hold.
- Collecting money before the seats are marked as sold.
- Releasing an unpaid order's seats while its booking can still be approved.
- Starting a new payment when the last result is still unknown.
- Charging for three seats when checkout found only two.
- Locking rows in a different order in each transaction.
- Checking a buyer's ticket limit without locking something that all of their claims use.
- Lowering a pool's count without first changing the hold's state.
- Saying that a pool is sold out before checking its expired holds and other buckets.
- Sharding one event before measuring its database load.
- Letting the crowd in when the queue fails.
- Promising a specific room earlier than you need to.
- Using a timer on one shard to release a flight that's part of a trip on another.
- Skipping the wait for another region before starting a payment, issuing a ticket or sending an offer.

---

## 30. Quick reference

The 90-second answer: each numbered seat has one row. A claim uses a client key, locks the buyer and all its seats in order, reads the database's time once, and checks each seat before changing it. A short transaction saves the hold id, price and result. Holds that have expired can be taken over, and a worker releases the rest. If there's a waitlist, its worker claims returned seats first. Checkout checks every seat in the hold, moves them to `confirming`, and saves a booking and payment step in one transaction. Once that commit reaches another region, the payment can start. After it's approved, another transaction marks every seat as sold before the money is collected. If the booking is cancelled, the same transaction releases its seats. A late payment can then only be cancelled or refunded. A pool uses a limited count, and releasing a hold lowers the count only if that release changes the hold's state. A busy sale shuffles people who join early and limits how many can shop at once. It stops letting in new people if something fails. The map can be behind, but a claim always checks the database. If something outside the database depends on a commit, that commit waits for another region.

| Item | Value |
| --- | --- |
| `e42` | 60,000 tickets, 1 million people, 20,000 orders |
| Without a queue | 50,000 claims a second in the first minute |
| With a queue | 44,444 people let in at 20 a second, in 37 minutes |
| Shopping at once | about 6,000, with a limit of 12,000 |
| Database work for each sale | 60 claims, 12 holds and 9 orders a second; about 100 write transactions in total |
| Friday peak | 5,000 write transactions a second over 8 shards, or 625/s each |
| Countdown and hold | 10 minutes plus a 30-second grace period |
| 99% sold | 55 minutes; 5,913 tickets at most are held by people who leave |
| Map | 13.5 KB, up to 2 seconds behind, 24 Mb/s for 6,000 viewers |
| Pool row | 20 ms lock = 50 claims/s; 4 ms = 250/s |
| 16 buckets or groups of 100 | 4,000/s or 5,000/s, based on this note's estimates |
| `confirming` during a 15-minute payment outage | up to 24,300 tickets if checkouts keep starting |
| Five copies | two east, two central and one west; three needed before outside work |
| Hotel with 100 rooms | 103 rooms: moves a guest on 11% of nights; 104: 23% of nights |

The order to present in 45 minutes:

1. Ask whether buyers need a specific item, how many are in each order, how big the rush is and who else sells them.
2. Draw the seat's states. Explain the claim, the hold id and what happens when a hold expires.
3. Follow a hold through checkout, payment and ticket delivery, including a late payment.
4. Add identical units, then busy rows or dates if the prompt needs them.
5. Size the sale. Explain the queue, the seat map and how the system handles failures.
6. Finish with regions, cost, team boundaries and the migration plan.

---

## 31. Related notes and references

- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md) and [Concurrency Control](../06-consistency/02-concurrency-control.md): Read Committed, row locks and deadlocks.
- [Distributed Transactions](../06-consistency/03-distributed-transactions.md): two-phase commit, sagas and the outbox.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) and [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md): keys for claims and payment steps.
- [Consensus, Leases, and Fencing](../06-consistency/05-consensus-leases-and-fencing.md) and [Multi-Region and Disaster Recovery](../05-scaling-data/03-multi-region-and-disaster-recovery.md): electing a leader, stopping the old one, and recovering in another region.
- [Worked Key Designs](../03-data-modeling/04-worked-key-designs.md), [Index Fundamentals](../03-data-modeling/07-index-fundamentals.md), and [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): keys, indexes and busy rows.
- [Payments and Ledgers](14-payments-and-ledgers.md): Cara's payment `p7`, unknown results, refunds and posting money.
- [WebSockets and SSE](../01-request-path/03-websockets-and-sse.md): map updates and slow viewers.
- [Redis in a System Design](../13-redis/09-redis-in-a-system-design.md): leases, counters and data that Redis can lose.
- PostgreSQL 18: [Read Committed](https://www.postgresql.org/docs/18/transaction-iso.html#XACT-READ-COMMITTED), [locking clauses](https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE), [current time](https://www.postgresql.org/docs/18/functions-datetime.html#FUNCTIONS-DATETIME-CURRENT), [function volatility](https://www.postgresql.org/docs/18/xfunc-volatility.html), [range constraints](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT), [commit settings](https://www.postgresql.org/docs/18/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT), and [synchronous replication](https://www.postgresql.org/docs/18/warm-standby.html#SYNCHRONOUS-REPLICATION-HA).
- Shopify, [We replaced Redis with MySQL for inventory reservations, and it scaled](https://shopify.engineering/scaling-inventory-reservations) (2026): unit rows, extra stock rows and switching systems safely.
- Ticketmaster, [Taylor Swift: The Eras Tour Onsale Explained](https://business.ticketmaster.com/press-release/taylor-swift-the-eras-tour-onsale-explained/) (2022) and [How a Ticketmaster Queue Works](https://blog.ticketmaster.com/how-ticketmaster-queue-works/).
- TicketNews, [Ticketmaster President's Queue Comments Open New Transparency Questions](https://www.ticketnews.com/2026/05/ticketmaster-presidents-queue-comments-open-new-transparency-questions-over-ticket-sales-process/) (2026).
- Queue-it, [Why First-In-First-Out Queuing Isn't (Always) The Answer](https://queue-it.com/blog/first-in-first-out-randomization), and Cloudflare, [How Waiting Room makes queueing decisions](https://blog.cloudflare.com/how-waiting-room-queues).
- Hello Interview, [Design a Ticket Booking Site Like Ticketmaster](https://www.hellointerview.com/learn/system-design/problem-breakdowns/ticketmaster): a short interview example. It uses a Redis hold, then checks the seat in the database. If the hold ends during payment, it may need a refund. This note moves the seat to `confirming` first.
- OWASP, [Denial of Inventory](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-021_Denial_of_Inventory.html) and [Scalping](https://owasp.org/www-project-automated-threats-to-web-applications/assets/oats/EN/OAT-005_Scalping.html).
- University of Washington, [CSE 421 lecture on greedy algorithms](https://courses.cs.washington.edu/courses/cse421/23au/lectures/lecture05-greedy.pdf), and the summary of [Biró, Hujter and Tuza's paper](https://portal.mardi4nfdi.de/wiki/Item:Q1198648) (1992): choosing rooms when some stays are fixed.
