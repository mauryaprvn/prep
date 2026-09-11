# Decision Archaeology: Partition DP (Interval & Front)

Companion to `dynamic-programming-partition.md`. That note builds the two partition shapes up one variation at a time — closed interval to open interval, minimize to maximize, reasoning about the split to reasoning about the last action, two recursive children to one. This note plays the candidate arriving at each of those variations: the version that looks like a defensible reading of "split the range and recurse," the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, and `decision-archaeology-priority-queue.md`; same shared catalog in `pitfall-patterns.md`.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which partition-DP variation from `dynamic-programming-partition.md` it uses (closed interval, open interval, or front partition).
2. Play the candidate — write the version that looks like the most natural reading of the recurrence, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — The Table's Fill Order Is Not A Style Convention

### Matrix Chain Multiplication ([LC after Wikipedia's classic formulation](https://en.wikipedia.org/wiki/Matrix_chain_multiplication))

`f(i,j)` = min cost to multiply `A_i…A_j`, closed interval, split at `k ∈ [i, j-1]`: `f(i,j) = min over k of f(i,k) + f(k+1,j) + p[i-1]·p[k]·p[j]`.

**Attempt — translate the recursion to a table by filling `i` ascending, `j` ascending, because that's how every earlier DP in this series filled its table.** Frog Jump, House Robber, LIS: all of them advance an index forward and read backward from it. Nothing about "translate memo to table" seems to call for anything else, so the instinct is to keep the habit — `i` from `1` to `n-1`, and for each `i`, `j` from `i` to `n-1`.

```go
// WRONG: i ascending, j ascending — matches every earlier 1-D fill in this series
for i := 1; i < n; i++ {
    for j := i; j < n; j++ {
        if i == j {
            dp[i][j] = 0
            continue
        }
        dp[i][j] = math.MaxInt
        for k := i; k < j; k++ {
            dp[i][j] = min(dp[i][j], dp[i][k]+dp[k+1][j]+p[i-1]*p[k]*p[j])
        }
    }
}
return dp[1][n-1]
```

Counterexample (verified): `p = [19, 3, 9, 4]` (three matrices, `19×3`, `3×9`, `9×4`). Trace, in the order this loop actually visits cells: `dp[1][1]=0` (base). `dp[1][2]`: only split `k=1`, reads `dp[1][1]=0` and `dp[2][2]` — **not yet computed, row `i=2` hasn't run** — which the zero-initialized table hands back as `0`; this happens to be `dp[2][2]`'s true value too (every diagonal is `0`), so `dp[1][2] = 0+0+19·3·9 = 513`, correct by coincidence. `dp[1][3]`: split `k=1` reads `dp[1][1]=0` and `dp[2][3]` — again row `2` hasn't run, so this reads `0`, but `dp[2][3]`'s *true* value (cost of multiplying `A_2·A_3`) is `108`, not `0` — giving a phantom-cheap candidate `0+0+19·3·4 = 228`. Split `k=2` reads the correctly-computed `dp[1][2]=513` and the (coincidentally correct) `dp[3][3]=0`, giving `513+0+19·9·4 = 1197`. `min(228, 1197) = 228` — the loop commits to `dp[1][3]=228` here. Only afterward does row `i=2` run and fill `dp[2][3]=108` for real, too late to matter. Final answer: `228`. The true answer, computed by filling in increasing length (or `i` descending), is `336`: with `dp[2][3]` correctly finalized at `108` before `dp[1][3]` reads it, `k=1`'s honest cost is `0 + 108 + 228 = 336`, still less than `k=2`'s `1197` and still the right split — the fill-order bug didn't pick the wrong split, it picked the right split with the wrong, artificially cheap price tag.

**Why it fails:** `dp[i][j]` reads `dp[k+1][j]` for every `k` in `[i, j-1]`, and `k+1` ranges over `[i+1, j]` — strictly below row `i`, in every case except the diagonal (`k+1 = j`). Filling `i` ascending processes row `i` before any row below it, so every non-diagonal read of `dp[k+1][j]` hits a cell that's still sitting at its zero-initialized default — which is silently indistinguishable from a legitimate answer, because `0` is also what a *finished* cell can hold in other DPs, and here it happens to equal every diagonal's real value too. Small chains (two matrices) never expose this, because their only "below-row" read is the diagonal, which is harmless; it took a genuine three-matrix chain, where `dp[1][3]` reads a real, non-trivial `dp[2][3]`, to surface it.

**What survives — reverse `i`, or equivalently fill by increasing length** (the tutorial's own fix): either guarantees every `dp[k+1][j]` a cell reads has already been finalized, because it sits in a row strictly below the current one (i-descending) or spans a strictly shorter interval (length order) — both of which the fill order has already passed.

```go
for i := n - 1; i >= 1; i-- {        // rows bottom-up: everything "below" is already done
    for j := i; j <= n-1; j++ {      // columns left-to-right: everything "left" is already done
        ...
    }
}
```

**Patterns surfaced:** P42 (second sighting — the earlier instance was a 1-D recurrence reading `f(i+1)` while the table filled forward; this one is the same shape one dimension up: a 2-D interval recurrence whose fill order has to be derived from which row and column its own splits read, not inherited from the ascending-index habit every prior 1-D and 2-D DP in the series happened to use). The masking detail is worth naming on its own: the bug is invisible on any interval short enough to only ever consult diagonal cells, because a zero-initialized placeholder and a genuine base case are the same value — the tell only fires once a table needs to read a real, non-base subproblem before it's been computed.

---

## Beat 2 — A Sentinel Can Be Structurally Absent, Not Just Wrong-Valued

### Min Cost to Cut a Stick ([LC 1547](https://leetcode.com/problems/minimum-cost-to-cut-a-stick/))

Open interval: pad `cuts` with the stick's two physical ends `0` and `L`, sort, and `f(i,j) = min over k in (i,j) of f(i,k) + f(k,j) + (c[j]-c[i])`.

**Attempt — skip the sentinel padding, because the walls should be "wherever a cut can happen," and only the given `cuts` array says where that is.** The problem hands you a list of cut positions; treating that list as the whole domain the recursion needs to know about reads as the literal, no-extra-invention translation of the input.

```go
// WRONG: no sentinels — the walls are only the given cut positions, not the stick's own ends
c := append([]int{}, cuts...)
sort.Ints(c)
m := len(c)
// same triangular fill as the accepted solution, unmodified
```

Counterexample (verified): `stickLen = 7`, `cuts = [1, 3, 4, 5]`. Without sentinels, `c = [1,3,4,5]`, and the recursion's outermost walls become the two *given* cuts closest to the ends — `1` and `5` — not the stick's real ends `0` and `7`. Tracing the small triangle this produces: `dp[0][2]` (walls `1,4`, gap containing `3`) `= (4-1) = 3`. `dp[1][3]` (walls `3,5`, gap containing `4`) `= (5-3) = 2`. `dp[0][3]` (walls `1,5`, gap containing `3,4`): split at `3`: `dp[0][1] + dp[1][3] + (5-1) = 0+2+4 = 6`; split at `4`: `dp[0][2] + dp[2][3] + (5-1) = 3+0+4 = 7`; `min = 6`. Final answer: `6`. The true answer (with sentinels `c=[0,1,3,4,5,7]`) is `16`.

**Why it fails:** this isn't a wrong-valued sentinel, it's a *missing* one — and the effect is worse than "off by the length of the two edge pieces." Every join cost in this recurrence is `c[j]-c[i]`, "the current length of whatever's being cut" — and without the sentinels, `c[i]` and `c[j]` are never the stick's true physical ends, so *every* cost computed anywhere in the recursion, not just at the top level, is priced against the wrong span. The outermost cut, which should cost `7` (the true full stick length, the most expensive cut there is), gets priced at `c[3]-c[0] = 5-1 = 4` instead — the algorithm runs to completion, returns a plausible-looking integer, and nothing about it signals that two entire segments of the physical stick were never in scope at all.

**What survives:** pad with `0` and `L`, sort, then the identical triangular recursion — no other change needed, because the recursion never cared about "which values are cuts vs. ends," only about "which values are walls that a `c[j]-c[i]` cost gets measured against."

**Patterns surfaced:** P30 (third sighting — the first two instances were a stack and a running frontier variable that needed *some* placeholder to fold the very first operation into, or crash/misbehave without one; this one confirms the same shape purely as a silent truncation, no crash at all, because a valid-looking triangular DP still runs to completion over a domain quietly missing its own two endpoints).

---

## Beat 3 — Decoupling A Range Requires Reasoning About Its Last Action, Not Its First

### Burst Balloons ([LC 312](https://leetcode.com/problems/burst-balloons/))

Open interval, but the join cost is on `k`, not `i`/`j`: `f(i,j) = max over k in (i,j) of f(i,k) + f(k,j) + a[i]·a[k]·a[j]`, reasoning about the **last** balloon to burst inside `(i,j)`.

**Attempt — reason about the first balloon to burst instead, since "which do I do first" is the natural way to narrate any sequence of actions, and price it with its own original array neighbors.** If `k` bursts first, nothing else in the range has happened yet, so `k`'s neighbors are still whatever they were in the original array — `a[k-1]` and `a[k+1]` — which reads as an even *more* grounded cost than the accepted solution's `a[i]` and `a[j]`, since it's using `k`'s actual physical neighbors instead of the range's distant walls.

```go
// WRONG: k bursts first, priced with its own original neighbors, then the two sides
// are recursed on independently
for k := i + 1; k < j; k++ {
    cost := a[k-1] * a[k] * a[k+1]
    best = max(best, f(i, k)+f(k, j)+cost)
}
```

Counterexample (verified): `nums = [3, 1, 5]`, padded `a = [1,3,1,5,1]`. This recursion reports `23`; the true maximum (confirmed by the accepted last-to-burst recursion) is `35`, reached by bursting the middle `1` first (`3·1·5=15`), then the `3` — whose neighbors are now `1` and `5`, since the `1` between them is gone (`1·3·5=15`) — then the `5` last (`1·5·1=5`), totalling `15+15+5=35`. The wrong recursion's own top-level trace: `k=2` (burst the `1` first, cost `a[1]·a[2]·a[3]=3·1·5=15`) plus `f(0,2)` and `f(2,4)` solved independently — and `f(0,2)` is where it breaks. `f(0,2)` is supposed to mean "burst whatever's strictly between wall `0` and wall `2`," which is just the balloon `3` at index `1` — but by the time balloon `3` actually bursts, balloon `1` (index `2`) is **already gone**, having been chosen to burst first at the top level. `3`'s true neighbors at that point are `a[0]=1` and `a[3]=5` (the gap left by the missing `1` closed up), giving a true cost of `1·3·5=15` — but `f(0,2)`'s own recursion, working only from the original array, prices it as `a[0]·a[1]·a[2] = 1·3·1 = 3`, using the vanished index `2` as if it were still a physical wall. `f(0,2)=3` (wrong; should contribute `15`) plus `f(2,4)=5` plus the top-level `15` gives `23`.

**Why it fails:** splitting a range at `k` only produces two *independent* subproblems if `k`'s presence as a boundary is guaranteed to hold for the entire time both subproblems are being solved. Choosing `k` to burst **last** guarantees exactly that — nothing else in `(i,j)` has burst yet by definition, so `i` and `j` (or `k` itself, from either side) stay put as real, unburst neighbors throughout the whole recursion. Choosing `k` to burst **first** guarantees the opposite: the instant `k` is gone, its former neighbors are adjacent to each other, and a later burst on one side can now interact with something across what used to be `k`'s position — the two "independent" halves were never actually independent, they were coupled through the very gap the first-burst framing created.

**Patterns surfaced:** P45 (new — reasoning about the first event of a coupled process, when only the last event's boundary is provably fixed; see `pitfall-patterns.md`).

---

## Beat 4 — A Sentinel's Value Must Cancel The Recurrence's Own Arithmetic, Not Just Read As Zero

### Palindrome Partitioning II ([LC 132](https://leetcode.com/problems/palindrome-partitioning-ii/))

Front partition: `cuts[i] = min over k of cuts[k] + 1` whenever `s[k..i-1]` is a palindrome, seeded with `cuts[0] = -1` so a whole-prefix palindrome resolves to `0` cuts.

**Attempt — seed `cuts[0] = 0` instead, because "the empty prefix needs zero cuts" is the literal, plain-English base case, and `0` is exactly what that sentence says.** It reads as the more honest sentinel: an empty prefix genuinely has had zero cuts made in it, so why would the code claim otherwise with a negative number?

```go
// WRONG: cuts[0] = 0 — reads correctly as "zero cuts in an empty prefix"
cuts := make([]int, n+1)
cuts[0] = 0
for i := 1; i <= n; i++ {
    cuts[i] = i - 1
    for k := 0; k < i; k++ {
        if pal[k][i-1] {
            cuts[i] = min(cuts[i], cuts[k]+1)
        }
    }
}
```

Counterexample (verified): `s = "aaa"` (already one palindrome, needs `0` cuts). With `cuts[0]=0`: at `i=3`, `k=0` sees `pal[0][2]` true (the whole string is a palindrome), so `cuts[3] = min(2, cuts[0]+1) = min(2, 1) = 1`. Reported answer: `1`. True answer: `0`. The error isn't confined to that one case, either — it propagates forward: `s = "aab"` reports `2` instead of the true `1`, because `cuts[2]` (covering the already-palindromic prefix `"aa"`) gets inflated to `1` instead of `0` by the exact same mechanism, and `cuts[3]` then builds on that inflated value.

**Why it fails:** a sentinel isn't judged by how it reads in English, it's judged by whether it's the actual identity element for the arithmetic the recurrence performs against it. The recurrence always adds exactly `+1` before comparing, so the value that correctly represents "zero cuts, by the time the `+1` is applied" is `-1`, not `0` — `0` reads as an honest empty base case in isolation, but it silently promises the recurrence one cut more than the truth the instant that base case is actually used inside a `+1`. Non-overlapping Intervals' `end := math.MinInt` (vs. the tempting `0`) is the identical shape from the other tutorial series: both sentinels *look* like the right kind of "nothing yet," and only one of the two actually cancels correctly against the specific operation — `+1` here, `>=` there — it feeds.

**What survives:** `cuts[0] = -1`. Every other line is unchanged; the only fix is picking the sentinel value that makes "the whole prefix is one palindrome, zero real cuts" come out to `0` once the recurrence's own `+1` is applied to it, not the value that sounds like zero on its own.

**Patterns surfaced:** P46 (new — a sentinel's specific value must satisfy the recurrence's own arithmetic identity, not just read as "nothing has happened yet"; a genuinely different shape from P30's *presence*-or-crash version of a missing sentinel, since here the sentinel is present the whole time, just holding the wrong number; see `pitfall-patterns.md`, which also cites Non-overlapping Intervals' `math.MinInt` as the confirming second instance).
