# Dynamic Programming — Subsequences / Knapsack

Continues the series ([hub](dynamic-programming.md) · [1-D](dynamic-programming-1d.md) · [grids](dynamic-programming-grids.md)). This is the highest-yield FAANG family, and it is built entirely on the **take / skip** move from House Robber — now with a **second state**: a remaining capacity (a target, a weight budget, an amount).

The state is a pair `(index, capacity)`, and at every item you make the same decision:

![Take or skip at item i, carrying a remaining target](assets/dynamic-programming-subsequences/take-skip-2state.svg)

- **Skip** item `i`: move to `(i-1, capacity)` — capacity unchanged.
- **Take** item `i` (only if it fits): move to `(i-1, capacity - weight[i])` — capacity shrinks.

How you *combine* the two branches is the only thing that varies across the whole family:

![The subsequence / knapsack family](assets/dynamic-programming-subsequences/subseq-map.svg)

| Problem | Combine | Item reuse |
| --- | --- | --- |
| Subset Sum = target | boolean **OR** | once (0/1) |
| Partition Equal Subset | reduce to Subset Sum | once |
| 0/1 Knapsack | **max** value | once (0/1) |
| Coin Change (min) | **min** count | unlimited (unbounded) |
| Coin Change 2 (count) | **sum** of ways | unlimited (unbounded) |

> Go 1.21+ has builtin `min`/`max`; `const INF = 1 << 30`.

---

## Problem 1: Subset Sum equal to target

> **Problem.** Given `nums` (non-negative) and a `target`, is there a subset that sums exactly to `target`? (Striver DP-14; the boolean foundation of the family.)
> **Example.** `nums = [3, 34, 4, 12, 5, 2]`, `target = 9` → `true` — the subset `{4, 5}`.

**Empty array boundary.** The recurrence below assumes row/item `0` exists. If `len(nums) == 0`, the answer is simply `target == 0`: the empty subset can make sum `0`, and cannot make any positive target.

1. **State.** `f(i, t)` = can we form sum `t` using items `0..i`?
2. **Choices.** Skip `i` → `f(i-1, t)`. Take `i` (if `nums[i] ≤ t`) → `f(i-1, t-nums[i])`.
3. **Combine.** Boolean **OR** (either branch succeeding is enough).

```text
f(i, t) = f(i-1, t)  OR  f(i-1, t - nums[i])
f(i, 0) = true                  (empty subset reaches 0)
f(0, t) = (nums[0] == t) for t > 0
```

### Step 1 — Recursion

```go
func subsetSum(nums []int, target int) bool {
    n := len(nums)
    if n == 0 {
        return target == 0
    }

    var f func(i, t int) bool
    f = func(i, t int) bool {
        if t == 0 {
            return true // nothing left to pick
        }
        if i == 0 {
            return nums[0] == t
        }
        skip := f(i-1, t)
        if skip {
            return true
        }
        if nums[i] <= t {
            return f(i-1, t-nums[i]) // take
        }
        return false
    }
    return f(n-1, target)
}
```

The recursion branches twice per item → `O(2^n)`. But the state `(i, t)` has only `n × (target+1)` distinct values, so most calls repeat.

### Step 2 — Memoization

Cache on the pair `(i, t)`. (Booleans need a three-way cell — unknown / false / true.)

```go
func subsetSum(nums []int, target int) bool {
    n := len(nums)
    if n == 0 {
        return target == 0
    }

    dp := make([][]int8, n)
    for i := range dp {
        dp[i] = make([]int8, target+1)
        for t := range dp[i] {
            dp[i][t] = -1 // -1 unknown, 0 false, 1 true
        }
    }
    var f func(i, t int) bool
    f = func(i, t int) bool {
        if t == 0 {
            return true
        }
        if i == 0 {
            return nums[0] == t
        }
        if dp[i][t] != -1 {
            return dp[i][t] == 1
        }
        res := f(i-1, t)
        if !res && nums[i] <= t {
            res = f(i-1, t-nums[i])
        }
        if res {
            dp[i][t] = 1
        } else {
            dp[i][t] = 0
        }
        return res
    }
    return f(n-1, target)
}
```

`O(n·target)` time and space (+ stack).

### Step 3 — Tabulation

The table is **items × capacity**. Each cell reads the row above twice — the same column (skip) and the column shifted left by the item's value (take):

![The knapsack table: skip is directly above, take is above shifted left](assets/dynamic-programming-subsequences/knapsack-grid.svg)

```go
func subsetSum(nums []int, target int) bool {
    n := len(nums)
    if n == 0 {
        return target == 0
    }

    dp := make([][]bool, n)
    for i := range dp {
        dp[i] = make([]bool, target+1)
        dp[i][0] = true // t = 0 is always reachable
    }
    if nums[0] <= target {
        dp[0][nums[0]] = true
    }
    for i := 1; i < n; i++ {
        for t := 1; t <= target; t++ {
            skip := dp[i-1][t]
            take := false
            if nums[i] <= t {
                take = dp[i-1][t-nums[i]]
            }
            dp[i][t] = skip || take
        }
    }
    return dp[n-1][target]
}
```

### Step 4 — Space optimization

A row only needs the **previous row**, so keep two rows (`prev`, `cur`) — `O(target)` space.

```go
func subsetSum(nums []int, target int) bool {
    if len(nums) == 0 {
        return target == 0
    }

    prev := make([]bool, target+1)
    prev[0] = true
    if nums[0] <= target {
        prev[nums[0]] = true
    }
    for i := 1; i < len(nums); i++ {
        cur := make([]bool, target+1)
        cur[0] = true
        for t := 1; t <= target; t++ {
            take := false
            if nums[i] <= t {
                take = prev[t-nums[i]]
            }
            cur[t] = prev[t] || take
        }
        prev = cur
    }
    return prev[target]
}
```

This can be squeezed to a **single array** — but only if you iterate `t` from **high to low**, for the subtle reason explained in the Knapsack section next.

---

## Problem 2: Partition Equal Subset Sum

> **Problem.** Can `nums` be split into two subsets with **equal** sums? ([LeetCode 416](https://leetcode.com/problems/partition-equal-subset-sum/).)
> **Example.** `nums = [1, 5, 11, 5]` → `true` — split into `{1, 5, 5}` and `{11}`, each summing to `11`.

**Pure reduction.** Two equal halves means each half is `total/2`. If `total` is odd, it's impossible; otherwise it's exactly *"is there a subset summing to `total/2`?"* — the problem we just solved.

```go
func canPartition(nums []int) bool {
    total := 0
    for _, x := range nums {
        total += x
    }
    if total%2 != 0 {
        return false // an odd total can't split evenly
    }
    return subsetSum(nums, total/2)
}
```

The reusable lesson: **before inventing a recurrence, check whether the problem is a known one in disguise.** Subset-difference, "count subsets with sum K", and "target sum (assign ±)" all reduce to this same subset-sum core.

---

## Problem 3: 0/1 Knapsack

> **Problem.** Items have `weight[i]` and `value[i]`; a bag holds capacity `W`. Maximize total value without exceeding `W`, each item used **at most once**. (Striver DP-19; the named problem of the family.)
> **Example.** `weight = [1, 3, 4, 5]`, `value = [1, 4, 5, 7]`, `W = 7` → `9` — take items of weight `3 + 4` for value `4 + 5`.

**The change:** boolean **OR** becomes **max value**, and taking adds `value[i]`.

```text
f(i, w) = max( f(i-1, w),                       // skip
               value[i] + f(i-1, w - weight[i]) ) // take, if weight[i] <= w
base: f(0, w) = value[0] if weight[0] <= w, else 0
```

### Step 1 — Recursion

```go
func knapsack(weight, value []int, W int) int {
    var f func(i, w int) int
    f = func(i, w int) int {
        if i == 0 { // only the first item is left to consider
            if weight[0] <= w {
                return value[0]
            }
            return 0
        }
        skip := f(i-1, w)
        take := 0
        if weight[i] <= w {
            take = value[i] + f(i-1, w-weight[i])
        }
        return max(skip, take)
    }
    return f(len(weight)-1, W)
}
```

Two branches per item → `O(2^n)`, but the state `(i, w)` has only `n × (W+1)` distinct values.

### Step 2 — Memoization

Cache on the pair `(i, w)`:

```go
func knapsack(weight, value []int, W int) int {
    n := len(weight)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, W+1)
        for w := range dp[i] {
            dp[i][w] = -1
        }
    }
    var f func(i, w int) int
    f = func(i, w int) int {
        if i == 0 {
            if weight[0] <= w {
                return value[0]
            }
            return 0
        }
        if dp[i][w] != -1 {
            return dp[i][w]
        }
        skip := f(i-1, w)
        take := 0
        if weight[i] <= w {
            take = value[i] + f(i-1, w-weight[i])
        }
        dp[i][w] = max(skip, take)
        return dp[i][w]
    }
    return f(n-1, W)
}
```

`O(n·W)` time and space (+ stack).

### Step 3 — Tabulation (translate the memo)

Same theme as every note: **translate the memoised recursion into a table.** The only twist for a `(item, capacity)` state is that the **item index flips** while the **capacity becomes an extra inner loop** that is *not* flipped:

![Recursion to tabulation for the knapsack state](assets/dynamic-programming-subsequences/knapsack-index-inversion.svg)

1. **Declare** `dp[n][W+1]`, where `dp[i][w]` plays the role of `f(i, w)`.
2. **Copy the base case** — the `i == 0` row: `dp[0][w] = value[0]` for every `w ≥ weight[0]`, else `0`.
3. **Invert the changing index.** Recursion's `i` ran `n-1 → 0`; the loop runs `i: 1 → n-1`. The capacity `w` is the *extra* parameter, so it gets its own inner loop `0 → W`.
4. **Copy the recurrence**, swapping every `f(...)` for `dp[...]`.

```go
func knapsack(weight, value []int, W int) int {
    n := len(weight)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, W+1)
    }
    // 2. base case = the i==0 row
    for w := weight[0]; w <= W; w++ {
        dp[0][w] = value[0]
    }
    // 3. i inverted to run upward; w is the extra inner loop
    for i := 1; i < n; i++ {
        for w := 0; w <= W; w++ {
            skip := dp[i-1][w]
            take := 0
            if weight[i] <= w {
                take = value[i] + dp[i-1][w-weight[i]]
            }
            dp[i][w] = max(skip, take) // 4. same recurrence, dp instead of f
        }
    }
    return dp[n-1][W]
}
```

The only new wrinkle versus 1-D tabulation is that the recursion's **second argument becomes a second loop** — the capacity parameter is swept `0 → W` inside the item loop. Everything else is the identical "copy base cases, invert the index, copy the recurrence" move.

### Step 4 — Space optimization (and why the direction matters)

Collapse to a single array. For **0/1** you must iterate capacity **high → low**, so that `dp[w-weight[i]]` still holds the **previous item's** value when you read it. Going low → high would let the same item be picked twice.

![One array: high-to-low keeps it 0/1, low-to-high makes it unbounded](assets/dynamic-programming-subsequences/knapsack-1row-direction.svg)

```go
func knapsack(weight, value []int, W int) int {
    dp := make([]int, W+1)
    for w := weight[0]; w <= W; w++ {
        dp[w] = value[0]
    }
    for i := 1; i < len(weight); i++ {
        for w := W; w >= weight[i]; w-- { // HIGH -> LOW: dp[w-wt] is still the previous item
            dp[w] = max(dp[w], value[i]+dp[w-weight[i]])
        }
    }
    return dp[W]
}
```

`O(n·W)` time, `O(W)` space. **This high-to-low detail is one of the most common interview "gotchas" in DP** — be ready to explain it.

---

## Problem 4: Coin Change (minimum coins)

> **Problem.** Given coin denominations (infinite supply of each) and an `amount`, return the **fewest** coins that sum to `amount`, or `-1` if impossible. ([LeetCode 322](https://leetcode.com/problems/coin-change/); **unbounded** knapsack.)
> **Example.** `coins = [1, 2, 5]`, `amount = 11` → `3` — `5 + 5 + 1`.

**The change:** items are **reusable**. The only edit to the recurrence is that *take* stays on the **same item** `i` instead of moving to `i-1`:

![0/1 take moves to i-1; unbounded take stays on i](assets/dynamic-programming-subsequences/01-vs-unbounded.svg)

```text
f(i, a) = min( f(i-1, a),               // skip this coin entirely
               1 + f(i, a - coin[i]) )  // take one, stay on i (can take again)
base: f(0, a) = a/coin[0] if a % coin[0] == 0, else INF
```

### Step 1 — Recursion

```go
func coinChange(coins []int, amount int) int {
    n := len(coins)
    var f func(i, a int) int
    f = func(i, a int) int {
        if i == 0 { // only the first coin is available
            if a%coins[0] == 0 {
                return a / coins[0]
            }
            return INF // a is not a multiple of coin[0]
        }
        skip := f(i-1, a)
        take := INF
        if coins[i] <= a {
            take = 1 + f(i, a-coins[i]) // stay on i: the coin can repeat
        }
        return min(skip, take)
    }
    if res := f(n-1, amount); res < INF {
        return res
    }
    return -1
}
```

The self-reference `f(i, a-coins[i])` — recursing on `i`, **not** `i-1` — is exactly what makes a coin reusable. (Memoization is the same `dp[i][a]` cache pattern as before.)

### Step 2 — Tabulation

Apply the transformation: declare `dp[n][amount+1]`, copy the `i == 0` base row, invert `i` to run upward, and copy the recurrence.

```go
func coinChange(coins []int, amount int) int {
    n := len(coins)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, amount+1)
    }
    for a := 0; a <= amount; a++ { // base: row 0 uses only coin[0]
        if a%coins[0] == 0 {
            dp[0][a] = a / coins[0]
        } else {
            dp[0][a] = INF
        }
    }
    for i := 1; i < n; i++ {
        for a := 0; a <= amount; a++ {
            skip := dp[i-1][a]
            take := INF
            if coins[i] <= a {
                take = 1 + dp[i][a-coins[i]] // same row i, so the coin repeats
            }
            dp[i][a] = min(skip, take)
        }
    }
    if dp[n-1][amount] < INF {
        return dp[n-1][amount]
    }
    return -1
}
```

`take` reads `dp[i][a-coins[i]]` — the **same row** `i`. Because `a-coins[i] < a` and the row fills left to right, that cell already accounts for using coin `i`, so the coin can be reused. This is precisely why the single-array version must sweep amount **low → high**.

### Step 3 — Space optimization

Skip reads the row above and take reads the current row, so a single array suffices — iterate amount **low → high** (the opposite of 0/1):

```go
func coinChange(coins []int, amount int) int {
    dp := make([]int, amount+1)
    for a := 1; a <= amount; a++ {
        dp[a] = INF
    }
    for _, c := range coins {
        for a := c; a <= amount; a++ { // LOW -> HIGH: reuse is allowed
            if dp[a-c]+1 < dp[a] {
                dp[a] = dp[a-c] + 1
            }
        }
    }
    if dp[amount] >= INF {
        return -1 // amount not reachable
    }
    return dp[amount]
}
```

The single line that flips 0/1 ↔ unbounded is the **loop direction** (and whether *take* recurses on `i` or `i-1`). Same table, opposite sweep.

---

## Problem 5: Coin Change 2 (count the ways)

> **Problem.** Count the number of **distinct combinations** of coins that sum to `amount` (unlimited supply). ([LeetCode 518](https://leetcode.com/problems/coin-change-ii/).)
> **Example.** `coins = [1, 2, 5]`, `amount = 5` → `4` — `{5}`, `{2,2,1}`, `{2,1,1,1}`, `{1,1,1,1,1}`.

**The change:** combine by **sum** instead of `min` — count, don't minimize.

```text
f(i, a) = f(i-1, a)          // ways without coin i
        + f(i, a - coin[i])  // ways using coin i (stay on i, unbounded)
```

```go
func change(amount int, coins []int) int {
    dp := make([]int, amount+1)
    dp[0] = 1 // one way to make 0: choose nothing
    for _, c := range coins { // coin loop OUTSIDE
        for a := c; a <= amount; a++ {
            dp[a] += dp[a-c]
        }
    }
    return dp[amount]
}
```

> **The combinations-vs-permutations gotcha.** Keeping the **coin loop outermost** counts each *combination* once (`{1,2}` and `{2,1}` are the same). If you swapped the loops (amount outer, coins inner), you would count ordered *sequences* — a different problem (that ordering is exactly [LeetCode 377](https://leetcode.com/problems/combination-sum-iv/), Combination Sum IV). Loop order encodes the meaning here.

---

## Recall card — subsequences / knapsack

```text
STATE       (index, capacity)   ·   move: take or skip
            skip -> (i-1, cap)
            take -> (i-1, cap - w[i])   [0/1]   or   (i, cap - w[i])   [unbounded]

COMBINE     boolean -> OR   |   count -> SUM   |   optimize -> MIN/MAX
            (take also adds value, or +1 coin)

TABLE       rows = items, cols = capacity
            skip = dp[i-1][cap]            (cell above)
            take = dp[i-1][cap - w[i]]     (above, shifted left by w[i])

1-ARRAY     0/1        -> iterate capacity HIGH -> LOW   (no reuse)
            unbounded  -> iterate capacity LOW  -> HIGH  (reuse)

COUNT WAYS  coin loop OUTSIDE -> combinations ; amount loop outside -> permutations

REDUCTIONS  Partition = subsetSum(total/2) ; many "subset with sum K" variants reduce here
```

---

## What's next

The take/skip move generalizes from one sequence to **two**. The next family aligns or edits two strings:

- **Strings** — Longest Common Subsequence, Edit Distance, Longest Palindromic Subsequence, Distinct Subsequences.
- The state becomes `(i, j)` — a pointer into each string — and the choice is *match / skip-from-A / skip-from-B*.
