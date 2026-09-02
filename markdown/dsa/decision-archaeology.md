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

## Beat 1 — Impose An Order, Then Walk Once

### Assign Cookies (LeetCode 455)

Each child `i` has a greed factor `g[i]`; each cookie `j` has size `s[j]`; a cookie contents a child iff `s[j] >= g[i]`, and each cookie serves at most one child. Maximize the number of content children.

**Attempt 1 — hand over whichever cookie is sufficient, in whatever order the data arrives.** The problem statement gives you a yes/no test (`s[j] >= g[i]`) and nothing else; the most literal way to use it is to walk children in the order given and, for each one, hand over the first cookie you find that passes the test. It's attractive because it directly implements the stated rule with no extra bookkeeping — no reason to sort if a single scan already answers "can this child be satisfied?"

Counterexample (verified): `g = [1, 2]`, `s = [2, 1]`. Processing the greed-1 child first and scanning cookies in their given order, `s[0] = 2` is the first sufficient cookie (`2 >= 1`) and gets handed over — leaving `s[1] = 1` for the greed-2 child, which is insufficient (`1 < 2`). One content child. The optimal assignment gives the size-1 cookie to the greed-1 child and the size-2 cookie to the greed-2 child: both content, 2. **Why the instinct is wrong:** "a cookie that satisfies this child" is true in isolation and says nothing about whether a *smaller* cookie would have satisfied the same child while leaving the larger one free for someone pickier later. Spending any sufficient cookie, instead of the smallest sufficient one, burns headroom a later child may specifically need.

**What survives: give the smallest sufficient cookie to the least-greedy unserved child.** Sort both arrays ascending and walk cookies from the smallest — the accepted solution from the tutorial:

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

One-line proof (from the tutorial): if an optimum ever gives a larger cookie to a child a smaller one could satisfy, swap in the smallest sufficient cookie instead — the freed larger cookie can only help a later, greedier child, never hurt.

**Remaining implementation details:**

- **Boundary — `>=`, not `>`.** The problem defines content as `s[j] >= g[i]`. Verified: `g = [1]`, `s = [1]` gives 1 content child under `>=` and 0 under `>`. Flipping the operator silently undercounts every exact match, with nothing to flag it — restate the rule from this problem's own wording, not from memory of a similar-sounding constraint.
- **Ties are safe, verified.** Duplicate greed values or duplicate cookie sizes: a 2,000-trial stress test that shuffles arrays before sorting (breaking whatever order ties happened to land in) never changed the final count. This holds because two children with equal greed impose the identical downstream constraint, and two cookies of equal size are interchangeable resources — genuinely safe, not just assumed safe.
- **Asymmetric supply resolves itself.** More cookies than children: the loop stops advancing once `child == len(g)`, extra cookies sit unused, no special case needed. More children than cookies: `child` simply never reaches `len(g)`, and the returned count is naturally capped by `len(s)`. A candidate who adds explicit guards for "what if we run out of cookies/children" is solving a problem the pointer loop already solves for free.
- **Domain.** `g[i]` and `s[j]` are guaranteed positive integers by the constraints, and the swap proof only ever compares relative size (`>=`) — it never uses sign or magnitude directly, so it would survive a hypothetical signed variant too. Worth saying out loud rather than silently assuming.

**Patterns surfaced:** P1 (handing over *a* sufficient cookie rather than *the smallest* sufficient one is the same intrinsic-vs-future-impact shape as sorting intervals by start or duration — "this satisfies the current need" ignores what it costs later), P5 (the `>=`/`>` boundary is a silent, crash-free wrong answer exactly like the arrows/intervals boundary, just without a lookalike problem to blame it on), P7 (tie-break safety confirmed by stress test, not just argued), P6 (sign-agnostic proof, stated explicitly despite the domain never requiring it).

### Maximum Units on a Truck (LeetCode 1710)

`boxTypes[i] = [numberOfBoxesᵢ, numberOfUnitsPerBoxᵢ]`; a truck can carry at most `truckSize` boxes *(a count, not a weight or volume)*. Choose which boxes to load to maximize total units.

**Attempt 1 — sort by each type's total units, load the richest type first.** "Which box type is worth the most, overall?" reads like exactly the question the problem is asking, so summing `numberOfBoxes × numberOfUnitsPerBox` per type and taking the biggest first feels like it's optimizing the right thing directly.

Counterexample (verified): `boxTypes = [[1,100],[3,40]]`, `truckSize = 3`. Type A (1 box, 100 units/box) totals 100; Type B (3 boxes, 40 units/box) totals 120 — higher, so total-value-first loads all of B: `3 × 40 = 120` units, truck full, A never touched. The true optimum (confirmed by brute force over every feasible box combination) is 180: take A's single 100-unit box, then 2 of B's boxes (`100 + 80`). **Why it fails:** total units per type conflates "how much this type is worth in aggregate" with "how much one unit of the truck's actual scarce resource — a box slot — is worth if spent here." The truck's constraint is boxes, not types; a type can have a huge total purely because it has many boxes, while being a poor use of any single slot.

**Attempt 2 — sort by number of boxes available, fill up with whichever type has the most boxes to offer.** A different intrinsic-property instinct: "maximize how full the truck gets" by grabbing whichever type has the deepest supply first.

Counterexample (verified): `boxTypes = [[1,100],[5,1]]`, `truckSize = 3`. Box-count-first loads the low-value, high-supply type: `min(3,5) × 1 = 3` units, truck full, the single 100-unit box never loaded. Brute-force optimum is 102 (the 100-unit box plus 2 of the 1-unit boxes). This is a genuinely separate mistake from Attempt 1, not a restatement of it — on this exact input, sorting by *total* units per type would have actually gotten the order right (100 > 5), since it's dominated by A's outsized total; box-count fails for its own reason, by optimizing "boxes loaded" instead of "units earned per box."

**What survives: units-per-box, descending.** It's the only field that measures what one slot of the truck's real constraint is worth, independent of how many boxes of that type exist or what they'd total:

```go
func maximumUnits(boxTypes [][]int, truckSize int) int {
	sort.Slice(boxTypes, func(i, j int) bool {
		return boxTypes[i][1] > boxTypes[j][1] // units per box, descending
	})
	units := 0
	for _, bt := range boxTypes {
		if truckSize == 0 {
			break
		}
		take := min(bt[0], truckSize)
		units += take * bt[1]
		truckSize -= take
	}
	return units
}
```

One-line proof: if greedy ever left a higher-density box unloaded while a lower-density box occupied a slot, swapping them frees at least as many units for no extra slots — so no loading can beat draining units-per-box top-down.

**Remaining implementation details:**

- **Capacity is a box count, not a weight.** `truckSize` bounds how many boxes fit, full stop — restate this before writing any code, since "truck capacity" alone reads ambiguously and a candidate primed by other packing problems (weight/volume budgets) could otherwise misread `unitsPerBox` as a per-box "cost" against that budget rather than the payoff being maximized.
- **Ties are safe, verified.** Two box types tied on units-per-box: checked both orderings of a tied pair against the same remaining capacity — identical total either way. Within a tie you're only trading capacity between two equally dense sources, so which one supplies which fraction of the slots spent on that tier never changes the sum.
- **Capacity exceeding total supply.** If `truckSize` is larger than every box across every type combined, the loop just runs to completion without ever hitting `truckSize == 0` — no special-casing required, same as Assign Cookies' asymmetric-supply case.
- **Magnitude.** `numberOfBoxes` and `numberOfUnitsPerBox` are bounded (≤1000, ≤1e6 respectively) — their product fits comfortably in Go's `int`. Worth a one-line sanity check even when it's obviously fine, rather than a habit of assuming it always is.

**Patterns surfaced:** P1 (both attempts are aggregate/intrinsic-property sorts — total value, raw supply — instead of the per-unit-of-scarce-resource rate; the same shape as Non-overlapping Intervals' start/duration mistakes, now on a packing problem instead of a scheduling one), P7 (tie-break safety directly checked, not assumed).

### Lemonade Change (LeetCode 860)

Customers pay $5, $10, or $20 for a $5 lemonade, in the order given; you start with no bills. Return whether every customer can be given correct change using only bills already collected.

The greedy *idea* here is close to unavoidable once you frame it as "give change using the bill that's least useful to keep" — but a candidate reaching for that framing doesn't automatically get *which* bill is least useful right on the first try, and the problem's real teeth are in a rule about $20s that's easy to miss even after the idea is right. Both are worth dissecting; this one leans implementation-heavy rather than manufacturing a second dramatic rejected idea where there isn't one.

**Attempt 1 — spend the fives, hoard the ten.** A five feels like the "small," disposable bill and a ten feels like the more valuable one worth holding onto — so the natural first policy is: whenever a $20 needs $15 back, prefer breaking it into three fives if you have them, and only fall back to a ten-plus-five when you don't.

Counterexample (verified): bills `[5,5,5,5,10,20,10]`. Correct policy (spend the ten first when possible): fives reach 4, the first `10` consumes one five (`fives=3, tens=1`); the `20` uses the available ten+five (`fives=2, tens=0`); the final `10` still has a five to spend. All five customers succeed. Hoard-the-ten policy: same first four steps get to `fives=3, tens=1` before the `20`; but now, since `fives=3` satisfies "three fives available," it spends three fives instead of the ten (`fives=0, tens=1` — unchanged), and the final `10` has no five left to give as change — fails. **Why the instinct is backwards:** a five can pay for either a $10-change or contribute to a $15-change; a ten can only ever be used for a $15-change. The ten is the *less* flexible bill despite looking more "valuable" by face value, so it should be spent first, not hoarded — the same intrinsic-property-vs-future-usefulness inversion as sorting intervals by start time instead of end time.

**What survives: always spend the least flexible usable bill first — prefer ten+five over three-fives.**

```go
func lemonadeChange(bills []int) bool {
	fives, tens := 0, 0
	for _, b := range bills {
		switch b {
		case 5:
			fives++
		case 10:
			if fives < 1 {
				return false
			}
			fives--
			tens++
		case 20:
			if tens >= 1 && fives >= 1 { // spend the inflexible ten first
				tens--
				fives--
			} else if fives >= 3 {
				fives -= 3
			} else {
				return false
			}
		}
	}
	return true
}
```

One-line proof: any run that spent three fives on a `20` while a ten+five was available can be rewritten to spend the ten+five instead — that swap only increases the fives on hand going forward, so it can never make a later customer fail sooner than the original run did.

**Remaining implementation details — this is where the problem's real difficulty lives:**

- **A $20 bill is never usable for change, period.** Change owed only ever comes in three sizes: $0 (paid with a $5), $5 (paid with a $10), or $15 (paid with a $20) — all strictly less than 20, so a $20 can never be part of any valid change combination, not even in principle. Practical consequence: a `twenties` counter is dead code for correctness; plenty of solutions carry one anyway (often to report a final register total the problem never asks for) — harmless if unused, but recognize it as unnecessary state rather than assuming it must matter somewhere.
- **Change is exact denominations, not a fungible sum — verified.** A candidate who tracks "total dollars available for change" instead of separate five/ten counts gets this wrong silently: on bills `[5,5,10,10,20]`, the denomination-aware algorithm correctly returns `false` (after two $10 sales, `fives=0, tens=2` — no way to assemble exactly $15 from two tens), while a naive running-total model (`5+5+10+10=30 ≥ 15`) wrongly returns `true`. The bug is invisible until you check actual bill counts instead of a sum.
- **$15 change has exactly two valid shapes: one ten + one five, or three fives — nothing else.** You cannot give two tens (wrong amount, and there's no bill to make up the missing $5 without going negative), and you cannot give a $20 back under any circumstance.
- **Boundary — first customer can already fail.** Verified: bills `[10]` and bills `[20]` each return `false` immediately, since the till starts with zero fives and neither branch has anything to spend.
- **Domain.** `bills[i]` is guaranteed to be one of `{5, 10, 20}` by the constraints; the code has no `default` case and needs none — but that's a fact about *this* problem's guarantees, not something to assume carries over to a variant with other denominations.

**Patterns surfaced:** P1 ("spend the five, hoard the ten" is the same intrinsic-face-value-vs-downstream-flexibility inversion seen in interval start/duration sorting and Max Units' total/box-count sorting — the naturally "bigger-feeling" bill is actually the less useful one to keep), P6 (the fungible-sum trap is a domain-assumption failure of a slightly different flavor than sign/distinctness — assuming a resource behaves as continuous currency when it's actually discrete, typed denominations that must decompose exactly; verified counterexample above rather than left as a hunch).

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

### Maximum Number of Events That Can Be Attended (LeetCode 1353)

Each event `i` is `[startDay, endDay]`; you may attend at most one event per day, and an event can be attended on *any single day* within its own range. Maximize the number of events attended.

**Attempt 1 — sort by start, attend the earliest free day in range.** This looks like a natural upgrade of Beat 2's activity-selection idea, not a regression from it: unlike Non-overlapping Intervals, this problem hands you extra freedom (attend any day in the window, not just a fixed point), so processing events in start order and greedily grabbing the first still-open day within each event's own range feels like it's using that freedom correctly — you're never "wasting" a day an event doesn't need.

Counterexample (verified): `C=[1,1], A=[1,3], B=[2,2]`. Sorted by start (ties between `C` and `A` don't rescue this — verified both tie orders give the same result): process `C` first, only option is day 1 → attend day 1. Process `A`, range `[1,3]`: day 1 taken, day 2 free → attend day 2. Process `B`, range `[2,2]`: day 2 taken → `B` cannot be attended. Total attended: 2. The true optimum attends all three: `C`→day 1, `B`→day 2, `A`→day 3 = 3. **Why it fails:** start order says nothing about *urgency*. `A` has a wide window and could easily have taken day 3 instead of day 2, but because it was processed before the narrower `B`, it grabbed a day `B` had no alternative for. This is the same mistake as Non-overlapping Intervals' Attempt 1 (P1) wearing a heap-shaped disguise — sorting by start still tells you nothing about how much room an item costs the *rest* of the schedule.

**What actually decides the day:** don't decide per-event, decide per-day. Sort by start so you know which events have "opened" by day `D`; keep a min-heap of the end times of every currently open, not-yet-attended event; each day, spend it on whichever open event has the earliest end — the one with the least room left to be postponed.

```go
type minHeap []int

func (h minHeap) Len() int           { return len(h) }
func (h minHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h minHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *minHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *minHeap) Pop() any {
	old := *h
	n := len(old)
	v := old[n-1]
	*h = old[:n-1]
	return v
}

func maxEvents(events [][]int) int {
	sort.Slice(events, func(i, j int) bool {
		return events[i][0] < events[j][0] // sort by START
	})
	h := &minHeap{} // ends of events that have opened but aren't attended yet
	count, i, n, maxDay := 0, 0, len(events), 0
	for _, e := range events {
		maxDay = max(maxDay, e[1])
	}
	for day := 1; day <= maxDay; day++ {
		for i < n && events[i][0] <= day {
			heap.Push(h, events[i][1]) // this event has opened
			i++
		}
		for h.Len() > 0 && (*h)[0] < day { // its window already closed unattended
			heap.Pop(h)
		}
		if h.Len() > 0 {
			heap.Pop(h) // spend today on whichever open event closes soonest
			count++
		}
	}
	return count
}
```

Verified against both official LeetCode examples (`[[1,2],[2,3],[3,4],[1,2]]` → 4, `[[1,4],[4,4],[2,2],[3,4],[1,1]]` → 4) and both counterexamples above (2, then 3).

**One-line proof:** on any day, if an optimal schedule spends it on an open event other than the earliest-ending one, swap them — the earliest-ending event has no day left beyond its own end to be rescheduled to, while the event optimal chose instead still has other days free in its wider remaining window, so the swap costs nothing.

**Remaining implementation details:**

- **Expiration boundary.** An event is still attendable on the day it ends, so the "discard as expired" check must be `end < day`, not `end <= day`. Verified: for `[[3,3]]`, the correct check attends it (count 1); flipping to `end <= day` discards it the instant it's pushed, before it can be popped and attended (count 0) — a silent off-by-one that loses every single-day event. This is P5's shape: the boundary has to be re-derived from *this* problem's own "attend on any day in range" statement, not assumed.
- **Safe tie among open events with equal end.** If two currently-open events share the same end value, it doesn't matter which the heap pops first — both have identical remaining flexibility (measured the only way that matters here, by end), so attending either today and leaving the other for a different day within its own window costs nothing. Same shape as P7's safe case (Non-overlapping Intervals' duplicate end times), not the unsafe one.
- **Domain — day range.** The day-by-day loop up to `maxDay` is only cheap because the problem constrains `endDay` to a small range. A variant with sparse events over a huge day range would need to sweep over event start/end points instead of every calendar day; the heap-by-end idea is untouched, but looping literally one day at a time is a scale assumption worth naming (P6), not a free lunch.

**Patterns surfaced:** P1 (sort-by-start recurs a third time, this time disguised by per-event day freedom), P5 (expiration boundary, verified), P7 (safe tie among equal-end open events), P6 (day-range domain assumption).

---

## Beat 3 — The Sort Key Is The Proof

### Largest Number (LeetCode 179)

Arrange a list of non-negative integers to form the largest possible concatenation.

**Attempt 1 — sort by integer value, descending.** Bigger numbers first is the obvious reading of "largest." Counterexample (verified), the classic LeetCode set `[3,30,34,5,9]`: sorted by value descending gives `34,30,9,5,3` → `"3430953"`. The concatenation-comparator order gives `9,5,34,3,30` → `"9534330"`, which is larger. **Why it's tempting and wrong:** integer value tells you how big a number is standing alone; it says nothing about what happens when two numbers' *digit strings* are glued together, which is the actual operation the problem asks you to optimize.

**Attempt 2 — sort by string value, descending (lexicographic, not concatenation-compared).** If value doesn't work because the operation is stringy, maybe just sort the strings directly. Counterexample (verified), same array `[3,30,34,5,9]`: plain lexicographic descending gives `"9","5","34","30","3"` → `"9534303"` — still wrong (correct is `"9534330"`). The failure is isolable to one pair: `"30"` vs `"3"`. Lexicographically `"3"` is a *prefix* of `"30"`, so `"3" < "30"` and descending string sort puts `"30"` before `"3"`. But by concatenation, `"3"+"30"="330"` beats `"30"+"3"="303"`, so `"3"` must come first. A minimal pair isolates the same bug (verified): `[9, 918]` → plain string sort (`"918" > "9"` lexicographically, same prefix issue) gives `"9189"`; concatenation-comparator gives `"9918"`, which is larger.

**What survives:** a comparator on the *concatenation itself* — this is the code the tutorial derives (Beat 3), reproduced here since this dissection doesn't diverge from it:

```go
func largestNumber(nums []int) string {
	strs := make([]string, len(nums))
	for i, n := range nums {
		strs[i] = strconv.Itoa(n)
	}
	sort.Slice(strs, func(i, j int) bool {
		return strs[i]+strs[j] > strs[j]+strs[i] // a before b iff "ab" > "ba"
	})
	if strs[0] == "0" {
		return "0"
	}
	return strings.Join(strs, "")
}
```

**One-line proof (pairwise exchange):** for any adjacent `a, b` with `ab < ba`, swapping strictly increases the result, so an optimal arrangement has no such inversion — exactly the order this comparator produces, and it is a valid total order (transitive), which is what makes "sort by it" well-defined at all.

**The staff-level nuance worth stating out loud:** neither wrong attempt is a broken comparator — plain integer order and plain lexicographic order are both perfectly valid, transitive total orders. The bug isn't "the sort is unstable" or "the comparator is malformed," it's that both attempts sort by the *wrong relation entirely*: a per-item property instead of the pairwise, concatenation-dependent relation the objective actually needs.

**Remaining implementation details:**

- **All-zero guard.** Verified: without the `strs[0] == "0"` check, `[0,0]` joins to `"00"` and `[0,0,0]` joins to `"000"` — both wrong (should be `"0"`). The comparator sorts zeros correctly (they're all tied); the leading-zero problem is purely a formatting step the comparator has no way to know about.
- **Domain — non-negative integers only.** The concatenation comparator has no notion of sign; the problem's own constraints (`0 <= nums[i]`) are load-bearing here, not incidental. A variant admitting negative numbers would need string concatenation to mean something about sign placement first, which this comparator was never built to handle — worth flagging (P6) rather than assuming the domain stays this clean.

**Patterns surfaced:** P1 (both wrong keys — face value, and the string read literally — are intrinsic per-item properties standing in for the pairwise relation the objective needs), P6 (non-negative-only domain).

### Queue Reconstruction by Height (LeetCode 406)

Each person is `[h, k]`: height, and the count of people taller-or-equal already standing in front of them. Reconstruct a queue satisfying every person's `k`.

**Attempt 1 — sort ascending (shortest first), insert each person at index `k`.** Ascending is the default direction every earlier beat trained you to reach for — cookies ascending, intervals by end ascending, heights would naturally follow. Nothing about "insert at index `k`" visibly screams that direction matters; `k` is just a number, and inserting each person at the exact slot their own `k` names looks correct by construction.

Counterexample (verified), the canonical input `[[7,0],[4,4],[7,1],[5,0],[6,1],[5,2]]`: sorted ascending and inserted at index `k` produces `[[7,0],[7,1],[5,0],[6,1],[4,4],[5,2]]`. Checking every person's actual count of taller-or-equal people in front: `(5,0)` at index 2 actually has 2 in front (needs 0); `(6,1)` at index 3 actually has 2 (needs 1); `(5,2)` at index 5 actually has 4 (needs 2) — three separate violations, not a one-off. The correct tallest-first order produces `[[5,0],[7,0],[5,2],[6,1],[4,4],[7,1]]` with zero violations. **Why it fails:** "insert at index `k`" only encodes "`k` taller-or-equal people in front" correctly if everyone already in the queue when you insert this person genuinely *is* taller-or-equal. Ascending order guarantees the opposite — everyone already placed is shorter-or-equal — so index `k` carries no relationship to the count it's supposed to represent. This is P3's shape: flipping the sort direction without re-deriving what the carried invariant (here, "everyone placed so far is `>=` me") means once you do.

**Attempt 2 — sort tallest-first (correct direction), but break height ties by `k` descending.** This is the trap the direction fix alone doesn't protect against, and it's the specific pitfall `pitfall-patterns.md`'s P7 entry names but had not yet shown a counterexample for. Sort tallest-first, ties by larger `k` first, insert at index `k`.

Counterexample (verified two ways):

- Minimal case, `[[6,0],[6,1],[5,0]]`: wrong tie-break sorts the two height-6 people as `[6,1],[6,0]`. Inserting `[6,1]` first, at index `k=1`, into an empty slice, runs the tutorial's exact Go insertion (`copy(res[k+1:], res[k:])`) with `k+1=2` against a length-1 slice — verified to **panic**: `runtime error: slice bounds out of range [2:1]`. It fails before even reaching the interesting downstream cases.
- Richer case, `[[7,0],[7,1],[6,1],[5,0],[5,2]]`, run against a clamping insert (Python's `list.insert`, standing in for any implementation that doesn't hard-fail on an out-of-range index): wrong tie-break produces `[[5,0],[7,0],[6,1],[5,2],[7,1]]`. Checking counts: `(5,2)` at index 3 actually has 3 taller-or-equal people in front, not the required `k=2` — silently wrong, no crash. The correct tie-break on the same input produces `[[5,0],[7,0],[5,2],[6,1],[7,1]]`, verified valid.

**Why it fails either way:** two people of equal height are *not* interchangeable here — the one with the smaller `k` must be placed (and therefore counted-in-front-of) before the one with the larger `k`, so the smaller-`k` person has to be inserted first. Getting that backwards either overruns the array outright (Go: loud crash) or plants a person at an index that quietly stops meaning what `k` says it means (a clamping language: silent corruption) — the exact two-flavored failure P7 warns about in the abstract, now with concrete inputs behind it.

**What survives — tallest-first, ties by smaller `k` first:**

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
		res = append(res, nil)
		copy(res[k+1:], res[k:])
		res[k] = p
	}
	return res
}
```

**One-line proof:** process tallest-first so that when person `p` is inserted, everyone already placed is `>= p` in height, making "taller-or-equal in front" exactly the count of already-placed people before `p` — index `k` is literally correct on insertion, and every later (shorter or equal-with-smaller-`k`) insertion leaves that count untouched.

**Remaining implementation details:**

- **Why `k` is always a legal index.** With the correct order, `k` counts already-placed people who are `>= p`; that count can never exceed the number of people placed so far, so `k <= len(res)` always holds and the insertion never runs off the end. That's precisely the invariant Attempt 2's tie-break breaks — a tied person with a larger `k` gets inserted before enough taller-or-equal people exist yet to justify it, which is exactly why the Go version panics rather than merely misbehaving.
- **True duplicates.** Two people with identical `[h, k]` (not just tied height) are safe to insert in either order relative to each other — they're not just tied on the sort key, they're indistinguishable in every way the algorithm looks at.
- **Complexity, not correctness.** Each insertion shifts the tail of the slice, so the pass is `O(n^2)` overall — fine at this problem's scale, worth naming explicitly rather than assuming it always will be.

**Patterns surfaced:** P3 (ascending-by-default without re-deriving the "everyone ahead is taller" invariant), P7 (unsafe tie-break — the counterexample this catalog entry was missing, now verified two ways: Go panic and silent index corruption).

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

### Boats to Save People (LeetCode 881)

`n` people with weights `people[i]`; each boat carries at most two people whose combined weight is `≤ limit`. Minimize boats.

**Attempt 1 — pair the heaviest with the heaviest.** The instinct: heavy people are the expensive cases, so clear two of them per boat whenever the weight allows, on the theory that doubling up the costly cases first saves the most boats.

Counterexample (verified): `people=[1,2,2,3], limit=4`. Sorted descending, heaviest-first pairing checks `3` against the *next* heaviest, `2`: `3+2=5>4`, doesn't fit, so `3` ships alone. Then `2+2=4≤4` pairs, and the last `1` ships alone. Three boats: `{3},{2,2},{1}`. But checking `3` against the *lightest* remaining person instead — `3+1=4≤4` — fits, freeing `2+2` to pair as well: two boats, `{1,3},{2,2}`. **Why the instinct was tempting and wrong:** pairing heavy-with-heavy never even considers the lightest person as a candidate partner for the heaviest — but the lightest person is exactly the one most likely to fit inside the remaining weight budget.

**Attempt 2 — apply the two-pointer template without sorting.** Container With Most Water already taught "put a pointer at each end, retire one side each step" as a shape; it's tempting to bolt that shape directly onto the input array as given.

Counterexample (verified): `people=[4,2,3]` (unsorted), `limit=5`. Running the extremes template on this order: `l=0(4), r=2(3)`: `4+3=7>5`, no fit, `r--`. `l=0(4), r=1(2)`: `4+2=6>5`, no fit, `r--`. `l=0,r=0`: solo boat. Three boats, everyone alone. Sorted first — `[2,3,4]` — `l=0(2), r=2(4)`: `2+4=6>5`, no fit, `r--`. `l=0(2), r=1(3)`: `2+3=5≤5`, fits: two boats, `{2,3},{4}`. **Why it fails the same way as Attempt 1:** the safety proof for "heaviest ships regardless, pair with the lightest available" only holds if `l` and `r` actually track the current lightest and heaviest remaining. Without sorting, they're just the first and last array *positions* — a property with no relationship to weight.

**The idea that survives: sort, then pair extremes.**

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

The full exchange-argument proof is in `greedy-staff-interview-prep-go.md` Beat 4. The one-line version: the heaviest person ships on some boat regardless of what greedy does, so giving them the lightest available companion is never worse — any other partner is heavier and would fit at most as often.

**Remaining implementation details:**

- **`l == r` boundary.** No special-casing is needed for the last unpaired person. Verified on `[2,2,2], limit=4` → 2 boats (`{2,2},{2}`), matching brute force: whether `people[l]+people[l] <= limit` evaluates true or false when `l==r`, `boats++` fires exactly once and the loop terminates either way — the self-comparison is a no-op, not a double-count.
- **Fits-exactly boundary.** `2+3=5<=5` at `limit=5` counts as fitting (verified above) — "at most `limit`" means equality is a fit, not an overflow. State this from the problem's own wording rather than assuming it, the same discipline as the interval/arrow boundary.
- **Tie safety.** `[3,3,3,3], limit=6` → verified 2 boats. Equal weights are fully interchangeable for every later pairing decision — safe by the same logic as duplicate end times in Non-overlapping Intervals.
- **Domain assumption made explicit.** LeetCode guarantees `1 <= people[i] <= limit`, so every person alone always fits their own boat — the algorithm never needs to handle "infeasible." If that constraint were dropped, the code wouldn't fail loudly; it would silently ship an overweight person solo anyway, which is worth stating out loud rather than assuming.

**Patterns surfaced:** P8 (both attempts are mechanical reuse of a memorized two-extremes template without re-deriving what licenses each move — Attempt 1 never considers the lightest person as a candidate partner at all, Attempt 2 borrows the pointer *mechanics* without carrying over the sortedness *precondition* that makes `l`/`r` mean lightest/heaviest in the first place); P5 (the `<=` "at most" boundary, restated from this problem's own wording, not assumed); P7 (tie-safe: equal weights are interchangeable); P6 (domain assumption — `people[i] <= limit` — made explicit instead of silently relied on).

---

## Beat 5 — Carry The Frontier (Greedy Stays Ahead)

### Jump Game (LeetCode 55)

Array `nums`; from index `i` you may jump ahead any amount from `0` to `nums[i]`. Can you reach the last index?

**Attempt 1 — always take the longest jump available from wherever you're standing.** This reads like the definition of greedy itself: from your current position, cover as much ground as the array lets you, right now, and repeat.

Counterexample (verified): `[2,3,1,0,4]`. From index 0, the longest jump (`nums[0]=2`) lands at index 2. From index 2, the longest jump (`nums[2]=1`) lands at index 3. `nums[3]=0` — stuck, and index 3 isn't the last index (4). "Always jump farthest" reports unreachable. But the array *is* reachable: index 0 → index 1 (a jump of 1, not the max of 2) → `nums[1]=3` lands exactly on index 4. A brute-force BFS over all jump choices confirms the true answer is reachable; the always-longest-jump walk is simply wrong.

**Be honest about what this shows:** it would be easy to assume "always jump farthest" is at least *safe* for the yes/no reachability question, even if it turns out to be the wrong tool for counting jumps (Jump Game II, next). That assumption is false — the counterexample above breaks feasibility outright, not just optimality. The mechanism: taking the single longest jump commits you to one landing site per step and never revisits that choice. It can't see that a shorter jump might open access to a better next jump, because it never considers any index it didn't literally land on.

**What actually works: track the farthest reachable index as a running frontier, and fail the instant the scan outruns it.**

```go
func canJump(nums []int) bool {
	reach := 0
	for i, n := range nums {
		if i > reach {
			return false
		}
		reach = max(reach, i+n)
	}
	return true
}
```

**One-line proof:** because jumps can be any length from `0` up to `nums[i]` (not just the max), the reachable set after scanning index `i` is always the contiguous prefix `[0, reach]` — so `reach` alone, not which specific index you'd "actually" stand on, fully characterizes what's reachable so far.

**Remaining implementation details:**

- **No explicit final check.** The function never tests `reach >= len(nums)-1` after the loop — that's not a missing check. By the time the scan reaches the last index, the `i > reach` guard has already forced `reach >= len(nums)-1`, or the function has already returned `false`. Completing the loop *is* the proof.
- **`nums[i] == 0` at a non-last index is not automatically fatal.** `[2,0,0]`: `reach` is already `2` after `i=0`, so the zeros at indices 1 and 2 never need to extend it — verified reachable. The failure mode is specifically running out of frontier before running out of array, not merely touching a zero.
- **Single-element array.** `reach` starts at `0`, already equal to the (only) last index — trivially `true`, no jump logic executes.
- **Domain.** LeetCode's bounds keep `nums[i] >= 0`, and the proof never needs more than that: a zero-length jump leaves `reach` unchanged, never shrinks it. Worth stating explicitly rather than assuming, per the sign-agnostic-proof habit.

**Patterns surfaced:** P11 (choosing the single longest jump instead of carrying the whole reachable frontier forward — confirmed in its sharper, count-minimizing form in Jump Game II below).

### Jump Game II (LeetCode 45)

Same array and jump rule; minimize the number of jumps to reach the last index (the input is guaranteed reachable this time).

**Attempt 1 — the same "always take the longest jump" instinct, now measured for jump count.** Jump Game I already showed this rule can misjudge reachability outright; a candidate moving to this problem next might reasonably think "fine, this array is guaranteed reachable, so at least the feasibility failure mode is off the table — just count how many maximal jumps it takes."

Counterexample (verified): `[2,3,1,1,4]`. Always-jump-farthest: index 0 (`nums[0]=2`) → index 2 (jump 1); index 2 (`nums[2]=1`) → index 3 (jump 2); index 3 (`nums[3]=1`) → index 4, the last index (jump 3). Total **3 jumps**. The true minimum, confirmed both by BFS and by the frontier trace below, is **2**: index 0 → index 1 (`nums[1]=3`) → index 4 directly. Jumping to index 2 is locally maximal from index 0, but it never considers that the shorter jump to index 1 sets up a far better second jump — "always jump farthest" only ever samples the specific indices it lands on, and index 1 isn't one of them.

**The idea that survives: don't jump from a landed-on index — track the farthest reach the whole current *level* can set up, and commit only when the level is exhausted.**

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

**One-line proof:** `farthest` is the maximum index reachable with one more jump than the previous level, taken across *every* index in that level, not just the one a mechanical walk would have landed on — so no strategy reaches farther with the same jump count.

**Remaining implementation details:**

- **Loop bound `i < len(nums)-1`, not `i <= len(nums)-1`, and it's a correctness requirement, not an optimization.** Verified on `[1,2]`: excluding the last index gives the correct answer of 1 jump. Including it (`i < len(nums)`) makes `i == curEnd` fire a second time once `i` reaches the last index (which was already the destination), overcounting to 2. You never need to jump *from* the index you're trying to reach.
- **The function silently trusts LeetCode 45's own guarantee that the array is reachable, and doesn't check it.** Verified on `[1,0,0,0]` (unreachable — Jump Game I would report `false` on this exact array): the function above still returns a jump count of `2` with no error signal, because `curEnd` simply stalls at `1` forever and the loop just stops. Feed this function an input that violates the problem's stated precondition and it doesn't fail loudly — it fails silently with a plausible-looking wrong number.
- **Ties inside a level are free.** Multiple indices can tie for the same `farthest` value within one level; since only the *value* is carried forward (never which index produced it), the tie costs nothing — unlike a tie on a sort key that feeds a later positional decision.

**Patterns surfaced:** P11, confirmed in its sharper, count-minimizing form — the earlier reachability failure in Jump Game I was already a symptom of the same mechanism (collapsing a frontier into one committed path), and here it costs an extra jump instead of costing the answer outright. P6 — the unchecked reachability precondition is exactly "assume the input is nice because the problem said so," with nothing in the code to catch it if that assumption is ever violated by a variant.

### Gas Station (LeetCode 134)

`n` gas stations in a circle; `gas[i]` fuel gained arriving at station `i`, `cost[i]` fuel spent leaving it for the next station. Starting with an empty tank at some station, find the unique starting index that lets you complete the full circuit without the tank ever going negative, or `-1` if none exists.

**Attempt 1 — brute force: try every starting station, simulate the full lap.** Correct — it's essentially the problem statement executed literally — and worth doing first if only mentally, since it defines what "the answer" means before any shortcut gets checked against it. `O(n^2)`, too slow at scale; the reason to look further, not proof a better method exists.

**Attempt 2 — guess the station with the largest individual surplus `gas[i]-cost[i]`.** Tempting: if one station obviously nets more fuel than any other, starting there feels like giving yourself the biggest possible head start.

Counterexample (verified): `gas=[3,3,2,0]`, `cost=[1,0,5,2]` → per-station surplus `[2,3,-3,-2]`. Station 1 has the largest single surplus (`3`), but starting there fails: tank goes `3 → 0 → -2`, negative before completing the lap. The true (and — by brute force — unique) valid start is station 0, with the *smaller* surplus of `2`: tank goes `2 → 5 → 2 → 0`, never negative. A station's own surplus measures what that station contributes in isolation; it says nothing about how the deficit *elsewhere* in the circuit lines up against the fuel you've accumulated by the time you reach it. This is the same shape as sorting intervals by start or duration: an intrinsic, easy-to-read field standing in for the field that actually measures effect on the rest of the problem.

**Attempt 3 — track a running net balance and reset on failure, but reset at the failing station itself (`i`), not the next one (`i+1`).** Having ruled out "guess the best single station," the natural next move is a running scan with a reset — and the natural first guess for *where* to reset is the station that just failed.

Counterexample (verified): `gas=[1,5,5]`, `cost=[4,0,4]` → diffs `[-3,5,1]`. Scanning from station 0: tank after station 0 is `0-3=-3 < 0`. Resetting *at* station 0 (rather than station 1) sets `start=0`, tank back to `0`; the rest of the scan (`+5`, `+1`) never goes negative again, so the algorithm confidently reports `start=0`. But station 0 is exactly the station that just proved the tank can't survive leaving it — brute force confirms it is not a valid start (fails on the very first leg), and the only valid start is station 1. **Why `i+1` and not `i` is the safe reset:** the argument that licenses skipping candidates is "no start in `[previous restart, i]` can survive past `i`" — that range *includes* `i` itself. Restarting at `i` retries a station the failure just indicted.

**Attempt 4 — track cumulative gas collected instead of the cumulative net balance.** Another natural first draft of the running check: instead of accumulating `gas[i]-cost[i]`, accumulate raw gas collected so far and compare it only against the *current* leg's cost (`cumGas < cost[i]`), on the theory that "have I collected enough fuel for this leg" is the thing that matters station by station.

Counterexample (verified): `gas=[3,5,4]`, `cost=[3,6,2]` → diffs `[0,-1,2]`. The correct net-balance scan goes negative right after station 1 (`0 + -1 = -1`) and resets there, landing on `start=2` — confirmed the unique valid start by brute force. The cumulative-gas-vs-current-leg check never fires: cumulative gas is `3, 8, 12` against costs `3, 6, 2` at each step — always `>=` — so it reports `start=0`, a station that brute force shows fails on the very first leg (`0-3=-3<0`). Comparing supply to a single leg's cost never sees the multi-leg net deficit that actually strands the tank.

**The idea that survives: one running net balance, reset to `i+1` the instant it goes negative.**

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

**One-line proof (restated from the tutorial):** if the tank goes negative reaching station `i+1`, every later candidate start in `[start..i]` has *strictly less* accumulated fuel at `i+1` than the one that just failed, so all of them fail too — they can be skipped as a block, and if the global total is non-negative, the surviving `start` is the unique answer.

**Remaining implementation details:**

- **`total < 0`, not `total <= 0`.** Verified on the Attempt 2 counterexample itself: `gas=[3,3,2,0]`, `cost=[1,0,5,2]` has diffs summing to exactly `0`, and a valid start genuinely exists (station 0, tank sequence `2,5,2,0`, never negative). A `<= 0` guard would wrongly report `-1` on a circuit that exactly breaks even.
- **`return start` looks like it risks an out-of-bounds index (`start == len(gas)`) if the very last station is what triggers the final reset — verified it can't actually happen.** `start` can indeed equal `n` after the loop (confirmed by exhaustive small search, e.g. `gas=[0,0]`, `cost=[3,4]` ends with `start=2=n`), but every case found has `total < 0` in exactly that situation, so the `total < 0` guard always intercepts it first. `return start` (no modulo) only ever executes when `start` is a valid in-bounds index — worth confirming explicitly rather than trusting it by luck.
- **Guaranteed uniqueness is a promise about test data, not a mathematical law of any `gas`/`cost` pair.** Constructing counterexamples above surfaced instances with genuinely more than one valid start (e.g. `gas=[0,5,6]`, `cost=[3,2,0]` has two: stations 1 and 2). LeetCode 134's own statement guarantees the answer is unique *when a solution exists*; that's a constraint on the inputs the judge will feed you, not a property the algorithm proves. Good to say out loud rather than assume it's structurally impossible.

**Patterns surfaced:** P1 — a single station's own surplus is an intrinsic property, exactly the shape "sort by start" and "sort by duration" already failed on: it doesn't measure how the running balance across the *whole* tour starting there behaves. P3 — both Attempt 3 (reset index off by one) and Attempt 4 (wrong accumulated quantity) are the same underlying mistake as the interval half-reversal: carrying a piece of state (a frontier, a reset point) forward across a step without fully re-deriving what it has to mean at that step. Attempt 3 gets the *index* of the reset wrong; Attempt 4 gets the *quantity* being reset wrong — same failure to re-derive, two different places it can bite.

### Candy (LeetCode 135)

Each child in a line has a rating; every child gets at least one candy, and any child rated higher than an immediate neighbor must get strictly more candies than that neighbor. Minimize total candies.

**Attempt 1 — one left-to-right pass, only the left neighbor.** Processing a line left to right is the default scan direction, and it handles half the rule for free: `candies[i] = candies[i-1]+1` if `ratings[i] > ratings[i-1]`, else `1`. It looks complete because every child gets *some* comparison made about them.

Counterexample (verified): `ratings = [1,2,3,2,1]`. The left-only pass gives `[1,2,3,1,1]`, total 8 — invalid: index 3 has a higher rating than index 4, but `candies[3] == candies[4] == 1`, so the right-neighbor rule is silently unchecked. Running the mirror version — a right-to-left pass that only obeys the right neighbor — gives `[1,1,3,2,1]`, also total 8, this time violating the *left*-neighbor rule at index 1. Same failure, opposite side, same wrong total. **Why it fails:** a rating sequence encodes two independent constraints per child (versus left, versus right); a single directional sweep can only enforce the constraint whose direction matches the sweep, because at the moment child `i` is finalized, the sweep hasn't looked at whichever neighbor lies in the *other* direction yet. The correct total is 9 (`[1,2,3,2,1]`).

**Attempt 2 — patch it by peeking at the right neighbor's rating inside the same left-to-right pass.** Tempting because ratings themselves are fully visible up front — nothing stops you from reading `ratings[i+1]` while standing at `i`. The gap is subtler: what the rule actually needs is the *candy count* the right neighbor will end up with, and that count can depend on an entire run further to the right that hasn't been walked yet.

Counterexample (verified): `ratings = [5,4,3,2,1]`, a straight descending run. Peeking only tells you "my rating beats the next one," so the natural patch is `candies[i] = max(candies[i], 2)` whenever that holds. That produces `[2,2,2,2,1]`, total 9 — invalid: index 0 has the highest rating in the whole array yet ties three of its neighbors at 2 candies. The correct pass gives `[5,4,3,2,1]`, total 15: the required bump cascades the full length of the descending run, and that cascade is exactly the information a single forward pass can't have about a run it hasn't traversed in the direction that reveals it.

**The idea that survives: satisfy each direction in its own pass, merge with `max`.**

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
			candies[i] = max(candies[i], candies[i+1]+1)
		}
		sum += candies[i]
	}
	return sum
}
```

One-line proof: each pass independently produces the smallest assignment satisfying *its* direction's chain of inequalities, and the elementwise `max` of two numbers each already `≥` what one constraint requires is still `≥` that constraint — so the merge can't reintroduce a violation in either direction, and it's minimal because dropping either pass breaks the constraint that pass alone guaranteed.

**Remaining implementation details:**

- **Merge must be `max`, not overwrite.** Verified: on `ratings = [1,2,3,2]`, replacing the merge with an unconditional overwrite (`candies[i] = candies[i+1]+1` whenever `ratings[i] > ratings[i+1]`) gives `[1,2,2,1]`, total 6 — invalid, because the right-to-left pass clobbers the left-to-right result at index 2 (rating 3, needed `>` index 1's rating-driven count of 2) with a smaller value taken only from the right side. The correct merge gives `[1,2,3,1]`, total 7.
- **Plateaus reset to 1 in both directions.** Verified: `ratings = [1,2,2,2,1]` gives `[1,2,1,2,1]`, total 7, valid — equal adjacent ratings never trigger an increment in either pass (the comparison is strict `>`), so an interior run of ties always resets to 1, exactly as the rule requires.
- **Sign-agnostic.** Verified with negative and mixed-sign ratings, e.g. `[-3,-1,-2,-1,-3] -> [1,2,1,2,1]` (valid) and `[-5,5,-5] -> [1,2,1]` (valid): the proof only ever compares two ratings' relative order, never their sign, so shifting the whole array changes nothing.

**Patterns surfaced:** P10 (new — see `pitfall-patterns.md`: a one-directional pass can't certify a bidirectional constraint; confirmed a second time in Partition Labels below, which is what earned it the catalog slot), P6 (sign-agnostic, verified).

### Partition Labels (LeetCode 763)

Split string `s` into as many contiguous parts as possible such that each letter appears in at most one part; return the part lengths in order.

**Attempt 1 — cut the moment a repeat shows up.** "Partition" suggests closing a chunk as soon as it looks self-contained, and the most visible signal that a chunk might be done is seeing a letter you've already placed in it reappear — that feels like confirmation, not a warning. So: track the set of letters seen since the last cut; the instant the current character is already in that set, close the segment right there and start fresh.

Counterexample (verified): `s = "abab"`. The naive rule gives segments `["aba", "b"]` (sizes `[3,1]`) — but `'b'` occurs at index 1, inside the first segment, and again at index 3, inside the second. `'b'` is split across two parts, which isn't merely suboptimal, it isn't even a valid answer under the problem's own definition of a partition. The correct approach — extend the segment's end to the *last* occurrence of every letter seen, not just react to the first repeat — computes `end = max(last['a']=2, last['b']=3) = 3` from the first character onward, keeping the whole string as one segment, size 4.

**Why it fails:** the naive rule decides "this segment is closed" from only what's happened so far (has this letter repeated once); the actual correctness condition is about the future (will this letter, or any letter now inside the segment, appear again later). Those are different questions, and only the first is answerable by a scan that hasn't looked ahead.

Scaled up (verified) on the canonical exercise string `"ababcbacadefegdehijhklij"`: the correct partition is `[9,7,8]` (three segments, sum 24). The same first-repeat rule fragments it into ten pieces, `[3,3,3,6,1,4,1,1,1,1]` (sum 24 too — the total length survives, only the *placement* of cuts is wrong), and six distinct letters (`a`, `b`, `c`, `e`, `i`, `j`) end up split across two fragments each. This isn't a rare edge case; it's what naive cutting does to nearly every letter that recurs more than once.

**The idea that survives: precompute every letter's last occurrence first, then extend the segment's end to cover it.**

```go
func partitionLabels(s string) []int {
	last := make(map[byte]int, 26)
	for i := 0; i < len(s); i++ {
		last[s[i]] = i // overwritten on every later sighting -> ends up the LAST index
	}
	var sizes []int
	start, end := 0, 0
	for i := 0; i < len(s); i++ {
		if last[s[i]] > end {
			end = last[s[i]]
		}
		if i == end {
			sizes = append(sizes, end-start+1)
			start = i + 1
		}
	}
	return sizes
}
```

One-line proof: `end` is, at every step, the last index any letter currently inside the segment can possibly reappear at, so the segment cannot safely close before `i` reaches it (a letter still ahead), and it never needs to extend past it either (by definition nothing inside reappears after `end`) — `i == end` is simultaneously the earliest safe cut and the latest necessary one.

**Remaining implementation details:**

- **Off-by-one on segment length (verified).** Dropping the `+1` in `end-start+1` — on `"abab"` this silently returns `[3]` instead of `[4]`. A cheap sanity check worth keeping in mind: returned sizes must always sum to `len(s)`; `[3]` on a 4-character string fails that instantly.
- **The duplicate-end tie from Non-overlapping Intervals structurally can't happen here (verified).** In that problem several intervals can share the same end value, and P7 asks whether that tie is safe. Here it isn't even a live question: two distinct letters can never share the same last-occurrence index, because each index in the string holds exactly one character — `last[]` is automatically injective over the letters present. A 100,000-trial random search over a 7-letter alphabet found zero counterexamples, which is really just the pigeonhole principle rather than luck.
- **Domain: array-vs-map sizing.** A `[26]int` for `last` assumes lowercase-only input, matching LeetCode's stated constraint; a broader alphabet (uppercase, digits, Unicode) needs the map above or a wider array — worth stating the assumption explicitly, since the fixed-array version fails silently (out-of-range or wraparound) the instant the input constraint is loosened, not with an obvious crash tied to the actual bug.

**Patterns surfaced:** P10, confirmed a second time — the promotion trigger for that catalog entry. P7 (checked, doesn't apply — the tie scenario is structurally impossible in this problem, confirmed by pigeonhole, not just untested).

### Best Time to Buy and Sell Stock II (LeetCode 122)

`prices[i]` is the price on day `i`. Unlimited buy/sell transactions are allowed (must sell before buying again, no overlap). Maximize total profit.

This one is less a "wrong idea, then a righter idea" arc and more a single durable misapplication — the real difficulty is recognizing that the previous problem's algorithm doesn't transfer, not debugging an implementation.

**Attempt 1 — carry over Stock I's single buy-low/sell-high pair.** LeetCode 121 (one transaction) trains the instinct: track a running minimum, take `max(best, price - minSoFar)`. Problem 122 changes exactly one clause in the prompt ("as many transactions as you like") and a candidate skimming the diff reasonably assumes the same one-pass, one-pair machine still applies, just now allowed to run more than once if it wants to — without registering that "allowed to transact more" can mean the *optimal* answer actually requires multiple separate pairs, not just permits them.

Counterexample (verified): `prices = [1,5,3,6]`. Stock I's algorithm finds one best pair: buy at 1, sell at 6, profit 5. But two smaller, non-overlapping transactions — buy at 1 sell at 5 (profit 4), buy at 3 sell at 6 (profit 3) — total profit 7, strictly better. A brute-force unlimited-transaction DP over the same array confirms 7 is the true optimum, not merely an alternative. The single-pair instinct leaves money on the table whenever the price path has more than one separate up-run, because it can only ever encode one buy and one sell no matter how many profitable climbs sit between them.

Sharper version (verified): `prices = [7,1,5,3,6,4]` — LeetCode's own sample input for problem 121, where the documented answer is 5 (buy at 1, sell at 6). Run the unlimited-transaction view on the exact same array and the true optimum is 7 (buy at 1 sell at 5, buy at 3 sell at 6). Same gap, same shape, on the one array most candidates already have memorized — which is exactly why this wrong turn is durable: it isn't a random miss, it's the sample input for a more restrictive sibling problem.

**The idea that survives: pocket every positive day-over-day delta.**

```go
func maxProfit(prices []int) int {
	profit := 0
	for i := 1; i < len(prices); i++ {
		if prices[i] > prices[i-1] {
			profit += prices[i] - prices[i-1] // pocket every positive day-over-day delta
		}
	}
	return profit
}
```

One-line proof (telescoping): any contiguous up-run `p_a < p_{a+1} < ... < p_b` that a single buy-at-`a`/sell-at-`b` transaction captures as `p_b - p_a` is exactly the sum of that run's daily deltas `(p_{a+1}-p_a) + ... + (p_b-p_{a+1})`, so summing every daily uptick matches the best possible transaction over *every* run simultaneously at no extra cost (transactions are free and unlimited), and downward deltas are free to skip since nothing obligates holding through a decline.

**Remaining implementation details:**

- **Flat/equal consecutive prices are harmless (verified).** `[3,3,3] -> 0`, matching the unlimited-transaction DP optimum of 0 — the strict `>` treats a zero delta as "don't transact," which is correct since there's nothing to capture.
- **Sign-agnostic (verified).** `[-5,-1,-3,4] -> 11` and `[5,-5,10,-10,20] -> 45`, both matching brute-force unlimited DP exactly. The proof only ever compares adjacent prices' relative order, never their sign.
- **Domain-assumption creep.** The greedy assumes transactions are free and instantaneous — sell today, buy again today, no cost, no delay. Add a per-transaction fee (LeetCode 714) and the telescoping proof breaks: decomposing one run into many daily trades now pays the fee on every trade, so splitting a run stops being free and "sum every positive delta" can overpay relative to the fee-adjusted optimum, which needs DP over a hold/cash state net of fee. Add a one-day cooldown after selling (LeetCode 309) and it breaks differently: the greedy assumes you can rebuy the very next day, and cooldown forbids exactly that, so it can propose an infeasible sequence of trades. Both variants exist specifically to falsify "sum every positive delta" — a reminder to state the free-instant-unlimited-reentry assumption out loud before reusing this code on a same-family problem.

**Patterns surfaced:** P5 (a broadening candidate, not yet a second confirmed instance — see `pitfall-patterns.md`'s note on this problem: importing an entire sibling algorithm wholesale, not just a boundary operator), P6 (sign-agnostic, verified).

---

## Beat 6 — Build It, Then Take It Back

### Remove K Digits (LeetCode 402)

Remove exactly `k` digits from `num` to form the smallest possible integer (no leading zeros in the output; `"0"` if everything is removed).

**Attempt 1 — remove the `k` digits with the largest face value, wherever they sit.** The instinct: the biggest digits are what's inflating the number, so cut the biggest ones, wherever they happen to be, and keep everything else in order.

Counterexample (verified): `num="1432219", k=3`. The three largest-value digits are `9,4,3` (indices 6, 1, 2). Removing them leaves `1,2,2,1` = `"1221"`. The accepted algorithm produces `"1219"`, and `1219 < 1221`. **Why it's tempting and wrong:** value alone doesn't measure how much of the *remaining* number a digit's removal actually shrinks — position does. The `9` sits in the least-significant slot already; removing it buys nothing, since nothing downstream depended on it being gone. A smaller-valued `2`, sitting immediately before an even smaller digit, is the one whose removal collapses a *higher* place value — exactly what a face-value-only rule can't see.

**Attempt 2 — remove from a fixed position (say, the last `k` digits).** Quickly dismissed once stated: it never looks at digit value at all. Counterexample (verified): same input, `"1432219"[:4] = "1432"` — far larger than `"1219"`, because the actual value-inflating digits (`4`, `3` near the front) are never touched.

**Attempt 3 — closer miss: right data structure, wrong direction.** Build a *non-increasing* stack — pop the top whenever it's *smaller* than the incoming digit, keeping large digits parked at the front.

Counterexample (verified): same input, this produces `"4329"`. Tracing it: at `i=1` (`'4'`), the leading `'1'` is smaller than `'4'`, so the rule pops it — already backward, discarding a small leading digit to make room for a bigger one. **Why this is a sharper mistake than Attempt 2:** the stack shape and the "conditionally undo an earlier choice" idea are both right; only the comparison direction is flipped, and flipping it without re-deriving which direction shrinks the number silently produces the correct *stack* for the "largest number" variant of this problem, not this one.

**The idea that survives: non-decreasing stack, pop bigger digits while budget remains.**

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

The full positional-exchange proof is in `greedy-staff-interview-prep-go.md` Beat 6. The one-line version: a smaller digit in an earlier (higher place-value) position dominates everything to its right, so trading a later smaller digit for an earlier bigger one can never be wrong, and `k` bounds how much regret is available.

**Remaining implementation details:**

- **Leading zeros survive the pass.** Verified `"10200", k=1` → the stack pass yields `"0200"`, stripped to `"200"` (matches brute force). The strip happens *after* the stack finishes, not during — a digit that's a leading zero mid-pass may still be a valid interior digit once earlier digits are popped.
- **Fully consumed output.** Verified `"100", k=1` → stack pass gives `"00"`, which strips to `""`; the code must special-case this back to `"0"`, not return an empty string.
- **`k` larger than what the scan consumes.** Verified `"10", k=2` → everything removed → `"0"`.
- **Leftover budget on an already-ascending run.** Verified `"12345", k=2` → nothing pops during the scan (no digit is ever smaller than the one before it), so the entire budget survives to the trailing `stack[:len(stack)-k]` trim, correctly dropping the two largest (last two) digits → `"123"`.

**Patterns surfaced:** P1 (Attempt 1 is the digit-string version of "sort/pick by an intrinsic property instead of by its effect on what's left" — a digit's contribution to the final value is a function of its *position*, not its face value, and removing by value alone throws that away); P3 (Attempt 3 is a half-reversal — the pop comparison flipped from `>` to `<` without re-deriving which direction the objective licenses, the same shape as the descending-sort-without-redefining-the-frontier mistake in Non-overlapping Intervals, just one level down inside a stack instead of a sort).

### Remove Duplicate Letters (LeetCode 316)

Remove duplicate letters from `s` so each distinct letter appears exactly once in the result, relative order is preserved, and the result is the lexicographically smallest string achievable under those constraints.

This one isn't a dramatic wrong-idea story — coming straight off Remove K Digits, "build on a stack, pop to retract an earlier bad choice" is already the obvious first move, and it's *almost* right. The real difficulty is entirely in-implementation: two guards this problem needs that Remove K Digits didn't, and what silently breaks when either is missing.

**Attempt 1 — reuse Remove K Digits' pop rule verbatim.** Pop the stack top whenever it's bigger than the incoming letter, stop only when the stack is empty or the top is no longer bigger (still skip a letter already in the stack, since each letter can only appear once).

Counterexample (verified): `s = "cbacdcbc"`. The accepted algorithm produces `"acdb"`. The bare Remove-K-Digits pop rule produces `"abc"` — the letter `d` is gone. Trace it: by index 4 the stack holds `a, c, d`. `d` occurs exactly once in the whole string, at index 4 — it never comes back. At index 6, `b` arrives; `d > b`, and the bare rule pops `d` with no check on whether `d` will be seen again. It won't. `d` is now permanently unreachable — no later step can put it back, and the final result is short a required letter. **Why this is a sharper failure than a bad ordering:** Remove K Digits' pop is safe because it's budgeted by `k` — every remaining character is still present in the string, so a pop only ever spends one unit of a fixed budget, never a character's *last* opportunity to appear. Remove Duplicate Letters has no removal budget at all; every letter's one occurrence in the answer has to come from *some* occurrence in `s`, so a pop is only safe if a later occurrence still exists to take its place.

**The guard that fixes it:** track each letter's last index in `s`, and only pop the stack top if that letter's last occurrence is still ahead of the current position.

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

The one-line proof (see `greedy-staff-interview-prep-go.md` Beat 6): same positional-exchange argument as Remove K Digits, restricted to only the pops that are actually reversible — a smaller letter earlier still dominates, but only when discarding the larger earlier letter doesn't cost you your only copy of it.

**Remaining implementation details:**

- **Forgetting the "already placed" skip.** Verified on the same input: with the feasibility guard intact but the `inStack` skip removed, the second `c` at index 5 gets pushed again — the guard blocks popping `d` away first (`last['d']=4` is not `>5`), and with no membership check `c` goes on the stack anyway. The stack becomes `a, c, d, c`, and the final result is `"acdbc"` — five characters over a four-letter alphabet, `c` appearing twice. This isn't a wrong ordering, it's a malformed output: it violates "each letter exactly once" outright, and it isn't even the shortest valid answer. This is specific to this problem's bookkeeping rather than a cataloged pattern — but it's exactly the kind of check worth stating explicitly: confirm the membership set is consulted before every *push*, not only inside the pop condition.
- **All-distinct input.** Verified `s = "bca"` (no repeats) and `"abcd"` both return unchanged. Every distinct-letter string is a degenerate case where the feasibility guard always blocks a pop (each letter's last occurrence is its own single position, never ahead of a later index) — the algorithm is a pure filter, not a sort, and confirming the no-duplicates case is a no-op catches anyone who's misremembering this as "sort the letters."
- **Fully repeated single letter.** Verified `"aaaa" → "a"` — this exercises the skip guard alone (every character after the first is simply skipped), with the popping logic never engaged at all, a useful sanity check that the two guards are doing genuinely separate jobs.

**Patterns surfaced:** P5 — generalized one level up from its original shape. The catalog entry is about a comparison *operator* (`<` vs `<=`) copied from a structurally similar past problem; Attempt 1 here copies an entire *safety condition* instead — Remove K Digits' pop rule is safe under its own numeric budget, and carrying it verbatim into a problem with no budget, which needs a "does this letter recur" check in its place, produces code that runs, terminates, and returns a plausible-looking string silently missing a letter. Nothing crashes to reveal it, which is exactly P5's tell.

---

## Beat 7 — When The Best Choice Moves

### IPO / Maximize Capital (LeetCode 502)

Complete at most `k` distinct projects; project `i` needs `capital[i]` to start and yields `profits[i]`, which adds to your capital and can fund later projects. Choose which projects to run, in what order, to maximize final capital.

**Attempt 1 — sort by profit descending, take the `k` most profitable.** "Maximize final capital" reads as "take the biggest profits," so ranking every project by profit and grabbing the top `k` looks like it's optimizing the objective directly — profit is, after all, literally the quantity being summed.

Counterexample (verified): `profits=[5,3]`, `capital=[10,0]`, `k=1`, `w=0`. Sorting by profit takes the only slot on the profit-5 project — but it needs `10` capital and you have `0`; the pick is not merely suboptimal, it's not actually executable. The only project you can *start* is the profit-3 one (`capital=0 <= w=0`). Correct answer is `3`; profit-first reports `5` by selecting a project you cannot afford. **Why it's tempting and wrong:** profit measures what a project is worth once it's reachable, but says nothing about whether it's reachable *yet* — reachability is gated by a completely different field (`capital[i]`) that this sort never looks at.

**A sharper version of the same instinct — gate by capital, but against the capital you started with.** A candidate who notices the bug above often patches it by filtering to `capital[i] <= w` before ranking by profit — correct-looking, except `w` here is read once, at the start, and never updated as profits roll in.

Counterexample (verified): `profits=[2,3,5]`, `capital=[0,1,2]`, `k=2`, `w=0`. Correctly gating against the *growing* capital: round 1 unlocks only the capital-0 project (profit 2), taken, `w=2`; round 2 now unlocks the capital-1 and capital-2 projects too (`w=2 >= both`), takes the best of those, profit 5, final `w=7`. Gating against the frozen original `w=0` instead: only the capital-0 project is ever "affordable," so after taking it once there is nothing left in the affordable set — the capital-1 and capital-2 projects, now genuinely reachable at `w=2`, are never reconsidered. Final `w=2`, undercounting the true `7`. **Why it fails:** capital is a frontier that must be re-evaluated after every pick, exactly like `end` in Non-overlapping Intervals — checking against a value captured before the frontier moved is checking against a fact that stopped being true after round one.

**What survives: a sweep over capital-sorted projects feeding a max-heap of profits — the tutorial's solution, unchanged here:**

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

One-line proof (from the tutorial): profit is non-negative, so taking the most profitable *affordable* project now maximizes the capital available for every future choice — it weakly dominates any other reachable pick, and the pointer-over-capital-sorted-projects plus max-heap-over-profits pairing is what keeps "affordable" current every round instead of frozen.

**Remaining implementation details:**

- **Boundary — `capital[i] <= w`, exact affordability counts.** Verified: `capital=[5]`, `profits=[10]`, `k=1`, `w=5` returns `15` under `<=` (correctly affords a project that costs exactly what you have) and `5` under a strict `<` (wrongly excludes it, `w` never moves). The problem's own wording — "you have enough capital to invest in the project" — means at-or-above, not strictly above; a candidate who copies a strict inequality from a different gating problem gets this silently wrong on every exact-affordability case.
- **`k` exceeding what's ever reachable terminates cleanly.** Verified: `k=10` against only 2 projects (`profits=[1,2]`, `capital=[0,0]`, `w=0`) returns `3`, not an error or an infinite loop — the `affordable.Len() == 0` break fires once the pool is exhausted, regardless of how many rounds are nominally left. No extra guard needed; the loop structure already handles "fewer good moves than budget" for free, the same shape as Assign Cookies' asymmetric-supply case.
- **Ties in profit are safe, verified.** `profits=[4,4,10]`, `capital=[0,0,4]`, `k=2`, `w=0`: whichever profit-4 project the heap pops first, taking it brings `w` to `4`, which unlocks the capital-4 project either way — total `14` regardless of pop order. The two tied projects are interchangeable because they cost the identical amount of the one thing that matters (capital-0), so which one is "first" never changes what unlocks next.
- **Domain — non-negative profit is load-bearing, not incidental.** The proof's "always weakly dominates" claim depends on `profits[i] >= 0`, which LeetCode 502 guarantees but the code never checks. Verified: a hypothetical negative-profit project (`profits=[-5]`, `capital=[0]`, `k=1`, `w=0`) gets force-taken by the algorithm as written (it's the only thing in the heap), landing at `w=-5` — strictly worse than doing nothing (`w=0`). The greedy is correct *because* the problem guarantees profit can never make you worse off by taking it; state that assumption instead of leaning on it silently.

**Patterns surfaced:** P12 (new — see `pitfall-patterns.md`: computing the objective straight from an item's payoff, without modeling the constraint that gates which items are currently eligible at all. Profit here isn't the wrong sort key — the accepted solution ranks by profit too, inside the heap — the bug is skipping, or freezing, the separate eligibility test that decides whether an item is in the candidate pool this round). P3 (the frozen-`w` gate is a carried frontier not re-derived after it should have moved, same shape as Non-overlapping Intervals' unreset `end`). P5 (the `<=`/`<` affordability boundary, silently wrong rather than crashing). P7 (profit ties confirmed interchangeable). P6 (non-negative profit is a stated domain guarantee the proof actually leans on).

### Reorganize String (LeetCode 767)

Rearrange the characters of `s` so no two adjacent characters are the same, or report it's impossible.

**Attempt 1 — sort characters by frequency, concatenate the blocks.** The instinct that "the most frequent character is the constraint" is correct — it's exactly what the accepted heap solution uses too. The natural first move is to act on that instinct directly: group each character into one contiguous run, most frequent first, and glue the runs together.

Counterexample (verified): `s = "aaabbb"`. Frequency-sorted block concatenation produces `"aaabbb"` itself (both characters tie at 3) — which has adjacent duplicates at every internal boundary of both runs, despite `"aaabbb"` easily satisfying the feasibility bound (`maxFreq=3`, `n=6`, `ceil(n/2)=3`, so a valid rearrangement — `"bababa"`, confirmed by brute-force search over all arrangements — genuinely exists). **Why it's tempting and wrong:** ranking characters by frequency correctly identifies *which* character is under the most pressure to be spread out, but concatenation is the opposite of spreading out — it places every instance of the highest-pressure character in immediate adjacency, guaranteeing the violation the ranking was supposed to help avoid. Getting the ranking right doesn't help if the construction step ignores what the ranking was for.

**What survives: pop the most frequent remaining character, emit it, and hold it out of the pool for exactly one round before it's eligible again.**

```go
type charCount struct {
	ch    byte
	count int
}
type maxHeap []charCount

func (h maxHeap) Len() int           { return len(h) }
func (h maxHeap) Less(i, j int) bool { return h[i].count > h[j].count }
func (h maxHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *maxHeap) Push(x any)        { *h = append(*h, x.(charCount)) }
func (h *maxHeap) Pop() any {
	old := *h
	n := len(old)
	v := old[n-1]
	*h = old[:n-1]
	return v
}

func reorganizeString(s string) string {
	freq := map[byte]int{}
	for i := 0; i < len(s); i++ {
		freq[s[i]]++
	}
	n := len(s)
	maxFreq := 0
	for _, c := range freq {
		maxFreq = max(maxFreq, c)
	}
	if maxFreq > (n+1)/2 { // ceil(n/2): the feasibility bound
		return ""
	}
	h := &maxHeap{}
	for ch, c := range freq {
		heap.Push(h, charCount{ch, c})
	}
	result := make([]byte, 0, n)
	var held charCount // count 0 acts as "nothing on hold" sentinel
	for h.Len() > 0 {
		cur := heap.Pop(h).(charCount)
		result = append(result, cur.ch)
		cur.count--
		if held.count > 0 {
			heap.Push(h, held) // release what was held out one round ago
		}
		held = cur
	}
	return string(result)
}
```

One-line proof: emitting the currently-most-frequent character and forcing it to sit out exactly one slot is always safe because no other character can be under more pressure to be placed next — and the bound `maxFreq <= ceil(n/2)` is exactly the condition under which that pressure never outruns the one open slot per round it's given.

**Remaining implementation details:**

- **Feasibility bound, and its exact shape — verified both directions.** `s = "aaab"`: `maxFreq=3`, `n=4`, `ceil(n/2)=2`, `3 > 2` — infeasible, and exhaustive search over every permutation of `"aaab"` confirms zero valid arrangements exist. The bound is tight, not conservative: `s = "aab"` has `maxFreq=2`, `n=3`, `ceil(n/2)=2`, `2 <= 2` — feasible (`"aba"` verified valid) — but a candidate who writes the check as `n/2` (integer floor, `1`) instead of `(n+1)/2` (ceil, `2`) would wrongly reject it. Go's integer division makes this an easy one-character slip (`n/2` vs `(n+1)/2`) with no crash to flag it, just a spurious `""` on a solvable input.
- **Ties in frequency are safe, verified.** `s = "aabbcc"`, all three characters tied at 2: the heap produces a valid arrangement (`"acbacb"`, checked adjacency-clean) regardless of which tied character the heap happens to pop first, because the hold-back rule applies identically to whichever character is on top — the tie doesn't change *when* any character becomes eligible again, only which of several equally-pressured characters fills a given slot.
- **The hold-back buffer, not a fixed round size, is what generalizes.** The `n <= 2` interval-style "alternate two buckets" mental model breaks down past two distinct characters; what actually matters is the single-slot delay before re-eligibility, which is exactly why the same shape reappears in Task Scheduler with cooldown `n` (hold out for `n` slots, not one) — this is the same machine, one hold-back-length knob.

**Patterns surfaced:** P8 (mechanical pattern-matching on the correct signal — frequency — without re-deriving that the *construction* step needs interleaving, not grouping, to honor what the ranking was measuring), P5 (the `ceil(n/2)` feasibility bound is exactly the kind of easy-to-miscopy boundary condition this tag covers, verified tight on both sides), P7 (frequency ties confirmed interchangeable).

### Task Scheduler (LeetCode 621)

Given a list of CPU tasks (each an uppercase letter) and a cooldown `n`, the same task type must be separated by at least `n` other slots (idle or otherwise). Find the minimum number of time units to finish all tasks.

This problem is closer to Lemonade Change than to Non-overlapping Intervals in shape: the greedy *idea* — always run the currently-most-frequent still-cooling-down task — is close to unavoidable once cooldown is framed as "spread out the busiest task as much as possible," the same heap-plus-hold-back machine as Reorganize String just verified above. The real difficulty here isn't finding that idea; it's correctly accounting for the idle time the cooldown constraint can force, which a same-shaped heap simulation gets right automatically but a shortcut formula can get wrong in two different directions if rederived carelessly.

**Attempt 1 — total time equals the number of tasks.** If cooldown didn't exist, the answer would trivially be `len(tasks)`, and that number is sitting right there in the input — it's tempting to treat it as the answer and add complexity only if something clearly demands it.

Counterexample (verified): `tasks = "AAABBB"`, `n = 2`. A full round-based heap simulation (identical machine to Reorganize String's, with a two-slot hold-back instead of one) produces a schedule of length `8` — e.g. `A B _ A B _ A B` — not `6`. Between the two runs of `A`, and separately of `B`, the cooldown of `2` forces idle gaps that `len(tasks)` never accounts for, because nothing else is available to fill them.

**What survives — the same heap-and-cooldown-buffer machine as Reorganize String, generalized from a one-slot hold-back to an `n`-slot one, processed in rounds of `n+1`:**

```go
func leastInterval(tasks []byte, n int) int {
	freq := map[byte]int{}
	for _, t := range tasks {
		freq[t]++
	}
	h := &maxHeap{} // remaining counts, from the same maxHeap[int] as IPO's
	for _, c := range freq {
		heap.Push(h, c)
	}
	time := 0
	for h.Len() > 0 {
		var cooling []int
		for slot := 0; slot < n+1; slot++ {
			if h.Len() > 0 {
				c := heap.Pop(h).(int)
				time++
				if c-1 > 0 {
					cooling = append(cooling, c-1)
				}
			} else if len(cooling) == 0 {
				break // nothing left anywhere; don't pad the tail with idle time
			} else {
				time++ // idle: something is cooling down but not ready yet
			}
		}
		for _, c := range cooling {
			heap.Push(h, c)
		}
	}
	return time
}
```

Verified on `"AAABBB"`, `n=2`: returns `8`, matching the hand-simulated schedule above, not `6`.

One-line proof: the same "best-now weakly dominates" argument as IPO and Reorganize String — running the currently-most-depleted task next always leaves at least as much slack for everything still queued — plus an idle slot is only ever spent when it's provably unavoidable (something is cooling but nothing else is ready), so no schedule can beat this one on length.

**Remaining implementation details — this is where most of the real difficulty in this problem lives:**

- **The closed-form shortcut, and where it goes wrong on ties.** The simulation above is roughly linear per task; a well-known `O(1)` shortcut skips it entirely: `total = (maxFreq - 1) * (n + 1) + numMax`, where `maxFreq` is the highest task count and `numMax` is *how many distinct tasks* share that count. Verified on `"AAABBB"`, `n=2` (`maxFreq=3`, `numMax=2`, both `A` and `B` tie for busiest): formula gives `(3-1)*(2+1)+2 = 8`, matching the simulation. A candidate who derives the "gaps between the busiest task's occurrences" framing but forgets that *multiple* tasks can tie for busiest — computing `(maxFreq-1)*(n+1)+1` instead — gets `7`: correct in shape, wrong by exactly the count of extra tied-for-max tasks, because each of them also needs a slot in every one of those gaps, not just the first one.
- **The formula alone isn't the answer — it's a lower bound that can lose to `len(tasks)`.** Verified: `tasks = "AAABBBCCCDDDEEE"` (five distinct letters, each appearing 3 times), `n=2`. `maxFreq=3`, `numMax=5`, raw formula gives `(3-1)*3+5 = 11` — but `len(tasks) = 15`, and both the round-based simulation and 2,000 randomized cross-checks against the simulation confirm the true answer is `15`, not `11`. With five equally-busy tasks and only a 2-slot cooldown, there's always another distinct task ready to fill what would have been an idle gap — the cooldown never actually binds, and the correct answer collapses to simply scheduling every task back to back. The accepted formula is `max(len(tasks), (maxFreq-1)*(n+1)+numMax)`; dropping the outer `max` undercounts whenever there are enough distinct busy tasks to absorb all the gaps, silently, in the opposite direction from Attempt 1's mistake.
- **Formula verified against simulation broadly, not just on one input.** 2,000 randomized trials (1–4 distinct task types, length up to 12, cooldown 0–4) comparing the round-based heap simulation against `max(len(tasks), (maxFreq-1)*(n+1)+numMax)` produced zero mismatches — the formula is the simulation's closed form, not a separate guess that happens to agree on hand-picked cases.
- **`n = 0` needs no special case.** With no cooldown, `(maxFreq-1)*(0+1)+numMax` reduces correctly and `max(...)` with `len(tasks)` handles the rest — worth a sentence confirming it rather than assuming a degenerate `n` is automatically fine.

**Patterns surfaced:** P12 (Attempt 1 is the same shape as IPO's "ignore the gate" — computing the total straight from the task list's face-value count, with no model at all for the constraint, cooldown here, capital there, that forces the true number higher or restricts what's reachable). P5 (both the missing `numMax` term and the missing outer `max(..., len(tasks))` are "an entire condition copied incompletely," not a single flipped operator — each one is easy to drop without anything crashing to signal it).

### Single-Threaded CPU (LeetCode 1834)

`tasks[i] = [enqueueTime, processingTime]`. The CPU runs one task at a time, non-preemptively; whenever it's free, it picks, among all tasks that have already arrived, the one with the shortest processing time (ties broken by the smallest original index); if none have arrived yet, it idles until the next one does. Return the order tasks are processed in.

**Attempt 1 — sort by arrival, process first-come-first-served.** The input is literally a set of arrival times, and "process things in the order they show up" is the default reading of any queue — nothing in a first pass over the problem statement obviously calls for looking *ahead* into the queue for something better than what's already at the front.

Counterexample (verified): `tasks = [[0,5],[0,1],[0,2]]` — all three arrive simultaneously at `t=0`, with processing times `5, 1, 2`. FCFS, breaking the simultaneous-arrival tie by index, processes them in order `[0, 1, 2]` — task 0 (the *longest* job) runs first, purely because it happens to sit first in the input. The correct order, shortest-available-first, is `[1, 2, 0]`: at every decision point all three tasks are already available (they all arrived at `t=0`), so the CPU should always take whichever remaining one is shortest. **Why it's tempting and wrong:** arrival time answers "when did this task become a candidate," not "which candidate should run now" — once more than one task has arrived, arrival order stops correlating with the right choice at all, exactly the intrinsic-property-vs-future-impact gap Non-overlapping Intervals' start-time sort ran into.

**What survives: sweep by arrival to know what's unlocked, feed a min-heap by `(duration, index)` to decide what to run next — the tutorial's description, in code:**

```go
type job struct{ dur, idx int }
type jobHeap []job

func (h jobHeap) Len() int { return len(h) }
func (h jobHeap) Less(i, j int) bool {
	if h[i].dur != h[j].dur {
		return h[i].dur < h[j].dur
	}
	return h[i].idx < h[j].idx // tie-break: smaller original index first
}
func (h jobHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *jobHeap) Push(x any)   { *h = append(*h, x.(job)) }
func (h *jobHeap) Pop() any {
	old := *h
	n := len(old)
	v := old[n-1]
	*h = old[:n-1]
	return v
}

func getOrder(tasks [][]int) []int {
	n := len(tasks)
	idx := make([]int, n)
	for i := range idx {
		idx[i] = i
	}
	sort.Slice(idx, func(a, b int) bool {
		if tasks[idx[a]][0] != tasks[idx[b]][0] {
			return tasks[idx[a]][0] < tasks[idx[b]][0]
		}
		return idx[a] < idx[b]
	})
	avail := &jobHeap{}
	time, ptr := 0, 0
	result := make([]int, 0, n)
	for len(result) < n {
		for ptr < n && tasks[idx[ptr]][0] <= time { // already arrived by now
			i := idx[ptr]
			heap.Push(avail, job{tasks[i][1], i})
			ptr++
		}
		if avail.Len() == 0 {
			time = tasks[idx[ptr]][0] // idle gap: jump straight to the next arrival
			continue
		}
		top := heap.Pop(avail).(job)
		result = append(result, top.idx)
		time += top.dur
	}
	return result
}
```

Verified: on `tasks = [[0,5],[0,1],[0,2]]` this returns `[1, 2, 0]`, matching shortest-available-first and diverging from FCFS's `[0, 1, 2]`.

One-line proof: at any point the CPU is free, running the shortest available task can only shrink the time before the *next* decision, which can only help every task still waiting — never running it instead makes every later task wait at least as long, so no schedule can beat always draining the shortest available job.

**Remaining implementation details — this is where the problem's actual difficulty is:**

- **Idle-gap handling is not optional bookkeeping — it's load-bearing, verified to infinite-loop when dropped.** If the CPU is free and `avail` is empty, `time` must jump forward to the next task's arrival, not merely `continue` unchanged. Verified directly: an implementation that hits the empty-heap branch and just `continue`s, without advancing `time` at all, never terminates on `tasks = [[1,2],[100,1]]` — it was run with a 1,000-iteration guard and confirmed to still be looping with zero tasks completed when the guard fired. The correct jump-to-next-arrival version completes the same input in two steps, order `[0, 1]`.
- **Boundary — arrival is `<= time`, not `< time`, and getting it backwards also hangs, not just misorders.** A task that arrives at exactly the moment the CPU frees up must be counted as available *this* instant. Verified: swapping the sweep condition to strict `<` on `tasks = [[0,1],[1,1],[1,1]]` (the CPU finishes the first task exactly at `t=1`, when the other two arrive) causes the same non-termination as the previous bug — the pointer never admits the two tasks arriving at `t=1` because `1 < 1` is false, `avail` stays permanently empty, and the idle-jump computes `time = 1` every iteration without ever making progress. The correct `<=` version processes all three back-to-back with no idle gap at all. Two different-looking off-by-ones (a missing jump, a strict inequality) collapse to the identical failure mode here, because both leave the sweep pointer and `avail` permanently unable to advance.
- **The index tie-break is mandatory, not a free choice — verified unsafe if dropped, the same shape as Queue Reconstruction's tie-break.** `tasks = [[0,3],[0,3]]`: both tasks have identical duration and arrival, so total schedule *length* is the same no matter which runs first — but the problem's own rule requires the smaller index first, giving `[0, 1]`. A heap ordered by `(duration, -index)` instead — plausible if a candidate assumes "any tie order is fine since the timing comes out the same" — returns `[1, 0]`, which is a wrong answer by the problem's own stated tie-break, not merely a different-but-equally-valid schedule. Duration ties look interchangeable exactly the way P7's safe cases do, but this problem specifically defines them as not.

**Patterns surfaced:** P1 (FCFS ranks by arrival — when a task became a candidate — instead of duration, the field that actually measures how much of the remaining timeline running it now consumes). P3 (the idle-time frontier must be explicitly advanced when nothing is available; leaving it untouched is the same un-rederived-carried-state failure as Non-overlapping Intervals' broken `end`, here surfacing as a hang rather than a wrong count). P5 (the arrival `<=`/`<` boundary — verified to fail in the same catastrophic way as the missing idle-jump, not just silently). P7 (the index tie-break is unsafe to drop, verified against the required output, same shape as Queue Reconstruction's unsafe height ties).

---

## Beat 8 — Regret: Buy Now, Refund Later

### Course Schedule III (LeetCode 630)

Each course is `[duration, lastDay]`, one at a time, no overlap; take the maximum number of courses that can all finish by their own deadline.

**Attempt 1 — sort by duration, shortest first.** The instinct is bin-packing logic: if you want to fit as many items as possible, take the cheap ones first and save the expensive ones for whatever room is left. It's the same pull as Beat 2's duration attempt on Non-overlapping Intervals, now on a totally different problem shape.

Counterexample (verified): `[4,4],[1,10]`, run through the *exact same refund algorithm*, changing only the sort key. Duration order takes `[1,10]` first (fits trivially), then `[4,4]`: running time hits 5, one day past its day-4 deadline, so it gets refunded away. Total: 1 course. Deadline order takes `[4,4]` first (finishes exactly on day 4, meets its own deadline), then `[1,10]` (finishes day 5, well inside day 10) — both survive. Total: 2, confirmed optimal by brute force over all subsets. **Why it fails the same way as interval-duration:** duration measures what a course costs you, not how much deadline pressure is bearing down on the schedule around it — exactly the "intrinsic property vs. effect on what's left" gap P1 already names. Worth noting how it fails: on `[5,5],[4,6],[2,6]` duration-sort-with-refund happens to also land on the optimal answer of 2 — a broken key that sometimes gets lucky is more dangerous than one that's obviously wrong, because it survives a spot-check.

**Attempt 2 — sort by deadline (the right key), but never refund.** Once a course is taken, keep it; if the next course doesn't fit, skip it and move on. This is deadline order without Beat 8's central move.

Counterexample (verified): `[5,5],[4,6],[2,6]`, sorted by deadline: `[5,5]` (deadline 5), then two courses tied at deadline 6. Take `[5,5]`: time 5, fits. Try `[4,6]`: time 9, overruns 6 — no refund mechanism exists, so it's simply skipped. Try `[2,6]`: time 7, also overruns, skipped. Total: 1. With refund, the same deadline order gets 2 (take `[5,5]`, overrun on `[4,6]`, refund the 5, land on `[4,6]`+`[2,6]` = 6, exactly the deadline). Brute force confirms 2 is optimal. **Why this is a different mistake from Attempt 1:** the sort key was never the problem here — the algorithm has no way to recover time once it's committed, so an early course that looked fine in isolation permanently blocks a better-fitting pair later. This doesn't fit any cataloged pattern; it's not a mis-derived key or a mis-implemented boundary, it's simply the absence of this beat's own technique.

**The idea that survives: sort by deadline, take optimistically, refund the longest on overrun.**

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
		if time > deadline {  // overran this deadline...
			time -= heap.Pop(taken).(int) // ...refund the longest course so far
		}
	}
	return taken.Len()
}
```

One-line proof (from `greedy-staff-interview-prep-go.md` Beat 8): processing deadlines in increasing order means any feasible prefix must fit within the current deadline, and when it doesn't, dropping the longest taken course frees the most time while costing exactly one slot — it dominates dropping any other course.

**Remaining implementation details:**

- **Self-refund on an individually infeasible course.** `[[10,5]]` alone: time hits 10, push 10, overrun 5, refund pops the only entry (itself), time returns to 0, heap empty — answer 0, correctly recognizing it as unschedulable rather than crashing or leaving a phantom count. Verified this generalizes mid-stream too: `[[10,5],[1,100]]` discards the infeasible course and still finds the other, answer 1.
- **Tie-break safety on equal deadlines.** Three courses all deadline 5, durations `{3,4,1}`: every one of the 6 possible processing orders among the tied trio produces the same final count (2), matching the true best subset (`3+1=4` or `4+1=5`, both ≤5, both count 2) — verified across all permutations.
- **Duration exceeding its own deadline, discovered late.** The refund mechanism doesn't require an infeasible course to be caught at sort time — it self-corrects on overrun regardless of where in the sequence the bad course lands, which is what makes "take everything, refund later" strictly more robust than any skip-based check.

**Patterns surfaced:** P1 (duration-sort, confirmed a third time — and the sharpest version yet, since holding the refund mechanism fixed and swapping only the sort key isolates that duration itself, not the missing refund, is what breaks it). P7 (tie-break, confirmed).

### Minimum Number of Refueling Stops (LeetCode 871)

Start with `startFuel`, drive `target` miles; stations along the way at `[position, fuel]` can each be used once, fully absorbed on arrival. Minimum stops to reach `target`, or -1.

**Attempt 1 — stop at the nearest reachable station whenever fuel is about to run out.** This is the natural "drive until you're worried, then pull into whatever's closest" instinct — myopic, but it feels safe because you never risk stranding yourself by holding out for something better.

Counterexample (verified): `target=26, startFuel=10, stations=[[2,5],[3,20]]`. Both stations are reachable immediately (positions 2 and 3, both ≤ startFuel 10) — so "nearest" picks the one at position 2 (fuel 5) first: fuel becomes 15, stops=1. Still short of 26, so the only station left, position 3 (fuel 20), gets used too: fuel becomes 35, stops=2. The bank-and-retro-pick-biggest approach passes both stations before being forced to act, banks `{5, 20}`, and when it needs fuel picks the max: fuel becomes 10+20=30 ≥ 26 in a single stop. Nearest-first: 2 stops. Bank-and-pick-max: 1 stop, strictly fewer. **Why it fails:** position (which one you'd physically reach first) and fuel value (how much range it buys you) are unrelated fields — being nearest says nothing about being biggest, and once you've already driven far enough to see both, using the nearer-but-smaller one first is pure waste.

**The idea that survives: bank every passed station, retroactively refuel at the biggest only when forced.**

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
			return -1
		}
		fuel += heap.Pop(passed).(int) // retroactively stop at the biggest passed station
		stops++
	}
	return stops
}
```

One-line proof (Beat 8): a stop is only needed once you're stuck, and at that moment the best possible choice is the largest fuel among every station you've already passed — deferring the decision until forced, then taking the global best available, minimizes stop count.

**Remaining implementation details:**

- **Boundary — `stations[i][0] <= fuel`.** Verified: `target=10, startFuel=5, stations=[[5,5]]` — a station sitting exactly at the current fuel frontier — returns 1 stop with `<=` (correct: you can just reach it). Flipping to strict `<` on the same input returns -1. Unlike most instances of P5 in this catalog, this one doesn't fail *silently* with a plausible wrong number — it fails *loudly*, claiming the target is unreachable when it isn't. Still the same root cause: an unstated boundary convention picked without rederiving it from this problem's own "reachable" definition.
- **Tie in heap value.** Two stations both offering fuel 7 — `target=19, startFuel=5, stations=[[3,7],[4,7]]` — need 2 stops regardless of which equal-value station the heap happens to pop first; verified.
- **`target == startFuel`.** The loop condition `fuel < target` short-circuits to 0 stops immediately when you can already coast to the finish — verified, no off-by-one lurking in the entry condition.
- **Domain assumption — stations pre-sorted by position.** The single increasing pointer `i` depends on `stations` already being ascending by position (LeetCode guarantees this). If that invariant were ever violated, the bug wouldn't crash or return -1 — it would silently under-bank stations lying earlier in the array than `i` has already scanned past, the same "nothing flags it" failure mode as P5's boundary mistakes.

**Patterns surfaced:** P1 — this is worth stating explicitly: the shape isn't confined to a full-array sort-then-scan. Choosing "nearest" over "biggest" among *already-known candidates at a single decision point* is the identical intrinsic-property-vs-future-impact mistake, just applied to a selection instead of an upfront ordering. P5 (boundary, with the loud-vs-silent nuance noted above). P7 (tie, confirmed a third time).

---

## Beat 9 — Know When Greedy Lies

### Coin Change (LeetCode 322)

Given coin denominations and a target amount, return the fewest coins summing to `amount`, or -1 if impossible.

This dissection is a different kind of exercise than the beats above. It isn't "which greedy key is correct" — it's "no greedy key is correct, for structural reasons, and recognizing that early is the actual skill."

**Attempt 1 — always take the largest coin ≤ the remaining amount.** This works for US currency and most everyday coin systems, so it feels less like an instinct and more like settled fact. It's the most natural reading of "fewest coins": take the biggest bite out of what's left, every time.

Counterexample (verified): coins `{1,3,4}`, amount `6`. Greedy takes 4 first (remaining 2), then is forced into `1+1` (3 overshoots 2, so it's `1+1`): `4+1+1`, 3 coins. Exhaustive enumeration of every combination of `{1,3,4}` summing to 6 finds exactly one minimum-count decomposition: `3+3`, 2 coins — and confirms **no** minimum-count decomposition of 6 contains a 4 at all.

**Why no exchange argument can rescue this, contrasted with Non-overlapping Intervals.** Beat 2's earliest-finish proof works because greedy's first pick can always be swapped into *any* optimal solution's first slot at zero cost — the swapped-in interval finishes no later than whatever was there, so nothing downstream gets worse. That's the exchange property: an optimal solution can *absorb* the greedy choice and remain optimal. For coin change with `{1,3,4}` and amount 6, the equivalent claim would be: some optimal (2-coin) solution can absorb greedy's first pick of 4. Verified false — enumeration shows every 2-coin decomposition of 6 is exactly `{3,3}`, none contains a 4. There is no optimal solution to swap into; taking a 4 doesn't cost a little, it removes the possibility of reaching the true optimum at all, because the remainder it leaves (2) can't be completed by this coin set in a way that matches `3+3`'s efficiency. This is exactly Beat 9's first failure signature: *a locally worse choice enables a strictly better whole; no adjacent swap improves the optimum, the choice must be explored.* Beat 9's litmus test names the mechanism precisely — the feasible sets here don't form a matroid, so the exchange property that rescues intervals, MST, and the other beats simply isn't available to invoke, at any sort key.

**What survives: try every coin, keep the best, no early commitment.**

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

**Remaining implementation details:**

- **Base case and unreachable amounts.** `dp[0]=0` returns 0 directly on `amount=0`, verified. `coins=[3,4], amount=1` leaves `dp[1]` at `inf`, correctly returning -1, verified.
- **Domain assumption — coins ≥ 1 — is DP-style-dependent, not recurrence-dependent.** This bottom-up formulation tolerates a stray `0` coin gracefully: `coins=[0,3,4], amount=6` still returns 2, verified, because `dp[x-0]+1 < dp[x]` is never true (comparing `dp[x]+1` to `dp[x]`) so the bad coin is silently a no-op. But the *same recurrence* written top-down with memoization — the equally natural way to first reach for this DP — hits an actual recursion limit on the identical input (`coins=[0,3,4], amount=6`), because `rec(x - 0)` calls `rec(x)` again before ever hitting a base case. LeetCode guarantees coins ≥ 1, so this never fires in practice — but it's a domain assumption baked invisibly into *which* DP style you pick, worth stating rather than assuming.

**Patterns surfaced:** P9 (new — see `pitfall-patterns.md`: no exchange argument exists at all, the structural failure mode Beat 9 exists to teach). P6 (domain-assumption creep, confirmed in a new flavor — the assumption's consequence depends on DP direction, not just on the math).

---

## Beat 10 — Guess The Answer, Verify Greedily

### Koko Eating Bananas ([LeetCode 875](https://leetcode.com/problems/koko-eating-bananas/))

Piles `piles[i]`, a deadline of `h` hours. Each hour Koko picks one pile and eats up to `k` bananas from it; a pile with fewer than `k` left just finishes and the hour is still spent. Find the smallest speed `k` that clears every pile within `h` hours.

**Attempt 1 — compute the "right" speed algebraically from the totals.** Every other pacing problem in daily life — average speed to cover a distance in a deadline, average rate to drain a queue — is `total work / total time`, so the pull here is to skip searching entirely and set `k = ceil(sum(piles) / h)`.

Counterexample (verified): `piles = [30, 11, 23, 4, 20]`, `h = 5`. `sum = 88`, `ceil(88/5) = 18`. Hours needed at speed 18: `ceil(30/18)+ceil(11/18)+ceil(23/18)+ceil(4/18)+ceil(20/18) = 2+1+2+1+2 = 8`, which overshoots `h = 5`. The true minimum feasible speed is 30 — verified: at `k=30` every pile finishes in exactly one hour (`5 <= 5`), and at `k=29`, `ceil(30/29)=2` alone already pushes the total past 5. **Why it fails:** eating happens pile-by-pile with its own ceiling; leftover "slack" from a fast pile can't be lent to another pile's hour count. Work here isn't fungible the way total-distance-over-total-time assumes — five piles competing for only five hours (`h` equals `piles.length`) forces every pile into exactly one hour each, so the answer is dictated by the *single largest pile*, not the average.

**What survives: binary-search the speed, with a greedy per-pile hour count as the feasibility check.** Faster speed never needs more hours, so feasibility flips exactly once as `k` increases — binary-search that boundary.

```go
func minEatingSpeed(piles []int, h int) int {
	hi := 0
	for _, p := range piles {
		hi = max(hi, p)
	}
	lo := 1
	for lo < hi {
		k := (lo + hi) / 2
		hours := 0
		for _, p := range piles {
			hours += (p + k - 1) / k // ceil(p / k)
		}
		if hours <= h {
			hi = k // k works, try slower
		} else {
			lo = k + 1 // too slow, speed up
		}
	}
	return lo
}
```

**Remaining implementation details:**

- **Ceiling division, not truncation.** `p/k` truncates; the hour count needs `ceil(p/k)` — `(p+k-1)/k`. Verified: `piles=[3,6,7,11], h=8` (true answer 4). At `k=3`, truncated hours `= 3//3+6//3+7//3+11//3 = 1+2+2+3 = 8 <= 8`, reporting `k=3` feasible; the correct ceiling-based hours at `k=3` are `1+2+3+4 = 10 > 8`, truly infeasible. Tracing the full binary search with the truncated check converges to `3`, one below the true answer of `4` — a silent off-by-one with no crash to flag it.
- **Narrowing direction: keep the tested candidate, don't discard it.** The feasible branch must set `hi = k`, not `hi = k - 1` — the candidate you just confirmed feasible has to stay eligible, or a later branch can walk right past it. Verified: `piles=[10,10], h=4` (true minimum speed 5, since `ceil(10/5)*2=4<=4` while `ceil(10/4)*2=6>4`). With `hi = k-1` on the feasible branch: `lo=1,hi=10` → `mid=5` feasible → buggy `hi=4` (discarding the confirmed-feasible 5) → `mid=2` infeasible → `lo=3` → `mid=3` infeasible → `lo=4` → loop exits, returns `4`. But `k=4` is infeasible (`6>4`) — the algorithm returns a speed that doesn't actually work, with no signal that anything went wrong. The confirmed-feasible candidate has to remain the current best (`hi=k`), because nothing later in the search re-tests it.
- **Domain.** LeetCode guarantees `h >= piles.length`, so the problem is always solvable — worth restating explicitly (the same shape as Jump Game II leaning on a reachability guarantee it never checks) rather than silently assuming a fed-in `h` is large enough.

**Patterns surfaced:** P35 (new — see `pitfall-patterns.md`: binary-search-the-boundary mechanics — narrowing direction). P6 (domain guarantee relied on, not checked).

### Split Array Largest Sum ([LeetCode 410](https://leetcode.com/problems/split-array-largest-sum/))

Split an array into `k` non-empty *contiguous* pieces so the largest piece-sum is as small as possible.

**Attempt 1 — cut the array into `k` roughly equal-length pieces.** "Split into k pieces" reads literally as a statement about array length, and equal-length cuts feel like the fair, natural way to divide anything into k parts.

Counterexample (verified): `nums = [10,1,1,1,1,1,1,1,1,1]` (one 10, nine 1s), `k = 2`. Equal-length halves (5 and 5): `[10,1,1,1,1]` sums to 14, `[1,1,1,1,1]` sums to 5 — max 14. The true optimum cuts right after the 10: `[10] | [1,1,1,1,1,1,1,1,1]`, sums 10 and 9, max 10. **Why it fails:** cutting the *array* evenly confuses length with value — one oversized element early can dominate any length-balanced piece it lands in. Length is a property of position; the objective is a property of value, and the two only coincide by accident (which is exactly why the tutorial's own worked example, an increasing-ish sequence, doesn't expose the gap — a skewed array does).

**Attempt 2 — once value is the right axis, use the average as a fixed cap, no search.** The natural next idea: compute `cap = ceil(sum/k)` once and greedily cut whenever the running sum would exceed it, with no binary search at all — it feels like it should directly produce a balanced partition.

Counterexample (verified): `nums=[7,2,5,10,8], k=2` (`sum=32`, average cap `=16`). Greedy cut at cap 16: `[7,2,5]` (sum 14, adding 10 would make 24), then `[10]` (sum 10, adding 8 would make 18), then `[8]` left over — **three** pieces, not two. The naive average cap is *infeasible*: it forces more cuts than `k` allows. (The tutorial's own answer, 18, is higher than the naive average of 16 — the average is a lower bound on the answer, never a shortcut to it.) **Why it fails:** the average is only a floor (`lo = max(lo, v)` still has to start even lower in principle, and `hi` needs the full sum) — there's no guarantee the average itself lands on a cap that partitions into exactly `k` pieces. You need to *search* upward from a lower bound for the smallest cap that keeps the piece count at or under `k`, which is exactly what binary search does — a single computed constant isn't a substitute for that search.

**What survives: binary-search the cap; the greedy check counts pieces at a fixed cap.**

```go
func splitArray(nums []int, k int) int {
	lo, hi := 0, 0
	for _, v := range nums {
		lo = max(lo, v) // no piece can be smaller than the biggest element
		hi += v         // one piece holding everything
	}
	for lo < hi {
		cap := (lo + hi) / 2
		pieces, cur := 1, 0
		for _, v := range nums {
			if cur+v > cap {
				pieces++ // cut a new piece
				cur = 0
			}
			cur += v
		}
		if pieces <= k {
			hi = cap
		} else {
			lo = cap + 1
		}
	}
	return lo
}
```

**Remaining implementation details:**

- **The lower bound isn't an optimization — it's load-bearing for the check function.** The piece-counting check above only ever fires a cut when adding the *next* element would overflow; it never re-validates the piece that's still open when the loop ends. If a single element already exceeds `cap`, that element still gets folded into some piece — the check just never catches that the piece is invalid, because nothing checks a piece's sum after it closes on the final element. Verified: `nums=[1,1,5], k=2` (true answer 5, since one piece must hold the 5 alone or with company, and `[1]|[1,5]` gives max 6, `[1,1]|[5]` gives max 5). Starting the search from `lo=0` instead of `lo=max(nums)=5`: at `cap=3`, the walk accumulates `1,1` (`cur=2`), then adding `5` overflows (`2+5=7>3`), cutting a new piece and leaving `cur=5` as the *final* piece — closed by end-of-array, never re-checked, so the function reports `pieces=2 <= k`, "feasible," even though that final piece's actual sum (5) blows past the cap (3). Tracing the full binary search from `lo=0,hi=7`: `mid=3` reports feasible (bug) → `hi=3`; `mid=1` reports infeasible → `lo=2`; `mid=2` reports feasible (same bug, final piece still sums to 5) → `hi=2`; loop exits at `2`. The algorithm returns cap `2`, when the true answer is `5` — the check function has a blind spot for any cap below the largest single element, and it's `lo := max(lo, v)` alone that keeps the search from ever entering that blind spot. Simplifying the initialization to `lo := 0` looks harmless and silently reopens it.
- **Any two elements can always be paired into one piece** is implicitly assumed by "cut wherever," and it's true here because pieces are contiguous by construction, not a free choice of any two array entries — worth naming, because [Minimum Cost to Merge Stones (LeetCode 1000)](https://leetcode.com/problems/minimum-cost-to-merge-stones/) (see Beat 12) looks similar on the surface and does restrict which merges are legal.

**Patterns surfaced:** P1 (Attempt 1 — length instead of value is a fresh flavor of "the item's own property, not its effect on the remaining problem"). P35 (a second instance: this time the boundary bug lives in a *precondition the search bounds are responsible for enforcing*, not in the narrowing direction). P6 (the merge-adjacency assumption, restated as a check before reaching for this template).

---

## Beat 11 — Value First, Latest Free Slot

### Job Sequencing Problem ([GeeksforGeeks](https://www.geeksforgeeks.org/dsa/job-sequencing-problem/))

Each job has a deadline and a profit and takes one unit of time; only one job runs per unit. Schedule a subset to maximize total profit — a job earns its profit only if it finishes on or before its deadline.

**Attempt 1 — sort by deadline, not profit.** Beat 2 taught "sort intervals by the finish line" for scheduling problems, and this problem is also deadline-flavored — carrying that key over verbatim, while still correctly searching backward for the latest free day, feels like the same lesson applied to a new problem.

Counterexample (verified): jobs `(deadline, profit)` = `(1,5), (2,5), (2,1000)`, given in that order. Only two days exist (max deadline 2) for three jobs. Deadline order processes `(1,5)` first (day 1, only option, taken), then `(2,5)` (backward from day 2, free, taken), then `(2,1000)` (backward from day 2 → taken → day 1 → taken → dropped entirely). Total profit **10**, and the single most valuable job never runs. The true optimum keeps the 1000-profit job and pairs it with whichever of the two profit-5 jobs fits the remaining day: total **1005**. **Why it fails:** deadline carries zero information about value — among jobs that could share a day, deadline order lets whichever one happens to be processed first claim the slot, which is exactly backward when the slots are scarce and the profits aren't equal.

**Attempt 2 — sort by profit correctly, but place each job at the earliest free day.** With the key fixed, the next natural mistake is in placement: scan forward from day 1 and take the first open slot, the default "assign the next available resource" rule from most scheduling problems.

Counterexample (verified): jobs `(2,100), (1,50)`, profit order already correct (100 before 50). Earliest-free-day placement: `(2,100)` scans from day 1, finds it free, takes day 1; `(1,50)` needs day ≤ 1, finds day 1 taken, is dropped. Total **100**. Latest-free-slot placement: `(2,100)` searches backward from day 2, takes day 2; `(1,50)` searches backward from day 1, takes day 1. Total **150**. **Why it fails:** placing a flexible job (wide deadline range) at the nearest day spends flexibility exactly where a rigid job (narrow range) might have nowhere else to go. This is the same "preserve what the remaining problem needs" mechanism as sorting by finish line, just applied to a placement decision instead of a sort key — see P1.

**What survives: richest job first, placed at the latest day it can still make.**

```go
type Job struct{ deadline, profit int }

func jobScheduling(jobs []Job) (count, profit int) {
	sort.Slice(jobs, func(i, j int) bool {
		return jobs[i].profit > jobs[j].profit // richest first
	})
	maxD := 0
	for _, j := range jobs {
		maxD = max(maxD, j.deadline)
	}
	day := make([]bool, maxD+1) // day[t] true once day t is taken
	for _, j := range jobs {
		for t := j.deadline; t >= 1; t-- { // latest free day at or before the deadline
			if !day[t] {
				day[t] = true
				count++
				profit += j.profit
				break
			}
		}
	}
	return
}
```

**Remaining implementation details:**

- **Boundary — the backward walk must include day 1.** Writing the loop as `t > 1` instead of `t >= 1` silently drops every deadline-1 job. Verified: a single job `(1, 50)` — with `t > 1`, the loop body never executes at all (`t` starts at 1, `1 > 1` is false), so the job is never scheduled and profit stays 0, versus the obvious correct answer of scheduling it for 50.
- **Size the day array by the maximum deadline seen, not by the job count.** `maxD` has to be a max over every job's deadline; sizing the array as `len(jobs)+1` instead assumes deadlines never exceed how many jobs there are. Verified, loud: a single job `(5, 10)` with the array sized `len(jobs)+1 = 2` — the backward walk starts at `t=5` and immediately indexes `day[5]` against a length-2 slice, panicking with an out-of-range index. Job count and deadline range are unrelated quantities; nothing about "5 jobs" bounds "the biggest deadline among them."
- **Domain — profit is assumed non-negative, exactly like IPO's capital gate (P6).** The code takes any job it finds a free slot for, with no sign check. Verified: a single job `(1, -5)` gets scheduled unconditionally (day 1 is free), landing on profit `-5` — strictly worse than scheduling nothing, which would score 0. The greedy is correct *because* the problem guarantees profit can't hurt you, not because the algorithm defends against it.
- **Ties are safe, verified.** Two jobs tied on profit but with different deadlines — say `(2,50)` and `(3,50)`, alongside a lower-value `(1,10)` — score the same total (110) whichever tied job is processed first, because latest-slot placement means a job never claims an earlier day than it needs regardless of processing order; it can't block a same-or-lower-value rival it wasn't going to yield to anyway.

**Patterns surfaced:** P1 (Attempt 1: deadline instead of value is the sort-key flavor; Attempt 2: earliest instead of latest is the *placement-direction* flavor of the identical mechanism — noted in P1's own scope). P5 (backward-loop boundary). P6 (array sizing tied to the wrong quantity; profit-sign assumption). P7 (profit ties confirmed safe).

---

## Beat 12 — Fuse The Two Cheapest

### Minimum Cost to Connect Sticks ([LeetCode 1167](https://leetcode.com/problems/minimum-cost-to-connect-sticks/))

Combine two sticks of lengths `x` and `y` into one of length `x + y` at cost `x + y`. Repeat until a single stick remains. Minimize total cost.

**Attempt 1 — fold the sticks in the order given.** "Combine sticks" reads like a plain left-to-right reduction — no sorting, no heap, just accumulate pairwise through the array.

Counterexample (verified): `sticks=[2,4,3]`. In-order fold: `2+4=6` (cost 6), then `6+3=9` (cost 9), total `15`. Smallest-two-first: `2+3=5` (cost 5), then `5+4=9` (cost 9), total `14`. **Why it fails:** every stick's length gets charged again at every merge level above it — a stick merged early sits inside more subsequent sums than one merged late. Folding in whatever order the array happens to hold ignores this multiplier entirely; it just got lucky that `[2,4,3]`'s in-order cost (15) isn't dramatically worse than optimal (14) here.

**Attempt 2 — repeatedly combine the two *largest* remaining sticks.** [Last Stone Weight (LeetCode 1046)](https://leetcode.com/problems/last-stone-weight/) — a genuinely similar-looking repeated-pairwise-heap problem — uses a max-heap. Pattern-matching the mechanism (heap, repeated combine) from that sibling problem without re-deriving *which extreme this objective wants* pulls straight toward a max-heap here too.

Counterexample (verified): `sticks=[2,4,3]`. Two-largest-first: `4+3=7` (cost 7), then `7+2=9` (cost 9), total `16` — worse than even the naive in-order fold (15), and worse than optimal (14). **Why it fails:** this is the exact mirror of the correct proof. Combining the two largest first pays the most expensive pieces immediately *and* folds that large sum back in to be charged again at every later level — maximizing the multiplier on the biggest costs instead of minimizing it. Last Stone Weight's max-heap is right for *its* objective (repeatedly cancel the two heaviest stones against each other); borrowing the mechanic without checking that this objective wants the same extreme is the mistake, not the heap itself.

**What survives: min-heap, fuse the two smallest, repeat.**

```go
func connectSticks(sticks []int) int {
	h := &minHeap{}
	*h = append(*h, sticks...)
	heap.Init(h)
	cost := 0
	for h.Len() > 1 {
		a := heap.Pop(h).(int)
		b := heap.Pop(h).(int)
		cost += a + b
		heap.Push(h, a+b)
	}
	return cost
}
```

**Remaining implementation details:**

- **Loop guard boundary — `> 1`, not `>= 1`.** A single stick needs zero merges. Verified, loud: `sticks=[5]` under a mistakenly-relaxed guard `h.Len() >= 1` enters the loop once, pops the only element (`Len` now 0), then tries to pop a second element from an empty heap — panics. The smallest possible input (one stick) is exactly the input that exposes a boundary slip a multi-stick test would never trigger.
- **Free choice of any pair is the load-bearing assumption.** The proof depends on being able to fuse *any* two remaining pieces, not just adjacent ones. [Minimum Cost to Merge Stones (LeetCode 1000)](https://leetcode.com/problems/minimum-cost-to-merge-stones/) looks identical on the surface but restricts merges to adjacent piles — the same greedy mechanic no longer applies, and the problem pushes to DP instead. Worth checking explicitly ("can I fuse any two, or only some?") before reaching for the heap, rather than assuming the free-pairing property just because the problem statement talks about combining pieces.
- **Magnitude.** Cost accumulates with merge *depth*, not just input size — a stick's length gets re-summed once per level above it, so total cost can grow well past what "n sticks, each up to `L`" suggests at a glance. Go's `int` absorbs this comfortably at the given constraints, but the growth is multiplicative with tree depth, not merely additive with `n`, and that's worth stating rather than assuming "small inputs, small totals."

**Patterns surfaced:** P8 (Attempt 2 — borrowing Last Stone Weight's max-heap mechanic without re-deriving which extreme this objective wants). P5 (loop-guard boundary). P6 (the free-pairing assumption, and the multiplicative-cost magnitude note).

---

## Beat 13 — Reduce To A Short List Of Candidates

### Minimum Score by Changing Two Elements ([LeetCode 2567](https://leetcode.com/problems/minimum-score-by-changing-two-elements/))

For an array, `low` is the smallest difference between any two elements and `high` is the largest. `score = low + high`. You may change any two elements to anything you like (each is a full rewrite, not a nudge). Minimize the score.

This is a different family from Beats 1-12: there's no walk to prove safe. The whole exercise is realizing the optimum can only take one of a few explicit shapes, computing each, and taking the best — so the wrong turns here are about *misreading how many resources you actually have*, not about picking the wrong sort key.

**Attempt 1 — spend one change on `low`, the other on `high`, as if the score's two terms need two separate changes.** The score is a sum of two independent-looking quantities, and the problem hands you exactly two changes — one clean-looking plan is to dedicate one change to killing `low` (make the closest pair equal) and the other to trimming `high` (nudge whichever endpoint sits furthest from the rest inward). It reads like matching resources to needs, one-for-one.

Counterexample (verified): `nums = [1,2,3,4,5,100,101]`. Spend change #1 on the closest adjacent pair (gap 1, e.g. `1` and `2`) to make them equal — `low = 0`. Spend change #2 on the single most extreme value, `101`, pulling it down to `100` — the *other* huge outlier, `100`, is left untouched, so `high` is still governed by it against the low end: `100 - 1 = 99`. Brute force over every way to spend the two changes (equivalently, every pair of positions "removed" from the range computation) finds the true optimum is `4` — this plan is off by more than 20x. **Why it fails:** the two changes aren't earmarked for `low` and `high` separately. The *same* two changed elements can do both jobs at once: any value assigned to a changed element can simultaneously equal its changed partner (killing `low` for free) *and* sit inside whatever range the untouched elements span (adding nothing to `high`). Treating "fix low" and "fix high" as two different budgets wastes one of only two changes you have.

**What actually reduces the problem: changing an element is the same as deleting it from the range computation.** Set both changed elements to any single value already present among the untouched ones — `low` is 0 (they're equal to each other) and `high` is exactly the spread of the `n - 2` elements left alone, because the duplicate you inserted sits inside their range by construction. So the only real question is *which two elements to leave out*. Sort the array; leaving out any two elements that aren't at an end can't shrink `high` at all (the true min and max both still sit in the remaining set, untouched), so only three exclusions are ever worth computing: the two smallest, the two largest, or one of each — the three ways there are to delete two elements off the ends of a sorted array.

```go
func minimizeSum(nums []int) int {
	sort.Ints(nums)
	n := len(nums)
	dropTwoSmall := nums[n-1] - nums[2] // exclude the two smallest
	dropTwoLarge := nums[n-3] - nums[0] // exclude the two largest
	dropOneEach := nums[n-2] - nums[1]  // exclude one from each end
	return min(dropTwoSmall, min(dropTwoLarge, dropOneEach))
}
```

Verified against both official examples (`[1,4,3,3] -> 0`, `[1,4,7,8,5] -> 3`) and against brute force — every pair of positions excluded from the range computation, 3,000 random arrays sized 3-8 — with zero mismatches.

**Attempt 2, after the reduction is understood: assume the "fair" one-from-each-end exclusion is always the answer, and skip computing the other two.** Once "exclude two elements" replaces "spend two changes," dropping one off each end looks like the obviously safe, symmetric default — why prefer a lopsided, both-from-the-same-side exclusion when both-sides feels balanced?

Counterexample (verified): the same `[1,2,3,4,5,100,101]`. Sorted, `dropOneEach = nums[5] - nums[1] = 100 - 2 = 98`. `dropTwoLarge = nums[4] - nums[0] = 5 - 1 = 4` — dropping *both* outliers (`100` and `101`) off the same, heavy side beats the symmetric choice by 94. **Why it fails:** "one from each end" only wins when the array's mass is roughly balanced around its middle. The moment the outlier weight sits lopsided on one side (a cluster of small values, then a cluster of huge ones, as here), excluding two off the heavy side clears far more range than a token exclusion from each side does. All three candidates have to be computed and compared — none dominates the others in general.

**Remaining implementation details:**

- **Small `n` is safe, verified.** `nums.length >= 3` is the stated constraint. At `n = 3`, all three formulas collapse to comparing an element against itself, giving `0` for every input — correct, since changing 2 of 3 elements always leaves exactly one element standing, whose range against itself is 0. Verified on `[5,1,9]`, `[7,7,7]`, `[1,2,3]`.
- **Sign is irrelevant, verified — even though the problem never exercises it.** LeetCode constrains `1 <= nums[i] <= 1e9`; the proof never uses sign, only relative order, so it holds unchanged on `[-50,-3,-2,-1,0,1,90]` and across 2,000 random negative/mixed-sign trials. Worth stating explicitly, same as Non-overlapping Intervals' sign-agnostic proof (P6) — the difference here is the input domain never actually tests it, so nothing in the given examples would catch a sign-dependent bug if one existed.
- **Descending sort without re-deriving the indices breaks in a self-announcing way.** Sorting descending and leaving the formulas as `nums[n-1]-nums[2]` etc. untouched (P3's half-reversal, verified) produces `-98` on the counterexample above — a negative score, which is impossible by definition (`high >= 0`, `low >= 0`). Unlike Non-overlapping Intervals' descending-sort bug (also P3), which silently returns a wrong-but-plausible count, this one hands you an impossible value — a rare case where the half-reversal pitfall is self-flagging rather than silent.
- **Ties are safe, verified.** Arrays with heavy duplication (values drawn from a 5-value range, 2,000 random trials, sizes 3-10) never diverged from brute force — whichever duplicate copies land at the boundary indices, the three candidate values are unaffected, because the formulas only ever read off sorted positions, not identities.

**Patterns surfaced:** P36 (new — see `pitfall-patterns.md`: the score's two terms look like they need two separate changes, but the same action can zero one term and shrink the other at once), P1 (the "fair, one-from-each-end" exclusion is itself an intrinsic/symmetry-looking heuristic that doesn't measure which exclusion actually shrinks the remaining range the most — verified beaten by an all-from-one-side exclusion), P3 (descending sort without re-deriving the indices, this time failing loudly with an impossible negative score instead of silently), P6 (sign-agnostic proof, confirmed even though the problem's own domain never forces the check), P7 (safe tie, duplicate-heavy stress test).

---

*This note covers every problem in `greedy-staff-interview-prep-go.md`'s "Problem set created" lists across Beats 1 through 12, plus Beat 13 (Minimum Score by Changing Two Elements) drawn from the tutorial's broader candidate-listing family — full coverage of that tutorial's twelve sections plus its closing DP-boundary section, with one extra dissection layered on top. `pitfall-patterns.md` holds the reusable shapes extracted along the way — that catalog keeps growing as this note (or a future one, on a different tutorial) surfaces new ones. `decision-archaeology-monotonic-stack-queue.md` does the same dissection for `monotonic-stack-queue-recreated.md`.*
