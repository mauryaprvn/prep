# Binary Search In Go

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn the one invariant first, then watch every named LeetCode / InterviewBit problem fall out as a variation of the same mechanism.

This note is intentionally not a list of problem statements. Binary search is not "the sorted-array trick." It is a single idea wearing many costumes:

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

Read it in this order. Each row is a single dimension we tweak; the problem names are consequences, not prompts to memorize.

| Step | Boundary question | Variation created |
| --- | --- | --- |
| 1 | What is the search space — array indices, a value range, or a function's domain? | choosing the space |
| 2 | Is there a monotone predicate `F F F T T T` over that space? | the main theorem |
| 3 | `lo < hi` converge, `lo <= hi` with an `ans`, or `lo + 1 < hi` exclusive bounds? | the three templates |
| 4 | Do I want the **first** true or the **last** true? | lower_bound vs upper_bound |
| 5 | Is the array fully sorted, or only piecewise (rotated)? | rotated search |
| 6 | Is there no target at all, only a local shape? | peak / mountain |
| 7 | Is the array unsorted, but the **answer** is monotone? | binary search on the answer |
| 8 | Is the input unsorted but I can **count** `<= x` fast? | binary search on a value range |
| 9 | Is the structure 2D? | matrix search / staircase |
| 10 | Does binary search sit **inside** another algorithm? | BS + DP (LIS), partition (median) |

![Binary search finds the boundary of a monotone predicate](assets/binary-search/predicate-boundary.svg)

The single most useful reframe for interviews: **stop thinking "find the value" and start thinking "find the boundary where a yes/no question flips."** Once a problem is phrased as `F F F T T T`, the code is almost mechanical.

---

## 1. The Search Space: Indices, Value Ranges, Function Domains

**What we tweak:** what the candidates *are*.

An array is really just a function that maps an integer index to a value. There is no reason to restrict binary search to tangible arrays. The same algorithm works on any **monotone function `f` whose domain is the integers** — we just replace an array lookup `A[mid]` with a function evaluation `f(mid)`.

That gives three concrete shapes of search space, and almost every problem is one of them.

![Three shapes of binary search space](assets/binary-search/search-space-types.svg)

| Search space | When | The probe at `mid` | Example families |
| --- | --- | --- | --- |
| **Index** `0..n-1` | array is sorted (or sorted in one axis) | compare `A[mid]` to target | Find Minimum in Rotated, First/Last Position, Search Insert |
| **Value range** `[lo..hi]` | input is unsorted, but the answer is a number in a known range | `countLessEqual(mid)` vs `k` | Find the Duplicate, Kth Smallest in Matrix, Kth Smallest Pair Distance |
| **Function domain** | the answer is "smallest/largest `x` that works" | `feasible(mid)?` | Ship Packages, Koko, Split Array Largest Sum, Aggressive Cows |

The first key decision in any binary search problem is naming the search space out loud. If the array is sorted, the space is usually **indices**. If the array is unsorted and you are asked for a specific number (a kth value, a minimum-largest, a feasible capacity), the space is usually a **value range** and the array is only used to *evaluate* the predicate, never to be searched directly.

---

## 2. The Main Theorem: A Monotone Predicate

**What we tweak:** nothing yet — this is the law every variation obeys.

Consider a predicate `P` defined over an ordered search space `S`. `P` returns a boolean for each candidate.

> **Theorem.** Binary search applies **if and only if** for all `x` in `S`, `P(x)` implies `P(y)` for all `y > x`. Equivalently, `not P(x)` implies `not P(y)` for all `y < x`.

In plain words: if a "yes" at `x` forces a "yes" everywhere to the right, then asking the question across the space in order yields a run of no's followed by a run of yes's:

```text
F F F F F T T T T T T      (find the FIRST true  -> lower_bound)
T T T T T F F F F F F      (find the LAST  true  -> upper-style)
```

Binary search is just **finding the boundary** between the two runs in `O(log |S|)` probes. For a plain sorted-array search, the predicate is simply:

```text
P(x) = "is A[x] >= target?"
```

The hard, beautiful part of almost every problem is designing `P` so that it is monotone. If you can express the question as "once it becomes true it stays true," binary search is on the table — even when the array itself is not sorted.

A second, equivalent lens the interviewer may prod you toward: instead of a boolean `P(x)`, define a **value function `F(x)`** that is monotone (non-increasing or non-decreasing) and binary search for where `F` crosses a threshold. `P` and `F` are interchangeable; `P(x) = (F(x) <= limit)`. We will use both on *Capacity to Ship Packages* in section 12.

---

## 3. Template 1 — Minimize k Subject to condition(k): The `lo < hi` Form

**What we tweak:** the loop shape. This is the template to reach for first.

The canonical binary search finds the **smallest `k` for which `condition(k)` is true** — the first `T` in `F F F T T T`. This is exactly C++'s `lower_bound` and Go's `sort.Search`.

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

Why this is bug-proof, line by line:

- `mid = lo + (hi-lo)/2` never overflows (no `lo+hi`) and **rounds down**, so `mid < hi` while `lo < hi`. The window always shrinks, so the loop always terminates.
- `cond(mid) == true` → the answer is `mid` *or* something to its left, so `hi = mid`. We keep `mid` because it is still a candidate.
- `cond(mid) == false` → the answer is strictly to the right, so `lo = mid + 1`. We discard `mid`.
- The loop exits when `lo == hi`, and the invariant "the first true is always in `[lo, hi]`" means that surviving index is the answer.

After copy-pasting this template you only ever change **three things**, and never touch the loop again:

1. **Initialize `lo, hi` to cover every candidate.** One rule: the range must include all possible answers. For an insertion point, `hi = n` (not `n-1`), so "insert at the end" is reachable.
2. **Decide the return.** After the loop `lo` is the minimal `k` satisfying `cond`. Sometimes you want `lo`, sometimes `lo - 1`.
3. **Design `cond`.** This is the whole game. Make it monotone.

---

## 4. Template 2 — The `lo <= hi` + ans Form

**What we tweak:** how we remember the best candidate. Same theorem, different bookkeeping.

Some people find it easier to use a closed interval `[lo, hi]` with `lo <= hi`, and explicitly stash each satisfying candidate in an `ans` variable. This removes the "do I return `lo` or `lo-1`?" question entirely — you just return `ans`.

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

The difference from Template 1 is mechanical:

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

The payoff: **no need to reason about what to return.** `ans` holds the minimal `k` satisfying `cond`, or `-1` if none does. The cost: one extra variable and a `mid - 1` you must remember to write (not `mid`, or you loop forever in the closed form). Use whichever template you can write correctly under pressure; this note prefers Template 1 for boundaries and Template 2 when "store the previous good state" reads more naturally.

---

## 5. Template 3 — Exclusive Bounds: The `lo + 1 < hi` Form

**What we tweak:** the loop *invariant*, to delete a whole bug class. Templates 1 and 2 let `mid` sit on a real candidate and pay for it with `mid + 1` / `mid - 1` bookkeeping. This third form keeps `lo` and `hi` *outside* the live window — one always invalid, one always valid — so the only move is `lo = mid` or `hi = mid`. There is no `± 1` anywhere, and the infinite-loop / off-by-one rows of the section 16 checklist become impossible to write.

Start both pointers on **sentinels just past the real range** and stop when they are adjacent:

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

Why it is bug-proof by construction:

- **No `mid ± 1` to get backwards.** Every branch is `lo = mid` or `hi = mid`, so the "infinite loop from `lo = mid`" and "closed-interval never ends" rows of section 16 cannot occur.
- **The guard forces `lo < mid < hi`.** The loop runs only while `lo + 1 < hi` (a gap of ≥ 2), so `mid` lands strictly inside and the window shrinks by ≥ 1 every step — *including* the `lo = mid` last-true case. **You never need the upper-mid form of section 16.** That is the one trap Template 1 cannot dodge for free; this template removes it.
- **One pointer is always the answer:** minimize → `hi`, maximize → `lo`. They end adjacent (`lo + 1 == hi`), so "return `lo` or `hi`?" is fixed per template — no two-element trace (section 8) needed.

The price is the mirror of the benefit, which is why this note still leads with Template 1:

- **Sentinels, not real bounds.** `lo` and `hi` start *outside* the candidate range (`lo = -1`, `hi = n`), and "no true exists" surfaces as `hi == n` (or `lo == -1`) rather than as a failed equality check.
- **Non-idiomatic.** It maps onto no standard library: `sort.Search` and C++ `lower_bound` *are* Template 1, so reading real code puts you back in the `lo < hi` world. Template 3 is a personal driver, not a lingua franca.

Reach for this when you keep flipping `mid + 1` vs `mid - 1` under pressure — you trade one sentinel rule for the entire off-by-one class. *First Bad Version* is `minTrue(0, n, isBad)`; *Find Peak Element* (section 10) is `minTrue(-1, n-1, func(i int) bool { return a[i] > a[i+1] })`; *Arranging Coins* is `maxTrue(0, n+1, func(k int) bool { return k*(k+1)/2 <= n })` — a last-true with no upper-mid worry.

---

## 6. Exact Match: The Classic, As A Predicate

**What we tweak:** we collapse the predicate to equality. This is the textbook case (LeetCode 704), shown so the rest of the note can build on it.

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

The three-way `switch` is fine when you only need *existence*. But notice it cannot answer "where would it go if missing?" or "which of several equal values?" The moment a problem adds duplicates, insertion, or "first/last," the exact-match form breaks — and the boundary form from section 3 takes over. That is the next variation.

---

## 7. First and Last Occurrence: lower_bound vs upper_bound

**What we tweak:** the comparison inside the predicate (`>=` vs `>`), which slides the boundary by one.

With duplicates, "find the target" splits into two boundaries. Define them once and a surprising number of problems become one-liners.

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

Only the predicate changed between the two calls — from `>= target` to `> target`. That single character is the difference between "first occurrence" and "one past the last occurrence":

```diff
- nums[i] >= target   // lower_bound: first index whose value reaches target
+ nums[i] >  target    // upper_bound: first index whose value exceeds target
```

The same boundary engine, with different predicates, also solves:

- **[LC 35](https://leetcode.com/problems/search-insert-position/) Search Insert Position** — `lowerBound(A[i] >= target)`; the answer *is* the insertion point.
- **[LC 278](https://leetcode.com/problems/first-bad-version/) First Bad Version** — `lowerBound(isBad(i))`; the array is the version line, the predicate is the API call.
- **[LC 744](https://leetcode.com/problems/find-smallest-letter-greater-than-target/) Smallest Letter Greater Than Target** — `upper_bound`, then wrap around the alphabet.
- **[LC 1283](https://leetcode.com/problems/find-the-smallest-divisor-given-a-threshold/) Smallest Divisor / [LC 1539](https://leetcode.com/problems/kth-missing-positive-number/) Kth Missing Positive** — same lower_bound spine, different predicate.

This is the heart of the user's own note: *"We have often seen problems where we need to find the first / last occurrence of a target."* Both are lower_bound with a one-character difference in the question.

---

## 8. Deciding What To Return: Reason With A Two-Element Array

**What we tweak:** nothing in the code — this is the discipline that prevents off-by-one bugs.

When the loop ends, where exactly are `lo` and `hi`? The reliable trick from the user's note: **always trace a two-element array.** Off-by-one bugs that hide on length 8 are obvious on length 2.

After a `lo <= hi` exact-search loop that found nothing, the pointers cross so that:

```text
hi + 1 == lo == the insertion point == count of elements < target
```

That single fact lets you avoid the `ans` variable entirely if you prefer:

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

The user's note nails the takeaway: *"If you do not use `ans`, then you have to return either `low` or `high`."* Decide which by hand-running length 2 — for the insert problem the answer is `low` (equivalently `high + 1`). When in doubt, prefer the `ans`-variable Template 2 and sidestep the question altogether.

---

## 9. Rotated Sorted Array: Predicate On Piecewise-Sorted Input

**What we tweak:** the input is no longer fully sorted. The array is two sorted runs joined by one cliff, so the predicate must first decide *which run* `mid` lives in.

![A rotated sorted array is two sorted runs and one cliff](assets/binary-search/rotated-array.svg)

A rotated array like `[4,5,6,7,0,1,2]` has exactly one place where it drops. The minimum sits at the bottom of that cliff, and it is the only element smaller than its predecessor.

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

**Duplicates break the predicate.** When `nums[lo] == nums[mid] == nums[hi]` you cannot tell which side is sorted, so [LC 81](https://leetcode.com/problems/search-in-rotated-sorted-array-ii/) / [LC 154](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array-ii/) add one line — `hi--` (or `lo++`) to shrink the ambiguity — degrading the worst case to `O(n)`:

```diff
  if nums[lo] <= nums[mid] {
      ...
+ } else if nums[lo] == nums[mid] {
+     lo++ // can't decide which half is sorted; peel one duplicate
  } else {
      ...
  }
```

---

## 10. Peak And Mountain: No Target, Only Local Shape

**What we tweak:** there is no `target` at all. The predicate compares `mid` to its **neighbour**, turning a local slope into a monotone yes/no.

![Peak finding by comparing a midpoint to its neighbour](assets/binary-search/mountain-peak.svg)

> **Problem ([LC 852](https://leetcode.com/problems/peak-index-in-a-mountain-array/) — Peak Index in a Mountain Array).** The array strictly rises then strictly falls; return the peak's index.

The slope is the predicate: `P(x) = A[x] > A[x+1]`. It is false on the climbing prefix and true from the summit onward — a clean `F F F T T T`. The first true index is the peak.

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

The remarkable part: **this works on arrays that are not sorted at all** ([LC 162](https://leetcode.com/problems/find-peak-element/) Find Peak Element, where `nums[i] != nums[i+1]` is the only guarantee and `nums[-1] = nums[n] = -inf`). Monotonicity of the *predicate* is all binary search needs; the *array* can be arbitrary. That is the whole point of the main theorem in section 2.

This generalizes upward:

- **[LC 1095](https://leetcode.com/problems/find-in-mountain-array/) Find in Mountain Array** — first binary search for the peak, then binary search the ascending half and the descending half separately.
- **[LC 1901](https://leetcode.com/problems/find-a-peak-element-ii/) Find a Peak Element II** — binary search on *columns*; in each midpoint column take the row-max, then move toward the larger neighbour column. `O(m log n)`.
- **[LC 540](https://leetcode.com/problems/single-element-in-a-sorted-array/) Single Element in a Sorted Array** — pair up indexes; the predicate "is the first half intact?" uses `mid XOR 1` to find the broken pair in `O(log n)`.

---

## 11. Construct The Monotonicity: Transform The Array

**What we tweak:** the array isn't directly monotone for our question, so we binary search a **derived quantity** that is.

> **Problem (Magic Index / CTCI 8.3).** Given a sorted array `A` of **distinct** integers, return the smallest index `i` with `A[i] == i`, or `-1`.

`A` itself isn't the predicate. But because the values are distinct and ascending, the derived array `A[i] - i` is **non-decreasing**. So "is `A[i] - i >= 0`?" is a monotone `F F F T T T`, and we binary search for its first true.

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

The staff-level habit this teaches: **when the raw input is not monotone for your question, look for a transform that is** — a difference, a prefix sum, a count, a parity, a ratio. The user's note phrases it exactly: *"Sometimes it's important to manipulate the array to get a clear picture."* That instinct is what unlocks the next two sections.

---

## 12. Binary Search On The Answer: The Feasibility Predicate

**What we tweak:** the search space stops being array indices and becomes the **range of possible answers**. The array is only used to *evaluate* a feasibility predicate. This is the single most common staff-interview binary search.

![Binary search on the answer using a feasibility predicate](assets/binary-search/answer-space-feasibility.svg)

> **Problem ([LC 1011](https://leetcode.com/problems/capacity-to-ship-packages-within-d-days/) — Capacity To Ship Packages Within D Days).** Ship packages in order; choose the **smallest** ship capacity so everything ships within `days`.

The data (`weights`) is not sorted and never gets searched. Instead we search the *capacity*: `feasible(cap)` = "can we finish within `days` at this capacity?" A bigger ship is never harder, so `feasible` is monotone `F F F T T T`. The bounds are forced by the problem, not the data order:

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

**The `P(x)` vs `F(x)` duality the user's note asks you to try.** Instead of the boolean `feasible(cap)`, define `daysNeeded(cap)` — a *non-increasing* value function. Then the answer is the smallest `cap` with `daysNeeded(cap) <= days`. Same search, the predicate is just `F(cap) <= days`:

```diff
- return need <= days   // boolean predicate P(cap)
+ return need           // value function F(cap), then test F(mid) <= days outside
```

Once you see the recipe — *guess the answer, write an `O(n)` feasibility check, confirm it is monotone, lower_bound it* — an entire family collapses into the same code with a different `feasible`:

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

Two craft notes interviewers probe:

- **Direction of the answer.** "Smallest capacity / speed / sum" is a lower_bound on a `F...T` predicate. "Largest min-gap / sweetness / candies" is the mirror — the *last* true — covered in section 16 (use the upper-mid form so `lo = mid` cannot loop forever).
- **Real-valued answers** (LC 774) replace the integer step with a fixed number of iterations or an epsilon: `for hi - lo > 1e-6`.

---

## 13. Binary Search On A Value Range: Unsorted Input, Counting Predicate

**What we tweak:** the predicate becomes a **count**. We binary search the *value*, and ask "how many elements are `<= mid`?" — which is monotone in `mid` even when the array is a shuffled mess.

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

Note the answer is guaranteed to be an actual matrix element even though `mid` may not be: the boundary value `lo` is the smallest `x` with `countLE(x) >= k`, which is exactly the kth smallest. The same template, swapping `countLE`, solves:

- **LC 668 Kth Smallest in a Multiplication Table** — `countLE(x) = sum_i min(x/i, n)`.
- **LC 719 Find K-th Smallest Pair Distance** — search the distance; `countLE(d)` uses a sliding window.
- **LC 1201 Ugly Number III** — `countLE(x)` via inclusion–exclusion over the LCMs.
- **LC 4 Median of Two Sorted Arrays** — also doable by counting, though the partition method in section 15.2 is cleaner.

---

## 14. Two Dimensions: Matrix Search And The Staircase

**What we tweak:** the structure is 2D. Two sub-cases, depending on how sorted it is.

> **Problem (LC 74 — Search a 2D Matrix).** Each row sorted, and each row's first value exceeds the previous row's last. Effectively one sorted sequence wrapped into a grid.

Because it is globally sorted, **flatten the index** and run one ordinary binary search over `[0, rows*cols)`:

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

Here the right tool is the **staircase**: start at the top-right corner, where the current value is the max of its row and the min of its column. One comparison kills a whole row or a whole column.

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

The trade-off the user's note flags precisely:

| Method | Idea | Time | Use when |
| --- | --- | --- | --- |
| Binary search each row | `m` independent row searches | `O(m log n)` | rows sorted; columns need not be |
| Flatten + one search | grid is one sorted line | `O(log mn)` | globally sorted (LC 74) |
| Staircase (two pointers) | corner kills a row or column | `O(m + n)` | both rows **and** columns sorted (LC 240) |

The note's caveat is worth keeping: the staircase needs **both** axes monotone. A problem like *K Weakest Rows* sorts only within rows and cannot use it. (The staircase is two pointers, not binary search — included because it is the natural answer to "the matrix is 2D-sorted" and interviewers expect you to reach for it instead of forcing binary search. LC 1428 Leftmost Column with a One is the same staircase.)

---

## 15. Binary Search Inside Another Algorithm

**What we tweak:** binary search stops being the whole solution and becomes a *subroutine* that drops a factor of `n` off another algorithm.

### 15.1 BS + DP: Longest Increasing Subsequence in `O(n log n)`

> **Problem (LC 300 — Longest Increasing Subsequence).** Return the length of the longest strictly increasing subsequence.

The `O(n^2)` DP becomes `O(n log n)` by maintaining a `tails` array, where `tails[i]` is the **smallest possible tail of an increasing subsequence of length `i+1`**. `tails` stays sorted, so each new value's slot is found by binary search (`lower_bound`).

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

`tails` is **not** the actual subsequence — only its length is meaningful — but it is exactly the user's worked trace:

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

Final `tails` = `[0,2,3,4,5,9]`: not a real subsequence, but its length `6` is the answer. **LC 354 Russian Doll Envelopes** is the same algorithm after sorting by width ascending and height descending; **LC 646 Maximum Length of Pair Chain** is a sorted-greedy cousin.

### 15.2 Partition Split: Median Of Two Sorted Arrays

> **Problem (LC 4 — Median of Two Sorted Arrays).** Two sorted arrays, find the combined median in `O(log min(m, n))`.

Don't binary search a value — binary search the **partition**. Cut both arrays so the combined left half has `(m+n+1)/2` elements; the cut is correct when each array's left-max does not exceed the other's right-min.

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

The `+/- infinity` sentinels are the trick that kills every empty-side edge case. This is a favorite staff question precisely because it forces "binary search the structure, not the value."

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

The same idea powers **LC 270 Closest BST Value** (track the closest as you descend) and **LC 222 Count Complete Tree Nodes**, which binary searches on the *bit pattern of the last node's index* to count nodes in `O(log^2 n)` instead of `O(n)`.

---

## 16. The Bug Checklist: Why Binary Search Breaks

**What we tweak:** nothing — this is the list to run before you say "done." Binary search is famous for being hard to get right in a few minutes; nearly every bug is on this list.

| Symptom | Cause | Fix |
| --- | --- | --- |
| Wrong answer on huge inputs | `mid = (lo+hi)/2` overflows | `mid = lo + (hi-lo)/2` |
| Infinite loop | `lo = mid` with a **lower** mid | use the **upper** mid `lo + (hi-lo+1)/2` whenever a branch does `lo = mid` |
| Off-by-one in the result | unsure whether to return `lo`, `hi`, `lo-1` | hand-run a **2-element** array; or use Template 2's `ans` |
| Misses the insertion-at-end case | `hi = n-1` when `n` is reachable | initialize `hi = n` for insertion-style answers |
| Closed-interval loop never ends | `hi = mid` in a `lo <= hi` loop | in the closed form move past mid: `hi = mid - 1` / `lo = mid + 1` |

The **upper-mid** rule deserves its own example, because "find the **last** true" (`T T T F F F`) is the mirror of everything above and is where `lo = mid` shows up:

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
| off-by-ones haunt you; `mid + 1` vs `mid - 1` keeps flipping | exclusive-bounds Template 3 (`lo + 1 < hi`) | 5 |

Recognize the variation first. The LeetCode number should feel like a consequence of the shape, not a pattern you memorized.

---

## 18. Problem Index

Each row maps a commonly-asked problem (LeetCode unless noted) to its **search space**, **predicate**, and the **template** that fits. This is the fastest way to self-quiz: cover the right three columns and reconstruct them from the problem name.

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

Use this note as a ladder: master the predicate and the three templates (sections 2–5), then each later section is just one knob turned. In an interview, say the search space and the predicate **out loud** before you write a line — that sentence is usually 80% of the solution.
