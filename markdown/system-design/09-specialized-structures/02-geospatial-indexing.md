# Geospatial Indexing

> Part of [Data Structures for Scale](00-overview.md). This note covers the spatial-index family (Geohash, Quadtree, R-tree, S2, H3). All of them share one idea: the index does not answer the query. It generates a small candidate set, so that exact geometry is affordable.

## 1. The problem that forces the trade

You're matching riders to drivers. A request lands and you have one job, a million times a minute:

> *"Find the 20 nearest available drivers, in under 10 ms, while a million drivers move every second."*

The direct approach is a SQL query over a drivers table, where every driver has a `(lat, lng)`:

```sql
SELECT * FROM drivers
ORDER BY distance(location, :me) ASC
LIMIT 20;
```

This computes a great-circle distance against every driver on Earth and sorts them. The result is correct, but the query scans the whole table on the hottest path in the system.

The usual next step is "add an index." A normal B-tree index is one-dimensional: it orders rows along a single axis. Index `lat` and you can fetch everyone in a latitude band that crosses the whole planet, and you still have to scan that band for the right longitude. A composite `(lat, lng)` index is worse than it looks. It sorts by `lat` first, so once you have fixed a latitude band, the `lng` part cannot prune anything. "Near me" is a 2-D range query, and B-trees prune in one dimension only.

The whole field of spatial indexing exists to solve this mismatch. Every solution (sortable strings, recursive trees, bounding boxes, hexagons on a sphere) makes the same core trade:

```text
Give up      →   to win
  a little exactness    a 1-D, prunable, shardable key
  (a candidate set,         out of 2-D coordinates
   not the final answer)
```

You stop asking the index for the answer and ask it for a short list instead. The exact distance math still runs, but now on a few dozen candidates instead of a million rows. The part you have to defend in an interview is where the approximation can be wrong.

---

## 2. The shared mental model: candidates, then geometry

Before any specific structure, learn this picture. Every spatial index works in three stages:

![Continuous coordinates become a discrete cell, the cell plus neighbors yield a candidate set, and exact geometry filters it to the answer](assets/geospatial-indexing/01-pipeline.svg)

1. **Continuous → discrete.** Snap the infinitely precise `(lat, lng)` to a *cell*: a tile, a tree leaf, a bounding box, or a hexagon. This snap is the approximation. Every point in the same cell now shares an identifier.
2. **Cell → candidate set.** Look up everything indexed under your cell and under its neighbors. This is a cheap key lookup or a short range scan, with no distance math yet.
3. **Candidate set → answer.** Run the exact great-circle distance (or polygon containment) on the few dozen candidates, sort them, and take the top K.

The model fits in three lines:

```text
A spatial index is not the answer.
It is a candidate-generation strategy.
Exactness, freshness, and ownership live in the geometry around it.
```

Every structure below is a different way to do stages 1 and 2. The structures differ in cell shape, neighbor rule, and key format, and they trade off boundary behavior, hierarchy, write cost, and how cleanly the key shards. Stage 3 never goes away. If a design says the index returns the answer directly, it has skipped stage 3.

---

## 3. Space-filling curves: 2-D to 1-D

How do you get a single sortable key from two coordinates without losing the property you need, namely that points near each other in space stay near each other in the key?

The answer is a **space-filling curve**: a single line that visits every cell of a grid, so each cell gets a position along the line (one number) instead of a `(row, col)` pair. The naive curve reads the grid left to right, top to bottom (row-major order). It is a poor choice. Two cells stacked vertically are one full row-width apart in the ordering, so locality is lost.

The fix is a curve that recursively visits one quadrant fully before it moves on, so spatial neighbors usually stay close in the 1-D order. Geohash uses the **Z-order (Morton) curve**, and S2 uses the smoother **Hilbert curve**.

![Three panels: bisecting the world into four quadrants labeled with 2-bit codes; sorting those codes and connecting them with numbered arrows to trace the Z-order curve (a reflected-Z N shape); and the same shape nesting recursively into a 4x4 grid](assets/geohash/01-z-order-bisection.svg)

### Bisection steps

The mechanism is **recursive bisection**. You carry two live intervals, `lngRange` for east/west and `latRange` for north/south, and halve one of them per bit, emitting a 0 or 1 each time:

```text
Start:
  lngRange = [-180, 180]
  latRange = [ -90,  90]

Bit 0 (longitude):  mid = 0
  Point east  (lng ≥ 0)? → emit 1, lngRange = [0, 180]
  Point west  (lng < 0)? → emit 0, lngRange = [-180, 0]

Bit 1 (latitude):   mid = 0
  Point north (lat ≥ 0)? → emit 1, latRange = [0, 90]
  Point south (lat < 0)? → emit 0, latRange = [-90, 0]

Bit 2 (longitude):  mid = midpoint of surviving lngRange. Same rule. Narrow again.
Bit 3 (latitude):   same.
Bit 4 (longitude):  same.
...
```

Every bit halves one axis. After `n` bits, the surviving rectangle is `360 / 2^⌈n/2⌉` degrees wide and `180 / 2^⌊n/2⌋` degrees tall, and that rectangle is the cell. At 30 bits (6 base32 characters), the cell is roughly 1.2 km wide and 0.6 km tall.

**Why longitude is bit 0.** Geohash alternates `lng, lat, lng, lat, …` starting with longitude. Even-position bits (0, 2, 4, …) encode longitude, and odd-position bits (1, 3, 5, …) encode latitude. The standard could have started with latitude, and locality would be preserved equally well. The only requirement is that every encoder agrees, because swapping the order produces a different, incompatible hash for the same point. The Go code in section 12 hardcodes this as `evenBitIsLng = true` at the top of the loop.

That alternation also sets the curve's shape. With four quadrants, a sorted store emits the 2-bit prefixes in the order `00 → 01 → 10 → 11`, which is SW → NW → SE → NE. On a north-up map, that path goes up the west column, crosses diagonally, and goes up the east column. The result looks like an N. A literal Z would need the horizontal axis as the low bit. Latitude is the low bit here, so each step moves vertically first. "Z-order" is the family name (Morton order). Consecutive keys are spatial neighbors whichever letter the curve draws. The diagram above traces this path: panel 2 shows the four-quadrant N with numbered steps, and panel 3 shows the same N nesting inside every quadrant as you recurse.

### Concrete trace: San Francisco through 5 bits

Walk San Francisco (lat 37.7749° N, lng −122.4194° W) through the first 5 bits. Five bits is exactly enough to emit one base32 character.

| Bit | Axis | Range before | Mid | Point vs mid | Bit emitted | Range after |
|-----|------|-------------|-----|-------------|-------------|-------------|
| 0 | lng | [−180, 180] | 0 | −122.4 < 0 → west | **0** | [−180, 0] |
| 1 | lat | [−90, 90] | 0 | 37.8 ≥ 0 → north | **1** | [0, 90] |
| 2 | lng | [−180, 0] | −90 | −122.4 < −90 → west | **0** | [−180, −90] |
| 3 | lat | [0, 90] | 45 | 37.8 < 45 → south | **0** | [0, 45] |
| 4 | lng | [−180, −90] | −135 | −122.4 ≥ −135 → east | **1** | [−135, −90] |

The 5-bit accumulator is `0 1 0 0 1`, which is 9 in decimal. `base32[9]` is `'9'`.

```text
World: lng[-180,180] × lat[-90,90]
│
├─ bit 0 (lng): −122 < 0    → 0  →  lng shrinks to [-180,   0]
│  │
│  └─ bit 1 (lat): 37.8 ≥ 0 → 1  →  lat shrinks to [   0,  90]
│     │
│     └─ bit 2 (lng): −122 < −90 → 0  →  lng shrinks to [-180, -90]
│        │
│        └─ bit 3 (lat): 37.8 < 45 → 0  →  lat shrinks to [   0,  45]
│           │
│           └─ bit 4 (lng): −122 ≥ −135 → 1  →  lng shrinks to [-135, -90]
│
└─ 5-bit group "01001" → decimal 9 → base32 character '9'
   Surviving cell: lat[0,45] × lng[-135,-90]  (the western US + Pacific swath)
```

Carry the two surviving ranges (`latRange = [0, 45]`, `lngRange = [−135, −90]`) into the next group of 5 bits to get the second character, and so on. After 6 characters, San Francisco is `9q8yy6`.

The character `'9'` identifies a 45° × 45° region. The cell shrinks to about 1 km only at 6 characters. Each additional character cuts the cell width by roughly √32 per axis.

### Encoding each coordinate separately

For a table of a million restaurants or live drivers, you run this recursion separately for every `(lat, lng)`. No state is shared between encodings. Each coordinate produces its own string through the same deterministic bisection:

```text
SF restaurant    (37.7749, -122.4194)  →  "9q8yy6"
Driver 3 blocks  (37.7762, -122.4205)  →  "9q8yym"
NYC restaurant   (40.7128,  -73.9856)  →  "dp3wjz"
Oakland store    (37.8044, -122.2712)  →  "9q9jfr"
```

Store each result as a plain column, and index it:

```sql
CREATE TABLE places (
  id      BIGINT PRIMARY KEY,
  lat     DOUBLE PRECISION,
  lng     DOUBLE PRECISION,
  geohash VARCHAR(12)       -- e.g. '9q8yy6'
);
CREATE INDEX idx_geohash ON places (geohash);
```

The `CREATE INDEX` line is what makes the lookups fast. A B-tree on a string column sorts rows lexicographically, prefix first. All strings that begin with `9q8yy` end up in one contiguous run of the B-tree's leaf pages. The next sections depend on that contiguity.

### How the B-tree stores geohash strings

A B-tree index is a balanced tree whose leaf pages hold sorted `(key, rowid)` pairs. For geohash strings the sort order is alphabetical, so the SF neighborhood ends up adjacent on disk:

```text
B-tree leaf pages (excerpt, sorted left to right):
  …  9q8yye  9q8yyg  9q8yyh  9q8yyj  9q8yyk  9q8yym  9q8yyn  9q8yyp  9q8yys  …
                                          ↑                               ↑
                                    your location                  driver 2 m away
                                     ('9q8yyk')                   ('9q8yys') ← different cell!
```

Because `9q8yy*` sorts before `9q8yz*` and after `9q8yx*`, all hashes with the prefix `9q8yy` are physically contiguous in those leaf pages. This follows from the curve. The space-filling curve was chosen so that nearby points usually produce nearby strings.

### Range scan: O(log N) seek, then O(K) sequential read

To fetch every indexed point inside cell `9q8yy`, the database runs:

```sql
SELECT * FROM places
WHERE geohash >= '9q8yy0'    -- first lexicographic string with this prefix
  AND geohash <  '9q8yyz';   -- one past the last possible string
-- equivalently: WHERE geohash LIKE '9q8yy%'
```

The B-tree descends in O(log N) to the first leaf page that could hold `9q8yy0`. It then reads pages rightward in O(K) sequential steps until it passes `9q8yyz`. No full table scan happens, and no per-row distance math runs. The index steps through one contiguous slice of sorted strings.

This works on any sorted store: Redis sorted sets, DynamoDB `begins_with`, PostgreSQL B-trees, Cassandra partition keys. None of them knows anything about geography. They only find sorted ranges. The space-filling curve does the geographic work upstream, by making the points you care about land close together in that order.

### Geohash strings as a trie

Visualise all geohash strings as leaves of a trie (a prefix tree). Each character is one level of the trie, and each level is exactly one round of 5-bit bisection:

```text
           (root)
             │
            "9"          ← 1 char: ~45°×45° swath  (western US + Pacific)
           /   \
        "9q"   ...       ← 2 chars: ~11°×5°
         |
       "9q8"             ← 3 chars: ~1.4°×1.4°  (~156 km)
         |
      "9q8y"             ← 4 chars: ~0.35°×0.17°  (~39 km)
         |
     "9q8yy"             ← 5 chars: ~0.044°  (~5 km cell)
      /     \
 "9q8yyk"  "9q8yym"      ← 6 chars: ~1 km cells — individual drivers
```

Three properties follow from this structure:

- **Deeper means smaller cell and more precision.** Each character cuts the cell area by about 32×.
- **Prefix means containment.** Every point inside the `9q8yy` rectangle carries a hash that starts with `9q8yy`. Checking whether a point is inside region R becomes a string prefix check, with no geometry.
- **The B-tree is a flattened trie.** Its sorted order is a depth-first, left-to-right walk of this trie. A range scan over `[9q8yy0, 9q8yyz)` visits exactly the `9q8yy` subtree. The trie and the B-tree describe the same object. The B-tree stores it without explicit pointers, so it fits on disk pages and supports O(log N) seeks.

### Querying the 9-cell neighborhood via prefix

The boundary fix in section 5 requires fetching your cell and its 8 neighbors. You compute the 8 neighboring cell strings (section 12 shows how) and query with 9 lookup targets:

```sql
SELECT * FROM places
WHERE geohash IN (
  '9q8yyk',            -- home cell
  '9q8yyh', '9q8yyj',  -- N, NE  (in cell-grid space)
  '9q8yye', '9q8yyg',  -- NW, W
  '9q8yys', '9q8yyu',  -- S, SE
  '9q8yyt', '9q8yym'   -- SW, E
);
```

Each string in the `IN` list is one B-tree point lookup, O(log N). All nine cells share the ancestor prefix `9q8yy`, so their leaf entries sit close together in the B-tree. In practice, the nine lookups often touch only a handful of pages. Some query planners fold the nine targets into one wider range scan over `[9q8yy0, 9q8yyz)` and filter the result down to the exact nine strings. That plan costs less when the parent cell holds few rows.

In Redis, the same query is nine `SMEMBERS geohash:9q8yyk` calls (one per cell), or a single `GEORADIUS` over a pre-encoded sorted set. In DynamoDB, it is a `begins_with` condition repeated for each neighbor. The storage layer changes the syntax only. Every lookup is a key range operation on a sorted structure, never a sequential scan.

**The complete pipeline:**

```text
  (lat, lng)
      │
      │  Encode(precision=6)
      ▼
  "9q8yyk"  ──►  compute 8 neighbor strings
                          │
                          ▼
           9 B-tree range/point scans  (O(log N) each, ~handful of pages)
                          │
                  ~100s candidate rows
                          │
               exact haversine distance filter
                          │
                      top-K answer
```

That is the full pipeline. The bisection recursion builds the key, the B-tree stores keys sorted, a range scan fetches the matching contiguous segment, and the exact filter picks the winners. Every structure in the rest of this note varies one part of this: the cell shape, the key format, or the neighbor rule. The steps stay the same.

---

## 4. Geohash: bisect, interleave, base32

Geohash is the simplest member of the family, and it is the one to reach for first in an interview. It produces a plain string, so any key-value store, B-tree, or `LIKE 'prefix%'` query can range-scan it.

Take the interleaved bit stream from the bisection and cut it into 5-bit groups. Each group indexes into a 32-character alphabet (`0-9` and most of `b-z`, leaving out the confusable letters). Each base32 character is 5 bits, which means five bisection steps.

![Longitude and latitude bits interleaved into a 5-bit chunk, mapped to a single base32 character](assets/geohash/02-bit-interleave-base32.svg)

Two properties follow directly from this construction, and both matter in interviews:

- **Prefixes are containment.** `9q8yy` is the cell containing `9q8yyk`, which contains `9q8yyk3`. A longer string names a smaller cell. So "is this point inside that region?" becomes a string prefix check, and "everything in this area" becomes a range scan such as `WHERE geohash >= '9q8yy' AND geohash < '9q8yz'`. No spatial extension is required, so this runs on Redis, DynamoDB, Postgres, or any sorted store.
- **Nearby points usually share a prefix.** The curve preserves locality, so adjacent locations tend to agree on their leading characters. The word "usually" marks the limit, and section 5 covers it.

Geohash appears in so many "design Uber, Yelp, or find-nearby" answers because of this string property. It lets an ordinary sorted store do spatial work. The exception to "usually share a prefix" is a boundary problem, and it is where naive implementations go wrong.

---

## 5. Cell boundaries and the 3×3 neighborhood

The failure to raise before the interviewer does is the one that breaks naive implementations:

> [!WARNING]
> Two points 2 meters apart can land in cells with completely different prefixes. They straddle a cell boundary, and a boundary is where the high-order bits flip.

![Two points a couple meters apart on opposite sides of a boundary get different hashes; querying the center cell plus its 8 neighbors recovers them](assets/geohash/03-boundary-9cell.svg)

You stand just inside cell `9q8yyk`, and the nearest driver stands just across the line in `9q8yys`. If you fetch candidates only from your cell, you miss the closest driver. The result is a silent, wrong answer. It looks right in tests and fails in production, exactly at cell edges.

The fix is to query the 3×3 neighborhood. Compute your cell and its 8 surrounding cells, union all their candidates, and then run the exact distance filter. This is why stage 2 of the pipeline says "cell plus neighbors." Every family needs the same neighborhood, and each one spells it differently:

| Family | "Get the neighbors" is… |
| --- | --- |
| Geohash | compute the 8 adjacent cell strings (north, NE, E, …) |
| Quadtree / R-tree | a range/box query that naturally spans the boundary |
| S2 | expand to neighboring cell ids on the Hilbert curve |
| H3 | `kRing(cell, 1)` → the 6 surrounding hexagons |

A second boundary cost is subtler. A query radius may not fit one geohash precision. If the radius is bigger than a cell, you need more rings. If it is smaller than a cell, 9 cells fetch far too many candidates. Real systems pick the precision so that a cell is roughly the query radius, then expand by neighbor rings as needed.

---

## 6. Geohash precision and cell size

Each character adds 5 bits, which is about 2.5 bits per axis. The cell side therefore shrinks by roughly √(2⁵) ≈ 5.6× per axis with each character. Keep a couple of anchor rows in mind, and you can derive the rest on a whiteboard:

| Geohash length | Cell width (≈ at equator) | Good for |
| --- | --- | --- |
| 4 | ~39 km | city / metro region |
| 5 | ~4.9 km | district, "neighborhoods near me" |
| 6 | ~1.2 km | **ride-hail / food-delivery sweet spot** |
| 7 | ~153 m | precise nearby search, store fronts |
| 8 | ~38 m | building-level |
| 9 | ~4.8 m | sub-building, lane-level |

The anchor to remember is that length 6 is roughly a 1 km cell. That is the usual pick for proximity matching, because a 9-cell neighborhood then covers about 3 km. That radius suits "drivers near me" without pulling in thousands of candidates. The table assumes the equator. Cells are not equal-area as you move toward the poles, because longitude lines converge. That distortion is a real geohash weakness, and it is one reason S2 and H3 exist.

---

## 7. Quadtree: subdivide where points are dense

Geohash, and any fixed grid, assumes points are spread out. Real points cluster heavily. Half the drivers in a metro can sit in 5% of its area, around downtown and the airport. A uniform grid then has near-empty cells in the suburbs and one overloaded cell downtown with 100,000 points. The data is indexed, but the hot query still scans that one cell.

A **quadtree** makes the subdivision adaptive. It starts with one cell for the whole region. When a cell exceeds a capacity threshold, it splits into four equal quadrants (NW, NE, SW, SE) and pushes its points down into them. Sparse regions stay one large cell. Dense regions keep subdividing until every leaf is small.

![A quadtree subdividing only where points are dense, leaving sparse regions as large cells, with the matching NW/NE/SW/SE tree](assets/geospatial-indexing/02-quadtree.svg)

The payoffs and the costs:

- **Depth follows density.** A query in the empty suburbs prunes three-quarters of the world in one node comparison. A query downtown descends deeper, but each leaf still holds only a few points. The tree adjusts to wherever the points are.
- **The tree changes on every write.** An insert may split a node. A driver who moves out of a cell must be deleted from one leaf and inserted into another. That is pointer-chasing mutation on a shared structure. It works well in one process's RAM. It is hard to shard across machines, because there is no sortable key to range-partition on, and concurrent writers contend on the tree under a heavy write rate.

Quadtrees therefore work well as an in-memory index on one node, for clustered points that move. That fits live drivers in one city, held in the matching service's RAM. When you need to store the index in a database or shard it across a fleet, the sortable-key families (Geohash, S2, H3) work better, because a string or integer key range-partitions cleanly.

---

## 8. R-tree: indexing extents

Everything so far has assumed that your objects are points. But "which delivery zones contain me?", "which roads intersect this bounding box?", and "which counties does this storm cell cross?" all index extents: polygons, lines, and rectangles with real area. A point-cell scheme cannot represent a road that spans fifty cells.

The **R-tree** handles extents. It is the index that PostGIS, SQLite, and most other spatial databases use. Each object is wrapped in its **minimum bounding rectangle (MBR)**. Nearby MBRs are grouped into bigger MBRs, and the whole structure is balanced like a B-tree.

![Objects wrapped in minimum bounding rectangles R1 and R2, grouped into a balanced B-tree-like structure; a query box overlapping only R2 prunes R1's subtree](assets/geospatial-indexing/03-rtree.svg)

To query, descend the tree and test box overlap. If the query rectangle does not intersect a node's MBR, skip that entire subtree. A point or window query visits only the boxes that could contain a hit.

Two properties set the R-tree apart:

- **It indexes real extents.** It is the only structure in this note that does, and that is the main reason to choose it.
- **Its boxes can overlap, and overlap hurts pruning.** Two sibling MBRs can cover the same patch of space. A query then has to descend into several subtrees, and the pruning weakens. The R-tree variants (R\*-tree, R+-tree, bulk-loaded STR) differ mainly in how they reduce MBR overlap and dead space. The R-tree is also a balanced, disk-page-friendly tree, which is why databases can store it on disk. A quadtree built from pointers would thrash there.

**Rule of thumb.** Points that need a shardable key: Geohash, S2, or H3. Points clustered in one node's RAM: quadtree. Real shapes and extents in a database: R-tree.

---

## 9. S2: cells on a sphere

Geohash has two structural flaws. Its cells are not equal-area, and they stretch near the poles. Its lng/lat bisection also treats the Earth as a flat rectangle that wraps badly at ±180°. Google's **S2** avoids both problems by not treating the Earth as flat.

![A sphere projected onto the six faces of a cube, each face threaded by a Hilbert curve, producing a sortable 64-bit cell id](assets/geospatial-indexing/04-s2-hilbert.svg)

The construction has four steps:

1. **Project the sphere onto a cube** (6 faces). This removes the polar singularity. No special "top of the map" exists where cells degenerate.
2. **Thread each face with a Hilbert curve.** The Hilbert curve is smoother than Z-order. It never makes the long diagonal jumps that Z-order makes, so it preserves locality better.
3. **Read out a 64-bit cell id.** Three bits select the face, and the rest encode the position along the Hilbert curve and the level.
4. The id is a plain `uint64`. Parent and child cells share a prefix, so containment and hierarchy become integer prefix and range operations. This matches geohash strings, but on a proper sphere.

S2 earns its place in two areas. The first is region covering. Given an arbitrary polygon, such as a city boundary, a search viewport, or a geofence, S2 computes a small set of cell ids at mixed levels that tile it. "Which indexed points fall inside this polygon?" then becomes a union of integer range scans. This is the main reason S2 powers geofencing and map queries. The second is a clean hierarchy with containment and no projection distortion, including at the poles.

The cost is conceptual complexity and a heavier implementation, because you carry spherical geometry and a real library. Reach for S2 when hierarchy, containment, or polygon covering dominate. Do not reach for it just to find drivers near a point, where geohash is simpler.

---

## 10. H3: hexagonal cells

Uber's **H3** makes one more change, and it concerns neighbors. On a square grid, a cell has 8 neighbors at two different distances. The 4 edge neighbors are closer than the 4 diagonal corner neighbors. That asymmetry quietly corrupts any "expand the search outward" or "smooth this heatmap" operation. Hexagons fix it. A hexagon has exactly 6 neighbors, and all of them sit the same center-to-center distance away.

![H3 hexagons with k-ring expansion: k=0 is the center cell, k=1 adds 6 equidistant neighbors, k=2 adds a clean 12-cell ring](assets/geospatial-indexing/05-hex-kring.svg)

That uniformity makes the proximity operation simple. **`kRing(cell, k)`** returns the cell plus all hexagons within `k` steps. These form concentric rings, about `1 + 3·k·(k+1)` cells in total. To widen the search, increase `k`. There is no 8-neighbor special case and no corner-versus-edge ambiguity, and each ring is a uniform distance band. Live proximity matching and demand heatmaps both suit this shape.

H3 is hierarchical too. Each cell has a parent at the coarser resolution, and the cell id is a sortable 64-bit integer like S2's, so it shards and stores as cleanly.

> [!CAUTION]
> Hexagons cannot tile a sphere perfectly. H3 needs 12 pentagon cells, placed over ocean to limit the damage. A child hexagon is not exactly contained by its parent, so the subdivision is approximate (≈, not =). H3's hierarchy is therefore slightly lossy, and S2's is not. If the requirement is exact nested containment, S2 is the better choice.

H3's sweet spot is uniform-radius proximity and analytics: ride demand, surge pricing, and supply-demand heatmaps. Equal-distance neighbors and clean ring expansion matter more there than perfect hierarchical containment.

---

## 11. The comparison table

Each row answers one question: what query does this make cheap, and what does it cost?

| | Geohash | Quadtree | R-tree | S2 | H3 |
| --- | --- | --- | --- | --- | --- |
| **Cell shape** | rectangle (flat grid) | square, adaptive | bounding rectangles | sphere→cube quads | hexagons |
| **Indexes** | points | points | **points + extents** | points + regions | points |
| **Key / output** | base32 **string** | tree pointers | tree pointers | 64-bit int | 64-bit int |
| **Sortable / shardable** | ✅ trivially (string) | ❌ tree, hard to shard | ❌ tree (on-disk in DB) | ✅ int | ✅ int |
| **Hierarchy** | prefix = containment | parent/child quads | MBR nesting | prefix, **exact** | parent, **approximate** |
| **Neighbors** | 8, must compute; **boundary trap** | box query | box query | curve-adjacent ids | **6, all equidistant** |
| **Adapts to density** | ❌ fixed grid | ✅ subdivides | ✅ (groups objects) | ❌ fixed levels | ❌ fixed resolutions |
| **Distortion** | bad near poles | flat-plane | flat-plane | **none (spherical)** | minor; 12 pentagons |
| **Main strength** | dead simple, any KV store | clustered moving points in RAM | real shapes in a DB | **region/polygon covering** | **uniform k-ring proximity** |
| **Lives in** | Redis geo, simple matching | in-memory game/match servers | PostGIS, SQLite, Oracle | Google Maps, geofencing | Uber, demand heatmaps |

One line per structure:

- **Geohash.** The simplest option. It is just a sortable string, and you pay the boundary tax.
- **Quadtree.** Adapts to clustering, but it is a mutable tree that is hard to shard.
- **R-tree.** The only option for extents. Overlap between boxes is its main cost.
- **S2.** Spherical geometry done correctly. Region covering is the reason to choose it.
- **H3.** Hexagons, so every neighbor is equidistant. Its hierarchy is approximate.

---

## 12. Geohash in Go

Geohash is the implementation to know, because it fits on a whiteboard and uses every idea above: the bisection, the bit interleave, the base32 chunking, and the neighbor query. The code below is idiomatic Go and uses only the standard library.

First, encode, which interleaves longitude and latitude bisection bits into base32:

```go
package geohash

import "strings"

// base32 alphabet (no a, i, l, o — visually ambiguous chars are omitted).
const base32 = "0123456789bcdefghjkmnpqrstuvwxyz"

// Encode turns a (lat, lng) into a geohash of the given character length.
// Each character is 5 bits = 5 bisection steps, alternating lng/lat (Z-order).
func Encode(lat, lng float64, chars int) string {
	latRange := [2]float64{-90, 90}
	lngRange := [2]float64{-180, 180}

	var sb strings.Builder
	bit, ch, evenBitIsLng := 0, 0, true

	for sb.Len() < chars {
		if evenBitIsLng { // even bits refine longitude
			mid := (lngRange[0] + lngRange[1]) / 2
			if lng >= mid {
				ch |= 1 << (4 - bit) // east half → 1
				lngRange[0] = mid
			} else {
				lngRange[1] = mid // west half → 0
			}
		} else { // odd bits refine latitude
			mid := (latRange[0] + latRange[1]) / 2
			if lat >= mid {
				ch |= 1 << (4 - bit)
				latRange[0] = mid
			} else {
				latRange[1] = mid
			}
		}
		evenBitIsLng = !evenBitIsLng

		if bit < 4 {
			bit++
		} else { // collected 5 bits → emit one base32 char
			sb.WriteByte(base32[ch])
			bit, ch = 0, 0
		}
	}
	return sb.String()
}
```

Each part of the code maps to a step above. The two `Range` pairs are the world being bisected, `evenBitIsLng` is the lng/lat interleave, and the 5-bit accumulator is the base32 chunking. Decode is the mirror image: replay the bits to recover the cell's bounding box, then return its center.

Encoding alone still has the boundary problem from section 5. The query you actually run fetches your cell and its 8 neighbors, which is the 9-cell fix. It then passes those candidates to an exact distance filter:

```go
// Neighbors returns the geohash cells immediately N, S, E, W, and diagonal
// of the given cell — the 8 cells that, with the cell itself, form the 3x3
// neighborhood you MUST scan so a boundary-straddling point isn't missed.
func Neighbors(hash string) []string {
	dirs := [8][2]int{
		{0, 1}, {0, -1}, {1, 0}, {-1, 0}, // N, S, E, W
		{1, 1}, {1, -1}, {-1, 1}, {-1, -1}, // NE, NW, SE, SW (in cell-space)
	}
	lat, lng, latErr, lngErr := decodeBox(hash) // cell center + half-heights
	out := make([]string, 0, 8)
	for _, d := range dirs {
		nLat := lat + float64(d[1])*latErr*2 // step one full cell over
		nLng := lng + float64(d[0])*lngErr*2
		out = append(out, Encode(nLat, nLng, len(hash)))
	}
	return out
}

// SearchArea is the candidate-generation step: the 3x3 neighborhood of cells.
// The caller then runs exact haversine distance on the union of their members.
func SearchArea(lat, lng float64, chars int) []string {
	center := Encode(lat, lng, chars)
	return append([]string{center}, Neighbors(center)...)
}
```

The shape to remember is `SearchArea` (cheap and approximate, the index), then fetch the members of those 9 cells, then the exact `haversine` filter, then top-K. That is stages 2 and 3 of the pipeline in code. The index narrows the planet to nine cells, and the geometry picks the winners. Production systems store each driver under `geohash:<cell> → set of driver ids` in Redis (or in a `WHERE geohash IN (...)` range), so the 9-cell fetch is nine O(1) key reads.

---

## 13. HLD decision framework: which index for which workload

In a system-design interview, the spatial index is rarely the whole question. It is a component of a larger design, and the signal is whether you pick the right family and defend the trade. Narrow the question to the cell shape that matters.

![A decision tree mapping workloads to spatial index choice: extents to R-tree, in-memory points to quadtree, sortable-key points split between Geohash, S2, and H3](assets/geospatial-indexing/06-decision-map.svg)

| Workload | Reach for | Why |
| --- | --- | --- |
| **Uber/Lyft live driver matching** | Geohash or H3 | sortable cell key in Redis; H3 if you want clean k-ring radius growth |
| **"Restaurants/stores near me" (Yelp)** | Geohash | precision-6/7 string, range scan, simplest possible thing that works |
| **Delivery geofencing / "am I in this zone?"** | S2 or R-tree | region covering (S2) or polygon containment (R-tree) on real boundaries |
| **Map / search viewport (polygon) queries** | S2 | region covering turns an arbitrary polygon into a few integer range scans |
| **Ride-demand / surge / supply heatmaps** | H3 | equal-area-ish hexagons + uniform neighbors make per-cell aggregates comparable |
| **Static region membership (which county?)** | R-tree | classic point-in-polygon over fixed extents, lives in PostGIS |
| **Clustered moving points, one service's RAM** | Quadtree | adaptive to hotspots; no need for a shardable key |

State the **access pattern** first: point-radius candidate generation, polygon containment, or heatmap aggregation. The index choice then follows almost automatically. An answer that opens with "I'd use H3 because it's newest" gives the interviewer nothing to evaluate. An answer that opens with the query shape does.

---

## 14. Failure modes in production

Interviewers want to hear how the index breaks, as well as how it works. Spatial indexes fail in specific, nameable ways:

- **The boundary miss.** Querying only the home cell silently drops neighbors across a cell edge. Mitigation: always query the 9-cell or `kRing(·,1)` neighborhood, then apply the exact distance. If a "nearest" result is occasionally off by a few meters, this is almost always the cause.
- **Hot cells.** A fixed grid puts a stadium, an airport, or downtown at rush hour into one cell that holds a large share of all points. The candidate set explodes, and one shard overloads. Mitigation: use an adaptive structure (quadtree), finer precision in dense areas, or secondary sharding within a hot cell.
- **Skipping the exact filter.** The index returns points that are in the cell, which is not the same as points within the radius. A cell is larger than the radius near its corners, so returning candidates as the answer ships points that are too far. The exact `haversine` or polygon filter is required.
- **Projection and polar distortion.** Geohash and any flat grid have cells of unequal area. "All cells are about 1 km" is false near the poles and noticeably off at high latitudes. If equal area matters, for analytics or fair bucketing, use S2 or H3, and remember that H3 has 12 pentagons.
- **Stale moving objects.** A driver who has moved may not have updated their cell yet, so they appear in the wrong candidate set or miss the right one. Mitigation: set a TTL on location entries, re-index on movement, and treat the index as a hint that the exact step re-validates.
- **Re-indexing and precision changes.** Changing the geohash length or the H3 resolution invalidates every stored key. It needs a full backfill and rebuild, usually double-buffered: build the new index alongside the old one, then swap atomically. Pin the precision cluster-wide, as you pin Bloom filter `m` and `k`.
- **Shard crossings.** A query radius that spans two shards' key ranges turns one lookup into a scatter-gather. Choose precision so that a typical neighborhood stays in one shard, and accept the fan-out for the rare wide query.

Every failure in this list comes from trusting the index's candidates as the final answer. Treat the index output as a hint, and let the exact step decide.

---

## 15. Interview framing

**The four-part answer.** Practise until you can give it in this order:

1. Cost: the index returns a candidate set, never the final answer. Its error is a few extra candidates, or a point across a cell boundary, and the exact geometry step recovers from both.
2. Mechanism: a space-filling curve maps 2-D coordinates to one sortable key that preserves locality, so an ordinary sorted store can run range and prefix scans for "near me."
3. Tuning: choose a precision so that a cell is about the query radius. Always scan the cell and its neighbors (9-cell or `kRing`). Choose the family by query shape: string key (Geohash), shapes (R-tree), region covering (S2), uniform proximity (H3), or in-RAM clustering (quadtree).
4. Failure modes: boundary misses, hot cells, projection distortion, and stale moving points. Each one comes from trusting the index instead of the exact filter behind it.

**Questions you'll get:**

- "Why not a B-tree on (lat, lng)?" It prunes only one dimension. "Near me" is a 2-D range query, so the second coordinate cannot prune. (section 1)
- "How do you find nearby without missing anyone?" Query the cell plus its 8 neighbors, union the candidates, then apply exact distance. Raise the boundary problem before they ask. (section 5)
- "Geohash vs. S2 vs. H3?" Geohash is the simplest sortable string. S2 is spherical, with region covering and exact hierarchy. H3 uses hexagons and uniform k-ring, with approximate hierarchy. Pick by query shape. (section 11)
- "What about delivery zones and polygons?" These are extents, not points, so use an R-tree or S2 region covering. (sections 8 and 9)
- "A million drivers move every second. How do you keep the index fresh?" Treat the index as a hint with a TTL. Re-index on movement, let the exact step re-validate, and handle hot cells with adaptive precision or sub-sharding. (section 14)

**The trap to avoid:** the candidate set must never be the answer. The index exists to make the exact computation cheap, not to replace it. A design that returns "everything in the cell" as "the nearest" is wrong at every boundary and corner. That is the failure the interviewer checks for.

---

> **Related:** the [Ride-Matching HLD](../10-problems/04-ride-matching.md) puts this to work end-to-end (location pipeline, sharding, hot cells), and [LSM Trees](../04-storage/03-lsm-trees.md) shows the same "cheap filter in front of expensive work" pattern with Bloom filters instead of cells.
