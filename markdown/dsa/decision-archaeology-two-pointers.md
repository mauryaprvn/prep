# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the accepted shape for each pointer arrangement — converging, read/write, three-way, per-input, fast/slow. This note plays the candidate arriving there: the first version that looks like a defensible reading of the arrangement, the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, and `decision-archaeology-monotonic-stack-queue.md`; same shared catalog in `pitfall-patterns.md`.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which pointer arrangement from `two-pointers.md` it uses.
2. Play the candidate — write the version that looks like the most natural reading of the arrangement, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud — duplicates, missing categories, an unchecked precondition.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Converging Pointers: What Actually Licenses Which Side Moves

### Two Sum II — Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Given a 1-indexed sorted array, return the indexes of the two numbers that add up to `target`.

**Attempt 1 — when the sum is too small, shrink the window from the right instead of growing it from the left.** "Too small" reads like a signal to *reduce* something, and pulling `right` inward feels like progress toward the target the same way it does in a binary-search-style narrowing. The trap is that shrinking the window from the wrong side removes exactly the values that could have fixed the shortfall.

```go
// WRONG: sum too small "shrinks toward" target by pulling in the right pointer
case sum < target:
    right--
default: // sum > target
    left++
```

Counterexample (verified): `nums = [1,2,3,4]`, `target = 6`. Correct answer is indexes `(2,4)` (values `2+4=6`). Wrong-direction walk: `left=0(1), right=3(4)`: `sum=5<6` → `right--` (wrong rule) → `right=2`. `left=0(1), right=2(3)`: `sum=4<6` → `right--` → `right=1`. `left=0(1), right=1(2)`: `sum=3<6` → `right--` → `right=0`. Now `left=0, right=0`: loop condition `left<right` is false, exit. Returns `[-1,-1]` — never finds the pair, even though it exists. **Why it's wrong:** `nums[left]` is the *smallest* candidate still in play. If the sum is too small, the only way to reach a bigger sum is to replace the smallest contributor with something larger — that means advancing `left`, not discarding a large value by retreating `right`. Retreating `right` throws away exactly the values most likely to fix an undershoot.

**Attempt 2 — apply the same converging walk directly to an unsorted array**, on the theory that "two pointers from the ends" is a general two-sum trick rather than something that specifically depends on sortedness (easy to reach for after seeing the unsorted LeetCode 1 version first).

Counterexample (verified): `nums = [3,2,4]` (unsorted), looking for pairs summing to `6` (the true pair is `2+4`, at positions 1 and 2). Running the converging walk directly on this order: `left=0(3), right=2(4)`: `sum=7>6` → `right--` → `right=1`. `left=0(3), right=1(2)`: `sum=5<6` → `left++` → `left=1`. Now `left=1, right=1`: loop ends. Never finds the pair. **Why it fails:** the entire argument for discarding a whole row or column of the pair grid (`nums[left]` is provably the smallest remaining, `nums[right]` provably the largest) depends on the array being sorted. Without that, `left` and `right` are just the first and last *positions* — a property with no relationship to which value is smallest or largest.

**What survives — the direction is proven by elimination, not by instinct about which value "feels" bigger:**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++ // smallest candidate is too small to ever reach target paired with anything smaller than nums[right]
		default:
			right-- // largest candidate is too big paired with anything bigger than nums[left]
		}
	}
	return [2]int{-1, -1}
}
```

One-line proof: if `sum < target`, every pair `(left, k)` for `k <= right` is also `< target` (since `nums[right]` is the largest available partner), so the entire row is dead and only `left` needs to move; the mirror argument eliminates a column when `sum > target`.

**Remaining implementation details:**

- **1-indexed output.** The problem asks for 1-indexed positions; `left+1, right+1` is not a stylistic choice, it's the stated contract — an implementation that returns raw `left, right` silently answers a different question.
- **Sign-agnostic, verified.** `nums = [-3,-1,2,5]`, `target = 1`: `left=0(-3), right=3(5)`: `sum=2>1` → `right--`. `left=0(-3), right=2(2)`: `sum=-1<1` → `left++`. `left=1(-1), right=2(2)`: `sum=1==1` → match, `(2,3)`. The elimination argument only ever compares relative size, never sign, so negative and mixed-sign inputs work unchanged.
- **Unchecked domain guarantee.** LeetCode 167 guarantees exactly one valid pair exists. The code never verifies this — it simply returns the first match the converging walk reaches. If a variant relaxed that guarantee to "return any valid pair" this is still correct, but if a variant asked for *all* pairs, or the guarantee were silently violated, this code would return one plausible-looking answer with no signal that it stopped looking.

**Patterns surfaced:** P3 (shrinking `right` instead of growing `left` on an undershoot is the same shape as any other carried-state direction flip — the *comparison* was right, the *response* to it was backwards), P8 (running the converging walk on unsorted input borrows the pointer mechanics without the sortedness precondition that makes "leftmost/rightmost" mean "smallest/largest" in the first place), P6 (sign-agnostic proof and the unchecked uniqueness guarantee, both worth stating explicitly).

---

## Beat 2 — Fix One, Converge The Other Two: Duplicates Are Not Free

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets `(a, b, c)` from `nums` such that `a + b + c = 0`.

Once the outer-loop-plus-converging-pointers shape is in place, the interesting mistakes stop being about *finding* a valid triplet and start being about *reporting each one exactly once* — a concern that never came up in Beat 1, where the answer was a single pair.

**Attempt 1 — record a match, then advance both inner pointers by one without checking for duplicate neighbors.** This is the direct carryover of `twoSumSorted`'s match branch: found a hit, advance both sides, keep scanning. Nothing about the mechanics obviously demands more than that.

Counterexample (verified): `nums = [-2,0,0,2,2]` (already sorted). Fix `i=0` (`-2`): `left=1(0), right=4(2)`: `sum=-2+0+2=0` → match, triplet `(-2,0,2)`. Advance both without dedup: `left=2, right=3`. `left=2(0), right=3(2)`: `sum=-2+0+2=0` → match **again**, the same triplet `(-2,0,2)` reported a second time. **Why it fails:** two adjacent `0`s at indices 1 and 2 are equal in value, so both produce the identical value-triplet once paired with `-2` and `2` — the algorithm is enumerating index combinations, but the problem asks for unique *value* combinations, and nothing about "advance both pointers by one" collapses two index paths that resolve to the same values.

**Attempt 2 — add the inner duplicate skip, but forget the equivalent skip on the outer fixed index.** Having just learned the inner pointers need it, it's easy to treat that as the whole fix and not notice the outer loop has the identical exposure.

Counterexample (verified): `nums = [-1,-1,0,1,2]` (sorted). Fix `i=0` (`-1`): converging with inner dedup finds `(-1,-1,2)` then `(-1,0,1)`, both legitimately distinct — correct so far. Now `i=1`, also value `-1`, **without** skipping it as a duplicate of `i=0`: `left=2(0), right=4(2)`: `sum=-1+0+2=1>0` → `right--`. `left=2(0), right=3(1)`: `sum=-1+0+1=0` → match, triplet `(-1,0,1)` — **already reported at `i=0`**. **Why it fails the same way:** the two `-1`s at indices 0 and 1 are the same value; fixing either one as the outer element and running the identical inner scan rediscovers the identical set of triplets. The inner dedup only ever protects against duplicates found *within one fixed `i`*; it has no visibility into the outer loop repeating the same `i` value.

**What survives — sort first, then skip duplicates at every level that walks across a sorted run: the outer index and both inner pointers.**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break // smallest remaining is already positive, no triplet can sum to 0
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue // duplicate fixed element would rediscover the same triplets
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
					left++ // skip duplicate left
				}
				for left < right && nums[right] == nums[right-1] {
					right-- // skip duplicate right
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

- **All-zero stress case, verified.** `nums = [0,0,0,0]`: fixing `i=0`, the inner match loop's duplicate-skip advances `left` from 1 straight through to 3 and the outer skip discards `i=1` as a duplicate of `i=0` — the function returns exactly one triplet, `[0,0,0]`, not four.
- **The early `break` is target-specific, not general.** `nums[i] > 0: break` is only valid because the target sum is `0` and the array is sorted ascending — once the smallest remaining value is positive, no combination of three ascending values can reach `0`. Porting this exact condition into a "3Sum equal to an arbitrary target" variant (or 3Sum Closest) without re-deriving it would prune too aggressively or not at all; the sort key and the converging idea carry over, this specific early exit does not.
- **Complexity.** `O(n log n)` for the sort, `O(n^2)` for the outer loop times the inner converging scan — the duplicate-skip loops don't add an asymptotic cost, since each index is only ever advanced past once, total.

**Patterns surfaced:** P22 (both wrong attempts collapse different index paths onto the same value combination — a new shape, not covered by the existing catalog's tie-break or sort-key entries, since the bug isn't about *which* item is picked but about *reporting the same picked-set twice*), P6 (the early-break optimization is a target-specific domain assumption, worth naming rather than porting silently).

---

## Beat 3 — Three-Way Partition: Not Every Swap Licenses The Same Advance

### Sort Colors — Dutch National Flag ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place, in one pass.

**Attempt 1 — treat both swap branches symmetrically: after any swap, advance `mid`.** The `0`-branch advances `mid` after its swap, so it reads as a uniform rule — "you just placed a value at `mid`, move past it" — rather than something specific to which branch fired.

```go
// WRONG: mid++ added to the case-2 branch, mirroring case 0
case 2:
	nums[mid], nums[high] = nums[high], nums[mid]
	high--
	mid++ // <-- the bug
```

Counterexample (verified), minimal three-element input `nums = [1,2,0]`: `low=mid=0, high=2`. `nums[0]=1` → case 1: `mid=1`. `nums[1]=2` → case 2: swap `nums[1], nums[2]` → array is `[1,0,2]`; `high--` → `high=1`; **wrong version also does `mid++`** → `mid=2`. Loop check `mid<=high`: `2<=1` false, stop. Final array: `[1,0,2]` — **not sorted**. The correct version (no `mid++` on case 2) instead re-examines index 1 after the swap: `nums[1]=0` (the value just swapped in) → case 0: swap `nums[low], nums[mid]` → `[0,1,2]`; `low++, mid++`. Loop ends. Final: `[0,1,2]`, correct.

**Why the asymmetry is real, not arbitrary:** the case-0 swap pulls its replacement from `nums[low]` — a position the loop invariant guarantees holds a `1` (or, on the very first swap, is `mid` itself). The value that lands at `mid` after that swap is *already known*. The case-2 swap pulls its replacement from `nums[high]` — a position in the still-unclassified region. The value that lands at `mid` after *that* swap has never been looked at; it could be a `0`, a `1`, or another `2`. Advancing past it discards the only chance to classify it before the loop moves on.

**What survives — advance `mid` only when the swap's source was already classified:**

```go
func sortColors(nums []int) {
	low, mid, high := 0, 0, len(nums)-1
	for mid <= high {
		switch nums[mid] {
		case 0:
			nums[low], nums[mid] = nums[mid], nums[low]
			low++
			mid++ // safe: the value that arrived came from the known 1-region
		case 1:
			mid++
		case 2:
			nums[mid], nums[high] = nums[high], nums[mid]
			high-- // NOT mid++: the value that arrived is from the unclassified region
		}
	}
}
```

**Remaining implementation details:**

- **Missing color classes don't need special-casing, verified.** `nums = [1,1,0]`: `mid` walks through both `1`s (`mid=0→1→2`), then hits the `0` at index 2, swaps with `low=0`, giving `[0,1,1]`; `high` never moves because no `2` ever appears at `mid`. No `2`-branch fires, no separate guard needed — the invariant holds regardless of which colors are actually present.
- **Single-element array.** Trivially sorted; the loop body runs at most once, whichever branch the sole element's value routes it through.
- **Doesn't generalize past three categories in one pass.** The three-pointer trick specifically exploits having exactly one "known" region (`0..low`) and one "known" region (`high..end`) bracketing a single unknown middle. A fourth distinct value has nowhere in that structure to be "already known" the way `0` and `2` are — a `k`-category version falls back to counting sort or repeated two-way partitioning, not a direct extension of this exact pointer arrangement.

**Patterns surfaced:** P23 (new — a swap's source, not the fact that a swap happened, is what licenses skipping re-examination; the same "swap and advance" shape is safe in one branch and silently wrong in the other because only one branch's source is provably already classified).

---

## Beat 4 — Fast And Slow: The Reset Has To Change Two Things, Not One

### Linked List Cycle II — Find The Cycle Entry ([LeetCode 142](https://leetcode.com/problems/linked-list-cycle/))

Given a linked list, return the node where the cycle begins, or `nil` if there is none.

Setup for the counterexamples below: `A -> B -> C -> D -> E -> C` (the tail re-enters at `C`, forming a 3-node cycle `C -> D -> E -> C`). The true cycle entry is `C`. Phase 1 (tortoise steps 1, hare steps 2, both from `A`) collides at `D`: `slow` visits `A,B,C,D`; `fast` visits `A,C,E,D` — both land on `D` after three iterations. `D ≠ C`: the meeting point is *inside* the cycle, but it is not, in general, the entry.

**Attempt 1 — return the collision node itself as the answer, skipping any second phase.** Phase 1 already proves a cycle exists and hands back a node that's unmistakably inside it; treating that node as "the start of the cycle" is a tempting shortcut, especially since it's already sitting in a variable.

Counterexample: the collision point above is `D`. The true entry is `C`. They're different nodes — the shortcut is wrong whenever the pre-cycle tail (`A -> B`) has any length at all. It happens to look right only in the special case where the cycle starts at the head itself, which is exactly the case least likely to be in the interviewer's test data.

**Attempt 2 — reset one pointer to the head for the second phase, but leave its speed at 2 (forgetting to resync both pointers to speed 1).** Having just built a "fast pointer moves twice as fast" habit in phase 1, it's easy to reset *position* for phase 2 without separately reconsidering *speed* — the two feel like one setting, not two independent choices that both need to be re-derived.

Counterexample (verified): reset `slow` to `A`, keep `fast` at the phase-1 collision point `D`, but **fast keeps moving 2 steps per iteration** while `slow` moves 1. `iter 1`: `slow: A→B`. `fast`, two steps from `D`: `D→E→C` (wraps) → `fast=C`. `iter 2`: `slow: B→C`. `fast`, two steps from `C`: `C→D→E` → `fast=E`. `iter 3`: `slow: C→D`. `fast`, two steps from `E`: `E→C→D` (wraps) → `fast=D`. Now `slow=D, fast=D` — they meet, but at `D`, not `C`. **Why it fails:** the algebra behind the reset (`L = nC - k`, where `L` is the pre-cycle length, `C` the cycle length, `k` the distance from entry to the phase-1 collision) is derived assuming *both* pointers close the remaining distance at the same rate during phase 2. Carrying phase 1's speed difference into phase 2 breaks the exact equation the reset relies on.

**What survives — reset one pointer to the head, and step *both* pointers one node at a time until they meet:**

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

Verified on the setup above: `slow` resets to `A`, `fast` stays at `D`, both now step 1. `iter 1`: `slow: A→B`, `fast: D→E`. `iter 2`: `slow: B→C`, `fast: E→C` (wraps). `slow=C=fast` — meet at the true entry, `C`, after exactly `L=2` steps.

**Remaining implementation details:**

- **Which variable gets reset to the head doesn't matter — only that both end up at speed 1.** Reset `fast` to the head instead of `slow`, keep the (renamed) other pointer at the collision point, step both by 1: the algebra is symmetric in the two pointers' *names*, not just their positions, so this variant works identically. The bug in Attempt 2 was never about *which* pointer got repositioned — it was about leaving one pointer's speed unchanged.
- **The `fast == nil || fast.next == nil` guard is load-bearing, verified.** On an acyclic list `A -> B -> C -> nil`: the phase-1 loop's own condition (`fast != nil && fast.next != nil`) exits normally once `fast` reaches `C` (`fast.next == nil`) — it never hits the `slow == fast` break. Without checking this afterward, the code can't distinguish "exited because a cycle was found" from "exited because the list ended," and would walk into phase 2 with a `fast` pointer that's about to be dereferenced past the end of the list.
- **Self-loop boundary (`L = 0`), verified.** A single node pointing to itself: `slow` and `fast` both start at that node; one phase-1 iteration sets `slow = head.next = head` and `fast = head.next.next = head`, so they collide immediately at `head`. Phase 2 resets `slow` to `head` — already equal to `fast` — and returns `head` with zero extra steps. No special case needed; the general proof already covers `L = 0`.

**Patterns surfaced:** P3 (leaving `fast`'s speed at 2 after repositioning it is the same shape as any other carried-state change made in only one dimension — position was re-derived, speed was not), P6 (the guard clause distinguishing "no cycle" from "found a cycle" is exactly the kind of unstated precondition that fails loudly here — a nil dereference — rather than silently, worth contrasting with cases elsewhere in the catalog where a missing guard fails quietly instead).

---

## 5. Interview Script: The Fork Checklist

State these out loud before writing code, for this problem or any two-pointer problem it resembles:

```text
1. Direction: for a converging pair, name which side is provably too small or too large
   right now, and confirm the response moves that side, not the other one.
2. Precondition: does this arrangement require sortedness (converging), a fixed gap
   (Nth-from-end), or a speed ratio (fast/slow)? State it before reusing the shape on
   different input.
3. Duplicate ownership: if the objective counts unique values rather than unique index
   tuples, name every level of the scan that walks across a sorted run of equal values
   and needs its own skip.
4. Swap source: in a multi-way partition, before advancing past a position you just
   swapped into, ask whether the value that arrived was already classified or came from
   unexamined territory.
5. Reset completeness: when repositioning a pointer for a second phase, list every
   property that moved with it in phase one (not just position — speed, role, direction)
   and re-derive each one for the new phase individually.
```

Every fork above maps to one line in this checklist, and each line names a *kind* of decision (elimination direction, precondition, duplicate scope, swap provenance, reset completeness), not a fact specific to any one problem.
