# Idempotency Tokens, From First Principles

## 1. The 2 AM call

The phone buzzes at 2:14 AM. On-call for the payments service. The message is short: "customer charged twice, finance escalating." You roll over, open the laptop, and start pulling logs while still half asleep.

The story rebuilds itself one timestamp at a time. A customer tapped *Pay* on the mobile app at 01:47:03. The request hit the API gateway, the gateway forwarded it to the payments service, the payments service called the card network, the card network said *approved*, and a row landed in the `charges` table. So far, so boring — this is the path you've watched run a billion times.

Then the customer's phone hopped between two cell towers. The TCP connection died somewhere between the gateway sending the `200 OK` and the phone receiving it. From the phone's point of view, the request just… stopped. No success. No error. A spinner, then a timeout.

The mobile app did what any reasonable mobile app does. It retried. At 01:47:19, the same `POST /charges` went out again — same card, same amount, same order ID in the body. The gateway didn't know it had already seen this one. The payments service didn't know either. The card network certainly didn't — to them this was just another authorization request with a different transaction ID, and they happily approved it again. Two rows in `charges`. Two real dollars off the customer's card. One very awake on-call engineer.

You stare at the two rows. The code did exactly what it was written to do. Every service behaved correctly in isolation. No bug threw an exception, no database constraint was violated, no alert fired until finance noticed. And yet the system, taken as a whole, did the wrong thing.

This is the moment the idea of an *idempotency token* stops being a line item in an API design doc and starts feeling like something you wish you'd built six months ago. Somewhere in that retry, the second request should have arrived carrying a little piece of paper that said *"I am the same intent as the one you saw at 01:47:03."* And the server, on seeing that paper, should have refused to charge the card a second time and instead handed back the result of the first attempt — as if the retry had simply caught up to a job that was already done.

That's the whole idea, in one sentence. Everything from here is just *how to actually build the little piece of paper, and what the server has to remember to honor it.*

---

## 2. The network can never tell you

Before we touch any code, it's worth sitting with *why* the 2 AM incident wasn't a bug you can fix by being more careful. It's a property of the medium. Once you see it that way, the design moves later become obvious — they're the only moves available.

Picture the request again, but in slow motion. The client sends bytes. Those bytes travel through some number of routers, switches, NATs, load balancers, and TLS terminators, eventually landing at a server process. The server does some work — let's say it inserts a row, charges a card, debits a balance. Then the server sends bytes *back*. Those bytes travel through the same hostile gauntlet in reverse. The client either receives them, or it doesn't.

Now ask the only question that matters: *if the client doesn't receive a response, what happened on the server?*

The honest answer is: **the client cannot know.** It could be any of these:

- The request never reached the server. Nothing happened. Safe to retry.
- The request reached the server, but the server crashed before doing the work. Nothing happened. Safe to retry.
- The server did the work, committed it, and then crashed before replying. The work *did* happen. Retrying will do it again.
- The server did the work, replied, and the reply was lost in transit. The work happened. Retrying will do it again.
- The server is still working on it right now. Retrying might race with the original.

These five cases look *identical* to the client. There is no packet you can sniff, no header you can read, no timeout you can tune that will distinguish them. This is sometimes called the *Two Generals Problem*: two parties communicating over an unreliable channel can never both be certain the other side knows what they know. It's not a Go problem or an HTTP problem or a cloud problem — it's an information-theoretic problem, and it predates computers.

So the client has exactly two choices. Give up after one try and risk losing work that actually succeeded. Or retry, and risk doing the work twice. Every real system picks "retry." Mobile apps retry, SDKs retry, service meshes retry, message queues redeliver, Kubernetes restarts pods mid-request. Duplicates aren't an edge case in a distributed system — they're the default delivery semantic. The industry has a name for it: **at-least-once delivery.**

You'll sometimes hear people promise *exactly-once delivery*. Be skeptical when they do. At the wire level, exactly-once delivery is impossible for the reasons above. What systems actually deliver — when they get it right — is *at-least-once delivery plus idempotent processing*. The network is allowed to deliver the message any number of times; the receiver makes sure only the first one has an effect. Together, these two halves produce the *appearance* of exactly-once. The idempotency token is the mechanism that turns the second half on for operations that aren't naturally idempotent.

Which means the problem can only be solved in one place. Not in the network — the network is allowed to duplicate. Not in the client — the client is allowed to retry. The duplicate suppression has to live at the application semantic layer, on the server, where someone actually understands what "the same charge" means. The network can tell you two TCP segments are the same bytes. Only your code knows that *charge $42 to card ending 4242 for order #91827* is the same business intent as the one that came in sixteen seconds ago.

So we can now state the contract the server has to honor, and the rest of this guide is just implementation:

> Given two requests carrying the same idempotency token, the server must commit the underlying operation **at most once**, and must return the **same response** to every caller — whether they were the first to arrive, the tenth retry, or a confused replay six hours later. Outside the token's lifetime, the server makes no such promise.

Three things sit inside that contract, and we'll have to design for each of them in turn: a way to *recognize* a repeat (the token and where it's stored), a way to *prevent* concurrent duplicates from both committing (a lock or a uniqueness constraint), and a way to *replay the original answer* (the cached response). Miss any of the three and you have a system that looks correct in testing and quietly double-charges customers under load.

---

## 3. Anatomy of the token itself

Before we write a line of server code, we have to be precise about the thing the server is going to receive. The token sounds trivial — "just a unique string, right?" — but every choice about it has a consequence that surfaces later, usually in production. Let's walk through them one at a time.

### Who generates it

This is the question people get wrong most often, so it goes first. **The client generates the token, not the server.** Always. If the server generates it, you've solved nothing — the client still has to make a request to *get* the token, and if that request retries, you're back to the original problem one level up. The token has to exist on the client *before* the request goes out, so that the retry of that same request can carry the same token.

Concretely, the moment to mint a token is the moment the user expresses intent. In a mobile app, when the user taps *Pay* — not when the request is about to be sent. The token belongs to the *intent*, not to the network attempt. Every retry of that intent reuses it. A new intent — the user taps *Pay* again after seeing an error screen — gets a fresh one.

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

The retry loop sits *outside* this function. The intent — including the key — gets persisted to local storage before the first attempt, so that if the app crashes and restarts mid-payment, the next attempt still uses the same key. If you only hold the key in RAM, an app restart will mint a new one, and you'll double-charge anyone whose phone died at the wrong moment.

### What's in it

Three properties matter. The token must be **unique enough** that two different intents will never collide. It must be **opaque** — the server should treat it as a meaningless byte string, never parse it for meaning. And it must be **client-controlled** — anyone with the client SDK can pick the value, so it cannot carry trust on its own.

The boring, correct answer is a random UUIDv4 or a 128-bit random string. UUIDv4 gives you 122 bits of randomness, which is enough that the global birthday-collision probability is effectively zero even at planet-scale traffic. ULIDs are also fine and have the small advantage of being lexicographically sortable by time, which can help when you want to index them in a database. Anything shorter than 64 bits of entropy is a future incident waiting to happen.

There is one anti-pattern worth naming, because smart engineers reinvent it every couple of years: **using a hash of the request payload as the idempotency key.** It looks elegant. It also breaks the moment a legitimate user does the same thing twice on purpose. A customer who tips their driver $5, then a minute later tips them another $5, has produced two requests with identical payloads. If your "token" is `sha256(payload)`, the second tip silently becomes a no-op that replays the first response. The user thinks they tipped $10, the driver got $5, and you find out three weeks later from a support ticket. The token must identify the *intent*, which is something only the client knows. Payload hashes confuse "same bytes" with "same intent," and they are not the same thing.

### Where it rides on the wire

By convention, the token goes in a request header named `Idempotency-Key`. Stripe popularized this in 2015 and it's now the de facto standard — GitHub, Square, Adyen, PayPal, and most modern payment and provisioning APIs all use the same header name. There's an active IETF draft to standardize it, but the convention is already universal enough that following it is the right default.

```http
POST /v1/charges HTTP/1.1
Host: api.example.com
Idempotency-Key: 8f2c1d3a-4e5b-4a8f-9c0d-1e2f3a4b5c6d
Authorization: Bearer ...
Content-Type: application/json

{"order_id": "91827", "amount_cents": 4200, "card_ref": "card_abc"}
```

Why the header and not a body field? Two practical reasons. First, the token applies uniformly to every endpoint that needs idempotency, so it shouldn't pollute every request schema. Second, middleware — gateways, proxies, observability — can read headers without parsing the body, which makes it easy to log, rate-limit, or sample on the key without touching application code.

A few scope rules that save pain later. The key's namespace is *(authenticated principal, endpoint)*, not global. Two different customers sending the same UUID by coincidence must not collide. Replaying yesterday's `POST /charges` token against `DELETE /charges/123` must not match. The server's storage key should look like `idem:{tenant_id}:{route}:{token}`, and you should reject — not replay — a token that arrives at a different route than the one it was first seen on.

### How long it lives

A token isn't remembered forever. It has a lifetime, after which the server forgets it ever existed and a request bearing it will be treated as brand new. The lifetime is a tradeoff: longer means more storage and more protection against very late retries; shorter means cheaper and less risk of replaying a stale response after the underlying state has moved on.

The industry settled on a range that's worth memorizing. Stripe keeps keys for **24 hours**. Square keeps them for around the same. AWS services vary — DynamoDB's `ClientRequestToken` is good for **10 minutes**, S3's multipart upload IDs live until you abort or complete. The right answer for your service depends on how long a client could reasonably keep retrying. A mobile app retrying through a bad network might keep trying for hours. A server-to-server call inside a single deployment might give up in seconds. Pick a window that comfortably covers the longest reasonable retry chain, and no longer.

One subtle rule about lifetime: the *response* you cached has to remain valid for the *whole* lifetime of the token. If you cache the `200 OK` for a charge for 24 hours, but the charge gets refunded six hours later, a retry at hour seven will still get back the original "approved" response. That's usually fine — the retry is asking *"did my charge succeed?"* and the honest answer is *"yes, it did, what happened to it afterward is a different question."* But it's worth being explicit about: the token replays the *outcome of the original request*, not the *current state of the resource*.

That's the whole anatomy: a random, opaque, client-minted string, tied to an intent, scoped per principal-and-route, carried in a header, and remembered by the server for a bounded window. With that in hand, we can finally turn to the server and ask the question we've been circling: *what does the handler have to do, in what order, to honor the contract?*

---

## 4. The naive handler, and how it breaks

Let's write the most obvious thing first. Read the header, check a map, return the cached response if we've seen this token before, otherwise do the work and remember the answer. We'll even guard the map with a mutex, because we're not animals.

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

Imagine the same scene as our 2 AM incident, but this time the customer's phone retries quickly — the original request and the retry are both in flight at the same moment. Two goroutines enter `Charge` carrying the same `Idempotency-Key`. Walk through them line by line:

```
t = 0 ms    G1: locks mu, reads seen[key] — miss, unlocks mu
t = 1 ms    G2: locks mu, reads seen[key] — miss, unlocks mu  ← uh oh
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

The customer was charged twice. Both responses claim success. The cache now holds A2, so the *third* retry — which is what the 2 AM incident actually was — will get back A2's auth ID, not A1's. We didn't just double-charge; we lied about which auth ID was canonical.

This is the same outcome as the original bug. The idempotency layer didn't help. The mutex made us *feel* safe, but it only protected the integrity of the map — not the integrity of "at most one charge per token."

### Where exactly did it fail

Stare at the timeline and the failure mode is obvious. The mutex was held during the *check* and the *write*, but it was released for the entire 400 ms of `cards.Authorize`. That gap is the race window. Anything that arrives during the gap sees a miss, even though another goroutine is mid-flight on the same key.

You might be tempted to fix this by holding the mutex across the whole handler — check, charge, write-back, all under one lock. Don't. That mutex is global. Holding it across a 400 ms card-network call means *every* charge in the system, even ones with different keys, serializes behind every other charge. Throughput collapses from thousands per second to two-and-a-half. You've turned a correctness bug into an availability bug.

The real issue is deeper than mutex placement. There are actually two distinct failures braided together here, and we need to separate them before we can fix them.

**Failure 1: the check-and-act gap.** Between "I checked and it wasn't there" and "I wrote that it's there now," other goroutines are free to do the same check and reach the same conclusion. This is the classic *time-of-check to time-of-use* (TOCTOU) race. The fix isn't a bigger mutex — it's making the *claim* of the key atomic with the *check* of the key. Database-people know this move: `INSERT ... ON CONFLICT DO NOTHING` does it in one round trip. Redis-people know it as `SET NX`. Either way, the primitive we need is "atomically reserve this key, telling me whether I was the first."

**Failure 2: the in-memory map.** `h.seen` is a `map` in one Go process. The moment you run two replicas of this service behind a load balancer — which you will, on day one of production — the retry can land on a different pod that has never heard of this key. Both pods will hit the card network. Both pods will write to their own local maps. The mutex on either pod was guarding the wrong thing all along: the shared state of "have we seen this token" doesn't live in any single process's RAM. It has to live somewhere both replicas can see, with semantics strong enough to support the atomic claim from Failure 1.

So the naive handler taught us two things by failing. The token's storage has to be **shared** across all servers that might handle the retry, and the act of claiming a token has to be **atomic** with checking for it — one operation, not two. A handler that satisfies both can finally honor the contract from beat 2.

Which lands us, naturally, at the next question: where do we put the token, and what's the smallest atomic operation we can express on that store?

---

## 5. Where the token actually lives

The naive handler failed because the store was in-process. So the store has to move out — somewhere both pods, both regions, both deployments can see it. In practice there are three places real systems put it. They all *work*, in the sense of preventing duplicates. They differ in what guarantees they offer when the world misbehaves: when a process crashes mid-handler, when the storage system and the business database disagree, when the network drops the response after the work has committed.

The right way to choose between them is to ask, for each option, *what atomic operation does it give me, and what crash story does it leave open?* Here's the table.

| Option | Atomic claim primitive | Same atomic unit as the business write? | Crash-after-DO story | When to pick it |
|---|---|---|---|---|
| **A. Same Postgres transaction as the business write** | `INSERT INTO idempotency_keys ... ON CONFLICT DO NOTHING` inside the same `BEGIN ... COMMIT` as the business `INSERT` | **Yes.** Token row and business row commit or roll back together. | Cannot happen — either both rows exist or neither does. The crash is invisible to the client; the retry re-does the work cleanly. | Default. Pick this whenever the business write is a single transactional database. Strongest semantics, simplest mental model. |
| **B. Redis with `SET NX EX`** | `SET idem:{key} pending NX EX 86400` returns OK if claimed, nil if duplicate. | **No.** Redis and Postgres are separate systems with no shared transaction. | Possible. The card network call commits, then the process dies before writing the response back to Redis. The Redis row is still `pending`. A later retry sees `pending`, times out, and re-charges — *unless* you've also made the card network idempotent (which you should). | Pick when the business side effect is *not* a database write (e.g., calling an external API, sending an email, enqueueing a job). Or when you need millisecond-scale claim latency at very high QPS and you can tolerate the crash gap. |
| **C. Dedicated idempotency table, separate transaction from business write** | Postgres `INSERT ... ON CONFLICT` on a token row, in its own transaction; business write happens in a second transaction. | **No.** Two transactions, two commit points. | Same as Redis — claim commits, business write fails or crashes, or vice versa. You either leak a `pending` row or commit work without recording it. | Pick when business writes span multiple stores (Postgres + S3 + Kafka) and there's no single transaction that covers them all. You're essentially building a tiny two-phase commit, by hand, with reconciliation. |

A few things worth unpacking from that table, because the "Same atomic unit" column is doing more work than it looks.

### Why option A is the answer when you can have it

The reason option A is the default isn't that Postgres is faster than Redis — it usually isn't. It's that option A *makes the crash-after-DO problem impossible by construction*. Look at the sequence:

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
    // duplicate — read existing row and replay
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

The whole handler has exactly one moment of truth — `tx.Commit()`. Before it, nothing is visible to anyone else. After it, the token row, the business row, and the cached response are all visible together. There is no observable intermediate state. A crash anywhere before `Commit` is indistinguishable from a request that never arrived — and that's *exactly* the semantic the retry contract wants.

Notice what's missing: there's no separate "lock," no `SELECT ... FOR UPDATE`, no second round-trip. The unique constraint on `idempotency_keys.key` *is* the lock, and `ON CONFLICT DO NOTHING` *is* the test. The database is doing one job — enforce a uniqueness invariant — and we're getting the atomic check-and-claim for free as a side effect of that one job.

There's one wrinkle, and we'll have to handle it in a later beat: the card network call from beat 4 — `cards.Authorize` — is an *external* side effect. It cannot be inside a database transaction, because you cannot roll back a real-world money movement. We'll deal with that asymmetry head-on when we get to the pending-state beat. For now, treat option A as the right pattern when the side effect *is* the database write.

### Why option B (Redis) is tempting and what it costs

Redis is genuinely faster — sub-millisecond claim, no row-level lock contention, trivially horizontally scalable, and the `SET key value NX EX seconds` command does the atomic claim in a single operation. For high-QPS systems where the idempotent operation isn't itself a database write, Redis is the right call.

```go
// Claim the token in Redis. NX = only if not exists. EX = TTL in seconds.
ok, err := rdb.SetNX(ctx, "idem:"+key, "pending", 24*time.Hour).Result()
if err != nil { /* hard fail — don't proceed without a claim */ }
if !ok {
    // duplicate — fetch and replay the stored response
    return replayFromRedis(ctx, rdb, key, w)
}
// ... do the work ...
// ... then write the response back ...
rdb.Set(ctx, "idem:"+key+":resp", responseBytes, 24*time.Hour)
```

The thing Redis cannot do — and this is the cost — is *commit Redis state and external state in the same atomic step*. If the handler crashes between claim and response-write, the Redis row stays `pending` until its TTL expires. A retry arriving during that window sees `pending` and has to make a choice: wait, fail, or assume the original is dead and re-do the work. None of those choices is free. If you wait, retries pile up against a dead handler. If you fail, the client sees an error after a successful charge. If you re-do the work, you double-charge unless the downstream side effect (the card network) is *also* idempotent on something — at which point you've pushed the problem one layer deeper, where it has to live anyway.

The honest summary: Redis-based idempotency works when you can lean on a second layer of idempotency *inside the side effect itself*. The card networks already have this — every authorization carries its own client-supplied request ID and they de-duplicate on it. So Redis-based idempotency on top of an idempotent downstream is a perfectly reasonable design. Redis-based idempotency on top of a non-idempotent downstream is a trap.

### Why option C exists at all

When your "business write" is actually a write to Postgres *and* a publish to Kafka *and* an S3 upload, no single transaction covers all three. The token row has to live somewhere — usually in Postgres alongside the relational portion of the write — but the act of claiming the token and the act of doing the work are no longer one atomic step. You're now in a world where you might have a committed token row referencing work that only partially happened, or fully completed work with no token row to remember it by.

The way real systems handle this is the *outbox pattern*: write the token row, the business row, *and* a record of the side effect (the Kafka message, the S3 upload intent) all into the same Postgres transaction, then have a separate worker drain that "outbox" table and perform the external effects with their own per-message idempotency. The token row in the API handler is then back to being option A — it's just that the work it commits is "enqueue the side effect," not "do the side effect." We won't go deep on the outbox pattern in this guide, but it's worth knowing that when option A feels impossible because your writes span systems, the answer is usually *make the writes single-system again via an outbox*, not *give up on transactional idempotency*.

### So which one

The decision tree is shorter than the table suggests:

1. **Is the side effect a single transactional database write?** Use option A. Done.
2. **Is the side effect an external call to an already-idempotent service** (a payment processor with its own request IDs, a cloud API with `ClientRequestToken`)? Use option B. The composition of "Redis claim" plus "downstream idempotency" gives you the same guarantees as A.
3. **Does the side effect span multiple stores?** Use option A on an *outbox* table, and let a worker do the spans with its own idempotency.

Notice what we did *not* recommend: option C as a standalone choice. A dedicated idempotency table whose transactions are decoupled from the business write is the worst of both worlds — you keep all the operational complexity of two systems while losing the atomicity that makes option A correct. If you find yourself reaching for it, you're usually one design move away from an outbox.

With the storage question answered, we can finally write the full handler — the one that fixes both failures from beat 4 and honors the contract from beat 2. That's the next beat.

---
