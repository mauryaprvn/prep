# Priority Queue And Heap In Go

Audience: senior and staff interviews
Language: Go 1.22
Goal: learn priority queues as a sequence of small changes, then practice with complete Go solutions.

This tutorial has two halves:

1. **Incremental pattern builder**: each variation shows only what changed from the previous pattern.
2. **Full problem solutions**: proper problem statement, pattern fit, and complete Go code live after the pattern sections.

Source scan used for this tutorial:

- [LeetCode Heap / Priority Queue problem list](https://leetcode.com/problem-list/heap-priority-queue/) for the interview problem surface.
- [AlgoMonster heap introduction](https://algo.monster/problems/heap_intro) and heap-tagged pattern writeups for framing.
- [TakeUForward priority queue using binary heaps](https://takeuforward.org/data-structure/introduction-to-priority-queues-using-binary-heaps/) for prerequisite heap operations and common variations.
- [Go `container/heap`](https://pkg.go.dev/container/heap) for the exact Go API.

Before reaching for a heap, answer these:

```text
What does one heap entry represent?
What does the root prove?
What invariant must remain true after every push/pop?
```

---

## Part 1: Incremental Pattern Builder

### 0. Heap Invariant

A binary heap is a **complete binary tree** stored in a flat array. For a min-heap, every parent is ordered before its children, so the global minimum is at index `0`.

```text
Array:  [1,  3,  5,  7,  9,  8,  6]
Index:   0   1   2   3   4   5   6

parent(i) = (i-1)/2
left(i)   = 2i+1
right(i)  = 2i+2
```

![The same seven values as an array and as a tree: index 4 finds its parent at index 1 with (4 - 1) / 2](assets/priority-queue/heap-structure.svg)

| Operation | Time | Why |
|-----------|------|-----|
| Peek root | O(1) | root is always index `0` |
| Push | O(log n) | append, then sift up |
| Pop root | O(log n) | move last item to root, then sift down |
| Build heap | O(n) | bottom-up heapify does less total work than n pushes |
| Remove arbitrary item | O(log n) | needs current index plus `heap.Remove` |
| Update priority | O(log n) | needs current index plus `heap.Fix` |

Two local repairs maintain the invariant:

- **Sift up** after push: the new leaf may outrank its parent.
- **Sift down** after pop: the replacement root may be worse than one of its children.

![Push 2 swaps up past 7 and 3 and stops under 1; pop moves 6 to the root and swaps it down past 3](assets/priority-queue/sift-operations.svg)

### 1. Base Go Min-Heap

Go's `container/heap` package is intentionally low-level. You own the slice, the comparison, and the append/remove methods. The package owns the sift repair.

```go
type MinHeap []int

func (h MinHeap) Len() int           { return len(h) }
func (h MinHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h MinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *MinHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}
```

The Go rule to remember:

```text
Call heap.Push(h, x) and heap.Pop(h).
Do not call h.Push(x) or h.Pop() directly in solution logic.
```

Your `Push` method only appends. Your `Pop` method only removes the last array element. The package-level functions do the root swap and repair.

### 2. Variation: Min-Heap To Max-Heap

**Delta from previous step:** only `Less` changes.

```go
func (h MaxHeap) Less(i, j int) bool {
    return h[i] > h[j] // flipped comparator
}
```

That one line changes what the root proves:

| Heap | Root proves | Common use |
|------|-------------|------------|
| Min-heap | smallest active item | get/evict minimum |
| Max-heap | largest active item | get/evict maximum |

Interview trap: to keep the **k largest** values, you usually use a **min-heap** of size `k`, because the root is the smallest value you are willing to keep. To keep the **k smallest**, use a **max-heap** of size `k`.

### 3. Variation: Scalar Priority To Structured Entry

**Delta from previous step:** the heap stores an entry with a priority and tie-breakers instead of a raw `int`.

```go
type Entry struct {
    priority int
    id       int
}

func (h EntryHeap) Less(i, j int) bool {
    if h[i].priority == h[j].priority {
        return h[i].id < h[j].id // deterministic tie-break
    }
    return h[i].priority < h[j].priority
}
```

Most interview problems need this:

- top k frequent: `priority = frequency`
- k closest points: `priority = distance`
- CPU scheduling: `priority = processing time`, tie by original index
- skyline: `priority = height`, tie by right edge
- Dijkstra: `priority = best known distance`

Go's heap is not stable. If equal priorities must be deterministic, put the tie-breaker inside `Less`.

### 4. Variation: Unbounded Heap To Fixed-Size Top-K

**Delta from previous step:** the heap is capped at `k`; the root becomes the item to evict.

```go
heap.Push(h, candidate)
if h.Len() > k {
    heap.Pop(h) // remove worst item among the kept k
}
```

For `k` largest values:

```text
Heap type: min-heap
Heap invariant: contains the k largest values seen so far
Root meaning: kth largest, also the weakest kept value
```

![Streaming 3, 2, 1, 5, 6, 4 through a min-heap capped at 2 leaves 5 and 6, and the root 5 is the 2nd largest](assets/priority-queue/top-k-pattern.svg)

The figure traces [LC 215](https://leetcode.com/problems/kth-largest-element-in-an-array/) Example 1.

The root isn't always the answer to return. Sometimes it is the boundary that tells you what to evict.

### 5. Variation: One Heap To Two Heaps

**Delta from previous step:** one root cannot expose both sides of a distribution, so split the data into two heaps.

```text
lo: max-heap holding lower half
hi: min-heap holding upper half

Invariants:
  lo.root <= hi.root
  len(lo) == len(hi) OR len(lo) == len(hi)+1
```

Incremental insertion protocol:

```go
heap.Push(&lo, x)

if hi.Len() > 0 && lo[0] > hi[0] {
    heap.Push(&hi, heap.Pop(&lo))
}
if lo.Len() > hi.Len()+1 {
    heap.Push(&hi, heap.Pop(&lo))
}
if hi.Len() > lo.Len() {
    heap.Push(&lo, heap.Pop(&hi))
}
```

![lo holds the 3 smallest values as a max-heap, hi holds the 3 largest as a min-heap, and the median is the average of the two roots](assets/priority-queue/two-heaps-partition.svg)

The two heaps split the data into two halves:

- `lo.root` is the largest value in the lower half.
- `hi.root` is the smallest value in the upper half.
- The median lives at the boundary between them.

### 6. Variation: Element Heap To Cursor Heap

**Delta from previous step:** a heap entry points into a sorted stream instead of representing a standalone value.

```go
type Cursor struct {
    value int
    row   int
    col   int
}
```

K-way merge loop:

```go
for each sorted stream s:
    push first cursor from s

for heap not empty:
    cur := pop minimum cursor
    emit cur.value
    if cur stream has a next item:
        push next cursor from same stream
```

![Three sorted lists, one cursor each: the heap root is the next value to output, and popping it pushes the next value from the same list](assets/priority-queue/k-way-merge-cursors.svg)

The invariant: **one active cursor per stream**. The root is the next globally smallest candidate across all streams.

A sorted matrix is the same loop with each row as a stream. Start with one cursor per row and stop at the kth pop ([LC 378](https://leetcode.com/problems/kth-smallest-element-in-a-sorted-matrix/)).

```text
Input:  matrix = [[1,5,9],[10,11,13],[12,13,15]], k = 8
Output: 13
```

![Sorted matrix with k = 8: the eight pops come out as 1, 5, 9, 10, 11, 12, 13, 13, so the answer is 13](assets/priority-queue/kth-smallest-matrix.svg)

### 7. Variation: Available-Now Heap

**What problem this solves:** you are repeatedly asked to choose the best item, but some items cannot be chosen yet.

A plain top-k or k-way merge heap assumes every heap entry is already a valid candidate. Many interview problems add a gate:

- a task cannot run before its enqueue time;
- a project cannot be chosen before you have enough capital;
- a room cannot be reused before its previous meeting ends;
- a task type cannot be reused until its cooldown expires.

**Delta from previous step:** add an **unlock step** before every greedy choice. The heap contains only candidates that are valid *right now*.

```text
sort or queue candidates by the condition that makes them available

for each decision point:
    move newly available candidates into the heap
    choose heap.root as the best available candidate
```

Concrete CPU example:

```text
tasks:     [enqueue=1,duration=8], [enqueue=2,duration=1], [enqueue=10,duration=1]
time=1:    only task 0 is available, so CPU must run it
time=9:    task 1 is available; task 2 is still future
time=10:   task 2 becomes available
```

![The heap only ever holds tasks that have arrived: waiting tasks are unlocked into the heap at each decision time](assets/priority-queue/available-now-heap.svg)

If you put all tasks into the heap immediately by duration, you would incorrectly run the duration-1 task before it has arrived. The heap finds the **best among currently eligible candidates**, not the best overall.

Examples:

| Problem | What is not immediately eligible? | Heap root after unlock |
|---------|------------------------------------|------------------------|
| Meeting Rooms II ([LC 253](https://leetcode.com/problems/meeting-rooms-ii/)) | rooms occupied by meetings that have not ended | earliest ending active room |
| IPO ([LC 502](https://leetcode.com/problems/ipo/)) | projects requiring more capital than you currently have | max profit among affordable projects |
| Single-Threaded CPU ([LC 1834](https://leetcode.com/problems/single-threaded-cpu/)) | tasks whose enqueue time is in the future | shortest available task |
| Task Scheduler ([LC 621](https://leetcode.com/problems/task-scheduler/)) | task types still in cooldown | highest remaining available frequency |

The proof is usually an exchange argument: once eligibility is respected, choosing a worse available candidate cannot improve the future compared with choosing the best available candidate.

### 8. Variation: Lazy Deletion

**What problem this solves:** an item becomes invalid, but it may be buried inside the heap where Go cannot remove it cheaply by value.

A heap is good at removing the root. It is not good at this operation:

```text
delete the value that left the sliding window,
even if that value is currently somewhere in the middle of the heap array
```

That shows up in:

- sliding window median: the outgoing value may be inside `lo` or `hi`, not at the root;
- skyline: a building may have ended, but a taller building may still sit above it;
- shortest path with stale states: an older worse distance may remain in the heap after a better one is found.

**Delta from previous step:** separate **logical deletion** from **physical deletion**.

```text
when x expires:
    mark x as deleted

before trusting the root:
    while root is marked deleted:
        physically pop root
```

Go-shaped root pruning:

```go
delayed[x]++

for h.Len() > 0 && delayed[(*h)[0]] > 0 {
    delayed[(*h)[0]]--
    heap.Pop(h)
}
```

Mini trace:

```text
max-heap physical contents: [9, 7, 5, 3]
value 7 leaves the window
7 is not root, so do not search the heap array
mark delayed[7]++

later, after 9 is popped:
root is 7
delayed[7] > 0, so pop and discard it
```

![7 leaves while buried, so it is only marked; after 9 pops, 7 reaches the root, is found marked, and is discarded](assets/priority-queue/lazy-deletion.svg)

The heap may contain stale values, but the root is cleaned before use. So the invariant is **the root is valid after pruning**, not that every value in the heap is valid.

Use lazy deletion when:

- the expiring value may be buried inside the heap;
- duplicates make direct index tracking awkward;
- only the root needs to be correct before each answer.

Use an indexed heap when:

- you need frequent arbitrary delete or priority update;
- memory growth from stale entries is unacceptable;
- each item has a stable identity.

Indexed heap delta:

```go
func (pq IndexedPQ) Swap(i, j int) {
    pq[i], pq[j] = pq[j], pq[i]
    pq[i].index = i
    pq[j].index = j
}

func (pq *IndexedPQ) Update(item *Item, priority int) {
    item.priority = priority
    heap.Fix(pq, item.index)
}
```

### 9. Variation: Greedy Heap To Best-First Search

**Delta from previous step:** heap entries are states. Popping a state finalizes it only if the priority order is monotonic.

```go
for heap not empty:
    cur := heap.Pop(h).(State)
    if cur.priority != best[cur.node] {
        continue // stale state
    }

    for each edge from cur:
        next := relax(cur, edge)
        if next improves best[edge.to]:
            best[edge.to] = next
            heap.Push(h, nextState)
```

![B is pushed with distance 4, then improved to 3 through C; the old (B, 4) entry is skipped when it pops](assets/priority-queue/best-first-stale-state.svg)

This is Dijkstra's shape. It works with non-negative edge weights because extending a path cannot make it cheaper. It also works for max probability paths because multiplying by probabilities in `[0, 1]` cannot make a path more likely.

### 10. Variation: Heap Alone To Line Sweep + Heap

**Delta from previous step:** sorting defines the timeline or coordinate order; the heap stores active intervals.

```go
sort events by x

for each x:
    add intervals starting at or before x
    remove intervals ending at or before x
    root := best active interval
```

This pattern appears in skyline, meeting rooms, calendar overlap, employee free time, and resource allocation. The root proves something only relative to the current sweep coordinate.

---

## Part 2: Full Problem Statements And Go Solutions

Each full solution below includes the problem statement, the pattern fit, and complete Go code for that problem. LeetCode usually supplies `package`, imports, and problem structs; when running locally, include the imports shown in each snippet comment.

### [LC 215](https://leetcode.com/problems/kth-largest-element-in-an-array/): Kth Largest Element In An Array

**Problem statement:** Given an integer array `nums` and integer `k`, return the kth largest element in the array. It is the kth largest in sorted order, not the kth distinct value.

```text
Input:  nums = [3,2,1,5,6,4], k = 2
Output: 5
```

**Pattern fit:** fixed-size top-k. Keep a min-heap of size `k`; the root is the weakest value among the k largest values seen so far.

![Streaming 3, 2, 1, 5, 6, 4 through a min-heap capped at 2 leaves 5 and 6, and the root 5 is the 2nd largest](assets/priority-queue/top-k-pattern.svg)

```go
// imports: container/heap
type MinHeap []int

func (h MinHeap) Len() int           { return len(h) }
func (h MinHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h MinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *MinHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func findKthLargest(nums []int, k int) int {
    h := &MinHeap{}
    heap.Init(h)

    for _, v := range nums {
        heap.Push(h, v)
        if h.Len() > k {
            heap.Pop(h)
        }
    }
    return (*h)[0]
}
```

Complexity: O(n log k) time, O(k) space. Quickselect is O(n) average time, but the heap version handles streams naturally.

### [LC 703](https://leetcode.com/problems/kth-largest-element-in-a-stream/): Kth Largest Element In A Stream

**Problem statement:** Design a class that receives an initial stream and supports `Add(val)`, returning the kth largest element after each insertion.

```text
Input:  k = 3, nums = [4,5,8,2]
        add(3), add(5), add(10), add(9), add(4)
Output: 4, 5, 5, 8, 8
```

**Pattern fit:** same fixed-size top-k invariant, but the heap persists across calls.

```go
// imports: container/heap
type StreamMinHeap []int

func (h StreamMinHeap) Len() int           { return len(h) }
func (h StreamMinHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h StreamMinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *StreamMinHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *StreamMinHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

type KthLargest struct {
    k int
    h *StreamMinHeap
}

func Constructor(k int, nums []int) KthLargest {
    h := &StreamMinHeap{}
    heap.Init(h)
    kl := KthLargest{k: k, h: h}
    for _, v := range nums {
        kl.Add(v)
    }
    return kl
}

func (kl *KthLargest) Add(val int) int {
    heap.Push(kl.h, val)
    if kl.h.Len() > kl.k {
        heap.Pop(kl.h)
    }
    return (*kl.h)[0]
}
```

### [LC 347](https://leetcode.com/problems/top-k-frequent-elements/): Top K Frequent Elements

**Problem statement:** Given an integer array `nums` and integer `k`, return the `k` most frequent elements.

```text
Input:  nums = [1,1,1,2,2,3], k = 2
Output: [1,2]
```

**Pattern fit:** fixed-size top-k with structured entries. The priority is frequency, not value.

![Counts 1 x3, 2 x2, 3 x1; a size-2 heap by frequency evicts 3 and keeps 2 and 1](assets/priority-queue/top-k-frequent.svg)

```go
// imports: container/heap
type FreqEntry struct {
    value int
    freq  int
}

type FreqHeap []FreqEntry

func (h FreqHeap) Len() int { return len(h) }
func (h FreqHeap) Less(i, j int) bool {
    if h[i].freq == h[j].freq {
        return h[i].value < h[j].value
    }
    return h[i].freq < h[j].freq
}
func (h FreqHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *FreqHeap) Push(x any)   { *h = append(*h, x.(FreqEntry)) }
func (h *FreqHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func topKFrequent(nums []int, k int) []int {
    counts := map[int]int{}
    for _, v := range nums {
        counts[v]++
    }

    h := &FreqHeap{}
    heap.Init(h)
    for value, freq := range counts {
        heap.Push(h, FreqEntry{value: value, freq: freq})
        if h.Len() > k {
            heap.Pop(h)
        }
    }

    ans := make([]int, h.Len())
    for i := len(ans) - 1; i >= 0; i-- {
        ans[i] = heap.Pop(h).(FreqEntry).value
    }
    return ans
}
```

Complexity: O(n log k) time, O(n + k) space. Bucket sort can reach O(n) time when you want to trade more direct frequency indexing for simpler asymptotics.

### LC 347 Follow-Up: Top K Frequent Over A Stream

The array solution counts everything first, then builds one heap. The common interview follow-up takes that away: elements arrive one at a time and never stop, and after each `Add(x)` you may be asked for the current k most frequent. A stream has no "count everything first" step, because frequencies keep moving.

Reusing the size-k heap from the array version directly breaks in three ways:

- **Duplicates.** Pushing `(x, freq)` on every occurrence leaves several stale entries for the same `x`, so the heap stops representing distinct elements.
- **Stale priority.** Even one entry per element goes wrong: an `x` sitting in the heap at frequency 2 that later climbs to 9 stays ordered as 2 until you re-sift it, and re-sifting needs `x`'s current index.
- **Evicted then hot.** An `x` you dropped while it was rare can later become the most frequent thing in the stream. A bare size-k heap threw it away and has no way to bring it back.

The last failure decides the design: you must keep a count for **every** distinct element, not just the k in the heap. The heap becomes a *view* onto those counts, not the source of truth.

![Counts a=5, b=4, c=2, d=1 with k = 2: three more adds of c raise it to 5, which beats the root b, so b leaves the heap but stays counted](assets/priority-queue/frequency-stream-view.svg)

**Exact, insert-only stream.** Keep `count[x]` for all elements and a size-`k` min-heap of just the current top-k values, ordered by their live count. The root is the weakest kept element. The heap stores only values and reads each value's frequency from the shared `count` map, so a bump is visible to `Less` immediately and `heap.Fix` can re-sift in place.

```go
// imports: container/heap, sort
type kHeap struct {
    vals  []int
    count map[int]int // value -> live frequency (shared with FreqStream)
    pos   map[int]int // value -> index in vals, for heap.Fix
}

func (h *kHeap) Len() int { return len(h.vals) }
func (h *kHeap) Less(i, j int) bool {
    return h.count[h.vals[i]] < h.count[h.vals[j]] // min-heap: weakest at root
}
func (h *kHeap) Swap(i, j int) {
    h.vals[i], h.vals[j] = h.vals[j], h.vals[i]
    h.pos[h.vals[i]] = i
    h.pos[h.vals[j]] = j
}
func (h *kHeap) Push(x any) {
    v := x.(int)
    h.pos[v] = len(h.vals)
    h.vals = append(h.vals, v)
}
func (h *kHeap) Pop() any {
    old := h.vals
    n := len(old)
    v := old[n-1]
    h.vals = old[:n-1]
    delete(h.pos, v)
    return v
}

type FreqStream struct {
    k     int
    count map[int]int
    h     *kHeap
}

func NewFreqStream(k int) *FreqStream {
    count := map[int]int{}
    h := &kHeap{count: count, pos: map[int]int{}}
    heap.Init(h)
    return &FreqStream{k: k, count: count, h: h}
}

func (fs *FreqStream) Add(x int) {
    fs.count[x]++

    if idx, ok := fs.h.pos[x]; ok {
        heap.Fix(fs.h, idx) // x already kept; its frequency just rose
        return
    }
    if fs.h.Len() < fs.k {
        heap.Push(fs.h, x) // still filling the first k
        return
    }
    weakest := fs.h.vals[0]
    if fs.count[x] > fs.count[weakest] {
        heap.Pop(fs.h)     // evict the weakest kept
        heap.Push(fs.h, x) // promote x into the top-k
    }
}

// TopK returns the current k most frequent values, most frequent first,
// without disturbing the heap.
func (fs *FreqStream) TopK() []int {
    out := make([]int, len(fs.h.vals))
    copy(out, fs.h.vals)
    sort.Slice(out, func(i, j int) bool {
        return fs.count[out[i]] > fs.count[out[j]]
    })
    return out
}
```

This stays exact because a counting stream only ever increments. An outside element can cross into the top-k only through its own `Add`, and that add compares it against the current weakest, so it enters exactly when it first passes the boundary. `heap.Fix` keeps an already-tracked element ordered when its count rises. `Add` is O(log k); the count map is O(D) for D distinct elements, which you can't avoid if the answer must be exact. This is the indexed heap from the Lazy Deletion section applied to a live frequency: `heap.Fix` at a tracked index replaces the array version's "push once, never update."

**O(1) increment.** If adds dominate and you want no `log k` per element, drop the heap for frequency buckets: `count[x]` plus a doubly linked list of frequency nodes, each holding the set of elements at that frequency. `Add(x)` unlinks `x` from bucket `f` and moves it to bucket `f+1`, creating that bucket next to `f` if it's missing. That is amortized O(1), because you only ever move to the adjacent bucket. Reading the top k walks from the highest-frequency bucket downward, O(k). This is the same mechanism as the LFU cache ([LC 460](https://leetcode.com/problems/lfu-cache/)); a trending-topics feed reads the top bucket instead of evicting the bottom one.

**Unbounded stream, bounded memory.** Exact top-k needs O(D) space. When D is very large (every URL, every search query), you can't afford a counter per distinct element, so you trade exactness for a fixed number of counters. **Space-Saving** keeps `m` counters (`m` a small multiple of `k`) plus an overestimate per counter:

```text
on x:
  if x is monitored:         count[x]++
  else if fewer than m used: monitor x with count 1
  else:
     v := element with the minimum count      // min-heap or Stream-Summary
     count[x] = count[v] + 1                   // x takes v's slot,
     error[x] = count[v]                       // inheriting its count as overestimate
     drop v
answer: the k highest counters
```

Any element whose true frequency exceeds `total/m` is guaranteed to still be monitored, and each stored count is an overestimate no larger than the current minimum counter. The min-count lookup is a min-heap (O(log m)) or the Stream-Summary bucket list (O(1)), the same "root is the item to evict" idea as the fixed-size top-k pattern. Count-Min Sketch plus a size-k heap is the other standard sketch: hash-based approximate counts in sublinear space, with a size-k min-heap tracking the heavy hitters.

**Sliding window ("top k in the last W").** Now counts also *decrease* as items leave the window, so the insert-only argument fails and the size-k min-heap is no longer exact: an evicted element's true count can drop below a stale heap entry. Keep per-window counts and fall back to lazy deletion, or rebuild a fresh structure per window.

### [LC 295](https://leetcode.com/problems/find-median-from-data-stream/): Find Median From Data Stream

**Problem statement:** Design a data structure that supports adding integers from a stream and returning the median at any time.

```text
Input:  addNum(1), addNum(2), findMedian(), addNum(3), findMedian()
Output: 1.5, 2.0
```

**Pattern fit:** two heaps as a balanced partition.

![Adding 1, 2, 3: each add pushes into lo, then moves roots between the heaps until the sizes and order hold](assets/priority-queue/median-stream-trace.svg)

```go
// imports: container/heap
type MedianMinHeap []int

func (h MedianMinHeap) Len() int           { return len(h) }
func (h MedianMinHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h MedianMinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MedianMinHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *MedianMinHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

type MedianMaxHeap []int

func (h MedianMaxHeap) Len() int           { return len(h) }
func (h MedianMaxHeap) Less(i, j int) bool { return h[i] > h[j] }
func (h MedianMaxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MedianMaxHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *MedianMaxHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

type MedianFinder struct {
    lo MedianMaxHeap // lower half
    hi MedianMinHeap // upper half
}

func Constructor() MedianFinder {
    return MedianFinder{}
}

func (mf *MedianFinder) AddNum(num int) {
    heap.Push(&mf.lo, num)

    if mf.hi.Len() > 0 && mf.lo[0] > mf.hi[0] {
        heap.Push(&mf.hi, heap.Pop(&mf.lo))
    }
    if mf.lo.Len() > mf.hi.Len()+1 {
        heap.Push(&mf.hi, heap.Pop(&mf.lo))
    }
    if mf.hi.Len() > mf.lo.Len() {
        heap.Push(&mf.lo, heap.Pop(&mf.hi))
    }
}

func (mf *MedianFinder) FindMedian() float64 {
    if mf.lo.Len() > mf.hi.Len() {
        return float64(mf.lo[0])
    }
    return float64(mf.lo[0]+mf.hi[0]) / 2.0
}
```

Follow-up: sliding window median adds expiry. Use two heaps plus lazy deletion and logical sizes, or use an indexed heap / balanced tree if deletes dominate.

### [LC 480](https://leetcode.com/problems/sliding-window-median/): Sliding Window Median

**Problem statement:** Given an array `nums` and window size `k`, return the median for every contiguous window of size `k`.

```text
Input:  nums = [1,3,-1,-3,5,3,6,7], k = 3
Output: [1,-1,-1,3,5,6]
```

**Pattern fit:** two heaps plus lazy deletion. The two heaps maintain the median boundary, while `delayed` records outgoing values that should be ignored once they reach a heap root.

![Sliding from window -3, 5, 3 to 5, 3, 6: -3 is buried in lo, so it is marked and stays until it reaches the root](assets/priority-queue/sliding-window-median-trace.svg)

```go
// imports: container/heap
type SWMinHeap []int

func (h SWMinHeap) Len() int           { return len(h) }
func (h SWMinHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h SWMinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *SWMinHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *SWMinHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

type SWMaxHeap []int

func (h SWMaxHeap) Len() int           { return len(h) }
func (h SWMaxHeap) Less(i, j int) bool { return h[i] > h[j] }
func (h SWMaxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *SWMaxHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *SWMaxHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

type DualHeap struct {
    lo      SWMaxHeap
    hi      SWMinHeap
    delayed map[int]int
    loSize  int
    hiSize  int
    k       int
}

func NewDualHeap(k int) *DualHeap {
    dh := &DualHeap{
        delayed: map[int]int{},
        k:       k,
    }
    heap.Init(&dh.lo)
    heap.Init(&dh.hi)
    return dh
}

func (dh *DualHeap) pruneLo() {
    for dh.lo.Len() > 0 {
        x := dh.lo[0]
        if dh.delayed[x] == 0 {
            return
        }
        dh.delayed[x]--
        heap.Pop(&dh.lo)
    }
}

func (dh *DualHeap) pruneHi() {
    for dh.hi.Len() > 0 {
        x := dh.hi[0]
        if dh.delayed[x] == 0 {
            return
        }
        dh.delayed[x]--
        heap.Pop(&dh.hi)
    }
}

func (dh *DualHeap) rebalance() {
    if dh.loSize > dh.hiSize+1 {
        heap.Push(&dh.hi, heap.Pop(&dh.lo))
        dh.loSize--
        dh.hiSize++
        dh.pruneLo()
    } else if dh.loSize < dh.hiSize {
        heap.Push(&dh.lo, heap.Pop(&dh.hi))
        dh.loSize++
        dh.hiSize--
        dh.pruneHi()
    }
}

func (dh *DualHeap) Add(x int) {
    if dh.lo.Len() == 0 || x <= dh.lo[0] {
        heap.Push(&dh.lo, x)
        dh.loSize++
    } else {
        heap.Push(&dh.hi, x)
        dh.hiSize++
    }
    dh.rebalance()
}

func (dh *DualHeap) Remove(x int) {
    dh.delayed[x]++
    if x <= dh.lo[0] {
        dh.loSize--
        if x == dh.lo[0] {
            dh.pruneLo()
        }
    } else {
        dh.hiSize--
        if dh.hi.Len() > 0 && x == dh.hi[0] {
            dh.pruneHi()
        }
    }
    dh.rebalance()
}

func (dh *DualHeap) Median() float64 {
    dh.pruneLo()
    dh.pruneHi()
    if dh.k%2 == 1 {
        return float64(dh.lo[0])
    }
    return (float64(dh.lo[0]) + float64(dh.hi[0])) / 2.0
}

func medianSlidingWindow(nums []int, k int) []float64 {
    dh := NewDualHeap(k)
    ans := make([]float64, 0, len(nums)-k+1)

    for i, x := range nums {
        dh.Add(x)
        if i >= k {
            dh.Remove(nums[i-k])
        }
        if i >= k-1 {
            ans = append(ans, dh.Median())
        }
    }
    return ans
}
```

Note `loSize` and `hiSize`: they count logically valid elements. The physical heap lengths may be larger because stale values remain until they reach the root.

### [LC 23](https://leetcode.com/problems/merge-k-sorted-lists/): Merge K Sorted Lists

**Problem statement:** Given `k` sorted linked lists, merge them into one sorted linked list.

```text
Input:  lists = [[1,4,5],[1,3,4],[2,6]]
Output: [1,1,2,3,4,4,5,6]
```

**Pattern fit:** k-way merge. The heap stores one cursor per non-empty list.

![Three sorted lists, one cursor each: the heap root is the next value to output, and popping it pushes the next value from the same list](assets/priority-queue/k-way-merge-cursors.svg)

```go
// imports: container/heap
// LeetCode provides:
// type ListNode struct {
//     Val  int
//     Next *ListNode
// }
type ListCursor struct {
    value int
    list  int
    node  *ListNode
}

type ListCursorHeap []ListCursor

func (h ListCursorHeap) Len() int { return len(h) }
func (h ListCursorHeap) Less(i, j int) bool {
    if h[i].value == h[j].value {
        return h[i].list < h[j].list
    }
    return h[i].value < h[j].value
}
func (h ListCursorHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *ListCursorHeap) Push(x any)   { *h = append(*h, x.(ListCursor)) }
func (h *ListCursorHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func mergeKLists(lists []*ListNode) *ListNode {
    h := &ListCursorHeap{}
    heap.Init(h)

    for i, node := range lists {
        if node != nil {
            heap.Push(h, ListCursor{value: node.Val, list: i, node: node})
        }
    }

    dummy := &ListNode{}
    tail := dummy
    for h.Len() > 0 {
        cur := heap.Pop(h).(ListCursor)
        tail.Next = cur.node
        tail = tail.Next

        if cur.node.Next != nil {
            next := cur.node.Next
            heap.Push(h, ListCursor{value: next.Val, list: cur.list, node: next})
        }
    }
    return dummy.Next
}
```

Complexity: O(N log k) time, O(k) heap space, where `N` is the total number of nodes.

### [LC 373](https://leetcode.com/problems/find-k-pairs-with-smallest-sums/): Find K Pairs With Smallest Sums

**Problem statement:** Given two sorted arrays `nums1` and `nums2`, return the `k` pairs `(nums1[i], nums2[j])` with the smallest sums.

```text
Input:  nums1 = [1,7,11], nums2 = [2,4,6], k = 3
Output: [[1,2],[1,4],[1,6]]
```

**Pattern fit:** k-way merge. For each fixed `nums1[i]`, the stream is `nums1[i]+nums2[0]`, `nums1[i]+nums2[1]`, ...

![Each row of the sum grid is a sorted stream; three pops from row 0 give the pairs [1,2], [1,4], [1,6]](assets/priority-queue/k-smallest-pairs-grid.svg)

```go
// imports: container/heap
type PairEntry struct {
    i   int
    j   int
    sum int
}

type PairHeap []PairEntry

func (h PairHeap) Len() int { return len(h) }
func (h PairHeap) Less(i, j int) bool {
    if h[i].sum == h[j].sum {
        if h[i].i == h[j].i {
            return h[i].j < h[j].j
        }
        return h[i].i < h[j].i
    }
    return h[i].sum < h[j].sum
}
func (h PairHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *PairHeap) Push(x any)   { *h = append(*h, x.(PairEntry)) }
func (h *PairHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func kSmallestPairs(nums1 []int, nums2 []int, k int) [][]int {
    if k == 0 || len(nums1) == 0 || len(nums2) == 0 {
        return nil
    }

    h := &PairHeap{}
    heap.Init(h)

    limit := len(nums1)
    if k < limit {
        limit = k
    }
    for i := 0; i < limit; i++ {
        heap.Push(h, PairEntry{i: i, j: 0, sum: nums1[i] + nums2[0]})
    }

    ans := make([][]int, 0, k)
    for len(ans) < k && h.Len() > 0 {
        cur := heap.Pop(h).(PairEntry)
        ans = append(ans, []int{nums1[cur.i], nums2[cur.j]})

        if cur.j+1 < len(nums2) {
            nextJ := cur.j + 1
            heap.Push(h, PairEntry{
                i:   cur.i,
                j:   nextJ,
                sum: nums1[cur.i] + nums2[nextJ],
            })
        }
    }
    return ans
}
```

### [LC 621](https://leetcode.com/problems/task-scheduler/): Task Scheduler

**Problem statement:** Given tasks represented by capital letters and a cooldown `n`, return the minimum units of time needed to finish all tasks.

```text
Input:  tasks = ["A","A","A","B","B","B"], n = 2
Output: 8        (A B idle A B idle A B)
```

**Pattern fit:** greedy eligible set. Use a max-heap for available task counts and a FIFO cooldown queue for unavailable tasks.

![Eight slots: each used task waits in a cooldown queue for n slots before its count re-enters the heap](assets/priority-queue/task-scheduler-timeline.svg)

```go
// imports: container/heap
type CountMaxHeap []int

func (h CountMaxHeap) Len() int           { return len(h) }
func (h CountMaxHeap) Less(i, j int) bool { return h[i] > h[j] }
func (h CountMaxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *CountMaxHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *CountMaxHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func leastInterval(tasks []byte, n int) int {
    freq := [26]int{}
    for _, task := range tasks {
        freq[task-'A']++
    }

    h := &CountMaxHeap{}
    heap.Init(h)
    for _, count := range freq {
        if count > 0 {
            heap.Push(h, count)
        }
    }

    time := 0
    cooldown := [][2]int{} // {remainingCount, availableAt}
    for h.Len() > 0 || len(cooldown) > 0 {
        time++

        if len(cooldown) > 0 && cooldown[0][1] == time {
            heap.Push(h, cooldown[0][0])
            cooldown = cooldown[1:]
        }

        if h.Len() > 0 {
            remaining := heap.Pop(h).(int) - 1
            if remaining > 0 {
                cooldown = append(cooldown, [2]int{remaining, time + n + 1})
            }
        }
    }
    return time
}
```

Interview shortcut: the formula `max(len(tasks), (maxFreq-1)*(n+1)+numMaxFreq)` is faster for the base problem. The heap solution is more flexible for variants.

### [LC 1834](https://leetcode.com/problems/single-threaded-cpu/): Single-Threaded CPU

**Problem statement:** Given tasks with enqueue time and processing time, return the order in which a single-threaded CPU processes them. The CPU chooses the shortest processing time among available tasks, breaking ties by original index.

```text
Input:  tasks = [[1,2],[2,4],[3,2],[4,1]]
Output: [0,2,3,1]
```

**Pattern fit:** greedy eligible set. Sort by enqueue time; heap available tasks by processing time and index.

![The CPU runs t0, then t2 and t3 because they are shorter than the earlier-arriving t1, then t1](assets/priority-queue/single-threaded-cpu-timeline.svg)

```go
// imports: container/heap, sort
type CPUJob struct {
    duration int
    index    int
}

type CPUHeap []CPUJob

func (h CPUHeap) Len() int { return len(h) }
func (h CPUHeap) Less(i, j int) bool {
    if h[i].duration == h[j].duration {
        return h[i].index < h[j].index
    }
    return h[i].duration < h[j].duration
}
func (h CPUHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *CPUHeap) Push(x any)   { *h = append(*h, x.(CPUJob)) }
func (h *CPUHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func getOrder(tasks [][]int) []int {
    type Task struct {
        enqueue  int
        duration int
        index    int
    }

    ordered := make([]Task, len(tasks))
    for i, task := range tasks {
        ordered[i] = Task{enqueue: task[0], duration: task[1], index: i}
    }
    sort.Slice(ordered, func(i, j int) bool {
        return ordered[i].enqueue < ordered[j].enqueue
    })

    ans := make([]int, 0, len(tasks))
    h := &CPUHeap{}
    heap.Init(h)

    var time int64
    next := 0
    for len(ans) < len(tasks) {
        if h.Len() == 0 && next < len(ordered) && time < int64(ordered[next].enqueue) {
            time = int64(ordered[next].enqueue)
        }

        for next < len(ordered) && int64(ordered[next].enqueue) <= time {
            heap.Push(h, CPUJob{
                duration: ordered[next].duration,
                index:    ordered[next].index,
            })
            next++
        }

        job := heap.Pop(h).(CPUJob)
        ans = append(ans, job.index)
        time += int64(job.duration)
    }
    return ans
}
```

### [LC 743](https://leetcode.com/problems/network-delay-time/): Network Delay Time

**Problem statement:** Given directed weighted edges and a starting node `k`, return the time for a signal to reach all nodes, or `-1` if some node is unreachable.

```text
Input:  times = [[2,1,1],[2,3,1],[3,4,1]], n = 4, k = 2
Output: 2
```

**Pattern fit:** best-first search / Dijkstra. The heap root is the unsettled node with the smallest known distance.

![The signal reaches nodes 1 and 3 at time 1 and node 4 at time 2; the largest arrival time is the answer](assets/priority-queue/network-delay-time.svg)

```go
// imports: container/heap
type Edge struct {
    to     int
    weight int
}

type State struct {
    node int
    dist int
}

type StateHeap []State

func (h StateHeap) Len() int { return len(h) }
func (h StateHeap) Less(i, j int) bool {
    if h[i].dist == h[j].dist {
        return h[i].node < h[j].node
    }
    return h[i].dist < h[j].dist
}
func (h StateHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *StateHeap) Push(x any)   { *h = append(*h, x.(State)) }
func (h *StateHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func networkDelayTime(times [][]int, n int, k int) int {
    graph := make([][]Edge, n+1)
    for _, edge := range times {
        from, to, weight := edge[0], edge[1], edge[2]
        graph[from] = append(graph[from], Edge{to: to, weight: weight})
    }

    inf := int(^uint(0)>>1) / 4
    dist := make([]int, n+1)
    for i := 1; i <= n; i++ {
        dist[i] = inf
    }
    dist[k] = 0

    h := &StateHeap{{node: k, dist: 0}}
    heap.Init(h)

    for h.Len() > 0 {
        cur := heap.Pop(h).(State)
        if cur.dist != dist[cur.node] {
            continue
        }

        for _, edge := range graph[cur.node] {
            nextDist := cur.dist + edge.weight
            if nextDist < dist[edge.to] {
                dist[edge.to] = nextDist
                heap.Push(h, State{node: edge.to, dist: nextDist})
            }
        }
    }

    ans := 0
    for node := 1; node <= n; node++ {
        if dist[node] == inf {
            return -1
        }
        if dist[node] > ans {
            ans = dist[node]
        }
    }
    return ans
}
```

Lazy stale-state skipping replaces decrease-key. Complexity is commonly written as O(E log E), acceptable for this Go interview implementation.

### [LC 218](https://leetcode.com/problems/the-skyline-problem/): The Skyline Problem

**Problem statement:** Given buildings as `[left, right, height]`, return key points describing the outer skyline.

```text
Input:  buildings = [[2,9,10],[3,7,15],[5,12,12],[15,20,10],[19,24,8]]
Output: [[2,10],[3,15],[7,12],[12,0],[15,10],[20,8],[24,0]]
```

**Pattern fit:** line sweep + active max-heap. Sweep all x-coordinates; the heap root is the tallest active building.

![Sweeping x left to right, a key point is recorded wherever the tallest active building changes](assets/priority-queue/skyline-sweep.svg)

```go
// imports: container/heap, sort
type ActiveBuilding struct {
    height int
    right  int
}

type BuildingHeap []ActiveBuilding

func (h BuildingHeap) Len() int { return len(h) }
func (h BuildingHeap) Less(i, j int) bool {
    if h[i].height == h[j].height {
        return h[i].right > h[j].right
    }
    return h[i].height > h[j].height
}
func (h BuildingHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *BuildingHeap) Push(x any)   { *h = append(*h, x.(ActiveBuilding)) }
func (h *BuildingHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func getSkyline(buildings [][]int) [][]int {
    sort.Slice(buildings, func(i, j int) bool {
        return buildings[i][0] < buildings[j][0]
    })

    xs := make([]int, 0, 2*len(buildings))
    for _, b := range buildings {
        xs = append(xs, b[0], b[1])
    }
    sort.Ints(xs)

    h := &BuildingHeap{}
    heap.Init(h)
    ans := [][]int{}
    bi := 0

    for i := 0; i < len(xs); i++ {
        x := xs[i]
        if i > 0 && x == xs[i-1] {
            continue
        }

        for bi < len(buildings) && buildings[bi][0] <= x {
            heap.Push(h, ActiveBuilding{
                height: buildings[bi][2],
                right:  buildings[bi][1],
            })
            bi++
        }
        for h.Len() > 0 && (*h)[0].right <= x {
            heap.Pop(h)
        }

        height := 0
        if h.Len() > 0 {
            height = (*h)[0].height
        }
        if len(ans) == 0 || ans[len(ans)-1][1] != height {
            ans = append(ans, []int{x, height})
        }
    }
    return ans
}
```

This version avoids same-coordinate event ordering bugs by evaluating deduplicated x-coordinates: add starts, remove ended buildings, then read the tallest active building.

---

## Pattern Recognition Index

| Prompt wording | Pattern | Root means |
|----------------|---------|------------|
| kth largest / kth smallest | fixed-size heap | boundary value |
| top k frequent / closest / cheapest | structured top-k | weakest kept candidate |
| top k frequent over a stream | full counts + size-k live-count heap (or Space-Saving) | current weakest kept; counts are the source of truth |
| running median | two heaps | boundary between lower and upper halves |
| sliding window median | two heaps + lazy deletion | valid boundary after pruning |
| merge k sorted lists / arrays | cursor heap | next global item |
| kth smallest in sorted matrix | cursor heap or best-first grid | next global cell |
| smallest range covering k lists | cursor heap + tracked max | current left boundary |
| meeting rooms / machines | greedy active intervals | earliest resource release |
| IPO / prerequisites then choose | unlock scan + max-heap | best eligible gain |
| CPU scheduling | unlock scan + min-heap | shortest eligible task |
| task scheduler / reorganize string | max-heap + cooldown/withhold | highest remaining count |
| shortest path with non-negative weights | Dijkstra | next finalized distance |
| maximum probability path | max-heap Dijkstra | next finalized probability |
| skyline / calendar overlap | line sweep + active heap | best active interval |

## Complexity Reference

| Pattern | Time | Space |
|---------|------|-------|
| Fixed-size top-k | O(n log k) | O(k) |
| Two heaps over stream | O(n log n) total | O(n) |
| K-way merge | O(N log k) | O(k) |
| Greedy after sorting | O(n log n) | O(n) |
| Lazy deletion | operation-dependent | can retain stale O(n) |
| Dijkstra with stale heap entries | O(E log E) | O(E) |
| Dijkstra with indexed heap | O((V + E) log V) | O(V + E) |
| Line sweep + heap | O(n log n) | O(n) |

## Staff-Level Interview Moves

1. Say what the heap entry represents before coding.
2. Say whether the root is the candidate to consume or the candidate to evict.
3. Say the invariant after every mutation.
4. Put tie-breakers in `Less`; Go heap is not stable.
5. For streams, explain why sorting is not enough.
6. For top-k, know quickselect and bucket-sort alternatives.
7. For streaming top-k, keep counts for every element and treat the heap as a view; insert-only lets a size-k min-heap stay exact via `heap.Fix`, but windows or unbounded cardinality force lazy deletion or Space-Saving / Count-Min Sketch.
8. For median, know two heaps vs ordered set tradeoffs.
9. For deletes, contrast lazy deletion with `heap.Remove` / `heap.Fix`.
10. For Dijkstra, state the non-negative / monotonic priority requirement.
11. Watch overflow: total time, path distance, and merge cost may need `int64`.

## Practice Ladder

| Level | Problems | Drill |
|-------|----------|-------|
| Warm-up | [LC 215](https://leetcode.com/problems/kth-largest-element-in-an-array/), [LC 703](https://leetcode.com/problems/kth-largest-element-in-a-stream/) | fixed-size heap boundary |
| Top-k variants | [LC 347](https://leetcode.com/problems/top-k-frequent-elements/), [LC 973](https://leetcode.com/problems/k-closest-points-to-origin/), [LC 460](https://leetcode.com/problems/lfu-cache/) | custom priority, evict root, and O(1) frequency buckets for streams |
| Two heaps | [LC 295](https://leetcode.com/problems/find-median-from-data-stream/), [LC 480](https://leetcode.com/problems/sliding-window-median/) | partition invariant and lazy deletion |
| K-way merge | [LC 23](https://leetcode.com/problems/merge-k-sorted-lists/), [LC 373](https://leetcode.com/problems/find-k-pairs-with-smallest-sums/), [LC 378](https://leetcode.com/problems/kth-smallest-element-in-a-sorted-matrix/), [LC 632](https://leetcode.com/problems/smallest-range-covering-elements-from-k-lists/) | one active cursor per source |
| Greedy heap | [LC 621](https://leetcode.com/problems/task-scheduler/), [LC 502](https://leetcode.com/problems/ipo/), [LC 1167](https://leetcode.com/problems/minimum-cost-to-connect-sticks/), [LC 1834](https://leetcode.com/problems/single-threaded-cpu/) | eligible set and exchange argument |
| Graph heap | [LC 743](https://leetcode.com/problems/network-delay-time/), [LC 1514](https://leetcode.com/problems/path-with-maximum-probability/), [LC 1631](https://leetcode.com/problems/path-with-minimum-effort/), [LC 778](https://leetcode.com/problems/swim-in-rising-water/), [LC 407](https://leetcode.com/problems/trapping-rain-water-ii/) | monotonic pop proof |
| Line sweep | [LC 218](https://leetcode.com/problems/the-skyline-problem/), [LC 253](https://leetcode.com/problems/meeting-rooms-ii/), [LC 2402](https://leetcode.com/problems/meeting-rooms-iii/) | active interval heap and event ordering |
