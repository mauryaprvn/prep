# Idempotency Across External Effects

Your service asks a payment provider to authorize $30. The provider succeeds, but the response is lost. Your database has no authorization ID. Retrying with a new provider key can authorize another $30; recording a decline can conceal a successful authorization.

A local transaction cannot commit the provider's effect together with your rows. You need a durable operation identity, an explicit unresolved state, and a recovery path that preserves the same identity.

Read [Idempotency Tokens](04-idempotency-tokens.md) first. It teaches the simpler case where the effect and deduplication record share one database transaction.

## 1. Define the operation before making the call

Scope the client key by authenticated principal and operation type. Two tenants choosing `checkout-1` must not share a response. Persist the validated request or a durable reference to it, its fingerprint, and a stable provider key before calling the provider. A hash alone cannot reconstruct a request after the handler dies.

For one authorization, use a durable `operation_id` as the provider key. Store its mapping to the scoped client key. A capture and a refund are different operations and need different provider keys. The string need not be identical at every layer; the mapping must remain stable across retries of the same effect.

```sql
CREATE TABLE payment_operations (
    principal_id TEXT NOT NULL,
    client_key TEXT NOT NULL,
    operation_id UUID NOT NULL UNIQUE,
    request_hash BYTEA NOT NULL,
    request_payload JSONB NOT NULL,
    provider_key TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL CHECK (state IN ('pending', 'succeeded', 'declined')),
    provider_auth_id TEXT,
    response_status INT,
    response_body JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    PRIMARY KEY (principal_id, client_key)
);
```

This table is specific to authorizations. The authenticated service derives `principal_id`; it does not trust an arbitrary principal supplied in the body. Store a payment-method reference in the payload, not raw card credentials. Apply the application's access and retention policy to the stored request.

`pending` means the final outcome is unresolved locally. It includes a call not yet started, a call still executing, and a call whose response was lost. Elapsed time alone cannot distinguish those cases.

With this record in place, you can separate the short database transactions from the network call.

## 2. Claim, call, and record

![Claim and commit, call the provider with a stable key, then record a confirmed outcome](assets/idempotency-for-external-effects/01-three-phase-protocol.svg)

First insert the operation as `pending` and commit. Use `INSERT … ON CONFLICT DO NOTHING` against the scoped primary key. At PostgreSQL Read Committed, two concurrent inserts of the same unique key cannot both succeed: the second waits for the first transaction's outcome. If the first aborts, the second can insert; if it commits, the second reads the existing operation in a subsequent statement. Bound the wait and preserve the key when returning a retryable response. See [PostgreSQL INSERT](https://www.postgresql.org/docs/18/sql-insert.html).

A duplicate compares the stored fingerprint before using any stored response. A mismatch is a rejected request, not a new attempt. A matching `pending` operation returns an operation-status URL or an in-progress response. A matching terminal operation replays its recorded result.

Only after the claim is durably established does the owner call the provider. If the claim's commit returns a connection error, resolve it by reading or retrying the same scoped claim; do not assume rollback and start a new operation.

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
if fingerprint differs: reject
if terminal: replay
if an existing pending claim: return in-progress status

result = provider.authorize(stored_payload, stored_provider_key)
if result is confirmed success or confirmed terminal decline:
    finalize_under_row_lock(operation_id, result)
else:
    leave pending and return in-progress status
```

A timeout is not a decline. For example, [Stripe's error guidance](https://docs.stripe.com/error-low-level) treats transport failures and some server errors as uncertain outcomes. Check the actual provider's API version, concurrent-request behavior, and deduplication retention window.

The local claim prevents simultaneous initial owners. Provider idempotency solves a different problem: after a crash, a recovery worker may need to repeat an external request whose outcome it cannot establish.

## 3. Finalize once in your database

The request handler, recovery worker, and webhook handler can all learn the same result. They must use one finalization path. Lock the operation row before changing either the business record or the cached response.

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
if confirmed terminal decline:
    update operation to declined with cached response
COMMIT
```

The business write and terminal operation state share the transaction. A competing finalizer waits, then sees the terminal result and performs no second business write. A conflicting observation needs investigation; silently overwriting the earlier result would make the response depend on which worker finished last.

If this commit's response is lost, read the operation again. Either the complete local change committed, or it did not. Retry finalization using the same operation ID and confirmed provider result. The uncertainty is about your observation of commit, not partial database atomicity.

Once finalization is safe to repeat, recovery can use it without racing the original handler.

## 4. Recover unresolved operations

A background worker scans old `pending` operations. Their age determines when to investigate, not what the provider did. Use a bounded work queue or worker claims to control duplicate recovery traffic; correctness still depends on the stable provider identity and atomic finalizer.

For each operation:

1. Consult the provider's supported status API, verified webhook events, or reconciliation feed. Do not assume every provider offers lookup by idempotency key.
2. Finalize only a confirmed successful or terminally declined outcome.
3. If the outcome is unknown and the provider permits replay, repeat the original payload with the stored provider key inside its guaranteed retention window. The provider must collapse concurrent replays of the same operation or return an in-progress result you can handle.
4. If the outcome remains unknown beyond that window, stop automatic resubmission. Retain the unresolved operation and escalate for reconciliation. A fresh key can create a second authorization.

A lookup returning no result does not automatically prove failure. The original request may still be in transit, processing, or absent from a lagging lookup index. Only the provider's documented contract can establish a terminal negative result. A worker must not cache a failure merely because a 30-second timer expired.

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

A local deduplication lifetime cannot extend the provider's guarantee. Retain enough operation history to detect a late client retry, but stop replaying an uncertain external request when the provider might treat its old key as new. API v1 and v2, even from one vendor, can have different retention and replay contracts.

If the provider has no idempotency or authoritative resolution mechanism, a distributed lock can serialize callers but cannot close the crash window between the external effect and the local record. A caller can die after success, leaving the next owner with the same uncertainty. Choose an explicit business policy: hold the operation for manual reconciliation, accept duplicate risk, or accept missed-effect risk. A lease alone does not provide exactly-once effects.

For an interview, name the boundary precisely: one authorization per durable operation ID, conditional on the provider honoring its deduplication contract and recovery staying within that contract.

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

A refund is a separate business decision, not an automatic response to a lost authorization result. First establish what happened. Then create any compensation as its own durable, idempotent operation.

## 8. Interview application

For checkout, begin with one locally atomic order and payment-operation record. Keep network calls outside the database transaction. Explain the provider contract before promising one external effect, then walk a timeout and a crash after success.

| Question | Working answer | Additional design reasoning |
|---|---|---|
| Two requests use the same key concurrently? | A scoped unique constraint gives one initial owner | The loser waits or returns in-progress; recovery still needs downstream idempotency |
| The provider times out? | Preserve pending and the same provider key | Distinguish unknown outcome from confirmed decline; bound replay by retention |
| A webhook races recovery? | Both use the same atomic finalizer | Lock the operation, enforce business uniqueness, and alert on contradictory evidence |
| The provider has no deduplication? | Reconcile uncertain outcomes before retrying | State the business loss policy; a distributed lock does not close the crash window |

Try this aloud: the provider authorizes, your handler dies, and recovery begins after the provider's replay window expired. Identify the source of truth, explain why a new key is unsafe, and propose the operational path to a resolved order. A complete answer includes the pending state, evidence needed, and who owns reconciliation.

For an existing service, migrate by creating operation IDs before enabling automatic recovery. Route handlers and webhooks through the same finalizer, reconcile existing ambiguous payments, then enable retries within verified provider limits. Estimate storage from operation rate × retention, and staff the exception queue from unresolved rate × manual handling time. The payments team owns provider interpretation; the order team owns customer-visible pending states and fulfillment policy.

## 9. Quick Reference

| Situation | Rule |
|---|---|
| Initial request | Persist scoped identity and replayable request before the provider call |
| Duplicate claim | Compare fingerprint; replay terminal or report pending |
| Transport error | Unknown outcome; retain identity and recover |
| Successful observation | Finalize business write and cached response in one transaction |
| Empty lookup | Pending unless the provider proves a terminal negative outcome |
| Replay window expired | Stop automatic resubmission and reconcile |
| Compensation | Separate durable operation with its own identity |

## 10. Related Notes and Sources

- [Idempotency Tokens](04-idempotency-tokens.md): atomic local effects, fingerprints, and cleanup.
- [Distributed Transactions](03-distributed-transactions.md): sagas and compensation across services.
- [Consensus, Leases, and Fencing](05-consensus-leases-and-fencing.md): stale-owner protection and its limits.
- [PostgreSQL INSERT](https://www.postgresql.org/docs/18/sql-insert.html): unique-conflict waiting and claim behavior.
- [Stripe error handling](https://docs.stripe.com/error-low-level): examples of indeterminate outcomes and version-specific replay contracts. The provider adapter above is an illustrative contract, not a Stripe SDK implementation.
