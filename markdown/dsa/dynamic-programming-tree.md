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

The two passes are the tree analogue of the index inversion — first information flows **up** (subtree answers), then it flows **down** (reroot each child from its parent's already-complete answer):

![Rerooting: pass 1 gathers subtree answers up, pass 2 pushes the global answer down](assets/dynamic-programming-tree/tree-reroot.svg)

**Pass 1 (post-order, up).** Root at `0`. Compute `count[v]` = subtree size and `ans[0]` = sum of distances from the root, by accumulating each child's answer plus one extra step for every node in that subtree:

```text
count[v] = 1 + sum of count[child]
ans[0]   = sum over children of  ans[child] + count[child]
```

**Pass 2 (pre-order, down).** Move the root from `v` to a child `c`. Every node *inside* `c`'s subtree gets **one step closer** (there are `count[c]` of them); every node *outside* gets **one step farther** (there are `n - count[c]`):

```text
ans[c] = ans[v] - count[c] + (n - count[c])
```

```go
func sumOfDistancesInTree(n int, edges [][]int) []int {
    g := make([][]int, n)
    for _, e := range edges {
        g[e[0]] = append(g[e[0]], e[1])
        g[e[1]] = append(g[e[1]], e[0])
    }
    count := make([]int, n) // subtree sizes (rooted at 0)
    ans := make([]int, n)

    var post func(node, parent int) // PASS 1: gather subtree info upward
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

    var pre func(node, parent int) // PASS 2: reroot downward
    pre = func(node, parent int) {
        for _, ch := range g[node] {
            if ch == parent {
                continue
            }
            // move root from node to ch: count[ch] nodes get closer, the rest farther
            ans[ch] = ans[node] - count[ch] + (n - count[ch])
            pre(ch, node)
        }
    }
    pre(0, -1)
    return ans
}
```

`O(n)` time. The reusable idea: **pass 1 answers the rooted question; pass 2 converts a parent's whole-tree answer into each child's whole-tree answer with an `O(1)` adjustment.** That `O(1)` "what changes when the root moves by one edge?" formula is the creative step — the rest is two DFS templates you already know.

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
           pass 1 post-order: subtree sizes + rooted answer
           pass 2 pre-order : ans[child] = f(ans[parent]) with an O(1) edit
           creative step = "what changes when the root moves one edge?"
```

---

## What's next

- **[Digit DP](dynamic-programming-digit.md)** — count numbers in a range with a digit property by building the number digit by digit.
- Back to the [hub](dynamic-programming.md) for the full series map.
