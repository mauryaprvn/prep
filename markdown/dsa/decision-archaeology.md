# Decision Archaeology: The Roads Not Taken

Audience: anyone who has *a* working solution and wants to know if it survived by luck or by proof.
Language: Go 1.22

A solution that passes the sample tests is not the same as a solution you understand. The gap between them is the set of alternatives you *considered and rejected* — sort by the other field, walk the array the other direction, assume the input can't be negative. If you never named those alternatives, you don't know why your solution is safe; you know it compiled and ran once.

This note is a habit, not a pattern. It picks two already-solved problems and does the thing you should do to *every* solution before you trust it: deliberately break each design decision one at a time and see what happens. The payoff isn't these two problems — it's the five-question checklist in section 1, which you run on whatever you're solving next.

> Cross-link: the exchange-argument proofs for both case studies below are derived properly in `greedy-staff-interview-prep-go.md` (Beat 2 for intervals, Beat 4 for two pointers) and the sweep-line alternatives for intervals live in `merge-intervals-line-sweep.md`. This note does not re-derive those proofs — it interrogates the *decision points inside* them.

---

## 1. The Five-Axis Checklist

Once a solution works, ask these five questions before you call it done. Each one is "what if I flip this one knob and hold everything else fixed?"

| Axis | Question | Why it matters |
|---|---|---|
| **Sort key** | Did I sort by the right field? What breaks if I sort by the other one? | The sort key usually *is* the exchange argument. Picking the wrong field silently produces a different, wrong problem. |
| **Sort direction** | Ascending or descending — and is the reverse a *different valid* algorithm, or just broken? | Sometimes reversing the direction gives you an equally correct dual algorithm (e.g. counting removals instead of keeps). Sometimes it's just wrong. Knowing which one you're looking at is the skill. |
| **Domain assumptions** | What happens with negative numbers, zeros, duplicates, or an empty input? | Most greedy/two-pointer proofs depend only on *relative order*, not on sign or magnitude — but you should be able to say why, not assume it. |
| **Boundary rule** | Is "touching" a collision or not? Is the comparison `<` or `<=`? | Off-by-one at the boundary is the single most common source of a wrong-by-one answer in interval and window problems. |
| **Tie-break** | When two items compare equal on the primary key, does the answer depend on which one goes first? | If it does, your proof is incomplete — you need a secondary key or an argument for why ties are safe either way. |

Run all five on the finished solution, not while you're still deriving it — that's what makes this "archaeology": you're excavating the decisions that are already buried inside code that works.

---

## 2. Case Study: Non-overlapping Intervals

**Problem** ([LeetCode 435](https://leetcode.com/problems/non-overlapping-intervals/)): given intervals, remove the fewest so none overlap. Equivalent to keeping the maximum count of non-overlapping intervals.

### 2.1 The solution as normally presented

```go
func eraseOverlapIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		return intervals[i][1] < intervals[j][1] // sort by END, ascending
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

The proof (full swap-and-induct argument in `greedy-staff-interview-prep-go.md` Beat 2, condensed here): the earliest-finishing interval leaves the most room for everything after it, so it's always safe to keep. Now interrogate the four decisions buried in those four lines.

### 2.2 Wrong turn — sort by start instead of end

`[[0,10],[1,2],[3,4]]` sorted by start gives `[0,10]` first. It overlaps both other intervals, so greedy keeps 1. The true optimum keeps `[1,2]` and `[3,4]` — 2 intervals.

**Why this specific wrong turn is tempting:** start time is the field you read first, left to right, so it *feels* like the natural walk order. The bug is that a long interval can have an early start and a very late finish — start alone tells you nothing about how much room the interval consumes.

**The tell that would have caught it before running any code:** ask "does the key I'm sorting by bound how much of the future this item blocks?" End time bounds that; start time doesn't.

### 2.3 Sort by end, but descending

This isn't a bug — it's a different, still-correct algorithm for a related question. Sorted by end **descending** and walking right to left with a `start` frontier (mirror image of the ascending pass) also finds a maximum compatible set — it's the same proof reflected. What it does *not* do is directly give you "fewest to remove" without keeping track of which pass you're in; you'd be counting kept intervals from the back, so the bookkeeping (not the correctness) changes. This is the useful case where axis 2 tells you "reversing this is fine, but only if you also reverse the rest of the logic to match" — a half-reversal (descending sort, but the frontier comparison left unchanged) is broken, not just different.

Try it: descending sort with the *unchanged* `iv[0] >= end` check breaks immediately, because now `end` is initialized from the latest-finishing interval and every subsequent comparison is meaningless. That half-flip is the actual bug students hit — not "descending is wrong" but "descending without updating what the frontier means is wrong."

### 2.4 Negative or mixed-sign coordinates

`[[-5,-1],[-2,3],[0,2]]` — do negative endpoints break the proof? No. The exchange argument never used the sign or magnitude of an endpoint, only the **relative order** of finish times. Sorting is a total order on integers regardless of sign, so the algorithm is untouched. This is worth stating explicitly in an interview: "my proof only needs a total order on end times, so it's sign-agnostic" is a stronger sentence than silently assuming inputs are non-negative because LeetCode's constraints said so.

The one place sign *would* matter: if the problem redefined "overlap" using absolute distance instead of numeric order (e.g., "intervals overlap if they're within `d` of each other on a circular clock"), the comparator would need to change — but that's a different problem, not a tweak to this one.

### 2.5 Touching vs overlapping — the boundary rule

Is `[1,2]` and `[2,3]` an overlap? The code above says no (`iv[0] >= end` keeps `[2,3]` because `2 >= 2`). Flip the comparison to `iv[0] > end` and touching intervals now count as overlapping, which is a legitimate but *different* problem definition (think: back-to-back meetings needing a buffer minute vs. meetings that can end exactly when the next begins).

**The failure mode:** copying this snippet into a problem that defines "overlap" the other way and getting an answer that's off by a few counts on boundary-heavy test cases, with no crash to flag it. Always restate the problem's boundary rule in your own words before picking `<` vs `<=` — don't infer it from a similar-looking past problem.

### 2.6 Duplicate end times — does the tie-break matter?

`[[1,3],[2,3],[0,3]]` — three intervals all end at 3. Does it matter which one the sort puts first? No: whichever one greedy picks, it commits to `end = 3` either way, and the other two are rejected as overlapping regardless of order. The tie is safe here because the *value* the frontier reads (`end`), not the interval's identity, is what downstream decisions depend on, and all tied candidates produce the same value. Contrast this with Beat 3 of the greedy note (Queue Reconstruction by Height), where ties on the primary key are *not* safe and need an explicit secondary key — the difference is whether the tied items are interchangeable for every later decision or not.

### 2.7 What if you're forced to keep the input in start-order?

Sometimes an interview constraint (or a follow-up question) forces you to preserve start-order for output, or to not re-sort at all. You can still solve it, but not with plain greedy — you fall back to DP: `dp[i]` = max intervals keepable using the first `i` intervals (start-sorted), transitioning by either skipping `i` or taking it and binary-searching for the last compatible predecessor. That's `O(n log n)` DP versus `O(n log n)` greedy — same asymptotic cost, but strictly more code and a weaker, harder-to-state proof. This is the general lesson of axis 1: if you can't sort by the "true" key, you usually haven't lost correctness, only cheapness.

---

## 3. Case Study: Container With Most Water

**Problem** ([LeetCode 11](https://leetcode.com/problems/container-with-most-water/)): heights `height[0..n-1]`; area between walls `l` and `r` is `(r - l) * min(height[l], height[r])`. Maximize.

### 3.1 The solution

```go
func maxArea(height []int) int {
	l, r, best := 0, len(height)-1, 0
	for l < r {
		best = max(best, (r-l)*min(height[l], height[r]))
		if height[l] < height[r] {
			l++
		} else {
			r--
		}
	}
	return best
}
```

### 3.2 Wrong turn — move the taller wall instead of the shorter one

`height = [1,8,6,2,5,4,8,3,7]`. At `l=0` (height 1), `r=8` (height 7), width 8, area `8*1=8`. Moving the **taller** wall (`r--`, since 7 > 1) shrinks width to 7 while the cap is still `min(height[l'], height[7]) <= height[l] = 1` at best — you can never beat 8 that way from this pair, and you've thrown away the wall that had the *most* room to find a taller partner. Moving the **shorter** wall (`l++`) is the only move that can raise the cap, because the taller wall was never the bottleneck.

**The tell:** the wall that is *shorter* is the one limiting the current area. Keeping it and shrinking width can only get worse. Moving it is the only action that has a chance of finding something taller and therefore better. This is the same "which side is safe to retire" question as Beat 4's Boats to Save People — extremes-in, retire the one that provably can't do better where it is.

### 3.3 Pitfall — assuming area is monotonic as pointers converge

A common mistake: since width strictly decreases every step, students assume *area* also decreases every step, and stop early the first time `best` doesn't improve. **This is wrong.** Width is monotonically decreasing; area is not monotonic at all — it can dip and then jump back up several steps later when a much taller wall is found, even though the width shrank further.

Concretely, in `[1,8,6,2,5,4,8,3,7]` the pass produces this sequence of areas, step by step: `8, 49, 18, 40, 16, 15, 4, 6`. Watch `18 -> 40`: area *rose* after having fallen, even though width was still shrinking every single step. An early exit on "area didn't improve this step" would have quit right after the `18`, three steps before the actual best (`49`, found one step earlier) and would have also missed the late uptick to `40`. `min(height[l], height[r])` can increase even as `r - l` decreases, so their product is not monotone. **Never early-exit a two-pointer sweep on "the metric got worse this step."** The only thing you're allowed to rely on being monotonic here is the *loop terminating* (because `l < r` shrinks every iteration) — not the answer improving every iteration. Track a running `best`, never trust the last step's value alone.

This is the general pitfall behind "why are we taking a monotonically increasing/decreasing quantity" questions: identify precisely *which* quantity in your loop is actually monotonic (here: width, strictly decreasing) versus which quantity you're optimizing (here: area, not monotonic at all) before you use monotonicity to justify an early exit or a greedy stop condition anywhere.

### 3.4 Equal-height tie

`height[l] == height[r]`. The code's `else` branch moves `r`. Does it matter that it didn't move `l` instead? No — when the two walls are equal, either one is the bottleneck equally, and moving either wall can only find something taller than the current tie or lose. Both choices discard a wall of the same height, so neither is favored by the proof. This is safe for the same reason 2.6 was safe: the tied candidates are interchangeable for every later decision, not just for this one.

### 3.5 Negative heights

The array is a physical height, so negatives shouldn't appear in the original problem — but suppose a variant shifts all heights by some offset and allows negative values (e.g., "elevation relative to sea level, values can be negative"). Does the two-pointer proof still hold? Yes: the argument only compares `height[l]` against `height[r]` and never assumes non-negativity. `min()` and the product still behave correctly under any total order, including negative values — the *algorithm* is fine. What breaks is the **physical interpretation** ("container holds water") if the product can now be negative or the numbers don't mean "wall height" anymore; that's a modeling problem, not an algorithmic one. This mirrors 2.4: always separate "does my proof use this constraint" (usually no) from "does the real-world framing still make sense" (a different question entirely).

### 3.6 A tempting but wrong generalization — fixed width `k`

If the question changes to "maximize area using exactly `k` walls apart" (fixed width, not free), two-pointers-from-the-ends no longer applies — that's a fixed-size sliding window over `min` in each window, a different technique (monotonic deque for range-min, not a converging two-pointer). The lesson: two-pointer-from-the-ends is for problems where **width itself is a free variable being traded off against another quantity**. The instant the problem pins the width, you've left this pattern's precondition and reaching for it anyway is the "when the tool doesn't fit, don't force it" failure mode.

---

## 4. Running The Checklist Fast, On A New Problem

**Minimum Arrows to Burst Balloons** ([LeetCode 452](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/)): same shape as section 2 — sort by end, one arrow per group of overlapping balloons.

- **Sort key:** end, same reason as 2.2 — start doesn't bound how much a balloon blocks.
- **Direction:** ascending; descending-without-adjusting-the-frontier breaks the same way as 2.3.
- **Domain:** balloon coordinates can be negative in the actual LeetCode constraints — confirm the proof is sign-agnostic (it is, same as 2.4).
- **Boundary:** here touching *does* count as poppable by the same arrow (`iv[0] <= end`, not `<`) — the opposite convention from 2.5's default, and the problem statement says so explicitly. This is exactly the boundary check you must not skip.
- **Tie-break:** duplicate ends are safe for the same interchangeability reason as 2.6.

Five questions, thirty seconds, and you've either confirmed the pattern transfers cleanly or found the one axis where this problem quietly differs from the last one that looked like it.

---

## 5. Recall Card

| Axis | Interval scheduling answer | Container With Most Water answer | General move |
|---|---|---|---|
| Sort key | end time (bounds future blocking) | n/a — no sort, extremes-in | Ask: does this field bound how much of the remaining problem the item consumes? |
| Direction | ascending, frontier = max end so far | pointers converge inward | Reversing is fine only if the invariant you maintain is redefined to match |
| Domain | sign-agnostic, order is all that matters | sign-agnostic for the math, not for the physical story | Separate "what the proof needs" from "what the real-world framing needs" |
| Boundary | problem-defined; restate `<` vs `<=` yourself | n/a | Never infer the boundary rule from a similar past problem |
| Tie-break | safe iff tied candidates are interchangeable for every later decision | safe iff tied candidates are interchangeable | If not interchangeable, you need a secondary key (see Beat 3, height-queue reconstruction) |

The two case studies are vehicles. The checklist in section 1 is the actual artifact — run it on the next greedy, two-pointer, or sliding-window solution before you consider it done, not just when it fails a hidden test case.
