# Index Design — A Staff-Level Lesson

This is the F2 companion note. [Data Modeling and Key Design](data-modeling-and-key-design.md)
answers *what query do I have*. This note answers *what index serves it, and will the
planner actually use it*. Read it linearly the first time.

---

## 1. Three Layers Hide Under "Index Design"

When an interviewer says "design the indexes for this," three different questions are
bundled into one sentence. Engineers collapse them — and the collapse is exactly where
weak answers come from. Pull them apart before you touch a schema.

```
┌────────────────────────────────────────────────────────────────────┐
│  LAYER 1 — Access-pattern & key design                             │
│  "What query do I even have?"                                      │
│  entities · access patterns · primary / partition / sort keys      │
│  → data-modeling-and-key-design.md  (§6–§8)                        │
├────────────────────────────────────────────────────────────────────┤
│  LAYER 2 — Index design        ◄────────  THIS NOTE                │
│  "Given the query, which index — which type, which columns,        │
│   in which order — and how do I KNOW the planner will use it?"     │
├────────────────────────────────────────────────────────────────────┤
│  LAYER 3 — Storage internals                                       │
│  "How does a B+ tree split a page? How does an LSM merge files?"   │
│  → database-storage-engines.md (§6–§17) · ../lsm-trees.md          │
└────────────────────────────────────────────────────────────────────┘
```

**Layer 1 is a product question.** Before any index exists you must have written the
access pattern as a sentence: *given X, return Y, ordered by Z, latency L, QPS class Q.*
No pattern, no index. That work is done in the key-design note and this note assumes it.

**Layer 3 is a data-structure question.** *Why* an index makes a lookup `O(log n)` instead
of `O(n)`, why range scans are cheap, why random inserts hurt — that is B+ tree fanout,
page splits, LSM compaction, bloom filters. Those mechanics are the "sub-algorithms"
under an index, and they already have deep notes:

| Sub-algorithm | Note |
|---|---|
| B+ tree: search, page split, fanout, height | `database-storage-engines.md` §6–§9 |
| Heap file & slotted page | `database-storage-engines.md` §3–§4 |
| Clustered vs non-clustered on disk | `database-storage-engines.md` §25, §27 |
| Index-only scan internals | `database-storage-engines.md` §19 |
| LSM / SSTable / bloom filter / compaction | `../lsm-trees.md`, `database-storage-engines.md` §13–§17 |

**Terminology: B-tree vs B+ tree.** Database documentation often calls the default
ordered index a **B-tree** or `btree` access method. Physically, row-store database
indexes are usually **B+ tree** variants: internal pages route by separator keys, leaf
pages hold entries, and leaf pages are linked for range scans. This note uses **B+ tree**
when discussing physical pages, leaves, clustered storage, or row locators. It uses
**B-tree** only when naming the SQL index type as engines and docs usually do. Read the
section 8 B-tree row as "the default ordered B+ tree family," not as the textbook B-tree
that stores records in internal nodes too.

**Layer 2 — this note — is the engineering-judgment question in the middle.** It is the
layer interviews actually probe at staff level, because Layer 1 is "did you listen" and
Layer 3 is "did you read a book," but Layer 2 is "can you reason." It asks things the
other two layers never do:

- This query filters on three columns. Which column goes *first* in the index, and why?
- I created the index. `EXPLAIN` shows a sequential scan anyway. Why did the planner
  refuse it?
- Is the win worth the write tax — every index is a write on every insert?
- Point lookup, range scan, full-text, "rows near this lat/lng" — each wants a *different
  kind* of index. Which one?
- This index lives on a 10 TB sharded table. How is it even built without downtime?

A staff answer treats an index as a deliberate, costed artifact aimed at one named
access pattern — not as a reflex you sprinkle on slow queries. The rest of this note is
how to make that decision defensibly.

The first move is to make the *cost* concrete, because every later decision is a
cost-versus-benefit trade. That starts with one reframe: an index is not a setting you
flip on a column. It is a second table.

---

## 2. A Worked Trade — One Secondary Index, Counted Both Ways

Abstract cost models don't stick. Count a real one. Here is the table for the rest of
this note:

```
orders                                    ~50,000,000 rows
  order_id      BIGINT      PK             ~300 bytes/row
  customer_id   BIGINT                     → ~15 GB heap
  status        TEXT        'open' | 'paid' | 'shipped' | 'cancelled'
  total_cents   BIGINT
  created_at    TIMESTAMP
  ...
```

Before counting the trade, pin down the object. The table stores full rows. In this
worked example, **the index we are adding is a secondary index**: a second, smaller
structure sorted by one non-primary access key and carrying enough information to find
the real row.

![An index is a sorted projection of the table, not the table itself](assets/index-design/table-vs-index-projection.svg)

This is also the cleanest way to separate **primary key** from **index**. The primary key
is a logical rule before it is a physical structure: every row must have one identity
value, that value must be unique and non-null, and other tables can safely reference it.

Most row-store databases enforce that rule by creating or using a unique ordered access
path. In a heap engine such as PostgreSQL, `PRIMARY KEY (order_id)` normally creates a
separate unique `btree` index whose leaf entries point to heap rows. In a clustered
engine such as InnoDB, the primary-key B+ tree is not merely a side projection. It is the
table's physical order, and full rows live in its leaf pages. So yes, the database usually
builds an index-like structure for the primary key, but no, it is not always a separate
projection beside the table.

### Can a table have no primary key?

Yes. SQL does not require every table to declare a primary key:

```sql
CREATE TABLE click_events (
  user_id BIGINT,
  event_type TEXT,
  created_at TIMESTAMP
);
```

That table has no application-visible row identity. A heap engine can still store it as
ordinary heap pages. Each physical tuple has a locator like `TID(page, slot)`, but that
locator answers "where are the bytes?" not "what is this row?" It is not a stable schema
contract for foreign keys, APIs, dedupe, or upserts.

In PostgreSQL, this can be literal: a user table can be just a heap file with no B+ tree
over its rows.

```sql
CREATE TABLE users (
  id BIGINT,
  name TEXT
);
```

That creates heap pages, slots, and tuple bytes. It does **not** create `users_pkey`, and
it does **not** create a `btree` on `id`. A query like:

```sql
SELECT * FROM users WHERE id = 42;
```

must scan the heap until you add an index:

```sql
CREATE INDEX idx_users_id ON users (id);
```

or declare the key:

```sql
CREATE TABLE users (
  id BIGINT PRIMARY KEY,
  name TEXT
);
```

The `PRIMARY KEY` version still has a heap table, but now PostgreSQL also creates a unique
`btree` access path:

```text
id -> TID(page, slot)
```

PostgreSQL also maintains internal helper files such as the free-space map and visibility
map, but those are not B+ tree indexes over your rows. They do not make `WHERE id = 42`
fast. They help the heap manage free space and visibility.

A clustered engine has a different problem: the table itself needs an order. InnoDB uses
the declared primary key when one exists. If not, it can choose a suitable `UNIQUE NOT
NULL` index. If neither exists, it creates a hidden internal row id so the clustered B+
tree has something to sort by. That hidden row id is storage machinery, not a declared
primary key.

So the precise rule is: **if you declare a primary key, most databases create or use an
ordered access path to enforce it.** If you do not declare one, the engine can still store
rows, but your schema has no explicit row-identity rule. That can be fine for staging,
append-only events, or temporary analysis tables. For OLTP tables, it is usually a design
smell.

A secondary index is always about a **different lookup path** from the row's identity. If
the table's identity is `order_id`, but your query is `WHERE customer_id = 42`, a
secondary index on `customer_id` creates another ordered projection:

```text
customer_id -> row locator
```

What the locator contains depends on the engine. In a heap engine it points directly to a
heap tuple, like `TID(page, slot)`. In a clustered engine it usually points to the primary
key, because the primary-key B+ tree is the table:

```text
Heap engine secondary index:       customer_id -> TID(page, slot)
Clustered engine secondary index:  customer_id -> primary_key -> clustered row
```

So the split is: **primary key** defines row identity; **secondary indexes** add extra
lookup paths. Clustered engines add one more twist: the primary-key access path also
becomes the table's physical order, which §6 visualizes.

One access pattern: **"list a customer's orders."** A typical customer has ~120 orders.
This is **not** a primary-key lookup. The table's primary key is `order_id`, so the
primary-key access path helps queries like `WHERE order_id = ?`. It does not help
`WHERE customer_id = ?`, because many orders can share the same customer.

```sql
SELECT * FROM orders WHERE customer_id = 42;
```

### The benefit side — what the secondary index buys

With no secondary index on `customer_id`, the only useful access path for this query is a
full scan:

```
EXPLAIN ANALYZE  SELECT * FROM orders WHERE customer_id = 42;

Seq Scan on orders
  Filter: customer_id = 42
  Rows Removed by Filter: 49,999,880
  rows=120        actual time ≈ 800 ms
```

The engine reads all ~15 GB — ~1.9 M pages of 8 KB — and throws away 49,999,880 rows to
keep 120. Even with the whole table cached in RAM it is still CPU-bound on 50 M
comparisons. This query cannot be served at interactive latency. Full stop.

Now add the secondary index and re-run the identical query:

```sql
CREATE INDEX idx_orders_customer ON orders (customer_id);
```

```
EXPLAIN ANALYZE  SELECT * FROM orders WHERE customer_id = 42;

Index Scan using idx_orders_customer on orders
  Index Cond: customer_id = 42
  rows=120        actual time ≈ 0.4 ms
```

The ordered B+ tree on `customer_id` is ~4 levels deep; its top two levels are usually
cached, so the descent to the leaf costs ~1–2 real page reads. The leaf hands back 120
row locators, then the engine gathers the rows. On a heap engine those locators are TIDs;
on a clustered engine they are usually primary-key values that lead back to the clustered
row. **~800 ms → ~0.4 ms — roughly 2000×.** That is the benefit, and it is enormous *for
this one query shape*.

### The cost side — the bill the secondary index quietly runs up

This secondary index is a real object with a real, permanent bill:

| Cost | Paid when | Magnitude here |
|---|---|---|
| **Disk** | always, while the index exists | 50 M entries × ~18 B + B+ tree overhead ≈ **~1.5 GB** (~10% of the heap) |
| **Write amplification** | every `INSERT` / `DELETE`; every `UPDATE` of `customer_id` | **+1 B+ tree write** per row op (find leaf, maybe split, emit WAL) |
| **Buffer-pool pressure** | continuously | index pages compete with heap pages for RAM |
| **Build time** | once, at `CREATE INDEX` | minutes on 50 M rows; on a 10 TB table, hours (see §9) |
| **Planner time** | every query compiled | tiny per index, but real once a table has 15 of them |

The write line is the one staff candidates name out loud. Because `orders` already has a
primary key, an insert already maintains the base row plus the primary-key access path.
Adding `idx_orders_customer` adds one more maintained B+ tree. It is a second sorted copy
of `customer_id`, and the database keeps it in lockstep on every relevant write, forever,
whether or not anyone runs the read.

The rule generalizes cleanly:

```
row mutation work  =  base row write  +  primary-key access path  +  secondary indexes touched
```

So the question is not "does the table have an index already?" It does, because of the
primary key. The question is: **is this additional secondary index worth one more write
path, more disk, and more cache pressure?** Five secondary indexes on `orders` means every
order insert maintains the base row, the primary-key path, and five extra projections.
That is your write-amplification budget, and it is the single number that kills naive
over-indexing.

### The real lesson — the trade is a ratio, not a verdict

"Is the index worth it?" has no answer until you state the **read:write ratio** of the
table.

- `orders` is read on every customer dashboard load and written once per purchase —
  call it **1000:1 reads to writes**. Spending one extra write to save a 2000× read is
  not a trade-off; it is free money. **Index it.**
- An append-only `audit_log`, written on every privileged action and read only during
  incident forensics — call it **1:10000**. Here each extra secondary index is almost pure
  tax: it adds another maintained write path to accelerate a query that runs twice a
  quarter. **Don't index it speculatively** — scan it, or build the read path only when
  forensics actually needs it.

That is the whole discipline of Layer 2 in one sentence: *an index is a standing write
tax you pay so that one named read shape stays cheap — justified only when reads of that
shape dominate writes to the table.*

And yet — even when the ratio says yes, even when the index exists, the story isn't over.
Change the query by one word and watch the planner walk straight past
`idx_orders_customer` back to the 800 ms sequential scan. Creating an index and *getting
it used* are two different things. That gap is the next beat.

---

## 3. The Planner Decides — Selectivity Is Arithmetic

You do not get to decide whether an index is used. A cost-based query planner does, and
it decides with arithmetic. Understand the arithmetic and you can design indexes the
planner cannot rationally refuse.

### Selectivity — the one number the planner cares about

**Selectivity** is the fraction of the table a predicate is estimated to return.

```
selectivity(predicate)  =  estimated matching rows  /  total rows
```

A predicate is **selective** when that fraction is small (returns few rows) and
**non-selective** when it is large. The planner compares two access paths:

```
Index path  ≈  descend B+ tree (~2 cached reads)  +  matchedRows × one random heap fetch
Seq scan    ≈  tablePages × one sequential read   (then filter every row in CPU)
```

The random part is the heap fetch, not the B+ tree walk. The B+ tree leaf entries for
`customer_id = 42` sit next to each other, but the rows they point at can live on pages
scattered across the heap.

![A secondary index scan finds TIDs quickly, then may jump across random heap pages](assets/index-design/secondary-index-random-heap-fetch.svg)

A random page fetch is far more expensive than a sequential one — Postgres prices them
`random_page_cost 4.0` vs `seq_page_cost 1.0` by default. So the index path wins *only
while `matchedRows` is small enough that its pile of random fetches stays cheaper than
streaming the whole heap*. Cross a threshold — commonly **~5–20% of the table** — and the
sequential scan is genuinely faster. The planner picks it. Correctly.

### The same index, used and refused

Back to `orders` (50 M rows). Two equality predicates, two verdicts:

```
SELECT * FROM orders WHERE customer_id = 42;     -- ~120 rows  → 0.0002%
   → Index Scan using idx_orders_customer        -- selective: index wins big

SELECT * FROM orders WHERE status = 'shipped';   -- ~12,500,000 rows → 25%
   → Seq Scan on orders                          -- non-selective: index REFUSED
      (even with CREATE INDEX idx_orders_status in place)
```

Twelve million random heap fetches lose to one sequential pass over 1.9 M pages. The
index on `status` is not broken — it is rationally declined. And that is the trap worth
saying out loud in an interview:

> **An index the planner refuses is worse than no index.** You still pay its disk
> footprint and its write tax on every insert — you simply get the sequential scan
> anyway. It is pure cost with zero benefit.

### Cardinality — why `status` was doomed before you typed `CREATE`

**Cardinality** is the number of distinct values in a column. `status` has 4; `customer_id`
has hundreds of thousands. A single-column equality index can only be selective if a
typical value matches few rows — which a 4-value column, evenly distributed, can never do.
`status` was unindexable-as-a-lone-index the moment the column was defined.

The staff-level nuance: **cardinality is about the column; selectivity is about the
value.** A low-cardinality column can still be selective *for a rare value*:

```
status distribution:  paid 55%   shipped 25%   open 19.5%   cancelled 0.5%

WHERE status = 'paid'        → 27.5M rows  → Seq Scan
WHERE status = 'cancelled'   → 250k rows   → Index Scan
```

Same index, opposite verdicts. The planner is not judging the index in isolation. It is
asking one narrow question: *for this predicate value, how many rows do I think I will
touch?*

### Statistics — the planner estimates, and estimates go stale

This section is a direct continuation of the previous one. The previous section said the
planner chooses differently for `status = 'paid'` and `status = 'cancelled'`. The natural
question is: **how did the planner know those values match different numbers of rows?**

It did not count live rows at query time. Counting would already be a scan. Instead, the
planner reads table statistics gathered earlier by `ANALYZE` (autovacuum runs it for you):

```
n_distinct     roughly how many different values exist
MCV list       the most common values and their frequencies
histogram      value distribution for ranges like created_at > ?
```

If `ANALYZE` and `EXPLAIN ANALYZE` sound unfamiliar, that is because they are not normal
application SQL like `SELECT`, `INSERT`, or `CREATE INDEX`. They are **database diagnostic
and maintenance commands**, especially common in PostgreSQL:

| Command | What it does | Does it run the query? |
|---|---|---|
| `EXPLAIN SELECT ...` | Shows the plan the database *expects* to use: index scan, seq scan, estimated rows, estimated cost | No |
| `EXPLAIN ANALYZE SELECT ...` | Runs the query and shows both the estimate and what actually happened: actual rows, actual time, loops | Yes |
| `ANALYZE table_name;` | Refreshes the table statistics the planner uses for future estimates | No, it samples the table |

Different engines spell this differently. PostgreSQL says `ANALYZE orders;`; MySQL uses
`ANALYZE TABLE orders;`; SQL Server has statistics updates and graphical execution
plans. The concept is the same: **the optimizer needs a current map of the data
distribution, and `EXPLAIN` lets you inspect what it decided.**

So for `status = 'paid'`, the planner may read "paid is about 55% of the table" and pick
a sequential scan. For `status = 'cancelled'`, it may read "cancelled is about 0.5%" and
consider the index.

![The planner estimates matching rows from statistics, then chooses index scan, bitmap heap scan, or sequential scan](assets/index-design/planner-statistics-bitmap-scan.svg)

The catch is that statistics can be stale. After a bulk load, backfill, or unusual traffic
spike, the real distribution may no longer match the last `ANALYZE`. Then the estimate is
wrong, and the planner picks the wrong path: a sequential scan where the index would have
won, or an index scan that explodes into far more heap fetches than expected.

```
EXPLAIN ANALYZE  SELECT ...;
   ... (estimated rows=120)  (actual rows=2,300,000)   ← 19,000× off → stale stats
```

A large gap between **estimated** and **actual** rows in `EXPLAIN ANALYZE` is the
signature. The fix is `ANALYZE orders;`, not a new index. Half of all "why is this query
suddenly slow" incidents are stale statistics wearing a missing-index costume.

### The middle ground — bitmap scans soften the cliff

This is also a continuation of the same cost model. So far the note has described two
extremes:

```
few matching rows   → Index Scan
many matching rows  → Seq Scan
```

But the crossover is not a hard wall. There is a middle case where the index is useful,
but fetching rows one by one would create too many random jumps. For that case the
planner can use a **Bitmap Heap Scan**.

A bitmap heap scan has two phases. First, walk the index and collect every matching TID.
Second, group those TIDs by heap page and read the heap pages in physical page order.
That turns "jump to page 1842, then page 14, then page 3301" into "read page 14, then
page 1842, then page 3301." It is still not as cheap as a tiny index scan, but it avoids
the worst version of random row-by-row fetching.

So read the three plans as a spectrum:

| Plan | What it means |
|---|---|
| `Index Scan` | Few matches. Random heap fetches are fine because there are not many. |
| `Bitmap Heap Scan` | Medium matches. Use the index, but batch heap reads by page. |
| `Seq Scan` | Many matches. Streaming the table once is cheaper than using the index. |

### What this means for design

| Rule | Why |
|---|---|
| Never put a **lone index on a low-cardinality column** | It will be refused for common values — pure write tax. |
| A low-cardinality column **earns its place** only as the *leading column of a composite index* or behind a *partial-index predicate* | §4 and §7. |
| **Keep statistics fresh** (`ANALYZE` after bulk loads) | A "missing index" is often a stale-stats incident. |
| **Verify with `EXPLAIN`** — never assume an index is used | Estimated-vs-actual rows is the truth signal. |

That first finding — `status` alone is useless, but `status` *combined with* another
column is powerful — is not a footnote. It is the doorway to the highest-leverage
decision in all of index design: when an index spans several columns, **which column
goes first?** Get the order wrong and the planner refuses the index for half your
queries. That ordering has a rule. It is the next beat.

---

## 4. Composite Indexes — One Ordered B+ Tree, Sorted Like a Phone Book

A composite (multi-column) index on `(a, b, c)` is not three indexes, and it is not "an
index that knows about three columns." It is **one ordered B+ tree whose key is the tuple
`(a, b, c)`, sorted lexicographically** — compare `a` first; break ties with `b`; break
remaining ties with `c`. One sort order, fixed at `CREATE` time.

### The phone book

A printed phone book is a composite index on `(last_name, first_name)`. Entries are
sorted by last name, and within each last name, by first name.

- **"Find Smith"** — flip to *S*, every Smith is contiguous. Fast.
- **"Find Smith, John"** — flip to Smith, scan to John. Fast.
- **"Find everyone named John"** — *useless*. Johns are scattered across every page of the
  book, one per family. You would read the whole thing.

That third case is the entire lesson. The phone book's order is worthless to a query that
doesn't pin down the *first* column.

### What the index physically looks like

`CREATE INDEX idx ON orders (customer_id, status, created_at)` stores entries in this
order:

```
(42,  cancelled, 2026-01-03)  →  TID
(42,  open,      2026-02-11)  →  TID
(42,  paid,      2026-01-20)  →  TID
(42,  paid,      2026-03-02)  →  TID
(43,  open,      2026-01-09)  →  TID
(43,  shipped,   2026-02-28)  →  TID
(44,  ...                  )
```

The B+ tree representation is just that sorted list broken into page-sized nodes. For a
composite index, the key in both internal routing pages and leaf entries is the tuple
`(customer_id, status, created_at)`, compared left to right. A real engine may compress or
abbreviate separator keys inside internal pages, but logically it is still routing by the
composite tuple, not by `customer_id` alone.

![A composite B+ tree index routes by tuple separators and stores tuple-to-row-locator leaf entries](assets/index-design/composite-key-bplus-tree-routing.svg)

Sorted by `customer_id`, then `status` within a customer, then `created_at` within a
status. To *seek*, the engine jumps to a point in this ordering and reads a contiguous
run. A seek only works if the rows you want form a contiguous run — and they only do when
your predicate fixes a **left-anchored prefix** of the columns.

### The leftmost-prefix rule

> A composite index on `(a, b, c)` can seek using `(a)`, or `(a, b)`, or `(a, b, c)` —
> any prefix starting from the left. It **cannot** seek using `(b)`, `(c)`, `(b, c)`, or
> anything that skips the leading column.

Applied to `idx ON orders (customer_id, status, created_at)`:

| Query predicate | Index usable? | Why |
|---|---|---|
| `customer_id = 42` | ✓ seek | prefix `(a)` — one contiguous run |
| `customer_id = 42 AND status = 'paid'` | ✓ seek | prefix `(a, b)` |
| `customer_id = 42 AND status = 'paid' AND created_at > ?` | ✓ seek + range | full key `(a, b, c)` |
| `status = 'paid'` | ✗ ignored | skips `customer_id` — paids scattered across every customer |
| `created_at > ?` | ✗ ignored | skips two leading columns |
| `customer_id = 42 AND created_at > ?` | ◑ partial | seeks `customer_id`, then **filters** `created_at` — `status` is a gap between them, so `created_at` is not contiguous |

The ◑ "gap" case is worth naming: with a column skipped in the *middle*, the engine
narrows to `customer_id = 42` and then scans every one of that customer's entries
filtering `created_at` in CPU. Some engines have a *skip-scan* optimization that papers
over a low-cardinality gap — but designing an index that *relies* on skip-scan is a
fragile bet. Treat the prefix rule as strict.

### The design payoff — and the design trap

The payoff: **one well-ordered composite index quietly serves every prefix of itself.**
`idx (customer_id, status, created_at)` answers three distinct access patterns —

- all of a customer's orders,
- a customer's orders in one status,
- a customer's orders in one status since a date —

with **one index and one write tax.** A good composite index is several indexes in one,
which is exactly how you keep the write-amplification budget from §2 under control.

The trap: that payoff exists *only if the column order matches how your queries filter.*
The leading column must be one your queries **always** pin down with equality. Lead with
the wrong column and the index collapses into the "find everyone named John" case — the
planner refuses it, and you are back to §3's pure-cost-zero-benefit waste.

So the question sharpens from "which columns" to "which column order," and there is one
more distinction needed before it can be answered: a column queried with a **range**
(`>`, `<`, `BETWEEN`) behaves nothing like a column queried with **equality**. A range
consumes the index's ordering — every column placed *after* a range column stops being
usable for seeking or for sorting. That single distinction turns the leftmost-prefix rule
into an actionable ordering recipe. It is the next beat.

---

## 5. The ESR Rule — Equality, Sort, Range

The leftmost-prefix rule says column *order* decides whether an index is usable. The ESR
rule says what that order should be.

> **ESR** — order a composite index's columns as **E**quality predicates first, then the
> **S**ort (`ORDER BY`) column, then **R**ange predicates last.

Walk it left to right and each slot earns its place:

**E — Equality first.** An equality predicate (`col = ?`) pins the index to exactly one
value of that column — one contiguous run. Stack every equality column at the front and
each one narrows the run further *while leaving the columns behind it perfectly sorted
inside that run.* Equality columns are free prefixes. They all go first.

**S — Sort column next.** Once the equality columns have pinned a contiguous run, the very
next index column is physically sorted within it. If that column is your `ORDER BY`, the
rows emerge already ordered — the engine reads them in index order, the `ORDER BY` costs
**nothing**, and a `LIMIT` can stop the scan early after N rows.

**R — Range last.** A range predicate (`>`, `<`, `BETWEEN`, `LIKE 'prefix%'`) matches a
*span* of values, not a point. The index range-scans that span efficiently — but only as
the *final* act. Any column placed after a range column is re-sorted inside every value
of the span, so it is no longer usable for seeking or for ordering. The range must be the
last column.

### Worked once — right order vs wrong order

```sql
SELECT * FROM orders
WHERE  status = 'open'              -- Equality
  AND  created_at > '2026-01-01'    -- Range
ORDER BY priority                   -- Sort
LIMIT 20;
```

Three columns, three roles: `status` (E), `priority` (S), `created_at` (R). ESR dictates
the order directly: **`(status, priority, created_at)`**.

**Right — `INDEX(status, priority, created_at)`:**

```
seek to status = 'open'                         ← Equality: one contiguous run
read that run in priority order                 ← Sort column: already ordered, free
  within each priority, range-scan created_at > '2026-01-01'   ← Range: last, efficient
stop after 20 matching rows                     ← LIMIT honored early
```

`EXPLAIN`: a single `Index Scan`, **no `Sort` node**, `LIMIT` stops the scan after ~20
index entries.

**Wrong — `INDEX(status, created_at, priority)`:**

```
seek to status = 'open'                         ← OK
range-scan created_at > '2026-01-01'            ← Range in the MIDDLE
  inside that span, priority restarts its order within every created_at value
  → rows do NOT emerge in priority order
collect EVERY matching row, then sort them all by priority, then take 20
```

`EXPLAIN`: `Index Scan` **plus a `Sort` node** stacked above it. The `LIMIT` cannot stop
early — the whole result set must be materialized before the sort runs.

```
RIGHT  INDEX(status, priority, created_at)
   Limit → Index Scan                      ~0.5 ms   · ~20 index entries touched

WRONG  INDEX(status, created_at, priority)
   Limit → Sort → Index Scan               ~250 ms   · ~2M rows materialized, then sorted
```

Same three columns. One swapped pair. A `Sort` node appears, the `LIMIT` stops helping,
and the query is ~500× slower. That is the entire weight of the ESR rule.

### Two caveats to say out loud

1. **Order among equality columns barely matters for correctness.** `(a, b)` and `(b, a)`
   both seek fine when both are equality. Use the freedom to maximize *prefix reuse* by
   other queries (§4's payoff), or put the more selective one first as a minor tie-break.
   The real lever is *which* columns are equality at all.
2. **You only get one efficient range column.** A query with two ranges
   (`created_at > ? AND total > ?`) can index-scan exactly one; the other becomes a
   residual filter on the fetched rows. Give the index the more selective range and let
   the rest filter.

ESR turns "which column order?" into a deterministic recipe. But notice the worked query
was `SELECT *` — once the index has located the 20 rows, the engine still has to go fetch
each *full row*. Where it fetches from, and how much that fetch costs, depends on
something we have not pinned down yet: how the **table itself** is physically organized.
That is the next beat.

---

## 6. Clustered vs Non-Clustered — How the Table Itself Is Organized

ESR found the rows. Now the engine fetches them — and what that fetch costs is decided one
layer down, by whether the table is a **heap** or a **clustered index**. Two databases,
two answers, and the difference quietly reaches all the way back up to your primary-key
choice.

First, remove one false contrast: **both layouts can have an ordered B+ tree on the
primary key.** The difference is not "heap has no PK index." A PostgreSQL `PRIMARY KEY`
normally creates a unique `btree` index too, using the engine's ordered index structure.

The difference is what the primary-key B+ tree leaf contains:

```text
Heap engine:       primary_key -> TID(page, slot)   then fetch full row from heap
Clustered engine:  primary_key -> full row          the leaf page already is the row
```

So the visual distinction is not the existence of a B+ tree. It is whether the B+ tree is
a side structure pointing into the table, or whether the B+ tree is the table.

### The heap — the table is an unordered pile (PostgreSQL, Oracle)

Rows land wherever there is free space; the table has no order. Every index — primary or
secondary — is a *separate* structure whose entries point directly at a row by its
**TID** `(page, slot)`. (Page and heap internals: `database-storage-engines.md` §3–§4.)

```
HEAP TABLE
  idx_customer:  customer_id → TID(page 1842, slot 17)   ── one direct hop ──┐
                                                                            ▼
  heap:  [page 0] [page 1] … [page 1842 → the row] …      rows in no order
```

Every index lookup is the same shape: `descend index B+ tree + one direct heap fetch`. The
PK index and a secondary index are structurally similar: both are side structures, and
both store TIDs in their leaf entries. The PK index differs logically because it enforces
uniqueness, but physically it is still not the table. PostgreSQL does have a `CLUSTER`
command, but it is a one-time rewrite, not a continuously maintained clustered-index
table layout like InnoDB.

### The clustered index — the table *is* a B+ tree (InnoDB, SQL Server)

There is no separate heap. The table physically **is** a B+ tree keyed on the primary key,
and the full rows live in its leaf pages, in PK order. The PK index and the table are the
same object. Two consequences fall straight out — and they are the whole reason this
distinction earns a section:

**1. Range scans on the PK are free.** Rows are stored in PK order, so
`WHERE id BETWEEN 1000 AND 2000` or `ORDER BY id` is a sequential leaf walk — no random
fetches, no sort step.

**2. A secondary index cannot point at a row — it points at the PK.** Rows have no stable
address (a page split relocates them), so a secondary entry stores
`secondary_key → primary_key_value`. Using a secondary index is therefore **two B+ tree
descents**:

```
SELECT * FROM orders WHERE customer_id = 42;          -- InnoDB

1. descend secondary B+ tree idx_customer  → PK values [88, 401, 9912, …]
2. for each PK, descend the clustered PK B+ tree → the full row
   (the "bookmark lookup" / "back to the clustered index")
```

A non-covering secondary lookup costs roughly **2× a heap fetch**.

That physical difference is why the same phrase, *primary key index*, can mean two
different things depending on the engine.

![On heap engines the PK index points to heap rows; on clustered engines the PK B+ tree is the table](assets/index-design/heap-vs-clustered-primary-key.svg)

### Side by side

| | Heap (PostgreSQL) | Clustered (InnoDB) |
|---|---|---|
| Table storage | unordered pages | B+ tree in PK order; rows in the leaves |
| PK index | separate B+ tree → TID | *is* the table |
| Secondary index entry points to | TID (direct address) | PK value (indirect) |
| Secondary lookup cost | index + 1 heap fetch | secondary B+ tree + PK B+ tree (2 descents) |
| `ORDER BY pk` / PK range scan | random-ish | sequential, free |
| Row physical address | stable TID | unstable — moves on split |

### Why this dictates your primary key

A clustered table makes the PK choice load-bearing in two ways a heap never does:

**The PK must be sequential, or inserts fragment the whole table.** A new row must be
placed *in PK order* inside the clustered B+ tree. A sequential PK (auto-increment, ULID,
Snowflake, UUIDv7) always appends to the right-most leaf — cheap, dense, cache-friendly. A
**random PK (UUIDv4)** drops into a random leaf every insert → constant page splits,
half-empty pages, the buffer pool thrashing on leaves it cannot keep hot. On a clustered
engine a random UUID PK can cut insert throughput by an order of magnitude and bloat the
table ~2×. It is the "write wall" of `database-storage-engines.md` §10 — applied to the
*table itself*, not just an index.

**The PK must be narrow, because it is copied into every secondary index.** Every
secondary entry carries the full PK as its locator. A `BIGINT` PK costs 8 bytes per
secondary entry; a `CHAR(36)` UUID costs 36+. Five secondary indexes × 50 M rows turns
that per-entry difference into gigabytes of pure overhead.

> **Rule.** On a clustered-index engine (InnoDB, SQL Server), the primary key must be
> **sequential** (inserts append) and **narrow** (secondary indexes stay small).
> Sequential ULID / Snowflake / `BIGINT` — yes. Random UUIDv4 and wide composites — no,
> unless you also keep a sequential surrogate key. On a heap engine (PostgreSQL) the
> pressure is far lower: the heap absorbs random inserts and indexes store fixed-size
> TIDs regardless of PK width — though a random PK still hurts *index* locality.

This is the storage-layer "why" behind §6 of the key-design note, where ULID/Snowflake
were called the modern default. Naming the clustered-index mechanism is the staff move —
it shows the ID choice was reasoned from physics, not copied.

### Bridge

Both layouts share the cost the §5 cliffhanger named: after the index seek, a fetch — one
hop on a heap, two on a clustered table. The fastest version of that fetch is the one that
never happens. If the index already carries every column the query asked for, the engine
answers from the index alone and the table is never touched at all. That deliberate move —
the covering index — is the next beat.

---

## 7. Covering Indexes — Delete the Fetch Entirely

A **covering index** for a query is an index that already contains *every column the query
references* — so the engine answers the whole query from the index and never touches the
table. The plan node is an **Index Only Scan**: no heap fetch on PostgreSQL, no bookmark
lookup on InnoDB. The last mile of §6 simply vanishes.

"References" means all of it — the `SELECT` list, the `WHERE`, the `ORDER BY`. Miss one
column and the engine is back to fetching the full row.

### Key columns vs payload columns

A covering index has two kinds of columns, and conflating them is a common mistake:

- **Key columns** are part of the sorted B+ tree key. They drive seeking and ordering, they
  obey ESR (§5), and they sit in *every* level of the tree — internal nodes included.
- **Payload / `INCLUDE` columns** ride along *only in the leaf pages*. They are not
  sorted, cannot be seeked or ordered on — they exist solely to be *returned*. PostgreSQL
  and SQL Server spell this `INCLUDE`:

```sql
CREATE INDEX idx_orders_cover
  ON orders (customer_id, status)      -- key columns: seek + ESR
  INCLUDE (total_cents, created_at);   -- payload: returned only, not seekable
```

The leaf entry still has a row locator. On a heap engine it is roughly:

```text
(customer_id, status) -> INCLUDE(total_cents, created_at) -> TID(page, slot)
```

The difference is that the executor no longer needs to follow the TID just to get
`total_cents` or `created_at`. Those values are already copied into the index leaf.

![Covering index leaf entries store key columns, INCLUDE payload columns, and a locator](assets/index-design/covering-index-include-leaf.svg)

Why the split matters: `INCLUDE` columns do **not** bloat the internal nodes of the tree,
so fanout stays high and the tree stays short. Stuffing those same columns into the *key*
would widen every internal page, drop the fanout, and add tree levels — for columns you
never seek on. **Key columns for what you search and sort by; `INCLUDE` for what you only
return.** Engines without `INCLUDE` (MySQL/InnoDB) can only cover by adding columns to the
key itself — a real limitation worth naming.

### Worked — the §5 query, made covering

`SELECT *` can never be covered cheaply. Tighten it to the columns actually rendered:

```sql
SELECT customer_id, status, total_cents
FROM orders
WHERE customer_id = 42 AND status = 'open';
```

```
INDEX(customer_id, status)
   → Index Scan + N heap fetches        ~0.3 ms warm · ~3 ms cold

INDEX(customer_id, status) INCLUDE (total_cents)
   → Index Only Scan · Heap Fetches: 0  ~0.05 ms · cold-cache penalty GONE
```

The win is largest on the cold path: a non-covering scan pays one random heap (or
PK B+ tree) fetch *per row returned*; the covering scan pays none. For a query returning
hundreds of rows that is hundreds of random I/Os versus zero.

### The trade — you are widening a second table

Covering is §2's write tax, larger. Every payload column is copied into every leaf entry:

- **Disk** — the index grows by the payload width × row count.
- **Writes** — an `UPDATE` to *any* payload column now changes bytes copied into the
  index leaf. Without the covering index, updating `total_cents` might be a heap-only
  change; with `INCLUDE (total_cents)`, the index must be maintained too. The column still
  does not make a row *findable*, but it now makes the index entry *stale* when it changes.
- **Diminishing returns** — an index that includes half the table's columns is approaching
  a second copy of the table. At that point reach for a materialized view or a read
  replica instead.

This is not about the slot offset changing inside the heap page. A tuple can move within
the same page and keep the same `(page, slot)` locator because the slot array updates its
internal offset. The write tax comes from copying a user column into the index leaf: if
that copied value changes, the index's copy must change too. PostgreSQL's HOT optimization
can avoid index maintenance only when no indexed column changes, and `INCLUDE` columns
count as indexed for that purpose. See `database-storage-engines.md` §3 for the slot/TID
version of this.

Rule of thumb: cover a **hot, narrow, read-dominated** query — a handful of small columns,
read far more than written. Do not reflexively `INCLUDE` everything "to be safe"; that is
the over-indexing anti-pattern of §10 in a performance costume.

### The PostgreSQL caveat — index-only is not always index-only

This is a **concurrency/visibility** issue, not a table-layout issue. Heap-vs-clustered
decides where the row physically lives. MVCC decides which *version* of that row a given
transaction can see. They are independent choices. PostgreSQL happens to make both (heap
layout *and* MVCC visibility), and that combination is what creates the wrinkle below.

Short version: a covering index can carry the **returned column values** in its leaf
entries, but it does not carry the **full transaction-visibility state** for every row
version that concurrent transactions might need. The "is this version visible to my
transaction?" decision lives in the heap tuple header (`xmin`/`xmax` in PostgreSQL),
not in ordinary B+ tree index entries.

So even with a perfectly covering index, PostgreSQL must still confirm visibility before
trusting the leaf's payload. It uses a shortcut called the **visibility map**: one bit per
heap page meaning "every tuple on this page is visible to every transaction." All-visible
page → heap skipped, true index-only scan. Not all-visible because of a recent write →
the engine falls back to a heap visibility check for that row.

The consequence: an index-only scan's benefit **depends on `VACUUM`**. On a write-heavy or
rarely-vacuumed table the visibility map goes stale, `EXPLAIN ANALYZE` shows
`Heap Fetches:` climbing, and the optimization silently erodes. "My index-only scan got
slow" is, nine times in ten, "autovacuum is behind." Other engines (InnoDB, SQL Server)
encode visibility differently; do not mechanically transfer this rule.

For the full picture (the three layers of concurrency control, how InnoDB's undo-log model
differs from PG's in-heap versioning, why LSMs get visibility almost for free, and how
latches and 2PL sit underneath all of it), see the
[concurrency control deep dive](./concurrency-control.md). The short framing for
index-design purposes: *indexes find candidate tuple versions; tuple headers decide whether
a transaction can see that version.*

### Bridge

Covering, ESR, selectivity, clustered-vs-heap — all of it has assumed one index type: the
default ordered `btree` access method, physically a B+ tree family in most row stores. It
is the right default and it serves point lookups, ranges, sorts, and prefixes. But it is
not the only structure, and several query shapes — exact match at
massive scale, "does this array contain X," full-text, geometry, append-only time-series —
are served far better by a different index type entirely. Surveying that toolbox, and
matching each tool to a query shape, is the next beat.

---

## 8. The Index-Type Matrix: B-Tree Is the Default Name, Not the Only Shape

In this matrix, **B-tree** means the database's default ordered index access method. In
most row-store engines, the physical structure you should picture is still a **B+ tree**:
internal pages route, leaf pages hold entries, and linked leaves make range scans cheap.
The SQL name stayed "B-tree" because engine documentation uses it that way.

That ordered index is the default because most OLTP predicates are scalar and ordered:
`=`, `<`, `>`, `BETWEEN`, `ORDER BY`, and left-anchored prefixes. If your query is
"find rows where this column falls in this ordered interval," start with the ordered
B-tree/B+ tree family.

The trap is treating every predicate as if it were an ordered scalar predicate. Many
queries are not asking "where does this value sit in sorted order?" They are asking
different questions:

```text
Does this row contain an element?
Does this row overlap a range or shape?
Can I ignore 99.9% of rows before indexing?
Can I summarize a block instead of indexing every row?
Can I combine many weak filters cheaply?
Can I search human text or nearby locations?
```

Each question wants a different physical shape. This section is a map from query shape to
index shape.

![Index type decision tree by query shape](assets/index-design/07-index-type-decision-tree.svg)

### Beat 1: B-Tree / B+ Tree, The Ordered Default

The default ordered index is the right answer when the predicate has an order the tree can
exploit.

```sql
SELECT *
FROM orders
WHERE customer_id = 42
  AND created_at >= '2026-01-01'
ORDER BY created_at
LIMIT 50;
```

The index is unsurprising:

```sql
CREATE INDEX idx_orders_customer_created
  ON orders (customer_id, created_at);
```

It works because all matching entries form one contiguous run: first pin
`customer_id = 42`, then walk the `created_at` range in sorted order. That same shape also
serves equality lookup, range scan, prefix scan, and sort avoidance. This is why the
ordered B-tree/B+ tree family stays the default even when a hash table sounds more direct.

**Hash index.** A persistent hash index is useful only for equality:

```sql
WHERE session_token = ?
```

It cannot do `ORDER BY`, range scans, prefix scans, or "next 50 after this cursor." On
disk, an ordered B+ tree lookup is already only a few page reads and buys those ordered operations
for free. Hashing earns its keep in memory: Redis dictionaries, language maps, hash joins,
dedupe sets. As a table index, it is a narrow tool. In interviews, "hash for equality"
sounds clever until the next question is "now paginate it."

The first real alternatives are not different tree families. They are ordered-index variants with a
different membership rule or a different key expression.

### Beat 2: Partial Index, Index Only The Rows You Would Actually Ask For

Earlier, `status = 'shipped'` was a bad lone index because it matched too many rows. But
what if one status is rare and operationally important?

```sql
SELECT *
FROM jobs
WHERE status = 'pending'
ORDER BY run_at
LIMIT 1;
```

If `pending` is 0.1% of the table, a full index on `(status, run_at)` still carries index
entries for the 99.9% of rows that are `done`, `failed`, or `cancelled`. A partial index
keeps only the slice that matters:

```sql
CREATE INDEX idx_jobs_pending_run_at
  ON jobs (run_at)
  WHERE status = 'pending';
```

Now the index is tiny, hot in cache, and cheap to maintain for rows outside the predicate.
Rows that are not pending do not enter the index at all.

![Partial and expression indexes as ordered-index variants](assets/index-design/08-partial-expression-index.svg)

The hard rule: the query predicate must imply the index predicate. The planner can use
`idx_jobs_pending_run_at` for `WHERE status = 'pending'`, but not for a generic
`WHERE status IN ('pending', 'failed')`. The index is a promise about a subset. The query
must stay inside that subset.

Common partial-index shapes:

| Access pattern | Partial index |
|---|---|
| Job queue: next runnable job | `ON jobs (run_at) WHERE status='pending'` |
| Soft delete: list live rows | `ON users (tenant_id, created_at) WHERE deleted_at IS NULL` |
| Rare incident state | `ON orders (created_at) WHERE status='cancelled'` |
| Sparse optional field | `ON profiles (phone) WHERE phone IS NOT NULL` |

The unspoken truth: a partial index is not "a faster index." It is a refusal to index rows
your hot query will never legally return.

### Beat 3: Expression Index, Index The Value Your Query Really Uses

This query looks indexed at first glance:

```sql
CREATE INDEX idx_users_email ON users (email);

SELECT *
FROM users
WHERE lower(email) = lower('Alice@Example.com');
```

But the ordered index is sorted by raw `email`, not by `lower(email)`. The function changes the
value before comparison, so the raw index cannot seek the same ordering. The predicate is
not sargable against `idx_users_email`.

Index the computed value:

```sql
CREATE INDEX idx_users_email_ci
  ON users (lower(email));

CREATE UNIQUE INDEX uq_users_email_ci
  ON users (lower(email));
```

Now the index key is the normalized email. The query has to use the same expression, or
an equivalent expression the planner can prove is the same.

Expression indexes are good when a transformation is part of the access pattern:

| Query | Index |
|---|---|
| Case-insensitive login | `ON users (lower(email))` |
| Day bucket | `ON events (date_trunc('day', created_at))` |
| Normalized phone | `ON contacts (normalize_phone(phone))` |
| JSON scalar projection | `ON users ((profile->>'country'))` |

The cost is write-time computation. Every insert or update touching the source columns
must recompute the expression and maintain the index. If the expression is expensive or
unstable, you have moved work from reads to writes.

### Beat 4: GIN, When One Row Contains Many Searchable Things

An ordered-index entry is usually one row, one key. That shape breaks when a single row contains a
set of searchable elements:

```sql
documents(id, title, tags text[], metadata jsonb)

SELECT *
FROM documents
WHERE tags @> ARRAY['urgent'];
```

Sorting the whole `tags` array is not enough. The question is not "where does this array
sort?" The question is "which rows contain the element `urgent`?"

A GIN index inverts the relationship:

```text
urgent -> [doc7, doc12, doc91]
db     -> [doc7, doc44]
```

```sql
CREATE INDEX idx_documents_tags
  ON documents USING GIN (tags);

CREATE INDEX idx_documents_metadata
  ON documents USING GIN (metadata);
```

![Specialized index shapes for GIN, BRIN, and bitmap indexes](assets/index-design/09-specialized-index-shapes.svg)

The win is obvious for containment. The cost is also obvious once you picture the write:
one row can create many index entries. A document with 40 tags or a JSON blob with 80
keys does not produce one small ordered-index entry. It produces postings for each searchable
element. GIN is read-heavy by nature.

Use GIN when the row contains many searchable members:

```text
array contains element
jsonb has key or contains shape
full-text term appears in document
```

Do not use GIN for simple scalar equality. If the question is `user_id = ?`, the default
ordered B-tree/B+ tree family is still the boring correct answer.

### Beat 5: GiST / SP-GiST, When The Predicate Is About Overlap Or Nearness

Some values do not have one total order that answers the query. Consider room booking:

```sql
SELECT *
FROM bookings
WHERE room_id = 7
  AND reserved_during && tstzrange($start, $end);
```

The operator `&&` means "overlaps." An ordered B+ tree can sort ranges by start time, but overlap is
not just start time. A booking that starts earlier can still overlap the requested window
if it ends later. You need an index that stores bounding information and prunes ranges
that cannot possibly match.

That is the role of GiST:

```sql
CREATE INDEX idx_bookings_time
  ON bookings USING GiST (reserved_during);
```

GiST is a framework for balanced search trees over richer predicates: geometric boxes,
ranges, nearest-neighbor distance, containment. SP-GiST is a related family for partitioned
spaces such as tries, quadtrees, and radix-like layouts.

PostgreSQL nuance: if you want one GiST index over both `room_id` equality and
`reserved_during` overlap, the scalar `room_id` part needs an operator class such as the
one provided by `btree_gist`:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE INDEX idx_bookings_room_time
  ON bookings USING GiST (room_id, reserved_during);
```

Without that, you usually combine a normal ordered index filter on `room_id` with a GiST index on
the range, or partition the table by room and use the range index inside each partition.
The important design idea is not the exact syntax. It is that overlap needs a structure
that can eliminate impossible ranges before rechecking candidates.

The word to remember is **lossy**. A GiST index can say "this page might contain rows that
overlap the query range." The executor often still rechecks the real row condition after
fetching candidates. That is not a flaw. It is the contract: prune aggressively, then
verify exactly.

Use GiST / SP-GiST when the operator is shaped like:

```text
overlaps
contains
is contained by
nearest to
intersects
```

If the operator is ordinary equality or ordering, this is the wrong tool.

### Beat 6: BRIN, When The Table Is Already Physically Sorted Enough

Imagine a billion-row append-only events table:

```sql
events(event_id, created_at, tenant_id, payload)
```

Rows arrive roughly in `created_at` order. A query asks for one hour:

```sql
SELECT *
FROM events
WHERE created_at >= '2026-05-01 10:00'
  AND created_at <  '2026-05-01 11:00';
```

An ordered index on `created_at` works, but it may be large because it stores one entry per row.
A BRIN index stores one summary per block range:

```text
blocks 0-127     min=10:00 max=10:03
blocks 128-255   min=10:03 max=10:07
blocks 256-383   min=10:07 max=10:10
```

```sql
CREATE INDEX idx_events_created_brin
  ON events USING BRIN (created_at);
```

The query compares the requested time window to those min/max summaries and skips block
ranges that cannot match. The index can be tiny because it indexes page ranges, not rows.

BRIN's entire bet is **physical correlation**. If new rows mostly append in created-time
order, BRIN is almost free. If a backfill inserts old events randomly across the heap, or
updates destroy correlation, each block range's min/max becomes wide and the pruning
collapses.

BRIN is not a "small ordered index." It is a table-of-contents for a heap whose physical order
already carries meaning.

### Beat 7: Bitmap Indexes, When Many Weak Predicates Become Strong Together

A single low-cardinality predicate is weak:

```sql
WHERE country = 'US'       -- maybe 40% of users
WHERE status = 'paid'      -- maybe 25%
WHERE device = 'ios'       -- maybe 35%
```

Each one alone might be too broad for a normal index scan. But together:

```sql
WHERE country = 'US'
  AND status = 'paid'
  AND device = 'ios'
```

the intersection might be small. Bitmap indexes represent each predicate value as a bitset
of matching row positions:

```text
country=US    11010110
status=paid   01110100
device=ios    01011101
AND result    01010100
```

That is why bitmap indexes are a warehouse tool. They turn many low-cardinality filters
into fast bit operations. They are poor fits for hot OLTP writes because every insert,
delete, and update has to maintain compressed bitmaps under concurrency.

PostgreSQL detail: PostgreSQL does not have persistent bitmap indexes in the Oracle
sense. It can build a bitmap during a plan, which is the `Bitmap Heap Scan` from §3:
collect matching TIDs, group them by heap page, then read the heap in page order. That is
not the same as a stored bitmap index, but the intuition rhymes.

### Beat 8: Inverted Search And Geospatial, When The Index Becomes A Projection

Two query families are large enough to leave the normal OLTP-index conversation.

Search:

```text
query: "red laptop"
```

The access pattern is not scalar equality. It is tokenize, normalize, find documents for
each term, intersect, score, rank, facet, highlight. The core structure is an inverted
index:

```text
red    -> [doc42, doc91, doc103]
laptop -> [doc42, doc88]
```

Geospatial:

```text
query: drivers within 2 km of this point
```

The access pattern is not "sort latitude" or "sort longitude." Neither column alone
preserves nearness in two dimensions. The design move is to partition space into cells
or tree regions, fetch nearby candidate regions, then run an exact distance check.

![Search and geospatial indexes leave the ordinary ordered-index model](assets/index-design/10-search-spatial-indexes.svg)

Treat both as projections, not as the source of truth. Your OLTP table owns the product
record or driver location event. The search index or geo index is a derived read model
kept current by writes, streams, or refresh jobs. That means you need a staleness budget
and a rebuild plan. "We add Elasticsearch" is not an index design; it is a second system.

### The Matrix After The Intuition

Once the beats are in your head, the table is useful again:

| Query shape | Index type | What it unlocks | Cost / caveat |
|---|---|---|---|
| `= K`, ranges, `ORDER BY`, prefix | **B-tree / ordered B+ tree** | one ordered structure for lookup, scan, and sort | default; still pays write tax |
| Pure equality only | **Hash** | direct equality lookup | no range, no sort, usually not worth it on disk |
| Small fixed subset | **Partial** | indexes only rows the query can return | query predicate must imply index predicate |
| Function-wrapped column | **Expression** | makes computed predicate seekable | query must match the expression |
| Array / JSONB / contains | **GIN** | element -> row postings | write-heavy; one row can create many entries |
| Range / geometry / nearest | **GiST / SP-GiST** | overlap, containment, nearest-neighbor candidates | often lossy; recheck required |
| Huge append-only correlated table | **BRIN** | block-range pruning with tiny index | collapses when physical correlation breaks |
| Many low-cardinality filters | **Bitmap** | fast bitwise `AND` / `OR` | read-mostly analytics, not hot OLTP |
| Human text search | **Inverted index** | term -> posting list + ranking | projection; eventual; needs rebuild path |
| Nearby in 2-D space | **Geospatial** | cell/tree candidates + exact distance | grid/tree choice is a separate design |

The staff-level move is to say why the ordered index stops fitting before naming the replacement.
Do not say "use GIN." Say: "The row contains many searchable elements, so I need
element-to-row postings; in Postgres that is GIN." Do not say "use BRIN." Say: "The table
is append-only and physically correlated with time, so block summaries prune most pages."
The index name is the last word, not the first.

### Bridge

Every index type above was described as if it lived on one machine. It does not. The
moment the table is sharded across nodes, the index must itself be partitioned — and you
must decide whether each shard indexes only its own rows (a *local* index) or whether the
index is partitioned independently of the data (a *global* index). That choice has sharp,
opposite tradeoffs, and it is the next beat.

---

## 9. Local vs Global Secondary Indexes — Indexing a Sharded Table

Shard the `orders` table by `hash(customer_id)` across 16 nodes. A query that carries the
partition key — `WHERE customer_id = 42` — hashes to one shard and is fast. A query that
does *not* — `WHERE status = 'open'` — has a problem: the rows it wants are spread across
all 16 shards. There are exactly two ways to index around that, and they are opposites.

### Local secondary index — co-located with the data

Each shard maintains an index over **only its own rows**. The index is partitioned the
same way the table is — by `customer_id`.

- **Query *with* the partition key** → one shard, its local index, single-partition. Fast.
- **Query *without* the partition key** → **scatter-gather**: the coordinator asks all 16
  shards, each scans its local index, the coordinator merges the results.
- **Write cost** — cheap. The index entry lands on the *same node*, in the *same
  partition*, atomically with the row.
- **Consistency** — strong. The local index is updated in lockstep with the row.

DynamoDB's **LSI** is exactly this: it shares the base table's partition key and only adds
an alternate sort key, so it physically lives in the same partition. Cassandra's built-in
secondary index is local too — and its scatter-gather reputation is precisely why.

### Global secondary index — partitioned by the indexed attribute

The index is partitioned by the **indexed attribute itself** — a distribution independent
of the base table. An index on `status` is sharded by `hash(status)`.

- **Query on the indexed attribute** → hash it → one shard → point lookup. No
  scatter-gather.
- **Write cost** — a **fan-out**. Every base-table write must also write the index, which
  lives on a *different node* (different partition key). Two partitions touched per write,
  across the network, and **not in one transaction**.
- **Consistency** — typically **eventual**. The index is updated asynchronously after the
  base write; there is a window where it disagrees with the table. DynamoDB's **GSI** is
  explicitly eventually consistent — you cannot do a strongly-consistent read on one.

This is §1's "an index is a second table" stated literally: a GSI *is* a separate table —
its own partition key, its own sort key, its own provisioned throughput, its own
replication lag.

### The tradeoff, side by side

| | Local secondary index (LSI) | Global secondary index (GSI) |
|---|---|---|
| Partitioned by | base table's partition key | the indexed attribute |
| Query carrying the partition key | single shard ✓ | — |
| Query on a non-key attribute | scatter-gather, all shards | single shard ✓ |
| Write cost | cheap — same node, atomic | fan-out — 2 partitions, cross-node |
| Consistency | strong, with the row | eventual, async update |
| It is... | a per-shard side structure | a genuinely separate table |

# The two costs you must name

**Scatter-gather tail amplification.** A scatter-gather query's latency is the latency of
the *slowest* shard it touched. With 16 shards you sample the tail of the latency
distribution 16 times per query; with 100 shards, almost every query catches a slow node.
It also multiplies cluster load — every shard works for every cross-cutting query — and one
dead shard makes the result incomplete. Scatter-gather is fine at low QPS and few shards;
it is deadly at high QPS and many shards.

**Global-index write fan-out and hot partitions.** Every base write becomes a base write
*plus* a cross-node index write. The GSI has its own throughput capacity and can throttle
independently — and a GSI that runs out of write capacity can back-pressure the base
table. Worse: the GSI's partition key is the *indexed attribute*, so all of key-design's
partition rules apply to it. A GSI on `status` (4 values, `'open'` ~40%) is a hot-partition
generator — the base table can be perfectly balanced while the index melts. **The indexed
attribute of a global index must be high-cardinality and low-skew, or you have built a hot
partition on purpose.** (See [Data Modeling and Key Design §7](data-modeling-and-key-design.md).)

### Design guidance

| Situation | Choose |
|---|---|
| Query always carries the entity's own partition key | Local index / an extra sort key is enough |
| Cross-cutting query on a non-key attribute, **high QPS** | Global index — and design *its* partition key as carefully as the base table's |
| Cross-cutting query that is **rare** (admin, batch, forensics) | No global index — accept scatter-gather, or run it off an analytics replica / projection |
| The indexed attribute is low-cardinality or skewed | Neither directly — bucket/salt it first, or it is a hot partition |

The same local-vs-global dichotomy appears under other names: Spanner's *interleaved* vs
*global* indexes, Citus's co-located vs reference structures, Cassandra's local secondary
index vs a hand-maintained query table. The vocabulary changes; the tradeoff — cheap
writes with scatter-gather reads, *or* cheap reads with a write fan-out — does not.

### Bridge

A global index is a second table. Which raises a question every prior beat has dodged:
when you decide to add an index to a table that already holds 10 TB of live data — local
or global, `btree` index or GSI — how is that index *built* at all, without taking the system
down while it backfills? Index creation and maintenance at scale is the next beat.

---

## 10. Index Lifecycle — Adding an Index Is a Migration

`CREATE INDEX` reads like a one-line command. On a 10 TB live table it is a migration with
a runbook. Treat it as one.

### Why a naive build locks the table

To build an index the engine must scan every row and assemble a structure consistent with
the table at one point in time. A plain `CREATE INDEX` does this while holding a lock that
**blocks writes** for the entire scan — minutes to hours on a large table. (In PostgreSQL
it is a `SHARE` lock: reads continue, writes queue.) On a live system that is an outage.

### What the build scan actually reads

When you create a secondary index at time `T`, the new B+ tree starts empty. It learns the
existing rows by scanning the base table and backfilling entries.

For a heap table, the scan walks heap pages and live slots:

```text
for each heap page:
  for each live slot:
    locator = TID(page_no, slot_no)
    tuple_bytes = read the tuple at that slot's byte offset
    row = decode tuple_bytes using the table schema
    key = row.customer_id
    insert into index: key -> locator
```

So the secondary index does not invent row locations. The scan is already standing on
`page_no` and `slot_no` as it reads the tuple. That is the locator it writes into the
index leaf.

For a clustered engine such as InnoDB, there is no separate heap TID to store. The scan
walks the clustered primary-key B+ tree, extracts the secondary key, and writes:

```text
customer_id -> primary_key
```

That is why a non-covering secondary lookup on a clustered engine often costs two B+
tree descents: first the secondary index, then the clustered primary-key tree that holds
the full row.

### The online build

Every serious engine offers a non-blocking path:

- **PostgreSQL** — `CREATE INDEX CONCURRENTLY`.
- **MySQL/InnoDB** — `ALGORITHM=INPLACE`, or `gh-ost` / `pt-online-schema-change` for the
  cases inplace cannot cover.

It does not block writes — and it is not free. A concurrent build does **more total work**
and runs **longer**: it makes two passes over the table (build from a snapshot, then a
second pass to catch everything written during the first), and between them it must
**wait for every transaction older than its snapshot to finish**. A single long-running
transaction stalls the whole build.

The sharp failure mode worth naming in an interview: if a concurrent build **fails or is
killed midway**, it leaves an **`INVALID` index** behind. That index is the worst of both
worlds — the engine still maintains it on every write, but the planner will not use it for
reads. You must detect it (`pg_index.indisvalid = false`), `DROP` it, and retry. A
concurrent build is not fire-and-forget; it needs a watch.

### Backfilling a global index or a cross-store projection

`CREATE INDEX CONCURRENTLY` builds a *local* `btree` index. A **global secondary index** (§9), a
**search projection** (Elasticsearch), or any cross-store derived index cannot be built by
one `CREATE` statement — it is populated by the same **dual-write + backfill** migration
the key-design note uses for online schema change ([§13](data-modeling-and-key-design.md)):

```
1. Create the new index / projection structure, empty.
2. DUAL-WRITE — every base-table write now also writes the index.
                The index is correct for all data from time T onward.
3. BACKFILL  — a throttled background job scans historical rows (before T)
                and populates the index. Must be idempotent, resumable,
                and rate-limited so it does not starve foreground traffic.
4. VALIDATE  — count base vs index; sample-compare rows; reconcile drift.
5. SWITCH    — point reads at the new index.
6. CLEAN UP  — retire the old read path.
```

The staff move is to **budget the backfill**: a 10 TB global index can take many hours and
real write capacity to populate. Plan it, throttle it, monitor its lag, and make it
resumable — a backfill that cannot resume after a mid-run failure restarts from zero.

### Maintenance — an index bloats

An index is not write-once. Deletes and non-HOT updates leave dead entries; B+ tree pages
fragment and drift below half-full (`database-storage-engines.md` §9 — real engines skip
merge-on-delete and rely on background reorg). Over months a hot index can grow well past
the size its live entry count justifies, and its scans slow as fanout-per-page drops.

- **Symptom** — the index is far larger than `rows × entry_width` predicts; scans that
  were fast get slower with no query change.
- **Fix** — `REINDEX CONCURRENTLY` (PostgreSQL 12+), `pg_repack`, or `OPTIMIZE TABLE`
  (MySQL). Each rebuilds the index dense. Schedule it; bloat does not fix itself.
- **Root cause, often** — autovacuum falling behind, which is the same culprit behind the
  §7 index-only-scan regression. Bloat is frequently a vacuum problem, not an index
  problem.

### Bridge

Now both halves of an index's life are on the table: how to *add* one safely, and how to
*keep* one healthy. The remaining skill is the inverse — recognizing the indexes that
should never have been added, and auditing a real schema to find them. Index
anti-patterns and the audit are the next beat.

---

## 11. Anti-Patterns & the Index Audit

Every index is a standing write tax (§2). An index that earns nothing is not neutral — it
is pure loss: write amplification, storage, buffer-pool pressure, planner time, all for
zero reads. A schema two years old almost always carries dead index weight. Finding and
removing it is as much a skill as creating indexes in the first place.

### The named smells

| Anti-pattern | What it is | Why it costs | How to find it |
|---|---|---|---|
| **Redundant index** | index on `(a)` while `(a, b)` already exists | leftmost-prefix (§4) means `(a, b)` already serves every `(a)` query — the `(a)` index is duplicate write cost | compare column lists; flag any index whose columns are a prefix of another's |
| **Unused index** | `idx_scan = 0` — no query has touched it | full write tax, zero benefit | `pg_stat_user_indexes` where `idx_scan = 0` |
| **Over-indexing a write-hot table** | 8 indexes on a table written ≫ read | each index is +1 write — 8 indexes = 9× write amplification (§2) | count indexes per table, cross-reference the read:write ratio |
| **Low-cardinality lone index** | single-column index on a boolean, `status`, `country` | planner refuses it for common values (§3) — write tax only | indexes on columns with low `n_distinct` |
| **Function-blocked index** | index on `email`, but queries always say `lower(email)` | non-sargable — the index can never be used (§3) | `idx_scan = 0` despite an obviously matching column → check the query text |
| **Speculative "just in case"** | index added for a query nobody runs | no access pattern — costs writes today for a maybe-query (key-design: *no pattern, no index*) | any index whose access pattern you cannot name out loud |

### The audit — a repeatable procedure

```sql
-- PostgreSQL: unused indexes, biggest first
SELECT relname  AS table,
       indexrelname AS index,
       idx_scan,
       pg_size_pretty(pg_relation_size(indexrelid)) AS size
FROM   pg_stat_user_indexes
WHERE  idx_scan = 0
ORDER  BY pg_relation_size(indexrelid) DESC;
```

Run that, plus a column-list comparison for redundant prefixes and an `n_distinct` check
(`pg_stats`) for low-cardinality indexes. That is the candidate list. (MySQL: the
`sys.schema_unused_indexes` and `sys.schema_redundant_indexes` views do the same job.)

### Before you drop — the safety checklist

A zero scan count is a *candidate*, not a verdict. Check each flagged index against:

- **Is it enforcing uniqueness or backing a constraint / foreign key?** Then it is doing a
  job that has nothing to do with scan count. **Never drop it.**
- **Were the statistics recently reset?** `idx_scan = 0` since a restart or a
  `pg_stat_reset()` means "no data," not "unused." Wait for a representative window.
- **Does it serve a rare but important query** — a monthly report, incident forensics? Keep
  it, or consciously accept the scan/scatter when it is gone.
- **Drop reversibly.** `DROP INDEX CONCURRENTLY` is non-blocking. Better still, where the
  engine supports it (MySQL 8 `INVISIBLE` indexes), make the index invisible to the
  planner first, watch for query regressions for a few days, *then* drop. On PostgreSQL,
  rehearse the drop on a replica or against production query logs.

The staff signal is small but real: treat index **removal** as a normal, planned,
reversible operation — not something that only ever happens by accident. An engineer who
audits is an engineer who understands the write tax is paid every day.

### Bridge

The full discipline is now on the page — cost model, the planner, ESR, clustered vs heap,
covering, the type matrix, distributed indexes, lifecycle, and the audit. The final beat
compresses all of it into an interview kit: a *will-this-index-be-used* checklist, a
decision tree, rapid drills, and the follow-up questions an interviewer fires back.

---

## 12. Interview Kit — Drills

The fastest way to make index design automatic is to drill it: query in, index out, one
line of reasoning. Cover the query, read the index, then check yourself. Every drill ties
back to a section above.

| # | Query / access pattern | Index | Why |
|---|---|---|---|
| 1 | `WHERE tenant_id=? AND status=? ORDER BY created_at` | `(tenant_id, status, created_at)` | ESR — two equality columns, then the sort column (§5) |
| 2 | `WHERE user_id=? AND created_at>? ORDER BY created_at DESC LIMIT 20` | `(user_id, created_at)` | equality then range; the range column *is* the sort, so `ORDER BY`+`LIMIT` are free (§5) |
| 3 | `WHERE status='open' AND created_at>? ORDER BY priority` | `(status, priority, created_at)` | E-S-R; **not** `(status, created_at, priority)` — a range before the sort forces a `Sort` node (§5) |
| 4 | `SELECT count(*) WHERE customer_id=? AND status='paid'` | `(customer_id, status)` | covering by construction — `count` needs no payload → Index Only Scan (§7) |
| 5 | List `(order_id, total)` for `WHERE customer_id=?` | `(customer_id) INCLUDE (order_id, total)` | payload columns delete the heap fetch (§7) |
| 6 | Job queue: `WHERE status='pending' ORDER BY run_at LIMIT 1`, pending ≈ 0.1% | `(run_at) WHERE status='pending'` | partial index — tiny, ignores the 99.9% done rows (§8) |
| 7 | Case-insensitive login: `WHERE lower(email)=?` | `UNIQUE (lower(email))` | expression index — makes it sargable *and* enforces CI uniqueness (§8) |
| 8 | `WHERE tags @> ARRAY['urgent']` | `GIN (tags)` | array containment — an ordered index cannot do this (§8) |
| 9 | 10⁹-row append-only `events`, query by time range | `BRIN (created_at)` | physical order correlates with time → kilobytes, near-free (§8) |
| 10 | Find orders by `status`, table sharded by `hash(customer_id)`, high QPS | global index, key `(status, bucket)` | local index = 16-way scatter-gather; GSI on bare `status` = hot partition — salt it (§9) |
| 11 | InnoDB, hot `WHERE customer_id=?` returning many columns | covering secondary index | a plain secondary lookup is two B+ tree descents; covering skips the PK B+ tree hop (§6, §7) |
| 12 | `WHERE status='shipped'` — matches 25% of the table | **no index** | the planner will seq-scan anyway; an index here is pure write tax (§3) |
| 13 | `ORDER BY created_at DESC LIMIT 50 OFFSET 100000` | `(created_at)` + **keyset pagination** | do not index your way out of `OFFSET`; switch to `WHERE created_at < ?` cursor ([key-design §8](data-modeling-and-key-design.md)) |
| 14 | `WHERE created_at>? AND total>?` (two ranges) | `(created_at)` *or* `(total)` — the more selective | only one range column is efficient; the other is a residual filter (§5) |
| 15 | `(a, b, c)` exists; teammate proposes adding `(a)` | reject it | redundant — leftmost-prefix means `(a,b,c)` already serves `WHERE a=?` (§4, §11) |
| 16 | "Restaurants within 2 km of a lat/lng" | geospatial index (geohash / S2 / quadtree) | linearize 2-D space so proximity becomes a range scan ([ride-matching §4](../buckets/ride-matching-hld.md)) |
| 17 | "Messages containing the word 'invoice'" | inverted index in a search engine | term → posting list; a projection, eventual, not the source of truth (§8) |

### Follow-ups an interviewer fires back

Practice answering each in two or three sentences.

1. **What does this index cost on writes?** `+1` physical write per index, per row mutation
   — quantify it: "five indexes means every insert is six writes."
2. **Why that column order?** ESR — equality columns first, the sort column next, the
   range column last.
3. **How do you *know* the planner will use it?** Selective enough (§3), the query hits a
   left-anchored prefix (§4), the predicate is sargable (no function wrapping the column),
   statistics are fresh — and you confirmed it with `EXPLAIN`.
4. **Which query goes cross-partition at scale?** Name it, name the scatter-gather cost,
   decide local index + scatter vs a global index (§9).
5. **This table is on InnoDB — what's your primary key, and why does it matter?**
   Sequential and narrow: it dictates clustered-table insert locality and the size of
   every secondary index (§6).
6. **How do you build this index on the existing 5 TB table without downtime?**
   `CREATE INDEX CONCURRENTLY` for a local index; dual-write + throttled backfill +
   validate + switch for a global index or projection (§10).
7. **When would you *not* add an index here?** Low selectivity, a write-hot table, or no
   real access pattern — the index would be pure write tax (§3, §11).
8. **It's a covering index — what happens when someone adds a column to the `SELECT`?**
   It stops covering; the Index Only Scan reverts to a heap fetch per row (§7).
9. **Your GSI is on a low-cardinality attribute — what breaks?** A hot partition on the
   index even though the base table is balanced — the indexed attribute needs its own
   high-cardinality key design (§9).
10. **How do you find dead indexes in a two-year-old schema?** `pg_stat_user_indexes`
    where `idx_scan = 0`, redundant-prefix detection, low-`n_distinct` lone indexes — then
    the safety checklist before dropping (§11).

---

**The one idea to leave with.** Index design is Layer 2 (§1): not "what query do I have"
and not "how does a B+ tree split a page," but the reasoning in between. An index is a
second table you maintain forever — a standing write tax — and it is worth paying only
when a selective, correctly-ordered, planner-usable index serves a read pattern that
dominates writes to the table. Memorize ESR and the cost model; derive the rest. The
interviewer is not testing whether you know `CREATE INDEX` — they are testing whether you
can look at an access pattern and a table and reason, out loud, to the one index that
earns its keep.
