# Dynamic Programming — Strings

Continues the series ([hub](dynamic-programming.md) · [1-D](dynamic-programming-1d.md) · [grids](dynamic-programming-grids.md) · [subsequences](dynamic-programming-subsequences.md) · [string state shapes](dynamic-programming-string-state-shape.md)). This note is about the highest-yield **two-prefix string DP** family: the state is a pair `(i, j)`, meaning "first `i` characters of one string, first `j` characters of the other." The decision is usually driven by comparing the two current last characters, `A[i-1]` and `B[j-1]`.

![Match takes the diagonal; mismatch takes the best skip](assets/dynamic-programming-strings/lcs-match-mismatch.svg)

- **Match** (`A[i-1] == B[j-1]`): consume both characters and move diagonally to `(i-1, j-1)`.
- **Mismatch**: decide which prefix can shrink, then combine the available subproblems.

The reusable shape is not "memorize LCS and hope." It is this checklist:

| Question | What changes across problems |
| --- | --- |
| What does `f(i, j)` measure? | length, edit cost, boolean match, or number of ways |
| What does a character match prove? | add 1, pay 0, use the source char, or just continue |
| What are the legal mismatch moves? | skip either side, edit one side, or skip only the source |
| What does the empty prefix mean? | 0 length, `i/j` edits, 1 empty way, or impossible |

The problems below are siblings in this two-prefix family. LCS is the cleanest root pattern, but not every string DP is LCS in disguise:

![Two-prefix string DP variants](assets/dynamic-programming-strings/string-map.svg)

> Go 1.21+ has builtin `min`/`max` (variadic for ordered types).

---

## Problem 1: Longest Common Subsequence (LCS)

> **Problem.** Given strings `A` and `B`, return the length of their longest common subsequence: characters appearing left-to-right in both, not necessarily contiguous. ([LeetCode 1143](https://leetcode.com/problems/longest-common-subsequence/); the root of the two-prefix subsequence family.)
> **Example.** `A = "abcde"`, `B = "ace"` → `3` — the common subsequence `"ace"`.

1. **State.** `f(i, j)` = LCS length of the prefixes `A[0..i-1]` and `B[0..j-1]`.
2. **Choices.** If the last characters match, both are part of the LCS → `1 + f(i-1, j-1)`. Otherwise drop one → `max(f(i-1, j), f(i, j-1))`.
3. **Combine.** Optimization → **max**.

```text
f(i, j) = 1 + f(i-1, j-1)              if A[i-1] == B[j-1]
        = max( f(i-1, j), f(i, j-1) )  otherwise
base: f(i, 0) = f(0, j) = 0            (empty prefix → LCS 0)
```

### Step 1: Recursion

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

### Step 2: Memoization and the index shift

The recursion's indices go **negative** at the base case, which a `dp` array cannot hold. The fix is the **1-based shift**: let `f(i, j)` mean "first `i` characters of `A`, first `j` of `B`", so the base case is `i == 0 || j == 0` and the character at step `i` is `A[i-1]`.

One small detail: the memo table below uses `-1` only for non-base states. The base states are returned directly. In tabulation, those same base states become the visible row 0 and column 0.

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

### Step 3: Tabulation (translate the memo)

You never re-derive the bottom-up version. It is a **mechanical translation** of the memoised recursion. Same comparison, same base case; only the indices **climb** instead of diving.

![Translate the memoised string recursion into the table](assets/dynamic-programming-strings/strings-index-inversion.svg)

The shift makes it fall out cleanly: `dp` is `(n+1) × (m+1)`, row 0 and column 0 are already zero (Go's zero value), and both loops run upward.

```go
func lcs(a, b string) int {
    n, m := len(a), len(b)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, m+1) // dp[0][*] and dp[*][0] start at 0: the base case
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

### Step 4: Space optimization

A row needs only the **previous row**, so keep two rows for `O(m)` space.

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

> **Problem.** Return the length of the longest palindromic *subsequence* of `s`. ([LeetCode 516](https://leetcode.com/problems/longest-palindromic-subsequence/).)
> **Example.** `s = "bbbab"` → `4` — the subsequence `"bbbb"`.

**Pure reduction.** A palindrome reads the same forwards and backwards, so the longest palindromic subsequence of `s` is exactly the **LCS of `s` and its reverse**. The state and table do not change. You only choose the second string as `reverse(s)`.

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

Once you see LCS, a cluster of insert/delete problems become one-liners:

| Problem | Formula | Why |
| --- | --- | --- |
| Min **insertions** to make `s` a palindrome | `len(s) - LPS(s)` | keep the longest palindrome, insert mirrors for the rest |
| Min **deletions** to make `s` a palindrome | `len(s) - LPS(s)` | same: delete everything outside the longest palindrome |
| Min insertions **+** deletions to turn `A` into `B` | `n + m - 2·LCS(A,B)` | delete what's not common, insert what's missing |
| **Shortest Common Supersequence** length | `n + m - LCS(A,B)` | shared part counted once |

The reusable lesson: before writing a new recurrence, ask whether the problem is really asking "what can I keep in both strings?" If yes, LCS is probably the hidden core. If the problem adds replacements, pattern operators, contiguity, or split points, the LCS reduction may no longer be the right tool.

---

## Problem 3: Edit Distance

> **Problem.** Minimum number of insert / delete / replace operations to convert `A` into `B`. ([LeetCode 72](https://leetcode.com/problems/edit-distance/); the hard one of the family.)
> **Example.** `A = "horse"`, `B = "ros"` → `3` — replace `h→r`, delete `r`, delete `e`.

**The change from LCS:** `f(i, j)` still means "first `i` characters of `A`, first `j` characters of `B`", but the answer is now a **minimum cost**, not a maximum length. If the last characters match, there is nothing to fix at that position, so the diagonal is free. If they differ, repair that last position with one edit operation, then recurse on what remains.

| Piece | LCS | Edit Distance |
| --- | --- | --- |
| State meaning | longest common subsequence length | minimum conversion cost |
| Match | `1 + f(i-1, j-1)` | `f(i-1, j-1)` with no cost |
| Mismatch | skip one side, take `max` | insert/delete/replace, take `1 + min` |
| Empty prefix | length is 0 | cost is remaining chars to insert/delete |

The part that trips everyone up is **which index each operation consumes**. The rule that removes the confusion: *every operation is named for what it does to `A`* (the string being edited), and that decides which pointer moves.

![Why each edit operation maps to that subproblem](assets/dynamic-programming-strings/edit-distance-why.svg)

- **Insert** `B[j-1]` onto the end of `A`. The inserted character produces B's last position, but `A` still has all `i` of its own characters left to convert. So `j` shrinks, `i` stays → **`f(i, j-1)`**.
- **Delete** `A[i-1]`. A's last character is gone; B is untouched. So `i` shrinks, `j` stays → **`f(i-1, j)`**.
- **Replace** `A[i-1]` with `B[j-1]`. Both last characters now agree, so both are consumed → **`f(i-1, j-1)`**.

```text
f(i, j) = f(i-1, j-1)                                  if A[i-1] == B[j-1]   (free match)
        = 1 + min( f(i, j-1),     // insert  -> produce B[j-1], i unchanged
                   f(i-1, j),     // delete  -> drop A[i-1],    j unchanged
                   f(i-1, j-1) )  // replace -> fix both
base: f(i, 0) = i   (delete all i chars of A to reach empty B)
      f(0, j) = j   (insert all j chars of B onto empty A)
```

A 30-second sanity check with `A = "ab"`, `B = "abc"`: the last chars `b` vs `c` differ. Inserting `c` onto A makes the tail match and leaves `"ab" -> "ab"` with zero further edits. That is `1 + f(2, 2) = 1`, the **insert** branch `f(i, j-1)`. The base cases agree with the directions: emptying A is all *deletes* (counts `i`), building B from nothing is all *inserts* (counts `j`).

Seen on the table, the three options are the cell to the **left** (insert), the cell **above** (delete), and the **diagonal** (replace):

![Edit Distance moves in the dp table](assets/dynamic-programming-strings/edit-distance-ops.svg)

Row 0 and column 0 are the new wrinkle: converting a prefix to/from the **empty string** costs one op per character, so they count *up* instead of staying 0.

The memo-to-table translation is still mechanical. When filling `dp[i][j]`, the needed cells are already available because the loops move top-left to bottom-right:

| Recursive call | Table cell | Why it is ready |
| --- | --- | --- |
| `f(i, j-1)` | `dp[i][j-1]` | same row, left cell |
| `f(i-1, j)` | `dp[i-1][j]` | previous row, same column |
| `f(i-1, j-1)` | `dp[i-1][j-1]` | previous row, previous column |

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

`O(n·m)` time and space (collapsible to `O(m)` with the prev/cur rows, just like LCS). The translation shape is identical to LCS; the answer meaning, base rows, and three-way `min` are what changed.

---

## Problem 4: Distinct Subsequences

> **Problem.** Count how many distinct subsequences of `s` equal `t`. ([LeetCode 115](https://leetcode.com/problems/distinct-subsequences/).)
> **Example.** `s = "rabbbit"`, `t = "rabbit"` → `3` — three ways to pick `"rabbit"` from the three `b`s.

**The change from LCS:** combine by **sum** (count), not optimize. The asymmetry is the lesson: `s` is the source string and `t` is the target pattern. Characters in `s` are optional because a subsequence can skip them. Characters in `t` are not optional because the final subsequence must equal all of `t`.

| Piece | LCS | Distinct Subsequences |
| --- | --- | --- |
| State meaning | best length in two prefixes | number of ways to form `t[0..j-1]` from `s[0..i-1]` |
| Match | take diagonal and add 1 | use the char plus skip it, so add two counts |
| Mismatch | skip either side with `max` | skip only `s[i-1]` |
| Empty prefix | empty side gives length 0 | empty `t` has exactly 1 way; non-empty `t` from empty `s` has 0 |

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

Note the base case `dp[i][0] = 1` carries the *count* meaning (one empty match), where LCS used `0` and Edit Distance used `i`. **The base case encodes what the answer measures**: length, cost, or number of ways.

The one-row version is a useful interview sharpening. `dp[j]` means ways to form `t[0..j-1]` after scanning some prefix of `s`. Iterate `j` right-to-left so `dp[j-1]` is still the previous row's value when you add it:

```go
func numDistinct1D(s, t string) int {
    m := len(t)
    dp := make([]int, m+1)
    dp[0] = 1
    for i := 1; i <= len(s); i++ {
        for j := m; j >= 1; j-- {
            if s[i-1] == t[j-1] {
                dp[j] += dp[j-1]
            }
        }
    }
    return dp[m]
}
```

If the problem uses very large counts, switch to `int64` or apply the requested modulo. The recurrence is the same; only the number type changes.

---

## Boundary: string DP that is not this skeleton

The two-prefix table is a powerful family, not the whole string-DP universe. The fastest way to get confused in interviews is to force every string problem into LCS. Use this gate before committing to a recurrence:

| Problem shape | State clue | What changes |
| --- | --- | --- |
| Longest Common **Substring** | common suffix ending at `(i, j)` | mismatch resets to 0; answer is a global max |
| Wildcard / Regex Matching | prefix of text vs prefix of pattern | pattern operators like `*` own the recurrence |
| Interleaving String | prefixes of `s1` and `s2` form prefix of `s3` | compare against `s3[i+j-1]`, not another independent pointer |
| Word Break | one string prefix | choose a split point `k`; often `dp[i]` over prefixes |
| Palindrome Partitioning / Min Cuts | prefix plus palindrome checks, or intervals | needs a palindrome table or interval reasoning |

### The common umbrella: state shape plus last move

These patterns are not random buckets. The common move is always the same:

1. Define a string-shaped state.
2. Ask what the **last move** was before reaching that state.
3. Combine smaller states that make that last move valid.

What changes is the **shape** of the state. LCS is one shape: two independent prefixes. LIS is usually not the parent for these problems; LIS is a single-sequence "best ending at index `i`" pattern where previous compatible indices feed the current index. Most string DP instead asks about prefixes, substrings, pattern operators, or interval splits.

| Pattern | Closest base pattern | Canonical problems | Incremental diff |
| --- | --- | --- | --- |
| **Literal alignment DP** | LCS / Edit Distance | LCS, LPS, Edit Distance, Distinct Subsequences | Two independent prefixes; compare last chars; skip/edit/count depending on meaning |
| **Substring reset DP** | LCS with a stricter invariant | Longest Common Substring, Max Length Repeated Subarray | `dp[i][j]` means "common suffix ending here"; mismatch resets to 0; answer is global max |
| **Pattern alignment DP** | LCS/Edit Distance with a smarter second string | Wildcard Matching, Regular Expression Matching | The pattern side is not just characters; operators like `*` add zero-or-more transitions |
| **Prefix segmentation DP** | 1-D DP / partition by last chunk | Word Break, Decode Ways, Extra Characters in a String | `dp[i]` asks if/best for prefix `s[0..i-1]`; transition chooses the previous split `k` |
| **Merge-prefix DP** | Grid path DP with character guards | Interleaving String | `dp[i][j]` means prefixes of two sources form target prefix `i+j`; moves come from top/left if chars match target |
| **Interval / palindrome DP** | Interval DP / partition DP | Palindrome Partitioning II, Scramble String | State is a substring range or two ranges; transition shrinks inward or tries split point `k` |

So the honest answer is: **there is a shared DP discipline, but not one shared recurrence**. The beat is: identify the state shape first, then borrow the closest base pattern. The full bridge tutorial is [Dynamic Programming: String State Shapes](dynamic-programming-string-state-shape.md).

### Longest Common Substring: the important contrast

Subsequence problems can skip characters. Substring problems cannot. That one word changes the recurrence.

For LCS, a mismatch keeps the best answer from the left or top because you are allowed to drop a character. For Longest Common Substring, a mismatch breaks the contiguous run, so the cell becomes `0`. The answer may end anywhere, so you track a global maximum instead of returning only `dp[n][m]`.

```text
dp[i][j] = 1 + dp[i-1][j-1]  if A[i-1] == B[j-1]
         = 0                 otherwise
answer = max over all dp[i][j]
```

```go
func longestCommonSubstring(a, b string) int {
    n, m := len(a), len(b)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, m+1)
    }
    best := 0
    for i := 1; i <= n; i++ {
        for j := 1; j <= m; j++ {
            if a[i-1] == b[j-1] {
                dp[i][j] = 1 + dp[i-1][j-1]
                best = max(best, dp[i][j])
            }
        }
    }
    return best
}
```

The interview habit is simple: first ask whether characters may be skipped. If yes, stay in the subsequence/two-prefix family. If no, name the new constraint precisely: contiguous run means reset DP, pattern syntax means pattern matching DP, dictionary splits mean segmentation DP, merged sources mean merge-prefix DP, and palindrome ranges often mean interval DP.

---

## Recall card: string DP

```text
SCOPE       This note covers the two-prefix family, not every string DP.

STATE       (i, j) = first i chars of A/source, first j chars of B/target

COMPARE     A[i-1] vs B[j-1]   (the -1 is the index shift)
  match     -> diagonal  f(i-1, j-1)
  mismatch  -> legal moves depend on the problem, not on habit

COMBINE     longest -> max | edits -> min | count -> sum

INDEX SHIFT memo/tab use size (n+1) x (m+1); row 0 / col 0 = empty prefix
            base value encodes the answer: LCS 0 | Edit i,j | Distinct 1

REDUCTIONS  LPS(s)            = LCS(s, reverse(s))
            min ins palindrome = n - LPS
            A -> B ins+del     = n + m - 2*LCS
            supersequence len  = n + m - LCS

EDIT DIST   name the op by its effect on A:
              insert  -> produce B[j-1], i stays   -> f(i, j-1)   (cell left)
              delete  -> drop A[i-1],    j stays   -> f(i-1, j)   (cell above)
              replace -> fix both                -> f(i-1, j-1) (diagonal)
DISTINCT    only s skips; t must be fully consumed
SUBSTRING   mismatch resets to 0; track global max
RECONSTRUCT needs the full 2-D table (walk back), not the 1-row version
```

---

## What's next

This note intentionally stops at the two-prefix family. The next bridge note is [Dynamic Programming: String State Shapes](dynamic-programming-string-state-shape.md), which shows how the remaining string patterns relate:

- **String pattern matching DP**: Wildcard Matching and Regular Expression Matching.
- **String segmentation DP**: Word Break, Decode Ways, and extra-character minimization.
- **Interval string DP**: palindrome partitioning, min cuts, and Scramble String.
- **Merge-prefix DP**: Interleaving String.

After the string patterns, the broader DP roadmap drops the second string and varies the *structure* of the state instead:

- **Stocks**: buy/sell with a `holding` flag, cooldown, transaction caps, fees (DP on a small state machine).
- **Longest Increasing Subsequence**: `O(n²)` DP and the `O(n log n)` patience-sorting sharpening.
- **Partition DP / MCM**: choose a split point `k` in an interval (Matrix Chain Multiplication, Burst Balloons, palindrome partitioning).
- **[DP on squares](dynamic-programming-squares.md)**: Maximal Square / counting square submatrices.
