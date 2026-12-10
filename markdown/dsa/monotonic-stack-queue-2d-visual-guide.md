# Monotonic Stack And Queue: 2D Visual Guide

## 2D Dominance Staircase

Plot every seen array element as a 2D point `(index, value)`. As a scan moves left to right, each new arrival sits at the largest index so far. A candidate is useful to future queries on two axes: recency (larger index: closer to future elements, expires later) and value strength (bigger or smaller, depending on the problem).

![2D dominance staircase on 7, 4, 2, 5, 3](assets/monotonic-stack-queue-2d-visual-guide/m2d-01-dominance-staircase.svg)

- **(1)** `(3, 5)` arrives at the rightmost x-coordinate. It is both newer and bigger than `(1, 4)` and `(2, 2)`.
- **(2)** Any older point inside the shaded kill zone is strictly worse on both axes. No future index `i >= 3` can prefer `(1, 4)` or `(2, 2)` over `(3, 5)`, so both are deleted permanently.
- **(3)** `(0, 7)` sits above the kill zone because it is taller, even though it is older. After `(4, 3)` joins, the undefeated survivors form a monotonic staircase running from strongest on the left to weakest on the right.
- **(4)** The right end holds the newest, weakest survivor. A monotonic stack touches only this end.
- **(5)** The left end holds the oldest, strongest survivor. A monotonic deque adds read and trim access to this end.
- **(6)** Dominance test: if a newer, stronger value cannot permanently delete an older, weaker value, no staircase forms. In `median([4, 2, 5]) = 4`, `(3, 5)` cannot delete `(1, 4)` because `4` is the median. Use two heaps or a balanced tree instead. Arbitrary `[L, R]` range queries also fail this test because a future query `[1, 2]` excludes `(3, 5)`.

> [!IMPORTANT]
> Monotonicity is the geometric consequence of deleting dominated points in `(index, value)` space. Because every point enters the staircase once and leaves at most once, total pushes and pops are `O(n)` (`O(1)` amortized per step; worst-case single step is `O(n)`).

## Increasing vs Decreasing: One Question

An older dot on the left can survive next to a newer dot on the right only if the older dot is stronger in value. The staircase therefore always runs strongest (left) to weakest (right), and the inner loop always pops while the right-end top is weaker than the newcomer.

![Increasing vs decreasing staircase compass](assets/monotonic-stack-queue-2d-visual-guide/m2d-02-direction-compass.svg)

- **(1)** Bigger wins: the kill zone sits below-left of the newcomer (`a[top] < a[i]`). Smaller older dots are popped from the right end.
- **(2)** Surviving values step downward left to right (`7 > 5 > 3`). Use this for Next/Previous Greater, Daily Temperatures, Trapping Rain Water, Sliding Window Maximum, and DP Max.
- **(3)** Smaller wins: the kill zone sits above-left of the newcomer (`a[top] > a[i]`). Taller older dots are popped from the right end.
- **(4)** Surviving values step upward left to right (`1 < 2 < 3`). Use this for Next/Previous Smaller, Histogram, Subarray Minimums, Sliding Window Minimum, Shortest Subarray with Sum ≥ K, and Remove K Digits.

> [!TIP]
> For wall or boundary problems, ask which kind of bar breaks the current bar's span. A shorter bar breaks a histogram rectangle (smaller wins, upward staircase). A taller bar closes a rain-water pocket (bigger wins, downward staircase).

## Graph-to-Code Swiss Knife

Every geometric event on the 2D staircase maps to one fixed slot in a single loop. Read the events off your 2D sketch, and keep only the numbered lines that appear in the sketch.

![Graph-to-code blueprint mapping six 2D events to Go lines](assets/monotonic-stack-queue-2d-visual-guide/m2d-03-graph-to-code-blueprint.svg)

- **(1)** Left cutoff (deque only): trim dots that fall behind a moving vertical wall or cross a horizontal threshold line (`d = d[1:]`).
- **(2)** Kill-zone loop: peel weaker dots off the right end until a stronger survivor stops the newcomer.
- **(3)** Death hook (inside the pop loop): at the instant `top` is popped, `i` is its right boundary and the newly exposed `d[back]` is its left boundary.
- **(4)** Birth hook (right after the pop loop): the newcomer reads the surviving `d[back]` as its nearest stronger neighbor on the left.
- **(5)** Join right end: push `i` onto the right end of the staircase (`d = append(d, i)`).
- **(6)** Front read (deque only): `d[0]` sits at the left end and holds the global strongest value among all valid survivors.

Three answer hooks determine strictness and end-of-loop handling automatically:

- **Hook A (Death, inside pop loop):** answers the popped dot `top`. Use strict `<` or `>` when equal values should stay separate, and add a sentinel flush or pre-filled default (`-1` or `0`) for dots that never die.
- **Hook B (Birth or Front, after pop loop):** answers the arriving dot `i`. Use non-strict `<=` or `>=` when reading a strictly stronger survivor, and skip post-loop cleanup because every `i` is answered on arrival.
- **Hook C (Survival, after full scan):** returns the remaining staircase `d` itself. Gate the pop loop with remaining budget or future supply, and trim unused budget after the loop.

## Stack Right-End Family

All four problems below have no left cutoff, so only the right end moves on a downward staircase (bigger wins).

![Stack right-end family: Next Greater, Previous Greater, Circular, Stock Span](assets/monotonic-stack-queue-2d-visual-guide/m2d-04-stack-right-end.svg)

- **(1)** Death hook ([LC 496 Next Greater Element I](https://leetcode.com/problems/next-greater-element-i/), [LC 739 Daily Temperatures](https://leetcode.com/problems/daily-temperatures/)): `(3, 4)` kills `(2, 2)`, `(1, 1)`, and `(0, 2)`. The evictor is the first taller bar to their right. Pre-fill `ans` with `-1` (or `0` for distance).
- **(2)** Birth hook (Previous Greater / Previous Smaller): `(4, 3)` pops anything `<= 3`, then reads the surviving right-end neighbor `(3, 4)` as its nearest strictly taller bar on the left.
- **(3)** Wrapped x-axis ([LC 503 Next Greater Element II](https://leetcode.com/problems/next-greater-element-ii/)): extend the horizontal axis to `2n` (`idx = i % n`). Lap 2 kills leftover dots from lap 1 without pushing new dots (`if i < n`).
- **(4)** Absorbed weight ([LC 901 Online Stock Span](https://leetcode.com/problems/online-stock-span/)): same right-end pruning as Previous Greater, except each killed dot transfers its accumulated day count (`span`) to the newcomer that killed it.

**Next Greater & Daily Temperatures** (`[2,1,2,4,3]` -> `[4,2,4,-1,-1]`):

```go
for len(st) > 0 && a[st[len(st)-1]] < a[i] {
	j := st[len(st)-1]; st = st[:len(st)-1]
	ans[j] = a[i] // or i - j for LC 739 Daily Temperatures
}
st = append(st, i)
```

**Previous Greater** (`[2,1,2,4,3]` -> `[-1,2,-1,-1,4]`):

```go
for len(st) > 0 && a[st[len(st)-1]] <= a[i] { st = st[:len(st)-1] }
if len(st) > 0 { ans[i] = a[st[len(st)-1]] } // else -1
st = append(st, i)
```

**Circular Next Greater (LC 503)** (`[1,2,1]` -> `[2,-1,2]`):

```go
for i := 0; i < 2*n; i++ {
	for len(st) > 0 && a[st[len(st)-1]] < a[i%n] { ans[st[len(st)-1]] = a[i%n]; st = st[:len(st)-1] }
	if i < n { st = append(st, i) }
}
```

**Online Stock Span (LC 901)** (`100,80,60,70,60,75,85` -> `1,1,1,2,1,4,6`):

```go
span := 1
for len(st) > 0 && st[len(st)-1].price <= price { span += st[len(st)-1].span; st = st[:len(st)-1] }
st = append(st, entry{price, span})
```

## One Eviction, Both Walls

When a dot `top` is knocked off the staircase by `i`, `i` is its right boundary and the dot left underneath `top` (`left`, or `-1` if empty) is its left boundary. Three classic problems read different formulas from that single eviction event.

![One eviction exposing both walls for Histogram, Rain Water, and Subarray Minimums](assets/monotonic-stack-queue-2d-visual-guide/m2d-05-two-walls-eviction.svg)

- **(1)** [LC 84 Largest Rectangle in Histogram](https://leetcode.com/problems/largest-rectangle-in-histogram/) (`[2,1,5,6,2,3]` -> `10`): smaller wins (upward staircase). At `i = 4` (`h = 2`), popping `(2, 5)` exposes `L(1, 1)` on the left and `R(4, 2)` on the right, spanning width `4 - 1 - 1 = 2` for area `5 * 2 = 10`. Flush at `i == n` with `curr = 0`. For [LC 85 Maximal Rectangle](https://leetcode.com/problems/maximal-rectangle/), update row heights (`h[c] = h[c] + 1` if `'1'`, else `0`) and run this loop per row.
- **(2)** [LC 42 Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/) (`[4,2,0,3,2,5]` -> `9`): taller wins (downward staircase). At `i = 3` (`h = 3`), popping floor `(2, 0)` fills horizontal layer `2 * 1 = 2` between `i = 1` and `i = 3`; popping floor `(1, 2)` fills horizontal layer `1 * 2 = 2` between `i = 0` and `i = 3`. Break when the stack empties after a pop because no left wall exists.
- **(3)** [LC 907 Sum of Subarray Minimums](https://leetcode.com/problems/sum-of-subarray-minimums/) (`[3,1,2,4]` -> `17`): smaller wins (upward staircase). Left start choices for popped `top` equal `top - left`.
- **(4)** Right end choices for popped `top` equal `i - top`. Multiplying `starts * ends` counts every subarray whose minimum is `a[top]`.
- **(5)** Tie-breaking rule: pop on `>=` (and flush on `i == n`, which also works on negative inputs like [LC 2104 Sum of Subarray Ranges](https://leetcode.com/problems/sum-of-subarray-ranges/)). The left wall stays strictly smaller (`<`) while the right wall is smaller or equal (`<=`), so equal elements never double-count shared subarrays.

**Largest Rectangle in Histogram (LC 84)** (loop `i := 0; i <= n; i++`, `curr = 0` at `i == n`):

```go
for len(st) > 0 && h[st[len(st)-1]] > curr {
	top := st[len(st)-1]; st = st[:len(st)-1]
	left := -1; if len(st) > 0 { left = st[len(st)-1] }
	best = max(best, h[top]*(i-left-1))
}
st = append(st, i)
```

**Trapping Rain Water (LC 42)**:

```go
for len(st) > 0 && h[st[len(st)-1]] < h[i] {
	fl := st[len(st)-1]; st = st[:len(st)-1]
	if len(st) == 0 { break }
	left := st[len(st)-1]
	total += (i - left - 1) * (min(h[left], h[i]) - h[fl])
}
st = append(st, i)
```

**Sum of Subarray Minimums (LC 907)** (loop `i := 0; i <= n; i++`; swap `>=` to `<=` for max sum in LC 2104, or multiply `a[top] * (prefix[i] - prefix[left+1])` for [LC 1856 Maximum Subarray Min-Product](https://leetcode.com/problems/maximum-subarray-min-product/)):

```go
for len(st) > 0 && (i == n || a[st[len(st)-1]] >= a[i]) {
	top := st[len(st)-1]; st = st[:len(st)-1]
	left := -1; if len(st) > 0 { left = st[len(st)-1] }
	ans = (ans + int64(a[top])*int64(top-left)*int64(i-top)) % mod
}
st = append(st, i)
```

> [!WARNING]
> Avoid flushing LC 907 with a magic value `curr := 0` when extending to arrays with negative numbers (such as LC 2104). Checking `i == n` in the `for` guard works for any signed integer.

## Survival Hook: Budget-Gated Kills

In lexicographical minimization problems, smaller values win (upward staircase), the remaining staircase itself is the output, and the pop loop carries an extra gate so you never delete more than allowed.

![Survival hook 2D plots for Remove K Digits and Remove Duplicate Letters](assets/monotonic-stack-queue-2d-visual-guide/m2d-06-survival-greedy.svg)

- **(1)** [LC 402 Remove K Digits](https://leetcode.com/problems/remove-k-digits/) (`num = "1432219", k = 3` -> `"1219"`): smaller digits kill bigger digits while `k > 0`. Once `k` reaches `0`, the gate locks and `(3, 2)` survives even though `(5, 1)` is smaller.
- **(2)** If the input ends in an upward run (for example `"1234"`), deletions remain unused (`k > 0`). Slice the largest digits off the right end (`st = st[:len(st)-k]`).
- **(3)** Strip leading zeros from the surviving staircase to return the final number (`"0"` if empty).
- **(4)** [LC 316 Remove Duplicate Letters](https://leetcode.com/problems/remove-duplicate-letters/) (`s = "bcabc"` -> `"abc"`): skip characters already on the staircase (`inSt[c]`). A smaller letter kills `st[top]` only if another copy of `st[top]` still appears later (`last[st[top]] > i`).

**Remove K Digits (LC 402)** (same gate pattern solves [LC 1673 Find the Most Competitive Subsequence](https://leetcode.com/problems/find-the-most-competitive-subsequence/) with `k = len(nums) - want`):

```go
for _, d := range num {
	for len(st) > 0 && k > 0 && st[len(st)-1] > d { st = st[:len(st)-1]; k-- }
	st = append(st, d)
}
st = st[:len(st)-k] // then strip leading zeros
```

**Remove Duplicate Letters (LC 316)**:

```go
if inSt[c] { continue }
for len(st) > 0 && st[len(st)-1] > c && last[st[len(st)-1]] > i {
	inSt[st[len(st)-1]] = false; st = st[:len(st)-1]
}
st = append(st, c); inSt[c] = true
```

## Deque with Vertical Left Wall

Adding a moving vertical left wall to the 2D chart turns the stack into a deque. Newcomers still prune weaker backups from the right end, while the left wall slices expired dots off the left end and exposes the global extremum at `dq[0]`.

![Deque with vertical left wall for Sliding Window Maximum and LC 1438 dual staircases](assets/monotonic-stack-queue-2d-visual-guide/m2d-07-deque-vertical-wall.svg)

- **(1)** [LC 239 Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/) (`[7,4,2,5,3], k = 3` -> `[7,5,5]`): at `i = 3`, the window moves to `[1..3]`. The vertical left wall cuts `(0, 7)` off the front (`dq[0] <= i - k`).
- **(2)** Simultaneously at the right wall, `(3, 5)` kills weaker backups `(2, 2)` and `(1, 4)` (`a[dq[back]] <= a[i]`). Using `<=` drops older equal values because they expire sooner.
- **(3)** At `i = 4`, the leftmost surviving dot inside `[2..4]` is `(3, 5)`, so `a[dq[0]]` is always the window maximum. Flip back comparison to `>=` for Sliding Window Minimum.
- **(4)** [LC 1438 Longest Continuous Subarray With Absolute Diff ≤ Limit](https://leetcode.com/problems/longest-continuous-subarray-with-absolute-diff-less-than-or-equal-to-limit/) (`[8,2,4,7], limit = 4` -> `2`): keep a downward `maxDq` and an upward `minDq` inside one shared variable window `[L..i]`. Whenever `a[maxDq[0]] - a[minDq[0]] > limit`, advance `L++` and pop any front index `< L`.

**Sliding Window Maximum (LC 239)**:

```go
for len(dq) > 0 && dq[0] <= i-k { dq = dq[1:] }
for len(dq) > 0 && a[dq[len(dq)-1]] <= a[i] { dq = dq[:len(dq)-1] }
dq = append(dq, i)
if i >= k-1 { ans = append(ans, a[dq[0]]) }
```

**Longest Subarray With Abs Diff ≤ Limit (LC 1438)**:

```go
// push i onto maxDq (pop <=) and minDq (pop >=), then shrink shared left wall L:
for a[maxDq[0]]-a[minDq[0]] > limit {
	L++; if maxDq[0] < L { maxDq = maxDq[1:] }; if minDq[0] < L { minDq = minDq[1:] }
}
best = max(best, i-L+1)
```

> [!NOTE]
> In Go, `dq = dq[1:]` moves the slice header forward, which shrinks remaining capacity and triggers occasional reallocations. Amortized time remains `O(1)`, though strict `O(k)` memory requires a circular buffer or head pointer.

## Deque with Horizontal Cutoff Line

When negative numbers break two pointers, rewrite subarray sum `nums[j..i-1] >= K` using prefix sums as `P[j] <= P[i] - K`. Plotting `(j, P[j])` turns the problem into an upward staircase (smaller `P[j]` wins) sliced by a horizontal cutoff line at height `P[i] - K`.

![2D prefix plot with horizontal cutoff line for LC 862](assets/monotonic-stack-queue-2d-visual-guide/m2d-08-deque-horizontal-line.svg)

- **(1)** [LC 862 Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/) (`[2,-1,2,1], K = 3` -> `2`): all candidate starts below the horizontal cutoff line sit consecutively at the left end of the upward staircase. Pop them with `for` (not `if`) because one `P[i]` can clear `K` for several starts at once.
- **(2)** At the right end, `(2, 1)` kills `(1, 2)` because index `2` is both later (shorter subarrays) and smaller in prefix sum (easier to clear `K`).
- **(3)** Append `i` to the right end as a future start.
- **(4)** Retiring a front dot after it clears `K` is permanent: any later end `i' > i` can only produce a longer length `i' - dq[0]`.

**Shortest Subarray with Sum at Least K (LC 862)** (`P` has length `n + 1` with `P[0] = 0`; loop `i := 0; i <= n; i++`):

```go
for len(dq) > 0 && P[i]-P[dq[0]] >= K { best = min(best, i-dq[0]); dq = dq[1:] }
for len(dq) > 0 && P[dq[len(dq)-1]] >= P[i] { dq = dq[:len(dq)-1] }
dq = append(dq, i)
```

## Swapping the Y-Axis to `dp[j]` or `g(j)`

A 2D staircase does not require raw input values on the vertical axis. Any `O(n^2)` recurrence that splits into `f(i) + max g(j)` over a rightward-sliding range `j` runs in `O(n)` by plotting `(j, g(j))` on the same downward staircase.

![2D plot of dp values and algebraic separation detector for LC 1425 and LC 1499](assets/monotonic-stack-queue-2d-visual-guide/m2d-09-deque-dp-axis.svg)

- **(1)** [LC 1425 Constrained Subsequence Sum](https://leetcode.com/problems/constrained-subsequence-sum/) (`[10,2,-10,5,20], k = 2` -> `37`): let `dp[i]` be the best subsequence ending at `i`. Predecessors sit in `[i-k .. i-1]`, so expire on strict `dq[0] < i - k` (unlike LC 239's `<= i - k`, where the window of size `k` includes `i`).
- **(2)** Read `dp[dq[0]]` at the left end and compute `dp[i] = nums[i] + max(0, dp[dq[0]])` (dropping `max(0, ...)` gives [LC 1696 Jump Game VI](https://leetcode.com/problems/jump-game-vi/)).
- **(3)** Prune weaker tail `dp` states (`dp[dq[back]] <= dp[i]`), then push `i`.
- **(4)** Algebraic separation detector: rewrite [LC 1499 Max Value of Equation](https://leetcode.com/problems/max-value-of-equation/) (`yi + yj + xi - xj`, `xi - xj <= k`) as `(yi + xi) + (yj - xj)`. Plot `g(j) = yj - xj` on the y-axis and expire fronts with `x[i] - x[dq[0]] > k`.

**Constrained Subsequence Sum (LC 1425)**:

```go
if len(dq) > 0 && dq[0] < i-k { dq = dq[1:] }
dp[i] = nums[i]; if len(dq) > 0 && dp[dq[0]] > 0 { dp[i] += dp[dq[0]] }
for len(dq) > 0 && dp[dq[len(dq)-1]] <= dp[i] { dq = dq[:len(dq)-1] }
dq = append(dq, i); best = max(best, dp[i])
```

**Max Value of Equation (LC 1499)**:

```go
for len(dq) > 0 && pts[i][0]-pts[dq[0]][0] > k { dq = dq[1:] }
if len(dq) > 0 { best = max(best, pts[i][1]+pts[i][0]+pts[dq[0]][1]-pts[dq[0]][0]) }
for len(dq) > 0 && pts[dq[len(dq)-1]][1]-pts[dq[len(dq)-1]][0] <= pts[i][1]-pts[i][0] { dq = dq[:len(dq)-1] }
dq = append(dq, i)
```

## Four-Step Decision Flow And Master Table

Run four checks in order on any new problem to recover its exact 2D plot and loop lines.

![Four-step visual decision flow from problem statement to Go code](assets/monotonic-stack-queue-2d-visual-guide/m2d-10-swiss-knife-map.svg)

- **(1)** Dominance check: verify that a newer, stronger point can delete older, weaker points forever. Stop and pick a heap or segment tree if not.
- **(2)** Y-axis and winner: choose `a[j]`, `P[j]`, `dp[j]`, or `g(j)`. Bigger wins slopes downward (`pop <`); smaller wins slopes upward (`pop >`).
- **(3)** Left cutoff: none gives a stack; a moving vertical wall gives a window/DP deque; a horizontal threshold line gives a prefix deque.
- **(4)** Answer hook: pick Death (inside pop + flush/default), Birth/Front (after pop, non-strict `<=`), or Survival (budget-gated pop, return remaining stack).

| Problem | Y-Axis & Winner | Left Cutoff | Answer Hook | Core 1-Line Rule | Time / Space |
| --- | --- | --- | --- | --- | --- |
| **LC 496 / 739** Next Greater / Daily Temp | `a[j]`, bigger ↓ | none (stack) | Death (`<`) | `ans[j] = a[i]` or `i - j` | `O(n)` / `O(n)` |
| **Prev Greater / Smaller** | `a[j]`, bigger ↓ | none (stack) | Birth (`<=`) | `ans[i] = a[st[top]]` | `O(n)` / `O(n)` |
| **LC 503** Circular Next Greater | `a[i%n]`, bigger ↓ | none (stack, `2n`) | Death (`<`) | `if i < n { push(i) }` | `O(n)` / `O(n)` |
| **LC 901** Online Stock Span | `price`, bigger ↓ | none (stack) | Birth (`<=`) | `span += pop().span` | `O(n)` total (`O(n)` worst call) / `O(n)` |
| **LC 84 / 85** Histogram / Max Rect | `h[j]`, smaller ↑ | none (stack) | Death (`>`, flush) | `h[top] * (i - left - 1)` | `O(n)` / `O(n)` (`O(RC)` for LC 85) |
| **LC 42** Trapping Rain Water | `h[j]`, taller ↓ | none (stack) | Death (`<`) | `(i - left - 1) * (min(walls) - h[fl])` | `O(n)` / `O(n)` (2-ptr: `O(1)`) |
| **LC 907 / 2104 / 1856** Subarray Mins | `a[j]`, smaller ↑ | none (stack) | Death (`>=`, `i==n`) | `a[top] * (top - left) * (i - top)` | `O(n)` / `O(n)` |
| **LC 402 / 1673** Remove K Digits | `digit`, smaller ↑ | none (stack) | Survival (`k > 0`) | `pop while k>0 && top>d; st[:len-k]` | `O(n)` / `O(n)` |
| **LC 316** Remove Duplicate Letters | `char`, smaller ↑ | none (stack) | Survival (`last[top]>i`) | `pop while top>c && last[top]>i` | `O(n)` / `O(1)` alphabet |
| **LC 239** Sliding Window Max | `a[j]`, bigger ↓ | vertical `<= i-k` | Front (`<=`) | `ans = append(ans, a[dq[0]])` | `O(n)` / `O(k)` |
| **LC 1438** Abs Diff ≤ Limit | max ↓ + min ↑ | shared wall `L` | Front (`<=`, `>=`) | shrink `L++` while `max - min > limit` | `O(n)` / `O(n)` |
| **LC 862** Shortest Subarray ≥ K | `P[j]`, smaller ↑ | horizontal `P[i]-K` | Front (`for`, `>=`) | `best = min(best, i - dq[0]); popFront` | `O(n)` / `O(n)` |
| **LC 1425 / 1696** Constrained Subseq | `dp[j]`, bigger ↓ | vertical `< i-k` | Front (`<=`) | `dp[i] = nums[i] + max(0, dp[dq[0]])` | `O(n)` / `O(n)` (`O(k)` w/ pairs) |
| **LC 1499** Max Value of Equation | `yj - xj`, bigger ↓ | vertical `xi-xj > k` | Front (`<=`) | `best = max(best, yi+xi + g(dq[0]))` | `O(n)` / `O(n)` |

For full step-by-step stack traces and complete runnable Go functions, see the companion note [monotonic-stack-queue-recreated.md](monotonic-stack-queue-recreated.md). For an interactive step-through visualizer on this same 2D staircase, open [monotonic-2d-staircase-interactive.html](../../cheatsheets/monotonic-2d-staircase-interactive.html).
