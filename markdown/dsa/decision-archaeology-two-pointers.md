# Decision Archaeology: Two Pointers, Roads Not Taken

Companion to `two-pointers.md`, in the same spirit as `decision-archaeology.md` (the greedy companion): that tutorial teaches the accepted shape for each pattern — converging pointers, read/write, three-way partition, fast/slow. This note simulates the candidate arriving there, one problem at a time — the first instinct, why it's attractive, the verified counterexample that kills it, and what's left once the wrong turns are ruled out.

The method is identical to the greedy note's: state the problem, play the candidate's first instinct honestly, break it with a concrete input and the actual wrong output (every counterexample below was run, in Go, not eyeballed), repeat until the accepted solution is the only thing standing, then stress-test the *implementation* of the right idea for boundary and domain mistakes. Every dissection ends by tagging the reusable shape against `pitfall-patterns.md` — reusing a tag when the shape genuinely matches something already catalogued from the greedy problems, proposing a new one only when it doesn't.

Two pointers looks like a smaller topic than greedy — fewer moving parts, one loop, two indices — but that's exactly what makes its wrong turns easy to miss: the code *runs*, it terminates, the loop invariant looks locally plausible, and the bug is a single misplaced line (a comparison flipped, an increment misplaced, a running value that should have been a stored one). Nothing here is "the algorithm is conceptually wrong"; every dissection below is "the shape is right and one operational detail isn't," which is a more dangerous failure mode to carry into an interview than a wrong idea, because nothing about it *looks* wrong until you feed it the input that exposes it.

---

## Beat 1 — Converging Pointers Aren't Symmetric By Default

### Two Sum II ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Given a 1-indexed, sorted array, return the indices of the two numbers that sum to `target`.

**Attempt 1 — borrow Valid Palindrome's move.** `two-pointers.md` teaches these two problems back to back, and it says so explicitly: Valid Palindrome's rule is "advance **both** pointers on a match, skip junk on either side" — a genuinely symmetric move. A candidate who just internalized that shape, arriving at Two Sum II next, can reasonably read "converging pointers on a sorted array" as one recognizable template and apply the same symmetric advance: check `nums[left] + nums[right]` against `target`; if it doesn't match, step both inward, one from each end, and keep going until they cross.

Counterexample (verified in Go): `nums = [1,3,4,5,7,11]`, `target = 8`. The true answer is indices `(0, 4)` — `nums[0]+nums[4] = 1+7 = 8`. The symmetric-move version only ever examines the pairs `(0,5), (1,4), (2,3)` — one pair per round, both pointers always moving together — and none of those three sums equals 8 (`1+11=12`, `3+7=10`, `4+5=9`). The pointers cross having never looked at `(0,4)` at all, and the function returns "not found" on an input that has an answer. **Why it's tempting and wrong:** Valid Palindrome's symmetric move is correct *for that problem* because every successful comparison in a palindrome check needs both ends to participate at once — there's no "target" to be under or over, so there's nothing directional to react to. Two Sum II's converging move isn't a mechanical left-right walk at all; it's a binary elimination proof (`sum < target` kills the entire row below `left`, `sum > target` kills the entire column above `right`), and that proof requires moving only the side the current sum indicts. Advancing both every round throws away most of the pairs the elimination argument was supposed to check, without ever completing a real elimination.

**What survives: move only the pointer the current sum indicts.**

```go
func twoSum(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1} // 1-indexed per the problem
		case sum < target:
			left++ // nums[left] is too small to reach target with anything <= nums[right]
		default:
			right-- // nums[right] is too big to reach target with anything >= nums[left]
		}
	}
	return [2]int{-1, -1}
}
```

One-line proof (from the tutorial): if `sum < target`, every pair `(left, k)` for `k <= right` is also `< target`, so the entire row is dead and only `left` needs to move; the mirror argument kills the column when `sum > target`. Each step eliminates `O(n)` pairs while moving one index — that's the whole reason this beats the `O(n^2)` brute force, and it only holds if the move is chosen *by the sum*, not by a fixed schedule.

**Remaining implementation details:**

- **Duplicates are safe, verified.** `nums = [1,1,1,1,5]`, `target = 2` correctly returns `(0,3)` (values `1,1`) — the converging pointers never need the two matched values to be at distinct positions in any special way beyond `left < right`, and repeated values don't change which row/column the elimination argument discards.
- **Negative values are untouched, verified.** `nums = [-7,-3,-1,2,5]`, `target = -4` returns `(1,2)` (`-3 + -1 = -4`) with no changes to the algorithm — the elimination proof only ever compares `sum` to `target`, never a value's sign in isolation, the same sign-agnostic shape as the greedy note's P6 entries (Non-overlapping Intervals, Candy).
- **No valid pair terminates cleanly.** `nums = [1,2,3]`, `target = 100`: `left` and `right` converge and cross with every sum `< target`, correctly returning `(-1,-1)` — no special-casing needed, the loop's own termination condition (`left < right`) already handles it.
- **Sortedness is not optional decoration.** The whole elimination argument is a statement about *rows and columns of a sorted grid*; feed this exact code an unsorted array and the "row/column is dead" claim stops being true, silently. (3Sum, next, is the sharper version of this same mistake — running the identical kernel without sorting first.)

**Patterns surfaced:** P8 (mechanical pattern-matching without re-deriving which side moves — here, borrowing an adjacent problem's move rule wholesale instead of re-deriving that Two Sum II's move has to be chosen by comparing `sum` to `target`, not scheduled to alternate; see `pitfall-patterns.md` for the catalog entry, whose existing instances are all about *which side* to retire — this is the same shape one level up, about *whether the move is conditional at all*), P6 (sign-agnostic, verified).

---

## Beat 2 — Fix One, Converge The Other Two: Sorting Isn't Optional, And Duplicates Need Their Own Rule

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets `(a, b, c)` from `nums` such that `a + b + c = 0`.

**Attempt 1 — reuse Two Sum II's inner kernel directly on the input, without sorting first.** `two-pointers.md` presents 3Sum as "outer loop fixes elements, inner converging pointers do the rest" — and the inner kernel really is a copy-paste of `twoSumSorted`'s comparison logic. It's tempting to focus entirely on getting that reuse right (fixing `nums[i]`, converging `left`/`right` over the rest) and skip the one-line `sort.Ints(nums)` at the top, since the inner loop's `sum < 0` / `sum > 0` logic looks self-contained.

Counterexample (verified in Go), the canonical input `nums = [-1,0,1,2,-1,-4]`: the correct algorithm (sort first) finds both true triplets, `[-1,-1,2]` and `[-1,0,1]`. Running the identical inner kernel on the array in its *given*, unsorted order returns **no triplets at all** — not a partial or duplicated answer, a flat empty result on an input that has two valid triplets. **Why it fails completely, not just partially:** the `sum < 0 -> left++` / `sum > 0 -> right--` logic is only a valid elimination step when the subarray between `left` and `right` is monotonic — that's the exact same precondition Beat 1 named for Two Sum II. Without it, "the whole row is dead" is simply false, and the pointers can walk right past a valid pair, or converge and quit, having never examined it. This is the same mistake as Beat 1's Two Sum II wrong turn, at one level of abstraction higher: it isn't a new bug, it's the same precondition violation showing up again because 3Sum's outer loop obscures how load-bearing the sort actually is.

**Attempt 2 — sort first, converge correctly, but skip the duplicate-handling entirely.** Once sorting is in place, the converging kernel itself finds every triplet that sums to zero — the remaining bug is about *counting each distinct triplet once*, which the bare kernel does not do on its own.

Counterexample (verified in Go), `nums = [-2,0,0,2,2]` (sorted): the correct algorithm, which skips past duplicate values on the inner pointers immediately after recording a match, finds the triplet `[-2,0,2]` exactly once. Running the same outer/inner loop *without* the "skip equal neighbors" step after a match reports `[-2,0,2]` **twice** — once from `left=1(0), right=4(2)`, and again from `left=2(0), right=3(2)`, because after the first match the bare kernel just does `left++; right--` and lands on a second pair that happens to carry the identical values. **Why this is a different mistake from Attempt 1:** the sort key and the elimination logic are both already correct here — every pair the kernel visits is a genuine zero-sum triplet. The bug is entirely about *not collapsing equal-valued candidates into one reported answer*, which sorting and correct elimination do nothing to prevent by themselves. A parallel bug exists one level up: dropping the outer loop's `nums[i] == nums[i-1]` skip produces the same doubled output (verified on `nums = [-2,-2,0,0,2,2]`, which reports `[-2,0,2]` twice for the identical reason, this time because the *outer* index revisits an equal fixed value instead of the inner pointers revisiting an equal pair).

**The idea that survives: sort, then fix each distinct value once and converge the rest, skipping past every value equal to the one just used at both the outer and inner level.**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break // smallest remaining is already positive; no triplet can reach 0
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue // duplicate fixed element would re-derive an already-reported triplet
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
					left++ // skip duplicate left value before advancing past it
				}
				for left < right && nums[right] == nums[right-1] {
					right-- // skip duplicate right value before advancing past it
				}
				left++
				right--
			}
		}
	}
	return out
}
```

One-line proof (from the tutorial): sorting unlocks the same row/column elimination as Two Sum II, now re-run once per distinct fixed value; skipping equal neighbors on every side (outer and both inner pointers) ensures each *distinct* triplet of values is reported exactly once, because any further pointer position with the same value would only rediscover a triplet already recorded.

**Remaining implementation details:**

- **All-zero input is safe, verified.** `nums = [0,0,0,0]` correctly returns a single triplet `[0,0,0]` — the outer duplicate-skip and inner duplicate-skip both fire, collapsing four zeros down to one reported answer rather than reporting it four times over.
- **All-positive input short-circuits, verified.** `nums = [1,2,3,4]` returns no triplets — the very first iteration hits `nums[0] = 1 > 0` and breaks immediately, since a sorted array's smallest element being positive means every triplet is positive.
- **Early termination is a correctness shortcut, not just an optimization.** `nums[i] > 0 -> break` is sound specifically because the array is sorted at that point — every element from `i` onward is `>= nums[i] > 0`, so no triplet starting there can ever reach 0. It's the same "the sort key licenses this shortcut" reasoning as Non-overlapping Intervals' end-time sort in the greedy note, just applied to a break condition instead of a compatibility check.
- **The two duplicate-skips are genuinely separate bugs, not one bug in two places.** Dropping only the outer skip and dropping only the inner skip were each independently verified above to double-report the same triplet, by two different mechanisms (the outer loop refixing an equal value vs. the inner pointers relanding on an equal pair) — fixing one without the other still leaks duplicates.

**Patterns surfaced:** P8 (running a converging-pointer kernel on unsorted data — Attempt 1 is the sharpest confirmation yet that the sortedness precondition is load-bearing, not incidental: on this exact classic input it doesn't just find fewer triplets, it finds *zero*). P13 (new — see `pitfall-patterns.md`: a converging pointer pass can find every *value combination* that satisfies the target relation while still over-reporting, because nothing about "the sum is right" implies "this combination of values hasn't already been recorded" — that's a separate, explicit skip-past-duplicates step at every level that introduces a repeated value, confirmed in two independent places here, the outer fixed element and the inner pointer pair).

---

## Beat 3 — Read/Write Pointers: What The Garbage Region Is Allowed To Contain

### Move Zeroes ([LeetCode 283](https://leetcode.com/problems/move-zeroes/)), Contrasted With Remove Duplicates From Sorted Array ([LeetCode 26](https://leetcode.com/problems/remove-duplicates-from-sorted-array/))

Move Zeroes: shift every zero in `nums` to the end, in place, preserving the relative order of the non-zero elements. Remove Duplicates: given a sorted array, remove duplicates in place and return the new length.

These two problems share the exact same skeleton in `two-pointers.md` — a `read` pointer scanning forward, a `write` pointer marking where the next kept element goes — and the tutorial's own diff between them is exactly one line: `nums[write] = nums[read]` becomes a swap, `nums[write], nums[read] = nums[read], nums[write]`. That one-line diff is the entire dissection.

**Attempt 1 — reuse Remove Duplicates' write step verbatim.** Having just solved (or memorized) Remove Duplicates, a candidate reasonably treats "read/write, keep on some condition, plain assignment" as the whole pattern, and ports it to Move Zeroes by swapping the kept-condition from `nums[read] != nums[read-1]` to `nums[read] != 0` — without swapping the assignment itself to a swap.

Counterexample (verified in Go): `nums = [0,1,0,3,12]`. The correct swap-based pass produces `[1,3,12,0,0]` — every non-zero preserved in order, every zero pushed to the tail. The overwrite version produces `[1,3,12,3,12]`: the non-zero values are collected in the right order at the front (`1,3,12`), but the tail is `3,12` again — a duplicated echo of the two values already written to the front, not zeroes. **Why the overwrite is silently wrong here specifically:** in Remove Duplicates, the function returns a *length*; the caller is told to ignore everything past `nums[:write]`, so whatever garbage sits in `[write:read]` afterward is simply never looked at, and plain overwrite is correct precisely because nothing downstream depends on that region's contents. Move Zeroes has no such out — the *entire array*, tail included, is the answer, and the tail is specifically required to be zeroes. Plain overwrite never places a zero back into the vacated slots at `write`'s old position; it just leaves whatever was already sitting there, which by then is a stale copy of an earlier non-zero value the write pointer already passed over. Swapping, instead of assigning, is what relocates the actual zero into the gap rather than abandoning it there.

**What survives: swap instead of assign, so every value that leaves the front lands in the back.**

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

One-line proof: at every step, either `read == write` (the swap is a no-op, nothing lost) or `read > write` and `nums[write]` is currently a zero waiting to be relocated (every skipped index between the last write and the current read was a zero) — swapping puts that zero exactly where `read` used to be, so the invariant "everything before `write` is the kept prefix, in order, and every zero displaced so far has landed somewhere at or after the current `read`" holds after every iteration, and by the end all displaced zeroes have been pushed as far right as the pass can push them.

**Remaining implementation details:**

- **Order preservation depends on `write` never overtaking `read`.** `write <= read` holds throughout (write only increments when a value is kept and moves in lockstep or behind `read`), so the swap never disturbs a not-yet-read element — the same invariant the tutorial states for Remove Duplicates, reused here for a different reason (there it's about not clobbering unread input; here it's additionally about not disturbing the relative order of unread non-zero elements).
- **When overwrite genuinely is fine.** The tutorial names this explicitly: LeetCode's "Remove Element" (delete all instances of a given value, return the new length, and the tail's contents are unconstrained by the problem statement) is safe with plain overwrite, for the identical reason Remove Duplicates is — the caller is told to ignore the tail. The dividing line isn't "is this a read/write pointer problem," it's "does the problem statement place a constraint on what the discarded region has to contain."
- **All-zero and no-zero inputs are both no-ops for the swap version, verified structurally.** All-zero: `write` never advances, every element swaps with itself. No-zero: every element is kept, `write` and `read` stay equal throughout, every swap is a self-swap. Neither needs a special case.

**Patterns surfaced:** P5 (boundary condition — or here, an entire write-strategy — copied from the adjacent, structurally near-identical problem without re-deriving whether it still applies; `two-pointers.md` places these two problems back to back specifically because they look like the same template, which is exactly the condition P5 warns is most dangerous: close enough to trigger memorized recall, different enough that the memorized piece is wrong).

---

## Beat 4 — Three-Way Partition: The Two "Advance Past" Rules Aren't Symmetric

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place, in one pass.

**Attempt 1 — treat the `0` case and the `2` case as mirror images.** The Dutch National Flag partition has three regions and three pointers, and the two "swap and shrink the frontier" branches (swap `nums[mid]` with `nums[low]` on a `0`, swap `nums[mid]` with `nums[high]` on a `2`) look like a matched pair — same shape, opposite ends. It's a natural simplification to write both branches the same way: swap, then advance `mid` in both cases, since `mid`'s job is "move past whatever was just classified."

Counterexample (verified in Go), the minimal case `nums = [1,2,0]`: the correct algorithm produces `[0,1,2]`. The version that also advances `mid` after the `2`-swap produces `[1,0,2]` — not sorted. Tracing it: `low=0, mid=0, high=2`. `nums[mid]=1` (case 1): `mid++` → `mid=1`. `nums[mid]=2` (case 2): swap `nums[1]` and `nums[2]` → array becomes `[1,0,2]`; `high--` → `high=1`; the bug then also does `mid++` → `mid=2`. Loop condition `mid <= high` is now `2 <= 1`, false — the loop ends with a `0` sitting at index 1, never moved into the `low` region. **Why the two branches aren't actually symmetric:** in the `0` case, the value swapped into `mid`'s old position came from `nums[low]`, and everything in `[low:mid]` is already known — by the loop's own invariant — to be entirely `1`s; the swapped-in value is *known*, so it's safe to move past it. In the `2` case, the value swapped into `mid`'s position came from `nums[high]`, which is inside the **unclassified** region — the loop hasn't looked at it yet, and it could be a `0`, a `1`, or another `2`. Treating "just swapped" as license to advance `mid` is correct only when the incoming value's identity is already known, and that's true for exactly one of the two swap branches, not both.

**What survives: advance `mid` after the `0`-swap, hold it in place after the `2`-swap so the newly-arrived value gets classified on the next iteration.**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++ // incoming value is a known 1 from the finalized [low:mid) region
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // incoming value is unclassified; do NOT advance mid
		}
	}
}
```

One-line proof (from the tutorial): the loop invariant is `nums[0:low)` all `0`, `nums[low:mid)` all `1`, `nums[mid:high]` unclassified, `nums(high:]` all `2` — the `0`-swap pulls a provably-`1` value into `mid`'s slot (so advancing preserves the invariant), while the `2`-swap pulls an unproven value into `mid`'s slot (so advancing would silently extend the "known `1`s" region to include something never actually checked).

**Remaining implementation details:**

- **The minimal counterexample is genuinely minimal.** An exhaustive search over every length-1-through-7 array of `{0,1,2}` values found `[1,2,0]` (length 3) as the shortest input where the buggy and correct versions diverge — this isn't an edge case that only shows up on long, adversarial inputs; it's the kind of array that would plausibly appear in the first three test cases anyone tries by hand.
- **It doesn't fail on every input, which is what makes it dangerous.** A candidate who tests the bug against `[2,0,1]` or `[0,1,2]` first might see correct output and move on — the bug only surfaces when a `2`-swap deposits an unclassified `0` or `1` at `mid` and the loop then skips past it without a second look, which depends on the specific arrangement, not merely on the presence of all three colors.
- **A counting-sort pass (two full sweeps, count each value, overwrite) gets the right array but not the right problem.** It's correct output but violates the "one pass" constraint the problem explicitly states — worth naming as a fallback that satisfies correctness but not the actual ask, the same distinction the greedy note draws between "solves it" and "solves what was asked."

**Patterns surfaced:** P3 (half-reversal / an un-rederived invariant, in a new flavor — every existing instance of P3 in the catalog is about flipping a *direction* — descending vs. ascending sort, which index a reset lands on — while this one is about mechanically unifying two branches that *look* symmetric by position (both are "swap and move a frontier") but differ in whether the swapped-in value is already known; the underlying failure is the same shape, though: a piece of carried state — here, "has `mid` classified everything up to its own position" — gets advanced without checking whether the thing that just arrived there actually satisfies that claim).

---

## Beat 5 — Two Sequences, One Buffer: Direction Is The Whole Algorithm

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has length `m+n`, with only the first `m` slots holding real data and the rest zero-padded. Merge `nums2` (length `n`) into `nums1` in place, so the result is sorted.

**Attempt 1 — merge from the front, the way the textbook merge-sort merge routine does.** Every candidate has already written the two-pointer merge from mergesort: two read pointers, one per sorted input, advance the smaller one, write it out, repeat. That routine writes its output to a fresh buffer. The natural first attempt at this problem reuses that exact shape but writes into `nums1` itself, starting from index 0, on the reasoning that `nums1` already *is* the output buffer, so there's nothing to allocate.

Counterexample (verified in Go): `nums1 = [1,2,3,0,0,0]` (`m=3`), `nums2 = [2,5,6]` (`n=3`). The correct result is `[1,2,2,3,5,6]`. Writing front-to-back in place produces `[1,2,2,2,5,6]` — the `3` from `nums1`'s original prefix is gone, silently replaced by a second `2`. Tracing it: comparing `nums1[0]=1` vs `nums2[0]=2`, write `1` to index 0 (no-op, already there), advance `nums1`'s pointer to index 1. Compare `nums1[1]=2` vs `nums2[0]=2`, the tie-break writes `nums1[1]=2` to index 1 (again a no-op) and advances `nums1`'s pointer to index 2. Compare `nums1[2]=3` vs `nums2[0]=2`: `2` is smaller, so write `nums2[0]=2` to index **2** — but index 2 still held the original, not-yet-compared value `3`, and it is overwritten before ever being read again. From that point on, the merge is comparing against a value (`3`) that no longer exists anywhere in the array. **Why this is a hazard specific to in-place merging, not to the merge logic itself:** the comparison-and-advance logic is identical to the correct textbook merge; nothing about *which element is smaller* is wrong here. The failure is purely about aliasing — `nums1` is simultaneously the unread input and the output buffer, and writing to index `w` while `w` is still less than or equal to an index you haven't read yet from `nums1` destroys data the rest of the algorithm still needs.

**What survives: merge from the back**, where the write pointer starts beyond every index either input pointer will ever need to read, so `w` is always safely ahead of both `i` and `j`.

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
	for j >= 0 { // nums1's remaining prefix, if any, is already exactly where it belongs
		nums1[w] = nums2[j]
		j--
		w--
	}
}
```

One-line proof (from the tutorial): filling largest-to-smallest from the back means every write lands at an index `w` that is, by construction, always at least as large as both `i` and `j` — so a write can never overwrite a `nums1` slot that `i` still needs to read, because `w > i` is an invariant of the loop, not a hope.

**Remaining implementation details:**

- **No need to drain `i`.** If `j` empties first, whatever remains in `nums1[0:i+1]` is already sorted and already in its final position — nothing needs to move, which is why the code has a drain loop for leftover `nums2` but not for leftover `nums1`. Draining `i` explicitly (copying `nums1[i]` to `nums1[w]` for decreasing `i`) is harmless but redundant — it would be writing values to the exact indices they already occupy.
- **Equal-value tie-break, verified safe.** The comparison is `nums1[i] > nums2[j]`, so on a tie the branch takes `nums2[j]` — verified this produces the correct stable-enough result on the counterexample array itself (both 2's end up adjacent and sorted; which physical slot either originated from doesn't change the sorted output, since the values are equal).
- **`m == 0` or `n == 0` degenerate cases.** `n == 0`: the main loop's `j >= 0` condition is false immediately, both loops no-op, `nums1` is already correct. `m == 0`: the main loop's `i >= 0` condition is false immediately, and the drain loop copies all of `nums2` into place — no special-casing needed in either direction, the loop guards already cover it.

**Patterns surfaced:** P14 (new — see `pitfall-patterns.md`: an in-place rewrite that both reads from and writes to the same buffer must choose a direction where every write index is provably ahead of every not-yet-read index; writing in the "natural" scan direction silently overwrites data the algorithm hasn't consumed yet, and — sharper than a wrong answer with a visible symptom — the corruption happens to a value that's never re-examined, so the algorithm's own logic has no way to notice it fed itself bad data).

---

## Beat 6 — Advance The Shorter Wall: What The Bound Actually Has To Be

### Trapping Rain Water ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/))

Given non-negative heights, compute the total water trapped after rain. (`two-pointers.md` covers Container With Most Water first, in the same section; the greedy note dissects that problem's own wrong turns — sorting by height, moving the wrong pointer, mistaking a monotonic width for a monotonic area — in Beat 4. This dissection is about Trapping Rain Water specifically, the problem the tutorial presents right after it as a "same converging skeleton, no target" cousin.)

**Attempt 1 — carry over the intuition that the *opposite* wall is the bound.** Container With Most Water's whole logic is "the shorter of the two current walls is the binding constraint" — and that's a comparison between `heights[left]` and `heights[right]` directly, nothing more. It's a reasonable next guess that Trapping Rain Water, which is introduced as a close cousin of the same skeleton, works the same way: when `heights[left] < heights[right]`, treat `heights[right]` itself as the water level at `left`, add `heights[right] - heights[left]` to the total, and advance `left`; mirror it on the other side.

Counterexample (verified in Go): `heights = [4,2,0,3,2,5]`. Brute force (computing, for every index, `min(max height to its left, max height to its right) - its own height`, and summing the positive parts) gives the true answer: `9`. The correct two-pointer algorithm, which tracks a running `leftMax`/`rightMax` rather than the instantaneous opposite height, also gives `9`. The version that uses the opposite pointer's *current* height directly as the water level gives `14` — an overcount, not an undercount. Tracing the divergence: at some point `left` sits at the index holding value `2` (position 4) with `right` already at position 5 (value `5`); the buggy version says the water level above index 4 is `5 - 2 = 3`. But index 4's actual trapped water is bounded by `min(leftMax, rightMax)`, and by the time the pointers reach that position, `leftMax` (the tallest wall seen so far on the left, which is `4`, from position 0) is *smaller* than `5` — so the true water level there is `min(4, 5) - 2 = 2`, not `3`. **Why the opposite wall is the wrong bound:** in Container With Most Water, the two current pointers *are* the two walls of the only rectangle being measured right now — there's nothing to remember from earlier, because each pair is evaluated independently and the best is kept. Trapping Rain Water isn't measuring one rectangle; it's summing a contribution *at every single index*, and the bound at any given index is the tallest wall ever seen on that side, including walls the pointer has already walked past and left behind — not whatever the *other* pointer currently happens to be standing on.

**What survives: track a running max on each side, independent of where the opposite pointer currently sits.**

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

One-line proof (from the tutorial): when `heights[left] < heights[right]`, then `rightMax >= heights[right] > heights[left]` necessarily holds (the right side has already seen something at least as tall as its current wall, which is already taller than the left wall), so `min(leftMax, rightMax)` is pinned to `leftMax` regardless of what the right side does from here on — which is exactly what licenses finalizing the water above `left` right now, using `leftMax`, without ever needing `rightMax`'s actual value.

**Remaining implementation details:**

- **The `>=` in `heights[left] >= leftMax` is a genuinely safe boundary, verified.** When the current height exactly equals the running max, the branch updates `leftMax` to the same value (a no-op) rather than adding water — and the *other* branch, if taken instead, would compute `leftMax - heights[left] = 0` and add nothing anyway. Both branches agree on the tie, so `>` vs `>=` here doesn't change the answer, unlike most of the boundary cases in the greedy note's P5 entries — worth confirming rather than assuming, since it's the kind of spot a candidate might reflexively "fix" under interview pressure without it being broken.
- **The naive version isn't simply worse, it's a different wrong direction each time depending on the input.** On the counterexample above it overcounts (`14` vs `9`); it is not a consistent underestimate or overestimate — an implementation that happens to spot-check against an input where the instantaneous opposite wall matches the running max (a monotonically non-decreasing profile on the taller side, for instance) would see correct output and reasonably conclude the code is fine.
- **Domain: non-negative heights is stated, not proven inside the algorithm.** Nothing about the comparisons or the max-tracking logic actually requires `heights[i] >= 0` — the proof only ever compares relative order — but "water trapped" as a physical concept stops making sense for negative heights the same way Container With Most Water's "holds water" story breaks under negative heights while its math stays intact (see the greedy note's P6 entry on that exact problem for the general shape: sign-agnostic math versus a physical framing that assumes non-negativity).

**Patterns surfaced:** P15 (new — see `pitfall-patterns.md`: a two-pointer algorithm's per-position bound is often the running extremum accumulated on *your own* side, not the *other* pointer's current, instantaneous value — Container With Most Water's single global best genuinely only needs the two current walls, which is exactly what makes it easy to over-generalize that shape onto a neighboring problem, like this one, that needs a per-position running memory instead).

---

## Beat 7 — Fast And Slow: The Speed Ratio Is Load-Bearing In A Place You Wouldn't Expect

### Linked List Cycle Detection And Cycle Start ([LeetCode 141](https://leetcode.com/problems/linked-list-cycle/) / [142](https://leetcode.com/problems/linked-list-cycle-ii/)), Floyd's Tortoise And Hare

Detect whether a linked list has a cycle, and — the staff follow-up — find the node where the cycle begins.

This dissection is a different shape from the others in this note: the natural first guess turns out to still work for the part of the problem it's guessed for, and only breaks a *second*, dependent piece of the algorithm that isn't obviously connected to the guess at all. That disconnect is the entire point of walking through it.

**Attempt 1 — "2x speed" looks like an arbitrary implementation choice; try a different ratio.** `two-pointers.md` states the cycle-detection argument in terms of `fast` gaining exactly one step on `slow` per round (`fast` moves 2, `slow` moves 1). Nothing in that argument's *statement* obviously forbids a different ratio — "fast catches up to slow eventually because they're both stuck lapping the same cycle" sounds like it should hold for fast-moves-3, fast-moves-4, or any speed greater than 1, since a faster pointer still laps a slower one in a bounded cycle no matter the exact gap it closes each round.

**This guess is more right than it looks — and that is exactly the trap.** Verified in Go, across cycle lengths 1 through 19, tail lengths 0 through 9, and fast speeds of 3 and 4: for a fast/slow pointer pair that both start at the list's head, cycle *detection* using a fast speed of 3 or 4 still succeeds every time in this sweep — a plausible first check ("does it still find the cycle?") comes back looking fine. The reason is structural: by the time `slow` first enters the cycle (after `tailLen` steps), `fast` has already taken `fastStep * tailLen` steps, so the gap between them at that moment is `tailLen * (fastStep - 1) mod cycleLen` — a value that's always a multiple of `(fastStep - 1)`, which is exactly the quantity that has to divide the cycle length for the two pointers to be guaranteed to eventually land on the same node. Both pointers starting at the same head is what forces this alignment; it isn't a coincidence of the test inputs.

**Where it actually breaks: finding the cycle's entry point.** The classic second phase — once `slow` and `fast` collide, reset `slow` to `head`, then advance both one step at a time until they meet again, and that meeting point is the cycle's start — depends on an algebraic fact that's specific to the *2:1* ratio, not to "fast eventually laps slow." Verified in Go: `cycleLen = 2`, `tailLen = 0` (a bare 2-node cycle, so the head *is* the cycle's entry). With `fastStep = 2`, the standard two-phase algorithm correctly identifies the head as the entry point. With `fastStep = 3`, phase one still finds a collision (consistent with the general result above) — but phase two, the reset-and-step-by-one loop, never converges at all; it was run to a 2,000-iteration guard and never terminated, oscillating between two nodes forever. **Why the algebra stops working:** the tutorial's own derivation is `slow` travels `L + k`, `fast` travels `2(L + k)`, and separately `fast` has also gone around the cycle some integer number of extra laps, `L + k + nC` — subtracting the two expressions for fast's distance gives `L = nC - k` specifically *because* the coefficient on `(L+k)` is 2. Generalize the fast speed to `s`, and the same subtraction gives `s(L+k) - (L+k) = nC`, i.e. `(s-1)(L+k) = nC` — a relationship that no longer isolates `L` the same way, and for `s = 3, C = 2` it simply has no solution where stepping both pointers by 1 from `head` and from the collision point lands them on the same node in finite time. The first phase's success is real; it just isn't the fact the second phase's proof actually depends on.

**What survives: speed exactly 2, no more.**

```go
func detectCycle(head *ListNode) *ListNode {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
		if slow == fast {
			break
		}
	}
	if fast == nil || fast.Next == nil {
		return nil // fast ran off the end: no cycle
	}
	slow = head
	for slow != fast {
		slow = slow.Next
		fast = fast.Next // both step by exactly 1 now — this is what the L = nC - k algebra needs
	}
	return slow
}
```

**Remaining implementation details:**

- **This is not a "boundary got flipped" bug (P5) or a "wrong side moved" bug (P8) — it's a two-phase algorithm where the second phase's correctness proof consumes a specific numeric fact the first phase's *implementation choice* established, and that fact doesn't survive changing the choice, even though the first phase's own success criterion does.** Nothing about phase two's *code* looks wrong in isolation — `slow = slow.Next; fast = fast.Next` is a completely ordinary "step both by one" loop. The bug is invisible by reading either phase alone; it only exists in the gap between what phase one's chosen constant guarantees and what phase two's derivation assumes that constant to be.
- **Basic cycle detection (`hasCycle`, no entry-point follow-up) has no known correctness issue with `fastStep = 3` in this data — but that's not the same claim as "any speed works."** The sweep above only checked one starting condition (both pointers begin at `head`) and a bounded range of cycle/tail lengths; it is not a general proof that arbitrary speeds are safe for detection in every configuration, only a demonstration that "fast enough to lap slow eventually" is a weaker, more forgiving property than "produces the exact algebraic relationship the entry-point derivation needs" — and it's easy to check the first and quietly assume the second follows, when it doesn't.
- **Guard both `fast` and `fast.Next` before dereferencing, every time.** Because `fast` moves two nodes per round, checking only `fast != nil` and then calling `fast.Next.Next` panics on a list of even remaining length past `fast`. This is the tutorial's own stated pitfall and it's untouched by anything above — it's a separate, ordinary nil-guard omission, not part of the speed-ratio issue.

**Patterns surfaced:** P16 (new — see `pitfall-patterns.md`: generalizing a numeric parameter inside phase one of a two-phase algorithm can leave phase one's own success criterion intact while silently invalidating an algebraic fact phase two's derivation depends on — the danger is specifically that testing phase one alone, or testing the whole pipeline against a few inputs where phase two happens to still terminate, provides no signal that anything is wrong).

---

*This note covers a representative slice of `two-pointers.md`'s converging, read/write, three-way partition, two-sequence, and fast/slow sections — not an exhaustive pass over every problem the tutorial lists (3Sum Closest, 4Sum, Backspace String Compare, and the remaining linked-list variants are left as an exercise in applying the same method). `pitfall-patterns.md` holds the shapes extracted along the way, now grown to include four new entries (P13–P16) surfaced by a tutorial the original catalog was never built from — confirming the catalog's own premise, that the shapes of wrong turns outlast the specific problem set they were first noticed in.*
