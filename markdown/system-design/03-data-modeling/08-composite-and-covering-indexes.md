# Composite and Covering Indexes

An orders index on `customer_id` finds customer 42's orders. The support screen now needs the latest 20 paid orders for that customer. It supplies both values and needs a stable time order. Choosing the index means deciding which entries form one useful run, what order they arrive in, and whether the executor still needs the original rows.

[Index Fundamentals](07-index-fundamentals.md) showed that the selectivity of a status depends on its frequency. Here the same column can also group a customer's orders. Even when each matching row arrives quickly, the order of the entries determines whether the query can stop early.

## 1. Ordering composite keys

A B-tree on `(customer_id, status, created_at)` orders its entries by the tuple key. The comparator checks customer first, then status within the same customer, then time within the same status. For this example the fields are non-null and ascending.

![A composite B-tree routes the paid-order lookup toward the left leaf](assets/composite-and-covering-indexes/composite-key-bplus-tree-routing.svg)

To find customer 42's paid orders starting February 1, the tree compares the lower bound `(42, paid, 02-01)` with the root separators and follows the left child. In that leaf, the January paid entry precedes the bound, and the March entry qualifies. The scan stops when it reaches the end of the customer-and-status run. The locators identify candidate table rows.

The same leaf holds an open order from February before a paid order from January. Time order restarts inside each status. A query across all statuses cannot get one chronological stream from that key order. The standard newest-first history from chapter 06 uses `(customer_id, created_at DESC, order_id DESC)` for that reason. An internal separator summarizes the boundary needed to distinguish child pages. A real PostgreSQL B-tree can omit trailing key columns from a separator when the prefix is enough. [PostgreSQL B-tree implementation](https://www.postgresql.org/docs/18/btree.html#BTREE-IMPLEMENTATION)

## 2. Bounding the scan with a leading prefix

With this key order, fixing the customer leaves one contiguous customer run. Fixing the status as well leaves one smaller run. A date inequality can then set the start or end of that run. This is the **leftmost-prefix** reasoning for one contiguous span.

| Predicate | Ordinary span for that index | What happens inside it |
|---|---|---|
| `customer_id = 42` | Customer 42 | Read the needed entries within that run. |
| `customer_id = 42 AND status = 'paid'` | Customer 42, paid | Skip other customers and statuses. |
| `customer_id = 42 AND status = 'paid' AND created_at >= $1` | The date range within customer 42, paid | Seek to the date boundary, then scan until the run ends. |
| `customer_id = 42 AND created_at >= $1` | Customer 42 before any repositioning | Check the trailing date in the index. Date matches may form a smaller run within each status. |
| `status = 'paid'` | No single customer-bounded span | Paid entries repeat in each customer's group. An index scan, repeated seeks, or a table scan may be chosen. |

PostgreSQL 18 can use **skip scan** when repeated seeks can avoid reading enough index pages to repay their cost. For the fourth query, if customer 42 has few distinct status values and a large history, the planner can consider seeking to the date bound within each status rather than reading the intervening older entries. For a filter on status alone, repeating a seek for many different customers may cost more than a broader scan. Check the plan and the data distribution. A trailing condition can reject index entries before a heap fetch even when it cannot define one narrow span. [PostgreSQL 18 multicolumn indexes](https://www.postgresql.org/docs/18/indexes-multicolumn.html)

Reuse prefixes when they support important requests. For example, the same index can bound reads by customer or by customer and status. Assess the required order and selected columns for each read before treating two indexes as redundant. If a query pins both customer and status, either order between those equality keys can narrow it; other queries can determine which prefix is valuable.

## 3. Choosing between order and a selective range

The support dispatch queue asks for the highest-priority open orders created after a supplied time. It wants 20 rows, with a stable tie-breaker.

```sql
SELECT order_id, priority, created_at, total_cents
FROM orders
WHERE customer_id = 42 AND status = 'open'
  AND created_at >= $1
ORDER BY priority DESC, order_id DESC
LIMIT 20;
```

Keeping both equality keys first gives two candidate orderings.

| Candidate after `(customer_id, status)` | Scan and sort work |
|---|---|
| `(priority DESC, order_id DESC, created_at)` | Read already-ordered candidates and test their dates. Stop when 20 qualify. |
| `(created_at, priority DESC, order_id DESC)` | Seek into the qualifying date span. Priority order restarts at each date. Select the top 20 from those candidates, using a sort or top-N operation. |

Suppose the customer has 10,000 open orders. With a broad date filter, 20 of the first 30 entries in priority order might qualify. The first index can stop there. With a narrow date filter that matches only 25 orders spread through the priority order, the first index might read thousands of entries before reaching the 20th match. The second can use one date span of 25 entries and process those candidates to find the best 20. These counts illustrate the trade-off. The production plan depends on distribution, cache state and row fetches.

**Equality, sort, range (ESR)** describes the first layout. Use it as a candidate when compatible index ordering and early termination save work. Put the range before other sort keys when the narrow span saves more work than the sort costs. If a request orders by `created_at` first, it can use the second layout's range and order together. For nullable columns, scan order also depends on `NULLS FIRST` or `NULLS LAST`. A backward scan reverses all relevant key directions together. [PostgreSQL indexes and ORDER BY](https://www.postgresql.org/docs/18/indexes-ordering.html)

Multiple range predicates can still be useful. The first non-equality key sets the simple contiguous span after a leading equality prefix. Later predicates on key columns can reject candidates inside the index or help with repeated seeks. Use `EXPLAIN (ANALYZE, BUFFERS)` with broad and narrow date filters. Compare sort work, actual rows, heap/index page access, and whether the ordered scan finds enough qualifying rows early. [PostgreSQL query plans](https://www.postgresql.org/docs/18/using-explain.html)

## 4. Fetching rows from a heap or a clustered tree

Both PostgreSQL and InnoDB can start with a B-tree lookup. What the leaf holds determines the next step. Assume `order_id` is the declared primary key in both systems.

![PostgreSQL indexes lead to a heap tuple and an InnoDB secondary index leads to a clustered key](assets/composite-and-covering-indexes/heap-vs-clustered-primary-key.svg)

| Lookup | PostgreSQL heap table | MySQL InnoDB table |
|---|---|---|
| Order 88 by primary key | The primary-key index leads to a tuple identifier, such as `TID (19,4)`. The executor can follow it to a heap block and slot. | The primary-key tree is the clustered index. Its leaf record stores the row. |
| Orders by customer, with fields absent from the index | The secondary index leads to heap tuples through their locators. | The secondary index carries the primary-key value. The engine looks it up in the clustered tree for the missing fields. |

A TID locates a tuple version and can change. Use a logical ID in application code. PostgreSQL's `CLUSTER` can rewrite a heap in an index's order at one point in time. Later writes do not keep that order. In an InnoDB primary-key range read, the engine walks clustered leaves in key order and retrieves rows there. It still visits the relevant pages and may need to fetch externally stored values. The secondary-to-clustered path adds lookup work, with cost depending on locality, cache residency and how many rows the index selects. [PostgreSQL physical tuple location](https://www.postgresql.org/docs/18/ddl-system-columns.html) · [PostgreSQL CLUSTER](https://www.postgresql.org/docs/18/sql-cluster.html) · [InnoDB clustered and secondary indexes](https://dev.mysql.com/doc/refman/8.4/en/innodb-index-types.html)

For InnoDB, also measure the primary key's width and insert pattern. Its columns are carried in each secondary record, so a wider key can increase leaf size throughout the secondary indexes. Random inserts can touch more dispersed leaves than a key that groups recent writes. A monotonic key concentrates work near one edge and can introduce contention. Time-prefixed IDs can improve locality while still arriving out of order across writers or equal timestamps. Measure split rates, the working set and insert behavior before choosing a surrogate. SQL Server also supports a heap and can cluster on a key different from its primary key. [SQL Server clustered and nonclustered indexes](https://learn.microsoft.com/en-us/sql/relational-databases/indexes/clustered-and-nonclustered-indexes-described)

## 5. Covering the fields a query needs

A **covering index** supplies the values the query needs from its entries. If the access method can return those values and perform any required visibility checks without the table row, the normal table lookup can be skipped. Matching the requested order is a separate property.

For the initial paid-orders page, include the status in the equality scope and put the time and tie-breaker in the key. Add the displayed total as leaf data.

```sql
CREATE INDEX orders_paid_view ON orders
  (customer_id, status, created_at DESC, order_id DESC)
  INCLUDE (total_cents);

SELECT order_id, created_at, total_cents
FROM orders
WHERE customer_id = 42 AND status = 'paid'
  AND total_cents >= 5000
ORDER BY created_at DESC, order_id DESC
LIMIT 20;
```

![A PostgreSQL leaf supplies order ID, time, and total while the tree routes by key columns](assets/composite-and-covering-indexes/covering-index-include-leaf.svg)

PostgreSQL uses the key columns to bound the scan and provide order. The **included payload** stores `total_cents` in the leaf entry, so the executor can project it and evaluate the minimum-total filter in an index-only scan. It cannot seek to `total_cents >= 5000` or yield order by total from this index. Internal routing entries use the necessary key columns. If the index is unique, only the key columns determine uniqueness. The leaf retains its heap locator.

An index that covers this query may still read cold index pages. It also becomes larger and costs more to maintain. An update to the included total can prevent a PostgreSQL heap-only tuple (HOT) update that would have reused the ordinary index entries. Test read savings against growth and write work. InnoDB secondary entries already carry the primary key. Other fields generally need to be indexed to be available from that lookup, and some MVCC cases still require the clustered record for visibility. [PostgreSQL index-only scans](https://www.postgresql.org/docs/18/indexes-index-only-scans.html) · [PostgreSQL HOT updates](https://www.postgresql.org/docs/18/storage-hot.html) · [InnoDB multi-versioning](https://dev.mysql.com/doc/refman/8.4/en/innodb-multi-versioning.html)

## 6. Checking visibility during a PostgreSQL index-only scan

An ordinary B-tree entry does not tell PostgreSQL whether its tuple version is visible to the query's snapshot. PostgreSQL uses the **visibility map** to remember when all tuples on a heap page are known to be visible. The map has two bits per page. The all-visible bit is the one this scan needs; the all-frozen bit serves a different maintenance purpose.

Consider order 88's index entry pointing to heap block 19, slot 4.

| State of block 19 | What an index-only scan does |
|---|---|
| All-visible bit set | Uses the leaf values without opening block 19 for visibility. |
| All-visible bit clear | Checks the heap version. A clear bit leaves visibility unresolved. |

Heap changes clear the bit. Vacuum can set it when the page is safe to mark all-visible. Recent writes to pages the query targets, long-running snapshots that keep older versions relevant, and vacuum activity can all change the observed heap fetches. An `Index Only Scan` plan with nonzero `Heap Fetches` is consistent with the query being covered. Use actual heap fetches and buffers to evaluate the benefit, and compare recently updated rows with older data before attributing the effect to vacuum lag. [PostgreSQL visibility map](https://www.postgresql.org/docs/18/storage-vm.html) · [PostgreSQL index-only scans](https://www.postgresql.org/docs/18/indexes-index-only-scans.html)

## Incidents

### The queue slows down for a narrow date window

<details><summary>Compare the order-first and range-first plans</summary>A scan in priority order can read many entries before finding 20 recent orders. Test the date-first index on the actual narrow filter, including the top-N sort and table fetches. Keep the priority-first path if the common broader request still benefits enough to justify its upkeep.</details>

### Heap fetches increase after frequent order updates

<details><summary>Check visibility and write patterns</summary>Verify the query still uses the index-only plan and the included values. Inspect affected heap pages, recent writes and vacuum state. New tuple versions can require heap checks even when the query needs no additional fields.</details>

## Interview Use

| Decision | Show the work |
|---|---|
| Can this index serve another query? | Trace the start/end bound, any gaps and the order of matching entries. |
| Should the range or sort lead after equality? | Estimate candidates examined versus sorted for two realistic filter sizes. Confirm the stable tie-break and scan direction. |
| Would covering help? | Identify the values the index needs to carry, the remaining visibility work and the storage/update trade-off. |
| Would the same primary key fit another engine? | Trace the secondary lookup and explain the cost of key width and insertion locality on the chosen layout. |

## Related Notes

The B-tree examples used ordered values that support comparisons and ranges. When the read depends on tokens, spatial relationships or a compact summary of physical blocks, choose an index designed for that predicate. [Index Types](09-index-types.md)

- [Index Fundamentals](07-index-fundamentals.md) covers selectivity and plan choice.
- [Denormalization](06-denormalization.md) compares a covering index with an application-maintained read model.
- [Operating Indexes](10-operating-indexes.md) covers live builds and maintenance decisions.
