# Part 1: Traversal

## 1. Storing a graph

A graph is a set of nodes joined by edges. An undirected edge `u – v` can be walked both ways. A directed edge `u → v` goes from `u` to `v` only. Part 3 adds a cost to each edge.

Problems usually give you `n` and a list of edges, with nodes numbered `0` to `n-1`. Before you can walk anything you need the answer to "who are the neighbors of `u`?" in `O(1)`, so the first step is to turn the edge list into an adjacency list: `g[u]` is the slice of `u`'s neighbors.

```go
func buildGraph(n int, edges [][]int) [][]int {
	g := make([][]int, n)
	for _, e := range edges {
		u, v := e[0], e[1]
		g[u] = append(g[u], v)
		g[v] = append(g[v], u) // undirected: v can reach u too
	}
	return g
}
```

![Seven nodes, six edges, and the adjacency list built from them](assets/traversal/graph-and-list.svg)

This graph is the running example for the whole part. Nodes 5 and 6 are not connected to the rest, which matters in section 8.

For a directed graph, drop the second append:

```diff
  g[u] = append(g[u], v)
- g[v] = append(g[v], u) // undirected: v can reach u too
```

Other inputs you will meet:

| Form | Looks like | Neighbors of `u` cost | Seen in |
| --- | --- | --- | --- |
| Adjacency list | `g[u] = [1, 2]` | `O(deg u)` | most problems |
| Adjacency matrix | `m[u][v] == 1` | `O(n)`, a whole row | LC 547 (section 8), Floyd-Warshall |
| Edge list | `[[u, v, w], ...]` | `O(E)` | Kruskal, Bellman-Ford |
| Implicit | a grid, a lock, a word | computed on the fly | sections 9 to 11 |

## 2. Walking a graph

**Problem ([LC 1971 Find if Path Exists in Graph](https://leetcode.com/problems/find-if-path-exists-in-graph/)):** given an undirected graph, is there a path from `source` to `destination`?

```text
Input:  n = 6, edges = [[0,1],[0,2],[3,5],[5,4],[4,3]], source = 0, destination = 5
Output: false        (0, 1, 2 and 3, 4, 5 are separate groups)
```

By hand, you would start at `source` and keep a to-do list of nodes you have found but not yet looked around. Take one node off the list, look at its neighbors, and add each neighbor you have not seen before. When the list runs out, you have found everything reachable. Mark a node as seen the moment you add it, so no node goes on the list twice.

That to-do list is called the frontier. Here it is a slice used as a stack: `append` pushes, and cutting the last element pops.

```go
func validPath(n int, edges [][]int, source, destination int) bool {
	g := buildGraph(n, edges)
	seen := make([]bool, n)
	seen[source] = true
	stack := []int{source}
	for len(stack) > 0 {
		u := stack[len(stack)-1]
		stack = stack[:len(stack)-1]
		if u == destination {
			return true
		}
		for _, v := range g[u] {
			if !seen[v] {
				seen[v] = true // mark on push
				stack = append(stack, v)
			}
		}
	}
	return false
}
```

![The stack and the seen set after each pop, starting from node 0](assets/traversal/reach-trace.svg)

Each node is pushed once and popped once. Popping `u` scans `g[u]`, which has `deg(u)` entries, and the degrees of all nodes add up to `2E` (every undirected edge is listed at both ends). So the whole walk is `O(V + E)`, and `seen` adds `O(V)` space.

> [!WARNING]
> Mark `seen[v]` when you push `v`, not when you pop it. If you mark on pop, a node with many already-found neighbors gets pushed once per neighbor before it is ever popped. The answer is still right here, but the stack can grow to `O(E)`.

The only choice this loop leaves open is which node to take from the frontier next. Taking the newest and taking the oldest visit the same nodes, in very different orders, and each order answers different questions. The next two sections take them in turn.

## 3. Depth-first search

Section 2's loop always takes the newest node off the stack, so it keeps moving away from the start and only comes back when it runs out of new nodes. Written with recursion, that walk is depth-first search (DFS), and recursion shows you something the slice stack hides.

**What we tweak:** section 2's slice stack becomes Go's call stack. Pushing `v` becomes calling `dfs(v)`, and the call returns only after everything it leads to has been explored. That return gives each node a second moment: `u` is finished.

```diff
- seen[v] = true
- stack = append(stack, v)
+ dfs(g, v, seen) // returns when everything reachable through v is done
```

```go
func dfs(g [][]int, u int, seen []bool) {
	seen[u] = true
	// arrive: first time at u
	for _, v := range g[u] {
		if !seen[v] {
			dfs(g, v, seen)
		}
	}
	// finish: every node reachable through u is done
}
```

![Arrive and finish times for a DFS from node 0](assets/traversal/dfs-enter-leave.svg)

On the running example, the walk goes 0, 1, 3, 2. Node 2's neighbors 0 and 3 are both seen, so 2 finishes first. Back at 3 it goes on to 4, which finishes, then 3 finishes, then 1, then 0. The edge `0 – 2` is never walked, because 2 was reached through 3 first.

This shape gives DFS three properties, and every DFS algorithm in the later parts uses one of them.

The calls that have not returned yet are exactly the path from the start to the current node. When 2 is being explored, the open calls are 0, 1, 3, 2. So an edge from the current node to a node whose call is still open leads back up this path and closes a cycle. [Part 2](02-ordering-and-cycles.md) detects cycles this way.

When `dfs(u)` returns, every node reachable from `u` is finished. Code placed after the loop can use results from all of them. Recording nodes as they finish gives a dependency order in Part 2, and comparing how far each part of the tree can climb back up gives bridges in [Part 4](04-connectivity-mst.md).

DFS finishes one branch completely before starting the next. If you clear `seen[u]` in the finish slot, a node can be visited again through a different path, and the walk tries every path from the start. That is backtracking, and it costs exponential time.

> [!NOTE]
> Section 2's slice stack pops `u` before visiting any of `u`'s neighbors, so nothing tells you when they are all done. It has no finish moment, and nodes marked on push are not the current path either. The workaround pushes each node twice, once for "arrive" and once underneath for "finish". Recursion does this for you, so use recursion whenever you need the finish moment or the current path.

> [!TIP]
> Deep recursion is safe in Go. Goroutine stacks grow on demand up to 1 GB, and a DFS down a 1,000,000-node chain used about 128 MB of stack when tested for this note. Switch to a slice stack only if memory is tight.

## 4. Breadth-first search

**Problem:** in the running example, how many edges is each node from node 0?

```text
Input:  the graph from section 1, src = 0
Output: dist = [0, 1, 1, 2, 3, -1, -1]      (-1 means unreachable)
```

**What we tweak:** section 2's loop takes the newest node. Take the oldest instead, from the front of a queue, and the walk spreads out evenly from the start instead of running down one path. Then a `dist` slice replaces `seen`: `-1` means unseen, and a neighbor found from `u` is one edge further than `u`.

```diff
- u := stack[len(stack)-1]
- stack = stack[:len(stack)-1]
+ u := queue[0]
+ queue = queue[1:]
  for _, v := range g[u] {
-     if !seen[v] {
-         seen[v] = true
-         stack = append(stack, v)
+     if dist[v] == -1 {
+         dist[v] = dist[u] + 1
+         queue = append(queue, v)
```

```go
func bfsDist(g [][]int, src int) []int {
	dist := make([]int, len(g))
	for i := range dist {
		dist[i] = -1
	}
	dist[src] = 0
	queue := []int{src}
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

This is breadth-first search (BFS). Why is the first `dist[v]` it writes the smallest possible? The queue always holds some nodes at distance `d` followed by some at distance `d + 1`, and nothing else. Popping a `d` node pushes only `d + 1` nodes, at the back. So every distance-1 node leaves the queue before any distance-2 node, and the first time `v` is reached, it is reached by a shortest path.

![BFS from node 0 reaches the nodes in layers of equal distance](assets/traversal/bfs-layers.svg)

BFS gives you nodes in order of their distance from the start, which the later parts use in three ways:

- Fewest edges, fewest moves, fewest steps: the first time you reach the target is the answer.
- Nearest of many starting points: put all of them in the queue first ([Part 3, section 1](03-shortest-paths.md)).
- Rounds: when something spreads one step per minute, the round number is the layer number.

For rounds, process the queue one layer at a time. Take `len(queue)` at the top of the round, and everything in that snapshot is at the same distance.

:: tab dist slice
```go
dist[src] = 0
queue := []int{src}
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
```

:: tab One layer per round
```go
seen[src] = true
queue := []int{src}
for round := 0; len(queue) > 0; round++ {
	size := len(queue) // every node in the queue now is `round` edges away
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
}
```

## 5. Why DFS does not find shortest paths

**Problem:** in a square with edges `0 – 1`, `1 – 2`, `2 – 3` and `3 – 0`, how many edges is node 3 from node 0?

```text
Input:  g[0] = [1, 3], start = 0
Output: 1
```

BFS gets this right: 1 and 3 both enter the queue from 0 with distance 1. DFS goes from 0 to 1, from 1 to 2, from 2 to 3, and marks 3 at depth 3. When it comes back to 0 and looks at the edge `0 – 3`, node 3 is already seen, so the one-edge path is never used.

![On the square, DFS reaches node 3 at depth 3 while BFS reaches it at distance 1](assets/traversal/dfs-vs-bfs.svg)

The depth at which DFS first reaches a node depends only on the order of the adjacency lists. To guarantee the shortest path, DFS would have to unmark nodes and try every path, which is exponential. BFS finds it in `O(V + E)` because its queue hands out nodes in order of distance.

There is one case where DFS depth is correct: a tree, where every node has exactly one path from the root.

It fails the other way too. BFS has no finish moment: when `u` leaves the queue, the nodes past it have only just been queued. And the queue is not a path, so a seen neighbor in BFS may be on another branch entirely. Questions about the current path or about completion, like a cycle in a directed graph or an order where every task follows its prerequisites, need DFS. Part 2 shows one exception: a dependency order can also be built with a queue, by counting prerequisites instead of watching finish times.

The two also use memory differently. DFS holds the current path, which on a long chain is every node. BFS holds a whole layer, which on a star (one center joined to everything) is every node but one.

## 6. Choosing between DFS and BFS

| The question | Use | Why |
| --- | --- | --- |
| can `a` reach `b`, is it connected, how many groups | either | only the set of reached nodes matters |
| fewest edges, fewest moves, nearest | BFS | the queue hands out nodes in distance order |
| after how many rounds or minutes | BFS, one layer per round | a round is a layer |
| a cycle in a directed graph | DFS | needs the current path |
| order tasks after their prerequisites | DFS or BFS | DFS records finishes; BFS counts prerequisites (Part 2) |
| bridges, strongly connected groups | DFS | needs the finish moment |
| every path, every arrangement | DFS with backtracking | tries one branch completely at a time |
| split into two groups with no edge inside a group | either | the groups are forced whatever the order |

Both are `O(V + E)` time and `O(V)` space.

## 7. What the later parts change

Every algorithm in Parts 2 to 4 keeps one of these two loops and changes one thing. Each change exists because the plain loop gives a wrong answer, or takes too long, on some input. Union-find and Floyd-Warshall are not traversals, and the map shows them apart.

![Every later algorithm, placed under the loop it changes](assets/traversal/algorithm-map.svg)

| Algorithm | Changes | What goes wrong without the change |
| --- | --- | --- |
| cycle check with a parent ([P2 §1](02-ordering-and-cycles.md)) | DFS passes the parent down | an undirected edge is seen from both ends and looks like a cycle |
| three colors ([P2 §2](02-ordering-and-cycles.md)) | seen becomes white, gray, black | in a directed graph, a node finished on another branch looks like a cycle |
| order by finish time ([P2 §3](02-ordering-and-cycles.md)) | record each node when it finishes | arrive order puts a task before its prerequisites |
| Kahn's algorithm ([P2 §4](02-ordering-and-cycles.md)) | BFS enqueues at zero unmet prerequisites | BFS on its own reaches a task before its prerequisites are done |
| two-coloring ([P2 §7](02-ordering-and-cycles.md)) | BFS stores `dist mod 2` | a plain walk does not check the groups |
| Euler path ([P2 §9](02-ordering-and-cycles.md)) | DFS uses each edge once, records on finish | taking the smallest next stop can reach a dead end early |
| many sources ([P3 §1](03-shortest-paths.md)) | queue starts with every source | one BFS per source repeats the work |
| both ends ([P3 §3](03-shortest-paths.md)) | two frontiers that meet | one search on a long path visits about `b^d` nodes |
| 0-1 BFS ([P3 §4](03-shortest-paths.md)) | deque: cost 0 to the front, 1 to the back | BFS counts every edge as 1 |
| Dijkstra ([P3 §5](03-shortest-paths.md)) | min-heap by distance | with other costs, a deque no longer keeps distance order |
| Bellman-Ford ([P3 §7](03-shortest-paths.md)) | relax every edge `V - 1` times | a negative edge can lower a node Dijkstra already treated as final |
| at most `k` edges ([P3 §8](03-shortest-paths.md)) | `k + 1` rounds, each reading a copy | Dijkstra keeps only the cheapest arrival, not the one with fewer stops |
| budget in the state ([P3 §9](03-shortest-paths.md)) | node becomes `(place, budget left)` | seen blocks a second arrival that has more budget left |
| Floyd-Warshall ([P3 §10](03-shortest-paths.md)) | not a traversal: a table over all pairs | one Dijkstra per node is longer to write for small `n` |
| union-find ([P4 §1](04-connectivity-mst.md)) | not a traversal: groups with a root each | a DFS per new edge costs `O(V)` each time |
| Kruskal ([P4 §5](04-connectivity-mst.md)) | union-find over edges sorted by cost | a traversal ignores costs |
| Prim ([P4 §6](04-connectivity-mst.md)) | Dijkstra keyed by one edge, not a path | Dijkstra minimizes paths from one node, not total edge cost |
| bridges, cut nodes ([P4 §7](04-connectivity-mst.md)) | DFS records `disc` and `low` | removing each edge and re-walking costs `O(E × (V + E))` |
| strongly connected groups ([P4 §9](04-connectivity-mst.md)) | low-link DFS plus a stack | a walk from every node costs `O(V × (V + E))` |

The rest of this part uses the two loops as they are.

## 8. Counting components

**Problem ([LC 547 Number of Provinces](https://leetcode.com/problems/number-of-provinces/)):** `isConnected[i][j] == 1` means cities `i` and `j` are directly connected. A province is a group of cities connected directly or through others. Count the provinces.

```text
Input:  isConnected = [[1,1,0],[1,1,0],[0,0,1]]
Output: 2          (cities 0 and 1, then city 2 alone)
```

Only the set of reached cities matters, so either walk works (section 6). DFS is shorter to write. One DFS finds everything connected to its start and nothing else. To cover the whole graph, loop over every node and start a new DFS from each one that is still unseen. Each start is a new province: if the node were connected to an earlier start, that earlier DFS would have marked it.

**What we tweak:** section 3's `dfs` read neighbors from `g[u]`. The input here is an adjacency matrix, so the neighbors of `u` are the columns `v` where `isConnected[u][v] == 1`. The outer loop counts how many times a new DFS starts.

```diff
- for _, v := range g[u] {
-     if !seen[v] {
+ for v := 0; v < n; v++ {
+     if isConnected[u][v] == 1 && !seen[v] {
```

```go
func findCircleNum(isConnected [][]int) int {
	n := len(isConnected)
	seen := make([]bool, n)
	var dfs func(u int)
	dfs = func(u int) {
		seen[u] = true
		for v := 0; v < n; v++ {
			if isConnected[u][v] == 1 && !seen[v] {
				dfs(v)
			}
		}
	}
	provinces := 0
	for s := 0; s < n; s++ {
		if !seen[s] {
			provinces++ // s was not reached by any earlier DFS
			dfs(s)
		}
	}
	return provinces
}
```

Scanning a matrix row costs `O(n)` per node, so this is `O(n²)`, which is also the size of the input.

On the running example, the loop starts at 0 and reaches 0 to 4, skips them, and starts again at 5. Two components.

## 9. Grids as graphs

**Problem ([LC 200 Number of Islands](https://leetcode.com/problems/number-of-islands/)):** in a grid of `'1'` (land) and `'0'` (water), count the islands. Land cells connect up, down, left and right.

```text
Input:  grid = [["1","1","0","0","0"],
                ["1","1","0","0","0"],
                ["0","0","1","0","0"],
                ["0","0","0","1","1"]]
Output: 3
```

Each land cell is a node, and its neighbors are the land cells next to it. You never build `g`. You compute the four neighbors when you need them.

**What we tweak:** this is section 8 again, counting how many times a new DFS starts, on a different graph. Two things change. The neighbor loop over `g[u]` becomes four calls, one per direction, and each call checks the bounds itself. And instead of a separate `seen`, the DFS overwrites visited land with `'0'`, so a visited cell no longer looks like land.

```diff
- seen[u] = true
- for _, v := range g[u] {
-     if !seen[v] { dfs(v) }
- }
+ if r < 0 || r >= rows || c < 0 || c >= cols || grid[r][c] != '1' {
+     return
+ }
+ grid[r][c] = '0' // visited
+ sink(r+1, c); sink(r-1, c); sink(r, c+1); sink(r, c-1)
```

```go
func numIslands(grid [][]byte) int {
	rows, cols := len(grid), len(grid[0])
	var sink func(r, c int)
	sink = func(r, c int) {
		if r < 0 || r >= rows || c < 0 || c >= cols || grid[r][c] != '1' {
			return
		}
		grid[r][c] = '0' // visited
		sink(r+1, c)
		sink(r-1, c)
		sink(r, c+1)
		sink(r, c-1)
	}
	islands := 0
	for r := 0; r < rows; r++ {
		for c := 0; c < cols; c++ {
			if grid[r][c] == '1' {
				islands++
				sink(r, c)
			}
		}
	}
	return islands
}
```

![The scan meets each island at its first cell and sinks the whole island](assets/traversal/islands.svg)

> [!TIP]
> Overwriting the input is fine when the problem allows it and a value already means "not visited". If the grid must stay unchanged, keep a `seen [][]bool` of the same shape instead. Each row needs its own `make`.

[LC 733 Flood Fill](https://leetcode.com/problems/flood-fill/) is the same `sink`, starting from one cell and writing the new color instead of `'0'`:

```text
Input:  image = [[1,1,1],[1,1,0],[1,0,1]], sr = 1, sc = 1, color = 2
Output: [[2,2,2],[2,2,0],[2,0,1]]
```

## 10. Shortest path in a grid

**Problem ([LC 1091 Shortest Path in Binary Matrix](https://leetcode.com/problems/shortest-path-in-binary-matrix/)):** in an `n x n` grid of `0` (open) and `1` (blocked), return the number of cells on the shortest path from the top-left to the bottom-right. Moves go in all 8 directions. Return `-1` if there is no path.

```text
Input:  grid = [[0,0,0],
                [1,1,0],
                [1,1,0]]
Output: 4          ((0,0) → (0,1) → (1,2) → (2,2))
```

"Shortest" with every move costing the same means BFS, for the reason in section 5.

**What we tweak:** section 4's `bfsDist` on the grid. The neighbor loop becomes the 8 directions with a bounds check, as in section 9. The distance counts cells, not edges, so the start gets `1`, and `0` can mean "unseen" because no reached cell has distance 0. The loop also returns as soon as it pops the target, since BFS has already found its shortest distance.

```diff
- dist[src] = 0
+ dist[0][0] = 1 // the path length counts cells
  ...
- for _, v := range g[u] {
-     if dist[v] == -1 {
+ for dr := -1; dr <= 1; dr++ {
+     for dc := -1; dc <= 1; dc++ {
+         nr, nc := cur.r+dr, cur.c+dc
+         if inBounds && grid[nr][nc] == 0 && dist[nr][nc] == 0 {
```

```go
func shortestPathBinaryMatrix(grid [][]int) int {
	n := len(grid)
	if grid[0][0] == 1 || grid[n-1][n-1] == 1 {
		return -1
	}
	dist := make([][]int, n)
	for r := range dist {
		dist[r] = make([]int, n)
	}
	dist[0][0] = 1
	type cell struct{ r, c int }
	queue := []cell{{0, 0}}
	for len(queue) > 0 {
		cur := queue[0]
		queue = queue[1:]
		if cur.r == n-1 && cur.c == n-1 {
			return dist[cur.r][cur.c]
		}
		for dr := -1; dr <= 1; dr++ {
			for dc := -1; dc <= 1; dc++ {
				nr, nc := cur.r+dr, cur.c+dc
				if nr < 0 || nr >= n || nc < 0 || nc >= n {
					continue
				}
				if grid[nr][nc] == 1 || dist[nr][nc] != 0 {
					continue // blocked, or already reached
				}
				dist[nr][nc] = dist[cur.r][cur.c] + 1
				queue = append(queue, cell{nr, nc})
			}
		}
	}
	return -1
}
```

`dr = 0, dc = 0` gives the cell itself, which is already reached, so the `dist != 0` check skips it.

> [!CAUTION]
> Check that the start and the target are open before the loop. If the start is blocked, the loop would still start from it and could return a path.

## 11. States as nodes

**Problem ([LC 752 Open the Lock](https://leetcode.com/problems/open-the-lock/)):** a lock has 4 wheels of digits `0` to `9`, starting at `"0000"`. One move turns one wheel one step up or down, and `9` wraps to `0`. Some combinations are dead ends that jam the lock. Return the fewest moves to reach `target`, or `-1`.

```text
Input:  deadends = ["0201","0101","0102","1212","2002"], target = "0202"
Output: 6          ("0000" → "1000" → "1100" → "1200" → "1201" → "1202" → "0202")
```

There is no graph in the input, but there is one: each combination is a node, and each move is an edge. Every combination has 8 neighbors, two per wheel. Fewest moves means BFS.

**What we tweak:** section 4's `bfsDist` with a string as the node. `dist` becomes a `map[string]int`, where a missing key means unseen. The neighbor loop builds the 8 next combinations. A dead end is treated like a blocked cell in section 10: never enqueued.

```go
func openLock(deadends []string, target string) int {
	dead := map[string]bool{}
	for _, d := range deadends {
		dead[d] = true
	}
	if dead["0000"] {
		return -1
	}
	dist := map[string]int{"0000": 0}
	queue := []string{"0000"}
	for len(queue) > 0 {
		cur := queue[0]
		queue = queue[1:]
		if cur == target {
			return dist[cur]
		}
		for i := 0; i < 4; i++ {
			for _, step := range []int{1, 9} { // +1, and -1 written as +9 mod 10
				b := []byte(cur)
				b[i] = byte((int(b[i]-'0')+step)%10) + '0'
				next := string(b)
				if _, ok := dist[next]; ok || dead[next] {
					continue
				}
				dist[next] = dist[cur] + 1
				queue = append(queue, next)
			}
		}
	}
	return -1
}
```

At most 10⁴ combinations exist, each with 8 edges, so the search is small no matter the input.

Whenever a problem asks for the fewest moves between configurations (a board, a word, a set of positions), write `neighbors(state)` and run this loop. [Word Ladder](03-shortest-paths.md) in Part 3 is the same shape with words as nodes.

## 12. Copying a graph

**Problem ([LC 133 Clone Graph](https://leetcode.com/problems/clone-graph/)):** given a node of a connected undirected graph, return a deep copy of the whole graph.

```text
Input:  adjList = [[2,4],[1,3],[2,4],[1,3]]     (node 1 links to 2 and 4, and so on)
Output: [[2,4],[1,3],[2,4],[1,3]]               (same shape, all new nodes)
```

**What we tweak:** section 3's `dfs` with `seen` replaced by a map from each original node to its copy. The map answers both questions at once: has this node been visited, and what is its copy? The copy goes into the map before the recursive calls, so when a cycle leads back to it, the lookup returns the copy instead of recursing forever.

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
	var dfs func(cur *Node) *Node
	dfs = func(cur *Node) *Node {
		if c, ok := clones[cur]; ok {
			return c // visited: reuse its copy
		}
		c := &Node{Val: cur.Val}
		clones[cur] = c // before recursing, so cycles stop here
		for _, nb := range cur.Neighbors {
			c.Neighbors = append(c.Neighbors, dfs(nb))
		}
		return c
	}
	return dfs(node)
}
```

## 13. Go pitfalls

- A recursive closure must be declared before it is assigned: `var dfs func(int)` on one line, then `dfs = func(u int) { ... }`. Writing `dfs := func...` fails to compile because `dfs` is not in scope inside its own body.
- `make([][]bool, rows)` gives `rows` nil slices. Each row needs its own `make([]bool, cols)`, or indexing panics.
- `queue = queue[1:]` does not free the popped elements right away. The old array is released when `append` grows the slice into a new one. That is fine in interviews. For very long-running queues, use a head index or a ring buffer.
- Store directions as `[4][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}`. An array literal is allocated once, and a typo in one pair is easier to spot.
- Iterating a `map` gives a random order. If a graph is stored as `map[int][]int` and the output order matters, sort the keys first.

## 14. Cheat sheet

| Problem says | Use | Section |
| --- | --- | --- |
| can `a` reach `b`, is it connected | any traversal with `seen` | 2 |
| need the current path or a "finished" moment | recursive DFS | 3 |
| fewest edges, fewest moves, minimum steps | BFS with `dist` | 4, 10, 11 |
| after how many rounds or minutes | BFS one layer per round | 4 |
| count groups, provinces, islands | a new DFS from every unseen node | 8, 9 |
| grid | 4 or 8 directions, bounds check | 9, 10 |
| configurations and moves | `neighbors(state)` plus BFS | 11 |
| copy a graph | DFS with an original-to-copy map | 12 |

```go
// the loop behind every section
seen[src] = true
frontier := []int{src}
for len(frontier) > 0 {
	u := pop(&frontier)       // stack: newest (DFS), queue: oldest (BFS)
	for _, v := range g[u] {
		if !seen[v] {
			seen[v] = true    // mark on push
			frontier = append(frontier, v)
		}
	}
}
```

## 15. Problem index

| Problem | Section | Idea |
| --- | --- | --- |
| [LC 1971 Find if Path Exists in Graph](https://leetcode.com/problems/find-if-path-exists-in-graph/) | 2 | stack walk from `source` |
| [LC 547 Number of Provinces](https://leetcode.com/problems/number-of-provinces/) | 8 | count DFS starts, matrix input |
| [LC 200 Number of Islands](https://leetcode.com/problems/number-of-islands/) | 9 | count DFS starts on a grid |
| [LC 733 Flood Fill](https://leetcode.com/problems/flood-fill/) | 9 | one grid DFS |
| [LC 1091 Shortest Path in Binary Matrix](https://leetcode.com/problems/shortest-path-in-binary-matrix/) | 10 | grid BFS, 8 directions |
| [LC 752 Open the Lock](https://leetcode.com/problems/open-the-lock/) | 11 | BFS over combinations |
| [LC 133 Clone Graph](https://leetcode.com/problems/clone-graph/) | 12 | DFS with an original-to-copy map |

Next: [Part 2, ordering and cycles](02-ordering-and-cycles.md).
