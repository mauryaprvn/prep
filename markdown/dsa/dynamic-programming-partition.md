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
> **Example.** `p = [10, 30, 5, 60]` (matrices `10×30`, `30×5`, `5×60`) → `4500` — parenthesize as `(A·B)·C`: `10·30·5 + 10·5·60 = 1500 + 3000`.

This is the archetypal interval partition. The split `k` is the **outermost multiplication**: first reduce `A_i…A_k` to a single matrix and `A_{k+1}…A_j` to a single matrix, then multiply those two results together.

**Where does the join cost `p[i-1] · p[k] · p[j]` come from?** 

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

**The same split, indexed the other way.** Above, `k` marks where the *left* half **ends** (`[i..k]` and `[k+1..j]`). Many write-ups instead let `k` mark where the *right* half **begins** — halves `[i..k-1]` and `[k..j]` — so `k` runs `i+1 → j`. Now the left half collapses to `p[i-1] × p[k-1]` and the right to `p[k-1] × p[j]`, and the shared boundary is `p[k-1]`, so the join cost shifts to `p[i-1]·p[k-1]·p[j]`:

```text
f(i, j) = min over k in [i+1, j] of  f(i,k-1) + f(k,j) + p[i-1]·p[k-1]·p[j]
```

It's the identical algorithm — each `k` here is just `(the k above) + 1`, so both scan the same set of splits and return the same answer. The only thing to keep consistent is the pairing: **left-ends-at-`k`** goes with `p[k]` and `k ∈ [i, j-1]`; **right-starts-at-`k`** goes with `p[k-1]` and `k ∈ [i+1, j]`. Mixing the boundary (`p[k]` vs `p[k-1]`) with the wrong loop bound is the usual off-by-one bug.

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

### Step 3 — Tabulation (translate the memo)

reverse the i and j flow ; i flow from n-1 to 1 .. j flow from 1 to n-1.. but since j >=i we can optimize it to j from i to n-1. Similar to how we did in LIS.

```go
func mcm(p []int) int {
    n := len(p)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    for i := n - 1; i >= 1; i-- {        // rows bottom-up: everything "below" is already done
        for j := i; j <= n-1; j++ {      // columns left-to-right: everything "left" is already done
            if i == j {
                dp[i][j] = 0             // a single matrix needs no multiplication
                continue
            }
            dp[i][j] = INF
            for k := i; k < j; k++ {     // the split reads only finished cells, so either direction works
                dp[i][j] = min(dp[i][j], dp[i][k]+dp[k+1][j]+p[i-1]*p[k]*p[j])
            }
        }
    }
    return dp[1][n-1]
}
```

![Translation checklist: the interval recursion mapped to the bottom-up fill — dp[i][j] needs its row-LEFT and column-BELOW neighbours, so fill rows bottom-up (i: n-1→1) and columns left-to-right (j: i→n-1)](assets/dynamic-programming-partition/interval-recursion-to-tabulation.svg)

Another way to *see* why length is the clock — rather than trust the index arithmetic — is to draw the recurrence's **dependency DAG** and read the fill order off it. Do it for the tiny chain `[0..4]`.

Each subproblem is a node, `(i,j)` = the range `[i..j]`. Start from the answer `(0,4)` and draw an edge to everything it reads: it splits at `k`, so it points to both halves — `(0,0)&(1,4)`, `(0,1)&(2,4)`, `(0,2)&(3,4)`, `(0,3)&(4,4)`, i.e. every `(0,k)` and every `(k+1,4)`. Expand those the same way and you keep bottoming out at single elements `(i,i)`, which need nothing.

Drop each node at `row i, column j`. Only `i ≤ j` is meaningful, so they fill the **upper-right triangle**: the answer `(0,4)` sits top-right, the bases `(i,i)` on the diagonal. If you look closely `(0,4)` reaches across its whole **row** and down its whole **column**, so dependencies cross *both* axes and no row-by-row or column-by-column sweep respects them.

**Rotate** so equal-length ranges (`j − i` constant) share a horizontal row, and it resolves: the length-1 bases become the bottom row, `(0,4)` is the lone apex, and **every edge points straight down** to a shorter range. Now the order is forced — fill the bottom row, then upward. That is "increasing length," derived instead of memorized.

![The interval DAG for [0..4] placed on the index table, then rotated so equal-length ranges form layers and every edge points down](assets/dynamic-programming-partition/mcm-dag-rotate.svg)

```go
func mcm(p []int) int {
    n := len(p)
    dp := make([][]int, n)
    for i := range dp {
        dp[i] = make([]int, n)
    }
    // closed interval [i..j]: length = number of matrices = j-i+1; one matrix (length 1) is the base
    for length := 2; length <= n-1; length++ {
      // smallest legal value of i = 1 because we p[i-1] 
        for i := 1; i+length-1 <= n-1; i++ {  
            j := i + length - 1 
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
> **Example.** `n = 7`, `cuts = [1, 3, 4, 5]` → `16` — the cut order `3, 5, 1, 4` costs `7 + 4 + 3 + 2`.

**The reframe:** add sentinels `0` and `L` to the cuts and sort them. Now `f(i, j)` = min cost to make all cuts strictly between positions `c[i]` and `c[j]`. Whichever cut `k` you make **first** in that piece costs `c[j] - c[i]` (the whole current length), and splits the work into `[i..k]` and `[k..j]`.

```text
f(i, j) = min over k in (i, j) of  f(i,k) + f(k,j) + (c[j] - c[i])
base: adjacent sentinels (no cut between them) cost 0
```

**On the worked example.** With `cuts = [1,3,4,5]` and the two ends `{0,7}`, the walls are `c = [0,1,3,4,5,7]` (indices `0..5`) and the answer is `dp[0][5]`. The same computation has two faces.

*Top-down — one order.* The first cut fixes an entire tree: cut `[0,7]` at `4`, pay `+7` (the current length), and you're left with `[0,4]` and `[4,7]` to solve the same way — recursing until every piece is two adjacent walls with nothing between (cost `0`).

![One end-to-end decomposition: cut [0,7] at 4 and recurse on each piece down to adjacent-wall leaves; each piece is a triangle cell, total 17](assets/dynamic-programming-partition/cutstick-decompose-tree.svg)

That is **one** parenthesization (total `17`); each piece `[a,b]` is a triangle cell `(i,j)`. Cutting `4` first isn't optimal — a different first cut grows a different tree over the *same* shared sub-pieces.

*Bottom-up — every order at once.* Rotate the subproblem table by **gap** `j−i`: adjacent-wall bases (cost `0`) form the bottom row, the whole stick is the apex, every edge points down. Fill gap-by-gap, each cell keeping the best over its splits, and the apex settles on `16` (first cut at `3`, not `4`).

![The Cut a Stick DAG on the wall table, then rotated by gap; costs fill from 0 at the adjacent-wall bases up to 16 at the apex](assets/dynamic-programming-partition/cutstick-dag-rotate.svg)

It's the same DAG both times: the recursion walks it root-down, one branch at a time; the loop below fills it bottom-up, every cell together.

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
> **Example.** `nums = [3, 1, 5, 8]` → `167` — burst order `1, 5, 3, 8` yields `3·1·5 + 3·5·8 + 1·3·8 + 1·8·1`.

The naive instinct — *"which balloon do I burst first?"* — fails, because bursting changes the neighbours of everything else, so the two sides are **coupled**. The fix is to ask **which balloon bursts *last*** in a range:

![Reason about the last balloon, not the first](assets/dynamic-programming-partition/burst-balloons-last.svg)

If `k` is the last to burst in the open interval `(i, j)`, then when it pops, everything else inside is already gone, so its live neighbours are exactly the fixed boundaries `i` and `j`. That decouples the two sides.

```text
pad nums with 1 on both ends -> a
f(i, j) = max over k in (i, j) of  f(i,k) + f(k,j) + a[i]·a[k]·a[j]
(open interval: f(i,j) bursts everything strictly between i and j)
```

**On the worked example.** Pad `nums = [3,1,5,8]` with `1`s → `a = [1,3,1,5,8,1]` (indices `0..5`), answer `dp[0][5]`. It's the *same* open-interval triangle as Cut a Stick — only the join cost and `max` differ.

*Top-down — one order.* Each interval picks the balloon that bursts **last**; its neighbours are then the fixed boundaries `i, j`, earning `a[i]·a[k]·a[j]`. Burst `8` last in `(0,5)` and you're left with `(0,4)` to solve the same way, down to adjacent-index bases.

![One Burst Balloons decomposition by last-to-burst: 8 last in (0,5), then 3, then 5, then 1; deepest first gives order 1,5,3,8, total 167](assets/dynamic-programming-partition/burst-decompose-tree.svg)

Because the deepest bursts fire first, this tree *is* the order `1, 5, 3, 8` from the statement — total `167`.

*Bottom-up — every order at once.* Rotate the table by **gap**: adjacent-index bases (`0`) form the bottom row, the whole row is the apex, and each cell keeps the **max** over its splits, climbing to `167`.

![The Burst Balloons DAG rotated by gap; coins fill with a max from 0 at the bases to 167 at the apex, last balloon 8](assets/dynamic-programming-partition/burst-dag-rotate.svg)

Structurally it's Cut a Stick with the labels swapped — superdiagonal bases, shared-`k` split `dp[i][k]+dp[k][j]` — trading `min` + length-cost for `max` + the product `a[i]·a[k]·a[j]`.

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

**On the worked example** (`arr = [1,15,7,9,2,5,10]`, `k=3` → `84`). The two faces look different from Problems 1–3 precisely because the shape is **1-D, not triangular**.

*Top-down — one segmentation.* Peel the **last chunk** off the prefix and what remains is a shorter prefix — a *single* child. So one segmentation is a **chain**, not a binary tree; score each chunk `max × length`.

![One front-partition segmentation of [1,15,7,9,2,5,10] into [1,15,7],[9],[2,5,10] scored 45,9,30; a peel chain f(0)→f(3)→f(4)→f(7), total 84](assets/dynamic-programming-partition/maxsum-segmentation.svg)

*Bottom-up — every segmentation at once.* `dp[i]` reads `dp[i-1 … i-k]` (last-chunk length `≤ k`), all sitting **to the left** — so there's no triangle and no rotation, only a single forward sweep.

![The front-partition DAG is 1-D: dp[i] reads dp[i-1..i-3] to its left, filled left-to-right, dp[7]=84 via last chunk length 3](assets/dynamic-programming-partition/maxsum-frontdag.svg)

That is the whole contrast with Cut a Stick / Burst Balloons: two recursive halves make a triangle you fill by length; one peeled chunk makes a **line** you fill left-to-right.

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
