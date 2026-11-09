# Consistency, Lifecycle, and Tenancy

The keys are chosen and the copies have repair paths. Three questions are still open, and each one of them has sunk a design that got everything earlier right.

How consistent does each read have to be, given that making everything strongly consistent is unaffordable and making everything eventual breaks invariants silently? What happens to data over time, when a user asks to be forgotten and their rows sit in a database, a search index, three caches, a warehouse and an append-only log? And when many customers share the same tables, what stops one tenant's query from returning another tenant's rows?

This note answers those three. They sit together because each one is a property of the model rather than of the code: you cannot add any of them later without rewriting keys, and two of them cannot be tested into existence afterwards.

## 1. Consistency is chosen per access pattern

"How consistent is this system?" has no useful answer. The question is how consistent each access pattern has to be, and a single product usually needs three or four different answers.

Here are the levels, from the strongest down:

```text
stronger
  linearizable           a read sees every write that completed before it started
  serializable           transactions behave as if run one at a time
  ------------------------------------------------------------------
  read-your-writes       a client sees its own writes
  monotonic reads        a client never sees older data after newer data
  bounded staleness      reads lag by at most a stated time
  eventual               replicas converge if writes stop
  approximate            the value has a stated error
weaker
```

The top two are often treated as one thing and are not. Linearizability is about single objects and real time: once a write completes, every later read sees it. Serializability is about transactions: a set of multi-row transactions behaves as though they ran one after another. A system can give you either without the other. For isolation levels and what each one actually permits, see [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md).

Now put a payment system against that ladder. "Insert a charge with this idempotency key" has to reject a concurrent duplicate, so it needs the strong end. "List my past charges" can lag by seconds. "Trending merchants this week" is a statistic, and ±5% changes nothing for anyone. Three patterns, one system, three different answers, and a design that picks one level for the whole system either overpays for all three or breaks the first.

So the deliverable from this section is a list: for each access pattern, the level it needs, and for each strong one, the invariant being protected.

## 2. Picking the mechanism that protects each invariant

Choosing a level does not provide it. Each strong pattern needs a specific mechanism, and the useful move is to take the cheapest one that holds the invariant.

Four invariants come up in nearly every interview, and each has a canonical answer:

| Invariant | What must never happen |
|---|---|
| Uniqueness (email, idempotency key) | two concurrent writers both succeed |
| Money and balances | a double debit, or a balance below its floor |
| Inventory reservation | seat 12A sold to two buyers |
| Permission revoke at the enforcement point | a revoked principal passes the next check |

The mechanisms, cheapest first, with the condition each one needs to work.

**A unique constraint.** The database rejects the second writer. Use it wherever it fits, because it is the only option on this list that cannot be bypassed by an application bug: it lives below your code. Most "did we already do this?" problems are a unique constraint that somebody decided to write in application code instead.

**An idempotency key.** The client sends a key with the request, the server stores the key with the result, and a retry returns the stored result rather than performing the work again. The mechanism underneath is the unique constraint above, on `(customer_id, idem_key)`. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

**Optimistic locking.** The row carries a `version`, and updates are conditional: `UPDATE ... WHERE id = ? AND version = ?`. A concurrent writer makes the update affect zero rows, and the client re-reads and retries. This works when conflicts are rare; when they are common, every writer retries forever and you want a different design.

**A conditional write, or compare-and-set.** Set a single key's state only if it currently holds an expected value, such as "set the seat to `held` only if it is `available`". This is the single-key version of optimistic locking, and the only form of atomicity some key-value stores offer.

**A transaction.** Atomic changes across several rows in one database, for invariants that span rows. Reach for it when the invariant genuinely spans rows, and notice when it does not.

**A reservation with a TTL.** Hold a resource for N seconds and release it on timeout. Seats, carts and leases all work this way, and the TTL is what prevents an abandoned checkout from holding inventory forever.

**A ledger.** Append entries and derive the balance from them rather than updating a balance in place. This is what makes money systems auditable and reconcilable, and it converts a contended update into an append.

**A reconciliation job.** Scan for drift between a projection and the source of truth, then alert or repair. This is not a substitute for the mechanisms above, it is how you find out when one of them was missing.

For these in depth, see [Concurrency Control](../06-consistency/02-concurrency-control.md).

### Exact, or approximate with a stated error

One more decision cuts across the list. Money and counted votes must be exact. View counts, trending lists, leaderboard positions past the top 100, and distinct-user counts on dashboards can be approximate, and saying so out loud unlocks the cheap implementations: sharded counters, buffered increments, HyperLogLog, Count-Min Sketch.

Approximate is a commitment with a number in it, not a shrug. Write it the way you would write an SLO: "the view count is approximate, may lag by up to 10 s, and may under-count by the events lost when a buffering node crashes."

The two failure modes here are symmetrical. Make everything strongly consistent and the system is unaffordable at scale. Make everything eventual and some invariant breaks quietly, in a way that shows up in a reconciliation report months later. For each pattern, name the invariant and the mechanism, or name the error bound.

## 3. Time, and what happens to a row after it stops being interesting

Consistency decides what a read sees now. The rest of this note is about what happens to the row over the years the schema will live.

Three timestamps appear in most tables and mean different things. **`created_at`** is when the row was inserted, by the database clock, and it is for debugging and audit. **`updated_at`** is when the row last changed, set by a trigger or by every write path. **`event_time`** is when the real-world thing happened, and it can be minutes behind `created_at` for an offline mobile client or weeks behind during a backfill. Analytics and time-series queries use `event_time`, because `created_at` has your ingestion delay baked into it, and a chart built on the wrong one shows a spike every time a backfill runs.

Retention has three mechanisms and you will probably use two. A **database TTL** expires rows at a stored time in DynamoDB, Cassandra and Redis. An **application sweeper** deletes rows past their expiry where the store has no TTL. **Object lifecycle rules** in S3 and GCS move objects to colder classes and then delete them.

> [!WARNING]
> DynamoDB's TTL deletes expired items in a background process that can run a day or more after the expiry time. Until it does, the items still appear in reads, queries and scans. If a read must not see expired items, filter on the expiry attribute yourself rather than trusting the TTL to have run.

**Soft delete or hard delete** is a real choice with four consequences:

| | Soft delete (`deleted_at`) | Hard delete |
|---|---|---|
| Reversible | yes, within the retention window | no, except from backups |
| Query impact | every query must filter deleted rows; partial indexes `WHERE deleted_at IS NULL` keep that cheap | none |
| Meets an erasure request | no: the data is still there | yes, once every copy is gone |
| Audit | keeps the history | loses it unless it is logged elsewhere |

Most systems want both: a soft delete for a window, to support undo and a recycle bin, followed by a background hard delete that also emits a `deleted` event. That event is the part people forget, and the next paragraph is why.

## 4. Deleting data from every store that has a copy

The previous note filled the system with copies on purpose. Deletion is where that decision presents its bill.

> [!IMPORTANT]
> A delete in the source of truth is not a delete in the system. Every projection holding a copy, meaning the search index, the caches, the warehouse and any other service, has to receive the deletion, or deleted content keeps appearing in search results for months.

The right to erasure under GDPR requires deletion in every store that holds the user's data, within a stated time. Most stores can simply delete. The event log cannot, because it is append-only by design, which leaves two approaches.

**Crypto-shredding.** Encrypt each user's personal data with a per-user key held in a separate store. To forget the user, delete the key. The events stay where they are, and the personal data inside them can no longer be decrypted by anyone, including you.

**Short retention for personal data.** Topics carrying personal data get short retention, and long-term storage holds only de-identified data. The cost is a limit on how far back you can replay, which is a real loss if replay is your repair path for projections.

Backups hold the data too. State how long they are kept and how erasure applies to them, because "we deleted it everywhere except the backups" is the answer an auditor is specifically listening for.

## 5. Changing the schema while the system serves traffic

Retention handles rows leaving. The other thing that happens over years is the shape changing, and on a live system the shape cannot change in one step.

Some changes are genuinely cheap. Adding a nullable column is cheap in current databases: in Postgres, `ADD COLUMN` with no default, or with a non-volatile default, stores the default in the table metadata and does not rewrite the table. A volatile default such as `clock_timestamp()` rewrites the whole table and all its indexes, which is a different operation wearing the same syntax.

Renaming a column is instant as DDL in Postgres and still breaks your deployment, because every running application instance that uses the old name fails the moment the rename lands, and a fleet cannot switch names at a single instant. Changing a column's type usually rewrites the table and has the same fleet problem on top.

> [!WARNING]
> Even an instant `ALTER TABLE` takes an `ACCESS EXCLUSIVE` lock in Postgres. If a long-running transaction already holds a lock on the table, the `ALTER` waits, and every query arriving afterwards queues behind the `ALTER`. A migration that was supposed to take a millisecond then stops all traffic to that table. Set `lock_timeout` to a few seconds on migration sessions and retry, so a blocked migration fails instead of taking the site down.

For renames, type changes and anything else that cannot be atomic, use expand and contract:

![Expand and contract in six steps, with dual-write before backfill](assets/consistency-lifecycle-and-tenancy/08-online-schema-migration.svg)

1. **Add** the new column or table beside the old one.
2. **Dual-write**: the application writes both on every change.
3. **Backfill**: a background job copies existing rows into the new column, in batches.
4. **Switch reads** to the new column, still writing both.
5. **Validate**: compare old and new for a period, with both still being written.
6. **Drop** the old column, after the application has stopped writing it.

The order of steps 2 and 3 is the part that goes wrong. Dual-write has to start before the backfill: if the backfill runs first, every row changed while it was running is missing from the new column, and the only way to find out is a comparison you may not run. Each step is a separate deploy, and both the old and the new application version have to work at every one of them. Steps 1 to 5 are reversible and step 6 is not, so take a backup before it. The whole sequence takes days or weeks on a busy system, which is the honest answer when an interviewer asks how long a migration takes.

## 6. Putting the tenant in the key

The last question is the one that turns a modeling mistake into a security incident. In a multi-tenant system many customers share the same physical stores, and the same error shows up as either a noisy neighbour or a cross-tenant data leak.

The usual first defence is a filter in every query:

```sql
SELECT * FROM documents WHERE id = $1 AND tenant_id = $2;
```

That is a runtime check that depends on every query being written correctly, forever. A new feature, an admin tool or a debug endpoint that omits `AND tenant_id = $2` returns another tenant's row, and nothing in the system objects.

![The same forgotten tenant filter against three designs](assets/consistency-lifecycle-and-tenancy/09-tenancy-key-vs-where.svg)

Making the tenant part of the key, as `PRIMARY KEY (tenant_id, document_id)`, is structural rather than procedural. What it actually blocks depends on the store, and the differences matter more than the general advice:

**In SQL, it blocks less than people assume.** `WHERE document_id = 'doc-7'` still runs, using an index if one fits and scanning if not, and it returns `doc-7` from every tenant. The composite key enforces per-tenant uniqueness and makes per-tenant scans cheap. It does not reject the query.

**In DynamoDB and Cassandra, it blocks the common path.** `GetItem` and `Query` require the partition key, and Cassandra rejects a query that would scan all partitions unless it says `ALLOW FILTERING`. A `Scan` with a filter still reads every tenant, so the escape hatch is still there, it is just no longer the thing you type by accident.

**In the data-access layer, it can block at compile time.** If every repository method takes a `tenantID` and no method exists without one, a forgotten filter does not compile. This protects the code that goes through the layer, and raw SQL and scans go around it.

**In Postgres, row-level security blocks it in the database.** A policy predicate is added to every query from the application role: the request sets the tenant once per session or transaction with something like `SET app.tenant_id = ...`, and the policy `USING (tenant_id = current_setting('app.tenant_id')::uuid)` filters everything. Superusers and roles with `BYPASSRLS` always bypass policies, and the table owner bypasses them too unless the table has `FORCE ROW LEVEL SECURITY`, so run the application as a separate role or the protection is decorative.

Use the tenant in the key and a tenant-required data-access layer everywhere, and add row-level security where a leak would be severe. None of this is authorization: a tenant in the key prevents a class of bug, and you still authorize every request against the principal making it.

### How much isolation to buy

| Approach | What it gives | What it costs | Fits |
|---|---|---|---|
| Shared tables | cheap; one schema to migrate | noisy neighbours; one incident affects everyone | many small tenants |
| Schema or database per tenant | per-tenant backup, restore and move | many migrations to run; connection and catalog overhead | enterprise and mid-size tenants |
| Cluster or region per tenant | strong isolation; residency control | high operational cost per tenant | large or compliance-bound tenants |

Most systems end up mixing these, with shared tables for the free tier and dedicated databases or clusters for the largest customers. Where the cut-off goes is a business decision with an architecture cost attached, so it is worth pricing both sides before someone sells a contract that assumes the expensive one.

**The noisy tenant** is the other half of the problem. One customer sends 100 times its usual traffic, from a load test, a launch or a runaway script, and everyone else slows down. Three mitigations, applied together: per-tenant quotas and rate limits before requests reach the data layer, a partition key that keeps that tenant's load on its own partitions, and dedicated capacity for the largest tenants. Whether the partition key isolates the damage or concentrates it is the hash-versus-range decision from [Access Patterns and Keys](01-access-patterns-and-keys.md), which is a good illustration of why that decision is hard to revisit later. See [Distributed Rate Limiter](../10-problems/01-distributed-rate-limiter.md).

Four smaller habits come from the same discipline and cost almost nothing. Authorize every read, including the ones from admin tools. Do not reveal existence: return the same response, usually `404`, for "does not exist" and "exists but you cannot see it", with similar timing. Use IDs with random bits in URLs as a second line of defence. And write an append-only audit record, with who, what, when and the before and after values, for every write that moves money, changes permissions or touches personal data, with its own retention policy.

<details><summary>Check yourself: a product manager asks for "strong consistency" across the whole application. What do you ask back, and what do you propose?</summary>
Ask which reads have to see which writes, because "strong" is not one property (section 1): linearizability and serializability are different guarantees with different costs, and most patterns need neither. Propose the per-pattern list instead: name the invariants that genuinely need protecting, such as uniqueness of the idempotency key and the balance floor, give each one a mechanism, and state a staleness bound for everything else. The output is a short table, not a global setting.</details>

<details><summary>Check yourself: you are three days into an expand-and-contract migration. The backfill finished, reads are switched, and comparison shows 400 rows where the new column is empty. What happened?</summary>
Almost certainly the dual-write started after the backfill, or was deployed to only part of the fleet (section 5). Rows written during the gap were never copied, and the backfill had already passed them. The fix is to re-run the backfill for the affected range now that dual-write is confirmed everywhere, then re-run the comparison before dropping anything. The lesson for the next migration is that step 2 precedes step 3 and has to be fully rolled out before step 3 starts.</details>

## Incidents

### A tenant sees another tenant's record

Signal: a support report, or an audit log entry showing a row returned to a principal outside its tenant.

<details><summary>Cause and fix</summary>A query path without the tenant predicate: a new endpoint, an admin tool, a debug route, or a cache key that omitted the tenant (section 6). The filter was procedural, so nothing enforced it. Short term, find every query path and add the predicate. Structurally, put the tenant in the key, make the data-access layer require a tenant ID, add row-level security on the sensitive tables, and add a test that runs every endpoint as two tenants.</details>

### A migration takes the site down for a minute

Signal: a spike of queued queries on one table during a deploy; `pg_stat_activity` showing everything waiting behind a DDL statement.

<details><summary>Cause and fix</summary>The `ALTER TABLE` could not take its `ACCESS EXCLUSIVE` lock because a long transaction held the table, and every query that arrived afterwards queued behind the waiting `ALTER` (section 5). Set `lock_timeout` on migration sessions so the migration fails fast and retries, and run migrations when no long transactions are open.</details>

### Deleted content keeps appearing in search

Signal: a user deletes something, it disappears from the product, and search results still show it days later.

<details><summary>Cause and fix</summary>The deletion reached the source of truth and not the projection (section 4). Either no delete event is emitted, or the search consumer ignores deletes. Emit a deletion event from the hard-delete path, make the projection consume it, and add an orphan count to reconciliation: documents in the projection with no source row.</details>

### Expired rows are still being returned

Signal: rows past their TTL appearing in queries and scans, sometimes for more than a day.

<details><summary>Cause and fix</summary>DynamoDB TTL deletion is a background process with no latency guarantee (section 3). The data model is correct and the read is wrong. Filter on the expiry attribute in any read that must not see expired items, and treat the TTL as a storage-reclamation mechanism rather than an access-control one.</details>

### Two charges with the same idempotency key both succeed

Signal: duplicate charges found in reconciliation; both requests returning success within milliseconds of each other.

<details><summary>Cause and fix</summary>The idempotency check was a read followed by a write in application code, so two concurrent requests both read "not seen" before either wrote (section 2). Nothing below the application enforced it. Replace it with a unique constraint on `(customer_id, idem_key)` and treat the constraint violation as the duplicate-detected path.</details>

## What this does not solve

**From a level to a mechanism.** A consistency level names the guarantee one access pattern needs. The guarantee arrives only once something enforces it, which is the constraint, conditional write or transaction from section 2. Section 1's list is the specification and section 2 is the implementation.

**Compatibility between deployed versions.** Expand and contract keeps both the old and the new shape present at every step, so no step needs the whole fleet to switch at one instant. Whether a step is safe depends on the code reading those shapes, and each step is a separate deploy during which both application versions are running. Establishing that both work is your work rather than the procedure's.

**The authorization check.** A tenant in the key scopes what a query can reach, which is the class of cross-tenant bug section 6 removes. Scope and identity are separate facts: the key records which tenant owns the row, and the principal who sent the request is established elsewhere, so every request still carries an authorization check.

**Erasure.** A soft delete sets a flag and leaves the bytes where they are, which hides content from readers and leaves it available to anyone querying the table directly. An erasure request is met by a hard delete in every store holding a copy, and an event log, which cannot be edited row by row, is handled by crypto-shredding or short retention (section 4).

**Drift.** A reconciliation job compares a projection against the source of truth and reports the rows that differ. It runs after the writes it is checking, so it tells you drift happened and bounds when. Preventing it is the single writer from [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) and the constraints in section 2.

**Fail open or fail closed.** Fail open: rate-limit checks on read endpoints, view counters, search falling back to listings, a cache falling back to the database where capacity allows. Fail closed: idempotency checks for payments, seat holds, permission checks, rate limits on login and payment endpoints, and every tenant scope.

## Interview Use

Raise consistency when you propose the first write that has an invariant, raise lifecycle when someone asks about scale over time or about GDPR, and raise tenancy the moment the product is described as serving businesses rather than people.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What consistency does this system need? | Says that different patterns need different levels. | Gives the per-pattern list, separates linearizability from serializability, and attaches a mechanism to each strong pattern and an error bound to each approximate one. |
| How do you stop double charges? | An idempotency key. | Puts a unique constraint on `(customer_id, idem_key)` underneath it, explains that a read-then-write check in application code loses the race, and returns the stored result on retry. |
| How do you change this schema with no downtime? | Add, dual-write, backfill, switch reads, validate, drop. | States that dual-write must precede the backfill and why, notes that only step 6 is irreversible, and raises the `ACCESS EXCLUSIVE` lock queue as the way an instant DDL still causes an outage. |
| How do you delete a user's data? | Hard delete in the source and cascade to the projections. | Enumerates the stores, handles the append-only log with crypto-shredding or short retention, names the backup retention, and adds the orphan metric that proves the cascade worked. |
| How do you keep tenants apart? | A tenant filter in every query. | Puts the tenant in the key, says precisely what that blocks in SQL versus DynamoDB, adds a tenant-required data-access layer and row-level security with the `BYPASSRLS` and `FORCE` caveats, and keeps authorization as a separate check. |

Mistakes that cost points: one consistency level for the whole system; an idempotency check written in application code; a backfill that starts before dual-write; treating soft delete as erasure; and relying on a `WHERE tenant_id` convention as the only tenant boundary.

## Quick Reference

```text
consistency, per pattern
  linearizable      single object, real-time order
  serializable      transactions behave as if serial
  (different guarantees; one does not imply the other)
  read-your-writes / monotonic / bounded staleness / eventual / approximate

mechanism per invariant, cheapest first
  unique constraint        uniqueness, idempotency keys   (below your code: use it)
  idempotency key          retry safety                   (a unique constraint underneath)
  optimistic lock          version column, rare conflicts
  conditional write        single-key compare-and-set
  transaction              invariants spanning rows
  reservation with TTL     seats, carts, leases
  ledger                   money: append, derive the balance
  reconciliation           finds drift; prevents nothing

time
  created_at  insert time        updated_at  last change
  event_time  when it happened   <- analytics uses this one
  DynamoDB TTL deletes in the background, possibly a day late: filter on reads

deletion
  soft  reversible, still present, not erasure
  hard  cascade to search, caches, warehouse, other services, or it comes back
  log   crypto-shred (delete the per-user key) or keep retention short
  state how backups are covered

online schema change
  add -> dual-write -> backfill -> switch reads -> validate -> drop
  dual-write BEFORE backfill, always
  only the drop is irreversible
  lock_timeout on migration sessions: a waiting ALTER queues every later query

tenancy
  tenant in the key is structural; a WHERE clause is a convention
  SQL:       the composite key does not reject a query missing the tenant
  DynamoDB:  Query/GetItem require the partition key; Scan still crosses tenants
  Postgres RLS: watch BYPASSRLS, and the owner unless FORCE ROW LEVEL SECURITY
  still authorize every request. the key is not permission
  noisy tenant: quotas + tenant-aware partition key + dedicated capacity
```

## Related Notes

- [Access Patterns and Keys](01-access-patterns-and-keys.md): the keys, including the hash-versus-range choice that decides whether a tenant is isolated or concentrated.
- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md): the copies that deletion has to reach and that reconciliation measures.
- [Worked Key Designs](04-worked-key-designs.md): these decisions applied to eight products.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): what each isolation level actually permits.
- [Concurrency Control](../06-consistency/02-concurrency-control.md): the mechanisms in section 2, in depth.
- [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md): the retry-safety pattern end to end.
