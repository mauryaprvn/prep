# Operating Indexes

The partial index in [Index Types](09-index-types.md) orders pending jobs by `(run_at, job_id)`. The worker can seek to due jobs without scanning completed ones. Before deploying the index to a live table, check where it will run, how the engine builds it while jobs change, and how you will measure the result.

## 1. Choosing index placement on sharded data

Suppose a scheduler routes job records by `workspace_id` and assigns globally unique job IDs. A worker for one workspace has the base routing key. A shared worker asking for the earliest jobs in an entire queue has only a `queue_id`. The two reads can use different paths.

| Index placement | Route for a due-job lookup | Work after routing |
|---|---|---|
| Shard-local | A supplied workspace routes to its base shard's index. A queue-wide read without workspace scope may have to ask many base shards. | For a multi-shard read, merge candidates, including timestamp ties, and allow for slow or failed destinations. |
| Globally routed | Organize index entries by `queue_id` and order by `(run_at, job_id)`. | The logical queue scope can span physical destinations or require several pages. If a result needs a field absent from the index, fetch it by the projected base key. |

Use the index to select candidate jobs. Claim a job through the authoritative record with a conditional update or a suitable transaction. A delayed candidate may already have been claimed by another worker.

Placement determines routing. The update and visibility contract comes from the engine. A DynamoDB global secondary index (GSI) is maintained asynchronously. Spanner can update a globally routed index in the same transaction as its row, with additional coordination when the writes span splits. Even with atomic maintenance, an older snapshot sees older data. [DynamoDB GSI synchronization](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html#GSI.DataSync) · [Spanner secondary indexes](https://docs.cloud.google.com/spanner/docs/secondary-indexes)

Estimate the traffic that changes entries in a hot queue. Suppose that queue sees 6,000 index entry changes/s and a load test supports 1,200/s for one index group at the target latency. Eight stable groups using `hash(job_id) mod 8` average 750 changes/s each under uniform distribution. Test skew and physical capacity. Maintain each job's route on retry. A queue-wide read now asks up to eight logical groups for due candidates and merges them. Adding a date bucket can bound history, while jobs due in the same interval can still concentrate on it. Include overdue intervals if they remain eligible. Choose the distributed index only if the measured read savings justify its maintenance and merge. [Indexes, Copies, and Caches](02-indexes-copies-and-caches.md)

## 2. Building the index on a live table

Assume the scheduler currently uses one PostgreSQL 18 table named `public.jobs`. A regular `CREATE INDEX` takes a `SHARE` lock on the table, which lets ordinary reads run and blocks writes. On a busy table, budget a concurrent build and check free disk, I/O, write-ahead log (WAL) volume, and replica lag. Keep the current worker query available until the new path has passed checks.

```sql
CREATE INDEX CONCURRENTLY jobs_pending_by_run_at
  ON public.jobs (run_at, job_id)
  WHERE status = 'pending';
```

Run this outside a transaction block. Ordinary inserts, updates, and deletes can continue during a concurrent build. The build still consumes resources, waits at several stages, and can conflict with other schema work. PostgreSQL allows one concurrent build per table at a time. [PostgreSQL CREATE INDEX](https://www.postgresql.org/docs/18/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY) · [PostgreSQL table lock modes](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-TABLES)

| Build stage | What PostgreSQL is doing | What to check |
|---|---|---|
| Register and start the first scan | Enters the index in the catalog as invalid and waits for relevant writers before building it. | In `waiting for writers before build`, check the current locker. In `building index`, check scan progress and foreground load. |
| Start maintenance and validate | After the initial build commits, ordinary writes maintain the new index. PostgreSQL waits for relevant writers before validation, then scans the index and table to find missing entries. | Check `waiting for writers before validation` separately from validation scanning or sorting. |
| Finish visibility checks | Waits for older relevant snapshots after validation before marking the index valid. | In `waiting for old snapshots`, check the reported locker and its transaction. |
| Verify after success | The planner can consider the valid index when it is safe for the query's snapshot. | Confirm catalog flags and compare plans with representative worker parameters and write latency. |

Observe the active phase from another session.

```sql
SELECT pid, phase, blocks_done, blocks_total,
       lockers_done, lockers_total, current_locker_pid
FROM pg_stat_progress_create_index
WHERE relid = 'public.jobs'::regclass;
```

A long runtime alone does not identify the blocker. If the command is waiting, inspect the reported session and understand its workload before deciding how to proceed. If it is scanning, compare its progress and I/O with the foreground latency budget. [PostgreSQL index-build progress](https://www.postgresql.org/docs/18/progress-reporting.html#CREATE-INDEX-PROGRESS-REPORTING)

### Recovering a failed or canceled build

Check the catalog if the build fails or is canceled.

```sql
SELECT indexrelid::regclass AS index_name, indisready, indisvalid, indisunique
FROM pg_index
WHERE indrelid = 'public.jobs'::regclass;
```

`indisvalid = false` keeps an index out of ordinary query planning. `indisready = true` means changes maintain it. A failure early in the build can leave both flags false. A later failure can leave it ready for writes and invalid for queries.

For a live `CREATE UNIQUE INDEX CONCURRENTLY`, duplicate writes can fail once the second scan begins. A failure during validation can leave the invalid index enforcing its uniqueness rule for incoming changes, even though the complete table has yet to pass validation. Before cleanup, inspect the build error, duplicates under the exact indexed key and predicate, dependent objects, and the write invariant the index was intended to enforce. Preserve any existing valid enforcement or establish a protected retry plan. After resolving the failure, drop the failed standalone index and retry, or use a supported concurrent reindex path. Confirm the replacement is both ready and valid and verify the real query plan. [PostgreSQL index catalog](https://www.postgresql.org/docs/18/catalog-pg-index.html) · [PostgreSQL concurrent unique builds](https://www.postgresql.org/docs/18/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY)

### Building a managed index or a separate read projection

For a DynamoDB GSI on an existing table, request the index with `UpdateTable`. DynamoDB allocates the structure, backfills eligible items, and handles updates during the build. Observe `OnlineIndexPercentageProgress`, source write throttling and the skew of the indexed keys. Wait for `ACTIVE`, check representative rows and queries, and then shift the read path within its freshness contract. For a sparse pending-job GSI, populate the required index key attributes while a job is pending and remove them when it completes. Validate against that membership rule. [DynamoDB online GSI operations](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.OnlineOps.html)

If the pending-job view lives in a separate store operated by the application, use the rebuild from chapter 06. Pair a source snapshot with retained committed changes, and protect backfill and live writes with source versions and delete markers. A job completed during the backfill may need to be removed from the new view even if its older pending row arrives later. Verify coverage and contiguous applied progress, compare at the same source version, and keep the old route available while the new one is rolled out. [Denormalization](06-denormalization.md)

## 3. Diagnosing index growth

The scheduler's partial index can remain large after the pending queue shrinks. A completed job's old row version may still have an entry until cleanup. Removing entries can free room on existing B-tree pages. An empty page may eventually become reusable. The relation file can keep its allocated size even though later inserts can use some of that space. InnoDB can attempt to merge an underfilled leaf with a neighbor using a configurable threshold. The amount of available neighbor space affects whether it succeeds. [PostgreSQL B-tree maintenance](https://www.postgresql.org/docs/18/btree.html#BTREE-IMPLEMENTATION) · [InnoDB merge thresholds](https://dev.mysql.com/doc/refman/8.4/en/index-page-merge-threshold.html)

Compare index size, expected live entries, leaf density, and the page reads and latency of the same queue query over time. A wide payload, deliberately chosen fill factor, or recent split pattern can explain low density or increased size. Check whether long-running snapshots or limited vacuum progress keep old versions around. For a PostgreSQL B-tree, `pg_relation_size` gives allocated relation bytes. The optional `pgstattuple` extension's `pgstatindex` can measure leaf density, with read cost for scanning the index. [PostgreSQL pgstattuple](https://www.postgresql.org/docs/18/pgstattuple.html)

Use a rebuild when the expected improvement in space or reads justifies its cost. `REINDEX INDEX CONCURRENTLY` builds a replacement while the original is needed, so allow temporary space for both, I/O and WAL, and monitor replication and request latency. Define a stop threshold from those budgets. If the incident is rising `Heap Fetches` on a covered query, check the visibility conditions from chapter 08 before concluding the index itself is too large. [PostgreSQL REINDEX](https://www.postgresql.org/docs/18/sql-reindex.html) · [Composite and Covering Indexes](08-composite-and-covering-indexes.md)

## 4. Auditing and retiring an index

Start with a candidate. A legacy full index on `(run_at)` might show zero scans on the primary after the pending-job index is deployed. That observation covers one node and collection period. A recovery report on a read replica may still use it, and the new partial index cannot retrieve completed jobs on its own.

```sql
SELECT indexrelid::regclass AS index_name, idx_scan, last_idx_scan,
       pg_size_pretty(pg_relation_size(indexrelid)) AS index_size
FROM pg_stat_user_indexes
WHERE relid = 'public.jobs'::regclass
ORDER BY pg_relation_size(indexrelid) DESC;
```

Gather usage on every node that serves reads. Track resets and failovers, and cover periodic jobs and known incident queries. A clean PostgreSQL shutdown can preserve statistics, so use measured observation windows and reset history. Read the important query plans as well as the counters. [PostgreSQL index usage and statistics retention](https://www.postgresql.org/docs/18/monitoring-stats.html)

Compare exact index definitions. A full `(run_at, job_id)` index can serve some reads on `run_at`, while a narrower index may be cheaper to scan. The two can differ in sort direction, predicate, included columns, operator rules, collation, or uniqueness. Check constraints and dependencies. An index on referencing foreign-key columns can speed parent deletes or updates even when the constraint does not formally depend on that index. A unique index can enforce a business rule with little observed read use.

Rehearse the change with representative traffic on a writable clone. MySQL can make eligible indexes invisible to ordinary optimizer use and restore visibility if a regression appears. An invisible index remains write-maintained and still enforces its uniqueness rule. That trial measures the effect on query plans; estimate write and storage savings separately. [MySQL invisible indexes](https://dev.mysql.com/doc/refman/8.4/en/invisible-indexes.html)

For a PostgreSQL standalone index, `DROP INDEX CONCURRENTLY` can let ordinary reads and writes continue while it waits for conflicting transactions. It must run outside a transaction block, handles one index at a time, and cannot use `CASCADE`, remove a constraint-backed index, or drop a partitioned index. Save the exact definition and establish how long reconstruction takes under load. After the drop, restoring the path requires rebuilding it. Change one index at a time and watch the real workloads that depended on it. [PostgreSQL DROP INDEX](https://www.postgresql.org/docs/18/sql-dropindex.html)

## Incidents

### The build reaches validation and new inserts report duplicate keys

<details><summary>Check the index and the rule it currently enforces</summary>Compare the build phase, error, and catalog flags. Concurrent unique validation can enforce new writes before the index is valid for reads. If it fails, determine which checks are now active and how you will preserve the intended invariant before cleaning up the index.</details>

### The base table has spare capacity but updates are throttled

<details><summary>Inspect the resource and throttle reason</summary>Check whether the resource is the new GSI. A key-range throttle can remain even when aggregate capacity is available. Inspect participating writes and key skew. If the build is still active, monitor backfill and ordinary write latency together before choosing a capacity or placement change.</details>

### A report times out after an index retirement

<details><summary>Compare its old and new plans</summary>Look for node-specific or periodic use that the audit missed. Restore the saved index if rebuilding fits the incident response, or use an existing compatible path while it builds. Include the report cycle and the affected node in future observation windows.</details>

## Interview Use

| Decision | Evidence to present |
|---|---|
| Add an index | Build phases, effect on writes, capacity budget, and checks before serving reads. |
| Keep a cross-shard path | Its route, missing fields, maintenance guarantee, and hot-group read and write cost. |
| Rebuild or retire | Measured page work or usage, constraint role, and the duration and cost of recovery. |

## Related Notes

An index changes how rows are found. Whether a report counts orders, lines, or joined rows depends on the SQL itself. The next chapter traces that work at query level. [SQL Queries](11-sql-queries.md)

- [Index Types](09-index-types.md) starts from the predicates each structure serves.
- [Index Fundamentals](07-index-fundamentals.md) describes plan choice and estimate error.
- [Denormalization](06-denormalization.md) develops snapshot and replay validation for external projections.
