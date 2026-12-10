# DSA Problem-Solving Rules from Audits

## Choosing what to rule out

- Before moving a pointer, name every candidate that move skips and why none can win. In Container With Most Water, keeping the shorter wall and moving the other wall inward reduces width while keeping the same upper bound on height. Only the shorter wall is ruled out by that argument. [Two pointers](two-pointers.md)
- When a window threshold tells you which end to move, check what each move does to the tested quantity. To find the shortest subarray with sum at least 1, growing `[-1, 1]` from index 0 never reaches 1, yet removing the leading `-1` gives a valid `[1]`. With nonnegative values, shrinking can only lower the sum or leave it unchanged, so it makes sense to shrink only while valid. [Sliding windows](sliding-window.md)
- To justify a greedy choice, swap it into an optimal solution at the first difference. Check that the remaining choices stay feasible and the objective is at least as good. When maximizing the number of non-overlapping intervals, taking the earliest finish leaves at least as much room for every later interval. [Interval scheduling](merge-intervals-line-sweep.md)
- For a first-true binary search, write `ok(x)` and prove it has a `false … false, true … true` shape. For an array of length `n`, start with `lo = 0, hi = n`. While `lo < hi`, use `hi = mid` on true and `lo = mid + 1` on false. A return of `n` means no index passed. The predicate can also test whether a proposed answer is feasible. [Binary search](binary-search.md)

## Counting each result once

- When pairing a prefix with an earlier prefix, look up the partner before inserting the current prefix. Seed the empty prefix so ranges starting at index 0 can match. For subarray sum 0, `[0]` should count once. Inserting first pairs the current prefix with itself as well. [Hashing](hashing.md) · [Bitmasks](bitmask.md)
- For an integer statistic, count exactly `k` as `atMost(k) - atMost(k-1)` when the at-most counts are easier. For distinct values, each at-most window gives you all valid starts for a given right endpoint. Subtraction removes all starts with fewer than `k` distinct values. [Sliding windows](sliding-window.md)
- If each subarray contributes through one minimum or maximum, give ties a single owner. For minima, use a strictly smaller boundary on one side and a smaller-or-equal boundary on the other. On `[1, 1]`, two strict boundaries let both positions claim the whole subarray. [Monotonic stacks](monotonic-stack-queue-recreated.md)
- When counting ways to achieve the best score, replace the count on a better score and add to it on a tie. Counts from an earlier, worse score describe a different result. [LIS](dynamic-programming/07-lis.md)

## Keeping enough state for the next move

- If two paths reach the same node with different legal moves left, include that difference in the state. A cheaper route to a city can use up the flight budget. Track `(city, flightsUsed)` so it cannot erase a costlier route that can still reach the destination. [Shortest paths](graphs/03-shortest-paths.md)
- In Dijkstra with nonnegative weights, finalize a distance when its current entry comes off the min-heap. An early direct edge of cost 5 can be beaten by two edges of cost 1 each. You can stop early when you pop the destination's current entry. [Priority queues](priority-queue.md)
- For a heap that keeps the best `k` entries, put the weakest kept entry at the root. The root is the one to evict when size exceeds `k`. To keep the `k` largest values, use a min-heap. [Priority queues](priority-queue.md)
- Save unread data before overwriting it. With padding at the end of an in-place sorted merge, fill from the back. When reversing a linked list, save `next` before changing the link. [Two pointers](two-pointers.md) · [Linked lists](linked-list.md)
- When backtracking mutates shared state, restore it before trying the next sibling. Copy a path when saving it as an answer if later steps will reuse its buffer. [Backtracking](recursive-patterns.md)

## Building a recurrence

- Compare complete transitions. If each predecessor has its own cost to reach the current state, minimize `dp[prev] + cost(prev, cur)` across eligible predecessors. The cheapest predecessor so far can have the most expensive next step. [1D DP](dynamic-programming/01-1d.md)
- For one-array knapsack with positive weights and one pass per item, scan capacities down for one use and up for reuse. Scanning down reads the previous item's result. Scanning up lets the current item build on itself. A single weight-3 item and capacity 6 exposes the difference. [Knapsack and coin change](dynamic-programming/03-subsequences.md)
- When counting with unlimited coins, put coins outside to count combinations and amounts outside to count sequences. With coins `[1, 2]` and target 3, the two orders give 2 and 3 because the second counts `1+2` and `2+1` separately. [Knapsack and coin change](dynamic-programming/03-subsequences.md)
- In tree DP, distinguish a result that can still extend to the parent from a complete answer. A path through a node may use both child branches. A path returned to the parent can use at most one because its other edge goes to the parent. [Tree DP](dynamic-programming/11-tree.md)
- If removing the split point would let the two remaining sides interact, try choosing the last action in the interval. In Burst Balloons, the last balloon stays in place while both sides are solved, so each side has a fixed boundary. [Interval DP](dynamic-programming/08-partition.md)
