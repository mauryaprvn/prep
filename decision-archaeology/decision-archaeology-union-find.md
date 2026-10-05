# Decision Archaeology: Union-Find

Companion to `markdown/dsa/union-find-disjoint-set.md`. That note builds the structure one tweak at a time. This note plays the candidate who derives each tweak cold: the first version that reads as a fair interpretation, the smallest input that breaks it, and what is left once the wrong turns are gone. The method matches `decision-archaeology.md`; reusable shapes go to `markdown/dsa/pitfall-patterns.md`.

Every counterexample was run in Go. Each accepted solution was checked against a brute-force oracle on random small inputs (naive relabel DSU, component DFS, subset enumeration, assignment enumeration), with 0 mismatches. Outputs quoted below are the real ones.

## 0. Where Union-Find Bugs Live

| Layer | What goes wrong | Beat |
|---|---|---|
| `Union` | attaches a node instead of a root | 1 |
| `Union` | picks the larger side from stale or missing sizes | 2 |
| `Find` | compression loop that never advances, or no `Find` at all on a read | 3 |
| Counting | counts on every call instead of on every successful merge | 4 |
| Problem mapping | uses the first answer in input order, or a traversal order, as the rule | 5 |
| Problem mapping | node IDs of different kinds share a number | 6, 8 |
| Problem mapping | judges a constraint before all merges are done | 7 |
| Problem mapping | merges on a key that is not identity | 9 |
| Problem mapping | pays for an edge whose union failed | 10 |

Notation: `find(x)` returns a root, `union(a, b)` returns `true` when two components became one. `p` is the parent array.

---

## Beat 1: Union Must Attach A Root

**Task:** `union(a, b)` makes `a` and `b` share a root. The array-of-group-numbers version is correct but rewrites every member on each merge, so the parent forest replaces it.

**Attempt 1: `p[a] = b`.** The call names two nodes, so the shortest code links those two nodes. Tempting because it works on the first union.

```go
if find(a) != find(b) { p[a] = b }   // wrong
```

Counterexample: `n = 3`, `union(0,1)`, then `union(0,2)`.

```text
union(0,1): p[0] = 1            p = [1 1 2]
union(0,2): find(0)=1, find(2)=2, differ, p[0] = 2     p = [2 1 2]
find(1) = 1, find(2) = 2        0~1 and 0~2 were both asserted, so 1~2 must hold
```

Node `0` was a child of `1`. Re-pointing `0` moved only `0`; node `1` lost its member. On 20,000 random runs (6 nodes, 6 unions each), 10,159 gave a wrong connectivity answer.

**Why it fails:** `a` is a position inside a tree. A root names the whole tree. Re-pointing a non-root cuts that node out of its tree and leaves the old tree without it.

**What survives:** link `find(a)` under something in `b`'s tree.

```go
ra, rb := find(a), find(b)
if ra == rb { return false }
p[rb] = ra
return true
```

**Free forks (tested, both correct):**

| Fork | Result |
|---|---|
| `p[ra] = b` (root of `a` under any node of `b`'s tree) | 0 mismatches in 20,000 runs; trees can get deeper |
| group-number array with relabel | correct; merge costs `O(n)` |

---

## Beat 2: Union By Size Needs Roots And A Sum

**Task:** keep trees shallow by hanging the smaller tree under the larger.

**Attempt 1: compare sizes but never add them.** Writing `size[ra] += size[rb]` is the line that is easy to leave out because correctness does not depend on it.

Counterexample: `union(1,0), union(2,1), union(3,2), union(4,3)`, no path compression.

```text
sizes stay [1 1 1 1 1], every compare is a tie, rb always goes under ra
p = [1 2 3 4 4]      find(0) crosses 4 pointers
```

With the sum kept, each call finds the larger root and attaches the new one-node tree below it. The result is a star with depth 1.

**Attempt 2: compare `size[a]` with `size[b]` instead of the roots.** The sizes are only valid at roots, so a node that was attached earlier holds the size it had when it was attached.

Counterexample, `n = 4`: `union(3,0), union(2,0), union(1,0)`.

```text
union(3,0): size[3]=1, size[0]=1, tie       -> 0 under 3, size[3] = 2
union(2,0): size[2]=1, size[0]=1 (stale)    -> roots 2 and 3; 3 goes under 2
union(1,0): size[1]=1, size[0]=1 (stale)    -> roots 1 and 2; 2 goes under 1
chain 0 -> 3 -> 2 -> 1, depth 3
```

The bound with union by size is `floor(log2 4) = 2`. Connectivity stays correct; only the depth guarantee is lost. A random search at `n = 8` found depth 6 against a bound of 3.

**Why it fails:** `size[x]` describes a component only when `x` is its root. Both bugs are silent: every answer stays right and the cost quietly turns linear.

**What survives:**

```go
ra, rb := find(a), find(b)
if ra == rb { return false }
if size[ra] < size[rb] { ra, rb = rb, ra }
p[rb] = ra
size[ra] += size[rb]
return true
```

> [!WARNING]
> A wrong union-by-size passes every correctness test. Check depth separately on a sorted sequence of unions such as `(1,0), (2,1), (3,2), ...`.

**Free forks (tested):**

| Fork | Result |
|---|---|
| `<` versus `<=` on the size compare | same components, depth at most 3 at `n = 8` |
| union by rank instead of size | same components, depth at most 3 at `n = 8` |
| which side wins a tie | free |

---

## Beat 3: Path Compression Loops And Reads

**Task:** `find` repoints nodes toward the root so later calls are shorter.

**Attempt 1: compression loop without the step.** Path halving is `p[x] = p[p[x]]; x = p[x]`. The first line is the new idea, so the second is easy to drop.

```go
for p[x] != x { p[x] = p[p[x]] }    // wrong: x never moves
```

Counterexample: `p = [0 0 1]`, `find(2)`.

```text
p[2] = p[p[2]] = p[1] = 0     p = [0 0 0]
p[2] != 2, so loop again: p[p[2]] = p[0] = 0, p[2] = 0 again, forever
```

Any non-root input loops forever, since once `p[x]` is a root the assignment changes nothing and `p[x] != x` stays true.

**Attempt 2: read `p[x]` as the component name.** After compression, a node near the top may point straight at the root, so comparing parents looks like comparing roots.

Counterexample: `union(1,0)`, `union(2,1)` with `rb` attached under `ra` and no compression yet.

```text
p = [1 2 2]     0, 1, 2 are one component
p[0] = 1, p[1] = 2    parents differ for two nodes of the same component
```

Compression makes a parent equal a root only for nodes it has already visited. A node never passed through `find` can still sit one or more hops below.

**Why it fails:** the parent is the next hop. Only `find` returns the root.

**What survives:**

```go
func find(x int) int {
	for p[x] != x {
		p[x] = p[p[x]]
		x = p[x]
	}
	return x
}
```

**Free forks (tested):** path halving and no compression at all gave identical connectivity on 20,000 random runs. Compression changes cost, never the answer.

---

## Beat 4: Count Merges, Not Calls

**Task:** return the number of components after a list of edges.

**Attempt 1: decrement per edge.** Start from `n`, subtract one for every edge.

Counterexample: `n = 3`, edges `[[0,1],[0,1]]`. The code returns 1; the true count is 2 (`{0,1}` and `{2}`). The second edge changes nothing.

**Attempt 2: count distinct values in `p`.** Each component has one root, so distinct parents look like distinct components.

Counterexample: the state from Beat 3, `p = [1 2 2]`. Distinct `p` values: `{1, 2}`, count 2. True count: 1.

**What survives:** subtract only when `union` returns `true`, or count nodes with `p[i] == i`.

```go
count := n
for _, e := range edges {
	if d.union(e[0], e[1]) { count-- }
}
```

**Reusable move:** the boolean from `union` is the only evidence that the structure changed. Anything that counts, pays, or accepts reads it (P63).

---

## Beat 5: Redundant Connection Is An Arrival-Order Question

### Redundant Connection ([LC 684](https://leetcode.com/problems/redundant-connection/))

A tree gained one extra edge. Return the extra edge that appears last in the input among the edges whose removal leaves a tree.

```text
Input:  edges = [[1,2],[2,3],[3,4],[1,4],[1,5]]
Output: [1,4]
```

**Attempt 1: return the last edge in the input.** "Last in the input" is in the statement, so take the last one.

Counterexample: the sample. The last edge is `[1,5]`, which attaches leaf `5` and lies on no cycle. Removing it disconnects the graph. Answer is `[1,4]`. A smaller input: `[[1,2],[2,3],[1,3],[1,4]]` has answer `[1,3]`, last edge is `[1,4]`.

**Attempt 2: build the whole graph, then DFS and return the first back edge.** A cycle means DFS, so build first and search.

Counterexample: LC example 1, `[[1,2],[1,3],[2,3]]`, answer `[2,3]`. DFS from `1` goes `1 -> 2 -> 3`, sees `1` again from `3`, and reports `[1,3]`. All three edges are on the cycle, so the traversal order picks one, and the problem's tie-break is input order. On 20,000 random tree-plus-edge inputs, this version disagreed with the oracle 7,416 times.

**Why both fail:** the answer depends on arrival order among cycle edges. A full graph has no arrival order. The last input edge ignores whether the edge is on the cycle.

**What survives:**

```go
func findRedundantConnection(edges [][]int) []int {
	d := NewDSU(len(edges) + 1)
	for _, e := range edges {
		if !d.Union(e[0], e[1]) {
			return e
		}
	}
	return nil
}
```

When the one cycle closes, every other cycle edge arrived earlier and joined its endpoints. The edge that closes it arrives after all of them, so it is the last cycle edge in input order. Checked against an oracle that removes each edge from the end and tests connectivity: 0 mismatches in 20,000 runs.

**Reusable move:** when a tie-break names input order, stream the input and let each step ask what held just before it.

---

## Beat 6: Number Of Islands II Has Four Bookkeeping Rules

### Number of Islands II ([LC 305](https://leetcode.com/problems/number-of-islands-ii/))

Water cells turn to land one at a time. After each, report the number of islands.

```text
Input:  m = 3, n = 3, positions = [[0,0],[0,1],[1,2],[2,1],[1,1]]
Output: [1,1,2,3,1]
```

The accepted code is in the companion note: a `land` array, `islands++` on activation, `islands--` on each successful union with a land neighbor.

**Attempt 1: no duplicate check.** `positions` is a stream and the same cell may repeat. Without the `land[cell]` guard the cell counts as a new island again.

Counterexample: `m = 1, n = 2`, `[[0,0],[0,0],[0,1]]`. Got `[1,2,2]`, expected `[1,1,1]`.

**Attempt 2: union with every neighbor, not only land neighbors.** The DSU contains a node for every cell, water included, so the union does not fail on water.

Counterexample: `m = 1, n = 3`, `[[0,0],[0,2]]`. Got `[0,0]`, expected `[1,2]`. The first cell unions with water cell `1`, which succeeds and subtracts one from a count that had only added one.

**Attempt 3: decrement per land neighbor.** A new cell with two land neighbors "merges two islands", so subtract twice.

Counterexample: `m = 2, n = 2`, `[[0,0],[0,1],[1,0],[1,1]]`. Cell `(1,1)` has land neighbors `(0,1)` and `(1,0)`, both already in one island through `(0,0)`. Got `[1,1,1,0]`, expected `[1,1,1,1]`. Only the first union succeeds; the second finds one root.

**Attempt 4: flatten with `row*m + col`.** Both `m` and `n` are in scope.

Counterexample: `m = 2, n = 3`, `[[0,2],[1,0]]`. Both cells flatten to `2`. The second is treated as a repeat. Got `[1,1]`, expected `[1,2]`. The flatten must use the row length, `row*n + col`; on square grids the two formulas agree, which hides the bug.

**What survives:** the four guards (duplicate, land check, decrement on success only, `row*n + col`). 5,000 random grids up to `3 x 3` with 6 positions: 0 mismatches against a recount-by-DFS oracle.

---

## Beat 7: Equality Equations Are Judged On The Final Classes

### Satisfiability of Equality Equations ([LC 990](https://leetcode.com/problems/satisfiability-of-equality-equations/))

```text
Input:  equations = ["a!=c","a==b","b==c"]
Output: false
```

**Attempt 1: one pass, checking each `!=` when it appears.** Equations are a list, so scan left to right, union on `==`, check on `!=`.

Counterexample: the sample. When `a!=c` is read, `a` and `c` are in separate components, so the check passes. The later `==` equations join them. Result `true`, expected `false`. Smallest failing input: `["b!=d","d==b"]`. On 50,000 random inputs over 4 variables, this version disagreed with the oracle 2,653 times.

**Why it fails:** components only merge. A pair that looks separate now can be joined later. A `!=` is a claim about the final classes.

**Attempt 2: index the second variable at `equation[2]`.** The string is `a==b`, and the second variable looks like "the next one".

`equation[2]` is `'='`. In Go `'=' - 'a'` on bytes wraps to `220`, so `NewDSU(26)` panics with `index out of range [220] with length 26`. With a larger DSU it silently unions a phantom node. The variables are at indexes `0` and `3`.

**What survives:** two passes. All `==` first, then all `!=` as queries.

```go
for _, e := range eq {
	if e[1] == '=' { d.Union(int(e[0]-'a'), int(e[3]-'a')) }
}
for _, e := range eq {
	if e[1] == '!' && d.Find(int(e[0]-'a')) == d.Find(int(e[3]-'a')) { return false }
}
return true
```

`a!=a` gives `false` and `a==a` gives `true` with no special case, since both reduce to comparing a node with itself. 50,000 random inputs against enumeration of assignments of values `0..3`: 0 mismatches.

**Reusable move:** positive constraints build a closure. Negative constraints are tested against the finished closure (P64).

---

## Beat 8: Most Stones Removed Needs Two ID Spaces

### Most Stones Removed with Same Row or Column ([LC 947](https://leetcode.com/problems/most-stones-removed-with-same-row-or-column/))

```text
Input:  stones = [[0,0],[0,1],[1,0],[1,2],[2,1],[2,2]]
Output: 5
```

The accepted solution unions row `r` with column `10001 + c` for each stone and returns `stones - components`.

**Attempt 1: rows and columns share IDs.** Row and column are both integers, so `union(r, c)`.

Counterexample: `[[0,1],[1,0]]`. Stone `(0,1)` unions node `0` with node `1`. Stone `(1,0)` unions node `1` with node `0`. They look connected, but they share no row and no column. Got 1, expected 0. Row `0` and column `0` are one node, as are row `1` and column `1`.

**Attempt 2: return the number of components.** The DSU gives components, so return them.

Counterexample: sample 1 returns 1, expected 5. Sample 2 `[[0,0],[0,2],[1,1],[2,0],[2,2]]` returns 2, expected 3. The answer is `stones - components`: each group of `k` stones loses `k - 1`.

**Attempt 3: union two stones only when row and column both match.** "Same row or column" rewritten as a conjunction.

Sample 1 returns 0, expected 5. It only joins duplicate points.

**Attempt 4: union consecutive stones in input order.** Check each stone against the previous one.

Counterexample: `[[0,0],[1,1],[0,1]]`. The pairs `(0,1)` and `(1,2)` are checked; `(0,0)` and `(0,1)` share row `0` but are never compared. Got 1, expected 2.

**What survives:** one DSU over `rows ∪ shifted columns`, `answer = stones - distinct roots`. 20,000 random stone sets on a `3 x 3` grid against an `O(n²)` pairwise oracle: 0 mismatches.

**Reusable move:** when two kinds of object become nodes of one structure, give each kind its own range of IDs (P62).

---

## Beat 9: Accounts Merge Needs Identity Evidence

### Accounts Merge ([LC 721](https://leetcode.com/problems/accounts-merge/))

```text
Input:  [["John","johnsmith@mail.com","john_newyork@mail.com"],
         ["John","johnsmith@mail.com","john00@mail.com"],
         ["Mary","mary@mail.com"],
         ["John","johnnybravo@mail.com"]]
Output: [["John","john00@mail.com","john_newyork@mail.com","johnsmith@mail.com"],
         ["Mary","mary@mail.com"],
         ["John","johnnybravo@mail.com"]]
```

**Attempt 1: union accounts with the same name.** The name is the first field and every row has one.

Counterexample: `[["John","a@x"],["John","b@x"]]`. Got `[John a@x b@x]`, expected two accounts. Two people can share a name. Only a shared email is evidence of one person, which is why the statement keeps both example outputs.

**Attempt 2: link only the first email of each account.** The first email identifies the account.

Counterexample: `[["J","a","b"],["J","c","b"]]`. Got `[[J a b],[J b c]]`, expected `[[J a b c]]`. The shared email is the second one in each row.

**Attempt 3: group by `p[owner]` instead of `Find(owner)`.** The owner's parent looks like its root after a few unions.

Counterexample: accounts `[J a], [J b], [J a b], [J c], [J c a]`. Got `[[J a b],[J c]]`, expected `[[J a b c]]`. The owner of `c` still points at an intermediate node, not at the root. This is Beat 3's mistake in a new setting.

**What survives:** map each email to the first account that claimed it; a later claim unions the two accounts; group every email by `Find(owner)`; sort each group.

---

## Beat 10: Kruskal Pays Only On A Successful Union

### Connecting Cities With Minimum Cost ([LC 1135](https://leetcode.com/problems/connecting-cities-with-minimum-cost/))

```text
Input:  n = 3, connections = [[1,2,5],[1,3,6],[2,3,1]]
Output: 6
```

**Attempt 1: sort descending.** Ascending order is the unfamiliar part, so it is the part to mix up. Sample: `11`, which is the maximum spanning tree.

**Attempt 2: add the cost and count the edge whether or not `Union` succeeded.**

Counterexample: `n = 3`, `[[1,2,1],[1,2,2],[2,3,3]]`. After `(1,2,1)` the second `(1,2,2)` fails to merge but is added to the total and to `edgesUsed`, which reaches `n - 1 = 2`. Returns 3; the real minimum is 4 (edges `(1,2,1)` and `(2,3,3)`). The sample hides this because its first two sorted edges already merge.

**Attempt 3: return the total without checking connectivity.**

Counterexample: sample 2, `n = 4`, `[[1,2,3],[3,4,4]]`. Total is 7, expected `-1`. The graph has two components. Check `edgesUsed == n - 1`.

**Attempt 4: `NewDSU(n)` with labels `1..n`.** Label `n` indexes position `n` of an `n`-slot array and panics. Allocate `n + 1`.

**Attempt 5: `n == 1` falls through the loop.** With no edges the loop ends without reaching `edgesUsed == n - 1 == 0`, so it returns `-1`. The answer is `0`. Guard `n <= 1` first.

**What survives:** the code in the companion note. 20,000 random graphs (2 to 4 nodes, up to 5 edges, many equal costs) against subset enumeration: 0 mismatches.

**Free fork (tested):** the order among equal-cost edges. `sort.Slice` is not stable and still matched every time, because the minimum total is unique even when the tree is not.

---

## Recall Sheet

| Fork | Wrong choice | Smallest failing input | Right answer | Wrong answer |
|---|---|---|---|---|
| attach target | `p[a] = b` | `n=3`: `union(0,1)`, `union(0,2)`, then `find(1)` vs `find(2)` | same root | different roots |
| size bookkeeping | no `size[ra] += size[rb]` | unions `(1,0),(2,1),(3,2),(4,3)` | depth 1 | depth 4 |
| size source | `size[a]` not `size[ra]` | `n=4`: `(3,0),(2,0),(1,0)` | depth at most 2 | depth 3 |
| compression loop | `p[x] = p[p[x]]` with no `x = p[x]` | `p=[0 0 1]`, `find(2)` | returns `0` | never returns |
| component name | read `p[x]` | `p=[1 2 2]` | one component | two |
| count | decrement per edge | `n=3`, `[[0,1],[0,1]]` | 2 | 1 |
| count | distinct `p` values | `p=[1 2 2]` | 1 | 2 |
| LC 684 | last input edge | `[[1,2],[2,3],[1,3],[1,4]]` | `[1,3]` | `[1,4]` |
| LC 684 | DFS first back edge | `[[1,2],[1,3],[2,3]]` | `[2,3]` | `[1,3]` |
| LC 305 | no duplicate guard | `m=1,n=2`, `[[0,0],[0,0],[0,1]]` | `[1,1,1]` | `[1,2,2]` |
| LC 305 | union with water | `m=1,n=3`, `[[0,0],[0,2]]` | `[1,2]` | `[0,0]` |
| LC 305 | decrement per neighbor | `2x2` filled in row order | `[1,1,1,1]` | `[1,1,1,0]` |
| LC 305 | `row*m + col` | `m=2,n=3`, `[[0,2],[1,0]]` | `[1,2]` | `[1,1]` |
| LC 990 | check `!=` on arrival | `["b!=d","d==b"]` | false | true |
| LC 990 | `equation[2]` | `"a==b"` | index 3 | panic |
| LC 947 | shared row/column IDs | `[[0,1],[1,0]]` | 0 | 1 |
| LC 947 | answer = components | sample 1 | 5 | 1 |
| LC 947 | adjacent-in-input unions | `[[0,0],[1,1],[0,1]]` | 2 | 1 |
| LC 721 | union by name | `[[John a@x],[John b@x]]` | 2 accounts | 1 |
| LC 721 | link first email only | `[[J a b],[J c b]]` | one group | two |
| LC 721 | group by `p[owner]` | five-row chain in Beat 9 | `[[J a b c]]` | `[[J a b],[J c]]` |
| LC 1135 | pay on failed union | `n=3`, `[[1,2,1],[1,2,2],[2,3,3]]` | 4 | 3 |
| LC 1135 | no connectivity check | `n=4`, `[[1,2,3],[3,4,4]]` | -1 | 7 |
| LC 1135 | `n == 1` | `n=1`, no edges | 0 | -1 |

Free forks: `p[ra] = b`, `<` versus `<=`, size versus rank, tie direction, path halving versus full compression versus none, order of equal-cost edges in Kruskal.

Before submitting, ask:

```text
1. Does union attach a root, and is every size read at a root?
2. Does every read of "which component" go through find?
3. Does every count, cost, or acceptance read the boolean from union?
4. Do two kinds of node share a number? Does the flatten use the row length?
5. Is any negative constraint judged before all merges are done?
6. Is the key I merge on evidence of identity, or only of similarity?
7. Do labels start at 1, and is n == 1 a case?
```
