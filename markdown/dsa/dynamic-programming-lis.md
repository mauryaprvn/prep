# Dynamic Programming — Longest Increasing Subsequence

Continues the series ([hub](dynamic-programming.md) · [subsequences](dynamic-programming-subsequences.md) · [stocks](dynamic-programming-stocks.md)). LIS is the **take/skip subsequence** move from House Robber, but the "can I take this element?" test now depends on **what you took last**. Once you see that, a whole cluster of named problems is just *"longest chain under some predecessor rule."*

![The LIS family](assets/dynamic-programming-lis/lis-map.svg)

> Go 1.21+ has builtin `min`/`max`. The variants use `import "sort"`.

---

## Problem 1: Longest Increasing Subsequence — O(n²)

> **Problem.** Given `nums`, return the length of the longest strictly increasing subsequence. ([LeetCode 300](https://leetcode.com/problems/longest-increasing-subsequence/).)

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

Memoizing needs a 2-D table `dp[i][prev+1]` (the `+1` shifts `prev = -1` to index 0). That works but is `O(n²)` space. The cleaner formulation drops `prev` entirely.

### Framing B — "LIS ending at i" (the one to remember)

Redefine the state so the answer is local:

```text
dp[i] = length of the longest increasing subsequence that ENDS exactly at index i
dp[i] = 1 + max( dp[j] for all j < i with nums[j] < nums[i] )   (or just 1)
```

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

The `O(n²)` scan is wasteful. Keep an array `tails`, where `tails[k]` is the **smallest possible tail of an increasing subsequence of length `k+1`**. For each element, binary-search where it belongs:

![Patience sorting tails array](assets/dynamic-programming-lis/lis-patience.svg)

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
            tails = append(tails, x) // x is larger than every tail: extend
        } else {
            tails[lo] = x // x replaces the first tail >= it, keeping tails minimal
        }
    }
    return len(tails)
}
```

`O(n log n)` time. Two things interviewers probe:

- **`tails` is not the LIS itself** — only its *length* is meaningful. The array can hold values that never co-occur in one subsequence (look at the trace: `[2,3,7,18]` is not a real subsequence of the input). To recover the actual sequence you still need parent pointers.
- **Strict vs non-strict.** For *strictly* increasing, binary-search the **first tail ≥ x** (`lower_bound`, above). For *non-decreasing* (equal allowed), search the **first tail > x** (`upper_bound`) so equal values extend instead of replace.

---

## Problem 3: Number of Longest Increasing Subsequences

> **Problem.** Count how many distinct subsequences have the maximum increasing length. ([LeetCode 673](https://leetcode.com/problems/number-of-longest-increasing-subsequence/).)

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
