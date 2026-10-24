# Decision Audit: Union-Find

Companion to: `union-find-disjoint-set.md` (core structure, cycle test, component count, Kruskal, Accounts Merge, dynamic islands, equations, stones, swaps, weighted DSU)

Every counterexample below was run against a brute-force checker over all small inputs. Each input is the smallest one that breaks the wrong choice (fewest nodes or operations, then smallest labels). Rows marked "safe" had no failing input, so they are alternatives that also work.

---

## 0. Choice Map

| Family | What a node is | Decision that is easy to get wrong | Problem |
|---|---|---|---|
| Core structure | an index | what `Union` attaches, how `parent` starts, what `Union` returns | all |
| Cycle test | a vertex | stream the edges or build the graph first, label range | LC 684 |
| Counting | a vertex | what is counted, `parent[]` or `Find` | LC 323, LC 1319 |
| Offline constraints | a letter | order of the two passes | LC 990 |
| Shared coordinates | a row or a column | the id space of rows and columns | LC 947 |
| Shared evidence | an account | what links two accounts | LC 721 |
| Online additions | a land cell | duplicate cells, water neighbours | LC 305 |
| Component rewrite | an index | group by `Find`, order of indexes | LC 1202 |
| Relations on the edges | a variable | compression and union must carry the ratio | LC 399 |

---

## 1. The Core Structure

```go
type DSU struct{ parent, size []int }

func NewDSU(n int) *DSU {
	d := &DSU{make([]int, n), make([]int, n)}
	for i := range d.parent {
		d.parent[i], d.size[i] = i, 1
	}
	return d
}

func (d *DSU) Find(x int) int {
	for x != d.parent[x] {
		d.parent[x] = d.parent[d.parent[x]] // path halving
		x = d.parent[x]
	}
	return x
}

func (d *DSU) Union(a, b int) bool {
	ra, rb := d.Find(a), d.Find(b)
	if ra == rb {
		return false
	}
	if d.size[ra] < d.size[rb] {
		ra, rb = rb, ra
	}
	d.parent[rb] = ra
	d.size[ra] += d.size[rb]
	return true
}
```

Argument: `parent` is a forest in which a root names its component. `Union` changes the pointer of one root, so every node below it changes component at once. The `bool` reports whether two components became one.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Attach | `parent[b] = ra` (the argument, not the root) | `n = 3`, `Union(0,1)`, `Union(2,1)`, then `Find(0)` against `Find(1)` | same root | different roots |
| 2 | Initial parent | skip the `parent[i] = i` loop | `n = 2`, no unions, `Find(0) == Find(1)` | false | true |
| 3 | Return value | `Union` returns `true` even when roots match | `Union(0,1)` twice | second call `false` | second call `true` |
| 4 | Size source | compare `size[a]`, `size[b]` instead of the roots | none up to `n = 4`, 3 unions | safe for answers | safe for answers |
| 5 | Path compression | omit it | none up to `n = 4`, 3 unions | safe for answers | safe for answers |

**Fork 1.** The loser of the size comparison is `rb`; the code must attach `rb`. With the plain version, `Union(0,1)` sets `parent[1] = 0`. `Union(2,1)` has `ra = 2`, `rb = 0`, and the wrong line sets `parent[1] = 2`. Node `1` leaves `0`'s tree:

```text
after Union(0,1):   1 -> 0          2
after Union(2,1):   0               1 -> 2      Find(0) = 0, Find(1) = 2
```

`parent[b]` is a middle node of a tree. Moving it splits the old component instead of joining two.

**Fork 2.** Go's `make` zero-fills the slice, so every node points to node `0`. The whole array is one component before any edge arrives.

**Fork 3.** Callers read the `bool` as evidence: LC 684 reads `false` as a cycle, LC 323 reads `true` as a merge. A constant `true` removes the evidence (section 2 fork 2, section 3 fork 2).

**Fork 4.** `size` is only meaningful at a root. Reading it at `a` and `b` gives a stale number when `a` is no longer a root, so the balance rule picks the wrong side. Connectivity is unaffected because either side may be attached. Only the depth changes: unions `(1,0), (2,1), ..., (7,6)` on 8 nodes leave a maximum depth of 4 with the stale read and 1 with the root read.

**Fork 5.** Compression only shortens paths. Dropping it never changes a `Find` result. It matters for speed, and it becomes unsafe in the weighted version (section 9).

---

## 2. Redundant Connection (LC 684)

**Problem ([LC 684 Redundant Connection](https://leetcode.com/problems/redundant-connection/)):** a tree on labels `1..n` gained one extra edge. Return the edge that can be removed; if several can, return the one that appears last in the input.

```text
Input:  edges = [[1,2],[1,3],[2,3]]
Output: [2,3]
```

```go
func findRedundantConnection(edges [][]int) []int {
	dsu := NewDSU(len(edges) + 1) // labels are 1..n, so n+1 slots
	for _, e := range edges {
		if !dsu.Union(e[0], e[1]) {
			return e
		}
	}
	return nil
}
```

Argument: when an edge arrives, the DSU describes the edges before it. A failed union means a path already joined the endpoints, so this edge closes the cycle. Exactly one edge fails, and it is the last cycle edge in input order.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Order | build the whole graph, DFS, return the back edge it finds | `[[1,2],[1,3],[2,3]]` | `[2,3]` | `[1,3]` |
| 2 | Return value | `Union` always `true` (section 1 fork 3) | `[[1,2],[1,3],[2,3]]` | `[2,3]` | `nil` |
| 3 | Size | `NewDSU(len(edges))` | `[[1,2],[1,3],[2,3]]` | `[2,3]` | index out of range |
| 4 | First or last failure | return the last failed union instead of the first | none | safe | safe |

**Fork 1.** On the full graph every edge of the cycle looks equally removable. A DFS from node 1 walks `1 -> 2 -> 3`, then meets node 1 again through `[1,3]`, so it reports `[1,3]`. The rule "last in the input" is arrival order, which only the stream preserves.

**Fork 3.** Labels start at 1, so the largest label is `n` and needs index `n`.

**Fork 4.** The input has one extra edge, so there is exactly one failed union and first equals last. With two extra edges the choice would matter, but that is another problem.

---

## 3. Number Of Components (LC 323, LC 1319)

**Problem ([LC 323 Number of Connected Components in an Undirected Graph](https://leetcode.com/problems/number-of-connected-components-in-an-undirected-graph/)):** count the components of `n` nodes joined by the given edges.

```text
Input:  n = 5, edges = [[0,1],[1,2],[3,4]]
Output: 2
```

```go
func countComponents(n int, edges [][]int) int {
	dsu := NewDSU(n)
	components := n
	for _, e := range edges {
		if dsu.Union(e[0], e[1]) {
			components--
		}
	}
	return components
}
```

Argument: every node starts as its own component. An edge lowers the count by one if and only if it merges two components.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Count at the end | count distinct values in `parent[]` | `n = 4`, `[[0,1],[2,3],[0,2]]` | 1 | 2 |
| 2 | Decrement | decrement on every edge | `n = 2`, `[[0,1],[0,1]]` | 1 | 0 |
| 3 | Count at the end | count `i` with `parent[i] == i` | none | safe | safe |

**Fork 1.** After the three unions `parent` is `[0,0,0,2]`. Node `3` still points to node `2`, which later got a parent. Only `Find` follows the chain to the root. Distinct values of `parent` equal distinct roots only when every node points straight to its root.

**Fork 2.** A repeated edge joins nothing. The `bool` from `Union` is the check.

**Fork 3.** A node is a root exactly when it is its own parent, so the count of such nodes is the count of components.

**LC 1319** ([Number of Operations to Make Network Connected](https://leetcode.com/problems/number-of-operations-to-make-network-connected/)) asks for the cables to move so all `n` computers connect.

```text
Input:  n = 4, connections = [[0,1],[0,2],[1,2]]
Output: 1
```

```go
func makeConnected(n int, connections [][]int) int {
	if len(connections) < n-1 {
		return -1
	}
	dsu := NewDSU(n)
	components := n
	for _, c := range connections {
		if dsu.Union(c[0], c[1]) {
			components--
		}
	}
	return components - 1
}
```

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Feasibility | return `components - 1` with no length check | `n = 4`, `[[0,1]]` | -1 | 2 |
| 2 | Feasibility | count failed unions, return -1 if fewer than `components - 1` | none | safe | safe |

**Fork 1.** Joining `c` components needs `c - 1` cables, and the spare cables must exist. A tree on `n` nodes needs `n - 1` cables in total, so fewer than that is impossible however they are moved.

**Fork 2.** With `m` cables, `n - components` of them merged something, so `m - n + components` are spare. Spare is at least `components - 1` exactly when `m >= n - 1`. The two tests are the same inequality.

---

## 4. Satisfiability Of Equality Equations (LC 990)

**Problem ([LC 990 Satisfiability of Equality Equations](https://leetcode.com/problems/satisfiability-of-equality-equations/)):** each string is `x==y` or `x!=y` over lowercase letters. Can one assignment satisfy all of them?

```text
Input:  equations = ["a==b","b!=a"]
Output: false
```

```go
func equationsPossible(equations []string) bool {
	dsu := NewDSU(26)
	for _, e := range equations {
		if e[1] == '=' {
			dsu.Union(int(e[0]-'a'), int(e[3]-'a'))
		}
	}
	for _, e := range equations {
		if e[1] == '!' && dsu.Find(int(e[0]-'a')) == dsu.Find(int(e[3]-'a')) {
			return false
		}
	}
	return true
}
```

Argument: equality is transitive, so the `==` equations form components, and letters in one component must take one value. A `!=` fails exactly when its two letters share a component. That fact is only known after all `==` equations are read.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Passes | one pass in input order, check each `!=` when it arrives | `["a!=b","a==b"]` | false | true |
| 2 | Same letter | skip `!=` when both letters are equal | `["a!=a"]` | false | true |

**Fork 1.** At the moment `a!=b` is read, `a` and `b` are not yet joined. The later `a==b` makes the pair contradictory, and nothing looks at the earlier `!=` again. Input order must not decide the answer, so all unions come first.

**Fork 2.** `a!=a` is false for any value. The `Find` test already catches it, because `Find(a) == Find(a)`. A guard such as `a != b` added to avoid "comparing a letter with itself" removes that case.

---

## 5. Most Stones Removed (LC 947)

**Problem ([LC 947 Most Stones Removed with Same Row or Column](https://leetcode.com/problems/most-stones-removed-with-same-row-or-column/)):** a stone can be removed if another stone shares its row or column. Return the most stones that can be removed.

```text
Input:  stones = [[0,0],[0,1],[1,0],[1,2],[2,1],[2,2]]
Output: 5
```

```go
func removeStones(stones [][]int) int {
	const offset = 10001 // columns live above every row id
	dsu := NewDSU(2 * offset)
	used := map[int]bool{}
	for _, s := range stones {
		r, c := s[0], s[1]+offset
		dsu.Union(r, c)
		used[r], used[c] = true, true
	}
	roots := map[int]bool{}
	for node := range used {
		roots[dsu.Find(node)] = true
	}
	return len(stones) - len(roots)
}
```

Argument: a stone joins its row and its column. Stones in one component can be removed in some order until one stone is left, so each component keeps one stone and the answer is `stones - components`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Id space | use `y` as the column id, no offset | `[[0,1],[1,0]]` | 0 | 1 |
| 2 | Offset size | offset not larger than the largest row (here 2 with row 2) | `[[0,0],[2,1]]` | 0 | 1 |
| 3 | Counting | count components over all `2 * offset` ids, used or not | `[[0,0]]` | 0 | negative |
| 4 | Linking | union stones pairwise when they share a row or column | none | safe | safe |

**Fork 1.** Row `0` and column `0` are different lines but the same index. In `[[0,1],[1,0]]` the first stone joins row 0 and column 1, the second joins row 1 and column 0. Without an offset, row 0 is column 0 and row 1 is column 1, so the two stones look connected. They share no row and no column.

**Fork 2.** A row id and a column id collide when `row == col + offset`. The offset must exceed the largest row. In `[[0,0],[2,1]]` with offset 2, the second stone's column is `1 + 2 = 3` and its row is `2`, which is the first stone's column `0 + 2`.

**Fork 3.** An id that no stone uses is a one-node component. Counting those subtracts a large constant from the answer. Count roots of used ids only, or count successful unions among the stones.

**Fork 4.** Pairwise linking gives the same components in `O(n^2)` comparisons. The row-column nodes make each stone cost one union.

---

## 6. Accounts Merge (LC 721)

**Problem ([LC 721 Accounts Merge](https://leetcode.com/problems/accounts-merge/)):** each account is a name followed by emails. Two accounts belong to one person if they share an email. Merge them, with emails sorted.

```text
Input:  accounts = [["John","johnsmith@mail.com","john_newyork@mail.com"],
                    ["John","johnsmith@mail.com","john00@mail.com"],
                    ["Mary","mary@mail.com"],
                    ["John","johnnybravo@mail.com"]]
Output: [["John","john00@mail.com","john_newyork@mail.com","johnsmith@mail.com"],
         ["Mary","mary@mail.com"],
         ["John","johnnybravo@mail.com"]]
```

```go
func accountsMerge(accounts [][]string) [][]string {
	dsu := NewDSU(len(accounts))
	owner := map[string]int{} // email -> first account that listed it
	for i, acc := range accounts {
		for _, email := range acc[1:] {
			if j, ok := owner[email]; ok {
				dsu.Union(i, j)
			} else {
				owner[email] = i
			}
		}
	}
	groups := map[int][]string{}
	for email, i := range owner {
		r := dsu.Find(i)
		groups[r] = append(groups[r], email)
	}
	var res [][]string
	for r, emails := range groups {
		sort.Strings(emails)
		res = append(res, append([]string{accounts[r][0]}, emails...))
	}
	return res
}
```

Argument: an email is evidence that two accounts are one person. The first account that lists an email owns it, and any later account listing it is unioned with the owner. Components of accounts are people.

The smallest failing inputs below were checked on the number of groups, against a brute-force pairwise merge.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Link key | union accounts with the same name | `[J,p]`, `[J,q]` | 2 people | 1 person |
| 2 | Link scope | union an account only with the one just before it | `[J,p]`, `[J,q]`, `[J,p]` | 2 people | 3 people |
| 3 | Owner map | overwrite `owner[email]` on every sighting | none | safe | safe |

**Fork 1.** Names repeat between different people. Only an email proves identity, so the DSU nodes are accounts and the links come from emails.

**Fork 2.** Account 2 shares `p` with account 0, not with account 1. The `owner` map remembers an email across any distance. A comparison with the previous account forgets it.

**Fork 3.** Overwriting the owner links each account to the latest earlier account with that email. The earlier ones are already joined to that account by previous unions, so the components are the same.

> [!NOTE]
> The output sorts each email list and takes the name from the root account. Both are in the statement, and neither is a DSU decision.

---

## 7. Number Of Islands II (LC 305)

**Problem ([LC 305 Number of Islands II](https://leetcode.com/problems/number-of-islands-ii/)):** an `m x n` grid starts as water. Each position turns one cell into land. After each addition, report the number of islands.

```text
Input:  m = 3, n = 3, positions = [[0,0],[0,1],[1,2],[2,1]]
Output: [1,1,2,3]
```

```go
func numIslands2(m, n int, positions [][]int) []int {
	dsu := NewDSU(m * n)
	land := make([]bool, m*n)
	count := 0
	res := make([]int, 0, len(positions))
	for _, p := range positions {
		id := p[0]*n + p[1]
		if land[id] {
			res = append(res, count)
			continue
		}
		land[id] = true
		count++
		for _, d := range [][2]int{{0, 1}, {1, 0}, {0, -1}, {-1, 0}} {
			r, c := p[0]+d[0], p[1]+d[1]
			if r < 0 || r >= m || c < 0 || c >= n || !land[r*n+c] {
				continue
			}
			if dsu.Union(id, r*n+c) {
				count--
			}
		}
		res = append(res, count)
	}
	return res
}
```

Argument: a new land cell is one island. Each neighbour that is land and in a different component lowers the count by one.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Repeat | no `land[id]` guard | `m = 1`, `n = 1`, `[[0,0],[0,0]]` | `[1,1]` | `[1,2]` |
| 2 | Neighbour | union with every in-bounds neighbour, land or not | `m = 1`, `n = 2`, `[[0,0]]` | `[1]` | `[0]` |

**Fork 1.** The statement allows the same position twice. The second visit adds one to the count and joins nothing, because the cell is already in its own component.

**Fork 2.** A water neighbour is a separate node that has never been a component. Joining it succeeds, which subtracts one for a merge that did not happen.

---

## 8. Smallest String With Swaps (LC 1202)

**Problem ([LC 1202 Smallest String With Swaps](https://leetcode.com/problems/smallest-string-with-swaps/)):** `pairs` lists index pairs whose characters may be swapped any number of times. Return the smallest string reachable.

```text
Input:  s = "dcab", pairs = [[0,3],[1,2]]
Output: "bacd"
```

```go
func smallestStringWithSwaps(s string, pairs [][]int) string {
	dsu := NewDSU(len(s))
	for _, p := range pairs {
		dsu.Union(p[0], p[1])
	}
	indexes := map[int][]int{}
	for i := 0; i < len(s); i++ {
		r := dsu.Find(i)
		indexes[r] = append(indexes[r], i) // ascending by construction
	}
	out := []byte(s)
	for _, idx := range indexes {
		chars := make([]byte, len(idx))
		for k, i := range idx {
			chars[k] = s[i]
		}
		sort.Slice(chars, func(a, b int) bool { return chars[a] < chars[b] })
		for k, i := range idx {
			out[i] = chars[k]
		}
	}
	return string(out)
}
```

Argument: repeated adjacent swaps inside a connected set reach every permutation of that set. So each component can be sorted independently, with the smallest character at the smallest index.

The failing inputs below were checked against a breadth-first search over all reachable strings, with strings of length 4 over `a`, `b`, `c`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Reach | apply each pair as one swap if it lowers the string, no components | `s = "abaa"`, `[[0,1],[0,2]]` | `aaba` | `abaa` |
| 2 | Grouping key | group by `parent[i]` | `s = "aaba"`, `[[0,1],[2,3],[0,2]]` | `aaab` | `aaba` |
| 3 | Index order | sort characters, write them into indexes that are not ascending | `s = "abaa"`, `[[0,1]]` | `abaa` | `baaa` |

**Fork 1.** In `[[0,1],[0,2]]`, indexes 1 and 2 are never paired. Swapping 1 with 0, then 0 with 2, then 1 with 0 exchanges them. One pass over the pairs does not see this. Connectivity does.

**Fork 2.** After the three unions `parent` is `[0,0,0,2]`: node 3 points to 2, and 2 points to 0. Grouping by `parent` puts index 3 in its own group, so the component `{0,1,2,3}` is sorted as two pieces. Group by `Find`.

**Fork 3.** The sorted characters go to the sorted indexes, smallest to smallest. If the index list is collected in descending order, the smallest character lands on the largest index and the string gets larger. Collect indexes by scanning `0..n-1`, which gives ascending order for free.

---

## 9. Evaluate Division (LC 399)

**Problem ([LC 399 Evaluate Division](https://leetcode.com/problems/evaluate-division/)):** `equations[i] = [a, b]` with `values[i]` means `a / b = values[i]`. Answer each query `[x, y]` with `x / y`, or `-1` if it cannot be known.

```text
Input:  equations = [["a","b"],["b","c"]], values = [2.0,3.0],
        queries = [["a","c"],["b","a"],["a","e"],["a","a"],["x","x"]]
Output: [6.0, 0.5, -1.0, 1.0, -1.0]
```

Each node stores `ratio[x] = x / parent[x]`. The ratio to the root is the product along the path.

```text
a/b = 2, b/c = 3, root c:      a -(2)-> b -(3)-> c      a/c = 2 * 3 = 6
after compression:             a -(6)-> c,  b -(3)-> c
```

```go
type weighted struct {
	parent map[string]string
	ratio  map[string]float64 // ratio[x] = x / parent[x]
}

func (w *weighted) find(x string) string {
	if w.parent[x] != x {
		p := w.parent[x]
		root := w.find(p)
		w.ratio[x] *= w.ratio[p] // x/p * p/root = x/root
		w.parent[x] = root
	}
	return w.parent[x]
}

func calcEquation(equations [][]string, values []float64, queries [][]string) []float64 {
	w := &weighted{map[string]string{}, map[string]float64{}}
	add := func(x string) {
		if _, ok := w.parent[x]; !ok {
			w.parent[x], w.ratio[x] = x, 1
		}
	}
	for i, e := range equations {
		a, b := e[0], e[1]
		add(a)
		add(b)
		ra, rb := w.find(a), w.find(b)
		if ra != rb {
			w.parent[ra] = rb
			w.ratio[ra] = values[i] * w.ratio[b] / w.ratio[a] // ra/rb
		}
	}
	res := make([]float64, len(queries))
	for i, q := range queries {
		x, y := q[0], q[1]
		_, okx := w.parent[x]
		_, oky := w.parent[y]
		if !okx || !oky || w.find(x) != w.find(y) {
			res[i] = -1
			continue
		}
		res[i] = w.ratio[x] / w.ratio[y]
	}
	return res
}
```

Argument: after `find(a)` and `find(b)`, `ratio[a] = a/ra` and `ratio[b] = b/rb`. Then `ra/rb = (a/b) * (b/rb) / (a/ra) = value * ratio[b] / ratio[a]`.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Compression | set `parent[x] = root` and skip `ratio[x] *= ratio[p]` | `a/b = 2`, `a/c = 3`, query `a/b` | 2 | 1.333 |
| 2 | Union ratio | `ratio[ra] = value * ratio[a] / ratio[b]` | `a/b = 2`, `a/c = 2`, query `a/c` | 2 | 8 |
| 3 | Unknown variable | answer `1` for `x / x` when `x` was never seen | `a/b = 2`, query `c/c` | -1 | 1 |

**Fork 1.** This is the one place where section 1 fork 5 stops being safe. Plain compression only changes where a node points. Here the pointer carries a number, so moving it to the root must multiply in the numbers of the skipped hops. In the failing input, `a` points to `b` with ratio 2 and `b` later points to `c` with ratio 1.5. Without the multiply, `a` keeps ratio 2 while pointing at `c`, and `a/b = 2 / 1.5`.

**Fork 2.** The formula is `ratio[ra] = value * ratio[b] / ratio[a]`. Swapping `ratio[a]` and `ratio[b]` inverts the correction. In the failing input, `a/b = 2` leaves `ratio[a] = 2`. For `a/c = 2` the right value is `ratio[b] = 2 * 1 / 2 = 1`, and the wrong formula gives `2 * 2 / 1 = 4`, so `a/c = ratio[a] * ratio[b] = 8`.

**Fork 3.** The statement says an unknown variable gives `-1`, including `x / x`. Only a variable that appeared in some equation has the value `x / x = 1`.

---

## 10. Forks That Repeat

| Fork | Seen in |
|---|---|
| Attach or read the root, not the argument | section 1 fork 1, section 1 fork 4 |
| Read the result from `Find`, not from a stored `parent` | section 3 fork 1, section 8 fork 2 |
| Use the `bool` from `Union` as evidence | section 1 fork 3, section 2 fork 2, section 3 fork 2, section 7 fork 2 |
| Rows, columns, and other kinds of node need separate ids | section 5 forks 1 to 3 |
| The node must be the thing whose identity is in question | section 6 fork 1 |
| Equal inputs may repeat; ask what a repeat should do | section 3 fork 2, section 7 fork 1 |
| Read all constraints before judging any | section 4 fork 1 |
| A stored number on the pointer must move with the pointer | section 9 forks 1 and 2 |
