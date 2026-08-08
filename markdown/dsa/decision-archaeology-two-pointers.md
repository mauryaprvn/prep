# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches six pointer skeletons — converging, height-bounded converging, fix-one-converge-the-rest, same-direction read/write, three-way partition, and fast/slow — as if each accepted solution were the first thing anyone wrote. This note plays the candidate arriving at each one instead: the version that looks like a small, defensible reading of the skeleton, the concrete input that breaks it, and the property of the skeleton the wrong version quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was run against the actual (buggy) Go code — not eyeballed — and checked against either a brute-force ground truth or a hand-enumerated correct trace. Container With Most Water, the other headline two-pointer problem in `two-pointers.md` §2, already gets a full dissection in `decision-archaeology.md` Beat 4 (sorting-erases-index, mechanical-always-move-left, monotonic-width-isn't-monotonic-area); it isn't repeated here.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which pointer skeleton from `two-pointers.md` it instantiates.
2. Play the candidate — write the version that looks like the most literal or most reused reading of the skeleton, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the actual (buggy) output, and the correct answer confirmed independently.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the idea is right, stress-test the *implementation* for boundaries, ties, and domain assumptions the proof never states out loud.
6. Name the reusable pattern(s), tagged `P#` against `pitfall-patterns.md`. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

---

## Beat 1 — Converging Pointers: Which Side Does The Comparison Eliminate?

### Two Sum II — Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Given a 1-indexed sorted array and a target, return the indices of the two numbers that add up to it.

**Attempt 1 — move whichever side "feels" like it should shrink, not whichever side the comparison actually rules out.** The two branches of `twoSumSorted` look almost interchangeable at a glance — one narrows from the left, one narrows from the right, and a sum that's too big or too small clearly means *something* has to move. A candidate typing fast can map the comparison to the wrong side: "the sum is too small, so shrink the window from the right" reads as a plausible sentence even though it's backwards.

```go
// WRONG: sum < target moves right, sum > target moves left — comparison mapped to the wrong pointer
func twoSumSortedReversed(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			right--
		case sum > target:
			left++
		}
	}
	return [2]int{-1, -1}
}
```

Counterexample (verified): `nums = [2,7,11,15]`, `target = 9`. The correct pass finds `[1,2]` (`2+7=9`) on the first comparison. The reversed pass: `sum=2+15=17>9` moves `left++` (now pointing at `7`); `sum=7+15=22>9` moves `left++` again (now pointing at `11`); `sum=11+15=26>9` moves `left++` once more, at which point `left == right` and the loop ends — reports `[-1,-1]` on an input that has a solution. A second input, `nums=[1,2,3,4,4,9,56,90]`, `target=8` (correct answer `[4,5]`, `4+4=8`), fails the same way under the reversed mapping. Neither run crashes or infinite-loops — the pointers still converge every step, they just converge toward the wrong evidence, silently reporting "no pair" when one exists.

**Why the instinct is wrong:** `sum < target` means the current pair is too small, and the only way to make a *sorted* pair sum bigger is to trade the smaller element (`nums[left]`) for something larger — which means advancing `left`, not `right`. Advancing `right` instead makes the sum *smaller*, moving further from the target on a comparison that already said "too small." The two branches aren't interchangeable-looking siblings; each is tied to a specific direction by what the comparison proves about the *rest* of the array (see `twoSumSorted`'s invariant in `two-pointers.md` §1 — "the whole row is dead" / "the whole column is dead").

**What survives — map the comparison to the pointer that can actually fix it:**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // too small -> only trading up the smaller element can help
		case sum > target:
			right-- // too big -> only trading down the larger element can help
		}
	}
	return [2]int{-1, -1}
}
```

**One-line proof (from `two-pointers.md`):** if `sum < target`, every pair `(left, k)` for `k <= right` is also `< target` (the row is dead), so `left` must advance; the mirror argument retires `right` when the sum is too big.

**Remaining implementation details:**

- **Sign is irrelevant to the proof, verified.** `nums=[-10,-3,-1,2,5,8]`, `target=-4` correctly returns indices for `-3+-1`; `target=7` correctly returns a valid pair (`-1+8` or `2+5`, both sum to 7). The elimination argument only ever compares `sum` to `target`, never sign or magnitude directly.
- **This depends entirely on sortedness — stated explicitly, not assumed.** Nothing in the loop re-checks that `nums` is sorted; if it weren't, "the whole row is dead" stops being true and the elimination argument collapses. That's `two-pointers.md`'s own interview note, confirmed here as the actual load-bearing assumption rather than a stylistic aside.
- **The "closest pair" variant needs a different exit condition, not just a different comparison.** Swapping `case sum == target: return ...` for `track bestDiff := min(bestDiff, abs(sum-target))` and continuing to move `left`/`right` off the *same* comparison logic still narrows correctly — the two branches above are unchanged — but the loop can no longer return early on the first exact match, since a closer pair might still be ahead.

**Patterns surfaced:** P3 (a comparison flipped without re-deriving which side it licenses moving — the same half-reversal shape as sorting an interval list by end-descending while leaving the frontier check unchanged, or resetting Gas Station's balance at the failing station instead of the next one).

---

## Beat 2 — Height-Bounded Converging: The Bound Has To Be A Running Max, Not A Live Read

### Trapping Rain Water, Two-Pointer Form ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/))

Given non-negative bar heights, compute total water trapped after rain. `two-pointers.md` §2 already teaches the two-pointer form as a `O(1)`-space alternative to the two-array-sweep approach, and warns the same problem has a completely different monotonic-stack solution in `monotonic-stack-queue-recreated.md` (already dissected in `decision-archaeology-monotonic-stack-queue.md` Beat 4). This dissection is about a bug specific to the two-pointer form, not a repeat of the stack version.

**Attempt 1 — use the opposite pointer's current height as the bound, instead of the running max on your own side.** Container With Most Water (already dissected in `decision-archaeology.md` Beat 4) trains "advance the shorter wall, and compare against the *other current pointer's* height" as the whole algorithm — there's no running state to track beyond the two live pointers. Porting that shape directly into Trapping Rain Water looks like a one-line simplification: skip the `leftMax`/`rightMax` bookkeeping and just use whichever pointer's live height is currently taller as this column's water level.

```go
// WRONG: uses the opposite pointer's *live* height as the bound, not a running max
func trapNaiveInstantaneous(heights []int) int {
	left, right := 0, len(heights)-1
	total := 0
	for left < right {
		if heights[left] < heights[right] {
			if w := heights[right] - heights[left]; w > 0 {
				total += w
			}
			left++
		} else {
			if w := heights[left] - heights[right]; w > 0 {
				total += w
			}
			right--
		}
	}
	return total
}
```

Counterexample (verified against a brute-force per-column `min(maxLeftOf(i), maxRightOf(i)) - heights[i]` scan): minimal case `heights=[4,2,3]`, true answer `1`. The naive version reports `3`. Trace: `left=0(4), right=2(3)`; `heights[left] >= heights[right]` so it processes `right`: `w = heights[left]-heights[right] = 4-3 = 1`, `total=1`, `right--` (now at index 1, height 2). Next: `left=0(4), right=1(2)`; processes `right` again: `w = 4-2 = 2`, `total=3`, `right--`, loop ends. The classic 12-bar example (`[0,1,0,2,1,0,1,3,2,1,2,1]`, true answer `6`) reports `13` under the same bug — not a one-off, a systematic overcount.

**Why it fails:** `heights[right]` is a snapshot of one specific bar, not "the tallest wall seen so far from the right." At the moment index 2 (`height=3`) is read as a bound for index 1, index 2 is itself the *first* column visited from the right — it hasn't accumulated any history, and worse, once the pointer moves past it, it's never revisited to check whether a *taller* wall exists further right that should have capped the water level instead. The two-pointer proof for this problem specifically needs "the max of everything already scanned on this side," which only a running variable can hold — a live pointer read has no memory of what it passed.

**What survives — track `leftMax`/`rightMax` explicitly, and only credit water once the current bar is confirmed shorter than the running max:**

```go
func trap(heights []int) int {
	left, right := 0, len(heights)-1
	leftMax, rightMax := 0, 0
	total := 0
	for left < right {
		if heights[left] < heights[right] {
			if heights[left] >= leftMax {
				leftMax = heights[left]
			} else {
				total += leftMax - heights[left]
			}
			left++
		} else {
			if heights[right] >= rightMax {
				rightMax = heights[right]
			} else {
				total += rightMax - heights[right]
			}
			right--
		}
	}
	return total
}
```

**One-line proof (from `two-pointers.md`):** whichever side currently has the smaller live height has its far bound already fixed — `rightMax >= heights[right] > heights[left]` guarantees `min(leftMax, rightMax) = leftMax` regardless of unseen bars further right, so that column can be finalized immediately using only `leftMax`.

**Remaining implementation details:**

- **Equal-height tie is safe, verified.** `heights=[3,0,3]`, `[2,0,2,0,2]`, and `[5,1,5,1,5]` all produce identical totals whether the tie (`heights[left] == heights[right]`) routes to the left branch or the right branch — both sides of a tie have their bound equally fixed, so which one processes first doesn't change the running totals.
- **The `>=` in `heights[left] >= leftMax` is what prevents crediting the column that just became the new max.** A bar exactly as tall as the running max should update the max and add zero water, not fall into the `else` branch and subtract two equal numbers into a (harmless, but conceptually wrong) zero — worth stating as a deliberate boundary, not a coincidence that both branches happen to produce 0 here.
- **Non-negative heights are load-bearing.** `two-pointers.md` states the input is non-negative; the "credit water only when height dips below a running max" logic never explicitly checks for negative bars, and the problem's own domain guarantees it never has to.

**Patterns surfaced:** P16 — a second sighting of "the comparison anchor must have a provable, invariant relationship to the region being tested," previously seen only in `decision-archaeology-binary-search.md` Beat 1 (Find Minimum in Rotated Sorted Array, where a shrinking `lo` or a frozen `nums[0]` snapshot failed the same way a live `heights[right]` read fails here). Confirms the catalog's own note that P16 was general enough to expect outside binary search — this is the first instance from an entirely different technique family.

---

## Beat 3 — Fix One, Converge The Other Two: The Fixed Loop Has Its Own Duplicate Rule

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets summing to zero.

**Attempt 1 — dedupe inside the converging pair, skip deduping the outer fixed index.** `two-pointers.md` §3 is explicit that `twoSumSorted` becomes the inner kernel and the outer loop "just picks a base" — which makes the inner pointers' duplicate-skip loops (`for left < right && nums[left]==nums[left+1] { left++ }`) look like the entire dedup story. It's easy to get the inner skips exactly right, ship it, and never separately ask whether the *outer* index can also repeat a value it already tried as a base.

```go
// WRONG: inner duplicate skips are correct; the outer fixed index is never deduped
func threeSumNoOuterSkip(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break
		}
		// missing: if i > 0 && nums[i] == nums[i-1] { continue }
		left, right := i+1, len(nums)-1
		for left < right {
			sum := nums[i] + nums[left] + nums[right]
			switch {
			case sum < 0:
				left++
			case sum > 0:
				right--
			default:
				out = append(out, []int{nums[i], nums[left], nums[right]})
				for left < right && nums[left] == nums[left+1] {
					left++
				}
				for left < right && nums[right] == nums[right-1] {
					right--
				}
				left++
				right--
			}
		}
	}
	return out
}
```

Counterexample (verified): `nums = [-1,0,1,2,-1,-4]` → sorted `[-4,-1,-1,0,1,2]`. The correct solution reports two triplets: `[-1,-1,2]` and `[-1,0,1]`. The no-outer-skip version reports **three**: `[-1,-1,2]`, `[-1,0,1]`, and `[-1,0,1]` again — `i=1` (`nums[1]=-1`) and `i=2` (`nums[2]=-1`) are both used as a base, and both happen to converge to the identical inner pair `(0,1)`, so the same triplet is emitted twice. The inner dedup loops never fire here because there's no *literal repeated value* inside a single `left`/`right` scan to skip — the duplication comes entirely from re-running the whole inner scan against an outer value already tried.

**Why it fails:** the inner skip loops solve "don't re-report the same pair twice within one fixed-`i` scan." They have no visibility into the outer loop at all, so they cannot solve "don't re-run the entire scan against a base value that's already been the base once." These are two separate dedup obligations that happen to look like one because they're both phrased as "skip if equal to the previous," at two different loop levels.

**What survives — skip the outer index too, the same test applied one level up:**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue // duplicate fixed element produces duplicate triplets
		}
		left, right := i+1, len(nums)-1
		for left < right {
			sum := nums[i] + nums[left] + nums[right]
			switch {
			case sum < 0:
				left++
			case sum > 0:
				right--
			default:
				out = append(out, []int{nums[i], nums[left], nums[right]})
				for left < right && nums[left] == nums[left+1] {
					left++
				}
				for left < right && nums[right] == nums[right-1] {
					right--
				}
				left++
				right--
			}
		}
	}
	return out
}
```

**One-line proof:** for a sorted array, two equal values at the outer position produce the exact same inner search space (`i+1 .. n-1` is unchanged, and the target the inner pair must sum to — `-nums[i]` — is identical), so the second run can only ever reproduce triplets the first run already found.

**Remaining implementation details:**

- **`nums[i] > 0` breaks the outer loop, not `continue`s it — and it's `break`, not `>=`.** Once the smallest remaining value is positive, no triplet drawn from `nums[i:]` can sum to zero (every element from here on is `>= nums[i] > 0`), so the entire rest of the outer loop is dead, not just this iteration. Verified: `nums=[0,0,0]` correctly reports one triplet `[[0,0,0]]` — `nums[i]=0` does not trigger the break (`0 > 0` is false), so the all-zero case is still explored.
- **Domain — the early break depends on ascending sort, not on non-negativity.** The proof never assumes `nums[i]` itself must be non-negative to be useful as a base; it only uses the fact that everything to its right is `>= nums[i]` once sorted. A hypothetical all-negative array simply never triggers the break and relies on the inner `sum < 0` / `sum > 0` branches alone, which stay correct regardless of sign — the same sign-agnostic proof discipline as Non-overlapping Intervals and Container With Most Water.

**Patterns surfaced:** P22 (new) — **an enumeration that fixes one index and searches the rest needs its own duplicate guard at the fixed level; deduping the inner search alone doesn't cover it.** The instinct is to treat "skip if equal to the previous value" as one dedup mechanism instantiated wherever a loop touches a sorted array, when it's actually a separate obligation at every level that can independently repeat a choice — the inner pointers guard against repeating a *pair*, the outer loop must separately guard against repeating a *base*. Single instance so far (extending this same accepted solution to 4Sum, which nests one more nearly-identical outer loop, is the natural place to look for a second); flagged per `pitfall-patterns.md`'s own convention of introducing a tag on one clear, general instance (see P16, P17) rather than waiting for a coincidental second sighting.

---

## Beat 4 — Three-Way Partition: Provenance Decides Whether A Pointer Advances

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place, one pass, Dutch national flag partition.

**Attempt 1 — treat the two swap cases as symmetric, and advance `mid` after both.** Case `0` swaps `nums[mid]` with `nums[low]` and immediately advances `mid`; case `2` swaps `nums[mid]` with `nums[high]`. Both are "swap, then this slot is handled, move on" — the two branches read like mirror images of each other, especially typed back to back, so it's natural to advance `mid` after a case-`2` swap too.

```go
// WRONG: advances mid after a case-2 swap, treating it the same as case 0
func sortColorsBuggy(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high--
			mid++ // BUG
		}
	}
}
```

Counterexample (verified, minimal): `nums = [1,2,0]`. Correct output: `[0,1,2]`. Buggy output: `[1,0,2]`. Trace of the bug: `mid=0`, `nums[0]=1` → case 1, `mid=1`. `mid=1`, `nums[1]=2` → case 2, swap with `nums[high=2]=0`: array becomes `[1,0,2]`, `high=1`, and the buggy line also does `mid=2`. Loop condition `mid <= high` is now `2 <= 1`, false — loop ends with the array still `[1,0,2]`, one swap short: the `0` that just got swapped into index 1 was never re-examined, because `mid` skipped past it. An exhaustive search over every array of length ≤ 6 drawn from `{0,1,2}` finds dozens of mismatching inputs; `[1,2,0]` is the shortest.

**Why it fails:** `mid`'s job is to hold the boundary of the *unclassified* region — everything at or after `mid` (up to `high`) hasn't been looked at yet. A case-`0` swap brings in a value from `nums[low]`, and `nums[low]` was, by the loop's own invariant, already known to hold a `1` (the `[low:mid)` region is finalized `1`s) — so advancing `mid` past it is safe, because the incoming value is already classified. A case-`2` swap brings in a value from `nums[high]`, which sits in the *unknown* region (`[mid:high]`) by the same invariant — advancing `mid` past it discards it unread. The two swaps look structurally identical (`swap(mid, other); move other`) but differ in exactly the one fact that decides whether `mid` may also move: what the swap brought back.

**What survives — advance `mid` only when the incoming value is already classified:**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++ // safe: nums[low] was already known to be a 1
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // stay at mid: nums[high] was unclassified
		}
	}
}
```

**One-line proof (from `two-pointers.md`):** the invariant `nums[0:low)=0s, [low:mid)=1s, [mid:high]=unknown, (high:]=2s` only stays true if every index that enters the finalized regions is verified first — case 0 verifies for free (it's pulling from an already-verified region), case 2 does not, so it must re-examine `mid` on the next iteration instead of trusting it.

**Remaining implementation details:**

- **This is the single most common slip in the problem, called out directly in `two-pointers.md` §5 — this dissection is the first place it's actually broken with a verified minimal counterexample rather than just asserted.**
- **Self-swap on case 0 when `low == mid` is harmless.** No special case is needed: swapping an index with itself is a no-op, and the loop's bookkeeping (`low++`, `mid++`) proceeds identically whether or not the swap actually moved anything.
- **Domain.** The algorithm only ever branches on `nums[mid] ∈ {0,1,2}`; there's no `default` case and none is needed given the problem's stated domain, but — per the sign/domain discipline elsewhere in this catalog — that's a fact about *this* problem's constraints, not a property the partition logic itself derives.

**Patterns surfaced:** P8 (mechanical application of a "swap and advance" template to both branches without re-deriving the precondition that licenses advancing — here, the classification status of the value a swap brings in — the same shape as Boats to Save People borrowing extremes-pointer motion without its sortedness precondition, or Magnetic Force's feasibility check assuming ascending order).

---

## Beat 5 — Pointers On Two Sequences: Direction Decides Whether A Write Clobbers An Unread Cell

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has length `m+n`, with the first `m` slots holding real data and the rest padding; merge `nums2` (length `n`) into `nums1` in place, ascending.

**Attempt 1 — merge front-to-back, the direction every other merge (merge sort, `k`-way merge) uses.** Merging two sorted sequences left-to-right into a fresh output array is the default mental model for "merge" — it's how merge sort's combine step works, and how a candidate would merge into a brand-new array without a second thought. `nums1` already has the right *final size*, so the instinct is to just write into it directly instead of allocating a third array, still walking both inputs from the front.

```go
// WRONG: merges front-to-back directly into nums1, overwriting unread values
func mergeFrontBug(nums1 []int, m int, nums2 []int, n int) {
	i, j, w := 0, 0, 0
	for i < m && j < n {
		if nums1[i] <= nums2[j] {
			nums1[w] = nums1[i]
			i++
		} else {
			nums1[w] = nums2[j]
			j++
		}
		w++
	}
	for i < m {
		nums1[w] = nums1[i]
		i++
		w++
	}
	for j < n {
		nums1[w] = nums2[j]
		j++
		w++
	}
}
```

Counterexample (verified): `nums1 = [1,2,3,0,0,0]` (`m=3`), `nums2 = [2,5,6]` (`n=3`). Correct merge produces `[1,2,2,3,5,6]`. The front-bug version produces `[1,2,2,2,5,6]` — the `3` from `nums1` is gone, replaced by a duplicated `2`. Trace: `w` and `i` both start at 0 and both only ever increase, and `i` never gets ahead of `w` (each step advances at most one of them by one, and `w` increases exactly once per step) — so by the third step, `w` has caught up to `i`. Concretely: step 1 writes `nums1[0]=1` (from `nums1[0]`, `i→1`, `w→1`); step 2 compares `nums1[1]=2` vs `nums2[0]=2`, ties go to `nums1`, writes `nums1[1]=2` (`i→2`, `w→2`); step 3 compares `nums1[2]=3` vs `nums2[0]=2`, writes `nums1[2]=nums2[0]=2` (`j→1`, `w→3`) — but `nums1[2]` held the value `3`, which was still needed for a later comparison (`i` is still `2`), and it has just been overwritten by the write at `w=2` before `i` ever reads it again.

**Why it fails:** in an in-place merge, the write cursor and the two read cursors all share the same backing array (`w` and `i` both index into `nums1`). Merging front-to-back means `w` reaches any given index at the same time or *before* `i` does, since `w` advances on every step while `i` only advances on some — the write cursor is guaranteed to overtake the still-unread portion of `nums1`. Merging back-to-front reverses that relationship: `w` starts at the very end (past both inputs' real data) and only decreases into already-drained padding, so it can never catch up to an `i` or `j` that hasn't been read yet.

**What survives — fill from the back:**

```go
func merge(nums1 []int, m int, nums2 []int, n int) {
	i, j, w := m-1, n-1, m+n-1
	for i >= 0 && j >= 0 {
		if nums1[i] > nums2[j] {
			nums1[w] = nums1[i]
			i--
		} else {
			nums1[w] = nums2[j]
			j--
		}
		w--
	}
	for j >= 0 {
		nums1[w] = nums2[j]
		j--
		w--
	}
}
```

**One-line proof (from `two-pointers.md`):** the tail of `nums1` is reserved zero-padding, so writing the largest remaining value into the back on every step means `w` only ever lands on a slot that's either padding or already-copied — never a slot whose original value is still needed.

**Remaining implementation details:**

- **No need to drain `i`.** If `j` empties first, the remaining prefix `nums1[0:i+1]` is already exactly where it needs to be — it was never touched by the back-filling writes, since every write so far has landed at or above the current `w`, which stays `> i` throughout.
- **Ties go to `nums1` (the `>` in `nums1[i] > nums2[j]`, not `>=`) — verified inconsequential for correctness, only for output stability.** Both orderings of equal values produce the same final sorted array; `>` vs `>=` only decides which of the two equal source elements physically occupies the earlier slot, which doesn't change the multiset of values at each position for plain integers.
- **This bug family is worth naming beyond this one problem — see the new pattern below.**

**Patterns surfaced:** P23 (new) — **an in-place rewrite that shares one array between read and write cursors is only safe in the direction where the write cursor cannot overtake data the read cursor hasn't consumed yet.** Same-direction read/write pointers (`two-pointers.md` §4, Remove Duplicates / Move Zeroes) are safe front-to-back specifically because `write <= read` is an explicit, checked invariant there; merging two *distinct* sequences into one shared array has no such invariant unless the fill direction is chosen to guarantee it structurally. Single instance so far, flagged as a general shape (any "merge/shift into a padded or overlapping array" problem is a candidate) rather than folded into an existing entry, per the same convention P16/P17/P22 were introduced under.

---

## Beat 6 — Fast And Slow Pointers: The Reset Phase Needs Its Own Speed

### Linked List Cycle II — Find The Cycle Start ([LeetCode 142](https://leetcode.com/problems/linked-list-cycle-ii/))

Return the node where a cycle begins, or `nil` if there is none.

**Attempt 1 — after resetting `slow` to `head`, keep `fast` moving at its old speed.** The whole first phase of Floyd's algorithm is defined by `fast` moving twice as fast as `slow`; that ratio is *the* fact a candidate has just internalized by the time detection succeeds. Resetting `slow` to `head` for phase two and continuing to write `fast = fast.next.next` out of habit — same variable, same line shape as five lines earlier — is an easy way to carry the old speed forward without registering that the second phase's math depends on a *different* one.

```go
// WRONG: fast still advances by two after slow is reset to head
func detectCycleBuggySpeed(head *Node) *Node {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			break
		}
	}
	if fast == nil || fast.next == nil {
		return nil
	}
	slow = head
	for slow != fast {
		slow = slow.next
		fast = fast.next.next // BUG: should be fast = fast.next
	}
	return slow
}
```

Counterexample (verified): a 6-node list `1→2→3→4→5→6`, with node 6's `next` pointing back to node 3 (cycle entry is node 3, cycle length 4). The correct algorithm reports node `3`. The buggy-speed version reports node `5` — a real node inside the cycle, not a crash and not an obviously-wrong value, just the wrong one, discovered only by checking it against the list's known construction.

**Why it fails:** the reset-and-walk-at-equal-speed phase is a separate piece of math from detection, not a continuation of it. Writing out the collision-point algebra (as `two-pointers.md` §7 does): `L + k = nC` where `L` is the distance from head to cycle entry, `k` is the distance from the entry to the collision point, and `C` is the cycle length. Walking `slow` from `head` at speed 1 for `L` steps lands exactly on the entry; the proof needs `fast`, walking from the collision point, to *also* move at speed 1 so that both pointers close the remaining distance in lockstep and meet at the entry after exactly `L` steps. Doubling `fast`'s speed in phase two answers a completely different equation than the one the reset was built to solve — it happens to still be a legal walk through the cycle, so it still lands on *some* node in the cycle, just not the provably correct one.

**What survives — both pointers move at speed 1 in the reset phase:**

```go
func detectCycle(head *Node) *Node {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			break
		}
	}
	if fast == nil || fast.next == nil {
		return nil
	}
	slow = head
	for slow != fast {
		slow = slow.next
		fast = fast.next
	}
	return slow
}
```

**Remaining implementation details:**

- **The `fast == nil || fast.next == nil` check after the first loop is what distinguishes "no cycle" from "found a collision."** The first loop's own exit condition (`fast != nil && fast.next != nil`) is shared between both outcomes; without re-checking which one actually happened, phase two would run its reset-and-walk against a `fast` that's already `nil`, which is a guaranteed crash rather than a silently wrong node.
- **Guarding `fast.next` before `fast.next.next` is required in phase one specifically because `fast` moves two steps.** `slow` never needs the equivalent guard, since it only ever advances by one and the loop condition already confirms `fast != nil` implies the list has at least reached that far.
- **The middle-of-the-list variant (`two-pointers.md`, same section) reuses the 2x-speed relationship correctly — it never resets anything.** It's specifically the *reset* that changes what speed is correct; the plain fast/slow walk for a midpoint has no second phase to get wrong.

**Patterns surfaced:** P3 (half-reversal / carried-state shape — reusing "the value this variable held before" across a phase change without re-deriving what it needs to mean now, the same mechanism as Gas Station resetting its frontier at the wrong station, or Next Greater Element II's mirror lap copying the forward walk's push rule verbatim).

---

## Beat 7 — Fixed Gap: A Boundary Case Needs Its Own Sentinel

### Remove Nth Node From End of List ([LeetCode 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`th node from the end of a singly linked list, in one pass.

**Attempt 1 — skip the dummy node; advance the lead pointer by exactly `n`.** The gap-of-`n` idea itself is simple enough that a dummy node can look like unnecessary ceremony: advance one pointer `n` steps ahead of the other, then walk both until the leader falls off the end, and the trailing pointer sits at the target. Doing this directly on `head` — without a synthetic node in front of it — looks like the same algorithm with one fewer allocation.

```go
// WRONG: no dummy node, and only n steps of lead-in (not n+1)
func removeNthNoDummy(head *Node, n int) *Node {
	lead, trail := head, head
	for i := 0; i < n; i++ {
		lead = lead.next
	}
	for lead.next != nil { // lead can already be nil here
		lead = lead.next
		trail = trail.next
	}
	trail.next = trail.next.next
	return head
}
```

Counterexample (verified): `head = [1,2]`, `n = 2` (remove the head node, `1`). After the lead-in loop, `lead` has taken exactly 2 steps from `head`: `head → 2 → nil`. `lead` is now `nil`. The next line, `for lead.next != nil`, dereferences `nil.next` and panics with a nil pointer dereference — not a wrong answer, a crash, and specifically on the case where the node being removed *is* the head. A second minimal case, a single-node list `[1]` with `n=1`, panics the identical way.

**Why it fails:** removing the head node has no predecessor inside the list to point at — `trail.next = trail.next.next` needs `trail` to be *one node before* the node being removed, and when that node is the head, "one node before the head" doesn't exist without a sentinel. The general-position logic (advance `lead` by `n`, then walk both together until `lead` runs out) implicitly assumes `trail` will always land on a real predecessor; it says nothing about what happens when the target has no predecessor at all, and nothing in the loop structure forces that case to be handled — it just crashes on first contact with it.

**What survives — a dummy node ahead of `head`, and `n+1` steps of lead-in so `trail` always starts one node early:**

```go
func removeNthFromEnd(head *Node, n int) *Node {
	dummy := &Node{next: head}
	lead, trail := dummy, dummy
	for i := 0; i < n+1; i++ {
		lead = lead.next
	}
	for lead != nil {
		lead = lead.next
		trail = trail.next
	}
	trail.next = trail.next.next
	return dummy.next
}
```

**Why this specific fix works:** the extra step in the lead-in (`n+1`, not `n`) is what keeps `trail` one node *behind* the node being removed instead of landing exactly on it, and the dummy node is what gives that "one node behind" position a real address even when the target is the head — `dummy` always has a valid `.next`, so `trail` can always legally sit at `dummy` in the worst case and `trail.next` is always a real, removable node.

**Remaining implementation details:**

- **Returning `dummy.next`, not `head`, is required — not stylistic.** If the removed node was the original head, `head` is a stale reference to a now-detached node; `dummy.next` is always the current, correct head of the list after the removal, whether or not the head itself was the node removed.
- **Verified against both boundary cases directly:** `[1,2], n=2` correctly returns `[2]`; `[1], n=1` correctly returns an empty list — both previously panicking cases resolve cleanly once the dummy and the `n+1` lead-in are in place together (the dummy alone, without the `+1`, or the `+1` alone, without the dummy, are each independently insufficient — verified by re-running with only one of the two changes applied, which still panics).
- **This is a `two-pointers.md` §7 "fixed gap" variant, not a speed-ratio one — worth stating so it isn't confused with Floyd's algorithm's `2x` relationship.** The gap here is measured in node count, held constant throughout the walk; nothing about it involves either pointer moving faster than the other.

**Patterns surfaced:** P5 (a safety condition — here, "there is always a valid predecessor to unlink from" — silently assumed from the general-position case instead of re-derived for the boundary where the target has no predecessor at all; the same shape as Boats to Save People assuming every person fits their own boat, stated explicitly rather than left implicit, except here the un-derived assumption fails loudly with a crash instead of a silently wrong count).

---

## Summary Table

| Problem | Skeleton (`two-pointers.md`) | Wrong turn | Pattern |
| --- | --- | --- | --- |
| Two Sum II | §1 converging | comparison mapped to the wrong pointer | P3 |
| Trapping Rain Water (2-pointer) | §2 height-bounded converging | live opposite-pointer read used as the bound instead of a running max | P16 (2nd sighting) |
| 3Sum | §3 fix-one-converge | outer fixed index never deduped, only the inner pair | P22 (new) |
| Sort Colors | §5 three-way partition | `mid` advanced after a case-2 swap, whose incoming value is unclassified | P8 |
| Merge Sorted Array | §6 two sequences | front-to-back write clobbers unread `nums1` data | P23 (new) |
| Cycle Start (Floyd's) | §7 fast/slow | reset phase kept the old 2x speed | P3 |
| Remove Nth From End | §7 fixed gap | no dummy node; head removal has no predecessor to unlink from | P5 |

Two new shapes came out of this pass — P22 (outer-loop dedup in a fix-one-converge enumeration) and P23 (write-cursor-overtakes-read-cursor in a shared-array merge) — both introduced on a single instance, the same way P16 and P17 were: general enough in mechanism to expect a second sighting rather than wait for a coincidence before naming them.
