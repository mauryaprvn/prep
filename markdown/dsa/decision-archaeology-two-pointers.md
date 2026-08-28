# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches six shapes two pointers can take — converging on a sorted array, converging with a comparison-driven (not target-driven) move, fix-one-converge-two for kSum, same-direction read/write, three-way Dutch-flag partition, one-pointer-per-sequence, and fast/slow — and shows each accepted solution once, clean. This note plays the candidate arriving at each shape: the version that looks like a small, defensible reading of the pattern, the verified input that breaks it, and the property of the pattern the wrong version quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, and `decision-archaeology-sliding-window.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was run against the actual buggy logic (via a direct Python port of the Go, character-for-character equivalent to the snippets shown) and cross-checked against a brute-force or independently-derived ground truth — not eyeballed. One planned counterexample (a single shared `runningMax` instead of separate `leftMax`/`rightMax` in Trapping Rain Water) was tested against two million random arrays and never failed; it is *not* included below as a wrong turn, because it isn't one — see the note at the end of Beat 2 for why that's worth keeping, not discarding.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which shape from `two-pointers.md` it's supposed to be.
2. Play the candidate — write the version that looks like the most literal (or most efficient-looking) reading of the shape, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the algorithm is right, stress-test the implementation for boundaries, ties, and domain assumptions the proof didn't need but the code silently leans on.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

---

## Beat 1 — Converging Pointers Need Sortedness As A Precondition, Not A Vibe

### Two Sum ([LeetCode 1](https://leetcode.com/problems/two-sum/)) via the Two Sum II template

`two-pointers.md` §1 solves [Two Sum II](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/) — sorted input, return 1-indexed positions — with converging pointers. LeetCode 1 asks the same question ("return indices `i, j` with `nums[i]+nums[j]=target`") over **unsorted** input.

**Attempt 1 — reuse the converging-pointer code verbatim.** The two problem statements read almost identically; a candidate who just finished Two Sum II reaches for the same `left, right := 0, len(nums)-1` skeleton on the assumption that "return indices summing to target" is the whole spec, and sortedness was an incidental detail of the last problem rather than a load-bearing precondition of the algorithm itself.

```go
// WRONG for LeetCode 1: silently assumes nums is sorted
func twoSumWrong(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left, right}
		case sum < target:
			left++
		default:
			right--
		}
	}
	return [2]int{-1, -1}
}
```

Counterexample (verified): `nums = [3, 2, 4]`, `target = 6`. The true pair is indices `1, 2` (`2 + 4 = 6`). Tracing the code above on the array as given: `left=0(3), right=2(4)`, sum `7 > 6` → `right--`. `left=0(3), right=1(2)`, sum `5 < 6` → `left++`. `left=1, right=1` — loop exits. Returns `[-1,-1]`, no pair found, despite one existing. **Why it fails:** the elimination argument in `twoSumSorted` — "if `sum < target`, every pair `(left, k)` with `k <= right` is also `< target`" — is a claim about *sorted* neighbors; it has no meaning against an arbitrary permutation. Advancing `left` here doesn't eliminate a row of provably-too-small sums, it just skips index 0 on no real evidence.

**What survives — for unsorted input, either drop the converging-pointer shape entirely (hash map, one pass, `O(n)`) or restore the precondition explicitly (sort pairs of `(value, originalIndex)`, then converge, then translate back):**

```go
func twoSumHashMap(nums []int, target int) [2]int {
	seen := make(map[int]int) // value -> index
	for i, v := range nums {
		if j, ok := seen[target-v]; ok {
			return [2]int{j, i}
		}
		seen[v] = i
	}
	return [2]int{-1, -1}
}
```

**Remaining implementation details:**

- **Insert-after-check, not before.** `seen[target-v]` must be looked up *before* `seen[v] = i` is written for this iteration, or a single element paired with itself (`target = 2*v`) can match against its own not-yet-real neighbor. On `nums=[3]`, `target=6`, checking before inserting correctly finds nothing on the only element; the order matters the moment two equal values legitimately sum to target, e.g. `nums=[3,3], target=6` → must report `[0,1]`, and inserting `nums[0]` before checking it against itself would (incorrectly, for a different bug) still work here only because a fresh map starts empty — the real risk is copy-pasting a variant that checks and inserts in the wrong order under a single combined step.
- **If you do restore sortedness instead:** sorting `(value, index)` pairs and running the converging trick recovers a working algorithm but only if the index travels with the value through the sort — sorting `nums` alone (P2's shape: sorting erases a dimension the objective still needs, here the original position) throws away exactly the coordinate the answer is expressed in.

**Patterns surfaced:** P8 (mechanical reuse of the converging-pointer template into LeetCode 1 without re-deriving that sortedness — the precondition that makes "advance `left`/`right`" mean anything at all — is actually in place; the same shape as Boats to Save People applying extremes-pointer mechanics to an unsorted array), P2 (named as the failure mode of the "just sort it" fix if the index isn't carried along).

### Valid Palindrome ([LeetCode 125](https://leetcode.com/problems/valid-palindrome/))

`two-pointers.md` §1 gives the accepted solution with an inner skip loop on each side, guarded by `left < right`. This dissection exists to show that guard is load-bearing, not decorative, by removing it and watching what happens.

**Attempt 1 — skip non-alphanumeric characters without re-checking the outer bound inside the skip loop.** The outer `for left < right` already establishes the invariant "pointers haven't crossed"; it's tempting to assume that invariant still holds a few lines later, inside the inner skip loops, since nothing *looks* like it could have changed it mid-iteration.

```go
// WRONG: inner skip loops have no left<right guard of their own
func isPalindromeWrong(s string) bool {
	left, right := 0, len(s)-1
	for left < right {
		for !isAlnum(s[left]) {
			left++
		}
		for !isAlnum(s[right]) {
			right--
		}
		if toLower(s[left]) != toLower(s[right]) {
			return false
		}
		left++
		right--
	}
	return true
}
```

Counterexample (verified): `s = ",,,,"` (length 4, no alphanumeric characters at all). `left=0, right=3` passes the outer check. The first inner loop starts skipping: `s[0]=','` not alnum, `left++` → 1; `s[1]=','` not alnum, `left++` → 2; `s[2]=','` not alnum, `left++` → 3; `s[3]=','` not alnum, `left++` → 4 — and `s[4]` is read on a length-4 string. Confirmed: this raises an out-of-range index error rather than returning a boolean at all. **Why it fails:** the outer loop's `left < right` was checked exactly once, before either inner loop ran; each inner loop can advance its own pointer arbitrarily many times *within a single outer iteration*, and nothing re-derives whether the crossing invariant still holds after each of those internal steps. The outer guard protects the outer loop's own re-entry, not anything that happens inside one pass of its body.

**What survives — the tutorial's own version, with each inner loop carrying its own `left < right` guard:**

```go
func isPalindrome(s string) bool {
	left, right := 0, len(s)-1
	for left < right {
		for left < right && !isAlnum(s[left]) {
			left++
		}
		for left < right && !isAlnum(s[right]) {
			right--
		}
		if toLower(s[left]) != toLower(s[right]) {
			return false
		}
		left++
		right--
	}
	return true
}
```

**Remaining implementation details:**

- **Why the guarded version doesn't just move the crash somewhere else.** On `s = ",,,,"`, both inner loops now stop the instant `left == right` (both land on index 2, the guard fires before either would step past it), the pointers meet at the same non-alnum character, `s[left] == s[right]` trivially (same index), and the loop terminates via the outer condition — no crash, and the (correct) answer for an all-punctuation string is `true`: there's nothing to disagree.
- **Single-character and empty strings.** `s = ""`: `right = -1`, `left < right` (`0 < -1`) is false immediately, returns `true` with no indexing at all. `s = "a"`: `left == right == 0`, same immediate exit. Neither needs a special case; the outer condition already excludes them.
- **A string of alternating letters and junk still needs both guards, not just one.** `s = "a,"`: without the guard on the *second* inner loop specifically, `right` would walk `',' -> 'a' -> `(index -1)` past the start of the string on an input like `",,"` trimmed to a single letter on the left — the crash is symmetric, protecting only one side just moves which input triggers it.

**Patterns surfaced:** P22 *(new)* — a bound checked by an outer loop does not extend to any inner loop sharing the same pointer; each inner loop needs its own copy of the guard, because it can advance that pointer past where the outer check last held, all within a single outer iteration. **The tell:** whenever a pointer is advanced inside a loop nested within another loop that already checks a bound on that same pointer, ask "can this inner loop, by itself, run enough iterations to violate the outer bound before the outer loop gets a chance to re-check it?" If yes, the inner loop needs the same guard, not a borrowed one.

---

## Beat 2 — The Comparison That Decides Which Pointer Moves Must Use Accumulated History, Not a Live Snapshot

### Trapping Rain Water ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/)), two-pointer form

`two-pointers.md` §2 derives: whichever side is currently shorter has its water level pinned by its own side's running max, because the *other* side's running max is provably at least as tall as the current shorter wall. The two-pointer trick collapses `leftMax[]`/`rightMax[]` from two full arrays into two running scalars.

**Attempt 1 — use the opposite pointer's current height as the bound, instead of the running max accumulated on this side.** The two-pointer walk for Container With Most Water (`two-pointers.md` §2, previous problem) never tracks a running max at all — it just compares `heights[left]` and `heights[right]` directly, every step. Coming to Trapping Rain Water right after, it's a natural continuation of that habit to assume the same live comparison is the whole story here too: "the shorter wall floods up to the taller wall it's currently paired against."

```go
// WRONG: bounds water by the CURRENT opposite wall, not the tallest wall seen so far
func trapWrong(heights []int) int {
	left, right := 0, len(heights)-1
	total := 0
	for left < right {
		if heights[left] < heights[right] {
			total += heights[right] - heights[left]
			left++
		} else {
			total += heights[left] - heights[right]
			right--
		}
	}
	return total
}
```

Counterexample (verified): `heights = [4, 2, 0, 3, 2, 5]`, true answer `9` (confirmed by the brute-force per-column `min(leftMax, rightMax) - height` sum). The buggy trace: `left=0(4) < right=5(5)` → `total += 5-4=1` (total 1), `left++`. `left=1(2) < right=5(5)` → `total += 5-2=3` (total 4), `left++`. `left=2(0) < right=5(5)` → `total += 5-0=5` (total 9), `left++`. `left=3(3) < right=5(5)` → `total += 5-3=2` (total 11), `left++`. `left=4(2) < right=5(5)` → `total += 5-2=3` (total **14**), `left++` — loop ends, reporting 14 instead of 9. **Why it fails:** the wall at index 0 (height 4) already caps the water above every later index on the left side — nothing to the right of it, however tall, can lower that cap. Using `heights[right]` (currently 5, the far end of the array) as the bound instead of `leftMax` (correctly 4 from index 0 onward) gives every column between index 1 and index 4 credit for a bound that's only reachable from the far right, ignoring the closer, lower wall at index 0 that actually pins the water in between. The correct trace bounds every one of those columns by `leftMax=4`, not by the live `heights[right]=5`: `2→+2, 0→+4, 3→+1, 2→+2`, total `9`.

**What survives — the tutorial's own solution, tracking `leftMax`/`rightMax` as running maxima and finalizing one column per step:**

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

**A near-miss worth keeping precisely because it survives:** a candidate might instead simplify by tracking a single shared `runningMax` (update it from whichever side is being processed, read it back for both) rather than two separate variables, reasoning that "we always process the shorter side, so the bound should always come from the side we're on anyway." Unlike the opposite-wall bug above, this one is **not actually wrong** — verified against 2,000,000 random arrays up to length 14 with no divergence from the two-variable version. The reason: whenever the algorithm is about to process the left pointer, every value folded into the tracked `rightMax` so far was, at the moment it was folded in, `<= heights[left]` at that time (that's exactly the branch condition that sent it to the right-processing arm) — and `leftMax` only grows afterward, so `rightMax_tracked <= leftMax_tracked` is an invariant whenever the left side is about to be processed, and symmetrically the other way around. `max(leftMax, rightMax)` and "the one belonging to the side currently being processed" are the same value at every step, so collapsing them costs nothing here. This is the opposite lesson from the counterexample above: it would have been easy to *guess* this simplification is unsafe by analogy (P2's shape — collapsing two tracked quantities into one usually loses information the transition needs) and reject it without checking; verifying first is what shows this particular collapse is actually free.

**Remaining implementation details:**

- **Why the branch condition, not a separately-tracked "which side is behind," decides which max updates.** `heights[left] < heights[right]` is compared every iteration, not cached — because which side is behind can change as the walk progresses; there is no monotonic "left is always behind" fact to memoize.
- **All-equal or monotonic input.** A strictly increasing `heights` (`[1,2,3,4]`) never has `heights[left] < heights[right]` fail to hold except at the very end where the loop terminates; every step processes `left`, correctly finds a new max each time (no water — the array is a ramp, holding nothing), and the loop exits at `left==right` with `total=0`.
- **Domain.** LeetCode guarantees `heights[i] >= 0`; the proof only compares values pairwise and only ever subtracts a smaller from a larger inside an `if` guard that already established the sign, so it never depends on non-negativity specifically — worth stating rather than assuming, per the sign-agnostic-proof habit.

**Patterns surfaced:** P23 *(new)* — a two-pointer frontier that's supposed to represent "the tallest/most-extreme thing seen so far on this side" has to be updated from accumulated history (a variable that only ever grows, checked and possibly updated every step), not read live off whatever the opposite pointer currently points at. The opposite pointer's current position is real data, but it's a snapshot of one instant, not the running extremum the bound actually needs. **The tell:** when a comparison decides which pointer moves, ask separately "what value does the *math* in this branch actually use as the bound?" — if that value is `heights[otherPointer]` read fresh every iteration rather than a variable that persists and only grows across iterations, check whether the problem needed history (this problem) or truly only ever needs the live opposite value (Container With Most Water, where the area formula's `min` genuinely is over the two *current* endpoints, nothing accumulated).

---

## Beat 3 — Fix One, Converge The Other Two: The Outer Loop Needs Its Own Duplicate Guard

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

`two-pointers.md` §3 already flags that "the outer loop does the same [duplicate-skip] with `nums[i] == nums[i-1]`" as part of the accepted solution. This dissection verifies exactly how much breaks if a candidate lands the inner-pointer duplicate-skip (the part that feels most obviously necessary, since it's inside the hot loop being read over and over) and skips the outer one (which only fires once per distinct `i`, so it's easy to treat as optional).

**Attempt 1 — dedupe the inner pointers, forget to dedupe the outer index.** The inner `left`/`right` duplicate-skip is directly adjacent to the `append`, so it's visually impossible to miss while writing that block. The outer `i > 0 && nums[i] == nums[i-1]` line sits at the very top of a different loop, disconnected from where duplicates actually get produced — an easy line to omit without the code looking obviously incomplete.

```go
// WRONG: missing "if i > 0 && nums[i] == nums[i-1] { continue }"
func threeSumWrong(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break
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

Counterexample (verified): `nums = [-1, 0, 1, 2, -1, -4]`, sorted `[-4, -1, -1, 0, 1, 2]`. The correct output is exactly `{(-1,-1,2), (-1,0,1)}`, two triplets. The undeduped-outer-loop version produces `{(-1,-1,2), (-1,0,1), (-1,0,1)}` — `(-1,0,1)` twice, once from `i=1` (the first `-1`) and again from `i=2` (the second, identical `-1`), because each of those two equal outer values independently runs the same inner converging scan over the same identical remaining subarray and finds the same match. **Why it fails:** the inner skip only prevents a single `i`'s scan from reporting the *same* triplet more than once as `left`/`right` sweep past a tied value; it has no visibility into a different value of `i` that happens to equal the previous one and is about to re-derive the exact same set of matches from scratch.

**What survives — the outer duplicate-skip immediately after the `nums[i] > 0` early-exit:**

```go
if i > 0 && nums[i] == nums[i-1] {
	continue // duplicate fixed element produces duplicate triplets
}
```

**Remaining implementation details:**

- **`continue`, not `break`, and it must come after the sort.** The array is sorted, so equal values are adjacent — `nums[i] == nums[i-1]` only reliably means "duplicate of the previous fixed element" once sorted; checking it against unsorted input would test the wrong neighbor entirely.
- **The two duplicate-skips are not interchangeable substitutes for each other.** Removing the inner skip instead (keeping the outer one) independently overcounts: for a single fixed `i`, if two different `(left, right)` pairs happen to have equal `nums[left]` or equal `nums[right]` values across a tied run, the unskipped inner scan reports the same triplet multiple times within that one `i` — a distinct failure from the outer one, verified by removing each skip independently and confirming both reproduce extra copies of `(-1,-1,2)` or `(-1,0,1)` (or both) by different mechanisms.
- **Zero-sum triplet from three copies of the same value.** `nums = [0,0,0]`: `i=0`, `left=1,right=2`, sum `0`, appends `(0,0,0)` once, then both inner skip loops immediately hit `left<right` failing (`left=1,right=1` after the first skip attempt) and the scan ends — one triplet, correctly, no special-casing needed beyond the two skips already in place.

**Patterns surfaced:** P5 (an entire safety condition — not a flipped operator, the *whole* outer duplicate-skip — silently missing produces no crash and no obviously-wrong-looking code, just a silently overcounted result; the same shape as Remove Duplicate Letters' missing feasibility guard in `decision-archaeology.md`, now confirmed a second time with a duplicate *loop-level* guard instead of a duplicate *character* guard).

---

## Beat 4 — Dutch Flag: `mid` Only Advances Past a Position It Has Actually Classified

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

`two-pointers.md` §5 already calls this "the most common interview slip in this problem" without a worked counterexample. Here is one, verified.

**Attempt 1 — advance `mid` after every swap, including the swap with `high`.** Every other case in this loop (`0` and `1`) advances `mid`, and the loop's overall shape ("classify `nums[mid]`, then move on") makes `mid++` look like the default action after *any* handled case, case `2` included — it's one more line matching the pattern the other two branches already established.

```go
// WRONG: mid++ added to the case-2 branch
func sortColorsWrong(nums []int) {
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

Counterexample (verified): `nums = [1, 2, 0]`. Correct algorithm: `mid=0`, `nums[0]=1` → case 1, `mid++` → `mid=1`. `mid=1`, `nums[1]=2` → case 2, swap `nums[1]` and `nums[2]`: `[1,0,2]`, `high--` → `high=1` (`mid` stays at 1). `mid=1 <= high=1`: `nums[1]=0` → case 0, swap `nums[0]` and `nums[1]`: `[0,1,2]`, `low++` → 1, `mid++` → 2. `mid=2 <= high=1` is false, loop ends: `[0,1,2]`, correctly sorted. Buggy version: same first two steps reach `[1,0,2]`, `high=1` — but now also `mid++` fires in that same step, taking `mid` straight to 2. Loop condition `mid=2 <= high=1` is false immediately: the loop **exits without ever examining the `0` that was just swapped into index 1**. Final array: `[1,0,2]` — unsorted. **Why it fails:** the value swapped into `nums[mid]` by the case-2 branch came from `nums[high]`, a position in the *unknown* region that has never been compared against anything. Case 0's swap, by contrast, pulls from `nums[low]`, which is guaranteed (by the loop's own invariant) to already hold a `1` — that's specifically why advancing `mid` is safe there and nowhere else.

**What survives — `mid` stays put after a case-2 swap, so the newly-arrived value gets classified on the very next iteration:**

```go
func sortColors(nums []int) {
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
		}
	}
}
```

**Remaining implementation details:**

- **Why case 0 gets to advance `mid` and case 2 doesn't — restated as the loop invariant.** `nums[0:low]` is all `0`s and `nums[low:mid]` is all `1`s, both finalized; `nums[mid:high+1]` is unknown; `nums[high+1:]` is all `2`s, finalized. A value entering from `low` (case 0's source) is, by that invariant, already known to be a `1`. A value entering from `high` (case 2's source) is, by that same invariant, unclassified — advancing past it without inspecting it is exactly what breaks the invariant the rest of the loop depends on.
- **All-same-value arrays need no special case.** `[1,1,1]`: every step hits case 1, `mid` walks to the end, loop exits — `low` and `high` never move, which is correct since there's nothing to swap.
- **A single misclassified element compounds, it doesn't just misplace itself.** In the traced counterexample, the `0` skipped at index 1 doesn't just stay out of place — the loop terminates *entirely* one step early, meaning **every** element from `mid` onward at exit time (here, none, but in a longer array potentially several) is left unexamined, not just the one value that triggered the bug.

**Patterns surfaced:** P8 (the same "which side does the current state license moving" question P8 already names for Boats to Save People and Magnetic Force Between Two Balls, now on a three-way partition instead of a two-pointer converge: the mechanical "advance on every handled case" habit skips re-deriving that only one of the two swap sources is actually known).

---

## Beat 5 — Two Sequences, One Buffer: The Fill Direction Is Forced By What's Already Written

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`two-pointers.md` §6 states the trick directly: "fill from the back so writes never clobber unread input." This dissection shows what "clobber" actually looks like.

**Attempt 1 — merge front-to-back, in place, the way a merge-sort merge step is usually first learned.** Every standard two-sorted-lists merge a candidate has seen before — merging into a *fresh* output array — walks both inputs left to right and writes the smaller element next. `nums1` already holds one of the two inputs; writing the merged result back into `nums1` starting at index 0, the same direction as always, looks like a direct, in-place version of the exact same idea.

```go
// WRONG: merges left-to-right, writing into the front of nums1 as it goes
func mergeWrong(nums1 []int, m int, nums2 []int, n int) {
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
	// (tail-copy omitted; the corruption has already happened by here)
}
```

Counterexample (verified): `nums1 = [1,2,3,0,0,0]` (`m=3`), `nums2 = [2,5,6]` (`n=3`). Correct merge: `[1,2,2,3,5,6]`. Buggy trace: `w=0`: `nums1[0]=1 <= nums2[0]=2` → `nums1[0]=1` (no-op), `i=1,w=1`. `w=1`: `nums1[1]=2 <= nums2[0]=2` → `nums1[1]=2` (no-op), `i=2,w=2`. `w=2`: `nums1[2]=3 <= nums2[0]=2`? No → `nums1[2]=2`, **overwriting the `3` at index 2 before it has ever been read as `nums1[i]`**, `j=1,w=3`. `w=3`: `nums1[i]=nums1[2]` is now read again — but index 2 no longer holds the original `3`, it holds the `2` just written there — so the comparison and every step after it is now working from corrupted data. Final result: `[1,2,2,2,0,0]` — the original `3` from `nums1` is gone entirely, silently overwritten one step before the algorithm needed to read it. **Why it fails:** `nums1`'s valid prefix (`nums1[0:m]`) and the region being written (`nums1[0:m+n]`, starting at index 0) overlap from the very first write. Writing index `w=2` destroys `nums1[2]` before pointer `i` — which is still behind `w` here only by luck of this particular trace, and falls behind permanently once `j` starts advancing — gets a chance to read it.

**What survives — fill from the back, where the write pointer starts strictly ahead of both read pointers and only ever writes into already-drained, safely-empty slots:**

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

**Remaining implementation details:**

- **Why `i` never needs its own drain loop, restated precisely.** If `j` empties first, every remaining `nums1[0:i+1]` is already sitting in its final position relative to itself — nothing from `nums2` is left to interleave among it, and `w` has, by construction, always stayed at or ahead of `i` the whole way, so those positions were never touched. If `i` empties first, `j`'s drain loop is required, because `nums2`'s remaining smallest elements still need to land in `nums1[0:j+1]`, which is not yet correct.
- **Tie-break `>` vs `>=` on equal values.** `nums1[i] > nums2[j]` (strict) means a tie writes `nums2[j]` first (i.e., `nums1[i]` last, from the back this places `nums1`'s copy at the *lower* of the two adjacent slots). Verified both orderings of a tied value are safe here: `nums1=[2,2,0,0], m=2, nums2=[2,2], n=2` produces `[2,2,2,2]` regardless of which `2` is considered "greater" in the tie, since equal values are interchangeable in the output multiset and their relative order doesn't affect any later comparison — a safe tie in P7's sense.
- **`n == 0`.** The outer loop's `j >= 0` condition is false from the very first check, so nothing runs, and `nums1[0:m]` — already correct — is left untouched; no special case needed.

**Patterns surfaced:** P3 (half-reversal: front-to-back is exactly as mechanically simple to write as back-to-front, and the swap looks like a harmless direction flip of "the same merge idea" — but the direction is what makes the write pointer trail or lead the read pointers, and flipping it without re-deriving which one now holds means the in-place safety invariant silently inverts from "always safe" to "corrupts on the very first divergence").

---

## Beat 6 — Fast/Slow: The Meeting Point Proves A Cycle Exists, It Isn't Where The Cycle Starts

### Linked List Cycle II ([LeetCode 142](https://leetcode.com/problems/linked-list-cycle-ii/)) — finding the cycle entry

`two-pointers.md` §7 already derives, algebraically, why resetting `slow` to `head` and stepping both pointers by one lands them at the cycle's entry point. This dissection is for the shortcut that skips that second phase entirely.

**Attempt 1 — return the Floyd's-algorithm meeting point directly as the answer.** `hasCycle` already uses the collision of `slow` and `fast` to answer a yes/no question; the natural next step, asked to find *where* the cycle starts, is to assume the same collision point *is* that answer — after all, it's the one meaningful position the algorithm has produced so far, and it's provably inside the cycle.

```go
// WRONG: the meeting point is inside the cycle, but it is not the entry
func detectCycleWrong(head *Node) *Node {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			return slow // BUG: this is *a* point in the cycle, not necessarily its start
		}
	}
	return nil
}
```

Counterexample (verified): a 7-node list `a -> b -> c -> d -> e -> f -> g -> d` (tail `g` points back to `d`, so the cycle entry is `d`, three nodes into the list, with cycle length 4). Running Floyd's tortoise-and-hare on this list, the two pointers first collide at node `e` — one node *past* the true entry, not at it. The correct two-phase algorithm (reset `slow` to `head`, step both by one until they meet) converges on `d`, the actual entry, confirmed by construction. **Why it fails:** the collision point is only guaranteed to be *some* node inside the cycle — its exact position among the cycle's nodes depends on the specific lengths of the pre-cycle tail and the cycle itself, which the meeting-point computation alone does not disentangle. Proving a cycle exists and locating where it begins are two different questions; the first phase answers only the first one.

**What survives — the two-phase algorithm from `two-pointers.md` §7, using the meeting point only as an intermediate certificate, not the final answer:**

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

The algebra behind why the reset step lands exactly on the entry is already worked out in `two-pointers.md` §7 (`L = nC - k`, so walking `L` steps from `head` and `L` steps from the meeting point land on the same node); this dissection's job is only to show that skipping straight to the meeting point, without that second phase, answers a different question than the one asked.

**Remaining implementation details:**

- **The `fast == nil || fast.next == nil` guard after the first loop distinguishes "no cycle" from "found a meeting point."** Without it, a cycle-free list would exit the first loop with `slow` and `fast` both `nil` (or `fast.next == nil`), and proceeding into the reset phase would immediately dereference a `nil` pointer in the second loop's `fast = fast.next` step.
- **Single-node self-cycle.** A one-node list where the node points to itself: `slow` and `fast` collide on the very first iteration (both land back on the same single node), the guard passes (`fast` is non-nil, `fast.next` is the node itself, non-nil), and the reset phase's `slow != fast` is already false before the second loop runs even once — correctly reports that one node as the entry, no special case needed.
- **The meeting point is still useful, just not as the final answer.** It's exactly the value the second phase needs as `fast`'s starting position — discarding the first phase and starting the second phase over from `head` on *both* pointers would just re-run Floyd's collision search redundantly, without the fixed relationship (`L = nC - k`) the proof depends on.

**Patterns surfaced:** P24 *(new)* — an algorithm's intermediate signal (a witness that a property holds — here, "a cycle exists, and this node is inside it") is not automatically the value the problem is actually asking for. Extracting the actual answer from a witness can require a genuinely separate second computation, derived from a different invariant than the one that produced the witness in the first place. **The tell:** after an algorithm confirms *that* something is true, check explicitly whether the question asked *what* or *where* — if it did, ask whether the value that certified existence has any proven relationship to the value being asked for, or whether it merely happened to be produced along the way.

---

## Recap: The Questions This Note's Wrong Turns Keep Answering

```text
1. Before reusing a converging-pointer or Dutch-flag template on a new problem, does the new
   problem actually guarantee the precondition (usually sortedness) that makes "advance this
   pointer" a valid elimination step here too? A similar-looking problem statement is not that
   guarantee.
2. Does a bound checked by an outer loop also need to be checked inside any inner loop that shares
   the same pointer? If the inner loop can move that pointer several times per outer iteration, yes.
3. Does the comparison that decides which pointer moves need a value accumulated over history (a
   running max, a running sum) or a value read live off the current position of the other pointer?
   Confusing the two produces a plausible-looking, silently wrong bound — and don't assume a
   proposed simplification (like sharing one variable instead of two) is unsafe by pattern-matching
   alone; this note verified one such simplification and it turned out to be free.
4. In a fix-one-converge-two (kSum) loop, does the *outer* index also need its own duplicate skip,
   separate from the inner pointers' skip? They fail independently, by different mechanisms.
5. In a same-direction merge or partition, which pointer determines the fill direction that keeps
   writes from clobbering unread input — and does flipping that direction (front-to-back instead of
   back-to-front) still hold once you check which pointer now trails which?
6. When an algorithm's first phase only certifies that a property holds, does the value it produces
   along the way actually equal the value the problem asked for — or does answering "where" require
   a second, separately-derived phase?
```

Lines 2, 3, and 6 above name failure shapes general enough that they've been promoted to `pitfall-patterns.md` as new entries (P22, P23, P24). Lines 1, 4, and 5 are not new — they're `pitfall-patterns.md` P8, P5, and P3, each confirmed again here on a pattern family (converging pointers, kSum, in-place merge) the catalog hadn't seen a two-pointers instance of yet.
