# SQL Queries

A report needs one row per customer, with paid order total and login-day count. Joining orders and logins first gives a different grain. A customer with two orders and three login days now contributes six rows, and summing their amounts charges each order three times. [Operating Indexes](10-operating-indexes.md) explained how the database finds rows. Here the clauses decide what rows mean before the planner decides how to find them.

## 1. The working data

Run the setup in an empty PostgreSQL practice database. The examples share these tables. The deduplication exercise rolls back its delete. Reporting days, quarters and years use UTC when grouping `timestamptz` values.

```sql
CREATE TABLE departments (
  dept_id integer PRIMARY KEY,
  name text NOT NULL
);
CREATE TABLE employees (
  emp_id integer PRIMARY KEY,
  name text NOT NULL,
  dept_id integer REFERENCES departments,
  manager_id integer REFERENCES employees,
  salary numeric(10,2) NOT NULL
);
CREATE TABLE customers (
  cust_id integer PRIMARY KEY,
  name text NOT NULL,
  country text
);
CREATE TABLE orders (
  order_id integer PRIMARY KEY,
  cust_id integer NOT NULL REFERENCES customers,
  amount numeric(10,2) NOT NULL,
  status text NOT NULL,
  created_at timestamptz NOT NULL
);
CREATE TABLE logins (
  cust_id integer NOT NULL REFERENCES customers,
  login_day date NOT NULL,
  PRIMARY KEY (cust_id, login_day)
);
CREATE TABLE raw_contacts (id integer PRIMARY KEY, email text);

INSERT INTO departments VALUES
  (10, 'Engineering'), (20, 'Sales'), (30, 'HR'), (40, 'Legal');
INSERT INTO employees VALUES (1, 'Asha', NULL, NULL, 300000);
INSERT INTO employees VALUES (2, 'Bea', 10, 1, 180000),
  (6, 'Farid', 20, 1, 160000), (8, 'Hana', 30, 1, 90000);
INSERT INTO employees VALUES (3, 'Chen', 10, 2, 140000),
  (4, 'Dev', 10, 2, 140000), (5, 'Esa', 10, 2, 120000),
  (7, 'Gita', 20, 6, 170000);
INSERT INTO customers VALUES
  (1, 'Nila', 'US'), (2, 'Imani', 'CA'), (3, 'Bo', 'US'), (4, 'Sol', NULL);
INSERT INTO orders VALUES
  (101, 1, 100, 'paid',     '2025-03-02 09:00:00+00'),
  (102, 1, 200, 'paid',     '2025-03-02 09:00:00+00'),
  (201, 2, 200, 'paid',     '2025-03-01 12:00:00+00'),
  (202, 2, 100, 'paid',     '2025-04-01 00:00:00+00'),
  (203, 2,  80, 'paid',     '2025-07-08 12:00:00+00'),
  (204, 2, 120, 'paid',     '2025-10-11 12:00:00+00'),
  (301, 3,  75, 'refunded', '2025-05-02 12:00:00+00'),
  (302, 3,  30, 'pending',  '2025-04-01 00:00:00+00');
INSERT INTO logins VALUES
  (1, '2025-05-01'), (1, '2025-05-02'), (1, '2025-05-03'),
  (2, '2025-05-01'), (2, '2025-05-02'), (2, '2025-05-03'),
  (2, '2025-05-07'), (3, '2025-05-02');
INSERT INTO raw_contacts VALUES
  (1, 'crew@example.com'), (2, 'crew@example.com'),
  (3, 'billing@example.com'), (4, NULL), (5, NULL);
```

| Case | Rows to watch |
|---|---|
| Missing relationship | Asha is unassigned. Legal has no employees. |
| Tied order | Chen and Dev share a salary. Orders 101 and 102 share an instant. |
| Independent children | Nila has two orders and three login days. Sol has neither. |
| Missing report period | February and May have no paid orders. Imani has a paid order in every quarter. |

## 2. Logical query processing

Read the clauses in the order that defines the result. For this report, the output grain is one customer with at least two paid orders.

```sql
SELECT c.cust_id, COUNT(*) AS paid_count
FROM customers c JOIN orders o ON o.cust_id = c.cust_id
WHERE o.status = 'paid'
GROUP BY c.cust_id
HAVING COUNT(*) >= 2
ORDER BY paid_count DESC, c.cust_id;
```

| Logical step | Working rows in the example |
|---|---|
| `FROM` and `JOIN ... ON` | Eight joined order rows. |
| `WHERE` | Six paid order rows. |
| `GROUP BY` | One group for customer 1 with two orders and one for customer 2 with four. |
| `HAVING` | Both groups qualify. |
| Window functions and `SELECT` expressions | Return customer ID and count. With grouping, windows see the rows left after grouping and `HAVING`. |
| `DISTINCT`, outer `ORDER BY`, and `LIMIT` | Optional deduplication, final display order and row limit. Customer 2 appears before customer 1. |

`WHERE` cannot reference a `SELECT` alias or a window result from the same query level. Filter a computed window result in an enclosing query. PostgreSQL supports output aliases in `ORDER BY` and in some `GROUP BY` forms. An aggregate can be used in `HAVING` to filter groups. The optimizer can push filters into a scan or reorder work while preserving the query's semantics. [PostgreSQL SELECT](https://www.postgresql.org/docs/current/sql-select.html)

## 3. NULL and three-valued logic

Ordinary equality and inequality with a NULL operand produce `UNKNOWN`. `WHERE` keeps only rows with a true predicate. Use `IS NULL` to test for a missing value, and `IS NOT DISTINCT FROM` when two NULL values should compare as equivalent.

```sql
SELECT NULL = NULL AS ordinary_equal,
       NULL IS NOT DISTINCT FROM NULL AS null_safe_equal,
       NULL AND FALSE AS unknown_and_false,
       NULL OR TRUE AS unknown_or_true;
```

The results are NULL, true, false and true. For the question “which departments have no employees?”, this query reads Asha's NULL department along with 10, 20 and 30.

```sql
SELECT dept_id FROM departments
WHERE dept_id NOT IN (SELECT dept_id FROM employees);
```

It returns no rows. Legal's ID 40 differs from each known value, but `40 <> NULL` is unknown. The conjunction stays unknown and Legal is filtered out. An equal known value instead makes `NOT IN` false. If the subquery is empty, `NOT IN` is true, including for a NULL left operand. For a nonempty list, a NULL left operand can also make `NOT IN` unknown. Use a matching `NOT EXISTS` test for the department question in section 4. [PostgreSQL subquery expressions](https://www.postgresql.org/docs/current/functions-subquery.html)

`COUNT(*)` counts rows. `COUNT(dept_id)` counts rows with a known department, so the employee table gives eight and seven, respectively. `SUM` and `AVG` ignore NULL inputs and return NULL when there are no non-null inputs. `COUNT` yields zero when nothing counts. Other aggregates have their own rules. PostgreSQL's `array_agg`, for example, retains NULL elements. Use `COALESCE` when a default belongs in the result and `NULLIF(denominator, 0)` when a zero denominator should yield an undefined ratio. [PostgreSQL aggregate functions](https://www.postgresql.org/docs/current/functions-aggregate.html)

`GROUP BY` and `DISTINCT` put NULLs into one group for these comparisons. PostgreSQL permits multiple NULLs under a default `UNIQUE` constraint. `NOT NULL` or `NULLS NOT DISTINCT` can enforce a different policy. Specify `NULLS FIRST` or `NULLS LAST` when their display order is part of the result. [PostgreSQL uniqueness constraints](https://www.postgresql.org/docs/current/ddl-constraints.html)

## 4. Predicting joined rows

### Matching, preserving and filtering rows

An inner join emits one row per pair for which `ON` is true. An outer join also emits a NULL-padded row for each unmatched row on its preserved side. A cross join emits every possible pair. For a sample of employees, use only Asha, Bea, Farid and Hana on the left and all departments on the right.

| Join | Extra rows beyond matched pairs `(Bea, Engineering)`, `(Farid, Sales)`, `(Hana, HR)` |
|---|---|
| Inner | None |
| Left | `(Asha, NULL)` |
| Right | `(NULL, Legal)` |
| Full | `(Asha, NULL)` and `(NULL, Legal)` |

Now count employees earning above 150,000 in every department. `WHERE e.salary > 150000` after a left join rejects padded rows and rows such as Hana's that fail the check. Moving that salary test into `ON` changes which employees qualify for the match and preserves the department on the left.

```sql
SELECT d.dept_id, d.name, COUNT(e.emp_id) AS high_earners
FROM departments d
LEFT JOIN employees e ON e.dept_id = d.dept_id AND e.salary > 150000
GROUP BY d.dept_id, d.name
ORDER BY d.dept_id;
```

| Department | Salary check in `WHERE` | Salary check in `ON` |
|---|---:|---:|
| Engineering | 1 | 1 |
| Sales | 2 | 2 |
| HR | omitted | 0 |
| Legal | omitted | 0 |

The table uses a null-rejecting comparison. A predicate that is true on a NULL-padded row, such as `e.emp_id IS NULL`, can deliberately keep that row. Choose predicate placement from the result you need. [PostgreSQL joined tables](https://www.postgresql.org/docs/current/queries-table-expressions.html#QUERIES-JOIN)

### Testing existence and absence

```sql
SELECT c.cust_id FROM customers c
WHERE EXISTS (
  SELECT 1 FROM orders o WHERE o.cust_id = c.cust_id AND o.status = 'paid'
)
ORDER BY c.cust_id;

SELECT d.dept_id, d.name FROM departments d
WHERE NOT EXISTS (SELECT 1 FROM employees e WHERE e.dept_id = d.dept_id)
ORDER BY d.dept_id;
```

The first query returns 1 and 2, with one row per qualifying customer even when several orders match. This is a **semi-join**. The second returns only Legal, an **anti-join**. The physical plan may probe or combine sets, depending on cost. An equivalent anti-join here is `LEFT JOIN employees e ON e.dept_id = d.dept_id WHERE e.emp_id IS NULL`, using a right-side match identifier that is non-null on actual employee rows. A nullable payload column could be NULL even when a row matched.

### Joining the same table twice

```sql
SELECT e.name, e.salary, m.name AS manager, m.salary AS manager_salary
FROM employees e JOIN employees m ON m.emp_id = e.manager_id
WHERE e.salary > m.salary
ORDER BY e.emp_id;
```

The employee alias supplies the report and the manager alias supplies the referenced row. Gita earns 170,000 and Farid earns 160,000, so only Gita qualifies. Asha has no manager and contributes no matched pair.

### Controlling fan-out before aggregation

For customer 1, the paid-order join supplies amounts 100 and 200. Each amount is paired with three login days.

| Order | Matched login days | Amount reaching the sum |
|---|---|---:|
| 101 | May 1, 2 and 3 | 100 + 100 + 100 |
| 102 | May 1, 2 and 3 | 200 + 200 + 200 |

Summing the joined rows gives 900. Aggregate each child at customer grain first. The left joins then preserve all customers and combine at most one aggregate row per child with each customer.

```sql
WITH paid AS (
  SELECT cust_id, SUM(amount) AS spend
  FROM orders WHERE status = 'paid' GROUP BY cust_id
), login_days AS (
  SELECT cust_id, COUNT(*) AS day_count FROM logins GROUP BY cust_id
)
SELECT c.cust_id, COALESCE(p.spend, 0) AS spend,
       COALESCE(l.day_count, 0) AS day_count
FROM customers c LEFT JOIN paid p USING (cust_id)
LEFT JOIN login_days l USING (cust_id)
ORDER BY c.cust_id;
```

The result is `(1, 300, 3)`, `(2, 500, 4)`, `(3, 0, 1)`, `(4, 0, 0)`. `SUM(DISTINCT amount)` would collapse two separate orders that happened to cost the same. Choose the row grain before combining independent one-to-many paths.

## 5. Grouping and filtering aggregates

```sql
SELECT d.dept_id, d.name, COUNT(e.emp_id) AS headcount,
       AVG(e.salary) AS avg_salary,
       COUNT(e.emp_id) FILTER (WHERE e.salary > 150000) AS high_earners
FROM departments d LEFT JOIN employees e ON e.dept_id = d.dept_id
GROUP BY d.dept_id, d.name
ORDER BY d.dept_id;
```

| Department | Headcount | Average salary | High earners |
|---|---:|---:|---:|
| Engineering | 4 | 145,000 | 1 |
| Sales | 2 | 165,000 | 2 |
| HR | 1 | 90,000 | 0 |
| Legal | 0 | NULL | 0 |

The department ID keeps same-name departments separate. PostgreSQL also permits certain ungrouped columns when it recognizes that they are determined by a grouped primary key. Explicit grouping here states the grain and the fields shown. `COUNT(e.emp_id)` counts matched employees; `COUNT(*)` would count Legal's padded row. Append `HAVING COUNT(e.emp_id) > 0` before `ORDER BY` when the report should omit empty groups. `FILTER` changes which inputs count for one aggregate without changing the group itself. [PostgreSQL SELECT grouping rules](https://www.postgresql.org/docs/current/sql-select.html#SQL-GROUPBY)

## 6. Computing values without collapsing rows

A **window function** returns a value for each input row. `PARTITION BY` divides the input into groups. The window's `ORDER BY` supplies row and peer order. A **frame** is a subset of the partition that a frame-sensitive calculation such as running `SUM` reads for a particular row. The outer `ORDER BY` separately determines display order.

### Ranking and ties

```sql
SELECT name, salary,
       ROW_NUMBER() OVER (ORDER BY salary DESC, emp_id) AS row_num,
       RANK() OVER (ORDER BY salary DESC) AS rank,
       DENSE_RANK() OVER (ORDER BY salary DESC) AS dense_rank
FROM employees
WHERE dept_id = 10
ORDER BY salary DESC, emp_id;
```

| Name | Salary | Row number | Rank | Dense rank |
|---|---:|---:|---:|---:|
| Bea | 180,000 | 1 | 1 | 1 |
| Chen | 140,000 | 2 | 2 | 2 |
| Dev | 140,000 | 3 | 2 | 2 |
| Esa | 120,000 | 4 | 4 | 3 |

Use a tie-breaker for exact row selection. Keep salary alone in the windows that define peers. Adding `emp_id` there would separate Chen and Dev into different ranks.

### Peer frames and row-by-row frames

```sql
WITH march_sample AS (
  SELECT order_id, (created_at AT TIME ZONE 'UTC')::date AS order_day, amount
  FROM orders WHERE order_id IN (101, 102, 201)
)
SELECT order_id, order_day, amount,
       SUM(amount) OVER (ORDER BY order_day) AS through_day,
       SUM(amount) OVER (ORDER BY order_day, order_id
                         ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS through_row
FROM march_sample ORDER BY order_day, order_id;
```

| Order | Day | Amount | Through day | Through row |
|---|---|---:|---:|---:|
| 201 | March 1 | 200 | 200 | 200 |
| 101 | March 2 | 100 | 500 | 300 |
| 102 | March 2 | 200 | 500 | 500 |

With window ordering, PostgreSQL's default `RANGE` frame includes every row tied with the current ordering key. For row-by-row accumulation, `ROWS` plus a stable unique order makes the displayed sequence reproducible. A `ROWS` frame with ambiguous peer order can still choose an arbitrary first peer. [PostgreSQL window frames](https://www.postgresql.org/docs/current/tutorial-window.html)

### Neighbors and top rows by group

```sql
SELECT order_id, amount,
       LAG(amount) OVER (ORDER BY created_at, order_id) AS previous_amount
FROM orders WHERE cust_id = 2
ORDER BY created_at, order_id;
```

The amounts are 200, 100, 80 and 120. Their previous amounts are NULL, 200, 100 and 80. `LEAD` looks forward. These functions follow neighboring rows in the selected input. For period-over-period calculations, build every calendar period first.

For up to three employees per assigned department, use the same stable order in both a window and a scoped `LATERAL` lookup. These examples return no row for Legal and omit the unassigned employee.

```sql
WITH ranked AS (
  SELECT emp_id, dept_id, name, salary,
         ROW_NUMBER() OVER (PARTITION BY dept_id ORDER BY salary DESC, emp_id) AS rn
  FROM employees WHERE dept_id IS NOT NULL
)
SELECT dept_id, name, salary FROM ranked WHERE rn <= 3
ORDER BY dept_id, salary DESC, emp_id;

SELECT d.dept_id, top.name, top.salary
FROM departments d
CROSS JOIN LATERAL (
  SELECT emp_id, name, salary FROM employees e
  WHERE e.dept_id = d.dept_id
  ORDER BY salary DESC, emp_id LIMIT 3
) AS top
ORDER BY d.dept_id, top.salary DESC, top.emp_id;
```

Engineering returns Bea, Chen and Dev in both forms. An index on `(dept_id, salary DESC, emp_id)` can let the `LATERAL` form stop each probe early. Inspect actual plans on the intended number of groups. For top three **distinct salary levels**, use `DENSE_RANK()` ordered by salary alone. Engineering then includes Esa as well. Use a left join to the lookup when empty departments need a placeholder in the result.

## 7. Subqueries and common table expressions

A **scalar subquery** used as an expression must return one column and at most one row. Zero rows yield NULL. More than one raises an error. An aggregate such as `AVG` without `GROUP BY` produces one row, so it can serve as a scalar threshold.

A **correlated subquery** references the outer row. To find employees paid above their assigned department's average, both versions below restrict the candidate population to assigned employees.

```sql
SELECT e.emp_id, e.name
FROM employees e
WHERE e.dept_id IS NOT NULL
  AND e.salary > (SELECT AVG(peer.salary) FROM employees peer
                  WHERE peer.dept_id = e.dept_id)
ORDER BY e.emp_id;

WITH compared AS (
  SELECT emp_id, name, salary, AVG(salary) OVER (PARTITION BY dept_id) AS dept_avg
  FROM employees WHERE dept_id IS NOT NULL
)
SELECT emp_id, name FROM compared WHERE salary > dept_avg ORDER BY emp_id;
```

Both return Bea and Gita. If you remove the NULL filter, the window includes one partition for unassigned employees. The correlated equality has no matching department when the outer ID is NULL. Decide which behavior the product wants before using a rewrite. The physical cost depends on how the engine plans the subquery and the window.

A **common table expression (CTE)** names an intermediate result with `WITH`. In PostgreSQL 12 and later, an eligible nonrecursive `SELECT` without volatile functions normally folds into the parent when referenced once. Multiple references normally reuse a separately evaluated result. `MATERIALIZED` requests separate evaluation, and `NOT MATERIALIZED` can permit folding of eligible queries, with possible duplicate work. Compare plans if this choice changes how much data each step reads. [PostgreSQL CTE materialization](https://www.postgresql.org/docs/current/queries-with.html#QUERIES-WITH-CTE-MATERIALIZATION)

### Following a management chain

A **recursive CTE** starts from a seed and repeats its recursive step on the previous output until no rows remain. This query follows Gita's manager references and remembers the employee IDs already visited on the path.

```sql
WITH RECURSIVE chain AS (
  SELECT emp_id, name, manager_id, 0 AS depth, ARRAY[emp_id] AS visited
  FROM employees WHERE emp_id = 7
  UNION ALL
  SELECT m.emp_id, m.name, m.manager_id, c.depth + 1, c.visited || m.emp_id
  FROM chain c JOIN employees m ON m.emp_id = c.manager_id
  WHERE NOT (m.emp_id = ANY(c.visited))
)
SELECT name, depth FROM chain ORDER BY depth;
```

The trace is Gita at depth 0, Farid at 1 and Asha at 2. Starting from an imported employee in a cycle can revisit an ID. The path guard stops that branch before emitting a repeat. For example, `9 → 10 → 9` visits 9 and 10, then rejects the second 9. Traversing downward from a valid CEO would miss a disconnected cycle entirely. Use a separate integrity check when the goal is to find such cycles. A depth limit bounds work and can truncate a valid chain. [PostgreSQL recursive queries](https://www.postgresql.org/docs/current/queries-with.html#QUERIES-WITH-RECURSIVE)

## 8. Combining result sets

Set operations combine whole result rows with the same number of output columns and compatible types. This small example uses one column and explicitly orders the result.

```sql
WITH a(v) AS (VALUES (1), (1), (3), (NULL::integer)),
     b(v) AS (VALUES (1), (2), (NULL::integer))
SELECT v FROM a
UNION
SELECT v FROM b
ORDER BY v NULLS LAST;
```

| Operator in the middle | Sorted result |
|---|---|
| `UNION` | 1, 2, 3, NULL |
| `UNION ALL` | 1, 1, 1, 2, 3, NULL, NULL |
| `INTERSECT` | 1, NULL |
| `EXCEPT` | 3 |

Deduplication treats NULLs as equivalent within rows. Ask whether the output is one entry per observed person or one per event. Use `UNION ALL` when the output should retain multiplicity. [PostgreSQL combining queries](https://www.postgresql.org/docs/current/queries-union.html)

## 9. Views and precomputed results

A PostgreSQL **view** names a query. It stores the definition, and reads evaluate it against the read's database snapshot. A view can provide a stable query interface while the database plans the combined statement.

```sql
CREATE VIEW department_counts AS
SELECT d.dept_id, d.name, COUNT(e.emp_id) AS headcount
FROM departments d LEFT JOIN employees e ON e.dept_id = d.dept_id
GROUP BY d.dept_id, d.name;

SELECT dept_id, name, headcount FROM department_counts ORDER BY dept_id;
```

A view can expose selected rows or columns under database privileges. Verify whose privileges and row-level security policies apply. PostgreSQL view access normally uses the owner's underlying privileges and policies, while a `security_invoker` view uses the caller's. Tenant scope must come from the verified request boundary in [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md). Some simple views support automatic updates. `WITH CHECK OPTION` on such a view can reject writes through it that would leave the new row outside the view. [PostgreSQL views](https://www.postgresql.org/docs/current/sql-createview.html)

A **materialized view** stores the result of its defining query and can be indexed. It reads like a stored relation until it is refreshed.

```sql
CREATE MATERIALIZED VIEW cached_department_counts AS
SELECT dept_id, name, headcount FROM department_counts;

CREATE UNIQUE INDEX cached_department_counts_dept_id
  ON cached_department_counts (dept_id);

REFRESH MATERIALIZED VIEW CONCURRENTLY cached_department_counts;
```

Ordinary PostgreSQL refresh can block readers. `CONCURRENTLY` preserves read access while computing and reconciling the new result. It requires an already populated view with a qualifying unique index on plain columns covering every row. Only one refresh of a given view can run at a time. The schedule, runtime and missed attempts determine how old the last completed source snapshot can be. Define the freshness budget and monitor that age. [PostgreSQL materialized view refresh](https://www.postgresql.org/docs/current/sql-refreshmaterializedview.html)

| Choice | What readers get | Work and obligation |
|---|---|---|
| Ordinary view | The underlying query at its read snapshot | Execute the query for each read. |
| Materialized view | Stored results from the last usable refresh | Recompute on schedule and monitor source-data age. |
| Maintained summary table | A stored result updated by your write or projection logic | Coordinate updates, protect retries, and reconcile with the source. A same-transaction update can commit with the original write. |

[Denormalization](06-denormalization.md) develops the read-cost and repair trade-offs when the saved result becomes a maintained copy.

## 10. Checking physical execution

### Making an indexed predicate usable

A SQL predicate is **sargable** against an index when it can use that index to search or narrow the candidate range. These two predicates describe the same UTC reporting year for `orders.created_at`. The range can use the ordering of a B-tree on the timestamp.

```sql
SELECT order_id FROM orders
WHERE EXTRACT(YEAR FROM created_at AT TIME ZONE 'UTC') = 2025
ORDER BY order_id;

SELECT order_id FROM orders
WHERE created_at >= TIMESTAMPTZ '2025-01-01 00:00:00+00'
  AND created_at <  TIMESTAMPTZ '2026-01-01 00:00:00+00'
ORDER BY order_id;
```

Use the boundaries for the report's actual time zone. A case-insensitive comparison still needs its intended semantics, which can call for an expression index as in [Index Types](09-index-types.md). Check the operator, type and expression against the available index before changing a predicate.

### Comparing plans and observed work

| Join algorithm | Work done |
|---|---|
| Nested loop | For each outer row, find inner matches. A small inner scan or an indexed lookup can be cheap. |
| Hash join | Build a hash table for one input and probe it with the other for a compatible equality join. A large hash table can spill. |
| Merge join | Walk both inputs in join-key order. The plan obtains order from an index or a sort and pairs groups of repeated keys. |

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT c.cust_id, o.order_id
FROM customers c JOIN orders o ON o.cust_id = c.cust_id
WHERE o.status = 'paid';
```

The fixture is tiny. Use it to learn to read a plan, and test production choices with representative data and parameters. `ANALYZE` here executes the statement. Compare estimated to actual rows per execution, including `loops`. Node timings are inclusive of child work and averaged per loop. Use repeated work, buffer counts, filter removals and sort or hash spills to explain cost. A sequential scan can be appropriate even if an index is present. [Index Fundamentals](07-index-fundamentals.md) walks through estimate and buffer diagnosis. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)

### Continuing a page by key

For customer 1, the first descending page starts with order 102. This query takes the last order's timestamp and ID, so order 101 remains eligible even though the timestamp ties.

```sql
CREATE INDEX orders_customer_page ON orders (cust_id, created_at DESC, order_id DESC);

SELECT order_id, created_at, amount FROM orders
WHERE cust_id = 1
  AND (created_at, order_id) < (TIMESTAMPTZ '2025-03-02 09:00:00+00', 102)
ORDER BY created_at DESC, order_id DESC
LIMIT 20;
```

A compatible path can seek at the boundary instead of walking a skipped prefix. Filters, visibility checks, and returned rows still affect cost. Concurrent changes can affect later pages; a cursor alone gives position. [Access Patterns and Keys](01-access-patterns-and-keys.md) covers stable order and snapshot requirements. Select only the fields the caller needs. Smaller results can reduce transfer and make a covering index feasible. An exact count over a large PostgreSQL table must account for the tuples visible to the read. Use measured work before switching to an estimate or maintaining a count separately.

## 11. Query practice

Use the fixture to predict the result's grain and edge cases before running each query.

### 11.1 Second-highest salary

```sql
SELECT MAX(salary) AS second_highest FROM employees
WHERE salary < (SELECT MAX(salary) FROM employees);

SELECT DISTINCT salary FROM employees ORDER BY salary DESC LIMIT 1 OFFSET 1;
```

Both return 180,000 in the fixture. If only one distinct value exists, the first returns one row with NULL and the second returns zero rows. To return the employees at the second distinct level, compute `DENSE_RANK()` over salary and filter for rank 2 in an outer query.

### 11.2 Top three employees or pay levels

Use section 6 to predict both cutoffs in Engineering. Up to three employees returns Bea, Chen and Dev. Three distinct salary levels includes Esa. For an empty department, decide whether to omit it or keep a row with NULL employee fields.

### 11.3 Above a manager or an ancestor

The direct-manager query in section 4 returns Gita. For a question about *any ancestor*, start the recursive walk in section 7 from the employee, exclude depth 0 from the comparison, and test whether a manager along that path earns less. For a question about *every ancestor*, compare with the maximum ancestor salary and state the policy for an employee with none.

### 11.4 Counts including zero

Use the grouped department query from section 5 without `HAVING`. The result by department ID is `(10, 4)`, `(20, 2)`, `(30, 1)`, `(40, 0)`. A separate anti-join can answer the narrower question of which departments have none.

### 11.5 Previewing and removing duplicates

For the practice contacts, the product defines duplicates as rows with the same non-null email text and keeps the smallest ID. Missing addresses stay separate. Check the intended identity policy before applying this pattern to real data.

```sql
SELECT id, email FROM (
  SELECT id, email, ROW_NUMBER() OVER (PARTITION BY email ORDER BY id) AS rn
  FROM raw_contacts WHERE email IS NOT NULL
) AS ranked WHERE rn > 1 ORDER BY id;

BEGIN;
WITH ranked AS (
  SELECT id, ROW_NUMBER() OVER (PARTITION BY email ORDER BY id) AS rn
  FROM raw_contacts WHERE email IS NOT NULL
)
DELETE FROM raw_contacts r USING ranked q WHERE r.id = q.id AND q.rn > 1
RETURNING r.id;
ROLLBACK;
```

Both report ID 2, and the fixture is unchanged by the exercise. A live cleanup needs a way to coordinate conflicting writers until uniqueness is in force. Default PostgreSQL uniqueness on email permits multiple NULLs, matching the policy here. If other tables reference the removed IDs, decide how to preserve those relationships before deletion. [Operating Indexes](10-operating-indexes.md) discusses live unique index builds and validation.

### 11.6 Login streaks of three or more days

The table has at most one row per customer and login day. A raw event feed would first resolve each timestamp to a day in the product's time zone and deduplicate days. For consecutive days, the date and row number both increase by one, so their difference remains the same. A duplicate day increments the row number without moving the date and would spoil that grouping.

```sql
WITH numbered AS (
  SELECT cust_id, login_day,
         ROW_NUMBER() OVER (PARTITION BY cust_id ORDER BY login_day) AS rn
  FROM logins
)
SELECT cust_id, MIN(login_day) AS streak_start, MAX(login_day) AS streak_end,
       COUNT(*) AS streak_len
FROM numbered
GROUP BY cust_id, login_day - rn::integer
HAVING COUNT(*) >= 3
ORDER BY cust_id, streak_start;
```

Customers 1 and 2 both qualify for May 1–3. Customer 2's May 7 login becomes its own streak and is filtered out.

### 11.7 Monthly paid revenue including empty months

Generate one row per month. Interpret the calendar boundaries in UTC and keep the paid-status filter inside `ON` so the calendar survives. The example uses paid order amounts as its revenue measure and attributes them to the order's creation month.

```sql
CREATE VIEW monthly_paid_revenue_2025 AS
WITH months AS (
  SELECT start_local FROM generate_series(
    TIMESTAMP '2025-01-01 00:00:00', TIMESTAMP '2025-12-01 00:00:00',
    INTERVAL '1 month'
  ) AS s(start_local)
)
SELECT m.start_local::date AS month, COALESCE(SUM(o.amount), 0) AS revenue
FROM months m LEFT JOIN orders o
  ON o.created_at >= (m.start_local AT TIME ZONE 'UTC')
 AND o.created_at <  ((m.start_local + INTERVAL '1 month') AT TIME ZONE 'UTC')
 AND o.status = 'paid'
GROUP BY m.start_local;

SELECT month, revenue FROM monthly_paid_revenue_2025 ORDER BY month;
```

The result has 12 rows. March is 500, April is 100, July is 80 and October is 120. Every other month is zero. The paid order at April 1 00:00 UTC counts in April. A calendar table supplies the same preserved side in other engines.

### 11.8 Running totals and month-over-month growth

Use the dense report just created, so `LAG` really means the prior calendar month. Return NULL if the prior month has zero revenue or there is no prior row. A current month with zero revenue can still show a −100% change from a positive prior month.

```sql
WITH compared AS (
  SELECT month, revenue, LAG(revenue) OVER (ORDER BY month) AS prior_revenue
  FROM monthly_paid_revenue_2025
)
SELECT month, revenue,
       SUM(revenue) OVER (ORDER BY month
                          ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_total,
       ROUND(100.0 * (revenue - prior_revenue) / NULLIF(prior_revenue, 0), 1) AS mom_pct
FROM compared ORDER BY month;
```

| Month | Revenue | Running total | Month-over-month change |
|---|---:|---:|---:|
| January | 0 | 0 | NULL |
| February | 0 | 0 | NULL |
| March | 500 | 500 | NULL |
| April | 100 | 600 | −80.0% |
| May | 0 | 600 | −100.0% |
| June | 0 | 600 | NULL |

### 11.9 Customers active in every quarter

```sql
SELECT cust_id
FROM orders
WHERE status = 'paid'
  AND created_at >= TIMESTAMPTZ '2025-01-01 00:00:00+00'
  AND created_at <  TIMESTAMPTZ '2026-01-01 00:00:00+00'
GROUP BY cust_id
HAVING COUNT(DISTINCT DATE_TRUNC('quarter', created_at AT TIME ZONE 'UTC')) = 4
ORDER BY cust_id;
```

Only Imani (2) covered all four required UTC quarters. Repeating orders in one quarter contributes one distinct period. For a data-driven requirement list, check coverage of the actual set, such as `NOT EXISTS` a required period with no matching fact. Define what an empty requirement list should mean for the eligible population.

### 11.10 Median salary by department

```sql
SELECT d.dept_id, d.name,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY e.salary) AS interpolated,
       PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY e.salary) AS observed
FROM departments d LEFT JOIN employees e ON e.dept_id = d.dept_id
GROUP BY d.dept_id, d.name
ORDER BY d.dept_id;
```

Sales has 160,000 and 170,000, so the interpolated median is 165,000 and the discrete result is the observed 160,000. Both are NULL for Legal. [PostgreSQL ordered-set aggregates](https://www.postgresql.org/docs/current/functions-aggregate.html)

### 11.11 Pivoting revenue by quarter

Return one row per country with a paid order in the 2025 UTC reporting year, with zero for quarters where that country had none.

```sql
WITH paid AS (
  SELECT c.country, o.amount, EXTRACT(quarter FROM o.created_at AT TIME ZONE 'UTC') AS q
  FROM orders o JOIN customers c USING (cust_id)
  WHERE o.status = 'paid'
    AND o.created_at >= TIMESTAMPTZ '2025-01-01 00:00:00+00'
    AND o.created_at <  TIMESTAMPTZ '2026-01-01 00:00:00+00'
)
SELECT country,
       COALESCE(SUM(amount) FILTER (WHERE q = 1), 0) AS q1,
       COALESCE(SUM(amount) FILTER (WHERE q = 2), 0) AS q2,
       COALESCE(SUM(amount) FILTER (WHERE q = 3), 0) AS q3,
       COALESCE(SUM(amount) FILTER (WHERE q = 4), 0) AS q4
FROM paid GROUP BY country ORDER BY country;
```

Canada yields `(200, 100, 80, 120)` and the US `(300, 0, 0, 0)`. A report with categories that change at runtime can return `(country, quarter, revenue)` rows and pivot them at display time.

### 11.12 Latest order per customer

This query returns one row per customer with any order, across all statuses. The greatest order ID wins a timestamp tie.

```sql
SELECT DISTINCT ON (cust_id) cust_id, order_id, status, created_at
FROM orders
ORDER BY cust_id, created_at DESC, order_id DESC;
```

The selected order IDs are 102, 204 and 301. Sol has no row. To include Sol, use a `LEFT JOIN LATERAL ... ON TRUE` from customers and the same timestamp-and-ID order with `LIMIT 1`. The index from section 10 can support that lookup. To ask for the latest **paid** order, filter the candidates before choosing the latest row.

## 12. Checking a query before shipping it

| Check | Question to answer |
|---|---|
| Row grain | What does one result row represent, and can the join multiply facts? |
| Empty and missing inputs | Which parents, periods and NULLs should survive? What counts as a match? |
| Ties and time | Which rows are peers, and which clock and tie-breaker define the returned order? |
| Work and visibility | What runs per read or per refresh? What version of the result can the caller see? |

A correct query can return a stable order, preserve empty results and resume from a known boundary. The API defines how clients request those guarantees, carry the cursor and handle changes between requests. [REST API Design](12-rest-api-design.md)
