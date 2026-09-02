# Dynamic Programming — Stocks

Continues the series ([hub](dynamic-programming.md) · [1-D](dynamic-programming-1d.md) · [grids](dynamic-programming-grids.md) · [subsequences](dynamic-programming-subsequences.md) · [strings](dynamic-programming-strings.md) · [string state shapes](dynamic-programming-string-state-shape.md)). The stock problems are the cleanest example of **DP on a state machine**: the state is not just an index, it is *where you are standing* — and each day you choose a transition.

![The buy/sell state machine](assets/dynamic-programming-stocks/stock-state-machine.svg)

Two states, **OUT** (holding cash) and **IN** (holding stock). Each day you pick a transition: *buy* (`OUT → IN`, pay the price), *sell* (`IN → OUT`, collect the price), or do nothing (*rest* / *hold*). Profit is only realized back in OUT, so the answer is `f(0, OUT)`.

Every variant in this note is **this same machine with one edited transition**:

![The stock DP family](assets/dynamic-programming-stocks/stock-map.svg)

> Go 1.21+ has builtin `min`/`max`. Throughout, `holding` is `0` (OUT) or `1` (IN) so it can index a 2-wide array.

> **Buy/Sell I (single transaction, [LeetCode 121](https://leetcode.com/problems/best-time-to-buy-and-sell-stock/))** is the degenerate case and is *not* really DP: scan once, track the minimum price so far, and keep the best `price - minSoFar`. It's `O(n)`/`O(1)` greedy. The DP machine starts when *multiple* transactions are allowed.

---

## Problem 1: Buy and Sell II — infinite transactions

> **Problem.** You may buy and sell as many times as you like (but hold at most one share at a time). Maximize profit. ([LeetCode 122](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-ii/).)
> **Example.** `prices = [7, 1, 5, 3, 6, 4]` → `7` — buy `1` sell `5` (`+4`), buy `3` sell `6` (`+3`).

1. **State.** `f(i, holding)` = max profit achievable from day `i` onward, given whether you currently hold a share.
2. **Choices.** From **IN** you may *sell* (`+price`, go OUT) or *hold*. From **OUT** you may *buy* (`-price`, go IN) or *rest*.
3. **Combine.** Optimization → **max**.

```text
f(i, OUT) = max( -prices[i] + f(i+1, IN),   f(i+1, OUT) )   // buy or rest
f(i, IN)  = max(  prices[i] + f(i+1, OUT),  f(i+1, IN)  )   // sell or hold
base: f(n, ·) = 0
```

Notice the recurrence reads **`f(i+1, ·)`** — it looks *forward* in time. That one fact decides the whole table fill order, as we'll see in Step 3.

### Step 1 — Recursion

```go
func maxProfit(prices []int) int {
    n := len(prices)
    var f func(i, holding int) int
    f = func(i, holding int) int {
        if i == n {
            return 0
        }
        if holding == 1 {
            return max(prices[i]+f(i+1, 0), f(i+1, 1)) // sell or hold
        }
        return max(-prices[i]+f(i+1, 1), f(i+1, 0)) // buy or rest
    }
    return f(0, 0)
}
```

### Step 2 — Memoization

Cache on `(i, holding)` — an `n × 2` table.

```go
func maxProfit(prices []int) int {
    n := len(prices)
    dp := make([][2]int, n)
    seen := make([][2]bool, n)
    var f func(i, holding int) int
    f = func(i, holding int) int {
        if i == n {
            return 0
        }
        if seen[i][holding] {
            return dp[i][holding]
        }
        seen[i][holding] = true
        if holding == 1 {
            dp[i][holding] = max(prices[i]+f(i+1, 0), f(i+1, 1))
        } else {
            dp[i][holding] = max(-prices[i]+f(i+1, 1), f(i+1, 0))
        }
        return dp[i][holding]
    }
    return f(0, 0)
}
```

### Step 3 — Tabulation (translate the memo — but fill *backward*)

This is the interesting twist on the translation theme. In the prefix DPs, `f(i)` depended on *smaller* indices, so the table filled `0 → n`. Here `f(i)` depends on **`f(i+1)`** — a *larger* index — so the base case is the **last** day and the table must fill **`n → 0`**.

![The recurrence looks forward, so the table fills n → 0](assets/dynamic-programming-stocks/stock-translation.svg)

The translation rule is unchanged ("fill in the order that makes every dependency ready"); only the direction flips because the recurrence points forward.

```go
func maxProfit(prices []int) int {
    n := len(prices)
    dp := make([][2]int, n+1) // dp[n] = {0, 0} is the base row
    for i := n - 1; i >= 0; i-- { // fill BACKWARD: f(i) needs f(i+1)
        dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0]) // OUT: buy or rest
        dp[i][1] = max(prices[i]+dp[i+1][0], dp[i+1][1])  // IN:  sell or hold
    }
    return dp[0][0]
}
```

### Step 4 — Space optimization

Each row reads only row `i+1`, so two `(OUT, IN)` pairs replace the table.

```go
func maxProfit(prices []int) int {
    notHold, hold := 0, 0 // dp[i+1][OUT], dp[i+1][IN]; both 0 at day n
    for i := len(prices) - 1; i >= 0; i-- {
        notHold, hold =
            max(-prices[i]+hold, notHold), // new OUT: buy or rest
            max(prices[i]+notHold, hold)   // new IN:  sell or hold
    }
    return notHold
}
```

`O(n)` time, `O(1)` space. The whole family below is this loop with a tweak.

---

## Problem 2: At most k transactions (Buy and Sell III & IV)

> **Problem.** Complete **at most `k`** transactions. ([LeetCode 123](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-iii/) is `k = 2`; [LeetCode 188](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-iv/) is general `k`.)
> **Example.** `prices = [3, 2, 6, 5, 0, 3]`, `k = 2` → `7` — buy `2` sell `6` (`+4`), buy `0` sell `3` (`+3`).

**The change:** the state gains a third dimension — `cap`, the number of transactions still allowed. Spend one when a round trip *completes*; we charge it on the **sell**.

```text
f(i, OUT, c) = max( -prices[i] + f(i+1, IN, c),   f(i+1, OUT, c) )   // buy or rest
f(i, IN,  c) = max(  prices[i] + f(i+1, OUT, c-1), f(i+1, IN, c)  )   // sell (uses a transaction) or hold
base: f(n, ·, ·) = 0  and  f(·, ·, 0) = 0   (no transactions left)
```

```go
func maxProfitK(k int, prices []int) int {
    n := len(prices)
    // dp[i][holding][cap]
    dp := make([][2][]int, n+1)
    for i := range dp {
        dp[i][0] = make([]int, k+1)
        dp[i][1] = make([]int, k+1)
    }
    for i := n - 1; i >= 0; i-- {
        for c := 1; c <= k; c++ {
            dp[i][0][c] = max(-prices[i]+dp[i+1][1][c], dp[i+1][0][c])   // buy or rest
            dp[i][1][c] = max(prices[i]+dp[i+1][0][c-1], dp[i+1][1][c])  // sell or hold
        }
    }
    return dp[0][0][k]
}
```

`O(n·k)` time. (`cap = 0` columns stay `0` and never get written, which is exactly the "no transactions left" base.) Space optimizes to `O(k)` by keeping only the `i+1` layer.

---

## Problem 3: With Cooldown

> **Problem.** After you **sell**, you cannot **buy** the next day. ([LeetCode 309](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-with-cooldown/).)
> **Example.** `prices = [1, 2, 3, 0, 2]` → `3` — buy `1` sell `2`, cooldown, buy `0` sell `2`.

**The change:** one transition. A sell can no longer hand control to day `i+1` (you'd be allowed to buy there) — it must skip to **`i+2`**.

```text
f(i, OUT) = max( -prices[i] + f(i+1, IN),  f(i+1, OUT) )   // buy or rest (unchanged)
f(i, IN)  = max(  prices[i] + f(i+2, OUT), f(i+1, IN)  )   // sell THEN cooldown, or hold
```

```go
func maxProfitCooldown(prices []int) int {
    n := len(prices)
    dp := make([][2]int, n+2) // need dp[i+2], so pad by 2
    for i := n - 1; i >= 0; i-- {
        dp[i][0] = max(-prices[i]+dp[i+1][1], dp[i+1][0]) // buy or rest
        dp[i][1] = max(prices[i]+dp[i+2][0], dp[i+1][1])  // sell + cooldown, or hold
    }
    return dp[0][0]
}
```

The only edit versus Problem 1 is `dp[i+1][0]` becoming `dp[i+2][0]` in the sell branch — and padding the array so `i+2` is in bounds.

---

## Problem 4: With Transaction Fee

> **Problem.** Each completed transaction costs a flat `fee`. ([LeetCode 714](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-with-transaction-fee/).)
> **Example.** `prices = [1, 3, 2, 8, 4, 9]`, `fee = 2` → `8` — buy `1` sell `8` (`+5` after fee), buy `4` sell `9` (`+3` after fee).

**The change:** the *reward*, not the structure. Charge the fee on the sell (charging once per round trip).

```text
f(i, IN) = max( prices[i] - fee + f(i+1, OUT),  f(i+1, IN) )   // sell pays the fee
```

```go
func maxProfitFee(prices []int, fee int) int {
    notHold, hold := 0, 0
    for i := len(prices) - 1; i >= 0; i-- {
        notHold, hold =
            max(-prices[i]+hold, notHold),
            max(prices[i]-fee+notHold, hold) // sell now pays fee
    }
    return notHold
}
```

The three variants side by side — each is a one-line edit to the same machine:

![Three stock variants, each a one-line edit](assets/dynamic-programming-stocks/stock-variants.svg)

---

## Recall card — stocks

```text
STATE       f(day i, holding)   holding in {OUT, IN}
            answer = f(0, OUT)   (profit realized only in OUT)

TRANSITIONS OUT: buy (-price -> IN)  | rest (stay OUT)
            IN : sell (+price -> OUT) | hold (stay IN)

TRANSLATE   recurrence reads f(i+1) -> looks FORWARD
            base = last day (f(n,·)=0) -> fill table n -> 0 (backward)
            space-opt: keep the i+1 pair -> O(1)

VARIANTS    at most k  -> add cap dimension; sell does cap-1   O(n·k)
            cooldown   -> sell -> f(i+2, OUT)
            fee        -> sell reward = price - fee
            single tx  -> not DP: track minSoFar, best price-min
```

---

## What's next

- **LIS family** — Longest Increasing Subsequence (`O(n²)` DP and the `O(n log n)` patience-sorting sharpening), count of LIS, longest divisible subset, longest string chain.
- **Partition DP / MCM** — choosing a split point `k` over an interval: Matrix Chain Multiplication, Burst Balloons, Min Cost to Cut a Stick.
- **[DP on squares](dynamic-programming-squares.md)** — Maximal Square, Count Square Submatrices.
