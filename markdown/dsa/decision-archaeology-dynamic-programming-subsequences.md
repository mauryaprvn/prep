# Decision Archaeology: Dynamic Programming — Subsequences / Knapsack

Companion to `dynamic-programming.md` (the four-step pipeline: recursion → memoization → tabulation → space optimization) and `dynamic-programming-subsequences.md` (Subset Sum, Partition Equal Subset Sum, 0/1 Knapsack, Coin Change, Coin Change 2). Those notes teach the accepted recurrence for each problem. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-two-pointers.md`, and `decision-archaeology-graphs.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code — reproduced in Python for speed, cell-by-cell, and cross-checked against brute-force enumeration over every subset/combination — not eyeballed. The tutorial's Go is the target language; the wrong turns translate line for line.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which piece of the `(index, capacity)` recurrence the wrong turn touches.
2. Play the candidate — write the version that looks like the most natural reading of the problem, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted recurrence is the only thing left standing.
5. Once the recurrence is right, stress-test the *implementation* — the loop-direction detail this family is famous for, boundaries, and domain assumptions the problem's own constraints happen to guarantee.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — "It Fits" Is Not "It's Part Of A Solution": Subset Sum

Given non-negative `nums` and a `target`, decide whether some subset sums exactly to `target`.

**Attempt 1 — sort descending, take an item the instant it still fits under the remaining target.** The problem statement is phrased as a yes/no test on a single number (`target`), so the intuitive move is to spend the biggest amounts of "target budget" first and see if you land on exactly zero — the same instinct that makes change-making with coins feel greedy. It never occurs to a candidate mid-instinct that "fits right now" and "is part of *some* exact-sum subset" are different questions, because on most small hand-traced examples they happen to coincide.

```go
// WRONG: greedily takes any item that still fits under the shrinking remainder
func subsetSumGreedyFit(nums []int, target int) bool {
	sort.Sort(sort.Reverse(sort.IntSlice(nums)))
	remaining := target
	for _, x := range nums {
		if x <= remaining {
			remaining -= x
		}
	}
	return remaining == 0
}
```

Counterexample (verified): `nums = [5, 4, 4]`, `target = 8`. Sorted descending: `5, 4, 4`. `5 <= 8` so it's taken, leaving `remaining = 3`; the next `4 > 3` is skipped, the following `4 > 3` is also skipped; the walk ends with `remaining = 3 ≠ 0`, reporting **no subset exists**. But `{4, 4}` sums to exactly `8` — the true answer, confirmed by enumerating all eight subsets of a 3-element array, is **true**. **Why the instinct is wrong:** taking the `5` is locally justified (it fits) but permanently forecloses the only combination that actually reaches `8`, because nothing in "does this fit" ever asks "does *skipping* this free up a combination that fits exactly." Subset Sum has no ordering of the items — by size, by any other intrinsic field — for which a single greedy walk provably never needs to reconsider an earlier choice; every counterexample search that tries to fix the sort key just moves the failure to a different input.

**What survives: `f(i, t) = f(i-1, t) OR f(i-1, t - nums[i])`**, the tutorial's take/skip recurrence — every item's fate (in or out) is explored, and a wrong branch simply contributes `false` without blocking the other branch from being tried.

**Remaining implementation details:**

- **The state's second dimension only works because the domain is non-negative — say so, don't assume it.** `t` is used directly as a table column and as a subtraction that must stay `≥ 0` to stay a valid index; the tutorial states `nums` are non-negative for exactly this reason. Feed the identical recurrence a negative element and two things break at once: `nums[i] <= t` no longer means "this item doesn't overshoot" (a negative item never overshoots, so it's *always* eligible to take, changing what the guard is even for), and a chain of negative-then-positive items can drive an intermediate running sum below `0` or above `target` in ways a `[0, target]`-sized table was never built to represent. Nothing about the take/skip *logic* requires non-negativity — only the choice to store the state as an array index does — which is worth stating explicitly rather than silently inheriting from every worked example happening to use positive integers.
- **Ties are safe, but not for the reason `nums[j] < nums[i]` DP ranking usually gives (P1).** Two equal-valued items in `nums` are fully interchangeable for Subset Sum specifically because the recurrence never asks "is item `i` distinguishable from item `j`," only "is there any way to hit `t`" — a boolean OR over indices is blind to which particular index supplied a given value. This is a weaker, easier-to-satisfy safety property than a sort's tie-break (P7): it holds here even without checking permutations, because indices never appear in the output at all.

**Patterns surfaced:** P9 (Subset Sum has no exchange argument at any sort key — the same "some problems just aren't greedy, at any key" shape as Coin Change's `{1,3,4}` counterexample, confirmed here on a different member of the same DP family). P6 (the array-index encoding of `t` is a silent non-negativity assumption, not a fact about the take/skip *logic* itself).

---

## Beat 2 — An Aggregate Check Is Necessary, Not Sufficient: Partition Equal Subset Sum

Can `nums` be split into two subsets with equal sums?

**Attempt 1 — "if the total is even, some equal split must exist."** The problem's headline condition — an odd total can never split evenly — is true, cheap to check, and feels like it should be the *whole* answer once you've spotted it: "the total divides in half" reads as if it settles "the elements divide into two groups that reach that half," when really it only rules out the one case where a split is provably impossible.

```go
// WRONG: treats the necessary parity check as if it were sufficient
func canPartitionEvenTotalOnly(nums []int) bool {
	total := 0
	for _, x := range nums {
		total += x
	}
	return total%2 == 0 // never actually checks that a subset reaches total/2
}
```

Counterexample (verified): `nums = [2, 2, 3, 5]`. Total is `12` — even, so the shortcut reports `true`. But every one of the 16 subsets of this array was enumerated by hand: the possible sums are `{0, 2, 3, 4, 5, 7, 8, 9, 10, 12}` — `6` (half of `12`) is never among them, so **no equal partition exists**, and the true answer is `false`. **Why it fails:** parity is a property of the *sum of everything*; it says nothing about how that sum is distributed across the specific values available. Reaching exactly `total/2` from a particular multiset is a combinatorial fact that has to be checked, not inferred from a divisibility test on the aggregate.

**What survives: reduce to Subset Sum on `total/2`, and actually run it** — `total % 2 == 0 && subsetSum(nums, total/2)`, the tutorial's pure reduction. The parity check stays, but only as a cheap early exit for the one case it *does* fully decide; it never substitutes for the subset search on the cases it lets through.

**Remaining implementation details:**

- **The reduction is only correct because splitting into two equal halves is exactly "one half sums to `total/2` and the other is whatever's left."** That's true by definition here (anything not in the chosen subset is automatically in the other one, and if one half is `total/2` the remainder must be too), so no extra bookkeeping is needed to confirm the *second* half — a fact worth stating once rather than re-verifying by hand each time the pattern reappears (subset-difference and "assign ± to hit a target" reduce the same way).

**Patterns surfaced:** P17 (a necessary aggregate condition — the total's parity — mistaken for a sufficient one; the same shape as Capacity to Ship Packages Within D Days checking `cap * days >= totalWeight` and calling it feasible, now on a partition test instead of a scheduling one).

---

## Beat 3 — Two Ways The Classic Greedy Betrays 0/1: Knapsack

Items have `weight[i]` and `value[i]`; a bag holds capacity `W`; each item is used at most once. Maximize value.

**Attempt 1 — rank items by value-per-weight, fill the bag richest-density-first.** This isn't a naive guess — it's the textbook-correct algorithm for the *fractional* version of this exact problem (Fractional Knapsack: you may take any fraction of an item), where sorting by density and greedily filling remaining capacity is a proven optimum. The 0/1 problem statement looks close enough — same items, same weights, same values, same capacity — that reaching for the same ranking feels like reusing a known-good tool, not inventing a new one.

```go
// WRONG: correct for the fractional relaxation, not for 0/1
func knapsackGreedyDensity(weight, value []int, W int) int {
	n := len(weight)
	idx := make([]int, n)
	for i := range idx {
		idx[i] = i
	}
	sort.Slice(idx, func(a, b int) bool {
		return float64(value[idx[a]])/float64(weight[idx[a]]) >
			float64(value[idx[b]])/float64(weight[idx[b]])
	})
	total, remaining := 0, W
	for _, i := range idx {
		if weight[i] <= remaining {
			total += value[i]
			remaining -= weight[i]
		}
	}
	return total
}
```

Counterexample (verified — the textbook 0/1-vs-fractional split case): `weight = [10, 20, 30]`, `value = [60, 100, 120]`, `W = 50`. Densities are `6, 5, 4` — item 0 ranks highest. Greedy takes item 0 (`w=10, v=60`, remaining `40`), then item 1 (`w=20, v=100`, remaining `20`), then item 2 needs `30 > 20` and is skipped: total `160`. The true 0/1 optimum, confirmed by brute force over all 8 subsets, is **220** — items 1 and 2 together (`w=20+30=50`, `v=100+120=220`), which never even considers item 0. **Why it fails, precisely:** the fractional proof depends on being able to trade an arbitrary sliver of one item for a sliver of another to exactly fill leftover capacity — that's what lets "highest density first" be provably optimal there. Once items are atomic, that trade is unavailable: item 0's `10` units of capacity are gone the moment it's taken, and there is no way to later "give back" `10` units to make room for a higher-*total*-value combination that simply doesn't include it. The ranking key (density) isn't measuring the wrong thing — it's measuring the right thing for a version of the problem this one no longer is.

**What survives: `f(i, w) = max(f(i-1, w), value[i] + f(i-1, w - weight[i]))`**, the take/skip recurrence — every subset of items is implicitly explored, so a combination that excludes the single highest-density item is still reachable.

**Attempt 2 — right recurrence, wrong sweep direction on the space-optimized array.** Once the 2-D table is accepted and collapsed to one row (`dp[w]`, dropping the item dimension), a very easy default is to fill the array the way arrays "normally" get filled — left to right, low capacity to high — because that's the direction almost every other 1-D DP in the tutorial sweeps.

```go
// WRONG: low -> high lets the current item's own update feed back into itself
func knapsackWrongDirection(weight, value []int, W int) int {
	dp := make([]int, W+1)
	for i := 0; i < len(weight); i++ {
		for w := weight[i]; w <= W; w++ { // BUG: should be W down to weight[i]
			dp[w] = max(dp[w], value[i]+dp[w-weight[i]])
		}
	}
	return dp[W]
}
```

Counterexample (verified, traced cell by cell): `weight = [5, 1]`, `value = [5, 2]`, `W = 10`. Correct high-to-low sweep: after item 0, `dp = [0,0,0,0,0,5,5,5,5,5,5]`; after item 1, `dp = [0,2,2,2,2,5,7,7,7,7,7]` — `dp[10] = 7` (both items, weight `6`, the only way to use item 0 at all inside `W=10`). Buggy low-to-high sweep: after item 0, `dp[10]` is already `10` — the update at `w=10` read `dp[5]`, which the *same pass* had just set to `5` moments earlier, so item 0 gets folded into its own capacity twice. After item 1, that compounds further to `dp[10] = 20`. `20` is not just wrong, it is not even a valid answer: no subset of two items can reach value `20` (the maximum possible, taking both, is `7`). **Why it fails:** low-to-high means `dp[w - weight[i]]`, read while filling `dp[w]`, may already reflect item `i` itself if a smaller `w` in the same row was processed earlier in the same pass — the exact "carried state means something different now" trap. High-to-low guarantees every read this pass still holds the *previous item's* table, because every index below the one being written hasn't been touched yet this pass.

**Remaining implementation details:**

- **The direction is the entire 0/1-vs-unbounded knob.** Nothing else about the recurrence changes between "each item once" and "each item unlimited times" in the single-array form — see Beat 4 for the mirror-image version of this same mistake on Coin Change, where the *opposite* direction is the one that's wrong.
- **Ties are safe.** Two items with identical `(weight, value)` are fully interchangeable to this recurrence — swapping their processing order changes nothing in any cell, since the recurrence only ever asks "is there a combination reaching this value," never "which specific item supplied it."

**Patterns surfaced:** P3 (a loop direction carried over from every earlier note's convention, without re-deriving what "sweep left to right" implies once the update rule can read a cell the same pass already wrote — the mirror image of Coin Change's Beat 4b, where the *opposite* direction is the trap). New pattern **P40** below — a greedy proof that only holds under a continuous/fractional relaxation of the problem does not survive the jump to an atomic, indivisible domain, even though the sort key itself is not "wrong" by any of the usual tells.

---

## Beat 4 — Reuse Is An Index Decision, Not An Implementation Detail: Coin Change

Given denominations with unlimited supply and an `amount`, return the fewest coins summing to `amount`, or `-1`.

**Attempt 1 — translate "take or skip" from 0/1 Knapsack verbatim, recursing to `i-1` on both branches.** Every problem so far in this family recurses to `i-1` the instant an item is taken — that's the one constant across Subset Sum, Partition, and Knapsack. Carrying that same move into Coin Change reads as consistency, not as a bug, especially right after having just internalized "take moves to `i-1`" as the family's shared rule.

```go
// WRONG: take recurses to i-1, silently forbidding a coin from being reused
func coinChangeAccidental01(coins []int, amount int) int {
	n := len(coins)
	dp := make([][]int, n)
	for i := range dp {
		dp[i] = make([]int, amount+1)
		for a := range dp[i] {
			dp[i][a] = INF
		}
	}
	dp[0][0] = 0
	if coins[0] <= amount {
		dp[0][coins[0]] = 1
	}
	for i := 1; i < n; i++ {
		for a := 0; a <= amount; a++ {
			skip := dp[i-1][a]
			take := INF
			if coins[i] <= a && dp[i-1][a-coins[i]] < INF {
				take = 1 + dp[i-1][a-coins[i]] // BUG: should stay on row i
			}
			dp[i][a] = min(skip, take)
		}
	}
	if dp[n-1][amount] < INF {
		return dp[n-1][amount]
	}
	return -1
}
```

Counterexample (verified): `coins = [1, 2, 5]`, `amount = 11`. The true unbounded answer is `3` (`5 + 5 + 1`). Forcing `take` to recurse on `i-1` restricts every coin to being used **at most once**, exactly as if this were 0/1 Knapsack over coin values — and the largest sum reachable using each of `1, 2, 5` a single time is `1+2+5=8`, strictly less than `11`. No combination of "use each coin 0 or 1 times" can ever reach `11`, so the accidental-0/1 version reports `-1` — impossible — when the true answer is a perfectly ordinary `3`. **Why it fails:** the single line `f(i, a-coins[i])` vs. `f(i-1, a-coins[i])` *is* the entire difference between "this coin is reusable" and "this coin is spent." It's not a stylistic echo of the Knapsack recurrence to copy — it's the one place the reusability constraint lives, and copying it verbatim deletes that constraint the same way House Robber's `dp[i-1]`-instead-of-`dp[i-2]` slip deletes the adjacency constraint (P21).

**What survives: `f(i, a) = min(f(i-1, a), 1 + f(i, a - coins[i]))`**, staying on row `i` in the take branch — the tutorial's recurrence — so a coin already used can be used again in the very next recursive call.

**Attempt 2 — right recurrence, wrong sweep direction on the space-optimized array (the mirror image of Beat 3's Attempt 2).** Once the 2-D table collapses to one row, a candidate who has *just* internalized "0/1 needs high-to-low" from Knapsack (Beat 3) may apply the same direction here out of freshly-learned habit, rather than re-deriving that Coin Change is the *unbounded* case and needs the opposite sweep.

```go
// WRONG: high -> low denies a coin the chance to reuse itself within its own pass
func coinChangeWrongDirection(coins []int, amount int) int {
	dp := make([]int, amount+1)
	for a := 1; a <= amount; a++ {
		dp[a] = INF
	}
	for _, c := range coins {
		for a := amount; a >= c; a-- { // BUG: should be c up to amount
			if dp[a-c]+1 < dp[a] {
				dp[a] = dp[a-c] + 1
			}
		}
	}
	if dp[amount] >= INF {
		return -1
	}
	return dp[amount]
}
```

Counterexample (verified, traced cell by cell): `coins = [3, 6, 9]`, `amount = 18`. Correct low-to-high: after coin `3`, `dp[18] = 6` (six `3`s); after coin `6`, `dp[18] = 3` (three `6`s); after coin `9`, `dp[18] = 2` (`9+9`) — final answer `2`. Buggy high-to-low: after coin `3`, only `dp[3] = 1` gets filled — sweeping `18` down to `3`, every read `dp[a-3]` lands on a cell this same pass hasn't reached yet (it's still `INF`), so coin `3` can only ever combine with itself once, at the one position (`a=3`) that reads the untouched base case `dp[0]=0`. Continuing: after coin `6`, `dp[18]` stays unreached; after coin `9`, `dp[18] = 3` (via `dp[9]=1 (from coin 3+... )` chains that never got the full benefit of repeated `3`s or `6`s). The final buggy answer is `3`, one coin worse than the true `2`. **Why it fails:** low-to-high is what lets `dp[a-c]`, read while filling `dp[a]`, already reflect an *earlier, larger-index-but-smaller-amount* use of the very same coin `c` within this same pass — that self-feeding is exactly what "unlimited supply" requires. Sweeping high-to-low removes it, and — just like Beat 4's Attempt 1 — quietly turns each coin into a one-time-use resource, just reached through the array direction instead of the recursion's index.

**Remaining implementation details:**

- **`amount = 0` is a base case, not a special case to bolt on.** `dp[0] = 0` (zero coins needed) has to be seeded before the sweep runs, exactly the same "seed the base case first" step the hub note drills for every DP — skipping it makes every reachable amount look one coin more expensive than it is, since nothing would ever bottom out at `0`.
- **Domain — a `0`-valued coin is silently fine in the bottom-up form and silently catastrophic in the naive top-down form of the identical recurrence**, echoing the exact split `pitfall-patterns.md`'s `P6` entry for this problem already documents for the greedy write-up: worth re-checking here since this family's *DP* version inherits the same fact, not just the greedy one.

**Patterns surfaced:** P21 (the recursion's dimension — stay on `i` vs. drop to `i-1` — is the reusability constraint itself, not a copy-paste detail, extending the existing House Robber entry to a "does this get reused" constraint instead of an "is this adjacent" one). P3 (the sweep-direction flip, now confirmed failing in *both* directions depending on which problem it's borrowed into — Knapsack needs high-to-low, Coin Change needs low-to-high, and assuming either one carries over from the other loses the one bit of information the direction encodes).

---

## Beat 5 — The Loop Nesting Order Is Part Of The Problem Statement: Coin Change 2

Count the number of distinct **combinations** of coins (unlimited supply) that sum to `amount`.

**Attempt 1 — put the amount loop outside, coins inside, because that's how every earlier tabulation in this note is shaped.** Every DP so far fills a table indexed by "the thing you're solving for" in the outer loop and sweeps the available choices inside it — `for a := range amounts { for c := range coins { ... } }` looks like the same convention Subset Sum, Knapsack, and Coin Change (min) all followed (outer = the parameter being computed cell by cell, inner = the transition source). Nothing about the code *shape* signals that this problem is the one place in the family where that convention silently changes what's being counted.

```go
// WRONG: amount outer, coins inner — counts ordered sequences, not combinations
func changeWrongLoopOrder(amount int, coins []int) int {
	dp := make([]int, amount+1)
	dp[0] = 1
	for a := 1; a <= amount; a++ {
		for _, c := range coins {
			if c <= a {
				dp[a] += dp[a-c]
			}
		}
	}
	return dp[amount]
}
```

Counterexample (verified, traced cell by cell): `coins = [1, 2]`, `amount = 3`. The true number of *combinations* (order doesn't matter) is `2`: `{1,1,1}` and `{1,2}`. Tracing the amount-outer version: `dp[1] = dp[0] (via 1) = 1`; `dp[2] = dp[1] (via 1) + dp[0] (via 2) = 1 + 1 = 2`; `dp[3] = dp[2] (via 1) + dp[1] (via 2) = 2 + 1 = 3`. The reported count is `3`, not `2` — it separately counts `[1,2]` and `[2,1]` as the coins arrive in a different order, even though both spend the identical multiset of coins. **Why it fails:** with coins as the inner loop, `dp[a]` accumulates a contribution *every time* the outer amount-loop visits it, once per coin, with no memory of which coin was used to reach `dp[a-c]` on a previous outer iteration — so a path that uses `1` then `2` and a path that uses `2` then `1` are treated as genuinely different micro-decisions instead of the same set of coins spent in a different order. That's not a bug in the arithmetic; it's a correct answer to a *different, related* problem (LeetCode 377, Combination Sum IV, which explicitly wants ordered sequences).

**What survives: coins outer, amount inner** — `for _, c := range coins { for a := c; a <= amount; a++ { dp[a] += dp[a-c] } }`, the tutorial's version. With the coin loop outermost, by the time coin `c`'s pass runs, `dp[a-c]` already reflects every way to build `a-c` using **only coins already fully processed** (`c` and everything before it in the fixed outer order) — so every combination gets counted exactly once, at the position determined by the *last* coin denomination it uses in that fixed order, never once per arrival order.

**Remaining implementation details:**

- **This is not a boundary or an off-by-one — it's the loop nesting order encoding which combinatorial object is being counted.** Every other "wrong direction" bug in this note (Beats 3 and 4) still computes an answer to the *same* stated problem, just a wrong number. Swapping these two loops computes a *correct* answer to a *different* problem that happens to share a name and a `dp` array shape — worth stating explicitly, because "my code runs and returns a plausible integer" gives zero signal that the wrong thing is being counted.
- **Sanity check before trusting either order: hand-count a tiny case.** `coins=[1,2], amount=3` is small enough to enumerate by hand in under a minute (as above) and immediately separates the two loop orders — a candidate under time pressure who cannot re-derive *why* the order matters can still catch this by testing it.

**Patterns surfaced:** New pattern **P41** below — the nesting order of a DP's two loops is not an implementation detail free to reorder; when the transition can revisit the same "row" multiple times per outer step, the two orders answer genuinely different questions, not the same question with different intermediate states.

---

## New catalog entries

### P40 — A continuous-relaxation greedy proof does not survive an atomic (0/1) domain

**The instinct:** apply a greedy ranking that is provably optimal for a *fractional* or *continuous* version of a problem — take any portion of any item, in ranked order — to the discrete version that only superficially looks like the same problem, because the ranking still reads as "obviously the right thing to prioritize."
**Why it fails:** the fractional proof's exchange argument depends on being able to trade an arbitrary sliver of one item for a sliver of another to exactly close any leftover gap. An atomic domain removes that trade entirely — once an item is taken, its capacity is spent in one indivisible chunk, and there may be no way to later prefer a different, non-overlapping combination without first *not* taking the top-ranked item at all. The ranking key isn't measuring the wrong quantity; it's measuring the right quantity for a relaxation of the problem that no longer exists once items can't be split.
**Seen in:** 0/1 Knapsack — ranking by value-per-weight (the correct rule for Fractional Knapsack) and filling greedily: `weight=[10,20,30], value=[60,100,120], W=50` scores `160` (items ranked 0 then 1) under greedy density, versus the true 0/1 optimum `220` (items 1 and 2 together), found only by trying combinations that skip the single highest-density item outright.
**The tell:** ask "does this greedy's proof rely on being able to split an item to use up leftover capacity exactly?" If yes, and the problem forbids splitting, the ranking is solving the wrong (relaxed) version of the problem — reach for take/skip DP instead. (One instance so far; general enough — any problem that has a well-known fractional/continuous sibling with a clean greedy proof is a candidate — to expect a second sighting rather than fold it into an existing entry.)

### P41 — A DP's loop nesting order can encode *which* combinatorial object is being counted, not just an optimization

**The instinct:** treat which of two nested loops goes outermost as a free implementation choice — pick whichever nesting matches the convention every earlier problem in the series used (outer loop = the parameter being computed, inner loop = the available transitions).
**Why it fails:** when the inner loop's choices can be revisited multiple times as the outer loop advances (an unbounded/repeatable resource), the two nesting orders correspond to two different objects: "iterate the resource outermost" counts each *unordered* combination exactly once (by the last resource it uses, in a fixed outer order), while "iterate the target outermost" recomputes contributions once per resource at every position, which counts every *ordering* of the same combination separately. Both loops terminate, both produce a plausible-looking integer, and nothing about running the code signals that they answer different questions.
**Seen in:** Coin Change 2 — `coins=[1,2], amount=3`: coin-outer (combinations) correctly reports `2` (`{1,1,1}`, `{1,2}`); amount-outer (permutations) reports `3`, additionally counting the coin sequence `[2,1]` as distinct from `[1,2]` — a correct answer to Combination Sum IV, not to this problem.
**The tell:** ask "if the same set of choices can be reached in more than one order, does my loop structure let the outer index re-encounter a choice it's already accounted for at a smaller value?" If swapping the two loops changes *what* is being counted rather than merely the order cells are filled in, the nesting isn't free to pick by convention — derive it from whether the problem wants ordered or unordered results.

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-dynamic-programming-1d.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-graphs.md`, `stack-queue-decision-archaeology.md`, `decision-archaeology-dynamic-programming-lis.md`, and `decision-archaeology-dynamic-programming-subsequences.md` grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P42`.
