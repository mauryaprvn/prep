# Decision Archaeology: Priority Queues And Heaps

Companion to `priority-queue.md`. That note teaches the primitive — a binary heap is a complete tree in a flat array, the root proves an extreme, and every push/pop is a local repair (sift up, sift down) that restores the invariant in `O(log n)` — and walks a sequence of variations built on top of it (max-heap instead of min-heap, fixed-size top-k, two heaps for a running median). This note plays the candidate meeting each variation for the first time: the version that looks like a small, defensible extension of the primitive, the verified input that breaks it, and the property of the primitive the wrong version quietly assumed away. Same method as `decision-archaeology.md`, `decision-archaeology-binary-search.md`, `decision-archaeology-sliding-window.md`, `decision-archaeology-monotonic-stack-queue.md`, `decision-archaeology-two-pointers.md`, `decision-archaeology-dynamic-programming-1d.md`, and `decision-archaeology-graphs.md`; same shared catalog in `pitfall-patterns.md`.

Every counterexample below was traced by hand against Go's actual `container/heap` sift routines (`up`/`down`), not against an idealized "the heap does the right thing" mental model — because two of the three beats are bugs that live *inside* that mechanism, not in the algorithm sitting on top of it.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would, and name which variation from `priority-queue.md` it turns on.
2. Play the candidate — write the version that looks like a small, natural extension of a heap that already works, and say why it's tempting.
3. Break it with a concrete, verified counterexample: the input, the trace (including internal array state where the bug lives there), the wrong answer, and the true answer confirmed independently.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the idea is right, stress-test the implementation against the boundary it never states out loud.
6. Name the reusable pattern(s), tagged against `pitfall-patterns.md`.

---

## Beat 1 — The Heap Interface Contract Itself Is Not Optional

### Kth Largest Element in an Array ([LeetCode 215](https://leetcode.com/problems/kth-largest-element-in-an-array/))

Given an integer array and `k`, return the `k`th largest element. `priority-queue.md`'s own accepted shape for this family is a bounded min-heap of size `k`: the root is the smallest value currently kept, so it doubles as "the `k`th largest so far." That shape depends on nothing more exotic than `heap.Push` and `heap.Pop` behaving the way `priority-queue.md`'s "Base Go Min-Heap" section says they do — which is exactly the assumption this beat breaks, on purpose, before trusting it in every later beat.

**Attempt 1 — implement `Pop` by removing index `0`, since that's where the minimum lives.** The tutorial's own text warns "your `Pop` method only removes the last array element" — but that reads as an implementation detail, not a correctness requirement, if you haven't seen what the package does *before* calling it. The min-heap's whole point is that the minimum sits at index `0`; grabbing it from there and shifting the rest down looks like the more direct way to remove it.

```go
type MinHeap []int

func (h MinHeap) Len() int           { return len(h) }
func (h MinHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h MinHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *MinHeap) Push(x any)        { *h = append(*h, x.(int)) }

// WRONG: removes index 0 directly instead of the last element
func (h *MinHeap) Pop() any {
	old := *h
	x := old[0]
	*h = old[1:]
	return x
}
```

Trace it against a 3-element heap built by pushing `5, 3, 8` in that order (sift-up after each push, per `up(h, j)`: compare against parent, swap and continue climbing while smaller):

- Push `5`: `h = [5]`.
- Push `3`: append gives `[5,3]`; `3 < 5` so it climbs past the root: `h = [3,5]`.
- Push `8`: append gives `[3,5,8]`; `8 < 3` is false, no climb: `h = [3,5,8]`.

Now call `heap.Pop(h)`. The package's exported `Pop` runs *before* ever calling the user's `Pop()`: it swaps the root with the last element, then sifts the new root down over the remaining `n-1` slots.

- `n := h.Len()-1 = 2`. `Swap(0, 2)`: `h = [8,5,3]`.
- `down(h, 0, 2)`: at `i=0`, the only child inside the shrunk window `[0,2)` is index `1` (`h[1]=5`). `Less(1,0)` is `5 < 8`, true, so swap: `h = [5,8,3]`, `i=1`. Next candidate child would be index `3`, which is `>= n(2)` — loop stops.
- The package now calls the user's `Pop()` on `h = [5,8,3]`.

The **correct** `Pop()` (per `priority-queue.md`) would read `old[len(old)-1] = old[2] = 3`, slice to `old[:2] = [5,8]`, and return `3` — the true minimum, correctly extracted, leaving a valid 2-element heap.

The **wrong** `Pop()` above instead reads `old[0] = 5`, slices to `old[1:] = [8,3]`, and returns `5`.

**Verified failure:** `heap.Pop(h)` on a heap built from `{5,3,8}` returns `5`. The true minimum of `{5,3,8}` is `3`. The wrong `Pop` didn't just answer a slightly-off question — it returned a value (`5`) that was never even the array's front-runner for removal at the moment `Pop` was called; `down()` had already moved it there while restoring the *remaining* heap's invariant, and the wrong `Pop` mistook that repositioned value for the extracted item.

**Why it fails:** `heap.Pop`'s exported function does the extraction *before* the user's method ever runs — swap root to the back, sift the new root into place — specifically so that by the time the user's `Pop()` executes, the true extreme is already sitting at the last index, waiting to be sliced off. A `Pop()` that reads index `0` instead reads whatever `down()` just placed there to satisfy the *remaining* elements' invariant, which is an unrelated value that was never meant to leave the structure at all.

**The damage is not cosmetic — it invalidates the structure itself.** After the wrong `Pop`, `h = [8,3]`. A valid min-heap requires every parent `<= its children`; index `1` is a child of index `0`, so this array requires `h[0] <= h[1]`, i.e. `8 <= 3`. That's false — the array is no longer a min-heap at all, and it did not need a second traced operation to prove it; the invariant is violated by inspection, on two elements, immediately.

**What survives: `Pop` only ever touches the last element**, exactly as `priority-queue.md` states:

```go
func (h *MinHeap) Pop() any {
	old := *h
	n := len(old)
	x := old[n-1]
	*h = old[:n-1]
	return x
}
```

Re-run on `h = [5,8,3]` (the state the package leaves after its own swap-and-sift-down): `x = old[2] = 3`, `*h = old[:2] = [5,8]`. Returns `3` — the true minimum — and leaves `[5,8]`, a valid 2-element min-heap (`5 <= 8`).

**Patterns surfaced:** new — `pitfall-patterns.md` P27. A hand-rolled `container/heap.Interface` implementation is not "roughly a heap that happens to expose these five methods" — `heap.Push`/`heap.Pop`'s exported functions do real, order-dependent work (sift up, or swap-then-sift-down) *around* calls to the user's own `Push`/`Pop`, and the user's methods are contractually required to do exactly one thing each (append; remove the last element) for that surrounding work to mean what it's supposed to.

---

## Beat 2 — Fixed-Size Top-K Has Two Phases: Filling And Comparing

### Kth Largest Element in a Stream ([LeetCode 703](https://leetcode.com/problems/kth-largest-element-in-a-stream/))

Same shape as Beat 1, now maintained incrementally: `Add(val)` returns the `k`th largest across every value ever added, including the initial seed array. `priority-queue.md`'s own guidance is explicit about the direction: keep a **min-heap of size `k`**, not a max-heap of everything, because the root of a bounded min-heap of the top-`k` values *is* the `k`th largest by construction, in `O(log k)` per call instead of `O(n log n)` per query.

**Attempt 1 — once the heap holds a root, compare every new value against it.** The steady-state rule ("push it if it beats the current worst-of-the-top-k") is genuinely correct once the heap has `k` elements. It's tempting to apply that one rule uniformly from the very first call, since the code is already right for the case that matters most (a long-running stream).

```go
// WRONG: compares against the root on every call, without checking the heap has reached size k yet
func (kt *KthLargest) Add(val int) int {
	if val > (*kt.heap)[0] {
		heap.Push(kt.heap, val)
		if kt.heap.Len() > kt.k {
			heap.Pop(kt.heap)
		}
	}
	return (*kt.heap)[0]
}
```

**Failure mode 1 — it panics before the heap has ever seen `k` elements.** LeetCode 703 permits an empty initial `nums` (the guarantee is only that at least `k` elements exist *by the time* `Add` is asked to answer, not that the constructor seeds `k` of them). With `nums = []`, `k = 2`, the very first call `Add(5)` evaluates `(*kt.heap)[0]` against an empty slice — index out of range, before any comparison logic even runs.

**Failure mode 2 — where it doesn't panic, it silently rejects values the heap hasn't earned the right to judge yet.** With `nums = [3]`, `k = 2` (heap seeded with one element, `[3]`), call `Add(1)`: `1 > (*kt.heap)[0]` is `1 > 3`, false, so the push is skipped entirely; the function returns `3`.

**Verified failure:** the true 2nd largest of `{3, 1}` (the two values ever added) is `1` — the smaller of the only two values that exist, since with exactly `k=2` values seen, the 2nd largest is the minimum of those two. The wrong code returns `3`. The heap was never given the chance to grow to size `k` in the first place, because a value below an *incomplete* heap's root was treated as disqualified rather than as a value the still-filling heap simply hasn't accepted yet.

**Why it fails:** the root of a min-heap of size `< k` is not "the worst of the top-`k`" — it's just "the smallest value seen so far," a fact that says nothing about whether an incoming value belongs in the final top-`k`. Comparing against it during the filling phase answers a question that hasn't become meaningful yet, and — as failure mode 1 shows — sometimes there is no root at all to compare against.

**What survives: gate the comparison on `Len() < k`, splitting the filling phase from the comparing phase explicitly.**

```go
func (kt *KthLargest) Add(val int) int {
	if kt.heap.Len() < kt.k {
		heap.Push(kt.heap, val)
	} else if val > (*kt.heap)[0] {
		heap.Pop(kt.heap)
		heap.Push(kt.heap, val)
	}
	return (*kt.heap)[0]
}
```

Re-run the two counterexamples: `nums=[]`, `k=2`, `Add(5)` — `Len()(0) < 2`, unconditional push, no index access on an empty slice, no panic. `nums=[3]`, `k=2`, `Add(1)` — `Len()(1) < 2`, unconditional push, heap becomes `{1,3}`, root `1` — matches the true answer.

**Stress-test against LeetCode 703's own worked example** (`nums=[4,5,8,2]`, `k=3`, seeded via repeated calls to the fixed `Add`): construction pushes `4, 5, 8` (filling phase, `Len < 3` each time), then `2` arrives with `Len()==3`, `2 > root(4)` false, rejected — heap stays `{4,5,8}`, root `4`. Then `Add(3)`: `3 > 4` false, root stays `4` — matches LeetCode's own expected output. `Add(5)`: `5 > 4`, pop `4`/push `5` → `{5,5,8}`, root `5` — matches. `Add(10)`: `10 > 5`, pop `5`/push `10` → `{5,8,10}`, root `5` — matches. `Add(9)`: `9 > 5`, pop `5`/push `9` → `{8,9,10}`, root `8` — matches. `Add(4)`: `4 > 8` false, root stays `8` — matches. Every one of the six calls agrees with LeetCode's published example output.

**Patterns surfaced:** new — `pitfall-patterns.md` P28. A "keep the best `k`" structure seeded incrementally has two distinct phases — filling to capacity, then steady-state comparison against the current worst-of-the-top-`k` — and the two need different rules. A single uniform comparison branch, applied from call one, is the tell that the phases were never separated.

---

## Beat 3 — A Two-Heap Partition Is A Value Invariant, Not A Size Invariant

### Find Median from Data Stream ([LeetCode 295](https://leetcode.com/problems/find-median-from-data-stream/))

`priority-queue.md`'s "One Heap To Two Heaps" variation splits the stream into `lo` (a max-heap holding the lower half) and `hi` (a min-heap holding the upper half), with two invariants stated side by side: `lo.root <= hi.root`, **and** `len(lo) == len(hi)` or `len(lo) == len(hi)+1`. Only one of those two invariants is about size.

**Attempt 1 — route each new value to whichever heap is currently smaller, and stop there.** Keeping the two heaps close in size is the part of the invariant that's easy to see and easy to enforce with a single comparison. It's tempting to read "keep them balanced" as the whole job.

```go
// WRONG: routes by current heap size only, never checks the new value against
// the existing lo/hi boundary
func (mf *MedianFinder) AddNum(num int) {
	if mf.lo.Len() <= mf.hi.Len() {
		heap.Push(&mf.lo, num) // max-heap, lower half
	} else {
		heap.Push(&mf.hi, num) // min-heap, upper half
	}
}
```

Trace the stream `1, 2, 10`:

- `AddNum(1)`: `lo.Len()(0) <= hi.Len()(0)` → push `lo`. `lo = {1}`, `hi = {}`.
- `AddNum(2)`: `lo.Len()(1) <= hi.Len()(0)`? False → push `hi`. `lo = {1}`, `hi = {2}`. Median so far (sizes equal): `(1+2)/2 = 1.5` — correct for `{1,2}`, purely by luck of `1 <= 2` already holding.
- `AddNum(10)`: `lo.Len()(1) <= hi.Len()(1)`? True (tie breaks toward `lo`) → push `lo`. `lo` (max-heap) now holds `{1,10}`, root `10`. `hi = {2}`.

Sizes: `lo=2`, `hi=1` — balanced within the stated size invariant (`lo` is exactly one bigger). Median is read as `lo.root = 10`.

**Verified failure:** the true median of `{1,2,10}`, sorted `[1,2,10]`, is the middle element, `2`. The wrong code reports `10`. The size invariant held throughout every step — and the answer is still wrong, because `10` (the largest of the three values) was routed into `lo`, the heap that's supposed to hold only the *lower* half, purely because `lo` happened to be the smaller heap at that moment.

**Why it fails:** size balance and value partition are two separate invariants that a size-only routing rule can only ever satisfy one of. Nothing in "this heap currently has fewer elements" says anything about whether an incoming value is actually small enough to belong there. Once a value like `10` is inside `lo`, it becomes `lo`'s root (a max-heap always surfaces its largest member), and every median read after that point uses a value that violates `lo.root <= hi.root` on its face (`10 <= 2` is false) without the code ever checking it.

**What survives: `priority-queue.md`'s actual protocol** — push into `lo` unconditionally first, then run an explicit cross-heap check before the size rebalance:

```go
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
```

Re-run `1, 2, 10`:

- `AddNum(1)`: push `lo` → `lo={1}`. `hi.Len()>0`? No, skip cross-check. Size checks: no-ops. State: `lo={1}`, `hi={}`.
- `AddNum(2)`: push `lo` → `lo={1,2}`, root `2`. `hi.Len()>0`? No (still `0`), skip cross-check. `lo.Len()(2) > hi.Len()+1(1)`? True → move `lo`'s root to `hi`: pop `2` from `lo`, push to `hi`. `lo={1}`, `hi={2}`. `hi.Len()(1) > lo.Len()(1)`? False. State: `lo={1}` (root `1`), `hi={2}` (root `2`).
- `AddNum(10)`: push `lo` → `lo={1,10}`, root `10`. `hi.Len()>0`? Yes. `lo[0](10) > hi[0](2)`? True → cross-swap: pop `10` from `lo`, push to `hi`. `lo={1}`, `hi={2,10}`, root `2`. `lo.Len()(1) > hi.Len()+1(3)`? No. `hi.Len()(2) > lo.Len()(1)`? True → move `hi`'s root to `lo`: pop `2` from `hi`, push to `lo`. `lo={1,2}` (root `2`), `hi={10}`.

Final: `lo={1,2}`, `hi={10}` — sizes `2` and `1`, `lo` bigger by one, median `= lo.root = 2`. Matches the true median of `{1,2,10}`.

**Patterns surfaced:** new — `pitfall-patterns.md` P29. Rebalancing a split structure's *sizes* is not the same as maintaining its *value* invariant across the split. A routing or rebalancing rule that only ever asks "which side is smaller" can hold a size invariant perfectly while silently violating a cross-structure ordering invariant the size check never looks at.

---

## 4. Interview Script: The Fork Checklist

State these out loud before writing heap code, for this problem or any that resembles it:

```text
1. Which extreme does the root need to prove — smallest (min-heap) or largest (max-heap)?
   For "keep the k largest," the root should be the smallest of the kept set — a min-heap
   of size k — because the root is the first thing evicted once a bigger value arrives.
   Naming this backwards is a comparator flip that compiles and runs, and is silently wrong.
2. If implementing container/heap.Interface by hand: does Pop touch anything other than the
   *last* element of the slice? The package's exported Pop already swapped the true extreme
   there and sifted the new root into place before ever calling the user's method — Pop's
   only job is to remove exactly that element. Touching index 0 (or any other index) returns
   the wrong value and leaves the array a heap in name only.
3. For a "keep the best k, seeded incrementally" structure: is there a separate rule for
   "the structure hasn't reached size k yet" versus "the structure is full and comparing a
   new arrival against the current worst-of-the-top-k"? A single uniform comparison branch
   run from call one either rejects values that deserved to be in the final answer, or
   indexes a root that doesn't exist yet.
4. If splitting one structure into two heaps that jointly represent a partition (a lower half
   and an upper half, a "before" and an "after"): after every insert and every rebalance,
   does the value invariant across the split (lo.root <= hi.root, or whatever the equivalent
   ordering is) actually get checked — or does the code only ever check that the two sides
   stayed close in *size*? Size balance and value partition are independent properties, and
   a routing rule based purely on current sizes can hold one while silently breaking the other.
```

Every line above maps to one beat in this note. Lines 2, 3, and 4 name failure shapes general enough that they've been promoted to `pitfall-patterns.md` as new entries (P27, P28, P29) — none of the three collapse into a shape the earlier notes had already named, because none of the earlier notes' pitfalls live inside a library's own removal contract, a two-phase incremental structure, or a size-vs-value split invariant.

---

## Cross-Beat Observation: The Compiler Cannot Check Any Of This

None of the three bugs above are type errors, and none of them are "the algorithm is conceptually wrong." A `MinHeap` that implements `Pop` by slicing off index `0` still satisfies `heap.Interface` — Go's type system has nothing to say about *which* element a method returns, only that it returns an `any`. A `KthLargest.Add` that indexes the root before checking `Len()` runs correctly for every call after the first `k`, which is most of a long stream's calls, so a shallow test pass can miss it entirely. A `MedianFinder.AddNum` that routes by size can hold its size invariant forever while quietly breaking its value invariant on the very first value that arrives out of order. Every one of these bugs is a place where a heap's correctness depends on code the compiler cannot verify for you — an interface method's exact behavior, a phase boundary an early return doesn't announce, a second invariant a size check doesn't happen to look at — which is exactly why each one survives long enough to be worth dissecting by hand instead of trusting on sight.
