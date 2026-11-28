# Payments and Ledgers

## 1. Updating two balances

Alice has $100 available and transfers $30 to Bob. The service subtracts $30 from Alice and then loses its connection before it can update Bob. A retry can subtract the money again. A periodic balance snapshot cannot tell which transfer produced the difference.

Start with a transfer ID, `t17`. Store both entries under that ID in one database transaction. The same transaction checks the funds and records the transfer outcome.

## 2. Balanced postings and available funds

![A transfer adds two entries and changes both balances in one transaction](assets/payments-and-ledgers/01-balanced-transfer.svg)

| Account | Starting balance | Entry for `t17` | Ending balance |
|---|---:|---:|---:|
| Alice | $100 | −$30 | $70 |
| Bob | $0 | +$30 | $30 |
| Total | $100 | $0 | $100 |

A **journal** records a movement as a set of entries. The entries are append-only and balance within each currency. This example uses signed changes to wallet balances. A financial ledger also specifies account types and the debit and credit rules for each type.

A balanced posting can still violate the rule against spending money Alice lacks. Enforce **available funds** in the posting transaction. If Alice has $100 posted and $40 reserved for another purchase, only $60 is available for a new debit. If the transfer is retried with `t17`, a unique transfer record returns the existing result. A different transfer ID must pass the funds check again.

## 3. Identifying the payment boundary

A wallet transfer can be local to the ledger. A card authorization crosses a provider boundary. It may succeed even when your service does not receive its reply. Design both the ledger transaction and the provider operation.

### Clarifying questions [S5]

- Can a balance go below zero? Can the customer spend unsettled credits?
- Is the transfer internal, or does it depend on a payment network? Can authorization and capture be separate?
- Which currencies are in scope? Which rounding and reversal rules apply?
- What can the user see while the result is pending? What permits fulfillment?
- Which operations need strong reads, and how long can a settlement mismatch remain open?

## 4. Access patterns

| Request | Lookup | Consistency requirement |
|---|---|---|
| Start transfer | Unique transfer ID, payer, and payee | Check funds and append the balanced posting atomically. |
| Show balance and history | Account and ordered ledger entries | Show the product's promised freshness. A transfer checks funds at the authority. |
| Resolve provider result | Provider account and stable operation ID | Record evidence once. Preserve unresolved outcomes. |
| Reconcile settlement | Provider report reference, amount, and currency | Detect missing, duplicate, wrong-amount, and delayed postings. |

## 5. Authoritative records

The ledger owns the internal posting. The provider owns evidence about its authorization, charge, refund, and settlement. A payment operation links them. Mark the operation pending when evidence is incomplete. A webhook or a settlement report can later resolve it.

A refund is a new posting and a new provider operation. Keep a reference to the original instead of rewriting the earlier entry. Retain the immutable entries and permissions for controlled repair.

## 6. Balance copies and read paths

Store an account balance updated in the same transaction if the service needs a fast authoritative funds check. An asynchronous projection can serve a statement or dashboard. Feed the projection through an outbox and let each consumer commit event IDs with its local changes.

Persist a journal sequence or other stable cursor for each account's statement. Reconcile a balance copy by comparing its applied position and total with the ledger. A reader can wait for a committed position if the product promises that the latest transfer is visible immediately.

## 7. Keys and transaction boundaries

```text
account          (account_id, currency) → posted_minor, reserved_minor
transfer         transfer_id → fingerprint, outcome
journal_entry    (transfer_id, entry_no) → account_id, currency, signed_minor
payment_op       operation_id → booking_id, action, provider_account,
                                 provider_key, status, provider_reference
outbox           event_id → entity_id, sequence, payload
```

Store amounts as integers in the currency's defined minor unit. Validate the amount and currency before posting. A single posting path must verify that the entries for each currency sum to zero. Use database uniqueness for transfer and operation identities. Writes that bypass this path must not be able to post to the ledger.

Inside one transfer transaction, claim `t17`, lock the affected accounts in a consistent order, check available funds, append the entries, and update the balances. Then store the result and event together. A lost commit reply is resolved using the same `t17`. A known aborted attempt can repeat the whole transaction. [Transaction isolation](../06-consistency/01-transaction-isolation-and-mvcc.md) · [Idempotency tokens](../06-consistency/04-idempotency-tokens.md).

## 8. Provider and ledger workflow

![Authorization, capture, and settlement establish different payment facts](assets/payments-and-ledgers/02-provider-evidence.svg)

1. Before calling the provider, persist the payment operation and its key. Authorize using that identity.
2. On a timeout, keep the operation pending. Query the provider, process a verified webhook, or retry the same key while the provider contract permits it.
3. After an authorization, record what the product will deliver and whether it can safely proceed. Capture uses a different operation ID. The successful capture result can trigger one local posting and outbox event.
4. Compare settlement reports with internal records. Match provider account, reference, currency, and amount. A pending settlement can be normal. A mismatch past the expected window goes to reconciliation.
5. If issuance failed or the customer canceled, use the separate void or refund operation required by the observed payment state.

The capture example records local confirmation and its fulfillment event in one transaction. An external provider cannot join that transaction. Its evidence and the durable operation identity let an interrupted workflow resume. [Idempotency across external effects](../06-consistency/06-idempotency-for-external-effects.md) · [Stripe authorization and capture](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method) · [Stripe reconciliation reports](https://docs.stripe.com/reports/balance).

## 9. Throughput and storage [S2]

Assume 2,000 transfers/s sustained and two 200-byte entries per transfer. The journal generates about 800,000 bytes/s, or 69 GB/day before indexes, WAL, replicas, and retention policy. Queue capacity depends on bursts and on the age of the oldest event.

If updates to one authoritative balance hold its lock for 5 ms on average, it can handle at most about 200 such updates/s. Serializing every merchant credit on one balance row can therefore dominate throughput. If the merchant can spend only a periodic settled total, append credits independently and build that aggregate later. If the limit is spendable on every request, use a design that preserves the bound across any subaccounts or allocated spend rights.

## 10. Failure recovery

| Symptom | Evidence to find | Recovery |
|---|---|---|
| Client lost the transfer reply | Lookup `t17` at the authoritative store | Return the recorded result or attempt the same identity after verifying the prior transaction did not commit. |
| Provider timeout | Stored operation ID and available provider evidence | Keep pending. Reconcile after the replay deadline. |
| Webhook arrives twice | Event ID and current payment operation | Deduplicate and apply only an allowed state transition. |
| Ledger and settlement report differ | Provider reference, currency, amount, fee, and report period | Hold the case for diagnosis. Add a compensating posting after the cause and required adjustment are known. |
| Ledger write committed, event delayed | Outbox row, age, and consumer position | Restore the relay. A consumer can replay with the same event ID. |

## 11. Design choices and migration

### Ownership [S3]

The ledger team owns posting APIs, balance enforcement, and audited adjustments. The payment integration team owns provider credentials, evidence and reconciliation. The order team owns whether the customer can wait, whether fulfillment is allowed, and whether cancellation requires compensation. The teams pass operation and booking IDs in commands and events.

### Migrating an existing balance service [S1]

Choose a reconciled cutover point and give each account an opening posting. Backfill operations with stable IDs where the old system has reliable references. Compare the new ledger with the old balances and known provider evidence. Make one path authoritative for a cohort at cutover. Preserve the operation IDs through retries and rollbacks in deployment. Stop the old writer before activating a replacement authority.

### Choosing the transaction scope [S4]

Start with one database for a wallet whose invariants fit there. Use atomic commit across separate transactional participants only when they support prepare and the operation genuinely requires a common atomic outcome. Use a durable operation and compensation for a provider call. A payment-gateway interview can delegate card storage, fraud models, and settlement rails to defined interfaces when the prompt focuses on money movement and recovery. [Distributed transactions](../06-consistency/03-distributed-transactions.md).

## 12. Prompt variants

| Prompt | What changes |
|---|---|
| Internal wallet transfer | Both postings can be local. Concurrency and available funds dominate. |
| Checkout or payment gateway | Provider timeouts, retries across the provider boundary, authorization, capture, and late evidence dominate. |
| Subscription billing | The invoice and billing period supply a stable identity. Scheduling, partial payments, and retries add state. |
| Refunds, payouts, and reconciliation | Keep compensating postings, track pending settlement, and preserve the provider evidence that explains the outcome. |
| Multi-currency transfer | Balance each currency through the relevant ledger accounts. Account for the FX quote, rounding, and settlement separately. |

## 13. Practice by tracing a transfer

1. Alice has $100 and reserves $40. Two $50 transfers arrive concurrently. Draw the state that makes one succeed and the other decline.
2. The transfer commits and the reply is lost. Trace a same-key merchant retry and a distinct payment intent.
3. The provider captures the card payment, the worker dies, and the replay deadline passes. Name the next source of evidence and the team that resolves it.
4. The main region fails while another region can still see an old balance. Name the operations that can continue and the writes that wait for the authoritative ledger.

<details><summary>Check the first schedule</summary>Available funds start at $60. The first transaction locks the account, records a $50 debit, and commits with $10 available. The second transaction checks the current $10 and declines. Each successful movement adds balanced entries in one journal. Returning the first transfer’s result after retry also depends on its durable transfer ID.</details>
