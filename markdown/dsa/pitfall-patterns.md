# DSA Pitfall Patterns: A Growing Catalog

This file is not a checklist. A checklist implies the list is complete; it isn't, and it never will be. This is a catalog — append-only, grown one dissection at a time, of the *shapes* of mistake that keep recurring once you've watched enough candidates (including past-you) take a wrong turn on a solved problem.

## Where entries come from

Every entry here was extracted from a problem-specific dissection in `decision-archaeology.md` (the greedy tutorial) or `stack-queue-decision-archaeology.md` (the stack/queue tutorial), which play out how a candidate would actually arrive at a solution — first instinct, why that instinct is attractive, the counterexample that kills it, the next instinct, and so on. A pattern only earns a slot in this file once it has shown up in **at least two** problems with a genuinely similar shape, or once it's clearly general enough that it will. A one-off mistake that's specific to a single problem stays in that problem's dissection and doesn't get promoted here. (P2 and P4 below are the current exceptions — each has one instance so far but is general enough in mechanism that it's kept as its own entry rather than folded into a broader one; watch for a second instance to confirm them.)

This catalog is shared across every tutorial's decision-archaeology note — a pattern extracted from a greedy problem and a pattern extracted from a stack problem land in the same entry whenever the underlying shape matches, because the point of this file is that the shape doesn't care which data structure it showed up in.

## How to add to this file

1. Finish a dissection in `decision-archaeology.md` first. Don't invent a pattern in the abstract — extract it from a concrete wrong turn you just verified.
2. Check whether the wrong turn matches an existing entry's *shape*, not just its surface. "Sorting by the wrong field" and "picking the wrong greedy key" are the same shape even if one is about intervals and the other about coin denominations.
3. If it matches, add a line to that entry's "Seen in" list. If it doesn't, give it the next `P#` and write it up using the template below.
4. Keep each entry short: the instinct, why it's wrong, one *verified* counterexample or a pointer to one, and the tell that would have caught it before writing code.

## Entry template

```
### P# — Name
**The instinct:** what a reasonable candidate reaches for, and why it feels right.
**Why it fails:** the mechanism, not just "it's wrong."
**Seen in:** problem — one-line description of the concrete counterexample.
**The tell:** the question that catches this before you commit to code.
```

---

## Catalog

### P1 — Sort by the item's own property, not its effect on what's left

**The instinct:** order items by something intrinsic and easy to read off the item — when it starts, how long it takes, its face value — because that's the field your eye lands on first. This shows up not just as a full-array sort key, but as a selection rule at a single decision point too: picking the nearest of several known candidates, say, instead of the biggest.
**Why it fails:** the field that makes a greedy choice safe is the one that measures how much of the *remaining* problem the item consumes, not a property of the item in isolation. Two items can look similar on the intrinsic field and be totally different in how much future room they cost.
**Seen in:**
- Non-overlapping Intervals — sorting by **start** time: `[0,10],[1,2],[3,4]` sorted by start greedily keeps `[0,10]` first, blocking both others; the optimum keeps 2 by never touching the long interval first.
- Non-overlapping Intervals — sorting by **duration**: `[0,5],[5,10],[4,6]` — the shortest interval `[4,6]` (length 2) is picked first and conflicts with both of the longer, mutually-compatible `[0,5]` and `[5,10]`, dropping the answer from 2 to 1.
- Maximum Events That Can Be Attended — sorting by start a third time, now behind a heap: `C=[1,1],A=[1,3],B=[2,2]` processed in start order attends only 2 events; the correct earliest-end-first heap attends all 3.
- Assign Cookies — handing over *a* sufficient cookie instead of the *smallest* sufficient one: `g=[1,2], s=[2,1]` gives 1 content child instead of the optimal 2.
- Maximum Units on a Truck — sorting by each box type's **total** units (`[[1,100],[3,40]]` picks the higher-total type first, scoring 120 instead of the optimal 180) and separately by raw **box count** (`[[1,100],[5,1]]` scores 3 instead of 102) — two different intrinsic fields, same mistake, verified by brute force.
- Lemonade Change — "spend the five, hoard the ten" inverts which bill is actually more flexible: `[5,5,5,5,10,20,10]` fails under hoard-the-ten but succeeds under spend-the-ten-first, because a ten can only ever pay a $15 change while a five can pay either a $10 or contribute to a $15.
- Gas Station — a single station's own surplus `gas[i]-cost[i]` is an intrinsic property: `gas=[3,3,2,0], cost=[1,0,5,2]` has its largest single surplus at station 1, but the only valid start (verified unique) is station 0, with a smaller surplus.
- Course Schedule III — sorting by duration instead of deadline, with the refund mechanism held fixed so only the key changes: `[4,4],[1,10]` scores 1 course under duration order, 2 (optimal) under deadline order.
- Minimum Refueling Stops — choosing the **nearest** reachable station over the **biggest**, at a single decision point rather than a full sort: `target=26, startFuel=10, stations=[[2,5],[3,20]]` takes 2 stops nearest-first, 1 stop biggest-first.
- Single-Threaded CPU — sorting/processing by **arrival** (when a task became a candidate) instead of duration (how much timeline it consumes): `[[0,5],[0,1],[0,2]]`, all arriving at once, runs the longest job first under FCFS (`[0,1,2]`) instead of shortest-available-first (`[1,2,0]`).
**The tell:** ask "does this field bound how much of the remaining problem this item can block?" If the answer is no, it's an intrinsic-property sort (or pick), not a future-impact one — keep looking for the right key.

### P2 — Sorting erases a dimension the objective still needs

**The instinct:** sort the array to make a two-pointer or greedy pass possible, because sorting is free and usually harmless.
**Why it fails:** sorting is safe exactly when the proof only depends on the *relative order* of one field. It is unsafe the moment position (index, original pairing, original width) is itself part of what you're optimizing — sorting silently throws that information away and there's no way to recover it afterward.
**Seen in:** Container With Most Water — sorting heights descending and pairing the two tallest walls finds walls of height 100 sitting adjacent (width 1, area 100) instead of two moderate walls of height 15 sitting 20 apart (width 20, area 300); index *is* the width dimension, and sorting by height throws index away.
**The tell:** ask "if I sort this, do I still have access to the thing the objective is actually a function of?" For interval endpoints, yes (only order matters). For container walls, no (position is the width).

### P3 — Half-reversal: flipping direction without re-deriving the invariant

**The instinct:** "if ascending order works, descending should too — just walk the other way," or more generally, carry a piece of state (a frontier, a reset point, a stack comparison) forward across a change without fully re-deriving what it has to mean after the change.
**Why it fails:** reversing a sort/scan direction, or flipping one comparison in an otherwise-copied algorithm, is only safe if you also redefine what the carried state means at each step. Doing it partially produces a pass that looks plausible and is simply wrong.
**Seen in:**
- Non-overlapping Intervals — sorting by end **descending** while keeping the unchanged `iv[0] >= end` compatibility check and `math.MinInt` initialization breaks immediately, because `end` starts at the latest finish time and every later comparison is meaningless.
- Queue Reconstruction by Height — sorting **ascending** (the default direction every earlier beat trained) without re-deriving that the insertion index `k` only means "taller-or-equal in front" when everyone already placed is in fact taller-or-equal: `[[7,0],[4,4],[7,1],[5,0],[6,1],[5,2]]` sorted ascending and inserted at index `k` produces three separate violated counts.
- Gas Station — two independent half-reversals of the same running-balance idea: resetting the frontier at the failing station `i` instead of `i+1` (`gas=[1,5,5], cost=[4,0,4]` wrongly reports station 0 as valid when only station 1 is), and tracking cumulative raw gas against a single leg's cost instead of the cumulative net balance (`gas=[3,5,4], cost=[3,6,2]` wrongly reports station 0 when only station 2 is valid).
- Remove K Digits — building a **non-increasing** stack (pop when the incoming digit is *smaller*) instead of non-decreasing: on `"1432219", k=3` this produces `"4329"`, popping the leading `'1'` to make room for `'4'` — the right stack-and-pop shape, wrong comparison direction, which is actually correct for a "largest number" variant of this problem, not this one.
- IPO — the affordability gate `capital[i] <= w` is a frontier that must be re-evaluated after every pick, exactly like `end` in Non-overlapping Intervals; freezing it at the starting `w` instead of the current one undercounts (`profits=[2,3,5], capital=[0,1,2], k=2, w=0` scores 2 instead of the correct 7).
- Single-Threaded CPU — the idle-time frontier must be explicitly advanced when nothing is available; leaving it untouched hangs the loop entirely (verified non-terminating on `[[1,2],[100,1]]` under a `continue`-without-advancing version) rather than merely producing a wrong count — the same un-rederived-carried-state failure surfacing as a hang instead of a silent miscount.
- Minimum Cost to Make at Least One Valid Path in a Grid — a new flavor, not just a new instance: a 0-1 BFS deque with cost-0 and cost-1 pushed to the *wrong* ends (cost-1 to the front, cost-0 to the back) stays **correct** on 20,000 random-grid trials (verified zero mismatches against a reference Dijkstra) because the relaxation itself degrades into valid Bellman-Ford-style reprocessing rather than breaking — but it silently gives up the deque's linear-time guarantee, with measured pop counts climbing from `3.4×` the correct version's at `n=5` to `30.5×` at `n=20`, a ratio that keeps growing rather than converging. The first instance of this pattern where the half-reversal is silently *slow* rather than silently *wrong* — worth telling apart from every instance above, since "I tested it and got the right number" doesn't catch it.
**The tell:** before reversing or flipping anything, state in one sentence what the carried state means at each step. If you can't restate it for the changed version, the change isn't done yet — you've only flipped one line of it. And don't assume a half-reversal that still returns the right answer on your test cases is therefore fine — check what invariant it was supposed to preserve and whether silently losing it costs correctness or "only" costs the complexity bound.

### P4 — A monotonic step-variable is not a monotonic answer

**The instinct:** if the quantity driving the loop shrinks (or grows) every step, assume the quantity you're optimizing does too, and stop early when it "gets worse."
**Why it fails:** the loop variable (width, an index, a count) being monotonic tells you the loop terminates. It says nothing about whether the value you're computing from it each step is monotonic — that value is usually a product or combination of the monotonic variable and something that moves independently.
**Seen in:** Container With Most Water — width shrinks every step of the two-pointer walk, but area does not: on `[1,8,6,2,5,4,8,3,7]` the area sequence is `8, 49, 18, 40, 16, 15, 4, 6` — it rises *after* falling, three separate times, even though width is falling the whole way.
**The tell:** name the monotonic quantity precisely. If it isn't literally the quantity you're maximizing/minimizing, you cannot early-exit on it — track a running best across the whole pass instead.

### P5 — Boundary convention (or an entire safety condition) copied from a similar-looking past problem

**The instinct:** reuse the `<` vs `<=` decision — or, more broadly, an entire safety/feasibility condition — from the last problem that looked like this one, because rederiving it feels redundant.
**Why it fails:** two problems that look structurally identical can define the boundary, or the condition that makes a step safe, oppositely — and nothing about the code will crash to tell you. You just get an answer that's silently off by however many boundary cases exist in the test data. (Minimum Refueling Stops below is the one instance so far where this fails *loudly* instead of silently — worth noting both flavors exist.)
**Seen in:**
- Non-overlapping Intervals treats touching intervals (`[1,2]` then `[2,3]`) as compatible — `iv[0] >= end` — removing 0 from `[1,2],[2,3],[3,4]`. Minimum Arrows to Burst Balloons treats the same touching pair as poppable by one arrow — `s > end`, the opposite comparison — needing only 2 arrows for the same three intervals, not 3.
- Maximum Events That Can Be Attended — expiration must be `end < day`, not `end <= day`; the latter discards a single-day event the instant it's pushed, before it can ever be attended.
- Assign Cookies — "content" is `s[j] >= g[i]`; flipping to `>` silently undercounts every exact match (`g=[1],s=[1]`: 1 content child under `>=`, 0 under `>`).
- Boats to Save People — "at most `limit`" means `<=` is a fit, not an overflow (`2+3=5<=5` at `limit=5` fits).
- Minimum Refueling Stops — `stations[i][0] <= fuel` is the reachability boundary; flipping to strict `<` turns a reachable target (`target=10, startFuel=5, stations=[[5,5]]`) into a reported `-1` — a loud failure, not a silently-off number, but the same root cause: an unstated convention picked without rederiving it from this problem's own definition of "reachable."
- Remove Duplicate Letters — generalizes this pattern one level up from an operator to an entire condition: Remove K Digits' pop rule is safe because it's budgeted by `k`; copying it verbatim into a problem with no removal budget (every letter must appear, from *some* occurrence) silently drops a letter that never recurs (`"cbacdcbc"` loses `'d'` under the bare rule) — the missing piece isn't a flipped operator, it's the entire "will this recur later" feasibility guard.
- Best Time to Buy/Sell Stock II — a candidate for broadening this pattern further, not yet a second confirmed instance of the same shape: importing Stock I's single buy-low/sell-high pair wholesale (not just a boundary operator, the *entire solution shape*) into the unlimited-transactions variant loses money on `[7,1,5,3,6,4]` (5 vs the true 7) — flagged here as a watch item; if a second "imported the whole sibling algorithm" case turns up, split it into its own entry.
- IPO — the `capital[i] <= w` affordability boundary; flipping to strict `<` on `capital=[5], profits=[10], k=1, w=5` silently excludes a project that costs exactly what you have (`15` becomes `5`).
- Reorganize String — the feasibility bound is `maxFreq <= ceil(n/2) = (n+1)/2`, not `n/2`; verified tight on both sides (`"aaab"` correctly infeasible, `"aab"` correctly feasible), and the floor-vs-ceil integer-division slip is an easy one-character miscopy with no crash to flag it.
- Task Scheduler — two condition pieces silently droppable in the same closed-form answer: the `numMax` term (how many tasks tie for busiest, not just whether one exists — dropping it undercounts by exactly the tie count) and the outer `max(len(tasks), ...)` (dropping it undercounts whenever enough distinct busy tasks absorb every cooldown gap — verified `"AAABBBCCCDDDEEE"`, cooldown 2, needs the `max` to reach the correct 15 instead of a raw-formula 11).
- Single-Threaded CPU — the arrival boundary `<= time`, not `< time`; verified to fail in the same catastrophic way as a missing idle-jump (see P3) rather than merely silently — both leave the sweep pointer permanently unable to advance and the loop never terminates.
**The tell:** restate the problem's own boundary or safety rule in your own words, from *this* problem's statement, before picking the comparison operator or reusing a condition. Never infer it from a problem that merely rhymes.

### P6 — Domain-assumption creep

**The instinct:** assume the input is non-negative, distinct, sorted, bounded, or otherwise "nice," because most past instances of similar-looking problems had that shape — or because the problem's stated constraints guarantee it and the code never checks it explicitly.
**Why it fails:** most greedy and two-pointer proofs depend only on the *relative order* of values, not their sign or distinctness — but if you never checked that explicitly, you're relying on luck, not a proof. And when a domain guarantee the code silently leans on gets violated by a variant or an edge case outside the stated constraints, nothing flags it; you get a plausible wrong answer or, occasionally, unbounded recursion.
**Seen in:**
- Non-overlapping Intervals and Container With Most Water both stay correct with negative or mixed-sign coordinates, because both proofs only ever compare values pairwise and never use sign or magnitude directly.
- Candy and Best Time to Buy/Sell Stock II — both verified sign-agnostic the same way (ratings/prices can go negative or mixed-sign without changing the answer, since only relative order between adjacent elements is ever compared).
- Lemonade Change — a different flavor: modeling change as a fungible dollar *sum* instead of discrete five/ten *counts* is a domain-assumption failure, not a sign/distinctness one. `[5,5,10,10,20]` has "$30 collected, $15 owed" (sum model says yes) but zero fives left to complete the required ten-plus-five shape (count model correctly says no).
- Maximum Events That Can Be Attended — looping one calendar day at a time is only cheap because the problem bounds the day range; a sparse-events-over-a-huge-range variant would need to sweep event start/end points instead, an assumption worth naming rather than a free lunch.
- Largest Number — the concatenation comparator has no notion of sign; the problem's own non-negative-integers constraint is load-bearing, not incidental.
- Jump Game II — the accepted solution never checks the reachability precondition LeetCode 45 itself guarantees; fed an actually-unreachable array (`[1,0,0,0]`), it doesn't error, it silently returns a plausible-looking jump count.
- Best Time to Buy/Sell Stock II — the greedy assumes transactions are free, instantaneous, and unlimited; adding a per-transaction fee (LeetCode 714) or a cooldown day (LeetCode 309) falsifies "sum every positive delta" specifically *because* those variants remove the assumption this proof leans on.
- Coin Change — a stray `0` denomination is harmless in the bottom-up DP (`dp[x-0]+1` is never an improvement over `dp[x]`) but the equally natural top-down memoized version of the *same recurrence* recurses infinitely on it (`rec(x-0)` calls `rec(x)` again before any base case) — the consequence of the same unstated assumption depends on which DP style you reach for first.
- IPO — the "take the best affordable project" proof depends on `profits[i] >= 0`; verified a hypothetical negative-profit project gets force-taken anyway (it's the only heap entry), landing strictly worse off than doing nothing — the greedy is correct *because* the problem guarantees profit can't hurt you, not because the algorithm checks it.
**The tell:** ask "does my proof step ever use the sign/magnitude/distinctness, or only the relative order — and if the code relies on a stated constraint holding, what happens the instant it doesn't?" State the assumption explicitly rather than letting it hide.

### P7 — Tie-break assumed safe (or unsafe) without checking interchangeability

**The instinct:** when two items compare equal on the sort key, assume it doesn't matter which one the sort puts first (or assume it always does).
**Why it fails:** a tie is safe only when the tied candidates are *interchangeable for every later decision*, not merely equal on the current key. Some problems have exactly that property; others need a secondary key precisely because the tied items behave differently downstream.
**Seen in — safe ties (verified interchangeable):**
- Non-overlapping Intervals — three intervals ending at 3 all leave the frontier at `end = 3` regardless of order.
- Maximum Events That Can Be Attended — two open events with equal end are interchangeable for which one gets attended today.
- Assign Cookies and Maximum Units on a Truck — both stress-tested (thousands of shuffled trials) with no change in outcome across ties.
- Boats to Save People and Course Schedule III — safe by the same interchangeability logic; Course Schedule III additionally verified across all 6 permutations of a 3-way tie.
- Minimum Refueling Stops — a third confirmation of the same safe shape, two equal-fuel stations.
- Partition Labels — the tie question doesn't even arise: two distinct letters can never share a last-occurrence index (each string position holds one character), confirmed structurally impossible by pigeonhole, not merely untested.
- IPO — two projects tied on profit are interchangeable because they cost the identical amount of the one thing that matters (capital), so which one the heap pops first never changes what unlocks next.
- Reorganize String — characters tied on frequency are interchangeable; the hold-back rule applies identically regardless of which tied character is on top.
**Seen in — unsafe ties (need a secondary key):**
- Queue Reconstruction by Height — tied heights are **not** interchangeable; the person with the smaller `k` must be inserted first. Getting it backwards verified two distinct failure modes depending on the implementation: a Go slice-bounds **panic** (`[[6,0],[6,1],[5,0]]`, inserting `[6,1]` at index 1 into a length-1 slice overruns the array) and, in a clamping-insert implementation, silent index corruption with no crash at all (`[[7,0],[7,1],[6,1],[5,0],[5,2]]` places `(5,2)` where only 3 people are in front instead of the required 2).
- Single-Threaded CPU — duration ties are **not** interchangeable; the problem's own rule requires the smaller original index to run first (`[[0,3],[0,3]]` must return `[0,1]`). Total schedule length is identical either way — which is exactly what makes this trap easy to fall into — but the required *order* is not, so an implementation that assumes "the timing comes out the same either way" returns a wrong answer by the problem's own stated tie-break.
- Asteroid Collision — equal-magnitude collisions are **not** interchangeable with either neighboring outcome; the problem defines a third, distinct behavior for the tie (both destroyed) that isn't "the bigger one wins" with the tiebreak rounded either direction. Lumping `top >= -x` into a single "x dies" branch (verified on `[5, -5]`, expected `[]`) reports `[5]` — the destroyed-both case silently absorbed into "top wins," the same shape as an unsafe sort tie-break, just arriving as an `if`/`switch` branch instead of a comparator.
**The tell:** ask "if I let the tie go the other way, does every later step of the algorithm produce the same outcome?" If you can't answer without tracing it through, don't assume the tie is free — and check whether "unsafe" fails loudly (crash) or silently (wrong answer, no signal) in your specific implementation, since that changes how dangerous it is to get wrong. The same question applies to a comparison branch, not just a sort key — ask it anywhere two cases could plausibly be merged into one.

### P8 — Mechanical pattern-matching without re-deriving which side moves

**The instinct:** recognize a memorized shape — "two pointers converging from the ends," "sort then scan" — and apply the template without re-deriving *which* side the current state licenses moving, or without carrying over the precondition that makes the template's positions mean what they're supposed to mean.
**Why it fails:** the correctness of a template like converging two pointers depends entirely on (a) always retiring the side that is *provably* not going to do better where it is, and (b) any precondition (like sortedness) the template quietly assumes. Moving a fixed side, or applying the pointer mechanics to unsorted data, abandons the proof and can skip the true optimum.
**Seen in:**
- Container With Most Water on `[10,1,2,1]` — the correct "move the shorter wall" pass finds the true best of 4; mechanically always moving the left pointer instead finds only 3, missing the optimum entirely.
- Boats to Save People — two flavors of the same mechanical error: pairing heaviest-with-heaviest never even considers the lightest person as the heaviest's partner (`[1,2,2,3], limit=4` scores 3 boats instead of the optimal 2), and applying the extremes-pointer mechanics to the **unsorted** array borrows the pointer motion without the sortedness precondition that makes "leftmost/rightmost" mean "lightest/heaviest" in the first place (`[4,2,3], limit=5` scores 3 boats unsorted vs 2 sorted).
- Reorganize String — ranking characters by frequency (the correct signal) but then constructing the answer by concatenating each character's run instead of interleaving with a hold-back buffer: `"aaabbb"` produces itself verbatim, which has adjacent duplicates at every run boundary despite a valid rearrangement (`"bababa"`) existing. Getting the *ranking* right doesn't help if the *construction* step ignores what the ranking was for.
- Minimum Cost to Make at Least One Valid Path in a Grid — reusing the immediately-preceding problem's plain-FIFO grid-BFS template (right idea for "shortest path in an unweighted grid," carried over unexamined) onto a grid where edges cost 0 *or* 1, not uniformly 1: verified on `grid=[[1,1,3],[3,2,2],[1,1,4]]`, correct minimum cost is `0` (a free arrow-only path exists) but plain-queue BFS returns `1`, because FIFO order tracks hop count, not accumulated cost, and nothing in the borrowed template lets a 0-cost discovery jump ahead of an already-queued 1-cost one.
**The tell:** before writing the pointer-update line, state in one sentence *why* the side you're about to move can never be part of a better answer than the one you already have — and separately confirm any precondition (sortedness, a specific invariant) the template needs is actually in place. If you can't state either, you're pattern-matching, not deriving. The same check applies to reusing a whole traversal template (BFS, DFS) between consecutive problems — restate what made the *previous* problem's template correct (uniform edge cost, in this case) before assuming it still holds.

### P9 — No exchange argument exists at all

**The instinct:** treat a failed greedy attempt the same way P1–P8 do — assume a correct sort key, tie-break, or undo mechanism is still out there, and keep hunting for it.
**Why it fails:** P1–P8 are all repairs to a greedy that *does* have a valid exchange argument somewhere — a different key, a heap, a refund, a secondary tie-break. Some problems have none, at any key: the feasible sets don't form a matroid, so no partial optimal solution can absorb the greedy choice and stay optimal. No amount of re-deriving the sort key fixes this; the fix is switching to DP (try every branch, keep the best), not finding a smarter greedy.
**Seen in:** Coin Change, coins `{1,3,4}`, amount `6` — exhaustive enumeration shows the only minimum-count (2-coin) decomposition is `{3,3}`; none of the minimum-count decompositions contain a `4`, so greedy's first pick (the largest coin, `4`) cannot be swapped into any optimal solution at all — unlike Non-overlapping Intervals, where greedy's first pick provably *can* always be swapped into some optimal solution's first slot.
**The tell:** run the failure-signature check before hunting for a better key — does a locally worse choice ever enable a strictly better whole? Do choices interact non-locally? Would restoring feasibility require undoing more than one past choice at once? Is the objective a count of configurations rather than a single best one? Any "yes" means stop looking for a greedy repair and reach for DP. (Full failure-signature table: `greedy-staff-interview-prep-go.md` Beat 9.)

### P10 — A one-directional pass can't certify a bidirectional or forward-looking constraint

**The instinct:** decide whether position `i` satisfies the rule using only what a single-direction scan has accumulated by the time it reaches `i`.
**Why it fails:** some constraints depend on information the scan hasn't reached yet in that direction — a neighbor on the *other* side, or an occurrence further ahead. A single pass can enforce only the half of the rule whose direction matches the scan; the other half needs either a second pass from the other direction (merged with `max`/`min`) or precomputing the missing future information before the pass runs.
**Seen in:**
- Candy — a left-to-right-only pass satisfies the left-neighbor rule but not the right-neighbor rule (`[1,2,3,2,1]` scores 8 instead of the correct 9); merging a left-to-right and a right-to-left pass with `max` (not an overwrite — verified an overwrite reintroduces violations) gets both.
- Partition Labels — cutting the instant a letter repeats, instead of extending the segment to every seen letter's *last* occurrence (precomputed before the pass), fragments `"ababcbacadefegdehijhklij"` into 10 pieces instead of the correct 3, splitting six letters across fragments.
**The tell:** ask "does verifying this decision require information my scan hasn't reached yet?" If yes, add a second pass from the other direction, or precompute the missing information before the single pass runs.

### P11 — Committing to one path instead of carrying the whole reachable frontier

**The instinct:** from the current state, take the single best-looking next state (the longest jump, the nearest option) and move on — because that's what "being greedy" sounds like it should mean.
**Why it fails:** when a whole range of states is simultaneously reachable, collapsing to the one state a mechanical walk happens to land on discards every other live option — and a discarded option can set up a strictly better next step than the one that looked locally best. The fix is to track the *farthest* (or best) a whole level of reachable states can set up, not to jump to whichever single state looks best right now.
**Seen in:**
- Jump Game — always jumping to the farthest immediately-reachable index misses a reachable path entirely on `[2,3,1,0,4]` (reports unreachable; the true path is `0 -> 1 -> 4`, which requires *not* taking the longest jump at step one).
- Jump Game II — the same rule, now for minimizing jump count: `[2,3,1,1,4]` takes 3 jumps under always-jump-farthest, versus the true minimum of 2 (`0 -> 1 -> 4`) found by tracking the farthest reach the *entire current level* sets up, across every index in it, not just the one landed on.
**The tell:** ask "am I choosing among everything reachable at this level, or only the one state my last move happened to land me on?"

### P12 — Computing the objective straight from an item's payoff, without modeling what gates eligibility

**The instinct:** rank or total up items by what they're worth (profit, count), because that's the quantity the objective is built from, without separately modeling the constraint that determines whether — or when — an item is actually usable at all.
**Why it fails:** the sort key isn't necessarily wrong (in IPO, ranking by profit is exactly what the accepted solution does, inside the heap); the bug is skipping, or freezing, a *separate* eligibility test that decides whether an item is even in the candidate pool this round. A payoff you can't yet collect, or a constraint gap you haven't modeled, isn't part of the achievable objective no matter how it ranks.
**Seen in:**
- IPO — ranking projects by profit alone, with no capital gate at all, picks a project you cannot afford (`profits=[5,3], capital=[10,0], k=1, w=0` — profit-first reports 5, but only the profit-3 project is actually startable at `w=0`; correct answer 3).
- Task Scheduler — computing total time as `len(tasks)`, with no model at all for the idle time the cooldown constraint forces: `"AAABBB"`, cooldown 2, needs 8 time units, not 6, because nothing else is available to fill the forced gaps between repeats of the same task.
**The tell:** ask "does every item this ranking considers actually have a way to be used right now — and if not, is that gate itself being tracked and re-checked, not just assumed away?"

### P13 — An aggregate count stands in for a matched, typed, or ordered structure

**The instinct:** reduce a structural claim ("every opener has a matching closer," "no prefix ever has more closers than openers") to a single tally or running total, because the tally is easy to compute and *looks* like it's tracking the same thing.
**Why it fails:** a tally discards exactly the information — order, type, or position — that the structural claim actually depends on. Two inputs can have identical tallies (or an identical final balance) while one is valid and the other isn't; the tally can't tell them apart because it was never designed to.
**Seen in:**
- Valid Parentheses — per-type counting (`"([)]"`, balanced counts of each bracket type, reports valid) and a single cross-type running balance (same input, never goes negative, ends at 0, also reports valid) both collapse order/type information the "matching and nesting" rule actually needs — two independently wrong aggregates on the same counterexample.
- Minimum Add to Make Parentheses Valid — `abs(opens - closes)` on `")("` computes `0` (reporting already valid) when the correct answer is `2`; the subtraction can't see that the very first character already violates the prefix rule, only that the final tally happens to balance.
**The tell:** ask "does this number depend on where or in what order things occurred, or only on how many?" If the problem's own rule is stated in terms of order, prefixes, or type-matching, a plain count or sum is necessarily throwing that away — track the structure directly (a stack, a two-part counter split by which side is still recoverable) instead of summarizing it.

### P14 — A merge rule correct for the general case still needs its own branch for the rule's stated degenerate case

**The instinct:** implement the general formula a problem states (`(A) = 2·A`) and let it naturally cover the base case too, on the assumption that the base case is just the general case with a smaller input.
**Why it fails:** some problems state the base case as a *separate* rule (`"()" = 1`), not as something the general formula happens to specialize to. Plugging the base case's actual value into the general formula can silently produce the wrong number if the two rules don't agree arithmetically at that point.
**Seen in:** Score of Parentheses — `contribution := 2 * inner` with no branch for `inner == 0` computes `2 * 0 = 0` for an empty pair `"()"`, when the problem's own separately-stated rule says `1`; the gap propagates upward through every level that ever bottoms out on an empty pair, verified wrong on both `"()"` (0 vs 1) and `"(())"` (0 vs 2).
**The tell:** when a problem states multiple rules (a base case and a combining/wrapping case), check whether the combining case's formula, evaluated *at* the base case's input, actually reproduces the base case's stated value. If it doesn't, the base case needs an explicit branch — it is not free.

### P15 — A shared mutable accumulator must be reset the instant it's captured into a frame, or the next user of the variable inherits stale state

**The instinct:** snapshot a scratch variable's current value into a newly pushed frame (correctly), then move on without a separate line that resets the scratch variable itself, since it feels like the capture already "used it up."
**Why it fails:** capturing a value into a frame copies it; it does not clear the original. If the same scratch variable is about to be rebuilt by the next entity in the input (the next number's digits, the next segment's text), and nothing reset it first, the new construction silently starts from the old value instead of from zero.
**Seen in:** Decode String — `k` correctly captured into `frame{k: k}` on `[`, but never reset to `0` afterward: on `"2[a]3[b]"`, the digit `3` that follows doesn't overwrite `k`, it accumulates onto the leftover `2` (`k = 2*10+3 = 23`), producing `b` repeated 23 times instead of 3 — verified, output length 25 instead of the correct 5-character `"aabbb"`.
**The tell:** every time a scratch variable is captured (into a frame, into a result, into anything that outlives this iteration), ask "does anything downstream still read this variable directly, expecting it to start fresh?" If yes, the reset is part of the capture, not an optional follow-up — write them on adjacent lines so it's obvious if one goes missing.

### P16 — Omitting a sentinel that absorbs the first or outermost operation forces a special case, or crashes outright

**The instinct:** start a stack, running frontier, or accumulator "empty" (a `nil` slice, a genuinely absent initial value), on the theory that a sentinel is just unnecessary padding before real data arrives.
**Why it fails:** many pop/merge/comparison steps assume there's always something beneath the current frame to fold into, or something before the current element to compare against. Without a placeholder value serving that role, the very first (or outermost) operation has nothing to reach for — and unlike most boundary mistakes in this catalog, the result here is as often a crash as a silently wrong number, which at least fails loudly.
**Seen in:** Score of Parentheses — starting the stack as `nil` instead of `[]int{0}` panics with an out-of-range index the instant the outermost pair closes, because the merge step (`st[len(st)-1] += contribution`) has no parent frame left once the only real frame has just been popped. (The same move appears from the correct side in `decision-archaeology.md`'s Non-overlapping Intervals, where `end := math.MinInt` plays the identical role for a running frontier instead of a stack — cited there as a technique, not a mistake, but the same shape: a sentinel removes the need for a first-time special case.)
**The tell:** before writing the pop/merge/comparison step, ask "what does this code do on the very first (or outermost) call, when there's nothing real to fold into or compare against yet?" If the honest answer is "it would need an `if empty` branch," a sentinel initial value is very likely the cleaner fix — and if you already reached for one, double check it's actually seeded before the loop runs, not left implicit.

### P17 — A current element that can interact with more than one existing frame needs the interaction to cascade, not fire once

**The instinct:** resolve the interaction between an incoming element and the top of a stack with a single check — compare, react, move to the next input element — because the problem statement describes "two things colliding" as a pairwise event.
**Why it fails:** destroying or altering the top can expose a *new* top the incoming element is still capable of interacting with. A single check resolves the first pairing correctly and then stops, silently assuming there's at most one interaction per incoming element — but nothing about the problem guarantees that.
**Seen in:** Asteroid Collision — a single `if` (instead of a `while`/loop) against `[5, 10, -15]`: `-15` correctly destroys the top (`10`) but then gets pushed immediately without checking the newly exposed top (`5`), producing survivors `[5, -15]` when the correct, verified result is `[-15]` (both `10` and `5` should have been destroyed in sequence).
**The tell:** ask "after this interaction resolves, could the current element still be alive and facing a *different* opponent than the one it just fought?" If yes, the check needs to be a loop condition, re-evaluated against whatever is newly on top, not a one-shot `if`.

### P18 — A pointer's role must be named precisely, or arithmetic silently reads or writes the wrong slot

**The instinct:** treat two structurally similar pointers, or a pointer and a derived reading of it, as interchangeable — `head` and `tail` both "point at an end of the queue," so reasoning about one transfers naturally to the other; a comparison like `head == tail` reads as a single, self-evident condition.
**Why it fails:** `head` and `tail` on a ring buffer name *different* things by convention (oldest-occupied-slot vs. next-free-write-slot), and a raw pointer comparison like `head == tail` is genuinely ambiguous between two opposite real states (empty vs. full) unless something else disambiguates it. Reading `tail` as "the last written slot" instead of "the next slot to be written" is off by exactly one, in a way that produces a plausible, silently wrong value rather than a crash.
**Seen in:** Design Circular Queue — two independent instances in the same problem: (1) no explicit `size` field, using `head == tail` alone to mean "empty," silently allows a fourth `EnQueue` on a full capacity-3 queue to overwrite the still-unread oldest element (verified: buffer goes from holding `1` to silently losing it, no error returned); (2) `Rear()` implemented as `buf[tail]` instead of `buf[(tail-1+cap)%cap]` reads the *next* write slot instead of the *last* written one, verified returning the first-ever-enqueued value (`1`) instead of the actual most recent one (`3`) after enqueuing `1, 2, 3` into a capacity-3 queue.
**The tell:** for every pointer or index in a fixed-capacity or ring-style structure, write out in one phrase exactly what slot it names ("next free slot to write," "oldest occupied slot," "last slot written") before using it in a comparison or a read — and check whether two states you're distinguishing (empty vs. full, first vs. last) actually produce different values for every piece of state you're relying on, or only for some of it.

### P19 — Deferring when a discovery is committed past the moment it's found: safe only if what it protects is checked again, not just counted

**The instinct:** mark something "found" or "visited" at the point it's processed (popped, dequeued) rather than at the point it's discovered (pushed, enqueued), because processing is when the code is actually "looking at" it.
**Why it fails, or doesn't:** if the state being protected is re-examined with a guard at the deferred point (`if visited[x] { continue }`, checked again right before use), duplicate discoveries are wasteful but harmless — the first one to be processed is still guaranteed correct by the traversal's own ordering, and every later duplicate gets caught and skipped. If instead the deferred moment is when a *side effect* commits (decrementing a shared counter, flipping a piece of state something else depends on) and nothing re-checks it, duplicates aren't merely wasteful: each one fires the side effect again, silently corrupting whatever depended on it happening exactly once.
**Seen in:**
- Shortest Path in Binary Matrix — marking visited at dequeue instead of enqueue still returns the correct distance every time (verified identical answers, `n=3` through `160`), because a `visited` guard checked at pop time makes duplicate copies of a cell harmless — the first dequeue of any cell is provably the minimum. The measured cost is real, though, and not `O(1)`: enqueue count grows from `3.71×` the mark-at-enqueue version's at `n=20` to `3.96×` at `n=160`, converging toward roughly a constant 4× overhead on an open grid rather than a correctness failure.
- Rotting Oranges — forgetting to flip a discovered cell's grid state from fresh to rotten *at the moment it's discovered* (only decrementing the `fresh` counter, with no re-check anywhere) lets two different rotten neighbors of the same shared fresh orange both decrement `fresh` for the same physical orange. Verified on grid `[2,1,2,1,1,1,1]`: the double-decrement makes `fresh` hit zero one round early, and the loop's own `fresh > 0` termination guard stops the BFS before a legitimate later cell in the chain is ever reached — returning `3` instead of the correct `4`, with the ungrown cell silently left fresh in the grid and no signal that anything was missed.
**The tell:** before deferring a "claim" past the moment of discovery, ask "what exactly is this claim protecting — a boolean that gets re-checked later, or a side effect / counter that only makes sense if it fires exactly once?" A re-checked boolean tolerates duplicates (at a cost, worth measuring, not assuming); a non-idempotent side effect does not, and needs the claim to happen atomically with the discovery, not deferred to later processing.

---

More patterns get added here as `decision-archaeology.md` and `stack-queue-decision-archaeology.md` grow to cover more of their tutorials. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P20`.
