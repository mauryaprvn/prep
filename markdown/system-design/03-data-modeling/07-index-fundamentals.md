# Index Fundamentals

A support screen looks up order IDs and totals for one customer.

```sql
SELECT order_id, total_cents
FROM orders
WHERE customer_id = 42;
```

Assume PostgreSQL stores 50 million order rows and this customer has 120. The two selected fields are `BIGINT`. The primary key on `order_id` serves order lookups. This query supplies `customer_id`. Without a suitable lookup, a sequential scan examines the heap, the pages that hold the table rows. At 300 bytes per row, the row bytes alone total 15 GB, about 1.83 million 8 KiB pages before page overhead and unused space. The examples use a heap of 1.9 million pages for illustration. Measure the actual table with `pg_relation_size`. [PostgreSQL relation size](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-ADMIN-DBSIZE)

The index needed for this read is one of the additional access paths from [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md). It changes how the database finds the rows and adds a structure that writes must maintain. The choice depends on the query, the table's layout, and the work saved.

## 1. What an ordered index stores

Create a B-tree index so the database can find entries by `customer_id`.

```sql
CREATE INDEX orders_by_customer ON orders (customer_id);
```

![A customer key leads to heap block and slot locations](assets/index-fundamentals/table-vs-index-projection.svg)

In this PostgreSQL **B-tree**, internal pages route to leaves using separator keys. A leaf associates each indexed value with one or more **tuple identifiers (TIDs)**. A TID contains the heap block number and an item slot on that block. The index groups `customer_id = 42` entries in key order, while the full rows remain in their original heap blocks. To get `order_id` and `total_cents`, the database follows those TIDs. The figure shows a few entries from the larger example. PostgreSQL can store multiple TIDs for the same key in one physical listing. [PostgreSQL B-tree implementation](https://www.postgresql.org/docs/current/btree.html#BTREE-IMPLEMENTATION)

A TID locates a particular physical tuple, which is a stored row version. A row update or table rewrite can change its physical location. Product links and references should use the stable logical `order_id` defined by the schema.

| Layout | Where full rows live | What a secondary leaf uses to find the row |
|---|---|---|
| PostgreSQL heap | Heap pages. A separate unique index normally enforces the declared primary key. | A heap TID |
| InnoDB clustered table | Leaf pages of the clustered index, normally ordered by the declared primary key. | The clustered key, followed by a lookup in the clustered index |

A PostgreSQL table can have a unique, non-null candidate key even when it has no declared primary key. InnoDB needs a clustered order. It uses a suitable `UNIQUE NOT NULL` index if there is no primary key, and supplies an internal key if neither exists. [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html), [InnoDB clustered and secondary indexes](https://dev.mysql.com/doc/refman/8.4/en/innodb-index-types.html)

## 2. Counting read savings and write work

For `customer_id = 42`, compare scanning the heap with seeking to the matching index entries and then visiting the heap blocks that contain them. Several matches may share one block. Buffer hits can satisfy visits without loading a block into PostgreSQL's shared cache. The resulting time depends on the number of visits, cache state, row processing, and concurrent load.

The extra index has a cost even when no one executes this query. An order insert writes a heap row and adds references to the existing primary-key index and the new customer index. These are logical changes. PostgreSQL may modify cached pages, combine repeated keys, write to its write-ahead log (WAL), and occasionally split an index page. There is no fixed number of physical writes per inserted row.

| Cost | What to measure |
|---|---|
| Storage and cache | Index bytes from `pg_relation_size`, plus buffer use under representative traffic. |
| Insert, update, and cleanup | Write latency and WAL before and after. Deletes leave old row versions for later cleanup. Updates can require new index entries even when the customer value stays the same. |
| Index build and ongoing maintenance | Build duration, resource use, and how maintenance affects normal reads and writes. |

As in chapter 02, PostgreSQL can use a **heap-only tuple (HOT) update** when a new row version fits on the same page and the update leaves the columns used by ordinary indexes unchanged. A new index on a frequently updated field can remove that shortcut for writes to the field. [PostgreSQL HOT updates](https://www.postgresql.org/docs/current/storage-hot.html)

Use workload rates to compare measurable costs. For example, if 200 customer lookups/s save 200 ms of endpoint latency each in a load test, the next check is whether inserts and updates still meet their targets with the index. An urgent investigation can justify an index even with few reads. A unique index can earn its place by rejecting duplicates. State the operation and requirement alongside the write and storage costs.

## 3. How the planner compares access paths

**Selectivity** is the fraction of rows that match a predicate. The planner estimates it ahead of execution. For customer 42, 120 rows out of 50 million is about 0.00024%. With a matching index available, the planner can consider an index scan as well as a sequential scan. It compares estimated costs for the actual query.

Suppose a different query on the same 50-million-row table matches one million rows, or 2%. Consider two possible layouts of the matching rows. For a page-cost illustration, assume the path needs one visit per distinct matching heap block. Charge four units for a targeted block and one per sequential scan block, and leave out index pages, CPU, caching and parallelism.

![The same million matches cost 160,000 units when clustered and 3,200,000 when spread out, compared with 1,900,000 for a full scan](assets/index-fundamentals/planner-statistics-bitmap-scan.svg)

The same matching row count can imply very different page work. PostgreSQL's default `seq_page_cost = 1.0` and `random_page_cost = 4.0` are relative estimates. They are separate from observed milliseconds or a device's measured latency ratio. The engine's cost model also estimates caching and **physical correlation**, the relationship between index-key order and heap order. For example, a time index can lead to nearby heap blocks if data was inserted mostly in time order. `effective_cache_size` is an assumption the planner uses about caching and allocates no memory. [PostgreSQL planner cost constants](https://www.postgresql.org/docs/current/runtime-config-query.html#RUNTIME-CONFIG-QUERY-CONSTANTS), [PostgreSQL index costing source](https://raw.githubusercontent.com/postgres/postgres/REL_18_STABLE/src/backend/optimizer/path/costsize.c)

The query itself can change which path wins. A suitable ordered index can satisfy `ORDER BY created_at DESC, order_id DESC LIMIT 20` within a customer and stop after 20 qualifying orders. An export of every matching order must finish the whole scan. When the index carries the result columns and the database can confirm visibility without visiting the heap, an index-only scan can avoid much of the heap work. [PostgreSQL indexes and ordering](https://www.postgresql.org/docs/current/indexes-ordering.html), [PostgreSQL index-only scans](https://www.postgresql.org/docs/current/indexes-index-only-scans.html)

## 4. Distinct values and selectivity for a predicate

**Column cardinality** is the number of distinct values in a column. A count of four possible `status` values does not tell you which are common. Assume this distribution in the same 50-million-order table.

| `status` | Share | Matching rows for equality |
|---|---:|---:|
| `paid` | 55% | 27,500,000 |
| `shipped` | 25% | 12,500,000 |
| `open` | 19.5% | 9,750,000 |
| `cancelled` | 0.5% | 250,000 |

A B-tree on `status` could be useful for a recurring cancelled-order investigation. An export of full paid rows may favor a sequential scan. Measure heap blocks visited, coverage and result shape before predicting a plan. A narrower aggregation over data in the index or a bounded ordered read has different work from exporting full rows. Low cardinality is information about the column. Selectivity is information about this predicate on this data.

## 5. Finding the estimate and diagnosing a mismatch

PostgreSQL collects sampled statistics during `ANALYZE`, which autovacuum normally schedules after enough changes. The planner can read them without running the query to count matches. [PostgreSQL planner statistics](https://www.postgresql.org/docs/current/planner-stats.html)

| Statistic | What it describes | Example use |
|---|---|---|
| Most common values and their frequencies | A sample of common values and how often they occur | Estimate an equality predicate on a listed status. |
| `n_distinct` | The estimated count of different values, or a fraction of table size for a negative estimate | Help estimate an equality predicate for a value outside the common list. |
| Histogram | Boundaries of buckets with roughly equal populations among remaining non-null values | Help estimate how much data a time range covers. |

Use `EXPLAIN` for the estimated plan. `EXPLAIN (ANALYZE, BUFFERS)` executes the statement and adds actual row counts, timings and buffer use. Plain `ANALYZE orders;` samples the table and refreshes statistics. Since `EXPLAIN ANALYZE` executes writes too, use a safe test environment for data-changing examples. [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT order_id, total_cents FROM orders WHERE customer_id = 42;
```

```text
Illustrative output
Index Scan using orders_by_customer on orders
  (cost=0.56..325.80 rows=118 width=16)
  (actual time=0.030..0.420 rows=120 loops=1)
  Index Cond: (customer_id = 42)
  Buffers: shared hit=65 read=18
```

The estimate predicts 118 output rows, and the run produced 120. Actual rows and times are averages per loop. Multiply actual rows by `loops` to estimate total output for a node that ran repeatedly. The buffer counters are total accesses and can include repeated hits and child-node work. Here `shared read=18` means 18 reads into PostgreSQL's shared buffers. The kernel cache could have supplied some of the bytes. The counters do not identify 18 device reads or specify how many heap blocks were distinct.

| Observation | What to check |
|---|---|
| A bulk import changed the data since the last analysis | Check last analyze and recent modifications. Refresh statistics where appropriate, then compare the same query. |
| Fresh single-column statistics miss the combination | For example, customer 4200 owns 1% of rows and `cancelled` is 0.5% globally. Independence predicts 2,500 shared matches. If 200,000 of that customer's rows were cancelled, the estimate is off by 80×. A multicolumn most-common-values statistic may describe that skew. |
| The same prepared statement uses one plan for small and large customers | Compare `EXPLAIN EXECUTE` for representative parameters. A **generic plan** uses the same plan across executions, while a **custom plan** can use the actual values when planning. |
| Rows are close to the estimate but the endpoint is slow | Check buffer hits and reads, time spent in I/O if tracked, sorting or temporary spill, and query execution versus response transfer. Cache state and concurrent work can change without a change in the row count. |

For the correlation example, test `CREATE STATISTICS orders_customer_status (mcv) ON customer_id, status FROM orders;` followed by `ANALYZE orders;`. Check that the sample captures the skew and that the estimated and actual rows converge. A larger statistics target can improve sample resolution at a cost. [PostgreSQL extended statistics](https://www.postgresql.org/docs/current/multivariate-statistics-examples.html), [PostgreSQL prepared plans](https://www.postgresql.org/docs/current/sql-prepare.html)

## 6. Grouping heap visits with a bitmap

A **bitmap heap scan** separates finding matches from fetching rows. A `Bitmap Index Scan` collects candidate TIDs in a bitmap organized by heap block. The `Bitmap Heap Scan` then visits the marked blocks in block-number order. A query spanning several index keys may otherwise revisit a block when a later key has another row on it.

![An index range supplies four tuple locations on three heap blocks](assets/index-fundamentals/secondary-index-random-heap-fetch.svg)

The query now has `customer_id BETWEEN 42 AND 43`. In the figure, index-key order reaches block 14 for customer 42 and again for 43. The bitmap groups both slots for block 14 into one block visit. Blocks 87 and 1842 are still far apart. Grouping avoids duplicate visits and can improve locality while leaving gaps between the needed blocks. The bitmap also discards index-key order, so a plan requiring that order may need a separate sort. [PostgreSQL bitmap scans](https://www.postgresql.org/docs/current/indexes-bitmap-scans.html)

An **exact** bitmap entry records tuple slots. Under memory pressure, PostgreSQL can store only a block marker, called a **lossy** entry. The heap scan then checks candidate rows on that block against the index condition. In an actual plan, inspect `Heap Blocks: exact=… lossy=…` and `Rows Removed by Index Recheck` when reported. A `Recheck Cond` line alone does not prove that the bitmap was lossy. Multiple index paths can also be combined into one bitmap using `BitmapAnd` or `BitmapOr`. [PostgreSQL bitmap plan examples](https://www.postgresql.org/docs/current/using-explain.html), [PostgreSQL tuple bitmap source](https://raw.githubusercontent.com/postgres/postgres/REL_18_STABLE/src/backend/nodes/tidbitmap.c)

| Access path | Work it can avoid | Work it still pays for |
|---|---|---|
| `Index Scan` | Examining unrelated heap rows, and a sort when the index supplies the required order | Index traversal and heap fetches for visible results |
| `Bitmap Heap Scan` | Visiting irrelevant blocks and re-visiting a block for several matching slots | Collecting candidates, visiting marked blocks, and rechecking lossy blocks |
| `Seq Scan` | Looking up and maintaining a separate row-address list during this read | Scanning the heap and evaluating the predicate |

## 7. Deciding whether an index earns its cost

Test the read and write paths together. For the support screen, compare a small customer with a high-volume customer using the query and parameters the application sends. Look for savings in heap blocks, sorting, or early stopping. Compare them with storage, write latency, and maintenance on the same workload. Check other queries and enforced constraints before removing an index that this one plan does not use. In a sharded system, a local index improves work after routing. Reducing the number of destinations requires a different placement choice or an independently routed path.

<details><summary><code>WHERE status = 'paid'</code> uses a sequential scan after you index status. What do you check?</summary>Verify the estimated rows and actual rows for this query. The scan can be appropriate for full paid orders with many matches. Test the rare cancelled value, other result shapes, and any constraint or alternate read the index serves before deciding its future.</details>

<details><summary>The plan expected 50 rows, produced 1,200,000, and got slower. What might explain that?</summary>Compare the same parameter and query shape with a fresh estimate. Check whether data changed since the last analysis, whether combined filters are correlated, and whether a generic plan masks skew. Confirm which cause applies before adding an index or changing planner settings.</details>

## Incidents

### Adding an index did not change the plan

Check whether the index can serve the actual operator, expression and result order. Then compare estimated versus actual rows and buffer usage for representative values. A valid index can cost more for this shape and remain useful elsewhere.

### Write latency increased after a release

Compare the release's new indexes, changed indexed columns, HOT update rate and WAL volume. Use the write path from section 2 to distinguish ongoing maintenance from a one-off build or a concurrent workload increase.

## Interview Use

| Question | Evidence to bring |
|---|---|
| Would you index this query? | State input, result, order and deadline, then trace the locator and measure the extra write work. |
| Can the same index help on a low-cardinality column? | Compare specific values and query shapes using their selectivity, heap pages, output fields and requested order. |
| Why did the plan change? | Read row estimates and actuals, buffer counters, parameters, and the role of sorts or rechecks. Test the suspected cause. |

## Quick Reference

```text
index entry     indexed value → row locator or clustered key
scan choice     estimate matches and page work, then account for order and limit
statistics      sample observations; verify against actual rows and loops
bitmap          collect candidates, group heap blocks, recheck lossy entries
write cost      entry changes, page work, WAL, build and cleanup
```

## Related Notes

The customer index finds the right orders. To page them newest first without sorting the entire matching set, choose an index that also matches the requested order. [Composite and Covering Indexes](08-composite-and-covering-indexes.md)

- [Index Types](09-index-types.md) compares partial and specialized structures for particular predicates.
- [Operating Indexes](10-operating-indexes.md) covers building, measuring, and retiring indexes.
- [Database Storage Engines](../04-storage/03-database-storage-engines.md) explains heap pages, row versions and tree maintenance.
