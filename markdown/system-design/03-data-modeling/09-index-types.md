# Index Types

A service desk holds tickets and schedules background jobs. A B-tree can list one customer's tickets by creation time, using the key order developed in [Composite and Covering Indexes](08-composite-and-covering-indexes.md). Finding tickets whose tags contain both `urgent` and `legal` needs a path from each tag to matching rows. Start with the predicate and the required order, then choose a structure that can reduce the work.

PostgreSQL calls a structure such as B-tree or GIN an **index access method**. Within a method, an **operator class** connects an indexed data type to the operators and semantics the index can support. For each choice, check which operators locate candidates, which fields the index carries, and whether the result still needs a recheck or sort.

## 1. Comparing ordered and equality-only lookups

```sql
SELECT ticket_id, created_at, status
FROM tickets
WHERE customer_id = 42
  AND created_at >= TIMESTAMPTZ '2026-01-01 00:00:00+00'
ORDER BY created_at, ticket_id
LIMIT 50;

CREATE INDEX tickets_by_customer_time
  ON tickets (customer_id, created_at, ticket_id);
```

The B-tree seeks into customer 42's time range, reads in the requested order and can stop at 50 qualifying rows. The unique `ticket_id` breaks time ties. This same index can serve some equality lookups on the leading column. A text-prefix search has its own requirements for the operator and collation. [PostgreSQL index types](https://www.postgresql.org/docs/current/indexes-types.html)

A PostgreSQL **hash index** supports a single column and equality. It goes directly to a bucket for the hash of the search value. The index holds the hash, so the database checks candidate rows for collisions. Consider it for an equality-only lookup on a long key, such as a URL, if it measures better for that workload. A B-tree also serves range reads, ordering, and uniqueness enforcement. [PostgreSQL hash indexes](https://www.postgresql.org/docs/current/hash-index.html)

## 2. Partial indexes for a fixed subset

A worker wants the earliest runnable job. Completed jobs account for most stored rows, while the worker only polls jobs that are pending and due.

```sql
SELECT job_id, run_at
FROM jobs
WHERE status = 'pending' AND run_at <= statement_timestamp()
ORDER BY run_at, job_id
LIMIT 1;

CREATE INDEX jobs_pending_by_run_at
  ON jobs (run_at, job_id)
  WHERE status = 'pending';
```

A **partial index** includes rows that meet a defined predicate. The `status` condition determines membership. The indexed pair orders the eligible jobs. The statement's clock value bounds the scan to jobs already due, and `job_id` breaks ties. A clock-dependent condition belongs in the query. Index predicates require immutable expressions, whose results depend only on their inputs. Selecting a job identifies a candidate. Concurrent workers need a guarded claim, such as selecting and locking the job inside the transaction that changes its status. [PostgreSQL partial indexes](https://www.postgresql.org/docs/current/indexes-partial.html), [PostgreSQL CREATE INDEX](https://www.postgresql.org/docs/current/sql-createindex.html)

![Partial index membership compared with an expression index key](assets/index-types/08-partial-expression-index.svg)

The PostgreSQL planner must recognize at plan time that the query's predicate **implies** the index predicate. `status = 'pending' AND run_at <= $1` implies `status = 'pending'` even when the time is a parameter. A query for both pending and failed rows may need rows the index excludes. A generic prepared plan for `status = $1` cannot assume it will receive `pending`. A custom plan can consider the value bound for that execution. Test the actual prepared query as well as the one with a literal. [PostgreSQL partial predicate matching](https://www.postgresql.org/docs/current/indexes-partial.html), [PostgreSQL prepared query plans](https://www.postgresql.org/docs/current/sql-prepare.html)

As jobs reach completed status, their new row versions fall outside the index. In PostgreSQL, old index entries can remain until cleanup. A small backlog can make the index much smaller than a full index, while churn and page reuse affect its actual size and write cost. Compare the same workload before assuming it stays in cache.

Another partial index can serve live accounts with `WHERE deleted_at IS NULL` and lead its key with `tenant_id` if requests are scoped by tenant. In both cases a predicate chooses the rows. The next example changes the value stored for each selected row.

## 3. Expression indexes for a computed key

Suppose the service defines login labels to be case-insensitive. A B-tree on raw `login_label` orders the original text. `WHERE lower(login_label) = lower($1)` compares computed text, for which the raw index supplies no direct seek.

```sql
CREATE UNIQUE INDEX users_login_ci ON users (lower(login_label));

SELECT user_id
FROM users
WHERE lower(login_label) = lower($1);
```

The **expression index** stores the lowercased value as its key. The example assumes `login_label` is required and the product requires one user per lowercased label. A nonunique lookup can use the same definition without `UNIQUE`. Choose one. Define the normalization policy and collation for the identifiers your product accepts. A lookup on a lowercased login label does not establish a general rule for email addresses. [PostgreSQL expression indexes](https://www.postgresql.org/docs/current/indexes-expressional.html)

Use the indexed expression in the query or an expression the planner recognizes as equivalent. PostgreSQL requires the index expression to use immutable operations. For example, `date_trunc('day', created_at)` for a `timestamptz` can depend on the session time zone. For a single day, compute the two midnight boundaries in the chosen zone and query the raw timestamp range `created_at >= $1 AND created_at < $2`. That can use an ordinary timestamp index. [PostgreSQL CREATE INDEX](https://www.postgresql.org/docs/current/sql-createindex.html), [PostgreSQL date and time functions](https://www.postgresql.org/docs/current/functions-datetime.html)

The trade-off is computing and maintaining the value during writes. A B-tree on `((profile->>'country'))` is another option when the workload repeatedly compares one scalar. When a query needs to look inside many different fields or elements, start with the operators it actually uses.

## 4. GIN for rows with searchable elements

A `tickets` row can carry `tags text[]` and `metadata jsonb`. A tag query looks for members of the array, so an index on the order of entire array values is a poor match for that predicate.

```sql
CREATE INDEX tickets_tags_gin ON tickets USING gin (tags);

SELECT ticket_id FROM tickets
WHERE tags @> ARRAY['urgent', 'legal']::text[];
```

A PostgreSQL **GIN** index can extract searchable keys from each value. For array containment, its **postings** associate each tag with matching tuple locations. The example labels those locations by ticket ID for readability.

```text
urgent  →  [T7, T12, T91]
legal   →  [T12, T91, T104]
require both tags  →  [T12, T91]
```

A different operator class can extract different keys and answer different questions.

| Query operator | Matching PostgreSQL GIN class |
|---|---|
| `tags @> ARRAY['urgent']` for array containment | `array_ops` |
| `metadata ? 'source'` for a top-level key in a JSON object | `jsonb_ops`, the JSONB default |
| `metadata @> '{"source":"email"}'::jsonb` for JSON containment | `jsonb_ops` or `jsonb_path_ops`. The latter supports a narrower set of operators, which excludes `?`. |
| `search_terms @@ query` for a `tsvector` and `tsquery` | `tsvector_ops` |

Adding one ticket can update postings for several distinct extracted keys. Batching and representation determine the physical writes. With `fastupdate` enabled, PostgreSQL can accumulate changes in a pending list and merge them later. A large list adds work to searches, and a write that triggers cleanup can be slower. Measure key fan-out, read latency, and write latency under the ingestion pattern you expect. [PostgreSQL GIN operator classes and fast update](https://www.postgresql.org/docs/current/gin.html)

## 5. GiST and SP-GiST for overlap and distance

Room 7 can have a booking from 08:30 to 09:15 that overlaps a request for 09:00 to 10:00. With half-open intervals `[start, end)`, a booking ending at 09:00 can sit immediately before that request. Sorting by start time alone leaves the database checking relevant earlier starts to find those that end inside or after the window.

```sql
SELECT booking_id
FROM bookings
WHERE room_id = 7
  AND reserved_during && tstzrange($1, $2, '[)');

CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE INDEX bookings_room_time ON bookings
  USING gist (room_id, reserved_during);
```

The parameters are the requested `timestamptz` start and end. The PostgreSQL `&&` operator means overlaps. **GiST** is a framework for search trees that can store bounding keys and skip subtrees. Here the built-in range operator class supports overlap for `reserved_during`, and `btree_gist` supplies equality for scalar `room_id`. A branch bounded to 07:00–08:45 can be skipped for a 09:00–10:00 query. [PostgreSQL range indexing](https://www.postgresql.org/docs/current/rangetypes.html#RANGETYPES-INDEXING), [PostgreSQL btree_gist](https://www.postgresql.org/docs/current/btree-gist.html)

Pruning a subtree and checking a leaf are different steps. Some operator classes store approximate leaf information and require a recheck. PostgreSQL's built-in GiST range test can be exact at the leaf. A lossy bitmap from chapter 07 can still require block-level rechecks in a different part of the plan. **SP-GiST** is another framework, which partitions the search space into regions or prefixes. Check the selected class for the required overlap or distance operator. [PostgreSQL GiST](https://www.postgresql.org/docs/current/gist.html), [GiST range implementation](https://raw.githubusercontent.com/postgres/postgres/REL_18_STABLE/src/backend/utils/adt/rangetypes_gist.c), [PostgreSQL SP-GiST](https://www.postgresql.org/docs/current/spgist.html)

To enforce non-overlap across concurrent writes, add an exclusion constraint instead of relying on the lookup. Assuming `room_id` and `reserved_during` are non-null and bookings use nonempty half-open intervals, the constraint rejects two rows with equal room IDs and overlapping times.

```sql
ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap
  EXCLUDE USING gist (room_id WITH =, reserved_during WITH &&);
```

The exclusion constraint creates its supporting index. Use that for the overlap query when it fits, instead of creating a duplicate index on the same columns. [PostgreSQL constraints on ranges](https://www.postgresql.org/docs/current/rangetypes.html#RANGETYPES-CONSTRAINT)

Some GiST and SP-GiST operator classes can return nearest neighbors in distance order. For a planar `stations.location point`, a default GiST index on `location` can support `ORDER BY location <-> point(10, 20) LIMIT 5`. Here `<->` compares distances in the chosen local coordinate system. Such a lookup depends on the actual distance ordering operator, not just on indexing a spatial type. [PostgreSQL GiST supported operators](https://www.postgresql.org/docs/current/gist.html), [PostgreSQL SP-GiST supported operators](https://www.postgresql.org/docs/current/spgist.html)

## 6. BRIN for pruning block ranges

A large event table groups much of its data by `event_time` because events usually arrive in occurrence order. A **BRIN** index stores summaries of physical block ranges. Its default timestamp min/max class can answer whether an entire range might contain rows in a time window.

```sql
CREATE INDEX events_time_brin ON events USING brin (event_time)
  WITH (pages_per_range = 128);

SELECT event_id, event_time
FROM events
WHERE event_time >= TIMESTAMPTZ '2026-05-01 10:04:00+00'
  AND event_time <  TIMESTAMPTZ '2026-05-01 10:06:00+00';
```

![Min/max summaries exclude two block ranges and retain one for recheck](assets/index-types/09-specialized-index-shapes.svg)

The query can skip blocks 0–127 because their maximum is 10:03. It can skip blocks 256–383 because their minimum is 10:07. The summary for 128–255 intersects the query window, so PostgreSQL visits those blocks and rechecks rows against the predicate. BRIN decides which ranges to visit. It does not supply sorted output. [PostgreSQL BRIN](https://www.postgresql.org/docs/current/brin.html)

If a late 10:01 event lands in blocks 256–383, the summary can widen to 10:01–10:10. The query now needs to check that range, even if no timestamp there is between 10:04 and 10:06. Global ordering matters only insofar as it keeps each range's summary useful. An unsummarized range also cannot be excluded using a summary. Vacuum or explicit summarization can add missing summaries.

Smaller `pages_per_range` gives more summary entries and can reduce candidate blocks. Larger ranges use fewer entries and may need more rechecks. Compare `EXPLAIN (ANALYZE, BUFFERS)` before and after a backfill, including affected heap blocks and rows removed by recheck. Decide whether local summaries are selective enough for the workload. [PostgreSQL BRIN configuration and maintenance](https://www.postgresql.org/docs/current/brin.html)

## 7. Persistent bitmap indexes and transient bitmaps

For an analytics query, `country = 'US'`, `status = 'paid'`, and `device = 'ios'` may each match many records. A **persistent bitmap index** can store compressed sets of matching row positions keyed by value. This sketch shows one bit for each record.

```text
record             1 2 3 4 5 6 7 8
country = 'US'     1 1 0 1 0 1 1 0
status  = 'paid'   0 1 1 1 0 1 0 0
device  = 'ios'    0 1 0 0 1 1 0 1
AND                0 1 0 0 0 1 0 0
```

The engine can combine the matching sets before fetching rows 2 and 6. The reduction depends on how the predicates overlap. Oracle Database supports stored bitmap indexes and documents them for read-mostly warehouse workloads. Frequent concurrent changes can contend on shared bitmap index entries. Measure that effect for the engine and update pattern. [Oracle Database bitmap indexing](https://docs.oracle.com/en/database/oracle/oracle-database/19/dwhsg/data-warehouse-optimizations-techniques.html)

The PostgreSQL bitmap heap scan from [Index Fundamentals](07-index-fundamentals.md) builds a working bitmap for the query from index results. It can combine bitmaps from separate indexes with `BitmapAnd` or `BitmapOr` and then visit heap blocks. The stored indexes retain their own access methods. [PostgreSQL combining indexes](https://www.postgresql.org/docs/current/indexes-bitmap-scans.html)

## 8. Text and spatial search inside or beside the database

A search for `red laptop` can normalize text to searchable terms and combine posting lists from section 4. Phrase and relevance rules depend on the search contract. PostgreSQL can index a `tsvector` with GIN to find candidates matching a `tsquery`. The query can then run scoring or sorting on the matches it needs. [PostgreSQL text search indexes](https://www.postgresql.org/docs/current/textsearch-indexes.html)

A radius query can first retrieve candidates whose cells or bounds intersect the search area. Include diagonal cells when the area reaches them. Then check actual distance for each candidate. This separates a cheap conservative test that retains all possible matches from the exact test that admits results.

![A radius intersects diagonal cells and exact distance rejects a candidate](assets/index-types/10-search-spatial-indexes.svg)

The figure uses a local planar grid to show the steps. PostGIS offers a database-native version with `ST_DWithin` and an available spatial index. Choose a coordinate type and distance units that fit the product. For example, `ST_DWithin` on PostGIS `geography` uses metres. [PostGIS ST_DWithin](https://postgis.net/docs/ST_DWithin.html)

A separate search or spatial service becomes a candidate when relevance features, traffic, or scaling requirements justify it. It introduces a derived representation with an update lag, recovery procedure, and rebuild path. Retain an authoritative source for writes and any current access checks needed before returning results, as in [Denormalization](06-denormalization.md).

## 9. Choosing an index for a query

| What the read needs | Candidate | What to verify |
|---|---|---|
| Scalar equality, range, or order | B-tree. Compare hash for equality-only. | Key order, stop point, coverage, and actual page work. |
| A fixed subset or computed value | Partial or expression index, which can be combined. | Provable predicate, immutable definition, and matching expression. |
| Membership in a structured value or text terms | GIN with a matching operator class. | Supported operators, candidate counts, and key fan-out on write. |
| Overlap or nearest neighbors | GiST or SP-GiST with a matching class. | Pruning, recheck, distance units, and any independent write invariant. |
| Pruning a large physical heap by summaries | BRIN. | Narrow range summaries, candidate blocks, and maintenance. |
| Intersection of several result sets | Stored bitmap where supported, or transient bitmap scans. | Correlation between filters, row fetches, and update cost. |

<details><summary>A generic prepared worker uses <code>status = $1</code> and binds pending. Why might its partial index be absent?</summary>The plan must prove eligibility without assuming a value for $1. Keep the status literal in the dedicated pending-job query if that is its contract. Leave due time bound as a parameter or statement clock. Compare plans with the actual parameters and choose based on measured read and write work.</details>

<details><summary>A BRIN query started visiting more blocks after an import. What do you check?</summary>Compare the same window and actual block and recheck counts. Check whether newly added ranges are unsummarized, whether their min/max values now span the window, and whether the query changed. Summarize missing ranges and evaluate pruning before replacing the index.</details>

## Incidents

### A computed predicate still scans the table

Compare the expression, collation and operator in the query with the index definition. Check eligibility first, then estimated and actual work. Even an eligible index can lose to a scan on a broad filter.

### A tagged-ticket table has write-latency spikes

Compare the number of keys extracted per changed row and whether pending-list cleanup aligns with the spikes. Measure the read and write effects of an index on a narrower field or a different operator class before moving the workload.

## Interview Use

Describe what qualifies a row, which order the response needs, and what the index emits. Name any work left after lookup, such as visibility checks, exact distance, or a sort. Compare the expected read savings with the size and update cost on the chosen engine.

## Related Notes

After choosing an index, validate the build, planner behavior, and maintenance while the table serves traffic. [Operating Indexes](10-operating-indexes.md)

- [Index Fundamentals](07-index-fundamentals.md) explains row estimates, heap visits and bitmap plans.
- [Inverted Index](../09-specialized-structures/03-inverted-index.md) develops text postings and scoring.
- [Geospatial Indexing](../09-specialized-structures/02-geospatial-indexing.md) develops spatial coverage and candidate checks.
