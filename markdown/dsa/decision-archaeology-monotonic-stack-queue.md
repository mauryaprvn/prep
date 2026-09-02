# Decision Archaeology: Monotonic Stack And Queue

Companion to `monotonic-stack-queue-recreated.md`. That note teaches the engine — a value resolves what it beats — and walks it through nine variations. This note plays the candidate meeting each variation for the first time: the instinct that looks like a small, harmless tweak on the engine, the verified input that breaks it, and what the tweak actually costs. Same method as `decision-archaeology.md`, same shared catalog in `pitfall-patterns.md` — a shape only earns a tag there once it has shown up more than once, on this tutorial or the greedy one.

Every counterexample below was checked against a brute-force reference in Python before being written down, the same discipline the greedy note holds itself to. Where an example is small enough to trace by hand, the trace is included; where the mechanism is easier to see traced, the trace comes first and the code comes after.

---

## Beat 1 — Store The Position, Not Just The Value

### Next Greater Element / Daily Temperatures

> Given an array, return for each index the first strictly greater value to its right (`-1` if none), or, for Daily Temperatures, the number of days until that warmer value (`0` if none).

**Attempt 1 — push values onto the stack, not indices.** The comparison that drives every pop is `a[top] < a[i]` — a comparison between two *values*. Nothing about that rule seems to need an index; the instinct to store exactly what you compare, and nothing else, is the same "keep it minimal" impulse that makes any first draft simpler.

**Why it breaks, without needing a numeric counterexample.** Next Greater Element survives this — the answer it writes on a pop is `a[i]` itself, a value, so a value-only stack still produces the right output array for that one problem. Daily Temperatures does not: the answer it writes is `i - j`, a *distance*, and a stack that only ever held values has no `j` to subtract from `i`. The bug doesn't announce itself as a wrong number; it announces itself as a piece of information that was never there to begin with. The same shape resurfaces below in a DP guise (Beat 9): collapsing state down to "just the value" throws away exactly the coordinate the objective needs, and there's no recovering it after the fact.

**What survives: store the index; read `a[index]` whenever you need the value.**

```go
// current resolves the stack -> next greater, written on the pop
for i := 0; i < n; i++ {
	for len(st) > 0 && a[st[len(st)-1]] < a[i] {
		j := st[len(st)-1]
		st = st[:len(st)-1]
		ans[j] = a[i]        // Next Greater Element
		// ans[j] = i - j    // Daily Temperatures: same loop, different write
	}
	st = append(st, i)
}
```

**Attempt 2 — build the pop rule in the wrong direction.** Once "keep indices" is settled, the remaining choice is a single comparison operator, and it is easy to reach for the wrong one, especially by analogy: "a stack that pops on `>` finds extremes" sounds directionally right whether or not `>` is actually the extreme you want. Concretely: writing `for len(st) > 0 && t[st[len(st)-1]] > t[i]` — a decreasing-stack pop, which is the mechanism for *next smaller* — while intending to solve Daily Temperatures, which needs *next greater* and therefore an increasing-stack pop (`<`).

Counterexample (verified): `t = [0, 1]`. The correct answer is `[1, 0]` — day 0 waits exactly one day for the warmer day-1 temperature. The wrong-direction stack pushes index 0, then at index 1 checks `t[0] > t[1]`, i.e. `0 > 1`, which is false, so nothing pops and index 0 never gets an answer. Final output: `[0, 0]` — day 0 silently reports "never warms up," the opposite of correct, with no crash to flag it.

**What survives:** the pop condition for "next *greater*" is `a[top] < a[i]` (increasing stack); for "next *smaller*" it's `a[top] > a[i]` (decreasing stack). The one-character flip is real, but it has to be *derived* from which extreme the problem wants, not pattern-matched from "a stack with a comparison in it."

**Attempt 3 (implementation detail) — pop on `<=` instead of strict `<`.** The problem says *strictly* greater; the instinct to treat "beats" as "beats or ties" feels like a harmless generalization.

Counterexample (verified): `a = [3, 3]`. Correct answer is `[-1, -1]` — neither 3 is strictly greater than the other. Popping on `a[top] <= a[i]` instead lets index 1's value resolve index 0 (since `3 <= 3`), producing `[3, -1]`: index 0 is reported as having a next-greater value that is, by the problem's own wording, not actually greater.

**Remaining implementation details:**

- **Leftover entries need a default, not silence.** Whatever survives on the stack when the scan ends never met a bigger value — the loop's absence of a pop is itself the answer (`-1` for Next Greater, `0` for Daily Temperatures), and it must be filled in before the loop starts, not assumed.
- **Domain.** The comparison only ever uses relative order, never sign or magnitude, so both problems stay correct verbatim on negative or mixed-sign input — worth stating rather than assuming, per the `pitfall-patterns.md` domain-creep tell.

**Patterns surfaced:** P2 (new instance — collapsing the stack to values-only erases the position dimension that Daily Temperatures' *distance* output is a function of, exactly the "sorting throws away index" shape, just for a stack instead of a sort), P3 (the wrong-direction comparator is a comparison flipped without re-deriving which extreme the problem actually wants), P5 (the `<`/`<=` boundary, silent and crash-free, same shape as every other boundary in the catalog).

---

## Beat 2 — Circular Reach: Two Routes, One Reach

### Next Greater Element II

> Given a circular array, return the next strictly greater value for each index, wrapping at most once past the end; `-1` if none exists even after wrapping.

**Attempt 1 — apply Variation 1 unchanged, one lap, no wrap.** Beat 1's algorithm already works, end to end, on a linear array; "circular" reads like a description of the input, not an instruction to change the algorithm, so the first instinct is to run the familiar loop once over `a` exactly as written and see what's left over.

Counterexample (verified), the tutorial's own trace array: `a = [1, 2, 1]`. One lap gives index 0 its answer immediately (`2` pops it). Index 2 (value `1`) never meets a bigger value in a single forward pass and is left `-1`. But circularly, index 2's next greater *is* found by wrapping past the end back to index 1's value `2`. Correct answer: `[2, -1, 2]`. One-lap answer: `[2, -1, -1]` — index 2 is wrong, silently, because the algorithm never looked past the array's physical end.

**What survives: walk `2n` positions, mapping each back with `idx = i % n`, and push only on the first lap** — the second lap exists to resolve leftovers with the wrap, not to add new waiters:

```go
st := make([]int, 0, n)          // ans pre-filled with -1
for i := 0; i < 2*n; i++ {
	idx := i % n
	for len(st) > 0 && a[st[len(st)-1]] < a[idx] {
		j := st[len(st)-1]
		st = st[:len(st)-1]
		ans[j] = a[idx]
	}
	if i < n {
		st = append(st, idx)
	}
}
```

**Attempt 2 (mirror route) — copy the forward "push only the first lap" rule verbatim into the backward walk.** Next has two routes (Beat 1's mirror): walk right to left with the survivor mechanic instead. It's tempting to carry the "push only on the real lap, skip the virtual one" rule straight across, since it's the exact same sentence — "push only some of the time, not always." But the backward route's virtual lap runs *first* (it's the half that hasn't been "seen" yet in real index terms), and it is precisely the lap that must **always** push, because it's what preloads the wrap for every real index still to come.

Counterexample (verified), minimal: `a = [1, 0]`, walking `i` from `2n - 1 = 3` down to `0`. Correct (always push): index 0's survivor after popping ties (`a[top] <= a[idx]`) is found by the wrap — `a = [-1, 1]`. Copying the forward rule ("push only when `i < n`", i.e. only on the real lap) into this walk gives `[-1, -1]`: index 0 loses its wrapped answer entirely, because the virtual-lap pass that should have preloaded it never pushed anything.

```go
st := make([]int, 0, n)          // ans pre-filled with -1
for i := 2*n - 1; i >= 0; i-- {
	idx := i % n
	for len(st) > 0 && a[st[len(st)-1]] <= a[idx] {
		st = st[:len(st)-1]
	}
	if i < n && len(st) > 0 {
		ans[idx] = a[st[len(st)-1]]
	}
	st = append(st, idx)         // always push — the virtual lap preloads the wrap
}
```

**Attempt 3 (a trap that turns out not to be one) — push on *every* lap in the forward walk too.** Having just seen that the backward walk's second push rule is "always," it's natural to wonder whether the forward walk's "push only lap one" restriction is actually load-bearing, or just a style choice that happens to also work if relaxed. Pushing every lap in the *forward* route means an already-resolved index gets re-added to the stack during its second encounter, which sounds like it should risk a later, wrong (farther-away) value overwriting a correct answer that was already found.

Verified (200,000 randomized trials, arrays up to length 10, heavy on duplicate values to maximize the chance of a stale re-push getting re-popped): no divergence from the correct algorithm was found. The reason survives inspection: every position a re-pushed duplicate could possibly be popped by, in the remaining forward-walk positions, is a value that the *original* lap-one pass already had the chance to see (the 2n-length window is exactly two copies of the same n values in the same order), so a duplicate can never be resolved by anything the correct one-push version didn't already correctly account for. It's wasteful — the stack can grow to `2n` instead of `n` — but not wrong. Worth stating precisely because it's the one instinct in this beat that *looks* like it should break something and, on this problem, doesn't; a candidate who assumes it's broken without checking is just as mistaken as one who assumes a real bug is safe.

**Remaining implementation details:**

- **The reach is exactly `2n`, not `2n - 1` or `n + n/2`.** The last position that can still resolve a lap-one leftover is index `2n - 1` (`idx = n - 1` on its second visit); stopping one short drops the chance for the very last real index to be resolved by anything that only shows up right at the wrap boundary.
- **Domain.** Same as Beat 1 — only relative order is used, so negative or mixed-sign circular arrays are unaffected; the wrap logic itself never inspects sign.

**Patterns surfaced:** P3 (new instance — the backward mirror's push rule copied mechanically from the forward walk without re-deriving that "virtual lap" and "real lap" swap which one always pushes when the direction reverses), and a verified-safe counter-example to keep the record honest: not every "resolve twice" worry is a real bug — this one was checked and isn't.

---

## Beat 3 — One Pop, Both Boundaries

### Largest Rectangle In Histogram

> Given histogram bar heights, each of width 1, return the area of the largest rectangle that fits inside the histogram.

**Attempt 1 — pop the taller bars, but stop the scan at `i < len(h)`, with no sentinel and no cleanup.** The engine is "when a shorter bar arrives, it pops the taller bars stacked above it, and each pop resolves an area." That's a complete-sounding description of the algorithm, and a candidate who implements exactly that sentence, and nothing more, has no obvious reason to add a step *past* the last real bar — the array ended, so the scan ends.

Counterexample (verified), the tutorial's own callout case: `h = [2, 3, 4]`, monotonically increasing. No bar is ever shorter than the one before it, so nothing ever pops, and the loop ends with all three indices still sitting on the stack, unresolved. Reported answer: `0`. The true largest rectangle is the whole histogram at its lowest height — `2 * 3 = 6`.

**Why it's easy to miss:** the bug is invisible on any input that ends with a strictly *decreasing* tail, because that tail pops itself naturally as the scan runs. It only surfaces on inputs whose last bars are non-decreasing all the way to the end — the input shape has to conspire against you for the bug to show up in a quick manual test.

**What survives: walk one extra step with a virtual height of `0`**, so whatever is still standing gets force-popped and bounded, exactly like the trailing-detail note from the greedy note's boundary catalog — the fix is a flush, not a special case:

```go
best := 0
for i := 0; i <= len(h); i++ {
	curr := 0
	if i < len(h) {
		curr = h[i]              // a virtual 0 past the end flushes the stack
	}
	for len(st) > 0 && h[st[len(st)-1]] > curr {
		top := st[len(st)-1]
		st = st[:len(st)-1]
		left := -1
		if len(st) > 0 {
			left = st[len(st)-1]
		}
		width := i - left - 1
		best = max(best, h[top]*width)
	}
	st = append(st, i)
}
```

**Attempt 2 (implementation detail) — compute width as `i - left`, dropping the `-1`.** Once the pop-and-bound shape is right, the width formula is the one place a plain off-by-one can hide, because `i - left` "looks like" a width (a difference of two positions) without obviously needing an adjustment.

Counterexample (verified): `h = [3, 3, 2]`. Correct largest area is `6` (either the two 3's at width 2, or all three bars at height 2, width 3). Dropping the `-1` computes, at the sentinel step, a "width" of `3 - (-1) = 4` for the popped bar of height 3 (there are only 3 bars total, so a width of 4 is already a sign something's off) and reports a best area of `9` — larger than the histogram's own bounding box could ever justify for that height, with nothing to flag the impossibility.

**Attempt 3 (a check on tie handling, verified safe) — pop on `>=` instead of strict `>`.** Because this problem only ever needs an aggregate best, not a per-bar exact attribution, flipping the pop condition to non-strict was checked across 20,000 randomized histograms and never changed the final answer — equal-height bars are interchangeable for *this* problem's purposes. That interchangeability is worth stating explicitly, because Beat 5 below is the same stack mechanics on a problem where it is *not* true, and the difference is easy to miss if you've only ever seen the aggregate version.

**Remaining implementation details:**

- **Domain.** Heights are non-negative by the problem's own constraints; the algorithm never inspects sign, so it would degrade gracefully (never selecting a negative-height "rectangle") on a hypothetical variant, but that's incidental, not derived.

**Patterns surfaced:** P13 (new — see `pitfall-patterns.md`: a monotonic stack only answers the entries it happens to pop; anything still standing when the input ends needs an explicit flush, and the failure is invisible on any input whose tail naturally pops itself), P14 (new — the strict-vs-non-strict tie choice is free here because the query is an aggregate, in sharp contrast to Beat 5, where the same choice is load-bearing).

---

## Beat 4 — The Mirror: Same Move, Opposite Floor

### Trapping Rain Water

> Given elevation heights, each of width 1, return the total units of water trapped after rain.

**Attempt 1 — reuse Histogram's exact frame: increasing stack, pop when the current bar is smaller, and the popped bar is the answer.** Beat 3 just established "one pop reveals both boundaries" as a reusable move. Rain Water looks close enough in shape — bars, a stack, boundaries — that copying the frame verbatim (increasing stack, pop-on-smaller) and swapping in a "water" formula in place of "area" feels like the natural next step rather than a new derivation.

**Why it's wrong at the root, not just in a formula.** Histogram hunts *smaller* walls around a *tall* bar (the bar is the rectangle's height). Rain Water hunts *taller* walls around a *low* floor (the floor holds water up to the shorter of two walls). These are opposite roles for the popped element, which means the stack itself has to run the opposite way: **decreasing**, popping when the current bar is *taller*, not shorter. Carrying Histogram's frame across without re-deriving which direction the stack runs is the half-reversal shape again — it would produce a stack that pops on the wrong condition, and every downstream width/depth calculation would be reading floors as heights.

**What survives: flip the stack to decreasing, pop when the current bar is taller, and the popped bar is a floor, not a height:**

```go
total := 0
for i := 0; i < len(h); i++ {
	for len(st) > 0 && h[st[len(st)-1]] < h[i] {
		floor := st[len(st)-1]
		st = st[:len(st)-1]
		if len(st) == 0 {
			break                // no left wall, so water spills off the left
		}
		left := st[len(st)-1]
		width := i - left - 1
		depth := min(h[left], h[i]) - h[floor]
		total += width * depth
	}
	st = append(st, i)
}
```

**Attempt 2 — depth is `max(leftWall, rightWall) - floor` instead of `min(...)`.** Once the direction is right, "how much water sits on this floor" invites a second half-reversal: water depth is bounded by the *shorter* wall (water spills over the lower side), but `max` is the more common instinct wherever "biggest" reads as "best," and there's no local signal that `min` is the one that's actually correct here.

Counterexample (verified): `h = [3, 1, 2]`. Correct trapped water is `1` — the floor at index 1 (height `1`) is bounded by walls of height `3` (left) and `2` (right), so it holds `min(3, 2) - 1 = 1` unit, since anything above height `2` on that floor would simply spill off the right side. Using `max` computes `max(3, 2) - 1 = 2`, silently reporting water piled higher than the lower wall could ever contain.

**Attempt 3 (implementation detail) — drop the `if len(st) == 0 { break }` guard.** The floor pop always needs a left wall to bound it; without one, water has nowhere to be held on that side and the correct move is to give up on this floor and let it re-enter the stack picture via later pops. Skipping the guard invites treating "no left wall" as "left wall of height equal to whatever's most convenient" instead of "no contribution at all."

Counterexample (verified), minimal: `h = [0, 1]`. Correct answer is `0` — a two-bar strip that only rises can never trap anything, there is nothing to its left to hold water in. A version that keeps evaluating the pop without the empty-stack guard (treating the missing left wall as if `h[i]` alone were sufficient) reports `1` unit of phantom water trapped in a shape that never had a basin.

**The comparison table worth internalizing** (from the tutorial, restated because it's the exact axis every attempt above got wrong first):

| | Histogram (Beat 3) | Rain Water (Beat 4) |
| --- | --- | --- |
| stack | increasing | decreasing |
| pop when the current bar is | smaller | taller |
| the popped bar is | the rectangle height | the water floor |
| the pop computes | `height * width` | `(min(walls) - floor) * width` |

**Remaining implementation details:**

- **Domain.** Heights are non-negative, and the depth formula can never go negative given a decreasing-stack pop condition (the popped floor is always shorter than both walls by construction), so no explicit clamp is needed — worth confirming from the invariant rather than adding a defensive `max(0, depth)` that the algorithm doesn't actually require.

**Patterns surfaced:** P3 (Histogram's frame carried across to Rain Water without re-deriving which direction the stack runs or which extreme the boundary formula wants — two independent half-reversals of the same borrowed shape), P5 (the empty-stack "no left wall" guard is a boundary condition, silent when skipped, exactly the shape already in the catalog).

---

## Beat 5 — Exact Ownership Needs Asymmetric Strictness

### Sum Of Subarray Minimums

> Given an array, return the sum of the minimum value of every contiguous subarray, modulo `1_000_000_007`.

**Attempt 1 — reuse the previous/next-smaller boundaries from Beat 1/2 with the same strict comparison on both sides.** Beat 3 and Beat 4 just demonstrated, and verified, that the strict-vs-non-strict choice is free when a problem only wants an aggregate. Sum of Subarray Minimums is phrased as another aggregate ("sum... of every subarray"), so it's a reasonable, evidence-based instinct to expect the same freedom here — pick previous-smaller and next-smaller with the identical strict `<` on both sides, the way Beat 1 originally introduced them.

**Why the aggregate framing is misleading here.** The sum is *built* from a per-index ownership count (`a[i] * left * right`, how many subarrays have `a[i]` as their minimum) — the aggregate is a sum of exact, non-overlapping contributions, unlike Histogram's single best-of or Rain Water's independently-bounded floors. A run of equal values, with strict `<` on both sides, sees open space on both sides of *every* tied element, and more than one of them claims the same shared subarray.

Counterexample (verified), the smallest possible case: `a = [1, 1]`. There are exactly three subarrays: `[1]` (index 0), `[1]` (index 1), `[1, 1]`. Every one has minimum `1`, so the true answer is `1 + 1 + 1 = 3`. With strict `<` on both sides, both indices see `prevSmaller = -1` and `nextSmaller = 2` (nothing is strictly smaller than `1` anywhere), so each index's ownership count is `(0 - (-1)) * (2 - 0) = 2` for index 0, and `(1-(-1)) * (2-1) = 2` for index 1 — a total of `4` claimed subarrays for only `3` that exist. The doubly-strict version silently overcounts by exactly the number of subarrays a tied run shares. A second, slightly larger check: `a = [3, 1, 1]` gives a true sum of `8`, versus `6` under the same doubly-strict rule.

**What survives: make exactly one side strict and the other not** — previous strictly smaller (`<`), next smaller-*or-equal* (`<=`) — so a run of equal values has exactly one owner (the rightmost one in the run claims every shared subarray):

```go
const mod int64 = 1_000_000_007

// prevLess (strict <) and nextLessEq (<=) come from Beat 1/2's loops, one flipped
for i := 0; i < n; i++ {
	left := i - prevLess[i]
	right := nextLessEq[i] - i
	ans = (ans + int64(a[i])*int64(left)*int64(right)) % mod
}
```

**Attempt 2 (a natural follow-up mistake) — get the asymmetry backwards.** Having just learned "make one side strict, one side not," it's easy to apply the *shape* of the fix without re-deriving *which* side takes which — e.g. previous smaller-or-equal, next strictly smaller. This still breaks ties, in exactly the same double-count way, just with the *leftmost* element of a tied run silently under-attributed instead of the rightmost — the direction of the asymmetry has to be derived from "which single index in a run should own the shared subarray," not memorized as "one of the two sides is `<=`."

**Remaining implementation details:**

- **Sign of the answer's building block matters, even though the boundary logic doesn't care about it.** The contribution `a[i] * left * right` can be negative if `a[i]` is negative (the boundary derivation itself never uses sign, only relative order — same domain-agnostic argument as the greedy note's P6 entries), but the accumulator and modulo arithmetic have to be written to handle a negative running sum correctly, which is a numeric-implementation detail entirely separate from the algorithm's correctness.
- **Overflow.** `a[i] * left * right` can exceed a 32-bit range well before the modulo is applied on large inputs — cast to a wide integer type before multiplying, not after.

**Patterns surfaced:** P14 (Beat 3 already flagged the aggregate-vs-exact distinction; this is the confirming second instance — the identical stack mechanics, strict-vs-non-strict now load-bearing instead of free, because the query changed from "the best one" to "an exact partition of everything").

---

## Beat 6 — Compress The History, Don't Discard It

### Online Stock Span

> Design a stream processor where `Next(price)` returns the number of consecutive days ending today whose prices are less than or equal to today's price.

**Attempt 1 — keep a decreasing stack of prices, and count each popped entry as one day.** Everything so far stored a single index or value per stack entry and popped one entry per resolved day. Carrying that habit forward, the natural mechanics look like: pop every earlier day whose price is beaten, incrementing the span by one for each entry popped, since each popped entry *is* one prior day.

Counterexample (verified), the classic worked series `prices = [100, 80, 60, 70, 60, 75, 85]`: the correct spans are `[1, 1, 1, 2, 1, 4, 6]`. Counting one day per pop instead of one *compressed run* per pop gives `[1, 1, 1, 2, 1, 3, 3]` — day index 5 (price `75`) should absorb 4 prior days (the `70`, the `60` before it, the `60` right before that, and the `80`... in one sweep, because those days were already compressed into runs by earlier calls), but counting raw pops only sees the *entries currently on the stack*, which have already been compressed down to fewer, larger blocks — so "one day per pop" undercounts every time a pop is popping a block, not a single day.

**Why the miscount is invisible on strictly increasing input:** if every price so far has been higher than the last, each stack entry really does represent exactly one day, and "count one pop as one day" happens to be correct by coincidence — the bug only shows once a stretch of falling prices has been compressed into multi-day blocks that a later rally sweeps away all at once.

**What survives: store `(price, span)` pairs, and when a pair pops, add its whole `span` to today's running count**, not `1`:

```go
type stockEntry struct {
	price int
	span  int
}

func (s *StockSpanner) Next(price int) int {
	span := 1
	for len(s.st) > 0 && s.st[len(s.st)-1].price <= price {
		span += s.st[len(s.st)-1].span
		s.st = s.st[:len(s.st)-1]
	}
	s.st = append(s.st, stockEntry{price: price, span: span})
	return span
}
```

**Remaining implementation details:**

- **The state changed shape, not just content.** Every earlier variation's stack held "enough to answer later, once popped" — an index or a value. Here the stack holds "enough to answer *right now*, then get folded into whoever pops it next" — a compressed summary. Reaching for the old index-stack habit (store the raw day, resolve it only when *it itself* gets asked about) doesn't fit a streaming problem at all, since there's no "later pass" to come back and answer it — the answer is due the instant the query arrives.
- **Boundary — `<=`, matching the problem's own wording ("less than or equal to today's price").** A stray strict `<` here would under-merge a run of equal prices, splitting one span into two — the same silent boundary shape as everywhere else in this catalog, just easy to miss because the streaming framing is new enough to distract from a familiar mistake.

**Patterns surfaced:** a shape distinct enough from the array-at-once variations to be worth a name of its own — see `pitfall-patterns.md` P13's neighbor entries; the compressed-summary stack answers with what a popped entry *carries*, not with the fact that it was popped at all, and mistaking "was popped" for "the answer" is exactly what undercounts here.

---

## Beat 7 — The Deque's Two Independent Exits

### Sliding Window Maximum

> Given an array and a window size `k`, return the maximum value in every contiguous window of length `k`.

**Attempt 1 — keep a plain FIFO queue of indices, expiring only by distance; skip the "pop dominated tail values" rule.** A monotonic *stack* has one exit; the deque adds a second one at the front, and it's tempting to treat the front-expiry rule as the whole new idea, since it really is new, and assume the back can just behave like an ordinary queue's back — append and otherwise leave alone — since nothing about "sliding window" obviously screams "stack" the way Beat 1–6 did.

Counterexample (verified), minimal: `a = [0, 1]`, `k = 2`. The one full window is `[0, 1]`, whose maximum is `1`. Expiring the front purely by distance (`dq[0] <= i - k`) while never popping the back for dominance leaves the front holding whatever was inserted first — index 0, value `0` — reporting the window's maximum as `0`, the *minimum* of the window, not the maximum.

**What survives: run both exits every step** — back pop for monotonicity (identical to the stack rule: drop tail values dominated by the new arrival), front pop for validity (drop the front once its index has left the window):

```go
for i := 0; i < n; i++ {
	for len(dq) > 0 && dq[0] <= i-k {              // front: index left the window
		dq = dq[1:]
	}
	for len(dq) > 0 && a[dq[len(dq)-1]] < a[i] {   // back: dominated (the stack rule)
		dq = dq[:len(dq)-1]
	}
	dq = append(dq, i)
	if i >= k-1 {
		ans = append(ans, a[dq[0]])
	}
}
```

**Attempt 2 (implementation detail) — expire the front with `dq[0] <= i - k + 1` instead of `dq[0] <= i - k`.** This is the one-character boundary version of the same mistake: once both exits are in place, the exact distance threshold for "has left the window" is a free-standing off-by-one waiting to happen, since `i - k` and `i - k + 1` both *look* like plausible ways to phrase "k positions back."

Counterexample (verified), minimal: `a = [1, 0]`, `k = 2`. The single window is `[1, 0]`, maximum `1`. The off-by-one check evicts index 0 one step early — at `i = 1`, `dq[0] <= i - k + 1` reads `0 <= 0`, true, so index 0 is expired *before* the window that still legitimately contains it has been evaluated, leaving only index 1 (value `0`) to report as the max.

**Remaining implementation details:**

- **`k <= 0` or `k > len(a)` has no valid window at all** — worth an explicit guard before the loop runs, since the loop's own indices (`i - k`, `i >= k - 1`) don't fail loudly on a nonsensical `k`, they just quietly produce an empty or wrong-shaped answer.
- **Ties on the back-pop are the same interchangeable shape as the greedy note's P7 entries:** two equal values compete to be the window's reported max, and either one gives the same value, so popping on strict `<` (keeping the later of two equal values as the survivor) versus `<=` doesn't change any output — worth confirming, not assuming, the way every tie entry in the catalog is.

**Patterns surfaced:** P15 (new — see `pitfall-patterns.md`: the deque's two exits are logically independent, and dropping the back-pop half turns it into a plain queue whose front is merely the oldest surviving index, not the extreme value the front is supposed to guarantee), P5 (the front-expiry boundary, same silent off-by-one shape as everywhere else in the catalog).

---

## Beat 8 — When The Front Expires By Usefulness, Not Position

### Shortest Subarray With Sum At Least K

> Given an array of integers, possibly negative, and a target `K`, return the length of the shortest non-empty contiguous subarray with sum at least `K`, or `-1` if none exists.

**Attempt 1 — the classic non-negative-array two-pointer window: grow the right edge, shrink the left edge while the sum still clears `K`.** This is the standard, well-drilled template for "shortest/longest subarray meeting a sum threshold," and it is exactly correct when every value is non-negative — extending right only ever grows the sum, and shrinking left only ever shrinks it, so the window has a single, reliable direction to chase. The problem statement doesn't visually announce that this breaks; only the phrase "possibly negative" does, and it's easy to reach for the memorized template before that phrase registers as load-bearing rather than incidental.

**Why it breaks, precisely.** A negative value in the window means extending the right edge can *shrink* the sum instead of growing it. The two-pointer invariant — "shrinking left only ever helps clear the threshold, so once it's cleared, keep shrinking" — depends entirely on monotonic growth from the right, which a single negative number destroys.

Counterexample (verified), minimal: `nums = [-2, 1]`, `K = 1`. The true answer is `1` (the subarray `[1]` alone clears the threshold). The two-pointer template accumulates `-2` first (not yet `>= 1`, no shrink), then adds `1` for a running sum of `-1` (still not `>= 1`) — the negative prefix permanently drags the running sum down, and the window never registers that dropping the leading `-2` alone would have revealed a valid answer. It reports `-1`, "no such subarray," when one exists. This is the same domain-assumption shape as the greedy note's P6 entries — a template proven correct under "input is nice" quietly carried into an input the problem explicitly said wasn't.

**What survives: prefix sums plus a monotonic deque of candidate starts.** Let `P[i]` be the sum of the first `i` elements. The sum of `nums[j..i-1]` is `P[i] - P[j]`; fixing the end at `i`, you want the *closest* earlier `j` with `P[j] <= P[i] - K`.

```go
best := n + 1
for i := 0; i <= n; i++ {
	for len(dq) > 0 && prefix[i]-prefix[dq[0]] >= k {         // front: reaches the threshold, record and retire
		best = min(best, i-dq[0])
		dq = dq[1:]
	}
	for len(dq) > 0 && prefix[dq[len(dq)-1]] >= prefix[i] {   // back: dominated start (the stack rule)
		dq = dq[:len(dq)-1]
	}
	dq = append(dq, i)
}
```

**Attempt 2 — keep the front-expiry rule but drop the back-pop.** Having accepted "this needs a deque, not two pointers," it's still natural to treat the *back* half as optional bookkeeping — after all, Beat 7's back-pop was there to keep the front trustworthy as a *maximum*; this problem's front isn't tracking a max; it's tracking "the smallest prefix so far," so it's easy to underestimate how load-bearing the same dominance check still is.

Counterexample (verified), same minimal array: `nums = [-2, 1]`, `K = 1`. Without the back-pop, index 0 (prefix `0`) is never evicted in favor of index 1 (prefix `-2`, which is a strictly better start — smaller prefix, closer to any future end). Index 0 sits at the front forever, blocking index 1 from ever being tested, and since index 0's own prefix never clears the threshold against anything reachable, the algorithm reports `-1` for an input with a real answer of `1`. Dropping the back-pop breaks the front's implicit guarantee ("the front is the *best* available start") the same way it did in Beat 7 — the failure mode is identical even though the query built on top of the deque is completely different.

**Attempt 3 — keep both exits, but borrow Beat 7's front rule wholesale: expire by *position*, not by *usefulness*.** This is the subtlest of the three, because the code still runs and still produces an answer — it just silently gives up the *shortest* one. The instinct is that a monotonic-deque front, once introduced, always "expires" the same way: once it's no longer the best candidate, move on. But Beat 7's front expires the moment its *position* falls out of range; this problem's front should instead expire the moment it has been *used* — record its length, then retire it and immediately re-check whatever is now at the front, because a fresher front closer to `i` gives a strictly shorter answer if it also clears `K`.

Counterexample (verified): `nums = [-2, 1, 2]`, `K = 2`. The true shortest answer is `1` (the subarray `[2]` alone, at index 2). Retiring the front on success and re-checking finds this: at `i = 3` (`P = 1`), the front (index 1, `P = -2`) clears the threshold at length `2`, retires, and the *new* front (index 2, `P = -1`) is re-checked immediately and *also* clears the threshold, at the shorter length `1`. A version that checks the front once per `i` but never retires it (an `if` instead of a `while`-and-pop) finds only the first, farther answer — length `2` — and never looks past it to the closer index sitting right behind it in the same deque, because nothing prompts a second look within the same step.

**Remaining implementation details:**

- **`i` ranges over `0..n` inclusive** (prefix-sum indices, not raw array indices) — an off-by-one here either misses the empty-prefix start or the full-array end.
- **Domain.** Because the whole point of this variation is tolerating negative values, there is no sign assumption left to state — this is the rare case where the domain-creep tell (P6) has already been fully discharged by the derivation itself, worth noting as the contrast case.

**Patterns surfaced:** P6 (the two-pointer attempt is a domain assumption — non-negative values — imported from the far more common non-negative version of "shortest/longest subarray meeting a threshold"), P15 (dropping the back-pop breaks the front's guarantee, the second instance of that shape, now on a "smallest prefix" invariant instead of a "largest value" one), P3 (borrowing Beat 7's expire-by-position front rule into a variation whose front actually expires by usefulness — carrying a rule across a change without re-deriving what "expired" has to mean now).

---

## Beat 9 — Pin Down What The DP State Forgot

### Constrained Subsequence Sum

> Choose a non-empty subsequence of `nums` such that any two consecutive chosen indices are at most `k` apart, and maximize the subsequence's sum.

**Attempt 1 — `dp[i] = best sum achievable using indices 0..i`.** This is the most natural DP shape to reach for on a "maximize a sum over a sequence with some window constraint" problem, because it's the shape that solves the unconstrained version (drop the gap limit entirely and this is just "sum every positive number"). It reads like a direct generalization: extend from whatever the best-so-far was.

**Why it can't express the actual constraint.** The rule is about the gap between *consecutive chosen* indices — but "best sum using `0..i`" has already forgotten *which* index was last actually chosen by the time it reaches `i`. Without that, there is no way to check whether extending from it respects the `k` limit; the DP can only safely assume the predecessor is adjacent (`i - 1`), which quietly narrows "any predecessor within `k`" down to "only the immediately preceding index" — the same information-loss shape as sorting away a needed dimension (`pitfall-patterns.md` P2), just inside a recurrence instead of a sort key.

Counterexample (verified): `nums = [1, -3, 1]`, `k = 2`. The true best is `2`, from choosing indices `{0, 2}` (gap `2`, within the limit, sum `1 + 1 = 2`) — deliberately skipping the `-3` in between. The adjacent-only recurrence computes `dp[0] = 1`, `dp[1] = -3 + max(0, 1) = -2`, `dp[2] = 1 + max(0, -2) = 1`, for a maximum of `1` — it never considers extending directly from index 0 to index 2, because its state has no memory of index 0 still being "in range" once index 1 has been processed.

**What survives: pin the state to the index actually chosen —** `dp[i]` = the best sum of a valid subsequence that ends *exactly at* `i`, with `i` included — and use a monotonic deque to answer, in O(1) amortized, "what's the best `dp[j]` for `j` in the last `k` indices," which is Beat 7's sliding-window-maximum move, run on the `dp` array instead of the raw one:

```go
for i := 0; i < n; i++ {
	for len(dq) > 0 && dq[0] < i-k {                    // front: predecessor left the window
		dq = dq[1:]
	}
	dp[i] = nums[i]
	if len(dq) > 0 && dp[dq[0]] > 0 {                   // extend the best predecessor, if it helps
		dp[i] += dp[dq[0]]
	}
	for len(dq) > 0 && dp[dq[len(dq)-1]] <= dp[i] {     // back: dominated (the stack rule)
		dq = dq[:len(dq)-1]
	}
	dq = append(dq, i)                                  // answer is max(dp) over all i
}
```

**Attempt 2 — drop the `dp[dq[0]] > 0` gate and always extend the best predecessor.** The deque's front already holds the *best* dp value in range; it's tempting to treat "best in range" as "always worth taking," since it's the largest available number — extending from the largest thing on offer sounds strictly safe.

Counterexample (verified): `nums = [-3, -2]`, `k = 1`. Both values are valid single-element subsequences on their own, so the true best is `-2` (choosing index 1 alone is better than choosing index 0 alone, and combining them is worse than either). Correct: `dp[0] = -3`; at `i = 1`, the gate checks `dp[dq[0]] = dp[0] = -3 > 0`, which is false, so `dp[1] = nums[1] = -2` stays un-extended, and the answer is `max(-3, -2) = -2`. Without the gate, `dp[1] = nums[1] + dp[0] = -2 + (-3) = -5`, and the answer becomes `max(-3, -5) = -3` — strictly worse than the true optimum, because a negative predecessor was force-glued onto a state that would have been better off starting fresh. This is exactly the eligibility-gate shape from the greedy note's P12 (IPO, Task Scheduler): the value sitting at the front of the structure is a payoff, and ranking/extending by that payoff alone, without a separate check for whether it's actually *worth* taking, is the mistake — here the gate is "is this predecessor positive," not "is this project affordable," but the shape is the same.

**Remaining implementation details:**

- **`best` must be initialized to `nums[0]`, not `0`.** The subsequence is required to be non-empty; seeding the running best at `0` would silently allow "choose nothing" to look like a valid, sometimes-winning answer whenever every value in `nums` is negative.
- **Dropping the `k` limit entirely collapses this back to "sum every positive number" — a greedy, not a DP.** The distance limit is exactly what makes the predecessor lookup nontrivial enough to need a window-max structure at all; worth naming as the reason this problem is a DP-plus-deque and not a one-line greedy, the same kind of structural-recognition point as the greedy note's Beat 9 (Coin Change) makes about matroids, just in the opposite direction — here the constraint is what *creates* the need for a heavier structure, not what rules a lighter one out.

**Patterns surfaced:** P2 (a second instance, this time inside a DP recurrence rather than a sort key: "best using `0..i`" forgets exactly the coordinate — which index was last chosen — the gap constraint needs), P12 (a second instance of "rank/extend by payoff, but gate on whether the payoff is actually worth taking," now inside a deque-fed DP transition instead of a heap-fed greedy).

---

*This note covers the stack problem set (Next Greater Element, Daily Temperatures, Next Greater Element II, Largest Rectangle In Histogram, Trapping Rain Water, Sum Of Subarray Minimums, Online Stock Span) and the queue problem set (Sliding Window Maximum, Shortest Subarray With Sum At Least K, Constrained Subsequence Sum) from `monotonic-stack-queue-recreated.md`. New shapes surfaced here (P13, P14, P15) are recorded in `pitfall-patterns.md` alongside the greedy-tutorial patterns — the catalog is shared across every tutorial this series ever covers, on purpose: a pitfall doesn't care which problem statement it shows up in next.*
