# Decision Archaeology: Priority Queue And Heap

Companion to `priority-queue.md`. That note builds the heap engine one variation at a time — scalar to structured entry, unbounded to fixed-size top-k, one heap to two, element heap to lazily-deleted cursor heap — and lands on the accepted shape for each. This note plays the candidate meeting each variation for the first time: the version that looks like a defensible reading of "keep the top k" or "track the median," the verified input that breaks it, and what the wrong turn actually cost. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-two-pointers.md`, and `decision-archaeology-monotonic-stack-queue.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was checked against an executable reference (Python's `heapq`, or a brute-force sort) before being written down — the numbers quoted are program output, not hand-traced arithmetic.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which heap variation from `priority-queue.md` it uses.
2. Play the candidate — write the version that looks like the most natural reading of the variation, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace, the wrong answer, the true answer confirmed independently.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the surviving implementation against the boundary or domain assumption it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — Fixed-Size Top-K: What The Root Has To Mean

### Kth Largest Element In An Array ([LeetCode 215](https://leetcode.com/problems/kth-largest-element-in-an-array/))

Given `nums` and `k`, return the kth largest element in sorted order — explicitly *not* the kth distinct value.

**Attempt 1 — "largest," so reach for a max-heap capped at size k, evicting the max on overflow.** The problem's own word is "largest," and a max-heap is the structure whose name matches that word; capping it at size `k` and popping whenever it overflows reads like the obvious way to keep it bounded, symmetric with how a min-heap gets capped in the tutorial's own fixed-size top-k section.

Counterexample (verified): `nums=[3,2,1,5,6,4], k=2`. Sorted descending, the true answer is `5` (`[6,5,4,3,2,1]`, second entry). Running a max-heap capped at size 2, popping the **max** every time the heap exceeds size 2:

```
push 3 -> {3}
push 2 -> {3,2}                (size 2, no pop yet)
push 1 -> {3,2,1} -> pop max(3) -> {2,1}
push 5 -> {2,1,5} -> pop max(5) -> {2,1}
push 6 -> {2,1,6} -> pop max(6) -> {2,1}
push 4 -> {2,1,4} -> pop max(4) -> {2,1}
```

Final root: `2`. The heap spent every overflow throwing away whichever value had just arrived as the biggest, so nothing large ever survives past the first couple of pushes — the max-heap-capped-at-k structure converges on the *smallest* values in the array, not the largest. Verified against the correct min-heap version on the same input, which returns `5`.

**Why the instinct was tempting and wrong:** the root of a fixed-size-k heap isn't the answer while the scan is running — it's the *next thing evicted if something better arrives*. Keeping the `k` largest values requires evicting the **weakest of those k** when a stronger one shows up, and "weakest of the k largest" is a minimum, which only a min-heap exposes at its root in O(1). A max-heap's root exposes the strongest candidate — evicting that on overflow throws away the one thing worth keeping.

**What survives — min-heap capped at size k, evict the min on overflow, answer is the final root:**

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
			heap.Pop(h) // evict the weakest of the k kept so far
		}
	}
	return (*h)[0]
}
```

**Why this is safe:** after processing every element, the heap holds exactly the `k` largest values seen, and the weakest of those `k` — the kth largest overall — sits at the min-heap's root, readable in O(1) with no final sort needed.

**Remaining implementation details:**

- **"Sorted order," not "distinct" — verified, and the tutorial's own problem statement flags exactly this.** `nums=[3,3,3,3], k=2`: the correct min-heap solution returns `3` (sorted-with-duplicates: `[3,3,3,3]`, second entry is still `3`). A candidate who dedupes into a set first — reading "kth largest" as "kth largest *distinct* value" — is left with a one-element set `{3}` and no second entry to return at all. This is P5's shape sharpened onto a definition rather than a comparison operator: the ambiguity isn't a `<` vs `<=` typo, it's which question the problem is actually asking, and the tutorial's own wording ("not the kth distinct value") exists because this exact misreading is common enough to call out by name.
- **`k = 1` degenerates cleanly.** A size-1 min-heap capped the same way just tracks a running maximum — no special case, verified on `nums=[4,1,7,3]` → `7`.
- **`k = len(nums)` degenerates cleanly too.** The heap grows to hold every element, and the root becomes the array's global minimum — correct, since the "largest" element at rank `n` in a sorted list of `n` values is the smallest one. No special-casing needed at either boundary.
- **Domain — sign-agnostic.** The comparator only ever uses `<`; verified unchanged on `nums=[-5,-1,-10,3], k=2` → `-1`, matching a full sort. Worth stating explicitly rather than assuming, per the sign-agnostic-proof habit this catalog keeps naming.

**Patterns surfaced:** P24 (new — a fixed-size top-k heap's root has to expose the item about to be evicted, which for "keep the k largest" is a minimum, not a maximum; see `pitfall-patterns.md`), P5 (sorted-order-with-duplicates vs kth-distinct-value is a definitional boundary, not just an operator, restated from this problem's own wording), P6 (sign-agnostic, verified).

---

## Beat 2 — Two Heaps As A Balanced Partition

### Find Median From Data Stream ([LeetCode 295](https://leetcode.com/problems/find-median-from-data-stream/))

Support adding integers from a stream and returning the median at any point.

Two separate wrong turns are worth dissecting here, because they fail for genuinely different reasons even though both involve "the two heaps disagree with reality." The first gets the *routing* wrong; the second gets the *heap direction* wrong while routing correctly.

**Attempt 1 — route each new number by whichever heap currently has fewer elements, with no value check.** Once the partition idea is in view — a "lower half" heap and an "upper half" heap — keeping their sizes even feels like the entire balancing job. Sending each arrival to the smaller side is the simplest rule that keeps the counts within one of each other, and it never needs to look at the value being routed.

Counterexample (verified): stream `[5, 3, 8]`. True medians after each arrival: `5.0, 4.0, 5.0` (confirmed by sorting the seen-so-far list at each step). Size-only routing (lower half is a max-heap, upper half a min-heap, but the router only ever compares `len(lo)` to `len(hi)`):

```
add 5: len(lo)=0 <= len(hi)=0 -> lo={5}                 median = 5.0   (correct)
add 3: len(lo)=1 >  len(hi)=0 -> hi={3}                 median = (5+3)/2 = 4.0   (correct)
add 8: len(lo)=1 == len(hi)=1 -> lo={5,8}, hi={3}       median = lo's max = 8.0  (WRONG, true 5.0)
```

The third step routes `8` into the lower half purely because the lower half happened to be tied on size — nothing checks that `8` is larger than everything already in the upper half. The reported median, `8`, isn't even close to the true median; it's the largest value in the whole stream.

**Why the first two steps looked fine and the bug still hid there:** with only one or two elements total, a median is the average of at most two numbers, and that average doesn't depend on which of the two heaps holds which value — the size-only router got lucky on exactly the inputs a quick manual check would try first. The invariant it's actually violating (lower half ≤ upper half, value for value) only produces a visibly wrong answer once a third element exposes it.

**Attempt 2 — route by value correctly, but build both heaps as min-heaps.** Having learned that routing needs to check values, not just counts, it's a short step to "push into `lo`, and if `lo`'s top exceeds `hi`'s top, swap the tops across" — the shape the tutorial's own code follows. The part that's easy to get backwards while assembling this from scratch is which *kind* of heap `lo` itself has to be, since `heap.Push`/`heap.Pop` in Go look identical for a min-heap and a max-heap; only the `Less` method differs, and it's tempting to leave both structures as the same familiar min-heap type.

Counterexample (verified), same stream `[5, 3, 8]`, `lo` and `hi` both coded as min-heaps (`lo` should have been a max-heap):

```
add 5: lo={5}                                              median = 5.0   (correct)
add 3: lo push 3 -> lo={3,5} (min-heap root 3)
       len(lo)=2 > len(hi)=0+1 -> move lo's root(3) to hi
       lo={5}, hi={3}                                       median = (5+3)/2 = 4.0   (correct)
add 8: lo push 8 -> lo={5,8} (min-heap root 5)
       hi not empty and lo.root(5) > hi.root(3) -> move lo's root(5) to hi
       lo={8}, hi={3,5} (min-heap root 3)
       len(hi)=2 > len(lo)=1 -> move hi's root(3) to lo
       lo={8,3} (min-heap root 3), hi={5}
                                                              median = lo's ROOT = 3.0   (WRONG, true 5.0)
```

Same true answer, `5.0`; this version reports `3.0`. The rebalancing checks (`lo's top > hi's top`, `len(lo) > len(hi)+1`, `len(hi) > len(lo)`) are exactly the tutorial's own logic — only the *type* of `lo` changed, from max-heap to min-heap. Once `lo` is a min-heap, `lo[0]` no longer exposes the largest value in the lower half; it exposes the smallest. Every downstream comparison that assumed `lo[0]` meant "the boundary value of the lower half" is now comparing the wrong end, and the median read at the end (`lo[0]` when `lo` is bigger) returns the *smallest* member of the lower half instead of its largest — the actual median.

**What survives — value-checked routing, `lo` as a max-heap, `hi` as a min-heap:**

```go
func (mf *MedianFinder) AddNum(num int) {
	heap.Push(&mf.lo, num) // lo is a MAX-heap: lo[0] is the largest of the lower half

	if mf.hi.Len() > 0 && mf.lo[0] > mf.hi[0] {
		heap.Push(&mf.hi, heap.Pop(&mf.lo)) // lower half's max leaked past the upper half's min
	}
	if mf.lo.Len() > mf.hi.Len()+1 {
		heap.Push(&mf.hi, heap.Pop(&mf.lo)) // lower half grew more than one ahead
	}
	if mf.hi.Len() > mf.lo.Len() {
		heap.Push(&mf.lo, heap.Pop(&mf.hi)) // upper half grew ahead at all
	}
}
```

**Why this is safe:** `lo` being a max-heap and `hi` being a min-heap is exactly what lets each rebalancing check compare the two halves' *boundary* values in O(1) — `lo[0]` is always "the biggest thing currently on the low side," `hi[0]` is always "the smallest thing currently on the high side." The three checks, run in this order, restore both the value invariant (nothing in `lo` exceeds anything in `hi`) and the size invariant (`lo` is either equal to `hi` or exactly one ahead) after every single insertion.

**Remaining implementation details:**

- **Duplicate values across the boundary are safe, verified.** Stream `[2, 2, 2]`: two elements tied at the exact median value route to opposite heaps without incident, median after each step is `2.0, 2.0, 2.0` — ties are interchangeable here because the invariant only needs `lo ≤ hi`, and equal values satisfy that regardless of which heap holds which copy.
- **Negative and mixed-sign values, verified.** Stream `[-5, 3, -1]` gives medians `-5.0, -1.0, -1.0`, matching a sorted reference exactly — both `Less` methods only ever compare relative order, never sign or magnitude directly.
- **Single-element stream.** `hi` starts and stays empty until a second element arrives; `FindMedian` correctly falls through to `lo[0]` alone rather than dividing by a `hi` that has nothing in it.

**Patterns surfaced:** P25 (new — balancing the two-heap partition by size alone doesn't preserve the value invariant the split exists for; see `pitfall-patterns.md`), P24 (both heaps coded as min-heaps loses the property `lo[0]` needs to have — the second confirmed instance of P24, alongside Kth Largest above), P7 (duplicate values across the median boundary are a safe tie, verified), P6 (sign-agnostic, verified).

---

## Beat 3 — When The Fixed-Size Heap Meets A Live Stream

### Top K Frequent Elements, Streaming Follow-Up

The array version of Top K Frequent Elements (LeetCode 347) counts every element first, then builds one size-k heap over final counts — the same fixed-size top-k shape as Beat 1, just with a structured `(value, freq)` entry instead of a bare `int`. The tutorial's own text names three ways that shape breaks the moment elements arrive one at a time and frequencies keep changing after entries are already in the heap. Those three breakages are described there in prose; this dissection turns each one into a concrete, verified trace, because "duplicates," "stale priority," and "evicted then hot" read as three separate warnings and are worth seeing fail on an actual input before trusting that the fix (one entry per key, backed by a full count map, updated with `heap.Fix`) is solving a real problem and not a hypothetical one.

**Attempt 1 — push a fresh `(value, freq)` entry on every arrival, exactly like the array version pushes once per distinct key.** The array version's loop is `for value, freq := range counts { push }` — one push per key, because counting already finished. Translating that loop's *body* directly onto a stream, without also translating "once per key" into "once per key, ever," produces `on arrival: count[x]++; push(x, count[x])` — a push on every single event, which looks like the most literal way to keep a heap of size-k "top" entries up to date as counts change.

Counterexample (verified): stream `a, a, b, a, c`, `k=2`. True counts: `a=3, b=1, c=1`; true top-2 is `a` and `b` (a tie between `b` and `c` at 1, `b` arrives first). Running the push-every-arrival version (min-heap of `(freq, value)`, capped at size 2, popping the min on overflow):

```
a arrives (count a=1): push (1,a)              -> {(1,a)}
a arrives (count a=2): push (2,a)               -> {(1,a),(2,a)}
b arrives (count b=1): push (1,b)               -> {(1,a),(2,a),(1,b)} size 3>2 -> pop min (1,a) -> {(2,a),(1,b)}
a arrives (count a=3): push (3,a)               -> {(2,a),(1,b),(3,a)} size 3>2 -> pop min (1,b) -> {(2,a),(3,a)}
c arrives (count c=1): push (1,c)               -> {(2,a),(3,a),(1,c)} size 3>2 -> pop min (1,c) -> {(2,a),(3,a)}
```

Final heap: `(2,a)` and `(3,a)` — **both entries belong to `a`**. `b`, which truly ties for second place, was pushed once and then evicted the moment `a`'s *next* stale entry crowded it out, and never gets another chance because nothing ever removes `a`'s superseded `(1,a)`/`(2,a)` entries before they've each taken a slot a different key could have used. The heap's size-k budget is being spent on multiple snapshots of the same key instead of one slot per key.

**Attempt 2 — track one entry per key (skip re-pushing a key already present), but never update that entry's position when its count rises.** Fixing "multiple entries per key" by checking membership before pushing looks like the natural next repair — and it does stop the duplicate-entries failure. What it doesn't do is keep an already-admitted entry's *priority* current: the entry was correct the moment it was inserted, and nothing re-sifts it afterward.

Counterexample (verified): stream `a, a, b, c, c, c`, `k=2`. True counts: `a=2, b=1, c=3`; true top-2 is `c` and `a`. Running the one-entry-per-key, no-resift version:

```
a arrives (count 1): not tracked, heap has room -> push (1,a), tracked={a}
a arrives (count 2): a already tracked -> SKIP (frequency rose, entry never touched)
b arrives (count 1): not tracked, heap has room -> push (1,b), tracked={a,b}
c arrives (count 1): not tracked, heap full -> compare 1 > weakest(1,a)=1? false -> c DROPPED
c arrives (count 2): compare 2 > weakest(1,a)=1? true -> evict (1,a), push (2,c), tracked={b,c}
c arrives (count 3): c already tracked -> SKIP (frequency rose again, entry stays frozen at 2)
```

Final heap: `(2,c)` and `(1,b)`. Two things are wrong at once: `c`'s reported frequency is `2`, not its true `3`, because nothing ever re-sifted its entry after the count map moved past the value the heap entry was pushed with; and `a`, which truly deserves second place at count `2`, was evicted permanently back when `c` still only had count `1` and hasn't been able to return since. Skipping re-admitted keys stopped the duplicate-slot problem from Attempt 1, but a stale root is just as wrong as a duplicated one — it just fails by lying about a frequency instead of by wasting a slot.

**Attempt 3 — one entry per key, but no record of a key's history once it's evicted.** Suppose the re-sift problem from Attempt 2 is also patched (every arrival either bumps a tracked entry in place or competes for a slot) but, to save memory, only the count of a key *currently sitting in the heap* is kept anywhere — a key that loses its slot has its count forgotten entirely, on the reasoning that "it wasn't in the top-k, so its count doesn't matter anymore."

Counterexample (verified): stream `a, b, c, c, c, c, c`, `k=2`. True counts: `a=1, b=1, c=5`; true top-2 is `c` (by a wide margin) and `a`. Running the heap-is-the-only-record version:

```
a arrives (count 1): heap has room -> push (1,a)
b arrives (count 1): heap has room -> push (1,b)      heap now full: {(1,a),(1,b)}
c arrives (1st time, no record anywhere): compare 1 > weakest(1,a or b)=1? false -> c DROPPED, no memory of it kept
c arrives (2nd..5th time): each time, c is treated as brand new (count resets to 1 with nowhere to remember it climbed) -> compare 1 > 1? false, DROPPED every time
```

Final heap: `(1,a)` and `(1,b)`. `c` — the single most frequent key in the entire stream, five occurrences against one apiece for everything the heap kept — never gets in at all, because the only place its frequency could have been accumulated was the heap slot it was denied the very first time it competed for one.

**Why all three fail for a version of the same underlying reason:** a bare size-k heap answers "who are the current top-k," and only that. It has no notion of "this key" separate from "this heap entry," so it cannot dedupe repeat arrivals of a key (Attempt 1), cannot re-sift an entry whose priority moved after insertion (Attempt 2), and cannot recall a key's history once that key's entry is gone (Attempt 3). The array version never notices this because counting happens once, entirely before the heap exists; a stream removes that separation, and the heap has to be told what a key's *current* count is rather than being trusted to remember it.

**What survives — the tutorial's own indexed-heap solution:** a full `count[x]` map for every distinct key ever seen (the source of truth), a size-k min-heap holding only the *current* top-k values (a view onto that map, not a second source of truth), and a `pos` map from value to heap index so an already-tracked key's rise in frequency can be applied with `heap.Fix` instead of a fresh push:

```go
func (fs *FreqStream) Add(x int) {
	fs.count[x]++

	if idx, ok := fs.h.pos[x]; ok {
		heap.Fix(fs.h, idx) // x already kept; its frequency just rose — re-sift in place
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
```

Verified against all three counterexamples above: `[a,a,b,a,c], k=2` keeps `{a,b}`; `[a,a,b,c,c,c], k=2` keeps `{c,a}` with `c`'s frequency read live off `count[c]=3`, not frozen at an old value; `[a,b,c,c,c,c,c], k=2` keeps `{c,a}` (or `{c,b}` — a genuine tie at count 1), with `c` correctly dominant, because `count[c]` accumulates every arrival whether or not `c` currently holds a heap slot.

**Remaining implementation details:**

- **The `count` map is unconditional; the heap is conditional.** Every `Add` increments `fs.count[x]` regardless of whether `x` makes the cut — that unconditional accumulation is exactly what Attempt 3 was missing, and it's the reason `c` can later win a slot it was denied the first time it competed for one.
- **Tie at the eviction boundary is safe, verified.** `fs.count[x] > fs.count[weakest]` is strict; a new arrival tying the current weakest doesn't evict it. Verified this doesn't change which frequencies end up represented in the final top-k either way — a tie means the two keys are interchangeable for "who holds this slot," the same safe-tie shape as P7's other entries, not a case that needs a secondary key.
- **Domain — this is the exact, insert-only case.** The tutorial is explicit that this stops being exact the moment counts can also *decrease* (a sliding window) or the key space is too large to keep one counter per distinct key (space-saving / count-min sketch territory) — worth restating here rather than assuming the indexed-heap fix generalizes past the problem it was built for.

**Patterns surfaced:** P26 (new — a fixed-size heap over a live-updating priority needs an authoritative per-key record it doesn't itself provide, covering all three failure modes above; see `pitfall-patterns.md`), P7 (tie at the eviction boundary is safe, verified), P6 (the exact solution's scope is explicitly bounded to insert-only streams over a tractable key space, stated rather than silently assumed).

---

## Summary Table

| Problem | Wrong instinct | What actually decides it | Patterns |
|---|---|---|---|
| Kth Largest Element in an Array | Max-heap capped at k, evict the max | Min-heap capped at k, evict the min — root must be the weakest of the kept k | P24, P5, P6 |
| Find Median From Data Stream | Route by heap size alone; or both heaps as min-heaps | Route by value against the opposite heap's boundary; lower half is a max-heap, upper half a min-heap | P25, P24, P7, P6 |
| Top K Frequent Elements (stream) | Push a new entry per arrival; freeze priority after insert; forget evicted keys | One entry per key, backed by a full count map, updated in place with `heap.Fix` | P26, P7, P6 |
