# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the primitive shapes — converging pointers on sorted data, read/write same-direction rewrites, three-way partition, one-pointer-per-sequence, and fast/slow — and closes with a "Common Pitfalls" list stated in prose. This note is what that list looks like with the prose cashed in: a candidate's first plausible draft for three of those problems, a concrete verified input that breaks it, and the invariant the wrong draft quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, and `decision-archaeology-dynamic-programming-1d.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was run, not eyeballed — either traced by hand against the actual code and cross-checked against a brute-force reference, or found by randomized stress-testing against a reference implementation (Python's `sorted()`, or exhaustive combination enumeration for triplet sums).

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which primitive from `two-pointers.md` it borrows.
2. Play the candidate — write the version that looks like the most literal reuse of a primitive already in hand, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the algorithm is right, stress-test it against an assumption it never states out loud — a precondition borrowed from a sibling problem, or a domain guarantee the code leans on without checking.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Fix One, Converge The Rest: When "Sorted" Is A Precondition, Not A Given

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets that sum to zero.

**Attempt 1 — reuse Two Sum II's converging pointers directly on the input.** `two-pointers.md` §3 already frames 3Sum as "outer loop fixes elements, inner converging pointers do the rest" — and once that inner kernel is recognized as literally `twoSumSorted`, it's tempting to bolt it on as-is: fix `nums[i]`, put `left`/`right` at the remaining ends, and let the `< 0` / `> 0` branches do the eliminating, the same way they did in Two Sum II.

Counterexample (verified against exhaustive combination enumeration): `nums = [-1,0,1,2,-1,-4]`. Skipping the sort and running the converging kernel directly on the input order finds **zero** triplets; the true answer, confirmed by brute force, is two: `(-1,-1,2)` and `(-1,0,1)`. A second case makes the failure more insidious than "finds nothing": `nums = [3,0,-2,-1,1,2]` unsorted finds `(-2,0,2)` and `(-1,0,1)` — two of the true three triplets — silently missing `(-2,-1,3)`. **Why it fails:** Two Sum II's proof that `sum < target` kills an entire row and `sum > target` kills an entire column depends entirely on the array being sorted first — that's what makes "everything to the left of `left`" and "everything to the right of `right`" a monotonic, eliminable region. Run the same comparisons on unsorted data and a single `left++` or `right--` can just as easily step past the only valid pairing for that fixed element, with nothing to flag it. This is the sortedness precondition Boats to Save People and Magnetic Force Between Two Balls (`decision-archaeology.md`, `decision-archaeology-binary-search.md`) already show being borrowed silently — 3Sum is a third instance, one layer removed since the borrowed piece here is itself a whole solved sub-problem rather than a raw pointer template.

**Attempt 2 — sort correctly, converge correctly, but skip the duplicate-skip logic.** Once sortedness is in place, the sum-comparison logic is right; a candidate who stops there has a solution that is *numerically* correct at every step and still produces a wrong output, because the problem asks for unique triplets and nothing about "the sum is right" enforces uniqueness on its own. This has two independent failure points, not one:

- **Missing the fixed-index skip** (`if i > 0 && nums[i] == nums[i-1]: continue`). Counterexample (verified): `nums = [0,0,0,0]`. The true answer is a single triplet, `(0,0,0)`; without the outer skip, `i=0` and `i=1` both fix the value `0` and each independently discovers the same triplet through its own inner pointers, reporting `(0,0,0)` twice. The classic example shows it too: `nums = [-1,0,1,2,-1,-4]` without the outer skip reports `(-1,0,1)` twice, once from each of the two `-1`s.
- **Missing the inner post-match skip** (advancing `left`/`right` past runs of equal values after recording a match, before the unconditional `left++; right--`). Counterexample (verified): `nums = [-2,0,0,2,2]`. The true answer is one triplet, `(-2,0,2)`; without the inner skip, the first match at `left=1,right=4` advances to `left=2,right=3` — landing on the *other* `0` and the *other* `2` — and reports `(-2,0,2)` again.

**Why both fail the same way:** sorting produces adjacent runs of equal values, and the converging-pointer walk has no built-in notion of "I've already reported this numeric combination" — it only knows about *positions*. Two different position-pairs that happen to hold identical values are found as two separate events unless the code explicitly treats a run of duplicates as one candidate, not several.

**What survives:**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	n := len(nums)
	for i := 0; i < n-2; i++ {
		if nums[i] > 0 {
			break // smallest remaining value is already positive, no triplet can reach 0
		}
		if i > 0 && nums[i] == nums[i-1] {
			continue // skip a repeated fixed element, it would rediscover the same triplets
		}
		left, right := i+1, n-1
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

**One-line proof:** for a fixed `nums[i]`, the subarray `nums[i+1:]` is still sorted, so Two Sum II's own elimination argument applies to it verbatim, target `-nums[i]`; the duplicate skips only change how many times an already-found triplet is recorded, never which triplets are found, so they cost nothing against that proof.

**Remaining implementation details:**

- **Half-reversal — sort descending, leave the branches untouched.** Verified: sorting `nums` descending while leaving `nums[i] > 0: break`, `sum < 0: left++`, and `sum > 0: right--` exactly as written produces **zero** triplets on every test case above, including the classic six-element example with two true triplets. The mechanism: descending order puts the largest value first, and the unmodified `break` condition fires on the very first iteration whenever that largest value is positive — the loop never even reaches an `i` that could contribute to a valid triplet. This is `pitfall-patterns.md` P3 in a sharper form than usual: the failure isn't a wrong answer on some inputs, it's near-total silence on almost all of them, because the guard that should scope the *ascending* walk instead kills the *descending* one outright.
- **Sign is not free here — the counter-case to the usual "only relative order matters" lesson.** Non-overlapping Intervals and Container With Most Water (P6) stay correct with negative coordinates because their proofs only ever compare two array values to each other. 3Sum's branches compare a sum to the literal target `0`, so whether the array actually contains a mix of negative and non-negative values is not incidental: an all-non-negative array like `[1,2,3]` correctly returns nothing (verified), because no combination of non-negative numbers can offset to zero unless every chosen value is itself `0`. Worth stating explicitly, since it's easy to over-generalize "greedy/two-pointer proofs don't care about sign" into "this problem doesn't either."
- **Degenerate input.** `n < 3`: the loop bound `i < n-2` never executes, correctly returning nothing. No special case needed, the same way Assign Cookies and Maximum Units on a Truck fall out of their own loop bounds for asymmetric supply.
- **Complexity.** `O(n log n)` for the sort plus `O(n^2)` for the outer loop times the inner linear walk — the early `break` and the two skips are pruning for correctness and constant-factor speed, not an asymptotic improvement.

**Patterns surfaced:** P8 (borrowing Two Sum II's converging-pointer mechanics without its sortedness precondition), **P22 — new** (a numerically correct sum condition doesn't deduplicate the output; repeated values need an explicit skip, at both the fixed index and inside the inner walk), P3 (descending half-reversal that leaves the ascending-derived guard and branch directions untouched, verified to silence the algorithm almost entirely rather than just shift its answer).

---

## Beat 2 — Partition Into Regions: What The Swapped-In Value Is Allowed To Assume

### Sort Colors / Dutch National Flag ([LeetCode 75](https://leetcode.com/problems/sort-colors/))

Sort an array of `0`s, `1`s, and `2`s in place, in one pass.

`two-pointers.md` §5 already names the trap in prose — "stepping `mid` on case 2 ... is the most common interview slip" — without showing it fail. This dissection supplies the failure.

**Attempt 1 — after every case, advance `mid`.** The three-way partition has three branches (`0`, `1`, `2`), and two of them (`0`, `1`) do advance `mid` after acting. Treating all three symmetrically — "handled this position, move on" — reads as the natural completion of the pattern, not a special case to remember.

```go
// WRONG: mid++ added unconditionally to the case-2 branch
case 2:
	nums[mid], nums[high] = nums[high], nums[mid]
	high--
	mid++ // treats the swapped-in value as already classified
```

Counterexample (verified, minimal): `nums = [1,2,0]`. Correct trace: `mid=0` sees `1`, advance to `mid=1`; `mid=1` sees `2`, swap with `high=2` giving `[1,0,2]`, `high=1`, `mid` stays at `1`; `mid=1` now sees the swapped-in `0`, swaps with `low=0` giving `[0,1,2]`, `low=1,mid=2`; loop ends since `mid > high`. Result `[0,1,2]`, correct. Buggy trace: `mid=0` sees `1`, advance to `mid=1`; `mid=1` sees `2`, swap giving `[1,0,2]`, `high=1`, and now the bugged line also advances `mid` to `2`; loop ends immediately since `mid(2) > high(1)`. Result **`[1,0,2]`** — a `0` stranded after a `1`, not sorted. A larger example found by 20,000-trial randomized stress-testing against Python's `sorted()` shows the same bug on `nums = [1,2,0,2,0,1,0,0]`, producing `[0,0,1,0,0,1,2,2]` instead of the correct `[0,0,0,0,1,1,2,2]`.

**Why several "obvious" test inputs pass anyway — and why that's exactly what makes this bug survive casual manual testing.** `nums = [2,0,2,1,1,0]` and a few other hand-picked examples produce the *same* correct result whether or not the buggy line is present, verified. The case-2 swap only causes damage when the value it pulls in from the unclassified `[mid:high]` region is itself a `0` that the wrongly-advanced `mid` then skips past without reclassifying; on inputs where the value swapped in from `high` always happens to be a `1` or a `2`, incrementing `mid` anyway causes no visible harm on that particular run. The bug is real on every input where it matters and invisible on the rest — which is precisely why a candidate can walk through one or two examples on a whiteboard, watch them come out sorted, and conclude the extra `mid++` was harmless.

**What survives — `mid` advances only on case `0` and case `1`:**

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
			// mid stays: the swapped-in value came from the unclassified region
		}
	}
}
```

**Why the asymmetry is correct, restated from the invariant:** by the time `mid` reaches a position, `nums[0:low)` is finalized `0`s and `nums[low:mid)` is finalized `1`s. Case `0`'s swap pulls a value from `nums[low]`, which — by that same invariant — is already known to be a `1`; advancing `mid` past it is safe because it has already been classified, just not yet positioned. Case `2`'s swap pulls a value from `nums[high]`, which sits in `[mid:high]`, the region nothing has looked at yet — it could be a `0`, a `1`, or another `2`, and `mid` has to stay and examine it before moving on. Verified over 20,000 randomized trials against `sorted()` with zero mismatches once the asymmetry is restored.

**Remaining implementation details:**

- **Domain — exactly three known values.** The trick is specific to a fixed, small alphabet with one "unknown" region sitting between two finalized ends; it does not extend to a general `k`-way partition by adding more pointers in the same shape. A `k`-color variant needs a genuinely different technique (counting sort in two passes, or `k-1` sequential two-way partitions), not "more Dutch-flag pointers" — worth naming as a boundary of the technique (P6) rather than assuming it scales.
- **A different, also-correct answer to a nearby question.** Two-pass counting sort (count each value, then overwrite) is `O(n)` and produces the same sorted result, verified — it is not a wrong turn, just an answer to "sort these in linear time," not to this problem's specific "in one pass" framing. Worth distinguishing from the actual bug above: one is a correctness failure, the other is a valid solution to a slightly relaxed constraint.

**Patterns surfaced:** P8 (mechanically extending "advance after handling" to all three branches instead of re-deriving that only two of them classify the swapped-in value before advancing past it).

---

## Beat 3 — Fixed Gap Between Same-Direction Pointers: The Offset Is The Guarantee

### Remove Nth Node From End of List ([LeetCode 19](https://leetcode.com/problems/remove-nth-node-from-end-of-list/))

Remove the `n`th node from the end of a singly linked list, in one pass.

**Attempt 1 — advance `lead` exactly `n` steps before starting the paired walk.** The problem says "nth from the end," and `n` is the number that appears in the problem statement — advancing `lead` literally `n` times before the paired walk begins reads as the most direct translation of "gap of `n`" into code, without first working out what that gap has to buy you.

```go
// WRONG: lead advances n times, not n+1
dummy := &Node{next: head}
lead, trail := dummy, dummy
for i := 0; i < n; i++ {
	lead = lead.next
}
for lead != nil {
	lead = lead.next
	trail = trail.next
}
trail.next = trail.next.next
```

Counterexample (verified, two flavors of failure on the same bug):

- **Silent wrong answer, interior removal.** `[1,2,3,4,5], n=2` should remove the value `4`, giving `[1,2,3,5]`. The off-by-one version returns `[1,2,3,4]` instead — it removed the *tail* (`5`), not the target (`4`). A second case confirms it's not a one-off: `[1,2,3,4,5], n=5` should remove the head (`1`), giving `[2,3,4,5]`; the off-by-one version returns `[1,3,4,5]` — it removed `2` instead of `1`.
- **Loud crash, tail removal.** `[1,2,3,4,5], n=1` should remove the actual tail (`5`), giving `[1,2,3,4]`. The off-by-one version raises a nil-pointer fault (`trail.next.next` on a `nil` `trail.next`) instead of returning anything.

**Why it fails:** the correct version advances `lead` one node *past* the target before the paired walk starts, so that by the time `lead` runs off the end of the list, `trail` — which starts pairing from the dummy at the same moment — has only reached the target's **predecessor**. Shifting that initial advance from `n+1` down to `n` shifts everything by exactly one node: `trail` now lands **on** the target itself instead of one before it. `trail.next.next` then either splices out the node *after* the target — silently wrong whenever that node exists — or dereferences past the end of the list when the target was the last node, since there is no node after it to skip to.

**What survives — the gap is `n+1`, not `n`:**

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

**One-line proof:** `lead` and `trail` move together for the rest of the walk after the initial gap is set, so the gap between them is invariant at `n+1` throughout; when `lead` reaches `nil` (one past the last real node), `trail` sits exactly `n+1` nodes behind the (virtual) end — which is exactly one node before the node that is `n` from the true end, i.e. its predecessor.

**Remaining implementation details:**

- **This is `pitfall-patterns.md` P21's shape wearing a linked-list disguise.** P21 names DP recurrences where the exact predecessor offset (`i-2`, not `i-1`) *is* the constraint, not a stylistic detail. The `+1` here plays the identical role: it is the specific piece of arithmetic that converts "distance to the target" into "distance to the target's predecessor," and substituting a nearby-looking offset doesn't produce a slightly-off answer, it deletes the guarantee — silently on an interior node, loudly on the last one. Filed under P5 below since the observable failure is a boundary/offset convention, but worth naming the kinship.
- **Why the dummy node is load-bearing, restated.** Without it, removing the head has no predecessor node to splice from at all; `trail` would need a separate "am I removing the head?" branch. Verified the dummy-based version needs no such branch even on a single-node list (`[1], n=1` correctly returns an empty list).
- **Domain — the code trusts `1 <= n <= length` and never checks it.** Verified: calling the accepted function with `n` larger than the list's length (`[1,2,3], n=5`) crashes with the same nil-pointer fault as the off-by-one bug above, this time triggered during the *initial* `n+1` advance walking off the end of a too-short list. The problem's own stated constraints rule this out, but nothing in the code would catch a caller that violates them — the same unchecked-precondition shape as Jump Game II trusting LeetCode's reachability guarantee (P6).

**Patterns surfaced:** P5 (boundary/offset convention — this instance fails loud on tail removal and silent on interior removal from the exact same one-line bug, reinforcing the loud/silent duality P5 already flags), P6 (the `1 <= n <= length` precondition is assumed, not checked, and violating it crashes rather than erroring cleanly).

---

## Fork Checklist: Two Pointers

State these out loud before writing code, for this problem or any two-pointer problem it resembles:

```text
1. Precondition: does the converging-pointer elimination argument require sortedness (or some other
   global property) that this input doesn't yet have? If you're reusing a solved sub-problem's pointer
   kernel, its precondition travels with it — sorting isn't optional scaffolding, it's part of the proof.
2. Output multiplicity: does "the sum/condition matches" already imply "report it once"? If the input can
   contain duplicate values, name the explicit skip that collapses a run into one candidate — at every
   place a fixed choice is made, not just the first.
3. Provenance before advancing: when a pointer moves because a value was swapped in from *elsewhere*,
   ask where that value came from. A value pulled from an already-classified region can be trusted and
   stepped past; a value pulled from the unclassified region cannot, regardless of how symmetric the
   other branches look.
4. Offset as guarantee: if a fixed-gap pointer setup uses `n` versus `n+1` (or any specific constant),
   name in one sentence what that exact constant buys you before changing it. If you can't, it hasn't
   been derived yet, it's been guessed at from the problem's surface wording.
5. Domain: what does the problem's own stated constraint quietly let the code skip checking, and what
   does the code do — silently wrong, or loudly crash — the instant that constraint is violated?
```

Every fork above maps to one dissection in this note. The checklist generalizes past these three problems because each line names a *kind* of decision (precondition, multiplicity, provenance, offset, domain), not a fact specific to sums, colors, or linked lists.
