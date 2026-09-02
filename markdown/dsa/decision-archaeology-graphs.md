# Decision Archaeology: Graphs

Companion to `graph-1-traversal.md`, `graph-2-ordering-and-cycles.md`, and `graph-3-shortest-paths.md`. Those notes teach the accepted move for each variation — three-color DFS, Kahn's BFS, Dijkstra's frontier. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable extension of something that already worked, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-two-pointers.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which graph technique from Parts 1–3 it uses.
2. Play the candidate — write the version that looks like the most natural carry-over from a technique that already worked on a neighboring problem, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

Graphs are an especially good source of this failure mode, because so many variations really are one-line diffs of each other — undirected cycle detection to directed, BFS to Dijkstra, DFS topo to Kahn's. The one-line diff is exactly where a candidate's hand goes on autopilot.

---

## Beat 1 — A Directed Graph Needs a Third Color, Not a Parent

### Course Schedule ([LeetCode 207](https://leetcode.com/problems/course-schedule/))

`numCourses` courses, prerequisite pairs `[a, b]` meaning `b` must be taken before `a`. Return whether every course can be finished — equivalently, whether the prerequisite graph is acyclic.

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

Counterexample (verified): the diamond `a -> b`, `b -> c`, `a -> c` — a valid DAG, no cycle. DFS from `a` marks `a` seen, descends to `b`, marks `b` seen, descends to `c`, marks `c` seen, `c` has no outgoing edges, returns. Back at `b`, no more edges, returns. Back at `a`, the *second* edge `a -> c` is scanned: `c` is already `seen`, so the naive rule reports a cycle. There is none — brute-force enumeration of both possible course orders (`a,b,c` and `a,c,b` — actually just `a` before both `b` and `c`, `b` before `c`) confirms `numCourses=3` is fully finishable. **Why the instinct is wrong:** in an undirected graph, the only way to re-see a non-parent neighbor is by closing an actual loop, because every edge is symmetric. A directed edge into an already-visited node can just as easily be a **forward edge into a node whose subtree already finished** — `a -> c` here — which proves nothing about a cycle at all. Dropping the parent check without asking what replaces it silently converts "seen" from "closed a loop" into "reachable a second time by any path," which is true of most DAGs with any branching.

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

Counterexample (verified), same diamond `a -> b`, `b -> c`, `a -> c`: DFS from `a` paints `a` GRAY, descends to `b` (GRAY), descends to `c` (GRAY), `c` finishes with no reset so it stays GRAY, `b` finishes with no reset so it stays GRAY, back at `a`, the second edge `a -> c` finds `c` still colored GRAY — reported as a back edge into an active ancestor, hence a cycle. Same wrong verdict as Attempt 1, on the same input, but for a **genuinely different reason**: Attempt 1 never modeled "on the path" vs. "finished" at all; Attempt 2 modeled it correctly and then never let a node leave the "on the path" state. Telling the two apart matters because the fix is different — Attempt 1 needs a state added, Attempt 2 needs an existing state's lifecycle completed.

**What survives: three colors, with the exit transition to BLACK as a required, not optional, third line.**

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

- **Self-loops resolve for free.** A node `u` with an edge `u -> u`: the edge is scanned while `u` is still GRAY (you're inside its own call), so it's caught immediately — no special case needed, verified by tracing the loop body directly.
- **Disconnected components need the outer loop.** A prerequisite graph doesn't have to be one connected component; the `for c := 0; c < numCourses; c++` sweep, started only from WHITE nodes, is what guarantees every component gets its own DFS root — dropping it silently skips checking any course that happens not to be reachable from course 0.
- **The same three colors answer two different questions.** `canFinish` (feasibility) and `findOrder`/Course Schedule II (an actual order, via Kahn's below) both reduce to "is this a DAG" — the color scheme doesn't change; only what you do with post-order finish time (build the order) versus a plain GRAY hit (bail out) changes.

**Patterns surfaced:** P5 (Attempt 1 — an entire safety condition, "re-sighting means cycle," carried over from a structurally different problem — undirected, where it's true — without re-deriving it for a setting where edges no longer imply their own reverse), and a new pattern for Attempt 2's half-applied state machine (see `pitfall-patterns.md` P24).

### Course Schedule II via Kahn's Algorithm ([LeetCode 210](https://leetcode.com/problems/course-schedule-ii/))

Same input; return a valid course order, or an empty slice if none exists.

**Attempt — implement the in-degree relaxation correctly, but trust the loop's own termination as proof of success.** Kahn's algorithm is a queue of in-degree-zero nodes, decrementing neighbors' in-degrees as each node is output. Every piece of that loop can be implemented correctly and it will still *run to completion* — the `while queue` loop always drains, whether or not the graph has a cycle — so a candidate who has only ever seen loops that hang or crash on bad input can reasonably assume "it finished, so it worked."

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

Counterexample (verified): `numCourses = 3`, edges `0 -> 1`, `1 -> 2`, `2 -> 1` (courses 1 and 2 prerequisite each other; course 0 is fine on its own). In-degrees start at `[0, 2, 1]`. Only course 0 ever reaches in-degree 0; it's output, and decrementing its neighbor (`1`) brings `indeg[1]` to `1`, not `0` — the queue is now empty. The loop exits normally, no error, no panic. `order = [0]`, length 1, silently returned as if it were a complete, valid schedule for 3 courses — when courses 1 and 2 can never be scheduled at all. **Why it's tempting and wrong:** courses 1 and 2 don't cause the queue to hang or misbehave — they simply never become eligible, so the loop has nothing left to process and stops the same way it would on legitimate success. Nothing about *how* the loop ends distinguishes "processed everyone" from "gave up early because the rest are stuck in a cycle."

**What survives: check the output count against the known total before trusting it.**

```go
func findOrder(numCourses int, prerequisites [][]int) []int {
    // ...identical setup and loop as above...
    if len(order) != numCourses {
        return []int{} // cycle: some courses never reached in-degree 0
    }
    return order
}
```

**One-line proof:** a course is only ever enqueued once every one of its prerequisites has already been output, so if a cycle holds a group of courses in mutual dependency, none of them can ever reach in-degree zero — the count of nodes actually output is therefore an exact, free-standing certificate of "no cycle blocked anything," independent of how the loop happened to terminate.

**Remaining implementation details:**

- **This is the same check the tutorial's own accepted code already contains** (`graph-2-ordering-and-cycles.md`) — the point of dissecting it here isn't that the accepted solution is wrong, it's that the one-line guard is easy to treat as defensive boilerplate and skip, precisely because skipping it doesn't produce a crash to notice.
- **The failure signature transfers beyond graphs.** Any "keep going until the frontier is empty" loop — flood fill, multi-source BFS layer counts — has the same shape: the loop's own emptiness is necessary evidence of nothing left *reachable*, not sufficient evidence that everything *expected* was reached. The two coincide only when you also know nothing was supposed to be stuck.

**Patterns surfaced:** a new pattern for mistaking a loop's own termination for task completion (see `pitfall-patterns.md` P25).

---

## Beat 2 — Dijkstra: Finality Belongs to Extraction, Not Discovery

### Network Delay Time ([LeetCode 743](https://leetcode.com/problems/network-delay-time/))

`n` nodes, directed weighted edges `[u, v, w]`, source `k`. Return the time for a signal to reach every node, or `-1` if some node is unreachable — the maximum over all shortest distances from `k`.

**Attempt 1 — reach for Part 1's unit-weight BFS, since "shortest path" is the phrase that trained that reflex.** Part 1 taught that plain BFS gives shortest paths — for free, no heap required — and that lesson is correct exactly once: when every edge costs the same. A candidate moving fast past the fact that this problem hands you a weight `w` per edge can carry the BFS shape over unchanged, counting hops instead of summing weights.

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

Counterexample (verified): 3 nodes, edges `0 -> 1` (weight 10), `0 -> 2` (weight 1), `2 -> 1` (weight 1). True shortest distance to node 1 is `2` (via `0 -> 2 -> 1`, cost `1 + 1`), cheaper than the direct edge's cost of `10`. Hop-count BFS visits node 1 directly from node 0 on its first expansion, records `dist[1] = 1` (one hop), and — because BFS marks a node done the instant it's first reached — never revisits it once it later discovers the two-hop route through node 2. The reported `1` isn't even a real cost of any edge in the graph; it's a hop tally that happens to look like a plausible small number. **Why it fails:** BFS's correctness for unweighted graphs depends entirely on every edge costing the same, so the first time you reach a node really is via the fewest possible edges, which coincides with least cost only when cost and edge-count are the same quantity. The moment weights differ, "fewest edges" and "least total weight" can point at completely different paths.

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

Counterexample (verified): `s -> a` (weight 1), `s -> b` (weight 5), `a -> b` (weight 1). Popping `s`, both `a` and `b` are pushed and immediately marked settled: `dist[a] = 1`, `dist[b] = 5`. Popping `a` next, the edge `a -> b` would improve `dist[b]` to `2` — but `b` is already marked settled from its first push, so the relaxation is skipped outright. Final reported `dist[b] = 5`; the true shortest distance, confirmed by the correct pop-time algorithm and by brute-force path enumeration, is `2`. **Why it fails:** a lazily-deleted heap can hold a node's *tentative* distance well before that distance is provably the smallest one reachable — proof of finality requires knowing nothing cheaper is still waiting anywhere else in the structure, and a min-heap only certifies that at the moment of extraction, never at the moment of insertion.

**What survives: settle strictly on pop, and let stale, superseded heap entries fall out on their own.**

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

**One-line proof:** because all weights are non-negative, the smallest tentative distance anywhere in the heap can only ever be matched or beaten by paths that are at least as long, so the node attached to that minimum is provably final the instant it's extracted — a guarantee that says nothing at all about a node's distance the moment it merely enters the heap.

**Remaining implementation details:**

- **Non-negative weights are load-bearing, not incidental.** The proof above depends on no edge ever being able to *decrease* an already-settled distance; a single negative edge can violate that after the fact, which is exactly why Dijkstra hands off to Bellman-Ford the moment weights can go negative, rather than being patched to tolerate them.
- **The `INF` sentinel has to survive one addition.** `1 << 60` plus any real edge weight still fits a 64-bit `int`; reaching for `math.MaxInt` instead and then adding a weight wraps around to a negative number and corrupts every downstream comparison — worth checking explicitly rather than assuming any "big enough" constant is safe under arithmetic.
- **Node numbering.** LeetCode 743 numbers nodes `1..n`; sizing the graph and `dist` array to `n+1` and leaving index `0` unused avoids an off-by-one that would otherwise silently shift every node's distance.

**Patterns surfaced:** P6 (Attempt 1 — assuming the graph is effectively unweighted because that's the more familiar prior problem shape, a domain assumption never checked against this problem's own stated edge weights), and a new pattern for Attempt 2's finality-at-discovery mistake (see `pitfall-patterns.md` P26).

### Cheapest Flights Within K Stops ([LeetCode 787](https://leetcode.com/problems/cheapest-flights-within-k-stops/))

Same shortest-path shape, with a budget: at most `k` intermediate stops (`k + 1` flights) from `src` to `dst`.

**Attempt — run plain Dijkstra keyed only on the city, since the algorithm proved correct just above never needed anything more.** `dist[city]` worked for Network Delay Time; folding a budget in feels like solving a slightly harder version of the same problem with the same tool, since nothing about "cheapest cost to a city" sounds like it should depend on *how* you got there.

Counterexample (verified), the tutorial's own minimal case: `0 -> 1` (cost 100), `1 -> 2` (cost 100), `0 -> 2` (cost 500), source `0`, destination `2`, `k = 0` stops allowed (at most 1 flight). Plain per-city Dijkstra settles `dist[2] = min(500, 100+100) = 200` via the two-flight route through city 1 — but that route uses one stop, which `k = 0` forbids outright. The only legal route is the direct edge, costing `500`. `dist[2] = 200` is real-world cheaper but not a *legal* answer under the stated budget, and the collapsed single-number state for city 2 has already thrown away which route it came from, so there's no way to recover, after the fact, that the cheap route cost a stop it wasn't allowed to spend. **Why it fails:** Dijkstra's core guarantee — "the cheapest way to reach a place is the best way to reach it" — silently assumes reaching a place more cheaply is never worse for anything that comes later. A stop budget breaks exactly that assumption: the cheaper route can be the *less* useful one once what it costs in stops is counted, and a state that only remembers "city" has nowhere to keep the count of stops spent getting there.

**What survives: fold the spent budget into the state itself**, so `(city, flightsUsed)` — not `city` alone — is the node the algorithm settles distances for, exactly as `graph-3-shortest-paths.md` derives it:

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

**One-line proof:** each round relaxes using only the *previous* round's row, so row `t` means exactly "cheapest cost reachable using at most `t` flights" — a budget-respecting quantity by construction, since nothing in row `t` can have secretly spent more than `t` flights to get there.

**Remaining implementation details:**

- **Row count is `k + 2`, not `k + 1`.** Rows run `0` (the source, no flights spent) through `k + 1` (the flight budget) inclusive — that's `k + 2` distinct rows. Sizing the table to `k + 1` silently drops either the zero-flight base case or the final row the answer is read from.
- **Reading from the current row instead of the previous one collapses the whole point of rounds.** If a round's relaxation reads `best[t]` (already partially updated this round) instead of `best[t-1]`, a single round can chain several edges together, and the row stops meaning "at most `t` flights" at all — it silently permits the exact thing the budget was supposed to forbid.
- **The state-space cost is explicit, not hidden.** Augmenting by a budget of size `k` multiplies both the table size and the runtime by `k + 1`; naming that multiplier out loud before writing the loop is what catches a `k` large enough to make this approach impractical, rather than discovering it from a timeout.

**Patterns surfaced:** P2 (reused, generalized past its original sorting context — the shape is "a simplified state erases a dimension the objective still needs," whether that simplification is sorting away an index or collapsing `(city, stopsUsed)` down to `city` alone).

---

## Cross-Beat Observation: The One-Line Diff Is Where the Damage Happens

Every wrong turn in this note is a small, plausible edit to code that already worked on a neighboring problem: drop the parent check, skip one reset line, skip one count check, change `+e.weight` back to `+1`, mark settled one step too early, key a `dist` map by one fewer field than the problem actually needs. None of these are typos in the sense of producing a compile error or an obviously malformed structure — each one produces code that runs, terminates, and returns a number in the right ballpark. That's what makes graph problems a dense source of new pitfall-catalog entries: the *techniques* are reused correctly (a DFS is still a DFS, a min-heap is still a min-heap), so pattern-matching the technique feels like it should be enough, right up until the specific problem's own invariant needed one more line than the last problem did.

**Patterns surfaced:** ties together P2, P3, P5, P6, P24, P25, P26 as instances of the same higher-level habit — treat every "this is basically the same as the last problem" moment as a claim to verify, not a shortcut to take.
