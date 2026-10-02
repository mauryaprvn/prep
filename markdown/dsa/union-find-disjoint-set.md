# Union-Find: Components that remember

Audience: senior and staff interviews  
Language: Go 1.22+

Suppose five computers begin with no cables between them. At that moment there are five networks, each containing one computer. A cable joins `0` and `1`; another joins `3` and `4`. We now have three networks. When a cable later joins `1` and `4`, it does more than connect two computers: it joins the whole group containing `1` with the whole group containing `4`.

![Components acquire a shared representative as edges join them](assets/union-find-disjoint-set/components-acquire-names.svg)

Now ask whether `0` can reach `3`. A DFS would walk the cables until it found a route. That is reasonable once. It becomes wasteful when cables keep arriving and the same question is asked after every change. We would rather remember the groups we have already discovered.

Give every group a name. Initially, each node names its own one-node group. When an edge joins two groups, keep one name for the merged group and retire the other. Then connectivity becomes a comparison:

```text
find(x)       = the current name of x's group
union(a, b)  = give both groups one shared name

a and b are connected exactly when find(a) == find(b)
```

That remembered partition is Union-Find, also called Disjoint Set Union (DSU). It does not remember every graph edge, and it cannot reconstruct a route from `a` to `b`. It remembers only which nodes currently belong together. That narrower promise is precisely why it can update and answer connectivity much faster than rerunning a traversal.

## Journey map

The tutorial grows outward from one promise: DSU remembers which items belong together after merges.

| Stage | Question it answers |
|---|---|
| Build the structure | How can roots, balancing, and path compression maintain groups cheaply? |
| Read union's result | Did an edge merge components, close a cycle, or reduce the group count? |
| Choose the right model | Should nodes represent accounts, grid cells, coordinates, positions, or something else? |
| Carry more information | Does each component need a size, payload, ratio, offset, or parity? |
| Rearrange the work | Can sorting or reversing time turn changing connectivity into monotone additions? |

Each later problem earns its place by changing one of those answers. Problems that use the same answer belong to the same pattern rather than receiving another full solution.

The next question is the one that shapes the data structure: how can one group change its name without rewriting the name stored beside every member?

## Store the name as a parent forest

An array such as `group[node]` looks tempting: write the same group number beside every member, then compare two numbers to answer a query. The trouble arrives at merge time. Joining a group of ten thousand nodes to another group would require finding and rewriting all ten thousand entries.

Instead, let each node store one parent. A node that points to itself is a root, and that root is the component's representative. Every other node follows parent pointers until it reaches a root. The separate components form a forest: one tree per component, with its arrows aimed toward the root.

The picture below answers the rewrite problem. Before `union(1,4)`, node `1` reaches root `0` and node `4` reaches root `3`. The merge changes only `parent[3]`. Node `4` keeps its old parent, but its path now continues through `3` to `0`, so the entire former component has acquired the new representative.

![A union changes one root pointer and thereby renames the whole component](assets/union-find-disjoint-set/parent-forest-one-pointer.svg)

That gives us the simplest correct DSU. It is deliberately unoptimized; first make the representation trustworthy, then make it fast.

```go
type DSU struct {
	parent []int
}

func NewDSU(n int) *DSU {
	d := &DSU{parent: make([]int, n)}
	for node := range d.parent {
		d.parent[node] = node // every node begins as its own root
	}
	return d
}

func (d *DSU) Find(node int) int {
	for node != d.parent[node] {
		node = d.parent[node]
	}
	return node
}

func (d *DSU) Union(a, b int) bool {
	rootA, rootB := d.Find(a), d.Find(b)
	if rootA == rootB {
		return false // one component already; this edge changes nothing
	}
	d.parent[rootB] = rootA // attach a root, so its whole tree moves with it
	return true
}
```

> [!CAUTION]
> Always attach `rootA` or `rootB`, never the original `a` or `b`. The roots name whole components; an arbitrary node names only a position inside one tree. Repointing an arbitrary node could detach its descendants from their old component instead of merging both components intact.

The boolean returned by `Union` is useful evidence. `true` means two components became one. `false` means the endpoints already had the same root, so an undirected edge between them is redundant and closes a cycle. We have a correct structure now, but its shape is uncontrolled. A careless sequence of unions can stretch the forest into a long chain, making `Find` almost as slow as scanning an array.

## Keep the forest shallow with union by size

Our first `Union` always puts `rootB` below `rootA`. That rule is correct, but the caller now controls the tree's shape by accident. Consider these calls:

```text
union(1,0), union(2,1), union(3,2), union(4,3)
```

With unconditional attachment, every new one-node component becomes the parent of everything built so far. The result is a chain, and `Find(0)` must cross four parent pointers. The same calls behave very differently when the larger component is kept on top.

![The same unions form a chain with arbitrary attachment and a shallow tree with union by size](assets/union-find-disjoint-set/union-by-size.svg)

> [!NOTE]
> No path compression is happening in the right-hand tree. The star is built one union at a time: after `union(1,0)`, root `1` has size `2`; each later call first finds that larger root and attaches the new one-node component directly below it. Path compression appears in the next section and changes parent pointers during `Find`; union by size chooses the parent during `Union`.

Track a `size` only at each root. Before merging, compare the two root sizes and attach the smaller root below the larger one. If they are equal, either direction is safe. Only the surviving root receives the combined size.

> [!TIP]
> Call `Find` before reading `size`. After a root is attached below another root, its old `size` entry is stale bookkeeping; only `size[Find(node)]` describes the current component.

```diff
 type DSU struct {
     parent []int
+    size   []int // meaningful only at a root
 }

 func NewDSU(n int) *DSU {
-    d := &DSU{parent: make([]int, n)}
+    d := &DSU{parent: make([]int, n), size: make([]int, n)}
     for node := range d.parent {
         d.parent[node] = node
+        d.size[node] = 1
     }
     return d
 }

 func (d *DSU) Union(a, b int) bool {
     rootA, rootB := d.Find(a), d.Find(b)
     if rootA == rootB {
         return false
     }
+    if d.size[rootA] < d.size[rootB] {
+        rootA, rootB = rootB, rootA
+    }
     d.parent[rootB] = rootA
+    d.size[rootA] += d.size[rootB]
     return true
 }
```

The size rule has a useful proof hiding inside it. A node moves one level deeper only when its entire component is attached below a component at least as large. Whenever that happens, the new component containing the node is at least twice the size of the old one. A component can double only `log₂ n` times before it contains all `n` nodes, so no node can become deeper more than `O(log n)` times.

```go
func (d *DSU) ComponentSize(node int) int {
	return d.size[d.Find(node)]
}
```

### Size and rank are alternative balancing rules

Some implementations use `rank` instead of `size`. They solve the same problems and have the same asymptotic cost. The only difference is what they use as a hint when choosing the surviving root.

| Question | Union by size | Union by rank |
|---|---|---|
| What does the root store? | Number of nodes in the component | An upper bound on the tree's height before compression |
| Which root survives? | The larger component | The higher-rank tree |
| What changes after a merge? | Add both sizes | Increment the surviving rank only when the ranks were equal |
| What happens after path compression? | Size is still the true component size | Rank stays as historical balancing data; it is not recomputed |
| Does it unlock different problems? | No | No |

```diff
 type DSU struct {
     parent []int
-    size   []int
+    rank   []int // initialized to 0 for every node
 }

 func (d *DSU) Union(a, b int) bool {
     rootA, rootB := d.Find(a), d.Find(b)
     if rootA == rootB {
         return false
     }
-    if d.size[rootA] < d.size[rootB] {
+    if d.rank[rootA] < d.rank[rootB] {
         rootA, rootB = rootB, rootA
     }
     d.parent[rootB] = rootA
-    d.size[rootA] += d.size[rootB]
+    if d.rank[rootA] == d.rank[rootB] {
+        d.rank[rootA]++
+    }
     return true
 }
```

Rank starts at `0` for every singleton. If one tree has a smaller rank, placing it below the taller tree cannot increase the maximum height. Equal ranks are the only case where joining the trees adds a level, so only that case increments rank.

> [!NOTE]
> Prefer size unless the interviewer or an existing codebase uses rank. Size is easier to inspect and can answer component-size questions directly. Rank is worth recognizing, but there is no rank-only class of DSU problems.

This rule changes the cost, not the answer. The representative may be `1` instead of `4`, but representatives are internal names; both shapes describe the same component. Union by size simply makes that name cheaper to reach. Even so, nodes below the root still carry indirect pointers. The next improvement lets a successful `Find` shorten those paths for every future query.

## Let `Find` repair the path

`Find` must walk from a node to its root anyway. Once it reaches the root, it knows the answer for every node it passed on the way. Path compression uses that return trip to point each visited node directly at the root. The first lookup pays for the walk; the same area of the tree becomes cheaper to query afterward.

![Path compression turns a long lookup into a direct pointer to the root](assets/union-find-disjoint-set/path-compression.gif)

The recursive code mirrors that motion. Calls travel upward until they reach a self-parent root. As the recursion unwinds, the root is written into every `parent[node]` on the path.

```diff
 func (d *DSU) Find(node int) int {
-    for node != d.parent[node] {
-        node = d.parent[node]
+    if node != d.parent[node] {
+        d.parent[node] = d.Find(d.parent[node])
     }
-    return node
+    return d.parent[node]
 }
```

> [!IMPORTANT]
> The assignment is the optimization. Writing only `return d.Find(d.parent[node])` would discover the same root and return the correct answer, but it would forget the shortcut and repeat the long walk next time.

The iterative version uses **path halving**. Suppose the current path contains `node → parent → grandparent`. Both `parent` and `grandparent` already lead to the same root, so making `node` point directly to `grandparent` cannot change its component. It merely removes one unnecessary hop. The loop then moves to that new parent and repeats the same shortcut farther up the path.

```go
func (d *DSU) Find(node int) int {
	for node != d.parent[node] {
		d.parent[node] = d.parent[d.parent[node]] // point to grandparent
		node = d.parent[node]
	}
	return node
}
```

On the chain below, the first iteration rewires `0 → 2`; the second rewires `2 → 4`. The search reaches the same root, but the route from `0` has been cut in half.

```text
before:     0 → 1 → 2 → 3 → 4

at node 0: parent[0] = parent[1] = 2
at node 2: parent[2] = parent[3] = 4

after:      parent[0] = 2, parent[1] = 2
            parent[2] = 4, parent[3] = 4

shorter paths: 0 → 2 → 4,  1 → 2 → 4,  3 → 4
```

It does not necessarily point every visited node directly to the root in one call; that is why it is called halving rather than full compression. Another `Find(0)` shortens `0 → 2 → 4` to `0 → 4`.

> [!NOTE]
> This is an instance of **pointer jumping**: replace a pointer with a farther pointer along the same proven route. The idea is useful when pointers form an acyclic structure aimed at a stable destination and the skipped nodes carry no relationship that must be preserved. It is not a general license to rewrite linked structures. In an ordinary linked list, for example, changing `next` to `next.next` would remove an element from the list's traversal order. It is safe here because DSU cares only about the final representative, not the intermediate parents.

Union by size and path compression meet inside an optimized `Union` because `Union` calls `Find`, but they still do different work. Union by size controls the new connection between two roots. It does not revisit the children already hanging below those roots. A later `Find` shortens only the path it walks.

![Union by size changes one root pointer, while a later Find repairs an existing child path](assets/union-find-disjoint-set/union-and-find-cooperate.svg)

In the middle panel, `union(0,4)` changes only `parent[4]`; nodes `5`, `6`, and `7` keep their old parents. That leaves the path `7 → 6 → 4 → 0`. In the last panel, `Find(7)` performs path halving and changes `parent[7]` from `6` to `4`. Another lookup can shorten it again. Union prevents careless growth, while `Find` cleans up the paths that still remain.

With both rules, a sequence of operations costs `O(α(n))` per operation on average, where `α` is the inverse Ackermann function. It grows so slowly that it stays below `5` for any interview-sized input.

> [!NOTE]
> Calling DSU "effectively constant" is fine in conversation. The precise claim is amortized `O(α(n))`, not worst-case `O(1)` for every individual call.

> [!CAUTION]
> `Union` chooses which root survives; `Find` only makes that root cheaper to reach. Path compression must not change component sizes or other root-owned metadata.

## A failed union proves a cycle

An undirected edge `(a,b)` can do only one of two things when it arrives. If `a` and `b` belong to different components, the edge joins those components. If they already share a representative, the earlier edges already contain a route from `a` to `b`; adding one more route closes a cycle. `Union` returning `false` is therefore a proof, not merely a status code.

> **Problem statement.** [Redundant Connection (LC 684)](https://leetcode.com/problems/redundant-connection/): an undirected graph began as a tree and received one extra edge. Return the removable edge that appears last in the input among all valid answers.

```text
Example 1
Input:  edges = [[1,2], [1,3], [2,3]]
Output: [2,3]

Example 2
Input:  edges = [[1,2], [2,3], [3,4], [1,4], [1,5]]
Output: [1,4]
```

The edges must be processed in their given order. Just before an edge is examined, DSU describes connectivity created by earlier edges only. In the sequence below, `(1,4)` arrives after `1` and `4` have already been joined through `1 → 2 → 3 → 4`, so its union fails.

![A streamed edge whose endpoints already share a representative closes a cycle](assets/union-find-disjoint-set/redundant-edge-stream.svg)

```go
func findRedundantConnection(edges [][]int) []int {
	dsu := NewDSU(len(edges) + 1) // labels are 1..n

	for _, edge := range edges {
		a, b := edge[0], edge[1]
		if !dsu.Union(a, b) {
			return edge
		}
	}
	return nil
}
```

> [!IMPORTANT]
> `rootA == rootB` means a route already existed before the current edge. That earlier route plus the current edge is the cycle. No separate DFS is needed because the DSU roots summarize exactly the fact the cycle test asks for.

Why does returning the first failed union satisfy the problem's "last edge" rule? A tree plus one extra edge has one cycle. Every cycle edge is removable, but only the last cycle edge encountered will find its endpoints connected by the earlier cycle edges. It is the single failed union, and it is also the last valid answer in input order.

> [!CAUTION]
> Do not build the complete graph first and then return whichever cycle edge a DFS happens to discover. Once all edges are present, every edge on the cycle looks equally redundant. The required tie-breaker comes from arrival order, and streaming the edges preserves it automatically.

The reusable move is larger than this one problem: when additions arrive over time, let each operation ask what was true immediately before it. A successful union says the operation connected two formerly separate groups. A failed union says the relationship was already implied.

## Count components by counting real merges

Before any edge is processed, `n` isolated nodes form `n` components. From there, an edge can change the count in only one way: when it joins two different components, two groups become one, so the count falls by exactly one. An edge whose endpoints already share a root changes nothing.

There are two equivalent ways to obtain the count. We can maintain it while the graph is built: start at `n` and subtract one whenever `Union` succeeds. Or we can build the whole DSU first, call `Find` for every node, and count the distinct representatives. The first method remembers the answer as it changes; the second derives the answer from the finished partition.

![The component count falls only when an edge merges two different groups](assets/union-find-disjoint-set/count-successful-unions.svg)

> **Problem statement.** [Number of Connected Components in an Undirected Graph (LC 323)](https://leetcode.com/problems/number-of-connected-components-in-an-undirected-graph/): given `n` nodes labeled `0` through `n-1` and a list of undirected edges, return the number of connected components.

```text
Example 1
Input:  n = 5, edges = [[0,1], [1,2], [3,4]]
Output: 2

Example 2
Input:  n = 5, edges = [[0,1], [1,2], [2,3], [3,4]]
Output: 1
```

:: tab Count during unions
```go
func countComponents(n int, edges [][]int) int {
	dsu := NewDSU(n)
	components := n

	for _, edge := range edges {
		if dsu.Union(edge[0], edge[1]) {
			components--
		}
	}
	return components
}
```
:: tab Count unique roots
```go
func countComponents(n int, edges [][]int) int {
	dsu := NewDSU(n)
	for _, edge := range edges {
		dsu.Union(edge[0], edge[1])
	}

	roots := make(map[int]bool)
	for node := 0; node < n; node++ {
		roots[dsu.Find(node)] = true
	}
	return len(roots)
}
```

> [!NOTE] 
>
> The running counter ( calculate with each union) is cheaper when the answer is needed during the stream.  The root-set version (do all the unions and and extract unique roots at end using find ) is useful when we only need the final answer or when we must gather other data by representative anyway. 

The same invariant works when the input is presented differently. In [Number of Provinces (LC 547)](https://leetcode.com/problems/number-of-provinces/), the connections arrive from an adjacency matrix rather than an edge list; process each undirected pair once and decrement on every successful union. In [Number of Operations to Make Network Connected (LC 1319)](https://leetcode.com/problems/number-of-operations-to-make-network-connected/), the final count says that `components - 1` links are still needed, while failed unions count cables that are redundant and can be moved. The network is repairable exactly when there are at least `components - 1` such cables.

```text
Number of Provinces
Input:  isConnected = [[1,1,0], [1,1,0], [0,0,1]]
Output: 2

Make Network Connected
Input:  n = 4, connections = [[0,1], [0,2], [1,2]]
Output: 1
```

This is a useful interview pattern: initialize an answer from the state before any operations, then update it only when an operation causes the exact structural change being counted. Here, `components = n - successfulUnions`; DSU makes “successful” precise.

## Kruskal: buy the cheapest connectivity

Suppose every edge has a cost and we must connect all nodes as cheaply as possible. A useful edge joins two components; an edge inside one component only creates another route between nodes that can already reach each other. Paying for that extra route cannot help a minimum spanning tree, so Kruskal considers edges from cheapest to most expensive and buys an edge only when `Union` succeeds.

The two parts of the algorithm have separate jobs. Sorting supplies the greedy order: try the cheapest opportunity still available. DSU protects the growing solution: accept that opportunity only if it joins two pieces of the forest. The accepted edges stay cycle-free, and after `n - 1` successful unions, `n` original components have become one.

![Kruskal accepts cheap edges that merge components and skips an edge that would close a cycle](assets/union-find-disjoint-set/kruskal-edge-decisions.svg)

> **Problem statement.** [Connecting Cities With Minimum Cost (LC 1135)](https://leetcode.com/problems/connecting-cities-with-minimum-cost/): cities are labeled `1` through `n`; each connection is `[cityA, cityB, cost]`. Return the minimum cost to connect every city, or `-1` if it is impossible.

```text
Example 1
Input:  n = 3, connections = [[1,2,5], [1,3,6], [2,3,1]]
Output: 6

Example 2
Input:  n = 4, connections = [[1,2,3], [3,4,4]]
Output: -1
```

In the first example, the edge `(2,3)` costs `1`, so it is accepted first. The edge `(1,2)` then brings city `1` into that component for `5`. All cities are connected for a total of `6`; paying another `6` for `(1,3)` would only create a cycle.

```go
import "sort"

func minimumCost(n int, connections [][]int) int {
	if n <= 1 {
		return 0
	}

	sort.Slice(connections, func(i, j int) bool {
		return connections[i][2] < connections[j][2]
	})

	dsu := NewDSU(n + 1) // city labels are 1..n
	totalCost := 0
	edgesUsed := 0

	for _, edge := range connections {
		cityA, cityB, cost := edge[0], edge[1], edge[2]
		if !dsu.Union(cityA, cityB) {
			continue
		}

		totalCost += cost
		edgesUsed++
		if edgesUsed == n-1 {
			return totalCost
		}
	}

	return -1
}
```

Why is taking the cheapest useful edge safe? Look at the two components it is about to join. Any final spanning tree must eventually place some edge across that separation. Because edges are examined in nondecreasing cost order, the current edge is no more expensive than an unprocessed alternative that could cross it. Choosing it now therefore does not force a more expensive solution. This is the cut property in working form: the cheapest edge that can connect two currently separate pieces is safe to add.

> [!IMPORTANT]
> Add an edge's cost only when `Union` returns `true`. A failed union means the edge buys no new connectivity, however cheap it may be.

> [!TIP]
> `edgesUsed` and the component count express the same progress in opposite directions. Starting from `n` components, `edgesUsed` successful unions leave `n - edgesUsed` components. A spanning tree is complete at `edgesUsed == n - 1`.

> [!CAUTION]
> Finishing the loop does not guarantee that every node was reachable. If fewer than `n - 1` unions succeeded, the input graph was disconnected and no spanning tree exists. Also note that `sort.Slice` reorders `connections`; copy the slice first if the caller needs its original order.

Kruskal is the larger pattern behind this code: order candidate relationships by desirability, then use DSU to accept only those that change connectivity. Sorting makes the choice greedy; `Union` makes the choice valid.

## Accounts Merge: let shared evidence reveal identity

Accounts Merge does not look like a graph problem at first. The input is a collection of rows containing a name and some email addresses, and the same person may appear in several rows. The hidden graph becomes visible once we ask what proves that two rows belong together: a shared email. Treat each account row as a node, and every repeated email as an edge between the row where it first appeared and the row where it appears again.

That translation keeps the DSU simple. It still stores integer account IDs from `0` to `len(accounts)-1`; a map handles the real-world labels. For each email, remember the first account that claimed it. A later claim unions the current account with that remembered owner. If one row shares an email with a second row, and the second shares another email with a third, the unions make all three part of the same person even when the first and third rows share nothing directly.

![A repeated email acts as evidence that two account rows belong to the same person](assets/union-find-disjoint-set/accounts-shared-email.svg)

> **Problem statement.** [Accounts Merge (LC 721)](https://leetcode.com/problems/accounts-merge/): each account contains a name followed by email addresses. Merge accounts that belong to the same person, sort the emails in each merged account, and return the merged accounts in any order.

```text
Example 1
Input:  accounts = [
          ["John", "johnsmith@mail.com", "john_newyork@mail.com"],
          ["John", "johnsmith@mail.com", "john00@mail.com"],
          ["Mary", "mary@mail.com"],
          ["John", "johnnybravo@mail.com"]
        ]
Output: [
          ["John", "john00@mail.com", "john_newyork@mail.com", "johnsmith@mail.com"],
          ["Mary", "mary@mail.com"],
          ["John", "johnnybravo@mail.com"]
        ]

Example 2
Input:  accounts = [
          ["John", "a@mail.com"],
          ["John", "b@mail.com"]
        ]
Output: [
          ["John", "a@mail.com"],
          ["John", "b@mail.com"]
        ]
```

The second example exposes an important boundary: equal names are not evidence of equal identity. Only a shared email permits a union.

```go
import "sort"

func accountsMerge(accounts [][]string) [][]string {
	dsu := NewDSU(len(accounts))
	firstOwner := make(map[string]int)

	// Repeated emails connect account rows.
	for accountID, account := range accounts {
		for _, email := range account[1:] {
			if owner, seen := firstOwner[email]; seen {
				dsu.Union(accountID, owner)
			} else {
				firstOwner[email] = accountID
			}
		}
	}

	// Each unique email goes to the representative of its first owner.
	emailsByRoot := make(map[int][]string)
	for email, accountID := range firstOwner {
		root := dsu.Find(accountID)
		emailsByRoot[root] = append(emailsByRoot[root], email)
	}

	merged := make([][]string, 0, len(emailsByRoot))
	for root, emails := range emailsByRoot {
		sort.Strings(emails)
		account := append([]string{accounts[root][0]}, emails...)
		merged = append(merged, account)
	}
	return merged
}
```

The reconstruction step deliberately walks through `firstOwner`, not through the original rows. Its keys are the unique emails, so an address that appeared several times is emitted once. For each address, `Find(firstOwner[email])` resolves the final person after all unions have finished; the account ID stored earlier may no longer be a root.

> [!IMPORTANT]
> The map and DSU answer different questions. `firstOwner[email]` tells us where an identifier was first seen. `Find(accountID)` tells us which merged identity owns it now. Keeping those roles separate prevents stale-owner bugs.

> [!TIP]
> It is also valid to assign an integer ID to every email and union all emails within each row. Choosing account rows as DSU nodes is convenient here because their IDs already exist and their count is known. In unfamiliar problems, choose whichever entity gives you the cleanest fixed set of nodes; use maps to translate everything else into relationships between them.

> [!CAUTION]
> Do not group by name. Different people can share a name, while one person's account rows are connected by shared emails. The problem guarantees that accounts belonging to the same person use the same name, so `accounts[root][0]` is safe only after email-based unions have established the group.

> [!NOTE]
> Go deliberately randomizes map iteration order, so the outer order of `merged` can vary. The problem allows any account order; only the emails inside each account must be sorted. Sort the outer result as well if a caller or test harness requires deterministic output.

If `E` is the total number of email occurrences, the union and grouping work is nearly linear at `O(E α(n))`. Sorting the unique emails within their groups costs at most `O(E log E)` overall and dominates the runtime. The DSU, ownership map, and grouped output use `O(n + E)` space.

The reusable idea is to separate **domain identity** from **DSU identity**. Emails, usernames, coordinates, or database keys can remain meaningful labels in a map, while compact integers serve as the nodes DSU merges. The lookup layer translates the problem; the parent forest does not need to know what its nodes represent.

## Dynamic islands: activate first, then merge

In the earlier component-counting problem, every node existed from the beginning, so the count started at `n` and fell with each successful union. A dynamic grid starts from the opposite state: every cell is water, so there are no active nodes and the island count starts at `0`.

When land appears at one cell, first regard it as a new one-cell island and increment the count. Then inspect its four neighbors. Every successful union with existing land combines two islands and decrements the count. The rhythm for each update is therefore **activate: `+1`; merge: `-1` for each successful union**.

![Example 1, update 5: cells are DSU nodes, one update activates a cell and unions its land neighbors, and the roots count the islands](assets/union-find-disjoint-set/dynamic-islands-grid-to-roots.svg)

> **Problem statement.** [Number of Islands II (LC 305)](https://leetcode.com/problems/number-of-islands-ii/): an `m × n` grid begins as water. After each position is turned into land, return the current number of islands. Land cells connect vertically and horizontally. `positions` is a stream of operations, and the same coordinate may appear more than once.

```text
Example 1
Input:  m = 3, n = 3,
        positions = [[0,0], [0,1], [1,2], [2,1], [1,1]]
Output: [1, 1, 2, 3, 1]

Example 2
Input:  m = 1, n = 2,
        positions = [[0,0], [0,0], [0,1]]
Output: [1, 1, 1]
```

A DSU works with one-dimensional integer IDs, so flatten `(row, col)` into `row*n + col`. This is only an address conversion: neighboring cells are still found in the grid with row and column arithmetic, and DSU sees their flattened IDs only when a union is needed.

The same two counting strategies still exist, but the stream changes their cost. Maintaining `islands` gives each update an immediate answer. Recounting unique roots after every position is correct, but it repeatedly scans all active cells. The tabs show both so the tradeoff is visible.

:: tab Maintain the count
```go
func numIslands2(m, n int, positions [][]int) []int {
	dsu := NewDSU(m * n)
	land := make([]bool, m*n)
	answer := make([]int, 0, len(positions))
	islands := 0
	directions := [][2]int{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}

	for _, position := range positions {
		row, col := position[0], position[1]
		cell := row*n + col

		if land[cell] { // adding the same land again changes nothing
			answer = append(answer, islands)
			continue
		}

		land[cell] = true
		islands++ // the new cell begins as its own island

		for _, direction := range directions {
			neighborRow := row + direction[0]
			neighborCol := col + direction[1]
			if neighborRow < 0 || neighborRow >= m ||
				neighborCol < 0 || neighborCol >= n {
				continue
			}

			neighbor := neighborRow*n + neighborCol
			if land[neighbor] && dsu.Union(cell, neighbor) {
				islands--
			}
		}

		answer = append(answer, islands)
	}

	return answer
}
```
:: tab Recount active roots
```go
func numIslands2(m, n int, positions [][]int) []int {
	dsu := NewDSU(m * n)
	land := make([]bool, m*n)
	activeCells := make([]int, 0, len(positions))
	answer := make([]int, 0, len(positions))
	directions := [][2]int{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}

	for _, position := range positions {
		row, col := position[0], position[1]
		cell := row*n + col

		if !land[cell] {
			land[cell] = true
			activeCells = append(activeCells, cell)

			for _, direction := range directions {
				neighborRow := row + direction[0]
				neighborCol := col + direction[1]
				if neighborRow < 0 || neighborRow >= m ||
					neighborCol < 0 || neighborCol >= n {
					continue
				}

				neighbor := neighborRow*n + neighborCol
				if land[neighbor] {
					dsu.Union(cell, neighbor)
				}
			}
		}

		roots := make(map[int]bool)
		for _, activeCell := range activeCells {
			roots[dsu.Find(activeCell)] = true
		}
		answer = append(answer, len(roots))
	}

	return answer
}
```

One new cell can touch several neighbors, but the number of neighboring cells is not necessarily the number of islands it joins. Two neighbors may already belong to the same island. In the running-counter version, only a successful union lowers `islands`. In the root-set version, both neighbors eventually produce the same map key. Either way, the same existing island is counted once.

The `land` array says which allocated DSU nodes actually exist in the problem. Water cells have parent entries because the array was allocated up front, but they must not participate in unions. The duplicate check follows the same rule: only the state change from water to land creates a component. A repeated position still receives an output, but it does not activate another node.

With `k` updates, the running-counter version examines four neighbors per new cell and takes `O(k α(mn))` time. Recounting roots can take `O(k² α(mn))` across the stream because the active set is scanned after every operation. Both array-backed versions use `O(mn)` DSU storage. For an enormous sparse grid, a map-backed DSU can allocate parents only for active cells and reduce the storage to `O(k)`.

The broader pattern is **DSU with activation**. Use it when nodes enter the world over time: enable the node, account for the new component, then merge it with already-active neighbors. The component count records the net effect of those state changes as they happen.

## Equality equations: build truth, then test contradictions

Equality behaves exactly like connectivity. If `a == b` and `b == c`, then `a`, `b`, and `c` must belong to one equivalence class even when `a == c` was never written. DSU gives that transitive conclusion for free: union every equality, and two variables are equal precisely when they end at the same root.

Inequality has a different role. An equation such as `a != c` does not tell us which group either variable should join; it only says they must not finish in the same group. Build all equality classes first, then use every inequality to challenge that completed picture. If both sides of an inequality have the same representative, the constraints contradict one another.

![Equalities first build equivalence classes, then inequalities test whether those classes are valid](assets/union-find-disjoint-set/equations-two-pass.svg)

> **Problem statement.** [Satisfiability of Equality Equations (LC 990)](https://leetcode.com/problems/satisfiability-of-equality-equations/): each equation contains two lowercase variables joined by `==` or `!=`. Return whether all equations can be true at the same time.
>
> - `1 <= equations.length <= 500`
> - `equations[i].length == 4`
> - `equations[i][0]` is a lowercase letter.
> - `equations[i][1]` is either `'='` or `'!'`.
> - `equations[i][2]` is `'='`.
> - `equations[i][3]` is a lowercase letter.

```text
Example 1
Input:  equations = ["a==b", "b!=c", "c==d"]
Output: true

Example 2
Input:  equations = ["a!=c", "a==b", "b==c"]
Output: false

```

The second example is intentionally ordered with the inequality first. At that moment `a` and `c` appear separate, but the later equalities force `a == b == c`. The answer depends on the final equivalence classes, not on what was known when each string happened to appear.

```go
func equationsPossible(equations []string) bool {
	dsu := NewDSU(26)

	// Equalities construct the equivalence classes.
	for _, equation := range equations {
		if equation[1] == '=' {
			left := int(equation[0] - 'a')
			right := int(equation[3] - 'a')
			dsu.Union(left, right)
		}
	}

	// Inequalities must hold against the completed classes.
	for _, equation := range equations {
		if equation[1] == '!' {
			left := int(equation[0] - 'a')
			right := int(equation[3] - 'a')
			if dsu.Find(left) == dsu.Find(right) {
				return false
			}
		}
	}

	return true
}
```

> [!IMPORTANT]
> An inequality is a query, not a union. `a != b` says only that the final representatives must differ; it does not provide a useful parent relationship to store.

> [!CAUTION]
> Do not validate inequalities in a single left-to-right pass while equalities are still being added. DSU components only merge, so two variables that look separate now may become equal later. Either use the two passes above or save every inequality until all equalities have been processed.

The fixed alphabet makes the index conversion direct: `a` maps to `0`, `b` to `1`, and so on. For arbitrary variable names, use the same lookup-layer idea as Accounts Merge—assign each name an integer ID, then run the identical two-pass algorithm.

With `E` equations, the work is `O(E α(26))`, effectively `O(E)`, and the fixed 26-node DSU uses `O(1)` space.

The general pattern is **construct closure before checking exclusions**. Positive constraints such as equality tell us what must be grouped and can be combined transitively. Negative constraints tell us which completed groups are forbidden. Build the implied groups first; only then can an exclusion be judged against everything the positive constraints entail.

## Most Stones Removed

In Dynamic Islands, each cell was a node, so `(row, col)` was flattened to `row*n + col`. That does not fit here. Two stones are linked by sharing a row number or a column number, not by being neighbors. Coordinates go up to `10000`, so one node per cell would need `10001 × 10001` entries, almost all of them empty.

Make the row numbers and column numbers the nodes instead. A stone at `(2, 5)` is not a node. It is the link between row `2` and column `5`:

```text
stone (2, 5)  →  union(R2, C5)
```

A row or column has one node, however many stones use it. Stones `(1, 3)` and `(2, 3)` both touch column `3`. The first unions `R1` with `C3`, the second unions `R2` with `C3`, and the result is one component `{R1, C3, R2}`. Two stones, one group. The same happens along a chain: stones linked through any mix of shared rows and columns end up under one root.

Rows and columns need different IDs, or row `5` and column `5` would both be node `5`. Keep rows as `0…10000` and shift each column by `10001`:

```text
row 5     → 5
column 5  → 10001 + 5 = 10006
```

The DSU then has `20002` entries instead of `10001 × 10001`. Each root stands for the connected rows and columns that actually appear in the stones.

![Five stones added one at a time: each stone unions its row and column nodes, reused nodes add nothing to the count, and the roots are the components](assets/union-find-disjoint-set/stones-count-trace.svg)

> **Problem statement.** [Most Stones Removed with Same Row or Column (LC 947)](https://leetcode.com/problems/most-stones-removed-with-same-row-or-column/): a stone can be removed if another remaining stone shares its row or column. Return the greatest number of stones that can be removed.

```text
Example 1
Input:  stones = [[0,0], [0,1], [1,0], [1,2], [2,1], [2,2]]
Output: 5

Example 2
Input:  stones = [[0,0], [0,2], [1,1], [2,0], [2,2]]
Output: 3
```

In a group of `k` connected stones, `k − 1` can be removed. Take a spanning tree of the group and remove leaves first: each leaf's parent still shares a row or column with it, so the removal is legal. One stone, the root, stays. With `c` groups in total:

```text
answer = (size₁ − 1) + (size₂ − 1) + ... = stones − c
```

So the task is to count the components of the row-column graph. The first tab counts unique roots at the end. The second keeps a running count.

:: tab Count unique roots
```go
func removeStones(stones [][]int) int {
	const coordinateLimit = 10001 // coordinates are in [0, 10000]
	const columnOffset = coordinateLimit

	dsu := NewDSU(2 * coordinateLimit)
	usedNodes := make(map[int]bool)

	for _, stone := range stones {
		rowNode := stone[0]
		columnNode := columnOffset + stone[1]

		dsu.Union(rowNode, columnNode)
		usedNodes[rowNode] = true
		usedNodes[columnNode] = true
	}

	roots := make(map[int]bool)
	for node := range usedNodes {
		roots[dsu.Find(node)] = true
	}

	return len(stones) - len(roots)
}
```
:: tab Maintain the count
```go
func removeStones(stones [][]int) int {
	const coordinateLimit = 10001
	const columnOffset = coordinateLimit

	dsu := NewDSU(2 * coordinateLimit)
	active := make(map[int]bool)
	components := 0

	for _, stone := range stones {
		rowNode := stone[0]
		columnNode := columnOffset + stone[1]

		if !active[rowNode] {
			active[rowNode] = true
			components++
		}
		if !active[columnNode] {
			active[columnNode] = true
			components++
		}

		if dsu.Union(rowNode, columnNode) {
			components--
		}
	}

	return len(stones) - components
}
```

The first tab looks only at `usedNodes`. The DSU array also holds thousands of unused IDs. They are singleton roots, but not stone groups.

The second tab adds one component when a row or column appears for the first time, and subtracts one for each successful union. A row or column that is already active adds nothing, and a union between nodes that already share a root changes nothing. For stones `(1,3)` and `(2,3)`:

```text
(1,3): activate R1, C3 → 2, union succeeds → 1
(2,3): activate R2 → 2, C3 already active, union succeeds → 1
```

The count cannot start at `len(stones)`. A stone is an edge here, not a node: the first stone activates two nodes and joins them, so the count goes `0 → 2 → 1`.

The other model makes each stone a node (its input index), remembers the first stone seen in every row and column, and unions later stones with it. Then the count can start at `len(stones)`. Both models are efficient. The row-column model shows a wider move: an input object can be an edge between two virtual nodes instead of a node.

For `n` stones, either tab takes `O(n α(C))` time, where `C` is the number of active coordinate nodes. The fixed-range DSU uses `O(20002)` storage, and `usedNodes` or `active` holds at most `2n` IDs. If the coordinate bounds are unknown or much larger, map each used `(kind, coordinate)` pair to a compact integer ID and the DSU needs only `O(n)` storage.

## Smallest String With Swaps

The nodes are string positions. A pair `[a, b]` is an edge: the letters at `a` and `b` may swap, any number of times. Swaps chain along a path. With pairs `[0,2]` and `[2,3]`, the letter at `0` can reach `3` by swapping through `2`. Positions in one component can therefore hold their letters in any order, and no letter ever leaves its component.

That makes the swap sequence irrelevant. Each component is a set of positions and the letters currently in them, and components do not affect each other. Within one, an earlier index outweighs every later one, so the smallest letter goes to the smallest index, the next smallest to the next index, and so on.

> **Problem statement.** [Smallest String With Swaps (LC 1202)](https://leetcode.com/problems/smallest-string-with-swaps/): given a string and pairs of indices that may be swapped any number of times, return the lexicographically smallest reachable string.

```text
Example 1
Input:  s = "dcab", pairs = [[0,3], [1,2]]
Output: "bacd"

Example 2
Input:  s = "dcab", pairs = [[0,3], [1,2], [0,2]]
Output: "abcd"
```

In the first example, the components are `{0,3}` and `{1,2}`, so their character pools are `{d,b}` and `{c,a}`. Sorting each pool produces `b` at index `0`, `a` at index `1`, `c` at index `2`, and `d` at index `3`. The extra pair in the second example joins those two components, making every character available to every position.

![Example 1: pairs become unions between positions, each group's letters are sorted and written back to its positions](assets/union-find-disjoint-set/swaps-positions-to-pools.svg)

```go
import "sort"

func smallestStringWithSwaps(s string, pairs [][]int) string {
	dsu := NewDSU(len(s))
	for _, pair := range pairs {
		dsu.Union(pair[0], pair[1])
	}

	indicesByRoot := make(map[int][]int)
	for index := 0; index < len(s); index++ {
		root := dsu.Find(index)
		indicesByRoot[root] = append(indicesByRoot[root], index)
	}

	result := []byte(s)
	for _, indices := range indicesByRoot {
		characters := make([]byte, len(indices))
		for i, index := range indices {
			characters[i] = s[index]
		}

		sort.Slice(characters, func(i, j int) bool {
			return characters[i] < characters[j]
		})

		// indices are already increasing because they were collected left to right.
		for i, index := range indices {
			result[index] = characters[i]
		}
	}

	return string(result)
}
```

> [!IMPORTANT]
> The pairs describe permissions, not a list of swaps that must be performed once. Because every allowed swap may be repeated, indirect paths matter: positions with the same representative belong to one exchangeable pool.

> [!CAUTION]
> Group positions by `Find(index)`, not by the raw value of `parent[index]`. A parent may be only the next step toward the representative, especially if that position has not recently been compressed.

The indices need no explicit sort in this implementation because the loop visits them from `0` to `len(s)-1`, and appending preserves that order inside each group. Only the component's characters are sorted. For lowercase English letters, a 26-element frequency array can replace each character sort, but sorting is usually clearer and remains within the required complexity.

If the component sizes are `k₁, k₂, ...`, their sorting work is `O(k₁ log k₁ + k₂ log k₂ + ...)`, bounded by `O(n log n)`. The unions cost `O(p α(n))` for `p` pairs, and the grouping and result storage use `O(n)` space.

The reusable pattern is **mobility through connectivity**. When operations let values move between linked positions repeatedly, a connected component often becomes a shared resource pool. Replace the question “Which sequence of operations should I perform?” with “What values belong to each pool, and how should they be assigned within it?”

## Weighted Union-Find: preserve relationships to the root

Ordinary DSU answers whether two nodes belong to the same component. Sometimes connectivity is only half the question: we also need the relationship between connected nodes. In Evaluate Division, `a / b = 2` and `b / c = 3` imply both that `a`, `b`, and `c` belong together and that `a / c = 6`.

Weighted Union-Find stores one extra fact beside each parent pointer:

```text
weight[x] = x / parent[x]
```

Following a path multiplies these ratios. If `x / parent[x] = 2` and `parent[x] / root = 3`, then `x / root = 6`. After `Find(x)` compresses the path directly to the root, it also multiplies the old weights, so `weight[x]` becomes `x / root`. Once two variables have the same root, their common reference cancels:

```text
x / y = (x / root) / (y / root) = weight[x] / weight[y]
```

![Each node stores its ratio to its parent; Find multiplies weights along the path to the root, and a query divides two root-relative weights](assets/union-find-disjoint-set/weighted-parent-edge-weights.svg)

> **Problem statement.** [Evaluate Division (LC 399)](https://leetcode.com/problems/evaluate-division/): equations such as `a / b = value` define ratios between variables. Answer each requested ratio, returning `-1.0` when either variable is unknown or no relationship connects them.

```text
Example 1
Input:  equations = [["a","b"], ["b","c"]]
        values    = [2.0, 3.0]
        queries   = [["a","c"], ["b","a"], ["a","e"],
                     ["a","a"], ["x","x"]]
Output: [6.0, 0.5, -1.0, 1.0, -1.0]

Example 2
Input:  equations = [["a","b"]]
        values    = [0.5]
        queries   = [["a","b"], ["b","a"], ["a","a"], ["b","b"]]
Output: [0.5, 2.0, 1.0, 1.0]
```

The struct, constructor and `Find` come first. `Find` is the path compression from before, plus one line that multiplies in the old parent's weight.

```go
type WeightedDSU struct {
	parent []int
	size   []int
	weight []float64 // node / parent[node]
}

func NewWeightedDSU(n int) *WeightedDSU {
	d := &WeightedDSU{
		parent: make([]int, n),
		size:   make([]int, n),
		weight: make([]float64, n),
	}
	for node := 0; node < n; node++ {
		d.parent[node] = node
		d.size[node] = 1
		d.weight[node] = 1.0 // node / itself
	}
	return d
}

func (d *WeightedDSU) Find(node int) int {
	if node != d.parent[node] {
		oldParent := d.parent[node]
		d.parent[node] = d.Find(oldParent)
		d.weight[node] *= d.weight[oldParent]
	}
	return d.parent[node]
}
```

`Union(a, b, value)` records `a / b = value`. After `Find(a)` and `Find(b)`, each weight is a ratio to the node's own root, with the root as the denominator:

```text
weight[a] = a / rootA
weight[b] = b / rootB
```

Joining the trees makes one root the child of the other, and that root needs a weight under the same rule: child over new parent. Which root goes on top decides which ratio gets stored:

```text
rootB under rootA:  weight[rootB] = rootB / rootA
rootA under rootB:  weight[rootA] = rootA / rootB
```

Both ratios come from the equation. Substitute `a = weight[a] × rootA` and `b = weight[b] × rootB` into `value = a / b`:

```text
value = (weight[a] × rootA) / (weight[b] × rootB)

rootB / rootA = weight[a] / (value × weight[b])
rootA / rootB = value × weight[b] / weight[a]      (the reciprocal)
```

In the plain DSU, swapping `rootA` and `rootB` changed nothing, because the edge stored no number. Here the edge stores child / parent, so flipping the direction flips the number to its reciprocal. Union by size picks the direction, so the code must store the weight that matches it.

![Two trees joined by a / b = 3: the weight stored on the moved root is rootB / rootA or its reciprocal rootA / rootB, depending on which root goes on top](assets/union-find-disjoint-set/weighted-union-direction.svg)

The first tab writes one formula per direction. The second swaps the two sides so `rootB` is always the child. Swapping `a` with `b` turns `a / b = value` into `b / a = 1 / value`, the same fact from the other end, so `value` is inverted too. After that, one formula covers both cases.

:: tab Two branches
```go
// Union records a / b = value.
func (d *WeightedDSU) Union(a, b int, value float64) {
	rootA := d.Find(a)
	rootB := d.Find(b)
	if rootA == rootB {
		return
	}

	if d.size[rootA] < d.size[rootB] {
		// rootA goes under rootB: weight[rootA] = rootA / rootB
		d.parent[rootA] = rootB
		d.weight[rootA] = value * d.weight[b] / d.weight[a]
		d.size[rootB] += d.size[rootA]
	} else {
		// rootB goes under rootA: weight[rootB] = rootB / rootA
		d.parent[rootB] = rootA
		d.weight[rootB] = d.weight[a] / (value * d.weight[b])
		d.size[rootA] += d.size[rootB]
	}
}
```
:: tab Swap first
```go
// Union records a / b = value.
func (d *WeightedDSU) Union(a, b int, value float64) {
	rootA := d.Find(a)
	rootB := d.Find(b)
	if rootA == rootB {
		return
	}

	if d.size[rootA] < d.size[rootB] {
		// The same fact from the other end: b / a = 1 / value.
		a, b = b, a
		rootA, rootB = rootB, rootA
		value = 1 / value
	}

	// rootB always goes under rootA: weight[rootB] = rootB / rootA
	d.parent[rootB] = rootA
	d.weight[rootB] = d.weight[a] / (value * d.weight[b])
	d.size[rootA] += d.size[rootB]
}
```

A query needs no direction choice. With both nodes under one root, the root cancels and the answer is `weight[a] / weight[b]`. The driver assigns IDs to names and answers `-1.0` for unknown names or different roots. It is the same with either `Union`.

```go
func (d *WeightedDSU) Ratio(a, b int) (float64, bool) {
	if d.Find(a) != d.Find(b) {
		return 0, false
	}
	return d.weight[a] / d.weight[b], true
}

func calcEquation(
	equations [][]string,
	values []float64,
	queries [][]string,
) []float64 {
	ids := make(map[string]int)
	for _, equation := range equations {
		for _, variable := range equation {
			if _, exists := ids[variable]; !exists {
				ids[variable] = len(ids)
			}
		}
	}

	dsu := NewWeightedDSU(len(ids))
	for i, equation := range equations {
		dsu.Union(ids[equation[0]], ids[equation[1]], values[i])
	}

	answers := make([]float64, 0, len(queries))
	for _, query := range queries {
		left, leftKnown := ids[query[0]]
		right, rightKnown := ids[query[1]]
		if !leftKnown || !rightKnown {
			answers = append(answers, -1.0)
			continue
		}

		value, connected := dsu.Ratio(left, right)
		if !connected {
			answers = append(answers, -1.0)
		} else {
			answers = append(answers, value)
		}
	}
	return answers
}
```

> [!IMPORTANT]
> Path compression must update both arrays. Repointing `node` directly to the root without multiplying its accumulated weights preserves connectivity but destroys the ratio invariant.

> [!CAUTION]
> An unknown variable divided by itself is still unknown. Return `-1.0` for `x/x` unless `x` appeared in the equations; only a known variable is guaranteed to have ratio `1.0` with itself.

> [!TIP]
> Write the meaning of `weight[x]` before deriving a union formula. Choosing `x/parent[x]` or `parent[x]/x` is equally valid, but every compression, union, and query formula must follow the same orientation.

If there are `V` known variables, `E` equations, and `Q` queries, the work is `O((E + Q) α(V))` after assigning IDs, with `O(V)` DSU and lookup storage.

The broader idea is often called **DSU with potentials**. A component can carry relative information—ratios, additive differences, parity, or offsets—as long as relationships compose along parent paths and can be inverted when a tree is attached in the opposite direction. The representative answers “are these related?”; the accumulated weight answers “how are they related?”

## Offline connectivity: sweep the threshold upward

Suppose a query asks whether `a` and `b` are connected using only edges whose weight is below some limit. Each limit describes a different filtered graph. Rebuilding that graph and running a search for every query repeats most of the same work.

The filtered graphs are nested. When the limit rises, edges that were allowed stay allowed and new ones enter. Nothing is ever removed.

> [!TIP]
> Do not build one DSU per query. Sort the edges by weight and the queries by limit, then keep a single DSU and grow it. Before answering a query, union every edge lighter than its limit. Small limits are answered first, while the DSU is still small. A larger limit only adds edges, so no union ever needs undoing, and each edge is unioned once however many queries there are.

![Queries sorted by limit let one DSU grow as increasingly heavy edges become eligible](assets/union-find-disjoint-set/offline-threshold-sweep.svg)

> **Problem statement.** [Checking Existence of Edge Length Limited Paths (LC 1697)](https://leetcode.com/problems/checking-existence-of-edge-length-limited-paths/): for each query `[a, b, limit]`, determine whether a path connects `a` and `b` using only edges with weight strictly less than `limit`.

```text
Example 1
Input:  n = 3
        edgeList = [[0,1,2], [1,2,4], [2,0,8], [1,0,16]]
        queries  = [[0,1,2], [0,2,5]]
Output: [false, true]

Example 2
Input:  n = 5
        edgeList = [[0,1,10], [1,2,5], [2,3,9], [3,4,13]]
        queries  = [[0,4,14], [1,4,13]]
Output: [true, false]
```

In the first example, the query with limit `2` cannot use the edge of weight `2`, because the rule is strictly less than the limit. By limit `5`, the edges of weights `2` and `4` are both active, creating the path `0 → 1 → 2`.

The queries must be reordered for the sweep, but their answers must be returned in the original order. Carry each query's original index along with it, write the result into that position, and the temporary processing order disappears from the final output.

```go
import "sort"

type limitedPathQuery struct {
	from          int
	to            int
	limit         int
	originalIndex int
}

func distanceLimitedPathsExist(
	n int,
	edgeList [][]int,
	queries [][]int,
) []bool {
	sort.Slice(edgeList, func(i, j int) bool {
		return edgeList[i][2] < edgeList[j][2]
	})

	orderedQueries := make([]limitedPathQuery, len(queries))
	for index, query := range queries {
		orderedQueries[index] = limitedPathQuery{
			from:          query[0],
			to:            query[1],
			limit:         query[2],
			originalIndex: index,
		}
	}
	sort.Slice(orderedQueries, func(i, j int) bool {
		return orderedQueries[i].limit < orderedQueries[j].limit
	})

	dsu := NewDSU(n)
	answers := make([]bool, len(queries))
	edgeIndex := 0

	for _, query := range orderedQueries {
		for edgeIndex < len(edgeList) &&
			edgeList[edgeIndex][2] < query.limit {
			edge := edgeList[edgeIndex]
			dsu.Union(edge[0], edge[1])
			edgeIndex++
		}

		answers[query.originalIndex] =
			dsu.Find(query.from) == dsu.Find(query.to)
	}

	return answers
}
```

> [!CAUTION]
> Match the comparison to the problem statement. “Weight strictly less than `limit`” requires `<`, not `<=`. An edge whose weight equals the limit must still be outside the DSU when that query is answered.

> [!NOTE]
> This is an **offline** algorithm: it uses knowledge of all queries to reorder them. `sort.Slice` also rearranges `edgeList` in place, so copy it first if the caller needs the original ordering.

Sorting costs `O(E log E + Q log Q)`. Every edge is unioned at most once and every query performs two finds, adding `O((E + Q) α(n))`; the DSU, reordered queries, and answers use `O(n + Q)` auxiliary space.

The reusable pattern is **sort by the condition that changes availability**. When a family of queries asks about progressively larger prefixes—edges below a weight, events before a time, items above a score—reorder the queries so the active set changes in only one direction. Maintain that growing state once, answer at each stopping point, and restore the original query order with saved indices.

## Bricks Falling When Hit

DSU merges components and has no operation that splits one. Removing a brick can split a component: bricks it was holding up lose their path to the top. The parent forest does not remember which edge held what, so it cannot find the pieces.

Time offers a way around this. If every hit is known in advance, play the hits backward. A deletion played backward is an addition. Apply all the hits first, build the DSU for the grid that remains, then restore the bricks from the last hit to the first. Each restore adds one brick and unions it with its neighbors, which DSU can do.

The bricks that fell at a hit are exactly the bricks the restore reconnects to the top. In forward time they were held up by the hit brick. In reverse, putting it back reattaches them. So the answer for a hit is how much the top's component grows when that brick is restored.

![Example 1: the forward hit drops two bricks, the reverse restore reconnects them, and the growth of the roof's component is the answer](assets/union-find-disjoint-set/bricks-reverse-time.svg)

> **Problem statement.** [Bricks Falling When Hit (LC 803)](https://leetcode.com/problems/bricks-falling-when-hit/): bricks connected to the top row are stable. After each requested brick is removed, report how many other bricks fall because they are no longer connected to the top.

```text
Example 1
Input:  grid = [[1,0,0,0],
                [1,1,1,0]],
        hits = [[1,0]]
Output: [2]

Example 2
Input:  grid = [[1,0,0,0],
                [1,1,0,0]],
        hits = [[1,1], [1,0]]
Output: [0, 0]
```

Add one virtual node called `roof` and union it with every active brick in the top row. A brick is stable exactly when it shares the roof's representative. While restoring a hit in reverse, compare the roof component's size before and after the unions. Any newly attached bricks are the ones that would have fallen after that hit in forward time. Subtract one because the restored brick itself was deliberately removed; the question asks only for the other bricks that fell.

```go
func hitBricks(grid [][]int, hits [][]int) []int {
	rows, cols := len(grid), len(grid[0])
	state := make([][]int, rows)
	for row := 0; row < rows; row++ {
		state[row] = append([]int(nil), grid[row]...)
	}

	// Subtraction, rather than assignment to zero, preserves duplicate hits.
	for _, hit := range hits {
		state[hit[0]][hit[1]]--
	}

	roof := rows * cols
	dsu := NewDSU(roof + 1)
	cellID := func(row, col int) int { return row*cols + col }
	directions := [][2]int{{-1, 0}, {1, 0}, {0, -1}, {0, 1}}

	// Build the stable state after every hit has already happened.
	for row := 0; row < rows; row++ {
		for col := 0; col < cols; col++ {
			if state[row][col] != 1 {
				continue
			}
			cell := cellID(row, col)
			if row == 0 {
				dsu.Union(cell, roof)
			}
			if row > 0 && state[row-1][col] == 1 {
				dsu.Union(cell, cellID(row-1, col))
			}
			if col > 0 && state[row][col-1] == 1 {
				dsu.Union(cell, cellID(row, col-1))
			}
		}
	}

	answer := make([]int, len(hits))
	for index := len(hits) - 1; index >= 0; index-- {
		row, col := hits[index][0], hits[index][1]
		state[row][col]++
		if state[row][col] != 1 { // empty originally, or a duplicate hit
			continue
		}

		stableBefore := dsu.ComponentSize(roof)
		cell := cellID(row, col)
		if row == 0 {
			dsu.Union(cell, roof)
		}

		for _, direction := range directions {
			neighborRow := row + direction[0]
			neighborCol := col + direction[1]
			if neighborRow < 0 || neighborRow >= rows ||
				neighborCol < 0 || neighborCol >= cols ||
				state[neighborRow][neighborCol] != 1 {
				continue
			}
			dsu.Union(cell, cellID(neighborRow, neighborCol))
		}

		newlyStable := dsu.ComponentSize(roof) - stableBefore - 1
		if newlyStable > 0 {
			answer[index] = newlyStable
		}
	}

	return answer
}
```

> [!IMPORTANT]
> Reverse processing works because the reversed updates are monotone additions. It does not give DSU a hidden deletion operation; it changes the order so deletion is no longer required.

> [!CAUTION]
> A hit may target empty space, and the same position may appear more than once. Decrementing the copied grid for every hit and restoring a brick only when its value returns to `1` distinguishes a real restoration from a no-op.

The grid build takes `O(rows × cols)`. The hits and neighbor unions take `O(h α(rows × cols))`, where `h` is the number of hits, and the copied grid plus DSU use `O(rows × cols)` space.

This pattern applies whenever a known destructive timeline becomes constructive in reverse. If updates include arbitrary additions and deletions that cannot be reordered into one monotone direction, ordinary DSU is not enough. An advanced offline solution may use a rollback DSU: union by size records each changed parent and size on a stack, path compression is disabled because it changes too many pointers, and checkpoints restore earlier states while a divide-and-conquer traversal moves through time.

## Close the loop: choose DSU by the invariant

DSU fits when the answer depends on how items are partitioned after groups are merged. It remembers membership and root-owned metadata; it does not remember the route that connected two nodes. Start with that distinction, then choose the smallest extension that matches the problem.

| Problem signal | Invariant to maintain | Design move |
|---|---|---|
| Repeated connectivity checks | Same root means same component | Plain `Find` and `Union` |
| An added undirected edge may be redundant | A failed union means a path already existed | Use the boolean result of `Union` |
| Number of groups | Every successful union removes one component | Start from the active-node count and decrement |
| Cheapest way to connect everything | Accepted edges stay acyclic | Sort edges, then run Kruskal |
| Names, emails, coordinates, or sparse labels | Domain labels map to compact DSU IDs | Put a lookup layer in front of DSU |
| Nodes appear over time | Activation adds one component; successful unions remove one | Track active nodes separately |
| Equalities mixed with exclusions | Positive constraints build closure before negative checks | Union first, validate second |
| Pairwise comparison looks expensive | Another graph may preserve the same components | Change what counts as a node or edge |
| Values can move through repeated local operations | Every component is a shared value pool | Group payloads by final root |
| Connected nodes also have a relative value | Parent edges compose a potential | Store weights, offsets, or parity |
| Queries differ by a monotone threshold | The active edge set only grows in sorted order | Process queries offline |
| Known removals break connectivity | Reverse time turns removals into additions | Build the final state, then restore |

Parity constraints are a compact variation of weighted DSU. Store one bit describing whether a node has the same or opposite parity as its parent, combine path weights with XOR, and reject a constraint when its required parity disagrees with the parity already implied by the component. The machinery is the same as ratio weights; only the composition operation changes.

### What ordinary DSU cannot answer

- It cannot return the actual path between two nodes or the shortest path. Use graph traversal or a shortest-path algorithm.
- It cannot represent one-way reachability merely by unioning directed edges. Union is symmetric.
- It cannot split a component after an online deletion. Reverse processing or rollback helps only when the update schedule permits offline work.
- It cannot preserve the internal topology of a component. Once nodes share a root, DSU intentionally forgets which edges created that connection.

> [!TIP]
> In an interview, state four choices before coding: what the DSU nodes represent, what event permits a union, what information belongs only at a root, and whether updates can be arranged so components only merge. Most DSU mistakes come from leaving one of those choices implicit.

The implementation is small because the abstraction is narrow. `Find` names a component. `Union` combines two components and reports whether anything changed. Size, weights, activation flags, sorted events, and reverse time are additions around that core; use one only when the problem gives it a job.
