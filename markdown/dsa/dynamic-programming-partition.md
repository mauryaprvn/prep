# Dynamic Programming — Partition DP / MCM

Continues the series ([hub](dynamic-programming.md) · [strings](dynamic-programming-strings.md) · [LIS](dynamic-programming-lis.md)). Partition DP answers problems of the form *"chop this sequence into pieces optimally."* The whole family rests on one idea: **pick a split point `k` that makes the two sides independent**, then recurse on each side.

![The partition DP family](assets/dynamic-programming-partition/partition-map.svg)

There are two state shapes, and recognising which you need is most of the battle:

![Front partition vs interval partition](assets/dynamic-programming-partition/partition-front-vs-interval.svg)

- **Interval partition** `f(i, j)` — split a *range* `[i..j]` at an interior `k` into `[i..k]` and `[k+1..j]`. 2-D, triangular, filled by length. (MCM, Burst Balloons, Cut a Stick.)
- **Front partition** `f(i)` — split the *last chunk* off a prefix `[0..i]`. 1-D, filled left to right. (Palindrome Partitioning II, Max-Sum Partition; also Word Break / Decode Ways from the [string-state-shape note](dynamic-programming-string-state-shape.md).)

> Go 1.21+ has builtin `min`/`max`. `const INF = 1 << 60`. The stick variant uses `import "sort"`.

---

## Problem 1: Matrix Chain Multiplication

> **Problem.** Matrices `A₁…A_{n-1}`, where `Aᵢ` has dimensions `p[i-1] × p[i]`. Matrix multiplication is associative, so the *result* is fixed but the *cost* depends on the parenthesization. Find the minimum number of scalar multiplications.

This is the archetypal interval partition. The split `k` is the **outermost multiplication**: first reduce `A_i…A_k` to a single matrix and `A_{k+1}…A_j` to a single matrix, then multiply those two results together.

**Where does the join cost `p[i-1] · p[k] · p[j]` come from?** Two facts, and neither is arbitrary:

![Telescoping dimensions and the cost of one multiplication](assets/dynamic-programming-partition/matrix-mult-cost.svg)

1. **The two halves have predictable shapes — the inner dimensions telescope.** `A_t` is `p[t-1] × p[t]`, so a chain `A_i…A_k` is `(p[i-1]×p[i])(p[i]×p[i+1])…(p[k-1]×p[k])`. Every *touching* inner dimension cancels (the `p[i]`, …, `p[k-1]`), leaving only the two outer dimensions: `A_i…A_k` collapses to a `p[i-1] × p[k]` matrix, and likewise `A_{k+1}…A_j` to a `p[k] × p[j]` matrix. The shared `p[k]` is exactly the boundary the split created.
2. **Multiplying an `(a × b)` matrix by a `(b × c)` matrix costs `a · b · c` scalar multiplications.** The product is `a × c`, so it has `a · c` entries, and *each* entry is the dot product of one length-`b` row with one length-`b` column — `b` multiplies apiece. Total = `a · c · b`. Substituting `a = p[i-1]`, `b = p[k]`, `c = p[j]` gives `p[i-1] · p[k] · p[j]`.

So `f(i,k)` and `f(k+1,j)` pay for collapsing each half optimally, and the `+ p[i-1]·p[k]·p[j]` pays *once* for the final multiply that joins them. The two outer dimensions `p[i-1]`, `p[j]` are fixed by the range; only the shared `p[k]` depends on where you split — which is precisely why different `k` give different costs and the `min` has something to choose between.

![Interval split at k](assets/dynamic-programming-partition/interval-split.svg)

1. **State.** `f(i, j)` = min cost to multiply `A_i…A_j`.
2. **Choice.** Pick the last split `k ∈ [i, j-1]`.
3. **Combine.** `f(i,k) + f(k+1,j) + p[i-1]·p[k]·p[j]`, take the **min**.

```text
f(i, j) = min over k in [i, j-1] of  f(i,k) + f(k+1,j) + p[i-1]·p[k]·p[j]
base: f(i, i) = 0   (a single matrix needs no multiplication)
```

### Step 1 — Recursion

```go
func mcm(p []int) int {
    n := len(p)
    var f func(i, j int) int
    f = func(i, j int) int {
        if i == j {
            return 0
        }
        best := INF
        for k := i; k < j; k++ {
            best = min(best, f(i, k)+f(k+1, j)+p[i-1]*p[k]*p[j])
        }
        return best
    }
    return f(1, n-1)
}
```

### Step 2 — Memoization

Cache on the interval `(i, j)`; it's an `O(n²)` table, each cell costing `O(n)` for the `k` scan → `O(n³)` overall.

```go
func mcm(p []int) int {
    n := len(p)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, n)
        for j := range dp[i] {
            dp[i][j] = -1
        }
    }
    var f func(i, j int) int
    f = func(i, j int) int {
        if i == j {
            return 0
        }
        if dp[i][j] != -1 {
            return dp[i][j]
        }
        best := INF
        for k := i; k < j; k++ {
            best = min(best, f(i, k)+f(k+1, j)+p[i-1]*p[k]*p[j])
        }
        dp[i][j] = best
        return best
    }
    return f(1, n-1)
}
```

### Step 3 — Tabulation (translate the memo — fill by length)

The translation is the same move as every other note: the memo **expands** a range downward into shorter sub-ranges, so the table **builds up** from the shortest ranges first. For a linear DP that flip was "loop `0→n` instead of recursing `n→0`"; for interval DP the loop variable is the interval **length**.

![Interval-DP index inversion: recursion shrinks ranges, tabulation grows length](assets/dynamic-programming-partition/interval-index-inversion.svg)

`f(i, j)` reads `f(i, k)` (same row, to the left) and `f(k+1, j)` (same column, below) — **both shorter intervals**. So the table must fill short intervals before long ones. Call the variable that orders a bottom-up fill the **clock**: it is whatever has to *increase* so that every cell's dependencies are already done by the time you reach it. In a linear DP the clock is the index `i` (fill `0 → n`); in interval DP the clock is the interval **length** (fill `1 → n`), because a cell never depends on a *longer* interval, only shorter ones. So the table fills diagonal by diagonal, in order of increasing length.

![Interval DP fills by increasing length](assets/dynamic-programming-partition/interval-fill-order.svg)

```go
func mcm(p []int) int {
    n := len(p)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    // closed interval [i..j]: length = number of matrices = j-i+1; one matrix (length 1) is the base
    for length := 2; length <= n-1; length++ {
        for i := 1; i+length-1 <= n-1; i++ {
            j := i + length - 1 // closed: i and j are real matrices, so the -1
            dp[i][j] = INF
            for k := i; k < j; k++ {
                dp[i][j] = min(dp[i][j], dp[i][k]+dp[k+1][j]+p[i-1]*p[k]*p[j])
            }
        }
    }
    return dp[1][n-1]
}
```

`O(n³)` time, `O(n²)` space. Every interval partition problem below is this skeleton with a different join cost.

### Two interval conventions — closed vs open (read this before Problems 2 and 3)

The next two problems look like MCM but the loop bounds shift by one (`j = i + length` with no `−1`, and `k` starts at `i+1` instead of `i`). That is **not** a different algorithm — it is a different *picture* of what `i` and `j` are:

![Closed interval versus open interval](assets/dynamic-programming-partition/closed-vs-open-interval.svg)

- **Closed interval `[i..j]` (MCM).** `i` and `j` are **real elements** of the range. `length` counts the cells, `length = j − i + 1`, so `j = i + length − 1`. The split `k` can be `i` itself (`k ∈ [i, j−1]`). The base is a *single* element: `f(i,i) = 0`.
- **Open interval `(i..j)` (Cut a Stick, Burst Balloons).** `i` and `j` are **fixed walls** that stay put — you only ever process what lies *strictly between* them. `length` is the **gap** between the walls, `length = j − i`, so `j = i + length` (no `−1`). The thing you pick is strictly inside: `k ∈ (i, j)`, i.e. `k` starts at `i+1`. The base is *adjacent* walls with nothing between them: `f(i, i+1) = 0`.

So when you saw "length starts at 2" in both but the indexing felt off-by-one, this is why: **`length = 1` is a single cell on the closed side, but an empty gap (two touching walls) on the open side.** Same triangular fill, same "clock = length"; only the meaning of the endpoints changed. Pick the convention that makes the **join cost** easy to write — MCM wants the two halves to *be* matrices (closed), while Cut a Stick and Burst Balloons want `i` and `j` to be untouched boundaries whose values feed the cost (open).

---

## Problem 2: Min Cost to Cut a Stick

> **Problem.** A stick of length `L` with required `cuts` positions. Each cut costs the **current length** of the piece being cut. Cutting order is free; minimize total cost. ([LeetCode 1547](https://leetcode.com/problems/minimum-cost-to-cut-a-stick/).)

**The reframe:** add sentinels `0` and `L` to the cuts and sort them. Now `f(i, j)` = min cost to make all cuts strictly between positions `c[i]` and `c[j]`. Whichever cut `k` you make **first** in that piece costs `c[j] - c[i]` (the whole current length), and splits the work into `[i..k]` and `[k..j]`.

```text
f(i, j) = min over k in (i, j) of  f(i,k) + f(k,j) + (c[j] - c[i])
base: adjacent sentinels (no cut between them) cost 0
```

```go
func minCostCutStick(stickLen int, cuts []int) int {
    c := append([]int{0}, cuts...)
    c = append(c, stickLen)
    sort.Ints(c)
    m := len(c)
    dp := make([][]int, m)
    for i := range dp {
        dp[i] = make([]int, m)
    }
    // open interval (i..j): length = gap j-i between fixed walls; adjacent walls (length 1) are the base
    for length := 2; length < m; length++ {
        for i := 0; i+length < m; i++ {
            j := i + length // open: c[i], c[j] are walls, so no -1
            dp[i][j] = INF
            for k := i + 1; k < j; k++ { // k strictly inside (i, j)
                dp[i][j] = min(dp[i][j], dp[i][k]+dp[k][j]+(c[j]-c[i]))
            }
        }
    }
    return dp[0][m-1]
}
```

Same triangular fill; the only new idea is **adding boundary sentinels** so the join cost is well defined.

---

## Problem 3: Burst Balloons

> **Problem.** Bursting balloon `i` earns `nums[i-1] · nums[i] · nums[i+1]` (treating out-of-range as `1`). After it bursts, its neighbours become adjacent. Maximize total coins. ([LeetCode 312](https://leetcode.com/problems/burst-balloons/).)

The naive instinct — *"which balloon do I burst first?"* — fails, because bursting changes the neighbours of everything else, so the two sides are **coupled**. The fix is to ask **which balloon bursts *last*** in a range:

![Reason about the last balloon, not the first](assets/dynamic-programming-partition/burst-balloons-last.svg)

If `k` is the last to burst in the open interval `(i, j)`, then when it pops, everything else inside is already gone, so its live neighbours are exactly the fixed boundaries `i` and `j`. That decouples the two sides.

```text
pad nums with 1 on both ends -> a
f(i, j) = max over k in (i, j) of  f(i,k) + f(k,j) + a[i]·a[k]·a[j]
(open interval: f(i,j) bursts everything strictly between i and j)
```

```go
func maxCoins(nums []int) int {
    a := append([]int{1}, nums...)
    a = append(a, 1)
    n := len(a)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    // open interval (i..j): length = gap j-i between the fixed boundary balloons
    for length := 2; length < n; length++ {
        for i := 0; i+length < n; i++ {
            j := i + length // open: a[i], a[j] are walls, so no -1
            for k := i + 1; k < j; k++ { // k = last balloon to burst, strictly inside (i, j)
                dp[i][j] = max(dp[i][j], dp[i][k]+dp[k][j]+a[i]*a[k]*a[j])
            }
        }
    }
    return dp[0][n-1]
}
```

**The reusable lesson:** when "do X first" couples the subproblems, try reasoning about **the last action** instead — it often fixes the boundaries and restores independence.

---

## Problem 4: Front partition (Palindrome Partitioning II, Max-Sum Partition)

**How it differs from Problems 1–3.** The interval problems split a *floating* range `[i..j]` at an interior `k` into **two** subproblems that *both* recurse — so the state needs two indices, and the table is 2-D, triangular, filled by length. A front partition changes exactly one thing: the running answer always covers a **prefix** `[0..i)` of the input, and the only decision is **where the last chunk begins**. Peel that chunk off and what remains is *another prefix* `[0..k)` — a single subproblem named by one index. So there is exactly **one** recursive child, `f(k)`; the last chunk `[k..i)` is concrete, so you *score it on the spot* instead of recursing into it. One index ⇒ a **1-D** state filled left to right — the same shape as House Robber or Word Break, just with a *chunk value* on each transition.

That single-vs-two children difference is the whole story (it's the side-by-side `front-vs-interval` picture near the top of this note):

| | Interval (Problems 1–3) | Front (this problem) |
| --- | --- | --- |
| state | range `f(i,j)` — 2 indices | prefix `f(i)` — 1 index |
| recursive children | **two** (`f(i,k)` *and* `f(k+1,j)`) | **one** (`f(k)`); last chunk is concrete |
| table | 2-D triangle, fill by **length** | 1-D array, fill **left→right** |
| `k` means | where to split the range | where the **last chunk** starts |

**How to visualise it.** Recursion peels the last chunk off the prefix and recurses only on the green remainder; tabulation fills `dp[0..n]` left to right because every dependency `dp[k]` (with `k < i`) sits to the left. There is **no triangle and no "fill by length"** here — that machinery only existed to handle floating ranges with two recursive sides.

![Front partition recursion and translation checklist](assets/dynamic-programming-partition/front-partition-recursion.svg)

**State, recursion, base.**

```text
f(i) = best answer for the prefix [0..i)
f(i) = best over the last-chunk start k of   f(k) + value(chunk [k..i))
base:  f(0) = 0          (empty prefix)
answer: f(n)
```

The inner scan over `k` is literally *"where does the final piece start?"* Each `k` fixes a concrete last chunk whose value you read off directly — *is `[k..i)` a palindrome? what is its `max × length`?* — then you add the already-solved prefix `f(k)`. The memo→table flip is the easy one (no index reversal, like the [1-D note](dynamic-programming-1d.md)): fill `dp[0..n]` forward.

**Palindrome Partitioning II** ([LeetCode 132](https://leetcode.com/problems/palindrome-partitioning-ii/)) — minimum cuts so every piece is a palindrome. Here the chunk "value" is **`+1` cut when `[k..i-1]` is a palindrome, and forbidden otherwise**. Precompute a palindrome table by length (an interval DP!), then run the front partition:

```go
func minCut(s string) int {
    n := len(s)
    pal := make([][]bool, n)
    for i := range pal {
        pal[i] = make([]bool, n)
    }
    for length := 1; length <= n; length++ { // interval DP for the palindrome table
        for l := 0; l+length-1 < n; l++ {
            r := l + length - 1
            if s[l] == s[r] && (length <= 2 || pal[l+1][r-1]) {
                pal[l][r] = true
            }
        }
    }
    cuts := make([]int, n+1)
    cuts[0] = -1 // so a whole-prefix palindrome yields cuts(i) = cuts(0)+1 = 0
    for i := 1; i <= n; i++ {
        cuts[i] = i - 1
        for k := 0; k < i; k++ { // last chunk is s[k..i-1]
            if pal[k][i-1] {
                cuts[i] = min(cuts[i], cuts[k]+1)
            }
        }
    }
    return cuts[n]
}
```

**Partition Array for Maximum Sum** ([LeetCode 1043](https://leetcode.com/problems/partition-array-for-maximum-sum/)) — partition into chunks of length ≤ `k`; each chunk's elements all become its maximum. Maximize the sum. Same template, new chunk value: `value([k..i)) = max(chunk) × len(chunk)`, with the last chunk constrained to length `1..k`:

```go
func maxSumAfterPartitioning(arr []int, k int) int {
    n := len(arr)
    dp := make([]int, n+1) // dp[i] = best for prefix arr[0..i-1]
    for i := 1; i <= n; i++ {
        best, maxv := 0, 0
        for length := 1; length <= k && length <= i; length++ {
            maxv = max(maxv, arr[i-length]) // max of the last chunk
            best = max(best, dp[i-length]+maxv*length)
        }
        dp[i] = best
    }
    return dp[n]
}
```

Both are the *front* shape: **`f(i)` = best over the choice of where the last chunk starts.** Compare with the interval shape, where you choose where to split a *range in the middle*.

---

## Recall card — partition DP

```text
CORE       pick a split k that makes the two sides independent

INTERVAL   f(i,j) = best over k of  f(i,k) + f(k+1,j) + joinCost
  state    2-D, triangular
  fill     by increasing LENGTH (deps are shorter intervals) ; O(n^3)
  CLOSED   [i..j], i,j are real cells ; length=j-i+1, j=i+length-1
           k in [i, j-1] ; base f(i,i)=0 ; answer dp[1][n-1]    (MCM)
  OPEN     (i..j), i,j are fixed walls ; length=j-i, j=i+length
           k in (i, j) i.e. i+1.. ; base f(i,i+1)=0 ; answer dp[0][n-1]
  MCM      closed ; joinCost = p[i-1]*p[k]*p[j]
  cut stick open ; pad cuts with 0,L ; joinCost = c[j]-c[i] ; split f(i,k)+f(k,j)
  balloons open ; reason about the LAST to burst -> + a[i]*a[k]*a[j]

FRONT      f(i) = best over last-chunk start k  ;  1-D, fill left->right
  pal II   precompute palindrome table (interval DP), then min cuts
  max-sum  last chunk length 1..k ; chunk value = max * length

TRICK      if "do X first" couples subproblems, reason about the LAST action
```

---

## What's next

The final note — **[DP on squares](dynamic-programming-squares.md)** (Maximal Square, Count Square Submatrices) — closes the series: a grid DP where each cell extends squares from its up / left / diagonal neighbours.
