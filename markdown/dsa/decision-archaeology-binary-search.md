# Decision Archaeology: Binary Search — Roads Not Taken, Beat By Beat

Companion to `binary-search.md`, in the same spirit as `decision-archaeology.md` (the greedy tutorial's companion). That note teaches the accepted template for each variation. This note simulates the candidate arriving there — the first instinct, why it's attractive, the counterexample that kills it, and what's left standing once the wrong turns are ruled out.

Binary search has a specific flavor of wrong turn that greedy problems mostly don't: the *idea* is almost never in doubt — everyone agrees the array is sorted and halving the search space is the move — but the code is riddled with single-character decisions (`<` vs `<=`, `mid` vs `mid+1`, `nums[lo]` vs `nums[hi]`) where getting it backwards produces something that compiles, terminates (usually), and returns a plausible-looking wrong number, or occasionally doesn't terminate at all. `binary-search.md` section 16 already catalogs the *symptoms*. This note plays out the *reasoning* that leads a candidate into each one — the sentence that sounded right at the time — because the fix that sticks is the one attached to why the wrong version felt safe to write.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would.
2. Play the candidate — write the *first* boundary decision that feels natural, and say why it feels natural. A candidate who writes `hi = mid` instead of `hi = mid - 1` isn't being careless; they're reusing a rule that is correct in a different template.
3. Break the attempt with a concrete, verified counterexample — an actual input and the actual wrong answer (or the actual infinite loop).
4. Once the idea is right, name what specifically licenses the correct boundary — not just "this works," but why this comparison, and not the one that looked equally plausible, is the one that keeps the loop's invariant true.
5. Name the reusable pattern(s), tagged `P#` against `pitfall-patterns.md` — the same catalog the greedy dissections feed. A binary search bug and a greedy bug can be the same *shape* wearing different code; where that's true, this note reuses the tag and adds an entry to that pattern's `Seen in` list rather than inventing a parallel one.

> The templates and their derivations live in `binary-search.md`. This note doesn't re-derive them — it's upstream, the wrong drafts before the clean template.

---

## Beat 1 — The Loop Invariant Decides What "Shrink" Means

### Binary Search ([LeetCode 704](https://leetcode.com/problems/binary-search/))

Sorted array of **distinct** integers, return `target`'s index or `-1`.

**Attempt 1 — `hi = mid` on a miss, in a closed `lo <= hi` loop.** The candidate writes the standard closed-interval skeleton (`for lo <= hi`), and on `nums[mid] > target` reasons: "the answer, if it exists, is somewhere to the left of `mid` — so bring `hi` down to `mid`." That's the exact rule Template 1 (`binary-search.md` section 3) uses for `hi = mid` on a *true* predicate hit, and it's an entirely reasonable-sounding way to narrow a search window — it just isn't the rule this loop shape needs.

Counterexample (verified), `nums = [1, 3]`:
- `target = 1`: `lo=0, hi=1`, `mid=0`, `nums[0]==1` — returns `0` immediately. Looks completely correct. The bug never triggers.
- `target = 0`: `lo=0, hi=1`, `mid=0`, `nums[0]=1 > 0`, so `hi = mid = 0`. Now `lo=0, hi=0`: `mid=0` again, `nums[0]=1 > 0` again, `hi = mid = 0` again — **forever**. Traced to 20+ iterations with no termination.

**Why it's dangerous, not just wrong:** the first test case a candidate is likely to try — an actual hit — returns correctly and hides the bug completely. It only surfaces on a miss that lands the search on a single remaining candidate, which is exactly the kind of edge case easy to skip when eyeballing a solution instead of running it.

**What survives: exclude `mid` on every branch that rules it out.**

```go
func search(nums []int, target int) int {
	lo, hi := 0, len(nums)-1
	for lo <= hi {
		mid := lo + (hi-lo)/2
		switch {
		case nums[mid] == target:
			return mid
		case nums[mid] < target:
			lo = mid + 1
		default:
			hi = mid - 1 // mid is ruled out; must not remain a candidate
		}
	}
	return -1
}
```

**One-line proof:** the loop's invariant is "if `target` exists, it's in `[lo, hi]`." Once `nums[mid]` has been compared and found not equal, `mid` itself can never again be the answer — so it must leave the interval on *both* branches, which is exactly what `mid + 1` and `mid - 1` do. `hi = mid` leaves a ruled-out index back in the interval, and if that index is the only one left, `lo` and `hi` stop moving at all.

**Remaining implementation details:**

- **`mid = lo + (hi-lo)/2`, not `(lo+hi)/2`.** The classic reason is integer overflow when `lo+hi` exceeds the integer type's range — moot in Go on a 64-bit platform for realistic input sizes, but the habit is worth keeping since the same code, ported to a 32-bit-int language, silently wraps to a negative `mid` on a large enough array.
- **Closed (`lo <= hi`, `hi = len-1`) vs half-open (`lo < hi`, `hi = len`)** aren't interchangeable by swapping one operator — they carry different meanings for "not found" (`lo` overshoots `hi` vs `lo == hi` on an exhausted, empty range) and different initial `hi`. Pick one template and carry its whole convention, not a mix.
- **Distinctness is load-bearing for "the index."** LC 704 guarantees no duplicates, so "the index of target" is unambiguous. The moment duplicates enter (Beat 2), "find *an* index" stops being the right question — the problem becomes "find *which* boundary."

**Patterns surfaced:** P5 (a boundary-shrink rule — `hi = mid` — correct in one template, copied into a loop shape where it isn't; the bug is silent on the easy test case and only shows up once the search narrows to a single miss).

---

## Beat 2 — First And Last Occurrence: The Predicate Isn't Symmetric

### Find First and Last Position of Element in Sorted Array ([LeetCode 34](https://leetcode.com/problems/find-first-and-last-position-of-element-in-sorted-array/))

Sorted array **with duplicates**; return `[first, last]` index of `target`, or `[-1, -1]`.

**Attempt 1 — solve "first" correctly, then reuse the exact same predicate for "last."** `lowerBound(nums[i] >= target)` correctly finds the first occurrence. "Last occurrence" sounds like the same search with a different name, so the natural next move is to call the same helper again and trust the variable name (`last := lowerBound(...)`) to make it mean something different.

Counterexample (verified), `nums = [5, 7, 7, 8, 8, 10]`, `target = 8`: `first = lowerBound(nums[i] >= 8) = 3` — correct. Calling the *identical* predicate again for "last" also returns `3`. The function reports `[3, 3]` — a range of exactly one element — when the true answer is `[3, 4]`. **The failure is invisible on a spot check:** `nums[3] == 8` is a real match, so a candidate testing "is the returned index correct?" gets a `true` and moves on; the bug is that *both* returned indices are the same real match, silently undercounting how many `8`s exist.

**Attempt 2 — fix the predicate to `> target`, forget the `- 1`.** Recognizing something's off, the candidate correctly changes the second call's predicate to `nums[i] > target` (first index strictly exceeding target) but returns that index directly, reasoning "this is the boundary, so this is the answer."

Counterexample (verified), same array: `lowerBound(nums[i] > 8) = 5` (`nums[5] = 10` is the first value exceeding 8). Returned directly, `last = 5` — pointing at a `10`, not an `8`. The boundary index is one *past* the last occurrence, not the occurrence itself; it needs `- 1`.

**What survives: `>=` for first, `>` then `- 1` for last.**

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

**Why the two calls can't share one predicate:** `first` and `last` are answers to two genuinely different monotone questions — "where does the run of `target` begin" (`F F F T T T` on `>= target`) and "where does it end" (`F F F T T T` on `> target`, one step later). They happen to look alike because both are lower-bound searches, but the underlying yes/no question each one asks is different by exactly one character — which is precisely why copying the first call's predicate verbatim is such an easy trap: the code still type-checks, still runs, and returns a number that's real (just the wrong one).

**Remaining implementation details:**

- **The not-found guard must run before computing `last`.** `nums = [2, 4, 6]`, `target = 5`: `first = lowerBound(nums[i] >= 5) = 2` (the first value `>= 5` is `6`, at index 2) — but `nums[2] = 6 != 5`. Skipping the `nums[first] != target` check and proceeding to search for `last` anyway produces two indices that don't point at `target` at all, rather than the required `[-1, -1]`.
- **All-duplicates boundary.** `nums = [8,8,8,8]`, `target = 8`: `first = 0`. `last`'s predicate (`> 8`) never finds a `true`, so `lowerBound` correctly returns the sentinel `len(nums) = 4`; `- 1` gives `3`, the correct last index. Worth tracing by hand once — the sentinel return value is exactly what makes `- 1` safe here rather than an out-of-bounds read.

**Patterns surfaced:** P5 (the sibling problem's own text calls this out as "the difference between first and last is one character" — this dissection shows the failure mode when a candidate reuses the character instead of changing it, both in the direction that silently duplicates the first answer and in the direction that forgets the trailing `- 1`).

---

## Beat 3 — Rotated Sorted Array: Which Endpoint Actually Licenses The Comparison

### Find Minimum in Rotated Sorted Array ([LeetCode 153](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array/))

Distinct values, rotated at some unknown pivot. Return the minimum.

**Attempt 1 — compare `nums[mid]` to `nums[lo]` instead of `nums[hi]`.** The window is `[lo, hi]`; `lo` is the window's own starting edge, which reads as the natural thing to measure `mid` against — "am I past where I started?" feels like the same kind of question the rotated-array structure is asking.

Counterexample (verified), `nums = [11, 13, 15, 17]` — not even rotated: `lo=0, hi=3`, `mid=1` (`13`). `nums[mid]=13 > nums[lo]=11`, so the rule concludes "mid is in the high run, minimum is further right" and sets `lo = 2`. Now `lo=2, hi=3`, `mid=2` (`15`). `nums[mid]=15 > nums[lo]=15`? Not strictly greater — takes the other branch, `hi = mid = 2`. Loop ends at `lo=hi=2`, returning `nums[2] = 15`. The true minimum is `nums[0] = 11`. A second, smaller counterexample confirms it isn't a fluke: `nums = [2, 1]` returns `2` instead of the correct `1`.

**Why comparing to `lo` fails specifically:** the accepted algorithm's safety depends on one fact stated directly in the tutorial — `nums[hi]` always belongs to the *low* run (or the array isn't rotated at all), so "`nums[mid] > nums[hi]`" cleanly means "mid is in the high run, the cliff — and the minimum — is to the right." `nums[lo]`, once `lo` has moved even once, carries no such guarantee: it's just whatever value the search happens to be standing on right now, with no fixed relationship to which run is which. The comparison *looks* structurally identical (an element of the window vs. an endpoint of the window) but only one endpoint is actually anchored to the invariant the proof needs.

**What survives: compare to `nums[hi]`**, exactly as in `binary-search.md` section 9 — reproduced here since this dissection doesn't diverge from it:

```go
func findMin(nums []int) int {
	lo, hi := 0, len(nums)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] > nums[hi] {
			lo = mid + 1 // mid is in the high run; the cliff is to the right
		} else {
			hi = mid // mid is in the low run; min is here or to the left
		}
	}
	return nums[lo]
}
```

**Remaining implementation details:**

- **This is not "always compare to the right endpoint, never the left" as a universal rule.** *Search in Rotated Sorted Array* (LC 33) legitimately compares `nums[lo] <= nums[mid]` — but it's answering a different question ("is the left half `[lo, mid]` internally sorted?"), not "where is the minimum?" Both anchors are valid *for the question each one is actually licensed to answer*; the mistake in Attempt 1 wasn't "used `lo`," it was reusing a plausible-looking comparison from a neighboring rotated-array problem without re-deriving which endpoint that specific question needs.
- **Duplicates break the invariant outright, not just the boundary.** If `nums[lo] == nums[mid] == nums[hi]`, there's no way to tell which run `mid` is in from this comparison alone — LC 154's fix is an extra branch (`hi--` or `lo++`) that peels one duplicate at a time, degrading the guarantee from `O(log n)` to `O(n)` worst case. This is a genuinely different failure from Attempt 1: not a wrong anchor, but the anchor becoming uninformative.

**Patterns surfaced:** P8 (the comparison-to-an-endpoint template mechanics, borrowed from "rotated array problems compare against a boundary" without re-deriving *which* boundary the specific invariant — "`nums[hi]` always belongs to the low run" — actually licenses).

---

## Beat 4 — Binary Search On The Answer: The Feasibility Check Has To Simulate, Not Approximate

### Capacity To Ship Packages Within D Days ([LeetCode 1011](https://leetcode.com/problems/capacity-to-ship-packages-within-d-days/))

Ship `weights`, in the given order, over `days`; find the smallest ship capacity that finishes in time.

**Attempt 1 — search on the average load per day instead of simulating a feasibility check.** "Binary search on the answer" problems all reduce to *guessing* a capacity and *checking* it; a candidate who hasn't yet built the `feasible(cap)` simulation might reach for a shortcut first — `ceil(sum(weights) / days)` looks like exactly "the capacity that lets each day carry its fair share."

Counterexample (verified), `weights = [1..10]`, `days = 5`: the average heuristic gives `ceil(55/5) = 11`. Simulating the actual greedy in-order packing at capacity `11` needs **more than 5 days** — `11` is infeasible. The true minimum capacity (confirmed by binary search with a correct feasibility check, and separately by brute force) is `15`. **Why the average is the wrong quantity entirely:** an average smooths out every day's load into one number, but the constraint is per-day and the input order is fixed — a single heavy stretch of consecutive packages can force one day well above the average even while other days sit under it, and the average has no way to see that, because it never looks at any individual day's actual packing.

**Attempt 2 — build the real simulation, but close a day with `cur + w >= cap` instead of `cur + w > cap`.** Having learned that a real day-by-day pack is unavoidable, "full" reads naturally as "at or over capacity."

Counterexample (verified), same input: the `>=` version's binary search converges to `16` instead of the correct `15`. This is the dangerous flavor of boundary bug — **`16` is not infeasible**, it's simply not *minimal*; running the correct feasibility check against `16` reports `true`, so a spot check of "does this capacity work?" says yes and hides that a smaller capacity also works. The bug under-uses capacity: a day that could still take one more package exactly at the limit (`cur + w == cap`) gets closed early, forcing more days open than necessary, which the binary search compensates for by climbing to a needlessly larger capacity.

**What survives: simulate the actual greedy pack, `cur + w > cap` is the only overflow condition**, exactly as in `binary-search.md` section 12:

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
	lo := slices.Max(weights)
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

**Remaining implementation details:**

- **Weights must stay in the given order — sorting them first silently answers a different problem.** Verified: `weights = [9,1,1,1,1,1,1,1,1,9]`, `days = 2` needs a minimum capacity of `13` in the given order. Sorting the same multiset first (`[1,1,1,1,1,1,1,1,9,9]`) and running the identical feasibility check gives `17` — a materially different, larger number, because sorting groups the two heavy `9`s together in a way the problem's fixed shipping order never allows. A candidate primed by other "binary search on the answer" problems that *are* order-free (Koko's bananas, say) could sort here out of habit and get a plausible, confidently wrong answer with no error to flag it.
- **`lo = max(weights)`, not `lo = 1`, is a tightness choice, not a correctness one — verified both converge to the same answer here**, since `feasible(cap)` already correctly reports infeasible for any `cap` smaller than the single heaviest package (that package alone can never fit in a day). Starting `lo` lower just means more iterations spent ruling out capacities that were never going to work; it's worth naming as a "wasted work" detail rather than assuming a wider starting range is ever *unsafe*.

**Patterns surfaced:** P12 (computing the answer straight from an aggregate of the payoff — total weight divided evenly — without modeling the actual per-day constraint that gates whether a capacity is usable at all), P5 (the `>` vs `>=` overflow boundary, silently returning a valid-but-non-minimal answer rather than crashing or failing an obvious check).

---

## Beat 5 — No Target, Only Local Shape: The Predicate Needs A Moving Anchor

### Peak Index in a Mountain Array ([LeetCode 852](https://leetcode.com/problems/peak-index-in-a-mountain-array/)) / Find Peak Element ([LeetCode 162](https://leetcode.com/problems/find-peak-element/))

No target value at all — find an index where the array stops climbing.

**Attempt 1 — compare `nums[mid]` to `nums[0]` instead of `nums[mid+1]`.** Beat 3 just trained "rotated-array problems compare `mid` against a fixed endpoint of the window" — so it's a short, plausible step to bring the same shape here: "am I still higher than where the array started?"

Counterexample (verified), `a = [0,2,4,6,8,10,9,7,5,3,1]` (true peak at index 5, value `10`): the `nums[mid] > nums[0]` rule walks all the way to **index 10**, the last index — nowhere near the peak. Two more arrays confirm it's structural, not a fluke: `a = [1,2,3,4,5,4,3,2,1]` (true peak index 4) returns `8`; `a = [0,1,0]` (true peak index 1) returns `2`. **Why it fails so badly, not just narrowly:** "higher than the start" stays `true` for the entire climb *and* for however much of the descent remains above the starting value — on a tall enough peak, that's most of the array. The predicate this problem needs is `F F F T T T` over "has the climb ended," and "am I above `nums[0]`" isn't that question at all; it's answering something that only coincidentally starts out `false` on the early climb and says nothing reliable about where the summit is.

**What survives: compare `nums[mid]` to its own neighbor, `nums[mid+1]`**, exactly as in `binary-search.md` section 10:

```go
func peakIndexInMountainArray(a []int) int {
	lo, hi := 0, len(a)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if a[mid] < a[mid+1] {
			lo = mid + 1 // still climbing; peak is strictly right
		} else {
			hi = mid // at or past the peak; peak is here or left
		}
	}
	return lo
}
```

**Why the neighbor, and only the neighbor, is licensed:** the theorem in `binary-search.md` section 2 requires a predicate that's monotone across the *entire* search space — once "true," always true to the right. "Is the very next step downhill" has that property on a single climb-then-fall shape by construction: it's false everywhere on the climb and true everywhere from the peak onward. "Am I above a fixed distant value" has no such guarantee — it depends on how far the slope has to fall before it crosses that specific value, which has nothing to do with where the peak itself is.

**Remaining implementation details:**

- **LC 852's guarantee (exactly one peak, strict climb then strict fall) is stronger than LC 162's (`nums[i] != nums[i+1]`, otherwise unconstrained) — carrying the stronger assumption into the weaker problem is a real trap.** Verified: `a = [1,3,1,2,1]` has two local peaks (index 1, value `3` — the true global max; and index 3, value `2` — a smaller local peak). The identical algorithm returns index `3`, a *valid* peak by LC 162's contract ("a" peak, neighbors on both sides lower) but not the array's overall maximum. A candidate who solved LC 852 first and assumes "the algorithm finds the tallest point" would be surprised — and wrong — the moment the same code runs on an LC 162 input with more than one local peak. The code doesn't change between the two problems; what has to change is the claim about what the returned index means.
- **Sentinel-free boundary handling.** Neither problem needs a guard for `mid == len(a)-1` inside the loop, because the loop condition `lo < hi` never lets `mid` reach the last index while there's still a window to shrink — `a[mid+1]` is always a real, in-bounds element for every `mid` the loop actually evaluates.

**Patterns surfaced:** P8 (reapplying "compare against a fixed window endpoint," which was the right move for the rotated-array anchor in Beat 3, to a problem whose monotone predicate is actually a *local* slope comparison — same mechanical shape, wrong anchor for this specific invariant), P6 (carrying LC 852's stronger single-peak, globally-shaped guarantee into LC 162's weaker one — verified with a concrete multi-peak array where the answer is still "correct" by contract but violates the unstated stronger assumption).
