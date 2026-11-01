# Idempotency Across External Effects

Your handler charges a card. The call takes somewhere between 200 and 800 milliseconds, it crosses the public internet to Visa or Mastercard, and the moment it returns successfully the money has moved. There is no `cards.Rollback(authID)`. A refund exists, but a refund is a new transaction with its own settlement window rather than the inverse of an authorization, so nothing you can call will undo the charge inside a database transaction.

That asymmetry breaks the design that works for everything else. [Idempotency Tokens](04-idempotency-tokens.md) shows how to make a retried request safe when the whole effect lives in one database: claim the key and do the work in a single transaction, and the uniqueness constraint settles every race. The claim and the effect commit together or not at all, which is exactly what makes it simple.

An external call cannot join that transaction. It can succeed while your transaction rolls back, or your transaction can commit while the call's response is lost in transit, and either way you are left holding a record that disagrees with the outside world. Making a retry safe here is a protocol rather than a single statement, and the protocol has to assume your process can die at any point in it.

## 1. Why one transaction stops working

The temptation is to just call the card network from inside the same handler, between `BeginTx` and `Commit`, and treat it like any other side effect:

```go
tx, _ := db.BeginTx(ctx, nil)
defer tx.Rollback()

// Claim the key.
res, _ := tx.ExecContext(ctx, `INSERT INTO idempotency_keys ...`)
if rows, _ := res.RowsAffected(); rows == 0 { /* replay */ return }

// Call the card network from inside the open transaction. (← problem)
authID, err := cards.Authorize(ctx, req.Card, req.AmountCents)
if err != nil { return }

// Write the charge row and the cached response, then commit.
tx.ExecContext(ctx, `INSERT INTO charges ...`, authID, ...)
tx.ExecContext(ctx, `UPDATE idempotency_keys SET status='completed', ...`)
tx.Commit()
```

It looks symmetric to [the single-transaction handler](04-idempotency-tokens.md). It is not. The fatal sequence is short:

```text
t = 0     BEGIN
t = 1     INSERT idempotency_keys (claim), succeeds
t = 2     cards.Authorize(), succeeds, customer is charged
t = 402   INSERT charges, succeeds
t = 403   UPDATE idempotency_keys, succeeds
t = 404   tx.Commit(), FAILS  (network blip to Postgres, deadlock, anything)
```

Postgres rolls everything back. The token row is gone. The charges row is gone. *The customer is still charged.* The next retry, which sees no token row, marches through the whole handler again and charges them a second time. We are exactly where we started at 2 AM.

There's a subtler problem too: even when the commit *succeeds*, holding a Postgres transaction open for the full 400 ms of an external call pins a connection from the pool that whole time, and you'll run out of connections at a fraction of your real throughput. So the design is wrong for both correctness and capacity.

The fix is to recognize what's actually true: the external call is a *separate* commit point. We cannot make it atomic with the database commit. So we stop pretending and structure the handler around two transactions with an external call between them.

## 2. The protocol: claim, act, record

![Claim and commit, then call the provider, then record and commit, with the row state each crash leaves behind](assets/idempotency-for-external-effects/01-three-phase-protocol.svg)

Three phases, two database transactions, one external call sandwiched in the middle. Read it through once before the code:

1. **PRE-COMMIT.** In transaction 1, atomically claim the key by inserting a row with `status = 'pending'`. Commit that transaction. The `pending` row is now globally visible. Concurrent retries will see it and know "someone is on this."
2. **DO.** Outside any database transaction, call the card network, passing our idempotency key *down* to the card network as *its* idempotency key. (We'll come back to this; it is the most important move in the whole section.)
3. **POST-COMMIT.** In transaction 2, write the business row, update the token row to `status = 'completed'`, store the response. Commit.

The code:

```go
func (s *Server) Charge(w http.ResponseWriter, r *http.Request) {
    ctx := r.Context()
    key := r.Header.Get("Idempotency-Key")
    bodyBytes, _ := io.ReadAll(io.LimitReader(r.Body, 1<<20))
    reqHash := sha256.Sum256(bodyBytes)
    var req ChargeRequest
    json.Unmarshal(bodyBytes, &req)

    // ---- Phase 1: PRE-COMMIT. Claim the key as 'pending', commit, release the conn. ----
    inserted, existing, err := s.claimKey(ctx, key, reqHash[:])
    if err != nil {
        httpError(w, http.StatusInternalServerError, "claim failed")
        return
    }
    if !inserted {
        // Duplicate. The row already exists in some state.
        s.handleDuplicate(ctx, w, key, reqHash[:], existing)
        return
    }

    // ---- Phase 2: DO. Call the card network. Pass our key as ITS idempotency key. ----
    authID, authErr := s.cards.Authorize(ctx, cards.AuthRequest{
        IdempotencyKey: key,                 // <-- the chain: same key all the way down
        Card:           req.Card,
        AmountCents:    req.AmountCents,
    })

    // ---- Phase 3: POST-COMMIT. Persist the outcome in a new transaction. ----
    tx, err := s.db.BeginTx(ctx, nil)
    if err != nil {
        // Bad: the charge may have committed at the card network, but we cannot
        // record it. The reconciliation pass (below) will recover this row.
        httpError(w, http.StatusInternalServerError, "post-commit tx failed")
        return
    }
    defer tx.Rollback()

    var respStatus int
    var respBody []byte

    if authErr != nil {
        // Authorization failed cleanly. Cache the failure response.
        respStatus = http.StatusPaymentRequired
        respBody, _ = json.Marshal(map[string]string{"error": authErr.Error()})
    } else {
        if _, err := tx.ExecContext(ctx, `
            INSERT INTO charges (auth_id, order_id, amount_cents, card_ref)
            VALUES ($1, $2, $3, $4)
        `, authID, req.OrderID, req.AmountCents, req.Card); err != nil {
            httpError(w, http.StatusInternalServerError, "charge write failed")
            return
        }
        respStatus = http.StatusOK
        respBody, _ = json.Marshal(ChargeResponse{AuthID: authID, Status: "approved"})
    }

    if _, err := tx.ExecContext(ctx, `
        UPDATE idempotency_keys
           SET status = 'completed',
               response_status = $2,
               response_body = $3,
               completed_at = now()
         WHERE key = $1
    `, key, respStatus, respBody); err != nil {
        httpError(w, http.StatusInternalServerError, "response cache failed")
        return
    }

    if err := tx.Commit(); err != nil {
        httpError(w, http.StatusInternalServerError, "commit failed")
        return
    }

    w.Header().Set("Content-Type", "application/json")
    w.WriteHeader(respStatus)
    w.Write(respBody)
}

// claimKey returns (inserted, existingRow, error).
// inserted=true means we claimed the key as 'pending' and own the work.
// inserted=false means a row already exists; existingRow describes its state.
func (s *Server) claimKey(ctx context.Context, key string, hash []byte) (bool, *idemRow, error) {
    tx, err := s.db.BeginTx(ctx, nil)
    if err != nil { return false, nil, err }
    defer tx.Rollback()

    res, err := tx.ExecContext(ctx, `
        INSERT INTO idempotency_keys (key, request_hash, status)
        VALUES ($1, $2, 'pending')
        ON CONFLICT (key) DO NOTHING
    `, key, hash)
    if err != nil { return false, nil, err }

    if rows, _ := res.RowsAffected(); rows == 1 {
        if err := tx.Commit(); err != nil { return false, nil, err }
        return true, nil, nil
    }

    // Existing row. Read it.
    row := &idemRow{}
    err = tx.QueryRowContext(ctx, `
        SELECT request_hash, status, response_status, response_body, created_at
          FROM idempotency_keys WHERE key = $1
    `, key).Scan(&row.Hash, &row.Status, &row.RespStatus, &row.RespBody, &row.CreatedAt)
    if err != nil { return false, nil, err }
    tx.Rollback()
    return false, row, nil
}
```

The shape is now very different from [the single-transaction handler](04-idempotency-tokens.md). Two transactions, both very short. Neither one holds an open connection across the card-network call. And the moment the `pending` row commits at the end of phase 1, every other replica of this service can see it.

## 3. What a retry sees at each moment

The whole point of the `pending` state is to give concurrent retries something meaningful to look at while the original is in flight. Walk through it from the duplicate's perspective:

| When the retry arrives | What it sees | What it should do |
|---|---|---|
| Before phase 1 commits | No row. | The retry will claim the key itself and *also* call the card network. This is the race window. It's narrower than the naive handler's 400 ms, typically a few milliseconds, but it's real. We close it by passing the key down to the card network, so two simultaneous authorizations on the same key collapse into one at the network. |
| During phase 2 (`pending`) | `status='pending'`, no response yet. | Wait briefly (a few hundred ms) and re-read, or respond 409 Conflict telling the client "retry in a moment." Do not re-do the work. |
| After phase 3 commits (`completed`) | Full row, response cached. | Replay the cached response, as in the single-transaction case. |
| The original handler crashed in phase 2 | `status='pending'` indefinitely. | This is the stuck case. We need a timeout. See below. |

The middle row deserves its own helper, because "wait briefly and re-read" is a real piece of code:

```go
func (s *Server) handleDuplicate(ctx context.Context, w http.ResponseWriter,
    key string, hash []byte, row *idemRow) {

    if !bytes.Equal(row.Hash, hash) {
        httpError(w, http.StatusUnprocessableEntity, "key reused with different body")
        return
    }

    // If still pending, wait a short bounded time for it to complete.
    deadline := time.Now().Add(2 * time.Second)
    for row.Status == "pending" && time.Now().Before(deadline) {
        time.Sleep(100 * time.Millisecond)
        _ = s.db.QueryRowContext(ctx, `
            SELECT status, response_status, response_body
              FROM idempotency_keys WHERE key = $1
        `, key).Scan(&row.Status, &row.RespStatus, &row.RespBody)
    }

    if row.Status != "completed" {
        // Still pending after our wait. Tell the client to retry.
        w.Header().Set("Retry-After", "1")
        httpError(w, http.StatusConflict, "request still in flight")
        return
    }

    w.Header().Set("Idempotent-Replayed", "true")
    w.WriteHeader(int(row.RespStatus.Int64))
    w.Write(row.RespBody)
}
```

The bounded wait is a courtesy, not a guarantee. If the original handler is genuinely stuck or dead, you don't want this retry hanging on the connection forever. Two seconds is plenty for the common case (original is still inside `cards.Authorize`); past that, return 409 and let the client back off and try again, by which time either the original will have completed or the stuck-pending reconciliation (below) will have moved the row out of `pending`.

## 4. Passing the key down the chain

![The same key deduplicating at every layer, and what happens when it stops at your service](assets/idempotency-for-external-effects/02-key-chain.svg)

This is the most important move in the section, and it is one line of code: `IdempotencyKey: key` in the `cards.AuthRequest`. It looks small. It does heavy work.

Recall the race window from the table: between PRE-COMMIT finishing and POST-COMMIT starting, two retries can both be in phase 2, both calling `cards.Authorize`. If the card network treats them as independent requests, we double-charge. If the card network *itself* does idempotency on the key we pass, then two simultaneous authorizations with the same key collapse into one charge at the card network. The second one just returns the result of the first.

This is what the textbooks call chained idempotency: every layer that performs a non-idempotent action accepts an idempotency key from the layer above and uses it as its own de-duplication identifier. The mobile app mints a key. The API gateway passes it to our service. Our service passes it to the card network. The card network passes it (in the form of a request ID) to its own downstream settlement system. The same string of bytes travels the entire stack, and every layer uses it to make its own contribution idempotent. Break the chain anywhere and you reintroduce duplicate risk at that link.

The corollary is critical and uncomfortable: idempotency tokens at our layer are only as strong as the idempotency of the next layer down. If the card network is not idempotent on the key we send, our `pending` state alone cannot save us from the race in phase 2. We'd need a stronger primitive at our layer, typically a distributed lock keyed on the idempotency key, held for the duration of the external call. Locks have their own failure modes (lock-holder dies, lock expires too early, fenced tokens, etc.), and most production payment APIs avoid them precisely *because* they require the downstream to be idempotent and lean on that property.

When a system performs external side effects, the first question is not how to store the token. It is whether the downstream accepts an idempotency key and what it promises about one. If it does, the chain holds. If it does not, every retry can duplicate and you are reduced to reconciling out of band, which is a materially harder system to operate.

## 5. The stuck pending row

One case the per-request handler can't solve: the original handler crashes in phase 2 (between PRE-COMMIT and POST-COMMIT) and never comes back. The `pending` row stays `pending` forever, and retries arriving after the bounded wait keep getting a conflict. The customer's money is in whatever state the card network left it, and the crash happened before anything recorded which.

This is a job for an out-of-band reconciliation worker. It runs every minute, looks for rows that have been `pending` for longer than some threshold (say, 30 seconds, comfortably longer than any legitimate `cards.Authorize` plus retries), and resolves each one by querying the downstream:

```go
func (s *Server) reconcileStuckPending(ctx context.Context) {
    rows, _ := s.db.QueryContext(ctx, `
        SELECT key FROM idempotency_keys
         WHERE status = 'pending'
           AND created_at < now() - interval '30 seconds'
         LIMIT 100
    `)
    defer rows.Close()

    for rows.Next() {
        var key string
        rows.Scan(&key)

        // Ask the card network: "what's the state of the auth for this key?"
        authResult, err := s.cards.LookupByIdempotencyKey(ctx, key)
        if err != nil { continue } // try again next pass

        tx, _ := s.db.BeginTx(ctx, nil)
        if authResult.Found && authResult.Approved {
            tx.ExecContext(ctx, `INSERT INTO charges (auth_id, ...) VALUES ($1, ...)
                                 ON CONFLICT DO NOTHING`, authResult.AuthID, ...)
            tx.ExecContext(ctx, `
                UPDATE idempotency_keys
                   SET status='completed', response_status=200, response_body=$2
                 WHERE key=$1 AND status='pending'
            `, key, mustJSON(ChargeResponse{AuthID: authResult.AuthID, Status: "approved"}))
        } else {
            // Card network has no record. The charge didn't happen.
            tx.ExecContext(ctx, `
                UPDATE idempotency_keys
                   SET status='completed', response_status=502, response_body=$2
                 WHERE key=$1 AND status='pending'
            `, key, mustJSON(map[string]string{"error": "request did not complete"}))
        }
        tx.Commit()
    }
}
```

Two things make this safe. First, the `LookupByIdempotencyKey` call on the card network is itself idempotent and read-only, querying state, not committing it. Second, the `UPDATE ... WHERE key=$1 AND status='pending'` guard ensures the reconciler can never overwrite a completed row, even if an extremely late phase-3 happens to race with it. The reconciler wins if and only if no one else has finished the work first.

This is also why we passed our key down to the card network in phase 2, so that the reconciler can look the state up by *our* key, not by some downstream-assigned ID we never got to record. The chain of idempotency is doing double duty: it prevents duplicates in phase 2, *and* it makes recovery possible after a crash in phase 2.


## 6. Incidents

### Rows are stuck in pending and the work never completes

Signal: `status = 'pending'` rows older than any plausible request duration; the external effect may or may not have happened.

<details><summary>Cause and fix</summary>
The process died between claiming the key and recording the outcome (section 2). The row cannot be deleted blindly, because the card may well have been charged. Recovery has to ask the provider what happened, using the same key, and then finish the record (section 5). A reaper that resolves stuck rows by querying the provider is part of the design rather than an afterthought.
</details>

### Retries return 409 forever and the client is wedged

Signal: a client retrying a request that never completed gets a conflict every time.

<details><summary>Cause and fix</summary>
The key was claimed, the work did not finish, and the handler treats any existing claim as a duplicate (section 3). A claim in a non-terminal state is not a completed request. Return a retryable signal for a pending claim and let the reaper resolve it, rather than telling the client it already succeeded.
</details>

### A customer is charged twice despite a correct dedupe table

Signal: two authorizations at the provider, one row in your table; the duplicate arrived after a crash and retry.

<details><summary>Cause and fix</summary>
Your key was never passed to the provider, so your dedupe protected your database and nothing else (section 4). The provider saw two unrelated authorization requests and approved both. The key has to travel down the chain, and the layer below has to honor it.
</details>

### A refund appears for a charge the customer never saw

Signal: a compensating refund issued for an authorization your records show as failed.

<details><summary>Cause and fix</summary>
Recovery guessed rather than asked. A lost response means the outcome is unknown, not failed (section 1), so resolving a pending row by assuming failure and compensating creates an effect of its own. Query the provider by key and act on what it says.
</details>

## 7. What this does not solve

- The protocol does not make the external call atomic with your write. Nothing can, because the provider is a separate system with its own durable state. It bounds the uncertainty to one row in one known state rather than removing it.
- A pending row does not tell you whether the effect happened. It records that you intended it and did not confirm the outcome, which is why recovery must query the provider rather than infer from the row.
- Passing your key down does not help if the provider ignores it. The guarantee is only as strong as the weakest layer that honors the key, so this depends on a provider contract rather than on your code.
- A reaper does not make the system eventually consistent on its own. It resolves rows it can reach a verdict on; a provider that cannot answer leaves the row genuinely unresolved, which needs a human path.
- None of this gives exactly-once. It gives at-least-once delivery with effectively-once effects, provided every layer in the chain deduplicates on the same key.

Which way to fail, decided in advance:

| Situation | Choice |
|---|---|
| The provider's response is lost | Treat the outcome as unknown. Never as failed |
| A pending row is older than the request budget | Query the provider. Do not delete and do not compensate |
| The provider cannot answer | Leave the row unresolved, alert, and escalate to a human |
| A retry arrives on a pending claim | Return a retryable signal, not a success and not a duplicate |
| The provider does not support idempotency keys | Treat every retry as potentially duplicating, and reconcile out of band |

## 8. In an interview

The question that separates answers here is what happens to the external call when the process dies mid-request. "We use an idempotency key" describes the database; the design is in the three-phase shape and in who the recovery path asks.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Why not call the provider inside the transaction? | It makes the transaction long | That the call cannot be rolled back, so a transaction abort after a successful charge leaves the database denying money that moved |
| What is the shape then? | Call it outside the transaction | Three phases: claim and commit, act, then record and commit, so a crash always leaves exactly one row in a known non-terminal state |
| How do you resolve a pending row? | Retry the call | That you query the provider by the same key first, because retrying blindly is what charges twice, and that a lost response means unknown rather than failed |
| How does the provider avoid duplicating? | It deduplicates | That your key is passed down as its key, so the chain deduplicates on one identifier end to end |
| What does a retry see while the work is in flight? | A conflict | That a pending claim is not a duplicate: it returns a retryable signal, since answering success would be a lie and answering duplicate would wedge the client |
| Is this exactly once? | No | At-least-once with effectively-once effects, and only while every layer honors the same key |

Mistakes that cost points: putting the provider call inside the database transaction; deleting a pending row during cleanup; treating a lost response as a failure; and omitting the key from the downstream call.

## 9. Quick Reference

```text
Why one transaction is not enough:
  an external call cannot join your transaction and cannot be rolled back
  success + your rollback  -> money moved, your records deny it
  commit + lost response   -> outcome UNKNOWN (never "failed")

The three phases, each a separate commit:
  BEGIN  claim the key, status='pending', store the request hash   COMMIT
  DO     call the provider, PASSING YOUR KEY AS ITS KEY           (no transaction open)
  BEGIN  record the outcome, status='done' (or 'failed')          COMMIT

  a crash anywhere leaves exactly one pending row in a known state
  => recovery is always "resolve this row", never "guess what happened"

Recovery:
  reaper finds pending rows older than the request budget
  it QUERIES THE PROVIDER by the same key
    provider says succeeded -> finish the record forward
    provider says not found -> safe to mark failed
    provider cannot answer  -> leave unresolved, alert, human path
  never: delete the row, retry blindly, or compensate on an unknown

What a retry sees:
  no row            -> it claims, and does the work
  pending row       -> retryable signal (not success, not duplicate)
  done row          -> replay the stored response
  row, hash differs -> 422; the client reused a key for a different intent

The chain:
  your dedupe protects your database only
  the key must travel down, and each layer must honor it
  guarantee = the weakest layer in the chain
```

## 10. Related Notes

- [Idempotency Tokens](04-idempotency-tokens.md): the single-transaction case this note extends, plus the token's design, the fingerprint, and expiry.
- [Distributed Transactions](03-distributed-transactions.md): the outbox, the at-least-once plus idempotent-consumer contract, and why saga compensations need this machinery to be retryable.
- [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md): why the claim and the local write must share a transaction.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): fencing tokens, the same identifier idea applied to who may write.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): at-least-once delivery and consumer-side deduplication.
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): reconciliation when a downstream system disagrees with your records.
