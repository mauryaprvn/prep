# Denormalization

The normalized order history selects the latest 50 orders for one customer, then reads every line of those orders. At three lines per order, a full page returns about 150 line rows. At 2,000 such pages/s, that is about 300,000 line rows/s. These are result rows. The plan determines the underlying scans and lookups. [Normalization](05-normalization.md)

Suppose profiling identifies repeated assembly and cross-service reads as the bottleneck. A prepared history row can carry one order and all the fields the page needs. This is **denormalization** when it deliberately stores facts already represented in the source. The normalized orders and lines still decide the recorded purchase. The new row needs an update, visibility, and rebuild contract.

## 1. Historical facts and live copies

Order `O-1001` records two separate lines for product `P-1`. The customer agreed to $20 on the first line and $18 on the second. A later catalog price change from $20 to $25 leaves those agreed amounts intact.

| Field | Question it answers | Maintenance |
|---|---|---|
| `order_items.unit_price_at_purchase` | What unit price did the customer accept on this line? | Store the historical fact at checkout. Apply corrections through the receipt policy. |
| `products.current_price` | What price does the catalog show now? | The catalog owns edits to the current offer. |
| `order_history.current_customer_name` | What does this customer call themselves now? | Refresh the copy after a source rename, or fetch the name from the source. |

A **historical snapshot** captures a value as part of a business event. Storing a second rendering of that receipt still makes the rendering derived from the recorded purchase. A **live copy** serves the same fact as its source and needs a rule for updates and correction.

For the running example, prepare the 50 newest orders for a supplied customer, ordered by `(created_at DESC, order_id DESC)`, with a p99 target of 50 ms. Suppose the UI targets source changes appearing within five seconds. When the copy is known to exceed that target, use an authoritative path for a recently placed order and show the older history with its age, if the product permits it. Authorization and checkout price decisions use their own guarantees.

## 2. Reducing work inside the database

Use a plan and a representative workload to find the expensive step. The order page already selects parent rows before reading lines, and the line primary key begins with `order_id`. A query that shows only order date and status can read the parent rows alone. A query that displays line contents still needs a join or a batched line read.

A **vertical split** moves a large, rarely displayed field into a side table with the same identity. For example, move audit details off the order page's main row. A selective query predicate can also let the database skip **horizontal partitions**, which hold different sets of rows. A date partition helps a date-bounded report. For a customer's latest page with no date predicate, qualifying rows may span many partitions.

A **covering index** copies selected fields into a database-maintained lookup. For the parent-only response, keep the same order and add the one payload field.

```sql
CREATE INDEX orders_history_summary
  ON orders (customer_id, created_at DESC, order_id DESC)
  INCLUDE (order_status);
```

The index can supply the parent fields to an index-only plan. PostgreSQL still checks the heap when its visibility map does not mark the page all-visible. The index increases storage and update work, and line data belongs to the line table. Compare actual heap fetches, line reads, and latency before adding an application-maintained projection. [PostgreSQL index-only scans](https://www.postgresql.org/docs/18/indexes-index-only-scans.html) · [Composite and Covering Indexes](08-composite-and-covering-indexes.md)

## 3. Moving one fact closer to a read

Use the smallest representation that removes the measured cost. If a status is a stable set of codes with no independent details, an order can store a code constrained by a check or enum. If status descriptions, translations, and display rules change independently, keep a separately maintained lookup.

A history row can carry the current customer name when the separate profile lookup proves expensive. The customer record still owns the name. In one database transaction, a bounded number of copies can update with the source. Across stores, use a captured commit, a rule for applying the change, and reconciliation. Check how many rows a rename touches. Saving a lookup on every page may be expensive if the copied value changes across thousands of orders. A shipping workflow that requires the latest destination must use an appropriately current read.

Embedding is a layout choice for owned children. An order document can contain a bounded array of its lines when they are owned and updated with the order. With that layout the array can be the sole stored set of lines. A line copied from an authoritative line table into a read document is a projection. Embedding the current catalog record adds the separate obligation to propagate changing catalog fields.

## 4. Preparing the whole order-history row

The prepared row represents one order. It contains all the lines needed for the page, their recorded unit prices, the order status and its subtotal. For the three lines from chapter 05, the subtotal is $20 + $18 + 2 × $15 = $68.

| Customer | Order position | Order status | Lines | Subtotal |
|---|---|---|---|---|
| C-9 | `(2024-01-15 09:00Z, O-1001)` | PAID | `1: P-1 × 1 @ $20`, `2: P-1 × 1 @ $18`, `3: P-2 × 2 @ $15` | $68 |

Use `order_id` as the stable projection identity in this example. Index the view by `(customer_id, created_at DESC, order_id DESC)` for pages. The customer and creation time are immutable here. In a tenant-scoped design, include authorized tenant scope in the lookup and in any identities that are only unique per tenant. If an update changes the route in a partitioned layout, remove the old placement as well as installing the new one. A retry must do that safely for the same source version.

For a single-database total, one transaction can change the line and recompute the affected summary under the order's concurrency guard. A counter follows the same idea. For example, increment a review count only when the unique review insert succeeds, in the same transaction. A retry of the same review adds zero. Count removals and correct known mismatches through a guarded recount.

| Maintenance choice | Use when | What to measure |
|---|---|---|
| Same-transaction summary | Source and derived fields share a transaction and the work is bounded. | Update cost, contention, and whether every mutation follows the protocol. |
| Scheduled materialized view or rollup | A periodic answer fits the read contract. | Age of the last usable source snapshot, refresh runtime, and failures. Late facts can require revising a previous period. |
| Continuous projection | A hot path needs rows shaped differently or reads across service ownership. | Source-to-read delay, extra storage and writes, repair effort, and behavior when the projector stops. |

A **materialized view** is a stored query result. A PostgreSQL `REFRESH MATERIALIZED VIEW` replaces its contents. The `CONCURRENTLY` option permits reads during refresh and requires an already populated view with an eligible unique index on plain columns covering all rows. The refresh schedule is one input to data age, alongside runtime and whether a refresh completes. Select a method by the cost and freshness measurements. [PostgreSQL materialized-view refresh](https://www.postgresql.org/docs/18/sql-refreshmaterializedview.html)

## 5. Applying committed changes without losing updates

The order service commits changes to the order and its lines. If the read model lives outside that transaction, the source commit must leave a durable input behind. Write an outbox row in the same transaction, or use change data capture (CDC) to read committed changes from a database log retained until capture. Assign a new order version in the source transaction for every projected change, including an edited or removed line. When a complete-state event is used, its payload describes the whole prepared order at that version.

![An order change passes from the source commit to the outbox, log, and guarded projection](assets/denormalization/03-derived-view-pipeline.svg)

Follow the version 3 shipment of `O-1001`.

1. The order transaction commits the new status, version 3, and outbox event `E-77`. If the request process stops, the event remains durable.
2. The relay publishes the event to the log, keyed by `order_id`, and receives a durable acknowledgment at offset 42. It then marks the outbox row published. A crash before that marker can publish the event again.
3. The projector applies the event using one atomic conditional insert or update keyed by `order_id`. It replaces the complete projected row only if the new source version exceeds the version stored for that identity.
4. After that durable result, the projector commits its progress. If it restarts before the progress commit, the same version is safe to apply again. With concurrent processing, advance only through the last handled prefix of each partition.

A relational projection can implement the condition with `INSERT ... ON CONFLICT (order_id) DO UPDATE ... WHERE EXCLUDED.source_version > stored.source_version`, where `stored` aliases the target table. The atomic comparison is important. Two workers that separately read a version and then write can let a slower worker overwrite a newer result. [Transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html) · [PostgreSQL conditional upserts](https://www.postgresql.org/docs/18/sql-insert.html#SQL-ON-CONFLICT)

A complete version 3 order contains the results of earlier committed changes. It can replace version 1 even if version 2 arrives later. Applying a partial payload has a different requirement. If version 2 changes the address and version 3 changes the status, dropping version 2 after applying the version 3 field leaves an old address. Apply deltas in the source's order with gap handling or fetch the complete source state at a known version. For an increment, an alternative is to claim a unique event ID and apply its delta in one target transaction, when those deltas can be applied in any order. A separate “already processed?” lookup cannot arbitrate competing workers.

Deleting an order removes it from visible results and records its deletion version in the same guarded application. The marker keeps an older full payload from re-creating it. Retain that protection through the allowed replay and restore horizon, or consult a durable delete registry during rebuilds. A full replacement also drops lines that are no longer present in that version's payload.

**Lag** measures progress or age, for example time since the oldest unapplied committed change. **Drift** measures incorrect results at comparable source versions. Recompute sampled order rows and compare their fields once the projection reaches the corresponding inputs. Keep access decisions and any reads that require the user's just-committed write on a path that meets those guarantees.

## 6. Rebuilding a derived view without resurrecting a deletion

The original view serves production while a replacement is prepared. As in product search, the source snapshot and retained change stream must cover the rebuild without a gap. The relay and projector can start applying changes while rows are copied, or they can catch up after the copy if the necessary changes remain retained.

![A source snapshot copy and a live delete race in the new order-history view](assets/denormalization/04-rebuild-timeline.svg)

1. Pair a consistent source snapshot with the exact source log boundary covered by the snapshot. Capture all later committed changes durably. Record how the downstream stream represents that boundary. [PostgreSQL logical-decoding snapshots](https://www.postgresql.org/docs/18/logicaldecoding-explanation.html)
2. Backfill through the same version guard used for live changes. For example, the snapshot contains `O-1001` version 3. During the copy, a live delete at version 4 leaves a marker in the new view. When the slow copy attempts version 3, the guard refuses it.
3. Confirm the backfill is complete and the new view has an applied prefix through a stated checkpoint for each stream partition. A higher observed offset does not establish that the earlier changes have finished. Validate order fields and deletion status at corresponding versions or an equivalent as-of boundary. Compare changes to the result shape separately.
4. Canary the new route within its freshness contract. Keep the old view current while it remains the rollback target. Retire it after the rollback window and keep whatever deletion history the remaining restore procedures require.

A stream that starts at “now” after a long copy can miss writes and deletes committed during that copy. A projector that starts early but advances its checkpoint past an unapplied write can lose it for the same reason. Where a source cannot reconstruct the intended state from its current data and retained history, identify the missing authoritative inputs before promising a rebuild.

## 7. Preserving history in analytics

Checkout needs a small current state and guarded writes. A revenue report reads many rows and groups them by date, product category, or customer region. A **star schema** uses a fact table for recorded events and dimension tables for their descriptive attributes.

Define the grain as one accepted order line in this example. Keep `(order_id, line_no)` unique through replay so the same purchase cannot double its contribution. The three lines of `O-1001` contribute $20, $18, and $30. Dimensions can carry wider attributes such as product category, brand, and customer region. Concurrent ingestion and late corrections still need explicit rules for keys, versions, and recomputing affected totals.

Suppose customer `C-9` moves from California to Texas on February 1 and reports must group purchases by region at the time of sale. A **Type 2 dimension** keeps a row for each effective period.

![A sale arrives in March. Its January 15 timestamp matches the California dimension row for C-9, key 9001. The Texas row starts February 1.](assets/denormalization/05-effective-time-dimension.svg)

The loader finds the unique interval where `valid_from <= sale_time < valid_until`, treating an open end as unbounded, and stores that dimension key on the fact. Validate that intervals for one customer do not overlap. Handle an unknown dimension explicitly, and re-evaluate affected facts if a late dimension correction changes the effective periods. Plan retention so you can answer the historical question. A **Type 1** policy overwrites an attribute in place and fits a report defined to group past sales by the currently recorded region. [Ralph Kimball on Type 2 dimensions](https://www.kimballgroup.com/2008/09/slowly-changing-dimensions-part-2/)

A wide reporting table can materialize the joins in advance. A columnar engine can skip many unused columns at read time. Changing a dimension can then require rewriting many fact rows, so compare scan savings with storage, refresh and repair costs.

<details><summary>A customer's change arrives after a March refresh, and it took effect in January. Why might the warehouse need to revisit previous fact rows?</summary>The effective interval determines the dimension key, independent of when the update arrived. A late change can split an interval, so resolve each affected fact at its sale time again and check that every fact lands in exactly one matching interval.</details>

## Incidents

### A shipped order reappears as paid

<details><summary>Check the source versions and target write rule</summary>Find the latest source version and the order of arrivals. If a delayed older event overwrote the row, put the version comparison and replacement in one atomic operation. Check whether events carry a full order or need in-order delta application before changing the guard.</details>

### One partition has stopped advancing

<details><summary>Find the first unapplied event</summary>Check the event, its retries and the projector logs. Isolate a repeatedly failing event for repair if required and track the resulting gap. A dead-letter queue can preserve the event for repair, but the partition must report the incomplete range until the affected state is repaired.</details>

### The projection is caught up but disagrees with the source

<details><summary>Compare the same inputs and versions</summary>Recompute the expected row, then inspect the event and projector output. Repair affected keys when the error is isolated. Use a guarded correction or rebuild if normal replay would reject the same source version. Monitor progress and drift independently.</details>

## Interview Use

| What changes | What to show |
|---|---|
| The page gets slower | The measured read step and whether a plan, narrower response, or prepared row removes that work. |
| A worker redelivers a change | The durable input, atomic application rule and point of progress commit. |
| The new schema must run alongside the old | The snapshot/stream boundary, retained deletes, parity check and rollback target. |
| A fact arrives late | The business event time, stable fact identity and dimension history needed to interpret it. |

## Related Notes

The parent-only history query showed how a database-managed access path can defer a copied read model. The next chapter examines when an index makes a read cheaper and what writes and maintenance pay for it. [Index Fundamentals](07-index-fundamentals.md)

- [Normalization](05-normalization.md) establishes ownership and grain for the purchase facts.
- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) works through index costs, fan-out, and cached visibility.
- [Derived Data: Failure Modes and Repair](../08-async/03-derived-data-failure-modes.md) expands the recovery procedures.
