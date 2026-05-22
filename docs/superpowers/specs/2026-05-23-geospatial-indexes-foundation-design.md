# Geospatial Indexes Foundation Note Design

## Context

The system-design curriculum already defines F13 as "Geohash / quadtree / S2 / H3" with F2, key and index design, as its prerequisite. B3, geo-spatial / proximity, depends on F13. The repository also has a ride-matching bucket note with a practical geospatial-index section, so this new artifact should teach the reusable foundation rather than expanding the bucket.

The user chose a comparative foundation note, optimized as a hybrid: enough mechanics to defend HLD choices, but not a pure geometry or algorithm deep dive.

## Goal

Create an isolated F13 foundation note that teaches how to choose between Geohash, quadtree, S2, and H3 in staff-level HLD interviews.

The note should answer:

- What spatial access pattern is being served?
- What approximation does the index introduce?
- What candidate set does the index produce?
- What exact filtering is still required?
- What breaks under high write rate, hot cells, boundaries, distortion, stale moving objects, or shard crossings?

## Non-Goals

- Do not update the existing ride-matching HLD in this pass.
- Do not create a bucket note or apply the full 13 bucket beats.
- Do not create a PDF or HTML preview in the first pass.
- Do not turn the note into "H3 is always best."
- Do not deep dive into geodesy beyond what helps an HLD decision.

## Files To Touch

- `markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md`
- `markdown/system-design/foundations/index.md`
- `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/*.svg`

No other files should be edited unless implementation discovers a direct link or consistency issue in the foundation index.

## Content Architecture

The note should follow this structure:

1. Interview Trap
   Explain why "nearby search" is not one problem. Split it into point-radius lookup, K-nearest candidate generation, polygon or region containment, and dynamic moving-object indexing.

2. Mental Model
   Explain the shared abstraction: convert continuous Earth coordinates into discrete cells or bounding regions, use the index to get candidates cheaply, then run exact geometry or distance filtering.

3. Comparison Table
   Compare Geohash, quadtree, S2, and H3 across read pattern, write pattern, boundary behavior, hierarchy, sharding fit, hot spot behavior, and best use case.

4. Mechanics Beats
   Cover each index family compactly:

   - Geohash: prefix grid, Z-order locality, range-prefix usefulness, boundary trap.
   - Quadtree: adaptive subdivision, density sensitivity, mutable-tree cost.
   - S2: spherical cell hierarchy, region covering, polygon and containment fit.
   - H3: hexagonal cell grid, grid disk or k-ring expansion, proximity fit, hierarchy caveat.

5. HLD Decision Framework
   Map workloads to choices:

   - Live driver or rider matching.
   - Nearby restaurants or points of interest.
   - Delivery geofencing.
   - Map/search polygon covering.
   - Analytics heatmaps.
   - Static region membership.

6. Failure Modes
   Include boundary misses, false positives, polar or projection distortion, hot cells, stale moving-object membership, shard crossing, rebuild/backfill, and exact-distance filtering.

7. Staff Interview Script
   Include a 90-second answer, a decision checklist, and drill prompts.

## Visual Plan

Create note-scoped SVGs under:

`markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/`

Planned visuals:

- Continuous to discrete to filter: coordinates become cells, cells produce candidates, exact distance filters the answer.
- Geohash boundary trap: two nearby points split by a prefix boundary, plus neighbor-prefix expansion.
- Quadtree adaptive density: sparse cells stay large and dense cells subdivide.
- S2 versus H3 shape intuition: spherical cell covering versus hex-ring proximity expansion.
- Decision map: workload to index family.

Handmade SVGs are preferred because the teaching problem is spatial. Mermaid is not the right default for these diagrams.

## Quality Bar

The note should be concise enough for future review, but strong enough for staff-level interview defense. It should include definitions, mental models, tradeoffs, operational caveats, and practice prompts. It must avoid trivia-only comparisons.

The most important staff-level truth to preserve:

> A spatial index is not the answer. It is a candidate-generation strategy. The exactness, freshness, and ownership contracts live around it.

## Verification

Before completion:

- Confirm the Markdown file exists in the correct foundation path.
- Confirm `foundations/index.md` links F13 to the new note.
- Confirm all SVG asset links are relative and point to existing files.
- Scan for placeholders such as TBD or TODO.
- Scan for claims that imply any one index is universally best.

## Open Decisions Resolved

- Artifact type: foundation note, not bucket note.
- Style: comparative foundation note.
- Scope: isolated first pass with no ride-matching edits.
- Export: no PDF or HTML preview in the first pass.
