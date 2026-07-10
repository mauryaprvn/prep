# Decision Archaeology: Roads Not Taken, Beat By Beat

Companion to `greedy-staff-interview-prep-go.md`. That note teaches the accepted move for each beat. This note simulates the candidate arriving there — the first instinct, why it's attractive, the counterexample that kills it, and what's left standing once the wrong turns are ruled out. A solution that works is the last draft, not the first; if you only ever study the polished algorithm, you memorize a destination without the map that got there.

The wrong turns below are not a checklist. There is no complete list of ways a candidate can go wrong on a new problem — that list is open-ended by nature. What *is* finite, and worth keeping, is the shape underneath a wrong turn once you've seen it more than once. Every beat below ends by naming which reusable shape it surfaced, tagged against `pitfall-patterns.md` — a separate, append-only catalog that accumulates across every problem this note ever covers. This note is the dissection, done once per problem; that file is the memory of what the dissections have in common.

## 0. How Each Dissection Works

For every problem:

1. State it the way an interviewer would.
2. Play the candidate — write the *first* approach that feels natural, and say why it feels natural. Understanding the pull of the wrong path is what stops you from taking it next time; "sort by start" isn't a dumb mistake, it's the single most natural reading of "process a schedule."
3. Break the attempt with a concrete, verified counterexample — not "this might fail," an actual input and the actual wrong answer.
4. Repeat with the next instinct until the accepted solution is the only thing left standing.
5. Once the idea is right, stress-test the *implementation* for a different kind of mistake: not "wrong idea," but "right idea, wrong detail" — boundaries, ties, domain assumptions.
6. Name the reusable pattern(s), tagged `P#` against the catalog. Reuse a tag if the shape matches something already there; propose a new one only if it genuinely doesn't.

> The formal exchange-argument proofs for the accepted solutions live in `greedy-staff-interview-prep-go.md`. This note doesn't re-derive those proofs — it's upstream of them, the messy search before the proof was clean enough to write down.

---

## Beat 2 — Sort By The Finish Line

### Non-overlapping Intervals ([LeetCode 435](https://leetcode.com/problems/non-overlapping-intervals/))

Remove the fewest intervals so the rest don't overlap — equivalently, keep the maximum non-overlapping subset.

**Attempt 1 — sort by start.** The most natural reading of "process a schedule" is left to right, by when things begin. Sort by start, greedily keep whatever doesn't collide with the last kept interval.

Counterexample: `[0,10],[1,2],[3,4]`. Sorted by start, `[0,10]` comes first and blocks both other intervals — greedy keeps 1. The optimum keeps `[1,2]` and `[3,4]`, 2 intervals. **Why the instinct was tempting and wrong:** start time tells you when an interval *enters* the schedule, not how much of it the interval consumes — a long interval can start early and still block everything after it.

**Attempt 2 — sort by duration.** If start doesn't measure how much room an interval costs, maybe size does: grab the shortest, cheapest commitments first, on the theory that quick wins leave more room.

Counterexample (verified): `[0,5],[5,10],[4,6]`. Durations are `5, 5, 2` — the shortest is `[4,6]`. Greedy-by-duration takes it first; it conflicts with both `[0,5]` and `[5,10]`, which are themselves compatible with each other. Duration-first keeps 1; the true optimum keeps `[0,5]` and `[5,10]` — 2. **Why it fails the same way as Attempt 1:** duration, like start time, is a property of the interval in isolation. It says nothing about how many *other* intervals it happens to sit across.

**What actually bounds the future: end time.** The interval that finishes earliest leaves the most room for everything after it — regardless of when it started or how long it ran. Sort by end, walk once, keep whatever starts no earlier than the last kept interval's end:

```go
func eraseOverlapIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		return intervals[i][1] < intervals[j][1] // sort by END
	})
	kept, end := 0, math.MinInt
	for _, iv := range intervals {
		if iv[0] >= end {
			kept++
			end = iv[1]
		}
	}
	return len(intervals) - kept
}
```

The full swap-and-induct proof is in `greedy-staff-interview-prep-go.md` Beat 2. The one-line version: greedy's first pick finishes no later than any interval an optimal solution could have picked first, so swapping it in never costs a slot — and the same argument reapplies to what's left, one interval at a time.

**Now that the idea is right, the details still bite:**

- **Boundary — touching vs overlapping.** `iv[0] >= end` treats `[1,2]` then `[2,3]` as compatible: 0 intervals removed from `[1,2],[2,3],[3,4]`. That's this problem's convention. Flip it to `>` and touching now counts as overlap — a legitimate but different problem. Restate the rule from *this* statement; don't infer it from memory.
- **Half-reversal.** Sort by end descending, but leave `iv[0] >= end` and the `math.MinInt` initialization untouched, and the pass is simply broken — `end` now starts at the latest finish time and every comparison after that is meaningless. Descending isn't wrong by itself; descending without redefining what the frontier means at each step is.
- **Negative or mixed-sign coordinates.** `[-5,-1],[-2,3],[0,2]` — the proof never used sign, only relative order of end times, so it's untouched. Worth saying out loud in an interview rather than silently assumed.
- **Duplicate end times.** `[1,3],[2,3],[0,3]` — three intervals ending at 3. Whichever the sort puts first, the frontier becomes `end = 3` either way, and the other two are rejected regardless of tie order. Safe, because the tied candidates are interchangeable for every later decision, not just equal on the sort key.

**Patterns surfaced:** P1 (start-sort, then duration-sort — both intrinsic-property sorts, not future-impact sorts), P3 (the descending half-reversal), P5 (boundary convention, sharpened below against Minimum Arrows), P6 (sign-agnostic proof), P7 (safe tie, duplicate ends).

### Minimum Number of Arrows to Burst Balloons ([LeetCode 452](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/))

Shoot the fewest arrows, straight up, so every balloon is pierced by at least one arrow passing through its `[start, end]` span.

This looks identical to Non-overlapping Intervals — same sort key (end), same one-pass walk — which is exactly why it's a good second problem: it's close enough that a candidate who just solved 435 will reach for the same code verbatim, and one boundary decision is flipped.

```go
func findMinArrowShots(points [][]int) int {
	sort.Slice(points, func(i, j int) bool {
		return points[i][1] < points[j][1]
	})
	arrows, end := 0, math.MinInt
	for _, p := range points {
		if p[0] > end { // strictly greater: touching balloons share an arrow
			arrows++
			end = p[1]
		}
	}
	return arrows
}
```

**The boundary, verified.** For touching balloons `[1,2],[2,3],[3,4]`: Non-overlapping Intervals' `>=` convention says these are all compatible, 0 removed. Minimum Arrows' `>` convention says an arrow at `x=2` pierces both `[1,2]` and `[2,3]` at once — only 2 arrows needed for all three, not 3. Same shape of interval, opposite answer to "does touching count," because the problem statements define it oppositely: non-overlap asks about scheduling conflicts (touching is fine), arrows asks about a single point piercing two spans at once (touching is exactly the case you want to exploit).

**The failure mode this predicts:** copying 435's `>=` into this problem produces code that still runs, still returns a plausible-looking number, and is wrong on every input with a touching pair — with nothing to flag it. This is P5 in its sharpest form: the two problems are close enough to trigger memorized-template recall, and that's precisely the situation where restating the boundary from the current problem's own text (not the last problem's code) matters most.

**Patterns surfaced:** P5 (confirmed against a concrete second problem — see the catalog entry for the exact counterexample).

---

## Beat 4 — Greedy From Both Ends

### Container With Most Water ([LeetCode 11](https://leetcode.com/problems/container-with-most-water/))

Walls at every index, height `height[i]`; area between walls `l` and `r` is `(r - l) * min(height[l], height[r])`. Maximize.

**Attempt 1 — brute force over every pair.** Correct, and worth doing first even mentally: it defines what "optimal" means before you try to be clever, and it's the baseline every smarter attempt gets checked against. `O(n^2)`, too slow for the real constraints — the reason to look for something better, not proof that something better exists.

**Attempt 2 — sort the heights, take the two tallest.** Natural instinct: tall walls hold more water, so find the two tallest and use those.

Counterexample (verified): 21 walls, height 100 at indices 1 and 2 (adjacent), height 15 at indices 0 and 20 (18 apart from the tall pair, 20 apart from each other), height 1 everywhere else. The two tallest walls (100, 100) sit next to each other — width 1, area 100. The two height-15 walls sit at the far ends — width 20, area 300. Sorting-then-pairing-the-tallest gives 100; brute force confirms the true best is 300. **Why this is a sharper mistake than Attempt 1 of the interval problem:** sorting by height doesn't just pick a suboptimal key — it destroys the array's index, and index *is* the width dimension the objective depends on. There is no way to recover which wall was originally where once you've sorted by value; the moment you sort you have committed to never using position again, and this problem's objective is a function of position.

**Attempt 3 — two pointers from the extremes, but move mechanically.** Recognizing "extremes decide" is progress; a candidate applying the *template* without re-deriving which side to move often defaults to something arbitrary, like always advancing the left pointer.

Counterexample (verified): `[10,1,2,1]`. Brute force confirms the true best is 4 (walls at index 0 and 2: width 2, height `min(10,2)=2`). The correct pass — always retire the *shorter* wall — finds it: areas `3, 4, 1`, best 4. Mechanically always moving the left pointer regardless of which is shorter produces areas `3, 2, 1`, best 3 — it misses the true optimum, because at the first step the left wall (10) was never the bottleneck and moving it anyway threw away width for nothing.

**The idea that survives: retire whichever wall is shorter.**

```go
func maxArea(height []int) int {
	l, r, best := 0, len(height)-1, 0
	for l < r {
		best = max(best, (r-l)*min(height[l], height[r]))
		if height[l] < height[r] {
			l++ // the shorter wall is the bottleneck; only moving it can raise the cap
		} else {
			r--
		}
	}
	return best
}
```

**Why this specific move is safe:** the shorter wall caps the current area. Keeping it and shrinking width can only get worse; moving it is the only action with any chance of finding something taller. The taller wall was never limiting anything — moving it instead just pays width for no possible gain.

**A pitfall inside the correct algorithm itself — not an implementation detail, a reasoning trap.** Width strictly shrinks every iteration of the correct pass. It's tempting to assume area does too, and early-exit the first time area doesn't improve. It doesn't hold: on `[1,8,6,2,5,4,8,3,7]` the verified area sequence across the pass is `8, 49, 18, 40, 16, 15, 4, 6` — it rises after falling, more than once, even though width keeps shrinking the whole time. An early exit on "area got worse" would have stopped three steps before the actual best. The only thing licensed to be monotonic here is the loop terminating; track a running best across the whole pass, never trust the last step alone.

**Remaining implementation details:**

- **Equal-height tie.** `height[l] == height[r]`: the code's `else` branch moves `r`. Moving `l` instead is equally safe — a tie means either wall is equally the bottleneck, so discarding either can only find something taller than the current tie or lose nothing.
- **Negative heights.** If a variant shifts the array so values can be negative (elevation relative to sea level, say), the algorithm's comparisons (`<`, `min`) are untouched — the proof never used non-negativity. What breaks is the *physical* story ("holds water"), not the math.
- **Fixed width `k`.** If the problem instead pins the width and asks you to maximize `min` over any window of exactly `k` walls, two-pointers-from-the-ends no longer applies — that's a fixed-size sliding window over range-minimum (a monotonic deque), a different technique entirely. Two-pointer-from-the-ends is for problems where width is a free variable traded against another quantity; the instant width is pinned, that precondition is gone.

**Patterns surfaced:** P2 (sorting erases the index/width dimension — the sharpest instance of this pattern found so far), P4 (monotonic width mistaken for monotonic area), P8 (mechanical always-move-left vs. derived move-the-shorter-wall), P6 (sign-agnostic math vs. broken physical framing).

---

*Beats 1, 3, 5–9 continue below, covering every problem listed in `greedy-staff-interview-prep-go.md`'s "Problem set created" lists, in the same order as the tutorial.*
