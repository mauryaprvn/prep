# System Design Maintenance Log

Log for the scheduled review of `markdown/system-design/`. One tutorial per run. Use it to pick the next file: prefer tutorials with no row, then the oldest review date. Skip a reviewed tutorial unless its current SHA-256 (first 16 hex characters) differs from the "after" fingerprint below.

Excluded from selection: `index.md`, `AGENTS.md`, `*/00-overview.md`, `11-drills/`, `12-curriculum/`, generated `*-preview.html`. `01-request-path/` was rewritten on 2026-10-23; review it only after the other groups have rows.

## Reviews

| Date | File | Fingerprint before → after | Summary |
|---|---|---|---|
| 2026-10-26 | `03-data-modeling/02-normalization-and-denormalization.md` | `c24b442711527a5b` → `720c4a9a209f7072` | Restructured to the 12-section foundation shape; 4 new SVGs; 9 technical corrections |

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
