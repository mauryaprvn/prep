# Normalization and Denormalization

## 1. Interview Positioning

- Which key owns each column, and how do you show it with functional dependencies?
- What are the update, insert, and delete anomalies, and which schema shape causes each one?
- What does each normal form (1NF to 5NF) test for, and why do most OLTP schemas stop at 3NF or BCNF?
- When is a copied value a correct historical snapshot, and when is it a second owner of a live fact?
- When does the normalized join stop being enough, and which denormalization technique costs least?
- Who keeps each copy in step with its source, how far behind can it fall, and how do you rebuild it?
- How do relational databases, DynamoDB, and Cassandra differ in who maintains the copies?
- Why do analytics models denormalize on purpose, and how do they keep history correct?

## 2. The Problem

A customer, Priya (customer `C-9`), buys a pair of running shoes for $20. The simplest schema stores the whole checkout in one row:

| order_id | customer_id | product_id | product_name    | quantity | price_paid | created_at           |
|----------|-------------|------------|-----------------|----------|------------|----------------------|
| O-1001   | C-9         | P-1        | Acme Trail Shoe | 1        | $20        | 2024-01-15 10:03 AM  |

Six hours later, the merchant updates the catalog price to $25:

```sql
UPDATE products SET current_price = 25 WHERE product_id = 'P-1';
```

The order row must not change. Priya agreed to pay $20, and that agreement belongs to the order. But in the flat row, `price_paid` and `product_name` sit next to `product_id`, so they look like product attributes. They are two different facts with similar values:

```text
products.current_price         = $25   (what the product costs now)
order_items.price_at_purchase  = $20   (what Priya agreed to pay on Jan 15)
```

The product name has the same split. When the merchant renames "Acme Trail Shoe" to "Acme Trail Shoe V2", the product page must show the new name and the old receipt must keep the old one. One column cannot hold both values.

```text
Live fact       → the current state of something
Historical fact → what was true at a specific moment
```

### Repeated live facts

The flat table also repeats live facts. Store the customer's name on every order line, and one rename becomes a multi-row write. Illustrative numbers: a customer with 200 orders of 3 lines each has 600 rows that hold the name. With a `customers` table, the rename writes 1 row.

A single SQL `UPDATE` is atomic, so one statement does not leave half the rows changed. The copies still diverge, by these paths:

- A backfill job updates the 600 rows in batches of 100 to keep locks short. The job dies after batch 4, and 200 rows keep the old name.
- A checkout reads the old name from a cache, then inserts a new order line after the rename commits. The new row has the old name.
- The copies live in another service or a store without multi-row transactions, so the rename is several independent writes.

The result is two current names for one customer:

```text
orders_flat (after the job died)
| order_id | customer_id | customer_name | product_id |
|----------|-------------|---------------|------------|
| O-1001   | C-9         | Priya Rao     | P-1        |   ← updated
| O-1001   | C-9         | Priya Rao     | P-2        |   ← updated
| O-1002   | C-9         | Priya Rao     | P-4        |   ← updated
| O-1003   | C-9         | Priya Shah    | P-7        |   ← missed
```

The schema allows disagreement about a fact that has one correct answer. That is the update anomaly.

### Insert and delete anomalies

The merchant adds product `P-99` before anyone orders it. Every row in the flat table needs an `order_id`, so the product has nowhere to live:

```sql
INSERT INTO orders_flat (product_id, product_name, current_price)
VALUES ('P-99', 'New Shoe', 45);
-- fails: order_id is NOT NULL
```

The table claims that a product cannot exist until someone orders it. Products and customers exist before orders; order lines cannot exist without an order. One table erases those lifecycles. That is the insert anomaly.

Now the only order that contains product `P-88` is cancelled and deleted:

```text
orders_flat (before delete)
| order_id | customer_id | product_id | product_name | current_price |
|----------|-------------|------------|--------------|---------------|
| O-2001   | C-4         | P-88       | Velvet Kick  | $60           |   ← only row with P-88
```

```sql
DELETE FROM orders_flat WHERE order_id = 'O-2001';
-- P-88 is now gone from the database
```

Deleting an order destroyed catalog data. That is the delete anomaly.

| Anomaly | What breaks | Cause |
|---------|-------------|-------|
| Update | One fact gets two values | The fact is repeated on rows at the wrong grain |
| Insert | One entity cannot be added without inventing another | Two entities share one table |
| Delete | Removing one thing erases another | Two lifecycles share one row |

### The opposite limit

Split everything into small tables and the read side pays. The order history page now joins `orders` to `order_items` for every request. Section 9 works the numbers: at 2,000 page loads per second the join costs about 100,000 index lookups per second. If orders, products, and customers belong to different services, each join becomes a network call. The design must decide, fact by fact, where the single owner lives and which copies are allowed to exist for reads.

## 3. Alternatives

| Approach | What it fixes | Why it is not enough on its own |
|---|---|---|
| One flat table per screen | One read, no joins | All three anomalies; every live fact is copied once per row |
| Normalize fully and always join at read time | One owner per fact; constraints are local | Read cost grows with join width and request rate; joins across services become network calls |
| Cache the joined result with a TTL | Hot reads | Stale for up to one TTL after every change; no rule for what to invalidate; nothing to rebuild from if the cache logic was wrong |
| One document per aggregate (embed children) | The parent and its children read and write as one unit | Correct only for children with no life outside the parent; shared entities (products) are copied into every document |
| Normalized source of truth plus derived copies, each with an owner, a lag budget, and a rebuild path | Reads served from the shape they need without a second owner | The mechanism below |

## 4. The Mechanism

The mechanism has two halves. First, normalize: put each fact under the one key that determines it. Then denormalize on purpose: add copies for reads, and give each copy a maintenance path.

### Functional dependencies: which key owns which fact

A functional dependency `X → Y` means: one value of `X` always gives exactly one value of `Y`. The test is the question "if I know X, can I always find Y?"

![Order schema with each column under the key that determines it](assets/normalization-and-denormalization/01-fact-ownership.svg)

```text
product_id              → current_name, current_price
order_id                → customer_id, created_at, order_status
order_id + product_id   → quantity, price_at_purchase, product_name_at_purchase
```

`order_id` alone does not give the quantity, because one order has many products. `product_id` alone does not give it either, because one product is in many orders. The pair does.

| I know... | I can always find... | So the fact lives in... |
|-----------|----------------------|-------------------------|
| product_id = P-1 | current_name, current_price | `products` |
| order_id = O-1001 | customer_id, created_at, order_status | `orders` |
| order_id = O-1001, product_id = P-1 | quantity, price_at_purchase | `order_items` |

The rule: each fact belongs to the smallest key that determines it. That gives this schema:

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
  price_at_purchase,
  PRIMARY KEY (order_id, product_id)
)
```

`products` owns the live catalog facts. `order_items` owns the historical purchase facts. Checkout copies the name and price into `order_items` once, inside the checkout transaction. After that, the copy is a separate fact with its own owner, and catalog changes do not flow into it.

> [!IMPORTANT]
> If you cannot name the key that determines a column, you do not know what the column means. Ask this, and ask "live or historical?", for every column before you add it.

### Candidate keys, surrogate keys, and natural keys

A key is a set of columns that identifies one row. A candidate key is a minimal one: remove any column and it stops being unique. A table can have several. You choose one as the primary key and enforce the others with `UNIQUE` constraints. BCNF (below) is defined over all candidate keys, not only the primary key.

The choice of primary key is the surrogate-versus-natural decision:

| Key type | Example | Strength | Risk |
|---|---|---|---|
| Surrogate | `user_id = 1001`, `order_id = UUID` | Never changes, so foreign keys stay valid | Has no business meaning; needs a separate uniqueness rule |
| Natural | `email`, `(country_code, phone_number)` | Readable, enforces business identity | Changes: users update emails, companies change tax IDs |

When a natural key changes, every table that holds it as a foreign key must change too. That is the same multi-row update as `customer_name` in the flat table. Most production schemas use a surrogate primary key and add a `UNIQUE` constraint on the natural key.

### Grain: one row per what

The grain of a table is what one row represents. `orders` is one row per checkout. `order_items` is one row per product line in a checkout.

```text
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

Collapse both grains into one table and the order-level columns repeat on every line:

```text
orders_flat
| order_id | customer_id | created_at          | order_status | product_id | quantity | price_at_purchase |
|----------|-------------|---------------------|--------------|------------|----------|-------------------|
| O-1001   | C-9         | 2024-01-15 10:03 AM | PAID         | P-1        | 1        | $20               |
| O-1001   | C-9         | 2024-01-15 10:03 AM | PAID         | P-2        | 2        | $15               |
| O-1001   | C-9         | 2024-01-15 10:03 AM | PAID         | P-3        | 1        | $40               |
```

Shipping the order now writes three rows. Any of the divergence paths in section 2 can leave a row behind:

```text
orders_flat (one row missed)
| order_id | customer_id | order_status | product_id | quantity |
|----------|-------------|--------------|------------|----------|
| O-1001   | C-9         | SHIPPED      | P-1        | 1        |
| O-1001   | C-9         | SHIPPED      | P-2        | 2        |
| O-1001   | C-9         | PAID         | P-3        | 1        |   ← missed
```

The order is SHIPPED or PAID depending on which row a query reads. The cause: `order_status` is determined by `order_id` alone, but it is stored under the key `(order_id, product_id)`.

> [!IMPORTANT]
> Store each fact at the grain where it is true exactly once. `order_id → order_status`, so `order_status` lives in `orders`. `(order_id, product_id) → quantity`, so `quantity` lives in `order_items`.

### Normal forms as tests

Each normal form names one kind of dependency mistake. Apply them in order; each assumes the ones before it.

```text
1NF  → each cell holds one value (no lists in a cell)
2NF  → each non-key column depends on the whole of every candidate key
3NF  → no non-key column depends on another non-key column
BCNF → the left side of every dependency is a candidate key (or contains one)
4NF  → no key holds two independent sets of values in one table
5NF  → no table that is the join of three or more smaller tables
```

#### 1NF: one value per cell

```text
| order_id | product_ids | quantities | prices   |
|----------|-------------|------------|----------|
| O-1001   | P-1,P-2,P-3 | 1,2,1      | 20,15,40 |
```

You cannot index `product_ids`, so "all orders that contain P-2" parses every row. Application code must keep the three lists aligned. One row per item fixes both:

```text
| order_id | product_id | quantity | price_at_purchase |
|----------|------------|----------|-------------------|
| O-1001   | P-1        | 1        | $20               |
| O-1001   | P-2        | 2        | $15               |
| O-1001   | P-3        | 1        | $40               |
```

Each row can now be addressed, joined, and indexed on its own.

> [!NOTE]
> Array and JSONB columns do not break 1NF in practice when the database treats the value as one unit you never query inside. They break it when you filter, join, or update by element.

#### 2NF: depends on the whole key

A 2NF violation needs a composite candidate key: some non-key column depends on only part of it. A table whose candidate keys are all single columns is in 2NF already.

In `order_items` the key is `(order_id, product_id)`:

```text
order_items (problem version)
| order_id | product_id | created_at          | order_status | quantity | price_at_purchase |
|----------|------------|---------------------|--------------|----------|-------------------|
| O-1001   | P-1        | 2024-01-15 10:03 AM | PAID         | 1        | $20               |
| O-1001   | P-2        | 2024-01-15 10:03 AM | PAID         | 2        | $15               |
| O-1001   | P-3        | 2024-01-15 10:03 AM | PAID         | 1        | $40               |
```

`created_at` and `order_status` depend on `order_id` only. Shipping the order updates three rows:

```sql
UPDATE order_items SET order_status = 'SHIPPED' WHERE order_id = 'O-1001';
-- 3 rows; any divergence path leaves one order with two statuses
```

Move the order-level columns to `orders`:

```text
orders
| order_id | customer_id | created_at          | order_status |
|----------|-------------|---------------------|--------------|
| O-1001   | C-9         | 2024-01-15 10:03 AM | SHIPPED      |   ← one row to update

order_items
| order_id | product_id | quantity | price_at_purchase |
|----------|------------|----------|-------------------|
| O-1001   | P-1        | 1        | $20               |
| O-1001   | P-2        | 2        | $15               |
| O-1001   | P-3        | 1        | $40               |
```

#### 3NF: non-key columns do not determine each other

```text
customers
| customer_id | name  | zip   | city          | state |
|-------------|-------|-------|---------------|-------|
| C-1         | Priya | 10001 | New York      | NY    |
| C-2         | Rahul | 10001 | New York      | NY    |
| C-3         | Asel  | 94102 | San Francisco | CA    |
```

```text
customer_id → zip
zip         → city, state
```

`city` and `state` depend on the customer only through `zip` (a transitive dependency). A correction to the city for zip 10001 must update two rows; miss one and one zip maps to two cities. Split the mapping out:

```text
customers                          zip_codes
| customer_id | name  | zip   |    | zip   | city          | state |
|-------------|-------|-------|    |-------|---------------|-------|
| C-1         | Priya | 10001 |    | 10001 | New York      | NY    |
| C-2         | Rahul | 10001 |    | 94102 | San Francisco | CA    |
| C-3         | Asel  | 94102 |
```

Update `zip_codes` once; both customers see the fix through the join.

> [!NOTE]
> Real postal data does not satisfy `zip → city` everywhere: some US ZIP codes span more than one place name. The example shows the pattern. Before you split a table on a dependency, check that the dependency holds for all of your data.

#### BCNF: every determinant is a candidate key

A determinant is the left side of a functional dependency. BCNF requires that for every non-trivial `X → Y`, `X` is a candidate key or contains one. 3NF allows one exception: `Y` may be part of some candidate key. BCNF removes that exception.

The standard case is a teaching assignment:

```text
enrollments(student, subject, teacher)

{student, subject} → teacher    each student has one teacher per subject
teacher            → subject    each teacher teaches one subject
```

```text
| student | subject | teacher  |
|---------|---------|----------|
| Alice   | Math    | Dr. Rao  |
| Bob     | Math    | Dr. Rao  |
| Carol   | Math    | Dr. Lim  |
| Alice   | Physics | Dr. Chen |
```

The candidate keys are `{student, subject}` and `{student, teacher}`. The dependency `teacher → subject` has a determinant that is not a candidate key, so the table is not in BCNF. It is in 3NF, because `subject` is part of a candidate key. The cost: "Dr. Rao teaches Math" is stored once per student of Dr. Rao.

The BCNF decomposition:

```text
teacher_subject(teacher PK, subject)
student_teacher(student, teacher)      PK (student, teacher)
```

The split is lossless, because `teacher` (the shared column) is the key of `teacher_subject`. But the rule `{student, subject} → teacher` now spans two tables. Nothing local stops Alice from getting a second Math teacher: insert `(Alice, Dr. Lim)` into `student_teacher`, and both tables accept it. Enforcing the rule needs a trigger or an application check that joins the tables.

> [!IMPORTANT]
> For every schema, a decomposition into 3NF exists that is both lossless and dependency-preserving. For BCNF, one does not always exist. That is why many OLTP schemas stop at 3NF when BCNF would make an important constraint unenforceable.

#### 4NF: independent multi-valued facts

BCNF handles dependencies where `X` gives exactly one `Y`. A table can be in BCNF and still repeat data when one key has two independent sets of values. A course has several instructors and several textbooks, and the two lists have no relation:

```text
courses
| course_id | instructor | textbook |
|-----------|------------|----------|
| CS101     | Prof A     | Book X   |
| CS101     | Prof A     | Book Y   |
| CS101     | Prof B     | Book X   |
| CS101     | Prof B     | Book Y   |
```

No column determines another, so all three columns form the key and the table is in BCNF. But 2 instructors and 2 textbooks need 4 rows, the cross product. These are multi-valued dependencies: `course_id ↠ instructor` (a course maps to a set of instructors) and `course_id ↠ textbook`, independent of each other. If Prof B drops the course, you delete 2 rows; miss one and the data is inconsistent.

```text
course_instructors              course_textbooks
| course_id | instructor |      | course_id | textbook |
|-----------|------------|      |-----------|----------|
| CS101     | Prof A     |      | CS101     | Book X   |
| CS101     | Prof B     |      | CS101     | Book Y   |
```

Adding an instructor no longer touches textbooks. The smell: one key with two lists that have no relation to each other.

#### 5NF: when two-way splits are not enough

5NF (project-join normal form) handles a table that cannot be split losslessly into any two tables but can be split into three. The cause is a join dependency: a business rule that ties three pairwise facts together.

```text
supplies(supplier, part, project)

Rule: if a supplier supplies a part, and the supplier works on a project,
      and the project uses that part, then the supplier supplies that part
      to that project.
```

Under that rule, the three-column table equals the join of `(supplier, part)`, `(supplier, project)`, and `(part, project)`. Storing the three pairs is smaller and cannot contradict the rule. Without the rule, the three-column table is already correct, and splitting it would invent rows.

5NF violations are rare. Know what triggers one; in practice 4NF is the last form most schemas check.

### Two properties every split must have

Every decomposition must be checked for two properties, whatever normal form it targets.

A lossless decomposition gives back the original table, with no extra rows and no lost rows, when you join the parts on their shared columns. For a split into two tables, the test: the shared columns must be a key of at least one part. Otherwise the join invents rows.

A lossy split, where the shared column `subject` is a key of neither part:

```text
original
| student | subject | room |
|---------|---------|------|
| Alice   | Math    | R101 |
| Carol   | Math    | R103 |
| Bob     | Physics | R102 |

split into (student, subject) and (subject, room); join back on subject:
| student | subject | room |
|---------|---------|------|
| Alice   | Math    | R101 |
| Alice   | Math    | R103 |   ← invented: Alice was never in R103
| Carol   | Math    | R101 |   ← invented: Carol was never in R101
| Carol   | Math    | R103 |
| Bob     | Physics | R102 |
```

The join produced rows that never existed. The original pairing of student and room is lost.

A dependency-preserving decomposition lets you check every original functional dependency inside one table. If a rule needs two tables to verify, a `UNIQUE` constraint cannot enforce it; only a trigger or application code can, and those are slower and easier to bypass. The BCNF example above loses this property.

### Snapshots versus duplicates

Anomalies can suggest that every repeated value is a defect. The test is narrower: does the copy claim to be the same fact as its source, or has it become a different fact?

```text
products.current_price         → what does this product cost today?
order_items.price_at_purchase  → what did this customer agree to pay on Jan 15?
```

Different questions, so no conflict. `customer_name` copied into every order row answers the same question as `customers.name`: what is this customer called now? A rename must change both.

| Copy | Meaning | Safe? | Why |
|------|---------|-------|-----|
| `price_at_purchase` copied from the product price | The price this customer agreed to pay | Yes | It became a new historical fact at checkout |
| `product_name_at_purchase` copied from the catalog | The name shown on the receipt | Yes | Snapshot of a different moment |
| `customer_name` on every order row | What this customer is called now | No | Two places own the same live fact |
| `order_total` stored on the order | Final charged amount | Depends | Safe if the order service owns it as a committed fact; risky if it is only a cached sum of lines |
| `order_history_by_customer` read table | Denormalized view for fast reads | Depends | Safe if it is labelled derived and can be rebuilt from the source |

For every copy, answer:

- Is it authoritative or derived?
- Is it a historical snapshot or a live value?
- Who repairs it when it drifts?
- Can it be rebuilt from the source?

A copy without those answers will drift with no one responsible for it.

### Source of truth and derived views

When a value exists in more than one place, exactly one copy defines it. That copy is the source of truth. For the product price, it is the catalog. For the purchase price, it is the order line. A page that shows status, product names, quantities, and totals together can read from a derived read model, but that model reads from the sources and does not define anything.

| Source of truth answers | Derived view answers |
|---|---|
| What is the value now? | Which read is this shape for? |
| Who may change it? | How stale may it be? |
| Which invariants must hold? | Can it be rebuilt entirely from the source? |
| | Which process updates it when the source changes? |

```text
Product catalog ──┐
                  ├──→ Change events / CDC ──→ order_history_by_customer ──→ Order history page
Orders DB ────────┘
```

If the read model is wrong, rebuild or replay it from the source. Do not correct its rows by hand: a hand-edited projection has become a second source of truth.

A derived view must fill in this contract:

```text
This copy exists so that given _____, we can return _____
ordered by _____ within _____ ms, while tolerating _____ of staleness.
```

For the order history read model:

```text
This copy exists so that given customer_id, we can return the last 50 orders
ordered by created_at DESC within 50 ms, while tolerating a few seconds of lag.
```

If you cannot fill in the contract, do not build the copy.

### When the join becomes the limit

The normalized model:

```sql
products(product_id, current_name, current_price)
orders(order_id, customer_id, created_at, order_status)
order_items(order_id, product_id, quantity, product_name_at_purchase, price_at_purchase)
```

At low volume, the order history page is one join:

```sql
SELECT o.order_id, o.created_at, o.order_status,
       oi.product_name_at_purchase, oi.quantity, oi.price_at_purchase
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.customer_id = 'C-9'
ORDER BY o.created_at DESC
LIMIT 50;
```

With an index on `orders(customer_id, created_at DESC)` and the primary key on `order_items`, this is one index range scan plus about 50 index lookups. A single database serves it well.

The join becomes the limit when these are true together:

1. The read is hot: thousands of page loads per second, each running the join.
2. The data crosses service boundaries: orders, products, and customers belong to different services, so the join is several network calls.
3. The read shape is stable: the page has not changed in a long time and is not expected to.

Then a denormalized read model is worth its cost:

```text
order_history_by_customer
| customer_id | created_at | order_id | order_status | items                                         | total |
|-------------|------------|----------|--------------|-----------------------------------------------|-------|
| C-9         | 2024-03-01 | O-1003   | DELIVERED    | [{P-3, "Carbon Spike", qty:1, price:$40}]     | $40   |
| C-9         | 2024-01-15 | O-1001   | DELIVERED    | [{P-1, "Acme Trail Shoe", qty:1, price:$20},  | $90   |
|             |            |          |              |  {P-2, "Foam Runner", qty:2, price:$15},      |       |
|             |            |          |              |  {P-3, "Carbon Spike", qty:1, price:$40}]     |       |
```

The page does one range read by `customer_id`, ordered by `created_at`. No join and no cross-service call. The cost moves to the write side.

> [!TIP]
> Before you build a read model, try a covering index (below). It often makes the join fast enough, and the database keeps it consistent in the same transaction.

### Denormalization techniques

The techniques fall into four families by what they copy:

| Family | What is copied | Techniques |
|--------|----------------|------------|
| Precomputed answers | The result of a query | Read model, pre-computed column, counter cache, summary table, materialized view, external read store, fan-out on write |
| Physical reshaping | Nothing, or only index entries the database maintains | Vertical splitting, horizontal partitioning, covering index |
| Join elimination | Single attributes, copied next to where they are read | Lookup flattening, mirrored columns, document embedding, hierarchy flattening |
| Analytics shapes | The whole model, restructured for scans | Star schema, one big table |

The family sets who keeps the copy correct and how far behind it can fall:

![Four ways a copy is maintained, ordered by lag window](assets/normalization-and-denormalization/02-copy-maintenance.svg)

Physical reshaping needs no propagation. Pre-computed columns and mirrors need a rule in every write path. Projections, external stores, and analytics shapes need a pipeline you operate.

#### Precomputed answers

These store a query result so that a read becomes a lookup. Except for pre-computed columns written in the same transaction, they all need the propagation machinery described next: an owner, a durable event path, and a rebuild procedure.

Read model (projection). A table built for one page or API response, like `order_history_by_customer`. Its schema follows a read shape, not an entity. When the page changes, the projection changes with it.

Pre-computed column. A derived value stored in the same row as, or next to, the data it comes from: `orders.order_total` instead of summing `order_items` on every read. Compute it in the same transaction as the lines and there is no lag window.

Counter cache. A pre-computed count: `products.review_count` instead of `COUNT(*)` over reviews. Increments and decrements drift under retries and races unless the update is atomic and in the same transaction as the change it counts (`SET review_count = review_count + 1` with the review insert). A periodic recount catches what still slips through.

Summary (rollup) table. Pre-aggregated rows at a coarser grain than the source:

```sql
daily_sales(sale_date, product_id, units_sold, revenue)
```

One row per product per day instead of one per order line. Dashboards read it instead of scanning `order_items`. A scheduled job or an incremental aggregation maintains it, so it is stale by design: yesterday's rows are final, today's are in progress. State the staleness in the contract.

Materialized view. A stored query result that the database maintains from a declared definition. In PostgreSQL, `REFRESH MATERIALIZED VIEW` recomputes and replaces the whole contents; there is no built-in incremental refresh. `REFRESH ... CONCURRENTLY` lets reads continue during the refresh, but it needs a unique index on the view (plain column names, no `WHERE` clause), is slower than a plain refresh, and runs at most once at a time per view. Some other engines maintain certain views incrementally or synchronously, so check the engine. You write less code and give up control of refresh timing and cost.

External read store. The read model lives in another system: a search index (Elasticsearch documents built from products, categories, and inventory) or a cache keyed by query shape (Redis holding the rendered order-history payload). There is no shared transaction with the source, so an outbox or CDC path is required. The product search prompt in section 10 works through this.

Fan-out on write. The write is copied once per reader instead of once per query shape: a new post inserts one row into each follower's timeline. Write cost grows with audience size, which is why real systems cap it and switch large accounts to fan-out on read. Section 9 shows the arithmetic.

#### Physical reshaping

These change how bytes are laid out without creating a second owner of any fact. The database keeps them consistent in the same transaction. They are the cheapest options, so try them first.

Vertical splitting. Move wide, rarely read columns (product descriptions, audit JSON) into a side table with the same key. The hot path reads narrow rows; the detail page pays one extra lookup. This is a lossless decomposition that reduces I/O instead of redundancy.

Horizontal partitioning. Split rows by date, tenant, or region so a query scans one partition. With `orders` partitioned by month, "this customer's recent orders" touches one or two partitions, and deleting old data is a partition drop instead of a mass `DELETE`.

Covering index. An index that carries extra columns so the query can be answered from the index:

```sql
CREATE INDEX idx_order_history ON orders (customer_id, created_at)
  INCLUDE (order_status, order_total);
```

The `INCLUDE` columns (PostgreSQL 11 and later, and SQL Server) are stored in the index leaves but are not part of the search key and do not count for uniqueness. This is a copy: the values live in the table and the index. The database updates both in the same transaction, so it costs write amplification and index size, not correctness. In PostgreSQL an index-only scan still checks the table for pages not yet marked all-visible by vacuum, so a frequently updated table gets less benefit. See [Index Design](03-index-design.md) for leaf layout and planner behaviour.

#### Join elimination

These copy single attributes to where they are read, removing a join at the cost of one propagation rule per copied attribute. The snapshot-versus-duplicate test above decides whether each one is safe.

Lookup table flattening. Store `status = 'SHIPPED'` instead of `status_id = 3` joined to a status table. Safe when the value set is small and does not change; a `CHECK` constraint or enum type replaces the foreign key as the guard.

Mirrored columns. Copy a parent attribute into a child that is read with it: `orders.customer_email` copied from `customers` so shipping notifications skip a join. Unlike `price_at_purchase`, which must not change, a mirror must follow its source. Every mirror needs an answer to "what updates this when the source changes?" A mirror without one is a duplicate that will drift.

Document embedding. Nest child rows inside the parent: an `items` array inside an order document in MongoDB, or a JSONB column in PostgreSQL. Parent and children read and write as one unit. That is correct when the children have no life outside the parent (order lines) and wrong when they do (embedding the full product in every order copies it into millions of documents). Section 5 covers stores that model each read shape as its own table.

Hierarchy flattening. A tree stored as parent pointers needs one join per level (or a recursive query). Store the traversal instead: a materialized path (`category_path = 'sports/running/shoes'`, searchable by prefix) or a closure table (one row per ancestor-descendant pair). Moving a subtree now rewrites many rows. Reads are cheap and restructures are expensive, which suits hierarchies that rarely change.

#### Analytics shapes

These restructure the whole model for scans. An ETL or streaming job builds them from the OLTP source; transactional writes do not touch them.

Star schema. A fact table at a declared grain (one row per order line sold) joined to wide, flat dimension tables (`dim_product`, `dim_customer`, `dim_date`). Brand and category sit directly in `dim_product` instead of in their own tables, because dimensions are small and one join per dimension is the budget. Section 6 explains why the update-anomaly argument does not apply.

One big table. Join everything in advance into one wide table, one row per fact with every attribute inline. Columnar engines read only the columns a query names, so width costs little, and analysts query one table without learning the model. A late dimension change means rewriting fact rows, so this usually sits downstream of a star schema as a serving layer, not in place of one.

### Propagating copies safely

With a read model in place, one checkout writes to more places than the source tables:

```text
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
| Write amplification | One checkout writes to 4 or more places instead of 2 |
| Projection lag | The read model can be seconds behind the source |
| Drift | Source and read model disagree; the customer sees the wrong status |
| Backfill | A new read model needs all historical data before launch |
| Rebuild | After a projector bug, the read model must be recreated from the source |
| Out-of-order events | A delayed PAID event arrives after SHIPPED and moves the status backward |
| Partial writes | The source write succeeds and the read model write fails |

Writing each store from the request handler (a dual write) is the simplest design, and it fails:

```python
# Not atomic, not safe to retry
write_orders(order)
write_order_items(items)
write_order_history_cache(order, items)   # if this fails, the cache is stale
```

A crash between the lines leaves the stores disagreeing, and nothing records that the third write is owed. The fix puts a durable log between the source and every copy:

```text
1. Write the source tables in one transaction.
2. Record the change durably: an outbox row in the same transaction, or CDC from the database log.
3. A projector reads the log and updates each derived view idempotently.
4. A reconciliation job compares derived views with the source on a schedule.
```

![Order-history read model fed from an outbox through a log and a projector](assets/normalization-and-denormalization/03-derived-view-pipeline.svg)

Follow `OrderShipped` for `O-1001` through the figure. The checkout service commits the status change and the outbox row `E-77` (version 3) together. The relay appends the event to `orders.events` at offset 42, in the partition chosen by `order_id`. The projector checks that `E-77` is new, checks that version 3 is newer than the stored version 2, and upserts the read-model row. The page's next range read shows SHIPPED. If any process crashes along the way, the event is still in the outbox or the log, and the checks make the retry harmless. The figure's bottom panel lists each crash point. Section 7 covers each defence in detail.

Denormalization pays when the read savings (fewer joins, lower latency, no cross-service calls) exceed the operating cost (pipeline, lag budget, backfill tooling, drift monitoring). While access patterns are still changing or the system is small, the normalized model with good indexes is usually cheaper to run and easier to reason about.

### Rebuilding a derived view

A derived view must be rebuildable from the source. The rebuild has to cope with live changes that keep arriving while it runs.

![Rebuild timeline with live projection, backfill, comparison, and cutover](assets/normalization-and-denormalization/04-rebuild-timeline.svg)

```text
1. Create the new view, empty.
2. Start the live projector into the new view; record the log position P where it starts.
3. Backfill from the source tables in batches, through the same idempotent, versioned upsert.
4. Shadow-read the old and new views and compare the results.
5. Move traffic to the new view gradually.
6. Keep reconciliation running; remove the old view after a quiet period.
```

Starting live projection before the backfill closes the gap: every change after `P` reaches the new view through the log, and every row that existed before the backfill reads it reaches the view through the backfill. The two overlap, so one key can be written by both. The version check decides: in the figure, the backfill reads `O-1001` at version 2, the live projector then writes version 3, and the backfill's later write of version 2 is rejected.

> [!WARNING]
> If you backfill first and then start the projector "from now", changes made during the backfill are in neither path. Those rows stay wrong until their next change, and nothing reports them.

If you cannot rebuild a derived view, it is not derived. It has become a second source of truth, and it needs the backups and change control that a source of truth needs. [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md) walks through the rebuild with code.

## 5. Logical vs Physical

A logical fact ("Priya's current name") has one owner. Physically it can exist in many places. The design question is which of those places are maintained by the database in the same transaction, and which are maintained by code you own.

| Logical fact | Physical location | Kept in step by |
|---|---|---|
| Customer's current name | `customers.name` row (source) | Itself |
| | B-tree entry in an index on `customers(name)` | Database, same transaction |
| | `comment_thread_view.author_display_name` | Projector, after the commit |
| | Search document field | Indexer, after the commit |
| Price Priya agreed to pay | `order_items.price_at_purchase` | Itself (a separate fact, never updated from the catalog) |
| Order status | `orders.order_status` (source) | Itself |
| | `order_history_by_customer.order_status` | Projector, versioned |

### Relational: the engine keeps indexes and the table together

In a relational database you keep the tables normalized and add indexes:

```sql
CREATE INDEX idx_orders_customer_date ON orders(customer_id, created_at DESC);
```

"Last 50 orders for a customer" uses the index, and the planner chooses the join. An index entry commits with its row or not at all, so there is no partial state between the table and its indexes.

### DynamoDB and Cassandra: you model the read shape as a table

In DynamoDB or Cassandra you often store the read shape directly:

```text
order_history_by_customer
partition key = customer_id
sort key      = created_at (descending)

| customer_id | created_at | order_id | order_status | items_json | total |
|-------------|------------|----------|--------------|------------|-------|
| C-9         | 2024-03-01 | O-1003   | DELIVERED    | [...]      | $40   |
| C-9         | 2024-01-15 | O-1001   | DELIVERED    | [...]      | $90   |
```

The read is mechanical:

```text
Partition: customer_id = C-9
Sort:      created_at DESC
Limit:     50
```

There is no join and no planner choice. Latency stays flat as data grows, because the rows the read needs are stored together in sorted order.

Each additional access pattern is another table:

```text
orders_by_customer(customer_id, created_at, order_id, ...)
orders_by_status(status, created_at, order_id, ...)
orders_by_product(product_id, created_at, order_id, ...)
```

One new order writes all of them:

```text
Order created ──→ orders_by_customer  (write 1)
              ──→ orders_by_status    (write 2)
              ──→ orders_by_product   (write 3)
```

```text
total write cost = base item write
                 + one write per query table
                 + one write per secondary index
                 + event log write
                 + retries for each failed write
                 + storage for every copy
```

What the stores give you, and what they do not:

| Mechanism | Guarantee | Limit |
|---|---|---|
| DynamoDB local secondary index | Maintained with the base item; supports strongly consistent reads | Same partition key as the table |
| DynamoDB global secondary index | Maintained by DynamoDB from the base table | Updated asynchronously; GSI reads are always eventually consistent |
| DynamoDB `TransactWriteItems` | Up to 100 write actions, all or nothing, across tables in one account and Region | Higher cost per write; GSIs and streams still update after the commit |
| Cassandra logged batch | All statements are eventually applied, or none (via the batch log) | Isolated only within one partition; a reader can see half of a multi-partition batch; slower than separate writes |
| Separate writes from application code | None across tables | `orders_by_status` can miss a row until a retry lands |

Without a transaction, `orders_by_status` can time out while the other two writes succeed, and that access pattern misses the row until a retry. So NoSQL designs at scale use the same machinery as relational read models: a durable event log, idempotent projectors, versioned writes, and reconciliation. The database no longer enforces the copies; your code does.

| Question | Relational | DynamoDB / Cassandra |
|----------|-----------|-------|
| Where do facts live? | Normalized tables; the engine serves reads through indexes | Often one table per access pattern |
| What is expensive? | Large joins, lock contention, cross-shard queries | Cross-partition queries, ad hoc reads, multi-table transactions |
| Who maintains read shapes? | The engine (indexes, some materialized views) | Application code and projectors (plus GSIs, asynchronously) |
| What must you still model? | Source of truth, constraints, read freshness | Source of truth, projection ownership, drift repair |

A relational database serves many read shapes from one normalized model. A wide-column or key-value store asks you to build each shape in advance, and in return those shapes scale predictably. If you lack a known access pattern, a good partition key, a precomputed shape, or freedom from ad hoc joins, the NoSQL design may gain nothing and lose the guards.

Choose relational when query patterns are still changing, joins and ad hoc reads matter, or strong transactional guarantees are central. Choose a NoSQL store when access patterns are known and stable, the main paths are key lookups, horizontal scale matters more than query flexibility, and you can design around aggregate boundaries and eventually consistent projections. See [Storage Families](../04-storage/01-storage-families.md) for the embed-or-reference decision in document stores.

## 6. Variants and Settings

### Choosing a technique

| Technique | Lag | Maintained by | Write cost | Use when |
|---|---|---|---|---|
| Covering index | None | Database | One more index entry per write | A query needs a few extra columns |
| Partitioning / vertical split | None | Database (no copy) | None extra | Scans touch a subset of rows or columns |
| Pre-computed column, counter cache | None if every writer follows the rule | Your transaction | One more column write | A value is derived from rows in the same database |
| Mirrored column | None if updated in the same transaction; otherwise pipeline lag | Your code | One write per mirror per source change | A parent attribute is read with every child |
| Materialized view, rollup | Up to one refresh interval | Database or job | Full or partial recompute | Aggregates where minutes of staleness are acceptable |
| Read model, external store | Seconds (pipeline lag) | Projector | One write per view per event | Hot, stable read shape; data across services |
| Fan-out on write | Seconds to minutes | Fan-out workers | One write per follower | Many readers per writer, bounded audience size |
| Star schema, one big table | Minutes to a day | ETL or stream job | Batch | Scans, grouping, history |

### OLTP and analytics

The checkout system is OLTP (online transaction processing). It records business events as they happen and must stay correct under concurrent writes. Reads are mostly point lookups or small joins.

Analytics asks different questions:

```text
What was revenue by product category and region last quarter?
Which brands grew fastest among returning customers this year?
What is the average order value by month, for first-time vs repeat buyers?
```

These scan millions of rows, group them, and aggregate. A model built for single-row writes serves them poorly. Analytics models denormalize on purpose into fact tables and dimension tables:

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

The first three fact rows are the three lines of `O-1001`; the fourth is `O-1003`. "Q1 revenue for running shoes, by brand":

```sql
SELECT dp.brand, SUM(fs.revenue) AS total_revenue
FROM fact_sales fs
JOIN dim_product dp ON fs.product_key = dp.product_key
JOIN dim_date dd    ON fs.date_key = dd.date_key
WHERE dp.category = 'Running'
  AND dd.quarter = 'Q1'
  AND dd.year = 2024
GROUP BY dp.brand;
-- Acme $50, Velo $80
```

The update-anomaly argument does not apply in the same way: the warehouse is loaded by one ETL process, not by many concurrent writers, and every row can be reloaded from the OLTP source. Wide dimension rows (category, brand, and region in one row) let queries filter on many attributes with one join per dimension. Column-oriented warehouses (BigQuery, Snowflake, Redshift) are built for this shape.

The live-versus-historical question returns. If a customer moves from California to Texas, which region gets their past purchases? Usually the region at the time of purchase. Warehouses handle this with slowly changing dimensions:

| SCD type | On change | History |
|---|---|---|
| Type 1 | Overwrite the attribute in place | Lost: past facts appear to have always had the new value |
| Type 2 | Add a new dimension row with a new surrogate key, effective and expiry dates, and a current-row flag | Kept: old fact rows point to the old key, new fact rows to the new key |

Type 2 is why `customer_key` is a surrogate, separate from the OLTP `customer_id`: one customer can have several dimension rows over time. It is the receipt pattern again: the fact row keeps the attribute value from event time.

```text
OLTP sources → ETL / CDC / streaming → Data warehouse (star schema)
```

| Workload | Optimizes for | Typical shape |
|----------|---------------|---------------|
| OLTP | Correct writes, point reads, transactions | Normalized tables or carefully bounded aggregates |
| Read API | Low latency on known access paths | Indexes, caches, materialized views, read models |
| Analytics | Large scans, grouping, historical reporting | Fact tables, wide dimensions, summaries |

## 7. Failure Modes

A derived view can be stale, missing rows, duplicated, or built by buggy code while the source stays correct.

| Failure | Cause | Detect with | Defence |
|---------|-------|-------------|---------|
| Projection lag | Projector slower than the event rate, or stopped | `log end offset − committed offset`; age of the oldest unprocessed event | Lag budget and alert; scale projectors; read the source for time-critical reads |
| Drift | A missed event, a projector bug, a manual edit | Reconciliation: sample source rows, recompute the expected view row, count mismatches | Replay from the log or rebuild |
| Out-of-order events | Retry or partition change delivers PAID after SHIPPED | Count of rejected stale versions (a spike means reordering upstream) | Version on every event; reject versions not newer than the stored one |
| Duplicate events | At-least-once delivery after a crash | Count of skipped duplicate `event_id`s | Dedupe by `event_id`, or an upsert that lands in the same state |
| Partial projection | One view updated, another missed the event | Per-view lag and drift metrics | Durable log, retries, dead-letter queue with an owner |
| Backfill race | Backfill writes an older row over a newer live update | Mismatches in shadow-read comparison | Start live first, record the start position, version checks |
| Schema mismatch | Projector writes the old shape; readers expect the new one | Reader parse errors; shadow-read mismatches | Expand-contract migration, versioned events, shadow reads before cutover |
| Poison event | One event always fails, blocking its partition | Lag on one partition only; repeated errors for the same offset | Bounded retries, then dead-letter queue and alert |
| Counter drift | Increment outside the transaction, retried increment | Periodic recount differs from the stored count | Atomic increment in the same transaction; scheduled recount |

### Durable input

If the projector crashes, the event must still exist. Write it to an outbox table in the same transaction as the source change, or read it from the database log with CDC. Either way: if the source changed, the projector can learn about it later. See [Messaging and Streams](../08-async/01-messaging-and-streams.md) for the outbox relay and CDC.

### Idempotent projector

Processing the same event twice must give the same final state.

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
> Record `event_id` in the same transaction as the upsert. If they are separate writes, a crash between them either applies the event twice or marks it done without applying it.

An upsert keyed by `order_id` that writes absolute values (not increments) is idempotent without a dedupe table. Increments, appends, and counters need the dedupe record.

### Versioned writes

The view must reject an older fact that arrives after a newer one:

```python
if incoming_version > stored_version:
    apply_update()
else:
    pass  # stale event, ignore it
```

The version must come from the source (a per-row counter incremented on every change, or the log position of the change), not from the projector's clock. Without it, a delayed PAID event overwrites SHIPPED and the status moves backward.

### Observable and rebuildable

Monitor two signals:

- Lag: how far behind is the view? Measure from log offsets or event timestamps.
- Drift: does the view agree with the source? Sample source rows, recompute the expected view row, alert on mismatch.

And keep the rebuild procedure in section 4 tested, not only written down.

## 8. What This Does Not Solve

- Normalization removes anomalies inside one database. It does not make reads fast, and it does not coordinate facts owned by different services.
- 3NF and BCNF are about functional dependencies only. Rules like "an account balance never goes negative" or "a seat is sold once" need constraints, transactions, or locks. See [Concurrency Control](../06-consistency/02-concurrency-control.md).
- A BCNF decomposition can leave a rule that no single-table constraint enforces. You then need a trigger, an application check, or a deliberate step back to 3NF.
- A derived view is at most as correct as its source and its pipeline. It is eventually consistent by design; a read that must see the user's own write (read-your-writes) needs the source or a version check.
- An outbox or CDC makes the event durable. It does not make the projector correct: a projector bug writes wrong rows durably until reconciliation finds them.
- Snapshots are only as correct as the moment they were taken. If checkout copied the wrong price, the receipt keeps the wrong price; fixing it is a business correction (a new ledger entry), not a re-sync.

Fail open or fail closed:

| Copy | When it is stale or unavailable | Why |
|---|---|---|
| Search index, feed, recommendations | Fail open: serve the stale copy | Discovery tolerates minutes of lag |
| Order history page | Fail open with a freshness limit; read the source for the order just placed | Users check the order they just made |
| Price and inventory at checkout | Fail closed: validate against the source; reject if it is unreachable | A wrong answer costs money or oversells stock |
| Account balance for a withdrawal | Fail closed: compute from the ledger in the same transaction | The projection may lag behind a debit |

## 9. Numbers

The workloads below are illustrative assumptions, chosen to show which quantity forces each change.

```text
Order history read (normalized join)
  2,000 page loads/s, 50 orders per page, 3 lines per order
  per request: 1 range scan on orders + 50 index lookups into order_items
             = 51 index descents, 200 rows
  per second:  ≈ 100,000 index descents, 400,000 rows

Order history read (read model)
  per request: 1 range scan, 50 rows
  per second:  2,000 range scans, 100,000 rows
  same database: the join is usually fine; a covering index narrows the gap
  across 3 services: 3 network calls per request, and p99 latency follows the slowest call

Write amplification per checkout (3 lines)
  source transaction: 1 order + 3 lines + 1 outbox row         = 5 row writes
  derived: 1 read-model upsert + 3 search docs + 1 cache entry
           + 3 warehouse fact rows                              = 8 writes
  at 100 checkouts/s peak: 500 source writes/s + 800 derived writes/s

Live fact copied onto rows (the flat table)
  customer with 200 orders × 3 lines = 600 rows per rename, vs 1 row normalized

Fan-out on write
  one post by an account with 50 M followers
  fan-out capacity 100,000 timeline inserts/s
  50,000,000 ÷ 100,000 = 500 s ≈ 8 min before the last follower sees it
  at ~100 bytes per timeline row: 50 M × 100 B ≈ 5 GB written for one post
  → large accounts switch to fan-out on read

Projection lag after an outage
  events: 300/s (100 checkouts/s × 3 events each)
  projector down 30 min: 300 × 1,800 = 540,000 events behind
  projector capacity 2,000/s; net catch-up 2,000 − 300 = 1,700/s
  540,000 ÷ 1,700 ≈ 320 s ≈ 5.3 min to catch up

Rebuild
  500 M historical orders, backfill at 20,000 rows/s
  500,000,000 ÷ 20,000 = 25,000 s ≈ 7 h, while live projection runs alongside
  read-model storage at ~1 KB per order: ≈ 500 GB per copy
```

| Constant | Value |
|---|---|
| DynamoDB `TransactWriteItems` | Up to 100 actions, all or nothing |
| DynamoDB GSI reads | Eventually consistent only |
| PostgreSQL `REFRESH MATERIALIZED VIEW` | Full recompute; `CONCURRENTLY` needs a unique index |
| PostgreSQL `INCLUDE` columns | PostgreSQL 11 and later |
| Cassandra logged batch | Atomic (eventually all applied); isolated only within one partition |
| Lag alert | Set from the view's contract, for example "older than 30 s for 5 min" |

## 10. Interview Use

Introduce normalization when you draw the data model: name each entity's key, the grain of each table, and which facts are snapshots. Introduce denormalization only after you name the read that the normalized model cannot serve, with a rate or a latency target.

A short spoken frame:

1. Source: "Orders, order lines, and products are normalized; `order_items` snapshots the price and name at checkout."
2. Pressure: "Order history is 2,000 reads per second and crosses the orders and catalog services."
3. Copy: "So I add `order_history_by_customer`, keyed by customer and sorted by time."
4. Maintenance: "An outbox feeds a projector that dedupes by event ID and rejects stale versions."
5. Contract: "It may lag a few seconds; the page reads the source for an order placed in the last minute. Lag and drift are alerted, and the view can be rebuilt from the source."

Mistakes that cost points:

- Calling every repeated value a defect, or calling every copy "a cache" without saying who updates it.
- Adding a read model before trying an index.
- Validating checkout against the search index or a projection.

For each prompt below, answer the same questions: what is the grain, what is the source of truth, which copies are snapshots, which copies are derived views, and how are views repaired when they drift?

### Comments and user profiles

```text
comments(comment_id, post_id, author_id, body, created_at)
users(user_id, current_display_name, current_avatar_url)
```

If a user changes their display name, should old comments change? Usually yes: most products show the current name. The normalized read:

```sql
SELECT c.body, u.current_display_name, u.current_avatar_url
FROM comments c
JOIN users u ON c.author_id = u.user_id
WHERE c.post_id = 'P-500'
ORDER BY c.created_at;
```

For a hot thread, you can denormalize into a view:

```text
comment_thread_view
| post_id | comment_id | author_display_name | author_avatar_url  | body |
|---------|------------|---------------------|--------------------|------|
| P-500   | CMT-1      | Priya Rao           | /avatars/priya.jpg | ...  |
```

This view copies the current display name, so a rename must reach it:

```text
User profile source ──→ UserRenamed event ──→ Thread view projector ──→ comment_thread_view
```

Without that path, some comments show "Priya Shah" while the profile shows "Priya Rao". A popular user may have comments in thousands of threads, so one rename is thousands of view updates; bound it or join to `users` at read time for the name only.

If the product must keep the name as it was at comment time (moderation, legal records, audit trails), that is a different fact with a different lifecycle:

```text
comments(..., author_name_at_comment_time)
```

### Social feed

```text
posts(post_id, author_id, body, created_at)
follows(follower_id, followee_id)
```

The hard read: for a viewer, show a ranked feed of posts from accounts they follow. The normalized approach fetches followees, fetches their recent posts, merges, and ranks at read time. That works for small graphs.

At scale, fan-out on write precomputes feeds:

```text
home_feed
| viewer_id | rank_time  | post_id | author_id | preview_text  |
|-----------|------------|---------|-----------|---------------|
| C-9       | 2024-03-01 | P-7711  | U-44      | "Just ran..." |
| C-9       | 2024-02-28 | P-7699  | U-12      | "Race day..." |
```

```text
Author creates post ──→ Fanout worker ──→ home_feed (viewer A)
                                      ──→ home_feed (viewer B)
                                      ──→ home_feed (viewer C)
```

The read becomes one partition lookup by `viewer_id`, sorted by `rank_time`. Section 9 shows why an account with 50 M followers cannot fan out on write. Real systems use a hybrid: push posts from ordinary accounts into follower feeds at write time, pull posts from very large accounts at read time, and merge. See [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md).

### Payments ledger

The simple model stores the balance directly:

```text
accounts
| account_id | balance |
|------------|---------|
| ACC-1      | $450    |
```

The balance is mutable. If a bug computes it wrong, nothing records how it got there, so you cannot verify or recover it.

Make the ledger the source of truth and the balance a derived view:

```text
ledger_entries
| entry_id | account_id | amount | idempotency_key | created_at          |
|----------|------------|--------|-----------------|---------------------|
| E-1      | ACC-1      | +500   | charge-101      | 2024-01-15 10:03 AM |
| E-2      | ACC-1      | -50    | refund-202      | 2024-01-15 2:22 PM  |

account_balance_projection
| account_id | balance | last_entry_id |
|------------|---------|---------------|
| ACC-1      | $450    | E-2           |
```

```text
Append ledger entry ──→ Ledger source ──→ Balance projector ──→ account_balance_projection
```

If the projection is wrong, recompute it by summing `ledger_entries` (500 − 50 = 450). If ledger entries are wrong or missing, the problem is much deeper, which is why the ledger gets the strongest protection: append-only, idempotency keys, no updates. A withdrawal that must not overdraw checks the balance in the same transaction as the ledger append, not against an asynchronous projection. See [Idempotency Tokens](../06-consistency/04-idempotency-tokens.md).

### Product search

Search is almost always a derived view. The source facts live in several services:

```text
Product catalog:     title, description, category, brand
Pricing service:     current_price
Inventory service:   in_stock flag
Permissions service: visible_to_regions
```

The search index copies them into one document:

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

Search serves discovery. It must not serve as truth at checkout. When a customer checks out, validate price and inventory against their source services, not against a document that may be minutes old:

```text
Search ──→ product page ──→ checkout ──→ validate against inventory source
                                     └──→ validate against pricing source
```

A document that says `in_stock` does not mean the item is available. Only the inventory service can say that.

### Dashboards

The dashboard wants revenue by day, product category, region, and customer segment. Against normalized OLTP tables, that is several joins over millions of rows per request. A pre-aggregated table changes the query:

```text
daily_revenue_summary
| date       | category | region    | segment   | revenue | order_count |
|------------|----------|-----------|-----------|---------|-------------|
| 2024-01-15 | Running  | Northeast | Returning | $4,200  | 210         |
| 2024-01-15 | Running  | Southeast | New       | $1,100  | 55          |
```

The query is now a filter and a sum over small rows, and the dashboard answers in milliseconds. The question is how the summary is corrected when a refund arrives, a sale is corrected, or a category is reclassified. Batch ETL, CDC, or streaming can do it; the correction path must exist and must be written down.

## 11. Quick Reference

| Form | Catches | Example smell |
|------|---------|---------------|
| 1NF | Several values in one cell | `product_ids = "P-1,P-2,P-3"` |
| 2NF | Column depends on part of a composite key | `created_at` in `order_items` |
| 3NF | Non-key column determines another non-key column | `zip → city` inside `customers` |
| BCNF | Determinant that is not a candidate key | `teacher → subject` in `(student, subject, teacher)` |
| 4NF | Two independent multi-valued facts in one table | `course_id ↠ instructor` and `course_id ↠ textbook` together |
| 5NF | Join dependency that needs a three-way split | Supplier, part, project tied by a cyclic business rule |

When a schema looks wrong, check in order:

1. Does any column hold a list whose elements should be rows? (1NF)
2. Does any column depend on only part of a composite key? (2NF)
3. Does any non-key column determine another non-key column? (3NF)
4. Is any determinant not a candidate key? (BCNF)
5. Does one key hold two unrelated sets of values? (4NF)

Then check the split: does joining the parts give back exactly the original rows (lossless)? Can every original dependency still be checked in one table (dependency-preserving)?

```text
For every copy:
  authoritative or derived?    snapshot or live?
  who repairs drift?           can it be rebuilt from the source?
  contract: given ___, return ___ ordered by ___ within ___ ms, ___ stale

Pipeline:
  source tx + outbox (or CDC) → log → projector (dedupe event_id, reject stale version) → view
  monitor lag and drift; rebuild = start live at P, backfill, compare, cut over

Cheapest first:
  index / covering index → pre-computed column → materialized view → read model → external store
```

> [!IMPORTANT]
> A copied value is safe only when its meaning, owner, freshness budget, and repair path are written down. A copy without them is a second source of truth that no one maintains.

## 12. Related Notes

- [Data Modeling and Key Design](01-data-modeling-and-key-design.md): access patterns, partition and sort keys, and secondary indexes as projections.
- [Index Design](03-index-design.md): covering indexes, `INCLUDE` columns, and planner behaviour.
- [SQL Queries](04-sql-queries.md): writing the joins and aggregates that this note normalizes for.
- [Storage Families](../04-storage/01-storage-families.md): document, wide-column, and relational stores, and the embed-or-reference choice.
- [Messaging and Streams](../08-async/01-messaging-and-streams.md): outbox, CDC, idempotent consumers, and partition keys.
- [Derived Data Failure Modes](../08-async/03-derived-data-failure-modes.md): projector code, lag and drift detection, backfill, and dead letters in depth.
- [Transaction Isolation and MVCC](../06-consistency/01-transaction-isolation-and-mvcc.md): why a single statement is atomic and what concurrent transactions can still see.
- [Read-Heavy Feeds](../10-problems/02-read-heavy-feeds.md): fan-out on write versus read in a full design.
