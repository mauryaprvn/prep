# Dynamic Programming — String State Shapes

Continues the DP series ([hub](dynamic-programming.md) · [strings](dynamic-programming-strings.md)). The strings note goes deep on the **two-prefix alignment** family: LCS, LPS, Edit Distance, and Distinct Subsequences. This note answers the question that comes next:

> When a string problem is not LCS, what pattern is it?

The answer is not "learn twenty unrelated string tricks." The answer is: identify the **state shape**, then ask what last move created that state.

![String DP state shapes](assets/dynamic-programming-string-state-shape/state-shape-map.svg)

The same DP recipe still applies:

```text
recursion  ->  memoization  ->  tabulation  ->  space optimization
```

> Go snippets assume Go 1.21+ built-in `min` and `max`.

What changes is the shape of one cell:

| State shape | Meaning of one cell | Fill order |
| --- | --- | --- |
| `dp[i]` | answer for prefix `s[0..i-1]` | left to right |
| `dp[i][j]` | answer for two prefixes | top-left to bottom-right |
| `dp[l][r]` | answer for substring interval `s[l..r]` | increasing interval length |
| `dp[i][j]` with target `i+j` | merge two prefixes into one target | grid order |

That is what "state shape" means: **what one cell represents, and which smaller cells can legally feed it.**

## LeetCode practice map

Use the links below as anchors while reading. The point is not to grind them in this order; the point is to notice which state shape each problem forces.

| Pattern | Practice questions |
| --- | --- |
| Two-prefix alignment | [1143. Longest Common Subsequence](https://leetcode.com/problems/longest-common-subsequence/), [516. Longest Palindromic Subsequence](https://leetcode.com/problems/longest-palindromic-subsequence/), [72. Edit Distance](https://leetcode.com/problems/edit-distance/), [115. Distinct Subsequences](https://leetcode.com/problems/distinct-subsequences/) |
| Substring reset | [718. Maximum Length of Repeated Subarray](https://leetcode.com/problems/maximum-length-of-repeated-subarray/) uses the same reset DP shape as Longest Common Substring |
| Pattern alignment | [44. Wildcard Matching](https://leetcode.com/problems/wildcard-matching/), [10. Regular Expression Matching](https://leetcode.com/problems/regular-expression-matching/) |
| Prefix segmentation | [139. Word Break](https://leetcode.com/problems/word-break/), [91. Decode Ways](https://leetcode.com/problems/decode-ways/), [2707. Extra Characters in a String](https://leetcode.com/problems/extra-characters-in-a-string/) |
| Merge-prefix grid | [97. Interleaving String](https://leetcode.com/problems/interleaving-string/) |
| Interval string DP | [131. Palindrome Partitioning](https://leetcode.com/problems/palindrome-partitioning/), [132. Palindrome Partitioning II](https://leetcode.com/problems/palindrome-partitioning-ii/), [87. Scramble String](https://leetcode.com/problems/scramble-string/) |

LeetCode does not have a primary, canonical two-string "Longest Common Substring" problem in the same way it has LCS. Treat 718 as the official practice stand-in for the reset recurrence: if the current pair differs, the run ending here becomes `0`.

---

## Beat 1: the translation never changes

Recursion asks for the final answer and dives toward base cases. Bottom-up tabulation starts from base cases and fills in an order where every dependency is already computed.

![Recursion to table depends on state shape](assets/dynamic-programming-string-state-shape/recursion-to-table-shapes.svg)

The trick is not to memorize loop nests. Derive them from the recursive calls. In an interview, say this out loud:

```text
I will first write f(...) top-down.
Then every f(smaller state) becomes a dp[smaller state] read.
The loop order is just the order that makes those reads already available.
```

| Recursive dependency | Bottom-up fill order |
| --- | --- |
| `f(i)` depends on `f(k)` where `k < i` | loop `i` left to right |
| `f(i, j)` depends on `f(i-1, j)`, `f(i, j-1)`, `f(i-1, j-1)` | loop rows and columns upward |
| `f(l, r)` depends on shorter ranges like `f(l+1, r-1)` | loop by increasing substring length |
| `f(i, j)` depends on target index `i+j-1` | loop a grid, but guard each move by the target char |

In interviews, this is the senior signal: you are not guessing the table. You are choosing the only fill order that respects the recursion.

---

## Pattern 1: two-prefix alignment

This is the LCS and Edit Distance family. One cell means:

```text
dp[i][j] = answer for A[0..i-1] and B[0..j-1]
```

The last move must have consumed from `A`, from `B`, or from both:

```text
up       dp[i-1][j]      consume/drop/edit A[i-1]
left     dp[i][j-1]      consume/drop/insert B[j-1]
diagonal dp[i-1][j-1]    consume/match/replace both
```

That one table shape gives different recurrences depending on what the answer measures:

| Problem | Match | Mismatch | Combine |
| --- | --- | --- | --- |
| LCS | `1 + diag` | `max(up, left)` | longest length |
| Edit Distance | `diag` | `1 + min(left, up, diag)` | minimum cost |
| Distinct Subsequences | use source char + skip source char | skip source only | count ways |

### Step 1: recursion

For LCS, the intuitive recursion asks whether the two last characters can be paired:

```go
func lcs(a, b string) int {
    var f func(i, j int) int
    f = func(i, j int) int {
        if i == 0 || j == 0 {
            return 0
        }
        if a[i-1] == b[j-1] {
            return 1 + f(i-1, j-1)
        }
        return max(f(i-1, j), f(i, j-1))
    }
    return f(len(a), len(b))
}
```

### Step 2: bottom-up by dependency inversion

The recursive calls are up, left, and diagonal. In table form, those cells are ready if row 0 and column 0 are seeded first and both indexes climb forward.

```go
func lcs(a, b string) int {
    n, m := len(a), len(b)
    dp := make([][]int, n+1)
    for i := range dp {
        dp[i] = make([]int, m+1)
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

The full deep version lives in [Dynamic Programming: Strings](dynamic-programming-strings.md). This note uses it as the baseline shape.

---

## Pattern 2: substring reset

This is the smallest but most important diff from LCS.

Subsequence problems can skip characters. Substring problems cannot. That means the state is stricter:

```text
dp[i][j] = length of the common suffix ending exactly at A[i-1] and B[j-1]
```

![Alignment DP versus substring reset DP](assets/dynamic-programming-string-state-shape/alignment-vs-substring.svg)

### Step 1: recursion

```text
f(i, j) = 1 + f(i-1, j-1)  if A[i-1] == B[j-1]
        = 0                otherwise
```

The mismatch does not ask for `max(up, left)`. If the run must end here and the current characters differ, this cell has no valid run.

```go
func longestCommonSubstring(a, b string) int {
    n, m := len(a), len(b)
    memo := make([][]int, n+1)
    seen := make([][]bool, n+1)
    for i := range memo {
        memo[i] = make([]int, m+1)
        seen[i] = make([]bool, m+1)
    }

    var suffix func(i, j int) int
    suffix = func(i, j int) int {
        if i == 0 || j == 0 {
            return 0
        }
        if seen[i][j] {
            return memo[i][j]
        }
        seen[i][j] = true
        if a[i-1] == b[j-1] {
            memo[i][j] = 1 + suffix(i-1, j-1)
        }
        return memo[i][j] // mismatch stays 0
    }

    best := 0
    for i := 1; i <= n; i++ {
        for j := 1; j <= m; j++ {
            best = max(best, suffix(i, j))
        }
    }
    return best
}
```

### Step 2: bottom-up by dependency inversion

The recursive call reads `suffix(i-1, j-1)`. In the table, that means `dp[i-1][j-1]` must be ready before `dp[i][j]`. Fill top-left to bottom-right. The answer can end anywhere, so track a global maximum.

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

**Mental diff from LCS:** same grid, stricter cell meaning. Mismatch resets instead of skipping.

---

## Pattern 3: pattern alignment

Wildcard Matching and Regular Expression Matching still use a two-prefix table, but the second string is no longer just a string. It is a tiny program.

```text
dp[i][j] = whether text[0..i-1] matches pattern[0..j-1]
```

![Pattern alignment DP](assets/dynamic-programming-string-state-shape/pattern-alignment.svg)

### Wildcard Matching

For wildcard matching, `?` matches one character and `*` matches any sequence, including empty.

#### Step 1: recursion

```text
if pattern[j-1] is a normal char or '?':
    f(i, j) = f(i-1, j-1) if current chars match

if pattern[j-1] == '*':
    f(i, j) = f(i, j-1)    // star matches empty
           OR f(i-1, j)    // star consumes one more text char
```

```go
func wildcardMatch(text, pattern string) bool {
    n, m := len(text), len(pattern)
    memo := make([][]int8, n+1)
    for i := range memo {
        memo[i] = make([]int8, m+1)
        for j := range memo[i] {
            memo[i][j] = -1 // -1 unknown, 0 false, 1 true
        }
    }

    var f func(i, j int) bool
    f = func(i, j int) bool {
        if j == 0 {
            return i == 0
        }
        if memo[i][j] != -1 {
            return memo[i][j] == 1
        }

        ok := false
        if pattern[j-1] == '*' {
            ok = f(i, j-1) || (i > 0 && f(i-1, j))
        } else if i > 0 && (pattern[j-1] == '?' || pattern[j-1] == text[i-1]) {
            ok = f(i-1, j-1)
        }

        if ok {
            memo[i][j] = 1
        } else {
            memo[i][j] = 0
        }
        return ok
    }

    return f(n, m)
}
```

#### Step 2: bottom-up by dependency inversion

The recursive calls point left (`f(i, j-1)`), up (`f(i-1, j)`), or diagonal (`f(i-1, j-1)`). Therefore row 0 and column 0 must exist first, then the grid can climb forward just like LCS.

```go
func wildcardMatch(text, pattern string) bool {
    n, m := len(text), len(pattern)
    dp := make([][]bool, n+1)
    for i := range dp {
        dp[i] = make([]bool, m+1)
    }
    dp[0][0] = true
    for j := 1; j <= m; j++ {
        if pattern[j-1] == '*' {
            dp[0][j] = dp[0][j-1]
        }
    }

    for i := 1; i <= n; i++ {
        for j := 1; j <= m; j++ {
            if pattern[j-1] == '?' || pattern[j-1] == text[i-1] {
                dp[i][j] = dp[i-1][j-1]
            } else if pattern[j-1] == '*' {
                dp[i][j] = dp[i][j-1] || dp[i-1][j]
            }
        }
    }
    return dp[n][m]
}
```

### Regular Expression Matching

For regex matching, `.` matches one character, and `x*` means zero or more copies of the **previous token** `x`. This is where many candidates accidentally reuse the wildcard recurrence. Do not. Wildcard `*` owns itself. Regex `*` modifies the token before it.

#### Step 1: recursion

```text
if pattern[j-1] == '*':
    zero copies:     f(i, j-2)
    one more copy:   f(i-1, j) if text[i-1] matches pattern[j-2]
```

Same state shape. Different operator semantics.

```go
func regexMatch(text, pattern string) bool {
    n, m := len(text), len(pattern)
    memo := make([][]int8, n+1)
    for i := range memo {
        memo[i] = make([]int8, m+1)
        for j := range memo[i] {
            memo[i][j] = -1 // -1 unknown, 0 false, 1 true
        }
    }

    matches := func(i int, token byte) bool {
        return i > 0 && (token == '.' || token == text[i-1])
    }

    var f func(i, j int) bool
    f = func(i, j int) bool {
        if j == 0 {
            return i == 0
        }
        if memo[i][j] != -1 {
            return memo[i][j] == 1
        }

        ok := false
        if pattern[j-1] == '*' {
            if j >= 2 {
                ok = f(i, j-2) || (matches(i, pattern[j-2]) && f(i-1, j))
            }
        } else if matches(i, pattern[j-1]) {
            ok = f(i-1, j-1)
        }

        if ok {
            memo[i][j] = 1
        } else {
            memo[i][j] = 0
        }
        return ok
    }

    return f(n, m)
}
```

#### Step 2: bottom-up by dependency inversion

The recursion reads `f(i, j-2)` for zero copies, `f(i-1, j)` for one more copy, and `f(i-1, j-1)` for a normal token match. Those are left-by-two, up, and diagonal reads, so the same top-left to bottom-right grid fill works.

```go
func regexMatch(text, pattern string) bool {
    n, m := len(text), len(pattern)
    dp := make([][]bool, n+1)
    for i := range dp {
        dp[i] = make([]bool, m+1)
    }
    dp[0][0] = true

    for j := 1; j <= m; j++ {
        if pattern[j-1] == '*' && j >= 2 {
            dp[0][j] = dp[0][j-2]
        }
    }

    for i := 1; i <= n; i++ {
        for j := 1; j <= m; j++ {
            if pattern[j-1] == '*' {
                if j >= 2 {
                    dp[i][j] = dp[i][j-2]
                    if pattern[j-2] == '.' || pattern[j-2] == text[i-1] {
                        dp[i][j] = dp[i][j] || dp[i-1][j]
                    }
                }
            } else if pattern[j-1] == '.' || pattern[j-1] == text[i-1] {
                dp[i][j] = dp[i-1][j-1]
            }
        }
    }
    return dp[n][m]
}
```

**Mental diff from Edit Distance:** same two-prefix table, but pattern operators define the legal moves.

---

## Pattern 4: prefix segmentation

Word Break, Decode Ways, and extra-character minimization do not compare two strings. They ask whether a prefix can be built by choosing a valid **last chunk**.

```text
dp[i] = answer for prefix s[0..i-1]
```

![Prefix segmentation DP](assets/dynamic-programming-string-state-shape/segmentation-splits.svg)

### Step 1: recursion

For Word Break:

```text
f(i) = true if there exists k < i such that:
       f(k) is true
       and s[k:i] is a dictionary word

base: f(0) = true
```

The last move is not "match a character." The last move is "choose the final word."

```go
func wordBreak(s string, dict []string) bool {
    words := map[string]bool{}
    for _, w := range dict {
        words[w] = true
    }

    memo := make([]int8, len(s)+1)
    for i := range memo {
        memo[i] = -1 // -1 unknown, 0 false, 1 true
    }

    var f func(i int) bool
    f = func(i int) bool {
        if i == 0 {
            return true
        }
        if memo[i] != -1 {
            return memo[i] == 1
        }
        ok := false
        for k := 0; k < i; k++ {
            if f(k) && words[s[k:i]] {
                ok = true
                break
            }
        }
        if ok {
            memo[i] = 1
        } else {
            memo[i] = 0
        }
        return ok
    }

    return f(len(s))
}
```

### Step 2: bottom-up by dependency inversion

`f(i)` depends on smaller prefixes `f(k)` where `k < i`. In the table, smaller prefixes must be ready first, so fill `i` left to right and try all previous split points.

```go
func wordBreak(s string, dict []string) bool {
    words := map[string]bool{}
    for _, w := range dict {
        words[w] = true
    }

    n := len(s)
    dp := make([]bool, n+1)
    dp[0] = true

    for i := 1; i <= n; i++ {
        for k := 0; k < i; k++ {
            if dp[k] && words[s[k:i]] {
                dp[i] = true
                break
            }
        }
    }
    return dp[n]
}
```

**Mental diff from LCS:** one string, one prefix index, and a split point `k`. This is closer to partition DP than alignment DP.

For extra-character minimization, the same state becomes an optimization:

```text
dp[i] = min extra chars in s[0..i-1]

skip current char:  1 + dp[i-1]
take word s[k:i]:   dp[k] if s[k:i] is a word
```

The state shape did not change. Only the combine rule changed from boolean OR to min.

Decode Ways is the same prefix pattern with a smaller chunk set. The last chunk can only be one digit or two digits:

```text
f(i) = 0
if s[i-1:i] is valid: f(i) += f(i-1)
if s[i-2:i] is valid: f(i) += f(i-2)
```

Bottom-up is just the same inversion: seed `dp[0] = 1`, then fill `i = 1..n` because every read is a smaller prefix. Word Break tries every split `k`; Decode Ways tries only `i-1` and `i-2`; extra-character minimization tries every split plus the one-character skip.

---

## Pattern 5: merge-prefix grid

Interleaving String looks like LCS because it has a 2-D table, but the meaning is different:

```text
dp[i][j] = whether s1[0..i-1] and s2[0..j-1]
           can form target[0..i+j-1]
```

![Merge-prefix DP for interleaving strings](assets/dynamic-programming-string-state-shape/merge-prefix-grid.svg)

### Step 1: recursion

The last character of `target[0..i+j-1]` came from either `s1[i-1]` or `s2[j-1]`.

```text
f(i, j) = f(i-1, j) if s1[i-1] == target[i+j-1]
       OR f(i, j-1) if s2[j-1] == target[i+j-1]

base: f(0, 0) = true
```

No diagonal is needed. You consume exactly one source character per move.

```go
func isInterleave(s1, s2, target string) bool {
    n, m := len(s1), len(s2)
    if n+m != len(target) {
        return false
    }

    memo := make([][]int8, n+1)
    for i := range memo {
        memo[i] = make([]int8, m+1)
        for j := range memo[i] {
            memo[i][j] = -1 // -1 unknown, 0 false, 1 true
        }
    }

    var f func(i, j int) bool
    f = func(i, j int) bool {
        if i == 0 && j == 0 {
            return true
        }
        if memo[i][j] != -1 {
            return memo[i][j] == 1
        }

        k := i + j - 1
        ok := false
        if i > 0 && s1[i-1] == target[k] {
            ok = ok || f(i-1, j)
        }
        if j > 0 && s2[j-1] == target[k] {
            ok = ok || f(i, j-1)
        }

        if ok {
            memo[i][j] = 1
        } else {
            memo[i][j] = 0
        }
        return ok
    }

    return f(n, m)
}
```

### Step 2: bottom-up by dependency inversion

The recursive calls are `f(i-1, j)` and `f(i, j-1)`. In table form, those are the cell above and the cell to the left, so grid order works. The only extra care is the guard: when filling `dp[i][j]`, the target character is `target[i+j-1]`.

```go
func isInterleave(s1, s2, target string) bool {
    n, m := len(s1), len(s2)
    if n+m != len(target) {
        return false
    }

    dp := make([][]bool, n+1)
    for i := range dp {
        dp[i] = make([]bool, m+1)
    }
    dp[0][0] = true

    for i := 0; i <= n; i++ {
        for j := 0; j <= m; j++ {
            if i > 0 && s1[i-1] == target[i+j-1] {
                dp[i][j] = dp[i][j] || dp[i-1][j]
            }
            if j > 0 && s2[j-1] == target[i+j-1] {
                dp[i][j] = dp[i][j] || dp[i][j-1]
            }
        }
    }
    return dp[n][m]
}
```

**Mental diff from grid paths:** same up/left grid, but every move has a character guard.

---

## Pattern 6: interval string DP

Some string problems are not prefix problems at all. They ask about a substring range.

```text
dp[l][r] = answer for substring s[l..r]
```

![Interval string DP fill order](assets/dynamic-programming-string-state-shape/interval-fill.svg)

### Step 1: recursion

Palindrome checks shrink inward:

```text
isPal(l, r) = s[l] == s[r] && isPal(l+1, r-1)
```

Partition problems try a split:

```text
f(l, r) = best over k:
          combine(f(l, k), f(k+1, r))
```

Scramble String is the heavier version: the state may include two intervals, and the split `k` tests whether the left/right pieces match with or without swapping.

```go
func isPalindrome(s string) bool {
    n := len(s)
    if n == 0 {
        return true
    }

    memo := make([][]int8, n)
    for i := range memo {
        memo[i] = make([]int8, n)
        for j := range memo[i] {
            memo[i][j] = -1 // -1 unknown, 0 false, 1 true
        }
    }

    var f func(l, r int) bool
    f = func(l, r int) bool {
        if l >= r {
            return true
        }
        if memo[l][r] != -1 {
            return memo[l][r] == 1
        }
        ok := s[l] == s[r] && f(l+1, r-1)
        if ok {
            memo[l][r] = 1
        } else {
            memo[l][r] = 0
        }
        return ok
    }

    return f(0, n-1)
}
```

### Step 2: bottom-up by dependency inversion

The recursive call `f(l+1, r-1)` is a shorter interval. Split recurrences also read shorter intervals on each side of `k`. In bottom-up form, shorter ranges must be ready before longer ranges, so **length** becomes the loop variable.

```go
func palindromeTable(s string) [][]bool {
    n := len(s)
    pal := make([][]bool, n)
    for i := range pal {
        pal[i] = make([]bool, n)
    }

    for length := 1; length <= n; length++ {
        for l := 0; l+length-1 < n; l++ {
            r := l + length - 1
            if s[l] == s[r] && (length <= 2 || pal[l+1][r-1]) {
                pal[l][r] = true
            }
        }
    }
    return pal
}
```

**Mental diff from prefix DP:** the table is triangular. Time moves by interval length, not by prefix index.

### Where palindrome min cuts actually fit

Palindrome min cuts is a useful interview trap because it mixes two shapes:

```text
pal[l][r] = whether s[l..r] is a palindrome     // interval table
cuts[i]   = min cuts for prefix s[0..i-1]       // prefix segmentation
```

The recursion chooses the last palindromic chunk:

```text
cuts(i) = min over k < i:
          cuts(k) + 1, if pal[k][i-1] is true

base: cuts(0) = -1
```

The `-1` base looks odd until you see what it buys: if the whole prefix `s[0:i]` is already a palindrome, then `cuts(i) = cuts(0) + 1 = 0`.

Bottom-up first builds `pal` by increasing interval length. Then it inverts `cuts(i)` left to right:

```go
func minPalindromeCuts(s string) int {
    if len(s) == 0 {
        return 0
    }

    pal := palindromeTable(s)
    n := len(s)

    cuts := make([]int, n+1)
    cuts[0] = -1
    for i := 1; i <= n; i++ {
        cuts[i] = i - 1
        for k := 0; k < i; k++ {
            if pal[k][i-1] {
                cuts[i] = min(cuts[i], cuts[k]+1)
            }
        }
    }
    return cuts[n]
}
```

Scramble String extends the interval idea in the other direction. One state must name two substrings of the same length:

```text
f(a, b, length) = whether s1[a:a+length] can scramble into s2[b:b+length]
```

The recursion tries every split size `k` and checks two cases:

```text
no swap: f(a, b, k) && f(a+k, b+k, length-k)
swap:    f(a, b+length-k, k) && f(a+k, b, length-k)
```

Bottom-up again follows the recursive dependency: both children are shorter lengths, so fill `length = 1..n`.

---

## Decision ladder

When a string DP problem appears, ask these in order:

| Question | If yes | Pattern |
| --- | --- | --- |
| Does one string contain pattern operators? | yes | pattern alignment |
| Must the answer be contiguous and end at this cell? | yes | substring reset |
| Can characters be skipped independently from one or both strings? | yes | two-prefix alignment |
| Is the answer built from dictionary/code chunks? | yes | prefix segmentation |
| Are two sources merged into one target? | yes | merge-prefix grid |
| Does the natural subproblem look like `s[l..r]`? | yes | interval string DP |

This is the missing map: **LCS is not the parent of every string DP. The parent is the state-shape question.**

---

## Recall card

```text
STRING DP = state shape + last move.

CORE LOOP
  1. Define what one cell means.
  2. Ask what last move created that cell.
  3. Write the intuitive recursive f(...).
  4. Memoize it so each state is solved once.
  5. Invert the dependencies into bottom-up fill order.

SHAPES
  dp[i]       prefix / segmentation
  dp[i][j]    two-prefix alignment, pattern alignment, merge-prefix grid
  dp[l][r]    interval / palindrome

TRANSLATION
  f(i) depends on smaller i       -> fill left to right
  f(i,j) depends on up/left/diag  -> fill top-left to bottom-right
  f(l,r) depends on shorter range -> fill by increasing length

DIFFS
  LCS -> substring: mismatch resets to 0
  LCS/Edit -> pattern: operators add transitions
  1-D DP -> segmentation: choose previous split k
  grid DP -> interleaving: moves guarded by target[i+j-1]
  interval strings -> pal table: fill by substring length
  min cuts -> pal table first, then prefix segmentation
```

---

## How this fits the series

Read this after [Dynamic Programming: Strings](dynamic-programming-strings.md). The strings note teaches one state shape deeply. This note teaches how to recognize when the state shape has changed.

The next durable notes should be separate deep dives:

- `dynamic-programming-string-pattern-matching.md`
- `dynamic-programming-string-segmentation.md`
- `dynamic-programming-interval-strings.md`
