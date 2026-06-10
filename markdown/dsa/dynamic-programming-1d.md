# Dynamic Programming — 1-D Patterns

This note continues [`dynamic-programming.md`](dynamic-programming.md), which establishes the four-step pipeline (`recursion → memoization → tabulation → space optimization`) and the index-inversion calculation. Read that first — here we *apply* it, changing exactly one dimension of **Climbing Stairs** per problem so the method stays automatic and only the new idea needs thought.

![How the 1-D problems derive from Climbing Stairs](assets/dynamic-programming-1d/dp-1d-map.svg)

| Problem | One dimension changed | New idea to absorb |
| --- | --- | --- |
| Frog Jump | counting **sum** → **min** energy | optimization recurrence (min/max instead of +) |
| Frog Jump with K | fixed 2-step window → up to **k** | variable look-back window + its space-opt limit |
| House Robber | "how did I arrive" → **take / skip** | the pick-or-leave choice that seeds subsequence DP |
| House Robber II | line → **circle** | reduce a wrap-around constraint to two linear runs |

> **Helpers used below** (Go 1.21+ has builtin `min`/`max` for ordered types):
>
> ```go
> func abs(x int) int { if x < 0 { return -x }; return x }
> const INF = 1 << 30
> ```

---

## Problem 2: Frog Jump

> **Problem.** `heights[i]` is the height of stair `i`. A frog starts on stair `0` and wants to reach stair `n-1`. From stair `i` it may jump to `i+1` or `i+2`, spending `|heights[i] - heights[j]|` energy. Return the **minimum total energy**. (Striver's classic; no exact LeetCode counterpart, but it is the optimization twin of [Min Cost Climbing Stairs](https://leetcode.com/problems/min-cost-climbing-stairs/).)

**The only change from Climbing Stairs:** we are no longer *counting* paths, we are *optimizing* one. So the combine step becomes **`min`** instead of **`+`**, and each edge now carries a cost.

1. **State.** `f(i)` = minimum energy to reach stair `i`.
2. **Choices.** Arrive from `i-1` (cost `|h[i]-h[i-1]|`) or from `i-2` (cost `|h[i]-h[i-2]|`).
3. **Combine.** Take the **min** of the two arrival costs.

```text
f(i) = min( f(i-1) + |h[i]-h[i-1]|,  f(i-2) + |h[i]-h[i-2]| )
f(0) = 0
```

![Frog Jump: pick the cheaper of two incoming jumps](assets/dynamic-programming-1d/frog-jump-choice.svg)

### Step 1 — Recursion

```go
func frogJump(h []int) int {
    n := len(h)
    var f func(i int) int
    f = func(i int) int {
        if i == 0 {
            return 0 // already home, no energy spent
        }
        best := f(i-1) + abs(h[i]-h[i-1])
        if i > 1 {
            best = min(best, f(i-2)+abs(h[i]-h[i-2]))
        }
        return best
    }
    return f(n - 1)
}
```

Same exponential blow-up as Climbing Stairs — `f(i-1)` and `f(i-2)` re-expand the same stairs.

### Step 2 — Memoization

```go
func frogJump(h []int) int {
    n := len(h)
    dp := make([]int, n)
    for i := range dp {
        dp[i] = -1
    }
    var f func(i int) int
    f = func(i int) int {
        if i == 0 {
            return 0
        }
        if dp[i] != -1 {
            return dp[i]
        }
        best := f(i-1) + abs(h[i]-h[i-1])
        if i > 1 {
            best = min(best, f(i-2)+abs(h[i]-h[i-2]))
        }
        dp[i] = best
        return best
    }
    return f(n - 1)
}
```

`O(n)` time, `O(n)` cache + `O(n)` stack.

### Step 3 — Tabulation (translate the memo)

The same theme as every note: **build the memoised version first, then translate it into a table by flipping the index.** The 1-D flip is identical to Climbing Stairs — seed the base case, then run `i` upward instead of recursing downward.

![Memoize first, then flip the index from n→0 to 0→n](assets/dynamic-programming/index-inversion.svg)

> The diagram uses Climbing Stairs (`+`), but the translation is recurrence-agnostic: here the combine is `min` and edges carry a cost, yet the checklist — copy base cases, flip the index, swap `f` for `dp` — applies verbatim.

```go
func frogJump(h []int) int {
    n := len(h)
    dp := make([]int, n)
    dp[0] = 0
    for i := 1; i < n; i++ { // index runs UP from base
        best := dp[i-1] + abs(h[i]-h[i-1])
        if i > 1 {
            best = min(best, dp[i-2]+abs(h[i]-h[i-2]))
        }
        dp[i] = best
    }
    return dp[n-1]
}
```

### Step 4 — Space optimization

The transition still reaches back only two cells, so two variables suffice.

```go
func frogJump(h []int) int {
    n := len(h)
    prev2, prev1 := 0, 0 // dp[i-2], dp[i-1]; dp[0]=0
    for i := 1; i < n; i++ {
        best := prev1 + abs(h[i]-h[i-1])
        if i > 1 {
            best = min(best, prev2+abs(h[i]-h[i-2]))
        }
        prev2, prev1 = prev1, best // slide the window
    }
    return prev1
}
```

`O(n)` time, `O(1)` space. **The pipeline did not change at all** — only `+` became `min` and edges gained a cost. That is the entire lesson of this problem.

---

## Problem 3: Frog Jump with K distances

> **Problem.** Same as Frog Jump, but the frog may jump from `1` up to `k` stairs ahead. Minimize energy.

**The change:** the look-back window is no longer a fixed 2 — it is **up to `k`**. The recurrence gains an inner loop.

```text
f(i) = min over j = 1..k (with i-j >= 0) of  f(i-j) + |h[i]-h[i-j]|
```

![The look-back window widens from 2 to k](assets/dynamic-programming-1d/frog-k-window.svg)

Recursion and memoization are the obvious analogs of Frog Jump (just loop `j` from `1` to `k` instead of handling two cases). The tabulation makes the new shape clearest:

```go
func frogJumpK(h []int, k int) int {
    n := len(h)
    dp := make([]int, n)
    dp[0] = 0
    for i := 1; i < n; i++ {
        best := INF
        for j := 1; j <= k && i-j >= 0; j++ { // scan the last k stairs
            best = min(best, dp[i-j]+abs(h[i]-h[i-j]))
        }
        dp[i] = best
    }
    return dp[n-1]
}
```

```text
Time   O(n * k)   (the inner loop)
Space  O(n)
```

**Why you cannot collapse to two variables here.** The space-optimization rule from the hub says you may drop the array only when the transition reads a *fixed, bounded* number of previous cells. This transition reads the last `k`, so the best you can do is keep a **window of size `O(k)`** (a ring buffer). This is the exact boundary the rule was drawing — a great point to state out loud in an interview.

> **Advanced, optional.** The `O(n·k)` can be pushed to `O(n)` with a **monotonic deque** that keeps the best `dp[i-j]` over the sliding window — the same structure used for Sliding Window Maximum. See [`monotonic-stack-queue-recreated.md`](monotonic-stack-queue-recreated.md). Mention it as a follow-up; tabulation is enough to pass.

---

## Problem 4: House Robber (Maximum Sum of Non-Adjacent Elements)

> **Problem.** Given house values `nums`, choose a subset with **maximum sum such that no two chosen houses are adjacent**. ([LeetCode 198](https://leetcode.com/problems/house-robber/).)

**The change in framing:** instead of "how did I arrive at `i`", we ask "**do I take house `i` or not?**" — the **pick / skip** decision. This is the single most important pattern in DP, because every subsequence / knapsack problem is built on it.

1. **State.** `f(i)` = max sum robbing among houses `0..i`.
2. **Choices.**
   - **Take `i`:** collect `nums[i]`, but house `i-1` is now off-limits, so add `f(i-2)`.
   - **Skip `i`:** collect nothing here; carry `f(i-1)`.
3. **Combine.** Take the **max**.

```text
f(i) = max( nums[i] + f(i-2),  f(i-1) )
f(0) = nums[0]
```

![Take house i or skip it](assets/dynamic-programming-1d/house-robber-take-skip.svg)

### Step 1 — Recursion

```go
func rob(nums []int) int {
    var f func(i int) int
    f = func(i int) int {
        if i == 0 {
            return nums[0]
        }
        if i < 0 {
            return 0 // taking i=1 reaches f(-1): nothing before it
        }
        take := nums[i] + f(i-2)
        skip := f(i - 1)
        return max(take, skip)
    }
    return f(len(nums) - 1)
}
```

### Step 3 — Tabulation

(Memoization is the same `dp[i] != -1` cache pattern as before; we go straight to the table.)

```go
func rob(nums []int) int {
    n := len(nums)
    if n == 0 {
        return 0
    }
    dp := make([]int, n)
    dp[0] = nums[0]
    for i := 1; i < n; i++ {
        take := nums[i]
        if i > 1 {
            take += dp[i-2]
        }
        skip := dp[i-1]
        dp[i] = max(take, skip)
    }
    return dp[n-1]
}
```

### Step 4 — Space optimization

Look-back is two cells → two variables. This is the version to memorize; it is clean enough to write from scratch under pressure:

```go
func rob(nums []int) int {
    prev2, prev1 := 0, 0 // best up to i-2, best up to i-1
    for _, x := range nums {
        cur := max(prev1, prev2+x) // skip vs take
        prev2, prev1 = prev1, cur
    }
    return prev1
}
```

`O(n)` time, `O(1)` space. `prev2 + x` is *take*, `prev1` is *skip* — the whole problem in one line.

---

## Problem 5: House Robber II (circular)

> **Problem.** Same as House Robber, but the houses are arranged in a **circle**, so the first and last are adjacent. ([LeetCode 213](https://leetcode.com/problems/house-robber-ii/).)

**The change:** one new constraint — `nums[0]` and `nums[n-1]` can't both be taken. Rather than invent a new recurrence, **reduce it to the problem we already solved**: in any valid plan you either skip the first house or skip the last (you can't keep both). So run the linear robber twice and take the better.

```text
answer = max( robLinear(nums[0 .. n-2]),   // exclude the last house
              robLinear(nums[1 .. n-1]) )   // exclude the first house
```

![A circle is two linear runs](assets/dynamic-programming-1d/house-robber-circular.svg)

```go
func robCircular(nums []int) int {
    n := len(nums)
    if n == 1 {
        return nums[0] // a single house has no "circle" to break
    }
    return max(robLinear(nums[:n-1]), robLinear(nums[1:]))
}

func robLinear(nums []int) int {
    prev2, prev1 := 0, 0
    for _, x := range nums {
        cur := max(prev1, prev2+x)
        prev2, prev1 = prev1, cur
    }
    return prev1
}
```

All four pipeline stages are **inherited** from the linear solver — we did not re-derive anything. The reusable move here is the reduction: *a circular / wrap-around constraint usually becomes two linear cases that fix one endpoint each.* The same trick appears in circular-array problems and Sliding Window Maximum on a ring.

---

## Recall card — 1-D DP

```text
ALL of these reuse the hub pipeline; only the recurrence moves.

Frog Jump        f(i) = min( f(i-1)+|Δ|, f(i-2)+|Δ| ), f(0)=0     sum -> min
Frog Jump K      f(i) = min_{j=1..k} f(i-j)+|Δ|                    window = k -> O(k) space only
House Robber     f(i) = max( a[i]+f(i-2), f(i-1) )                 take / skip (+x vs carry)
House Robber II  max( robLinear(drop last), robLinear(drop first)) circle -> 2 linear runs

CHOOSE THE COMBINE: count -> sum | optimize -> min/max
SPACE-OPT LIMIT:    fixed look-back -> O(1); window k -> O(k)
TAKE/SKIP one-liner: cur = max(prev1, prev2 + x)
```

---

## What's next

The take/skip move you just learned is the gateway to the rest of the series:

- **Grids / 2-D DP** — Unique Paths, Minimum Path Sum, Triangle: now *two* indices invert at once.
- **DP on subsequences** — Subset Sum, Partition Equal Subset, 0/1 Knapsack, Coin Change: take/skip with a second state (remaining capacity).
- **Strings** — LCS, Edit Distance: take/skip over two sequences.
