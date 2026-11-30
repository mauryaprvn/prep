# Geospatial Indexing

## 1. Cost of finding nearby drivers

A ride request asks for up to 20 available drivers within 800 m, ranked by distance over the Earth’s surface. The matching service stores each driver's latest latitude, longitude, availability, and update time. With a million driver records, a scan could compute a million distances per request. A top-20 heap tracks the nearest candidates as the scan proceeds and avoids a full sort.

At 1,000 requests per second, a full scan of one million records would examine up to one billion records per second before accounting for eligibility or caching. The cost to reduce is the number of records examined per request. Keeping the best 20 values in memory only reduces the cost of ranking them.

A B-tree on `(lat, lng)` orders records by latitude first and longitude within each latitude value. A latitude interval can narrow the scan. Even if the engine checks longitude in the index, entries for a whole rectangle usually occupy many separate stretches in that order. A spatial index gives the query a way to skip more of the map. [PostgreSQL multicolumn indexes](https://www.postgresql.org/docs/18/indexes-multicolumn.html)

This request has a **radius** and a **result limit**. If there are only seven qualifying drivers within 800 m, return seven. An unrestricted nearest-20 query has a different stopping condition, which section 5 derives.

## 2. Candidate coverage and distance filtering

The index narrows the search by grouping objects by location. A grid groups points into cells. A tree can group objects under bounding boxes. For a radius query, the service reads every group that could contain a match and skips groups it can prove are outside the search region.

A **candidate** is a record from one of those groups. A group that intersects the search circle can contain drivers outside it. The service computes each candidate's distance from the requested point, keeps available drivers within 800 m, and returns the closest 20. Use the same distance model for coverage and filtering. This note uses great-circle distance on a sphere, which measures the shorter surface arc between two points.

Coverage is the condition that makes this work. Every indexed point within the query radius must be in a group you read. Reading extra groups costs time. Omitting a group that contains a match makes the result incomplete, since distance filtering only sees the candidates you fetched. For now, assume the index and driver records describe the same snapshot. Section 14 handles what changes when drivers move.

## 3. Encoding a point as a Geohash

A **Geohash** string names a latitude-longitude rectangle. To encode a point, start with longitude from −180° to 180° and latitude from −90° to 90°. Halve longitude first, then latitude, and keep alternating. Emit `0` for the lower half or `1` for the upper half. A coordinate equal to the midpoint goes in the upper half.

For the rider at latitude 37.7749°, longitude −122.4194°, the first five steps are:

| Step | Axis | Midpoint | Bit | Interval kept |
| --- | --- | ---: | ---: | --- |
| 1 | Longitude | 0° | 0 | −180° to 0° |
| 2 | Latitude | 0° | 1 | 0° to 90° |
| 3 | Longitude | −90° | 0 | −180° to −90° |
| 4 | Latitude | 45° | 0 | 0° to 45° |
| 5 | Longitude | −135° | 1 | −135° to −90° |

Read the five bits `01001` as binary 9 and take the character at index 9 in `0123456789bcdefghjkmnpqrstuvwxyz`. The first character is `9`. To decode a Geohash, start from the original world bounds and read its characters left to right. Look up each character’s five bits in the same alphabet and replay the indicated halves, carrying both intervals and the next axis into the next character. The final intervals are the bounds of the encoded cell.

### Continuing the encoding

At the end of the first character the latitude interval is 0° to 45° and the longitude interval is −135° to −90°. The next latitude split is at 22.5°. The rider is north of it, so the first bit of the second character is `1`. Narrow longitude at −112.5°, then latitude at 33.75°, longitude at −123.75°, and latitude at 39.375°. The successive bits are `10110`, which is decimal 22 and selects `q`. The point now belongs to the smaller `9q` rectangle.

The full code groups thirty alternating decisions into six characters:

```text
bits         01001  10110  01000  11110  11110  10010
index            9     22      8     30     30     18
character        9      q      8      y      y      k
```

Every point runs the same encoder from the original world bounds. The point at 37.7762°, −122.4205° also encodes to `9q8yyk`. A point near Oakland at 37.8044°, −122.2712° encodes to `9q9p1d`. Keep the original coordinates alongside the key. Two records in one cell can still be hundreds of meters apart.

### Morton order and locality

A **space-filling curve** gives each cell a place in a one-dimensional traversal of the grid. A row-by-row traversal keeps horizontal neighbors close in key order, but vertical neighbors can be a whole row apart. Geohash uses **Morton order**, also called Z-order. The bits group points first by a coarse rectangle, then by successively smaller rectangles. After the first two splits, sorting `00, 01, 10, 11` visits southwest, northwest, southeast, then northeast. The same order repeats inside each quadrant as you add bits.

![A two-bit quadrant grid and a four-bit Morton traversal with the 7-to-8 jump marked.](assets/geospatial-indexing/08-morton-order.svg)

In the four-bit grid, cells 4 through 7 share the two-bit prefix `01` and occupy one quadrant. Cells 7 and 8 have consecutive keys despite being far apart. Cells 1 and 4 share an edge despite differing in their first two bits. Use the ordering to read a known rectangle's descendants together. Use the geometry to decide which rectangles to read.

## 4. Reading cell members from a sorted index

At a fixed length, store the Geohash as a text column alongside each driver's coordinates. An equality lookup on `9q8yyk` reads the members of that cell. To read the larger ancestor cell `9q8yy`, fetch all keys that start with it. Those keys are consecutive in bytewise sort order because each suffix continues the subdivisions within the same rectangle.

### The prefix hierarchy

You can read the Geohash alphabet as a **trie**, a tree whose edges add one character. Each additional character divides its parent rectangle into 32 child rectangles. The trie describes the regions implied by the strings.

```text
9q8y
└─ 9q8yy            parent rectangle
   ├─ 9q8yyj        northwest of the rider's cell
   ├─ 9q8yyk        rider's cell
   │  └─ 9q8yyk3    one finer rectangle within the rider's cell
   ├─ 9q8yym        north of the rider's cell
   └─ 9q8yyz        the last six-character key under this parent
```

The stored B-tree has a different shape. Its internal keys direct a seek to the right leaf page. At a fixed precision, the leaf entries for a prefix appear in one ordered interval, even though the B-tree has no node for that prefix.

In PostgreSQL, specify the same bytewise collation in the index and the query so both compare strings by their byte values.

```sql
CREATE INDEX driver_cell_idx ON driver_locations (geohash COLLATE "C");

SELECT driver_id, lat, lng, available, updated_at
FROM driver_locations
WHERE geohash COLLATE "C" >= '9q8yy'
  AND geohash COLLATE "C" <  '9q8yz';
```

The interval includes keys such as `9q8yyz` that are still inside `9q8yy`. To find an exclusive end for a Geohash prefix, advance its rightmost character that can still increase, and discard any trailing `z` characters. For example, the end for `9q8yz` is `9q8z`. A prefix made entirely of `z` characters needs only a lower bound when the column contains valid Geohashes.

When the planner chooses the index, it seeks to the lower bound and advances through matching index entries. For `N` indexed entries and `M` matching entries, the index work is conceptually `O(log N + M)`, plus any row fetches. The matching entries are consecutive in index order, while their table rows can live on different pages.

For a table indexed at six characters, a seek to `9q8yy` can begin at the first present descendant, even if there is no row whose key is exactly `9q8yy`. The following excerpt shows the lookup boundary and two drivers that share the same six-character key. The store orders index entries by key and keeps a reference to each indexed row.

```text
leaf 17   … ('9q8yxz', 11)   ('9q8yy5', 23)   ('9q8yyk', 42)
                             ↑ first stored key at or above '9q8yy'

leaf 18     ('9q8yyk', 67)   ('9q8yym', 81)   ('9q8yyz', 55)   ('9q8yz0', 90) …
                                                               ↑ stop here
```

The scan starts partway through leaf 17 and follows the leaf links. It reads another entry with the key `9q8yyk` on leaf 18 and stops at `9q8yz0`, the first key at or beyond the exclusive bound in this excerpt. When only a few specific six-character cells are needed, use equality lookups for those cells. Scanning their common parent may be cheaper when the parent contains few rows. Compare the cost of extra seeks with the cost of reading the parent's other cells.

### Cell reads in different stores

- With application-managed Redis sets, a key such as `drivers:9q8yyk` holds the cell's driver IDs. One `SMEMBERS` retrieves that set, with work proportional to its membership. Fetch the location records for those IDs before applying the distance test. [Redis SMEMBERS](https://redis.io/docs/latest/commands/smembers/)
- Redis 6.2+ also offers a built-in spatial query over a geospatial key. For example, `GEOSEARCH drivers:sf FROMLONLAT -122.4194 37.7763094 BYRADIUS 800 M ASC WITHDIST` reads and ranks candidates within one key. If the application maintains one key per region, it must query every relevant region, merge results, and apply availability before the final limit. [Redis GEOSEARCH](https://redis.io/docs/latest/commands/geosearch/)
- In DynamoDB, a partition key such as a coarse cell or service region routes the query. A sort key such as `9q8yyk#42` supports `begins_with` inside that partition. A search spanning owners queries each partition and paginates the results before filtering. [DynamoDB key conditions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.KeyConditionExpressions.html)

## 5. Covering a radius and finding the nearest K

Nearby points need not share even the first character. At latitude 37.77°, the points at longitudes −0.00001° and +0.00001° are about 1.76 m apart. They encode to `eyxyzg` and `sn8nb5` because their first longitude bits differ. A search near the prime meridian must include cells on both sides, and it may contact two owners if the system routes by prefix.

Suppose the rider moves to 20 m south of the north edge of `9q8yyk`, at the same longitude. A driver 30 m north of that edge is 50 m away in `9q8yym`. An equality lookup for the rider's cell misses that driver. Reading the adjacent row finds them.

![Two drivers within 800 m of the rider. One is in the first cell north and the other is in the second cell north, outside the 3×3 neighborhood.](assets/geospatial-indexing/07-radius-coverage.svg)

The cells here are about 611 m tall. A second driver, 20 m inside the **second** cell north, is about `20 + 611 + 20 = 651 m` away. The 3×3 neighborhood misses that driver even though they qualify. Three rows of cells may span about 1.83 km in total, but the rider is near one edge of the middle row. Measure coverage from the rider's position.

For a fixed radius, compute a rectangle that encloses the search circle. Enumerate every grid cell whose bounds intersect that rectangle, fetch its members, and filter by distance. A rectangle simplifies enumeration and can include extra cells near the corners. Split it into two longitude intervals if it crosses the antimeridian, the seam at ±180°. Use all longitudes if the circle reaches a pole. Section 12 implements this for valid coordinates on a sphere.

### Running the 800 m lookup

At the rider's new position (37.7763094°, −122.4194°), the enclosing rectangle is approximately 37.769115° to 37.783504° latitude and −122.428502° to −122.410298° longitude. Decoding the home cell `9q8yyk` gives these grid lines.

| Axis | Home cell bounds | Grid step |
| --- | --- | --- |
| Latitude | 37.770996° to 37.776489° | 0.005493° per row |
| Longitude | −122.420654° to −122.409668° | 0.010986° per column |

Starting at the home cell, step by one grid interval in either direction until the cells cover both edges of the envelope. Its south edge lies in the first row south. Its north edge passes the first row north, which ends at about 37.781982°, and lies in the second row north. Its west edge lies one column west, and its east edge still lies in the home column. Encode the midpoint of each selected row and column intersection to get these eight keys. At the antimeridian, continue from the last column on one side to the first column on the other.

| Grid row | Column west of rider | Rider's column |
| --- | --- | --- |
| Second north | `9q8yyn` | `9q8yyq` |
| First north | `9q8yyj` | `9q8yym` |
| Home row | `9q8yyh` | `9q8yyk` |
| First south | `9q8yy5` | `9q8yy7` |

The cover has eight cells. A centered 3×3 lookup reads nine cells, including an east column the envelope never reaches, yet misses the second row north. With six-character keys in PostgreSQL, the eight cells become an equality list:

```sql
SELECT driver_id, lat, lng, available, updated_at
FROM driver_locations
WHERE geohash COLLATE "C" IN (
  '9q8yyn', '9q8yyq', '9q8yyj', '9q8yym',
  '9q8yyh', '9q8yyk', '9q8yy5', '9q8yy7'
);
```

Suppose the query finds the drivers in the figure plus a third at 37.7829°, −122.428°. The third driver's point is near a corner of the envelope, about 1,053 m from the rider. Assuming all three drivers are available, the distance filter returns the two at 50 m and 651 m. Apply the limit after filtering so it counts only eligible results.

### Stopping an unrestricted search

For unrestricted nearest-`K`, you can expand a fully covered radius and keep applying the same filter. Stop once at least `K` eligible records are within the covered radius. The distance to the `K`th result is then at most the covered radius, and every unsearched point is farther away. If you use an expanding set of cells instead, stop when the minimum possible distance to any unsearched cell exceeds the `K`th distance. Define what to return when there are fewer than `K` records in the search area, including any service boundary or maximum radius.

## 6. Choosing Geohash precision

For `p` characters, the first `5p` bits allocate `ceil(5p/2)` splits to longitude and `floor(5p/2)` to latitude. Divide the original span of each axis by two for each split on that axis. In degrees, longitude width is `360 / 2^ceil(5p/2)` and latitude height is `180 / 2^floor(5p/2)`.

| Characters | Width at equator | Height | Width near latitude 38° |
| ---: | ---: | ---: | ---: |
| 4 | 39.1 km | 19.5 km | 30.8 km |
| 5 | 4.89 km | 4.89 km | 3.85 km |
| 6 | 1.22 km | 611 m | 963 m |
| 7 | 153 m | 153 m | 120 m |
| 8 | 38.2 m | 19.1 m | 30.1 m |
| 9 | 4.77 m | 4.77 m | 3.76 m |

These are approximate local distances on a sphere. A degree of latitude is about 111.2 km. A degree of longitude spans about `111.2 × cos(latitude)` km along a parallel, so east-west cells narrow at high latitudes. At 60° latitude, a six-character cell is about 611 m wide, half its equatorial width.

Finer cells reduce the extra area fetched at the query boundary. They also increase the number of cell lookups and may increase how often moving records cross a cell edge. Compare the cells per query, candidate counts, and update rates using real positions and radii. At a stadium, a finer grid may improve pruning, but a query that genuinely contains thousands of eligible drivers still has that work to do.

For a concrete precision comparison, the same 800 m San Francisco envelope spans 4 rows by 2 columns at six characters. At seven characters it spans 12 rows by 14 columns, or 168 cell keys. The seven-character envelope fetches less excess area, but a store that sends one request per cell has more keys to read. Estimate how many rows each plan touches and check how many of those reads can be batched by partition.

## 7. Splitting dense areas with a quadtree

Fixed precision applies the same split schedule everywhere. A **point-region quadtree** stores points in leaf rectangles and subdivides dense regions. Start with a root rectangle and put points in its leaf. When a leaf exceeds its capacity, divide its rectangle into four quadrants and redistribute its points. The child rectangles are disjoint apart from their boundaries, and a consistent midpoint rule assigns each boundary point to one child. [Samet, quadtree variants](https://www.cs.umd.edu/~hjs/pubs/samettods04.pdf)

![A dense southeast quadrant is subdivided while sparse quadrants stay at the first level. The tree mirrors the subdivision.](assets/geospatial-indexing/02-quadtree.svg)

For a search near the airport, visit only nodes whose rectangles intersect the query envelope from section 5. At each matching leaf, fetch points and apply the distance filter. The figure uses a capacity of two. After the root splits, the five-point southeast region and its three-point southeast child split. A small query in dense space can skip neighboring leaves. Set a maximum depth or minimum cell size so repeated coordinates cannot trigger unbounded splitting. A leaf at that limit can hold more than the usual capacity.

Take a window wholly inside the southeast child's southeast region in the figure. At the root it visits SE and skips NW, NE, and SW. At the next node it again visits SE only. If the window covers the northwest leaf at the deepest level, the tree reads its one driver. If the window straddles that leaf's boundary with NE, it reads both leaves. Points in every other branch are ruled out by the bounding rectangles before the service evaluates individual distances.

A moving driver may cross a leaf boundary and need a removal and an insertion. Splits and optional merges add work and can contend under concurrent updates. A city-local in-memory tree is a reasonable option when you control the writers. Across machines, route by stable coarse regions first and maintain a tree per region. Queries that cross a region boundary must read both owners.

## 8. Pruning shape queries with an R-tree

A service may also ask which delivery zones cover the rider's location. Each zone is a polygon, so store a **minimum bounding rectangle** around the whole shape. A point outside that rectangle cannot be inside the polygon. A point inside the rectangle still needs a point-in-polygon test.

An **R-tree** stores object rectangles at its leaves and groups them into larger rectangles at internal nodes. Every parent box encloses all the boxes below it. The tree stays balanced, so a database can place nodes on disk pages.

![The rider lies in R2 and in zone C's bounding box, but outside the zone itself.](assets/geospatial-indexing/03-rtree.svg)

The rider lies outside R1, so the lookup skips zones A and B. The R2 bounds include the rider, so the lookup tests its two boxes. The rider passes the box test for zone C and fails it for D. The point-in-polygon test then rejects C. If sibling rectangles overlap the query, visit both branches. Overlap increases the number of pages and objects checked, even when very few shapes actually match. A cell index can also serve shapes by covering them with cells and storing the same object ID under several keys. That approach adds storage, duplicate candidates, and update work for large or irregular shapes.

Long, thin shapes such as diagonal road corridors can have boxes that overlap a large part of the map. For workloads dominated by those shapes, measure how many candidates survive the box check and consider indexing smaller pieces under the same route ID.

For a zone boundary that counts as inside, use a predicate with that boundary behavior. For example, PostGIS `ST_Covers(zone, rider)` can use a GiST spatial index for the box comparison and then test the actual geometry. [PostGIS ST_Covers](https://postgis.net/docs/ST_Covers.html)

## 9. Covering regions with S2

### Cell IDs and descendant ranges

**S2** divides a sphere into six cube-face regions. It recursively subdivides each face into four and projects the cells onto the sphere. The face is level 0 and the leaf is level 30. A Hilbert curve traverses each refined face by rotating or reflecting its traversal in each quadrant so consecutive cells share an edge. The curves on the six faces connect into one traversal. A pair of neighboring cells can still be separated in traversal order.

Each cell has a 64-bit unsigned ID. The first three bits identify the face. Each subdivision contributes two bits for a position in the local Hilbert traversal. A `1` bit after the path marks the level, and all remaining bits are zero. A child's path extends its parent's path, so all leaf IDs below a parent lie between two endpoints.

```text
[3 face bits][2 bits per level][1][remaining zero bits]

Face 2 at level 0:
parent ID    0x5000000000000000
first leaf   0x4000000000000001
last leaf    0x5fffffffffffffff
```

The parent ID is the midpoint of the descendant range. If the level marker has numeric value `m`, subtract and add `m - 1` to get the first and last leaf IDs. For stored leaf IDs, a numeric scan between these inclusive endpoints reads the descendants. Use the library's range and neighbor operations in the application, and preserve unsigned order in the store if you depend on the raw order across faces. [S2 cell ID layout](https://s2geometry.io/devguide/s2cell_hierarchy.html)

### Exterior region covering

For a coastal delivery zone, suppose you store each driver's location as an S2 leaf ID. An **exterior covering** is a collection of cells whose union contains the whole zone. A covering may use a large cell P in the interior and two small cells Q and R along the coast. Read the leaf-ID interval from the first through the last descendant of P, then do the same for Q and R. That takes three range scans regardless of how many subdivisions separate P from the leaves. A driver in Q can still be offshore, so test the original polygon before returning a match. Using fewer, larger covering cells generally saves scans and admits more extra area.

![A simplified zone covered by one large cell P and two smaller boundary cells Q and R, each with a separate leaf-ID range.](assets/geospatial-indexing/09-s2-covering.svg)

The figure shows what happens when you choose a coarser cover. The parent of Q and R includes two more cells outside the zone. Reading that parent trades one range lookup for more point checks. S2RegionCoverer lets you set a target cell count and constrain the levels it uses. A minimum level can force it to return more cells than the target. Read the entire cover, or use a different query plan if it exceeds the service budget. The query can also merge adjacent scan ranges when that reduces seeks without reading much extra data.

S2 gives nested spherical cells and handles regions that cross the antimeridian or reach a pole. Cell area still varies at the same level. A geographic neighbor can also be far away in ID order, so a numeric interval around the rider's ID alone cannot serve as a radius cover. [S2 cell hierarchy and region coverings](https://s2geometry.io/devguide/s2cell_hierarchy)

## 10. Counting and comparing neighbors with H3

**H3** assigns a cell ID at a chosen resolution on a mostly hexagonal grid. On a regular hex grid, a cell shares an edge with six neighbors. That adjacency is useful for comparing pickup counts in neighboring cells or aggregating demand across several steps.

### Counting steps on the grid

In a square grid, four neighbors share an edge. The four diagonal neighbors share a corner and their centers are `√2` times farther away in an ideal square grid. An ideal hexagonal grid gives six edge neighbors, all one step away and at the same center-to-center distance. The regular grid below counts shortest paths across edges.

![Nineteen cells in an ideal hex grid. The center is zero steps away, six cells are one step away, and twelve are two steps away.](assets/geospatial-indexing/10-h3-grid-steps.svg)

In H3 4.x, `gridDisk(cell, k)` returns the cells up to `k` adjacency steps away, including the origin. The diagram shows the 19 cells in an ideal two-step disk. On the sphere, H3 has 12 pentagons at each resolution and cells vary in size. The step count measures crossings of cell edges. [H3 grid traversal](https://h3geo.org/docs/api/traversal/), [H3 cell statistics](https://h3geo.org/docs/core-library/restable/)

The ring at step `k > 0` has six sides with `k` cells per side when each corner is counted once. So an ideal grid disk contains `1 + 6 × (1 + 2 + … + k) = 1 + 3k(k + 1)` cells. Use the actual returned cell IDs when aggregating on the sphere, especially near a pentagon. For pickup demand, a resolution-8 disk of one step uses the origin and neighboring cell IDs as lookup keys. Sum the pickups recorded in those cells during the time window, including the origin once.

### Covering a search specified in meters

For a local radius query against H3-indexed points, build a polygon that encloses the whole search circle, such as the latitude-longitude envelope in section 5. With H3 4.2 or later and a binding that exposes overlap mode, pass the polygon and the stored resolution to the experimental `polygonToCellsExperimental` operation with `CONTAINMENT_OVERLAPPING`. Read the returned cell keys and apply the exact distance test. The ordinary `polygonToCells` selects by cell center. A center outside the polygon can still belong to a cell containing a qualifying point. [H3 region functions](https://h3geo.org/docs/api/regions/), [H3 4.2 release](https://github.com/uber/h3/releases/tag/v4.2.0)

If overlap mode is unavailable, use an index that can produce an exterior cover. For example, use the Geohash grid envelope or ask S2 to cover the spherical disk directly. Both require storing the corresponding keys. Replacing the overlap cover with a fixed number of H3 steps leaves the same coverage gap as a fixed Geohash neighborhood.

### Rolling up counts across resolutions

H3 also supports rolling up counts by logical parent ID. A child cell can cross its parent's geographic boundary. To count points by the actual boundary of a coarser H3 cell, assign each original point directly at that resolution. For density per square kilometer, divide each count by its cell's area. [H3 hierarchy and geographic containment](https://h3geo.org/docs/highlights/indexing/)

## 11. Comparing the work each index does

| Structure | Index lookup | Cost to check |
| --- | --- | --- |
| Geohash | Equality per covered cell or prefix range per ancestor | Cell lookups, candidate inflation, higher fan-out at fine precision |
| Point-region quadtree | Traverse rectangles intersecting the search envelope | Tree mutation, maximum depth, queries spanning ownership regions |
| R-tree | Traverse object bounding boxes that could match | Branch overlap, exact geometry checks |
| S2 | Exterior covering followed by descendant ID ranges | Number of ranges versus excess coverage at the boundary |
| H3 | Cell lookups, logical rollups, or grid traversal | Geographic coverage for metric queries, unequal areas for density comparisons |

Compare these costs on one workload. For an 800 m search, measure candidate counts before and after the distance filter, the number of partitions read, and the write rate as objects move. A table of cell sizes alone cannot predict those numbers.

## 12. Encoding and covering a radius in Go

The encoder halves longitude and latitude in alternating order. The cover uses the same grid at the chosen precision. For a sphere of radius `R`, a search of `r` meters has angular radius `δ = r/R` radians. Latitude extends by `δ` in either direction, clipped at the poles. When the circle stays clear of both poles, its maximum longitude offset is `asin(sin(δ) / cos(φ))`, with the rider’s latitude `φ` in radians. Convert both angular offsets to degrees before applying them to the rider’s coordinates, then wrap cell columns at ±180°.

This Go 1.21 example assumes validated inputs. Pass finite coordinates, latitude in `[-90, 90]`, longitude in `[-180, 180]`, precision from 1 to 9, a finite nonnegative radius, and a positive cell budget. The cover rejects a request whose rectangular envelope exceeds the caller's cell budget. That keeps a wide query from turning into an unbounded enumeration at a fine precision.

```go
package geohash

import (
	"fmt"
	"math"
	"strings"
)

const alphabet = "0123456789bcdefghjkmnpqrstuvwxyz"
const earthRadiusM = 6_371_000.0

func Encode(lat, lng float64, chars int) string {
	// Use the same representation for the antimeridian on either side.
	if lng == 180 {
		lng = -180
	}
	lo := [2]float64{-180, -90}
	hi := [2]float64{180, 90}
	point := [2]float64{lng, lat}

	var hash strings.Builder
	for i, digit := 0, 0; i < 5*chars; i++ {
		axis := i % 2
		mid := (lo[axis] + hi[axis]) / 2
		digit <<= 1
		if point[axis] >= mid {
			lo[axis] = mid
			digit |= 1
		} else {
			hi[axis] = mid
		}
		if i%5 == 4 {
			hash.WriteByte(alphabet[digit])
			digit = 0
		}
	}
	return hash.String()
}

func RadiusCells(lat, lng, radiusM float64, chars, maxCells int) ([]string, error) {
	bits := 5 * chars
	cols, rows := 1<<((bits+1)/2), 1<<(bits/2)
	width, height := 360/float64(cols), 180/float64(rows)

	angular := radiusM / earthRadiusM
	latOffset := angular * 180 / math.Pi
	south, north := math.Max(-90, lat-latOffset), math.Min(90, lat+latOffset)
	// Pad the outside bounds slightly to keep numerically marginal cells.
	const tolerance = 1e-10 // degrees

	firstRow := max(0, int(math.Floor((south+90-tolerance)/height)))
	lastRow := min(rows-1, int(math.Floor((north+90+tolerance)/height)))
	firstCol, lastCol := 0, cols-1
	if south > -90+tolerance && north < 90-tolerance {
		ratio := math.Sin(angular) / math.Cos(lat*math.Pi/180)
		lngOffset := math.Asin(math.Min(1, ratio)) * 180 / math.Pi
		firstCol = int(math.Floor((lng + 180 - lngOffset - tolerance) / width))
		lastCol = int(math.Floor((lng + 180 + lngOffset + tolerance) / width))
		lastCol = min(lastCol, firstCol+cols-1)
	}

	count := int64(lastRow-firstRow+1) * int64(lastCol-firstCol+1)
	if count > int64(maxCells) {
		return nil, fmt.Errorf("radius needs %d cells, limit is %d", count, maxCells)
	}

	hashes := make([]string, 0, int(count))
	for row := firstRow; row <= lastRow; row++ {
		centerLat := -90 + (float64(row)+0.5)*height
		for col := firstCol; col <= lastCol; col++ {
			wrappedCol := (col%cols + cols) % cols
			centerLng := -180 + (float64(wrappedCol)+0.5)*width
			hashes = append(hashes, Encode(centerLat, centerLng, chars))
		}
	}
	return hashes, nil
}
```

Longitude columns are numbered from −180° eastward and latitude rows from −90° northward. At six characters the grid has 32,768 columns and 32,768 rows. The northern edge of the 800 m envelope is about 37.783504°. Its row is `floor((37.783504 + 90) / (180 / 32768)) = 23262`. The south edge falls in row 23259, giving the four rows in section 5. The function floors the envelope edges to get the first and last grid coordinates. It wraps any columns outside the normal range, then encodes each cell's midpoint to get its key. A query that touches a pole includes every longitude column in the affected rows because the pole can be stored with any longitude.

For the final filter, use the haversine formula with the same sphere radius. Use both latitudes (`φ₁` and `φ₂`), their difference (`Δφ`), and the longitude difference (`Δλ`) in radians. Then compute `a = sin²(Δφ/2) + cos(φ₁)·cos(φ₂)·sin²(Δλ/2)` and `distance = 2R·asin(sqrt(a))`. Clamp `a` to `[0, 1]` before the square root to account for rounding.

For the rider at 37.7763094°, −122.4194°, call `RadiusCells(lat, lng, 800, 6, 64)`. The result includes `9q8yyq`, the second cell north from section 5. Read the corresponding sets or index rows, deduplicate by driver ID where needed, and use great-circle distance for the final filter. If the budget is exceeded, route to an index that can cover the larger region within budget or reject it according to the query contract. Truncating the cell list would break coverage.

## 13. Choosing an index for a workload

A ride service has two spatial reads. Dispatch asks for the closest available drivers within 800 m. Pricing asks for trip counts in a cell and its adjacent cells over the last 15 minutes. Both start from coordinates, but dispatch needs a complete metric search over moving points. Pricing needs stable group keys and a definition of adjacency.

For dispatch, compare a Geohash cover over the existing key-value store with a point-region quadtree kept by each city's matcher. The application can enumerate Geohash cells and route them individually. The quadtree may inspect fewer candidates in dense areas, but moving drivers mutate the tree and cross-city searches still need both owners. Replay the same location stream against both designs. Compare p99 query time, the candidate count, and update lag near busy venues before choosing.

For polygon workloads, first ask which objects the system stores. If it stores many delivery-zone polygons and asks which ones contain a rider, a database can prune the stored polygons by bounding box. If it stores many points and accepts an arbitrary viewport at query time, an S2 cover of the viewport can route range reads over the stored point IDs. Compare candidates per matching object and, for the distributed case, owners contacted per query.

For pricing, group completed pickups by H3 cell and sum the counts for the cells returned by `gridDisk`. This is a grid-based statistic whose boundary can be part of the product definition. If pricing instead needs a count within exactly 800 m, apply the same cover and distance filter to completed pickup events from the time window. You can reuse dispatch’s indexing code and search logic. Store the pickup events in their own index keyed by cell and time, since the live dispatch index contains each driver’s current location.

## 14. Location updates and production failures

The radius guarantee assumed a coherent snapshot. In a live service, the index can lag behind the record that owns the latest location. Suppose an update moves driver 42 from cell A into cell B. Removing A before B is visible creates a window in which neither cell can find the driver. Adding B first can leave both entries visible temporarily. A lookup can deduplicate duplicate IDs. A lookup over B alone cannot fill the gap while B's entry is missing.

Use one transaction for the location record and cell key if they share a database. With separate membership sets, give each driver update a monotonically increasing version. An event moving the driver from A to B at version 8 tells the consumer to add B at version 8, then retire A at version 8. For each `(cell, driver ID)`, keep the latest version seen and whether the driver is present. The store compares the incoming version and writes the new state atomically. Ignore older versions and make repeat deliveries of the same version idempotent.

A retirement writes a **tombstone**, an absent marker that retains the version. Start with A present at version 7. The move leaves A absent at version 8 and B present at version 8. If the old insertion of A at version 7 arrives again, A's tombstone rejects it. If the driver returns to A at version 9, the delayed retirement at version 8 also loses. Keep a tombstone until you can rule out replays at that version or earlier. Queries return only present memberships.

Re-read the latest record's coordinates, availability, and age before offering the driver. This suppresses stale hits. Newly eligible drivers can still be absent until the index catches up, so measure update-to-query lag and define how stale the service can be. Reserve a driver with an authoritative conditional update at assignment time.

| Symptom | What to check | Response |
| --- | --- | --- |
| Results disappear near an edge | Compare covered cells with a brute-force search over the same snapshot and metric | Fix the cover and keep tests for boundaries, wide radii, and the antimeridian |
| One venue dominates p99 latency | Measure entries per cell and requests per shard separately | Finer cells can improve pruning. Splitting a busy cell across shards spreads load but still requires reading its buckets |
| Recently moved drivers are absent | Compare the latest record version with index membership and consumer lag | Repair missing updates and enforce the stated freshness policy |
| Results drop during a resolution change | Compare indexed versions and completeness under both resolutions | Backfill the new index from a snapshot, replay subsequent updates, and verify it has caught up through the cutover point |
| A query spanning two owners returns only half its results | Compare the planned cell list with the shards that replied | Retry failed shards within the latency budget, or return an explicit partial-result status |

If a stadium cell concentrates writes on one owner, store its members across buckets such as `hash(driver_id) mod 8`. Include the bucket in the partition key, such as `(cell, bucket)`, and route buckets across distinct owners. Each driver update writes to one bucket within the cell. A query for that cell reads all eight buckets, so the number of owners contacted can increase even though the number of candidate drivers stays the same.

For partial shard replies, decide whether the caller can act on an incomplete result. A missing shard can contain the closest driver even when every returned candidate has an exact distance. Track shard completeness alongside latency so the client can retry or handle a flagged partial result. During a resolution change, keep readers on the complete old index until the new index includes all writes up to the agreed cutover version.

## 15. Interview and design checks

Start by stating the distance model, radius or nearest-`K` requirement, result limit, and acceptable location age. Show how one write stores the location and how one read finds every cell that could contain a match. Explain which candidates get filtered, how cross-shard reads are handled, and what protects assignment if two requests select the same driver.

<details><summary>1. A charger is 400 m away in a cell two columns east. Can a 3×3 search followed by an exact filter find it?</summary><p>No. The cell is outside the searched neighborhood. Cover the 400 m query region first, then compute distance from the original coordinates. A brute-force comparison over the same snapshot should include the charger in both results.</p></details>

<details><summary>2. A bike rental search needs the nearest five bikes with no initial radius. A fully covered 500 m search returns four bikes inside the circle and three extra candidates outside it. Can you stop?</summary><p>Expand the covered radius. The fifth candidate from the current cell set can be outside 500 m, and an unsearched cell may contain a closer bike. Stop when you have five qualifying bikes inside a fully covered radius or reach the service's search limit.</p></details>

<details><summary>3. A zone lookup returns a rider outside the polygon but inside its bounding box. How do you fix it, and where does the boundary policy go?</summary><p>Keep the box check to select candidates, and run the point-in-polygon predicate before returning a zone. Choose whether the polygon's boundary qualifies and use a predicate with that convention.</p></details>

<details><summary>4. An index returns a stale driver but omits a driver whose location just moved into range. Which problem can a read of the latest records fix?</summary><p>Re-reading the latest records can reject the stale candidate. The omitted driver never entered the candidate list. Check the versioned location update and the index's measured freshness, then decide how the service handles lag.</p></details>

<details><summary>5. A prefix scan for 9q8yy uses 9q8yyz as its exclusive end. Which rows can disappear?</summary><p>Rows in cell 9q8yyz are still descendants of 9q8yy. Use 9q8yz as the exclusive end so the scan includes every valid descendant.</p></details>

<details><summary>6. Your S2 cover returns nine cells when the system can read only eight ranges. What can you change?</summary><p>Try a coarser covering or merge ranges where the extra candidates fit the budget, then still apply the polygon check. Dropping a covering cell can miss qualifying points.</p></details>

<details><summary>7. A driver moves from A to B at version 8. A retry tries to insert the driver into A at version 7. Which state rejects it?</summary><p>A keeps an absent marker at version 8 after the move. The store compares the incoming version with that marker and rejects version 7. If the retirement had erased the membership and its version, the stale retry could look like a new insertion.</p></details>

## 16. Related designs

- [Ride Matching](../10-problems/04-ride-matching.md) follows the location index through updates, sharding, and assignment.
- [Specialized data structures](00-overview.md) puts spatial lookup alongside other techniques for reducing query work.
