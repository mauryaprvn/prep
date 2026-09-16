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

> [!IMPORTANT]
> Binary search works when, for every `x` in `S`, `P(x)` being true means `P(y)` is true for every `y > x`. Put the other way: if `P(x)` is false, `P(y)` is false for every `y < x`.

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

## 3. Template 1 — Find The First True: The `lo < hi` Loop

**What we tweak:** we write the actual loop now. It runs while `lo < hi`. When the condition is true, we keep `mid` (`hi = mid`). When it's false, we drop `mid` (`lo = mid + 1`). Learn this template first. Every other template in this note is a variation of it.

Here's the goal in plain words. You have a row of answers to a yes/no question. They look like `F F F T T T`: some false, then some true. You want to find the very first true one. That's the whole problem.

Here's the code:

```go
// lowerBound returns the smallest x in [lo, hi] with cond(x) == true.
// If no such x exists, it returns hi (the exclusive end you initialized).
func lowerBound(lo, hi int, cond func(int) bool) int {
	for lo < hi {
		mid := lo + (hi-lo)/2 // rounds down
		if cond(mid) {
			hi = mid // mid could be the answer, so keep it
		} else {
			lo = mid + 1 // mid is too early, so drop it
		}
	}
	return lo
}
```

![Why the lower_bound template keeps mid and discards a half](assets/binary-search/template-half-elimination.svg)

Let's go through it slowly.

`mid := lo + (hi-lo)/2` finds the middle of the current window. Integer division always rounds down, so `mid` sits at the center or just left of it.

Then we ask one question: is `cond(mid)` true or false?

If it's **true**, `mid` might be the very first true value. We can't throw it away. But we already know nothing to the right of `mid` needs checking. We found a true there, and we only care about the *first* true, so anything further right doesn't matter. So we shrink the window down to `[lo, mid]` by setting `hi = mid`.

If it's **false**, `mid` is too early. It can't be the answer, and neither can anything before it, because false stays false right up until the flip to true. So we shrink the window down to `[mid+1, hi]` by setting `lo = mid + 1`.

Either way, the window gets smaller. Eventually `lo` and `hi` land on the same number, and that number is your answer.

### Watching it work on the smallest case

The best way to trust this loop is to run it by hand on the tiniest window possible: two numbers left.

Say `lo = 3` and `hi = 4`. Two candidates: 3 and 4.

```text
mid = 3 + (4 - 3) / 2 = 3
```

`mid` lands on 3, not 4. Rounding down always favors the left side.

**If `cond(3)` is true:** we keep `mid`, so `hi = mid = 3`. The window is now just `[3]`. The 4 is gone.

**If `cond(3)` is false:** we drop `mid`, so `lo = mid + 1 = 4`. The window is now just `[4]`. The 3 is gone.

Either way, two candidates became one. And that's the whole trick: **every step removes at least one candidate.** The window can never stay the same size, so it always shrinks down to a single number. That's when `lo == hi`, and the loop stops.

Could `lo` accidentally jump past `hi`? No. `hi = mid` never drops below `lo` (mid is always `>= lo`). And `lo = mid + 1` never climbs above `hi` (mid is always `< hi`, so `mid + 1 <= hi`). The two pointers walk toward each other and meet. They never cross.

So the whole idea fits in one sentence: **the answer always sits somewhere between `lo` and `hi`. Every step proves one candidate can't be the answer and removes it. When only one candidate is left, that's the answer.**

### Why we round down, specifically

You might ask: why round down instead of up? Try it the other way and watch it fail.

Same window, `lo = 3, hi = 4`, but round up this time:

```text
mid = 3 + (4 - 3 + 1) / 2 = 4
```

Now `mid` equals `hi`. If `cond(4)` is true, we'd do `hi = mid`, which sets `hi = 4`. But `hi` was already 4. Nothing moved. The window is still `[3, 4]`. Next loop, the exact same thing happens again. Forever.

The rule: whichever pointer you plan to move onto `mid`, round `mid` away from that pointer's current position. We move `hi` onto `mid` (`hi = mid`), so we round `mid` down, toward `lo`. That guarantees `mid` never equals `hi`, so `hi = mid` always makes `hi` smaller.

### The mirror version: last true instead of first true

Sometimes you don't want the first true. You want the *last* one. Picture the opposite pattern: `T T T F F F`. You want the rightmost T.

Flip every piece:

```go
// lastTrue returns the largest x in [lo, hi] with cond(x) == true.
// Precondition: cond(lo) is true.
func lastTrue(lo, hi int, cond func(int) bool) int {
	for lo < hi {
		mid := lo + (hi-lo+1)/2 // rounds up this time
		if cond(mid) {
			lo = mid // keep mid on the lo side
		} else {
			hi = mid - 1 // drop mid
		}
	}
	return lo
}
```

Three things changed, and they all changed as one package:

- `mid` now rounds **up** instead of down.
- On true, we write `lo = mid` instead of `hi = mid`.
- On false, we write `hi = mid - 1` instead of `lo = mid + 1`.

Why must all three change together? Because now `lo` is the pointer that lands on `mid`. If we kept rounding down, `mid` could equal `lo`, and `lo = mid` would do nothing. Same infinite loop as before, just on the other side.

![Why the rounding of mid and the pointer that keeps mid are one choice](assets/binary-search/mid-rounding-pairing.svg)

How do you know which one you need, first true or last true? Look at your condition, not the wording of the problem:

- If the condition turns true once a value is **big enough** (like `nums[mid] >= target`), the pattern is `F F F T T T`. Use `lowerBound`.
- If the condition stays true while a value is **small enough** (like `nums[mid] <= target`, or `mid*mid <= x`), the pattern is `T T T F F F`. Use `lastTrue`. Section 16 does exactly this for `Sqrt(x)`.

### Four ways this loop breaks

Get one detail wrong here, and it fails in one of these four ways.

1. **Round up, but still write `hi = mid` on true.** At `lo=3, hi=4`, `mid` becomes 4, same as `hi`. `hi = mid` does nothing. Infinite loop.
2. **Round down, but write `lo = mid` on false.** At `lo=3, hi=4`, `mid` becomes 3, same as `lo`. `lo = mid` does nothing. Infinite loop.
3. **Write `hi = mid - 1` on true.** This throws `mid` out of the window even though it might be the first true. If it really was, you just deleted the answer.
4. **Write `lo = mid + 1` on true.** Now both branches do the same thing. `lo` marches all the way to `hi` no matter what the condition says, and the function returns `hi` while ignoring the condition entirely.

Same arithmetic gives the other two boundaries:

```text
first true  =  lowerBound(cond)
last false  =  lowerBound(cond) - 1     (no false exists if this equals the starting lo)

last true   =  lastTrue(cond)
first false =  lastTrue(cond) + 1       (no false exists if this equals the starting hi)
```

> [!WARNING]
> Both need a real flip inside `[lo, hi]`. `cond` true everywhere: `lowerBound` returns the starting `lo` untouched, no false exists. `cond` false everywhere: `lastTrue` can't even run, its precondition `cond(lo)` is already false.

### Reusing this template on a new problem

Every time you reuse this template, two things change: the search bounds and the condition. The loop itself never changes, and what you return isn't a third thing to decide, it's just picking the right formula from above.

1. **The starting `lo` and `hi`.** They must cover every possible answer. For "find where to insert," use `hi = n`, not `n-1`, so inserting at the very end stays possible.
2. **The condition, `cond`.** This is where the real work is. It has to be false for a while and then true for the rest.

Section 7 uses the last-false trick directly: `upper_bound` is just `lowerBound` with `>` instead of `>=`, and the last copy of a duplicate target is `upper_bound - 1`.

---

## 4. Template 2 — The `lo <= hi` + ans Form

**What we tweak:** the loop becomes `lo <= hi`, and a true `cond(mid)` now saves `mid` in `ans` and moves `hi = mid - 1`. We return `ans` instead of `lo`.

Some people find it easier to use a closed interval `[lo, hi]` with `lo <= hi` and save each candidate that passes in an `ans` variable. Then you don't have to decide whether to return `lo` or `lo-1`. You return `ans`.

This function is named `lowerBound` too, same as section 3's. They're not literally the same code — pick one implementation per file — but they answer the identical question, so the shared name is deliberate, not an accident.

```go
// lowerBound, ans-variable style: same job as section 3's lowerBound —
// smallest x in [lo, hi] with cond(x) == true — just tracked differently.
func lowerBound(lo, hi int, cond func(int) bool) int {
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

With `ans` you don't have to work out what to return: it holds the smallest `k` that satisfies `cond`, or `-1` if none does. In exchange you need one more variable.

> [!WARNING]
> Write `mid - 1`, not `mid`, on the true branch. With `lo <= hi`, once the window shrinks to one element (`lo == hi`), `mid` equals `hi`. Plain `hi = mid` doesn't move it, so the loop repeats that state forever.

Use whichever template you can write correctly under pressure. This note uses Template 1 for boundaries and Template 2 when saving the last good answer is easier to follow.

---

## 5. Template 3 — Exclusive Bounds: The `lo + 1 < hi` Form

**What we tweak:** `lo` and `hi` now start outside the range (`-1` and `n`), the loop runs while `lo + 1 < hi`, and both branches assign `mid` directly: `lo = mid` or `hi = mid`. Templates 1 and 2 need a `mid + 1` or `mid - 1`. Here `lo` always points at a value where the condition is false and `hi` at one where it is true, so there is no `± 1` to get wrong. That rules out the infinite-loop and off-by-one rows of the section 17 checklist.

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

- **No `mid ± 1` to get wrong.** Every branch is `lo = mid` or `hi = mid`, so the "infinite loop from `lo = mid`" and "closed-interval never ends" rows of section 17 can't happen.
- **The loop condition forces `lo < mid < hi`.** The loop only runs while `lo + 1 < hi` (a gap of at least 2), so `mid` is strictly between them and the window shrinks every step, including in the `lo = mid` last-true case. So you never need the upper mid from section 17, which Template 1 needs for last-true searches.
- **You always know which pointer to return:** `hi` when minimizing, `lo` when maximizing. They end next to each other (`lo + 1 == hi`), so you don't need the two-element trace from section 8.

This template has two downsides. That's why the note teaches Template 1 first.

- **You track "not found" yourself.** `lo` and `hi` don't start on real candidates. `lo` starts at `-1`, `hi` starts at `n`: one step before and after the real range, pure placeholders. If nothing satisfies `cond`, neither pointer ever moves off its placeholder, and the loop exits with `hi` still at `n`, exactly what you passed in. Nothing inside the function flags this as a failure. You have to remember your own placeholder values and check the result against them yourself.
- **It's uncommon.** No standard library uses it: `sort.Search` and C++ `lower_bound` are Template 1, so most code you read will use `lo < hi`.

Use it if you keep mixing up `mid + 1` and `mid - 1` under pressure. You only have to get the starting values right. *First Bad Version* is `minTrue(0, n, isBad)`. *Find Peak Element* (section 11) is `minTrue(-1, n-1, func(i int) bool { return a[i] > a[i+1] })`. *Arranging Coins* is `maxTrue(0, n+1, func(k int) bool { return k*(k+1)/2 <= n })`, a last-true search that doesn't need the upper mid.

---

## 6. Exact Match: The Classic, As A Predicate

**What we tweak:** instead of `lowerBound`, the loop compares `nums[mid]` with `target` three ways and returns as soon as they are equal. This is the textbook case (LeetCode 704), and the next sections change it.

The loop below uses `lo <= hi`, the same closed-interval shape as Template 2 — but it isn't Template 2. There's no `cond` predicate and no `ans`: this is a three-way compare that returns the moment it finds the target. Template 2 never returns early; it keeps narrowing even after a match, because it's hunting the *first* index in a `F F F T T T` boundary, not "does this value exist." `lo <= hi` is just the ordinary loop shape for any closed-interval search — sharing it doesn't mean sharing the algorithm.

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
> The three-way `switch` is fine when you only need to know whether the target exists. It can't tell you where a missing value would go, or which of several equal values it found. Once a problem adds duplicates, insertion, or first/last, you need the boundary form from section 3 instead. The next section does that.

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

Only two things move between them: what the true branch keeps (`hi = mid` vs `ans = mid; hi = mid - 1` vs `hi = mid`), and how "not found" gets checked afterward, because each template hands back a different kind of pointer.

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

A rotated sorted array is a sorted array that got cut once and the two pieces swapped. Section 9 already finds that cut: the pivot is the minimum's index. Once you have it, you can read the array as if it had never been rotated at all. Define a virtual position `j` that starts at the pivot and wraps around with `%n` — real index `= (j + p) % n` — and walking `j` from `0` to `n-1` visits the values in true ascending order. Binary search that virtual order the ordinary way, translating each virtual `mid` back to a real index before comparing to `target`, and the target turns up using nothing but two boundary searches you already know.

Each template below reuses its own pivot search from section 9 verbatim, with one small change: it returns the index `p`, not the value `nums[p]`, since the index is what feeds the virtual mapping. The second half of each function is an ordinary boundary search over `nums[(mid+p)%n] >= target`, exactly like section 6's Template 1/2/3, with `real` substituted for `mid` at the comparison.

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
		if nums[(mid+p)%n] >= target {
			hi = mid
		} else {
			lo = mid + 1
		}
	}
	real := (lo + p) % n
	if lo < n && nums[real] == target {
		return real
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
		if nums[(mid+p)%n] >= target {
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
		if nums[(mid+p)%n] >= target {
			hi = mid
		} else {
			lo = mid
		}
	}
	if hi < n && nums[(hi+p)%n] == target {
		return (hi + p) % n
	}
	return -1
}
```

**Template 1.** `lo` and `hi` converge on the virtual boundary directly, same as every earlier Template 1 boundary search — only the comparison target changed, from `nums[mid]` to `nums[(mid+p)%n]`.

**Template 2.** `boundary` defaults to `n`, the same "nothing found" convention as section 8's `ans := len(nums)`, since a virtual index past the end means the target isn't in the array at all.

**Template 3.** `hi` starts at `n`, genuinely invalid this time (there's no virtual index `n`), unlike section 9's `findMin` where `hi` could start on a real, already-valid index.

This two-phase approach is correct and fully template-based, but it does two full binary searches where one would do. There's a smarter, single-pass alternative: check "which half is sorted" and compare to `target` in the same loop, so the pivot is never computed separately.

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

This one doesn't reduce to a single monotone predicate, so it isn't a Template 1/2/3 case at all, and the two-phase version above can't be simplified down to it either — each step here branches on "which half is sorted," a check specific to this problem, then falls back to an ordinary range comparison inside whichever half qualifies. Roughly half the comparisons of the two-phase version, for the same `O(log n)` bound.

> [!CAUTION]
> Duplicates break the condition. When `nums[lo] == nums[mid] == nums[hi]`, you can't tell which side is sorted. [LC 81](https://leetcode.com/problems/search-in-rotated-sorted-array-ii/) and [LC 154](https://leetcode.com/problems/find-minimum-in-rotated-sorted-array-ii/) handle it by dropping the duplicate ends and trying again, which makes the worst case `O(n)`.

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

Template 1's `lo < hi` loop again, with a self-referencing predicate instead of one that checks against `target`. Templates 2 and 3 solve it too, same predicate, same peak — not reshown here since sections 6 and 9 already demonstrated that equivalence on two other problems.

This also works on arrays that aren't sorted at all ([LC 162](https://leetcode.com/problems/find-peak-element/) Find Peak Element, where the only guarantees are `nums[i] != nums[i+1]` and `nums[-1] = nums[n] = -inf`). Binary search only needs the condition to flip once, as section 2 says; the array itself can be in any order.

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

## 15. Two Dimensions: Matrix Search And The Staircase

**What we tweak:** the input is a 2D matrix. In the first case the loop is unchanged and `mid` is converted to a row and column. The second case isn't binary search at all.

> **Problem ([LC 74](https://leetcode.com/problems/search-a-2d-matrix/) — Search a 2D Matrix).** Each row sorted, and each row's first value exceeds the previous row's last. So it is one sorted list laid out row by row.
>
> **Example:** `matrix = [[1,3,5,7],[10,11,16,20],[23,30,34,60]]`, `target = 3` → `true`.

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

This is exact-match Template 1 (section 6) with `mid` unflattened into a row and column; the other templates apply identically to the flattened index.

> **Problem ([LC 240](https://leetcode.com/problems/search-a-2d-matrix-ii/) — Search a 2D Matrix II).** Each row and each column is sorted, but rows are **not** chained. There is no single global order to binary search.
>
> **Example:** `matrix = [[1,4,7],[2,5,8],[3,6,9]]`, `target = 6` → `true`.

Here you use the staircase search instead. Start at the top-right corner, where the value is the largest in its row and the smallest in its column — the one cell where a single comparison rules out a whole row or a whole column, instead of just one cell.

Trace it on rows `[1,4,7]`, `[2,5,8]`, `[3,6,9]`, target `6`. Start at the top-right, `9`. `9 > 6`, and `9` is the biggest value in its row, so nothing in that row can be `6` either — drop the whole column, move left to `7`. `7 > 6` too, drop that column, move to `4`. `4 < 6`, and `4` is the smallest value in its column, so nothing above it can be `6` — drop the whole row, move down to `5`. `5 < 6`, drop that row, move down to `6`. Found it, in 4 comparisons instead of scanning cells one at a time.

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

## 16. Binary Search Inside Another Algorithm

**What we tweak:** binary search is now one step inside a bigger algorithm. It replaces a linear scan in that algorithm, which turns an `O(n)` step into `O(log n)`.

### 15.1 BS + DP: Longest Increasing Subsequence in `O(n log n)`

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

> **Problem ([LC 4](https://leetcode.com/problems/median-of-two-sorted-arrays/) — Median of Two Sorted Arrays).** Two sorted arrays, find the combined median in `O(log min(m, n))`.
>
> **Example:** `nums1 = [1,3]`, `nums2 = [2]` → `2.0`.

A median splits a sorted sequence into two equal (or near-equal) halves where every left value is `<=` every right value. With two separate arrays, binary search picks how many elements to take from each so their *combined* left and right halves have that property.

Fix `i`, the count taken from the shorter array `a`. That forces `j = half - i`, the count taken from `b`, since together they must total `half` elements. The cut is correct once `a`'s largest left value (`aL`) is `<=` `b`'s smallest right value (`bR`), and `b`'s largest left value (`bL`) is `<=` `a`'s smallest right value (`aR`) — cross-checking both arrays, because a value can only be "too big for the left half" relative to what's sitting in the *other* array's right half. If `aL > bR`, `a` took too much on the left; shrink `i`. Otherwise `a` took too little; grow `i`. That's a monotone search on `i`, even though what's being verified at each step is a global property of both arrays, not a single comparison.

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

The `+/- infinity` values mean a cut at either end of an array needs no special case. This is `lo <= hi` on the count `i`, closer in shape to Template 2 than 1 or 3, but the condition it checks doesn't reduce to a plain `F F F T T T` predicate the way every earlier section's did — it's still a monotone search, just not a Template 1/2/3 instance to copy directly.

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

This is section 3's `lastTrue`, not `lowerBound` — the last-true mirror, not the first-true search this note otherwise defaults to. Template 2 solves it too, without needing an upper mid at all: track `ans = mid` on the true branch and move `hi = mid - 1`, the same closed-interval shape as its usual form, since `ans` already remembers the best candidate without ever needing `lo` or `hi` to land exactly on it. Template 3's `maxTrue` (section 5) also solves it directly, with the same `lo = mid` / `hi = mid` assignments and no `±1` at all. The upper-mid version here is shown because it's what you'd default to if you only know Template 1 — worth recognizing as the riskiest of the three ways to get a last-true answer.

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
| 2D, globally sorted | flatten to one index | 15 |
| 2D, rows **and** columns sorted | staircase from a corner, `O(m+n)` | 15 |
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
