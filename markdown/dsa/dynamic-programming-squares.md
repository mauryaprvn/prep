# Dynamic Programming — DP on Squares

The final note in the series ([hub](dynamic-programming.md) · [grids](dynamic-programming-grids.md) · [partition](dynamic-programming-partition.md)). This is a **grid DP** — two indices `(i, j)`, the same pipeline — but with one specialized invariant that makes a whole class of "largest / count of all-ones squares" problems collapse to a single recurrence.

![One invariant, two readouts](assets/dynamic-programming-squares/squares-map.svg)

The whole family rests on one definition:

> **`dp[i][j]` = the side length of the largest all-ones square whose *bottom-right corner* sits exactly at `(i, j)`.**

Anchoring the square at its **bottom-right corner** is the entire trick. It turns a 2-D "find a square somewhere" search into a local recurrence that reads only the three already-computed neighbours **up**, **left**, and **diagonal-up-left**.

> Go 1.21+ has builtin `min`/`max`. Both problems read a `[][]byte` or `[][]int` grid of 0/1.

---

## The invariant — why three neighbours, why `min`

A cell that is `0` can be the corner of no square, so `dp[i][j] = 0`. The interesting case is a `1`: how large a square can end here?

A square of side `s+1` anchored at `(i, j)` is exactly three overlapping squares of side `s` — one ending at the cell **above**, one ending at the cell to the **left**, one ending at the **diagonal** cell — plus this corner cell itself. All three must be large enough simultaneously, so the **smallest of them is the bottleneck**:

![Why the side is 1 + min of three neighbours](assets/dynamic-programming-squares/min-of-three.svg)

```text
dp[i][j] = 0                                      if matrix[i][j] == 0
dp[i][j] = 1 + min(dp[i-1][j],                    up
                   dp[i][j-1],                    left
                   dp[i-1][j-1])                  diagonal
base: first row and first column = the cell value itself (no room to grow)
```

Why `min` and not `max`? Because the new square has to fit inside *all three* directions at once. If the left neighbour can only support a `1×1` square, then growing past `2×2` would poke through the left edge no matter how tall the up/diagonal squares are. The most constrained direction wins — that is the signature of every "square" recurrence and the one thing that distinguishes it from the additive [grid DPs](dynamic-programming-grids.md).

> Contrast with grids: there a cell **combines** two neighbours (sum, or min-plus-cost). Here it is gated by **three** neighbours through a `min`, because we are bounding a 2-D extent, not accumulating a 1-D path.

---

## Problem 1: Maximal Square

> **Problem.** Given an `m × n` binary matrix, find the largest square containing only `1`s and return its **area**. ([LeetCode 221](https://leetcode.com/problems/maximal-square/).)
> **Example.** `matrix = [["1","0","1","0","0"],["1","0","1","1","1"],["1","1","1","1","1"],["1","0","0","1","0"]]` → `4` — a `2×2` square of `1`s.

The state and recurrence are the invariant above. The answer is not a single `dp` cell — the best square can end anywhere — so we track the **maximum side seen** and square it at the end.

### Step 1 — Recursion

`f(i, j)` = side of the largest all-ones square ending at `(i, j)`. The corner cell drives everything; cells off the grid contribute `0`.

```go
func maximalSquareRec(matrix [][]byte) int {
    m, n := len(matrix), len(matrix[0])
    var f func(i, j int) int
    f = func(i, j int) int {
        if i < 0 || j < 0 {
            return 0 // off the grid: no square
        }
        if matrix[i][j] == '0' {
            return 0 // a zero anchors no square
        }
        return 1 + min(f(i-1, j), min(f(i, j-1), f(i-1, j-1)))
    }
    best := 0
    for i := 0; i < m; i++ {
        for j := 0; j < n; j++ {
            best = max(best, f(i, j))
        }
    }
    return best * best // area
}
```

Exponential: each `f(i, j)` fans out into three calls that overlap heavily (the diagonal neighbour of one cell is the up-neighbour of another).

### Step 2 — Memoization

Cache on the pair `(i, j)`. `O(m·n)` states, `O(1)` work each → `O(m·n)`.

```go
func maximalSquareMemo(matrix [][]byte) int {
    m, n := len(matrix), len(matrix[0])
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
        for j := range dp[i] {
            dp[i][j] = -1
        }
    }
    var f func(i, j int) int
    f = func(i, j int) int {
        if i < 0 || j < 0 {
            return 0
        }
        if matrix[i][j] == '0' {
            return 0
        }
        if dp[i][j] != -1 {
            return dp[i][j]
        }
        dp[i][j] = 1 + min(f(i-1, j), min(f(i, j-1), f(i-1, j-1)))
        return dp[i][j]
    }
    best := 0
    for i := 0; i < m; i++ {
        for j := 0; j < n; j++ {
            best = max(best, f(i, j))
        }
    }
    return best * best
}
```

### Step 3 — Tabulation (translate the memo)

`dp[i][j]` reads `dp[i-1][j]`, `dp[i][j-1]`, `dp[i-1][j-1]` — all **above or to the left**, so a plain row-major scan has every dependency ready. The index inversion is the usual one: recursion expands corners *down* to the edges, tabulation fills *up* from the top row and left column. The first row and column are their own base case (a square there can only be `1×1`).

![Square-DP index inversion: both i and j flip, base is the top row and left column](assets/dynamic-programming-squares/squares-index-inversion.svg)

![Same dp table, two readouts](assets/dynamic-programming-squares/count-vs-max.svg)

```go
func maximalSquare(matrix [][]byte) int {
    m, n := len(matrix), len(matrix[0])
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    best := 0
    for i := 0; i < m; i++ {
        for j := 0; j < n; j++ {
            if matrix[i][j] == '0' {
                continue // dp stays 0
            }
            if i == 0 || j == 0 {
                dp[i][j] = 1 // edge: only a 1x1 fits
            } else {
                dp[i][j] = 1 + min(dp[i-1][j], min(dp[i][j-1], dp[i-1][j-1]))
            }
            best = max(best, dp[i][j])
        }
    }
    return best * best
}
```

`O(m·n)` time, `O(m·n)` space.

### Step 4 — Space optimization

Every cell reads only the **previous row** and **the current row to the left**. The catch versus an ordinary grid: we also need `dp[i-1][j-1]`, the *old* value of the cell we are about to overwrite. Keep it in a single `prev` scalar before clobbering, and one row suffices.

```go
func maximalSquare1Row(matrix [][]byte) int {
    n := len(matrix[0])
    dp := make([]int, n) // previous row, updated in place to become current
    best := 0
    for i := range matrix {
        prevDiag := 0 // dp[i-1][j-1] for the current j
        for j := 0; j < n; j++ {
            up := dp[j]      // dp[i-1][j] (still last row's value)
            cur := 0
            if matrix[i][j] == '1' {
                if i == 0 || j == 0 {
                    cur = 1
                } else {
                    cur = 1 + min(up, min(dp[j-1], prevDiag))
                }
                best = max(best, cur)
            }
            prevDiag = up // becomes dp[i-1][j-1] for the next j
            dp[j] = cur
        }
    }
    return best * best
}
```

`O(m·n)` time, `O(n)` space. The `prevDiag` rescue is the only new idea over the [grid space trick](dynamic-programming-grids.md) — the diagonal dependency forces you to stash the up-value before it is overwritten.

---

## Problem 2: Count Square Submatrices with All Ones

> **Problem.** Given an `m × n` binary matrix, count **how many** square submatrices have all `1`s — of every size. ([LeetCode 1277](https://leetcode.com/problems/count-square-submatrices-with-all-ones/).)
> **Example.** `matrix = [[0,1,1,1],[1,1,1,1],[0,1,1,1]]` → `15` — ten `1×1`, four `2×2`, one `3×3`.

This is the **contribution-counting** twin of Maximal Square: same `dp` table, different readout. The single observation that makes it free:

> If `dp[i][j] = k`, then there is exactly one all-ones square of each side `1, 2, …, k` ending at `(i, j)` — so this corner contributes **`k`** squares.

Why? A square of side `k` ending here contains, nested in its bottom-right corner, a square of every smaller side also ending here. They are distinct (different sizes), and no square larger than `k` ends here by definition. So the count of squares with corner `(i, j)` *is* `dp[i][j]`. Total answer = **sum of the whole table**, not the max.

![One table, two readouts — sum versus max](assets/dynamic-programming-squares/count-vs-max.svg)

```go
func countSquares(matrix [][]int) int {
    m, n := len(matrix), len(matrix[0])
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    total := 0
    for i := 0; i < m; i++ {
        for j := 0; j < n; j++ {
            if matrix[i][j] == 0 {
                continue
            }
            if i == 0 || j == 0 {
                dp[i][j] = 1
            } else {
                dp[i][j] = 1 + min(dp[i-1][j], min(dp[i][j-1], dp[i-1][j-1]))
            }
            total += dp[i][j] // each cell contributes its own count
        }
    }
    return total
}
```

The only two edits versus Maximal Square: `best = max(...)` becomes `total += ...`, and the final return drops the squaring. The same `O(n)` one-row compression applies verbatim — swap the accumulator.

Worked example (the diagram's grid):

```text
matrix          dp (square side)        readouts
1 0 1 0 0       1 0 1 0 0               Maximal Square: max cell = 2 -> area 2*2 = 4
1 0 1 1 1       1 0 1 1 1               Count Squares : sum = 2+4+7+2 = 15
1 1 1 1 1       1 1 1 2 2
1 0 0 1 0       1 0 0 1 0
```

This max-vs-sum pairing is the same axis you saw in counting grids (number of paths) versus optimizing grids (min path sum): **one table answers an optimization question through its extremum and a counting question through its total.**

---

## Recall card — DP on squares

```text
INVARIANT  dp[i][j] = side of the largest all-ones square whose
           BOTTOM-RIGHT CORNER is (i,j)

RECUR      matrix[i][j]==0 -> 0
           else 1 + min(dp[i-1][j], dp[i][j-1], dp[i-1][j-1])
           min, because the new square must fit in ALL three directions
           base: first row / first column = cell value (only 1x1 fits)

FILL       row-major; every dep is up or left -> O(m*n)
SPACE      one row + a prevDiag scalar (stash up-value before overwrite) -> O(n)

READOUT
  Maximal Square (221)   answer = max(dp) ** 2          (optimization)
  Count Squares  (1277)  answer = sum(dp)               (contribution counting)
                         a cell of value k holds one square of each side 1..k

LESSON     anchor 2-D shapes at a corner -> a local 3-neighbour recurrence;
           swap max<->sum to flip "largest" into "how many".
```

---

## The core series, complete

That closes the **core** dynamic-programming series. The arc, in one line each:

- **[Hub](dynamic-programming.md)** — the `recursion → memo → tabulation → space` pipeline and the index-inversion translation.
- **[1-D](dynamic-programming-1d.md) · [Grids](dynamic-programming-grids.md)** — grow the state from one index to two.
- **[Subsequences](dynamic-programming-subsequences.md) · [Strings](dynamic-programming-strings.md) · [String state shapes](dynamic-programming-string-state-shape.md)** — pick/skip and two-pointer states.
- **[Stocks](dynamic-programming-stocks.md) · [LIS](dynamic-programming-lis.md)** — state machines and order constraints.
- **[Partition / MCM](dynamic-programming-partition.md)** — split a range at `k`.
- **DP on squares** (this note) — anchor a 2-D shape at its corner.

Every note re-skinned the same four-step diagram; only *the state* changed shape. Once "what is the state, and what are the choices?" is reflexive, the pipeline writes the rest.

## Going further — advanced state shapes

Three more notes push the *shape of the state* past a plain index, while keeping the identical pipeline:

- **[Bitmask DP](dynamic-programming-bitmask.md)** — the state is a **subset**, encoded as the bits of an integer (Assignment, Travelling Salesman).
- **[Tree DP](dynamic-programming-tree.md)** — the state lives on the **nodes of a tree**; a post-order DFS *is* the tabulation (House Robber III, rerooting).
- **[Digit DP](dynamic-programming-digit.md)** — the state is a **half-built number**, filled digit by digit (counting numbers in a range with a digit property).
