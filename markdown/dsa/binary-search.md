# Binary Search In Go

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn one rule, then solve each LeetCode / InterviewBit problem as a small change to it.

Binary search works on more than sorted arrays. Every problem in this note uses the same four steps:

```text
Maintain a search space guaranteed to contain the answer.
Ask one monotone yes/no question at the midpoint.
The answer to that question deletes the half that provably cannot hold the answer.
Repeat until one candidate remains.
```

The flow of the note is:

```text
search space -> monotone predicate -> one template -> variation -> problem family -> code
```

Read it in this order. Each row changes one thing about the basic search, and the problems come from those changes. You don't need to memorize the names.

| Step | Boundary question | Variation created |
| --- | --- | --- |
| 1 | What is the search space: array indices, a value range, or a function's domain? | choosing the space |
| 2 | Is there a monotone predicate `F F F T T T` over that space? | the core rule |
| 3 | `lo < hi` converge, `lo <= hi` with an `ans`, or `lo + 1 < hi` exclusive bounds? | the three templates |
| 4 | Do I want the **first** true or the **last** true? | lower_bound vs upper_bound |
| 5 | Is the array fully sorted, or only piecewise (rotated)? | rotated search |
| 6 | Is there no target at all, only a local shape? | peak / mountain |
| 7 | Is the array unsorted, but the **answer** is monotone? | binary search on the answer |
| 8 | Is the input unsorted but I can **count** `<= x` fast? | binary search on a value range |
| 9 | Is the structure 2D? | matrix search / staircase |
| 10 | Does binary search sit **inside** another algorithm? | BS + DP (LIS), partition (median) |

![Binary search finds the boundary of a monotone predicate](assets/binary-search/predicate-boundary.svg)

In an interview, don't look for a value. Look for the point where a yes/no question changes from no to yes. Once you can write the problem as `F F F T T T`, the code follows directly.

---

## 1. The Search Space: Indices, Value Ranges, Function Domains

**What we tweak:** nothing in the code yet. This section decides what `lo`, `hi` and `mid` stand for: an index, a value, or a guessed answer.

An array maps an integer index to a value, so you can treat it as a function. That means binary search works on any function over the integers that only goes up (or only goes down). Replace the lookup `A[mid]` with a call `f(mid)` and nothing else changes.

So there are three kinds of search space, and almost every problem uses one of them.

![Three shapes of binary search space](assets/binary-search/search-space-types.svg)

| Search space | When | The probe at `mid` | Example families |
| --- | --- | --- | --- |
| **Index** `0..n-1` | array is sorted (or sorted in one axis) | compare `A[mid]` to target | Find Minimum in Rotated, First/Last Position, Search Insert |
| **Value range** `[lo..hi]` | input is unsorted, but the answer is a number in a known range | `countLessEqual(mid)` vs `k` | Find the Duplicate, Kth Smallest in Matrix, Kth Smallest Pair Distance |
| **Function domain** | the answer is "smallest/largest `x` that works" | `feasible(mid)?` | Ship Packages, Koko, Split Array Largest Sum, Aggressive Cows |

Start every binary search problem by saying what you are searching over. If the array is sorted, it is usually indices. If the array is unsorted and the question asks for a number (a kth value, a minimum largest sum, a capacity), you search a range of values. The array is then only used inside the check, and you never index into it with `mid`.

---

## 2. The Main Theorem: A Monotone Predicate

**What we tweak:** nothing in the code. This section is the condition every later section has to satisfy.

Consider a predicate `P` defined over an ordered search space `S`. `P` returns a boolean for each candidate.

> **Rule.** Binary search works when, for every `x` in `S`, `P(x)` being true means `P(y)` is true for every `y > x`. Put the other way: if `P(x)` is false, `P(y)` is false for every `y < x`.

So if you ask the question at every candidate in order, you get a run of no's followed by a run of yes's:

```text
F F F F F T T T T T T      (find the FIRST true  -> lower_bound)
T T T T T F F F F F F      (find the LAST  true  -> upper-style)
```

Binary search finds the point where the no's end and the yes's start, in `O(log |S|)` checks. For a plain sorted-array search, the predicate is:

```text
P(x) = "is A[x] >= target?"
```

The hard part of most problems is choosing `P` so that once it becomes true, it stays true. If you can do that, binary search works even when the array is not sorted.

You can also use a number instead of a yes/no. Define `F(x)` so it only goes up or only goes down, and binary search for where it crosses a limit. The two forms say the same thing: `P(x) = (F(x) <= limit)`. Section 12 uses both on *Capacity to Ship Packages*.

---

## 3. Template 1 — Minimize k Subject to condition(k): The `lo < hi` Form

**What we tweak:** we now write the loop. It runs while `lo < hi`, keeps `mid` when the condition is true (`hi = mid`), and skips past it when false (`lo = mid + 1`). Use this template first.

The standard binary search finds the smallest `k` for which `condition(k)` is true, which is the first `T` in `F F F T T T`. C++'s `lower_bound` and Go's `sort.Search` do exactly this.

![Why the lower_bound template keeps mid and discards a half](assets/binary-search/template-half-elimination.svg)

```go
// lowerBound returns the smallest x in [lo, hi] with cond(x) == true.
// If no such x exists, it returns hi (the exclusive end you initialized).
func lowerBound(lo, hi int, cond func(int) bool) int {
	for lo < hi {
		mid := lo + (hi-lo)/2 // leans left; mid < hi whenever lo < hi
		if cond(mid) {
			hi = mid // mid might BE the boundary, so keep it
		} else {
			lo = mid + 1 // mid is provably too small, drop it
		}
	}
	return lo // lo == hi: the single surviving candidate
}
```

Why each line is correct:

- `mid = lo + (hi-lo)/2` never overflows (no `lo+hi`) and **rounds down**, so `mid < hi` while `lo < hi`. The window always shrinks, so the loop always terminates.
- `cond(mid) == true` → the answer is `mid` *or* something to its left, so `hi = mid`. We keep `mid` because it is still a candidate.
- `cond(mid) == false` → the answer is strictly to the right, so `lo = mid + 1`. We discard `mid`.
- The loop exits when `lo == hi`, and the invariant "the first true is always in `[lo, hi]`" means that surviving index is the answer.

When you reuse this template, you usually change three things and leave the loop alone:

1. **Set `lo` and `hi` to cover every candidate.** The range must include every possible answer. For an insertion point, `hi = n` (not `n-1`), so "insert at the end" is reachable.
2. **Decide the return.** After the loop `lo` is the minimal `k` satisfying `cond`. Sometimes you want `lo`, sometimes `lo - 1`.
3. **Write `cond`.** Most of the work is here: it has to be false for a while and then true for the rest.

---

## 4. Template 2 — The `lo <= hi` + ans Form

**What we tweak:** the loop becomes `lo <= hi`, and a true `cond(mid)` now saves `mid` in `ans` and moves `hi = mid - 1`. We return `ans` instead of `lo`.

Some people find it easier to use a closed interval `[lo, hi]` with `lo <= hi` and save each candidate that passes in an `ans` variable. Then you don't have to decide whether to return `lo` or `lo-1`. You return `ans`.

```go
// Smallest x with cond(x) true, using the ans-variable style.
func search(lo, hi int, cond func(int) bool) int {
	ans := -1 // sentinel: no candidate found
	for lo <= hi {
		mid := lo + (hi-lo)/2
		if cond(mid) {
			ans = mid     // record this candidate...
			hi = mid - 1  // ...then keep looking left for a smaller one
		} else {
			lo = mid + 1
		}
	}
	return ans
}
```

Here is what changes from Template 1:

```diff
- for lo < hi {
+ for lo <= hi {
      mid := lo + (hi-lo)/2
      if cond(mid) {
-         hi = mid
+         ans = mid
+         hi = mid - 1
      } else {
          lo = mid + 1
      }
  }
- return lo
+ return ans
```

With `ans` you don't have to work out what to return: it holds the smallest `k` that satisfies `cond`, or `-1` if none does. In exchange you need one more variable, and you must write `mid - 1`, not `mid`, or the closed form loops forever. Use whichever template you can write correctly under pressure. This note uses Template 1 for boundaries and Template 2 when saving the last good answer is easier to follow.

---

## 5. Template 3 — Exclusive Bounds: The `lo + 1 < hi` Form

**What we tweak:** `lo` and `hi` now start outside the range (`-1` and `n`), the loop runs while `lo + 1 < hi`, and both branches assign `mid` directly: `lo = mid` or `hi = mid`. Templates 1 and 2 need a `mid + 1` or `mid - 1`. Here `lo` always points at a value where the condition is false and `hi` at one where it is true, so there is no `± 1` to get wrong. That rules out the infinite-loop and off-by-one rows of the section 16 checklist.

Start both pointers just outside the real range and stop when they are next to each other:

```go
// minTrue: smallest x with cond(x) true (F F F T T T). lo starts INVALID, hi VALID.
// First true over indices 0..n-1: minTrue(-1, n, cond) -> answer in [0, n].
func minTrue(lo, hi int, cond func(int) bool) int {
	for lo+1 < hi { // stop when lo and hi are adjacent
		mid := lo + (hi-lo)/2 // lo+1 < hi forces lo < mid < hi
		if cond(mid) {
			hi = mid // mid valid -> pull the VALID bound in
		} else {
			lo = mid // mid invalid -> pull the INVALID bound in
		}
	}
	return hi // hi holds the first true
}

// maxTrue: largest x with cond(x) true (T T T F F F). Mirror image; lo holds the answer.
func maxTrue(lo, hi int, cond func(int) bool) int {
	for lo+1 < hi {
		mid := lo + (hi-lo)/2
		if cond(mid) {
			lo = mid
		} else {
			hi = mid
		}
	}
	return lo // last true
}
```

Why it avoids the usual bugs:

- **No `mid ± 1` to get wrong.** Every branch is `lo = mid` or `hi = mid`, so the "infinite loop from `lo = mid`" and "closed-interval never ends" rows of section 16 can't happen.
- **The loop condition forces `lo < mid < hi`.** The loop only runs while `lo + 1 < hi` (a gap of at least 2), so `mid` is strictly between them and the window shrinks every step, including in the `lo = mid` last-true case. So you never need the upper mid from section 16, which Template 1 needs for last-true searches.
- **You always know which pointer to return:** `hi` when minimizing, `lo` when maximizing. They end next to each other (`lo + 1 == hi`), so you don't need the two-element trace from section 8.

It has two downsides, which is why this note starts with Template 1:

- **The bounds are sentinels.** `lo` and `hi` start outside the candidate range (`lo = -1`, `hi = n`), so "no answer" shows up as `hi == n` (or `lo == -1`) instead of a failed equality check.
- **It's uncommon.** No standard library uses it: `sort.Search` and C++ `lower_bound` are Template 1, so most code you read will use `lo < hi`.

Use it if you keep mixing up `mid + 1` and `mid - 1` under pressure. You only have to get the starting values right. *First Bad Version* is `minTrue(0, n, isBad)`. *Find Peak Element* (section 10) is `minTrue(-1, n-1, func(i int) bool { return a[i] > a[i+1] })`. *Arranging Coins* is `maxTrue(0, n+1, func(k int) bool { return k*(k+1)/2 <= n })`, a last-true search that doesn't need the upper mid.

---

## 6. Exact Match: The Classic, As A Predicate

**What we tweak:** instead of `lowerBound`, the loop compares `nums[mid]` with `target` three ways and returns as soon as they are equal. This is the textbook case (LeetCode 704), and the next sections change it.

> **Problem ([LC 704](https://leetcode.com/problems/binary-search/) — Binary Search).** Given a sorted array of distinct integers and a `target`, return its index, or `-1`.

```go
func search(nums []int, target int) int {
	lo, hi := 0, len(nums)-1
	for lo <= hi {
		mid := lo + (hi-lo)/2
		switch {
		case nums[mid] == target:
			return mid
		case nums[mid] < target:
			lo = mid + 1
		default:
			hi = mid - 1
		}
	}
	return -1
}
```

The three-way `switch` is fine when you only need to know whether the target exists. It can't tell you where a missing value would go, or which of several equal values it found. Once a problem adds duplicates, insertion, or first/last, you need the boundary form from section 3 instead. The next section does that.

---

## 7. First and Last Occurrence: lower_bound vs upper_bound

**What we tweak:** the exact-match `switch` goes back to `lowerBound`, called twice. The only difference between the two calls is `>=` versus `>` in the condition, which moves the boundary by one position.

With duplicates, "find the target" becomes two boundaries: where the copies start and where they end. Once you have both, several of the problems below take one line.

![Lower bound and upper bound as two boundaries on the same array](assets/binary-search/lower-upper-bound.svg)

```text
lower_bound(t) = first index with A[i] >= t     (predicate: A[i] >= t)
upper_bound(t) = first index with A[i] >  t      (predicate: A[i] >  t)
```

> **Problem ([LC 34](https://leetcode.com/problems/find-first-and-last-position-of-element-in-sorted-array/) — Find First and Last Position).** Return `[first, last]` indexes of `target` in a sorted array, or `[-1, -1]`.

```go
func searchRange(nums []int, target int) []int {
	first := lowerBound(0, len(nums), func(i int) bool { return nums[i] >= target })
	if first == len(nums) || nums[first] != target {
		return []int{-1, -1}
	}
	last := lowerBound(0, len(nums), func(i int) bool { return nums[i] > target }) - 1
	return []int{first, last}
}
```

Only the condition changed between the two calls, from `>= target` to `> target`. The first call stops at the first copy of `target`. The second skips every copy and stops at the first larger value, which is one past the last copy. That is why the second call subtracts 1:

```diff
- nums[i] >= target   // lower_bound: first index whose value reaches target
+ nums[i] >  target    // upper_bound: first index whose value exceeds target
```

The same `lowerBound`, with a different condition, also solves:

- **[LC 35](https://leetcode.com/problems/search-insert-position/) Search Insert Position**: `lowerBound(A[i] >= target)`. The answer is the insertion point.
- **[LC 278](https://leetcode.com/problems/first-bad-version/) First Bad Version**: `lowerBound(isBad(i))`. The versions are the array, and the API call is the condition.
- **[LC 744](https://leetcode.com/problems/find-smallest-letter-greater-than-target/) Smallest Letter Greater Than Target**: `upper_bound`, then wrap around to the start if you run off the end.
- **[LC 1283](https://leetcode.com/problems/find-the-smallest-divisor-given-a-threshold/) Smallest Divisor / [LC 1539](https://leetcode.com/problems/kth-missing-positive-number/) Kth Missing Positive**: the same `lowerBound` with a different condition.

---

## 8. Deciding What To Return: Reason With A Two-Element Array

**What we tweak:** we go back to the exact-match `lo <= hi` loop from section 6, but return `lo` instead of `-1` when the target is missing. This section is about deciding what to return.

When the loop ends, where are `lo` and `hi`? To find out, run the code by hand on a two-element array. Off-by-one mistakes that are hard to see with 8 elements are easy to see with 2.

After a `lo <= hi` exact-search loop that found nothing, the pointers cross so that:

```text
hi + 1 == lo == the insertion point == count of elements < target
```

So you can skip the `ans` variable if you prefer:

> **Problem ([LC 35](https://leetcode.com/problems/search-insert-position/) — Search Insert Position).** Return the target's index, or the index where it would be inserted.

```go
func searchInsert(nums []int, target int) int {
	lo, hi := 0, len(nums)-1
	for lo <= hi {
		mid := lo + (hi-lo)/2
		if nums[mid] == target {
			return mid
		} else if nums[mid] > target {
			hi = mid - 1
		} else {
			lo = mid + 1
		}
	}
	return lo // == hi + 1; the slot where target belongs
}
```

Without `ans`, you have to return either `lo` or `hi`. Pick one by running a length-2 array by hand. For the insert problem it's `lo` (the same as `hi + 1`). If you're unsure, use Template 2 with `ans` and you won't have to choose.

---

## 9. Rotated Sorted Array: Predicate On Piecewise-Sorted Input

**What we tweak:** the input is now two sorted runs with one drop between them. The loop is Template 1 again, but the condition compares `nums[mid]` with `nums[hi]` to tell which run `mid` is in.

![A rotated sorted array is two sorted runs and one cliff](assets/binary-search/rotated-array.svg)

A rotated array like `[4,5,6,7,0,1,2]` drops in exactly one place. The minimum is right after the drop, and it is the only element smaller than the one before it.

> **Problem ([LC 153](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array/) — Find Minimum in Rotated Sorted Array).** Distinct values, return the minimum.

The predicate compares `mid` to the **right endpoint** `hi`, because `A[hi]` always belongs to the low run (or the array is unrotated):

```go
func findMin(nums []int) int {
	lo, hi := 0, len(nums)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] > nums[hi] {
			lo = mid + 1 // mid is in the high run; the cliff is to the right
		} else {
			hi = mid // mid is in the low run; min is here or to the left
		}
	}
	return nums[lo]
}
```

Searching for a target in the same structure ([LC 33](https://leetcode.com/problems/search-in-rotated-sorted-array/)) reuses the "which half is sorted" idea, then does an ordinary range check inside the sorted half:

> **Problem (LC 33 — Search in Rotated Sorted Array).** Distinct values, return the index of `target` or `-1`.

```go
func searchRotated(nums []int, target int) int {
	lo, hi := 0, len(nums)-1
	for lo <= hi {
		mid := lo + (hi-lo)/2
		if nums[mid] == target {
			return mid
		}
		if nums[lo] <= nums[mid] { // left half [lo..mid] is sorted
			if nums[lo] <= target && target < nums[mid] {
				hi = mid - 1
			} else {
				lo = mid + 1
			}
		} else { // right half [mid..hi] is sorted
			if nums[mid] < target && target <= nums[hi] {
				lo = mid + 1
			} else {
				hi = mid - 1
			}
		}
	}
	return -1
}
```

**Duplicates break the condition.** When `nums[lo] == nums[mid] == nums[hi]`, you can't tell which side is sorted. [LC 81](https://leetcode.com/problems/search-in-rotated-sorted-array-ii/) and [LC 154](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array-ii/) handle it by dropping the duplicate ends and trying again, which makes the worst case `O(n)`. The check has to come before the "which half is sorted" test, because `nums[lo] <= nums[mid]` is also true when the two are equal:

```diff
+ if nums[lo] == nums[mid] && nums[mid] == nums[hi] {
+     lo++ // can't tell which half is sorted; drop both duplicate ends
+     hi--
+     continue
+ }
  if nums[lo] <= nums[mid] {
      ...
  } else {
      ...
  }
```

---

## 10. Peak And Mountain: No Target, Only Local Shape

**What we tweak:** there is no `target` any more. The condition compares `a[mid]` with its right neighbour `a[mid+1]`. If the array is still rising at `mid`, the peak is to the right.

![Peak finding by comparing a midpoint to its neighbour](assets/binary-search/mountain-peak.svg)

> **Problem ([LC 852](https://leetcode.com/problems/peak-index-in-a-mountain-array/) — Peak Index in a Mountain Array).** The array strictly rises then strictly falls; return the peak's index.

The condition is `P(x) = A[x] > A[x+1]`. It is false while the array is rising and true from the peak onward, so it is `F F F T T T`. The first true index is the peak.

```go
func peakIndexInMountainArray(a []int) int {
	lo, hi := 0, len(a)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if a[mid] < a[mid+1] {
			lo = mid + 1 // still climbing; peak is strictly right
		} else {
			hi = mid // at or past the peak; peak is here or left
		}
	}
	return lo
}
```

This also works on arrays that aren't sorted at all ([LC 162](https://leetcode.com/problems/find-peak-element/) Find Peak Element, where the only guarantees are `nums[i] != nums[i+1]` and `nums[-1] = nums[n] = -inf`). Binary search only needs the condition to flip once, as section 2 says; the array itself can be in any order.

Related problems:

- **[LC 1095](https://leetcode.com/problems/find-in-mountain-array/) Find in Mountain Array**: binary search for the peak, then binary search the rising half and the falling half separately.
- **[LC 1901](https://leetcode.com/problems/find-a-peak-element-ii/) Find a Peak Element II**: binary search on columns. In the middle column, find the largest value, then move toward whichever neighbouring column is larger. `O(m log n)`.
- **[LC 540](https://leetcode.com/problems/single-element-in-a-sorted-array/) Single Element in a Sorted Array**: elements come in pairs, and the condition checks whether the pair at `mid` is still intact, using `mid XOR 1` to find its partner. `O(log n)`.

---

## 11. Construct The Monotonicity: Transform The Array

**What we tweak:** the code is `lowerBound` again, but the condition is on `a[i] - i` instead of `a[i]`, because `a[i]` on its own doesn't give a false-then-true answer.

> **Problem (Magic Index / CTCI 8.3).** Given a sorted array `A` of **distinct** integers, return the smallest index `i` with `A[i] == i`, or `-1`.

Checking `A[i]` alone doesn't work. But because the values are distinct integers in ascending order, `A[i] - i` never decreases. So "is `A[i] - i >= 0`?" is `F F F T T T`, and we binary search for the first true.

```go
func magicIndex(a []int) int {
	// A[i]-i is non-decreasing; find the first index where it reaches 0.
	first := lowerBound(0, len(a), func(i int) bool { return a[i]-i >= 0 })
	if first < len(a) && a[first] == first {
		return first
	}
	return -1
}
```

When the input doesn't give a false-then-true answer directly, look for a value computed from it that does: a difference, a prefix sum, a count, a parity, or a ratio. Sections 12 and 13 use feasibility checks and counts in the same way.

---

## 12. Binary Search On The Answer: The Feasibility Predicate

**What we tweak:** `lo` and `hi` are no longer indices. They are the smallest and largest possible answers, and `cond(mid)` runs an `O(n)` check over the array to see whether `mid` works. Interviews use this form often.

![Binary search on the answer using a feasibility predicate](assets/binary-search/answer-space-feasibility.svg)

> **Problem ([LC 1011](https://leetcode.com/problems/capacity-to-ship-packages-within-d-days/) — Capacity To Ship Packages Within D Days).** Ship packages in order; choose the **smallest** ship capacity so everything ships within `days`.

The `weights` array isn't sorted, and we never search it. We search the capacity instead: `feasible(cap)` asks "can everything ship within `days` at this capacity?" A bigger ship never makes it harder, so `feasible` is `F F F T T T`. The problem itself gives the bounds:

```go
func shipWithinDays(weights []int, days int) int {
	// feasible(cap): greedily fill days; O(n).
	feasible := func(cap int) bool {
		need, cur := 1, 0
		for _, w := range weights {
			if cur+w > cap {
				need++
				cur = 0
			}
			cur += w
		}
		return need <= days
	}

	lo := slices.Max(weights)   // a single package must fit in one day
	hi := 0                     // one day carries everything
	for _, w := range weights {
		hi += w
	}
	for lo < hi {
		mid := lo + (hi-lo)/2
		if feasible(mid) {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	return lo // smallest feasible capacity
}
```

**Using a number instead of a yes/no.** Instead of the boolean `feasible(cap)`, define `daysNeeded(cap)`, which never increases as `cap` grows. The answer is the smallest `cap` with `daysNeeded(cap) <= days`. The search is the same; the condition becomes `F(cap) <= days`:

```diff
- return need <= days   // boolean predicate P(cap)
+ return need           // value function F(cap), then test F(mid) <= days outside
```

The steps are: guess an answer, write an `O(n)` check for it, confirm the check is false-then-true, and run `lowerBound`. Every problem in this table uses that code with a different `feasible`:

| Problem | What you guess (`x`) | `feasible(x)` |
| --- | --- | --- |
| LC 875 Koko Eating Bananas | eating speed | total hours at speed `x` `<= h` |
| LC 410 Split Array Largest Sum | the largest allowed subarray sum | array splits into `<= k` parts |
| LC 1482 Min Days to Make Bouquets | number of days waited | `>= m` non-overlapping runs bloomed |
| LC 1283 Smallest Divisor ≤ Threshold | the divisor | sum of `ceil(a_i / x)` `<= threshold` |
| LC 1231 Divide Chocolate | min sweetness per piece | can cut `>= k+1` pieces each `>= x` |
| LC 1552 Magnetic Force (Aggressive Cows) | min gap between balls | can place all `m` balls `>= x` apart |
| LC 2226 Max Candies to K Children | candies per child | total children served `>= k` |
| LC 774 Minimize Max Gas Station Dist | the max distance (real-valued) | added stations needed `<= k` |

Two details to get right:

- **Direction of the answer.** "Smallest capacity / speed / sum" is a lower_bound on an `F...T` condition. "Largest min-gap / sweetness / candies" is the opposite, the *last* true, covered in section 16. Use the upper mid there so `lo = mid` can't loop forever.
- **Real-valued answers** (LC 774) replace the integer step with a fixed number of iterations or an epsilon: `for hi - lo > 1e-6`.

---

## 13. Binary Search On A Value Range: Unsorted Input, Counting Predicate

**What we tweak:** `lo` and `hi` are values again, and the condition counts how many elements are `<= mid`. That count only grows as `mid` grows, even when the array is unsorted.

> **Problem (LC 287 — Find the Duplicate Number).** `n+1` integers in `[1..n]`, exactly one value repeats. Find it without modifying the array, in `O(1)` space.

The array is unsorted, so we search the value range `[1..n]`. The predicate `countLessEqual(mid) > mid` is the pigeonhole signal: if more than `mid` numbers are `<= mid`, the duplicate is in `[1..mid]`.

```go
func findDuplicate(nums []int) int {
	countLE := func(x int) int {
		c := 0
		for _, v := range nums {
			if v <= x {
				c++
			}
		}
		return c
	}
	lo, hi := 1, len(nums)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if countLE(mid) > mid {
			hi = mid // too many small values; duplicate is <= mid
		} else {
			lo = mid + 1
		}
	}
	return lo
}
```

The same "binary search the value, count to test" pattern handles the kth-smallest family, where the predicate is `countLessEqual(mid) >= k`:

> **Problem (LC 378 — Kth Smallest Element in a Sorted Matrix).** Rows and columns sorted ascending; return the kth smallest value.

```go
func kthSmallest(matrix [][]int, k int) int {
	n := len(matrix)
	// Count values <= x in O(n) using the staircase from the bottom-left.
	countLE := func(x int) int {
		c, r, col := 0, n-1, 0
		for r >= 0 && col < n {
			if matrix[r][col] <= x {
				c += r + 1 // this whole column up to row r is <= x
				col++
			} else {
				r--
			}
		}
		return c
	}
	lo, hi := matrix[0][0], matrix[n-1][n-1]
	for lo < hi {
		mid := lo + (hi-lo)/2
		if countLE(mid) >= k {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	return lo
}
```

The answer is always a real matrix element, even though `mid` may not be: the boundary value `lo` is the smallest `x` with `countLE(x) >= k`, which is exactly the kth smallest. The same template, with a different `countLE`, solves:

- **LC 668 Kth Smallest in a Multiplication Table**: `countLE(x) = sum_i min(x/i, n)`.
- **LC 719 Find K-th Smallest Pair Distance**: search the distance; `countLE(d)` uses a sliding window.
- **LC 1201 Ugly Number III**: `countLE(x)` uses inclusion–exclusion over the LCMs.
- **LC 4 Median of Two Sorted Arrays**: can also be solved by counting, but the partition method in section 15.2 is cleaner.

---

## 14. Two Dimensions: Matrix Search And The Staircase

**What we tweak:** the input is a 2D matrix. In the first case the loop is unchanged and `mid` is converted to a row and column. The second case isn't binary search at all.

> **Problem (LC 74 — Search a 2D Matrix).** Each row sorted, and each row's first value exceeds the previous row's last. So it is one sorted list laid out row by row.

Because the whole matrix is sorted, treat it as one array and run an ordinary binary search over `[0, rows*cols)`:

```go
func searchMatrix(m [][]int, target int) bool {
	rows, cols := len(m), len(m[0])
	lo, hi := 0, rows*cols-1
	for lo <= hi {
		mid := lo + (hi-lo)/2
		v := m[mid/cols][mid%cols] // unflatten
		switch {
		case v == target:
			return true
		case v < target:
			lo = mid + 1
		default:
			hi = mid - 1
		}
	}
	return false
}
```

> **Problem (LC 240 — Search a 2D Matrix II).** Each row and each column is sorted, but rows are **not** chained. There is no single global order to binary search.

Here you use the staircase search instead. Start at the top-right corner, where the value is the largest in its row and the smallest in its column. One comparison rules out a whole row or a whole column.

![Staircase search on a row-and-column sorted matrix](assets/binary-search/matrix-staircase.svg)

```go
func searchMatrixII(m [][]int, target int) bool {
	r, c := 0, len(m[0])-1 // top-right
	for r < len(m) && c >= 0 {
		switch {
		case m[r][c] == target:
			return true
		case m[r][c] > target:
			c-- // current is too big; drop this column
		default:
			r++ // current is too small; drop this row
		}
	}
	return false
}
```

The three options:

| Method | Idea | Time | Use when |
| --- | --- | --- | --- |
| Binary search each row | `m` independent row searches | `O(m log n)` | rows sorted; columns need not be |
| Flatten + one search | grid is one sorted line | `O(log mn)` | globally sorted (LC 74) |
| Staircase (two pointers) | corner rules out a row or column | `O(m + n)` | both rows **and** columns sorted (LC 240) |

The staircase needs both rows and columns sorted. *K Weakest Rows* is sorted only within rows, so it can't use it. The staircase is a two-pointer method, not binary search. It's here because it's the usual answer when rows and columns are both sorted, and interviewers expect it. LC 1428 Leftmost Column with a One uses the same staircase.

---

## 15. Binary Search Inside Another Algorithm

**What we tweak:** binary search is now one step inside a bigger algorithm. It replaces a linear scan in that algorithm, which turns an `O(n)` step into `O(log n)`.

### 15.1 BS + DP: Longest Increasing Subsequence in `O(n log n)`

> **Problem (LC 300 — Longest Increasing Subsequence).** Return the length of the longest strictly increasing subsequence.

The `O(n^2)` DP becomes `O(n log n)` with a `tails` array, where `tails[i]` is the smallest value that can end an increasing subsequence of length `i+1`. `tails` stays sorted, so binary search (`lower_bound`) finds where each new value goes.

```go
func lengthOfLIS(nums []int) int {
	tails := make([]int, 0, len(nums))
	for _, x := range nums {
		// first index whose tail is >= x
		i := sort.Search(len(tails), func(j int) bool { return tails[j] >= x })
		if i == len(tails) {
			tails = append(tails, x) // x extends the longest run
		} else {
			tails[i] = x // x makes a length-(i+1) run end smaller
		}
	}
	return len(tails)
}
```

`tails` is not the actual subsequence; only its length means anything. Here is a trace:

```text
nums = [1,2,7,8,3,4,5,9,0]
1 -> [1]
2 -> [1,2]
7 -> [1,2,7]
8 -> [1,2,7,8]
3 -> [1,2,3,8]      // 3 replaces 7: a length-3 run now ends at 3, with more room to grow
4 -> [1,2,3,4]      // 4 replaces 8
5 -> [1,2,3,4,5]
9 -> [1,2,3,4,5,9]
0 -> [0,2,3,4,5,9]  // 0 replaces 1: a fresh length-1 run with the smallest tail
```

The final `tails` is `[0,2,3,4,5,9]`. That isn't a real subsequence, but its length, `6`, is the answer. **LC 354 Russian Doll Envelopes** is the same algorithm after sorting by width ascending and height descending. **LC 646 Maximum Length of Pair Chain** is a related problem solved by sorting and a greedy scan.

### 15.2 Partition Split: Median Of Two Sorted Arrays

> **Problem (LC 4 — Median of Two Sorted Arrays).** Two sorted arrays, find the combined median in `O(log min(m, n))`.

Here binary search picks where to cut the arrays. Cut both so the two left parts together hold `(m+n+1)/2` elements. The cut is correct when each array's largest left value is no bigger than the other array's smallest right value.

![Median of two sorted arrays by binary searching the partition](assets/binary-search/median-partition.svg)

```go
func findMedianSortedArrays(a, b []int) float64 {
	if len(a) > len(b) {
		a, b = b, a // always binary search the shorter array
	}
	m, n := len(a), len(b)
	lo, hi := 0, m
	half := (m + n + 1) / 2
	for lo <= hi {
		i := lo + (hi-lo)/2 // take i elements from a
		j := half - i       // forced: take j from b
		aL, aR := leftRight(a, i, m)
		bL, bR := leftRight(b, j, n)
		switch {
		case aL <= bR && bL <= aR: // correct cut
			if (m+n)%2 == 1 {
				return float64(max(aL, bL))
			}
			return float64(max(aL, bL)+min(aR, bR)) / 2
		case aL > bR:
			hi = i - 1 // took too much from a
		default:
			lo = i + 1 // took too little from a
		}
	}
	return 0
}

// leftRight returns (max of left part, min of right part) for a cut after index i,
// using +/- infinity sentinels at the ends so boundary cuts need no special case.
func leftRight(s []int, i, n int) (int, int) {
	l, r := math.MinInt, math.MaxInt
	if i > 0 {
		l = s[i-1]
	}
	if i < n {
		r = s[i]
	}
	return l, r
}
```

The `+/- infinity` values mean a cut at either end of an array needs no special case.

### 15.3 Binary Search On A Tree

Binary search is the defining operation of a BST: go left when the target is smaller, right otherwise. It is the same monotone decision, following pointers instead of indexes.

```go
for node != nil {
	switch {
	case target == node.Val:
		return node
	case target < node.Val:
		node = node.Left
	default:
		node = node.Right
	}
}
```

The same idea solves **LC 270 Closest BST Value** (track the closest value on the way down) and **LC 222 Count Complete Tree Nodes**, which binary searches the bits of the last node's index to count nodes in `O(log^2 n)` instead of `O(n)`.

---

## 16. The Bug Checklist: Why Binary Search Breaks

**What we tweak:** the only new code is the upper mid, `lo + (hi-lo+1)/2`, shown on LC 69 below. The rest of the section is a list of mistakes to check before you say you're done. Binary search is easy to get wrong under time pressure, and most bugs are one of these.

| Symptom | Cause | Fix |
| --- | --- | --- |
| Wrong answer on huge inputs | `mid = (lo+hi)/2` overflows | `mid = lo + (hi-lo)/2` |
| Infinite loop | `lo = mid` with a **lower** mid | use the **upper** mid `lo + (hi-lo+1)/2` whenever a branch does `lo = mid` |
| Off-by-one in the result | unsure whether to return `lo`, `hi`, `lo-1` | hand-run a **2-element** array; or use Template 2's `ans` |
| Misses the insertion-at-end case | `hi = n-1` when `n` is reachable | initialize `hi = n` for insertion-style answers |
| Closed-interval loop never ends | `hi = mid` in a `lo <= hi` loop | in the closed form move past mid: `hi = mid - 1` / `lo = mid + 1` |

Here is an example of the upper-mid rule. Finding the last true (`T T T F F F`) is the reverse of everything above, and it is where `lo = mid` shows up:

> **Problem (LC 69 — Sqrt(x)).** Return `floor(sqrt(x))` — the largest `r` with `r*r <= x`.

```go
func mySqrt(x int) int {
	lo, hi := 0, x
	for lo < hi {
		mid := lo + (hi-lo+1)/2 // UPPER mid: rounds up, so mid > lo
		if mid*mid <= x {
			lo = mid // mid still satisfies; keep it as the running best
		} else {
			hi = mid - 1
		}
	}
	return lo
}
```

If you used the ordinary lower mid here, `lo = mid` could leave `lo` unchanged when `hi == lo+1`, and the loop would spin forever. **Pick the mid to match the assignment:** `hi = mid` pairs with the lower mid; `lo = mid` pairs with the upper mid. (LC 367 Valid Perfect Square and LC 441 Arranging Coins are the same last-true shape.)

---

## 17. Decision Summary

| If the problem says... | Think... | Section |
| --- | --- | --- |
| sorted array, find a value | exact match, or lower_bound + check | 6, 7 |
| first / last / count of a duplicate target | lower_bound vs upper_bound (`>=` vs `>`) | 7 |
| "insert position" / "smallest index such that" | lower_bound; the boundary *is* the answer | 7, 8 |
| rotated / shifted sorted array | find which half is sorted, then recurse the half | 9 |
| peak, mountain, "any local max", no target | predicate on the slope `A[mid] vs A[mid+1]` | 10 |
| array not monotone for the question | binary search a transform (`A[i]-i`, prefix, parity) | 11 |
| "minimum largest / smallest speed / max min-gap" | binary search the **answer** + greedy `feasible(x)` | 12 |
| unsorted, "kth smallest", "the duplicate" | binary search the **value**, predicate is `countLE` | 13 |
| 2D, globally sorted | flatten to one index | 14 |
| 2D, rows **and** columns sorted | staircase from a corner, `O(m+n)` | 14 |
| longest increasing subsequence in `n log n` | maintain sorted `tails`, lower_bound each value | 15.1 |
| median / kth across two sorted arrays | binary search the **partition** | 15.2 |
| "find the **last** x that works" | upper-mid form, `lo = mid` | 16 |
| you keep mixing up `mid + 1` and `mid - 1` | exclusive-bounds Template 3 (`lo + 1 < hi`) | 5 |

Work out which case you have first, and the solution follows from it. You shouldn't need to remember problem numbers.

---

## 18. Problem Index

Each row lists a common problem (LeetCode unless noted) with its search space, condition, and template. To quiz yourself, cover the right three columns and fill them in from the problem name.

| # | Problem | Search space | Predicate `P(mid)` | Template / return |
| --- | --- | --- | --- | --- |
| 704 | Binary Search | index | `A[mid] == target` | exact, return mid / -1 |
| 35 | Search Insert Position | index `[0, n]` | `A[mid] >= target` | lower_bound, return lo |
| 34 | First and Last Position | index | `>= target`, then `> target` | two lower_bounds |
| 278 | First Bad Version | version `[1, n]` | `isBad(mid)` | lower_bound |
| 744 | Smallest Letter Greater | index | `A[mid] > target` | upper_bound, wrap |
| 540 | Single Element in Sorted Array | index | first half intact (`mid^1`) | lower_bound |
| 153 | Find Minimum in Rotated | index | `A[mid] > A[hi]` | converge, return A[lo] |
| 154 | Find Minimum in Rotated II | index | same + `hi--` on ties | converge, `O(n)` worst |
| 33 | Search in Rotated | index | which half is sorted | exact in sorted half |
| 81 | Search in Rotated II | index | same + peel duplicates | exact, `O(n)` worst |
| 162 | Find Peak Element | index | `A[mid] < A[mid+1]` | converge, return lo |
| 852 | Peak Index in Mountain | index | `A[mid] > A[mid+1]` | lower_bound (first true) |
| 1095 | Find in Mountain Array | index | peak, then both halves | three searches |
| 1901 | Find a Peak Element II | column | row-max neighbour | `O(m log n)` |
| — | Magic Index (CTCI 8.3) | index | `A[mid] - mid >= 0` | lower_bound + check |
| 1011 | Capacity to Ship in D Days | capacity range | `daysNeeded(mid) <= D` | answer, lower_bound |
| 875 | Koko Eating Bananas | speed range | `hours(mid) <= h` | answer, lower_bound |
| 410 | Split Array Largest Sum | sum range | splits `<= k` | answer, lower_bound |
| 1482 | Min Days for m Bouquets | day range | bouquets `>= m` | answer, lower_bound |
| 1283 | Smallest Divisor ≤ Threshold | divisor range | `sum ceil(a/mid) <= t` | answer, lower_bound |
| 1231 | Divide Chocolate | sweetness range | pieces `>= k+1` of `>= mid` | answer, **last true** |
| 1552 | Magnetic Force / Aggressive Cows | gap range | place `m` balls `>= mid` apart | answer, **last true** |
| 2226 | Max Candies to K Children | candies range | children served `>= k` | answer, **last true** |
| 774 | Minimize Max Gas Station Dist | real distance | added stations `<= k` | answer, epsilon loop |
| 287 | Find the Duplicate Number | value `[1, n]` | `countLE(mid) > mid` | value, lower_bound |
| 378 | Kth Smallest in Sorted Matrix | value range | `countLE(mid) >= k` | value, lower_bound |
| 668 | Kth Smallest Multiplication Table | value range | `countLE(mid) >= k` | value, lower_bound |
| 719 | Kth Smallest Pair Distance | distance range | `pairs(<= mid) >= k` | value, lower_bound |
| 1201 | Ugly Number III | value range | `countLE(mid) >= n` (incl–excl) | value, lower_bound |
| 74 | Search a 2D Matrix | flat index | `flat(mid) == target` | exact |
| 240 | Search a 2D Matrix II | corner pointer | row/col sorted | staircase `O(m+n)` |
| 1428 | Leftmost Column with a One | corner pointer | `grid[r][c] == 1` | staircase `O(m+n)` |
| 300 | Longest Increasing Subsequence | `tails` index | `tails[mid] >= x` | BS + DP, `O(n log n)` |
| 354 | Russian Doll Envelopes | `tails` index | sort, then LIS on height | BS + DP |
| 4 | Median of Two Sorted Arrays | partition of shorter | cross-check `aL<=bR && bL<=aR` | partition search |
| 69 | Sqrt(x) | answer `[0, x]` | `mid*mid <= x` | **last true**, upper-mid |
| 367 | Valid Perfect Square | answer `[1, x]` | `mid*mid <= x` | last true |
| 441 | Arranging Coins | answer | `mid*(mid+1)/2 <= n` | last true |
| 1539 | Kth Missing Positive | index | `A[mid]-(mid+1) < k` | lower_bound |
| 658 | Find K Closest Elements | window start index | `x-A[mid] > A[mid+k]-x` | lower_bound on window |
| 270 | Closest BST Value | tree | `target < node.Val` | tree descent |
| 222 | Count Complete Tree Nodes | last-node bits | path bit set | BS on bits, `O(log^2 n)` |

Learn the rule and the three templates (sections 2–5) first. Each later section changes one thing. In an interview, say what you are searching over and what the yes/no question is before you write any code. Once those two are right, the code is short.
