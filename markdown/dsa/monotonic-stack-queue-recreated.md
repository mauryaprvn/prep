# Monotonic Stack And Queue

Audience: Senior and staff interviews  
Language: Go 1.22  
Goal: learn the invariant first, then see named problems as variations of the same mechanism.

This note is intentionally not organized as a list of problem statements. The flow is:

```text
definition -> invariant -> variation -> problem family -> code
```

## Monotonic Stack: Definition

A monotonic stack holds the indexes whose answer is still pending, ordered by value so the one candidate that can still matter sits on top. The engine is a single rule: when a new value arrives, it resolves every pending entry it beats. Pop those; they just found their answer.

![The engine: a value resolves what it beats](assets/monotonic-stack-queue-recreated/msq-01-engine.svg)

That is the whole mechanism. Every problem below is the same loop:

```text
for each index i in scan order:
    while the top is beaten by a[i]:
        pop it        // someone got resolved here
    push i
```

Two habits before the variations:

- **Store indexes, not values.** An index still gives you `a[i]`, and it also gives position, which you need for distance, width, and expiry. A bare value can't.
- **Decreasing or increasing picks greater or smaller.** A stack kept decreasing (pop while `a[top] < a[i]`) hunts the next *greater*; flip the operator to `>` and the same code hunts the next *smaller*. That one character is the only difference, so the rest of this note stays on *greater* and you flip when you want *smaller*.

That leaves two real questions, and they are the next two variations: who resolves whom, and which way you walk.

## Stack Variation 1: the current resolves the stack

Start with the simplest use of the engine, walking left to right. When the current value pops the shorter bars under it, it is sitting to their right and it is bigger, so it is exactly their **next greater**. Write the answer the moment you pop.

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

What you write is a free choice. Daily Temperatures keeps this loop untouched and writes the distance instead of the value:

```diff
- ans[j] = a[i]     // next greater value
+ ans[j] = i - j    // days until warmer
```

Whatever is still on the stack at the end never met a bigger value, so give those the default (`-1`, or `0` for Daily Temperatures).

**Problems:** Next Greater Element, Next Smaller Element (flip to `>`), Daily Temperatures.

## Stack Variation 2: the survivor resolves the current

Same walk, same stack. Change one line: stop writing the answer when you pop. Pop the tops that are too short to matter, and when the popping stops, whoever survives on top is the nearest taller bar to the current index's **left**. That survivor is the current index's **previous greater**.

![Variation 2: the survivor resolves the current, giving previous](assets/monotonic-stack-queue-recreated/msq-03-prev.svg)

```go
// the survivor resolves the current -> previous greater, read on the push
for i := 0; i < n; i++ {
	for len(st) > 0 && a[st[len(st)-1]] <= a[i] {
		st = st[:len(st)-1]  // too short to be a wall; discard, don't answer
	}
	if len(st) > 0 {
		ans[i] = st[len(st)-1]  // survivor is i's previous-greater
	} else {
		ans[i] = -1
	}
	st = append(st, i)
}
```

Two things moved the moment the answer flowed the other way:

- **A pop no longer means "answered."** In Variation 1 a pop handed an index its answer. Here a pop just throws away a candidate that can never be a left wall.
- **Ties flip `<` to `<=`.** Variation 1 popped on strict `<`, so equal values wait and never answer each other. Here you pop on `<=`, clearing equal tops so the survivor is strictly greater. Later, when a problem counts subarrays (Variation 6), you deliberately keep one side strict and the other non-strict so a run of equal values has exactly one owner and nothing is double counted.

**Problems:** Previous Greater and Previous Smaller. These are the left and right walls that Histogram and Rain Water are built on.

## The mirror: walk the other way

Both variations walked left to right, so the stack was always your left history. Turn around. Nothing in the engine changes, but the stack is now your *right* history, and the two roles swap sides:

![Same mechanic, opposite walk: next and previous swap](assets/monotonic-stack-queue-recreated/msq-04-mirror.svg)

- current-resolves-the-stack, walked right to left, gives **previous** (the current value now sits to the popped index's left).
- survivor-resolves-the-current, walked right to left, gives **next** (the survivor now sits to the current index's right).

So next and previous are not two algorithms. They are these two mechanics walked in opposite directions, which means every result has two routes and you take whichever the problem makes convenient. The next section keeps the mechanic and stretches only the reach: in a circular array, an index that finds nothing bigger on its right keeps looking by wrapping to the front.

## Stack Variation 3: circular reach

Keep Variation 1 exactly: the current resolves the stack, giving next greater. Change one thing, the reach. In a normal array an index that never meets a bigger value simply has no answer. In a circular array it keeps looking past the end, wrapping to the front.

![Variation 3: circular reach, an index wraps to the front](assets/monotonic-stack-queue-recreated/msq-05-circular.svg)

The trick is to pretend the array is written twice and walk `2n` positions, mapping each one back with `idx := i % n`. The second lap is not new data. It is the wrap, handing every index still waiting one more chance to be resolved.

```text
real cells:  a = [1, 2, 1]
walk i:      0 1 2 | 3 4 5
idx = i % n: 0 1 2 | 0 1 2
```

One rule keeps it honest: **push only on the first lap.** The second lap exists to resolve leftovers, not to add new waiters.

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

**The mirror route.** Next has two routes (the mirror above), so you can also walk right to left with Variation 2's survivor mechanic: the virtual lap scanned first preloads the wrapped right side, then the real lap reads each survivor. Same answer; pick whichever reads clearer to you.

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

**Problem:** Next Greater Element II.

## Stack Variation 4: one pop, both boundaries

A monotonic stack can hand you both the boundaries ( previous smaller , next smaller or previous greater/ next greater) from a single pop, and that is exactly what Largest Rectangle in Histogram needs.

Keep an increasing stack of bar indices: push while bars rise. When a shorter bar `h[i]` arrives, it pops the taller bars stacked above it. Watch what one pop reveals about the popped bar `top`:

- the current bar `i` is the first shorter bar to its right, so it is `top`'s **next smaller** (right boundary).
- the bar left exposed underneath is the nearest shorter bar to its left, so it is `top`'s **previous smaller** (left boundary).

Both walls, from one event. So `top` is the tallest a rectangle can stand across the strip strictly between them:

```text
width = right - left - 1 = i - left - 1
area  = h[top] * width
```

![Variation 4: one pop reveals both boundaries](assets/monotonic-stack-queue-recreated/msq-11-histogram.svg)

The same event on the stack: `h[i] = 2` arrives, the top (`i = 2, h = 5`) pops, and the entry underneath (`i = 0, h = 3`) surfaces as the popped bar's left wall.

![Variation 4: stack view at the pop of index 2](assets/monotonic-stack-queue-recreated/msq-13-histogram-stack.svg)

In the previous/next language from before: in an increasing stack, the current element is the popped bar's next-smaller, and the newly exposed top is its previous-smaller. That is the whole section. The rectangle can even run *under* taller bars: in `[3, 6, 5, 2]`, popping the 5 gives left wall 3 and right wall 2, so its height-5 rectangle spans the 6 as well, width 2, area 10.

Flush tip: walk one extra step with a virtual height of `0`, so the last standing bars still get popped and bounded.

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

**Problems:** Largest Rectangle in Histogram, Maximal Rectangle (run this once per row), Subarray With Elements Greater Than Threshold.

## Stack Variation 5: the mirror, trapping rain water

Flip Variation 4. Histogram hunted *smaller* walls around a *tall* bar, and the bar was the rectangle's height. Rain water hunts *taller* walls around a *low* floor, and the floor holds water up to the shorter wall. Same one-pop-both-boundaries move, with a decreasing stack instead of an increasing one.

Keep a decreasing stack: push while bars fall. When a taller bar `h[i]` arrives, it pops the low bars, the valley floors. For each popped floor:

- the current bar `i` is the next taller bar (right wall).
- the newly exposed top is the previous taller bar (left wall).
- the water resting on this floor is `min(leftWall, rightWall) - floor` deep and `i - left - 1` wide.

![Variation 5: the mirror, trapping rain water](assets/monotonic-stack-queue-recreated/msq-12-rainwater.svg)

The same event on the stack: `h[i] = 3` arrives, the top (`i = 1, h = 1`, the floor) pops, and the entry underneath (`i = 0, h = 4`) surfaces as the left wall.

![Variation 5: stack view at the pop of the valley floor](assets/monotonic-stack-queue-recreated/msq-14-rainwater-stack.svg)

The two problems are exact mirrors, and the mirror is the whole point:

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

**Problem:** Trapping Rain Water.

### One run or two: the duplicate question

The single run works here because histogram and rain water only want an *aggregate*, the largest area or the total water. A tie between equal heights cannot move that total, so you never care which of two equal bars owns a shared strip. Popping on strict `>` (or `<`) and letting the last equal bar sweep the full width is fine.

The moment each element must own an *exact* region, that tolerance breaks. In the next section you count, for every index, how many subarrays it is the minimum of. Now a run of equal values would have two bars both claim the shared subarrays, and you would double count. So you stop using one run and take two: a next-smaller pass and a previous-smaller pass, with one comparison strict (`<`) and the other non-strict (`<=`), so a run of equal values has exactly one owner. That asymmetry is the whole subject of Variation 6.

## Stack Variation 6: count the subarrays an index owns

Variations 1 and 2 already give every index its nearest smaller value on each side, and Variation 4 folded that pair into one rectangle's width. Read the pair differently here. Those two smaller neighbors are the farthest a subarray can stretch and still keep `a[i]` as its minimum: reach past the smaller value on either side and something smaller takes over. So the boundaries are not a width to measure, they are two independent amounts of room.

![Variation 6: the subarrays an index is the minimum of](assets/monotonic-stack-queue-recreated/msq-06-contribution.svg)

The same event on the next-smaller stack. `h[i] = 1` arrives at `i = 4` and unwinds the stack: it pops `i = 3, h = 5` first, then `i = 2, h = 3` (the ownership target). After 3 is off, the entry underneath (`i = 0, h = 1`) is 3's previous smaller, and the arriving `i = 4` is its next smaller. Both walls are locked in the same event.

![Variation 6: stack view at index 2's finalization](assets/monotonic-stack-queue-recreated/msq-15-contribution-stack.svg)

Count that room. The start can sit anywhere from just past the left smaller value up to `i`, and the end anywhere from `i` up to just before the right smaller value. The distance to each smaller neighbor is exactly how many positions that endpoint has, so multiply the two:

```text
left choices  = i - prevSmaller(i)   // start room; if none on the left,  prevSmaller = -1
right choices = nextSmaller(i) - i   // end room;   if none on the right, nextSmaller = n
owned         = left choices * right choices
```

The `-1` and `n` are the array's two edges: imaginary walls bolted just off each end that count as smaller than anything. They sit on opposite sides, so a missing boundary is `-1` on the left but `n` on the right (never `-1` there, which would make the right count negative).

Every owned subarray has `a[i]` as its minimum, so `a[i]` adds `a[i] * left * right` to a sum over all subarray minimums. Total it across all indexes and you are done.

```go
// prevLess (strict) and nextLessEq come from the Variation 1 and 2 loops
for i := 0; i < n; i++ {
	left := i - prevLess[i]
	right := nextLessEq[i] - i
	ans += a[i] * left * right   // add modulo for Sum of Subarray Minimums
}
```

This is the whole reason to count instead of enumerate. Brute force visits all `O(n^2)` subarrays and takes each minimum. Here each index is visited once and asked "how many subarrays do I win?" for `O(n)` total.

One rule keeps it exact when values repeat, and it is worth seeing why. Take `a = [1, 1]`, which has three subarrays. If every `1` looks for a *strictly* smaller value on both sides, each one sees open space in both directions and grabs the shared subarray:

```text
a = [1, 1]     subarrays: (0,0)=[1]  (1,1)=[1]  (0,1)=[1,1]
               nothing is strictly smaller than 1, so on both sides
               prevSmaller = -1  and  nextSmaller = n = 2  for every index

i = 0:  left = 0 - (-1) = 1,  right = 2 - 0 = 2,  owned = 1 * 2 = 2   -> (0,0), (0,1)
i = 1:  left = 1 - (-1) = 2,  right = 2 - 1 = 1,  owned = 2 * 1 = 2   -> (0,1), (1,1)

total owned = 4, but there are only 3 subarrays: (0,1) is claimed by both
```

Break the tie by making one side strict and the other not: previous strictly smaller (`<`) on the left, next smaller-or-equal (`<=`) on the right. Now an equal neighbor blocks one direction, so only the rightmost `1` in a run keeps the shared subarray:

```text
prevSmaller keeps < (strict)      -> still -1 for both
nextSmaller now uses <= (equal counts) -> nextSmaller(0) = 1,  nextSmaller(1) = 2

i = 0:  left = 0 - (-1) = 1,  right = 1 - 0 = 1,  owned = 1 * 1 = 1   -> (0,0)
i = 1:  left = 1 - (-1) = 2,  right = 2 - 1 = 1,  owned = 2 * 1 = 2   -> (0,1), (1,1)

total owned = 3, each subarray once
```

Exactly one equal element owns each subarray. Swap smaller for larger and the same asymmetry flips the whole thing to maximums.

**Problems:** Sum of Subarray Minimums, Sum of Subarray Maximums, Sum of Subarray Ranges (max sum minus min sum), Maximum Subarray Min-Product.

## Stack Variation 7: Answer A Stream With Compressed Summaries

**What we tweak:** the input model.

So far, the array was available all at once. The stack could store indexes and fill `ans[j]` later when a resolver arrived.

In an online problem, values arrive one at a time and the caller expects an answer immediately. You cannot wait for a later full pass, and you often do not need to remember every dominated item individually.

The stack changes from:

```text
index stack:
  store unresolved positions
  pop index j
  write ans[j]
```

to:

```text
summary stack:
  store compressed survivor groups
  pop a group
  merge its summary into the current answer
```

This solves streaming problems where each new value asks: "how far back can I absorb dominated history?"

Stock Span is the canonical example. It keeps a decreasing stack of `(price, span)` entries. When today's price dominates an older compressed entry, it pops that entry and adds the entry's `span` to today's answer. The returned answer is available immediately.

![Stock span compressed runs](assets/monotonic-stack-queue-recreated/stock-span-compressed-runs.svg)

**Problem sets created**

- Online Stock Span
- Asteroid Collision
- Remove K Digits
- Remove Duplicate Letters

The common idea is survivor compression. The stack stores enough summary data to answer the current query without keeping every old element.

> **Question answered by the code**
>
> For today's `price`, how many consecutive days ending today have price `<= price`?

Code segment:

```go
span := 1
for len(st) > 0 && st[len(st)-1].price <= price {
	span += st[len(st)-1].span
	st = st[:len(st)-1]
}
st = append(st, stockEntry{price: price, span: span})
```

Diff from index stack:

```diff
- st []int
- pop old index and write ans[old]
+ st []stockEntry
+ pop old summary and add old span to today's answer
```

## Stack Problem Set: Code

### Next Greater Element

> **Problem statement**
>
> Given an integer array `a`, return an array where each position contains the first value to its right that is strictly greater than `a[i]`; use `-1` if no such value exists.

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

> **Problem statement**
>
> Given daily temperatures `t`, return how many days each index must wait for a strictly warmer temperature; use `0` if no warmer day exists.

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

> **Problem statement**
>
> Given a circular integer array `a`, return the next strictly greater value for each index while moving right and wrapping at most once; use `-1` if none exists.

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

> **Problem statement**
>
> Given histogram heights `h`, where each bar has width `1`, return the largest rectangle area that can be formed inside the histogram.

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

Notes:

- `st := make([]int, 0, len(h)+1)` starts with length `0` and reserves capacity for up to `n+1` indices.
- The `+1` matches the sentinel pass:

```go
for i := 0; i <= len(h); i++ {
```

- When `i == len(h)`, `curr` becomes `0`. This fake trailing bar forces all remaining taller bars to pop, so rectangles that extend to the end of the histogram are counted.
- `make([]int, 0, len(h))` is still correct as a capacity choice because Go can grow the slice. The important part is not the capacity; the important part is keeping either the sentinel pass or an explicit cleanup loop.
- If the loop changes to `i < len(h)` and there is no cleanup loop, the code is wrong for monotonic increasing inputs such as `[2, 3, 4]`, because no smaller future bar arrives to pop the stack.

General rule:

- Do not decide cleanup based only on increasing versus decreasing, or stack versus queue.
- Ask: does an element's answer depend on a future breaker element arriving?
- If yes, unresolved elements left at the end need a sentinel pass, cleanup loop, or default answer.

Examples:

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

> **Problem statement**
>
> Given elevation heights `h`, where each bar has width `1`, return the total units of water trapped after rain.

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

> **Problem statement**
>
> Given an integer array `a`, return the sum of the minimum value of every contiguous subarray, modulo `1_000_000_007`.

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

> **Problem statement**
>
> Design a stream processor where `Next(price)` returns the number of consecutive days ending today whose prices are less than or equal to today's price.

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

A monotonic stack had one exit. A new value arrived, popped the tail it dominated, and pushed itself; the front was never touched. A monotonic queue keeps that exact tail rule and cuts a second exit at the front.

![Monotonic queue: two independent exits](assets/monotonic-stack-queue-recreated/msq-07-deque-two-exits.svg)

So there are two independent removals, and only one of them is new:

- **Back pop, for monotonicity.** Identical to the stack. A new arrival drops the tail candidates it dominates, because they can never be the answer again. If you understood the stack, you already own this half.
- **Front pop, for validity.** The front is the current answer, but it is usable only while it is still allowed. Drop it the moment it has gone out.

The front rule is the entire variation. What "gone out" means is the one knob that turns from problem to problem, and it runs from trivial to genuinely subtle:

| Problem | The front has gone out when… | How hard |
| --- | --- | --- |
| Fixed window (V1) | its index falls outside the last `k` | trivial |
| Shortest subarray ≥ K (V2) | it has already produced its shortest subarray | subtle |
| DP transition window (V3) | its index leaves the transition range | trivial |

For a maximum query the deque decreases front to back, so the front holds the current maximum. Read the answer there, but only after confirming it has not gone out.

## Queue Variation 1: expire by distance

Sliding-window maximum: report the max of every window of width `k`. This is the easy front rule.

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

**Problems:** Sliding Window Maximum, Sliding Window Minimum (flip the back comparison to `>`).

## Queue Variation 2: expire by usefulness

Here the front rule stops being about distance, and this is the variation worth slowing down for.

> Shortest non-empty subarray of `nums` (values may be negative) with sum at least `K`. Return `-1` if none exists.

**Why the plain window breaks.** With only non-negative numbers, two pointers work: extending right grows the sum, shrinking left shrinks it, so you chase the threshold in one direction. A single negative number kills that, because extending right can now *shrink* the sum, so "grow until valid, then shrink" no longer has a direction.

**Turn every subarray into two points.** Let `P[0] = 0` and `P[i] = nums[0] + ... + nums[i-1]`. Then the sum of `nums[j..i-1]` is just `P[i] - P[j]`. Fix the end at prefix index `i`. You want the closest earlier `j` with `P[i] - P[j] >= K`, that is, `P[j] <= P[i] - K`. Closest start means shortest subarray.

![Variation 2: the front expires by usefulness](assets/monotonic-stack-queue-recreated/msq-09-shortest.svg)

**Two wishes pull opposite ways.** To clear the threshold you want a small `P[j]`; to stay short you want `j` close to `i`. A deque of candidate starts serves both, and both removals are the ones you already know:

- **Back pop is the stack move.** Before pushing `i` as a future start, drop any tail `j` with `P[j] >= P[i]`. Index `i` is later (shorter windows) and its prefix is smaller-or-equal (easier to clear `K`), so it beats `j` as a start for every future end. `j` is dominated, exactly like a stack. This leaves prefixes increasing front to back.
- **Front pop is the new idea, used up rather than expired.** The front holds the smallest surviving prefix, so it is the easiest start to clear `K`. At end `i`:
  - if `P[i] - P[front] < K`, nobody behind can clear it either (their prefixes are larger), so stop.
  - if `P[i] - P[front] >= K`, record the length `i - front`, then retire the front. It did not fall out of a window. It just handed in the shortest subarray it will ever produce, because any later end is farther away and only longer. Then check the next front, which is closer to `i` and gives a shorter length if it also clears `K`.

That retire-on-success is the whole difference from Variation 1: there the front expired by *position*, here it expires by *usefulness*.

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

**Problems:** Shortest Subarray with Sum at Least K.

## Queue Variation 3: the front feeds the next state

The front rule is easy again (expire by distance). What is new is where the front's value comes from: it is a `dp` state you computed earlier, and the current state is built from it. So this variation is really "how a DP recurrence turns into a deque problem." Do the DP first; the deque comes last.

**The problem (Constrained Subsequence Sum).** Choose a non-empty subsequence of `nums` where consecutive chosen indices are at most `k` apart, and maximize its sum.

**Form the recurrence, and mind what the state means.** The tempting definition, "dp[i] = best sum using indices 0..i," cannot hold the constraint, because the rule is about the *gap between consecutive chosen elements* and "0..i" forgets which element was actually taken last. So pin the last element down:

> dp[i] = best constrained-subsequence sum that **ends exactly at i**, with i included.

Now the constraint is expressible. Since i is taken, the previous chosen index j must sit within k behind it, `i-k <= j < i`. Extend the best such predecessor, or start clean if none helps:

```text
dp[i] = nums[i] + max(0, best dp[j])   over  i-k <= j < i
```

The `max(0, ...)` is "begin a fresh subsequence at i" when every reachable predecessor is negative. The answer is `max(dp)` over all i, since the subsequence may end anywhere. (Drop the distance limit and this collapses to "just take every positive number," greedy rather than DP. The limit is exactly what creates the lookup below.)

**Now the cue for the deque.** Read the transition again: every i asks the same question, "what is the largest dp[j] in the window of the last k indices?" As i moves right, that window slides by one. That is Sliding Window Maximum, Variation 1, run on the `dp` array instead of the raw array.

![Variation 3: the deque serves the recurrence's max](assets/monotonic-stack-queue-recreated/msq-10-dp-window.svg)

The deque does not change the recurrence. It only answers that max in O(1) amortized. Order it by `dp`, decreasing front to back, so the front is the best predecessor still in range. Its two exits keep their Variation 1 meanings, now measured on `dp`:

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

**Problems:** Constrained Subsequence Sum, Jump Game VI.

## Queue Problem Set: Code

### Sliding Window Maximum

> **Problem statement**
>
> Given an integer array `a` and a window size `k`, return the maximum value in every contiguous window of length `k`.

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

> **Problem statement**
>
> Given an integer array `nums`, possibly with negative values, and an integer `k`, return the length of the shortest non-empty contiguous subarray whose sum is at least `k`; return `-1` if no such subarray exists.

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

> **Problem statement**
>
> Given an integer array `nums` and an integer `k`, choose a non-empty subsequence such that the distance between adjacent chosen indexes is at most `k`; return the maximum possible subsequence sum.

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
- each index is removed at most once from a given side,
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

The goal is to recognize the variation first. The problem name should feel like a consequence, not a prompt you memorized.
