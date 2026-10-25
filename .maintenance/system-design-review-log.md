# System Design Review Log

Maintenance log for the scheduled review of `markdown/system-design/`. One entry per run, newest first.

Selection rule: choose randomly among eligible tutorials (folders `01-` to `10-`, excluding `index.md`, `AGENTS.md`, `00-overview.md`, and `12-curriculum/`). Prefer files with no entry here, then the oldest entry. Skip a file whose entry is recent and whose fingerprint still matches.

Fingerprint: first 16 hex characters of `sha256sum` of the note after the review.

## Reviewed

| Date | File | Fingerprint after review | Fingerprint before | Assets fingerprint (all SVGs concatenated, sorted) |
|---|---|---|---|---|
| 2026-10-25 | `03-data-modeling/01-data-modeling-and-key-design.md` | `ae1cc369469cc0e6` | `907557ebd558af68` | `4169d196ff73d17d` |

## Skipped by request

| Date | File | Fingerprint | Note |
|---|---|---|---|
| 2026-10-25 | `10-problems/12-workflow-engine-argo-flavor.md` | `8f61d8b68e2559d5` | Selected first, then skipped at the user's request before any edit. Findings from the partial read are listed below for a later run. |

## 2026-10-25: `03-data-modeling/01-data-modeling-and-key-design.md`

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

## Partial findings: `10-problems/12-workflow-engine-argo-flavor.md` (not edited)

Read before the switch; not verified against sources yet.

- Reconcile loop says each pass LISTs Pods from the API server; the controller reads Pods from an informer cache.
- Says the wait container reports results through Pod status; v3.4+ uses `WorkflowTaskResult` objects.
- "Emissary wraps your command as PID 1": `argoexec emissary` is PID 1 and runs the user command as a child.
- `generateName` makes client retries create duplicate workflows; "no outbox required" needs qualifying.
- Example uses `workflow.parameters.node-pools`, which is not declared.
- `instanceID` can split controllers inside one namespace; the note says a namespace cannot be split.
- Exit handler runs on success too; compensation needs a `when` on workflow status.
- Note does not follow the 13 bucket beats or S1 to S5; uses metaphors ("tape recorder", "thermostat") and a sound-bites section.
