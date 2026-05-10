# Priority Queue And Heap

Audience: Senior and staff interviews  
Language: Go 1.22  
Goal: learn the heap invariant first, then see named problems as variations of the same mechanism.

This note is not a list of problems. The flow is:

```text
invariant → variation → why this variation creates the problem → implementation
```

---

## The Heap Invariant

A binary heap is a **complete binary tree** where every parent is ordered before its children.

The invariant has two parts:

- **Structural**: the tree is always complete — all levels are full except the last, which fills left-to-right. This makes it fit perfectly into a flat array with no wasted space.
- **Ordered**: for a min-heap, every parent is ≤ its children. The minimum element lives at the root.

```text
Array:  [1,  3,  5,  7,  9,  8,  6]
Index:   0   1   2   3   4   5   6

parent(i) = (i-1)/2
left(i)   = 2i+1
right(i)  = 2i+2
```

![Heap structure: array to tree mapping](assets/priority-queue/heap-structure.svg)

What this structure buys you:

| Operation | Time |
|-----------|------|
| Peek min/max | O(1) |
| Push | O(log n) |
| Pop min/max | O(log n) |
| Remove arbitrary element | O(log n) with index tracking |
| Build heap from n elements | O(n) |

The O(n) build is non-obvious: heapifying from the last internal node upward does less total work than n individual pushes.

### Sift-Up and Sift-Down

Two local repair operations maintain the invariant after any mutation:

**Sift-Up** (after push): the new element is appended to the end of the array. It may be smaller than its parent, violating the invariant. Repeatedly swap it with its parent while it is smaller.

**Sift-Down** (after pop): the root is removed and replaced with the last element. That element may be larger than its children. Repeatedly swap it with the smaller child while it is larger than either child.

Both operations touch at most ⌊log₂ n⌋ nodes because the tree height is bounded by the array length.

![Sift-up and sift-down operations](assets/priority-queue/sift-operations.svg)

---

## Go's `container/heap` Interface

Go's standard library provides heap operations via `container/heap`. You supply the storage and comparison; the library supplies sift-up and sift-down.

The interface you must implement:

```go
type Interface interface {
    sort.Interface          // Len, Less, Swap
    Push(x any)             // append element; grows the slice
    Pop() any               // remove and return the last element
}
```

**Critical gotchas:**

- Always call `heap.Push(h, x)` and `heap.Pop(h)`, not `h.Push(x)` directly. The package-level functions call your methods and then run the sift repair. Calling the method directly bypasses the repair.
- `Pop` removes the *minimum* (the root), not the last element. Internally, it swaps root with the last element, shrinks the slice, and sifts down.
- `h.Pop()` on your type removes the last array element — that is the helper the library calls after it has moved the minimum to the tail.

### Min-Heap Template

```go
type MinHeap []int

func (h MinHeap)  Len() int           { return len(h) }
func (h MinHeap)  Less(i, j int) bool { return h[i] < h[j] }
func (h MinHeap)  Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)         { *h = append(*h, x.(int)) }
func (h *MinHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

// Usage
h := &MinHeap{3, 1, 4}
heap.Init(h)            // O(n): establishes invariant
heap.Push(h, 2)         // O(log n)
min := heap.Pop(h)      // O(log n): returns 1
peek := (*h)[0]         // O(1): current minimum, no removal
```

### Max-Heap: Only `Less` Changes

```go
type MaxHeap []int

func (h MaxHeap)  Len() int           { return len(h) }
func (h MaxHeap)  Less(i, j int) bool { return h[i] > h[j] } // flipped
func (h MaxHeap)  Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MaxHeap) Push(x any)         { *h = append(*h, x.(int)) }
func (h *MaxHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}
```

Flipping `Less` reverses the heap order. The largest value now lives at the root. Everything else — sift-up, sift-down, Push, Pop — is identical.

### Entry Heap (multi-field comparison)

For k-way merge and scheduling problems you need a struct entry:

```go
type Entry struct{ val, listIdx, elemIdx int }
type EntryHeap []Entry

func (h EntryHeap)  Len() int           { return len(h) }
func (h EntryHeap)  Less(i, j int) bool { return h[i].val < h[j].val }
func (h EntryHeap)  Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *EntryHeap) Push(x any)         { *h = append(*h, x.(Entry)) }
func (h *EntryHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}
```

---

## Variation 1 — Which Extreme Belongs at the Root?

**What we tweak:** the `Less` comparison.

The heap invariant is symmetric. Swapping `<` for `>` in `Less` produces a max-heap with identical time complexity. This single flip determines which problem family you enter:

| Heap type | Root holds | Use when |
|-----------|-----------|----------|
| Min-heap | global minimum | you want cheap access to the smallest, or you want to evict the smallest |
| Max-heap | global maximum | you want cheap access to the largest, or you want to evict the largest |

**Problem sets created:**

- Any problem that asks "give me the current best" over a dynamic set → pick the heap whose root defines "best."
- To maintain the **K largest** elements: use a **min-heap** of size K. The root is the Kth largest. A new element that beats the root enters the set; the old root is evicted.
- To maintain the **K smallest** elements: use a **max-heap** of size K. Same logic, opposite direction.

This asymmetry is the single most common interview trap. Using a max-heap to track K largest seems natural but defeats the purpose: you'd pay O(n log n) instead of O(n log k) because you can't efficiently evict the smallest.

---

## Variation 2 — Fixed-Size Heap (Top-K)

**What we tweak:** we cap the heap size at K.

The invariant becomes: *the heap contains exactly the K "best" candidates seen so far*.

```text
for each incoming element x:
    if heap.Len() < K:
        heap.Push(x)
    else if x beats heap.root:   // x > root for K-largest
        heap.Pop()
        heap.Push(x)
    // otherwise: x cannot displace any current candidate, skip
```

The heap root is always the *worst* among the K best candidates — the boundary value. This makes it easy to decide whether a new element belongs.

![Top-K pattern: fixed-size min-heap maintaining K largest](assets/priority-queue/top-k-pattern.svg)

**Why this works:** maintaining K candidates requires O(log K) per insertion, giving O(n log K) overall — far better than sorting all n elements at O(n log n).

### Problem: Kth Largest Element in an Array (LC 215)

Find the Kth largest element in an unsorted array.

Pattern fit: min-heap of size K. Stream all elements through; the root at the end is the answer.

Key trick: the root of a min-heap of size K is the *smallest of the K largest* — exactly the Kth largest.

```go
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

Complexity: O(n log k) time, O(k) space.

Quickselect variant: O(n) average, O(n²) worst. Use heap when k is large or the array is a stream. Interviewers often ask "what if elements arrive one by one?" — that forces the heap approach.

### Problem: Kth Largest Element in a Stream (LC 703)

Maintain the Kth largest element as new elements are added.

Same invariant as above, but the heap persists across calls. After the constructor populates the heap, each `add` call runs the same cap-and-evict logic.

```go
type KthLargest struct {
    h *MinHeap
    k int
}

func Constructor(k int, nums []int) KthLargest {
    h := &MinHeap{}
    heap.Init(h)
    kl := KthLargest{h: h, k: k}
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

### Problem: Top K Frequent Elements (LC 347)

Return the K most frequent elements in an array.

**What changes:** the comparison is on frequency, not raw value. The heap entry must carry both value and frequency.

```go
type FreqEntry struct{ val, freq int }
type FreqHeap []FreqEntry

func (h FreqHeap)  Len() int           { return len(h) }
func (h FreqHeap)  Less(i, j int) bool { return h[i].freq < h[j].freq } // min-heap by freq
func (h FreqHeap)  Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *FreqHeap) Push(x any)         { *h = append(*h, x.(FreqEntry)) }
func (h *FreqHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func topKFrequent(nums []int, k int) []int {
    freq := map[int]int{}
    for _, v := range nums {
        freq[v]++
    }
    h := &FreqHeap{}
    heap.Init(h)
    for val, cnt := range freq {
        heap.Push(h, FreqEntry{val, cnt})
        if h.Len() > k {
            heap.Pop(h)
        }
    }
    res := make([]int, k)
    for i := k - 1; i >= 0; i-- {
        res[i] = heap.Pop(h).(FreqEntry).val
    }
    return res
}
```

Key trick: bucket sort (frequency → index) gives O(n) time if the interviewer pushes for it, but heap gives a clean O(n log k) and is easier to reason about.

### Problem: K Closest Points to Origin (LC 973)

Return the K closest points to `(0,0)`.

**What changes:** comparison is on squared Euclidean distance. Use a max-heap of size K — the root is the *farthest* of the K closest, so any point farther is discarded.

```go
type PointHeap [][2]int // each entry is [dist², idx]

func (h PointHeap)  Len() int           { return len(h) }
func (h PointHeap)  Less(i, j int) bool { return h[i][0] > h[j][0] } // max-heap by distance
func (h PointHeap)  Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *PointHeap) Push(x any)         { *h = append(*h, x.([2]int)) }
func (h *PointHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func kClosest(points [][]int, k int) [][]int {
    h := &PointHeap{}
    heap.Init(h)
    for i, p := range points {
        d := p[0]*p[0] + p[1]*p[1]
        heap.Push(h, [2]int{d, i})
        if h.Len() > k {
            heap.Pop(h) // evict farthest
        }
    }
    res := make([][]int, k)
    for i := range res {
        res[i] = points[heap.Pop(h).([2]int)[1]]
    }
    return res
}
```

Subtle choice: use squared distance to avoid floating-point. Use `> `(max-heap) so the farthest point is the root and gets evicted when a closer point arrives.

---

## Variation 3 — Two Heaps (Balanced Partition)

**What we tweak:** use two heaps with a size-balance invariant between them.

A single heap efficiently tracks one extreme. When you need *both* halves of a distribution simultaneously — for example, to compute a median — you use two heaps that together partition the data.

```text
lo (max-heap): holds the lower half → lo.top is the largest in the lower half
hi (min-heap): holds the upper half → hi.top is the smallest in the upper half

Invariants maintained after every insert:
  1. lo.top ≤ hi.top  (partition is valid)
  2. lo.Len() == hi.Len()  OR  lo.Len() == hi.Len() + 1  (sizes balanced)

Median:
  even total: (lo.top + hi.top) / 2
  odd total:  lo.top
```

![Two heaps: balanced partition for running median](assets/priority-queue/two-heaps-partition.svg)

**Insertion protocol:**

```text
1. Push to lo (max-heap) unconditionally.
2. If lo.top > hi.top (partition violated): move lo.top to hi.
3. Rebalance sizes: if hi.Len() > lo.Len(), move hi.top to lo.
```

Steps 2 and 3 together guarantee both invariants after every insert.

### Problem: Find Median from Data Stream (LC 295)

```go
type MedianFinder struct {
    lo MaxHeap // lower half, max at top
    hi MinHeap // upper half, min at top
}

func Constructor() MedianFinder {
    return MedianFinder{}
}

func (mf *MedianFinder) AddNum(num int) {
    heap.Push(&mf.lo, num)
    // enforce lo.top ≤ hi.top
    if mf.hi.Len() > 0 && mf.lo[0] > mf.hi[0] {
        heap.Push(&mf.hi, heap.Pop(&mf.lo))
    }
    // enforce size balance: lo may have at most one more element
    if mf.lo.Len() > mf.hi.Len()+1 {
        heap.Push(&mf.hi, heap.Pop(&mf.lo))
    } else if mf.hi.Len() > mf.lo.Len() {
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

Interview framing: "why two heaps instead of a sorted structure?" — sorted set (e.g., an order-statistic tree) gives O(log n) insert and O(1) median, but Go has no built-in. Two heaps give O(log n) insert and O(1) median with simpler code. A sorted slice gives O(n) insert. The heap approach is the sweet spot for interviews.

### Problem: Sliding Window Median (LC 480)

Same two-heap invariant as the running median, but elements expire as the window slides. The natural instinct — "find the index of the departing value, then call `heap.Remove`" — leads nowhere: a heap cannot find by value, and maintaining a parallel `value → index` map under sift operations is more code than the rest of the problem combined.

**Lazy deletion: we never remove the element.**

```go
dead[out]++   // the entire deletion
```

The number `out` still physically sits inside lo or hi. The heap looks 100% identical. We've simply written a side note: *if you ever encounter this value at the top, ignore it*. We never search, never restructure, never find the index.

**Why this is safe:** the only thing we ever read from the heap is the top. A dead value sitting at depth 5 has no operational consequence. Trouble only starts if it drifts up to the top — and at that exact moment we throw it away.

```go
trimLo := func() {
    for lo.Len() > 0 && dead[(*lo)[0]] > 0 {
        dead[(*lo)[0]]--   // consume the death certificate
        heap.Pop(lo)        // physically discard the corpse
    }
}
```

Read `trimLo` as a single sentence: *before reading the top of lo, peel off any dead values that drifted up to it*. It is garbage collection on the top, nothing more — it does not maintain any heap invariant or rebalance anything.

**The bookkeeping: `loSz`.** We need to know after each slide how many *live* (in-window) elements lo holds. `loSz` updates the moment we mark a value dead — not when its corpse is later popped by trim. Trim doesn't change live count: the popped element was already dead, so the live count was already decremented at marking time.

**Knowing which heap `out` was in (without finding its index):** the partition invariant `lo.top ≤ hi.top` lets us decide by value alone:

```text
out ≤ lo.top  →  out was in lo  (every value in lo is ≤ lo.top)
out >  lo.top  →  out was in hi  (every value in hi is >  lo.top)
```

A single comparison tells us which side lost a live element, so we can correctly update `loSz`. **The comparison must use the value of `lo.top` from before any trim**, because if `out == lo.top`, trimming would pop `out` from lo and the new top would be smaller than `out`, breaking the comparison.

**Walked example.** `k = 5`, window `[3, 1, 4, 5, 2]` seeded:

```text
lo = [3, 1, 2]   (max-heap, top = 3)
hi = [4, 5]      (min-heap, top = 4)
loSz = 3,  median = lo.top = 3
```

Slide: `out = 3`, `in = 6`.

```text
Step 1 — retire 3:
   dead[3] = 1
   compare:  out=3  ≤  lo.top=3   →  yes, 3 was in lo
   loSz = 2
   (lo physically unchanged: still [3,1,2], but 3 is now dead)

Step 2 — push 6:
   trimLo: lo.top=3 is dead → pop. dead[3]=0. lo=[2,1]. lo.top=2 (live), stop.
   compare:  6  ≤  lo.top=2   →  no, push to hi.
   hi = [4, 5, 6],  loSz = 2

Step 3 — rebalance (want = 3):
   trimHi (nothing dead). Pop hi.top=4, push to lo.
   lo = [4, 2, 1],  hi = [5, 6],  loSz = 3

Step 4 — median:
   trim both (nothing dead). lo.top = 4.   ✓
```

```go
func medianSlidingWindow(nums []int, k int) []float64 {
    lo := &MaxHeap{}
    hi := &MinHeap{}
    heap.Init(lo)
    heap.Init(hi)
    dead := map[int]int{}
    loSz := 0 // live count in lo; hi's live count = k - loSz implicitly

    trimLo := func() {
        for lo.Len() > 0 && dead[(*lo)[0]] > 0 {
            dead[(*lo)[0]]--
            heap.Pop(lo)
        }
    }
    trimHi := func() {
        for hi.Len() > 0 && dead[(*hi)[0]] > 0 {
            dead[(*hi)[0]]--
            heap.Pop(hi)
        }
    }

    // lo should always hold ceil(k/2) live elements
    balance := func() {
        want := (k + 1) / 2
        for loSz > want {
            trimLo()
            heap.Push(hi, heap.Pop(lo))
            loSz--
        }
        for loSz < want {
            trimHi()
            heap.Push(lo, heap.Pop(hi))
            loSz++
        }
    }

    push := func(v int) {
        trimLo()
        if lo.Len() == 0 || v <= (*lo)[0] {
            heap.Push(lo, v)
            loSz++
        } else {
            heap.Push(hi, v)
        }
    }

    median := func() float64 {
        trimLo()
        trimHi()
        if k%2 == 1 {
            return float64((*lo)[0])
        }
        return float64((*lo)[0]+(*hi)[0]) / 2.0
    }

    // seed the first window
    for _, v := range nums[:k] {
        push(v)
    }
    balance()

    res := make([]float64, len(nums)-k+1)
    res[0] = median()

    for i := k; i < len(nums); i++ {
        out, in := nums[i-k], nums[i]

        // retire the outgoing element.
        // Compare BEFORE any trim: if out == lo.top, trimming would pop out
        // and the new top would be smaller, breaking the comparison.
        // lo.top is guaranteed live here because median() trimmed at the
        // end of the previous slide.
        dead[out]++
        if lo.Len() > 0 && out <= (*lo)[0] {
            loSz-- // out was in lo
        }
        // else out was in hi; hi's live count = k - loSz, tracked implicitly.
        // out's physical eviction (if it was lo.top) happens lazily on the
        // next trimLo call inside push() or balance().

        push(in)
        balance()
        res[i-k+1] = median()
    }
    return res
}
```

The single invariant `loSz == (k+1)/2` is what the whole function defends. `balance()` restores it after every slide; everything else is bookkeeping.

### Simpler approach: sorted slice (O(nk), fine for interviews)

Before reaching for lazy deletion, know the baseline. A sorted slice of size k gives the median directly at `window[k/2]`. Each slide removes the outgoing element (binary search → shift) and inserts the incoming one (binary search → shift). Both are O(k), so the total is O(nk). For k ≤ 1000 this is fast enough in practice, and the code is trivial to write under pressure.

```go
func medianSlidingWindow(nums []int, k int) []float64 {
    window := make([]int, k)
    copy(window, nums[:k])
    sort.Ints(window)

    median := func() float64 {
        if k%2 == 1 {
            return float64(window[k/2])
        }
        return float64(window[k/2-1]+window[k/2]) / 2.0
    }

    res := make([]float64, len(nums)-k+1)
    res[0] = median()

    for i := k; i < len(nums); i++ {
        out := nums[i-k]
        pos := sort.SearchInts(window, out)
        window = append(window[:pos], window[pos+1:]...)

        in := nums[i]
        pos = sort.SearchInts(window, in)
        window = append(window, 0)
        copy(window[pos+1:], window[pos:])
        window[pos] = in

        res[i-k+1] = median()
    }
    return res
}
```

State this first in an interview. Offer to optimize to O(n log k) if the interviewer pushes.

### O(n log k) without a dead map: index-tracked heap removal

If lazy deletion feels fragile, here is the direct alternative. Give each element a unique identity (its position in `nums`), track where every element currently sits inside the heap, and call `heap.Remove` directly when the window slides. No dead map. No trimming. No guess about which heap a value is in.

The complexity lives entirely in `Swap`, which must keep the position map in sync:

```go
type Item struct{ val, numsIdx int }

type TrackedHeap struct {
    data []Item
    pos  map[int]int // numsIdx → current slot in data
    less func(a, b Item) bool
}

func (h *TrackedHeap) Len() int            { return len(h.data) }
func (h *TrackedHeap) Less(i, j int) bool  { return h.less(h.data[i], h.data[j]) }
func (h *TrackedHeap) Swap(i, j int) {
    h.data[i], h.data[j] = h.data[j], h.data[i]
    h.pos[h.data[i].numsIdx] = i
    h.pos[h.data[j].numsIdx] = j
}
func (h *TrackedHeap) Push(x any) {
    item := x.(Item)
    h.pos[item.numsIdx] = len(h.data)
    h.data = append(h.data, item)
}
func (h *TrackedHeap) Pop() any {
    old := h.data
    item := old[len(old)-1]
    h.data = old[:len(old)-1]
    delete(h.pos, item.numsIdx)
    return item
}
func (h *TrackedHeap) Remove(numsIdx int) {
    heap.Remove(h, h.pos[numsIdx]) // O(log k)
}
func (h *TrackedHeap) Top() int { return h.data[0].val }
func (h *TrackedHeap) Has(numsIdx int) bool { _, ok := h.pos[numsIdx]; return ok }
```

The slide loop is now direct — no guessing, no trimming:

```go
func medianSlidingWindowTracked(nums []int, k int) []float64 {
    loLess := func(a, b Item) bool { return a.val > b.val } // max-heap
    hiLess := func(a, b Item) bool { return a.val < b.val } // min-heap
    lo := &TrackedHeap{pos: map[int]int{}, less: loLess}
    hi := &TrackedHeap{pos: map[int]int{}, less: hiLess}
    heap.Init(lo)
    heap.Init(hi)

    pushItem := func(numsIdx int) {
        v := Item{nums[numsIdx], numsIdx}
        if lo.Len() == 0 || v.val <= lo.Top() {
            heap.Push(lo, v)
        } else {
            heap.Push(hi, v)
        }
    }
    rebalance := func() {
        want := (k + 1) / 2
        for lo.Len() > want {
            heap.Push(hi, heap.Pop(lo))
        }
        for hi.Len() > lo.Len() {
            heap.Push(lo, heap.Pop(hi))
        }
    }
    median := func() float64 {
        if k%2 == 1 {
            return float64(lo.Top())
        }
        return float64(lo.Top()+hi.Top()) / 2.0
    }

    for i := 0; i < k; i++ {
        pushItem(i)
    }
    rebalance()

    res := make([]float64, len(nums)-k+1)
    res[0] = median()

    for i := k; i < len(nums); i++ {
        outIdx := i - k
        if lo.Has(outIdx) {
            lo.Remove(outIdx)
        } else {
            hi.Remove(outIdx)
        }
        pushItem(i)
        rebalance()
        res[i-k+1] = median()
    }
    return res
}
```

No dead values, no trimming, no compare-before-or-after ordering issue. The tradeoff: `Swap` must maintain the position map, and you need a `Has` check to know which heap holds the outgoing element.

**Which to use in an interview:**

| Approach | Time | Code complexity | Key idea |
|---|---|---|---|
| Sorted slice | O(nk) | trivial | sorted array is the median directly |
| Lazy deletion | O(n log k) | subtle ordering rules | mark dead, never remove |
| Index-tracked removal | O(n log k) | more boilerplate, less subtle | `Swap` keeps location map current |

---

## Variation 4 — K-Way Merge (Cursor per Stream)

**What we tweak:** each heap entry is a cursor that points into a sorted stream.

When k sorted sequences need to be merged into one, a heap coordinates the next-smallest element across all streams. The invariant is: *the heap holds exactly one active cursor per stream, always pointing to that stream's current unprocessed element*.

```text
Algorithm:
  1. Push the first element from each list (with list index and element index).
  2. Pop the minimum cursor → it is the next element in the merged output.
  3. If that list has a next element, push a new cursor for it.
  4. Repeat until the heap is empty.
```

![K-Way Merge: cursor per stream in a min-heap](assets/priority-queue/k-way-merge-cursors.svg)

Why not merge pairs sequentially? Pairwise merging of k lists of length n is O(kn log k) total swaps. The heap approach is O(N log k) where N = kn total elements — the same asymptotic complexity but with less redundant work.

### Problem: Merge K Sorted Lists (LC 23)

```go
type ListCursor struct {
    val, listIdx int
    node         *ListNode
}
type CursorHeap []ListCursor

func (h CursorHeap)  Len() int           { return len(h) }
func (h CursorHeap)  Less(i, j int) bool { return h[i].val < h[j].val }
func (h CursorHeap)  Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *CursorHeap) Push(x any)         { *h = append(*h, x.(ListCursor)) }
func (h *CursorHeap) Pop() any {
    old := *h
    x := old[len(old)-1]
    *h = old[:len(old)-1]
    return x
}

func mergeKLists(lists []*ListNode) *ListNode {
    h := &CursorHeap{}
    heap.Init(h)
    for i, l := range lists {
        if l != nil {
            heap.Push(h, ListCursor{l.Val, i, l})
        }
    }
    dummy := &ListNode{}
    cur := dummy
    for h.Len() > 0 {
        entry := heap.Pop(h).(ListCursor)
        cur.Next = entry.node
        cur = cur.Next
        if entry.node.Next != nil {
            heap.Push(h, ListCursor{entry.node.Next.Val, entry.listIdx, entry.node.Next})
        }
    }
    return dummy.Next
}
```

Complexity: O(N log k) where N is total nodes.

### Problem: Kth Smallest Element in a Sorted Matrix (LC 378)

The matrix has sorted rows and columns. Treat each row as a sorted list — apply k-way merge but stop after k pops.

**Key trick:** you do not need to push all row heads at once. Since columns are also sorted, you can push only the top-left element and expand right/down. A visited set or column-index bookkeeping prevents duplicates.

![Kth smallest in sorted matrix: row cursors via min-heap](assets/priority-queue/kth-smallest-matrix.svg)

The diagram traces `k = 8` on a 3×3 matrix. Three snapshots:

- **Step 0**: heap loaded with the head of each row → `{(1,0,0), (10,1,0), (12,2,0)}`. The min is `1`, so the next element of the merged sequence is `1`.
- **Step 4**: row 0's cursor has walked off the right edge (no more elements to push from that row); rows 1 and 2 each still have one cursor in the heap. The merged output so far is `1, 5, 9, 10`.
- **Step 8**: the 8th pop returns `13` — the answer. The heap still has `(15,2,2)` because row 2's cursor advanced one final time, but we never read it.

The whole algorithm is one rule: **on every pop, push that row's next element if it exists**. The heap size stays bounded by `n` (the number of rows), regardless of `k`. That gives O(k log n) time and O(n) space — independent of the matrix's total `n²` cells.

```go
func kthSmallest(matrix [][]int, k int) int {
    n := len(matrix)
    h := &EntryHeap{}
    heap.Init(h)
    // push first element of each row (up to k rows needed)
    for r := 0; r < min(n, k); r++ {
        heap.Push(h, Entry{matrix[r][0], r, 0})
    }
    val := 0
    for i := 0; i < k; i++ {
        e := heap.Pop(h).(Entry)
        val = e.val
        if e.elemIdx+1 < n {
            heap.Push(h, Entry{matrix[e.listIdx][e.elemIdx+1], e.listIdx, e.elemIdx + 1})
        }
    }
    return val
}
```

### Problem: Find K Pairs with Smallest Sums (LC 373)

Given two sorted arrays `nums1` and `nums2`, find the k pairs `(nums1[i], nums2[j])` with the smallest sums.

**Key trick:** fixing `nums1[i]`, the smallest pair involving it is `(nums1[i], nums2[0])`. When you pop `(nums1[i], nums2[j])`, push `(nums1[i], nums2[j+1])`. This is k-way merge where each "list" is `nums1[i] + nums2[0], nums1[i] + nums2[1], ...`

```go
func kSmallestPairs(nums1, nums2 []int, k int) [][]int {
    type Entry struct{ i, j int }
    type EH []Entry
    h := &EH{}
    // need custom heap — inline for brevity
    less := func(a, b Entry) bool {
        return nums1[a.i]+nums2[a.j] < nums1[b.i]+nums2[b.j]
    }
    _ = less
    // push first element from each nums1 paired with nums2[0]
    for i := 0; i < len(nums1) && i < k; i++ {
        heap.Push(h, Entry{i, 0})
    }
    // ... (same cursor-advance pattern)
    _ = h
    return nil // abbreviated: advance j on pop
}
```

The pattern is always: push seed cursors → pop → advance that cursor → push next → repeat k times.

### Problem: Smallest Range Covering Elements from K Lists (LC 632)

Find the smallest range that includes at least one element from each of k lists.

**What changes:** instead of stopping after k pops, you track the range `[current_min, current_max]` across all k active cursors. The min is always the heap root; the max must be tracked manually as cursors advance.

```text
range = [heap.root.val, current_max]
On each pop: advance that list's cursor, update current_max if new element is larger.
Stop when any list is exhausted (the range cannot be shrunk further from the left).
```

---

## Variation 5 — Greedy + Heap (Scheduling)

**What we tweak:** the heap drives greedy choices.

When a greedy algorithm needs to repeatedly pick the best available option from a changing set, a heap is the right data structure. The invariant is: *the heap holds all currently eligible candidates, and the root is the greedy pick*.

Two sub-patterns:

| Sub-pattern | Heap type | "Best" means |
|-------------|-----------|-------------|
| Earliest-release scheduling | Min-heap by end/deadline | free up resources soonest |
| Maximum-gain selection | Max-heap by profit/frequency | take the most valuable next |

### Problem: Meeting Rooms II (LC 253)

Given meeting intervals, find the minimum number of meeting rooms required.

**Invariant:** the min-heap holds the *end times* of all currently ongoing meetings. Each time a new meeting starts, check if any room is free (heap root ≤ new start). If yes, reuse it (pop and push new end). If no, open a new room (push new end).

```go
func minMeetingRooms(intervals [][]int) int {
    sort.Slice(intervals, func(i, j int) bool {
        return intervals[i][0] < intervals[j][0]
    })
    h := &MinHeap{} // stores end times
    heap.Init(h)
    for _, iv := range intervals {
        if h.Len() > 0 && (*h)[0] <= iv[0] {
            heap.Pop(h) // room freed
        }
        heap.Push(h, iv[1])
    }
    return h.Len()
}
```

Why sort by start time? The greedy only works if we process meetings in order of arrival. The heap tells us which room becomes free soonest.

### Problem: Task Scheduler (LC 621)

Given tasks with a cooldown `n`, find the minimum time to execute all tasks.

**Invariant:** the max-heap holds remaining task counts. At each time unit, pop the most frequent available task. Tasks in cooldown are held in a queue.

```go
func leastInterval(tasks []byte, n int) int {
    freq := [26]int{}
    for _, t := range tasks {
        freq[t-'A']++
    }
    h := &MaxHeap{}
    heap.Init(h)
    for _, f := range freq {
        if f > 0 {
            heap.Push(h, f)
        }
    }
    time := 0
    cooldown := [][2]int{} // {remaining_count, available_at_time}
    for h.Len() > 0 || len(cooldown) > 0 {
        time++
        // release tasks whose cooldown expired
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

Interview insight: there is a math formula (`(maxFreq-1)*(n+1) + countOfMaxFreq`) that gives the answer in O(1) after counting frequencies. Know both. The heap solution generalizes to follow-up variants; the formula answer closes the interview faster.

### Problem: IPO (LC 502)

Pick at most k projects to maximize capital. Each project has a minimum capital requirement and a profit.

**Two heaps:** one min-heap to unlock projects by capital (`minCapHeap` sorted by capital required), one max-heap to pick the most profitable available project (`maxProfitHeap`).

```go
func findMaximizedCapital(k int, w int, profits, capital []int) int {
    type Project struct{ cap, profit int }
    n := len(profits)
    projects := make([]Project, n)
    for i := range projects {
        projects[i] = Project{capital[i], profits[i]}
    }
    sort.Slice(projects, func(i, j int) bool {
        return projects[i].cap < projects[j].cap
    })

    maxProfit := &MaxHeap{}
    heap.Init(maxProfit)
    idx := 0
    for i := 0; i < k; i++ {
        // unlock all projects we can now afford
        for idx < n && projects[idx].cap <= w {
            heap.Push(maxProfit, projects[idx].profit)
            idx++
        }
        if maxProfit.Len() == 0 {
            break
        }
        w += heap.Pop(maxProfit).(int)
    }
    return w
}
```

Key structure: sort by capital so we can unlock projects linearly. Max-heap greedily picks the highest-profit available project at each step. The two-phase structure (unlock then pick) appears in many "prerequisites + optimal choice" problems.

### Problem: Single-Threaded CPU (LC 1834)

Tasks arrive at specific times. Process the shortest task among all currently available.

**Invariant:** min-heap by processing time. When the CPU is idle, advance time to the next task arrival.

```go
func getOrder(tasks [][]int) []int {
    n := len(tasks)
    idx := make([]int, n)
    for i := range idx {
        idx[i] = i
    }
    sort.Slice(idx, func(a, b int) bool {
        return tasks[idx[a]][0] < tasks[idx[b]][0]
    })

    type Task struct{ dur, orig int }
    type TaskHeap []Task
    // ... (heap implementation omitted)

    result := make([]int, 0, n)
    time := 0
    ptr := 0
    // push available tasks, process shortest, advance time on idle
    _ = time; _ = ptr // abbreviated
    return result
}
```

---

## Variation 6 — Lazy Deletion

**What we tweak:** stale entries stay in the heap; validity is checked at pop time.

`heap.Remove(h, i)` requires knowing the element's index in the underlying array. Tracking this is boilerplate-heavy. For problems where expired entries are rare or you cannot track indices, *lazy deletion* is simpler:

```text
maintain a pendingDelete map (or count)
on push: push normally
on pop:  while heap root is in pendingDelete: pop and decrement count
to delete x: pendingDelete[x]++; logicalSize--
```

This pattern appears in sliding window problems and any case where elements expire but are still physically in the heap.

### Problem: Ugly Number II (LC 264)

Find the nth ugly number (whose only prime factors are 2, 3, 5).

**Three generators:** `last*2`, `last*3`, `last*5` for each previously generated ugly number. A min-heap deduplicates and always pops the smallest unprocessed candidate.

```go
func nthUglyNumber(n int) int {
    h := &MinHeap{1}
    heap.Init(h)
    seen := map[int]bool{1: true}
    val := 0
    for i := 0; i < n; i++ {
        val = heap.Pop(h).(int)
        for _, p := range []int{2, 3, 5} {
            next := val * p
            if !seen[next] {
                seen[next] = true
                heap.Push(h, next)
            }
        }
    }
    return val
}
```

The `seen` map is a form of lazy deduplication — the same value could be generated by multiple paths (e.g., 6 = 2×3 = 3×2). Without dedup the heap would hold duplicates and produce wrong results.

---

## Pattern Recognition Summary

```text
"Kth largest / Kth smallest"              → Top-K: min-heap of size K (largest), max-heap of size K (smallest)
"Kth largest in a stream"                 → Same, persistent heap across calls
"Top K frequent / closest / cheapest"     → Top-K with custom comparator
"Running median"                          → Two heaps (balanced partition)
"Sliding window median"                   → Two heaps + lazy deletion
"Merge K sorted lists/arrays"             → K-way merge (cursor per stream)
"Kth smallest in sorted matrix"           → K-way merge (row cursors)
"Minimum rooms / minimum machines"        → Greedy + min-heap of end times
"Most frequent task / cooldown"           → Greedy + max-heap of frequencies
"Unlock-then-pick (capital/prereq)"       → Two heaps: unlock sorted, pick max-profit
"Next generated value (ugly, happy)"      → BFS-style: min-heap + seen set
```

## Complexity Reference

| Pattern | Time | Space |
|---------|------|-------|
| Top-K (stream of n, keep K) | O(n log K) | O(K) |
| Two heaps (n insertions) | O(n log n) | O(n) |
| K-way merge (N total, K lists) | O(N log K) | O(K) |
| Greedy + heap (n intervals) | O(n log n) | O(n) |
| Build heap from n elements | O(n) | O(1) extra |

## Staff-Level Interview Moves

**On any heap problem, the interviewer can ask:**

1. "What if K is close to N?" — Top-K with K ≈ N: use a max-heap and pop K times, O(N + K log N). Or use quickselect for O(N) average.

2. "What if elements can be deleted from the stream?" — Lazy deletion (mark + skip) or `heap.Fix` with index tracking. Describe the tradeoff.

3. "Can you do this without a heap?" — For top-K: bucket sort if value range is bounded. For median: order-statistic tree (not in Go stdlib). For k-way merge: external sort. Know the alternatives.

4. "What's the memory cost of lazy deletion?" — Deleted elements remain until they reach the top. In the worst case, you accumulate O(n) stale entries before pruning. If memory is constrained, use index-tracked removal instead.

5. "Why not use a sort?" — Heaps maintain a partial order incrementally. Sorting requires all elements to be present. Heaps work on streams and give O(log n) per insertion vs O(n log n) batch sort.
