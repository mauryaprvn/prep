# Monotonic Stack & Monotonic Deque

> A staff-level tour of one of the most leverage-heavy patterns in coding interviews. We start from the brute-force pain, derive the invariant, and build up to the canonical problems with idiomatic Go and visual intuition.

---

## 1. The Pain That Forces This Pattern

Almost every monotonic-stack problem starts the same way: **for each element, find something about the elements to its left or right that satisfy a comparison.**

Concretely, the canonical question is *Next Greater Element*:

> Given `nums = [2, 1, 2, 4, 3, 1]`, for each index `i`, return the value of the **first element to the right** that is strictly greater than `nums[i]`. If none exists, return `-1`.

The brute force is honest and slow:

```go
func nextGreaterBrute(nums []int) []int {
    n := len(nums)
    out := make([]int, n)
    for i := 0; i < n; i++ {
        out[i] = -1
        for j := i + 1; j < n; j++ {
            if nums[j] > nums[i] {
                out[i] = nums[j]
                break
            }
        }
    }
    return out
}
```

`O(n^2)` time. Why is it wasteful? Because when we walk right from `i = 0` and stop at some `j`, we throw away everything we learned. The next iteration `i = 1` re-scans most of the same suffix.

The real insight: **most elements are not their own answer; they're someone else's "I'm still looking" todo.** If we let elements *wait* for their answer instead of searching, each element is touched O(1) times.

That waiting list, when ordered correctly, is a monotonic stack.

---

## 2. The One Invariant You Need to Internalize

A **monotonic stack** is a regular stack with one added rule:

> Before pushing `x`, pop every element on top that violates the desired order with `x`.

That single rule gives you four flavors:

| Flavor                | Pop while top is...     | Use case                            |
| --------------------- | ----------------------- | ----------------------------------- |
| Strictly decreasing   | `<= x` (pop)            | "Next greater" / "previous greater" |
| Strictly increasing   | `>= x` (pop)            | "Next smaller" / "previous smaller" |
| Non-strict decreasing | `< x` (pop)             | Allow ties on the way up            |
| Non-strict increasing | `> x` (pop)             | Allow ties on the way down          |

Pick the flavor by asking: *"What do I want my stack to look like after the push?"*

The two pillars that make it correct and fast:

1. **Invariant.** After each push, the stack is monotonic. Always.
2. **Amortized O(n).** Each index is pushed at most once and popped at most once across the whole loop. Total work is `2n`, regardless of how the inner `for` loop looks at a glance.

```mermaid
flowchart LR
    A[New element x arrives] --> B{Top violates<br/>monotonic order?}
    B -- yes --> C[Pop top<br/>resolve its answer using x]
    C --> B
    B -- no --> D[Push x onto stack]
    D --> E[Move on to next element]
```

The popped element is the one whose answer we *just resolved*. That is the heartbeat of the pattern.

---

## 3. Two Lenses: "I Found Your Answer" vs "Pending Answers"

Most beginners memorize templates. Staff-level engineers carry a model. Here are the two lenses that explain every problem in this family.

### Lens 1 — Looking right (push, hold, resolve)

Walking left to right, the stack holds **indices whose answer is still pending**. When a new element `x` arrives and dominates the top, the top's answer is `x`. Pop it. Record the answer. Repeat.

```text
nums = [2, 1, 2, 4, 3, 1]                             want: next greater value to the right

i=0  push 2          stack=[2]                         pending: {2}
i=1  push 1          stack=[2,1]                       pending: {2,1}
i=2  x=2 pops 1      ans[1]=2                          stack=[2]    push 2 -> [2,2]
i=3  x=4 pops 2,2    ans[2]=4, ans[0]=4                stack=[]     push 4 -> [4]
i=4  push 3          stack=[4,3]
i=5  push 1          stack=[4,3,1]
end   leftover are -1: ans[5]=ans[4]=ans[3]=-1
```

### Lens 2 — Looking left (the stack is the history)

For "previous greater" or "previous smaller", the stack at the moment we *consider* index `i` already holds the answer for `i` on top — *before* we push `i`.

```text
nums = [2, 1, 2, 4, 3, 1]                             want: previous greater value

i=0  stack empty           -> ans[0] = -1   then push 2 -> [2]
i=1  top=2 > 1             -> ans[1] =  2   then push 1 -> [2,1]
i=2  pop while top <= 2:
        strict semantics   -> pop 1, pop 2 -> ans[2] = -1, push 2 -> [2]
        non-strict         -> pop 1, keep 2 -> ans[2] = 2, push 2 -> [2,2]
i=3  pop while top <= 4: empty -> ans[3] = -1, push 4 -> [4]
i=4  top=4 > 3             -> ans[4] = 4    push 3 -> [4,3]
i=5  top=3 > 1             -> ans[5] = 3    push 1 -> [4,3,1]
```

The two lenses are duals. Whether you "resolve on pop" or "answer on push" is a stylistic choice — both are O(n).

```mermaid
flowchart TB
    subgraph Resolve_on_Pop["Lens 1: resolve on pop (look right)"]
        A1[Walk left to right] --> A2[Pop violators<br/>they just found their answer = x]
        A2 --> A3[Push current index i]
    end
    subgraph Answer_on_Push["Lens 2: answer on push (look left)"]
        B1[Walk left to right] --> B2[Pop violators<br/>top now holds answer for i]
        B2 --> B3[Push current index i]
    end
```

> **Tip for the interview:** Pick one lens per problem and stick with it. Mixing both in one loop is what causes off-by-one bugs.

---

## 4. The Generic Template in Go

```go
// Returns nextGreater[i] = index of the first j > i with nums[j] > nums[i], or -1.
func nextGreaterIndex(nums []int) []int {
    n := len(nums)
    res := make([]int, n)
    for i := range res {
        res[i] = -1
    }
    stack := make([]int, 0, n) // stack of indices, values strictly decreasing

    for i, x := range nums {
        // Resolve everyone whose answer is x.
        for len(stack) > 0 && nums[stack[len(stack)-1]] < x {
            top := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            res[top] = i
        }
        stack = append(stack, i)
    }
    return res
}
```

A few staff-level habits to call out:

- **Store indices, not values.** Indices give you both the value (`nums[idx]`) and positional info (distance, span, boundary). Values lose half the information.
- **Pre-fill the result with the "no answer" sentinel.** Anything left on the stack at the end gets that default automatically.
- **Pre-allocate the stack.** `make([]int, 0, n)` avoids growth allocations; tiny but free.
- **Use `<` vs `<=` deliberately.** Strict comparisons match "strictly greater" semantics. Whether equal elements count as "greater" is the most common bug in this family.

---

## 5. Worked Problem 1 — Next Greater Element II (Circular)

> [LeetCode 503](https://leetcode.com/problems/next-greater-element-ii/). Same as before, but the array is circular: after the last element, you wrap around to index 0.

The trick that earns its keep here: **iterate the array twice** but only push during the first pass. Equivalently, run `i` from `0` to `2n - 1` and use `i % n`.

```go
func nextGreaterElements(nums []int) []int {
    n := len(nums)
    res := make([]int, n)
    for i := range res {
        res[i] = -1
    }
    stack := make([]int, 0, n)

    for i := 0; i < 2*n; i++ {
        x := nums[i%n]
        for len(stack) > 0 && nums[stack[len(stack)-1]] < x {
            top := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            res[top] = x
        }
        if i < n {
            stack = append(stack, i%n)
        }
    }
    return res
}
```

Why doubling works:

```mermaid
flowchart LR
    subgraph First_Pass["First pass i = 0..n-1: push and pop"]
        a1[push i] --> a2[resolve those that find answer]
    end
    subgraph Second_Pass["Second pass i = n..2n-1: pop only"]
        b1[no push] --> b2[wrap-around resolution<br/>elements left over from first pass]
    end
    First_Pass --> Second_Pass
```

After two passes, anything still on the stack genuinely has no greater element anywhere on the circle. Time `O(n)`, space `O(n)`.

---

## 6. Worked Problem 2 — Largest Rectangle in Histogram

> [LeetCode 84](https://leetcode.com/problems/largest-rectangle-in-histogram/). Given heights `[2, 1, 5, 6, 2, 3]`, find the largest rectangle that fits under the histogram.

This is the *signature* monotonic stack problem because the framing flip makes it elegant.

**Reframe:** Don't ask "what is the biggest rectangle?". Ask, **for each bar `i`, what is the widest rectangle that uses `heights[i]` as its shortest bar?**

That widest rectangle is bounded by:

- `L[i]` = index of the nearest **shorter** bar to the left of `i` (or `-1`)
- `R[i]` = index of the nearest **shorter** bar to the right of `i` (or `n`)
- Width = `R[i] - L[i] - 1`
- Area = `heights[i] * width`

The maximum over all `i` is the answer. This decomposition is the contribution-boundary idea, and once you see it, half this category becomes trivial.

```mermaid
flowchart LR
    L["L i = nearest shorter on left"] --- B["bar i = limiting height"] --- R["R i = nearest shorter on right"]
    B --> Area["Area = heights[i] * (R[i] - L[i] - 1)"]
```

Two passes of monotonic stack would compute `L` and `R` separately. The clever one-pass version resolves *both* boundaries at the moment a bar is popped:

```go
func largestRectangleArea(heights []int) int {
    n := len(heights)
    stack := make([]int, 0, n+1) // strictly increasing heights
    best := 0

    // Sentinel: append a 0-height bar to flush the stack at the end.
    h := append(heights, 0)

    for i := 0; i <= n; i++ {
        // While top is taller than current, top's right boundary is i.
        for len(stack) > 0 && h[stack[len(stack)-1]] > h[i] {
            top := stack[len(stack)-1]
            stack = stack[:len(stack)-1]

            height := h[top]
            // Left boundary is the new top, or -1 if stack is empty.
            left := -1
            if len(stack) > 0 {
                left = stack[len(stack)-1]
            }
            width := i - left - 1
            if area := height * width; area > best {
                best = area
            }
        }
        stack = append(stack, i)
    }
    return best
}
```

Why this works in one pass:

- The stack is **strictly increasing in height** (we pop equals or taller).
- When we pop bar `top`, the bar *now on top* is the nearest **shorter** bar to its left, by invariant. That gives `L[top]` for free.
- The current `i` is, by construction, the nearest shorter bar to the right of `top`. That gives `R[top]`.
- The trailing `0` sentinel guarantees every remaining bar is popped at the end.

Walk-through for `heights = [2, 1, 5, 6, 2, 3]`:

```text
i=0 h=2  push                                           stack=[0]
i=1 h=1  pop 0 -> H=2 W=1-(-1)-1=1 A=2  best=2
                push                                    stack=[1]
i=2 h=5  push                                           stack=[1,2]
i=3 h=6  push                                           stack=[1,2,3]
i=4 h=2  pop 3 -> H=6 W=4-2-1=1 A=6  best=6
         pop 2 -> H=5 W=4-1-1=2 A=10 best=10
                push                                    stack=[1,4]
i=5 h=3  push                                           stack=[1,4,5]
i=6 h=0  pop 5 -> H=3 W=6-4-1=1 A=3
         pop 4 -> H=2 W=6-1-1=4 A=8
         pop 1 -> H=1 W=6-(-1)-1=6 A=6
answer = 10
```

Time `O(n)`, space `O(n)`. The histogram framing carries straight into **LeetCode 85, Maximal Rectangle in a binary matrix**: build a height histogram per row and call this function once per row.

---

## 7. Worked Problem 3 — Trapping Rain Water

> [LeetCode 42](https://leetcode.com/problems/trapping-rain-water/). Given `height = [0,1,0,2,1,0,1,3,2,1,2,1]`, compute how much water is trapped above the bars.

Three solutions are interview-worthy. We'll cover the monotonic-stack one because it's the natural fit for this tutorial; the two-pointer version is even shorter and is the answer most candidates give. Knowing the stack version makes you sound like you've seen the family.

**Stack idea:** scan left to right. Maintain a stack of indices with **decreasing heights**. When a new bar `i` is taller than the top, the top is a *valley floor* between `stack[top-1]` (left wall) and `i` (right wall). Compute the trapped layer and pop.

```mermaid
flowchart LR
    L["left wall = stack second-from-top"] --- F["valley floor = popped top"] --- R["right wall = i"]
    F --> Trap["water added = (min(L,R) - floor) * (i - L - 1)"]
```

```go
func trap(height []int) int {
    stack := make([]int, 0, len(height)) // decreasing heights
    water := 0

    for i, h := range height {
        for len(stack) > 0 && height[stack[len(stack)-1]] < h {
            floor := stack[len(stack)-1]
            stack = stack[:len(stack)-1]
            if len(stack) == 0 {
                break // no left wall -> nothing to trap
            }
            left := stack[len(stack)-1]
            bounded := min(height[left], h) - height[floor]
            width := i - left - 1
            water += bounded * width
        }
        stack = append(stack, i)
    }
    return water
}

func min(a, b int) int { if a < b { return a }; return b } // for Go < 1.21
```

Each bar joins the stack once and leaves once. `O(n)` time, `O(n)` space. The two-pointer version reaches the same answer in `O(1)` extra space — mention both in the interview.

---

## 8. Cue Words That Should Make You Reach for a Stack

If the problem statement contains any of these, the monotonic stack is your first hypothesis:

- "next greater / smaller", "previous greater / smaller"
- "span" (consecutive days at most as large as today)
- "rectangle / area" under a histogram or in a matrix
- "trap", "container", "skyline visibility"
- "remove K digits to make smallest", "lexicographically smallest subsequence" (these are the *constructive* monotonic-stack family — pop suboptimal characters as long as you have removals to spare)

The constructive variants deserve a short callout because they look different but use the same machinery.

```go
// LeetCode 402 — Remove K Digits.
// Build the smallest possible number by removing exactly k digits.
func removeKdigits(num string, k int) string {
    stack := make([]byte, 0, len(num))
    for i := 0; i < len(num); i++ {
        for k > 0 && len(stack) > 0 && stack[len(stack)-1] > num[i] {
            stack = stack[:len(stack)-1]
            k--
        }
        stack = append(stack, num[i])
    }
    stack = stack[:len(stack)-k] // any leftover removals chop from the right

    out := stack
    for len(out) > 1 && out[0] == '0' {
        out = out[1:]
    }
    if len(out) == 0 {
        return "0"
    }
    return string(out)
}
```

The "remove if predecessor is bigger and we still have budget" rule **is** the monotonic-stack invariant, applied greedily.

---

## 9. From Stack to Deque — Why Sliding Windows Need More

Stacks have one open end. Sliding-window problems need two:

1. The **front** to evict elements that have left the window (oldest end).
2. The **back** to evict elements that lost a comparison to the newcomer (same as the stack rule).

Hence: a **monotonic deque**. The invariant is the same as the stack — values inside are monotonic — but we also drop indices that fell off the left edge.

```mermaid
flowchart LR
    F((front<br/>oldest, biggest)) --> M((...)) --> B((back<br/>newest))
    EvictFront[Pop from front<br/>if index <= i - k] -.-> F
    EvictBack[Pop from back<br/>while value <= nums i] -.-> B
```

The classic problem nails the model down.

---

## 10. Worked Problem 4 — Sliding Window Maximum

> [LeetCode 239](https://leetcode.com/problems/sliding-window-maximum/). Given `nums` and a window size `k`, return the maximum of every window of length `k`.

```go
func maxSlidingWindow(nums []int, k int) []int {
    n := len(nums)
    if n == 0 || k == 0 {
        return nil
    }
    out := make([]int, 0, n-k+1)
    dq := make([]int, 0, k) // indices, values strictly decreasing

    for i, x := range nums {
        // Evict from the back: anyone smaller can never be max while x is alive.
        for len(dq) > 0 && nums[dq[len(dq)-1]] < x {
            dq = dq[:len(dq)-1]
        }
        dq = append(dq, i)

        // Evict from the front: drop indices that fell out of the window.
        if dq[0] <= i-k {
            dq = dq[1:]
        }

        // Once the first window is fully formed, emit.
        if i >= k-1 {
            out = append(out, nums[dq[0]])
        }
    }
    return out
}
```

Why it's `O(n)`: each index is appended once and removed once across the whole run.

A trace for `nums = [1, 3, -1, -3, 5, 3, 6, 7]`, `k = 3`:

```text
i=0 x= 1  dq=[0]              (window incomplete)
i=1 x= 3  pop 0;       dq=[1] (window incomplete)
i=2 x=-1                dq=[1,2]    emit nums[1]=3
i=3 x=-3                dq=[1,2,3]  front 1 <= 3-3=0? no; emit 3
i=4 x= 5  pop 3,2,1;   dq=[4]      front ok; emit 5
i=5 x= 3                dq=[4,5]    emit 5
i=6 x= 6  pop 5,4;     dq=[6]      emit 6
i=7 x= 7  pop 6;       dq=[7]      emit 7
                                   out = [3,3,5,5,6,7]
```

> **Bug magnet:** If you store *values* instead of *indices* in the deque, you cannot do the front eviction by comparing to `i - k`. Always store indices.

---

## 11. Worked Problem 5 — Shortest Subarray with Sum at Least K

> [LeetCode 862](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/). Given an array that may contain **negative** numbers, find the length of the shortest subarray with sum `>= k`. Return `-1` if none exists.

This is the staff-level showcase. It combines prefix sums with a monotonic deque, and the negative-number twist is what kills the sliding-window solution that works for [LeetCode 209](https://leetcode.com/problems/minimum-size-subarray-sum/).

**Setup.** Let `P[i] = nums[0] + ... + nums[i-1]` so `P[0] = 0`. The sum of `nums[l..r]` is `P[r+1] - P[l]`. We want the smallest `r - l + 1` with `P[r+1] - P[l] >= k`, i.e. for each right index `j = r+1`, find the **largest** `i < j` with `P[i] <= P[j] - k`.

The deque stores **candidate left indices** in **strictly increasing prefix-sum order**. Two evictions:

1. **Front (answer harvest).** While `P[front] <= P[j] - k`, the pair `(front, j)` is feasible. Among all feasible fronts the one with the *largest index* gives the shortest subarray, so harvest greedily and pop — any later `j'` paired with this front would be a longer subarray, never better.
2. **Back (maintain monotonicity).** Before pushing `j`, pop while `P[back] >= P[j]`. A later left index `j` with smaller prefix sum dominates any earlier `back` with a larger prefix sum: it produces both a larger `P[r+1] - P[i]` *and* a shorter subarray for the same right boundary.

```mermaid
flowchart TB
    A[for each j in 0..n] --> B{P front <= P j - k ?}
    B -- yes --> C[ans = min ans, j - front<br/>pop front<br/>repeat]
    B -- no --> D{P back >= P j ?}
    D -- yes --> E[pop back<br/>repeat]
    D -- no --> F[push j]
    C --> D
    F --> A
```

```go
func shortestSubarray(nums []int, k int) int {
    n := len(nums)
    P := make([]int64, n+1)
    for i, v := range nums {
        P[i+1] = P[i] + int64(v)
    }

    ans := n + 1
    dq := make([]int, 0, n+1) // indices into P, P-values strictly increasing

    for j := 0; j <= n; j++ {
        // Harvest: any feasible front gives the shortest subarray ending at j-1.
        for len(dq) > 0 && P[dq[0]] <= P[j]-int64(k) {
            if d := j - dq[0]; d < ans {
                ans = d
            }
            dq = dq[1:]
        }
        // Maintain monotonicity: drop dominated tails.
        for len(dq) > 0 && P[dq[len(dq)-1]] >= P[j] {
            dq = dq[:len(dq)-1]
        }
        dq = append(dq, j)
    }

    if ans == n+1 {
        return -1
    }
    return ans
}
```

Two subtle correctness points to be ready to defend:

- **Why harvesting from the front is safe.** If `P[dq[0]] <= P[j] - k`, then for any `j' > j` the pair `(dq[0], j')` would only be longer than `(dq[0], j)`. Once a front is feasible, it can never produce a *shorter* answer later — pop it.
- **Why dropping the back is safe.** If `P[back] >= P[j]` and `back < j`, then for any future right index `r`, the pair `(j, r)` gives a sum `>= (back, r)` *and* a strictly shorter subarray. The back can never win.

Time `O(n)`, space `O(n)`.

---

## 12. Decision Tree — Stack vs Deque vs Two Pointers

```mermaid
flowchart TD
    Q[Pattern needed?] --> A1{Per-element answer<br/>about left/right neighbors?}
    A1 -- yes --> S1[Monotonic stack]
    A1 -- no --> A2{Sliding window of fixed<br/>or bounded size?}
    A2 -- yes --> A3{Need min or max in window?}
    A3 -- yes --> S2[Monotonic deque]
    A3 -- no --> S3[Plain two-pointer<br/>or hash counter]
    A2 -- no --> A4{Subarray sum<br/>with negatives?}
    A4 -- yes --> S4[Prefix sums + monotonic deque]
    A4 -- no --> S5[Sliding window<br/>two-pointer]
```

Quick rules of thumb:

- **All non-negative + want a sum constraint** → two pointers, no deque.
- **Negatives possible + want a sum constraint** → prefix sum + monotonic deque.
- **Per-index nearest-greater / nearest-smaller** → stack.
- **Window-min / window-max** → deque.
- **Greedy "drop bad predecessors with a budget"** → constructive monotonic stack (Remove K Digits, 132 Pattern, Smallest Subsequence).

---

## 13. Pitfalls Cheat Sheet

| Bug                                  | Symptom                                | Fix                                                                           |
| ------------------------------------ | -------------------------------------- | ----------------------------------------------------------------------------- |
| Storing values, not indices          | Can't compute spans or evict by window | Store indices; look up values when needed                                     |
| `<` vs `<=`                          | Off-by-one on equal elements           | Decide once: do equals belong "to me" or "to the next element"?               |
| Forgetting the sentinel              | Bars left on stack at end of histogram | Append a 0 (or `MIN_INT`) at the end, or drain after the loop                 |
| Deque holds too much                 | `O(n^2)` worst case                    | Both eviction directions must run; missing back-evict kills it                |
| Mixing two lenses in one loop        | Inconsistent boundaries                | Pick "answer-on-pop" or "answer-on-push" and stick to one                     |
| Negative numbers in sliding window   | Two-pointer breaks                     | Switch to prefix sum + monotonic deque                                        |
| Front-popping a Go slice forever     | Hidden growth of the underlying array  | `dq = dq[1:]` is O(1) but holds the head; copy out if running on huge inputs  |

---

## 14. Interview Playbook — How to Talk Through It

When this pattern comes up, say these things in this order. It signals seniority without being verbose.

1. **Restate as "for each index, find ___".** Almost every problem in this family becomes obvious once framed that way.
2. **Name the brute force and its complexity.** `O(n^2)` from a nested scan.
3. **Identify the wasted work.** "Most elements aren't their own answer; they should wait." That sentence buys you the pattern.
4. **State the invariant you'll maintain.** *"I'll keep a stack/deque of indices whose answers are pending, with values strictly decreasing/increasing."*
5. **Argue amortized O(n) up front.** "Each index pushed once and popped once."
6. **Decide the strict-vs-non-strict comparison out loud.** Mention what happens with duplicates.
7. **Code the loop, then walk a small example.** A worked trace catches off-by-one bugs in real time.
8. **Mention alternative views.** Two-pointer for trapping rain water; prefix sum + deque vs binary search + sorted set for shortest subarray. Showing you know multiple solutions is the actual seniority signal.

---

## 15. Practice Set — Curated and Leveled

Each row is "the smallest set you should be fluent in to declare you own this pattern."

| Tier    | Problem                                              | Key idea                                                |
| ------- | ---------------------------------------------------- | ------------------------------------------------------- |
| Warmup  | LC 496 — Next Greater Element I                      | Vanilla stack + map                                     |
| Warmup  | LC 739 — Daily Temperatures                          | Distance via index difference                           |
| Warmup  | LC 901 — Online Stock Span                           | Stack of (price, span) pairs                            |
| Core    | LC 503 — Next Greater Element II                     | Circular: iterate `2n`                                  |
| Core    | LC 84  — Largest Rectangle in Histogram              | Contribution boundaries; sentinel                       |
| Core    | LC 85  — Maximal Rectangle                           | LC 84 per row                                           |
| Core    | LC 42  — Trapping Rain Water                         | Stack pair-up or two-pointer                            |
| Core    | LC 239 — Sliding Window Maximum                      | Monotonic deque                                         |
| Core    | LC 1019 — Next Greater Node in Linked List           | Convert to slice + stack                                |
| Stretch | LC 862 — Shortest Subarray Sum at Least K            | Prefix sum + monotonic deque                            |
| Stretch | LC 1438 — Longest Subarray with Abs Diff <= Limit    | Two monotonic deques (max and min)                      |
| Stretch | LC 402 — Remove K Digits                             | Greedy constructive stack with budget                   |
| Stretch | LC 316 — Remove Duplicate Letters                    | Constructive stack + last-occurrence counts             |
| Stretch | LC 456 — 132 Pattern                                 | Reverse scan + stack tracking "second-largest seen"     |
| Boss    | LC 2104 — Sum of Subarray Ranges (`O(n)` version)    | Two passes: contribution of each element as max / min   |
| Boss    | LC 768 — Max Chunks To Make Sorted II                | Stack of running maxes of merged chunks                 |

If you can solve any **two warmups + two cores + one stretch** without a hint, in fewer than 25 minutes each, this pattern is done. Move on.

---

## 16. One-Page Mental Summary

```text
MONOTONIC STACK
  goal:   per-index "next/previous greater/smaller"
  trick:  push index; before push, pop violators
  pop:    that's where you record the answer
  cost:   O(n) amortized; O(n) space

MONOTONIC DEQUE
  goal:   min/max over a sliding (or bounded) window
  extra:  also evict from the FRONT when index leaves the window
  store:  indices (so you can compare with i - k)
  cost:   O(n) amortized; O(k) space

PREFIX SUM + MONOTONIC DEQUE
  goal:   subarray-sum constraints with negatives allowed
  trick:  P[j] - P[i] >= k  =>  for each j, want max i with P[i] <= P[j] - k
  evict:  front when feasible (harvest); back to keep P increasing
```

Internalize the three blocks above and you have ~80% of the value of this entire tutorial in one screen.
