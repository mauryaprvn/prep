# Graphs

Audience: Senior and staff interviews
Language: Go 1.22
Goal: build every graph algorithm as a controlled variation of one traversal skeleton, then layer relaxation, union, and time-stamps on top.

This note is intentionally not a list of named problems. The flow is:

```text
relation -> representation -> traversal skeleton -> variation -> named problems -> code
```

Each section assumes the previous one. The shortest-path section reuses the BFS skeleton with a relaxation rule; the MST section reuses Dijkstra's to-visit list; the SCC section reuses DFS time-stamps. When you understand the spine, the named problems fall out one variation at a time.

---

## 1. A Graph Is Just A Relation

A graph is a pair `(V, E)` where `V` is a set of entities and `E ⊆ V × V` is a relation on them. Every graph problem is a question about that relation:

- "Is this relation reachable?" -> traversal
- "What is the cheapest path through this relation?" -> shortest path
- "Can I order this relation into a sequence with no contradictions?" -> topological sort
- "How many equivalence classes does this relation have?" -> connected components / SCC
- "Which edges are critical to the relation?" -> bridges / articulation points

![Graph as a relation](assets/graph-staff-interview-prep-go/graph-as-relation.svg)

The first staff-level move is to recognize when a problem is secretly a graph problem. The trigger words are: *dependency*, *prerequisite*, *reach*, *connected*, *cycle*, *path*, *transform one state to another*, *minimum cost / fewest steps*, *islands*, *flood*, *order*.

The second move is to choose the right vertex and edge definition. In *Word Ladder*, the vertex is a 5-letter string and the edge is "differs by one letter." In *Cheapest Flights Within K Stops*, the vertex is `(city, hops_used)` because the constraint cannot be folded into a pure city graph. Pick the wrong state and the algorithm collapses.

```text
hidden-graph clues:
  "transform A into B"          -> state-space BFS / Dijkstra
  "prerequisite"                -> directed graph + topo sort
  "minimum cost / time / steps" -> Dijkstra or BFS
  "islands / regions / flood"   -> grid-as-graph
  "groups / merge / friend"     -> union-find
  "all reachable pairs"         -> Floyd-Warshall or repeated BFS
```

---

## 2. Representations: Choose By What You Will Ask

The same relation has three storage shapes. They are not interchangeable; they trade memory for query speed for iteration speed.

![Three representations of the same graph](assets/graph-staff-interview-prep-go/representations.svg)

| Representation | Space | "Is there an edge u-v?" | "Iterate neighbors of u" |
| --- | --- | --- | --- |
| Adjacency list | `O(V + E)` | `O(deg(u))` | `O(deg(u))` |
| Adjacency matrix | `O(V²)` | `O(1)` | `O(V)` |
| Edge list | `O(E)` | `O(E)` | `O(E)` |

Defaults:

- **Adjacency list** is the workhorse. Use it unless the problem says otherwise.
- **Adjacency matrix** when `V ≤ ~500`, you need `O(1)` edge lookup, or the algorithm is Floyd-Warshall.
- **Edge list** when the algorithm scans edges as a batch (Bellman-Ford, Kruskal's MST).
- **Implicit graph** when the vertex is a state (grid cell, string, board) and edges are computed on the fly. No allocation.

```go
// Adjacency list, weighted, directed.
type Edge struct {
	To     int
	Weight int
}
graph := make([][]Edge, n)
graph[u] = append(graph[u], Edge{To: v, Weight: w})
```

```go
// Edge list, used by Bellman-Ford and Kruskal.
type EdgeRec struct {
	U, V, W int
}
edges := []EdgeRec{{u, v, w}, ...}
```

Storage decision is not cosmetic. It changes the algorithm's complexity directly. Bellman-Ford on an edge list is `O(V·E)`. On a matrix it is `O(V³)`. On the wrong list it is wrong.

---

## 3. The Universal Traversal Skeleton

Every graph traversal — BFS, DFS, Dijkstra, Prim, Bellman-Ford-via-queue, 0-1 BFS — is the same loop with two structures: a *seen* set so we don't loop forever, and a *to-visit list* of vertices we have discovered but not yet processed.

> Textbooks call the to-visit list the **frontier**. It's the same thing: the boundary between "already explored" and "not yet touched". We'll use "to-visit list" in this note because it makes the next decision obvious — *in what order do we pop the next item?*

```text
seen      := { source }
to-visit  := [ source ]
while to-visit is not empty:
    u := pop one vertex from to-visit
    for each neighbor v of u:
        if v not seen (or we found a better path to v):
            mark v seen / update dist[v]
            add v to to-visit
```

![The traversal skeleton: seen set + to-visit list](assets/graph-staff-interview-prep-go/traversal-skeleton.svg)

What changes between algorithms is exactly two things: **which end of the to-visit list we pop from**, and **what counts as "a better path"**.

| Algorithm | To-visit list shape | Pop rule | "Better path" rule |
| --- | --- | --- | --- |
| BFS | FIFO queue | oldest first | first visit wins (unweighted distance) |
| DFS | LIFO stack / recursion | newest first | first visit wins, but reach deepest first |
| Dijkstra | min-heap by `dist[v]` | smallest known distance first | `dist[u] + w(u,v) < dist[v]` |
| 0-1 BFS | deque, 0-weight pushes to front, 1-weight to back | front first | same as Dijkstra, weights ∈ {0, 1} |
| Bellman-Ford | edge list, scanned V−1 times | no ordering — relax everything every round | same relaxation, no list ordering |
| Prim's MST | min-heap by edge weight | cheapest border edge first | `w(u,v) < bestEdgeInto[v]` |

The variation dimension is *what does the to-visit list hand you next*. Swap the container, you get a new algorithm. This is the spine of the rest of the note.

```go
// Skeleton: the only thing that changes is `toVisit` and the `better` check.
func traverse(g [][]Edge, src int) {
	seen := make([]bool, len(g))
	seen[src] = true
	toVisit := []int{src}
	for len(toVisit) > 0 {
		u := toVisit[0]
		toVisit = toVisit[1:] // pop oldest -> BFS; pop newest -> DFS; pop smallest dist -> Dijkstra
		for _, e := range g[u] {
			if !seen[e.To] {
				seen[e.To] = true
				toVisit = append(toVisit, e.To)
			}
		}
	}
}
```

---

## 4. BFS: Distance From A Source In Unweighted Graphs

**Invariant:** at the moment BFS dequeues a vertex `u`, the recorded `dist[u]` is the shortest unweighted distance from the source to `u`.

This invariant survives because BFS processes vertices in non-decreasing distance order. The queue cannot hand you a vertex of distance `k+1` before all `k` vertices are drained.

![BFS level wave from a single source](assets/graph-staff-interview-prep-go/bfs-levels.svg)

```go
// Shortest distance from src in an unweighted graph.
func bfs(adj [][]int, src, n int) []int {
	dist := make([]int, n)
	for i := range dist {
		dist[i] = -1
	}
	dist[src] = 0
	q := []int{src}
	for len(q) > 0 {
		u := q[0]
		q = q[1:]
		for _, v := range adj[u] {
			if dist[v] == -1 {
				dist[v] = dist[u] + 1
				q = append(q, v)
			}
		}
	}
	return dist
}
```

The next four subsections are *one-dimensional changes* to this loop.

### 4.1 Variation: Multi-Source BFS

**The problem shape.** "For every cell in this grid, find the distance to its *nearest* source — where source can be any of many cells." LC 542 (every `1` finds the nearest `0`), LC 994 (every fresh orange finds the nearest rotten one), LC 1162 (every water cell finds the farthest nearest-land).

**The naive idea, and why it loses.** Run a single-source BFS from each source, take the minimum. With `S` sources and `N` cells that costs `O(S · N)`. For LC 542 on a 500×500 grid with half the cells as sources, that is 30B operations.

**What we tweak:** the *initial* contents of the to-visit list. Instead of one source pushed at distance 0, push *every* source at distance 0 before the loop begins.

![Multi-source BFS: all sources start at distance zero](assets/graph-staff-interview-prep-go/multi-source-bfs.svg)

**Why this is one BFS and not many.** Look back at the BFS correctness condition: "when we pop `u`, `dist[u]` is final." The only thing the proof actually needs is that *every vertex currently in the to-visit list has the smallest known distance*. With one source that bootstraps trivially. With many sources all seeded at 0, the same condition is true on day zero — the to-visit list contains a bag of dist-0 vertices, then expands outward as one combined wave. Every cell is reached by *the closest source's* wave because the closest source's wave gets there first.

Think of it as `S` ripples expanding through the same pond. They run in lockstep at one cell per second. Every cell records the first ripple that touches it — which is, by definition, the ripple from its nearest source. Total work: `O(N)`, not `O(S · N)`.

**Implementation subtlety.** Seed every source at dist 0 *before* the loop, not as you discover them. If you push the second source while processing the first, it goes in at distance 1, not 0, and the answer is wrong for cells closer to the second source.

**Problem family**

- [LC 542 — 01 Matrix](https://leetcode.com/problems/01-matrix/): for each `1` find the distance to the nearest `0`. Seed every `0` at dist 0.
- [LC 994 — Rotting Oranges](https://leetcode.com/problems/rotting-oranges/): minutes until every fresh orange rots; multiple rotten oranges are the t=0 sources.
- [LC 1162 — As Far From Land As Possible](https://leetcode.com/problems/as-far-from-land-as-possible/): water cell whose nearest land is the farthest; sources are every land cell.
- TakeUForward: nearest cell with `1` from every `0` — same multi-source pattern as LC 542.

```go
// Multi-source: seed every source at dist 0.
for r := 0; r < rows; r++ {
	for c := 0; c < cols; c++ {
		if grid[r][c] == 0 {
			dist[r][c] = 0
			q = append(q, [2]int{r, c})
		}
	}
}
```

### 4.2 Variation: BFS On An Implicit Graph

**The problem shape.** "Transform string A into string B in fewest one-letter mutations, where every intermediate string must be in a given dictionary" (LC 127 Word Ladder). The graph is enormous — for length-5 words there could be `26^5 ≈ 12M` vertices — and the problem hands you a wordlist of maybe 5,000 words. Building an adjacency list by comparing every pair of words is `O(W² · L)`. There has to be a better way.

**What we tweak:** how we enumerate neighbors. Instead of looking up `adj[u]` in a stored table, we *compute* `next(u)` on demand from the structure of the problem itself. The graph never exists in memory; we materialize one vertex's edges only when we pop that vertex.

**How `next(u)` actually works for Word Ladder.** For each position `i` in the word `u`, replace `u[i]` with every other letter `c ≠ u[i]` and check the dictionary. Each surviving string is a neighbor. The cost is `O(L · 26)` per word — independent of dictionary size.

![next(u) for Word Ladder: try every letter at every position](assets/graph-staff-interview-prep-go/implicit-next.svg)

```text
u = "hit"
position 0:  *it → ait, bit, cit, dit, ..., zit  → keep those in dict → {bit, hit→skip}
position 1:  h*t → hat, hbt, hct, hdt, ..., hzt → keep those in dict → {hat, hot, hut}
position 2:  hi* → hia, hib, hic, ...,         hiz → keep those in dict → {him? his?}
```

The same idea generalizes:

- **Open the Lock (LC 752)** — `next("0000")` turns each of the 4 wheels ±1, producing 8 neighbors. Dead-ends are just dictionary words we refuse to visit.
- **Sliding Puzzle (LC 773)** — `next(board)` swaps the blank with each of its 2–4 orthogonal neighbors. Encode the 2×3 board as a 6-character string so the seen-set is hashable.
- **Snakes and Ladders (LC 909)** — `next(square)` is `square+1 … square+6`, then redirect through any snake or ladder. The dice is your edge generator.

**The deeper trick: pattern buckets.** For Word Ladder specifically, `O(W · L · 26)` is fine but a tighter `O(W · L)` solution pre-buckets every word under each "wildcard pattern" it matches. `"hot"` belongs to patterns `*ot`, `h*t`, `ho*`. Then `next("hot")` is the union of those three buckets minus `"hot"` itself. The same bucket lookup is also what makes bidirectional BFS (§4.4) on Word Ladder fast.

```text
bucket "h*t" : { hat, hbt? no, hit, hot, hut }
bucket "*ot" : { bot? no, cot? no, dot, got? no, hot, lot, not? no, pot, rot, sot? no, tot? no }
bucket "ho*" : { hoe? no, hop, hot, how? }
```

Now back to the original framing: **we don't store edges, we generate them**. The cost of materializing a vertex's edges is the cost of one neighbor-generation call. We pay only for the part of the graph we actually explore.

```go
// LC 127: Word Ladder. Vertex = word, edge = one-letter mutation.
func ladderLength(begin, end string, words []string) int {
	dict := make(map[string]bool)
	for _, w := range words {
		dict[w] = true
	}
	if !dict[end] {
		return 0
	}
	q := []string{begin}
	seen := map[string]bool{begin: true}
	steps := 1
	for len(q) > 0 {
		next := q[:0]
		for _, w := range q {
			if w == end {
				return steps
			}
			b := []byte(w)
			for i := 0; i < len(b); i++ {
				orig := b[i]
				for c := byte('a'); c <= 'z'; c++ {
					if c == orig {
						continue
					}
					b[i] = c
					nb := string(b)
					if dict[nb] && !seen[nb] {
						seen[nb] = true
						next = append(next, nb)
					}
				}
				b[i] = orig
			}
		}
		q = next
		steps++
	}
	return 0
}
```

Notice the layer-by-layer drain (the `q[:0]` reuse). When you want to know which BFS layer holds the answer, draining a whole level at a time is cleaner than carrying `(node, depth)` pairs.

**Problem family**

- [LC 127 — Word Ladder](https://leetcode.com/problems/word-ladder/): shortest one-letter-mutation chain from `begin` to `end`; vertices are words, edges are mutations.
- [LC 752 — Open the Lock](https://leetcode.com/problems/open-the-lock/): fewest single-digit wheel turns to reach the target while avoiding dead-ends. Vertex = 4-digit state.
- [LC 773 — Sliding Puzzle](https://leetcode.com/problems/sliding-puzzle/): minimum moves to sort a 2×3 board. Vertex = board permutation as a 6-char string.
- [LC 909 — Snakes and Ladders](https://leetcode.com/problems/snakes-and-ladders/): minimum dice rolls to reach the last square; each square is a vertex, dice rolls are edges.

### 4.3 Variation: 0-1 BFS

**The problem shape.** A weighted graph where every edge weight is `0` or `1`. The natural examples: a grid where moving in the "current direction" is free but turning costs 1 (LC 1368), or where empty cells cost 0 to enter and obstacles cost 1 to clear (LC 2290). Dijkstra solves it in `O((V+E) log V)`. We can do `O(V+E)` because the weight set is so small.

**Why a normal BFS queue is wrong.** BFS's correctness rests on one rule: *when we pop `u`, `dist[u]` is final*. That rule survives only if the to-visit list always hands us vertices in non-decreasing distance order. With weights `{0, 1}` it can fail. Trace this graph:

```text
       0
   s ─────► a
   │        │
 1 │        │ 0
   ▼        ▼
   b ─────► c
       1
```

Push `s` (dist 0). Process `s`, push `a` with dist 0 to the back, push `b` with dist 1 to the back. Queue: `[a, b]`. Pop `a` (dist 0) ✓. From `a` we relax edge `a→c` (weight 0); set `dist[c] = 0`, push `c`. Queue: `[b, c]`. Pop `b` (dist 1). We were about to pop `c` (dist 0) *after* `b` (dist 1) — the queue is no longer distance-monotone. If `b` had any outgoing edge to a vertex we have not yet relaxed, the algorithm would compute a stale distance from `b` before seeing `c`'s shorter route.

The deeper failure: a normal BFS marks a vertex "seen" on first push. With 0-edges, the *first* push of `v` is not necessarily its best distance. To fix it we either (a) allow re-visits — which is Dijkstra — or (b) reorder the to-visit list so the rule "smallest distance first" holds again. Option (b) is 0-1 BFS.

**The deque rule.** Use a double-ended queue. When relaxing edge `(u, v, w)` and the new distance is better:

- weight `0` → push `v` to the **front** of the deque
- weight `1` → push `v` to the **back** of the deque

![0-1 BFS: deque preserves the distance-monotone pop order](assets/graph-staff-interview-prep-go/01-bfs-deque.svg)

**Why it works.** The invariant we maintain is: the deque always contains entries whose distances differ by at most 1, with the smaller distance at the front. A 0-edge from `u` produces a neighbor at the same distance as `u` — it belongs in the same "layer" as `u`, so we put it at the front so it's processed next. A 1-edge produces a neighbor at distance `dist[u] + 1` — it belongs in the next layer, so we put it at the back. At every step, the front of the deque has the minimum currently-known distance. That is exactly what Dijkstra's priority queue does — but the deque does it in `O(1)` per operation instead of `O(log V)`.

**Tracing the fix on the same graph.** Push `s` (dist 0) at the back. Pop `s`. Edge `s→a` is weight 0 → push `a` to *front*; edge `s→b` is weight 1 → push `b` to *back*. Deque: `[a, b]`. Pop `a` (dist 0). Edge `a→c` weight 0 → push `c` to *front*. Deque: `[c, b]`. Now `c` (dist 0) is processed *before* `b` (dist 1) — distance-monotone restored.

**Caveat: lazy popping.** Because we may push the same vertex twice (once via a longer 1-edge route, once via a shorter 0-edge route), the deque can contain stale entries. The standard fix is to skip a popped entry whose stored distance is worse than the current `dist[v]`. The Go code below uses the simpler "tighten on push" version, which works because the deque order guarantees we relax through `v` only when we first pop it.

```go
// 0-1 BFS on weights in {0,1}.
func zeroOneBFS(adj [][]Edge, src, n int) []int {
	const INF = math.MaxInt32
	dist := make([]int, n)
	for i := range dist {
		dist[i] = INF
	}
	dist[src] = 0
	dq := list.New()
	dq.PushBack(src)
	for dq.Len() > 0 {
		uEl := dq.Front()
		dq.Remove(uEl)
		u := uEl.Value.(int)
		for _, e := range adj[u] {
			nd := dist[u] + e.Weight
			if nd < dist[e.To] {
				dist[e.To] = nd
				if e.Weight == 0 {
					dq.PushFront(e.To)
				} else {
					dq.PushBack(e.To)
				}
			}
		}
	}
	return dist
}
```

**Problem family**

- [LC 1368 — Minimum Cost to Make at Least One Valid Path in a Grid](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/): each cell has a fixed arrow; following it costs 0, flipping it costs 1. Classic 0-1 BFS.
- [LC 2290 — Minimum Obstacle Removal to Reach Corner](https://leetcode.com/problems/minimum-obstacle-removal-to-reach-corner/): minimum blocks to clear; empty cell = weight 0, obstacle = weight 1.
- Codeforces classics on door-toggle grids — flipping a door costs 1, walking through an open one is free.

### 4.4 Variation: Bidirectional BFS

**The problem shape.** Same as plain BFS — shortest unweighted path from `s` to `t` — but the branching factor is large and we know *both* endpoints up front.

**The motivation, with arithmetic.** Each BFS layer explores `b` times as many vertices as the previous one. To reach depth `d` we touch `b^0 + b^1 + ... + b^d ≈ b^d` vertices. If instead two BFS waves grow from both ends and meet in the middle at depth `d/2`, the total work is `2 · b^(d/2)`. For Word Ladder with `b ≈ 50` (legal one-letter mutations) and `d = 10`, that's the difference between `10^17` and `2 · 10^8` — about a billion-fold speedup.

**What we tweak:** run *two* BFSs simultaneously, one growing forward from `begin` and one growing backward from `end`. Stop the instant the two waves touch.

```text
   begin ●─────────►◄─────────● end
         |  forward |backward |
         |   wave   |   wave  |
                 collision
                 = answer
```

**Why "expand the smaller side."** The two waves are roughly the same size at start and grow at rate `b` per step. If one side ever becomes smaller (e.g., the graph is denser on one side), expanding that side is cheaper per step. Always picking the smaller side keeps the work balanced and is the standard trick that makes bidirectional consistently faster, not just sometimes.

**The collision test.** When we generate neighbor `v` of `u` on the forward side, we check `v ∈ backwardSeen`. If yes, the path `begin → ... → u → v → ... → end` has length `dist_fwd[u] + 1 + dist_back[v]`, and *that* is the shortest path. We don't need to keep going on either side.

```text
forwardSeen  := {begin: 0}
backwardSeen := {end:   0}
forward      := {begin}
backward     := {end}
loop:
  swap so `forward` is the smaller side
  next := {}
  for each u in forward:
    for each neighbor v of u:
      if v in backwardSeen: return forwardSeen[u] + 1 + backwardSeen[v]
      if v not in forwardSeen:
        forwardSeen[v] = forwardSeen[u] + 1
        next.add(v)
  forward = next
```

**Subtle correctness point.** The first time the waves touch is *not* necessarily the optimum — they could meet at a non-shortest collision if you check too eagerly. The safe rule is: at the start of expanding a layer, check whether *any* current forward vertex is already in `backwardSeen`. That gives you the shortest meet, and it is the simplest invariant to defend on a whiteboard.

**Problem family**

- [LC 127 — Word Ladder](https://leetcode.com/problems/word-ladder/): the optimized form most editorials show — BFS from both `begin` and `end`, swap the smaller side each round.
- Any state-space problem with a known goal and big branching factor — bidirectional cuts the explored area from `b^d` to `2·b^(d/2)`.

---

## 5. DFS: The Same Skeleton With A Stack

Replace the BFS queue with a stack and you get DFS. In practice we write DFS recursively because the call stack *is* the stack.

```go
func dfs(adj [][]int, u int, visited []bool) {
	visited[u] = true
	for _, v := range adj[u] {
		if !visited[v] {
			dfs(adj, v, visited)
		}
	}
}
```

DFS does not give you shortest path. What it gives you is a **DFS tree** over the graph, and the edges of the original graph partition into four classes by where they land in that tree:

![DFS tree edges: tree / back / forward / cross](assets/graph-staff-interview-prep-go/dfs-tree-edges.svg)

| Edge class | Meaning | Used to detect |
| --- | --- | --- |
| Tree edge | Edge used to discover a new vertex | builds the DFS tree |
| Back edge | Edge to an ancestor of `u` in the DFS tree | cycle (directed graph) |
| Forward edge | Edge to a descendant via a non-tree path | only in directed graphs |
| Cross edge | Edge between unrelated subtrees | only in directed graphs |

Every named "DFS problem" is *what you do with the tree*. The next three subsections each pick one thing.

### 5.1 DFS Variation: Cycle Detection

**Directed graphs.** We need to distinguish "I am still exploring an ancestor's subtree" from "I already finished this vertex." A boolean visited bit is not enough — it cannot tell those two cases apart. We use a 3-coloring:

- `WHITE` = unvisited
- `GRAY` = on the current recursion stack
- `BLACK` = fully explored

A back edge is exactly an edge to a `GRAY` vertex.

![3-color DFS for cycle detection](assets/graph-staff-interview-prep-go/cycle-coloring.svg)

```go
const (
	WHITE = 0
	GRAY  = 1
	BLACK = 2
)

func hasCycleDirected(adj [][]int, n int) bool {
	color := make([]int, n)
	var dfs func(u int) bool
	dfs = func(u int) bool {
		color[u] = GRAY
		for _, v := range adj[u] {
			if color[v] == GRAY {
				return true // back edge
			}
			if color[v] == WHITE && dfs(v) {
				return true
			}
		}
		color[u] = BLACK
		return false
	}
	for i := 0; i < n; i++ {
		if color[i] == WHITE && dfs(i) {
			return true
		}
	}
	return false
}
```

**Undirected graphs.** Every edge appears twice (`u-v` and `v-u`), so the "back to parent" edge would falsely flag a cycle. The fix is to pass the parent and ignore the immediate edge back.

```go
func hasCycleUndirected(adj [][]int, n int) bool {
	visited := make([]bool, n)
	var dfs func(u, parent int) bool
	dfs = func(u, parent int) bool {
		visited[u] = true
		for _, v := range adj[u] {
			if !visited[v] {
				if dfs(v, u) {
					return true
				}
			} else if v != parent {
				return true
			}
		}
		return false
	}
	for i := 0; i < n; i++ {
		if !visited[i] && dfs(i, -1) {
			return true
		}
	}
	return false
}
```

**Problem family**

- [LC 207 — Course Schedule](https://leetcode.com/problems/course-schedule/): can you finish all courses given prerequisites? A directed cycle in the prereq graph means unsatisfiable.
- [LC 261 — Graph Valid Tree](https://leetcode.com/problems/graph-valid-tree/): an undirected graph is a tree iff it is connected, has `n-1` edges, and has no cycle.
- [LC 802 — Find Eventual Safe States](https://leetcode.com/problems/find-eventual-safe-states/): list vertices from which every path ends at a terminal — exactly the vertices not on any cycle.
- [LC 1059 — All Paths from Source Lead to Destination](https://leetcode.com/problems/all-paths-from-source-lead-to-destination/): every walk from `src` must terminate at `dst`; cycle anywhere on a reachable path is a fail.

### 5.2 DFS Variation: Topological Sort By Post-Order

**Invariant:** in a DAG, finishing DFS at `u` means every descendant of `u` has already finished. Push `u` onto a stack on the *way back* — reverse the stack and you have a topological order.

![DFS post-order produces a topological order](assets/graph-staff-interview-prep-go/topo-postorder.svg)

```go
func topoDFS(adj [][]int, n int) []int {
	color := make([]int, n)
	order := make([]int, 0, n)
	var dfs func(u int) bool
	dfs = func(u int) bool {
		color[u] = GRAY
		for _, v := range adj[u] {
			if color[v] == GRAY {
				return false // cycle: not a DAG
			}
			if color[v] == WHITE && !dfs(v) {
				return false
			}
		}
		color[u] = BLACK
		order = append(order, u) // post-order
		return true
	}
	for i := 0; i < n; i++ {
		if color[i] == WHITE && !dfs(i) {
			return nil
		}
	}
	// reverse order
	for i, j := 0, len(order)-1; i < j; i, j = i+1, j-1 {
		order[i], order[j] = order[j], order[i]
	}
	return order
}
```

### 5.3 The BFS Dual: Kahn's Algorithm

**What we tweak:** trade the recursion stack for an *indegree counter*. A vertex is ready to emit when its indegree drops to zero.

![Kahn's wave: peel sources, decrement indegree](assets/graph-staff-interview-prep-go/topo-kahns-wave.svg)

```go
func topoKahn(adj [][]int, n int) []int {
	indeg := make([]int, n)
	for u := 0; u < n; u++ {
		for _, v := range adj[u] {
			indeg[v]++
		}
	}
	q := []int{}
	for i := 0; i < n; i++ {
		if indeg[i] == 0 {
			q = append(q, i)
		}
	}
	order := make([]int, 0, n)
	for len(q) > 0 {
		u := q[0]
		q = q[1:]
		order = append(order, u)
		for _, v := range adj[u] {
			indeg[v]--
			if indeg[v] == 0 {
				q = append(q, v)
			}
		}
	}
	if len(order) != n {
		return nil // cycle
	}
	return order
}
```

The two algorithms are duals:

| Dimension | DFS post-order | Kahn's BFS |
| --- | --- | --- |
| Direction | sink-first, reverse | source-first, forward |
| Cycle signal | back edge to GRAY | order length `< n` |
| Naturally produces | one valid order | the *lexicographically smallest* if `q` is a heap |
| Easy to parallelize | no | yes (peel a layer at a time) |

**Problem family**

- [LC 207 — Course Schedule](https://leetcode.com/problems/course-schedule/) / [LC 210 — Course Schedule II](https://leetcode.com/problems/course-schedule-ii/): can you finish, and in what order? Topo sort gives the order or detects a cycle.
- [LC 269 — Alien Dictionary](https://leetcode.com/problems/alien-dictionary/): infer letter order from sorted alien words — extract pairwise constraints, then topo sort the letter graph.
- [LC 1136 — Parallel Courses](https://leetcode.com/problems/parallel-courses/): minimum semesters when independent courses can run in parallel; layer count of Kahn's BFS.
- [LC 2050 — Parallel Courses III](https://leetcode.com/problems/parallel-courses-iii/): same shape with per-course durations; longest path on the DAG via topo-order DP (critical-path scheduling).
- [LC 444 — Sequence Reconstruction](https://leetcode.com/problems/sequence-reconstruction/): is the topological order *unique*? Yes iff Kahn's queue has at most one ready vertex at every step.

### 5.4 DFS Variation: Connected Components

**The problem shape.** "How many separate islands of land are there?" "How many friend groups exist?" "How many independent network clusters?" The shared structure: partition the vertices into equivalence classes under reachability.

**What we tweak:** the *outer loop*. The DFS recursion itself doesn't change — what changes is that we don't start at one source. We try every vertex as a potential source, but a DFS only kicks off if that vertex hasn't already been swept up by an earlier DFS.

**Why each kickoff is exactly one component.** A single DFS from vertex `v` visits every vertex reachable from `v` — by definition, `v`'s entire connected component. So when the outer loop later reaches another unvisited vertex `u`, that `u` *must* be in a different component (else the previous DFS would have already visited it). The count of outer-loop kickoffs is the count of components.

**Variation: accumulate while you traverse.** Counting components is just one thing the outer loop can do. The same skeleton solves:

- *number of islands* → count kickoffs
- *max area of island* → return the size returned by each DFS, take max
- *island perimeter* → at each cell, add 4 minus number of land neighbors
- *paint a region* → flood-fill: write a new color while traversing

The outer loop discovers *which* component you're in; the DFS body decides *what to do* inside one component.

```go
func countComponents(adj [][]int, n int) int {
	visited := make([]bool, n)
	count := 0
	var dfs func(u int)
	dfs = func(u int) {
		visited[u] = true
		for _, v := range adj[u] {
			if !visited[v] {
				dfs(v)
			}
		}
	}
	for i := 0; i < n; i++ {
		if !visited[i] {
			count++
			dfs(i)
		}
	}
	return count
}
```

**Problem family**

- [LC 200 — Number of Islands](https://leetcode.com/problems/number-of-islands/): count 4-connected `1`-regions in a binary grid; each outer loop hit on an unvisited `1` is one component.
- [LC 547 — Number of Provinces](https://leetcode.com/problems/number-of-provinces/): count components when the friendship graph is given as an adjacency matrix.
- [LC 695 — Max Area of Island](https://leetcode.com/problems/max-area-of-island/): return the largest connected `1`-region; accumulate size during each DFS.
- [LC 1319 — Number of Operations to Make Network Connected](https://leetcode.com/problems/number-of-operations-to-make-network-connected/): minimum cables to rearrange equals `components − 1`, but only if there are enough extra edges.

---

## 6. Shortest Path: Generalizing BFS By A Relaxation Rule

BFS works because every edge has the same weight. The moment weights differ, "dequeue order = distance order" breaks. We need a new invariant.

**Relaxation invariant.** For every vertex `v` and every edge `(u,v,w)`:

```text
dist[v] <= dist[u] + w
```

A shortest-path algorithm is a strategy for installing this invariant on every edge. The strategies differ in *which order they pick edges to relax*:

| Algorithm | Edge picking strategy | Works when | Time |
| --- | --- | --- | --- |
| BFS | one layer at a time | weights = 1 | `O(V+E)` |
| 0-1 BFS | deque by weight class | weights ∈ {0,1} | `O(V+E)` |
| Dijkstra | min-heap by current `dist[v]` | weights ≥ 0 | `O((V+E) log V)` |
| Bellman-Ford | relax all `E` edges, `V-1` times | weights can be negative | `O(V·E)` |
| Floyd-Warshall | DP over intermediate vertex `k` | small `V`, all-pairs | `O(V³)` |
| SPFA | queue-based, lazy Bellman-Ford | as above; faster in practice | `O(V·E)` worst |

### 6.1 Dijkstra: Greedy Relaxation By Smallest `dist[u]`

**Invariant:** when Dijkstra pops `u` from the heap with key `dist[u]`, that value is final. Any other path to `u` would have to leave the already-settled set, cross a non-negative edge, and re-enter — strictly longer.

Negative weights break this invariant. Negative weights kill Dijkstra. Use Bellman-Ford.

![Dijkstra: greedy pop, then relax outgoing edges](assets/graph-staff-interview-prep-go/dijkstra-relaxation.svg)

```go
import "container/heap"

type Item struct {
	Node, Dist int
	Index      int
}

type PQ []*Item

func (p PQ) Len() int            { return len(p) }
func (p PQ) Less(i, j int) bool  { return p[i].Dist < p[j].Dist }
func (p PQ) Swap(i, j int)       { p[i], p[j] = p[j], p[i]; p[i].Index = i; p[j].Index = j }
func (p *PQ) Push(x any)         { *p = append(*p, x.(*Item)) }
func (p *PQ) Pop() any           { old := *p; n := len(old); x := old[n-1]; *p = old[:n-1]; return x }

func dijkstra(adj [][]Edge, src, n int) []int {
	const INF = math.MaxInt32
	dist := make([]int, n)
	for i := range dist {
		dist[i] = INF
	}
	dist[src] = 0
	pq := &PQ{}
	heap.Push(pq, &Item{Node: src, Dist: 0})
	for pq.Len() > 0 {
		it := heap.Pop(pq).(*Item)
		if it.Dist > dist[it.Node] {
			continue // lazy deletion of stale entries
		}
		for _, e := range adj[it.Node] {
			nd := it.Dist + e.Weight
			if nd < dist[e.To] {
				dist[e.To] = nd
				heap.Push(pq, &Item{Node: e.To, Dist: nd})
			}
		}
	}
	return dist
}
```

The lazy-deletion trick (`if it.Dist > dist[it.Node]: continue`) is what every staff-level review asks about. We never *decrease-key* in the heap because Go's `container/heap` does not expose it cheaply. We push duplicate entries and discard stale pops. Total heap work is still `O((V+E) log V)`.

**Problem family**

- [LC 743 — Network Delay Time](https://leetcode.com/problems/network-delay-time/): how long until every node receives a signal from `k`? Max of single-source Dijkstra distances.
- [LC 1631 — Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/): minimize the maximum step height on the path; relax on `max(dist[u], |h[u]−h[v]|)` instead of sum.
- [LC 1514 — Path with Maximum Probability](https://leetcode.com/problems/path-with-maximum-probability/): maximize a product of probabilities; max-heap, multiplicative relaxation.
- [LC 787 — Cheapest Flights Within K Stops](https://leetcode.com/problems/cheapest-flights-within-k-stops/): shortest path with at most `K+1` edges; either augment state with `hops_used` or Bellman-Ford for `K+1` rounds (see §6.4).
- [LC 1976 — Number of Ways to Arrive at Destination](https://leetcode.com/problems/number-of-ways-to-arrive-at-destination/): count the shortest-path multiplicities; carry a counter alongside `dist`.
- TakeUForward: Shortest Path in a Binary Maze, Cheapest Path with Weights — Dijkstra warm-ups on grids and weighted graphs.

### 6.2 Dijkstra Variation: Modified Cost Functions

**The problem shape.** "Shortest path" is overloaded. Sometimes path cost is a sum (delay), sometimes a max (effort), sometimes a product (probability). Each interview asks a different combiner — but you keep the same algorithm.

**What we tweak:** the relaxation expression. Pop the smallest "cost so far"; for each outgoing edge, combine the popped cost with the edge weight using the problem's combiner; if that improves the neighbor, push it.

| Problem | Cost combiner | Comparator | Why it still works |
| --- | --- | --- | --- |
| [LC 743 Network Delay Time](https://leetcode.com/problems/network-delay-time/) | `dist[u] + w` | min | sum of non-negatives is monotone non-decreasing |
| [LC 1631 Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/) | `max(dist[u], |h[u] − h[v]|)` | min | `max` never goes down as you extend a path |
| [LC 1514 Path with Maximum Probability](https://leetcode.com/problems/path-with-maximum-probability/) | `dist[u] · w`, `w ∈ [0, 1]` | max | product of `[0,1]` values is monotone non-increasing — use a max-heap |
| [LC 787 Cheapest Flights (K stops)](https://leetcode.com/problems/cheapest-flights-within-k-stops/) | `dist[u] + w`, state = `(city, hops)` | min | sum + state augmentation (see §6.3) |

**The staff-level point.** Dijkstra is not "the shortest-path algorithm." It is *"the algorithm that settles vertices in monotone order of any non-decreasing cost combiner."* The proof that "popped cost is final" only uses one property: combining with an edge weight cannot make the cost smaller. Replace the combiner with anything that has that property (sum of non-negatives, max, multiplication by values ≤ 1) and the algorithm transfers without modification.

**The trap.** If the combiner can decrease (e.g., negative weights, or multiplication by values > 1), the proof breaks and Dijkstra is wrong. That is the line between Dijkstra and Bellman-Ford, and it is what an interviewer is testing when they hand you something that *looks* like Dijkstra. Ask: "can my cost ever go *down* as I extend the path?"

**Worked example — Path With Minimum Effort.** Each cell has an elevation `h[r][c]`. The "effort" of a path is the maximum `|h[a] − h[b]|` along it. We want the path from top-left to bottom-right minimizing that maximum. Relax `(r, c) → (r', c')` with cost `max(dist[r][c], |h[r][c] − h[r'][c']|)`. A popped cell's value is the lowest achievable max-step to reach it; extending it can only keep that value or raise it. Dijkstra applies directly.

### 6.3 Dijkstra Variation: State Augmentation

**The problem shape.** You face a shortest-path problem with a side constraint that does *not* go into the cost. Examples:

- "At most K stops between source and destination." (LC 787)
- "You must have collected key X before passing this door." (LC 864)
- "You may eliminate at most W obstacles." (LC 1293)

**The naive temptation.** Track the constraint as a cost — e.g., subtract some penalty per stop. This is almost always wrong: the constraint is not a price you can compare across paths, it's a *predicate* that splits valid from invalid.

**What we tweak:** the vertex itself. Make the state a tuple `(node, hidden_dimension)`. The graph silently doubles, triples, or `k`-tuples in size, and Dijkstra runs unchanged on the bigger graph.

```text
LC 787  vertex = (city, hops_used)            ; edges add 1 to hops
LC 864  vertex = (row, col, keysCollectedMask); pickup edge flips a key bit
LC 1293 vertex = (row, col, obstaclesRemoved) ; through-wall edge adds 1
```

**Why "now it works."** Two visits to the same city via routes with different hops are *different* graph vertices. Dijkstra is allowed to give them different distances. The constraint "at most K hops" becomes "ignore neighbors whose hops dimension would exceed K." All you really did was lift the constraint into the graph itself.

**Tradeoff.** The state space multiplies by the size of the hidden dimension. LC 864 has up to 6 keys → 64× more vertices. LC 1293 has at most `W+1` elimination states. As long as that factor is small, Dijkstra on the bigger graph is faster than any custom algorithm.

**The boundary with Bellman-Ford.** State augmentation makes Dijkstra work when all edge weights remain non-negative — only the vertex grew. If the weights themselves could be negative, lifting into a bigger graph doesn't save you; you still need Bellman-Ford. For LC 787 (non-negative flight prices), state augmentation works fine. The cleaner alternative — Bellman-Ford for `K+1` rounds — is shown in §6.4.

### 6.4 Bellman-Ford: Relax Every Edge, V-1 Rounds

**Invariant after round `k`:** for every vertex `v`, `dist[v]` is the cost of the shortest path to `v` *using at most `k` edges*.

After `V-1` rounds, every shortest simple path is captured (a simple path has at most `V-1` edges). If a `V`-th round still relaxes some edge, that edge sits on a negative cycle reachable from the source.

![Bellman-Ford: edge-by-edge relaxation in rounds](assets/graph-staff-interview-prep-go/bellman-ford-rounds.svg)

```go
func bellmanFord(edges []EdgeRec, n, src int) ([]int, bool) {
	const INF = math.MaxInt32 / 2
	dist := make([]int, n)
	for i := range dist {
		dist[i] = INF
	}
	dist[src] = 0
	for i := 0; i < n-1; i++ {
		changed := false
		for _, e := range edges {
			if dist[e.U]+e.W < dist[e.V] {
				dist[e.V] = dist[e.U] + e.W
				changed = true
			}
		}
		if !changed {
			break
		}
	}
	// negative cycle detection
	for _, e := range edges {
		if dist[e.U]+e.W < dist[e.V] {
			return dist, true
		}
	}
	return dist, false
}
```

The "at most `k` edges" invariant is exactly what *Cheapest Flights Within K Stops* needs. A staff-level answer is: "this is a constrained shortest path with an edge-count budget; the cleanest algorithm is Bellman-Ford run for `k+1` rounds, not Dijkstra with state augmentation."

```go
// LC 787 with Bellman-Ford: K+1 rounds, fresh copy each round to enforce
// the "at most K edges" interpretation correctly.
func findCheapestPriceBF(n int, flights [][]int, src, dst, k int) int {
	const INF = math.MaxInt32 / 2
	dist := make([]int, n)
	for i := range dist {
		dist[i] = INF
	}
	dist[src] = 0
	for i := 0; i <= k; i++ {
		next := append([]int(nil), dist...)
		for _, f := range flights {
			u, v, w := f[0], f[1], f[2]
			if dist[u]+w < next[v] {
				next[v] = dist[u] + w
			}
		}
		dist = next
	}
	if dist[dst] >= INF {
		return -1
	}
	return dist[dst]
}
```

**Problem family**

- [LC 787 — Cheapest Flights Within K Stops](https://leetcode.com/problems/cheapest-flights-within-k-stops/): "at most K stops" maps directly to "at most K+1 edges" — Bellman-Ford for K+1 rounds is the textbook fit.
- TakeUForward: Bellman-Ford Algorithm, Detect Negative Cycle — the canonical "is there a reachable negative cycle?" drill.
- Currency arbitrage detection — set `w(u,v) = −log(rate(u,v))`; a profitable cycle is a negative-weight cycle.

### 6.5 Floyd-Warshall: DP Over Intermediates

**Invariant after iteration `k`:** `dist[i][j]` is the shortest path from `i` to `j` whose intermediate vertices are all in `{0, 1, …, k}`.

```go
func floydWarshall(n int, edges [][3]int) [][]int {
	const INF = math.MaxInt32 / 2
	d := make([][]int, n)
	for i := range d {
		d[i] = make([]int, n)
		for j := range d[i] {
			d[i][j] = INF
		}
		d[i][i] = 0
	}
	for _, e := range edges {
		d[e[0]][e[1]] = e[2]
	}
	for k := 0; k < n; k++ {
		for i := 0; i < n; i++ {
			for j := 0; j < n; j++ {
				if d[i][k]+d[k][j] < d[i][j] {
					d[i][j] = d[i][k] + d[k][j]
				}
			}
		}
	}
	return d
}
```

Use when:

- `V ≤ ~500` (it's `O(V³)`)
- You need all-pairs distances
- Negative weights are allowed (no negative cycles)

**Problem family**

- [LC 1334 — Find the City With the Smallest Number of Neighbors at a Threshold Distance](https://leetcode.com/problems/find-the-city-with-the-smallest-number-of-neighbors-at-a-threshold-distance/): all-pairs shortest path, then count reachable neighbors per city.
- [LC 1462 — Course Schedule IV](https://leetcode.com/problems/course-schedule-iv/): answer many "is a a prerequisite of b?" queries — transitive closure, swap `min` for boolean OR.
- TakeUForward: Floyd Warshall Algorithm — the reference implementation and its negative-cycle check.

### 6.6 Decision Table: Which Shortest-Path Algorithm?

```text
unweighted?
  yes -> BFS
  no:
    weights in {0,1}?
      yes -> 0-1 BFS
    all weights ≥ 0?
      yes -> Dijkstra (single source) or Floyd-Warshall (all pairs, V small)
    weights can be negative?
      yes -> Bellman-Ford (single source) or Floyd-Warshall (all pairs)
    constraint = "at most K edges"?
      yes -> Bellman-Ford for K+1 rounds, or Dijkstra on (node, hops) state
```

This is the question that decides the interview. Memorize the table.

---

## 7. Union-Find: A Different Invariant For Connectivity

BFS / DFS / Dijkstra are *traversal* invariants. Union-Find is a *partition* invariant: every vertex has a representative, and two vertices are in the same component iff they have the same representative.

![DSU: representative per component, path compression flattens trees](assets/graph-staff-interview-prep-go/dsu.svg)

```go
type DSU struct {
	parent, rank []int
}

func NewDSU(n int) *DSU {
	p := make([]int, n)
	r := make([]int, n)
	for i := range p {
		p[i] = i
	}
	return &DSU{parent: p, rank: r}
}

func (d *DSU) Find(x int) int {
	if d.parent[x] != x {
		d.parent[x] = d.Find(d.parent[x]) // path compression
	}
	return d.parent[x]
}

func (d *DSU) Union(a, b int) bool {
	ra, rb := d.Find(a), d.Find(b)
	if ra == rb {
		return false
	}
	if d.rank[ra] < d.rank[rb] {
		ra, rb = rb, ra
	}
	d.parent[rb] = ra
	if d.rank[ra] == d.rank[rb] {
		d.rank[ra]++
	}
	return true
}
```

Two micro-optimizations matter and you must mention them out loud:

- **Path compression** in `Find`: makes the trees flat over time.
- **Union by rank (or size)**: keeps trees shallow.

Together they make every operation effectively `O(α(n))`, where `α` is the inverse Ackermann function — under 5 for any input you will ever see.

### When DSU Beats DFS

DFS recomputes components from scratch. DSU lets you *answer connectivity queries while edges arrive*. Whenever a problem reads like "edges are added in this order; tell me state at each step" or "two vertices are connected iff…", reach for DSU.

**Problem family**

- [LC 547 — Number of Provinces](https://leetcode.com/problems/number-of-provinces/): same as the DFS version — union every connected pair, count distinct roots.
- [LC 684 — Redundant Connection](https://leetcode.com/problems/redundant-connection/): in a tree+1 edge, return the first edge whose union returns false (i.e., closes a cycle).
- [LC 685 — Redundant Connection II](https://leetcode.com/problems/redundant-connection-ii/): directed version — first resolve the "two parents" case, then the cycle case.
- [LC 721 — Accounts Merge](https://leetcode.com/problems/accounts-merge/): merge user accounts that share any email; union by shared email key.
- [LC 952 — Largest Component Size by Common Factor](https://leetcode.com/problems/largest-component-size-by-common-factor/): two numbers are connected if they share a prime factor; union over primes.
- [LC 990 — Satisfiability of Equality Equations](https://leetcode.com/problems/satisfiability-of-equality-equations/): process all `==` unions first, then verify every `!=` separates components.
- [LC 1319 — Number of Operations to Make Network Connected](https://leetcode.com/problems/number-of-operations-to-make-network-connected/): same problem, DSU view — `components − 1` rewires if there are enough spare cables.
- [LC 1584 — Min Cost to Connect All Points](https://leetcode.com/problems/min-cost-to-connect-all-points/): MST on a complete graph of Manhattan distances; Kruskal via DSU drops in directly (see §8).
- [LC 1971 — Find if Path Exists in Graph](https://leetcode.com/problems/find-if-path-exists-in-graph/): connectivity query — union all edges, then `Find(src) == Find(dst)`.
- [LC 2316 — Count Unreachable Pairs of Nodes](https://leetcode.com/problems/count-unreachable-pairs-of-nodes/): build components, answer is `Σ size_i · (n − Σ_{j≤i} size_j)`.
- [LC 305 — Number of Islands II](https://leetcode.com/problems/number-of-islands-ii/): land cells arrive online — DSU is the only practical algorithm because DFS would re-scan from scratch every step.

### Variation: DSU With Weights / Offsets

When the relation carries information ("a is 2x b"), store an *offset to the parent*. `Find` rolls offsets up the tree; `Union` reconciles offsets.

```text
parent[x] = (p, w) means x = w * p
Find(x): walk up, multiply offsets along the way, compress.
Union(a, b, w_ab): connect with adjusted offset so that a = w_ab * b.
```

**Problem family**

- [LC 399 — Evaluate Division](https://leetcode.com/problems/evaluate-division/): given `a/b = k` facts, answer `x/y` queries. Store the ratio to the parent in DSU.
- [LC 1632 — Rank Transform of a Matrix](https://leetcode.com/problems/rank-transform-of-a-matrix/): assign each cell a rank so that equality and ordering are preserved; union equal cells and propagate ranks.
- Codeforces classics on parity-DSU — "these two are on different sides" while edges stream, bipartite check breaks the moment a union forces equal parity.

---

## 8. Minimum Spanning Tree: Two Faces Of The Same Invariant

**MST invariant.** A spanning tree of a connected undirected weighted graph has exactly `V-1` edges, touches every vertex, and contains no cycle. The MST is the spanning tree of minimum total weight.

There are two natural ways to grow an MST. They are duals.

![MST: Kruskal grows the forest globally; Prim grows the tree locally](assets/graph-staff-interview-prep-go/mst-kruskal-prim.svg)

### 8.1 Kruskal's: Sorted Edges + DSU

**Strategy:** sort edges by weight; for each edge in order, accept it iff it does not form a cycle (i.e., the DSU union succeeds).

```go
func kruskalMST(n int, edges []EdgeRec) ([]EdgeRec, int) {
	sort.Slice(edges, func(i, j int) bool { return edges[i].W < edges[j].W })
	d := NewDSU(n)
	used := make([]EdgeRec, 0, n-1)
	total := 0
	for _, e := range edges {
		if d.Union(e.U, e.V) {
			used = append(used, e)
			total += e.W
			if len(used) == n-1 {
				break
			}
		}
	}
	return used, total
}
```

**Why it works (cut property).** Among all edges crossing any cut of the graph, the cheapest one must belong to some MST. Kruskal at every step adds the cheapest edge that crosses some still-existing cut (the boundary between the two DSU components being merged).

### 8.2 Prim's: Dijkstra's Shape, Different Comparator

**Strategy:** grow a single tree from a start vertex. At each step add the cheapest edge crossing the cut (tree vertices vs the rest). The natural data structure is a min-heap keyed by the lightest edge connecting an outside vertex to the tree.

```go
func primMST(adj [][]Edge, n int) int {
	const INF = math.MaxInt32
	inTree := make([]bool, n)
	best := make([]int, n)
	for i := range best {
		best[i] = INF
	}
	best[0] = 0
	pq := &PQ{}
	heap.Push(pq, &Item{Node: 0, Dist: 0})
	total := 0
	for pq.Len() > 0 {
		it := heap.Pop(pq).(*Item)
		if inTree[it.Node] {
			continue
		}
		inTree[it.Node] = true
		total += it.Dist
		for _, e := range adj[it.Node] {
			if !inTree[e.To] && e.Weight < best[e.To] {
				best[e.To] = e.Weight
				heap.Push(pq, &Item{Node: e.To, Dist: e.Weight})
			}
		}
	}
	return total
}
```

Compare to Dijkstra: identical heap shape, *different* relaxation:

```diff
- nd := it.Dist + e.Weight       // Dijkstra accumulates
+ nd := e.Weight                  // Prim only compares the edge weight
```

This is the variation. Both algorithms greedily extend a to-visit list in non-decreasing key order. The key changes meaning.

### 8.3 When To Pick Each

| Graph shape | Pick |
| --- | --- |
| Sparse, edges sortable, edges known up front | Kruskal (`O(E log E)`) |
| Dense (`E ≈ V²`) | Prim with matrix (`O(V²)`) |
| You also want connectivity queries during construction | Kruskal — DSU is already there |

**Problem family**

- [LC 1135 — Connecting Cities With Minimum Cost](https://leetcode.com/problems/connecting-cities-with-minimum-cost/): plain MST on a connected weighted graph; return `−1` if disconnected.
- [LC 1168 — Optimize Water Distribution in a Village](https://leetcode.com/problems/optimize-water-distribution-in-a-village/): wells and pipes — add a virtual vertex `0` connected to each house with the well cost; now it is one MST.
- [LC 1584 — Min Cost to Connect All Points](https://leetcode.com/problems/min-cost-to-connect-all-points/): complete graph of `n` points with Manhattan-distance edges — Prim (matrix or heap) is the natural fit on dense graphs.
- [LC 1489 — Find Critical and Pseudo-Critical Edges in MST](https://leetcode.com/problems/find-critical-and-pseudo-critical-edges-in-minimum-spanning-tree/): rerun Kruskal with each edge force-included or excluded, compare totals — staff-level MST stress test.
- TakeUForward: MST Prim's / Kruskal's — back-to-back implementations to internalize the two perspectives.

---

## 9. Tarjan's Time: DFS With Discovery And Low-Link

Up to now DFS recorded only "visited." Tarjan's family of algorithms records *when*. Every vertex gets a discovery time `disc[u]` (a counter incremented at first visit) and a low-link `low[u]` (the smallest discovery time reachable from `u`'s subtree via at most one back edge).

```text
disc[u] = order u was first seen
low[u]  = min over: disc[u], disc[v] for back edges (u,v), low[c] for tree children c
```

These two stamps are enough to detect bridges, articulation points, and strongly connected components without any extra graph rewriting.

![DFS time-stamps: disc and low](assets/graph-staff-interview-prep-go/low-link-bridge.svg)

### 9.1 Bridges (Undirected)

**Definition.** An edge `(u, v)` is a bridge iff removing it disconnects the graph.

**Tarjan's invariant.** A tree edge `(u, v)` (with `v` the child) is a bridge iff `low[v] > disc[u]`. The child's subtree cannot reach any ancestor of `u`, so the edge is critical.

```go
func bridges(adj [][]int, n int) [][2]int {
	disc := make([]int, n)
	low := make([]int, n)
	for i := range disc {
		disc[i] = -1
	}
	timer := 0
	res := [][2]int{}
	var dfs func(u, parent int)
	dfs = func(u, parent int) {
		disc[u] = timer
		low[u] = timer
		timer++
		for _, v := range adj[u] {
			if disc[v] == -1 {
				dfs(v, u)
				low[u] = min(low[u], low[v])
				if low[v] > disc[u] {
					res = append(res, [2]int{u, v})
				}
			} else if v != parent {
				low[u] = min(low[u], disc[v])
			}
		}
	}
	for i := 0; i < n; i++ {
		if disc[i] == -1 {
			dfs(i, -1)
		}
	}
	return res
}
```

**Multi-edge gotcha.** The `v != parent` check fails if there are *two* edges between `u` and `v` — both should remain. The robust fix is to pass the *edge index*, not the parent vertex, and skip only that specific edge.

**Problem family**

- [LC 1192 — Critical Connections in a Network](https://leetcode.com/problems/critical-connections-in-a-network/): list edges whose removal disconnects the graph — verbatim bridge detection with Tarjan's `low`.
- Codeforces problems on robustness of communication networks — same algorithm, framed as "which links are single points of failure?"

### 9.2 Articulation Points (Undirected)

**Definition.** A vertex `u` is an articulation point iff removing it (and its edges) disconnects the graph.

**Two cases.**

1. **`u` is the DFS root.** It's an articulation point iff it has ≥ 2 tree children.
2. **`u` is not the root.** It's an articulation point iff there exists a child `v` with `low[v] >= disc[u]`. That child's subtree has no path to `u`'s ancestors except through `u`.

```go
func articulationPoints(adj [][]int, n int) []bool {
	disc := make([]int, n)
	low := make([]int, n)
	for i := range disc {
		disc[i] = -1
	}
	timer := 0
	isArt := make([]bool, n)
	var dfs func(u, parent int)
	dfs = func(u, parent int) {
		disc[u] = timer
		low[u] = timer
		timer++
		children := 0
		for _, v := range adj[u] {
			if disc[v] == -1 {
				children++
				dfs(v, u)
				low[u] = min(low[u], low[v])
				if parent != -1 && low[v] >= disc[u] {
					isArt[u] = true
				}
			} else if v != parent {
				low[u] = min(low[u], disc[v])
			}
		}
		if parent == -1 && children > 1 {
			isArt[u] = true
		}
	}
	for i := 0; i < n; i++ {
		if disc[i] == -1 {
			dfs(i, -1)
		}
	}
	return isArt
}
```

Note the strict vs non-strict inequality: bridges use `low[v] > disc[u]`, articulation points use `low[v] >= disc[u]`. The difference is exactly whether the back-edge target is `u` itself or an ancestor of `u`.

### 9.3 Strongly Connected Components

**Definition.** In a *directed* graph, an SCC is a maximal set of vertices where every pair is mutually reachable.

Two ways to find them:

- **Kosaraju's** — two passes:
  1. DFS on `G`, push vertices in post-order onto a stack.
  2. Transpose the graph; DFS in stack-pop order. Each DFS tree is one SCC.
- **Tarjan's** — one pass using `disc` / `low` and a stack of currently-on-stack vertices. SCC root is `u` with `low[u] == disc[u]`.

![Kosaraju's two passes](assets/graph-staff-interview-prep-go/scc-kosaraju.svg)

```go
// Kosaraju's SCC.
func kosaraju(adj [][]int, n int) [][]int {
	visited := make([]bool, n)
	order := make([]int, 0, n)
	var dfs1 func(u int)
	dfs1 = func(u int) {
		visited[u] = true
		for _, v := range adj[u] {
			if !visited[v] {
				dfs1(v)
			}
		}
		order = append(order, u)
	}
	for i := 0; i < n; i++ {
		if !visited[i] {
			dfs1(i)
		}
	}
	// Transpose.
	radj := make([][]int, n)
	for u := 0; u < n; u++ {
		for _, v := range adj[u] {
			radj[v] = append(radj[v], u)
		}
	}
	for i := range visited {
		visited[i] = false
	}
	sccs := [][]int{}
	var dfs2 func(u int, comp *[]int)
	dfs2 = func(u int, comp *[]int) {
		visited[u] = true
		*comp = append(*comp, u)
		for _, v := range radj[u] {
			if !visited[v] {
				dfs2(v, comp)
			}
		}
	}
	for i := len(order) - 1; i >= 0; i-- {
		u := order[i]
		if !visited[u] {
			comp := []int{}
			dfs2(u, &comp)
			sccs = append(sccs, comp)
		}
	}
	return sccs
}
```

**Why two passes work.** The first DFS's post-order ranks vertices roughly by "finish time." In the transpose, popping in reverse post-order starts you at a vertex with the latest finish time. That vertex must be in a *sink* SCC of the original, which becomes a *source* SCC of the transpose; the DFS from it cannot escape its own SCC.

**Problem family**

- [LC 1192 — Critical Connections in a Network](https://leetcode.com/problems/critical-connections-in-a-network/): bridges rather than SCC, but the same Tarjan time-stamp machinery.
- [LC 2127 — Maximum Employees to Be Invited to a Meeting](https://leetcode.com/problems/maximum-employees-to-be-invited-to-a-meeting/): functional graph (each node has out-degree 1); SCCs are exactly the cycles, then layer the chains hanging off length-2 cycles.
- Educative / CP problems on 2-SAT — clauses become implication edges; a variable is satisfiable iff `x` and `¬x` are in different SCCs.

### 9.4 Condensation Graph

After finding SCCs, contract each SCC to a single super-vertex. The result is a DAG. Many "hard" directed-graph problems become trivial on the condensation:

- Reachability between SCCs is reachability in the DAG
- Longest path becomes a topological-order DP
- "Is the graph strongly connected?" is "does the DAG have one node?"

This is a staff-level move. When you face a directed-graph problem with cycles, ask: *would the problem be easy on a DAG?* If yes, condense first.

---

## 10. Bipartite And 2-Coloring

**The problem shape.** Can the vertices be split into two groups so that every edge crosses the split? "Schedule people into A/B teams where dislikers must be apart." "Assign documents to two review queues where conflicting ones go to different queues." Many constraint-satisfaction problems reduce to this single yes/no question.

**The classical characterization.** An undirected graph is bipartite **iff it contains no odd-length cycle**. Take a moment with this — it is the entire reason 2-coloring works.

Suppose a coloring exists. Walk any cycle and alternate colors at each step. After traversing every edge you must end on the same color you started — that requires an even number of steps. So an odd cycle is incompatible with a 2-coloring. Conversely, if every cycle is even, you can DFS from any starting vertex, color it `0`, color every neighbor `1`, every grand-neighbor `0`, and consistency is guaranteed.

**The algorithm — a BFS/DFS with one extra array.** Pick any uncolored vertex, color it `0`, BFS outward and flip colors at every edge. The conflict test is brutally simple: when you reach an already-colored neighbor, its color must be the *opposite* of yours. If it equals yours, you have just walked a closed odd-length cycle and the graph is not bipartite.

![BFS coloring: alternating layers, and a same-color edge means odd cycle](assets/graph-staff-interview-prep-go/bipartite-coloring.svg)

**Why one BFS per component.** A disconnected graph could be bipartite in one component and not in another. Wrap the BFS in an outer loop over uncolored vertices to handle every component.

**The "two layers" mental model.** Visualize the BFS as building horizontal layers from the source. Even layers are color `0`; odd layers are color `1`. A bipartite graph has *no* edge that stays within a layer (a same-layer edge means two equidistant vertices are connected — i.e., an odd cycle through the source). The algorithm is literally asking: "is every edge a layer-crossing edge?"

```go
func isBipartite(adj [][]int, n int) bool {
	color := make([]int, n)
	for i := range color {
		color[i] = -1
	}
	for s := 0; s < n; s++ {
		if color[s] != -1 {
			continue
		}
		color[s] = 0
		q := []int{s}
		for len(q) > 0 {
			u := q[0]
			q = q[1:]
			for _, v := range adj[u] {
				if color[v] == -1 {
					color[v] = 1 - color[u]
					q = append(q, v)
				} else if color[v] == color[u] {
					return false
				}
			}
		}
	}
	return true
}
```

**Variation: parity DSU.** When the edges arrive *online* — one at a time, with the meaning "these two must be on different sides" — we can't run a single BFS. Instead, store each vertex's *parity to its DSU root* (0 or 1) along with the parent pointer. When a new edge `(a, b)` says "a and b are on different sides":

- If `Find(a) != Find(b)`: union the two components and set the offset so that `parity(a) XOR parity(b) == 1`.
- If `Find(a) == Find(b)`: they are already in the same component. Check that `parity(a) XOR parity(b) == 1`. If not, this edge contradicts the prior structure — the graph is not bipartite.

Same algorithm, just amortized incrementally instead of in one sweep.

**Problem family**

- [LC 785 — Is Graph Bipartite?](https://leetcode.com/problems/is-graph-bipartite/): direct application — 2-color via BFS, fail on a same-color edge.
- [LC 886 — Possible Bipartition](https://leetcode.com/problems/possible-bipartition/): build the "dislikes" graph; bipartite iff the group assignment exists.
- [LC 1042 — Flower Planting With No Adjacent](https://leetcode.com/problems/flower-planting-with-no-adjacent/): 4-coloring of a graph with max degree 3 — greedy color choice; same alternating-color structure.

---

## 11. Implicit Graphs: When The Vertex Is Not An Integer

Many "graph" problems do not hand you a `[][]int`. The graph is implied by the problem's state space. The cost of materializing it is the cost of `O(V + E)` work — but you generate edges lazily, so you pay only for the part of the graph you actually explore.

### 11.1 Grid As Graph

The most common implicit graph: an `m × n` grid where each cell is a vertex and each pair of orthogonally adjacent cells is an edge (sometimes 8-connected, sometimes weighted).

![Grid as an implicit graph](assets/graph-staff-interview-prep-go/grid-as-graph.svg)

```go
var dirs = [4][2]int{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}

func bfsGrid(grid [][]byte, sr, sc int) {
	rows, cols := len(grid), len(grid[0])
	dist := make([][]int, rows)
	for i := range dist {
		dist[i] = make([]int, cols)
		for j := range dist[i] {
			dist[i][j] = -1
		}
	}
	dist[sr][sc] = 0
	q := [][2]int{{sr, sc}}
	for len(q) > 0 {
		c := q[0]
		q = q[1:]
		for _, d := range dirs {
			nr, nc := c[0]+d[0], c[1]+d[1]
			if nr < 0 || nr >= rows || nc < 0 || nc >= cols {
				continue
			}
			if grid[nr][nc] == '#' || dist[nr][nc] != -1 {
				continue
			}
			dist[nr][nc] = dist[c[0]][c[1]] + 1
			q = append(q, [2]int{nr, nc})
		}
	}
}
```

**Problem family**

- [LC 200 — Number of Islands](https://leetcode.com/problems/number-of-islands/) / [LC 695 — Max Area of Island](https://leetcode.com/problems/max-area-of-island/) / [LC 463 — Island Perimeter](https://leetcode.com/problems/island-perimeter/) / [LC 733 — Flood Fill](https://leetcode.com/problems/flood-fill/): flood-fill family — DFS over the implicit grid, vary only what you accumulate.
- [LC 1091 — Shortest Path in Binary Matrix](https://leetcode.com/problems/shortest-path-in-binary-matrix/): BFS on an 8-connected grid from top-left to bottom-right.
- [LC 994 — Rotting Oranges](https://leetcode.com/problems/rotting-oranges/): multi-source BFS on a grid; every rotten orange is a source at t=0.
- [LC 542 — 01 Matrix](https://leetcode.com/problems/01-matrix/): distance to the nearest `0` for every `1`; seed all `0`s.
- [LC 317 — Shortest Distance from All Buildings](https://leetcode.com/problems/shortest-distance-from-all-buildings/): run a BFS from each building and sum distances; harder cousin of 542 because each empty cell must be reachable from *all* buildings.
- [LC 778 — Swim in Rising Water](https://leetcode.com/problems/swim-in-rising-water/): minimum time when you wait for water to cover the maximum elevation on your path — Dijkstra with the `max` relaxation.
- [LC 407 — Trapping Rain Water II](https://leetcode.com/problems/trapping-rain-water-ii/): water height bounded by the lowest wall along *any* outward path — priority-queue BFS from the boundary inward.
- [LC 1631 — Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/): minimize maximum step-height; Dijkstra on `max(dist[u], |h[u]−h[v]|)`.

### 11.2 State-Space Graphs

The vertex is a *state* of a system (board configuration, lock combination, bitmask of collected keys). Edges are *legal transitions*.

![Word ladder as a state-space graph](assets/graph-staff-interview-prep-go/state-space-ladder.svg)

The trap with state-space search is the state explosion. You want to:

1. **Compress the state** to the smallest hashable form (string, packed int).
2. **Generate neighbors on the fly** — never store the full graph.
3. **Use bidirectional BFS** when both endpoints are known and the branching factor is large.
4. **Use A\*** when a strong admissible heuristic is available.

**Problem family**

- [LC 127 — Word Ladder](https://leetcode.com/problems/word-ladder/): fewest one-letter mutations between two words constrained to a dictionary.
- [LC 433 — Minimum Genetic Mutation](https://leetcode.com/problems/minimum-genetic-mutation/): identical structure to Word Ladder, alphabet `{A,C,G,T}` instead of `a..z`.
- [LC 752 — Open the Lock](https://leetcode.com/problems/open-the-lock/): minimum wheel turns to reach a target, dead-ends pruned.
- [LC 773 — Sliding Puzzle](https://leetcode.com/problems/sliding-puzzle/): fewest moves to sort a small board — encode the board as a string so visited is hashable.
- [LC 854 — K-Similar Strings](https://leetcode.com/problems/k-similar-strings/): fewest swaps to turn `A` into `B`; vertex = current string, edge = fix the leftmost mismatch.
- [LC 864 — Shortest Path to Get All Keys](https://leetcode.com/problems/shortest-path-to-get-all-keys/): state = `(row, col, keyMask)` because the same cell visited with different keys is a different vertex.
- [LC 1293 — Shortest Path in a Grid with Obstacles Elimination](https://leetcode.com/problems/shortest-path-in-a-grid-with-obstacles-elimination/): state = `(row, col, eliminationsUsed)`; budget is part of the vertex.

The pattern is always: identify the right state, then plug it into the BFS / Dijkstra you already know.

---

## 12. Eulerian And Hamiltonian Trails

Two superficially similar questions with very different answers.

| | Eulerian (visit every *edge* once) | Hamiltonian (visit every *vertex* once) |
| --- | --- | --- |
| Condition | undirected: 0 or 2 vertices of odd degree, all edges in one component | NP-hard in general |
| Algorithm | Hierholzer's, `O(V+E)` | bitmask DP `O(2^V · V²)` for `V ≤ ~20` |
| Named LC | [332 — Reconstruct Itinerary](https://leetcode.com/problems/reconstruct-itinerary/) | [847 — Shortest Path Visiting All Nodes](https://leetcode.com/problems/shortest-path-visiting-all-nodes/); [943 — Find the Shortest Superstring](https://leetcode.com/problems/find-the-shortest-superstring/) |

```go
// Hierholzer's: maintain a stack, pop when stuck.
// LC 332: Reconstruct Itinerary.
func findItinerary(tickets [][]string) []string {
	adj := map[string][]string{}
	for _, t := range tickets {
		adj[t[0]] = append(adj[t[0]], t[1])
	}
	for k := range adj {
		sort.Strings(adj[k])
	}
	stack := []string{"JFK"}
	route := []string{}
	for len(stack) > 0 {
		u := stack[len(stack)-1]
		if len(adj[u]) == 0 {
			route = append(route, u)
			stack = stack[:len(stack)-1]
		} else {
			next := adj[u][0]
			adj[u] = adj[u][1:]
			stack = append(stack, next)
		}
	}
	// reverse
	for i, j := 0, len(route)-1; i < j; i, j = i+1, j-1 {
		route[i], route[j] = route[j], route[i]
	}
	return route
}
```

For Hamiltonian:

```go
// LC 847: Shortest Path Visiting All Nodes. V ≤ 12.
// State = (current_node, visited_mask).
func shortestPathLength(graph [][]int) int {
	n := len(graph)
	full := 1<<n - 1
	type State struct{ Node, Mask int }
	dist := map[State]int{}
	q := []State{}
	for i := 0; i < n; i++ {
		s := State{i, 1 << i}
		dist[s] = 0
		q = append(q, s)
	}
	for len(q) > 0 {
		s := q[0]
		q = q[1:]
		if s.Mask == full {
			return dist[s]
		}
		for _, v := range graph[s.Node] {
			ns := State{v, s.Mask | (1 << v)}
			if _, ok := dist[ns]; !ok {
				dist[ns] = dist[s] + 1
				q = append(q, ns)
			}
		}
	}
	return 0
}
```

This is the canonical "graph + bitmask DP" pattern. Anytime `V ≤ 20` and the problem mentions "visit all" or "permutation," expect a bitmask state.

---

## 13. Putting It All Together: A Decision Tree

When a graph problem hits the whiteboard, walk this decision tree in order:

```text
1. What is V and what is E?
   - If V is not an integer in [0, n), the graph is implicit. Define the state explicitly.
2. Directed or undirected?
3. Weighted? If yes, can weights be negative?
4. What is the actual question?
   - reachability             -> BFS / DFS / DSU
   - shortest path            -> §6 decision table
   - order / scheduling       -> topological sort (DFS post-order or Kahn)
   - connectivity over a stream of edges -> DSU
   - "critical" edges/vertices -> Tarjan bridges/articulation
   - SCC                      -> Kosaraju or Tarjan
   - spanning subgraph of min weight -> Kruskal / Prim
   - 2-coloring / parity      -> bipartite BFS or parity DSU
   - visit all vertices/edges -> Hamilton (bitmask DP) / Euler (Hierholzer)
5. Does the problem hide a state? (keys, hops, budget) -> augment the vertex.
6. Are there constraints that make the obvious algorithm wrong?
   - "at most K edges" -> Bellman-Ford rounds, not pure Dijkstra
   - negative weights  -> Bellman-Ford / Johnson's
   - online edge stream -> DSU
   - V small, all-pairs -> Floyd-Warshall
```

---

## 14. Staff-Level Synthesis

The interviewer is not testing whether you can code Dijkstra. They are testing whether you choose Dijkstra over BFS for the right reason, whether you can describe the invariant in one sentence, whether you can recognize a graph problem in disguise, and whether you can predict failure modes before writing any code.

Five questions to answer out loud, every time:

1. **What is my vertex?** ("a city," "a board state," "(node, hops_used)")
2. **What is my invariant?** ("dist[u] is final when u is popped from the heap")
3. **What is the cost model?** (unweighted, non-negative, signed, multiplicative, max)
4. **What ordering does my container give me?** (FIFO, LIFO, min-heap, deque, edge-list sweep)
5. **What edge case kills my chosen algorithm?** (negative weights, multi-edges, disconnected components, self-loops, dense vs sparse)

Concrete examples of staff-level reframings:

- *"Find the cheapest way to buy K stocks across N exchanges with bridges that cost money to cross."* This is shortest path on a meta-graph where each vertex is `(exchange, stocks_owned)`.
- *"Detect arbitrage in a currency market."* Negative cycle in `G` where `w(u,v) = -log(rate(u,v))`. Bellman-Ford.
- *"Given a release-graph of microservices, which service breakages are catastrophic?"* Articulation points in the dependency DAG's undirected projection — or single-points-of-failure in the SCC condensation.
- *"Eventually consistent system: which replicas can converge?"* SCCs in the gossip graph; condensation tells you the convergence DAG.

Each of these maps back to a single algorithm in this note. The variation framework is the point: once you internalize that BFS, DFS, Dijkstra, Prim, Bellman-Ford, and Tarjan are *one skeleton with different containers and different invariants*, every problem reduces to:

```text
identify the relation -> name the invariant -> pick the container -> handle the edge cases
```

That is the staff bar.

---

## Appendix A: Complexity Cheat Sheet

| Algorithm | Time | Space | When to use |
| --- | --- | --- | --- |
| BFS / DFS | `O(V+E)` | `O(V)` | unweighted reach, layers, components |
| 0-1 BFS | `O(V+E)` | `O(V)` | weights ∈ {0, 1} |
| Dijkstra (binary heap) | `O((V+E) log V)` | `O(V)` | non-negative weights, single source |
| Bellman-Ford | `O(V·E)` | `O(V)` | negative weights, K-edge constraint |
| SPFA | `O(V·E)` worst, often `O(E)` | `O(V)` | Bellman-Ford with queue, contest code |
| Floyd-Warshall | `O(V³)` | `O(V²)` | all pairs, `V ≤ ~500` |
| Topological (Kahn / DFS) | `O(V+E)` | `O(V)` | scheduling, DAG DP |
| Tarjan bridges/AP | `O(V+E)` | `O(V)` | critical edges/vertices |
| Kosaraju / Tarjan SCC | `O(V+E)` | `O(V)` | SCC, condensation, 2-SAT |
| Kruskal | `O(E log E)` | `O(V)` | sparse MST, edge list |
| Prim (heap) | `O((V+E) log V)` | `O(V)` | sparse MST from one vertex |
| Prim (matrix) | `O(V²)` | `O(V²)` | dense MST |
| DSU op (with both opts) | `O(α(n))` | `O(V)` | online connectivity, Kruskal |
| Bitmask DP for Hamilton | `O(2^V · V²)` | `O(2^V · V)` | `V ≤ ~20`, visit-all problems |

---

## Appendix B: Curated Problem List

Grouped by section, sourced from LeetCode, TakeUForward, Educative, and Coding Ninjas. Each line names the *variation* the problem teaches; solve in this order and the variations compound.

**§4 BFS**

- [LC 102 — Binary Tree Level Order Traversal](https://leetcode.com/problems/binary-tree-level-order-traversal/) — level wave on a tree as the simplest BFS.
- [LC 199 — Binary Tree Right Side View](https://leetcode.com/problems/binary-tree-right-side-view/) — last node of each BFS layer.
- [LC 994 — Rotting Oranges](https://leetcode.com/problems/rotting-oranges/) — multi-source BFS on a grid.
- [LC 542 — 01 Matrix](https://leetcode.com/problems/01-matrix/) — multi-source distance to nearest target.
- [LC 1162 — As Far From Land As Possible](https://leetcode.com/problems/as-far-from-land-as-possible/) — same shape, ask for the farthest cell.
- [LC 127 — Word Ladder](https://leetcode.com/problems/word-ladder/) — state-space BFS over strings.
- [LC 433 — Minimum Genetic Mutation](https://leetcode.com/problems/minimum-genetic-mutation/) — same shape, alphabet of four letters.
- [LC 752 — Open the Lock](https://leetcode.com/problems/open-the-lock/) — state-space BFS with dead-ends.
- [LC 773 — Sliding Puzzle](https://leetcode.com/problems/sliding-puzzle/) — state encoded as a permutation string.
- [LC 1091 — Shortest Path in Binary Matrix](https://leetcode.com/problems/shortest-path-in-binary-matrix/) — 8-direction BFS.
- [LC 864 — Shortest Path to Get All Keys](https://leetcode.com/problems/shortest-path-to-get-all-keys/) — state augmentation with a key bitmask.
- [LC 1293 — Shortest Path in a Grid with Obstacles Elimination](https://leetcode.com/problems/shortest-path-in-a-grid-with-obstacles-elimination/) — state augmentation with a budget.
- [LC 1368 — Minimum Cost to Make at Least One Valid Path in a Grid](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/) — canonical 0-1 BFS.
- [LC 2290 — Minimum Obstacle Removal to Reach Corner](https://leetcode.com/problems/minimum-obstacle-removal-to-reach-corner/) — 0-1 BFS on a grid.

**§5 DFS**

- [LC 200 — Number of Islands](https://leetcode.com/problems/number-of-islands/) — flood-fill counting.
- [LC 695 — Max Area of Island](https://leetcode.com/problems/max-area-of-island/) — flood-fill with accumulator.
- [LC 463 — Island Perimeter](https://leetcode.com/problems/island-perimeter/) — flood-fill that counts edges to water.
- [LC 733 — Flood Fill](https://leetcode.com/problems/flood-fill/) — the warm-up of the family.
- [LC 547 — Number of Provinces](https://leetcode.com/problems/number-of-provinces/) — components on an adjacency matrix.
- [LC 323 — Number of Connected Components in an Undirected Graph](https://leetcode.com/problems/number-of-connected-components-in-an-undirected-graph/) — components on an edge list.
- [LC 207 — Course Schedule](https://leetcode.com/problems/course-schedule/) — directed cycle detection (3-coloring or Kahn).
- [LC 210 — Course Schedule II](https://leetcode.com/problems/course-schedule-ii/) — also emit the topological order.
- [LC 261 — Graph Valid Tree](https://leetcode.com/problems/graph-valid-tree/) — undirected cycle detection plus connectivity check.
- [LC 269 — Alien Dictionary](https://leetcode.com/problems/alien-dictionary/) — infer edges, then topo sort.
- [LC 444 — Sequence Reconstruction](https://leetcode.com/problems/sequence-reconstruction/) — uniqueness of a topo order.
- [LC 1136 — Parallel Courses](https://leetcode.com/problems/parallel-courses/) — layer count of Kahn's BFS.
- [LC 2050 — Parallel Courses III](https://leetcode.com/problems/parallel-courses-iii/) — critical-path DP on a DAG.
- [LC 802 — Find Eventual Safe States](https://leetcode.com/problems/find-eventual-safe-states/) — reverse-graph topo to peel safe vertices.

**§6 Shortest path**

- [LC 743 — Network Delay Time](https://leetcode.com/problems/network-delay-time/) — single-source Dijkstra.
- [LC 1631 — Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/) — Dijkstra with `max` relaxation.
- [LC 1514 — Path with Maximum Probability](https://leetcode.com/problems/path-with-maximum-probability/) — Dijkstra with multiplicative max relaxation.
- [LC 1976 — Number of Ways to Arrive at Destination](https://leetcode.com/problems/number-of-ways-to-arrive-at-destination/) — Dijkstra carrying a path counter.
- [LC 787 — Cheapest Flights Within K Stops](https://leetcode.com/problems/cheapest-flights-within-k-stops/) — Bellman-Ford rounds or Dijkstra with `(city, hops)`.
- [LC 1334 — Find the City With the Smallest Number of Neighbors at a Threshold Distance](https://leetcode.com/problems/find-the-city-with-the-smallest-number-of-neighbors-at-a-threshold-distance/) — Floyd-Warshall, then count reachable.
- [LC 1462 — Course Schedule IV](https://leetcode.com/problems/course-schedule-iv/) — transitive closure (Floyd-Warshall with OR).
- [LC 778 — Swim in Rising Water](https://leetcode.com/problems/swim-in-rising-water/) — Dijkstra on a grid with `max` cost.
- [LC 407 — Trapping Rain Water II](https://leetcode.com/problems/trapping-rain-water-ii/) — priority-queue BFS inward from the boundary.

**§7 DSU**

- [LC 547 — Number of Provinces](https://leetcode.com/problems/number-of-provinces/) — count components via DSU roots.
- [LC 684 — Redundant Connection](https://leetcode.com/problems/redundant-connection/) — first edge that fails to union.
- [LC 685 — Redundant Connection II](https://leetcode.com/problems/redundant-connection-ii/) — directed: split into two-parents and cycle cases.
- [LC 721 — Accounts Merge](https://leetcode.com/problems/accounts-merge/) — union by shared email.
- [LC 952 — Largest Component Size by Common Factor](https://leetcode.com/problems/largest-component-size-by-common-factor/) — union by shared prime factor.
- [LC 990 — Satisfiability of Equality Equations](https://leetcode.com/problems/satisfiability-of-equality-equations/) — equalities first, inequalities last.
- [LC 1319 — Number of Operations to Make Network Connected](https://leetcode.com/problems/number-of-operations-to-make-network-connected/) — `components − 1` rewires.
- [LC 1971 — Find if Path Exists in Graph](https://leetcode.com/problems/find-if-path-exists-in-graph/) — connectivity query.
- [LC 2316 — Count Unreachable Pairs of Nodes](https://leetcode.com/problems/count-unreachable-pairs-of-nodes/) — pair sum across component sizes.
- [LC 305 — Number of Islands II](https://leetcode.com/problems/number-of-islands-ii/) — online DSU as land is added.
- [LC 399 — Evaluate Division](https://leetcode.com/problems/evaluate-division/) — weighted DSU (ratio to parent).

**§8 MST**

- [LC 1135 — Connecting Cities With Minimum Cost](https://leetcode.com/problems/connecting-cities-with-minimum-cost/) — vanilla MST.
- [LC 1168 — Optimize Water Distribution in a Village](https://leetcode.com/problems/optimize-water-distribution-in-a-village/) — virtual-node trick.
- [LC 1584 — Min Cost to Connect All Points](https://leetcode.com/problems/min-cost-to-connect-all-points/) — dense complete graph; Prim or Kruskal.
- [LC 1489 — Find Critical and Pseudo-Critical Edges in MST](https://leetcode.com/problems/find-critical-and-pseudo-critical-edges-in-minimum-spanning-tree/) — rerun Kruskal with each edge forced/excluded.

**§9 Tarjan family**

- [LC 1192 — Critical Connections in a Network](https://leetcode.com/problems/critical-connections-in-a-network/) — bridges via `low`.
- [LC 2127 — Maximum Employees to Be Invited to a Meeting](https://leetcode.com/problems/maximum-employees-to-be-invited-to-a-meeting/) — functional-graph SCC plus chain layering.

**§10 Bipartite**

- [LC 785 — Is Graph Bipartite?](https://leetcode.com/problems/is-graph-bipartite/) — BFS 2-coloring.
- [LC 886 — Possible Bipartition](https://leetcode.com/problems/possible-bipartition/) — same on a "dislikes" graph.
- [LC 1042 — Flower Planting With No Adjacent](https://leetcode.com/problems/flower-planting-with-no-adjacent/) — greedy 4-coloring on bounded-degree graphs.

**§12 Euler / Hamilton**

- [LC 332 — Reconstruct Itinerary](https://leetcode.com/problems/reconstruct-itinerary/) — Eulerian path via Hierholzer's.
- [LC 847 — Shortest Path Visiting All Nodes](https://leetcode.com/problems/shortest-path-visiting-all-nodes/) — Hamilton on small graphs via `(node, mask)` BFS.
- [LC 943 — Find the Shortest Superstring](https://leetcode.com/problems/find-the-shortest-superstring/) — Hamilton bitmask DP on a string-overlap graph.

Practice tip: when you complete a problem, write one sentence describing *which variation of which skeleton* it is. After 30 problems, the skeleton list collapses to about six. That is the goal.
