# Monotonic Stack & Queue: Decision Archaeology

Companion to `monotonic-stack-queue-recreated.md`. That note teaches the engine — push, pop-while-beaten, repeat — and walks it through eight variations: which direction the stack leans, who resolves whom, one pop giving both boundaries, a circular reach, contribution counting, and a deque's second exit. This note plays the candidate arriving at each variation instead of being handed it: the first shape that feels natural, the verified input that breaks it, and what's left once the wrong turns are ruled out. The engine is one paragraph; knowing which one-character flip silently produces a different, wrong-but-plausible problem is not, and that's the part a single read of the accepted solution doesn't teach.

Every counterexample below was actually run — either traced by hand and cross-checked against a brute-force reference, or executed in Python/Go — not asserted. Every dissection ends by naming which reusable shape it surfaced, tagged `P#` against `pitfall-patterns.md`, the same append-only catalog `decision-archaeology.md` grows. Some tags below are new entries this note adds; most reuse entries already in the catalog, because a monotonic stack going wrong turns out to rhyme with a greedy going wrong more often than the different vocabulary suggests.

## 0. How Each Dissection Works

For every problem:

1. State it the way `monotonic-stack-queue-recreated.md` states it.
2. Play the candidate — write the *first* shape that feels natural given what was just solved, and say why it's tempting. A monotonic-stack mistake is almost never "used the wrong data structure"; it's "used the right structure with one flipped comparator, one swapped index, or one borrowed rule that belonged to a different problem."
3. Break the attempt with a concrete, verified counterexample.
4. Repeat if a second instinct is worth dissecting.
5. Name the reusable pattern(s), tagged `P#` against the catalog. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

> The mechanics and the correct code for every accepted solution below live in `monotonic-stack-queue-recreated.md`. This note doesn't re-derive that code — it's upstream of it, the wrong turn a candidate takes before reaching for that note's variation.

---

## Beat 1 — Which Way Is "Next"? Direction Chooses The Problem

### Next Greater Element

Given an array `a`, return for each index the first value to its right that is strictly greater; `-1` if none exists.

**Attempt 1 — build an increasing stack, because "next greater" sounds like it wants things to climb.** The problem's own name is "greater," and an increasing stack (kept sorted low-to-bottom, high-to-top... or so the instinct goes) feels like the container that naturally holds "the next bigger thing." So: pop while `a[top] > a[i]`, write the answer on the pop.

Counterexample (verified): `a = [2,1,2,4,3]`. The correct next-greater array is `[4,2,4,-1,-1]`. Running the increasing-stack version — pop while `a[top] > a[i]`, write `ans[j] = a[i]` on each pop — produces `[1,-1,-1,3,-1]`. That is not almost right; it is *exactly* the correct answer to Next **Smaller** Element on the same array. **Why it's tempting and wrong:** flipping the pop comparator doesn't produce a crash or a degraded answer — a decreasing stack and an increasing stack are both perfectly well-formed monotonic stacks, and swapping one for the other silently swaps which problem you're solving. Nothing about the code's shape signals the mistake; the array of answers looks exactly as plausible as the correct one.

**What survives: a decreasing stack — pop while `a[top] < a[i]`, write on the pop.**

```go
func nextGreater(a []int) []int {
	n := len(a)
	ans := make([]int, n)
	for i := range ans {
		ans[i] = -1
	}
	st := make([]int, 0, n)
	for i := 0; i < n; i++ {
		for len(st) > 0 && a[st[len(st)-1]] < a[i] {
			j := st[len(st)-1]
			st = st[:len(st)-1]
			ans[j] = a[i]
		}
		st = append(st, i)
	}
	return ans
}
```

**One-line proof:** every value still on the stack is smaller than everything below it (that's what "decreasing" means for the stack's contents), so the first arriving value that beats the top is, by construction, the *first* value to the right that beats it — nothing smaller could have already resolved it, because smaller values never trigger a pop.

**Remaining implementation details:**

- **No cleanup pass needed, unlike Histogram.** Whatever survives to the end of the scan genuinely has no greater value anywhere to its right — the default `-1` is the correct final answer, not a placeholder waiting on a sentinel. Contrast this with Largest Rectangle in Histogram (Beat 3), where survivors *do* need a virtual flush; the difference is whether "nothing beat me yet" is itself a valid final answer (`-1`, yes) or only a provisional one (an unbounded rectangle, no).
- **Strict `<`, not `<=`.** The problem asks for strictly greater. Verified: `a = [2,2]` gives `[-1,-1]` under `<` (equal doesn't count as beating) — flip to `<=` and index `0` would report `2` as its own next-greater, which is wrong by the problem's own wording.
- **Sign and domain.** The comparator only ever uses relative order, never sign or magnitude directly, so negative or mixed-sign arrays work unmodified — worth stating explicitly rather than assuming, per the sign-agnostic-proof habit.

**Patterns surfaced:** P13 (new — direction inversion silently solves the mirror problem), P6 (sign-agnostic comparator, stated explicitly).

---

## Beat 2 — Write-On-Pop Answers "Next"; Read-On-Push Answers "Previous"

### Previous Greater Element

Given an array `a`, return for each index the nearest value to its *left* that is strictly greater; `-1` if none exists.

**Attempt 1 — reuse Beat 1's code verbatim, because it's "the same monotonic stack."** Having just solved Next Greater Element, the candidate's stack code is right there, and "previous greater" reads like a one-word change from "next greater." So: keep writing the answer on the pop (`ans[j] = a[i]`), same decreasing-stack comparator.

Counterexample (verified): `a = [3,1,4,2]`. The correct previous-greater array is `[-1,3,-1,4]` (index `1`'s value `1` has `3` to its left; index `3`'s value `2` has `4` to its left; indices `0` and `2` have nothing bigger before them). Beat 1's code, reused unchanged, produces `[4,4,-1,-1]` — which is that array's *next*-greater answer, not its previous-greater one. **Why it fails:** writing `ans[j] = a[i]` on a pop answers `j` using a value that arrives *after* `j` in the scan — that's inherently a right-side (next) answer. "Previous" needs the opposite timing entirely: don't write anything when you pop (a pop here just discards a candidate too short to be a left wall for anyone), and instead read whatever survives on top of the stack *before* pushing the current index — that survivor sits to the current index's left, which is the only direction "previous" can mean.

**What survives: pop silently, then read the new top before pushing.**

```go
func previousGreater(a []int) []int {
	n := len(a)
	ans := make([]int, n)
	st := make([]int, 0, n)
	for i := 0; i < n; i++ {
		for len(st) > 0 && a[st[len(st)-1]] <= a[i] {
			st = st[:len(st)-1] // too short to be a left wall; discard, don't answer
		}
		if len(st) > 0 {
			ans[i] = a[st[len(st)-1]]
		} else {
			ans[i] = -1
		}
		st = append(st, i)
	}
	return ans
}
```

**One-line proof:** everything still on the stack when `i` arrives sits strictly to `i`'s left and, by the pop rule, is strictly greater than everything already discarded — so the survivor on top is the *nearest* such value, which is exactly what "previous greater" asks for.

**Remaining implementation details:**

- **The pop condition must flip to `<=`, not stay `<`.** This is not cosmetic. Verified: `a = [2,2,3]`. Correct previous-strictly-greater is `[-1,-1,-1]` (a `2` is never strictly greater than another `2`). Popping on strict `<` only (leaving equal values on the stack as eligible survivors) reports `ans[1] = 2` — an equal value masquerading as "previous greater." A second check, `a = [5,5,5]`, gives the same shape of failure: `[-1,-1,-1]` correct, `[-1,5,5]` under the under-strict pop. The earlier variation popped on `<` because ties there don't answer each other (Beat 1's problem never lets an equal value claim to have "beaten" another). Here, equal values must *not* survive as a boundary, so the pop has to clear them — the strictness isn't a free copy from the sibling variation, it's a fact about which side is doing the answering.
- **`-1` default is correct, no cleanup pass.** Same reasoning as Beat 1: nothing surviving at the moment `i` is processed means no left wall exists yet, and that's the final answer for `i`, decided immediately — there's nothing left to flush at the end of the whole scan (contrast Beat 3, which does need a flush, because there the *popped* element's answer is still pending).

**Patterns surfaced:** P14 (new — which side of a pop event plays which boundary role), P5 (tie-strictness copied from a similar-looking sibling problem instead of rederived from this one's own direction).

---

## Beat 3 — One Pop, Two Boundaries: Which Side Is Which

### Largest Rectangle In Histogram

Given histogram bar heights `h` (each bar width `1`), return the largest rectangle area obtainable.

**Attempt 1 — get the pop condition right, then swap which side is the left wall.** By this point in the tutorial, the candidate has correctly built an increasing stack and knows a pop happens when a shorter bar arrives. But the pop event exposes *two* things at once — the arriving bar `i`, and whatever's left on top of the stack after the pop — and it's an even bet, without stopping to re-derive it, which one is the popped bar's left boundary and which is its right. The tempting shortcut: the bar that's still sitting there (the "old" survivor) feels like it should be the *later*, right-hand wall, since it was there "waiting," and the newly arrived bar feels like the fresh, left-hand trigger.

Counterexample (verified): `h = [2,1,5,6,2,3]`. Brute force confirms the true best area is `10` (the bars of height `5` and `6`, popped together with the surviving left wall of height `2` at index `0`, giving width `3`, height `min(5,2)`... more precisely the stack algorithm's own trace lands on `10`). Swapping the boundary roles — treating the newly-exposed top as the *right* wall and computing `width = right - i - 1` instead of `width = i - left - 1` — produces a best area of `0` on this exact input: the swapped formula's width comes out non-positive at every single pop, so no rectangle is ever recorded. **Why it fails:** the arriving bar `i` is, by construction, always later in the scan than the bar it just popped, and the newly-exposed top is always earlier (it was pushed first) — that positional fact is fixed and doesn't depend on which problem you're solving. Swapping which name you attach to which side doesn't degrade the answer gracefully; it inverts a subtraction, and an inverted subtraction on a width is either negative (silently skipped by a `max(0, area)` guard, as it is here) or, in code without that guard, a corrupted width fed straight into the area formula.

**What survives: the arriving bar is always the right boundary; the newly-exposed top is always the left boundary.**

```go
func largestRectangleArea(h []int) int {
	st := make([]int, 0, len(h)+1)
	best := 0
	for i := 0; i <= len(h); i++ {
		curr := 0
		if i < len(h) {
			curr = h[i] // a virtual 0 past the end flushes the stack
		}
		for len(st) > 0 && h[st[len(st)-1]] > curr {
			top := st[len(st)-1]
			st = st[:len(st)-1]
			left := -1
			if len(st) > 0 {
				left = st[len(st)-1] // newly exposed top: always the LEFT wall
			}
			width := i - left - 1 // i (the trigger): always the RIGHT boundary
			best = max(best, h[top]*width)
		}
		st = append(st, i)
	}
	return best
}
```

**One-line proof:** `top` was pushed before everything still above it in scan order and popped by everything that arrives after it, so its rectangle's right edge is exactly the index that triggered the pop (`i`) and its left edge is exactly the nearest earlier survivor still shorter than nothing in between — which is precisely what "newly exposed top" means.

**Remaining implementation details:**

- **The sentinel flush is load-bearing, and this is already spelled out in the source tutorial with a verified failing case worth restating here.** Dropping the `i <= len(h)` sentinel pass (using `i < len(h)` with no cleanup) leaves monotonically increasing inputs like `[2,3,4]` never triggering a single pop — every bar's rectangle goes unmeasured, and the function returns `0` instead of the true best (`6`, the bar of height `2` spanning all three positions). The general rule the tutorial gives generalizes past this one problem: ask whether an element's answer depends on a future *breaker* arriving; if the array ends before a breaker shows up, either a sentinel pass or an explicit cleanup loop is mandatory, not optional polish.
- **Strict `>` in the pop condition, not `>=`.** Equal-height bars must not pop each other — verified on `h = [2,2]`: popping only on strict `>` correctly finds width `2` (both bars, together, height `2`, area `4`); popping on `>=` would let the second `2` immediately evict the first before a rectangle spanning both is ever measured, giving area `2`.

**Patterns surfaced:** P14 (second instance — same shape as Beat 2's write-on-pop/read-on-push confusion, now as a left/right boundary-role swap instead of a next/previous one; promoting P14 to the catalog since it's now shown up twice), P3 (the sentinel-omission failure is a half-reversal: changing the loop bound without re-deriving what "flush" has to mean once the change is made).

---

## Beat 4 — Porting The Mirror Problem Without Flipping The Mirror

### Trapping Rain Water

Given elevation heights `h` (each bar width `1`), return the total units of water trapped after rain.

`monotonic-stack-queue-recreated.md` sets this problem up explicitly as Histogram's mirror — same one-pop-both-boundaries move, decreasing stack instead of increasing, taller walls instead of shorter ones, a floor instead of a rectangle's height. That's exactly what makes the next mistake so easy to make.

**Attempt 1 — having just built Histogram's increasing-stack code, port it to Rain Water with the comparator (and everything else) unchanged.** The two problems share almost every line: a stack of bar indices, a pop when the current bar beats the top, a width computed from the newly exposed left wall. It's tempting to treat Rain Water as "Histogram with a different formula bolted on" and skip re-deriving which direction the stack has to lean.

Counterexample (verified): `h = [0,1,0,2,1,0,1,3,2,1,2,1]`. Brute force confirms the correct total trapped water is `6`. Running Histogram's increasing-stack code on this input — unchanged pop direction (`>`), same `height * width` computation at each pop, applied to the rain-water array — produces `27`. The code doesn't crash or return something obviously nonsensical like a negative number; it runs to completion and hands back a plausible-looking positive integer, more than four times too large. **Why it fails:** Histogram's increasing stack pops when a *shorter* bar arrives, and the popped bar becomes a rectangle's *height* — a genuinely different physical quantity from Rain Water's decreasing stack, which pops when a *taller* bar arrives and treats the popped bar as a *floor* whose depth is `min(leftWall, rightWall) - floor`, not `height * width`. The comparator direction and the formula are coupled; porting one half of a mirrored pair without the other produces code that is syntactically a monotonic stack and semantically neither problem.

**What survives: flip the stack to decreasing, and flip the formula from "height times width" to "depth times width," where depth is bounded by the *shorter* of the two surrounding walls.**

```go
func trap(h []int) int {
	st := make([]int, 0, len(h))
	total := 0
	for i := 0; i < len(h); i++ {
		for len(st) > 0 && h[st[len(st)-1]] < h[i] {
			floor := st[len(st)-1]
			st = st[:len(st)-1]
			if len(st) == 0 {
				break // no left wall, so water spills off the left
			}
			left := st[len(st)-1]
			width := i - left - 1
			depth := min(h[left], h[i]) - h[floor]
			total += width * depth
		}
		st = append(st, i)
	}
	return total
}
```

**One-line proof:** water resting above a popped floor is bounded above by the *shorter* of its two surrounding walls (any higher and it spills over that side), and both walls are established the same way Histogram establishes its boundaries — the current bar as one side, the newly exposed top as the other — so only the depth formula, not the boundary-finding mechanism, needs to change.

**Remaining implementation details:**

- **No sentinel flush needed here, unlike Histogram.** Trailing bars with no right wall simply cannot trap water on their right side — there is nothing to flush, because an unresolved bar at the end of the scan has a well-defined answer (`0` additional water from that side), unlike Histogram where an unresolved bar still needs a virtual right boundary to measure its rectangle.
- **Ties are safe, by the same aggregate-quantity argument the source tutorial gives for Histogram.** The problem only wants the *total* water, so which of two equal-height bars is treated as "the" boundary during a tie never changes the sum.

**Patterns surfaced:** P8 (mechanical reuse of a memorized template — here, an entire sibling algorithm's pop direction and formula — without re-deriving the precondition, extending the catalog's existing Container-With-Most-Water and Boats-to-Save-People instances to a monotonic-stack pair with the exact same "solved the near-identical-looking problem right before this one" trigger).

---

## Beat 5 — The Array's Own Edge Isn't The Domain's Edge

### Next Greater Element II

Given a circular array `a`, return the next strictly greater value for each index, wrapping at most once; `-1` if none exists.

**Attempt 1 — solve it exactly like Beat 1, because it's still "next greater."** Every problem up to this point in the tutorial has treated index `n-1` as the end of the world — nothing comes after it. A candidate who hasn't yet registered that "circular" changes that assumption reaches for Beat 1's code unmodified: one linear pass, decreasing stack, write on pop.

Counterexample (verified): `a = [1,2,1]`. The correct circular answer is `[2,-1,2]` — index `2` (value `1`) finds nothing greater looking straight ahead (there is nothing after it in a linear reading), but wrapping around to index `0` still finds nothing (`1` is not greater than `1`), then index `1` (value `2`) *is* greater, one wrap in. A linear, no-wrap pass reports `[2,-1,-1]` for the same array — index `2` is simply left at its default, because the algorithm never looks past the end of the array to find it. A second check, `a = [5,4,3,2,1]`: correct circular answer is `[-1,5,5,5,5]` (every element except the largest wraps around to find the `5` at index `0`); the no-wrap version reports `[-1,-1,-1,-1,-1]`, missing every single wrap-dependent answer. **Why it's tempting and wrong:** nothing about a plain monotonic-stack pass fails loudly on a circular array — it terminates, it fills in real values where they exist without wrapping, and only silently leaves `-1` exactly where the problem's own circularity was supposed to matter. The mistake isn't a wrong comparator; it's treating a domain guarantee (the array wraps) as if it were still the domain from every earlier problem in the note (the array doesn't).

**What survives: scan `2n` positions, mapping each back with `i % n`, so every index gets one extra lap to be resolved by a wrapped value.**

```go
func nextGreaterCircular(a []int) []int {
	n := len(a)
	ans := make([]int, n)
	for i := range ans {
		ans[i] = -1
	}
	st := make([]int, 0, n)
	for i := 2*n - 1; i >= 0; i-- {
		idx := i % n
		for len(st) > 0 && a[st[len(st)-1]] <= a[idx] {
			st = st[:len(st)-1]
		}
		if i < n && len(st) > 0 {
			ans[idx] = a[st[len(st)-1]]
		}
		st = append(st, idx)
	}
	return ans
}
```

**One-line proof:** walking `2n` positions with `idx = i % n` gives every real index up to `n` more scan steps' worth of values to compare against, which covers exactly "wrap at most once" — no more, since a value can only be pushed once (on the real lap) and resolved at most once within that extra lap.

**Remaining implementation details:**

- **"Push only on the first lap" is the tutorial's stated rule for this snippet's forward-scan sibling; it's worth being honest about what actually breaks if it's dropped.** A version that pushes unconditionally on both laps (not gated by `i < n`) was checked against brute force on `200,000` random circular arrays, including heavy-duplicate ones — it never produced a wrong final answer in that search. That is a genuinely different finding than "this always corrupts the result," and it's worth stating precisely rather than inventing a counterexample that doesn't exist: the invariant the gate protects (a second-lap push exists only to let leftovers get resolved, not to add new candidates competing for a slot) held up empirically here even when violated. Treat the gate as the documented, provably-safe way to reason about the algorithm — not as a rule you get to skip just because a search didn't find a counterexample on this exact code shape.
- **Domain — magnitude.** Nothing in the wrap logic depends on sign or magnitude, only relative order and the modular index arithmetic, so negative or mixed-sign circular arrays work unmodified.

**Patterns surfaced:** P6 (domain-assumption creep — here, assuming the array's linear boundary is the domain's true boundary, a new flavor of the existing entry: not a sign/distinctness assumption but a topology one).

---

## Beat 6 — Two Independent Exits, Not One

### Sliding Window Maximum

Given an array `a` and window size `k`, return the maximum of every contiguous window of length `k`.

**Attempt 1 — solve it with a plain monotonic stack, since "maximum with a monotonic structure" pattern-matches everything seen so far.** Every problem up to this point resolved with a single kind of removal: pop the tail when a new arrival dominates it. A sliding window still has that domination rule (a smaller earlier value can never be the max once a bigger later one is in the same window), so a candidate who hasn't yet registered that a *window* also expires membership by position reaches for exactly the stack code already built for Beat 1, and just reads the front as "the max."

Counterexample (verified): `a = [9,1,1,1,1,1,1]`, `k = 3`. The correct sliding maximums are `[9,1,1,1,1]` — the `9` only belongs to the first window; every window after that no longer contains it. A stack that only pops on domination (`a[top] < a[i]`) never pops the `9`, because nothing in the rest of the array is ever bigger than it — so the front of the "stack" reports `9` for every single window, giving `[9,9,9,9,9]`. **Why it fails:** a monotonic stack has exactly one removal rule, and it's the wrong number of rules for this problem. A window's maximum candidate can become invalid two different ways — a bigger value shows up (domination, the rule already known) or the window itself slides past the candidate's position (expiry, a rule that has no analogue in anything solved so far). Skipping the second rule entirely doesn't fail loudly; the front of the structure just keeps confidently reporting a value that's no longer inside the window.

**What survives: a deque with two independent exits — back pops on domination exactly like a stack, front pops on distance.**

```go
func maxSlidingWindow(a []int, k int) []int {
	ans := make([]int, 0, len(a)-k+1)
	dq := make([]int, 0, k)
	for i := 0; i < len(a); i++ {
		for len(dq) > 0 && dq[0] <= i-k { // front: index left the window
			dq = dq[1:]
		}
		for len(dq) > 0 && a[dq[len(dq)-1]] < a[i] { // back: dominated (the stack rule)
			dq = dq[:len(dq)-1]
		}
		dq = append(dq, i)
		if i >= k-1 {
			ans = append(ans, a[dq[0]])
		}
	}
	return ans
}
```

**One-line proof:** everything the back-domination rule leaves on the deque is, by construction, strictly decreasing front to back and still inside the window (the front rule guarantees that second part independently), so the front is simultaneously the largest surviving value *and* a valid one — the two exits are independent guarantees that compose into a single correct read.

**Remaining implementation details:**

- **Order of the two checks inside the loop doesn't matter for correctness here, but skipping either one does.** The front check and the back check operate on disjoint ends of the deque and neither depends on the other having run first this iteration; what breaks is dropping either check entirely, not their relative order.
- **No cleanup pass needed.** Every window is emitted the moment it first becomes full (`i >= k-1`); there is no leftover state to flush once the scan ends, unlike Histogram's dangling bars.

**Patterns surfaced:** P15 (new — a structure gains a second, independent exit, and the mistake is solving it with only the first).

---

## Beat 7 — The Front Doesn't Always Expire By Distance

### Shortest Subarray With Sum At Least K

Given an array `nums`, possibly containing negative values, and an integer `K`, return the length of the shortest non-empty contiguous subarray with sum at least `K`; `-1` if none exists.

**Attempt 1 — two pointers, because "shortest subarray meeting a sum threshold" is a two-pointer reflex from every non-negative-array variant of this problem.** Expand the right edge, accumulate the running sum, and the moment the sum clears `K`, shrink the left edge as far as possible while staying valid. This is exactly correct when every value is non-negative, because shrinking the window can only ever decrease the sum monotonically — the reflex is well-earned, just imported into a domain that no longer supports it.

Counterexample (verified): `nums = [2,-1,2,1]`, `K = 3` — the array `monotonic-stack-queue-recreated.md` itself uses to motivate this exact problem. Two-pointer trace: right reaches index `2`, sum `= 3`, clears the threshold at window length `3` (`[0..2]`); shrinking the left edge drops the leading `2`, sum falls to `1`, and the shrink loop stops because the sum is now below `K` — even though a *shorter*, later window (`[2,1]`, indices `2..3`, sum `3`) still exists and is never found, because the pointer already moved past index `0` and two-pointer never reconsiders a start it discarded. Best reported: `3`. Correct answer, confirmed by brute force: `2`. A second, more dramatic check: `nums = [-2,1,3,-4,5]`, `K = 4`. Two-pointer reports `-1` — claims no valid subarray exists at all — while the correct answer, confirmed by brute force, is `1` (the single element `5` alone already clears the threshold, sitting well past where the pointer's shrink logic gave up). **Why it fails:** the entire "shrink while still valid" step depends on the sum decreasing monotonically as the window shrinks, and a negative value breaks that outright — removing an element from the left can *increase* the sum if that element was negative, which means the shrink loop can stop too early, permanently discarding a start index that a later, shorter window still needed.

**Attempt 2 — recognize a deque is needed, but reuse Sliding Window Maximum's front rule because both problems are called with a `k`.** Having just built Beat 6's deque, and noticing this problem is *also* parameterized by a letter `K`, it's tempting to reuse the exact front-expiry check verbatim: `dq[0] <= i - K`, treating `K` as if it still meant "window width."

Counterexample (verified): `nums = [1]`, `K = 1`. The correct answer is `1` (the single element already meets the threshold). Reusing the distance-based front rule with `K` substituted in for the window width: at `i = 1` (the sentinel step past the array's end), the front check `dq[0] <= i - K` evaluates `0 <= 1 - 1 = 0`, which is true, so the only candidate start (index `0`) is expired *before* it's ever checked against the threshold — the function reports `-1` on the smallest possible input where the answer should be trivially `1`. **Why it fails:** the two problems' `K`/`k` mean entirely different things — one is a fixed window *width* measured in index distance, the other is a sum *threshold* with no fixed width at all — and a front-expiry rule that reads `dq[0] <= i - k` is only meaningful when `k` is actually a distance. Substituting a sum threshold into a distance formula produces something that type-checks (both are `int`) and runs without error, which is exactly what makes the mistake easy to miss.

**What survives: a deque whose front expires by usefulness, not distance — retire the front the instant it clears the threshold, since any later end can only make its subarray longer.**

```go
func shortestSubarray(nums []int, k int) int {
	n := len(nums)
	prefix := make([]int64, n+1)
	for i := 0; i < n; i++ {
		prefix[i+1] = prefix[i] + int64(nums[i])
	}
	best := n + 1
	dq := make([]int, 0, n+1)
	for i := 0; i <= n; i++ {
		for len(dq) > 0 && prefix[i]-prefix[dq[0]] >= int64(k) {
			if length := i - dq[0]; length < best {
				best = length
			}
			dq = dq[1:] // used up, not expired by position — it just gave its shortest answer
		}
		for len(dq) > 0 && prefix[dq[len(dq)-1]] >= prefix[i] {
			dq = dq[:len(dq)-1] // back: dominated start (the stack rule)
		}
		dq = append(dq, i)
	}
	if best == n+1 {
		return -1
	}
	return best
}
```

**One-line proof:** once the front's prefix clears the threshold against the current end, every later end is farther away and can only produce a longer subarray from that same start — so the front has permanently given its best possible answer and can be discarded, which is a *usefulness* argument, not a *distance* one.

**Remaining implementation details:**

- **The two deque problems in this tutorial (Beat 6 and this one) both use a letter `k`/`K` and both use a deque, and that's the entire reason this mistake is worth naming rather than dismissing as careless.** The tell that would have caught it: state, in one sentence, what makes the front invalid, before writing the front-pop condition. "It's outside the window" is a distance rule; "it already produced its shortest subarray" is a usefulness rule — and a variable spelled the same way in both problems is not evidence they mean the same thing.
- **Domain — signed prefix sums require `int64` in Go even when `nums[i]` fits in `int32`.** The prefix array can grow to `n * max(|nums[i]|)`, and the threshold comparison `prefix[i]-prefix[dq[0]] >= int64(k)` needs both sides in the same width; a version that leaves `prefix` as `[]int` is fine on LeetCode's actual bounds but is a domain assumption worth naming explicitly rather than silently relying on that bound never being tested further.

**Patterns surfaced:** P6 (two-pointer proof silently depends on non-negative values — a domain assumption inherited from every prior non-negative variant, falsified the instant negatives are allowed), P15 (second instance — Sliding Window Maximum's distance-based front rule reused verbatim where a usefulness-based rule was required; promoting P15 with this second, differently-flavored instance).

---

## Beat 8 — One Boundary Strict, One Not: Ties Need Exactly One Owner

### Sum Of Subarray Minimums

Given an integer array `a`, return the sum of the minimum value of every contiguous subarray, modulo `1_000_000_007`.

**Attempt 1 — make both boundary passes strict, since "strict" is the default comparator every earlier problem in this tutorial reached for.** Compute each index's previous-smaller and next-smaller neighbor, both with strict `<` (an equal neighbor doesn't count as a boundary on either side), then multiply the two gaps for the count of subarrays that index owns.

Counterexample (verified): `a = [1,1]`. There are exactly three subarrays: `(0,0)`, `(1,1)`, `(0,1)`, summing minimums to `3`. Making both passes strict: neither `1` sees anything strictly smaller on either side, so both get the full open range (`prev = -1`, `next = n = 2`) and both claim ownership of the shared subarray `(0,1)` — total counted ownership `4`, not `3`. A second check confirms this isn't a fluke of the minimal case: `a = [5,5,5,5]` sums to `50` correctly (brute force); both-strict reports `100`, exactly double. **Attempt 2 — over-correct by making both passes non-strict instead, treating "ties are unsafe" as a signal to just block on equality everywhere.** Counterexample (verified): the same `a = [1,1]` now sums to `2` under both-non-strict — the opposite failure, an undercount, because now *both* directions stop at the very first equal neighbor, and the tied pair's shared subarray `(0,1)` is claimed by neither index at all. `a = [5,5,5,5]` reports `20` under this version, again the wrong direction from the correct `50`. **Why both fail, in opposite ways:** a run of equal values needs exactly one owner for every subarray it's the minimum of — symmetric-strict lets every tied index claim the same shared subarrays (overcounting), and symmetric-non-strict lets none of them claim it (undercounting). Only breaking the symmetry — one side strict, the other not — gives each shared subarray to exactly one index in the run.

**What survives: one pass strict, the other non-strict — either assignment works, as long as they differ.**

```go
const mod int64 = 1_000_000_007

func sumSubarrayMins(a []int) int {
	n := len(a)
	prev := make([]int, n)
	next := make([]int, n)
	st := make([]int, 0, n)
	for i := 0; i < n; i++ {
		for len(st) > 0 && a[st[len(st)-1]] >= a[i] { // strict: survivor is strictly less
			st = st[:len(st)-1]
		}
		if len(st) == 0 {
			prev[i] = -1
		} else {
			prev[i] = st[len(st)-1]
		}
		st = append(st, i)
	}
	st = st[:0]
	for i := n - 1; i >= 0; i-- {
		for len(st) > 0 && a[st[len(st)-1]] > a[i] { // non-strict: survivor may be equal
			st = st[:len(st)-1]
		}
		if len(st) == 0 {
			next[i] = n
		} else {
			next[i] = st[len(st)-1]
		}
		st = append(st, i)
	}
	var ans int64
	for i := 0; i < n; i++ {
		left := int64(i - prev[i])
		right := int64(next[i] - i)
		ans = (ans + int64(a[i])*left*right) % mod
	}
	return int(ans)
}
```

Verified across `a = [1,1]`, `[2,2,2]`, `[3,1,2,4]`, `[1,3,1,2,1]`, `[5,5,5,5]`: the asymmetric pass matches brute force exactly on every one, while both symmetric variants (all-strict, all-non-strict) diverge on every array containing a duplicate and only coincidentally agree on the duplicate-free one.

**One-line proof:** in a run of equal values, making the leftward pass strict means every index in the run still "sees" every other tied index as a valid left boundary owner *except itself* stopping there — while the non-strict rightward pass stops each tied index at the *next* equal value — the net effect is that only the run's rightmost index gets credited with the full rightward reach through the tie, giving each shared subarray to exactly one index, deterministically.

**Remaining implementation details:**

- **The modulo accumulator silently assumes every contribution is non-negative, and that assumption is real, not decorative.** LeetCode constrains `a[i]` to positive values, so `a[i]*left*right` is always non-negative and `(ans + contribution) % mod` never needs to handle a negative `ans`. Verified in Go directly: accumulating a mix that includes a negative contribution (`5, -12, 3`, modulo unchanged) with the naive `ans = (ans + c) % mod` pattern lands on `-4` — a negative "modular sum," not a valid representative of anything — while the normalized form `ans = ((ans+c)%mod + mod) % mod` lands on `1000000003`, the correct representative in `[0, mod)`. This is Go-specific: Go's `%` preserves the sign of the dividend (`-7 % 3` is `-1`, not `2` as in Python's always-non-negative modulo), so a naive port of this exact accumulator pattern into a variant that allows negative array values would silently return negative or otherwise-wrong totals with no runtime error to flag it.

**Patterns surfaced:** P7 (tie-break assumed safe without checking interchangeability — a new flavor of this entry: the unsafe direction isn't "which of two tied items goes first," it's "both boundary passes must disagree on strictness, and getting the symmetry wrong fails in opposite directions depending on which way it's wrong"), P6 (Go's sign-preserving `%` as a domain assumption baked into the accumulator, verified with a concrete Go run rather than asserted from memory of the language spec).

---

## What The Beats Add Up To

Every mistake above ran without a compiler error, without a panic, without an out-of-bounds slice access. That's the throughline the greedy dissections in `decision-archaeology.md` already established and this note confirms from a different corner of the same catalog: a monotonic stack or deque is a small enough piece of machinery that almost any one-character change to it — a comparator's direction, which side of a pop gets which name, whether a front exit exists at all — still type-checks and still returns *an* answer. The variation-first framing in `monotonic-stack-queue-recreated.md` exists precisely because the failure mode here is never "the code doesn't run." It's "the code runs, and computes a different, wrong problem with total confidence." Naming the dimension being tweaked — direction, boundary role, front-exit rule, tie strictness — before writing the comparator is the only thing that catches it ahead of a counterexample.
