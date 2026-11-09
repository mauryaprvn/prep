# Operating Indexes

Every index in the three notes before this one lived on a single machine, was created by a one-line statement, and existed because somebody decided it should.

None of those assumptions survives production. The table gets sharded, and the index has to be sharded with it, which forces a choice between cheap writes and cheap reads. The table reaches 10 TB, and `CREATE INDEX` stops being a statement and becomes a migration with a runbook. And the schema turns two years old, by which point it is carrying indexes that nothing reads and that every write still pays for.

This note covers the operational half of index design: what shape an index takes on a sharded table, how to build one without taking the system down, how an index decays, and how to find the ones that should never have been created.

## 1. Local and global secondary indexes

Once the base table is partitioned across nodes, its secondary index must be partitioned too, and there are exactly two answers. They are mirror images, and the choice is the same cheap-writes-or-cheap-reads trade in both directions.

A **local secondary index** is partitioned by the base table's partition key, so an index entry lives on the same shard as the row it points at. Each shard indexes only its own rows.

A query that carries the base partition key goes to one shard, uses its local index, and is a single-partition read. A query on some other attribute has to visit every shard's local index and have a coordinator merge the results, which is the scatter-gather from [Access Patterns and Keys](01-access-patterns-and-keys.md), with the request waiting for the slowest shard. Writes are cheap, because the index entry lands on the same node as the row, atomically with it, and the index is strongly consistent with the row. DynamoDB's LSI, Cassandra's built-in secondary index, Spanner's interleaved index and a Citus shard-local index are all this shape.

A **global secondary index** is partitioned by the indexed attribute itself, independently of the base table's distribution. It is its own sharded table.

A query on the indexed attribute now goes to one index shard and is a single-partition read, which is exactly what the local index could not do. Writes pay for that: every base write touches the base shard and an index shard on a different node, almost certainly not in one transaction, so the index is typically eventually consistent. DynamoDB says so explicitly.

This is the "an index is a second table" framing from [Index Fundamentals](07-index-fundamentals.md) taken to its conclusion. At cluster scale a global index is genuinely a separate sharded table, with its own partition key, its own throughput and its own hot-partition risk.

| | Local secondary index | Global secondary index |
|---|---|---|
| Partitioned by | the base table's partition key | the indexed attribute |
| Query carrying the base partition key | one shard | not applicable |
| Query on another attribute | scatter-gather across all shards | one shard |
| Write cost | cheap: same node, atomic | fan-out: two nodes, cross-shard |
| Consistency | strong with the row | typically eventual |
| Cost signature | tail latency on cross-cutting reads | write fan-out, and hot partitions on the indexed attribute |

Which to pick follows from how the query arrives:

| Situation | Choose |
|---|---|
| the query always carries the base partition key | local, or just an extra sort key |
| the cross-cutting query is hot path and high QPS | global, and design *its* partition key as carefully as the base table's |
| the cross-cutting query is rare: admin, batch, forensics | neither; accept the scatter-gather, or serve it from a derived store |
| the indexed attribute is low-cardinality or skewed | neither directly; bucket or salt it first |

That last row is the one that bites. A global index on a bare `status` column gives every write in one status the same index partition, so the base table stays balanced while the index has a hot shard. The indexed attribute needs its own high-cardinality key design, usually `(status, bucket)`, which then costs a fan-out read across the buckets.

The vocabulary changes between engines, with LSI and GSI, interleaved and global, co-located and reference. The trade does not. For partitioning from first principles, see [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md).

## 2. Building an index on a live table

A global index is a second sharded table, which raises the question every section so far has dodged: when the table already holds terabytes of live data, how does the index get built at all?

To build one, the engine has to scan every row and assemble a structure consistent with the table at a single point in time. A plain `CREATE INDEX` does that while holding a lock that blocks writes for the whole scan, which is minutes to hours on a large table. In PostgreSQL it is a `SHARE` lock, so reads continue and writes queue. On a live system that is an outage with a friendly name.

It is worth knowing what the scan actually reads, because it explains the locator difference from [Composite and Covering Indexes](08-composite-and-covering-indexes.md). On a heap table the scan walks heap pages and live slots:

```text
for each heap page:
  for each live slot:
    locator = TID(page_no, slot_no)
    tuple_bytes = read the tuple at that slot's byte offset
    row = decode tuple_bytes using the table schema
    key = row.customer_id
    insert into index: key -> locator
```

The index does not invent row locations. The scan is already standing on the page and slot as it reads the tuple, and that is the locator it writes into the leaf.

On a clustered engine there is no heap TID to store, so the scan walks the clustered primary-key tree, extracts the secondary key, and writes `customer_id -> primary_key`. That is the same fact from the other direction: a non-covering secondary lookup costs two descents because the build had nothing else to write.

### The online build, and its sharp edge

Every serious engine offers a non-blocking path. PostgreSQL has `CREATE INDEX CONCURRENTLY`. MySQL and InnoDB have `ALGORITHM=INPLACE`, with `gh-ost` or `pt-online-schema-change` for the cases inplace cannot cover.

It does not block writes, and it is not free. A concurrent build does more total work and takes longer, because it makes two passes over the table: one to build from a snapshot, and a second to catch everything written during the first. Between the passes it waits for every transaction older than its snapshot to finish, so a single long-running transaction stalls the entire build. That is worth knowing before you start one at 2 a.m. and watch it apparently hang.

> [!WARNING]
> If a concurrent build fails or is killed midway, PostgreSQL leaves an `INVALID` index behind. It is the worst of both worlds: the engine maintains it on every write and the planner will not use it for reads. Detect it with `pg_index.indisvalid = false`, drop it, and retry. A concurrent build needs watching rather than firing and forgetting.

### Backfilling a global index or a cross-store projection

`CREATE INDEX CONCURRENTLY` builds a local index on one database. A global secondary index, a search projection, or any cross-store derived index cannot be built by a single statement. It is populated by the same dual-write and backfill sequence that [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md) uses for an online schema change:

```text
1. Create the new index or projection structure, empty.
2. DUAL-WRITE  every base-table write now also writes the index.
               the index is correct for all data from time T onward.
3. BACKFILL    a throttled background job scans rows from before T and
               populates the index. idempotent, resumable, rate-limited.
4. VALIDATE    count base against index, sample-compare rows, reconcile drift.
5. SWITCH      point reads at the new index.
6. CLEAN UP    retire the old read path.
```

The order of steps 2 and 3 matters for the same reason it does in a projection rebuild: start the backfill first and every row written during it falls into neither path.

Budget the backfill explicitly. A 10 TB global index takes many hours and real write capacity to populate, so plan it, throttle it so it does not starve foreground traffic, monitor its lag, and make it resumable. A backfill that cannot resume after a mid-run failure restarts from zero, and the second attempt is not usually faster than the first.

## 3. An index decays

An index is not write-once. Deletes and non-HOT updates leave dead entries behind, and B+ tree pages fragment and drift below half-full. The engines differ in what they reclaim: InnoDB merges a page that falls below 50% full, while PostgreSQL reclaims only entirely empty pages, so the rest is recovered by a rebuild. Over months, a hot index can grow well past the size its live entry count justifies, and its scans slow down as the number of useful entries per page drops.

The symptom is an index much larger than `rows × entry_width` predicts, and scans that get slower with no query change and no data growth to explain it.

The fix is a rebuild: `REINDEX CONCURRENTLY` on PostgreSQL 12 and later, `pg_repack`, or `OPTIMIZE TABLE` on MySQL. Each one rebuilds the index dense. Schedule it, because bloat does not resolve itself.

The root cause is frequently autovacuum falling behind, which is the same culprit behind the index-only scan regression in [Composite and Covering Indexes](08-composite-and-covering-indexes.md). Before treating bloat as an index problem, check whether the vacuum settings are the real cause.

## 4. Finding the indexes that should not exist

Both halves of an index's life are now on the page: adding one safely and keeping it healthy. The remaining skill is the inverse.

Every index is a standing write tax. One that earns nothing is not neutral, it is pure loss: write amplification, storage, buffer-pool pressure and planner time, in exchange for zero reads. A two-year-old schema almost always carries dead index weight, and finding it is as much a skill as creating indexes in the first place.

Six smells account for most of it:

| Anti-pattern | What it is | Why it costs | How to find it |
|---|---|---|---|
| Redundant index | an index on `(a)` while `(a, b)` exists | the leftmost-prefix rule means `(a, b)` already serves every `(a)` query | compare column lists; flag any index whose columns are a prefix of another's |
| Unused index | `idx_scan = 0`: no query has touched it | full write tax, no benefit | `pg_stat_user_indexes` where `idx_scan = 0` |
| Over-indexing a write-hot table | eight indexes on a table written far more than read | each index is one more write per row mutation | count indexes per table against the read-to-write ratio |
| Low-cardinality lone index | a single-column index on a boolean, `status` or `country` | the planner refuses it for the common values | indexes on columns with a low `n_distinct` |
| Function-blocked index | an index on `email` while queries say `lower(email)` | not sargable, so it can never be used | `idx_scan = 0` on an obviously matching column, then read the query text |
| Speculative index | added for a query nobody runs | costs writes today for a hypothetical read | any index whose access pattern you cannot say out loud |

The audit itself is short:

```sql
-- PostgreSQL: unused indexes, biggest first
SELECT relname      AS table,
       indexrelname AS index,
       idx_scan,
       pg_size_pretty(pg_relation_size(indexrelid)) AS size
FROM   pg_stat_user_indexes
WHERE  idx_scan = 0
ORDER  BY pg_relation_size(indexrelid) DESC;
```

Run that, plus a column-list comparison for redundant prefixes and an `n_distinct` check against `pg_stats` for low-cardinality indexes. MySQL has `sys.schema_unused_indexes` and `sys.schema_redundant_indexes` for the same job. The output is a candidate list.

### Before you drop anything

A zero scan count is a candidate and not a verdict, and four checks separate the two.

**Is it enforcing uniqueness, or backing a constraint or foreign key?** Then it is doing a job that has nothing to do with scan counts. Never drop it.

**Were the statistics recently reset?** `idx_scan = 0` since a restart or a `pg_stat_reset()` means there is no data, rather than that the index is unused. Wait for a representative window, which on a monthly reporting query means more than a month.

**Does it serve a rare but important query**, such as a quarterly report or incident forensics? Keep it, or consciously accept the scan when it is gone, and write down which you chose.

**Drop reversibly.** `DROP INDEX CONCURRENTLY` is non-blocking. Better, where the engine supports it, make the index invisible to the planner first, which MySQL 8 spells `INVISIBLE`, watch for regressions for a few days, and drop it afterwards. On PostgreSQL, rehearse the drop on a replica or against production query logs.

Treating index removal as a normal, planned, reversible operation is a small signal with a real meaning behind it: the write tax is paid every day, and somebody is accounting for it.

<details><summary>Check yourself: a table sharded by <code>hash(customer_id)</code> across 16 shards needs a hot query on <code>status</code>. Local index, global index, or neither?</summary>
Neither, as stated, because `status` has four values (section 1). A local index makes it a 16-way scatter-gather, and a global index on bare `status` puts a quarter of all writes on one index partition, so the base table stays balanced while the index has a hot shard. If the query is genuinely hot path, build the global index on a salted key such as `(status, bucket)` and accept a fan-out read across the buckets. If it is an admin or forensics query, take the scatter-gather and spend nothing.</details>

<details><summary>Check yourself: <code>CREATE INDEX CONCURRENTLY</code> has been running for four hours on a table whose full scan takes twenty minutes. Nothing is blocked. What is it doing?</summary>
Most likely waiting for transactions older than its snapshot to finish (section 2), which a single long-running transaction can stall indefinitely, such as an idle-in-transaction session or a long analytics query. Find and end that transaction rather than killing the build, because killing it leaves an `INVALID` index that every write maintains and no read uses. Check `pg_stat_activity` for the oldest transaction before deciding.</details>

## Incidents

### Writes are maintaining an index that no query uses

Signal: `pg_index.indisvalid = false`, or an index with `idx_scan = 0` that is still growing.

<details><summary>Cause and fix</summary>Either a concurrent build failed midway and left an `INVALID` index, or the index was never usable because the predicate is not sargable (section 4). Both cost every write and return nothing. Drop the invalid index and retry the build; for the unused one, run the safety checklist and then drop it reversibly.</details>

### An index build appears to hang with nothing blocked

Signal: `CREATE INDEX CONCURRENTLY` running far longer than a table scan, with no lock waits.

<details><summary>Cause and fix</summary>The build is waiting for transactions older than its snapshot (section 2). One idle-in-transaction session is enough. End the old transaction rather than the build, since killing the build leaves an invalid index behind.</details>

### An index is three times the size its row count justifies

Signal: index size far above `rows × entry_width`; scans slowing with no query or data change.

<details><summary>Cause and fix</summary>Bloat from dead entries and fragmented pages, usually because autovacuum is behind (section 3). Rebuild with `REINDEX CONCURRENTLY` or `pg_repack`, and fix the vacuum settings, or the bloat returns on the same schedule.</details>

### A global secondary index has a hot partition while the table is balanced

Signal: throttling on one index shard; base-table shards evenly loaded.

<details><summary>Cause and fix</summary>The index is partitioned by a low-cardinality or skewed attribute (section 1), so the index has its own key-design problem that the base table's good key does not fix. Salt or bucket the index key and fan the read out across the buckets, or move the query to a derived store.</details>

### Dropping an unused index broke the month-end report

Signal: a quarterly or monthly job failing or timing out after an index cleanup.

<details><summary>Cause and fix</summary>The observation window was shorter than the query's period, so `idx_scan = 0` meant "not this month" rather than "never" (section 4). Recreate the index, and make the window long enough to cover periodic jobs before the next audit. Making an index invisible first would have caught this without an outage.</details>

## What this does not solve

**Write fan-out.** A global index is partitioned by its own key, so a read reaches one partition instead of all of them and a write has to reach a partition the base row does not live on. The cost moves from read tail latency to write fan-out, and the index arrives with a partition key of its own to get wrong.

**An online build's two passes.** An online build keeps the table writable by making two passes, the second one catching what the first missed, and by waiting between them for every transaction older than its snapshot. That is more total work and more wall-clock time than a blocking build, and a single long transaction stalls it. The outage goes and the work stays.

**Recurring bloat.** A rebuild writes the index dense again, which reclaims the space that is currently dead. Autovacuum falling behind produced that dead space, and it keeps producing it, so section 3's rebuild is scheduled maintenance and the vacuum settings are the fix.

**A scan count of zero.** `idx_scan` counts scans inside the observation window, so a zero means nothing in that window read the index. An index backing a unique constraint is doing its job on every write without being scanned at all.

**Fail open or fail closed.** An index is fail-open by nature: lose one and queries get slower, not wrong. The exception is a unique index, which is enforcing an invariant, and dropping it fails open in exactly the way you do not want.

## Interview Use

This is the part of index design that separates people who have run a database from people who have read about one. Build-time and cleanup questions come late in an interview and carry a lot of signal.

| Question | A good answer | What a staff answer adds |
|---|---|---|
| How do you add this index to a 5 TB live table? | `CREATE INDEX CONCURRENTLY`. | Separates a local index from a global one: concurrently for the first, dual-write plus throttled backfill plus validate plus switch for the second, and names the invalid-index failure and the long-transaction stall. |
| The table is sharded. What does the index look like? | Mentions local and global. | States the trade in both directions, picks by whether the query carries the base partition key, and designs the global index's own partition key rather than indexing a bare low-cardinality attribute. |
| Your global index is on a low-cardinality attribute. What breaks? | Says it will be uneven. | Names the hot index partition while the base table stays balanced, and salts the index key with the fan-out read cost that follows. |
| This index is huge and queries got slower. | Suggests a rebuild. | Checks whether autovacuum is behind first, since bloat is usually a vacuum symptom, and then rebuilds concurrently. |
| How do you find dead indexes in an old schema? | Looks for unused indexes. | Adds redundant-prefix detection and low-`n_distinct` lone indexes, then applies the safety checklist: constraints, the statistics window, periodic queries, and an invisible-first reversible drop. |

A few drills worth being able to answer in one line each: an index on `(a)` when `(a, b)` exists is redundant and gets rejected; a query matching 25% of the table gets no index at all; `OFFSET 100000` is fixed with keyset pagination rather than with an index; two range predicates give the index to the more selective one; and a covering index stops covering the moment somebody adds a column to the `SELECT` list.

Mistakes that cost points: treating `CREATE INDEX` as a statement rather than a migration; backfilling before dual-writing; putting a bare low-cardinality attribute in a global index key; dropping an index on a zero scan count without checking what it backs; and never auditing at all.

## Quick Reference

```text
sharded index, two shapes
  local   partitioned by the BASE key    cheap atomic writes, scatter-gather reads
  global  partitioned by the INDEXED attr  one-shard reads, cross-node write fan-out
  query carries the base partition key -> local
  cross-cutting and hot                -> global, and design ITS key too
  cross-cutting and rare               -> neither; accept the scatter-gather
  low-cardinality indexed attribute    -> salt it first, or do not build it

building on a live table
  plain CREATE INDEX blocks writes for the whole scan (PostgreSQL: SHARE lock)
  CONCURRENTLY: two passes, plus a wait for transactions older than the snapshot
    one long transaction stalls it indefinitely
    a failed build leaves an INVALID index: maintained by writes, unused by reads
    pg_index.indisvalid = false -> drop and retry
  global index or cross-store projection cannot be one statement:
    create -> DUAL-WRITE -> backfill (throttled, resumable, idempotent)
    -> validate -> switch -> clean up          dual-write BEFORE backfill

decay
  dead entries and fragmented pages; InnoDB merges below 50% full,
  PostgreSQL reclaims only empty pages
  symptom: size >> rows x entry_width, and scans slowing with no query change
  fix: REINDEX CONCURRENTLY / pg_repack / OPTIMIZE TABLE
  root cause is usually autovacuum, not the index

the audit
  unused        pg_stat_user_indexes where idx_scan = 0, biggest first
  redundant     any index whose columns are a prefix of another's
  low-card      lone index on a column with small n_distinct
  blocked       idx_scan = 0 on a column the queries clearly filter -> sargability

before dropping
  backs a constraint or unique rule?   never drop
  stats recently reset?                no data, not "unused"
  rare but important query?            decide consciously, and write it down
  drop reversibly: INVISIBLE first where available, else DROP INDEX CONCURRENTLY
```

## Related Notes

- [Index Fundamentals](07-index-fundamentals.md): the write tax this note audits, and the planner behaviour behind an unused index.
- [Composite and Covering Indexes](08-composite-and-covering-indexes.md): redundancy by leftmost prefix, and the vacuum link behind bloat.
- [Index Types](09-index-types.md): the structures being built and maintained here.
- [Partitioning and Sharding](../05-scaling-data/02-partitioning-and-sharding.md): partition keys, hot partitions and resharding, which section 1 is the index-shaped view of.
- [Consistency, Lifecycle, and Tenancy](03-consistency-lifecycle-and-tenancy.md): the dual-write and backfill sequence in full.
