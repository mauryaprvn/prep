# Graphs, Part 3: Shortest Paths

Audience: Senior and staff interviews
Language: Go 1.22
Prerequisite: [Part 1 — Traversal](graph-1-traversal.md). Every algorithm here is the Part 1 loop with the relaxation rule made explicit.

```text
definition -> invariant -> variation -> problem family -> code
```

## The idea: "first time seen" was a relaxation all along

In Part 1, BFS set a distance the first time it discovered a node, and that was correct because the FIFO queue handed out nodes in distance order. Generalize that hidden step into a named operation:

```text
relax(u, v, w):
    if dist[u] + w < dist[v]:
        dist[v] = dist[u] + w
        parent[v] = u
```

A shortest-path algorithm is now fully described by two choices:

```text
1. which node do I pull from the frontier next?   (ordering rule)
2. when do I trust dist[u] as final?              (the settle condition)
```

![Relaxation: an edge offers v a cheaper route through u](assets/graph/relaxation.svg)

BFS is the special case where every weight is 1, so distance order equals discovery order and `dist[u]` is final the moment `u` is dequeued. The rest of this part relaxes that assumption one weight model at a time.

```text
all weights = 1        -> BFS (queue)
weights in {0,1}       -> 0-1 BFS (deque)
weights >= 0           -> Dijkstra (min-heap)
weights any, no neg cycle -> Bellman-Ford (relax all edges V-1 times)
all pairs              -> Floyd-Warshall (DP over intermediates)
```

## Variation: BFS distance, made explicit

**What we tweak:** store the distance the relaxation produces instead of a bare `seen` flag.

```go
func bfsDist(g [][]int, src int) []int {
    n := len(g)
    dist := make([]int, n)
    for i := range dist {
        dist[i] = -1 // -1 = unreached
    }

    dist[src] = 0
    queue := []int{src}
    for len(queue) > 0 {
        u := queue[0]
        queue = queue[1:]
        for _, v := range g[u] {
            if dist[v] == -1 { // first time seen = relaxed once, and it is final
                dist[v] = dist[u] + 1
                queue = append(queue, v)
            }
        }
    }
    return dist
}
```

`dist[v] == -1` is doing double duty as the visited check and the relaxation guard. With unit weights, the first relaxation is always the best, so no node is ever relaxed twice. That stops being true the moment weights vary.

- [Shortest Path in Binary Matrix (LC 1091)](https://leetcode.com/problems/shortest-path-in-binary-matrix/)

## Variation: multi-source BFS

**What we tweak:** seed the queue with *every* source at distance 0.

If you want the distance from each node to its *nearest* source among many, you do not run BFS once per source. You push all sources first. The queue still hands out nodes in distance order, so the first time a node is reached, it is reached from the closest source.

```go
func multiSourceBFS(g [][]int, sources []int) []int {
    n := len(g)
    dist := make([]int, n)
    for i := range dist {
        dist[i] = -1
    }

    queue := make([]int, 0, len(sources))
    for _, s := range sources {
        dist[s] = 0
        queue = append(queue, s) // all sources enter the first layer together
    }

    for len(queue) > 0 {
        u := queue[0]
        queue = queue[1:]
        for _, v := range g[u] {
            if dist[v] == -1 {
                dist[v] = dist[u] + 1
                queue = append(queue, v)
            }
        }
    }
    return dist
}
```

The diff from single-source BFS is only the seeding loop. Conceptually it is identical to adding a virtual super-source connected to every real source with a zero-cost edge.

```diff
- dist[src] = 0
- queue := []int{src}
+ for _, s := range sources {
+     dist[s] = 0
+     queue = append(queue, s)
+ }
```

- [Rotting Oranges (LC 994)](https://leetcode.com/problems/rotting-oranges/)
- [01 Matrix (LC 542)](https://leetcode.com/problems/01-matrix/) — sources are all the zeros
- [Walls and Gates (LC 286)](https://leetcode.com/problems/walls-and-gates/)

## Variation: 0-1 BFS with a deque

**What we tweak:** edges cost 0 or 1, so push a 0-edge neighbor to the **front** of the frontier and a 1-edge neighbor to the **back**.

A plain queue assumes every edge advances the distance by the same amount. With weights in `{0,1}`, a 0-edge keeps you in the *current* distance layer and a 1-edge moves you to the next. A deque models exactly that: front = "still this layer," back = "next layer." This keeps the deque in non-decreasing distance order without a heap.

![0-1 BFS: 0-edges go to the front, 1-edges to the back of a deque](assets/graph/01-bfs-deque.svg)

First, one new building block. This is the first **weighted** section, and an unweighted adjacency list cannot carry costs. In Part 1 the graph was `g [][]int`, where `g[u]` simply listed the neighbor ids reachable from `u`. A weighted graph needs one extra number per neighbor — the edge's cost — so each adjacency entry becomes a tiny struct instead of a bare `int`:

```go
// One outgoing edge from some node: where it leads, and what it costs.
type Edge struct {
    to     int // id of the neighbor this edge points to
    weight int // cost of crossing this edge (0 or 1 in this variation)
}
```

Then `g [][]Edge` is just the weighted twin of Part 1's `g [][]int`: `g[u]` is the slice of edges leaving `u`, and inside the loop `e.to` is the neighbor and `e.weight` is its cost. The same `Edge` type carries every weighted algorithm from here on (Dijkstra, then Prim in Part 4) — it is defined once and reused.

```go
func zeroOneBFS(g [][]Edge, src, n int) []int {
    const inf = 1 << 30
    dist := make([]int, n)
    for i := range dist {
        dist[i] = inf // unreached
    }
    dist[src] = 0

    deque := []int{src}
    for len(deque) > 0 {
        u := deque[0] // pop the front
        deque = deque[1:]

        for _, e := range g[u] {
            neighbor, cost := e.to, e.weight
            // relax: is reaching `neighbor` through u cheaper than its best so far?
            if dist[u]+cost < dist[neighbor] {
                dist[neighbor] = dist[u] + cost
                if cost == 0 {
                    deque = append([]int{neighbor}, deque...) // 0-cost: same layer -> front
                } else {
                    deque = append(deque, neighbor) // 1-cost: next layer -> back
                }
            }
        }
    }
    return dist
}
```

The diff from BFS is the explicit relaxation (`dist[u]+cost < dist[neighbor]`) plus the front/back choice. A node can now be relaxed more than once, so the guard is the distance comparison, not a `seen` flag.

One implementation caveat: `append([]int{e.to}, deque...)` reads cleanly but copies the whole deque, so each front-push is O(n). To actually hit O(V+E), back the deque with a ring buffer or a head/tail index pair (or `container/list`) so both ends are O(1). The slice form above is for readability only.

**Is this just a segue into Dijkstra?** No — it is a real technique you reach for on its own. 0-1 BFS is the *specialization* of Dijkstra for the case where every edge is 0 or 1: it gives the same shortest distances but drops the `log V` heap factor, running in **O(V+E)** instead of **O((V+E) log V)**. Whenever a problem's "cost" is binary — a move is either free or costs one unit — prefer it over a heap. The tell is a grid or graph where some transitions are free and others charge exactly one:

```text
free move (cost 0)            charged move (cost 1)
- walk into an empty cell      - break/remove one obstacle
- ride an existing edge        - add one new edge / one transfer
- stay in the same component    - cross into a different one
```

This is genuinely common on grids: the `0`/`1` weights fall out of the rules, and a `log V` saving matters at grid sizes of 10⁶ cells. It only stops working the moment a weight that is not 0 or 1 appears — then you must move up to the full heap (the very next variation).

- [Minimum Obstacle Removal to Reach Corner (LC 2290)](https://leetcode.com/problems/minimum-obstacle-removal-to-reach-corner/) — stepping onto an obstacle costs 1, a free cell costs 0.
- [Minimum Cost to Make at Least One Valid Path in a Grid (LC 1368)](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/) — following the existing arrow is free, turning costs 1.

(Contrast: [Shortest Path in a Grid with Obstacles Elimination (LC 1293)](https://leetcode.com/problems/shortest-path-in-a-grid-with-obstacles-elimination/) looks similar but every step costs 1 — it is plain BFS with the state-augmentation idea below, not 0-1 BFS.)

## Variation: Dijkstra = order the frontier by `dist[u]`

**What we tweak:** weights are now arbitrary non-negatives, so the frontier becomes a **min-heap keyed by current distance**. Always expand the closest unsettled node.

With general non-negative weights you cannot expand in insertion order; a later-discovered node might be closer. A min-heap always hands you the globally smallest tentative distance, and that is the key to the correctness invariant:

```text
when a node u is popped with the minimum tentative distance,
no future relaxation can make it smaller (all edge weights >= 0),
so dist[u] is final the moment it is popped.
```

![Dijkstra settles the nearest frontier node; settled distances never change](assets/graph/dijkstra-frontier.svg)

Because Go's `container/heap` is verbose, here is the full setup once. It reuses the `Edge` type from the 0-1 BFS section above; later algorithms (Prim in Part 4) reuse the same `Edge` and heap.

```go
import "container/heap"

// Edge{to, weight} is defined in the 0-1 BFS section above.

type Item struct{ node, dist int } // a heap entry: a node and its tentative distance
type PQ []Item

func (p PQ) Len() int            { return len(p) }
func (p PQ) Less(i, j int) bool  { return p[i].dist < p[j].dist } // min by distance
func (p PQ) Swap(i, j int)       { p[i], p[j] = p[j], p[i] }
func (p *PQ) Push(x any)         { *p = append(*p, x.(Item)) }
func (p *PQ) Pop() any {
    old := *p
    it := old[len(old)-1]
    *p = old[:len(old)-1]
    return it
}

func dijkstra(g [][]Edge, src, n int) []int {
    dist := make([]int, n)
    for i := range dist {
        dist[i] = 1 << 60
    }
    dist[src] = 0

    pq := &PQ{{src, 0}}
    for pq.Len() > 0 {
        it := heap.Pop(pq).(Item)
        u := it.node
        if it.dist > dist[u] {
            continue // stale heap entry: a better dist was already settled
        }
        for _, e := range g[u] {
            if dist[u]+e.weight < dist[e.to] {
                dist[e.to] = dist[u] + e.weight
                heap.Push(pq, Item{e.to, dist[e.to]})
            }
        }
    }
    return dist
}
```

### Dissecting the loop, one pop at a time

The whole algorithm is three moves repeated until the heap drains:

```text
1. pop the smallest (node u, tentative distance d) from the heap
2. if d is stale (d > dist[u]), skip u — it was already settled cheaper
3. otherwise settle u as final, and relax each outgoing edge,
   pushing a fresh heap entry for every neighbor that improves
```

Move 2 is the line everyone squints at — `if it.dist > dist[u] { continue }`. To see *why it exists and when it fires*, you have to know one thing about Go's heap: `container/heap` gives you push and pop but **no decrease-key**. There is no O(log V) way to reach into the heap, find the existing entry for a node, and lower its key. So Dijkstra uses **lazy deletion**: when a neighbor's distance improves, you push a brand-new entry and leave the old, now-worse one sitting in the heap. A node can therefore appear in the heap several times — once per improvement.

![A node sits in the heap twice; it settles on the first cheap pop, later pops are stale](assets/graph/dijkstra-stale-entry.svg)

**How move 2 gets hit.** Trace `s→a (1), s→b (5), a→b (1)`:

```text
pop s(0)  settle s; relax → push (a,1), (b,5)
pop a(1)  settle a; relax a→b → dist[b] 5→2 → push (b,2)   heap now has (b,2) AND (b,5)
pop b(2)  2 == dist[b] → settle b
pop b(5)  5 > dist[b]=2 → STALE → continue, do nothing
```

The check fires whenever a node was improved *after* an entry for it was already pushed — i.e. whenever a node has more than one relaxing in-edge. On a sparse line graph it may never fire; on a dense graph it fires constantly. Either way each node settles exactly once (its first, smallest pop), and every later pop of that node is discarded in O(1). Correctness is never at risk because a stale pop carries an *older, larger* distance — acting on it could only make things worse, and the guard refuses to.

**Can you avoid stale entries?** Three options, in increasing order of machinery:

```text
lazy deletion (shown)   push duplicates, skip stale pops.   heap holds up to O(E)
                        Simplest; what almost every interview solution uses.

settled []bool flag     set settled[u]=true on first pop, `if settled[u] {continue}`.
                        Equivalent to the dist check; some find it clearer. Still
                        pushes duplicates — it just skips on a bool instead.

indexed / Fibonacci heap real decrease-key: at most one entry per node, heap size
                        O(V), Θ(E + V log V). Rarely worth the code in an interview;
                        name it as the theoretical optimum and move on.
```

The one thing you must **not** do is settle a node when you *push* it. In Part 1's BFS you marked `seen` on push, because with unit weights the first push already had the final distance. In Dijkstra that is false — the first time `v` is pushed it may carry a beatable distance. **Settle on pop, never on push.** Marking on push is the classic Dijkstra bug.

A few more coding habits worth burning in, since interviewers poke at exactly these:

- **The comparator must be a *min*-heap** (`Less` returns `dist[i] < dist[j]`). A copy-pasted max-heap silently computes nonsense.
- **For a single target, return the moment you *pop* the target**, not when you push it — it is only proven final on pop. That early exit is the most common legitimate optimization.
- **Pick an `INF` sentinel that survives `+ weight` without overflowing.** `1<<60` is safe for Go's 64-bit `int`; `math.MaxInt` then `+w` wraps to negative and corrupts the relaxation.
- **Mind node labels.** Several problems (e.g. LC 743) number nodes `1..n`; size arrays `n+1` and ignore index 0, or you get an off-by-one.
- **Guard relaxation from unreached nodes only where it can happen.** In this pop-driven form `dist[u]` is always real (you only relax a settled `u`), so no guard is needed — but in the edge-list form (Bellman-Ford, and the `k`-stops variant below) you must check `dist[u] != INF` before relaxing.

### Complexity, derived

Charge every line of the code its own cost — `(cost of one execution) × (number of executions)` — and sum. That is the whole derivation; the picture does it line by line:

![Annotating each line of Dijkstra with its cost and run count sums to O((V+E) log V)](assets/graph/dijkstra-complexity.svg)

As one expression, the total work is

```text
T(V, E)  =  O(V)                +  (#pops)·O(log H)  +  (Σ_u deg(u))·O(1)  +  (#pushes)·O(log H)
            └ initialize dist ┘    └ extract-min ┘       └ scan each edge ┘    └ heap insert ┘
```

and three facts collapse it:

- **`Σ_u deg(u) = E`** (directed) or `2E` (undirected) — settling every node scans every out-edge exactly once, so the edge work is linear, not `V × V`.
- **`#pushes ≤ E`**, because each push comes from one successful relaxation and there are at most `E` of those; and **`#pops ≤ #pushes`**, since you cannot pop more than you push. Both counts are `O(E)`.
- **`H ≤ E`** (the heap never holds more than the entries pushed), so each heap op costs `O(log H) = O(log E) ≤ O(2 log V)`, using `E ≤ V²`.

Substituting:

```text
T = O(V) + O(E)·O(log V) + O(E)·O(1) + O(E)·O(log V)
  = O(V + E log V)
```

so **`T = O((V + E) log V)`**. For a connected graph `E ≥ V − 1`, the `E log V` term dominates and it is usually written **`O(E log V)`**. Reading it intuitively: you do a constant amount of work per *edge*, a `log V` amount of work per *heap event*, and there are `O(E)` heap events — the `log V` is the entire price of using a heap, and it is exactly what buys you arbitrary non-negative weights over 0-1 BFS's plain deque.

(One more invariant to keep straight, used by the next variations: **non-negative weights are mandatory.** A negative edge could improve an already-settled node, breaking "final when popped." When weights can go negative, you must leave Dijkstra for Bellman-Ford.)

- [Network Delay Time (LC 743)](https://leetcode.com/problems/network-delay-time/)
- [Path With Minimum Effort (LC 1631)](https://leetcode.com/problems/path-with-minimum-effort/)
- [Cheapest Flights Within K Stops (LC 787)](https://leetcode.com/problems/cheapest-flights-within-k-stops/) — needs the state augmentation below.

## Variation: modified cost functions

**What we tweak:** keep Dijkstra's machinery, but change what "distance" accumulates and what `Less` compares.

Dijkstra does not require the cost to be a sum of weights. It requires that extending a path never *decreases* the comparison key (monotonicity). Swap the relaxation arithmetic and you cover a family of problems:

```text
sum of weights        dist[v] = dist[u] + w           classic shortest path
max edge on the path   dist[v] = max(dist[u], w)       minimize the worst step
min edge on the path   dist[v] = min(dist[u], w), max-heap   maximize the bottleneck
product (0..1 probs)   dist[v] = dist[u] * p,  max-heap   maximize success probability
```

Path With Minimum Effort minimizes the largest single step, so the relaxation is a `max`, not a `+`:

```diff
- if dist[u]+e.weight < dist[e.to] {
-     dist[e.to] = dist[u] + e.weight
+ effort := max(dist[u], e.weight)
+ if effort < dist[e.to] {
+     dist[e.to] = effort
```

- [Path With Minimum Effort (LC 1631)](https://leetcode.com/problems/path-with-minimum-effort/) — minimize the max step.
- [Swim in Rising Water (LC 778)](https://leetcode.com/problems/swim-in-rising-water/) — same min-max shape.
- [Path With Maximum Probability (LC 1514)](https://leetcode.com/problems/path-with-maximum-probability/) — product, max-heap.

## Variation: state augmentation (the node is a tuple)

**What we tweak:** the graph's "node" gains an extra coordinate, so two visits to the same physical place with different budgets are different states.

**Why a plain `dist[place]` breaks.** Dijkstra's whole correctness rests on "the first time I pop a place, its distance is final." Add a budget — "at most `k` stops," "you may erase one wall" — and that invariant collapses, because the *cheapest* way to reach a place might burn the budget that a slightly costlier route would have saved. The cheapest arrival is no longer the best arrival; "best" now depends on a hidden second number. Formally, the state stopped being **Markovian**: knowing only *where* you are no longer determines your future — you also need to know *how much budget remains*.

Take Cheapest Flights (`0→1` costs 100, `1→2` costs 100, `0→2` costs 500), source 0, destination 2, with at most `k = 1` stop (≤ 2 flights):

```text
arrive at city 2 directly  0→2      cost 500, used 1 flight, 0 stops
arrive at city 2 via 1     0→1→2    cost 200, used 2 flights, 1 stop
```

If you collapse city 2 to `dist[2] = min(500, 200) = 200`, you have silently forgotten that the 200 route spent an extra flight. With `k = 0` that route is illegal and the real answer is 500 — but `dist[2]` already threw away the information needed to know that. The fix is to stop collapsing: make the budget part of the node's identity, so "city 2 reached with 1 flight" and "city 2 reached with 2 flights" are **different nodes**. On that larger graph the settle-once invariant holds again, and ordinary Dijkstra/BFS runs unchanged.

![Folding the stop count into the node turns one city into several distinct states](assets/graph/state-augmentation.svg)

```text
plain state:      dist[place]
augmented state:  dist[place][stopsUsed]   for Cheapest Flights Within K Stops
                  dist[r][c][hasEraser]     for grid-with-one-removal problems
                  dist[node][parity]        when only even/odd-length paths count
```

The mechanical recipe is always the same three steps:

```text
1. find the hidden number that makes the cheapest arrival not always the best
2. add it as a dimension of the state (and of the dist / visited arrays)
3. run the same traversal; an edge now moves you in BOTH place and budget
```

The cost is exactly the size of the new dimension: `k` stops multiplies the state space (and the runtime) by `k+1`. That is usually fine, and it is why "≤ k something" almost always means "augment the state by k."

Written with the tuple made explicit, the state is `(city, flightsUsed)` and the table `best[t][city]` is the SVG's columns turned into code — exactly "the cheapest cost to reach `city` using at most `t` flights" (`k` stops = `k+1` flights):

```go
func findCheapestPrice(n int, flights [][]int, src, dst, k int) int {
    const INF = 1 << 30

    // best[t][city] = cheapest cost to reach `city` using at most t flights.
    best := make([][]int, k+2) // rows t = 0 .. k+1
    for t := range best {
        best[t] = make([]int, n)
        for c := range best[t] {
            best[t][c] = INF
        }
        best[t][src] = 0 // reaching src costs 0 no matter how many flights
    }

    for t := 1; t <= k+1; t++ {
        copy(best[t], best[t-1]) // "at most t" includes everything from "at most t-1"
        for _, f := range flights {
            u, v, w := f[0], f[1], f[2]
            // take ONE more flight, reading only the PREVIOUS row
            if best[t-1][u] != INF && best[t-1][u]+w < best[t][v] {
                best[t][v] = best[t-1][u] + w
            }
        }
    }

    if best[k+1][dst] == INF {
        return -1
    }
    return best[k+1][dst]
}
```

Watch the table fill, one row per flight budget:

![Filling best[t][city] round by round: copy the row above, then relax each edge from it](assets/graph/cheapest-flights-dp.svg)

Each round does two things, and the picture shows why both are needed:

- **copy `best[t-1]` into `best[t]`** (green) — anything reachable in at most `t-1` flights is reachable in at most `t` too, so the cheap direct `0→2 = 500` from round 1 stays alive in round 2.
- **relax every edge reading only `best[t-1]`** (blue) — in round 2, `best[1][1]=100` plus edge `1→2 (100)` gives `200`, which beats the copied `500`. Reading the previous row (never the current one) is what limits each round to **one** extra flight; reading `best[t]` mid-round would let a single round chain several flights and blow the budget.

**What one round buys, and why `k+1` of them.** A single round of relaxation means exactly one thing: *extend every path found so far by one more flight.* That gives each row a precise, cumulative meaning:

```text
row 0 (before any round):  only the source is reachable   → paths using 0 flights
after round 1:             best[1] = cheapest cost using AT MOST 1 flight
after round 2:             best[2] = cheapest cost using AT MOST 2 flights
...
after round t:             best[t] = cheapest cost using AT MOST t flights
```

"`k` stops" means you may pass through `k` intermediate cities, which is `k+1` flights (`k+1` edges). So you relax `k+1` times and read the answer from row `k+1`. Relax more and you would allow longer paths you are not permitted; relax fewer and you would miss legal ones. **Bounding the rounds = bounding the edges = bounding the stops** — that single equivalence is the whole technique, and it is exactly why the same loop reappears as Bellman-Ford next.

**Why the array is `k+2` rows.** You need one row per flight count from `0` through `k+1` *inclusive*: row `0` is the source before any flight, then rows `1 … k+1`. That is `(k+1) − 0 + 1 = k+2` rows. The classic off-by-one is sizing it `k+1` and silently dropping either the zero-flight base row or the final `k+1` row.

The answer is the last row at the target: `best[k+1][dst] = best[2][2] = 200`.

Now the compression. The loop only ever reads row `t-1` to write row `t`, so you can throw away every older row and keep a single rolling array plus a per-round snapshot. That collapse is *literally* bounded Bellman-Ford:

```go
// rolling 1-D form: same algorithm, O(n) space instead of O(n·k)
dist := /* INF everywhere except dist[src] = 0 */
for t := 0; t <= k; t++ {
    snapshot := append([]int(nil), dist...) // read the previous round only
    for _, f := range flights {
        u, v, w := f[0], f[1], f[2]
        if snapshot[u] != INF && snapshot[u]+w < dist[v] {
            dist[v] = snapshot[u] + w
        }
    }
}
```

This is the bridge to Bellman-Ford: bounding the number of stops is the same as bounding the number of relaxation rounds. The snapshot is not optional — it is what enforces "one edge per round," exactly the role row `t-1` played above.

**How to reach for this in an interview.** You do not pattern-match the problem name; you catch your own first solution breaking. The thought process is a short loop:

```text
1. Model it as plain shortest path first. Node = the obvious thing (a city, a cell).
2. Sanity-check the greedy invariant out loud: "is the cheapest way to reach X
   always the best way?" Try to break it with a tiny example.
3. If a cheap arrival can be WORSE later, find the hidden variable that explains
   why — the thing the cheap path spent (stops, fuel, a wall-break, a parity flip).
4. Promote that variable into the node: node = (place, thatVariable). Re-run the
   same Dijkstra/BFS. The greedy invariant holds again on the bigger graph.
```

The fastest tell is in the wording. A constraint phrased as a **budget or counter** —
"at most `k` stops," "you may remove one obstacle," "exactly an even number of edges," "with at most `c` fuel" — is almost always asking you to add that counter as a state dimension. The verbal cue to say in the room is: *"`dist[place]` isn't a sufficient state here, because the best continuation also depends on `<the budget>`, so I'll make the node `(place, budget)`."* That single sentence is what an interviewer is listening for; the code afterward is mechanical. Budget the cost too — the state space, and the runtime, multiply by the size of the new dimension (`k+1` here), so confirm that bound is acceptable before you start typing.

- [Cheapest Flights Within K Stops (LC 787)](https://leetcode.com/problems/cheapest-flights-within-k-stops/)

## Variation: Bellman-Ford = drop the ordering, relax everything V−1 times

**What we tweak:** remove the frontier entirely. With negative edges, no greedy "closest first" order is safe, so relax *every* edge, and repeat enough times that any shortest path can fully form.

A shortest path has at most `V-1` edges (no repeated node). One full pass over all edges extends every correct prefix by one more edge, so after `V-1` passes every shortest path is complete.

```text
invariant after pass i:
  dist[v] is correct for every shortest path that uses at most i edges
=> after V-1 passes, all simple shortest paths are settled
```

```go
func bellmanFord(n int, edges [][3]int, src int) ([]int, bool) {
    const INF = 1 << 60
    dist := make([]int, n)
    for i := range dist {
        dist[i] = INF
    }
    dist[src] = 0

    for pass := 0; pass < n-1; pass++ {
        for _, e := range edges {
            u, v, w := e[0], e[1], e[2]
            if dist[u] != INF && dist[u]+w < dist[v] {
                dist[v] = dist[u] + w
            }
        }
    }

    // one extra pass: any further improvement means a reachable negative cycle
    for _, e := range edges {
        u, v, w := e[0], e[1], e[2]
        if dist[u] != INF && dist[u]+w < dist[v] {
            return dist, false // negative cycle detected
        }
    }
    return dist, true
}
```

Bellman-Ford gives two things Dijkstra cannot: it tolerates negative edges, and the `V`-th pass *detects negative cycles* (a path that can be made arbitrarily cheap). Cost is `O(V·E)` — pay this only when weights can be negative.

- [Cheapest Flights Within K Stops (LC 787)](https://leetcode.com/problems/cheapest-flights-within-k-stops/) — `k+1` passes is bounded Bellman-Ford.

## Variation: Floyd-Warshall = DP over allowed intermediates

**What we tweak:** ask for *all* pairs at once, and order the work by which nodes are allowed in the middle of a path.

For all-pairs shortest paths on a small dense graph, run a DP whose stages are "paths allowed to route through nodes `0..k`." Adding node `k` as a legal waypoint can only help via the single check "is going through `k` cheaper?"

```text
dist[i][j] = min(dist[i][j], dist[i][k] + dist[k][j])  for k = 0..n-1
read aloud: best i->j using {0..k} = better of (without k) and (i->k->j)
```

The loop order is the lesson — `k` must be the **outermost** loop, because stage `k` builds on the fully-completed stage `k-1`.

```go
func floydWarshall(dist [][]int) {
    n := len(dist)
    for k := 0; k < n; k++ { // intermediate node, OUTERMOST
        for i := 0; i < n; i++ {
            for j := 0; j < n; j++ {
                if dist[i][k]+dist[k][j] < dist[i][j] {
                    dist[i][j] = dist[i][k] + dist[k][j]
                }
            }
        }
    }
}
```

Cost is `O(V³)` and space `O(V²)`. Use it when `V` is a few hundred and you need every pair, or when the problem is naturally "reachability/closure" (run the same triple loop with OR for transitive closure).

- [Find the City With the Smallest Number of Neighbors at a Threshold Distance (LC 1334)](https://leetcode.com/problems/find-the-city-with-the-smallest-number-of-neighbors-at-a-threshold-distance/)

## Decision table: which shortest-path algorithm?

| Weights | Sources × targets | Use | Cost |
| --- | --- | --- | --- |
| all 1 | single source | BFS | O(V+E) |
| all 1, many sources | nearest of many | multi-source BFS | O(V+E) |
| 0 or 1 | single source | 0-1 BFS (deque) | O(V+E) |
| ≥ 0 | single source | Dijkstra (min-heap) | O((V+E) log V) |
| any, no neg cycle | single source | Bellman-Ford | O(V·E) |
| any, bounded edges | single source, ≤ k hops | k-round Bellman-Ford | O(k·E) |
| any | all pairs, dense | Floyd-Warshall | O(V³) |

Reach for the cheapest row that fits the weight model. Dijkstra is the default for "weighted shortest path"; the only reasons to leave it are negative edges (Bellman-Ford), all-pairs on a small graph (Floyd-Warshall), or unit/binary weights where a queue or deque beats a heap.

**2-second recall — Bellman-Ford vs Floyd-Warshall.** Ask "do I want a *row* or a *table*?"

| | Bellman-Ford | Floyd-Warshall |
| --- | --- | --- |
| Mnemonic | one **Bell** rings from one source | **Floyd** lays the **Floor** (whole grid) |
| Answer shape | 1-D `dist[]` — single source | 2-D `dist[i][j]` — all pairs |
| Loop | relax every edge, `V−1` rounds | triple `for k / for i / for j` |
| Cost | O(V·E) | O(V³) |

If you can picture `dist[i][k] + dist[k][j]` with `k` outermost, it is Floyd. If you picture "relax all edges, `V−1` times," it is Bellman-Ford — the same loop you already met as bounded rounds in Cheapest Flights ("`k` stops = `k` rounds").

## Problem Set: Code

### Network Delay Time

> **Problem statement**
>
> A network of `n` nodes; `times[i] = [u, v, w]` is a directed edge with travel time `w`. From source `k`, return the time for all nodes to receive a signal, or `-1` if some node is unreachable.

Single-source Dijkstra; the answer is the maximum settled distance.

```go
func networkDelayTime(times [][]int, n, k int) int {
    g := make([][]Edge, n+1)
    for _, t := range times {
        g[t[0]] = append(g[t[0]], Edge{t[1], t[2]})
    }

    dist := dijkstra(g, k, n+1) // reuse the Dijkstra above (nodes are 1..n)

    ans := 0
    for node := 1; node <= n; node++ {
        if dist[node] >= 1<<60 {
            return -1 // unreachable
        }
        if dist[node] > ans {
            ans = dist[node]
        }
    }
    return ans
}
```

### 01 Matrix

> **Problem statement**
>
> Given a binary matrix, return a matrix of the distance from each cell to the nearest `0`.

Multi-source BFS from all the zeros at once. The first time a `1` is reached, it is reached from its nearest zero.

```go
func updateMatrix(mat [][]int) [][]int {
    rows, cols := len(mat), len(mat[0])
    dist := make([][]int, rows)
    type cell struct{ r, c int }
    var queue []cell

    for r := 0; r < rows; r++ {
        dist[r] = make([]int, cols)
        for c := 0; c < cols; c++ {
            if mat[r][c] == 0 {
                queue = append(queue, cell{r, c}) // every 0 is a source
            } else {
                dist[r][c] = -1 // unvisited
            }
        }
    }

    dirs := [4][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}
    for len(queue) > 0 {
        cur := queue[0]
        queue = queue[1:]
        for _, d := range dirs {
            nr, nc := cur.r+d[0], cur.c+d[1]
            if nr < 0 || nr >= rows || nc < 0 || nc >= cols || dist[nr][nc] != -1 {
                continue
            }
            dist[nr][nc] = dist[cur.r][cur.c] + 1
            queue = append(queue, cell{nr, nc})
        }
    }
    return dist
}
```

### Path With Minimum Effort

> **Problem statement**
>
> On a grid of heights, a path's effort is the maximum absolute height difference between consecutive cells. Return the minimum effort to go from top-left to bottom-right.

Dijkstra with a min-max relaxation: the path cost is the worst single step, so relax with `max`, not `+`.

```go
func minimumEffortPath(heights [][]int) int {
    rows, cols := len(heights), len(heights[0])
    effort := make([][]int, rows)
    for r := range effort {
        effort[r] = make([]int, cols)
        for c := range effort[r] {
            effort[r][c] = 1 << 30
        }
    }
    effort[0][0] = 0

    pq := &EffortPQ{{0, 0, 0}}
    dirs := [4][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}

    for pq.Len() > 0 {
        cur := heap.Pop(pq).(cellEffort)
        if cur.e > effort[cur.r][cur.c] {
            continue // stale
        }
        if cur.r == rows-1 && cur.c == cols-1 {
            return cur.e
        }
        for _, d := range dirs {
            nr, nc := cur.r+d[0], cur.c+d[1]
            if nr < 0 || nr >= rows || nc < 0 || nc >= cols {
                continue
            }
            diff := abs(heights[nr][nc] - heights[cur.r][cur.c])
            ne := max(cur.e, diff) // worst step so far on this path
            if ne < effort[nr][nc] {
                effort[nr][nc] = ne
                heap.Push(pq, cellEffort{ne, nr, nc})
            }
        }
    }
    return 0
}

// One named item type, used by both the heap methods and the push/pop sites.
// (Mixing a named type with an anonymous struct here is a classic Go heap bug.)
type cellEffort struct{ e, r, c int }

type EffortPQ []cellEffort

func (p EffortPQ) Len() int           { return len(p) }
func (p EffortPQ) Less(i, j int) bool { return p[i].e < p[j].e }
func (p EffortPQ) Swap(i, j int)      { p[i], p[j] = p[j], p[i] }
func (p *EffortPQ) Push(x any)        { *p = append(*p, x.(cellEffort)) }
func (p *EffortPQ) Pop() any {
    old := *p
    it := old[len(old)-1]
    *p = old[:len(old)-1]
    return it
}

func abs(x int) int { if x < 0 { return -x }; return x }
func max(a, b int) int { if a > b { return a }; return b }
```

## Decision Summary

| If the problem says... | Think... |
| --- | --- |
| fewest steps, unit cost | BFS distance |
| nearest of many starts | multi-source BFS |
| edge costs are 0 or 1 | 0-1 BFS with a deque |
| non-negative weights, one source | Dijkstra |
| minimize the worst step / maximize bottleneck | Dijkstra with max/min relaxation |
| budget like "≤ k stops / one removal" | augment the state, then Dijkstra/BFS |
| negative edges, or detect a negative cycle | Bellman-Ford |
| all pairs on a small dense graph | Floyd-Warshall |

One relaxation rule, several frontiers. The frontier you pick is dictated entirely by the weight model. Part 4 changes the question from "how far" to "are these connected," and a new invariant — disjoint sets — answers it faster than any traversal.
