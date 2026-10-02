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

> [!NOTE]
> In an interview, Look for the point where a yes/no question changes from no to yes. Once you can write the problem as `F F F T T T`, the code follows directly.

---

## 1. The Main Theorem: A Monotone Predicate

Consider a predicate `P` defined over an ordered search space `S`. `P` returns a boolean for each candidate.

> Binary search works when, for every `x` in `S`, `P(x)` being true means `P(y)` is true for every `y > x`. 
> Put the other way: if `P(x)` is false, `P(y)` is false for every `y < x`.

So if you ask the question at every candidate in order, you get a run of no's followed by a run of yes's:

```text
F F F F F T T T T T T      (find the FIRST true  -> lower_bound)
T T T T T F F F F F F      (find the LAST  true  -> upper-style)
```

Binary search finds the point where the **no's end and the yes's start** **or vice versa** , in `O(log |S|)` checks. For a plain sorted-array search, the predicate is:

```text
P(x) = "is A[x] >= target?"
```

The hard part of most problems is choosing `P` so that once it becomes true, it stays true. If you can do that, binary search works even when the array is not sorted.

You can also use a number instead of a yes/no. Define `F(x)` so it only goes up or only goes down, and binary search for where it crosses a limit. The two forms say the same thing: `P(x) = (F(x) <= limit)`. Section 12 uses both on *Capacity to Ship Packages*.

------

## 2. The Search Space: Indices, Value Ranges, Function Domains

An array maps an integer index to a value, so you can treat it as a function. That means binary search works on any function over the integers that only goes up (or only goes down). 

> [!TIP]
> You cant think of  lookup `A[mid]` as a call `f(mid)` , and for a sorted array , lookup fn is a montonic function.

 There are three kinds of search space, and almost every problem uses one of them.

![Three shapes of binary search space](assets/binary-search/search-space-types.svg)

| Search space | When | The probe at `mid` | Example families |
| --- | --- | --- | --- |
| **Index** `0..n-1` | array is sorted (or sorted in one axis) | compare `A[mid]` to target | Find Minimum in Rotated, First/Last Position, Search Insert |
| **Value range** `[lo..hi]` | input is unsorted, but the answer is a number in a known range | `countLessEqual(mid)` vs `k` | Find the Duplicate, Kth Smallest in Matrix, Kth Smallest Pair Distance |
| **Function domain** | the answer is "smallest/largest `x` that works" | `feasible(mid)?` | Ship Packages, Koko, Split Array Largest Sum, Aggressive Cows |

Start every binary search problem by saying what you are searching over. If the array is sorted, it is usually indices. If the array is unsorted and the question asks for a number (a kth value, a minimum largest sum, a capacity), you search a range of values. The array is then only used inside the check, and you never index into it with `mid`.

---

## 3. Template 1 — Find the First True: the `lo < hi` Loop

Binary search does not fundamentally search for an element. It locates a boundary in a sequence whose answers change only once:

```text
index:  0  1  2  3  4  5
cond:   F  F  F  T  T  T
                  ^
                  b
```

Let `b` be the first position where the condition is true. Everything before `b` is false, and everything from `b` onward is true. If every position is true, `b = 0`. If none is true, `b = n`, meaning the boundary lies just after the final position. An array of length `n` therefore has `n+1` possible boundary locations: `0` through `n`. We begin with `lo = 0` and `hi = n` because, before asking any questions, the boundary could be anywhere in that range.

```go
// lowerBound returns the first position where cond is true.
// It returns the original hi if cond is false at every searchable position.
func lowerBound(lo, hi int, cond func(int) bool) int {
	for lo < hi {
		mid := lo + (hi-lo)/2

		if cond(mid) {
			hi = mid
		} else {
			lo = mid + 1
		}
	}

	return lo
}
```

Throughout the search, `[lo, hi]` means “the boundary is somewhere among these positions.” It does not mean that both endpoints are readable array indices. `hi` may be `n`, which is a possible boundary but not an index we may inspect. The midpoint rounds down, so while `lo < hi`, it always satisfies `lo <= mid < hi`.

Here is why. Since `lo < hi`, the distance `hi - lo` is at least `1`. Dividing that positive distance by `2` and rounding down produces a value from `0` through `hi - lo - 1`. Adding `lo` back gives:

```text
lo <= mid <= hi - 1
```

which is the same as `lo <= mid < hi`. Even when `hi = n`, `mid` remains a valid index. The formula `lo + (hi-lo)/2` also avoids the overflow risk of `(lo+hi)/2` in languages with fixed-size integers.

Testing `mid` tells us which side contains the boundary. If `cond(mid)` is false, the first true must occur strictly after `mid`, so every boundary position through `mid` is impossible and `lo` becomes `mid + 1`. If `cond(mid)` is true, the boundary is either at `mid` or somewhere before it, so `hi` becomes `mid`. We do not use `mid - 1` there because `mid` itself may be the first true.

> [!IMPORTANT]
> This is the invariant carried through the loop: **the first-true boundary is always somewhere in `[lo, hi]`.** A false result proves `b > mid`; a true result proves `b <= mid`.

Consider the smallest unfinished search, `lo = 3` and `hi = 4`. There are two possible boundary locations, `3` and `4`, but only position `3` needs to be inspected:

```text
mid = 3 + (4-3)/2 = 3
```

If `cond(3)` is true, the boundary is `3`, so `hi` becomes `3`. If it is false, the boundary is `4`, so `lo` becomes `4`. Either way, the two possible locations collapse into one. Rounding up would make `mid = 4`; that may not be a readable index, and `hi = mid` would make no progress.

The loop continues while `lo < hi`, meaning more than one boundary location is still possible. When `lo == hi`, only one remains. There is nothing else to test: all earlier positions have been ruled out by false results, and all later positions have been ruled out by true results. That remaining position is the boundary, so the function returns `lo`. Returning `hi` would produce the same value because the two are equal at that point.

This also explains both edge cases without special handling. If the condition is true everywhere, `hi` moves down to the starting `lo`. If it is false everywhere, `lo` moves up to the original `hi`. In an array search that final value may be `n`; it means that no array position satisfied the condition.

> [!WARNING]
> Do not mix this template with the `lo <= hi` form. Here, equality means the boundary has already been found. Continuing could repeat forever when `lo == hi == mid` and `hi = mid`. The `lo <= hi` template works only because it saves an answer separately and removes `mid` with `hi = mid - 1`.

The template depends on a monotonic condition: `F F F T T T`, never a pattern that changes back and forth. The real interview work is defining that condition. For `nums[i] >= target`, the boundary is the first index holding a value at least as large as the target. For a feasibility problem such as minimum shipping capacity, it is the first capacity that works. Inserting an element is only one application of the boundary; it is not what the template itself searches for.

> [!TIP]
> Say the condition aloud before writing the loop: “Before the boundary this is false; from the boundary onward it is true.” The updates then follow from the meaning: **false means the boundary is after `mid`; true means it is at or before `mid`.**

### The mirror version: find the last true

Now suppose the condition changes in the opposite direction:

```text
index:  0  1  2  3  4  5
cond:   T  T  T  T  F  F
                 ^
                 b
```

Here, `b` is the last position where the condition is true. This version assumes that at least one true position exists and that the initial `lo` is one of them. The possible answer is therefore somewhere in `[lo, hi]`.

```go
// lastTrue returns the largest x in [lo, hi] for which cond(x) is true.
// The caller must ensure that cond(lo) is true.
func lastTrue(lo, hi int, cond func(int) bool) int {
	for lo < hi {
		mid := lo + (hi-lo+1)/2 // round up

		if cond(mid) {
			lo = mid
		} else {
			hi = mid - 1
		}
	}

	return lo
}
```

A true result at `mid` tells us that the last true cannot be before `mid`: it is either `mid` itself or somewhere to the right. We therefore keep `mid` and move `lo` to it. A false result tells us that `mid` lies beyond the last true. Because everything after `mid` is also false, we discard `mid` and that entire side by moving `hi` to `mid - 1`.

The invariant is simple: **the last true is always somewhere in `[lo, hi]`, and `lo` is a position already known to be true.** Each test shortens that range without removing the answer.

The midpoint rounds up because this time `lo` is the pointer that may move directly onto `mid`. Consider the smallest unfinished range:

```text
lo = 3
hi = 4
```

There are two possible answers, `3` and `4`. We must inspect `4` to decide between them:

```text
mid = 3 + (4-3+1)/2 = 4
```

If `cond(4)` is true, the last true is `4`, so `lo` becomes `4`. If it is false, the last true must be `3`, so `hi` becomes `3`. Either way, the two candidates collapse into one.

If we rounded down instead, `mid` would be `3`, the same as `lo`. A true result would execute `lo = mid`, leaving both pointers unchanged and repeating the same iteration forever. Rounding up guarantees that, while `lo < hi`:

```text
lo < mid <= hi
```

so `lo = mid` always moves the left boundary forward.

When `lo == hi`, only one possible position remains. The invariant says the last true is still inside the range, so that position must be the answer. We return `lo`; returning `hi` would be equivalent because they are equal.

> [!IMPORTANT]
> The rounding direction follows the pointer that keeps `mid`. For **first true**, `hi = mid`, so `mid` rounds down and stays below `hi`. For **last true**, `lo = mid`, so `mid` rounds up and stays above `lo`.

This template naturally handles an all-true range by returning the original `hi`. It does not handle an all-false range by itself, because its contract requires the initial `lo` to be true. If a problem allows no true value, check that case separately or use a template with an explicit “not found” result.

> [!TIP]
> Read the condition from left to right. Use **first true** for `F F F T T T`. Use **last true** for `T T T F F F`. Once the pattern is clear, the pointer updates follow from which side can still contain the boundary.

The neighboring boundaries follow directly:

```text
first true  = lowerBound(cond)
last false  = first true - 1

last true   = lastTrue(cond)
first false = last true + 1
```

Check the ends before applying `-1` or `+1`. If the first position is already true, there is no last false inside the range. If the last position is still true, there is no first false inside the range. Section 7 uses the first-true boundary with `>` to compute `upper_bound`, then subtracts one to find the last copy of a duplicate target.

---

## 4. Template 2 — The `lo <= hi` + ans Form

The first template keeps the boundary inside `[lo, hi]` until the pointers meet. This version takes a different approach: whenever it finds a true position, it saves that position in `ans` and continues looking for an earlier one.

Here, `[lo, hi]` is a closed interval of real candidates that have not yet been examined. Both endpoints belong to the search, so an array search starts with `lo = 0` and `hi = n-1`.

```go
// lowerBound returns the smallest x in [lo, hi] for which cond(x) is true.
// It returns -1 if no position satisfies cond.
func lowerBound(lo, hi int, cond func(int) bool) int {
	ans := -1

	for lo <= hi {
		mid := lo + (hi-lo)/2

		if cond(mid) {
			ans = mid
			hi = mid - 1
		} else {
			lo = mid + 1
		}
	}

	return ans
}
```

If `cond(mid)` is false, the first true must be to the right, so `lo = mid + 1`. If it is true, `mid` is a valid answer, but it may not be the first one. We save it in `ans`, remove it from the remaining search, and continue to its left with `hi = mid - 1`. Any later true position is irrelevant because `mid` is already earlier.

This loop uses `lo <= hi` because `lo == hi` still represents one unexamined candidate. After that candidate is processed, either `lo` moves beyond `hi` or `hi` moves before `lo`; the interval is empty and the loop stops. By then, `ans` holds the earliest true position encountered. If no test ever returned true, it remains `-1`.

> [!WARNING]
> In this template, every tested `mid` must leave the remaining interval. The false branch removes it with `lo = mid + 1`; the true branch saves it first and removes it with `hi = mid - 1`. Writing `hi = mid` would leave the final one-element interval unchanged and could loop forever.

Template 1 and Template 2 answer the same question, but they preserve different things. Template 1 preserves the boundary inside its pointers and returns the point where they meet. Template 2 preserves the best true position in `ans` and runs until no candidates remain.

> [!TIP]
> Use this form when an explicit `ans` makes the problem easier to reason about, especially when “not found” should have a clear sentinel such as `-1`. Keep the loop condition and both `mid ± 1` updates together; they form one template.

---

## 5. Template 3 — Exclusive Bounds: The `lo + 1 < hi` Form

The third form puts a guard on each side of the real search range. For a first-true search over indices `0..n-1`, `lo = -1` is treated as a permanently false position and `hi = n` as a permanently true position. They are imaginary guards, not array elements, so the condition is never evaluated at either one.

The unknown boundary lies between those guards. Every real index is initially between them, and the invariant is exact: `lo` is on the false side of the boundary and `hi` is on the true side. When they become adjacent, there is no real position left between them; `hi` must be the first true.

```go
// lowerBound finds the first true in an F F F T T T pattern.
// For indices 0..n-1, call lowerBound(-1, n, cond).
// lo is a virtual false guard; hi is a virtual true guard.
func lowerBound(lo, hi int, cond func(int) bool) int {
	for lo+1 < hi {
		mid := lo + (hi-lo)/2

		if cond(mid) {
			hi = mid
		} else {
			lo = mid
		}
	}

	return hi
}

// lastTrue finds the last true in a T T T F F F pattern.
// For indices 0..n-1, call lastTrue(-1, n, cond).
// lo is a virtual true guard; hi is a virtual false guard.
func lastTrue(lo, hi int, cond func(int) bool) int {
	for lo+1 < hi {
		mid := lo + (hi-lo)/2

		if cond(mid) {
			lo = mid
		} else {
			hi = mid
		}
	}

	return lo
}
```

The midpoint is `lo` plus half the distance to `hi`, rounded down. Whether it can land on `lo` therefore depends on the size of that distance. In the earlier `lo < hi` template, the distance may be only `1`; half of `1`, rounded down, is `0`, so `mid` can equal `lo`. Here the loop uses `lo + 1 < hi`, which means the distance is at least `2` and there is at least one real position between the guards. Half of that distance, rounded down, is now at least `1` but still less than the full distance. Adding the offset back to `lo` gives `lo < mid < hi`. The midpoint can equal neither guard, so both `lo = mid` and `hi = mid` always move a guard inward. That is why this template needs no `mid + 1`, no `mid - 1`, and no upper-mid calculation for last true.

For `lowerBound`, a true `mid` becomes the new true guard; a false `mid` becomes the new false guard. When the guards meet as neighbors, `hi` is the first true. For `lastTrue`, their meanings reverse: `lo` stays on the true side, `hi` stays on the false side, and `lo` is the last true when they become adjacent.

The virtual guards also encode the missing-answer cases. `lowerBound(-1, n, cond)` returns `n` if every real position is false. `lastTrue(-1, n, cond)` returns `-1` if every real position is false. The caller must recognize those sentinel values; the functions deliberately do not treat them as errors.

> [!IMPORTANT]
> Never call `cond(-1)` or `cond(n)`. Their truth values are promises used to frame the search, not facts read from the array. The loop condition keeps `mid` strictly between them.

This style is compact once the guard invariant feels natural, but it is less common in library-style code and its imaginary endpoints can look strange at first. Use it when you prefer maintaining one known-false side and one known-true side over remembering which branch needs `+1`, `-1`, or an upper midpoint.

> [!TIP]
> The return value follows the guard that represents the answer: return `hi` when `hi` is the true guard for **first true**; return `lo` when `lo` is the true guard for **last true**.

For example, *First Bad Version* can use `lowerBound(0, n, isBad)`: version `0` is the virtual good guard and version `n` is known to be bad. *Arranging Coins* can use `lastTrue(-1, n+1, func(k int) bool { return k*(k+1)/2 <= n })`: `-1` is the virtual true guard, and `n+1` is safely false.

---

## 6. Exact Match: the Classic Search and the Three Boundary Templates

The textbook binary search asks whether a target exists in a sorted array. It compares `nums[mid]` with the target and returns immediately when they are equal. That makes it different from a boundary search: it needs any matching index, not the first position where a monotonic condition becomes true.

Its `lo <= hi` loop resembles Template 2 because both use a closed interval of unexamined indices. The resemblance ends there. Classic exact-match search uses a three-way comparison and has no saved boundary; Template 2 uses a yes/no condition, saves each true candidate, and continues left even after finding one.

> **Problem ([LC 704](https://leetcode.com/problems/binary-search/) — Binary Search).** Given a sorted array of distinct integers and a `target`, return its index, or `-1`.
>
> **Example:** `nums = [-1,0,3,5,9,12]`, `target = 9` → `4`.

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

> [!NOTE]
> The three-way `switch` is enough when you only need to know whether the target exists. It does not tell you where a missing value belongs or which copy it found among duplicates. Those questions require a boundary search.

Same problem, same condition (`nums[mid] >= target`), through each of the three templates from sections 3–5. Only the loop shape and the final check change:

:: tab Template 1 · `lo < hi`
```go
func search(nums []int, target int) int {
	lo, hi := 0, len(nums)
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] >= target {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	if lo < len(nums) && nums[lo] == target {
		return lo
	}
	return -1
}
```

:: tab Template 2 · `lo <= hi` + ans
```go
func search(nums []int, target int) int {
	lo, hi := 0, len(nums)-1
	ans := -1
	for lo <= hi {
		mid := lo + (hi-lo)/2
		if nums[mid] >= target {
			ans = mid
			hi = mid - 1
		} else {
			lo = mid + 1
		}
	}
	if ans != -1 && nums[ans] == target {
		return ans
	}
	return -1
}
```

:: tab Template 3 · exclusive bounds, `lo+1 < hi`
```go
func search(nums []int, target int) int {
	lo, hi := -1, len(nums)
	for lo+1 < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] >= target {
			hi = mid
		} else {
			lo = mid
		}
	}
	if hi < len(nums) && nums[hi] == target {
		return hi
	}
	return -1
}
```

All three versions ask the same question—“is `nums[mid] >= target`?”—and therefore locate the same first-true boundary. What changes is where each template stores that boundary while the search is running:

| Template | What remains true during the search | How it finishes | Boundary result |
| --- | --- | --- | --- |
| `lo < hi` | the boundary remains somewhere in `[lo, hi]` | `lo == hi` | `lo` |
| `lo <= hi` + `ans` | `ans` is the earliest true position seen so far | `lo > hi` | `ans` |
| `lo + 1 < hi` | `lo` is the false guard and `hi` is the true guard | `lo + 1 == hi` | `hi` |

The equality check after each search is separate from finding the boundary. A result equal to `n` or `-1` means that template found no true array position. Otherwise, the boundary points to the first value greater than or equal to the target, which still might be greater than the target rather than equal to it.

> [!TIP]
> Learn the invariant of one template well enough to derive its updates. Read the other two as alternative ways to store the same boundary, not as three unrelated binary-search tricks.

---

## 7. First and Last Occurrence: lower_bound vs upper_bound

**What we tweak:** back to calling `lowerBound` from section 3, but twice, with a different condition each time: `>= target` for the first call, `> target` for the second.

> **Problem ([LC 34](https://leetcode.com/problems/find-first-and-last-position-of-element-in-sorted-array/) — Find First and Last Position).** Return `[first, last]` indexes of `target` in a sorted array, or `[-1, -1]`.
>
> **Example:** `nums = [5,7,7,8,8,10]`, `target = 8` → `[3,4]`.

With duplicate values, "find the target" stops being one index and becomes two: where the run of copies starts, and where it ends. Both are boundaries of the `F F F T T T` shape from section 2, just with different predicates.

Say the array is `[5,7,7,8,8,8,10]` and the target is `8`. Ask "is `A[i] >= 8`?" at every position: `F F F T T T T`. The first `T` is index 3 — the first `8`. Now ask a slightly different question, "is `A[i] > 8`?": `F F F F F F T`. The first `T` is index 6 — one past the last `8`, since `10` is the first value that actually exceeds it. Subtract 1 and you're standing on the last `8`.

So both boundaries come from the same `lowerBound` you already have. Only the predicate changes:

```text
lower_bound(t) = first index with A[i] >= t     (predicate: A[i] >= t)
upper_bound(t) = first index with A[i] >  t      (predicate: A[i] >  t)
```

![Lower bound and upper bound as two boundaries on the same array](assets/binary-search/lower-upper-bound.svg)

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

```diff
- nums[i] >= target   // lower_bound: first index whose value reaches target
+ nums[i] >  target    // upper_bound: first index whose value exceeds target
```

Why Template 1 here specifically: `lowerBound` returns the boundary index directly, so calling it twice and combining the results is one clean expression. Template 2's version returns the same index, but you'd be unpacking an `ans` you already know can't be `-1` in valid cases; Template 3 needs its own `-1`/`n` sentinel pair set up before each call. Nothing stops you from using either — swap in Template 2's or Template 3's boundary function with the same predicates and `first`/`last` come out identical, since all three templates find the same boundary (section 6 shows exactly that) — Template 1 is just the least ceremony for composing two calls back to back.

The same `lowerBound`, with a different condition, also solves:

- **[LC 35](https://leetcode.com/problems/search-insert-position/) Search Insert Position**: `lowerBound(A[i] >= target)`. The answer is the insertion point.
- **[LC 278](https://leetcode.com/problems/first-bad-version/) First Bad Version**: `lowerBound(isBad(i))`. The versions are the array, and the API call is the condition.
- **[LC 744](https://leetcode.com/problems/find-smallest-letter-greater-than-target/) Smallest Letter Greater Than Target**: `upper_bound`, then wrap around to the start if you run off the end.
- **[LC 1283](https://leetcode.com/problems/find-the-smallest-divisor-given-a-threshold/) Smallest Divisor / [LC 1539](https://leetcode.com/problems/kth-missing-positive-number/) Kth Missing Positive**: the same `lowerBound` with a different condition.

---

## 8. Search Insert Position: What A Miss Leaves In `lo`

**What we tweak:** same `nums[i] >= target` boundary predicate as section 6, but now the boundary itself is the answer — no equality check needed, because a missing target's boundary is exactly where it would be inserted.

> **Problem ([LC 35](https://leetcode.com/problems/search-insert-position/) — Search Insert Position).** Return the target's index, or the index where it would be inserted.
>
> **Example:** `nums = [1,3,5,6]`, `target = 2` → `1` (belongs between `1` and `3`).

:: tab Template 1 · `lo < hi`
```go
func searchInsert(nums []int, target int) int {
	lo, hi := 0, len(nums)
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] >= target {
			hi = mid // mid could be the insertion point; keep it
		} else {
			lo = mid + 1 // mid is too small; insertion point is later
		}
	}
	return lo // lo and hi converged here — nothing left to check
}
```

:: tab Template 2 · `lo <= hi` + ans
```go
func searchInsert(nums []int, target int) int {
	lo, hi := 0, len(nums)-1
	ans := len(nums) // default: nothing satisfies, insert at the very end
	for lo <= hi {
		mid := lo + (hi-lo)/2
		if nums[mid] >= target {
			ans = mid    // record this candidate...
			hi = mid - 1 // ...then keep looking left for an earlier one
		} else {
			lo = mid + 1
		}
	}
	return ans
}
```

:: tab Template 3 · exclusive bounds, `lo+1 < hi`
```go
func searchInsert(nums []int, target int) int {
	lo, hi := -1, len(nums)
	for lo+1 < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] >= target {
			hi = mid // mid satisfies; pull the valid bound in
		} else {
			lo = mid // mid doesn't; pull the invalid bound in
		}
	}
	return hi // first index with nums[i] >= target, or len(nums)
}
```

**Template 1.** `lo` and `hi` converge on one index, and that index already is the insertion point — no adjustment, no separate check. This is the most direct of the three.

**Template 2.** The one change from section 4's version: `ans` starts at `len(nums)`, not `-1`. A `-1` sentinel means "nothing found," which is right for a yes/no search but wrong here — the insertion point still exists even when the target doesn't, and it defaults to the very end of the array.

> [!WARNING]
> Keep `ans := -1` out of habit here and a missing target near the start of the array silently returns the wrong index. Match the sentinel to what "not found" actually means for the problem, not to the template's usual default.

**Template 3.** `hi` starts at `len(nums)` — already the correct answer if nothing satisfies the predicate, since it's also what the loop returns when it never finds a smaller valid bound. `lo` and `hi` end adjacent, and `hi` always holds the boundary, so returning it needs no extra reasoning, same as Template 1's `lo`.

> [!TIP]
> Whichever template you use, verify it by hand on the smallest array that can miss in more than one spot — two elements, target before the first, between them, and past the last. `nums = [2, 5]` with `target = 3` (between) and `target = 9` (past the end) catches most sentinel and off-by-one mistakes.

---

## 9. Rotated Sorted Array: Find The Minimum

**What we tweak:** the input is now two sorted runs with one drop between them. The loop is Template 1 again, but the condition compares `nums[mid]` with `nums[hi]` to tell which run `mid` is in.

![A rotated sorted array is two sorted runs and one cliff](assets/binary-search/rotated-array.svg)

A rotated array like `[4,5,6,7,0,1,2]` drops in exactly one place. The minimum is right after the drop, and it is the only element smaller than the one before it.

> **Problem ([LC 153](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array/) — Find Minimum in Rotated Sorted Array).** Distinct values, return the minimum.
>
> **Example:** `nums = [3,4,5,1,2]` → `1`.

Pick any `mid`. Compare it to the last element, `nums[hi]`. On `[4,5,6,7,0,1,2]` with `mid` at index 2 (`nums[mid] = 6`) and `hi` at index 6 (`nums[hi] = 2`): `6 > 2`. That can only happen if `mid` is still in the high run — the run before the drop — because every value in the high run is bigger than every value in the low run, including the last one. So the drop, and the minimum, must be somewhere to the right of `mid`.

Now try `mid` at index 5 (`nums[mid] = 1`): `1 > 2`? No. So `mid` is in the low run already, and the minimum is at `mid` or to its left.

That single comparison is the predicate — `P(mid) = "is nums[mid] <= nums[hi]?"` — and it's `F F F F T T T` on this array (false while still in the high run, true from the low run onward), the same monotone shape as every earlier section. The predicate compares `mid` to the **right endpoint** `hi` specifically, because `nums[hi]` always belongs to the low run (or the array isn't rotated at all):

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

Can Templates 2 and 3 solve this too? Yes, but not by copying this predicate as-is: `nums[mid] <= nums[hi]` compares against `hi`, one of the search's own pointers, and Templates 2 and 3 move `hi` differently (a different starting value, a different shrink step), so the comparison would mean something different at each step. The fix is a **fixed** stand-in for `nums[hi]`: the array's actual last element, `nums[len(nums)-1]`. It never moves, and it works because it's always the largest value in the low run — the low run is a sorted array's tail rotated to the end, so its own last element is its maximum, exactly as `nums[hi]` was standing in for. Once the predicate is fixed instead of self-referential, it's an ordinary boundary search like every earlier section's:

:: tab Template 1 · `lo < hi`
```go
func findMin(nums []int) int {
	last := nums[len(nums)-1] // fixed stand-in for the moving nums[hi]
	lo, hi := 0, len(nums)-1
	for lo < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] > last {
			lo = mid + 1
		} else {
			hi = mid
		}
	}
	return nums[lo]
}
```

:: tab Template 2 · `lo <= hi` + ans
```go
func findMin(nums []int) int {
	last := nums[len(nums)-1]
	lo, hi := 0, len(nums)-1
	ans := len(nums) - 1 // nums[n-1] <= last is always true, so this is always valid
	for lo <= hi {
		mid := lo + (hi-lo)/2
		if nums[mid] <= last {
			ans = mid
			hi = mid - 1
		} else {
			lo = mid + 1
		}
	}
	return nums[ans]
}
```

:: tab Template 3 · exclusive bounds, `lo+1 < hi`
```go
func findMin(nums []int) int {
	last := nums[len(nums)-1]
	lo, hi := -1, len(nums)-1 // hi starts VALID: nums[n-1] <= last always holds
	for lo+1 < hi {
		mid := lo + (hi-lo)/2
		if nums[mid] <= last {
			hi = mid
		} else {
			lo = mid
		}
	}
	return nums[hi]
}
```

**Template 1.** Uses the moving `nums[hi]` directly — the version most people write first, and the one shown above it. No `last` variable needed, but it only works with this exact template's own bookkeeping.

**Template 2.** `ans` defaults to `len(nums)-1`, not `-1`: the predicate is guaranteed true at the array's own last index (`nums[n-1] <= last` trivially holds), so that index is always a safe starting answer, the same way section 8's `ans` defaulted to a real fallback instead of a not-found sentinel.

**Template 3.** `hi` starts at `len(nums)-1` instead of the usual `len(nums)` placeholder, because that index is already known to satisfy the predicate — it doesn't need to be an out-of-range sentinel here, only a valid starting anchor.

> [!TIP]
> Whenever a predicate compares `mid` to a pointer instead of a fixed value, check whether that pointer's role can be replaced by something fixed before assuming a different template needs different logic. Most of the time — as here — it can.

---

## 10. Search In A Rotated Array: Which Half Is Sorted

**What we tweak:** same rotated structure as section 9, but now there's a `target` to find, not just a minimum.

> **Problem ([LC 33](https://leetcode.com/problems/search-in-rotated-sorted-array/) — Search in Rotated Sorted Array).** Distinct values, return the index of `target` or `-1`.
>
> **Example:** `nums = [4,5,6,7,0,1,2]`, `target = 0` → `4`.

A rotated sorted array has not lost its sorted order; the order merely starts at the pivot instead of index `0`. Once `p` is known, pretend that `p` is the beginning of a normal sorted array. A virtual index `j` maps to the real index `(j+p)%n`:

```text
rotated array:   [4, 5, 6, 7, 0, 1, 2]    pivot p = 4
virtual index:    0  1  2  3  4  5  6
real index:       4  5  6  0  1  2  3
value seen:       0  1  2  4  5  6  7
```

> [!IMPORTANT]
> Keep the binary search itself in virtual coordinates. `lo`, `hi`, and `mid` move exactly as they would in an ordinary sorted array. Translate only when you touch `nums`: compute `real := (mid+p)%n`, then read `nums[real]`. If the answer must be an original array index, translate the final virtual position once more before returning it. The modulo changes how an index is looked up; it does not change the search logic.

Each template below reuses its pivot search from section 9, but returns the pivot index `p` instead of the value `nums[p]`. The second half is an ordinary boundary search. It computes `real := (mid+p)%n` only when it needs to compare the value at a virtual midpoint with the target.

:: tab Template 1 · `lo < hi`
```go
func searchRotated(nums []int, target int) int {
	n := len(nums)
	last := nums[n-1]
	lo, hi := 0, n-1
	for lo < hi { // section 9's pivot search, unchanged
		mid := lo + (hi-lo)/2
		if nums[mid] > last {
			lo = mid + 1
		} else {
			hi = mid
		}
	}
	p := lo // pivot index, not nums[lo]

	lo, hi = 0, n
	for lo < hi { // ordinary boundary search over the virtual order
		mid := lo + (hi-lo)/2
		real := (mid + p) % n
		if nums[real] >= target {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	if lo < n {
		real := (lo + p) % n
		if nums[real] == target {
			return real
		}
	}
	return -1
}
```

:: tab Template 2 · `lo <= hi` + ans
```go
func searchRotated(nums []int, target int) int {
	n := len(nums)
	last := nums[n-1]
	lo, hi := 0, n-1
	ans := n - 1
	for lo <= hi { // section 9's pivot search, unchanged
		mid := lo + (hi-lo)/2
		if nums[mid] <= last {
			ans = mid
			hi = mid - 1
		} else {
			lo = mid + 1
		}
	}
	p := ans // pivot index, not nums[ans]

	lo, hi = 0, n-1
	boundary := n // default: nothing in the virtual array reaches target
	for lo <= hi {
		mid := lo + (hi-lo)/2
		real := (mid + p) % n
		if nums[real] >= target {
			boundary = mid
			hi = mid - 1
		} else {
			lo = mid + 1
		}
	}
	if boundary < n {
		real := (boundary + p) % n
		if nums[real] == target {
			return real
		}
	}
	return -1
}
```

:: tab Template 3 · exclusive bounds, `lo+1 < hi`
```go
func searchRotated(nums []int, target int) int {
	n := len(nums)
	last := nums[n-1]
	lo, hi := -1, n-1
	for lo+1 < hi { // section 9's pivot search, unchanged
		mid := lo + (hi-lo)/2
		if nums[mid] <= last {
			hi = mid
		} else {
			lo = mid
		}
	}
	p := hi // pivot index, not nums[hi]

	lo, hi = -1, n
	for lo+1 < hi {
		mid := lo + (hi-lo)/2
		real := (mid + p) % n
		if nums[real] >= target {
			hi = mid
		} else {
			lo = mid
		}
	}
	if hi < n {
		real := (hi + p) % n
		if nums[real] == target {
			return real
		}
	}
	return -1
}
```

Each version keeps its usual result convention. Template 1 checks the boundary in `lo`; Template 2 uses `boundary = n` to mean that no value reached the target; Template 3 checks that its true guard `hi` is a real virtual position before mapping it back. None of this changes how the pointers move.

### One-pass search: use the sorted half

The pivot-first method restores one globally sorted view, which is why the three boundary templates work there. The pivot is not required, though. A rotated array contains only one break in order. When `mid` splits the current range, that break can be in at most one half, so the other half must be normally sorted. The one-pass method uses that local fact: check `mid` for equality, identify the sorted half, and keep it only if its value range contains the target. Otherwise, the other half is the only place where the target could still be.

This is ordinary exact-match binary search over the closed interval `[lo, hi]`, not Template 2. The shared `lo <= hi` loop is only a loop shape. Template 2 saves a true position in `ans` because that position may become the first true boundary; here a position is useful only when `nums[mid] == target`, and then we can return it immediately. After that equality check fails, `mid` is known not to be the answer. Whichever side we choose starts at `mid + 1` or ends at `mid - 1`, so no `ans` is needed and `mid` never remains in the search.

The range comparisons follow the same rule. If the left half is sorted, its remaining candidates run from `lo` through `mid-1`, so the target belongs there when `nums[lo] <= target && target < nums[mid]`. If the right half is sorted, its remaining candidates run from `mid+1` through `hi`, so the matching test is `nums[mid] < target && target <= nums[hi]`. Both tests exclude `mid`, whose equality was already checked, and include the outer endpoint, which is still a live candidate. The inequalities are mirror images, not two different conventions.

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

There is no fixed `F F F T T T` or `T T T F F F` predicate over the original indices here. Which half is trustworthy depends on the current `lo`, `mid`, and `hi`, and it may change after the range shrinks. That is why the first-true and last-true templates do not describe this loop. Its interval bookkeeping could be rewritten in another style, but doing so would not turn it into a boundary search; the missing piece is a fixed monotonic predicate. It is still binary search because every iteration proves that one half cannot contain the target and removes it. Both approaches are `O(log n)`; this version avoids the separate pivot search.

> [!TIP]
> This pattern is useful when the whole range is not monotonic but each iteration exposes one ordered or otherwise trustworthy half. First test the point you are about to discard, then identify the trustworthy side, and finally ask whether the target can lie inside it. The pointer updates should follow from that decision rather than from the surface shape of a memorized template.

> [!CAUTION]
> Duplicates can make the sorted-half test inconclusive. When `nums[lo] == nums[mid] == nums[hi]`, you cannot tell which side contains the rotation. [LC 81](https://leetcode.com/problems/search-in-rotated-sorted-array-ii/) and [LC 154](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array-ii/) handle it by dropping the duplicate ends and trying again, which makes the worst case `O(n)`.

The check has to come before the "which half is sorted" test, because `nums[lo] <= nums[mid]` is also true when the two are equal:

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

## 11. Peak And Mountain: No Target, Only Local Shape

**What we tweak:** there is no `target` any more. The condition compares `a[mid]` with its right neighbour `a[mid+1]`. If the array is still rising at `mid`, the peak is to the right.

![Peak finding by comparing a midpoint to its neighbour](assets/binary-search/mountain-peak.svg)

> **Problem ([LC 852](https://leetcode.com/problems/peak-index-in-a-mountain-array/) — Peak Index in a Mountain Array).** The array strictly rises then strictly falls; return the peak's index.
>
> **Example:** `arr = [0,2,1,0]` → `1`.

The condition is `P(x) = A[x] > A[x+1]`. It is false while the array is rising and true from the peak onward, so it is `F F F T T T`. The first true index is the peak.

Trace it on `[1,3,5,4,2]`. The peak is index 2 (value 5). At `mid = 1` (value 3): is `A[1] > A[2]`, i.e. `3 > 5`? No — still climbing, so the answer is `false`, and the peak is strictly to the right. At `mid = 3` (value 4): is `A[3] > A[4]`, i.e. `4 > 2`? Yes — already past the top, so the peak is at `mid` or to its left. Same false-then-true shape as every earlier section, just checking a neighbor instead of a fixed target.

The predicate reads `a[i+1]`, so it is defined only for real indices `0..n-2`. Each template keeps `mid` inside that safe range in its own way: Template 1 uses `n-1` as a possible final boundary, Template 2 searches the closed interval through `n-2`, and Template 3 uses `-1` and `n-1` as guards.

:: tab Template 1 · `lo < hi`
```go
func peakIndexInMountainArray(a []int) int {
	lo, hi := 0, len(a)-1
	for lo < hi {
		mid := lo + (hi-lo)/2 // mid < hi, so mid+1 is safe
		if a[mid] > a[mid+1] {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	return lo
}
```

:: tab Template 2 · `lo <= hi` + ans
```go
func peakIndexInMountainArray(a []int) int {
	lo, hi := 0, len(a)-2 // cond(i) reads a[i+1]
	ans := -1

	for lo <= hi {
		mid := lo + (hi-lo)/2
		if a[mid] > a[mid+1] {
			ans = mid
			hi = mid - 1
		} else {
			lo = mid + 1
		}
	}

	return ans
}
```

:: tab Template 3 · exclusive bounds, `lo+1 < hi`
```go
func peakIndexInMountainArray(a []int) int {
	lo, hi := -1, len(a)-1 // virtual false and true guards

	for lo+1 < hi {
		mid := lo + (hi-lo)/2 // lo < mid < hi, so mid+1 is safe
		if a[mid] > a[mid+1] {
			hi = mid
		} else {
			lo = mid
		}
	}

	return hi
}
```

All three functions find the same boundary. Template 1 carries it between `lo` and `hi`; Template 2 stores every true candidate in `ans` while looking farther left; Template 3 keeps a false guard on the rising side and a true guard on the falling side. The mountain guarantee ensures that a true position exists, so Template 2 cannot finish with `ans == -1`.

The same slope comparison also solves [LC 162](https://leetcode.com/problems/find-peak-element/), where the array need not be a single mountain. In that problem, `a[i] > a[i+1]` may change between true and false several times, so it is not a global first-true predicate. The usual `lo < hi` loop still works through a local existence argument: if the slope rises at `mid`, some peak lies to the right; if it falls, a peak exists at `mid` or to the left. That is binary search by a trustworthy direction, like the one-pass rotated-array search in section 10, rather than boundary search over a monotonic predicate.

Related problems:

- **[LC 1095](https://leetcode.com/problems/find-in-mountain-array/) Find in Mountain Array**: binary search for the peak, then binary search the rising half and the falling half separately.
- **[LC 1901](https://leetcode.com/problems/find-a-peak-element-ii/) Find a Peak Element II**: binary search on columns. In the middle column, find the largest value, then move toward whichever neighbouring column is larger. `O(m log n)`.
- **[LC 540](https://leetcode.com/problems/single-element-in-a-sorted-array/) Single Element in a Sorted Array**: elements come in pairs, and the condition checks whether the pair at `mid` is still intact, using `mid XOR 1` to find its partner. `O(log n)`.

---

## 12. Construct The Monotonicity: Transform The Array

**What we tweak:** the code is `lowerBound` again, but the condition is on `a[i] - i` instead of `a[i]`, because `a[i]` on its own doesn't give a false-then-true answer.

> **Problem (Magic Index / CTCI 8.3 — no LeetCode number; from *Cracking the Coding Interview*).** Given a sorted array `A` of **distinct** integers, return the smallest index `i` with `A[i] == i`, or `-1`.
>
> **Example:** `A = [-1, 0, 2, 4, 5]` → `2` (`A[2] == 2`).

Checking `A[i]` alone doesn't work: on `A = [-1, 0, 2, 4, 5]`, the condition "is `A[i] >= i`?" gives `F F T T T`, which looks fine here, but nothing about `A[i] >= target` was ever guaranteed monotone in `i` for an *arbitrary* `A` — it happened to work on this array by luck, not by proof, and index 2 (`A[2]=2`) is where it flips.

Look at what actually moves in a predictable direction: the gap `A[i] - i`. On this array it's `-2, -2, 0, 1, 1` — never decreasing, because each step `A` grows by at least 1 (distinct ascending integers) while `i` grows by exactly 1, so the gap can only hold steady or widen. A magic index is exactly where that gap first reaches `0`. So "is `A[i] - i >= 0`?" is the real `F F F T T T` predicate, and we binary search for its first true.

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

Written with Template 1 out of habit more than necessity — the predicate is what makes this problem work, not the template carrying it. Templates 2 and 3 find the same index from the same `a[i]-i >= 0` predicate with no change to the reasoning above; only this section's specific code would need retyping.

When the input doesn't give a false-then-true answer directly, look for a value computed from it that does: a difference, a prefix sum, a count, a parity, or a ratio. Sections 12 and 13 use feasibility checks and counts in the same way.

---

## 13. Binary Search On The Answer: The Feasibility Predicate

**What we tweak:** `lo` and `hi` are no longer indices. They are the smallest and largest possible answers, and `cond(mid)` runs an `O(n)` check over the array to see whether `mid` works. Interviews use this form often.

![Binary search on the answer using a feasibility predicate](assets/binary-search/answer-space-feasibility.svg)

> **Problem ([LC 1011](https://leetcode.com/problems/capacity-to-ship-packages-within-d-days/) — Capacity To Ship Packages Within D Days).** Ship packages in order; choose the **smallest** ship capacity so everything ships within `days`.
>
> **Example:** `weights = [1,2,3]`, `days = 2` → `3`.

The `weights` array isn't sorted, and we never search it. We search the capacity instead: `feasible(cap)` asks "can everything ship within `days` at this capacity?" A bigger ship never makes it harder, so `feasible` is `F F F T T T`.

Try `weights = [1,2,3]`, `days = 2` by hand. At `cap = 2`: day 1 takes the `1`, then tries to add `2` — `1+2=3 > 2`, so day 1 stops at just `1`. Day 2 takes `2`, then tries to add `3` — `2+3=5 > 2`, stops at `2`. Day 3 takes `3` alone. That's 3 days, more than the 2 allowed: `feasible(2) = false`. At `cap = 3`: day 1 takes `1` then `2` (`1+2=3 <= 3`), day 2 takes `3`. That's 2 days: `feasible(3) = true`. The flip from false to true at `cap = 3` is exactly the boundary `lowerBound` finds. The problem itself gives the bounds to search between:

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

> [!TIP]
> Instead of the boolean `feasible(cap)`, define `daysNeeded(cap)`, which never increases as `cap` grows. The answer is the smallest `cap` with `daysNeeded(cap) <= days`. The search is the same; the condition becomes `F(cap) <= days`:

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

This is Template 1's loop again — only the search space changed, from array indices to possible capacities. Templates 2 and 3 would find the same capacity; the code above is representative, not the only valid shape.

Two details to get right:

- **Direction of the answer.** "Smallest capacity / speed / sum" is a lower_bound on an `F...T` condition. "Largest min-gap / sweetness / candies" is the opposite, the *last* true, covered in section 17. Use the upper mid there so `lo = mid` can't loop forever.
- **Real-valued answers** (LC 774) replace the integer step with a fixed number of iterations or an epsilon: `for hi - lo > 1e-6`.

---

## 14. Binary Search On A Value Range: Unsorted Input, Counting Predicate

**What we tweak:** `lo` and `hi` are values again, and the condition counts how many elements are `<= mid`. That count only grows as `mid` grows, even when the array is unsorted.

> **Problem ([LC 287](https://leetcode.com/problems/find-the-duplicate-number/) — Find the Duplicate Number).** `n+1` integers in `[1..n]`, exactly one value repeats. Find it without modifying the array, in `O(1)` space.
>
> **Example:** `nums = [1,3,4,2,3]` → `3`.

The array is unsorted, so we search the value range `[1..n]`. The predicate `countLessEqual(mid) > mid` is the pigeonhole signal: `[1..mid]` only has `mid` distinct slots, so if more than `mid` of the numbers fall into it, one of them has to be a repeat sitting inside that range.

Trace it on `nums = [1,3,4,2,3]` (`n=4`, values in `1..4`, `3` repeats). At `mid = 2`: values `<= 2` are `1` and `2`, count `2`. Is `2 > 2`? No — `[1..2]` has exactly enough room, no pigeonhole violation yet. At `mid = 3`: values `<= 3` are `1, 3, 2, 3`, count `4`. Is `4 > 3`? Yes — `[1..3]` has only 3 slots but 4 values landed in it, so the duplicate is in there. The flip from false to true between `mid=2` and `mid=3` finds it.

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

> **Problem ([LC 378](https://leetcode.com/problems/kth-smallest-element-in-a-sorted-matrix/) — Kth Smallest Element in a Sorted Matrix).** Rows and columns sorted ascending; return the kth smallest value.
>
> **Example:** `matrix = [[1,5,9],[10,11,13],[12,13,15]]`, `k = 8` → `13`.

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

The answer is always a real matrix element, even though `mid` may not be: the boundary value `lo` is the smallest `x` with `countLE(x) >= k`, which is exactly the kth smallest. Both functions above are Template 1 on a value range instead of an index range; templates 2 and 3 apply the same way. The same counting idea, with a different `countLE`, solves:

- **LC 668 Kth Smallest in a Multiplication Table**: `countLE(x) = sum_i min(x/i, n)`.
- **LC 719 Find K-th Smallest Pair Distance**: search the distance; `countLE(d)` uses a sliding window.
- **LC 1201 Ugly Number III**: `countLE(x)` uses inclusion–exclusion over the LCMs.
- **LC 4 Median of Two Sorted Arrays**: can also be solved by counting, but the partition method in section 16.2 is cleaner.

---

## 15. Two dimensions: first identify the ordering

A matrix does not create a new kind of binary search. It hides one-dimensional order behind row and column coordinates. Before choosing an algorithm, ask two things: **what ordering does the matrix guarantee, and what is the problem asking us to find?**

For exact target lookup, the ordering guarantee gives the available elimination rule:

| Matrix guarantee | What the guarantee lets us do | Target-search cost |
| --- | --- | --- |
| No ordering | Nothing can be ruled out without inspection | `O(rows*cols)` scan |
| Every row sorted | Binary-search each row independently | `O(rows log cols)` |
| Every column sorted | Binary-search each column independently | `O(cols log rows)` |
| Rows chained into one global order | Flatten the matrix into one virtual sorted array | `O(log(rows*cols))` |
| Every row and every column sorted | Remove one row or column from a corner | `O(rows+cols)` staircase |

Rows being sorted is not enough to flatten the matrix. For example:

```text
1  4  7
2  5  8
3  6  9
```

Each row and column is sorted, but row-major order is `1,4,7,2,5,8,3,6,9`, which is not sorted. Flattening works only when the last value of one row is no greater than the first value of the next.

### One sorted line laid out as a matrix

> **Problem ([LC 74](https://leetcode.com/problems/search-a-2d-matrix/) — Search a 2D Matrix).** Each row is sorted, and every row begins after the previous row ends. Return whether `target` exists.
>
> **Example:** `matrix = [[1,3,5,7],[10,11,16,20],[23,30,34,60]]`, `target = 3` → `true`.

Under this stronger guarantee, the matrix is one sorted array displayed in rows:

```text
matrix:    [1, 3, 5, 7]
           [10,11,16,20]
           [23,30,34,60]

virtual:    1, 3, 5, 7, 10, 11, 16, 20, 23, 30, 34, 60
index:      0  1  2  3   4   5   6   7   8   9  10  11
```

For a matrix with `cols` columns, every block of `cols` virtual positions belongs to one row. Integer division finds the block, and the remainder finds the position inside it:

```text
row = index / cols
col = index % cols
```

The binary search itself remains one-dimensional. `lo`, `hi`, and `mid` are virtual indices; only the lookup translates `mid` into `(row, col)`.

```go
func searchMatrix(m [][]int, target int) bool {
	if len(m) == 0 || len(m[0]) == 0 {
		return false
	}

	rows, cols := len(m), len(m[0])
	lo, hi := 0, rows*cols-1

	for lo <= hi {
		mid := lo + (hi-lo)/2
		row, col := mid/cols, mid%cols
		value := m[row][col]

		switch {
		case value == target:
			return true
		case value < target:
			lo = mid + 1
		default:
			hi = mid - 1
		}
	}

	return false
}
```

This is the classic exact-match search from section 6. The matrix changes only the lookup. The formula assumes a non-empty rectangular matrix; a ragged matrix does not have one fixed `cols` value and should be searched row by row instead.

### Rows sorted, but not globally chained

If every row is sorted but the rows overlap in value, there is no single global order. A target smaller than the end of one row may still occur in several later rows, so one flattened midpoint cannot discard half the matrix.

The safe approach is to binary-search every row whose endpoints can contain the target. Empty rows and rows with `target < row[0]` or `target > row[len(row)-1]` can be skipped. This costs `O(rows log cols)` for a rectangular matrix and also works for ragged rows. If only columns are sorted, apply the same idea vertically for `O(cols log rows)`.

> [!IMPORTANT]
> A two-dimensional container does not justify a two-dimensional binary search. You need an ordering that turns one comparison into a provably safe region elimination.

### Rows and columns sorted: staircase search

> **Problem ([LC 240](https://leetcode.com/problems/search-a-2d-matrix-ii/) — Search a 2D Matrix II).** Every row and every column is sorted, but the rows are not globally chained. Return whether `target` exists.
>
> **Example:** `matrix = [[1,4,7],[2,5,8],[3,6,9]]`, `target = 6` → `true`.

There is no globally sorted line to binary-search, but the top-right corner of the remaining matrix has a useful double role: it is the largest value in its row and the smallest value in its column. That makes either a whole row or a whole column disposable after one comparison.

At position `(r,c)`:

- If `m[r][c] > target`, every value below it in column `c` is at least as large, so that column cannot contain the target. Move left with `c--`.
- If `m[r][c] < target`, every value to its left in row `r` is no greater than the current value and is therefore also too small. Discard that row and move down with `r++`.

Trace target `6` through the example:

```text
1  4  7  ← start: 7 > 6, discard this column
2  5  8
3  6  9

1  4     ← 4 < 6, discard this row
2  5     ← 5 < 6, discard this row
3  6     ← found
```

![Staircase search on a row-and-column sorted matrix](assets/binary-search/matrix-staircase.svg)

```go
func searchMatrixII(m [][]int, target int) bool {
	if len(m) == 0 || len(m[0]) == 0 {
		return false
	}

	r, c := 0, len(m[0])-1
	for r < len(m) && c >= 0 {
		switch {
		case m[r][c] == target:
			return true
		case m[r][c] > target:
			c-- // everything below is too large; discard the column
		default:
			r++ // everything to the left is too small; discard the row
		}
	}

	return false
}
```

Every move removes one row or one column from the remaining rectangle, so the path contains at most `rows+cols-1` inspected cells. Starting at the bottom-left is the mirror version: move right when the value is too small and up when it is too large.

The staircase is not one of the three binary-search templates because it does not halve a one-dimensional interval. It belongs here because it uses the same habit of thought: find a comparison that safely eliminates a large region. LC 1428, *Leftmost Column with at Least a One*, uses the same walk but remembers the leftmost successful column.

### Ranked values: search the value, not a cell

A different family asks for the kth-smallest value or the median rather than the location of a target. Here the searchable order may come from the value range instead of the matrix layout. Define:

```text
countLE(x) = number of matrix values <= x
```

As `x` grows, `countLE(x)` never decreases, even if the matrix itself is unsorted. Therefore `countLE(x) >= k` is a false-to-true predicate, and the kth-smallest value is its first true boundary. The matrix's ordering determines only how quickly we can count:

| Matrix guarantee | Cost of `countLE(x)` |
| --- | --- |
| No ordering | Scan every cell: `O(rows*cols)` |
| Every row sorted | `upper_bound(x)` in each row: `O(rows log cols)` |
| Every column sorted | `upper_bound(x)` in each column: `O(cols log rows)` |
| Every row and column sorted | Staircase count: `O(rows+cols)` |
| Globally row-major sorted | The kth value is the virtual element at index `k-1` |

Section 14 develops this value-range search for LC 378. The useful distinction is that an unsorted matrix cannot support binary search for a target's location, but it can still support binary search over possible answer values when a monotonic counting or feasibility predicate exists.

### What an unsorted matrix does and does not allow

For exact membership in an arbitrary unsorted matrix, no comparison can safely discard an unseen region, so the worst-case search is `O(rows*cols)`. Binary search becomes possible only when the problem supplies another form of direction: a monotonic value predicate such as `countLE`, a local slope such as the two-dimensional peak search in section 11, or a feasibility condition over some separate answer range.

> [!TIP]
> Do not start with “How do I binary-search this matrix?” Start with “What does one comparison let me eliminate?” If the answer is half a virtual sorted line, flatten it. If it is one row or column, walk a staircase. If it is no location at all but a range of possible values, search that value range. If nothing can be eliminated safely, scan the matrix.

---

## 16. Binary Search Inside Another Algorithm

**What we tweak:** binary search is now one step inside a bigger algorithm. It replaces a linear scan in that algorithm, which turns an `O(n)` step into `O(log n)`.

### 15.1 BS + DP: Longest Increasing Subsequence in `O(n log n)`

![Longest Increasing Subsequence: tails holds the smallest end of each run length, and lowerBound finds where each new value goes](assets/binary-search/lis-tails-lower-bound.svg)

> **Problem ([LC 300](https://leetcode.com/problems/longest-increasing-subsequence/) — Longest Increasing Subsequence).** Return the length of the longest strictly increasing subsequence.
>
> **Example:** `nums = [1,2,7,8,3,4,5,9,0]` → `6`.

The `O(n^2)` DP tries every previous index as a predecessor for each new value — that's the linear scan we're about to replace. Keep less information instead: `tails[i]`, the *smallest* value that can end an increasing subsequence of length `i+1`. Smallest is what matters, because a run ending smaller always has at least as much room to extend as one ending bigger. `tails` is always sorted (a longer run's smallest ending value can't be smaller than a shorter run's), so finding where a new value slots in is `lowerBound`, not a scan.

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

The final `tails` is `[0,2,3,4,5,9]`. That isn't a real subsequence, but its length, `6`, is the answer. `sort.Search` is Go's standard-library Template 1; nothing new to write.

**LC 354 Russian Doll Envelopes** is the same algorithm after sorting by width ascending and height descending. **LC 646 Maximum Length of Pair Chain** is a related problem solved by sorting and a greedy scan.

### 15.2 Partition Split: Median Of Two Sorted Arrays

![Median of Two Sorted Arrays: the median is a boundary in the merged order, and taking i elements from a forces j = half - i from b, so one number i fixes both cuts](assets/binary-search/median-cut-position.svg)

> **Problem ([LC 4](https://leetcode.com/problems/median-of-two-sorted-arrays/) — Median of Two Sorted Arrays).** Two sorted arrays, find the combined median in `O(log min(m, n))`.
>
> **Example:** `a = [1,3,8]`, `b = [2,7,10,11]` → `7.0`.

The median is a boundary in the merged order. Merge the two arrays and cut the result in the middle:

```text
a = [1, 3, 8]
b = [2, 7, 10, 11]

merged = [1, 2, 3, 7 | 8, 10, 11]
```

The left side gets `half = (m + n + 1) / 2` elements, one extra when the total is odd. The median comes from the two values next to the boundary:

```text
odd total:   median = maxLeft
even total:  median = (maxLeft + minRight) / 2
```

Merging costs `O(m + n)` and builds far more than the answer needs. So the goal is to find this boundary without building the merged array.

**Search a cut position, not values.** We do not binary-search the values in `a`. We search how many elements of `a` go on the left half. Call that number `i`. The left half holds `half` elements in total, so taking `i` from `a` forces `j` from `b`:

```go
j := half - i
```

Choosing `i` fixes both cuts, so there is one unknown, with `m + 1` choices: `i` in `0..m`. For `i = 2`:

```text
a = [1, 3 | 8]         aL = 3    aR = 8
b = [2, 7 | 10, 11]    bL = 7    bR = 10
```

`aL` and `aR` are the values on either side of `a`'s cut, and `bL` and `bR` are the same for `b`. A cut at the very front has no left value, so use `-∞`. A cut at the very end has no right value, so use `+∞`.

**When is a cut correct?** Every value on the left must be `<=` every value on the right. Each array is sorted, so `aL <= aR` and `bL <= bR` already hold. Only the two comparisons across arrays are left:

```text
aL <= bR
bL <= aR
```

When both hold, the cut matches the merged boundary and the median can be read from `max(aL, bL)` and `min(aR, bR)`. In the example, `3 <= 10` and `7 <= 8`, so the cut is `7 | 8`, the same boundary the merge produced.

**A wrong cut says which way to move.** Try `i = 1`, so `j = 3`:

```text
a = [1 | 3, 8]
b = [2, 7, 10 | 11]        bL = 10    aR = 3
```

The left half holds `10` from `b` and leaves the smaller `3` on the right. It cannot be the four smallest values. We took too few from `a`, so `a`'s cut must move right.

Now try `i = 3`, so `j = 1`:

```text
a = [1, 3, 8 | ]
b = [2 | 7, 10, 11]        aL = 8    bR = 7
```

Now `8` is on the left and the smaller `7` is on the right. We took too many from `a`, so `a`'s cut must move left.

As `i` grows, the cut goes from too few, to balanced, to too many, always in that order:

![Every cut i = 0 to 3 for the example: i = 0 and 1 take too few from a, i = 2 is balanced, i = 3 takes too many](assets/binary-search/median-too-few-too-many.svg)

**Turn the choice of `i` into a yes/no question.** Define:

```text
P(i) = bL <= aR        for i in 0..m,  with j = half - i
```

- `P(i)` false: we took too few from `a`.
- `P(i)` true: we took at least enough from `a`. It may be too many.

`P` changes only once. As `i` grows, `a`'s cut moves right, so `aR` only rises. `b`'s cut moves left, so `bL` only falls. Once `bL <= aR` is true, it stays true. On the example (`half = 4`):

```text
i            0    1    2    3
bL <= aR     F    F    T    T      P(i)
aL <= bR     T    T    T    F      the other check
valid                   ok
```

`P` is a run of no's followed by a run of yes's, the shape from section 1. So we search for the first `i` where `P(i)` is true. That is Template 1 over `i` in `[0, m]`. The first true always exists, because `P(m)` is true when `aR = +∞`.

The full check, `bL <= aR` and `aL <= bR` together, is not the searchable predicate. Its shape is `F T F`, with a run of trues in the middle, and Template 1 only handles `F…F T…T`. So we search `P` alone.

**Why the first true is enough.** The first true `i` is the exact point where we have taken enough from `a` and not yet too much. Any later true `i` may be too many: at `i = 3`, `P` is true but `aL <= bR` fails (`8 <= 7`). At the first true `i`, both checks hold:

- `bL <= aR` is `P(i)` itself.
- `aL <= bR` holds because either `i = 0`, where `aL = -∞`, or `P(i-1)` was false. A false `P(i-1)` means `b[j] > a[i-1]`, and those two values are exactly `bR` and `aL` at `i`. So `aL < bR`.

That proof needs `P` to use `<=`. Its false side is then a strict `>`, which gives `aL < bR`. It also keeps duplicates safe: equal values may sit on either side of the cut.

![P(i) is false, false, true, true; the first true i is a valid cut because P(i-1) was false, and binary search on i finds it in two steps](assets/binary-search/median-partition.svg)

**Search the shorter array.** With `m <= n`, every `i` in `[0, m]` keeps `j = half - i` inside `[0, n]`. It also makes the search `O(log min(m, n))`.

```go
func findMedianSortedArrays(a, b []int) float64 {
	if len(a) > len(b) {
		a, b = b, a
	}
	m, n := len(a), len(b)
	half := (m + n + 1) / 2

	// First i in [0, m] where P(i) = bL <= aR.
	lo, hi := 0, m
	for lo < hi {
		i := lo + (hi-lo)/2
		_, aR := edges(a, i)
		bL, _ := edges(b, half-i)
		if bL <= aR {
			hi = i
		} else {
			lo = i + 1
		}
	}

	i, j := lo, half-lo
	aL, aR := edges(a, i)
	bL, bR := edges(b, j)
	leftMax := max(aL, bL)

	if (m+n)%2 == 1 {
		return float64(leftMax)
	}
	return float64(leftMax+min(aR, bR)) / 2
}

// edges returns the values just left and right of a cut, using -inf and +inf at the ends.
func edges(a []int, cut int) (left, right int) {
	left, right = math.MinInt, math.MaxInt

	if cut > 0 {
		left = a[cut-1]
	}
	if cut < len(a) {
		right = a[cut]
	}

	return left, right
}
```

The loop is Template 1 with `P` inside it. After it, `lo` is the first true `i`, and the remaining lines read the median from the four values around that cut. The code never tests `aL <= bR`, because the first true `i` guarantees it.

Trace on the example (`m = 3`, `n = 4`, `half = 4`):

```text
lo=0 hi=3   i=1  j=3   bL=10  aR=3    P false   lo = 2
lo=2 hi=3   i=2  j=2   bL=7   aR=8    P true    hi = 2
lo=2 hi=2   stop, i = 2, j = 2

aL=3 aR=8 bL=7 bR=10   total is odd   median = max(3, 7) = 7.0
```

The merged array was only a way to see one boundary. Two ideas replaced it. The count rule `i + j = half` removed one variable, and the yes/no question `P(i)` flips only once, so binary search can find where.

> [!TIP]
> This is a reusable **coupled-partition search**. If two ordered sources must contribute exactly `k` items, choose `i` from one and let the other contribute `k-i`. When a few boundary values can validate the split, and the check on `i` flips only once, binary-search `i`. The median uses `k = (m+n+1)/2`; kth-element selection and parallel merge boundaries use the same idea.

### 15.3 Binary Search On A Tree

Binary search is the defining operation of a BST: go left when the target is smaller, right otherwise. It is the same monotone decision, following pointers instead of indexes — no `lo`, `hi`, or `mid` at all, so none of Templates 1–3 apply; the tree's shape does the halving instead of arithmetic.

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

## 17. The Bug Checklist: Why Binary Search Breaks

**What we tweak:** the only new code is the upper mid, `lo + (hi-lo+1)/2`, shown on LC 69 below. The rest of the section is a list of mistakes to check before you say you're done. Binary search is easy to get wrong under time pressure, and most bugs are one of these.

| Symptom | Cause | Fix |
| --- | --- | --- |
| Wrong answer on huge inputs | `mid = (lo+hi)/2` overflows | `mid = lo + (hi-lo)/2` |
| Infinite loop | `lo = mid` with a **lower** mid | use the **upper** mid `lo + (hi-lo+1)/2` whenever a branch does `lo = mid` (derived in section 3) |
| Off-by-one in the result | unsure whether to return `lo`, `hi`, `lo-1` | hand-run a **2-element** array; or use Template 2's `ans` |
| Misses the insertion-at-end case | `hi = n-1` when `n` is reachable | initialize `hi = n` for insertion-style answers |
| Closed-interval loop never ends | `hi = mid` in a `lo <= hi` loop | in the closed form move past mid: `hi = mid - 1` / `lo = mid + 1` |

Here is an example of the upper-mid rule. Finding the last true (`T T T F F F`) is the reverse of everything above, and it is where `lo = mid` shows up:

> **Problem ([LC 69](https://leetcode.com/problems/sqrtx/) — Sqrt(x)).** Return `floor(sqrt(x))` — the largest `r` with `r*r <= x`.
>
> **Example:** `x = 8` → `2` (since `2*2=4<=8` but `3*3=9>8`).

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

Trace `x = 8` once the window has shrunk to `lo=2, hi=3`. With the ordinary **lower** mid: `mid = 2 + (3-2)/2 = 2`. `2*2=4<=8` is true, so `lo = mid = 2` — but `lo` was already `2`. Nothing moved, `hi` is still `3`, and the next iteration computes the exact same `mid` again. Forever. With the **upper** mid: `mid = 2 + (3-2+1)/2 = 3`. `3*3=9<=8` is false, so `hi = mid - 1 = 2`. Now `lo=2, hi=2`, the loop ends, and `2` is returned.

> [!WARNING]
> Pick the mid to match the assignment: `hi = mid` pairs with the lower mid; `lo = mid` pairs with the upper mid.

This is section 3's `lastTrue`, not `lowerBound` — the last-true mirror, not the first-true search this note otherwise defaults to. Template 2 solves it too, without needing an upper mid at all: track `ans = mid` on the true branch and move `hi = mid - 1`, the same closed-interval shape as its usual form, since `ans` already remembers the best candidate without ever needing `lo` or `hi` to land exactly on it. Template 3's `lastTrue` (section 5) also solves it directly, with the same `lo = mid` / `hi = mid` assignments and no `±1` at all. The upper-mid version here is shown because it's what you'd default to if you only know Template 1 — worth recognizing as the riskiest of the three ways to get a last-true answer.

(LC 367 Valid Perfect Square and LC 441 Arranging Coins are the same last-true shape.)

---

## 18. Decision Summary

| If the problem says... | Think... | Section |
| --- | --- | --- |
| sorted array, find a value | exact match, or lower_bound + check | 6, 7 |
| first / last / count of a duplicate target | lower_bound vs upper_bound (`>=` vs `>`) | 7 |
| "insert position" / "smallest index such that" | lower_bound; the boundary *is* the answer | 7, 8 |
| rotated / shifted sorted array, find the minimum | boundary predicate `A[mid] <= A[hi]` (or a fixed stand-in) | 9 |
| rotated / shifted sorted array, find a target | find which half is sorted, then recurse the half | 10 |
| peak, mountain, "any local max", no target | predicate on the slope `A[mid] vs A[mid+1]` | 11 |
| array not monotone for the question | binary search a transform (`A[i]-i`, prefix, parity) | 12 |
| "minimum largest / smallest speed / max min-gap" | binary search the **answer** + greedy `feasible(x)` | 13 |
| unsorted, "kth smallest", "the duplicate" | binary search the **value**, predicate is `countLE` | 14 |
| 2D, globally sorted | flatten to one virtual index | 15 |
| 2D, only rows or only columns sorted | binary-search each ordered row or column independently | 15 |
| 2D, rows **and** columns sorted | staircase from a corner, `O(m+n)` | 15 |
| 2D, kth or median value | search the value range with `countLE(x)` | 14, 15 |
| 2D, unsorted exact lookup | no safe elimination; scan every cell | 15 |
| longest increasing subsequence in `n log n` | maintain sorted `tails`, lower_bound each value | 16.1 |
| median / kth across two sorted arrays | binary search the **partition** | 16.2 |
| "find the **last** x that works" | upper-mid form, `lo = mid` | 3, 17 |
| you keep mixing up `mid + 1` and `mid - 1` | exclusive-bounds Template 3 (`lo + 1 < hi`) | 5 |

Work out which case you have first, and the solution follows from it. You shouldn't need to remember problem numbers.

---

## 19. Problem Index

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
