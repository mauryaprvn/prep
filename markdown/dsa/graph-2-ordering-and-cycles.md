# Graphs, Part 2: Ordering and Cycles

Audience: Senior and staff interviews
Language: Go 1.22
Prerequisite: [Part 1 — Traversal](graph-1-traversal.md). This part keeps DFS exactly as written there and only changes *when* you read the node's state.

```text
definition -> invariant -> variation -> problem family -> code
```

## The idea: DFS has two clocks

Part 1 ended on this: a DFS visits each node at two distinct moments.

```text
pre-order  (push):  "I am entering u for the first time"
post-order (pop):   "u and its whole subtree are finished"
```

Every algorithm in this part is "watch one of those two moments and record something." Cycle detection watches what is *currently on the stack*. Topological sort watches the *order nodes finish*. Bipartite checking watches a *color assigned on entry*. The traversal is unchanged; only the bookkeeping moves.

To watch these moments precisely, upgrade `seen []bool` (two states) into three states. This is the single most useful refinement in the whole part.

```text
WHITE (0): unseen
GRAY  (1): on the current DFS path  (entered, not yet finished)
BLACK (2): finished                 (left, subtree fully explored)
```

![Three-color DFS: white unseen, gray on the active path, black finished](assets/graph/directed-cycle-colors.svg)

A node is GRAY for exactly the span between its pre-order and post-order moments. That window is the active recursion path, and it is what makes directed cycle detection a one-line check.

## Variation: undirected cycle detection (DFS with a parent)

**What we tweak:** while expanding `u`, an edge back to an already-seen neighbor means a cycle — *unless* that neighbor is the parent you just came from.

In an undirected graph every edge `u–v` is stored both ways, so when you stand at `v` you will always see `u` again. That re-sighting of the immediate parent is not a cycle; it is the same edge viewed from the other end. Any *other* back-sighting is a real cycle.

```go
func hasCycleUndirected(g [][]int) bool {
    n := len(g)
    seen := make([]bool, n)

    var dfs func(u, parent int) bool
    dfs = func(u, parent int) bool {
        seen[u] = true
        for _, v := range g[u] {
            if !seen[v] {
                if dfs(v, u) {
                    return true
                }
            } else if v != parent {
                return true // seen, and not the edge we arrived on => cycle
            }
        }
        return false
    }

    for s := 0; s < n; s++ { // cover every component (Part 1 pattern)
        if !seen[s] && dfs(s, -1) {
            return true
        }
    }
    return false
}
```

The diff from a plain component-covering DFS is two things: thread the parent through, and add the `else if v != parent` branch.

```diff
- dfs = func(u int) {
+ dfs = func(u, parent int) bool {
      seen[u] = true
      for _, v := range g[u] {
          if !seen[v] {
-             dfs(v)
+             if dfs(v, u) { return true }
+         } else if v != parent {
+             return true
          }
      }
+     return false
  }
```

- [Graph Valid Tree (LC 261)](https://leetcode.com/problems/graph-valid-tree/) — a tree is connected and acyclic with exactly `n-1` edges.

## Variation: directed cycle detection (the GRAY window)

**What we tweak:** the parent trick does not work on directed graphs, because a re-sighting could be a valid cross edge, not a cycle. Instead, a cycle exists iff DFS finds an edge into a node that is **currently GRAY** — still on the active recursion path.

Here is exactly where the undirected rule breaks. Recall the Part-1/undirected test: "I re-saw a node that is not my parent, so it's a cycle." Run that on this directed graph:

```text
edges:  a -> b,  b -> c,  a -> c     (a diamond / DAG, no cycle)

DFS from a:
  enter a            a is on the path
  enter b            b is on the path
  enter c, leave c   c finishes (BLACK)
  leave b            b finishes (BLACK)
  back at a, scan a -> c   <-- c was already visited
```

The edge `a -> c` re-sights an already-visited node `c`, and `c` is not `a`'s parent. The undirected rule shouts "cycle!" — but there is none. `a -> c` is a **forward edge** into a node whose work is already *done*. The graph is a perfectly valid DAG.

![Forward edge into a BLACK node is not a cycle; only a back edge into a GRAY node is](assets/graph/directed-cycle-vs-forward.svg)

The fix is to look at *which* state the re-sighted node is in, not merely whether it was seen:

```text
edge u -> v, and v is GRAY  => v is an ancestor of u on the current path => cycle
edge u -> v, and v is BLACK => v finished long ago, no cycle through it
```

Apply it to the diamond: `a -> c` finds `c` BLACK, so it is ignored — correct. Now change the graph to `a -> b -> c -> a`: when DFS reaches `c` and scans `c -> a`, node `a` is still GRAY (you are literally inside `a`'s call, deep on the path `a → b → c`). GRAY target, so it is a back edge into an ancestor — a real cycle. Same re-sighting mechanic, opposite verdict, decided purely by color.

Why doesn't this ambiguity exist undirected? Because an undirected edge has no direction: the only way to re-see a non-parent neighbor is along an edge that closes a loop. Direction is what creates "finished but reachable again" nodes, and that is precisely the case BLACK distinguishes from GRAY.

This is why three colors exist. A two-state `seen` cannot tell "on my path right now" from "done in some earlier branch."

```go
func hasCycleDirected(g [][]int) bool {
    const (
        white = 0
        gray  = 1
        black = 2
    )
    n := len(g)
    color := make([]int, n)

    var dfs func(u int) bool
    dfs = func(u int) bool {
        color[u] = gray // enter the path
        for _, v := range g[u] {
            if color[v] == gray {
                return true // back edge into the active path
            }
            if color[v] == white && dfs(v) {
                return true
            }
        }
        color[u] = black // leave the path, fully explored
        return false
    }

    for s := 0; s < n; s++ {
        if color[s] == white && dfs(s) {
            return true
        }
    }
    return false
}
```

- [Course Schedule (LC 207)](https://leetcode.com/problems/course-schedule/) — "can you finish all courses" is exactly "is the prerequisite graph acyclic."

## The full edge taxonomy: every edge is one of four kinds

The diamond example just showed two kinds of non-tree edge (back and forward). It is worth stepping back and naming **all** of them, because nearly every Part 2 and Part 4 algorithm is really "react to one specific edge type." A single DFS over a directed graph labels every edge the instant it first examines `u -> v`, using only `v`'s color plus one timestamp:

```text
edge u -> v at the moment DFS scans it:
  v is WHITE                     -> tree edge      (v becomes a fresh child of u)
  v is GRAY                      -> back edge      (v is an ancestor on the path -> cycle)
  v is BLACK and disc[u] < disc[v] -> forward edge (v is a finished descendant of u)
  v is BLACK and disc[u] > disc[v] -> cross edge   (v finished in an earlier subtree)
```

To separate forward from cross you need each node's **discovery time** `disc[u]` (and finish time `fin[u]`) — the timestamps that bracket its GRAY window. The single guarantee that makes the four cases exhaustive is the **parenthesis theorem**: for any two nodes, their `[disc, fin]` intervals are either fully nested or fully disjoint, never partially overlapping. Nesting means ancestor/descendant; disjoint means different subtrees.

![A DFS labels each edge tree, back, forward, or cross; intervals are nested or disjoint](assets/graph/edge-taxonomy.svg)

The classifier is the cycle-detection DFS with a discovery timer and a four-way branch:

```go
func classifyEdges(g [][]int) (tree, back, forward, cross int) {
    const (white, gray, black = 0, 1, 2)
    n := len(g)
    color := make([]int, n)
    disc := make([]int, n)
    timer := 0

    var dfs func(u int)
    dfs = func(u int) {
        color[u] = gray
        disc[u] = timer
        timer++
        for _, v := range g[u] {
            switch {
            case color[v] == white:
                tree++
                dfs(v)
            case color[v] == gray:
                back++ // ancestor still on the path -> cycle
            case disc[u] < disc[v]:
                forward++ // v is a finished descendant
            default:
                cross++ // v finished in an earlier, disjoint subtree
            }
        }
        color[u] = black
    }

    for s := 0; s < n; s++ {
        if color[s] == white {
            dfs(s)
        }
    }
    return
}
```

### What each edge type means, and the problems it creates

| Edge type | What it proves | Problem family | How it is used |
| --- | --- | --- | --- |
| **Tree** | the DFS forest itself: parent, depth, subtree | components, DFS order, tree DP | the backbone every other edge is measured against |
| **Back** | a cycle (the target is an ancestor still on the path) | cycle detection, "can you finish", DAG check | a directed graph is a DAG **iff it has zero back edges**; topo sort exists iff none |
| **Forward** | a shortcut to an already-finished descendant | path counting in a DAG, transitive reduction | harmless for acyclicity; it is why a DAG need not be a tree |
| **Cross** | a link between two disjoint subtrees | SCC detection, reachability | Tarjan/Kosaraju relax low-link along a cross edge **only if the target is still on the SCC stack** |

The single most useful consequence: **an undirected DFS produces only tree and back edges — never forward or cross.** When you stand at `u` and see an already-visited neighbor `v`, `v` cannot be a finished node in another subtree, because the undirected edge `u–v` would have been walked from `v`'s side first and pulled `u` in as a descendant. So every non-tree undirected edge climbs *upward* to an ancestor. That is exactly why:

```text
undirected cycle detection   = "any back edge to a non-parent"      (this part)
bridges & articulation points = how high a back edge lets a subtree climb (Part 4 low-link)
bipartite / 2-coloring        = a back edge of odd length is the only failure  (later this part)
```

and why the directed case needed the full GRAY/BLACK machinery: direction is what introduces forward and cross edges, the two kinds that "already seen" cannot tell apart without color and timestamps.

So the rest of Part 2 and Part 4 are not new ideas — they are each a reaction to one row of that table. Topological sort, next, is simply "a valid order exists precisely when the back-edge count is zero."

## Variation: topological sort by post-order

**What we tweak:** nothing in the traversal. Just record each node when it turns BLACK, then reverse.

A topological order lists nodes so that every edge points forward. Claim: in a DAG, if you append each node at its **post-order** moment, the reversed list is a valid topological order.

Why it works, stated as the invariant:

```text
when u finishes (turns BLACK), every node reachable from u has already finished.
so in finish order, everything u points to comes BEFORE u.
reverse it, and everything u points to comes AFTER u  => edges point forward.
```

![Post-order finish times reversed give a topological order](assets/graph/topo-postorder.svg)

```go
func topoSort(g [][]int) ([]int, bool) {
    const (white, gray, black = 0, 1, 2)
    n := len(g)
    color := make([]int, n)
    order := make([]int, 0, n)

    var dfs func(u int) bool
    dfs = func(u int) bool {
        color[u] = gray
        for _, v := range g[u] {
            if color[v] == gray {
                return false // cycle: no topological order exists
            }
            if color[v] == white && !dfs(v) {
                return false
            }
        }
        color[u] = black
        order = append(order, u) // record at finish
        return true
    }

    for s := 0; s < n; s++ {
        if color[s] == white && !dfs(s) {
            return nil, false
        }
    }

    // reverse: finish order is reverse-topological
    for i, j := 0, len(order)-1; i < j; i, j = i+1, j-1 {
        order[i], order[j] = order[j], order[i]
    }
    return order, true
}
```

The diff from directed cycle detection is one append and a final reverse. Cycle detection and topological sort are the *same DFS*; one returns a boolean, the other also keeps the finish order.

```diff
      color[u] = black
+     order = append(order, u) // record at finish
      return true
```

- [Course Schedule II (LC 210)](https://leetcode.com/problems/course-schedule-ii/) — return the order, or empty if a cycle exists.

## Variation: Kahn's algorithm (the BFS dual)

**What we tweak:** swap the frontier from a stack back to a queue, and order by **in-degree** instead of finish time.

DFS topo sorts by when nodes *finish*. There is a BFS version that sorts by when nodes become *free of dependencies*: a node can be output as soon as its in-degree drops to zero. This is the same "frontier + relaxation" loop from Part 1, where the relaxation is "decrement a neighbor's remaining-prerequisite count."

```text
in-degree[v] = number of edges pointing INTO v = unmet prerequisites of v
start: enqueue every node with in-degree 0 (no prerequisites)
expand u: for each u -> v, in-degree[v]--, and enqueue v if it hits 0
```

```go
func topoKahn(g [][]int) ([]int, bool) {
    n := len(g)
    indeg := make([]int, n)
    for u := 0; u < n; u++ {
        for _, v := range g[u] {
            indeg[v]++
        }
    }

    queue := make([]int, 0, n)
    for u := 0; u < n; u++ {
        if indeg[u] == 0 {
            queue = append(queue, u) // no prerequisites: ready immediately
        }
    }

    order := make([]int, 0, n)
    for len(queue) > 0 {
        u := queue[0]
        queue = queue[1:]
        order = append(order, u)
        for _, v := range g[u] {
            indeg[v]-- // one prerequisite of v satisfied
            if indeg[v] == 0 {
                queue = append(queue, v)
            }
        }
    }

    if len(order) != n {
        return nil, false // some nodes never reached in-degree 0 => a cycle held them
    }
    return order, true
}
```

Kahn's gives a second, free benefit: **cycle detection by counting**. If fewer than `n` nodes ever leave the queue, the leftover nodes form a cycle, because each held the other's in-degree above zero forever. Use Kahn's when you also want the lexicographically smallest order (swap the queue for a min-heap) or a layer count; use DFS topo when recursion is already in hand.

| | DFS topo | Kahn's (BFS) |
| --- | --- | --- |
| Frontier | recursion stack | queue |
| Orders by | post-order finish time | in-degree reaching 0 |
| Cycle signal | back edge to GRAY | output count `< n` |
| Easy to add | nothing | lexicographic / layer order |

## Variation: bipartite check by 2-coloring

**What we tweak:** assign a color on entry (pre-order) and demand neighbors take the opposite color.

A graph is bipartite iff its nodes split into two sets with no edge inside a set — equivalently, it is 2-colorable, equivalently it has no odd-length cycle. The traversal paints the source one color and every neighbor the other. A conflict (a neighbor already wearing your color) means an odd cycle, so it is not bipartite.

```text
color[src] = 0
expand u with color c: every neighbor must be color 1-c
  unseen neighbor -> paint 1-c, continue
  seen neighbor with color c -> conflict -> not bipartite
```

```go
func isBipartite(g [][]int) bool {
    n := len(g)
    color := make([]int, n)
    for i := range color {
        color[i] = -1 // uncolored
    }

    for s := 0; s < n; s++ { // graph may be disconnected
        if color[s] != -1 {
            continue
        }
        color[s] = 0
        queue := []int{s}
        for len(queue) > 0 {
            u := queue[0]
            queue = queue[1:]
            for _, v := range g[u] {
                if color[v] == -1 {
                    color[v] = 1 - color[u] // opposite color
                    queue = append(queue, v)
                } else if color[v] == color[u] {
                    return false // same color across an edge => odd cycle
                }
            }
        }
    }
    return true
}
```

This is BFS from Part 1 with a `color` array replacing `seen`: a node is "seen" once it has any color, and the relaxation assigns the opposite color instead of just a flag.

**Same check with DFS.** Coloring does not care about traversal order, so swapping the queue for recursion changes nothing about correctness — only the frontier:

```go
func isBipartiteDFS(g [][]int) bool {
    n := len(g)
    color := make([]int, n)
    for i := range color {
        color[i] = -1
    }

    var dfs func(u, c int) bool
    dfs = func(u, c int) bool {
        color[u] = c
        for _, v := range g[u] {
            if color[v] == -1 {
                if !dfs(v, 1-c) { // paint neighbor the opposite color
                    return false
                }
            } else if color[v] == c {
                return false // same color across an edge => odd cycle
            }
        }
        return true
    }

    for s := 0; s < n; s++ { // graph may be disconnected
        if color[s] == -1 && !dfs(s, 0) {
            return false
        }
    }
    return true
}
```

The diff from the BFS version is purely the frontier — recursion stack instead of a queue:

```diff
- color[s] = 0
- queue := []int{s}
- for len(queue) > 0 {
-     u := queue[0]; queue = queue[1:]
-     for _, v := range g[u] {
-         if color[v] == -1 {
-             color[v] = 1 - color[u]
-             queue = append(queue, v)
-         } else if color[v] == color[u] { return false }
-     }
- }
+ if !dfs(s, 0) { return false }
```

Why both are correct ties straight back to the edge taxonomy: an undirected DFS produces only **tree** and **back** edges. Tree edges always connect a node to a freshly colored child, so they never conflict. The only edge that can fail is a back edge to an already-colored ancestor, and a same-color conflict there means the cycle it closes has **odd length** — exactly the definition of "not bipartite." So the conflict check is precisely "is there an odd back edge," however you reach it.

Two differences worth naming:

| | BFS version | DFS version |
| --- | --- | --- |
| Frontier | explicit queue | recursion stack |
| Risk | none notable | deep recursion can overflow on a ~10⁵-node chain (prefer BFS or an explicit stack) |
| Bonus | distance parity hands you the two sides directly | natural when you are already doing other DFS work |

Both are O(V+E); the choice is the same recursion-vs-explicit-stack tradeoff from Part 1.

- [Is Graph Bipartite? (LC 785)](https://leetcode.com/problems/is-graph-bipartite/)
- [Possible Bipartition (LC 886)](https://leetcode.com/problems/possible-bipartition/) — build the "dislike" graph, then 2-color it.

## Problem Set: Code

### Course Schedule II

> **Problem statement**
>
> `numCourses` courses labeled `0..numCourses-1`, with prerequisite pairs `[a, b]` meaning `b` must come before `a`. Return any valid order, or an empty slice if impossible.

Kahn's algorithm reads cleanly here: a course is takeable when all its prerequisites are done.

```go
func findOrder(numCourses int, prerequisites [][]int) []int {
    g := make([][]int, numCourses)
    indeg := make([]int, numCourses)
    for _, p := range prerequisites {
        a, b := p[0], p[1] // b -> a
        g[b] = append(g[b], a)
        indeg[a]++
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

    if len(order) != numCourses {
        return []int{} // cycle: impossible
    }
    return order
}
```

### Course Schedule (detect feasibility only)

> **Problem statement**
>
> Same input as above, but return only whether all courses can be finished.

This is directed cycle detection. The answer is "feasible iff the prerequisite graph is a DAG."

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
        color[u] = black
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

### Alien Dictionary

> **Problem statement**
>
> Given a list of words sorted by an unknown alphabet, return any letter order consistent with the sorting, or `""` if none exists.

Two design moves make this a topological sort: (1) the *first differing character* between adjacent words is one ordering edge, and (2) if a longer word precedes its own prefix, the input is invalid.

```go
func alienOrder(words []string) string {
    g := map[byte]map[byte]bool{}
    indeg := map[byte]int{}
    for _, w := range words {
        for i := 0; i < len(w); i++ {
            if _, ok := g[w[i]]; !ok {
                g[w[i]] = map[byte]bool{}
                indeg[w[i]] = 0
            }
        }
    }

    for i := 0; i+1 < len(words); i++ {
        a, b := words[i], words[i+1]
        minLen := len(a)
        if len(b) < minLen {
            minLen = len(b)
        }
        j := 0
        for j < minLen && a[j] == b[j] {
            j++
        }
        if j == minLen {
            if len(a) > len(b) {
                return "" // "abc" before "ab" is impossible
            }
            continue
        }
        if !g[a[j]][b[j]] {
            g[a[j]][b[j]] = true // a[j] must precede b[j]
            indeg[b[j]]++
        }
    }

    queue := []byte{}
    for c := range indeg {
        if indeg[c] == 0 {
            queue = append(queue, c)
        }
    }

    out := make([]byte, 0, len(indeg))
    for len(queue) > 0 {
        u := queue[0]
        queue = queue[1:]
        out = append(out, u)
        for v := range g[u] {
            indeg[v]--
            if indeg[v] == 0 {
                queue = append(queue, v)
            }
        }
    }

    if len(out) != len(indeg) {
        return "" // cycle
    }
    return string(out)
}
```

## Decision Summary

| If the problem says... | Think... |
| --- | --- |
| undirected cycle / valid tree | DFS, re-seeing a non-parent neighbor |
| directed cycle / "can you finish" | three-color DFS, edge into a GRAY node |
| ordering with dependencies | topological sort (DFS post-order, or Kahn's) |
| smallest / leveled valid order | Kahn's with a heap or layer batching |
| 2 groups, no edge inside a group | bipartite 2-coloring |
| derive an order from comparisons | build edges, then topological sort |

The recurring trick: a single DFS plus a small amount of recorded state (a color, a finish list, an in-degree count) answers a whole family of ordering questions. Part 3 generalizes the simplest record — distance — into a relaxation rule and unlocks weighted shortest paths.
