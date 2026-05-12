# Merge Intervals And Line Sweep

Audience: Senior and staff interviews
Language: Go 1.22
Goal: learn one mechanism — sort the boundary events, walk left to right, keep a small piece of state — then watch every named interval problem fall out as a variation of *what that state is*.

This note is intentionally not a list of problem statements at the top. The flow is:

```text
definition -> invariant -> variation (tweak the state) -> problem family -> code -> diff from previous
```

Each section keeps the same skeleton and changes exactly one thing. By Variation 9 you should be able to look at a new interval problem and ask "which earlier variation is this, plus what?" instead of reaching for a memorized template.

---

## Line Sweep: Definition

A line sweep imagines a vertical line dragged across the number line from left to right. Nothing interesting happens *between* boundaries — the picture only changes when the line crosses an interval's start or end. So we throw away the continuous interiors and keep only the boundary **events**.

An interval `[s, e]` contributes exactly two facts:

```text
at position s:  something begins   (+1)
at position e:  something ends     (-1)
```

![Line sweep intuition](assets/merge-intervals-line-sweep/sweep-intuition.svg)

The whole algorithm is then:

```text
1. turn every interval into two events: (s, +1) and (e, -1)
2. sort events by position
3. walk left to right, updating a running piece of state
4. read the answer off that state
```

![Splitting intervals into sorted events](assets/merge-intervals-line-sweep/event-points.svg)

![Scanning the sorted events, running count](assets/merge-intervals-line-sweep/prefix-scan.svg)

It is O(n log n): the sort dominates, the scan is linear.

### The one subtlety: ties

When a start and an end share a position, the sort order between them changes the answer.

![Tie-break: end before start vs start before end](assets/merge-intervals-line-sweep/tie-break.svg)

| Tie order | Effect on `[1,2]` and `[2,3]` |
| --- | --- |
| END (−1) before START (+1) | not overlapping at 2 — good for half-open `[s, e)` |
| START (+1) before END (−1) | overlapping at 2 — good for closed `[s, e]` |

Say the choice out loud in an interview. Silently picking the wrong one fails edge cases without an error.

> **The state is the whole story.** Every variation below keeps the sort-and-walk skeleton and changes only what gets carried across the scan: a running interval, a counter, a difference array, a max-heap, a sort key, two cursors, a heap of active intervals, two sorted arrays, or a live ordered set.

---

## Variation 1: Carry One Running Interval — Merge

**What we tweak:** nothing yet. This is the base. The state is a single interval `curr`, the union of everything seen so far that is still connected.

Sort by start. Walk the intervals. For each next one:

```text
if next.start <= curr.end:  extend curr.end (they touch or overlap)
else:                       flush curr to the output, start a new curr = next
```

![Greedy merge: extend vs flush](assets/merge-intervals-line-sweep/greedy-merge.svg)

The invariant: the output list is always sorted and disjoint, and `curr` is the one interval that might still grow.

**Problem sets created**

- Merge Intervals
- Insert Interval
- Remove Covered Intervals

Code segment — the merge pass:

```go
sort.Slice(intervals, func(i, j int) bool { return intervals[i][0] < intervals[j][0] })
result := [][]int{intervals[0]}
for _, next := range intervals[1:] {
	curr := result[len(result)-1]
	if next[0] <= curr[1] { // touch or overlap
		if next[1] > curr[1] {
			curr[1] = next[1] // extend
		}
	} else {
		result = append(result, next) // gap → flush, start new
	}
}
```

Insert Interval is the same idea but the input is already sorted, so you skip the sort and do a three-phase walk: copy intervals entirely left of the new one, merge everything that overlaps it, copy the rest. That keeps it O(n).

Remove Covered Intervals is also the same skeleton with one extra sort rule — at equal start, put the *wider* interval first (descending end) — so any narrower interval at that start is guaranteed to fail the `next[1] > maxEnd` check and gets counted as covered.

---

## Variation 2: Carry A Counter — Count Overlaps

**What we tweak:** stop folding intervals into one running interval. Split each interval into its two events and carry a **counter** instead. `+1` on a start, `−1` on an end. The peak counter over the whole scan is the answer.

![State change: running interval (V1) → counter (V2)](assets/merge-intervals-line-sweep/v2-count-vs-merge.svg)

The invariant: after processing an event, `count` equals the number of intervals currently active (open) at that position.

**Problem sets created**

- Meeting Rooms (is the peak ever > 1?)
- Meeting Rooms II (what *is* the peak?)
- Divide Intervals Into Minimum Number of Groups (peak = min groups)
- My Calendar III (re-sweep after each insert; return the peak)

Code segment — sweep for the peak:

```go
type Event struct{ pos, delta int }
events := make([]Event, 0, len(intervals)*2)
for _, iv := range intervals {
	events = append(events, Event{iv[0], +1}, Event{iv[1], -1})
}
sort.Slice(events, func(i, j int) bool {
	if events[i].pos != events[j].pos {
		return events[i].pos < events[j].pos
	}
	return events[i].delta < events[j].delta // end before start at a tie
})
count, peak := 0, 0
for _, e := range events {
	count += e.delta
	if count > peak {
		peak = count
	}
}
```

Diff from Variation 1:

```diff
- result := [][]int{intervals[0]}        // carry a running interval
- if next.start <= curr.end: extend
- else: flush, start new
+ events := split each interval into (start,+1) and (end,-1)
+ sort events by position (end before start at ties)
+ count += delta; peak = max(peak, count)   // carry a counter
```

Same data, same sort-and-walk. We just stopped reconstructing intervals and started tallying how many are open. "Meeting Rooms II" is not a new algorithm; it is "what is the maximum value the merge pass's overlap count ever reached."

---

## Variation 3: Carry A Difference Array — Skip The Sort

**What we tweak:** if the coordinates are small dense integers (stops `0..1000`, years `1950..2050`), you do not need a sorted event list at all. Allocate an array indexed by coordinate, do `diff[s] += w` and `diff[e] -= w`, then a prefix sum reconstructs the count at every position in one linear pass. The "sort" is replaced by "the array index *is* the order."

![Difference array: marks at endpoints, prefix sum reconstructs the load](assets/merge-intervals-line-sweep/v3-diff-array.svg)

The invariant: after the prefix sum, `diff[i]` holds the count active at position `i` — exactly what Variation 2's counter would report there.

**Problem sets created**

- Car Pooling (does the running load ever exceed capacity?)
- Corporate Flight Bookings (report the final per-flight totals)
- Maximum Population Year (which index has the max prefix?)
- Range Addition (the prefix sum itself is the answer)
- Check if All Integers in a Range Are Covered

Code segment — bounded-range sweep:

```go
diff := make([]int, maxCoord+2)
for _, iv := range intervals { // iv = [start, end] or [weight, from, to]
	diff[iv[0]] += weight
	diff[iv[1]] -= weight // use iv[1]+1 instead if the endpoint is inclusive
}
cur, best := 0, 0
for i := range diff {
	cur += diff[i]
	if cur > best {
		best = i // or `cur`, depending on what the problem wants
	}
}
```

Diff from Variation 2:

```diff
- events := split into (pos, delta); sort by pos       // O(n log n)
- count += delta; peak = max(peak, count)
+ diff := array sized to the coordinate range          // O(n + range)
+ diff[start] += w; diff[end] -= w                     // mark, do not sort
+ prefix sum over diff; peak = max over the prefix
```

It is the same +1/−1 sweep. We just exploited a small universe to use array indexing instead of sorting. When coordinates blow up to `10^9`, you fall back to Variation 2's sorted events.

---

## Variation 4: Carry A Max-Heap — Events With A Value

**What we tweak:** until now an event carried a sign only. Now it carries a **value** (a building height), and the question is the *maximum* active value, not the *sum*. So the counter becomes a max-heap: a start pushes its height, an end removes it, and the answer changes whenever the heap's top changes.

![Skyline sweep: max-heap of active heights, emit on top change](assets/merge-intervals-line-sweep/v4-skyline-heap.svg)

The invariant: after processing the events at position `x`, the heap contains exactly the heights of buildings covering `x`, so `heap.top` is the skyline height there.

**Problem sets created**

- The Skyline Problem
- Rectangle Area II (sweep x; the "value" is the active set of y-intervals, integrated)
- Falling Squares (the "value" is stack height over a coordinate range)

Code segment — skyline sweep skeleton:

```go
// events: left edge -> (x, height, enter), right edge -> (x, height, exit)
// sort by x; at a tie: enters before exits; among enters higher first; among exits lower first
active := &MaxHeap{0}
heap.Init(active)
result := [][]int{}
for _, e := range events {
	if e.enter {
		heap.Push(active, e.height)
	} else {
		active.lazyRemove(e.height) // heaps can't delete arbitrary keys → removal-count map
	}
	top := active.peek()
	if len(result) == 0 || result[len(result)-1][1] != top {
		result = append(result, []int{e.x, top})
	}
}
```

Diff from Variation 2:

```diff
- count += delta                       // a scalar counter
- peak = max(peak, count)
+ heap.Push(height) on enter            // a max-heap of active values
+ heap.lazyRemove(height) on exit
+ emit (x, heap.top) whenever heap.top changes
```

The new wrinkle is heap deletion: you can't pull a specific element out of a binary heap cheaply, so you keep a count of "logically removed" values and discard them when they surface at the top — or use a sorted multiset. That is the entire difficulty gap between Meeting Rooms II and Skyline.

---

## Variation 5: Change The Sort Key — Sort By End, Keep The Earliest Finisher

**What we tweak:** the sort key flips from start to end. Instead of merging or counting, we walk and **greedily commit** to each interval whose start is clear of the last committed end. Sorting by *end* is the point: the interval that finishes earliest leaves the most room for everything after it. (This is "activity selection.")

![Why sort by end: earliest finish leaves the most room](assets/merge-intervals-line-sweep/v5-sort-by-end.svg)

The invariant: `lastEnd` is the end of the most recently kept interval, and every interval we skipped overlapped something we kept — so it had to go.

**Problem sets created**

- Non-overlapping Intervals (count the skips = min removals)
- Minimum Number of Arrows to Burst Balloons (count the keeps = min arrows)
- Maximum Number of Events That Can Be Attended (a heap-flavored cousin: each day, attend the available event ending soonest)

Code segment — earliest-finish greedy:

```go
sort.Slice(intervals, func(i, j int) bool { return intervals[i][1] < intervals[j][1] }) // by END
removals, lastEnd := 0, math.MinInt32
for _, iv := range intervals {
	if iv[0] >= lastEnd {
		lastEnd = iv[1] // keep
	} else {
		removals++ // overlaps a kept interval that ends no later → remove this one
	}
}
```

Diff from Variation 1:

```diff
- sort.Slice(intervals, by START)
- if next.start <= curr.end: extend       // grow a union
- else: flush, start new
+ sort.Slice(intervals, by END)
+ if iv.start >= lastEnd: keep, lastEnd = iv.end   // commit greedily
+ else: count it as removed
```

Same sort-and-walk. We swapped the sort key and changed "extend the union" into "commit and count." Burst Balloons vs Non-overlapping Intervals differ only in whether *touching* counts as a conflict (`>` vs `>=`).

---

## Variation 6: Two Cursors — Intersect Two Sorted Lists

**What we tweak:** there are now two already-sorted interval lists, and we want their pairwise intersections. One event cursor becomes **two cursors** walking in lockstep. The overlap of the two current intervals is `[max(lo), min(hi)]`; emit it if non-empty; then advance whichever interval ends first.

![Two-pointer intersection: advance the one ending sooner](assets/merge-intervals-line-sweep/v6-two-pointer.svg)

The invariant: `A[i]` and `B[j]` are the two earliest intervals not yet fully processed; everything before them is done. Advancing the one that ends sooner is safe because the other one might still reach into the next interval on its side.

**Problem sets created**

- Interval List Intersections
- Meeting Scheduler (same scan; stop at the first overlap of length ≥ `duration`)

Code segment — two-cursor merge:

```go
i, j := 0, 0
for i < len(A) && j < len(B) {
	lo := max(A[i][0], B[j][0])
	hi := min(A[i][1], B[j][1])
	if lo <= hi {
		result = append(result, []int{lo, hi})
	}
	if A[i][1] < B[j][1] {
		i++ // A's interval can't reach anything new; B's still might
	} else {
		j++
	}
}
```

Diff from Variation 1:

```diff
- one stream of events from one sorted list
- carry a running interval
+ two sorted lists, cursors i and j
+ overlap = [max(A[i].lo, B[j].lo), min(A[i].hi, B[j].hi)]
+ advance whichever interval has the smaller end
```

No merging, no heap — O(n + m). It is the same "walk sorted boundaries" idea, just zipped across two inputs.

---

## Variation 7: Carry A Heap Of Active Intervals — Fold Queries Into The Sweep

**What we tweak:** the event stream now also contains **query points**. We sort intervals and queries together (offline). As the sweep reaches a query `q`, we've pushed every interval with `start <= q` into a heap and lazily evicted every interval with `end < q` — so the heap holds exactly the intervals covering `q`. Read whatever the heap is ordered by (smallest size, etc.).

![Heap sweep with interleaved queries](assets/merge-intervals-line-sweep/v7-heap-sweep-queries.svg)

The invariant: at the moment we answer query `q`, the heap contains precisely `{ intervals : start ≤ q ≤ end }`, ordered by the metric the problem asks about.

**Problem sets created**

- Minimum Interval to Include Each Query (heap by interval size; answer = top)
- Employee Free Time (merge everyone's intervals, then the gaps between merged blocks are the answer — a sort-and-walk with a heap of next-events across `k` lists)
- Smallest Range Covering Elements from K Lists (heap of one element per list; sweep the min upward)

Code segment — offline query sweep:

```go
sort.Slice(intervals, func(i, j int) bool { return intervals[i][0] < intervals[j][0] })
order := sortedIndicesByQueryValue(queries)
h := &minHeapBySize{} // entries: [size, end]
heap.Init(h)
ptr := 0
for _, qi := range order {
	q := queries[qi]
	for ptr < len(intervals) && intervals[ptr][0] <= q { // push everything that has started
		iv := intervals[ptr]
		heap.Push(h, [2]int{iv[1] - iv[0] + 1, iv[1]})
		ptr++
	}
	for h.Len() > 0 && (*h)[0][1] < q { // evict everything that has ended
		heap.Pop(h)
	}
	if h.Len() > 0 {
		ans[qi] = (*h)[0][0]
	} else {
		ans[qi] = -1
	}
}
```

Diff from Variation 2:

```diff
- carry a scalar counter; +1 on start, -1 on end
- read the peak
+ carry a min-heap of active intervals (keyed by size / end / whatever the problem asks)
+ fold the query points into the sorted event stream
+ at each query: push all started intervals, lazily evict all ended intervals, read heap.top
```

"Offline" is the trick: because we control the order in which we answer queries, we can sweep them alongside the intervals with a single forward pointer. Streaming queries would force a different structure (that is Variation 9).

---

## Variation 8: Two Sorted Arrays — Binary-Search The Counts Directly

**What we tweak:** if all a query needs is "how many intervals cover point `q`", that number is just `(#starts ≤ q) − (#ends < q)`. Sort the start coordinates into one array and the end coordinates into another, once. Each query is then two binary searches — no sweep, no heap, nothing to maintain.

![Binary search on sorted starts[] and ends[]](assets/merge-intervals-line-sweep/v8-binary-search.svg)

The invariant: `upperBound(starts, q) − lowerBound(ends, q)` = intervals that have started but not yet ended at `q` = intervals covering `q`.

**Problem sets created**

- Number of Flowers in Full Bloom
- Find Right Interval (binary-search the sorted starts for the smallest `start ≥ thisEnd`)

Code segment — count by binary search:

```go
sort.Ints(starts)
sort.Ints(ends)
for i, q := range queries {
	bloomed := sort.SearchInts(starts, q+1) // # starts <= q
	faded := sort.SearchInts(ends, q)       // # ends   <  q
	ans[i] = bloomed - faded
}
```

Diff from Variation 7:

```diff
- carry a heap of active intervals; fold queries into a sorted sweep
- per query: push started, evict ended, read top
+ pre-sort the start coords and end coords into two arrays (once)
+ per query: two binary searches; answer = upperBound(starts,q) - lowerBound(ends,q)
```

When you only need a *count* (or a successor lookup) and the queries are read-only, you don't need to carry anything across a sweep at all — the two sorted arrays already encode every prefix count.

---

## Variation 9: Carry A Live Ordered Set — Online Intervals

**What we tweak:** intervals now arrive one at a time and the caller wants an answer after each. The sorted-event list becomes a **balanced BST / ordered set** kept disjoint at all times. Each insertion does a `log n` lookup to find its left and right neighbors, merges with any it overlaps, and reports the new state.

![Online insertion: find neighbors, merge in place](assets/merge-intervals-line-sweep/v9-online-set.svg)

The invariant: the set is always sorted and disjoint after every operation, exactly the post-condition of Variation 1's offline merge pass — but maintained incrementally instead of rebuilt.

**Problem sets created**

- My Calendar I (reject if the new interval overlaps anything)
- My Calendar II (keep a second set of "double-booked" overlaps; reject only on a triple)
- Data Stream as Disjoint Intervals (`addNum` then return the merged interval list)
- Range Module (segment tree with lazy propagation for `addRange` / `removeRange` / `queryRange`)
- Count Integers in Intervals (maintain the set plus a running total of covered integers)

Code segment — insert-and-merge into a sorted disjoint set:

```go
// set: sorted, disjoint intervals. Insert [s, e], merging neighbors it touches.
func (set *DisjointIntervals) Add(s, e int) {
	merged := []int{s, e}
	out := make([][]int, 0, len(set.iv)+1)
	placed := false
	for _, iv := range set.iv {
		if iv[1] < merged[0]-0 { // entirely left, no touch
			out = append(out, iv)
		} else if iv[0] > merged[1]+0 { // entirely right, no touch
			if !placed {
				out = append(out, merged)
				placed = true
			}
			out = append(out, iv)
		} else { // overlaps/touches → absorb
			merged[0] = min(merged[0], iv[0])
			merged[1] = max(merged[1], iv[1])
		}
	}
	if !placed {
		out = append(out, merged)
	}
	set.iv = out
}
```

(For real `O(log n)` per op, back the set with `github.com/google/btree` or a balanced BST; the slice version above is the readable `O(n)` shape that shows the merge logic.)

Diff from Variation 1:

```diff
- sort all intervals once, then one left-to-right merge pass
+ keep a sorted disjoint set live
+ on each arriving interval: log n lookup for neighbors, absorb overlaps, update the set
+ answer queries against the current set at any time
```

It is Variation 1's invariant — sorted and disjoint — held continuously rather than produced in a single batch.

---

## Problem Set: Code

Now the named problems, each with its statement and a full Go solution. Every one is a variation above; the comment names which.

### Merge Intervals — Variation 1

> **Problem statement**
>
> Given an array of intervals `intervals[i] = [start_i, end_i]`, merge all overlapping intervals and return the non-overlapping intervals that cover all the input intervals.

```go
func merge(intervals [][]int) [][]int {
	sort.Slice(intervals, func(i, j int) bool { return intervals[i][0] < intervals[j][0] })
	result := [][]int{intervals[0]}
	for _, next := range intervals[1:] {
		curr := result[len(result)-1]
		if next[0] <= curr[1] {
			if next[1] > curr[1] {
				curr[1] = next[1]
			}
		} else {
			result = append(result, next)
		}
	}
	return result
}
```

### Insert Interval — Variation 1

> **Problem statement**
>
> Given a sorted list of non-overlapping intervals and a `newInterval`, insert it so the result stays sorted and non-overlapping (merging where needed). Do it in O(n).

```go
func insert(intervals [][]int, newInterval []int) [][]int {
	result := [][]int{}
	i, n := 0, len(intervals)
	for i < n && intervals[i][1] < newInterval[0] { // entirely left
		result = append(result, intervals[i])
		i++
	}
	for i < n && intervals[i][0] <= newInterval[1] { // overlaps → absorb
		if intervals[i][0] < newInterval[0] {
			newInterval[0] = intervals[i][0]
		}
		if intervals[i][1] > newInterval[1] {
			newInterval[1] = intervals[i][1]
		}
		i++
	}
	result = append(result, newInterval)
	return append(result, intervals[i:]...)
}
```

### Remove Covered Intervals — Variation 1

> **Problem statement**
>
> Given a list of intervals, remove every interval that is covered by another interval in the list. Return the number of remaining intervals.

```go
func removeCoveredIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		if intervals[i][0] != intervals[j][0] {
			return intervals[i][0] < intervals[j][0]
		}
		return intervals[i][1] > intervals[j][1] // wider first at equal start
	})
	kept, maxEnd := 0, 0
	for _, iv := range intervals {
		if iv[1] > maxEnd {
			kept++
			maxEnd = iv[1]
		}
	}
	return kept
}
```

### Meeting Rooms II — Variation 2

> **Problem statement**
>
> Given meeting time intervals, return the minimum number of conference rooms required so that no two meetings sharing a room overlap.

```go
func minMeetingRooms(intervals [][]int) int {
	type Event struct{ pos, delta int }
	events := make([]Event, 0, len(intervals)*2)
	for _, iv := range intervals {
		events = append(events, Event{iv[0], +1}, Event{iv[1], -1})
	}
	sort.Slice(events, func(i, j int) bool {
		if events[i].pos != events[j].pos {
			return events[i].pos < events[j].pos
		}
		return events[i].delta < events[j].delta // a meeting ending at t frees the room before one starting at t
	})
	rooms, peak := 0, 0
	for _, e := range events {
		rooms += e.delta
		if rooms > peak {
			peak = rooms
		}
	}
	return peak
}
```

### Divide Intervals Into Minimum Number of Groups — Variation 2

> **Problem statement**
>
> Given `intervals[i] = [left_i, right_i]` (inclusive), partition them into the minimum number of groups so that no two intervals in the same group intersect.

```go
func minGroups(intervals [][]int) int {
	events := make([][2]int, 0, len(intervals)*2)
	for _, iv := range intervals {
		events = append(events, [2]int{iv[0], +1}, [2]int{iv[1] + 1, -1}) // +1: inclusive endpoints
	}
	sort.Slice(events, func(i, j int) bool {
		if events[i][0] != events[j][0] {
			return events[i][0] < events[j][0]
		}
		return events[i][1] < events[j][1]
	})
	active, peak := 0, 0
	for _, e := range events {
		active += e[1]
		if active > peak {
			peak = active
		}
	}
	return peak
}
```

### My Calendar III — Variation 2 (re-swept per insert)

> **Problem statement**
>
> Implement `book(start, end)` for half-open events `[start, end)`. After each booking, return the largest `k` such that some point is covered by `k` events ("max k-booking").

```go
type MyCalendarThree struct{ diff map[int]int }

func Constructor() MyCalendarThree { return MyCalendarThree{diff: map[int]int{}} }

func (c *MyCalendarThree) Book(start, end int) int {
	c.diff[start]++
	c.diff[end]--
	keys := make([]int, 0, len(c.diff))
	for k := range c.diff {
		keys = append(keys, k)
	}
	sort.Ints(keys)
	cur, best := 0, 0
	for _, k := range keys {
		cur += c.diff[k]
		if cur > best {
			best = cur
		}
	}
	return best
}
// O(n log n) per Book. For O(n log n) total across n calls: segment tree with lazy propagation.
```

### Car Pooling — Variation 3

> **Problem statement**
>
> A car has `capacity` empty seats. `trips[i] = [numPassengers_i, from_i, to_i]` means picking up `numPassengers_i` at `from_i` and dropping them at `to_i`. Return whether every trip fits without exceeding capacity. Locations are `0..1000`.

```go
func carPooling(trips [][]int, capacity int) bool {
	var diff [1002]int
	for _, t := range trips {
		num, from, to := t[0], t[1], t[2]
		diff[from] += num
		diff[to] -= num // passengers leave at `to`; not in the car at that stop
	}
	cur := 0
	for _, d := range diff {
		cur += d
		if cur > capacity {
			return false
		}
	}
	return true
}
```

### Corporate Flight Bookings — Variation 3

> **Problem statement**
>
> There are `n` flights labeled `1..n`. `bookings[i] = [first_i, last_i, seats_i]` reserves `seats_i` on every flight from `first_i` to `last_i` inclusive. Return an array of the total seats reserved per flight.

```go
func corpFlightBookings(bookings [][]int, n int) []int {
	diff := make([]int, n+2)
	for _, b := range bookings {
		diff[b[0]] += b[2]
		diff[b[1]+1] -= b[2]
	}
	ans := make([]int, n)
	cur := 0
	for f := 1; f <= n; f++ {
		cur += diff[f]
		ans[f-1] = cur
	}
	return ans
}
```

### The Skyline Problem — Variation 4

> **Problem statement**
>
> Given buildings `[left_i, right_i, height_i]`, return the skyline as a list of "key points" `[x, height]` — the left endpoint of each horizontal segment of the outline, sorted by `x`, with the final point at ground level.

```go
import "container/heap"

func getSkyline(buildings [][]int) [][]int {
	type ev struct{ x, h, typ int } // typ: 0 = enter, 1 = exit
	events := make([]ev, 0, len(buildings)*2)
	for _, b := range buildings {
		events = append(events, ev{b[0], b[2], 0}, ev{b[1], b[2], 1})
	}
	sort.Slice(events, func(i, j int) bool {
		if events[i].x != events[j].x {
			return events[i].x < events[j].x
		}
		if events[i].typ != events[j].typ {
			return events[i].typ < events[j].typ // enters before exits at a tie
		}
		if events[i].typ == 0 {
			return events[i].h > events[j].h // among enters, taller first
		}
		return events[i].h < events[j].h // among exits, shorter first
	})

	count := map[int]int{0: 1} // active heights (lazy multiset), ground always present
	h := &maxHeap{0}
	heap.Init(h)
	prev := 0
	result := [][]int{}
	for _, e := range events {
		if e.typ == 0 {
			count[e.h]++
			heap.Push(h, e.h)
		} else {
			count[e.h]--
		}
		for h.Len() > 0 && count[(*h)[0]] == 0 { // discard logically-removed tops
			heap.Pop(h)
		}
		cur := (*h)[0]
		if cur != prev {
			result = append(result, []int{e.x, cur})
			prev = cur
		}
	}
	return result
}

type maxHeap []int

func (h maxHeap) Len() int            { return len(h) }
func (h maxHeap) Less(i, j int) bool  { return h[i] > h[j] }
func (h maxHeap) Swap(i, j int)       { h[i], h[j] = h[j], h[i] }
func (h *maxHeap) Push(x any)         { *h = append(*h, x.(int)) }
func (h *maxHeap) Pop() any           { a := *h; v := a[len(a)-1]; *h = a[:len(a)-1]; return v }
```

### Non-overlapping Intervals — Variation 5

> **Problem statement**
>
> Given intervals, return the minimum number you must remove so the rest are non-overlapping.

```go
func eraseOverlapIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool { return intervals[i][1] < intervals[j][1] })
	removals, lastEnd := 0, math.MinInt32
	for _, iv := range intervals {
		if iv[0] >= lastEnd {
			lastEnd = iv[1]
		} else {
			removals++
		}
	}
	return removals
}
```

### Minimum Number of Arrows to Burst Balloons — Variation 5

> **Problem statement**
>
> Balloons are intervals `[start_i, end_i]` on the x-axis. An arrow shot at `x` bursts every balloon with `start ≤ x ≤ end`. Return the minimum number of arrows to burst them all.

```go
func findMinArrowShots(points [][]int) int {
	sort.Slice(points, func(i, j int) bool { return points[i][1] < points[j][1] })
	arrows, end := 1, points[0][1]
	for _, p := range points[1:] {
		if p[0] > end { // touching still bursts → use strict >
			arrows++
			end = p[1]
		}
	}
	return arrows
}
```

### Maximum Number of Events That Can Be Attended — Variation 5 (with a heap)

> **Problem statement**
>
> `events[i] = [start_i, end_i]`. You attend exactly one event per day, on any day in `[start_i, end_i]`. Return the maximum number of events you can attend.

```go
import "container/heap"

func maxEvents(events [][]int) int {
	sort.Slice(events, func(i, j int) bool { return events[i][0] < events[j][0] })
	h := &intMinHeap{} // end days of currently-available events
	heap.Init(h)
	attended, day, i := 0, 0, 0
	for i < len(events) || h.Len() > 0 {
		if h.Len() == 0 {
			day = events[i][0]
		}
		for i < len(events) && events[i][0] <= day {
			heap.Push(h, events[i][1])
			i++
		}
		for h.Len() > 0 && (*h)[0] < day { // already-expired events
			heap.Pop(h)
		}
		if h.Len() > 0 {
			heap.Pop(h) // attend the one ending soonest
			attended++
		}
		day++
	}
	return attended
}

type intMinHeap []int

func (h intMinHeap) Len() int            { return len(h) }
func (h intMinHeap) Less(i, j int) bool  { return h[i] < h[j] }
func (h intMinHeap) Swap(i, j int)       { h[i], h[j] = h[j], h[i] }
func (h *intMinHeap) Push(x any)         { *h = append(*h, x.(int)) }
func (h *intMinHeap) Pop() any           { a := *h; v := a[len(a)-1]; *h = a[:len(a)-1]; return v }
```

### Interval List Intersections — Variation 6

> **Problem statement**
>
> Given two lists of closed intervals, each sorted and pairwise disjoint, return the intersection of the two lists.

```go
func intervalIntersection(A, B [][]int) [][]int {
	result := [][]int{}
	i, j := 0, 0
	for i < len(A) && j < len(B) {
		lo := max(A[i][0], B[j][0])
		hi := min(A[i][1], B[j][1])
		if lo <= hi {
			result = append(result, []int{lo, hi})
		}
		if A[i][1] < B[j][1] {
			i++
		} else {
			j++
		}
	}
	return result
}
```

### Meeting Scheduler — Variation 6

> **Problem statement**
>
> Given two people's free-time slot lists and a meeting `duration`, return the earliest `[start, start+duration]` common slot, or `[]` if none exists.

```go
func minAvailableDuration(slots1, slots2 [][]int, duration int) []int {
	sort.Slice(slots1, func(i, j int) bool { return slots1[i][0] < slots1[j][0] })
	sort.Slice(slots2, func(i, j int) bool { return slots2[i][0] < slots2[j][0] })
	i, j := 0, 0
	for i < len(slots1) && j < len(slots2) {
		lo := max(slots1[i][0], slots2[j][0])
		hi := min(slots1[i][1], slots2[j][1])
		if hi-lo >= duration {
			return []int{lo, lo + duration}
		}
		if slots1[i][1] < slots2[j][1] {
			i++
		} else {
			j++
		}
	}
	return []int{}
}
```

### Minimum Interval to Include Each Query — Variation 7

> **Problem statement**
>
> Given `intervals[i] = [left_i, right_i]` and `queries[j]`, for each query return the size (`right - left + 1`) of the smallest interval that contains `queries[j]`, or `-1` if none does.

```go
import "container/heap"

func minInterval(intervals [][]int, queries []int) []int {
	sort.Slice(intervals, func(i, j int) bool { return intervals[i][0] < intervals[j][0] })
	n := len(queries)
	order := make([]int, n)
	for i := range order {
		order[i] = i
	}
	sort.Slice(order, func(a, b int) bool { return queries[order[a]] < queries[order[b]] })

	ans := make([]int, n)
	h := &sizeEndHeap{} // [size, end], min by size
	heap.Init(h)
	ptr := 0
	for _, qi := range order {
		q := queries[qi]
		for ptr < len(intervals) && intervals[ptr][0] <= q {
			iv := intervals[ptr]
			heap.Push(h, [2]int{iv[1] - iv[0] + 1, iv[1]})
			ptr++
		}
		for h.Len() > 0 && (*h)[0][1] < q {
			heap.Pop(h)
		}
		if h.Len() > 0 {
			ans[qi] = (*h)[0][0]
		} else {
			ans[qi] = -1
		}
	}
	return ans
}

type sizeEndHeap [][2]int

func (h sizeEndHeap) Len() int            { return len(h) }
func (h sizeEndHeap) Less(i, j int) bool  { return h[i][0] < h[j][0] }
func (h sizeEndHeap) Swap(i, j int)       { h[i], h[j] = h[j], h[i] }
func (h *sizeEndHeap) Push(x any)         { *h = append(*h, x.([2]int)) }
func (h *sizeEndHeap) Pop() any           { a := *h; v := a[len(a)-1]; *h = a[:len(a)-1]; return v }
```

### Employee Free Time — Variation 7

> **Problem statement**
>
> Given the working-hour intervals of several employees (each employee's list sorted and disjoint), return the list of finite common free-time intervals, sorted.

```go
type Interval struct{ Start, End int }

func employeeFreeTime(schedule [][]*Interval) []*Interval {
	all := []*Interval{}
	for _, emp := range schedule {
		all = append(all, emp...)
	}
	sort.Slice(all, func(i, j int) bool { return all[i].Start < all[j].Start })

	merged := []*Interval{all[0]}
	for _, cur := range all[1:] {
		last := merged[len(merged)-1]
		if cur.Start <= last.End {
			if cur.End > last.End {
				last.End = cur.End
			}
		} else {
			merged = append(merged, cur)
		}
	}
	free := []*Interval{}
	for i := 1; i < len(merged); i++ {
		free = append(free, &Interval{merged[i-1].End, merged[i].Start})
	}
	return free
}
```

### Number of Flowers in Full Bloom — Variation 8

> **Problem statement**
>
> `flowers[i] = [start_i, end_i]` (inclusive). For each `people[j]`, return how many flowers are in bloom at time `people[j]`.

```go
func fullBloomFlowers(flowers [][]int, people []int) []int {
	starts := make([]int, len(flowers))
	ends := make([]int, len(flowers))
	for i, f := range flowers {
		starts[i], ends[i] = f[0], f[1]
	}
	sort.Ints(starts)
	sort.Ints(ends)
	ans := make([]int, len(people))
	for i, p := range people {
		bloomed := sort.SearchInts(starts, p+1) // starts <= p
		faded := sort.SearchInts(ends, p)       // ends   <  p
		ans[i] = bloomed - faded
	}
	return ans
}
```

### Find Right Interval — Variation 8

> **Problem statement**
>
> Given intervals with unique starts, for each interval `i` find the interval `j` with the smallest `start_j ≥ end_i`; return the index of that `j`, or `-1`.

```go
func findRightInterval(intervals [][]int) []int {
	n := len(intervals)
	starts := make([][2]int, n) // [start, originalIndex]
	for i, iv := range intervals {
		starts[i] = [2]int{iv[0], i}
	}
	sort.Slice(starts, func(i, j int) bool { return starts[i][0] < starts[j][0] })
	ans := make([]int, n)
	for i, iv := range intervals {
		target := iv[1]
		lo, hi := 0, n
		for lo < hi {
			mid := (lo + hi) / 2
			if starts[mid][0] < target {
				lo = mid + 1
			} else {
				hi = mid
			}
		}
		if lo < n {
			ans[i] = starts[lo][1]
		} else {
			ans[i] = -1
		}
	}
	return ans
}
```

### My Calendar I — Variation 9

> **Problem statement**
>
> Implement `book(start, end)` for half-open events `[start, end)`. Return `true` and store the event if it does not overlap any previously stored event; otherwise return `false`.

```go
type MyCalendar struct{ booked [][2]int }

func (c *MyCalendar) Book(start, end int) bool {
	for _, b := range c.booked {
		if start < b[1] && end > b[0] { // half-open overlap test
			return false
		}
	}
	c.booked = append(c.booked, [2]int{start, end})
	return true
}
// O(n) per Book; a sorted slice + binary search on start gives O(log n) lookup.
```

### My Calendar II — Variation 9

> **Problem statement**
>
> Like My Calendar I, but a booking succeeds unless it would create a *triple* booking (some point covered by three events).

```go
type MyCalendarTwo struct {
	once, twice [][2]int
}

func (c *MyCalendarTwo) Book(start, end int) bool {
	for _, b := range c.twice {
		if start < b[1] && end > b[0] {
			return false // would be a triple booking
		}
	}
	for _, b := range c.once {
		lo, hi := max(start, b[0]), min(end, b[1])
		if lo < hi {
			c.twice = append(c.twice, [2]int{lo, hi})
		}
	}
	c.once = append(c.once, [2]int{start, end})
	return true
}
```

### Data Stream as Disjoint Intervals — Variation 9

> **Problem statement**
>
> Implement `addNum(value)` over an integer stream and `getIntervals()` returning the disjoint intervals covering all values seen so far, sorted.

```go
type SummaryRanges struct{ iv [][]int } // sorted, disjoint

func (s *SummaryRanges) AddNum(value int) {
	merged := []int{value, value}
	out := make([][]int, 0, len(s.iv)+1)
	placed := false
	for _, cur := range s.iv {
		if cur[1]+1 < merged[0] { // entirely left, not adjacent
			out = append(out, cur)
		} else if cur[0]-1 > merged[1] { // entirely right, not adjacent
			if !placed {
				out = append(out, merged)
				placed = true
			}
			out = append(out, cur)
		} else { // overlaps or adjacent → absorb
			if cur[0] < merged[0] {
				merged[0] = cur[0]
			}
			if cur[1] > merged[1] {
				merged[1] = cur[1]
			}
		}
	}
	if !placed {
		out = append(out, merged)
	}
	s.iv = out
}

func (s *SummaryRanges) GetIntervals() [][]int { return s.iv }
// O(n) per AddNum here for clarity; a balanced BST keyed by start gives O(log n).
```

---

## Amortized Analysis

The repeated inner loops do not make anything quadratic (except the deliberately-simple slice versions of the online structures, which a BST fixes):

- Sort-and-walk variations: one sort, then each event touched once → O(n log n).
- Difference array: one pass to mark, one pass to prefix-sum → O(n + range).
- Heap sweeps: each interval pushed once and popped (or lazily evicted) at most once → O((n + q) log n).
- Two-pointer: each cursor advances at most `n`/`m` times → O(n + m).

Every "while" loop in the code spends work that an earlier insertion paid for. Total pushes ≈ total pops.

---

## Decision Summary

| If the problem asks for… | Carry this state | Variation |
| --- | --- | --- |
| the merged / combined interval list | one running interval | 1 |
| the max number overlapping at once | a counter (+1 / −1) | 2 |
| same, but coordinates are small integers | a difference array, prefix-summed | 3 |
| the max active *value* (heights), not count | a max-heap, emit on top change | 4 |
| min removals / arrows / max kept | sort by **end**, greedily commit | 5 |
| intersection of two sorted lists | two cursors, advance the earlier-ending | 6 |
| per-query info about covering intervals (offline) | a heap of active intervals, queries folded into the sweep | 7 |
| per-query *count* of covering intervals (read-only) | two sorted endpoint arrays, binary search | 8 |
| answers after each interval arrives (online) | a live ordered set / BST, merge on insert | 9 |

![Decision tree](assets/merge-intervals-line-sweep/decision-tree.svg)

Recognize the variation first. The problem name should feel like a corollary — "this is Variation 2 read for the peak", "this is Variation 1's invariant kept online" — not a template you memorized.
