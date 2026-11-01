# Idempotency Tokens

The phone buzzes at 2:14 AM. On-call for the payments service. The message is short: "customer charged twice, finance escalating." You roll over, open the laptop, and start pulling logs while still half asleep.

The story rebuilds itself one timestamp at a time. A customer tapped *Pay* on the mobile app at 01:47:03. The request hit the API gateway, the gateway forwarded it to the payments service, the payments service called the card network, the card network said *approved*, and a row landed in the `charges` table. So far, so boring. This is the path you've watched run a billion times.

Then the customer's phone hopped between two cell towers. The TCP connection died somewhere between the gateway sending the `200 OK` and the phone receiving it. From the phone's point of view, the request just… stopped. No success. No error. A spinner, then a timeout.

The mobile app did what any reasonable mobile app does. It retried. At 01:47:19, the same `POST /charges` went out again, same card, same amount, same order ID in the body. The gateway didn't know it had already seen this one. The payments service didn't know either. The card network certainly didn't, to them this was just another authorization request with a different transaction ID, and they happily approved it again. Two rows in `charges`. Two real dollars off the customer's card. One very awake on-call engineer.

![A lost response leads the client to retry, and the retry charges the card a second time](assets/idempotency-tokens/01-retry-duplicates.svg)

You stare at the two rows. The code did exactly what it was written to do. Every service behaved correctly in isolation. No bug threw an exception, no database constraint was violated, no alert fired until finance noticed. And yet the system, taken as a whole, did the wrong thing.

This is the moment the idea of an *idempotency token* stops being a line item in an API design doc and starts feeling like something you wish you'd built six months ago. Somewhere in that retry, the second request should have arrived carrying a little piece of paper that said *"I am the same intent as the one you saw at 01:47:03."* And the server, on seeing that paper, should have refused to charge the card a second time and instead handed back the result of the first attempt, as if the retry had simply caught up to a job that was already done.

That's the whole idea, in one sentence. Everything from here is just *how to actually build the little piece of paper, and what the server has to remember to honor it.*


## 1. The network cannot tell you what happened

Before we touch any code, it's worth sitting with *why* the 2 AM incident wasn't a bug you can fix by being more careful. It's a property of the medium. Once you see it that way, the design moves later become obvious, they're the only moves available.

Picture the request again, but in slow motion. The client sends bytes. Those bytes travel through some number of routers, switches, NATs, load balancers, and TLS terminators, eventually landing at a server process. The server does some work: it inserts a row, charges a card, debits a balance. Then the server sends bytes *back*. Those bytes travel through the same hostile gauntlet in reverse. The client either receives them, or it doesn't.

Now ask the only question that matters: *if the client doesn't receive a response, what happened on the server?*

The honest answer is: the client cannot know. It could be any of these:

- The request never reached the server. Nothing happened. Safe to retry.
- The request reached the server, but the server crashed before doing the work. Nothing happened. Safe to retry.
- The server did the work, committed it, and then crashed before replying. The work *did* happen. Retrying will do it again.
- The server did the work, replied, and the reply was lost in transit. The work happened. Retrying will do it again.
- The server is still working on it right now. Retrying might race with the original.

These five cases look *identical* to the client. There is no packet you can sniff, no header you can read, no timeout you can tune that will distinguish them. This is sometimes called the *Two Generals Problem*: two parties communicating over an unreliable channel can never both be certain the other side knows what they know. It's not a Go problem or an HTTP problem or a cloud problem, it's an information-theoretic problem, and it predates computers.

So the client has exactly two choices. Give up after one try and risk losing work that actually succeeded. Or retry, and risk doing the work twice. Every real system picks "retry." Mobile apps retry, SDKs retry, service meshes retry, message queues redeliver, Kubernetes restarts pods mid-request. Duplicates aren't an edge case in a distributed system, they're the default delivery semantic. The industry has a name for it: at-least-once delivery.

You'll sometimes hear people promise *exactly-once delivery*. Be skeptical when they do. At the wire level, exactly-once delivery is impossible for the reasons above. What systems actually deliver, when they get it right, is *at-least-once delivery plus idempotent processing*. The network is allowed to deliver the message any number of times; the receiver makes sure only the first one has an effect. Together, these two halves produce the *appearance* of exactly-once. The idempotency token is the mechanism that turns the second half on for operations that aren't naturally idempotent.

Which means the problem can only be solved in one place. Not in the network, the network is allowed to duplicate. Not in the client, the client is allowed to retry. The duplicate suppression has to live at the application semantic layer, on the server, where someone actually understands what "the same charge" means. The network can tell you two TCP segments are the same bytes. Only your code knows that *charge $42 to card ending 4242 for order #91827* is the same business intent as the one that came in sixteen seconds ago.

That gives the contract the server has to honor:

> Given two requests carrying the same idempotency token, the server must commit the underlying operation at most once, and must return the same response to every caller, whether they were the first to arrive, the tenth retry, or a confused replay six hours later. Outside the token's lifetime, the server makes no such promise.

Three things sit inside that contract, and we'll have to design for each of them in turn: a way to *recognize* a repeat (the token and where it's stored), a way to *prevent* concurrent duplicates from both committing (a lock or a uniqueness constraint), and a way to *replay the original answer* (the cached response). Miss any of the three and you have a system that looks correct in testing and quietly double-charges customers under load.


## 2. The token itself

Before any server code, be precise about what the server receives. The token sounds trivial, "just a unique string, right?", but every choice about it has a consequence that surfaces later, usually in production. Four choices matter: who generates it, what goes in it, how it travels, and how long it lives.

### Who generates it

This is the question people get wrong most often, so it goes first. The client generates the token, not the server. Always. If the server generates it, you've solved nothing. The client still has to make a request to *get* the token, and if that request retries, you're back to the original problem one level up. The token has to exist on the client *before* the request goes out, so that the retry of that same request can carry the same token.

Concretely, the moment to mint a token is the moment the user expresses intent. In a mobile app, when the user taps *Pay*, not when the request is about to be sent. The token belongs to the *intent*, not to the network attempt. Every retry of that intent reuses it. A new intent. The user taps *Pay* again after seeing an error screen, gets a fresh one.

```go
// On the client, the moment the user commits to the action:
type ChargeIntent struct {
    OrderID        string
    AmountCents    int64
    Card           CardRef
    IdempotencyKey string // minted once, here, and reused across retries
}

func newChargeIntent(order string, amount int64, card CardRef) ChargeIntent {
    return ChargeIntent{
        OrderID:        order,
        AmountCents:    amount,
        Card:           card,
        IdempotencyKey: uuid.NewString(), // UUIDv4, generated once per intent
    }
}
```

The retry loop sits *outside* this function. The intent, including the key, gets persisted to local storage before the first attempt, so that if the app crashes and restarts mid-payment, the next attempt still uses the same key. If you only hold the key in RAM, an app restart will mint a new one, and you'll double-charge anyone whose phone died at the wrong moment.

### What's in it

Three properties matter. The token must be unique enough that two different intents will never collide. It must be opaque. The server should treat it as a meaningless byte string, never parse it for meaning. And it must be client-controlled: anyone with the client SDK can pick the value, so it cannot carry trust on its own.

The boring, correct answer is a random UUIDv4 or a 128-bit random string. UUIDv4 gives you 122 bits of randomness, which is enough that the global birthday-collision probability is effectively zero even at planet-scale traffic. ULIDs are also fine and have the small advantage of being lexicographically sortable by time, which can help when you want to index them in a database. Anything shorter than 64 bits of entropy is a future incident waiting to happen.

There is one anti-pattern worth naming, because smart engineers reinvent it every couple of years: using a hash of the request payload as the idempotency key. It looks elegant. It also breaks the moment a legitimate user does the same thing twice on purpose. A customer who tips their driver $5, then a minute later tips them another $5, has produced two requests with identical payloads. If your "token" is `sha256(payload)`, the second tip silently becomes a no-op that replays the first response. The user thinks they tipped $10, the driver got $5, and you find out three weeks later from a support ticket. The token must identify the *intent*, which is something only the client knows. Payload hashes confuse "same bytes" with "same intent," and they are not the same thing.

### Where it rides on the wire

By convention, the token goes in a request header named `Idempotency-Key`. Stripe popularized this in 2015 and it's now the de facto standard, GitHub, Square, Adyen, PayPal, and most modern payment and provisioning APIs all use the same header name. There's an active IETF draft to standardize it, but the convention is already universal enough that following it is the right default.

```http
POST /v1/charges HTTP/1.1
Host: api.example.com
Idempotency-Key: 8f2c1d3a-4e5b-4a8f-9c0d-1e2f3a4b5c6d
Authorization: Bearer ...
Content-Type: application/json

{"order_id": "91827", "amount_cents": 4200, "card_ref": "card_abc"}
```

Why the header and not a body field? Two practical reasons. First, the token applies uniformly to every endpoint that needs idempotency, so it shouldn't pollute every request schema. Second, middleware, gateways, proxies, observability, can read headers without parsing the body, which makes it easy to log, rate-limit, or sample on the key without touching application code.

A few scope rules that save pain later. The key's namespace is *(authenticated principal, endpoint)*, not global. Two different customers sending the same UUID by coincidence must not collide. Replaying yesterday's `POST /charges` token against `DELETE /charges/123` must not match. The server's storage key should look like `idem:{tenant_id}:{route}:{token}`, and you should reject, not replay, a token that arrives at a different route than the one it was first seen on.

### How long it lives

A token isn't remembered forever. It has a lifetime, after which the server forgets it ever existed and a request bearing it will be treated as brand new. The lifetime is a tradeoff: longer means more storage and more protection against very late retries; shorter means cheaper and less risk of replaying a stale response after the underlying state has moved on.

The industry settled on a narrow range. Stripe keeps keys for 24 hours. Square keeps them for around the same. AWS services vary, DynamoDB's `ClientRequestToken` is good for 10 minutes, S3's multipart upload IDs live until you abort or complete. The right answer for your service depends on how long a client could reasonably keep retrying. A mobile app retrying through a bad network might keep trying for hours. A server-to-server call inside a single deployment might give up in seconds. Pick a window that comfortably covers the longest reasonable retry chain, and no longer.

One subtle rule about lifetime: the *response* you cached has to remain valid for the *whole* lifetime of the token. If you cache the `200 OK` for a charge for 24 hours, but the charge gets refunded six hours later, a retry at hour seven will still get back the original "approved" response. That's usually fine. The retry is asking *"did my charge succeed?"* and the honest answer is *"yes, it did, what happened to it afterward is a different question."* But it's worth being explicit about: the token replays the *outcome of the original request*, not the *current state of the resource*.

That's the whole anatomy: a random, opaque, client-minted string, tied to an intent, scoped per principal-and-route, carried in a header, and remembered by the server for a bounded window. With that in hand, we can finally turn to the server and ask the question we've been circling: *what does the handler have to do, in what order, to honor the contract?*


## 3. The naive handler, and how it breaks

Start with the most obvious implementation. Read the header, check a map, return the cached response if this token has been seen before, otherwise do the work and remember the answer. The map is guarded by a mutex, so concurrent requests cannot corrupt it.

```go
type cachedResponse struct {
    Status int
    Body   []byte
}

type NaiveIdempotentCharger struct {
    mu    sync.Mutex
    seen  map[string]cachedResponse // key -> response
    cards CardNetwork              // talks to Visa/Mastercard
    db    *sql.DB
}

func (h *NaiveIdempotentCharger) Charge(w http.ResponseWriter, r *http.Request) {
    key := r.Header.Get("Idempotency-Key")
    if key == "" {
        http.Error(w, "missing Idempotency-Key", http.StatusBadRequest)
        return
    }

    // 1. Have we seen this token before?
    h.mu.Lock()
    if prev, ok := h.seen[key]; ok {
        h.mu.Unlock()
        w.WriteHeader(prev.Status)
        w.Write(prev.Body)
        return
    }
    h.mu.Unlock()

    // 2. We haven't. Do the work.
    var req ChargeRequest
    json.NewDecoder(r.Body).Decode(&req)

    authID, err := h.cards.Authorize(req.Card, req.AmountCents) // slow: 200–800ms
    if err != nil {
        http.Error(w, err.Error(), http.StatusBadGateway)
        return
    }
    _, _ = h.db.Exec(`INSERT INTO charges (auth_id, amount) VALUES ($1, $2)`,
        authID, req.AmountCents)

    body, _ := json.Marshal(ChargeResponse{AuthID: authID, Status: "approved"})

    // 3. Remember the answer for next time.
    h.mu.Lock()
    h.seen[key] = cachedResponse{Status: 200, Body: body}
    h.mu.Unlock()

    w.WriteHeader(200)
    w.Write(body)
}
```

Read it once. It feels right. There's a check, there's the work, there's a write-back. The mutex protects the map. If you stub out the card network in a unit test and fire two requests with the same key sequentially, the second one returns the cached response. The test goes green. You ship it. For a week, in low-traffic staging, nothing goes wrong.

Then production happens.

### The race

Imagine the same scene as our 2 AM incident, but this time the customer's phone retries quickly. The original request and the retry are both in flight at the same moment. Two goroutines enter `Charge` carrying the same `Idempotency-Key`. Walk through them line by line:

```text
t = 0 ms    G1: locks mu, reads seen[key], miss, unlocks mu
t = 1 ms    G2: locks mu, reads seen[key], miss, unlocks mu  ← uh oh
t = 2 ms    G1: calls cards.Authorize(...)   (will take 400 ms)
t = 3 ms    G2: calls cards.Authorize(...)   (will take 400 ms)
t = 402 ms  G1: card network approves auth_id=A1
t = 403 ms  G2: card network approves auth_id=A2
t = 404 ms  G1: INSERT INTO charges (A1, ...)
t = 405 ms  G2: INSERT INTO charges (A2, ...)
t = 406 ms  G1: locks mu, writes seen[key] = {A1 approved}, unlocks
t = 407 ms  G2: locks mu, OVERWRITES seen[key] = {A2 approved}, unlocks
t = 408 ms  G1: returns 200 with A1 to its caller
t = 409 ms  G2: returns 200 with A2 to its caller
```

The customer was charged twice. Both responses claim success. The cache now holds A2, so the *third* retry, which is what the 2 AM incident actually was, will get back A2's auth ID, not A1's. We didn't just double-charge; we lied about which auth ID was canonical.

This is the same outcome as the original bug. The idempotency layer didn't help. The mutex made us *feel* safe, but it only protected the integrity of the map, not the integrity of "at most one charge per token."

### Where exactly did it fail

Stare at the timeline and the failure mode is obvious. The mutex was held during the *check* and the *write*, but it was released for the entire 400 ms of `cards.Authorize`. That gap is the race window. Anything that arrives during the gap sees a miss, even though another goroutine is mid-flight on the same key.

You might be tempted to fix this by holding the mutex across the whole handler, check, charge, write-back, all under one lock. Don't. That mutex is global. Holding it across a 400 ms card-network call means *every* charge in the system, even ones with different keys, serializes behind every other charge. Throughput collapses from thousands per second to two-and-a-half. You've turned a correctness bug into an availability bug.

The real issue is deeper than mutex placement. There are actually two distinct failures braided together here, and we need to separate them before we can fix them.

Failure 1: the check-and-act gap. Between "I checked and it wasn't there" and "I wrote that it's there now," other goroutines are free to do the same check and reach the same conclusion. This is the classic *time-of-check to time-of-use* (TOCTOU) race. The fix isn't a bigger mutex, it's making the *claim* of the key atomic with the *check* of the key. Database-people know this move: `INSERT ... ON CONFLICT DO NOTHING` does it in one round trip. Redis-people know it as `SET NX`. Either way, the primitive we need is "atomically reserve this key, telling me whether I was the first."

Failure 2: the in-memory map. `h.seen` is a `map` in one Go process. The moment you run two replicas of this service behind a load balancer, which you will, on day one of production, the retry can land on a different pod that has never heard of this key. Both pods will hit the card network. Both pods will write to their own local maps. The mutex on either pod was guarding the wrong thing all along: the shared state of "have we seen this token" doesn't live in any single process's RAM. It has to live somewhere both replicas can see, with semantics strong enough to support the atomic claim from Failure 1.

So the naive handler taught us two things by failing. The token's storage has to be shared across all servers that might handle the retry, and the act of claiming a token has to be atomic with checking for it. One operation, not two. A handler that satisfies both can finally honor the contract from section 1.

Which lands us, naturally, at the next question: where do we put the token, and what's the smallest atomic operation we can express on that store?


## 4. Where the token lives

The naive handler failed because the store was in-process. So the store has to move out, somewhere both pods, both regions, both deployments can see it. In practice there are three places real systems put it. They all *work*, in the sense of preventing duplicates. They differ in what guarantees they offer when the world misbehaves: when a process crashes mid-handler, when the storage system and the business database disagree, when the network drops the response after the work has committed.

The right way to choose between them is to ask, for each option, *what atomic operation does it give me, and what crash story does it leave open?* Here's the table.

| Option | Atomic claim primitive | Same atomic unit as the business write? | Crash-after-DO story | When to pick it |
|---|---|---|---|---|
| A. Same Postgres transaction as the business write | `INSERT INTO idempotency_keys ... ON CONFLICT DO NOTHING` inside the same `BEGIN ... COMMIT` as the business `INSERT` | Yes. Token row and business row commit or roll back together. | Cannot happen, either both rows exist or neither does. The crash is invisible to the client; the retry re-does the work cleanly. | Default. Pick this whenever the business write is a single transactional database. Strongest semantics, simplest mental model. |
| B. Redis with `SET NX EX` | `SET idem:{key} pending NX EX 86400` returns OK if claimed, nil if duplicate. | No. Redis and Postgres are separate systems with no shared transaction. | Possible. The card network call commits, then the process dies before writing the response back to Redis. The Redis row is still `pending`. A later retry sees `pending`, times out, and re-charges, *unless* you've also made the card network idempotent (which you should). | Pick when the business side effect is *not* a database write (e.g., calling an external API, sending an email, enqueueing a job). Or when you need millisecond-scale claim latency at very high QPS and you can tolerate the crash gap. |
| C. Dedicated idempotency table, separate transaction from business write | Postgres `INSERT ... ON CONFLICT` on a token row, in its own transaction; business write happens in a second transaction. | No. Two transactions, two commit points. | Same as Redis, claim commits, business write fails or crashes, or vice versa. You either leak a `pending` row or commit work without recording it. | Pick when business writes span multiple stores (Postgres + S3 + Kafka) and there's no single transaction that covers them all. You're essentially building a tiny two-phase commit, by hand, with reconciliation. |

A few things worth unpacking from that table, because the "Same atomic unit" column is doing more work than it looks.

### Why option A is the answer when you can have it

The reason option A is the default isn't that Postgres is faster than Redis. It usually isn't. It's that option A *makes the crash-after-DO problem impossible by construction*. Look at the sequence:

```go
tx, _ := db.BeginTx(ctx, nil)
// 1. Atomically claim the token. If a row already exists with this key,
//    INSERT returns 0 rows affected and we know it's a duplicate.
res, _ := tx.ExecContext(ctx, `
    INSERT INTO idempotency_keys (key, status, created_at)
    VALUES ($1, 'pending', now())
    ON CONFLICT (key) DO NOTHING
`, key)
n, _ := res.RowsAffected()
if n == 0 {
    // duplicate, read existing row and replay
    tx.Rollback()
    return replayFromStore(ctx, db, key, w)
}

// 2. Do the business write in the same transaction.
_, err := tx.ExecContext(ctx,
    `INSERT INTO charges (auth_id, amount) VALUES ($1, $2)`,
    authID, amount)
if err != nil {
    tx.Rollback()
    return
}

// 3. Update the token row with the response, still in the same tx.
tx.ExecContext(ctx, `
    UPDATE idempotency_keys
       SET status = 'completed', response = $2
     WHERE key = $1
`, key, responseBytes)

tx.Commit() // <-- single atomic point. Both rows visible, or neither.
```

The whole handler has exactly one moment of truth, `tx.Commit()`. Before it, nothing is visible to anyone else. After it, the token row, the business row, and the cached response are all visible together. There is no observable intermediate state. A crash anywhere before `Commit` is indistinguishable from a request that never arrived, and that's *exactly* the semantic the retry contract wants.

Notice what's missing: there's no separate "lock," no `SELECT ... FOR UPDATE`, no second round-trip. The unique constraint on `idempotency_keys.key` *is* the lock, and `ON CONFLICT DO NOTHING` *is* the test. The database is doing one job, enforce a uniqueness invariant, and we're getting the atomic check-and-claim for free as a side effect of that one job.

There is one wrinkle, which section 6 names and the external-effects note handles: the card network call from section 3, `cards.Authorize`, is an *external* side effect. It cannot be inside a database transaction, because you cannot roll back a real-world money movement. We'll deal with that asymmetry head-on in the pending-state discussion below. For now, treat option A as the right pattern when the side effect *is* the database write.

### Why option B (Redis) is tempting and what it costs

Redis is genuinely faster, sub-millisecond claim, no row-level lock contention, trivially horizontally scalable, and the `SET key value NX EX seconds` command does the atomic claim in a single operation. For high-QPS systems where the idempotent operation isn't itself a database write, Redis is the right call.

```go
// Claim the token in Redis. NX = only if not exists. EX = TTL in seconds.
ok, err := rdb.SetNX(ctx, "idem:"+key, "pending", 24*time.Hour).Result()
if err != nil { /* hard fail, don't proceed without a claim */ }
if !ok {
    // duplicate, fetch and replay the stored response
    return replayFromRedis(ctx, rdb, key, w)
}
// ... do the work ...
// ... then write the response back ...
rdb.Set(ctx, "idem:"+key+":resp", responseBytes, 24*time.Hour)
```

The thing Redis cannot do, and this is the cost, is *commit Redis state and external state in the same atomic step*. If the handler crashes between claim and response-write, the Redis row stays `pending` until its TTL expires. A retry arriving during that window sees `pending` and has to make a choice: wait, fail, or assume the original is dead and re-do the work. None of those choices is free. If you wait, retries pile up against a dead handler. If you fail, the client sees an error after a successful charge. If you re-do the work, you double-charge unless the downstream side effect (the card network) is *also* idempotent on something, at which point you've pushed the problem one layer deeper, where it has to live anyway.

The honest summary: Redis-based idempotency works when you can lean on a second layer of idempotency *inside the side effect itself*. The card networks already have this. Every authorization carries its own client-supplied request ID and they de-duplicate on it. So Redis-based idempotency on top of an idempotent downstream is a perfectly reasonable design. Redis-based idempotency on top of a non-idempotent downstream is a trap.

### Why option C exists at all

When your "business write" is actually a write to Postgres *and* a publish to Kafka *and* an S3 upload, no single transaction covers all three. The token row has to live somewhere, usually in Postgres alongside the relational portion of the write, but the act of claiming the token and the act of doing the work are no longer one atomic step. You're now in a world where you might have a committed token row referencing work that only partially happened, or fully completed work with no token row to remember it by.

The way real systems handle this is the *outbox pattern*: write the token row, the business row, *and* a record of the side effect (the Kafka message, the S3 upload intent) all into the same Postgres transaction, then have a separate worker drain that "outbox" table and perform the external effects with their own per-message idempotency. The token row in the API handler is then back to being option A, it's just that the work it commits is "enqueue the side effect," not "do the side effect." The outbox belongs to [Distributed Transactions](03-distributed-transactions.md), but the shape is worth knowing here: when option A looks impossible because your writes span systems, the answer is usually *make the writes single-system again via an outbox*, not *give up on transactional idempotency*.

### So which one

The decision tree is shorter than the table suggests:

1. Is the side effect a single transactional database write? Use option A. Done.
2. Is the side effect an external call to an already-idempotent service (a payment processor with its own request IDs, a cloud API with `ClientRequestToken`)? Use option B. The composition of "Redis claim" plus "downstream idempotency" gives you the same guarantees as A.
3. Does the side effect span multiple stores? Use option A on an *outbox* table, and let a worker do the spans with its own idempotency.

Notice what we did *not* recommend: option C as a standalone choice. A dedicated idempotency table whose transactions are decoupled from the business write is the worst of both worlds. You keep all the operational complexity of two systems while losing the atomicity that makes option A correct. If you find yourself reaching for it, you're usually one design move away from an outbox.

With the storage question answered, we can finally write the full handler. The one that fixes both failures from section 3 and honors the contract from section 1. That's the next section.


## 5. The full Postgres handler

Here is the canonical implementation, option A from section 4, with every piece in place. To keep the focus on the idempotency layer itself, we'll model the side effect as a row insert into a `charges` table. (External effects like calling the card network add one wrinkle, which we'll handle in the next section.) Everything in this handler runs in a single Postgres transaction.

### The schema

Start with the table. Look at it carefully. Every column earns its place.

```sql
CREATE TABLE idempotency_keys (
    key             TEXT        PRIMARY KEY,
    request_hash    BYTEA       NOT NULL,         -- SHA-256 of the canonical request
    status          TEXT        NOT NULL,         -- 'pending' | 'completed'
    response_status INT         NULL,             -- HTTP status of the cached response
    response_body   BYTEA       NULL,             -- cached response body
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ NULL
);

CREATE INDEX idempotency_keys_created_at_idx
    ON idempotency_keys (created_at);  -- for the janitor that deletes expired rows
```

`key` is the primary key. The `Idempotency-Key` header value, scoped per principal and route as we discussed (`tenant:route:key` if you want one global table, or one table per service if your routing is simpler). The `PRIMARY KEY` constraint is the *only* lock we need; it's what makes the claim atomic.

`request_hash` is the SHA-256 of the canonical request body. We store it so we can detect a client misusing the key, same key, *different* body, and reject the call instead of silently replaying the wrong response. Section 7 gives this case its full treatment, but the column belongs on the table from day one.

`status` is the two-state machine: `pending` while the work is in flight, `completed` when the response is final. In option A, status is *always* `completed` by the time anyone outside the transaction can see the row, but we still store it, because (a) it costs nothing and (b) it's the same schema we'll need the moment we have to handle external side effects in the next section.

`response_status` and `response_body` are the cached response. They're what we replay to every retry that arrives after the first commit.

`created_at` powers the TTL janitor, a background job that deletes rows older than the lifetime we picked back in section 2 (24 hours, say). The token table grows linearly with traffic if you don't prune it.

### The handler

Now the code. Read it once top to bottom, then we'll walk through the parts that matter.

```go
type ChargeRequest struct {
    OrderID     string `json:"order_id"`
    AmountCents int64  `json:"amount_cents"`
    Card        string `json:"card_ref"`
}

type ChargeResponse struct {
    AuthID string `json:"auth_id"`
    Status string `json:"status"`
}

type Server struct {
    db *sql.DB
}

func (s *Server) Charge(w http.ResponseWriter, r *http.Request) {
    ctx := r.Context()

    key := r.Header.Get("Idempotency-Key")
    if key == "" {
        httpError(w, http.StatusBadRequest, "missing Idempotency-Key header")
        return
    }

    bodyBytes, err := io.ReadAll(io.LimitReader(r.Body, 1<<20))
    if err != nil {
        httpError(w, http.StatusBadRequest, "cannot read body")
        return
    }
    reqHash := sha256.Sum256(bodyBytes)

    var req ChargeRequest
    if err := json.Unmarshal(bodyBytes, &req); err != nil {
        httpError(w, http.StatusBadRequest, "invalid JSON")
        return
    }

    // One transaction covers: the claim, the business write, the response cache.
    tx, err := s.db.BeginTx(ctx, &sql.TxOptions{Isolation: sql.LevelReadCommitted})
    if err != nil {
        httpError(w, http.StatusInternalServerError, "tx begin failed")
        return
    }
    defer tx.Rollback() // no-op if we Commit; safety net if we return early.

    // ---- 1. Atomically claim the key. ----
    res, err := tx.ExecContext(ctx, `
        INSERT INTO idempotency_keys (key, request_hash, status)
        VALUES ($1, $2, 'pending')
        ON CONFLICT (key) DO NOTHING
    `, key, reqHash[:])
    if err != nil {
        httpError(w, http.StatusInternalServerError, "claim failed")
        return
    }
    rows, _ := res.RowsAffected()

    if rows == 0 {
        // ---- 2a. Duplicate. Read the existing row and replay. ----
        var existingHash []byte
        var status string
        var respStatus sql.NullInt64
        var respBody []byte
        err := tx.QueryRowContext(ctx, `
            SELECT request_hash, status, response_status, response_body
              FROM idempotency_keys
             WHERE key = $1
        `, key).Scan(&existingHash, &status, &respStatus, &respBody)
        if err != nil {
            httpError(w, http.StatusInternalServerError, "lookup failed")
            return
        }

        if !bytes.Equal(existingHash, reqHash[:]) {
            // Same key, different payload, a client bug or an attack.
            httpError(w, http.StatusUnprocessableEntity,
                "Idempotency-Key reused with different request body")
            return
        }

        // In option A, status is always 'completed' once visible. The pending
        // row only existed inside the original (uncommitted) transaction.
        // The 'pending' branch matters for option B and for the next section.
        if status != "completed" {
            httpError(w, http.StatusConflict, "request still in flight")
            return
        }

        tx.Rollback()
        w.Header().Set("Idempotent-Replayed", "true")
        w.WriteHeader(int(respStatus.Int64))
        w.Write(respBody)
        return
    }

    // ---- 2b. We claimed it. Do the business write. ----
    authID := newAuthID() // a local UUID; the real external call is its own note
    if _, err := tx.ExecContext(ctx, `
        INSERT INTO charges (auth_id, order_id, amount_cents, card_ref)
        VALUES ($1, $2, $3, $4)
    `, authID, req.OrderID, req.AmountCents, req.Card); err != nil {
        httpError(w, http.StatusInternalServerError, "charge write failed")
        return
    }

    // ---- 3. Cache the response, mark completed, all in the same tx. ----
    respBody, _ := json.Marshal(ChargeResponse{AuthID: authID, Status: "approved"})
    if _, err := tx.ExecContext(ctx, `
        UPDATE idempotency_keys
           SET status = 'completed',
               response_status = $2,
               response_body = $3,
               completed_at = now()
         WHERE key = $1
    `, key, http.StatusOK, respBody); err != nil {
        httpError(w, http.StatusInternalServerError, "response cache failed")
        return
    }

    // ---- 4. One commit. Everything becomes visible at the same instant. ----
    if err := tx.Commit(); err != nil {
        httpError(w, http.StatusInternalServerError, "commit failed")
        return
    }

    w.Header().Set("Content-Type", "application/json")
    w.WriteHeader(http.StatusOK)
    w.Write(respBody)
}

func httpError(w http.ResponseWriter, code int, msg string) {
    w.Header().Set("Content-Type", "application/json")
    w.WriteHeader(code)
    json.NewEncoder(w).Encode(map[string]string{"error": msg})
}
```

That is the whole handler, about sixty meaningful lines. Four parts of it earn their keep.

### The claim is the lock

![Checking for the key before inserting leaves a race; inserting it as the claim lets the constraint decide](assets/idempotency-tokens/02-claim-is-the-lock.svg)

The line `INSERT ... ON CONFLICT (key) DO NOTHING` is doing every bit of synchronization work in this handler. There's no `SELECT FOR UPDATE`, no advisory lock, no mutex, no Redlock. The Postgres primary key constraint is a globally consistent serialization point: at most one transaction can successfully insert a given `key`. Every concurrent retry, across every pod, every region, every retry attempt, funnels through that one constraint.

The `rows == 0` branch is how we distinguish "I was first" from "someone else beat me." It's free; Postgres already had to do the conflict check, we're just reading the result. Compare this to the naive handler's check-then-act pattern and you can feel the difference: we never *check* whether the key exists, we just try to insert it. The answer to "does it exist?" is a side effect of trying.

### Why the transaction wraps the business write

This is the move that closes both gaps from section 3. The `charges` insert happens in the *same transaction* as the token claim and the response cache. There is no commit between them. So three outcomes, and only three:

1. We get to `tx.Commit()` and it succeeds. The token row, the charge row, and the cached response are all visible to other transactions *at the same instant*. A retry that arrives one microsecond later sees a `completed` token and replays the response.
2. We get to `tx.Commit()` and it fails (network blip to the database, deadlock, anything). Postgres rolls back. *Nothing* is visible. The client sees a 500, retries, and the retry, which sees no existing token row, does the whole thing again from scratch. Correct.
3. The process crashes mid-handler. Postgres notices the connection died, rolls back the transaction. Same as case 2. Correct.

There is no fourth outcome where the charge committed but the token row didn't, or vice versa. Atomicity means that case literally cannot happen.

### Why the replay branch rolls back

Look at the duplicate branch: after reading the existing row, we call `tx.Rollback()` before writing the response. Why? Because we opened a transaction we no longer need. We didn't modify anything (the `INSERT ... ON CONFLICT DO NOTHING` matched a conflict and was a no-op), but holding a transaction open while we write to the HTTP socket pins a database connection from the pool for as long as the client takes to drain bytes. On a slow client that's milliseconds; on a malicious one it's forever. Rolling back releases the connection immediately and we serve the bytes with no database resources held.

A reasonable variant is to do the read *outside* the transaction once we know it's a duplicate, start with a `SELECT`, only `BEGIN` if it's missing. That avoids the speculative `BEGIN` for the duplicate-heavy case (the third, fourth, fifth retry). The version above starts with `BEGIN` because it makes the happy path a single round trip, and in option A duplicates are usually the minority. Pick your poison; both are correct.

### The fingerprint check earns its column

```go
if !bytes.Equal(existingHash, reqHash[:]) {
    httpError(w, http.StatusUnprocessableEntity,
        "Idempotency-Key reused with different request body")
    return
}
```

This is the line that saves you from a class of subtle bug we haven't talked about yet: a client that reuses an idempotency key across *different* requests. Maybe a retry middleware that holds the key but lets the application mutate the body. Maybe a copy-paste bug. Maybe an attacker probing your API. Without this check, the second request silently gets the first request's response, and a customer who tried to charge $10 sees a "success" message that secretly refers to the $5 charge they made earlier with the same key by mistake. The 422 response is the polite refusal: *"I remember this key, and what you sent now isn't what you sent then."*

This costs you exactly one `bytes.Equal` per duplicate, and it shuts down a whole category of correctness incidents. Always store the hash; always check it.

### The `Idempotent-Replayed` header

A small touch worth mentioning: setting `Idempotent-Replayed: true` on replays. The client can use this to tell *"the server treated my request as a duplicate"* apart from *"my request just succeeded."* They're observationally equivalent in terms of body content, but a thoughtful client may want to log them differently, or surface a different UI ("looks like that already went through"). Stripe sends a similar `Idempotent-Replayed` header; it's a cheap kindness to your API's consumers.

### What this handler still doesn't handle

We have, finally, a correct implementation under the assumption that the side effect is a single Postgres write. Two-way handshake, no race, atomic commit. The contract from section 1 is honored.

But we ducked one thing, and the next section has to pay it back. The real charge in our 2 AM story wasn't a row insert. It was a network call to the card network. That call cannot be inside a Postgres transaction. So what happens when we've successfully called the card network and *then* the database commit fails? The customer has been charged. The token row was rolled back. The next retry will charge them again. The naive trick of "wrap it all in a transaction" was a cheat. It worked because we let the side effect *be* the database write. The moment the side effect is external, the asymmetry resurfaces, and we need a new design move.

That's the next section.


## 6. When the effect leaves your database

Everything above depends on one property: the claim and the effect commit together, because they are the same transaction. That is what makes the uniqueness constraint decisive and the handler small.

The moment the effect is a call to someone else's system, that property is gone. A card authorization cannot join your transaction and cannot be rolled back, so a crash between claiming the key and learning the call's outcome leaves your records and the outside world disagreeing. Handling that is a protocol rather than a statement, and it has its own note: [Idempotency Across External Effects](06-idempotency-for-external-effects.md).

The rest of this note is the hardening the single-transaction case still needs: what happens when a client misuses the key, and what it costs to remember keys at all.

## 7. The fingerprint, and how clients break the contract

Back in section 5 we slid an extra column onto the schema:

```sql
request_hash BYTEA NOT NULL,  -- SHA-256 of the canonical request
```

And every duplicate-handling path we've written since has checked it:

```go
if !bytes.Equal(row.Hash, hash) {
    httpError(w, http.StatusUnprocessableEntity, "key reused with different body")
    return
}
```

this section is about why that one line earns its keep. It looks defensive, paranoid, even, given that we already trust the client to mint the token in the first place. But there are three real scenarios where a client sends the same key with a *different* body, and in each one the fingerprint check is the difference between a clean error and a silent disaster.

### Scenario 1: the buggy retry middleware

The most common cause, and the one that hits production first. The mobile app or backend SDK has a retry layer that captures the request, method, URL, headers, and replays it on failure. But somewhere between the application code and the retry layer, the body gets re-rendered. Maybe the body is built lazily from a struct that's still being mutated. Maybe a timestamp gets refreshed on each render. Maybe a request ID gets regenerated. The retry holds on to the original headers (including `Idempotency-Key`) but sends a slightly different body.

From our handler's point of view, this looks exactly like a malicious replay: same key, different payload. Without the fingerprint check, we'd happily return the cached `200 OK` from the first request, and the client thinks the *new* body succeeded. The bug becomes invisible. The customer thinks they tipped $20; the driver got the $5 from the first request whose response we replayed. Three weeks later, a support ticket.

With the fingerprint check, the retry gets a clear `422 Unprocessable Entity`, the client SDK logs it, and someone fixes their middleware. The error is loud, the cause is obvious, and no money moves the wrong way.

### Scenario 2: honest developer mistake

Less common but more embarrassing. A developer writes code that mints one idempotency key at the top of a function and accidentally reuses it for two different operations:

```go
key := uuid.NewString()
api.Charge(key, order1)  // succeeds
api.Charge(key, order2)  // ← uh oh
```

The second `Charge` is a brand new business intent, different order, different amount, but it carries the same key. Without the fingerprint check, the server treats it as a retry of the first, returns the cached "approved for order1" response, and the developer's code logs that order2 was charged. Of course it wasn't. The customer's order2 is unpaid. The developer doesn't find out until they reconcile the books.

The fingerprint check turns this into an immediate 422 the moment the developer runs the code in staging. The bug shows up at the right layer, at the API call, not three subsystems downstream when the books don't balance.

### Scenario 3: malicious replay

An attacker captures a valid `Idempotency-Key` from a real request, maybe via a stolen log file, a compromised proxy, or a sloppy debug dump. They have no way to forge authentication, but if they can somehow get a request signed (perhaps via a downstream service that signs on behalf of users), they might try the captured key against a *different* payload, hoping the server replays a previous success and lets them ride it.

This is the rarest scenario in practice. The auth layer usually stops it long before idempotency comes into play, but the fingerprint check is the last line of defense, and it costs you exactly one SHA-256 comparison per duplicate to have it. Always store the hash; always check it.

### The canonicalization trap

Here's where the implementation gets subtle. The fingerprint protects you only if the same logical request always produces the same hash. Two requests that mean exactly the same thing in business terms must produce the same fingerprint. Otherwise legitimate retries get rejected with 422, which is the opposite of what we want.

This is harder than it sounds because JSON has no canonical form by default. Consider two requests that are semantically identical:

```text
Body A: {"order_id":"91827","amount_cents":4200,"card_ref":"card_abc"}
Body B: {"amount_cents": 4200,"card_ref":"card_abc","order_id":"91827"}
```

Different field order, different whitespace, but the same intent. If we just `sha256(rawBytes)`, these hash to different values, and a retry that re-encoded the body from the same struct will get rejected. The handler has to compute the fingerprint over a *canonical* form of the request. One where field order, whitespace, number formatting, and string encoding are all normalized to a single representation.

A practical canonicalizer in Go:

```go
// canonicalRequestHash computes SHA-256 over a deterministic representation
// of the request. We decode into a generic structure, then re-encode with
// sorted keys and no extra whitespace.
func canonicalRequestHash(body []byte) ([]byte, error) {
    var generic interface{}
    if err := json.Unmarshal(body, &generic); err != nil {
        return nil, err
    }
    canonical, err := marshalCanonical(generic)
    if err != nil {
        return nil, err
    }
    h := sha256.Sum256(canonical)
    return h[:], nil
}

// marshalCanonical encodes JSON with object keys sorted lexicographically
// and no insignificant whitespace. encoding/json sorts map keys by default,
// but we still need to walk the tree to normalize nested structures.
func marshalCanonical(v interface{}) ([]byte, error) {
    var buf bytes.Buffer
    enc := json.NewEncoder(&buf)
    enc.SetEscapeHTML(false)
    if err := enc.Encode(v); err != nil {
        return nil, err
    }
    // Encode appends a trailing newline; strip it for hash stability.
    out := buf.Bytes()
    if len(out) > 0 && out[len(out)-1] == '\n' {
        out = out[:len(out)-1]
    }
    return out, nil
}
```

Two things to call out in that code. First, Go's `encoding/json` already sorts map keys when encoding a `map[string]interface{}`: that's actually a documented behavior, not an accident, and we lean on it heavily. If you're working in a language where the JSON encoder doesn't sort keys (most of them, including Java and Python by default), you need an explicit sort step or a library like `json-canonicalization` (JCS, RFC 8785).

Second, we strip the trailing newline that `Encoder.Encode` appends. Forgetting this is a classic source of "why does the fingerprint sometimes drift?" bugs, a single trailing `\n` changes the hash entirely.

### What to canonicalize, and what to leave alone

A canonicalizer can over-reach. Some fields *shouldn't* be normalized because they're load-bearing:

- **Strings**: leave as-is. Don't lower-case, don't trim whitespace. `"card_abc"` and `"card_ABC"` are different cards.
- **Numbers**: normalize the representation (`4200` vs `4200.0` vs `4.2e3` should hash the same), but never round.
- **Booleans and nulls**: trivial.
- **Object keys**: sort lexicographically. This is the big one.
- **Arrays**: preserve order. An array order is usually meaningful; don't sort.
- **Unicode**: normalize to NFC, especially if your business identifiers can contain accented characters. Different normalization forms of the same visual string are different byte sequences and will hash differently.
- **Optional fields**: this is the trap. If the client omits a field whose default the server treats as a specific value (`"currency": "USD"` default), the fingerprint of `{...}` differs from the fingerprint of `{..., "currency": "USD"}` even though both requests mean the same thing. Either apply defaults *before* canonicalization, or document that the client must always send the same shape.

The defaults problem is the one that bites real systems. The honest rule of thumb is: the fingerprint should be computed *after* whatever input normalization the rest of the handler does, apply defaults, lowercase the things that should be lowercased, validate the schema, and *then* hash the normalized form. That way "same intent" reliably produces "same hash," regardless of which permutation of the wire format the client happened to send.

### What the error looks like to the client

A clean 422 with a clear body. Don't be cryptic about it. The developer reading the response needs to know exactly what happened:

```http
HTTP/1.1 422 Unprocessable Entity
Content-Type: application/json

{
  "error": "Idempotency-Key reused with different request body",
  "key": "8f2c1d3a-4e5b-4a8f-9c0d-1e2f3a4b5c6d",
  "hint": "If this is a new operation, generate a fresh Idempotency-Key. If this is a retry, ensure the request body is identical to the original."
}
```

The `hint` field is a kindness; it tells the developer at 3 AM exactly what to fix without making them go read the API docs.

One more touch worth adding: never echo back the *original* body in the error. That sounds helpful, "here's what we have on file for this key", but it leaks one client's request to another anyone who guesses a key. The error confirms the *fact* of the mismatch, not the contents of either side.

### Putting it together

The fingerprint check is twenty lines of code, one column on the table, and one SHA-256 per request. It costs nothing measurable. In exchange, it transforms three classes of silent correctness failures, buggy middleware, developer mistakes, and replay attacks, into loud, debuggable 422s at the API edge. It is the cheapest hardening available here, and the one most often skipped.

Two things left on the operational side: how the token storage actually behaves under sustained load, and whether the header-and-table approach is even the right shape for your problem. That's where we go next.


## 8. Expiry: what it costs to remember, and how to forget

Idempotency tokens are conceptually a *cache*, but the rules around them are weirder than a cache's. You don't get to evict whenever you want, eviction must respect the contract: *while a token is within its lifetime, the server must replay the same response.* Evict too aggressively and you turn a retry into a duplicate charge. Don't evict at all and your table grows until something snaps. Operationally, the entire system stands on the janitor doing its job correctly.

Start with the math, because the numbers surprise people the first time.

### How much will this thing actually hold

The token table grows linearly with traffic, and the constant is the TTL. A back-of-envelope at modest scale:

- **1,000 RPS** of POSTs that need idempotency
- **24-hour TTL** (Stripe's default: a reasonable starting point)
- **Row size**: ~500 bytes if you cache small JSON responses inline, ~5 KB if responses are large

The steady-state row count is `RPS × TTL = 1000 × 86400 = 86,400,000 rows`. At 500 bytes each, that's roughly 43 GB in the table. At 5 KB each, 432 GB. And that's *just* the heap, indexes (you have at least one on `key` and one on `created_at`) typically add another 30–50% on top.

The point of doing this math up front isn't to scare you out of using Postgres. Postgres handles tables this size fine. The point is that the table is *real infrastructure*. It needs its own capacity planning, its own monitoring, and most importantly its own deletion strategy. You can't just leave the janitor as an afterthought "we'll write that next sprint."

### The naive janitor and why it's a foot-gun

The obvious deletion query is one line and almost-always wrong at scale:

```sql
DELETE FROM idempotency_keys
 WHERE created_at < now() - interval '24 hours';
```

Run that on an 86-million-row table during peak traffic. Three things happen, none of them good. First, the `DELETE` acquires row-level locks on every row it touches; if any of those rows happen to be hot, say, a recent retry is reading them, you get contention. Second, every deleted row generates a WAL record, and the WAL churn can saturate replication. Third, Postgres doesn't physically reclaim the space until `VACUUM` runs, so the table actually *grows* during the deletion before it shrinks. On a busy database, an unbounded `DELETE` like this has taken down production more than once.

The fix is batched, throttled, bounded deletion. A janitor that does *small* deletes in a loop, sleeps a bit between batches, and only runs during a maintenance window, or just continuously at a slow rate:

```go
func (s *Server) janitor(ctx context.Context) {
    ticker := time.NewTicker(5 * time.Second)
    defer ticker.Stop()

    for {
        select {
        case <-ctx.Done():
            return
        case <-ticker.C:
        }

        // Delete in small batches. CTE + LIMIT keeps each statement bounded.
        res, err := s.db.ExecContext(ctx, `
            WITH expired AS (
                SELECT key FROM idempotency_keys
                 WHERE created_at < now() - interval '24 hours'
                 ORDER BY created_at
                 LIMIT 1000
                 FOR UPDATE SKIP LOCKED
            )
            DELETE FROM idempotency_keys
             WHERE key IN (SELECT key FROM expired);
        `)
        if err != nil {
            log.Printf("janitor: %v", err)
            continue
        }
        n, _ := res.RowsAffected()
        if n == 0 {
            // Caught up. Sleep a bit longer.
            time.Sleep(60 * time.Second)
        }
    }
}
```

Four things in that query are doing real work. The CTE with `LIMIT 1000` caps the blast radius of any single statement, at most a thousand locks, at most a thousand WAL records. `ORDER BY created_at` ensures we delete the oldest rows first, which is both the right thing semantically and makes the index scan a forward range scan rather than a full table scan. `FOR UPDATE SKIP LOCKED` means if some other worker (or a reconciler) happens to be holding a lock on a row, we skip past it rather than blocking, useful when you eventually run two janitors. And the outer `DELETE` against the CTE is the actual delete, but it only touches rows we already located.

You also need the index on `created_at` for this to be cheap:

```sql
CREATE INDEX idempotency_keys_created_at_idx ON idempotency_keys (created_at);
```

Without it, every janitor pass sequential-scans the whole table looking for old rows, which defeats the purpose entirely.

### When deletion isn't fast enough: partition by day

Past a few hundred million rows, even batched deletion starts to lag behind insertion, and the table grows monotonically. The next move is to stop *deleting* and start *dropping*.

Partition the table by day. Each day's worth of tokens lives in its own child table. When a partition ages out of the TTL window, you `DROP TABLE` the whole partition, which is essentially free, regardless of how many rows it contained. Postgres 13+ makes this straightforward with declarative partitioning:

```sql
CREATE TABLE idempotency_keys (
    key             TEXT        NOT NULL,
    request_hash    BYTEA       NOT NULL,
    status          TEXT        NOT NULL,
    response_status INT         NULL,
    response_body   BYTEA       NULL,
    created_at      TIMESTAMPTZ NOT NULL,
    completed_at    TIMESTAMPTZ NULL,
    PRIMARY KEY (key, created_at)
) PARTITION BY RANGE (created_at);

CREATE TABLE idempotency_keys_20260520 PARTITION OF idempotency_keys
    FOR VALUES FROM ('2026-05-20') TO ('2026-05-21');
CREATE TABLE idempotency_keys_20260521 PARTITION OF idempotency_keys
    FOR VALUES FROM ('2026-05-21') TO ('2026-05-22');
-- ... one per day, created in advance by a cron job ...
```

Then the janitor becomes:

```go
// Each day, drop the partition that's now strictly older than the TTL.
cutoff := time.Now().Add(-24 * time.Hour).Format("20060102")
db.ExecContext(ctx, fmt.Sprintf(
    `DROP TABLE IF EXISTS idempotency_keys_%s`, cutoff))
```

There are two costs to partitioning that are worth knowing about. The primary key has to include the partition column (`created_at`), which is why the schema above changed. And queries on `key` alone now have to scan every partition unless they can be partition-pruned by also referencing `created_at`. In practice this is fine, your lookups during normal operation will hit only the most recent one or two partitions, because that's where the live tokens are. But it's a real constraint to be aware of when you write the lookup queries.

### Big responses are a different problem

Caching the response body inline in the token row is the simplest thing that works, and for typical JSON responses (a few hundred bytes) it's the right call. It starts to break down when responses are large, file upload metadata, batch operation results, a multi-megabyte JSON document.

At that point the table row size dominates everything else, and you have a few options. Cap the inline cache at some size (say, 16 KB) and refuse to make endpoints with larger responses idempotent, sometimes the right answer, especially for endpoints where retries are unusual. Store the response in an object store (S3, GCS) and put just the URL in the token row, works fine if you've already got blob infrastructure. Compress the response before storing, a `gzip` of typical JSON is a 5–10× win and is essentially free in CPU. None of these is wrong; the choice depends on what shape of responses your endpoints actually produce.

### The eviction race nobody warns you about

Here's the subtle one. Suppose a client tries a request, the network swallows the response, and the client doesn't retry for 26 hours. Maybe the user backgrounded the app and the OS only re-ran the retry loop when they re-opened it. Maybe a queue worker had a long backlog. The retry finally arrives at hour 26, but our janitor already deleted the token row at hour 24.

From the server's perspective, this looks like a brand new request. No token row found, claim succeeds, work runs again. If the work is the kind of side effect that can't safely happen twice, and that's the whole reason we're here, we just double-charged the customer 26 hours late.

There is no perfect answer. The token has to expire eventually or we never reclaim storage. The client has to give up retrying eventually or we never reclaim *its* state either. The mitigation is to set the TTL with margin: pick a value that comfortably exceeds the longest reasonable retry chain your clients will ever attempt, then add some. If your mobile SDK retries for up to 12 hours, your TTL should be at least 24. If you publish an SDK whose retry budget you don't control, document the TTL so users can build inside it.

The deeper insight: the idempotency token's lifetime is the *coupling* between client retry policy and server forgetting policy. They have to be designed together. A 24-hour TTL is the industry default not because there's anything magical about 24 hours, but because it's longer than essentially every client retry policy in active use.

### A small operational checklist

Five things to verify before you trust your janitor in production:

1. The `created_at` index exists and is being used (`EXPLAIN` the janitor query).
2. The janitor deletes in bounded batches and sleeps when caught up.
3. Storage usage is monitored, table size, index size, and dead-tuple count.
4. There's an alert on `idempotency_keys` row count exceeding `expected_RPS × TTL × 2`. If you cross that, either the janitor is broken or your retry storm is bigger than you thought.
5. The TTL is documented somewhere a client developer will actually find it.

We have, at this point, a working production-grade idempotency token system. Schema, handler, external-side-effect protocol, reconciliation, fingerprint protection, and an operational story for storage. The last question worth answering is the one the user asked back at the start: *are there other ways to do this?* Because the header-and-table pattern is one expression of a deeper principle, and several other systems express the same principle in very different shapes.


## 9. Four shapes of the same idea

The `Idempotency-Key` header sitting in front of a Postgres dedupe table is the most general solution, it works for any endpoint, any verb, any payload, and that generality is exactly why we spent nine beats on it. But it's not the only solution, and for some problems it's overkill. Four other patterns solve the same underlying problem in narrower, sometimes cleaner ways. Each is worth recognizing in the wild, because once you see them as variations on a theme, the theme itself becomes obvious.

### Pattern 1: PUT with a client-chosen resource ID

The cleanest alternative, and the one large APIs reach for whenever the operation is "create a resource." Instead of `POST /charges` with an `Idempotency-Key` header, the client picks the resource's identifier up front and does:

```http
PUT /charges/8f2c1d3a-4e5b-4a8f-9c0d-1e2f3a4b5c6d HTTP/1.1
Host: api.example.com
Content-Type: application/json

{"order_id": "91827", "amount_cents": 4200, "card_ref": "card_abc"}
```

Notice what's different. There's no separate idempotency key. The resource ID *is* the idempotency key. The server's dedupe storage isn't a separate `idempotency_keys` table, it's the primary key on the `charges` table itself:

```go
res, err := tx.ExecContext(ctx, `
    INSERT INTO charges (id, order_id, amount_cents, card_ref)
    VALUES ($1, $2, $3, $4)
    ON CONFLICT (id) DO NOTHING
`, chargeID, req.OrderID, req.AmountCents, req.Card)

if rows, _ := res.RowsAffected(); rows == 0 {
    // Already exists, read it and return.
    return replayCharge(ctx, tx, chargeID, w)
}
```

The whole token system collapses into "the resource has a unique primary key, and we use `INSERT ... ON CONFLICT` on it." No `idempotency_keys` table, no janitor, no TTL. The dedupe lives as long as the resource does, which is forever. This is what AWS does with `ClientRequestToken` for many APIs, what S3 does with object keys, what GitHub does with branch creation. It is, structurally, the most elegant idempotency mechanism in the world.

When it's better than the header approach: any time the operation creates a single resource and the client can reasonably name it. Cleaner contract, less infrastructure, no expiry.

**When it isn't**: operations that aren't "create a resource", actions, batch operations, anything that mutates multiple things at once. You can't PUT a "send-this-email" or "rebalance-portfolio" cleanly; those want a header on a POST. And even for resource creation, some systems can't tolerate client-chosen IDs (database performance reasons, ID-format constraints, hostility to sequential keys for predictable URLs). When PUT with client IDs fits, use it. When it doesn't fit, don't force it.

### Pattern 2: Conditional writes with ETags

For *updates*, not creations, the natural dedupe primitive is optimistic concurrency control via preconditions. The client reads the resource, gets back an `ETag` header (or a `version` field) representing the version they read, and includes it on the write:

```http
GET /accounts/alice HTTP/1.1
→ 200 OK
  ETag: "v7"
  {"balance": 100}

PATCH /accounts/alice HTTP/1.1
If-Match: "v7"
{"balance": 90}
```

The server applies the update only if the current ETag still equals `v7`. On retry, the second attempt also carries `If-Match: "v7"`, but by then the version has advanced to `v8`, so the server returns `412 Precondition Failed` and the update doesn't apply twice. The dedupe primitive isn't a separate key; it's the resource's own version.

```go
res, err := tx.ExecContext(ctx, `
    UPDATE accounts
       SET balance = $1, version = version + 1
     WHERE id = $2 AND version = $3
`, req.NewBalance, accountID, ifMatchVersion)

if rows, _ := res.RowsAffected(); rows == 0 {
    httpError(w, http.StatusPreconditionFailed, "version mismatch, re-read and retry")
    return
}
```

**When it's better**: stateful updates where the right semantics aren't "do this exactly once" but "apply this change *only if* the world still looks the way you thought it did." It's strictly more powerful for updates because it also catches *concurrent edits*, not just network-level retries.

**When it isn't**: pure side-effect operations where there's no "version" to anchor the precondition against. A charge isn't an update to an existing resource; the precondition makes no sense.

### Pattern 3: Content-addressable storage

For operations where the *content itself* uniquely identifies the request, you can skip identifiers entirely and use the hash of the content as the key. Git does this. Every blob, tree, and commit is named by the SHA-1 (now SHA-256) of its contents. Docker image layers do this. S3 multipart upload `ETag`s do this. Storing the same content twice is a guaranteed no-op because both writes hash to the same address:

```go
key := sha256.Sum256(content)
addr := hex.EncodeToString(key[:])

_, err := tx.ExecContext(ctx, `
    INSERT INTO blobs (content_hash, body)
    VALUES ($1, $2)
    ON CONFLICT (content_hash) DO NOTHING
`, addr, content)
```

A retry uploading the same content collides on `content_hash` and does nothing. The system is naturally idempotent without any client cooperation. The client doesn't even need to know about idempotency, doesn't need to mint a token, doesn't need to do anything special on retry. The content's identity is the dedupe mechanism.

**When it's better**: storage operations, immutable artifacts, anything where "same bytes = same operation" is true. Git's entire model depends on this; it's why merging the same commit twice does nothing.

**When it isn't**: anything where "same bytes ≠ same intent." Recall the tipping example from section 2, two $5 tips have identical payloads but are different intents. Content addressing actively *breaks* idempotency for those cases. Use it only when the content really is the identity.

### Pattern 4: At-least-once delivery plus downstream dedupe

For async work, message queues, event streams, background jobs, the idempotency mechanism usually lives at the *broker* layer, not in your handler. Kafka's "exactly-once semantics" is the headline example: the producer assigns each message a producer ID and sequence number, the broker dedupes by those, and downstream consumers commit their position transactionally with their work. SQS FIFO queues do something similar with `MessageDeduplicationId`. Cloud Tasks lets you set a `taskName` that acts as a dedupe key.

The shape is the same as our handler: the message carries a client-chosen identifier, the broker maintains a "have I seen this?" set with some TTL, and duplicates are dropped at the broker before they reach the consumer. The differences are mostly operational. The broker holds the state, the broker enforces the TTL, the broker scales the dedupe table, but the contract is identical to what we built in section 4–7.

```go
// Producing to a Kafka topic with idempotent producer enabled:
producer, _ := kafka.NewProducer(&kafka.ConfigMap{
    "bootstrap.servers": "...",
    "enable.idempotence": true,   // <-- broker dedupes on producer-id + sequence
})
producer.Produce(&kafka.Message{
    TopicPartition: kafka.TopicPartition{Topic: &topic, Partition: kafka.PartitionAny},
    Key:            []byte(idempotencyKey), // also useful for consumer-side dedupe
    Value:          payload,
}, nil)
```

**When it's better**: any time the work is asynchronous and you can let the broker hold the dedupe state. You skip writing your own token table; you get retries and dedupe as a property of the platform.

**When it isn't**: synchronous request/response APIs where the client wants the result back on the same call. The broker pattern shifts the work off the request path; if the client *needs* the result inline, you're back to the header-and-table approach.

### The principle underneath

The same shape sits under all four patterns. Each one does three things:

1. Pick a stable identifier that the client controls and that uniquely identifies the intent, an Idempotency-Key header, a resource UUID, an ETag, a content hash, a message ID.
2. Make the storage layer enforce uniqueness on that identifier: a `UNIQUE` constraint, a primary key, a version check, a content hash, a broker dedupe set.
3. On collision, replay or no-op instead of re-doing the work: return the cached response, return the existing resource, return 412, return nothing.

That's it. That's the entire field. Every idempotency mechanism in every distributed system you've ever used is one of those three steps executed against one of those primitives. The differences are about *which identifier* and *where the uniqueness lives*, not about anything deeper.

The `Idempotency-Key` header is the most general expression because it makes no assumptions about the operation: it works for any verb, any resource (or none), any side effect. The other patterns are specializations that exploit a particular shape of the problem, *we're creating a resource*, *we're updating versioned state*, *the content is the identity*, *the work is async*, to skip the explicit token machinery. When the specialization fits, take it; you'll write less code and ship sooner. When it doesn't fit, the header pattern is always available as a fallback, and you now know exactly how to build it.


## 10. Incidents

Each symptom below is one you will meet in a ticket or a page, with the signal that identifies it and the section holding the fix.

### A customer was charged twice and nothing errored

Signal: two rows in `charges` seconds apart, same card, same amount; both authorizations approved by the network; no exception anywhere.

<details><summary>Cause and fix</summary>
The 2 AM call: at-least-once delivery met a non-idempotent operation, and nothing recognized the second request as the same intent as the first (the opening, and section 1). No component misbehaved, which is why no alert fired. The fix is the whole note: a client-supplied key, a uniqueness claim in the database, and the external call carrying that key down to the card network (sections 5 and 6).
</details>

### Two concurrent retries both do the work

Signal: duplicate effects from requests arriving within milliseconds of each other, while sequential retries dedupe correctly.

<details><summary>Cause and fix</summary>
The handler checks for the key and then inserts it, which is a read-then-write race with a window between the two (section 3). Checking first is never enough. The insert itself has to be the claim, so the uniqueness constraint rejects the loser: `INSERT ... ON CONFLICT DO NOTHING` and branch on whether a row was actually created (section 5).
</details>

### A replay returns the wrong response body

Signal: a retry gets a `200` with a payload that does not match what it asked for.

<details><summary>Cause and fix</summary>
The client reused one idempotency key for two genuinely different requests, and the server replayed the first response (section 7). This is usually a retry wrapper that generates the key per connection rather than per intent. Store a hash of the canonical request body alongside the key and reject a mismatch with `422` instead of replaying, so the client's bug surfaces as an error rather than as silently wrong data.
</details>

### The idempotency table is larger than the data it protects

Signal: the dedupe table and its indexes dominate storage; deletes run constantly without catching up.

<details><summary>Cause and fix</summary>
Retention is too long, or stored responses are too large (section 8). Keys only need to outlive the longest client retry window, usually 24 hours rather than forever. Where volume is high, drop a partition per day instead of deleting rows, because a bulk delete creates more work for cleanup than it reclaims.
</details>

### A key disappears while a client is still retrying

Signal: a retry after a long delay performs the work a second time, right around the retention boundary.

<details><summary>Cause and fix</summary>
Expiry raced the client's retry schedule (section 8). Retention has to exceed the maximum client retry window with margin, and the client's backoff must be bounded so that window is knowable. An unbounded retry against a finite memory will always duplicate eventually.
</details>

## 11. What this does not solve

- An idempotency key does not make an operation idempotent. It lets the server recognize a repeat and decline to act twice, which only works if the recognition and the action commit together. A key checked outside the transaction that performs the work recognizes nothing reliably.
- Checking for the key before writing it does not prevent duplicates. The gap between the check and the write is exactly where concurrent retries both pass, so the uniqueness constraint has to be the claim.
- A key does not give exactly-once delivery, because nothing does. It gives at-least-once delivery with effectively-once effects, which is observationally equivalent and is the achievable thing.
- A key does not protect an external side effect on its own. The card network is a separate system with its own state, so the key has to travel to it and the local record has to tolerate a crash on either side of that call. That is [Idempotency Across External Effects](06-idempotency-for-external-effects.md).
- A fingerprint does not stop a malicious replay. It detects a key reused with a different body; a key replayed with an identical body is indistinguishable from a legitimate retry and must be treated as one.
- Expiry is not a detail you can defer. The retention window is a contract with the client's retry policy, and an unbounded client retry against a finite table will duplicate at the boundary.
- None of this orders concurrent distinct requests. It deduplicates repeats of one intent, and two different intents racing on the same resource is the concurrency-control problem in [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md).

## 12. In an interview

The signal that separates a strong answer here is naming where the dedupe is enforced. Candidates who say "we'd use an idempotency key" and stop have described the header; the design is in whether the claim and the work share a transaction, and what happens when the process dies between them.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| How do you prevent double charges on retry? | A client-supplied idempotency key | That the key's insert is the claim, enforced by a unique constraint in the same transaction as the business write, so a concurrent retry loses on conflict |
| Who generates the key? | The client | Why: the server cannot distinguish a retry from a new request, so the identity has to come from whoever knows the intent, and it must be stable across retries of that intent |
| Where do you store it? | Redis | That a cache can evict and is not transactional with the business write, so the default is the same database as the data, and Redis is a deliberate trade when you cannot have that |
| What if the process dies mid-request? | Retry | For a purely local effect, nothing is half-done: the claim and the write share a transaction. For an external call it is a three-phase protocol with a pending row, covered in the external-effects note |
| Same key, different body? | Replay the first response | That replaying is wrong here: hash the canonical body, reject a mismatch, and surface the client's bug rather than returning data it did not ask for |
| How long do you keep keys? | Forever, or a day | That retention is a contract with the client's retry window, and that partition-per-day beats bulk deletes at volume |
| Can you guarantee exactly once? | No | At-least-once delivery plus an idempotent handler, which is observationally equivalent, and that the same equivalence appears in messaging and in the outbox |

Mistakes that cost points: checking for the key before inserting it; putting the key in a cache that can evict; treating a pending claim as a completed one; replaying a response for a mismatched body; and promising exactly-once.

The problems that use this note: any design with payments, order placement, or an external provider call, plus the compensations in [Distributed Transactions](03-distributed-transactions.md), which need this machinery to be safely retryable.

## 13. Quick Reference

```text
Why it is needed:
  the network cannot tell a client whether a request succeeded
  => clients must retry  => the server must recognize repeats
  at-least-once delivery + idempotent handler = effectively once (nothing else is real)

The token:
  generated by the CLIENT (only it knows the intent), stable across retries of that intent
  opaque, high-entropy (UUIDv4 or 128-bit random), no PII, scoped per endpoint+account
  carried in the Idempotency-Key header
  lifetime >= the client's maximum retry window, with margin

The claim IS the lock:
  BEGIN
    INSERT INTO idempotency (key, request_hash, status)
    VALUES ($1, $2, 'pending')
    ON CONFLICT (key) DO NOTHING          -- the uniqueness constraint decides the winner
    -- rows == 0 ? someone else claimed it: replay or signal retry
    <business write>                      -- SAME transaction as the claim
    UPDATE idempotency SET status='done', response=$3 WHERE key=$1
  COMMIT
  checking-then-inserting is a race; the insert must be the check

External side effects: a separate protocol, see the external-effects note
  the claim and an outside call cannot share a transaction, so it becomes
  claim/COMMIT -> call -> record/COMMIT, with a reaper that asks the provider

The fingerprint:
  store SHA-256 of the canonical request body next to the key
  same key + same body  -> replay the stored response (add Idempotent-Replayed)
  same key + diff body  -> 422, do NOT replay; the client has a bug
  canonicalize carefully: key order, number format, absent vs null, unicode form

Forgetting:
  retention = max client retry window + margin (24h is usually plenty, not forever)
  at volume: partition per day and DROP the partition; bulk DELETE makes bloat
  store large responses by reference, not inline

Four shapes of the same idea:
  1 Idempotency-Key + dedupe table   most general; any verb, any payload
  2 PUT with a client-chosen ID      idempotent by HTTP semantics
  3 Conditional write with an ETag   compare-and-set; also prevents lost update
  4 At-least-once + downstream dedupe  dedupe on a stable event id
```

## 14. Related Notes

- [Idempotency Across External Effects](06-idempotency-for-external-effects.md): the protocol for when the effect is a call to someone else's system, where the claim and the effect cannot share a transaction.
- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): why the claim and the business write must share one transaction, and the lost update this pattern is a request-level defence against.
- [Concurrency Control](02-concurrency-control.md): the uniqueness constraint and first-committer-wins machinery that makes the claim safe.
- [Distributed Transactions](03-distributed-transactions.md): the outbox, the exactly-once contract, and why every saga compensation needs to be idempotent.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): fencing tokens, the same idea applied to who may write rather than to whether a write repeats.
- [REST API Design](../03-data-modeling/12-rest-api-design.md): where the header sits in the contract, and the HTTP semantics behind the PUT and ETag shapes.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): at-least-once delivery and consumer-side deduplication.
