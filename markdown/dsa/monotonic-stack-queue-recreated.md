# Monotonic Stack And Queue

## Monotonic Stack: Definition

A monotonic stack holds the indexes whose answer is still pending, ordered by value. One rule drives it: when a new value arrives, it resolves every pending entry it beats. Pop those entries, because the new value gives them their answer.

![The loop: a value resolves what it beats](assets/monotonic-stack-queue-recreated/msq-01-engine.svg)

Every problem below runs the same loop:

```text
for each index i in scan order:
    while the top is beaten by a[i]:
        pop it        // someone got resolved here
    push i
```

> [!IMPORTANT]
> Store indexes, not values. An index gives `a[i]` and also the position, which distance, width, and expiry need.

> [!TIP]
> A stack kept decreasing (pop while `a[top] < a[i]`) finds the next *greater*. Flip the operator to `>` and the same code finds the next *smaller*, so the rest of this note stays on *greater*.

## Stack Variation 1: the current resolves the stack

**Problem ([LC 496 Next Greater Element I](https://leetcode.com/problems/next-greater-element-i/), single-array form):** for each index, return the first value to its right that is strictly greater, or `-1`.

```text
Input:  a = [2,1,2,4,3]
Output: [4,2,4,-1,-1]
```

Start with the simplest use of the loop, walking left to right. When the current value pops the shorter bars under it, it is sitting to their right and it is bigger, so it is exactly their **next greater**. Write the answer the moment you pop.

![Variation 1: the current resolves the stack, giving next](assets/monotonic-stack-queue-recreated/msq-02-next.svg)

```go
// current resolves the stack -> next greater, written on the pop
for i := 0; i < n; i++ {
	for len(st) > 0 && a[st[len(st)-1]] < a[i] {
		j := st[len(st)-1]
		st = st[:len(st)-1]
		ans[j] = a[i]        // a[i] is j's next-greater
	}
	st = append(st, i)
}
```

Daily Temperatures keeps this loop and writes the distance instead of the value:

```diff
- ans[j] = a[i]     // next greater value
+ ans[j] = i - j    // days until warmer
```

> [!WARNING]
> Indexes still on the stack at the end never met a bigger value. Give them the default: `-1`, or `0` for Daily Temperatures.

**Problems:** [LC 496 Next Greater Element I](https://leetcode.com/problems/next-greater-element-i/), Next Smaller Element (flip to `>`), [LC 739 Daily Temperatures](https://leetcode.com/problems/daily-temperatures/).

## Stack Variation 2: the survivor resolves the current

**Problem:** for each index, return the nearest value to its left that is strictly greater, or `-1`.

```text
Input:  a = [2,1,2,4,3]
Output: [-1,2,-1,-1,4]
```

Keep the walk and the stack. Stop writing the answer on the pop, and pop equal values too. When the popping stops, the entry left on top is the nearest taller bar to the current index's **left**. That survivor is the current index's **previous greater**.

![Variation 2: the survivor resolves the current, giving previous](assets/monotonic-stack-queue-recreated/msq-03-prev.svg)

```go
// the survivor resolves the current -> previous greater, read on the push
for i := 0; i < n; i++ {
	for len(st) > 0 && a[st[len(st)-1]] <= a[i] {
		st = st[:len(st)-1]  // too short to be a wall; discard, don't answer
	}
	if len(st) > 0 {
		ans[i] = a[st[len(st)-1]]  // survivor is i's previous-greater
	} else {
		ans[i] = -1
	}
	st = append(st, i)
}
```

> [!IMPORTANT]
> A pop no longer means "answered." In Variation 1 a pop handed an index its answer. Here a pop discards a candidate that can never be a left wall.

> [!WARNING]
> Ties flip `<` to `<=`. Variation 1 popped on strict `<`, so equal values wait and never answer each other. Here `<=` clears equal tops so the survivor is strictly greater.

**Problems:** Previous Greater and Previous Smaller. These are the left and right walls that Histogram and Rain Water are built on.

## The mirror: walk the other way

Both variations walked left to right, so the stack was always your left history. Turn around. Nothing in the loop changes, but the stack is now your *right* history, and the two roles swap sides:

![Same mechanic, opposite walk: next and previous swap](assets/monotonic-stack-queue-recreated/msq-04-mirror.svg)

- current-resolves-the-stack, walked right to left, gives **previous** (the current value now sits to the popped index's left).
- survivor-resolves-the-current, walked right to left, gives **next** (the survivor now sits to the current index's right).

Next and previous are the same two mechanics walked in opposite directions, so every result has two routes and you take whichever the problem makes convenient. The next section keeps the mechanic and stretches only the reach: in a circular array, an index that finds nothing bigger on its right keeps looking by wrapping to the front.

## Stack Variation 3: circular reach

**Problem ([LC 503 Next Greater Element II](https://leetcode.com/problems/next-greater-element-ii/)):** the array is circular. For each index, return the next strictly greater value, or `-1`.

```text
Input:  a = [1,2,1]
Output: [2,-1,2]
```

Keep Variation 1 exactly: the current resolves the stack, giving next greater. Change one thing, the reach. In a normal array an index that never meets a bigger value simply has no answer. In a circular array it keeps looking past the end, wrapping to the front.

![Variation 3: circular reach, an index wraps to the front](assets/monotonic-stack-queue-recreated/msq-05-circular.svg)

Walk `2n` positions and map each one back with `idx := i % n`. The second lap is the wrap: it gives every index still waiting one more chance to be resolved.

```text
real cells:  a = [1, 2, 1]
walk i:      0 1 2 | 3 4 5
idx = i % n: 0 1 2 | 0 1 2
```

> [!WARNING]
> Push only on the first lap. The second lap resolves leftovers; pushing there adds new waiters.

```go
// Variation 1, stretched to 2n of reach.
st := make([]int, 0, n)          // ans pre-filled with -1
for i := 0; i < 2*n; i++ {
	idx := i % n
	for len(st) > 0 && a[st[len(st)-1]] < a[idx] {
		j := st[len(st)-1]
		st = st[:len(st)-1]
		ans[j] = a[idx]          // a[idx] is j's next-greater, maybe across the wrap
	}
	if i < n {                   // push real indexes only because we only want to resolve them
		st = append(st, idx)
	}
}
```

Trace on `a = [1, 2, 1]`: index 0 is resolved by the 2 on the first lap; index 2 (value 1) survives the first lap, then the wrap re-shows the 2 and resolves it. Anything still waiting after `2n` steps has no larger value anywhere, so it keeps the `-1`.

> [!TIP]
> You can also walk right to left with Variation 2's survivor mechanic. The virtual lap scanned first preloads the wrapped right side, then the real lap reads each survivor.

```go
st := make([]int, 0, n)          // ans pre-filled with -1
for i := 2*n - 1; i >= 0; i-- {
	idx := i % n
	for len(st) > 0 && a[st[len(st)-1]] <= a[idx] {
		st = st[:len(st)-1]
	}
	if i < n && len(st) > 0 {    // read only on the real lap
		ans[idx] = a[st[len(st)-1]]
	}
	st = append(st, idx)         // always push: the virtual lap preloads the wrap
}
```

## Stack Variation 4: one pop, both boundaries

**Problem ([LC 84 Largest Rectangle in Histogram](https://leetcode.com/problems/largest-rectangle-in-histogram/)):** each bar has width `1`. Return the area of the largest rectangle inside the histogram.

```text
Input:  h = [2,1,5,6,2,3]
Output: 10
```

A single pop gives both boundaries of the popped bar (previous and next smaller, or previous and next greater). Largest Rectangle in Histogram needs exactly that.

Keep an increasing stack of bar indices: push while bars rise. When a shorter bar `h[i]` arrives, it pops the taller bars stacked above it. Watch what one pop reveals about the popped bar `top`:

- the current bar `i` is the first shorter bar to its right, so it is `top`'s **next smaller** (right boundary).
- the bar left exposed underneath is the nearest shorter bar to its left, so it is `top`'s **previous smaller** (left boundary).

One pop fixes both walls, so `top` is the tallest a rectangle can stand across the strip strictly between them:

```text
width = right - left - 1 = i - left - 1
area  = h[top] * width
```

![Variation 4: one pop reveals both boundaries](assets/monotonic-stack-queue-recreated/msq-11-histogram.svg)

The same event on the stack: `h[4] = 2` arrives and pops the 6 at index 3, then the 5 at index 2. After the 5 is off, the entry underneath (index 1, height 1) is its left wall, so the rectangle of height 5 spans indexes 2 and 3: `5 × 2 = 10`, the answer.

![Variation 4: stack view at the pop of index 2](assets/monotonic-stack-queue-recreated/msq-13-histogram-stack.svg)

> [!NOTE]
> The rectangle can run under taller bars. In `[3, 6, 5, 2]`, popping the 5 gives left wall 3 and right wall 2, so its height-5 rectangle spans the 6 as well: width 2, area 10.

> [!TIP]
> Walk one extra step with a virtual height of `0`, so the last standing bars still get popped and bounded.

```go
best := 0
for i := 0; i <= len(h); i++ {
	curr := 0
	if i < len(h) {
		curr = h[i]              // a virtual 0 past the end flushes the stack
	}
	for len(st) > 0 && h[st[len(st)-1]] > curr {
		top := st[len(st)-1]
		st = st[:len(st)-1]
		left := -1               // no smaller bar to the left
		if len(st) > 0 {
			left = st[len(st)-1]
		}
		width := i - left - 1
		best = max(best, h[top]*width)
	}
	st = append(st, i)
}
```

**Problems:** [LC 84 Largest Rectangle in Histogram](https://leetcode.com/problems/largest-rectangle-in-histogram/), [LC 85 Maximal Rectangle](https://leetcode.com/problems/maximal-rectangle/) (run this once per row), [LC 2334 Subarray With Elements Greater Than Varying Threshold](https://leetcode.com/problems/subarray-with-elements-greater-than-varying-threshold/).

## Stack Variation 5: the mirror, trapping rain water

**Problem ([LC 42 Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/)):** each bar has width `1`. Return the total water trapped after rain.

```text
Input:  h = [4,2,0,3,2,5]
Output: 9
```

Flip Variation 4. Histogram found *smaller* walls around a *tall* bar, and the bar was the rectangle's height. Rain water finds *taller* walls around a *low* floor, and the floor holds water up to the shorter wall. Same one-pop-both-boundaries move, with a decreasing stack instead of an increasing one.

Keep a decreasing stack: push while bars fall. When a taller bar `h[i]` arrives, it pops the low bars, the valley floors. For each popped floor:

- the current bar `i` is the next taller bar (right wall).
- the newly exposed top is the previous taller bar (left wall).
- the water resting on this floor is `min(leftWall, rightWall) - floor` deep and `i - left - 1` wide.

![Variation 5: the mirror, trapping rain water](assets/monotonic-stack-queue-recreated/msq-12-rainwater.svg)

The same events on the stack: `h[3] = 3` arrives and pops the floor 0 at index 2, with left wall index 1 (height 2): `(2 − 0) × 1 = 2`. It then pops the floor 2 at index 1, with left wall index 0 (height 4): `(3 − 2) × 2 = 2`. The 5 at index 5 fills the remaining layers the same way, for a total of 9.

![Variation 5: stack view at the pop of the valley floor](assets/monotonic-stack-queue-recreated/msq-14-rainwater-stack.svg)

The two problems are exact mirrors:

| | Histogram (V4) | Rain Water (V5) |
| --- | --- | --- |
| stack | increasing | decreasing |
| pop when the current bar is | smaller | taller |
| the popped bar is | the rectangle height | the water floor |
| left boundary (new top) | previous smaller | previous greater |
| right boundary (current) | next smaller | next greater |
| the pop computes | `height * width` | `(min(walls) - floor) * width` |

```go
total := 0
for i := 0; i < len(h); i++ {
	for len(st) > 0 && h[st[len(st)-1]] < h[i] {
		floor := st[len(st)-1]
		st = st[:len(st)-1]
		if len(st) == 0 {
			break                // no left wall, so water spills off the left
		}
		left := st[len(st)-1]
		width := i - left - 1
		depth := min(h[left], h[i]) - h[floor]
		total += width * depth
	}
	st = append(st, i)
}
```

> [!WARNING]
> Stop when the stack is empty after a pop. That floor has no left wall, so it holds no water, and reading the top of an empty stack panics.

### Equal heights: aggregates and exact counts

A tie needs no special rule here because histogram and rain water only want an *aggregate*, the largest area or the total water. A tie between equal heights cannot move that total, so you never care which of two equal bars owns a shared strip. Popping on strict `>` (or `<`) and letting the first equal bar take the full width is fine.

> [!IMPORTANT]
> The next section counts subarrays per index, so each subarray must belong to exactly one index. That needs one strict side (`<`) and one non-strict side (`<=`).

## Stack Variation 6: count the subarrays an index owns

**Problem ([LC 907 Sum of Subarray Minimums](https://leetcode.com/problems/sum-of-subarray-minimums/)):** return the sum of the minimum of every contiguous subarray, modulo `1_000_000_007`.

```text
Input:  a = [3,1,2,4]
Output: 17
```

**What we tweak:** Variation 4's pop read both walls and computed one width. Here the same pop counts the subarrays between the walls and adds `value × count`.

```diff
- for len(st) > 0 && h[st[len(st)-1]] > curr {
+ for len(st) > 0 && a[st[len(st)-1]] >= curr {
      ...
-     width := i - left - 1
-     best = max(best, h[top]*width)
+     ans += a[top] * (top - left) * (i - top)
  }
```

Group the subarrays by the index that holds their minimum. The cells of one index form a rectangle, so its count is `starts × ends`.

![Grid of all subarrays of 3, 1, 2, 4 by start and end, coloured by owner](assets/monotonic-stack-queue-recreated/msq-06-contribution.svg)

The walls set the sides of that rectangle, and one pop fixes both walls.

![The walls, starts and ends of each index, with the pop that fixes them](assets/monotonic-stack-queue-recreated/msq-15-contribution-stack.svg)

```text
starts = i - leftWall
ends   = rightWall - i
sum   += a[i] * starts * ends
```

> [!WARNING]
> A missing left wall is `-1` and a missing right wall is `n`. Using `-1` on the right makes `ends` negative.

```go
for i := 0; i <= n; i++ {
	curr := 0
	if i < n {
		curr = a[i]              // a virtual 0 past the end flushes the stack (LC 907 has a[i] >= 1)
	}
	for len(st) > 0 && a[st[len(st)-1]] >= curr {
		top := st[len(st)-1]
		st = st[:len(st)-1]
		left := -1               // no smaller value to the left
		if len(st) > 0 {
			left = st[len(st)-1]
		}
		ans += a[top] * (top - left) * (i - top)   // add modulo for LC 907
	}
	st = append(st, i)
}
```

> [!NOTE]
> Brute force visits all `O(n^2)` subarrays. Here each index is pushed and popped once, for `O(n)` total.

Equal values can make two indexes claim the same subarray.

![Subarrays of 1, 1 counted twice with strict walls and once when popping on greater or equal](assets/monotonic-stack-queue-recreated/msq-16-contribution-ties.svg)

> [!IMPORTANT]
> Keep one side strict and the other non-strict. Popping on `>=` gives the left wall strictly smaller and the right wall smaller or equal, so the rightmost equal value owns the shared subarrays.

> [!TIP]
> Swap smaller for larger and the same code sums subarray maximums.

**Problems:** [LC 907 Sum of Subarray Minimums](https://leetcode.com/problems/sum-of-subarray-minimums/), Sum of Subarray Maximums, [LC 2104 Sum of Subarray Ranges](https://leetcode.com/problems/sum-of-subarray-ranges/) (max sum minus min sum), [LC 1856 Maximum Subarray Min-Product](https://leetcode.com/problems/maximum-subarray-min-product/).

## Stack Variation 7: answer a stream with compressed summaries

**Problem ([LC 901 Online Stock Span](https://leetcode.com/problems/online-stock-span/)):** `Next(price)` returns how many consecutive days ending today have a price less than or equal to today's price.

```text
Next(100) → 1
Next(80)  → 1
Next(60)  → 1
Next(70)  → 2
Next(60)  → 1
Next(75)  → 4
Next(85)  → 6
```

**What we tweak:** Variation 1's loop stored indexes and wrote `ans[j]` when a later value popped `j`. Here each entry stores `(price, span)` and a pop adds the old span to today's answer, so `Next` can return before any later price arrives.

```diff
- for len(st) > 0 && a[st[len(st)-1]] < a[i] {
-     j := st[len(st)-1]
-     st = st[:len(st)-1]
-     ans[j] = a[i]
+ for len(st) > 0 && st[len(st)-1].price <= price {
+     span += st[len(st)-1].span
+     st = st[:len(st)-1]
  }
- st = append(st, i)
+ st = append(st, stockEntry{price: price, span: span})
```

Values arrive one at a time and the caller expects an answer immediately, so the stack cannot wait for a later pass. It keeps a decreasing stack of `(price, span)` entries, and each entry stands for a run of older days. When today's price dominates an older entry, the code pops that entry and adds its `span` to today's answer.

![Stock span compressed runs](assets/monotonic-stack-queue-recreated/stock-span-compressed-runs.svg)

```go
span := 1
for len(st) > 0 && st[len(st)-1].price <= price {
	span += st[len(st)-1].span
	st = st[:len(st)-1]
}
st = append(st, stockEntry{price: price, span: span})
```

## Stack Problem Set: Code

### Next Greater Element

> **Problem statement.** *[LC 496 Next Greater Element I](https://leetcode.com/problems/next-greater-element-i/), single-array form.* Given an integer array `a`, return an array where each position contains the first value to its right that is strictly greater than `a[i]`; use `-1` if no such value exists.

```text
Input:  a = [2,1,2,4,3]
Output: [4,2,4,-1,-1]
```

```go
func nextGreater(a []int) []int {
	n := len(a)
	ans := make([]int, n)
	for i := range ans {
		ans[i] = -1
	}

	st := make([]int, 0, n)
	for i := 0; i < n; i++ {
		for len(st) > 0 && a[st[len(st)-1]] < a[i] {
			j := st[len(st)-1]
			st = st[:len(st)-1]
			ans[j] = a[i]
		}
		st = append(st, i)
	}
	return ans
}
```

### Daily Temperatures

> **Problem statement.** *[LC 739 Daily Temperatures](https://leetcode.com/problems/daily-temperatures/).* Given daily temperatures `t`, return how many days each index must wait for a strictly warmer temperature; use `0` if no warmer day exists.

```text
Input:  t = [73,74,75,71,69,72,76,73]
Output: [1,1,4,2,1,1,0,0]
```

```go
func dailyTemperatures(t []int) []int {
	n := len(t)
	ans := make([]int, n)
	st := make([]int, 0, n)

	for i := 0; i < n; i++ {
		for len(st) > 0 && t[st[len(st)-1]] < t[i] {
			j := st[len(st)-1]
			st = st[:len(st)-1]
			ans[j] = i - j
		}
		st = append(st, i)
	}
	return ans
}
```

### Next Greater Element II

> **Problem statement.** *[LC 503 Next Greater Element II](https://leetcode.com/problems/next-greater-element-ii/).* Given a circular integer array `a`, return the next strictly greater value for each index while moving right and wrapping at most once; use `-1` if none exists.

```text
Input:  a = [1,2,1]
Output: [2,-1,2]
```

```go
func nextGreaterCircular(a []int) []int {
	n := len(a)
	ans := make([]int, n)
	for i := range ans {
		ans[i] = -1
	}

	st := make([]int, 0, n)
	for i := 2*n - 1; i >= 0; i-- {
		idx := i % n
		for len(st) > 0 && a[st[len(st)-1]] <= a[idx] {
			st = st[:len(st)-1]
		}
		if i < n && len(st) > 0 {
			ans[idx] = a[st[len(st)-1]]
		}
		st = append(st, idx)
	}
	return ans
}
```

### Largest Rectangle In Histogram

> **Problem statement.** *[LC 84 Largest Rectangle in Histogram](https://leetcode.com/problems/largest-rectangle-in-histogram/).* Given histogram heights `h`, where each bar has width `1`, return the largest rectangle area that can be formed inside the histogram.

```text
Input:  h = [2,1,5,6,2,3]
Output: 10
```

```go
func largestRectangleArea(h []int) int {
	st := make([]int, 0, len(h)+1)
	best := 0

	for i := 0; i <= len(h); i++ {
		curr := 0
		if i < len(h) {
			curr = h[i]
		}

		for len(st) > 0 && h[st[len(st)-1]] > curr {
			top := st[len(st)-1]
			st = st[:len(st)-1]

			left := -1
			if len(st) > 0 {
				left = st[len(st)-1]
			}

			width := i - left - 1
			area := h[top] * width
			if area > best {
				best = area
			}
		}
		st = append(st, i)
	}
	return best
}
```

> [!NOTE]
> `make([]int, 0, len(h)+1)` reserves room for the sentinel pass. `make([]int, 0, len(h))` is also correct, because Go grows the slice as needed.

> [!WARNING]
> Without the sentinel pass or a cleanup loop, increasing inputs such as `[2, 3, 4]` return the wrong answer, because no smaller bar arrives to pop the stack.

> [!IMPORTANT]
> If an element's answer depends on a future element arriving, the elements left at the end need a sentinel pass, a cleanup loop, or a default answer.


| Problem | Structure | Example leftover case | End handling |
|---|---|---|---|
| Largest Rectangle | increasing stack | `[2, 3, 4]` never sees a smaller bar | sentinel `0` or cleanup loop |
| Next Greater Element | decreasing stack | `[4, 3, 2]` never sees a greater value | fill leftovers with `-1` |
| Next Smaller Element | increasing stack | `[2, 3, 4]` never sees a smaller value | fill leftovers with `-1` |
| Trapping Rain Water | stack of walls | trailing bars have no right wall | no cleanup |
| Sliding Window Maximum | decreasing deque | answers are emitted per full window | no final cleanup |

If you do not use the sentinel pass, only these parts need to change:

```go
st := make([]int, 0, len(h))

for i := 0; i < len(h); i++ {
	// same inner pop logic as above
}

// cleanup: no sentinel bar arrived, so force-pop bars still in the stack
i := len(h)
for len(st) > 0 {
	// same pop + width calculation as above, using right boundary i == len(h)
  top := st[len(st)-1]
	st = st[:len(st)-1]

	left := -1
	if len(st) > 0 {
		left = st[len(st)-1]
	}

	width := i - left - 1
	area := h[top] * width
	if area > best {
		best = area
	}
}
```

### Trapping Rain Water

> **Problem statement.** *[LC 42 Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/).* Given elevation heights `h`, where each bar has width `1`, return the total units of water trapped after rain.

```text
Input:  h = [4,2,0,3,2,5]
Output: 9
```

```go
func trap(h []int) int {
	st := make([]int, 0, len(h))
	total := 0

	for i := 0; i < len(h); i++ {
		for len(st) > 0 && h[st[len(st)-1]] < h[i] {
			floor := st[len(st)-1]
			st = st[:len(st)-1]
			if len(st) == 0 {
				break
			}

			left := st[len(st)-1]
			width := i - left - 1
			wall := h[left]
			if h[i] < wall {
				wall = h[i]
			}
			total += width * (wall - h[floor])
		}
		st = append(st, i)
	}
	return total
}
```

### Sum Of Subarray Minimums

> **Problem statement.** *[LC 907 Sum of Subarray Minimums](https://leetcode.com/problems/sum-of-subarray-minimums/).* Given an integer array `a`, return the sum of the minimum value of every contiguous subarray, modulo `1_000_000_007`.

```text
Input:  a = [3,1,2,4]
Output: 17
```

```go
const mod int64 = 1_000_000_007

func sumSubarrayMins(a []int) int {
	n := len(a)
	prev := make([]int, n)
	next := make([]int, n)

	st := make([]int, 0, n)
	for i := 0; i < n; i++ {
		for len(st) > 0 && a[st[len(st)-1]] >= a[i] {
			st = st[:len(st)-1]
		}
		if len(st) == 0 {
			prev[i] = -1
		} else {
			prev[i] = st[len(st)-1]
		}
		st = append(st, i)
	}

	st = st[:0]
	for i := n - 1; i >= 0; i-- {
		for len(st) > 0 && a[st[len(st)-1]] > a[i] {
			st = st[:len(st)-1]
		}
		if len(st) == 0 {
			next[i] = n
		} else {
			next[i] = st[len(st)-1]
		}
		st = append(st, i)
	}

	var ans int64
	for i := 0; i < n; i++ {
		left := int64(i - prev[i])
		right := int64(next[i] - i)
		ans = (ans + int64(a[i])*left*right) % mod
	}
	return int(ans)
}
```

### Online Stock Span

> **Problem statement.** *[LC 901 Online Stock Span](https://leetcode.com/problems/online-stock-span/).* Design a stream processor where `Next(price)` returns the number of consecutive days ending today whose prices are less than or equal to today's price.

```text
Next(100) → 1
Next(80)  → 1
Next(60)  → 1
Next(70)  → 2
Next(60)  → 1
Next(75)  → 4
Next(85)  → 6
```

```go
type StockSpanner struct {
	st []stockEntry
}

type stockEntry struct {
	price int
	span  int
}

func Constructor() StockSpanner {
	return StockSpanner{}
}

func (s *StockSpanner) Next(price int) int {
	span := 1
	for len(s.st) > 0 && s.st[len(s.st)-1].price <= price {
		span += s.st[len(s.st)-1].span
		s.st = s.st[:len(s.st)-1]
	}
	s.st = append(s.st, stockEntry{price: price, span: span})
	return span
}
```

## Monotonic Queue: the second exit

A monotonic stack had one exit. A new value arrived, popped the tail it dominated, and pushed itself; the front was never touched. A monotonic queue keeps that tail rule and adds a second exit at the front.

![Monotonic queue: two independent exits](assets/monotonic-stack-queue-recreated/msq-07-deque-two-exits.svg)

So there are two independent removals, and only one of them is new:

- Back pop keeps the order monotonic. It is identical to the stack. A new arrival drops the tail candidates it dominates, because they can never be the answer again.
- Front pop keeps the answer valid. The front is the current answer, but it is usable only while it is still allowed. Drop it the moment it has gone out.

The front rule changes from problem to problem:

| Problem | The front has gone out when… |
| --- | --- |
| Fixed window (V1) | its index falls outside the last `k` |
| Shortest subarray ≥ K (V2) | it has already produced its shortest subarray |
| DP transition window (V3) | its index leaves the transition range |

For a maximum query the deque decreases front to back, so the front holds the current maximum. Read the answer there, but only after confirming it has not gone out.

## Queue Variation 1: expire by distance

**Problem ([LC 239 Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/)):** return the maximum of every window of width `k`.

```text
Input:  nums = [1,3,-1,-3,5,3,6,7], k = 3
Output: [3,3,5,5,6,7]
```

The back is pure stack. A new value pops smaller tail values, because a smaller earlier value can never be the maximum of any window that also holds the newer, larger one. The front is new but trivial: the max sits at the front, and it is gone the instant its index slips out of the window.

![Variation 1: the front expires by distance](assets/monotonic-stack-queue-recreated/msq-08-window.svg)

```go
for i := 0; i < n; i++ {
	for len(dq) > 0 && dq[0] <= i-k {              // front: index left the window
		dq = dq[1:]
	}
	for len(dq) > 0 && a[dq[len(dq)-1]] < a[i] {   // back: dominated (the stack rule)
		dq = dq[:len(dq)-1]
	}
	dq = append(dq, i)
	if i >= k-1 {                                  // first full window has formed
		ans = append(ans, a[dq[0]])
	}
}
```

> [!WARNING]
> Expire on `dq[0] <= i-k`. Writing `<` keeps one extra element, so the window holds `k + 1` entries.

**Problems:** [LC 239 Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/), Sliding Window Minimum (flip the back comparison to `>`).

## Queue Variation 2: expire by usefulness

**Problem ([LC 862 Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/)):** return the length of the shortest non-empty subarray of `nums` (values may be negative) with sum at least `K`, or `-1` if none exists.

```text
Input:  nums = [2,-1,2], K = 3
Output: 3

Input:  nums = [2,-1,2,1], K = 3   (used by the figure and trace)
Output: 2
```

> [!CAUTION]
> Two pointers work only with non-negative numbers. A single negative number means extending right can *shrink* the sum, so "grow until valid, then shrink" gives wrong answers.

Prefix sums turn every subarray into two points. Let `P[0] = 0` and `P[i] = nums[0] + ... + nums[i-1]`. Then the sum of `nums[j..i-1]` is just `P[i] - P[j]`. Fix the end at prefix index `i`. You want the closest earlier `j` with `P[i] - P[j] >= K`, that is, `P[j] <= P[i] - K`. Closest start means shortest subarray.

![Variation 2: the front expires by usefulness](assets/monotonic-stack-queue-recreated/msq-09-shortest.svg)

The deque balances two goals. To clear the threshold you want a small `P[j]`; to stay short you want `j` close to `i`. A deque of candidate starts serves both:

- Back pop is the stack move. Before pushing `i` as a future start, drop any tail `j` with `P[j] >= P[i]`. Index `i` is later (shorter windows) and its prefix is smaller-or-equal (easier to clear `K`), so it beats `j` as a start for every future end. `j` is dominated, exactly like a stack. This leaves prefixes increasing front to back.
- Front pop is new: the front is used up, not expired. The front holds the smallest surviving prefix, so it is the easiest start to clear `K`. At end `i`:
  - if `P[i] - P[front] < K`, nobody behind can clear it either (their prefixes are larger), so stop.
  - if `P[i] - P[front] >= K`, record the length `i - front`, then retire the front, because any later end gives a longer subarray. Then check the next front, which is closer to `i` and gives a shorter length if it also clears `K`.

> [!IMPORTANT]
> In Variation 1 the front expired by *position*. Here it retires by *usefulness*, as soon as it succeeds.

Trace, `nums = [2, -1, 2, 1]`, `K = 3`, so `P = [0, 2, 1, 3, 4]` (deque shown as `index:prefix`):

```text
i=1 P=2  front 0:0 -> 2-0=2 < 3, keep                     push -> [0:0, 1:2]
i=2 P=1  back 1:2 >= 1, pop.  front 0:0 -> 1-0 < 3         push -> [0:0, 2:1]
i=3 P=3  front 0:0 -> 3-0=3 >= 3  -> len 3, retire
         front 2:1 -> 3-1=2 < 3                            push -> [2:1, 3:3]
i=4 P=4  front 2:1 -> 4-1=3 >= 3  -> len 2, retire         push -> [3:3, 4:4]

best = 2   (nums[2..3] = [2, 1], sum 3)
```

```go
best := n + 1
for i := 0; i <= n; i++ {
	for len(dq) > 0 && prefix[i]-prefix[dq[0]] >= k {         // front: reaches the threshold, record and retire
		best = min(best, i-dq[0])
		dq = dq[1:]
	}
	for len(dq) > 0 && prefix[dq[len(dq)-1]] >= prefix[i] {   // back: dominated start (the stack rule)
		dq = dq[:len(dq)-1]
	}
	dq = append(dq, i)
}
```

> [!WARNING]
> Pop the front with `for`, not `if`. One end can clear `K` for several starts: `[1,2]`, `K = 2` returns 2 with `if`, and the answer is 1.

## Queue Variation 3: the front feeds the next state

**Problem ([LC 1425 Constrained Subsequence Sum](https://leetcode.com/problems/constrained-subsequence-sum/)):** choose a non-empty subsequence of `nums` where consecutive chosen indices are at most `k` apart, and maximize its sum.

```text
Input:  nums = [10,2,-10,5,20], k = 2
Output: 37
```

The front rule is easy again (expire by distance). The front's value is now a `dp` state computed earlier, and the current state is built from it. So this variation is really "how a DP recurrence turns into a deque problem." Do the DP first; the deque comes last.

> [!CAUTION]
> "dp[i] = best sum using indices 0..i" cannot hold the constraint. The rule is about the *gap between consecutive chosen elements*, and "0..i" forgets which element was taken last.

Pin the last element down:

> dp[i] = best constrained-subsequence sum that **ends exactly at i**, with i included.

Now the constraint is expressible. Since i is taken, the previous chosen index j must sit within k behind it, `i-k <= j < i`. Extend the best such predecessor, or start clean if none helps:

```text
dp[i] = nums[i] + max(0, best dp[j])   over  i-k <= j < i
```

The `max(0, ...)` is "begin a fresh subsequence at i" when every reachable predecessor is negative.

> [!IMPORTANT]
> The answer is `max(dp)` over all i, since the subsequence may end anywhere.

Now read the transition again: every i asks the same question, "what is the largest dp[j] in the window of the last k indices?" As i moves right, that window slides by one. That is Sliding Window Maximum, Variation 1, run on the `dp` array instead of the raw array.

![Variation 3: the deque serves the recurrence's max](assets/monotonic-stack-queue-recreated/msq-10-dp-window.svg)

The deque answers that max in O(1) amortized. Order it by `dp`, decreasing front to back, so the front is the best predecessor still in range. Its two exits keep their Variation 1 meanings, now measured on `dp`:

- front pop: `dq[0] < i-k`, the predecessor has left the window (distance, same as V1).
- back pop: `dp[back] <= dp[i]`, the new state dominates weaker tail states (the stack move).

```go
for i := 0; i < n; i++ {
	for len(dq) > 0 && dq[0] < i-k {                    // front: predecessor left the window
		dq = dq[1:]
	}
	dp[i] = nums[i]
	if len(dq) > 0 && dp[dq[0]] > 0 {                   // extend the best predecessor, if it helps
		dp[i] += dp[dq[0]]
	}
	for len(dq) > 0 && dp[dq[len(dq)-1]] <= dp[i] {     // back: dominated (the stack rule)
		dq = dq[:len(dq)-1]
	}
	dq = append(dq, i)                                  // answer is max(dp) over all i
}
```

**Problems:** [LC 1425 Constrained Subsequence Sum](https://leetcode.com/problems/constrained-subsequence-sum/), [LC 1696 Jump Game VI](https://leetcode.com/problems/jump-game-vi/).

## Queue Problem Set: Code

### Sliding Window Maximum

> **Problem statement.** *[LC 239 Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/).* Given an integer array `a` and a window size `k`, return the maximum value in every contiguous window of length `k`.

```text
Input:  a = [1,3,-1,-3,5,3,6,7], k = 3
Output: [3,3,5,5,6,7]
```

```go
func maxSlidingWindow(a []int, k int) []int {
	if k <= 0 || k > len(a) {
		return nil
	}

	ans := make([]int, 0, len(a)-k+1)
	dq := make([]int, 0, k)

	for i := 0; i < len(a); i++ {
		for len(dq) > 0 && dq[0] <= i-k {
			dq = dq[1:]
		}

		for len(dq) > 0 && a[dq[len(dq)-1]] < a[i] {
			dq = dq[:len(dq)-1]
		}
		dq = append(dq, i)

		if i >= k-1 {
			ans = append(ans, a[dq[0]])
		}
	}
	return ans
}
```

### Shortest Subarray With Sum At Least K

> **Problem statement.** *[LC 862 Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/).* Given an integer array `nums`, possibly with negative values, and an integer `k`, return the length of the shortest non-empty contiguous subarray whose sum is at least `k`; return `-1` if no such subarray exists.

```text
Input:  nums = [2,-1,2], k = 3
Output: 3

Input:  nums = [2,-1,2,1], k = 3
Output: 2
```

```go
func shortestSubarray(nums []int, k int) int {
	n := len(nums)
	prefix := make([]int64, n+1)
	for i := 0; i < n; i++ {
		prefix[i+1] = prefix[i] + int64(nums[i])
	}

	best := n + 1
	dq := make([]int, 0, n+1)

	for i := 0; i <= n; i++ {
		for len(dq) > 0 && prefix[i]-prefix[dq[0]] >= int64(k) {
			if length := i - dq[0]; length < best {
				best = length
			}
			dq = dq[1:]
		}

		for len(dq) > 0 && prefix[dq[len(dq)-1]] >= prefix[i] {
			dq = dq[:len(dq)-1]
		}

		dq = append(dq, i)
	}

	if best == n+1 {
		return -1
	}
	return best
}
```

### Constrained Subsequence Sum

> **Problem statement.** *[LC 1425 Constrained Subsequence Sum](https://leetcode.com/problems/constrained-subsequence-sum/).* Given an integer array `nums` and an integer `k`, choose a non-empty subsequence such that the distance between adjacent chosen indexes is at most `k`; return the maximum possible subsequence sum.

```text
Input:  nums = [10,2,-10,5,20], k = 2
Output: 37
```

```go
func constrainedSubsetSum(nums []int, k int) int {
	n := len(nums)
	dp := make([]int, n)
	dq := make([]int, 0, n)
	best := nums[0]

	for i := 0; i < n; i++ {
		if len(dq) > 0 && dq[0] < i-k {
			dq = dq[1:]
		}

		dp[i] = nums[i]
		if len(dq) > 0 && dp[dq[0]] > 0 {
			dp[i] += dp[dq[0]]
		}
		if dp[i] > best {
			best = dp[i]
		}

		for len(dq) > 0 && dp[dq[len(dq)-1]] <= dp[i] {
			dq = dq[:len(dq)-1]
		}
		dq = append(dq, i)
	}
	return best
}
```

## Amortized Analysis

The inner loop does not make the algorithm quadratic.

For both stack and deque:

- each index is inserted once,
- each index is removed at most once,
- every removal spends work created by an earlier insertion.

So the total number of pushes and pops is linear.

## Decision Summary

| If the variation says... | Think... |
| --- | --- |
| nearest greater or smaller | monotonic stack |
| answer appears when current resolves older indexes | pop-to-answer |
| need previous and next boundary | pop gives right boundary; new top gives left boundary |
| circular array | scan one extra lap |
| sum over all subarrays by min or max | contribution ownership |
| fixed-size window max or min | monotonic deque |
| signed numbers and shortest valid subarray | prefix-sum deque |
| DP needs best value in last `k` indexes | deque as transition optimizer |
