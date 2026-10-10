# Decision Archaeology: Union-Find

Companion to `markdown/dsa/union-find-disjoint-set.md`. That note builds the DSU from the parent forest upward. This note plays the candidate who meets each problem for the first time: the first version that looks reasonable, the verified input that breaks it, and what remains. Same method and shared catalog (`markdown/dsa/pitfall-patterns.md`) as the other decision-archaeology notes.

A broken DSU rarely crashes. It returns a plausible count or boolean that is wrong on one input shape. Every wrong turn below was run, and the failing input and both answers are real.

## 0. The Reference DSU

Every fix below uses this structure. Wrong turns change one piece of it.

```go
type DSU struct{ p, size []int }

func NewDSU(n int) *DSU {
	d := &DSU{make([]int, n), make([]int, n)}
	for i := range d.p {
		d.p[i], d.size[i] = i, 1
	}
	return d
}

func (d *DSU) Find(x int) int {
	for d.p[x] != x {
		d.p[x] = d.p[d.p[x]] // path halving
		x = d.p[x]
	}
	return x
}

// Union reports whether two different sets merged.
func (d *DSU) Union(a, b int) bool {
	a, b = d.Find(a), d.Find(b)
	if a == b {
		return false
	}
	if d.size[a] < d.size[b] {
		a, b = b, a
	}
	d.p[b] = a
	d.size[a] += d.size[b]
	return true
}
```

## 1. Redundant Connection ([LC 684](https://leetcode.com/problems/redundant-connection/))

A tree with nodes `1..n` gained one extra edge. Return the extra edge that appears last in the input.

```text
Input:  edges = [[1,2],[1,3],[2,3]]
Output: [2,3]
```

**Attempt 1: link the arguments, not their roots.** Writing `parent[a] = b` is the shortest union, and the cycle test `parent[a] == parent[b]` is the shortest check.

Counterexample (verified): on `[[1,2],[1,3],[2,3]]`, `parent[1] = 2`, then `parent[1] = 3` overwrites it. The link between `1` and `2` is gone. Edge `[2,3]` then compares `parent[2] = 2` with `parent[3] = 3` and sees different values, so no edge is reported. The true answer is `[2,3]`.

**Why it is wrong:** only a root represents its set. Overwriting a non-root `parent[a]` detaches `a`'s old subtree link and drops everything that was merged through it. Resolve both arguments with `Find`, then link one root under the other.

**Attempt 2: report any edge on the cycle.** The problem says the graph has one cycle, so the first edge you can show lies on it feels valid.

Counterexample (verified): `[[1,2],[2,3],[3,1]]`. Every edge is on the cycle, but the required answer is `[3,1]`, the last one in input order. The failed `Union` fires exactly on the edge that closes the cycle, which is the last cycle edge to arrive.

**Attempt 3: size the DSU by `n` nodes.** Labels run from `1` to `n`.

Counterexample (verified): `NewDSU(3)` on the first sample indexes `parent[3]` and panics. The number of edges equals the number of nodes here, so `NewDSU(len(edges)+1)` is correct. Shift labels or add one slot.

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

**Patterns surfaced:** P62 (link roots, not arguments), P64 (label space versus array size).

## 2. Counting Components ([LC 323](https://leetcode.com/problems/number-of-connected-components-in-an-undirected-graph/))

Count components among `n` nodes given undirected edges.

```text
Input:  n = 5, edges = [[0,1],[1,2],[3,4]]
Output: 2
```

**Attempt: start from `n` and subtract one per edge.** A tree on `k` nodes has `k-1` edges, so each edge "removes a component".

Counterexample (verified): `n = 3`, `edges = [[0,1],[1,2],[0,2]]`. Subtracting three times gives `0`. The graph is one component. The third edge joins nodes that are already together, and nothing merged.

**Why it is wrong:** the count changes only when `Union` merges two different sets. Gate the decrement on the return value.

```go
func countComponents(n int, edges [][]int) int {
	d := NewDSU(n)
	c := n
	for _, e := range edges {
		if d.Union(e[0], e[1]) {
			c--
		}
	}
	return c
}
```

Counting roots with `p[i] == i` after all unions is also correct, because only roots keep their own index. Counting distinct `p[i]` values is not: a non-root's parent may be a non-root.

**Patterns surfaced:** P63 (gate every count change on a real state change).

## 3. Number of Islands II ([LC 305](https://leetcode.com/problems/number-of-islands-ii/))

A grid starts as water. After each position becomes land, report the island count. A position can repeat.

```text
Input:  m = 3, n = 3, positions = [[0,0],[0,1],[1,2],[1,2],[2,1]]
Output: [1,1,2,2,3]
```

**Attempt 1: add one island per position.** Each update creates a one-cell island, so `count++`, then merge with neighbours.

Counterexample (verified): the fourth position repeats `[1,2]`. The attempt increments again and returns `[1,1,2,3,4]` against `[1,1,2,2,3]`. A repeated position changes nothing. Keep a land set and skip a position already in it, but still append the current count.

**Attempt 2: union with all four neighbours.** The `Union` call already ignores unrelated cells, so a land check feels redundant.

Counterexample (verified): positions `[[0,0],[2,2]]` on a `3 × 3` grid. Water cells get merged too, `Union` returns true for them, and the count goes negative (`[-1,-2]` against `[1,2]`). A neighbour exists in the DSU array whether or not it is land. Union only with neighbours in the land set.

**Attempt 3: flat ids and `±1` neighbours.** Cell `(r, c)` becomes `r*n + c`; left and right are `id ± 1`.

Counterexample (verified): `m = 2`, `n = 3`, positions `[[0,2],[1,0]]`. Ids are `2` and `3`, which differ by one, so they merge. The count is `[1,1]` against `[1,2]`. Cell `(0,2)` is at the end of row `0` and `(1,0)` is at the start of row `1`. Check the row and column bounds on `(r, c±1)` before flattening.

**Patterns surfaced:** P63 (activation gate: duplicates, water), P64 (flat index wrap-around).

## 4. Most Stones Removed ([LC 947](https://leetcode.com/problems/most-stones-removed-with-same-row-or-column/))

A stone can be removed if another remaining stone shares its row or column. Return the maximum number removed.

```text
Input:  stones = [[0,0],[0,1],[1,0],[1,2],[2,1],[2,2]]
Output: 5
```

**Attempt: union rows and columns in one id space.** Row `r` becomes node `r`, column `c` becomes node `c`.

Counterexample (verified): `stones = [[0,1],[1,0]]`. Row `0` and column `1` merge, then row `1` and column `0` merge. Node `1` is both "row 1" and "column 1", so the two groups join through a shared label. The answer is `1`. The stones share no row and no column, so the true answer is `0`.

**Why it is wrong:** rows and columns are different kinds of node. Offset one kind (`c + 10001` for coordinates up to `10^4`) so the ids cannot collide. The answer is stones minus components, counted as distinct roots over the stones' rows.

```go
func removeStones(stones [][]int) int {
	d := NewDSU(20002)
	for _, s := range stones {
		d.Union(s[0], s[1]+10001)
	}
	roots := map[int]bool{}
	for _, s := range stones {
		roots[d.Find(s[0])] = true
	}
	return len(stones) - len(roots)
}
```

Each component can be reduced to one stone, so removals equal stones minus components. Counting only components that contain stones is required; the other 20000 ids are untouched singletons.

**Patterns surfaced:** P64 (two kinds of node sharing one id space).

## 5. Accounts Merge ([LC 721](https://leetcode.com/problems/accounts-merge/)) and Smallest String With Swaps ([LC 1202](https://leetcode.com/problems/smallest-string-with-swaps/))

Both ask for a result per component. The wrong turn in each is to group by a key that is not the DSU's equivalence relation.

**Accounts Merge, attempt: group rows by name.** Rows with the same name are probably the same person.

Counterexample (verified): `[["John","a@mail.com"],["John","b@mail.com"]]` produces one group. The expected output has two accounts. Only a shared email is evidence, so unions come from emails and the name is read from a row after the grouping.

**Smallest String With Swaps, attempt 1: sort the whole string.** Swaps are allowed any number of times, so sort everything.

Counterexample (verified): `s = "dcab"`, `pairs = [[0,3],[1,2]]`. Whole-string sort gives `"abcd"`. Indices `0,3` and `1,2` are separate components, so `'d'` and `'b'` cannot swap with `'c'` and `'a'`. The answer is `"bacd"`.

**Attempt 2: apply each swap once if it helps.** One pass over the pairs, swapping when `s[a] > s[b]`.

Counterexample (verified): `s = "cba"`, `pairs = [[0,1],[1,2]]`. One pass gives `"bac"`. Reordering the pairs to `[[1,2],[0,1]]` gives a different wrong result, `"acb"`. The true answer is `"abc"`. Swaps compose through shared indices, so the reachable set is the whole component, not the result of one sweep.

**What works:** union the pairs, collect the indices of each component in ascending order, sort that component's characters, and write them back into the sorted indices.

```go
func smallestStringWithSwaps(s string, pairs [][]int) string {
	n := len(s)
	d := NewDSU(n)
	for _, p := range pairs {
		d.Union(p[0], p[1])
	}
	group := map[int][]int{}
	for i := 0; i < n; i++ {
		r := d.Find(i)
		group[r] = append(group[r], i) // indices come out ascending
	}
	res := []byte(s)
	for _, idx := range group {
		chars := make([]byte, len(idx))
		for k, i := range idx {
			chars[k] = s[i]
		}
		sort.Slice(chars, func(a, b int) bool { return chars[a] < chars[b] })
		for k, i := range idx {
			res[i] = chars[k]
		}
	}
	return string(res)
}
```

The write-back pairs the smallest character with the smallest index. Iterating `idx` out of ascending order would place small characters at later positions and miss the smallest string.

**Patterns surfaced:** P65 (grouping by the wrong key), P66 (one sweep of local operations is not the closure).

## 6. Satisfiability of Equality Equations ([LC 990](https://leetcode.com/problems/satisfiability-of-equality-equations/))

Return whether all equations like `a==b` and `a!=b` can hold together.

```text
Input:  equations = ["a==b","b!=a"]
Output: false
```

**Attempt: process equations in input order, one pass.** `==` unions; `!=` checks the roots at that moment.

Counterexample (verified): `["a!=b","b==c","a==c"]`. The `!=` is checked first, when `a` and `b` are in different sets, so it passes. The later equalities then force `a == c == b`. One pass returns `true`; the true answer is `false`.

**Why it is wrong:** an inequality is a claim about the final equivalence classes, not the classes at that moment. Run all `==` unions first, then check every `!=`.

```go
func equationsPossible(equations []string) bool {
	d := NewDSU(26)
	for _, e := range equations {
		if e[1] == '=' {
			d.Union(int(e[0]-'a'), int(e[3]-'a'))
		}
	}
	for _, e := range equations {
		if e[1] == '!' && d.Find(int(e[0]-'a')) == d.Find(int(e[3]-'a')) {
			return false
		}
	}
	return true
}
```

**Edge cases checked:** `"a!=a"` returns `false`, since a letter is always equal to itself and the second phase compares equal roots. A DSU cannot detect the contradiction while merging, because unions only add facts.

**Patterns surfaced:** P67 (checks against a relation that is still growing must wait until it is complete).

## 7. Evaluate Division ([LC 399](https://leetcode.com/problems/evaluate-division/))

Equations `a / b = v` define ratios. Answer queries, with `-1.0` when no relation is known.

```text
Input:  equations = [["a","b"],["b","c"]], values = [2.0,3.0],
        queries = [["a","c"],["c","a"],["a","a"],["x","x"]]
Output: [6.0, 0.16667, 1.0, -1.0]
```

**Attempt: use plain path compression, as in the reference `Find`.** Each node already points to its root, and compression is a pure speedup.

Counterexample (verified): in a weighted DSU, each node stores a ratio to its parent. Re-pointing `x` to the root without multiplying in the ratios along the skipped path makes the stored ratio refer to the wrong parent. On `a/b = 2`, `b/c = 3`, the query `a/c` returned `2.0` instead of `6.0` and `c/a` returned `0.5` instead of `0.1667`.

**Why it is wrong:** compression changes a node's parent, so the node's stored weight must change with it. Weight to the new parent is the old weight times the old parent's weight to the root. Do this inside the recursive `Find`, after the parent has been compressed.

```go
type WDSU struct {
	p []int
	w []float64 // w[x] = x / p[x]
}

func (d *WDSU) Find(x int) int {
	if d.p[x] == x {
		return x
	}
	r := d.Find(d.p[x])
	d.w[x] *= d.w[d.p[x]] // parent now points at the root
	d.p[x] = r
	return r
}
```

Union of `a / b = v` links `ra` under `rb` with `w[ra] = v * w[b] / w[a]`. An unknown name returns `-1.0`, including `x / x`; a known name over itself returns `1.0`.

**Patterns surfaced:** P68 (a cached shortcut must carry the data of the path it skips).

## 8. Recall Sheet

| Situation | Wrong move | Correct move |
|---|---|---|
| Link two sets | `parent[a] = b` | `Find` both, link roots |
| Count components | Decrement per edge | Decrement when `Union` is true |
| Streaming activation | Count every update, union every neighbour | Skip repeats, union only active neighbours |
| Grid to flat id | `±1` neighbour without bounds | Check `(r, c±1)` first |
| Two kinds of node | One shared id space | Offset one kind |
| Result per component | Group by name, sort whole input, one sweep | Group by `Find`, then process each group |
| `!=` with `==` | Check in input order | All unions, then all checks |
| Weighted ratios | Compress without updating weights | Fold the path weight into the node |
