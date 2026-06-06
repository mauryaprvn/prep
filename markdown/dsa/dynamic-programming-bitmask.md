# Dynamic Programming — Bitmask DP

Continues the series ([hub](dynamic-programming.md) · [subsequences](dynamic-programming-subsequences.md) · [partition](dynamic-programming-partition.md)). Bitmask DP is the move you reach for when the state is **"which subset have I already used?"** and `n` is small (roughly `n ≤ 20`). Instead of an index, the state is an **integer whose bits encode a set** — bit `j` set means "element `j` is chosen." Everything else in the pipeline is unchanged: you still write the honest recursion, cache it, and translate the cache into a loop.

![The bitmask DP family](assets/dynamic-programming-bitmask/bitmask-map.svg)

The reason this works at all is that a subset of `n` items is exactly an `n`-bit number, so there are only `2ⁿ` of them — a perfectly good index into a `dp` array:

![A subset is an integer; popcount tells you how far along you are](assets/dynamic-programming-bitmask/subset-as-bits.svg)

Three bit tricks carry every problem in this note:

```text
1 << j            the set {j}
mask & (1 << j)   is j in the set?            (nonzero = yes)
mask | (1 << j)   add j to the set
mask ^ (1 << j)   remove j (when known present)
bits.OnesCount(mask)   how many elements are chosen   (popcount)
```

> Go 1.21+ has builtin `min`/`max`; bit population count is `bits.OnesCount` from `math/bits`. `const INF = 1 << 60`. The whole technique is only practical because `2ⁿ` stays small — at `n = 20` that is ~1M states, at `n = 25` it is already 33M.

---

## Problem 1: Assignment (the popcount-is-position trick)

> **Problem.** `n` workers and `n` tasks; `cost[i][j]` is what worker `i` charges for task `j`. Assign each worker exactly one task (a perfect matching) to **minimize total cost**. (This is the engine behind [Beautiful Arrangement — LeetCode 526](https://leetcode.com/problems/beautiful-arrangement/), which *counts* valid matchings instead of minimizing cost.)

The naive recursion tries every permutation — `n!`. But notice: if you always assign workers **in order** (worker 0 first, then 1, …), then by the time the chosen-task set is `mask`, you have placed exactly `popcount(mask)` workers. So **the set of used tasks alone tells you which worker is up next** — you don't need to store the worker separately. That collapses `n!` permutations into `2ⁿ` subsets.

1. **State.** `f(mask)` = min cost to assign workers `0 … popcount(mask)-1` onto exactly the task-set `mask`.
2. **Choice.** Worker `i = popcount(mask)-1` (the last one placed) took some task `j ∈ mask`.
3. **Combine.** `f(mask ^ (1<<j)) + cost[i][j]`, take the **min** over `j`.

```text
i = popcount(mask) - 1
f(mask) = min over j in mask of  f(mask without j) + cost[i][j]
base: f(0) = 0   (no workers, no cost)
answer: f(full)  where full = (1<<n) - 1
```

### Step 1 — Recursion

```go
func minAssignmentCost(cost [][]int) int {
    n := len(cost)
    full := (1 << n) - 1
    var f func(mask int) int
    f = func(mask int) int {
        if mask == 0 {
            return 0 // no tasks assigned yet
        }
        i := bits.OnesCount(uint(mask)) - 1 // the worker we are placing now
        best := INF
        for j := 0; j < n; j++ {
            if mask&(1<<j) != 0 { // task j is in this set
                best = min(best, f(mask^(1<<j))+cost[i][j])
            }
        }
        return best
    }
    return f(full)
}
```

Exponential with heavy overlap: the same `mask` is reached by many different assignment orders of the *same* set of workers.

### Step 2 — Memoization

Cache on `mask`. `2ⁿ` states, `O(n)` work each → `O(2ⁿ · n)`.

```go
func minAssignmentCost(cost [][]int) int {
    n := len(cost)
    full := (1 << n) - 1
    dp := make([]int, 1<<n)
    for i := range dp {
        dp[i] = -1
    }
    var f func(mask int) int
    f = func(mask int) int {
        if mask == 0 {
            return 0
        }
        if dp[mask] != -1 {
            return dp[mask]
        }
        i := bits.OnesCount(uint(mask)) - 1
        best := INF
        for j := 0; j < n; j++ {
            if mask&(1<<j) != 0 {
                best = min(best, f(mask^(1<<j))+cost[i][j])
            }
        }
        dp[mask] = best
        return best
    }
    return f(full)
}
```

### Step 3 — Tabulation (translate the memo — iterate masks upward)

Here is the bitmask version of the **index inversion**. `f(mask)` only ever reads `f(mask ^ (1<<j))` — a mask with **one fewer bit**, which as an integer is **strictly smaller** than `mask`. So if you fill the table in plain **increasing integer order**, every dependency is already done. The "clock" — the quantity that must increase so dependencies are ready — is simply **the integer value of the mask** (equivalently, its popcount):

![Bitmask index inversion: recursion peels a bit off, tabulation fills masks 0 → 2ⁿ−1](assets/dynamic-programming-bitmask/bitmask-index-inversion.svg)

```go
func minAssignmentCost(cost [][]int) int {
    n := len(cost)
    full := (1 << n) - 1
    dp := make([]int, 1<<n)
    for m := 1; m <= full; m++ {
        dp[m] = INF
        i := bits.OnesCount(uint(m)) - 1 // worker placed at this mask
        for j := 0; j < n; j++ {
            if m&(1<<j) != 0 { // removing a set bit -> a SMALLER mask, already filled
                dp[m] = min(dp[m], dp[m^(1<<j)]+cost[i][j])
            }
        }
    }
    return dp[full]
}
```

`O(2ⁿ · n)` time, `O(2ⁿ)` space. There is no "space optimization" step like the sliding window of linear DP — `f(mask)` can read *any* smaller mask, not a fixed window, so the whole table has to stay live. The `dp` array **is** already the compact form.

> **The counting twin.** Beautiful Arrangement (526) is the identical skeleton with two edits: `min` becomes a **sum** (it counts matchings, not cost), and the inner test `cost[i][j]` becomes a *validity* predicate (`i % j == 0 || j % i == 0`, 1-indexed). Same `dp[mask]`, same popcount-is-position trick — optimization flips to counting exactly as it did in the [grids note](dynamic-programming-grids.md).

---

## Problem 2: Travelling Salesman (subset **plus** an endpoint)

> **Problem.** `n` cities, full distance matrix `dist`. Start at city `0`, visit every city exactly once, return to `0`, minimizing total distance. (The same `dp[mask][i]` shape solves [Shortest Path Visiting All Nodes — LeetCode 847](https://leetcode.com/problems/shortest-path-visiting-all-nodes/) and [Find the Shortest Superstring — LeetCode 943](https://leetcode.com/problems/find-the-shortest-superstring/).)

Assignment got away with one dimension because *order didn't matter* — only the set did. TSP is different: the cost of the next hop depends on **where you currently stand**, so the state must remember both the visited set **and** the current city.

1. **State.** `f(mask, i)` = min distance of a path that starts at `0`, visits exactly the set `mask` (which contains `0` and `i`), and ends standing at city `i`.
2. **Choice.** Which unvisited city `j` to hop to next.
3. **Combine.** `f(mask | (1<<j), j) = min(…, f(mask, i) + dist[i][j])`.

```text
f(mask, i) = min over previous city p in mask of  f(mask without i, p) + dist[p][i]
base: f({0}, 0) = 0
answer: min over i of  f(full, i) + dist[i][0]   (close the loop back to 0)
```

The tabulation pushes *forward* (extend the current path) instead of pulling, which reads naturally — fill masks in increasing order, and for each, relax every outgoing edge:

```go
func tsp(dist [][]int) int {
    n := len(dist)
    full := (1 << n) - 1
    dp := make([][]int, 1<<n)
    for m := range dp {
        dp[m] = make([]int, n)
        for i := range dp[m] {
            dp[m][i] = INF
        }
    }
    dp[1][0] = 0 // start: only city 0 visited, standing at 0
    for m := 1; m <= full; m++ {
        if m&1 == 0 {
            continue // every path includes the start city 0
        }
        for i := 0; i < n; i++ {
            if m&(1<<i) == 0 || dp[m][i] == INF {
                continue
            }
            for j := 0; j < n; j++ {
                if m&(1<<j) != 0 {
                    continue // j already visited
                }
                nm := m | (1 << j) // nm > m, filled later — push forward
                dp[nm][j] = min(dp[nm][j], dp[m][i]+dist[i][j])
            }
        }
    }
    best := INF
    for i := 1; i < n; i++ {
        if dp[full][i] != INF {
            best = min(best, dp[full][i]+dist[i][0]) // return to 0
        }
    }
    return best
}
```

`O(2ⁿ · n²)` time, `O(2ⁿ · n)` space — the canonical Held–Karp bound. The extra `i` dimension is the whole difference from Problem 1: **a subset DP needs an endpoint exactly when the transition cost depends on *where you are*, not just *what you've used*.**

---

## Problem 3: Submask enumeration (partition a set into groups)

The last move in the bitmask toolkit is iterating over **every subset of a mask** — needed when a single transition consumes a whole *group* at once (partition the set into valid teams, sessions, or subsets).

> **Problem.** [Partition to K Equal Sum Subsets — LeetCode 698](https://leetcode.com/problems/partition-to-k-equal-sum-subsets/), [Minimum Number of Work Sessions — LeetCode 1986](https://leetcode.com/problems/minimum-number-of-work-sessions/): split the items into groups, each group satisfying a constraint, optimizing the number of groups (or feasibility).

The idiom that makes this efficient is the classic **submask loop** — it visits each subset `sub` of `mask` exactly once, in `O(3ⁿ)` total across all masks (not `O(4ⁿ)`):

```go
for sub := mask; sub > 0; sub = (sub - 1) & mask {
    rest := mask ^ sub // the complement within mask
    // ... use sub as one group, recurse/relax on rest ...
}
```

A representative shape — minimum number of groups, where `ok(sub)` says a group is legal (fits in one work session, sums to the target, …):

```go
func minGroups(n int, ok func(mask int) bool) int {
    full := (1 << n) - 1
    dp := make([]int, 1<<n)
    for m := 1; m <= full; m++ {
        dp[m] = INF
        for sub := m; sub > 0; sub = (sub - 1) & m {
            if ok(sub) { // carve off one legal group `sub`
                dp[m] = min(dp[m], dp[m^sub]+1)
            }
        }
    }
    return dp[full]
}
```

`(sub - 1) & mask` is the trick: subtracting 1 borrows through the lowest set bit, and `& mask` snaps the result back onto `mask`'s bits — walking the subsets downward to `0`. Same index inversion as before (`m ^ sub < m`, so dependencies are filled), just consuming a group per step instead of a single element.

---

## Recall card — bitmask DP

```text
WHEN       state = "which subset is used?", n small (n <= ~20, 2^n states)

ENCODE     subset  <->  integer ; bit j = element j chosen
           1<<j set{j} | mask&(1<<j) test | mask|(1<<j) add | mask^(1<<j) drop
           bits.OnesCount(mask) = how many chosen = how far along

ASSIGN     f(mask) = min/sum over j in mask of f(mask^1<<j) + cost[popcount-1][j]
           popcount(mask) IS the next worker -> drop the n! to 2^n
           min -> cost (assignment) ; sum + predicate -> count (Beautiful Arr.)

TSP        f(mask,i): visited set + current city ; needs the endpoint i
           because the hop cost depends on WHERE you stand   O(2^n * n^2)
           answer = min_i f(full,i) + dist[i][0]

GROUPS     submask loop  for sub=m; sub>0; sub=(sub-1)&m  -> O(3^n)
           dp[m] = min over legal group sub of dp[m^sub] + 1

FILL       iterate masks 0 -> 2^n-1 ; mask^(1<<j) and m^sub are SMALLER ints
           -> the "clock" is the integer value of the mask (no fixed window,
              so the whole table stays live — no sliding-window space opt)
```

---

## What's next

- **[Tree DP](dynamic-programming-tree.md)** — the state lives on the nodes of a tree; a post-order DFS *is* the tabulation, and "rerooting" computes an answer for every node.
- **[Digit DP](dynamic-programming-digit.md)** — count numbers in a range with a digit property by building the number most-significant digit first.
