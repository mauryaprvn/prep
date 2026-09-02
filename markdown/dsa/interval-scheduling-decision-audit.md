# Decision Audit: Non-overlapping Intervals

Audience: staff interview prep
Companion to: `greedy-staff-interview-prep-go.md` section 2, `merge-intervals-line-sweep.md` section 11
Goal: take one already-solved problem and make every rejected decision explicit, so the reasons a wrong fork fails are as memorized as the solution itself.

Most tutorials show the one comparator that works. They rarely show the five that were silently rejected, or the boundary values that quietly break the working one. This note picks a single problem, **Non-overlapping Intervals** ([LeetCode 435](https://leetcode.com/problems/non-overlapping-intervals/)), and walks every fork a developer plausibly hits while deriving the greedy solution: the sort key, the scan direction, the comparator strictness, the tie-break, the sentinel value, the framing (keep vs remove), and the correctness method (greedy vs DP).

The point is not this one problem. The point is the audit process: for any greedy or interval problem, name the fork, name the counterexample that kills the wrong branch, and name the invariant that saves the right one.

---

## 0. The Problem And The Accepted Solution

Given intervals, remove the fewest so the rest do not overlap.

```text
[[1,2], [2,3], [3,4], [1,3]]  ->  1
drop [1,3], the rest fit end to end
```

```go
func eraseOverlapIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		return intervals[i][1] < intervals[j][1] // sort by END, ascending
	})
	kept, end := 0, math.MinInt
	for _, iv := range intervals {
		if iv[0] >= end { // fits after the last kept interval
			kept++
			end = iv[1]
		}
	}
	return len(intervals) - kept
}
```

Proof sketch (exchange argument): take any optimal kept set, look at its earliest-finishing member, and swap greedy's earliest-finishing pick in for it. Greedy's pick finishes no later, so everything the optimal set kept after that point still fits. The optimal set's size does not shrink. Repeat one interval at a time and greedy matches an optimum.

Every fork below is a place where a developer, mid-derivation, could plausibly have written something else instead. Some forks are dead ends. A couple are equally correct alternatives that only look wrong because they were not paired with a matching change elsewhere.

---

## 1. The Sort Key Fork

The exchange argument only survives for one property: **finishes earliest leaves the most room behind it**. Every other obvious key fails that test.

| Sort key | Counterexample | Verdict |
|---|---|---|
| start, ascending | `[0,10] [1,2] [3,4]` -> greedy grabs `[0,10]` first, blocking both others -> keeps 1 | fails: an early start says nothing about when the interval frees the timeline |
| length (end-start), ascending | `P=[0,5] Q=[5,10] R=[2,6]`, length order is `R(4) P(5) Q(5)` -> greedy grabs `R` first (`end=6`), then rejects both `P` (`0>=6` false) and `Q` (`5>=6` false) -> keeps 1. End order is `P(5) R(6) Q(10)` -> keeps `P`, rejects `R`, keeps `Q` -> keeps 2, the true optimum | fails: shortest is not the same property as finishes soonest, they only coincide by accident |
| length, descending | picks the longest interval first, which is the interval most likely to block others | fails immediately, this is the opposite of the safe property |
| end, ascending | `[0,10] [1,2] [3,4]` sorted -> `[1,2] [3,4] [0,10]` -> keeps `[1,2]` and `[3,4]` -> keeps 2 | correct: this is the key the exchange argument actually proves |

The fork to notice: length feels like a reasonable proxy for "frees the timeline soonest" because a short interval that starts early usually ends early too. It is only a proxy. `end` is the actual property the exchange argument needs, and length breaks the moment a short interval starts late.

---

## 2. The Scan-Direction Fork: Increasing Frontier Vs Decreasing Frontier

This is the fork closest to "why increasing and not decreasing." The honest answer is: **the direction is not the invariant, matching it to the sort key is**. Sorting by end and scanning left to right is not privileged over sorting by start and scanning right to left. Both are the same algorithm mirrored, provided every piece flips together.

```text
forward version:  sort by end ascending,  track lastEnd (grows),   keep when start >= lastEnd
mirrored version: sort by start descending, track lastStart (shrinks), keep when end <= lastStart
```

```go
func eraseOverlapIntervalsMirrored(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		return intervals[i][0] > intervals[j][0] // sort by START, descending
	})
	kept, start := 0, math.MaxInt
	for _, iv := range intervals {
		if iv[1] <= start { // fits before the last kept interval
			kept++
			start = iv[0]
		}
	}
	return len(intervals) - kept
}
```

Both versions track a monotonic frontier: `lastEnd` only ever grows in the forward version, `lastStart` only ever shrinks in the mirrored one. That monotonicity is not a stylistic choice, it falls straight out of the sort order: once you commit to processing intervals in end-ascending order, every kept end is at least the previous kept end, so the frontier cannot un-grow.

The actual bug this fork produces: sorting by end ascending but scanning for the **maximum** end instead of the **last** kept end, on the theory that "wider coverage is better." That breaks the exchange argument outright, because the safe pick is specifically the one that frees the timeline soonest, not the one that reaches furthest.

```go
// WRONG: tracks the widest end seen among kept intervals instead of the last kept end
end = max(end, iv[1])
```

On `[[1,2],[1,10],[2,3]]` sorted by end this becomes `[1,2] [2,3] [1,10]`. The correct scan keeps `[1,2]` then `[2,3]` (kept=2). The `max` variant, if it also changed the take condition to something coverage-based, stops matching the proof; the moment `end` is allowed to move for a reason other than "this interval was kept," the exchange argument no longer applies.

---

## 3. The Comparator-Strictness Fork: Do Touching Intervals Conflict?

`iv[0] >= end` treats touching intervals as compatible. `iv[0] > end` would treat them as conflicting.

```text
intervals = [[1,2],[2,3]]

iv[0] >= end (current code): 2 >= 2 is true  -> both kept, answer = 0
iv[0] >  end (stricter):      2 >  2 is false -> only one kept, answer = 1
```

This is the same closed-vs-half-open decision covered in `merge-intervals-line-sweep.md` section 1, and it is a decision the problem statement makes for you, not a free implementation choice. LeetCode 435 states intervals only need to be non-overlapping, and touching at a single point is not overlapping, so `>=` is correct. A developer who ports the comparator from a half-open meeting-room problem without re-reading this problem's definition of "overlap" silently flips the answer on every touching pair.

---

## 4. The Tie-Break Fork: What Happens When Two Ends Are Equal

The sort only orders by `end`. When two intervals share the same end, the comparator as written leaves their relative order unspecified (Go's `sort.Slice` is not guaranteed stable).

For this specific problem, that turns out to be harmless: the take condition only reads `iv[0] >= end` against the *previously kept* end, and among intervals sharing an end, keeping either one first still lets the loop correctly reject or accept the second based on its start. Try it:

```text
[[1,3],[2,3]] sorted either way as [1,3],[2,3] or [2,3],[1,3]:
  keep [1,3] first: end=3, then [2,3]: 2 >= 3 false -> rejected. kept=1.
  keep [2,3] first: end=3, then [1,3]: 1 >= 3 false -> rejected. kept=1.
same answer either order.
```

The fork matters elsewhere, and it is worth stating out loud specifically because it does not matter here: **Remove Covered Intervals** sorts by start ascending and, on a start tie, needs end **descending** so the longer interval is considered first and correctly marks the shorter one as covered. Copying "tie-break does not matter" from this problem into that one produces a wrong answer. The rule is: check whether the tie-break can change which items are compared against, not just assume ties are free.

---

## 5. The Sentinel Fork: Negative And Positive Coordinates

`end := math.MinInt` is not decoration, it is load-bearing. A developer who has only tested with positive coordinates often reaches for `end := 0` instead, since it reads as "nothing kept yet." That substitution is silently wrong the moment any interval has a negative start.

```go
// WRONG: sentinel assumes all intervals start at or after 0
kept, end := 0, 0
for _, iv := range intervals {
	if iv[0] >= end {
		kept++
		end = iv[1]
	}
}
```

```text
intervals = [[-5,-2],[-1,3]]   (already non-overlapping, correct answer = 0 removed)

end := 0 sentinel:
  [-5,-2]: -5 >= 0? false -> rejected
  [-1,3]:  -1 >= 0? false -> rejected
  kept = 0, answer = 2 - 0 = 2   WRONG, should be 0

end := math.MinInt sentinel:
  [-5,-2]: -5 >= MinInt? true -> kept, end=-2
  [-1,3]:  -1 >= -2? true -> kept, end=3
  kept = 2, answer = 2 - 2 = 0   correct
```

The general lesson: a sentinel must be a true identity value for the comparison it participates in, not a value that happens to work for the test cases you tried first. "Nothing kept yet" is `-infinity` for a `>=` check, not `0`. The same fork appears with `math.MaxInt` as an initial "smallest end seen" in min-tracking loops, and with `-1` used as a found-nothing sentinel in index-returning functions when `-1` is also a valid index.

---

## 6. The Degenerate-Input Fork: Duplicates And Zero-Length Intervals

Two forks worth checking against the actual constraints before trusting the happy path:

**Exact duplicates**, `[[1,2],[1,2]]`: sorted by end they sit adjacent. First is kept (`1 >= MinInt`), second is rejected (`1 >= 2` is false). One correctly removed. No special-casing needed, this falls out of the same comparison.

**Zero-length intervals**, `[2,2]`: LeetCode guarantees `start < end`, so this cannot appear on that problem, but a developer reusing this greedy for a different interval problem (calendar slots, sensor windows) may face inputs where `start == end` is legal. Whether `[2,2]` "touches" `[2,3]` is the same closed/half-open decision as section 3, just at zero width, and it is worth asking explicitly rather than assuming the general-case comparator still means what you think at the degenerate width.

---

## 7. The Framing Fork: Keep The Best Vs Remove The Worst

The problem asks for a removal count, which nudges some developers toward greedily removing directly: scan adjacent pairs, and when two overlap, discard "the one that looks worse." This framing is correct only if two things both hold: the array is globally sorted by end first, and "looks worse" specifically means "has the larger end, so it is the one still blocking room ahead."

```go
// Removal framing, must still sort by end first or this degenerates to
// comparing arbitrary adjacent pairs and missing non-adjacent overlaps.
sort.Slice(intervals, func(i, j int) bool { return intervals[i][1] < intervals[j][1] })
removed, end := 0, math.MinInt
for _, iv := range intervals {
	if iv[0] < end {
		removed++ // iv is the one still blocking room, drop it
	} else {
		end = iv[1]
	}
}
return removed
```

This is the same algorithm as section 0, counting the complement. The trap is skipping the sort and instead scanning intervals in input order, discarding whichever of a conflicting pair has the larger end **without first guaranteeing everything before it is already end-sorted**. Without the global sort, "larger end" is only locally true between one pair; a later interval elsewhere in the array can still conflict with something you already decided to keep. Keep-framing (section 0) makes this mistake harder to make by construction, because the loop only ever compares against one running `end`, never a neighbor; that is a real reason to prefer it over the removal framing even though both compute the same count.

---

## 8. The Correctness-Method Fork: Greedy Vs DP

A developer unsure whether the exchange argument actually holds sometimes falls back to the tool that is always safe: dynamic programming. Modeled as weighted interval scheduling with every profit set to `1`:

```go
func eraseOverlapIntervalsDP(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool { return intervals[i][1] < intervals[j][1] })
	n := len(intervals)
	ends := make([]int, n)
	for i, iv := range intervals {
		ends[i] = iv[1]
	}
	dp := make([]int, n+1)
	for i := 0; i < n; i++ {
		compatible := sort.Search(i, func(j int) bool { return ends[j] > intervals[i][0] })
		take := dp[compatible] + 1
		skip := dp[i]
		dp[i+1] = max(take, skip)
	}
	return n - dp[n]
}
```

This gives the same answer, and for uniform weights it is not wrong, only unnecessary: it is still `O(n log n)`, no worse asymptotically, but it carries `dp` array bookkeeping and a binary search per element that the greedy does not need. The fork that actually matters is **uniform weight vs distinct weight**. The moment intervals carry different values (see `merge-intervals-line-sweep.md` section 13), the exchange argument stops working, because keeping the earliest-finishing interval can cost you a much higher-value interval later. That is the real dividing line: greedy owns the unweighted version, DP owns the weighted version, and reaching for DP on the unweighted version is a signal the exchange argument was not trusted, not a signal it was wrong.

---

## 9. Interview Script: The Fork Checklist

State these out loud before writing code, for this problem or any greedy/interval problem it resembles:

```text
1. Sort key: name the property the exchange argument needs, then name the counterexample
   that kills the most tempting wrong key (usually "start" or "length").
2. Scan direction: confirm the tracked frontier variable moves in the same direction as
   the sort order, and that "kept" is what updates it, not "widest" or "best so far."
3. Comparator strictness: does the problem statement treat touching endpoints as a
   conflict? Answer from the problem text, not from a comparator copied off another note.
4. Tie-break: when the sort key repeats, does the choice change which pair gets compared
   downstream? If yes, name the secondary key. If no, say so explicitly.
5. Sentinel value: is the initial "nothing kept yet" value a true identity for the
   comparison, valid across the full input range including negative values?
6. Degenerate inputs: duplicates and zero-width intervals, do the stated constraints
   already rule them out, or does the comparator need to define behavior for them?
7. Framing: keep-the-best or remove-the-worst, and if removal, what guarantees the
   comparison is against a globally sorted frontier and not an arbitrary neighbor?
8. Correctness method: uniform values -> greedy with an exchange argument.
   Distinct values -> that argument breaks, move to DP.
```

Every fork above maps to one line in this checklist. The checklist generalizes past this problem because each line names a *kind* of decision (key, direction, boundary, tie, sentinel, degenerate case, framing, proof method), not a fact specific to intervals.
