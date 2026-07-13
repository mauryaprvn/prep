# Decision Archaeology: Monotonic Stack And Queue, Wrong Turns By Variation

Companion to `monotonic-stack-queue-recreated.md`. That note teaches the invariant first and lets named problems fall out of it as variations — direction, resolve-order, reach, tie strictness. This note plays out the candidate who hasn't seen the invariant yet: the skeleton they reach for on instinct, why it looks like *the* monotonic-stack solution, the verified counterexample that shows it answers a different question, and what's left once the wrong turns are ruled out.

Same discipline as `decision-archaeology.md`: every counterexample below is a concrete input and a concrete wrong output, not "this might fail." Every dissection ends by naming which reusable shape it surfaced, tagged against `pitfall-patterns.md` — the same append-only catalog `decision-archaeology.md` feeds. A pattern that already exists there (P1–P12) gets reused here without rewriting it; a genuinely new shape gets the next open number.

## 0. How Each Dissection Works

Unchanged from `decision-archaeology.md`:

1. State the problem the way an interviewer would.
2. Play the candidate — write the first skeleton that feels natural, and say why it feels natural.
3. Break it with a concrete, verified counterexample.
4. Repeat until the accepted solution is the only thing left standing.
5. Stress-test the *implementation* next: boundaries, ties, domain assumptions.
6. Name the reusable pattern(s), tagged `P#` against the catalog.

One addition specific to this note: a deviation from the tutorial's stated rule is not automatically a counterexample. Beat 2 below verifies one that looks dangerous and turns out to be harmless — the tell for "is this a correctness bug or an efficiency concern" is worth having as its own habit, not just "boundaries, ties, domain."

> The clean invariant-first derivations for every accepted solution live in `monotonic-stack-queue-recreated.md`. This note doesn't re-derive those — it's upstream of them, the messy first draft before the variation was named.

---

## Beat 1 — Two Engines, One Skeleton: Which Side Answers, Which Way You Walk

### Next Greater Element ([LeetCode 496](https://leetcode.com/problems/next-greater-element-i/))

For each value in `a`, find the first value to its right that is strictly greater; `-1` if none exists.

**Attempt 1 — pop while the top is *greater* than the current value.** "Monotonic stack" reads as one technique with one shape: push while ascending, pop when that breaks. A candidate who has internalized "the stack stays sorted" more strongly than "sorted which way, for which question" reaches for the increasing-stack skeleton (pop while `a[top] > a[i]`) because *something* about a monotonic stack solving *a* next/previous problem feels right, without re-deriving that *this* comparison direction answers next-**smaller**, not next-**greater**.

Counterexample (verified): `a = [2, 1, 3]`. Correct next-greater is `[3, 3, -1]`. Popping on `a[top] > a[i]` instead of `a[top] < a[i]`: index 0 (val 2) pushes; index 1 (val 1) doesn't pop it (`2 > 1` is the condition, so it *does* fire — pop index 0, write `ans[0] = 1`); index 2 (val 3) doesn't pop index 1 (`1 > 3` is false). Result: `[1, -1, -1]`. **Why it's tempting and wrong:** the code doesn't crash, doesn't loop forever, and produces a stack that is genuinely monotonic the whole time — it is simply monotonic in the direction that answers a different, equally legitimate question (next *smaller*). Nothing about the code's shape tells you which question it answers; only re-deriving the comparison from "greater" in the problem statement does.

**Attempt 2 — right skeleton family, wrong twin.** Suppose the direction is fixed (decreasing stack, hunting *greater*) but the candidate reaches for the *other* half of Variation 1/2's pair: "survivor resolves current" (pop-and-discard, then read whatever survives on top) instead of "current resolves stack" (pop-and-write). Both are legitimate monotonic-stack mechanics walked left to right; they answer opposite questions — survivor-resolves-current gives **previous** greater, not next greater.

```go
// BUG: this is Variation 2 (survivor resolves current) -> previous greater,
// applied to a problem that asked for NEXT greater.
for i := 0; i < n; i++ {
    for len(st) > 0 && a[st[len(st)-1]] <= a[i] {
        st = st[:len(st)-1] // discard, don't answer
    }
    if len(st) > 0 {
        ans[i] = a[st[len(st)-1]] // survivor is i's PREVIOUS-greater
    } else {
        ans[i] = -1
    }
    st = append(st, i)
}
```

Counterexample (verified): `a = [3, 1, 2]`. Correct next-greater is `[-1, 2, -1]` (nothing beats 3; 1's next-greater is 2; nothing beats 2). The survivor-resolves-current code above produces `[-1, 3, 3]` — every value that isn't the running maximum-so-far reports the *previous* greater value it already passed, not anything ahead of it. On this exact input the two answer-shapes don't even overlap in a single position.

**What survives: current resolves the stack, decreasing stack, write on pop.**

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

**Remaining implementation details:**

- **Boundary — strict `<`, not `<=`.** The problem asks for strictly greater. Verified: `a = [2, 2]`. Correct output is `[-1, -1]` (2 is not strictly greater than 2). Popping on `<=` instead resolves index 0 the instant the equal value arrives: output `[2, -1]` — a value silently reported as its own next-greater. Restate "strictly" from this problem's own wording before picking the operator, the same discipline as the interval boundary in `decision-archaeology.md` Beat 2.
- **Domain — sign-agnostic, verified.** `a = [-5, -9, -2]` gives `[-2, -2, -1]`: the algorithm only ever compares `a[top]` against `a[i]` with `<`, never checks sign or magnitude, so negative or mixed-sign input needs no special handling. Worth stating explicitly rather than assuming, per the sign-agnostic-proof habit `decision-archaeology.md` P6 names.

**Patterns surfaced:** **P13 — Two mechanically-identical variations answer different questions; borrowing the wrong one** (new; see catalog). Attempt 1 is P3 (flipping a comparison direction without re-deriving what the stack now certifies — decreasing-stack-for-greater flipped to increasing-stack-for-smaller). Attempt 2 is the new P13: same scan direction, same push, but the *other* half of the twinned mechanic, answering "previous" when "next" was asked. Boundary detail is P5; domain detail is P6.

### Daily Temperatures ([LeetCode 739](https://leetcode.com/problems/daily-temperatures/))

Same input shape as Next Greater Element, same decreasing-stack engine — `monotonic-stack-queue-recreated.md` explicitly derives this one as a one-line diff from Next Greater Element, writing `i - j` (a distance) instead of `a[i]` (a value) on the pop. Because the *engine* is identical, this dissection doesn't repeat Beat 1's direction/role wrong turns — a candidate who just solved Next Greater Element correctly will get the engine right here too. The wrong turn worth dissecting is different: it's about the *default*, not the engine.

**Attempt — copy the sentinel along with the skeleton.** Next Greater Element's convention is "fill unresolved positions with `-1`," and that line of code sits right next to the loop a candidate is about to reuse. LeetCode 739's own convention is different: "return `0`" for a day with no future warmer day, because the answer here is a day-count, and `-1` is not a meaningful number of days to wait, while `0` reads naturally as "never." Carrying the neighboring problem's sentinel forward without checking *this* problem's own wording is an easy, silent slip — the code still runs, still looks plausible, and the array shape is identical.

Counterexample (verified): `t = [80, 79, 78]` — strictly decreasing, so no day is ever followed by a warmer one; the correct output is `[0, 0, 0]`. Initializing `ans` to `-1` (copied from Next Greater Element) and never touching the unresolved days it leaves on the stack produces `[-1, -1, -1]` instead.

```go
func dailyTemperatures(t []int) []int {
    n := len(t)
    ans := make([]int, n) // zero-valued by default -> matches THIS problem's "0 means never"
    st := make([]int, 0, n)
    for i := 0; i < n; i++ {
        for len(st) > 0 && t[st[len(st)-1]] < t[i] {
            j := st[len(st)-1]
            st = st[:len(st)-1]
            ans[j] = i - j
        }
        st = append(st, i)
    }
    return ans
}
```

Go's zero-valued `int` slice actually saves you here if you build `ans` with `make` and never separately pre-fill it with `-1` — the bug only appears if a candidate reflexively adds the pre-fill loop from the sibling problem out of habit. That reflex is exactly the failure mode worth naming.

**Patterns surfaced:** P5 (boundary/convention copied from a similar-looking past problem — here the convention is an output *sentinel*, not a comparison operator, but the mechanism is identical: a rule reused from a rhyming problem instead of re-derived from this one's own statement).

---

## Beat 2 — Stretching The Reach: Circular Arrays

### Next Greater Element II ([LeetCode 503](https://leetcode.com/problems/next-greater-element-ii/))

Same question as Beat 1, but the array is circular: an index that finds nothing bigger to its right keeps looking by wrapping to the front, at most once around.

**Attempt 1 — solve it as if it weren't circular.** The most direct reading of "reuse what already works" is to run Next Greater Element's exact loop, once, over the array as given. It's a legitimate solution to a *different*, non-circular problem, and on inputs where the answer never needs the wrap it even happens to look right.

Counterexample (verified): `a = [3, 8, 4, 1, 2]`. Correct circular next-greater is `[8, -1, 8, 2, 3]` — index 4 (value 2) wraps past the end and finds 3 at index 0; index 3 (value 1) wraps and finds 2 at index 4. The non-circular pass gives `[8, -1, 8, 2, -1]`: it gets every position right *except* the two that only resolve by wrapping, which report `-1` (never found) instead of their true wrapped answer. This is the shape to watch for with this kind of bug — not "obviously wrong everywhere," but silently wrong on exactly the subset of inputs that exercise the untested behavior (here, wrap-only answers), which is worse to catch in review than a wrong answer everywhere.

**What survives: walk `2n` positions, mapping each back with `idx = i % n`, and — per the tutorial — push only on the first lap.**

```go
func nextGreaterCircular(a []int) []int {
    n := len(a)
    ans := make([]int, n)
    for i := range ans {
        ans[i] = -1
    }
    st := make([]int, 0, n)
    for i := 0; i < 2*n; i++ {
        idx := i % n
        for len(st) > 0 && a[st[len(st)-1]] < a[idx] {
            j := st[len(st)-1]
            st = st[:len(st)-1]
            ans[j] = a[idx]
        }
        if i < n { // push only on the first lap
            st = append(st, idx)
        }
    }
    return ans
}
```

**Stress-testing the taught rule itself.** "Push only on the first lap" is presented as the thing that keeps the two-lap trick honest — which reads as "if you skip this, you get a wrong answer." Push on *every* lap instead (drop the `if i < n` guard) and see what actually breaks:

```go
// Deviates from the taught rule: pushes idx on both laps, not just the first.
for i := 0; i < 2*n; i++ {
    idx := i % n
    for len(st) > 0 && a[st[len(st)-1]] < a[idx] {
        j := st[len(st)-1]
        st = st[:len(st)-1]
        ans[j] = a[idx]
    }
    st = append(st, idx) // no guard
}
```

Verified against an exhaustive sweep of every array of length 1–6 drawn from a 4-value alphabet: this variant's output never once differs from the correctly-guarded version. **Why it's harmless, not just untested:** if index `j` survives the first lap unresolved, it's because nothing in `a[j+1..n-1]` beat it. Pushing a second copy of `j` at position `n+j` on lap two just stacks a duplicate with the *identical* value directly on top of the first, un-popped copy. A decreasing stack tolerates equal values sitting adjacent (the pop condition is strict `<`), so the duplicate doesn't break the invariant — and the moment some later value finally beats `a[j]`, the inner `while` pops *both* copies in the same cascade (the second because it's `< curr`, then the first, immediately underneath, for the identical reason), writing the identical answer to `ans[j]` twice. The two copies can never be pried apart and resolved by two different, later values, because whatever resolves one resolves the other in the same breath.

The rule earns its place for a different reason than correctness: without it, the stack can hold up to `2n` entries instead of `n`, and the total pushes/pops roughly double. That's still linear, just with a needlessly larger constant — a cost bug, not a correctness bug. **The tell this leaves behind:** before assuming a shortcut is dangerous because the tutorial calls it out as necessary, check whether the danger is to the *answer* or to the *work done to get it* — they are not the same question, and this is a case where the taught rule protects the second one, not the first.

**Remaining implementation detail:**

- **Ties, verified.** Two circular neighbors with equal value: `a = [1, 1]`. Neither ever strictly beats the other, so both correctly resolve to `-1` regardless of scan order — the tied values are fully interchangeable here because the pop condition never treats them as resolving each other.

**Patterns surfaced:** Attempt 1 doesn't fit an existing pattern well — it's not a wrong key, wrong direction, or wrong role; it's an *incomplete reach*, solving the linear sub-problem correctly and simply never extending to the case the problem statement adds. Closest existing shape is P6 (domain-assumption creep: assuming "no wrap needed" the way earlier dissections assumed "no negative numbers"), so it's filed there. The push-every-lap stress test doesn't get a P# — it's a verified non-counterexample, kept here as a template for how to check a taught rule before trusting that violating it is dangerous.

---

## Beat 3 — One Pop, Both Boundaries: Turning A Wall Into A Width

### Largest Rectangle In Histogram ([LeetCode 84](https://leetcode.com/problems/largest-rectangle-in-histogram/))

An increasing stack of bar indices; when a shorter bar pops a taller one, the popped bar's height times the gap between the two surrounding walls is a candidate rectangle.

**Attempt 1 — width is "how far the pointer moved," so subtract the indices directly.** `left` and `i` are both indices already in hand the moment a bar pops; `i - left` reads like the distance between them, and distance-between-two-positions is exactly what "width" sounds like it should mean.

Counterexample (verified): `h = [2, 3, 4]`, monotonically increasing. The true largest rectangle is `6` (the middle bar, height 3, spanning itself and the taller bar to its right — width 2). `width := i - left` instead of `i - left - 1` reports `9`, a number that isn't just wrong, it's *impossible*: the maximum area any rectangle could physically occupy here is `3 (max height) × 3 (bars) = 9`, and the algorithm is claiming to hit that ceiling exactly on a shape that plainly can't (the tallest bar is only 1 wide). A second check, `h = [2, 1, 2]`: correct answer is `3` (the middle bar's own height, spanning the full width by virtue of both neighbors being no shorter); the off-by-one reports `4`.

**Why it's tempting and wrong:** `left` is the index of the bar exposed *after* the pop — it's a wall the rectangle stands *between*, not a bar the rectangle stands *on*. That bar is shorter than (or equal to) the one being measured, or it wouldn't still be on the stack; including it in the width silently lets the rectangle claim a column it has no right to. `i` has the identical problem on the other side: it's the bar that just proved it's too short to extend the rectangle further, not part of the rectangle either. Both ends of the span are excluded by construction, and `i - left - 1` is what "the strip strictly between two excluded walls" actually counts.

**Attempt 2 — trust that every bar eventually pops on its own.** Loop `i` from `0` to `len(h) - 1` only, with no sentinel and no cleanup pass, on the theory that the array ends when the loop does and nothing further is owed.

Counterexample (verified, and exactly the case `monotonic-stack-queue-recreated.md` calls out by name): `h = [2, 3, 4]` again. With no trailing `curr = 0` pass and no cleanup loop, none of the three ascending bars is ever shorter than the one under it, so nothing ever pops — the loop ends with all three indices still on the stack, `best` never left `0`. Reported answer: `0`, for an array whose true answer is `6`. This isn't a narrowly-missed edge case; it's every monotonically non-decreasing histogram, silently returning zero.

**What survives:** exclude both walls from the width (`i - left - 1`), and force a flush with a virtual `0`-height bar past the end so nothing is left permanently un-popped:

```go
func largestRectangleArea(h []int) int {
    st := make([]int, 0, len(h)+1)
    best := 0
    for i := 0; i <= len(h); i++ {
        curr := 0
        if i < len(h) {
            curr = h[i]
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
    return best
}
```

**Remaining implementation detail:**

- **Ties, verified.** Popping on strict `>` (equal bars never pop each other) versus `>=` (equal bars pop immediately) produce the same `best` on every equal-height run tested (`h = [3, 2, 2, 2, 3]` gives `10` either way): whichever member of a tied run gets flushed last still recovers the run's true left wall once its equal-height neighbors are gone, because none of those neighbors was ever a *taller* obstruction to begin with. This is the aggregate-tolerance the tutorial's own "one run or two" section names — ties are safe here specifically because the objective is a single running maximum, not a per-index exact count (contrast with Beat 6 below, where the same kind of tie stops being safe).

**Patterns surfaced:** **P14 — Fencepost error converting a boundary index into a width or count** (new; see catalog) for the width bug. The missing-sentinel bug doesn't get a new tag — it's the same shape `decision-archaeology.md` names in Jump Game's "no explicit final check": here it's the mirror failure, an implicit final check the code *needs* and never gets, left as unresolved state instead of a silently-passed proof. Ties are P7 (safe, verified).

---

## Beat 4 — The Mirror: Same Pop, Opposite Direction

### Trapping Rain Water ([LeetCode 42](https://leetcode.com/problems/trapping-rain-water/))

Histogram hunts *shorter* walls around a *tall* bar with an increasing stack; Rain Water hunts *taller* walls around a *low* floor with a decreasing stack — same one-pop-both-boundaries move, opposite comparison.

**Attempt 1 — carry the increasing stack over from Histogram.** Having just solved a "monotonic stack, one pop reveals two boundaries" problem, the next one that visually looks identical (bars, boundaries, one pop) pulls hard toward reusing the exact skeleton rather than re-deriving which direction this new problem needs.

This doesn't produce a subtly-wrong rain-water answer — it produces a well-formed *histogram* answer to a rain-water question, because an increasing stack here pops on the wrong condition (`h[top] > curr`, hunting the bars-too-tall-to-matter, not the bars-too-short-to-hold-water). The two problems' pop conditions are literal opposites, per the tutorial's own comparison table; running one's engine on the other's problem produces numbers that don't correspond to any water at all. The fix is the same habit as Beat 1's direction flip (P3): before writing the pop condition, name in one sentence what a pop means for *this* problem, not the last one that looked similar.

**Attempt 2 — decreasing stack (right direction), but compute `wall` once per outer step and reuse it for every floor that pops in the same event.** A multi-floor valley — several low bars in a row, all shorter than the tall bar that finally arrives — pops more than one entry from a single arrival. The first pop exposes the correct left wall for *that* floor; it's easy to compute `wall := min(h[left], h[i])` once, right after that first pop, and keep using it for the rest of the `while` loop's iterations this step, on the theory that "the walls for this event" were already found.

Counterexample (verified): `h = [4, 2, 0, 3, 2, 5]`. Correct total is `9`. Recomputing `left` and `wall` only on the first pop of each outer step and reusing them for subsequent pops in the same `while` cascade gives `3`. **Why it fails:** each pop exposes a *new* top of stack — a new left wall — and that new wall can be taller or shorter than the one exposed by the previous pop in the same cascade. Freezing `wall` at the first pop's value silently applies a stale (and here, more restrictive) boundary to every floor beneath it, undercounting water for all but the first floor popped that step. This is exactly `decision-archaeology.md`'s P3 shape (`end` in Non-overlapping Intervals had to be re-evaluated at every step, not frozen at the start): the boundary is carried state, and it has to be re-derived after every pop, not just the first.

**What survives:**

```go
func trap(h []int) int {
    st := make([]int, 0, len(h))
    total := 0
    for i := 0; i < len(h); i++ {
        for len(st) > 0 && h[st[len(st)-1]] < h[i] {
            floor := st[len(st)-1]
            st = st[:len(st)-1]
            if len(st) == 0 {
                break // no left wall: water spills off the left, nothing to add
            }
            left := st[len(st)-1] // re-exposed fresh on every pop, not cached
            width := i - left - 1
            wall := min(h[left], h[i]) // re-derived fresh on every pop, not cached
            total += width * (wall - h[floor])
        }
        st = append(st, i)
    }
    return total
}
```

**Patterns surfaced:** P3 (both the borrowed-direction mistake and the stale-wall mistake are the same underlying shape: state carried forward — a comparison direction, a boundary value — without re-deriving what it means at the point it's used).

---

## Beat 5 — The Second Exit: Monotonic Queue

### Sliding Window Maximum ([LeetCode 239](https://leetcode.com/problems/sliding-window-maximum/))

Report the maximum of every width-`k` window as it slides across the array.

**Attempt 1 — track a single running maximum; update it as values enter, and just... leave it be.** "The max of a window" sounds like a single number that should update incrementally: compare the incoming value against what you're already holding, keep the bigger one. It's the natural first move because it's exactly how you'd track a running maximum over a *growing* array — nothing yet marks that this array is also *shrinking* from the left.

Counterexample (verified): `a = [9, 1, 2]`, `k = 2`. Correct windows are `[9, 1] -> 9` and `[1, 2] -> 2`. A running maximum that only ever grows or holds reports `9` for the second window too: once `9` enters the running max, nothing in "compare and keep the bigger one" ever notices that `9` has since slid *out* of the window entirely. **Why it fails:** a single number can hold "the best value seen," but it cannot hold "the best value seen, minus whichever of those has since expired" — undoing a max requires knowing what the *second-best* candidate still in range is, and a bare running maximum has already discarded that information the moment it decided `9` was the winner. This is the same shape `decision-archaeology.md` P11 names in Jump Game: collapsing a whole set of live candidates (every value still inside the window) down to a single committed answer (the max so far) throws away exactly the option you'll need the instant the committed one expires.

**Attempt 2 — front expires by `dq[0] < i - k`, not `<=`.** Having reached for a deque to fix Attempt 1, the next natural slip is in stating precisely which index has "left the window." `i - k` is the last index that's already too old, so `<` feels like the right inequality to test.

Counterexample (verified): `a = [9, 1, 2, 3]`, `k = 2`. Correct output is `[9, 2, 3]`. With front-expiry testing `dq[0] < i - k` instead of `dq[0] <= i - k`: at `i = 2` (window `[1, 2]`, indices 1–2), index `0` should have expired (`0 <= 2 - 2 = 0`) but the strict test says `0 < 0` is false, so it survives one step too long, and the front reports `9` instead of `2`. **Why it's tempting and wrong:** `i - k` is correctly identified as the boundary, but the boundary index itself is *already* outside a width-`k` window ending at `i` (the window is `[i-k+1, i]`, and `i-k` sits one position left of that) — so the boundary must be *included* in the expiry test, not excluded from it. This is the same off-by-one shape as Beat 3's width formula, now on an index-membership test instead of a distance.

**What survives:**

```go
func maxSlidingWindow(a []int, k int) []int {
    ans := make([]int, 0, len(a)-k+1)
    dq := make([]int, 0, k)
    for i := 0; i < len(a); i++ {
        for len(dq) > 0 && dq[0] <= i-k { // front: expired by distance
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

**Remaining implementation detail:**

- **Back-pop tie, verified safe.** Changing the back-pop condition from strict `<` to non-strict `<=` (popping equal values instead of letting them sit side by side) never changed the reported maximum on any tied-value test run (`a = [3, 3, 3]`, any `k`): two equal values are interchangeable as "the window's maximum," so which one physically survives on the deque doesn't matter, only that *some* copy with the right value remains in range. Contrast again with Beat 6, where an equal value's *identity*, not just its value, decides correctness.

**Patterns surfaced:** P11 (plain running max collapses the reachable set of window candidates into one committed value, the same mechanism as always-jump-farthest); P5 (front-expiry boundary, restated from this problem's own window definition rather than assumed); P7 (safe back-pop tie).

---

## Beat 6 — Contribution Counting: Exact Ownership, Not Aggregate

### Sum Of Subarray Minimums ([LeetCode 907](https://leetcode.com/problems/sum-of-subarray-minimums/))

For every index, count how many subarrays it is the minimum of — `left choices × right choices`, where `left` and `right` come from the distances to the nearest strictly-smaller neighbor on each side — and sum `a[i] * left * right` over all `i`.

**Attempt 1 — treat both sides symmetrically: strictly smaller on the left *and* the right.** Every earlier variation in this note used one clean rule per side; there's no obvious reason, without having been burned by it, to expect the two sides need *different* strictness. Symmetric feels like the more principled choice.

Counterexample (verified): `a = [1, 1]`, which has exactly three subarrays: `[1]` at index 0, `[1]` at index 1, and `[1, 1]`. With both sides strict, neither `1` sees anything smaller in either direction, so both get `left = right` = "open to the array's edge," and both separately claim the shared subarray `[1, 1]` as their own. Total reported: `4` (as if there were four subarrays' worth of minimum to sum), against the true `3`. A bigger, richer duplicate case makes the same failure visible at scale: `a = [71, 55, 82, 55]` reports `703` against the correct `593`.

**Why it's tempting and wrong:** the boundary computation isn't buggy in isolation — "strictly smaller" is a perfectly sound rule *on one side*. The bug is that a run of equal values has no rule deciding which member of the run owns the subarrays that span the whole run, so every member claims them all. This is the same unsafe-tie shape `decision-archaeology.md` P7 names for Queue Reconstruction by Height's tied heights: a tie here is not automatically interchangeable, because letting it go "the wrong way" (both sides agreeing the same way on equal values) doesn't just reorder work, it duplicates ownership of a real subarray. The fix is asymmetry: previous strictly smaller (`<`) on one side, next smaller-**or-equal** (`<=`) on the other, so a run's rightmost member is the only one that can claim the shared subarrays spanning leftward through its equal neighbors.

**Attempt 2 — get the strict/non-strict split right, but over-subtract when turning the boundary into a count.** Having fixed Attempt 1, a second, unrelated slip: writing `right := nextSmallerOrEqual[i] - i - 1` instead of `nextSmallerOrEqual[i] - i`, on the reflex (correctly learned from Beat 3's histogram width) that boundary conversions need a `-1` somewhere.

Counterexample (verified): `a = [3, 1, 2, 4]`. Correct total is `17`. Subtracting the extra `1` from `right` gives `6`. **Why the reflex misfires here:** Beat 3's `-1` excludes *two* boundary walls that are genuinely outside the rectangle (`left` and `i`, both shorter bars, both structurally not part of the width). Here, `i` is not a wall to exclude — it's the index whose ownership is being counted, and it must be included in its own right-count (an index is always the right end of at least the length-1 subarray containing only itself). `nextSmallerOrEqual[i] - i` already correctly measures "how many end-points from `i` up to (not including) the next smaller-or-equal value," with `i` itself as the first of them; forcing in a further `-1` double-excludes the one position that most needs to stay in.

**What survives:**

```go
const mod int64 = 1_000_000_007

func sumSubarrayMins(a []int) int {
    n := len(a)
    prev := make([]int, n)
    next := make([]int, n)

    st := make([]int, 0, n)
    for i := 0; i < n; i++ {
        for len(st) > 0 && a[st[len(st)-1]] >= a[i] { // strict smaller boundary, left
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
        for len(st) > 0 && a[st[len(st)-1]] > a[i] { // smaller-OR-EQUAL boundary, right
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

**Remaining implementation detail:**

- **The asymmetry is arbitrary in *which* side is strict, not in *whether* one is.** Flipping it — non-strict on the left, strict on the right — is equally correct and was verified to give the same totals on every duplicate-heavy test above; the only requirement is that exactly one side breaks ties. Two strict, or two non-strict, are the only wrong combinations.

**Patterns surfaced:** P7 (unsafe tie — a run of equal values needs exactly one designated owner per shared subarray, and symmetric strictness on both sides gives every member of the run a claim instead); P14 (fencepost error converting a boundary index into a count, this time by *over*-excluding rather than under-excluding).

---

## Notes For `pitfall-patterns.md`

Two additions and several `Seen in` entries land in the shared catalog from this note:

- **P13 — Two mechanically-identical variations answer different questions; borrowing the wrong one.** New entry. One confirmed instance so far (Next Greater Element's survivor-resolves-current-for-a-next-question mistake), kept because the mechanism is general: any pattern with twin mechanics sharing a skeleton (current-resolves-stack vs. survivor-resolves-current; increasing vs. decreasing stack; stack vs. deque) has this exact failure mode available to a candidate who recognizes "this is that data structure" without recognizing "which of its two questions."
- **P14 — Fencepost error converting a boundary index into a width or count.** New entry, two confirmed instances (Largest Rectangle in Histogram's `i - left` missing its `-1`; Sum of Subarray Minimums' `next[i] - i` gaining a spurious extra `-1`) — the same shape in both directions, under-excluding and over-excluding, which is exactly why it earns a slot rather than staying folded into either problem's own writeup.
- **P3, P5, P6, P7, P11** each gain a `Seen in` line from this note's problems (direction flips, boundary conventions, sign-agnostic domains, safe and unsafe ties, and collapsing a candidate set to one committed value) — filed under the existing entries in `pitfall-patterns.md` rather than repeated here.
