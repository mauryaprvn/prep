# Index Fundamentals

You have a table of 50 million orders and a dashboard that lists one customer's orders:

```text
orders                                    ~50,000,000 rows
  order_id      BIGINT      PK             ~300 bytes/row
  customer_id   BIGINT                     -> ~15 GB heap
  status        TEXT        'open' | 'paid' | 'shipped' | 'cancelled'
  total_cents   BIGINT
  created_at    TIMESTAMP
```

```sql
SELECT * FROM orders WHERE customer_id = 42;
```

A typical customer has about 120 orders, and the query takes 800 ms. The primary key is `order_id`, which does nothing for a predicate on `customer_id`, so the database reads all 15 GB, roughly 1.9 million pages of 8 KB, and discards 49,999,880 rows to keep 120. Caching the whole table in RAM does not rescue it either, because it is then CPU-bound on 50 million comparisons.

Adding an index on `customer_id` takes that query to 0.4 ms. It also adds about 1.5 GB of disk, an extra write on every insert for as long as the index exists, and a chance that the planner declines to use it at all. This note is about deciding whether that trade is worth making, and about why an index you created and paid for sometimes sits unused.

It assumes you have already written the access pattern as a sentence, in the form [Access Patterns and Keys](01-access-patterns-and-keys.md) gives. Without a named query there is nothing to index for. It does not cover how a B+ tree splits a page or how an LSM merges files; those are in [Database Storage Engines](../04-storage/03-database-storage-engines.md) and [LSM Trees](../04-storage/04-lsm-trees.md).

> [!NOTE]
> Database documentation calls the default ordered index a **B-tree**, and `btree` is the access-method name you type. Physically, row-store indexes are usually B+ tree variants: internal pages route by separator keys, leaf pages hold the entries, and leaves are linked for range scans. These notes say B+ tree when discussing pages and leaves, and B-tree when naming the SQL index type.

## 1. An index is a second table

The most useful reframe is to stop thinking of an index as a setting you switch on for a column. It is a separate, smaller structure, sorted by a key you choose, carrying enough information to find the real row.

![An index is a sorted projection of the table, rather than part of the table](assets/index-fundamentals/table-vs-index-projection.svg)

That framing also separates two things people merge. A **primary key** is a logical rule before it is any kind of structure: every row has one identity value, that value is unique and non-null, and other tables can reference it safely. A **secondary index** is an additional lookup path to a row whose identity is already defined.

Most row stores enforce the primary-key rule with an ordered access path, and how they do it differs enough to matter. In a heap engine such as PostgreSQL, `PRIMARY KEY (order_id)` creates a separate unique `btree` index whose leaf entries point at heap rows. In a clustered engine such as InnoDB, the primary-key B+ tree is not a projection beside the table, it *is* the table: full rows live in its leaf pages.

### A table does not have to have one

SQL does not require a primary key, and seeing what you lose without one makes the distinction concrete:

```sql
CREATE TABLE users (
  id BIGINT,
  name TEXT
);
```

In PostgreSQL that creates heap pages, slots and tuple bytes, and nothing else. There is no `users_pkey` and no `btree` on `id`, so `SELECT * FROM users WHERE id = 42` scans the heap until you add an index or declare the key. Each physical tuple does have a locator, `TID(page, slot)`, but that answers "where are the bytes?" rather than "what is this row?", and it is not a stable contract that foreign keys, APIs, dedupe or upserts can be built on. PostgreSQL also keeps a free-space map and a visibility map, and neither of those is an index over your rows, so neither makes that query fast.

A clustered engine has a different problem, because the table itself needs an order. InnoDB uses the declared primary key when there is one, falls back to a suitable `UNIQUE NOT NULL` index, and otherwise invents a hidden internal row id purely so the clustered B+ tree has something to sort by. That hidden id is storage machinery and not a declared key.

So the precise rule: declare a primary key and most databases create or use an ordered access path to enforce it; omit one and the engine still stores your rows, but your schema has no row-identity rule. That is defensible for staging tables, append-only events and scratch analysis, and it is a design smell on an OLTP table.

### What the locator holds

A secondary index is always about a different lookup path from identity. If identity is `order_id` and the query asks for `customer_id = 42`, the secondary index is another ordered projection pointing back at the row, and what it points *with* depends on the engine:

```text
Heap engine secondary index:       customer_id -> TID(page, slot)
Clustered engine secondary index:  customer_id -> primary_key -> clustered row
```

That difference has consequences for key width and for what a lookup costs, which [Composite and Covering Indexes](08-composite-and-covering-indexes.md) picks up. For now it is enough to know that the index gets you to a locator, and the locator still has to be followed.

## 2. Counting the trade

With the object pinned down, count both sides for the query in the opening.

The benefit is large and specific. Without the index, the only access path is the sequential scan:

```text
EXPLAIN ANALYZE  SELECT * FROM orders WHERE customer_id = 42;

Seq Scan on orders
  Filter: customer_id = 42
  Rows Removed by Filter: 49,999,880
  rows=120        actual time ~ 800 ms
```

With it, the B+ tree on `customer_id` is about four levels deep, its top two levels are usually cached, and the descent costs one or two real page reads. The leaf hands back 120 locators and the engine gathers the rows:

```text
Index Scan using idx_orders_customer on orders
  Index Cond: customer_id = 42
  rows=120        actual time ~ 0.4 ms
```

That is roughly 2000 times faster, for this one query shape.

The cost is permanent and arrives on every write:

| Cost | Paid when | Magnitude here |
|---|---|---|
| Disk | always, while the index exists | 50M entries at ~18 B plus B+ tree overhead, about 1.5 GB, around 10% of the heap |
| Write amplification | every insert and delete, and every update of `customer_id` | one more B+ tree write per row operation: find the leaf, perhaps split it, emit WAL |
| Buffer-pool pressure | continuously | index pages compete with heap pages for RAM |
| Build time | once, at `CREATE INDEX` | minutes on 50M rows, hours on a 10 TB table |
| Planner time | every query compiled | tiny per index, and real once a table carries 15 of them |

The write line is the one to say out loud, and the reason is that the table already had an index. Because `orders` has a primary key, an insert already maintains the row plus the primary-key access path. The new index adds a third maintained structure that the database keeps in lockstep forever, whether or not anybody runs the read:

```text
row mutation work = base row write + primary-key access path + secondary indexes touched
```

So the question is never "does this table have an index?". It does. The question is whether this additional projection is worth one more write path, more disk and more cache pressure. Five secondary indexes on `orders` means every insert maintains seven things, and that number is what kills naive over-indexing.

### The answer is a ratio, not a verdict

"Is this index worth it?" has no answer until you state the table's read-to-write ratio, and the same index is obviously right on one table and obviously wrong on another.

`orders` is read on every dashboard load and written once per purchase, so call it 1000:1. Spending one extra write to save a 2000-times-slower read is not a trade at all. Index it.

An append-only `audit_log` is written on every privileged action and read during incident forensics, so call it 1:10,000. Each extra index there is close to pure tax: another maintained write path to accelerate a query that runs twice a quarter. Scan it, or build the read path when forensics actually needs one.

That is the whole discipline in a sentence: an index is a standing write tax you pay so that one named read shape stays cheap, and it is justified only when reads of that shape dominate writes to the table.

And even when the ratio says yes, creating the index and getting it used are different things. Change that query by one word and the planner walks past the index back to the 800 ms scan.

## 3. The planner decides, and it decides with arithmetic

You do not choose whether an index is used. A cost-based planner does, and once you can follow its arithmetic you can design indexes it has no rational reason to refuse.

**Selectivity** is the fraction of the table a predicate is estimated to return:

```text
selectivity(predicate) = estimated matching rows / total rows
```

A predicate is selective when that fraction is small. The planner compares two paths:

```text
Index path  ~  descend the B+ tree (~2 cached reads) + matchedRows x one random heap fetch
Seq scan    ~  tablePages x one sequential read, then filter every row in CPU
```

The expensive part of the index path is the heap fetch, not the tree walk. The leaf entries for `customer_id = 42` sit next to each other, and the rows they point at are scattered across the heap.

![An index scan finds locators quickly and then jumps across random heap pages](assets/index-fundamentals/secondary-index-random-heap-fetch.svg)

A random page fetch costs far more than a sequential one, and PostgreSQL prices that difference directly, with `random_page_cost` at 4.0 against `seq_page_cost` at 1.0. So the index path wins only while `matchedRows` stays small enough that its pile of random fetches is cheaper than streaming the whole heap. Past a threshold, commonly somewhere around 5 to 20% of the table, the sequential scan is genuinely faster and the planner picks it correctly.

Two equality predicates on the same table, two opposite verdicts:

```text
SELECT * FROM orders WHERE customer_id = 42;     -- ~120 rows -> 0.0002%
   -> Index Scan using idx_orders_customer       -- selective: the index wins

SELECT * FROM orders WHERE status = 'shipped';   -- ~12,500,000 rows -> 25%
   -> Seq Scan on orders                         -- non-selective: index refused
      (even with CREATE INDEX idx_orders_status in place)
```

Twelve million random heap fetches lose to one sequential pass over 1.9 million pages. The index on `status` is not broken, it is rationally declined.

> [!IMPORTANT]
> An index the planner refuses is worse than no index. You still pay its disk footprint and its write tax on every insert, and you get the sequential scan anyway. It is pure cost with no benefit.

## 4. Cardinality is about the column, selectivity is about the value

**Cardinality** is the number of distinct values in a column. `status` has four; `customer_id` has hundreds of thousands. A single-column equality index can only be selective when a typical value matches few rows, which a four-value column with an even spread can never manage. `status` was unusable as a lone index the moment the column was defined, and no amount of tuning changes that.

The distinction worth carrying is that a low-cardinality column can still be selective for a rare value:

```text
status distribution:  paid 55%   shipped 25%   open 19.5%   cancelled 0.5%

WHERE status = 'paid'        -> 27.5M rows  -> Seq Scan
WHERE status = 'cancelled'   -> 250k rows   -> Index Scan
```

Same index, opposite outcomes. The planner is not judging the index in the abstract. It is asking one narrow question: for this predicate value, how many rows do I expect to touch?

## 5. Where the estimate comes from, and how it goes wrong

The obvious next question is how the planner knew those two values match different numbers of rows, given that counting them would itself be a scan.

It does not count. It reads statistics gathered earlier by `ANALYZE`, which autovacuum runs for you:

```text
n_distinct     roughly how many different values exist
MCV list       the most common values, and their frequencies
histogram      the value distribution, for ranges like created_at > ?
```

`ANALYZE` and `EXPLAIN` are diagnostic and maintenance commands rather than application SQL, and they are the two you will use constantly:

| Command | What it does | Does it run the query? |
|---|---|---|
| `EXPLAIN SELECT ...` | shows the plan the database expects to use, with estimated rows and cost | no |
| `EXPLAIN ANALYZE SELECT ...` | runs it and shows the estimate next to what happened: actual rows, time, loops | yes |
| `ANALYZE table_name;` | refreshes the statistics the planner will use for future estimates | no, it samples the table |

Engines spell this differently: PostgreSQL says `ANALYZE orders;`, MySQL says `ANALYZE TABLE orders;`, SQL Server has statistics updates and graphical plans. The concept is identical, and so is the failure.

Statistics go stale. After a bulk load, a backfill or an unusual traffic spike, the real distribution no longer matches the last `ANALYZE`, the estimate is wrong, and the planner picks the wrong path: a sequential scan where the index would have won, or an index scan that explodes into far more heap fetches than it budgeted for.

```text
EXPLAIN ANALYZE  SELECT ...;
   ... (estimated rows=120)  (actual rows=2,300,000)   <- 19,000x off: stale statistics
```

A large gap between estimated and actual rows is the signature, and the fix is `ANALYZE orders;` rather than a new index. A good share of "why is this query suddenly slow" incidents are stale statistics that look exactly like a missing index.

![The planner estimates matching rows from statistics, then picks an index scan, a bitmap heap scan, or a sequential scan](assets/index-fundamentals/planner-statistics-bitmap-scan.svg)

## 6. The middle ground: bitmap heap scans

The crossover between the two plans is not a wall, and the figure above shows the third option between them.

There is a middle case where the index is genuinely useful and fetching rows one at a time would produce too many random jumps. For that, the planner can use a **bitmap heap scan**, which runs in two phases. It walks the index and collects every matching locator, then groups those locators by heap page and reads the pages in physical order. "Jump to page 1842, then page 14, then page 3301" becomes "read page 14, then 1842, then 3301". It is not as cheap as a small index scan, and it avoids the worst of random row-by-row fetching.

Read the three plans as a spectrum rather than as three unrelated strategies:

| Plan | What it means |
|---|---|
| `Index Scan` | few matches, so the random heap fetches do not add up |
| `Bitmap Heap Scan` | a medium number of matches: use the index, but batch the heap reads by page |
| `Seq Scan` | many matches, so streaming the table once is cheaper than using the index |

## 7. What all of this means for design

Four rules fall out, and each one traces back to the arithmetic above:

**Never create a lone index on a low-cardinality column.** It will be refused for the common values, which is where your traffic is, and you will pay the write tax regardless.

**A low-cardinality column earns its place as the leading column of a composite index, or behind a partial-index predicate.** Both are ways of making the column selective again, and they are the subjects of the next two notes.

**Keep statistics fresh, especially after bulk loads.** A missing index and a stale estimate present identically, and only one of them needs a new index.

**Verify with `EXPLAIN`, never by assumption.** The gap between estimated and actual rows is the single most informative number in the output.

That first rule contains the opening to everything that follows. `status` alone is useless, and `status` combined with another column is powerful, which raises the question that dominates real index design: when an index spans several columns, which one goes first? [Composite and Covering Indexes](08-composite-and-covering-indexes.md) answers it.

<details><summary>Check yourself: you add an index on <code>status</code>, and <code>EXPLAIN</code> still shows a sequential scan for <code>WHERE status = 'paid'</code>. Is the index broken?</summary>
No, it is being declined correctly (sections 3 and 4). `paid` is about 55% of the table, so the index path would mean roughly 27 million random heap fetches against one sequential pass over 1.9 million pages. The planner is right, and the index is now pure cost: disk, write amplification and cache pressure for a path nothing will take. Either drop it, or make it useful by putting a selective column in front of it or attaching a predicate to it.</details>

<details><summary>Check yourself: a query that ran in 2 ms for a year now takes 900 ms. Nothing was deployed. <code>EXPLAIN ANALYZE</code> shows estimated rows 50, actual rows 1,200,000. What do you do first?</summary>
Run `ANALYZE` on the table (section 5). A four-order-of-magnitude gap between estimated and actual is the signature of stale statistics, not of a missing index, and something recently changed the distribution, usually a bulk load or a backfill. Adding an index here would be treating the symptom, and would leave you with a new permanent write cost on top of the real problem.</details>

## Incidents

### A new index changed nothing

Signal: query time unchanged after `CREATE INDEX`; `EXPLAIN` shows a sequential scan with the index present.

<details><summary>Cause and fix</summary>Either the predicate is not selective enough for the planner to prefer the index (sections 3 and 4), or the statistics are stale and the estimate is wrong (section 5). Check estimated against actual rows first, because that distinguishes the two in one command. If the predicate is genuinely non-selective, the index cannot be rescued by tuning and should be dropped or redesigned.</details>

### Inserts got slower after a performance push

Signal: write latency rising over weeks, with no change to the write path; several indexes added recently.

<details><summary>Cause and fix</summary>Write amplification (section 2): every insert now maintains the row, the primary-key path and every secondary index. Audit which named access pattern each index serves, and drop the ones that cannot name one. Count the cost before adding the next.</details>

### One query is fast and an almost identical one is slow

Signal: the same SQL with a different literal value taking 1,000 times longer.

<details><summary>Cause and fix</summary>Selectivity is a property of the value, not of the column (section 4). The fast value is rare and takes the index; the common value is served by a sequential scan. This is correct behaviour. If the common value must also be fast, it needs a different design, usually a composite or partial index.</details>

### A query intermittently explodes in latency

Signal: p99 far above p50 for one query; `EXPLAIN ANALYZE` on a slow run shows an index scan with an enormous actual row count.

<details><summary>Cause and fix</summary>The planner is reusing an estimate that fits some parameter values and not others, or the statistics are stale enough to misprice the path (section 5). Refresh statistics, then check whether the predicate's distribution is skewed enough that one plan cannot serve both ends of it.</details>

## What this does not solve

**Selectivity.** Selectivity belongs to the predicate value and the data behind it, which section 4 settles before any index exists. An index offers the planner a cheaper path for a predicate that already matches few rows, so a 25% predicate stays a sequential scan whatever you build over it.

**An index against a key.** Index choice decides how rows are found once a query has reached a partition. Which partitions it reaches at all is decided by the keys, so a query that fans out across every partition keeps fanning out however it is indexed. That is [Access Patterns and Keys](01-access-patterns-and-keys.md).

**Statistics are an estimate.** They are sampled, they age, and the planner's decision is only as good as they are.

**The structure of the index itself.** Page splits, fanout, height and compaction are storage-engine behaviour, and they live in [Database Storage Engines](../04-storage/03-database-storage-engines.md).

**Fail open or fail closed.** Index selection fails open: a refused index gives you a slower correct answer, never a wrong one. The failure that is not safe is the write tax, which is charged whether or not anything benefits.

## Interview Use

Bring this up the moment someone proposes an index, including when you propose it yourself. The signal is not knowing that indexes make reads fast; it is costing them and knowing when the planner will decline.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| Would you index this column? | Picks a selective column and explains the read it serves. | States the read-to-write ratio first, counts the extra write path and disk, and refuses to index a column whose common values are not selective. |
| Why is the planner ignoring my index? | Says the predicate may not be selective. | Separates cardinality from selectivity, gives the rough 5 to 20% crossover and the random-versus-sequential cost ratio behind it, and checks estimated against actual rows before concluding anything. |
| This query got slow overnight. | Looks at the plan. | Checks the estimate-versus-actual gap first and names stale statistics as the most common cause, before proposing any schema change. |
| What does an index cost? | One extra write per insert. | Names all five costs, writes the mutation-work formula, and points out that the table already pays for the primary-key path before any secondary index exists. |
| What is a bitmap heap scan? | A plan between an index scan and a sequential scan. | Explains the two phases and why batching locators by page converts random I/O into sequential I/O, and reads the three plans as one cost spectrum. |

Mistakes that cost points: indexing a four-value status column on its own; proposing an index without naming the access pattern; assuming an index is used because it exists; and treating a sudden slowdown as a missing index without looking at the row estimates.

## Quick Reference

```text
what an index is
  a second, smaller, sorted structure that maps a key -> row locator
  heap engine:      key -> TID(page, slot)
  clustered engine: key -> primary key -> the clustered row (the PK tree IS the table)
  primary key = a logical identity rule, usually enforced by an ordered access path

the cost, every write, forever
  row mutation work = base row + primary-key path + every secondary index touched
  plus disk (~10% of the heap here), buffer-pool pressure, build time, planner time
  the question is the read:write ratio of the TABLE, not the speedup of the QUERY

the planner's arithmetic
  selectivity = estimated matching rows / total rows
  index path ~ 2 cached reads + matchedRows x random fetch   (random_page_cost 4.0)
  seq scan   ~ tablePages x sequential read                  (seq_page_cost 1.0)
  crossover commonly ~5-20% of the table
  an index the planner refuses is worse than no index

cardinality vs selectivity
  cardinality = distinct values in the COLUMN
  selectivity = fraction matched by THIS VALUE
  4-value column: useless alone; usable as a composite prefix or a partial predicate
  status='paid' (55%) -> seq scan;  status='cancelled' (0.5%) -> index scan

statistics
  ANALYZE gathers n_distinct, MCV list, histogram
  EXPLAIN shows the plan; EXPLAIN ANALYZE runs it and shows actual vs estimated
  a large estimated/actual gap = stale stats, not a missing index

the three plans
  Index Scan        few matches, random fetches are fine
  Bitmap Heap Scan  medium: collect locators, then read heap pages in page order
  Seq Scan          many matches, stream the table once
```

## Related Notes

- [Composite and Covering Indexes](08-composite-and-covering-indexes.md): column order, the ESR rule, clustered tables, and removing the heap fetch entirely.
- [Index Types](09-index-types.md): what to use when the ordered B+ tree is the wrong shape.
- [Operating Indexes](10-operating-indexes.md): building one on a live table, bloat, and the audit.
- [Access Patterns and Keys](01-access-patterns-and-keys.md): the access pattern an index has to serve before it is allowed to exist.
- [Database Storage Engines](../04-storage/03-database-storage-engines.md): heap files, slotted pages, B+ tree mechanics and the visibility map.
