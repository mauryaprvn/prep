# Merge Intervals And Line Sweep In Go

## 0. Events and the active count

An interval matters at only two coordinates: its start, where it begins to cover the line, and its end, where it stops. Line sweep turns every interval into those two events, sorts the events by coordinate, and walks them left to right with one counter.

```text
Input:  intervals = [[1,3],[2,6],[8,10],[15,18]]     (LC 56 Example 1)
```

![Events and the active count for [[1,3],[2,6],[8,10],[15,18]]](assets/merge-intervals-line-sweep/00-sweep-count.svg)

The counter, `active`, is the number of intervals that cover the current point. It can only change at an event, so everything a coverage problem asks (is this point covered, how many intervals overlap here, where are the gaps) can be read at the events alone.

```go
type Event struct {
	x     int
	delta int // +1 at a start, -1 at an end
}

events := make([]Event, 0, len(intervals)*2)
for _, iv := range intervals {
	events = append(events, Event{iv[0], +1}, Event{iv[1], -1})
}
sort.Slice(events, func(i, j int) bool { return events[i].x < events[j].x })

active := 0
for _, e := range events {
	active += e.delta
	// read the answer from active here
}
```

Sections 2 to 7 keep this loop and change only what they read from `active`:

| Read from `active` | Problem |
|---|---|
| where it leaves 0 and returns to 0 | merged blocks (section 2) |
| its largest value | rooms or groups needed (section 5) |
| whether it ever exceeds a limit | Car Pooling (section 6) |
| where it is 0 between busy blocks | free time (section 7) |

## 1. Ties at a shared endpoint

**Problem ([LC 56 Merge Intervals](https://leetcode.com/problems/merge-intervals/) against [LC 252 Meeting Rooms](https://leetcode.com/problems/meeting-rooms/)):** do `[1,4]` and `[4,5]` overlap?

```text
Input:  [[1,4],[4,5]]
Output: LC 56 merges them into [1,5]; in LC 252 they do not conflict
```

![The tie at x = 4 decides whether [1,4] and [4,5] touch](assets/merge-intervals-line-sweep/01-boundary-ties.svg)

Both problems produce the same two events at `x = 4`, an end and a start. The sort in section 0 leaves their order to chance, so the answer depends on the comparator. Closed intervals (LC 56, LC 2406) share the point 4, so the start goes first and the count never touches 0. Half-open meetings (LC 252, LC 253) end at 4 and the next one may start at 4, so the end goes first.

**What we tweak:** the comparator breaks ties by `delta`.

```diff
 sort.Slice(events, func(i, j int) bool {
-    return events[i].x < events[j].x
+    if events[i].x != events[j].x {
+        return events[i].x < events[j].x
+    }
+    return events[i].delta > events[j].delta // closed: start (+1) before end (-1)
 })
```

For half-open intervals, flip the last comparison to `events[i].delta < events[j].delta`.

> [!CAUTION]
> Decide the tie rule from the problem statement before writing the loop. With the wrong rule, LC 56 splits `[1,4],[4,5]` into two blocks and LC 253 asks for a room too many.

## 2. Merged blocks from the count

**Problem ([LC 56 Merge Intervals](https://leetcode.com/problems/merge-intervals/)):** merge all overlapping intervals.

```text
Input:  intervals = [[1,3],[2,6],[8,10],[15,18]]
Output: [[1,6],[8,10],[15,18]]
```

![Merged blocks from the active count on [[1,3],[2,6],[8,10],[15,18]]](assets/merge-intervals-line-sweep/02-covered-component.svg)

While `active > 0`, some interval covers the line, so the covered stretch is one merged block. It starts at the event where the count leaves 0 and ends at the event where it returns to 0.

**What we tweak:** section 0's loop remembers where the count left 0 and emits a block when it returns. The comparator from section 1 puts starts first, so touching intervals stay in one block.

```diff
 active := 0
+blockStart := 0
+res := [][]int{}
 for _, e := range events {
+    if active == 0 && e.delta > 0 {
+        blockStart = e.x // 0 -> 1: a block starts
+    }
     active += e.delta
+    if active == 0 {
+        res = append(res, []int{blockStart, e.x}) // 1 -> 0: the block ends
+    }
 }
```

## 3. Merge by keeping the last block

**Problem:** LC 56 again, with less machinery.

![Merge Intervals on [[1,3],[2,6],[8,10],[15,18]]](assets/merge-intervals-line-sweep/03-last-merged-block.svg)

Plain merging never needs the depth of the overlap, only where blocks start and end. Sort the intervals by start instead of splitting them. An interval can then overlap only the last block in `res`, because every earlier block ends before the last one starts. So each interval either extends the last block or starts a new one.

**What we tweak:** section 2's event list goes away. The sort is by start, and the count is replaced by a comparison with the last block's end.

```diff
-events := split every interval into (start, +1), (end, -1)
-sort.Slice(events, byCoordinateThenTie)
-for _, e := range events { open or close a block on active }
+sort.Slice(intervals, func(i, j int) bool { return intervals[i][0] < intervals[j][0] })
+for _, iv := range intervals {
+    if len(res) > 0 && iv[0] <= res[len(res)-1][1] {
+        res[len(res)-1][1] = max(res[len(res)-1][1], iv[1]) // extend the last block
+    } else {
+        res = append(res, iv) // a new block
+    }
+}
```

The `max` matters: an interval inside the last block, like `[2,3]` after `[1,6]`, must not shrink its end.

Same scan: [LC 2580 Count Ways to Group Overlapping Ranges](https://leetcode.com/problems/count-ways-to-group-overlapping-ranges/) counts the blocks, and [LC 3169 Count Days Without Meetings](https://leetcode.com/problems/count-days-without-meetings/) subtracts their total length from the number of days.

## 4. Insert into a sorted, disjoint list

**Problem ([LC 57 Insert Interval](https://leetcode.com/problems/insert-interval/)):** insert `newInterval` into a sorted list of non-overlapping intervals and merge where needed.

```text
Input:  intervals = [[1,2],[3,5],[6,7],[8,10],[12,16]], newInterval = [4,8]
Output: [[1,2],[3,10],[12,16]]
```

![Insert Interval [4,8] into [[1,2],[3,5],[6,7],[8,10],[12,16]]](assets/merge-intervals-line-sweep/04-insert-three-zones.svg)

The list is already sorted and disjoint, so section 3's sort is wasted work. One pass meets three runs in order: intervals that end before the new one starts, intervals that overlap it, and intervals that start after it ends. Only the middle run changes, and each interval in it widens the new interval.

**What we tweak:** section 3's loop without the sort, split into the three runs.

```go
i, n := 0, len(intervals)
res := [][]int{}
for i < n && intervals[i][1] < newInterval[0] { // left: ends before the new start
	res = append(res, intervals[i])
	i++
}
for i < n && intervals[i][0] <= newInterval[1] { // middle: overlaps, absorb it
	newInterval[0] = min(newInterval[0], intervals[i][0])
	newInterval[1] = max(newInterval[1], intervals[i][1])
	i++
}
res = append(res, newInterval)
res = append(res, intervals[i:]...) // right: starts after the new end
```

The middle test compares with the current end of the new interval, which grows as it absorbs. After `[6,7]` the end is still 8, so `[8,10]` (start 8) is absorbed and the end becomes 10. Then `[12,16]` starts after 10 and the run stops.

## 5. Peak overlap

**Problem ([LC 253 Meeting Rooms II](https://leetcode.com/problems/meeting-rooms-ii/)):** the fewest rooms that hold all meetings.

```text
Input:  intervals = [[0,30],[5,10],[15,20]]
Output: 2
```

![Meeting Rooms II on [[0,30],[5,10],[15,20]]](assets/merge-intervals-line-sweep/04-counter-peak.svg)

The number of rooms in use at a time is the active count, so the answer is its largest value. Meetings are half-open, so the tie rule from section 1 applies ends first: a meeting ending at 10 frees its room for one starting at 10.

**What we tweak:** section 2's block bookkeeping becomes a running maximum.

```diff
-blockStart, res := 0, [][]int{}
+best := 0
 for _, e := range events {
     active += e.delta
-    if active == 0 { res = append(res, []int{blockStart, e.x}) }
+    best = max(best, active)
 }
```

[LC 2406 Divide Intervals Into Minimum Number of Groups](https://leetcode.com/problems/divide-intervals-into-minimum-number-of-groups/) is the same count on closed intervals: `[1,4]` and `[4,6]` conflict. Put the end event at `right + 1` and the plain ends-first order works. [LC 1854 Maximum Population Year](https://leetcode.com/problems/maximum-population-year/) asks where the peak happens instead of its height.

## 6. Small coordinates: a difference array

**Problem ([LC 1094 Car Pooling](https://leetcode.com/problems/car-pooling/)):** `trips[i] = [people, from, to]`. Can a car with `capacity` seats do every trip?

```text
Input:  trips = [[2,1,5],[3,3,7]], capacity = 4
Output: false
```

![Car Pooling on trips [[2,1,5],[3,3,7]], capacity 4](assets/merge-intervals-line-sweep/05-difference-array.svg)

Stops are integers up to 1000, so a stop can be an array index, and indexes are already in order. Each trip writes its change straight into the array, and the running sum over the array is the load between stops: the same `active` as section 0, with no event objects and no sort.

**What we tweak:** the event list and sort become writes into `diff`, and the event loop becomes a loop over indexes.

```diff
-events = append(events, Event{from, +people}, Event{to, -people})
-sort.Slice(events, byX)
-for _, e := range events { active += e.delta }
+diff[from] += people
+diff[to] -= people
+for x := range diff { active += diff[x]; if active > capacity { return false } }
```

[LC 1109 Corporate Flight Bookings](https://leetcode.com/problems/corporate-flight-bookings/) and [LC 370 Range Addition](https://leetcode.com/problems/range-addition/) use the same array with inclusive ranges, so the minus goes at `last + 1`.

> [!CAUTION]
> The array costs memory for every coordinate, used or not. When coordinates go up to `10⁹` with only `n` intervals, sort the `2n` events as in section 0 instead.

## 7. Free time between busy blocks

**Problem ([LC 759 Employee Free Time](https://leetcode.com/problems/employee-free-time/)):** each employee has a sorted list of busy intervals. Return the finite intervals when everyone is free.

```text
Input:  schedule = [[[1,2],[5,6]],[[1,3]],[[4,10]]]
Output: [[3,4]]
```

![Employee Free Time on [[[1,2],[5,6]],[[1,3]],[[4,10]]]](assets/merge-intervals-line-sweep/06-gap-complement.svg)

Who is busy does not matter, only that someone is. So flatten all the lists and run section 3's merge. A gap appears exactly where section 3 would start a new block: the next start is past the current busy end, and the space between them is free.

**What we tweak:** section 3's "start a new block" branch emits the gap instead.

```diff
-if iv[0] <= busyEnd {
-    busyEnd = max(busyEnd, iv[1])
-} else {
-    res = append(res, iv)
-}
+if iv[0] > busyEnd {
+    free = append(free, []int{busyEnd, iv[0]}) // nobody is busy in between
+}
+busyEnd = max(busyEnd, iv[1])
```

Time before the first busy interval and after the last one is not reported, because it has no finite end.

## 8. Two sorted lists: two pointers

**Problem ([LC 986 Interval List Intersections](https://leetcode.com/problems/interval-list-intersections/)):** two lists, each sorted and disjoint. Return their intersection.

```text
Input:  firstList  = [[0,2],[5,10],[13,23],[24,25]]
        secondList = [[1,5],[8,12],[15,24],[25,26]]
Output: [[1,2],[5,5],[8,10],[15,23],[24,24],[25,25]]
```

![Interval List Intersections](assets/merge-intervals-line-sweep/07-two-cursors.svg)

Each list is already in order, so keep one pointer in each. The two current intervals overlap on `[max of starts, min of ends]` when that range is not empty. Then the interval that ends first is finished: everything after it in the other list starts later still, so it cannot overlap anything more.

**What we tweak:** section 3's single scan becomes a merge of two scans.

```go
for i < len(A) && j < len(B) {
	lo := max(A[i][0], B[j][0])
	hi := min(A[i][1], B[j][1])
	if lo <= hi {
		res = append(res, []int{lo, hi})
	}
	if A[i][1] < B[j][1] { // the one that ends first is done
		i++
	} else {
		j++
	}
}
```

A sweep over tagged events from both lists also works, but it ignores the sorted input and brings back the tie rules from section 1. [LC 1229 Meeting Scheduler](https://leetcode.com/problems/meeting-scheduler/) is the same walk, returning the first overlap that lasts at least `duration`.

## 9. Point queries: the best active interval

**Problem ([LC 1851 Minimum Interval to Include Each Query](https://leetcode.com/problems/minimum-interval-to-include-each-query/)):** for each query `q`, return the size of the smallest interval containing it, or `-1`.

```text
Input:  intervals = [[1,4],[2,4],[3,6],[4,4]], queries = [2,3,4,5]
Output: [3,3,1,4]
```

![Minimum Interval to Include Each Query](assets/merge-intervals-line-sweep/08-heap-query-sweep.svg)

A count is no longer enough, because the answer names one interval among the active ones. So the sweep keeps the active intervals themselves, in a min-heap by size. Sort the intervals by start and the queries by value, and sweep the queries. Before answering `q`, push every interval that has started (`start <= q`), then pop from the top while the top has already ended (`end < q`). The top is the answer.

**What we tweak:** section 5's counter becomes a heap, and the sweep points are the queries.

```diff
-active += e.delta
-best = max(best, active)
+for k < len(intervals) && intervals[k][0] <= q { push intervals[k]; k++ }
+for heap not empty && top.end < q { pop }
+answer[q] = top.size, or -1 if the heap is empty
```

An interval that ends below `q` also ends below every later query, so popping it is final. An interval that has ended but sits below the top can stay: it is removed when it reaches the top. Each interval is pushed and popped at most once, so the sweep costs `O((n + q) log n)` after sorting.

[LC 218 The Skyline Problem](https://leetcode.com/problems/the-skyline-problem/) keeps a max-heap of active heights the same way (section 14).

## 10. Point queries: counts by binary search

**Problem ([LC 2251 Number of Flowers in Full Bloom](https://leetcode.com/problems/number-of-flowers-in-full-bloom/)):** `flowers[i] = [start, end]`, inclusive. For each person's arrival time, how many flowers are blooming?

```text
Input:  flowers = [[1,6],[3,7],[9,12],[4,13]], people = [2,3,7,11]
Output: [1,2,2,2]
```

![Number of Flowers in Full Bloom](assets/merge-intervals-line-sweep/09-query-binary-search.svg)

Here each query needs only a count. A flower blooms at `t` when it has started and has not ended before `t`, so the count is the starts at or before `t` minus the ends before `t`. Neither count needs the intervals paired up, so sort the starts and the ends as two separate arrays and answer each query with two binary searches.

**What we tweak:** section 9's heap is dropped, because no interval has to be named.

```go
sort.Ints(starts)
sort.Ints(ends)
for i, t := range people {
	started := sort.SearchInts(starts, t+1) // starts <= t
	ended := sort.SearchInts(ends, t)       // ends < t
	res[i] = started - ended
}
```

`sort.SearchInts(a, x)` returns the first index with `a[i] >= x`, so searching for `t + 1` counts the values `<= t`. The queries keep their original order, so no sorting of `people` is needed.

## 11. Choosing intervals: sort by end

**Problem ([LC 435 Non-overlapping Intervals](https://leetcode.com/problems/non-overlapping-intervals/)):** remove the fewest intervals so the rest do not overlap.

```text
Input:  intervals = [[1,2],[2,3],[3,4],[1,3]]
Output: 1
```

![Non-overlapping Intervals on [[1,2],[2,3],[3,4],[1,3]]](assets/merge-intervals-line-sweep/10-end-sorted-selection.svg)

The active count tells you that `[1,3]` overlaps something, but not which interval to give up. That is a choice, and it is decided by an exchange argument. Among intervals that fit after the last one kept, keep the one that ends first. Any solution that keeps a different one can swap in the earlier-ending interval without losing anything, because it leaves at least as much room afterwards.

**What we tweak:** section 3's sort by start becomes a sort by end, and "extend the block" becomes "skip it".

```diff
-sort by start
-if iv[0] <= last.end { last.end = max(last.end, iv[1]) } else { append }
+sort by end
+if iv[0] >= lastEnd { lastEnd = iv[1]; kept++ } else { removed++ }
```

[LC 452 Minimum Number of Arrows to Burst Balloons](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/) is the same scan: one arrow at each kept interval's end bursts every balloon that starts at or before it, so balloons that touch share an arrow and the test is `iv[0] > lastEnd`.

## 12. Bookings that arrive one at a time

**Problem ([LC 729 My Calendar I](https://leetcode.com/problems/my-calendar-i/)):** `Book(start, end)` adds `[start, end)` and returns `true` if it overlaps no earlier booking; otherwise it returns `false` and adds nothing.

```text
Book(10, 20)  → true
Book(15, 25)  → false
Book(20, 30)  → true
```

![My Calendar I: book(10,20), book(15,25), book(20,30)](assets/merge-intervals-line-sweep/11-online-neighbors.svg)

Each call must answer before the next arrives, so there is no single sort. Keep the accepted bookings sorted and disjoint instead. A new booking can then overlap only its neighbours: the booking that starts just before it, if that one ends after the new start, and the booking that starts just after it, if that one starts before the new end. Anything further away is blocked by those two.

**What we tweak:** section 4's three-run scan becomes a binary search for the insert position plus two checks.

```diff
-scan the left run, the overlapping run, the right run
+idx := first booking with start >= new.start
+if idx > 0 && bookings[idx-1].end > new.start { return false }
+if idx < len(bookings) && bookings[idx].start < new.end { return false }
+insert at idx
```

Go has no ordered map, so a sorted slice with `sort.Search` is the clear interview version. Each insert shifts the slice, `O(n)`. A balanced tree or a skip list brings it to `O(log n)`. [LC 731](https://leetcode.com/problems/my-calendar-ii/) and [LC 732 My Calendar III](https://leetcode.com/problems/my-calendar-iii/) allow overlap, so they keep a map of `+1`/`-1` events and re-run section 5's count after each booking.

## 13. Weighted intervals: DP

**Problem ([LC 1235 Maximum Profit in Job Scheduling](https://leetcode.com/problems/maximum-profit-in-job-scheduling/)):** choose non-overlapping jobs with the largest total profit.

```text
Input:  startTime = [1,2,3,3], endTime = [3,4,5,6], profit = [50,10,40,70]
Output: 120          (jobs [1,3] and [3,6])
```

![Maximum Profit in Job Scheduling](assets/merge-intervals-line-sweep/12-weighted-dp.svg)

Section 11's greedy keeps `[1,3]`, then `[3,5]` because it ends before `[3,6]`, and scores 90. With profits, ending first is not always best, so each job needs a real decision: take it, or skip it. Sort jobs by end, and let `dp[i]` be the best profit from the first `i` jobs. Taking job `i` adds its profit to the best total over the jobs that end by its start, and those jobs are a prefix of the sorted order, found by binary search.

**What we tweak:** section 11's single `lastEnd` becomes a `dp` array, because the best set so far depends on where you stop.

```diff
-if job.start >= lastEnd { keep job; lastEnd = job.end }
+c := number of jobs (in end order, before i) with end <= job.start   // binary search
+dp[i+1] = max(dp[i], dp[c] + job.profit)                              // skip, or take
```

The whole run is the four rows of the figure: `dp` grows 50, 50, 90, 120.

## 14. Rectangles: sweep x, measure y

**Problem ([LC 850 Rectangle Area II](https://leetcode.com/problems/rectangle-area-ii/)):** the total area covered by a list of rectangles, counting overlaps once.

```text
Input:  rectangles = [[0,0,2,2],[1,0,2,3],[1,0,3,1]]
Output: 6
```

![Rectangle Area II on [[0,0,2,2],[1,0,2,3],[1,0,3,1]]](assets/merge-intervals-line-sweep/14-sweep-measure-y.svg)

A rectangle's left edge starts covering a y-range and its right edge stops. Those are section 0's events, sorted by x, but each one carries a y-interval instead of `+1`. Between two neighbouring x edges the set of active rectangles is fixed, so the covered height of that vertical slab is fixed too, and the slab adds `covered height × width`. The covered height is section 2's merge, run on the active y-intervals.

**What we tweak:** section 0's counter becomes the set of active y-intervals, and the area is added before applying each event.

```diff
-active := 0
-for _, e := range events { active += e.delta }
+active := [][2]int{}                      // y-intervals of the open rectangles
+for _, e := range xEvents {               // sorted by x
+    area += coveredY(active) * (e.x - prevX)
+    prevX = e.x
+    if e.open { add e.y } else { remove e.y }
+}
```

Reading something else from the active y-intervals gives the other two classic problems. [LC 218 The Skyline Problem](https://leetcode.com/problems/the-skyline-problem/) reads the tallest active height from a max-heap and outputs a point each time it changes. [LC 391 Perfect Rectangle](https://leetcode.com/problems/perfect-rectangle/) checks that every slab's y-intervals tile the full height exactly once.

> [!WARNING]
> When several edges share an x, apply all of them before reading the measure, or order them in the comparator. Skyline reads the height after each edge, so at a shared x it needs opens before closes and taller opens first; otherwise it outputs a point for a height that exists for zero width.

## 15. Choosing the pattern

| The problem asks for | State kept | Section |
|---|---|---|
| the merged union | last merged block | 3 (or 2) |
| insert into a sorted, disjoint list | the growing new interval | 4 |
| how many overlap at the peak | active count, maximum | 5 |
| range updates on small integer coordinates | difference array, running sum | 6 |
| everyone's free time | busy end of the merged blocks | 7 |
| intersection of two sorted lists | one pointer per list | 8 |
| the best interval covering each query | heap of active intervals | 9 |
| how many intervals cover each query | sorted starts and ends | 10 |
| the most non-overlapping intervals kept | last kept end, sorted by end | 11 |
| bookings arriving one at a time | sorted bookings, neighbour checks | 12 |
| the best total weight of compatible intervals | `dp` over end order | 13 |
| union area, skyline or exact cover of rectangles | active y-intervals per slab | 14 |

## 16. LeetCode problems by pattern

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
