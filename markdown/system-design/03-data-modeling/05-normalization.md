# Normalization

Priya's order `O-1001` records a pair of trail shoes at $20. The merchant later changes the catalog price of `P-1` to $25. The product page should show $25, and the receipt should still show $20. The two reads need different facts.

| Fact | Where the value is true |
|---|---|
| Current catalog price is $25 | One row for product `P-1` |
| Accepted unit price was $20 | One row for the purchase line in `O-1001` |

[Worked Key Designs](04-worked-key-designs.md) identified the authority and access paths for different products. For a relational design, **normalization** uses the rules among columns to give each fact an appropriate row and keep independent lifecycles separate.

## 1. The three anomalies in a flat table

Start with `orders_flat`, one row per order line. It stores IDs for the order, line, customer, and product. It also stores the customer's **current** name, the product's **current** name and catalog price, and the unit price charged for that line. The current names belong to entities the application may add, change, or remove independently of purchases.

| Operation on the flat schema | What happens | Anomaly |
|---|---|---|
| Change customer `C-9` from Priya Shah to Priya Rao | Her 200 three-line orders contain 600 copies. A job finishes four batches of 100 and stops. The remaining 200 rows have the old name. | **Update.** Different rows disagree about one current fact. |
| Add product `P-99` before its first sale | Every flat row needs an order ID and a line ID. There is nowhere to record just the product. | **Insert.** One entity cannot be added on its own. |
| Delete test order `O-2001`, the only order using `P-88` | The same delete removes the only stored name and price for `P-88`. | **Delete.** Removing one record also destroys an independent fact. |

One atomic update could change all 600 names together. A later checkout using a stale cached name could still insert another version because the schema permits copies to be written separately. A customer table gives the current name a single row, and a product table keeps catalog facts when there are no orders.

## 2. Functional dependencies: which key owns which fact

A table's **grain** is what one row represents. An `orders` row represents one checkout. An `order_items` row represents one accepted line in that checkout. The product may appear on more than one line, such as a full-price line and a discounted line. Give each line a stable `line_no` within its order.

A **functional dependency**, written `X → Y`, is a rule for every valid state of the relation. Within one state, any two rows that agree on all columns of `X` must agree on all columns of `Y`. For example, one catalog product ID has one current name at a time. Several product IDs can share the same name, and a later edit can change it. A handful of matching values in today's data is insufficient evidence. Check the product rules that govern future rows too.

```text
product_id          → current_name, current_price
order_id            → customer_id, created_at, order_status
(order_id, line_no) → product_id, quantity, product_name_at_purchase,
                      unit_price_at_purchase
```

In the flat layout, product and order facts repeat because their determining columns identify those entities, while the row identifies an individual line. Give the facts separate tables at their respective grains.

![Order, catalog, and purchase-line facts with their identifying keys](assets/normalization/01-fact-ownership.svg)

The solid arrows show dependencies inside a table. A dashed arrow represents a foreign-key reference to a product or order. The blue arrow shows a write at checkout. It records the product name and the final accepted unit price on the line. The price calculation can use an offer and may differ from the catalog price even at checkout. Later catalog edits leave the recorded purchase values alone. Corrections to a receipt follow the product's separate correction policy.

## 3. Candidate keys, and choosing between natural and surrogate

[Access Patterns and Keys](01-access-patterns-and-keys.md) defined a **candidate key** as a minimal row identifier. In the order history, `order_id` is one candidate key. Suppose imports introduce a `merchant_id` and `merchant_order_no`, with a rule that every merchant uses each order number once. The pair is another candidate key. Declare both columns non-null and enforce uniqueness on the pair. A nullable SQL `UNIQUE` constraint alone can allow more than one row with a missing component. [PostgreSQL uniqueness and nulls](https://www.postgresql.org/docs/current/ddl-constraints.html#DDL-CONSTRAINTS-UNIQUE-CONSTRAINTS)

The generated `order_id` is a **surrogate key**. Keep it stable by contract so references can use it even if the merchant corrects an imported number. The merchant pair is a **natural key** drawn from the work the system represents. A stable natural key can also be the primary key. Pick one primary key for references and enforce every other candidate the business promises. The normal-form tests consider them all.

## 4. Grain: deciding what one row represents

Try entering two independently priced lines for the same SKU. Both belong to one checkout, so the `orders` row stores its customer, creation time and status once.

| `order_id` | `line_no` | `product_id` | `quantity` | `unit_price_at_purchase` |
|---|---|---|---|---|
| O-1001 | 1 | P-1 | 1 | $20 |
| O-1001 | 2 | P-1 | 1 | $18 |
| O-1001 | 3 | P-2 | 2 | $15 |

A primary key of `(order_id, product_id)` would reject the first two lines together. Combining them into quantity 2 with a single price would also lose the two agreed prices. A stable line key lets the service refund line 2 without changing line 1. Both lines can still reference the same product for a live lookup.

If the product guarantees one line per SKU in a checkout and each unit has the same line terms, `(order_id, product_id)` can identify a line. Write down that rule and test promotions, bundles, and returns before committing to it. If `line_no` identifies a line, changing its display position must preserve its identity.

## 5. The normal forms, as tests you run

Use the business dependencies and candidate keys to check the proposed schema. Start with fields at one row's grain, then ask whether dependencies inside that row expose facts at a different grain.

### 1NF: representing separately addressable facts

In the classical relational model, **first normal form (1NF)** represents a column value as one value of its domain and puts repeating facts into rows. Suppose a checkout keeps `product_ids = 'P-1,P-1,P-2'`, `quantities = '1,1,2'`, and `unit_prices = '20,18,15'` in parallel strings. Every writer must keep their positions aligned. A refund needs to identify an occurrence of `P-1` inside those strings. Rows can give each occurrence an ID and a product reference the database can check.

SQL also has types such as arrays and JSON. Some operators over them can use an index. Decide whether the stored value is a document treated as a unit, such as a receipt rendering, or a collection whose items need their own keys, constraints and lifecycle. The ability to query a component is one input to that decision. [PostgreSQL GIN operator classes](https://www.postgresql.org/docs/current/gin.html#GIN-BUILTIN-OPCLASSES)

### 2NF: testing part of a candidate key

A **prime** attribute appears in at least one candidate key. A **non-prime** attribute appears in none. A relation in 1NF is in **second normal form (2NF)** when no non-prime attribute depends on a proper subset of any candidate key.

Suppose `(order_id, line_no)` is the only candidate key of the flat line table. `order_status` is non-prime and already determined by `order_id`. Adding it to each line therefore violates 2NF. Put `order_status` on the order row so the transition to shipped changes the status once. The line quantity still needs the full `(order_id, line_no)` pair.

### 3NF: testing each determinant and dependent attribute

An `orders` table can have a single-column key and still repeat a live fact. Suppose it includes `current_customer_name`. `order_id` determines `customer_id`, which determines the current customer name. Priya's second order repeats the same name. Move the name to `customers(customer_id, current_name)` and join when you need today's value. An invoice recipient name at issuance has its own time and can remain with the invoice.

A **determinant** is the left side of a dependency. A **superkey** functionally determines every attribute of the relation. For each nontrivial dependency `X → A` with one attribute `A` outside `X`, **third normal form (3NF)** requires at least one of these to hold.

- `X` is a superkey.
- `A` is prime.

In the example, `customer_id → current_customer_name` fails both tests. A customer can have several orders, and the name belongs to no candidate key.

### BCNF: finding dependencies that 3NF permits

**Boyce–Codd normal form (BCNF)** requires a superkey determinant for every nontrivial functional dependency. To see what changes, assume each teacher teaches one subject in the current term, and each student has one teacher per subject.

| Student | Subject | Teacher |
|---|---|---|
| Alice | Math | Rao |
| Bob | Math | Rao |
| Carol | Math | Lim |
| Alice | Physics | Chen |

| Dependency | Why it holds | Test |
|---|---|---|
| `(student, subject) → teacher` | One teacher per student and subject | The determinant is a candidate key. |
| `teacher → subject` | One subject per teacher | `teacher` cannot identify a student. `subject` is prime. The dependency passes 3NF and fails BCNF. |

The candidate keys under these rules are `(student, subject)` and `(student, teacher)`. Rao's subject repeats for every student Rao teaches. Splitting off `teacher_subject` removes that repetition. The next section tests what the split does to the original rules. [Relational design and normal forms](https://codex.cs.yale.edu/avi/db-book/slides-dir/PDF-dir/ch7.pdf)

## 6. Checking lossless reconstruction and dependency preservation

### Lossless reconstruction

A **projection** keeps selected columns of a relation, with duplicate tuples removed in the relational model. A split is **lossless** when joining its projections on the shared columns reconstructs the original rows for every valid original relation.

For a binary decomposition justified using only functional dependencies, the original dependencies must imply that the shared columns determine every column of at least one projection. In the split into `orders(order_id, order_status)` and `order_items(order_id, line_no, quantity)`, `order_id` determines every column of `orders`. Each line can join back to exactly one order status, so the split is lossless under those rules.

![Projecting the two original assignments and joining on subject yields four rows, including the extra assignments Alice–R103 and Carol–R101.](assets/normalization/02-lossy-decomposition.svg)

A sample join can disprove a split. The business dependencies establish when it works for every valid input.

### Dependency preservation

A split **preserves dependencies** when the functional dependencies that apply inside its individual projections, considered together, imply all original functional dependencies. For example, `order_id → customer_id` holds in `orders`, and `customer_id → current_name` holds in `customers`. These imply `order_id → current_name` in the reconstructed flat view even though neither projection holds both columns.

The teacher example splits into `teacher_subject(teacher, subject)` and `student_teacher(student, teacher)`. Their shared `teacher` determines the whole first projection, so reconstruction from a valid starting relation is lossless. Now write a valid-looking local row after the split.

| Step | State |
|---|---|
| Before insertion | `teacher_subject` contains `(Rao, Math)` and `(Lim, Math)`. `student_teacher` contains `(Alice, Rao)`. |
| Insert `(Alice, Lim)` | Each projection still satisfies its local dependencies. |
| Join for Alice | Alice has two teachers for Math. The original `(student, subject) → teacher` rule fails. |

A cross-table check needs to check the teacher's subject and the student's existing assignments, and coordinate concurrent changes so two writers cannot both pass the check. With teacher subjects fixed for the term, writers can serialize on a shared student row. If subject assignments can change, that path must protect the same rule. A 3NF decomposition can preserve all functional dependencies while staying lossless. In general, BCNF can require giving up local enforcement of a dependency. Keeping the original 3NF design may make the important rule easier to enforce. [Relational design and decomposition](https://codex.cs.yale.edu/avi/db-book/slides-dir/PDF-dir/ch7.pdf)

### Optional depth: independent sets and join dependencies

**Fourth normal form (4NF)** also tests sets of values. Suppose a course has two instructors and two required books. Every instructor is associated with the full reading list. In a table with `(course, instructor, book)`, the two independent lists generate four rows. `course ↠ instructor` is a **multivalued dependency**. For one course, every instructor can pair with every book. In 4NF, the determinant of every nontrivial multivalued dependency must be a superkey. The dependency here is nontrivial because `instructor` is outside the determinant and the two columns leave out `book`. The course does not identify an individual triple. Splitting into `(course, instructor)` and `(course, book)` is lossless under the independence rule even though `course` is a key of neither projection. If each instructor has their own book list, the split would invent assignments. [Fagin on multivalued dependencies](https://research.ibm.com/publications/multivalued-dependencies-and-a-new-normal-form-for-relational-databases)

**Fifth normal form (5NF)** requires every nontrivial join dependency to follow from candidate keys. A **join dependency** says the relation equals the join of specified projections in every valid state. For example, assume a *supply eligibility* triple is true whenever the supplier is approved for the part, the supplier is contracted for the project, and the project requires the part. Then joining the three pair tables yields exactly the eligible triples. For *actual assignments*, consider three recorded triples: `(S1, P1, J2)`, `(S1, P2, J1)`, and `(S2, P1, J1)`. Each pair of `(S1, P1, J1)` occurs in a recorded triple, so joining the projections produces that extra assignment. A business rule requiring all eligible triples would make it valid. Actual assignments chosen individually need to retain the triple. [Fagin on project-join normal form](https://research.ibm.com/publications/normal-forms-and-relational-database-operators)

<details><summary>An invoice stores <code>customer_id</code> and <code>recipient_email_at_issue</code>. Does the email belong there?</summary>Yes, if it records where this invoice was sent. Its value can differ across invoices for the same customer and belongs to the issuance. The current customer email belongs with the customer. If someone corrects the historical record, follow the invoice's correction policy.</details>

<details><summary>A marketplace assigns each technician to a skill and records the credential for that assignment. Can you split into technician–skill and skill–credential?</summary>Only if a skill determines the allowed credential for every technician, or another domain rule establishes the same reconstructable combinations. If a credential belongs to an individual assignment, different technicians with the same skill would inherit each other's credentials after a join. Keep the assignment fact.</details>

## 7. Where the normalized model stops being enough

The history page needs the 50 newest orders and every line from those orders. A `LIMIT 50` after joining would count line rows. One large order could take most of the page, and the last order could be incomplete. Select the page at order grain, then read its lines.

```sql
WITH order_page AS (
  SELECT order_id, created_at, order_status
  FROM orders
  WHERE customer_id = $1
  ORDER BY created_at DESC, order_id DESC
  LIMIT 50
)
SELECT p.order_id, p.created_at, p.order_status,
       i.line_no, i.product_name_at_purchase, i.quantity, i.unit_price_at_purchase
FROM order_page AS p
LEFT JOIN order_items AS i ON i.order_id = p.order_id
ORDER BY p.created_at DESC, p.order_id DESC, i.line_no;
```

The `LEFT JOIN` also preserves an order with zero lines if that state is allowed. The application groups rows by `order_id` to form the response. Use `(created_at, order_id)` from the last **order** as the cursor. To continue, add a strict `<` comparison against that pair inside `order_page`, and use the same descending order. [PostgreSQL LIMIT and ORDER BY](https://www.postgresql.org/docs/current/queries-limit.html)

An index on `(customer_id, created_at DESC, order_id DESC)` can provide the order page, and the line primary key starts with `order_id`. The planner chooses the physical plan. For 50 orders averaging three lines, the response contains about 150 line rows. At 2,000 full pages/s that is about 300,000 line rows/s before any other reads. Measure actual result sizes, execution plans and latency. Across services, also measure the number of network calls and whether children can be fetched in a batch.

If repeated assembly is the measured bottleneck, materialize the needed answer as a derived read model. Keep the order and line facts authoritative, then define when the prepared page may lag and how to rebuild it. [Denormalization](06-denormalization.md) develops that read path.

## Incidents

### One customer appears under two current names

Group flat rows by `customer_id` and look for multiple current names inside a group. A global count of distinct names also reflects different customers sharing names.

<details><summary>Cause and fix</summary>The current name is stored across rows at line grain. Move it to the customer row or verify propagation from the customer authority if the copies are intentional.</details>

### A split introduces combinations the product never allowed

Compare joined rows to the original facts and find the shared values where pairings grew.

<details><summary>Cause and fix</summary>Test the dependency that was supposed to justify the split. Under functional dependencies, verify that the shared columns determine one side. If the split relies on two independent sets, verify the business permits all reconstructed combinations. A lossless split can still accept new locally valid writes that violate a former global rule, as in the teacher example.</details>

## Interview Use

| Question | Evidence to bring |
|---|---|
| Where does this value belong? | State the grain, current or historical meaning, and what determines the column. |
| Is the schema in 3NF? | List the candidate keys and check the relevant nontrivial dependency. Explain what BCNF would change. |
| Is the split safe? | Establish lossless reconstruction and separately show how every original rule will be enforced. |
| Can the history keep up? | Page at parent grain, measure complete result size and plan, then price any copy. |

## Quick Reference

```text
fact and grain   name what one row represents and which state the field captures
FD X → A        legal rows that agree on X agree on A in one state
2NF             no non-prime attribute depends on a proper subset of a candidate key
3NF             nontrivial X → A requires X superkey or A prime
BCNF            nontrivial FD requires a superkey determinant
lossless        join projections and recover every valid original relation
preserving      local projected dependencies imply the original FD rules
page            limit parent rows first when the result needs complete parents
```

## Related Notes

[Denormalization](06-denormalization.md) starts from a measured read cost and develops a derived representation with freshness and repair rules.

- [Access Patterns and Keys](01-access-patterns-and-keys.md) develops row identity, candidate keys and cursor order.
- [Index Fundamentals](07-index-fundamentals.md) explains the planner's choice of access path.
- [SQL Queries](11-sql-queries.md) traces joins and their output grain.
