# Normalization

Priya, customer `C-9`, buys a pair of running shoes for $20. The simplest schema stores the whole checkout in one row:

| order_id | customer_id | product_id | product_name | quantity | price_paid | created_at |
|---|---|---|---|---|---|---|
| O-1001 | C-9 | P-1 | Acme Trail Shoe | 1 | $20 | 2024-01-15 10:03 AM |

Six hours later the merchant raises the catalog price to $25. Priya's order must not change, because she agreed to pay $20 and that agreement belongs to the order. Yet in this row `price_paid` sits beside `product_id` as though it were an attribute of the product, and so does `product_name`, which has the same problem the first time somebody renames "Acme Trail Shoe" to "Acme Trail Shoe V2": the product page needs the new name and the old receipt needs the old one.

One column cannot hold both values, because they are not one fact:

```text
products.current_price         = $25   (what the product costs now)
order_items.price_at_purchase  = $20   (what Priya agreed to pay on Jan 15)
```

This note is about finding that boundary everywhere it occurs. A **live fact** is the current state of something. A **historical fact** is what was true at a specific moment. Putting them in one place is the first of several mistakes a single flat table makes, and the rest of this note is a procedure for finding the others before they reach production.

## 1. The three anomalies in a flat table

The flat table does more damage than mixing two kinds of fact. Store the customer's name on every order line and one rename becomes a multi-row write: a customer with 200 orders of three lines each has 600 rows holding the name, where a `customers` table has one.

A single SQL `UPDATE` is atomic, so one statement will not leave half those rows changed. The copies still diverge, by three routes that have nothing to do with SQL semantics. A backfill job updating 600 rows in batches of 100, to keep locks short, dies after batch 4 and leaves 200 rows stale. A checkout reads the old name from a cache and inserts a new order line after the rename has committed. Or the copies live in another service, or in a store with no multi-row transactions, so the rename is several independent writes with no atomicity at all.

The result is two current names for one customer:

```text
orders_flat (after the job died)
| order_id | customer_id | customer_name | product_id |
|----------|-------------|---------------|------------|
| O-1001   | C-9         | Priya Rao     | P-1        |   <- updated
| O-1001   | C-9         | Priya Rao     | P-2        |   <- updated
| O-1002   | C-9         | Priya Rao     | P-4        |   <- updated
| O-1003   | C-9         | Priya Shah    | P-7        |   <- missed
```

The schema permits disagreement about a fact that has exactly one correct answer. That is the **update anomaly**, and it is the one people know. Two more come from the same table.

The merchant adds product `P-99` before anybody orders it. Every row in the flat table needs an `order_id`, so there is nowhere to put it:

```sql
INSERT INTO orders_flat (product_id, product_name, current_price)
VALUES ('P-99', 'New Shoe', 45);
-- fails: order_id is NOT NULL
```

The table is asserting that a product cannot exist until someone orders it. Products and customers exist before orders; order lines cannot exist without one. The flat table erases all three lifecycles, which is the **insert anomaly**.

Then the only order containing product `P-88` is cancelled and deleted:

```text
orders_flat (before the delete)
| order_id | customer_id | product_id | product_name | current_price |
|----------|-------------|------------|--------------|---------------|
| O-2001   | C-4         | P-88       | Velvet Kick  | $60           |   <- the only row with P-88
```

```sql
DELETE FROM orders_flat WHERE order_id = 'O-2001';
-- P-88 is now gone from the database
```

Deleting an order destroyed catalog data, which is the **delete anomaly**.

| Anomaly | What breaks | Cause |
|---|---|---|
| Update | one fact gets two values | the fact is repeated on rows at the wrong grain |
| Insert | one entity cannot be added without inventing another | two entities share one table |
| Delete | removing one thing erases another | two lifecycles share one row |

All three have the same root, and the next section names it.

## 2. Functional dependencies: which key owns which fact

A **functional dependency**, written `X → Y`, means that one value of `X` always gives exactly one value of `Y`. The test is a question you can ask about any column: if I know X, can I always find Y?

![The order schema with each column under the key that determines it](assets/normalization/01-fact-ownership.svg)

Run the question over the checkout:

```text
product_id              -> current_name, current_price
order_id                -> customer_id, created_at, order_status
order_id + product_id   -> quantity, price_at_purchase, product_name_at_purchase
```

`order_id` alone does not give you the quantity, because one order has many products. `product_id` alone does not either, because one product appears in many orders. The pair does, and that is why the pair is the key of the line.

The rule that follows is short: each fact belongs to the smallest key that determines it. Apply it and the schema falls out.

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
  order_id                  FK -> orders,
  product_id                FK -> products,
  quantity,
  product_name_at_purchase,
  price_at_purchase,
  PRIMARY KEY (order_id, product_id)
)
```

`products` owns the live catalog facts and `order_items` owns the historical purchase facts, which resolves the problem the note opened with. Checkout copies the name and the price into `order_items` once, inside the checkout transaction, and from that moment the copy is a separate fact with its own owner. Catalog changes do not flow into it, and that is correct rather than a bug.

> [!IMPORTANT]
> If you cannot name the key that determines a column, you do not know what the column means. Ask that question, and "live or historical?", for every column before you add it.

## 3. Candidate keys, and choosing between natural and surrogate

The rule in section 2 refers to keys, so the keys need defining precisely, because the next sections depend on the plural.

A **key** is a set of columns that identifies one row. A **candidate key** is a minimal one: remove any column and it stops being unique. A table can have several candidate keys, and you pick one as the primary key and enforce the rest with `UNIQUE` constraints. That plural matters later, because BCNF is defined over all candidate keys and not only over the one you chose.

Choosing the primary key is the natural-versus-surrogate decision:

| Key type | Example | Strength | Risk |
|---|---|---|---|
| Surrogate | `user_id = 1001`, `order_id = UUID` | never changes, so foreign keys stay valid | no business meaning; needs a separate uniqueness rule |
| Natural | `email`, `(country_code, phone_number)` | readable, enforces business identity | changes: users update emails, companies change tax IDs |

When a natural key changes, every table holding it as a foreign key has to change too, which is the same multi-row update as `customer_name` in section 1, arriving through the schema's front door. Most production schemas therefore use a surrogate primary key and add a `UNIQUE` constraint on the natural key, keeping the business identity enforced without making it load-bearing for every reference.

## 4. Grain: deciding what one row represents

Keys tell you where a fact belongs. **Grain** is the same idea stated from the table's side: what one row represents. `orders` is one row per checkout, `order_items` is one row per product line in a checkout.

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

Collapse the two grains into one table and the order-level columns repeat on every line. Shipping the order then writes three rows instead of one, and any of the divergence paths from section 1 can leave one behind:

```text
orders_flat (one row missed)
| order_id | customer_id | order_status | product_id | quantity |
|----------|-------------|--------------|------------|----------|
| O-1001   | C-9         | SHIPPED      | P-1        | 1        |
| O-1001   | C-9         | SHIPPED      | P-2        | 2        |
| O-1001   | C-9         | PAID         | P-3        | 1        |   <- missed
```

The order is now SHIPPED or PAID depending on which row the query happens to read. The cause is exactly the rule from section 2 being broken: `order_status` is determined by `order_id` alone and is being stored under the key `(order_id, product_id)`.

> [!IMPORTANT]
> Store each fact at the grain where it is true exactly once. `order_id → order_status`, so `order_status` lives in `orders`. `(order_id, product_id) → quantity`, so `quantity` lives in `order_items`.

## 5. The normal forms, as tests you run

You now have everything the normal forms are built from. Each form names one kind of dependency mistake, and they apply in order, each assuming the ones before it. They are tests to run against a schema, not a ladder to climb for its own sake:

```text
1NF  -> each cell holds one value (no lists in a cell)
2NF  -> each non-key column depends on the whole of every candidate key
3NF  -> no non-key column depends on another non-key column
BCNF -> the left side of every dependency is a candidate key, or contains one
4NF  -> no key holds two independent sets of values in one table
5NF  -> no table that is the join of three or more smaller tables
```

### 1NF: one value per cell

```text
| order_id | product_ids | quantities | prices   |
|----------|-------------|------------|----------|
| O-1001   | P-1,P-2,P-3 | 1,2,1      | 20,15,40 |
```

You cannot index `product_ids`, so "all orders containing P-2" parses every row in the table. Application code also has to keep the three lists aligned by position, and nothing in the database will notice when it fails to. One row per item fixes both problems at once, because each row can then be addressed, joined and indexed on its own.

> [!NOTE]
> Array and JSONB columns do not break 1NF in practice when the database treats the value as one unit you never query inside, such as a stored rendering of a document. They break it the moment you filter, join or update by element.

### 2NF: the whole of the key

A 2NF violation needs a composite candidate key, where some non-key column depends on only part of it. A table whose candidate keys are all single columns is in 2NF already, which is most tables.

In `order_items` the key is `(order_id, product_id)`, so putting `created_at` and `order_status` there is a violation: both depend on `order_id` alone. The consequence is the three-row update from section 4, with one order able to hold two statuses. Moving the order-level columns to `orders` makes shipping one row.

### 3NF: non-key columns do not determine each other

```text
customers
| customer_id | name  | zip   | city          | state |
|-------------|-------|-------|---------------|-------|
| C-1         | Priya | 10001 | New York      | NY    |
| C-2         | Rahul | 10001 | New York      | NY    |
| C-3         | Asel  | 94102 | San Francisco | CA    |
```

```text
customer_id -> zip
zip         -> city, state
```

`city` and `state` depend on the customer only through `zip`, which is a transitive dependency. Correcting the city for zip 10001 means updating two rows, and missing one leaves a single zip mapped to two cities. Split the mapping into a `zip_codes` table and the correction is one row, visible to both customers through the join.

> [!NOTE]
> Real postal data does not satisfy `zip → city` everywhere, because some US ZIP codes span more than one place name. The example teaches the pattern. Before you split a table on a dependency, confirm that the dependency actually holds across all of your data, not just the rows in front of you.

### BCNF: every determinant is a candidate key

A **determinant** is the left side of a functional dependency. BCNF requires that for every non-trivial `X → Y`, `X` is a candidate key or contains one. 3NF allows a single exception, where `Y` is part of some candidate key, and BCNF removes it.

The standard case is a teaching assignment:

```text
enrollments(student, subject, teacher)

{student, subject} -> teacher    each student has one teacher per subject
teacher            -> subject    each teacher teaches one subject
```

```text
| student | subject | teacher  |
|---------|---------|----------|
| Alice   | Math    | Dr. Rao  |
| Bob     | Math    | Dr. Rao  |
| Carol   | Math    | Dr. Lim  |
| Alice   | Physics | Dr. Chen |
```

The candidate keys are `{student, subject}` and `{student, teacher}`. The dependency `teacher → subject` has a determinant that is neither, so the table fails BCNF while passing 3NF, because `subject` is part of a candidate key. The cost of leaving it is that "Dr. Rao teaches Math" is stored once per student Dr. Rao has.

The decomposition into `teacher_subject(teacher PK, subject)` and `student_teacher(student, teacher)` is lossless, because the shared column `teacher` is the key of the first table. It also breaks something. The rule `{student, subject} → teacher` now spans both tables, so nothing local stops Alice from acquiring a second Math teacher: insert `(Alice, Dr. Lim)` into `student_teacher` and both tables accept it happily. Enforcing that rule now needs a trigger or an application check that joins the two.

> [!IMPORTANT]
> For every schema there exists a 3NF decomposition that is both lossless and dependency-preserving. For BCNF, one does not always exist. That is why plenty of correct OLTP schemas stop at 3NF: going further would make an important constraint unenforceable by the database.

### 4NF: two independent lists under one key

BCNF handles dependencies where `X` gives exactly one `Y`. A table can satisfy BCNF and still repeat data when one key carries two independent sets of values. A course has several instructors and several textbooks, and the two lists have nothing to do with each other:

```text
courses
| course_id | instructor | textbook |
|-----------|------------|----------|
| CS101     | Prof A     | Book X   |
| CS101     | Prof A     | Book Y   |
| CS101     | Prof B     | Book X   |
| CS101     | Prof B     | Book Y   |
```

No column determines another, so all three form the key and the table is in BCNF. Two instructors and two textbooks still need four rows, because the table is storing a cross product. These are multi-valued dependencies, `course_id ↠ instructor` and `course_id ↠ textbook`, independent of one another. Drop Prof B and you delete two rows; miss one and the data contradicts itself.

Splitting into `course_instructors` and `course_textbooks` means adding an instructor no longer touches textbooks. The smell to recognize: one key with two lists that have no relationship to each other.

### 5NF: when no two-way split works

5NF, also called project-join normal form, handles a table that cannot be split losslessly into any two tables but can be split into three. The cause is a join dependency, which is a business rule tying three pairwise facts together:

```text
supplies(supplier, part, project)

Rule: if a supplier supplies a part, and the supplier works on a project,
      and the project uses that part, then the supplier supplies that part
      to that project.
```

Under that rule the three-column table equals the join of `(supplier, part)`, `(supplier, project)` and `(part, project)`, so storing the three pairs is smaller and cannot contradict the rule. Without the rule, the three-column table is already correct and splitting it would invent rows that were never true.

5NF violations are rare. Recognize what triggers one, and expect 4NF to be the last form you actually check.

## 6. The two properties every split must have

Normal forms tell you to split. Two properties tell you whether the split you performed is sound, and they apply whatever form you were aiming at.

**Lossless.** Joining the parts on their shared columns gives back the original table exactly, with no rows lost and none invented. For a split into two tables the test is simple: the shared columns must be a key of at least one part. Here is what happens when they are the key of neither:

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
| Alice   | Math    | R103 |   <- invented: Alice was never in R103
| Carol   | Math    | R101 |   <- invented: Carol was never in R101
| Carol   | Math    | R103 |
| Bob     | Physics | R102 |
```

The join produced rows that never existed, because the original pairing of student to room was the information held in the table and the split threw it away.

**Dependency-preserving.** Every original functional dependency can still be checked inside one table. When a rule needs two tables to verify, a `UNIQUE` constraint cannot enforce it and you are left with a trigger or application code, which are slower and easier to bypass. The BCNF decomposition above loses this property, which is the concrete reason the trade-off in that section is real rather than academic.

<details><summary>Check yourself: your schema has <code>invoices(invoice_id PK, customer_id, customer_email, total)</code>. Is <code>customer_email</code> a normalization violation?</summary>
It depends on which fact it is, which is the distinction the note opens with. If it means "the customer's current email address", then `customer_id → customer_email` is a transitive dependency through a non-key column and it is a 3NF violation: a customer who changes their email leaves you with disagreeing rows. If it means "the address this invoice was sent to on the day it was issued", it is a historical fact determined by `invoice_id`, it belongs exactly where it is, and changing the customer's email must not touch it. Same column, same values, and only the intent decides. Name the fact before you name the violation.</details>

<details><summary>Check yourself: a table passes 3NF and you can show a BCNF violation. Should you decompose?</summary>
Not automatically. Check what the decomposition does to your constraints first (section 6). If the BCNF split makes a real business rule unenforceable in the database, you are trading a storage and update-anomaly cost for a correctness risk, and the anomaly is usually the cheaper one to live with. Decompose when the repeated data is substantial and the lost dependency is either not a real rule or is already enforced elsewhere, such as by a single service that owns every write.</details>

## 7. Where the normalized model stops being enough

Normalization is the right default, and it has a cost that arrives at a specific point.

The order history page on the normalized schema is one join:

```sql
SELECT o.order_id, o.created_at, o.order_status,
       oi.product_name_at_purchase, oi.quantity, oi.price_at_purchase
FROM orders o
JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.customer_id = 'C-9'
ORDER BY o.created_at DESC
LIMIT 50;
```

With an index on `orders(customer_id, created_at DESC)` and the primary key on `order_items`, that is one index range scan plus roughly 50 lookups, and a single database serves it comfortably. The cost scales with the request rate, so at 2,000 page loads per second the same query is about 100,000 index lookups per second, which is a different operational problem with the same SQL. And if orders, products and customers belong to different services, each join stops being a lookup and becomes a network call with its own failure modes.

At that point you start adding copies for the read path, which reintroduces every anomaly in this note unless each copy has an owner, a staleness budget and a way to be rebuilt. That is the subject of [Denormalization](06-denormalization.md).

## Incidents

### One customer has two different names in the database

Signal: a support report of inconsistent display, or a `SELECT DISTINCT` over a copied column returning more values than there are entities.

<details><summary>Cause and fix</summary>A live fact stored at the wrong grain and therefore copied across rows (sections 1 and 4), with one of the divergence paths leaving a subset stale. Find the key that determines the column and move the column under it. Where the copy is deliberate, it belongs in the next note's framework: an owner, a staleness bound and a repair path.</details>

### Shipping an order leaves it in two states at once

Signal: the same `order_id` reporting different statuses depending on which row a query reads.

<details><summary>Cause and fix</summary>`order_status` is determined by `order_id` but stored under `(order_id, product_id)`, so a status change is a multi-row update (section 4). Split the grains: order-level columns in `orders`, line-level columns in `order_items`.</details>

### A product disappears when an order is cancelled

Signal: catalog entries vanishing after unrelated deletions; a product that cannot be re-created because nothing remembers it.

<details><summary>Cause and fix</summary>The delete anomaly from section 1: two lifecycles share one row, so removing the order removes the only copy of the product. Give each entity its own table with its own lifecycle.</details>

### A split made the row count grow

Signal: a query over the rejoined tables returning more rows than the original, with combinations nobody recognizes.

<details><summary>Cause and fix</summary>A lossy decomposition (section 6): the shared column is a key of neither part, so the join produces a cross product within each shared value. Revert the split, then redo it so the shared columns are a key of at least one side.</details>

### A business rule can no longer be enforced by a constraint

Signal: a rule that used to be a `UNIQUE` constraint now needs a trigger, or is being checked in application code and occasionally violated.

<details><summary>Cause and fix</summary>A decomposition that was lossless but not dependency-preserving (section 6), usually a BCNF split. Either accept the trigger, with the cost of maintaining it, or step back to the 3NF schema where the dependency is local and the repeated data is the price.</details>

## What this does not solve

**Read speed.** Normalization gives each fact one owner, so an update touches one row. A read wanting facts from several owners assembles them with a join, and that join runs on every request, so its cost scales with the request rate. Section 7 is the handover for it.

**A normal form against a design.** The normal forms test columns against the functional dependencies between them, and nothing else. A schema can pass 4NF with a grain that fits no access pattern, keys that partition badly, and entities that do not match the product. [Access Patterns and Keys](01-access-patterns-and-keys.md) covers that side.

**BCNF is not always reachable.** A lossless and dependency-preserving BCNF decomposition does not exist for every schema, and 3NF is the correct stopping point when going further costs you an enforceable constraint.

**Facts that are wrong to begin with.** A column that mixes a live value with a historical one is consistent with its own dependencies, so it passes every normal form. Only asking "live or historical?" of each column catches it.

**Constraints.** A normal form is a property of the schema on paper, and the database enforces only what you declare to it. A schema that is normalized on paper with no foreign keys, no `UNIQUE` constraints and no `NOT NULL` drifts exactly as fast as a flat one.

## Interview Use

Normalization comes up as a vocabulary check and as a judgement check, and the judgement one is the one worth points. Anyone can recite the forms; far fewer can say which violation costs something here and which does not.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| What is 3NF, and is your schema in it? | Defines it and checks a table. | Works the dependencies out loud, names which column is determined by which key, and says where the schema deliberately departs from it and why. |
| Why not store the product name on the order line? | Says it duplicates the catalog. | Separates the two facts: the live catalog name is a duplicate and belongs in `products`, while the name on the receipt is a historical snapshot and belongs on the line. |
| When do you stop normalizing? | At 3NF, usually. | Explains that BCNF can cost a dependency-preserving decomposition, so a constraint stops being enforceable, and that the repeated data is often the cheaper side of that trade. |
| What is the grain of this table? | States what one row is. | Uses the grain to predict the anomaly: any column determined by less than the full key will be multi-row to update and will eventually disagree with itself. |
| How do you know a split is safe? | Says you join it back. | Names both properties: lossless, which requires the shared columns to be a key of one side, and dependency-preserving, which decides whether constraints survive. |

Mistakes that cost points: reciting the forms without applying them to the schema on the whiteboard; calling a historical snapshot a normalization violation; decomposing to BCNF without checking what it does to the constraints; and designing a normalized schema with no foreign keys or unique constraints in it.

## Quick Reference

```text
the first question for every column
  live fact or historical fact?
  live       current state      -> one owner, one row, joined when read
  historical true at a moment    -> copied once at that moment, never updated

the second question
  which key determines this column? store it under exactly that key

the three anomalies
  update  one fact, two values      fact repeated at the wrong grain
  insert  cannot add A without B    two entities in one table
  delete  removing A erases B       two lifecycles in one row

the forms, as tests
  1NF   one value per cell; arrays are fine until you query inside them
  2NF   no dependence on part of a composite key
  3NF   no non-key column determining another non-key column
  BCNF  every determinant is a candidate key
  4NF   no two independent lists under one key (cross product)
  5NF   rare: a table that is the join of three, under a business rule

every split, check both
  lossless              shared columns are a key of at least one part
  dependency-preserving every FD still checkable inside one table
  3NF: both are always achievable. BCNF: not always. That is the trade.

keys
  candidate  minimal and unique; a table may have several
  surrogate  never changes: the usual primary key
  natural    meaningful and mutable: enforce with UNIQUE, do not reference it
```

## Related Notes

- [Denormalization](06-denormalization.md): adding copies back on purpose, with an owner, a lag budget and a rebuild path.
- [Access Patterns and Keys](01-access-patterns-and-keys.md): choosing keys from the queries, which decides the grain this note tests.
- [Index Fundamentals](07-index-fundamentals.md): what the join in section 7 actually costs.
- [SQL Queries](11-sql-queries.md): the joins a normalized schema is read through.
