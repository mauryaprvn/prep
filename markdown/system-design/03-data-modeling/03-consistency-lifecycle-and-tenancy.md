# Consistency, Lifecycle, and Tenancy

A ticketing service lets many organizers sell seats, publish events, and export attendance. The seat row owns availability. A search index and a dashboard answer other queries from copies, as in [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md). The seat purchase, the search listing, and the dashboard each need a different guarantee. Start with what each operation must observe or preserve.

## 1. Consistency is chosen per access pattern

Tell the reader or writer which outcome the service promises. Some promises concern real-time order, while others concern transaction isolation, the view within one session, or how far a replica can lag.

| Requirement | Guarantee | Example |
|---|---|---|
| A check that begins after a completed update sees that update or a later one | **Linearizability**. Operations on an object appear to occur at one instant between invocation and response, in an order that respects real-time precedence. | After the venue closes reservations, later single-object availability checks reflect the closure. |
| Concurrent transactions have the same effect as some sequential execution | **Serializability**. The order need not respect real-time precedence across completed transactions. **Strict serializability** also preserves that order. | A transfer changes two account balances, and concurrent transfers behave as if applied one at a time. |
| A session sees its acknowledged writes and avoids going backward | **Read-your-writes** and **monotonic reads**, respectively. Each constrains what one session observes. | An organizer sees title version 8 right after editing it, and refreshes that have already seen version 8 avoid returning version 7. |
| One path can serve a visibly older answer | **Bounded staleness** sets a maximum delay under a stated clock and update model. **Eventual consistency** promises convergence after writes stop and replication can finish, with no time bound. | Public discovery can use a search projection that is up to 30 seconds behind. If the service cannot establish that bound, it needs a different path or an unavailable response. |

A linearizable `get` followed by a linearizable `put` can still interleave with another buyer's `get` and `put`. To decide whether both can claim the same seat, specify an atomic claim operation. Conversely, a database that promises serializability across transactions can choose an order without guaranteeing that a later-starting transaction observes every earlier-completed one. Name the real-time requirement separately when it matters. [Herlihy and Wing on linearizability](https://www.cs.columbia.edu/~wing/publications/HerlihyWing89a.pdf), [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)

| Step | Organizer's event page | Public search |
|---|---|---|
| The service acknowledges the edit to version 8 | The source has committed version 8. | The index still has version 7. |
| Organizer loads the event immediately | Route to a replica that has applied version 8, wait for one, or read from the source. | Version 7 remains eligible while the source-to-index delay is within 30 seconds. |
| The index cannot establish its freshness within the budget | Continue to enforce the event page's session guarantee. | Use a suitable fallback or report that search is unavailable. |

A projection backed by reliable replay can converge and still exceed the 30-second budget during an outage. Check the age of the source position the projection has fully applied. An **approximate** answer has a separate numerical error contract. An attendance estimate can be fresh and approximate, or exact for yesterday's snapshot.

## 2. Picking the mechanism that protects each invariant

An **invariant** is a condition every accepted state change must preserve. The write must check the condition and make the change within the same atomic operation or isolation boundary. Compare the state before and after two requests to check that the mechanism holds under contention.

### Holding and selling one seat

Seat `12A` can be available, held, or sold. A held row records `hold_id`, the customer, and `hold_until`. Use the authoritative store's time at the decision point. The next operation treats a hold as expired once `now >= hold_until`, even if the expired row still exists.

![A newer hold replaces an expired hold, so the old checkout is rejected](assets/consistency-lifecycle-and-tenancy/07-seat-hold-race.svg)

Priya’s hold `H1` expires at 10:05. Jules claims `H2` at 10:06. Priya’s late checkout with `H1` fails, and Jules can sell the seat using the current, unexpired `H2`.

The expiry condition releases the hold logically. An expiry job can clear an expired `H1` only if `H1` is still the current hold. This keeps a delayed job from clearing `H2`. If the seat and order must agree, create the order and sell the seat in one transaction, or define a recovery protocol when the state spans stores. A payment-provider call spans a boundary outside this transaction.

### Protecting retries and balances

The chapter 01 send recorded a scoped retry token beside the message. Apply the same mechanism to a checkout: atomically claim `(customer_id, request_token)`, store the operation inputs and result, and return the same result for the same request during its retention window. Reusing the token for different inputs returns a conflict. A database uniqueness constraint rejects a second claim within that scope. If the request also calls a payment provider, record the pending operation with a stable provider key. A retry can wait or get a pending response. Use the provider’s idempotency mechanism and reconcile an ambiguous outcome before starting a new charge.

A **ledger** records append-only entries for audit and reconciliation. If the service also promises a nonnegative available balance, enforce that rule in the write transaction. For example, a conditional debit from a $100 balance for $80 succeeds once, leaving $20. Another $80 debit fails the same condition. Append each accepted debit to the ledger atomically with the balance change. Independently appending two accepted debits could overspend the account.

| Other case | Mechanism to evaluate |
|---|---|
| One organizer email per tenant | Use a unique constraint on `(tenant_id, email)` with the product's null and normalization rules. |
| Two admins edit the same title | **Optimistic locking** updates the row only if its version still matches the reader's version. Re-read on conflict and retry within a limit, or show the conflict. |
| A rule spans rows, such as a capacity checked over many reservations | Use a constraint, lock a shared capacity row for the check and update, or use serializable isolation and retry the entire transaction on a serialization failure. An atomic commit at a weaker isolation level may allow concurrent checks to both pass. |
| Permission is revoked before the next request | Check the current decision at the authorization point or require an applied policy version that includes the revoke. If freshness cannot be verified, deny the protected action. |
| Dashboard and source disagree | A reconciliation job compares results to the authority and repairs or alerts on drift. The write-side mechanism still protects the invariant. |

### Exact values and approximation

The balance and seat count used to accept a purchase need exact enforcement. A dashboard can have a separate contract, such as an estimate of distinct attendees within 2% for 95% of estimates above a defined sample size and no more than 60 seconds behind. Validate both error and freshness. An estimator's sampling error and events lost from a failed buffer are separate sources of error.

## 3. Time, and what happens to a row after it stops being interesting

A ticket scanner records an offline check-in at 09:50. The server inserts it at 10:07 and corrects the gate field at 10:09. Store the timestamps that answer distinct questions.

| Time | Example | Use |
|---|---|---|
| `event_time` | 09:50 | When the check-in happened. Group attendance by this time, accounting for delayed delivery and device clock quality. |
| `created_at` | 10:07 | When this row was inserted. Use it to measure ingestion delay or apply an insertion-based retention policy. |
| `updated_at` | 10:09 | When the row was last changed. Set it consistently on writes. |

Define the policy clock for each deadline. For example, if check-ins expire 30 days after `event_time`, an offline import gets the same cutoff as an on-time check-in. If the policy starts at ingestion, calculate from `created_at` instead. Choose explicitly whether an import older than the cutoff should be rejected or accepted for limited offline processing.

**Time to live (TTL)** tells a system when a record becomes eligible for cleanup. Store enough information to enforce the product deadline during reads and writes. For example, DynamoDB deletes expired items asynchronously, typically within a few days. For `GetItem`, check the returned expiry before serving it. `Query` and `Scan` can filter expired items after reading them. To fill a page when results are filtered, keep following the store's continuation marker until the page is full or the results run out. [DynamoDB TTL](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html), [Reading expired DynamoDB items](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/ttl-expired-items.html)

An application sweeper can reclaim expired rows when the store has no TTL. Object lifecycle rules can archive or remove blobs later. If a product offers undo, a **soft delete** marks a row with `deleted_at` while keeping its data. Active reads must filter it. A **hard delete** removes the record from that store. Retention, undo, logical visibility and erasure from copies each need an explicit rule.

## 4. Deleting data from every store that has a copy

An organizer deletes event poster `asset-7`. Its metadata is in the database, the bytes are in object storage, and thumbnails and descriptions appear in search, caches and exports. Suppose the product promises that a confirmed deletion stops serving the poster immediately and active copies are purged within 24 hours. Record which stores are covered, their deadlines, and any policy exceptions. The procedure must also prevent a replay or restore from bringing the poster back.

| Step | Authoritative state | Copies and reads |
|---|---|---|
| Confirm logical deletion | One transaction marks `asset-7` deleted at version 9 and stores a delete event in an outbox. The event can be published even if the service crashes after commit. | Reads starting after the confirmation check authoritative visibility before serving the asset. A cached search hit cannot serve the asset by itself. |
| Propagate | A worker publishes the delete with the asset identity and version. | Consumers atomically replace the live entry with a **tombstone**, a small deletion marker with version 9, where they apply versioned updates. Repeating this event has the same effect. |
| Replay an older update | The create or update from version 8 arrives late. | Consumers compare versions and keep the tombstone. An old update cannot recreate the record. |
| Rebuild or restore | Load a snapshot and apply later changes and deletion records preserved beyond that snapshot. | Keep restored data out of service until it has applied the deletions required by policy. |

For immediate visibility, include direct media links in the contract. A link that grants direct access to a blob until its signature expires can still work after metadata deletion. If the deadline is immediate, route downloads through a check that enforces deletion or otherwise revoke access at the serving layer. Cache eviction and projection propagation still reclaim the copies.

List every recipient of the delete, including object versions, export or warehouse jobs, event logs, and backups. Verify propagation using per-store completion and age. Reconcile active copies against the source or deletion records. Keep tombstones for the replay and recovery horizon. An older archived event can recreate content if its deletion marker expires while the event is still accepted for replay.

Event logs often expire segments instead of editing individual records. Minimize sensitive payloads in long-lived logs and keep personal-data topics only as long as the policy permits. This limits how far back a projection can rebuild by replay. **Cryptographic erasure** makes encrypted payloads inaccessible by destroying the relevant keys. It depends on every usable copy of the key being gone and on tracking any plaintext in other stores. [NIST guidance on cryptographic erase](https://csrc.nist.gov/pubs/sp/800/88/r2/final)

For backups that remain until scheduled expiry, define their access and retention and how pending deletions are reapplied before serving restored data. Record when the procedure has met each part of the policy. The stop-serving deadline and the deadlines for removing or expiring copies can differ.

## 5. Changing the schema while the system serves traffic

The ticketing service is replacing `events.title` with `display_title`. Old application instances, exports, and event editors still read or write `title`. A direct rename can break them before the deployment rolls through. **Expand and contract** first adds the new shape alongside the old, then retires the old shape after traffic has moved.

![Old and new event title reads and writes through an online migration](assets/consistency-lifecycle-and-tenancy/08-online-schema-migration.svg)

1. Add nullable `display_title`. Existing reads and writes continue using `title`.
2. Confirm that every writer updates both fields atomically, including admin jobs and supported rollback versions. A database trigger can supply compatibility when older writers still exist. Keep reads on `title`.
3. Backfill in bounded, repeatable batches. Fill missing values from the current `title` in the same row update. Validate that the fields match and the new field is populated for all affected rows before serving any reads from it.
4. Route a small fraction of reads to `display_title` and compare errors, latency, and results. Expand that fraction while both fields stay current. During this phase, switch reads back to `title` if the checks fail.
5. After the observation and rollback window, confirm that old readers are retired and constraints allow new-only writes. For example, an old `NOT NULL` requirement may need removal before new rows can omit `title`. Stop writing `title`. From this point, restoring old reads requires resynchronizing `title` before serving them.
6. Drop `title` after confirming that services, jobs and other dependencies have stopped using it. Check lock acquisition, and keep a recovery plan for the removed data.

The backfill can race with a live edit. Suppose it reads `title = 'Jazz Night'`, then an editor writes `'Jazz at 8'` to both fields. A job writing the earlier value unconditionally would put `display_title` behind. For this same-table PostgreSQL example, scope an `UPDATE events SET display_title = title WHERE ... AND display_title IS NULL` to one key range. Under Read Committed, a concurrent matching row update is rechecked against the newer version. When null is a valid copied value, use a separate completion marker or a version to distinguish it from unfinished work.

For a migration to another store, capture a source snapshot at a known position in a durable change stream. Copy the snapshot, apply later changes in version order per row, and measure progress through the last fully applied stream position. Compare the stores at a common position or by equal row versions before moving reads. [PostgreSQL Read Committed updates](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED)

In PostgreSQL, adding a column without a default or with a non-volatile default can avoid a table rewrite. A volatile default like `clock_timestamp()` requires one. Those cost differences are separate from lock acquisition. `ALTER TABLE` acquires `ACCESS EXCLUSIVE` unless a subcommand specifies a weaker lock. A pending exclusive request can queue new queries behind it while prior work finishes. Use a short `lock_timeout` chosen for the service's budget, monitor blockers, and retry outside the busy window when needed. [PostgreSQL ALTER TABLE](https://www.postgresql.org/docs/current/sql-altertable.html), [PostgreSQL lock timeout](https://www.postgresql.org/docs/current/runtime-config-client.html#GUC-LOCK-TIMEOUT)

## 6. Putting the tenant in the key

Tenant A and tenant B each own `doc-7`, a document with ticketing details. The composite key `(tenant_id, document_id)` makes those two distinct rows. On a SQL table, `WHERE document_id = 'doc-7'` can return both unless the query is scoped. The model needs a routing identity and an enforcement step.

![The same document IDs with SQL filtering, a scoped repository and PostgreSQL row-level security](assets/consistency-lifecycle-and-tenancy/09-tenancy-key-vs-where.svg)

1. Authenticate the caller and authorize the tenant scope and the requested action. The scope comes from trusted application code after verifying membership or an authorized admin delegation. A tenant ID supplied by the caller is an input to that check.
2. Use the scope in keys and lookups. A repository method such as `GetDocument(authorizedTenant, documentID)` requires the tenant argument and issues a scoped lookup. Review also the paths that skip that method, including raw queries, background jobs, and caches. A cache key needs tenant scope, and a cached result must still meet the action's authorization requirement.
3. Add a database boundary where appropriate. PostgreSQL **row-level security (RLS)** can enforce which existing rows the app role can access and which new versions it may write. Set the verified tenant locally inside the transaction that runs the query. A pooled connection can be reused by the next request after the transaction ends.

For the app role, use an explicitly scoped policy and enable RLS on the table. The same comparison applies to existing and new rows. This example assumes `tenant_id` is a UUID.

```sql
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_rows ON documents TO app_runtime
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
```

At the start of the application transaction, use parameter binding with `SELECT set_config('app.tenant_id', $1, true)`. The third argument makes the setting transaction-local. `USING` filters existing rows. `WITH CHECK` rejects inserts and updated row versions outside the scope. An unset or empty setting gives no matching rows and rejects out-of-scope writes. Use a separate runtime role without ownership, superuser privileges or `BYPASSRLS`. Table owners normally bypass RLS unless the table uses `FORCE ROW LEVEL SECURITY`. The policy relies on trusted code controlling the setting. Other applicable permissive policies can widen visibility, so check the runtime role’s effective policies. [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html), [PostgreSQL configuration functions](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-ADMIN-SET)

Key-oriented APIs can require scope for the normal lookup. With `tenant_id` as the DynamoDB partition key, `GetItem` needs the full primary key and `Query` needs the partition key value. A separately granted `Scan` can still traverse tenants. A scoped path can also have privileged alternatives, so the application or store must enforce who can use each path. [DynamoDB key conditions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.KeyConditionExpressions.html)

Use the same relationship scope for dependent rows. An attachment that references `(tenant_id, document_id)` can use both columns in its foreign key, which enforces that the referenced document belongs to the attachment's tenant. [PostgreSQL foreign keys](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-FK)

### Choosing isolation for shared workloads

| Layout | What it gives | What you operate |
|---|---|---|
| Shared tables | One data layout for many small tenants | Row-level boundaries, fair use, and a shared failure domain |
| Schema or database per tenant | A separate namespace or database boundary | More migrations and connections. Check restore and relocation procedures for the chosen engine. |
| Cluster or region per tenant | Dedicated capacity or location for tenants that need it | Separate infrastructure, monitoring, upgrade and recovery work |

A tenant can use enough shared connections or CPU to slow other customers even when every query returns the right rows. Measure per-tenant load and enforce quotas before it consumes shared capacity. Use finer partitioning or dedicated capacity where measured load and residency requirements justify the added operations. Authorize administrative access too. Audit significant permission and financial changes with actor, action, scope and timestamp, under a defined retention policy.

<details><summary>A product manager asks for strong consistency everywhere. What does the ticketing service specify?</summary>List the guarantees per operation. A seat change must validate the current hold and claim it once. An organizer's event page must reflect their acknowledged edit. Discovery can tolerate a measured delay and must fall back or report unavailability beyond that budget. Numerical accuracy for an attendance estimate is a different requirement.</details>

<details><summary>The title backfill reports 400 missing values before read cutover. What do you check?</summary>Keep reads on title. Compare row versions with the completed batch ranges. Check for a skipped range, a failed transformation or an old writer that bypassed dual-write. Repair the cause, re-run affected batches, and repeat the parity comparison before moving traffic.</details>

## Incidents

### A tenant sees another tenant's record

Compare the caller's verified tenant, the tenant used in the request transaction, the returned row, and any cache key.

<details><summary>Cause and fix</summary>A missing query predicate, an incorrect setting on a pooled connection, a scope-bypassing role, or an unscoped cache can each cross tenants. Trace the request through its actual path. Verify each endpoint with two tenant scopes and test reads and writes when the scope is absent.</details>

### Queries queue during a metadata-only migration

The migration statement is waiting for a table lock and requests that previously completed quickly now queue.

<details><summary>Cause and fix</summary>A long transaction can hold a lock that conflicts with the pending ALTER, and later traffic can queue behind the pending request. Inspect the blocker, use a migration-specific lock timeout, and retry at a safer time.</details>

### Deleted content reappears in search

A search hit returns after the delete event was processed.

<details><summary>Cause and fix</summary>Check whether a replay applied an older update after a deletion marker expired or was omitted from a rebuild. Fix version handling and tombstone retention, then compare active copies and replay position against the deletion records.</details>

### Expired rows are still being returned

A scan admits an item whose expiry predates the read.

<details><summary>Cause and fix</summary>Inspect the read's logical deadline check. Storage TTL reclaims rows asynchronously. The application or read filter must reject the expired row while it remains stored.</details>

### Two requests with the same token both create a charge

Trace the request token through the authoritative claim and both provider attempts.

<details><summary>Cause and fix</summary>The local operation may be using a read followed by an unguarded write, or the provider may be receiving a fresh retry key. Enforce uniqueness on the local scope, preserve provider identity across retries, and reconcile ambiguous provider outcomes.</details>

## Interview Use

| Question | Evidence to bring |
|---|---|
| What must the read see? | Name the write, version, audience, freshness and behavior when the read path falls behind. |
| Where do concurrent operations meet? | Show two calls, the atomic condition, the accepted state change, and any external retry boundary. |
| How does the delete stay deleted? | Show immediate visibility, per-store propagation, versioned deletion, rebuild and restore. |
| When can you move reads to a new schema? | Show compatible writers, guarded backfill, parity before cutover and the period when both fields are current. |
| How do you prevent cross-tenant reads and writes? | Trace the authorized tenant through request scope, keys and enforcement, including a pooled connection and a cache. |

## Quick Reference

```text
read contract      operation order, transaction isolation, session view, or lag
invariant          check and change inside the same enforcement boundary
expiry             policy clock and logical cutoff; reclaim storage separately
deletion           suppress reads, propagate versions, reconcile, enforce on restore
migration          compatible writes -> guarded backfill -> verify -> switch reads
tenancy            verified scope -> scoped paths -> enforcement and role checks
```

## Related Notes

[Worked Key Designs](04-worked-key-designs.md) applies these checks to eight products, including seat reservation, payment, video metadata and a rebuildable search projection.

- [Access Patterns and Keys](01-access-patterns-and-keys.md) develops access contracts and key choices.
- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) develops projection freshness and repair.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md) traces concurrent transactions under isolation levels.
- [Concurrency Control](../06-consistency/02-concurrency-control.md) covers optimistic and pessimistic enforcement.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md) works through retry safety end to end.
