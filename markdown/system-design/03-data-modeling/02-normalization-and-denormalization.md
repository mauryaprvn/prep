# Normalization and Denormalization

## The Receipt Isn't a Live Price Tag

A customer buys a pair of running shoes for $20. Here is what the order record looks like the moment checkout completes:

| order_id | customer_id | product_id | product_name    | quantity | price_paid | created_at           |
|----------|-------------|------------|-----------------|----------|------------|----------------------|
| O-1001   | C-9         | P-1        | Acme Trail Shoe | 1        | $20        | 2024-01-15 10:03 AM  |

Six hours later, the merchant updates the catalog price to $25:

```sql
UPDATE products SET current_price = 25 WHERE product_id = 'P-1';
```

Should the order row change? Of course not. The customer agreed to pay $20. That agreement is a historical fact that belongs to the order, not to the product catalog.

But in the flat table above, `price_paid` and `product_name` sit right next to `product_id`, which implies they belong to the product. They don't. There are two different facts that look like one:

```
products.current_price         = $25   (what the product costs right now)
order_items.price_at_purchase  = $20   (what Priya agreed to pay on Jan 15)
```

Same-looking number, completely different meaning. Normalization is not a war against repeated values. It is the discipline of putting each fact where its meaning cannot drift.

The same problem hits `product_name`. When the merchant renames "Acme Trail Shoe" to "Acme Trail Shoe V2":
- A product detail page should show the new name.
- An old receipt should keep the name the customer saw at checkout.

A flat order table cannot honor both. It can only store one value for the product name, and that value will either lie to the receipt or lie to the catalog.

The clean shape separates the concerns:

```sql
products (
  product_id    PK,
  current_name,
  current_price
)

orders (
  order_id      PK,
  customer_id,
  created_at,
  order_status
)

order_items (
  order_id                  FK → orders,
  product_id                FK → products,
  quantity,
  product_name_at_purchase,
  price_at_purchase
)
```

`products` owns the live catalog facts. `order_items` owns the historical purchase facts. The name and price were copied into the order item at checkout—not as bad duplicates, but as deliberate snapshots of a permanent record.

This is how every e-commerce receipt in the world works. The product price changes; your receipt does not.

The underlying split:

```
Live fact       → reflects the current state of something
Historical fact → preserves what was true at a specific moment
```

Before designing any table, ask which kind of fact each column represents. If you cannot answer that, you do not yet understand the column.

## Which Key Owns Which Fact

From the receipt example, a generalizable rule emerges: every fact belongs to the smallest key that determines it.

If you know a `product_id`, you can always find the product's current name and price. Those facts are determined by `product_id` alone.

If you know an `order_id`, you can find who placed the order and when. Those facts are determined by `order_id` alone.

If you want to know the quantity of a specific product in a specific order, you need both. `order_id` alone is not enough because one order can contain many products. `product_id` alone is not enough because the same product can appear in many orders.

```
product_id              → current_name, current_price
order_id                → customer_id, created_at, order_status
order_id + product_id   → quantity, price_at_purchase, product_name_at_purchase
```

Database theory calls these **functional dependencies**: if knowing X always lets you determine Y, then Y depends on X. In practice, it is the question: *"If I know X, can I always determine Y?"*

As a table:

| I know... | I can always find... | So this fact lives in... |
|-----------|----------------------|--------------------------|
| product_id = P-1 | current_name, current_price | `products` |
| order_id = O-1001 | customer_id, created_at, order_status | `orders` |
| order_id = O-1001, product_id = P-1 | quantity, price_at_purchase | `order_items` |

If you cannot state which key determines a column, you do not yet understand what that column means. That is where bad schemas begin.

A table often has more than one set of attributes that could uniquely identify a row. All of these are **candidate keys**. You pick one as the primary key; the rest become alternate keys enforced as UNIQUE constraints. This distinction matters because BCNF—the strictest of the commonly used normal forms—is formally defined in terms of candidate keys, not just the one you promoted to primary.

The choice of which candidate key to use as primary is the **surrogate vs natural key** decision. A **surrogate key** is generated with no business meaning—`user_id = 1001`, `order_id = UUID`. It never changes, which keeps foreign key references stable even as business data evolves. A **natural key** uses a real-world attribute—`email`, `(country_code, phone_number)`—which is readable and meaningful, but can change: a customer updates their email; a company changes its tax ID.

When a natural key changes, every table that holds it as a foreign key must also update. That creates the same multi-row update risk we saw with `customer_name` spread across `orders_flat`. Most production schemas use a surrogate as the primary key and enforce the natural key as a UNIQUE constraint on the side—stable references, correct business identity.

## Grain: One Row Per What

There is an `orders` table and an `order_items` table because they operate at different **grains**.

`orders` is one row per checkout event. `order_items` is one row per product line inside that checkout. If an order contains three products:

```
orders
| order_id | customer_id | created_at          | order_status |
|----------|-------------|---------------------|--------------|
| O-1001   | C-9         | 2024-01-15 10:03 AM | PAID         |

order_items
| order_id | product_id | quantity | price_at_purchase |
|----------|------------|----------|-------------------|
| O-1001   | P-1        | 1        | $20               |
| O-1001   | P-2        | 2        | $15               |
| O-1001   | P-3        | 1        | $40               |
```

Now suppose you collapse both grains into one flat table:

```
orders_flat
| order_id | customer_id | created_at          | order_status | product_id | quantity | price_at_purchase |
|----------|-------------|---------------------|--------------|------------|----------|-------------------|
| O-1001   | C-9         | 2024-01-15 10:03 AM | PAID         | P-1        | 1        | $20               |
| O-1001   | C-9         | 2024-01-15 10:03 AM | PAID         | P-2        | 2        | $15               |
| O-1001   | C-9         | 2024-01-15 10:03 AM | PAID         | P-3        | 1        | $40               |
```

The order-level columns (`customer_id`, `created_at`, `order_status`) are repeated on every item row. That is not just waste—it creates a structural problem. When the order ships and you update `order_status`:

```sql
UPDATE orders_flat SET order_status = 'SHIPPED' WHERE order_id = 'O-1001';
-- Must hit all 3 rows. What if one row is missed due to a timeout?
```

```
orders_flat (after partial update)
| order_id | customer_id | order_status | product_id | quantity |
|----------|-------------|--------------|------------|----------|
| O-1001   | C-9         | SHIPPED      | P-1        | 1        |
| O-1001   | C-9         | SHIPPED      | P-2        | 2        |
| O-1001   | C-9         | PAID         | P-3        | 1        |   ← missed
```

The database now says this order is simultaneously SHIPPED and PAID depending on which row you read. This is not a hypothetical edge case—it is what happens in production when an update touches 999 rows out of 1000.

The root cause: `order_status` is determined by `order_id` alone, but it is stored under a key of `(order_id, product_id)`. It is at the wrong grain.

**Rule: store each fact at the grain where it is true exactly once.**

`order_id` determines `order_status` → `order_status` lives in `orders`.
`(order_id, product_id)` determines `quantity` → `quantity` lives in `order_items`.

When you can name the grain, name the key, and name which facts belong at that grain, table boundaries stop feeling arbitrary.

## How a Flat Table Lies

Mixing facts at different grains produces three categories of failure. These are the classic **update, insert, and delete anomalies**.

### Update Anomaly

Customer C-9 (Priya Shah) changes her name to Priya Rao. If her name is copied into every order row:

```
orders_flat (before update)
| order_id | customer_id | customer_name | product_id |
|----------|-------------|---------------|------------|
| O-1001   | C-9         | Priya Shah    | P-1        |
| O-1001   | C-9         | Priya Shah    | P-2        |
| O-1002   | C-9         | Priya Shah    | P-4        |
| O-1003   | C-9         | Priya Shah    | P-7        |
```

An `UPDATE` hits the first three rows but times out before the fourth:

```
orders_flat (after partial update)
| order_id | customer_id | customer_name | product_id |
|----------|-------------|---------------|------------|
| O-1001   | C-9         | Priya Rao     | P-1        |   ← updated
| O-1001   | C-9         | Priya Rao     | P-2        |   ← updated
| O-1002   | C-9         | Priya Rao     | P-4        |   ← updated
| O-1003   | C-9         | Priya Shah    | P-7        |   ← missed
```

The database now has two current names for the same customer. The model allows disagreement about a fact that should have exactly one answer.

The fix: `customer_name` lives in a `customers` table keyed by `customer_id`. Update one row there; every join reflects it automatically.

### Insert Anomaly

A merchant adds a new product P-99 before anyone orders it. In a flat `orders` table, every row requires an `order_id`. There is no place to store a product without inventing a fake order:

```sql
-- Cannot do this cleanly:
INSERT INTO orders_flat (product_id, product_name, current_price)
VALUES ('P-99', 'New Shoe', 45);
-- order_id NOT NULL constraint fails
```

The table has created a false dependency: a product cannot exist until it has been ordered. That reverses the actual lifecycle. Products exist before orders. Customers exist before orders. Order items cannot exist before orders. Collapsing them into one table erases these boundaries.

### Delete Anomaly

A customer's only order is cancelled and deleted. That order contained the only row storing facts about product P-88:

```
orders_flat (before delete)
| order_id | customer_id | product_id | product_name | current_price |
|----------|-------------|------------|--------------|---------------|
| O-2001   | C-4         | P-88       | Velvet Kick  | $60           |   ← only row with P-88

DELETE FROM orders_flat WHERE order_id = 'O-2001';
-- P-88 now gone from the database entirely
```

Deleting an order accidentally destroyed catalog knowledge. With a separate `products` table, P-88 survives independently of whether any orders reference it.

---

The three anomalies share one root cause:

| Anomaly | What breaks | Root cause |
|---------|-------------|------------|
| Update  | Same fact gets two different values | Fact duplicated across rows at the wrong grain |
| Insert  | Cannot add one entity without fabricating another | Two entities collapsed into one table |
| Delete  | Removing one thing erases another | Lifecycles of two entities entangled |

Normal forms are systematic names for catching these mistakes before production does.

## Safe Copies vs Dangerous Copies

After seeing anomalies, it is tempting to conclude that all duplication is dangerous. That is too blunt.

The real question: does this copy pretend to be the same fact, or has it become a genuinely different fact?

`products.current_price = $25` and `order_items.price_at_purchase = $20` both hold a dollar amount, but they answer different questions:

```
products.current_price         → what does this product cost today?
order_items.price_at_purchase  → what did this customer commit to paying on Jan 15?
```

Different questions, different answers, no conflict. The copy was not a mistake—it was a snapshot that became its own permanent fact.

Now compare that to `customer_name` copied into every order row to avoid a join. Both copies answer the same question: *what is this customer's name right now?* When the customer renames themselves, both copies must change or the system contradicts itself.

| Copy | Meaning | Safe? | Why |
|------|---------|-------|-----|
| `price_at_purchase` copied from product price | The price this customer agreed to pay | Yes | It became a new historical fact at checkout time |
| `product_name_at_purchase` copied from catalog | The name shown on the receipt | Yes | Snapshot of a different moment in time |
| `customer_name` in every order row | "What is this customer called right now" | No | Two places claim to own the same live fact |
| `order_total` stored on the order | Final charged amount | Depends | Safe if the order service owns it as a committed fact; risky if it is just a cached sum |
| `order_history_by_customer` read table | Denormalized view for fast reads | Depends | Safe if it is labeled as derived and can be rebuilt from source |

When in doubt about a copy, answer these:
- Is it authoritative or derived?
- Is it a historical snapshot or a live value?
- Who repairs it when it drifts?
- Can it be rebuilt from the original source?

If you cannot answer those questions, the copy is hiding future pain.

## Source of Truth and Derived Views

Once a value exists in more than one place, the most important question is not where it is stored.

The question is: **which copy is allowed to define truth?**

For the product price, the product catalog is authoritative. For the purchase price, the order item is authoritative. For a customer order-history page that shows order status, product names, quantities, and totals in one shape, you might build a **derived read model**—but that model does not define truth. It reads from truth.

**Source of truth answers:**
- What is the real value right now?
- Who is allowed to change it?
- What invariants must always hold?

**Derived view answers:**
- What read pattern is this optimized for?
- How stale is it allowed to be?
- Can it be rebuilt completely from the source?
- What process updates it when the source changes?

The architecture:

```
Product catalog ──┐
                  ├──→ Change events / CDC ──→ order_history_by_customer ──→ Order history page
Orders DB ────────┘
```

If the read model is wrong, rebuild it from the source—not manually correct individual rows in place. That is the difference between a projection and a second source of truth.

A derived view must be able to complete this sentence:

```
This copy exists so that given _____, we can return _____
ordered by _____ within _____ ms, while tolerating _____ of staleness.
```

For an order history read model:

```
This copy exists so that given customer_id, we can return the last 50 orders
ordered by created_at DESC within 50ms, while tolerating a few seconds of lag.
```

If you cannot fill in that sentence, the copy probably should not exist.

## When to Denormalize

The normalized model:

```sql
products(product_id, current_name, current_price)
orders(order_id, customer_id, created_at, order_status)
order_items(order_id, product_id, quantity, product_name_at_purchase, price_at_purchase)
```

For a small system, serving the order history page with a join is straightforward:

```sql
SELECT o.order_id, o.created_at, o.order_status,
       oi.product_name_at_purchase, oi.quantity, oi.price_at_purchase
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.customer_id = 'C-9'
ORDER BY o.created_at DESC
LIMIT 50;
```

That works until one of these becomes a real problem:

1. **The read is hot.** Thousands of customers loading order history per second, each triggering this join.
2. **The data spans service boundaries.** Orders, products, and customers live in separate microservices. The "join" is now multiple network calls.
3. **The read shape is stable.** The page has been in production for two years and is not changing.

When all three are true, a denormalized read model earns its existence:

```
order_history_by_customer
| customer_id | created_at | order_id | order_status | items                                        | total |
|-------------|------------|----------|--------------|----------------------------------------------|-------|
| C-9         | 2024-03-01 | O-1003   | DELIVERED    | [{P-3, "Carbon Spike", qty:1, price:$40}]    | $40   |
| C-9         | 2024-01-15 | O-1001   | DELIVERED    | [{P-1, "Acme Trail Shoe", qty:1, price:$20}, | $70   |
|             |            |          |              |  {P-2, "Foam Runner", qty:2, price:$15}]     |       |
```

The page now does a single key lookup by `customer_id`, sorted by `created_at`. No join. No cross-service call. The shape already matches what the UI needs.

The tradeoff is on the write side.

### Denormalization Techniques

Read models and star schemas are the most visible forms of denormalization, but the category covers a range of techniques. They sort into four families by what gets duplicated:

| Family | What gets duplicated | Techniques |
|--------|---------------------|------------|
| **Precomputed answers** | The result of a query | Read model / projection, pre-computed column, counter cache, summary table, materialized view, external read store, fan-out on write |
| **Physical reshaping** | Nothing—same facts, different layout | Vertical splitting, horizontal partitioning, covering index |
| **Join elimination** | Individual attributes copied next to their consumers | Lookup flattening, mirrored columns, document embedding, hierarchy flattening |
| **Analytics shapes** | The whole model, restructured for scans | Star schema, one big table |

The family determines the maintenance burden. Precomputed answers need a pipeline. Physical reshaping needs none—the database maintains it. Join elimination needs a propagation rule per copied attribute. Analytics shapes need a batch or streaming ETL.

#### Precomputed Answers

These store the result of a query so reads become lookups. All of them need the propagation machinery from the next section: an owner, a durable event path, and a rebuild story.

**Read model / projection.** A table pre-assembled for one specific page or API response, like `order_history_by_customer` above. The defining property: its schema matches a read shape, not an entity. When the page changes, the projection changes with it.

**Pre-computed column.** A derived value stored next to the raw data it derives from: `orders.order_total` instead of summing `order_items` on every read. Cheapest of the family because the copy lives in the same row's transaction—compute it in the same `INSERT`/`UPDATE` and there is no lag window.

**Counter cache.** A pre-computed column specialized for counts: `products.review_count` instead of `COUNT(*)` over reviews. Worth naming separately because the failure mode is distinct—increments and decrements drift under retries and races unless the update is atomic (`SET review_count = review_count + 1` inside the same transaction as the review insert), and a periodic reconciliation recount catches whatever slips through.

**Summary / rollup table.** Pre-aggregated rows at a coarser grain than the source:

```sql
daily_sales(sale_date, product_id, units_sold, revenue)
```

One row per product per day instead of one per order item. Dashboards read this instead of scanning `order_items`. Usually maintained by a scheduled job or incremental aggregation, which means it is honestly stale—yesterday's rollup is final, today's is in flight—and the staleness contract should be explicit.

**Materialized view.** A summary table or projection the *database* maintains instead of application code. Same data shape, different owner: the view definition is declarative, and refresh is either on a schedule (`REFRESH MATERIALIZED VIEW`) or incremental where the engine supports it. The tradeoff is control—you get less code to write but also less say over refresh timing and cost.

**External read store.** The read model lives in a different system entirely: a search index (Elasticsearch documents built from `products` plus category and inventory data) or a cache keyed by query shape (Redis holding the rendered order-history payload). Everything about projections applies, plus cross-system consistency—no shared transaction, so the outbox/CDC path stops being optional. The Product Search example later works through this.

**Fan-out on write.** The write is duplicated per *reader* rather than per query shape: publishing a post inserts one row into each follower's feed timeline. This is the extreme end of the family—write amplification scales with audience size, which is why real systems cap it (celebrities fan out on read instead). The Social Feed example later covers the hybrid.

#### Physical Reshaping

These change how bytes are laid out without creating a second copy of any fact. No propagation, no drift, no rebuild story—the database keeps them consistent transactionally. That makes them the cheapest wins and the ones to reach for first.

**Vertical splitting.** Move wide, rarely-read columns (product descriptions, audit JSON blobs) into a side table sharing the same key. The hot path reads narrow rows; the detail page pays one extra lookup. This is still a lossless decomposition—it just optimizes I/O instead of removing redundancy.

**Horizontal partitioning.** Split rows by date, tenant, or region so queries scan one partition instead of the whole table. `orders` partitioned by month means "this customer's recent orders" touches one or two partitions, and dropping old data is a partition drop instead of a mass delete.

**Covering index.** An index that carries extra columns so the query never touches the table:

```sql
CREATE INDEX idx_order_history ON orders (customer_id, created_at)
  INCLUDE (order_status, order_total);
```

This *is* a denormalized copy—the same values now live in the heap and the index—but the database maintains it synchronously, so it costs write amplification without costing correctness. Often a covering index makes the join fast enough that a read model is unnecessary; check this before building a pipeline.

#### Join Elimination

These copy individual attributes to where they are read, removing a join at the cost of a propagation rule per copy. The Safe Copies vs Dangerous Copies distinction earlier is the governing test for every one of them.

**Lookup table flattening.** Store `status = 'SHIPPED'` instead of `status_id = 3` joined to a status table. Safe when the value set is small and effectively frozen; a `CHECK` constraint or enum type replaces the foreign key as the guardrail.

**Mirrored columns.** Copy an attribute from a parent table into a child that is read with it: `orders.customer_email` copied from `customers` so shipping notifications skip a join. Unlike `price_at_purchase` (a snapshot that *should* freeze), a mirror is supposed to track the source—so every mirror needs an answer to "what updates this when the source changes?" A mirror without that answer is a dangerous copy waiting to be discovered.

**Document embedding.** Nest child rows inside the parent record: the `items` array inside an order document in MongoDB or a JSONB column in Postgres. The parent and children now read and write as one unit, which is exactly right when children have no life outside the parent (order items) and exactly wrong when they do (products embedded per order would duplicate a product into millions of documents). The NoSQL section develops this.

**Hierarchy flattening.** Trees are miserable to query normalized (recursive joins per level), so denormalize the traversal: a materialized path (`category_path = 'sports/running/shoes'`, prefix-searchable) or a closure table (one row per ancestor–descendant pair). Moving a subtree now rewrites many rows—cheap reads purchased with expensive restructures, fine for hierarchies that rarely change.

#### Analytics Shapes

These restructure the whole model for scan-heavy workloads, maintained by ETL from the OLTP source rather than by transactional writes.

**Star schema.** A fact table at a declared grain (one row per order item sold) surrounded by wide, flat dimension tables (`dim_product`, `dim_customer`, `dim_date`). Dimensions are deliberately denormalized—brand and category live directly in `dim_product` rather than in their own tables—because dimension tables are small and one join per dimension is the budget. The OLTP vs Analytics section covers why the update-anomaly argument doesn't apply here.

**One big table.** Skip even the dimension joins: pre-join everything into a single wide table, one row per fact with every attribute inlined. Columnar engines only read the columns a query touches, so the width is nearly free, and BI users get a table they can query without understanding the model. The cost is rigidity—a late-arriving dimension change means rewriting fact rows—so this usually sits *downstream* of a star schema as a final serving layer, not instead of one.

Every technique carries the same core cost: any data that exists in more than one representation needs a clear owner, a propagation path, and a repair story. The families just change who pays—the database (reshaping, covering indexes, materialized views), your transaction (pre-computed columns, mirrors), or a pipeline you now operate (projections, external stores, analytics shapes).

## What Denormalization Actually Costs

With a read model in place, a single checkout event must do more than write to the source tables:

```
Checkout write ──→ Source tables (orders, order_items)
                      └──→ CDC / event stream
                                ├──→ order_history_by_customer  (read model)
                                ├──→ search index
                                ├──→ support dashboard cache
                                └──→ analytics pipeline
```

Each arrow is a cost and a failure point:

| Cost | What it means |
|------|---------------|
| Write amplification | One checkout writes to 4+ places instead of 2 |
| Projection lag | Read model may be seconds behind the source |
| Drift | Source and read model disagree; customer sees the wrong order status |
| Backfill | A new read model needs all historical data loaded before launch |
| Rebuild | After a bug, the entire read model must be recreated from source |
| Out-of-order events | A delayed PAID event arrives after SHIPPED; overwrites the status backward |
| Partial writes | Source succeeds, read model update fails; inconsistency until retry |

The naive approach:

```python
# Not atomic, not safely retryable
write_orders(order)
write_order_items(items)
write_order_history_cache(order, items)   # if this fails, cache is stale
```

The safe approach uses a durable event log so the projector can restart and catch up:

```
1. Write source tables in one transaction
2. Emit event to durable log (outbox in same transaction, or CDC from DB log)
3. Projector reads from log, updates derived views idempotently
4. Reconciliation job periodically checks derived views against source
```

Denormalization is worth paying for when the read savings (fewer joins, lower latency, no cross-service calls) exceed the operational burden (pipeline maintenance, lag budgets, backfill tooling, drift monitoring).

When that math does not work out—usually because access patterns are still evolving or the system is small—the normalized model with good indexes is almost always cheaper to maintain and easier to reason about.

## Normal Forms as Debugging Tools

Normal forms are not rules to memorize for their own sake. They are names for the types of dependency mistakes that produce anomalies.

Each form catches one more type of problem:

```
1NF → values are atomic (no hidden lists in a cell)
2NF → every non-key column depends on the whole key (not just part of it)
3NF → non-key columns depend on the key, not on each other
BCNF → every determinant is a candidate key
```

Here is each one shown with actual data.

### 1NF: One Value Per Cell

**Bad — multiple values hidden in one cell:**

```
| order_id | product_ids  | quantities | prices   |
|----------|-------------|------------|----------|
| O-1001   | P-1,P-2,P-3 | 1,2,1      | 20,15,40 |
```

Problems: you cannot index `product_ids` for lookups. Finding "all orders containing P-2" requires parsing every row. The three arrays must stay in sync in application code.

**Good — one row per item:**

```
| order_id | product_id | quantity | price_at_purchase |
|----------|------------|----------|-------------------|
| O-1001   | P-1        | 1        | $20               |
| O-1001   | P-2        | 2        | $15               |
| O-1001   | P-3        | 1        | $40               |
```

Each row is independently addressable, joinable, and indexable.

### 2NF: Depends on the Whole Key

2NF only applies when the primary key is composite—two or more columns together form the key.

In `order_items`, the key is `(order_id, product_id)`. Every non-key column should depend on *both parts*.

**Bad — order-level facts stored at the item level:**

```
order_items (problem version)
| order_id | product_id | created_at          | order_status | quantity | price_at_purchase |
|----------|------------|---------------------|--------------|----------|-------------------|
| O-1001   | P-1        | 2024-01-15 10:03 AM | PAID         | 1        | $20               |
| O-1001   | P-2        | 2024-01-15 10:03 AM | PAID         | 2        | $15               |
| O-1001   | P-3        | 2024-01-15 10:03 AM | PAID         | 1        | $40               |
```

`created_at` is the same for all three rows. It depends only on `order_id`, not on `product_id`. When the order ships:

```sql
UPDATE order_items SET order_status = 'SHIPPED' WHERE order_id = 'O-1001';
-- Must update 3 rows. If one is missed, the same order has two statuses.
```

**Good — order-level facts in the order table:**

```
orders
| order_id | customer_id | created_at          | order_status |
|----------|-------------|---------------------|--------------|
| O-1001   | C-9         | 2024-01-15 10:03 AM | SHIPPED      |   ← one update, always consistent

order_items
| order_id | product_id | quantity | price_at_purchase |
|----------|------------|----------|-------------------|
| O-1001   | P-1        | 1        | $20               |
| O-1001   | P-2        | 2        | $15               |
| O-1001   | P-3        | 1        | $40               |
```

### 3NF: Non-Key Columns Don't Determine Each Other

3NF says non-key columns should not derive from other non-key columns.

**Bad — zip code determines city and state inside the customers table:**

```
customers
| customer_id | name  | zip   | city          | state |
|-------------|-------|-------|---------------|-------|
| C-1         | Priya | 10001 | New York      | NY    |
| C-2         | Rahul | 10001 | New York      | NY    |
| C-3         | Asel  | 94102 | San Francisco | CA    |
```

The dependency chain:
```
customer_id → zip
zip         → city, state
```

`city` and `state` depend on `zip`, not directly on the customer. If the city name for zip 10001 is ever corrected, you must update two rows. Miss one and the same zip maps to two different cities.

**Good — separate the zip-to-city mapping:**

```
customers
| customer_id | name  | zip   |
|-------------|-------|-------|
| C-1         | Priya | 10001 |
| C-2         | Rahul | 10001 |
| C-3         | Asel  | 94102 |

zip_codes
| zip   | city          | state |
|-------|---------------|-------|
| 10001 | New York      | NY    |
| 94102 | San Francisco | CA    |
```

Update `zip_codes` once; both customers get the fix through a join.

### BCNF: Every Determinant Is a Candidate Key

Recall that a **candidate key** is any minimal set of attributes that could uniquely identify a row—a table can have more than one. BCNF is defined in terms of all of them, not just the one you chose as primary.

BCNF says: for every functional dependency X → Y, X must be a candidate key (or contain one).

The most common violation occurs when a non-key attribute can determine other attributes on its own:

```
room_bookings(student, subject, room)

{student, subject} → room    (student enrolled in a subject has an assigned room)
{room, subject}    → student (a room running a subject seats exactly one student)
```

Both `{student, subject}` and `{room, subject}` are candidate keys—fine so far. But suppose each subject is always held in the same room: `subject → room`. Now `subject` alone determines `room`, yet `subject` is not a candidate key. That is a BCNF violation: move `subject → room` into its own `subject_rooms` table.

One cost of pushing to BCNF: it can produce a decomposition where a functional dependency can no longer be enforced on a single table. Checking it would require joining two tables, which a UNIQUE constraint cannot do—only a trigger or application-level check can. **3NF always produces a dependency-preserving decomposition; BCNF does not.** This is why most production schemas stop at 3NF: it eliminates the most common anomalies while keeping every constraint enforceable on individual tables without joins.

### 4NF: Independent Multi-Valued Facts

BCNF handles functional dependencies—cases where knowing X always tells you exactly one Y. But a table can hold redundancy even in BCNF when the same key independently determines two *sets* of values.

Consider a course that can have multiple instructors and multiple textbooks, where the two sets have no relationship with each other:

```
courses
| course_id | instructor | textbook  |
|-----------|------------|-----------|
| CS101     | Prof A     | Book X    |
| CS101     | Prof A     | Book Y    |
| CS101     | Prof B     | Book X    |
| CS101     | Prof B     | Book Y    |
```

There are no functional dependencies—no single attribute determines another. The table is in BCNF. But it has 4 rows for 2 instructors and 2 textbooks because it encodes a Cartesian product of two independent one-to-many relationships. These are **multi-valued dependencies**: `course_id ↠ instructor` (a course maps to a *set* of instructors) and `course_id ↠ textbook` (a course maps to a *set* of textbooks), independent of each other.

The update anomaly returns: if Prof B drops the course, you must delete 2 rows. Miss one and the data is inconsistent.

4NF splits the independent relationships apart:

```
course_instructors              course_textbooks
| course_id | instructor |      | course_id | textbook |
|-----------|------------|      |-----------|----------|
| CS101     | Prof A     |      | CS101     | Book X   |
| CS101     | Prof B     |      | CS101     | Book Y   |
```

Adding or removing an instructor does not touch the textbooks table. Same information, no cross-product redundancy.

The smell: a table where the same key independently determines two sets of values that have no relationship with each other. Separate them.

### 5NF: When Two-Way Splits Are Not Enough

5NF (project-join normal form) handles an edge case that 4NF does not: a table that cannot be split losslessly into two tables but can be split into three or more.

This arises from **join dependencies**—constraints not expressible as functional or multi-valued dependencies. The classic scenario involves three-way relationships (suppliers, parts, projects) where knowing any pair of the three does not determine the third.

In practice, 5NF violations are rare enough that most production schemas never encounter one. Knowing it exists and what triggers it is enough for interviews; 4NF is the practical stopping point beyond BCNF for almost all real systems.

### Two Properties Every Table Split Must Have

When normalization decomposes a table into two, both properties below should hold. Violating either means the decomposition is incorrect regardless of which normal form it was targeting.

**Lossless decomposition** means joining the two resulting tables on their shared column must reproduce the original table exactly—no spurious rows, no lost rows. The practical test: the join column must be a candidate key in at least one of the two resulting tables. If it is not, the join will generate row combinations that never existed.

Example of a lossy split—the shared column `subject` is not a key in either half:

```
original
| student | subject | room  |
|---------|---------|-------|
| Alice   | Math    | R101  |
| Carol   | Math    | R103  |
| Bob     | Physics | R102  |

bad split: (student, subject) and (subject, room)
-- `subject` is not unique in either table

Joining back on `subject`:
| student | subject | room  |
|---------|---------|-------|
| Alice   | Math    | R101  |
| Alice   | Math    | R103  |   ← spurious: Alice was never in R103
| Carol   | Math    | R101  |   ← spurious: Carol was never in R101
| Carol   | Math    | R103  |
| Bob     | Physics | R102  |
```

The join manufactured rows that never existed. Information was destroyed.

**Dependency preservation** means every functional dependency from the original table can be enforced on one of the resulting tables without joining. If a constraint requires querying two tables together to verify, a UNIQUE constraint cannot enforce it—only a trigger or application-level check can, which is expensive and easy to miss.

3NF guarantees dependency preservation. BCNF does not. When a correct BCNF decomposition would make an important constraint unenforceable on a single table, 3NF is the practical compromise.

---

**Cheat sheet:**

| Form | Catches | Example smell |
|------|---------|---------------|
| 1NF | Multiple values in one cell | `product_ids = "P-1,P-2,P-3"` |
| 2NF | Fact depends on only part of a composite key | `created_at` in `order_items` |
| 3NF | Non-key column determines another non-key column | `zip → city` inside `customers` |
| BCNF | A determinant that is not a candidate key | `subject → room` when `subject` alone is not a key |
| 4NF | Two independent multi-valued facts in one table | `course_id ↠ instructor` and `course_id ↠ textbook` together |
| 5NF | Join dependency not reducible to two-table splits | Three-way supplier-part-project where no pair determines the third |

When a schema feels wrong, work through these in order:
1. Is any column storing a list where each element should be its own row? (1NF)
2. Does any column depend on only part of the composite key? (2NF)
3. Does any non-key column determine another non-key column? (3NF)
4. Does any determinant fail to be a candidate key? (BCNF)
5. Does the same key independently determine two unrelated sets of values? (4NF)

Then check the decomposition itself: can you reconstruct the original table by joining the pieces? Can every original functional dependency still be enforced on a single table without a join?

The forms are a diagnostic checklist, not a religion.

## NoSQL: Same Discipline, Fewer Guardrails

A common shortcut is to think: *SQL means normalized, NoSQL means denormalized.*

That is not how it works. The same questions about source of truth, grain, ownership, and repair apply in any system. What NoSQL changes is where you model the read shape and how explicitly you pay for it.

In a relational database, you start with normalized tables and add indexes:

```sql
CREATE INDEX idx_orders_customer_date ON orders(customer_id, created_at DESC);
```

A query for "last 50 orders by customer" uses the index and the query planner handles the join. The database hides the mechanics.

In DynamoDB or Cassandra, you often model the read shape directly as a table:

```
order_history_by_customer
PK = customer_id
SK = created_at DESC

| customer_id | created_at | order_id | order_status | items_json | total |
|-------------|------------|----------|--------------|------------|-------|
| C-9         | 2024-03-01 | O-1003   | DELIVERED    | [...]      | $40   |
| C-9         | 2024-01-15 | O-1001   | DELIVERED    | [...]      | $70   |
```

The read is mechanical:
```
Partition: customer_id = C-9
Sort:      created_at DESC
Limit:     50
```

No join planning. No runtime index selection. Predictable latency at any volume because the data is physically organized the way the read wants it.

But multiple access patterns mean multiple tables:

```
orders_by_customer(customer_id, created_at, order_id, ...)
orders_by_status(status, created_at, order_id, ...)
orders_by_product(product_id, created_at, order_id, ...)
```

One business event—a new order—must write to all of them. The write fanout is your responsibility, not the database's:

```
Order created ──→ orders_by_customer  (write 1)
              ──→ orders_by_status    (write 2)
              ──→ orders_by_product   (write 3)
```

The explicit write cost:

```
total write cost = base item write
                 + one write per query table
                 + one write per secondary index
                 + event log write
                 + retries for each failed write
                 + storage for every copy
```

If `orders_by_status` times out, that access pattern loses the row until the retry lands. In a relational database with a normalized table and an index, the index either commits with the row or it does not—there is no partial state across three separate writes. In NoSQL, you have three separate writes that can partially succeed.

So serious NoSQL designs use the same propagation patterns as distributed SQL read models: durable event logs, idempotent projectors, versioned writes, and reconciliation jobs. The discipline does not disappear; the database just stops enforcing it for you.

**The actual comparison:**

| Question | Relational | NoSQL |
|----------|-----------|-------|
| Where do facts live? | Normalized tables; engine serves reads via indexes | Often pre-modeled per access pattern as query tables |
| What is expensive? | Large joins, lock contention, cross-shard queries | Cross-partition queries, ad hoc reads, multi-table transactions |
| Who maintains read shapes? | Database engine (indexes, materialized views) | Application code + projectors |
| What must you still model explicitly? | Source of truth, constraints, read freshness | Source of truth, projection ownership, drift repair |

SQL lets the database serve many read shapes from a normalized truth model. NoSQL asks you to prebuild the shapes you need and makes those specific shapes scale predictably. If you remove any of the following—known access pattern, good partition key choice, precomputed shape, relaxed need for ad hoc joins—NoSQL may not be a gain. It may just be a more manual database with fewer guardrails.

Choose relational when query patterns are still evolving, joins and ad hoc reads matter, or strong transactional guarantees are central. Choose NoSQL when access patterns are known and stable, the primary paths are key-based, horizontal write/read scale matters more than query flexibility, and you can design around aggregate boundaries and eventual projections.

## OLTP vs Analytics: Two Different Problems

The checkout system is OLTP: online transaction processing. It protects business events as they happen. It cares about correctness under concurrent writes, clear ownership, and transactions. Reads are mostly point lookups or small joins.

Analytics is the opposite. It asks questions like:

```
What was revenue by product category and region last quarter?
Which brands grew fastest among returning customers this year?
What is the average order value by month, segmented by first-time vs. repeat buyers?
```

These questions scan millions of rows, group and aggregate, and report on history. They are not well served by a transactional model optimized for single-row writes.

Analytics models denormalize deliberately into **fact tables** and **dimension tables**:

```
fact_sales
| date_key | product_key | customer_key | quantity | revenue |
|----------|-------------|--------------|----------|---------|
| 20240115 | 1001        | 9001         | 1        | $20     |
| 20240115 | 1002        | 9001         | 2        | $30     |
| 20240301 | 1003        | 9001         | 1        | $40     |

dim_product
| product_key | product_name     | category | brand |
|-------------|------------------|----------|-------|
| 1001        | Acme Trail Shoe  | Running  | Acme  |
| 1002        | Foam Runner      | Running  | Acme  |

dim_customer
| customer_key | region    | segment   |
|--------------|-----------|-----------|
| 9001         | Northeast | Returning |

dim_date
| date_key | day | month | quarter | year |
|----------|-----|-------|---------|------|
| 20240115 | 15  | 1     | Q1      | 2024 |
| 20240301 | 1   | 3     | Q1      | 2024 |
```

The query for "Q1 revenue by running shoe brand":

```sql
SELECT dp.brand, SUM(fs.revenue) AS total_revenue
FROM fact_sales fs
JOIN dim_product dp ON fs.product_key = dp.product_key
JOIN dim_date dd    ON fs.date_key = dd.date_key
WHERE dp.category = 'Running'
  AND dd.quarter = 'Q1'
  AND dd.year = 2024
GROUP BY dp.brand;
```

The wide dimension tables—category, brand, region all in one row—avoid the deep normalization that OLTP demands because analytics queries need to filter on many attributes quickly. Column-oriented warehouses (BigQuery, Snowflake, Redshift) are purpose-built for this shape.

The source-of-truth question still applies here. If a customer moved from California to Texas, which region gets their historical purchases? Probably where they were when they bought—not where they are now. Analytics handles this through **slowly changing dimensions**: the historical record preserves the attribute value at event time, not the current profile value. It is the same live-vs-historical distinction the receipt example introduced.

```
Architecture:
OLTP sources → ETL / CDC / streaming → Data warehouse (star schema)
```

| Workload | Optimizes for | Typical shape |
|----------|---------------|---------------|
| OLTP | Correct writes, point reads, transactions | Normalized tables or carefully bounded aggregates |
| Read API | Low-latency, known access paths | Indexes, caches, materialized views, read models |
| Analytics | Large scans, grouping, historical reporting | Fact tables, wide dimensions, denormalized summaries |

## Failure Modes and How to Repair Them

Derived views—read models, projections, caches, analytics tables—have a lifecycle. The source can be correct while the view is stale, missing rows, duplicated, or built from a version of the code that had a bug.

Naming the failure modes before production names them for you:

| Failure | What happens | Defense |
|---------|-------------|---------|
| Projection lag | Source changed; view has not caught up yet | Lag metric, freshness budget, fallback to source for time-sensitive reads |
| Drift | View and source permanently disagree | Reconciliation job; sample source rows, recompute expected view, alert on difference |
| Out-of-order events | A delayed PAID event arrives after SHIPPED; old status overwrites new | Version numbers on every update; reject events older than stored version |
| Duplicate events | Projector processes the same event twice | Idempotency key; upsert semantics keyed on event ID or entity ID |
| Partial projection | One read table updated; another missed the event | Durable event log; at-least-once delivery with retry; dead-letter queue for failures |
| Backfill race | Historical backfill overwrites a newer live update | Watermark; compare timestamps before applying; dual-read validation |
| Schema mismatch | Projector writes old shape; readers expect new shape | Expand-contract migration; versioned events; shadow reads before cutover |

A robust derived-view pipeline needs four properties:

**Durable input.** If the projector crashes, the event must not disappear. Write the event to an outbox table in the same transaction as the source write (outbox pattern), or capture it from the database log (CDC). Either way, the guarantee is: if the source changed, the projector can eventually learn about it.

**Idempotent projector.** Processing the same event twice must land in the same final state.

```python
# Bad: appends on every processing
on OrderCreated:
    append_to_history(order)

# Good: upserts on entity ID, ignores duplicates
on OrderCreated(event_id, order_id):
    if already_processed(event_id):
        return
    upsert_history(order_id, order)
```

**Versioned writes.** The view should reject old facts overwriting newer ones.

```python
if incoming_version > stored_version:
    apply_update()
else:
    pass  # stale event, ignore it
```

Without this, a delayed PAID event can overwrite a SHIPPED status—rolling the order status backward.

**Observable and rebuildable.** You need two monitoring signals:
- *Lag:* how far behind is the projection? Measured from event timestamps or log offsets.
- *Drift:* does the projection agree with the source? Sample source rows, recompute expected view output, alert on mismatch.

And the view must be rebuildable from scratch:

```
1. Create the new view empty
2. Backfill from source tables / event log
3. Start live projection from a checkpoint (not from the beginning)
4. Shadow-read old and new paths; compare results
5. Cut traffic gradually to the new path
6. Keep reconciliation running after cutover
7. Decommission the old path only after sustained confidence
```

If you cannot rebuild a derived view, it is not actually derived—it has quietly become a second source of truth. Treat it accordingly.

## Applying This to Other Systems

The order example teaches the pattern. Here is the same set of questions applied to five other systems that come up frequently in system design interviews.

For each one:
- What is the grain?
- What is the source of truth?
- Which copies are historical snapshots?
- Which copies are derived views?
- How are views repaired when they drift?

### Comments and User Profiles

```
comments(comment_id, post_id, author_id, body, created_at)
users(user_id, current_display_name, current_avatar_url)
```

If a user changes their display name, should old comments change?

Usually yes. Most products show the current profile name beside comments. The normalized read:

```sql
SELECT c.body, u.current_display_name, u.current_avatar_url
FROM comments c
JOIN users u ON c.author_id = u.user_id
WHERE c.post_id = 'P-500'
ORDER BY c.created_at;
```

For a hot thread, you might denormalize into a view:

```
comment_thread_view
| post_id | comment_id | author_display_name | author_avatar_url  | body |
|---------|------------|---------------------|--------------------|------|
| P-500   | CMT-1      | Priya Rao           | /avatars/priya.jpg | ...  |
```

This view copies the current display name. When Priya renames herself, every cached name needs refresh. The `UserRenamed` event must propagate to the thread view:

```
User profile source ──→ UserRenamed event ──→ Thread view projector ──→ comment_thread_view
```

Without that propagation, the view drifts—some comments show "Priya Shah" while the profile shows "Priya Rao."

If the product instead needs to preserve the name at comment-time (for moderation, legal reasons, or showing historical audit trails), that is a different fact:

```
comments(..., author_name_at_comment_time)
```

Same copied value, completely different meaning and lifecycle.

### Social Feed

```
posts(post_id, author_id, body, created_at)
follows(follower_id, followee_id)
```

The hard read: given a viewer, show a ranked feed of posts from people they follow.

A normalized approach fetches followees, fetches their posts, merges, and ranks at read time. That works for small graphs.

At scale, the write-fanout pattern precomputes feeds:

```
home_feed
| viewer_id | rank_time  | post_id | author_id | preview_text |
|-----------|------------|---------|-----------|--------------|
| C-9       | 2024-03-01 | P-7711  | U-44      | "Just ran..." |
| C-9       | 2024-02-28 | P-7699  | U-12      | "Race day..." |
```

When a user posts, a fanout worker writes one row per follower:

```
Author creates post ──→ Fanout worker ──→ home_feed (viewer A)
                                      ──→ home_feed (viewer B)
                                      ──→ home_feed (viewer C)
```

The read becomes a single partition lookup by `viewer_id` sorted by `rank_time`. No fan-in at read time.

The hot-key problem: a user with 50 million followers cannot synchronously fan out to 50 million feed rows. Real systems use a hybrid—push posts from normal authors into follower feeds at write time, pull posts from celebrity authors at read time and merge them in.

### Payments Ledger

The naive model stores balance directly:

```
accounts
| account_id | balance |
|------------|---------|
| ACC-1      | $450    |
```

Balance is mutable. If a bug miscalculates it, there is no way to verify or recover the correct value.

The correct model treats the ledger as source of truth and balance as a derived view:

```
ledger_entries
| entry_id | account_id | amount | idempotency_key | created_at          |
|----------|------------|--------|-----------------|---------------------|
| E-1      | ACC-1      | +500   | charge-101      | 2024-01-15 10:03 AM |
| E-2      | ACC-1      | -50    | refund-202      | 2024-01-15 14:22 PM |

account_balance_projection
| account_id | balance | last_entry_id |
|------------|---------|---------------|
| ACC-1      | $450    | E-2           |
```

The flow:

```
Append ledger entry ──→ Ledger source ──→ Balance projector ──→ account_balance_projection
```

If the balance projection is wrong, recompute it by summing `ledger_entries`. If ledger entries are wrong or missing, you have a much deeper problem—which is exactly the point. Protect the ledger at all costs; treat the balance as a convenience view.

### Product Search

Search is almost always a derived view. Source facts live across multiple services:

```
Product catalog: title, description, category, brand
Pricing service: current_price
Inventory service: in_stock flag
Permissions service: visible_to_regions
```

The search index copies all of them into a document:

```json
{
  "product_id": "P-1",
  "title": "Acme Trail Shoe",
  "brand": "Acme",
  "category": "Running",
  "price_bucket": "20-50",
  "availability": "in_stock",
  "visible_regions": ["US", "CA"]
}
```

Search helps with discovery. It must not serve as truth at checkout. When a customer adds a product to their cart, inventory and price must be validated against their source systems—not against a search document that may be minutes stale:

```
Search ──→ product page ──→ checkout ──→ validate against inventory source
                                     └──→ validate against pricing source
```

A search index that says "in_stock" does not guarantee the item is actually available. The source does.

### Dashboards

The source facts span many tables. The dashboard wants:

```
Revenue by day, product category, region, and customer segment
```

That query against normalized OLTP tables hits multiple joins and potentially scans millions of rows per request.

A pre-aggregated warehouse table changes the query shape:

```
daily_revenue_summary
| date       | category | region    | segment   | revenue | order_count |
|------------|----------|-----------|-----------|---------|-------------|
| 2024-01-15 | Running  | Northeast | Returning | $4,200  | 210         |
| 2024-01-15 | Running  | Southeast | New       | $1,100  | 55          |
```

The query is now a filter and sum on a pre-aggregated table. The dashboard returns in milliseconds.

The operational question remains the same: when source facts change—a refund arrives, a sale is corrected, a category is reclassified—how does the summary table get corrected? The mechanism can be batch ETL, CDC, or streaming. The contract is not optional.

---

The principle that runs through every one of these examples is the same one the receipt revealed at the start:

**A copied value is safe only when its meaning, owner, freshness budget, and repair path are explicit. A copy without those things is not an optimization—it is a disagreement waiting to surface.**
