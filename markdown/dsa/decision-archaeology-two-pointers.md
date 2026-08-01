# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the shape by contrast — converging pointers, same-direction read/write, three-way partition, one-pointer-per-sequence, fast/slow — and for each one names the invariant that lets a single comparison eliminate a whole region instead of one candidate. This note plays the candidate meeting each shape for the first time: the version of the code that looks like a small, defensible reading of the invariant (or a plausible transplant from the *previous* shape, since two pointers problems are unusually prone to looking alike), the verified input that breaks it, and the property of the invariant the wrong version quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, and `decision-archaeology-sliding-window.md`; same shared catalog in `pitfall-patterns.md`.

Two pointers is the pattern where this kind of near-miss is sharpest: the code for "converge on a sorted array" and "advance the shorter wall" is nearly identical Go, keystroke for keystroke, and only the one-line comparison that decides which pointer moves is actually doing the proof. That makes it the best place in this catalog to watch template transplantation fail in slow motion.

Every counterexample below was run against the actual (buggy) code — not eyeballed — and cross-checked against either brute force or an independently-derived correct trace.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which shape from `two-pointers.md` it's an instance of.
2. Play the candidate — write the version that looks like the most literal reading of the shape, or the most tempting reuse of a neighboring problem's code, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, the true answer confirmed independently.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the algorithm is right, stress-test a boundary or domain assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`. Reuse a tag if the shape matches; propose a new one only if it genuinely doesn't.

---

## Beat 1 — Converging Pointers: The Move Is Licensed By The Target, Not By The Values

### Two Sum II — Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Sorted array, 1-indexed; return the indices of the pair that sums to `target`.

**Attempt 1 — reuse Container With Most Water's rule: whichever side holds the smaller *value* moves.** `two-pointers.md` teaches these back to back as "the same converging skeleton," and Container's rule — advance the shorter wall — is the freshest converging-pointer memory a candidate has. Applying it here reads as consistency, not carelessness: both problems place `left` and `right` at the two ends of a sorted-enough range and ask "which one moves."

```go
// WRONG: decides direction from the values themselves, never looks at target
func twoSumWrong(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		if nums[left]+nums[right] == target {
			return [2]int{left + 1, right + 1}
		}
		if nums[left] < nums[right] {
			left++
		} else {
			right--
		}
	}
	return [2]int{-1, -1}
}
```

Counterexample (verified): `nums = [1,3,4,5,7,10,11]`, `target = 9` (the pair `4+5`). The correct target-comparison rule finds it at indices `(3,4)`. The value-comparison rule never does: at every step `nums[left] < nums[right]` is true (the array is strictly increasing and `left` starts below `right`), so the rule advances `left` on *every* single iteration regardless of what the sum is doing, walks straight past the answer, and returns `(-1,-1)`. **Why it fails:** Container With Water's rule is licensed by "the shorter wall caps the area regardless of target" — there is no target, only a self-contained objective. Two Sum II has an actual target, and the only thing that tells you which pointer is wrong is whether the *current sum* over- or undershoots it — a fact the values-only comparison never even looks at.

**Attempt 2 — get the target-comparison right, but wire the branches backwards.** Having correctly decided to compare `sum` against `target`, a second, independent way to get the licensing argument backwards: move `right--` when the sum is too small and `left++` when it's too big — the literal opposite of the correct wiring, easy to type while thinking about the *sum* instead of the *pointer*.

```go
// WRONG: sum < target should grow the sum (advance left), not shrink it further
case sum < target:
	right-- // WRONG
case sum > target:
	left++ // WRONG
```

Counterexample (verified): `nums = [2,7,11,15]`, `target = 9` (`2+7`) — correct rule finds `(1,2)` immediately; the swapped rule returns `(-1,-1)`. A second, larger case confirms it's not a fluke: `nums = [1,2,3,4,4,9,56,90]`, `target = 8` (`4+4`) — correct finds `(4,5)`, swapped again returns `(-1,-1)`. **Why it fails:** `sum < target` means the pair is too small and needs to grow; since the array is ascending, the only way to grow the sum is to move `left` forward to a larger value — moving `right` backward can only shrink the sum further, in exactly the wrong direction.

**What survives: compare the sum to the target, and move toward closing the gap.**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // too small; only a larger left can grow the sum
		case sum > target:
			right-- // too big; only a smaller right can shrink the sum
		}
	}
	return [2]int{-1, -1}
}
```

**One-line proof:** if `sum < target`, every pair `(left, k)` for `k <= right` is also `< target` (all of them are `<= sum`), so the entire row is dead and `left` is safe to discard; the mirror argument discards the column when `sum > target`.

**Remaining implementation details:**

- **Sign-agnostic, per P6's tell.** The proof above never used the sign or magnitude of `nums[left]`, `nums[right]`, or `target` — only that the array is sorted ascending, so moving `left` forward can only increase the sum and moving `right` backward can only decrease it. A version of this problem with negative numbers and a negative target needs no changes to the algorithm, only to the mental model that "bigger" means numerically larger, not "more positive."
- **Two other correct approaches exist, for contrast, not as bugs.** A hash set answers this in one forward pass without needing sortedness at all (checking `target - nums[i]` as you go); binary-searching `target - nums[i]` in the remaining suffix for each `i` is `O(n log n)` and does use sortedness, just not optimally. Both are legitimate baselines to state before reaching for two pointers — the point of the converging-pointer solution isn't that it's the only correct one, it's that it's the only one that gets to `O(n)` time *and* `O(1)` extra space by spending the sortedness on eliminating whole rows/columns instead of on search.
- **LeetCode guarantees exactly one solution**, so there is no tie-break question here the way there is in 3Sum below — a duplicate value in the array never creates ambiguity about which pair to report, because at most one pair sums to `target` in the first place.

**Patterns surfaced:** P8 (both attempts are mechanical template reuse without re-deriving which side moves — Attempt 1 borrows Container With Water's *comparison object* (the values) instead of re-deriving that this problem's comparison object is the sum-versus-target gap; Attempt 2 gets the right comparison object but wires the two branches to the wrong pointer, the same "retire the side that can't be part of a better answer" argument applied backwards), P6 (sign-agnostic proof, stated explicitly).

---

## Beat 2 — Duplicate Ownership Is Owed At Every Nesting Level Independently

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets summing to zero. `two-pointers.md` builds this by wrapping `twoSumSorted`'s kernel inside an outer loop that fixes one element — Beat 1's kernel, reused wholesale, is "what's new" here on top of it.

**Worth stating before any wrong turn: sorting is safe here, unlike the last time this catalog saw a two-pointer sort.** P2 warns that sorting is only safe when the proof depends on relative order, not position — because sorting silently discards index, and Container With Water's objective (width) *is* a function of index. 3Sum's objective is the triplet's *values*, not the positions they came from, so throwing index away costs nothing. (3Sum's cousin, 3Sum with indices, would need to carry original indices alongside the sorted values — the P2 tell, applied and passing this time instead of failing it.)

**Attempt 1 — record every match the borrowed two-pointer kernel finds, with no deduplication at all.** `twoSumSorted` never needed to think about "did I already report this pair," because it returns on the *first* match and stops. Wrapping it in an outer loop and continuing the scan past a match, instead of stopping, is the literal way to extend it to "find all matches" — and looks complete, because it does find every matching triplet.

```go
// WRONG: no duplicate skip at either the outer loop or the inner scan
for i := 0; i < len(nums)-2; i++ {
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
			left++
			right--
		}
	}
}
```

Counterexample (verified): `nums = [-2,-2,0,0,2,2]`. The correct answer, by inspection and brute force, is the single triplet `{-2,0,2}` (LeetCode wants unique *triplets*, not unique index combinations). This version reports it **four times** — once for every combination of the two `-2`s at the outer level and the two `2`s at the inner level. **Why it fails:** the outer loop revisits the *same value* of `nums[i]` on consecutive iterations whenever it repeats, re-deriving an identical set of inner matches each time; independently, the inner scan revisits the same value of `nums[right]` (or `nums[left]`) the instant a match is found, immediately re-matching against the neighbor holding an identical value. Neither loop's duplication depends on the other — they are two separate sources of the same symptom.

**Attempt 2 — fix one level, assume the other is now covered.** Adding *only* the outer skip (`if i > 0 && nums[i] == nums[i-1]: continue`) still leaves `-2,0,2` reported twice on the same input (the inner scan still separately re-matches the two `2`s); adding *only* the inner skip (advancing past equal neighbors on both sides after a match) still leaves it reported twice as well (the outer loop still separately re-derives the same triplet from both `-2`s). Verified independently: each half-fixed version drops the count from 4 to 2, not to 1 — confirming the two skips are catching two different repeats of the same triplet, not the same repeat twice.

**What survives: skip duplicate neighbors at both the outer fixed element and the inner two pointers.**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue // outer: don't re-derive the same fixed element's matches twice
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
					left++ // inner: don't re-match the same left value twice
				}
				for left < right && nums[right] == nums[right-1] {
					right-- // inner: don't re-match the same right value twice
				}
				left++
				right--
			}
		}
	}
	return out
}
```

Verified on `[-2,-2,0,0,2,2]`: exactly one triplet, `{-2,0,2}`.

**One-line proof:** a triplet is fully determined by its three *values*; once a value has been used as the outer anchor (or matched at a given pointer), every later index carrying the same value would re-derive the identical triplet, so skipping forward past equal neighbors at each level removes exactly the redundant re-derivations and none of the genuinely new ones.

**Remaining implementation details:**

- **`nums[i] > 0` break is safe because the array is sorted ascending.** Once the fixed element is positive, both `nums[left]` and `nums[right]` (later in sort order, hence `>= nums[i] > 0`) are also positive, so the sum can only be positive — no triplet with a positive smallest element can ever sum to zero. This is the same "restate the boundary from this problem's own definition" discipline as P5, just confirming a `break` is safe rather than catching a wrong operator.
- **True duplicate triplets (identical all three values, e.g. `[0,0,0,0]`) are handled by the exact same two skips**, not a separate case — the outer skip prevents re-anchoring on a repeated `0`, and the inner skips collapse the repeated `0,0` pair to one match. Verified: `[0,0,0,0]` reports `{0,0,0}` exactly once.

**Patterns surfaced:** P20 (new — see `pitfall-patterns.md`: nested-loop deduplication has to be applied at every level independently; fixing one level's duplicate source does not compensate for another level's), P2's tell confirmed in the *safe* direction (sorting away index costs nothing here because the objective is over values, not positions — worth stating explicitly rather than pattern-matching "sorting before two pointers is risky" from Container With Water without checking whether *this* problem's objective needs position at all).

---

## Beat 3 — The Comparison Anchor Needs A Structural Guarantee, Not Just A Number To Compare

### Trapping Rain Water, Two-Pointer Version ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/))

`two-pointers.md` derives this from the two-pass `leftMax[]`/`rightMax[]` version: whichever side is currently the *shorter wall* has its water level already fixed, because the taller side is guaranteed (by comparison, not by having looked at it yet) to hold back at least that much. The one-pass trick collapses two arrays into two running variables, `leftMax` and `rightMax` — and once both of those exist, they look like the obvious thing to compare, since they're what the algorithm is actually accumulating.

**Attempt 1 — decide direction by comparing `leftMax` and `rightMax` instead of `heights[left]` and `heights[right]`.** Both quantities are "the current state of each side," updated every iteration, and by the time the loop is a few steps in, comparing the two running maxes reads as a more informed decision than comparing two individual heights — it looks like using *more* of what the algorithm knows, not less.

```go
// WRONG: compares the running maxes, not the current wall heights
for left < right {
	if leftMax < rightMax { // WRONG anchor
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
```

Counterexample (verified): `heights = [2,4,1,4,0]`. The correct answer (confirmed by brute force, checking `min(leftMax, rightMax) - height` at every index) is `3` — all three units sit above index `2` (height `1`), bounded by the walls of height `4` on both sides. The `leftMax`-vs-`rightMax` version reports `0`. Traced: both maxes start at `0`, so the first comparison (`0 < 0`, false) sends the walk right first regardless of the actual wall heights; by the time `left` and `right` meet at index `2`, the loop has ended without ever pausing there long enough to price its water, because the direction decisions were driven by maxes that hadn't yet accumulated the information the heights already contained. **Why it fails:** the correct rule's safety comes from a structural fact that holds the instant you compare two *actual wall heights* — if `heights[left] < heights[right]`, then whatever `rightMax` eventually turns out to be, it is at least `heights[right]`, which already exceeds `heights[left]`, so `leftMax` alone caps the water at `left` no matter what's still unseen on the right. `leftMax` and `rightMax` are running accumulations of *only what's already been visited* on each side — early in the scan they carry no such guarantee about the *unvisited* remainder, which is exactly the part the proof needs.

**What survives: compare the current wall heights, not the accumulated maxes.**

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

Verified on `[2,4,1,4,0]`: `3`.

**Remaining implementation details:**

- **Tie safety, verified.** When `heights[left] == heights[right]`, the code above falls into the `else` branch (processes right). Processing left instead on a tie was checked against 20,000 randomized arrays with no divergence — a tie means either side is an equally valid instantaneous bound, so which one gets finalized first doesn't change the total. Same shape as P7's safe ties, now on a two-pointer direction choice rather than a sort key.
- **Domain.** LeetCode guarantees `heights[i] >= 0`; the "trapped water" framing stops making physical sense with negative heights, but worth naming the constraint explicitly (P6) rather than assuming the algorithm was ever tested against it.
- **Contrast with the monotonic-stack solution to the same problem** (`decision-archaeology-monotonic-stack-queue.md`, Beat 4): that note's wrong turn is about which *stack direction* to use (borrowing Largest Rectangle's increasing, pop-on-smaller frame instead of re-deriving a decreasing, pop-on-taller one — P3's shape). This note's wrong turn is a completely different failure on the *same problem*: not which structure to use, but which live values a correct two-pointer structure is allowed to compare.

**Patterns surfaced:** P16, a second sighting. P16 was logged from a single binary-search instance (`decision-archaeology-binary-search.md`, Beat 1: comparing `mid` against a shrinking `lo` or a frozen `nums[0]` instead of the invariant anchor `nums[hi]`) and flagged as "general enough to expect a second sighting rather than fold into an existing entry." This is that second sighting, now on a two-pointer direction choice instead of a binary-search classification: `leftMax`/`rightMax` are exactly the "value that was true only for what's been visited so far, then relied on as if it held generally" that P16 describes, while `heights[left]`/`heights[right]` are the anchor with the actual invariant (the unseen side's max is *at least* its current value, forever).

---

## Beat 4 — A Structurally Symmetric Branch Can Hide An Asymmetric Postcondition

### Sort Colors, Dutch National Flag ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Partition `0`s, `1`s, `2`s in place in one pass with three pointers: `low`/`mid` boundary finalized-0s-from-1s, `mid`/`high` boundary unknown-from-finalized-2s. `two-pointers.md` already names this exact trap in its own pitfalls section without a worked counterexample — the one below fills that gap.

**Attempt 1 — treat the two swap cases as symmetric: swap and advance `mid`, either way.** The case-`0` branch and the case-`2` branch are both, syntactically, "swap `nums[mid]` with another pointer, then move on" — and the case-`0` branch does move `mid` forward after its swap. Applying the same shape to case `2` isn't sloppiness, it's pattern completion: two branches that look like variations of the same move invite being finished the same way.

```go
// WRONG: advances mid even when the swap brought in an unclassified value
case 2:
	nums[mid], nums[high] = nums[high], nums[mid]
	high--
	mid++ // WRONG
```

Counterexample (verified), minimal: `nums = [1,2,0]`. Trace: `mid=0`, value `1` → `mid++` (now `1`). `mid=1`, value `2` → swap with `high=2` (value `0`): array becomes `[1,0,2]`, `high` becomes `1`, and the buggy version also does `mid++` (now `2`). Loop condition `mid <= high` is now `2 <= 1` — **false**, loop exits immediately. Final array: `[1,0,2]` — wrong; correct output is `[0,1,2]`. The `0` that got swapped into index `1` was never re-examined, and the buggy `mid++` walked past it into a `mid > high` state before it had any chance to be classified. **Why it fails:** the case-`0` swap pulls a value from `nums[low]`, a region already proven (by the loop's own invariant) to hold only `1`s — so advancing `mid` past it is safe *because that region's contents are already known*. The case-`2` swap pulls a value from `nums[high]`, which is the **unknown, unclassified region** — the whole reason `mid` exists is to classify values one at a time, and the value that just arrived from `high` hasn't been classified yet. Two branches with an identical "swap, then move a pointer" shape have opposite justifications for whether that move is safe.

**What survives: advance `mid` only when the incoming value is already known; stay and re-examine when it isn't.**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++ // safe: this value came from the all-1s region, already known
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // mid stays: the swapped-in value is unclassified, must be re-examined
		}
	}
}
```

**Remaining implementation details:**

- **Why `mid` never runs past `high` while real work remains, in the correct version.** Every case that leaves the unknown region unresolved (case `2`) deliberately does not advance `mid`, so the next iteration re-examines the exact index that just received an unclassified value — the loop cannot exit with an unclassified index still inside `[mid, high]`.
- **A brute-force two-pass alternative exists (count each color, overwrite the array) and is fully correct** — it's just two passes and doesn't answer "can you do it in one," which is the actual ask behind this problem. Worth stating as the honest baseline before presenting the one-pass version as an optimization, not a requirement.
- **All-one-color and no-`1`s inputs need no special case.** `[2,2,2]`, `[0,0,0]`, and `[2,0,0,1]`-style mixes were all checked against the corrected version above with no divergence from a full sort — the invariant holds regardless of which colors are actually present.

**Patterns surfaced:** P21 (new — see `pitfall-patterns.md`: two branches that are syntactically parallel — "swap with another pointer, then advance" — are not automatically semantically parallel; whether advancing is safe depends on whether the value swapped *in* came from a region already known to be classified, and that has to be checked per branch, not assumed from the branches looking alike).

---

## Beat 5 — The Write Direction Must Guarantee It Never Overtakes What's Still Unread

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has length `m+n`, with only the first `m` slots holding real data and the rest zero-padded; merge `nums2` (length `n`) into `nums1` in place, in sorted order.

**Attempt 1 — merge front-to-back, the direction every earlier merge (mentally: "walk both inputs left to right") trained.** `nums1` already starts at index `0`, and the natural reading of "merge into `nums1`" is to fill it starting from the front, comparing `nums1[i]` against `nums2[j]` and writing the smaller one into the next open slot.

```go
// WRONG: writes into nums1 from the front while still reading unmerged nums1 entries from the front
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
	for j < n {
		nums1[w] = nums2[j]
		j++
		w++
	}
}
```

Counterexample (verified): `nums1 = [1,2,3,0,0,0]`, `m=3`, `nums2 = [2,5,6]`, `n=3` — correct merge is `[1,2,2,3,5,6]`. Traced: `w=0`: `1<=2`, write `nums1[0]=1` (no-op), `i=1`. `w=1`: `2<=2`, write `nums1[1]=2` (no-op), `i=2`. `w=2`: `nums1[2]=3` vs `nums2[0]=2`: `3<=2` false, so write `nums1[2]=2` — **this overwrites the `3` that was sitting at index `2`, before it has ever been read**, `j=1`. The next comparison needs `nums1[i=2]`, but that slot now holds the `2` that was just written over it, not the original `3` — the real `3` is gone. Final result: `[1,2,2,2,5,6]`, silently missing the true `3` and duplicating `2`. **Why it fails:** `w` (the write cursor) and `i` (the read cursor into `nums1`) start at the same end and `w` is guaranteed to reach or pass `i` — the moment a `nums2` element gets chosen over a `nums1` element, `w` writes into a slot `i` hasn't visited yet, destroying data the algorithm still needs to compare against later.

**What survives: merge from the back, where the write cursor can never overtake an unread slot.**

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

Verified on the same input: `[1,2,2,3,5,6]`.

**One-line proof:** `w` starts at the last index and every slot between the current `w` and the end of the array is already finalized; because `w` decreases exactly once per write and both `i` and `j` also only decrease, `w` is always strictly ahead of (never behind, never equal to, until finished) the next unread `nums1` slot — writes only ever land on padding or on a slot whose value has already been consumed into the merged tail.

**Remaining implementation details:**

- **"No need to drain `i`" is a real invariant, not a shortcut, verified.** If `j` reaches `-1` first, every remaining `nums1[0..i]` is already exactly where it needs to end up: all `n` elements of `nums2` and all of `nums1`'s elements above index `i` have already been placed into the tail, so the untouched prefix `nums1[0..i]` — never written to, because writes only ever target index `>= w > i` — is already sorted relative to itself and correctly positioned relative to everything after it. Verified on `nums1=[1,2,5,0,0]`, `m=3`, `nums2=[3,4]`: result `[1,2,3,4,5]` with the loop draining `j` to `-1` while `i` still points at index `0`.
- **Off-by-one on the starting indices fails loudly, not silently.** Starting `i, j, w` at `m, n, m+n` (sizes) instead of `m-1, n-1, m+n-1` (last valid indices) crashes with an out-of-range index on the very first access — a useful contrast with the front-to-back bug above, which corrupts data with no error at all. Both are the same family of mistake (wrong cursor arithmetic), but P5's note that this catalog has seen both a loud and a silent flavor of "wrong boundary, unstated" applies here too.

**Patterns surfaced:** P22 (new — see `pitfall-patterns.md`: an in-place merge or rewrite is only safe if the write cursor is structurally guaranteed to never overtake data a read cursor still needs — merging back-to-front isn't a stylistic choice, it's the direction that makes that guarantee true when the destination buffer already holds live, unread data at its front).

---

## 6. Interview Script: The Fork Checklist

State these out loud before writing two-pointer code, for this problem or any that resembles it:

```text
1. Name the shape from two-pointers.md's own taxonomy (converging on one sorted input, same-
   direction read/write, three-way partition, one-pointer-per-sequence, fast/slow) before writing
   the movement rule. A movement rule borrowed from a neighboring shape looks like the right code
   with the wrong proof underneath it.
2. If there's a target or threshold, the comparison that decides which pointer moves must reference
   it, not just the two current values against each other. "Which value is smaller" and "which side
   under/overshoots the target" are different questions, and only one of them is this problem's.
3. If sorting is part of the plan, ask P2's tell explicitly: does the objective need original index,
   or only relative value order? Sorting is free in the second case and destructive in the first —
   check which one this problem is before assuming the answer from the last problem that also sorted.
4. If two branches both "swap with another pointer and move on," check each swap's *source* region
   separately. A swap that pulls from an already-classified region licenses advancing past it; a
   swap that pulls from the unknown region does not — same code shape, opposite justification.
5. If a running accumulator (a max, a sum) is available alongside a live index value, prefer
   comparing the index values when the proof's guarantee is about them specifically — a running
   accumulator only knows what's been visited so far, not what the invariant needs to hold about
   what hasn't been.
6. If two pointers ever write into the same buffer one of them still needs to read, name which
   direction guarantees the write index never overtakes an unread one before choosing a starting
   point — this is a correctness argument, not a matter of taste.
```

Lines 2, 4, and 6 name failure shapes new enough to this catalog that they've been promoted to `pitfall-patterns.md` as `P20`, `P21`, and `P22`. Line 5 is `P16`, confirmed a second time outside binary search. Line 3 is `P2`'s tell, applied here in the direction where it turns out to be *safe* rather than the direction where it fails.
