# Decision Audit: Monotonic Stack And Queue

Companion to: `monotonic-stack-queue-recreated.md`, `sliding-window.md`, `pitfall-patterns.md` (P4, P10, P13, P14, P15)

Every failing input below was found by exhaustive search against a brute-force checker. Arrays are tried shortest first, then in lexicographic order, so each one is the smallest array that breaks that choice. A row marked "safe" survived every array up to the stated length.

| # | Problem | Fork | Wrong choice | Smallest failing input | Right | Wrong |
|---|---|---|---|---|---|---|
| 1 | Daily Temperatures | stack order | increasing stack | `[0,1]` | `[1,0]` | `[0,0]` |
| 2 | Daily Temperatures | pop comparator | pop on `<=` | `[0,0]` | `[0,0]` | `[1,0]` |
| 3 | Daily Temperatures | scan right to left | pop on `<` | `[1,1]` | `[0,0]` | `[1,0]` |
| 4 | Next Greater II | no-answer default | `ans` left at `0` | `[5]` | `[-1]` | `[0]` |
| 5 | Next Greater II | laps | one pass | `[1,0]` | `[-1,1]` | `[-1,-1]` |
| 6 | Next Greater II | wrap tie | pop on `<` | `[5]` | `[-1]` | `[5]` |
| 7 | Largest Rectangle | end of input | no sentinel | `[1]` | 1 | 0 |
| 8 | Largest Rectangle | width | `i - top` | `[3,2]` | 4 | 3 |
| 9 | Largest Rectangle | empty-stack left | `left = 0` | `[1]` | 1 | 0 |
| 10 | Largest Rectangle | width | `i - left` | `[1]` | 1 | 2 |
| 11 | Largest Rectangle | right bound | area at push time | `[2,3]` | 4 | 3 |
| 12 | Largest Rectangle | stack order | decreasing stack | `[0,1]` | 1 | 2 |
| 13 | Largest Rectangle | tie | pop on `>=` or `>` | none up to `n = 7` | safe | safe |
| 14 | Trapping Rain | empty stack | no `break` | `[0,1]` | 0 | panic |
| 15 | Trapping Rain | water level | wall is `h[left]` only | `[2,0,1]` | 1 | 2 |
| 16 | Trapping Rain | water level | no floor subtracted | `[1,1,2]` | 0 | 1 |
| 17 | Trapping Rain | width | `i - left` | `[1,0,1]` | 1 | 2 |
| 18 | Trapping Rain | one-sided max | left max only | `[1,0]` | 0 | 1 |
| 19 | Trapping Rain | two pointers | move the taller side | `[0,0,1]` | 0 | 1 |
| 20 | Trapping Rain | tie | pop on `<` or `<=` | none up to `n = 7` | safe | safe |
| 21 | Trapping Rain | negative heights | same stack | none up to `n = 6` | safe | safe |
| 22 | Sum Of Subarray Minimums | ownership | both sides strict | `[1,1]` | 3 | 2 |
| 23 | Sum Of Subarray Minimums | ownership | both sides non-strict | `[1,1]` | 3 | 4 |
| 24 | Sum Of Subarray Minimums | count | `next - prev` | `[1]` | 1 | 2 |
| 25 | Sum Of Subarray Minimums | negative values | Go `%` | `[-2]` | 1000000005 | -2 |
| 26 | Sliding Window Max | expiry | `dq[0] < i-k` | `[0,-2]`, `k=1` | `[0,-2]` | `[0,0]` |
| 27 | Sliding Window Max | expiry | front never expires | `[0,-2]`, `k=1` | `[0,-2]` | `[0,0]` |
| 28 | Sliding Window Max | emit | `i >= k` | `[-2]`, `k=1` | `[-2]` | `[]` |
| 29 | Sliding Window Max | deque order | increasing deque | `[-2,0]`, `k=2` | `[0]` | `[-2]` |
| 30 | Sliding Window Max | state | one running max | `[1,0,-2]`, `k=2` | `[1,0]` | `[1,-2]` |
| 31 | Sliding Window Max | tie on values | pop on `<=` | none up to `n = 7` | safe | safe |
| 32 | Sliding Window Max | tie on indexes | pop on `<=`, leftmost index asked | `[-2,-2]`, `k=2` | `[0]` | `[1]` |
| 33 | Shortest Subarray | negatives | shrink-window two pointers | `[-2,1]`, `k=1` | 1 | -1 |
| 34 | Shortest Subarray | state | deque over raw values | `[1,1]`, `k=2` | 2 | -1 |
| 35 | Shortest Subarray | prefix | start at `p[1]` | `[1]`, `k=1` | 1 | -1 |
| 36 | Shortest Subarray | back pop | none | `[-2,1]`, `k=1` | 1 | -1 |
| 37 | Shortest Subarray | front pop | `if` instead of `for` | `[1,2]`, `k=2` | 1 | 2 |
| 38 | Shortest Subarray | tie | back pop on `>` | none up to `n = 7` | safe | safe |

Rows 1 to 3 are in section 1, 4 to 6 in section 2, 7 to 13 in section 3, 14 to 21 in section 4, 22 to 25 in section 5, 26 to 32 in section 6, 33 to 38 in section 7.

---

## 1. Daily Temperatures

**Problem ([LC 739 Daily Temperatures](https://leetcode.com/problems/daily-temperatures/)):** for each day, count the days until a strictly warmer one, or `0` if none.

```text
Input:  temperatures = [73,74,75,71,69,72,76,73]
Output: [1,1,4,2,1,1,0,0]
```

```go
func dailyTemperatures(t []int) []int {
	ans := make([]int, len(t))
	st := []int{} // waiting indexes; temperatures never increase from bottom to top
	for i := range t {
		for len(st) > 0 && t[st[len(st)-1]] < t[i] {
			j := st[len(st)-1]
			st = st[:len(st)-1]
			ans[j] = i - j
		}
		st = append(st, i)
	}
	return ans
}
```

Argument: an index on the stack is still waiting for a warmer day. When `t[i]` arrives, every waiting index colder than `t[i]` is answered by `i` and can never be answered again. What stays is the waiting set, and it is non-increasing: a colder waiting index below a warmer one would already have been popped.

Stack order (row 1). An increasing stack pops when the new value is smaller. That answers "next colder day". On the sample it returns `[3,2,1,1,0,0,1,0]`. The stack order is chosen by what the stack waits for, and a stack that waits for a warmer day must hold the waiting indexes from warmest at the bottom.

Pop comparator (row 2). "Strictly warmer" means an equal day does not answer. Popping on `<=` answers an index with an equal temperature. `[0,0]` gives `[1,0]`; the right answer is `[0,0]`.

> [!WARNING]
> The sample has no two equal temperatures that sit next to a decision. `<=` returns the right answer on it. Test the comparator with a repeated value.

Scan direction (row 3). Scanning right to left, each index looks at the stack for its answer and the stack holds candidates to the right. A candidate equal to `t[i]` is not warmer, so it must be popped: pop on `<=`. Popping on `<` keeps the equal one, and `[1,1]` gives `[1,0]`. The comparator flips with the direction because the thing being decided changes. Left to right, the popped element is the one being answered. Right to left, the popped element is a candidate being rejected.

Other forks, argued but not counterexample-searched:

- The answer is a distance, so the stack holds indexes. Values alone lose `j`. Looking `j` up by value (`indexOf`) returns the first copy and is wrong on repeated values.
- Negative temperatures change nothing. The code uses only comparisons and index differences. Verified safe for values in `-2..2`, length up to 6.

---

## 2. Next Greater Element II

**Problem ([LC 503 Next Greater Element II](https://leetcode.com/problems/next-greater-element-ii/)):** the array is circular. For each element, return the next strictly greater value, wrapping around, or `-1`.

```text
Input:  nums = [1,2,1]
Output: [2,-1,2]
```

The accepted code is `nextGreaterCircular` in `monotonic-stack-queue-recreated.md`: scan `i` from `2n-1` down to `0`, pop while `a[top] <= a[idx]`, and record an answer only when `i < n`.

No-answer default (row 4). The answer slice starts at zero. `[5]` returns `[0]`. Here `-1` is the marker, and `0` is a valid value, so the default must be `-1`. It is the same reason Daily Temperatures can use `0`: a distance is at least 1, so `0` cannot be a real answer.

One pass (row 5). One left-to-right pass answers only the elements that have a greater value to their right. `[1,0]` has `0` followed by `1` after the wrap, so the right answer is `[-1,1]` and one pass returns `[-1,-1]`. Two laps are enough: any element's answer is within `n - 1` steps, and a second lap shows every element every other element. Three laps add nothing.

Wrap tie (row 6). On the second lap the scan meets the element again. Popping on `<` leaves an equal copy of itself on the stack, and the element answers itself. `[5]` returns `[5]`. Popping on `<=` removes the copy, and the loop reads `-1`. This is the same comparator rule as row 3, with one more reason: the stack can contain the query element itself.

> [!WARNING]
> On the sample `[1,2,1]` the wrong `<` pop returns `[2,2,1]`, which is visibly wrong. A one-element array catches it faster.

---

## 3. Largest Rectangle In Histogram

**Problem ([LC 84 Largest Rectangle in Histogram](https://leetcode.com/problems/largest-rectangle-in-histogram/)):** bars of width 1; return the area of the largest rectangle inside the histogram.

```text
Input:  heights = [2,1,5,6,2,3]
Output: 10
```

The accepted code is `largestRectangleArea` in `monotonic-stack-queue-recreated.md`.

Argument: the best rectangle has some bar `h[k]` as its height. It extends left and right until a shorter bar. The stack is increasing from bottom to top, so when a bar is popped, the bar below it is the nearest shorter bar on the left and the bar that causes the pop is the nearest shorter bar on the right.

End of input (row 7). Without the trailing zero bar, the final increasing run never pops. `[1]` returns 0, and `[2,3,4]` returns 0 where the answer is 6. The sample passes because the `2` at index 4 pops the bars that form the best rectangle (`5` and `6`, area 10). The bars left on the stack are worth at most 6.

Width (row 8). The width of the popped bar is `i - st.top - 1`, measured after the pop. Writing `i - top` starts the rectangle at the popped bar, which forgets that taller bars to its left were popped earlier and the rectangle covers them. `[3,2]`: the `2` pops the `3` (width 1, area 3). The sentinel then pops the `2` with width `2 - 1 = 1` and area 2. The code returns 3, and two bars of height 2 give 4. The sample passes because its best rectangle starts at the popped bar.

Empty-stack left (rows 9, 10). If the stack is empty after a pop, the popped bar was the shortest so far and extends to index 0. With `left = -1`, `width = i - (-1) - 1 = i`. Setting `left = 0` gives `i - 1` and drops one bar (`[1]` returns 0). Keeping `left = -1` and writing `i - left` gives `i + 1` (`[1]` returns 2).

> [!CAUTION]
> `left = -1` and `width = i - left - 1` are one convention. Change either one and the other must change.

Right bound (row 11). Computing `h[i] * (i - prevSmaller)` when `i` is pushed assumes the rectangle ends at `i`, so a bar never extends right. `[2,3]`: the `2` at index 0 gets width 1 (area 2), and the `3` at index 1 gets width 1 (area 3). The best is 3, but height 2 over both bars gives 4. The sample returns 6 where the answer is 10.

Stack order (row 12). A decreasing stack answers next greater, so its pops report taller neighbours. A taller neighbour does not limit a rectangle. `[0,1]` gives 2 where the answer is 1.

Tie (row 13). Popping on `>` or `>=` is safe. With `>=`, a bar popped by an equal bar reports a width that stops at that bar, which is too short. The equal bar that stays has the same left neighbour on the stack, so when it is popped its width covers the whole run and the maximum is still found. A tie is free here because the answer is one maximum. Sum Of Subarray Minimums (section 5) counts every subarray, so a tie must be split there.

A sentinel of `-1` instead of `0` is also safe, because the constraints give `h[i] >= 0`.

`min(h) * n` is the right area only when the shortest bar belongs to the best rectangle. `[0,1]` returns 0 where the answer is 1.

---

## 4. Trapping Rain Water

**Problem ([LC 42 Trapping Rain Water](https://leetcode.com/problems/trapping-rain-water/)):** given non-negative heights, return the total water trapped.

```text
Input:  height = [0,1,0,2,1,0,1,3,2,1,2,1]
Output: 6
```

The accepted code is `trap` in `monotonic-stack-queue-recreated.md`. The stack is non-increasing. A bar taller than the top closes a basin: the popped top is the floor, the new top is the left wall, and `h[i]` is the right wall.

Empty stack (row 14). After the floor is popped there may be no left wall. `[0,1]` pops index 0 and then reads `st[len(st)-1]` on an empty slice. The loop must `break`: water needs a wall on both sides, and the floor bar is the leftmost one.

Water level (rows 15, 16). The water above the floor is `(min(h[left], h[i]) - h[floor]) * width`.

- Row 15 uses `h[left]` as the level. `[2,0,1]` has a wall of 2 on the left and 1 on the right. Water rises to 1 and the width is 1, so the answer is 1. The wrong level gives 2. The sample passes.
- Row 16 uses `wall` where the code should use `wall - h[floor]`. That counts the floor column as water. The sample gives 12 instead of 6.

Width (row 17). The gap between walls is `i - left - 1`. `[1,0,1]`: the gap is one bar, and `i - left` gives 2.

One-sided max (row 18). `water[i] = leftMax - h[i]` ignores whether a wall exists on the right. `[1,0]` has no right wall and traps nothing, and the wrong code reports 1. Water at a column is limited by the lower of the highest wall on each side (pitfall P10).

Two pointers (row 19). The pointer technique moves the side whose current height is smaller, because that side's water level is already decided by its own running max: the other side has a wall at least as tall. Moving the taller side breaks that guarantee. `[0,0,1]` returns 1 where the answer is 0.

Tie (row 20). Popping on `<=` instead of `<` is safe. An equal wall pops as a floor with water height `0`, adds nothing, and the equal wall that replaces it is the same wall for every later basin.

Negative heights (row 21). The stack algorithm is safe. Every water term is a difference of two heights, so adding a constant to the whole array changes nothing. This is the opposite of Container With Most Water, where `min(h) * width` is a product of a height and a width and negative heights break the dominance argument.

---

## 5. Sum Of Subarray Minimums

**Problem ([LC 907 Sum of Subarray Minimums](https://leetcode.com/problems/sum-of-subarray-minimums/)):** sum `min(subarray)` over every contiguous subarray, modulo `1_000_000_007`.

```text
Input:  arr = [3,1,2,4]
Output: 17
```

The accepted code is `sumSubarrayMins` in `monotonic-stack-queue-recreated.md`. Each element owns the subarrays in which it is the minimum. It contributes `a[i] * (i - prev) * (next - i)`, where `prev` is the nearest left index with a strictly smaller value and `next` is the nearest right index with a value less than or equal. In the code, `prev` pops on `>=` and `next` pops on `>`, which is the same split written from the stack's side.

Ownership (rows 22, 23). A subarray with two equal minimums must be counted once. If both sides stop at an equal value, both copies stop each other and nobody owns the subarray that holds both. `[1,1]` has subarrays `[1]`, `[1]`, `[1,1]` and a sum of 3. Both strict gives 2, because `[1,1]` has no owner. Both non-strict gives 4, because both copies own it.

> [!IMPORTANT]
> Ties need one strict side and one non-strict side. In this code the rightmost minimum owns a subarray with equal minimums. Swapping the two comparators makes the leftmost own it, which is also correct.

The sample `[3,1,2,4]` has no repeated value, so both wrong versions return 17.

Compare with Largest Rectangle (section 3), where the answer is a maximum and an overlap only repeats a candidate.

Count (row 24). The number of subarrays that contain `i` inside `(prev, next)` is `(i - prev) * (next - i)`. `next - prev` is the width of the region, not the number of subarrays in it. `[1]` gives 2 where the answer is 1.

Negative values (row 25). The contribution formula still holds, because a subarray's minimum is a real number. The break is the modulo: Go's `%` keeps the sign of the dividend, so `-2 % mod` is `-2`. A non-negative result needs `((x % mod) + mod) % mod`. LC 907 guarantees `arr[i] >= 1`, so the plain `%` is correct there. A variant that allows negative values needs the fix.

Overflow: `a[i] * left * right` with `a[i], left, right <= 3 * 10^4` is below `2.7 * 10^13`. That needs a 64-bit integer. Go's `int` is 64-bit on the usual targets; an `int32` language must convert before multiplying.

---

## 6. Sliding Window Maximum

**Problem ([LC 239 Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/)):** return the maximum of every window of length `k`.

```text
Input:  nums = [1,3,-1,-3,5,3,6,7], k = 3
Output: [3,3,5,5,6,7]
```

The accepted code is `maxSlidingWindow` in `monotonic-stack-queue-recreated.md`. The deque holds indexes with decreasing values. The back pops dominated indexes. The front pops expired indexes. The answer is `a[dq[0]]`.

Expiry (rows 26, 27). Index `j` is inside the window ending at `i` when `j > i - k`. It has expired when `j <= i - k`. Writing `j < i - k` keeps one extra element, so the window has `k + 1` entries. Never expiring the front is the same bug with no bound at all. `[0,-2]`, `k=1`: the window at `i = 1` is just `-2`. The old `0` is still at the front, so the output is `[0,0]`.

> [!WARNING]
> Both versions return the right answer on the LeetCode sample, because the one extra element is never the maximum there. Test with a maximum that leaves the window while a smaller value arrives.

This is pitfall P15: the two exits are independent, and dropping the front exit is not repaired by the back pops.

Emit (row 28). A window is full when `i >= k - 1`. Using `i >= k` skips the first window. `[-2]`, `k=1` emits nothing. Using `i >= k - 2` emits one extra partial window (`[-2,-2]`, `k=2` returns two answers where one is right).

Deque order (row 29). The back pops an older value that is smaller than the new one: it leaves the window first and is smaller, so it can never be the maximum again. That leaves a decreasing deque. An increasing deque pops larger older values, which answers the window minimum. `[-2,0]`, `k=2` returns `[-2]`.

One running max (row 30). Keeping a single maximum and its index is not enough: when the maximum expires, the second best is not stored. `[1,0,-2]`, `k=2`: the window `[0,-2]` has maximum 0, but the stored state was reset to `-2`. The deque is the minimal state that keeps the next candidate.

Tie on values (row 31). Popping on `<=` or `<` returns the same values. With `<`, equal values stay in the deque and the older one expires first, which leaves the newer one. With `<=`, the older one is dropped immediately, which is safe because the newer one lives longer.

Tie on indexes (row 32). Popping on `<=` is not safe when the question asks for the leftmost index of the maximum. `[-2,-2]`, `k=2`: the leftmost maximum is index 0, and the `<=` deque keeps index 1. With `<` the leftmost equal index stays at the front.

Negative values. Verified safe for values in `{-2,0,1,3}`. Only comparisons are used. The accepted code returns `nil` for `k <= 0` or `k > n`, because no full window exists.

A heap with lazy deletion also solves this in `O(n log n)`. It is correct. The deque is `O(n)` because each index enters and leaves once.

---

## 7. Shortest Subarray With Sum At Least K

**Problem ([LC 862 Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/)):** return the length of the shortest non-empty subarray whose sum is at least `k`, or `-1`. Values can be negative.

```text
Input:  nums = [1], k = 1
Output: 1
```

```text
Input:  nums = [2,-1,2], k = 3
Output: 3
```

The accepted code is `shortestSubarray` in `monotonic-stack-queue-recreated.md`. It keeps a deque of prefix-sum indexes, increasing in prefix value.

Argument: with negative values the window sum is not monotonic, so a shrink-window pointer cannot decide when to move. Prefix sums turn the question into: find `j < i` with `p[i] - p[j] >= k` and `i - j` smallest. Two facts allow discarding indexes:

- If `p[i] - p[j] >= k`, then `j` is done. A later `i' > i` gives a longer subarray from the same `j`. Pop it from the front.
- If `p[j] >= p[i]` with `j < i`, then `j` is dominated. `i` is closer to every future endpoint and has a prefix at most as large, so any `i'` that works with `j` also works with `i`. Pop `j` from the back.

Two pointers (row 33). Grow `r`, shrink `l` while the sum is at least `k`. This is the sliding-window template, and it needs non-negative values: extending the window never lowers the sum, and shrinking never raises it. `[-2,1]`, `k=1`: after `r = 0` the sum is `-2`, after `r = 1` it is `-1`, and the code returns -1. The subarray `[1]` exists. The window has to drop the `-2` to see it, and the shrink loop only runs when the sum is already large enough. Verified: the same code is safe on every array of values in `{1,2,3}`, and safe with zeros allowed.

Raw values (row 34). A deque of raw values has no meaning for a sum over a range. `[1,1]`, `k=2` has the answer 2 and the code returns -1. The sum of a range is a difference of two prefix values, so the deque has to hold prefixes.

Prefix start (row 35). `p[0] = 0` is a valid left end: a subarray that starts at index 0. Starting the loop at `i = 1` pushes `p[1]` first and never offers `p[0]`. `[1]`, `k=1` returns -1.

Back pop (row 36). With no back pop the deque is not sorted, and the front check only looks at the oldest index. `[-2,1]`, `k=1`, prefixes `[0,-2,-1]`: at `i = 2` the front is index 0 with `-1 - 0 = -1`, which is too small, and the check stops. Index 1 would give `-1 - (-2) = 1 >= 1`. The back pop would have removed index 0 when `p[1] = -2` arrived, because `p[0] = 0 >= -2`.

Front pop (row 37). Several indexes can be satisfied by the same `i`. `if` removes one. `[1,2]`, `k=2`, prefixes `[0,1,3]`: at `i = 2`, index 0 gives length 2 and is popped. The code leaves, and index 1 (`3 - 1 = 2`, length 1) is never checked. The result is 2; the right answer is 1. Use `for`.

> [!NOTE]
> The sample `[2,-1,2]`, `k=3` returns 3 for the code without the back pop and for the `if` version. The sample only has one satisfying pair.

Tie (row 38). Back pop on `>` instead of `>=` keeps equal prefixes. Verified safe for values in `-2..3`, length up to 7. The deque is then non-decreasing instead of strictly increasing, and both ends still work.

Overflow: prefix sums reach `|nums| * n`, which is `10^5 * 10^5 = 10^10` and exceeds 32 bits. Use a 64-bit prefix array.

When all values are non-negative, prefixes never decrease, so the back pop fires only on equal prefixes (zeros) and the deque behaves like the sliding-window pointer pair.

---

## 8. Wrong Versions The Sample Accepts

These return the right answer on the LeetCode sample used in this note and fail on a smaller input found by the search.

| Problem | Wrong version | Sample result | Smallest failing input |
|---|---|---|---|
| Daily Temperatures | pop on `<=` | passes | `[0,0]` |
| Daily Temperatures | right to left, pop on `<` | passes | `[1,1]` |
| Largest Rectangle | no sentinel | passes | `[1]` |
| Largest Rectangle | width `i - top` | passes | `[3,2]` |
| Largest Rectangle | `left = 0` for empty stack | passes | `[1]` |
| Trapping Rain | wall is `h[left]` only | passes | `[2,0,1]` |
| Sum Of Subarray Minimums | both sides strict or both non-strict | passes | `[1,1]` |
| Sliding Window Max | expiry `dq[0] < i-k` | passes | `[0,-2]`, `k=1` |
| Sliding Window Max | front never expires | passes | `[0,-2]`, `k=1` |
| Shortest Subarray | no back pop | passes | `[-2,1]`, `k=1` |
| Shortest Subarray | front `if` | passes | `[1,2]`, `k=2` |

---

## 9. Checklist

```text
1. What does the stack wait for? That fixes increasing or decreasing.
2. Is the answer a value or a distance? Distance needs indexes.
3. Does the answer say "strictly"? Then an equal element must not resolve.
4. Do ties need one owner (counting) or any owner (max/min)?
5. Left to right pops the element being answered. Right to left pops a rejected candidate. Does the comparator match?
6. Can an element be answered only by something that never arrives? Sentinel, cleanup, or default.
7. Is the default a value the answer can also take? Use a marker outside the range.
8. Empty stack after a pop: is left -1 and is width i - left - 1?
9. Expiry: j <= i - k, and does the front exit run on every step?
10. Window full: i >= k - 1.
11. Negative values: is the argument built from comparisons only, or from a monotonic sum?
12. Prefix sums: include p[0], use 64 bits, and pop the front with for, not if.
```
