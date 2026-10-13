# Decision Audit: Union-Find

Companion to: `union-find-disjoint-set.md`, `pitfall-patterns.md` (P10, P51, P62)

Every counterexample below was run in Go. Connectivity answers were checked against a BFS component labeller, equation answers against a brute-force assignment search, and the swap answers against a BFS over all reachable strings. Inputs are the smallest found that break each wrong choice.

**Problem ([LC 323 Number of Connected Components](https://leetcode.com/problems/number-of-connected-components-in-an-undirected-graph/)):** given `n` nodes and undirected edges, return the number of connected components.

```text
Input:  n = 5, edges = [[0,1],[1,2],[3,4]]
Output: 2
```

---

## 0. The Accepted Solution

```go
type DSU struct {
	parent, size []int
	count        int
}

func NewDSU(n int) *DSU {
	d := &DSU{parent: make([]int, n), size: make([]int, n), count: n}
	for i := range d.parent {
		d.parent[i], d.size[i] = i, 1
	}
	return d
}

func (d *DSU) Find(x int) int {
	for d.parent[x] != x {
		d.parent[x] = d.parent[d.parent[x]]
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
	d.count--
	return true
}
```

Invariant: two nodes are in the same set exactly when `Find` returns the same root. `parent[x]` is a hint toward the root, valid only for a root or after following it to the end. `size[r]` and `count` are valid only for roots and for the whole structure.

| # | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|
| 1 | Link roots or nodes | `parent[a] = b` on raw ids | `n=3, [[0,1],[0,2]]` | 1 | 2 |
| 2 | When `count` drops | once per edge | `n=3`, triangle | 1 | 0 |
| 3 | Count sets | distinct `parent` values | `n=3, [[0,1],[1,2]]`, no size rule | 1 | 2 |
| 4 | Same-set test | `parent[a] == parent[b]` | `n=3, [[0,1],[1,2]]`, query `(0,2)` | true | false |
| 5 | Balancing rule | none | chain of 100000 | depth 16 at 65536 | depth 99999 |
| 6 | Size update | skipped | `n=3, [[0,1],[1,2]]`, largest set | 3 | 1 |
| 7 | Size source | size of raw ids | none up to 3 edges, `n = 5` | safe | safe |
| 8 | Merge key | name | LC 721 Example 1 | 3 groups | 2 |
| 9 | Merge reach | adjacent rows only | 3 rows, `a`, `b`, `a+b` | 1 group | 2 |
| 10 | Owner map | overwrite on every email | none, all 4-row 4-email inputs | safe | safe |
| 11 | Activation | count on repeated land | LC 305 Example 2 | `[1,1,1]` | `[1,2,2]` |
| 12 | Neighbours | union water cells | `1x3`, `(0,0),(0,2)` | `[1,2]` | `[0,0]` |
| 13 | Flatten | `row*m + col` | `2x3`, `(0,2),(1,0)` | `[1,2]` | `[1,1]` |
| 14 | Inequality | check in input order | `a!=c, a==b, b==c` | false | true |
| 15 | Inequality | treat `!=` as 2-colouring | `a!=b, b!=c, c!=a` | true | false |
| 16 | Row and column ids | share one id space | stones `(1,2),(2,1)` | 0 | 1 |
| 17 | Count of nodes | all 20002 nodes | one stone | 0 | -20000 |
| 18 | Answer form | number of components | one stone | 0 | 1 |
| 19 | Stone links | adjacent stones only | `(0,0),(1,1),(0,1)` | 2 | 1 |
| 20 | Swap pass | one conditional pass | `"cba"`, `[[0,1],[1,2]]` | `abc` | `bac` |
| 21 | Component write-back | indexes in pair order | `"dcab"`, `[[0,3],[1,2],[0,2]]` | `abcd` | `acdb` |
| 22 | Component pool | one pool for all components | `"dcab"`, `[[0,3],[1,2]]` | `bacd` | `abcd` |
| 23 | Edge direction | DSU on a DAG | `0→1, 0→2, 1→2` | no cycle | cycle |

Forks 1 to 7 are in section 1. Forks 8 to 10 are in section 2, 11 to 13 in section 3, 14 and 15 in section 4, 16 to 19 in section 5, 20 to 22 in section 6, and 23 in section 7.

---

## 1. The Core Operations

### Link the roots, not the nodes (fork 1)

`parent[a] = b` with raw ids overwrites whatever `a` already pointed to.

```text
n=3, edges (0,1), (0,2)
after (0,1):  parent = [1 1 2]     0 -> 1
after (0,2):  parent = [2 1 2]     0 -> 2, the link 0 -> 1 is gone
roots: 1 and 2  ->  2 components, correct 1
```

`Find(a)` and `Find(b)` first. Only a root has no outgoing link to lose.

### Decrement only on a real merge (fork 2)

Triangle `(0,1),(1,2),(0,2)`: the third edge joins nodes already in one set. Decrementing per edge returns `3 - 3 = 0`. The correct count is 1.

`Union` returns a bool for this reason. A `false` return is the cycle signal in Redundant Connection and in Kruskal's skip rule.

### Count roots, not parent values (forks 3 and 4)

Both rely on `parent[x]` being the root, which holds only after compression reaches `x`.

```text
union(0,1); union(1,2) with parent[Find(a)] = Find(b)
parent = [1 2 2]
distinct parent values {1,2} -> 2, correct 1
parent[0] == parent[2]? 1 != 2 -> "not connected", Find(0) == Find(2) is true
```

Count with `d.count`, or by `Find(i) == i`. Compare `Find(a) == Find(b)`.

> [!WARNING]
> With union by size on a small input the tree is a star, `parent` is already the root, and both wrong tests pass. The failing shape needs a chain of two or more links, so test with at least three nodes merged in a line.

### Balance the tree (forks 5 to 7)

Balancing changes the cost, never the answer. This is pitfall P51.

Unions `(0,1), (1,2), ..., (n-2,n-1)` with `parent[Find(a)] = Find(b)` and no compression build a chain of depth `n - 1`. For `n = 100000`, calling `Find(0)` `n` times follows 9,999,900,000 links. Union by size caps the depth at `log2 n`: pairing equal-sized trees at `n = 65536` reaches depth 16 and no deeper.

The size rule needs `size` updated on each merge. Skipping `size[ra] += size[rb]` leaves every size at 1: on `n=3, [[0,1],[1,2]]` the largest set reports 1, correct 3.

Reading the size of the raw ids `a` and `b` instead of their roots (fork 7) does not change any answer. It was checked against BFS on every edge list of up to 3 edges with `n <= 5`. It only weakens the depth bound, because the compared sizes are stale for non-roots. Use the roots anyway; the bug is invisible in tests and costly at scale.

---

## 2. Accounts Merge

**Problem ([LC 721 Accounts Merge](https://leetcode.com/problems/accounts-merge/)):** each account is a name followed by emails. Two accounts belong to one person if they share an email. Merge them and sort each email list.

```text
Input:  accounts = [["John","johnsmith@mail.com","john_newyork@mail.com"],
                    ["John","johnsmith@mail.com","john00@mail.com"],
                    ["Mary","mary@mail.com"],
                    ["John","johnnybravo@mail.com"]]
Output: [["John","john00@mail.com","john_newyork@mail.com","johnsmith@mail.com"],
         ["Mary","mary@mail.com"],
         ["John","johnnybravo@mail.com"]]
```

Accepted: nodes are account rows, and `owner[email]` records the first row that held each email. A repeated email unions the current row with its owner. Rows are then grouped by `Find(row)`.

### Merge by name (fork 8)

Same name looks like same person. The statement says two people may share a name. On the sample, keying the union by name merges `johnnybravo@mail.com` into the first John and returns 2 groups. Correct is 3. A name is a label, shared emails are the evidence.

### Compare only neighbouring rows (fork 9)

Scanning rows `i-1` and `i` for a shared email fails when the link is between rows that are not adjacent.

```text
rows: 0 {a}   1 {b}   2 {a,b}
adjacent pairs: (0,1) share nothing, (1,2) share b
-> groups {1,2} and {0}, correct one group, because row 0 and row 2 share a
```

Sharing is transitive but not local. The owner map is what lets a row find a row far away in the input.

### Overwrite the owner on every email (fork 10)

Setting `owner[e] = i` after every occurrence, not only the first, looks like it loses the earlier rows. It does not. Each row unions with the previous holder before replacing it, so all holders of one email form a chain. Checked against the accepted version on all 65,536 inputs of 4 rows over 4 emails: no difference.

### Group by the raw parent

Grouping rows by `parent[i]` instead of `Find(i)` repeats fork 4. On the three rows above, `parent = [1 1 0]`, so row 2 lands in its own group: two groups, correct one.

---

## 3. Number of Islands II

**Problem ([LC 305 Number of Islands II](https://leetcode.com/problems/number-of-islands-ii/)):** an `m x n` grid starts as water. After each position becomes land, return the island count.

```text
Input:  m = 1, n = 2, positions = [[0,0],[0,0],[0,1]]
Output: [1,1,1]
```

### Repeated positions (fork 11)

Activation adds 1 to the count. A position that is already land is not a new island.

```diff
-	land[id] = true; count++
+	if land[id] { out = append(out, count); continue }
+	land[id] = true; count++
```

Without the guard the sample returns `[1,2,2]`.

### Union only with land (fork 12)

A neighbour that is water has no island to join. Without the `land` check, water cells are unioned and each successful union decrements the count.

```text
1x3, positions (0,0), (0,2)
(0,0): count 1, union with water (0,1): count 0
(0,2): count 1, union with the same water cell: count 0
output [0 0], correct [1 2]
```

### Flatten with the column count (fork 13)

`id = row*n + col`, where `n` is the number of columns. `row*m + col` collides whenever `m != n`: on `2x3`, `(0,2)` and `(1,0)` both map to 2, and the second position is read as a repeat. Output `[1,1]`, correct `[1,2]`. On `3x2` the id can also run past `m*n`.

---

## 4. Equality Equations

**Problem ([LC 990 Satisfiability of Equality Equations](https://leetcode.com/problems/satisfiability-of-equality-equations/)):** return whether all equations of the form `a==b` or `a!=b` can hold at once.

```text
Input:  equations = ["a==b","b!=c","c==d"]
Output: true
```

### Check inequalities as they arrive (fork 14)

`==` only merges sets, so a pair that is separate now may be joined by a later line.

```text
["a!=c", "a==b", "b==c"]
one pass: a!=c checked when a and c are separate -> accepted; result true
two pass: after a==b, b==c the sets of a and c are one -> false
```

Process all equalities, then all inequalities.

### Treat `!=` as a two-colouring (fork 15)

Inequality looks like "opposite sides", which is parity DSU. Equality equations have unbounded values, so `!=` is not transitive in either direction: `a!=b` and `b!=c` say nothing about `a` and `c`.

`["a!=b","b!=c","c!=a"]` is satisfiable with `a=1, b=2, c=3`. A 2-colouring check reports a contradiction. The brute-force search over assignments confirms `true`.

> [!NOTE]
> `a!=a` needs no special case. `Find(a) == Find(a)` is true, so the inequality pass returns `false`.

---

## 5. Most Stones Removed

**Problem ([LC 947 Most Stones Removed with Same Row or Column](https://leetcode.com/problems/most-stones-removed-with-same-row-or-column/)):** a stone can be removed if another stone remains in its row or column. Return the maximum number removed.

```text
Input:  stones = [[0,0],[0,1],[1,0],[1,2],[2,1],[2,2]]
Output: 5
```

Accepted: each stone is the edge `union(row, 10001 + col)`. The answer is `stones - components`, where components are counted among the nodes that stones touch.

### Rows and columns in one id space (fork 16)

Without the `10001` shift, row 5 and column 5 are the same node.

```text
stones (1,2), (2,1) share no row and no column: answer 0
no shift: union(1,2) and union(2,1) join the same two nodes -> 1 component for 2 stones -> answer 1
```

### Count components over all nodes (fork 17)

`Find(i) == i` over all 20002 ids counts rows and columns no stone uses. One stone gives `1 - 20001 = -20000`. Count roots of the nodes that appear in a stone.

### Return the number of components (fork 18)

One component of `k` stones leaves one stone, so it removes `k - 1`. The total is `stones - components`. A single stone removes 0 but has 1 component.

### Link each stone only to the one before it (fork 19)

```text
stones (0,0), (1,1), (0,1)
adjacent pairs: (0,0)-(1,1) share nothing, (1,1)-(0,1) share column 1
-> 2 components, answer 1
(0,0) and (0,1) share row 0, so all three are connected: answer 2
```

Rows and columns as nodes remove the need to compare stones with each other.

---

## 6. Smallest String With Swaps

**Problem ([LC 1202 Smallest String With Swaps](https://leetcode.com/problems/smallest-string-with-swaps/)):** given a string and index pairs, any pair may be swapped any number of times. Return the lexicographically smallest string.

```text
Input:  s = "dcab", pairs = [[0,3],[1,2]]
Output: "bacd"
```

Accepted: union the pairs, collect each component's indexes in ascending order and its characters in sorted order, and write them back in that order.

### One conditional swap per pair (fork 20)

Swapping each pair once if it improves the string is one bubble pass. Swaps are repeatable, so a pair can matter again after another pair changes its characters.

```text
"cba", pairs (0,1), (1,2)
(0,1): c > b -> "bca"
(1,2): c > a -> "bac"
correct "abc": the pair (0,1) must run again after "a" reaches index 1
```

Connected indexes can reach every permutation of their characters, so sort the whole component.

### Write back in pair order (fork 21)

Sorted characters must go to ascending indexes. Collecting indexes in the order pairs mention them breaks this.

```text
"dcab", pairs (0,3), (1,2), (0,2)   -> one component {0,1,2,3}
indexes in pair order [0 3 1 2], sorted characters "abcd"
writes a->0, b->3, c->1, d->2 -> "acdb", correct "abcd"
```

Scanning `i = 0..n-1` and appending to `indexes[Find(i)]` yields ascending order with no extra sort.

### One pool for all components (fork 22)

Sorting every touched character together moves characters across components.

```text
"dcab", pairs (0,3), (1,2): components {0,3} and {1,2}
one pool gives "abcd"; index 0 may only hold d or b, so the answer is "bacd"
```

---

## 7. Edge Direction

DSU stores an undirected equivalence. An edge `a→b` and the path `b→...→a` are different facts, and DSU records neither.

```text
directed edges 0→1, 0→2, 1→2 (a DAG)
union(0,1) true, union(0,2) true, union(1,2) false -> "cycle"
```

The failed union means an undirected cycle. A directed graph needs three-colour DFS or Kahn's algorithm for cycle detection. DSU also cannot delete an edge. Bricks Falling When Hit adds the bricks back in reverse order for that reason (see `union-find-disjoint-set.md`).

---

## 8. Checklist

```text
1. Do I link roots (Find first), and does count drop only when Union returns true?
2. Do I read a set through Find, never through parent[x] directly?
3. Is the balancing rule a cost choice only, and do I still update size on every merge?
4. What key proves two items belong together: shared evidence, or a label?
5. Is the evidence transitive and not local, so it needs a map rather than a neighbour scan?
6. Does a negative constraint run after every positive constraint is processed?
7. Do two kinds of node (rows, columns) have disjoint id ranges?
8. Do I count only the nodes the input touched?
9. Is the grid id row*cols + col, and are water cells skipped?
10. Is the graph undirected, and do I need deletions?
```
