# Composite and Covering Indexes

[Index Fundamentals](07-index-fundamentals.md) ends on a finding that looks small and is not: `status` alone is useless as an index because four values can never be selective, and `status` combined with another column is powerful.

That raises the question that decides most real index designs. An index on three columns can be written six ways, and the orderings are not equivalent. One of them serves three access patterns with a single write tax. Another is refused by the planner for half your queries, or quietly adds a sort step that turns 0.5 ms into 250 ms.

This note is about getting that order right, about what the row fetch at the end of an index scan costs on your engine, and about making the fetch disappear.

## 1. A composite index is one tree with a tuple key

An index on `(a, b, c)` is not three indexes, and it does not "know about" three columns. It is one ordered B+ tree whose key is the tuple `(a, b, c)`, sorted lexicographically: compare `a` first, break ties with `b`, break remaining ties with `c`. One sort order, fixed when you create it.

A printed phone book is a composite index on `(last_name, first_name)`, and it behaves exactly the same way. Find Smith and you flip to S, where every Smith is contiguous. Find Smith, John and you flip to Smith and scan to John. Find everyone named John and the book is useless to you, because the Johns are scattered one per family across every page, and you would read the whole thing.

That third case is the entire lesson, and it is a property of the ordering rather than of the data.

`CREATE INDEX idx ON orders (customer_id, status, created_at)` stores entries like this:

```text
(42,  cancelled, 2026-01-03)  ->  locator
(42,  open,      2026-02-11)  ->  locator
(42,  paid,      2026-01-20)  ->  locator
(42,  paid,      2026-03-02)  ->  locator
(43,  open,      2026-01-09)  ->  locator
(43,  shipped,   2026-02-28)  ->  locator
(44,  ...                  )
```

The B+ tree is that sorted list broken into page-sized nodes. Both the internal routing pages and the leaf entries key on the tuple, compared left to right, and a real engine may compress or abbreviate the separator keys inside internal pages without changing the logic.

![A composite B+ tree routing by tuple separators, with tuple-to-locator leaf entries](assets/composite-and-covering-indexes/composite-key-bplus-tree-routing.svg)

Entries are sorted by `customer_id`, then by `status` within a customer, then by `created_at` within a status. To seek, the engine jumps to a point in that ordering and reads a contiguous run, which only works when the rows you want actually form one.

## 2. The leftmost-prefix rule

> A composite index on `(a, b, c)` can seek using `(a)`, `(a, b)` or `(a, b, c)`: any prefix starting from the left. It cannot seek using `(b)`, `(c)`, `(b, c)` or anything that skips the leading column.

Applied to `idx ON orders (customer_id, status, created_at)`:

| Query predicate | Usable? | Why |
|---|---|---|
| `customer_id = 42` | seek | the prefix `(a)` is one contiguous run |
| `customer_id = 42 AND status = 'paid'` | seek | the prefix `(a, b)` |
| `customer_id = 42 AND status = 'paid' AND created_at > ?` | seek, then range | the full key `(a, b, c)` |
| `status = 'paid'` | ignored | skips `customer_id`, so the paids are scattered across every customer |
| `created_at > ?` | ignored | skips two leading columns |
| `customer_id = 42 AND created_at > ?` | partial | seeks `customer_id`, then filters `created_at`, because `status` sits between them |

That last row is worth naming, because it is the case people misread. With a column skipped in the middle, the engine narrows to `customer_id = 42` and then scans every one of that customer's entries, filtering `created_at` in CPU. Some engines have a skip-scan optimization that papers over a low-cardinality gap, and designing an index that depends on skip-scan is a fragile bet. Treat the prefix rule as strict.

The payoff of getting this right is that one well-ordered composite index quietly serves every prefix of itself. `idx (customer_id, status, created_at)` answers all of a customer's orders, a customer's orders in one status, and a customer's orders in one status since a date, with one index and one write tax. A good composite index is several indexes in one, which is how you keep the write-amplification budget under control.

That payoff only exists when the column order matches how your queries filter. The leading column has to be one your queries always pin down with equality. Lead with the wrong one and the index collapses into "find everyone named John", the planner refuses it, and you are paying for a structure nothing reads.

So the question sharpens from which columns to which order, and answering it needs one more distinction. A column queried with a range behaves nothing like a column queried with equality.

## 3. ESR: equality, sort, range

> Order a composite index's columns as **equality** predicates first, then the **sort** column, then **range** predicates last.

Each slot earns its position for a different reason.

**Equality first.** An equality predicate pins the index to exactly one value of that column, which is one contiguous run. Stack every equality column at the front and each one narrows the run further while leaving the columns behind it perfectly sorted inside it. Equality columns are free prefixes, so they all go first.

**The sort column next.** Once the equality columns have pinned a run, the next index column is physically sorted within it. If that column is your `ORDER BY`, the rows emerge already ordered: the engine reads them in index order, the sort costs nothing, and a `LIMIT` can stop the scan early.

**Range last.** A range predicate matches a span of values rather than a point. The index range-scans that span efficiently, and only as the final act, because any column placed after a range column is re-sorted inside every value of the span and is therefore no longer usable for seeking or for ordering.

### The same three columns, two orderings

```sql
SELECT * FROM orders
WHERE  status = 'open'              -- Equality
  AND  created_at > '2026-01-01'    -- Range
ORDER BY priority                   -- Sort
LIMIT 20;
```

Three columns, three roles, so ESR dictates `(status, priority, created_at)` directly.

With that index, the engine seeks to `status = 'open'`, which is one contiguous run. It reads that run in `priority` order, which is free because the run is already sorted that way. Within each priority it range-scans `created_at > '2026-01-01'`, and it stops after 20 matching rows. `EXPLAIN` shows a single index scan with no sort node, and the `LIMIT` stops the scan after roughly 20 index entries.

Swap the last two columns to `(status, created_at, priority)` and the range now sits in the middle. The engine still seeks to `status = 'open'` and range-scans `created_at`, and inside that span `priority` restarts its ordering within every `created_at` value, so the rows do not emerge in priority order. Every matching row has to be collected and sorted before the first 20 can be returned:

```text
RIGHT  INDEX(status, priority, created_at)
   Limit -> Index Scan                      ~0.5 ms   ·  ~20 index entries touched

WRONG  INDEX(status, created_at, priority)
   Limit -> Sort -> Index Scan              ~250 ms   ·  ~2M rows materialized, then sorted
```

Same three columns, one swapped pair, a sort node appears, the `LIMIT` stops helping and the query is around 500 times slower.

Two caveats belong with the rule. Order among the equality columns barely matters for correctness, since `(a, b)` and `(b, a)` both seek fine when both are equality, so spend that freedom on prefix reuse by other queries, or put the more selective one first as a minor tie-break. And you only get one efficient range column: a query with `created_at > ? AND total > ?` can index-scan exactly one of them, and the other becomes a residual filter on the fetched rows, so give the index the more selective range.

ESR turns column order into a recipe. Notice, though, that the worked query was `SELECT *`, so once the index has located those 20 rows the engine still has to fetch each full row. What that fetch costs is decided one layer down.

## 4. Heap or clustered: what the fetch at the end costs

Remove one false contrast first. Both layouts can have an ordered B+ tree on the primary key, and a PostgreSQL `PRIMARY KEY` normally creates a unique `btree` just as InnoDB builds a tree for its primary key. The difference is what that tree's leaf holds:

```text
Heap engine:       primary_key -> TID(page, slot)   then fetch the full row from the heap
Clustered engine:  primary_key -> full row          the leaf page already is the row
```

The distinction is not whether a B+ tree exists. It is whether the B+ tree is a side structure pointing into the table, or is the table.

![On a heap engine the primary-key index points at heap rows; on a clustered engine the primary-key tree is the table](assets/composite-and-covering-indexes/heap-vs-clustered-primary-key.svg)

**On a heap engine such as PostgreSQL or Oracle**, rows land wherever there is free space and the table has no order. Every index, primary or secondary, is a separate structure whose entries point at a row by its TID. Every index lookup therefore has the same shape: descend the index, then make one direct heap fetch. The primary-key index differs from a secondary one logically, in that it enforces uniqueness, and physically it is still a side structure. PostgreSQL's `CLUSTER` command exists and is a one-time rewrite rather than a continuously maintained layout.

**On a clustered engine such as InnoDB or SQL Server**, there is no separate heap. The table physically is a B+ tree keyed on the primary key, with full rows in its leaf pages in key order, so the primary-key index and the table are one object. Two consequences follow, and they are the reason this distinction earns a section.

Range scans on the primary key are free, because the rows are already stored in that order, so `WHERE id BETWEEN 1000 AND 2000` or `ORDER BY id` is a sequential leaf walk with no random fetches and no sort.

And a secondary index cannot point at a row, because rows have no stable address: a page split relocates them. A secondary entry therefore stores the primary-key value, so using a secondary index means two tree descents:

```text
SELECT * FROM orders WHERE customer_id = 42;          -- InnoDB

1. descend the secondary tree idx_customer -> primary-key values [88, 401, 9912, ...]
2. for each one, descend the clustered tree -> the full row
```

A non-covering secondary lookup therefore costs roughly twice a heap fetch.

| | Heap (PostgreSQL) | Clustered (InnoDB) |
|---|---|---|
| Table storage | unordered pages | a B+ tree in primary-key order, rows in the leaves |
| Primary-key index | a separate tree pointing to TIDs | is the table |
| Secondary entry points to | a TID, a direct address | the primary-key value, indirectly |
| Secondary lookup cost | index plus one heap fetch | secondary tree plus clustered tree, two descents |
| `ORDER BY pk`, primary-key range scan | random-ish | sequential and free |
| Row physical address | a stable TID | unstable: it moves on a split |

### Why this reaches back to your primary key

A clustered table makes the primary-key choice load-bearing in two ways a heap never does.

**The key must be sequential, or inserts fragment the whole table.** A new row is placed in key order inside the clustered tree. A sequential key such as an auto-increment, ULID, Snowflake or UUIDv7 always appends to the right-most leaf, which is cheap, dense and cache-friendly. A random key such as UUIDv4 drops into a random leaf on every insert, producing constant page splits, half-empty pages, and a buffer pool thrashing on leaves it cannot keep hot. On a clustered engine a random UUID primary key can cut insert throughput by an order of magnitude and roughly double the table's size. The same cost applies to an index on a heap engine, and here it applies to the table itself.

**The key must be narrow, because it is copied into every secondary index.** Every secondary entry carries the full primary key as its locator. A `BIGINT` costs 8 bytes per entry and a `CHAR(36)` UUID costs 36 or more, so five secondary indexes over 50 million rows turn that per-entry difference into gigabytes of pure overhead.

> [!IMPORTANT]
> On a clustered engine, the primary key must be sequential so that inserts append, and narrow so that secondary indexes stay small. A sequential ULID, Snowflake or `BIGINT` qualifies; a random UUIDv4 or a wide composite does not, unless you also keep a sequential surrogate key. On a heap engine the pressure is far lower, since the heap absorbs random inserts and indexes store fixed-size TIDs whatever the key width, though a random key still hurts index locality.

This is the storage-layer reason behind the ID advice in [Access Patterns and Keys](01-access-patterns-and-keys.md). Naming the clustered-index mechanism is what shows the choice was reasoned rather than copied.

## 5. Covering indexes: removing the fetch

Both layouts pay for the fetch at the end, one hop on a heap and two on a clustered table. The cheapest fetch is the one that never happens.

A **covering index** for a query contains every column the query references, so the engine answers from the index and never touches the table. The plan node is an index-only scan: no heap fetch on PostgreSQL, no second descent on InnoDB. "References" means all of it, the `SELECT` list, the `WHERE` and the `ORDER BY`, and missing one column puts you back to fetching the full row.

A covering index has two kinds of column, and merging them is a common and expensive mistake. **Key columns** are part of the sorted tree key: they drive seeking and ordering, they obey ESR, and they appear at every level of the tree including the internal nodes. **Payload columns**, spelled `INCLUDE` in PostgreSQL and SQL Server, ride along only in the leaf pages. They are not sorted, cannot be seeked or ordered on, and exist to be returned.

```sql
CREATE INDEX idx_orders_cover
  ON orders (customer_id, status)      -- key columns: seek and ESR
  INCLUDE (total_cents, created_at);   -- payload: returned only, not seekable
```

![Covering index leaf entries holding key columns, INCLUDE payload columns and a locator](assets/composite-and-covering-indexes/covering-index-include-leaf.svg)

The leaf entry still carries a locator, so on a heap engine it is roughly `(customer_id, status) -> INCLUDE(total_cents, created_at) -> TID(page, slot)`. The point is that the executor no longer has to follow that locator merely to read `total_cents`.

The split between key and payload matters for the shape of the tree. `INCLUDE` columns do not bloat the internal nodes, so fanout stays high and the tree stays short. Put the same columns in the key and you widen every internal page, drop the fanout and add tree levels, for columns you never seek on. Key columns for what you search and sort by, payload for what you only return. Engines without `INCLUDE`, such as MySQL and InnoDB, can only cover by adding columns to the key itself, which is a real limitation worth naming out loud.

`SELECT *` can never be covered cheaply, so tighten the query to the columns actually rendered:

```sql
SELECT customer_id, status, total_cents
FROM orders
WHERE customer_id = 42 AND status = 'open';
```

```text
INDEX(customer_id, status)
   -> Index Scan + N heap fetches        ~0.3 ms warm  ·  ~3 ms cold

INDEX(customer_id, status) INCLUDE (total_cents)
   -> Index Only Scan · Heap Fetches: 0  ~0.05 ms      ·  the cold-cache penalty is gone
```

The win is largest on the cold path, because a non-covering scan pays one random fetch per row returned and the covering scan pays none. For a query returning hundreds of rows, that is hundreds of random I/Os against zero.

### What covering costs

Covering is the write tax from the previous note, larger, because every payload column is copied into every leaf entry.

Disk grows by the payload width times the row count. Writes get more expensive in a way that is easy to miss: an update to any payload column now changes bytes that were copied into the index leaf. Without the covering index, updating `total_cents` might have been a heap-only change; with `INCLUDE (total_cents)` the index has to be maintained too. The column still does not make a row findable, and it now makes the index entry stale when it changes. PostgreSQL's HOT optimization avoids index maintenance only when no indexed column changes, and `INCLUDE` columns count as indexed for that test.

And there are diminishing returns. An index that includes half the table's columns is approaching a second copy of the table, at which point a materialized view or a read replica is the honest answer.

The rule of thumb: cover a hot, narrow, read-dominated query, meaning a handful of small columns read far more often than they are written. Do not `INCLUDE` everything to be safe, which is over-indexing with a performance justification attached.

## 6. Why an index-only scan sometimes touches the heap anyway

One PostgreSQL wrinkle changes how much of that benefit you actually get, and it is a visibility issue rather than a layout one. Heap-versus-clustered decides where a row physically lives. MVCC decides which version of it a given transaction may see. The two are independent, and PostgreSQL makes both choices in a way that interacts.

A covering index carries the returned column values in its leaf entries. It does not carry the transaction-visibility state for every row version that concurrent transactions might need, because the "is this version visible to me?" decision lives in the heap tuple header, in `xmin` and `xmax`, and not in ordinary index entries.

So even with a perfectly covering index, PostgreSQL has to confirm visibility before trusting the leaf. It uses the **visibility map**, one bit per heap page meaning "every tuple on this page is visible to every transaction". An all-visible page lets the engine skip the heap, which is a true index-only scan. A page that is not all-visible, because of a recent write, sends the engine to the heap for that row.

The consequence is operational. An index-only scan's benefit depends on `VACUUM`. On a write-heavy or rarely vacuumed table the visibility map goes stale, `EXPLAIN ANALYZE` shows `Heap Fetches:` climbing, and the optimization erodes without anything appearing to change. "My index-only scan got slow" is usually "autovacuum is behind". Other engines encode visibility differently, so do not transfer this rule mechanically.

For the full picture, see [Concurrency Control](../06-consistency/02-concurrency-control.md). The short framing for index design: indexes find candidate tuple versions, and tuple headers decide whether a transaction can see them.

<details><summary>Check yourself: you have <code>INDEX(tenant_id, created_at)</code> and the query is <code>WHERE tenant_id = ? AND status = 'open' ORDER BY created_at DESC LIMIT 50</code>. What changes, and why?</summary>
`status` is an equality predicate that is not in the index, so every entry for the tenant is read and filtered in CPU, and for a large tenant that is most of the work. ESR says the order should be `(tenant_id, status, created_at)`: two equality columns first, then the sort column, which is then still sorted inside the pinned run so the `ORDER BY` is free and the `LIMIT` stops the scan after 50 entries. Note that the new column goes in the middle rather than on the end, which is the move people get wrong.</details>

<details><summary>Check yourself: on InnoDB, a table has a <code>CHAR(36)</code> UUIDv4 primary key, five secondary indexes and 50 million rows. Name the two separate costs.</summary>
Insert fragmentation and index size, and they are independent. Each insert lands at a random leaf of the clustered tree, which is the table, so you get constant page splits, half-empty pages and a thrashing buffer pool (section 4). Separately, every secondary entry carries the full 36-byte key as its locator instead of 8 bytes, so five indexes over 50 million rows waste gigabytes. Switching to a sequential narrow key fixes both; switching to a heap engine would relieve the first and not the second.</details>

## Incidents

### A query got 500 times slower after an index change

Signal: a `Sort` node appearing above the index scan in `EXPLAIN`, and a `LIMIT` that no longer stops the scan early.

<details><summary>Cause and fix</summary>A range column was placed before the sort column, so rows no longer emerge in order and the whole result has to be materialized and sorted (section 3). Reorder the index to equality, sort, range.</details>

### An index is ignored for half the queries that mention its columns

Signal: `EXPLAIN` using the index when the leading column is in the predicate and refusing it otherwise.

<details><summary>Cause and fix</summary>The leftmost-prefix rule (section 2): a seek needs a left-anchored prefix, and the refused queries skip the leading column. Either reorder so that the always-present equality column leads, or accept that those queries need their own index.</details>

### Insert throughput collapsed on a MySQL table

Signal: insert latency an order of magnitude worse than on a comparable table; the table roughly twice the size its row count suggests.

<details><summary>Cause and fix</summary>A random primary key on a clustered engine, so every insert splits a random leaf of the table itself (section 4). Move to a sequential narrow key. On an existing table this is a rebuild, not an `ALTER`, so plan it as a migration.</details>

### An index-only scan slowly stopped being index-only

Signal: `Heap Fetches:` in `EXPLAIN ANALYZE` rising over days on a write-heavy PostgreSQL table.

<details><summary>Cause and fix</summary>The visibility map is stale because autovacuum is behind (section 6), so the engine has to check the heap for pages not marked all-visible. Tune autovacuum for that table rather than changing the index, which is already correct.</details>

### A covering index made writes expensive

Signal: update latency rising after an `INCLUDE` was added, on a column the query only returns.

<details><summary>Cause and fix</summary>`INCLUDE` columns count as indexed for maintenance (section 5), so an update to one now writes the index too and disqualifies the HOT optimization. Cover only read-dominated columns, and drop the payload for anything the write path touches frequently.</details>

## What this does not solve

**Two different leading columns.** Section 2's leftmost-prefix rule makes an index usable from its first column inwards, and an index has one first column. One query that always filters by tenant and another that always filters by status with no tenant therefore need two indexes, and no single ordering serves both.

**The second range column.** Section 3 puts the range column last because that is where the tree can still walk one contiguous span. A second range predicate has no span of its own left to walk, so it becomes a residual filter on rows that have already been fetched.

**Wide covering indexes.** Covering removes the fetch by carrying the query's columns in the leaf entries, so every column carried is stored a second time. Past a handful of small ones the index is a second copy of the table, and a materialized view is the better shape.

**Visibility checks on PostgreSQL.** Covering removes the data fetch, and visibility state lives in the heap tuple header rather than in the leaf, so section 6's check remains. `VACUUM` governs how often it reaches the heap.

**Engine-specific rules.** The primary-key width and sequentiality advice decides throughput on InnoDB, where the leaf of the primary-key tree is the row, and matters far less on PostgreSQL, where the leaf is a pointer into a heap. State which engine you are designing for.

## Interview Use

This is the part of index design that distinguishes memorized answers from reasoned ones, because the rules are short and applying them to a specific query is where the thinking shows.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Which column goes first? | Names the most selective column. | Applies ESR: all equality columns first, then the sort column, then one range column last, and shows what the sort node costs when the range is misplaced. |
| Why is my index not used for this query? | Checks selectivity. | Checks the prefix first, since a skipped leading column disqualifies the index whatever its selectivity, and names the middle-gap case where a seek degrades into a filter. |
| Does the primary key affect index performance? | Says a sequential key helps inserts. | Separates heap from clustered, explains that a clustered secondary lookup is two descents and that the key is copied into every secondary entry, and draws both the sequentiality and the width conclusions from that. |
| How do you make this query faster without a new table? | Proposes a covering index. | Splits key columns from `INCLUDE` payload and explains why payload in the key would cost fanout, then names the write cost and the point at which a materialized view is the better answer. |
| Why is this index-only scan touching the heap? | Mentions vacuum. | Explains that visibility lives in the tuple header and the visibility map is per page, so the optimization depends on autovacuum keeping up, and notes that other engines differ. |

Mistakes that cost points: ordering a composite index by selectivity instead of by role; putting the range column in the middle; assuming an index is usable from any of its columns; `INCLUDE`-ing columns the write path updates constantly; and giving InnoDB advice for a PostgreSQL schema.

## Quick Reference

```text
composite index = ONE tree, key = the tuple, sorted left to right
  seekable prefixes of (a, b, c): (a), (a, b), (a, b, c)
  NOT seekable: (b), (c), (b, c), or anything skipping the lead
  a gap in the middle: seek the prefix, then FILTER the rest in CPU
  one well-ordered composite serves every prefix of itself, for one write tax

ESR, in this order
  E  every equality column       each one narrows the run, order among them barely matters
  S  the ORDER BY column         free ordering, and LIMIT can stop the scan early
  R  one range column, LAST      everything after a range is re-sorted within the span
  range in the middle => a Sort node appears and LIMIT stops helping

heap vs clustered
  heap (PostgreSQL)      every index -> TID; one direct fetch; TIDs are stable
  clustered (InnoDB)     the PK tree IS the table; rows live in its leaves
                         secondary -> PK value -> second descent (~2x a heap fetch)
                         PK range scans and ORDER BY pk are free
  clustered consequences: PK must be SEQUENTIAL (or inserts split random leaves)
                          and NARROW (it is copied into every secondary entry)

covering
  covers only if the index has EVERY referenced column: SELECT, WHERE and ORDER BY
  key columns     seek + sort, present at every tree level, obey ESR
  INCLUDE payload leaves only, returned not seeked, keeps fanout high
  cost: payload width x rows, and an update to a payload column now writes the index
        (INCLUDE counts as indexed, so HOT no longer applies)
  half the table's columns in an index => use a materialized view instead

PostgreSQL index-only scans
  visibility lives in the heap tuple header, not the index
  the visibility map is one bit per page: all-visible => heap skipped
  Heap Fetches climbing in EXPLAIN ANALYZE => autovacuum is behind, not a bad index
```

## Related Notes

- [Index Fundamentals](07-index-fundamentals.md): selectivity, the planner, and the cost of the index you are ordering.
- [Index Types](09-index-types.md): what to reach for when the ordered B+ tree is the wrong structure.
- [Operating Indexes](10-operating-indexes.md): building these on a live table, and auditing the ones you have.
- [Database Storage Engines](../04-storage/02-database-storage-engines.md): heap pages, slotted pages, TIDs and B+ tree mechanics.
- [Concurrency Control](../06-consistency/02-concurrency-control.md): MVCC and the tuple headers behind section 6.
