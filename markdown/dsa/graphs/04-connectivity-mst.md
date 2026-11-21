# Part 4: Connectivity and Minimum Spanning Trees

## 1. Union-find

**Problem ([LC 684 Redundant Connection](https://leetcode.com/problems/redundant-connection/)):** a tree with nodes `1` to `n` had one extra edge added. Given the edges in order, return an edge you can remove to get a tree back. If several work, return the one that appears last.

```text
Input:  edges = [[1,2],[1,3],[2,3]]
Output: [2,3]
```

Read the edges one by one. The first edge whose two ends are already connected closes the cycle, and since the graph has exactly one cycle, that edge is the last one on it in the input. So the question for each edge is: are `u` and `v` already connected?

A DFS per edge answers that in `O(n)`, making the whole thing `O(n²)`. Instead, keep the nodes in groups: two nodes are in the same group exactly when they are connected so far. Each group has one member chosen as its representative, called the root. Every node stores a `parent` pointer, and following the pointers from any node ends at its root, where `parent[root] == root`.

- `Find(x)` follows pointers from `x` up to the root.
- `Union(a, b)` finds both roots. If they differ, it points one root at the other, merging the groups, and returns `true`. If they are the same, `a` and `b` were already connected, and it returns `false`.

This structure is called union-find, or disjoint set union (DSU).

![Union-find on the LC 684 example 2 edges; the fourth edge finds both ends under the same root](assets/connectivity/dsu.svg)

Two small additions keep the pointer chains short:

- Union by size: point the root of the smaller group at the root of the larger one, so no chain grows more than `log n` long.
- Path compression: while `Find` walks up, it repoints each node to its grandparent, so later walks from those nodes are shorter.

With both, each operation costs `O(α(n))` on average, where `α` grows so slowly that it is below 5 for any input size you will ever see. Treat it as constant.

```go
type DSU struct {
	parent, size []int
}

func NewDSU(n int) *DSU {
	d := &DSU{parent: make([]int, n), size: make([]int, n)}
	for i := range d.parent {
		d.parent[i] = i // every node starts as its own group
		d.size[i] = 1
	}
	return d
}

func (d *DSU) Find(x int) int {
	for d.parent[x] != x {
		d.parent[x] = d.parent[d.parent[x]] // skip a level: path compression
		x = d.parent[x]
	}
	return x
}

func (d *DSU) Union(a, b int) bool {
	ra, rb := d.Find(a), d.Find(b)
	if ra == rb {
		return false // already connected
	}
	if d.size[ra] < d.size[rb] {
		ra, rb = rb, ra
	}
	d.parent[rb] = ra // smaller group goes under the larger
	d.size[ra] += d.size[rb]
	return true
}

func findRedundantConnection(edges [][]int) []int {
	d := NewDSU(len(edges) + 1) // n edges, nodes 1..n
	for _, e := range edges {
		if !d.Union(e[0], e[1]) {
			return e
		}
	}
	return nil
}
```

> [!NOTE]
> Union-find only merges. It cannot split a group or remove an edge. If edges get deleted, process them in reverse order as additions, or use a traversal.

## 2. Counting groups as you merge

**Problem ([LC 1319 Number of Operations to Make Network Connected](https://leetcode.com/problems/number-of-operations-to-make-network-connected/)):** `n` computers and a list of cables. You may unplug any cable and use it to connect two other computers. Return the fewest moves to connect every computer, or `-1` if it can't be done.

```text
Input:  n = 4, connections = [[0,1],[0,2],[1,2]]
Output: 1          (move cable 1-2 to connect computer 3)
```

Connecting `g` groups takes `g - 1` cables. Any cable whose `Union` returns `false` joins two computers that were already connected, so it is free to move. And `n` computers need at least `n - 1` cables, so with fewer the answer is `-1`. With at least `n - 1` cables there are always enough spare ones, so the answer is `g - 1`.

**What we tweak:** section 1 stopped at the first `Union` that returned `false`. Here the loop runs over every cable and counts groups instead: start at `n` and subtract 1 each time `Union` returns `true`, since each merge joins two groups into one.

```diff
  for _, e := range edges {
-     if !d.Union(e[0], e[1]) {
-         return e
+     if d.Union(e[0], e[1]) {
+         groups--
      }
  }
```

```go
func makeConnected(n int, connections [][]int) int {
	if len(connections) < n-1 {
		return -1
	}
	d := NewDSU(n)
	groups := n
	for _, c := range connections {
		if d.Union(c[0], c[1]) {
			groups--
		}
	}
	return groups - 1
}
```

[Part 1's LC 547 Number of Provinces](01-traversal.md) can be solved the same way: union every connected pair, and the answer is `groups`.

## 3. Merging by a shared key

**Problem ([LC 721 Accounts Merge](https://leetcode.com/problems/accounts-merge/)):** each account is a name followed by emails. Two accounts belong to the same person if they share any email. Merge them, and return each person's name followed by their emails in sorted order.

```text
Input:  accounts = [["John","johnsmith@mail.com","john_newyork@mail.com"],
                    ["John","johnsmith@mail.com","john00@mail.com"],
                    ["Mary","mary@mail.com"],
                    ["John","johnnybravo@mail.com"]]
Output: [["John","john00@mail.com","john_newyork@mail.com","johnsmith@mail.com"],
         ["Mary","mary@mail.com"],
         ["John","johnnybravo@mail.com"]]
```

The nodes are the accounts, numbered by their index. There is no edge list. Two accounts are connected when an email appears in both, so the edges come from a map `owner` from each email to the first account that listed it. When a later account lists the same email, union it with that owner.

**What we tweak:** section 2's loop over given edges becomes a loop over emails, where the map lookup produces the edge. After all unions, group the emails by the root of their owner.

```go
func accountsMerge(accounts [][]string) [][]string {
	d := NewDSU(len(accounts))
	owner := map[string]int{} // email -> first account that listed it
	for i, acc := range accounts {
		for _, email := range acc[1:] {
			if j, ok := owner[email]; ok {
				d.Union(i, j) // shared email: same person
			} else {
				owner[email] = i
			}
		}
	}
	byRoot := map[int][]string{}
	for email, i := range owner {
		r := d.Find(i)
		byRoot[r] = append(byRoot[r], email)
	}
	res := [][]string{}
	for r, emails := range byRoot {
		sort.Strings(emails)
		res = append(res, append([]string{accounts[r][0]}, emails...))
	}
	return res
}
```

Each email is visited once, and the sort costs `O(E log E)` for `E` emails in total. Accounts can come out in any order, which LeetCode accepts.

## 4. Union-find with ratios

**Problem ([LC 399 Evaluate Division](https://leetcode.com/problems/evaluate-division/)):** you are given equations like `a / b = 2.0`. Answer queries like `a / c`, or `-1.0` if the answer can't be determined.

```text
Input:  equations = [["a","b"],["b","c"]], values = [2.0,3.0],
        queries = [["a","c"],["b","a"],["a","e"],["a","a"],["x","x"]]
Output: [6.0, 0.5, -1.0, 1.0, -1.0]
```

Two variables can be compared only if equations connect them, so this is union-find on variable names. The groups alone are not enough, though. You also need each variable's value relative to its root. Store `ratio[x] = x / parent[x]`. Multiplying the ratios along the path from `x` to its root gives `x / root`. Then for two variables with the same root, `a / b = (a / root) / (b / root)`.

**What we tweak:** section 1's `DSU` with two changes. Nodes are strings, so `parent` becomes a map. And a `ratio` map travels with `parent`. `find` returns the root and `x / root`, and when path compression points `x` straight at the root, it also replaces `ratio[x]` with `x / root`. `union` sets the ratio on the root it moves so that the new equation holds.

```go
type RatioDSU struct {
	parent map[string]string
	ratio  map[string]float64 // ratio[x] = x / parent[x]
}

func (d *RatioDSU) add(x string) {
	if _, ok := d.parent[x]; !ok {
		d.parent[x] = x
		d.ratio[x] = 1
	}
}

// find returns x's root and x / root.
func (d *RatioDSU) find(x string) (string, float64) {
	if d.parent[x] == x {
		return x, 1
	}
	root, r := d.find(d.parent[x]) // r = parent / root
	d.parent[x] = root
	d.ratio[x] *= r // x/parent * parent/root = x/root
	return root, d.ratio[x]
}

// union records a / b = v.
func (d *RatioDSU) union(a, b string, v float64) {
	ra, wa := d.find(a) // wa = a / ra
	rb, wb := d.find(b) // wb = b / rb
	if ra == rb {
		return
	}
	d.parent[ra] = rb
	d.ratio[ra] = v * wb / wa // ra / rb
}

func calcEquation(equations [][]string, values []float64, queries [][]string) []float64 {
	d := &RatioDSU{parent: map[string]string{}, ratio: map[string]float64{}}
	for i, e := range equations {
		d.add(e[0])
		d.add(e[1])
		d.union(e[0], e[1], values[i])
	}
	res := make([]float64, len(queries))
	for i, q := range queries {
		_, okA := d.parent[q[0]]
		_, okB := d.parent[q[1]]
		if !okA || !okB {
			res[i] = -1 // a variable never seen in any equation
			continue
		}
		ra, wa := d.find(q[0])
		rb, wb := d.find(q[1])
		if ra != rb {
			res[i] = -1 // not connected
			continue
		}
		res[i] = wa / wb
	}
	return res
}
```

Where does `v * wb / wa` come from? `ra / rb = (a / wa) / (b / wb) = (a / b) × wb / wa = v × wb / wa`.

The same idea with `ratio` replaced by a 0 or 1 parity answers "are these two in the same group or opposite groups", which is two-coloring from [Part 2, section 7](02-ordering-and-cycles.md) done one edge at a time.

## 5. Minimum spanning tree: Kruskal

**Problem ([LC 1584 Min Cost to Connect All Points](https://leetcode.com/problems/min-cost-to-connect-all-points/)):** connecting two points costs their Manhattan distance, `|x1 - x2| + |y1 - y2|`. Return the minimum total cost to connect all points.

```text
Input:  points = [[0,0],[2,2],[3,10],[5,2],[7,0]]
Output: 20
```

The cheapest way to connect everything never contains a cycle, since you could drop the most expensive edge of the cycle and stay connected. So the answer is a tree touching every node, called a spanning tree, with the smallest total cost: the minimum spanning tree (MST).

Which edges belong in it? Split the nodes into any two sides. Some edge must cross the split, or the sides would be disconnected. The cheapest crossing edge is always safe to take: if a spanning tree used a different crossing edge instead, swapping in the cheaper one keeps it connected and lowers the cost. This is called the cut property.

Kruskal's algorithm applies it greedily. Sort all edges from cheapest to most expensive. Take an edge if its ends are in different groups. That edge is the cheapest one crossing between those two groups, so the cut property says it is safe.

![Kruskal on example 1: edges in cost order, taken when they join two groups](assets/connectivity/kruskal.svg)

**What we tweak:** section 1's loop over the edges, with the edges sorted by cost first. Section 1 wanted the edge where `Union` returns `false`. Here the answer sums the costs of the edges where it returns `true`. The loop stops once `n - 1` edges are taken, which is a spanning tree.

```diff
+ sort.Slice(edges, func(a, b int) bool { return edges[a][0] < edges[b][0] })
  for _, e := range edges {
-     if !d.Union(e[0], e[1]) {
-         return e
+     if d.Union(e[1], e[2]) {
+         total += e[0]
```

```go
func minCostConnectPoints(points [][]int) int {
	n := len(points)
	edges := [][3]int{} // {cost, i, j}
	for i := 0; i < n; i++ {
		for j := i + 1; j < n; j++ {
			w := abs(points[i][0]-points[j][0]) + abs(points[i][1]-points[j][1])
			edges = append(edges, [3]int{w, i, j})
		}
	}
	sort.Slice(edges, func(a, b int) bool { return edges[a][0] < edges[b][0] })
	d := NewDSU(n)
	total, used := 0, 0
	for _, e := range edges {
		if d.Union(e[1], e[2]) {
			total += e[0]
			used++
			if used == n-1 {
				break // spanning tree complete
			}
		}
	}
	return total
}

func abs(x int) int {
	if x < 0 {
		return -x
	}
	return x
}
```

The sort dominates: `O(E log E)`. Here every pair of points is an edge, so `E` is about `n² / 2`.

## 6. Minimum spanning tree: Prim

**Problem:** LC 1584 again, without building and sorting every edge.

Prim's algorithm grows one tree from a single node. At each step, the split is "nodes in the tree" against "everything else", and the cheapest edge crossing it is safe by the cut property. Take it, and the node at its far end joins the tree.

That is the loop from [Part 3's Dijkstra](03-shortest-paths.md): a min-heap, pop the cheapest, skip nodes already done. Only the key changes. Dijkstra keys a node by the whole path cost to reach it. Prim keys it by the one edge that would connect it to the tree.

**What we tweak:** Part 3's `dijkstra`. The pushed key becomes the edge weight `w` instead of `dist[u] + w`. The stale check becomes an `inTree` flag, set when a node is popped. The total adds up the key of each node as it joins. Every point connects to every other, so the neighbor loop runs over all points and computes the cost on the fly.

```diff
- if it.dist > dist[u] { continue }
+ if inTree[u] { continue }
+ inTree[u] = true
+ total += it.key
  ...
- heap.Push(h, Item{e.to, dist[u] + e.w}) // path cost from the source
+ heap.Push(h, Item{v, w})                // cost of the one connecting edge
```

```go
type Item struct{ node, key int }
type MinHeap []Item

func (h MinHeap) Len() int           { return len(h) }
func (h MinHeap) Less(i, j int) bool { return h[i].key < h[j].key }
func (h MinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)        { *h = append(*h, x.(Item)) }
func (h *MinHeap) Pop() any {
	old := *h
	it := old[len(old)-1]
	*h = old[:len(old)-1]
	return it
}

func minCostConnectPoints(points [][]int) int {
	n := len(points)
	inTree := make([]bool, n)
	h := &MinHeap{{0, 0}} // start from point 0 at cost 0
	total, added := 0, 0
	for added < n {
		it := heap.Pop(h).(Item)
		u := it.node
		if inTree[u] {
			continue // already joined through a cheaper edge
		}
		inTree[u] = true
		total += it.key
		added++
		for v := 0; v < n; v++ {
			if !inTree[v] {
				w := abs(points[u][0]-points[v][0]) + abs(points[u][1]-points[v][1])
				heap.Push(h, Item{v, w})
			}
		}
	}
	return total
}
```

Kruskal suits a sparse graph given as an edge list. Prim suits a graph given as an adjacency list, and a dense one like this.

> [!TIP]
> On a complete graph, Prim is fastest without a heap. Keep `best[v]`, the cheapest edge from the tree to each outside point, and each step scan it for the minimum. That is `O(n²)` total, against `O(n² log n)` for the heap versions.

## 7. Bridges

**Problem ([LC 1192 Critical Connections in a Network](https://leetcode.com/problems/critical-connections-in-a-network/)):** in a connected undirected network, a connection is critical if removing it disconnects some servers. Return all critical connections.

```text
Input:  n = 4, connections = [[0,1],[1,2],[2,0],[1,3]]
Output: [[1,3]]
```

An edge whose removal disconnects the graph is called a bridge. An edge on a cycle is never a bridge, because the rest of the cycle is another route.

The direct approach removes each edge in turn and runs Part 1's component count. That is one full walk per edge, `O(E × (V + E))`, too slow for LC 1192's `10⁵` connections. One DFS can find every bridge at once.

Run a DFS. [Part 2, section 8](02-ordering-and-cycles.md) showed that an undirected DFS has only two kinds of edges: tree edges, which the DFS walks, and back edges, which lead to a node above you on the current path. Take a tree edge `u → v`. Removing it cuts `v`'s part of the DFS tree off from `u`, unless some back edge leads from inside `v`'s part to `u` or higher.

To test that, number nodes in the order the DFS enters them: `disc[u]`. Then let `low[u]` be the smallest `disc` that `u`'s part of the tree can reach using one back edge. The tree edge `u → v` is a bridge exactly when `low[v] > disc[u]`: nothing below `v` reaches back to `u` or above.

On the example, the DFS enters 0, 1, 2 with `disc` 0, 1, 2. Node 2 has a back edge to 0, so `low[2] = 0`, and that value passes up to `low[1] = 0`. Node 3 is entered next with `disc[3] = 3` and has no back edge, so `low[3] = 3`. For the tree edge `1 → 3`, `low[3] = 3 > disc[1] = 1`, so it is a bridge. For `1 → 2`, `low[2] = 0` is not greater than `disc[1] = 1`, because the back edge `2 → 0` gives another route.

![disc and low for the LC 1192 example; low of 3 is greater than disc of 1, so 1-3 is a bridge](assets/connectivity/bridges.svg)

**What we tweak:** [Part 2's cycle DFS](02-ordering-and-cycles.md) with a parent, plus two slices. `disc` replaces `seen`, with `-1` meaning unseen. On a back edge, `low[u]` takes the neighbor's `disc`. After a child returns, `low[u]` takes the child's `low`, and that is where the bridge test goes.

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
	res := [][]int{}
	var dfs func(u, parent int)
	dfs = func(u, parent int) {
		disc[u] = timer
		low[u] = timer
		timer++
		for _, v := range g[u] {
			if v == parent {
				continue // the edge we came down
			}
			if disc[v] == -1 { // tree edge
				dfs(v, u)
				low[u] = min(low[u], low[v])
				if low[v] > disc[u] {
					res = append(res, []int{u, v}) // v's part can't reach u
				}
			} else { // back edge
				low[u] = min(low[u], disc[v])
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

One DFS, so `O(V + E)`. The same warning as Part 2 section 1 applies: skipping the parent by node misses a doubled edge, which is never a bridge. LC 1192 has no duplicate connections.

## 8. Articulation points

**Problem:** return every node whose removal, along with its edges, disconnects the graph. Such a node is an articulation point.

```text
Input:  n = 5, edges = [[0,1],[1,2],[2,0],[1,3],[3,4]]
Output: [1,3]
```

The reasoning from section 7 moves from edges to nodes. Removing `u` cuts off a child `v`'s part of the tree unless something in it reaches strictly above `u`. Reaching `u` itself no longer helps, because `u` is gone. So the test becomes `low[v] >= disc[u]`.

The DFS root is different, since there is nothing above it. The root is an articulation point exactly when it has two or more children in the DFS tree. If it had only one, removing it leaves that one part connected.

**What we tweak:** section 7's `dfs`. `>` becomes `>=`, the result marks the node `u` instead of the edge, and the test is skipped for the root. A `children` counter handles the root after the loop.

```diff
+ children := 0
  for _, v := range g[u] {
      ...
      if disc[v] == -1 {
+         children++
          dfs(v, u)
          low[u] = min(low[u], low[v])
-         if low[v] > disc[u] {
-             res = append(res, []int{u, v})
+         if parent != -1 && low[v] >= disc[u] {
+             isCut[u] = true
          }
  ...
+ if parent == -1 && children > 1 {
+     isCut[u] = true
+ }
```

```go
func articulationPoints(n int, edges [][]int) []int {
	g := make([][]int, n)
	for _, e := range edges {
		g[e[0]] = append(g[e[0]], e[1])
		g[e[1]] = append(g[e[1]], e[0])
	}
	disc := make([]int, n)
	low := make([]int, n)
	for i := range disc {
		disc[i] = -1
	}
	isCut := make([]bool, n)
	timer := 0
	var dfs func(u, parent int)
	dfs = func(u, parent int) {
		disc[u] = timer
		low[u] = timer
		timer++
		children := 0
		for _, v := range g[u] {
			if v == parent {
				continue
			}
			if disc[v] == -1 {
				children++
				dfs(v, u)
				low[u] = min(low[u], low[v])
				if parent != -1 && low[v] >= disc[u] {
					isCut[u] = true
				}
			} else {
				low[u] = min(low[u], disc[v])
			}
		}
		if parent == -1 && children > 1 {
			isCut[u] = true
		}
	}
	for s := 0; s < n; s++ {
		if disc[s] == -1 {
			dfs(s, -1)
		}
	}
	res := []int{}
	for u, c := range isCut {
		if c {
			res = append(res, u)
		}
	}
	return res
}
```

In the example, node 1 is cut off from 3 and 4 because `low[3] = disc[3] >= disc[1]`. Node 3 is cut off from 4 for the same reason. Nodes 0 and 2 sit on the cycle `0, 1, 2`, so removing either leaves the rest connected.

> [!CAUTION]
> Don't mark `u` inside the loop without the `parent != -1` guard. The root's children have no way above the root, so `low[v] >= disc[root]` is always true, and every root with a child would be marked.

## 9. Strongly connected components

**Problem:** in a directed graph, group the nodes so that within a group, every node can reach every other. Each group is a strongly connected component (SCC).

```text
Input:  n = 5, edges = [[0,1],[1,2],[2,0],[1,3],[3,4]]      (directed)
Output: [[4],[3],[2,1,0]]
```

Nodes on a common cycle, like 0, 1 and 2, are in one component. Node 3 is reachable from 1, but nothing leads back from 3, so it is alone.

Section 1's union-find can't help here: it treats every edge as two-way, so it would put all five nodes in one group. A walk from every node, recording who reaches whom, works but costs `O(V × (V + E))`.

Tarjan's algorithm finds all of them in one DFS with the `disc` and `low` from section 7. Push each node on a stack when the DFS enters it. When `u` finishes with `low[u] == disc[u]`, nothing below `u` reaches above it, so `u` is the first node entered in its component.

The nodes above `u` on the stack were all entered after `u`, from inside its subtree. Any of them that started a component of its own has already been popped. The ones left can each reach back to `u` (otherwise they would have been popped), and `u` reaches them through the tree. So they form `u`'s component: pop them all, down to and including `u`.

**What we tweak:** section 7's `dfs` for a directed graph. There is no parent to skip, because in a directed graph the reverse edge is not automatically there. An explicit stack and an `onStack` flag are added. `low` is updated only through edges to nodes still on the stack. A node already popped belongs to a finished component that cannot reach back. The bridge test is replaced by the pop when `low[u] == disc[u]`.

```go
func tarjanSCC(n int, edges [][]int) [][]int {
	g := make([][]int, n)
	for _, e := range edges {
		g[e[0]] = append(g[e[0]], e[1])
	}
	disc := make([]int, n)
	low := make([]int, n)
	for i := range disc {
		disc[i] = -1
	}
	onStack := make([]bool, n)
	stack := []int{}
	timer := 0
	sccs := [][]int{}
	var dfs func(u int)
	dfs = func(u int) {
		disc[u] = timer
		low[u] = timer
		timer++
		stack = append(stack, u)
		onStack[u] = true
		for _, v := range g[u] {
			if disc[v] == -1 {
				dfs(v)
				low[u] = min(low[u], low[v])
			} else if onStack[v] {
				low[u] = min(low[u], disc[v]) // v is in u's unfinished component
			}
		}
		if low[u] == disc[u] { // u is the first node of its component
			comp := []int{}
			for {
				w := stack[len(stack)-1]
				stack = stack[:len(stack)-1]
				onStack[w] = false
				comp = append(comp, w)
				if w == u {
					break
				}
			}
			sccs = append(sccs, comp)
		}
	}
	for s := 0; s < n; s++ {
		if disc[s] == -1 {
			dfs(s)
		}
	}
	return sccs
}
```

![Tarjan on the example: the stack pops 4, then 3, then 2, 1, 0 as one component](assets/connectivity/scc.svg)

Components come out in reverse topological order: a component is emitted only after every component it can reach.

If you replace each component with a single node, the result has no cycles, since a cycle would join its components into one. So any question about reachability in a directed graph with cycles reduces to the same question on a DAG, where Part 2 applies.

[LC 1557 Minimum Number of Vertices to Reach All Nodes](https://leetcode.com/problems/minimum-number-of-vertices-to-reach-all-nodes/) is the DAG case. A node with no incoming edge can't be reached from anywhere, so it must be picked. Every other node is reachable from one of those. The answer is the nodes with in-degree 0.

```text
Input:  n = 6, edges = [[0,1],[0,2],[2,5],[3,4],[4,2]]
Output: [0,3]
```

If the graph could have cycles, run Tarjan first and count the components with no incoming edge from another component.

> [!NOTE]
> Kosaraju's algorithm finds the same components with two plain DFS passes: one to record finish order, one on the reversed graph in reverse finish order. It is easier to prove correct, but it needs the reversed graph. Tarjan's single pass is what most interview answers use.

## 10. Go pitfalls

- `NewDSU(len(edges) + 1)` in LC 684 sizes for nodes numbered from 1. Using `n` for 1-indexed nodes causes an index-out-of-range panic on node `n`.
- `Find` with path compression changes `parent`. Don't loop over `d.parent` expecting roots. Call `Find` on each node.
- Go 1.21 added the built-in `min` and `max`. On older versions, define them, or `min(low[u], low[v])` fails to compile.
- `sort.Slice` on `[][3]int` compares arrays by the field you pick. Sorting `[]int` slices of edges works the same, but each edge is its own allocation, so `[3]int` is cheaper.
- For string-keyed union-find, check that a key exists before calling `find`. A missing key returns `""` from the map, and `d.parent[""] == ""` makes it look like its own root.

## 11. Cheat sheet

| Problem says | Use | Section |
| --- | --- | --- |
| edges arrive one by one, "already connected?" | union-find | 1 |
| number of groups after merging | `n` minus successful unions | 2 |
| records sharing a key are the same entity | union-find over a key-to-owner map | 3 |
| consistent ratios or parities across merges | union-find with a value per node | 4 |
| cheapest way to connect everything, edge list | Kruskal | 5 |
| same, adjacency list or dense graph | Prim | 6 |
| edge whose removal disconnects | bridges: `low[v] > disc[u]` | 7 |
| node whose removal disconnects | articulation points: `low[v] >= disc[u]`, root rule | 8 |
| mutual reachability in a directed graph | Tarjan SCC, then work on the DAG | 9 |

## 12. Problem index

| Problem | Section | Idea |
| --- | --- | --- |
| [LC 684 Redundant Connection](https://leetcode.com/problems/redundant-connection/) | 1 | first `Union` that returns `false` |
| [LC 1319 Number of Operations to Make Network Connected](https://leetcode.com/problems/number-of-operations-to-make-network-connected/) | 2 | groups minus 1 |
| [LC 547 Number of Provinces](https://leetcode.com/problems/number-of-provinces/) | 2 | union connected pairs, count groups |
| [LC 721 Accounts Merge](https://leetcode.com/problems/accounts-merge/) | 3 | union accounts through an email-to-owner map |
| [LC 399 Evaluate Division](https://leetcode.com/problems/evaluate-division/) | 4 | union-find with `x / root` ratios |
| [LC 1584 Min Cost to Connect All Points](https://leetcode.com/problems/min-cost-to-connect-all-points/) | 5, 6 | Kruskal, or Prim |
| [LC 1192 Critical Connections in a Network](https://leetcode.com/problems/critical-connections-in-a-network/) | 7 | bridges |
| [LC 1557 Minimum Number of Vertices to Reach All Nodes](https://leetcode.com/problems/minimum-number-of-vertices-to-reach-all-nodes/) | 9 | in-degree 0 in a DAG |

Back to the [start page](00-start.md).
