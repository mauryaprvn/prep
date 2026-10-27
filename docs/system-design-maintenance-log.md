# System Design Maintenance Log

Log for the scheduled review of `markdown/system-design/`. One tutorial per run. Use it to pick the next file: prefer tutorials with no row, then the oldest review date. Skip a reviewed tutorial unless its current SHA-256 (first 16 hex characters) differs from the "after" fingerprint below.

Excluded from selection: `index.md`, `AGENTS.md`, `*/00-overview.md`, `11-drills/`, `12-curriculum/`, generated `*-preview.html`. `01-request-path/` was rewritten on 2026-10-23; review it only after the other groups have rows.

## Reviews

| Date | File | Fingerprint before → after | Summary |
|---|---|---|---|
| 2026-10-25 | `03-data-modeling/01-data-modeling-and-key-design.md` | `907557ebd558af68` → `ae1cc369469cc0e6` | Restructured to the 12-section foundation shape; 9 SVGs fixed or redrawn; 20 technical corrections |
| 2026-10-26 | `03-data-modeling/02-normalization-and-denormalization.md` | `c24b442711527a5b` → `720c4a9a209f7072` | Restructured to the 12-section foundation shape; 4 new SVGs; 9 technical corrections |

## 2026-10-25: `03-data-modeling/01-data-modeling-and-key-design.md`

Selection: random pick after the Argo note (below) was skipped at the user's request; no tutorial had a review row.

Assets fingerprint (all SVGs in `assets/data-modeling-and-key-design/`, concatenated in name order): `4169d196ff73d17d`.

### Improvements

- Restructured from an essay into the 12-section foundation shape (`markdown/system-design/AGENTS.md`). Added a numeric problem statement (scatter-gather tail: `0.99^64 = 0.53`), an Alternatives table, Logical vs Physical, Failure Modes with detection signals, What This Does Not Solve (with fail-open/fail-closed lists), Numbers with sourced constants, and a Sources list.
- Kept all eight product key designs, the 20 interviewer questions (plus the one that was merged), the 20 practice sketches, the decision trees, and the cheat sheet.
- Removed fabricated first-person experience ("failures I have watched"), metaphors, and pep-talk sections.
- Updated stale section references in `03-index-design.md` and a wrong "Consistent Hashing" link in `09-specialized-structures/01-bloom-filters.md`, which pointed at this note.

### Technical corrections

- Multi-tenancy: `PRIMARY KEY (tenant_id, document_id)` does not reject `WHERE document_id = ?` in SQL; the old text and figure 09 said it did. Rewrote the section and redrew figure 09 with three layers: application filter, tenant-required data-access layer (and key-only APIs in DynamoDB/Cassandra), and Postgres row-level security.
- Partition key: `(tenant_id, user_id)` as a composite hash partition key spreads a tenant over the cluster; the old text and figure 05 claimed both per-tenant locality and spread, and that it "localizes noisy-neighbor damage". Added the hash-versus-range distinction. Same fix for Slack's `(workspace_id, channel_id)` ("keeps a workspace co-located").
- Figure 05 "move load to write" box contradicted the timeline example (celebrities use fan-out on read). Replaced with "replicate a hot read key"; prose now points to the timeline example for the limit.
- HyperLogLog counts distinct items, not totals; it was listed as a view counter. Separated HLL (distinct) from Count-Min (per-key frequency).
- Postgres GIN on `tsvector` is an inverted index; the old text said Postgres cannot do search with any index.
- Online migration order in the interviewer-question list was add, backfill, dual-write; dual-write must start before backfill. Figure 08 and text said every step is reversible; step 6 (drop) is not.
- Fixed-window rate limiter: old text said about 1% precision loss; the boundary case allows 2x the limit.
- Seat hold conditional write only matched `state = 'available'`, contradicting the read-time treatment of expired holds; added `OR (state = 'held' AND held_until < now())`.
- Write-through was called "strong"; the two writes are not atomic.
- "Use unguessable IDs (ULID, UUIDv7)" now carries RFC 9562 section 8: UUIDs must not be treated as hard to guess or as capabilities; UUIDv7/ULID reveal creation time.
- Index build: `CREATE INDEX CONCURRENTLY` replaces "dual-writes for any index on a 10 TB table"; dual-write and backfill kept for cross-store projections. Added the `INVALID` index failure.
- Index staleness: GSIs in DynamoDB are asynchronous; Postgres/MySQL/Spanner/CockroachDB secondary indexes are transactional. Old text said "in a distributed store, a GSI is asynchronously updated" without the distinction.
- Region in the key routes requests but does not place data; placement needs per-region deployments or features such as CockroachDB `REGIONAL BY ROW`.
- Adding a column: added the `ACCESS EXCLUSIVE` lock queue risk and `lock_timeout`; rename is instant DDL but breaks running app versions.
- Elasticsearch shard size: "under about 50 GB" became Elastic's 10 to 50 GB and about 200M documents.
- Hierarchy table: adjacency list subtree read is one recursive CTE in SQL; closure-table insert is depth + 1 rows (was "expensive").
- Consistency spectrum mixed linearizable and serializable on one line; separated and noted they are different guarantees.
- URL shortener: added base62 length math (Snowflake needs 11 characters) and the 301-vs-302 analytics trade-off.
- Payments: added processor-side idempotency key and request-parameter hash (Stripe behavior verified), and key retention.
- Search projection: added version-checked (external version) updates to stop an old edit resurrecting a deleted message.

### Verification sources (opened this run)

- RFC 9562 text (via the IETF uuidrev working-group repository on GitHub): section 8 security considerations, UUIDv7 layout, index locality.
- PostgreSQL docs source (`postgres/postgres` on GitHub, `doc/src/sgml`): `ALTER TABLE` notes, `CREATE INDEX CONCURRENTLY`, `LIMIT`/`OFFSET`, row security, text search GIN.
- Amazon DynamoDB developer guide source (`awsdocs/amazon-dynamodb-developer-guide`, archived 2023): GSI propagation and throttling, GSI key-change cost, LSI 10 GB and consistent reads, 400 KB items, 3,000 RCU / 1,000 WCU per partition and single-item isolation, TTL deletion delay, Contributor Insights.
- Apache Cassandra docs source: `ALLOW FILTERING`; `cassandra.yaml` `partition_size_warn_threshold`.
- Redis docs source (`redis/docs`): HyperLogLog 12 KB and 0.81% error; Count-Min Sketch over-counting.
- Web search results pointing to Elastic "Size your shards" and Stripe "Idempotent requests"; MSR-TR-2006-45 "To BLOB or Not To BLOB" (256 KB / 1 MB finding).
- Direct fetches of docs.aws.amazon.com, postgresql.org, rfc-editor.org, elastic.co, and stripe.com were blocked by the session's network policy; GitHub sources were used instead.

### Unresolved

- The note is 1,423 lines (about 1,010 non-blank), above the ~1,200-line guideline. Candidate split: move "Key designs for eight products" (about 370 lines) into its own note in `03-data-modeling/` and link it. Not done, because it changes the note set and `index.md`; needs the owner's decision.
- The DynamoDB numbers come from the archived GitHub copy of the developer guide (2023). Recheck GSI quota (20) and TTL timing against current AWS docs when network access allows.
- The preview generator renders `*Designing Data-Intensive Applications*` with literal asterisks (the hyphen inside the emphasis seems to break its parser). Typora renders it correctly. Generator issue, not a note issue.
- Figure 04 (storage map) places families on a vague "write pattern" y-axis. The subtitle now says placement is approximate; a redraw with a meaningful second axis would be better.
- Figure 01 has small arrow-on-text overlaps between steps 1-4 and 6-9 (pre-existing).

### Skipped by request: `10-problems/12-workflow-engine-argo-flavor.md` (fingerprint `8f61d8b68e2559d5`, not edited)

Selected first, then skipped at the user's request before any edit. Findings from the partial read, for a later run:

Not verified against sources yet.

- Reconcile loop says each pass LISTs Pods from the API server; the controller reads Pods from an informer cache.
- Says the wait container reports results through Pod status; v3.4+ uses `WorkflowTaskResult` objects.
- "Emissary wraps your command as PID 1": `argoexec emissary` is PID 1 and runs the user command as a child.
- `generateName` makes client retries create duplicate workflows; "no outbox required" needs qualifying.
- Example uses `workflow.parameters.node-pools`, which is not declared.
- `instanceID` can split controllers inside one namespace; the note says a namespace cannot be split.
- Exit handler runs on success too; compensation needs a `when` on workflow status.
- Note does not follow the 13 bucket beats or S1 to S5; uses metaphors ("tape recorder", "thermostat") and a sound-bites section.

## 2026-10-26: `03-data-modeling/02-normalization-and-denormalization.md`

Selection: random pick among the 40 tutorials outside `01-request-path/`; no tutorial had a review row.

### Improvements

- Restructured into the 12 numbered sections required by `markdown/system-design/AGENTS.md`. All original content kept: receipt example, functional dependencies, keys, grain, three anomalies, 1NF to 5NF, lossless and dependency-preserving splits, safe vs dangerous copies, source of truth, the view contract, the four technique families, propagation costs, NoSQL comparison, OLTP vs analytics, failure modes, rebuild steps, and the five applied systems (moved to section 10).
- Added figures in `assets/normalization-and-denormalization/`: `01-fact-ownership.svg` (keys, dependencies, snapshot copy), `02-copy-maintenance.svg` (who maintains a copy, lag window), `03-derived-view-pipeline.svg` (outbox, log, projector checks, lag and drift metrics, crash points), `04-rebuild-timeline.svg` (live-first rebuild and the version-check race). Rendered with Chromium and inspected.
- Added section 9 with worked numbers (join cost, write amplification, fan-out time, lag catch-up, rebuild time), all labelled as illustrative assumptions.
- Added a logical-vs-physical table, a technique trade-off table, fail-open/fail-closed table, SCD Type 1 vs Type 2, and a "detect with" column for every failure mode.
- Removed em dashes, bold rule lines (now GitHub alerts), and unsupported claims ("every receipt in the world", "999 rows out of 1000").

### Corrections

1. Update anomaly: the note said one `UPDATE` can time out after changing some rows. A single SQL statement is atomic. Rewritten with the real divergence paths: batched backfill jobs, stale-cache inserts racing the rename, copies in stores without multi-row transactions.
2. BCNF example `room_bookings(student, subject, room)` was self-contradictory (with `subject → room` and `{room, subject} → student`, `subject` becomes a key). Replaced with the standard `(student, subject, teacher)` example, including the lost dependency after decomposition.
3. "3NF always produces a dependency-preserving decomposition" changed to: a lossless, dependency-preserving 3NF decomposition always exists (not every 3NF decomposition has it).
4. 2NF: "only applies when the primary key is composite" changed to any composite candidate key.
5. 5NF description ("knowing any pair does not determine the third") replaced with the cyclic business rule that creates the join dependency.
6. Arithmetic: read-model row for `O-1001` listed 2 lines with total $70 (actual $50) while the order has 3 lines totalling $90. Fixed in both tables; `fact_sales` and `dim_product` now include `O-1001`'s third line and the `Carbon Spike` product.
7. Timestamp `14:22 PM` fixed to `2:22 PM`.
8. Rebuild order: "backfill, then start live projection from a checkpoint" could miss changes made during the backfill. Changed to start live projection first and record the position, matching `08-async/03-derived-data-failure-modes.md`.
9. Covering index "never touches the table": added the PostgreSQL visibility-map caveat. NoSQL "three separate writes can partially succeed": added DynamoDB LSI/GSI behaviour, `TransactWriteItems`, and Cassandra logged batches. Idempotent projector: the dedupe record must commit with the upsert.

### Verification sources

Direct page fetches were blocked in this environment (DNS/proxy refused every documentation host). Claims were checked against search-engine excerpts that quote these pages; the pages themselves were not opened:

- PostgreSQL docs, `REFRESH MATERIALIZED VIEW` (full replacement; `CONCURRENTLY` needs a unique index on plain columns with no `WHERE` clause; one refresh at a time).
- PostgreSQL docs, index-only scans and `CREATE INDEX ... INCLUDE`; depesz, "Waiting for PostgreSQL 11 – Indexes with INCLUDE columns".
- AWS DynamoDB docs: transactions (`TransactWriteItems` up to 100 actions, all or nothing; GSIs and streams updated after the commit) and read consistency (GSI reads eventually consistent only).
- DataStax CQL reference, `BATCH` (logged batch atomic; isolated only within one partition; batch log on two other nodes).
- University course notes on normalization (student/advisor/department and student/teacher/subject cases; existence of a lossless dependency-preserving 3NF decomposition).
- Kimball Group pages on SCD Type 1 and Type 2 (new row, new surrogate key, effective/expiry dates, current flag).
- GeeksforGeeks, "What is PJNF" (join dependency example), used as a supplementary source only.
- ZIP-code articles (geopostcodes, mapofzipcodes) for the note that ZIP codes can span several place names.

*Designing Data-Intensive Applications* was not cited: the book could not be opened in this run.

### Unresolved

- Re-check the vendor claims against the official pages directly when network access allows.
- The note is 1,243 lines, slightly above the ~1,200 guideline. A split candidate if it grows: move section 10's five applied systems into a separate note or into the matching `10-problems/` notes.
- `01-data-modeling-and-key-design.md` has a "Denormalization Is A Decision" section that overlaps section 4 here; review both together on that note's turn.
  (2026-10-27) Step 10 of the key-design note keeps a summary of denormalization costs and links to this note for the detail; no further change made.
