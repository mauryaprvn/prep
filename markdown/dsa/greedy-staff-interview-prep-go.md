# Greedy Algorithms, Staff Interview Prep, In Go

Audience: senior and staff interviews
Language: Go 1.22
Goal: learn greedy not as a bag of tricks but as one discipline — *prove a local choice never destroys the global optimum* — and stack the patterns that make that proof easy to find.

This note is intentionally bottom-up. Every section makes **one** change to the section above it:

```text
why greedy is safe
  -> sort + one pass            (impose order, walk once)
   -> choose the sort key       (the key IS the proof)
    -> two pointers at the ends (extremes decide)
     -> carry a frontier scalar (greedy stays ahead)
      -> build + pop a stack    (a pop is a local regret)
       -> heap of live options  (the best choice moves)
        -> regret heap          (undo the worst past choice)
         -> where greedy lies   (the DP boundary)
```

The junior version of greedy is "sort and grab." The staff version is: *name the exchange argument before you write code, and recognize the shape where no exchange argument exists.* That single habit is what this note drills.

![Greedy pattern map](assets/greedy-staff-interview-prep-go/greedy-map.svg)

Use the map as a recall index: a problem gives you a **signal** (left), the signal picks a **move** (middle), and the move comes with a **proof you must be able to state** (right). The rest of the note builds each band from the band above it.

---

## 0. The Greedy Contract: A Local Choice You Never Regret

Before any pattern, internalize the contract. A greedy algorithm builds the answer one irreversible choice at a time. It is correct **only if** making the locally best choice can always be extended to a globally optimal solution. There are exactly two ways to prove that, and you should be able to say which one you are using.

**Proof tool 1 — the exchange argument.** Take *any* optimal solution `O`. Find the first place it disagrees with greedy `G`. Show you can edit `O` at that spot toward greedy's choice without making it worse or infeasible — that single edit is called a **swap**. Then **induct**, which just means: if you can always fix the *first* disagreement, repeat the fix until every disagreement is gone and `O` has turned into `G` — so `G` is optimal. (If "swap" and "induct" feel abstract, Beat 2 walks both through concrete intervals.)

![The exchange argument](assets/greedy-staff-interview-prep-go/exchange-argument.svg)

**Proof tool 2 — greedy stays ahead.** Show that after every step, greedy's partial solution is at least as good as any other strategy's partial solution by some measurable quantity (a frontier, a count, a remaining budget). If greedy is never behind, it can never lose at the end. (We use this in Beat 5.)

**The failure smell.** If a locally best choice can later force a strictly worse whole — if you might *regret* a choice and there is no cheap way to take it back — plain greedy is wrong. Hold that thought: Beats 6–8 are about making regret affordable, and Beat 9 is about recognizing when even that fails and you must switch to DP.

> Staff tell: in an interview, *state the exchange argument out loud before coding*. "I'll sort by end time; I claim any optimal schedule can swap its first meeting for the earliest-finishing one without losing room." That one sentence is the difference between "I memorized this" and "I can derive this."

The contract is abstract on purpose. Every beat below is a concrete machine for *finding* the exchange argument fast.

## 1. Impose an Order, Then Walk Once

**New move:** the simplest greedy machine — sort the input so the right choice is always "the next one," then make a single linear pass.

The insight that makes greedy tractable: once the data is in the right order, the choice at each step becomes trivial and local. *The ordering is the algorithm; the loop is bookkeeping.*

Take **Assign Cookies** ([LeetCode 455](https://leetcode.com/problems/assign-cookies/)): each child `i` has a greed `g[i]`, each cookie `j` a size `s[j]`; a child is content if `s[j] >= g[i]`. Maximize content children.

Sort both. Walk cookies from smallest; give the current cookie to the least-greedy unserved child it can satisfy.

```go
func findContentChildren(g, s []int) int {
	sort.Ints(g) // greed factors, ascending
	sort.Ints(s) // cookie sizes, ascending
	child := 0
	for _, size := range s {
		if child < len(g) && g[child] <= size {
			child++ // smallest sufficient cookie serves the least-greedy unserved child
		}
	}
	return child
}
```

**Why it is safe (exchange argument):** suppose an optimum gives a larger cookie to a child a smaller one could have satisfied. Swap so the smallest sufficient cookie goes to that child; the freed larger cookie can only help later children. No content child is lost. So the greedy assignment is optimal.

This `sort -> single pass -> keep a running decision` skeleton is the spine of every later beat. Everything from here changes only **what you sort by** and **what state you carry through the pass.**

Problem set created:

- Assign Cookies ([LeetCode 455](https://leetcode.com/problems/assign-cookies/)): smallest sufficient resource to the neediest demand.
- Maximum Units on a Truck ([LeetCode 1710](https://leetcode.com/problems/maximum-units-on-a-truck/)): sort box types by units desc, fill greedily.
- Lemonade Change ([LeetCode 860](https://leetcode.com/problems/lemonade-change/)): always give change with the largest bills first to keep flexible small bills.

Problem this creates: the moment the input is *intervals* and not scalars, "sort by what?" stops being obvious. That choice is the next beat.

## 2. Sort by the Finish Line

**New move:** when items occupy time and must not clash, sort by **end**, not start — because finishing early is the property that leaves the most room for everyone else.

This is the canonical greedy result (activity selection). Concretely, **Non-overlapping Intervals** ([LeetCode 435](https://leetcode.com/problems/non-overlapping-intervals/)): remove the fewest intervals so the rest don't overlap. Equivalent to *keeping* the most non-overlapping intervals — classic activity selection.

![Sort by finish time](assets/greedy-staff-interview-prep-go/activity-selection.svg)

```go
func eraseOverlapIntervals(intervals [][]int) int {
	sort.Slice(intervals, func(i, j int) bool {
		return intervals[i][1] < intervals[j][1] // sort by END
	})
	kept, end := 0, math.MinInt
	for _, iv := range intervals {
		if iv[0] >= end { // compatible with the last kept interval
			kept++
			end = iv[1] // advance the frontier to this interval's finish
		}
	}
	return len(intervals) - kept
}
```

**Why end, not start — the swap, step by step.** A greedy proof never inspects "the best answer" directly (we don't know it). Instead it takes *some* optimal set `O` and rewrites it into greedy's set `G` one swap at a time, never losing an interval. If `O` can be turned into `G` for free, then `G` is at least as good as `O` — so `G` is optimal too.

With everything sorted by finish time:

1. Greedy's first pick `g` is the globally earliest-finishing interval, so `finish(g) ≤ finish(x)` for every interval `x`. Let `o` be the first interval that `O` keeps.
2. **The swap:** delete `o` from `O`, insert `g`. Every other interval `O` kept started *after* `o` finished; since `g` finishes no later than `o`, those intervals start after `g` finishes too — no new overlap. The set is still valid, and still the same size (one out, one in).
3. So there exists an optimal set that agrees with greedy on the very first pick.

**What "induct" means here: repeat the swap on what's left.** After the first interval is fixed, the remaining task — choose a max set among intervals that start after `g` ends — is *the same problem, one size smaller*. Run steps 1–2 again to make the second pick match greedy, then the third, and so on. Each round costs nothing and lines up one more pick with greedy. When every greedy pick is matched, `O` has become `G` with its size unchanged ⇒ `G` is optimal. (That "fix the first difference, then the rest is a smaller copy of the same problem" structure is all proof by induction is.)

![The swap on real intervals](assets/greedy-staff-interview-prep-go/exchange-swap-intervals.svg)

**Why start-time sort breaks the swap.** Take `[0,10], [1,2], [3,4]`. Sorted by *start*, greedy grabs `[0,10]` first — and that one interval overlaps both others, so greedy keeps just 1, while the optimum keeps `[1,2]` and `[3,4]` = 2. The swap step fails because inserting an early-*starting* interval can overlap things the optimum kept later: a late finish is exactly what an early start fails to control. End time is the property that makes the swap safe, which is why it is the sort key.

Notice `end` is doing double duty: it is both the sort key *and* the single piece of state carried through the pass. That is the activity-selection frontier — hold onto it, Beat 5 generalizes "carry one number through the pass" into its own family.

Problem set created:

- Non-overlapping Intervals ([LeetCode 435](https://leetcode.com/problems/non-overlapping-intervals/)): keep max compatible, remove the rest.
- Minimum Arrows to Burst Balloons ([LeetCode 452](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/)): one arrow per group; shoot at the earliest end, drop everything it pierces.
- Maximum Events That Can Be Attended ([LeetCode 1353](https://leetcode.com/problems/maximum-number-of-events-that-can-be-attended/)): attend by earliest end (with a heap — foreshadows Beat 7).

> Cross-link: the *sweep-line* machinery for these (events, `+1/-1`, peak overlap) lives in `merge-intervals-line-sweep.md`. This note keeps the focus on the greedy **reasoning** — which key, which exchange — rather than the sweep bookkeeping.

Problem this creates: end-time was an obvious key once you saw the swap. Some problems have *two* competing keys and the right comparator is the entire puzzle.

## 3. The Sort Key Is the Proof

**New move:** stop treating the comparator as setup. When two attributes pull in opposite directions, *designing the comparator is the exchange argument*, and the one-pass loop barely changes.

The tell: each item has two fields and neither obvious sort is right. You derive the key by asking "for any adjacent pair, which order can never hurt?" — a pairwise exchange.

**Largest Number** ([LeetCode 179](https://leetcode.com/problems/largest-number/)): arrange integers to form the biggest concatenation. Sorting by integer value is wrong — for `3` and `34`, compare `"3"+"34" = 334` against `"34"+"3" = 343`; since `343 > 334`, `34` must come first, even though `34 > 3` already. The only key that survives every such case compares the two *concatenations* directly:

```go
func largestNumber(nums []int) string {
	strs := make([]string, len(nums))
	for i, n := range nums {
		strs[i] = strconv.Itoa(n)
	}
	sort.Slice(strs, func(i, j int) bool {
		return strs[i]+strs[j] > strs[j]+strs[i] // a before b iff "ab" > "ba"
	})
	if strs[0] == "0" { // all zeros
		return "0"
	}
	return strings.Join(strs, "")
}
```

**Why this comparator (pairwise exchange):** if for two neighbors `a, b` we have `ab < ba`, swapping them strictly increases the result and changes nothing else. So the optimal order has no such inversion — exactly the order this comparator produces. (It is also a valid total order, which is what makes the sort well-defined.)

**Queue Reconstruction by Height** ([LeetCode 406](https://leetcode.com/problems/queue-reconstruction-by-height/)) is the gem here: each person is `[h, k]` = height and number of taller-or-equal people in front. Sort tallest-first, ties by smaller `k`, then insert each person at index `k`.

```go
func reconstructQueue(people [][]int) [][]int {
	sort.Slice(people, func(i, j int) bool {
		if people[i][0] != people[j][0] {
			return people[i][0] > people[j][0] // taller first
		}
		return people[i][1] < people[j][1] // among equal height, fewer-in-front first
	})
	res := make([][]int, 0, len(people))
	for _, p := range people {
		k := p[1]
		res = append(res, nil) // grow by one
		copy(res[k+1:], res[k:]) // shift right to open a slot at k
		res[k] = p // insert; shorter people added later don't disturb p's count
	}
	return res
}
```

**Why it works:** process tallest-first so that when you insert person `p`, everyone already placed is `>= p` in height. Then "people taller-or-equal in front of `p`" is exactly the count of already-placed people before `p`, so index `k` is literally correct. Later, shorter insertions never change `p`'s count because they aren't taller. The sort order *is* the invariant.

Problem set created:

- Largest Number ([LeetCode 179](https://leetcode.com/problems/largest-number/)): comparator on concatenations.
- Queue Reconstruction by Height ([LeetCode 406](https://leetcode.com/problems/queue-reconstruction-by-height/)): tallest-first so the insert index is exact.
- Two-key scheduling variants: sort by the field whose adjacent-swap can never hurt, break ties by the other.

Problem this creates: so far order comes from a global sort. Sometimes the decision lives only at the two *extremes* of a sorted array, and you converge inward instead of scanning.

## 4. Greedy From Both Ends

**New move:** keep the sort, but instead of one forward pass, put a pointer at each end and greedily retire whichever extreme is "safe" to move. The exchange argument is now about the two boundary elements.

The tell: the answer is bounded by the smallest and largest remaining elements, so the extremes — not the middle — drive every decision.

**Container With Most Water** ([LeetCode 11](https://leetcode.com/problems/container-with-most-water/)): two walls, area = `width * min(height)`. Start wide; move the **shorter** wall inward.

![Two pointers, move the shorter wall](assets/greedy-staff-interview-prep-go/two-pointer-greedy.svg)

```go
func maxArea(height []int) int {
	l, r, best := 0, len(height)-1, 0
	for l < r {
		best = max(best, (r-l)*min(height[l], height[r]))
		if height[l] < height[r] {
			l++ // the short wall caps area; only moving it can ever help
		} else {
			r--
		}
	}
	return best
}
```

**Why moving the shorter wall is free (exchange argument):** width only shrinks as pointers converge. The area is capped by the shorter wall, so moving the *taller* wall keeps the same cap with less width — strictly worse or equal. Therefore the only move that can ever improve on the current pair is to abandon the shorter wall. We never skip a better answer.

Same skeleton, sorted input, **Boats to Save People** ([LeetCode 881](https://leetcode.com/problems/boats-to-save-people/)): each boat holds 2 people within `limit`; minimize boats. Pair the heaviest with the lightest if they fit.

```go
func numRescueBoats(people []int, limit int) int {
	sort.Ints(people)
	l, r, boats := 0, len(people)-1, 0
	for l <= r {
		if people[l]+people[r] <= limit {
			l++ // lightest rides with heaviest when possible
		}
		r-- // heaviest always leaves on this boat
		boats++
	}
	return boats
}
```

**Why pair extremes (exchange argument):** the heaviest person ships on some boat regardless. Giving them the lightest available companion is never worse — any other partner is heavier and would fit at most as often. So greedily pairing the ends is optimal.

Problem set created:

- Container With Most Water ([LeetCode 11](https://leetcode.com/problems/container-with-most-water/)): move the shorter wall.
- Boats to Save People ([LeetCode 881](https://leetcode.com/problems/boats-to-save-people/)): pair heaviest with lightest.
- Two-sum-style pairing on a sorted array where each step retires a confirmed extreme.

Problem this creates: in all of the above, the "state" was a pointer position. What if the state that decides every step is a single evolving *number* — how far you've reached, how much fuel you hold? That number is a frontier.

## 5. Carry the Frontier (Greedy Stays Ahead)

**New move:** drop the second pointer; carry one scalar through a single pass that summarizes the best position reachable so far, and extend it greedily. The proof flips from "exchange" to "stays ahead."

This is the other proof tool from Beat 0 made concrete. You maintain an invariant like *"after index `i`, no strategy can be reaching farther than mine,"* so you can never be overtaken.

![Carry the frontier](assets/greedy-staff-interview-prep-go/frontier-reach.svg)

**Jump Game II** ([LeetCode 45](https://leetcode.com/problems/jump-game-ii/)): minimum jumps to the last index. Think in levels: `curEnd` is the farthest index reachable with the jumps taken so far; `farthest` is the best you can set up while scanning the current level.

```go
func jump(nums []int) int {
	jumps, curEnd, farthest := 0, 0, 0
	for i := 0; i < len(nums)-1; i++ { // no need to act on the last index
		farthest = max(farthest, i+nums[i]) // best reach discovered in this level
		if i == curEnd { // exhausted the current jump's range — must jump
			jumps++
			curEnd = farthest // commit to the farthest the level set up
		}
	}
	return jumps
}
```

**Why stays-ahead:** `farthest` is, by construction, the maximum reachable index using one more jump than the previous level. No alternative strategy reaches farther with the same number of jumps, so greedy's frontier dominates at every level — it minimizes jumps. (**Jump Game I**, [LeetCode 55](https://leetcode.com/problems/jump-game/), is the feasibility shadow: track one `reach`, fail the instant `i > reach`.)

**Gas Station** ([LeetCode 134](https://leetcode.com/problems/gas-station/)) carries a frontier *and* resets it — a second invariant worth memorizing:

```go
func canCompleteCircuit(gas, cost []int) int {
	total, tank, start := 0, 0, 0
	for i := range gas {
		d := gas[i] - cost[i]
		total += d
		tank += d
		if tank < 0 { // can't get from start past i...
			start = i + 1 // ...and no station in [start..i] can either
			tank = 0
		}
	}
	if total < 0 {
		return -1
	}
	return start
}
```

**Why the reset is safe:** if the tank goes negative reaching station `i+1`, then *no* start in `[start..i]` survives — each later start has even less accumulated fuel at `i`. So we can skip them all and restart at `i+1`. If the global total is non-negative, the surviving `start` is the unique answer.

**When one pass isn't enough — sweep both ways.** **Candy** ([LeetCode 135](https://leetcode.com/problems/candy/)): each child gets ≥1 candy and more than any lower-rated neighbor. One direction can't see both neighbors, so satisfy each constraint in its own pass and combine with `max`.

```go
func candy(ratings []int) int {
	n := len(ratings)
	candies := make([]int, n)
	for i := range candies {
		candies[i] = 1
	}
	for i := 1; i < n; i++ { // left-to-right: obey the left neighbor
		if ratings[i] > ratings[i-1] {
			candies[i] = candies[i-1] + 1
		}
	}
	sum := candies[n-1]
	for i := n - 2; i >= 0; i-- { // right-to-left: obey the right neighbor too
		if ratings[i] > ratings[i+1] {
			candies[i] = max(candies[i], candies[i+1]+1) // satisfy both, take the larger
		}
		sum += candies[i]
	}
	return sum
}
```

The two-pass trick generalizes: *when each element answers to constraints from two directions, run a greedy pass per direction and merge.* Partition Labels ([LeetCode 763](https://leetcode.com/problems/partition-labels/)) is the same frontier idea on intervals — extend the current segment's end to the last occurrence of every letter seen, cut when `i` hits that end.

Problem set created:

- Jump Game I / II ([LeetCode 55](https://leetcode.com/problems/jump-game/), [45](https://leetcode.com/problems/jump-game-ii/)): one reachable frontier.
- Gas Station ([LeetCode 134](https://leetcode.com/problems/gas-station/)): frontier with a provable reset.
- Candy ([LeetCode 135](https://leetcode.com/problems/candy/)): two-direction passes merged.
- Partition Labels ([LeetCode 763](https://leetcode.com/problems/partition-labels/)), Best Time to Buy/Sell Stock II ([LeetCode 122](https://leetcode.com/problems/best-time-to-buy-and-sell-stock-ii/)): pocket every local gain.

Problem this creates: the frontier was a number we only ever *advanced*. What if we are building a *sequence* and sometimes need to walk a choice back — delete a digit we already committed?

## 6. Build It, Then Take It Back

**New move:** build the answer left to right on a stack, and when a new element proves an earlier choice was wrong, **pop** it. A pop is your first taste of regret — cheap, local, and bounded.

The tell: you want the lexicographically smallest/largest result, or a monotonic sequence, and a later element can retroactively improve an earlier slot.

![Monotonic-stack greedy](assets/greedy-staff-interview-prep-go/monotonic-greedy.svg)

**Remove K Digits** ([LeetCode 402](https://leetcode.com/problems/remove-k-digits/)): delete `k` digits to make the smallest number. Keep a non-decreasing stack; when a smaller digit arrives, pop bigger digits while you still have removals.

```go
func removeKdigits(num string, k int) string {
	stack := make([]byte, 0, len(num))
	for i := 0; i < len(num); i++ {
		c := num[i]
		for k > 0 && len(stack) > 0 && stack[len(stack)-1] > c {
			stack = stack[:len(stack)-1] // a bigger digit earlier hurts more — undo it
			k--
		}
		stack = append(stack, c)
	}
	stack = stack[:len(stack)-k] // leftover removals: trim the tail (already ascending)
	res := strings.TrimLeft(string(stack), "0")
	if res == "" {
		return "0"
	}
	return res
}
```

**Why popping is correct (positional exchange):** in a fixed-length number, a smaller digit in an *earlier* position dominates everything to its right. So whenever a later, smaller digit lets us reduce an earlier position, taking it can never be wrong — no future digit could recover more value than the high-order reduction we just bought. The removal budget `k` is what makes the regret bounded.

**Remove Duplicate Letters** ([LeetCode 316](https://leetcode.com/problems/remove-duplicate-letters/)) adds a feasibility guard to the same machine: you may only pop a character if it appears again later (otherwise you'd lose it), and you skip characters already in the result.

```go
func removeDuplicateLetters(s string) string {
	var last [26]int
	for i := 0; i < len(s); i++ {
		last[s[i]-'a'] = i // last index where each letter occurs
	}
	var inStack [26]bool
	stack := make([]byte, 0, 26)
	for i := 0; i < len(s); i++ {
		c := s[i]
		if inStack[c-'a'] {
			continue // each letter appears once in the answer
		}
		for len(stack) > 0 && stack[len(stack)-1] > c && last[stack[len(stack)-1]-'a'] > i {
			top := stack[len(stack)-1]
			stack = stack[:len(stack)-1] // pop only if we'll see 'top' again later
			inStack[top-'a'] = false
		}
		stack = append(stack, c)
		inStack[c-'a'] = true
	}
	return string(stack)
}
```

The shape is identical to Remove K Digits — *greedily place, conditionally retract* — with "appears later" replacing the `k` budget as the thing that licenses a pop.

Problem set created:

- Remove K Digits ([LeetCode 402](https://leetcode.com/problems/remove-k-digits/)): pop bigger digits, budget `k`.
- Remove Duplicate Letters ([LeetCode 316](https://leetcode.com/problems/remove-duplicate-letters/)): pop only what recurs later.
- Lexicographically smallest subsequence / "smallest after removals" variants: same monotonic-stack regret.

Problem this creates: the stack let us undo only the *most recent* bad choice (LIFO). Some problems need the *best* choice among many live options at each step, and that best one keeps changing. LIFO can't do that — a heap can.

## 7. When the Best Choice Moves

**New move:** replace the sorted-once assumption with a priority queue. As the pass advances, options *unlock*; at each step you pop the current best. The set of candidates is dynamic, so the data structure must be too.

The tell: "at each step, take the most/least X among everything currently available," where "available" grows as you progress.

First, the reusable max-heap (Go's `container/heap`):

```go
import "container/heap"

type maxHeap []int

func (h maxHeap) Len() int           { return len(h) }
func (h maxHeap) Less(i, j int) bool { return h[i] > h[j] } // max on top
func (h maxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *maxHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *maxHeap) Pop() any {
	old := *h
	n := len(old)
	v := old[n-1]
	*h = old[:n-1]
	return v
}
```

**IPO / Maximize Capital** ([LeetCode 502](https://leetcode.com/problems/ipo/)): do at most `k` projects; each needs capital `capital[i]` and yields `profits[i]`, profit adds to your capital. At every step, among all projects you can *currently afford*, take the most profitable.

```go
func findMaximizedCapital(k, w int, profits, capital []int) int {
	n := len(profits)
	order := make([]int, n)
	for i := range order {
		order[i] = i
	}
	sort.Slice(order, func(a, b int) bool { return capital[order[a]] < capital[order[b]] })

	affordable := &maxHeap{} // profits of everything we can currently fund
	j := 0
	for ; k > 0; k-- {
		for j < n && capital[order[j]] <= w {
			heap.Push(affordable, profits[order[j]]) // unlock newly affordable projects
			j++
		}
		if affordable.Len() == 0 {
			break // nothing we can afford; more rounds won't help
		}
		w += heap.Pop(affordable).(int) // take the best available; it may unlock more
	}
	return w
}
```

**Why it is safe:** profit is non-negative, so taking the most profitable affordable project now maximizes the capital available for *every* future choice — it weakly dominates any other pick. Two structures cooperate: a pointer over capital-sorted projects (what's unlocked) and a max-heap over profits (which unlocked one to take). That pairing — *a sweep that feeds a heap* — is the reusable move.

The same machine reorganizes strings and schedules tasks: always emit the most frequent still-usable item.

- **Reorganize String** ([LeetCode 767](https://leetcode.com/problems/reorganize-string/)) / **Task Scheduler** ([LeetCode 621](https://leetcode.com/problems/task-scheduler/)): max-heap by remaining count; pop the top, hold it aside one round so it can't repeat adjacently, push it back.
- **Single-Threaded CPU** ([LeetCode 1834](https://leetcode.com/problems/single-threaded-cpu/)): sort tasks by arrival; a min-heap by `(duration, index)` holds everything that has arrived; always run the shortest available.

Problem set created:

- IPO ([LeetCode 502](https://leetcode.com/problems/ipo/)): sweep unlocks by capital, heap picks by profit.
- Reorganize String ([LeetCode 767](https://leetcode.com/problems/reorganize-string/)), Task Scheduler ([LeetCode 621](https://leetcode.com/problems/task-scheduler/)): heap by frequency, cool-down buffer.
- Single-Threaded CPU ([LeetCode 1834](https://leetcode.com/problems/single-threaded-cpu/)): arrival sweep feeds a duration heap.

Problem this creates: here the heap chose the best *future* move. The deepest greedy trick uses the heap to undo a *past* move — to retract the worst commitment we already made when a constraint finally bites.

## 8. Regret: Buy Now, Refund Later

**New move:** fuse Beat 6's "undo a choice" with Beat 7's heap. Greedily *take everything*; keep your past choices in a heap; the instant a constraint is violated, **pop the worst one and refund it.** The heap turns regret from local (LIFO, Beat 6) into global (best-to-retract, here).

This is the staff-level climax. It is the exchange argument made operational: instead of *proving* you could swap a bad early choice, you *physically swap it* the moment it becomes provably bad.

![Regret heap](assets/greedy-staff-interview-prep-go/regret-heap.svg)

**Course Schedule III** ([LeetCode 630](https://leetcode.com/problems/course-schedule-iii/)): each course is `[duration, lastDay]`; take as many as possible on one timeline. Sort by deadline; take each course; if the running time exceeds the current deadline, refund the longest course taken so far.

```go
func scheduleCourse(courses [][]int) int {
	sort.Slice(courses, func(i, j int) bool {
		return courses[i][1] < courses[j][1] // by deadline: commit to closer deadlines first
	})
	taken := &maxHeap{} // durations of courses currently taken
	time := 0
	for _, c := range courses {
		dur, deadline := c[0], c[1]
		time += dur
		heap.Push(taken, dur) // optimistically take it
		if time > deadline { // overran this deadline...
			time -= heap.Pop(taken).(int) // ...refund the longest course so far
		}
	}
	return taken.Len() // count survives every refund
}
```

**Why refunding the longest is optimal:** process deadlines in increasing order so any feasible prefix must fit within the current deadline. If adding a course overflows, *some* taken course must go; dropping the **longest** frees the most time while reducing the count by exactly one — it dominates dropping any other. The heap size after the pass is the maximum number of courses, because every refund keeps the count maximal and the time minimal. (Note the count never decreases: you push one, then maybe pop one.)

**Minimum Refueling Stops** ([LeetCode 871](https://leetcode.com/problems/minimum-number-of-refueling-stops/)) is the same idea in retroactive form: drive without stopping, *banking* every station you pass into a max-heap; only when you'd run dry do you "go back" and fuel at the biggest station you already passed.

```go
func minRefuelStops(target, startFuel int, stations [][]int) int {
	passed := &maxHeap{} // fuel available at stations we've driven past
	fuel, stops, i := startFuel, 0, 0
	for fuel < target {
		for i < len(stations) && stations[i][0] <= fuel {
			heap.Push(passed, stations[i][1]) // bank every reachable station, decide later
			i++
		}
		if passed.Len() == 0 {
			return -1 // can't reach the next station or target
		}
		fuel += heap.Pop(passed).(int) // retroactively stop at the biggest passed station
		stops++
	}
	return stops
}
```

**Why retroactive choice is safe:** you only need a stop when you're stuck, and at that moment the best possible stop is the largest fuel among stations you *could* have used — exactly the heap max. Deferring the decision until forced, then taking the global best available, minimizes the number of stops.

This is the unifying lens for the whole note: **a refund heap is the exchange argument you couldn't do statically, done dynamically.** When you can always retract your worst commitment cheaply, greedy stays correct even when individual choices look premature.

Problem set created:

- Course Schedule III ([LeetCode 630](https://leetcode.com/problems/course-schedule-iii/)): take all, refund the longest on overrun.
- Minimum Refueling Stops ([LeetCode 871](https://leetcode.com/problems/minimum-number-of-refueling-stops/)): bank stations, retro-fuel the biggest when stuck.
- "Maximize count under a budget / capacity" variants: optimistic take + max-heap refund.

Problem this creates: refunding works only because retracting the worst choice was *always enough* to restore feasibility. Some problems have no such cheap retraction — a locally worse choice is the *only* path to the global best. That is where greedy stops working entirely.

## 9. Know When Greedy Lies

**New move:** the most important staff skill — recognize the shape where *no* exchange argument exists, and switch to DP before you waste the interview on a wrong greedy.

![When greedy lies](assets/greedy-staff-interview-prep-go/greedy-vs-dp.svg)

**Coin Change** ([LeetCode 322](https://leetcode.com/problems/coin-change/)): fewest coins to make an amount. With US coins greedy works; with `{1, 3, 4}` and target `6`, greedy takes `4 + 1 + 1 = 3`, but `3 + 3 = 2` is optimal. Committing to the biggest coin destroyed the better whole, and there is no cheap refund that recovers it. You must explore all options:

```go
func coinChange(coins []int, amount int) int {
	const inf = 1 << 30
	dp := make([]int, amount+1) // dp[x] = fewest coins to make x
	for x := 1; x <= amount; x++ {
		dp[x] = inf
		for _, c := range coins {
			if c <= x && dp[x-c]+1 < dp[x] {
				dp[x] = dp[x-c] + 1 // try EVERY coin, keep the best — no early commitment
			}
		}
	}
	if dp[amount] >= inf {
		return -1
	}
	return dp[amount]
}
```

The failure signatures — memorize these as a checklist; if any fires, reach for DP:

| Signature | Why greedy breaks | Example |
|---|---|---|
| A locally worse choice enables a strictly better whole | No adjacent swap improves the optimum; the choice must be explored | Coin Change `{1,3,4}` for `6` |
| Choices interact non-locally (one pick changes others' value) | The greedy quantity isn't monotone, so "stays ahead" fails | 0/1 Knapsack |
| You'd need to undo *several* past choices to stay feasible | One refund isn't enough; the regret isn't a single pop | Partition into equal subsets |
| The objective is "count of ways" or "all configurations" | Greedy yields one path, not an aggregate | Most counting DP |

**The litmus test (matroid intuition):** greedy is provably optimal when the problem has the *exchange property* — any partial optimal solution can absorb the greedy choice and stay optimal (formally, the feasible sets form a matroid; activity selection, MST/Kruskal, and the comparator problems above all qualify). When the exchange property fails, you need DP's "try all branches and memoize." Fractional knapsack is greedy (you can take a slice — exchange holds); 0/1 knapsack is DP (all-or-nothing breaks the swap). Stating *which* side of this line a problem is on, and why, is a staff-level signal.

> Cross-link: once you've decided it's DP, the partition / subset-sum / coin-DP machinery lives in `dynamic-programming-partition.md` and `dynamic-programming.md`.

Problem this creates: you now have eight greedy machines and a boundary. The last beat compresses them into a recall index you can run in 30 seconds at the whiteboard.

## 10. The Recognition Playbook

**New move:** collapse everything above into a signal → move → proof table, plus the sentence you say out loud to earn the "can derive it" signal. This is the high-recall payload — revisit *this* section before an interview.

| Signal in the prompt | Move (beat) | Proof you must state | Canonical problems |
|---|---|---|---|
| Pick best among fixed-value items | Sort + one pass (1) | Exchange on the sort key | #455 #1710 #860 |
| Intervals/tasks must not clash | Sort by **end**, keep earliest finish (2) | Earliest finish leaves the most room | #435 #452 #253 |
| Two attributes fight; order unclear | Design the comparator (3) | Adjacent swap can't improve the optimum | #179 #406 |
| Min/max **extremes** bound the answer | Two pointers from the ends (4) | Moving the smaller side is free | #11 #881 |
| Progress = one number (reach/fuel) | Carry a frontier, extend it (5) | Greedy stays ahead of any strategy | #55 #45 #134 #763 #122 |
| Each item answers two directions | Two passes, merge with max (5) | Each pass is independently optimal | #135 |
| Build lexicographically best sequence | Monotonic stack, pop the worse (6) | Earlier position dominates; pop is bounded | #402 #316 |
| Take the best of a **growing** option set | Heap of live options (7) | Best-now weakly dominates future | #502 #767 #621 #1834 |
| An early take may break a later constraint | Regret heap: take all, refund worst (8) | Refunding the worst restores feasibility, count stays max | #630 #871 |
| A locally worse choice enables a better whole | **Stop — DP** (9) | No exchange property holds | #322 0/1-knapsack |

The 30-second interview script:

1. **Name the choice.** "At each step I'll choose ___."
2. **Name the order.** "I'll sort by ___ / carry the frontier ___ / heap on ___ — because that's what makes the choice local."
3. **State the proof tool.** "Exchange argument: any optimum's first different choice can swap to mine without loss." *or* "Stays ahead: my frontier is never behind any other strategy's."
4. **Probe the boundary.** "If a locally worse choice could enable a better whole, this is DP, not greedy — let me check a small adversarial case." (Try the `{1,3,4}` make-`6` style counterexample on *your own* approach before committing.)

If you can run those four lines on a new problem, you are doing greedy at the level the title promises — deriving the algorithm and its correctness, not pattern-matching from memory.

---

## Appendix: Complexity At A Glance

| Pattern | Time | Space | Dominated by |
|---|---|---|---|
| Sort + one pass (1–3) | `O(n log n)` | `O(1)`–`O(n)` | the sort |
| Two pointers (4) | `O(n log n)` sort + `O(n)` scan | `O(1)` | the sort |
| Frontier scalar (5) | `O(n)` | `O(1)` (or `O(n)` for two-pass arrays) | single scan |
| Monotonic stack (6) | `O(n)` | `O(n)` | the stack |
| Live heap (7) | `O(n log n)` | `O(n)` | heap ops |
| Regret heap (8) | `O(n log n)` | `O(n)` | sort + heap |

Everything greedy is bottlenecked by the ordering step — the sort or the heap. That is the tell that greedy is the *intended* solution: if a DP would be `O(n·amount)` or `O(n·W)` and the constraints make that too slow while `O(n log n)` fits, the setter is usually pointing you at a greedy exchange. Find the exchange argument, and the code is the easy part.
