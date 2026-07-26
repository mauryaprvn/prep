# Decision Archaeology: Binary Search, Fork By Fork

Companion to `binary-search.md`. That note teaches the templates and states, correctly, that "once a problem is phrased as `F F F T T T`, the code is almost mechanical." This note is about the part that isn't mechanical: every template has three or four knobs — what `mid` is compared against, which direction one character in the predicate points, whether the search bounds themselves encode an assumption the predicate quietly depends on, which way a comparison flips, which `mid` rounding pairs with which assignment — and each knob is a place a candidate can turn the wrong way while the code still compiles, still terminates, and still returns a number that looks plausible. Binary search bugs are unusually dangerous for exactly this reason: unlike a crash, a wrong boundary or a wrong anchor rarely errors out. It just returns the wrong index, or the wrong capacity, or index `0` when the true answer is `15` — and nothing about the output looks alarming on its own.

The wrong turns below are not a checklist, for the same reason `decision-archaeology.md` says its own aren't one: there is no complete list of ways a candidate can turn a binary search knob the wrong way, and there never will be. What's worth keeping is the reusable shape underneath a wrong turn once it has shown up more than once. Every beat below ends by naming the pattern(s) it surfaced, tagged `P#` against `pitfall-patterns.md` — the same append-only catalog `decision-archaeology.md` and `decision-archaeology-monotonic-stack-queue.md` feed. Two patterns below are new to that catalog (`P16`, `P17`); the rest are binary search wearing a shape the catalog already had a name for.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which of `binary-search.md`'s search-space shapes it is (index, value range, or function domain) — that's usually the first real decision, and getting it right doesn't yet mean the rest is safe.
2. Play the candidate — write the *first* thing that feels natural, and say why it's tempting. A frozen "first element" anchor, or a sum-based feasibility check, aren't dumb mistakes; they're the most literal reading of the problem in front of you.
3. Break the attempt with a concrete, verified counterexample — an actual input, traced through the actual (buggy) code, with the actual wrong answer it produces. Every counterexample in this note was run, not eyeballed; several were run against Python re-implementations of the exact Go logic to confirm the trace before it went in this file.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the idea is right, stress-test the *implementation* for boundary and domain mistakes that survive even after the algorithm itself is correct.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — The Anchor Fork: What Does `mid` Actually Get Compared Against?

### Find Minimum in Rotated Sorted Array ([LeetCode 153](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array/))

A sorted array of distinct integers, rotated at some unknown pivot. Find the minimum in `O(log n)`.

**Attempt 1 — compare `mid` against the current window's own left edge, `nums[lo]`.** The array is "supposed to be" ascending from `lo` to `hi`; the most literal way to ask "has the rotation cliff already happened inside this window?" is to check whether `nums[mid]` is still above wherever the window currently starts. It feels principled — `lo` is right there, tracking the window, so comparing against it feels like using live information instead of a stale one.

```go
// WRONG: anchors against the shrinking left edge instead of the fixed low-run marker
func findMinWrongAnchor(nums []int) int {
	lo, hi := 0, len(nums)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] > nums[lo] {
			lo = mid + 1
		} else {
			hi = mid
		}
	}
	return nums[lo]
}
```

Counterexample (verified): `[4,5,6,7,0,1,2]`. `lo=0,hi=6,mid=3`: `nums[3]=7 > nums[0]=4` → true → `lo=4`. `lo=4,hi=6,mid=5`: `nums[5]=1 > nums[4]=0` → true → `lo=6`. Loop ends, returns `nums[6]=2`. The true minimum is `0`. A second, sharper counterexample: an **unrotated** array `[1,2,3,4,5]` returns `4` (value `5`) instead of `1` — the algorithm fails even when there's no rotation to reason about at all. **Why the instinct is wrong:** `nums[lo]` is not a fixed reference — it moves every time the loop reassigns `lo`, and once it has moved past the actual rotation point, "is `mid` above the *current* `lo`" stops meaning "is `mid` in the high run" and starts meaning nothing in particular. The comparison only ever answers the question at the very first iteration; every iteration after that, the anchor itself has silently become part of the region under investigation.

**Attempt 2 — freeze the anchor instead of letting it shrink: compare against `nums[0]`, captured once.** If the bug in Attempt 1 is that the anchor moves, the fix looks obvious: don't let it move. Save `nums[0]` before the loop starts and compare every `mid` against that fixed value instead.

```go
// WRONG: anchors against a frozen snapshot of the original first element
func findMinFrozenAnchor(nums []int) int {
	lo, hi, first := 0, len(nums)-1, nums[0]
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] >= first {
			lo = mid + 1
		} else {
			hi = mid
		}
	}
	return nums[lo]
}
```

Counterexample (verified): `[1,2,3,4,5]` (unrotated). `first = 1`. Since the array is ascending and `1` is already its own minimum, `nums[mid] >= first` is true for every `mid` in the loop — the `hi = mid` branch never fires even once. `lo` marches all the way to `4`, and the function returns `nums[4] = 5`, the *maximum*, not the minimum. **Why freezing doesn't fix it:** the bug in Attempt 1 was never really "the anchor moves" — it was "the anchor isn't the one value in the array with a provable relationship to which half `mid` is in." `nums[0]` doesn't have that property either: on an unrotated array it's the global minimum, which makes every other element look like it belongs in "the high run" by this test, permanently, and the window never shrinks from the top.

**What survives: anchor against `nums[hi]`, which is genuinely special.** In a right-rotated ascending array (or an unrotated one, which is just a rotation by zero), the element at `hi` always belongs to the *low* run — it's either the tail of the pre-rotation array, or, if unrotated, the array's own maximum sitting at the end where it always was. That single fact is what makes the comparison mean something at every iteration, not just the first one:

```go
func findMin(nums []int) int {
	lo, hi := 0, len(nums)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] > nums[hi] { // mid is in the high run; the cliff (and the min) is to the right
			lo = mid + 1
		} else { // mid is in the low run; min is here or further left
			hi = mid
		}
	}
	return nums[lo]
}
```

**One-line proof:** because `nums[hi]` always belongs to the low run, `nums[mid] > nums[hi]` can only be true when `mid` itself is in the high run — so the comparison correctly classifies `mid` on *every* iteration, not just while the window happens to still contain index `0`.

**Remaining implementation details:**

- **`>` vs `>=` is moot here, but only because the problem guarantees distinct values.** Since LC 153 promises no duplicates, `nums[mid] > nums[hi]` and `nums[mid] >= nums[hi]` are logically identical — `mid` can never equal `hi` in a way that makes the two diverge while `lo < hi`. That equivalence breaks the instant duplicates are allowed (LC 154): `nums[lo] == nums[mid] == nums[hi]` makes it genuinely impossible to tell which run `mid` is in from this comparison alone, and the fix (`binary-search.md` section 9) is to shrink `hi` by one and try again, degrading the worst case to `O(n)`. The lesson isn't "the operator doesn't matter" — it's "restate whether it matters *for this problem's stated domain*," the same discipline `pitfall-patterns.md` P5 names for interval boundaries.
- **Single-element array.** `lo == hi == 0` immediately, the loop body never runs, and `nums[0]` is trivially both the only candidate and the answer.
- **Fully unrotated array is not a special case.** The accepted solution needs no branch for "what if it wasn't actually rotated" — `nums[hi]` is still valid as "belongs to the low run" (the whole array is one run), and the loop correctly walks `hi` down to index `0`. This is worth stating explicitly rather than assuming a rotation must exist for the algorithm to make sense, since Attempt 1 and Attempt 2 above both *fail specifically* on the unrotated case.

**Patterns surfaced:** P16 (new — see `pitfall-patterns.md`: the anchor a comparison needs is the one with a *provable, iteration-invariant* relationship to the region being tested, not merely a nearby or convenient value).

---

## Beat 2 — The Predicate Fork: Two Different Boundaries Need Two Different Questions

### Find First and Last Position of Element in Sorted Array ([LeetCode 34](https://leetcode.com/problems/find-first-and-last-position-of-element-in-sorted-array/))

Sorted array with duplicates; return `[first, last]` index of `target`, or `[-1, -1]`.

**Attempt 1 — find the first occurrence correctly, then reuse the exact same predicate to "find the last one too."** Once `lowerBound(nums, x -> x >= target)` correctly locates the first occurrence, it's tempting to treat "find the last occurrence" as the same kind of search and just run it again — after all, it's still a boundary search over the same array with the same target.

```go
// WRONG: last-occurrence search reuses first-occurrence's predicate verbatim
func searchRangeReusedPredicate(nums []int, target int) []int {
	first := lowerBound(0, len(nums), func(i int) bool { return nums[i] >= target })
	if first == len(nums) || nums[first] != target {
		return []int{-1, -1}
	}
	last := lowerBound(0, len(nums), func(i int) bool { return nums[i] >= target }) // same predicate!
	return []int{first, last}
}
```

Counterexample (verified): `nums = [5,7,7,8,8,10]`, `target = 8`. Both calls to `lowerBound` with `>= target` return the same index, `3` — because it's a deterministic function of the same array and the same predicate, calling it twice can never produce two different answers. Result: `[3, 3]`, silently reporting one `8` instead of the correct two. **Why the instinct is wrong:** "first" and "last" are not the same kind of boundary pointed at from opposite ends — they're boundaries between *different* pairs of regions (`< target` vs `>= target` for the first; `<= target` vs `> target` for the last). Copying the predicate carries over the *mechanism* (binary search a monotone boundary) without carrying over the fact that the boundary itself has to be redefined.

**Attempt 2 — fix the predicate, but forget that its result needs translating back.** With the correct insight that "last occurrence" needs the boundary `> target`, the natural next line of code returns exactly what that search finds.

```go
// WRONG: correct predicate, but returns the boundary index itself instead of one before it
func searchRangeForgotTranslation(nums []int, target int) []int {
	first := lowerBound(0, len(nums), func(i int) bool { return nums[i] >= target })
	if first == len(nums) || nums[first] != target {
		return []int{-1, -1}
	}
	last := lowerBound(0, len(nums), func(i int) bool { return nums[i] > target }) // forgot the "- 1"
	return []int{first, last}
}
```

Counterexample (verified): same array, `nums = [5,7,7,8,8,10]`, `target = 8`. `lowerBound(x -> x > target)` correctly finds `5` (the first index where the value exceeds 8), but that's *one past* the last occurrence, not the last occurrence itself — result `[3, 5]` instead of `[3, 4]`. This isn't only an off-by-one in the reported index: on `nums = [8,8,8]`, the same missing `-1` returns `last = 3`, an index that doesn't exist in a length-3 array — a value that will happily pass any bounds check that only compares against `first`, and will panic the instant something does `nums[last]`. **Why it fails:** `lowerBound(x -> x > target)` answers "where does the *next* value start," by construction — that's what a first-true boundary over `> target` means. The last occurrence is one step behind that boundary, and nothing about running the search "correctly" produces that translation for you; it has to be written.

**What survives: two boundary searches with two different predicates, and the second one's result gets translated.**

```go
func searchRange(nums []int, target int) []int {
	first := lowerBound(0, len(nums), func(i int) bool { return nums[i] >= target })
	if first == len(nums) || nums[first] != target {
		return []int{-1, -1}
	}
	last := lowerBound(0, len(nums), func(i int) bool { return nums[i] > target }) - 1
	return []int{first, last}
}
```

**One-line proof:** `first` is the boundary between "less than target" and "at least target," and `last` is one index before the boundary between "at most target" and "greater than target" — two genuinely different boundaries of the same monotone shape, each answered by its own predicate, with the second one requiring exactly one step of translation from "where the next region starts" to "where this region ends."

**Remaining implementation details:**

- **`hi = len(nums)`, not `len(nums) - 1`, in the search bounds.** If `target` is larger than every element, `lowerBound` must be able to return `len(nums)` itself to signal "not present, would insert past the end" — this is `binary-search.md` section 3's own rule (`hi = n` for insertion-style searches), and it's what makes the `first == len(nums)` guard above meaningful instead of an out-of-bounds risk.
- **The `nums[first] != target` guard is load-bearing, not defensive boilerplate.** `lowerBound(x -> x >= target)` returns the first index whose value is *at least* `target` — if `target` isn't present at all, that index holds some larger value, and the function needs to notice that before treating `first` as a real match. Verified: `nums = [1,3,5]`, `target = 4` → `lowerBound` returns index `2` (value `5`, the first value `>= 4`), and without the guard the function would report `[2, ...]` for a target that isn't in the array at all.
- **Empty array and target smaller than everything both degenerate to the same `first == len(nums)` (or, for the small-target case, `nums[first] != target`) path** — no separate special case required, which is itself worth confirming rather than assuming a boundary search "probably" handles the empty case for free.

**Patterns surfaced:** P3 (Attempt 1 carries the predicate forward across a change in what's being asked, the same "half-reversal" shape as flipping a sort direction without re-deriving what the frontier means), P5 (Attempt 2's missing `-1` is exactly "restate what this boundary means for *this* question" — a first-true index and "the last occurrence" are related but not identical, and assuming the boundary search itself hands back the answer skips that restatement).

---

## Beat 3 — The Feasibility Fork: A Necessary Condition Is Not A Sufficient One

### Capacity To Ship Packages Within D Days ([LeetCode 1011](https://leetcode.com/problems/capacity-to-ship-packages-within-d-days/))

Ship packages in the given order across `days` days; find the smallest ship capacity that makes this possible.

**Attempt 1 — check feasibility with the sum, not a simulation.** `binary-search.md` frames this correctly as "guess the answer, write an `O(n)` feasibility check, confirm it's monotone" — but nothing about that recipe forces the feasibility check to be the *right* one. The most literal reading of "can capacity `cap` finish in `days` days" is an averaging argument: if the total weight divides evenly enough across the days at this capacity, it should fit.

```go
// WRONG: checks total capacity across all days, never simulates the actual day-by-day packing
func feasibleSumOnly(weights []int, days, cap int) bool {
	total := 0
	for _, w := range weights {
		total += w
	}
	return cap*days >= total
}
```

Counterexample (verified), the canonical `weights = [1,2,3,4,5,6,7,8,9,10]`, `days = 5`: the true minimum capacity (confirmed by exhaustively checking every candidate against a real greedy simulation) is `15`. At `cap = 11`, `cap*days = 55`, and the total is also `55` — `feasibleSumOnly` reports `true`. But an actual greedy pack of the packages *in order* at capacity `11` needs six days, not five: `[1,2,3,4]=10`, `[5,6]=11`, `[7]=7`, `[8]=8`, `[9]=9`, `[10]=10` — six separate days, one more than allowed. **Why the sum check fails:** it treats capacity as a fungible pool shared across every day, as if packages could be freely redistributed to balance the load. They can't — they ship in a fixed order, undivided, and a single day's capacity has to absorb whatever consecutive run of packages lands on it. The sum is a genuinely necessary condition (if the total doesn't fit `days` capacities' worth of room, nothing works) — it just isn't sufficient, because it's blind to the sequential, per-day packing constraint that's the actual substance of the problem.

**Attempt 2 — fix the feasibility check to a real greedy simulation, but start the search at `lo = 0`.** With the correct day-by-day greedy check in hand, the next natural step is initializing the binary search bounds — and `0` reads as the obvious "no assumptions" starting point for a capacity that's being minimized.

```go
func feasibleGreedy(weights []int, days, cap int) bool {
	need, cur := 1, 0
	for _, w := range weights {
		if cur+w > cap {
			need++
			cur = 0
		}
		cur += w
	}
	return need <= days
}

// WRONG: search space starts at 0 instead of max(weights)
func shipWithinDaysWrongBound(weights []int, days int) int {
	lo, hi := 0, 0
	for _, w := range weights {
		hi += w
	}
	for lo < hi {
		mid := lo + (hi-lo)/2
		if feasibleGreedy(weights, days, mid) {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	return lo
}
```

Counterexample (verified): `weights = [10]`, `days = 2`. `feasibleGreedy` was traced by hand and confirmed to return `true` for `cap = 0`, and in fact for every `cap` from `0` up through `9` — all strictly below the package's own weight. The mechanism: the loop only ever checks `cur+w > cap` to decide whether to *start a new day*; it never separately checks whether the package itself fits inside a single day's capacity. With `cur = 0` and `w = 10`, `0+10 > cap` is true for any `cap < 10`, so `need` increments to `2` and `cur` becomes `10` regardless of how small `cap` was — and `need <= days` (`2 <= 2`) is satisfied. `shipWithinDaysWrongBound` reports capacity `0` as sufficient to ship a package that weighs `10`. **Why lowering the bound breaks a feasibility function that "looks" correct:** the greedy simulation was written under the unstated assumption that `cap` is already at least as large as the heaviest single package — every real invocation of it inside the *correct* search only ever happens at `cap >= max(weights)`, because that's what `lo` guarantees. The function itself has no defense against a `cap` smaller than that; it wasn't built to have one, because the search bounds were supposed to make that case impossible. Loosen the bound and the missing guard becomes visible.

**What survives: greedy day-by-day feasibility, searched over `[max(weights), sum(weights)]`.**

```go
func shipWithinDays(weights []int, days int) int {
	feasible := func(cap int) bool {
		need, cur := 1, 0
		for _, w := range weights {
			if cur+w > cap {
				need++
				cur = 0
			}
			cur += w
		}
		return need <= days
	}
	lo := slices.Max(weights) // a single package must fit in one day
	hi := 0
	for _, w := range weights {
		hi += w
	}
	for lo < hi {
		mid := lo + (hi-lo)/2
		if feasible(mid) {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	return lo
}
```

**One-line proof:** `feasible` is genuinely monotone in `cap` (a bigger ship is never harder), and `lo = max(weights)` is exactly the point at which "every individual package fits somewhere" stops being a separate condition to check — below it, no simulation can be trusted, and at or above it, the greedy day-count is the real answer.

**Remaining implementation details:**

- **`hi = sum(weights)`, exactly, not an approximation.** One day carrying every package is always feasible by construction (`need = 1 <= days` whenever `days >= 1`), so `hi` starting there guarantees the true answer is inside `[lo, hi]` from the first iteration. Setting `hi` any lower risks excluding the true minimum from the search space entirely, which — unlike Attempt 2's bug — would fail by *silently converging to the wrong `hi` itself* rather than to an absurd `0`, since the loop would simply never be offered the real answer as a candidate.
- **`days >= 1` is assumed, not checked.** `feasible`'s `need` starts at `1`, and the constraints for LC 1011 guarantee `days >= 1`; a hypothetical `days = 0` variant would need its own handling (no capacity could ever satisfy zero shipping days for a nonempty package list), which is worth naming as a domain assumption rather than silently trusting.

**Patterns surfaced:** P17 (new — see `pitfall-patterns.md`: a check that's *necessary* for feasibility, like a sum or an average, is not automatically *sufficient*, whenever the real constraint is enforced sequentially or per-unit rather than in aggregate), P6 (Attempt 2's `lo = 0` bug is a domain assumption made real: `feasible`'s correctness silently depends on `cap >= max(weights)`, a precondition the search bounds are supposed to guarantee and the function itself never checks).

---

## Beat 4 — The Direction Fork: One Flipped Comparison, Fully Traced

### Find Peak Element ([LeetCode 162](https://leetcode.com/problems/find-peak-element/))

An array where `nums[i] != nums[i+1]` for all adjacent pairs (imagine `nums[-1] = nums[n] = -infinity`). Return the index of *any* peak — an element strictly greater than both neighbors.

**Attempt 1 — descend toward the smaller neighbor instead of the larger one.** The predicate `nums[mid] < nums[mid+1]` correctly detects "still climbing," and once that's established, it's an easy slip to move `hi` (shrink toward smaller indices) whenever the climb is still happening, on the theory that a smaller neighbor value means "there's less to search over here" — a direction choice that sounds locally sensible if you're not re-deriving which side actually contains the peak.

```go
// WRONG: flips which side survives, without redoing the reasoning for why
func findPeakFlipped(a []int) int {
	lo, hi := 0, len(a)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if a[mid] < a[mid+1] {
			hi = mid // flipped: should be climbing right, not shrinking left
		} else {
			lo = mid + 1
		}
	}
	return lo
}
```

Counterexample (verified) across four separate shapes, run and checked against the actual peak definition each time:

- Strictly increasing `[1,2,3,4,5]`: correct algorithm returns index `4` (value `5`, a true peak since it has no right neighbor and beats its left one). Flipped returns index `0` (value `1`), which fails the peak test outright — `1 < 2`.
- Strictly decreasing `[5,4,3,2,1]`: correct returns index `0` (value `5`, a peak). Flipped returns index `4` (value `1`), not a peak — `1 < 2`.
- Multi-peak `[1,2,1,3,5,6,4]`: correct returns index `5` (value `6`, a genuine peak: `5 < 6 > 4`). Flipped returns index `2` (value `1`), not a peak at all.
- `[1,2,3,1]`: correct returns index `2` (value `3`, a peak: `2 < 3 > 1`). Flipped returns index `0` (value `1`), not a peak — `1 < 2`.

Every single trial the flipped version was tested against returned a non-peak. **Why it fails:** `a[mid] < a[mid+1]` means the slope is still rising past `mid` — the peak, whatever it is, is provably at index `mid+1` or somewhere to its right, because a rising slope guarantees something even higher exists further along (all the way up to the sentinel `-infinity` past the array, which forces the climb to eventually crest). Shrinking `hi` toward `mid` throws away exactly the region the climb just proved must contain the answer, and keeps the region the climb just proved is *not* the peak.

**What survives: always keep the side the slope points toward.**

```go
func findPeakElement(a []int) int {
	lo, hi := 0, len(a)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if a[mid] < a[mid+1] {
			lo = mid + 1 // still climbing; a peak is guaranteed strictly to the right
		} else {
			hi = mid // at or past a local peak; keep this side
		}
	}
	return lo
}
```

**One-line proof:** every step either discovers a value provably smaller than something to its right (discard left up to and including `mid`) or a value that is not smaller than its right neighbor (which, combined with the boundary sentinels, guarantees a peak exists at `mid` or to its left) — so the surviving half always still contains at least one peak, and the window shrinks every iteration.

**Remaining implementation details:**

- **This algorithm needs no "is the array sorted" assumption at all**, unlike most of `binary-search.md`'s other index-space problems — the only property it uses is the local slope at each `mid`, which is well-defined for any array satisfying the no-adjacent-duplicates guarantee. This is the single most surprising fact in the whole binary search note (`binary-search.md` section 10 calls it out directly), and it's exactly why a candidate reaching for "but is this array monotone?" is asking the wrong question for this specific problem.
- **`nums[mid+1]` never runs off the end**, because the loop only executes while `lo < hi`, which means `mid < hi <= len(a)-1`, so `mid+1 <= len(a)-1` always. A candidate who "defensively" adds a bounds check here is guarding against a case the loop invariant already rules out.
- **Multiple valid peaks are genuinely fine to return any of.** The problem only asks for *a* peak, not a specific one, and the algorithm's choice of which peak it lands on depends on where the slope comparisons happen to fall — this isn't a tie needing a secondary key (contrast with Queue Reconstruction by Height in `decision-archaeology.md`, where a tie *did* need one); every peak the array contains is an equally valid answer by the problem's own statement.

**Patterns surfaced:** P3 (a comparison flipped — which side gets kept — without re-deriving what the slope predicate actually proves about each side; the same shape as sorting Non-overlapping Intervals by end descending while leaving the rest of the pass unchanged).

---

## Beat 5 — The Rounding Fork: `lo = mid` Needs A Different `mid` Than `hi = mid` Does

### Magnetic Force Between Two Balls ([LeetCode 1552](https://leetcode.com/problems/magnetic-force-between-two-balls/)) — a.k.a. "Aggressive Cows"

Positions on a line; place `m` balls in baskets at some of those positions to **maximize** the minimum distance between any two balls.

**Attempt 1 — reuse the lower_bound template verbatim, just swap which branch does what.** The recipe from `binary-search.md` section 12 (guess the answer, write a feasibility check, binary search it) applies directly here — `feasible(gap)` is monotone, larger gaps are harder to satisfy, so this is `T T T F F F` and the answer is the *last* true, not the first. Having built dozens of first-true searches already, the fastest path to "last true" looks like just swapping which branch narrows which side, while keeping the `mid` line untouched.

```go
func feasibleGap(positions []int, m, gap int) bool {
	count, last := 1, positions[0]
	for _, p := range positions[1:] {
		if p-last >= gap {
			count++
			last = p
		}
	}
	return count >= m
}

// WRONG: last-true logic (lo = mid) paired with the lower_bound template's mid, unchanged
func maxDistanceWrongMid(positions []int, m int) int {
	sort.Ints(positions)
	lo, hi := 1, positions[len(positions)-1]-positions[0]
	for lo < hi {
		mid := lo + (hi-lo)/2 // still rounds DOWN — carried over from the first-true template
		if feasibleGap(positions, m, mid) {
			lo = mid
		} else {
			hi = mid - 1
		}
	}
	return lo
}
```

Counterexample (verified): `positions = [1,2,8,4,9]`, `m = 3`. Exhaustively checking every candidate gap confirms the true optimum is `3`. Running `maxDistanceWrongMid` with an iteration cap of 200 to detect non-termination: the loop never converges. The mechanism, traceable to a specific step: once the window narrows to `lo = 5, hi = 6` in the search for this input, `mid = 5 + (6-5)/2 = 5` (rounds down, so `mid == lo`). If `feasibleGap(positions, 3, 5)` is true, the code executes `lo = mid`, i.e. `lo = 5` — completely unchanged. `lo < hi` (`5 < 6`) is still true, so the loop runs again, computes the identical `mid = 5` again, takes the identical branch again, and spins forever. **Why copying the template's `mid` breaks specifically for `lo = mid`:** `hi = mid` is always safe with a rounded-down `mid`, because rounding down guarantees `mid < hi` whenever `lo < hi` — so `hi = mid` always strictly shrinks `hi`. But `lo = mid` needs the opposite guarantee, `mid > lo`, and a rounded-down `mid` gives you `mid == lo` exactly when the window has narrowed to two adjacent values — precisely the case that determines whether the loop ever terminates.

**What survives: pair `lo = mid` with a `mid` that rounds up.**

```go
func maxDistance(positions []int, m int) int {
	sort.Ints(positions)
	lo, hi := 1, positions[len(positions)-1]-positions[0]
	for lo < hi {
		mid := lo + (hi-lo+1)/2 // rounds UP, so mid > lo whenever lo < hi
		if feasibleGap(positions, m, mid) {
			lo = mid // mid still works; look for something even bigger
		} else {
			hi = mid - 1
		}
	}
	return lo
}
```

Verified against the same input and against the brute-force optimum: converges cleanly to `3`, matching the exhaustive check, with no non-termination under the same 200-iteration cap.

**One-line proof:** `(hi-lo+1)/2` rounds up, which forces `mid > lo` whenever `lo < hi` (a gap of at least 1) — so `lo = mid` always strictly grows `lo`, exactly mirroring the guarantee `hi = mid` already had for free with the rounded-down form. The two `mid` formulas aren't interchangeable defaults; each is load-bearing for exactly one of the two assignment directions.

**Remaining implementation details:**

- **The `hi = mid - 1` branch is untouched and still correct** with the upper-mid form — it doesn't need its own adjustment, because "discard `mid` entirely, since it's infeasible" was never the branch at risk of stalling. Only the branch that *keeps* `mid` as a still-live candidate (`lo = mid` here, `hi = mid` in the first-true form) needs its rounding direction matched to which side it grows.
- **`binary-search.md`'s Template 3** (`lo + 1 < hi`, section 5) sidesteps this entire fork by construction — every assignment is `lo = mid` or `hi = mid` with no `± 1` anywhere, because the loop guard (`lo+1 < hi`) forces `mid` strictly between the two pointers regardless of rounding direction. That's the concrete payoff the tutorial promises for the exclusive-bounds template; this bug is the specific failure mode it was built to make impossible.
- **Sorting first is a real precondition, not incidental setup.** `feasibleGap` walks `positions` left to right assuming ascending order; skipping the sort turns "distance between consecutive elements" into a meaningless quantity computed on an arbitrary permutation — the same "template mechanics borrowed without its precondition" shape `pitfall-patterns.md` P8 already names for Boats to Save People.

**Patterns surfaced:** P3 (the direction flip — from "grow the low end" back to the old "shrink toward `mid`" template shape — carried the `mid` formula over unexamined, the same failure to re-derive what changed as flipping Non-overlapping Intervals' sort order without touching its take-condition), P8 (sorting as an unstated precondition the template silently depends on).

---

## 6. Interview Script: The Fork Checklist

State these out loud before writing binary search code, for this problem or any that resembles it:

```text
1. Search space: index range, value range, or function domain? Name it before naming the predicate
   (binary-search.md section 1) — the rest of the forks below only make sense once this is fixed.
2. Anchor: if you're comparing mid against another position in the structure (not a fixed target),
   name why that specific position has a provable, iteration-invariant relationship to the region
   you're testing. "It's nearby" or "it's the one I started with" are not that reason.
3. Predicate: state the exact monotone question in words, from this problem's own definition — and
   if a second boundary is needed (first vs last, insert-before vs insert-after), write out why its
   predicate must differ, don't reuse the first one and hope the loop bounds do the rest.
4. Feasibility check (binary search on the answer): does this check simulate the actual constraint,
   or does it summarize it (a sum, an average, a count) in a way that could pass the summary while
   failing the real thing? Sequential/per-unit constraints need a sequential/per-unit check.
5. Search bounds: does the lower/upper bound encode an assumption the feasibility function silently
   relies on (e.g. "a single item always fits")? If so, state that assumption; don't let the bound
   be the only thing enforcing it.
6. Direction: which side does each branch keep, and does that match what the predicate just proved?
   If you changed a comparison, re-derive the kept side from scratch rather than assuming symmetry.
7. Rounding: does any branch assign lo = mid? If so, the mid formula must round up
   (lo + (hi-lo+1)/2), or pair the assignment with Template 3's sentinel form instead.
8. Boundary translation: if the loop finds a boundary (first index where something becomes true),
   does the answer you actually need sit exactly on that boundary, or one step before/after it?
```

Every line above maps to one beat in this note. Like `interval-scheduling-decision-audit.md`'s checklist, this generalizes past the five problems dissected here because each line names a *kind* of decision (anchor, predicate, feasibility, bounds, direction, rounding, translation), not a fact specific to any one of them.
