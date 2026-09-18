# Decision Archaeology: Graphs

Companion to `graph-1-traversal.md`, `graph-2-ordering-and-cycles.md`, `graph-3-shortest-paths.md`, and `graph-4-connectivity-mst.md`. Those notes teach the accepted move for each variation: three-color DFS, Kahn's BFS, Dijkstra's frontier, union-find. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable extension of something that already worked, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-two-pointers.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which graph technique from Parts 1–3 it uses.
2. Play the candidate: write the version that looks like the most natural carry-over from a technique that already worked on a neighboring problem, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

Graphs produce many of these mistakes, because so many variations are one-line diffs of each other: undirected cycle detection to directed, BFS to Dijkstra, DFS topo to Kahn's. That one line is where it's easiest to copy without thinking.

---

## Beat 1 — A Directed Graph Needs a Third Color, Not a Parent

### Course Schedule ([LeetCode 207](https://leetcode.com/problems/course-schedule/))

`numCourses` courses, prerequisite pairs `[a, b]` meaning `b` must be taken before `a`. Return whether every course can be finished, which is the same as asking whether the prerequisite graph is acyclic.

**Attempt 1 — carry the undirected cycle rule over as "any re-sighted node is a cycle."** Part 1/2's undirected cycle check is one line: a DFS that re-sees an already-visited neighbor has found a cycle, unless that neighbor is the parent you just arrived from. Directed edges don't have a symmetric "arrived from" edge to exempt, so the naive translation drops the parent exemption entirely and keeps the rest: track one `visited` set, and flag a cycle the moment a scan lands on an already-visited node.

```go
// WRONG: no notion of "on the current path" vs. "finished earlier"
func canFinishNaive(numCourses int, prerequisites [][]int) bool {
    g := make([][]int, numCourses)
    for _, p := range prerequisites {
        g[p[1]] = append(g[p[1]], p[0])
    }
    seen := make([]bool, numCourses)
    var dfs func(u int) bool
    dfs = func(u int) bool {
        seen[u] = true
        for _, v := range g[u] {
            if seen[v] {
                return true // any re-sighting at all is flagged as a cycle
            }
            if dfs(v) {
                return true
            }
        }
        return false
    }
    for c := 0; c < numCourses; c++ {
        if !seen[c] && dfs(c) {
            return false // reports infeasible
        }
    }
    return true
}
```

Counterexample (verified): the diamond `a -> b`, `b -> c`, `a -> c` — a valid DAG, no cycle. DFS from `a` marks `a` seen, descends to `b`, marks `b` seen, descends to `c`, marks `c` seen, `c` has no outgoing edges, returns. Back at `b`, no more edges, returns. Back at `a`, the *second* edge `a -> c` is scanned: `c` is already `seen`, so the naive rule reports a cycle. There is none — brute-force enumeration of both possible course orders (`a,b,c` and `a,c,b` — actually just `a` before both `b` and `c`, `b` before `c`) confirms `numCourses=3` is fully finishable. **Why it's wrong:** in an undirected graph, the only way to re-see a non-parent neighbor is by closing an actual loop, because every edge is symmetric. A directed edge into an already-visited node can just as easily be a **forward edge into a node whose subtree already finished** (`a -> c` here), which proves nothing about a cycle at all. Dropping the parent check without asking what replaces it silently converts "seen" from "closed a loop" into "reachable a second time by any path," which is true of most DAGs with any branching.

**Attempt 2 — the right idea (three colors), but forget to close the loop back to BLACK.** Having learned that directed cycle detection needs to distinguish "currently on my path" from "finished earlier," a candidate introduces GRAY/BLACK — but if the DFS returns from each branch without explicitly resetting the node to BLACK on the way out, the fix is only half-applied: every node that has ever been visited stays GRAY forever, because nothing ever demotes it.

```go
// WRONG: three states in principle, but the exit transition is missing
func canFinishNoReset(numCourses int, prerequisites [][]int) bool {
    g := make([][]int, numCourses)
    for _, p := range prerequisites {
        g[p[1]] = append(g[p[1]], p[0])
    }
    const white, gray = 0, 1
    color := make([]int, numCourses)
    var dfs func(u int) bool
    dfs = func(u int) bool {
        color[u] = gray
        for _, v := range g[u] {
            if color[v] == gray {
                return false
            }
            if color[v] == white && !dfs(v) {
                return false
            }
        }
        return true // BUG: never sets color[u] back to black
    }
    for c := 0; c < numCourses; c++ {
        if color[c] == white && !dfs(c) {
            return false
        }
    }
    return true
}
```

Counterexample (verified), same diamond `a -> b`, `b -> c`, `a -> c`: DFS from `a` paints `a` GRAY, descends to `b` (GRAY), descends to `c` (GRAY), `c` finishes with no reset so it stays GRAY, `b` finishes with no reset so it stays GRAY, back at `a`, the second edge `a -> c` finds `c` still colored GRAY — reported as a back edge into an active ancestor, hence a cycle. Same wrong verdict as Attempt 1, on the same input, but for a **different reason**: Attempt 1 never modeled "on the path" vs. "finished" at all; Attempt 2 modeled it correctly and then never let a node leave the "on the path" state. Telling the two apart matters because the fixes differ: Attempt 1 needs a state added, Attempt 2 needs an existing state's lifecycle completed.

**What works: three colors, with the exit transition to BLACK as a required, not optional, third line.**

```go
func canFinish(numCourses int, prerequisites [][]int) bool {
    g := make([][]int, numCourses)
    for _, p := range prerequisites {
        g[p[1]] = append(g[p[1]], p[0])
    }

    const (white, gray, black = 0, 1, 2)
    color := make([]int, numCourses)

    var dfs func(u int) bool
    dfs = func(u int) bool {
        color[u] = gray
        for _, v := range g[u] {
            if color[v] == gray {
                return false
            }
            if color[v] == white && !dfs(v) {
                return false
            }
        }
        color[u] = black // the exit transition Attempt 2 dropped
        return true
    }

    for c := 0; c < numCourses; c++ {
        if color[c] == white && !dfs(c) {
            return false
        }
    }
    return true
}
```

**One-line proof (from `graph-2-ordering-and-cycles.md`):** GRAY marks exactly the span between a node's entry and exit, i.e. the current recursion path; a back edge into a GRAY node is therefore an edge into a live ancestor, which is precisely what a cycle is, while an edge into a BLACK node lands in a subtree that already finished and can't loop back to anything still open.

**Remaining implementation details:**

- **Self-loops resolve without extra work.** A node `u` with an edge `u -> u`: the edge is scanned while `u` is still GRAY (you're inside its own call), so it's caught immediately ; no special case needed, verified by tracing the loop body directly.
- **Disconnected components need the outer loop.** A prerequisite graph doesn't have to be one connected component; the `for c := 0; c < numCourses; c++` sweep, started only from WHITE nodes, is what guarantees every component gets its own DFS root ; dropping it skips checking any course that happens not to be reachable from course 0.
- **The same three colors answer two different questions.** `canFinish` (feasibility) and `findOrder`/Course Schedule II (an actual order, via Kahn's below) both reduce to "is this a DAG" ; the color scheme doesn't change; only what you do with post-order finish time (build the order) versus a plain GRAY hit (bail out) changes.

**Patterns surfaced:** P5 (Attempt 1: a safety condition, "re-sighting means cycle," carried over from undirected graphs, where it's true, without re-deriving it for a setting where edges no longer imply their own reverse), and a new pattern for Attempt 2's half-applied state machine (see `pitfall-patterns.md` P24).

### Course Schedule II via Kahn's Algorithm ([LeetCode 210](https://leetcode.com/problems/course-schedule-ii/))

Same input; return a valid course order, or an empty slice if none exists.

**Attempt — implement the in-degree relaxation correctly, but trust the loop's own termination as proof of success.** Kahn's algorithm is a queue of in-degree-zero nodes, decrementing neighbors' in-degrees as each node is output. Every piece of that loop can be implemented correctly and it will still *run to completion* (the `while queue` loop always drains, whether or not the graph has a cycle), so a candidate who has only ever seen loops that hang or crash on bad input can reasonably assume "it finished, so it worked."

```go
// WRONG: the relaxation is correct; the missing piece is verifying it visited everything
func findOrderNoCheck(numCourses int, prerequisites [][]int) []int {
    g := make([][]int, numCourses)
    indeg := make([]int, numCourses)
    for _, p := range prerequisites {
        g[p[1]] = append(g[p[1]], p[0])
        indeg[p[0]]++
    }
    queue := make([]int, 0, numCourses)
    for c := 0; c < numCourses; c++ {
        if indeg[c] == 0 {
            queue = append(queue, c)
        }
    }
    order := make([]int, 0, numCourses)
    for len(queue) > 0 {
        u := queue[0]
        queue = queue[1:]
        order = append(order, u)
        for _, v := range g[u] {
            indeg[v]--
            if indeg[v] == 0 {
                queue = append(queue, v)
            }
        }
    }
    return order // BUG: returned unconditionally, cycle or not
}
```

Counterexample (verified): `numCourses = 3`, edges `0 -> 1`, `1 -> 2`, `2 -> 1` (courses 1 and 2 prerequisite each other; course 0 is fine on its own). In-degrees start at `[0, 2, 1]`. Only course 0 ever reaches in-degree 0; it's output, and decrementing its neighbor (`1`) brings `indeg[1]` to `1`, not `0` ; the queue is now empty. The loop exits normally, no error, no panic. `order = [0]`, length 1, returned as if it were a complete, valid schedule for 3 courses — when courses 1 and 2 can never be scheduled at all. **Why it's tempting and wrong:** courses 1 and 2 don't cause the queue to hang or misbehave; they simply never become eligible, so the loop has nothing left to process and stops the same way it would on legitimate success. Nothing about *how* the loop ends distinguishes "processed everyone" from "gave up early because the rest are stuck in a cycle."

**What works: check the output count against the known total before trusting it.**

```go
func findOrder(numCourses int, prerequisites [][]int) []int {
    // ...identical setup and loop as above...
    if len(order) != numCourses {
        return []int{} // cycle: some courses never reached in-degree 0
    }
    return order
}
```

**One-line proof:** a course is only ever enqueued once every one of its prerequisites has already been output, so if a cycle holds a group of courses in mutual dependency, none of them can ever reach in-degree zero , so the count of nodes actually output tells you exactly whether a cycle blocked anything, regardless of how the loop ended.

**Remaining implementation details:**

- **This is the same check the tutorial's own accepted code already contains** (`graph-2-ordering-and-cycles.md`) . It's covered here because the one-line guard is easy to skip as boilerplate, since skipping it doesn't cause a crash.
- **The failure signature transfers beyond graphs.** Any "keep going until the frontier is empty" loop (flood fill, multi-source BFS layer counts) has the same shape: the loop's own emptiness is necessary evidence of nothing left *reachable*, not sufficient evidence that everything *expected* was reached. The two coincide only when you also know nothing was supposed to be stuck.

**Patterns surfaced:** a new pattern for mistaking a loop's own termination for task completion (see `pitfall-patterns.md` P25).

---

## Beat 2 — Dijkstra: Finality Belongs to Extraction, Not Discovery

### Network Delay Time ([LeetCode 743](https://leetcode.com/problems/network-delay-time/))

`n` nodes, directed weighted edges `[u, v, w]`, source `k`. Return the time for a signal to reach every node, or `-1` if some node is unreachable : the maximum over all shortest distances from `k`.

**Attempt 1 — reach for Part 1's unit-weight BFS, since "shortest path" is the phrase that trained that reflex.** Part 1 taught that plain BFS gives shortest paths without a heap, and that is only correct in one case: when every edge costs the same. A candidate moving fast past the fact that this problem hands you a weight `w` per edge can carry the BFS shape over unchanged, counting hops instead of summing weights.

```go
// WRONG: counts edges traversed, not the weight actually paid
func bfsHopCount(g [][]Edge, src, n int) []int {
    dist := make([]int, n)
    for i := range dist {
        dist[i] = -1
    }
    dist[src] = 0
    queue := []int{src}
    for len(queue) > 0 {
        u := queue[0]
        queue = queue[1:]
        for _, e := range g[u] {
            if dist[e.to] == -1 {
                dist[e.to] = dist[u] + 1 // BUG: +1, not +e.weight
                queue = append(queue, e.to)
            }
        }
    }
    return dist
}
```

Counterexample (verified): 3 nodes, edges `0 -> 1` (weight 10), `0 -> 2` (weight 1), `2 -> 1` (weight 1). True shortest distance to node 1 is `2` (via `0 -> 2 -> 1`, cost `1 + 1`), cheaper than the direct edge's cost of `10`. Hop-count BFS visits node 1 directly from node 0 on its first expansion, records `dist[1] = 1` (one hop) and, because BFS marks a node done as soon as it's first reached, never revisits it once it later discovers the two-hop route through node 2. The reported `1` isn't even a real cost of any edge in the graph; it's a hop tally that happens to look like a plausible small number. **Why it fails:** BFS's correctness for unweighted graphs depends entirely on every edge costing the same, so the first time you reach a node really is via the fewest possible edges, which coincides with least cost only when cost and edge-count are the same quantity. The moment weights differ, "fewest edges" and "least total weight" can point at completely different paths.

**Attempt 2 — the right idea (a min-heap ordered by tentative distance), but settle a node the moment it's pushed, not when it's popped.** This is the specific trap `graph-3-shortest-paths.md` calls out by name: with a plain queue, first-discovery is final, so marking "done" on push feels like carrying over a habit that already worked. Under a min-heap it no longer holds, because a node can be pushed early with a mediocre tentative distance and improved later by a cheaper path through a different node.

```go
// WRONG: marks a node settled at push time, refusing any later improvement
func dijkstraSettleOnPush(g [][]Edge, src, n int) []int {
    const inf = 1 << 60
    dist := make([]int, n)
    settled := make([]bool, n)
    for i := range dist {
        dist[i] = inf
    }
    dist[src] = 0
    settled[src] = true
    pq := &PQ{{src, 0}}
    for pq.Len() > 0 {
        it := heap.Pop(pq).(Item)
        u := it.node
        for _, e := range g[u] {
            if settled[e.to] {
                continue // BUG: already "final" from the moment it was first pushed
            }
            if dist[u]+e.weight < dist[e.to] {
                dist[e.to] = dist[u] + e.weight
            }
            settled[e.to] = true
            heap.Push(pq, Item{e.to, dist[e.to]})
        }
    }
    return dist
}
```

Counterexample (verified): `s -> a` (weight 1), `s -> b` (weight 5), `a -> b` (weight 1). Popping `s`, both `a` and `b` are pushed and immediately marked settled: `dist[a] = 1`, `dist[b] = 5`. Popping `a` next, the edge `a -> b` would improve `dist[b]` to `2` , but `b` is already marked settled from its first push, so the relaxation is skipped outright. Final reported `dist[b] = 5`; the true shortest distance, confirmed by the correct pop-time algorithm and by brute-force path enumeration, is `2`. **Why it fails:** a lazily-deleted heap can hold a node's *tentative* distance well before that distance is provably the smallest one reachable — proof of finality requires knowing nothing cheaper is still waiting anywhere else in the structure, and a min-heap only certifies that at the moment of extraction, never at the moment of insertion.

**What works: settle strictly on pop, and let stale, superseded heap entries fall out on their own.**

```go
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
            continue // stale entry: a cheaper path already settled u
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

**One-line proof:** because all weights are non-negative, the smallest tentative distance anywhere in the heap can only ever be matched or beaten by paths that are at least as long, so the node attached to that minimum is provably final the instant it's extracted . That guarantee says nothing about a node's distance when it first enters the heap.

**Remaining implementation details:**

- **Non-negative weights are required, not incidental.** The proof above depends on no edge ever being able to *decrease* an already-settled distance; a single negative edge can violate that after the fact, which is exactly why Dijkstra hands off to Bellman-Ford the moment weights can go negative, rather than being patched to tolerate them.
- **The `INF` sentinel has to survive one addition.** `1 << 60` plus any real edge weight still fits a 64-bit `int`; reaching for `math.MaxInt` instead and then adding a weight wraps around to a negative number and corrupts every downstream comparison . Check this rather than assuming any "big enough" constant is safe under arithmetic.
- **Node numbering.** LeetCode 743 numbers nodes `1..n`; sizing the graph and `dist` array to `n+1` and leaving index `0` unused avoids an off-by-one that would otherwise silently shift every node's distance.

**Patterns surfaced:** P6 (Attempt 1 — assuming the graph is effectively unweighted because that's the more familiar prior problem shape, a domain assumption never checked against this problem's own stated edge weights), and a new pattern for Attempt 2's finality-at-discovery mistake (see `pitfall-patterns.md` P26).

### Cheapest Flights Within K Stops ([LeetCode 787](https://leetcode.com/problems/cheapest-flights-within-k-stops/))

Same shortest-path shape, with a budget: at most `k` intermediate stops (`k + 1` flights) from `src` to `dst`.

**Attempt — run plain Dijkstra keyed only on the city, since the algorithm proved correct just above never needed anything more.** `dist[city]` worked for Network Delay Time; folding a budget in feels like solving a slightly harder version of the same problem with the same tool, since nothing about "cheapest cost to a city" sounds like it should depend on *how* you got there.

Counterexample (verified), the tutorial's own minimal case: `0 -> 1` (cost 100), `1 -> 2` (cost 100), `0 -> 2` (cost 500), source `0`, destination `2`, `k = 0` stops allowed (at most 1 flight). Plain per-city Dijkstra settles `dist[2] = min(500, 100+100) = 200` via the two-flight route through city 1 , but that route uses one stop, which `k = 0` forbids. The only legal route is the direct edge, costing `500`. `dist[2] = 200` is real-world cheaper but not a *legal* answer under the stated budget, and the collapsed single-number state for city 2 has already thrown away which route it came from, so there's no way to recover, after the fact, that the cheap route cost a stop it wasn't allowed to spend. **Why it fails:** Dijkstra's core guarantee, "the cheapest way to reach a place is the best way to reach it", assumes reaching a place more cheaply is never worse for anything that comes later. A stop budget breaks exactly that assumption: the cheaper route can be the *less* useful one once what it costs in stops is counted, and a state that only remembers "city" has nowhere to keep the count of stops spent getting there.

**What works: fold the spent budget into the state itself**, so `(city, flightsUsed)` — not `city` alone — is the node the algorithm settles distances for, exactly as `graph-3-shortest-paths.md` derives it:

```go
func findCheapestPrice(n int, flights [][]int, src, dst, k int) int {
    const INF = 1 << 30
    best := make([][]int, k+2) // rows t = 0 .. k+1 flights used
    for t := range best {
        best[t] = make([]int, n)
        for c := range best[t] {
            best[t][c] = INF
        }
        best[t][src] = 0
    }
    for t := 1; t <= k+1; t++ {
        copy(best[t], best[t-1])
        for _, f := range flights {
            u, v, w := f[0], f[1], f[2]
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

**One-line proof:** each round relaxes using only the *previous* round's row, so row `t` means exactly "cheapest cost reachable using at most `t` flights" , which respects the budget by construction, since nothing in row `t` can have secretly spent more than `t` flights to get there.

**Remaining implementation details:**

- **Row count is `k + 2`, not `k + 1`.** Rows run `0` (the source, no flights spent) through `k + 1` (the flight budget) inclusive, which is `k + 2` distinct rows. Sizing the table to `k + 1` silently drops either the zero-flight base case or the final row the answer is read from.
- **Reading from the current row instead of the previous one collapses the whole point of rounds.** If a round's relaxation reads `best[t]` (already partially updated this round) instead of `best[t-1]`, a single round can chain several edges together, and the row stops meaning "at most `t` flights" at all, and it allows exactly what the budget was supposed to forbid.
- **The state-space cost is explicit, not hidden.** Augmenting by a budget of size `k` multiplies both the table size and the runtime by `k + 1`; naming that multiplier out loud before writing the loop is what catches a `k` large enough to make this approach impractical, rather than discovering it from a timeout.

**Patterns surfaced:** P2 (reused, generalized past its original sorting context: the shape is "a simplified state erases a dimension the objective still needs," whether that simplification is sorting away an index or collapsing `(city, stopsUsed)` down to `city` alone).

---

## Beat 3 — Union-Find: An Order Erased Is a Wrong Answer; A Balance Skipped Is a Slow One

### Redundant Connection ([LeetCode 684](https://leetcode.com/problems/redundant-connection/))

A tree had one extra edge added, forming exactly one cycle. Given the edges in the order they were added, return the edge that can be removed so the result is a tree — the last such edge if several qualify. `graph-4-connectivity-mst.md` derives the accepted solution directly from the union-find invariant: stream the edges through DSU, and the first `Union` call that returns `false` (its two endpoints already share a root) is the answer, because that is exactly the edge whose addition closed the cycle.

**Attempt 1 — the graph is small and static, so build it fully and run the cycle detector Part 1/2 already taught, instead of streaming.** Nothing in the problem says the edges have to be processed one at a time; a candidate who has just spent two tutorials on "detect a cycle in a graph" reaches for that generic tool, builds the whole adjacency structure up front, and returns whichever edge the DFS's first back-edge happens to name.

```go
// WRONG: finds *a* cycle edge, not necessarily the one the problem asks for
func findRedundantDFS(edges [][]int, n int) []int {
    adj := make(map[int][]int)
    for _, e := range edges {
        u, v := e[0], e[1]
        adj[u] = append([]int{v}, adj[u]...) // prepend: newest neighbor checked first
        adj[v] = append([]int{u}, adj[v]...)
    }
    visited := make(map[int]bool)
    var found []int
    var dfs func(u, parent int) bool
    dfs = func(u, parent int) bool {
        visited[u] = true
        for _, v := range adj[u] {
            if v == parent {
                continue
            }
            if visited[v] {
                found = []int{u, v} // first back edge this traversal happens to hit
                return true
            }
            if dfs(v, u) {
                return true
            }
        }
        return false
    }
    for c := 1; c <= n; c++ {
        if !visited[c] && dfs(c, -1) {
            return found
        }
    }
    return nil
}
```

Counterexample (verified, [LeetCode's own example 2](https://leetcode.com/problems/redundant-connection/)): `edges = [[1,2],[2,3],[3,4],[1,4],[1,5]]`. The correct answer, confirmed by streaming DSU, is `[1,4]` — it's the last edge processed whose endpoints (`1` and `4`) are already connected through `1 -> 2 -> 3 -> 4`. Building the adjacency lists by prepending each new neighbor (a plausible, non-malicious choice — many candidates build adjacency lists this way without a second thought) and running one DFS from node `1` instead reports `[2,1]`: the traversal walks `1 -> 5` first (dead end), backtracks, walks `1 -> 4 -> 3 -> 2`, and hits the back edge `2 -> 1` before it ever revisits `4`. Both `[1,4]` and `[1,2]` sit on the graph's one and only cycle, so the DFS answer isn't nonsense — it just isn't the edge LeetCode's grader wants, and swapping the adjacency-list append for a prepend (or changing which node the outer loop starts from) silently changes *which* cycle edge comes back, with nothing about the code signaling that the choice was ever load-bearing. **Why it fails:** "does removing this edge make the graph a tree" is true of any edge on the cycle, so a generic cycle detector is answering a strictly weaker question than the one asked. The problem's actual rule — *the last edge, in input order, whose endpoints were already connected when it arrived* — depends on the sequence the edges were streamed in, and building the full graph before scanning throws that sequence away before the traversal ever starts. Streaming through DSU never has this ambiguity: it only ever has one candidate answer, because it stops at the first (and, per the problem's own guarantee of exactly one redundant edge, only) `Union` that fails.

**What works: never materialize the whole graph — union the endpoints one edge at a time and return the first union that fails**, using the `DSU` (union by size, path compression) from `graph-4-connectivity-mst.md`:

```go
func findRedundantConnection(edges [][]int) []int {
    dsu := NewDSU(len(edges) + 1) // nodes are 1..n
    for _, e := range edges {
        if !dsu.Union(e[0], e[1]) {
            return e // endpoints already connected => this edge made the cycle
        }
    }
    return nil
}
```

**One-line proof:** a `Union(a, b)` call fails exactly when `a` and `b` are already in the same set, which is exactly "a path between them already exists using only earlier edges" — so the first failing call is, by construction, the earliest point in the stream where an edge is redundant, and the problem's constraint (exactly one extra edge) guarantees that point is unique.

**Attempt 2 — the union-find idea is right; skip union-by-size because it reads as a pure performance knob, not something the answer depends on.** Having gotten the streaming idea right, a candidate writes `Find` with path compression (it's the same one-liner as every earlier DSU) but wires `Union` to always attach `find(a)` under `find(b)`, in whatever order the edge lists them, on the reasoning that "the *set of Union calls* is fixed by the input either way, so which tree ends up on top can't change whether two nodes end up in the same set."

```go
// Still correct on every input — but no longer balanced.
func (d *DSU) Union(a, b int) bool {
    ra, rb := d.Find(a), d.Find(b)
    if ra == rb {
        return false
    }
    d.parent[ra] = rb // always attach a's root under b's root, no size check
    return true
}
```

That reasoning about correctness is actually right — this DSU answers every Redundant Connection input identically to the size-balanced version, verified above and independently confirmed here. What it silently gives up is the *shape* of the trees it builds. Measured (not just claimed), on the adversarial star-shaped input `edges = (1,2),(1,3),(1,4),...,(1,n), (2,3)` — every node hangs directly off node `1` until the closing edge, so every one of the `n-2` star-building unions has to re-walk `Find(1)` through a chain that gets one node longer each time:

```text
n =  100   unbalanced Find hops:    4,946     size-balanced Find hops:  2
n =  200   unbalanced Find hops:   19,896     size-balanced Find hops:  2
n =  400   unbalanced Find hops:   79,796     size-balanced Find hops:  2
n =  800   unbalanced Find hops:  319,596     size-balanced Find hops:  2
n = 1600   unbalanced Find hops: 1,279,196    size-balanced Find hops:  2
n = 3200   unbalanced Find hops: 5,118,396    size-balanced Find hops:  2
```

Both versions return the identical answer, `[2, 3]`, at every size. The hop count for the unbalanced version roughly quadruples every time `n` doubles — quadratic, not the near-linear `O(n · α(n))` the tutorial promises — because path compression alone still has to pay for a chain that keeps regrowing to length `n` before each compression, while the size-balanced version never lets a chain form in the first place (attaching the always-smaller singleton under the always-larger star keeps every node at depth 1). **Why the "it can't affect correctness" reasoning is true but incomplete:** which two nodes end up in the same set is indeed independent of which root ends up on top. What depends on it is how many parent pointers a future `Find` has to cross to discover that fact, and nothing about "the same edges get unioned either way" bounds that number — only choosing the attachment direction by size (or rank) does.

**Remaining implementation details:**

- **The problem's own guarantee makes "first failing union" safe.** LeetCode 684 guarantees exactly one redundant edge exists, so returning immediately on the first failed `Union` is correct; a variant without that guarantee (multiple independent extra edges) would need to keep streaming and collect every failing union, not stop at the first.
- **Sizing the DSU to `len(edges) + 1`, not `len(edges)`, is the same off-by-one Network Delay Time's node-numbering detail already flagged (Beat 2)**: LeetCode 684 numbers nodes `1..n` where `n = len(edges)`, so a DSU sized to `n` alone leaves node `n` itself out of range.
- **A self-loop edge (`e[0] == e[1]`) needs no special case.** `Find(a) == Find(a)` trivially, so `Union` reports it redundant immediately, the same way it reports any other already-connected pair — verified by tracing the comparison directly, not by adding a guard for it.

**Patterns surfaced:** P2 (extended again: the eroded dimension this time is not an index or a search-state coordinate but the *input order itself* — materializing the graph before scanning throws away "which edge arrived when," the exact thing this problem's answer is defined in terms of), and a new pattern for Attempt 2's skipped-balance-rule (see `pitfall-patterns.md` P51).

---

## Beat 4 — The Cheapest Edges Aren't a Spanning Tree Until Something Rules Out Cycles

### Min Cost to Connect All Points ([LeetCode 1584](https://leetcode.com/problems/min-cost-to-connect-all-points/))

Points on a plane; the cost to connect two points is their Manhattan distance. Return the minimum total cost to connect all of them — the MST of the complete graph on every pair. `graph-4-connectivity-mst.md` builds all `O(n²)` candidate edges and runs Kruskal.

**Attempt 1 — sort every candidate edge by cost, take the `n-1` cheapest, done.** Kruskal is "sort edges, take the cheap ones, stop once you have `n-1`," and a spanning tree needs exactly `n-1` edges, so it's tempting to read "cheapest total for `n-1` connections" as "the `n-1` globally cheapest edges" and skip the cycle check that's the rest of Kruskal's actual work.

```go
// WRONG: never checks whether an edge still joins two separate components
func minCostConnectPointsNaive(points [][]int) int {
    n := len(points)
    var edges [][3]int
    for i := 0; i < n; i++ {
        for j := i + 1; j < n; j++ {
            w := abs(points[i][0]-points[j][0]) + abs(points[i][1]-points[j][1])
            edges = append(edges, [3]int{i, j, w})
        }
    }
    sort.Slice(edges, func(a, b int) bool { return edges[a][2] < edges[b][2] })
    total := 0
    for _, e := range edges[:n-1] { // just the n-1 cheapest, no cycle check at all
        total += e[2]
    }
    return total
}
```

Counterexample (verified): `A=(0,0), B=(1,0), C=(0,1), D=(100,100)`. Manhattan distances: `AB=1, AC=1, BC=2, BD=199, CD=199, AD=200`. Sorted ascending, the `n-1=3` globally cheapest edges are `AB=1, AC=1, BC=2`, total `4`. But those three edges are the whole triangle on `{A,B,C}` — a cycle, not a tree — and `D` is touched by none of them, so the result doesn't correspond to any way of actually connecting all four points; `D` is left completely disconnected while the naive version reports `4` as if it were a real answer. **Why it fails:** "cheapest `n-1` edges" only equals "a spanning tree" if none of those cheap edges lands inside a component that's already fully connected to itself, and nothing about ranking edges by cost alone checks that. Real Kruskal processes the identical sorted list but skips `BC=2` (by the time it's reached, `B` and `C` are already joined through `A`), reaching `BD=199` next and producing the true minimum, `1+1+199=201`.

**What works:** the cycle-aware Kruskal from `graph-4-connectivity-mst.md`, unchanged — sort the same `O(n²)` edges, but let `dsu.Union` gate which ones actually count:

```go
func minCostConnectPoints(points [][]int) int {
    n := len(points)
    var edges [][3]int
    for i := 0; i < n; i++ {
        for j := i + 1; j < n; j++ {
            w := abs(points[i][0]-points[j][0]) + abs(points[i][1]-points[j][1])
            edges = append(edges, [3]int{i, j, w})
        }
    }
    sort.Slice(edges, func(a, b int) bool { return edges[a][2] < edges[b][2] })

    dsu := NewDSU(n)
    total, used := 0, 0
    for _, e := range edges {
        if dsu.Union(e[0], e[1]) { // false => both endpoints already in one component
            total += e[2]
            if used++; used == n-1 {
                break
            }
        }
    }
    return total
}
```

The cut property is what licenses this: at the moment `BC` is considered, `B` and `C` are both already reachable from `A`, so `BC` crosses no cut at all between two still-separate pieces — it would be spent entirely on a component that doesn't need it, while `D` stays outside. Skipping it and continuing down the sorted list is exactly what lets the cheapest edge that actually crosses a real cut (`BD`) get its turn.

**Remaining implementation details:**

- **A spanning tree is guaranteed here, and the code leans on that.** `minCostConnectPoints` returns only `total`, with no feasibility flag — unlike the general-purpose `kruskal(n, edges)` a section earlier in `graph-4-connectivity-mst.md`, which returns `(total, used == n-1)`. That's safe specifically because every pair of points gets an edge by construction, so the graph is complete and a spanning tree always exists. Reusing the same bare `total`-only return on a graph built from an arbitrary, possibly-sparse edge list would silently report a cost that never actually spans every node, with nothing signaling that it fell short.
- **The `used == n-1` early break is a performance nicety, not a correctness requirement.** Without it, the loop just keeps scanning; every remaining sorted edge finds its endpoints already unified and gets skipped by `Union` returning `false`, so `total` ends up identical either way, just after `O(n²)` extra wasted `Find` calls once the tree is already complete.

**Patterns surfaced:** P1 (in the same family as sorting intervals by an intrinsic field: "globally cheap" is a property of the edge alone, not of whether it still crosses an unconnected split, which is exactly what the cut property needs), P17 (an aggregate check — "sum the `n-1` smallest costs" — is a necessary-looking shortcut that skips verifying the actual structural constraint, the same shape as summarizing capacity/day feasibility with one number instead of simulating it).

---

## Beat 5 — Bridges and Articulation Points Share a Formula, Not a Boundary

### Critical Connections in a Network ([LeetCode 1192](https://leetcode.com/problems/critical-connections-in-a-network/))

`n` servers, connected by `connections`, guaranteed to form one connected network with no repeated connections. Return every connection whose removal disconnects some server from some other server — exactly the graph's bridges. `graph-4-connectivity-mst.md` derives this from a single DFS carrying two clocks, `disc` and `low`: edge `u–v` (`v` a child of `u`) is a bridge iff `low[v] > disc[u]`.

**Attempt 1 — reuse the low-link scan, but with `low[v] >= disc[u]` instead of `low[v] > disc[u]`.** Both bridges and articulation points come from the same `disc`/`low` DFS, one section apart in the same tutorial, and the only stated difference between them is which comparison operator to use. A candidate who read the articulation-point section moments earlier, or who half-remembers "the cutoff test," reaches for `>=` — it's the same shape of comparison against the same two variables, and "at least as far up" even reads as the stricter, safer-sounding condition.

Counterexample (verified by hand-trace): `connections = [[0,1],[1,2],[2,0]]`, a 3-node cycle. There are no critical connections here — remove any one edge and the other two still connect all three servers through the remaining path. Tracing the DFS from node `0` (adjacency built as `g[0]=[1,2], g[1]=[0,2], g[2]=[1,0]`, in the order the edges were given): `disc[0]=0, disc[1]=1, disc[2]=2`. At node `2`, neighbor `0` is already visited and isn't `2`'s parent (`1`), so it's a back edge: `low[2] = min(2, disc[0]=0) = 0`. Back at node `1`, `low[1] = min(1, low[2]=0) = 0`; the test for edge `(1,2)` is `low[2] > disc[1]`, i.e. `0 > 1`, false either way, correctly not flagged. Back at node `0`, `low[0] = min(0, low[1]=0) = 0`; the test for edge `(0,1)` is `low[1] >= disc[0]`, i.e. `0 >= 0`, **true** — the buggy `>=` version reports `(0,1)` as a critical connection. It isn't one: removing it leaves `0` reachable from `1` via `2`. The correct `low[1] > disc[0]` test (`0 > 0`, false) agrees with reality. **Why it fails:** `low[v] > disc[u]` asks "can `v`'s subtree reach anywhere at or above `u`," which for a *bridge* has to mean strictly above `u` — reaching `u` itself through a different edge is exactly the alternate path that makes the tree edge non-critical. The *articulation-point* test uses `>=` for a different reason: a cut vertex only needs `v`'s subtree to be unable to bypass `u` through some other neighbor of `u`, and reaching `u` itself doesn't help `v`'s subtree escape without going through `u`. Edge-removal and vertex-removal are different enough questions that the boundary between their tests isn't interchangeable, even though both are one comparison against the same two variables.

**What works:** the tutorial's `bridges()` function, `low[v] > disc[u]`, unchanged:

```go
if disc[v] == -1 {
    dfs(v, u)
    low[u] = min(low[u], low[v])
    if low[v] > disc[u] {
        res = append(res, []int{u, v})
    }
} else {
    low[u] = min(low[u], disc[v])
}
```

**Remaining implementation details:**

- **The specific solution assumes the network is connected, and skips the loop that would handle it if it weren't.** `graph-4-connectivity-mst.md`'s general-purpose `bridges(n, g)` function loops `for s := 0; s < n; s++ { if disc[s] == -1 { dfs(s, -1) } }` to cover every component. `criticalConnections` instead calls `dfs(0, -1)` once. That's fine only because the problem guarantees one connected network; reusing this exact function on an input that might be split into several components would silently miss every bridge in whatever component doesn't happen to contain node `0`, with no error to flag it — the DFS would simply never visit those nodes.
- **The "no repeated connections" guarantee is load-bearing, not incidental.** The `v == parent` skip assumes there's at most one edge between a node and its parent; if the same pair could appear twice, the second copy would also compare `v == parent` and get skipped as if it were the tree edge, instead of being recognized as a second, alternate path that makes the tree edge non-critical. The code has no way to tell "the edge back to my parent" from "a different edge that happens to also lead to my parent" without tracking edge identity, not just node identity — and the problem's stated constraint is exactly what makes that distinction unnecessary here.

**Patterns surfaced:** P5 (a boundary copied from a neighboring section of the same tutorial, not re-derived from what this specific question — edge removal vs. vertex removal — actually needs), P6 (two separate domain guarantees, connectivity and no-repeated-edges, that the code leans on without checking, one of them demonstrated by contrast with a sibling function in the same source file that does handle the general case).

---

## Cross-Beat Observation: The One-Line Diff Is Where the Damage Happens

Every wrong turn in this note is a small, plausible edit to code that already worked on a neighboring problem: drop the parent check, skip one reset line, skip one count check, change `+e.weight` back to `+1`, mark settled one step too early, key a `dist` map by one fewer field than the problem needs, materialize a graph before scanning it, skip a balance rule that "only" affects performance, sum the cheapest edges instead of gating them by a cycle check, swap `>` for `>=` between two sections of the same low-link technique. None of them causes a compile error or an obviously broken structure. Each produces code that runs, terminates, and returns a plausible-looking answer — Beat 3's second attempt returns the *correct* answer every time and still needs catching, because "the output is right" and "the algorithm still delivers what the tutorial promised" are different claims. The techniques are reused correctly (a DFS is still a DFS, a min-heap is still a min-heap, a DSU is still a DSU), so matching the technique feels like enough, until the problem's invariant, or its complexity bound, needs one more line than the last problem did.

**Patterns surfaced:** ties together P1, P2, P3, P5, P6, P17, P24, P25, P26, P51 as instances of the same higher-level habit — treat every "this is basically the same as the last problem" moment as a claim to verify, not a shortcut to take.
