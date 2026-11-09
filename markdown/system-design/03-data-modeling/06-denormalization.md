# Denormalization

The schema from [Normalization](05-normalization.md) gives every fact one owner, and the order history page reads it with one join: an index range scan on `orders(customer_id, created_at DESC)` plus about 50 lookups into `order_items`. One database serves that comfortably.

Three things change and it stops being comfortable. The page gets popular, so the same query runs 2,000 times a second and becomes roughly 100,000 index lookups per second. Orders, products and customers move into different services, so each join turns into a network call with its own latency and its own failure mode. And the page itself stops changing, which means the shape of the answer is now stable enough to be worth storing.

At that point you store the answer instead of computing it, and every anomaly from the previous note comes back, because you have just created a second place where a fact lives. This note is about doing it anyway, deliberately: which technique to reach for first, which copies are safe by construction, and what a copy needs before it is allowed to exist.

## 1. The test before any copy: snapshot or duplicate

The anomalies make it tempting to treat every repeated value as a defect. The real test is narrower, and you have already seen it work:

```text
products.current_price         -> what does this product cost today?
order_items.price_at_purchase  -> what did this customer agree to pay on Jan 15?
```

Those are different questions, so there is no conflict and no maintenance. A **snapshot** became a new fact at the moment it was taken, and it has its own owner from then on. A **duplicate** answers the same question as its source, so both copies claim to be the same fact and one of them will eventually be wrong. `customer_name` copied onto every order row answers "what is this customer called now?", which is precisely what `customers.name` answers, so a rename has to change both.

| Copy | What it means | Safe? | Why |
|---|---|---|---|
| `price_at_purchase` from the product price | the price this customer agreed to pay | yes | it became a new historical fact at checkout |
| `product_name_at_purchase` from the catalog | the name printed on the receipt | yes | a snapshot of a different moment |
| `customer_name` on every order row | what this customer is called now | no | two places own one live fact |
| `order_total` on the order | the final charged amount | depends | safe if the order service owns it as a committed fact; risky as a cached sum of lines |
| `order_history_by_customer` table | a read shape | depends | safe if it is labelled derived and can be rebuilt |

For every copy you are about to create, answer four questions. Is it authoritative or derived? Is it a historical snapshot or a live value? Who repairs it when it drifts? Can it be rebuilt from the source? A copy without those four answers will drift, and nobody will own the drift.

When the copy is derived, write its contract before you build it:

```text
This copy exists so that given _____, we can return _____
ordered by _____ within _____ ms, while tolerating _____ of staleness.
```

For the order history read model:

```text
This copy exists so that given customer_id, we can return the last 50 orders
ordered by created_at DESC within 50 ms, while tolerating a few seconds of lag.
```

If you cannot fill that in, you do not yet know what you are building, and the copy will be shaped by whichever page is written first.

## 2. Reshaping without copying anything

Before creating a second owner for a fact, exhaust the options that create none. These change how bytes are laid out, the database maintains them inside the same transaction as the write, and no pipeline exists to lag or break. They are the cheapest things on the list and the most often skipped.

**Vertical splitting.** Move wide, rarely read columns, such as product descriptions or audit JSON, into a side table with the same key. The hot path then reads narrow rows and the detail page pays one extra lookup. This is a lossless decomposition in the sense of the previous note, used to cut I/O rather than redundancy.

**Horizontal partitioning.** Split rows by date, tenant or region so a query scans one partition. With `orders` partitioned by month, "this customer's recent orders" touches one or two partitions, and deleting old data becomes a partition drop instead of a mass `DELETE` that bloats the table.

**A covering index.** Carry extra columns in the index so the query is answered without touching the table at all:

```sql
CREATE INDEX idx_order_history ON orders (customer_id, created_at)
  INCLUDE (order_status, order_total);
```

The `INCLUDE` columns, available in PostgreSQL 11 and later and in SQL Server, live in the index leaves without being part of the search key and without counting towards uniqueness. This is genuinely a copy, since the values exist in both the table and the index, and it is a safe one: the database writes both in the same transaction, so it costs write amplification and index size rather than correctness. In PostgreSQL an index-only scan still has to check the table for pages that vacuum has not yet marked all-visible, so a frequently updated table gets less of the benefit than the plan suggests. See [Composite and Covering Indexes](08-composite-and-covering-indexes.md).

> [!TIP]
> Try the covering index before building a read model. It often makes the join fast enough, and the database keeps it consistent for you. A read model that could have been an index is a pipeline you will operate for years.

These three help when the problem is I/O or scan width. They do nothing when the problem is that the join crosses a service boundary, which is where real copies start.

## 3. Copying one attribute to where it is read

The next step up copies single values next to the thing they are read with, removing one join per copy. Each one needs a propagation rule, and the snapshot test from section 1 decides whether it needs one at all.

**Lookup table flattening.** Store `status = 'SHIPPED'` rather than `status_id = 3` joined to a status table. Safe when the value set is small and stable, with a `CHECK` constraint or an enum type taking over the guard duty the foreign key was doing.

**Mirrored columns.** Copy a parent attribute into a child that is always read with it, such as `orders.customer_email` copied from `customers` so that shipping notifications skip a join. A mirror is a duplicate, not a snapshot, so unlike `price_at_purchase` it has to follow its source. Every mirror needs an answer to "what updates this when the source changes?", and a mirror without one is a drift incident with a delay fuse.

**Document embedding.** Nest child rows inside the parent, as an `items` array in a MongoDB order document or a JSONB column in PostgreSQL, so that parent and children read and write as one unit. This is right when the children have no life outside the parent, as order lines do not. It is wrong when they do: embedding the full product into every order copies the catalog into millions of documents, and the next price correction has to find all of them.

**Hierarchy flattening.** A tree stored as parent pointers costs one join per level, or a recursive query. Store the traversal instead, as a materialized path such as `category_path = 'sports/running/shoes'` that is searchable by prefix, or as a closure table with one row per ancestor-descendant pair. Reads get cheap and moving a subtree gets expensive, which suits hierarchies that rarely change.

## 4. Copying a whole answer

The largest copies store the result of a query, so that a read becomes a lookup. Everything in this group except the pre-computed column written in the same transaction needs the propagation machinery in section 5.

**A read model, or projection.** A table built for one page or API response. Its schema follows a read shape rather than an entity, which is the point and also the commitment: when the page changes, the projection changes with it.

```text
order_history_by_customer
| customer_id | created_at | order_id | order_status | items                                        | total |
|-------------|------------|----------|--------------|----------------------------------------------|-------|
| C-9         | 2024-03-01 | O-1003   | DELIVERED    | [{P-3, "Carbon Spike", qty:1, price:$40}]    | $40   |
| C-9         | 2024-01-15 | O-1001   | DELIVERED    | [{P-1, "Acme Trail Shoe", qty:1, price:$20}, | $90   |
|             |            |          |              |  {P-2, "Foam Runner", qty:2, price:$15},     |       |
|             |            |          |              |  {P-3, "Carbon Spike", qty:1, price:$40}]    |       |
```

The page becomes one range read by `customer_id` ordered by `created_at`, with no join and no cross-service call. The cost has moved to the write side, where it is now your responsibility rather than the query planner's.

**A pre-computed column.** A derived value stored beside the data it comes from, such as `orders.order_total` instead of summing `order_items` on every read. Compute it in the same transaction as the lines and there is no lag window at all, which makes this the cheapest member of the group.

**A counter cache.** A pre-computed count, such as `products.review_count` instead of `COUNT(*)` over reviews. Increments drift under retries and races unless the update is atomic and in the same transaction as the thing it counts, so `SET review_count = review_count + 1` travels with the review insert. Schedule a periodic recount anyway, because the one path you did not think of is the one that drifts.

**A summary or rollup table.** Pre-aggregated rows at a coarser grain, such as `daily_sales(sale_date, product_id, units_sold, revenue)`: one row per product per day instead of one per order line. It is stale by design, since yesterday's rows are final and today's are still accumulating, so the staleness belongs in the contract rather than in a footnote.

**A materialized view.** A stored query result the database maintains from a declared definition. In PostgreSQL, `REFRESH MATERIALIZED VIEW` recomputes and replaces the entire contents, and there is no built-in incremental refresh. `REFRESH ... CONCURRENTLY` keeps reads working during the refresh, and it requires a unique index on the view with plain column names and no `WHERE` clause, runs slower than a plain refresh, and allows only one refresh at a time per view. Other engines maintain some views incrementally or synchronously, so check yours. You write less code and give up control of refresh timing and cost.

**An external read store.** The read model lives in another system: Elasticsearch documents built from products, categories and inventory, or Redis holding a rendered payload keyed by query shape. There is no shared transaction with the source, so an outbox or CDC path is mandatory rather than advisable.

**Fan-out on write.** The write is copied once per reader rather than once per query shape, as a new post inserted into each follower's timeline. Write cost grows with audience size, which is why real systems cap it with a threshold and switch large accounts to read-time merge; [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md) works the arithmetic.

### Which one to reach for

Sorting the techniques by who keeps the copy correct, and by how long the copy can disagree with its source, puts them in a usable order.

![Four ways a copy is maintained, ordered by the size of the lag window](assets/denormalization/02-copy-maintenance.svg)

| Technique | Lag | Maintained by | Write cost | Use when |
|---|---|---|---|---|
| Covering index | none | the database | one more index entry per write | a query needs a few extra columns |
| Partitioning, vertical split | none | the database, with no copy | none extra | scans touch a subset of rows or columns |
| Pre-computed column, counter cache | none, if every writer follows the rule | your transaction | one more column write | the value derives from rows in the same database |
| Mirrored column | none in the same transaction, otherwise pipeline lag | your code | one write per mirror per source change | a parent attribute is read with every child |
| Materialized view, rollup | up to one refresh interval | the database or a job | full or partial recompute | aggregates where minutes of staleness are fine |
| Read model, external store | seconds | a projector | one write per view per event | a hot, stable read shape, or data across services |
| Fan-out on write | seconds to minutes | fan-out workers | one write per follower | many readers per writer, with a bounded audience |
| Star schema, one big table | minutes to a day | ETL or a stream job | batch | scans, grouping, history |

Work down that table rather than across it. The first four cost you a line of SQL or a transaction; the last four cost you a pipeline to operate, a lag budget to defend, backfill tooling and drift monitoring. Denormalization pays when the read savings exceed that operating cost, and while access patterns are still moving or the system is small, the normalized model with good indexes is cheaper to run and far easier to reason about.

## 5. Getting the copy updated without losing writes

Once a read model exists, one checkout writes to more places than the two source tables:

```text
Checkout write --> Source tables (orders, order_items)
                      |
                      +--> CDC / event stream
                                +--> order_history_by_customer  (read model)
                                +--> search index
                                +--> support dashboard cache
                                +--> analytics pipeline
```

Every arrow is a cost and a failure point: write amplification, projection lag, drift between source and copy, a backfill before any new view can launch, a rebuild after a projector bug, events arriving out of order so a delayed PAID moves a SHIPPED order backwards, and partial writes where the source commits and the copy does not.

The simplest design writes each store from the request handler, and it does not work:

```python
# Not atomic, not safe to retry
write_orders(order)
write_order_items(items)
write_order_history_cache(order, items)   # if this fails, the cache is stale
```

A crash between those lines leaves the stores disagreeing, and nothing anywhere records that the third write is still owed. No amount of retry logic in that function fixes it, because the process that would do the retrying is the one that died.

The fix puts a durable log between the source and every copy:

1. Write the source tables in one transaction.
2. Record the change durably in the same transaction, as an outbox row, or capture it from the database log with CDC.
3. A projector reads the log and updates each derived view idempotently.
4. A reconciliation job compares each derived view against the source on a schedule.

![The order-history read model fed from an outbox through a log and a projector](assets/denormalization/03-derived-view-pipeline.svg)

Follow `OrderShipped` for `O-1001` through the figure. The checkout service commits the status change and the outbox row `E-77`, carrying version 3, in one transaction. The relay appends the event to `orders.events` at offset 42, in the partition chosen by `order_id`. The projector checks that `E-77` is new, checks that version 3 is newer than the stored version 2, and upserts the read-model row. The page's next range read shows SHIPPED. If any process crashes anywhere along that path, the event is still in the outbox or in the log, and the two checks make the retry harmless.

Those checks are three separate defences, and each one covers a failure the others do not.

**Durable input.** If the projector crashes, the event has to still exist, which is what the outbox row written in the source transaction guarantees. If the source changed, the projector can always learn about it later. See [Messaging and Streams](../08-async/01-messaging-and-streams.md).

**An idempotent projector.** Processing the same event twice must reach the same final state, because at-least-once delivery means it will happen:

```python
# Bad: appends on every delivery
on OrderCreated:
    append_to_history(order)

# Good: upsert keyed by entity; skip events already applied
on OrderCreated(event_id, order_id):
    begin transaction
        if already_processed(event_id):
            return
        upsert_history(order_id, order)
        mark_processed(event_id)
    commit
```

> [!WARNING]
> Record the `event_id` in the same transaction as the upsert. Split them into two writes and a crash in between either applies the event twice or marks it done without applying it, and the second one is silent.

An upsert keyed by `order_id` that writes absolute values is idempotent on its own and needs no dedupe table. Increments, appends and counters do need one, which is another reason to prefer absolute values in a projection.

**Versioned writes.** The view must reject an older fact that arrives after a newer one:

```python
if incoming_version > stored_version:
    apply_update()
else:
    pass  # stale event, ignore it
```

The version has to come from the source, as a per-row counter incremented on every change or as the log position of the change, and never from the projector's clock. Without it, a delayed PAID event overwrites SHIPPED and the order's status walks backwards in the UI.

Then monitor two numbers. **Lag**, measured from log offsets or event timestamps, answers how far behind the view is. **Drift**, measured by sampling source rows and recomputing the expected view row, answers whether the view still agrees with the source. Lag without drift means you are slow; drift without lag means the projector is wrong.

## 6. Rebuilding a derived view

A derived view has to be rebuildable, and the rebuild has to work while live changes keep arriving. Getting the order of operations wrong here is the most common way a migration quietly loses rows.

![A rebuild timeline: live projection first, then backfill, then comparison and cutover](assets/denormalization/04-rebuild-timeline.svg)

1. Create the new view, empty.
2. Start the live projector into it, and record the log position P where it began.
3. Backfill from the source tables in batches, through the same idempotent, versioned upsert.
4. Shadow-read the old and new views and compare the results.
5. Move traffic to the new view gradually.
6. Keep reconciliation running, and remove the old view after a quiet period.

Starting the live projection before the backfill is what closes the gap. Every change after P reaches the new view through the log, and every row that existed before the backfill read it reaches the view through the backfill. The two ranges overlap on purpose, so one key can be written by both paths, and the version check decides the winner: in the figure, the backfill reads `O-1001` at version 2, the live projector writes version 3, and the backfill's later write of version 2 is rejected.

> [!WARNING]
> Backfill first and start the projector "from now" and every change made during the backfill falls into neither path. Those rows stay wrong until the next time something touches them, and nothing in the system reports it.

If you cannot rebuild a derived view, it is not derived. It has become a second source of truth, and it now needs the backups, the change control and the care that a source of truth gets. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) walks the rebuild through with code.

## 7. The analytics shapes, where the rules change

Everything so far assumed concurrent writers and an invariant to protect. Analytics has neither, and the model changes accordingly.

The checkout system is OLTP: it records business events as they happen, stays correct under concurrent writes, and reads mostly by point lookup or small join. Analytics asks a different kind of question entirely, such as revenue by product category and region last quarter, or average order value by month split between first-time and repeat buyers. Those scan millions of rows, group them and aggregate, and a model built for single-row writes serves them badly.

So warehouses denormalize on purpose into a **star schema**: a fact table at a declared grain, joined to wide flat dimension tables.

```text
fact_sales
| date_key | product_key | customer_key | quantity | revenue |
|----------|-------------|--------------|----------|---------|
| 20240115 | 1001        | 9001         | 1        | $20     |
| 20240115 | 1002        | 9001         | 2        | $30     |
| 20240115 | 1003        | 9001         | 1        | $40     |
| 20240301 | 1003        | 9001         | 1        | $40     |

dim_product
| product_key | product_name    | category | brand |
|-------------|-----------------|----------|-------|
| 1001        | Acme Trail Shoe | Running  | Acme  |
| 1002        | Foam Runner     | Running  | Acme  |
| 1003        | Carbon Spike    | Running  | Velo  |
```

The first three fact rows are the three lines of `O-1001` and the fourth is `O-1003`. Brand and category sit directly in `dim_product` rather than in tables of their own, because dimensions are small and one join per dimension is the whole query budget.

The update-anomaly argument from the previous note does not apply here, and it is worth being precise about why rather than treating the warehouse as an exception. The anomaly needs many concurrent writers of the same fact. A warehouse is loaded by one ETL process, and every row can be reloaded from the OLTP source, so the condition that makes repetition dangerous is absent.

The live-versus-historical question does come back. If a customer moves from California to Texas, which region do their past purchases belong to? Usually the region at the time of purchase, and warehouses handle that with **slowly changing dimensions**. Type 1 overwrites the attribute in place and loses the history, so past facts appear to have always had the new value. Type 2 adds a new dimension row with a new surrogate key, effective and expiry dates and a current-row flag, so old fact rows keep pointing at the old key. Type 2 is why `customer_key` is a surrogate separate from the OLTP `customer_id`: one customer can have several dimension rows over time. It is the receipt pattern again, with the fact row keeping the attribute value from event time.

**One big table** goes further and joins everything in advance, one row per fact with every attribute inline. Columnar engines read only the columns a query names, so the width costs little, and analysts query one table without learning the model. A late dimension change means rewriting fact rows, so this usually sits downstream of a star schema as a serving layer rather than replacing one.

| Workload | Optimizes for | Typical shape |
|---|---|---|
| OLTP | correct writes, point reads, transactions | normalized tables, or carefully bounded aggregates |
| Read API | low latency on known access paths | indexes, caches, materialized views, read models |
| Analytics | large scans, grouping, historical reporting | fact tables, wide dimensions, summaries |

<details><summary>Check yourself: a teammate adds <code>orders.customer_email</code> so notifications skip a join, and updates it from the rename endpoint. What do you change?</summary>
Two things. First, decide which fact it is (section 1): if notifications should go to the customer's current address it is a mirror and must follow the source, and if it should record the address the order was confirmed to then it is a snapshot and must never change. Assuming it is a mirror, the problem is the second writer: request code is updating a copy, so a crash between the two writes leaves a permanent disagreement. Move the update to a consumer of the rename event, with an idempotent versioned upsert, and add the copy to reconciliation.</details>

<details><summary>Check yourself: the order history read model is three hours behind after an incident. Lag is falling and drift is zero. Do you rebuild?</summary>
No. Zero drift with falling lag means the projector is correct and catching up, so a rebuild would add load to a system that is already recovering and change nothing about the end state (section 5). Let it drain, and protect the reads that cannot tolerate the delay by routing them to the source, which is the read-your-writes case. Rebuild when drift is non-zero, because that means the projector wrote wrong rows and no amount of catching up corrects them.</details>

## Incidents

### An order's status moves backwards in the UI

Signal: a status going from SHIPPED back to PAID in the read model while the source table shows SHIPPED.

<details><summary>Cause and fix</summary>An out-of-order event applied without a version check (section 5), usually after a retry or a partition change. Add a source-supplied version to every event and reject any version not newer than the stored one. Track the count of rejected stale versions, since a spike there means something upstream is reordering.</details>

### A projection has been wrong for weeks and lag is zero

Signal: reconciliation reports mismatches while the projector is fully caught up.

<details><summary>Cause and fix</summary>Lag and drift are different measurements and this is drift (section 5): a projector bug, a missed event, or a manual edit to the view. Catching up cannot repair it, because the wrong rows are already written. Fix the projector, then rebuild the view through the procedure in section 6.</details>

### A rebuild finishes and some rows are still stale

Signal: shadow-read comparison showing mismatches confined to rows that changed during the rebuild window.

<details><summary>Cause and fix</summary>The backfill ran before the live projector started, so changes made during the backfill reached neither path (section 6). Start the live projector first and record its log position, then backfill through the same versioned upsert, so the two ranges overlap and the version check resolves the conflicts.</details>

### A counter is slightly wrong and keeps getting worse

Signal: `products.review_count` drifting from `COUNT(*)` over reviews, always in one direction.

<details><summary>Cause and fix</summary>A non-atomic increment, or one applied outside the transaction that inserts the review, so retries double-count and failures under-count (section 4). Move the increment into the same transaction as the insert, make it atomic, and schedule a recount to catch whatever still escapes.</details>

### One partition of the event stream stops moving

Signal: lag climbing on a single partition while the others are healthy; the same offset erroring repeatedly.

<details><summary>Cause and fix</summary>A poison event that always fails, blocking everything behind it in that partition. Bound the retries, move the event to a dead-letter queue with a named owner, and alert. A dead-letter queue nobody owns is a way of deleting data slowly.</details>

## What this does not solve

**The correctness of a derived view.** A derived view holds whatever the source held, transformed by whatever the pipeline did to it, and it lands after the write that caused it. Eventual consistency names that ordering, and a read that must see the user's own write goes to the source, or uses a version check.

**The projector.** An outbox makes the event durable, so no change is lost between the write and the consumer. The projector is separate code reading those events, and a bug in it writes wrong rows just as durably. Section 5's reconciliation job is how you find them.

**A snapshot taken from a wrong value.** A snapshot records one value at one moment on purpose, and nothing later updates it. If checkout copied the wrong price, the receipt keeps the wrong price, and fixing that is a business correction, meaning a new ledger entry, rather than a re-sync.

**The normalized model underneath.** Denormalization adds copies above the normalized model and leaves it in place. When two copies disagree, the source is what you rebuild from, so a system with no clear source has nothing to rebuild from.

**Fail open or fail closed, per copy:**

| Copy | When it is stale or unavailable | Why |
|---|---|---|
| Search index, feed, recommendations | fail open: serve the stale copy | discovery tolerates minutes of lag |
| Order history page | fail open with a freshness limit, and read the source for the order just placed | users check the order they just made |
| Price and inventory at checkout | fail closed: validate against the source, reject if unreachable | a wrong answer costs money or oversells stock |
| Account balance for a withdrawal | fail closed: compute from the ledger in the same transaction | the projection may lag behind a debit |

## Interview Use

Raise this the moment a read gets hot or crosses a service boundary, and raise the cost in the same breath. An interviewer who hears "add a read model" without hearing "and here is who maintains it" has learned the wrong thing about you.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| This page is slow. What do you do? | Proposes a denormalized read model. | Tries the covering index and the partition first, says why they are cheaper, and moves to a projection only when the join crosses a service boundary or the read shape has stabilized. |
| Is copying the product name onto the order a violation? | Says it depends on the meaning. | Applies the snapshot-versus-duplicate test explicitly, and notes that the snapshot needs no maintenance while the mirror needs a propagation rule and a reconciliation job. |
| How do you keep the read model in step? | An event consumer updates it. | Names the outbox or CDC for durability, the idempotent upsert with the `event_id` recorded in the same transaction, and the source-supplied version that rejects out-of-order events. |
| How do you rebuild it? | Replays from the source. | Starts the live projector first and records the log position, backfills through the same versioned upsert, shadow-reads before cutover, and explains what breaks if the order is reversed. |
| Why does the warehouse denormalize if normalization is right? | Says analytics is different. | States the condition that makes repetition dangerous, many concurrent writers of one fact, and shows it is absent in a single-ETL warehouse that can be reloaded, then handles history with a type 2 dimension. |

Mistakes that cost points: proposing a read model before trying an index; a dual write from the request handler; a projection with no version check; backfilling before starting the projector; and a copy with no named owner for its drift.

## Quick Reference

```text
before any copy
  snapshot   became a new fact at a moment     -> no maintenance, never update it
  duplicate  answers the same question as the source -> needs a propagation rule
  write the contract: given ___, return ___ ordered by ___ in ___ ms,
  tolerating ___ of staleness. cannot fill it in -> do not build it

reach in this order
  1 no copy        vertical split, partitioning, covering index   (database, same txn)
  2 one attribute  flattened lookup, mirror, embed, path/closure  (one rule per copy)
  3 whole answer   read model, rollup, matview, external store, fan-out (a pipeline)
  4 analytics      star schema, one big table                      (ETL, batch)

the pipeline, and what each part defends
  outbox / CDC in the source transaction   the event survives a crash
  idempotent upsert, event_id in same txn  at-least-once delivery
  source-supplied version, reject stale    out-of-order delivery
  reconciliation on a schedule             projector bugs and manual edits
  monitor lag AND drift: slow is not the same as wrong

rebuild order (reversing it loses rows)
  create empty -> START LIVE PROJECTOR, record position P -> backfill
  -> shadow read -> shift traffic -> keep reconciling -> drop the old
  cannot rebuild it => it is not derived => it is a second source of truth

analytics
  star schema: fact at a declared grain + wide dimensions, one join each
  no update anomaly: one ETL writer, reloadable from OLTP
  SCD type 1 overwrites and loses history; type 2 adds a row and keeps it
```

## Related Notes

- [Normalization](05-normalization.md): the model these copies are built from, and the anomalies they risk reintroducing.
- [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md): the same copies seen from the key-design side, with fan-out and cache contracts.
- [Composite and Covering Indexes](08-composite-and-covering-indexes.md): the cheapest technique in section 2, in detail.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): the outbox relay and CDC.
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): the rebuild with code, and the failure catalogue.
