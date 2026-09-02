# Merge Intervals And Line Sweep In Go

Audience: senior and staff interviews
Language: Go 1.22
Goal: learn interval problems as a sequence of state changes over ordered boundaries.

This note is intentionally bottom-up:

```text
boundary events -> one small state change -> problem family created -> code delta -> full Go solution
```

Source scan used:

- [Mastering the Sweep Line Algorithm: From LeetCode to Real-World](https://medium.com/@hanxuyang0826/mastering-the-sweep-line-algorithm-from-leetcode-to-real-world-a3ae111e61bb) for the event-array intuition and scheduling framing.
- [LeetCode Discuss: Line Sweep Algorithms](https://leetcode.com/discuss/post/2166045/line-sweep-algorithms-by-c0d3m-8ebq/) for the broader sweep-line problem surface.
- LeetCode GraphQL scrape on 2026-05-13:
  - `question(titleSlug: "merge-intervals")` similar questions.
  - `questionList(filters: { tags: ["line-sweep"] })`.
  - `questionList(filters: { searchKeywords: "interval" })`.
  - selected ordered-set/calendar/range problems whose titles or tags make them interval problems.

Important scrape finding:

```text
LeetCode does not have one canonical "intervals" topic tag.
Merge Intervals itself is tagged Array + Sorting, while several true interval problems are tagged
Sweep Line, Ordered Set, Heap, Prefix Sum, Greedy, Binary Search, or Segment Tree.
```

So the practice list below is curated by invariant, not by one LeetCode tag.

---

## 0. Put Every Boundary On One Timeline

An interval only changes the world at two coordinates:

```text
at start: something becomes active
at end:   something stops being active
```

Line sweep turns intervals into boundary events, sorts them, then walks left to right.
Read the visual in two passes: first create the event row, then sweep that row to decide where covered time starts and ends.

![Split intervals into sorted events](assets/merge-intervals-line-sweep/00-split-sort-events.svg)

![Sweep active count into merged output](assets/merge-intervals-line-sweep/00-sweep-count-output.svg)

Base event shape:

```go
type Event struct {
	x     int
	delta int
}
```

Base skeleton:

```go
events := make([]Event, 0, len(intervals)*2)
for _, interval := range intervals {
	events = append(events, Event{x: interval[0], delta: +1})
	events = append(events, Event{x: interval[1], delta: -1})
}
sort.Slice(events, func(i, j int) bool {
	return events[i].x < events[j].x
})

active := 0
for _, event := range events {
	active += event.delta
	// read answer from active
}
```

The invariant:

```text
Between two neighboring event coordinates, active is constant.
Therefore every answer about coverage or overlap can only change at an event coordinate.
```

From this one primitive, changing what you read from `active` creates the first problem family:

| State read from sweep | Problems created |
|---|---|
| `active > 0` | Merge Intervals by sweep: output regions covered by at least one interval |
| `active == 0` between covered blocks | Employee Free Time: output gaps between busy regions |
| `max(active)` | Meeting Rooms II / Groups: output peak overlap |
| `active > capacity` | Car Pooling: reject when running load exceeds capacity |

Problem this creates: given intervals on a timeline, determine the merged union, the peak overlap, or the uncovered gaps.

## 1. First Decide What Touching Means

Sometimes the whole problem is decided by what happens at one shared endpoint. The first change is not a data structure change. It is a meaning change.

At the same coordinate, should an end happen before a start, or should a start happen before an end?

![Boundary tie rules](assets/merge-intervals-line-sweep/01-boundary-ties.svg)

Closed merge intervals:

```text
[1,4] and [4,5] overlap at point 4.
At coordinate 4, process start before end so active never falls to 0.
```

Half-open meeting intervals:

```text
[1,4) and [4,5) do not overlap.
At coordinate 4, process end before start so the room is reusable.
```

Code delta from the base skeleton:

```diff
 sort.Slice(events, func(i, j int) bool {
-    return events[i].x < events[j].x
+    if events[i].x != events[j].x {
+        return events[i].x < events[j].x
+    }
+    return events[i].delta > events[j].delta // closed merge: start before end
 })
```

For meeting rooms:

```diff
- return events[i].delta > events[j].delta
+ return events[i].delta < events[j].delta // half-open meetings: end before start
```

Problem set created:

- Merge Intervals ([LeetCode 56](https://leetcode.com/problems/merge-intervals/)): merge `[1,4]` and `[4,5]` into `[1,5]` because closed intervals share endpoint `4`.
- Meeting Rooms ([LeetCode 252](https://leetcode.com/problems/meeting-rooms/)): decide whether a person can attend all meetings, where `[1,4)` and `[4,5)` do not conflict.
- Divide Intervals Into Minimum Number of Groups ([LeetCode 2406](https://leetcode.com/problems/divide-intervals-into-minimum-number-of-groups/)): place inclusive intervals into the fewest groups, so `[1,4]` conflicts with `[4,6]`.

Problem this creates: given intervals that touch at one endpoint, decide whether they should be treated as connected or separate.

## 2. Turn Active Count Into Merged Blocks

Sometimes you will be asked not just whether intervals overlap, but what the final covered timeline looks like. The base sweep only tells you how many intervals are active. Merge Intervals needs something more concrete: the actual block of timeline that is currently covered.

So the change is: keep the count, but also remember where the current covered block began.

```text
componentStart = coordinate where active changes 0 -> positive
emit [componentStart, x] when active changes positive -> 0
```

![Covered component sweep](assets/merge-intervals-line-sweep/02-covered-component.svg)

Code delta:

```diff
 active := 0
+componentStart := 0
+res := [][]int{}
 for _, event := range events {
+    if active == 0 && event.delta > 0 {
+        componentStart = event.x
+    }
     active += event.delta
+    if active == 0 {
+        res = append(res, []int{componentStart, event.x})
+    }
 }
```

Problem set created:

- Merge Intervals by line sweep ([LeetCode 56](https://leetcode.com/problems/merge-intervals/)): return the union of all input intervals.
- Summary Ranges ([LeetCode 228](https://leetcode.com/problems/summary-ranges/)): continuously report disjoint ranges after numbers arrive from a stream.
- Covered ranges in a bounded domain: return the portions of a fixed range covered by at least one interval.

Problem this creates: given closed intervals, return the smallest sorted list of intervals that covers every input point.

Why line sweep solves it:

```text
While active > 0, the number line is covered by at least one interval.
When active returns to 0, no active interval can extend the current component.
```

## 3. Shortcut For Merge: Keep The Last Merged Block

Sometimes the prompt is the classic Merge Intervals problem: just return the union, no peak count, no query points, no online updates. In that case, you can simplify the event sweep. Plain Merge Intervals does not need to physically split every interval into events.

Because every interval has a start and an end, sorting by start gives the same connected blocks with less machinery. Instead of tracking `active`, keep the last merged block in the answer and decide whether the next interval extends it.

![Start sorted last-block merge](assets/merge-intervals-line-sweep/03-last-merged-block.svg)

Invariant:

```text
res is sorted and non-overlapping.
Only res[len(res)-1], the last merged block, can still grow.
If next.start > lastBlock.end, that last block is finished forever.
```

Code delta from event sweep:

```diff
-events := split every interval into (start,+1), (end,-1)
-sort.Slice(events, byCoordinateThenTie)
-active := 0
-for _, event := range events { open/close component }
+sort.Slice(intervals, byStart)
+for _, interval := range intervals {
+    if interval.start <= last.end {
+        last.end = max(last.end, interval.end)
+    } else {
+        append a new merged block
+    }
+}
```

Problem set created:

- Merge Intervals ([LeetCode 56](https://leetcode.com/problems/merge-intervals/)): sort intervals and merge every overlapping/touching block.
- Insert Interval ([LeetCode 57](https://leetcode.com/problems/insert-interval/)): insert one new interval into an already sorted disjoint list.
- Count Ways to Group Overlapping Ranges ([LeetCode 2580](https://leetcode.com/problems/count-ways-to-group-overlapping-ranges/)): first merge overlapping ranges, then count independent merged blocks.
- Count Days Without Meetings ([LeetCode 3169](https://leetcode.com/problems/count-days-without-meetings/)): merge meeting days, then count days outside the merged busy blocks.
- Minimize Connected Groups by Inserting Interval ([LeetCode 3323](https://leetcode.com/problems/minimize-connected-groups-by-inserting-interval/)): find how one inserted interval can connect existing merged groups.

Problem this creates: given unsorted intervals, merge all overlapping intervals and return sorted disjoint intervals.

This is still the sweep idea, compressed:

```text
start-sorted interval scan = event sweep where you only care about connected components,
not the exact overlap depth inside the component.
```

## 4. Insert One Interval Into An Already Clean List

Sometimes you will be given a stronger input guarantee: the existing list is already sorted and disjoint, and only one new interval arrives.

That input guarantee removes the global sort. Instead of comparing every interval against an output list, let the new interval grow as it absorbs anything it overlaps.

The new interval splits the scan into three zones:

```text
left:    intervals ending before new.start
middle: intervals overlapping new
right:   intervals starting after merged new.end
```

![Insert interval three zones](assets/merge-intervals-line-sweep/04-insert-three-zones.svg)

Code delta from Merge Intervals:

```diff
-sort.Slice(intervals, byStart)
-for each interval:
-    compare with last output interval
+i := 0
+copy all intervals with interval.end < new.start
+absorb all intervals with interval.start <= new.end
+append merged new interval
+copy the remaining right side
```

Problem set created:

- Insert Interval ([LeetCode 57](https://leetcode.com/problems/insert-interval/)): insert one interval into a clean list and merge only the intervals it touches.
- One-off calendar insertion: place a new appointment into an already clean schedule.
- Minimize Connected Groups by Inserting Interval ([LeetCode 3323](https://leetcode.com/problems/minimize-connected-groups-by-inserting-interval/)): use one new interval to connect as many existing groups as possible.

Problem this creates: given a sorted disjoint list and one new interval, insert it so the result remains sorted and disjoint.

Why not line sweep here:

```text
Appending the new interval and re-sorting works, but throws away the strongest input guarantee.
The clean-list invariant gives an O(n) three-zone scan.
```

## 5. Count Peak Overlap For Rooms And Groups

Sometimes the output is not the merged timeline at all. If the prompt asks "how many at once?", do not emit intervals.

Keep the running `active` count and track its maximum. This changes the output from "which blocks are covered?" to "how crowded does the timeline ever get?"

![Counter sweep for peak overlap](assets/merge-intervals-line-sweep/04-counter-peak.svg)

Code delta from covered component:

```diff
-componentStart := 0
-res := [][]int{}
+best := 0
 for _, event := range events {
-    if active == 0 && event.delta > 0 { componentStart = event.x }
     active += event.delta
-    if active == 0 { res = append(res, []int{componentStart, event.x}) }
+    if active > best { best = active }
 }
-return res
+return best
```

Problem set created:

- Meeting Rooms II ([LeetCode 253](https://leetcode.com/problems/meeting-rooms-ii/)): return how many rooms are needed at the busiest moment.
- Divide Intervals Into Minimum Number of Groups ([LeetCode 2406](https://leetcode.com/problems/divide-intervals-into-minimum-number-of-groups/)): return the maximum number of inclusive intervals that overlap.
- My Calendar III ([LeetCode 732](https://leetcode.com/problems/my-calendar-iii/)): after each booking, return the maximum booking depth seen so far.
- Maximum Population Year ([LeetCode 1854](https://leetcode.com/problems/maximum-population-year/)): find the year with the largest active population.
- Maximum Team Size with Overlapping Intervals ([LeetCode 3893](https://leetcode.com/problems/maximum-team-size-with-overlapping-intervals/)): find the largest set of intervals sharing a common time.

Problem this creates: given intervals, return the maximum number of intervals active at the same time.

Boundary detail:

```text
Meeting Rooms II uses half-open intervals: [start,end).
Divide Intervals Into Groups uses inclusive intervals: [left,right], so an interval ending at 4
conflicts with one starting at 4. Model the end event at right+1.
```

## 6. Dense Timelines: Use A Difference Array

Sometimes the coordinates are small integers, like stops `0..1000` or flights `1..n`. If coordinates are small and bounded, they could be represented as arrays indexes. the array index already gives sorted order. 

So Instead of creating event objects `{x, delta int}` and sorting event objects, write the event changes directly into an array. This is the same sweep, but the coordinate system in the form of arrays indexes itself provides the order.

```text
diff[start] += weight
diff[end]   -= weight
prefix sum diff left to right
```

![Difference array sweep](assets/merge-intervals-line-sweep/05-difference-array.svg)

Code delta from event sweep:

```diff
-events := append(events, Event{x:start, delta:+w}, Event{x:end, delta:-w})
-sort.Slice(events, byX)
-for _, event := range events { active += event.delta }
+diff[start] += w
+diff[end] -= w
+for x := range diff { active += diff[x] }
```

Problem set created:

- Car Pooling ([LeetCode 1094](https://leetcode.com/problems/car-pooling/)): add passengers at pickup stops, remove them at drop-off stops, and check capacity.
- Corporate Flight Bookings ([LeetCode 1109](https://leetcode.com/problems/corporate-flight-bookings/)): add seats to every flight in an inclusive booking range.
- Range Addition ([LeetCode 370](https://leetcode.com/problems/range-addition/)): apply many range increments and return the final array.
- Points That Intersect With Cars ([LeetCode 2848](https://leetcode.com/problems/points-that-intersect-with-cars/)): count integer points covered by at least one car interval.
- Check if All Integers in a Range Are Covered ([LeetCode 1893](https://leetcode.com/problems/check-if-all-the-integers-in-a-range-are-covered/)): verify every integer in a target range has positive coverage.

Problem this creates: given range updates on a small integer axis, compute the active load or final value at each point.

When not to use it:

```text
If coordinates can be 1e9 and only n boundaries exist, use an event map or sorted event array.
```

## 7. Free Time Is The Gap Between Busy Blocks

Sometimes the prompt asks for where intervals are **not** active. Gaps are the complement of merged busy time.

Do not invent a new algorithm. First merge all busy intervals into busy blocks. Then change only the output: emit the space between one busy block's end and the next busy block's start.

![Gaps as complement of busy time](assets/merge-intervals-line-sweep/06-gap-complement.svg)

Code delta from last-block merge:

```diff
-if start < curEnd {
-    append a new merged busy component
-}
+if start > curEnd {
+    free = append(free, []int{curEnd, start})
+    curEnd = end
+}
```

That `start > curEnd` condition is deliberate. Here we are detecting a **gap**, not detecting overlap:

```text
if start <= curEnd: busy blocks overlap or touch, so extend curEnd if needed
if start > curEnd:  there is free time from curEnd to start
```

If you were writing the merge condition, you would ask `start <= curEnd`.
But this section is changing the output from "append merged busy blocks" to "append the empty space between busy blocks," so the branch fires on the opposite condition: `start > curEnd`.

Problem set created:

- Employee Free Time ([LeetCode 759](https://leetcode.com/problems/employee-free-time/)): merge everyone's busy time, then return the finite gaps between busy blocks.
- Count Days Without Meetings ([LeetCode 3169](https://leetcode.com/problems/count-days-without-meetings/)): merge meeting days, then count days not covered by any meeting.
- Available working windows: inside a fixed workday boundary, return the gaps between occupied intervals.

Problem this creates: given busy intervals, return finite intervals where nobody is busy.

Interview detail:

```text
Do not return free time before the first busy interval or after the last busy interval
unless the prompt gives a global domain boundary.
```

## 8. Two Clean Lists: Walk Both With Two Pointers

Sometimes there are two already-clean interval lists, such as two calendars or two lists of available slots. Two clean interval lists do not need a global event array.

Use two pointers. At each step, the current interval from list A and the current interval from list B are the only pair that can produce the next intersection.

![Two sorted interval streams](assets/merge-intervals-line-sweep/07-two-cursors.svg)

Current pair:

```text
a = firstList[i]
b = secondList[j]
overlap = [max(a.start,b.start), min(a.end,b.end)]
```

Move the interval that ends first.

Code delta from one last-block scan:

```diff
-for _, interval := range intervals {
-    compare interval with the last merged block
-}
+for i < len(A) && j < len(B) {
+    lo := max(A[i].start, B[j].start)
+    hi := min(A[i].end, B[j].end)
+    if lo <= hi { emit [lo,hi] }
+    advance the interval with smaller end
+}
```

Problem set created:

- Interval List Intersections ([LeetCode 986](https://leetcode.com/problems/interval-list-intersections/)): return every overlap between two sorted disjoint interval lists.
- Meeting Scheduler ([LeetCode 1229](https://leetcode.com/problems/meeting-scheduler/)): return the earliest overlap long enough for a requested duration.
- Multiple sorted availability streams: generalize the same idea to find common available time.

Problem this creates: given two sorted disjoint interval lists, return every interval where both lists are active.

Call it correctly:

```text
Yes, this can be solved with sweep line:
split both lists into tagged events, track whether list A is active and list B is active,
and emit regions where both are active.

But because both lists are already sorted and disjoint, two pointers use that guarantee directly.
It is simpler, avoids event tie bugs, and runs in O(n+m).
```

## 9. Point Queries: Keep The Best Active Interval In A Heap

Some prompts ask:

```text
At query q, which active interval is best?
```

Now the sweep line carries a heap of active intervals. The count alone is not enough because the query asks for the smallest, tallest, cheapest, or otherwise best interval among the active ones.

![Offline query sweep with heap](assets/merge-intervals-line-sweep/08-heap-query-sweep.svg)

Invariant:

```text
Before answering query q:
1. every interval with start <= q has been pushed
2. every interval with end < q has been popped
3. heap root is the best active interval by the prompt metric
```

Code delta from peak counter:

```diff
-active += delta
-best = max(best, active)
+push intervals whose start <= query
+pop intervals whose end < query
+answer from heap root
```

Problem set created:

- Minimum Interval to Include Each Query ([LeetCode 1851](https://leetcode.com/problems/minimum-interval-to-include-each-query/)): for each query point, return the smallest interval covering it.
- Smallest Range Covering Elements from K Lists ([LeetCode 632](https://leetcode.com/problems/smallest-range-covering-elements-from-k-lists/)): keep one active candidate from each list and minimize the covered range.
- Skyline Problem ([LeetCode 218](https://leetcode.com/problems/the-skyline-problem/)): sweep building edges while a heap tells you the tallest active building.

Problem this creates: for each query point, return the size of the smallest interval containing that point.

Why this is still line sweep:

```text
The sweep coordinate is the query value.
The heap is the active set, not just an active count.
```

## 10. Point Queries: Count Starts And Ends

Sometimes each query only asks for a count, not the best interval itself. This absolutely can be done by line sweep: sort the queries with the interval events, walk left to right, and record the active count at each query.

There is also a shorter offline version. Sort starts and ends separately, then answer each query by binary search. This is still the same event idea: an interval is active at `q` if it has started but has not already ended.

![Endpoint counts by binary search](assets/merge-intervals-line-sweep/09-query-binary-search.svg)

For inclusive intervals `[start,end]`:

```text
active at q = count(starts <= q) - count(ends < q)
```

Code delta from heap query sweep:

```diff
-sort queries and sweep them with a heap
-answer from active heap root
+if you only need counts, drop the heap
+sort starts[]
+sort ends[]
+for each query q:
+    answer = upper_bound(starts, q) - lower_bound(ends, q)
```

Problem set created:

- Number of Flowers in Full Bloom ([LeetCode 2251](https://leetcode.com/problems/number-of-flowers-in-full-bloom/)): for each person time, count flowers whose inclusive bloom interval contains it.
- Active interval counts at query times: return how many intervals cover each query point.
- Find Right Interval ([LeetCode 436](https://leetcode.com/problems/find-right-interval/)): for each interval, binary-search the smallest start that is at least its end.

Problem this creates: for each query time, return how many closed intervals contain it.

Call it correctly:

```text
This is line-sweep logic in a binary-search form.
Instead of walking all queries in sorted order, each query asks:
"how many starts have I passed, and how many ends have I passed?"
```

## 11. Choosing Intervals: Switch To End-Sorted Greedy

Sometimes the prompt asks which intervals to keep, not what the timeline looks like.

That is where line sweep stops being the main solution. You can use a sweep to detect overlap, but it will not choose the best interval to keep.

![End sorted interval selection](assets/merge-intervals-line-sweep/10-end-sorted-selection.svg)

Greedy invariant:

```text
Sort by end.
Among all ways to keep the same number of intervals so far,
the greedy set has the smallest possible lastEnd.
```

Code delta from start-sorted merge:

```diff
-sort by start
-if start <= lastBlock.end { lastBlock.end = max(lastBlock.end, end) }
+sort by end
+if start >= lastEnd { keep interval; lastEnd = end }
+else { remove or skip interval }
```

Problem set created:

- Non-overlapping Intervals ([LeetCode 435](https://leetcode.com/problems/non-overlapping-intervals/)): remove the fewest intervals so the remaining intervals do not overlap.
- Minimum Number of Arrows to Burst Balloons ([LeetCode 452](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/)): choose the fewest points that hit all interval balloons.
- Set Intersection Size At Least Two ([LeetCode 757](https://leetcode.com/problems/set-intersection-size-at-least-two/)): choose points so every interval contains at least two chosen points.
- Maximum Number of Events That Can Be Attended ([LeetCode 1353](https://leetcode.com/problems/maximum-number-of-events-that-can-be-attended/)): each day, attend the available event ending soonest.

Problem this creates: given intervals, remove the minimum number so the rest are non-overlapping.

Why not line sweep:

```text
An active counter can tell there is overlap.
It cannot tell which interval should survive.
Selection needs an exchange argument or DP.
```

## 12. Online Bookings: Check Neighbor Intervals

Sometimes intervals are not all available upfront. Offline intervals can be sorted once.

Online intervals arrive one call at a time. If the saved bookings are already sorted and non-overlapping, a new booking can only conflict with the interval immediately before it or immediately after it.

![Online booking neighbor checks](assets/merge-intervals-line-sweep/11-online-neighbors.svg)

Invariant for no-overlap calendars:

```text
bookings are sorted and disjoint.
A new interval can only conflict with its predecessor or successor by start.
```

Code delta from Insert Interval:

```diff
-scan left zone, overlap zone, right zone
+idx := first booking with start >= new.start
+check predecessor end > new.start
+check successor start < new.end
+insert at idx if both checks pass
```

Problem set created:

- My Calendar I: accept a booking only if it does not overlap existing bookings.
- My Calendar II and III: allow limited overlap or return maximum overlap after each booking.
- Range Module: add, remove, and query covered ranges online.
- Count Integers in Intervals: maintain disjoint intervals and return total covered integers.
- Data Stream as Disjoint Intervals: insert numbers one at a time and return merged ranges.
- Amount of New Area Painted Each Day: add painted ranges and report newly covered length each day.

Problem this creates: implement `Book(start,end)` and accept it only if it does not violate previously accepted intervals.

Go note:

```text
Go has no standard TreeMap.
For interview clarity, use a sorted slice first; discuss replacing it with a balanced tree,
treap, skip list, or segment tree when constraints require O(log n) mutation.
```

## 13. Weighted Intervals: Use DP Instead Of Greedy

Sometimes each interval has a value or profit. Weights break earliest-finish greedy.

The change is not "sort harder." The state has to remember the best profit so far, because a short early interval may be much worse than a longer profitable interval.

![Weighted interval scheduling DP](assets/merge-intervals-line-sweep/12-weighted-dp.svg)

DP invariant:

```text
Sort jobs by end.
dp[i] = best profit using the first i jobs.
For job i, binary search how many earlier jobs end <= job.start.
```

Code delta from end-sorted greedy:

```diff
-if job.start >= lastEnd { keep job }
+compatibleCount := first index with end > job.start
+take := dp[compatibleCount] + job.profit
+skip := dp[i]
+dp[i+1] = max(take, skip)
```

Problem set created:

- Maximum Profit in Job Scheduling: choose compatible jobs with maximum total profit.
- Maximum Score of Non-overlapping Intervals: choose a bounded number of non-overlapping intervals for maximum score.
- Weighted activity selection variants: any version where intervals have different values and compatibility matters.

Problem this creates: given jobs with start, end, and profit, choose non-overlapping jobs with maximum total profit.

Why not line sweep:

```text
The sweep sees overlap count.
The objective needs the best compatible profit subset.
```

## 14. Second Dimension: Sweep X, Measure Y

Sometimes the input is rectangles, not intervals. A rectangle changes the world along **two vertical edges**: its left edge turns a y-interval on, its right edge turns it off. That is the same open/close event as before, except each event now carries a whole y-interval instead of a `+1/-1` scalar.

![Rectangle becomes two vertical edge events](assets/merge-intervals-line-sweep/14-rect-to-x-events.svg)

So the outer loop does not change: sort the vertical edges by x and walk left to right. What changes is the state you keep at each event. Between two neighboring x-events the active set of y-intervals is constant, so within that vertical slab the covered height is constant too.

The invariant:

```text
Between two neighboring x coordinates, the active set of y-intervals does not change.
So the slab is a fixed shape, and it contributes (covered y) x (delta x) to the answer.
```

![Sweep x and measure covered y per slab](assets/merge-intervals-line-sweep/14-sweep-measure-y.svg)

The key move: the y-measure is just a **1D problem run inside the slab**. Covered y-length is the §2 union merge; the tallest active edge is the §5 peak. The second dimension adds no new idea, it nests the 1D sweep you already have.

Code delta from the §5 peak counter:

```diff
-active := 0                       // a scalar count
-for _, event := range events {
-    active += event.delta
-    if active > best { best = active }
-}
+active := [][2]int{}              // the set of active y-intervals
+for _, e := range xEvents {       // events sorted by x
+    if e.x > prevX {
+        area += coveredY(active) * (e.x - prevX)   // 1D measure on the y-axis
+        prevX = e.x
+    }
+    if e.open { add e.yInterval } else { remove e.yInterval }
+}
```

Just like §0, changing what you read off the active y-set spins up a different problem:

![Three problems from one x-sweep](assets/merge-intervals-line-sweep/14-three-y-readings.svg)

| What you read on y | Problem created |
|---|---|
| union length of active y-intervals | Rectangle Area II: total area of the union |
| max top of active y-intervals | The Skyline Problem: emit a contour point when the max changes |
| does the active set tile `[ymin,ymax]` exactly and once | Perfect Rectangle: do the pieces form an exact cover |

Problem set created:

- Rectangle Area II: sweep x; per slab add `coveredY × Δx`, where `coveredY` is the §2 union merge run on the active y-intervals.
- The Skyline Problem: sweep x; keep active heights in a max-heap; whenever the heap top changes, the contour has a key point at the current x.
- Perfect Rectangle: sweep x; in every slab the active y-intervals must tile `[ymin,ymax]` with no gap and no overlap, otherwise the cover is not exact.

Problem this creates: given axis-aligned rectangles, compute the area of their union, their outer skyline, or whether they tile a region exactly.

One template choice matters here: where do you store the x-events?

![Priority queue batches ties, a vector must order them](assets/merge-intervals-line-sweep/14-pq-vs-vector.svg)

```text
Heap of events by x: pop every event sharing the same x in one batch, apply all of them,
then read the measure once. Tie order between open and close is irrelevant. (Skyline.)

Sorted vector read one at a time: the measure is read after each event, so the tie rule must
live in the comparator, e.g. open before close at equal x. (Rectangle Area II.)
```

Why this is still line sweep:

```text
The sweep coordinate is still x and you still walk open/close events left to right.
Only the per-event state grew from a counter to a 1D measure over the active y-intervals.
```

Geometry note:

```text
True computational-geometry sweeps (closest pair of points, segment intersection, convex hull
via 587 Erect the Fence) also sweep a line, but they need orientation and distance primitives.
They are a separate topic from this interval-and-rectangle note.
```

## 15. How To Choose The Pattern

![Merge interval pattern map](assets/merge-intervals-line-sweep/13-pattern-map.svg)

Use this table under pressure.

| Prompt asks for | Main state | Pattern |
|---|---|---|
| merged coverage | covered block or last merged block | line sweep or start-sort merge |
| insert one interval into clean list | one growing new interval | three-zone scan |
| remove one interval from clean list | local split | interval subtraction |
| peak overlap | active counter | event sweep / min heap |
| dense range updates | prefix sum over diff array | difference array |
| common gaps | merged busy blocks | complement of busy union |
| two clean lists | two current intervals | two pointers |
| best interval for each query point | active heap | offline query sweep |
| count active intervals per query | sorted starts and ends | binary search |
| choose max compatible subset | last kept end | end-sorted greedy |
| online insert/query | predecessor/successor or delta map | ordered structure / segment tree |
| weighted compatible subset | DP over end order | binary search + DP |
| rectangle union / skyline / exact cover | active y-intervals as a measure or max-heap | 2D sweep: sweep x, measure y |

## 16. LeetCode Problem Surface From Scrape

The scrape was noisy because `searchKeywords: "interval"` returns both true interval problems and unrelated words like "integer" and "interleaving". This is the curated interval surface after filtering by title, tags, and known interval mechanics.

| Pattern | LeetCode problems |
|---|---|
| Start-sort union | [56 Merge Intervals](https://leetcode.com/problems/merge-intervals/), [57 Insert Interval](https://leetcode.com/problems/insert-interval/), [2580 Count Ways to Group Overlapping Ranges](https://leetcode.com/problems/count-ways-to-group-overlapping-ranges/), [3169 Count Days Without Meetings](https://leetcode.com/problems/count-days-without-meetings/), [3323 Minimize Connected Groups by Inserting Interval](https://leetcode.com/problems/minimize-connected-groups-by-inserting-interval/) |
| Interval subtraction / coverage | [1272 Remove Interval](https://leetcode.com/problems/remove-interval/), [1288 Remove Covered Intervals](https://leetcode.com/problems/remove-covered-intervals/), [2848 Points That Intersect With Cars](https://leetcode.com/problems/points-that-intersect-with-cars/) |
| Two sorted streams | [986 Interval List Intersections](https://leetcode.com/problems/interval-list-intersections/), [1229 Meeting Scheduler](https://leetcode.com/problems/meeting-scheduler/) |
| Peak overlap | [252 Meeting Rooms](https://leetcode.com/problems/meeting-rooms/), [253 Meeting Rooms II](https://leetcode.com/problems/meeting-rooms-ii/), [2406 Divide Intervals Into Minimum Number of Groups](https://leetcode.com/problems/divide-intervals-into-minimum-number-of-groups/), [3893 Maximum Team Size with Overlapping Intervals](https://leetcode.com/problems/maximum-team-size-with-overlapping-intervals/) |
| Difference array / prefix sweep | [370 Range Addition](https://leetcode.com/problems/range-addition/), [1094 Car Pooling](https://leetcode.com/problems/car-pooling/), [1109 Corporate Flight Bookings](https://leetcode.com/problems/corporate-flight-bookings/), [2021 Brightest Position on Street](https://leetcode.com/problems/brightest-position-on-street/) |
| Free gaps | [759 Employee Free Time](https://leetcode.com/problems/employee-free-time/), [3169 Count Days Without Meetings](https://leetcode.com/problems/count-days-without-meetings/) |
| Query sweep with heap | [1851 Minimum Interval to Include Each Query](https://leetcode.com/problems/minimum-interval-to-include-each-query/) |
| 2D sweep (sweep x, measure y) | [218 The Skyline Problem](https://leetcode.com/problems/the-skyline-problem/), [850 Rectangle Area II](https://leetcode.com/problems/rectangle-area-ii/), [391 Perfect Rectangle](https://leetcode.com/problems/perfect-rectangle/) |
| Endpoint binary search | [2251 Number of Flowers in Full Bloom](https://leetcode.com/problems/number-of-flowers-in-full-bloom/), [436 Find Right Interval](https://leetcode.com/problems/find-right-interval/) |
| Greedy selection | [435 Non-overlapping Intervals](https://leetcode.com/problems/non-overlapping-intervals/), [452 Minimum Number of Arrows to Burst Balloons](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/), [757 Set Intersection Size At Least Two](https://leetcode.com/problems/set-intersection-size-at-least-two/), [1353 Maximum Number of Events That Can Be Attended](https://leetcode.com/problems/maximum-number-of-events-that-can-be-attended/) |
| Online ordered intervals | [729 My Calendar I](https://leetcode.com/problems/my-calendar-i/), [731 My Calendar II](https://leetcode.com/problems/my-calendar-ii/), [732 My Calendar III](https://leetcode.com/problems/my-calendar-iii/), [715 Range Module](https://leetcode.com/problems/range-module/), [352 Data Stream as Disjoint Intervals](https://leetcode.com/problems/data-stream-as-disjoint-intervals/), [2276 Count Integers in Intervals](https://leetcode.com/problems/count-integers-in-intervals/), [2158 Amount of New Area Painted Each Day](https://leetcode.com/problems/amount-of-new-area-painted-each-day/) |
| Weighted selection | [1235 Maximum Profit in Job Scheduling](https://leetcode.com/problems/maximum-profit-in-job-scheduling/), [3414 Maximum Score of Non-overlapping Intervals](https://leetcode.com/problems/maximum-score-of-non-overlapping-intervals/) |

## 17. Full Go Code

Each snippet is standalone for its LeetCode problem. Shared helpers appear once where useful.

### Merge Intervals

Problem: Given intervals, merge all overlapping intervals and return a sorted non-overlapping union.

```go
func merge(intervals [][]int) [][]int {
	if len(intervals) == 0 {
		return nil
	}

	sort.Slice(intervals, func(i, j int) bool {
		if intervals[i][0] == intervals[j][0] {
			return intervals[i][1] < intervals[j][1]
		}
		return intervals[i][0] < intervals[j][0]
	})

	res := make([][]int, 0, len(intervals))
	for _, interval := range intervals {
		start, end := interval[0], interval[1]
		if len(res) == 0 || start > res[len(res)-1][1] {
			res = append(res, []int{start, end})
			continue
		}
		if end > res[len(res)-1][1] {
			res[len(res)-1][1] = end
		}
	}
	return res
}
```

### Merge Intervals By Sweep

Problem: Given closed intervals, merge them using event sweep.

```go
type Event struct {
	x     int
	delta int
}

func mergeBySweep(intervals [][]int) [][]int {
	if len(intervals) == 0 {
		return nil
	}

	events := make([]Event, 0, len(intervals)*2)
	for _, interval := range intervals {
		events = append(events, Event{x: interval[0], delta: +1})
		events = append(events, Event{x: interval[1], delta: -1})
	}

	sort.Slice(events, func(i, j int) bool {
		if events[i].x == events[j].x {
			return events[i].delta > events[j].delta // closed: start before end
		}
		return events[i].x < events[j].x
	})

	active := 0
	start := 0
	res := make([][]int, 0)

	for _, event := range events {
		if active == 0 && event.delta > 0 {
			start = event.x
		}
		active += event.delta
		if active == 0 {
			res = append(res, []int{start, event.x})
		}
	}
	return res
}
```

### Insert Interval

Problem: Given sorted non-overlapping intervals and one new interval, insert it and merge if needed.

```go
func insert(intervals [][]int, newInterval []int) [][]int {
	res := make([][]int, 0, len(intervals)+1)
	i := 0
	start, end := newInterval[0], newInterval[1]

	for i < len(intervals) && intervals[i][1] < start {
		res = append(res, []int{intervals[i][0], intervals[i][1]})
		i++
	}

	for i < len(intervals) && intervals[i][0] <= end {
		if intervals[i][0] < start {
			start = intervals[i][0]
		}
		if intervals[i][1] > end {
			end = intervals[i][1]
		}
		i++
	}

	res = append(res, []int{start, end})

	for i < len(intervals) {
		res = append(res, []int{intervals[i][0], intervals[i][1]})
		i++
	}
	return res
}
```

### Remove Interval

Problem: Given disjoint intervals and one interval to remove, return the remaining pieces.

```go
func removeInterval(intervals [][]int, toBeRemoved []int) [][]int {
	removeStart, removeEnd := toBeRemoved[0], toBeRemoved[1]
	res := make([][]int, 0, len(intervals))

	for _, interval := range intervals {
		start, end := interval[0], interval[1]
		if end <= removeStart || removeEnd <= start {
			res = append(res, []int{start, end})
			continue
		}
		if start < removeStart {
			res = append(res, []int{start, removeStart})
		}
		if removeEnd < end {
			res = append(res, []int{removeEnd, end})
		}
	}
	return res
}
```

### Meeting Rooms II

Problem: Given half-open meeting intervals, return the minimum number of rooms required.

```go
func minMeetingRooms(intervals [][]int) int {
	events := make([]Event, 0, len(intervals)*2)
	for _, interval := range intervals {
		events = append(events, Event{x: interval[0], delta: +1})
		events = append(events, Event{x: interval[1], delta: -1})
	}

	sort.Slice(events, func(i, j int) bool {
		if events[i].x == events[j].x {
			return events[i].delta < events[j].delta // half-open: end before start
		}
		return events[i].x < events[j].x
	})

	active, best := 0, 0
	for _, event := range events {
		active += event.delta
		if active > best {
			best = active
		}
	}
	return best
}
```

### Divide Intervals Into Minimum Number Of Groups

Problem: Given inclusive intervals, return the minimum number of groups so intervals in one group do not intersect.

```go
func minGroups(intervals [][]int) int {
	events := make([]Event, 0, len(intervals)*2)
	for _, interval := range intervals {
		events = append(events, Event{x: interval[0], delta: +1})
		events = append(events, Event{x: interval[1] + 1, delta: -1})
	}
	sort.Slice(events, func(i, j int) bool {
		if events[i].x == events[j].x {
			return events[i].delta < events[j].delta
		}
		return events[i].x < events[j].x
	})

	active, best := 0, 0
	for _, event := range events {
		active += event.delta
		if active > best {
			best = active
		}
	}
	return best
}
```

### Car Pooling

Problem: Trips are `[passengers, start, end)`. Return whether capacity is ever exceeded.

```go
func carPooling(trips [][]int, capacity int) bool {
	var diff [1002]int
	for _, trip := range trips {
		passengers, start, end := trip[0], trip[1], trip[2]
		diff[start] += passengers
		diff[end] -= passengers
	}

	active := 0
	for _, delta := range diff {
		active += delta
		if active > capacity {
			return false
		}
	}
	return true
}
```

### Corporate Flight Bookings

Problem: Each booking adds seats to every flight in an inclusive range. Return seats per flight.

```go
func corpFlightBookings(bookings [][]int, n int) []int {
	diff := make([]int, n+1)
	for _, booking := range bookings {
		first, last, seats := booking[0], booking[1], booking[2]
		diff[first-1] += seats
		if last < n {
			diff[last] -= seats
		}
	}

	res := make([]int, n)
	active := 0
	for i := 0; i < n; i++ {
		active += diff[i]
		res[i] = active
	}
	return res
}
```

### Employee Free Time

Problem: Given employee busy schedules, return finite common free intervals.

For example, consider `schedule = [[[1,3],[6,7]],[[2,4]],[[2,5],[9,12]]]`. Here, Employee 1 works from 1 to 3 and 6 to 7. Employee 2 works from 2 to 4 and Employee 3 works from 2 to 5 and 9 to 12. The common free time for all employees is `[5,6]` and `[7,9]` as these are the intervals when all employees are free.

```go
func employeeFreeTime(schedule [][][]int) [][]int {
	busy := make([][]int, 0)
	for _, employee := range schedule {
		for _, interval := range employee {
			busy = append(busy, []int{interval[0], interval[1]})
		}
	}
	if len(busy) == 0 {
		return nil
	}

	sort.Slice(busy, func(i, j int) bool {
		if busy[i][0] == busy[j][0] {
			return busy[i][1] < busy[j][1]
		}
		return busy[i][0] < busy[j][0]
	})

	free := make([][]int, 0)
	curEnd := busy[0][1]
	for i := 1; i < len(busy); i++ {
		start, end := busy[i][0], busy[i][1]
		if start > curEnd {
			free = append(free, []int{curEnd, start})
			curEnd = end
			continue
		}
		if end > curEnd {
			curEnd = end
		}
	}
	return free
}
```

### Interval List Intersections

Problem: Given two sorted disjoint interval lists, return all intersections.

```go
func intervalIntersection(firstList [][]int, secondList [][]int) [][]int {
	i, j := 0, 0
	res := make([][]int, 0)

	for i < len(firstList) && j < len(secondList) {
		a := firstList[i]
		b := secondList[j]
		start := max(a[0], b[0])
		end := min(a[1], b[1])

		if start <= end {
			res = append(res, []int{start, end})
		}
		if a[1] < b[1] {
			i++
		} else {
			j++
		}
	}
	return res
}
```

### Meeting Scheduler

Problem: Given two people's availability slots and a duration, return the earliest meeting slot.

```go
func minAvailableDuration(slots1 [][]int, slots2 [][]int, duration int) []int {
	sort.Slice(slots1, func(i, j int) bool {
		return slots1[i][0] < slots1[j][0]
	})
	sort.Slice(slots2, func(i, j int) bool {
		return slots2[i][0] < slots2[j][0]
	})

	i, j := 0, 0
	for i < len(slots1) && j < len(slots2) {
		start := max(slots1[i][0], slots2[j][0])
		end := min(slots1[i][1], slots2[j][1])
		if end-start >= duration {
			return []int{start, start + duration}
		}
		if slots1[i][1] < slots2[j][1] {
			i++
		} else {
			j++
		}
	}
	return nil
}
```

### Minimum Interval To Include Each Query

Problem: For each query, return the size of the smallest interval containing it, or `-1`.

```go
type SizeEndHeap [][2]int // [size, end]

func (h SizeEndHeap) Len() int           { return len(h) }
func (h SizeEndHeap) Less(i, j int) bool { return h[i][0] < h[j][0] }
func (h SizeEndHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *SizeEndHeap) Push(x any)        { *h = append(*h, x.([2]int)) }
func (h *SizeEndHeap) Pop() any {
	old := *h
	x := old[len(old)-1]
	*h = old[:len(old)-1]
	return x
}

func minInterval(intervals [][]int, queries []int) []int {
	sort.Slice(intervals, func(i, j int) bool {
		return intervals[i][0] < intervals[j][0]
	})

	order := make([]int, len(queries))
	for i := range order {
		order[i] = i
	}
	sort.Slice(order, func(i, j int) bool {
		return queries[order[i]] < queries[order[j]]
	})

	ans := make([]int, len(queries))
	h := &SizeEndHeap{}
	heap.Init(h)
	i := 0

	for _, qi := range order {
		q := queries[qi]
		for i < len(intervals) && intervals[i][0] <= q {
			interval := intervals[i]
			size := interval[1] - interval[0] + 1
			heap.Push(h, [2]int{size, interval[1]})
			i++
		}
		for h.Len() > 0 && (*h)[0][1] < q {
			heap.Pop(h)
		}
		if h.Len() == 0 {
			ans[qi] = -1
		} else {
			ans[qi] = (*h)[0][0]
		}
	}
	return ans
}
```

### Number Of Flowers In Full Bloom

Problem: For each person time, return how many inclusive flower intervals contain that time.

```go
func fullBloomFlowers(flowers [][]int, people []int) []int {
	starts := make([]int, len(flowers))
	ends := make([]int, len(flowers))
	for i, flower := range flowers {
		starts[i] = flower[0]
		ends[i] = flower[1]
	}

	sort.Ints(starts)
	sort.Ints(ends)

	ans := make([]int, len(people))
	for i, person := range people {
		started := sort.SearchInts(starts, person+1) // starts <= person
		ended := sort.SearchInts(ends, person)       // ends < person
		ans[i] = started - ended
	}
	return ans
}
```

### Non-overlapping Intervals

Problem: Remove the minimum number of intervals so the rest are non-overlapping.

```go
func eraseOverlapIntervals(intervals [][]int) int {
	if len(intervals) == 0 {
		return 0
	}

	sort.Slice(intervals, func(i, j int) bool {
		if intervals[i][1] == intervals[j][1] {
			return intervals[i][0] < intervals[j][0]
		}
		return intervals[i][1] < intervals[j][1]
	})

	kept := 1
	lastEnd := intervals[0][1]
	for i := 1; i < len(intervals); i++ {
		if intervals[i][0] >= lastEnd {
			kept++
			lastEnd = intervals[i][1]
		}
	}
	return len(intervals) - kept
}
```

### Minimum Number Of Arrows To Burst Balloons

Problem: One arrow at `x` bursts every closed interval containing `x`. Return minimum arrows.

```go
func findMinArrowShots(points [][]int) int {
	if len(points) == 0 {
		return 0
	}

	sort.Slice(points, func(i, j int) bool {
		if points[i][1] == points[j][1] {
			return points[i][0] < points[j][0]
		}
		return points[i][1] < points[j][1]
	})

	arrows := 1
	arrowAt := points[0][1]
	for i := 1; i < len(points); i++ {
		if points[i][0] > arrowAt {
			arrows++
			arrowAt = points[i][1]
		}
	}
	return arrows
}
```

### My Calendar I

Problem: Implement `Book(start,end)`. Reject if the new half-open interval overlaps an existing booking.

```go
type MyCalendar struct {
	books [][]int
}

func ConstructorCalendar() MyCalendar {
	return MyCalendar{}
}

func (c *MyCalendar) Book(start int, end int) bool {
	idx := sort.Search(len(c.books), func(i int) bool {
		return c.books[i][0] >= start
	})

	if idx > 0 && c.books[idx-1][1] > start {
		return false
	}
	if idx < len(c.books) && c.books[idx][0] < end {
		return false
	}

	c.books = append(c.books, nil)
	copy(c.books[idx+1:], c.books[idx:])
	c.books[idx] = []int{start, end}
	return true
}
```

### My Calendar II

Problem: Accept a booking unless it creates a triple booking.

```go
type MyCalendarTwo struct {
	once  [][]int
	twice [][]int
}

func ConstructorCalendarTwo() MyCalendarTwo {
	return MyCalendarTwo{}
}

func (c *MyCalendarTwo) Book(start int, end int) bool {
	for _, interval := range c.twice {
		if start < interval[1] && interval[0] < end {
			return false
		}
	}

	for _, interval := range c.once {
		overlapStart := max(start, interval[0])
		overlapEnd := min(end, interval[1])
		if overlapStart < overlapEnd {
			c.twice = append(c.twice, []int{overlapStart, overlapEnd})
		}
	}

	c.once = append(c.once, []int{start, end})
	return true
}
```

### My Calendar III

Problem: After each booking, return the maximum number of overlapping bookings.

```go
type MyCalendarThree struct {
	delta map[int]int
}

func ConstructorCalendarThree() MyCalendarThree {
	return MyCalendarThree{delta: make(map[int]int)}
}

func (c *MyCalendarThree) Book(start int, end int) int {
	c.delta[start]++
	c.delta[end]--

	times := make([]int, 0, len(c.delta))
	for time := range c.delta {
		times = append(times, time)
	}
	sort.Ints(times)

	active, best := 0, 0
	for _, time := range times {
		active += c.delta[time]
		if active > best {
			best = active
		}
	}
	return best
}
```

### Remove Covered Intervals

Problem: Remove every interval covered by another interval and return how many remain.

```go
func removeCoveredIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		if intervals[i][0] == intervals[j][0] {
			return intervals[i][1] > intervals[j][1]
		}
		return intervals[i][0] < intervals[j][0]
	})

	remaining := 0
	maxEnd := -1
	for _, interval := range intervals {
		if interval[1] > maxEnd {
			remaining++
			maxEnd = interval[1]
		}
	}
	return remaining
}
```

### Weighted Job Scheduling

Problem: Choose non-overlapping jobs with maximum total profit.

```go
type Job struct {
	start  int
	end    int
	profit int
}

func jobScheduling(startTime []int, endTime []int, profit []int) int {
	n := len(startTime)
	jobs := make([]Job, n)
	for i := 0; i < n; i++ {
		jobs[i] = Job{
			start:  startTime[i],
			end:    endTime[i],
			profit: profit[i],
		}
	}

	sort.Slice(jobs, func(i, j int) bool {
		if jobs[i].end == jobs[j].end {
			return jobs[i].start < jobs[j].start
		}
		return jobs[i].end < jobs[j].end
	})

	ends := make([]int, n)
	for i := range jobs {
		ends[i] = jobs[i].end
	}

	dp := make([]int, n+1)
	for i := 0; i < n; i++ {
		compatibleCount := sort.Search(i, func(j int) bool {
			return ends[j] > jobs[i].start
		})

		take := dp[compatibleCount] + jobs[i].profit
		skip := dp[i]
		if take > skip {
			dp[i+1] = take
		} else {
			dp[i+1] = skip
		}
	}
	return dp[n]
}
```

### Rectangle Area II

Problem: Given axis-aligned rectangles, return the area of their union, modulo 1e9+7.

```go
func rectangleArea(rectangles [][]int) int {
	const mod = 1_000_000_007

	type xEvent struct{ x, typ, y1, y2 int } // typ 0 open, 1 close
	events := make([]xEvent, 0, len(rectangles)*2)
	for _, r := range rectangles {
		events = append(events, xEvent{r[0], 0, r[1], r[3]})
		events = append(events, xEvent{r[2], 1, r[1], r[3]})
	}
	sort.Slice(events, func(i, j int) bool {
		if events[i].x != events[j].x {
			return events[i].x < events[j].x
		}
		return events[i].typ < events[j].typ // open before close at the same x
	})

	active := make([][2]int, 0)
	// coveredY is the section 2 union merge, measuring length instead of emitting blocks
	coveredY := func() int64 {
		if len(active) == 0 {
			return 0
		}
		ys := make([][2]int, len(active))
		copy(ys, active)
		sort.Slice(ys, func(i, j int) bool { return ys[i][0] < ys[j][0] })

		var total int64
		curStart, curEnd := ys[0][0], ys[0][1]
		for _, y := range ys[1:] {
			if y[0] > curEnd {
				total += int64(curEnd - curStart)
				curStart, curEnd = y[0], y[1]
			} else if y[1] > curEnd {
				curEnd = y[1]
			}
		}
		total += int64(curEnd - curStart)
		return total
	}

	var area int64
	prevX := events[0].x
	for _, e := range events {
		if e.x > prevX {
			area = (area + coveredY()%mod*int64(e.x-prevX)) % mod
			prevX = e.x
		}
		if e.typ == 0 {
			active = append(active, [2]int{e.y1, e.y2})
		} else {
			for k := range active {
				if active[k][0] == e.y1 && active[k][1] == e.y2 {
					active = append(active[:k], active[k+1:]...)
					break
				}
			}
		}
	}
	return int(area % mod)
}
```

### The Skyline Problem

Problem: Given buildings `[left, right, height]`, return the outer skyline as sorted key points.

```go
type maxHeap []int

func (h maxHeap) Len() int           { return len(h) }
func (h maxHeap) Less(i, j int) bool { return h[i] > h[j] }
func (h maxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *maxHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *maxHeap) Pop() any {
	old := *h
	n := len(old)
	v := old[n-1]
	*h = old[:n-1]
	return v
}

func getSkyline(buildings [][]int) [][]int {
	type ev struct{ x, key int } // start: key = -height, end: key = +height
	events := make([]ev, 0, len(buildings)*2)
	for _, b := range buildings {
		events = append(events, ev{b[0], -b[2]})
		events = append(events, ev{b[1], b[2]})
	}
	// at equal x, ascending key means start (negative) before end, taller start first
	sort.Slice(events, func(i, j int) bool {
		if events[i].x != events[j].x {
			return events[i].x < events[j].x
		}
		return events[i].key < events[j].key
	})

	res := make([][]int, 0)
	h := &maxHeap{0} // ground height 0 is always present
	heap.Init(h)
	removed := map[int]int{} // lazy deletion counts
	prev := 0

	for _, e := range events {
		if e.key < 0 {
			heap.Push(h, -e.key) // start: push height
		} else {
			removed[e.key]++ // end: schedule a removal
		}
		for h.Len() > 1 {
			top := (*h)[0]
			if removed[top] > 0 {
				removed[top]--
				heap.Pop(h)
			} else {
				break
			}
		}
		cur := (*h)[0]
		if cur != prev { // the max height changed, so the contour has a key point here
			res = append(res, []int{e.x, cur})
			prev = cur
		}
	}
	return res
}
```

### Perfect Rectangle

Problem: Given axis-aligned rectangles, return whether they form an exact cover of their bounding box.

```go
func isRectangleCover(rectangles [][]int) bool {
	xmin, ymin := 1<<62, 1<<62
	xmax, ymax := -(1 << 62), -(1 << 62)
	for _, r := range rectangles {
		if r[0] < xmin {
			xmin = r[0]
		}
		if r[1] < ymin {
			ymin = r[1]
		}
		if r[2] > xmax {
			xmax = r[2]
		}
		if r[3] > ymax {
			ymax = r[3]
		}
	}

	type ev struct{ x, open, y1, y2 int } // open: 1 open, 0 close
	events := make([]ev, 0, len(rectangles)*2)
	for _, r := range rectangles {
		events = append(events, ev{r[0], 1, r[1], r[3]})
		events = append(events, ev{r[2], 0, r[1], r[3]})
	}
	sort.Slice(events, func(i, j int) bool {
		if events[i].x != events[j].x {
			return events[i].x < events[j].x
		}
		return events[i].open < events[j].open // close before open at the same x
	})

	active := make([][2]int, 0)
	// active y-intervals must tile [ymin,ymax] with no gap and no overlap
	tiles := func() bool {
		if len(active) == 0 {
			return false
		}
		ys := make([][2]int, len(active))
		copy(ys, active)
		sort.Slice(ys, func(i, j int) bool {
			if ys[i][0] != ys[j][0] {
				return ys[i][0] < ys[j][0]
			}
			return ys[i][1] < ys[j][1]
		})
		cur := ymin
		for _, y := range ys {
			if y[0] != cur { // a gap or an overlap breaks the exact cover
				return false
			}
			cur = y[1]
		}
		return cur == ymax
	}

	i, n := 0, len(events)
	prevX := xmin
	for i < n {
		x := events[i].x
		if x > prevX && !tiles() { // verify the slab just swept across
			return false
		}
		for i < n && events[i].x == x { // apply every event at this x
			e := events[i]
			if e.open == 0 {
				for k := range active {
					if active[k][0] == e.y1 && active[k][1] == e.y2 {
						active = append(active[:k], active[k+1:]...)
						break
					}
				}
			} else {
				active = append(active, [2]int{e.y1, e.y2})
			}
			i++
		}
		prevX = x
	}
	return true
}
```

Shared helpers:

```go
func min(a, b int) int {
	if a < b {
		return a
	}
	return b
}

func max(a, b int) int {
	if a > b {
		return a
	}
	return b
}
```

## 18. Recall Sheet

```text
Need covered union?          sweep active 0->positive, or start-sort the last merged block.
One interval inserted?       three zones: left, overlap, right.
One interval removed?        split each affected interval into left/right remainders.
Need peak overlap?           event counter; tie policy decides endpoint behavior.
Dense integer coordinates?   difference array, then prefix sum.
Need free gaps?              merge busy, emit gaps between busy blocks.
Two sorted lists?            two cursors, emit max(start)..min(end), advance smaller end.
Point queries?               sweep queries with active heap, or binary-search starts/ends.
Choose intervals?            stop calling it sweep; use end-sorted greedy.
Weighted choose intervals?   stop calling it greedy; use DP plus compatible-prefix search.
Online intervals?            predecessor/successor, delta map, segment tree, or ordered set.
Rectangles / 2D area?        sweep x as events, run a 1D y-measure per slab; PQ batches ties.
```
