# Monotonic Stack And Queue

## The Core Rule

Keep only candidates that can still win.

When a new element arrives:

- If it makes older candidates impossible answers, delete them.
- If an old candidate leaves the valid range, expire it.
- The remaining structure is monotonic and answer-ready.

This is why the pattern is linear: every index is inserted once and removed at most once.

## Stack Or Queue

![Stack versus queue decision guide](assets/monotonic-stack-queue/stack-vs-queue.svg)

## Monotonic Stack

Most stack problems are not the same problem. They only share the same deletion idea.

![How to read stack problem cues](assets/monotonic-stack-queue/stack-cue-decoder.svg)

### Invariant

A monotonic stack stores indexes whose answer is not fully known yet.

For next greater element:

- Stack values are decreasing from bottom to top.
- Each index is waiting for the first greater value to its right.
- Current value pops all smaller waiting values because it is their first greater value.

![Monotonic stack pop intuition](assets/monotonic-stack-queue/monotonic-stack-pop.svg)

After popping, the stack becomes valid again.

![Monotonic stack result](assets/monotonic-stack-queue/monotonic-stack-result.svg)

### Next Greater To The Right

```go
func nextGreater(nums []int) []int {
    n := len(nums)
    ans := make([]int, n)
    for i := range ans {
        ans[i] = -1
    }

    stack := []int{} // indexes, values decreasing

    for i, x := range nums {
        for len(stack) > 0 && nums[stack[len(stack)-1]] < x {
            j := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            ans[j] = x
        }
        stack = append(stack, i)
    }

    return ans
}
```

### Inequality Table

The hardest part is not the stack. It is equality.

| Need | Keep stack | Pop while |
| --- | --- | --- |
| Next greater | decreasing | `top < current` |
| Next greater or equal | strictly decreasing | `top <= current` |
| Next smaller | increasing | `top > current` |
| Next smaller or equal | strictly increasing | `top >= current` |
| Previous greater | decreasing | `top <= current`, then top is greater |
| Previous greater or equal | non-increasing | `top < current`, then top is greater/equal |
| Previous smaller | increasing | `top >= current`, then top is smaller |
| Previous smaller or equal | non-decreasing | `top > current`, then top is smaller/equal |

Rule:

> Pop values that cannot be a valid answer under the exact comparator.

### Previous Greater

```go
func previousGreater(nums []int) []int {
    n := len(nums)
    ans := make([]int, n)
    for i := range ans {
        ans[i] = -1
    }

    stack := []int{} // indexes, values decreasing

    for i, x := range nums {
        for len(stack) > 0 && nums[stack[len(stack)-1]] <= x {
            stack = stack[:len(stack)-1]
        }
        if len(stack) > 0 {
            ans[i] = nums[stack[len(stack)-1]]
        }
        stack = append(stack, i)
    }

    return ans
}
```

Why this works:

- Anything `<= x` cannot be previous greater for `x`.
- It also cannot help future elements after `x`, because `x` is newer and at least as large.
- The remaining top is nearest greater.

## Stack Family 1: Waiting Indexes

Use when current item answers older items.

Common problems:

| Problem | What it asks | Why monotonic stack fits |
| --- | --- | --- |
| Daily Temperatures | For each day, return how many days until a warmer temperature. If none exists, return `0`. | A warmer current day resolves colder waiting days. |
| Next Greater Element I | For each value from one array, find its next greater value in another array. | Precompute next greater values with a decreasing stack. |
| Next Greater Element II | For each value in a circular array, find the next greater value after wrapping. | Scan twice; current values resolve waiting indexes. |
| Online Stock Span | For each stock price, return how many consecutive previous days had price `<=` today. | Pop weaker previous prices and merge their spans. |
| Asteroid Collision | Simulate moving asteroids; opposite directions collide and smaller ones disappear. | Stack stores surviving right-moving asteroids that may collide with current left-moving asteroid. |

### Daily Temperatures

Problem statement:

Given `temperatures`, return an array `ans` where `ans[i]` is the number of days after day `i` until a warmer temperature. If no warmer day exists, `ans[i] = 0`.

Example:

```text
temperatures = [73,74,75,71,69,72,76,73]
answer       = [1, 1, 4, 2, 1, 1, 0, 0]
```

Intuition:

Think of colder days as waiting in a line for proof that a warmer day exists.

When today's temperature arrives:

- It cannot help days that are warmer than or equal to today.
- It immediately solves every previous colder day on top of the stack.
- Those solved days can leave forever because today is their first warmer day.

Why "first"? Because we process days from left to right. If day `i` is the first warmer day that popped day `j`, then no day between `j` and `i` was warm enough; otherwise `j` would already have been popped.

```go
func dailyTemperatures(temperatures []int) []int {
    n := len(temperatures)
    ans := make([]int, n)
    stack := []int{} // indexes with decreasing temperatures

    for i, temp := range temperatures {
        for len(stack) > 0 && temperatures[stack[len(stack)-1]] < temp {
            j := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            ans[j] = i - j
        }
        stack = append(stack, i)
    }

    return ans
}
```

Staff-level note:

- Do not say "use stack" only.
- Say "unresolved days wait until a warmer day appears."
- Distance requires indexes, not values.

### Circular Next Greater

Problem statement:

Given a circular array `nums`, return the next greater value for every index. Circular means after the last index, the search continues from index `0`. If no greater value exists, return `-1` for that index.

Example:

```text
nums   = [2, 1, 2, 4, 3]
answer = [4, 2, 4, -1, 4]
```

![Circular next greater scan](assets/monotonic-stack-queue/circular-next-greater.svg)

Intuition:

A normal next-greater problem gives each index a view only to the right:

```text
i -> i+1 -> i+2 -> ... -> n-1
```

A circular array gives each index one wrapped view:

```text
i -> i+1 -> ... -> n-1 -> 0 -> 1 -> ... -> i-1
```

So the "double scan" is not a trick to duplicate the answer. It is a way to give end-of-array elements the missing horizon at the front of the array.

Use this mental model:

- First pass: every index joins the waiting stack once.
- Second pass: the front of the array gets one chance to answer indexes near the end.
- Never push during the second pass, or you create duplicate waiting entries and can accidentally let an index wait for itself.

The scan length is `2*n` because no element should look more than one full circle ahead.

```go
func nextGreaterElements(nums []int) []int {
    n := len(nums)
    ans := make([]int, n)
    for i := range ans {
        ans[i] = -1
    }

    stack := []int{}
    for i := 0; i < 2*n; i++ {
        idx := i % n
        for len(stack) > 0 && nums[stack[len(stack)-1]] < nums[idx] {
            j := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            ans[j] = nums[idx]
        }
        if i < n {
            stack = append(stack, idx)
        }
    }

    return ans
}
```

## Stack Family 2: Boundary Problems

Use when each item needs the nearest smaller or greater boundary.

Common problems:

| Problem | What it asks | Why monotonic stack fits |
| --- | --- | --- |
| Largest Rectangle in Histogram | Given bar heights, find the largest rectangle area that can be formed by contiguous bars. | Each bar needs previous and next smaller boundaries. |
| Maximal Rectangle | Given a binary matrix, find the largest all-`1` rectangle. | Treat each row as a histogram and reuse largest-rectangle logic. |
| Sum of Subarray Minimums | Sum the minimum value of every contiguous subarray. | Count how many subarrays choose each element as the minimum. |
| Sum of Subarray Ranges | Sum `(max - min)` over every contiguous subarray. | Compute max contributions minus min contributions. |

### Largest Rectangle In Histogram

Problem statement:

Given `heights`, where each value is the height of a histogram bar of width `1`, return the largest rectangle area inside the histogram.

Example:

```text
heights = [2, 1, 5, 6, 2, 3]
answer  = 10
```

Intuition:

Each bar wants to know: "How far can I extend before a shorter bar blocks me?"

A taller or equal neighbor does not stop the rectangle. A shorter bar does. That means the useful boundaries for a bar are:

- nearest shorter bar on the left
- nearest shorter bar on the right

The stack keeps bars in increasing height because those bars are still open: we have not yet seen a shorter bar that closes their right boundary.

When a shorter current bar arrives, it closes rectangles for taller bars on the stack. For each popped bar:

```text
height = popped bar height
right boundary = current index
left boundary = new stack top after pop
```

Invariant:

- Stack holds indexes with increasing heights.
- When a shorter bar appears, it becomes the right boundary for taller bars.
- After popping a bar, the new stack top is its left smaller boundary.

```go
func largestRectangleArea(heights []int) int {
    heights = append(heights, 0) // sentinel flushes remaining bars
    stack := []int{}             // indexes, heights increasing
    best := 0

    for i, h := range heights {
        for len(stack) > 0 && heights[stack[len(stack)-1]] > h {
            top := stack[len(stack)-1]
            stack = stack[:len(stack)-1]

            leftLess := -1
            if len(stack) > 0 {
                leftLess = stack[len(stack)-1]
            }

            height := heights[top]
            width := i - leftLess - 1
            best = max(best, height*width)
        }
        stack = append(stack, i)
    }

    return best
}
```

Key derivation:

```text
right boundary = current index i
left boundary = stack top after pop
width = right - left - 1
```

### Contribution View

Some hard problems ask for the sum across all subarrays. You cannot enumerate subarrays. Instead, count how many subarrays choose each element as the minimum or maximum.

![Contribution boundaries](assets/monotonic-stack-queue/contribution-boundaries.svg)

For element `arr[i]` as a minimum:

```text
left choices  = i - previousLessIndex
right choices = nextLessOrEqualIndex - i
contribution  = arr[i] * left choices * right choices
```

The strict/non-strict split prevents duplicate values from being counted twice.

Intuition:

In histogram problems, a boundary tells you the widest rectangle for one bar. In contribution problems, boundaries tell you how many subarrays one element owns.

For `arr[i]` as a minimum:

- It can be the minimum for any subarray starting after the previous smaller element.
- It can remain the minimum until the next smaller-or-equal element.
- Every valid start can pair with every valid end.

That is why the count is multiplication, not addition.

### Sum Of Subarray Minimums

Problem statement:

Given an array `arr`, find the sum of the minimum value of every non-empty contiguous subarray. Return the result modulo `1e9+7`.

Example:

```text
arr       = [3, 1, 2, 4]
subarray minimums sum = 17
```

Intuition:

Do not list subarrays. Assign every subarray to the index that owns its minimum.

The only hard part is duplicates. For `[2, 2]`, both indexes could claim the subarray `[2, 2]`. To avoid double counting, force ownership to one side:

- left boundary uses previous strictly less
- right boundary uses next less or equal

This says: among equal minimums, the leftmost or rightmost representative owns the subarray depending on your strict/non-strict choice. The code below assigns ownership consistently.

For duplicates, use:

- previous strictly less: pop `>=`
- next less or equal: pop `>`

```go
func sumSubarrayMins(arr []int) int {
    const mod = 1_000_000_007
    n := len(arr)
    left := make([]int, n)
    right := make([]int, n)

    stack := []int{}
    for i := 0; i < n; i++ {
        for len(stack) > 0 && arr[stack[len(stack)-1]] >= arr[i] {
            stack = stack[:len(stack)-1]
        }
        if len(stack) == 0 {
            left[i] = i + 1
        } else {
            left[i] = i - stack[len(stack)-1]
        }
        stack = append(stack, i)
    }

    stack = []int{}
    for i := n - 1; i >= 0; i-- {
        for len(stack) > 0 && arr[stack[len(stack)-1]] > arr[i] {
            stack = stack[:len(stack)-1]
        }
        if len(stack) == 0 {
            right[i] = n - i
        } else {
            right[i] = stack[len(stack)-1] - i
        }
        stack = append(stack, i)
    }

    ans := 0
    for i, x := range arr {
        ans = (ans + int(int64(x)*int64(left[i])*int64(right[i])%mod)) % mod
    }
    return ans
}
```

Interview point:

> The duplicate policy assigns equal-value subarrays to exactly one representative index.

## Stack Family 3: Lexicographic Or Removal Problems

Use when you can delete earlier worse characters/digits because a better later character is available.

Common problems:

| Problem | What it asks | Why monotonic stack fits |
| --- | --- | --- |
| Remove K Digits | Remove exactly `k` digits from a numeric string to make the smallest possible number. | Pop larger previous digits when a smaller current digit can replace them. |
| Remove Duplicate Letters | Remove duplicate letters so every letter appears once and the result is lexicographically smallest. | Pop larger previous letters only if they appear again later. |
| Create Maximum Number | Pick digits from two arrays while preserving internal order to form the largest number. | Build best subsequences by popping weaker previous digits. |

### Remove K Digits

Problem statement:

Given a string `num` and integer `k`, remove exactly `k` digits so the remaining number is as small as possible. Return `"0"` if all digits are removed or only leading zeros remain.

Example:

```text
num = "1432219", k = 3
answer = "1219"
```

Intuition:

For the smallest number, earlier digits matter more than later digits. If a large digit is sitting before a smaller digit, and you still have removals left, delete the large digit.

Example:

```text
1432219
 ^
4 is before 3, and 3 is smaller.
Remove 4 because making the prefix smaller is more valuable than saving 4.
```

The stack is the best prefix you can build with the removals used so far.

```go
func removeKdigits(num string, k int) string {
    stack := []byte{}

    for i := 0; i < len(num); i++ {
        c := num[i]
        for k > 0 && len(stack) > 0 && stack[len(stack)-1] > c {
            stack = stack[:len(stack)-1]
            k--
        }
        stack = append(stack, c)
    }

    for k > 0 && len(stack) > 0 {
        stack = stack[:len(stack)-1]
        k--
    }

    start := 0
    for start < len(stack) && stack[start] == '0' {
        start++
    }
    if start == len(stack) {
        return "0"
    }
    return string(stack[start:])
}
```

Invariant:

- Stack is the smallest prefix possible after the deletions used so far.
- Pop a larger previous digit if a smaller current digit can take its place.

## Monotonic Queue

### Invariant

A monotonic queue stores valid candidate indexes for a moving range.

For sliding window maximum:

- Indexes are inside the current window.
- Values decrease from front to back.
- Front is the maximum.

![Monotonic queue window intuition](assets/monotonic-stack-queue/monotonic-queue-window.svg)

### Sliding Window Maximum

Problem statement:

Given `nums` and window size `k`, return the maximum value in every contiguous window of size `k`.

Example:

```text
nums = [1,3,-1,-3,5,3,6,7], k = 3
answer = [3,3,5,5,6,7]
```

Intuition:

Each window asks for the maximum, but consecutive windows mostly overlap. Recomputing the maximum throws away information.

The key dominance rule:

```text
If j > i and nums[j] >= nums[i],
then i can never be the maximum in any future window that contains both.
```

Why?

- `j` is at least as large.
- `j` is newer, so it expires later.

So when a new bigger value enters, it deletes smaller older values from the back. The deque front is the best remaining valid candidate.

```go
func maxSlidingWindow(nums []int, k int) []int {
    dq := []int{} // indexes, values decreasing
    ans := []int{}

    for i, x := range nums {
        for len(dq) > 0 && dq[0] <= i-k {
            dq = dq[1:]
        }

        for len(dq) > 0 && nums[dq[len(dq)-1]] <= x {
            dq = dq[:len(dq)-1]
        }

        dq = append(dq, i)

        if i >= k-1 {
            ans = append(ans, nums[dq[0]])
        }
    }

    return ans
}
```

Duplicate policy:

- `<=` removes older equal values.
- Keeping the newer duplicate is usually better because it expires later.

### Sliding Window Minimum

Problem statement:

Given `nums` and window size `k`, return the minimum value in every contiguous window of size `k`. This is the mirror image of sliding window maximum.

Intuition:

Same candidate-election idea, but now smaller is better.

If a newer value is smaller than an older value, the older value cannot be the minimum while both are in the window. Remove larger values from the back.

Reverse the comparison.

```go
func minSlidingWindow(nums []int, k int) []int {
    dq := []int{} // indexes, values increasing
    ans := []int{}

    for i, x := range nums {
        for len(dq) > 0 && dq[0] <= i-k {
            dq = dq[1:]
        }

        for len(dq) > 0 && nums[dq[len(dq)-1]] >= x {
            dq = dq[:len(dq)-1]
        }

        dq = append(dq, i)

        if i >= k-1 {
            ans = append(ans, nums[dq[0]])
        }
    }

    return ans
}
```

## Queue Family 1: Dual Deques

Use when a window is valid only if max and min satisfy a constraint.

Common problem:

- Longest Continuous Subarray With Absolute Diff Less Than Or Equal To Limit

Problem statement:

Given `nums` and `limit`, return the length of the longest contiguous subarray where the absolute difference between any two elements is at most `limit`.

Equivalent condition:

```text
max(window) - min(window) <= limit
```

Intuition:

The window is valid only if its largest and smallest values are close enough.

One deque cannot answer both questions. Use two:

- max deque: decreasing values, front is current max
- min deque: increasing values, front is current min

When the window violates the limit, move `left` until the contract is valid again. If the outgoing index is at either deque front, expire it.

Maintain:

- decreasing deque for max
- increasing deque for min

```go
func longestSubarray(nums []int, limit int) int {
    maxQ := []int{}
    minQ := []int{}
    left := 0
    best := 0

    for right, x := range nums {
        for len(maxQ) > 0 && nums[maxQ[len(maxQ)-1]] <= x {
            maxQ = maxQ[:len(maxQ)-1]
        }
        maxQ = append(maxQ, right)

        for len(minQ) > 0 && nums[minQ[len(minQ)-1]] >= x {
            minQ = minQ[:len(minQ)-1]
        }
        minQ = append(minQ, right)

        for nums[maxQ[0]]-nums[minQ[0]] > limit {
            if maxQ[0] == left {
                maxQ = maxQ[1:]
            }
            if minQ[0] == left {
                minQ = minQ[1:]
            }
            left++
        }

        best = max(best, right-left+1)
    }

    return best
}
```

Staff-level explanation:

> I maintain two monotonic queues so I can query the current max and min in `O(1)`. When the constraint breaks, I move the left boundary and expire whichever deque front leaves the window.

## Queue Family 2: DP Optimization

Use when a DP transition asks for the best prior state within a recent index range.

Common problem:

- Constrained Subsequence Sum

Problem statement:

Given `nums` and `k`, choose a non-empty subsequence with maximum sum such that adjacent chosen indexes differ by at most `k`.

Intuition:

The DP decision is:

```text
Should nums[i] start fresh,
or should it attach to the best dp[j] among the last k positions?
```

That "best dp[j] among the last k positions" is exactly a sliding-window maximum over DP values.

The deque does not store numbers from `nums`; it stores indexes into `dp`, ordered by best future usefulness.

Transition:

```text
dp[i] = nums[i] + max(0, dp[j]) for j in [i-k, i-1]
```

The max over recent `dp[j]` values is a sliding-window maximum.

```go
func constrainedSubsetSum(nums []int, k int) int {
    n := len(nums)
    dp := make([]int, n)
    dq := []int{} // indexes with decreasing dp values
    best := nums[0]

    for i, x := range nums {
        for len(dq) > 0 && dq[0] < i-k {
            dq = dq[1:]
        }

        dp[i] = x
        if len(dq) > 0 && dp[dq[0]] > 0 {
            dp[i] += dp[dq[0]]
        }

        for len(dq) > 0 && dp[dq[len(dq)-1]] <= dp[i] {
            dq = dq[:len(dq)-1]
        }
        dq = append(dq, i)
        best = max(best, dp[i])
    }

    return best
}
```

Interview point:

> This is not "just a deque problem"; it is a DP recurrence whose range maximum can be maintained with a monotonic queue.

## Queue Family 3: Prefix Sum With Negatives

Use when normal sliding window fails because negative values can reduce the sum.

Common problem:

- Shortest Subarray With Sum At Least K

Problem statement:

Given `nums`, which may contain negative numbers, and integer `k`, return the length of the shortest non-empty contiguous subarray with sum at least `k`. Return `-1` if none exists.

![Prefix deque for shortest subarray](assets/monotonic-stack-queue/prefix-deque-shortest-subarray.svg)

Intuition:

With all-positive numbers, a normal sliding window works because expanding right always increases the sum and moving left always decreases it.

Negative numbers destroy that monotonic behavior. Prefix sums restore structure:

```text
sum(i..j-1) = prefix[j] - prefix[i]
```

For each right boundary `j`, we want a left prefix `i` that is:

- low enough so `prefix[j] - prefix[i] >= k`
- as far right as possible to minimize length

The deque stores candidate left boundaries with increasing prefix sums. If a newer prefix is lower than an older prefix, the older prefix is worse in both ways: it is farther left and has a higher sum. Delete it.

Let:

```text
prefix[j] - prefix[i] = sum(nums[i:j])
```

When the front candidate already gives sum at least `k`, record the length and pop it. Any later valid answer with the same `i` will be longer, so that left boundary has done its job.

```go
func shortestSubarray(nums []int, k int) int {
    n := len(nums)
    prefix := make([]int, n+1)
    for i, x := range nums {
        prefix[i+1] = prefix[i] + x
    }

    best := n + 1
    dq := []int{} // indexes with increasing prefix sums

    for j := 0; j <= n; j++ {
        for len(dq) > 0 && prefix[j]-prefix[dq[0]] >= k {
            best = min(best, j-dq[0])
            dq = dq[1:]
        }

        for len(dq) > 0 && prefix[dq[len(dq)-1]] >= prefix[j] {
            dq = dq[:len(dq)-1]
        }

        dq = append(dq, j)
    }

    if best == n+1 {
        return -1
    }
    return best
}
```

Why pop from back:

If `prefix[old] >= prefix[current]` and `old < current`, then `old` is dominated:

- It is earlier, so it creates longer subarrays.
- It has a larger prefix sum, so it creates smaller future subarray sums.

## Amortized Proof

Use this proof in interviews:

```text
Every index is appended exactly once.
An index can be removed from the structure only once.
Therefore, all inner while loops together do at most n removals.
The total work is O(n).
```

Do not say "the while loop is nested but somehow linear." Say why.

## Medium And Hard Practice Set

| Problem | Difficulty | Structure | Key idea |
| --- | --- | --- | --- |
| Daily Temperatures | Medium | Stack | Next greater distance |
| Next Greater Element II | Medium | Stack | Circular scan twice |
| Online Stock Span | Medium | Stack | Compress previous smaller/equal spans |
| Asteroid Collision | Medium | Stack | Current item resolves previous collisions |
| Remove K Digits | Medium | Stack | Pop larger previous digits |
| 132 Pattern | Medium | Stack | Scan right to left with candidate middle |
| Largest Rectangle in Histogram | Hard | Stack | Previous/next smaller boundaries |
| Maximal Rectangle | Hard | Stack | Convert each row into histogram |
| Sum of Subarray Minimums | Medium | Stack | Contribution with duplicate policy |
| Sum of Subarray Ranges | Medium | Stack | Sum maximum contributions minus minimum contributions |
| Sliding Window Maximum | Hard | Queue | Decreasing deque |
| Longest Continuous Subarray With Absolute Diff Limit | Medium | Queue | Dual max/min deques |
| Constrained Subsequence Sum | Hard | Queue | DP with sliding maximum |
| Shortest Subarray With Sum At Least K | Hard | Queue | Increasing prefix-sum deque |
| Jump Game VI | Medium | Queue | DP with sliding maximum |

## References

- [Labuladong: Monotonic Stack](https://labuladong.online/algo/en/data-structure/monotonic-stack/)
- [Labuladong: Monotonic Queue](https://labuladong.online/algo/en/data-structure/monotonic-queue/)
- [LeetCode Discuss: Monotonic Stack Guide + Problems](https://leetcode.com/discuss/study-guide/5148505/Monotonic-Stack-Guide-%2B-List-of-Problems/)
- [Hello Interview: Monotonic Stack](https://www.hellointerview.com/learn/code/stack/monotonic-stack)
- [GeeksforGeeks: Introduction to Monotonic Queues](https://www.geeksforgeeks.org/dsa/introduction-to-monotonic-queues/)
- [Medium/CodeX: Next Greater Element II](https://medium.com/codex/dsa-day-40-250-next-greater-element-ii-leetcode-503-0df477dbba9e)
- [AlgoMaster: Sliding Window Maximum](https://algomaster.io/learn/dsa/sliding-window-maximum)
- [HackerEarth: Basics of Stacks](https://www.hackerearth.com/practice/data-structures/stacks/basics-of-stacks/tutorial/)
- [HackerEarth: Stacks And Queues](https://www.hackerearth.com/practice/notes/stacks-and-queues/)
