# Graphs

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn one traversal loop, then get each named graph algorithm by changing one part of it.

The series follows the same order as the [monotonic stack and queue](monotonic-stack-queue-recreated.md) note:

```text
definition -> invariant -> variation -> problem family -> code
```

A graph traversal keeps a **frontier** of nodes that have been found but not fully explored, and a **visited** marker so no node is processed twice. Every algorithm in this series is this loop:

```text
take the next node out of the frontier   (ordering rule)
look at its neighbors, decide what to record  (relaxation rule)
```

Change the **ordering rule** and the **relaxation rule**, and the loop becomes BFS, DFS, Dijkstra, 0-1 BFS, Prim, or a cycle detector. Nothing else changes.

![The traversal loop: frontier ordering + relaxation rule](assets/graph/traversal-spine.svg)

| Ordering rule (how `next` is chosen) | Relaxation rule (what is recorded) | Algorithm |
| --- | --- | --- |
| FIFO queue | first time seen sets distance | BFS |
| LIFO stack / recursion | enter / leave timestamps | DFS |
| deque, push front on 0-edge, back on 1-edge | `dist[v] = dist[u] + w` | 0-1 BFS |
| min-heap by `dist[u]` | `dist[v] = min(dist[v], dist[u]+w)` | Dijkstra |
| no ordering, relax every edge V−1 times | same relaxation, repeated | Bellman-Ford |
| min-heap by edge weight into the tree | keep cheapest edge crossing the cut | Prim |
| sort edges once, no frontier | union endpoints if not already joined | Kruskal |

If you know the loop, you don't need to memorize seven algorithms. You need the loop and the two rules that change.

## How the series is layered

Each part assumes the part before it. Read top to bottom the first time; jump by problem shape after that.

1. **[Part 1 — Traversal](graph-1-traversal.md)**
   The relation, the four representations, the universal traversal skeleton, BFS, DFS, connected components, and grids as implicit graphs. The other parts all change something in this file.

2. **[Part 2 — Ordering and Cycles](graph-2-ordering-and-cycles.md)**
   The same DFS, read differently: undirected and directed cycle detection, topological sort by post-order, Kahn's algorithm as the BFS dual, and bipartite 2-coloring.

3. **[Part 3 — Shortest Paths](graph-3-shortest-paths.md)**
   Generalize "first time seen" into a **relaxation** rule. BFS distance, multi-source BFS, 0-1 BFS, Dijkstra and its augmentations, Bellman-Ford, and Floyd-Warshall, ending in a decision table.

4. **[Part 4 — Connectivity and MST](graph-4-connectivity-mst.md)**
   A different invariant for "are these connected": union-find, then Kruskal and Prim as two ways to apply the cut property, then Tarjan's low-link for bridges, articulation points, and strongly connected components.

## Conventions used everywhere

- Nodes are integers `0..n-1`. The default representation is an adjacency list `g [][]int` (or `g [][]Edge` when weighted).
- `seen` / `visited` is a `[]bool` of length `n`. A node is marked the moment it enters the frontier, not when it leaves, unless a section says otherwise (the difference matters and is called out where it does).
- Store node ids in the frontier by default. Ids recover distance, parent, depth, and order; values rarely do.
- Each variation says **what we tweak** before the code, then shows a `diff` against the previous version, so you only have to read the lines that changed.
