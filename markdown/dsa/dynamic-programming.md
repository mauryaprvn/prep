# Dynamic Programming — The Take U Forward Way

Dynamic programming is just **recursion that refuses to solve the same subproblem twice**. If you can write the brute-force recursion, you already have most of the answer. The rest is a mechanical pipeline that this note drills until it is muscle memory:

```text
brute force (recursion)  ->  memoization (top-down)  ->  tabulation (bottom-up)  ->  space optimization
```

You never *invent* a DP. You **derive** it: write the honest recursion, notice it recomputes the same states, cache them, then turn the cache into a loop, then throw away the parts of the loop you no longer read. Every problem in this note walks the exact same four steps, so the method becomes automatic and the only per-problem thinking is *"what is the state, and what are the choices?"*

![The four-step DP recipe](assets/dynamic-programming/dp-recipe.svg)

> Code here is Go to match the rest of this repo, but the **method** is language-agnostic. The recurrence, the index inversion, and the space trick read the same in C++ or Java.

---

## Is it even a DP problem? (two signals)

Before reaching for this pipeline, confirm the problem has both properties. If it does not, DP is the wrong tool.

| Signal | Meaning | Quick test |
| --- | --- | --- |
| **Overlapping subproblems** | The same smaller question is asked many times. | Draw two levels of the recursion tree. Does a node repeat? |
| **Optimal substructure** | The answer is built from answers to smaller versions of *the same* problem. | Can you write `answer(n)` purely in terms of `answer(<n)`? |

When both hold, the recursion tree is fat with repeats, and caching those repeats is exactly what DP does.

---

## How to write the recurrence (the only creative step)

Take U Forward's framing reduces "writing a DP" to three questions. Answer them and the recursion writes itself.

1. **Express the problem with an index (the state).** Define `f(i)` = the answer for the subproblem described by `i`. The state is whatever you need to know to keep solving — often just an index, sometimes an index plus a flag or a remaining budget.
2. **Explore every choice at that index.** "Do all possible stuff": take a 1-step or a 2-step, pick or skip the item, buy or sell. Each choice recurses on a smaller state.
3. **Combine the choices.** *Count* problems **sum** the choices; *optimization* problems take **min** or **max**.

Then nail the **base cases** — the smallest states whose answer is known without recursing.

That is the whole creative act. Everything after it is mechanical.

### The translation step: memoize first, then flip the index

**This is the single most important habit in the whole tutorial, and it recurs in every note.** Writing the top-down **memoised** version is the intuitive part — you just cache the recursion you already wrote. The bottom-up **tabulation is then a mechanical *translation* of that memo**, never a new idea you invent. Internalize the move once and it carries every problem:

Recursion *expands* from `n` down to the base cases; tabulation *fills* from the base cases up to `n`. The loop variable runs the opposite way — that index flip **is** the translation.

![Inverting the index: recursion goes top-down, tabulation goes bottom-up](assets/dynamic-programming/index-inversion.svg)

```text
Recursion (top-down)            Tabulation (bottom-up)
  f(i)                     ->     dp[i]
  base f(0), f(1)          ->     seed dp[0], dp[1] first
  calls dive  n -> 0       ->     loop fills  0 -> n        <- the index direction flips
  return f(n)              ->     return dp[n]
```

Keep this picture in your head for the worked problem below — the "calculation" people mean when they say *"the indices get inverted"* is exactly this flip from `n..2` (recursion) to `2..n` (loop).

> **Watch this diagram re-skin itself in every note.** The *state* changes shape: one index here, two in [grids](dynamic-programming-grids.md), `(item, capacity)` in [knapsack](dynamic-programming-subsequences.md), two string pointers in [LCS](dynamic-programming-strings.md), several [string state shapes](dynamic-programming-string-state-shape.md), a *subset* in [bitmask DP](dynamic-programming-bitmask.md), a *tree node* in [tree DP](dynamic-programming-tree.md), and a *half-built number* in [digit DP](dynamic-programming-digit.md). The translation move never changes: copy the base cases, flip the changing index from descending to ascending, copy the recurrence with `dp[...]` in place of `f(...)`. If you can memoize, you can always reach the table.

---

## Problem 1: Climbing Stairs

> **Problem.** You are climbing a staircase with `n` steps. Each move you may climb **1 or 2** steps. How many **distinct ways** can you reach the top? ([LeetCode 70](https://leetcode.com/problems/climbing-stairs/).)
> **Example.** `n = 3` → `3` — the ways are `1+1+1`, `1+2`, `2+1`.

This is the "hello world" of DP, and it is asked for real at Amazon, Google, and Adobe — usually as a warm-up before a harder grid or string DP. Master the pipeline here once and the rest of the note is variations.

### Find the recurrence

Apply the three questions.

1. **State.** Let `f(i)` = the number of distinct ways to reach stair `i`, starting from the ground (stair `0`).
2. **Choices.** How did we *arrive* at stair `i`? The last move was either a **1-step from `i-1`** or a **2-step from `i-2`**. There is no other way to land on `i`.
3. **Combine.** It is a *counting* problem, so we **sum**: every way to reach `i-1` extends to a way to reach `i`, and likewise for `i-2`.

```text
f(i) = f(i-1) + f(i-2)
```

**Base cases.**

- `f(0) = 1` — there is exactly one way to "be" at the ground: do nothing.
- `f(1) = 1` — exactly one way to reach stair 1: a single 1-step.

If that recurrence looks familiar, it should: **Climbing Stairs is the Fibonacci sequence shifted by one.** That single observation is worth a lot of recall — half a dozen interview problems collapse to "this is Fibonacci with a different base case or a third term."

### Step 1 — Brute force (recursion)

Translate the recurrence literally. No cleverness yet.

```go
// f(i) = ways to reach stair i = f(i-1) + f(i-2)
func climbStairs(n int) int {
    if n <= 1 { // covers f(0)=1 and f(1)=1
        return 1
    }
    return climbStairs(n-1) + climbStairs(n-2)
}
```

This is correct but **exponential**. Draw the call tree for `climbStairs(5)` and the waste is obvious:

![Recursion tree for climb(5) with overlapping subproblems](assets/dynamic-programming/recursion-tree.svg)

`f(3)` is computed twice, `f(2)` three times, `f(1)` five times. Each repeated node drags its whole subtree along with it, so the work doubles roughly every level.

```text
Time   O(2^n)   (≈ Fibonacci-many leaf calls)
Space  O(n)     (recursion stack depth)
```

The fix writes itself: **those repeats are identical, so compute each one once.**

### Step 2 — Memoization (top-down)

Add a `dp` array as a cache. Before computing `f(i)`, check whether we already did. The first visit fills the cell; every later visit returns instantly, which **prunes the entire repeated subtree** from the picture above.

```go
func climbStairs(n int) int {
    dp := make([]int, n+1)
    for i := range dp {
        dp[i] = -1 // -1 means "not computed yet"
    }

    var f func(i int) int
    f = func(i int) int {
        if i <= 1 {
            return 1
        }
        if dp[i] != -1 { // already solved this state — reuse it
            return dp[i]
        }
        dp[i] = f(i-1) + f(i-2)
        return dp[i]
    }

    return f(n)
}
```

Each state `i` is now solved **once**. There are `n+1` states, so:

```text
Time   O(n)
Space  O(n) cache  +  O(n) recursion stack
```

We pay for the cache *and* still carry the recursion stack. The next step removes the stack entirely.

### Step 3 — Tabulation (bottom-up) — the index inversion

Memoization works *top-down*: it asks for `f(n)`, which dives down to the base cases. Tabulation flips that — it **starts at the base cases and builds up to `n`** with a plain loop. Run the conversion checklist:

1. **Declare the table.** `dp` of size `n+1`, where `dp[i]` plays the role of `f(i)`.
2. **Seed the base cases.** `dp[0] = 1`, `dp[1] = 1` — the same base cases, written *first* instead of *last*.
3. **Invert the index.** Recursion's parameter ran `n -> 2` (downward); the loop runs `2 -> n` (upward). Same states, opposite direction.
4. **Copy the recurrence**, swapping `f(...)` for `dp[...]`: `dp[i] = dp[i-1] + dp[i-2]`.
5. **Return `dp[n]`** instead of `f(n)`.

```go
func climbStairs(n int) int {
    if n <= 1 {
        return 1
    }
    dp := make([]int, n+1)
    dp[0], dp[1] = 1, 1 // base cases come first now

    for i := 2; i <= n; i++ { // index runs UP: 2 -> n  (recursion ran n -> 2)
        dp[i] = dp[i-1] + dp[i-2]
    }
    return dp[n]
}
```

Watch the array fill left to right — each cell is the sum of the two on its left:

![Filling the tabulation array for climb(5)](assets/dynamic-programming/tabulation-fill.svg)

```text
Time   O(n)
Space  O(n)   (no recursion stack — that is the win over memoization)
```

This is the version most interviewers are happy to stop at. But notice something in the picture: when we compute `dp[i]`, we only ever look at `dp[i-1]` and `dp[i-2]`. Everything to the left of that is dead weight.

### Step 4 — Space optimization

The transition reaches back a **fixed window of two**. So we never need the full array — just the last two values and one temporary.

```go
func climbStairs(n int) int {
    if n <= 1 {
        return 1
    }
    prev2, prev1 := 1, 1 // dp[0], dp[1]

    for i := 2; i <= n; i++ {
        cur := prev1 + prev2  // dp[i] = dp[i-1] + dp[i-2]
        prev2, prev1 = prev1, cur // slide the window one step right
    }
    return prev1 // prev1 holds dp[n]
}
```

The two variables are a window sliding across the array we no longer store:

![Two-cell window sliding across the array](assets/dynamic-programming/space-optimize.svg)

```text
Time   O(n)
Space  O(1)
```

> **The space-optimization rule.** You can drop the array to a few variables exactly when the transition depends on a **fixed, bounded number of previous states**. `dp[i]` needs `dp[i-1]` and `dp[i-2]` → keep 2 variables. If a transition needed `dp[i-1..i-k]`, you would keep `k`. If it needed an arbitrary earlier cell, you could not space-optimize this way.

---

## The four versions side by side

| Step | Technique | Time | Space | What changed |
| --- | --- | --- | --- | --- |
| 1 | Recursion (brute force) | `O(2^n)` | `O(n)` stack | the honest recurrence |
| 2 | Memoization (top-down) | `O(n)` | `O(n)` + stack | cache repeated states |
| 3 | Tabulation (bottom-up) | `O(n)` | `O(n)` | invert the index, drop the stack |
| 4 | Space optimized | `O(n)` | `O(1)` | keep only the last two states |

In an interview, **say all four out loud** even if you only code the last two. Narrating "brute force is exponential because of these overlapping subproblems, memoization makes it linear, tabulation removes the stack, and since I only look back two cells I can do it in O(1) space" demonstrates the exact senior signal interviewers grade for.

---

## Vary one dimension → the neighboring problems

Each of these is Climbing Stairs with **one** thing changed. The pipeline is identical; only the recurrence or the base case moves.

| Change one dimension | Problem it becomes | New recurrence / tweak |
| --- | --- | --- |
| Different base case | **Fibonacci Number** ([LC 509](https://leetcode.com/problems/fibonacci-number/)) | same `f(i)=f(i-1)+f(i-2)`, but `f(0)=0, f(1)=1` |
| Sum → **min cost** | **Min Cost Climbing Stairs** ([LC 746](https://leetcode.com/problems/min-cost-climbing-stairs/)) | `dp[i] = cost[i] + min(dp[i-1], dp[i-2])` (optimization, so `min` not `+`) |
| Allow 1, 2, or 3 steps | **N-th Tribonacci** ([LC 1137](https://leetcode.com/problems/n-th-tribonacci-number/)) | `f(i) = f(i-1)+f(i-2)+f(i-3)` → keep **3** variables |
| Allow up to **k** steps | **Frog Jump with K distances** | sum/min over `f(i-1..i-k)` → next note; window is no longer fixed at 2 |
| Cost between stairs | **Frog Jump** (min energy) | `dp[i] = min(dp[i-1]+|h[i]-h[i-1]|, dp[i-2]+|h[i]-h[i-2]|)` |

Notice the pattern the table is teaching: **counting** problems sum, **optimization** problems take min/max, and the size of the look-back window decides how far you can space-optimize.

---

## Recall card

```text
DP = recursion + memory. Derive, don't invent.

PIPELINE   recursion -> memoization -> tabulation -> space optimize

RECURRENCE 1. state = f(index)
           2. explore every choice
           3. combine: sum (count) | min/max (optimize)
           4. base cases

REC -> TAB seed base cases first
           flip the loop: n..2  becomes  2..n   (index inversion)
           f(i) -> dp[i], return dp[n]

SPACE OPT  drop the array when the transition looks back a
           fixed number of cells (here: last 2 -> 2 variables)

CLIMB STAIRS  f(i) = f(i-1) + f(i-2),  f(0)=f(1)=1   (= Fibonacci)
              O(2^n) -> O(n)/O(n) -> O(n)/O(n) -> O(n)/O(1)
```

---

## Series roadmap

This note is the hub. Each family note below reuses the same four-step pipeline and changes one dimension at a time. They are added incrementally.

| # | Note | Problems | Status |
| --- | --- | --- | --- |
| 0 | **this note** | Climbing Stairs (the method, end to end) | ✅ |
| 1 | [1-D patterns](dynamic-programming-1d.md) | Frog Jump · Frog Jump with K · House Robber · House Robber II | ✅ |
| 2 | [Grids / 2-D DP](dynamic-programming-grids.md) | Unique Paths · Unique Paths II · Minimum Path Sum · Triangle · Falling Path — *two* indices invert at once | ✅ |
| 3 | [DP on subsequences](dynamic-programming-subsequences.md) | Subset Sum · Partition Equal Subset · 0/1 Knapsack · Coin Change · Coin Change 2 | ✅ |
| 4 | [Strings](dynamic-programming-strings.md) | LCS · Longest Palindromic Subsequence · Edit Distance · Distinct Subsequences | ✅ |
| 5 | [String state shapes](dynamic-programming-string-state-shape.md) | substring reset · pattern matching · segmentation · merge-prefix · interval strings | ✅ |
| 6 | [Stocks](dynamic-programming-stocks.md) | Buy/Sell I–IV · Cooldown · Transaction Fee — DP on a state machine | ✅ |
| 7 | [LIS family](dynamic-programming-lis.md) | Longest Increasing Subsequence (O(n²) + O(n log n)) · count of LIS · largest divisible subset · string chain · bitonic | ✅ |
| 8 | [Partition DP / MCM](dynamic-programming-partition.md) | Matrix Chain Multiplication · Min Cost to Cut a Stick · Burst Balloons · Palindrome Partitioning II · Max-Sum Partition | ✅ |
| 9 | [DP on squares](dynamic-programming-squares.md) | Maximal Square · Count Square Submatrices — corner-anchored 2-D recurrence | ✅ |

The notes below are **advanced state shapes** layered on the same pipeline — reach for them once the nine core families are reflexive.

| # | Note | Problems | Status |
| --- | --- | --- | --- |
| 10 | [Bitmask DP](dynamic-programming-bitmask.md) | Assignment · Travelling Salesman · partition into groups — the state is a *subset*, encoded as the bits of an integer | ✅ |
| 11 | [Tree DP](dynamic-programming-tree.md) | House Robber III · Max Path Sum · Diameter · rerooting (Sum of Distances) — the state lives on tree *nodes* | ✅ |
| 12 | [Digit DP](dynamic-programming-digit.md) | Count Special Integers · numbers from a digit set · no consecutive ones · digit-one count — the state is a *half-built number* | ✅ |

Start with [1-D patterns](dynamic-programming-1d.md) next — it builds directly on Climbing Stairs.
