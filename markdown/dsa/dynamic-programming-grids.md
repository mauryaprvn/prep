# Dynamic Programming — Grids / 2-D DP

Continues the series from [`dynamic-programming.md`](dynamic-programming.md) (the pipeline) and [`dynamic-programming-1d.md`](dynamic-programming-1d.md) (1-D problems). The pipeline is unchanged — `recursion → memoization → tabulation → space optimization` — but the **state now has two indices** `(i, j)`, so the recursion tree becomes a grid of cells and the index inversion flips **both** loops.

The one move that defines this whole family:

![A cell collects from above and from the left](assets/dynamic-programming-grids/grid-2d-recurrence.svg)

A cell `(i, j)` is reached only from the cell **above** `(i-1, j)` and the cell to the **left** `(i, j-1)`. Counting problems **sum** those two; optimization problems take **min/max** and add the cell's own cost. Everything else is bookkeeping.

| Problem | One dimension changed | New idea |
| --- | --- | --- |
| Unique Paths | 1-D → **2 indices** | 2-D table, 2-D index inversion, collapse to one row |
| Unique Paths II | add **obstacles** | blocked cells contribute 0 |
| Minimum Path Sum | count → **min** + cost | optimization on a weighted grid |
| Triangle | rectangle → **variable width**, fixed apex | base = last row, build **upward**, 2 directions |
| Minimum Falling Path Sum | fixed start → **free start/end** | 3 directions, scan a whole row for the answer |

> Go 1.21+ has builtin `min`/`max`; `const INF = 1 << 30` is used for "impossible".

---

## Problem 1: Unique Paths

> **Problem.** A robot at the top-left of an `m × n` grid wants to reach the bottom-right, moving only **right or down**. How many distinct paths are there? ([LeetCode 62](https://leetcode.com/problems/unique-paths/).)
> **Example.** `m = 3`, `n = 7` → `28`.

1. **State.** `f(i, j)` = number of paths from `(0,0)` to `(i, j)`.
2. **Choices.** The last step into `(i, j)` was a move down (from `(i-1, j)`) or a move right (from `(i, j-1)`).
3. **Combine.** Counting → **sum**.

```text
f(i, j) = f(i-1, j) + f(i, j-1)
f(0, 0) = 1            (one way to stand on the start)
f(i, j) = 0  if i < 0 or j < 0   (off the grid)
```

### Step 1 — Recursion

```go
func uniquePaths(m, n int) int {
    var f func(i, j int) int
    f = func(i, j int) int {
        if i == 0 && j == 0 {
            return 1
        }
        if i < 0 || j < 0 {
            return 0 // walked off the grid
        }
        return f(i-1, j) + f(i, j-1)
    }
    return f(m-1, n-1)
}
```

Exponential, and the overlap is even worse than 1-D: most cells are reachable many ways, so `f(i, j)` is recomputed for nearly every cell on every path.

### Step 2 — Memoization

Cache on the **pair** `(i, j)` — a 2-D table.

```go
func uniquePaths(m, n int) int {
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
        for j := range dp[i] {
            dp[i][j] = -1
        }
    }
    var f func(i, j int) int
    f = func(i, j int) int {
        if i == 0 && j == 0 {
            return 1
        }
        if i < 0 || j < 0 {
            return 0
        }
        if dp[i][j] != -1 {
            return dp[i][j]
        }
        dp[i][j] = f(i-1, j) + f(i, j-1)
        return dp[i][j]
    }
    return f(m-1, n-1)
}
```

`O(m·n)` time, `O(m·n)` table + `O(m+n)` stack.

### Step 3 — Tabulation (translate the memo)

Same theme: **translate the memoised recursion into a table** by flipping the index — except a 2-D state has two indices to flip. Recursion dived from `(m-1, n-1)` toward `(0,0)`; tabulation fills from `(0,0)` outward, so **both** `i` and `j` run upward.

![Both i and j flip direction](assets/dynamic-programming-grids/grid-index-inversion.svg)

```go
func uniquePaths(m, n int) int {
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    for i := 0; i < m; i++ {        // i: 0 -> m-1  (was m-1 -> 0)
        for j := 0; j < n; j++ {    // j: 0 -> n-1  (was n-1 -> 0)
            if i == 0 && j == 0 {
                dp[i][j] = 1
                continue
            }
            up, left := 0, 0
            if i > 0 {
                up = dp[i-1][j]
            }
            if j > 0 {
                left = dp[i][j-1]
            }
            dp[i][j] = up + left
        }
    }
    return dp[m-1][n-1]
}
```

Filled out, the grid is Pascal's triangle on its side — every interior cell is `above + left`:

![Unique Paths grid filled with counts](assets/dynamic-programming-grids/unique-paths-fill.svg)

### Step 4 — Space optimization (collapse to one row)

`dp[i][j]` reads only **row `i-1`** (the cell above) and the current row's left neighbour. So the entire `m × n` table collapses to a **single array of length `n`**, overwritten left to right.

![Collapse the table to one rolling row](assets/dynamic-programming-grids/grid-space-1row.svg)

```go
func uniquePaths(m, n int) int {
    dp := make([]int, n)
    for j := range dp {
        dp[j] = 1 // top row is all ones
    }
    for i := 1; i < m; i++ {
        for j := 1; j < n; j++ {
            dp[j] += dp[j-1] // old dp[j] = cell above; new dp[j-1] = cell to the left
        }
    }
    return dp[n-1]
}
```

`O(m·n)` time, `O(n)` space. The line `dp[j] += dp[j-1]` is the whole algorithm: because we overwrite in place left-to-right, `dp[j]` still holds the value from the row above at the moment we read it, and `dp[j-1]` already holds the freshly computed cell to the left. **This single-row collapse is the 2-D analogue of the two-variable trick from the hub note**, and it is the move interviewers look for.

---

## Problem 2: Unique Paths II (obstacles)

> **Problem.** Same grid, but some cells contain an obstacle (`grid[i][j] == 1`) that cannot be entered. ([LeetCode 63](https://leetcode.com/problems/unique-paths-ii/).)
> **Example.** `grid = [[0,0,0],[0,1,0],[0,0,0]]` → `2` — the single obstacle blocks the center.

**One new line.** A blocked cell has **zero** paths through it; everything else is identical.

```go
func uniquePathsWithObstacles(grid [][]int) int {
    m, n := len(grid), len(grid[0])
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    for i := 0; i < m; i++ {
        for j := 0; j < n; j++ {
            if grid[i][j] == 1 {
                dp[i][j] = 0 // obstacle: no path passes through
                continue
            }
            if i == 0 && j == 0 {
                dp[i][j] = 1
                continue
            }
            up, left := 0, 0
            if i > 0 {
                up = dp[i-1][j]
            }
            if j > 0 {
                left = dp[i][j-1]
            }
            dp[i][j] = up + left
        }
    }
    return dp[m-1][n-1]
}
```

> Watch the start cell: if `grid[0][0] == 1`, the answer is `0`. The obstacle check sits **before** the base case so it can override it.

---

## Problem 3: Minimum Path Sum

> **Problem.** Each cell has a non-negative cost. Moving only right/down, minimize the sum of costs from top-left to bottom-right. ([LeetCode 64](https://leetcode.com/problems/minimum-path-sum/).)
> **Example.** `grid = [[1,3,1],[1,5,1],[4,2,1]]` → `7` — the path `1 → 3 → 1 → 1 → 1`.

**The change:** counting **sum** becomes optimization **min**, and each cell adds its own cost.

```text
f(i, j) = grid[i][j] + min( f(i-1, j),  f(i, j-1) )
f(0, 0) = grid[0][0]
```

```go
func minPathSum(grid [][]int) int {
    m, n := len(grid), len(grid[0])
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    for i := 0; i < m; i++ {
        for j := 0; j < n; j++ {
            if i == 0 && j == 0 {
                dp[i][j] = grid[i][j]
                continue
            }
            up, left := INF, INF // INF so a missing edge never wins the min
            if i > 0 {
                up = dp[i-1][j]
            }
            if j > 0 {
                left = dp[i][j-1]
            }
            dp[i][j] = grid[i][j] + min(up, left)
        }
    }
    return dp[m-1][n-1]
}
```

Same skeleton as Unique Paths, two edits: `+` → `min`, and add `grid[i][j]`. The one-row space optimization carries over unchanged (keep a single `dp[j]`, using `min(dp[j], dp[j-1])`). Note the **direction of the sentinel flips with the objective**: for `min` the missing edge is `INF`, for a `max` problem it would be `-INF` or `0`.

---

## Problem 4: Triangle

> **Problem.** Given a triangle of numbers, start at the apex and move to an **adjacent** number on the row below (`(i+1, j)` or `(i+1, j+1)`). Minimize the path sum to the bottom row. ([LeetCode 120](https://leetcode.com/problems/triangle/).)
> **Example.** `triangle = [[2],[3,4],[6,5,7],[4,1,8,3]]` → `11` — the path `2 → 3 → 5 → 1`.

Two things change. The grid has **variable width** (row `i` has `i+1` cells), and the **start is fixed** at the apex while the end is anywhere on the last row. That flips the natural build direction: the base case is the **last row**, and we build **upward** to `(0,0)`.

![Triangle has two downward choices](assets/dynamic-programming-grids/grid-directions.svg)

```text
f(i, j) = triangle[i][j] + min( f(i+1, j),  f(i+1, j+1) )
base:  f(n-1, j) = triangle[n-1][j]
answer: f(0, 0)
```

```go
func minimumTotal(triangle [][]int) int {
    n := len(triangle)
    dp := make([]int, n) // dp[j] = best sum from (i, j) down to the bottom
    for j := 0; j < n; j++ {
        dp[j] = triangle[n-1][j] // base: the last row itself
    }
    for i := n - 2; i >= 0; i-- { // build UPWARD toward the apex
        for j := 0; j <= i; j++ { // variable width: only j <= i exist on row i
            dp[j] = triangle[i][j] + min(dp[j], dp[j+1])
        }
    }
    return dp[0] // fixed start = apex
}
```

This is already space-optimized to one row. `dp[j]` (old) is `(i+1, j)` directly below; `dp[j+1]` is `(i+1, j+1)` below-right. Because the start is fixed at the apex, the answer is `dp[0]` — not a scan of the last row. **Recognising "fixed endpoint → build from the other end" is the reusable lesson.**

---

## Problem 5: Minimum Falling Path Sum

> **Problem.** In an `n × n` matrix, a falling path starts at **any** cell in the top row and chooses the cell directly below or **diagonally** below-left/right each step. Minimize the path sum to the bottom row. ([LeetCode 931](https://leetcode.com/problems/minimum-falling-path-sum/).)
> **Example.** `matrix = [[2,1,3],[6,5,4],[7,8,9]]` → `13` — the path `1 → 5 → 7`.

Now both endpoints are **free** (any column in the top row may start, any column in the bottom row may end), and there are **three** downward choices.

```text
f(i, j) = matrix[i][j] + min( f(i-1, j-1),  f(i-1, j),  f(i-1, j+1) )
base:   f(0, j) = matrix[0][j]       (any top cell may start)
answer: min over j of f(n-1, j)      (any bottom cell may end)
```

```go
func minFallingPathSum(matrix [][]int) int {
    n := len(matrix)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    for j := 0; j < n; j++ {
        dp[0][j] = matrix[0][j] // whole top row is a base case
    }
    for i := 1; i < n; i++ {
        for j := 0; j < n; j++ {
            best := dp[i-1][j] // straight up
            if j > 0 {
                best = min(best, dp[i-1][j-1]) // up-left
            }
            if j < n-1 {
                best = min(best, dp[i-1][j+1]) // up-right
            }
            dp[i][j] = matrix[i][j] + best
        }
    }
    ans := INF
    for j := 0; j < n; j++ {
        ans = min(ans, dp[n-1][j]) // free end: scan the last row
    }
    return ans
}
```

The number of directions only changes how many terms enter the `min`. The genuinely new idea is **free endpoints**: a free *start* means the whole first row is seeded as a base case; a free *end* means you **scan the final row** for the best answer instead of reading one fixed cell.

---

## Recall card — grid DP

```text
CORE MOVE   f(i,j) from (i-1,j) [above] and (i,j-1) [left]
            count -> sum    |   optimize -> grid[i][j] + min/max

INDEX FLIP  recursion (m-1,n-1) -> (0,0)   becomes   tabulation (0,0) -> (m-1,n-1)
            BOTH loops run upward

SPACE OPT   row i needs only row i-1  ->  keep ONE row, dp[j] updated left->right
            (old dp[j] = above, new dp[j-1] = left)   :  O(m·n) -> O(n)

VARIANTS    obstacles      -> blocked cell contributes 0 (check before base)
            min path sum   -> + cost, sentinel INF for missing edge
            triangle       -> variable width, base = last row, build UP, answer dp[0]
            falling path   -> 3 directions, free start (seed row 0), free end (scan last row)

ENDPOINTS   fixed start -> build from the other end, read one cell
            free start  -> seed the whole edge ; free end -> scan the edge
```

---

## What's next

Grids fix the *path* through every cell. The next family lets you **choose a subset** of items under a budget — the take/skip move from House Robber, now with a second state index:

- **DP on subsequences** — Subset Sum, Partition Equal Subset Sum, 0/1 Knapsack, Coin Change.
- The state grows to `(index, capacity)`, and the same four-step pipeline applies.
