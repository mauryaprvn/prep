# Graphs, Part 1: Traversal

Audience: Senior and staff interviews
Language: Go 1.22
Prerequisite: none. This is the spine. Parts [2](graph-2-ordering-and-cycles.md), [3](graph-3-shortest-paths.md), and [4](graph-4-connectivity-mst.md) are variations of this file.

```text
definition -> invariant -> variation -> problem family -> code
```

## A graph is a relation

A graph is a set of nodes and a set of edges, where an edge is an ordered or unordered pair of nodes. That is the whole definition. Everything else is a question you ask about that relation:

- Can I get from `a` to `b`? (reachability)
- What is the fewest edges from `a` to `b`? (unweighted shortest path)
- What is the cheapest route? (weighted shortest path)
- Is there a cycle? Is it connected? Can it be 2-colored?

The reason graphs feel like many different algorithms is that each question changes the **order** you visit nodes and **what you record** when you arrive. The traversal underneath is one loop.

```text
directed:    a -> b      edge goes one way
undirected:  a -- b      store it both ways: b appears in a's list and a in b's
weighted:    a -3-> b    the edge carries a number
```

## The invariant: frontier plus visited

Pick any node, then repeatedly expand the boundary of what you have discovered. Two pieces of state keep this honest:

- a **frontier**: nodes that are discovered but whose neighbors are not fully explored yet,
- a **visited** marker: so a node is never put into the frontier twice.

The invariant that must hold after every step:

```text
every node is in exactly one of three states:
  unseen    -> never discovered
  frontier  -> discovered, neighbors not yet expanded
  done      -> discovered and expanded
once a node leaves "unseen" it never returns to it
```

That last line is the entire reason a traversal terminates on a finite graph and runs in linear time: each node is discovered once, and each edge is examined a bounded number of times.

![A traversal moves nodes unseen to frontier to done, exactly once each](assets/graph/traversal-spine.svg)

The only design choice is: **when I take a node out of the frontier, which one do I take?** That single choice is the difference between BFS and DFS, and later between Dijkstra and Prim.

## Representations: choose by what you will ask

Before the loop, you need the graph in memory. There are four shapes, and the right one depends on the question.

```text
Adjacency list   g[u] = [v1, v2, ...]      sparse graphs, default choice
Adjacency matrix m[u][v] = 1 or weight     dense graphs, O(1) edge lookup
Edge list        edges = [(u,v,w), ...]    Kruskal, Bellman-Ford
Implicit         neighbors(state) computes on demand   grids, puzzles
```

| Representation | Space | "Is u–v an edge?" | "All neighbors of u?" | Use when |
| --- | --- | --- | --- | --- |
| Adjacency list | O(V+E) | O(deg u) | O(deg u) | most problems |
| Adjacency matrix | O(V²) | O(1) | O(V) | dense, or Floyd-Warshall |
| Edge list | O(E) | O(E) | O(E) | you process edges, not nodes |
| Implicit | O(1) stored | computed | computed | grid / state-space |

Building an adjacency list from an edge list is the most common first step in an interview:

```go
// n nodes labeled 0..n-1, edges given as pairs.
func buildUndirected(n int, edges [][]int) [][]int {
    g := make([][]int, n)
    for _, e := range edges {
        u, v := e[0], e[1]
        g[u] = append(g[u], v)
        g[v] = append(g[v], u) // undirected: store both directions
    }
    return g
}
```

For a directed graph, drop the second append. That one line is the only difference:

```diff
  g[u] = append(g[u], v)
- g[v] = append(g[v], u) // undirected: store both directions
+ // directed: edge goes u -> v only
```

## The universal traversal skeleton

Here is the loop every later algorithm edits. It uses a generic `frontier` so the only thing you change per algorithm is how `pop` chooses the next node.

```go
func traverse(g [][]int, src int) {
    n := len(g)
    seen := make([]bool, n)

    seen[src] = true
    frontier := []int{src} // <-- the data structure here picks the algorithm

    for len(frontier) > 0 {
        u := pop(&frontier) // <-- ordering rule lives here
        // process(u)
        for _, v := range g[u] {
            if !seen[v] {
                seen[v] = true       // mark on discovery, not on expansion
                push(&frontier, v)   // relaxation rule lives here
            }
        }
    }
}
```

Two lines carry the whole series:

```text
pop  -> "which discovered node do I expand next?"   = ordering rule
push  + the marking next to it -> "what do I record about v?" = relaxation rule
```

A subtle but load-bearing decision: **mark `seen[v] = true` when you push, not when you pop.** If you mark on pop, the same node can be pushed many times before it is ever expanded, and the frontier can blow up. Mark on discovery and each node enters the frontier exactly once.

### Why a traversal is O(V + E)

The runtime falls straight out of the invariant, no summation gymnastics required. Charge the work to two separate accounts:

```text
per-node work: each node is pushed once, popped once, expanded once.
               (the "mark on discovery" rule guarantees "once".)   -> O(V) total

per-edge work: expanding u scans its adjacency list g[u], which has deg(u) entries.
               you expand each u exactly once, so you scan each edge a fixed
               number of times: once per direction.                -> O(E) total
```

The key realization is that the inner `for _, v := range g[u]` loop is **not** "V work per node." A node with 1000 neighbors costs 1000, a node with 2 neighbors costs 2 — the cost is the *degree*, and degrees add up to the edge count, not to V × V:

```text
sum over all nodes of deg(u) = 2E   (undirected: every edge has two endpoints)
                             = E    (directed: every edge has one tail)
```

So the total is `O(V) + O(E) = O(V + E)`. The `V` term is real and cannot be dropped: you still allocate `seen` and may start a traversal from each node (the component loop later), even nodes with no edges at all.

![Per-node work sums to O(V); per-edge scans sum to O(E) because degrees add up to 2E](assets/graph/traversal-complexity.svg)

Two things this bound quietly depends on:

```text
1. Adjacency list, not matrix. With a matrix, "neighbors of u" costs O(V) to
   scan even if u has 2 edges, making the whole traversal O(V^2). The list is
   what turns per-node work into per-edge work.
2. O(1) membership in `seen`. A boolean array (or visited grid) gives O(1)
   marking and checking. If `seen` were a tree-based set, every check would
   add a log factor: O((V + E) log V).
```

This is the budget every algorithm in the series is measured against. BFS and DFS hit it exactly; Dijkstra adds a `log V` heap factor on top of the same edge scans (Part 3); union-find beats it for pure connectivity queries (Part 4).

## Variation: BFS = make the frontier a FIFO queue

**What we tweak:** `pop` takes the *oldest* node in the frontier.

A FIFO queue expands nodes in the order they were discovered, which means it finishes everything at distance 1 before anything at distance 2. The frontier is always a set of "rings" at increasing distance from the source.

![BFS expands the graph in concentric layers from the source](assets/graph/bfs-layers.svg)

```go
func bfs(g [][]int, src int) {
    n := len(g)
    seen := make([]bool, n)

    seen[src] = true
    queue := []int{src}

    for len(queue) > 0 {
        u := queue[0]    // oldest first: FIFO
        queue = queue[1:]
        for _, v := range g[u] {
            if !seen[v] {
                seen[v] = true
                queue = append(queue, v)
            }
        }
    }
}
```

The invariant BFS adds on top of the traversal invariant:

```text
nodes leave the queue in non-decreasing order of distance from src
=> the first time you see v, you have found a shortest (fewest-edge) path to v
```

That is why BFS computes unweighted shortest distance for free. Part 3 starts exactly here.

## Variation: process the frontier one layer at a time

**What we tweak:** drain the queue in fixed-size batches so you know the current distance.

Many problems need the layer number (how many edges deep), not just reachability. Snapshot the queue length at the top of each round; everything in that snapshot is at the same distance.

```go
dist := 0
for len(queue) > 0 {
    size := len(queue) // everything currently in the queue is at `dist`
    for i := 0; i < size; i++ {
        u := queue[0]
        queue = queue[1:]
        for _, v := range g[u] {
            if !seen[v] {
                seen[v] = true
                queue = append(queue, v)
            }
        }
    }
    dist++ // finished one whole layer
}
```

This layer batching is the engine behind level-order problems and is reused for multi-source BFS in Part 3. Problem family: anything phrased "minimum number of steps."

- [Rotting Oranges (LC 994)](https://leetcode.com/problems/rotting-oranges/)
- [Word Ladder (LC 127)](https://leetcode.com/problems/word-ladder/)

## Variation: DFS = make the frontier a stack

**What we tweak:** `pop` takes the *newest* node in the frontier.

Take the most recently discovered node first and you dive as deep as possible before backing up. The frontier becomes a single path from the source down to where you currently are. That path is the call stack.

![DFS dives deep along one path; the frontier is the call stack](assets/graph/dfs-stack.svg)

DFS is almost always written with recursion, because the language's call stack *is* the frontier:

```go
func dfs(g [][]int, u int, seen []bool) {
    seen[u] = true
    // pre-order work: you are entering u
    for _, v := range g[u] {
        if !seen[v] {
            dfs(g, v, seen)
        }
    }
    // post-order work: you are leaving u, subtree fully explored
}
```

The explicit-stack version makes the "same skeleton, different container" point concrete. It is the BFS code with one word changed:

```diff
- u := queue[0]           // oldest first: FIFO -> BFS
- queue = queue[1:]
+ u := stack[len(stack)-1] // newest first: LIFO -> DFS
+ stack = stack[:len(stack)-1]
```

Written out in full, the iterative DFS is the traversal skeleton with a slice used as a stack — `append` to push, slice off the last element to pop:

```go
func dfsIterative(g [][]int, src int) {
    n := len(g)
    seen := make([]bool, n)

    seen[src] = true
    stack := []int{src}

    for len(stack) > 0 {
        u := stack[len(stack)-1]   // peek the newest: LIFO
        stack = stack[:len(stack)-1] // pop
        // pre-order work for u goes here
        for _, v := range g[u] {
            if !seen[v] {
                seen[v] = true        // mark on push, same as BFS
                stack = append(stack, v)
            }
        }
    }
}
```

Two honest caveats so this matches the recursive version's behavior:

```text
1. Neighbor order is reversed. A slice-stack visits the LAST neighbor first,
   because it was pushed last and sits on top. If you need the recursive order,
   push g[u] in reverse: for k := len(g[u]) - 1; k >= 0; k-- { ... }.

2. There is no clean post-order moment. Popping u tells you that you are
   STARTING u, not that u's subtree is finished. The call stack pops a frame
   only after its children return; a slice-stack does not. Getting post-order
   from an explicit stack needs a second marker (push (u, entering) then
   (u, leaving), or a separate "processed" flag) -- which is exactly the
   machinery recursion gives you for free.
```

The second caveat is worth seeing rather than just reading. The picture below puts the two stacks side by side at the same moment — right after node `a` has expanded its children — and shows why only the recursive one can fire post-order, plus how the two-marker trick rebuilds it on an explicit stack.

![Recursive call stack keeps a's frame open until children return; a slice-stack pops a at the start, so post-order needs an enter/leave marker per node](assets/graph/dfs-postorder-stack.svg)

In the recursive stack, `a`'s frame sits *below* its children and pops last, so the code after `a`'s loop runs exactly when its subtree is finished. In the slice-stack, `a` is removed the instant it is started, so nothing on the stack still represents `a` when its descendants complete. Pushing each node as two entries — `(a, leave)` underneath `(a, enter)` — restores the ordering: the `leave` marker can only surface after every descendant's `enter` and `leave` have been popped, and that surfacing *is* the post-order moment.

That second caveat is the whole reason recursion dominates DFS, and it is not about style. DFS has two natural moments — **entering** a node (pre-order) and **leaving** it (post-order) — and the language's call stack hands you both automatically:

```text
pre-order  (on the way down): "I have just discovered u"     -> code before the loop
post-order (on the way up):   "u's whole subtree is finished" -> code after the loop
```

Part 2 is built entirely on that post-order moment (topological sort, cycle colors, low-link), so there it is recursion every time.

**When to prefer recursion vs an explicit stack:**

| Prefer recursion when... | Prefer an explicit stack when... |
| --- | --- |
| you need post-order / enter-and-leave work | you only need to *reach* nodes (reachability, flood fill, components) |
| the algorithm is naturally recursive (topo sort, cycle colors, tree DP, Tarjan) | recursion depth could blow the call stack — a path of ~10⁵+ nodes (a long chain or a huge grid) risks a stack overflow |
| readability matters and depth is bounded | you must control memory or pause/resume the traversal explicitly |

The rule of thumb: reach for recursion first because it gives pre-order and post-order for free, and switch to an explicit stack only when the recursion depth is a real risk or you genuinely just need "did I touch every node." For the common interview grid (say up to a few thousand cells per path), recursion is fine; for an adversarial single chain of 10⁵ nodes, convert to a stack.

## Variation: visit every component, not just one

**What we tweak:** the source. Instead of one start node, start a fresh traversal from every node not yet seen.

A single BFS or DFS only reaches the component containing the source. To cover a possibly-disconnected graph, wrap the traversal in a loop over all nodes and start whenever you find an unseen one. Each new start is, by definition, a new connected component.

```go
func countComponents(g [][]int) int {
    n := len(g)
    seen := make([]bool, n)
    components := 0
    for s := 0; s < n; s++ {
        if !seen[s] {
            components++ // s is the first node of a brand-new component
            dfs(g, s, seen)
        }
    }
    return components
}
```

The invariant that makes this correct:

```text
when the outer loop reaches an unseen node s,
s cannot be reachable from any earlier start (or it would already be seen)
=> each outer-loop trigger is exactly one new component
```

Problem family:

- [Number of Provinces (LC 547)](https://leetcode.com/problems/number-of-provinces/)
- [Number of Connected Components in an Undirected Graph (LC 323)](https://leetcode.com/problems/number-of-connected-components-in-an-undirected-graph/)
- [Number of Islands (LC 200)](https://leetcode.com/problems/number-of-islands/) — same idea on a grid

## Variation: the graph is implicit (grids and states)

**What we tweak:** the representation. The node is not an integer index into `g`; it is a coordinate or a configuration, and neighbors are *computed* instead of stored.

A grid is a graph where each cell `(r,c)` is a node and its neighbors are the in-bounds, walkable adjacent cells. You never build an adjacency list — you generate neighbors on demand. The traversal loop is byte-for-byte the same; only `for _, v := range g[u]` is replaced by a neighbor generator.

```go
var dirs = [4][2]int{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}

func bfsGrid(grid [][]byte, sr, sc int) {
    rows, cols := len(grid), len(grid[0])
    seen := make([][]bool, rows)
    for i := range seen {
        seen[i] = make([]bool, cols)
    }

    seen[sr][sc] = true
    type cell struct{ r, c int }
    queue := []cell{{sr, sc}}

    for len(queue) > 0 {
        cur := queue[0]
        queue = queue[1:]
        for _, d := range dirs { // neighbors computed, not stored
            nr, nc := cur.r+d[0], cur.c+d[1]
            if nr < 0 || nr >= rows || nc < 0 || nc >= cols {
                continue
            }
            if seen[nr][nc] || grid[nr][nc] == '#' {
                continue
            }
            seen[nr][nc] = true
            queue = append(queue, cell{nr, nc})
        }
    }
}
```

The diff from the integer-node BFS is only the neighbor step:

```diff
- for _, v := range g[u] {
-     if !seen[v] {
+ for _, d := range dirs {
+     nr, nc := cur.r+d[0], cur.c+d[1]
+     if inBounds(nr, nc) && !seen[nr][nc] && grid[nr][nc] != '#' {
```

The same trick covers state-space search, where a "node" is a board configuration, a lock combination, or a tuple of positions, and an "edge" is a legal move. Once you can write `neighbors(state)`, BFS and DFS apply unchanged.

- [Number of Islands (LC 200)](https://leetcode.com/problems/number-of-islands/)
- [Flood Fill (LC 733)](https://leetcode.com/problems/flood-fill/)
- [Open the Lock (LC 752)](https://leetcode.com/problems/open-the-lock/) — node = 4-digit string
- [Word Ladder (LC 127)](https://leetcode.com/problems/word-ladder/) — node = word, edge = one-letter change

## Problem Set: Code

### Number of Islands

> **Problem statement**
>
> Given an `m x n` grid of `'1'` (land) and `'0'` (water), count the islands. An island is land connected 4-directionally.

Each island is one connected component of the implicit grid graph. Sink every cell of an island the first time you touch it so it is never recounted.

```go
func numIslands(grid [][]byte) int {
    rows, cols := len(grid), len(grid[0])
    var sink func(r, c int)
    sink = func(r, c int) {
        if r < 0 || r >= rows || c < 0 || c >= cols || grid[r][c] != '1' {
            return
        }
        grid[r][c] = '0' // mark visited in place
        sink(r+1, c)
        sink(r-1, c)
        sink(r, c+1)
        sink(r, c-1)
    }

    count := 0
    for r := 0; r < rows; r++ {
        for c := 0; c < cols; c++ {
            if grid[r][c] == '1' {
                count++
                sink(r, c)
            }
        }
    }
    return count
}
```

### Rotting Oranges

> **Problem statement**
>
> In a grid, `2` is a rotten orange, `1` is fresh, `0` is empty. Each minute, a fresh orange adjacent to a rotten one rots. Return the minutes until none are fresh, or `-1` if impossible.

This is layer-batched BFS with **many sources** (every rotten orange starts at distance 0). The layer count is the answer. Multi-source BFS is treated in full in Part 3; here it is the natural consequence of seeding the queue with more than one node.

```go
func orangesRotting(grid [][]int) int {
    rows, cols := len(grid), len(grid[0])
    type cell struct{ r, c int }
    var queue []cell
    fresh := 0

    for r := 0; r < rows; r++ {
        for c := 0; c < cols; c++ {
            switch grid[r][c] {
            case 2:
                queue = append(queue, cell{r, c}) // every rotten orange is a source
            case 1:
                fresh++
            }
        }
    }

    dirs := [4][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}
    minutes := 0
    for len(queue) > 0 && fresh > 0 {
        size := len(queue)
        for i := 0; i < size; i++ {
            cur := queue[0]
            queue = queue[1:]
            for _, d := range dirs {
                nr, nc := cur.r+d[0], cur.c+d[1]
                if nr < 0 || nr >= rows || nc < 0 || nc >= cols || grid[nr][nc] != 1 {
                    continue
                }
                grid[nr][nc] = 2
                fresh--
                queue = append(queue, cell{nr, nc})
            }
        }
        minutes++ // one layer = one minute
    }

    if fresh > 0 {
        return -1
    }
    return minutes
}
```

**Where did `seen` go?** This solution never allocates a `seen` array, yet the traversal invariant still holds. The trick: the grid *is* the `seen` array. The skeleton needs `seen` only to guarantee "once a node leaves `unseen`, it never returns," so each cell is enqueued exactly once. Here the cell's own value carries that state:

```text
grid[r][c] == 1  -> unseen      (a fresh orange, still enqueueable)
grid[r][c] == 2  -> seen/done   (rotten: source or just-rotted)
grid[r][c] == 0  -> not a node  (empty cell, never a candidate)
```

The line `grid[nr][nc] = 2` is doing exactly what `seen[v] = true` does in the integer-node BFS, and the guard `grid[nr][nc] != 1` is exactly the `if !seen[v]` check. A fresh cell flips to `2` the instant it is enqueued, so the `!= 1` test rejects it forever after — no cell is ever enqueued twice. A separate `seen` would just restate what the grid already records.

The general move:

```text
explicit:  seen []bool        + enqueue when !seen[v]
in-place:  reuse a cell value + enqueue when value == "unvisited sentinel"
```

Fold `seen` into the input when you may mutate it *and* a value already means "not yet processed" (`numIslands` above sinks land with `grid[r][c] = '0'`; `bfsDist` in Part 3 uses `dist[v] == -1` as both the distance and the visited check). Keep a separate `seen` when the input must survive unchanged, or when you still need the original value after visiting.

### Clone Graph

> **Problem statement**
>
> Given a reference to a node in a connected undirected graph, return a deep copy.

The copy is built during a normal traversal. The `seen` set becomes a map from original node to its clone, which doubles as the cycle guard.

```go
type Node struct {
    Val       int
    Neighbors []*Node
}

func cloneGraph(node *Node) *Node {
    if node == nil {
        return nil
    }
    clones := map[*Node]*Node{}

    var dfs func(*Node) *Node
    dfs = func(cur *Node) *Node {
        if c, ok := clones[cur]; ok {
            return c // already cloned: this is the visited check
        }
        copy := &Node{Val: cur.Val}
        clones[cur] = copy // record before recursing, so cycles terminate
        for _, nb := range cur.Neighbors {
            copy.Neighbors = append(copy.Neighbors, dfs(nb))
        }
        return copy
    }
    return dfs(node)
}
```

## Decision Summary

| If the problem says... | Think... |
| --- | --- |
| can I reach / is it connected | any traversal, BFS or DFS |
| fewest steps / minimum moves | BFS, read the layer number |
| explore deeply, enter/leave work | DFS, pre-order and post-order |
| count groups / islands / provinces | traversal from every unseen node |
| grid / lock / word / board | implicit graph, write `neighbors(state)` |
| multiple starting points | seed the BFS queue with all of them |

The frontier's data structure is the algorithm. A queue gives you layers; a stack gives you depth. The next part keeps the stack and reads it two different ways.
