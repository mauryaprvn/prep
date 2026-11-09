# Index Types

Everything in [Index Fundamentals](07-index-fundamentals.md) and [Composite and Covering Indexes](08-composite-and-covering-indexes.md) assumed one structure: the default ordered index, which engine documentation calls a B-tree and which is physically a B+ tree in most row stores. It is the right default, and it serves point lookups, ranges, sorts and left-anchored prefixes.

It is the right default because most OLTP predicates are scalar and ordered. Ask where a value sits in a sorted interval and the ordered tree answers directly.

The trap is treating every predicate as though it were an ordered scalar predicate, because several common questions are not:

```text
Does this row contain an element?
Does this row overlap a range or a shape?
Can I ignore 99.9% of rows before indexing anything?
Can I summarize a block of pages instead of indexing every row?
Can I combine many weak filters cheaply?
Can I search human text, or find what is near this point?
```

Each of those wants a different physical shape. This note maps the query shape to the index shape, and the order of the mapping matters more than the names: say why the ordered index stops fitting, and the replacement follows.

![A decision tree from query shape to index type](assets/index-types/07-index-type-decision-tree.svg)

## 1. The ordered default, and the hash index that rarely beats it

Start by being clear about when nothing else is needed.

```sql
SELECT *
FROM orders
WHERE customer_id = 42
  AND created_at >= '2026-01-01'
ORDER BY created_at
LIMIT 50;
```

```sql
CREATE INDEX idx_orders_customer_created ON orders (customer_id, created_at);
```

This works because every matching entry forms one contiguous run: pin `customer_id = 42`, then walk the `created_at` range in sorted order. The same structure serves equality lookup, range scan, prefix scan and sort avoidance, which is four jobs from one write tax.

A **hash index** sounds more direct for the equality case, and on disk it almost never is. It is useful only for equality, such as `WHERE session_token = ?`, and it cannot do `ORDER BY`, ranges, prefixes, or "the next 50 after this cursor". An ordered B+ tree lookup is already only a few page reads and it includes all of those operations at no extra cost. Hashing earns its keep in memory, in Redis dictionaries, language maps, hash joins and dedupe sets. As a table index it is a narrow tool, and "use a hash index for equality" sounds clever until the next question is how you paginate it.

The first real alternatives are not different tree families at all. They are ordered indexes with a different membership rule, or with a different key expression.

## 2. Partial indexes: refusing to index most of the table

`status = 'shipped'` was a bad index in the fundamentals note because it matched a quarter of the table. But some statuses are rare and operationally important:

```sql
SELECT * FROM jobs WHERE status = 'pending' ORDER BY run_at LIMIT 1;
```

If `pending` is 0.1% of the rows, a full index on `(status, run_at)` still carries entries for the 99.9% that are done, failed or cancelled. A **partial index** keeps only the slice that matters:

```sql
CREATE INDEX idx_jobs_pending_run_at
  ON jobs (run_at)
  WHERE status = 'pending';
```

The index is now tiny, stays hot in cache, and costs nothing to maintain for rows outside the predicate, because those rows never enter it. A row that finishes leaves the index entirely, which is also why a job-queue index stays small no matter how large the table grows.

![Partial and expression indexes as variants of the ordered index](assets/index-types/08-partial-expression-index.svg)

There is one hard rule. The query predicate must imply the index predicate. The planner can use `idx_jobs_pending_run_at` for `WHERE status = 'pending'` and not for `WHERE status IN ('pending', 'failed')`, because the index is a promise about a subset and the query has stepped outside it.

| Access pattern | Partial index |
|---|---|
| job queue: the next runnable job | `ON jobs (run_at) WHERE status='pending'` |
| soft delete: list the live rows | `ON users (tenant_id, created_at) WHERE deleted_at IS NULL` |
| a rare incident state | `ON orders (created_at) WHERE status='cancelled'` |
| a sparse optional field | `ON profiles (phone) WHERE phone IS NOT NULL` |

A partial index is not a faster index. It is a refusal to index rows the hot query can never legally return, which is why it changes the economics of a low-cardinality column rather than merely tuning it.

## 3. Expression indexes: indexing the value the query actually compares

This query looks indexed and is not:

```sql
CREATE INDEX idx_users_email ON users (email);

SELECT * FROM users WHERE lower(email) = lower('Alice@Example.com');
```

The index is sorted by the raw `email`, and the function changes the value before the comparison, so the raw index cannot seek that ordering. The predicate is not sargable against it, and `EXPLAIN` shows a sequential scan over an indexed column, which is a confusing thing to debug if you do not know to look for it.

Index the computed value instead:

```sql
CREATE INDEX idx_users_email_ci ON users (lower(email));
CREATE UNIQUE INDEX uq_users_email_ci ON users (lower(email));
```

The index key is now the normalized email, and the query has to use the same expression, or one the planner can prove is equivalent.

| Query | Index |
|---|---|
| case-insensitive login | `ON users (lower(email))` |
| day bucket | `ON events (date_trunc('day', created_at))` |
| normalized phone | `ON contacts (normalize_phone(phone))` |
| JSON scalar projection | `ON users ((profile->>'country'))` |

The cost is write-time computation: every insert or update touching the source columns recomputes the expression and maintains the index. An expensive expression moves work from reads to writes, and an unstable one, meaning anything not deterministic, cannot be indexed at all.

Both of the variants so far keep one key per row. The next three change that relationship.

## 4. GIN: when one row contains many searchable things

An ordered index entry is one row and one key. That shape breaks when a single row holds a set of searchable elements:

```sql
documents(id, title, tags text[], metadata jsonb)

SELECT * FROM documents WHERE tags @> ARRAY['urgent'];
```

Sorting the whole `tags` array achieves nothing, because the question is not where the array sorts. The question is which rows contain the element `urgent`.

A **GIN index** inverts the relationship, storing one posting list per element:

```text
urgent -> [doc7, doc12, doc91]
db     -> [doc7, doc44]
```

```sql
CREATE INDEX idx_documents_tags ON documents USING GIN (tags);
CREATE INDEX idx_documents_metadata ON documents USING GIN (metadata);
```

![Specialized index shapes: GIN postings, BRIN block summaries and bitmaps](assets/index-types/09-specialized-index-shapes.svg)

The read win is obvious. The write cost is equally obvious once you picture it: one row can create many index entries. A document with 40 tags, or a JSON object with 80 keys, produces postings for every searchable element rather than one small entry. GIN is read-heavy by nature, and that is a property of the structure rather than of any implementation.

Use it when the row contains many searchable members: an array containing an element, a JSONB value having a key or containing a shape, a full-text term appearing in a document. Do not use it for scalar equality, where `user_id = ?` still wants the boring ordered index.

## 5. GiST and SP-GiST: when the predicate is overlap or nearness

Some values have no single total order that answers the query. Room booking is the clearest case:

```sql
SELECT * FROM bookings
WHERE room_id = 7
  AND reserved_during && tstzrange($start, $end);
```

The `&&` operator means overlaps. An ordered tree can sort ranges by start time, and overlap is not a function of start time: a booking that starts earlier can still overlap the window if it ends later. What you need is a structure that stores bounding information and prunes the ranges that cannot possibly match.

```sql
CREATE INDEX idx_bookings_time ON bookings USING GiST (reserved_during);
```

**GiST** is a framework for balanced search trees over richer predicates: geometric boxes, ranges, nearest-neighbour distance, containment. **SP-GiST** is the related family for partitioned spaces, covering tries, quadtrees and radix-like layouts.

One PostgreSQL detail is worth knowing before you write this. To put both the `room_id` equality and the `reserved_during` overlap into one GiST index, the scalar column needs an operator class from `btree_gist`:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE INDEX idx_bookings_room_time
  ON bookings USING GiST (room_id, reserved_during);
```

Without it, you combine an ordinary index filter on `room_id` with a GiST index on the range, or partition the table by room and keep a range index inside each partition. The syntax is not the design idea. The design idea is that overlap needs a structure which can eliminate impossible ranges before anything is rechecked.

The word to keep is **lossy**. A GiST index can say "this page might contain rows that overlap your range", and the executor usually rechecks the real condition after fetching the candidates. That is the contract rather than a defect: prune aggressively, then verify exactly. If your operator is ordinary equality or ordering, this is the wrong tool and the ordered index is still the right one.

## 6. BRIN: when the heap is already in the right order

Picture a billion-row append-only events table where rows arrive roughly in `created_at` order, and a query asking for one hour of it:

```sql
events(event_id, created_at, tenant_id, payload)

SELECT * FROM events
WHERE created_at >= '2026-05-01 10:00'
  AND created_at <  '2026-05-01 11:00';
```

An ordered index on `created_at` works and is large, because it stores one entry per row and there are a billion of them. A **BRIN index** stores one summary per block range instead:

```text
blocks 0-127     min=10:00 max=10:03
blocks 128-255   min=10:03 max=10:07
blocks 256-383   min=10:07 max=10:10
```

```sql
CREATE INDEX idx_events_created_brin ON events USING BRIN (created_at);
```

The query compares its window against those summaries and skips the block ranges that cannot match, and the index is tiny because it indexes page ranges rather than rows.

BRIN's entire bet is physical correlation. When new rows append in time order, it is nearly free. When a backfill inserts old events randomly across the heap, or updates scatter rows, each block range's min and max widen until they all overlap the query and the pruning collapses to nothing. A BRIN index is not a small ordered index; it is a table of contents for a heap whose physical order already carries meaning, and it is worthless on a heap where it does not.

## 7. Bitmap indexes: many weak filters that are strong together

A single low-cardinality predicate is weak, exactly as the fundamentals note argued:

```sql
WHERE country = 'US'       -- maybe 40% of users
WHERE status  = 'paid'     -- maybe 25%
WHERE device  = 'ios'      -- maybe 35%
```

Combined, the intersection can be small, and a **bitmap index** is built to exploit that. Each predicate value becomes a bitset of matching row positions, and combining predicates is a bitwise operation:

```text
country=US    11010110
status=paid   01110100
device=ios    01011101
AND result    01010100
```

That is why bitmap indexes are a warehouse tool. They turn many low-cardinality filters into fast bit operations, and they fit hot OLTP badly, because every insert, delete and update has to maintain compressed bitmaps under concurrency.

PostgreSQL has no persistent bitmap index in the Oracle sense. It builds a bitmap during a plan, which is the bitmap heap scan from [Index Fundamentals](07-index-fundamentals.md): collect matching locators, group them by heap page, read the heap in page order. That is a transient structure rather than a stored index, and the intuition carries across even though the object does not.

## 8. Search and geospatial: where the index becomes a second system

Two query families are large enough to leave the index conversation entirely.

Searching for "red laptop" is not scalar equality. The access pattern is tokenize, normalize, find the documents for each term, intersect, score, rank, facet and highlight, and the core structure is an inverted index mapping each term to a posting list.

Finding drivers within 2 km of a point is not "sort latitude" or "sort longitude", because neither column alone preserves nearness in two dimensions. The design move is to partition space into cells or tree regions, fetch the nearby candidate regions, then run an exact distance check on what comes back.

![Search and geospatial indexes leaving the ordinary index model](assets/index-types/10-search-spatial-indexes.svg)

Treat both as projections rather than as sources of truth. Your OLTP table owns the product record or the driver location event, and the search or geo index is a derived read model kept current by writes, streams or refresh jobs. That means it needs a staleness budget and a rebuild plan, which is the contract from [Denormalization](06-denormalization.md). "We add Elasticsearch" is not an index design, it is a second system with its own operational story.

## 9. The matrix, now that the shapes are familiar

With the reasoning in place, the table is useful as a lookup:

| Query shape | Index type | What it unlocks | Cost or caveat |
|---|---|---|---|
| `= K`, ranges, `ORDER BY`, prefix | ordered B-tree / B+ tree | one structure for lookup, scan and sort | the default; still pays the write tax |
| pure equality, nothing else | hash | direct equality lookup | no ranges, no sort; rarely worth it on disk |
| a small fixed subset of rows | partial | indexes only rows the query can return | the query predicate must imply the index predicate |
| a function-wrapped column | expression | makes a computed predicate seekable | the query must use the same expression |
| array, JSONB, containment | GIN | element to row postings | write-heavy: one row can create many entries |
| range, geometry, nearest | GiST / SP-GiST | overlap, containment, nearest-neighbour candidates | lossy: a recheck is part of the contract |
| huge append-only correlated table | BRIN | block-range pruning from a tiny index | collapses when physical correlation breaks |
| many low-cardinality filters | bitmap | fast bitwise AND and OR | read-mostly analytics, not hot OLTP |
| human text | inverted index | term to posting list, plus ranking | a projection: eventual, and needs a rebuild path |
| nearby in two dimensions | geospatial | cell or tree candidates, then exact distance | the grid or tree choice is its own design |

The move that separates a staff answer is saying why the ordered index stops fitting before naming the replacement. Not "use GIN", but "the row contains many searchable elements, so I need element-to-row postings, and in Postgres that is GIN". Not "use BRIN", but "the table is append-only and physically correlated with time, so block summaries prune most of the pages". The index name is the last word, not the first.

<details><summary>Check yourself: a <code>jobs</code> table has 500 million rows and a worker polls <code>WHERE status='pending' ORDER BY run_at LIMIT 1</code> several times a second. Which index, and how big is it?</summary>
A partial index on `(run_at) WHERE status = 'pending'` (section 2). Its size tracks the pending backlog rather than the table, so with a few thousand pending jobs it is a few hundred kilobytes and stays in cache permanently, and a completed job leaves the index instead of sitting in it forever. A full index on `(status, run_at)` would hold 500 million entries to serve a query that can only ever return rows from a tiny slice. Make sure the query predicate matches the index predicate exactly: adding `OR status='retrying'` silently disqualifies it.</details>

<details><summary>Check yourself: a BRIN index on an events table worked beautifully for a year and now prunes almost nothing. What happened?</summary>
Physical correlation broke (section 6). Something is writing rows out of time order, most likely a backfill of historical events, a bulk reload, or updates relocating rows across the heap. Each block range's min and max have widened until nearly every range overlaps any query window, so the summaries can no longer exclude anything. Either restore the correlation, by writing historical data into a separate partition rather than interleaving it, or accept that this table now needs an ordinary ordered index with its much larger footprint.</details>

## Incidents

### A query ignores an index on exactly the column it filters

Signal: `EXPLAIN` showing a sequential scan while an index on that column exists, and the predicate wraps the column in a function.

<details><summary>Cause and fix</summary>The index is sorted by the raw value and the predicate compares a computed one, so it is not sargable (section 3). Create an expression index on the computed value, and make the query use the identical expression.</details>

### A partial index stopped being used after a small query change

Signal: the index is used in production and ignored in a new code path that filters on an additional status.

<details><summary>Cause and fix</summary>The query predicate no longer implies the index predicate (section 2). `status IN ('pending','failed')` is outside a `WHERE status='pending'` index's promise. Either keep the query inside the subset, or build a second partial index for the other value.</details>

### Writes to a tagged-documents table are slow

Signal: insert latency disproportionate to row size on a table with a GIN index; the rows carry large arrays or JSON.

<details><summary>Cause and fix</summary>GIN creates one entry per searchable element, so a row with 40 tags writes 40 postings (section 4). This is inherent. Reduce what is indexed, for instance by indexing a projection of the JSON rather than the whole document, or move the search workload to a projection in a dedicated engine.</details>

### An overlap query is slow despite a GiST index

Signal: a range-overlap query returning few rows while the plan shows many candidate rows rechecked.

<details><summary>Cause and fix</summary>GiST is lossy and the recheck is part of its contract (section 5), so a slow query usually means the index is not pruning well. On PostgreSQL, check whether the scalar equality column is in the index at all, which needs `btree_gist`, since filtering on it after the fact leaves the overlap search spanning every room.</details>

## What this does not solve

**Non-selective predicates.** Every type here changes how matching rows are found. How many rows match belongs to the predicate and the data. A partial index changes the rows the index holds and leaves the query's result count where it was.

**GIN and GiST.** GIN stores one entry per searchable item in a row, so a row with many terms becomes many entries. GiST stores a lossy summary, so a match comes back as a candidate the engine rechecks against the row. Both are chosen for read shapes that justify those costs.

**BRIN's dependence on physical order.** BRIN summarizes ranges of heap pages, so it pays off only while the column's order still matches the physical order of those pages. Nothing in the index maintains that correlation, and nothing warns you when it is lost.

**A search or geo engine.** It runs beside the database rather than inside it, so it needs a staleness budget, a one-way update path and a rebuild plan. Those are system decisions, and section 8 is where they start.

**Portability of the names.** GIN, GiST, BRIN and `btree_gist` are PostgreSQL spellings. The query shapes are universal, and which structures you can reach for depends on your engine.

## Interview Use

Reach for this when the predicate stops being a scalar comparison. What earns points is saying what the ordered index cannot do here, before naming anything else.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| How do you index a tags array? | Names GIN or an equivalent. | Explains that the query asks which rows contain an element, so you need element-to-row postings, and names the write cost of many entries per row. |
| How do you make a job queue fast? | Indexes `(status, run_at)`. | Uses a partial index so its size tracks the backlog rather than the table, and notes that the query predicate must imply the index predicate. |
| Case-insensitive email lookup is slow and the column is indexed. | Spots the function. | Explains sargability, builds an expression index on `lower(email)`, makes it unique to enforce the real constraint, and names the write-time computation cost. |
| How do you index "bookings that overlap this window"? | Suggests a range or geometric index. | Explains why sorting by start time cannot answer overlap, uses GiST, and treats the lossy recheck as the contract rather than a problem. |
| A billion-row events table needs time-range queries. | Indexes `created_at`. | Compares the per-row index against BRIN block summaries, states that BRIN depends on physical correlation, and names what breaks it. |

Mistakes that cost points: naming an index type before naming the query shape; proposing a hash index for a paginated lookup; using GIN for scalar equality; assuming a partial index serves any query mentioning its column; and treating a search engine as an index rather than as a projection with a rebuild plan.

## Quick Reference

```text
start here: what is the predicate actually asking?
  where does this value sit in sorted order?   -> ordered B-tree / B+ tree (default)
  equality and nothing else, in memory         -> hash (rarely worth it on disk)
  only a tiny slice of rows is ever returned   -> partial index
  the query compares a computed value          -> expression index
  does this row CONTAIN an element?            -> GIN (element -> postings)
  does this row OVERLAP / sit NEAR?            -> GiST / SP-GiST (lossy, recheck)
  is the heap already in this order?           -> BRIN (block min/max summaries)
  many weak filters, read-mostly               -> bitmap (warehouse, not OLTP)
  human text / 2-D nearness                    -> a projection in another engine

the rules that catch people
  partial: the QUERY predicate must imply the INDEX predicate (IN (...) breaks it)
  expression: the query must use the same expression, and it must be deterministic
  GIN: one row with 40 tags writes 40 entries; read-heavy by nature
  GiST: "might match" is the contract; the executor rechecks the real condition
  BRIN: correlation is the whole bet; a random backfill destroys it silently
  bitmap: PostgreSQL has no stored bitmap index, only a bitmap built per plan

say it in this order
  1. the query shape        "the row contains many searchable elements"
  2. the structure needed   "so I need element-to-row postings"
  3. the engine's name      "which in Postgres is GIN"
```

## Related Notes

- [Index Fundamentals](07-index-fundamentals.md): selectivity and the planner, which decide whether any of these is used.
- [Composite and Covering Indexes](08-composite-and-covering-indexes.md): column order and covering, for the ordered default.
- [Operating Indexes](10-operating-indexes.md): building and auditing these in production, including local and global indexes on a sharded table.
- [Inverted Index](../09-specialized-structures/03-inverted-index.md) and [Geospatial Indexing](../09-specialized-structures/02-geospatial-indexing.md): the two structures in section 8, in depth.
- [Denormalization](06-denormalization.md): the projection contract any search or geo index needs.
