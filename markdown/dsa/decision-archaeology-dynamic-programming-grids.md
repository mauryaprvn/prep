# Decision Archaeology: Dynamic Programming — Grids / 2-D DP

Companion to `dynamic-programming.md` (the four-step pipeline: recursion → memoization → tabulation → space optimization) and `dynamic-programming-grids.md` (Unique Paths, Unique Paths II, Minimum Path Sum, Triangle, Minimum Falling Path Sum). Those notes teach the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-dynamic-programming-lis.md`, `decision-archaeology-dynamic-programming-subsequences.md`, `decision-archaeology-dynamic-programming-stocks.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-graphs.md`, and `decision-archaeology-priority-queue.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code and cross-checked against an independently-correct reference — not eyeballed. Go is the tutorial's language; Python was used to search for and verify the numeric counterexamples quickly, and one Go snippet is included where the failure is a runtime panic rather than a silently wrong number, so the exact panic text could be captured.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which "one dimension changed" from `dynamic-programming-grids.md`'s table it turns on.
2. Play the candidate — write the version that looks like the most natural reading of the recurrence (or the most natural carry-over from the *previous* grid problem), and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — fill order, sentinels, and base-case precedence the problem's own shape happens to demand.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Two Indices, One New Way To Get It Wrong: Unique Paths

A robot at `(0,0)` of an `m × n` grid wants to reach `(m-1, n-1)`, moving only right or down. Count the distinct paths.

**Attempt 1 — treat it as graph traversal and reuse the visited-set template.** Every grid problem earlier in the series that involves moving cell-to-cell (flood fill, shortest path in a grid) reaches for the same shape: a `visited` matrix that's set the instant a cell is entered, so the search never revisits a cell and never loops forever. Counting paths through a grid still *feels* like "traversal," so marking cells visited as the DFS explores reads as the safe, familiar thing to do — it's the same mental motion as guarding against infinite loops in a graph with cycles.

```go
// WRONG: a single global visited set, borrowed from reachability search
func uniquePathsVisitedBug(m, n int) int {
	visited := make([][]bool, m)
	for i := range visited {
		visited[i] = make([]bool, n)
	}
	count := 0
	var dfs func(i, j int)
	dfs = func(i, j int) {
		if i >= m || j >= n || visited[i][j] {
			return
		}
		visited[i][j] = true // set once, never cleared
		if i == m-1 && j == n-1 {
			count++
			return
		}
		dfs(i+1, j)
		dfs(i, j+1)
	}
	dfs(0, 0)
	return count
}
```

Counterexample (verified): `m=2, n=2`. The DFS explores `(0,0) → (1,0) → (1,1)` first, marking all three visited and incrementing `count` to 1 on arrival. Backtracking to `(0,0)`, the second branch tries `(0,0) → (0,1) → (1,1)` — but `(1,1)` is already marked visited from the first path, so the guard clause returns immediately without counting it. Reported: **1**. The true answer, confirmed by the untouched recursion `f(i,j) = f(i-1,j) + f(i,j-1)`, is **2** (`right,down` and `down,right` are both valid, and they legitimately share the destination cell). **Why the instinct is wrong:** `visited` answers "can I reach the destination at all," a single yes/no question where marking a cell permanently is exactly correct — a reachable cell only needs to be discovered once. Counting *how many* paths reach it is a different question: every root-to-destination path is entitled to pass through the same intermediate cell as every other path, so "already seen this cell" must never be allowed to suppress a second, equally valid path through it. The recurrence itself already prevents infinite loops for free — movement is monotonically right/down on an acyclic grid — so the visited set was never solving a problem this recursion actually has; it was solving a problem borrowed from a different template.

**What survives: the plain recursion, no visited set, because the grid's own monotonic movement rule is what rules out cycles — not bookkeeping.**

```text
f(i, j) = f(i-1, j) + f(i, j-1)
f(0, 0) = 1
f(i, j) = 0  if i < 0 or j < 0
```

**Attempt 2 — right recurrence, wrong tabulation direction.** Once the counting recurrence is accepted and memoized, translating it into a bottom-up table means picking a fill order. The recursion itself walks *from* `(m-1, n-1)` *down to* `(0,0)` — so filling the table in that same visual order, `i` from `m-1` down to `0` and `j` from `n-1` down to `0`, reads as "just following the same path the recursion already took," rather than a decision that needs to be re-derived.

```go
// WRONG: filled high-to-low, matching the recursion's own descent order
func uniquePathsWrongFill(m, n int) int {
	dp := make([][]int, m)
	for i := range dp {
		dp[i] = make([]int, n)
	}
	for i := m - 1; i >= 0; i-- {
		for j := n - 1; j >= 0; j-- {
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

Counterexample (verified): `m=2, n=2`. The loop visits `(1,1)` **first**. At that moment `dp[0][1]` and `dp[1][0]` are still their Go zero-value default, `0` — neither has been computed yet — so `dp[1][1] = 0 + 0 = 0`. The loop goes on to correctly compute `dp[1][0]=1`, `dp[0][1]=1`, and `dp[0][0]=1`, but the answer was already read and returned from `dp[1][1]`, which is never revisited. Reported: **0**. The correct low-to-high fill gives **2**. **Why it fails:** the recurrence reads `dp[i-1][j]` and `dp[i][j-1]` — strictly *smaller* indices than the cell being written. A fill order has to guarantee those smaller-indexed cells already hold real answers at read time, which requires filling from small indices to large, the *opposite* of the direction the recursion itself recurses in. This is `dynamic-programming-grids.md`'s own "index inversion" step, done backwards: the recursion's descent order and the table's fill order are supposed to be mirror images of each other, not copies.

**Remaining implementation details:**

- **Single row or single column.** `m=1` or `n=1`: every cell but the destination has exactly one incoming direction (never both), so the sum degenerates to `dp[i][j] = 1` all the way across — no special case needed, the general recurrence already produces it, the same self-resolving shape as Assign Cookies' asymmetric-supply case in `decision-archaeology.md`.
- **Magnitude.** LeetCode bounds `m, n` at `19` — the true count can reach `C(36,18) ≈ 9.08 × 10⁹`, past a 32-bit `int`'s range but well inside Go's platform `int` (64-bit on virtually every real target) or an explicit `int64`. Worth a stated check, not an assumption, the same habit `pitfall-patterns.md` names for Maximum Units on a Truck.
- **Domain.** The recurrence only ever adds nonnegative counts; there's no sign-dependent step to falsify here the way there is in a greedy exchange argument, so this one doesn't have a P6-shaped assumption worth stress-testing.

**Patterns surfaced:** P45 (a visited-set borrowed from reachability search silently forecloses a second, equally valid path through an already-visited cell — new pattern, see below), P42 (fill order copied from the recursion's own descent direction instead of re-derived from which indices the recurrence reads).

---

## Beat 2 — An Override Needs Priority Over The Base Case It Can Invalidate: Unique Paths II

Same grid and movement rule, but some cells are obstacles (`grid[i][j] == 1`) that block all paths through them.

**Attempt 1 — check the base case first, obstacle second.** The natural way to extend the Beat 1 loop is to bolt one more `if` onto the existing structure. Since the base case (`i==0 && j==0`) was already the first check in Unique Paths, leaving it first and adding the obstacle check as the next `if` feels like a minimal, additive change — nothing about "add a check" suggests the *order* of the two checks matters.

```go
// WRONG: base case checked before the obstacle override
func uniquePathsWithObstaclesWrongOrder(grid [][]int) int {
	m, n := len(grid), len(grid[0])
	dp := make([][]int, m)
	for i := range dp {
		dp[i] = make([]int, n)
	}
	for i := 0; i < m; i++ {
		for j := 0; j < n; j++ {
			if i == 0 && j == 0 {
				dp[i][j] = 1 // fires even if grid[0][0] is an obstacle
				continue
			}
			if grid[i][j] == 1 {
				dp[i][j] = 0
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

Counterexample (verified): `grid = [[1]]` — a single cell, and it's blocked. The base-case branch matches first (`i==0 && j==0`), sets `dp[0][0] = 1`, and `continue`s before the obstacle check ever runs. Reported: **1** distinct path. The true answer is **0** — the robot can't even stand on the starting square. **Why it fails:** "you start here" and "this cell is impassable" are not independent facts that happen to both be checkable — the obstacle is a *harder* constraint that must win whenever both are true of the same cell, because a blocked start is not a valid path of length zero, it's no path at all. Whichever `if` is written first silently wins on a cell where both conditions hold, and nothing about the code signals that the order was a decision rather than a formality.

**What survives: check the obstacle first, so it can override the base case, not lose to it.**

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

**Remaining implementation details:**

- **An obstacle blocking an entire row or column resolves itself.** An obstacle anywhere in row 0 or column 0 doesn't need a special case beyond the ordering fix above: every cell past it on that same row/column reads a zero contribution from the blocked direction (the obstacle wrote `0` there) and, having no other direction to draw from (row 0 has no "up," column 0 has no "left"), collapses to `0` itself — the zero silently propagates forward through the sum with no extra code, the same self-resolving shape as Beat 1's single-row/column case.
- **An obstacle at the destination.** `dp[m-1][n-1]` set to `0` by the same override check is exactly the right answer (no path can end on a blocked cell) — nothing distinguishes "destination" from any other obstacle cell in this recurrence, which is itself worth noting rather than assuming a separate final check is needed.

**Patterns surfaced:** P46 (an overriding hard constraint checked after, instead of before, a base case it can invalidate — new pattern, see below).

---

## Beat 3 — The Language's Zero Value Is Not A Neutral Sentinel: Minimum Path Sum

Same grid, but each cell carries a nonnegative cost, and the objective becomes minimizing the total cost of a path, not counting paths.

**Attempt 1 — reuse Beat 1's `up, left := 0, 0` defaults for the missing-edge case.** Turning Beat 1's sum into a min looks like changing one operator: `+` becomes `min`, and each cell adds its own cost. The `up, left := 0, 0` initialization pattern already existed in the counting version, where `0` genuinely is the correct "no such predecessor" value for a sum — carrying that same line over verbatim looks like it should still mean "no contribution from a missing direction."

```go
// WRONG: 0 is the right "missing edge" value for a sum, not for a min
func minPathSumZeroSentinelBug(grid [][]int) int {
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
			up, left := 0, 0 // BUG: should be +infinity, not 0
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

Counterexample (verified): `grid = [[1,3,1],[1,5,1],[4,2,1]]`. At `(0,1)`, the only real predecessor is `left = dp[0][0] = 1`; `up` should be unreachable (there is no row `-1`), but the zero default hands the `min` a phantom `0` instead — a free path from nowhere that's cheaper than any real cost. `dp[0][1] = 3 + min(0, 1) = 3` instead of the correct `4`. The error compounds down the top row and left column, and by the time the sweep reaches the bottom-right corner, the function reports **3**. The true minimum, confirmed by the correctly-sentineled version and by the known path `1→3→1→1→1`, is **7**. **Why it fails:** `0` is a value the real cost function can never actually beat being compared against here, because grid costs are nonnegative — the sentinel needs to be a value no real candidate could ever tie or undercut, which for a `min` is `+∞`, not the language's default zero-initialized `int`. The bug is invisible in the counting version specifically because `0` really is the identity element for `+`; carrying the same literal into a `min` context silently swaps in the wrong identity element for the new operator.

**What survives: an explicit `INF` sentinel for a missing direction, matching the operator that combines it.**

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

**Remaining implementation details:**

- **The sentinel's sign flips with the objective, and has to be re-derived, not memorized as `INF`.** `dynamic-programming-grids.md` already flags this: a `max` problem needs `-INF` (or, if costs are known nonnegative, plain `0`) in the same slot, because the goal is now "don't let a missing direction win the max," the mirror image of "don't let it win the min." Copying `INF` into a `max` context the way `0` got copied into this `min` context is the identical mistake one level removed.
- **Domain.** The proof only ever compares relative cost, never sign, so negative cell costs wouldn't break the `min` logic itself — but they would break the sentinel choice above (`+INF` still dominates correctly), worth restating rather than assuming, per the sign-agnostic-proof habit in `pitfall-patterns.md`.

**Patterns surfaced:** P47 (a zero-initialized default silently competes with real values in a min/max recurrence instead of standing aside — new pattern, see below; a second instance follows in Beat 5).

---

## Beat 4 — Two Valid Directions, Two Different Readout Rules: Triangle

A triangle of numbers; start at the fixed apex, move to an adjacent number on the row below (`(i+1,j)` or `(i+1,j+1)`), minimize the path sum to the bottom row.

This problem has a genuine fork the earlier two don't: **both** a bottom-up-from-the-last-row recurrence and a top-down-from-the-apex recurrence are correct. The wrong turn here isn't picking the "wrong" direction — it's picking a direction and then pairing it with the *other* direction's readout rule.

**Attempt 1 — build top-down, but read off a single fixed cell the way Beat 1–3 did.** The apex is a fixed start, and every previous grid problem in this series answered at one specific, fixed cell — `dp[m-1][n-1]`. Accumulating a running best-sum-to-here from the apex downward (`g(i,j) = triangle[i][j] + min(g(i-1,j-1), g(i-1,j))`) is a perfectly valid recurrence; reading the final answer off `g(n-1, n-1)`, the triangle's own analogue of "the last cell," looks like the same pattern that worked every time before.

```go
// WRONG readout: last-row's last cell, not the minimum over the whole last row
func minimumTotalWrongReadout(triangle [][]int) int {
	n := len(triangle)
	g := make([][]int, n)
	for i := range g {
		g[i] = make([]int, len(triangle[i]))
	}
	g[0][0] = triangle[0][0]
	for i := 1; i < n; i++ {
		for j := 0; j < len(triangle[i]); j++ {
			best := math.MaxInt
			if j-1 >= 0 && j-1 < len(g[i-1]) {
				best = min(best, g[i-1][j-1])
			}
			if j < len(g[i-1]) {
				best = min(best, g[i-1][j])
			}
			g[i][j] = triangle[i][j] + best
		}
	}
	return g[n-1][n-1] // BUG: one specific path, not the best one
}
```

Counterexample (verified): `triangle = [[2],[3,4],[6,5,7],[4,1,8,3]]`. Tracing `g` down: row 0 is `[2]`; row 1 is `[5,6]`; row 2 is `[11,10,13]`; row 3 is `[15,11,18,16]`. `g[3][3] = 16` — the sum along one specific path (`2→4→7→3`). Reported: **16**. The true minimum, along `2→3→5→1`, is **11** — and it shows up in the same row, at `g[3][1] = 11`, a cell the fixed-index readout never looks at. **Why it fails:** in the top-down direction, `g(i,j)` means "best sum from the apex to *this exact cell*," and the triangle's bottom row is a free endpoint — the path is allowed to end at *any* column of the last row, not only the one that happens to share an index with the grid's bottom-right corner. Reading a single fixed cell silently assumes the endpoint is pinned, which was true for Unique Paths' and Minimum Path Sum's fixed bottom-right corner and is not true here.

**What survives: either direction is fine, as long as its readout matches what's actually fixed and what's actually free.** The tutorial's own choice — build from the last row **upward** to the apex — sidesteps the issue entirely by making the *fixed* endpoint (the apex) the thing you read, and the *free* endpoint (the last row) the thing you seed as the base case:

```go
func minimumTotal(triangle [][]int) int {
	n := len(triangle)
	dp := make([]int, n)
	for j := 0; j < n; j++ {
		dp[j] = triangle[n-1][j] // base: the free-ended last row, in full
	}
	for i := n - 2; i >= 0; i-- {
		for j := 0; j <= i; j++ {
			dp[j] = triangle[i][j] + min(dp[j], dp[j+1])
		}
	}
	return dp[0] // fixed start = apex: a single cell is correct here
}
```

The top-down version isn't wrong — it just has to close out differently: `return min(g[n-1])`, scanning the whole last row instead of indexing into it.

**Remaining implementation details:**

- **Variable width.** Row `i` has `i+1` cells; the bottom-up loop bounds `j` to `0..i` for exactly that reason. A candidate carrying over a rectangular grid's `j < n` loop bound would read past the actual row and either panic (Go, out of range) or silently read garbage/zero-valued cells (a language that allows it), depending on how the triangle is stored.
- **Single-row triangle.** `n=1`: `dp[0] = triangle[0][0]` is seeded directly as both base case and final answer; the `for i := n-2; ...` loop body never executes, which is correct rather than an oversight — there's no row to build upward from.

**Patterns surfaced:** P38 (the objective can end anywhere; the fixed-index readout inherited from a fixed-endpoint problem silently reads one path instead of scanning for the best one — same shape as LIS's `dp[n-1]` mistake, now on a grid's free-ended row instead of an array's free-ended index), P3 (half-reversal: the top-down direction is a legitimate half of a valid solution, but its readout rule was carried over from the *other* direction's problem shape without being re-derived for this one).

---

## Beat 5 — Free Endpoints And A New Direction, Together: Minimum Falling Path Sum

An `n × n` matrix; a falling path may start at *any* column of the top row, move straight down or diagonally down-left/down-right each step, and end at *any* column of the bottom row. Minimize the path sum.

**Attempt 1 — add the two new diagonal directions without adding their bounds guards.** Every grid problem so far needed exactly one guard per direction (`if i > 0`, `if j > 0`), because there was exactly one column-adjacent neighbor to worry about, and it only ever fell off one side. Adding two new directions (`j-1` and `j+1`) doubles the number of ways a neighbor can fall off the grid — and it's easy to add the new `min` terms while reusing only the guard shape that mattered for the *previous* problem, rather than re-deriving that this problem now needs a guard on *both* sides of `j`.

```go
// WRONG: no j>0 / j<n-1 guards on the two new diagonal reads
func minFallingPathSumNoGuard(matrix [][]int) int {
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
			best := dp[i-1][j-1] // BUG: unguarded, j=0 reads index -1
			best = min(best, dp[i-1][j])
			best = min(best, dp[i-1][j+1]) // BUG: unguarded, j=n-1 reads index n
			dp[i][j] = matrix[i][j] + best
		}
	}
	ans := dp[n-1][0]
	for j := 1; j < n; j++ {
		ans = min(ans, dp[n-1][j])
	}
	return ans
}
```

Verified in Go on `matrix = [[2,1,3],[6,5,4],[7,8,9]]`: the first row processed is `i=1`, and the very first iteration (`j=0`) evaluates `dp[0][-1]`, which panics immediately —

```text
PANIC: runtime error: index out of range [-1]
```

— before the function can return any answer at all, correct or otherwise. **Why it fails:** this is Beat 1–3's boundary guard, reused only on the side that used to matter (`i>0`/`j>0` guarding against falling off the top or left) and not re-derived for the two *new* ways to fall off — off the right edge, and specifically off *either* edge from a diagonal read instead of a straight one. Adding a direction to a recurrence adds a boundary to check for that direction; it doesn't automatically inherit correctness from the guards the previous, narrower recurrence already had.

**What survives: guard each diagonal read independently — `if j > 0` for the left diagonal, `if j < n-1` for the right.**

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
	ans := math.MaxInt
	for j := 0; j < n; j++ {
		ans = min(ans, dp[n-1][j])
	}
	return ans
}
```

**Attempt 2 — seed only the traditional fixed-corner base case, not the whole free-start row.** Even after the diagonal guards are fixed, the free-start endpoint has its own trap. Every earlier problem's base case was one cell (`dp[0][0] = grid[0][0]`); habit suggests the base case here is still "the one cell you start from."

```go
// WRONG: only the corner is seeded; the rest of row 0 sits at its zero default
dp[0][0] = matrix[0][0]
// missing: for j := 1; j < n; j++ { dp[0][j] = matrix[0][j] }
```

Counterexample (verified): same matrix, `[[2,1,3],[6,5,4],[7,8,9]]`. With only `dp[0][0]=2` seeded, `dp[0][1]` and `dp[0][2]` sit at Go's zero-value default, `0` — a phantom "free" cost for columns that actually cost `1` and `3` to start from. That understates every path threading through them, and the sweep reports a minimum of **12**. The true minimum, confirmed by seeding the full row and by the known path `1→5→7`, is **13** — the buggy version reports a value *smaller* than any real path's cost, an answer that isn't just wrong but structurally impossible once you know every real cell cost is positive. **Why it fails:** a free start means the entire top row is simultaneously a valid beginning, not a single privileged cell — the base case has to be "seed the whole edge," matching `dynamic-programming-grids.md`'s own recall card (`free start → seed the whole edge; free end → scan the edge`), not "seed the one cell every previous fixed-start problem seeded."

**What survives:** seed the entire top row (shown in the corrected code above), and read the minimum across the entire bottom row on the way out.

**Remaining implementation details:**

- **`n=1`.** A single cell: `dp[0][0] = matrix[0][0]`, the outer loop from `i=1` never executes, and the final scan degenerates to reading that one value — correct by construction, no special case needed.
- **This is the same zero-value-sentinel shape as Beat 3, on the seeding step instead of the missing-edge step.** Both bugs let Go's `int` zero-value stand in for "no real cost here" in a context where `0` is smaller than every legitimate value the recurrence could otherwise produce, and both are silent — the function returns a plausible-looking, merely-too-small integer, not a crash. The unguarded-diagonal bug earlier in this same beat, by contrast, fails loudly. Worth keeping the two failure flavors distinct, the same discipline `pitfall-patterns.md` names for P5's "loud vs. silent" split.
- **Domain.** The three-way `min` and the seeding step are both sign-agnostic — a matrix with negative cell values changes nothing about which candidate wins, only the sentinel-vs-real-value contrast that made Beat 3 and Attempt 2 above easy to spot; on an all-negative matrix, `0` would be the *largest*, not smallest, value in play, and the same class of bug would silently favor the phantom edge instead of penalizing it. Worth restating rather than assuming the failure would look the same either way.

**Patterns surfaced:** P3 (a boundary guard that was sufficient for one direction reused without re-derivation once a second direction is added — the grid-DP-specific instance of the same half-reversal shape as Trapping Rain Water borrowing an increasing stack), P47 (zero-value sentinel, second sighting: the free-start row's unseeded cells silently compete as smaller-than-real costs, confirming this is a recurring shape and not a one-off).

---

## Recall card — where the grid family's wrong turns cluster

```text
COUNTING vs OPTIMIZING   sum's identity (0) is not min's identity (+INF) — re-derive
                         the sentinel per operator, don't carry the literal over (Beat 3)

FILL DIRECTION           recursion descends high -> low; tabulation must fill low -> high,
                         the MIRROR of the recursion, not a copy of it (Beat 1)

OVERRIDE vs BASE CASE    a hard constraint (obstacle) must be checked BEFORE a base
                         case it can invalidate, not after (Beat 2)

FIXED vs FREE ENDPOINT   fixed end -> read one cell ; free end -> seed/scan the WHOLE
                         edge, not the one cell a fixed-endpoint habit reaches for (Beats 4, 5)

NEW DIRECTION, NEW GUARD adding a diagonal doesn't inherit the old guard's coverage —
                         each new neighbor needs its own boundary check (Beat 5)

TRAVERSAL vs COUNTING    a visited set answers "reachable at all," not "how many ways" —
                         a DAG with no cycles doesn't need one for a counting recurrence (Beat 1)
```

---

## New Patterns Surfaced Here

The following are proposed additions to `pitfall-patterns.md`'s catalog; see that file for the canonical entries (this section exists here only as a pointer, per that file's own append-only convention).

- **P45 — Reachability's visited set silently forecloses a counting recurrence's re-convergent paths.**
- **P46 — An overriding hard constraint checked after, instead of before, a base case it can invalidate.**
- **P47 — A zero-initialized default is not a neutral placeholder in a min/max recurrence; it silently competes with real values.**
