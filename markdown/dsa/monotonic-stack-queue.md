# Monotonic Stack And Queue

## The Core Rule

Keep only candidates that can still win.

When a new element arrives:

- If it makes older candidates **impossible answers**, delete them from the back.
- If an old candidate **leaves the valid range**, expire it from the front.
- The remaining structure is monotonic and answer-ready.

This is why the pattern is linear: every index is inserted once and removed at most once.

---

## Mental Model: The Two Deletion Reasons

Every pop in a monotonic structure happens for exactly one of two reasons:

| Reason | When | Which end | Structure |
| --- | --- | --- | --- |
| **Dominated** | new value makes old value impossible | back | stack or queue |
| **Expired** | old index leaves the valid range | front | queue only |

Stacks only delete dominated values. Queues delete both.

---

## Stack Or Queue — Decision Guide

![Stack versus queue decision guide](assets/monotonic-stack-queue/stack-vs-queue.svg)

**Use a monotonic stack** when the answer for an element depends on its nearest neighbor (left or right) that breaks a comparison. No window constraint — the structure survives the whole pass.

**Use a monotonic queue** when the answer depends on the best element inside a bounded window that slides forward. The window constraint forces expiry from the front.

---

## Monotonic Stack

### Invariant

A monotonic stack stores **indexes whose answer is not yet known**.

For "next greater element":

- Stack values decrease from bottom to top.
- Each index is waiting for the first greater value to its right.
- When a current value arrives that is larger, it answers every waiting index it is greater than — they get popped.

![Monotonic stack pop intuition](assets/monotonic-stack-queue/monotonic-stack-pop.svg)

After popping, the stack becomes valid again.

![Monotonic stack result](assets/monotonic-stack-queue/monotonic-stack-result.svg)

### Why Store Indexes, Not Values

Storing indexes lets you compute:

- **Distance**: `i - j` for problems like Daily Temperatures.
- **Width**: `right - left - 1` for problems like Largest Rectangle.
- **Contribution**: how many subarrays an element owns.

Values alone lose position information.

### Inequality Table

The hardest part is not the stack. It is equality.

| Need | Stack order | Pop while |
| --- | --- | --- |
| Next strictly greater | decreasing | `top < current` |
| Next greater or equal | strictly decreasing | `top <= current` |
| Next strictly smaller | increasing | `top > current` |
| Next smaller or equal | strictly increasing | `top >= current` |
| Previous strictly greater | decreasing | pop `<= current`; new top is answer |
| Previous greater or equal | non-increasing | pop `< current`; new top is answer |
| Previous strictly smaller | increasing | pop `>= current`; new top is answer |
| Previous smaller or equal | non-decreasing | pop `> current`; new top is answer |

> Pop values that can never be a valid answer under the exact comparator.

### Next Greater To The Right

```go
func nextGreater(nums []int) []int {
    n := len(nums)
    ans := make([]int, n)
    for i := range ans {
        ans[i] = -1
    }
    stack := []int{} // indexes, values decreasing bottom to top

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

### Previous Greater To The Left

```go
func previousGreater(nums []int) []int {
    n := len(nums)
    ans := make([]int, n)
    for i := range ans {
        ans[i] = -1
    }
    stack := []int{} // indexes, values decreasing bottom to top

    for i, x := range nums {
        // pop values that cannot be previous-greater for x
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

Why `<= x` for pop: anything equal or smaller cannot be the previous strictly greater value. It also cannot help future elements — the current `x` is at least as large and is newer.

---

## Stack Family 1: Waiting Indexes

**Shape**: The current item resolves older items that were waiting. Each resolved item leaves permanently.

**Cues**: "first warmer day", "next taller building", "days until X", "span of consecutive Y".

| Problem | What resolves what |
| --- | --- |
| Daily Temperatures | Warmer today resolves colder past days |
| Next Greater Element I / II | Larger current resolves smaller waiting indexes |
| Online Stock Span | Higher today absorbs equal-or-lower past spans |
| Asteroid Collision | Left-mover destroys smaller right-movers |
| Car Fleet | Slower leader absorbs faster followers |

### Daily Temperatures

Problem: Given `temperatures`, return `ans[i]` = days until a warmer day. Return `0` if none.

```
temperatures = [73, 74, 75, 71, 69, 72, 76, 73]
answer       = [ 1,  1,  4,  2,  1,  1,  0,  0]
```

Intuition: colder days wait in line. When today is warmer, it resolves every waiting colder day on top of the stack in one pass.

Why "first warmer"? We process left to right. The first time a waiting day is popped is by the nearest warmer day; no day between could have been warmer (it would have popped it already).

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

Staff-level framing: "I keep a stack of unresolved days ordered by decreasing temperature. Each warmer day resolves every waiting colder day in O(1) amortized."

### Circular Next Greater Element

Problem: Given a circular array `nums`, return the next greater value for each index. Wrap around at the end.

```
nums   = [2, 1, 2, 4, 3]
answer = [4, 2, 4, -1, 4]
```

![Circular next greater scan](assets/monotonic-stack-queue/circular-next-greater.svg)

Intuition: A circular array gives each index a view that extends one full loop past its position. Scanning `2*n` steps gives every end-of-array element access to the front of the array.

Key constraint: only push during `i < n`. The second pass (indexes `n` to `2n-1`) may pop waiting entries but must not create duplicate entries.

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

### Online Stock Span

Problem: For each stock price added one at a time, return the span — the count of consecutive previous days where the price was ≤ today's price.

```
prices = [100, 80, 60, 70, 60, 75, 85]
spans  = [  1,  1,  1,  2,  1,  4,  6]
```

Intuition: Each stack entry represents a **compressed block** of consecutive days with prices lower than the current block. When today's price dominates those blocks, we merge their spans into today's count.

The trick: store `(price, span)` pairs. When popping a block, add its span to the running count. This collapses O(n) individual entries into O(1) per call amortized.

```go
type StockSpanner struct {
    stack [][2]int // [price, span]
}

func Constructor() StockSpanner {
    return StockSpanner{}
}

func (s *StockSpanner) Next(price int) int {
    span := 1
    for len(s.stack) > 0 && s.stack[len(s.stack)-1][0] <= price {
        span += s.stack[len(s.stack)-1][1]
        s.stack = s.stack[:len(s.stack)-1]
    }
    s.stack = append(s.stack, [2]int{price, span})
    return span
}
```

Staff-level note: merging spans is the critical insight. Without it you store individual days and get O(n) worst-case per call.

### Car Fleet

Problem: `n` cars at different positions drive toward a target at different speeds. A faster car that catches up to a slower car forms a fleet. Return the number of fleets.

```
target = 12, positions = [10, 8, 0, 5, 3], speeds = [2, 4, 1, 1, 1.5]
arrival times            =  1.0, 1.0, 12, 7.0, 6.0
answer = 3 fleets
```

![Car Fleet monotonic stack](assets/monotonic-stack-queue/car-fleet.svg)

Intuition: Convert each car to its arrival time `(target - pos) / speed`. Sort by position descending (closest to target first). Process from the front.

If a car's arrival time ≤ the car ahead of it, it catches up and joins that fleet (same arrival time). If it arrives later, it cannot catch up and forms a new fleet.

The stack stores the arrival times of fleets in **decreasing** order. Pop when a new car would catch the leader.

```go
func carFleet(target int, position []int, speed []int) int {
    n := len(position)
    type car struct{ pos, spd int }
    cars := make([]car, n)
    for i := range cars {
        cars[i] = car{position[i], speed[i]}
    }
    // sort closest to target first
    sort.Slice(cars, func(i, j int) bool {
        return cars[i].pos > cars[j].pos
    })

    stack := []float64{} // arrival times, decreasing

    for _, c := range cars {
        t := float64(target-c.pos) / float64(c.spd)
        // if this car arrives no later than the fleet ahead, it merges
        for len(stack) > 0 && t <= stack[len(stack)-1] {
            stack = stack[:len(stack)-1]
        }
        stack = append(stack, t)
    }
    return len(stack)
}
```

Alternatively: process front-to-back and push only when the current time is strictly greater than the stack top. Stack size is the answer.

---

## Stack Family 2: Boundary Problems

**Shape**: Each element needs to know the nearest boundary that blocks it. The rectangle or area depends on both a left and a right constraint.

**Cues**: "largest rectangle", "how much water", "widest span", "farthest reach before a wall".

| Problem | Left boundary | Right boundary |
| --- | --- | --- |
| Largest Rectangle in Histogram | previous smaller bar | next smaller bar |
| Maximal Rectangle | previous smaller row height | next smaller row height |
| Trapping Rain Water | previous taller bar | next taller bar |
| Sum of Subarray Minimums | previous less element | next less or equal |

### Largest Rectangle in Histogram

Problem: Given `heights` (bar widths = 1), find the largest rectangle area.

```
heights = [2, 1, 5, 6, 2, 3]
answer  = 10   (bars 5 and 6, width 2)
```

Invariant: stack holds increasing heights. When a shorter bar arrives, it closes rectangles for all taller bars above it.

For each popped bar:
- `height` = popped bar's height
- `left boundary` = new stack top after pop (exclusive)
- `right boundary` = current index (exclusive)
- `width` = right - left - 1

```go
func largestRectangleArea(heights []int) int {
    heights = append(heights, 0) // sentinel: flushes remaining bars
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
            width := i - leftLess - 1
            best = max(best, heights[top]*width)
        }
        stack = append(stack, i)
    }
    return best
}
```

Width derivation:

```
right exclusive = i
left exclusive  = stack top after pop (or -1 if empty)
width           = i - leftLess - 1
```

The sentinel `0` at the end ensures all remaining bars get their right boundary set before the loop ends.

### Maximal Rectangle

Problem: Given a binary matrix, find the largest rectangle of all `1`s.

Reduction: interpret each column's consecutive `1`s above row `r` as a histogram height. For each row, recompute histogram heights and run Largest Rectangle.

```go
func maximalRectangle(matrix [][]byte) int {
    if len(matrix) == 0 {
        return 0
    }
    cols := len(matrix[0])
    heights := make([]int, cols)
    best := 0

    for _, row := range matrix {
        for j, cell := range row {
            if cell == '1' {
                heights[j]++
            } else {
                heights[j] = 0
            }
        }
        best = max(best, largestRectangleArea(heights))
    }
    return best
}
```

Staff-level: the reduction is the insight. Once you frame it as `m` histogram problems, the rest is mechanical.

### Trapping Rain Water

Problem: Given elevation heights, return total water trapped after rain.

```
heights = [4, 2, 0, 3, 0, 0, 1, 0, 2]
water   = 9 units
```

![Trapping Rain Water bowl calculation](assets/monotonic-stack-queue/trapping-rain-water.svg)

Intuition: A valley traps water between a left wall and a right wall. The stack maintains a **decreasing** sequence of heights. When a taller bar arrives, it becomes the right wall. The stack top is the valley floor, and the new stack top after popping is the left wall.

Per valley layer:
```
mid      = popped index
left     = new stack top (after pop)
height   = min(heights[left], heights[current]) - heights[mid]
width    = current - left - 1
water   += height * width
```

Unlike the two-pointer approach, the stack handles the water **layer by layer** when multiple levels of bowls exist.

```go
func trap(height []int) int {
    stack := []int{} // indexes, decreasing heights
    water := 0

    for i, h := range height {
        for len(stack) > 0 && height[stack[len(stack)-1]] < h {
            mid := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            if len(stack) == 0 {
                break
            }
            left := stack[len(stack)-1]
            bounded := min(height[left], h) - height[mid]
            water += bounded * (i - left - 1)
        }
        stack = append(stack, i)
    }
    return water
}
```

Interview note: `height[mid]` is the valley floor already accounted for. Subtracting it avoids double-counting lower layers.

### Contribution View (Sum of Subarray Minimums / Ranges)

Some hard problems ask for the sum across all subarrays. You cannot enumerate subarrays. Instead, count how many subarrays **choose each element as the minimum or maximum**.

![Contribution boundaries](assets/monotonic-stack-queue/contribution-boundaries.svg)

For element `arr[i]` as minimum:
```
left choices  = i - previousLessIndex
right choices = nextLessOrEqualIndex - i
contribution  = arr[i] * leftChoices * rightChoices
```

The strict/non-strict asymmetry prevents double-counting when duplicate values exist.

### Sum of Subarray Minimums

Problem: Sum the minimum of every contiguous subarray modulo 1e9+7.

```
arr = [3, 1, 2, 4]
ans = 17
```

Duplicate handling: for equal values, assign ownership to the rightmost occurrence.
- Left boundary: previous strictly less (pop `>=`)
- Right boundary: next less or equal (pop `>`)

```go
func sumSubarrayMins(arr []int) int {
    const mod = 1_000_000_007
    n := len(arr)
    left := make([]int, n)  // distance to previous strictly smaller
    right := make([]int, n) // distance to next smaller or equal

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
        ans = (ans + int(int64(x)*int64(left[i])*int64(right[i])%int64(mod))) % mod
    }
    return ans
}
```

### Sum of Subarray Ranges

Problem: Sum `(max - min)` over every contiguous subarray.

Decompose: sum of max contributions − sum of min contributions. Compute each with a separate monotonic stack pass.

```go
func subArrayRanges(nums []int) int64 {
    return sumContributions(nums, true) - sumContributions(nums, false)
}

func sumContributions(nums []int, isMax bool) int64 {
    n := len(nums)
    var total int64
    stack := []int{}

    less := func(a, b int) bool {
        if isMax {
            return nums[a] < nums[b]
        }
        return nums[a] > nums[b]
    }

    flush := func(right int) {
        for len(stack) > 0 && less(stack[len(stack)-1], right) {
            mid := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            left := -1
            if len(stack) > 0 {
                left = stack[len(stack)-1]
            }
            total += int64(nums[mid]) * int64(mid-left) * int64(right-mid)
        }
    }

    for i := range nums {
        flush(i)
        stack = append(stack, i)
    }
    flush(n) // sentinel
    return total
}
```

---

## Stack Family 3: Lexicographic And Removal Problems

**Shape**: You must delete elements to minimize or maximize a result. Greedily delete earlier elements when a better later element is available.

**Cues**: "smallest number", "lexicographically smallest", "remove k digits", "subsequence".

| Problem | Deletion condition |
| --- | --- |
| Remove K Digits | pop larger previous digit when smaller current arrives |
| Remove Duplicate Letters | pop larger previous letter only if it appears again later |
| 132 Pattern | pop candidates on right, track best "middle" value |
| Create Maximum Number | pop smaller previous digit when larger current arrives |

### Remove K Digits

Problem: Remove exactly `k` digits to get the smallest number.

```
num = "1432219", k = 3
ans = "1219"
```

Intuition: earlier digits matter more. If a large digit is immediately before a smaller digit and you have removals left, delete the large digit — it costs nothing but reduces a higher-significance position.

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

    // if k still > 0, remove from the tail (largest remaining digits)
    for k > 0 && len(stack) > 0 {
        stack = stack[:len(stack)-1]
        k--
    }

    // strip leading zeros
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

Invariant: the stack is the smallest possible prefix after all deletions used so far.

Edge cases to state in an interview:
- After the loop, if `k > 0`, trim from the tail (array is non-decreasing, so tail is largest).
- Handle leading zeros explicitly.
- Return `"0"` if the stack is empty after trimming.

### Remove Duplicate Letters

Problem: Remove duplicates so each letter appears once. The result must be lexicographically smallest.

```
s = "bcabc"
ans = "abc"
```

Intuition: this is Remove K Digits with two extra constraints:
1. You can only pop a letter if it **appears again later** (otherwise you lose it forever).
2. Once a letter is in the stack, **don't revisit it** (use a `seen` set).

```go
func removeDuplicateLetters(s string) string {
    lastIdx := [26]int{}
    for i, c := range s {
        lastIdx[c-'a'] = i
    }

    stack := []byte{}
    inStack := [26]bool{}

    for i := 0; i < len(s); i++ {
        c := s[i]
        if inStack[c-'a'] {
            continue // already committed, skip
        }
        for len(stack) > 0 && stack[len(stack)-1] > c && lastIdx[stack[len(stack)-1]-'a'] > i {
            inStack[stack[len(stack)-1]-'a'] = false
            stack = stack[:len(stack)-1]
        }
        stack = append(stack, c)
        inStack[c-'a'] = true
    }
    return string(stack)
}
```

The condition `lastIdx[top] > i` means "the top letter appears again later, so it is safe to remove it now."

### 132 Pattern

Problem: Find `i < j < k` such that `nums[i] < nums[k] < nums[j]`. Return true if such a triple exists.

```
nums = [3, 5, 0, 3, 4]
→ i=2(0), j=4(4), k=3(3)?  No. i=2(0), j=1(5), k=3(3). Yes → true
```

![132 Pattern right-to-left scan](assets/monotonic-stack-queue/pattern-132.svg)

Intuition: the "3" (peak, `nums[j]`) is in the middle — it must be both greater than what's left and greater than what's right. This is the hard part: the usual "next greater / smaller" scan does not directly locate all three.

Key move: scan **right to left**. Maintain a decreasing stack of candidates for `j` (the peak). When we pop a value because the current item is larger, the popped value is a valid candidate for `k` (the "2" in "132"). Track the best candidate `k` as `third`.

If we later encounter a value **smaller than `third`**, that value is `i` (the "1"). Done.

```go
func find132pattern(nums []int) bool {
    third := math.MinInt64 // best candidate for nums[k] ("2" in 132)
    stack := []int{}       // candidates for nums[j] ("3"), decreasing

    for i := len(nums) - 1; i >= 0; i-- {
        if nums[i] < third {
            return true // nums[i] is a valid "1"
        }
        for len(stack) > 0 && stack[len(stack)-1] < nums[i] {
            third = stack[len(stack)-1] // this popped value is a valid "2"
            stack = stack[:len(stack)-1]
        }
        stack = append(stack, nums[i])
    }
    return false
}
```

Why right to left: `j` is the middle index. Processing right to left lets the stack collect larger-than-current values as `j` candidates. Popping them gives a valid `k < j` where `nums[j] > nums[k]`. Then finding `i < j` with `nums[i] < nums[k]` completes the triple.

---

## Stack Family 4: Visibility And Blocking Problems

**Shape**: An element is "blocked" by the first taller element in one direction. The stack tracks visibility horizons.

**Cues**: "ocean view", "visible buildings", "number of people who can be seen".

| Problem | What it asks |
| --- | --- |
| Buildings with Ocean View | Which buildings can see the ocean (no taller building to the right) |
| Number of Visible People in Queue | For each person, how many people they can see ahead |

### Buildings with Ocean View

Problem: Buildings face the ocean on the right. A building has an ocean view if no building to its right is taller. Return indexes in increasing order.

Intuition: the stack maintains a decreasing sequence of heights from left to right. When a taller building arrives, shorter buildings to its left lose their view. When you finish, whatever remains in the stack has an unobstructed view.

```go
func findBuildings(heights []int) []int {
    stack := []int{} // indexes, heights decreasing bottom to top

    for i, h := range heights {
        for len(stack) > 0 && heights[stack[len(stack)-1]] <= h {
            stack = stack[:len(stack)-1]
        }
        stack = append(stack, i)
    }
    return stack
}
```

Alternative (simpler, one pass right to left):

```go
func findBuildingsSimple(heights []int) []int {
    n := len(heights)
    ans := []int{}
    maxRight := 0

    for i := n - 1; i >= 0; i-- {
        if heights[i] > maxRight {
            ans = append(ans, i)
            maxRight = heights[i]
        }
    }
    // reverse because we collected right to left
    for l, r := 0, len(ans)-1; l < r; l, r = l+1, r-1 {
        ans[l], ans[r] = ans[r], ans[l]
    }
    return ans
}
```

### Number of Visible People in Queue (Hard)

Problem: `n` people stand in a queue (index 0 = front). Person `i` can see person `j` if `j > i` and no person between them is taller than or equal to both. Return for each person how many people they can see.

Intuition: use a **decreasing stack** scanning right to left. For each person `i`:
1. Pop everyone shorter than `heights[i]` — person `i` can see each popped person (they are not blocked).
2. If the stack is not empty after popping, person `i` can also see the new top (the first taller person that blocks further sight). Add 1 for that.

```go
func canSeePersonsCount(heights []int) []int {
    n := len(heights)
    ans := make([]int, n)
    stack := []int{} // indexes, heights decreasing

    for i := n - 1; i >= 0; i-- {
        count := 0
        for len(stack) > 0 && heights[stack[len(stack)-1]] < heights[i] {
            stack = stack[:len(stack)-1]
            count++
        }
        if len(stack) > 0 {
            count++ // can see the first blocker
        }
        ans[i] = count
        stack = append(stack, i)
    }
    return ans
}
```

The two parts (popped count + optional blocker peek) match the two reasons someone stops seeing further:
- Blocked by a taller person: the first stack element not popped.
- Line of sight is clear: no one left in stack (ocean view equivalent).

---

## Monotonic Queue

### Invariant

A monotonic queue stores **valid candidate indexes for the current window**.

For sliding window maximum:
- All indexes are inside the current window.
- Values decrease from front to back.
- The front is always the maximum.

![Monotonic queue window intuition](assets/monotonic-stack-queue/monotonic-queue-window.svg)

Two separate operations maintain the invariant:

1. **Back**: remove dominated values before pushing. If new value ≥ back, the back is dominated (newer and not smaller) — remove it.
2. **Front**: remove expired indexes. If front index ≤ `i - k`, it left the window — remove it.

---

## Queue Family 1: Sliding Window Extremes

### Sliding Window Maximum

Problem: Given `nums` and window size `k`, return the max in each window.

```
nums = [1, 3, -1, -3, 5, 3, 6, 7], k = 3
ans  = [3, 3,  5,  5, 6, 7]
```

Dominance rule:
> If `j > i` and `nums[j] >= nums[i]`, then `i` can never be the max in any future window that contains both.

`j` is at least as large and expires later. So `i` is worthless — delete it.

```go
func maxSlidingWindow(nums []int, k int) []int {
    dq := []int{} // indexes, values decreasing
    ans := []int{}

    for i, x := range nums {
        // expire out-of-window index
        for len(dq) > 0 && dq[0] <= i-k {
            dq = dq[1:]
        }
        // remove dominated values from back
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

Duplicate policy: `<=` removes older equal values because the newer duplicate expires later — it stays valid longer.

### Sliding Window Minimum

Mirror image. Use `>=` when removing from the back (remove larger values — they cannot be the minimum while a smaller newer value exists).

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

---

## Queue Family 2: Constraint-Bounded Windows

### Longest Continuous Subarray With Absolute Diff ≤ Limit

Problem: Find the longest subarray where `max(window) - min(window) <= limit`.

Intuition: one deque cannot answer both max and min at once. Use two:
- **Max deque**: decreasing values, front = max.
- **Min deque**: increasing values, front = min.

When `max - min > limit`, advance `left` and expire any deque whose front just left.

```go
func longestSubarray(nums []int, limit int) int {
    maxQ := []int{} // decreasing
    minQ := []int{} // increasing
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

Staff framing: "Two monotonic deques give O(1) max and min queries. When the constraint breaks, I shrink the window from the left and expire whichever deque front left the window."

---

## Queue Family 3: DP Optimization

**Shape**: DP recurrence of the form `dp[i] = f(i) + max(dp[j])` for `j in [i-k, i-1]`. The sliding window maximum over DP values turns the O(n·k) brute force into O(n).

![DP Queue Optimization - sliding window over dp values](assets/monotonic-stack-queue/dp-queue-optimization.svg)

### Constrained Subsequence Sum

Problem: Given `nums` and `k`, find a non-empty subsequence with maximum sum such that consecutive chosen indexes differ by at most `k`.

Recurrence: `dp[i] = nums[i] + max(0, max(dp[j] for j in [i-k, i-1]))`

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

The deque stores indexes into `dp`, not indexes into `nums`. Dominance: if `dp[j] <= dp[i]` and `j < i`, then `j` is a worse predecessor than `i` for any future state.

### Jump Game VI

Problem: Start at index 0. At each index you may jump forward 1 to k steps. Collect `nums[i]` at each index. Maximize the total score.

Same recurrence as Constrained Subsequence Sum with no "start fresh" option — you must reach `n-1`.

```go
func maxResult(nums []int, k int) int {
    n := len(nums)
    dp := make([]int, n)
    dp[0] = nums[0]
    dq := []int{0} // indexes with decreasing dp values

    for i := 1; i < n; i++ {
        for dq[0] < i-k {
            dq = dq[1:]
        }
        dp[i] = nums[i] + dp[dq[0]]

        for len(dq) > 0 && dp[dq[len(dq)-1]] <= dp[i] {
            dq = dq[:len(dq)-1]
        }
        dq = append(dq, i)
    }
    return dp[n-1]
}
```

Interview framing: "This is a DP with a range-max transition. The deque maintains a sliding window maximum over dp values, giving O(1) lookup instead of O(k) scan. Total complexity: O(n)."

---

## Queue Family 4: Prefix Sum With Negatives

### Shortest Subarray With Sum ≥ K

Problem: Given `nums` (may be negative) and `k`, find the shortest subarray with sum ≥ k.

![Prefix deque for shortest subarray](assets/monotonic-stack-queue/prefix-deque-shortest-subarray.svg)

Why normal sliding window fails: negative values mean extending the window right can decrease the sum, so the two-pointer shrink logic breaks.

Fix: Use prefix sums. `sum(i..j-1) = prefix[j] - prefix[i]`.

For each right boundary `j`, we want the leftmost `i` such that:
1. `prefix[j] - prefix[i] >= k` (sum constraint)
2. `i` is as far right as possible (minimize length)

Maintain a deque of candidate left boundaries with **increasing prefix sums**.

Deletion from back: if `prefix[old] >= prefix[new]` and `old < new`, then `old` is dominated — it creates longer subarrays with smaller sums. Remove it.

Deletion from front: when `prefix[j] - prefix[front] >= k`, record the answer and pop the front. Any later `j'` with the same front would give a longer subarray (it would be at least as long), so this front has served its purpose and can go.

```go
func shortestSubarray(nums []int, k int) int {
    n := len(nums)
    prefix := make([]int, n+1)
    for i, x := range nums {
        prefix[i+1] = prefix[i] + x
    }

    best := n + 1
    dq := []int{} // indexes into prefix, with increasing prefix values

    for j := 0; j <= n; j++ {
        // try to answer with current right boundary j
        for len(dq) > 0 && prefix[j]-prefix[dq[0]] >= k {
            best = min(best, j-dq[0])
            dq = dq[1:]
        }
        // remove dominated left candidates from back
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

The order of operations matters: check and pop from the front **before** maintaining monotonicity at the back. Otherwise you might discard a valid answer before recording it.

---

## Amortized Proof

Deliver this in the interview when asked why the nested loops are O(n):

> Every index enters the structure exactly once. It can be removed from the structure at most once. Therefore, across all iterations of all inner while-loops combined, the total number of removals is at most n. Total work is O(n).

Do not say "the inner loop looks nested but is somehow O(n)." Say why — bounded total removals is the argument.

---

## Pattern Identification Checklist

Use this before writing any code.

```
1. Is there a window constraint?
   Yes → queue (deque) with expiry from front.
   No  → stack.

2. What question does each element answer?
   "Nearest X to the left/right" → stack, single pass.
   "Best in a sliding range"     → queue, single pass.
   "DP over a bounded range"     → queue over dp values.

3. What does a pop prove?
   Stack pop: the popped element has found its answer (next/previous X).
   Queue back pop: the popped element is dominated, permanently.
   Queue front pop: the popped element has left the valid range.

4. What is stored in the structure?
   Almost always: indexes (not values). Values needed? Look them up.

5. What invariant must hold after each push?
   Decreasing stack/queue → finding greater or maximum.
   Increasing stack/queue → finding smaller or minimum.

6. Equality handling?
   Equal values: choose strict on one side to avoid double-counting (contribution problems).
   Sliding window duplicates: keep the newer one (expires later).
```

---

## Common Interview Mistakes

| Mistake | Consequence | Fix |
| --- | --- | --- |
| Storing values instead of indexes | Cannot compute width or distance | Always push `i`, look up `nums[i]` |
| Wrong equality in comparator | Double-counts in contribution problems | Decide strict/non-strict deliberately |
| Pushing in both passes of circular scan | Creates duplicate waiting entries | Push only during `i < n` |
| Missing the sentinel bar in histogram | Remaining bars never get their right boundary | Append `0` to heights before the loop |
| Expiring the front before checking the answer | Misses valid windows | Check and record first, then expire |
| Using a queue for a non-windowed problem | Extra complexity, wrong expiry logic | If there is no range constraint, use a stack |
| Not handling empty-stack case for width | Off-by-one: `leftLess` should be `-1` | Check `len(stack) == 0` separately |

---

## Staff-Level Interview Script

For any monotonic structure problem:

**Step 1 — Name the invariant.**
"I'll maintain a [decreasing/increasing] [stack/deque] of indexes where [values satisfy property X]."

**Step 2 — Explain the pop.**
"When a new element arrives, I pop everything from the [back/top] that [comparator] because [those elements can never be a valid answer / are dominated]."

**Step 3 — Explain what the pop proves.**
"Each pop means [that element now knows its nearest greater / that element is dominated by a newer better candidate]."

**Step 4 — Explain expiry (queue only).**
"I expire the front when its index falls outside [i - k], because it can no longer be a valid predecessor."

**Step 5 — State the amortized bound.**
"Every index enters once and leaves at most once, so the nested loops together do O(n) total work."

**Step 6 — Handle edge cases.**
State equality policy, sentinel values, leading zeros, empty-stack behavior — without being asked.

---

## Advanced Patterns

### Combining Two Stacks For Previous And Next

Problems like Sum of Subarray Minimums need both previous-less and next-less simultaneously. The cleanest approach runs two separate stack passes (left to right, right to left) and stores results in `left[]` and `right[]` arrays.

### Contribution Counting Template

```go
// For element i as a maximum: pop anything <= i (it's dominated as a max)
// Use strict/non-strict to handle duplicates exactly once.
leftDist[i] = i - prevGreaterOrEqualIndex   // subarrays starting after that index
rightDist[i] = nextGreaterIndex - i         // subarrays ending before that index
contribution[i] = nums[i] * leftDist[i] * rightDist[i]
```

### DP With Sliding Window Maximum

When you see `dp[i] = f(i) + max(dp[j])` for `j in [lo, hi]`:
1. Recognize it as a range-max DP.
2. Use a deque over dp-value indexes (not input indexes).
3. The deque stores the argmax so far in the window.

The deque orders by **dp value**, not by input value.

### Prefix Sum + Deque (Shortest Subarray Pattern)

When negative values break the two-pointer invariant:
1. Convert to prefix sums.
2. Build a deque of candidate left boundaries with increasing prefix sums.
3. Pop from front when a valid window is found (record answer, then pop — any later right boundary would be longer with the same left).
4. Pop from back when a new prefix is smaller (dominates older candidates).

---

## Practice Set (Medium → Hard → Staff)

| Problem | LC# | Difficulty | Structure | Key move |
| --- | --- | --- | --- | --- |
| Daily Temperatures | 739 | Medium | Stack | Next greater distance |
| Next Greater Element I | 496 | Easy | Stack | Precompute with hash |
| Next Greater Element II | 503 | Medium | Stack | Circular scan 2n |
| Online Stock Span | 901 | Medium | Stack | Compress spans in entries |
| Asteroid Collision | 735 | Medium | Stack | Current resolves survivors |
| Car Fleet | 853 | Medium | Stack | Sort by pos, arrival time |
| Remove K Digits | 402 | Medium | Stack | Pop larger digit |
| Remove Duplicate Letters | 316 | Medium | Stack | Pop if appears again later |
| 132 Pattern | 456 | Medium | Stack | Right-to-left, track third |
| Buildings With Ocean View | 1762 | Medium | Stack | Left-to-right, pop blocked |
| Largest Rectangle in Histogram | 84 | Hard | Stack | Previous/next smaller |
| Maximal Rectangle | 85 | Hard | Stack | Reduce to histogram per row |
| Trapping Rain Water | 42 | Hard | Stack | Bowl: left wall + floor + right wall |
| Sum of Subarray Minimums | 907 | Medium | Stack | Contribution with duplicate policy |
| Sum of Subarray Ranges | 2104 | Medium | Stack | Max contrib − min contrib |
| Number of Visible People in Queue | 1944 | Hard | Stack | Pop shorter + peek blocker |
| Sliding Window Maximum | 239 | Hard | Queue | Decreasing deque |
| Longest Subarray Abs Diff ≤ Limit | 1438 | Medium | Queue | Dual max/min deques |
| Shortest Subarray With Sum ≥ K | 862 | Hard | Queue | Increasing prefix-sum deque |
| Constrained Subsequence Sum | 1425 | Hard | Queue | DP with sliding max |
| Jump Game VI | 1696 | Medium | Queue | DP with sliding max |
| Max Value of Equation | 1499 | Hard | Queue | Transform to sliding window max |

---

## Max Value of Equation (Bonus Hard)

Problem: Given points `[x, y]` sorted by `x`, find max `yi + yj + |xi - xj|` for `|xi - xj| <= k`.

Insight: since `xi < xj`, `|xi - xj| = xj - xi`. So the formula becomes:

```
yj + xi - xi + yi + xi = (yi - xi) + yj + xj
```

Wait, let's simplify: `yi + yj + xj - xi = (yi - xi) + (yj + xj)`. For each `j`, maximize `(yi - xi)` over valid `i` where `xj - xi <= k`.

This is exactly a sliding window maximum of `(y - x)` values — use a decreasing deque.

```go
func findMaxValueOfEquation(points [][]int, k int) int {
    dq := [][]int{} // [x, y-x], deque of candidates for i
    best := math.MinInt64

    for _, p := range points {
        xj, yj := p[0], p[1]

        // expire left candidates out of range
        for len(dq) > 0 && xj-dq[0][0] > k {
            dq = dq[1:]
        }

        if len(dq) > 0 {
            best = max(best, yj+xj+dq[0][1]) // dq[0][1] = yi - xi
        }

        // remove dominated candidates from back
        for len(dq) > 0 && dq[len(dq)-1][1] <= yj-xj {
            dq = dq[:len(dq)-1]
        }
        dq = append(dq, []int{xj, yj - xj})
    }
    return best
}
```

This problem is disguised as a geometry problem but reduces to sliding window max after algebraic simplification.

---

## References

- [Labuladong: Monotonic Stack](https://labuladong.online/algo/en/data-structure/monotonic-stack/)
- [Labuladong: Monotonic Queue](https://labuladong.online/algo/en/data-structure/monotonic-queue/)
- [LeetCode Discuss: Monotonic Stack Guide + Problems](https://leetcode.com/discuss/study-guide/5148505/Monotonic-Stack-Guide-%2B-List-of-Problems/)
- [Hello Interview: Monotonic Stack](https://www.hellointerview.com/learn/code/stack/monotonic-stack)
- [GeeksforGeeks: Introduction to Monotonic Stack](https://www.geeksforgeeks.org/dsa/introduction-to-monotonic-stack-2/)
- [GeeksforGeeks: Introduction to Monotonic Queues](https://www.geeksforgeeks.org/dsa/introduction-to-monotonic-queues/)
- [AlgoMaster: Sliding Window Maximum](https://algomaster.io/learn/dsa/sliding-window-maximum)
- [Medium/CodeX: Next Greater Element II](https://medium.com/codex/dsa-day-40-250-next-greater-element-ii-leetcode-503-0df477dbba9e)
- [LeetCopilot: Complete Monotonic Stack & Queue Guide](https://leetcopilot.dev/leetcode-pattern/monotonic-stack-queue/guide)
- [AlgoMonster: Monotonic Stack Intro](https://algo.monster/problems/mono_stack_intro)
- [DEV Community: Sliding Window Maximum - Monotonic Queue Trick](https://dev.to/alex_hunter_44f4c9ed6671e/sliding-window-maximum-the-monotonic-queue-trick-explained-34di)
