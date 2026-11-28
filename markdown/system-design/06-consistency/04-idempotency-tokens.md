# Idempotency Tokens

A checkout service creates order `91827` and commits. Its reply is lost. The app resends the request. If the server can recognize the original checkout, the app can recover the order that already exists.

![A lost reply leads to a second attempt of the same checkout](assets/idempotency-tokens/01-retry-duplicates.svg)

An **idempotency key** identifies one intended operation across attempts. If the effect is a database row, commit the key, the row, and the replayable outcome in one transaction. If the effect is an external authorization, use the recovery protocol in [Idempotency Across External Effects](06-idempotency-for-external-effects.md).

## 1. The network cannot tell you what happened

After a timeout, the server may have missed the request, may still be processing it, or may already have committed it. The same network symptom covers all three outcomes. On retry the client sends the identity of the original checkout.

| What the server can establish | What it does |
|---|---|
| No prior operation in the replay window | Try to claim the key and execute. |
| Same key and matching request, work still pending | Return an in-progress result or wait within the request budget. |
| Same key and matching request, terminal result | Replay the stored result. |
| Same key and different request | Reject the mismatch. |

The replay result describes the original attempt. A separate resource read can show the current state, including changes since the attempt. The API defines how long it can recognize the key. A durable business identity can continue to protect the operation after the replay body expires.

## 2. The token itself

Before any server code, be precise about what the server receives. The token sounds trivial, "just a unique string, right?", but every choice about it has a consequence that surfaces later, usually in production. Four choices matter: who generates it, what goes in it, how it travels, and how long it lives.

### Who generates it

Create or obtain a stable identifier before repeating the mutation. A client-generated key works well when the app knows the intent before making the call. A previously created payment or order ID can also supply the identity if the client already has it and the server enforces uniqueness on it.

For a payment button, create one intent and persist its key before sending the request. A timeout or app restart resumes that intent. A deliberate second purchase creates a new one.

```go
type ChargeIntent struct {
    OrderID        string
    AmountCents    int64
    Card           CardRef
    IdempotencyKey string
}

func newChargeIntent(order string, amount int64, card CardRef) ChargeIntent {
    return ChargeIntent{
        OrderID:        order,
        AmountCents:    amount,
        Card:           card,
        IdempotencyKey: uuid.NewString(),
    }
}
```

The retry loop reuses this object. Persist the object first if the client must recover the same operation after a restart.

### Choosing the token value

Use an opaque ID that remains stable for the intent. A client may generate a high-entropy key or reuse a resource ID issued by the server. The server authenticates the caller and scopes the lookup separately. The key supplies no permissions.

The boring, correct answer is a random UUIDv4 or a 128-bit random string. UUIDv4 gives you 122 bits of randomness, which is enough that the global birthday-collision probability is effectively zero even at planet-scale traffic. ULIDs are also fine and have the small advantage of being lexicographically sortable by time, which can help when you want to index them in a database. Anything shorter than 64 bits of entropy is a future incident waiting to happen.

A customer can send two intentional $5 tips with identical bodies. The first uses `tip-1` and the second uses `tip-2`. A retry of the first still uses `tip-1`. The key identifies the action. A fingerprint of the payload checks whether the caller changed that action while reusing the key.

### Where it rides on the wire

This API uses the `Idempotency-Key` request header. Other APIs may put the key in a different field or use a different header. [IETF header draft](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/).

```http
POST /v1/charges HTTP/1.1
Host: api.example.com
Idempotency-Key: checkout-7
Authorization: Bearer ...
Content-Type: application/json

{"order_id": "91827", "amount_cents": 4200, "card_ref": "card_abc"}
```

Why the header and not a body field? Two practical reasons. First, the token applies uniformly to every endpoint that needs idempotency, so it shouldn't pollute every request schema. Second, middleware, gateways, proxies, observability, can read headers without parsing the body, which makes it easy to log, rate-limit, or sample on the key without touching application code.

A few scope rules that save pain later. The key's namespace is *(authenticated principal, endpoint)*, not global. Two different customers sending the same UUID by coincidence must not collide. Replaying yesterday's `POST /charges` token against `DELETE /charges/123` must not match. A composite key of authenticated principal, operation type, and client key gives each operation its own scope. If an API requires a key to be exclusive across routes, it needs a broader unique key and must verify the stored operation type on replay.

### How long it lives

A token isn't remembered forever. It has a lifetime, after which the server forgets it ever existed and a request bearing it will be treated as brand new. The lifetime is a tradeoff: longer means more storage and more protection against very late retries; shorter means cheaper and less risk of replaying a stale response after the underlying state has moved on.

Set the replay window from the client and queue retry budgets. A mobile app can return hours later. A synchronous service may give up in seconds. For example, Stripe documents when API v1 may prune keys at or after 24 hours. Verify the API version and scope before applying it to another service. [Stripe replay contract](https://docs.stripe.com/api/idempotent_requests).

One subtle rule about lifetime: the *response* you cached has to remain valid for the *whole* lifetime of the token. If you cache the `200 OK` for a charge for 24 hours, but the charge gets refunded six hours later, a retry at hour seven will still get back the original "approved" response. That's usually fine. The retry is asking *"did my charge succeed?"* and the honest answer is *"yes, it did, what happened to it afterward is a different question."* But it's worth being explicit about: the token replays the *outcome of the original request*, not the *current state of the resource*.

That's the whole anatomy: a random, opaque, client-minted string, tied to an intent, scoped per principal-and-route, carried in a header, and remembered by the server for a bounded window. With that in hand, we can finally turn to the server and ask the question we've been circling: *what does the handler have to do, in what order, to honor the contract?*


## 3. The naive handler, and how it breaks

Start with the most obvious implementation. Read the header, check a map, return the cached response if this token has been seen before, otherwise do the work and remember the answer. The map is guarded by a mutex, so concurrent requests cannot corrupt it.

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
    rawKey := r.Header.Get("Idempotency-Key")
    key := scopedKey(authenticatedPrincipal(r), "POST /charges", rawKey)
    if rawKey == "" {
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

The mutex protects reads and writes to the map. Two handlers can still see an empty entry before either reaches the write-back.

### The race

Both requests carry `checkout-7` and ask to authorize $42 for order 91827. This deliberately broken handler calls the external provider. Section 5 returns to a local-only write to show the database boundary by itself.

Two attempts with the same key reach a single handler instance before either has stored a response.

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

The provider authorized the amount twice. The second write-back replaced A1 with A2, so later retries return A2.

This is the same outcome as the original bug. The idempotency layer didn't help. The mutex made us *feel* safe, but it only protected the integrity of the map, not the integrity of "at most one charge per token."

### Where exactly did it fail

Stare at the timeline and the failure mode is obvious. The mutex was held during the *check* and the *write*, but it was released for the entire 400 ms of `cards.Authorize`. That gap is the race window. Anything that arrives during the gap sees a miss, even though another goroutine is mid-flight on the same key.

You might be tempted to fix this by holding the mutex across the whole handler, check, charge, write-back, all under one lock. Don't. That mutex is global. Holding it across a 400 ms card-network call means *every* charge in the system, even ones with different keys, serializes behind every other charge. Throughput collapses from thousands per second to two-and-a-half. You've turned a correctness bug into an availability bug.

The mutex misses two boundaries.

Failure 1: the check-and-act gap. Between "I checked and it wasn't there" and "I wrote that it's there now," other goroutines are free to do the same check and reach the same conclusion. This is the classic *time-of-check to time-of-use* (TOCTOU) race. The fix isn't a bigger mutex, it's making the *claim* of the key atomic with the *check* of the key. Database-people know this move: `INSERT ... ON CONFLICT DO NOTHING` does it in one round trip. Redis-people know it as `SET NX`. Either way, the primitive we need is "atomically reserve this key, telling me whether I was the first."

Failure 2: the in-memory map. `h.seen` is a `map` in one Go process. The moment you run two replicas of this service behind a load balancer, which you will, on day one of production, the retry can land on a different pod that has never heard of this key. Both pods will hit the card network. Both pods will write to their own local maps. The mutex on either pod was guarding the wrong thing all along: the shared state of "have we seen this token" doesn't live in any single process's RAM. It has to live somewhere both replicas can see, with semantics strong enough to support the atomic claim from Failure 1.

So the naive handler taught us two things by failing. The token's storage has to be shared across all servers that might handle the retry, and the act of claiming a token has to be atomic with checking for it. One operation, not two. A handler that satisfies both can finally honor the contract from section 1.

Which lands us, naturally, at the next question: where do we put the token, and what's the smallest atomic operation we can express on that store?


## 4. Where the token lives

Put the claim at the boundary that can enforce it. For a local write, use the same database transaction as the effect. For an external call, keep a durable operation record and preserve identity at the effect's destination.

| Where the key lives | What the claim protects | What recovery needs |
|---|---|---|
| Same transaction as the local business write | Unique key, business row, and replay result commit together | Read or retry the same key after a lost commit reply. |
| Redis cache or separate claim store | Can suppress overlapping work while the claim exists | Resolve the effect separately. TTL, eviction, and asynchronous failover can lose a claim. |
| Durable operation record before an external call | Gives every attempt the same stored provider identity | Recover the provider outcome, then finalize local state once. |
| Transactional outbox | Commits a durable instruction to perform an effect | The relay can resend. The consumer needs its own effect identity. |

### A claim in the transaction

The primary key is the authority for one local checkout. A second insert with the same key waits for the first transaction's outcome. If the first commits, the second statement can load and replay it. If the first rolls back, the second can claim the key. Section 5 shows both paths.

### A claim in a cache

A Redis `SET key value NX EX seconds` is one atomic operation on the current server. If it covers a provider call, the process can crash after the provider succeeds and before the cache records the reply. A second worker then needs the original provider identity and a supported resolution path. Redis asynchronous failover can also lose the claim. Use a cache to suppress extra traffic if the durable protocol remains correct when the cache entry is absent. [Redis write safety](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/#write-safety).

### Work that spans systems

For an asynchronous checkout, commit the local business change and an outbox record together. The API can acknowledge that it scheduled the action. The worker still needs an idempotency contract at every external effect. [Distributed Transactions](03-distributed-transactions.md) explains the relay and consumer transaction. [External Effects](06-idempotency-for-external-effects.md) covers calls whose outcome may be unknown.

## 5. The full Postgres handler

The handler records checkout `checkout-7` for order 91827 and $42. It stores a local checkout ID and status `recorded`. No provider is called. The source uses `scopedKey`, `authenticatedPrincipal`, and `newCheckoutID` as application-supplied helpers. A single PostgreSQL transaction covers the claim, the checkout row, and the response. The example uses exact request bytes as its replay contract.

### The schema

The business table stores the checkout record. The replay table stores a unique scoped key and its outcome.

```sql
CREATE TABLE checkout_records (
    checkout_id  TEXT   PRIMARY KEY,
    order_id     TEXT   NOT NULL,
    amount_cents BIGINT NOT NULL CHECK (amount_cents > 0),
    card_ref     TEXT   NOT NULL
);

CREATE TABLE idempotency_keys (
    key             TEXT        PRIMARY KEY,
    request_hash    BYTEA       NOT NULL,         -- SHA-256 of the request bytes in this example
    status          TEXT        NOT NULL,         -- 'pending' | 'completed'
    response_status INT         NULL,             -- HTTP status of the cached response
    response_body   BYTEA       NULL,             -- cached response body
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at    TIMESTAMPTZ NULL
);

```

The replay table's primary key is an unambiguous encoding of the authenticated principal, the operation, and the header. It gives the unique insert an authoritative record to arbitrate. If the business allows only one checkout per order, add and enforce that invariant separately from request replay.

`request_hash` is the SHA-256 of the request body bytes in this example. We store it so we can detect a client misusing the key, same key, *different* body, and reject the call instead of silently replaying the wrong response. Section 7 gives this case its full treatment, but the column belongs on the table from day one.

`status` is the two-state machine: `pending` while the work is in flight, `completed` when the response is final. An ordinary concurrent reader sees the row only after it becomes `completed` and commits. The external operation in Chapter 6 can instead commit its `pending` state.

`response_status` and `response_body` are the cached response. They're what we replay to every retry that arrives after the first commit.

`completed_at` supplies the origin for terminal result retention in section 8.

### Two sessions claim the same key

![The unique insert arbitrates concurrent claims](assets/idempotency-tokens/02-claim-is-the-lock.svg)

Session A inserts `checkout-7`. Its `pending` row is private to A's transaction. Session B attempts the same insert at Read Committed and waits on the unique constraint within its request budget.

| Session A | B's insert | B's next step |
|---|---|---|
| Commits the local checkout and completed response. | Inserts zero rows. | Read the completed record in a new statement. Compare fingerprints and replay. |
| Rolls back. | Can insert the key. | Create and record the local checkout. |
| Loses the database reply at commit. | The database outcome, once known, determines either path above. | Preserve the scoped key. A transport failure alone cannot establish the outcome. |

If both rows commit, a new transaction sees the checkout and its recorded outcome together. If B's request deadline expires while it waits, the client can retry with the same key. Cleanup can race B's lookup after the retention deadline. A missing response is then handled by the business identity or expiry policy in section 8. [PostgreSQL INSERT](https://www.postgresql.org/docs/18/sql-insert.html) · [PostgreSQL Read Committed](https://www.postgresql.org/docs/18/transaction-iso.html#XACT-READ-COMMITTED).

### The full Go implementation

The handler follows the state table. It leaves the transaction before sending a replay.

```go
type CheckoutRequest struct {
    OrderID     string `json:"order_id"`
    AmountCents int64  `json:"amount_cents"`
    Card        string `json:"card_ref"`
}

type CheckoutResponse struct {
    CheckoutID string `json:"checkout_id"`
    Status string `json:"status"`
}

type Server struct {
    db *sql.DB
}

func (s *Server) Checkout(w http.ResponseWriter, r *http.Request) {
    ctx := r.Context()

    rawKey := r.Header.Get("Idempotency-Key")
    key := scopedKey(authenticatedPrincipal(r), "POST /v1/checkouts", rawKey)
    if rawKey == "" {
        httpError(w, http.StatusBadRequest, "missing Idempotency-Key header")
        return
    }

    bodyBytes, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 1<<20))
    if err != nil {
        var tooLarge *http.MaxBytesError
        if errors.As(err, &tooLarge) {
            httpError(w, http.StatusRequestEntityTooLarge, "body too large")
            return
        }
        httpError(w, http.StatusBadRequest, "cannot read body")
        return
    }
    reqHash := sha256.Sum256(bodyBytes) // exact-byte fingerprint; canonicalization is an alternative

    var req CheckoutRequest
    if err := json.Unmarshal(bodyBytes, &req); err != nil {
        httpError(w, http.StatusBadRequest, "invalid JSON")
        return
    }
    if req.OrderID == "" || req.AmountCents <= 0 || req.Card == "" {
        httpError(w, http.StatusBadRequest, "invalid checkout request")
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
        tx.Rollback()
        httpError(w, http.StatusInternalServerError, "claim failed")
        return
    }
    rows, err := res.RowsAffected()
    if err != nil {
        tx.Rollback()
        httpError(w, http.StatusInternalServerError, "claim result unavailable")
        return
    }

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
            tx.Rollback()
            httpError(w, http.StatusInternalServerError, "lookup failed")
            return
        }

        if !bytes.Equal(existingHash, reqHash[:]) {
            tx.Rollback()
            // Same key, different payload.
            httpError(w, http.StatusUnprocessableEntity,
                "Idempotency-Key reused with different request body")
            return
        }

        // A visible row in this example should already be complete.
        if status != "completed" || !respStatus.Valid {
            tx.Rollback()
            httpError(w, http.StatusInternalServerError, "invalid replay record")
            return
        }

        tx.Rollback()
        w.Header().Set("Content-Type", "application/json")
        w.Header().Set("Idempotent-Replayed", "true")
        w.WriteHeader(int(respStatus.Int64))
        w.Write(respBody)
        return
    }

    // ---- 2b. We claimed it. Do the business write. ----
    checkoutID := newCheckoutID() // Application helper that returns a fresh local ID.
    if _, err := tx.ExecContext(ctx, `
        INSERT INTO checkout_records (checkout_id, order_id, amount_cents, card_ref)
        VALUES ($1, $2, $3, $4)
    `, checkoutID, req.OrderID, req.AmountCents, req.Card); err != nil {
        tx.Rollback()
        httpError(w, http.StatusInternalServerError, "checkout write failed")
        return
    }

    // ---- 3. Cache the response, mark completed, all in the same tx. ----
    respBody, _ := json.Marshal(CheckoutResponse{CheckoutID: checkoutID, Status: "recorded"})
    if _, err := tx.ExecContext(ctx, `
        UPDATE idempotency_keys
           SET status = 'completed',
               response_status = $2,
               response_body = $3,
               completed_at = clock_timestamp()
         WHERE key = $1
    `, key, http.StatusOK, respBody); err != nil {
        tx.Rollback()
        httpError(w, http.StatusInternalServerError, "response cache failed")
        return
    }

    // ---- 4. One commit. Everything becomes visible at the same instant. ----
    if err := tx.Commit(); err != nil {
        // A transport error can leave the commit outcome unknown.
        httpError(w, http.StatusServiceUnavailable, "retry with the same key")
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

### Returning the result

The duplicate branch closes its database transaction before writing the HTTP response. This returns the connection to the pool even if the client reads slowly. A duplicate-heavy API can check for a completed result first. It still needs the unique insert to arbitrate a missing result.

The example adds `Idempotent-Replayed: true` on a successful replay. The stored HTTP status and body describe the original request. An authenticated read can show the resource's current state.

## 6. When the effect leaves your database

A provider can accept a request and lose its reply. The local database can still be missing the result. Start by recording a durable operation identity and preserve it when you call the provider. Resolve the remote outcome before recording a final result. [Idempotency Across External Effects](06-idempotency-for-external-effects.md).

## 7. The fingerprint, and how clients break the contract

The server stored the fingerprint alongside `checkout-7`. A matching key reaches that row. Before it can replay the result, it checks that the request also matches.

| Request after the original $42 checkout | Outcome |
|---|---|
| Same principal, endpoint, key, and exact body. | Return the response recorded for order 91827. |
| Same scoped key, but the amount changes from 4200 to 5200 cents. | Return 422. Replaying would report the earlier amount for a different request. |
| Same scoped key, with only the JSON field order changed. | Exact-byte contract returns 422. A semantic contract can accept it after validating the decoded fields. |
| Same literal key under another authenticated account. | This is a different scoped key. It cannot retrieve the first account's response. |

A retry layer can change whitespace or regenerate fields accidentally. A caller can also reuse the key for a different intent. Compare at the boundary the API actually promises.

### The canonicalization trap

The handler in section 5 uses exact bytes. Its client persists and resends those bytes. If the API accepts semantically equal JSON, hash the validated representation the business operation actually uses.

```text
First attempt: {"order_id":"91827","amount_cents":4200,"card_ref":"card_abc"}
Retry:         {"amount_cents":4200,"card_ref":"card_abc","order_id":"91827"}
```

For a versioned semantic contract, decode and validate the fields before encoding the fingerprint. This alternative also handles currency, which the fixed-currency handler in section 5 does not expose. Apply any currency defaults before hashing.

```go
type chargeFingerprint struct {
    Version     int    `json:"version"`
    OrderID     string `json:"order_id"`
    AmountCents int64  `json:"amount_cents"`
    Currency    string `json:"currency"`
    CardRef     string `json:"card_ref"`
}

func fingerprintCharge(intent chargeFingerprint) ([32]byte, error) {
    canonical, err := json.Marshal(intent)
    if err != nil {
        return [32]byte{}, err
    }
    return sha256.Sum256(canonical), nil
}
```

The same schema version, amount, currency, order, and card reference produce the same hash. A changed amount produces a different one. Decode money into its exact domain type. Generic Go JSON decoding converts numbers to `float64`, so integers `9007199254740992` and `9007199254740993` can become the same value. Reject ambiguous input such as duplicate fields according to the API contract. Preserve array order, case, and Unicode forms unless the application treats those forms as equivalent. Store the fingerprint version so a deploy can still compare retries created under the older rules. [Go JSON decoding](https://pkg.go.dev/encoding/json#Unmarshal) · [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html).

### The 422 response body

The handler returns the error field. A fuller API response can also give the caller a remediation hint:

```http
HTTP/1.1 422 Unprocessable Entity
Content-Type: application/json

{
  "error": "Idempotency-Key reused with different request body",
  "key": "checkout-7",
  "hint": "If this is a new operation, generate a fresh Idempotency-Key. If this is a retry, ensure the request body is identical to the original."
}
```

The hint gives separate instructions for a retry and a new operation.

Give the mismatch reason without returning the stored request. The original body can contain sensitive data.

### Putting it together

Fingerprints validate what was requested within an authenticated scope. Retention determines how long the service can find that fingerprint and replay the result.

## 8. Replay retention and cleanup

A checkout using `checkout-7` at 23:59 can retry at 00:01. Both attempts belong to the same operation. Keep the same scoped key throughout the promised replay window.

![The same key is still active when a retry crosses midnight](assets/idempotency-tokens/03-replay-retention.svg)

| Request | Record with key alone | Record with key and creation time |
|---|---|---|
| 23:59: first `checkout-7` request | Insert `checkout-7`. | Insert `(checkout-7, 23:59)`. |
| 00:01: retry inside the replay window | Conflict with `checkout-7`. Replay the prior outcome. | `(checkout-7, 00:01)` is a distinct key. A second insert would succeed. |

A table partitioned by creation time needs a unique key that includes the partition column. `PRIMARY KEY (key, created_at)` permits two rows with the same key and different timestamps. The handler’s `ON CONFLICT (key)` also requires a constraint on `key` alone. Keep the live registry unique by scoped key. If it needs partitioning for load, route every attempt for a key to the same hash partition and retain that unique key there. Time partitions can hold historical rows outside the live request path. Drop a time partition only after its entire range is older than the applicable retention boundary. [PostgreSQL partitioning limits](https://www.postgresql.org/docs/18/ddl-partitioning.html#DDL-PARTITIONING-DECLARATIVE-LIMITATIONS).

### Sizing the registry and cleanup rate

At 1,000 new logical operations/s and a 24-hour window, the steady-state registry holds about 86.4 million results. At 500 bytes per result, that is about 43.2 GB before indexes and storage overhead. A 5 KB average body raises it to 432 GB. Replays add lookup load. They reuse the existing row.

The cleanup job's sustained rate must exceed the rate of rows becoming eligible. One batch of 1,000 every five seconds removes at most 200/s, so it falls behind at this volume. Batch size, worker count, and the interval between commits determine the rate. Watch deletion lag, WAL, replication lag, and vacuum capacity.

### Deleting eligible results

Record a replay deadline for terminal results, and keep unresolved operations available to recovery. In the single-transaction example, the registry can treat `completed_at` as the retention origin. Index it for cleanup.

```sql
CREATE INDEX idempotency_keys_terminal_expiry_idx
    ON idempotency_keys (completed_at)
    WHERE status = 'completed';

WITH expired AS (
    SELECT key FROM idempotency_keys
     WHERE status = 'completed'
       AND completed_at < now() - interval '24 hours'
     ORDER BY completed_at
     LIMIT 1000
     FOR UPDATE SKIP LOCKED
)
DELETE FROM idempotency_keys
 WHERE key IN (SELECT key FROM expired);
```

The transaction stays bounded. A worker can skip rows currently being processed. Long transactions and replication load can still limit cleanup throughput.

### Keeping large results and late retries safe

An immutable result reference can reduce storage if the referenced data is available for the replay window. A generated object that is separate from the database needs a durable publication or recovery path. Measure compression costs and storage savings on the actual response.

After replay expiry, a blindly accepted key can look new. For financial operations, keep the business identity or a tombstone beyond response expiry. A late retry must supply that identity or still map to it. Define which terminal result or status URL you can return without issuing a second effect.

## 9. Four shapes of the same idea

Choose a mechanism by the effect you need to protect. These four options enforce different conditions.

### Pattern 1: PUT with a client-chosen resource ID

The cleanest alternative, and the one large APIs reach for whenever the operation is "create a resource." Instead of `POST /charges` with an `Idempotency-Key` header, the client picks the resource's identifier up front and does:

```http
PUT /charges/checkout-7 HTTP/1.1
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

The whole token system collapses into "the resource has a unique primary key, and we use `INSERT ... ON CONFLICT` on it." No `idempotency_keys` table, no janitor, no TTL. The deduplication identity lasts as long as the resource or a retained tombstone. Deleting and recreating the identifier can re-enable the operation. A repeated PUT can be idempotent for stored resource state while still creating different responses or auxiliary effects; verify the API contract.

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

Use a strong ETag for `If-Match`. The server applies the update only if the current ETag still equals `v7`. On retry, the second attempt also carries `If-Match: "v7"`, but by then the version has advanced to `v8`, so the server returns `412 Precondition Failed` and the update doesn't apply twice. The version guards the write. A `412` can mean that the original attempt succeeded or that another writer changed the resource. Keep an operation identity if the client needs to learn the original outcome.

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

For operations where the *content itself* uniquely identifies the request, you can skip identifiers entirely and use the hash of the content as the key. Git does this. Every blob, tree, and commit is named by the SHA-1 (now SHA-256) of its contents. Docker image layers do this. Storing the same content twice is a guaranteed no-op because both writes hash to the same address:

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

A broker can remove some delivery duplicates. Kafka’s idempotent producer uses producer identity and sequence numbers to avoid duplicate appends from producer retries. A topic key controls routing and does not identify all duplicate business events.

For Kafka-to-Kafka processing, a transaction can couple output records and consumed offsets. For a consumer writing a separate database, use a stable event ID and commit its inbox record and business mutation in one database transaction. Acknowledge after it commits. A provider call needs the same external-effect recovery used in section 6. [Kafka delivery semantics](https://kafka.apache.org/43/design/design/#message-delivery-semantics).

### The principle underneath

| Mechanism | What it checks | What you learn if a second request arrives |
|---|---|---|
| Scoped idempotency record | Exact operation identity and matching request. | Replay the recorded outcome within the contract. |
| PUT for a specific resource ID | Identity of the resulting resource. | Retry the same desired resource state. The original response may differ. |
| Strong ETag with If-Match | Current version of the resource. | A 412 says the expected version no longer matches. It does not identify which request changed it. |
| Content-addressed object | Identity of immutable bytes. | Reuse the same blob. Other effects need their own identity. |
| Consumer inbox | Event identity within the consumer's database. | A repeated event cannot apply the same local business write again. |

## 10. Incidents

Each symptom below is one you will meet in a ticket or a page, with the signal that identifies it and the section holding the fix.

### A customer was charged twice and nothing errored

Signal: two rows in `charges` seconds apart, same card, same amount; both authorizations approved by the network; no exception anywhere.

<details><summary>Cause and fix</summary>
Two attempts reached the provider with separate authorization identities. No component misbehaved, which is why no alert fired. The fix is the whole note: a client-supplied key, a uniqueness claim in the database, and the external call carrying that key down to the card network (sections 5 and 6).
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
Retention is too long, or stored responses are too large (section 8). Keys only need to outlive the longest client retry window, usually 24 hours rather than forever. Size batched cleanup for the incoming unique-intent rate and preserve one live uniqueness boundary across dates.
</details>

### A key disappears while a client is still retrying

Signal: a retry after a long delay performs the work a second time, right around the retention boundary.

<details><summary>Cause and fix</summary>
Expiry raced the client's retry schedule (section 8). Retention has to exceed the maximum client retry window with margin, and the client's backoff must be bounded so that window is knowable. A replay after the recorded identity has expired can create a new effect unless a durable business key or tombstone still rules it out.
</details>

## 11. Boundaries of the replay guarantee

- Two distinct intents may still race on the same resource. Protect the resource invariant with a conditional write, constraint, or transaction.
- The authenticated scope determines which caller may replay a result. The fingerprint checks the expected request within that scope.
- When replay storage expires, a durable business ID or retained tombstone can still prevent duplicate effects.
- A local claim protects the local transaction. External recovery uses the provider’s stable identity and documented behavior.

## 12. In an interview

The signal that separates a strong answer here is naming where the dedupe is enforced. Candidates who say "we'd use an idempotency key" and stop have described the header; the design is in whether the claim and the work share a transaction, and what happens when the process dies between them.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| How do you prevent a retry from writing the same local checkout twice? | Claim the scoped key with a unique insert in the checkout transaction. | If the write is a provider charge, also preserve and reconcile the provider operation as in [Chapter 6](06-idempotency-for-external-effects.md). |
| Where does the operation identity come from? | The client can generate it when the user starts the action. | A previously issued resource ID can also work if it identifies the same intent and the server enforces its uniqueness. |
| Where do you store it? | In the same transaction as the local business write. | A cache can reduce traffic. If the effect is external, a durable operation record and provider identity support recovery even when that cache is lost. |
| What if the process dies mid-request? | Retry | For a purely local effect, nothing is half-done: the claim and the write share a transaction. For an external call it is a three-phase protocol with a pending row, covered in the external-effects note |
| Same key, different body? | Replay the first response | That replaying is wrong here: hash the canonical body, reject a mismatch, and surface the client's bug rather than returning data it did not ask for |
| How long do you keep keys? | Forever, or a day | That retention is a contract with the client's retry window, and that the same scoped key must stay unique across the replay window |
| What can you promise a caller? | A matching request reuses the same local effect within the replay contract. | State the uniqueness boundary and replay duration. Confirm any separate provider guarantee before promising the same result for that effect. |

Mistakes that cost points: checking for the key before inserting it; putting the key in a cache that can evict; treating a pending claim as a completed one; replaying a response for a mismatched body; and promising exactly-once.

The problems that use this note: any design with payments, order placement, or an external provider call, plus the compensations in [Distributed Transactions](03-distributed-transactions.md), which need this machinery to be safely retryable.

### Apply the mechanism

A local commit returns a connection error and the client retries from another region. Name the authoritative deduplication store, preserve the scoped key, and explain both possible commit outcomes. Then describe how you would introduce this contract into an API with existing clients. Explain your choice aloud with a drawing in 90 seconds, including the invariant, source of truth, and failure behavior.

## 13. Quick Reference

```text
Why it is needed:
  the network cannot tell a client whether a request succeeded
  => clients must retry  => the server must recognize repeats
  a duplicate may arrive; deduplicate within the particular effect boundary

The token:
  stable across retries of one intent, whether client-generated or already issued
  opaque, high-entropy (UUIDv4 or 128-bit random), no PII, scoped per endpoint+account
  carried in the Idempotency-Key header
  lifetime >= the client's maximum retry window, with margin

The claim IS the lock:
  BEGIN
    INSERT INTO idempotency_keys (key, request_hash, status)
    VALUES ($1, $2, 'pending')
    ON CONFLICT (key) DO NOTHING          -- the uniqueness constraint decides the winner
    -- rows == 0 ? someone else claimed it: replay or signal retry
    <business write>                      -- SAME transaction as the claim
    UPDATE idempotency_keys SET status='completed', response_body=$3 WHERE key=$1
  COMMIT
  checking-then-inserting is a race; the insert must be the check

External side effects: a separate protocol, see the external-effects note
  the claim and an outside call cannot share a transaction, so it becomes
  claim/COMMIT -> call -> record/COMMIT, with a reaper that asks the provider

The fingerprint:
  store SHA-256 of the validated request bytes with the scoped key
  same key + same body  -> replay the stored response (add Idempotent-Replayed)
  same key + diff body  -> 422, do NOT replay; the client has a bug
  canonicalize carefully: key order, number format, absent vs null, unicode form

Forgetting:
  retention follows the published retry contract plus its operational margin
  live key stays unique across dates; batch deletion by terminal expiry
  store large responses by reference, not inline

Request identities and conditional operations:
  1 Idempotency-Key + dedupe table   scope to principal and operation
  2 PUT with a client-chosen ID      idempotent by HTTP semantics
  3 Conditional write with an ETag   compare-and-set; also prevents lost update
  4 Content-addressed immutable data   bytes supply the identity
  5 At-least-once + downstream dedupe  dedupe on a stable event id
```

## 14. Related Notes

- [Idempotency Across External Effects](06-idempotency-for-external-effects.md): the protocol for when the effect is a call to someone else's system, where the claim and the effect cannot share a transaction.
- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): why the claim and the business write must share one transaction, and how to protect a resource when two distinct operation IDs write it.
- [Concurrency Control](02-concurrency-control.md): the uniqueness constraint and first-committer-wins machinery that makes the claim safe.
- [Distributed Transactions](03-distributed-transactions.md): the outbox, the exactly-once contract, and why every saga compensation needs to be idempotent.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): fencing tokens, the same idea applied to who may write rather than to whether a write repeats.
- [REST API Design](../03-data-modeling/12-rest-api-design.md): where the header sits in the contract, and the HTTP semantics behind the PUT and ETag shapes.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): at-least-once delivery and consumer-side deduplication.

Implementation sources: [PostgreSQL INSERT and unique conflicts](https://www.postgresql.org/docs/18/sql-insert.html), [PostgreSQL transaction resolution unknown](https://www.postgresql.org/docs/18/errcodes-appendix.html), and [Stripe retry and idempotency contracts](https://docs.stripe.com/error-low-level). Stripe API versions differ; verify the retention contract for the API you use.
