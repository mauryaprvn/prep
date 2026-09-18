# Decision Archaeology: Dynamic Programming — Grids / 2-D DP

Companion to `dynamic-programming.md` (the four-step pipeline: recursion → memoization → tabulation → space optimization) and `dynamic-programming-grids.md` (Unique Paths, Unique Paths II, Minimum Path Sum, Triangle, Minimum Falling Path Sum). Those notes teach the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-dynamic-programming-1d.md`, and the rest of the series; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual code (transcribed faithfully from the Go recurrences below into Python for fast iteration) and cross-checked by hand — not eyeballed. Full trace tables are given inline so the arithmetic can be re-verified without re-running anything.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which "one dimension changed" from `dynamic-programming-grids.md`'s table it turns on.
2. Play the candidate — write the version that looks like the most natural reading of the recurrence (or a natural over-application of a lesson from an *earlier* problem in this same family), and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — boundaries, sentinels, fill order, and domain assumptions the problem's own constraints happen to guarantee.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Two Indices, Not One: Unique Paths

A robot at `(0,0)` of an `m × n` grid, moving only right or down, wants to reach `(m-1, n-1)`. Count the distinct paths.

**Attempt 1 — collapse `(i, j)` into a single "steps taken" counter `s = i + j`, and count paths per step instead of per cell.** Every path from corner to corner takes exactly `m + n - 2` moves, and the tutorial's very next move after deriving the 2-D table is to collapse it down to one dimension anyway (a rolling row of length `n`). It reads as a natural continuation of the same instinct to go one step further and collapse the *state* itself, not just the storage: track `g(s)` = "total number of (partial) paths that have taken `s` steps so far," on the theory that from any cell at step `s`, there are always two ways to extend a path to step `s + 1`, so `g(s) = 2 · g(s - 1)`.

Counterexample (verified), `m = n = 3`: the real per-cell table is

```text
1 1 1
1 2 3
1 3 6
```

Summing by antidiagonal (`s = i + j`): `g(0)=1`, `g(1)=1+1=2`, `g(2)=1+2+1=4`, `g(3)=3+3=6`, `g(4)=6`. The doubling rule predicts `g(3) = 2·g(2) = 8`; the true value is `6`. **Why it fails:** the doubling only holds while every cell on antidiagonal `s` is a genuine interior cell with two live predecessors. The moment `s` reaches the grid's edge — here, `s = 3` in a 3×3 grid, where the only surviving cells are `(1,2)` and `(2,1)`, each missing one of its two would-be predecessors (`(0,3)` and `(3,0)` don't exist) — the "always 2×" rule silently keeps counting predecessors that were never there. Collapsing `(i, j)` into `s` erases exactly the piece of information (*which* cell, not merely how many steps in) that told you whether both predecessors exist.

**What survives: keep both indices, sum from above and from the left** — the recurrence the tutorial derives:

```go
func uniquePaths(m, n int) int {
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    for i := 0; i < m; i++ {
        for j := 0; j < n; j++ {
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

The one-row space optimization the tutorial performs next (`dp[j] += dp[j-1]`) is a genuinely safe collapse, and it's worth being precise about *why* it's safe where `s = i + j` wasn't: the one-row version still indexes by `j` — the column, one full coordinate — and only ever discards the *storage* for rows above the current one, never the distinction between which column a count belongs to. `s = i + j` discarded a coordinate outright; the one-row trick discards history, not identity.

**A fork worth naming out loud, not a counterexample: the closed-form combinatorial answer.** `C(m+n-2, m-1)` — choose which `m-1` of the `m+n-2` total moves are "down" — is mathematically exact for this exact problem, verified: `C(4,2) = 6` matches the table above. It is not a wrong turn. It is, however, a trap for what's coming next: a candidate who reaches for the formula here and is happy with it has implicitly bet that the grid stays a free choice of moves the whole way, and Beat 2 removes exactly that assumption. Where the DP recurrence generalizes to obstacles with a one-line change (an obstacle cell contributes `0`), the closed form has no built-in way to subtract out "paths that hit a blocked cell" without exactly the inclusion-exclusion machinery that Beat 2's first wrong turn shows failing.

**Patterns surfaced:** P2 (collapsing the 2-D state into a single scalar step-count erases exactly the coordinate that distinguished an interior cell, with two live predecessors, from an edge cell with only one — the same shape as sorting away index/width in Container With Most Water, now on a counting DP's state instead of a sort).

---

## Beat 2 — Blocked Cells: Unique Paths II

Same grid, but some cells are obstacles (`grid[i][j] == 1`) that no path may enter.

**Attempt 1 — keep the closed-form path count from Beat 1, and subtract off the paths that pass through each obstacle.** This is the natural way to patch a formula instead of abandoning it: "paths through no obstacle" = "all paths" minus "paths through obstacle A" minus "paths through obstacle B" minus ..., where "paths through cell `(r,c)`" is itself just two applications of the same formula: `paths(start → (r,c)) × paths((r,c) → end)`.

Counterexample (verified), `m = n = 3`, obstacles at `(0,1)` and `(1,1)`: total unobstructed paths `= C(4,2) = 6`. Paths through `(0,1)`: `paths((0,0)→(0,1)) × paths((0,1)→(2,2)) = 1 × 3 = 3`. Paths through `(1,1)`: `paths((0,0)→(1,1)) × paths((1,1)→(2,2)) = 2 × 2 = 4`. Naive subtraction: `6 - 3 - 4 = -1` — a negative path count, which is not merely wrong, it's structurally impossible. The actual DP answer (traced below) is `1`. **Why it fails:** a path like `(0,0)→(0,1)→(1,1)→(2,1)→(2,2)` passes through *both* named obstacles at once, so it gets counted in the "paths through `(0,1)`" subtraction *and again* in the "paths through `(1,1)`" subtraction — subtracted twice for a single path that only needed to be removed once. Fixing this properly means inclusion-exclusion (`+ paths through both`, `- paths through all three` for a triple overlap, and so on), which grows combinatorially uglier with every additional obstacle; the DP recurrence sidesteps the entire question by construction, since a path is simply never built through a blocked cell in the first place.

**What survives — the DP recurrence, with one added line: a blocked cell contributes zero paths.**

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
                dp[i][j] = 0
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

Trace, obstacles at `(0,1)` and `(1,1)`: row 0 → `[1, 0, 0]` (the obstacle at `(0,1)` blocks itself and everything to its right in that row, since a blocked cell's own count is `0` and every later cell in the row only ever reads left). Row 1 → `[1, 0, 0]` (`(1,0)` reads only `up=1`; `(1,1)` is blocked; `(1,2)` reads `up=0, left=0`). Row 2 → `[1, 1, 1]` (`(2,0)` reads `up=1`; `(2,1)` reads `up=0, left=1`; `(2,2)` reads `up=0, left=1`). Final answer `dp[2][2] = 1`, matching the value the naive subtraction got wrong.

**Remaining implementation details:**

- **Guard order is not a formality — it decides who wins when both conditions can fire on the same cell.** The obstacle check must sit *before* the `(0,0)` base case, not after, because both conditions can be true simultaneously: the start cell can itself be blocked. Verified, `grid = [[1]]`: obstacle-checked-first correctly returns `0` (you can never even step onto the start). Base-case-checked-first — `if i==0 && j==0 { dp[i][j]=1; continue }` written ahead of the obstacle check — returns `1`, silently overriding the obstacle with "you're already standing here" reasoning that ignores the one fact that actually matters at that cell. Neither check is individually wrong; ordering them backwards is the whole bug, and nothing about running the code signals it — `1` is a perfectly plausible-looking path count for a 1×1 grid.
- **A blocked cell's own row and column don't need extra propagation logic.** A candidate worried that an obstacle should "wall off" everything downstream of it in its own row or column might reach for an explicit propagation step; it isn't needed. Because a blocked cell's own `dp` value is `0`, and every cell after it in that row or column only ever reads from `up` or `left`, the zero propagates through the ordinary recurrence on its own — verified in the row-0 trace above, where `dp[0][2]` correctly comes out `0` purely from reading `left = dp[0][1] = 0`, with no obstacle-specific handling at `(0,2)` at all.
- **Relying on a language's zero-initialized array is an accident, not a design choice.** In Go, `dp[i][j]` for a `continue`d obstacle cell is already `0` by virtue of `make([][]int, ...)` zero-initializing — so a version that `continue`s without explicitly writing `dp[i][j] = 0` would happen to produce the same answer here. That's worth stating as exactly what it is: a coincidence of this specific language's default value, not a guarantee. Reusing the same loop body against a table pre-seeded with sentinel values (as a memoized recursion typically is, with `-1` for "not yet computed") would silently misread an obstacle cell as "uncomputed" instead of "zero paths," so the explicit assignment is the version worth keeping regardless of which language happens to make it optional.

**New pattern.**

### P47 — Subtracting each forbidden case independently overcounts when the cases can co-occur

**The instinct:** compute the unconstrained answer with a closed form, then patch it for a forbidden condition (an obstacle, a blocked position, an illegal state) by subtracting off however many outcomes hit that condition — once per forbidden condition named.
**Why it fails:** subtraction assumes the forbidden cases are disjoint. The moment a single outcome can satisfy *more than one* forbidden condition at once, that outcome gets removed once for every condition it satisfies instead of once, overshooting into an impossible (sometimes visibly negative) result. Fixing it requires inclusion-exclusion — adding back every overlap, then subtracting every triple overlap, and so on — which is exactly the bookkeeping a constructive method (a DP that simply never builds the forbidden outcome) never has to do.
**Seen in:** Unique Paths II — subtracting "paths through obstacle A" and "paths through obstacle B" independently, when obstacles `(0,1)` and `(1,1)` sit on the same possible path (`(0,0)→(0,1)→(1,1)→...`): `6 total - 3 - 4 = -1` instead of the true `1`.
**The tell:** before subtracting a forbidden case from a closed-form total, ask "can two of the forbidden cases I'm about to subtract both apply to the same outcome at once?" If yes, either add back every overlap explicitly (inclusion-exclusion) or reach for a constructive method that never produces the forbidden outcome in the first place, rather than trusting that named cases are automatically disjoint.

### P48 — When two conditions can both be true for the same state, check order decides which one silently wins

**The instinct:** write two independent-looking guards — a base case and a special-value check, say — in whichever order feels natural to state them, on the assumption that at most one of them will ever actually apply to any given input.
**Why it fails:** nothing about writing two conditions as separate `if` branches guarantees they're mutually exclusive. When both can be true for the same state, the first one checked overrides the second unconditionally, and the output is neither a crash nor an obviously malformed shape — it's a plausible-looking answer that's simply wrong on exactly the overlap, with nothing to flag which branch quietly lost.
**Seen in:** Unique Paths II — checking `i==0 && j==0` (base case) before `grid[i][j]==1` (obstacle) on `grid=[[1]]`: the base case wins, reporting `1` path when the start being blocked means the true answer is `0`.
**The tell:** before ordering two guards on the same state, ask "can both of these conditions ever be true for the same input at once?" If yes, name which one is supposed to take precedence from the problem's own rules, and put that check first — don't let the order you happened to type them in make that decision for you.

---

## Beat 3 — Counting Becomes Optimizing: Minimum Path Sum

Each cell has a non-negative cost; moving only right or down, minimize the total cost from `(0,0)` to `(m-1, n-1)`.

**Attempt 1 — walk a single path forward, at each step choosing whichever neighbor cell's own value is smaller.** "Minimize the sum" reads like it licenses a locally greedy walk: standing at `(i,j)`, compare `grid[i][j+1]` against `grid[i+1][j]` and step toward whichever is cheaper, right now.

Counterexample (verified), the tutorial's own grid `[[1,3,1],[1,5,1],[4,2,1]]` (true minimum `7`, via `1 → 3 → 1 → 1 → 1`): from `(0,0)=1`, compare `right=3` vs `down=1` — down is cheaper, step to `(1,0)=1` (running total `2`). From `(1,0)`, compare `right=5` vs `down=4` — down is cheaper, step to `(2,0)=4` (total `6`). Now stuck on the last row: step right to `(2,1)=2` (total `8`), then right to `(2,2)=1` (total `9`). The greedy walk finishes at `9`; the true minimum is `7`. **Why it fails:** comparing the two candidate cells' *own* values is exactly the same intrinsic-property mistake as sorting intervals by start time — it asks "which single step costs less right now" and never asks "which step leaves the cheaper total path from here to the end." The locally pricier move (right, to `3`) is the one that actually opens onto the globally cheapest continuation (`1, 1, 1`); the locally cheaper move (down, to `1`) strands the walk on a row whose remaining cells (`4, 2, 1`) are worse than the row it declined to take.

**What survives: don't walk a single path — accumulate the best total into every cell, then read the answer off the last one.** Counting's `+` becomes optimization's `min`, and each cell adds its own cost:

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
            up, left := INF, INF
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

**Attempt 2 — once the recurrence is right, carry Beat 1's sentinel convention over: default a missing edge to `0`, the way Unique Paths defaults a missing predecessor to `0` before summing.** Beat 1's `up, left := 0, 0` is correct there because summing in a `0` contributes nothing extra to a count. It reads as the same "nothing here yet" idea when translating this problem's recurrence, since the code shape is otherwise identical.

Counterexample (verified), same grid: with `up, left := 0, 0` instead of `INF, INF`, row 0 becomes `dp[0] = [1, 3, 1]` instead of the correct `[1, 4, 5]` — at `(0,1)`, the missing `up` is fabricated as a free `0`-cost edge, so `min(0, left=1) = 0` wins over the real accumulated cost, and `dp[0][1] = 3 + 0 = 3` instead of `3 + 1 = 4`. That corruption compounds down every row and column that ever reads a first-row or first-column cell: the full buggy table comes out `[[1,3,1],[1,6,2],[4,6,3]]`, and the reported answer is `3` — a total *less than the single cheapest cell's own value pattern would suggest is possible for a length-4 path*, an impossibly good number with nothing about the run flagging it as wrong. The true minimum is `7`. **Why it fails:** `0` is the correct identity for the operation Beat 1 performs (`+`, when counting) but not for the operation this problem performs against the same sentinel (`min`, when optimizing) — the sentinel has to be the identity for *this* recurrence's own combine step, not whatever value happened to be safe in the last problem that looked similar. The tutorial's own note that "the direction of the sentinel flips with the objective" is exactly this fork, now with a number attached to what "flips" means if you don't.

**Remaining implementation details:**

- **The one-row space optimization from Beat 1 carries over unchanged** — keep a single `dp[j]`, update with `dp[j] = grid[i][j] + min(dp[j], dp[j-1])` — because the read pattern (row above, column to the left) is identical; only the combine step (`min` plus a cost, instead of `+`) changed, and that change lives entirely in the line doing the combining, not in which cells get read.
- **Non-negative costs are a stated assumption, not a proof requirement.** The `min`-based recurrence never actually needs `grid[i][j] >= 0` to be correct — it would optimize a grid with negative costs exactly the same way, since `min` only ever compares relative size. The constraint matters only for a human's intuition about what "cost" means, not for the algorithm's correctness.

**Patterns surfaced:** P1 (comparing each candidate step's own value, not the total cost the step leads to — the identical intrinsic-property-over-future-impact mistake as sorting intervals by start time, now walking a grid instead of a schedule) and P9 in spirit (no single-step exchange argument rescues this greedy walk; every candidate examined only ever samples one committed path, the same failure family as Frog Jump's locally-cheaper-edge walker). P46, confirmed a third time across a third tutorial family (after a greedy running frontier and a partition DP): the sentinel that reads as "nothing has happened yet" in English (`0`, borrowed from the *counting* sibling of this exact problem) is not automatically the identity element for the specific operation (`min`) it's about to be compared against.

---

## Beat 4 — Fixed Start, Free End: Triangle

A triangle of numbers; start at the apex, move to an adjacent number on the row below (`(i+1,j)` or `(i+1,j+1)`); minimize the path sum to the bottom row, which may be reached at *any* column.

**Attempt 1 — mechanically carry over "the answer is the bottom-right cell" from three straight rectangular-grid problems.** Every problem so far in this family fixed *both* endpoints, so the answer was always exactly one specific cell — `dp[m-1][n-1]`. Building a top-down table the same way here (`f(i,j) = triangle[i][j] + min(f(i-1,j-1), f(i-1,j))`, seeded at the apex) is a legitimate, correct approach to this problem — the bug isn't the direction, it's reading the answer off out of habit.

Counterexample (verified), `triangle = [[2],[3,4],[6,5,7],[4,1,8,3]]` (true answer `11`, path `2 → 3 → 5 → 1`): the correctly-built top-down table comes out `[[2],[5,6],[11,10,13],[15,11,18,16]]`. Reading `dp[3][3] = 16` (the "bottom-right corner," by three problems' worth of habit) is wrong; the true answer is `min(15, 11, 18, 16) = 11`, sitting at `dp[3][1]`, not the last column at all. **Why it fails:** Triangle fixes the *start* (the apex is the only entry point) but frees the *end* (any column of the last row is a valid finish) — the mirror image of every previous problem in this family, which fixed both. A DP state anchored to "ending at column `j`" only describes chains that terminate at column `j`; nothing about the table says the array's literal last column is where the best one happens to end.

**What survives: recognize which endpoint is actually fixed, and build from there so the fixed side is the natural readout.** The tutorial's choice — build *upward* from the base (last row, all seeded) to the fixed apex — makes the answer land at `dp[0]` with no scan required at all:

```go
func minimumTotal(triangle [][]int) int {
    n := len(triangle)
    dp := make([]int, n)
    for j := 0; j < n; j++ {
        dp[j] = triangle[n-1][j]
    }
    for i := n - 2; i >= 0; i-- {
        for j := 0; j <= i; j++ {
            dp[j] = triangle[i][j] + min(dp[j], dp[j+1])
        }
    }
    return dp[0]
}
```

This is the same "which endpoint is fixed decides which direction needs less bookkeeping" fork the greedy tutorial's interval problems hit when picking a scan direction: building top-down and scanning the last row for a minimum is *equally correct*, just carries an extra scan the other direction doesn't need. Neither direction is privileged by the math; one of them happens to make the fixed apex fall out for free.

**Attempt 2 — once building bottom-up is the right idea, sweep the row's index the "wrong" way when reusing one array in place.** The one-array version above overwrites `dp[j]` while still needing to read `dp[j]` (old, meaning the row below at the same column) and `dp[j+1]` (old, meaning the row below one column over). That's only guaranteed if the inner loop walks `j` from `0` up to `i` — a candidate who reaches for `j` descending instead (a coin-flip choice that looks like it shouldn't matter, since "we're just filling a row") corrupts exactly one of those two reads.

Counterexample (verified), `triangle = [[0],[-10,-5],[1,1,100]]` (true answer `-9`, via `0 → -10 → 1`): building the middle row (`[-10,-5]`) with `j` descending — `j=1` first, then `j=0` — computes `dp[1] = -5 + min(dp[1]=1, dp[2]=100) = -4` first, correctly reading the untouched bottom row. But then `dp[0] = -10 + min(dp[0]=1, dp[1])` reads `dp[1]` *after* it was already overwritten to `-4` in this same pass — a value from the *same* row (`f(1,1)`), not the row below (`f(2,1)`) the recurrence is actually supposed to read. That gives `dp[0] = -10 + min(1, -4) = -14`, and the final answer comes out `-14` — lower than the actual minimum of `-9`, an impossibly good number that fabricates a "path" from `(1,0)` through `(1,1)`, two cells in the *same* row, which the problem's own adjacency rule never allows. The correct ascending sweep gets `dp[0] = -10 + min(dp[0]=1, dp[1]=1) = -9` at that same step, because `dp[1]` hasn't been touched yet when `j=0` is processed first.

**Remaining implementation details:**

- **The row width must be clamped to `j <= i`, and this is a correctness requirement as loud as a crash, not a style choice.** Triangle's rows are jagged — row `i` genuinely has only `i+1` elements. A loop that iterates the full `j < n` on every row (a habit carried from the previous, rectangular problems, where every row really was `n` wide) indexes `triangle[i][j]` past the end of a short row; verified to panic with an out-of-range index the moment `i` is less than `n-1`. This is one of the loud-failure boundaries in this family, not a silent one — worth naming so it doesn't get waved off as "the compiler will catch it," when the actual failure is a runtime panic on specific inputs, not a compile error.
- **The recurrence never needs the values to be non-negative.** LeetCode 120 allows negative entries, and the `min`-based proof only ever compares relative size — the buggy-direction counterexample above deliberately used negative values to make the fabricated "same-row shortcut" visibly cheaper than any real path, but the correct algorithm handles them with no changes at all.

**Patterns surfaced:** P38, confirmed on a genuinely different DP shape than its earlier sightings (LIS's "ending anywhere" state, now a fixed-apex/free-base interval DP instead of a subsequence DP) — a table built with one endpoint free needs its readout to search across every state at that free end, not settle for whichever cell habit points to. P3 (space-optimization sweep direction), confirmed a third time across a third DP family — after 0/1 Knapsack's low-to-high bug and Coin Change's high-to-low bug, both on a *capacity* axis within one subsequence-DP array, this is the identical "which direction can safely reuse one array in place" question landing on a *row-position* axis inside an interval-shaped DP, with the identical failure mode: reading a same-pass, already-updated value where the recurrence needed an untouched, older one.

---

## Beat 5 — Both Endpoints Free: Minimum Falling Path Sum

An `n × n` matrix; a falling path may start at *any* column of the top row, moves to the cell directly below or diagonally below-left/right each step, and may end at *any* column of the bottom row. Minimize the path sum.

**Attempt 1 — carry Triangle's "one fixed endpoint" shape forward, and seed only a single starting cell.** Having just learned, in Beat 4, to identify *which* endpoint is fixed and build from it, it's a natural (and here, backwards) instinct to keep applying "there's a fixed start" — seeding `dp[0][0] = matrix[0][0]` alone, the way `dp[0][0] = 1` was the sole seed for every previous fixed-start problem in this family, and letting the rest of the first row fall out of the general recurrence.

Counterexample (verified), `matrix = [[2,1,3],[6,5,4],[7,8,9]]` (true answer `13`, path `1 → 5 → 7`): seeding only `dp[0][0] = 2` and leaving `dp[0][1]`, `dp[0][2]` at their zero-initialized default (rather than `1` and `3`, their actual matrix costs) produces a buggy table `[[2,0,0],[6,5,4],[12,12,13]]` and a reported answer of `12`. The true table is `[[2,1,3],[7,6,5],[13,13,14]]`, answer `13`. **Why it fails:** this is Beat 4's exact mistake, mirrored onto the *other* side of the DP. There, a free *end* was misread as fixed and the bug was in *reading* the wrong cell after the table was already correct. Here, a free *start* is misread as fixed, and the bug is in *seeding* the table itself: columns `1` and `2` of the top row are legal starting points with their own real costs (`1` and `3`), not "unreached, so treat as `0`" — and treating them as `0` doesn't just miss a starting option, it fabricates two free-to-reach cells that corrupt every downstream cell that ever reads from them.

**What survives — seed the entire first row, and scan the entire last row for the answer**, since both ends are genuinely free:

```go
func minFallingPathSum(matrix [][]int) int {
    n := len(matrix)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    for j := 0; j < n; j++ {
        dp[0][j] = matrix[0][j]
    }
    for i := 1; i < n; i++ {
        for j := 0; j < n; j++ {
            best := dp[i-1][j]
            if j > 0 {
                best = min(best, dp[i-1][j-1])
            }
            if j < n-1 {
                best = min(best, dp[i-1][j+1])
            }
            dp[i][j] = matrix[i][j] + best
        }
    }
    ans := INF
    for j := 0; j < n; j++ {
        ans = min(ans, dp[n-1][j])
    }
    return ans
}
```

**Remaining implementation details:**

- **The up-left and up-right guards are asymmetric on purpose, and swapping which bound goes with which direction crashes, not just miscounts.** `j > 0` gates reading `dp[i-1][j-1]` (up-left only exists once there's a column to its left); `j < n-1` gates reading `dp[i-1][j+1]` (up-right only exists once there's a column to its right). Writing the bounds crossed — checking `j < n-1` before reading `j-1`, say — passes the guard at `j = 0` (since `0 < n-1` is true whenever `n > 1`) and then indexes `dp[i-1][-1]`, an out-of-range read. Getting the direction-to-bound pairing backwards fails loudly here, the same loud-vs-silent distinction Triangle's un-clamped row width hit in Beat 4.
- **Sign is a stated non-issue, and it's worth confirming rather than assuming.** LeetCode 931 allows `matrix[i][j]` in `[-100, 100]`; the `min`-based recurrence never uses sign or magnitude beyond relative comparison, so negative entries change nothing about correctness — only about how surprising the final sum looks.

**Patterns surfaced:** P38, now confirmed on its *write* side as well as its read side within the very same tutorial: Beat 4 showed a free end demands reading every state at that end (not just the array's literal last cell); this beat shows a free start demands *seeding* every state at that end (not just the array's literal first cell) — the same "the objective can range over the whole edge" shape, caught at the opposite side of the pipeline. P6 (domain — sign-agnostic proof, confirmed explicitly rather than assumed, matching the same habit as every earlier sign check in this series).

---

## New catalog entries recap

`P47` and `P48` are introduced in Beat 2 above; both are cited in `pitfall-patterns.md`.

More patterns get added here, and to `pitfall-patterns.md`, as this note and the rest of the `decision-archaeology*` series grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry in the catalog, that's the signal to write `P49`.
