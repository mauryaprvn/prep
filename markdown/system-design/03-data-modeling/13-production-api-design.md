# Production API Design

A merchant's order has shipped. The partner that tracks fulfillment commits the webhook to its inbox, then loses the connection before its acknowledgment reaches the sender. The sender owes another delivery attempt. The partner already owes its own processing. Follow both sides of that failure, starting with how the merchant created the order.

[REST API Design](12-rest-api-design.md) established resource identity, conditional edits, and operation monitors. This chapter follows those contracts through the retries, permission changes, and version changes a deployed client can encounter.

## 1. Establish the order and its scope

The Orders API assigns `ord_42` when account `acct_a` submits `POST /v1/orders`. The order remains addressable at `/v1/orders/ord_42` if fulfillment moves to another worker or store. If a cancellation needs independently tracked stock release or refund progress, expose it as its own resource. An action can be enough when the caller requests a transition and needs no separate record.

| Actor | Allowed in this example |
|---|---|
| Account A's released SDK | Create, read, and edit A's orders and submit and cancel A's exports. |
| Account A's support viewer | Read an authorized order until the viewer's grant is revoked. |
| Account B's SDK | Operate on B's own resources. A direct request for A's order, monitor, result or subscription replay returns concealed `404`. A create using the same key text under B has a separate key scope. |
| `sub_a` | Receive signed order events scoped to account A. Subscription management and manual replay require a separate permission. |

Authenticate the caller, then derive the authorized account and check the requested action and resource. An order ID, operation ID, link or cursor supplies a lookup value. Authorization is evaluated separately at each use. [HTTP resource concealment](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.4)

## 2. Recover a committed create

The SDK assigns an idempotency key before the first call. In this API the unique scope is `(account, stable caller identity, API version, operation, key)`. A refreshed credential can identify the same caller. Persist the key and request before sending, so the client can recover from a restart as well as a timeout.

```http
POST /v1/orders HTTP/1.1
Host: orders.example.com
Authorization: Bearer <account-a-token>
Idempotency-Key: purchase_73
Content-Type: application/json
Content-Length: 48

{"sku":"TRAIL-1","quantity":1,"shipTo":"addr_7"}
```

After authentication and input validation, claim the key under a uniqueness constraint. In one transaction, commit the order, the key record with a fingerprint of the effective request, and the saved response. The fingerprint includes the shipping address and any other fields that affect the operation. Compare semantic fields after applying documented defaults, so JSON member order alone cannot change the intent. If the transaction rolls back, the key claim and order roll back together.

```http
HTTP/1.1 201 Created
Location: /v1/orders/ord_42
Content-Type: application/json
Cache-Control: no-store
Content-Length: 33

{"id":"ord_42","state":"PENDING"}
```

| What happens | What an authorized caller sees |
|---|---|
| The first request commits and the response is lost | The same key and request return the saved `201`, `Location`, and creation body. One order exists. A GET at that location can show a later state. |
| A duplicate arrives before the first transaction resolves | The server waits briefly for the key claim. If its lock wait budget expires, return `409 request_in_progress`. The client can retry that key within its budget. |
| A committed key is reused with `shipTo: addr_8` | Return `409 idempotency_key_conflict`. The original order and response stay intact. |
| The caller loses permission before retrying | Deny the replay without returning the order ID or stored body. |

Keep the key record for 24 hours after commit, including if the order is canceled meanwhile. After expiration the same key can be treated as a new request. A client with an unresolved purchase then reconciles through a saved order ID or support records and reports the ambiguity if it cannot confirm the outcome. A new key represents an intentional new purchase. This service defines its own replay behavior. [HTTP 201](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.2) · [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests)

## 3. Edit an order with a current validator

The first GET for `ord_42` shows a `PENDING` order with `ETag: "o42-v1"`. An authorized edit by Account A's client uses `application/merge-patch+json`. Omitting `customerNote` leaves it unchanged, `null` removes it, and an empty string stores an empty note. For this API, shipping address and note edits are allowed only while the order is pending.

```http
PATCH /v1/orders/ord_42 HTTP/1.1
Host: orders.example.com
Authorization: Bearer <account-a-token>
If-Match: "o42-v1"
Content-Type: application/merge-patch+json
Content-Length: 19

{"customerNote":""}
```

Authorize the edit and enforce the allowed state transition and `If-Match` at the guarded write. If two clients use `"o42-v1"`, the first successful write changes the representation to `"o42-v2"`. The second sees `412 stale_version`. If fulfillment then ships the order, the GET's `"o42-v3"` is current but an edit with that tag still gets `409 order_already_shipped`. Missing a required `If-Match` yields `428 precondition_required`. A failed check leaves the resource unchanged. [HTTP If-Match](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.1) · [RFC 6585](https://www.rfc-editor.org/rfc/rfc6585.html#section-3) · [JSON Merge Patch](https://www.rfc-editor.org/rfc/rfc7396.html)

If the winning edit's response is lost, repeating its previous validator can now return `412`. Read the current order, then decide whether the desired value is already present or a new guarded edit is needed. Evidence that a specific edit committed needs a separate operation identity or audit contract.

## 4. Revalidate without disclosing access

GET by ID is commit-visible for the caller who follows a successful create's `Location`. The search-backed list may lag by up to five seconds and returns `503` if it cannot establish that bound. The two reads can briefly disagree while serving their contracts.

The support viewer caches `ord_42`'s authorized JSON and validator. This API uses `Cache-Control: private, no-cache`, allowing a private cache to store the response subject to successful revalidation before reuse. The caller requests the same representation.

```http
GET /v1/orders/ord_42 HTTP/1.1
Host: orders.example.com
Authorization: Bearer <account-a-viewer-token>
If-None-Match: "o42-v2"
```

| State before the request | Response |
|---|---|
| The viewer is authorized and the selected representation still has that tag | `304` with the current validator and applicable cache metadata. The client can reuse the matching body it stored. |
| The viewer is authorized and shipping has changed the representation | `200` with current JSON and `"o42-v3"`. |
| The viewer's grant was revoked | Concealed `404`, with `Cache-Control: no-store` and no order body or validator. The client stops displaying the cached order. |

Evaluate access before validating the selected representation. A `304` can disclose that something exists if returned to an unauthorized caller. Scope private client storage to the account and representation. If variants differ, use validators consistent with those representations. Use `no-store` when the storage policy requires it. [HTTP 304](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.5) · [HTTP cache control](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2)

In the live list, `ord_42` and `ord_41` share a creation time. With `(createdAt DESC, orderId DESC)` and page size one, a page ending at `ord_42` can continue to `ord_41`. A newer `ord_43` inserted above the boundary belongs on a fresh first page. The 15-minute cursor binds the account, caller scope, version, filters, and order. Reject an expired or incompatible cursor with a distinct `400` code and recheck access before returning any rows. A page may carry a continuation even after filtering removes every visible item. The client follows tokens until one is omitted. [REST API pagination](12-rest-api-design.md#pagination-design)

## 5. Bound retries and use a monitor for an export

### Retrying a timed-out purchase

The SDK owns retries for the wire request. It budgets eight seconds overall and at most three attempts, each capped at 1.5 seconds and at the remaining time. Proxies forward attempts without adding retries. The SDK backs off with random jitter and respects `Retry-After` as a minimum. `Retry-After` can be delay-seconds or an HTTP date. This service emits delay-seconds. If the earliest allowed retry falls outside the deadline, stop automatic attempts and retain the unresolved purchase key. [HTTP Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)

| Time since start | Observation | Choice |
|---:|---|---|
| 0.0 s | Send create with `purchase_73`. The order commits at 0.4 s. | Keep the key and original request. |
| 1.5 s | No response. The timeout leaves the outcome unknown. | Wait a jittered 0.4 s before trying the same request. |
| 2.0 s | The second attempt, sent at 1.9 s, gets `429` and `Retry-After: 2`. | Try at 4.2 s after the minimum wait plus this run's jitter. A seven-second minimum here would end automatic attempts. |
| 4.2 s | The third attempt reaches the create path. | The committed key recovers `201` and `/v1/orders/ord_42`. |

A `429` describes a request limit, such as account A's admission quota. That limit can reject A's replay before it reaches deduplication while account B proceeds. A `503` describes temporary service unavailability, such as a shared dependency outage. A refusal of one attempt cannot settle a previous timeout. For a mutation without a repeatability guarantee, reconcile the ambiguous result before applying the intent again. If three SDK attempts each trigger three gateway attempts, the backend can see nine. [HTTP 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4) · [HTTP 503](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.6.4)

### Accepting, polling and canceling an export

`POST /v1/order-exports` accepts an authorized reporting window and idempotency key. In one transaction it records a job, its monitor, and durable work. In this API, `Location` in a `202` identifies the monitor. An authorized retry while work is pending returns `202` with the same URI. After completion it returns `200` with the terminal monitor. Keep the key through execution and for 24 hours after terminal state. [HTTP 202](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.3)

```http
HTTP/1.1 202 Accepted
Location: /v1/operations/op_42
Retry-After: 2
Cache-Control: no-store
Content-Length: 0
```

Poll that URI within a separate, bounded observation budget. A GET returns `200` with the current state. Wait at least any advertised `Retry-After`. When that budget ends, retain the monitor URI for later use. On success, fetch the authorized `/v1/operations/op_42/result`. On failure, read its stable, sanitized problem code. The worker reads one consistent snapshot per attempted export. A failed attempt discards the staged file. `asOf` labels the source snapshot used for the published file, which can be later than admission.

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store
Content-Length: 103

{"id":"op_42","state":"SUCCEEDED","asOf":"2026-05-16T10:00:04Z","result":"/v1/operations/op_42/result"}
```

| Race or retention case | What the client sees |
|---|---|
| `POST /v1/operations/op_42/actions/cancel` wins before result publication | `202` and `CANCEL_REQUESTED`. A guarded transition prevents the worker publishing it. After staging is safely discarded, polling reports `CANCELED` without a result link. |
| Successful publication wins first | Cancellation returns `409 operation_already_terminal`. Polling reports `SUCCEEDED` with the result link. |
| A caller keeps a result link but loses permission | Result GET returns concealed `404`, like a forbidden monitor. Each download checks current access to the report's scope. |
| Download retention ends | Result GET returns `410` to an authorized caller while the monitor exists. The result expires 24 hours after success. The monitor expires seven days after terminal state and then returns `404`. |

A repeated cancel while the monitor says `CANCEL_REQUESTED` returns `202`; a repeat after `CANCELED` returns the terminal monitor with `200`. Guard cancellation and publication against the same operation version. Keep incomplete files private and publish the file reference only in the commit that sets `SUCCEEDED`. This export has one publication point that can be withheld. A workflow with irreversible effects before its final commit needs its own cancellation contract. [Event Router operation monitors](12-rest-api-design.md#operations)

## 6. Deliver a webhook and apply it durably

When `ord_42` ships, the sender commits order version 3 and an outbox event in one database transaction. An **outbox** stores work that can be sent after the commit. The worker picks up `evt_7` from the outbox and posts this snapshot to `sub_a`.

```json
{
  "id": "evt_7",
  "type": "order.shipped",
  "accountId": "acct_a",
  "orderId": "ord_42",
  "orderVersion": 3,
  "data": {"state": "SHIPPED", "totalMinor": 2000, "currencyCode": "USD"}
}
```

This example signs `Webhook-Timestamp + '.' + raw request body` with HMAC-SHA-256 and a secret configured for the subscription. `Webhook-Timestamp` is ASCII decimal Unix seconds, and `Webhook-Signature` is the digest in hexadecimal. The receiver finds the configured secret using `Webhook-Key-Id` for that subscription, verifies the signature over the original bytes with a constant-time comparison, and checks that the timestamp falls within five minutes of its clock. It then verifies that the account and event type are allowed for that subscription. Reject invalid deliveries before acknowledging or recording them as work. Other providers define their own signed inputs, encodings and timestamp rules. During key rotation, allow both configured keys for a bounded overlap and retire the old key after that period. [Stripe webhook signatures and retries](https://docs.stripe.com/webhooks) · [Slack request verification](https://docs.slack.dev/authentication/verifying-requests-from-slack/)

The receiver uses an **inbox**, a durable table for accepted events. In this service the unique key is `(provider, subscription, eventId)`. Record the event and its processing status before returning `204`. On a matching duplicate, the receiver may acknowledge the previous durable record. A different signed payload with the same event identity violates this example's immutable-payload contract. Reject it, record the mismatch, and investigate the sender.

| Step | Sender state | Receiver state |
|---|---|---|
| Order ships | The committed change and `evt_7` survive together. | No inbox row yet. |
| First delivery | The worker sends the saved event. The response is lost. | Signature and scope pass. One inbox row is committed as pending. |
| Two receiver workers see pending work | The event can still be redelivered. | One transaction locks the inbox row, updates the partner's local order state and marks the event applied. The other worker observes that state and skips it. |
| Retry reaches the receiver six minutes later | The worker signs at the time of this attempt. The event ID and event body stay the same. | The valid retry matches the existing inbox row. Return `204` without another business change. |
| A delayed `evt_6` arrives | This separate event carries an earlier order version. | Record its valid delivery. The version guard keeps the order projection at version 3. Mark the older event processed after the guarded no-op. |

A crash before the local apply transaction commits leaves the inbox pending and lets another worker try. A crash after commit leaves both the effect and processed marker visible. For an external action, such as purchasing a shipping label, the local transaction can record a durable intent, while a separate worker uses a stable downstream idempotency key or reconciles the external outcome before repeating it. [The transactional outbox and relay](../08-async/03-derived-data-failure-modes.md#beat-2-the-outbox-publisher-that-still-fails) · [Idempotency Across External Effects](../06-consistency/06-idempotency-for-external-effects.md)

A **snapshot** contains every field the partner replaces for that order. The partner can keep version 3 when version 2 arrives later. A **delta** only states a change. For a partner that also tracks addresses, if version 2 changed the address and version 3 changed just the status, applying version 3 and discarding version 2 would miss the address change. Use ordered application with gap recovery or fetch an authorized current snapshot, then resume from its version. Define monotonic versions per order and compare versions in the state update.

This example automatically retries for 24 hours from event creation. An authorized operator can replay a failed event for seven days from creation, with the same event identity and newly signed delivery. Retain the receiver's event keys for eight days from first acceptance. After the replay deadline use a current-state resynchronization path. Limit the replay permission to the current subscription scope and audit its use. Monitor the age of the oldest unacknowledged outbox event and of the oldest pending inbox event. A successful delivery and a successful application are different counters.

## 7. Keep deployed clients compatible

The order record stores an amount of 2,000 minor units and currency `USD`. The two API versions expose it differently.

| Client contract | Fields from the same order |
|---|---|
| Released v1 SDK | `{"totalMinor":2000,"currencyCode":"USD"}` |
| v2 SDK | `{"total":{"amountMinor":2000,"currencyCode":"USD"}}` |

Run the released v1 SDK against the server that serves both versions. Verify the old fields, problem codes, order and paging behavior. Validate v2 independently. An extra response field or enum value can break a generated client depending on its decoding rules. Test the deployed decoder under any additions you plan to make. Keep an in-flight idempotent request on its original version. This API scopes keys by version, so moving a retry to v2 can create a second intent unless there is a separately defined shared contract.

Compare OpenAPI changes against the released document, and test the actual requests that lock in the behavior. A schema can document a required precondition or a monitor response. It cannot show that a lost response recovers one purchase under concurrent tries. Publish migration steps and retirement timing for v1. `Deprecation` signals that a resource is or will be deprecated. `Sunset` communicates when it is expected to become unavailable. [OpenAPI 3.0.3](https://spec.openapis.org/oas/v3.0.3.html) · [Deprecation header](https://www.rfc-editor.org/rfc/rfc9745.html) · [Sunset header](https://www.rfc-editor.org/rfc/rfc8594.html)

## 8. Check the Orders contract with failures

Use two independent accounts A and B, the scoped actors from section 1, and a clock you can advance. Start with A's `ord_41` at `10:00:00Z` and no `ord_42`. Set the order clock so the first acceptance below creates `ord_42` at that same instant and revision 1. B can have its own order and quota. For branches that race or revoke access, start separate trials from the given state.

For the export trial, submit `POST /v1/order-exports` with key `export_73`, inclusive `createdFrom: 2026-05-01T00:00:00Z`, and exclusive `createdBefore: 2026-05-17T00:00:00Z`. Capture `/v1/operations/op_42`. For the webhook trial, make `evt_6` an order snapshot at revision 2 and `evt_7` the shipped snapshot from section 6. Predict the HTTP outcome and stored state before checking each row.

| Inject this condition | Pass if you observe this result |
|---|---|
| Drop the response after the first create commits. Retry on the schedule in section 5. In a parallel trial send another copy while the original holds the key. | The committed retry returns `201` and `ord_42`. The in-flight copy waits or gets `409 request_in_progress`. The order table and deduplication record show one accepted create. |
| Replay the committed key with a changed address, then advance past the 24-hour window with an unresolved original attempt. | The changed address gets `409 idempotency_key_conflict`. The expired-window trial stops automatic submission and reports the unresolved outcome until reconciliation. |
| Use the same validator for two pending-order edits. Then ship the order and submit an edit with the current validator. | The first edit alone advances revision 1 to 2. The second gets `412`. The shipped revision 3 edit gets `409 order_already_shipped`. |
| Revalidate a cached revision 2 while the viewer is authorized, then revoke the grant and repeat. | The first authorized request gets `304`. After revocation the same request gets `404` without an order validator or order body. |
| Page from `ord_42` after a newer order appears above it. Replay the token under B's credentials or a different filter. | A's eligible continuation can return `ord_41`. A token that mismatches the request scope or filters yields `400` without revealing any A records. |
| Have A hit its admission quota at 2.0 s. Set `Retry-After` to seven seconds. Keep the same overall deadline for the purchase. | A's SDK schedules no third attempt, since 9.0 s is past its deadline. B can still proceed under the independent quota. The SDK keeps A's key for recovery. |
| Lose the first export acceptance response, then race cancellation against publication in two trials. | The authorized retry recovers the same monitor. A winning cancel suppresses the result link. A winning publication gives `SUCCEEDED` and `409` on a subsequent cancel. B gets concealed `404` at monitor and result, and A also loses access if its export grant is revoked. |
| For a successful export, advance the clock past 24 hours, then past seven days. | The authorized result GET returns `410` while the monitor exists. After seven days the monitor returns `404`. |
| Drop the first webhook acknowledgment. Run two inbox workers against one event row. Retry after six minutes, then deliver revision 2 after 3. | A fresh signature on the retry passes, one inbox row exists for `evt_7`, and one local business update is applied. Version 2 does not replace 3. The original attempt's expired timestamp would fail verification. |
| Run the released v1 SDK while serving the v2 shape. | Both deserialize the same amount and currency and meet their own contracts. An unresolved v1 retry keeps its original version and key. |

## 9. Transfer the checks to Event Router

Apply the same tests to the Event Router from chapter 12. The resources and method choices differ. The failure tests still ask when the result becomes durable, what the same caller observes, and which state can safely change.

| Test | Orders result | Event Router check |
|---|---|---|
| Lose create acceptance | Replay a committed `201` for the order. | Recover the same monitor, with `202` while pending and `200` on terminal replay. |
| Omit an editable field | Merge Patch leaves the field unchanged. | Router `PUT` is a replacement: omitted optional description and tags reset to their defaults. [Router replacement](12-rest-api-design.md#update-details) |
| Race an update and then retry a stale tag | A different revision gets a different validator. The stale edit gets `412`. | `CREATING` and `ACTIVE` have different validators. A guarded update returning `204` carries neither body nor `Content-Length`. [Router wire surface](12-rest-api-design.md#full-top-level-api-surface) |
| Continue a scoped live list through a tie | Resume below the timestamp/ID pair and reauthorize. | Preserve the router's documented token scope and continuation boundary. [Router pagination](12-rest-api-design.md#pagination-design) |
| Race a cancel with completion, then expire the monitor | One guarded terminal result. A cancel waiting for cleanup remains pending. | Test `CANCEL_REQUESTED` and the documented terminal outcomes, result visibility, and seven-day monitor expiry. [Router operations](12-rest-api-design.md#operations) |
| Compare the specification with observed behavior | Tests verify outcomes and schema validation verifies shapes. | Load the OpenAPI 3.0.3 slice and resolve its references. Compare its create, monitor, and router GET responses to the walkthrough and test the outcomes. [Router OpenAPI slice](12-rest-api-design.md#minimal-openapi-skeleton) |

The underlying model determines which promises you can make. A key supplies the identity of a write or list position. A transaction enforces a state change. A materialized read or event delivery adds a visibility and repair contract. Verify those mechanisms through what the caller can observe.

## 10. Further reading

- [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md) explains guards, deletion and scoped access.
- [Denormalization](06-denormalization.md) develops replay, seen versions, reconciliation and rebuilds.
- [Google's long-running operation guidance](https://google.aip.dev/151) and the [Azure REST API Guidelines](https://github.com/microsoft/api-guidelines/blob/vNext/azure/Guidelines.md) document other monitor conventions.
