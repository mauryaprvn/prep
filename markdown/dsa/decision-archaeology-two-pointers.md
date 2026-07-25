# Decision Archaeology: Two Pointers

Companion to `two-pointers.md`. That note teaches the accepted move for each variation. This note plays the candidate arriving there — the first instinct, why it's attractive, the counterexample that kills it, and what's left standing once the wrong turns are ruled out. Same method as `decision-archaeology.md` (greedy) and `decision-archaeology-monotonic-stack-queue.md`, same shared catalog in `pitfall-patterns.md` — a shape only earns a tag there once it has shown up more than once across these notes, or is clearly general enough that it will.

Every counterexample below was checked against a brute-force reference in Python before being written down, the same discipline the other two notes hold themselves to.

---

## Beat 1 — Fix One, Converge The Other Two

### 3Sum ([LeetCode 15](https://leetcode.com/problems/3sum/))

Return all unique triplets `(a, b, c)` from `nums` such that `a + b + c = 0`.

**Attempt 0 — brute force over every triple, dedup with a set.** `O(n^3)`, correct by construction, and worth stating first: it fixes what "the answer" means (a *set* of value-triplets, not index-triplets) before anything faster gets checked against it. The reason to look further is speed, not doubt about correctness.

**Attempt 1 — converge two pointers per fixed `i`, with no duplicate handling anywhere.** `twoSumSorted` (§1 of the tutorial) already solves "does some pair sum to a target" with a clean converging scan; the obvious upgrade to three numbers is to fix `nums[i]` as the base and reuse that exact kernel unchanged for the remaining two.

Counterexample (verified): `nums = [-4,-1,-1,0,1,2]`. Fixing `i=1` (`nums[1]=-1`) finds `(-1,0,1)` via `left=3,right=4`. Fixing `i=2` (`nums[2]=-1`, the *other* copy of the same value) reaches the identical converging state and finds `(-1,0,1)` a second time. Brute force confirms the true answer has exactly two triplets, `(-1,-1,2)` and `(-1,0,1)`; the naive port reports three, with `(-1,0,1)` duplicated. **Why it fails:** `twoSumSorted` was built to answer "does a pair exist," a yes/no question with no notion of *which* occurrence of a repeated value should be allowed to start the search. Wrapping it in an outer loop over every index turns that same blind spot into over-reporting the moment two different `i` values carry equal `nums[i]`.

**Attempt 2 — add the outer dedup (`skip when nums[i] == nums[i-1]`), assume that's the whole fix.** This looks complete: the outer loop is the only place a "duplicate" was visibly the problem in Attempt 1, so patching it there feels like patching the bug at its source.

Counterexample (verified): `nums = [-2,0,0,2,2]`. With the outer skip in place, `i=0` (`-2`) converges `left=1,right=4`, finds `(-2,0,2)`, then advances to `left=2,right=3` — which is a *second*, equal pair (`nums[2]=0`, `nums[3]=2`) — and reports `(-2,0,2)` again before the pointers cross. `i=1` is skipped by the new outer guard (`nums[1]==nums[0]`? no — `nums[1]=0 != nums[0]=-2`, so it actually runs, finds nothing new); `i=2` is skipped (`nums[2]==nums[1]`). Brute force confirms the true answer is the single triplet `(-2,0,2)`; this version still reports it twice. **Why it fails:** the outer index and the two inner pointers are three *independent* walks over the same sorted, duplicate-laden array. Deduping one of the three says nothing about the other two — each pointer that can independently land on a value it already tried needs its own guard, not just the first one a counterexample happened to implicate.

**Attempt 3 — add the inner dedup too, but skip duplicates unconditionally at the top of every iteration instead of only after recording a match.** With all three walks now nominally "deduped," a plausible-looking way to write the inner skip is to fold it into the loop's setup, right alongside advancing past whatever the sum comparison decided last time — skip past repeats of `nums[left]` and `nums[right]` *before* computing `sum`, on every pass, not just the one immediately after a `sum == 0`.

Counterexample (verified), minimal: `nums = [-4,2,2,4]`. Correct behavior (skip only after a match) finds `left=1,right=2` (`2,2`) giving `sum = -4+2+2 = 0`, records `(-4,2,2)`. The unconditional-pre-skip version instead advances `left` from `1` to `2` *before* ever evaluating the sum at `left=1,right=3`, because `nums[1]==nums[2]`, then evaluates `sum = -4+2+4 = 2 > 0` and shrinks `right` to `2` — at which point `left == right` and the loop ends having never examined the one pair that actually matched. Brute force confirms the true answer is `[(-4,2,2)]`; this version returns nothing. **Why it fails:** duplicate-skipping is not a general array-cleaning step you're free to run whenever convenient — it's specifically the cleanup that happens *after* a value has already been credited with a triplet, so that a plain re-run of the identical value doesn't get credited again. Run before the check instead of after, it can walk a pointer straight past the only index that would have matched, deleting a valid answer instead of a redundant one.

**What survives: dedup all three independent walks, and only after a match is recorded.**

```go
func threeSum(nums []int) [][]int {
	sort.Ints(nums)
	var out [][]int
	for i := 0; i < len(nums)-2; i++ {
		if i > 0 && nums[i] == nums[i-1] {
			continue // outer walk: skip a repeat of the base value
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
				left++
				right--
				for left < right && nums[left] == nums[left-1] {
					left++ // inner walk: skip a repeat of the value just credited
				}
				for left < right && nums[right] == nums[right+1] {
					right-- // same, from the other side
				}
			}
		}
	}
	return out
}
```

**Why the pointer direction itself needs no separate derivation here:** the array is sorted ascending, so increasing `left` can only increase `sum` and decreasing `right` can only decrease it — the same relationship `twoSumSorted` already established. Nothing about adding a third, fixed term changes which direction closes the gap; this is safe reuse, not the half-reversal trap of flipping a rule without re-deriving it.

**Remaining implementation details:**

- **Sorting is safe here, unlike Container With Most Water.** The output is a set of *values*, not indices — nothing downstream ever needs to recover where a number originally sat. Compare this directly against Container With Most Water (`decision-archaeology.md`, Beat 4), where the objective is a function of *index* (width), so sorting away original position silently destroys the one thing the answer depends on. Two problems, same "sort to unlock two pointers" move, opposite safety — the difference is entirely in what the objective is a function of.
- **The `nums[i] > 0: break` shortcut is a domain assumption about the target, not a free optimization.** It's valid only because the target is fixed at `0`: once the smallest remaining base value is positive, the two larger, sorted values after it can only push the sum higher, so no triplet from here on can reach `0`. Verified this breaks the instant the target generalizes: `nums = [1,2,3,7]`, target `10` — the true triplet is `(1,2,7)=10`, but `nums[0]=1 > 0` fires the break immediately (a leftover from the `target == 0` version) and the search never runs at all, reporting nothing instead of the correct answer. State the assumption ("this shortcut only works because target is 0") explicitly before reusing this code for 3Sum Closest, 3Sum with an arbitrary target, or 4Sum — none of which can keep it as written.
- **Sign is never load-bearing.** The comparisons (`sum < 0`, `sum > 0`, the dedup equality checks) only ever compare relative order or exact equality — verified the algorithm is unaffected by whether `nums` is all-negative, all-positive, or mixed, exactly the sign-agnostic-proof discipline `pitfall-patterns.md` (P6) asks for elsewhere.
- **Boundary — fewer than 3 elements.** `len(nums)-2` as the outer loop's exclusive-ish bound (`i < len(nums)-2`) means the loop body never executes at all when `len(nums) < 3`; `out` stays `nil`/empty with no explicit guard needed, the same "the loop bound already proves it" shape as Jump Game II's `i < len(nums)-1`.
- **All-equal input.** `nums = [0,0,0,0]`: verified the outer dedup and inner dedup together collapse this to exactly one reported triplet, `(0,0,0)`, not one per combination of four zeros taken three at a time.

**Patterns surfaced:** P2 (a genuine safe-sort contrast to Container With Most Water's unsafe instance — see the dedicated bullet above), P6 (the `nums[i] > 0` break silently encodes `target == 0`; verified to misfire the instant that assumption is violated by a generalized target), P16 (new — see `pitfall-patterns.md`: three independently-moving pointers into the same sorted array each need their own duplicate guard, and the guard has to run after a match, not before the check that would find one).

---

More problems get added here as `two-pointers.md`'s remaining sections (Dutch national flag, fast/slow pointers, two-sequence merges) get their own dissections.
