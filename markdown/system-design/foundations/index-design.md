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
│  "How does a B+-tree split a page? How does an LSM merge files?"   │
│  → database-storage-engines.md (§6–§17) · ../lsm-trees.md          │
└────────────────────────────────────────────────────────────────────┘
```

**Layer 1 is a product question.** Before any index exists you must have written the
access pattern as a sentence: *given X, return Y, ordered by Z, latency L, QPS class Q.*
No pattern, no index. That work is done in the key-design note and this note assumes it.

**Layer 3 is a data-structure question.** *Why* an index makes a lookup `O(log n)` instead
of `O(n)`, why range scans are cheap, why random inserts hurt — that is B+-tree fanout,
page splits, LSM compaction, bloom filters. Those mechanics are the "sub-algorithms"
under an index, and they already have deep notes:

| Sub-algorithm | Note |
|---|---|
| B+-tree: search, page split, fanout, height | `database-storage-engines.md` §6–§9 |
| Heap file & slotted page | `database-storage-engines.md` §3–§4 |
| Clustered vs non-clustered on disk | `database-storage-engines.md` §25, §27 |
| Index-only scan internals | `database-storage-engines.md` §19 |
| LSM / SSTable / bloom filter / compaction | `../lsm-trees.md`, `database-storage-engines.md` §13–§17 |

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

## 2. A Worked Trade — One Index, Counted Both Ways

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

One access pattern: **"list a customer's orders."** A typical customer has ~120 orders.

```sql
SELECT * FROM orders WHERE customer_id = 42;
```

### The benefit side — what the index buys

With no index on `customer_id`, the only access path is a full scan:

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

Now add the index and re-run the identical query:

```sql
CREATE INDEX idx_orders_customer ON orders (customer_id);
```

```
EXPLAIN ANALYZE  SELECT * FROM orders WHERE customer_id = 42;

Index Scan using idx_orders_customer on orders
  Index Cond: customer_id = 42
  rows=120        actual time ≈ 0.4 ms
```

The B-tree on `customer_id` is ~4 levels deep; its top two levels are always cached, so
the descent to the leaf costs ~1–2 real page reads. The leaf hands back 120 TIDs, then
120 heap fetches gather the rows. **~800 ms → ~0.4 ms — roughly 2000×.** That is the
benefit, and it is enormous *for this one query shape*.

### The cost side — the bill the index quietly runs up

Nothing on. The index is a real object with a real, permanent bill:

| Cost | Paid when | Magnitude here |
|---|---|---|
| **Disk** | always, while the index exists | 50 M entries × ~18 B + B-tree overhead ≈ **~1.5 GB** (~10% of the heap) |
| **Write amplification** | every `INSERT` / `DELETE`; every `UPDATE` of `customer_id` | **+1 B-tree write** per row op (find leaf, maybe split, emit WAL) |
| **Buffer-pool pressure** | continuously | index pages compete with heap pages for RAM |
| **Build time** | once, at `CREATE INDEX` | minutes on 50 M rows; on a 10 TB table, hours (see §9) |
| **Planner time** | every query compiled | tiny per index, but real once a table has 15 of them |

The write line is the one staff candidates name out loud. Before the index, one
`INSERT INTO orders` was one physical write (the heap tuple + its WAL). After the index,
it is **two**: the heap *and* the index leaf. This is the "second table" reframe made
literal — the index is a second sorted copy of `customer_id`, and the database keeps it
in lockstep on every write, forever, whether or not anyone runs the read.

The rule generalizes cleanly:

```
physical writes per row mutation  =  1 (heap)  +  (number of indexes the mutation touches)
```

Five indexes on `orders` and every order insert is six writes. That is your
write-amplification budget, and it is the single number that kills naive over-indexing.

### The real lesson — the trade is a ratio, not a verdict

"Is the index worth it?" has no answer until you state the **read:write ratio** of the
table.

- `orders` is read on every customer dashboard load and written once per purchase —
  call it **1000:1 reads to writes**. Spending one extra write to save a 2000× read is
  not a trade-off; it is free money. **Index it.**
- An append-only `audit_log`, written on every privileged action and read only during
  incident forensics — call it **1:10000**. Here each index is almost pure tax: it
  doubles a hot write path to accelerate a query that runs twice a quarter. **Don't index
  it speculatively** — scan it, or build the read path only when forensics actually needs
  it.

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
Index path  ≈  descend B-tree (~2 cached reads)  +  matchedRows × one random heap fetch
Seq scan    ≈  tablePages × one sequential read   (then filter every row in CPU)
```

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

Same index, opposite verdicts — chosen per value, because the planner reads the column's
**most-common-values list and histogram**, not just its distinct count. (That a rare
value *is* worth indexing while common values are not is exactly the motivation for a
*partial* index, which arrives in §7.)

### Statistics — the planner estimates, and estimates go stale

The planner never counts live. It trusts statistics — `n_distinct`, the MCV list, a
histogram — gathered by `ANALYZE` (autovacuum runs it for you). After a bulk load or a
large backfill, those stats are stale, the estimate is wrong, and the planner picks the
wrong path: a Seq Scan where the index would have won, or vice versa.

```
EXPLAIN ANALYZE  SELECT ...;
   ... (estimated rows=120)  (actual rows=2,300,000)   ← 19,000× off → stale stats
```

A large gap between **estimated** and **actual** rows in `EXPLAIN ANALYZE` is the
signature. The fix is `ANALYZE orders;`, not a new index. Half of all "why is this query
suddenly slow" incidents are stale statistics wearing a missing-index costume.

### The middle ground — bitmap scans soften the cliff

The crossover is not a hard wall. For *medium* selectivity the planner uses a **Bitmap
Heap Scan**: walk the index, collect every matching TID, sort them by physical page, then
read the heap in page order — turning a pile of random fetches into a near-sequential
sweep. Seeing `Bitmap Heap Scan` in a plan means "the index helped, but the planner
expected too many matches for a plain Index Scan." It extends the index's useful range
well past the naive 5% line.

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

## 4. Composite Indexes — One B-Tree, Sorted Like a Phone Book

A composite (multi-column) index on `(a, b, c)` is not three indexes, and it is not "an
index that knows about three columns." It is **one B-tree whose key is the tuple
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

Every index lookup is the same shape: `descend index B-tree + one direct heap fetch`. The
PK index and a secondary index are structurally identical — both are side structures,
both store TIDs. PostgreSQL has no "clustered" concept; all its indexes are secondary.

### The clustered index — the table *is* a B-tree (InnoDB, SQL Server)

There is no separate heap. The table physically **is** a B-tree keyed on the primary key,
and the full rows live in its leaf pages, in PK order. The PK index and the table are the
same object. Two consequences fall straight out — and they are the whole reason this
distinction earns a section:

**1. Range scans on the PK are free.** Rows are stored in PK order, so
`WHERE id BETWEEN 1000 AND 2000` or `ORDER BY id` is a sequential leaf walk — no random
fetches, no sort step.

**2. A secondary index cannot point at a row — it points at the PK.** Rows have no stable
address (a page split relocates them), so a secondary entry stores
`secondary_key → primary_key_value`. Using a secondary index is therefore **two B-tree
descents**:

```
SELECT * FROM orders WHERE customer_id = 42;          -- InnoDB

1. descend secondary B-tree idx_customer  → PK values [88, 401, 9912, …]
2. for each PK, descend the clustered PK B-tree → the full row
   (the "bookmark lookup" / "back to the clustered index")
```

A non-covering secondary lookup costs roughly **2× a heap fetch**.

### Side by side

| | Heap (PostgreSQL) | Clustered (InnoDB) |
|---|---|---|
| Table storage | unordered pages | B-tree in PK order; rows in the leaves |
| PK index | separate B-tree → TID | *is* the table |
| Secondary index entry points to | TID (direct address) | PK value (indirect) |
| Secondary lookup cost | index + 1 heap fetch | secondary B-tree + PK B-tree (2 descents) |
| `ORDER BY pk` / PK range scan | random-ish | sequential, free |
| Row physical address | stable TID | unstable — moves on split |

### Why this dictates your primary key

A clustered table makes the PK choice load-bearing in two ways a heap never does:

**The PK must be sequential, or inserts fragment the whole table.** A new row must be
placed *in PK order* inside the clustered B-tree. A sequential PK (auto-increment, ULID,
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

- **Key columns** are part of the sorted B-tree key. They drive seeking and ordering, they
  obey ESR (§5), and they sit in *every* level of the tree — internal nodes included.
- **Payload / `INCLUDE` columns** ride along *only in the leaf pages*. They are not
  sorted, cannot be seeked or ordered on — they exist solely to be *returned*. PostgreSQL
  and SQL Server spell this `INCLUDE`:

```sql
CREATE INDEX idx_orders_cover
  ON orders (customer_id, status)      -- key columns: seek + ESR
  INCLUDE (total_cents, created_at);   -- payload: returned only, not seekable
```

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
PK-B-tree) fetch *per row returned*; the covering scan pays none. For a query returning
hundreds of rows that is hundreds of random I/Os versus zero.

### The trade — you are widening a second table

Covering is §2's write tax, larger. Every payload column is copied into every leaf entry:

- **Disk** — the index grows by the payload width × row count.
- **Writes** — an `UPDATE` to *any* payload column now also rewrites the index leaf, even
  though that column never made a row *findable*. Covering a frequently-updated column
  quietly multiplies write cost.
- **Diminishing returns** — an index that includes half the table's columns is approaching
  a second copy of the table. At that point reach for a materialized view or a read
  replica instead.

Rule of thumb: cover a **hot, narrow, read-dominated** query — a handful of small columns,
read far more than written. Do not reflexively `INCLUDE` everything "to be safe"; that is
the over-indexing anti-pattern of §10 in a performance costume.

### The PostgreSQL caveat — index-only is not always index-only

An index does not carry row visibility — MVCC `xmin`/`xmax` live in the heap tuple
(`database-storage-engines.md` §21). So even with a perfectly covering index, PostgreSQL
must still confirm each row is visible to the current transaction. It does this cheaply
through the **visibility map**: one bit per heap page meaning "every tuple here is visible
to everyone." All-visible page → heap skipped, true index-only scan. Not all-visible (a
recent write) → the engine falls back to a heap visibility check for that row.

The consequence: an index-only scan's benefit **depends on `VACUUM`**. On a write-heavy or
rarely-vacuumed table the visibility map goes stale, `EXPLAIN ANALYZE` shows
`Heap Fetches:` climbing, and the optimization silently erodes. "My index-only scan got
slow" is, nine times in ten, "autovacuum is behind." InnoDB has no equivalent caveat — the
clustered index *is* the row, so a covering secondary index needs no visibility
round-trip.

### Bridge

Covering, ESR, selectivity, clustered-vs-heap — all of it has assumed one index type: the
ordered B-tree. It is the right default and it serves point lookups, ranges, sorts, and
prefixes. But it is not the only structure, and several query shapes — exact match at
massive scale, "does this array contain X," full-text, geometry, append-only time-series —
are served far better by a different index type entirely. Surveying that toolbox, and
matching each tool to a query shape, is the next beat.

---

## 8. The Index-Type Matrix — B-Tree Is the Default, Not the Only Choice

The ordered B-tree is the right default: it handles equality, ranges, sorts, and prefixes
in one structure. Reach for something else only when the *query shape* is one a B-tree
serves badly — or cannot serve at all. This is the lookup table for "and how would you
index that?"

| Query shape | Index type | What it unlocks | Cost / caveat |
|---|---|---|---|
| `= K`, ranges, `ORDER BY`, prefix | **B-tree** | the all-rounder | none — this is the default |
| Pure equality, no range/sort, massive point-lookup | **Hash** | O(1) lookup, smaller for huge keys | no range, no sort, no prefix |
| Predicate matches a small fixed subset of rows | **Partial** | a tiny index that ignores rows you'd never query | index predicate must cover the query predicate |
| Filter on a computed value (`lower(x)`, `date_trunc`) | **Expression** | makes the function-wrapped column sargable | query must use the *identical* expression |
| Array / JSONB / full-text "contains X" | **GIN** | element → row postings; `@>`, `?`, `@@` | heavy to build and update; read-heavy fit |
| Geometry, ranges, overlap, nearest-neighbor | **GiST** / SP-GiST | `&&`, `<->`, containment on 2D and ranges | lossy — needs a recheck step |
| Huge append-only table, physical order ≈ column order | **BRIN** | min/max summary per block range; KBs for 10⁹ rows | collapses if that order correlation breaks |
| Low-cardinality columns, ad-hoc `AND`/`OR` of many filters, read-mostly | **Bitmap** | combine many weak predicates with bitwise ops | poor for OLTP writes — a warehouse tool |
| "Documents containing word(s)", relevance ranking | **Inverted index** | term → posting list; the search-engine structure | a projection, not SoT; eventual |
| "Things near lat/lng", "within radius / box" | **Geospatial** (geohash / quadtree / S2 / H3) | linearize 2-D space so proximity → range scan | choice of grid vs tree is its own design |

A few rows need a sentence more than the table gives them.

**Hash — usually skip it on disk.** A disk B-tree already finds a key in ~2–3 cached page
reads, which is *effectively* O(1), and it also does ranges and sorts. A persistent hash
index wins only marginally, only for equality, and loses everything else. Hash indexing
earns its keep **in memory** — Redis, the build side of a hash join, language dictionaries
— not as a table index. If an interviewer asks "B-tree or hash for this column," the
answer is almost always B-tree, and saying *why* (range support is free, the lookup is
already near-constant) is the signal.

**Partial — the redemption of §3's rare value.** `WHERE status = 'cancelled'` was
unindexable as a full index because 'cancelled' is rare *and the other 99.5% would only
bloat the index*. A **partial index** indexes only the rows you care about:

```sql
CREATE INDEX idx_cancelled ON orders (created_at) WHERE status = 'cancelled';
-- also classics:  WHERE deleted_at IS NULL   (index only live rows)
--                 WHERE status = 'pending'   (a job-queue index that stays tiny)
```

It is small, and rows that don't match the predicate never touch it — so it is cheap to
*maintain* as well as to store. The constraint: the planner only uses it when the query's
`WHERE` provably implies the index's predicate.

**Expression — the redemption of the `lower(email)` sargability trap.** Index the computed
value the query actually filters on:

```sql
CREATE INDEX idx_email_ci ON users (lower(email));        -- makes lower(email)=? sargable
CREATE UNIQUE INDEX uq_email_ci ON users (lower(email));  -- + enforces case-insensitive uniqueness
```

The query must use the *exact* same expression for the planner to match it.

**BRIN — the staff favorite for time-series.** A Block Range INdex stores only the
min/max of each block range, so a BRIN on `created_at` of a billion-row append-only events
table is a few kilobytes — and it prunes whole block ranges for a time-range query. The
entire bet is **physical-order correlation**: rows must land on disk roughly in column
order. It is near-free on an append-only log and worthless the moment updates or a
random-order backfill decorrelate the table.

**Bitmap — the redemption of §3's low-cardinality column.** A column the planner refused
as a lone B-tree (`status`, `country`, a boolean) becomes genuinely useful as a *bitmap*
index in an analytics store, where many such weak predicates are combined with bitwise
`AND`/`OR`. It is an OLAP tool — bitmap maintenance locks badly under OLTP writes.
PostgreSQL has no *stored* bitmap index; it builds them on the fly (that is the
`Bitmap Heap Scan` of §3). Oracle and columnar warehouses keep them persisted.

**Inverted index and geospatial** are large enough to be their own foundation nodes — F12
(inverted index and trie) and F13 (geohash / quadtree / S2 / H3). Their intuition lives in
[Data Modeling and Key Design §9](data-modeling-and-key-design.md) (inverted index) and
[the ride-matching bucket §4](../buckets/ride-matching-hld.md) (geospatial index). Treat
this row of the matrix as a pointer: recognize the query shape, name the structure, and
defer the algorithm to those notes.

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

### The two costs you must name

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
or global, B-tree or GSI — how is that index *built* at all, without taking the system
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

`CREATE INDEX CONCURRENTLY` builds a *local* B-tree. A **global secondary index** (§9), a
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

An index is not write-once. Deletes and non-HOT updates leave dead entries; B-tree pages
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
| 8 | `WHERE tags @> ARRAY['urgent']` | `GIN (tags)` | array containment — a B-tree cannot do this (§8) |
| 9 | 10⁹-row append-only `events`, query by time range | `BRIN (created_at)` | physical order correlates with time → kilobytes, near-free (§8) |
| 10 | Find orders by `status`, table sharded by `hash(customer_id)`, high QPS | global index, key `(status, bucket)` | local index = 16-way scatter-gather; GSI on bare `status` = hot partition — salt it (§9) |
| 11 | InnoDB, hot `WHERE customer_id=?` returning many columns | covering secondary index | a plain secondary lookup is two B-tree descents; covering skips the PK-B-tree hop (§6, §7) |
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
and not "how does a B+-tree split a page," but the reasoning in between. An index is a
second table you maintain forever — a standing write tax — and it is worth paying only
when a selective, correctly-ordered, planner-usable index serves a read pattern that
dominates writes to the table. Memorize ESR and the cost model; derive the rest. The
interviewer is not testing whether you know `CREATE INDEX` — they are testing whether you
can look at an access pattern and a table and reason, out loud, to the one index that
earns its keep.

