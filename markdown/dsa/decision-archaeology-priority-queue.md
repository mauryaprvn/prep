# Decision Archaeology: Priority Queue And Heap

Companion to `priority-queue.md`. That note builds the heap invariant up one variation at a time — min-heap to max-heap, scalar priority to structured entry, unbounded heap to fixed-size top-k, one heap to two, element heap to cursor heap. This note plays the candidate arriving at each of those variations: the first version that looks like a defensible reading of "use a heap for this," the verified input that breaks it, and what's left once the wrong turns are ruled out. Same method as `decision-archaeology.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, and `decision-archaeology-monotonic-stack-queue.md`; same shared catalog in `pitfall-patterns.md`. Two problems from `priority-queue.md` already have full dissections elsewhere and aren't repeated here: Task Scheduler is dissected in `decision-archaeology.md` (Beat 7), and Network Delay Time in `decision-archaeology-graphs.md` (Beat 2) — both happen to be heap-shaped restatements of problems that were first reached from a different pattern.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which heap variation from `priority-queue.md` it uses.
2. Play the candidate — write the version that looks like the most natural reading of "put a heap on this," and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, and the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the assumption it never states out loud — a boundary on the heap's own size, a tie, a persistence requirement, a shape the input is allowed to take.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`. Not every wrong turn earns a *new* tag — several of the ones below turn out to be heap-shaped instances of patterns the catalog already has from sorting and monotonic structures, which is exactly the point of keeping one shared catalog.

---

## Beat 1 — Bound The Heap To Size k, But Get The Direction Right

### Kth Largest Element In An Array ([LC 215](https://leetcode.com/problems/kth-largest-element-in-an-array/))

Given `nums` and `k`, return the kth largest element in sorted order (not the kth *distinct* value).

**Attempt 1 — pop a min-heap k times, take the last thing popped.** A heap is "the structure that gives me sorted access," so the plan writes itself: build a heap, pop k times, and whatever comes out on the kth pop must be the kth-largest-flavored answer the loop was aiming for.

Counterexample (verified): `nums = [3,2,1,5,6,4]`, `k = 2`. A min-heap of all six values pops in ascending order: `1, 2, 3, 4, 5, 6`. Two pops give `1`, then `2` — last popped is `2`. The true kth-largest (`k=2`) is `5` (sorted descending: `6,5,4,3,2,1`, second entry is `5`). `2 != 5`. **Why it's wrong:** a min-heap's pop order is ascending, so popping it `k` times and stopping hands you the **kth smallest**, not the kth largest — the loop computed a real, well-defined answer, just to the sibling question nobody asked. Popping a **max**-heap `k` times instead (`6`, then `5`) does land on the correct answer — that's a valid baseline, just `O(n + k log n)` since it builds a heap over every element to answer a question about only `k` of them.

**Attempt 2 — chase the efficiency win by bounding the heap to size k, but keep the max-heap.** Reasoning: "I want the *largest* elements, and I just showed a max-heap gets there — so cap it at size `k` so I only ever carry the useful ones, evicting whatever's at the root the instant I have one too many."

```go
// WRONG: bounded max-heap, evicts its own root (the current max) on overflow
h := &MaxHeap{}
for _, v := range nums {
    heap.Push(h, v)
    if h.Len() > k {
        heap.Pop(h) // pops the max — the thing most worth keeping
    }
}
return (*h)[0] // whatever's left, which is not the kth largest
```

Counterexample (verified), same input `nums = [3,2,1,5,6,4]`, `k = 2`: push `3` → `{3}`. Push `2` → `{3,2}`, size `2 = k`, no overflow yet. Push `1` → size `3 > 2`, evict the root (max) `3` → `{2,1}`. Push `5` → `{2,1,5}` size `3`, evict root (max) `5` → `{2,1}`. Push `6` → evict `6` → `{2,1}`. Push `4` → evict `4` → `{2,1}`. Final heap `{2,1}`, root `2`. Reported answer `2`; true answer `5`. **Why it fails:** every element that ever entered the top-2 by value — `5`, `6`, `4` — got evicted the instant it made the heap too big, precisely *because* it was the biggest thing there and therefore sitting at a max-heap's root. A bounded top-k heap's whole job is to hold onto the strongest survivors and throw away the *weakest* newcomer; evicting the root of a max-heap does the opposite of that on every single overflow.

**What survives — bound a *min*-heap to size k, evict the root (the weakest kept element) on overflow:**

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

Trace on the same input: push `3` → `{3}`. Push `2` → `{3,2}` (min-heap root `2`), size `2 = k`. Push `1` → size `3 > 2`, evict root (min) `1` → `{3,2}`. Push `5` → `{3,2,5}`, evict min `2` → `{3,5}`. Push `6` → `{3,5,6}`, evict min `3` → `{5,6}`. Push `4` → `{5,6,4}`, evict min `4` → `{5,6}`. Final root `5` — correct.

**One-line proof:** at every point in the scan, the heap holds exactly the largest values seen so far, up to `k` of them, because the only thing ever evicted is the current weakest of that set — so once every element has been scanned, the root (the weakest of the `k` survivors) is by construction the kth largest overall.

**Remaining implementation details:**

- **`Len() > k`, not `Len() >= k`.** The check must let the heap sit *at* size `k` before evicting on the *next* push — the tutorial's own version of this appears as a separate, sharper trap on the streaming variant below.
- **Ties are safe.** Duplicate values compare equal under `<`; whichever of two equal values the heap evicts first, the surviving multiset of the top `k` is unaffected, since equal values are interchangeable for every later comparison.
- **Domain.** The proof only ever compares relative order (`<`), never sign or magnitude directly, so negative or mixed-sign `nums` are untouched — worth saying explicitly rather than assuming, per the sign-agnostic-proof habit this catalog keeps flagging.

**Patterns surfaced:** P44 (a fixed-size top-k heap must evict its weakest member, and the heap type has to expose weak-at-the-root, not match the objective's name — first sighting; the second is below in Top K Frequent Elements), P6 (sign-agnostic proof).

### Kth Largest Element In A Stream ([LC 703](https://leetcode.com/problems/kth-largest-element-in-a-stream/))

Same invariant as LC 215, but the heap now has to survive across repeated `Add(val)` calls and answer the kth largest *after each one* — LeetCode's own canonical trace: `Constructor(3, [4,5,8,2])`, then `add(3)=4, add(5)=5, add(10)=5, add(9)=8, add(4)=8`.

This problem doesn't need a new wrong *idea* — the min-heap-of-size-`k` invariant carries over directly, since "persist across calls" changes nothing about which element should be evicted. What it does add is a boundary trap that only shows up once the heap has to be built incrementally through many small calls instead of one bulk pass.

**Attempt — copy the size guard as `Len() >= k` instead of `Len() > k`,** reasoning that "cap it at k" and "don't let it exceed k" sound like the same instruction, so `>=` and `>` feel interchangeable.

```go
// WRONG: evicts one call too early on every Add
func (kl *KthLargest) Add(val int) int {
    heap.Push(kl.h, val)
    if kl.h.Len() >= kl.k {
        heap.Pop(kl.h)
    }
    return (*kl.h)[0]
}
```

Counterexample (verified), constructing with `k=3, nums=[4,5,8,2]` by feeding each through this buggy `Add`: `Add(4)`: push → `{4}` size `1`; `1>=3`? no. `Add(5)`: push → `{4,5}` size `2`; `2>=3`? no. `Add(8)`: push → `{4,5,8}` size `3`; `3>=3`? **yes** → evict min `4` → `{5,8}`. `Add(2)`: push → `{2,5,8}` size `3`; `3>=3` yes → evict min `2` → `{5,8}`. After construction the heap holds only `{5,8}` — size `2`, not the `3` it needs to answer a "kth largest of 3" question at all. Continuing with the real query, `Add(3)`: push → `{3,5,8}` size `3`; evict min `3` → `{5,8}`; return root `5`. But the correct answer, verified against the true sorted stream `[8,5,4,3,2]`, is `4`. `5 != 4`.

The correct guard (`Len() > k`) instead keeps all three of `4,5,8` after construction (`{4,5,8}`, never hitting `3>3`), and only evicts once a fourth element (`2`, then later `3`) actually overflows it — reaching `{4,5,8}` after `Add(3)` correctly evicts the freshly-arrived weakest, `3`, leaving root `4`. Matches the official trace.

**Why the off-by-one bites hardest here and not on the array version:** LC 215 only ever reads the heap once, at the very end, after every element has been pushed — so a heap that's one element short *right before the last push* can still recover if the guard is loose in a way that happens to net out by the final read. The stream version reads the heap after *every single call*, which means a heap sitting at size `k-1` instead of `k` is read out loud, immediately, as a wrong answer — there's no final settling step to hide behind.

**Patterns surfaced:** P5 (boundary convention miscopied — `>=` for a heap-size guard is the same shape already catalogued for Minimum Cost to Connect Sticks' `Len() > 1` vs `>= 1`, now confirmed on a *fixed-size top-k* guard instead of a *merge-until-one-remains* guard).

---

## Beat 2 — Rank By The Field The Objective Actually Named

### Top K Frequent Elements ([LC 347](https://leetcode.com/problems/top-k-frequent-elements/))

Given `nums` and `k`, return the `k` most **frequent** elements.

**Attempt 1 — sort the distinct values themselves, descending, take the first k.** "Top" reads as "biggest," and the array is full of numbers, so ranking the numbers by their own size is the most literal way to answer "give me the top ones."

Counterexample (verified): `nums = [1,1,1,2,2,3]`, `k = 2`. Counts: `1→3, 2→2, 3→1`. Unique values sorted descending: `3, 2, 1` — take the first two: `{3, 2}`. The true answer (by frequency) is `{1, 2}`. `{3,2} != {1,2}`: `3` is the *least* frequent value in the whole array (it appears once) and gets included purely because it's numerically the largest; `1` is the *most* frequent value by a wide margin and gets dropped because it's numerically the smallest. **Why it's wrong:** this ranks by the field that's easiest to read off an element — its own face value — instead of the field the problem's word "top" is actually attached to, which is a property of the *count map*, not of any single number.

**Attempt 2 — rank by the right field, frequency, but reach for a max-heap of size k, evicting its root on overflow.** This is the exact same instinct as LC 215's Attempt 2, one level removed: "I want the *most* frequent, so a max-heap ordered by frequency, capped at size `k`."

```go
// WRONG: bounded max-heap by frequency, evicts the root — the current busiest entry
h := &FreqMaxHeap{} // ordered by freq, descending
for value, freq := range counts {
    heap.Push(h, FreqEntry{value, freq})
    if h.Len() > k {
        heap.Pop(h) // pops the highest frequency seen so far
    }
}
```

Counterexample (verified), same counts `1→3, 2→2, 3→1`, processed in the order `(1,3), (2,2), (3,1)`, `k=2`: push `(1:3)` → `{(1:3)}`. Push `(2:2)` → `{(1:3),(2:2)}`, size `2=k`, root (max freq) is `(1:3)`. Push `(3:1)` → size `3>2`, evict the root — still `(1:3)`, the highest-frequency entry seen — leaving `{(2:2),(3:1)}`. Final answer `{2,3}`; true answer `{1,2}`. The single most frequent element in the entire input, `1` (frequency `3`), is the one thing this approach guarantees to throw away, because it is — by construction — always sitting at the max-heap's root the moment anything else needs room.

**What survives — a min-heap of size k, ordered by frequency ascending, evicting the root (the current weakest-by-frequency) on overflow** (the tutorial's own code, reproduced here since this dissection doesn't diverge from it):

```go
type FreqEntry struct{ value, freq int }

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
        heap.Push(h, FreqEntry{value, freq})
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

Trace on the same counts and order: push `(1:3)` → `{(1:3)}`. Push `(2:2)` → `{(1:3),(2:2)}`, min-heap root (min freq) is `(2:2)`. Push `(3:1)` → size `3>2`; the new minimum is `(3:1)` itself (freq `1` is the smallest of the three), so it — not `(1:3)` — is what gets evicted, leaving `{(1:3),(2:2)}`. Final answer `{1,2}`, correct.

**One-line proof:** identical in shape to LC 215's, with "value" replaced by "frequency": the only thing ever evicted is the current weakest-by-frequency element of the kept set, so once every distinct value has been scanned, the heap holds exactly the `k` most frequent.

**Remaining implementation details:**

- **The value tie-break is for determinism, not correctness.** `Less` breaks equal-frequency ties by value ascending, but nothing in the algorithm's correctness argument needs it — two elements tied on frequency are fully interchangeable for the *set* the algorithm returns, the same shape as duplicate end times in Non-overlapping Intervals. The tie-break exists so the same input always produces the same output order despite Go's randomized map iteration, not because an untied version could return a wrong *set*.
- **A tie sitting exactly at the cutoff is outside what LC 347 promises, not a bug to fix.** LeetCode guarantees the top-k set is unique; an input like `nums=[1,2,3,4,5,6], k=2` (every value tied at frequency `1`) violates that guarantee, and "which 2 of the 6 tied values come back" genuinely has no single correct answer under such an input — any consistent tie-break returns *a* valid top-k-by-frequency set, not *the* one, because the problem's own contract never promised there'd be only one.
- **Complexity.** This is `O(n log k)` time, `O(n + k)` space; bucket sort (index buckets by frequency, `1..n`) reaches `O(n)` by trading the heap's comparison-based ordering for direct indexing — worth naming as an alternative, not a correction.

**Patterns surfaced:** P1 (ranking by an item's own face value instead of the field — frequency — the objective actually names; the same intrinsic-property-over-actual-relevance mistake as sorting intervals by start or duration, now applied to picking a key at all rather than sorting by one), P44 (second sighting: a bounded max-heap ordered by frequency still evicts its own root on overflow, which is still the strongest entry — confirming this is the heap type's mechanism, not something specific to raw value), P7 (frequency ties are safe; a tie exactly at the cutoff is outside the problem's own uniqueness guarantee, not a correctness gap).

---

## Beat 3 — Two Heaps Are One Invariant, Not Two Independent Counters

### Find Median From Data Stream ([LC 295](https://leetcode.com/problems/find-median-from-data-stream/))

Support `AddNum(num)` and `FindMedian()` over a growing stream.

**Attempt 1 — split the stream around a fixed threshold instead of a moving count.** The two-heap shape ("keep a low half and a high half") is the natural target once you know it, but the natural first guess at *how* to decide which half a number belongs to is a value comparison: pick the first number as an anchor, and route everything smaller to the low heap, everything at-or-above it to the high heap.

Counterexample (verified): stream `5, 15, 1, 3`, anchor `= 5` (first element, routed to the low heap by convention). `5` → lo. `15 >= 5` → hi. `1 < 5` → lo. `3 < 5` → lo. Final: `lo = {5,1,3}` (size 3), `hi = {15}` (size 1). Reading "lo is bigger, so return its top" gives `5`. The true median of `[5,15,1,3]`, sorted `[1,3,5,15]`, is `(3+5)/2 = 4`. `5 != 4`. **Why it fails:** a fixed value threshold has no way to track the stream's actual midpoint as more numbers arrive — it partitions by "which side of 5" forever, when what the median needs is "which half of however-many-numbers-exist-right-now," a relationship that only a running **count** balance can maintain.

**Attempt 2 — balance by count, but insert straight into whichever heap is smaller, without checking where the value actually belongs.** Progress: the routing rule is now about heap sizes, not a frozen value. The remaining gap is subtle — nothing yet stops a value from landing in the "wrong" heap relative to the other heap's current contents.

```go
// WRONG: balances heap sizes, never checks the cross-heap ordering invariant
if lo.Len() <= hi.Len() {
    heap.Push(&lo, num)
} else {
    heap.Push(&hi, num)
}
```

Counterexample (verified): stream `5, 1, 3`. `Add(5)`: `lo.Len()=0 <= hi.Len()=0` → push to lo. `lo={5}`, `hi={}`. `Add(1)`: `lo.Len()=1 > hi.Len()=0` → push to hi. `lo={5}`, `hi={1}` — already broken: `lo`'s only value (`5`) is *larger* than `hi`'s only value (`1`), so the two heaps no longer represent "everything small" and "everything large." `Add(3)`: `lo.Len()=1 <= hi.Len()=1` → push to lo. `lo={5,3}` (max-heap top `5`), `hi={1}`. Final read (`lo` bigger by one → return `lo`'s top): `5`. True median of `[5,1,3]`, sorted `[1,3,5]`, is `3`. `5 != 3`. **Why it fails:** balancing only by *count* while skipping the cross-heap value check is exactly a two-part invariant with one part silently dropped — the same shape a monotonic deque relies on when its front's correctness depends on its back-pop half doing its job. Here, `lo`'s top being a valid "the biggest of the small half" depends on every value ever compared against `hi`'s current boundary before landing in `lo`; balancing sizes alone never performs that comparison at all.

**What survives — push into `lo` first, shuffle the boundary value across if needed, then rebalance sizes** (the tutorial's own code):

```go
type MedianMaxHeap []int // lo: lower half

func (h MedianMaxHeap) Less(i, j int) bool { return h[i] > h[j] }
// ... Len/Swap/Push/Pop as usual

type MedianMinHeap []int // hi: upper half
func (h MedianMinHeap) Less(i, j int) bool { return h[i] < h[j] }

func (mf *MedianFinder) AddNum(num int) {
    heap.Push(&mf.lo, num)
    if mf.hi.Len() > 0 && mf.lo[0] > mf.hi[0] {
        heap.Push(&mf.hi, heap.Pop(&mf.lo)) // fix the cross-heap ordering invariant
    }
    if mf.lo.Len() > mf.hi.Len()+1 {
        heap.Push(&mf.hi, heap.Pop(&mf.lo)) // fix the size-balance invariant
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

Trace on `5, 1, 3`: `AddNum(5)`: push lo → `lo={5}`; hi empty, skip cross-fix; `1 > 0+1`? no; `0>1`? no. State: `lo={5}, hi={}`. `AddNum(1)`: push lo → `lo={5,1}` (top `5`); `hi.Len()>0`? no, skip; `lo.Len()=2 > hi.Len()+1=1`? yes → move lo's top (`5`) to hi: `lo={1}, hi={5}`; `hi.Len()=1>lo.Len()=1`? no. `AddNum(3)`: push lo → `lo={1,3}` (top `3`); `hi.Len()=1>0` and `lo[0]=3 > hi[0]=5`? no, skip; `lo.Len()=2 > hi.Len()+1=2`? no; `hi.Len()=1>lo.Len()=2`? no. Final: `lo={1,3}` (top `3`), `hi={5}` (top `5`). `FindMedian`: `lo.Len()=2 > hi.Len()=1` → return `lo[0]=3`. Matches the true median `3`.

**One-line proof:** every value passes through `lo` first and is moved to `hi` only if it's bigger than `hi`'s current smallest, so `lo` only ever holds values `<=` everything in `hi`; the size-rebalance steps then only ever move the single boundary element, never breaking that ordering — so `lo`'s top (when `lo` is bigger) or the average of both tops (when equal) is always the true median by construction, not by luck.

**Remaining implementation details:**

- **Reading the wrong side of an off-by-one-sized invariant is its own trap, independent of `AddNum`.** `AddNum` deliberately lets `lo` hold exactly one more element than `hi` on an odd-length stream — never the other way around. Flipping only `FindMedian`'s comparison (`hi.Len() > lo.Len()` instead of `lo.Len() > hi.Len()`) while leaving `AddNum` untouched breaks it: on the `5,1,3` trace above, `lo={1,3}` (size 2) and `hi={5}` (size 1) is the correctly-maintained state, but the flipped read asks "is `hi` bigger?" (`1>2`? no) and falls through to the average branch, returning `(3+5)/2 = 4.0` instead of the true `3`. The two-heap structure and its own reader have to agree on which side is *allowed* to be ahead — that agreement is one invariant split across two methods, not two independent choices.
- **Sign and duplicates are both safe, verified.** Stream `-5, -1, -3`: `AddNum(-5)` → `lo={-5}`; `AddNum(-1)` → push lo `{-5,-1}` (top `-1`), size `2>0+1` → move top to hi: `lo={-5}, hi={-1}`; `AddNum(-3)` → push lo `{-5,-3}` (top `-3`), `hi[0]=-1` vs `lo[0]=-3`: `-3>-1`? no, skip; sizes `2>1+1`? no. Final `lo={-5,-3}` (top `-3`), `hi={-1}`; `FindMedian` returns `lo[0]=-3` (`lo` bigger). True median of `[-5,-3,-1]` is `-3` — matches. The comparisons only ever use `<`/`>` on relative order, never sign, so this was never in doubt, but worth confirming rather than assuming.

**Patterns surfaced:** P15 (a two-heap structure's correctness rests on *two* independent invariants — size balance and cross-heap ordering — maintained by separate steps; dropping the ordering half and keeping only the size-balance half is the same "one exit's guarantee silently depends on the other exit doing its job" shape already catalogued for monotonic deques, now confirmed on a data structure with no monotonic scan at all), P3 (half-reversal: flipping `FindMedian`'s comparison without re-deriving which side `AddNum`'s invariant actually favors), P6 (sign-agnostic, verified).

---

## Beat 4 — What A K-Way Merge Cursor Actually Needs To Carry

### Merge K Sorted Lists ([LC 23](https://leetcode.com/problems/merge-k-sorted-lists/))

Merge `k` sorted linked lists into one sorted list.

**Baseline — merge the lists two at a time, sequentially.** Correct, and a legitimate first move: `merge(L0, L1)`, then `merge(that, L2)`, then `merge(that, L3)`, and so on, reusing the plain two-list merge everyone already knows. It's the right place to start because it establishes what the answer even looks like before reaching for anything cleverer. The cost is what motivates going further: if the `k` lists are roughly the same length `m` (`N = k*m` total nodes), each successive merge touches an ever-growing "merged so far" list — costs roughly `2m, 3m, 4m, ..., km` — summing to `O(N*k)` overall, not `O(N log k)`. At `k=1000`, that's a real, measurable difference, not a constant-factor nuisance.

**Attempt — drop the "which list did this come from" tag and try to reconstruct it by scanning.** Once a heap enters the picture, the instinct is often to push only what the comparator actually needs — bare integer values — on the theory that whichever list a value came from can be figured out afterward by matching it against the lists' current head values.

This one is worth verifying carefully rather than assuming it fails, because at first glance it looks like the exact shape of "sorting erases a dimension the objective still needs" (Container With Most Water losing the index that *was* the width). Trace it on a deliberately duplicate-heavy case: `L0 = [1,1]`, `L1 = [1,1,1]` (true merge: five `1`s, in any relative order, since values are indistinguishable). Rule: pop the heap's minimum value, then scan the still-live lists left to right for the first one whose current head still equals that value, and advance that list's cursor.

Heap `{1(L0), 1(L1)}`. Pop `1` → scan finds `L0` first (head `1`) → advance `L0` to its 2nd `1`; push `L0`'s new head (`1`). Heap `{1(L0),1(L1)}` again. Pop `1` → scan finds `L0` again (still head `1`) → advance `L0`; it's now exhausted (had exactly 2 elements), don't push. Heap `{1(L1)}`. Pop `1` → only `L1` left → advance to its 2nd `1`; push. Pop `1` → advance `L1` to its 3rd `1`; push. Pop `1` → advance `L1`; exhausted, don't push. Output: five `1`s — correct. **This is not an accident of this one trace:** the heap always holds exactly one entry per still-live list, so every pop necessarily matches *some* live list's true head, and crediting any matching list on a tie still drains that list through its own elements in its own order — the final multiset of values is right regardless of which tied list gets "blamed" for a given pop.

**So the identity tag turns out not to be needed for correctness of the values — which is exactly why it's worth stating precisely what it *is* needed for, instead of overclaiming a break that verification doesn't support:**

- **Efficiency.** The scan-to-find-a-match step is `O(k)` per pop in the worst case (checking every live list's head), turning an `O(N log k)` algorithm into something closer to `O(N*k)` — quietly giving back the exact win the heap was introduced to buy, the same "silently slow rather than silently wrong" flavor already on record for a 0-1 BFS deque pushed to the wrong ends.
- **Reuse of the actual nodes.** LeetCode's answer is spliced from the input lists' own `*ListNode`s, not re-synthesized from bare values. A heap of values alone has nothing to splice — recovering `cur.node.Next` to advance requires the node pointer (or at least the list index), not just the number that was on it.

The tutorial's actual entry carries exactly what those two needs require, no more:

```go
type ListCursor struct {
    value int
    list  int
    node  *ListNode
}
// Less: compare by value, tie-break by list index (for determinism, not correctness)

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

**Remaining implementation details:**

- **The `node != nil` guard on the initial push is load-bearing, not defensive boilerplate.** `lists = [nil, headOf([1])]` fed through a version that pushes every list's head unconditionally dereferences `node.Val` on the `nil` entry and panics with a nil-pointer dereference — a second, loud-failure instance of the same "smallest possible input exposes the crash" shape already on record for Minimum Cost to Connect Sticks' single-stick `Len() > 1` guard.
- **The `list` tie-break in `Less` is for determinism, not correctness — verified above.** Two cursors tied on value are interchangeable for the *output values*; Go's heap doesn't require a tie-break to function (equal elements under a strict weak ordering are legitimately incomparable), so this field earns its place through node-splicing and efficiency, not through fixing a wrong-answer bug a bare-value heap would otherwise have.

**Patterns surfaced:** P2 (sorting/collapsing erasing a dimension the objective needs — confirmed here as a genuine *efficiency and reconstruction* dependency once verified by trace, but explicitly **not** a value-correctness break the way Container With Most Water's index erasure was; worth keeping these two consequences distinct rather than assuming the first implies the second), P5 (the nil-head guard, a second loud-failure/panic instance alongside Minimum Cost to Connect Sticks), P7 (the list-index tie-break is a safe tie for output values, needed only for reasons outside the comparator's own correctness).
