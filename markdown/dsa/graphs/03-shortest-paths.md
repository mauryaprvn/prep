# Part 3: Shortest Paths

[Part 1, section 4](01-traversal.md) showed why BFS distances are right: the queue holds nodes of distance `d` and then `d + 1`, because every edge adds exactly 1. Sections 1 to 3 keep that and change where the search starts and ends. From section 4 on, edges have costs, and each section fixes the loop for the costs the one before it gets wrong.

## 1. Many starting points

**Problem ([LC 994 Rotting Oranges](https://leetcode.com/problems/rotting-oranges/)):** in a grid, `2` is a rotten orange, `1` a fresh one and `0` an empty cell. Every minute, each fresh orange next to a rotten one rots. Return the minutes until no fresh orange is left, or `-1` if some never rot.

```text
Input:  grid = [[2,1,1],
                [1,1,0],
                [0,1,1]]
Output: 4
```

Each fresh orange rots at a time equal to its distance from the nearest rotten orange. Running one BFS per rotten orange and taking the minimum works, but costs one full BFS per source. Instead, put every rotten orange in the queue before the loop starts, all at distance 0. The queue still holds distance `d` nodes followed by `d+1` nodes, so each cell is still reached first by its nearest source.

![Two rotten oranges spread at once; each cell shows the minute it rots](assets/shortest-paths/rotting.svg)

**What we tweak:** Part 1's grid BFS, with two changes. The queue starts with every rotten orange instead of one cell. The loop runs one layer per round, as in Part 1 section 4, because the answer is the number of rounds. A `fresh` counter tells you at the end whether any orange was never reached. Setting a cell to `2` marks it as seen.

```diff
- dist[src] = 0
- queue := []int{src}
+ for every cell with grid[r][c] == 2 {
+     queue = append(queue, cell{r, c}) // all sources at distance 0
+ }
```

```go
func orangesRotting(grid [][]int) int {
	rows, cols := len(grid), len(grid[0])
	type cell struct{ r, c int }
	queue := []cell{}
	fresh := 0
	for r := 0; r < rows; r++ {
		for c := 0; c < cols; c++ {
			switch grid[r][c] {
			case 2:
				queue = append(queue, cell{r, c})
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
				grid[nr][nc] = 2 // rotten now, so never enqueued again
				fresh--
				queue = append(queue, cell{nr, nc})
			}
		}
		minutes++
	}
	if fresh > 0 {
		return -1
	}
	return minutes
}
```

The loop condition checks `fresh > 0` so that the last round, which rots nothing, is not counted. With no fresh oranges at the start, the answer is 0.

[LC 542 01 Matrix](https://leetcode.com/problems/01-matrix/) is the same idea: every `0` is a source, and the answer is each cell's distance to its nearest `0`. Use a `dist` grid with `-1` for unseen, as in Part 1 section 4.

```text
Input:  mat = [[0,0,0],[0,1,0],[1,1,1]]
Output: [[0,0,0],[0,1,0],[1,2,1]]
```

## 2. Word Ladder

**Problem ([LC 127 Word Ladder](https://leetcode.com/problems/word-ladder/)):** change `beginWord` into `endWord` one letter at a time. Every word along the way must be in `wordList`. Return the number of words in the shortest sequence, or 0 if none exists.

```text
Input:  beginWord = "hit", endWord = "cog",
        wordList = ["hot","dot","dog","lot","log","cog"]
Output: 5          ("hit" → "hot" → "dot" → "dog" → "cog")
```

**What we tweak:** [Part 1's Open the Lock](01-traversal.md) with words as nodes. There, a combination had 8 neighbors and a dead end was never enqueued. Here a word of length `L` has up to `26 × L` neighbors, made by changing one letter, and a neighbor is enqueued only if it is in the word list. The count starts at 1 because the answer counts words, not moves.

```diff
- for i := 0; i < 4; i++ {
-     for _, step := range []int{1, 9} {
+ for i := range b {
+     for ch := byte('a'); ch <= 'z'; ch++ {
      ...
-         if _, ok := dist[next]; ok || dead[next] {
+         if _, ok := dist[next]; ok || !words[next] {
```

```go
func ladderLength(beginWord, endWord string, wordList []string) int {
	words := map[string]bool{}
	for _, w := range wordList {
		words[w] = true
	}
	if !words[endWord] {
		return 0
	}
	dist := map[string]int{beginWord: 1}
	queue := []string{beginWord}
	for len(queue) > 0 {
		cur := queue[0]
		queue = queue[1:]
		if cur == endWord {
			return dist[cur]
		}
		b := []byte(cur)
		for i := range b {
			orig := b[i]
			for ch := byte('a'); ch <= 'z'; ch++ {
				b[i] = ch
				next := string(b)
				if _, ok := dist[next]; ok || !words[next] {
					continue
				}
				dist[next] = dist[cur] + 1
				queue = append(queue, next)
			}
			b[i] = orig // restore before changing the next position
		}
	}
	return 0
}
```

Generating `26 × L` candidates and looking each up in the set costs `O(26 × L²)` per word, since building each string costs `L`. Comparing every pair of words instead costs `O(N² × L)`, which is slower when the list is long.

## 3. Searching from both ends

**Problem:** LC 127 again, when the list is large and the answer is long.

A BFS that finds a path of length `d`, where each node has `b` neighbors, can look at about `b^d` nodes. Start a second BFS from `endWord` and grow both until they meet. Each only has to cover half the distance, so together they look at about `2 × b^(d/2)` nodes. With `b = 10` and `d = 6`, that is 2,000 nodes instead of 1,000,000.

![One search covers the whole distance; two searches each cover half](assets/shortest-paths/bidirectional.svg)

**What we tweak:** section 2 kept one queue. Now there are two frontiers, `front` and `back`, stored as sets so that "does this word touch the other side?" is one lookup. Each round expands the smaller frontier by one layer. If a neighbor is already in the other frontier, the two searches have met and the path length is known.

```go
func ladderLength(beginWord, endWord string, wordList []string) int {
	words := map[string]bool{}
	for _, w := range wordList {
		words[w] = true
	}
	if !words[endWord] {
		return 0
	}
	front := map[string]bool{beginWord: true}
	back := map[string]bool{endWord: true}
	seen := map[string]bool{beginWord: true, endWord: true}
	for length := 1; len(front) > 0 && len(back) > 0; length++ {
		if len(front) > len(back) {
			front, back = back, front // always grow the smaller side
		}
		next := map[string]bool{}
		for w := range front {
			b := []byte(w)
			for i := range b {
				orig := b[i]
				for ch := byte('a'); ch <= 'z'; ch++ {
					b[i] = ch
					s := string(b)
					if back[s] {
						return length + 1 // the two searches meet
					}
					if words[s] && !seen[s] {
						seen[s] = true
						next[s] = true
					}
				}
				b[i] = orig
			}
		}
		front = next
	}
	return 0
}
```

`length` counts the words on the path covered so far by both searches together. Swapping `front` and `back` is safe because changing one letter works the same in both directions.

> [!NOTE]
> This needs a known single target and edges that can be walked backwards. It does not help with multi-source problems like section 1 or with "reach any cell that satisfies a condition".

## 4. Edges that cost 0 or 1

**Problem ([LC 2290 Minimum Obstacle Removal to Reach Corner](https://leetcode.com/problems/minimum-obstacle-removal-to-reach-corner/)):** in a grid, `0` is an empty cell and `1` an obstacle you may remove. Moving between cells is free, and you move up, down, left or right. Return the fewest obstacles to remove to get from the top-left to the bottom-right.

```text
Input:  grid = [[0,1,1],
                [1,1,0],
                [1,1,0]]
Output: 2
```

Think of stepping onto a cell as an edge whose cost is that cell's value: 0 for an empty cell, 1 for an obstacle. Plain BFS counts every edge as 1, so it would minimize steps, not removals.

Edges now have costs, so the loop needs a new step, called relaxing an edge. You keep the best cost found so far for every node in `dist`, starting at infinity. When you stand at `u` with an edge `u → v` of cost `w`, and `dist[u] + w < dist[v]`, you have found a cheaper way to `v`, so you update `dist[v]`. BFS did the same, where `w` was always 1 and the first update was always the last.

Now the order. BFS worked because the queue held nodes in order of distance. A 0-cost edge leads to a node at the same distance as `u`, so it belongs at the front of the queue, next to `u`'s own layer. A 1-cost edge leads to the next layer, which belongs at the back. A queue you can push onto at both ends is a deque, and this is called 0-1 BFS.

![Obstacles removed to reach each cell; free moves keep the count, obstacles add one](assets/shortest-paths/zero-one.svg)

**What we tweak:** Part 1's grid BFS. `dist` starts at `math.MaxInt` instead of `-1`, and "first time seen" becomes the relax test, since a node can now improve after it was first reached. The single queue becomes a deque. Go has no deque type, so the code uses two slices: `front` is a stack for 0-cost pushes, and `back` is a queue for 1-cost pushes. Pop from `front` while it has anything.

```diff
- if dist[nr][nc] == -1 {
-     dist[nr][nc] = dist[cur.r][cur.c] + 1
-     queue = append(queue, cell{nr, nc})
+ w := grid[nr][nc]
+ if dist[cur.r][cur.c]+w < dist[nr][nc] { // relax
+     dist[nr][nc] = dist[cur.r][cur.c] + w
+     if w == 0 {
+         front = append(front, cell{nr, nc})
+     } else {
+         back = append(back, cell{nr, nc})
+     }
```

```go
func minimumObstacles(grid [][]int) int {
	rows, cols := len(grid), len(grid[0])
	dist := make([][]int, rows)
	for r := range dist {
		dist[r] = make([]int, cols)
		for c := range dist[r] {
			dist[r][c] = math.MaxInt
		}
	}
	type cell struct{ r, c int }
	dist[0][0] = 0
	var front, back []cell // front: stack for cost 0, back: queue for cost 1
	back = append(back, cell{0, 0})
	dirs := [4][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}
	for len(front) > 0 || len(back) > 0 {
		var cur cell
		if len(front) > 0 {
			cur = front[len(front)-1]
			front = front[:len(front)-1]
		} else {
			cur = back[0]
			back = back[1:]
		}
		for _, d := range dirs {
			nr, nc := cur.r+d[0], cur.c+d[1]
			if nr < 0 || nr >= rows || nc < 0 || nc >= cols {
				continue
			}
			w := grid[nr][nc]
			if dist[cur.r][cur.c]+w < dist[nr][nc] {
				dist[nr][nc] = dist[cur.r][cur.c] + w
				if w == 0 {
					front = append(front, cell{nr, nc})
				} else {
					back = append(back, cell{nr, nc})
				}
			}
		}
	}
	return dist[rows-1][cols-1]
}
```

This is `O(V + E)`, like BFS. A cell can be pushed more than once if its distance improves, but a 0/1 cost limits that to a small constant.

[LC 1368 Minimum Cost to Make at Least One Valid Path in a Grid](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/) has the same shape: following a cell's arrow costs 0, and changing it costs 1.

```text
Input:  grid = [[1,1,3],[3,2,2],[1,1,4]]     (1 right, 2 left, 3 down, 4 up)
Output: 0
```

## 5. Any non-negative costs: Dijkstra

**Problem ([LC 743 Network Delay Time](https://leetcode.com/problems/network-delay-time/)):** `times[i] = [u, v, w]` means a signal takes `w` time to travel from node `u` to node `v`. Nodes are numbered 1 to `n`. A signal starts at node `k`. How long until every node has it? Return `-1` if some node never gets it.

```text
Input:  times = [[2,1,1],[2,3,1],[3,4,1]], n = 4, k = 2
Output: 2
```

The answer is the largest shortest-path distance from `k`. With costs other than 0 and 1, a deque no longer keeps nodes in distance order, so use a structure that always hands you the smallest distance: a min-heap.

Why is that enough? When you pop the node `u` with the smallest `dist` of anything in the heap, any other route to `u` must leave through some node still in the heap, which already costs at least as much, and costs can't be negative. So `dist[u]` is final the moment it is popped. This is Dijkstra's algorithm.

**What we tweak:** section 4's deque becomes a min-heap of `(node, dist)` pairs. The relax step is the same, and every improvement pushes a new pair. Go's `container/heap` has no way to lower the value of an entry already in the heap, so the old, larger pair for the same node stays behind. When it is popped later its `dist` is bigger than `dist[u]`, and the loop skips it.

```diff
- if len(front) > 0 { cur = pop front } else { cur = pop back }
+ it := heap.Pop(h).(Item)
+ if it.dist > dist[it.node] {
+     continue // a stale copy: this node already has a smaller dist
+ }
  ...
- if w == 0 { front = append(...) } else { back = append(...) }
+ heap.Push(h, Item{e.to, dist[e.to]})
```

```go
type Edge struct{ to, w int }
type Item struct{ node, dist int }
type MinHeap []Item

func (h MinHeap) Len() int           { return len(h) }
func (h MinHeap) Less(i, j int) bool { return h[i].dist < h[j].dist }
func (h MinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)        { *h = append(*h, x.(Item)) }
func (h *MinHeap) Pop() any {
	old := *h
	it := old[len(old)-1]
	*h = old[:len(old)-1]
	return it
}

const INF = math.MaxInt / 2 // room to add a weight without overflow

func dijkstra(g [][]Edge, src int) []int {
	dist := make([]int, len(g))
	for i := range dist {
		dist[i] = INF
	}
	dist[src] = 0
	h := &MinHeap{{src, 0}}
	for h.Len() > 0 {
		it := heap.Pop(h).(Item)
		u := it.node
		if it.dist > dist[u] {
			continue // stale copy
		}
		for _, e := range g[u] {
			if dist[u]+e.w < dist[e.to] {
				dist[e.to] = dist[u] + e.w
				heap.Push(h, Item{e.to, dist[e.to]})
			}
		}
	}
	return dist
}

func networkDelayTime(times [][]int, n, k int) int {
	g := make([][]Edge, n+1) // nodes are 1..n; index 0 is unused
	for _, t := range times {
		g[t[0]] = append(g[t[0]], Edge{t[1], t[2]})
	}
	dist := dijkstra(g, k)
	ans := 0
	for v := 1; v <= n; v++ {
		if dist[v] == INF {
			return -1
		}
		ans = max(ans, dist[v])
	}
	return ans
}
```

![Node b is pushed twice; the cheaper copy settles it and the other is skipped](assets/shortest-paths/dijkstra-stale.svg)

Each edge can push at most one pair, so the heap holds at most `E` pairs and each push or pop costs `O(log E)`, which is `O(log V)` since `E ≤ V²`. The total is `O((V + E) log V)`.

> [!WARNING]
> A node's distance is final when it is popped, not when it is pushed. Marking nodes as done when they are pushed, as BFS does, is the most common Dijkstra bug: a later, cheaper route to the node gets ignored.

> [!CAUTION]
> Dijkstra is wrong with negative edge costs. A negative edge found later could lower the distance of a node already popped and treated as final. Use Bellman-Ford (section 7) instead.

> [!TIP]
> If you only need the distance to one target, return when the target is popped. That is the first moment its distance is final.

## 6. Changing what a path costs

**Problem ([LC 1631 Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/)):** a path's effort is the largest height difference between two consecutive cells on it. Return the smallest effort to get from the top-left to the bottom-right.

```text
Input:  heights = [[1,2,2],[3,8,2],[5,3,5]]
Output: 2          (1 → 3 → 5 → 3 → 5, largest step 2)
```

The cost of a path is now its largest step, not the sum of its steps. Dijkstra still works, because its argument only needs one thing: extending a path never makes its cost smaller. `max(effort, step)` is never smaller than `effort`, so the smallest effort in the heap is still final when popped.

**What we tweak:** section 5's relax step. `dist[u] + e.w` becomes `max(effort, step)`. The node is a grid cell, so the heap item holds `r, c` instead of a node number.

```diff
- if dist[u]+e.w < dist[e.to] {
-     dist[e.to] = dist[u] + e.w
+ step := abs(heights[nr][nc] - heights[cur.r][cur.c])
+ e := max(cur.effort, step)
+ if e < effort[nr][nc] {
+     effort[nr][nc] = e
```

```go
type cellItem struct{ r, c, effort int }
type CellHeap []cellItem

func (h CellHeap) Len() int           { return len(h) }
func (h CellHeap) Less(i, j int) bool { return h[i].effort < h[j].effort }
func (h CellHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *CellHeap) Push(x any)        { *h = append(*h, x.(cellItem)) }
func (h *CellHeap) Pop() any {
	old := *h
	it := old[len(old)-1]
	*h = old[:len(old)-1]
	return it
}

func minimumEffortPath(heights [][]int) int {
	rows, cols := len(heights), len(heights[0])
	effort := make([][]int, rows)
	for r := range effort {
		effort[r] = make([]int, cols)
		for c := range effort[r] {
			effort[r][c] = INF
		}
	}
	effort[0][0] = 0
	h := &CellHeap{{0, 0, 0}}
	dirs := [4][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}
	for h.Len() > 0 {
		cur := heap.Pop(h).(cellItem)
		if cur.effort > effort[cur.r][cur.c] {
			continue
		}
		if cur.r == rows-1 && cur.c == cols-1 {
			return cur.effort
		}
		for _, d := range dirs {
			nr, nc := cur.r+d[0], cur.c+d[1]
			if nr < 0 || nr >= rows || nc < 0 || nc >= cols {
				continue
			}
			step := abs(heights[nr][nc] - heights[cur.r][cur.c])
			e := max(cur.effort, step)
			if e < effort[nr][nc] {
				effort[nr][nc] = e
				heap.Push(h, cellItem{nr, nc, e})
			}
		}
	}
	return 0
}

func abs(x int) int {
	if x < 0 {
		return -x
	}
	return x
}
```

The same change covers other path costs, as long as extending a path never improves it:

| Path cost | Relax with | Heap |
| --- | --- | --- |
| sum of weights | `dist[u] + w` | min |
| largest step ([LC 1631](https://leetcode.com/problems/path-with-minimum-effort/), [LC 778](https://leetcode.com/problems/swim-in-rising-water/)) | `max(dist[u], w)` | min |
| product of probabilities ([LC 1514](https://leetcode.com/problems/path-with-maximum-probability/)) | `dist[u] * p` | max |

For LC 1514 the best path has the largest probability. Multiplying by `p ≤ 1` never makes a path more likely, so a max-heap gives the same guarantee.

```text
Input:  n = 3, edges = [[0,1],[1,2],[0,2]], succProb = [0.5,0.5,0.2], start = 0, end = 2
Output: 0.25000        (0 → 1 → 2 is 0.5 × 0.5, better than 0.2)
```

LC 778 is LC 1631 with a different step cost: entering a cell costs its own height, and the path cost is still the largest one.

```text
Input:  grid = [[0,2],[1,3]]
Output: 3          (you can't reach the corner until the water is at height 3)
```

## 7. Negative costs: Bellman-Ford

**Problem:** shortest distances from one source when some edges cost less than 0. If a cycle has negative total cost, report it, since going around it forever makes the cost unbounded.

```text
Input:  n = 3, edges = [[0,1,4],[0,2,5],[2,1,-3]], src = 0
Output: dist = [0, 2, 5]        (0 → 2 → 1 costs 5 - 3 = 2)
```

Dijkstra would pop node 1 at cost 4 and call it final before it sees the `-3` edge. Without an order you can trust, drop the order: relax every edge, and repeat.

After one round over all edges, every node whose shortest path has 1 edge has its final distance. After the second round, every node whose shortest path has at most 2 edges does, because its path is a 1-edge path plus one more edge, and that edge was relaxed in round 2. A shortest path never repeats a node, so it has at most `V - 1` edges, and `V - 1` rounds are enough.

If a round after that still improves something, some path keeps getting cheaper as it gets longer, which only happens with a negative cycle.

**What we tweak:** section 5's loop, with the heap removed. Instead of choosing which node to relax next, relax every edge, `V - 1` times. The edges come as a flat list, because the loop never asks for one node's neighbors.

```go
func bellmanFord(n int, edges [][]int, src int) ([]int, bool) {
	dist := make([]int, n)
	for i := range dist {
		dist[i] = INF
	}
	dist[src] = 0
	for round := 1; round < n; round++ {
		for _, e := range edges {
			u, v, w := e[0], e[1], e[2]
			if dist[u] != INF && dist[u]+w < dist[v] {
				dist[v] = dist[u] + w
			}
		}
	}
	for _, e := range edges { // one more round: any change means a negative cycle
		u, v, w := e[0], e[1], e[2]
		if dist[u] != INF && dist[u]+w < dist[v] {
			return dist, false
		}
	}
	return dist, true
}
```

It costs `O(V × E)`, far more than Dijkstra, so use it only when costs can be negative or when the number of edges on the path is limited (next section).

> [!WARNING]
> Keep the `dist[u] != INF` check. Without it, `INF + (-3)` looks smaller than `INF`, and an unreachable node starts "reaching" others.

## 8. At most k edges

**Problem ([LC 787 Cheapest Flights Within K Stops](https://leetcode.com/problems/cheapest-flights-within-k-stops/)):** `flights[i] = [from, to, price]`. Return the cheapest price from `src` to `dst` with at most `k` stops, or `-1`.

```text
Input:  n = 3, flights = [[0,1,100],[1,2,100],[0,2,500]], src = 0, dst = 2, k = 0
Output: 500        (0 → 1 → 2 costs 200 but has 1 stop)
```

`k` stops means at most `k + 1` flights. Section 7 already counts edges: after round `t`, `dist` holds the cheapest cost using at most `t` edges. So run `k + 1` rounds and stop.

There is one catch. Within a round, section 7 reads `dist` values that were already updated earlier in the same round. In the example, round 1 relaxes `0 → 1` and sets `dist[1] = 100`, then relaxes `1 → 2` using that new value and sets `dist[2] = 200`. That is two flights in one round. Section 7 didn't care, because more edges only helped it. Here it breaks the limit.

![With a copy each round adds one flight; without it, one round can chain two](assets/shortest-paths/flights-rounds.svg)

**What we tweak:** section 7's loop runs `k + 1` rounds instead of `n - 1`. At the start of each round, copy `dist` into `prev`, and relax edges reading only from `prev`. Now each round adds exactly one flight. The negative cycle check goes away.

```diff
- for round := 1; round < n; round++ {
+ for round := 1; round <= k+1; round++ {
+     prev := append([]int(nil), dist...)
      for _, e := range edges {
-         if dist[u] != INF && dist[u]+w < dist[v] {
-             dist[v] = dist[u] + w
+         if prev[u] != INF && prev[u]+w < dist[v] {
+             dist[v] = prev[u] + w
```

```go
func findCheapestPrice(n int, flights [][]int, src, dst, k int) int {
	dist := make([]int, n)
	for i := range dist {
		dist[i] = INF
	}
	dist[src] = 0
	for round := 1; round <= k+1; round++ {
		prev := append([]int(nil), dist...) // costs using at most round-1 flights
		for _, f := range flights {
			u, v, w := f[0], f[1], f[2]
			if prev[u] != INF && prev[u]+w < dist[v] {
				dist[v] = prev[u] + w
			}
		}
	}
	if dist[dst] == INF {
		return -1
	}
	return dist[dst]
}
```

This is `O(k × E)` time and `O(n)` extra space.

> [!NOTE]
> Why not Dijkstra? Dijkstra keeps only the cheapest way to reach each city. A cheap route that used many stops can block a pricier route with fewer stops, which you may need later. Dijkstra works only if the node becomes `(city, stops used)`, which is the idea of the next section.

## 9. A budget in the state

**Problem ([LC 1293 Shortest Path in a Grid with Obstacles Elimination](https://leetcode.com/problems/shortest-path-in-a-grid-with-obstacles-elimination/)):** in a grid of `0` (empty) and `1` (obstacle), you may walk through at most `k` obstacles. Return the fewest steps from the top-left to the bottom-right, or `-1`.

```text
Input:  grid = [[0,0,0],[1,1,0],[0,0,0],[0,1,1],[0,0,0]], k = 1
Output: 6
```

Every step costs 1, so this is BFS, not section 4. But marking a cell as seen is wrong now. You might first reach a cell after using up your removals, and later reach it with a removal left, which could be the only way to finish. Those are different situations, so make them different nodes: the node is `(row, col, removals left)`.

**What we tweak:** [Part 1's grid BFS](01-traversal.md) with a third coordinate. `seen[r][c]` becomes `seen[r][c][left]`. Stepping onto an obstacle lowers `left` by 1, and a step that would make it negative is not allowed.

```diff
- type cell struct{ r, c int }
+ type state struct{ r, c, left int }
  ...
- if grid[nr][nc] == 1 || seen[nr][nc] {
+ left := cur.left - grid[nr][nc]
+ if left < 0 || seen[nr][nc][left] {
```

```go
func shortestPath(grid [][]int, k int) int {
	rows, cols := len(grid), len(grid[0])
	if k >= rows+cols-2 {
		return rows + cols - 2 // enough removals to walk straight
	}
	seen := make([][][]bool, rows)
	for r := range seen {
		seen[r] = make([][]bool, cols)
		for c := range seen[r] {
			seen[r][c] = make([]bool, k+1)
		}
	}
	type state struct{ r, c, left int }
	seen[0][0][k] = true
	queue := []state{{0, 0, k}}
	dirs := [4][2]int{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}
	for steps := 0; len(queue) > 0; steps++ {
		size := len(queue)
		for i := 0; i < size; i++ {
			cur := queue[0]
			queue = queue[1:]
			if cur.r == rows-1 && cur.c == cols-1 {
				return steps
			}
			for _, d := range dirs {
				nr, nc := cur.r+d[0], cur.c+d[1]
				if nr < 0 || nr >= rows || nc < 0 || nc >= cols {
					continue
				}
				left := cur.left - grid[nr][nc]
				if left < 0 || seen[nr][nc][left] {
					continue
				}
				seen[nr][nc][left] = true
				queue = append(queue, state{nr, nc, left})
			}
		}
	}
	return -1
}
```

The state space is `rows × cols × (k + 1)`, which is the cost of the search.

When a problem limits something along the path (stops, removals, fuel, keys collected), and reaching a place cheaply can leave you worse off later, add that something to the node. The same Dijkstra or BFS then works on the larger graph.

## 10. Every pair of nodes: Floyd-Warshall

**Problem ([LC 1334 Find the City With the Smallest Number of Neighbors at a Threshold Distance](https://leetcode.com/problems/find-the-city-with-the-smallest-number-of-neighbors-at-a-threshold-distance/)):** given weighted undirected edges between `n` cities, return the city with the fewest other cities within `distanceThreshold`. On a tie, return the larger city number.

```text
Input:  n = 4, edges = [[0,1,3],[1,2,1],[1,3,4],[2,3,1]], distanceThreshold = 4
Output: 3          (cities 0 and 3 each reach 2 others; 3 is larger)
```

You need the distance between every pair. Running Dijkstra from every city works. Floyd-Warshall is shorter to write when `n` is a few hundred at most.

Number the cities `0` to `n-1`. Suppose `dist[i][j]` holds the shortest path from `i` to `j` that passes only through cities `0` to `k-1` on the way. Now also allow city `k`. A path through `k` goes `i → k → j`, and both halves only need cities below `k`, so `dist[i][k] + dist[k][j]` is its cost. Keep the smaller of that and the old `dist[i][j]`. After allowing every `k`, `dist` holds all shortest paths.

```go
func findTheCity(n int, edges [][]int, distanceThreshold int) int {
	dist := make([][]int, n)
	for i := range dist {
		dist[i] = make([]int, n)
		for j := range dist[i] {
			if i != j {
				dist[i][j] = INF
			}
		}
	}
	for _, e := range edges {
		dist[e[0]][e[1]] = e[2]
		dist[e[1]][e[0]] = e[2]
	}
	for k := 0; k < n; k++ { // k must be the outer loop
		for i := 0; i < n; i++ {
			for j := 0; j < n; j++ {
				if dist[i][k]+dist[k][j] < dist[i][j] {
					dist[i][j] = dist[i][k] + dist[k][j]
				}
			}
		}
	}
	best, bestCount := -1, n+1
	for i := 0; i < n; i++ {
		count := 0
		for j := 0; j < n; j++ {
			if i != j && dist[i][j] <= distanceThreshold {
				count++
			}
		}
		if count <= bestCount { // <= so a later city wins ties
			best, bestCount = i, count
		}
	}
	return best
}
```

It costs `O(n³)` time and `O(n²)` space. `INF` is `math.MaxInt / 2`, so `INF + INF` does not overflow.

> [!WARNING]
> The `k` loop must be outermost. With `i` or `j` outside, `dist[i][k]` is read before it has been improved through the smaller cities, and some paths are missed.

## 11. Choosing an algorithm

| Edge costs | Question | Use | Time |
| --- | --- | --- | --- |
| all 1 | from one source | BFS | `O(V + E)` |
| all 1 | from the nearest of many sources | BFS with all sources queued | `O(V + E)` |
| all 1 | one source, one target, large graph | BFS from both ends | about `O(b^(d/2))` |
| 0 or 1 | from one source | 0-1 BFS | `O(V + E)` |
| 0 or more | from one source | Dijkstra | `O((V + E) log V)` |
| any, with negatives | from one source | Bellman-Ford | `O(V × E)` |
| any | at most `k` edges | `k + 1` rounds with a copy | `O(k × E)` |
| any | every pair, `n` up to a few hundred | Floyd-Warshall | `O(n³)` |

If the path is limited by a budget, add the budget to the node first, then pick from the table.

## 12. Go pitfalls

- `math.MaxInt + w` overflows to a negative number. Use `math.MaxInt / 2` as infinity when the code adds to it, or check `dist[u] != INF` before adding.
- `container/heap` needs the five methods, and `Push` and `Pop` must have pointer receivers. Call `heap.Push(h, x)` and `heap.Pop(h)`, never `h.Push(x)`, which skips the reordering.
- `heap.Pop` returns `any`. Assert the type you pushed: `heap.Pop(h).(Item)`. Pushing one type and asserting another panics.
- Several problems number nodes from 1. Size arrays `n + 1` and skip index 0.
- `prev := dist` copies the slice header, not the values. Use `append([]int(nil), dist...)` or `copy`.

## 13. Problem index

| Problem | Section | Idea |
| --- | --- | --- |
| [LC 994 Rotting Oranges](https://leetcode.com/problems/rotting-oranges/) | 1 | BFS from all rotten oranges, count rounds |
| [LC 542 01 Matrix](https://leetcode.com/problems/01-matrix/) | 1 | BFS from all zeros |
| [LC 127 Word Ladder](https://leetcode.com/problems/word-ladder/) | 2, 3 | BFS over words, then from both ends |
| [LC 2290 Minimum Obstacle Removal to Reach Corner](https://leetcode.com/problems/minimum-obstacle-removal-to-reach-corner/) | 4 | 0-1 BFS |
| [LC 1368 Minimum Cost to Make at Least One Valid Path in a Grid](https://leetcode.com/problems/minimum-cost-to-make-at-least-one-valid-path-in-a-grid/) | 4 | 0-1 BFS |
| [LC 743 Network Delay Time](https://leetcode.com/problems/network-delay-time/) | 5 | Dijkstra |
| [LC 1631 Path With Minimum Effort](https://leetcode.com/problems/path-with-minimum-effort/) | 6 | Dijkstra with `max` |
| [LC 778 Swim in Rising Water](https://leetcode.com/problems/swim-in-rising-water/) | 6 | Dijkstra with `max` |
| [LC 1514 Path with Maximum Probability](https://leetcode.com/problems/path-with-maximum-probability/) | 6 | Dijkstra with a product and a max-heap |
| [LC 787 Cheapest Flights Within K Stops](https://leetcode.com/problems/cheapest-flights-within-k-stops/) | 8 | `k + 1` Bellman-Ford rounds with a copy |
| [LC 1293 Shortest Path in a Grid with Obstacles Elimination](https://leetcode.com/problems/shortest-path-in-a-grid-with-obstacles-elimination/) | 9 | BFS on `(row, col, removals left)` |
| [LC 1334 Find the City With the Smallest Number of Neighbors at a Threshold Distance](https://leetcode.com/problems/find-the-city-with-the-smallest-number-of-neighbors-at-a-threshold-distance/) | 10 | Floyd-Warshall |

Next: [Part 4, connectivity and minimum spanning trees](04-connectivity-mst.md).
