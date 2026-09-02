# Dynamic Programming — Digit DP

Continues the series ([hub](dynamic-programming.md) · [bitmask](dynamic-programming-bitmask.md) · [tree](dynamic-programming-tree.md)). Digit DP answers *"how many integers in `[L, R]` have some **digit** property?"* when `R` is astronomically large (up to `10¹⁸`) so you cannot loop over the numbers. The trick: **build the number one digit at a time, most-significant first**, and memoize on the position plus whatever the property needs to remember.

![The digit DP family](assets/dynamic-programming-digit/digit-map.svg)

Two reductions set everything up:

1. **Range → prefix.** Counting in `[L, R]` is `solve(R) − solve(L−1)`, where `solve(N)` counts valid integers in `[0, N]`. So you only ever solve the one-sided "≤ N" problem.
2. **≤ N, digit by digit.** Write `N` as its digit string. Fill positions left to right; at each position you may place any digit `0..9`, except while the digits so far still match `N`'s, where the digit is capped by `N`'s digit there.

That cap is what the **`tight`** flag tracks:

![Each node: the prefix so far, which digits are still legal, and the three flags](assets/dynamic-programming-digit/digit-build.svg)

```text
tight = true  : the prefix so far EQUALS N's prefix, so this digit is capped at N[pos]
tight = false : the prefix is already strictly less than N, so this digit is free 0..9
```

The moment you place a digit **below** `N`'s digit, every later position is unconstrained (`tight` turns off and stays off) — and *those* are the states worth memoizing, because they no longer depend on `N` at all. A second flag, **`started`**, tracks whether we have placed a first non-zero digit yet, so leading zeros don't get mistaken for real digits.

> Go: `strconv.Itoa` turns `N` into its digit string. `const` flags `tight`/`started` are passed down the recursion; the memo table is keyed only on the *bound-independent* part of the state.

---

## Problem 1: Count integers ≤ N with all-distinct digits

> **Problem.** Count integers in `[1, N]` whose decimal digits are all different. ([Count Special Integers — LeetCode 2376](https://leetcode.com/problems/count-special-integers/).)
> **Example.** `N = 20` → `19` — every number in `[1, 20]` except `11`.

### Intuition

We build the number one digit at a time, left to right, and at each position the digits we're allowed to place depend on two things: which digits we've already used, and whether the digits so far still match `N`.

Think about how you'd count these by hand for `N = 537`, the number in the diagram above. Anything with fewer than three digits is automatically below the bound, so those only need distinct digits and nothing more. Three-digit numbers are where the bound starts to matter, but not everywhere. If the first digit is anything from `1` to `4`, the number is at most `499`, already below `N`, and the remaining two digits are free to be any distinct digits. Only when the first digit is exactly `5` do you still have to look at `N`, and now the second digit is capped at `3`. Put a `2` there and you drop below `N` and the last digit goes free; put a `3` and you are still pinned to the bound.

So at every position you are in one of exactly two situations. Either some earlier digit went strictly below `N`'s digit, in which case everything after it is unconstrained, or every digit so far has matched `N` exactly, in which case this position is capped by `N`'s digit. The move only goes one way: once you drop below, you stay below. That is a single boolean, `tight`.

Tracking which digits are used is the other half. A 10-bit mask handles it, where bit `j` set means digit `j` is taken. After placing `5` and `3` the mask is `0000101000`.

Leading zeros need care. Writing `40` into three slots gives `_ 4 0`, and that leading blank must not count as using the digit `0`, or the real `0` at the end would look like a repeat and `40` would be thrown away. The `started` flag records whether a first real digit has been placed. While it is false, putting a `0` in a slot just leaves that slot empty and doesn't touch the mask.

Filling the last position means one valid number has been completed, so the base case returns `1`, and summing over every legal digit at every position gives the answer.

### Step 1: backtracking

Write it as plain recursion first, with no cache anywhere. `f(pos, mask, tight, started)` returns how many valid numbers can be completed from position `pos` onward, and the body loops over every digit that position allows.

```go
func countSpecialNumbers(n int) int {
    s := strconv.Itoa(n)
    m := len(s)
    var f func(pos, mask int, tight, started bool) int
    f = func(pos, mask int, tight, started bool) int {
        if pos == m {
            if started {
                return 1 // one complete number
            }
            return 0 // never started = the number 0, not in [1,N]
        }
        up := 9
        if tight {
            up = int(s[pos] - '0') // still matching N: cannot exceed its digit here
        }
        res := 0
        for d := 0; d <= up; d++ {
            if !started && d == 0 {
                res += f(pos+1, mask, false, false) // leading zero: slot stays empty
            } else if started && mask&(1<<d) != 0 {
                continue // digit d already used -> not distinct
            } else {
                res += f(pos+1, mask|(1<<d), tight && d == up, true)
            }
        }
        return res
    }
    return f(0, 0, true, false)
}
```

This already returns the right answer. What it also does is recount the same thing repeatedly. The prefixes `25` and `52` both arrive at position 2 with mask `{2,5}`, `tight` false and `started` true, so everything below them is identical, and the recursion walks both subtrees in full. Every ordering of the same digit set repeats the same counting.

### Step 2: add memoization

Count the situations instead of the paths. `pos` takes `len(N)` values and `mask` takes `2¹⁰`, so there are at most `len(N) × 1024` distinct ones no matter how many paths reach them. Store each answer the first time it is computed.

The one restriction is `tight`. While tight, the digit range at this position comes from `N`'s own digits, so the count is specific to this bound and this path. Writing it under the key `(pos, mask)` would later hand that number to a free state sitting at the same position with the same mask, which has strictly more digits available and a larger answer. So only read and write the cache when `tight` is false. `started` doesn't need to be part of the key, because `mask == 0` exactly when `!started`.

That is two additions to the identical function — the table, and a read and a write wrapped around the body:

```go
func countSpecialNumbers(n int) int {
    s := strconv.Itoa(n)
    m := len(s)
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, 1<<10)
        for j := range dp[i] {
            dp[i][j] = -1
        }
    }
    var f func(pos, mask int, tight, started bool) int
    f = func(pos, mask int, tight, started bool) int {
        if pos == m {
            if started {
                return 1 // a complete, non-empty number
            }
            return 0 // never started = the number 0, not in [1,N]
        }
        if !tight && dp[pos][mask] != -1 { // memo only the bound-INDEPENDENT states
            return dp[pos][mask]
        }
        up := 9
        if tight {
            up = int(s[pos] - '0') // still matching N: cannot exceed its digit here
        }
        res := 0
        for d := 0; d <= up; d++ {
            if !started && d == 0 {
                res += f(pos+1, mask, false, false) // still leading zeros
            } else if started && mask&(1<<d) != 0 {
                continue // digit d already used -> not distinct
            } else {
                res += f(pos+1, mask|(1<<d), tight && d == up, true)
            }
        }
        if !tight {
            dp[pos][mask] = res // safe to cache: independent of N below here
        }
        return res
    }
    return f(0, 0, true, false)
}
```

`O(len(N) · 2¹⁰ · 10)` time. The recursion, the flags and the digit loop are unchanged from step 1; only the table and the two lines guarded by `!tight` are new.

---

## Problem 2: Numbers ≤ N from a given digit set

> **Problem.** Given a set of allowed digits (e.g. `{1,3,5,7}`) and `N`, count positive integers ≤ `N` whose every digit is in the set; the same digit may repeat. ([Numbers At Most N Given Digit Set — LeetCode 902](https://leetcode.com/problems/numbers-at-most-n-given-digit-set/).)
> **Example.** `digits = {1,3,5,7}`, `N = 100` → `20` — the 4 one-digit and 16 two-digit numbers formed from the set.

No `mask` is needed (repeats are fine), so the memo is just `(pos)` — but this problem showcases the **`started` / leading-zero** mechanic cleanly. A number with *fewer* digits than `N` is modelled as one that spends its first positions "not started" (conceptually a leading zero), then begins.

```go
func atMostNGivenDigitSet(digits []string, n int) int {
    s := strconv.Itoa(n)
    m := len(s)
    dp := make([]int, m)
    for i := range dp {
        dp[i] = -1
    }
    var f func(pos int, tight, started bool) int
    f = func(pos int, tight, started bool) int {
        if pos == m {
            if started {
                return 1
            }
            return 0
        }
        if !tight && started && dp[pos] != -1 {
            return dp[pos]
        }
        res := 0
        if !started {
            res += f(pos+1, false, false) // leave this slot empty -> a shorter number
        }
        var up byte = '9'
        if tight {
            up = s[pos]
        }
        for _, ds := range digits {
            d := ds[0]
            if d > up {
                break // digits are sorted; the rest only get bigger
            }
            res += f(pos+1, tight && d == up, true) // place an allowed digit
        }
        if !tight && started {
            dp[pos] = res
        }
        return res
    }
    return f(0, true, false)
}
```

The `if !started` branch is what generates all the shorter-length numbers in one stroke: staying "not started" through the first `k` positions and then beginning yields every number with `m − k` digits. The `break` exploits the sorted digit set — once a candidate exceeds the cap, so does every later one.

---

## Problem 3: A property carried in the state — no two consecutive ones

> **Problem.** Count integers in `[0, N]` whose **binary** representation has no two adjacent `1`s. ([Non-negative Integers without Consecutive Ones — LeetCode 600](https://leetcode.com/problems/non-negative-integers-without-consecutive-ones/).)
> **Example.** `N = 5` → `5` — `0, 1, 2, 4, 5` qualify; `3 = 11₂` is excluded.

Same skeleton, different alphabet (base 2) and a different memory: the state carries the **previous digit** so the transition can forbid `1` after `1`. This is the general digit-DP shape — `(pos, prev, tight)` — and shows that "what to remember" is the only per-problem creativity:

```go
func findIntegers(n int) int {
    bitsArr := []int{}
    for i := 30; i >= 0; i-- {
        bitsArr = append(bitsArr, (n>>i)&1) // MSB-first binary digits of N
    }
    m := len(bitsArr)
    dp := make([][2]int, m)
    for i := range dp {
        dp[i] = [2]int{-1, -1}
    }
    var f func(pos, prev int, tight bool) int
    f = func(pos, prev int, tight bool) int {
        if pos == m {
            return 1 // every full bit-string we reached here is valid
        }
        if !tight && dp[pos][prev] != -1 {
            return dp[pos][prev]
        }
        up := 1
        if tight {
            up = bitsArr[pos]
        }
        res := 0
        for d := 0; d <= up; d++ {
            if d == 1 && prev == 1 {
                continue // two adjacent ones -> illegal
            }
            res += f(pos+1, d, tight && d == up)
        }
        if !tight {
            dp[pos][prev] = res
        }
        return res
    }
    return f(0, 0, true)
}
```

(Leading zeros are harmless here — a leading `0` keeps `prev = 0` and counts the number `0` itself, which the problem wants — so no `started` flag is needed.) [Number of Digit One — LeetCode 233](https://leetcode.com/problems/number-of-digit-one/) is the same machinery with the state carrying a *running count* of ones instead of a boolean predicate.

---

## The translation checklist for digit DP

Digit DP *is* memoized recursion — the "tabulation" is rarely written as an explicit loop because the `tight`/`started` flags make iterative order fiddly, so top-down with a cache is the idiomatic form. The index inversion still applies in spirit: positions are processed **left to right (MSB → LSB)**, the base case is the **end of the string**, and only the **bound-free** sub-states get cached:

![Digit DP translation: positions go MSB→LSB, cache only the !tight states](assets/dynamic-programming-digit/digit-index-inversion.svg)

```text
Array DP                          Digit DP
  dp[i]                    ->      f(pos, extra, tight, started)
  base dp[0]              ->       base: pos == len(N)  (whole number placed)
  index i: 0 -> n          ->      position MSB -> LSB
  full table cached       ->       cache ONLY when !tight (bound-independent)
  answer dp[n]            ->       solve(R) - solve(L-1)   for a range [L,R]
```

The range reduction deserves repeating because it is half of most digit-DP problems: `count(L, R) = solve(R) − solve(L−1)`. Write `solve(N) = count in [0, N]` once; subtract to get any window.

---

## Recall card — digit DP

```text
WHEN       count integers in [L,R] with a DIGIT property, R huge (no loop)

RANGE      count(L,R) = solve(R) - solve(L-1)   ;  solve(N) = count in [0,N]

BUILD      N -> digit string ; fill positions MSB -> LSB
STATE      f(pos, extra, tight, started)
  tight    prefix == N's prefix -> next digit capped at N[pos]; else free 0..9
           placing a digit < cap turns tight OFF for good
  started  have we placed a first non-zero digit? (handles leading zeros /
           shorter-length numbers); skip if 0 is a valid standalone answer
  extra    the per-problem memory: used-digit mask | previous digit |
           running count | remainder ...

MEMO       cache ONLY the !tight states — tight states depend on N's digits
           key = (pos, extra) [+ started when 0-vs-leading-zero matters]

EXAMPLES   distinct digits (2376) -> extra = 10-bit used mask
           given digit set (902)  -> no extra; showcases started / shorter nums
           no consecutive ones (600) -> base 2, extra = previous bit
           count of digit one (233)  -> extra = running count of ones
```

---

## What's next

That rounds out the advanced trio (bitmask · tree · digit) layered on top of the core series. Back to the [hub](dynamic-programming.md) for the full map — every note re-skinned the same `recursion → memo → tabulation` pipeline; only the **shape of the state** changed: an index, two indices, a subset, a tree node, or a half-built number.
