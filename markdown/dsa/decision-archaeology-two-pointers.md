# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the accepted shape for each pointer arrangement — converging from sorted ends, read/write in the same direction, three-way partition, fast/slow at different speeds — and names the invariant each one keeps. This note plays the candidate arriving there: the first instinct that looks like a defensible reading of the same shape, the concrete input that breaks it, and the property of the shape the wrong version quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was run against the actual (buggy) code in Python — not eyeballed — and cross-checked against either a brute-force search or the tutorial's own accepted solution.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which section of `two-pointers.md` it belongs to.
2. Play the candidate — write the version that looks like the most literal reading of "two pointers," and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong output, and the correct output confirmed independently.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the algorithm is right, stress-test the detail a candidate glosses over — sign, duplicates, which side of a swap is already classified.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

---

## Beat 1 — Converging Pointers: Which Side Is Licensed To Move

### Two Sum II — Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Given a 1-indexed sorted array, return the indices of the two numbers that add up to `target`.

**Attempt 1 — ignore the target, always advance whichever side holds the smaller value.** `left`/`right` converging from the ends is already the recognized shape for a sorted array; the most literal way to move them without thinking about `target` at all is to imitate the merge-two-sorted-arrays instinct — "the smaller value has less far to go, so advance it" — and simply check `nums[left] + nums[right] == target` at every step along the way.

Counterexample (verified): `nums = [-8, -2, -1]`, `target = -10`. The true pair is `(-8, -2)` at indices `(0, 1)`. Tracing the smaller-value-first rule: `l=0(-8), r=2(-1)`, sum `-9 ≠ -10`; `nums[l](-8) < nums[r](-1)`, so advance the smaller value, `l=1`. Now `l=1(-2), r=2(-1)`, sum `-3 ≠ -10`; `nums[l](-2) < nums[r](-1)` again, so `l` advances once more to `l=2`. `l == r`, loop ends — no pair reported, though one exists. **Why it fails:** "smaller value" is a property of the item itself, exactly the shape P1 names — it says nothing about whether growing or shrinking the sum is what the search currently needs. The correct pair required *shrinking* `right` first (since the initial sum was already too far below target on the wrong side), not repeatedly advancing whichever number happened to be smaller.

**Attempt 2 — get the shape right, but move the mirrored side.** Having ruled out "smaller value first," a candidate reaching for the target-comparison rule can still get the direction backwards: advance `right` when the sum is too small, and `left` when the sum is too big — the opposite of what the correct pass does.

Counterexample (verified): `nums = [1, 2, 3, 4, 5]`, `target = 9`. The true pair is `(4, 5)` at indices `(3, 4)`. Tracing the reversed rule: `l=0(1), r=4(5)`, sum `6 < 9` → reversed rule decrements `right` → `r=3`. `l=0(1), r=3(4)`, sum `5 < 9` → `r=2`. `l=0(1), r=2(3)`, sum `4 < 9` → `r=1`. `l=0(1), r=1(2)`, sum `3 < 9` → `r=0`. `l == r`, loop ends — no pair found. **Why it fails:** when the sum is too small, the only candidate that can raise it without losing width is the smaller number — increasing `left` moves to a strictly larger value while keeping `right` fixed at the current largest candidate. Decrementing `right` instead can only ever lower the sum further, moving away from the target it was supposed to approach. This is P8's shape: the converging-pointers *template* was pattern-matched correctly, but which side the current comparison licenses moving was never re-derived, just guessed at by mirroring the wrong half of the rule.

**What survives — move `left` up when the sum is too small, `right` down when it's too big:**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // only increasing the smaller candidate can raise the sum
		case sum > target:
			right-- // only decreasing the larger candidate can lower the sum
		}
	}
	return [2]int{-1, -1}
}
```

**One-line proof:** if `sum < target`, then `nums[left]` paired with anything at or below `right` is also `< target` (since `right` is already the largest value in play), so the entire row `(left, k)` for `k <= right` is dead and `left` is safe to discard; the mirror argument eliminates the corresponding column when `sum > target`.

**Remaining implementation details:**

- **Sign-agnostic, verified.** The counterexamples above use negative numbers throughout and the proof never leans on non-negativity — it only ever compares `sum` to `target` and discards a whole row or column. LeetCode 167 guarantees positive integers, but nothing about the argument requires it.
- **Duplicates need no special handling.** The problem guarantees exactly one solution, so unlike 3Sum below there is no "unique output" requirement to protect — a duplicate value simply behaves like any other value in the comparison.
- **Termination on an unreachable target.** `nums = [1, 2]`, `target = 100`: `l=0, r=1`, sum `3 < 100` → `left++` → `l == r`, loop ends, `[-1, -1]` returned. No special-casing needed; the same elimination argument that finds a real pair also correctly exhausts the search space when none exists.

**Patterns surfaced:** P1 (advancing whichever value is smaller, independent of `target`, is a selection rule on the item's own property rather than its effect on reaching the goal), P8 (the converging-pointer template applied with the comparison-to-movement mapping mirrored instead of re-derived), P6 (sign-agnostic proof, confirmed rather than assumed).

---

## Beat 2 — Sortedness Is A Precondition Of The Template, Not A Convenience

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets `(a, b, c)` from `nums` such that `a + b + c = 0`.

**Attempt 1 — fix `i` in a loop, converge `left`/`right` over the rest of the array as given, without sorting first.** Two Sum II already established "fix one end, converge the other two with a sum comparison" as a working shape; nothing in that shape visibly *requires* sortedness — the comparison `sum < 0` / `sum > 0` still type-checks and still moves a pointer on any array.

Counterexample (verified): `nums = [-4, 0, 4, -3]`. The only valid triplet is `(-4, 0, 4)`, confirmed by brute force. Running the converging pass directly on the array in its given order: for `i=0` (`-4`), `l=1(0), r=3(-3)`, sum `-4+0-3=-7 < 0` → `l++` → `l=2(4), r=3(-3)`, sum `-4+4-3=-3 < 0` → `l++` → `l == r`, no match. For `i=1` (`0`), `l=2(4), r=3(-3)`, sum `0+4-3=1 > 0` → `r--` → `l == r`, no match. The pass reports **zero** triplets — a complete miss, not a reordering. Sorting first (`[-4,-3,0,4]`) and repeating the identical logic finds it immediately: `i=0(-4)`, `l=1(-3), r=3(4)`, sum `-3 < 0` → `l++` → `l=2(0), r=3(4)`, sum `0 = 0` → match. **Why it fails:** the elimination argument behind "discard a whole row/column" depends on `right` being provably the largest remaining candidate and `left` the smallest — a fact that is only true when the subarray is sorted. On the unsorted input, incrementing `left` after a too-small sum can move to an even *smaller* value (as it does at `i=0` above, where `nums[2]=4` is not obviously related to "larger than `nums[1]=0`" by position), so the comparison no longer eliminates the region it claims to. This is the same shape P8 already names for Boats to Save People: the pointer *mechanics* were borrowed without the sortedness *precondition* that gives left/right their meaning.

**Attempt 2 — sort correctly, converge correctly, but skip a duplicate value with a single `if` instead of a `while`.** Once the sort/converge shape is right, the remaining requirement — unique triplets only — needs every run of equal values at the boundary to be skipped, not just the one adjacent to it. A candidate who has only ever tested inputs with a single repeated pair reaches for one `if` per side, on the theory that "skip the next one" handles the duplicate.

Counterexample (verified): `nums = [-3, 0, 0, 0, 3, 3, 3]` (sorted). Correct output is `[(-3, 0, 3), (0, 0, 0)]` — two triplets. The single-`if` version reports `[(-3, 0, 3), (-3, 0, 3), (0, 0, 0)]` — `(-3, 0, 3)` twice. Trace for `i=0` (`-3`): `l=1(0), r=6(3)`, sum `0` → record `(-3,0,3)`. Single-`if` dedup: `nums[1]==nums[2]` (`0==0`) → skip once, `l=2`; `nums[6]==nums[5]` (`3==3`) → skip once, `r=5`; then `l++ → 3`, `r-- → 4`. Now `l=3(0), r=4(3)`, sum `-3+0+3=0` → a **second** `(-3,0,3)` is recorded, because only one of the three duplicate `0`s and one of the three duplicate `3`s were consumed by the single `if` — two of each remain adjacent, close enough to produce the same match again on the very next comparison. **Why it fails:** this is exactly P19's shape — "a repair loop bounded by an invariant needs a `while`, not an `if`." The invariant being protected ("don't revisit a value already paired at this position") can be violated by more than one step at a time whenever three or more duplicates sit in a row, and a single conditional only ever corrects for exactly one.

**What survives — sort first, converge with the target-comparison rule from Two Sum II, and skip every duplicate in a run with a `while`:**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break // sorted ascending: nums[i] and everything after it is positive, can't sum to 0
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue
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
					left++ // consume the WHOLE run, not one step of it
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

**One-line proof of the dedup:** after a match, every value still equal to `nums[left]` (respectively `nums[right]`) would reproduce an identical triplet if paired again, so the `while` must walk past the entire equal run — not stop at the first duplicate found — before advancing past it.

**Remaining implementation details:**

- **`break` vs `continue` on `nums[i] > 0` is an efficiency fork, not a correctness one — worth telling apart from the bugs above.** Once sorted ascending, `nums[i] > 0` implies every later `nums[j]` is also `> 0`, so no later `i` can possibly reach a triplet summing to zero either. `continue` would still visit (and correctly reject) every remaining `i`, just slower; `break` exploits the same fact the sort already guarantees to skip straight to the end. Unlike the two attempts above, getting this "wrong" doesn't produce a wrong answer — it's a reminder that not every deviation from the accepted code is a bug, and it's worth being able to say which kind a given change is before assuming the worst.
- **The outer dedup (`nums[i] == nums[i-1]`) is safe for the same interchangeability reason as P7's safe ties**, not a coincidence: two equal outer values would search the exact same `left`/`right` range with the exact same target-zero condition, so skipping the second is not losing any triplet the first `i` didn't already find.
- **Domain — target is fixed at zero.** The early `break` and the general shape both lean on comparing against `0` specifically (`sum < 0` cleanly means "too small" regardless of `nums[i]`'s own sign); a generalized "3Sum equals `k`" variant keeps the sort/converge/dedup shape but loses the free `nums[i] > 0` early-exit, since a positive `nums[i]` can still be part of a valid triplet when `k > 0`.

**Patterns surfaced:** P8 (sortedness borrowed as a mechanical precondition without being re-derived, the same shape as Boats to Save People applying extremes-pointer mechanics to an unsorted array), P19 (a single `if` instead of a `while` to skip a duplicate run — the same "one correction isn't enough when more than one step of repair is needed" mechanism already seen in Minimum Size Subarray Sum's shrink loop), P7 (outer-loop tie confirmed safe by interchangeability, not just assumed).

---

## Beat 3 — Three-Way Partition: An Asymmetric Swap Needs An Asymmetric Advance

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place, in one pass.

**Attempt 1 — treat the two swap branches symmetrically: advance `mid` after every swap, including the one with `high`.** The Dutch-flag skeleton has one branch that swaps-and-advances (`case 0`) and one that swaps-without-advancing (`case 2`); a candidate copying the first branch's shape onto the second — "a swap happened, so move past it" — is a completely reasonable-looking generalization if you haven't yet asked what's actually known about the value that arrives at `mid` in each case.

Counterexample (verified): `nums = [1, 2, 0]`. Correct output is `[0, 1, 2]`. Tracing the buggy version (`mid++` added to the `case 2` branch): `low=0, mid=0, high=2`. `nums[0]=1` → case 1, `mid++` → `mid=1`. `nums[1]=2` → case 2: swap `nums[1]` and `nums[high=2]`, giving `nums=[1,0,2]`, `high=1`; buggy rule also does `mid++` → `mid=2`. Loop condition `mid <= high` is now `2 <= 1`, false — loop ends immediately. Final array: `[1, 0, 2]` — wrong; the `0` that landed at index `1` from the swap was never examined. The correct version, which leaves `mid` at `1` after the `case 2` swap, re-examines `nums[1]` (now `0`) on the next iteration, correctly swaps it into the `low` region, and reaches `[0, 1, 2]`. **Why it fails:** this is P3's shape exactly — a step (`mid++`) that is correct in one branch is carried into a sibling branch without re-deriving what it would mean there. `case 0`'s swap pulls a value from `nums[low]`, which the loop invariant guarantees is either already a `1` (from the finalized `1`-region) or, when `low == mid`, the same `0` you started with — either way, a value already known to `mid`'s satisfaction, safe to step past. `case 2`'s swap instead pulls a value from `nums[high]`, which sits in the *unexamined* region — the entire reason `case 2` exists is that this value hasn't been classified yet. Advancing `mid` past it discards that classification before it happens.

**What survives — advance `mid` on `case 0` and `case 1`, but leave it in place on `case 2` so the freshly swapped-in value gets examined next:**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++ // value pulled from low is already known to be a 1 (or is the same 0), safe to pass
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // value pulled from high is UNCLASSIFIED, mid must re-examine it
		}
	}
}
```

**Remaining implementation details:**

- **The invariant that licenses the asymmetry, stated precisely:** at every point in the loop, `nums[0:low)` is all `0`s, `nums[low:mid)` is all `1`s, `nums[mid:high+1)` is unknown, and `nums[high+1:]` is all `2`s. `case 0`'s swap always draws from the "all `1`s" region (or, in the degenerate `low == mid` case, from `mid` itself); `case 2`'s swap always draws from the "unknown" region. The advance rule for each branch is a direct restatement of which region it draws from — this is the sentence a candidate should be able to say out loud before writing the swap line, not something to intuit from the shape of the code afterward.
- **Domain — exactly three known categories.** The technique as written hard-codes `0`, `1`, `2`; it does not generalize to a fourth category by adding a fourth pointer, since the argument above depends on there being exactly one "unknown" region flanked by two finalized ones on either side. A `k`-way generalization (for `k > 3`) is a different technique (counting sort, or recursive two-way partitioning), not an extension of this one.
- **Ties are free.** Multiple `0`s, `1`s, or `2`s never require a secondary comparison — every value in `{0,1,2}` is handled by exactly one `case`, and the partition only needs to know which of the three groups an element belongs to, never its position relative to another element in the same group.

**Patterns surfaced:** P3 (the `mid++` step, correct for `case 0`, carried into `case 2` without re-deriving that the swapped-in value's provenance — and therefore its classification status — differs between the two branches).

---

## Beat 4 — Fast/Slow Pointers: What The Collision Actually Proves

### Linked List Cycle II ([LeetCode 142](https://leetcode.com/problems/linked-list-cycle-ii/))

Given a linked list, return the node where the cycle begins, or `nil` if there is no cycle.

**Attempt 1 — reuse the fixed-gap idea from Remove Nth From End instead of a speed difference.** `two-pointers.md` §7 teaches two different two-pointer mechanisms back to back: a *speed* difference (fast/slow, 2x vs 1x) for cycle detection, and a *fixed gap* (both pointers move one step per iteration, one starts `n` nodes ahead) for finding the `n`th node from the end. Both are "two pointers on a linked list, one ahead of the other" — a candidate who has just used the fixed-gap version successfully can reasonably reach for it again here instead of the speed-difference version.

Counterexample (verified): build a list with a cycle of length 5, `trail` and `lead` both moving one step per iteration with `lead` started 2 nodes ahead. Run for 2,000 iterations: `lead` and `trail` never collide — the loop never terminates. **Why it fails:** when both pointers move at the same speed, the number of nodes between them never changes, cycle or no cycle. Outside a cycle this is harmless (the list just ends and `lead` hits `nil`), which is exactly why the fixed-gap trick works for Remove Nth From End — that problem has no cycle to get stuck in. Inside a cycle, "the same gap forever" means the two pointers only ever collide if the gap happened to already be an exact multiple of the cycle length *before entering it* — a coincidence the algorithm has no way to arrange, since it doesn't know the cycle length in advance. This is P8's shape again: the fixed-gap *mechanism* was borrowed from a problem where it works, without re-deriving that its correctness there depends on the structure being finite and acyclic — a precondition a cycle specifically violates.

**Attempt 2 — get the detection right (speed difference), but report the collision point itself as the cycle's start.** Once `slow` and `fast` (moving at 1x and 2x) provably collide somewhere inside the cycle, it's tempting to treat "they finally agree on a node" as "they found the answer" and return that node directly, skipping the reset-and-walk-together phase.

Counterexample (verified): a list with a 3-node tail leading into a 4-node cycle, entry node at index `3`. The correct algorithm (detect, then reset `slow` to `head` and advance both by one step until they meet again) reports index `3` — the true entry. Returning the raw collision point directly instead reports index `4` — one node past the true entry, and wrong. **Why it fails:** the collision point is only guaranteed to be *somewhere inside the cycle*; exactly where depends on the tail length and how many extra laps the fast pointer made before catching up, neither of which is the entry index in general. The collision is real output from a real mechanism, but it answers a different question ("where do two runners moving at these particular speeds first agree") than the one asked ("where does the cycle begin") — the two happen to coincide only when the tail length is zero.

**What survives — detect via speed difference, then re-derive the entry with a second, equal-speed walk:**

```go
func detectCycle(head *ListNode) *ListNode {
	slow, fast := head, head
	for fast != nil && fast.Next != nil {
		slow = slow.Next
		fast = fast.Next.Next
		if slow == fast {
			slow = head
			for slow != fast {
				slow = slow.Next
				fast = fast.Next
			}
			return slow
		}
	}
	return nil
}
```

**Why the reset-and-walk actually lands on the entry (the algebra behind Attempt 2's failure):** let `L` be the distance from `head` to the cycle's entry, `C` the cycle length, and `k` the distance from the entry to the collision point. By the time they collide, `slow` has traveled `L + k`, and `fast` has traveled `2(L+k)` — but `fast` has also lapped the cycle some whole number of extra times, so `2(L+k) = L + k + nC` for some integer `n`, giving `L = nC - k`. Resetting `slow` to `head` and advancing both by one step: `slow` reaches the entry after exactly `L` steps; `fast`, still at the collision point, reaches the entry after `nC - k` steps of its own — which is the same number, `L` — because walking `nC - k` steps from a point `k` steps past the entry lands back on the entry after `n` full laps. Both pointers arrive at the entry simultaneously, which is exactly why "keep walking until they meet again" is guaranteed to stop there and nowhere else.

**Remaining implementation details:**

- **`fast != nil && fast.Next != nil`, checked in that order — not swapped.** Short-circuit evaluation means `fast != nil` must be checked first; testing `fast.Next != nil` before confirming `fast != nil` dereferences a nil pointer on any list without a cycle, the moment `fast` walks off the end. This is a loud failure (a crash), not a silent wrong answer — worth noting as the opposite flavor from most boundary mistakes in this catalog, which tend to return a plausible-looking wrong number instead.
- **A single self-looped node (`head.Next == head`) is not a special case.** `fast` and `slow` both start at `head`; on the first iteration `slow = head.Next = head` and `fast = head.Next.Next = head`, so they collide immediately with `slow == fast == head`. The reset phase then trivially confirms `head` as the entry in zero additional steps — the general algebra (`L = 0` here) covers this without a dedicated branch.
- **Domain — a list, not an array.** Nothing about the argument depends on node values at all, only on pointer identity (`slow == fast` compares which node, not what it holds) — a list of nodes that all happen to carry the same value is exactly as easy as one where every value is distinct, unlike, say, a duplicate-value fork in a sorted-array two-pointer proof.

**Patterns surfaced:** P8 (the fixed-gap mechanism, safe on a finite acyclic list, borrowed into a cyclic structure where a constant gap never closes — the same "precondition silently dropped" shape as 3Sum's unsorted-array attempt and Boats to Save People's unsorted extremes), P22 (new — mistaking the collision point for the cycle entry: a real, reproducible byproduct of the mechanism, mistaken for the answer without the algebra that would show whether the two actually coincide).

---

## 5. Interview Script: The Fork Checklist

State these out loud before writing a two-pointer solution, for any of the problems above or one that resembles them:

```text
1. Which side is licensed to move? For a converging pair, name the property being compared
   against (a target, a shorter wall) — never advance a side because of its own value alone,
   and never assume a comparison mirrors correctly without re-deriving it (Beat 1).
2. Does the technique require sortedness, or any other precondition, before the pointer
   mechanics mean what you think they mean? Name it before writing the loop, not after a
   counterexample forces you to (Beat 2).
3. If the problem needs unique output (not just a correct one), does every repair step
   consume an entire run of duplicates, or only one step of it? A single `if` handles one
   duplicate; a `while` is what the invariant actually requires (Beat 2).
4. In a multi-branch swap (three-way partition, sliding-window repair), does every branch's
   advance rule match what that branch's swap actually proves about the value it pulled in?
   Copying an advance rule from a sibling branch is only safe if the provenance matches (Beat 3).
5. When two pointers converge to a stopping condition — a collision, a threshold, a match —
   is that stopping state itself the answer, or a byproduct that still needs translating back
   to the answer through an explicit relationship? Don't return the byproduct on faith (Beat 4).
```

Every line above maps to one beat in this note, and each names a *kind* of decision (movement license, precondition, repair completeness, provenance, byproduct-vs-answer) rather than a fact specific to any one problem — the same generalization `interval-scheduling-decision-audit.md` and `decision-archaeology-binary-search.md` end on.
