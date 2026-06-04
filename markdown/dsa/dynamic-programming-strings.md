# Dynamic Programming — Strings

Continues the series ([hub](dynamic-programming.md) · [1-D](dynamic-programming-1d.md) · [grids](dynamic-programming-grids.md) · [subsequences](dynamic-programming-subsequences.md)). The take/skip move now runs over **two sequences at once**: the state is a pair of pointers `(i, j)`, one into each string, and the choice is decided by comparing the two current characters.

![Match takes the diagonal; mismatch takes the best skip](assets/dynamic-programming-strings/lcs-match-mismatch.svg)

- **Match** (`A[i] == B[j]`): consume both characters — move diagonally to `(i-1, j-1)`.
- **Mismatch**: drop one character from either string — `(i-1, j)` or `(i, j-1)` — and combine.

Every problem in this note is this same comparison with a different combine rule:

![The string DP family grows out of LCS](assets/dynamic-programming-strings/string-map.svg)

> Go 1.21+ has builtin `min`/`max` (variadic for ordered types).

---

## Problem 1: Longest Common Subsequence (LCS)

> **Problem.** Given strings `A` and `B`, return the length of their longest common subsequence — characters appearing left-to-right in both, not necessarily contiguous. (LeetCode 1143; the root of every string DP.)

1. **State.** `f(i, j)` = LCS length of the prefixes `A[0..i-1]` and `B[0..j-1]`.
2. **Choices.** If the last characters match, both are part of the LCS → `1 + f(i-1, j-1)`. Otherwise drop one → `max(f(i-1, j), f(i, j-1))`.
3. **Combine.** Optimization → **max**.

```text
f(i, j) = 1 + f(i-1, j-1)              if A[i-1] == B[j-1]
        = max( f(i-1, j), f(i, j-1) )  otherwise
base: f(i, 0) = f(0, j) = 0            (empty prefix → LCS 0)
```

### Step 1 — Recursion

Index from the **back** of each string; an exhausted string returns 0.

```go
func lcs(a, b string) int {
    var f func(i, j int) int
    f = func(i, j int) int {
        if i < 0 || j < 0 {
            return 0
        }
        if a[i] == b[j] {
            return 1 + f(i-1, j-1)
        }
        return max(f(i-1, j), f(i, j-1))
    }
    return f(len(a)-1, len(b)-1)
}
```

### Step 2 — Memoization (and the index shift)

The recursion's indices go **negative** at the base case, which a `dp` array cannot hold. The fix is the **1-based shift**: let `f(i, j)` mean "first `i` characters of `A`, first `j` of `B`", so the base case is `i == 0 || j == 0` and the character at step `i` is `A[i-1]`.

![Shift to 1-based: pad row 0 and column 0 with zeros](assets/dynamic-programming-strings/lcs-index-shift.svg)

```go
func lcs(a, b string) int {
    n, m := len(a), len(b)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, m+1)
        for j := range dp[i] {
            dp[i][j] = -1
        }
    }
    var f func(i, j int) int
    f = func(i, j int) int {
        if i == 0 || j == 0 {
            return 0
        }
        if dp[i][j] != -1 {
            return dp[i][j]
        }
        if a[i-1] == b[j-1] { // note the -1: char for step i is index i-1
            dp[i][j] = 1 + f(i-1, j-1)
        } else {
            dp[i][j] = max(f(i-1, j), f(i, j-1))
        }
        return dp[i][j]
    }
    return f(n, m)
}
```

### Step 3 — Tabulation (translate the memo)

You never re-derive the bottom-up version — it is a **mechanical translation** of the memoised recursion. Same comparison, same base case; only the indices **climb** instead of diving.

![Translate the memoised string recursion into the table](assets/dynamic-programming-strings/strings-index-inversion.svg)

The shift makes it fall out cleanly: `dp` is `(n+1) × (m+1)`, row 0 and column 0 are already zero (Go's zero value), and both loops run upward.

```go
func lcs(a, b string) int {
    n, m := len(a), len(b)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, m+1) // dp[0][*] and dp[*][0] start at 0 — the base case
    }
    for i := 1; i <= n; i++ {
        for j := 1; j <= m; j++ {
            if a[i-1] == b[j-1] {
                dp[i][j] = 1 + dp[i-1][j-1]
            } else {
                dp[i][j] = max(dp[i-1][j], dp[i][j-1])
            }
        }
    }
    return dp[n][m]
}
```

Filled out, the matches sit on diagonals and the value climbs to the bottom-right corner:

![LCS table filled for abc and acb](assets/dynamic-programming-strings/lcs-grid-fill.svg)

### Step 4 — Space optimization

A row needs only the **previous row**, so keep two rows — `O(m)` space.

```go
func lcs(a, b string) int {
    n, m := len(a), len(b)
    prev := make([]int, m+1)
    for i := 1; i <= n; i++ {
        cur := make([]int, m+1)
        for j := 1; j <= m; j++ {
            if a[i-1] == b[j-1] {
                cur[j] = 1 + prev[j-1]
            } else {
                cur[j] = max(prev[j], cur[j-1])
            }
        }
        prev = cur
    }
    return prev[m]
}
```

> To **reconstruct** the actual subsequence (LeetCode "print the LCS"), keep the full table and walk back from `dp[n][m]`: on a match step diagonally and emit the character, otherwise move toward the larger of up/left. Reconstruction needs the 2-D table, so the space-optimized version cannot print the answer.

---

## Problem 2: Longest Palindromic Subsequence (and LCS one-liners)

> **Problem.** Return the length of the longest palindromic *subsequence* of `s`. (LeetCode 516.)

**Pure reduction.** A palindrome reads the same forwards and backwards, so the longest palindromic subsequence of `s` is exactly the **LCS of `s` and its reverse**.

```go
func longestPalindromeSubseq(s string) int {
    return lcs(s, reverse(s))
}

func reverse(s string) string {
    r := []byte(s)
    for i, j := 0, len(r)-1; i < j; i, j = i+1, j-1 {
        r[i], r[j] = r[j], r[i]
    }
    return string(r)
}
```

Once you see LCS, a cluster of "minimum edits" problems become one-liners:

| Problem | Formula | Why |
| --- | --- | --- |
| Min **insertions** to make `s` a palindrome | `len(s) - LPS(s)` | keep the longest palindrome, insert mirrors for the rest |
| Min **deletions** to make `s` a palindrome | `len(s) - LPS(s)` | same: delete everything outside the longest palindrome |
| Min insertions **+** deletions to turn `A` into `B` | `n + m - 2·LCS(A,B)` | delete what's not common, insert what's missing |
| **Shortest Common Supersequence** length | `n + m - LCS(A,B)` | shared part counted once |

The reusable lesson: **a surprising number of string problems are LCS wearing a hat.** Check for that reduction before writing a new recurrence.

---

## Problem 3: Edit Distance

> **Problem.** Minimum number of insert / delete / replace operations to convert `A` into `B`. (LeetCode 72; the hard one of the family.)

**The change:** `f(i, j)` is the minimum operations to convert `A[1..i]` into `B[1..j]`. If the last characters match, there is nothing to fix at that position — recurse on `f(i-1, j-1)` for free. If they differ, repair that last position with one of three operations (each `+1`), then recurse on what remains.

The part that trips everyone up is **which index each operation consumes**. The rule that removes the confusion: *every operation is named for what it does to `A`* (the string being edited), and that decides which pointer moves.

![Why each edit operation maps to that subproblem](assets/dynamic-programming-strings/edit-distance-why.svg)

- **Insert** `B[j]` onto the end of `A`. The inserted character matches `B[j]`, so B's last position is produced — but `A` still has all `i` of its own characters left to convert. So `j` shrinks, `i` stays → **`f(i, j-1)`**.
- **Delete** `A[i]`. A's last character is gone; B is untouched. So `i` shrinks, `j` stays → **`f(i-1, j)`**.
- **Replace** `A[i]` with `B[j]`. Both last characters now agree, so both are consumed → **`f(i-1, j-1)`**.

```text
f(i, j) = f(i-1, j-1)                                  if A[i-1] == B[j-1]   (free match)
        = 1 + min( f(i, j-1),     // insert  -> produce B[j], i unchanged
                   f(i-1, j),     // delete  -> drop A[i],    j unchanged
                   f(i-1, j-1) )  // replace -> fix both
base: f(i, 0) = i   (delete all i chars of A to reach empty B)
      f(0, j) = j   (insert all j chars of B onto empty A)
```

A 30-second sanity check with `A = "ab"`, `B = "abc"`: the last chars `b` vs `c` differ. Inserting `c` onto A makes the tail match and leaves `"ab" -> "ab"` (zero further edits) — that is `1 + f(2, 2) = 1`, the **insert** branch `f(i, j-1)`. The base cases agree with the directions: emptying A is all *deletes* (counts `i`), building B from nothing is all *inserts* (counts `j`).

Seen on the table, the three options are the cell to the **left** (insert), the cell **above** (delete), and the **diagonal** (replace):

![Edit Distance moves in the dp table](assets/dynamic-programming-strings/edit-distance-ops.svg)

Row 0 and column 0 are the new wrinkle: converting a prefix to/from the **empty string** costs one op per character, so they count *up* instead of staying 0.

```go
func editDistance(a, b string) int {
    n, m := len(a), len(b)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, m+1)
        dp[i][0] = i // delete all of A's first i chars
    }
    for j := 0; j <= m; j++ {
        dp[0][j] = j // insert all of B's first j chars
    }
    for i := 1; i <= n; i++ {
        for j := 1; j <= m; j++ {
            if a[i-1] == b[j-1] {
                dp[i][j] = dp[i-1][j-1] // characters agree, no operation
            } else {
                dp[i][j] = 1 + min(
                    dp[i][j-1],   // insert
                    dp[i-1][j],   // delete
                    dp[i-1][j-1], // replace
                )
            }
        }
    }
    return dp[n][m]
}
```

`O(n·m)` time and space (collapsible to `O(m)` with the prev/cur rows, just like LCS). The recursion → memoization → tabulation transformation is identical to LCS; only the base rows and the three-way `min` differ.

---

## Problem 4: Distinct Subsequences

> **Problem.** Count how many distinct subsequences of `s` equal `t`. (LeetCode 115.)

**The change:** combine by **sum** (count), not optimize. The asymmetry is the lesson — only `s` is allowed to "skip" characters, because we must consume all of `t`.

```text
f(i, j) = ways to form t[0..j-1] from s[0..i-1]

if s[i-1] == t[j-1]:  f(i, j) = f(i-1, j-1)   // use s[i-1] to match t[j-1]
                               + f(i-1, j)     // or skip s[i-1]
else:                 f(i, j) = f(i-1, j)      // can only skip s[i-1]
base: f(i, 0) = 1   (empty t: the one empty subsequence)
      f(0, j>0) = 0 (non-empty t from empty s: impossible)
```

```go
func numDistinct(s, t string) int {
    n, m := len(s), len(t)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, m+1)
        dp[i][0] = 1 // exactly one way to form the empty t: take nothing
    }
    for i := 1; i <= n; i++ {
        for j := 1; j <= m; j++ {
            dp[i][j] = dp[i-1][j] // skip s[i-1]
            if s[i-1] == t[j-1] {
                dp[i][j] += dp[i-1][j-1] // also: match s[i-1] with t[j-1]
            }
        }
    }
    return dp[n][m]
}
```

Note the base case `dp[i][0] = 1` carries the *count* meaning (one empty match), where LCS used `0` and Edit Distance used `i`. **The base case encodes what the answer measures** — length, cost, or number of ways.

---

## Recall card — string DP

```text
STATE       (i, j) = pointers into A and B (1-based prefixes are cleanest)

COMPARE     A[i-1] vs B[j-1]   (the -1 is the index shift)
  match     -> diagonal  f(i-1, j-1)
  mismatch  -> f(i-1, j) and/or f(i, j-1)

COMBINE     longest -> max | edits -> min | count -> sum

INDEX SHIFT memo/tab use size (n+1) x (m+1); row 0 / col 0 = empty prefix
            base value encodes the answer: LCS 0 | Edit i,j | Distinct 1

REDUCTIONS  LPS(s)            = LCS(s, reverse(s))
            min ins palindrome = n - LPS
            A -> B ins+del     = n + m - 2*LCS
            supersequence len  = n + m - LCS

EDIT DIST   name the op by its effect on A:
              insert  -> produce B[j], i stays   -> f(i, j-1)   (cell left)
              delete  -> drop A[i],    j stays   -> f(i-1, j)   (cell above)
              replace -> fix both                -> f(i-1, j-1) (diagonal)
DISTINCT    only s skips; t must be fully consumed
RECONSTRUCT needs the full 2-D table (walk back), not the 1-row version
```

---

## What's next

The final family drops the second string and varies the *structure* of the state instead:

- **Stocks** — buy/sell with a `holding` flag, cooldown, transaction caps, fees (DP on a small state machine).
- **Longest Increasing Subsequence** — `O(n²)` DP and the `O(n log n)` patience-sorting sharpening.
- **Partition DP / MCM** — choose a split point `k` in an interval (Matrix Chain Multiplication, Burst Balloons, palindrome partitioning).
- **DP on squares** — Maximal Square / counting square submatrices.
