# Dynamic Programming — Digit DP

Continues the series ([hub](dynamic-programming.md) · [bitmask](dynamic-programming-bitmask.md) · [tree](dynamic-programming-tree.md)). Digit DP answers *"how many integers in `[L, R]` have some **digit** property?"* when `R` is astronomically large (up to `10¹⁸`) so you cannot loop over the numbers. The trick: **build the number one digit at a time, most-significant first**, and memoize on the position plus whatever the property needs to remember.

![The digit DP family](assets/dynamic-programming-digit/digit-map.svg)

Two reductions set everything up:

1. **Range → prefix.** Counting in `[L, R]` is `solve(R) − solve(L−1)`, where `solve(N)` counts valid integers in `[0, N]`. So you only ever solve the one-sided "≤ N" problem.
2. **≤ N, digit by digit.** Write `N` as its digit string. Fill positions left to right; at each position you may place any digit `0..9`, **except** while you are still "hugging" `N`'s prefix, where the digit is capped by `N`'s digit there.

That hugging is the heart of digit DP — the **`tight`** flag:

![Building MSB-first: `tight` hugs the bound until a smaller digit frees you](assets/dynamic-programming-digit/digit-build.svg)

```text
tight = true  : the prefix so far EQUALS N's prefix, so this digit is capped at N[pos]
tight = false : the prefix is already strictly less than N, so this digit is free 0..9
```

The moment you place a digit **below** `N`'s digit, every later position is unconstrained (`tight` turns off and stays off) — and *those* are the states worth memoizing, because they no longer depend on `N` at all. A second flag, **`started`**, tracks whether we have placed a first non-zero digit yet, so leading zeros don't get mistaken for real digits.

> Go: `strconv.Itoa` turns `N` into its digit string. `const` flags `tight`/`started` are passed down the recursion; the memo table is keyed only on the *bound-independent* part of the state.

---

## Problem 1: Count integers ≤ N with all-distinct digits

> **Problem.** Count integers in `[1, N]` whose decimal digits are all different. ([Count Special Integers — LeetCode 2376](https://leetcode.com/problems/count-special-integers/).)

The property "all digits distinct" needs to remember **which digits are already used** — a 10-bit `mask` (the [bitmask](dynamic-programming-bitmask.md) idea, reused as a sub-state). The full state is `(pos, mask, tight, started)`.

1. **State.** `f(pos, mask, tight, started)` = how many ways to fill positions `pos … end`.
2. **Choice.** Which digit `d` to place at `pos` (capped by `tight`, screened against `mask`).
3. **Combine.** It's a *count*, so **sum** over all legal `d`.

```text
f(pos, mask, tight, started):
  if pos == len(N): return 1 if started else 0   (a fully-zero string is the number 0)
  for d in 0 .. (N[pos] if tight else 9):
     if !started and d == 0:  stay in leading zeros -> f(pos+1, mask, false, false)
     elif started and d already in mask:  skip (would repeat)
     else: place d -> f(pos+1, mask | 1<<d, tight && d==cap, true)
base of the sum: 0
```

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
            up = int(s[pos] - '0') // hugging N: cannot exceed its digit here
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

`O(len(N) · 2¹⁰ · 10)` time. **The one subtlety that trips everyone up: you may cache a state only when `tight` is `false`.** While `tight`, the reachable digits depend on `N`'s specific digits, so two different bounds would share a poisoned cache entry. Once `tight` is off, the count from here is a pure function of `(pos, mask)` — cache away. (`started` need not be a key here because `mask == 0` exactly when `!started`.)

---

## Problem 2: Numbers ≤ N from a given digit set

> **Problem.** Given a set of allowed digits (e.g. `{1,3,5,7}`) and `N`, count positive integers ≤ `N` whose every digit is in the set; the same digit may repeat. ([Numbers At Most N Given Digit Set — LeetCode 902](https://leetcode.com/problems/numbers-at-most-n-given-digit-set/).)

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
