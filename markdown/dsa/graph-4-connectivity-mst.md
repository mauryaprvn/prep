# Graphs, Part 4: Connectivity and MST

Audience: Senior and staff interviews
Language: Go 1.22
Prerequisite: [Part 1 — Traversal](graph-1-traversal.md) and [Part 3 — Shortest Paths](graph-3-shortest-paths.md) (Prim reuses the Dijkstra frontier).

```text
definition -> invariant -> variation -> problem family -> code
```

## The idea: a new invariant for "are these connected"

Traversal answers connectivity by *walking*: run a DFS and see what you reach. That is `O(V+E)` per query and recomputes everything when an edge is added. Many problems instead stream edges and ask, over and over, "are `a` and `b` connected now?" For that, maintain a different invariant directly:

```text
keep a partition of the nodes into disjoint sets,
where two nodes are in the same set iff they are connected.
adding an edge merges two sets; a query compares set identities.
```

This is the union-find (disjoint set union, DSU) structure. It does not store the graph — it stores *which component each node belongs to*, and updates that in near-constant time per edge. It is the foundation for Kruskal's MST and for any "incremental connectivity" question.

## Variation: union-find with a parent forest

**What we tweak:** represent each set as a tree; every node points at a parent, and the root is the set's identity.

```text
find(x): follow parents up to the root -> the set's name
union(a,b): point one root at the other -> merges two sets
same set?  find(a) == find(b)
```

![Union-find: a forest of sets, path compression flattening on find](assets/graph/dsu-union-find.svg)

Two optimizations make this near-`O(1)` amortized (inverse-Ackermann `α(n)`):

```text
union by rank/size: attach the smaller tree under the larger -> trees stay shallow
path compression: on find, repoint every node on the path straight to the root
```

```go
type DSU struct {
    parent []int
    size   []int
}

func NewDSU(n int) *DSU {
    d := &DSU{parent: make([]int, n), size: make([]int, n)}
    for i := range d.parent {
        d.parent[i] = i // each node starts as its own set
        d.size[i] = 1
    }
    return d
}

func (d *DSU) Find(x int) int {
    for d.parent[x] != x {
        d.parent[x] = d.parent[d.parent[x]] // path compression (halving)
        x = d.parent[x]
    }
    return x
}

func (d *DSU) Union(a, b int) bool {
    ra, rb := d.Find(a), d.Find(b)
    if ra == rb {
        return false // already in the same set: this edge is redundant
    }
    if d.size[ra] < d.size[rb] {
        ra, rb = rb, ra // attach smaller under larger
    }
    d.parent[rb] = ra
    d.size[ra] += d.size[rb]
    return true
}
```

`Union` returning a boolean is the workhorse: `true` means "these were separate and I just merged them," `false` means "already connected." Component count starts at `n` and drops by one on every successful union.

### Variation: union by rank instead of by size

The version above attaches the smaller tree under the larger by **size** (node count). The classic alternative attaches by **rank** — an upper bound on the tree's height. The only change is what you track and how you update it on merge:

```go
type DSU struct {
    parent []int
    rank   []int // upper bound on the tree's height; meaningful only at a root
}

func NewDSU(n int) *DSU {
    d := &DSU{parent: make([]int, n), rank: make([]int, n)}
    for i := range d.parent {
        d.parent[i] = i // each node is its own root, rank 0
    }
    return d
}

// Find is identical — path compression by halving, unchanged.

func (d *DSU) Union(a, b int) bool {
    ra, rb := d.Find(a), d.Find(b)
    if ra == rb {
        return false
    }
    if d.rank[ra] < d.rank[rb] {
        ra, rb = rb, ra // attach the shorter tree under the taller
    }
    d.parent[rb] = ra
    if d.rank[ra] == d.rank[rb] {
        d.rank[ra]++ // equal heights: the merged tree gets exactly one taller
    }
    return true
}
```

The diff from union-by-size is only the tie-break dimension and its update rule:

```diff
- size   []int
+ rank   []int   // height bound, not node count
...
- if d.size[ra] < d.size[rb] { ra, rb = rb, ra }
- d.parent[rb] = ra
- d.size[ra] += d.size[rb]
+ if d.rank[ra] < d.rank[rb] { ra, rb = rb, ra }
+ d.parent[rb] = ra
+ if d.rank[ra] == d.rank[rb] { d.rank[ra]++ }
```

The idea: attaching a shorter tree under a taller one does **not** increase the taller one's height, so height only grows when two equal-rank roots merge — and then by exactly one. A small trace, starting with every `rank` at 0:

```text
union(0,1)  ranks 0==0 → parent[1]=0, rank[0]=1      0(r1) ← 1
union(2,3)  ranks 0==0 → parent[3]=2, rank[2]=1      2(r1) ← 3
union(1,3)  find(1)=0 (r1), find(3)=2 (r1); ranks tie
            → parent[2]=0, rank[0]=2                 0(r2) ← {1, 2 ← 3}
find(3)     walks 3 → 2 → 0, halving as it goes, and returns root 0
```

Two subtleties worth saying out loud in an interview:

- **With path compression, `rank` is only an *upper bound* on height, not the exact height** — compression flattens trees but never updates `rank`. That is fine: the height-bound proof only needs an upper bound, so the `α(n)` guarantee holds.
- **By-rank vs by-size is a wash for correctness and complexity** — both give the same near-constant `α(n)` amortized cost. Prefer **by size** when the problem also wants component sizes (e.g. "size of the largest group"); prefer **by rank** when you want the leanest state (a small int that never changes during `find`).

(Note: this `rank` — a tree height — is unrelated to the `rank` in the weighted-DSU section below, which stores a relative value/offset. Same word, different idea.)

### When DSU beats DFS

```text
edges arrive over time / online queries   -> DSU updates incrementally; DFS would re-run
"redundant edge" / "first edge that..."   -> the first Union returning false is the answer
counting components after many unions      -> n minus the number of successful unions
Kruskal's MST                              -> DSU decides if an edge joins two trees
```

- [Number of Connected Components (LC 323)](https://leetcode.com/problems/number-of-connected-components-in-an-undirected-graph/) — `n` minus successful unions.
- [Redundant Connection (LC 684)](https://leetcode.com/problems/redundant-connection/) — the edge whose `Union` returns `false`.
- [Accounts Merge (LC 721)](https://leetcode.com/problems/accounts-merge/) — union accounts sharing an email.
- [Number of Operations to Make Network Connected (LC 1319)](https://leetcode.com/problems/number-of-operations-to-make-network-connected/) — wire up `c` server clusters into one. Each successful `Union` already frees a redundant cable (an edge whose `Union` returns `false`), and joining `c` components needs `c-1` cables, so the answer is `c-1` — but only if you had spares to move, which requires `len(edges) >= n-1`. Fewer cables than that and no rewiring can ever connect `n` machines, so return `-1`. The count of components is the whole answer; the redundant edges just have to exist to pay for it.

## Variation: DSU with weights / offsets

**What we tweak:** store, alongside each parent pointer, the *relationship* between a node and its parent.

Sometimes you need more than "same set" — you need a relative quantity (a ratio, a parity, an offset) that must stay consistent. Carry a `rank[x]` = value relative to `parent[x]`, and accumulate it during `find`. A union that would contradict an existing relationship signals an inconsistency.

```text
parity DSU:  rank in {0,1}, "same or different group" -> bipartite under union
ratio DSU:   rank is a multiplier a/b -> evaluate division equations
```

The mechanics are the same forest; only `find` accumulates the offset and `union` sets the new root's offset to keep both sides consistent. This is the union-find form of the bipartite check from Part 2.

- [Evaluate Division (LC 399)](https://leetcode.com/problems/evaluate-division/) — weighted DSU with multiplicative offsets.
- [Satisfiability of Equality Equations (LC 990)](https://leetcode.com/problems/satisfiability-of-equality-equations/) — union all `==`, then verify every `!=`.

## Minimum spanning tree: two faces of one invariant

An MST is the cheapest set of edges connecting all nodes with no cycle. Both classic algorithms rest on one fact, the **cut property**:

```text
cut property: for any split of the nodes into two non-empty sides,
the cheapest edge crossing the split is in some MST.
```

![Cut property: the cheapest edge crossing any cut is safe to add](assets/graph/mst-cut.svg)

Kruskal and Prim are just two schedules for repeatedly applying that property:

```text
Kruskal: consider edges globally cheapest-first; add an edge if it joins two
         different components (the cut is "the two trees this edge would merge").
Prim:    grow one tree from a seed; always add the cheapest edge leaving the tree
         (the cut is "tree" vs "everything else").
```

## Variation: Kruskal = sort edges, union greedily

**What we tweak:** process edges in increasing weight and let DSU enforce "no cycle."

```go
func kruskal(n int, edges [][3]int) (int, bool) {
    sort.Slice(edges, func(i, j int) bool { return edges[i][2] < edges[j][2] })

    dsu := NewDSU(n)
    total, used := 0, 0
    for _, e := range edges {
        if dsu.Union(e[0], e[1]) { // joins two components => no cycle => safe edge
            total += e[2]
            used++
        }
    }
    return total, used == n-1 // n-1 edges => spanning; otherwise graph was disconnected
}
```

The cut property guarantees correctness: when you reach the cheapest edge that crosses between two not-yet-joined components, no cheaper crossing edge exists (you would have processed it first), so adding it is safe. Cost is `O(E log E)`, dominated by the sort. Kruskal shines on sparse, edge-list graphs.

- [Min Cost to Connect All Points (LC 1584)](https://leetcode.com/problems/min-cost-to-connect-all-points/) — build all pairwise edges, then Kruskal (or Prim).
- [Connecting Cities With Minimum Cost (LC 1135)](https://leetcode.com/problems/connecting-cities-with-minimum-cost/)

## Variation: Prim = Dijkstra with a different key

**What we tweak:** take the Dijkstra frontier from Part 3 and change the relaxation key from "distance from source" to "cheapest edge into the tree."

Prim grows one tree. The min-heap holds candidate edges crossing the current cut; popping the smallest applies the cut property. The code is Dijkstra with exactly one line different — what you compare.

```go
func prim(g [][]Edge, n int) (int, bool) {
    inTree := make([]bool, n)
    pq := &PQ{{0, 0}} // (node, key) where key = cheapest edge to reach it

    total, count := 0, 0
    for pq.Len() > 0 {
        it := heap.Pop(pq).(Item)
        u := it.node
        if inTree[u] {
            continue // already absorbed into the tree
        }
        inTree[u] = true
        total += it.dist // the edge that pulled u into the tree
        count++
        for _, e := range g[u] {
            if !inTree[e.to] {
                heap.Push(pq, Item{e.to, e.weight}) // key = the edge weight, NOT a path sum
            }
        }
    }
    return total, count == n
}
```

The diff from Dijkstra is the relaxation key:

```diff
- // Dijkstra: cost to reach v through u
- heap.Push(pq, Item{e.to, dist[u] + e.weight})
+ // Prim: just the weight of the single edge crossing the cut
+ heap.Push(pq, Item{e.to, e.weight})
```

Dijkstra accumulates path cost (`dist[u] + e.weight`); Prim cares only about the single crossing edge (`e.weight`). Same heap, same loop, one different number. Cost `O(E log V)`. Prim suits dense graphs given as an adjacency list.

### When to pick each

| | Kruskal | Prim |
| --- | --- | --- |
| Input shape | edge list | adjacency list |
| Engine | sort + DSU | min-heap (Dijkstra shape) |
| Best for | sparse graphs | dense graphs |
| Cost | O(E log E) | O(E log V) |

## Variation: Tarjan's low-link (DFS timestamps revisited)

**What we tweak:** during a single DFS, record each node's discovery time and the earliest discovery time reachable from its subtree (its **low-link**). Comparing the two exposes bridges, articulation points, and strongly connected components.

This is Part 2's "DFS has two clocks" pushed one step further: assign an increasing `disc[u]` on entry, and compute `low[u]` as the minimum of its own `disc` and what its subtree can climb back to via tree and back edges.

```text
disc[u]: the time u was first discovered (a DFS counter)
low[u]:  the smallest disc reachable from u's subtree using tree edges + one back edge
```

### Bridges

An edge `u–v` (with `v` a child of `u`) is a **bridge** iff the subtree at `v` cannot reach `u` or anything above it — i.e. `low[v] > disc[u]`. Removing it disconnects the graph.

```go
func bridges(n int, g [][]int) [][2]int {
    disc := make([]int, n)
    low := make([]int, n)
    for i := range disc {
        disc[i] = -1
    }
    timer := 0
    var res [][2]int

    var dfs func(u, parent int)
    dfs = func(u, parent int) {
        disc[u] = timer
        low[u] = timer
        timer++
        for _, v := range g[u] {
            if v == parent {
                continue // don't bounce back along the edge we came from
            }
            if disc[v] == -1 {
                dfs(v, u)
                if low[v] < low[u] {
                    low[u] = low[v] // child can climb higher; so can u
                }
                if low[v] > disc[u] {
                    res = append(res, [2]int{u, v}) // subtree is sealed off => bridge
                }
            } else {
                if disc[v] < low[u] {
                    low[u] = disc[v] // back edge: u can reach an ancestor
                }
            }
        }
    }

    for s := 0; s < n; s++ {
        if disc[s] == -1 {
            dfs(s, -1)
        }
    }
    return res
}
```

- [Critical Connections in a Network (LC 1192)](https://leetcode.com/problems/critical-connections-in-a-network/) — bridges, verbatim.

### Articulation points

**What we tweak:** the seal condition becomes `>=`, and the DFS root is special.

A non-root node `u` is an articulation point (its removal disconnects the graph) iff it has a child `v` with `low[v] >= disc[u]` — the child's subtree cannot bypass `u`. The DFS root is an articulation point iff it has more than one DFS child.

```diff
- if low[v] > disc[u] {
-     res = append(res, [2]int{u, v}) // bridge
+ if low[v] >= disc[u] && parent != -1 {
+     isArticulation[u] = true        // cut vertex
  }
+ children++ // and: a root with children > 1 is also a cut vertex
```

### Strongly connected components

**What we tweak:** add an explicit stack of the active path; a node with `low[u] == disc[u]` is the root of one SCC, and everything above it on the stack forms that component.

In a directed graph, an SCC is a maximal set where every node reaches every other. Tarjan finds them in one DFS: keep nodes on a stack as you enter them, propagate low-links across edges that stay within the current stack, and when `low[u] == disc[u]`, pop the stack down to `u` to emit a component.

```go
func tarjanSCC(n int, g [][]int) [][]int {
    disc := make([]int, n)
    low := make([]int, n)
    onStack := make([]bool, n)
    for i := range disc {
        disc[i] = -1
    }
    timer := 0
    var stack []int
    var comps [][]int

    var dfs func(u int)
    dfs = func(u int) {
        disc[u], low[u] = timer, timer
        timer++
        stack = append(stack, u)
        onStack[u] = true

        for _, v := range g[u] {
            if disc[v] == -1 {
                dfs(v)
                low[u] = min(low[u], low[v])
            } else if onStack[v] {
                low[u] = min(low[u], disc[v]) // back/cross edge inside current SCC
            }
        }

        if low[u] == disc[u] { // u is the root of an SCC
            var comp []int
            for {
                w := stack[len(stack)-1]
                stack = stack[:len(stack)-1]
                onStack[w] = false
                comp = append(comp, w)
                if w == u {
                    break
                }
            }
            comps = append(comps, comp)
        }
    }

    for s := 0; s < n; s++ {
        if disc[s] == -1 {
            dfs(s)
        }
    }
    return comps
}

func min(a, b int) int { if a < b { return a }; return b }
```

### Condensation graph

**What we tweak:** collapse each SCC to a single super-node. The result is always a DAG, so you can run Part 2's topological sort on top.

```text
contract each SCC to one node -> the condensation is a DAG
=> reachability, longest path, counting "mother vertices" all reduce to DAG problems
```

- [Course Schedule](https://leetcode.com/problems/course-schedule/) generalizations and many "minimum nodes to reach all" problems use the SCC-condensation-then-DAG pipeline.

## Problem Set: Code

### Redundant Connection

> **Problem statement**
>
> A tree had one extra edge added, forming exactly one cycle. Given the edges in order, return the edge that can be removed so the result is a tree (the last such edge if several qualify).

The first edge whose endpoints are already connected closes the cycle. Streaming the edges through DSU finds it directly.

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

### Min Cost to Connect All Points

> **Problem statement**
>
> Given points on a plane, the cost to connect two points is their Manhattan distance. Return the minimum total cost to connect all points.

A complete graph's MST. Build all `O(n²)` candidate edges and run Kruskal.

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
        if dsu.Union(e[0], e[1]) {
            total += e[2]
            if used++; used == n-1 {
                break // spanning tree complete
            }
        }
    }
    return total
}

func abs(x int) int { if x < 0 { return -x }; return x }
```

### Critical Connections in a Network

> **Problem statement**
>
> Given an undirected connected network of `n` servers and connections, return all critical connections — edges whose removal disconnects some servers.

These are exactly the bridges. The `bridges` function above is the full solution; adapt the result type to `[][]int`.

```go
func criticalConnections(n int, connections [][]int) [][]int {
    g := make([][]int, n)
    for _, c := range connections {
        g[c[0]] = append(g[c[0]], c[1])
        g[c[1]] = append(g[c[1]], c[0])
    }

    disc := make([]int, n)
    low := make([]int, n)
    for i := range disc {
        disc[i] = -1
    }
    timer := 0
    var res [][]int

    var dfs func(u, parent int)
    dfs = func(u, parent int) {
        disc[u], low[u] = timer, timer
        timer++
        for _, v := range g[u] {
            if v == parent {
                continue
            }
            if disc[v] == -1 {
                dfs(v, u)
                low[u] = min(low[u], low[v])
                if low[v] > disc[u] {
                    res = append(res, []int{u, v})
                }
            } else {
                low[u] = min(low[u], disc[v])
            }
        }
    }
    dfs(0, -1)
    return res
}
```

## Decision Summary

| If the problem says... | Think... |
| --- | --- |
| streaming edges / online "are they connected" | union-find |
| first redundant edge / cycle-closing edge | the union that returns `false` |
| count groups after many merges | n minus successful unions |
| consistent ratios / parity across merges | weighted DSU |
| cheapest way to connect everything | MST: Kruskal (sparse) or Prim (dense) |
| edge whose removal disconnects | bridges via low-link |
| vertex whose removal disconnects | articulation points via low-link |
| mutual reachability in a directed graph | Tarjan SCC, then condense to a DAG |

This closes the series. The whole of graphs reduced to a small number of moving parts: a frontier whose ordering you choose, a relaxation rule you adapt to the weight model, and — when the question is connectivity rather than distance — a disjoint-set invariant that answers merges and queries faster than any walk. See the [index](graph.md) for the master table.
