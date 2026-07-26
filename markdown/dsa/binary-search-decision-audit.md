# Decision Audit: Find First and Last Position of Element in Sorted Array

Audience: staff interview prep
Companion to: `binary-search.md` sections 3, 4, 7, 9, 12, 16; `pitfall-patterns.md`
Goal: take one already-solved binary search problem and make every rejected decision explicit, the same way `interval-scheduling-decision-audit.md` does for greedy interval scheduling — so the reasons a wrong fork fails are as memorized as the working solution.

`binary-search.md` already gives you the templates. This note picks one of them and asks, at every line, "what if a developer had written the other thing here instead?" — then verifies the answer by actually running the buggy version, not by asserting it. The problem is **Find First and Last Position of Element in Sorted Array** ([LeetCode 34](https://leetcode.com/problems/find-first-and-last-position-of-element-in-sorted-array/)), because its accepted solution is two calls to the same primitive (`lowerBound`), which makes every fork below isolate cleanly to one line of that primitive.

---

## 0. The Problem And The Accepted Solution

Given `nums` sorted ascending and a `target`, return `[first index, last index]` where `target` occurs, or `[-1, -1]` if it does not occur.

```text
[5,7,7,8,8,10], target=8  ->  [3,4]
```

```go
func lowerBound(nums []int, target int) int {
	lo, hi := 0, len(nums)
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] < target {
			lo = mid + 1
		} else {
			hi = mid
		}
	}
	return lo // first index i with nums[i] >= target (== len(nums) if none)
}

func searchRange(nums []int, target int) []int {
	left := lowerBound(nums, target)
	if left == len(nums) || nums[left] != target {
		return []int{-1, -1}
	}
	right := lowerBound(nums, target+1) - 1
	return []int{left, right}
}
```

The trick worth naming up front: **`upperBound(target)` is not a second algorithm, it is `lowerBound(target+1)`.** "First index greater than `target`" and "first index greater than or equal to `target+1`" are the same predicate on integers. One primitive, two calls, no mirrored comparator to keep in sync. Every fork below is a place a developer plausibly reaches for something else instead.

---

## 1. The Direction Fork: What The Raw Boundary Means Before You Adjust It

`lowerBound(nums, target)` returns the *left* edge directly — no adjustment needed, because "first index `>= target`" already is the first occurrence. `lowerBound(nums, target+1)` returns the index **one past** the last occurrence, not the last occurrence itself — it has to be adjusted with `-1`.

These two calls look identical (same function, same shape) but their raw outputs mean different things relative to the answer. A developer who gets the left call right and mechanically copies the pattern for the right call — "call `lowerBound`, use what it returns" — drops the `-1`.

```go
// WRONG: uses upperBound's raw output directly, as if it needed no adjustment
right := lowerBound(nums, target+1) // BUG: should be lowerBound(nums, target+1) - 1
```

Verified on `nums=[5,7,7,8,8,10], target=8`:

```text
correct: searchRange -> [3, 4]      (nums[3]=8, nums[4]=8)
buggy:   searchRange -> [3, 5]      (nums[5]=10, not 8 — one past the real boundary)
```

The fork to notice: "first index `>= x`" is always a direct answer to a left-boundary question. "First index `> x`" is always **one past** a right-boundary answer, never the answer itself. The two boundaries are not symmetric in how their raw output is consumed, even though they're computed by the identical primitive.

---

## 2. The Shrink-Rule Fork: `hi = mid` Only Means What You Think Under `lo < hi`

`lowerBound` uses the half-open convention: `hi` starts at `len(nums)` (one past the last valid index, never itself inspected) and the loop runs `for lo < hi`. Under that convention, `hi = mid` is safe — `mid` is still a live candidate, so keeping it in `[lo, hi)` loses nothing.

A developer more used to the closed-interval convention (`hi := len(nums) - 1`, loop `for lo <= hi`) may reuse the exact same body — same `if`, same `hi = mid` — inside that different loop shell, on the theory that "the comparison logic is the same, only the bounds changed." It is not a free substitution: `hi = mid` under `lo <= hi` can leave both `lo` and `hi` unchanged when `mid == lo == hi - 0`, and the loop never terminates.

```go
// WRONG: closed-interval loop condition, half-open shrink rule
lo, hi := 0, len(nums)-1
for lo <= hi {
	mid := lo + (hi-lo)/2
	if nums[mid] < target {
		lo = mid + 1
	} else {
		hi = mid // BUG: under lo<=hi this needs to be mid-1
	}
}
```

Verified trace on `nums=[1,2], target=2`:

```text
lo=0, hi=1, mid=0: nums[0]=1 < 2 -> lo=1
lo=1, hi=1, mid=1: nums[1]=2, not < 2 -> hi=mid=1   (lo and hi both still 1)
lo=1, hi=1, mid=1: identical state -> repeats forever
```

Running this for real in Go confirms it: the loop is still spinning after 20 iterations with `lo=hi=mid=1` unchanged every time. The two halves of a binary search — the loop condition and the shrink rule — are one invariant, stated in two places. Changing the invariant's boundary convention (closed vs half-open) without changing *both* places leaves a state the loop can never escape. `binary-search.md` section 16 lists this pairing as a checklist row; this section is the worked proof of why the row is there.

---

## 3. The Sentinel And Sign Fork: Why `-1` Is Safe Here And Values Can Be Anything

Two related questions worth asking explicitly rather than assuming:

**Does the `-1` not-found sentinel ever collide with a real answer?** No — the return value is an *index*, and valid indices into a slice are never negative. This is different from the interval-scheduling audit's `math.MinInt` sentinel, which had to be chosen carefully because the thing being compared (`end`, a *coordinate*) could plausibly be small or negative. Here the sentinel is safe by construction of the domain (indices), not by luck — but that's exactly the question to ask on a new problem: is the sentinel safe because the domain rules it out, or merely because the test cases you tried didn't hit it?

**Does the algorithm assume `nums` is non-negative?** No — `lowerBound` only ever compares `nums[mid] < target`, a relative-order check with no dependence on sign. Verified on `nums=[-9,-7,-7,-3,0,4], target=-7`: `searchRange` returns `[1, 2]`, correctly bracketing both `-7`s. The comparisons that make binary search work are the same three-way order (`<`, `==`, `>`) whether the values are negative, positive, or zero; nothing in the loop body reads magnitude or sign directly.

---

## 4. The Degenerate-Input Fork

Four inputs worth checking against the actual code, not just the stated constraints, since a developer's first draft is usually only hand-traced against one "normal" case:

| Input | `searchRange` result | Why it's not a special case |
|---|---|---|
| `nums=[]`, target=5 | `[-1,-1]` | `lowerBound` on an empty slice: `lo=hi=0` immediately, loop body never runs, returns `0`; `left == len(nums)` catches it |
| `nums=[3,4,5]`, target=1 (below range) | `[-1,-1]` | `lowerBound` returns `0`; `nums[0]=3 != 1` catches it |
| `nums=[3,4,5]`, target=9 (above range) | `[-1,-1]` | `lowerBound` returns `3 == len(nums)`, caught before `nums[left]` is even read |
| `nums=[7,7,7,7,7]`, target=7 (every element matches) | `[0,4]` | `lowerBound(nums,7)=0`, `lowerBound(nums,8)=5`, `right=5-1=4` |

None of these need a branch of their own. They're listed here because a developer who only hand-traces the "normal" case (`target` present, strictly in the middle) can ship code where the bounds check reads `nums[left]` before confirming `left < len(nums)` — safe on every case above except the "above range" row, where it panics on an out-of-bounds read. The order of the two conditions in `left == len(nums) || nums[left] != target` is load-bearing: Go short-circuits `||`, so the length check has to come first.

---

## 5. The Framing Fork: Two Bisections Vs. Find-One-Then-Expand

A different, equally tempting shape: run one ordinary binary search to find *any* index equal to `target`, then walk outward linearly in both directions while the neighbor still matches.

```go
func searchRangeExpand(nums []int, target int) []int {
	lo, hi, found := 0, len(nums)-1, -1
	for lo <= hi {
		mid := lo + (hi-lo)/2
		switch {
		case nums[mid] == target:
			found = mid
			lo = hi + 1 // stop, we have a hit
		case nums[mid] < target:
			lo = mid + 1
		default:
			hi = mid - 1
		}
	}
	if found == -1 {
		return []int{-1, -1}
	}
	left, right := found, found
	for left > 0 && nums[left-1] == target {
		left--
	}
	for right < len(nums)-1 && nums[right+1] == target {
		right++
	}
	return []int{left, right}
}
```

This passes every small test case, including the ones in section 4. It is not wrong — it is `O(n)` in the worst case, which defeats the reason to reach for binary search at all. Verified on a slice of 100,000 identical elements: the linear expansion takes 99,999 steps to find both boundaries, while the two-bisection version takes `O(log n)` regardless of how many duplicates exist. The tempting part of this framing is that it feels like "binary search plus a small cleanup step"; the cleanup step is the entire cost on adversarial input, and nothing about a quick manual test with 5-10 elements would ever reveal that.

---

## 6. The Correctness-Method Fork: Sortedness Is A Special Case Of "Monotonic Predicate"

`lowerBound` works because `nums[mid] < target` is `false, false, ..., false, true, true, ..., true` as `mid` increases — the predicate `nums[mid] >= target` is monotonic. Sortedness is the thing that makes *that specific* predicate monotonic; it is not, itself, the requirement.

Applying `lowerBound` to a rotated sorted array without re-deriving anything makes this concrete. Verified on `nums=[4,5,6,7,0,1,2], target=0` (the true index of `0` is `4`): `lowerBound(nums, 0)` returns `0`, pointing at the value `4`. The array is "sorted" in the sense that it came from a sorted array, but `nums[mid] >= 0` is `true` everywhere in this rotated layout, so the predicate the algorithm actually needs is not monotonic over the raw array at all. (`binary-search.md` section 9 works out the actual fix — search whichever half is contiguously sorted — this section only exists to name *why* the naive reuse fails before reaching for that fix.)

The more useful generalization runs the other way: the theorem never needed indices or an array in the first place. **Binary search on the answer** (`binary-search.md` section 12) replaces "index space, predicate `nums[mid] >= target`" with "value space, predicate `feasible(k)`" and the exact same `lowerBound` shape solves it — because the requirement was always "monotonic predicate," and index-into-a-sorted-array was only the first place you met one.

```go
// Koko Eating Bananas (LC 875): minimize k such that feasible(k) is true
func minEatingSpeed(piles []int, h int) int {
	lo, hi := 1, maxPile(piles)
	for lo < hi {
		mid := lo + (hi-lo)/2
		if hoursNeeded(piles, mid) <= h {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	return lo
}
```

This is worth stress-testing with the *exact* bug from section 2, because it is not a coincidence that it reappears: swap this function's loop shell for the closed-interval convention (`lo, hi := 1, maxPile(piles)`, `for lo <= hi`) while keeping `hi = mid` unchanged, and it hangs for the identical reason — verified on `piles=[3,6,7,11], h=8` (correct answer `4`): the buggy closed-interval version converges to `lo=hi=mid=4` and then repeats that exact state forever. The bug in section 2 was never really about array indices; it was about the loop condition and the shrink rule being one invariant. Moving from index space to value space carries the bug over unchanged, because nothing about the fix (or the failure) was specific to searching an array.

That's also the signal for when a wrong turn earns a slot in `pitfall-patterns.md` rather than staying a one-off note in this file: it has now shown up in two problems with a genuinely different surface (searching a sorted array vs. searching a feasibility threshold) but the identical mechanism. See P16 there.

---

## 7. Interview Script: The Fork Checklist

State these out loud before writing code, for this problem or any binary-search problem it resembles:

```text
1. Direction: for each call, is the raw output already the answer (a left-boundary
   "first index >= x" question), or is it one-past-the-answer and needs a -1 (a
   right-boundary question expressed as "first index > x")? Never assume symmetry.
2. Shrink rule vs loop condition: are they the same boundary convention? hi=mid
   pairs only with lo<hi (half-open). hi=mid-1 pairs only with lo<=hi (closed).
   Mixing them produces a state the loop can't escape, not a slightly-wrong answer.
3. Sentinel: is the "not found" value actually unreachable as a real answer in this
   domain (true for array indices), or could it collide (true for some value-space
   searches) — check the domain, don't assume from a problem that merely rhymes.
4. Sign/magnitude: does any comparison in the loop read anything other than relative
   order? If not, the algorithm is correct on negative, zero, and mixed-sign input
   without a special case.
5. Degenerate inputs: empty input, target below the range, target above the range,
   and an input that's entirely one repeated value. Check the short-circuit order
   of any bounds check that reads the array after computing an index.
6. Framing: does "found one match, then expand outward" secretly reintroduce O(n)
   on adversarial input (all duplicates), defeating the reason to binary search
   at all? If yes, prefer two bisections over one search plus cleanup.
7. Correctness method: what predicate is actually monotonic here — sortedness of
   an array, or feasibility of a threshold? Name the predicate explicitly. If the
   input isn't sorted the way the predicate assumes (rotated, transformed), that's
   a signal to re-derive the predicate, not to keep the same comparator and hope.
```

Every fork above maps to one line in this checklist, and the checklist generalizes past this problem because each line names a *kind* of decision (direction, boundary convention, sentinel domain, sign-dependence, degenerate case, efficiency framing, predicate identity) rather than a fact specific to this array.
