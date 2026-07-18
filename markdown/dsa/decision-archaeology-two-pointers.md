# Decision Archaeology: Two Pointers — Roads Not Taken

Companion to `two-pointers.md`, in the same spirit as `decision-archaeology.md` (the companion to `greedy-staff-interview-prep-go.md`): that note teaches the accepted shape for each pointer pattern — converging, same-direction read/write, three-way partition, fast/slow. This note simulates the candidate arriving there, one problem at a time — the first instinct, why it's attractive, the counterexample that kills it, and what survives once the wrong turns are ruled out.

Two pointers earns this treatment for a specific reason: the skeleton (two indices, a loop, a comparison) is nearly identical across five or six genuinely different problems. That similarity is exactly what makes it dangerous — it's easy to get the *shape* right by memory and still get the *comparison* wrong, because the shape doesn't tell you which side to move, whether to swap or assign, or how many times to skip a duplicate. Every dissection below ends by naming which reusable shape it surfaced, tagged against `pitfall-patterns.md` — the same append-only catalog `decision-archaeology.md` feeds. A pattern earns its slot there once, and every future note — this one included — reuses the tag instead of re-describing the mechanism from scratch.

## 0. How Each Dissection Works

Same method as `decision-archaeology.md`:

1. State the problem the way an interviewer would.
2. Play the candidate — write the *first* approach that feels natural, and say why it's tempting.
3. Break it with a concrete, verified counterexample.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the *implementation* of the right idea for a different kind of mistake — boundaries, ties, which side of an asymmetric rule gets which treatment.
6. Name the reusable pattern(s), tagged `P#` against the catalog. Reuse a tag if the shape matches; propose a new one only if it genuinely doesn't.

> The mechanism explanations for the accepted solutions live in `two-pointers.md`. This note doesn't re-derive those from scratch — it's upstream of them, the messy search before the explanation was clean enough to write down.

---

## §1 — Converging Pointers

### Two Sum II — Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Given a 1-indexed array sorted in ascending order, return the 1-indexed positions of the two numbers that add up to `target`. Exactly one solution is guaranteed to exist.

**A design decision before any wrong turn: two pointers instead of a hash map.** The unsorted version of this problem (Two Sum I) is answered with a hash set in one pass — track every value seen, check whether `target - nums[i]` has already been seen. That solution still *works* here; it never uses sortedness at all. It's worth naming explicitly why it's not the answer this problem wants: it spends `O(n)` extra space to solve a problem the input has already made solvable in `O(1)` space, because sortedness lets a single pair of converging indices eliminate a whole row or column per comparison instead of needing a lookup structure at all. Reaching for the hash map here isn't wrong, it's just leaving free structure in the input unused — a legitimate first solution to state out loud before improving on it, not a bug to hunt for.

**Attempt 1 — converging pointers, but move the pointer that changes the sum "away" from the mismatch, regardless of which one that is.** The comparison naturally reads as "which value should be different" rather than "which value is now provably useless." A candidate who hasn't yet pinned down the asymmetry might reach for the instinct "the sum is off, so change something" and always advance `left`, on the theory that `left` is the pointer under your control moving toward the middle either way.

Counterexample (verified): `nums = [2,7,11,15]`, `target = 9`. Correct pointers: `l=0,r=3`, sum `2+15=17>9` → `r--`; `l=0,r=2`, sum `2+11=13>9` → `r--`; `l=0,r=1`, sum `2+7=9` → found, indices `(1,2)`. Always-move-`left` instead: `l=0,r=3`, sum `17>9`, moves `left` anyway → `l=1`; `l=1,r=3`, sum `7+15=22>9`, moves `left` → `l=2`; `l=2,r=3`, sum `11+15=26>9`, moves `left` → `l=3=r`, loop ends. No pair found, despite one existing. **Why it fails:** when `sum > target`, `nums[right]` paired with *anything* still in play is too big — that row (all pairs ending at `right`) is provably dead, so `right` is what must retreat. Advancing `left` instead throws away the smallest candidate, `nums[0]=2`, which is exactly the value the true answer needed — nothing about "the sum was too big" ever implicated the smallest element at all.

**What survives — the correct asymmetric rule:**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // smallest candidate too small; can't fix that by shrinking right
		case sum > target:
			right-- // largest candidate too big; can't fix that by growing left
		}
	}
	return [2]int{-1, -1}
}
```

Mechanism: each comparison eliminates an entire row or column of the `n x n` pair grid, not just one pair — which is *why* the rule has to match the direction of the mismatch. Moving the wrong side doesn't just waste a step, it can eliminate the row or column the true answer actually lives in, as the counterexample shows.

**Remaining implementation details:**

- **1-indexed return, 0-indexed computation.** The loop and comparisons are ordinary 0-indexed array logic; only the return statement adds 1 to each index. Verified: forgetting the `+1` on `nums=[2,7,11,15], target=9` returns `(0,1)` instead of the problem's required `(1,2)` — same pair, wrong contract. Worth restating from this problem's own indexing convention rather than defaulting to the 0-indexed habit every other problem trains.
- **Domain — uniqueness is a promise about the input, not a property the loop checks.** The problem guarantees exactly one solution exists; the code has no fallback for "more than one" (it returns on the first match) and no explicit handling for "none" beyond falling through to `(-1,-1)`, which LeetCode's own constraints say never happens. Worth stating out loud, same discipline as Gas Station's uniqueness guarantee in `decision-archaeology.md` Beat 5 — a fact about test data, not a law the algorithm proves.
- **Sign-agnostic, verified.** `nums=[-10,-3,0,5,9], target=-1` finds `(1,5)` (`-10+9=-1`); `nums=[-4,-2,-1,1,3], target=2` finds `(3,5)` (`-1+3=2`). The elimination argument only ever compares `sum` to `target`, never inspects sign — negative and mixed-sign inputs are untouched.
- **Duplicate values are safe, verified.** `nums=[1,1,1,4], target=5` returns `(1,4)` — the first `1` paired with the `4`. Any of the three `1`s would have worked identically; they're interchangeable by value, and the algorithm never needs to distinguish which specific `1` it used.

**Patterns surfaced:** P8 (always-move-`left` is the same mechanical-template shape as Container With Most Water's always-move-left-pointer mistake in `decision-archaeology.md` Beat 4 and Boats to Save People's unsorted two-pointer walk — apply the *motion* of a memorized template without re-deriving, from this problem's own comparison, which side the current state actually licenses moving), P6 (sign-agnostic, verified), P7 (duplicate values confirmed interchangeable).

---

## §3 — Fix One, Converge The Other Two

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets `(a, b, c)` from `nums` such that `a + b + c = 0`. No duplicate triplets in the output.

The pointer mechanics here are directly inherited from Two Sum II — sort, fix an outer element, converge the other two. Getting *that* part right is mostly a rerun of §1. The genuinely new failure mode is specific to this problem: producing the right *set* of triplets but reporting some of them more than once.

**Attempt 1 — no duplicate handling at all.** Sort, fix each `i`, converge `left`/`right`, record every match. This is the direct extension of Two Sum II to three fixed-then-converging indices, and it finds every valid triplet — it just doesn't yet know two different starting positions can produce the identical triplet.

Counterexample (verified): `nums = [-1,0,1,2,-1,-4]`, sorted `[-4,-1,-1,0,1,2]`. Undeduplicated: fixing `i` at the first `-1` (index 1) finds `(-1,0,1)`; fixing `i` at the second `-1` (index 2) finds the identical `(-1,0,1)` again. Output: `[(-1,-1,2), (-1,0,1), (-1,0,1)]` — a real triplet reported twice, not a false one. **Why it's tempting to miss:** the pointer logic that finds each triplet is completely correct in isolation; the bug isn't in *any single* iteration of the outer loop, it's in the outer loop revisiting a value it already fully explored under a different index.

**Attempt 2 — dedup the outer loop, but skip only one duplicate on the inner pointers (`if`, not `while`).** Having just fixed the outer loop with `if i > 0 && nums[i] == nums[i-1] { continue }`, the natural second move is to add the mirror-image single check on `left` and `right` after a match — "skip past the next value if it's equal," same shape as the outer fix.

Counterexample (verified): `nums = [-2,1,1,1,1,1,1]` (already sorted; four or more equal values). Fixing `i=0` (`-2`), the inner pointers meet at `left=1,right=6`: sum `-2+1+1=0`, record `(-2,1,1)`. A single `if nums[left]==nums[left+1] { left++ }` advances `left` from 1 to 2 — but index 2 is *also* a `1`, and the mirrored `right` check moves `right` from 6 to 5, also still a `1`. Both pointers then advance one more step (`left=3, right=4`) — landing on two more `1`s, sum `-2+1+1=0` again: the *same* triplet `(-2,1,1)` is recorded a second time. A `while` loop that keeps skipping as long as the neighbor matches (`while left<right && nums[left]==nums[left+1] { left++ }`) correctly exhausts the entire run of `1`s in one motion, landing `left` and `right` past every tied value at once, and the triplet is recorded exactly once. **Why this is a sharper mistake than Attempt 1:** the outer-loop dedup and a single-`if` inner dedup both *look* like the same fix applied at two levels — but a run of only two equal values never exposes the difference between `if` and `while` (one skip is enough), so this bug specifically needs three or more tied values to manifest, and a candidate who tests only pairs of duplicates ships it believing it's fixed.

**What survives — dedup the outer loop with a single check (one value only ever needs skipping once per outer iteration), dedup both inner pointers with a `while` (a run of ties can be arbitrarily long):**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break // smallest is already positive, no triplet can sum to 0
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
					left++ // exhaust the whole run, not just one neighbor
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

**Remaining implementation details:**

- **Why the outer skip only ever needs `if`, not `while`, while the inner skips need `while`.** The outer loop's `continue` runs once per iteration of a loop that's already going to advance `i` by 1 on the next pass regardless — the loop structure itself provides the "keep going" that a `while` would otherwise have to do explicitly. The inner pointers have no such outer force advancing them; a single `if` only ever buys one step, which is provably not enough once three or more values tie.
- **Early break, sign-dependent.** `if nums[i] > 0 { break }` is only valid because the array is sorted ascending and the target is exactly `0` — once the smallest remaining candidate is positive, every element from `i` onward is too, so no triplet summing to `0` can start here. A nonzero target invalidates this specific break (a large negative target could still be reachable from an all-positive suffix); worth restating from this problem's exact target value, not assumed to generalize.
- **All-zero and all-same-value inputs.** Verified: `nums=[0,0,0,0]` returns exactly `[(0,0,0)]`, not four/six copies of it — the outer dedup skips the repeated `0` fixed values, and the inner `while` skips exhaust the remaining tied pair in one motion.

**Patterns surfaced:** P13 (new — see `pitfall-patterns.md`: duplicate-result elimination needs to exhaust a whole run of ties, not stop after one, and needs to be applied independently at every position — the fixed outer element and each inner pointer alike — that could otherwise restart the same combination).

---

## §5 — Three-Way Partition

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place, in one pass.

The tutorial's own text already names the trap here directly ("Stepping `mid` on case 2 in Dutch Flag" is listed under Common Pitfalls) — which makes it a good dissection precisely because a candidate who has *read* the warning can still write the bug, if they don't understand *why* the two swap cases are treated differently.

**Attempt 1 — treat both swap cases symmetrically: advance `mid` after any swap, whether the value came from `low` (case 0) or `high` (case 2).** Both branches do structurally the same thing — swap `nums[mid]` with another index and keep going — so it reads as consistent to advance `mid` in both, the same way `mid++` unconditionally follows the no-swap case (case 1).

Counterexample (verified), minimal case: `nums = [1,2,0]`. Correct trace: `low=mid=0, high=2`. `nums[0]=1` → case 1, `mid=1`. `nums[1]=2` → case 2, swap `nums[1]` and `nums[2]`: array becomes `[1,0,2]`, `high=0`... wait, `high` becomes `1`; `mid` stays at `1` (not advanced). Re-examine `nums[1]=0` (the value just swapped in from `high`) → case 0, swap `nums[mid]` and `nums[low]` (`mid=1, low=0`): array becomes `[0,1,2]`, `low=1, mid=2`. `mid(2) > high(1)`: loop ends. Result: `[0,1,2]`, correct. Buggy trace (advancing `mid` after case 2 as well): same first two steps, but after the case-2 swap, `mid` is also incremented to `2`. `mid(2) > high(1)`: loop ends immediately, *without* ever classifying the value that was just swapped into `nums[1]`. Result: `[1,0,2]` — not sorted (`1` before `0`). A 20,000-trial randomized stress test comparing correct vs. buggy Dutch-flag implementations on arrays of length 1–8 over `{0,1,2}` found mismatches on roughly a quarter of all trials. **Why the two cases genuinely differ:** case 0's swap pulls a value from `nums[low]`, and everything in `[low:mid)` is already known to be `1`s (that's the loop's own invariant) — so the newly swapped-in value at `mid` is *known* to be a `1` without looking at it, and it's safe to move past it. Case 2's swap pulls a value from `nums[high]`, which sits in the *unclassified* region — the value now at `mid` could be a `0`, a `1`, or a `2`, and the loop hasn't looked at it yet. Advancing `mid` there skips classifying a value the algorithm has never actually seen.

**What survives — the tutorial's own asymmetric rule, now with the mechanism behind it stated explicitly:**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++ // swapped-in value came from the already-classified 1-region
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // swapped-in value came from the UNCLASSIFIED region; re-examine it
		}
	}
}
```

**Remaining implementation details:**

- **A single-pass counting alternative exists and is worth naming, not treating as a failed attempt.** Two full passes — count the `0`s, `1`s, `2`s, then overwrite the array from the counts — is correct and simpler to reason about, but it's two passes over the data where the problem specifically asks for one, and it needs the counts as extra state rather than reusing the array's own structure. Worth stating as a legitimate baseline (same role as brute force in the greedy dissections) rather than something to silently discard.
- **The invariant that makes case 0 safe is itself worth restating, not just trusted.** "Everything in `[low, mid)` is a 1" is true only because nothing is ever placed into that range except by the case-1 no-op walk and the case-0 swap's own guarantee — it's an inductive claim across the whole loop, not a fact about any single step, and it's exactly what a candidate needs to say out loud to justify why `mid` can safely skip past a case-0 swap but not a case-2 one.
- **`mid == high` on entry.** Verified: `nums=[2]` (single element) enters the loop once (`mid=0<=high=0`), hits case 2, swaps `nums[0]` with itself, `high` becomes `-1`; loop exits with `mid` still at `0`, unadvanced — array unchanged, still `[2]`, correctly already "sorted" as a single element. No special-casing needed; the loop condition `mid <= high` handles it.

**Patterns surfaced:** P8 (mechanical pattern-matching — reusing "swap, then advance" uniformly across two branches that only look alike, without re-deriving that the two swaps pull from differently-classified regions; the same failure to re-derive which side/step a template's motion is licensed for, seen previously in Container With Most Water and Two Sum II above).

---

## §4 — Same-Direction Pointers: Read And Write

### Move Zeroes ([LeetCode 283](https://leetcode.com/problems/move-zeroes/))

Move all zeroes in `nums` to the end, in place, while preserving the relative order of the non-zero elements.

The tutorial derives this as a one-line diff from Remove Duplicates from Sorted Array — same `read`/`write` skeleton, different keep condition — and even calls out the one place the diff matters ("Note the swap, not the assignment"). That's exactly the trap worth dissecting: a candidate pattern-matching on the *skeleton* rather than re-deriving the postcondition can port the wrong half of the diff.

**Attempt 1 — reuse Remove Duplicates' write step verbatim: `nums[write] = nums[read]`, plain assignment, not a swap.** Remove Duplicates' contract is "return the new length; the caller ignores everything past it" — under that contract, plain assignment is completely correct, because nobody ever looks at what's left in the tail. Move Zeroes' contract is different — the *entire* array must end up correctly ordered, tail included — but the read/write skeleton looks identical enough that a candidate moving fast from one problem to the other can carry the assignment step over without re-checking whether the postcondition it relied on still holds.

Counterexample (verified): `nums = [0,1,0,3,12]`. Correct (swap-based): `[1,3,12,0,0]`. Plain-assignment version, no swap: walking `read` across the array, every non-zero value gets *copied* to `nums[write]` and `write` advances — but nothing ever overwrites the positions the copies came from. Trace: `write=0`; `read=1` (`1`) → `nums[0]=1`, `write=1`; `read=3` (`3`) → `nums[1]=3`, `write=2`; `read=4` (`12`) → `nums[2]=12`, `write=3`. Final array: `[1,3,12,3,12]` — positions 3 and 4 still hold the stale, uncleared values `3` and `12` from before they were read, not zeroes. Every non-zero value ends up in the right *place*, and the order is right — the bug is purely that nothing ever produced a zero in the tail, because assignment doesn't create a "hole" the way a swap does. **Why the swap specifically fixes this:** a swap exchanges `nums[write]` and `nums[read]` instead of overwriting one with the other — the value that used to be at `write` (which, by the loop's own invariant, is either a zero already in place or a zero waiting to be pushed rightward) ends up at `read`'s old position instead of vanishing, which is exactly how zeroes migrate toward the end as a side effect of the same loop that's moving non-zeroes toward the front.

**What survives — swap, not assignment, matching the tutorial's code exactly:**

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

**Remaining implementation details:**

- **`write <= read` always, so the swap never clobbers unread input.** This is the same invariant Remove Duplicates relies on for its plain assignment to be safe (`write` never overtakes `read`) — it's *also* what makes the swap safe here, since swapping two positions where `write <= read` can only ever move a value forward into `read`'s old slot, never lose one. Worth restating explicitly since it's the fact both versions of this problem quietly depend on, even though only one of them needs the swap to be correct.
- **Fully non-zero or fully zero arrays are degenerate but not special-cased, verified.** `nums=[1,2,3]`: swap is a same-index no-op every iteration (`write` and `read` coincide the whole way), array unchanged. `nums=[0,0,0]`: the `if` never fires, `write` stays `0`, array unchanged — correctly already "sorted" in both cases with no extra branch needed.
- **Contrast with a variant that doesn't need the swap.** LeetCode's ["Remove Element"](https://leetcode.com/problems/remove-element/) — remove every occurrence of a given value, order of the remainder preserved, the suffix past the returned length is allowed to be garbage — is, contract-wise, exactly Remove Duplicates again, not Move Zeroes: plain assignment is sufficient there for the same reason it was sufficient in Remove Duplicates. The three problems share one skeleton and split into two different correct endings purely on whether the postcondition constrains the tail.

**Patterns surfaced:** P5 (an entire safety condition — "plain assignment is fine because nobody reads the tail" — copied from a structurally identical-looking past problem into one where the tail is part of the required output; the code still runs, still terminates, and returns an array that's silently wrong only in the positions nobody thought to re-derive).

---

## §7 — Fast And Slow Pointers

### Linked List Cycle ([LeetCode 141](https://leetcode.com/problems/linked-list-cycle/))

Return whether a linked list has a cycle, using Floyd's tortoise and hare: `slow` advances one node per step, `fast` advances two.

**Attempt 1 — check `slow == fast` at the top of the loop, before either pointer has moved.** The loop body has three things in it once written out — check for a collision, then advance both pointers — and there's no obviously wrong order to a candidate who hasn't yet noticed that `slow` and `fast` start at the *same* node.

Counterexample (verified): any list of two or more nodes with no cycle, e.g. `1 -> 2 -> 3 -> nil`. Both pointers start at node `1`. A loop that checks `slow == fast` before ever advancing sees `slow` and `fast` pointing at the identical starting node on the very first pass through the loop body — trivially equal, because neither has moved yet — and reports a cycle immediately, on a list that provably has none. This isn't a rare edge case that needs a long list or a particular shape to trigger; it fires on the first iteration of essentially any call where the loop body executes at all (list length `>= 2`), cycle or not, because the check is testing "have I moved yet," not "have I looped back." Moving the check to *after* both pointers advance — check for a collision only once there's been motion for it to be evidence of — removes the false positive entirely while still correctly detecting a real cycle (verified on `1 -> 2 -> 3 -> 4 -> (back to 2)`).

**What survives — advance first, check second:**

```go
func hasCycle(head *Node) bool {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast { // only meaningful after both have moved at least once
			return true
		}
	}
	return false
}
```

**Remaining implementation details:**

- **Why a single-node list never even reaches the check, either way.** `nums` aside — for a one-node list, `fast.next` is `nil` before the loop body ever runs, so the loop condition itself is false and neither version of the check-ordering bug can fire. The bug is specific to lists with at least one edge to traverse, not to the shortest possible input, which is exactly why it's easy to miss in a quick self-test that only tries a trivial list.
- **The guard `fast != nil && fast.next != nil` has to check both, not just `fast != nil`.** `fast` moves two nodes per step; checking only `fast != nil` before dereferencing `fast.next.next` risks a nil-pointer dereference the moment `fast.next` is `nil` on an odd-length acyclic list. This is the tutorial's own listed pitfall, worth confirming here rather than restating blindly: `1 -> 2 -> 3 -> nil` (odd length) hits `fast.next == nil` exactly when `fast` is at node `3`, and the combined guard stops the loop there instead of dereferencing past the end.
- **Domain — pointer/reference equality, not value equality.** `slow == fast` has to mean "the same node," not "a node holding the same value" — a list with repeated values but no actual cycle (`1 -> 2 -> 1 -> nil`, three distinct node objects, the second and third happening to store equal values) must not be reported as cyclic. Go's `*Node` comparison is pointer identity by default, which gets this right without extra care, but it's worth stating explicitly since a value-comparison language, or a hand-rolled `Equals`, could silently get this wrong.

**Patterns surfaced:** none of P1–P13 quite fits this one — the mechanism is specific to fast/slow initialization (two pointers starting at the identical location, so "no movement yet" and "collision" are indistinguishable at the very first check) rather than a sort key, a boundary operator, or a duplicate-result count. Filed here as a single-instance implementation trap rather than promoted to the catalog, per the catalog's own rule: a pattern earns a slot once it recurs, or once it's clearly general enough that it will. Worth revisiting if a second fast/slow problem (cycle start, middle-of-list) turns up the same "check before motion" shape.

---

*This installment covers five problems from `two-pointers.md`: Two Sum II and 3Sum (§1, §3), Sort Colors (§5), Move Zeroes (§4), and Linked List Cycle (§7). Container With Most Water and Trapping Rain Water (§2) are two-pointer problems already dissected in `decision-archaeology.md` Beat 4, since Container With Most Water is shared with the greedy tutorial — this note doesn't repeat that ground. §6 (Merge Sorted Array, Is Subsequence) and the rest of §7 (cycle start, fixed-gap Nth-from-end) are open for a future pass. `pitfall-patterns.md` gained one new entry, P13, from the work here.*
