# DSA Pitfall Patterns: A Growing Catalog

This file is not a checklist. A checklist implies the list is complete; it isn't, and it never will be. This is a catalog — append-only, grown one dissection at a time, of the *shapes* of mistake that keep recurring once you've watched enough candidates (including past-you) take a wrong turn on a solved problem.

## Where entries come from

Every entry here was extracted from a problem-specific dissection in `decision-archaeology.md`, which plays out how a candidate would actually arrive at a solution — first instinct, why that instinct is attractive, the counterexample that kills it, the next instinct, and so on. A pattern only earns a slot in this file once it has shown up in **at least two** problems with a genuinely similar shape, or once it's clearly general enough that it will. A one-off mistake that's specific to a single problem stays in that problem's dissection and doesn't get promoted here.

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

**The instinct:** order items by something intrinsic and easy to read off the item — when it starts, how long it takes, its face value — because that's the field your eye lands on first.
**Why it fails:** the field that makes a greedy choice safe is the one that measures how much of the *remaining* problem the item consumes, not a property of the item in isolation. Two items can look similar on the intrinsic field and be totally different in how much future room they cost.
**Seen in:**
- Non-overlapping Intervals — sorting by **start** time: `[0,10],[1,2],[3,4]` sorted by start greedily keeps `[0,10]` first, blocking both others; the optimum keeps 2 by never touching the long interval first.
- Non-overlapping Intervals — sorting by **duration** ("grab the quick, cheap commitments first"): `[0,5],[5,10],[4,6]` — the shortest interval `[4,6]` (length 2) is picked first and conflicts with both of the longer, mutually-compatible `[0,5]` and `[5,10]`, dropping the answer from 2 to 1.
**The tell:** ask "does this field bound how much of the remaining problem this item can block?" If the answer is no, it's an intrinsic-property sort, not a future-impact sort — keep looking for the right key.

### P2 — Sorting erases a dimension the objective still needs

**The instinct:** sort the array to make a two-pointer or greedy pass possible, because sorting is free and usually harmless.
**Why it fails:** sorting is safe exactly when the proof only depends on the *relative order* of one field. It is unsafe the moment position (index, original pairing, original width) is itself part of what you're optimizing — sorting silently throws that information away and there's no way to recover it afterward.
**Seen in:** Container With Most Water — sorting heights descending and pairing the two tallest walls finds walls of height 100 sitting adjacent (width 1, area 100) instead of two moderate walls of height 15 sitting 20 apart (width 20, area 300); index *is* the width dimension, and sorting by height throws index away.
**The tell:** ask "if I sort this, do I still have access to the thing the objective is actually a function of?" For interval endpoints, yes (only order matters). For container walls, no (position is the width).

### P3 — Half-reversal: flipping direction without re-deriving the invariant

**The instinct:** "if ascending order works, descending should too — just walk the other way."
**Why it fails:** reversing a sort or scan direction is only safe if you also redefine what the state you're carrying (a frontier, a running max) *means* in the reversed pass. Flipping the sort but leaving the comparison/frontier-update logic untouched produces a pass that looks plausible and is simply wrong.
**Seen in:** Non-overlapping Intervals — sorting by end **descending** while keeping the unchanged `iv[0] >= end` compatibility check breaks immediately, because `end` is now initialized from the latest-finishing interval and every later comparison is meaningless.
**The tell:** before reversing anything, state in one sentence what the carried state means at each step. If you can't restate it for the reversed pass, the reversal isn't done yet — you've only flipped the sort call.

### P4 — A monotonic step-variable is not a monotonic answer

**The instinct:** if the quantity driving the loop shrinks (or grows) every step, assume the quantity you're optimizing does too, and stop early when it "gets worse."
**Why it fails:** the loop variable (width, an index, a count) being monotonic tells you the loop terminates. It says nothing about whether the value you're computing from it each step is monotonic — that value is usually a product or combination of the monotonic variable and something that moves independently.
**Seen in:** Container With Most Water — width shrinks every step of the two-pointer walk, but area does not: on `[1,8,6,2,5,4,8,3,7]` the area sequence is `8, 49, 18, 40, 16, 15, 4, 6` — it rises *after* falling, three separate times, even though width is falling the whole way.
**The tell:** name the monotonic quantity precisely. If it isn't literally the quantity you're maximizing/minimizing, you cannot early-exit on it — track a running best across the whole pass instead.

### P5 — Boundary convention copied from a similar-looking past problem

**The instinct:** reuse the `<` vs `<=` (or "touching counts as overlap") decision from the last problem that looked like this one, because rederiving it feels redundant.
**Why it fails:** two problems that look structurally identical can define the boundary oppositely, and nothing about the code will crash to tell you — you just get an answer that's silently off by however many boundary cases exist in the test data.
**Seen in:** Non-overlapping Intervals treats touching intervals (`[1,2]` then `[2,3]`) as compatible — `iv[0] >= end` — and removes 0 from `[1,2],[2,3],[3,4]`. Minimum Arrows to Burst Balloons treats the same touching pair as poppable by one arrow — `s > end` (opposite comparison) — needing only 2 arrows for the same three intervals, not 3.
**The tell:** restate the problem's own boundary rule in your own words, from *this* problem's statement, before picking the comparison operator. Never infer it from a problem that merely rhymes.

### P6 — Domain-assumption creep

**The instinct:** assume the input is non-negative, distinct, or otherwise "nice," because most past instances of similar-looking problems had that shape.
**Why it fails:** most greedy and two-pointer proofs depend only on the *relative order* of values, not their sign or distinctness — but if you never checked that explicitly, you're relying on luck, not a proof. When a variant does change the domain in a way the proof actually depends on, you won't see it coming.
**Seen in:** Non-overlapping Intervals and Container With Most Water both stay correct with negative or mixed-sign coordinates, because both proofs only ever compare values pairwise and never use sign or magnitude directly.
**The tell:** ask "does my proof step ever use the sign, or only the relative order?" If it's only ever `<`, `<=`, `>`, `>=` between two values of the same field, the proof is sign-agnostic — but say so explicitly instead of assuming it.

### P7 — Tie-break assumed safe without checking interchangeability

**The instinct:** when two items compare equal on the sort key, assume it doesn't matter which one the sort puts first (or assume it always does).
**Why it fails:** a tie is safe only when the tied candidates are *interchangeable for every later decision*, not merely equal on the current key. Some problems have exactly that property; others need a secondary key precisely because the tied items behave differently downstream.
**Seen in:**
- Non-overlapping Intervals — three intervals all ending at 3: whichever the sort picks first, the frontier becomes `end = 3` either way, and the other two are rejected regardless of order. Safe.
- Queue Reconstruction by Height — ties on height are **not** safe without a secondary key (fewer-people-in-front first); getting the tie-break backwards inserts people at the wrong index because the two tied people are not interchangeable for the insertion step that follows.
**The tell:** ask "if I let the tie go the other way, does every later step of the algorithm produce the same outcome?" If you can't answer without tracing it through, don't assume the tie is free.

### P8 — Mechanical pattern-matching without re-deriving which side moves

**The instinct:** recognize the shape "two pointers converging from the ends" and apply the memorized template — move a pointer, any pointer, each iteration — without re-deriving *which* pointer the current state licenses moving.
**Why it fails:** the correctness of a converging two-pointer pass depends entirely on always retiring the side that is *provably* not going to do better where it is. Moving a fixed side (always left, or alternating) abandons that proof and can skip the true optimum.
**Seen in:** Container With Most Water on `[10,1,2,1]` — the correct "move the shorter wall" pass finds the true best of 4 (at `l=0,r=2`); mechanically always moving the left pointer instead finds only 3, missing the optimum entirely.
**The tell:** before writing the pointer-update line, state in one sentence *why* the side you're about to move can never be part of a better answer than the one you already have. If you can't state it, you're pattern-matching, not deriving.

---

More patterns get added here as `decision-archaeology.md` grows to cover more of the tutorial notes. When a new problem's wrong turn doesn't fit any entry above, that's the signal to write `P9`.
