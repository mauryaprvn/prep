# Decision Archaeology: Union-Find

Companion to `markdown/dsa/union-find-disjoint-set.md`. That note teaches the accepted code for each problem. This note lists the other versions a candidate would write first, the smallest input that breaks each one, and the rule that rules it out. Method as in `decision-archaeology.md`; shared catalog in `markdown/dsa/pitfall-patterns.md`.

Every counterexample was run in Go against a brute-force oracle (BFS or DFS recount, subset enumeration, or state-space search). "LC sample" says whether the wrong version still passes LeetCode's Example 1. Where it does, the sample cannot warn you.

## 0. Fork Table

| # | Problem | Fork | Wrong choice | Smallest failing input | True | Wrong | LC sample |
|---|---|---|---|---|---|---|---|
| 1 | DSU core | what `Union` links | raw nodes, `parent[a] = b` | edges `(0,1) (0,2)` | `0~1` | not joined | n/a |
| 2 | DSU core | when the count drops | every `Union` call | `n=3`, edges `(0,1) (0,1)` | 2 | 1 | n/a |
| 3 | DSU core | which root goes under | larger under smaller | `Union(k,0)` for `k=1..n-1` | depth 1 | depth `n-1` | n/a |
| 4 | LC 684 | which edge is returned | first edge on the cycle | `[[1,2],[2,3],[3,1]]` | `[3,1]` | `[1,2]` | fails |
| 5 | LC 684 | scan direction | reverse input order | `[[1,2],[1,3],[2,3]]` | `[2,3]` | `[1,2]` | fails |
| 6 | LC 1135 | union result | add cost on a failed union | triangle weights `1,2,3` | 3 | 6 | fails (12 vs 6) |
| 7 | LC 1135 | edge order | heaviest first | LC sample | 6 | 11 | fails |
| 8 | LC 1135 | completeness | skip `used == n-1` | `n=3`, `[[1,2,5]]` | -1 | 5 | n/a |
| 9 | LC 721 | DSU node key | account name | two Johns, disjoint emails | 2 accounts | 1 | fails |
| 10 | LC 721 | owner of an email | stored `firstOwner` | `[A e1] [A e2] [A e1 e2]` | 1 account | 2 | fails |
| 11 | LC 721 | emails used to link | first email only | `[A a b] [A b]` | 1 account | 2 | passes |
| 12 | LC 305 | repeated position | no `land` check | `1x2`, `(0,0) (0,0)` | `[1,1]` | `[1,2]` | passes |
| 13 | LC 305 | neighbors to union | include water | `1x2`, `(0,0)` | `[1]` | `[0]` | fails |
| 14 | LC 305 | decrement rule | once per land neighbor | `2x2`, fill in order | `[1,1,1,1]` | `[1,1,1,0]` | passes |
| 15 | LC 990 | one pass | check `!=` while scanning | `a==b b!=c c==a` | false | true | passes |
| 16 | LC 947 | node ids | row `i` and column `i` share id | `(0,1) (1,0)` | 0 | 1 | passes |
| 17 | LC 947 | initial count | `len(stones)` with edge model | `(0,0)` | 0 | 1 | passes |
| 18 | LC 1202 | grouping key | raw `parent[i]` | `cba`, pairs `(1,2) (0,1)` | `abc` | `bca` | passes |
| 19 | LC 1202 | pairs as swaps | apply each once | `cba`, pairs `(0,1) (1,2)` | `abc` | `bac` | passes |
| 20 | LC 399 | compress order | read parent weight before the parent is compressed | chain of 4, weight 2 each | 8 | 4 | passes |
| 21 | LC 399 | direction flip | store `a/b` instead of `b/a` | `2/1=4`, `0/2=3`, ask `0/1` | 12 | 1.33 | n/a |
| 22 | LC 1697 | comparison | `<=` | LC sample | `[false,true]` | `[true,true]` | fails |
| 23 | LC 1697 | query order | input order | one edge `(0,1,2)`, limits `5, 1` | `[true,false]` | `[true,true]` | n/a |
| 24 | LC 803 | restore count | skip the `-1` | LC sample | `[2]` | `[3]` | fails |
| 25 | LC 803 | negative growth | no clamp | hits `(1,0) (1,1)` | `[2,0]` | `[2,-1]` | passes |
| 26 | LC 803 | repeated hit | assign `0` / `1` | hits `(1,0) (1,0)` | `[2,0]` | `[0,2]` | passes |

---

## 1. The Core: What `Union` And `Find` Touch

**Problem:** keep a partition of `0..n-1` under `Union(a, b)` and answer `Find(a) == Find(b)`.

**Attempt 1: link the nodes you were given.** `parent[a] = b` is the shortest `Union`.

Edges `(0,1)` then `(0,2)`:

```text
parent[0] = 1      0 -> 1
parent[0] = 2      0 -> 2     the link 0 -> 1 is overwritten
Find(0) = 2, Find(1) = 1      0 and 1 are reported disconnected
```

`a` already belonged to a group. Overwriting its parent detaches `a` from everything that reached the root through `a`'s old link. The fix is to link roots: `parent[Find(b)] = Find(a)`. A root has no link to lose, and its whole tree moves with it.

**Attempt 2: decrement the component count on every `Union`.** With `n=3` and edges `(0,1)`, `(0,1)` the true count is 2. Decrementing per call gives 1. The second call finds `Find(0) == Find(1)`, changes nothing, and must not count. Decrement only when `Union` returns `true`.

LC 323 sample (`n=5`, edges `(0,1) (1,2) (3,4)`, answer 2) has no repeated edge, so it cannot catch this.

**Attempt 3: put the larger root under the smaller.** Every answer stays correct. Only depth changes.

```text
Union(k, 0) for k = 1 .. n-1       k is a singleton, 0's root is the big tree
larger under smaller:  the big root goes under k, depth grows by 1 per call
smaller under larger:  k goes under the big root, depth stays 1
```

| n | max depth, larger under smaller | max depth, smaller under larger |
|---|---|---|
| 8 | 7 | 1 |
| 16 | 15 | 1 |
| 1024 | 1023 | 1 |

> [!CAUTION]
> This bug returns correct answers. It shows up as a slow `Find` on large input, or as a stack overflow in a recursive `Find`. Tests on small inputs never fail. (P51)

**What survives:** link roots, count successful unions, put the smaller root under the larger.

```diff
- parent[a] = b
+ ra, rb := d.Find(a), d.Find(b)
+ if ra == rb { return false }
+ if d.size[ra] < d.size[rb] { ra, rb = rb, ra }
+ d.parent[rb] = ra
+ d.size[ra] += d.size[rb]
+ return true
```

**Patterns:** new **P62** (an operation meant for a group applied to a member) and **P63** (bookkeeping per attempted event instead of per state change); P51 for the depth.

---

## 2. Redundant Connection

**Problem ([LC 684 Redundant Connection](https://leetcode.com/problems/redundant-connection/)):** a tree gained one extra edge. Return the edge to remove. If several work, return the one that occurs last in the input.

```text
Input:  edges = [[1,2],[1,3],[2,3]]
Output: [2,3]
```

**Attempt 1: return any edge on the cycle, such as the first.** The statement says removing it must leave a tree, and every cycle edge does. A candidate who skips "last in the input" picks the first one found.

`[[1,2],[2,3],[3,1]]`: all three edges are on the cycle. The first-on-cycle rule returns `[1,2]`; the answer is `[3,1]`. On the sample it returns `[1,2]` and the answer is `[2,3]`.

**Attempt 2: scan the input from the end.** "Last in the input" suggests starting at the end and returning the first edge whose union fails. This is the same answer as attempt 1. In a reverse scan every non-cycle edge joins, and the first failure comes when the last cycle edge has been seen, which is the cycle edge with the smallest input index.

`[[1,2],[1,3],[2,3]]` reversed: `(2,3)` joins, `(1,3)` joins, `(1,2)` fails. It returns `[1,2]`; the answer is `[2,3]`.

**What survives:** scan forward and return the first failed union. A forward scan builds a forest of the edges seen so far, so the first edge that closes a cycle is the last cycle edge in input order. Verified against "remove edge `i` from the end and test for a tree" on 20,000 random graphs with `n` from 3 to 5.

**Patterns:** P7 (a tie, here "any cycle edge", resolved without checking that the statement picks one).

---

## 3. Kruskal

**Problem ([LC 1135 Connecting Cities With Minimum Cost](https://leetcode.com/problems/connecting-cities-with-minimum-cost/)):** return the minimum total cost to connect all `n` cities, or `-1`.

```text
Input:  n = 3, connections = [[1,2,5],[1,3,6],[2,3,1]]
Output: 6
```

**Attempt 1: add the weight of every edge visited, and let `Union` merge quietly.** Triangle with weights `1, 2, 3`: edges 1 and 2 already connect all three cities, so the answer is 3. Adding the failed third edge gives 6. On the LC sample the sorted weights are `1, 5, 6`; the edge of weight 6 joins `1` and `3`, already connected through `2`. Adding it gives 12, so the sample catches this one.

**Attempt 2: sort heaviest first.** The tree is valid and connected, but it is the maximum spanning tree. LC sample: 11 instead of 6.

**Attempt 3: return the total when the loop ends.** `n=3`, `[[1,2,5]]`: city 3 has no edge. The loop finishes with total 5. A spanning tree has exactly `n-1` accepted edges. Return `-1` unless `used == n-1`. (P25)

**What survives:** sort ascending, add the weight only when `Union` returns `true`, count accepted edges, and compare to `n-1`.

---

## 4. Accounts Merge

**Problem ([LC 721 Accounts Merge](https://leetcode.com/problems/accounts-merge/)):** merge accounts that share an email.

```text
Input:  accounts = [["John","johnsmith@mail.com","john_newyork@mail.com"],
                    ["John","johnsmith@mail.com","john00@mail.com"],
                    ["Mary","mary@mail.com"],
                    ["John","johnnybravo@mail.com"]]
Output: [["John","john00@mail.com","john_newyork@mail.com","johnsmith@mail.com"],
         ["Mary","mary@mail.com"],
         ["John","johnnybravo@mail.com"]]
```

**Attempt 1: union accounts that have the same name.** A name looks like an identity. Two people can be called John.

`[["John","a@x"],["John","b@x"]]`: no shared email, so two people. Name-keyed DSU returns one account holding both. The LC sample has three Johns and merges the third into the first two, so it fails. (P64)

**Attempt 2: build the DSU correctly, then read `firstOwner[email]` when emitting.** The map was written before later unions ran, so the stored account may no longer be a root.

`[["A","e1"],["A","e2"],["A","e1","e2"]]`: `firstOwner` is `e1 -> 0`, `e2 -> 1`. Row 2 unions `2~0` and `2~1`, so all three rows are one person. Emitting by `firstOwner` groups `e1` under 0 and `e2` under 1 and returns two accounts. Emit by `Find(firstOwner[email])`. (P62)

**Attempt 3: link rows only through their first email.** `[["A","a","b"],["A","b"]]` shares `b`, but the first emails differ (`a` and `b`), so the rows stay apart. Every email must be recorded and checked. The LC sample passes this version because each repeated email in it is also a first email.

---

## 5. Number Of Islands II

**Problem ([LC 305 Number of Islands II](https://leetcode.com/problems/number-of-islands-ii/)):** after each land addition on an initially water grid, report the number of islands.

```text
Input:  m = 3, n = 3, positions = [[0,0],[0,1],[1,2],[2,1]]
Output: [1,1,2,3]
```

**Attempt 1: no `land` check before activating.** Positions can repeat. `1x2`, `[[0,0],[0,0]]`: true `[1,1]`; the second activation adds one more island, so `[1,2]`. The LC sample has no repeat. Only the water-to-land change creates a component. (P63)

**Attempt 2: union with every in-bounds neighbor.** The DSU array already has a node for water cells, so `Union` succeeds against them and the count drops. `1x2`, `[[0,0]]`: count becomes `1 - 1 = 0`; the answer is `[1]`. On the LC sample the counts run `-1, -2, -3, -4`. Skip neighbors where `land[neighbor]` is false.

**Attempt 3: subtract one per land neighbor.** 2x2, fill `(0,0) (0,1) (1,0) (1,1)`. The last cell touches `(0,1)` and `(1,0)`, which are already one island. Count before: 1. Add the cell: 2. Subtract per neighbor: 0. The answer is `1`. Only the first successful union merges two islands; the second returns `false`. Subtract on `Union == true`.

The LC sample passes this version because no new cell touches two cells of the same island.

---

## 6. Satisfiability Of Equality Equations

**Problem ([LC 990 Satisfiability of Equality Equations](https://leetcode.com/problems/satisfiability-of-equality-equations/)):** equations `x==y` and `x!=y` over lowercase letters. Return whether some assignment satisfies all.

```text
Input:  equations = ["a==b","b!=a"]
Output: false
```

**Attempt 1: one left-to-right pass, `==` unions, `!=` checks.** Each `!=` is judged against the unions seen so far. Components only merge, so a pair that is separate now can be joined by an equation later.

```text
["a==b","b!=c","c==a"]
a==b   union a,b
b!=c   b and c are separate so far   -> accepted
c==a   union c,a                     b, c now in one component
```

True answer false (`b == a == c` contradicts `b != c`). The single pass returns true. The LC sample `["a==b","b!=a"]` puts the contradiction after the union and passes. (P10)

**What survives:** two passes. Verified against an enumeration of all assignments on 5,000 random sets over 4 letters: no mismatch.

---

## 7. Most Stones Removed

**Problem ([LC 947 Most Stones Removed with Same Row or Column](https://leetcode.com/problems/most-stones-removed-with-same-row-or-column/)):** a stone can be removed if another stone shares its row or column.

```text
Input:  stones = [[0,0],[0,1],[1,0],[1,2],[2,1],[2,2]]
Output: 5
```

**Attempt 1: use the row number and the column number as node ids.** Row 1 and column 1 become the same node.

`[[0,1],[1,0]]` share no row or column, so 0 stones can go. Stone `(0,1)` unions ids 0 and 1. Stone `(1,0)` unions ids 1 and 0. They form one component, the code reports 1 removal.

Offset one axis by more than the largest coordinate. (P64)

**Attempt 2: start the component count at `len(stones)`.** That counts stones as nodes. This version unions rows with columns, so a stone is an edge. `[[0,0]]`: the count starts at 1, the one union succeeds and takes it to 0, so the code removes 1 stone from a board where none can go. The correct count starts at 0 and gains 1 per newly activated row or column.

Counting all roots of the whole `2 * 10001` array fails the same way: `[[0,0]]` gives `1 - 20001 = -20000`. Unused ids are singleton roots that belong to no stone.

Both wrong versions pass the LC sample.

---

## 8. Smallest String With Swaps

**Problem ([LC 1202 Smallest String With Swaps](https://leetcode.com/problems/smallest-string-with-swaps/)):** swap `s[a]` and `s[b]` for any listed pair, any number of times. Return the smallest string.

```text
Input:  s = "dcab", pairs = [[0,3],[1,2]]
Output: "bacd"
```

**Attempt 1: group indexes by `parent[i]`.** The array holds the next step toward the root, which equals the root only for children of the root.

`s = "cba"`, pairs `(1,2)` then `(0,1)`, with `parent[rootB] = rootA`:

```text
(1,2): parent[2] = 1
(0,1): Find(0)=0, Find(1)=1, parent[1] = 0
parent = [0, 0, 1]
groups by raw parent: {0,1} and {2}
sort within groups -> "bca"      true answer "abc"
```

Group by `Find(i)`. (P62)

**Attempt 2: treat each pair as one swap to perform.** A pair is permission that can be reused. Applying each once, in order, as a compare-and-swap on `cba` with pairs `(0,1) (1,2)`: `bca`, then `bac`. True: `abc`, since 0, 1, 2 form one pool. Verified by BFS over all reachable strings.

Both pass the LC sample, whose pairs are disjoint.

---

## 9. Evaluate Division

**Problem ([LC 399 Evaluate Division](https://leetcode.com/problems/evaluate-division/)):** equations `a / b = v`; answer queries `x / y`, or `-1.0`.

```text
Input:  equations = [["a","b"],["b","c"]], values = [2.0,3.0],
        queries = [["a","c"],["b","a"],["a","e"],["a","a"],["x","x"]]
Output: [6.0,0.5,-1.0,1.0,-1.0]
```

**Attempt 1: in `Find`, multiply by the parent's weight before the parent is compressed.**

```go
// wrong order
old := d.parent[x]
d.weight[x] *= d.weight[old]      // old's weight is to old's parent, not to the root
d.parent[x] = d.Find(old)
```

After `Find(old)`, `weight[old]` is a ratio to the root, but `x` already used the earlier value. The bug needs a path of three links. Chain `3 -> 2 -> 1 -> 0`, every weight 2 (child / parent):

```text
correct  Find(3): weights [1, 2, 4, 8]
wrong    Find(3): weights [1, 2, 4, 4]       query 3/0 returns 4, true 8
```

With union by size, depth 3 needs 8 nodes. On 300,000 random equation sets with up to 7 nodes the wrong order never failed. At 8 nodes it fails, for example edges `(5/7=3) (1/7=2) (5/0=4) (6/3=4) (2/4=3) (6/2=4) (0/2=3)`, query `0/4`: true 9, wrong 3. The LC sample is too small to build such a path. Compress first (`parent[x] = Find(old)`), then multiply by `weight[old]`. (P60, a name read before the line that changes it)

**Attempt 2: store the same ratio whichever root goes on top.** `Union(a, b, v)` stores `rootB / rootA` when `rootB` goes under `rootA`. When the smaller root is `rootA`, the stored ratio is the reciprocal.

Equations `2/1 = 4`, `0/2 = 3`. Query `0/1`:

```text
Union(2, 1, 4): sizes tie, root 1 goes under root 2, weight[1] = 1/4
Union(0, 2, 3): root 0 (size 1) goes under root 2 (size 2)
  correct weight[0] = v * w[b] / w[a] = 3
  copied   weight[0] = w[a] / (v * w[b]) = 1/3
Query 0/1 = 3 / (1/4) = 12 (true), 1/3 / (1/4) = 1.33 (wrong)
```

The tutorial covers this by inverting `value` when swapping.

**Attempt 3: answer `x / x` as `1.0` before looking up ids.** `["x","x"]` where `x` never appeared must be `-1.0`. Check that both names exist first.

---

## 10. Checking Existence Of Edge Length Limited Paths

**Problem ([LC 1697](https://leetcode.com/problems/checking-existence-of-edge-length-limited-paths/)):** for each query `(p, q, limit)`, is there a path from `p` to `q` whose every edge is strictly shorter than `limit`?

```text
Input:  n = 3, edgeList = [[0,1,2],[1,2,4],[2,0,8],[1,0,16]],
        queries = [[0,1,2],[0,2,5]]
Output: [false,true]
```

**Attempt 1: add edges while `weight <= limit`.** The sample fails: query `(0,1,2)` has edge `(0,1)` of weight 2, equal to the limit. The wrong code adds it and answers true. The statement says strictly less.

**Attempt 2: sweep queries in input order.** The edge pointer only moves forward, so it assumes limits only grow. Edge `(0,1,2)`, queries `(0,1,5)` then `(0,1,1)`:

```text
query limit 5: add weight 2     -> connected, true
query limit 1: edge already in  -> connected, true      true answer: false
```

Sort the queries by limit, keep each query's original index, and write the answer to that index.

---

## 11. Bricks Falling When Hit

**Problem ([LC 803 Bricks Falling When Hit](https://leetcode.com/problems/bricks-falling-when-hit/)):** after each hit, count the bricks that fall.

```text
Input:  grid = [[1,0,0,0],[1,1,1,0]], hits = [[1,0]]
Output: [2]
```

**Attempt 1: read the growth of the roof's component as the answer.** Restoring the hit brick reconnects the fallen bricks and also adds the restored brick itself. LC sample: growth is 3 and the answer is 2. Subtract 1 for the restored brick. (P63)

**Attempt 2: skip the clamp.** If the restored brick does not touch the roof's component, the growth is 0 and `0 - 1 = -1`. Hits `(1,0)` then `(1,1)` on the sample grid: brute force gives `[2, 0]`. The wrong version returns `[2, -1]`. Take `max(0, growth - 1)`.

**Attempt 3: mark hits by assigning `0`, and restore by assigning `1`.** Two failures:

- a hit on an empty cell is restored as a brick that never existed;
- a repeated hit restores the brick on its first reverse visit, so the later (in time) hit gets credit.

Hits `(1,0)` and `(1,0)` on the sample grid: true `[2, 0]`, the assignment version returns `[0, 2]`. Decrement on each hit and restore only when the value returns to 1. (P63)

---

## 12. Checklist

```text
1. Does Union/Find act on roots? Does any code read parent[] or size[] of a non-root?
2. Does every counter change on a state change (Union == true, water -> land)?
3. Is the DSU node a unique identity? Does a name, row, or column share an id with something else?
4. Does a map written before the unions get resolved through Find at the end?
5. Are constraints that can only merge components checked after all merges?
6. Does the weight update run after the parent's path is compressed?
7. When two roots swap sides, does the stored value invert?
8. Is the comparison strict or non-strict as the statement says, and is the sweep order sorted?
9. For a reverse sweep: duplicate hits, empty-cell hits, and the restored element itself.
10. Is a spanning/completeness count (used == n-1) checked after the loop?
```
