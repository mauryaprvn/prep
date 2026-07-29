# Dynamic Programming — Longest Increasing Subsequence

Continues the series ([hub](dynamic-programming.md) · [subsequences](dynamic-programming-subsequences.md) · [stocks](dynamic-programming-stocks.md)). LIS is the **take/skip subsequence** move from House Robber, but the "can I take this element?" test now depends on **what you took last**. Once you see that, a whole cluster of named problems is just *"longest chain under some predecessor rule."*

![The LIS family](assets/dynamic-programming-lis/lis-map.svg)

> Go 1.21+ has builtin `min`/`max`. The variants use `import "sort"`.

---

## Problem 1: Longest Increasing Subsequence — O(n²)

> **Problem.** Given `nums`, return the length of the longest strictly increasing subsequence. ([LeetCode 300](https://leetcode.com/problems/longest-increasing-subsequence/).)
> **Example.** `nums = [10, 9, 2, 5, 3, 7, 101, 18]` → `4` — one such LIS is `[2, 3, 7, 101]`.

There are two ways to frame the state. The first connects to subsequence DP; the second is the one to memorize.

### Framing A — take/skip with a `prev` (the honest recursion)

1. **State.** `f(i, prev)` = best LIS length from index `i` onward, given the index `prev` of the last element already picked (`-1` = nothing picked yet).
2. **Choices.** *Skip* `i`, or *take* `i` if it's larger than `nums[prev]`.
3. **Combine.** **max**.

```go
func lengthOfLIS(nums []int) int {
    n := len(nums)
    var f func(i, prev int) int
    f = func(i, prev int) int {
        if i == n {
            return 0
        }
        skip := f(i+1, prev)
        take := 0
        if prev == -1 || nums[i] > nums[prev] {
            take = 1 + f(i+1, i) // take i, it becomes the new prev
        }
        return max(skip, take)
    }
    return f(0, -1)
}
```

The state has two moving parts, `i` and `prev`, so cache on both. `prev` runs from `-1` (nothing picked) up to `n-1`, and an array can't hold index `-1`, so shift it by `+1` to get columns `0..n` — hence a `[n][n+1]` table. The one rule to hold onto: **add the `+1` only when you index the array; everywhere else `prev` stays its true value.**

```text
prev  = -1, 0, 1, ..., n-1     real index (or -1 = none)  →  pass as-is:  f(i+1, i),  nums[prev]
prev+1 =  0, 1, 2, ..., n      array column only           →  shift here:  memo[i][prev+1]
```

Only the cache lookup/store lines are new — the recursion body is unchanged:

```go
func lengthOfLIS(nums []int) int {
    n := len(nums)
    memo := make([][]int, n)
    for i := range memo {
        memo[i] = make([]int, n+1) // column = prev+1
        for j := range memo[i] {
            memo[i][j] = -1 // uncomputed
        }
    }
    var f func(i, prev int) int
    f = func(i, prev int) int {
        if i == n {
            return 0
        }
        if memo[i][prev+1] != -1 {
            return memo[i][prev+1]
        }
        skip := f(i+1, prev)
        take := 0
        if prev == -1 || nums[i] > nums[prev] {
            take = 1 + f(i+1, i)
        }
        memo[i][prev+1] = max(skip, take)
        return memo[i][prev+1]
    }
    return f(0, -1)
}
```

`O(n²)` states × O(1) each → `O(n²)` time and space. The same table, filled bottom-up instead of on demand, is the tabulation.

### Framing A, tabulated — the recursion copied into a table

Fill the table row by row, and one picture carries the whole idea. When you fill row `i`, both candidates come from the row below:

![Skip moves with the column; take is a fixed cell at column i+1](assets/dynamic-programming-lis/lis-tabulation.svg)

**Skip** is the cell straight below — it moves with you as you sweep the row. **Take** is a single fixed cell, column `i+1`, the *same* target for every column in the row (picking `i` makes `i` the new prev, so the column is always `i+1`, never "one past the skip"). Each cell keeps the larger of the two.

The base `f(n, ·) = 0` is the whole bottom row, so fill `i` from `n-1` up to `0`. Both cells a row reads live in row `i+1`, already complete, so within a row `prev` can sweep either way — here it counts down over its valid range `-1 .. i-1`. The answer is `dp[0][0]`.

```go
func lengthOfLIS(nums []int) int {
    n := len(nums)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, n+1) // column = prev+1: prev in -1..n-1 -> 0..n
    }
    // base row dp[n][*] = 0 is already zero

    for i := n - 1; i >= 0; i-- {              // base is at i==n, so fill upward
        for prev := i - 1; prev >= -1; prev-- { // prev in -1..i-1; order in a row is free
            skip := dp[i+1][prev+1]             // straight below, same column
            take := 0
            if prev == -1 || nums[i] > nums[prev] {
                take = 1 + dp[i+1][i+1]         // the fixed cell at column i+1
            }
            dp[i][prev+1] = max(skip, take)
        }
    }
    return dp[0][0]
}
```

`O(n²)` time, `O(n²)` space. Each row reads only the row below, so two rolling rows cut it to `O(n)` — but the next framing does better by dropping `prev` from the state entirely.

### Framing B — "LIS ending at i" (the one to remember)

Framing A carried `prev` only to answer "is `nums[i]` big enough to take?" — you needed the last value picked. That parameter *is* the second dimension. Drop it by **changing what a cell means — anchor the subproblem to a fixed endpoint:**

```text
Framing A:  f(i, prev) = best from i onward, given the last pick was `prev`
Framing B:  dp[i]      = longest increasing subsequence that ENDS exactly at i
```

Once the chain must end at `i`, `nums[i]` *is* the last element — there is no free `prev` left to carry, because "prev" is now `i` itself. The element before `i` is some earlier `j` whose answer is already computed, so you *look it up* instead of *remembering* it:

```text
dp[i] = 1 + max( dp[j] for all j < i with nums[j] < nums[i] )   (or just 1)
```

That inner scan over `j` is the old `prev` dimension reborn as a lookup among finished answers — which is why the table drops from 2-D to 1-D. The bill for removing the dimension: `dp[i]` only knows chains ending at `i`, and the LIS can end anywhere, so the answer is a `max` over every endpoint (the `best = max(best, dp[i])` line below), not a single root cell.

> **Reusable reflex.** Whenever a state carries "the last thing I chose," redefine the subproblem to **end exactly at the current index** — the carried parameter collapses into the index, and you trade it for a max over endpoints. The same shape recurs everywhere:
>
> ```text
> Kadane / max subarray       dp[i]    = best subarray ENDING at i       answer = max dp[i]
> max sum increasing subseq   dp[i]    = best sum ENDING at i            answer = max dp[i]
> longest common substring    dp[i][j] = match ENDING at i, j            answer = max cell
> LIS                         dp[i]    = LIS ENDING at i                 answer = max dp[i]
> ```
>
> Longest Bitonic below applies it *twice* — `inc[i]` and `dec[i]`, each an LIS ending at `i` from one side.

![O(n²) LIS: longest chain ending at i](assets/dynamic-programming-lis/lis-dp-fill.svg)

```go
func lengthOfLIS(nums []int) int {
    n := len(nums)
    if n == 0 {
        return 0
    }
    dp := make([]int, n)
    best := 0
    for i := 0; i < n; i++ {
        dp[i] = 1 // the subsequence containing only nums[i]
        for j := 0; j < i; j++ {
            if nums[j] < nums[i] {
                dp[i] = max(dp[i], dp[j]+1)
            }
        }
        best = max(best, dp[i]) // the LIS can end anywhere
    }
    return best
}
```

> **The subtle point:** the answer is `max(dp[i])`, **not** `dp[n-1]` — the LIS may end at any index, exactly like the substring-reset DP in the strings note. Returning the last cell is a classic bug here.

The recursion→tabulation translation is the usual checklist, with that gotcha baked into the last line — `f(i)` depends only on earlier indices, so one left-to-right pass fills the table, but the answer is the **max over the whole array**:

![LIS index inversion: fill left to right, but the answer is the max cell, not the last](assets/dynamic-programming-lis/lis-index-inversion.svg)

`O(n²)` time, `O(n)` space. To **reconstruct** the actual subsequence, store a `parent[i]` pointer (shown in the variants below — the same trick prints any LIS).

---

## Problem 2: LIS in O(n log n) — patience sorting

The `O(n²)` scan re-derives everything from scratch. The speed-up is noticing how little you actually need to keep. For each reachable length, remember only the **smallest value a chain of that length can end on**:

```text
tails[k] = smallest tail of an increasing subsequence of length k+1
```

Why only the smallest? A smaller tail does everything a bigger one can and more — anything that extends a chain ending in `5` also extends one ending in `2`, never the other way. So one number per length is enough. And `tails` comes out **sorted** (a longer chain's smallest tail must exceed a shorter one's), which is exactly what lets you **binary-search** it — that's the `log n`.

Each new `x` does one of two things (find the first tail `≥ x`):

- **`x` is bigger than every tail** → **append**. A longer chain just became possible; the length grows by one.
- **a tail at index `p` is `≥ x`** → **overwrite** `tails[p] = x`.

Read the overwrite as *opening a door, not closing one*. It only touches slot `p`, giving length-`(p+1)` chains a lower, more-extendable ending; every longer tail to its right is left alone. Nothing is ever removed, so the array only holds or grows — and that is why `len(tails)` at any moment is the **longest increasing subsequence seen so far**.

Trace `nums = [10, 9, 2, 5, 1, 7, 101, 18]` (green = append, orange = overwrite):

![Patience sorting tails array on [10, 9, 2, 5, 1, 7, 101, 18]](assets/dynamic-programming-lis/lis-patience.svg)

Watch `x = 1`: with `tails = [2, 5]`, the `1` overwrites the `2` at the **bottom** while the `5` on top is untouched. That's the tell that this is **not a monotonic stack** — a stack only ever changes its top, but here the edited slot is chosen by value and can sit anywhere inside. An interior, by-value edit needs random access, so `tails` is a binary-searched array, never a stack.

```go
func lengthOfLIS(nums []int) int {
    tails := []int{}
    for _, x := range nums {
        // lower_bound: first index whose tail is >= x
        lo, hi := 0, len(tails)
        for lo < hi {
            mid := (lo + hi) / 2
            if tails[mid] < x {
                lo = mid + 1
            } else {
                hi = mid
            }
        }
        if lo == len(tails) {
            tails = append(tails, x) // bigger than all: extend
        } else {
            tails[lo] = x // overwrite the first tail >= x
        }
    }
    return len(tails)
}
```

`O(n log n)` time. Two gotchas interviewers poke at:

- **`tails` isn't the subsequence — only its length is.** It holds best-tails that may never co-occur: above it ends `[1, 5, 7, 18]`, but the `1` came *after* the `5`, so that's not a real subsequence. Length `4` is correct; the contents are just bookkeeping. For the actual sequence, keep parent pointers.
- **Strict vs non-strict is one bound.** Strictly increasing → first tail **`≥ x`** (`lower_bound`); non-decreasing → first tail **`> x`** (`upper_bound`), so equal values extend instead of overwrite.

**Recall card.** Rebuild it from one line, not memory:

> *Keep the smallest tail per length; smaller wins because it's easier to extend. The array stays sorted, so binary-search each `x` — append if it's a new max, else overwrite the first tail `≥ it`. The answer is the length, not the array.*

And the image behind the name: deal each card onto the **leftmost pile whose top is `≥ it`**, or start a new pile if none fits. **Pile count = answer.**

---

## Problem 3: Number of Longest Increasing Subsequences

> **Problem.** Count how many distinct subsequences have the maximum increasing length. ([LeetCode 673](https://leetcode.com/problems/number-of-longest-increasing-subsequence/).)
> **Example.** `nums = [1, 3, 5, 4, 7]` → `2` — the LIS length is `4`, reached by both `[1,3,4,7]` and `[1,3,5,7]`.

**The change:** carry a **count** alongside the length. When a longer chain is found, *restart* the count; when an equally-long chain is found, *accumulate* it.

```go
func findNumberOfLIS(nums []int) int {
    n := len(nums)
    if n == 0 {
        return 0
    }
    length := make([]int, n) // LIS length ending at i
    count := make([]int, n)  // how many such LIS end at i
    best := 0
    for i := 0; i < n; i++ {
        length[i], count[i] = 1, 1
        for j := 0; j < i; j++ {
            if nums[j] < nums[i] {
                if length[j]+1 > length[i] {
                    length[i] = length[j] + 1
                    count[i] = count[j] // strictly longer: inherit j's count
                } else if length[j]+1 == length[i] {
                    count[i] += count[j] // tie: add j's count
                }
            }
        }
        best = max(best, length[i])
    }
    total := 0
    for i := 0; i < n; i++ {
        if length[i] == best {
            total += count[i]
        }
    }
    return total
}
```

The "restart vs accumulate" branch is the whole trick, and it's the same shape used to *count* optimal solutions in any path DP.

---

## Problem 4: Sort + LIS variants

Several famous problems are LIS after a **sort**, with the `nums[j] < nums[i]` test swapped for a different **predecessor rule**:

![LIS variants are sort plus a predecessor rule](assets/dynamic-programming-lis/lis-variants.svg)

**Largest Divisible Subset** ([LeetCode 368](https://leetcode.com/problems/largest-divisible-subset/)) — sort, then chain by divisibility. This version also shows the **parent-pointer reconstruction** that prints any LIS-style answer:

> **Problem.** Return the largest subset in which *every* pair `(a, b)` satisfies `a % b == 0` or `b % a == 0`.
> **Example.** `nums = [1, 2, 4, 8]` → `[1, 2, 4, 8]`; `nums = [1, 2, 3]` → `[1, 2]` (or `[1, 3]`).

```go
func largestDivisibleSubset(nums []int) []int {
    sort.Ints(nums)
    n := len(nums)
    if n == 0 {
        return nil
    }
    dp := make([]int, n)     // longest divisible chain ending at i
    parent := make([]int, n) // previous index in that chain
    best := 0
    for i := 0; i < n; i++ {
        dp[i], parent[i] = 1, -1
        for j := 0; j < i; j++ {
            if nums[i]%nums[j] == 0 && dp[j]+1 > dp[i] {
                dp[i] = dp[j] + 1
                parent[i] = j
            }
        }
        if dp[i] > dp[best] {
            best = i
        }
    }
    var res []int
    for i := best; i != -1; i = parent[i] { // walk the parents back
        res = append(res, nums[i])
    }
    return res // (reversed, but any order is accepted)
}
```

**Longest String Chain** ([LeetCode 1048](https://leetcode.com/problems/longest-string-chain/)) — sort by length; `w` extends a predecessor if deleting one character of `w` yields a known word:

> **Problem.** `wordA` precedes `wordB` if inserting exactly one letter into `wordA` (no reordering) gives `wordB`. Return the length of the longest chain of such words.
> **Example.** `words = ["a", "b", "ba", "bca", "bda", "bdca"]` → `4` — the chain `a → ba → bda → bdca`.

```go
func longestStrChain(words []string) int {
    sort.Slice(words, func(a, b int) bool { return len(words[a]) < len(words[b]) })
    dp := map[string]int{} // longest chain ending at this word
    best := 0
    for _, w := range words {
        dp[w] = 1
        for i := 0; i < len(w); i++ {
            pred := w[:i] + w[i+1:] // delete the i-th character
            if v, ok := dp[pred]; ok {
                dp[w] = max(dp[w], v+1)
            }
        }
        best = max(best, dp[w])
    }
    return best
}
```

**Longest Bitonic Subsequence** — increasing then decreasing. Run LIS **from the left** (`inc[i]`) and LIS **from the right** (`dec[i]`); the best peak is `inc[i] + dec[i] - 1`:

> **Problem.** Return the length of the longest subsequence that first strictly increases, then strictly decreases.
> **Example.** `nums = [1, 11, 2, 10, 4, 5, 2, 1]` → `6` — the bitonic run `1, 2, 10, 4, 2, 1` (peak `10`).

```go
func longestBitonic(nums []int) int {
    n := len(nums)
    inc := make([]int, n) // LIS ending at i, scanning left to right
    dec := make([]int, n) // LIS ending at i, scanning right to left
    for i := 0; i < n; i++ {
        inc[i] = 1
        for j := 0; j < i; j++ {
            if nums[j] < nums[i] {
                inc[i] = max(inc[i], inc[j]+1)
            }
        }
    }
    for i := n - 1; i >= 0; i-- {
        dec[i] = 1
        for j := n - 1; j > i; j-- {
            if nums[j] < nums[i] {
                dec[i] = max(dec[i], dec[j]+1)
            }
        }
    }
    best := 0
    for i := 0; i < n; i++ {
        best = max(best, inc[i]+dec[i]-1) // i is the peak, counted once
    }
    return best
}
```

---

## Recall card — LIS

```text
CORE       dp[i] = LIS length ENDING at i = 1 + max(dp[j] : j<i, a[j]<a[i])
           ANSWER = max over all dp[i]   (not dp[n-1] — the LIS ends anywhere)

SPEED      O(n log n): tails[k] = smallest tail of a length-(k+1) run
           binary-search each x: replace first tail >= x, else append
           len(tails) = answer ; tails is NOT the actual subsequence
           strict -> lower_bound (>=) ; non-decreasing -> upper_bound (>)

COUNT      carry (length, count); longer -> inherit count; tie -> add count

VARIANTS   sort, then swap the predecessor test:
           divisible subset -> a[i] % a[j] == 0   (+ parent pointers to print)
           string chain     -> delete 1 char of w == prev word
           bitonic          -> inc[i] (left) + dec[i] (right) - 1

PRINT      keep parent[i]; walk it back from the best index
```

---

## What's next

- **Partition DP / MCM** — pick a split point `k` over an interval: Matrix Chain Multiplication, Burst Balloons, Min Cost to Cut a Stick, Palindrome Partitioning II.
- **[DP on squares](dynamic-programming-squares.md)** — Maximal Square, Count Square Submatrices.
