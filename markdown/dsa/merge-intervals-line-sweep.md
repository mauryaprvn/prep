# Merge Intervals & Line Sweep — Staff Level (Go)

> **Scope** — Every LeetCode interval-tagged pattern, explained from first principles, with idiomatic Go. Covers when each pattern applies, what invariant it maintains, subtle tie-breaking rules, and the full problem map.

---

## 1. Intuition: Why a Sweep Line Works

Imagine standing at a river and counting how many logs are floating past at any given moment. You do not need to examine every pair of logs and check whether they overlap — you only need to register "one log appeared" and "one log disappeared". The maximum count over the whole river is the answer to "how many logs were ever in the water at once."

That is the sweep line.

![Sweep line intuition](./assets/merge-intervals-line-sweep/sweep-intuition.svg)

**The central insight**: an interval `[s, e]` contributes exactly two facts to the timeline:
- At position `s`: _something starts_ → counter goes up
- At position `e`: _something ends_ → counter goes down

Between any two consecutive event positions the state is constant. So instead of reasoning about continuous ranges, you compress all the information into a sorted list of events and do one linear scan.

This is why it is O(n log n): the sort dominates, the scan is O(n).

---

## 2. The Core Mechanic

### Step 1 — Split intervals into events

```go
type Event struct {
    pos   int
    delta int // +1 = start, -1 = end
}

func toEvents(intervals [][]int) []Event {
    events := make([]Event, 0, len(intervals)*2)
    for _, iv := range intervals {
        events = append(events, Event{iv[0], +1})
        events = append(events, Event{iv[1], -1})
    }
    return events
}
```

![Event splitting](./assets/merge-intervals-line-sweep/event-points.svg)

### Step 2 — Sort events

```go
sort.Slice(events, func(i, j int) bool {
    if events[i].pos != events[j].pos {
        return events[i].pos < events[j].pos
    }
    // Tie-break: end (-1) before start (+1)
    // so [1,2] and [2,3] are NOT counted as overlapping.
    // Reverse if touching should count as overlap.
    return events[i].delta < events[j].delta
})
```

**Tie-breaking is a subtle interview question.** Two conventions:

| Convention | When `pos` ties | Effect |
|---|---|---|
| END before START | `delta < 0` sorts first | `[1,2]` and `[2,3]` → NOT overlapping at 2 |
| START before END | `delta > 0` sorts first | `[1,2]` and `[2,3]` → DO overlap at 2 |

The right choice depends on whether intervals are half-open `[s, e)` or closed `[s, e]`.

### Step 3 — Scan and track running count

```go
count, maxCount := 0, 0
for _, e := range events {
    count += e.delta
    if count > maxCount {
        maxCount = count
    }
}
// maxCount = minimum meeting rooms, maximum simultaneous intervals, etc.
```

![Prefix scan showing running count](./assets/merge-intervals-line-sweep/prefix-scan.svg)

---

## 3. Sweep Line vs. Greedy Merge vs. Difference Array

These three approaches all handle interval problems but at different abstraction levels:

| Technique | Representation | When to choose |
|---|---|---|
| **Sweep Line Events** | sorted `(pos, delta)` pairs | sparse coordinates, max overlap count, gap detection |
| **Greedy Merge** | sorted intervals, single pass | need merged interval list as output |
| **Difference Array** | array indexed by coordinate | dense bounded integer range (≤ 10⁴), prefix sum |

The difference array is just a special-cased sweep line where you can afford an array of size `maxCoord` instead of a sorted event list.

---

## 4. Pattern Catalog

![Decision tree](./assets/merge-intervals-line-sweep/decision-tree.svg)

---

### Pattern A — Sort + Greedy Merge

**When**: the problem asks you to _output_ merged or combined intervals.  
**Invariant**: `result` always holds a sorted, non-overlapping list. The last element tracks `curr_end`.  
**Trigger**: "merge all overlapping intervals", "insert an interval and merge", "remove covered intervals".

![Greedy merge visualization](./assets/merge-intervals-line-sweep/greedy-merge.svg)

#### LeetCode #56 — Merge Intervals

```go
func merge(intervals [][]int) [][]int {
    sort.Slice(intervals, func(i, j int) bool {
        return intervals[i][0] < intervals[j][0]
    })
    result := [][]int{intervals[0]}
    for _, cur := range intervals[1:] {
        last := result[len(result)-1]
        if cur[0] <= last[1] {
            if cur[1] > last[1] {
                last[1] = cur[1] // extend
            }
        } else {
            result = append(result, cur) // gap → new interval
        }
    }
    return result
}
```

**Key trick**: `cur[0] <= last[1]` is the overlap condition. When they touch (e.g., `[1,3]` and `[3,5]`), we still merge because the intervals share point 3.

#### LeetCode #57 — Insert Interval

Three-phase linear scan (no sort needed since input is already sorted):

```go
func insert(intervals [][]int, newInterval []int) [][]int {
    result := [][]int{}
    i, n := 0, len(intervals)

    // Phase 1: copy all intervals that end before newInterval starts
    for i < n && intervals[i][1] < newInterval[0] {
        result = append(result, intervals[i])
        i++
    }

    // Phase 2: merge all overlapping intervals into newInterval
    for i < n && intervals[i][0] <= newInterval[1] {
        if intervals[i][0] < newInterval[0] {
            newInterval[0] = intervals[i][0]
        }
        if intervals[i][1] > newInterval[1] {
            newInterval[1] = intervals[i][1]
        }
        i++
    }
    result = append(result, newInterval)

    // Phase 3: copy remaining intervals
    return append(result, intervals[i:]...)
}
```

**Why three phases?** The sorted input guarantees that once `intervals[i][0] > newInterval[1]`, no more overlaps are possible. This makes it O(n) not O(n log n).

#### LeetCode #1288 — Remove Covered Intervals

```go
func removeCoveredIntervals(intervals [][]int) int {
    // Sort: ascending start, descending end (so wider comes first at same start)
    sort.Slice(intervals, func(i, j int) bool {
        if intervals[i][0] != intervals[j][0] {
            return intervals[i][0] < intervals[j][0]
        }
        return intervals[i][1] > intervals[j][1]
    })
    kept, maxEnd := 0, 0
    for _, iv := range intervals {
        if iv[1] > maxEnd {
            kept++
            maxEnd = iv[1]
        }
        // else: iv is covered by the interval that set maxEnd → skip
    }
    return kept
}
```

**The descending-end trick**: at same start, the wider interval comes first. Any narrower interval at the same start is guaranteed to be covered and will fail the `iv[1] > maxEnd` check.

---

### Pattern B — Sweep Line Events (+1 / −1)

**When**: count maximum simultaneous overlaps, detect gaps, or track when count crosses a threshold.  
**Invariant**: `count` equals the number of currently active intervals after processing each event.  
**Trigger**: "minimum rooms/resources needed", "is there a free slot", "how many X are active at peak".

#### LeetCode #253 — Meeting Rooms II (minimum rooms)

```go
func minMeetingRooms(intervals [][]int) int {
    type Event struct{ pos, delta int }
    events := make([]Event, 0, len(intervals)*2)
    for _, iv := range intervals {
        events = append(events, Event{iv[0], +1})
        events = append(events, Event{iv[1], -1})
    }
    sort.Slice(events, func(i, j int) bool {
        if events[i].pos != events[j].pos {
            return events[i].pos < events[j].pos
        }
        return events[i].delta < events[j].delta // end before start at tie
    })
    maxRooms, rooms := 0, 0
    for _, e := range events {
        rooms += e.delta
        if rooms > maxRooms {
            maxRooms = rooms
        }
    }
    return maxRooms
}
```

**Interview nuance**: why end before start at tie? If a meeting ends at 9:00 and another starts at 9:00, the ending meeting frees the room before the new one needs it. Processing end first means rooms=0 after both events rather than briefly peaking at 2.

#### LeetCode #2406 — Divide Intervals Into Minimum Number of Groups

Identical structure to Meeting Rooms II — the answer is max simultaneous overlaps.

```go
func minGroups(intervals [][]int) int {
    events := make([][2]int, 0, len(intervals)*2)
    for _, iv := range intervals {
        events = append(events, [2]int{iv[0], 1})
        events = append(events, [2]int{iv[1] + 1, -1}) // half-open: end+1
    }
    sort.Slice(events, func(i, j int) bool { return events[i][0] < events[j][0] })
    ans, active := 0, 0
    for _, e := range events {
        active += e[1]
        if active > ans {
            ans = active
        }
    }
    return ans
}
```

**Note**: `iv[1]+1` makes the intervals half-open. For `[1,5]` and `[5,10]`: without +1, they share position 5 and need 2 groups. With half-open semantics they don't overlap.

#### LeetCode #732 — My Calendar III (k-booking count)

Uses a sorted-map difference array that re-sweeps on every `Book` call:

```go
type MyCalendarThree struct {
    diff map[int]int
}

func Constructor() MyCalendarThree {
    return MyCalendarThree{diff: make(map[int]int)}
}

func (c *MyCalendarThree) Book(start, end int) int {
    c.diff[start]++
    c.diff[end]--

    // Re-sweep to find new max
    keys := make([]int, 0, len(c.diff))
    for k := range c.diff {
        keys = append(keys, k)
    }
    sort.Ints(keys)

    maxK, cur := 0, 0
    for _, k := range keys {
        cur += c.diff[k]
        if cur > maxK {
            maxK = cur
        }
    }
    return maxK
}
// O(n log n) per Book call; O(n²) total across n calls.
// For O(n log n) total: segment tree with lazy propagation.
```

---

### Pattern C — Two-Pointer Intersection

**When**: two separately sorted interval lists, find overlapping segments.  
**Invariant**: the pointer on the list whose current interval ends sooner advances.  
**Trigger**: "intersection of two interval lists", "first common free slot".

#### LeetCode #986 — Interval List Intersections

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
        // advance the pointer whose interval ends sooner
        if A[i][1] < B[j][1] {
            i++
        } else {
            j++
        }
    }
    return result
}
```

**Why advance the one that ends sooner?** The one that ends later might still intersect with the next interval in the other list. The one that ends sooner can never intersect with anything to the right in the other list.

#### LeetCode #1229 — Meeting Scheduler

Find the first common free slot of length `duration`. Same two-pointer logic but stop early:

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

---

### Pattern D — Difference Array

**When**: coordinate range is bounded and dense (≤ 10⁴ or 10⁵), answer is a threshold check or max count over a fixed domain.  
**Invariant**: `diff[i]` accumulates net delta at position `i`. Prefix sum reconstructs the count at every position.  
**Trigger**: fixed stops/stations/years, "does load ever exceed capacity", "maximum population year".

#### LeetCode #1094 — Car Pooling

```go
func carPooling(trips [][]int, capacity int) bool {
    diff := [1001]int{}
    for _, trip := range trips {
        passengers, from, to := trip[0], trip[1], trip[2]
        diff[from] += passengers
        diff[to] -= passengers // passengers exit at destination, not included in ride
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
// O(max_stop) time and space — beats the sort-based approach for small coordinate range
```

**Why `diff[to] -= passengers` (not `to+1`)?** Passengers exit at `to` and are no longer in the car starting at that stop. If you wanted them to be in the car through `to`, you'd use `to+1`.

#### LeetCode #1854 — Maximum Population Year

```go
func maximumPopulation(logs [][]int) int {
    diff := [101]int{} // years 1950..2050 → offset by -1950
    for _, log := range logs {
        diff[log[0]-1950]++
        diff[log[1]-1950]-- // person is alive [birth, death), so subtract at death
    }
    maxPop, maxYear, cur := 0, 1950, 0
    for i, d := range diff {
        cur += d
        if cur > maxPop {
            maxPop = cur
            maxYear = 1950 + i
        }
    }
    return maxYear
}
```

#### LeetCode #1109 — Corporate Flight Bookings

```go
func corpFlightBookings(bookings [][]int, n int) []int {
    diff := make([]int, n+2)
    for _, b := range bookings {
        diff[b[0]] += b[2]
        diff[b[1]+1] -= b[2]
    }
    ans := make([]int, n)
    cur := 0
    for i := 1; i <= n; i++ {
        cur += diff[i]
        ans[i-1] = cur
    }
    return ans
}
```

---

### Pattern E — Offline Heap Sweep (Sort queries + min-heap)

**When**: given a set of queries (point lookups), answer each with information from overlapping intervals.  
**Invariant**: the heap always contains only intervals whose `start <= query`. We evict intervals whose `end < query` before reading the top.  
**Trigger**: "for each query point, find the smallest/largest/any interval covering it", "minimum interval size containing query".

#### LeetCode #1851 — Minimum Interval to Include Each Query

```go
import "container/heap"

type minHeap [][2]int // [size, end]

func (h minHeap) Len() int            { return len(h) }
func (h minHeap) Less(i, j int) bool  { return h[i][0] < h[j][0] }
func (h minHeap) Swap(i, j int)       { h[i], h[j] = h[j], h[i] }
func (h *minHeap) Push(x any)         { *h = append(*h, x.([2]int)) }
func (h *minHeap) Pop() any           { a := *h; v := a[len(a)-1]; *h = a[:len(a)-1]; return v }

func minInterval(intervals [][]int, queries []int) []int {
    // Sort intervals by start
    sort.Slice(intervals, func(i, j int) bool { return intervals[i][0] < intervals[j][0] })

    // Sort query indices by query value
    n := len(queries)
    qIdx := make([]int, n)
    for i := range qIdx { qIdx[i] = i }
    sort.Slice(qIdx, func(i, j int) bool { return queries[qIdx[i]] < queries[qIdx[j]] })

    ans := make([]int, n)
    h := &minHeap{}
    heap.Init(h)
    ivIdx := 0

    for _, qi := range qIdx {
        q := queries[qi]
        // Push all intervals starting at or before q
        for ivIdx < len(intervals) && intervals[ivIdx][0] <= q {
            iv := intervals[ivIdx]
            heap.Push(h, [2]int{iv[1] - iv[0] + 1, iv[1]})
            ivIdx++
        }
        // Evict intervals that have already ended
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
```

**Why offline?** Sorting both intervals and queries together lets us sweep with a single pointer. If queries were online (streaming), we'd need a different structure.

#### LeetCode #759 — Employee Free Time

Flatten all schedules, sort, merge, then find gaps between consecutive merged intervals:

```go
type Interval struct{ Start, End int }

func employeeFreeTime(schedule [][]*Interval) []*Interval {
    all := []*Interval{}
    for _, emp := range schedule {
        all = append(all, emp...)
    }
    sort.Slice(all, func(i, j int) bool { return all[i].Start < all[j].Start })

    // Merge
    merged := []*Interval{all[0]}
    for _, cur := range all[1:] {
        last := merged[len(merged)-1]
        if cur.Start <= last.End {
            if cur.End > last.End { last.End = cur.End }
        } else {
            merged = append(merged, cur)
        }
    }

    // Gaps between consecutive merged intervals = free time
    free := []*Interval{}
    for i := 1; i < len(merged); i++ {
        free = append(free, &Interval{merged[i-1].End, merged[i].Start})
    }
    return free
}
```

---

### Pattern F — Interval Scheduling Greedy

**When**: maximize intervals kept (or minimize intervals removed) with no overlaps.  
**Invariant**: always commit to the interval with the earliest end time — it leaves the most room for future intervals.  
**Trigger**: "minimum number of intervals to remove", "minimum arrows to burst balloons", "maximum events you can attend".

#### LeetCode #435 — Non-overlapping Intervals

```go
func eraseOverlapIntervals(intervals [][]int) int {
    sort.Slice(intervals, func(i, j int) bool {
        return intervals[i][1] < intervals[j][1] // sort by END
    })
    removals, lastEnd := 0, math.MinInt32
    for _, iv := range intervals {
        if iv[0] >= lastEnd {
            lastEnd = iv[1] // keep this interval
        } else {
            removals++ // overlap → remove the current one (it ends later, worse choice)
        }
    }
    return removals
}
```

**Why sort by end, not start?** Sorting by start leads to a greedy that fails when a very long interval starting early prevents many short intervals. Sorting by end — the "activity selection" greedy — is provably optimal.

#### LeetCode #452 — Minimum Arrows to Burst Balloons

Identical greedy: minimum non-overlapping groups = minimum arrows. One arrow covers all balloons sharing a point.

```go
func findMinArrowShots(points [][]int) int {
    sort.Slice(points, func(i, j int) bool { return points[i][1] < points[j][1] })
    arrows, end := 1, points[0][1]
    for _, p := range points[1:] {
        if p[0] > end { // new group needed
            arrows++
            end = p[1]
        }
    }
    return arrows
}
```

**Difference from #435**: here touching (`p[0] == end`) counts as "same group" so we use `>` not `>=`.

#### LeetCode #1353 — Maximum Number of Events Attended

Attend one event per day. Use a min-heap of end times for available events — always attend the one ending soonest:

```go
func maxEvents(events [][]int) int {
    sort.Slice(events, func(i, j int) bool { return events[i][0] < events[j][0] })
    h := &MinHeap{} // min-heap of end days
    heap.Init(h)
    attended, day, i := 0, 0, 0
    for i < len(events) || h.Len() > 0 {
        if h.Len() == 0 {
            day = events[i][0]
        }
        // Add all events starting today
        for i < len(events) && events[i][0] <= day {
            heap.Push(h, events[i][1])
            i++
        }
        // Evict events that have already ended
        for h.Len() > 0 && (*h)[0] < day {
            heap.Pop(h)
        }
        // Attend the soonest-ending available event
        if h.Len() > 0 {
            heap.Pop(h)
            attended++
        }
        day++
    }
    return attended
}

type MinHeap []int
func (h MinHeap) Len() int           { return len(h) }
func (h MinHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h MinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *MinHeap) Pop() any          { a := *h; v := a[len(a)-1]; *h = a[:len(a)-1]; return v }
```

---

### Pattern G — My Calendar / Online Booking

**When**: intervals arrive one-by-one (online), check or count bookings after each insertion.

#### LeetCode #729 — My Calendar I (no double booking)

```go
type MyCalendar struct {
    booked [][2]int
}

func (c *MyCalendar) Book(start, end int) bool {
    for _, b := range c.booked {
        // overlap iff start < b.end AND end > b.start
        if start < b[1] && end > b[0] {
            return false
        }
    }
    c.booked = append(c.booked, [2]int{start, end})
    return true
}
// O(n) per Book. For O(log n): use a sorted slice + binary search on start times.
```

#### LeetCode #731 — My Calendar II (no triple booking)

Maintain two sets: `once` (booked once) and `twice` (booked twice). A new booking is rejected only if it overlaps with `twice`:

```go
type MyCalendarTwo struct {
    once, twice [][2]int
}

func (c *MyCalendarTwo) Book(start, end int) bool {
    for _, b := range c.twice {
        if start < b[1] && end > b[0] {
            return false // triple booking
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

---

### Pattern H — Geometric Sweep (Skyline / Rectangle Area)

**When**: 2D intervals or rectangles; the "sweep" moves along the x-axis while a secondary structure (heap, segment tree) manages active heights or y-intervals.

#### LeetCode #218 — The Skyline Problem

```go
import "container/heap"

type MaxHeap []int

func (h MaxHeap) Len() int           { return len(h) }
func (h MaxHeap) Less(i, j int) bool { return h[i] > h[j] }
func (h MaxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MaxHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *MaxHeap) Pop() any          { a := *h; v := a[len(a)-1]; *h = a[:len(a)-1]; return v }

func getSkyline(buildings [][]int) [][]int {
    events := [][3]int{} // [x, height, type]: type=-1 start, type=+1 end
    for _, b := range buildings {
        events = append(events, [3]int{b[0], b[2], -1}) // enter: negative type sorts first
        events = append(events, [3]int{b[1], b[2], +1}) // exit
    }
    sort.Slice(events, func(i, j int) bool {
        if events[i][0] != events[j][0] { return events[i][0] < events[j][0] }
        if events[i][2] != events[j][2] { return events[i][2] < events[j][2] } // enter before exit
        if events[i][2] == -1 { return events[i][1] > events[j][1] } // higher start first
        return events[i][1] < events[j][1]                             // lower end first
    })

    active := &MaxHeap{0}
    heap.Init(active)
    result := [][]int{}

    for _, e := range events {
        x, h, typ := e[0], e[1], e[2]
        if typ == -1 {
            heap.Push(active, h)
        } else {
            // Lazy deletion: mark h as removed
            // (full implementation uses a count map for lazy removal)
            _ = h
        }
        maxH := (*active)[0]
        if len(result) == 0 || result[len(result)-1][1] != maxH {
            result = append(result, []int{x, maxH})
        }
    }
    return result
}
// Note: production version uses a removal map or sorted multiset for true O(n log n).
// The above sketch shows the sweep structure; heap deletion requires lazy removal.
```

**Skyline key points**:
- Enter events sort before exit events at same x (tie-break: type -1 < +1).
- At same x with same type: higher buildings enter first (so the new max is captured correctly), lower buildings exit first.
- Record a key point whenever `max(heap)` changes.

---

### Pattern I — Binary Search on Sorted Endpoints

**When**: for each query point `q`, count intervals whose `start <= q` and `end >= q`. No merging needed.  
**Trick**: maintain two sorted arrays `starts[]` and `ends[]`. Use `upper_bound(starts, q)` - `lower_bound(ends, q)`.

#### LeetCode #2251 — Number of Flowers in Full Bloom

```go
func fullBloomFlowers(flowers [][]int, people []int) []int {
    starts := make([]int, len(flowers))
    ends := make([]int, len(flowers))
    for i, f := range flowers {
        starts[i] = f[0]
        ends[i] = f[1]
    }
    sort.Ints(starts)
    sort.Ints(ends)

    ans := make([]int, len(people))
    for i, p := range people {
        // flowers started: count of starts[j] <= p
        bloomed := sort.SearchInts(starts, p+1) // upper_bound(p)
        // flowers ended: count of ends[j] < p
        faded := sort.SearchInts(ends, p) // lower_bound(p)
        ans[i] = bloomed - faded
    }
    return ans
}
```

**Invariant**: `bloomed - faded` = flowers currently in bloom at time `p`. This works because started-but-not-yet-faded = in bloom.

#### LeetCode #436 — Find Right Interval

For each interval, binary-search for the smallest `start >= end`:

```go
func findRightInterval(intervals [][]int) []int {
    n := len(intervals)
    starts := make([][2]int, n) // [start, original index]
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

---

### Pattern J — Ordered Set / Segment Tree (Dynamic)

**When**: intervals arrive online and you need O(log n) per insertion + O(log n) query for coverage, overlap count, or interval merge.

#### LeetCode #352 — Data Stream as Disjoint Intervals

Use a sorted map (Go: `btree` or manual sorted slice) keyed by start. On `addNum`, find neighbors and merge:

```go
// Conceptual Go using a sorted map emulated with sort.Search:
type SummaryRanges struct {
    intervals [][]int // always sorted, disjoint
}

func (s *SummaryRanges) AddNum(value int) {
    newIv := []int{value, value}
    result := [][]int{}
    inserted := false
    for _, iv := range s.intervals {
        if inserted || iv[1]+1 < newIv[0] {
            result = append(result, iv)
        } else if iv[0]-1 > newIv[1] {
            if !inserted {
                result = append(result, newIv)
                inserted = true
            }
            result = append(result, iv)
        } else {
            // merge
            if iv[0] < newIv[0] { newIv[0] = iv[0] }
            if iv[1] > newIv[1] { newIv[1] = iv[1] }
        }
    }
    if !inserted {
        result = append(result, newIv)
    }
    s.intervals = result
}

func (s *SummaryRanges) GetIntervals() [][]int { return s.intervals }
// O(n) per AddNum. True O(log n) requires a balanced BST (e.g., github.com/google/btree).
```

#### LeetCode #715 — Range Module

Segment tree with lazy propagation for O(log n) `addRange`, `removeRange`, `queryRange`. Beyond scope for an interview — sketch the approach:

```
- Build a segment tree over [0, 10^9] with coordinate compression
- addRange [l, r): set all nodes in range to 1
- removeRange [l, r): set all nodes in range to 0
- queryRange [l, r): check all nodes in range are 1
- Lazy propagation avoids updating every leaf
```

---

## 5. LeetCode Problem Map

### Core 6 (NeetCode 150)

| # | Problem | Pattern | Difficulty |
|---|---|---|---|
| 57 | Insert Interval | A — Greedy Merge | Medium |
| 56 | Merge Intervals | A — Greedy Merge | Medium |
| 435 | Non-overlapping Intervals | F — Sched. Greedy | Medium |
| 252 | Meeting Rooms | B — Sweep Events | Easy |
| 253 | Meeting Rooms II | B — Sweep Events | Medium |
| 1851 | Min Interval for Each Query | E — Heap Sweep | Hard |

### Extended Set

| # | Problem | Pattern | Difficulty |
|---|---|---|---|
| 986 | Interval List Intersections | C — Two Pointer | Medium |
| 1229 | Meeting Scheduler | C — Two Pointer | Medium |
| 1094 | Car Pooling | D — Diff Array | Medium |
| 1109 | Corporate Flight Bookings | D — Diff Array | Medium |
| 1854 | Maximum Population Year | D — Diff Array | Easy |
| 370 | Range Addition | D — Diff Array | Medium |
| 1893 | Check if Range Covered | D — Diff Array | Easy |
| 759 | Employee Free Time | E — Heap Sweep | Hard |
| 632 | Smallest Range (K Lists) | E — Heap Sweep | Hard |
| 452 | Min Arrows to Burst Balloons | F — Sched. Greedy | Medium |
| 1353 | Max Events Attended | F — Sched. Greedy | Medium |
| 1288 | Remove Covered Intervals | A — Greedy Merge | Medium |
| 1272 | Remove Interval | A — Greedy Merge | Medium |
| 729 | My Calendar I | G — Online Booking | Medium |
| 731 | My Calendar II | G — Online Booking | Medium |
| 732 | My Calendar III | B/G — Sweep+BST | Hard |
| 218 | The Skyline Problem | H — Geometric | Hard |
| 850 | Rectangle Area II | H — Geometric | Hard |
| 352 | Data Stream as Disjoint Intervals | J — Ordered Set | Hard |
| 715 | Range Module | J — Seg Tree | Hard |
| 699 | Falling Squares | J — Seg Tree | Hard |
| 2251 | Flowers in Full Bloom | I — Binary Search | Hard |
| 436 | Find Right Interval | I — Binary Search | Medium |
| 2406 | Divide Intervals Into Groups | B — Sweep Events | Medium |
| 2276 | Count Integers in Intervals | J — Ordered Set | Hard |
| 2158 | Amount of New Area Painted | A+J — Sweep+Set | Hard |
| 1235 | Max Profit in Job Scheduling | DP + Binary Search | Hard |

---

## 6. Complexity Reference

| Pattern | Time | Space | Notes |
|---|---|---|---|
| A — Sort + Greedy | O(n log n) | O(n) | Single pass after sort |
| B — Sweep Events | O(n log n) | O(n) | 2n events, sort + scan |
| C — Two Pointer | O(n + m) | O(1) | Both lists must be pre-sorted |
| D — Diff Array | O(n + M) | O(M) | M = coordinate range |
| E — Heap Sweep | O((n+q) log n) | O(n) | q = number of queries |
| F — Sched. Greedy | O(n log n) | O(1) | Sort by end, single pass |
| G — Online Booking | O(n²) naive, O(n log n) with BST | O(n) | |
| H — Geometric | O(n log n) | O(n) | Lazy heap removal needed |
| I — Binary Search | O((n+q) log n) | O(n) | Pre-sort starts and ends |
| J — Ordered Set | O(n log n) amortized | O(n) | Each num inserted/merged once |

---

## 7. Interview Framing

**"Which approach do you reach for first?"**  
> Sort + greedy merge for output problems. Sweep events (+1/−1) for counting problems. Difference array when the coordinate range is small. Two pointers when both lists are pre-sorted. Heap sweep when queries are offline.

**"What's the hardest part to get right in sweep line?"**  
> The tie-breaking rule at equal positions. Whether end-before-start or start-before-end depends on whether the problem treats touching intervals as overlapping. Get this wrong and edge cases fail silently.

**"How do you scale sweep line to 10⁹ coordinates?"**  
> Replace the difference array with a sorted event list. The array-based diff is bounded by coordinate range; the event list is bounded by number of intervals.

**"Can you do Meeting Rooms II without sweep line?"**  
> Yes — sort starts and ends into two separate arrays, then do a two-pointer merge scan. Functionally equivalent, slightly different code shape.

**"What makes #218 Skyline harder than Meeting Rooms II?"**  
> Two additional complexities: (1) the "active height" you care about is the maximum, not the sum, so you need a max-heap, not a counter; (2) heap deletion is lazy — you can't efficiently delete a specific element from a heap, so you track a removal count or use a sorted multiset.
