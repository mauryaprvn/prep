# Part 2: Ordering and Cycles

[Part 1, section 5](01-traversal.md) ended on what DFS knows that BFS does not: the current path, and the moment a node is finished. A cycle is a question about the current path, and an order where every task follows its prerequisites is a question about finishing, so most of this part is DFS. Sections 4 and 7 show where a queue works too.

## 1. A cycle in an undirected graph

**Problem ([LC 261 Graph Valid Tree](https://leetcode.com/problems/graph-valid-tree/)):** given `n` nodes and a list of undirected edges, is the graph a tree? A tree is connected and has no cycle.

```text
Input:  n = 5, edges = [[0,1],[0,2],[0,3],[1,4]]
Output: true

Input:  n = 5, edges = [[0,1],[1,2],[2,3],[1,3],[1,4]]
Output: false        (1 → 2 → 3 → 1 is a cycle)
```

Walk the graph with DFS. If you ever reach a node that is already seen, some other path already led there, so there are two routes to it and the edges form a loop. There is one exception. An undirected edge `u – v` is stored at both ends, so standing at `v` you always see `u` in `g[v]`. That is the edge you just came down, not a cycle. So the rule is: a seen neighbor that is not your parent means a cycle.

**What we tweak:** Part 1's recursive `dfs` skipped seen neighbors. Now it passes the parent down and returns `true` when a seen neighbor is not the parent.

```diff
- func dfs(g [][]int, u int, seen []bool) {
+ hasCycle = func(u, parent int) bool {
      seen[u] = true
      for _, v := range g[u] {
          if !seen[v] {
-             dfs(g, v, seen)
+             if hasCycle(v, u) { return true }
+         } else if v != parent {
+             return true
          }
      }
+     return false
```

```go
func validTree(n int, edges [][]int) bool {
	g := make([][]int, n)
	for _, e := range edges {
		g[e[0]] = append(g[e[0]], e[1])
		g[e[1]] = append(g[e[1]], e[0])
	}
	seen := make([]bool, n)
	var hasCycle func(u, parent int) bool
	hasCycle = func(u, parent int) bool {
		seen[u] = true
		for _, v := range g[u] {
			if !seen[v] {
				if hasCycle(v, u) {
					return true
				}
			} else if v != parent {
				return true // seen by another route: a cycle
			}
		}
		return false
	}
	if hasCycle(0, -1) {
		return false
	}
	for _, s := range seen {
		if !s {
			return false // not connected
		}
	}
	return true
}
```

A shortcut: a tree on `n` nodes has exactly `n - 1` edges. If `len(edges) != n-1`, return `false` before any walk. With exactly `n - 1` edges, connected and acyclic imply each other, so either check is enough.

> [!WARNING]
> The `v != parent` test compares nodes. If the input can contain the same edge twice, `u – v` and `u – v` again, the second copy is a real cycle of length 2, and this test misses it. Skip the parent edge by its index instead of by the parent node, or use union-find ([Part 4](04-connectivity-mst.md)).

## 2. A cycle in a directed graph

**Problem ([LC 207 Course Schedule](https://leetcode.com/problems/course-schedule/)):** `prerequisites[i] = [a, b]` means course `b` must come before course `a`. Can you finish all `numCourses` courses?

```text
Input:  numCourses = 2, prerequisites = [[1,0],[0,1]]
Output: false        (0 needs 1 and 1 needs 0)
```

Draw an edge `b → a` for each pair. You can finish every course exactly when this directed graph has no cycle.

The section 1 rule, "seen and not my parent means a cycle", breaks on directed graphs. Take `0 → 1`, `1 → 2`, `0 → 2`. DFS from 0 goes to 1, then 2, finishes 2 and 1, returns to 0, and scans `0 → 2`. Node 2 is seen and is not 0's parent, but there is no cycle: 2 was simply finished on another branch. A cycle needs an edge back to a node that is still on the current path, one whose call has not returned yet.

So each node gets three states instead of two:

```text
white  not visited yet
gray   on the current path: entered, not finished
black  finished: every node reachable from it is done
```

An edge into a gray node closes a cycle. An edge into a black node does not.

![The same seen node is harmless when black and a cycle when gray](assets/ordering/directed-cycle.svg)

**What we tweak:** section 1's `seen []bool` becomes `color []int`. The node turns gray on entry and black after its loop. The cycle test changes from "seen and not the parent" to "gray", and the parent parameter goes away.

```diff
- seen[u] = true
+ color[u] = gray
  for _, v := range g[u] {
-     if !seen[v] {
-         if hasCycle(v, u) { return true }
-     } else if v != parent {
-         return true
-     }
+     if color[v] == gray { return true }
+     if color[v] == white && hasCycle(v) { return true }
  }
+ color[u] = black
  return false
```

```go
const (
	white = 0
	gray  = 1
	black = 2
)

func canFinish(numCourses int, prerequisites [][]int) bool {
	g := make([][]int, numCourses)
	for _, p := range prerequisites {
		g[p[1]] = append(g[p[1]], p[0]) // b before a: edge b → a
	}
	color := make([]int, numCourses)
	var hasCycle func(u int) bool
	hasCycle = func(u int) bool {
		color[u] = gray
		for _, v := range g[u] {
			if color[v] == gray {
				return true // back to the current path
			}
			if color[v] == white && hasCycle(v) {
				return true
			}
		}
		color[u] = black
		return false
	}
	for c := 0; c < numCourses; c++ {
		if color[c] == white && hasCycle(c) {
			return false
		}
	}
	return true
}
```

> [!CAUTION]
> Get the edge direction from the problem statement. `[a, b]` here means `b → a`. Reversing every edge keeps cycle detection correct, but it reverses the order that sections 3 and 4 return.

## 3. Topological order from finish times

**Problem ([LC 210 Course Schedule II](https://leetcode.com/problems/course-schedule-ii/)):** same input as LC 207. Return an order in which you can take all courses, or an empty slice if none exists.

```text
Input:  numCourses = 4, prerequisites = [[1,0],[2,0],[3,1],[3,2]]
Output: [0,2,1,3]        ([0,1,2,3] is also accepted)
```

An order where every edge points forward is a topological order. It exists exactly when there is no cycle.

Look at when a node turns black. By then, everything reachable from it has already turned black. So in the order nodes finish, every course comes after all the courses that depend on it. Reverse that list and every course comes before the courses that depend on it, which is the answer.

![DFS finish order, reversed, is a topological order](assets/ordering/topo-finish.svg)

**What we tweak:** section 2's `hasCycle`, plus one line: append `u` to `order` when it turns black. After the loop, reverse `order`.

```diff
      color[u] = black
+     order = append(order, u)
      return false
```

```go
func findOrder(numCourses int, prerequisites [][]int) []int {
	g := make([][]int, numCourses)
	for _, p := range prerequisites {
		g[p[1]] = append(g[p[1]], p[0])
	}
	color := make([]int, numCourses)
	order := make([]int, 0, numCourses)
	var hasCycle func(u int) bool
	hasCycle = func(u int) bool {
		color[u] = gray
		for _, v := range g[u] {
			if color[v] == gray {
				return true
			}
			if color[v] == white && hasCycle(v) {
				return true
			}
		}
		color[u] = black
		order = append(order, u) // everything after u is already in order
		return false
	}
	for c := 0; c < numCourses; c++ {
		if color[c] == white && hasCycle(c) {
			return []int{}
		}
	}
	for i, j := 0, len(order)-1; i < j; i, j = i+1, j-1 {
		order[i], order[j] = order[j], order[i]
	}
	return order
}
```

## 4. Topological order from in-degrees

**Problem:** LC 210 again, solved the way you would by hand.

Section 3 needs recursion, and its order appears only after the whole walk, reversed. It also can't answer "how many semesters" or "the smallest valid order", because finish times say nothing about which courses could be taken together. Plain BFS doesn't help either. With edges `0 → 1`, `1 → 2`, `2 → 3` and `0 → 3`, BFS from 0 outputs 0, 1, 3, 2: course 3 is reached directly from 0 before its prerequisite 2.

By hand, you would first take every course with no prerequisites. Taking a course removes it as a prerequisite from the courses that need it. Any course whose prerequisites are now all taken becomes available. Repeat until nothing is available.

The number of unmet prerequisites of a course is its in-degree: the count of edges pointing into it. A queue holds the available courses. This is Kahn's algorithm, and it is BFS from [Part 1, section 4](01-traversal.md) with a different reason to enqueue: a node goes in when its in-degree drops to 0, not when it is first seen.

![In-degrees and the queue after each course is taken](assets/ordering/kahn.svg)

```go
func findOrder(numCourses int, prerequisites [][]int) []int {
	g := make([][]int, numCourses)
	indeg := make([]int, numCourses)
	for _, p := range prerequisites {
		g[p[1]] = append(g[p[1]], p[0])
		indeg[p[0]]++
	}
	queue := []int{}
	for c := 0; c < numCourses; c++ {
		if indeg[c] == 0 {
			queue = append(queue, c) // no prerequisites
		}
	}
	order := make([]int, 0, numCourses)
	for len(queue) > 0 {
		u := queue[0]
		queue = queue[1:]
		order = append(order, u)
		for _, v := range g[u] {
			indeg[v]-- // u is taken
			if indeg[v] == 0 {
				queue = append(queue, v)
			}
		}
	}
	if len(order) < numCourses {
		return []int{} // the rest wait on each other: a cycle
	}
	return order
}
```

Cycle detection comes free. Courses on a cycle each wait for another course on the same cycle, so their in-degree never reaches 0 and they never enter the queue. If `order` ends up shorter than `numCourses`, there was a cycle.

The two methods side by side:

| | Finish times (section 3) | In-degrees (section 4) |
| --- | --- | --- |
| Walk | DFS, recursive | BFS, a queue |
| A course is placed when | everything after it is finished | everything before it is taken |
| Cycle shows up as | an edge into a gray node | fewer than `n` courses output |
| Smallest order | not directly | replace the queue with a min-heap |
| Number of semesters | not directly | one layer per round, as in Part 1 section 4 |

Both are `O(V + E)`. Use finish times when you are already writing a DFS, and in-degrees when the order itself, or the rounds, matter.

## 5. Nodes that cannot reach a cycle

**Problem ([LC 802 Find Eventual Safe States](https://leetcode.com/problems/find-eventual-safe-states/)):** a node is safe if every path from it ends at a node with no outgoing edges. Return all safe nodes in increasing order.

```text
Input:  graph = [[1,2],[2,3],[5],[0],[5],[],[]]
Output: [2,4,5,6]        (0, 1 and 3 can loop 0 → 1 → 3 → 0)
```

A node is unsafe exactly when some path from it reaches a cycle. That is section 2's question asked of every node separately, and the colors already hold the answer. A node that turns black finished without reaching a gray node, so it is safe. A node that is still gray when the walk returns sits on or leads into a cycle.

**What we tweak:** section 2's `hasCycle` becomes `safe`, which returns the opposite answer. The main change is that it may be called on a node already visited: a black node is safe and a gray one is not. The early `return false` leaves `u` gray on purpose, which marks it unsafe for later calls.

```diff
- hasCycle = func(u int) bool {
+ safe = func(u int) bool {
+     if color[u] != white {
+         return color[u] == black
+     }
      color[u] = gray
      for _, v := range g[u] {
-         if color[v] == gray { return true }
-         if color[v] == white && hasCycle(v) { return true }
+         if !safe(v) { return false } // u stays gray: unsafe
      }
      color[u] = black
-     return false
+     return true
```

```go
func eventualSafeNodes(graph [][]int) []int {
	n := len(graph)
	color := make([]int, n)
	var safe func(u int) bool
	safe = func(u int) bool {
		if color[u] != white {
			return color[u] == black
		}
		color[u] = gray
		for _, v := range graph[u] {
			if !safe(v) {
				return false
			}
		}
		color[u] = black
		return true
	}
	res := []int{}
	for u := 0; u < n; u++ {
		if safe(u) {
			res = append(res, u)
		}
	}
	return res
}
```

Each node is entered once, so this is `O(V + E)`, and scanning `u` from 0 up returns the nodes already sorted.

## 6. Ordering letters from a sorted word list

**Problem ([LC 269 Alien Dictionary](https://leetcode.com/problems/alien-dictionary/)):** words are sorted by an unknown alphabet. Return any letter order consistent with them, or `""` if none exists.

```text
Input:  words = ["wrt","wrf","er","ett","rftt"]
Output: "wertf"
```

Compare two neighboring words, like `"wrt"` and `"wrf"`. They agree until the first position where they differ, `t` against `f`. So `t` comes before `f`. Nothing after that position tells you anything. Each neighboring pair gives at most one edge, and the answer is a topological order of the letters, which section 4 produces.

There is one input with no answer that has no cycle: a word followed by its own prefix, like `"abc"` then `"ab"`. No alphabet sorts a longer word before its prefix, so return `""`.

**What we tweak:** section 4's Kahn loop is unchanged. What changes is how the graph is built. Nodes are letters, so `g` and `indeg` become maps keyed by `byte`. Every letter in any word gets an in-degree entry, even with no edges, so it appears in the output. A `seenEdge` set stops the same pair from being counted twice in `indeg`.

```go
func alienOrder(words []string) string {
	g := map[byte][]byte{}
	indeg := map[byte]int{}
	for _, w := range words {
		for i := 0; i < len(w); i++ {
			indeg[w[i]] += 0 // every letter is a node
		}
	}
	seenEdge := map[[2]byte]bool{}
	for i := 0; i+1 < len(words); i++ {
		a, b := words[i], words[i+1]
		j := 0
		for j < len(a) && j < len(b) && a[j] == b[j] {
			j++
		}
		if j == len(a) || j == len(b) { // one word is a prefix of the other
			if len(a) > len(b) {
				return ""
			}
			continue
		}
		e := [2]byte{a[j], b[j]}
		if !seenEdge[e] {
			seenEdge[e] = true
			g[a[j]] = append(g[a[j]], b[j])
			indeg[b[j]]++
		}
	}
	queue := []byte{}
	for c, d := range indeg {
		if d == 0 {
			queue = append(queue, c)
		}
	}
	out := []byte{}
	for len(queue) > 0 {
		u := queue[0]
		queue = queue[1:]
		out = append(out, u)
		for _, v := range g[u] {
			indeg[v]--
			if indeg[v] == 0 {
				queue = append(queue, v)
			}
		}
	}
	if len(out) < len(indeg) {
		return "" // cycle
	}
	return string(out)
}
```

> [!NOTE]
> Ranging over `indeg` visits letters in a random order, so the output can differ between runs. Any valid order is accepted. If you need the same output every time, sort the starting letters or use a min-heap.

## 7. Two-coloring

**Problem ([LC 785 Is Graph Bipartite?](https://leetcode.com/problems/is-graph-bipartite/)):** can the nodes be split into two groups so that every edge joins the two groups?

```text
Input:  graph = [[1,3],[0,2],[1,3],[0,2]]
Output: true         ({0, 2} and {1, 3})

Input:  graph = [[1,2,3],[0,2],[0,1,3],[0,2]]
Output: false        (0, 1, 2 is a triangle)
```

By hand, put the start node in group 0. Its neighbors are forced into group 1, their neighbors into group 0, and so on. Nothing is ever a choice, so the only way to fail is a neighbor that was already forced into your own group. That happens exactly when the graph has a cycle of odd length, like the triangle.

![Coloring alternates along every edge; an odd cycle forces two neighbors into the same group](assets/ordering/bipartite.svg)

**What we tweak:** [Part 1's `bfsDist`](01-traversal.md), where `dist[v] = dist[u] + 1`. The group is just `dist` mod 2, so `color` replaces `dist`, with `-1` still meaning unseen, and the assignment becomes `1 - color[u]`. A new `else if` catches a seen neighbor in the same group. An outer loop starts again from every uncolored node, as in Part 1 section 8, because the graph may be disconnected.

```diff
- if dist[v] == -1 {
-     dist[v] = dist[u] + 1
+ if color[v] == -1 {
+     color[v] = 1 - color[u]
      queue = append(queue, v)
+ } else if color[v] == color[u] {
+     return false
  }
```

:: tab BFS
```go
func isBipartite(graph [][]int) bool {
	n := len(graph)
	color := make([]int, n)
	for i := range color {
		color[i] = -1
	}
	for s := 0; s < n; s++ {
		if color[s] != -1 {
			continue
		}
		color[s] = 0
		queue := []int{s}
		for len(queue) > 0 {
			u := queue[0]
			queue = queue[1:]
			for _, v := range graph[u] {
				if color[v] == -1 {
					color[v] = 1 - color[u]
					queue = append(queue, v)
				} else if color[v] == color[u] {
					return false // odd cycle
				}
			}
		}
	}
	return true
}
```

:: tab DFS
```go
func isBipartite(graph [][]int) bool {
	n := len(graph)
	color := make([]int, n)
	for i := range color {
		color[i] = -1
	}
	var paint func(u, c int) bool
	paint = func(u, c int) bool {
		color[u] = c
		for _, v := range graph[u] {
			if color[v] == -1 {
				if !paint(v, 1-c) {
					return false
				}
			} else if color[v] == c {
				return false // odd cycle
			}
		}
		return true
	}
	for s := 0; s < n; s++ {
		if color[s] == -1 && !paint(s, 0) {
			return false
		}
	}
	return true
}
```

Both are correct because the colors are forced: the order you visit nodes in never changes which group a node must be in.

[LC 886 Possible Bipartition](https://leetcode.com/problems/possible-bipartition/) splits `n` people, numbered from 1, into two groups so that no two people who dislike each other share a group. Build an undirected graph from the dislike pairs, subtracting 1 from each label, and call `isBipartite`.

```text
Input:  n = 4, dislikes = [[1,2],[1,3],[2,4]]
Output: true         ({1, 4} and {2, 3})
```

## 8. The four kinds of edges

Section 2 separated an edge into a gray node from an edge into a black node. A directed DFS actually sorts every edge `u → v` into four kinds, by `v`'s color when `u` scans it. [Part 4](04-connectivity-mst.md) uses these names, so here they are in one place.

| `v` when `u → v` is scanned | Kind | Meaning |
| --- | --- | --- |
| white | tree | DFS walks it and `v` becomes `u`'s child |
| gray | back | `v` is on the current path above `u`: a cycle |
| black, entered after `u` | forward | a shortcut to a finished node below `u` |
| black, entered before `u` | cross | `v` finished in a different, earlier branch |

![One directed DFS showing a tree, back, forward and cross edge](assets/ordering/edge-types.svg)

To tell forward from cross you need the time each node was entered, which Part 4 stores as `disc[u]`.

An undirected DFS produces only tree and back edges. Suppose `u – v` with `v` already finished. When `v` was being explored, it scanned `u` and would have walked into it, making `u` a descendant of `v`, not a node in some other branch. That is why section 1's parent check was enough, and why Part 4's bridge finding only has to reason about back edges.

## 9. Using every edge once

**Problem ([LC 332 Reconstruct Itinerary](https://leetcode.com/problems/reconstruct-itinerary/)):** `tickets[i] = [from, to]`. Use every ticket exactly once, starting at `"JFK"`. If several routes work, return the smallest in dictionary order.

```text
Input:  tickets = [["JFK","KUL"],["JFK","NRT"],["NRT","JFK"]]
Output: ["JFK","NRT","JFK","KUL"]
```

The obvious greedy approach, always taking the smallest next airport, fails on this example. From JFK it takes KUL, and KUL has no tickets out, so the route is stuck with two tickets unused.

Look at what that dead end tells you. Any route that uses every ticket must end at KUL, because once you arrive there you can't leave. So write KUL down as the last stop, back up to JFK, and try its next ticket: NRT, then back to JFK. JFK now has no tickets left, so it is finished and goes in front of KUL. Then NRT finishes, then the starting JFK.

This is DFS that records a node when it finishes, exactly like section 3. The difference is what gets used up. Section 3 marks nodes so each is visited once. Here each ticket is used once, and an airport can be visited many times.

![Greedy reaches KUL first; recording airports as they finish puts KUL last](assets/ordering/itinerary.svg)

**What we tweak:** section 3's DFS without `color`. The loop over `g[u]` becomes "while `u` has unused tickets, remove the smallest and follow it". Removing it from the slice is what marks it used. `u` is appended when its tickets run out, and the list is reversed at the end, as in section 3.

```diff
- color[u] = gray
- for _, v := range g[u] {
-     if color[v] == white { visit(v) }
- }
- color[u] = black
+ for len(g[u]) > 0 {
+     v := g[u][0]
+     g[u] = g[u][1:] // use the ticket
+     visit(v)
+ }
  order = append(order, u)
```

```go
func findItinerary(tickets [][]string) []string {
	g := map[string][]string{}
	for _, t := range tickets {
		g[t[0]] = append(g[t[0]], t[1])
	}
	for from := range g {
		sort.Strings(g[from]) // smallest destination first
	}
	route := []string{}
	var visit func(u string)
	visit = func(u string) {
		for len(g[u]) > 0 {
			v := g[u][0]
			g[u] = g[u][1:] // use the ticket
			visit(v)
		}
		route = append(route, u) // no tickets left from u
	}
	visit("JFK")
	for i, j := 0, len(route)-1; i < j; i, j = i+1, j-1 {
		route[i], route[j] = route[j], route[i]
	}
	return route
}
```

A route that uses every edge once is an Eulerian path, and this procedure is Hierholzer's algorithm. It is `O(E log E)` because of the sort. One exists when the edges are connected and every node has as many edges in as out, except that the start may have one extra out and the end one extra in. LC 332 guarantees a valid itinerary, so the code does not check this.

> [!NOTE]
> The similar-sounding question, a path that visits every node once (a Hamiltonian path), has no known polynomial algorithm. For `n` up to about 16, it is solved with [bitmask DP](../dynamic-programming/10-bitmask.md).

## 10. Go pitfalls

- Define `white`, `gray`, `black` as constants. Bare `0`, `1`, `2` scattered through the code are easy to mix up.
- `for c, d := range indeg` over a map gives a new order each run. Tests that compare against one exact order will fail randomly.
- `g[u] = g[u][1:]` on a map value works because it assigns the new slice back into the map. Taking `list := g[u]` and slicing `list` does not change `g[u]`.
- `color[s] == white && hasCycle(s)` relies on `&&` short-circuiting: `hasCycle` runs only on white nodes.
- Recursion depth is not a problem in Go (see the tip in [Part 1, section 3](01-traversal.md)).

## 11. Cheat sheet

| Problem says | Use | Section |
| --- | --- | --- |
| is it a tree, cycle in an undirected graph | DFS with a parent | 1 |
| can all tasks finish, cycle in a directed graph | three colors, edge into gray | 2 |
| order tasks with dependencies | DFS finish order reversed, or Kahn | 3, 4 |
| smallest order, number of rounds | Kahn with a heap, or layers | 4 |
| nodes that never reach a cycle | three colors, black means safe | 5 |
| order derived from sorted words | one edge per neighboring pair, then Kahn | 6 |
| two groups, no edge inside a group | two-coloring | 7 |
| use every edge once | record on finish, remove used edges | 9 |

## 12. Problem index

| Problem | Section | Idea |
| --- | --- | --- |
| [LC 261 Graph Valid Tree](https://leetcode.com/problems/graph-valid-tree/) | 1 | seen neighbor that is not the parent |
| [LC 207 Course Schedule](https://leetcode.com/problems/course-schedule/) | 2 | edge into a gray node |
| [LC 210 Course Schedule II](https://leetcode.com/problems/course-schedule-ii/) | 3, 4 | reversed finish order, or Kahn |
| [LC 802 Find Eventual Safe States](https://leetcode.com/problems/find-eventual-safe-states/) | 5 | black means safe |
| [LC 269 Alien Dictionary](https://leetcode.com/problems/alien-dictionary/) | 6 | first differing letter gives an edge |
| [LC 785 Is Graph Bipartite?](https://leetcode.com/problems/is-graph-bipartite/) | 7 | `color[v] = 1 - color[u]` |
| [LC 886 Possible Bipartition](https://leetcode.com/problems/possible-bipartition/) | 7 | build the dislike graph, then color |
| [LC 332 Reconstruct Itinerary](https://leetcode.com/problems/reconstruct-itinerary/) | 9 | Hierholzer: record airports on finish |

Next: [Part 3, shortest paths](03-shortest-paths.md).
