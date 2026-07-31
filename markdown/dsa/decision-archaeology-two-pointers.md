# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches one core promise — total pointer movement is `O(n)` because every step either commits an answer cell or eliminates a region that provably cannot contain the answer — and shows how that promise gets reused across five different pointer shapes: converging, same-direction read/write, three-way partition, one-pointer-per-sequence, and fast/slow. This note plays the candidate meeting each shape's key decision for the first time: the version of the code that looks like a small, defensible reading of the shape, the verified input that breaks it, and the property of the "provably eliminates a region" promise that the wrong version quietly gave up. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, and `decision-archaeology-sliding-window.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was found or checked by running the actual (buggy) logic against a brute-force reference — either exhaustive enumeration over small inputs or a direct simulation — not eyeballed. Container With Most Water, the third problem in `two-pointers.md` §2, already has a full three-pattern dissection in `decision-archaeology.md` (P2's sort-erases-the-width-dimension, P4's area-isn't-monotonic-even-though-width-is, and P8's always-move-left mechanical error) — this note doesn't repeat that ground and picks the two-pointer catalog back up from there.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which decision from `two-pointers.md` it turns on.
2. Play the candidate — write the version that looks like the most literal or most tempting reading of the shape, and say why it's attractive.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently (brute force, exhaustive enumeration, or hand simulation of the reference algorithm).
4. Once the algorithm is right, name what invariant the fix restores.
5. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — The Direction Fork: Which Side Moves When The Sum Misses

### Two Sum II - Input Array Is Sorted ([LeetCode 167](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/))

Given a 1-indexed sorted array, return indexes of two numbers that add up to `target`.

`two-pointers.md` §1 states the rule as one line each way: `sum < target -> left++`, `sum > target -> right--`. That's two independent decisions, made to look like one because they're adjacent `case` branches — and it's tempting to wire them up by pattern-matching the comparison operator to the pointer that's spelled first in the source, rather than re-deriving which side each branch actually licenses moving.

**Attempt — swap which branch moves which pointer.** `sum < target` reads naturally as "the right side is too big," so a candidate copying the shape without re-deriving it might retreat `right` on a too-small sum and advance `left` on a too-big one — the mirror image of the correct wiring:

```go
// WRONG: retreats right when the sum is too small, advances left when it's too big
func twoSumWrong(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			right-- // WRONG
		case sum > target:
			left++ // WRONG
		}
	}
	return [2]int{-1, -1}
}
```

Counterexample (verified): `nums = [1,2,3,4,6]`, `target = 6` (true answer: indexes `2,4`, values `2+4`). Trace: `left=0(1), right=4(6)`: `sum=7 > 6` → wrong branch advances `left`; `left=1(2)`: `sum=8 > 6` → `left++`; `left=2(3)`: `sum=9 > 6` → `left++`; `left=3(4)`: `sum=10 > 6` → `left++`; now `left=4=right`, loop ends. Reported: no pair found. `right` never moved once in this entire run, even though the true answer (`2+4=6`) requires shrinking `right` from `6` down to `4` — the wrong branch never even considers it, because every sum in this trace is `>= target` and the wrong wiring routes every one of those into advancing `left` instead.

**Why the instinct is wrong:** `sum < target` means the pair is too small and needs to grow — the only way to grow the sum of a sorted pair is to trade the smaller endpoint for something bigger, i.e. advance `left`. Retreating `right` instead can only shrink or hold the sum (since `nums[right-1] <= nums[right]`), which is the opposite of what's needed. The comparison operator names what's wrong with the current pair, not which pointer's letter it resembles; the fix has to come from re-deriving "which move can possibly help," the same discipline `two-pointers.md`'s own exchange argument spells out for `twoSumSorted` and Container With Most Water alike.

**What survives:** the original wiring — `sum < target -> left++`, `sum > target -> right--` — each move eliminates the row or column that is now provably out of reach, exactly as `two-pointers.md` §1 argues.

**Patterns surfaced:** P8 (mechanical pattern-matching without re-deriving which side moves) — a new instance on the shape's simplest member, Two Sum II itself, alongside the existing Container With Most Water and Boats to Save People instances in `decision-archaeology.md`.

---

## Beat 2 — The Anchor Fork: Trapping Rain Water's Two-Pointer Direction Decision

### Trapping Rain Water ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/)), Two-Pointer Version

Given non-negative heights, compute total water trapped after rain, in `O(1)` extra space.

`two-pointers.md` §2 derives the rule from a live comparison: "say `heights[left] < heights[right]`; then `rightMax >= heights[right] > heights[left]`, so `min(leftMax, rightMax)` is pinned to `leftMax`" — and finalizes the `left` column on that basis. The two running maximums, `leftMax` and `rightMax`, are already sitting right there as variables, tracking exactly the two quantities the water formula needs. It's a small, natural-looking simplification to decide direction from those maximums directly, instead of from the raw heights at the current pointers.

**Attempt — compare `leftMax` and `rightMax` instead of `heights[left]` and `heights[right]`.** Everything else about the loop stays identical: same running maximums, same water formula, same finalize-then-advance shape.

```go
// WRONG: decides which side to advance by comparing the running maximums, not the live heights
func trapWrong(heights []int) int {
	left, right := 0, len(heights)-1
	leftMax, rightMax := 0, 0
	total := 0
	for left < right {
		if leftMax < rightMax {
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

Counterexample (verified, and it's the smallest one that exists — checked exhaustively over every array of length 3–6 with values 0–3): `heights = [1, 0, 1]`. True answer, confirmed both by the direct min(leftMax, rightMax) formula and by brute-force per-index enumeration: `1` (the middle slab has height `0`, walls of height `1` on each side, water `= min(1,1) - 0 = 1`). Trace of the wrong version: `left=0, right=2, leftMax=0, rightMax=0`. `leftMax < rightMax` is `0 < 0`, false → process right: `heights[2]=1 >= rightMax(0)` → `rightMax=1`, no water; `right=1`. Now `left=0, right=1`: `leftMax(0) < rightMax(1)` is true → process **left**: `heights[0]=1 >= leftMax(0)` → `leftMax=1`, no water; `left=1`. Now `left=1=right`, loop ends. Reported total: `0`. The middle index (`1`, height `0`) was never finalized on either branch — the loop closed by advancing `left` to meet `right`, not by processing the cell `right` was still resting on.

**Why it fails:** the correctness argument in `two-pointers.md` needs the *live* value at the pointer that's about to move, not a summary of what's been seen so far. `heights[right] > heights[left]` is a fact about the two actual walls bounding the still-open window right now; `rightMax > leftMax` is a fact about the tallest wall seen *so far* on each side, which can disagree with the live comparison exactly when a new tallest wall hasn't been seen yet on the side that currently holds the higher one. In this example, at the second step `rightMax=1` correctly reflects that column 2 was a height-1 wall, but `leftMax=0` doesn't yet reflect that column 0 (still unprocessed, still equal to `left`) is *also* height 1 — the running maximum lags the pointer it's supposed to be standing in for, and deciding direction from the lagging value points the algorithm at the side that didn't need finalizing yet, right as the window is one step from closing. (For what it's worth, comparing the maximums does work if the loop condition is changed to `left <= right` instead of `left < right` — the extra final iteration recovers the skipped middle cell. That's not a coincidence worth relying on: it trades one derived rule, "compare the live heights," for two rules that have to be co-derived together, "compare the maximums *and* extend the loop by one," and getting only one of the two half-updated is exactly this beat's failure.)

**What survives:** `two-pointers.md`'s original — compare `heights[left]` and `heights[right]`, the live values, not `leftMax` and `rightMax`, the running summaries.

**Patterns surfaced:** new — **P20**, a direction decision anchored on an aggregate that lags the live value it's meant to approximate. Written up in `pitfall-patterns.md`.

---

## Beat 3 — 3Sum: Two Forks From The Same Inner Kernel

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets that sum to `0`. `two-pointers.md` §3 builds this as an outer loop fixing one element plus the `twoSumSorted` kernel from §1, with two additions layered on: duplicate skipping after a match, and an early `break` once the fixed element is provably too large. Each addition is a separate decision, and each has its own failure mode.

**Fork A — forget the duplicate-skip, advance both pointers by exactly one after a match.** The converging kernel from Beat 1 only ever needs to advance one or both pointers by one step; carrying that habit into 3Sum without adding the two `while` skip loops looks like the same kernel, just reused:

```go
// WRONG: matches and advances by one, without skipping duplicate values on either side
func threeSumNoDupSkip(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if i > 0 && nums[i] == nums[i-1] {
			continue
		}
		left, right := i+1, len(nums)-1
		for left < right {
			sum := nums[i] + nums[left] + nums[right]
			switch {
			case sum == 0:
				out = append(out, []int{nums[i], nums[left], nums[right]})
				left++
				right-- // WRONG: no duplicate skip before these
			case sum < 0:
				left++
			case sum > 0:
				right--
			}
		}
	}
	return out
}
```

Counterexample (verified): `nums = [-2, 0, 0, 2, 2]`. Sorted, `i=0` (`nums[0]=-2`): `left=1(0), right=4(2)`: `sum = -2+0+2 = 0` → record `(-2,0,2)`, advance to `left=2(0), right=3(2)`: `sum = -2+0+2 = 0` again → record `(-2,0,2)` a second time, advance to `left=3, right=2`, loop ends (`left < right` false). Reported: `[(-2,0,2), (-2,0,2)]`, the same triplet twice. The correct output, confirmed by enumerating every 3-combination of the multiset, has exactly one unique triplet, `(-2,0,2)`.

**Why it fails:** the loop found the correct triplet, but a duplicate value on either side of it (`0` appearing twice at indexes `1,2`; `2` appearing twice at indexes `3,4`) reproduces the identical sum from an adjacent, indistinguishable position. Advancing by exactly one step lands on that duplicate, not past it, so the exact same comparison fires again next iteration. The fix isn't "skip duplicates in general" — it's specifically that a *recorded match* must retire every remaining copy of the value that produced it before continuing, since none of those copies can ever produce a triplet distinguishable from the one just recorded.

```go
case sum == 0:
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

Re-running `[-2,0,0,2,2]` with the skip loops added: after the first match, `left` skips from `1` to `2` (both are `0`) before the final `left++`, landing `left` at `3`; symmetrically `right` skips from `4` to `3` (both are `2`) before the final `right--`, landing at `2`. New state: `left=3+1=4`... — tracing precisely: after recording, the left-skip `while` checks `nums[left]==nums[left+1]` i.e. `nums[1]==nums[2]` (`0==0`, true) → `left=2`; check again `nums[2]==nums[3]` (`0==2`, false) → stop. Right-skip: `nums[right]==nums[right-1]` i.e. `nums[4]==nums[3]` (`2==2`, true) → `right=3`; check again `nums[3]==nums[2]` (`2==0`, false) → stop. Then `left++` → `3`, `right--` → `2`. Loop condition `left < right` (`3 < 2`) is now false — loop ends having recorded the triplet exactly once.

**Fork B — fix the duplicate skip, but write the early-exit as `nums[i] >= 0` instead of `nums[i] > 0`.** Once the duplicate-skip is in place, the early termination reads naturally as "once the fixed element can't possibly help, stop" — and `>= 0` looks like the tighter, more aggressive version of that same idea, cutting one more iteration than `> 0` would.

```go
for i := 0; i < len(nums)-2; i++ {
	if nums[i] >= 0 { // WRONG: should be > 0
		break
	}
	...
```

Counterexample (verified): `nums = [0, 0, 0]`. Sorted, `i=0`: `nums[0] = 0`, and `0 >= 0` is true → the loop breaks immediately, before ever trying `i=0`'s own inner pointers. Reported: `[]`, no triplets. The correct answer is `[(0,0,0)]` — the only 3-combination of the array, and it does sum to `0`.

**Why it fails:** `nums[i] > 0` is the actual boundary the proof needs — once the fixed element is *strictly positive*, both `nums[left]` and `nums[right]` are `>= nums[i] > 0` (the array is sorted and `i` is the smallest of the three), so the inner sum can never reach `0`. A fixed element that is exactly `0`, though, can still be completed by two more zeros (or by a negative-positive pair) — it hasn't been ruled out at all. `>= 0` treats "the smallest remaining value is now non-negative" as equivalent to "no valid triplet can start here," which conflates two different boundaries the same way `pitfall-patterns.md` P5 already catalogs: a comparison operator copied by feel (the "tighter-looking" one) instead of re-derived from what the sorted order actually guarantees at that exact value.

**What survives:** `nums[i] > 0` for the break, `nums[i] == nums[i-1]` for the outer duplicate skip (unaffected by either fork), and both inner duplicate-skip `while` loops after a match.

**Patterns surfaced:** Fork A is new — **P21**, a recorded match retiring only the pointer that found it, not every duplicate that would trivially reproduce it. Fork B is a new instance of P5 (boundary convention copied from feel instead of re-derived) — added to its catalog entry.

---

## Beat 4 — The Classification Fork: Why `mid` Doesn't Advance On Case 2

### Sort Colors ([LeetCode 75](https://leetcode.com/problems/sort-colors/)), Dutch National Flag

Sort an array of `0`s, `1`s, and `2`s in place in one pass. `two-pointers.md` §5 states the asymmetry directly in prose — "the swap on case 0 brings in a value from the 1-region, so it's safe to advance `mid`; the swap on case 2 brings in a value from the *unknown* region, so `mid` has to stay and re-examine it" — and calls this "the most common interview slip in this problem." This dissection is that slip, played out and verified rather than just asserted.

**Attempt — advance `mid` on every case, including case 2, for a uniform-looking loop body.** All three cases end with some pointer moving; making `mid++` fire unconditionally (in addition to whatever `low`/`high` do) reads as tidier and more symmetric than special-casing one branch:

```go
// WRONG: advances mid even on case 2, without re-examining the swapped-in value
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
			mid++ // WRONG
		}
	}
}
```

Counterexample (verified — and minimal, checked exhaustively over every array of length 3–6 over `{0,1,2}`): `nums = [1, 2, 0]`. Trace: `low=0, mid=0, high=2`. `nums[0]=1` → case 1: `mid++` → `mid=1`. `nums[1]=2` → case 2: swap `nums[1]` and `nums[2]`: array becomes `[1, 0, 2]`; `high--` → `1`; and (wrongly) `mid++` → `2`. Loop condition `mid <= high` is `2 <= 1`, false — loop ends. Final array: `[1, 0, 2]`. Correct sorted output: `[0, 1, 2]`.

**Why it fails:** the value swapped into `nums[mid]` from case 2 came from `nums[high]`, a position in the *unknown* region — the algorithm has never looked at it before. It could be a `0`, a `1`, or another `2`. In the counterexample, the value pulled in from `nums[2]` was `0`, which needed to go all the way to the `low` region — but `mid` stepped past it before it was ever classified, permanently trapping it at index `1` (past `low`'s reach at that point) instead of routing it left. Case 0's swap, by contrast, pulls a value from `nums[low]`, and everything from `[low, mid)` is already a proven-clean run of `1`s (that's the loop invariant) — so the value arriving at `mid` is known in advance to be a `1`, and it's genuinely safe to move past it.

**What survives:** the original — `mid++` only on case 0 and case 1; case 2 moves `high--` alone and leaves `mid` to re-examine whatever just arrived.

**Patterns surfaced:** new — **P22**, a pointer must not advance past a value just swapped in from the unexamined region until that value has actually been classified.

---

## Beat 5 — The Direction-Of-Fill Fork: Why Merge Sorted Array Writes From The Back

### Merge Sorted Array ([LeetCode 88](https://leetcode.com/problems/merge-sorted-array/))

`nums1` has size `m+n` with the first `m` entries valid and the rest zero-padded; merge `nums2` (size `n`) into `nums1` in place, in sorted order. `two-pointers.md` §6 states the reason for writing from the back in one line: "the tail of `nums1` has reserved zero-padding... writing largest-first into the back means `w` never points at an active value." §4's read/write section states the general invariant this protects: `write <= read` always, so writes never clobber unread input. Front-to-back merging is the natural first instinct — it's how every other same-direction, two-source merge in the section reads — and it's worth actually watching it fail rather than taking "always merge from the back" as received wisdom.

**Attempt — merge left-to-right, writing into `nums1` starting at index 0.** Compare the current fronts of the two logical sequences (`nums1`'s valid prefix, `nums2`) and write the smaller one to the next output slot, walking forward — the same skeleton as `Merge Two Sorted Lists`, just aimed at an array instead of allocating a new one:

```go
// WRONG: merges front-to-back directly into nums1, overwriting entries it hasn't read yet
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

Counterexample (verified): `nums1 = [1,2,3,0,0,0]`, `m=3`, `nums2 = [2,5,6]`, `n=3`. True merged result: `[1,2,2,3,5,6]`. Trace: `i=0,j=0,w=0`: `nums1[0]=1 <= nums2[0]=2` → `nums1[0]=1` (no-op write), `i=1,w=1`. `nums1[1]=2 <= nums2[0]=2` → `nums1[1]=2` (no-op), `i=2,w=2`. `nums1[2]=3 <= nums2[0]=2`? No → `nums1[2]=nums2[0]=2` — **this overwrites index 2, which still held the unread value `3`**, `j=1,w=3`. Next: `nums1[i=2]` is read again for the following comparison, but index `2` no longer holds `3` — it holds the `2` just written there. Comparing `nums1[2](=2, corrupted) <= nums2[1]=5` → `nums1[3]=2` (the corrupted value, not the real `3`), `i=3,w=4`. `i=3=m`, first loop ends; drain `nums2`: `nums1[4]=5, nums1[5]=6`. Final: `[1,2,2,2,5,6]` — the value `3` never appears anywhere in the output; it was silently overwritten one step before it would have been read, and a copy of `2` took its place instead.

**Why it fails:** `write` (`w`) and the `nums1`-side read cursor (`i`) start at the same index and can coincide or cross, because `nums1` is being used as both an input and the output buffer simultaneously. §4's invariant — `write <= read`, so a write never lands on a cell that still holds unread input — holds automatically for a single source being compacted in place (`removeDuplicates`, `moveZeroes`), because `write` only ever advances when something is dropped, keeping it strictly behind. It does *not* hold automatically here, because `w` advances on *every* iteration (something is written every time, from either source) while `i` only advances when `nums1` supplies the smaller value — so `w` can catch up to and pass `i` whenever several consecutive values come from `nums2`. Filling from the back sidesteps this: `w` starts at `m+n-1`, strictly past every valid `nums1` index, and only ever decreases alongside `i`, so it can never land on an `i`-or-earlier cell before that cell has been read.

**What survives:** `two-pointers.md`'s original — `i, j, w := m-1, n-1, m+n-1`, filling from the back.

**Patterns surfaced:** new — **P23**, a shared read/write buffer needs the write cursor proven never to overtake a read cursor it still needs; whichever traversal direction gives that proof for free is the safe one, and it is not always "forward."

---

## Beat 6 — Fast/Slow Pointers: Two Forks In Floyd's Algorithm

### Linked List Cycle ([LeetCode 141](https://leetcode.com/problems/linked-list-cycle/)) And Cycle Start ([LeetCode 142](https://leetcode.com/problems/linked-list-cycle-ii/))

`two-pointers.md` §7 introduces a genuinely different mechanism from every earlier section: instead of a comparison eliminating a region, a *speed difference* forces a collision. Two forks are worth dissecting separately — one about the loop guard, one about what the collision point actually proves.

### Fork A — Guarding Only `fast != nil`, Not `fast.next != nil`

`fast` advances two links per iteration (`fast = fast.next.next`), so reading `.next` twice needs both the first and second hop checked before they're taken. It's tempting to check only the pointer the loop condition is named after (`fast`) and assume `fast.next` is covered implicitly, the same way a single-hop walk (`fast = fast.next`) only ever needs one guard.

```go
// WRONG: only guards fast, not fast.next, before taking two hops
func hasCycleWrong(head *Node) bool {
	slow, fast := head, head
	for fast != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			return true
		}
	}
	return false
}
```

Counterexample (verified, both directions checked): a 2-node non-cyclic list, `1 -> 2 -> nil`. `slow=fast=node(1)`. Guard: `fast != nil` — true (`fast` is `node(1)`). `slow = node(2)`. `fast = fast.next.next = node(1).next.next = node(2).next = nil`. This particular hop is safe (`node(1).next` is `node(2)`, a real node, so `.next` on it is a legal read that happens to return `nil`) — the loop condition re-checks next, `fast != nil` is now false, and the function correctly returns `false`. Now a 3-node non-cyclic list, `1 -> 2 -> 3 -> nil`: `slow=fast=node(1)`. Guard true. `slow=node(2)`, `fast=node(1).next.next=node(2).next=node(3)`. `slow != fast`, loop continues. Guard `fast != nil` — true (`fast` is `node(3)`). `slow=node(3)`. `fast = fast.next.next = node(3).next.next` — `node(3).next` is `nil`, and taking `.next` on `nil` is the crash: **panics, does not return a value at all.**

**Why it fails, and why it's parity-dependent in a way that makes it easy to miss in quick manual testing:** the guard only protects the *first* hop (`fast != nil` before touching `fast.next`); the second hop (`.next` on the result of the first) is unguarded. Whether that unguarded hop lands on a real node or crashes depends on whether `fast.next` happens to be `nil` or not at the moment the second hop is taken — which depends on the list's length parity relative to where `fast` currently is. A short, even-length test list can pass by accident (as the 2-node case just did) while an odd-length one panics, which is exactly the shape of bug that survives a single spot-check and ships. The correct guard, `for fast != nil && fast.next != nil`, protects both hops unconditionally, regardless of parity.

**What survives:** the two-part guard from `two-pointers.md` — `fast != nil && fast.next != nil` — checked before *every* double-hop, not just the visually louder half of it.

### Fork B — Returning The Collision Point Instead Of Resetting

Once `slow == fast` fires inside the cycle, it's tempting to treat that shared node as the answer to "where does the cycle start" — the two pointers met *somewhere*, and that somewhere feels like it should be the entry, especially since it's the only cycle-interior node the algorithm has bothered to name.

```go
// WRONG: returns the collision node directly as the cycle start
func detectCycleWrong(head *Node) *Node {
	slow, fast := head, head
	for fast != nil && fast.next != nil {
		slow = slow.next
		fast = fast.next.next
		if slow == fast {
			return slow // WRONG: this is the collision point, not necessarily the entry
		}
	}
	return nil
}
```

Counterexample (verified by direct construction and simulation): a list with two nodes before the cycle (`head -> 10 -> 20 -> A -> B -> C -> A -> ...`, a 3-node cycle re-entering at `A`). Running the real two-phase algorithm on this exact list: the collision point (where `slow` and `fast` first meet) lands on node `B`, not node `A`. Node `A` is the true cycle entry — confirmed by construction, since `A` is the node the tail (`head -> 10 -> 20`) links into. `detectCycleWrong` would report `B`.

**Why it fails:** "the pointers met" only proves that both are somewhere inside the cycle at the same node — it says nothing about *which* node, and in general it isn't the entry. The actual proof (spelled out in `two-pointers.md` §7's algebra: with `L` the distance from head to entry, `C` the cycle length, and `k` the distance from entry to collision, the collision satisfies `L = nC - k` for some integer `n`) shows that resetting one pointer to `head` and advancing *both* remaining pointers one step at a time makes them meet again exactly `L` steps later, at the entry — a second, different meeting point that the first collision alone doesn't hand you. Treating "they met" and "we found the entry" as the same fact skips the part of the proof that actually locates it.

**What survives:** the reset-and-walk step from `two-pointers.md` — after the first collision, restart `slow` at `head`, advance both pointers one step at a time, and return the node where they meet the second time.

**Patterns surfaced:** Fork A is deliberately *not* promoted to `pitfall-patterns.md` — it's a real, verified mechanism (guard every hop of a multi-step pointer walk, not just the pointer's value at the top of the loop), but it's a single, linked-list-specific instance, and the catalog's own rule reserves promotion for shapes general enough to expect a second sighting (the P2/P4 exception) rather than a one-off; it's recorded here, in this dissection, instead. Fork B is new — **P24**, a proof's meeting/equality condition establishes only that two things coincide, not that the coincidence is the specific answer being searched for; the transformation from "they met" to "this is the answer" has to be carried out, not assumed.

---

## 7. Interview Script: The Fork Checklist

State these out loud before writing two-pointer code, for this problem or any that resembles it:

```text
1. Converging pointers: when a comparison says "too small" or "too big," which pointer's move
   actually fixes that, not which pointer's name happens to sit near the comparison in the code?
   Re-derive it; don't pattern-match the operator to a pointer letter.
2. If a direction decision could be made either from the live values at the pointers or from a
   running aggregate derived from them (a running max, a running sum), the live values are the
   ones the proof was built on. A derived aggregate can lag behind what the pointer is currently
   looking at — check whether it does before substituting it in.
3. In kSum-style problems, a recorded match needs its own cleanup: does anything at the matched
   value need to be skipped before advancing, so the next iteration doesn't reproduce the same
   answer from an adjacent duplicate? And is the early-exit boundary the one this problem's own
   sorted order actually guarantees, not the one that looks tightest?
4. In three-way (or n-way) partitioning, a swap that pulls a value in from a region you haven't
   classified yet means the receiving pointer must stay and re-examine it. Only a swap that pulls
   from an already-proven region licenses advancing past it immediately.
5. When two pointers write into a shared buffer that one of them also reads from, name which
   traversal direction keeps the write cursor from ever overtaking a read cursor that still has
   unread data. It is not automatically "forward," and it is not automatically "whichever side has
   spare capacity" either — trace where the spare capacity actually sits.
6. For a pointer that advances more than one step per iteration (fast/slow), every intermediate
   hop needs its own guard before it's taken, not just a check on the pointer's value at the top of
   the loop. And when two pointers are defined to collide under some condition, restate precisely
   what the collision proves — it is rarely the final answer by itself, and the steps from
   "they met" to "here is the answer" are usually a second phase, not a bonus fact you get for free.
```

Line 1 maps to Beat 1; line 2 to Beat 2; line 3 to Beat 3; line 4 to Beat 4; line 5 to Beat 5; line 6 to Beat 6's two forks. Lines 2, 4, and 5 name failure shapes general enough that they've been promoted to `pitfall-patterns.md` as P20, P22, and P23; line 3 splits across a new promotion (P21) and a confirmed second instance of an existing one (P5); line 6's second fork is P24, and its first fork is called out in Beat 6 as deliberately *not* promoted, on the same "general enough to expect a repeat" test the catalog applies everywhere else.
