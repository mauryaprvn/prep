# Monotonic Stack And Queue

Audience: Senior and staff interviews  
Language: Go 1.22  
Goal: learn the invariant first, then see named problems as variations of the same mechanism.

This note is intentionally not organized as a list of problem statements. The flow is:

```text
definition -> invariant -> variation -> problem family -> code
```

## Monotonic Stack: Definition

A monotonic stack is a stack that keeps its stored candidates in a sorted order after every push.

It is not sorted because sorting is the goal. It is sorted because that order makes useless candidates easy to delete.

```text
When a new value arrives:
  while the top violates the invariant:
    pop it
    record the fact that this pop just proved
  push the new value
```

![Monotonic stack as pending questions](assets/monotonic-stack-queue-recreated/pending-questions.svg)

The stack holds unresolved candidates. A pop is never just deletion; it is a proof. Depending on the variation, the proof may be:

- this index just found its next greater value,
- this bar just found its next smaller boundary,
- this valley floor just found a right wall,
- this value just learned how many subarrays it owns.

Store indexes by default. Indexes give values, distance, width, expiry, and contribution counts.

## Stack Variation 1: Choose What Future Value Resolves The Stack

**What we tweak:** the invariant.

There are two base stack shapes:

| Stack invariant | Candidates are waiting for | Pop while |
| --- | --- | --- |
| Decreasing | next greater | `a[top] < a[i]` |
| Increasing | next smaller | `a[top] > a[i]` |

![Monotonic stack direction variation](assets/monotonic-stack-queue-recreated/stack-direction-variation.svg)

**Problem sets created**

- [Next Greater Element](https://leetcode.com/problems/next-greater-element-i/)
- Next Smaller Element

The stack-order SVG uses a stable visual vocabulary:

```text
decreasing stack: [7, 4, 2], current = 5
increasing stack: [1, 5, 6], current = 2
```

Code segment for the decreasing version:

```go
// Decreasing stack: older smaller values wait for a greater value.
for len(st) > 0 && a[st[len(st)-1]] < a[i] {
	j := st[len(st)-1]
	st = st[:len(st)-1]
	ans[j] = a[i]
}
st = append(st, i)
```

To create the increasing version, only the comparison flips:

```diff
- for len(st) > 0 && a[st[len(st)-1]] < a[i] {
+ for len(st) > 0 && a[st[len(st)-1]] > a[i] {
```

## Stack Variation 2: Choose When The Answer Is Known

**What we tweak:** when the answer becomes known.

![Three monotonic answer timings](assets/monotonic-stack-queue-recreated/answer-timing.svg)

| Timing | Meaning | Problem sets created |
| --- | --- | --- |
| Answer while popping | Current value resolves older indexes | Next Greater, [Daily Temperatures](https://leetcode.com/problems/daily-temperatures/) |
| Answer before pushing | After cleanup, top is nearest previous boundary | Previous Greater, Previous Smaller |
| Answer from front | This is no longer a stack; it is a deque | Sliding Window Maximum |

The same stack order can create either a next problem or a previous problem depending on when you read the answer.

```text
decreasing + answer while popping  -> next greater
increasing + answer while popping  -> next smaller
decreasing + peek before pushing   -> previous greater
increasing + peek before pushing   -> previous smaller
```

For previous greater, the stack is decreasing. Before pushing `a[i]`, remove everything `<= a[i]`. After that cleanup, the top is the nearest value to the left that is still greater than `a[i]`.

Code segment for previous greater:

```go
for len(st) > 0 && a[st[len(st)-1]] <= a[i] {
	st = st[:len(st)-1]
}
if len(st) > 0 {
	ans[i] = st[len(st)-1] // or a[st[len(st)-1]], depending on output
} else {
	ans[i] = -1
}
st = append(st, i)
```

Diff from next greater:

```diff
- for len(st) > 0 && a[st[len(st)-1]] < a[i] {
-     j := st[len(st)-1]
-     st = st[:len(st)-1]
-     ans[j] = a[i]
- }
- st = append(st, i)
+ for len(st) > 0 && a[st[len(st)-1]] <= a[i] {
+     st = st[:len(st)-1]
+ }
+ if len(st) > 0 {
+     ans[i] = st[len(st)-1]
+ } else {
+     ans[i] = -1
+ }
+ st = append(st, i)
```

Daily Temperatures is not a new algorithm. It is Next Greater Element where the recorded answer is distance instead of value.

```text
Next Greater:
  ans[j] = a[i]

Daily Temperatures:
  ans[j] = i - j
```

## Stack Variation 3: Circular stack

**What we tweak:** the right boundary.

In a normal array, index `i` only sees:

```text
i+1, i+2, ..., n-1
```

In a circular array, index `i` sees one extra lap:

```text
i+1, ..., n-1, 0, 1, ..., i-1
```

![Circular next greater element intuition](assets/monotonic-stack-queue-recreated/circular-ring-next-greater.svg)

**Problem set created**

- Next Greater Element II

The invariant does not change. A decreasing stack still waits for next greater. Only the scan space changes from `n` positions to `2n` virtual positions.

Code segment:

```go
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
```

Diff from plain next greater:

```diff
- for i := 0; i < n; i++ {
-     use i directly
+ for i := 2*n - 1; i >= 0; i-- {
+     idx := i % n
+     write answers only when i < n
```

## Stack Variation 4: Use A Pop To Reveal Both Boundaries

**What we tweak:** the pop now gives one boundary, and the new stack top gives the other.

Histogram is just the increasing-stack version of next smaller. Bars in the stack are waiting for the next smaller bar on the right. When a smaller bar arrives, it resolves taller bars.

For a popped bar:

```text
right boundary = current index
left boundary  = new stack top after pop
width          = right - left - 1
```

![Histogram increasing stack intuition](assets/monotonic-stack-queue-recreated/histogram-increasing-stack-intuition.svg)

![Histogram rectangle boundaries](assets/monotonic-stack-queue-recreated/histogram-boundary.svg)

**Problem sets created**

- Largest Rectangle in Histogram
- Maximal Rectangle
- Subarray With Elements Greater Than Threshold

The important shift is that the answer is not "the next smaller value." The answer is a region where the popped bar is the limiting height.

Code segment:

```go
for len(st) > 0 && h[st[len(st)-1]] > curr {
	top := st[len(st)-1]
	st = st[:len(st)-1]

	left := -1
	if len(st) > 0 {
		left = st[len(st)-1]
	}

	width := i - left - 1
	best = max(best, h[top]*width)
}
st = append(st, i)
```

Diff from next smaller:

```diff
- ans[top] = h[i]              // current value is the answer
+ left := -1
+ if len(st) > 0 {
+     left = st[len(st)-1]
+ }
+ width := i - left - 1
+ best = max(best, h[top]*width)
```

## Stack Variation 5: Treat A Popped Valley As Trapped Water

**What we tweak:** instead of smaller boundaries around a tall bar, use taller boundaries around a valley floor.

Rain water is the reverse of histogram:

| Histogram | Trapping Rain Water |
| --- | --- |
| Increasing stack | Decreasing stack |
| Tall bars wait for next smaller | Low floors wait for next taller |
| Popped bar is rectangle height | Popped bar is water floor |
| New top is previous smaller | New top is left wall |
| Current index is next smaller | Current index is right wall |

![Trapping rain water as reverse histogram intuition](assets/monotonic-stack-queue-recreated/trapping-rain-4-1-3-pop.svg)

**Problem set created**

- Trapping Rain Water

The pop computes a horizontal water slab:

```text
width = right - left - 1
depth = min(leftWall, rightWall) - floor
```

Code segment:

```go
for len(st) > 0 && h[st[len(st)-1]] < h[i] {
	floor := st[len(st)-1]
	st = st[:len(st)-1]
	if len(st) == 0 {
		break
	}

	left := st[len(st)-1]
	width := i - left - 1
	depth := min(h[left], h[i]) - h[floor]
	total += width * depth
}
st = append(st, i)
```

Diff from histogram:

```diff
- increasing stack: pop while h[top] > current
- area = h[top] * width
+ decreasing stack: pop while h[top] < current
+ depth = min(h[left], h[i]) - h[floor]
+ water += width * depth
```

## Stack Variation 6: Turn Boundaries Into Contribution Counts

**What we tweak:** the meaning of the boundaries.

Before this variation, boundaries were used to return a direct answer:

```text
next greater value
next smaller value
rectangle width
water slab width
```

Now the boundaries define an ownership region. Instead of asking "what is the answer for index `i`?", ask:

```text
For how many subarrays is a[i] the chosen minimum or maximum?
```

That changes the problem from enumerating subarrays to summing each index's contribution once.

For subarray minimums, index `i` owns every subarray whose start and end stay inside its smaller boundaries. If the subarray crosses a smaller value, `a[i]` is no longer the minimum, so ownership stops at those boundaries.

```text
left choices  = i - prevSmaller(i)
right choices = nextSmaller(i) - i
contribution  = a[i] * left choices * right choices
```

This solves problems that ask for an aggregate over all subarrays where the min or max matters. Brute force sees `O(n^2)` subarrays. Contribution counting sees each index once and asks how many of those subarrays it represents.

![Subarray minimum contribution region](assets/monotonic-stack-queue-recreated/contribution-region.svg)

**Problem sets created**

- Sum of Subarray Minimums
- Sum of Subarray Maximums
- Sum of Subarray Ranges
- Maximum Subarray Min-Product

Duplicates are part of the algorithm, not a detail. Use one strict side and one non-strict side so exactly one equal value owns each subarray.

Code segment:

```go
leftCount := i - prevLess[i]
rightCount := nextLessEq[i] - i
ans += a[i] * leftCount * rightCount
```

Diff from histogram:

```diff
- compute one best rectangle when an index is popped
+ compute how many subarrays each index owns
+ contribution = value * left choices * right choices
+ use asymmetric equality to avoid duplicate ownership
```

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

## Monotonic Queue: Definition

A monotonic queue is the same candidate-list idea, but with access to both ends.

The back-pop is for monotonicity. The new candidate removes older candidates from the back when they are dominated and can no longer become the answer.

The front-pop is for invalidation. What "invalid" means depends on the variation:

| Variation | Why the front pops |
| --- | --- |
| Fixed-size sliding window | The index fell out of the window |
| Prefix-sum shortest subarray | The start already produced a valid shortest length with the current end |
| DP transition window | The index fell out of the allowed transition range |

So do not read every queue problem as "just keep popping the front." A monotonic deque has two independent removals:

```text
front pop = candidate is no longer usable
back pop  = candidate is dominated by the new arrival
```

For the fixed-size sliding-window maximum, the loop is:

```text
at the start of each step:
  pop front while index is out of range      // window violation

before pushing the new index:
  pop back while the new value dominates old candidates  // monotonicity

after the first full window exists:
  read the answer from the front
```

For maximum queries, the deque is decreasing from front to back. The front is the current maximum.

## Queue Variation 1: Add Fixed-Window Expiry

**What we tweak:** candidates can become invalid because they leave the window.

This is the classic monotonic deque. The picture is not the ordinary two-pointer solution. It shows both deque removals:

```text
pop front -> old index violates the fixed window
pop back  -> new value breaks monotonic order by dominating smaller tail values
```

![Monotonic deque expiry example for k equals 3](assets/monotonic-stack-queue-recreated/deque-window-expiry-k3.svg)

Concrete monotonic-deque example:

```text
a = [1, 3, -1, -3, 5], k = 3, i = 4

valid window indexes = [2, 3, 4]
deque before expiry  = [(1,3), (2,-1), (3,-3)]

front (1,3) expires because dq[0] <= i-k
  dq[0] = 1
  i-k   = 1

after expiry = [(2,-1), (3,-3)]
5 removes smaller tail candidates -1 and -3 from the back
after push   = [(4,5)]
```

**Problem sets created**

- Sliding Window Maximum
- Sliding Window Minimum

The stack becomes a deque because old candidates may expire from the left while new candidates still enter from the right.

Code segment:

```go
for len(dq) > 0 && dq[0] <= i-k {
	dq = dq[1:] // front pop: window violation
}
for len(dq) > 0 && a[dq[len(dq)-1]] < a[i] {
	dq = dq[:len(dq)-1] // back pop: monotonicity
}
dq = append(dq, i)
if i >= k-1 { // emit only after the first full window exists
	ans = append(ans, a[dq[0]])
}
```

Diff from stack:

```diff
- only pop from the top/back when dominated
+ also pop from the front when an index expires
```

## Queue Variation 2: Use Prefix Sums As Candidate Starts

**Problem we are trying to solve**

> Given an integer array `nums`, possibly with negative values, and an integer `K`, find the length of the shortest non-empty contiguous subarray whose sum is at least `K`. Return `-1` if no such subarray exists.

This problem has two natural methods. They are not the same technique.

| Method | When it works | Core state | Why |
| --- | --- | --- | --- |
| Normal sliding window | Only when every number is non-negative | `left`, `right`, `sum` | Expanding right never decreases the sum; moving left never increases it unpredictably. |
| Prefix-sum monotonic deque | Works with negative numbers too | deque of prefix-sum indexes | Prefix sums turn every subarray into `prefix[end] - prefix[start]`, so the deque can keep only the useful starts. |

The variation we are learning here is the second method: replace "deque stores candidate max values" with "deque stores candidate start boundaries."

**What we tweak**

In fixed-window maximum, a deque entry points into the original array:

```text
dq entry j means:
  a[j] is a candidate maximum for the current window
```

Here a deque entry points into the prefix array:

```text
dq entry j means:
  prefix[j] is a candidate start boundary
```

Then a current prefix index `i` is the end boundary. A subarray from `j` to `i-1` has sum:

```text
sum(j..i-1) = prefix[i] - prefix[j]
```

So the question becomes:

```text
For current end i, which earlier start j gives:
  prefix[i] - prefix[j] >= K
with the smallest length:
  i - j
```

**Method 1: normal sliding window for non-negative numbers**

If all values are non-negative, a plain window works:

```text
expand right:
  sum increases or stays the same

shrink left:
  sum decreases or stays the same
```

That monotonic behavior lets us greedily shrink once the sum reaches `K`.

Code shape:

```go
left, sum, best := 0, 0, len(nums)+1
for right := 0; right < len(nums); right++ {
	sum += nums[right]
	for sum >= k {
		best = min(best, right-left+1)
		sum -= nums[left]
		left++
	}
}
```

This fails when negative numbers are allowed. Adding a value on the right can reduce the sum, and removing a value on the left can increase the sum. The window no longer moves with a predictable direction.

Example:

```text
nums = [2, -1, 2], K = 3

right expansion:
  2        sum = 2
  2 + -1   sum = 1   // expanding decreased the sum
  2 + -1 + 2 = 3
```

That is why we need the prefix-deque method.

**Method 2: prefix-sum monotonic deque for signed numbers**

Use prefix sums:

```text
nums = [2, -1, 2, 1], K = 3

prefix[0] = 0
prefix[1] = 2
prefix[2] = 1
prefix[3] = 3
prefix[4] = 4
```

The tension is simple:

```text
To make the sum reach K:
  prefer a small prefix[start]

To make the subarray short:
  prefer a large start index
```

So the data structure has to track both ideas at the same time: small prefix sums, but also starts that are as far right as possible. This is why a deque is a good fit. It stores candidate prefix indexes, and it lets us remove from the front when a candidate has already produced its best answer, and from the back when a new candidate makes older candidates useless.

The deque invariant is:

```text
indexes increase from front to back
prefix values also increase from front to back
```

Why increasing prefix values? Because a later prefix index with a smaller or equal prefix sum dominates an earlier one.

```text
old start j1, new start j2

j1 < j2
prefix[j1] >= prefix[j2]
```

For any future end:

```text
prefix[end] - prefix[j2] >= prefix[end] - prefix[j1]
end - j2 < end - j1
```

The later start `j2` gives an equal-or-larger sum and a shorter window. So `j1` should be removed. This is the back-pop rule:

```text
while prefix[dq.back] >= prefix[current]:
  pop back
```

That is the monotonic part of the deque.

Now use the front to find answers. For the current prefix index `i`, the front is the smallest prefix sum among the remaining candidates, so it is the easiest start to make valid:

```text
prefix[i] - prefix[dq.front] >= K
```

If that condition is true, we found a valid subarray:

```text
start = dq.front
end   = i
len   = i - dq.front
```

Then we pop that start from the front. Why? Because this is the shortest subarray that can ever use that exact start. Any future end would be farther right and would only make the length larger.

After popping one valid start, we check the next front. The next candidate is later, so if it is also valid for the same `i`, it gives a shorter answer. That is the core reason the loop keeps popping from the front while the sum condition holds.

The two ends now have clean meanings:

```text
front pop:
  current prefix has made this start valid
  record length
  remove it because future endings only make it longer

back pop:
  current prefix is a better future start than older tail candidates
  remove those dominated starts

push back:
  current prefix becomes a candidate start for future endings
```

Concrete trace:

```text
nums   = [2, -1, 2, 1], K = 3
prefix = [0, 2, 1, 3, 4]

i = 2, prefix = 1
  deque had prefix 2 at index 1
  current prefix 1 is later and smaller
  pop index 1 from the back

i = 3, prefix = 3
  prefix[3] - prefix[0] = 3
  valid length = 3
  pop index 0 from the front

i = 4, prefix = 4
  prefix[4] - prefix[2] = 3
  valid length = 2
  pop index 2 from the front
```

This gives the shortest valid subarray length `2`.

![Prefix sum deque trace with prefix indexes](assets/monotonic-stack-queue-recreated/prefix-deque-example-trace.svg)

Algorithm shape:

```text
1. Build prefix sums.
2. Scan prefix index i from 0 to n.
3. While the front gives prefix[i] - prefix[front] >= K:
   update best length and pop front.
4. While the back has prefix[back] >= prefix[i]:
   pop back because i is a better future start.
5. Push i.
```

This is the first queue variation where `K` is not a window size. `K` is a sum threshold. The deque is not expiring old indexes by distance; it is removing candidates because they have either produced their best answer or have been dominated by a newer prefix.

Code segment:

```go
// i is a prefix index: subarray end boundary first, future start boundary second.
for len(dq) > 0 && prefix[i]-prefix[dq[0]] >= int64(k) {
	best = min(best, i-dq[0])
	dq = dq[1:] // this start has produced its shortest possible answer
}

for len(dq) > 0 && prefix[dq[len(dq)-1]] >= prefix[i] {
	dq = dq[:len(dq)-1] // new prefix is a better future start
}

dq = append(dq, i)
```

Diff from fixed-window maximum:

```diff
- deque stores indexes into nums
- front pop means index expired from window size k
- back pop compares nums[index]
+ deque stores indexes into prefix
+ front pop means this start has produced its shortest answer
+ back pop compares prefix[index]
+ k is a sum threshold, not a window length
```

**Problem sets created**

```text
Shortest Subarray With Sum At Least K
Minimum length subarray with signed numbers
Prefix-sum optimization where lower starts dominate higher starts
```

**Mental checkpoint**

```text
Normal sliding window:
  stores one current window
  works only when numbers are non-negative

Prefix monotonic deque:
  stores many candidate starts
  removes starts that are worse forever
  works even when numbers are negative
```

## Queue Variation 3: Keep The Best DP Transition In The Window

**Problem we are trying to solve**

> Given an integer array `nums` and an integer `k`, compute a best score where each state `i` may transition only from one of the previous `k` states. The local question is: among valid previous indexes `j` where `i-k <= j < i`, which `dp[j]` is best?

This is the shape behind problems like **Jump Game VI** and **Constrained Subsequence Sum**.

**What we tweak:** the deque front is no longer a raw array maximum. It is the best dynamic-programming state inside a moving transition window.

![DP transition window monotonic deque](assets/monotonic-stack-queue-recreated/dp-transition-window-deque.svg)

The recurrence has the shape:

```text
dp[i] = nums[i] + best dp[j], where i-k <= j < i
```

The deque stores candidate previous indexes `j`. Its invariant is decreasing by `dp[j]`, so the front is always the best transition source still inside the allowed range.

This is Sliding Window Maximum with one extra layer:

```text
Sliding Window Maximum:
  front gives max a[j]

DP window maximum:
  front gives max dp[j]
  dp[i] is computed from that front
```

The two removals have familiar meanings:

```text
front pop:
  j < i-k
  this candidate is too old to transition into i

back pop:
  dp[back] <= dp[i]
  the new state is better for all future transitions
```

**Problem sets created**

- Jump Game VI
- Constrained Subsequence Sum

**Problem statement for this code segment**

> Given `nums` and `k`, compute `dp[i]` from the best previous `dp[j]` where `j` is within the last `k` indexes. Keep the best valid transition source at the deque front.

Code segment:

```go
if len(dq) > 0 && dq[0] < i-k {
	dq = dq[1:]
}
dp[i] = nums[i]
if len(dq) > 0 && dp[dq[0]] > 0 {
	dp[i] += dp[dq[0]]
}
for len(dq) > 0 && dp[dq[len(dq)-1]] <= dp[i] {
	dq = dq[:len(dq)-1]
}
dq = append(dq, i)
```

Diff from sliding maximum:

```diff
- deque compares a[index]
- output a[dq[0]]
+ deque compares dp[index]
+ dp[i] reads dp[dq[0]] as the best transition source
```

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
