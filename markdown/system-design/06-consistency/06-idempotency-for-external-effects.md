# Idempotency Across External Effects

A customer holds seat hold `h7` (a temporary reservation, like seat `14C` in [Concurrency Control](02-concurrency-control.md)) and checks out for $30. The checkout service asks payment provider A for a card **authorization**, which reserves $30 on the card without moving it; a later **capture** collects the money. Provider A accepts the authorization, but its reply is lost. The checkout service has to find out what happened before it can fulfill or compensate the booking.

| Event | What the checkout service can establish |
|---|---|
| It commits operation `auth-7` as pending. | The provider account, key, and request can be recovered if the handler dies. |
| It sends the request. Provider A accepts, then the reply is lost. | The service still knows only that `auth-7` is pending. |
| A worker or verified webhook obtains the result for `auth-7`. | Matching evidence can complete the local authorization once. |

[Idempotency Tokens](04-idempotency-tokens.md) puts a local effect and its replay record in one transaction. Here the effect happens in the provider's system, which your transaction can't include, so recovery depends on an identity the provider also records and on evidence of what the provider did.

## 1. Define the operation before making the call

One payment carries three identifiers, each scoped to a different system:

| Identifier | Example | Chosen by | Unique within |
|---|---|---|---|
| Client key | `checkout-h7` | The client, sent as `Idempotency-Key` | The authenticated principal and operation type, as in Idempotency Tokens |
| Operation ID | a UUID | The checkout service | The checkout service's database |
| Provider key | `auth-7` | The checkout service, sent to the provider as its idempotency key | Provider A's account `merchant-9` |

The provider key is separate from the client key because one checkout leads to several provider operations (authorize, then capture or void), each needing its own provider key, and because provider keys share one namespace per merchant account across all your customers.

Before calling the provider, persist the client key, the operation ID, the provider key, the validated request (or a durable reference to it), and its fingerprint. A recovery worker that takes over after the handler dies must resend exactly the same request with the same provider key, and a hash alone can't rebuild the request. Every retry uses the same provider, account, payload, and key. Capture, void, and refund each get their own operation and provider key:

| User action | Business reference | Provider operation |
|---|---|---|
| Check out | Booking for hold `h7` | Authorize with `auth-7` |
| Collect the authorized funds | Same booking | Capture with `capture-7` |
| Release an uncaptured authorization | Same booking and authorization | Void with `void-7` |
| Return funds after cancellation | Same booking and captured payment | Refund with `refund-7` |

The table below models authorization. The other actions can use the same state pattern with their own operation type and terminal outcomes.

```sql
CREATE TABLE payment_operations (
    principal_id TEXT NOT NULL,
    client_key TEXT NOT NULL,
    operation_id UUID NOT NULL UNIQUE,
    request_hash BYTEA NOT NULL,
    request_payload JSONB NOT NULL,
    provider TEXT NOT NULL,
    provider_account TEXT NOT NULL,
    provider_key TEXT NOT NULL,
    UNIQUE (provider, provider_account, provider_key),
    state TEXT NOT NULL CHECK (state IN ('pending', 'succeeded', 'declined')),
    provider_auth_id TEXT,
    response_status INT,
    response_body JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    replay_deadline TIMESTAMPTZ NOT NULL,
    escalated_at TIMESTAMPTZ,
    PRIMARY KEY (principal_id, client_key)
);

CREATE INDEX payment_operations_recovery_idx
    ON payment_operations (next_attempt_at)
    WHERE state = 'pending' AND escalated_at IS NULL;
```

This table is specific to authorizations. The authenticated service derives `principal_id`; it does not trust an arbitrary principal supplied in the body. Store a payment-method reference in the payload, not raw card credentials. Apply the application's access and retention policy to the stored request.

`pending` means the final outcome is unresolved locally. It includes a call not yet started, a call still executing, and a call whose response was lost. Elapsed time alone cannot distinguish those cases.

With this record in place, the next section splits the work into short database transactions around the network call.

## 2. Claim, call, and record

In Idempotency Tokens, the claim, the business write, and the stored response committed together. That doesn't work here. If the handler opened a transaction, inserted the claim, called the provider, and committed afterwards, two things go wrong. The transaction would hold its row lock and its snapshot for the length of the provider call, which can be seconds, and [Transaction Isolation and MVCC](01-transaction-isolation-and-mvcc.md) showed what a long-held snapshot does to cleanup. Worse, if the process crashed after the provider authorized the card, the transaction would roll back and erase the only record that a call was ever made. So the protocol uses two short transactions with the call between them.

![Claim and commit, call the provider with a stable key, then record a confirmed outcome](assets/idempotency-for-external-effects/01-three-phase-protocol.svg)

First insert the operation as `pending` and commit. Use `INSERT … ON CONFLICT DO NOTHING` against the scoped primary key. At PostgreSQL Read Committed, two concurrent inserts of the same unique key cannot both succeed: the second waits for the first transaction's outcome. If the first aborts, the second can insert; if it commits, the second reads the existing operation in a subsequent statement. Bound the wait and preserve the key when returning a retryable response. See [PostgreSQL INSERT](https://www.postgresql.org/docs/18/sql-insert.html).

A duplicate compares the stored fingerprint before using any stored response. A mismatch is a rejected request, not a new attempt. A matching `pending` operation returns an operation-status URL or an in-progress response. A matching terminal operation replays its recorded result.

Only a handler that knows its own insert committed sends the request. A handler whose commit reply was lost reads the scoped key again:

- **No row.** Its insert didn't commit. It retries the same insert.
- **A row with a different fingerprint.** Another request claimed the key with different input. It rejects the request.
- **A matching pending row.** The row may be its own or another attempt's with the same input, and it can't tell which. If it sent now, it might send while another handler is also sending. It returns pending and leaves the send to the recovery worker in section 4.

Classify the provider outcome:

| Outcome | Evidence | Local action |
|---|---|---|
| Confirmed success | Provider returns or authoritatively reports a successful authorization | Atomically record the authorization and successful response |
| Confirmed decline | Provider reports a terminal decline for this operation | Record the declined response |
| Unknown | Timeout, connection loss, indeterminate server error, or incomplete lookup | Leave `pending`; schedule recovery with the same provider key |

The following is protocol pseudocode. Provider-specific error classification and recovery belong in an adapter whose contract you verify.

```text
validate and authenticate the request
claim_or_load(principal, client_key, fingerprint, durable_payload)
if claim commit outcome is unknown:
    resolve with an authoritative lookup of the same scoped key
    if no row is visible: return retry with the same key
if fingerprint differs: reject
if terminal: replay
if existing pending claim or ownership is uncertain: return in-progress status

if the provider adapter cannot dispatch inside the safe replay window (section 4):
    leave pending for reconciliation and return status
result = provider.authorize(stored_payload, stored_provider_key)
if result is confirmed success or confirmed terminal decline:
    finalize_under_row_lock(operation_id, result)
else:
    leave pending and return in-progress status
```

A timeout leaves the result pending. For example, [Stripe's error guidance](https://docs.stripe.com/error-low-level) treats transport failures and some server errors as uncertain outcomes. Check the actual provider's API version, concurrent-request behavior, and deduplication retention window.

The local claim prevents simultaneous initial owners. Provider idempotency solves a different problem: after a crash, a recovery worker may need to repeat an external request whose outcome it cannot establish.

## 3. Finalize once in your database

The request handler, recovery worker, and webhook handler can all learn the same result. They use one finalization path. Verify the webhook’s source and match its provider, account, and operation. Check the amount and currency before recording the result. Two deliveries of one event use the same event ID. Delivery order can differ from the order in which the provider changed state, so apply an allowed transition or fetch the authoritative state. [Stripe webhooks](https://docs.stripe.com/webhooks).

Suppose a worker and webhook both obtain matching evidence that `auth-7` succeeded.

| Actor | What it sees under the row lock | Action |
|---|---|---|
| Worker gets the lock first. | Pending. | Write the authorization and completed result together. Commit. |
| Webhook waits, then gets the lock. | Succeeded with the same authorization ID. | Return the stored result. No second business row is written. |

Both use the same database transaction below.

```text
BEGIN
SELECT operation FOR UPDATE by operation_id
if terminal:
    verify the observed provider result agrees with the stored result
    return the stored response; alert on contradiction
if confirmed success:
    insert the authorization business row
    enforce UNIQUE(operation_id) and the provider authorization identity
    update operation to succeeded with provider ID and cached response
    record an outbox event if another service needs the outcome
if confirmed terminal decline:
    update operation to declined with cached response
COMMIT
```

The business write and terminal operation state share the transaction. A competing finalizer waits, then sees the terminal result and performs no second business write. A conflicting observation needs investigation; silently overwriting the earlier result would make the response depend on which worker finished last.

If this commit's response is lost, read the operation again. Either the complete local change committed, or none of it did, so the only unknown is which. Retry finalization using the same operation ID and confirmed provider result.

Once finalization is safe to repeat, recovery can use it without racing the original handler.

## 4. Recover unresolved operations

A worker scans due `pending` operations. A bounded queue or worker claim limits duplicate recovery calls. Stable provider identity and the atomic finalizer still protect repeated attempts.

For each operation:

1. Consult the provider's supported status API, verified webhook events, or reconciliation feed. Do not assume every provider offers lookup by idempotency key.
2. Finalize only a confirmed successful or terminally declined outcome.
3. If the outcome is unknown and the provider permits replay, use the original payload and key within the provider's confirmed retry contract. Check how it handles simultaneous attempts. An in-progress conflict remains pending unless the provider explicitly makes it terminal.
4. If the outcome remains unknown beyond that window, stop automatic resubmission. Retain the unresolved operation and escalate for reconciliation. A fresh key can create a second authorization.

An empty lookup can mean the first call is still in transit, is processing, or is absent from a lagging lookup view. Record a decline only when evidence is terminal under the provider contract.

### Last safe replay

A provider remembers an idempotency key only for a limited time. Once it forgets `auth-7`, a resend with that key looks like a new request and creates a second authorization. So replay has a deadline.

Suppose the earliest possible send for `auth-7` is Monday at 10:00. Assume provider A guarantees at least 24 hours of deduplication and the dispatch path can bound the time from its eligibility check to provider acceptance, including clock error, by five minutes. Set the last dispatch strictly before Tuesday at 09:55. The same provider adapter checks the window at the point of dispatch for every caller, including the original handler before its first send. A job queued at 09:54 can wake up too late. An original handler can pause before sending while a recovery worker sends first, so the original handler's eventual send must pass the same check.

A local request timeout alone does not prove the provider cannot accept a delayed packet. Without a defensible delay bound or a provider-enforced request expiry, avoid automatic replay when you cannot establish arrival within the safe window. Stop sending, keep `auth-7` pending, and continue looking for evidence. After replay stops, a matching webhook can still resolve the operation.

Consider this schedule:

```text
handler:  claim commits -> provider request is delayed -----------------> succeeds
worker:                  lookup finds no result -> keep pending
handler:                                                      response is lost
worker:  later same-key replay or authoritative status -> success -> finalize
```

If the worker had marked the operation declined at the first lookup, the database would disagree with the provider. Keeping it unresolved preserves the possibility of correct recovery.

## 5. Downstream identity and retention

![A stable operation identity mapped to a provider key prevents repeated external effects](assets/idempotency-for-external-effects/02-key-chain.svg)

Pass a stable identity to every dependency that performs a retryable effect. Different effects need separate identities: authorizing an order and refunding it must not deduplicate each other. If two services share a provider account, their provider-key namespaces must not collide.

| Deadline | What crosses it |
|---|---|
| Client replay window | Our API can replay the original response or report status while it retains the mapping. |
| Provider replay cutoff | Recovery stops resending `auth-7` before the provider can treat it as a fresh request. |
| Reconciliation retention | The operation and evidence remain available until an unresolved effect can be settled. |

The provider cutoff follows the guarantees for the applicable API version, operation, and account. The local row can remain pending after either of the two replay windows closes.

Provider A may have authorized `auth-7` under account `merchant-9`. Provider B does not share that deduplication record. Sending the same key to B can start another authorization. Wait for evidence from A when a duplicate is unacceptable. For a low-stakes effect such as an SMS notification, the product may instead accept a possible duplicate and fail over to another provider. Name that choice and record which provider attempts were made.

If the provider has no idempotency or authoritative resolution mechanism, a distributed lock can serialize callers but cannot close the crash window between the external effect and the local record. A caller can die after success, leaving the next owner with the same uncertainty. Choose an explicit business policy: hold the operation for manual reconciliation, accept duplicate risk, or accept missed-effect risk. A lease alone does not provide exactly-once effects.

For an interview, name the boundary precisely: one authorization per durable operation ID, conditional on the provider honoring its deduplication contract and recovery staying within that contract.

> [!IMPORTANT]
> Commit the intent as `pending` before the call, send the same provider key on every retry, treat an unknown result as pending, and finalize once under a row lock.

## 6. Incidents

### An authorization exists at the provider but the API reports failure

Signal: reconciliation finds an authorization for an operation recorded locally as declined.

<details><summary>Cause and fix</summary>A timeout or empty lookup was treated as a terminal decline. Keep uncertain results pending and resolve them through the provider contract (sections 2 and 4). Repair the local record from authoritative evidence; do not issue a second authorization.</details>

### Pending operations accumulate

Signal: oldest pending age and pending count increase while normal traffic continues.

<details><summary>Cause and fix</summary>The provider is unavailable, the recovery worker is stalled, or observations remain uncertain. Track these separately. Restore recovery, preserve stable keys, and escalate unresolved operations before their provider replay window closes (section 4).</details>

### One authorization creates two local business rows

Signal: multiple business records refer to one operation or provider authorization.

<details><summary>Cause and fix</summary>Handler, webhook, and recovery paths used different finalizers or lacked uniqueness constraints. Use one row-locked finalization transaction and business-level uniqueness (section 3).</details>

## 7. Limits and operational choices

Local atomicity does not extend to the provider. Correctness requires evidence about that external effect and the provider's documented replay behavior. A provider outage can leave operations pending while your service remains healthy.

Track pending age, recovery attempts, contradictions, and operations nearing the replay deadline. Alert thresholds must leave time for reconciliation. Preserve unresolved rows during cleanup; deleting them discards the identity needed to avoid a duplicate.

Suppose checkout has already canceled and released hold `h7` under its recovery policy. Then provider A confirms the payment state.

| Confirmed result | Recovery for the canceled booking |
|---|---|
| An authorization exists and no capture occurred. | If the policy requires it, void the authorization through durable operation `void-7`. |
| A capture occurred. | If money is due back, issue a refund through durable operation `refund-7`. |
| The result is still uncertain. | Preserve the original operation and seek evidence. Do not infer which compensation to send. |

A late payment result resolves the payment operation. It cannot reclaim a released seat. The booking service checks the current hold and booking authority separately. [Reservation design](../10-problems/07-scarce-resource-reservation.md).

When the replay window closes with no outcome, move the operation to an exception queue while preserving the provider account, key, payload reference, and any observations. The payment team can inspect settlement and provider records. If it later confirms success, the same finalizer records it. The booking team decides fulfillment or compensation from the booking's current state.

## 8. Interview application

For checkout, begin with one locally atomic order and payment-operation record. Keep network calls outside the database transaction. Explain the provider contract before promising one external effect, then walk a timeout and a crash after success.

| Question | Working answer | Additional design reasoning |
|---|---|---|
| Two requests use the same key concurrently? | A scoped unique constraint gives one initial owner | The loser waits or returns in-progress; recovery still needs downstream idempotency |
| The provider times out? | Preserve pending and the same provider key | Distinguish unknown outcome from confirmed decline; bound replay by retention |
| A webhook races recovery? | Both use the same atomic finalizer | Verify the evidence, lock the operation, enforce business uniqueness, and alert on a contradiction |
| The provider has no deduplication? | Reconcile uncertain outcomes before retrying | State the business loss policy; a distributed lock does not close the crash window |

Try this aloud. Provider A authorizes `auth-7`, the handler dies, and the worker wakes after the dispatch cutoff. Show what the checkout API reports, where the worker looks for evidence, and who decides whether to request `void-7` if hold h7 has been released.

For an existing service, migrate by creating operation IDs before enabling automatic recovery. Route handlers and webhooks through the same finalizer, reconcile existing ambiguous payments, then enable retries within verified provider limits. Estimate storage from operation rate × retention, and staff the exception queue from unresolved rate × manual handling time. The payments team owns provider interpretation; the order team owns customer-visible pending states and fulfillment policy.

## 9. Quick Reference

| Situation | Rule |
|---|---|
| Initial request | Persist scoped identity and replayable request before the provider call |
| Duplicate claim | Compare fingerprint; replay terminal or report pending |
| Transport error | Unknown outcome; retain identity and recover |
| Successful observation | Finalize business write and cached response in one transaction |
| Empty lookup | Pending unless the provider proves a terminal negative outcome |
| Replay window expired | Move to reconciliation. Preserve the unresolved operation and accept later authoritative evidence. |
| Provider failover after a timeout | Verify the old provider’s outcome before submitting to another provider when duplicates are unacceptable |
| Compensation | Separate durable operation with its own identity |

## 10. Related Notes and Sources

![The boundary each consistency note covers](assets/consistency-series/series-map.svg)

- [Idempotency Tokens](04-idempotency-tokens.md): atomic local effects, fingerprints, and cleanup.
- [Distributed transactions](03-distributed-transactions.md) for sagas and compensation across services.
- [Reservation design](../10-problems/07-scarce-resource-reservation.md) for fulfillment after payment.
- [Payments and ledgers](../10-problems/14-payments-and-ledgers.md) for posting, settlement, and repair.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): stale-owner protection and its limits.
- [PostgreSQL INSERT](https://www.postgresql.org/docs/18/sql-insert.html): unique-conflict waiting and claim behavior.
- [Stripe error handling](https://docs.stripe.com/error-low-level): examples of indeterminate outcomes and version-specific replay contracts. The provider adapter above is an illustrative contract, not a Stripe SDK implementation.
