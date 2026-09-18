# Start Here

Read the parts in order the first time. Each one builds on the loops in Part 1.

1. [Part 1: Traversal](01-traversal.md). How to store a graph, the walk every algorithm uses, DFS and BFS, what each one can and cannot answer, and a map of how every later algorithm changes one of them. Then components, grids, state spaces and copying a graph.
2. [Part 2: Ordering and Cycles](02-ordering-and-cycles.md). DFS's current path and finish moment put to work: cycles in undirected and directed graphs, topological order two ways, safe nodes, two-coloring, and using every edge once.
3. [Part 3: Shortest Paths](03-shortest-paths.md). BFS with many sources and from both ends, then edge costs: 0-1 BFS, Dijkstra, Bellman-Ford, a limit on edges, a budget in the state, and Floyd-Warshall.
4. [Part 4: Connectivity and Minimum Spanning Trees](04-connectivity-mst.md). Union-find, Kruskal and Prim, then bridges, articulation points and strongly connected components.

[Part 1, section 7](01-traversal.md) has the map of the whole series. Come back to it when a later algorithm seems to appear from nowhere.

Conventions used in every part:

- Nodes are numbered `0` to `n-1` unless a problem says otherwise. The graph is an adjacency list `g [][]int`, or `g [][]Edge` once edges have costs.
- A node is marked as seen when it is pushed, not when it is popped. Once edges have costs (Part 3, section 4 on), a node's distance can still improve after it is pushed, so `dist` and a relax test replace `seen`.
- Every problem has a LeetCode link and an example. All code is Go and was run against those examples.
