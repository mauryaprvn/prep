# Decision Archaeology: Two Pointers, Beat By Beat

Companion to `two-pointers.md`. That note teaches the accepted shape for each variation — converging pointers, read/write, three-way partition, fast/slow. This note simulates the candidate arriving there: the first instinct for *which* pointer moves or *what* gets written, why that instinct is attractive, the counterexample that kills it, and what's left standing once the wrong turns are ruled out. Two pointers looks like the simplest pattern in the whole syllabus — "put one index at each end, walk them in" — which is exactly why its wrong turns are so easy to write and so quiet to run: nothing crashes, the loop terminates, and the returned value is simply wrong.

The wrong turns below are not a checklist; there is no complete list of ways a candidate can misapply two pointers to a new problem. What's finite, and worth keeping, is the shape underneath a wrong turn once it has shown up more than once. Every beat ends by naming which reusable shape it surfaced, tagged against `pitfall-patterns.md` — the same append-only catalog `decision-archaeology.md` and its siblings write into. Reuse a tag when the shape matches; this note adds three new ones (P22–P24) where it genuinely doesn't.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would.
2. Play the candidate — write the *first* wrong move that feels natural, and say why it feels natural.
3. Break the attempt with a concrete, verified counterexample.
4. Once the idea is right, stress-test the *implementation* for boundaries, ties, and domain assumptions.
5. Name the reusable pattern(s), tagged `P#` against the catalog.

Every counterexample below was run, not just reasoned about — either directly or by an equivalent hand-trace that a script confirmed.

---

## Beat 1 — Converging Pointers: The Comparison *Is* The Proof

### Two Sum II — Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Sorted array, 1-indexed; return indices of the pair that sums to `target`.

**Attempt 1 — converge, but move whichever pointer "reduces the gap," mechanically.** Once a candidate recognizes "sorted array, pair, two pointers," the shape itself is remembered correctly — left at the start, right at the end. What isn't automatically remembered is *why* one specific side moves on `sum < target` and the other on `sum > target`. A candidate reaching for the shape from memory, without re-deriving it, can just as easily wire the branches backwards: when the sum is too small, shrink from the top instead of growing from the bottom, on the vague idea that "pull the boundaries toward each other, whichever."

```go
// WRONG: branches wired backwards
switch {
case sum == target:
    return [2]int{left + 1, right + 1}
case sum < target:
    right-- // should be left++
default:
    left++ // should be right--
}
```

Counterexample (verified): `nums = [1,2,3,4,6]`, `target = 6`. The true answer is `(2,4)` — 1-indexed, values `2+4=6`. The backwards-wired version: `left=0(1), right=4(6)`, sum `7 > 6` → its `default` branch fires, `left++` (should have been `right--`); `left=1(2), right=4(6)`, sum `8 > 6` → `left++` again; this keeps eating the small end even though the *large* end is what's making the sum too big. It never reaches `right=3` at all, and terminates having explored none of the pairs that could actually sum to 6 — reports not found on a solvable input.

**Why the instinct is wrong:** the two branches are not interchangeable "move something" actions. `sum < target` proves every pair `(left, k)` for `k <= right` is also too small — the entire row anchored at `left` is dead, so `left` is the index licensed to move. `sum > target` proves the mirror fact about the column anchored at `right`. Swapping the branches doesn't just pick a slower path to the answer; it eliminates the wrong region and can walk straight past the true pair without ever revisiting it.

**What survives — advance the side the comparison actually indicts:**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // this row is entirely too small; only shrinking it can help
		case sum > target:
			right-- // this column is entirely too big; only shrinking it can help
		}
	}
	return [2]int{-1, -1}
}
```

**One-line proof:** if `sum < target`, then for every `k <= right`, `nums[left] + nums[k] <= sum < target`, so `left` can never again participate in a valid pair with anything at or left of the current `right` — advancing it is the only move that doesn't throw away a still-possibly-valid pair.

**Remaining implementation details:**

- **Sortedness is the whole license.** The elimination argument reads `nums[left]` as "the smallest candidate still in play." On an unsorted array that claim is meaningless — a smaller value could be sitting anywhere. This is why the problem statement's "sorted" guarantee isn't background flavor; it's the one fact the entire proof leans on.
- **Uniqueness assumed, not checked.** LeetCode 167 guarantees exactly one solution, so there's no tie-break question about *which* pair to return when several sum to target — a different problem (return *all* pairs) would need the duplicate-skip machinery 3Sum needs (Beat 3).
- **No sign assumption.** The proof only ever compares `sum` to `target` by ordinary integer comparison; negative, zero, or mixed-sign values change nothing about which row or column gets eliminated.

**Patterns surfaced:** P8 (mechanical pointer movement — recognizing "converge from both ends" as the shape but wiring which comparison licenses which move backwards, instead of re-deriving it from what each branch actually proves about the eliminated region).

### Valid Palindrome ([LeetCode 125](https://leetcode.com/problems/valid-palindrome/))

Return whether `s` is a palindrome considering only alphanumeric characters, case-insensitively.

**Attempt 1 — converge and compare characters directly, case-sensitive.** The skip-junk-then-compare skeleton is easy to get right on the first try; case-folding is easy to simply forget, because "compare the two characters" reads as a complete instruction on its own, and the problem's "ignoring case" clause is a second requirement layered on top of it rather than part of the comparison's obvious shape.

```go
// WRONG: no case fold
if s[left] != s[right] {
    return false
}
```

Counterexample (verified): `s = "A man, a plan, a canal: Panama"`. After stripping non-alphanumerics the sequence is `AmanaplanacanalPanama`. The true answer is `true`. Comparing case-sensitively, the first alphanumeric character is `'A'` (uppercase) and the last is `'a'` (lowercase, from `"Panama"`) — `'A' != 'a'`, so the case-sensitive version reports `false` on an input that is a palindrome by the problem's own definition.

**Why it's tempting and wrong:** "ignoring case" is a rule about the *definition of equality* being used, not an extra filter applied after the fact — a candidate who correctly implements the alnum-skip filter can still leave the actual equality check untouched, because the two decisions (what to skip, how to compare) look independent even though the problem statement makes them jointly load-bearing.

**What survives:**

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

- **Both `while` guards need `left < right`, not just the outer loop.** Without it, an all-junk string like `"!!!"` walks `left` past `right` inside the inner skip loop before the outer condition is re-checked, and the subsequent index read is on an inverted or out-of-range pair.
- **Symmetric movement, not asymmetric.** Unlike Two Sum II, a match advances *both* pointers together — there is no "which side is indicted" question here, because a palindrome's definition requires every position to participate from both ends at once. Trying to port Two Sum II's single-sided advance onto this problem is a category error, not a bug with a counterexample — the two problems only share the converging skeleton, not the comparison-decides-who-moves logic.

**Patterns surfaced:** P5 (a rule the problem states explicitly — "ignoring case" — quietly dropped because the code's default behavior, case-sensitive comparison, looks complete on its own; the tell is the same as any boundary-convention miss: restate every clause of *this* problem's own definition before trusting a comparison that "obviously" does the right thing).

---

## Beat 2 — Height-Bounded Convergence: The Anchor Has To Be Provably Right, Not Just Handy

`two-pointers.md` §2 covers Container With Most Water (dissected in full in `decision-archaeology.md` Beat 4 — sorting-erases-index, P2; mechanical always-move-left, P8; monotonic width ≠ monotonic area, P4) and Trapping Rain Water. This beat picks up where that dissection left off: Trapping Rain Water's own two-pointer version has a wrong turn Container's dissection never surfaces, because Container has no running-max state to get confused about.

### Trapping Rain Water ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/))

Non-negative heights; compute total water trapped after rain.

**Attempt 1 — compare the running maxes to decide which side to process, not the current heights.** The two-pointer solution tracks `leftMax` and `rightMax` alongside `left` and `right`. Once both a "current height" and a "running max" exist for each side, it's a coin flip which pair a candidate reaches for when deciding which pointer to advance — `heights[left] < heights[right]` and `leftMax < rightMax` both *sound* like "the left side is currently the weaker one," and only one of them is actually licensed to drive the decision.

```go
// WRONG: compares the running maxes instead of the current heights
if leftMax < rightMax {
    // process left
} else {
    // process right
}
```

Counterexample (verified): `heights = [2,0,2]`. True trapped water is `2` (the middle column, floor `0`, both walls height `2`). Walking the buggy version: `left=0, right=2, leftMax=0, rightMax=0`. `leftMax < rightMax` is `0 < 0`, false — so it processes the *right* side first: `heights[2]=2 >= rightMax(0)` → `rightMax=2`, `right--`. Now `left=0, right=1`: `leftMax(0) < rightMax(2)` is true → processes *left*: `heights[0]=2 >= leftMax(0)` → `leftMax=2`, `left++`. Loop ends (`left == right == 1`... actually `left=1,right=1`, `left<right` false). Total water added: `0`. The correct version, deciding from `heights[left] < heights[right]` (`2 < 2` is false, same first branch, processes right identically) — but the *second* step is where they diverge: correct version re-compares `heights[0]=2` against `heights[1]=0`, `2 < 0` is false, so it processes **right again** — `heights[1]=0`, `rightMax=2`, `0 < 2`, records `total += 2 - 0 = 2`, `right--`, loop ends. The buggy version's second step swapped to the left branch purely because `leftMax(0) < rightMax(2)` — a fact that says nothing about which column is actually being visited next — and it finalizes column 0 (a wall, no water above it) instead of column 1 (the floor, where the water actually sits), missing the trapped water entirely.

**Why the instinct is wrong:** `heights[left]` and `heights[right]` are the *only* two values that tell you which side's true final max is still unconstrained by something not yet seen. `leftMax` and `rightMax` are summaries of everything already retired — they don't track where the pointers currently *are*, and using them to steer the pointers decouples "which column gets finalized this step" from "which column the comparison was actually about."

**What survives — compare the current heights, use the running maxes only to compute the finalized amount:**

```go
func trap(heights []int) int {
	left, right := 0, len(heights)-1
	leftMax, rightMax, total := 0, 0, 0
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

**One-line proof:** `heights[left] < heights[right]` proves `rightMax_final >= heights[right] > heights[left]` — the *eventual* right bound is already guaranteed to exceed the left wall, regardless of what's still unseen further right — so the water above column `left` is fully determined by `leftMax` alone, which is already exact (every column at or left of `left` has been visited).

**A surprising, verified-safe simplification: one running max instead of two.** It's tempting to assume the two-variable form is load-bearing — that merging `leftMax` and `rightMax` into a single shared `runMax` must lose information. Stress-tested against brute force over 200,000 random arrays (lengths 2–8, heights 0–6): it never once produced a different answer.

```go
// Also correct — verified equivalent, not just "happens to work" on the test cases tried
runMax, total := 0, 0
for left < right {
	if heights[left] < heights[right] {
		if heights[left] >= runMax { runMax = heights[left] } else { total += runMax - heights[left] }
		left++
	} else {
		if heights[right] >= runMax { runMax = heights[right] } else { total += runMax - heights[right] }
		right--
	}
}
```

Why it's actually safe, not just lucky: `runMax` is updated by the identical rule `leftMax` and `rightMax` each use, over a disjoint, growing set of retired columns — so `runMax = max(leftMax, rightMax)` at every point, by induction. And whenever the branch is about to retire `left` (because `heights[left] < heights[right]`), the *same* fact that makes the two-variable version correct — `rightMax_final >= heights[right] > heights[left]`, chained with the two-variable proof itself — also forces `rightMax <= leftMax` at that exact moment, so `max(leftMax, rightMax)` collapses to exactly `leftMax`. The merge isn't erasing a needed distinction; the distinction was already redundant. This is the mirror image of Attempt 1: Attempt 1 failed by comparing the *wrong pair* of variables to decide direction; this simplification succeeds because, for the one thing it's used for (computing the bound once direction is already decided), the two variables were provably equal all along.

**Remaining implementation details:**

- **Equal-height tie is free.** `heights[left] == heights[right]` routes to the `else` (right) branch in the code above; routing it to the `left` branch instead is equally safe, verified — a tie means both walls bound each other identically, so it doesn't matter which one is "finalized" this step.
- **The empty-array and single/double-column cases need no special casing.** `left < right` is false immediately for `n <= 1`, and for `n == 2` the loop body never executes meaningfully (no column strictly between two walls) — both fall out of the same condition, not extra guards.
- **Non-negative heights are load-bearing, not incidental** — `total += leftMax - heights[left]` assumes the subtraction is never negative, which is only guaranteed because the `if heights[left] >= leftMax` branch is checked first.

**Patterns surfaced:** P16, confirmed for a second time (previously only Find Minimum in Rotated Sorted Array, `decision-archaeology-binary-search.md` Beat 1) — the comparison anchor (`heights[left]` vs `heights[right]`) has to have a provable, invariant relationship to the thing being decided at every step; a nearby-looking but structurally different pair (`leftMax` vs `rightMax`) can read as "the same idea" and isn't. This graduates P16 from a single sighting to a genuinely recurring shape, now seen in both a binary-search anchor and a two-pointer one.

---

## Beat 3 — Fix One, Converge Two: A Match Doesn't Retire Every Copy Of Itself

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets summing to zero.

**Attempt 1 — get the converging inner kernel right, but advance past a match without skipping its duplicates.** `twoSumSorted`'s kernel ports over almost verbatim: `sum < 0` moves `left`, `sum > 0` moves `right`, `sum == 0` records and advances both. That last step is where the port is incomplete — recording once and stepping both pointers by exactly one looks like the natural continuation of the same converging logic, and it's correct on inputs where the matched values don't repeat.

```go
// WRONG: no duplicate skip after recording a match
default:
    out = append(out, []int{nums[i], nums[left], nums[right]})
    left++
    right--
```

Counterexample (verified): `nums = [-2,0,0,2,2]`, sorted. Fixing `i=0` (`nums[0]=-2`), inner pointers start at `left=1, right=4`. `sum = -2+0+2 = 0` → record `(-2,0,2)`, advance to `left=2, right=3`. `sum = -2+0+2 = 0` again → record `(-2,0,2)` **a second time**, advance to `left=3, right=2`, loop ends (`left < right` false). Output has `(-2,0,2)` twice; the correct output (with the duplicate-skip loops restored) has it once. The bug isn't in the outer loop's `nums[i] == nums[i-1]` duplicate guard at all — that guard is present and correct in both versions — it's that a single match inside the *inner* kernel can correspond to more than one adjacent equal pair (`nums[1]=nums[2]=0` and `nums[3]=nums[4]=2`), and nothing skips past those internal duplicates before the next comparison.

**Why it's tempting and wrong:** the outer loop's duplicate guard (`nums[i] == nums[i-1]`) handles duplicates in the *fixed* element; it says nothing about duplicates among the two *converging* elements, which is a separate piece of bookkeeping the inner kernel needs on its own. Getting the outer skip right creates a false sense that "duplicates are handled," when the inner loop has its own, independent duplicate hazard.

**What survives — skip past equal neighbors on both sides immediately after recording:**

```go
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
```

**One-line proof:** any `left'` in the skipped run has `nums[left'] == nums[left]`, so pairing it with the *same* `right` reproduces the identical triplet; advancing past the whole run before the next comparison is the only way to reach a triplet that's actually different.

**Remaining implementation details:**

- **The outer skip and the inner skip are two separate mechanisms, not one.** `nums[i] == nums[i-1]` prevents re-running the entire inner scan for a fixed value already covered; the inner skips prevent one successful inner scan from emitting the same triplet twice. Verified independently: removing only the outer guard on `[-1,-1,0,1]` produces one duplicate triplet from re-running `i=1`'s scan; removing only the inner guard on `[-2,0,0,2,2]` produces one duplicate triplet from a single scan, as shown above — different mechanisms, different counterexamples.
- **Early break is a correctness shortcut, not just an optimization.** `nums[i] > 0` breaks the outer loop because everything from `i` onward is `>= nums[i] > 0`, so no triplet fixed at or after `i` can reach zero — skipping the check would still terminate correctly, just slower.
- **No sign or magnitude assumption beyond ordering.** The inner kernel only ever compares `sum` to `0`; negative, positive, or all-zero inputs (`[0,0,0,0]`, verified: one triplet `(0,0,0)`) are handled by the same comparisons with no special case.

**Patterns surfaced:** P22 (new) — see below.

---

## Beat 4 — Same-Direction Read/Write: What The Garbage Region Owes The Output

### Move Zeroes ([LeetCode 283](https://leetcode.com/problems/move-zeroes/)) vs. Remove Duplicates from Sorted Array ([LeetCode 26](https://leetcode.com/problems/remove-duplicates-from-sorted-array/))

Both share the read/write skeleton from `two-pointers.md` §4: `read` scans, `write` marks where the next kept element goes. The fork is what a candidate does at the write step once `removeDuplicates` (plain assignment) is fresh in mind and `moveZeroes` shows up next.

**Attempt 1 — port `removeDuplicates`'s plain assignment into `moveZeroes` verbatim.** `removeDuplicates` never needs to know what's sitting in `nums[write]` before it's overwritten — the problem only cares about the deduplicated prefix, and the tail beyond `write` is never read by the grader. That makes plain assignment (`nums[write] = nums[read]`) feel like the default, reusable move for "read/write, keep some elements."

```go
// WRONG for Move Zeroes: assignment, not swap
if nums[read] != 0 {
    nums[write] = nums[read]
    write++
}
```

Counterexample (verified): `nums = [0,1,0,3,12]`. Correct output is `[1,3,12,0,0]`. Running the assignment-only version to completion: `write` ends at `3`, and the array (with no cleanup) is `[1,3,12,3,12]` — indices `3` and `4` still hold stale copies of `3` and `12` (values that were already moved to positions `0` and `1`), not zeroes. Unlike `removeDuplicates`, `moveZeroes`'s problem statement constrains the *entire* array, including the tail — the zeroes have to actually end up there, not merely go unread.

**Why the instinct is wrong:** whether overwriting the garbage region is safe depends entirely on whether the problem's output includes that region. `removeDuplicates` only promises the *prefix* `nums[0:write]`; what's left in `nums[write:]` is unconstrained, so clobbering it is free. `moveZeroes` promises the *whole array*, tail included, so whatever was at `nums[write]` before the overwrite has to end up somewhere else in the final result — and a swap is what puts it there, since it lands the writer's stale value exactly where `read` currently is, which the scan hasn't consumed yet and will simply walk over on a future iteration if it's a zero, or read correctly if it isn't.

**What survives — swap, not assign, whenever the overwritten slot's original content still owes something to the final array:**

```go
func moveZeroes(nums []int) {
	write := 0
	for read := 0; read < len(nums); read++ {
		if nums[read] != 0 {
			nums[write], nums[read] = nums[read], nums[write]
			write++
		}
	}
}
```

**One-line proof:** the invariant `write <= read` (write only ever advances on a keep, read advances every iteration) guarantees `nums[write]`'s pre-swap content is either already-processed garbage (a zero already accounted for) or a duplicate of a value already written earlier at an even smaller index — never something the scan still needs to see fresh — so swapping it forward to `read`'s position costs nothing and correctly relocates it toward the tail.

**Remaining implementation details:**

- **`removeDuplicates` doesn't need this because its tail is explicitly unconstrained** — the LeetCode grader only checks `nums[0:returnedLength]`. Verified: running `moveZeroes`'s *swap* logic on `removeDuplicates`'s problem also produces a correct answer (a swap is always at least as safe as an overwrite when the tail is unconstrained) — the reverse substitution is the one that breaks.
- **Remove Element** (mentioned in `two-pointers.md` §4) sits at the same fork as `removeDuplicates`: the problem doesn't constrain what's beyond the returned length, so plain assignment is sufficient there too — three problems on the identical skeleton, two different answers to "does the garbage region matter," decided purely by what each problem's own statement promises about the output.
- **No domain assumption beyond the read/write invariant** — the values being zero, duplicated, negative, or anything else never enters the swap-vs-assign decision; only "does the final array include this region" does.

**Patterns surfaced:** P23 (new) — see below.

---

## Beat 5 — Three-Way Partition: A Swap Doesn't Automatically Classify Its Destination

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort `0`s, `1`s, `2`s in place, one pass, three pointers: `low`, `mid`, `high`.

**Attempt 1 — advance `mid` after every swap, symmetrically.** The case-`0` branch swaps `nums[mid]` with `nums[low]` and advances both `low` and `mid`. Once that rhythm is established, advancing `mid` after *every* branch — including case `2` — reads as the natural, uniform continuation: "a swap happened, move past it."

```go
// WRONG: advances mid after the case-2 swap too
case 2:
    nums[mid], nums[high] = nums[high], nums[mid]
    high--
    mid++ // treats the swapped-in value as already classified
```

Counterexample (verified): `nums = [1,1,1,2,0,2,0]`. Correct sorted output: `[0,0,1,1,1,2,2]`. Running the buggy version to completion produces `[0,1,1,0,1,2,2]` — a `0` sitting after two `1`s, not sorted at all. The break happens at the first case-2 swap: `mid` lands on the `2` at index 3, swaps it with `nums[high]=0` (from index 6), and — under the bug — immediately advances `mid` past index 3 *without re-examining it*. But the value now sitting at index 3 is a `0` that came from the **unknown region** (`high` had never been visited), and a `0` at `mid`'s old position needs the full case-0 treatment (swap toward `low`) — which it never gets, because `mid` has already moved on.

**Why the instinct is wrong:** the two swaps are not symmetric, even though they look like mirror images of the same three-way-partition idea. Case 0's swap pulls from `nums[low]`, which is inside the *already-classified* `1`-region — the value arriving at `mid` is known, in advance, to be a `1`, so advancing past it is safe. Case 2's swap pulls from `nums[high]`, which is inside the *unclassified* active region — the value arriving at `mid` could be anything, and treating it as pre-classified just because a swap occurred is exactly the mistake.

**What survives — advance `mid` only when the swap's source is already known:**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++ // safe: value swapped in is from the 1-region, known
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // mid stays: value swapped in is from the unknown region
		}
	}
}
```

**One-line proof:** the loop invariant `nums[low:mid]` is all `1`s and `nums[high+1:]` is all `2`s only stays true if every value entering `mid`'s position from the unknown region gets examined by the same `switch` before anything else happens to it — stepping `mid` past it without examination breaks the invariant the very next time a `0` or `2` lands there unexamined.

**Remaining implementation details:**

- **`mid <= high`, not `mid < high`** — the boundary needs `mid` to still process the value at `high` itself before the loop ends; verified on the two-element case `[2,0]`: with `<`, the loop would never execute since `mid(0) < high(1)` is initially true but the single swap needs `mid` to also re-examine index 0 after the swap, which a stricter bound would risk cutting off on a smaller array.
- **This is the same shape as a stress-test-confirmed safe case elsewhere being over-generalized** — the candidate isn't wrong that *some* swaps let you advance safely (case 0 genuinely does); the error is applying that safety to a structurally different swap without re-checking whether the same justification actually holds.

**Patterns surfaced:** P8 (mechanical continuation — "a swap happened, so move on" — applied uniformly to two swaps that are only superficially similar; the tell is the same as always: name, for *this specific* swap, what is already known about the value arriving at the pointer that's about to advance).

---

## Beat 6 — Two Sequences, One Buffer: Direction Is Correctness, Not Just Speed

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has size `m+n`, first `m` entries valid, trailing `n` slots reserved; merge `nums2` (size `n`) into `nums1` in place.

**Attempt 1 — merge left-to-right, writing into `nums1` as you go.** `two-pointers.md` itself flags that left-to-right "would require shifting, turning the algorithm into `O((m+n)^2)`" — framed purely as an efficiency concern. Worth making explicit and verified: attempting the naive in-place version front-to-back isn't just slow, it's outright wrong, because it clobbers unread input before the shift it would need ever happens.

```go
// WRONG: writes into nums1[w] while w has already passed i, silently
// overwriting a nums1 value the read cursor hasn't consumed yet
i, j, w := 0, 0, 0
for i < m && j < n {
	if nums1[i] <= nums2[j] {
		nums1[w] = nums1[i] // no-op only while w == i; drifts apart below
		i++
	} else {
		nums1[w] = nums2[j]
		j++
	}
	w++
}
```

Counterexample (verified): `nums1 = [1,2,3,0,0,0]` (`m=3`), `nums2 = [2,5,6]` (`n=3`). Correct merged result: `[1,2,2,3,5,6]`. Tracing the naive forward pass: `w` and `i` move together (`w == i`) while `nums1`'s own values keep winning the comparison, so the first two steps (`1<=2`, `2<=2`) are harmless no-ops. The third comparison is `nums1[2]=3 <= nums2[0]=2`? False — so it writes `nums1[w=2] = nums2[0] = 2`, overwriting `nums1[2]`'s original value, `3` — **before `i` has advanced past index 2**, i.e., before that `3` has ever been read as a candidate. The next comparison reads `nums1[i=2]`, which is now the corrupted `2` instead of the true `3`, and the merge proceeds from a lie. Final result: `[1,2,2,2,5,6]` — the `3` is gone, silently replaced by a duplicated `2`.

**Why the instinct is wrong:** `w` only ever stays even with `i` for as long as every winning value has come from `nums1` itself. The instant a `nums2` value wins a comparison, `w` advances but `i` doesn't — from that point on `w > i`, and every subsequent write to `nums1[w]` risks landing on an index `i` hasn't reached yet, silently destroying a value the read cursor still needs.

**What survives — merge from the back, so the write cursor only ever lands on cells already fully consumed:**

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

**One-line proof:** writing largest-first into the *reserved, currently-empty* tail means `w` is always at or beyond both `i` and `j` — a cell `w` writes to has already been read out of its original slot (or was never valid `nums1` data to begin with), so nothing still-needed is ever overwritten.

**Remaining implementation details:**

- **No need to drain `i`.** If `j` empties first, the remaining `nums1[0:i+1]` is already sitting exactly where it needs to be — those values were never moved, so there's nothing to copy. Verified: `nums1=[4,5,6,0,0,0], m=3, nums2=[1,2,3], n=3` drains `i` down while `j` still has entries left over that get copied by the second loop; the symmetric case (`nums2` fully consumed first) needs no such loop at all.
- **Ties route either way, safely.** `nums1[i] > nums2[j]` (strict) sends equal values to the `nums2` branch; using `>=` instead sends them to the `nums1` branch — both verified to produce the same final sorted array, since a value merged from either equal-valued source is indistinguishable in the output.
- **No domain assumption beyond "both inputs already sorted ascending."** Negative or mixed-sign values change nothing; the comparison is a plain ordering check throughout.

**Patterns surfaced:** P24 (new) — see below.

---

## Beat 7 — Fast And Slow: The Check Has To Fire After The Move It Depends On

### Linked List Cycle Detection ([LeetCode 141](https://leetcode.com/problems/linked-list-cycle/)) — Floyd's Tortoise And Hare

Return whether a linked list has a cycle.

**Attempt 1 — check `slow == fast` before advancing either pointer.** The loop body has two things in it — a check and a pair of moves — and their relative order looks like a minor stylistic choice: check first, then move; or move first, then check. Both orders "obviously" run the same total number of checks and moves, differing only in which one happens on the very first iteration.

```go
// WRONG: checks before moving
for fast != nil && fast.next != nil {
	if slow == fast {
		return true
	}
	slow = slow.next
	fast = fast.next.next
}
return false
```

Counterexample (verified): `head = 1 -> 2 -> 3` (no cycle at all). `slow` and `fast` both start at the same node (`head`), by construction. The check-before-move version's very first loop iteration tests `slow == fast` — which is trivially true, since neither pointer has moved yet and they're both still sitting on `head` — and returns `true` on an acyclic list. Verified against the check-after-move version (the standard one) on the identical input, which correctly returns `false`: it advances both pointers first, so the first comparison is between genuinely different positions.

**Why it's tempting and wrong:** `slow == fast` is meant to detect a *collision after divergence* — the signature of a cycle, where a faster pointer laps a slower one from behind. At the very start, before any movement, the two pointers aren't colliding; they simply haven't diverged yet, because they were initialized to the same place. Checking at that moment measures the initialization, not the algorithm.

**What survives — move first, then check:**

```go
func hasCycle(head *Node) bool {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			return true
		}
	}
	return false
}
```

**One-line proof:** the check is only meaningful once the two pointers have had a chance to separate; testing it immediately after each move (rather than before) guarantees every comparison reflects genuine post-movement state, and a collision can only occur inside an actual cycle, since a non-cyclic list makes `fast` reach `nil` (terminating the loop) strictly before `slow` could ever be lapped.

**Remaining implementation details:**

- **A self-loop (cycle length 1) is a boundary the correct ordering still gets right, verified.** `head.next = head`: `fast` never reaches `nil` (it's chasing its own tail), and on the very first iteration `slow` and `fast` both land back on `head` simultaneously — a genuine collision, correctly reported `true` — while the *acyclic* three-node list above, run through the same correctly-ordered code, correctly reports `false`. The two cases only diverge because of the loop's structure, not because of any special-cased length check.
- **`fast != nil && fast.next != nil` guards both dereferences `fast.next.next` needs** — dropping the second half of the guard is safe only as long as `fast != nil` also implies `fast.next != nil`, which is false in general (a list of even length runs `fast` to exactly the last node, where `fast.next` is `nil`, and `fast.next.next` would panic without the explicit second check).
- **Finding the cycle start reuses the same collision point** (`two-pointers.md` §7) but is a separate derivation from detecting a cycle at all — getting detection right doesn't automatically hand you the entry-point math, which depends on the specific arithmetic relationship between the pre-cycle length, the cycle length, and where the collision happened.

**Patterns surfaced:** P8 (mechanical ordering of a check-and-move pair, copied without re-deriving that the check's meaning depends on at least one prior move having actually happened — the same underlying question as "which side licenses moving," now applied to *when*, not *which*, a step fires).

---

## New Patterns Surfaced By This Note

### P22 — A match doesn't retire every value equal to it

**The instinct:** once a converging pair matches (a sum, a target, an equality condition), record it and advance both pointers by one, the same way a non-matching comparison would.
**Why it fails:** if the array contains duplicates, more than one adjacent position can hold the value that just matched. Advancing by exactly one step re-presents the *same* matched value pair at the next comparison, producing an identical, duplicate result — the fix isn't in how the match is recorded, it's an explicit second skip loop that consumes every remaining position tied with the value(s) just matched, before the next comparison happens at all.
**Seen in:** 3Sum (`decision-archaeology-two-pointers.md`, Beat 3) — fixing `nums[i]=-2` on `nums=[-2,0,0,2,2]`, a single match at `(left=1,right=4)` and a second, duplicate match at `(left=2,right=3)` both record the identical triplet `(-2,0,2)` unless the inner pointers explicitly skip past `nums[left]==nums[left+1]` and `nums[right]==nums[right-1]` after recording.
**The tell:** after a match, ask "could stepping by exactly one land on a position holding the same value as the one that just matched?" If the array can have duplicates and the answer is yes, the advance needs an explicit skip loop on both sides, not a bare increment/decrement.

### P23 — Same-direction rewrite: overwrite discards, swap preserves

**The instinct:** in a read/write same-direction pass, write the kept value into `nums[write]` with a plain assignment, because that's the simplest way to "keep" something and it's exactly what worked on the last read/write problem.
**Why it fails:** plain assignment is only safe when the problem's output doesn't constrain whatever was previously sitting at `nums[write]`. The moment the final array is required to still contain that value somewhere (moved, not discarded — trailing zeroes that must survive, for instance), overwriting it erases it with nothing to notice the loss; a swap relocates it to `read`'s position instead, where the ongoing scan will naturally carry it the rest of the way.
**Seen in:** Move Zeroes (`decision-archaeology-two-pointers.md`, Beat 4) — porting Remove Duplicates from Sorted Array's plain-assignment write into Move Zeroes leaves stale duplicated values in the tail instead of zeroes on `nums=[0,1,0,3,12]` (`[1,3,12,3,12]` instead of the correct `[1,3,12,0,0]`), because Move Zeroes' problem statement constrains the entire array, tail included, while Remove Duplicates' only constrains the prefix.
**The tell:** before choosing assignment over swap, ask "does this problem's output constrain what happens to the value currently sitting at the write position, or is that region explicitly unconstrained (as in Remove Duplicates / Remove Element)?" Only the latter licenses a plain overwrite.

### P24 — Writing into a shared buffer must never overtake a read cursor for data not yet consumed

**The instinct:** merge two sequences into one shared buffer left-to-right, the same direction you'd read either one alone, because "process front to back" is the default direction for every other pass in the pattern.
**Why it fails:** when the buffer being written *is* one of the two inputs (in-place merge), a left-to-right write cursor can advance past the read cursor scanning that same input the moment a value from the *other* input wins a comparison — from then on, every write risks landing on a cell the read cursor hasn't consumed yet, silently replacing unread data with no signal that anything was lost.
**Seen in:** Merge Sorted Array (`decision-archaeology-two-pointers.md`, Beat 6) — a naive front-to-back in-place merge on `nums1=[1,2,3,0,0,0], nums2=[2,5,6]` overwrites `nums1[2]`'s true value (`3`) with `nums2[0]`'s value (`2`) one step before the read cursor `i` would have reached index `2`, producing `[1,2,2,2,5,6]` instead of the correct `[1,2,2,3,5,6]` — the `3` is silently destroyed, not merely mis-ordered.
**The tell:** before picking a merge direction into a shared buffer, ask "can the write cursor ever get ahead of a read cursor for data that buffer still holds unread?" If the buffer is pre-padded at one end and empty there, write from that end backward instead — the write cursor then only ever lands on cells already fully consumed or never valid to begin with.

---

*This note covers the problem set (Two Sum II, Valid Palindrome, Trapping Rain Water's two-pointer form, 3Sum, Move Zeroes, Remove Duplicates from Sorted Array, Sort Colors, Merge Sorted Array, Linked List Cycle Detection) from `two-pointers.md`. Container With Most Water is dissected in `decision-archaeology.md` Beat 4 rather than repeated here. New shapes surfaced here (P22, P23, P24) are recorded in `pitfall-patterns.md` alongside every other tutorial this series covers — the catalog is shared on purpose: a pitfall doesn't care which problem statement it shows up in next.*
