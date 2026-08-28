# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the accepted shape for each two-pointer sub-pattern — converging pointers, kSum, read/write, three-way partition, cross-sequence merge, fast/slow. This note plays the candidate arriving there: the first instinct, why it reads as a reasonable move, the verified input that breaks it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced against actual (buggy) code — Python standing in for the tutorial's Go, used only because it's fast to script and check against an independent reference, with the resulting traces re-derivable by hand against the Go recurrence in `two-pointers.md`. Two of the five (3Sum, Floyd's cycle-start) needed an exhaustive search over small inputs, not just one hand-picked array, before a genuine counterexample turned up — that search is called out explicitly where it happened.

## 0. How Each Dissection Works

For every problem:

1. State it the way the tutorial does, and name which two-pointer sub-pattern from `two-pointers.md` it belongs to.
2. Play the candidate — write the version that looks like the most natural reading of the pattern, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong output, and the correct output confirmed independently.
4. Repeat with the next instinct until the accepted code is the only thing left standing.
5. Once the idea is right, stress-test the *implementation* — boundaries, ties, domain assumptions.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

---

## Beat 1 — The Comparison Has To Reference The Target: Two Sum II

`nums` is sorted; find the 1-indexed pair that sums to `target`. Converging pointers (§1).

**Attempt 1 — reuse Container With Most Water's rule: whichever pointer holds the smaller value moves.** By the time a candidate reaches Two Sum II they've often already internalized "converging pointers, one side moves" from a height-bounded problem — and the most memorable version of *which* side moves is "the smaller one is the bottleneck, advance it." Applied here, that reads as: compare `nums[left]` to `nums[right]`, move whichever is smaller.

```go
// WRONG: compares the two pointers to each other, never to target
func twoSumWrongMoveSmaller(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		if sum == target {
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

Counterexample (verified): `nums = [1,2,3,4,9]`, `target = 7` — the pair `(3,4)` (0-indexed) sums to `7`. The correct algorithm finds it: `1+9=10>7 → right--`; `1+4=5<7 → left++`; `2+4=6<7 → left++`; `3+4=7` — match, returns `(3,4)` 1-indexed. The wrong rule never even looks at `target` except for the equality check: at every step `nums[left] < nums[right]` is true (since `9` at `right` dominates every value except itself), so `left` walks forward on its own every single time — `left` reaches `right-1` with `right` still pinned at index `4` (value `9`), the pair `(3,4)` is never tested against the actual sum, and the loop exits reporting `(-1,-1)`. **Why it fails:** the correctness of "move the shorter wall" in Container With Most Water comes from the wall *itself* being the thing that bounds the area — there's no external target to compare against, only the pointers to each other. Two Sum II has an external target; the comparison that's actually licensed to move a pointer is `sum` vs. `target`, not `nums[left]` vs. `nums[right]`. Importing the wrong problem's comparison produces code that still type-checks, still terminates, and is simply blind to whether it's converging toward the answer at all.

**What survives — compare `sum` to `target`, the tutorial's own code:**

```go
func twoSumSorted(nums []int, target int) [2]int {
	left, right := 0, len(nums)-1
	for left < right {
		sum := nums[left] + nums[right]
		switch {
		case sum == target:
			return [2]int{left + 1, right + 1}
		case sum < target:
			left++
		case sum > target:
			right--
		}
	}
	return [2]int{-1, -1}
}
```

**Remaining implementation details:**

- **Sortedness is load-bearing, not incidental.** The elimination argument ("if `sum < target`, every pair `(left, k)` for `k <= right` is also `< target`") only holds because `nums[right]` is the largest remaining candidate — true only because the array is sorted. Feed the same code an unsorted array and both the elimination argument and the answer are gone, silently; nothing about the code signals that the precondition broke.
- **Domain — no assumption on sign.** The proof only ever compares `sum` to `target` and never uses the sign or magnitude of an individual `nums[i]` directly, so negative or mixed-sign sorted arrays need no change (worth stating explicitly rather than assumed, per the sign-agnostic-proof habit in `decision-archaeology.md`).
- **Duplicate values are safe.** Two pointers landing on equal values don't need special handling here — since the problem asks for one pair, not all pairs, there's no over-counting risk. (Contrast with 3Sum below, where returning *every* triplet turns duplicate values into a real hazard.)

**Patterns surfaced:** P8 (mechanical pattern-matching without re-deriving which comparison licenses the move — here, borrowing Container With Most Water's *self-referential* comparison into a problem whose comparison has to reference an external target instead).

---

## Beat 2 — A Match Isn't Fully Handled Until Every Copy Of It Is: 3Sum

Return every unique triplet summing to zero. Fix one, converge the other two (§3).

**Attempt 1 — sort, but skip the duplicate handling entirely, running plain `twoSumSorted` as the inner loop.** 3Sum is explicitly framed in the tutorial as `twoSumSorted` with an outer loop bolted on, so the most literal reading of that framing is to reuse the inner kernel completely unchanged.

Counterexample (verified): `nums = [1,1,1,2,-1,-1,-2,0,0]` — running the raw two-pointer kernel with no duplicate skip anywhere reports the triplet `[-1,-1,2]` (and others) multiple times, once per pair of equal-valued indices that happens to land on the same sum. A candidate usually catches this one fast, because the problem statement says "unique triplets" in plain text — it's the *next* attempt that's the real trap.

**Attempt 2 — add the outer duplicate skip (`nums[i] == nums[i-1]`), but leave the inner loop's post-match step as a plain `left++; right--`.** This looks like it should be enough: the outer skip stops the same *fixed element* from being reprocessed, and it's easy to assume that's the only place duplicates can leak from.

```go
// WRONG: outer duplicate-skip present, inner duplicate-skip missing
func threeSumNoInnerSkip(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if nums[i] > 0 {
			break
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
				left++  // BUG: doesn't consume the rest of the equal-value run first
				right--
			}
		}
	}
	return out
}
```

Counterexample (verified, found by exhaustively diffing against the correct output on small arrays until a genuine mismatch turned up): `nums = [-2,0,0,2,2]`. Correct output: `[(-2,0,2)]`, one triplet — checking every subset by hand confirms it's the only one. The no-inner-skip version returns `[(-2,0,2), (-2,0,2)]` — the same triplet twice, even though the *outer* loop only ever visits `i=0` for this run of values. Trace at `i=0` (`nums[0]=-2`): `left=1,right=4`: `-2+0+2=0` — match, record, `left++,right--` → `left=2,right=3`. Both `nums[1]` and `nums[2]` are `0`; both `nums[4]` and `nums[3]` are `2` — stepping by exactly one lands `left` and `right` on the *other* copies of the same values, and `-2+0+2=0` matches again. **Why it fails:** the outer skip and the inner skip guard two independent places duplicates can leak from — a fixed element being reprocessed, and a run of equal values sitting adjacent to a resolved match inside one inner pass. Fixing the first does nothing for the second; they are separate bugs that happen to share a symptom.

**What survives — skip the whole equal-value run on both sides after recording a match, the tutorial's own code:**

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

**Remaining implementation details:**

- **`nums[i] > 0: break`, not `continue`.** Once the fixed element is positive, `nums[left]` and `nums[right]` — both `>= nums[i]` after sorting — can only push the sum higher, so no further `i` can succeed either; `break` is a correctness-preserving early exit, not just a speed-up.
- **All-equal input is a clean stress case.** `nums = [0,0,0,0]`: the outer skip lets only `i=0` run; the inner run-skip consumes the remaining three zeros in one shot on the first (only) match, producing exactly one triplet `[0,0,0]` — the dedup logic degenerating gracefully to the fully-degenerate input, not a special case bolted on separately.
- **Domain — no sign assumption beyond what `nums[i] > 0: break` already uses.** The pointer-elimination argument (same as Two Sum II's) only compares `sum` to `0`; nothing about it requires distinct values, only that the array is sorted.

**Patterns surfaced:** P19 (a repair loop bounded by an invariant needs a `while`, not an `if` — here the "invariant" is uniqueness of reported triplets, and a single unconditional `left++`/`right--` only ever consumes *one* duplicate copy, exactly like Minimum Size Subarray Sum's single shrink step only ever removing one contributor to an oversized sum; both need a loop that keeps consuming until the condition that created the duplicate/violation is actually gone, not one step that assumes it always was).

---

## Beat 3 — Direction Is The Proof, Not A Style Choice: Merge Sorted Array

`nums1` has size `m+n`, valid data in its first `m` slots; merge `nums2` (size `n`) into it in place, sorted. Two pointers, two sequences, one shared destination (§6).

**Attempt 1 — merge front-to-back, the way you'd merge into a *fresh* output array.** Every other merge a candidate has seen — merge sort's combine step, `k`-way merge — reads left to right and writes left to right. Nothing about "merge into `nums1`" visibly warns that `nums1` is also the buffer being written into, so translating the familiar front-to-back merge loop verbatim, just retargeting the destination to `nums1` itself, reads as a direct, low-risk adaptation.

```go
// WRONG: reads and writes the same buffer, front to back
func mergeFrontToBack(nums1 []int, m int, nums2 []int, n int) {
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

Counterexample (verified): `nums1 = [1,2,3,0,0,0]`, `m=3`, `nums2 = [2,5,6]`. Correct answer: `[1,2,2,3,5,6]`. Tracing the front-to-back version: `w` tracks `i+j`, so the instant `j` becomes positive (a `nums2` element gets taken), `w` runs *ahead* of `i` — and the very next write lands on an index of `nums1` that hasn't been read yet. Concretely: after two no-op writes (`w=0,1` copying `nums1[0],nums1[1]` onto themselves), the third comparison is `nums1[2]=3` vs `nums2[0]=2` — `3 <= 2` is false, so `nums1[2]` gets overwritten with `2` *before the original `3` has been merged anywhere*. The `3` is gone. The loop then reads `nums1[2]` again for the next comparison — but it now holds the `2` that just clobbered it, not the `3` that should still be waiting there — and copies that corrupted value forward too. Final result: `[1,2,2,2,5,6]` — the `3` has vanished entirely and a phantom extra `2` has taken its place, while `5` and `6` still arrive correctly only because they came from the drain loop, which never touches `nums1` at all. **Why it fails:** the array is simultaneously the source for one input and the destination for both — a front-to-back write pointer inevitably overtakes the front-to-back read pointer on the *same* array the moment even one element from `nums2` has been placed, because every placed `nums2` element shifts `w` one slot further ahead of `i` without `i` having caught up.

**What survives — merge back-to-front, the tutorial's own code:** fill from the highest index down, so the write pointer `w` starts at the very last slot (guaranteed empty padding) and only ever writes to positions at or behind wherever `i` and `j` still have unread data — it can never overtake either read pointer, because it starts behind both and every step retreats exactly one slot for exactly one item consumed from either source.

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

- **No drain loop is needed for `i`.** If `j` exhausts first, every remaining `nums1[0..i]` is already exactly where it needs to be — it was never touched, because the back-to-front pass only ever writes to slots at or beyond the current write frontier, and those slots start out at or past `m`.
- **`n == 0` needs no special case.** The first loop's condition `j >= 0` is immediately false, and the drain loop's condition `j >= 0` is also immediately false — `nums1` is returned untouched, which is exactly the correct merge of "add nothing."
- **`m == 0` needs no special case either.** The first loop's `i >= 0` is immediately false, so the code falls straight into the drain loop and copies all of `nums2` in from the back — correct, since an empty `nums1` prefix means the answer is just `nums2` in order.

**Patterns surfaced:** P22 *(new, see below)* — merging two sources into a buffer that is also one of the sources requires the write pointer to be structurally incapable of overtaking a not-yet-read index; front-to-back guarantees the opposite the moment any element from the *other* source has been placed.

---

## Beat 4 — The Third Pointer Has Two Different Jobs, Not One: Sort Colors

Sort an array of `0`s, `1`s, `2`s in place, one pass, no extra array. Dutch national flag, three pointers (§5).

**Attempt 1 — two-pass counting sort: count the zeros, ones, twos, then overwrite the array in that order.** Correct, worth naming as the baseline, and arguably the *first* thing most candidates think of — it's a direct, obvious reading of "sort three known values." It's `O(n)` time and `O(1)` extra space (just three counters), which already satisfies most of the problem's constraints; the only thing it doesn't satisfy is "one pass," since counting is a full pass and overwriting is a second one.

**Attempt 2 — one pass, three pointers, but treat the two swap cases symmetrically: advance `mid` after *either* swap.** Once the one-pass three-pointer shape is accepted, `case 0` and `case 2` both perform a swap-and-move — and if a candidate is pattern-matching "a swap happened, so mid should step forward" rather than re-deriving what each swap actually proves, advancing `mid` after both looks like the natural, consistent way to write the two branches.

```go
// WRONG: advances mid on case 2 as well as case 0
func sortColorsWrongSymmetric(nums []int) {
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

Counterexample (verified): `nums = [1,2,0]`. Correct output: `[0,1,2]`. Tracing the symmetric version: `mid=0`, `nums[0]=1` → case 1, `mid++` → `mid=1`. `mid=1`, `nums[1]=2` → case 2: swap with `high=2` (`nums[2]=0`), giving `nums=[1,0,2]`; `high--` → `high=1`; then the bug fires, `mid++` → `mid=2`. Now `mid(2) > high(1)`, loop ends. Final: `[1,0,2]` — not sorted; the `0` that the swap just brought in from the unknown region never gets classified, because `mid` stepped past it instead of re-examining it. The correct version, by contrast, leaves `mid` at `1` after that same swap, re-reads `nums[1]=0` (the value just swapped in), classifies it as case 0, swaps it down to `low`, and finishes at `[0,1,2]`. **Why the two cases aren't symmetric:** when `case 0` swaps, the value it brings in comes from `nums[low]` — and everything between `low` and `mid` is already known, by the loop's own invariant, to be all `1`s (that's the segment `mid` has already walked past without finding a `0` or `2`), so the swapped-in value is *provably* a `1` and `mid` is safe to move past it. When `case 2` swaps, the value it brings in comes from `nums[high]` — the *unclassified* region, the one `mid` hasn't reached yet — so there is no guarantee at all about what just arrived at `mid`; it could be another `2` that would need a second swap. Both branches "just did a swap," but only one of them swapped in a value whose identity was already proven.

**What survives — advance `mid` on case 0, hold `mid` on case 2, the tutorial's own code:**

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

- **Loop bound is `mid <= high`, not `mid < high`.** The unknown region is `[mid, high]` inclusive on both ends; stopping one slot early (`mid < high`) leaves `nums[high]` unexamined whenever it's the very last unresolved cell, and a single-element array (`[2]`) would exit immediately without ever classifying that lone element.
- **Already-sorted input is not a special case.** `[0,1,2]`: `mid=0` case 0, swap-with-self (`low==mid`), `low,mid` both advance to `1`; `mid=1` case 1, advance to `2`; `mid=2` case 2, swap-with-self (`mid==high`), `high` retreats to `1`, loop ends (`mid=2 > high=1`) — correct, with no code path treating "nothing to move" differently from "something to move."
- **All-one-value input degenerates cleanly.** `[1,1,1]`: every step is case 1, `mid` walks straight to `high+1`, `low` and `high` never move — correct, and no separate handling was needed for a color that never appears (`0` and `2` counts staying at zero is exactly what "never entering those branches" already produces).

**Patterns surfaced:** P8 (mechanical pattern-matching — "a swap happened, so treat it the same way" — without re-deriving that the two swaps draw from regions with different classification guarantees; the same shape as Two Sum II importing a rule from the wrong problem, now inside a single function's two branches instead of across two problems).

---

## Beat 5 — The Constant In The Proof Is Not A Knob: Floyd's Cycle Detection

Detect a cycle in a linked list, and — the staff follow-up — find where it begins, in `O(1)` space. Fast/slow pointers (§7).

**Attempt 1 — a hash set of visited nodes.** Correct, and worth stating as the baseline before optimizing: walk the list, record every node pointer visited, and report a cycle the instant a node is seen twice; the cycle start is exactly the first node that repeats. `O(n)` time, `O(n)` space — the space is the only thing wrong with it, which is precisely why Floyd's exists.

**Attempt 2 — keep the tutorial's two-phase algorithm, but speed `fast` up to 3 steps per iteration on the theory that a bigger gap closes faster.** Phase 1 (detect a meeting point) visibly still works with a faster `fast` — a quick sanity check confirms two pointers moving at different speeds around a finite cycle still collide eventually, for many inputs. So it reads like a free win: same idea, converges sooner, no reason to keep the "slower" constant of `2`.

```go
// WRONG: fast moves 3 steps per iteration; phase 2 is left byte-for-byte identical
func detectCycleFast3(head *Node) *Node {
	slow, fast := head, head
	for fast != nil && fast.next != nil && fast.next.next != nil {
		slow = slow.next
		fast = fast.next.next.next
		if slow == fast {
			break
		}
	}
	if fast == nil || fast.next == nil || fast.next.next == nil {
		return nil
	}
	slow = head
	for slow != fast { // phase 2, unchanged — still assumes fast moved at 2x in phase 1
		slow = slow.next
		fast = fast.next
	}
	return slow
}
```

Counterexample (verified, found by exhaustively simulating every lead-in length `L` and cycle length `C` up to `8` for speeds `3`, `4`, and `5`, rather than by guessing one input — `63` of the `216` combinations tested failed): a list with a one-node lead-in into a two-node cycle, `head(0) → (1) → (2) → back to (1)`, so `1 → 2 → 1 → 2 → …`; the true cycle entry is the node valued `1`. At the correct speed (`fast` at `2x`), phase 1 meets at the node valued `2`, and phase 2 (reset `slow` to head, advance both by one) correctly walks to `1` in one step. At speed `3x`, phase 1 meets immediately at the node valued `1` — coincidentally the entry itself — but phase 2, run completely unmodified on that meeting point, **never terminates**: `slow` and `fast` alternate `(1,2) → (2,1) → (1,2) → …` forever, because once both pointers are anywhere inside a cycle of length `2` and advancing at the same speed, their positional offset is invariant — it never changes — and here that offset is `1`, which can never reach `0` in a cycle of length `2`. **Why the instinct is wrong:** the reset-and-march step in phase 2 isn't a generic "walk until they meet" loop — its correctness is a specific algebraic identity, `L ≡ -k (mod C)`, derived in the tutorial from `fast` having traveled *exactly* `2(L+k)` by the time of the meeting. Changing the phase-1 speed changes that identity; phase 2's code, copied forward unmodified, is now marching toward a meeting point that identity no longer describes — sometimes it still gets lucky (`63` of `216` weren't failures either — plenty of `(L,C)` combinations for speed `3`, `4`, `5` still happened to work), which is exactly what makes this a dangerous bug rather than an obviously broken one: it passes most small hand-picked test cases and hangs only on specific `(L, C)` shapes, discovered here only by searching, not by inspection.

**Why `2x` specifically survives where `3x` doesn't:** once both pointers are inside the cycle, a `2x` fast pointer gains exactly `1` net position on `slow` every iteration. A gap that shrinks by exactly `1` each step cannot skip over `0` — it must land on it. A `3x` fast pointer gains `2` net positions per iteration; closing a gap two at a time *can* skip past `0` and keep circling, exactly when the cycle length shares a common factor with that gain (as it does in the length-`2` cycle above, where a gain of `2` only ever revisits even offsets). The constant `2` isn't a stylistic default — it's the smallest gain that's *guaranteed* not to jump over the meeting residue, for any cycle length.

**What survives — `fast` moves exactly 2 steps per iteration, phase 1 and phase 2 both, the tutorial's own code:**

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

- **The nil-guard order (`fast != nil && fast.next != nil`) is not swappable.** Go's `&&` short-circuits left to right; writing `fast.next != nil && fast != nil` dereferences a possibly-nil `fast` before the check that would have caught it, and panics instead of correctly returning "no cycle" — a loud failure, not a silent one, and it fires on the very first list that legitimately has no cycle and ends in `nil`.
- **A single self-looping node (`head.next == head`) needs no special case.** `slow` and `fast` both start at `head`; after one iteration `slow = head` (its own next) and `fast = head.next.next = head` — they're equal immediately, correctly reporting a cycle whose entry is `head` itself.
- **An empty list (`head == nil`) needs no special case.** The loop condition `fast != nil` is false immediately; the function falls through to `fast == nil → return nil`, correctly reporting no cycle.

**Patterns surfaced:** P3 (half-reversal / carrying a piece of derived state forward across a change without re-deriving what it has to mean afterward — here the "carried state" is phase 2's code, whose correctness is tied to a specific constant from phase 1's derivation, changed without touching the code downstream that depends on it algebraically rather than structurally).

---

## New catalog entries

### P22 — In-place merge into a shared buffer needs a write pointer that can never overtake an unread source index

**The instinct:** adapt a familiar merge loop (read two sources left to right, write the result left to right) into an in-place variant by simply retargeting the destination to one of the sources itself, since "merge" always reads and writes in the same direction in every other version of the problem.
**Why it fails:** the moment the destination is also one of the sources, a front-to-back write pointer runs ahead of the source's own read pointer as soon as even one element from the *other* source has been placed — every element taken from elsewhere pushes the write index one slot further past the read index on the shared array, and the next write clobbers data that hasn't been read yet. The bug is invisible until the interleaving actually requires taking from the other source before the shared array's own prefix is exhausted.
**Seen in:** Merge Sorted Array — merging front-to-back into `nums1` on `nums1=[1,2,3,0,0,0], m=3, nums2=[2,5,6]` silently destroys the `3` (overwritten before it's read) and duplicates a `2` in its place, reporting `[1,2,2,2,5,6]` instead of the correct `[1,2,2,3,5,6]`; merging back-to-front instead — starting the write pointer at the guaranteed-empty tail and only ever retreating — makes it structurally impossible for the write pointer to reach an index before that index's data has already been read.
**The tell:** before writing a merge loop that shares its destination with a source, ask "can the write pointer ever reach an index in the source array before the read pointer for that same array gets there?" If yes, reverse the direction of the whole pass (source and destination both) rather than patching around it.

---

More patterns get added here as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-dynamic-programming-1d.md`, and `decision-archaeology-two-pointers.md` grow to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P23`.
