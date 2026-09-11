# Decision Archaeology: Dynamic Programming — Grids

Companion to `dynamic-programming-grids.md` (the 2-D DP family: a cell collects from above and from the left, counting sums, optimization takes min/max plus the cell's own cost). That note teaches the accepted recurrence, fill order, and space optimization for each variant. This note plays the candidate arriving there — the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md` and the rest of the series; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced cell-by-cell against the exact Go recurrence shown, by hand, and cross-checked against the accepted solution's own output on the same input.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which piece of the recurrence, fill order, or sentinel is being edited.
2. Play the candidate — write the version that looks like the most natural reading of the recurrence, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the cell-by-cell trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted approach is the only thing left standing.
5. Once the idea is right, stress-test the *implementation* — boundaries, degenerate grids, and domain assumptions the problem's own constraints happen to guarantee.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Unique Paths: The Fill Direction And The Sweep Direction Are Two Separate Decisions

> [LeetCode 62](https://leetcode.com/problems/unique-paths/): a robot at the top-left of an `m × n` grid moves only right or down. Count distinct paths to the bottom-right. `m=3, n=3` → `6` (confirmed by `C(4,2) = 6`, choosing which 2 of the 4 total moves are "down").

The recurrence is `f(i,j) = f(i-1,j) + f(i,j-1)`, base case `f(0,0) = 1`. Two different translation steps — filling a 2-D table, then collapsing it to one row — each have a direction that has to match the recurrence, not habit.

**Attempt 1 — translate the recursion into a table by mirroring the recursion's own order, high index to low.** The recursive version dives from `f(m-1, n-1)` down toward `f(0,0)` — that's the call order a candidate just finished reasoning through, so it's an easy slip to fill the table in that same direction, `i` and `j` both running from the last row/column back to `0`, on the theory that "this is the order the problem was solved in."

```go
// WRONG: fills from (m-1, n-1) down to (0, 0) — backward relative to what the recurrence reads
func uniquePathsBackwardFill(m, n int) int {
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

Counterexample (verified, traced cell by cell): `m=3, n=3`. The loop visits `(2,2)` first. At that moment `dp[1][2]` and `dp[2][1]` are still their zero-initialized defaults — nothing has been written to them yet — so `dp[2][2] = 0 + 0 = 0`, and that value is locked in immediately. The rest of the pass never revisits it: `dp[1][2]` and `dp[2][1]` are computed later in the same sweep, but `dp[2][2]` already returned its (wrong) value the instant it was assigned, since tabulation never re-visits a cell once written. Tracing the full 3×3 pass this way, only `dp[0][0] = 1` (the base case, reached last) is ever nonzero; every other cell reads two zero-valued neighbors and stays `0`. The function returns `dp[2][2] = 0`. The true answer, from the forward-filled table, is `6`. **Why it fails:** the recurrence reads `f(i-1, j)` and `f(i, j-1)` — strictly *smaller* indices — so a cell is only correct once both of its neighbors are already correct. Filling in decreasing order visits every cell before its neighbors, so every read (except the lucky base case) hits an unwritten default. This is the mirror image of the tutorial's own hub-note lesson for a forward-looking recurrence (`f(i) = ...f(i+1)...` needing a *backward* fill): here the recurrence looks backward, so it needs a *forward* fill — the direction has to be derived from which side of `=` the dependency sits on, not copied from the shape of the recursive call.

**What survives: fill from `(0,0)` outward — both `i` and `j` increasing** — the tutorial's own Step 3, reproduced here since this dissection doesn't diverge from it:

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

**Attempt 2 — collapse to one row, but sweep it right to left.** Once the 2-D table is right, the space-optimization step overwrites a single length-`n` array in place: `dp[j] += dp[j-1]`. Sweeping right to left feels like a harmless stylistic choice — it's still "touching every cell once" — and some candidates default to it out of habit from other array problems (reading the array back to front to avoid overwriting something needed later).

```go
// WRONG: sweeps j from n-1 down to 1 instead of 1 up to n-1
func uniquePathsSpaceOptBackwardSweep(m, n int) int {
	dp := make([]int, n)
	for j := range dp {
		dp[j] = 1
	}
	for i := 1; i < m; i++ {
		for j := n - 1; j >= 1; j-- {
			dp[j] += dp[j-1]
		}
	}
	return dp[n-1]
}
```

Counterexample (verified), `m=3, n=3`, tracing the array itself: start `dp = [1,1,1]`. Row `i=1`, sweeping `j = 2` then `j = 1`: `dp[2] += dp[1]` → `dp[2] = 1+1 = 2`; then `dp[1] += dp[0]` → `dp[1] = 1+1 = 2`. After row 1: `dp = [1,2,2]`. Row `i=2`: `dp[2] += dp[1]` → `dp[2] = 2+2 = 4`; `dp[1] += dp[0]` → `dp[1] = 2+1 = 3`. Final `dp = [1,3,4]`, returning `dp[2] = 4` — not the true `6`. **Why it fails:** the collapsed recurrence needs `dp[j]` (still holding *last row's* value, i.e. "above") added to `dp[j-1]` (already overwritten *this row*, i.e. "left"). Sweeping left to right guarantees `dp[j-1]` has already been updated for the current row by the time `dp[j]` reads it. Sweeping right to left reads `dp[j-1]` *before* the current row has touched it, so the "left" term is silently still last row's value — the same neighbor as "above," counted twice, and the true left neighbor never enters the sum at all. This is the identical mechanism as 0/1 Knapsack needing a high-to-low capacity sweep and Coin Change needing low-to-high (`decision-archaeology-dynamic-programming-subsequences.md`, Beats 3–4) — the sweep direction is dictated by which value (already-updated-this-row, or not-yet-touched) the recurrence needs at that position, not by convention.

**What survives:** the tutorial's own left-to-right sweep, unchanged.

**Remaining implementation details:**

- **Single row or single column grids need no special case, verified.** `m=1, n=5`: the `i==0 && j==0` branch fires once, every other cell in the only row has `i>0` false (so `up=0`) and `j>0` true, so `dp[0][j] = dp[0][j-1]`, propagating `1` all the way across — correctly `1` total path, since there's only one possible route when there's only one row to move along. No code path needs to know `m==1` is special; it falls out of the same two `if` guards used everywhere else.
- **Magnitude.** LeetCode bounds `m, n ≤ 100`, and the answer itself (`C(m+n-2, m-1)`) can already exceed `2^31` well before that — worth naming the fact that Go's `int` (64-bit on most platforms) covers it comfortably, rather than assuming "it's just a path count" means it stays small.

**Patterns surfaced:** this dissection doesn't introduce a new pattern — it's the catalog's existing P42 and P3 entries recurring in a new shape (2-D fill order instead of a 1-D state machine; a counting recurrence's row-collapse instead of a knapsack table's capacity-collapse), each promoted with a new `Seen in` line below.

---

## Beat 2 — Unique Paths II: An Obstacle Is A Gate, Not A Penalty, And It Has To Be Checked First

> [LeetCode 63](https://leetcode.com/problems/unique-paths-ii/): same grid, but `grid[i][j] == 1` marks an obstacle that blocks every path through that cell. `grid = [[0,0,0],[0,1,0],[0,0,0]]` → `2`.

The tutorial's one-line addition is "a blocked cell contributes `0`." Two different ways to get that one line wrong: misjudging *how much* an obstacle removes, and misjudging *which check runs first* when a cell could match more than one rule.

**Attempt 1 — an obstacle removes one path, not every path through the cell.** "Blocks a path" is easy to misread as "subtracts a path" rather than "makes this cell impassable" — especially once a candidate is thinking in terms of the additive recurrence (`up + left`), where "remove one" reads as a natural, symmetric edit: keep summing the incoming ways, just dock the total by one for the obstacle.

```go
// WRONG: treats the obstacle as "one blocked path," not "zero paths through here"
func uniquePathsWithObstaclesOffByPenalty(grid [][]int) int {
	m, n := len(grid), len(grid[0])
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
			total := up + left
			if grid[i][j] == 1 {
				total = max(0, total-1) // BUG: subtracts one path instead of zeroing all of them
			}
			dp[i][j] = total
		}
	}
	return dp[m-1][n-1]
}
```

Counterexample (verified), `grid = [[0,0,0],[0,1,0],[0,0,0]]`: rows 0 unaffected (`[1,1,1]`). At `(1,1)`, the obstacle: `up=dp[0][1]=1`, `left=dp[1][0]=1`, `total=2`, buggy rule gives `dp[1][1] = max(0, 2-1) = 1` — the correct table has `dp[1][1] = 0` here, obstacles get *zeroed*, not decremented. That single wrong `1` then propagates: `dp[1][2] = dp[0][2] + dp[1][1] = 1 + 1 = 2` (correct: `1 + 0 = 1`), `dp[2][1] = dp[1][1] + dp[2][0] = 1 + 1 = 2` (correct: `0 + 1 = 1`), and `dp[2][2] = dp[1][2] + dp[2][1] = 2 + 2 = 4`. The buggy function returns `4`; the true answer, from the correct zeroing rule, is `2`. **Why it fails:** an obstacle isn't "one of the ways here turned out bad," it's "there is no way through here at all" — every path that would have passed through this cell is gone, and the number of such paths is exactly `up + left`, not a fixed `1`. Treating it as a flat penalty undercounts the damage whenever more than one incoming path exists, which is precisely the case that makes the cell matter.

**Attempt 2 — check the base case before the obstacle, since `(0,0)` "obviously" starts with one way to stand there.** The base case feels like it should be evaluated first — it's the anchor the whole table is built from — so a candidate translating the recurrence into code can reach for `if i==0 && j==0 { dp[i][j] = 1; continue }` as the first line, with the obstacle check following after, unaware the two conditions can both be true on the same cell.

```go
// WRONG: base case checked before the obstacle check
func uniquePathsWithObstaclesWrongOrder(grid [][]int) int {
	m, n := len(grid), len(grid[0])
	dp := make([][]int, m)
	for i := range dp {
		dp[i] = make([]int, n)
	}
	for i := 0; i < m; i++ {
		for j := 0; j < n; j++ {
			if i == 0 && j == 0 { // BUG: this branch fires even when grid[0][0] == 1
				dp[i][j] = 1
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

Counterexample (verified), `grid = [[1,0],[0,0]]` (the start cell itself is blocked — the correct answer is `0`, since no path can even begin): the base-case branch matches `(0,0)` first and sets `dp[0][0] = 1`, `continue` skips the obstacle check entirely, and the obstacle is silently ignored. That phantom `1` then propagates exactly like a real starting way: `dp[0][1] = 0 + dp[0][0] = 1`, `dp[1][0] = dp[0][0] + 0 = 1`, `dp[1][1] = dp[0][1] + dp[1][0] = 2`. The buggy function returns `2` paths out of a grid whose start is blocked. The correctly-ordered code checks the obstacle first, forces `dp[0][0] = 0`, and every downstream cell correctly comes out `0` too. **Why it fails:** `i==0 && j==0` and `grid[i][j]==1` are two independent conditions that can both be true on the same cell, and only one of the two branches can run (`continue` short-circuits the rest). Whichever check is written first wins the overlap — the base case has no way to know it's being asked to override an obstacle unless the obstacle check runs *first* and gets the chance to veto it. This isn't a boundary value that's merely off by one; it's a precedence question that the code's line order silently answers, whether or not anyone thought about it.

**What survives: obstacle check first, base case second** — the tutorial's own ordering, reproduced here since this dissection doesn't diverge from it:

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

- **An obstacle at the destination needs no special case, verified.** `grid = [[0,0],[0,1]]`: the obstacle check fires on `(1,1)` exactly like any other obstacle cell, correctly zeroing it regardless of it being the target — the same "no special-casing needed" shape as Assign Cookies' asymmetric supply or Unique Paths' single-row grid.
- **An obstacle spanning an entire row or column correctly zeroes everything past it, without an explicit "unreachable" flag.** `grid = [[0,0,0],[1,1,1],[0,0,0]]`: row 1 is entirely blocked, so `dp[1][*] = 0` for every cell in it, and row 2 reads only zeros as its "up" neighbor — `dp[2][j] = 0 + dp[2][j-1]`, which correctly stays `0` all the way across, since the only way to reach row 2 from row 0 is through the sealed row 1.

**Patterns surfaced:** P45 *(new, see below)* — an obstacle is an all-or-nothing gate, not a fixed penalty. P46 *(new, see below)* — the more restrictive condition has to be checked first when two conditions can match the same cell.

---

## Beat 3 — Minimum Path Sum: The Sentinel Has To Be The Identity Element For *This* Combine, Not Zero

> [LeetCode 64](https://leetcode.com/problems/minimum-path-sum/): each cell has a non-negative cost; moving only right/down, minimize the total cost from top-left to bottom-right. `grid = [[1,3,1],[1,5,1],[4,2,1]]` → `7`.

The recurrence swaps counting's `+` for optimization's `min`, and each cell adds its own cost: `f(i,j) = grid[i][j] + min(f(i-1,j), f(i,j-1))`. The tutorial's own code initializes the missing neighbor to `INF` rather than `0` — this beat exists to show exactly what goes wrong if that one constant is picked differently.

**Attempt 1 — initialize the missing "up" or "left" neighbor to `0`, the way the counting version's missing neighbor is `0`.** Unique Paths (Beat 1) and Unique Paths II (Beat 2) both correctly use `0` for a missing neighbor, because `0` is the identity element for `+` — adding it changes nothing. Carrying that same constant into the `min`-based recurrence looks like consistency, not a bug: it's literally the value that worked in the two closely related problems solved right before this one.

```go
// WRONG: missing neighbor defaults to 0, the identity for +, not for min
func minPathSumZeroSentinel(grid [][]int) int {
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
			up, left := 0, 0 // BUG: should be +INF, the identity for min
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

Counterexample (verified, traced cell by cell), `grid = [[1,3,1],[1,5,1],[4,2,1]]`: at `(0,1)`, the true "up" neighbor doesn't exist (row `-1` is off the grid), but the buggy sentinel offers `0` as if a free, zero-cost path arrives from above — `dp[0][1] = grid[0][1] + min(0, dp[0][0]=1) = 3 + 0 = 3`, when the only real path here is along the top row and should cost `3 + 1 = 4`. That fake free edge compounds at every subsequent cell along the top row and left column, and then propagates into the interior: the buggy table comes out `[[1,3,1],[1,6,2],[4,6,3]]`, returning `dp[2][2] = 3`. The correct table (verified independently, tracing the same recurrence with `up, left := INF, INF`) is `[[1,4,5],[2,7,6],[6,8,7]]`, returning `7`. **Why it fails:** `0` is the identity element for `+` — the operation Unique Paths actually performs — but it is not neutral for `min`; it's frequently *smaller* than every real path cost in the grid, so `min(0, realCost)` picks the fabricated missing edge over the actual only option, every single time a neighbor is legitimately absent. The sentinel has to be the identity for whichever combine operation this specific recurrence uses, not whichever one solved the previous, superficially similar problem.

**A second, more dramatic version of the same mistake, worth naming for what it reveals about how the bug can present:** a candidate who *does* remember "optimization problems need a large sentinel, not zero" but reaches for `-INF` instead of `+INF` — reasoning "sentinel = extreme value" without asking *which* extreme a `min` needs to be safely ignored — gets a much louder failure. `min(-INF, anything)` always returns `-INF`, so the very first cell missing a neighbor locks in an astronomically negative cost that then propagates through every downstream `min` untouched (adding a small non-negative `grid[i][j]` to a huge negative number stays huge and negative). The final answer comes out as a wildly negative number — self-flagging, since every cell cost is guaranteed non-negative by the problem's own constraints and a true minimum path sum can never be negative. Contrast this with the `0`-sentinel version above: that one is the dangerous case precisely because it produces a plausible-looking, merely-too-small positive integer, with nothing to signal that anything went wrong.

**What survives: `+INF` for both missing neighbors** — the tutorial's own code, reproduced here since this dissection doesn't diverge from it:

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

**Remaining implementation details:**

- **Sign-agnostic, verified.** The `min`-and-add recurrence never assumes `grid[i][j] >= 0` — it enumerates every right/down path implicitly through overlapping subproblems and takes the smallest, the same way it would if some cells were negative: `grid = [[1,-3,1],[1,1,1],[1,1,1]]` correctly routes through the `-3` cell (`dp` trace confirms the discount is taken whenever it lies on the reachable path). This is a different guarantee than a shortest-path algorithm that relies on a greedy relaxation order (Dijkstra) — this DP's correctness never assumed non-negative edges to begin with, so LeetCode's own `0 <= grid[i][j] <= 200` constraint is a fact about this specific problem's input, not a precondition the algorithm silently leans on.
- **The row-collapse sweep direction from Beat 1 carries over unchanged, and still matters here.** Space-optimizing to one row (`dp[j] = grid[i][j] + min(dp[j], dp[j-1])`) still needs a left-to-right sweep for the same reason as Unique Paths — `dp[j-1]` has to already be *this* row's freshly computed value, not last row's, when `dp[j]` reads it — the mechanism doesn't change just because `+` became `min`.

**Patterns surfaced:** P45 (new — see below) is the counting-vs-optimization-sentinel dissection this beat is really about; P6 (sign-agnostic proof, stated explicitly rather than assumed).

---

## New catalog entries

### P45 — A sentinel standing in for "no such neighbor/predecessor" must be the identity element for *this* combine operation, not zero and not merely "a large number of the wrong sign"

**The instinct:** reuse `0` as the value for a missing neighbor or an empty aggregate, because `0` reads as "nothing here yet" in ordinary arithmetic — or, once warned that optimization problems need something more extreme, reach for a large-magnitude constant without checking that its *sign* matches which extreme the specific `min`/`max` needs to safely lose.
**Why it fails:** a sentinel is only inert if it is the true identity element for the operation it's about to be combined with — `-∞` (or `math.MinInt`) for a running `max`/"nothing kept yet" frontier, `+∞` (or a large positive constant) for a running `min`. `0` is the identity for `+`, not for `min` or `max`; it silently participates as if it were a real, often *better-than-real* value the moment the missing neighbor is compared against actual costs, and a sentinel with the wrong sign for the specific comparison at hand doesn't merely fail to help — it can dominate the comparison outright, in a direction that's either quietly wrong or spectacularly, self-flaggingly wrong depending on which way it's wrong.
**Seen in:**
- Non-overlapping Intervals (`interval-scheduling-decision-audit.md`, section 5) — `end := 0` instead of `math.MinInt` as "nothing kept yet" for a `>=` frontier check: `[[-5,-2],[-1,3]]` (already non-overlapping, correct answer `0` removed) reports `2` removed, because both negative-start intervals fail `iv[0] >= 0` against a sentinel that was never a true "nothing kept yet" for this comparison.
- Minimum Path Sum (`decision-archaeology-dynamic-programming-grids.md`, Beat 3) — `up, left := 0, 0` instead of `INF` for a missing neighbor in a `min`-based recurrence: `grid=[[1,3,1],[1,5,1],[4,2,1]]` (correct answer `7`) reports `3`, because the fabricated `0`-cost edge from a nonexistent neighbor wins every `min` it's offered into. The same beat also traces the opposite-sign mistake, `-INF` instead of `+INF`: `min` locks onto the sentinel forever and the final answer comes out wildly, impossibly negative — self-flagging, unlike the `0` version, which stays a plausible (merely wrong) positive number.
**The tell:** before picking a sentinel, name the exact operation it will be combined with and ask "is this value guaranteed to lose every comparison it's honestly supposed to lose?" `0` passes that test for `+`; it fails it for `min` or `max` the moment any real value could be smaller (for `min`) or the frontier needs to start unbeatably low (for `max`). And a large-magnitude constant only helps if its *sign* is the one this specific comparison needs to always lose.

### P46 — When two conditions can both match the same state, the more restrictive one must be checked first

**The instinct:** order a chain of `if`/`continue` checks in whichever sequence feels most natural to state the problem in — the foundational case (the start, the base condition) first, since it's the anchor everything else builds from, with a special-case override checked afterward.
**Why it fails:** when two conditions are not mutually exclusive — a cell can be both "the starting cell" and "an obstacle" — only one branch runs, because the first match's `continue`/`return` skips every check after it. Writing the foundational check first silently assumes the override case can never also be true; the moment it can, the override never gets a chance to fire, and the foundational branch answers a question ("is this the start?") the override was supposed to be allowed to overrule ("...but is it blocked?").
**Seen in:** Unique Paths II (`decision-archaeology-dynamic-programming-grids.md`, Beat 2) — checking `i==0 && j==0` before `grid[i][j]==1`: on `grid=[[1,0],[0,0]]` (start cell blocked, correct answer `0` paths), the base-case branch fires first, sets `dp[0][0]=1`, and the obstacle is never consulted — the buggy function reports `2` paths through a start it never noticed was sealed.
**The tell:** before ordering a chain of early-exit checks, ask "can more than one of these conditions be true on the same input at once — and if so, which one is supposed to win?" The one that's supposed to win (the veto, the override, the more restrictive rule) has to be checked first; checking the more general or foundational case first only works when the conditions are already known to be mutually exclusive.

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-graphs.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-dynamic-programming-lis.md`, `decision-archaeology-dynamic-programming-subsequences.md`, `decision-archaeology-dynamic-programming-stocks.md`, `decision-archaeology-priority-queue.md`, `stack-queue-decision-archaeology.md`, and this note grow to cover more of the tutorial. When a new variant's wrong turn doesn't fit any entry above, that's the signal to write `P47`.
