# SQL Queries

What the interviewer grades:

1. **Correctness under ugly cases**: NULLs, duplicates, ties, empty groups.
2. **Execution mental model**: what a query *means* (logical processing
   order) and what it *costs* (indexes, join algorithms). These are two separate layers.
3. **Cardinality awareness**: spotting the join that fans rows out before
   the aggregate double-counts. It is the most common production SQL bug.
4. **The data-layer toolbox**: a view, a materialized view and a summary table
   trade freshness against read cost and write cost. Connects to
   [caching](../07-read-path/01-caching-and-read-scaling.md) and
   [denormalization](05-normalization.md).

The signal interviewers listen for is naming the trap without being prompted:
"`NOT EXISTS`, not `NOT IN`, because `dept_id` is nullable."

---

## 1. The Working Schema

Every example in this note runs against one small schema. Learn the data, not
just the queries. Being able to *predict the output rows* is what separates
reading a query from knowing it.

```sql
CREATE TABLE departments (
    dept_id INT  PRIMARY KEY,
    name    TEXT NOT NULL
);

CREATE TABLE employees (
    emp_id     INT  PRIMARY KEY,
    name       TEXT NOT NULL,
    dept_id    INT  REFERENCES departments(dept_id),  -- NULL = unassigned
    manager_id INT  REFERENCES employees(emp_id),     -- NULL = CEO
    salary     NUMERIC(10,2) NOT NULL,
    hired_on   DATE NOT NULL
);

CREATE TABLE customers (
    cust_id INT  PRIMARY KEY,
    name    TEXT NOT NULL,
    country TEXT
);

CREATE TABLE orders (
    order_id   INT PRIMARY KEY,
    cust_id    INT NOT NULL REFERENCES customers(cust_id),
    amount     NUMERIC(10,2) NOT NULL,
    status     TEXT NOT NULL,          -- 'paid' | 'refunded' | 'pending'
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE logins (
    cust_id   INT  NOT NULL REFERENCES customers(cust_id),
    login_day DATE NOT NULL,
    PRIMARY KEY (cust_id, login_day)
);
```

Sample data (the rows every example refers back to):

```
departments                     employees
dept_id | name                  emp_id | name  | dept_id | manager_id | salary
--------+------------           -------+-------+---------+------------+--------
10      | Engineering           1      | Asha  | NULL    | NULL       | 300000   <- CEO, no dept
20      | Sales                 2      | Bea   | 10      | 1          | 180000
30      | HR                    3      | Chen  | 10      | 2          | 140000   <- tie with Dev
40      | Legal    <- empty     4      | Dev   | 10      | 2          | 140000
                                5      | Esa   | 10      | 2          | 120000
                                6      | Farid | 20      | 1          | 160000
                                7      | Gita  | 20      | 6          | 170000   <- earns more than manager
                                8      | Hana  | 30      | 1          |  90000
```

The planted traps: one employee with a NULL `dept_id` (Asha), one empty
department (Legal), one salary tie (Chen/Dev), one employee out-earning her
manager (Gita). Nearly every classic interview question hits at least one.

Dialect: PostgreSQL, with MySQL differences flagged where they matter.

---

## 2. Logical Query Processing Order

A `SELECT` statement is *written* in one order but *evaluated* (logically) in another:

```
 written order              logical evaluation order
 -------------              ------------------------
 SELECT       ─┐            1. FROM + JOINs      build the working row set
 FROM          │            2. WHERE             filter rows        (no aggregates, no aliases)
 JOIN ... ON   │            3. GROUP BY          collapse to groups
 WHERE         ├──────►     4. HAVING            filter groups      (aggregates OK)
 GROUP BY      │            5. SELECT            compute expressions, window functions
 HAVING        │            6. DISTINCT          dedupe result rows
 ORDER BY      │            7. ORDER BY          sort               (aliases OK now)
 LIMIT        ─┘            8. LIMIT / OFFSET    cut
```

Almost every "why doesn't this work?" question resolves from this diagram:

| Question | Answer from the order |
|---|---|
| Why can't `WHERE` use my `SELECT` alias? | `WHERE` (step 2) runs before `SELECT` (step 5), so the alias does not exist yet. `ORDER BY` (step 7) runs after, so it *can* use the alias. |
| Why can't `WHERE` contain `SUM(...)`? | Aggregates need groups; groups don't exist until step 3. That's what `HAVING` is for. |
| Why can't I filter on `ROW_NUMBER()` in `WHERE`? | Window functions are computed in step 5, after `WHERE`. You must wrap the query in a subquery or CTE, or use `QUALIFY` in engines that support it (BigQuery and Snowflake; Postgres does not). |
| Why does `DISTINCT` not remove my "duplicates"? | It runs on the final `SELECT` list (step 6). If any selected column differs, rows aren't duplicates. |

Say this caveat out loud in an interview. The order above is the logical order, and it defines what the query *means*. The optimizer may physically reorder anything (push filters into scans, reorder joins) as long as the result is equivalent. Semantics and execution are separate layers, and mixing them up is a mid-level signal.

---

## 3. NULL and Three-Valued Logic

NULL is where most interview queries silently break, so it comes before joins.

NULL is not a value. It means *unknown*. Any comparison with NULL yields
`UNKNOWN`, not false, and `WHERE` keeps only the rows where the predicate is
`TRUE`:

```sql
SELECT NULL = NULL;     -- NULL (unknown), not true
SELECT NULL <> 5;       -- NULL (unknown), not true
SELECT NULL AND FALSE;  -- FALSE (false wins in AND)
SELECT NULL OR TRUE;    -- TRUE  (true wins in OR)
```

The consequences you must know cold:

**1. `NOT IN` against a nullable column returns zero rows.**

```sql
-- "departments that have no employees" — WRONG
SELECT * FROM departments
WHERE dept_id NOT IN (SELECT dept_id FROM employees);
-- returns 0 rows, not Legal!
```

Why: the subquery returns `{NULL, 10, 20, 30}` (Asha's NULL is in there).
`40 NOT IN (NULL, 10, 20, 30)` expands to
`40 <> NULL AND 40 <> 10 AND ...`. The term `40 <> NULL` is `UNKNOWN`, which
makes the whole `AND` chain `UNKNOWN`, and `WHERE` drops that row. One NULL in
the list means **no row ever passes**. The fix is `NOT EXISTS` (Section 4.4),
which checks whether a matching row exists instead of comparing values.

**2. Aggregates skip NULLs, except `COUNT(*)`.**

```sql
SELECT COUNT(*),          -- 8   counts rows
       COUNT(dept_id),    -- 7   counts non-NULL values (Asha excluded)
       AVG(salary)        -- ignores NULL salaries (none here, but say it)
FROM employees;
```

`AVG` ignoring NULLs is usually what you want. `COUNT(col)` vs `COUNT(*)` is a
deliberate choice, and Section 11.4 relies on the difference.

**3. NULLs and sorting/uniqueness.** `ORDER BY col` puts NULLs last in
Postgres ascending (first in descending). `NULLS FIRST/LAST` makes the choice
explicit. In standard SQL, `UNIQUE` allows multiple NULLs because NULLs are not
equal to each other, but `GROUP BY` and `DISTINCT` treat all NULLs as one group.
Name this inconsistency in an interview, because it shows you have hit it in practice.

**4. `COALESCE` and `NULLIF` are the tools.** `COALESCE(x, 0)` supplies a
default, and `NULLIF(denominator, 0)` turns division by zero into NULL instead of
an error (Section 11.8 uses it).

---

## 4. Joins: The Complete Treatment

### 4.1 The four joins, on real rows

A join is a filtered cross product: pair every row of A with every row of B,
keep pairs where `ON` is true, then (for outer joins) add back the unmatched
rows padded with NULLs.

Using a subset of employees, `(Asha, dept NULL)`, `(Bea, 10)`, `(Farid, 20)`,
and `(Hana, 30)`, against all four departments:

```
INNER JOIN                          LEFT JOIN (employees LEFT JOIN departments)
keep only matched pairs             everything from INNER, plus unmatched left rows

Bea   | 10 | Engineering            Bea   | 10   | Engineering
Farid | 20 | Sales                  Farid | 20   | Sales
Hana  | 30 | HR                     Hana  | 30   | HR
                                    Asha  | NULL | NULL      <- kept, padded
(Asha dropped: NULL matches
 nothing; Legal dropped)

RIGHT JOIN                          FULL OUTER JOIN
everything from INNER, plus         INNER + unmatched from BOTH sides
unmatched right rows

Bea   | 10 | Engineering            Bea   | 10   | Engineering
Farid | 20 | Sales                  Farid | 20   | Sales
Hana  | 30 | HR                     Hana  | 30   | HR
NULL  | 40 | Legal    <- kept       Asha  | NULL | NULL      <- unmatched left
                                    NULL  | 40   | Legal     <- unmatched right
```

Two things to narrate. Asha's `NULL` `dept_id` matches *nothing*, not even a
NULL on the other side, because `NULL = NULL` is unknown (Section 3). And `RIGHT JOIN`
is just `LEFT JOIN` with the tables swapped. Write left joins consistently so that
reviewers read every join the same way.

`CROSS JOIN` (no `ON`) is the raw cross product. It is rarely what you want, except
when you build a calendar × customer grid on purpose to find *missing* activity.

### 4.2 The classic trap: `ON` vs `WHERE` on an outer join

This is the join question interviewers ask most often at every level. The answer follows from the processing order (Section 2): `ON` takes part in building the joined row set (step 1), and `WHERE` filters after that (step 2).

"All departments and their count of high earners (salary > 150k), **including
departments with none**":

```sql
-- WRONG: the WHERE silently converts LEFT JOIN to INNER JOIN
SELECT d.name, COUNT(e.emp_id)
FROM departments d
LEFT JOIN employees e ON e.dept_id = d.dept_id
WHERE e.salary > 150000          -- HR's row is (Hana, 90000)? filtered.
GROUP BY d.name;                 -- Legal's row is (NULL, NULL)? NULL > 150000
                                 -- is UNKNOWN -> filtered. Both gone.
name        | count
------------+------
Engineering | 1
Sales       | 2

-- RIGHT: filter on the nullable side lives in ON
SELECT d.name, COUNT(e.emp_id)
FROM departments d
LEFT JOIN employees e ON e.dept_id = d.dept_id
                     AND e.salary > 150000
GROUP BY d.name;

name        | count
------------+------
Engineering | 1
Sales       | 2
HR          | 0      <- preserved
Legal       | 0      <- preserved
```

The rule: **a `WHERE` predicate on the nullable side of an outer join rejects
the NULL-padded rows and collapses the join to an inner join.** If the intent is
"keep unmatched rows", the predicate belongs in `ON`. (For `INNER JOIN`,
`ON` and `WHERE` are semantically identical, so placement is only a style choice.)

The one legitimate `WHERE` on the nullable side is the `IS NULL` anti-join
test, which the next section covers.

### 4.3 Semi-joins: "has at least one" with `EXISTS`

"Customers who have at least one paid order." A join would *duplicate* the
customer once per order and then need `DISTINCT`. That is a smell, because you
are deduping to repair fan-out you created. The intent is a **semi-join**: filter A by
existence in B, never producing B's columns.

```sql
SELECT c.*
FROM customers c
WHERE EXISTS (
    SELECT 1 FROM orders o
    WHERE o.cust_id = c.cust_id AND o.status = 'paid'
);
```

`EXISTS` stops at the first matching row (no counting, no dedup). `IN` works
too, and optimizers usually treat them the same. `EXISTS` generalizes to
multi-column conditions and has no NULL trap.

### 4.4 Anti-joins: "has none", with `NOT EXISTS` instead of `NOT IN`

"Departments with no employees" has two correct forms:

```sql
-- Form 1: NOT EXISTS (preferred: intent-revealing, NULL-safe)
SELECT d.*
FROM departments d
WHERE NOT EXISTS (SELECT 1 FROM employees e WHERE e.dept_id = d.dept_id);

-- Form 2: LEFT JOIN ... IS NULL (older idiom, same plan usually)
SELECT d.*
FROM departments d
LEFT JOIN employees e ON e.dept_id = d.dept_id
WHERE e.emp_id IS NULL;          -- only the NULL-padded (unmatched) rows survive
```

Both return Legal. `NOT IN` returns nothing (Section 3). The sentence to say in an interview: "`NOT IN` and `NOT EXISTS` differ exactly when the subquery can produce NULLs, so I default to `NOT EXISTS`."

### 4.5 Self-joins

A table joined to itself. The database does not know that both sides are the same table; it sees two aliases. The canonical case is employees and their managers.

```sql
SELECT e.name, e.salary, m.name AS manager, m.salary AS manager_salary
FROM employees e
JOIN employees m ON m.emp_id = e.manager_id
WHERE e.salary > m.salary;

name | salary | manager | manager_salary
-----+--------+---------+---------------
Gita | 170000 | Farid   | 160000
```

Note the join direction, `e.manager_id = m.emp_id`. The CEO (NULL `manager_id`) drops out of the inner join. That is correct here, but say so.

### 4.6 The fan-out trap: join cardinality before aggregation

This is the most common *production* SQL bug. Joining two one-to-many relations off
the same parent multiplies rows, and aggregates then double-count.

Customer 1 has **2 orders** (100 + 200) and **3 logins**:

```sql
-- WRONG: orders × logins = 6 rows per customer
SELECT c.cust_id, SUM(o.amount)
FROM customers c
JOIN orders o USING (cust_id)
JOIN logins l USING (cust_id)
GROUP BY c.cust_id;
-- SUM = (100+200) × 3 logins = 900, not 300
```

```
customer 1 ──┬── order 100 ──┬── login d1     each order row is repeated
             │               ├── login d2     once per login row:
             │               └── login d3     2 × 3 = 6 joined rows
             └── order 200 ──┬── login d1
                             ├── login d2
                             └── login d3
```

Fix: **aggregate each many-side independently, then join the aggregates.**
That leaves one row per key on each side, so no fan-out is possible:

```sql
WITH order_agg AS (
    SELECT cust_id, SUM(amount) AS total_spend FROM orders GROUP BY cust_id
),
login_agg AS (
    SELECT cust_id, COUNT(*) AS login_count FROM logins GROUP BY cust_id
)
SELECT c.cust_id, COALESCE(o.total_spend, 0), COALESCE(l.login_count, 0)
FROM customers c
LEFT JOIN order_agg o USING (cust_id)
LEFT JOIN login_agg l USING (cust_id);
```

The habit to demonstrate is to state the cardinality of each join edge before you aggregate over any join ("customers→orders is 1:N, so after this join I have one row per order, not per customer"). `COUNT(DISTINCT ...)` can patch a count, but it cannot patch a `SUM`. Pre-aggregation is the real fix. If you add `DISTINCT` to "fix" a number, the join has fanned out.

---

## 5. Aggregation: GROUP BY and HAVING

`GROUP BY` collapses the row set to one row per distinct key combination.
After it, only group keys and aggregates exist. A bare column that is not in the
key has no defined answer ("which row's value?"), and Postgres rejects it.
MySQL with `ONLY_FULL_GROUP_BY` disabled picks an *arbitrary* row instead. That
causes nondeterministic bugs, so mention it if MySQL comes up.

```sql
SELECT d.name,
       COUNT(e.emp_id)                            AS headcount,
       ROUND(AVG(e.salary), 0)                    AS avg_salary,
       COUNT(*) FILTER (WHERE e.salary > 150000)  AS high_earners   -- PG; CASE elsewhere
FROM departments d
LEFT JOIN employees e ON e.dept_id = d.dept_id
GROUP BY d.name
HAVING COUNT(e.emp_id) > 0;      -- HAVING filters groups, WHERE filters rows

name        | headcount | avg_salary | high_earners
------------+-----------+------------+-------------
Engineering | 4         | 145000     | 1
Sales       | 2         | 165000     | 2
HR          | 1         | 90000      | 0
```

Details to state in an interview:

- `COUNT(e.emp_id)` not `COUNT(*)` under a LEFT JOIN: Legal's NULL-padded row
  would make `COUNT(*)` return 1 for an empty department. `COUNT(e.emp_id)`
  counts non-NULL values → 0. (Here `HAVING` drops Legal anyway; without it,
  the distinction is the whole answer.)
- `FILTER (WHERE ...)` is conditional aggregation, the pivot primitive
  (Section 11.11). Portable form: `SUM(CASE WHEN ... THEN 1 ELSE 0 END)`.
- `WHERE` vs `HAVING` is not a style choice: `WHERE` prunes rows *before*
  grouping (cheaper, can use indexes); `HAVING` can see aggregates. Filter as
  early as the semantics allow.

---

## 6. Window Functions

The single highest-yield topic for interview queries. An aggregate collapses
rows; a **window function computes an aggregate-like value while keeping every
row**. `OVER` defines what each row can "see":

```
OVER ( PARTITION BY dept_id    -- reset per group   (like GROUP BY, but no collapse)
       ORDER BY salary DESC    -- ordering within the partition
       ROWS BETWEEN ...  )     -- the frame: which neighbours are visible
```

### 6.1 Ranking: ROW_NUMBER vs RANK vs DENSE_RANK

The difference appears only on ties. That is why the schema has one
(Chen/Dev, both 140000):

```sql
SELECT name, salary,
       ROW_NUMBER() OVER w AS row_num,
       RANK()       OVER w AS rank,
       DENSE_RANK() OVER w AS dense_rank
FROM employees
WHERE dept_id = 10
WINDOW w AS (ORDER BY salary DESC);

name | salary | row_num | rank | dense_rank
-----+--------+---------+------+-----------
Bea  | 180000 | 1       | 1    | 1
Chen | 140000 | 2       | 2    | 2     <- tie
Dev  | 140000 | 3       | 2    | 2     <- tie
Esa  | 120000 | 4       | 4    | 3
          arbitrary! ─┘      └─ gap      └─ no gap
```

- `ROW_NUMBER` breaks ties arbitrarily. The result is nondeterministic unless you add a
  tiebreaker (`ORDER BY salary DESC, emp_id`). Saying this without being asked is a
  staff-level signal.
- `RANK` gives ties equal rank and leaves gaps (1,2,2,4); `DENSE_RANK` doesn't
  (1,2,2,3). "Third-highest **salary**" wants `DENSE_RANK`; "exactly three
  **rows**" wants `ROW_NUMBER`. The choice answers the question "what about ties?"

### 6.2 Frames: the RANGE vs ROWS gotcha

For a running total, the default frame is wrong in a subtle way. With
`ORDER BY` and no explicit frame, the default is
`RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW`. The RANGE frame includes all
**peers** (rows equal in the ordering key):

```sql
-- two orders on the same day, amounts 100 and 50, earlier day had 200
SELECT created_at::date AS day, amount,
       SUM(amount) OVER (ORDER BY created_at::date)          AS range_sum,  -- default
       SUM(amount) OVER (ORDER BY created_at::date
                         ROWS BETWEEN UNBOUNDED PRECEDING
                              AND CURRENT ROW)               AS rows_sum
FROM orders;

day        | amount | range_sum | rows_sum
-----------+--------+-----------+---------
2025-03-01 | 200    | 200       | 200
2025-03-02 | 100    | 350       | 300     <- RANGE saw its peer (the 50)
2025-03-02 | 50     | 350       | 350
```

For row-accurate running totals, **write the `ROWS` frame explicitly**. The
default only equals `ROWS` when the ordering key is unique.

### 6.3 LAG and LEAD: looking at neighbours

`LAG(x)` is the previous row's value within the partition; `LEAD(x)` the next.
This is the tool for deltas, growth rates (11.8), and gap detection (11.6).

```sql
SELECT month, revenue,
       revenue - LAG(revenue) OVER (ORDER BY month) AS mom_delta
FROM monthly_revenue;
-- first row's LAG is NULL — decide explicitly: keep NULL or COALESCE
```

### 6.4 Top-N per group: the canonical pattern

"Top 3 earners per department" is the most-asked SQL interview question.
Window functions cannot go in `WHERE` (Section 2), so the query wraps them in a subquery:

```sql
SELECT name, dept_id, salary
FROM (
    SELECT e.*,
           DENSE_RANK() OVER (PARTITION BY dept_id
                              ORDER BY salary DESC) AS rnk
    FROM employees e
) ranked
WHERE rnk <= 3;
```

Performance note for the follow-up "what if employees has 100M rows and you
want top-3 per department for 50 departments?": the window scans everything.
A `LATERAL` join runs an index-served top-3 probe per department instead:

```sql
SELECT d.name, top.name, top.salary
FROM departments d
CROSS JOIN LATERAL (
    SELECT name, salary FROM employees e
    WHERE e.dept_id = d.dept_id
    ORDER BY salary DESC
    LIMIT 3                       -- served by index (dept_id, salary DESC)
) top;
```

Windows for one-pass analytics over everything; `LATERAL` for few groups ×
big table with the right index.

---

## 7. Subqueries and CTEs

**Scalar subquery**: returns one value, usable as an expression:

```sql
SELECT name, salary FROM employees
WHERE salary > (SELECT AVG(salary) FROM employees);
```

**Correlated subquery**: references the outer row and logically re-runs for each row:

```sql
-- employees earning above their own department's average
SELECT e.name, e.salary
FROM employees e
WHERE e.salary > (SELECT AVG(salary) FROM employees e2
                  WHERE e2.dept_id = e.dept_id);
```

Correct, but it costs O(rows × subquery) if the optimizer does not decorrelate it. The
window rewrite computes the same result in one pass. Mention the rewrite in an interview:

```sql
SELECT name, salary
FROM (SELECT e.*, AVG(salary) OVER (PARTITION BY dept_id) AS dept_avg
      FROM employees e) t
WHERE salary > dept_avg;
```

**CTEs (`WITH`)** name intermediate steps. They have the same semantics as nested derived
tables, but they read top-down and document themselves (see 4.6). One
Postgres detail: before PG 12, CTEs were optimization fences and were always
materialized. Since PG 12 they are inlined unless you write `AS MATERIALIZED`,
which you occasionally use on purpose to pin a plan.

**Recursive CTEs** answer the question "how do you query a hierarchy?":

```sql
WITH RECURSIVE chain AS (
    -- base case: the CEO
    SELECT emp_id, name, manager_id, 1 AS depth
    FROM employees
    WHERE manager_id IS NULL
  UNION ALL
    -- recursive step: everyone reporting to someone already in the chain
    SELECT e.emp_id, e.name, e.manager_id, c.depth + 1
    FROM employees e
    JOIN chain c ON e.manager_id = c.emp_id
)
SELECT * FROM chain ORDER BY depth;

name  | depth
------+------
Asha  | 1
Bea   | 2      Farid | 2     Hana | 2
Chen  | 3      Dev   | 3     Esa  | 3     Gita | 3
```

It is an iterated breadth-first search: each pass joins the previous frontier against the table
until no new rows appear. A cycle in the data (a→b→a) makes this loop forever, so
guard it with a depth cap (`WHERE depth < 20`) or track visited ids in an array.
For hot reads on a deep hierarchy, the alternatives are materialized paths or closure
tables, which are a [denormalization trade](05-normalization.md).

---

## 8. Set Operations

```sql
SELECT cust_id FROM orders WHERE status = 'paid'
UNION                -- dedupes (cost: sort/hash of the whole result!)
SELECT cust_id FROM logins;

UNION ALL            -- keeps duplicates — no dedup cost
INTERSECT            -- in both        (MySQL 8.0.31+ only)
EXCEPT               -- in 1st, not 2nd (MySQL: 8.0.31+; Oracle calls it MINUS)
```

Two things to say. `UNION` dedupes, and you pay for it, so default to
`UNION ALL` unless duplicate removal is a requirement. In review, treat a bare
`UNION` as a question: did you mean to dedupe? Set operations also compare entire rows
and treat NULLs as equal, unlike `=`. That inconsistency matters, because `INTERSECT` can match rows that a join cannot.

---

## 9. Views and Materialized Views

The three tools are the view, the materialized view and the summary table. Each one sits at a different point in the same trade-off: read cost against freshness against write and maintenance cost.

### 9.1 A view is a named query, not a performance tool

```sql
CREATE VIEW active_high_earners AS
SELECT e.emp_id, e.name, d.name AS department, e.salary
FROM employees e
JOIN departments d USING (dept_id)
WHERE e.salary > 150000;
```

Nothing is stored. Querying the view inlines the definition into
your query, and the optimizer plans the combined query, so a view is exactly as
fast as its underlying query. Views buy:

- **Abstraction / contract**: consumers see a stable shape while you refactor
  base tables underneath.
- **Security**: expose a column- or row-subset and `GRANT` on the view, not
  the tables. (Row-level: `WHERE region = current_setting('app.region')`-style
  predicates baked into the view.)
- **DRY**: one blessed definition of "active customer" instead of five
  drifting copies in five reports.

A view is *updatable* (you can `INSERT`/`UPDATE` through it) only when it maps
unambiguously to one base table: a single table, with no aggregates, `DISTINCT`, or
`GROUP BY`. `WITH CHECK OPTION` makes writes through the view respect its
`WHERE`. You cannot insert a row that the view could not see. Without the option, that
silent escape is allowed.

### 9.2 A materialized view is a precomputed result stored as a table

```sql
CREATE MATERIALIZED VIEW dept_stats AS
SELECT d.dept_id, d.name,
       COUNT(e.emp_id)         AS headcount,
       AVG(e.salary)           AS avg_salary,
       MAX(e.salary)           AS max_salary
FROM departments d
LEFT JOIN employees e USING (dept_id)
GROUP BY d.dept_id, d.name;

-- reads are now index-served table reads, not join+aggregate:
CREATE UNIQUE INDEX ON dept_stats (dept_id);
SELECT * FROM dept_stats WHERE dept_id = 10;
```

The result is stored on disk and does not track base-table changes.
That is the whole trade. You get an indexed table read in exchange for accepting a
**staleness window** and a **refresh obligation**.

```
writes ──► base tables ──── REFRESH (scheduled) ────► dept_stats ──► readers
                       ▲                          ▲
                       └── everything between two refreshes is invisible
                           to readers = the staleness window
```

Postgres specifics that interviewers probe:

- `REFRESH MATERIALIZED VIEW dept_stats` recomputes from scratch and takes a
  lock that **blocks readers** for the duration.
- `REFRESH MATERIALIZED VIEW CONCURRENTLY dept_stats` builds the new result
  alongside, then diffs; readers keep reading the old version throughout.
  It requires a **unique index** on the matview. This is the production default.
- **No automatic refresh in Postgres.** You own the schedule (cron, pg_cron,
  or a refresh after a batch load). Oracle can do incremental "fast refresh"
  from materialized view logs. SQL Server's indexed views are maintained
  synchronously, which adds cost to every write. Engines differ here, so
  "materialized view" names a storage idea, not one behaviour.

### 9.3 Choosing: view vs. matview vs. summary table

| | View | Materialized view | Summary table (app/trigger-maintained) |
|---|---|---|---|
| Storage | none | full result | full result |
| Freshness | always current | stale until refresh | current-ish (as good as your update code) |
| Read cost | full underlying query | indexed table read | indexed table read |
| Write cost | none | none (deferred to refresh) | every write pays the increment |
| Refresh cost | None | full recompute (PG) | incremental by construction |
| Failure mode | slow reads | **stale reads** | **drift** (update bug ⇒ silently wrong forever) |

Decision procedure, as you'd narrate it:

1. Is the underlying query cheap, or is the point abstraction/security?
   → **view**. A view is never a performance tool.
2. Is the query expensive, read often, and is staleness of minutes-to-hours
   acceptable (dashboards, leaderboards, reporting)?
   → **materialized view**, refreshed `CONCURRENTLY` on a schedule. State the
   staleness budget out loud. A matview without a stated refresh policy is an
   unfinished design.
3. Staleness budget ≈ zero, or the recompute is too big to run repeatedly?
   → **summary table** with incremental maintenance (trigger or transactional
   app logic), accepting write amplification and drift risk (mitigate with a
   periodic full-recompute reconciliation job).
4. Read scaling beyond one node, or sub-ms latency?
   → that is [caching territory](../07-read-path/01-caching-and-read-scaling.md). A matview
   is an in-database cache. Redis is the next layer out, with weaker
   consistency and no SQL.

The whole table is an economics question from [denormalization](05-normalization.md):
precompute the joins and aggregates that readers repeat, and pay with freshness or
write cost. A materialized view is the form the database manages for you.

---

## 10. Query Performance: What the Engine Actually Does

Enough optimizer literacy to survive follow-ups; depth lives in
[Index Fundamentals](07-index-fundamentals.md) and
[database-storage-engines.md](../04-storage/03-database-storage-engines.md).

### 10.1 Sargability: can the predicate use an index?

An index on `created_at` stores *raw* values in order. Wrap the column in a
function and the stored order no longer answers your question:

```sql
-- NOT sargable: function on the column — full scan
WHERE EXTRACT(YEAR FROM created_at) = 2025
WHERE lower(email) = 'x@y.com'
WHERE amount * 1.1 > 500

-- Sargable: column bare on one side, computation moved to constants
WHERE created_at >= '2025-01-01' AND created_at < '2026-01-01'
WHERE email = 'x@y.com'              -- or: expression index ON lower(email)
WHERE amount > 500 / 1.1
```

Same trap in disguise: implicit casts (`WHERE varchar_col = 123`) and leading
wildcards (`LIKE '%gmail.com'` cannot walk a B-tree; trigram indexes are the
Postgres escape hatch). The half-open date range (`>= ... AND < ...`) also
avoids timestamp-boundary bugs. Use it by default.

### 10.2 Join algorithms, one line each

| Algorithm | How | Planner picks it when |
|---|---|---|
| Nested loop | for each outer row, probe inner | outer is small **and** inner probe is indexed |
| Hash join | build hash table on smaller side, probe with larger | large unsorted inputs, equi-join |
| Merge join | walk both sides in sort order | both sides already sorted (indexes / prior sort) |

Why care: it explains plan flips. The 10-row → 10M-row nested-loop disaster is
usually a row-estimate error, which is the first thing to check in a plan.

### 10.3 Reading EXPLAIN ANALYZE: the 30-second triage

```
EXPLAIN (ANALYZE, BUFFERS) SELECT ...
```

1. **Estimated vs. actual rows**: off by 100×? Stale stats (`ANALYZE` the
   table) or correlated columns; every downstream choice was made on bad data.
2. **Seq scan on a big table under a selective filter**: missing or
   non-sargable index.
3. **Where the time actually goes**: the deepest node with big actual-time,
   not the top line.
4. **Sorts/hashes spilling to disk** (`external merge`): fix with `work_mem`, or with a
   plan that does not need the sort.

### 10.4 Two staff-level defaults

**Keyset pagination, not OFFSET.** `OFFSET 100000 LIMIT 20` *reads and
discards* 100k rows. Page 5000 costs 5000× as much as page 1, and rows shift
between pages under concurrent writes.

```sql
WHERE (created_at, order_id) < (:last_created_at, :last_order_id)
ORDER BY created_at DESC, order_id DESC
LIMIT 20;      -- constant cost per page, needs index on (created_at, order_id)
```

**`SELECT *` is a cost, not a style issue.** It drags unused columns across the
wire, and it blocks index-only scans. A query that an index on `(cust_id, amount)`
could answer alone must still visit the heap for columns nobody reads.

**`COUNT(*)` on a big MVCC table is O(n).** Visibility rules mean the count
is not stored anywhere. Say "estimate from `pg_class.reltuples`, or maintain a counter"
before the interviewer asks.

---

## 11. The Classic Query Bank

Twelve canonical problems. For each one, the trap comes first, then the query. All run on
Section 1's schema and data, so predict the output from those rows before you read it.

### 11.1 Second-highest salary

Trap: ties and the empty case. Salaries: 300k, 180k, 170k, 160k, 140k×2, ...

```sql
-- A. Scalar subquery: returns NULL when no second-highest exists (often required)
SELECT MAX(salary) AS second_highest
FROM employees
WHERE salary < (SELECT MAX(salary) FROM employees);     -- 180000

-- B. DISTINCT + OFFSET: returns *zero rows* instead of NULL — different contract!
SELECT DISTINCT salary FROM employees
ORDER BY salary DESC OFFSET 1 LIMIT 1;

-- C. DENSE_RANK: generalizes to N-th, returns all employees AT that salary
SELECT name, salary
FROM (SELECT e.*, DENSE_RANK() OVER (ORDER BY salary DESC) rnk FROM employees e) t
WHERE rnk = 2;
```

The interview move: ask "N-th distinct salary, or N-th row? What should a
one-employee table return?" *before* writing. `DISTINCT` in A/B is what makes
duplicates of the max not count as second-highest.

### 11.2 Top-3 earners per department

Section 6.4 covers it in full. `DENSE_RANK` vs `ROW_NUMBER` answers the ties question, and `LATERAL` answers the scale question.

### 11.3 Employees earning more than their manager

Section 4.5 covers the self-join, which returns Gita. The follow-up asks about the whole management *chain*. Answer it with a recursive CTE that carries `MAX(salary)` up the chain (Section 7).

### 11.4 Departments with no employees / count-including-zero

The anti-join pair (4.4) has an aggregation twin. This query uses three sections together:

```sql
SELECT d.name, COUNT(e.emp_id) AS headcount    -- COUNT(e.emp_id), NOT COUNT(*)
FROM departments d
LEFT JOIN employees e ON e.dept_id = d.dept_id
GROUP BY d.name;
-- Legal | 0   — LEFT JOIN keeps it (4.2), COUNT(col) skips its NULL pad (3)
```

### 11.5 Find and delete duplicate rows, keeping one

Given `person(id, email)` with repeated emails, keep the lowest id per email:

```sql
DELETE FROM person
WHERE id IN (
    SELECT id
    FROM (SELECT id, ROW_NUMBER() OVER (PARTITION BY email
                                        ORDER BY id) AS rn
          FROM person) d
    WHERE rn > 1
);
```

`rn = 1` marks the keeper in each email partition, and every other row is deleted. `IN` on
`id` is safe because `id` is the primary key and is never NULL, which avoids the trap from 4.4.
MySQL cannot delete from a table that its own subquery reads, so the extra derived-table wrap
above is the standard workaround (or `DELETE p1 FROM person p1 JOIN person p2
ON p1.email = p2.email AND p1.id > p2.id`). A follow-up asks how to prevent duplicates
instead. The answer is `UNIQUE (email)` plus `INSERT ... ON CONFLICT`.

### 11.6 Login streaks ≥ 3 consecutive days (gaps and islands)

The hardest classic. The key observation: for consecutive days, `login_day` and
`ROW_NUMBER` both step by 1, so **their difference is constant within a
streak** and becomes the group key:

```
login_day    rn    login_day - rn
2025-05-01   1     2025-04-30  ┐
2025-05-02   2     2025-04-30  ├─ island (3 days)
2025-05-03   3     2025-04-30  ┘
2025-05-07   4     2025-05-03  ── new island (gap jumped, rn didn't)
```

```sql
WITH numbered AS (
    SELECT cust_id, login_day,
           ROW_NUMBER() OVER (PARTITION BY cust_id ORDER BY login_day) AS rn
    FROM logins          -- PK (cust_id, login_day) ⇒ no same-day duplicates
)
SELECT cust_id,
       MIN(login_day) AS streak_start,
       MAX(login_day) AS streak_end,
       COUNT(*)       AS streak_len
FROM numbered
GROUP BY cust_id, login_day - rn::int    -- the island key
HAVING COUNT(*) >= 3;
```

If the source has duplicate days, dedupe first. A repeated day repeats `rn`
and breaks the arithmetic. Naming that precondition before the interviewer asks is a strong signal.

### 11.7 Monthly revenue *including* empty months

`GROUP BY month` cannot produce a row for a month with no orders, because there are no rows to group. Generate the calendar and outer-join to it:

```sql
SELECT m.month::date, COALESCE(SUM(o.amount), 0) AS revenue
FROM generate_series('2025-01-01'::date, '2025-12-01',
                     interval '1 month') AS m(month)
LEFT JOIN orders o
       ON o.created_at >= m.month
      AND o.created_at <  m.month + interval '1 month'
      AND o.status = 'paid'              -- on the nullable side ⇒ lives in ON (4.2)
GROUP BY m.month
ORDER BY m.month;
```

Same shape covers "every customer × every month" grids: cross join the calendar with the
customers, then left join the facts. Without `generate_series`, use a calendar table.

### 11.8 Running total and month-over-month growth

```sql
WITH monthly AS (
    SELECT date_trunc('month', created_at) AS month, SUM(amount) AS revenue
    FROM orders WHERE status = 'paid'
    GROUP BY 1
)
SELECT month::date, revenue,
       SUM(revenue) OVER (ORDER BY month
                          ROWS BETWEEN UNBOUNDED PRECEDING
                               AND CURRENT ROW)             AS running_total,
       ROUND(100.0 * (revenue - LAG(revenue) OVER (ORDER BY month))
             / NULLIF(LAG(revenue) OVER (ORDER BY month), 0),
             1)                                             AS mom_pct
FROM monthly
ORDER BY month;
```

Three traps in one query: explicit `ROWS` frame (6.2), `LAG` NULL on the first
row (decide, don't inherit), `NULLIF` so a zero-revenue month yields NULL
growth instead of an error (3).

### 11.9 Relational division: "customers active in *every* quarter"

"Bought all products" and "worked every shift" have the same shape: count the distinct
requirement values each candidate covers and compare with the total required.

```sql
SELECT cust_id
FROM orders
WHERE status = 'paid'
  AND created_at >= '2025-01-01' AND created_at < '2026-01-01'
GROUP BY cust_id
HAVING COUNT(DISTINCT date_trunc('quarter', created_at)) = 4;
```

`DISTINCT` is required, because five orders in Q1 must count once. The purist
alternative is double `NOT EXISTS` ("no quarter without an order from this
customer"). Mention it, then write the `HAVING` version.

### 11.10 Median salary per department

`AVG` is not a robust measure of "typical": one CEO salary pulls it up. The median is an
*ordered-set* aggregate:

```sql
SELECT d.name,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY e.salary) AS median
FROM employees e
JOIN departments d USING (dept_id)
GROUP BY d.name;
-- Engineering: values (120,140,140,180)k → CONT interpolates 140k
```

`PERCENTILE_CONT` interpolates between the middle pair; `PERCENTILE_DISC`
returns an actual value from the set. MySQL has neither. The portable
fallback uses two `ROW_NUMBER`s (ascending and descending) and averages the rows where they
differ by ≤ 1. Knowing that the fallback exists is enough.

### 11.11 Pivot: quarters as columns

```sql
SELECT c.country,
       SUM(o.amount) FILTER (WHERE EXTRACT(quarter FROM o.created_at) = 1) AS q1,
       SUM(o.amount) FILTER (WHERE EXTRACT(quarter FROM o.created_at) = 2) AS q2,
       SUM(o.amount) FILTER (WHERE EXTRACT(quarter FROM o.created_at) = 3) AS q3,
       SUM(o.amount) FILTER (WHERE EXTRACT(quarter FROM o.created_at) = 4) AS q4
FROM orders o JOIN customers c USING (cust_id)
WHERE o.status = 'paid'
GROUP BY c.country;
-- portable: SUM(CASE WHEN EXTRACT(...) = 1 THEN amount ELSE 0 END)
```

Columns must be known when you write the query, because SQL cannot create columns from data. For
dynamic pivots, generate the SQL, or return `(country, quarter, sum)` rows and
pivot in the app. State that boundary clearly in an interview.

### 11.12 Latest order per customer (greatest-per-group, N = 1)

```sql
-- Postgres idiom: DISTINCT ON — first row per cust_id in this ORDER BY
SELECT DISTINCT ON (cust_id)
       cust_id, order_id, amount, created_at
FROM orders
ORDER BY cust_id, created_at DESC, order_id DESC;   -- tiebreaker: deterministic

-- Portable: ROW_NUMBER() ... WHERE rn = 1   (11.2's shape with N = 1)
-- Hot path: LATERAL + index (cust_id, created_at DESC)  (6.4's shape)
```

One problem, three tools, chosen by dialect and scale.

---

## 12. Edge Cases the Interviewer Will Probe

| Scenario | Handling |
|---|---|
| `NOT IN` subquery can emit NULL | Zero rows returned, silently. Use `NOT EXISTS` (3, 4.4). |
| `WHERE` on the nullable side of LEFT JOIN | Collapses to INNER JOIN. Move predicate into `ON`; keep `IS NULL` anti-join as the exception (4.2). |
| Two one-to-many joins, then `SUM` | Fan-out double-count. Pre-aggregate each many-side in a CTE (4.6). |
| Ties under `ROW_NUMBER` | Arbitrary row wins, nondeterministically. Add a unique tiebreaker, or use `DENSE_RANK` and return all peers (6.1). |
| Running total with duplicate ORDER BY keys | Default RANGE frame lumps peers. Explicit `ROWS BETWEEN ...` (6.2). |
| Division by zero in a ratio | `NULLIF(denom, 0)` → NULL, then `COALESCE` if a default is wanted (11.8). |
| Months/groups with no rows missing from report | Can't group absent rows. Calendar/dimension table + LEFT JOIN (11.7). |
| `COUNT(*)` vs `COUNT(col)` under outer join | `COUNT(*)` counts NULL-padded rows as 1. `COUNT(col)` for "zero when empty" (11.4). |
| `DISTINCT` bolted on to fix duplicates | Smell: it's masking fan-out or a bad join key. Find the source (4.3, 4.6). |
| Recursive CTE on cyclic data | Infinite loop. Depth cap or visited-array guard (7). |
| Matview read after base-table write | Stale until refresh, by design. State the staleness budget and refresh mode; `CONCURRENTLY` needs a unique index (9.2). |
| Page 5000 of OFFSET pagination | Reads/discards everything before it, and shifts under writes. Keyset pagination (10.4). |

---

## 13. Staff-Level Summary

```
requirement ──► logical processing order ──► correct query ──► sargable, cardinality-checked
                (what it MEANS)              (NULL/tie/empty   (what it COSTS)
                                              -proof)
                     │                                               │
                     └── views: name the meaning ── matviews: precompute the cost,
                                                    pay in staleness
```

The invariants the interviewer should leave with:

1. **Every clause question is resolved from the logical processing order.**
   Aliases, aggregates in the wrong place, and windows in `WHERE` all follow from one diagram.
2. **Predicates on the nullable side of an outer join live in `ON`.** A
   `WHERE` there silently turns the join into an inner join.
3. **`NOT IN` is never pointed at a nullable subquery.** Anti-joins are
   `NOT EXISTS`.
4. **Join cardinality is stated before any aggregate over a join.** A
   fanned-out many-side is pre-aggregated, never `DISTINCT`-patched.
5. **Ties, NULLs, and empty inputs are part of the answer, not follow-ups.**
   `DENSE_RANK` vs `ROW_NUMBER`, `COUNT(col)` vs `COUNT(*)`, and "what does a
   one-row table return?" are decisions you make while writing.
6. **A materialized view ships with a refresh policy and a staleness budget.**
   Without them it is a cache with no invalidation story, and it does not ship.
