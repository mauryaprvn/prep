# Dynamic Programming — Tree DP

Continues the series ([hub](dynamic-programming.md) · [1-D](dynamic-programming-1d.md) · [bitmask](dynamic-programming-bitmask.md)). Tree DP is the same pipeline with the **state living on the nodes of a tree** instead of cells of an array. The one structural change: there is no linear index to run a loop over, so the "fill order" is a **post-order DFS** — a node is solved only after all of its children. In a tree, the recursion *is* the tabulation: a DFS that returns a value to its parent already visits children before parents, which is exactly the dependency order a bottom-up table needs.

![The tree DP family](assets/dynamic-programming-tree/tree-map.svg)

The mental model: every node hands its parent a small **summary** computed from its children's summaries. Leaves are the base cases; values flow **up** to the root. Often the summary is a *pair* — "best if I take this node" vs "best if I don't" — and the parent picks.

![Values flow up: leaves are the base, each node combines its children](assets/dynamic-programming-tree/tree-post-order.svg)

> Go 1.21+ has builtin `min`/`max`; `math.MinInt` (from `math`) seeds a running maximum. Binary-tree problems use the usual `TreeNode`; general-tree problems take an adjacency list and pass a `parent` to avoid walking back up an edge.

```go
type TreeNode struct {
    Val         int
    Left, Right *TreeNode
}
```

---

## Problem 1: House Robber III — two states per node

> **Problem.** A binary tree of house values; you cannot rob two **directly connected** houses. Maximize the loot. ([LeetCode 337](https://leetcode.com/problems/house-robber-iii/).)
> **Example.** `root = [3, 2, 3, null, 3, null, 1]` → `7` — rob the root `3` plus the two leaf `3` and `1` (`3 + 3 + 1`).

This is [House Robber](dynamic-programming-1d.md) with the line bent into a tree. On a line, `dp[i]` looked back one or two cells; on a tree, the "previous" houses are the **children**, and the take/skip constraint is the same: if you rob a node you must skip its children.

The clean state is a **pair returned per node**, so the parent can decide without re-walking the subtree:

1. **State.** `dfs(node)` returns `(rob, skip)` — the best loot in this subtree *if we rob `node`* and *if we don't*.
2. **Choices.** Rob `node` ⇒ must **skip** both children. Skip `node` ⇒ each child is free to take its own better option.
3. **Combine.** `rob = node.Val + leftSkip + rightSkip`; `skip = max(child rob, child skip)` summed over children.

```text
rob(node)  = node.Val + skip(left) + skip(right)
skip(node) = max(rob(left), skip(left)) + max(rob(right), skip(right))
base: rob(nil) = skip(nil) = 0
answer: max(rob(root), skip(root))
```

```go
func rob(root *TreeNode) int {
    var dfs func(*TreeNode) (int, int) // (rob this node, skip this node)
    dfs = func(node *TreeNode) (int, int) {
        if node == nil {
            return 0, 0 // base case = the empty subtree
        }
        lr, ls := dfs(node.Left)  // child summaries arrive first (post-order)
        rr, rs := dfs(node.Right)
        robThis := node.Val + ls + rs           // rob node -> children must be skipped
        skipThis := max(lr, ls) + max(rr, rs)   // skip node -> children pick their best
        return robThis, skipThis
    }
    r, s := dfs(root)
    return max(r, s)
}
```

`O(n)` time, `O(h)` stack. **This is the whole template for "DP on trees":** return a tuple of per-node states from a post-order DFS; the parent combines the children's tuples. Returning a *pair* (instead of a single number) is the tree analogue of carrying an extra dimension in the array DPs — here the dimension is "did I use the node above me?"

---

## Problem 2: Binary Tree Maximum Path Sum — the "bend" trick

> **Problem.** Find the maximum sum of any path; a path is any node-to-node route and need **not** pass through the root. ([LeetCode 124](https://leetcode.com/problems/binary-tree-maximum-path-sum/).)
> **Example.** `root = [-10, 9, 20, null, null, 15, 7]` → `42` — the path `15 → 20 → 7`.

This introduces a pattern you will reuse constantly in tree DP: **what a node returns to its parent is *not* the same as the answer it contributes.** A path that bends — going *up from the left child, through the node, down to the right child* — cannot be extended any further upward; it is a complete candidate answer. But a path that will continue up to the parent may only use **one** side.

![A path can bend at a node (an answer) or continue up one side (a return value)](assets/dynamic-programming-tree/tree-bend.svg)

- **Return to parent:** `node.Val + max(leftGain, rightGain)` — only one branch may extend upward.
- **Update the global best:** `node.Val + leftGain + rightGain` — the bend, counted once at its peak.
- Clamp negative gains to `0`: a branch that only subtracts is better left unused.

```go
func maxPathSum(root *TreeNode) int {
    best := math.MinInt
    var gain func(*TreeNode) int
    gain = func(node *TreeNode) int {
        if node == nil {
            return 0
        }
        l := max(gain(node.Left), 0)  // drop a branch that would only hurt
        r := max(gain(node.Right), 0)
        best = max(best, node.Val+l+r) // path BENDS here -> a finished candidate
        return node.Val + max(l, r)    // path CONTINUES up -> only one side allowed
    }
    gain(root)
    return best
}
```

[Diameter of Binary Tree — LeetCode 543](https://leetcode.com/problems/diameter-of-binary-tree/) is the same shape with edges instead of values: `height` returns `1 + max(left, right)` to the parent, while the global best is `left + right` (the path bending through the node). Whenever a node's *answer* spans both children but its *return value* may only use one, you are in this pattern.

```go
func diameterOfBinaryTree(root *TreeNode) int {
    best := 0
    var height func(*TreeNode) int
    height = func(node *TreeNode) int {
        if node == nil {
            return 0
        }
        l := height(node.Left)
        r := height(node.Right)
        best = max(best, l+r)   // longest path bending through node (in edges)
        return 1 + max(l, r)    // height handed upward uses one side
    }
    height(root)
    return best
}
```

---

## Problem 3: Rerooting — an answer for *every* node

Everything so far fixed the root and computed one answer. The next level is **rerooting** (a.k.a. the *up-and-down* / two-pass technique): compute, for **every** node, the answer as if *it* were the root — in `O(n)` total rather than `O(n²)` re-runs.

> **Problem.** [Sum of Distances in Tree — LeetCode 834](https://leetcode.com/problems/sum-of-distances-in-tree/): for each node, return the sum of distances to all other nodes.
> **Example.** `n = 6`, `edges = [[0,1],[0,2],[2,3],[2,4],[2,5]]` → `[8, 12, 6, 10, 10, 10]`.

First remove one source of confusion: `edges` is not already a rooted tree. It is just an undirected list like:

```text
edges = [[0,1], [0,2], [2,3], [2,4], [2,5]]
```

So the first step builds an adjacency list:

```text
0: [1, 2]
1: [0]
2: [0, 3, 4, 5]
3: [2]
4: [2]
5: [2]
```

When DFS starts at `0`, we *temporarily choose* `0` as the root. From then on, every undirected edge has a direction for this traversal: if we came from `parent`, every neighbor except `parent` is treated as a child.

```text
          0
        /   \
       1     2
           / | \
          3  4  5
```

That is why the DFS takes `(node, parent)`. Node `2` has neighbors `[0,3,4,5]`; when `post(2, 0)` runs, it skips neighbor `0` because that is the edge back to the parent, then traverses `3`, `4`, and `5` as children. This is the standard way to traverse an undirected tree without needing a separate `visited` set.

Before writing the recurrence, ask what a child subtree must hand to its parent. The parent does not need every individual path from the child to each leaf; it needs a compressed package that lets it calculate the subtree's contribution after crossing one extra edge. That package has two numbers: `S`, the total distance from the child root to all nodes inside that child subtree, and `K`, how many nodes are inside that subtree, including the child itself. `S` is needed because the final answer is a sum of distances, so the parent must inherit the total distance already accumulated inside the subtree. `K` is needed because when the parent looks into that subtree, every one of those `K` nodes is exactly one edge farther away, so the parent must add `+1` exactly `K` times. In short: `S` preserves the total distance already known; `K` tells how much that total changes when we move one edge upward.

![Subtree package intuition: S is the inside distance total, K is how many nodes shift by one edge](assets/dynamic-programming-tree/subtree-package-sk.svg)

Why does `S + K` work? Because every path from parent `0` into child `2`'s subtree must first cross the edge `0 -> 2`, then continue from `2`:

```text
dist(0,2) = 1 + dist(2,2) = 1 + 0
dist(0,3) = 1 + dist(2,3) = 1 + 1
dist(0,4) = 1 + dist(2,4) = 1 + 1
dist(0,5) = 1 + dist(2,5) = 1 + 1
```

Summing those equations gives:

```text
dist(0,2)+dist(0,3)+dist(0,4)+dist(0,5)
= (dist(2,2)+dist(2,3)+dist(2,4)+dist(2,5)) + 4
= S + K
```

So `S + K` is just a smart tabulation of all parent-to-subtree distances. Instead of walking from `0` to every node under `2` and adding each path separately, the child returns the inside total `S`, and the parent adds one edge for each of the `K` nodes.

With that package idea, the first DFS just computes the package for every subtree after temporarily rooting the tree at `0`. The code names the package values `count` and `ans`:

- `count[v]` is `K`: how many nodes are in `v`'s subtree, including `v`.
- `ans[v]` is `S`: the sum of distances from `v` to nodes inside `v`'s own subtree.

The recurrence is the same `S + K` idea written for every child:

```text
base leaf: count[leaf] = 1, ans[leaf] = 0

count[v] = 1 + sum of count[child]
ans[v]   = sum over children of ans[child] + count[child]
```

On the example tree:

```text
leaf 1: count=1, ans=0
leaf 3: count=1, ans=0
leaf 4: count=1, ans=0
leaf 5: count=1, ans=0

node 2:
  count[2] = 1 + 1 + 1 + 1 = 4
  ans[2]   = (0+1) + (0+1) + (0+1) = 3

node 0:
  child 1 contributes ans[1] + count[1] = 0 + 1 = 1
  child 2 contributes ans[2] + count[2] = 3 + 4 = 7
  ans[0] = 1 + 7 = 8
```

That `8` is the real sum of distances from root `0`:

```text
dist(0,1)=1, dist(0,2)=1, dist(0,3)=2, dist(0,4)=2, dist(0,5)=2
total = 1 + 1 + 2 + 2 + 2 = 8
```

This gives a correct whole-tree answer for the arbitrary root `0`, plus subtree sizes for every node. To fill the remaining answers, reroot one edge at a time. The important mental shift is: **do not build two new totals**. Start with the parent's existing full total and edit its line items.

For the example, move the root from `0` to child `2`:

```text
old total from 0:
node 0: 0
node 1: 1
node 2: 1
node 3: 2
node 4: 2
node 5: 2
ans[0] = 8
```

After moving the root to `2`, every old line item changes by exactly `-1` or `+1`.

Nodes in `2`'s subtree lose the first edge `0 -> 2` from their old path:

```text
dist(2,2) = dist(0,2) - 1
dist(2,3) = dist(0,3) - 1
dist(2,4) = dist(0,4) - 1
dist(2,5) = dist(0,5) - 1
```

There are `count[2] = 4` such nodes, so the old total decreases by `4`.

Nodes outside `2`'s subtree now need to first climb back through `2 -> 0`:

```text
dist(2,0) = dist(0,0) + 1
dist(2,1) = dist(0,1) + 1
```

There are `n - count[2] = 2` such nodes, so the old total increases by `2`.

That is why `ans[0]` appears only once:

```text
new answer = old full answer + total change

ans[2] = ans[0] - count[2] + (n - count[2])
       = 8      - 4        + 2
       = 6
```

Check directly from node `2`:

```text
dist(2,0)=1, dist(2,1)=2, dist(2,3)=1, dist(2,4)=1, dist(2,5)=1
total = 1 + 2 + 1 + 1 + 1 = 6
```

That is the whole rerooting idea: **solve one root fully, then slide the root across each edge by editing the existing full total.** The child subtree contributes a `-1` delta per subtree node; the rest of the tree contributes a `+1` delta per outside node.

```go
func sumOfDistancesInTree(n int, edges [][]int) []int {
    g := make([][]int, n)
    for _, e := range edges {
        g[e[0]] = append(g[e[0]], e[1])
        g[e[1]] = append(g[e[1]], e[0])
    }
    count := make([]int, n) // subtree sizes (rooted at 0)
    ans := make([]int, n)

    var post func(node, parent int) // gather each subtree's S/K package upward
    post = func(node, parent int) {
        count[node] = 1
        for _, ch := range g[node] {
            if ch == parent {
                continue
            }
            post(ch, node)
            count[node] += count[ch]
            ans[node] += ans[ch] + count[ch] // every subtree node is one step farther
        }
    }
    post(0, -1)

    var pre func(node, parent int) // edit parent totals into child totals
    pre = func(node, parent int) {
        for _, ch := range g[node] {
            if ch == parent {
                continue
            }
            // move root from node to ch by editing the existing full total
            ans[ch] = ans[node] - count[ch] + (n - count[ch])
            pre(ch, node)
        }
    }
    pre(0, -1)
    return ans
}
```

`O(n)` time. The reusable idea: **first gather each subtree's package, then convert a parent's whole-tree answer into each child's whole-tree answer by editing the existing total.** That `O(1)` "what changes when the root moves by one edge?" formula is the creative step — the rest is two DFS templates you already know.

---

## The translation checklist for trees

Tree DP feels different because you never write an explicit `for` loop over a `dp[]` array — yet the same four ideas map across exactly. The "index inversion" becomes "process children before parents," which a post-order DFS gives you for free:

![Tree DP translation: recursion already fills child-before-parent, the post-order is the table](assets/dynamic-programming-tree/tree-index-inversion.svg)

```text
Linear / grid DP                 Tree DP
  dp[i]                    ->      dfs(node) return value (a number or tuple)
  base dp[0]              ->       base dfs(nil) = 0   (empty subtree)
  loop fills 0 -> n        ->      post-order DFS: children before parent
  dp[i] reads dp[i-1..]   ->       node reads its children's returns
  answer dp[n]            ->       answer at root, or a global `best` updated en route
```

The only genuinely new tree-specific move is **rerooting**, which has no linear analogue because an array has two ends but a tree has `n` possible "roots."

---

## Recall card — tree DP

```text
SHAPE      state lives on nodes ; a post-order DFS IS the tabulation
           (children solved before parent — the natural dependency order)
           base case = empty subtree (nil) ; answer at the root

TUPLE      return a tuple per node when the parent needs more than one number
           House Robber III: (rob, skip)
             rob  = val + skip(L) + skip(R)
             skip = max(rob,skip)(L) + max(rob,skip)(R)

BEND       return-to-parent != contributed-answer
           Max Path Sum / Diameter:
             return  val + max(left, right)   (one side can extend up)
             best   = val + left + right      (the bend, a finished path)
           clamp negative child gains to 0

REROOT     an answer for EVERY node in O(n) via two passes
           gather subtree packages: count[v] = K, ans[v] = S
           edit parent total: ans[child] = ans[parent] - count[child] + (n - count[child])
           creative step = "what changes when the root moves one edge?"
```

---

## What's next

- **[Digit DP](dynamic-programming-digit.md)** — count numbers in a range with a digit property by building the number digit by digit.
- Back to the [hub](dynamic-programming.md) for the full series map.
