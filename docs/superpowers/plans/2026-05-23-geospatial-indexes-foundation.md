# Geospatial Indexes Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create an isolated F13 foundation note that teaches staff-level HLD tradeoffs for Geohash, quadtree, S2, and H3.

**Architecture:** The Markdown note is the source of truth. Note-scoped SVG assets live beside the foundation content under `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/`. The foundation index links F13 to the new note, but no bucket notes or PDF/HTML previews are changed in this pass.

**Tech Stack:** Markdown, handcrafted SVG, shell verification with `rg`, `test`, and `git diff`.

---

## File Structure

- Create `markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md`: the F13 comparative foundation note.
- Modify `markdown/system-design/foundations/index.md`: link F13 to the new foundation note.
- Create `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/continuous-discrete-filter.svg`: candidate-generation mental model.
- Create `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/geohash-boundary-trap.svg`: prefix-boundary miss and neighbor expansion.
- Create `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/quadtree-adaptive-density.svg`: adaptive subdivision under skew.
- Create `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/s2-vs-h3-intuition.svg`: spherical covering versus hex-ring proximity.
- Create `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/workload-decision-map.svg`: workload-to-index decision map.

## Task 1: Create Note-Scoped Asset Directory

**Files:**
- Create directory: `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/`

- [ ] **Step 1: Create the asset directory**

Run:

```bash
mkdir -p markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3
```

Expected: command succeeds with no output.

- [ ] **Step 2: Verify the directory exists**

Run:

```bash
test -d markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3
```

Expected: command exits successfully with no output.

## Task 2: Add Candidate-Generation Visuals

**Files:**
- Create: `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/continuous-discrete-filter.svg`
- Create: `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/geohash-boundary-trap.svg`

- [ ] **Step 1: Create `continuous-discrete-filter.svg`**

Use a handcrafted SVG with these exact teaching elements:

- Title: `Spatial Index = Candidate Generation`
- Left panel: continuous points with a circular query radius.
- Middle panel: grid cells selected as candidates.
- Right panel: exact-distance filter where one candidate outside the circle is rejected.
- Labels: `coordinates`, `cell candidates`, `exact filter`.

The SVG must include an accessible `<title>` and `<desc>`, use a `viewBox`, and avoid external fonts or linked assets.

- [ ] **Step 2: Create `geohash-boundary-trap.svg`**

Use a handcrafted SVG with these exact teaching elements:

- Title: `Geohash Boundary Trap`
- A grid split by a bold prefix boundary.
- Two points close to each other but on opposite sides of the boundary.
- A naive prefix lookup highlighting only one side.
- A neighbor expansion highlighting adjacent prefixes.
- Labels: `same prefix search`, `nearby point missed`, `query neighbors too`.

The SVG must include an accessible `<title>` and `<desc>`, use a `viewBox`, and avoid external fonts or linked assets.

- [ ] **Step 3: Verify both SVG files exist**

Run:

```bash
test -f markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/continuous-discrete-filter.svg
```

Expected: command exits successfully with no output.

Run:

```bash
test -f markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/geohash-boundary-trap.svg
```

Expected: command exits successfully with no output.

## Task 3: Add Structure-Comparison Visuals

**Files:**
- Create: `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/quadtree-adaptive-density.svg`
- Create: `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/s2-vs-h3-intuition.svg`
- Create: `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/workload-decision-map.svg`

- [ ] **Step 1: Create `quadtree-adaptive-density.svg`**

Use a handcrafted SVG with these exact teaching elements:

- Title: `Quadtree Adapts To Density`
- Sparse area with large cells.
- Dense downtown area with repeated subdivision.
- A moving-object update arrow that crosses several cells.
- Labels: `sparse = shallow`, `dense = deep`, `updates can trigger churn`.

- [ ] **Step 2: Create `s2-vs-h3-intuition.svg`**

Use a handcrafted SVG with these exact teaching elements:

- Title: `S2 Covers Regions, H3 Expands Rings`
- Left side: square-ish hierarchical cells covering an irregular polygon, labeled `S2 region covering`.
- Right side: center hex with first and second ring cells, labeled `H3 grid disk / k-ring`.
- Caption: `Both produce candidates. Exact geometry still filters.`

- [ ] **Step 3: Create `workload-decision-map.svg`**

Use a handcrafted SVG with these exact teaching elements:

- Title: `Choose By Access Pattern`
- Six workload nodes: `live proximity`, `nearby POI`, `geofencing`, `polygon search`, `heatmaps`, `static membership`.
- Four index-family nodes: `H3`, `Geohash`, `S2`, `Quadtree`.
- Edges showing the intended first-choice mapping:
  - `live proximity` to `H3`
  - `nearby POI` to `Geohash` and `H3`
  - `geofencing` to `S2`
  - `polygon search` to `S2`
  - `heatmaps` to `H3` and `Geohash`
  - `static membership` to `S2`
  - `highly skewed local data` callout to `Quadtree`

- [ ] **Step 4: Verify all structure-comparison SVGs exist**

Run:

```bash
test -f markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/quadtree-adaptive-density.svg
```

Expected: command exits successfully with no output.

Run:

```bash
test -f markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/s2-vs-h3-intuition.svg
```

Expected: command exits successfully with no output.

Run:

```bash
test -f markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/workload-decision-map.svg
```

Expected: command exits successfully with no output.

## Task 4: Draft The Foundation Note

**Files:**
- Create: `markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md`

- [ ] **Step 1: Create the Markdown note with the approved structure**

Write the note with these required sections in this order:

```markdown
# Geospatial Indexes: Geohash, Quadtree, S2, And H3

Audience: staff-level system design interviews
Curriculum node: F13, Geohash / quadtree / S2 / H3
Prerequisite: F2, key and index design
Goal: choose a spatial index by access pattern, not by memorized favorite.

## 1. Interview Trap: "Nearby" Is Not One Query
## 2. The Shared Mental Model
## 3. Fast Comparison
## 4. Geohash: Prefix Locality With Boundary Debt
## 5. Quadtree: Adaptive Space Partitioning
## 6. S2: Spherical Region Covering
## 7. H3: Hexagonal Proximity Grid
## 8. HLD Decision Framework
## 9. Failure Modes
## 10. Staff Interview Script
## 11. Practice Drills
```

Use the five SVGs with relative links:

```markdown
![Spatial indexes produce candidates, then exact filtering decides the answer](assets/geospatial-indexes-geohash-quadtree-s2-h3/continuous-discrete-filter.svg)
![Geohash boundary trap](assets/geospatial-indexes-geohash-quadtree-s2-h3/geohash-boundary-trap.svg)
![Quadtree adaptive density](assets/geospatial-indexes-geohash-quadtree-s2-h3/quadtree-adaptive-density.svg)
![S2 region covering versus H3 ring expansion](assets/geospatial-indexes-geohash-quadtree-s2-h3/s2-vs-h3-intuition.svg)
![Workload decision map for spatial indexes](assets/geospatial-indexes-geohash-quadtree-s2-h3/workload-decision-map.svg)
```

- [ ] **Step 2: Include the required comparison table**

The table must compare these columns:

```markdown
| Index family | Best access pattern | Write behavior | Boundary behavior | Sharding fit | Main failure mode |
| --- | --- | --- | --- | --- | --- |
```

Rows must cover `Geohash`, `Quadtree`, `S2`, and `H3`.

- [ ] **Step 3: Include the required staff-level truth**

The note must include this sentence exactly once:

```markdown
A spatial index is not the answer. It is a candidate-generation strategy.
```

- [ ] **Step 4: Include workload choices with concrete recommendations**

The HLD decision section must include these recommendations:

```markdown
| Workload | First choice | Why | What to say out loud |
| --- | --- | --- | --- |
| Live driver/rider matching | H3 or fixed cell grid | Predictable writes and ring expansion | Freshness and offer consistency are outside the index. |
| Nearby restaurants or POI | Geohash or H3 | Mostly static points, cheap prefix/cell lookup | Always query neighboring cells and exact-filter distance. |
| Delivery geofencing | S2 or spatial database | Region containment matters more than nearest-neighbor rings | Covering cells produce candidates, not legal truth. |
| Polygon map search | S2 or R-tree/PostGIS | Irregular regions and ad hoc geometry dominate | Use the spatial engine when query variety matters. |
| Analytics heatmaps | H3 or Geohash | Aggregation by cell is the product | Resolution choice changes the story users see. |
| Highly skewed local density | Quadtree | Adaptive subdivision can reduce overfetch | Mutable trees are harder under high write rates. |
```

- [ ] **Step 5: Verify the note exists**

Run:

```bash
test -f markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md
```

Expected: command exits successfully with no output.

## Task 5: Link F13 From The Foundation Index

**Files:**
- Modify: `markdown/system-design/foundations/index.md`

- [ ] **Step 1: Update the F13 line**

Change the F13 line from:

```markdown
- [F13] Geohash / quadtree / S2 / H3 - depends: F2
```

to:

```markdown
- [F13] Geohash / quadtree / S2 / H3 - depends: F2 - [Geospatial Indexes: Geohash, Quadtree, S2, And H3](geospatial-indexes-geohash-quadtree-s2-h3.md)
```

- [ ] **Step 2: Verify the index link**

Run:

```bash
rg -n "Geospatial Indexes: Geohash, Quadtree, S2, And H3" markdown/system-design/foundations/index.md
```

Expected output includes the F13 line with `geospatial-indexes-geohash-quadtree-s2-h3.md`.

## Task 6: Verify Links, Scope, And Content Quality

**Files:**
- Verify: `markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md`
- Verify: `markdown/system-design/foundations/index.md`
- Verify: `markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/*.svg`

- [ ] **Step 1: Check for unresolved placeholders**

Run:

```bash
rg -n 'TB[D]|TO ?DO|FIX ?ME|\?\?' markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3
```

Expected: no matches.

- [ ] **Step 2: Check for overclaiming**

Run:

```bash
rg -n "always best|universally best|use H3 for everything|H3 is always" markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md
```

Expected: no matches.

- [ ] **Step 3: Check SVG references in Markdown**

Run:

```bash
rg -o "assets/geospatial-indexes-geohash-quadtree-s2-h3/[^)]+" markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md
```

Expected output includes all five SVG paths:

```text
assets/geospatial-indexes-geohash-quadtree-s2-h3/continuous-discrete-filter.svg
assets/geospatial-indexes-geohash-quadtree-s2-h3/geohash-boundary-trap.svg
assets/geospatial-indexes-geohash-quadtree-s2-h3/quadtree-adaptive-density.svg
assets/geospatial-indexes-geohash-quadtree-s2-h3/s2-vs-h3-intuition.svg
assets/geospatial-indexes-geohash-quadtree-s2-h3/workload-decision-map.svg
```

- [ ] **Step 4: Verify referenced SVG files exist**

Run:

```bash
for f in continuous-discrete-filter.svg geohash-boundary-trap.svg quadtree-adaptive-density.svg s2-vs-h3-intuition.svg workload-decision-map.svg; do test -f "markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/$f"; done
```

Expected: command exits successfully with no output.

- [ ] **Step 5: Confirm no out-of-scope ride-matching edit**

Run:

```bash
git status --short
```

Expected output includes only the in-scope F13 implementation files plus any pre-existing untracked files that were already present before this task. The in-scope entries are:

```text
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/continuous-discrete-filter.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/geohash-boundary-trap.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/quadtree-adaptive-density.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/s2-vs-h3-intuition.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/workload-decision-map.svg
markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md
markdown/system-design/foundations/index.md
```

Pre-existing untracked files such as `markdown/system-design/foundations/database-storage-engines-sample.md` and `tmp/` may still appear in `git status`; they must not be staged or edited for this task.

## Task 7: Review Diff And Commit

**Files:**
- Stage: all files created or modified by Tasks 1-6.

- [ ] **Step 1: Review the full diff**

Run:

```bash
git diff -- markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md markdown/system-design/foundations/index.md markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3
```

Expected: diff shows only the new F13 note, the F13 index link, and the five SVGs.

- [ ] **Step 2: Stage only in-scope files**

Run:

```bash
git add markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md markdown/system-design/foundations/index.md markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3
```

Expected: command succeeds with no output.

- [ ] **Step 3: Verify staged files**

Run:

```bash
git diff --cached --name-only
```

Expected output:

```text
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/continuous-discrete-filter.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/geohash-boundary-trap.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/quadtree-adaptive-density.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/s2-vs-h3-intuition.svg
markdown/system-design/foundations/assets/geospatial-indexes-geohash-quadtree-s2-h3/workload-decision-map.svg
markdown/system-design/foundations/geospatial-indexes-geohash-quadtree-s2-h3.md
markdown/system-design/foundations/index.md
```

- [ ] **Step 4: Commit the implementation**

Run:

```bash
git commit -m "Add geospatial indexes foundation note"
```

Expected: commit succeeds and reports the seven staged files.
