# Geospatial Indexing: Turning "What's Near Me?" Into a Sortable Key

> Part of [Data Structures for Scale](index.md). A staff-level walkthrough of the spatial-index family — Geohash, Quadtree, R-tree, S2, H3 — built around the one idea they all share: **the index doesn't answer the query, it generates a cheap candidate set so exact geometry becomes affordable.**

## 1. The problem that forces the trade

You're matching riders to drivers. A request lands and you have one job, a million times a minute:

> *"Find the 20 nearest available drivers — in under 10 ms — while a million drivers move every second."*

The honest answer lives in a database: every driver has a `(lat, lng)`, so

```sql
SELECT * FROM drivers
ORDER BY distance(location, :me) ASC
LIMIT 20;
```

This computes a great-circle distance against **every driver on Earth** and sorts them. It's correct and it's hopeless: it scans the whole table on the hottest path in the system.

The instinct is "add an index." But a normal B-tree index is one-dimensional — it orders rows along a *single* axis. Index `lat` and you can grab everyone in a latitude band stretching across the entire planet, then you still scan that band for the right longitude. A composite `(lat, lng)` index is worse than it looks: it sorts by `lat` *first*, so once you've fixed a latitude band the `lng` part can't prune anything. **"Near me" is a 2-D range query, and B-trees only prune in one dimension.**

The whole field of spatial indexing exists to solve exactly this mismatch. And every solution — sortable strings, recursive trees, bounding boxes, hexagons on a sphere — makes the *same* core trade:

```text
Give up      →   to win
  a little exactness    a 1-D, prunable, shardable key
  (a candidate set,         out of 2-D coordinates
   not the final answer)
```

You stop asking the index for *the answer* and start asking it for *a short list*. The exact distance math still runs — but now on a few dozen candidates instead of a million rows. Knowing that split, and being able to defend where the approximation lands, is the staff-level conversation.

---

## 2. Journey map

| Beat | Question it closes |
| --- | --- |
| The shared mental model | What do **all** spatial indexes actually do? |
| Space-filling curves | How do you turn 2-D into a single sortable number without scrambling locality? |
| Geohash — encode | How does recursive bisection become a base32 string? |
| Geohash — the boundary trap | Why can two points 2 m apart get totally different keys, and how do you fix it? |
| Geohash — precision table | What does each character length actually buy you on the ground? |
| Quadtree | What if the points are wildly clustered? |
| R-tree | What if I'm indexing *shapes*, not points? |
| S2 | How do you do this on a *sphere* with clean hierarchy and region covering? |
| H3 | Why hexagons, and what does k-ring proximity buy? |
| The comparison table | One grid to recall the whole family under pressure. |
| Go implementation | A Geohash you can type from memory: encode + the 9-cell query. |
| HLD decision framework | Which index for which workload? |
| Failure modes | How does spatial indexing break in production? |
| Interview framing | The four-line close and the questions you'll get. |

---

## 3. The shared mental model: candidates, then geometry

Before any specific structure, burn this picture in. Every spatial index — without exception — is a four-stage pipeline:

![Continuous coordinates become a discrete cell, the cell plus neighbors yield a candidate set, and exact geometry filters it to the answer](assets/geospatial-indexing/01-pipeline.svg)

1. **Continuous → discrete.** Snap the infinitely-precise `(lat, lng)` to a *cell*: a tile, a tree leaf, a bounding box, a hexagon. This is the approximation. Everything in the same cell now shares an identifier.
2. **Cell → candidate set.** Look up everything indexed under your cell (and, crucially, its neighbors). This is a cheap key lookup or a short range scan — no distance math yet.
3. **Candidate set → answer.** Run the *exact* great-circle distance (or polygon containment) on just those few dozen candidates, sort, take your top-K.

The thing to say out loud, the sentence that separates a staff answer from a junior one:

```text
A spatial index is not the answer.
It is a candidate-generation strategy.
Exactness, freshness, and ownership live in the geometry around it.
```

Every structure below is just a *different way to do stage 1 and 2* — different cell shapes, different neighbor rules, different key formats — and they trade against each other on boundary behavior, hierarchy, write cost, and how cleanly the key shards. Stage 3 never goes away. If a candidate's title says "the index gives you the answer," that's the trap.

---

## 4. The core trick: space-filling curves turn 2-D into 1-D

How do you get a *single sortable key* out of two coordinates without destroying the property you care about — that things near each other in space stay near each other in the key?

The answer is a **space-filling curve**: a single line that visits every cell of a grid, so each cell gets a position *along the line* (one number) instead of a `(row, col)` pair. The naive curve — read the grid left-to-right, top-to-bottom (row-major) — is terrible: two cells stacked vertically are one full row-width apart in the ordering. Locality is shredded.

The fix is a curve that **recursively visits one quadrant fully before moving on**, so spatial neighbors usually stay close in the 1-D order. Geohash uses the **Z-order (Morton) curve**; S2 uses the smoother **Hilbert curve**.

![Three panels: bisecting the world into four quadrants labeled with 2-bit codes; sorting those codes and connecting them with numbered arrows to trace the Z-order curve (a reflected-Z N shape); and the same shape nesting recursively into a 4x4 grid](assets/geohash/01-z-order-bisection.svg)

### The recursion, unrolled

The mechanism is **recursive bisection**. You carry two live intervals — `lngRange` for east/west and `latRange` for north/south — and halve one of them per bit, emitting a 0 or 1 each time:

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

Every bit halves one axis. After `n` bits, the surviving rectangle is `360 / 2^⌈n/2⌉` degrees wide and `180 / 2^⌊n/2⌋` degrees tall — that rectangle **is** the cell. At 30 bits (6 base32 characters), the cell is roughly 1 km × 1 km.

**Why longitude is bit 0 — the interleaving convention.** Geohash always alternates `lng, lat, lng, lat, …` starting with longitude. **Even-position bits (0, 2, 4, …) encode longitude; odd-position bits (1, 3, 5, …) encode latitude.** There is no deep geometric reason the standard couldn't be lat-first — locality is preserved equally well either way. What matters is that every encoder agrees, because swapping the order produces a completely different, incompatible hash for the same point. The Go code in §13 hardcodes this as `evenBitIsLng = true` at the top of the loop.

That choice also fixes the curve's **shape** — and it's worth being precise here, because the picture is named after a letter it doesn't quite draw. With four quadrants, a sorted store emits the 2-bit prefixes in the order `00 → 01 → 10 → 11`, i.e. **SW → NW → SE → NE**. On a north-up map that path goes *up the west column, diagonally across, then up the east column* — it traces an **N, a reflected Z**, not a literal Z. The reason is that **latitude is the low-order bit**, so each step moves vertically first; you'd only get a textbook "Z" if the *horizontal* axis were the low bit. "Z-order" is the family name (Morton order); the locality property — consecutive keys are spatial neighbors — is identical whichever letter it happens to draw. The diagram below traces this explicitly: panel 2 shows the four-quadrant N with numbered steps, and panel 3 shows the same N nesting inside every quadrant as you recurse.

### Concrete trace: San Francisco through 5 bits

Let's walk **San Francisco** (lat 37.7749° N, lng −122.4194° W) through the first **5 bits** — exactly enough to emit one base32 character:

| Bit | Axis | Range before | Mid | Point vs mid | Bit emitted | Range after |
|-----|------|-------------|-----|-------------|-------------|-------------|
| 0 | lng | [−180, 180] | 0 | −122.4 < 0 → west | **0** | [−180, 0] |
| 1 | lat | [−90, 90] | 0 | 37.8 ≥ 0 → north | **1** | [0, 90] |
| 2 | lng | [−180, 0] | −90 | −122.4 < −90 → west | **0** | [−180, −90] |
| 3 | lat | [0, 90] | 45 | 37.8 < 45 → south | **0** | [0, 45] |
| 4 | lng | [−180, −90] | −135 | −122.4 ≥ −135 → east | **1** | [−135, −90] |

5-bit accumulator: `0 1 0 0 1` = **9** decimal → `base32[9]` = **`'9'`**.

Carry the two surviving ranges (`latRange = [0, 45]`, `lngRange = [−135, −90]`) forward into the next group of 5 bits for the second character, and so on. After 6 characters San Francisco is `9q8yy6`.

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

That one character `'9'` identifies a 45° × 45° region. Only after 6 characters does the cell shrink to ~1 km — each additional character multiplies the precision by ~√32 per axis.

### One encoding per coordinate — independent

For a table of a million restaurants or live drivers, you run this recursion **independently for every `(lat, lng)`**. There is no shared state between encodings — each coordinate produces its own string through the same deterministic bit-dance:

```text
SF restaurant    (37.7749, -122.4194)  →  "9q8yy6"
Driver 3 blocks  (37.7762, -122.4205)  →  "9q8yym"
NYC restaurant   (40.7128,  -73.9856)  →  "dp3wjz"
Oakland store    (37.8044, -122.2712)  →  "9q9jfr"
```

Store each result as a plain column, index it:

```sql
CREATE TABLE places (
  id      BIGINT PRIMARY KEY,
  lat     DOUBLE PRECISION,
  lng     DOUBLE PRECISION,
  geohash VARCHAR(12)       -- e.g. '9q8yy6'
);
CREATE INDEX idx_geohash ON places (geohash);
```

That `CREATE INDEX` line is where everything lands. A B-tree on a string column sorts rows **lexicographically (prefix-first)**. All strings beginning with `9q8yy` end up in the same contiguous segment of the B-tree's leaf pages — which is the whole payoff.

### How the B-tree stores geohash strings

A B-tree index is a balanced tree whose leaf pages hold sorted `(key, rowid)` pairs. For geohash strings the sort order is alphabetical, so the SF neighborhood ends up adjacent on disk:

```text
B-tree leaf pages (excerpt, sorted left to right):
  …  9q8yye  9q8yyg  9q8yyh  9q8yyj  9q8yyk  9q8yym  9q8yyn  9q8yyp  9q8yys  …
                                          ↑                               ↑
                                    your location                  driver 2 m away
                                     ('9q8yyk')                   ('9q8yys') ← different cell!
```

Because `9q8yy*` sorts before `9q8yz*` and after `9q8yx*`, all hashes with the prefix `9q8yy` are **physically contiguous** in those leaf pages. This is not coincidence — the space-filling curve was chosen precisely so that nearby points *usually* produce nearby strings.

### Range scan: O(log N) seek, then O(K) sequential read

To fetch every indexed point inside cell `9q8yy`, the database executes:

```sql
SELECT * FROM places
WHERE geohash >= '9q8yy0'    -- first lexicographic string with this prefix
  AND geohash <  '9q8yyz';   -- one past the last possible string
-- equivalently: WHERE geohash LIKE '9q8yy%'
```

The B-tree descends in **O(log N)** to the first leaf page that could hold `9q8yy0`, then walks pages rightward in **O(K)** sequential reads until it steps past `9q8yyz`. No full table scan, no per-row distance math — the index just steps through a contiguous slice of sorted strings.

This is the mechanism that makes geohash work on any sorted store — Redis sorted sets, DynamoDB `begins_with`, PostgreSQL B-tree, Cassandra partition keys. None of them know anything about geography; they only know how to find a sorted range. The space-filling curve did the hard work upstream, by guaranteeing that the points you care about land close together in that sorted order.

### The trie mental model: prefix = containment = subtree

Visualise all geohash strings as leaves of a **trie** (prefix tree). Each character in the string is one level in the trie — and one level in the trie is exactly one round of 5-bit bisection:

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

Three properties jump out:

- **Deeper = smaller cell = more precision.** Every character added to the string cuts the cell area by ~32×.
- **Prefix = containment.** Every point physically inside the `9q8yy` rectangle carries a hash that starts with `9q8yy`. Checking "is this point inside region `R`?" reduces to a **string prefix check** — no geometry needed.
- **B-tree is a flattened trie.** The B-tree's sorted order is a depth-first left-to-right walk of this trie. A range scan `[9q8yy0, 9q8yyz)` visits exactly the `9q8yy` subtree. The two data structures are the same logical object; the B-tree just stores it without explicit pointers, so it fits on disk pages and supports O(log N) seeks.

### Querying the 9-cell neighborhood via prefix

The boundary fix (§6) requires fetching your cell and its 8 neighbors. You compute the 8 neighboring cell strings (§13 shows how) and issue a query with 9 lookup targets:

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

Each string in the `IN` list is **one B-tree point lookup — O(log N)**. Because all nine cells share a common ancestor prefix (`9q8yy`), their leaf entries sit physically close in the B-tree; in practice the nine lookups often collapse to a handful of page reads. Some query planners fold the nine targets into a single wider range scan over `[9q8yy0, 9q8yyz)` and post-filter to the exact nine strings — which is cheaper whenever the parent cell is not too crowded.

In Redis the same query is nine `SMEMBERS geohash:9q8yyk` calls (one per cell) or a single `GEORADIUS` over a pre-encoded sorted set. In DynamoDB it is a `begins_with` condition repeated for each neighbor. The storage layer doesn't matter; what matters is that every lookup is a **key range operation on a sorted structure**, never a sequential scan.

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

That is the full arc: the bisection recursion builds the key, the B-tree stores keys sorted, a range scan fetches the contiguous matching segment, and the exact filter picks the winners. Every structure in the rest of this document is a different flavour of that same idea — different cell shapes, different key formats, different neighbor rules — but the arc never changes.

---

## 5. Geohash: bisect, interleave, base32

Geohash is the simplest member of the family and the one to reach for first in an interview, because it produces a plain **string** that any key-value store, B-tree, or `LIKE 'prefix%'` already knows how to range-scan.

Take the interleaved bit stream from the bisection above and chop it into **5-bit groups**; each group indexes into a 32-character alphabet (`0-9`, `b-z` minus a few confusables). Each base32 character is 5 bits = one Z-order subdivision step.

![Longitude and latitude bits interleaved into a 5-bit chunk, mapped to a single base32 character](assets/geohash/02-bit-interleave-base32.svg)

Two properties fall straight out of this construction, and both are interview gold:

- **Prefixes are containment.** `9q8yy` is the cell *containing* `9q8yyk`, which contains `9q8yyk3`. Longer string = smaller cell = more precision. So "is this point inside that region?" becomes a **string prefix check**, and "give me everything in this area" becomes a **range scan** `WHERE geohash >= '9q8yy' AND geohash < '9q8yz'`. No spatial extension required — this runs on Redis, DynamoDB, Postgres, anything sorted.
- **Nearby points *usually* share a prefix.** Because the curve preserves locality, adjacent locations tend to agree on their leading characters. *Usually.* That word is the next beat.

The reason Geohash shows up in every "design Uber / Yelp / find-nearby" answer is this string property: it lets a boring sorted store do spatial work. The catch is that "usually share a prefix" has a sharp exception.

---

## 6. The boundary trap (and the 9-cell fix you must volunteer)

Here is the single most important failure to bring up *before the interviewer does*, because it's the one that bites every naive implementation:

> Two points can be **2 meters apart** and land in cells with **completely different prefixes** — because they straddle a cell boundary, and a boundary is exactly where the high-order bits flip.

![Two points a couple meters apart on opposite sides of a boundary get different hashes; querying the center cell plus its 8 neighbors recovers them](assets/geohash/03-boundary-9cell.svg)

You stand just inside cell `9q8yyk`; the nearest driver stands just across the line in `9q8yys`. If you only fetch candidates from *your* cell, you miss the closest driver entirely — a silent, wrong answer that looks fine in tests and fails in production exactly at cell edges.

The fix, and the phrase to say out loud, is **query the 3×3 neighborhood**: compute your cell *and its 8 surrounding cells*, union all their candidates, then run the exact distance filter. This is why stage 2 of the pipeline says "cell **plus neighbors**." The same idea reappears in every family — it's just spelled differently:

| Family | "Get the neighbors" is… |
| --- | --- |
| Geohash | compute the 8 adjacent cell strings (north, NE, E, …) |
| Quadtree / R-tree | a range/box query that naturally spans the boundary |
| S2 | expand to neighboring cell ids on the Hilbert curve |
| H3 | `kRing(cell, 1)` → the 6 surrounding hexagons |

A second, subtler boundary cost: a query *radius* may not fit a single Geohash precision. If your radius is bigger than a cell you need more rings; smaller than a cell and 9 cells fetch far too many candidates. Real systems pick the precision so a cell is roughly the query radius, then expand by neighbor rings as needed.

---

## 7. Geohash precision: the table to keep in your head

Each character adds 5 bits (~2.5 bits per axis), so cell size shrinks by roughly **√(2⁵) ≈ 5.6× per axis** every character. Memorize a couple of anchor rows and you can derive the rest on a whiteboard:

| Geohash length | Cell width (≈ at equator) | Good for |
| --- | --- | --- |
| 4 | ~39 km | city / metro region |
| 5 | ~4.9 km | district, "neighborhoods near me" |
| 6 | ~1.2 km | **ride-hail / food-delivery sweet spot** |
| 7 | ~153 m | precise nearby search, store fronts |
| 8 | ~38 m | building-level |
| 9 | ~4.8 m | sub-building, lane-level |

The anchor to remember: **length 6 ≈ a ~1 km cell**, the typical pick for proximity matching, because a 9-cell neighborhood then covers ~3 km — a sane radius for "drivers near me" — without dragging in thousands of candidates. Note the "at equator" caveat: cells are *not* equal-area as you move toward the poles (longitude lines converge). That distortion is a real Geohash weakness and one of the reasons S2 and H3 exist.

---

## 8. Quadtree: let the structure follow the density

Geohash (and any fixed grid) assumes points are spread out. Real points cluster viciously — half the drivers in a metro sit in 5% of its area (downtown, the airport). A uniform grid gives you near-empty cells in the suburbs and one overloaded hotspot cell downtown holding 100,000 points: you've indexed the data but not *helped* the hot query.

A **quadtree** fixes this by making subdivision *adaptive*. Start with one cell for the whole region. When a cell exceeds a capacity threshold, split it into four equal quadrants (NW, NE, SW, SE) and push the points down. Sparse regions stay one big cell; dense regions recursively subdivide until each leaf is small.

![A quadtree subdividing only where points are dense, leaving sparse regions as large cells, with the matching NW/NE/SW/SE tree](assets/geospatial-indexing/02-quadtree.svg)

The payoffs and the costs:

- **Depth follows density.** A query in the empty suburbs prunes three-quarters of the world in one node comparison; a query downtown descends deeper but each leaf still holds only a handful of points. The tree *self-tunes* to where the action is.
- **It's a living tree.** Every insert may split a node; every driver that moves out of a cell must be deleted from one leaf and inserted into another. That's pointer-chasing mutation on a shared structure — great in a single process's RAM, painful to shard across machines (there's no clean sortable key to range-partition on) and a concurrency headache under a write firehose.

So quadtrees shine as an **in-memory index on one node** for clustered, moving points — exactly the "live drivers in one city, held in the matching service's RAM" shape. When you need to *store* the index in a database or shard it across a fleet, the sortable-key families (Geohash/S2/H3) win because a string key range-partitions trivially.

---

## 9. R-tree: when you're indexing shapes, not points

Everything so far assumed your objects are **points**. But "which delivery zones contain me?", "which roads intersect this bounding box?", "which counties does this storm cell cross?" index **extents** — polygons, lines, rectangles with real area. A point-cell scheme can't represent a road that spans fifty cells.

The **R-tree** is the answer, and it's the spatial index actually living inside PostGIS, SQLite, and most spatial databases. The idea: wrap each object in its **minimum bounding rectangle (MBR)**, group nearby MBRs into bigger MBRs, and balance the whole thing like a B-tree.

![Objects wrapped in minimum bounding rectangles R1 and R2, grouped into a balanced B-tree-like structure; a query box overlapping only R2 prunes R1's subtree](assets/geospatial-indexing/03-rtree.svg)

To query, descend the tree testing **box overlap**: if your query rectangle doesn't intersect a node's MBR, skip that entire subtree. A point or window query touches only the boxes that could possibly contain a hit.

Two things make the R-tree a distinct staff-level talking point:

- **It indexes real extents**, not just points — the only structure here that does. That's *the* reason to reach for it.
- **Its boxes can overlap**, and overlap is the enemy. Because two sibling MBRs may cover the same patch of space, a query can be forced down *multiple* subtrees, eroding the pruning. The whole literature of R-tree variants (R\*-tree, R+-tree, bulk-loaded STR) is a fight to minimize MBR overlap and dead space. It's also a balanced, disk-page-friendly tree — which is why databases store it on disk where a quadtree's pointer soup would thrash.

> Rule of thumb: **points that need a shardable key → Geohash/S2/H3. Points clustered in one node's RAM → Quadtree. Real shapes/extents in a database → R-tree.**

---

## 10. S2: doing it right on a sphere

Geohash has two structural flaws we've now named: cells aren't equal-area (the poles stretch), and the lng/lat bisection treats the Earth as a flat rectangle that wraps badly at ±180°. Google's **S2** fixes both by refusing to pretend the Earth is flat.

![A sphere projected onto the six faces of a cube, each face threaded by a Hilbert curve, producing a sortable 64-bit cell id](assets/geospatial-indexing/04-s2-hilbert.svg)

The construction, in four moves:

1. **Project the sphere onto a cube** (6 faces). This dodges the polar singularity — there's no special "top of the map" where cells degenerate.
2. **Thread each face with a Hilbert curve** (a smoother space-filling curve than Z-order — it never makes the long diagonal jumps Z-order does, so locality is even better preserved).
3. **Read out a 64-bit cell id**: 3 bits choose the face, the rest encode the position along the Hilbert curve and the level.
4. The id is a plain `uint64`, and **parent/child cells share a prefix** — so containment and hierarchy are integer prefix/range operations, just like Geohash strings but on a proper sphere.

What this *buys* you, and where S2 is the right answer:

- **Region covering.** Given an arbitrary polygon (a city boundary, a search viewport, a geofence), S2 computes a small set of cell ids — at mixed levels — that tile it. "Which indexed points fall in this messy polygon?" becomes a union of integer range scans. This is S2's killer feature and why it powers geofencing and map/region queries.
- **Clean hierarchy & containment** with no projection distortion, across the whole globe including the poles.

The cost is conceptual and implementation weight: you're carrying spherical geometry and a real library. You reach for S2 when **hierarchy, containment, and polygon/region covering** dominate — not when you just need "drivers near a point," where Geohash is simpler.

---

## 11. H3: hexagons, because every neighbor should be equidistant

Uber's **H3** makes one more change, and it's a change about *neighbors*. On a square grid, a cell has 8 neighbors at **two different distances** — the 4 edge-neighbors are closer than the 4 diagonal corner-neighbors. That asymmetry quietly corrupts any "expand the search outward" or "smooth this heatmap" operation. Hexagons fix it: **a hexagon has exactly 6 neighbors, every one the same center-to-center distance away.**

![H3 hexagons with k-ring expansion: k=0 is the center cell, k=1 adds 6 equidistant neighbors, k=2 adds a clean 12-cell ring](assets/geospatial-indexing/05-hex-kring.svg)

That uniformity makes the proximity operation beautiful. **`kRing(cell, k)`** returns the cell plus all hexagons within `k` steps — concentric rings, ~`1 + 3·k·(k+1)` cells total. Want a bigger search radius? Bump `k`. No 8-neighbor special-casing, no corner/edge ambiguity, every ring a uniform distance band. This is exactly what live proximity matching and demand heatmaps want.

H3 is hierarchical too (each cell has a parent at the coarser resolution), and the cell id is a sortable 64-bit integer like S2 — so it shards and stores just as cleanly.

The honest caveat — say it before they ask, because it's the obvious "gotcha":

> **Hexagons cannot perfectly tile a sphere.** H3 needs **12 pentagon cells** (placed over ocean to minimize damage), and a child hexagon is **not exactly contained** by its parent — the subdivision is *approximate* (≈, not =). So H3's hierarchy is slightly lossy in a way S2's is not. If exact nested containment is the requirement, that points back toward S2.

H3's sweet spot: **uniform-radius proximity and analytics** (ride demand, surge pricing, supply/demand heatmaps) where equal-distance neighbors and clean ring expansion matter more than perfect hierarchical containment.

---

## 12. The comparison table

This is the grid to recall under pressure. Read each row as "what query does this make cheap, and what does it cost?"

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
| **Killer feature** | dead simple, any KV store | clustered moving points in RAM | real shapes in a DB | **region/polygon covering** | **uniform k-ring proximity** |
| **Lives in** | Redis geo, simple matching | in-memory game/match servers | PostGIS, SQLite, Oracle | Google Maps, geofencing | Uber, demand heatmaps |

The one-line discriminators worth memorizing:

- **Geohash** — simplest, it's just a sortable string; pay the boundary tax.
- **Quadtree** — adaptive to clustering, but a mutable tree you can't shard.
- **R-tree** — the only one for *extents*; overlap is its enemy.
- **S2** — sphere done right; **region covering** is the reason.
- **H3** — hexagons so **every neighbor is equidistant**; hierarchy is approximate.

---

## 13. A Geohash you can type from memory

The implementation worth knowing cold is Geohash, because it's the one that fits on a whiteboard and exercises every idea above: the bisection, the bit interleave, the base32 chunking, and the all-important neighbor query. Here it is in idiomatic Go, standard library only.

First, **encode** — interleave longitude/latitude bisection bits into base32:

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

Every line maps to a beat: the two `Range` pairs are the world being bisected, `evenBitIsLng` is the lng/lat interleave (the Z-order), and the 5-bit accumulator is the base32 chunking. Decode is the mirror image — replay the bits to recover the cell's bounding box and return its center.

But encode alone is the **boundary trap waiting to happen**. The query you actually run fetches your cell *and its 8 neighbors* — the 9-cell fix from §6 — then hands those candidates to an exact distance filter:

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

The shape to remember: **`SearchArea` (cheap, approximate, the index) → fetch members of those 9 cells → exact `haversine` filter → top-K**. That's stages 2→3 of the pipeline in code. The index narrowed a planet to nine cells; the geometry picks the winners. Production systems store each driver under `geohash:<cell> → set of driver ids` in Redis (or a `WHERE geohash IN (...)` range), so the 9-cell fetch is nine `O(1)` key reads.

---

## 14. HLD decision framework: which index for which workload

In a system-design interview the spatial index is almost never the question — it's the *unlock* inside a bigger one, and the signal is whether you pick the right family and **defend the trade**. Walk the question down to the cell-shape that matters:

![A decision tree mapping workloads to spatial index choice: extents to R-tree, in-memory points to quadtree, sortable-key points split between Geohash, S2, and H3](assets/geospatial-indexing/06-decision-map.svg)

| Workload | Reach for | Why |
| --- | --- | --- |
| **Uber/Lyft live driver matching** | Geohash or H3 | sortable cell key in Redis; H3 if you want clean k-ring radius growth |
| **"Restaurants/stores near me" (Yelp)** | Geohash | precision-6/7 string, range scan, simplest possible thing that works |
| **Delivery geofencing / "am I in this zone?"** | S2 or R-tree | region covering (S2) or polygon containment (R-tree) on real boundaries |
| **Map / search viewport (polygon) queries** | S2 | region covering turns an arbitrary polygon into a few integer range scans |
| **Ride-demand / surge / supply heatmaps** | H3 | equal-area-ish hexagons + uniform neighbors make aggregation honest |
| **Static region membership (which county?)** | R-tree | classic point-in-polygon over fixed extents, lives in PostGIS |
| **Clustered moving points, one service's RAM** | Quadtree | adaptive to hotspots; no need for a shardable key |

The meta-move: state the **access pattern** first ("this is point-radius candidate generation" vs. "this is polygon containment" vs. "this is heatmap aggregation"), *then* the index follows almost automatically. Leading with "I'd use H3 because it's newest" is the anti-signal; leading with the query shape is the staff signal.

---

## 15. Failure modes in production

Staff-level means you talk about how it breaks, not just how it works. Spatial indexes fail in specific, nameable ways:

- **The boundary miss (the big one).** Querying only the home cell silently drops neighbors across a cell edge. **Mitigation:** always the 9-cell / `kRing(·,1)` neighborhood, *then* exact distance. If a "nearest" feature is occasionally wrong by a few meters, this is almost always the bug.
- **Hot cells.** A fixed grid puts a stadium, an airport, or downtown-at-rush-hour into one cell holding a huge fraction of all points — the candidate set explodes and one shard melts. **Mitigation:** adaptive structure (quadtree), finer precision in dense areas, or secondary sharding *within* a hot cell.
- **Approximate ≠ exact — never skip stage 3.** The index returns candidates that are *in the cell*, not *within the radius*. A cell is bigger than the radius near its corners. Returning candidates as the answer ships points that are too far. The exact `haversine`/polygon filter is **non-negotiable**.
- **Projection / polar distortion.** Geohash and any flat grid have non-equal-area cells; "all cells are ~1 km" is false near the poles and even meaningfully off at high latitudes. If equal area matters (analytics, fairness of bucketing), use S2/H3 and still be honest that H3 has 12 pentagons.
- **Stale moving objects.** A driver who moved hasn't updated their cell yet, so they show up in the wrong candidate set (or miss the right one). **Mitigation:** TTL on location entries, frequent re-index on movement, and treat the index as a *hint* the exact step re-validates.
- **Re-indexing & precision changes.** Changing Geohash length or H3 resolution invalidates every stored key — it's a full backfill/rebuild, usually double-buffered (build the new index alongside, swap atomically). Pin the precision cluster-wide like you pin Bloom-filter `m,k`.
- **Shard crossings.** A query radius spanning two shards' key ranges turns one lookup into a scatter-gather. Pick precision so a typical query's neighborhood stays within a shard, and accept fan-out for the rare wide query.

The unifying theme: **the index is a hint, not a verdict.** Every production failure here is some version of trusting the hint as the answer.

---

## 16. Interview framing

**The four-line close** — rehearse until automatic:

1. *What it gives up:* exactness — the index returns a **candidate set**, never the final answer. The error is "a few too many / a few across a boundary," recovered by the exact geometry step.
2. *The core mechanism:* a space-filling curve maps 2-D coordinates to **one sortable key** that preserves locality, so a normal sorted store can do range/prefix scans for "near me."
3. *How to tune it:* pick precision so a cell ≈ the query radius; always scan the **cell + its neighbors** (9-cell / `kRing`); choose the family by query shape — string key (Geohash), shapes (R-tree), region covering (S2), uniform proximity (H3), in-RAM clustering (quadtree).
4. *How it fails:* boundary misses, hot cells, projection distortion, stale moving points — all symptoms of trusting the index instead of the exact filter behind it.

**Questions you'll get:**

- *"Why not a B-tree on (lat, lng)?"* — It only prunes one dimension; "near me" is a 2-D range query, so the second coordinate can't be used to prune. (§1)
- *"How do you find nearby without missing anyone?"* — Cell **plus 8 neighbors**, union the candidates, then exact distance. Volunteer the boundary trap before they ask. (§6)
- *"Geohash vs. S2 vs. H3?"* — Geohash = simplest sortable string; S2 = spherical + region covering + exact hierarchy; H3 = hexagons + uniform k-ring, approximate hierarchy. Pick by query shape. (§12)
- *"What about delivery zones / polygons?"* — That's extents, not points → R-tree, or S2 region covering. (§9–10)
- *"Million drivers moving per second — how do you keep it fresh?"* — Index is a hint with a TTL; re-index on movement; the exact step re-validates; hot cells need adaptive precision or sub-sharding. (§15)

**The trap to avoid:** never let the candidate set *be* the answer. The index exists to make the exact computation cheap, not to replace it. The moment a design returns "everything in the cell" as "the nearest," it's wrong at every boundary and corner — and that's the failure the interviewer is listening for.

---

> **Related:** the [Ride-Matching HLD](../buckets/ride-matching-hld.md) puts this to work end-to-end (location pipeline, sharding, hot cells), and [LSM Trees](../lsm-trees.md) shows the same "cheap filter in front of expensive work" pattern with Bloom filters instead of cells.
