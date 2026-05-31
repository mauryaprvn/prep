# Data Structures for Scale

> A staff-level module on the data structures that stop being optional once `N` gets large: spatial indexes, probabilistic sketches, and verifiable/ordered structures. Each note is a self-contained interview-prep walkthrough with intuition, Go implementations, diagrams, and production framing.

## The one question this module answers

Every structure here exists to answer one uncomfortable question:

> *What do you do when the honest, exact, textbook answer no longer fits in memory, in the latency budget, or in a single machine?*

A `map[string]bool` is a perfect set — until "the set" is every URL the crawler has ever seen and it no longer fits in RAM on any box you can afford. `SELECT COUNT(DISTINCT user_id)` is a perfect cardinality — until it's *fourteen billion* rows arriving as a firehose and you have 12 KB to spend per metric. A B-tree range scan over `(lat, lng)` is fine — until "find the 20 nearest drivers" has to return in 10 ms while a million drivers move every second.

The move, every single time, is the same trade:

```text
Give up a little  →  to win a lot
   exactness            space
   generality           latency
   "for every N"        coordination-freedom
```

You will say "approximately," "probably," or "within a bounded error" out loud, and in exchange you get a structure whose cost stops scaling with `N`. That sentence — *what exactly did you give up, and is it the right thing to give up here?* — is the staff-level conversation. This module trains you to have it.

---

## The landscape

The twelve structures fall into three families, each defined by the kind of query it makes cheap.

![The three families of scale data structures and the query each one makes cheap](assets/index/01-landscape.svg)

- **Spatial indexes** make *"what is near here?"* cheap. They turn 2-D coordinates into something one-dimensional and sortable (Geohash, S2, H3) or into a tree that prunes whole regions (Quad Trees, R-Trees). This is the family behind ride-matching, "restaurants near me," and geofencing.
- **Probabilistic sketches** make *"have I seen this / how many / how often / how similar?"* cheap by refusing to store the elements at all. They keep a fixed-size summary and answer with a bounded error (Bloom & Cuckoo filters for membership, HyperLogLog for cardinality, Count-Min for frequency, MinHash for similarity). This is the family behind dedup at firehose scale, cache-miss avoidance, heavy-hitter detection, and near-duplicate clustering.
- **Ordered & verifiable structures** give you the *guarantees* the sketches gave up — order and integrity — but with mechanics built for concurrency and distribution (Skip Lists for lock-friendly ordered access, Merkle Trees for "are these two replicas the same, and where do they differ?").

---

## Journey map

Read them in any order, but they stack roughly simple → subtle within each family. Each note opens with the problem shape, builds the structure from intuition, gives a complete Go implementation, then closes with tuning, failure modes, and interview framing.

| # | Note | The query it makes cheap | Core trade |
| --- | --- | --- | --- |
| 1 | **Introduction** (this page) | — | the whole module's thesis |
| 2 | [Geohash](geohash.md) | "what is near here?" via sortable strings | precision ↔ prefix length; edge effects |
| 3 | [Quad Trees](quad-trees.md) | "what is in this box?" via recursive subdivision | adapts to density; can skew |
| 4 | [R-Trees](r-trees.md) | "what overlaps this rectangle?" for real extents | overlap ↔ query pruning |
| 5 | [S2 and H3](s2-and-h3.md) | global cells with clean neighbors & hierarchy | sphere geometry ↔ implementation cost |
| 6 | [Bloom Filters](bloom-filters.md) | "have I *definitely not* seen this?" | false positives, no deletes |
| 7 | [Cuckoo Filter](cuckoo-filter.md) | membership **with deletes** | deletes & better locality ↔ insert can fail |
| 8 | [HyperLogLog](hyperloglog.md) | "how many *distinct*?" in ~12 KB | ~2% error, mergeable |
| 9 | [Count-Min Sketch](count-min-sketch.md) | "how often did I see *x*?" | over-counts, never under |
| 10 | [MinHash](minhash.md) | "how *similar* are these two sets?" | estimate ↔ number of hashes |
| 11 | [Skip Lists](skip-lists.md) | ordered access that's easy to make concurrent | randomized balance ↔ worst case |
| 12 | [Merkle Trees](merkle-trees.md) | "are these replicas equal, and *where* do they differ?" | hashing cost ↔ cheap diff/proof |

> **Spatial family, one sitting:** [Geospatial Indexing](geospatial-indexing.md) covers Geohash, Quadtree, R-tree, S2, and H3 together as a single staff-interview walkthrough — the shared "candidates, then exact geometry" pipeline, the boundary trap, a Go Geohash, and the decision table for which one to reach for.


---

## Exact vs. approximate: the picture to keep in your head

The reason this whole module exists lives in one graph. Exact structures pay for every distinct element forever; sketches pay a fixed price and absorb the growth into a small, *bounded*, tunable error.

![Memory of exact structures grows with N while a sketch stays flat with a bounded error band](assets/index/02-exact-vs-approx.svg)

The sketch line being flat is the entire point. A HyperLogLog counting 1 thousand or 1 billion distinct items uses the **same 12 KB**. A Bloom filter sized for 1 billion items at 1% error is ~1.2 GB whether you query it once or a trillion times. You stopped paying per element; you started paying per *unit of accuracy*. Staff candidates can state where that line should sit for a given SLO and budget.

---

## A decision guide

When the exact structure is too big or too slow, this table is the reflex:

| You need to… | …at a scale where exact breaks | Reach for |
| --- | --- | --- |
| Find points near a location | millions of moving points, ms latency | **Geohash / S2 / H3** (sortable cells), **Quad/R-Tree** (in-memory pruning) |
| Index rectangles / real extents (not just points) | maps, CAD, "which delivery zones cover me" | **R-Tree** |
| Ask "have I seen this key?" | set doesn't fit in RAM | **Bloom filter** (no deletes) or **Cuckoo filter** (deletes) |
| Avoid a pointless disk/DB lookup | most lookups miss | **Bloom filter** in front of the store (LSM trees, CDNs) |
| Count distinct things | billions of events, tiny budget | **HyperLogLog** |
| Find heavy hitters / top-K / per-key rates | high-cardinality streaming keys | **Count-Min Sketch** |
| Cluster near-duplicates / dedup documents | corpus too big for pairwise compare | **MinHash** (+ LSH) |
| Keep an ordered structure that's easy to make concurrent | hot in-memory index | **Skip List** |
| Reconcile two large datasets and find the delta cheaply | replicas, backups, blockchains, Git | **Merkle Tree** |

---

## How these show up in a staff interview

You rarely get asked "implement a Bloom filter" cold (though it happens). More often one of these is the *unlock* in a larger system-design question, and the signal the interviewer is watching for is whether you reach for it **unprompted** and can **defend the trade**:

- *"Design a web crawler / URL shortener / 'have I emailed this person'."* → Bloom or Cuckoo filter so the dedup set fits in memory; you must volunteer the false-positive consequence and what a false positive *costs here*.
- *"Design analytics for unique daily visitors across 200 services."* → HyperLogLog, and the killer detail is **mergeability**: each service keeps its own sketch, you union them for a global count with no re-scan.
- *"Design Uber/DoorDash matching / proximity search."* → Geohash or S2 for the sortable cell key, and you must handle the **boundary problem** (the nearest driver may sit one cell over).
- *"Design a rate limiter / find the top 100 noisy tenants."* → Count-Min Sketch for per-key frequency without a counter per key.
- *"Design Dynamo/Cassandra anti-entropy / how does Git/Bitcoin compare state."* → Merkle Trees for `O(log n)` diffing instead of shipping everything.

The structures are the easy part. The interview is won on: **what error did you accept, why is it acceptable for *this* SLO, how do you tune it, and how does it fail in production.** Every note in this module ends on exactly those four points.

---

## Shared vocabulary

A few terms recur across the notes; pin them once:

- **Cardinality** — the number of *distinct* elements (what HyperLogLog estimates).
- **False positive** — the structure says "yes/present" when the truth is "no." Bloom and Cuckoo filters have these; the discipline is making a false positive *cheap* (a wasted lookup), never *wrong* (a lost write).
- **One-sided error** — error that only goes one direction. Bloom: no false negatives. Count-Min: never under-counts. Knowing which side is safe is how you place these structures so the error lands somewhere harmless.
- **Mergeable / composable** — two sketches built independently can be combined into the sketch of the union (HyperLogLog, Bloom via OR, Count-Min via add). This is what makes them work in sharded, distributed systems.
- **Space–accuracy knob** — every sketch has one dial (bits per element, registers, width × depth, number of hashes) that trades memory for error. Staff answers always name the dial and where to set it.

---

## How to use this module

1. Start with the family you're weakest on; within a family, top-to-bottom in the journey map.
2. For each note: understand the **problem shape** and **invariant** before reading code. The code is the easy part once the picture is right.
3. Be able to **whiteboard the core diagram from memory** — the bit array, the register array, the cell grid, the hash tree. The diagram *is* the explanation.
4. For each structure, rehearse the four-line close out loud: *what it gives up · how to tune it · where the error lands · how it fails in prod.*
5. Every implementation here is idiomatic Go you can type from memory under time pressure — that's the bar these notes are written to.

> Source-of-truth lives in this folder under `markdown/`. Diagrams are committed SVGs under `assets/<note>/`. PDFs are generated to the mirrored `pdf/` tree by the repo's normal build.
