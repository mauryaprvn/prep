# Decision Audit: Priority Queue And Heap Problems

Audience: staff interview prep
Companion to: `priority-queue.md` (LC 215, 703, 347, 23, 295), `pitfall-patterns.md`
Goal: do for heap problems what `decision-archaeology.md` does for greedy and `interval-scheduling-decision-audit.md` does for interval scheduling — take several already-solved priority-queue problems and make every rejected decision explicit, verified against actual runs, not asserted.

`priority-queue.md` opens with three questions to ask before reaching for a heap: *what does one entry represent, what does the root prove, what invariant must remain true after every push/pop?* Every wrong turn below is a case where a developer answered one of those three questions with something that sounds right and isn't. The tutorial already gives the accepted code for each problem; this note is the search that precedes it.

---

## 1. Kth Largest Element In An Array (LC 215) — A Heap's Root Only Proves What The Heap Was Built To Prove

Given `nums` and `k`, return the kth largest value in sorted order.

**Attempt 1 — build a max-heap of everything, peek the root.** "Kth largest, use a max-heap" is the most literal reading of the problem: a max-heap's whole purpose is to surface the largest value, so it feels like the natural container regardless of what `k` is.

Counterexample (verified): `nums=[3,2,1,5,6,4], k=2`. Building a max-heap of all six values and peeking `(*h)[0]` returns `6` — the largest value, i.e. the answer for `k=1` — no matter what `k` actually is. On `nums=[3,2,3,1,2,4,5,5,6], k=4` the same bug returns `6` again, when the true answer is `4`. **Why it's tempting and wrong:** a max-heap's root proves "the largest value in this heap," full stop. It has no notion of `k` unless something in the algorithm consumes `k` before you look at the root. Building *a* max-heap answers the question "what's on top of a max-heap," which is a fixed question with a fixed answer — it isn't automatically the question the problem asked.

**Attempt 2 — max-heap of everything, then pop `k-1` times before peeking.** This fixes the bug above by actually spending `k` before reading the root: popping the largest, then the largest, `k-1` times, leaves the kth largest on top.

```go
h := &maxHeap{}
for _, n := range nums {
    heap.Push(h, n)
}
for i := 0; i < k-1; i++ {
    heap.Pop(h)
}
return (*h)[0]
```

Verified correct on both cases above (`5` and `4`). It is not wrong — it's `O(n + k log n)` time and `O(n)` space, because it heapifies the entire array up front regardless of how small `k` is.

**What survives — a min-heap capped at size `k`**, exactly `priority-queue.md`'s `findKthLargest`:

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

The heap direction *inverts* relative to the intuitive "kth largest, use a max-heap" instinct precisely because the heap's job here isn't "surface the largest" — it's "hold exactly the `k` largest seen so far, and expose the weakest of those `k` as the thing to evict next." The weakest member of the k-largest set is a minimum, so the root has to be a min-heap's root. `O(n log k)` time, `O(k)` space.

**Remaining implementation details:**

- **`k = 1` degenerates to "find the max," with no special case.** The capped heap never grows past size 1, so its root is always the single largest value seen — the general mechanism, not a boundary carve-out.
- **`k = len(nums)` degenerates to "find the min."** The heap grows to hold every element, and the min-heap's root is, by definition, the array's minimum. Worth confirming this holds rather than assuming it, since it's the opposite extreme from `k=1` and a natural place for an off-by-one to hide.
- **Duplicates are safe.** `nums=[3,3,3], k=2` — every candidate in the capped heap is interchangeable with any other of equal value, so which physical `3` gets evicted first never changes the final root.
- **Bounded-push-then-conditional-pop vs. compare-then-swap is an efficiency choice, not a correctness one.** `priority-queue.md`'s version always pushes, then pops if oversized; an alternative checks `n > (*h)[0]` before touching the heap at all when it's already full, skipping a push/pop cycle for values that wouldn't survive anyway. Both reach the identical final heap — worth noticing so a "look, it's a different shape" observation doesn't get mistaken for a correctness difference.
- **Domain — one-shot vs. repeated queries.** Quickselect averages `O(n)` and beats the heap for a single one-off query on a static array, but it doesn't generalize to a stream the way a persisted heap does (Section 2 below is exactly that generalization, and exactly where a *second*, different wrong turn shows up).

**Patterns surfaced:** **P44 (new)** — a heap's root only answers the query the heap was actually bounded and directed for; building *a* heap of the right data does not by itself calibrate it to an arbitrary `k`. **The instinct:** reach for the heap whose flavor (max vs min) matches the flavor of the word in the problem ("largest" → max-heap), then peek. **Why it fails:** the heap direction and size bound are a joint choice that encodes *which* rank the root exposes; the wrong pairing bakes in a fixed rank (usually 1, or one already-observed size) regardless of the actual `k`. **Seen in:** Kth Largest Element in an Array — max-heap-then-peek reports the same value (the true maximum) for every `k`, verified on two separate arrays. **The tell:** ask "if I changed `k`, would this code's answer change at all?" If the root is read without `k` ever being consulted first, it can't be.

---

## 2. Kth Largest Element In A Stream (LC 703) — The Same Trick, Now Destructive

Same query, but `Add(val)` is called repeatedly against a structure that must persist across calls.

**Attempt 1 — reuse the max-heap-then-pop-`k-1`-times trick from Section 1, against one heap kept alive between calls.** Section 1's Attempt 2 was a *correct*, if suboptimal, one-shot algorithm. Reapplying the identical code to a persistent object, rather than a fresh array every time, looks like a pure copy-paste of already-verified logic.

Counterexample (verified), `k=3`, initial stream `[4,5,8,2]`, then `Add(3), Add(5), Add(10), Add(9), Add(4)` in sequence:

```text
add(3): buggy=4 (heap len now 3)
add(5): buggy=3 (heap len now 2)
add(10): buggy=2 (heap len now 1)
add(9): panic: index out of range [0] with length 0
```

against the correct bounded min-heap, which reports `4, 5, 5, ...` and holds steady at length 3 forever. **Why it fails, and why it's worse than Section 1's bug:** popping `k-1` elements to find an answer is a *destructive read* — it permanently deletes those elements from the heap. On a one-shot array that's fine, because nothing needs the heap again afterward. On a stream, the very next call needs those same `k-1` elements still present, and they're gone. The heap shrinks by `k-1` on every single `Add`, so the reported "kth largest" quietly drifts downward (`4 → 3 → 2`, none of them the true answer after the first call) before the heap runs out of elements to pop entirely and the program panics. This isn't a subtler version of Section 1's mistake — it's a different mechanism: Section 1's bug ignores `k`, this one *consumes the data* while pretending only to inspect it.

**What survives — a persistent, bounded min-heap that only ever pushes and conditionally pops one element per call**, `priority-queue.md`'s `KthLargest.Add`:

```go
func (kl *KthLargest) Add(val int) int {
    heap.Push(kl.h, val)
    if kl.h.Len() > kl.k {
        heap.Pop(kl.h)
    }
    return (*kl.h)[0]
}
```

Every `Add` does exactly one push and at most one pop — the heap's size is a true invariant across calls (bounded at `min(callsSoFar, k)`), never a value that gets raided to answer the current query and rebuilt from nothing next time.

**Remaining implementation details:**

- **Constructor seeding is just repeated `Add`, not a separate code path.** `Constructor(k, nums)` calls `kl.Add(v)` for each initial value rather than heapifying `nums` directly — reusing the exact invariant-preserving operation instead of hand-rolling a "build the initial heap" step that would need to independently prove it leaves the same size-`k` invariant behind.
- **Fewer than `k` elements seen so far.** After only two `Add` calls with `k=3`, the heap holds 2 elements and `(*h)[0]` is the *smaller* of the two — technically "the largest of only 2, when 3 were asked for." This matches the problem's own guarantee (LC 703 guarantees at least `k` elements exist by the time a query genuinely needs an answer), so it isn't a bug to guard against here — but it's worth stating explicitly as a domain assumption rather than silently trusting it, the same discipline `pitfall-patterns.md` names as P6.
- **The tell that would have caught this before running it:** ask, for any operation on a structure that must survive past the current call, "does this line remove anything — and if so, is there a matching line that puts it back before the function returns?" `heap.Pop` inside a loop with nothing symmetric after it is exactly that shape.

**Patterns surfaced:** **P45 (new)** — an operation on a structure that must persist across calls cannot answer its query by permanently removing the data that answers it, even if that same removal is exactly correct for a one-shot version of the identical algorithm. **The instinct:** an algorithm already verified correct once feels safe to reapply verbatim in a new context. **Why it fails:** correctness for a one-shot query and correctness for a repeated query over shared state are different claims — the first only has to produce the right answer once, the second has to leave the state fit to answer again. **Seen in:** Kth Largest Element in a Stream — the exact pop-`k-1`-times trick that's correct in Section 1 shrinks the persistent heap by `k-1` on every call, producing a silently drifting wrong answer for several calls and then a crash once the heap empties out. **The tell:** before reusing an algorithm across a call boundary, ask "does this leave the shared state exactly as ready to answer the next call as it was to answer this one?"

---

## 3. Top K Frequent Elements (LC 347) — Bucket Sort's Direction Is Not A Free Choice

Given `nums` and `k`, return the `k` most frequent values.

**Attempt 1 (correct, but a baseline) — sort every distinct value by frequency, descending, take the first `k`.** `O(n log n)` — correct, and worth naming, because it's exactly what the heap and bucket-sort approaches below are trying to beat.

**Attempt 2 — bucket sort, but walk the buckets in the "natural" ascending order.** Bucket sort here means: allocate `buckets[0..len(nums)]`, put each distinct value into `buckets[frequency]`, then read off the answer. Once you've built buckets indexed by frequency, walking them index `0, 1, 2, ...` upward feels like the default direction to iterate any array — the same pull toward ascending that `pitfall-patterns.md`'s P3 already names for sorted arrays and greedy scans.

Counterexample (verified): `nums=[1,1,1,2,2,3], k=2` — counts are `{1:3, 2:2, 3:1}`. Walking buckets ascending and taking the first two values encountered returns `[3, 2]` — it includes `3`, which appears only once, and never gets to `1`, which appears three times and is unambiguously in the true top 2. The correct top 2, confirmed by both the heap approach and a plain sort, is `{1, 2}`. **Why it's the same mistake wearing a different data structure:** "top" means highest frequency, and the buckets only carry that meaning if they're read off from the highest index down. Nothing about *building* the buckets encodes a reading direction — that's a second, independent decision, and it's easy to build the correct structure and then walk it the wrong way.

**What survives — the identical buckets, walked from `len(nums)` down to `0`:**

```go
buckets := make([][]int, len(nums)+1) // frequency can be at most len(nums)
for v, f := range counts {
    buckets[f] = append(buckets[f], v)
}
res := []int{}
for f := len(nums); f >= 0 && len(res) < k; f-- {
    res = append(res, buckets[f]...)
}
```

`O(n)` overall, since no comparison-based sort ever runs. `priority-queue.md`'s heap-based `topKFrequent` is the other correct approach and is preferable when `k` is small relative to `n`, since it never allocates a bucket per possible frequency.

**Remaining implementation details:**

- **Bucket count is bounded by `len(nums)`, not by the largest raw value in `nums`.** The array being bucketed is *frequency*, a quantity that can never exceed how many elements exist, regardless of how large the values themselves are (`nums` could contain values in the billions; frequencies are still capped at `n`). Sizing the bucket array off `max(nums)` instead of `len(nums)` would be a domain-assumption failure of a different, easy-to-miss flavor — conflating the range of the raw values with the range of a derived count over them.
- **Tie-break on equal frequency needs a deterministic secondary key if the interface promises one.** `priority-queue.md`'s heap version breaks frequency ties by value; the plain bucket version above doesn't, and returns whatever order the map's iteration and appends happened to produce among same-frequency values — fine when the problem only asks for *a* valid top-k set (LC 347 does), not fine if a variant demands one specific canonical answer among ties.
- **Overshooting `k` at the last bucket.** A single frequency bucket can hold more distinct values than are still needed to reach `k` (two values could both have the top frequency while only one slot remains) — the `res[:k]` trim after the loop is not optional cleanup, it's the difference between "top k" and "top k, plus however many extra values happened to share the last bucket examined."

**Patterns surfaced:** P3 (half-reversal — the buckets are correct, the walk direction is a second, independently-flippable decision that has to be re-derived, not defaulted to ascending), P6 (bucket sizing driven by the *count's* own bound, not the raw values' magnitude).

---

## 4. Merge K Sorted Lists (LC 23) — The Comparator's Field, And The Vanishing Tail

Given `k` sorted linked lists, merge them into one sorted list.

**Attempt 1 — a heap of one cursor per list, ordered by which list it came from.** The pattern-builder section of `priority-queue.md` teaches "structured entry, tie-break by an id field" (Variation 3) right before this problem — a plausible misreading carries that lesson one step too far and orders primarily by the list's own index, treating `list` as if it were the priority and `value` as an afterthought, rather than the reverse.

Counterexample (verified), lists `[1,4,5], [1,3,4], [2,6]`: ordering the heap by `list` index instead of `value` produces `[1,4,5,1,3,4,2,6]` — each list's own contents in their own order, concatenated list by list, not merged at all. The correct comparator produces `[1,1,2,3,4,4,5,6]`. **Why it fails:** the heap's root has to prove "the smallest value not yet emitted," because that's the one thing the output actually needs at every step. A comparator keyed on `list` proves something else entirely — "which list has the smallest index among those still active" — a fact that is fixed for the whole run and has zero correlation with any list's actual contents. This is `pitfall-patterns.md`'s P1 shape (ranking by an intrinsic, easy-to-read field instead of the one the objective needs) taken to its most extreme form: usually the wrong field is at least *correlated* with the right answer (start time roughly tracks how much a schedule is used); here the wrong field (origin list) has no relationship to sortedness at all.

**Attempt 2 — skip the heap, merge the lists two at a time, sequentially.** `merge(merge(merge(list0, list1), list2), ...)`. This is correct — repeatedly applying the standard two-list merge is a completely valid way to solve this problem — it's just `O(kN)` instead of `O(N log k)`, because the earliest-merged lists get re-scanned on every subsequent merge. Worth naming as the baseline the heap is actually beating, not as a wrong turn.

**Attempt 3 — correct comparator, but forget to push the popped node's successor back onto the heap.** Once the comparator is right, a different mistake shows up: each iteration pops the current-smallest cursor and emits it, but nothing re-inserts `cur.node.Next` for that same list.

Counterexample (verified), same three lists: without the requeue, the heap starts with exactly 3 entries (one head per list) and can never gain a fourth — the output is `[1,1,2]`, exactly the three heads and nothing else, silently dropping every remaining node in every list. **Why it fails:** a cursor in this heap doesn't represent "a value," it represents "a position in an ongoing stream that still has more to offer." Treating the pop as the end of that cursor's story — rather than the trigger for producing its replacement — collapses every multi-element list down to its first element only.

**What survives — order by value with an index tie-break, and always requeue the popped node's successor**, `priority-queue.md`'s `mergeKLists`:

```go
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

- **The `list` field earns its place as a tie-break, not a primary key.** Two cursors with equal `value` from different lists need *some* deterministic order (Go's heap isn't stable), and `list` is a perfectly good secondary key for that — the bug in Attempt 1 was promoting it to primary, not including it at all.
- **Empty input lists are pre-filtered, not specially handled downstream.** `if node != nil` at the seeding loop means an empty list simply never contributes a cursor; nothing later needs to ask "is this list exhausted" as a distinct condition from "the heap eventually stops offering this list's cursors."
- **The heap's size is exactly the number of currently-active (non-exhausted) lists at every point in the run**, never `k` fixed — it shrinks by one permanently each time a list's last node is emitted (no successor to requeue) and would otherwise stay constant. Worth tracing through once by hand on the three-list example to see it drop from 3 to 2 to 1 to 0 as each list empties, since it's easy to assume a "heap of k things" stays sized `k` throughout.

**Patterns surfaced:** P1 (comparator ranks by an intrinsic field — origin list — with no relationship at all to the actual merge order, the sharpest instance of this shape so far). **P46 (new)** — a cursor pushed into a heap to represent an ongoing stream must be re-pushed (advanced) after every pop, or the stream it represents silently truncates to whatever was pushed initially. **The instinct:** treat "pop a cursor, use its value" as the complete lifecycle of that heap entry, since the value has now been consumed. **Why it fails:** in a k-way-merge-style heap, an entry doesn't represent a single value, it represents a position with more values behind it; popping without requeuing the successor conflates "this specific value is done" with "this source is done," and silently caps every source at one contribution. **Seen in:** Merge K Sorted Lists — omitting the requeue after `heap.Pop` reduces three multi-element lists to their three head values and nothing else, verified. **The tell:** for any heap whose entries are cursors/generators rather than plain values, ask "after I consume this entry, does its source have more to offer — and if so, where in my code does that get pushed back in?" (This same shape recurs anywhere a heap merges from generators rather than fixed values — Find K Pairs With Smallest Sums and k-th Smallest in a Sorted Matrix use the identical cursor-heap idiom in `priority-queue.md`'s own pattern builder, Variation 6.)

---

## 5. Find Median From Data Stream (LC 295) — Routing Is Not Rebalancing

Support `AddNum(num)` and `FindMedian()` at any point in a stream.

**Attempt 1 — two heaps, route each new number by a single comparison against the lower heap's current top, and stop there.** The two-heap idea itself (a max-heap for the lower half, a min-heap for the upper half, median read from the tops) is close to unavoidable once you frame the problem as "keep the boundary between the two halves cheap to query." What isn't automatic is realizing that routing alone — "is this number `<=` the current lower-half max? put it there, else put it in the upper half" — is a *comparison*, not a size-balancing step, and the two are independent.

Counterexample (verified), stream `5, 1, 9, 2, 8, 3` fed one at a time into a version that only ever does the routing comparison, with no rebalancing afterward:

```text
after adding 5: buggy=5 (lo=1 hi=0)   correct=5 (lo=1 hi=0)
after adding 1: buggy=5 (lo=2 hi=0)   correct=3 (lo=1 hi=1)
after adding 9: buggy=5 (lo=2 hi=1)   correct=5 (lo=2 hi=1)
after adding 2: buggy=5 (lo=3 hi=1)   correct=3.5 (lo=2 hi=2)
after adding 8: buggy=5 (lo=3 hi=2)   correct=5 (lo=3 hi=2)
after adding 3: buggy=5 (lo=4 hi=2)   correct=4 (lo=3 hi=3)
```

The buggy version reports `5` — the very first element inserted — forever, because every subsequent value that happens to be `<= 5` keeps landing in `lo` and nothing ever moves anything out of it. `lo` grows without bound relative to `hi` (`4` vs `2` by the end, and it would keep widening indefinitely on a longer stream), so `lo`'s root stops being anywhere near the true median. **Why it's tempting and wrong:** the routing rule ("put it with the half it belongs to") is necessary for correctness, and it's easy to mistake "necessary" for "sufficient." It says nothing about *how many* elements end up in each half — that's a separate invariant (`|len(lo) - len(hi)| <= 1`) that a comparison-only insert has no mechanism to maintain, because nothing ever migrates an element from one heap to the other once it's been placed.

**What survives — push, then two corrective migrations that restore the size invariant every single call**, `priority-queue.md`'s `AddNum`:

```go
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
```

Every number goes into `lo` first, unconditionally — a fixed, simple entry point — and then up to two migrations run every single call, regardless of whether they end up moving anything: the first fixes an ordering violation (something landed in `lo` that's actually bigger than `hi`'s smallest), the other two fix a size violation in either direction. The size invariant isn't a side effect of clever routing; it's actively re-asserted after every mutation.

**Remaining implementation details:**

- **Why the invariant is "differ by at most 1," not "always equal."** A stream has an odd length exactly every other insertion; forcing exact equality would be unsatisfiable half the time. `FindMedian`'s branch on `mf.lo.Len() > mf.hi.Len()` is what turns the one-element imbalance into "the median is the lone extra element in `lo`," rather than an error case.
- **Sign and duplicates are untouched.** Every comparison in `AddNum` and `FindMedian` is a relative-order check (`>`, heap ordering) — negative numbers, mixed-sign streams, and repeated values all flow through the identical logic with no special-casing, the same sign-agnostic-by-construction property `pitfall-patterns.md`'s P6 asks you to confirm rather than assume.
- **The three `if`s are not three independent optional checks — they're one migration pipeline.** Skipping the middle one (size-balance toward `hi`) but keeping the other two, for instance, still lets `lo` grow arbitrarily large on a stream biased toward small numbers, since nothing else in the sequence catches that specific imbalance. Each guard covers a distinct way the invariant can be violated after the unconditional push; dropping any one reopens exactly that path.

**Patterns surfaced:** **P47 (new)** — a structural invariant split across multiple cooperating containers (balanced heap sizes, a partition boundary) has to be actively restored after every mutation; a rule that only decides *where* a new element goes is not the same as a rule that keeps the containers in the required relative shape. **The instinct:** design the routing comparison carefully, and treat that as the whole insertion logic, since "put it in the right place" sounds complete. **Why it fails:** routing decides membership, not balance — nothing about a membership rule bounds how lopsided the two containers can become over time, and a structure whose query (the median) depends on that balance breaks the moment membership and balance are conflated. **Seen in:** Find Median From Data Stream — a comparison-only insert reports the same stale value indefinitely while one heap grows unboundedly larger than the other, verified over a 6-element stream. **The tell:** after writing the rule that decides which container a new element goes into, ask separately: "what stops the containers from drifting out of the size (or balance) relationship my query method assumes?" If the answer is "nothing, routing just happens to keep it that way," verify that claim against a stream biased toward one side — it usually doesn't hold.

---

## Summary Table

| Problem | Wrong instinct | What actually failed | Pattern |
|---|---|---|---|
| Kth Largest (LC 215) | max-heap, peek root | root proves rank 1, not rank k, regardless of heap size | P44 |
| Kth Largest Stream (LC 703) | reuse the pop-k-1 trick across calls | destructively drains the persistent heap | P45 |
| Top K Frequent (LC 347) | walk frequency buckets ascending | "top" means read from the high end down | P3 |
| Merge K Lists (LC 23), comparator | order cursors by origin list | list index has no relation to sort order | P1 |
| Merge K Lists (LC 23), requeue | pop a cursor, move on | source silently truncates to one value | P46 |
| Median From Stream (LC 295) | route by comparison, stop | routing alone doesn't bound the size imbalance | P47 |
